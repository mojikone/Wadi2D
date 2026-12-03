"""RunConfig: every parameter of a run, its unit, default and bounds, in one place.

Units are SI and fixed. ``extra="forbid"`` makes a misspelt key an error, not a silent default. The JSON
Schema exported from this module is what the QGIS plugin reads for its forms and defaults, so a number is
never written twice. Numerics reach the kernels through ``wadi2d.solver.params``, never as literals.
"""

from __future__ import annotations

import itertools
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, model_validator

from wadi2d.config.gauges import GaugeRain, Observed
from wadi2d.config.land import CurveOverride, ModelType, Roughness
from wadi2d.config.model_type import implied_by_type, model_type_problems
from wadi2d.config.rain import (
    ARF_CURVE,
    PATTERN_SCS,
    SCS_DURATION_MIN,
    AreaReduction,
    ArfTableConfig,
    DataTables,
    StormPattern,
    resolve_tables,
)

FORMAT_VERSION = "1.0"
SHAPED_KINDS = ("embankment", "channel", "channel_dyke")
"""Terrain objects with a cross-section: they reshape the ground along an alignment."""
FILL_KIND = "fill"
"""A terrain object that raises the ground inside a closed outline to a level (W85)."""
PIT_FILL_NAME = "pit fill"
"""How the fills the engine makes for ``terrain.fill_pits`` are named: they are found again by it, never by hand."""


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Project(_Part):
    format_version: str = FORMAT_VERSION
    name: str = "run"
    description: str = ""


class GridConfig(_Part):
    """The uniform grid. The origin snaps to DEM pixel corners; dx must be a multiple of the DEM pixel."""

    dx: float = Field(10.0, ge=0.5, le=1000.0, description="Cell size, m")
    domain: str | None = Field(None, description="Polygon file; None uses extent")
    extent: tuple[float, float, float, float] | None = Field(None, description="xmin, ymin, xmax, ymax, m")
    cache_dir: str | None = Field(None, description="Grid cache folder; None uses 'cache' in the run folder")
    line_samples: int = Field(
        4, ge=1, le=32, description="Points per cell when a boundary line picks the cells it crosses"
    )
    content_hash_limit_mb: float = Field(
        64.0,
        ge=0.0,
        le=4096.0,
        description="Input files up to this size are hashed by content for the cache, MB",
    )
    exclude_lumped: bool = Field(
        False,
        description="Leave out of the mesh every cell whose centre lies in a carried lumped subbasin: one with no "
        "outlet of its own, whose water the lumped network (reaches, reservoirs) brings to an inflow or a hand-back's "
        "end elsewhere. No tables, no solver work and no maps there; the edge on the catchment is a closed wall; an "
        "inflow point inside the left-out area moves to the wadi just outside it (hydrology.entry_snap_m). A lumped "
        "subbasin that enters at its own outlet stays in the mesh: the grid routes its water through it (W88)",
    )
    exclude_subbasins: list[str] = Field(
        [],
        description="Lumped subbasins left out of the mesh by name, with or without exclude_lumped: also one that "
        "enters at its own outlet, when no routed wadi crosses it. A 2D subbasin named here is refused",
    )


class RefineZone(_Part):
    """A polygon the user wants at a cell size."""

    coordinates: list[tuple[float, float]] = Field(description="Polygon ring, m", min_length=3)
    dx: float = Field(gt=0.0, le=1000.0, description="Wanted cell size inside it, m")


class RefineLine(_Part):
    """Cells of a size on a band around a line, set as a HEC-RAS breakline is: near size, rows, far size.

    It only refines: no wall, and no faces on the line. Sizes go down to the ladder ``grid.dx`` x 2^n.
    """

    name: str = Field("", description="Name in reports; empty gives its number")
    coordinates: list[tuple[float, float]] = Field(description="Line, m", min_length=2)
    near_dx: float = Field(gt=0.0, le=1000.0, description="Cell size beside the line, m")
    rows: int = Field(
        4, ge=1, le=1000, description="Rows of near cells each side; each doubling out to far holds as many rows"
    )
    far_dx: float = Field(gt=0.0, le=1000.0, description="Cell size the band grades out to, 2:1; past it the other rules apply, m")

    @model_validator(mode="after")
    def _order(self) -> RefineLine:
        if self.near_dx > self.far_dx:
            raise ValueError(f"mesh line {self.name}: near_dx {self.near_dx} m must not exceed far_dx {self.far_dx} m")
        return self


class Mesh(_Part):
    """The quadtree. Off keeps the uniform grid of ``grid.dx``; on, that is the finest cell and tiles coarsen from it."""

    enabled: bool = Field(
        False,
        description="Refine tiles by the rules below; off is the uniform grid. Saves time above about 1 M cells, only memory below",
    )
    coarse_dx: float = Field(
        40.0, gt=0.0, le=1000.0, description="Coarsest cell, m; grid.dx times a power of two"
    )
    min_dx: float = Field(
        5.0, gt=0.0, le=1000.0, description="Smallest cell the mesher accepts, m; small cells set the step"
    )
    analysis_pixel: float = Field(5.0, gt=0.0, le=100.0, description="Pixel of the stream analysis, m")
    stream_area_fine_km2: float = Field(
        10.0, gt=0.0, description="Defined wadis draining this much stay at the finest cell, km2"
    )
    stream_area_mid_km2: float = Field(
        1.0, gt=0.0, description="Defined wadis draining this much stay one step coarser than the coarsest, km2"
    )
    stream_pixels: int = Field(3, ge=1, description="Pixels of wadi that make a tile count as holding one")
    incision_depth: float = Field(
        0.5, ge=0.0, le=50.0, description="A stream counts where it lies this far below the ground around it, m"
    )
    incision_width: float = Field(
        200.0, gt=0.0, le=5000.0, description="Square over which the ground around a stream is averaged, m"
    )
    break_depth: float = Field(
        0.0, ge=0.0, le=50.0, description="Ground leaving a plane by this over a coarse cell is a slope break, m; 0 is off"
    )
    break_share: float = Field(
        0.4, gt=0.0, le=1.0, description="Share of a tile in slope breaks that refines it one step"
    )
    refine_lines: bool = Field(
        True, description="Barriers, boundaries and design lines sit on the finest cells; faces must lie on them"
    )
    zones: list[RefineZone] = []
    lines: list[RefineLine] = []

    @model_validator(mode="after")
    def _sizes(self) -> Mesh:
        if self.stream_area_mid_km2 > self.stream_area_fine_km2:
            raise ValueError("mesh.stream_area_mid_km2 must not exceed mesh.stream_area_fine_km2")
        return self


EndKind = Literal["open", "closed", "taper"]


class Opening(_Part):
    """A station range where the raised part of an object is left out: a side inflow or a culvert gap."""

    start: float = Field(ge=0.0, description="Station where the opening starts, m")
    end: float = Field(gt=0.0, description="Station where the opening ends, m")
    side: Literal["left", "right", "both"] = Field("both", description="Bank, looking along the stations")

    @model_validator(mode="after")
    def _order(self) -> Opening:
        if self.end <= self.start:
            raise ValueError(f"an opening ends at station {self.end:g}, before it starts at {self.start:g}")
        return self


class SectionRow(_Part):
    """One row of a section table; an empty value is read between its neighbours in the column."""

    station: float = Field(ge=0.0, description="Distance along the alignment, m")
    bed_z: float | None = Field(None, description="Bed elevation, m")
    width: float | None = Field(None, ge=0.0, le=2000.0, description="Bottom or crest width, m")
    crest_z: float | None = Field(None, description="Top on both sides, m")
    left_top_z: float | None = Field(None, description="Top of the left bank, m")
    right_top_z: float | None = Field(None, description="Top of the right bank, m")
    left_slope: float | None = Field(None, ge=0.0, le=50.0, description="Left inner slope, H:V")
    right_slope: float | None = Field(None, ge=0.0, le=50.0, description="Right inner slope, H:V")
    left_crest_width: float | None = Field(None, ge=0.0, le=200.0, description="Left dyke crest, m")
    right_crest_width: float | None = Field(None, ge=0.0, le=200.0, description="Right dyke crest, m")
    left_outer_slope: float | None = Field(None, ge=0.0, le=50.0, description="Left outer slope, H:V")
    right_outer_slope: float | None = Field(None, ge=0.0, le=50.0, description="Right outer slope, H:V")
    water_z: float | None = Field(None, description="Design water level, for a top set by freeboard, m")


class Section(_Part):
    """The cross-section of an embankment, channel or channel_dyke.

    Three ways in, which may be mixed: these constants; ``table`` or ``rows`` by station; or the bed from
    ``bed_start_z`` and ``bed_slope`` with the top ``freeboard`` above the water. Left and right are looking
    along increasing station, which runs from the first vertex.
    """

    width: float = Field(
        5.0, ge=0.0, le=2000.0, description="Bottom width of a channel, crest width of an embankment, m"
    )
    left_slope: float = Field(
        2.0, ge=0.0, le=50.0, description="Left side slope, H:V; the inner slope of a channel with dykes"
    )
    right_slope: float = Field(
        2.0, ge=0.0, le=50.0, description="Right side slope, H:V; the inner slope of a channel with dykes"
    )
    left_crest_width: float = Field(3.0, ge=0.0, le=200.0, description="Crest of the left dyke, m")
    right_crest_width: float = Field(3.0, ge=0.0, le=200.0, description="Crest of the right dyke, m")
    left_outer_slope: float = Field(2.0, ge=0.0, le=50.0, description="Outer slope of the left dyke, H:V")
    right_outer_slope: float = Field(2.0, ge=0.0, le=50.0, description="Outer slope of the right dyke, H:V")
    bed_z: float | None = Field(None, description="Constant bed elevation, m")
    crest_z: float | None = Field(None, description="Constant top on both banks, m")
    left_top_z: float | None = Field(None, description="Constant top of the left bank, m")
    right_top_z: float | None = Field(None, description="Constant top of the right bank, m")
    table: str | None = Field(None, description="CSV section table: station, then any section row column")
    rows: list[SectionRow] = Field([], description="The table inline; filled from ``table`` when that is set")
    bed_start_z: float | None = Field(None, description="Bed at station 0, m")
    bed_slope: float | None = Field(
        None, ge=-1.0, le=1.0, description="Fall of the bed per metre of station, m/m; with bed_start_z"
    )
    water_depth: float | None = Field(None, ge=0.0, le=100.0, description="Design depth above the bed, m")
    freeboard: float | None = Field(None, ge=0.0, le=20.0, description="Top above the design water, m")

    @model_validator(mode="after")
    def _stations(self) -> Section:
        for before, after in itertools.pairwise(self.rows):
            if after.station <= before.station:
                raise ValueError(
                    f"section stations must increase: station {after.station:g} comes after {before.station:g}"
                )
        return self


class TerrainObject(_Part):
    """A vector edit of the terrain, applied when the tables are built; the DEM file never changes."""

    kind: Literal["crest_line", "wall", "burn_line", "spillway", "embankment", "channel", "channel_dyke", "fill"]
    name: str = Field("", description="Name in reports and messages")
    coordinates: list[tuple[float, float]] = Field(
        description="Polyline vertices in the DEM CRS, m; for a fill, the outline of the area, closed by the engine"
    )
    z: list[float] | None = Field(None, description="Crest or invert elevation per vertex, m")
    z_constant: float | None = Field(None, description="Constant crest or invert elevation, m")
    width: float = Field(0.0, ge=0.0, le=200.0, description="Burn width, m; 0 means two DEM pixels")
    depth: float = Field(0.0, ge=0.0, le=50.0, description="Burn depth below ground, m")
    coefficient: float = Field(2.1, ge=0.5, le=4.0, description="Spillway C in Q = C L H^1.5, m^0.5/s")
    length: float | None = Field(None, ge=0.1, le=2000.0, description="Spillway crest length, m")
    section: Section | None = Field(None, description="Cross-section of a shaped object")
    openings: list[Opening] = Field([], description="Stretches with the raised part left out")
    lining_n: float | None = Field(
        None, ge=0.008, le=0.5, description="Manning n of the pixels on the channel section, s/m^(1/3)"
    )
    start_end: EndKind = Field(
        "open",
        description="Station 0: open stops the cut square, closed wraps the section round the end, taper fades it to the ground",
    )
    end_end: EndKind = Field(
        "open",
        description="Last station: open stops the cut square, closed wraps the section round the end, taper fades it to the ground",
    )
    taper_length: float = Field(30.0, gt=0.0, le=2000.0, description="Length of a tapered end, m")
    delineate: bool | None = Field(
        None,
        description="Edit the ground the basin generator delineates on, as HEC-HMS's wall and burn tools do (W73): a wall "
        "or crest line raises its pixels, a burn line or channel cuts them, an embankment or dyke takes its built ground. "
        "None: on for wall and burn_line, off for the rest. A spillway never delineates. The 2D run never reads it",
    )

    @property
    def delineates(self) -> bool:
        """Whether the basin generator applies this object (W73)."""
        if self.kind == "spillway":
            return False
        return self.kind in ("wall", "burn_line") if self.delineate is None else self.delineate

    @model_validator(mode="after")
    def _heights(self) -> TerrainObject:
        if len(self.coordinates) < 2:
            raise ValueError("a terrain object needs at least two vertices")
        if self.z is not None and len(self.z) != len(self.coordinates):
            raise ValueError("z needs one elevation per vertex")
        if self.kind in ("crest_line", "spillway") and self.z is None and self.z_constant is None:
            raise ValueError(f"{self.kind} needs z or z_constant")
        if self.kind == "burn_line" and self.z is None and self.z_constant is None and self.depth <= 0.0:
            raise ValueError("burn_line needs z, z_constant or depth")
        if self.kind == FILL_KIND and (self.z_constant is None or self.z is not None or len(self.coordinates) < 3):
            raise ValueError("a fill needs an outline of at least three vertices and z_constant, the level it fills to")
        if self.kind in SHAPED_KINDS:
            self._check_shaped()
        elif self.section is not None or self.openings or self.lining_n is not None:
            raise ValueError(f"{self.kind} takes no section, openings or lining")
        return self

    def _check_shaped(self) -> None:
        section = self.section or Section()
        if self.kind == "channel" and self.openings:
            raise ValueError("a channel has no raised part to open: use channel_dyke")
        if self.kind == "embankment" and self.lining_n is not None:
            raise ValueError("an embankment has no channel section to line")
        if section.table is not None or section.rows:
            return  # checked when the table is read
        profile = self.z is not None or self.z_constant is not None
        bed = section.bed_z is not None or (section.bed_start_z is not None and section.bed_slope is not None)
        banks = section.left_top_z is not None and section.right_top_z is not None
        top = section.crest_z is not None or banks
        designed = section.freeboard is not None and section.water_depth is not None
        if self.kind == "embankment" and not (profile or top):
            raise ValueError("an embankment needs a crest: z, z_constant or section.crest_z")
        if self.kind != "embankment" and not (profile or bed):
            raise ValueError(
                f"{self.kind} needs a bed: z, z_constant, section.bed_z, or bed_start_z with bed_slope"
            )
        if self.kind == "channel_dyke" and not (top or designed):
            raise ValueError("channel_dyke needs a top: crest_z, both tops, or freeboard with water_depth")


class Terrain(_Part):
    dem: str | None = Field(None, description="GeoTIFF path; its CRS is the project CRS")
    pixel_stride: int = Field(
        1, ge=1, le=64, description="Read every n-th DEM pixel; dx must be a multiple of pixel * stride"
    )
    join_cells: float = Field(
        2.0, ge=0.0, le=16.0, description="A crest or wall ending this close to another line joins it, cells"
    )
    spillway_snap_cells: float = Field(
        1.0,
        ge=0.0,
        le=8.0,
        description="A crest face this close to a spillway line carries the spillway, cells",
    )
    burn_pixels: int = Field(2, ge=1, le=64, description="Burn width when an object gives none, DEM pixels")
    spillway_stretch: float = Field(
        1.5, ge=1.0, le=20.0, description="A spillway longer than its drawn line by this ratio gets a warning"
    )
    dyke_min_height: float = Field(
        0.05, ge=0.0, le=5.0, description="Ground this far below the top makes a stretch stand as a dyke, m"
    )
    crest_thin_ratio: float = Field(
        0.4, ge=0.0, le=8.0, description="Crest over cell size up to which a raised crest is a thin weir"
    )
    crest_eased_ratio: float = Field(
        1.5, ge=0.0, le=8.0, description="Crest over cell size at which the weir limit has eased fully"
    )
    crest_resolved_ratio: float = Field(
        2.0,
        ge=0.0,
        le=16.0,
        description="Crest over cell size from which the cells resolve it: no weir limit",
    )
    crest_eased_coefficient: float = Field(
        2.0, ge=1.0, le=4.0, description="Weir limit at crest_eased_ratio, on the energy head, m^0.5/s"
    )
    crest_accurate_ratio: float = Field(
        0.5, ge=0.0, le=8.0, description="Crest over cell size past which overtopping draws a warning"
    )
    volume_step: float = Field(
        50.0, gt=0.0, le=10000.0, description="Stations between rows of the cut and fill table, m"
    )
    preview_sections: int = Field(11, ge=2, le=101, description="Cross-sections per object in the preview")
    preview_points: int = Field(101, ge=11, le=2001, description="Points across a previewed cross-section")
    check_bed_length: float = Field(
        50.0, ge=0.0, le=10000.0, description="A bed above ground for this long draws a warning, m"
    )
    check_rise: float = Field(
        0.05, ge=0.0, le=10.0, description="A bed rising more than this along the stations is adverse, m"
    )
    check_grade: float = Field(
        0.5, ge=0.0, le=10.0, description="Bed or top changing faster than this is a step, m per m of station"
    )
    check_cells: float = Field(
        3.0,
        ge=0.0,
        le=64.0,
        description="A channel narrower than this between its banks draws a warning, cells",
    )
    check_pixels: float = Field(
        2.0, ge=0.0, le=64.0, description="A width below this cannot be seen in the DEM, pixels"
    )
    check_tie_height: float = Field(
        0.3,
        ge=0.0,
        le=20.0,
        description="A section ending this far off the ground has nothing to tie into, m",
    )
    objects: list[TerrainObject] = []
    pit_check: bool = Field(
        True,
        description="Before a run, name the pits of the ground as the cells hold it (W85): closed sinks, small in plan "
        "and deep, whose water can leave over no face. A hole of a terrain model stands like this, and water standing "
        "deep on a sliver of a cell can set the time step of the whole run",
    )
    pit_max_cells: float = Field(
        2.0, gt=0.0, le=10000.0, description="A sink is a pit when its water surface at the spill level covers less than this many cells"
    )
    pit_min_depth: float = Field(
        5.0, gt=0.0, le=1000.0, description="and its lowest point lies at least this far below its spill level, m"
    )
    fill_pits: bool = Field(
        False,
        description="Fill those pits to their spill level when the tables are built: each cell of a pit becomes a "
        "'fill' terrain object named 'pit fill ...' in the resolved job, so the tables, the maps and every later "
        "reading take the same ground. The DEM file never changes",
    )
    manning: float = Field(0.035, ge=0.008, le=0.5, description="Default Manning n, s/m^(1/3)")
    manning_raster: str | None = None
    cn_raster: str | None = None
    roughness: Roughness | None = Field(
        None,
        description="Manning n in one of four forms: one value, square and aligned cells apart, a grid, or land-use "
        "classes with a table (W96). None keeps manning and manning_raster as they were; with it, manning_raster is "
        "refused and manning is only what a raster's holes take when roughness.n is not given",
    )

    @model_validator(mode="after")
    def _one_roughness(self) -> Terrain:
        if self.roughness is not None and self.manning_raster is not None:
            raise ValueError(
                "terrain.roughness and terrain.manning_raster both give the roughness: give the raster as roughness "
                "form 'grid'"
            )
        return self


class Tables(_Part):
    """Sub-grid tables. Rows are spaced quadratically: fine near the bottom, where the geometry matters."""

    rows: int = Field(16, ge=4, le=64, description="Rows per cell and per face table")
    face_depth_max: float = Field(
        16.0, ge=1.0, le=100.0, description="Table top above the face invert, at most, m"
    )
    face_depth_min: float = Field(
        8.0, ge=0.5, le=50.0, description="Table top above the face invert, at least, m"
    )
    face_conveyance: Literal["strips", "local_radius"] = Field(
        "local_radius",
        description="How a face's conveyance is read from the pixels across it. 'strips': each pixel's own depth, plan"
        " width, no shear on the walls (the divided-channel sum to the pixel, as SFINCS, 3Di and TUFLOW's sub-grid"
        " default), which reads a narrow deep channel shallow, about 17 % at a width-to-depth ratio of 2.5 (W48)."
        " 'local_radius': each pixel's local hydraulic radius after Spada et al. (2015, HESSD 12, 2607, eqs. 14 to 17),"
        " the wetted area over the wetted perimeter, slopes included, in a window of local_radius_beta depths either"
        " side along the face's line, weighted linearly to zero at its ends and reaching past the face's own ends, so"
        " the walls carry their shear whatever the cell size (W49). The same on a wide flat bed. The default since 2026-11-09;"
        " 'strips' gives the tables of every run made before it",
    )
    local_radius_beta: float = Field(
        9.0, gt=0.0, le=50.0,
        description="The window of the local hydraulic radius, in local depths either side: 9 is Spada et al.'s"
        " calibration on the HR Wallingford flood channel series; near 0 it is the strips sum with slopes, very large"
        " the whole section's hydraulic radius",
    )
    crest_tolerance: float = Field(
        0.05,
        ge=0.0,
        le=1.0,
        description="A face is a natural crest when its invert exceeds both mean beds by this, m",
    )


class Numerics(_Part):
    cfl: float = Field(0.45, ge=0.05, le=0.7, description="Courant number on |u| + sqrt(g d)")
    limiter: Literal["none", "minmod"] = Field(
        "minmod", description="Second-order momentum advection limiter"
    )
    sheet_flow: bool = Field(
        True, description="Volume-based section and mean-surface drive for thin flow on slopes"
    )
    mirror_dry_faces: bool = Field(
        True, description="A dry or closed neighbour face gives no velocity to momentum advection"
    )
    face_depth_carry: bool = Field(
        True,
        description="A face reads its section at the upwind cell's depth, carried from the cell's centre to the face,"
        " not at its level over the face invert, which on a slope over-reads the face by half the bed's drop within"
        " the cell (W47; the rule of TUFLOW HPC at first order, LISFLOOD-FP and Delft3D's flooding scheme). It fades"
        " out where the upwind cell is not wet over its own length, and crest faces keep the level. False reads the"
        " level, as every run before W47 did",
    )
    e_wet: float = Field(
        1e-4, ge=1e-6, le=0.1, description="Depth over the face invert below which a face is dry, m"
    )
    h_cfl: float = Field(
        0.01, ge=1e-4, le=1.0, description="Cells with a level below this are left out of the step, m"
    )
    u_max: float = Field(25.0, ge=1.0, le=100.0, description="Velocity cap, m/s")
    dt_max: float = Field(5.0, ge=1e-3, le=600.0, description="Largest step, s")
    dt_min: float = Field(1e-3, ge=1e-6, le=1.0, description="Below it the run stops and names the cell, s")
    dt_every: int = Field(8, ge=1, le=64, description="Steps between time-step reductions")
    wave_floor: float = Field(
        3.0,
        ge=0.1,
        le=30.0,
        description="Least wave speed in the step rule, so dry ground gets no long step, m/s",
    )
    plan_min: float = Field(
        0.02, ge=1e-4, le=1.0, description="Least wet share of a cell plan in the wave speed"
    )
    active_every: int = Field(
        16, ge=1, le=32, description="Steps between active-tile rebuilds; at most the tile size"
    )
    local_time_stepping: bool = Field(
        False,
        description="Each tile steps a power of two of the smallest step. Saves no time on a uniform grid; helps on a large mesh",
    )
    lts_levels: int = Field(
        3, ge=0, le=5, description="Highest time level: the slowest tile steps 2^this x the smallest step"
    )
    lts_wave_floor: float = Field(
        1.0,
        ge=0.1,
        le=30.0,
        description="Least wave speed in a tile's own step, m/s; lower than wave_floor, the buffer guards fronts",
    )
    lts_buffer: float = Field(
        1.0,
        ge=0.5,
        le=1.0,
        description="Share of the fastest neighbour's wave a tile respects, so a front can enter it within a cycle",
    )


FLOW_NORMAL_DEPTH, FLOW_CONVEYANCE = "normal_depth", "conveyance"


class FlowHydrograph(_Part):
    """The hydrograph a ``flow`` line brings in (HEC-RAS's Flow Hydrograph boundary): from a CSV or DSS record, or a
    table. It enters as volume in the line's cells, shared by conveyance (W61), and by default carries its momentum
    normal to the line onto each cell's downstream faces (W70)."""

    file: str | None = Field(None, description="CSV table or DSS file holding the flow record, m3/s or cfs")
    record: str | None = Field(None, description="DSS pathname or CSV column; None takes the only flow there is")
    time_unit: Literal["s", "min", "h", "d"] = Field("min", description="Unit of a CSV's time column when it counts")
    time_format: str | None = Field(None, description="strptime format of a CSV's dates; None guesses ISO forms")
    start: str | None = Field(
        None, description="Date and time of the run's minute zero, for a record with dates; else storm.rain_start"
    )
    times_s: list[float] | None = Field(None, description="Table times, s, in place of a file")
    step_s: float | None = Field(
        None,
        gt=0.0,
        le=2.6e6,
        description="Table interval, s, in place of times_s: flows[k] at k x step_s from the run's start, as HEC-RAS's "
        "Flow Hydrograph table gives an interval and a list (W96)",
    )
    flows: list[float] | None = Field(None, description="Table discharges, m3/s, in place of a file")
    distribution: Literal["normal_depth", "conveyance"] = Field(
        FLOW_NORMAL_DEPTH,
        description="'normal_depth', HEC-RAS's rule: each refresh the flow sets a normal-depth water surface across the "
        "line from the energy slope and the cells' own sub-grid tables, and each cell takes its conveyance under it. "
        "'conveyance': each cell takes its conveyance at its own water level, normal depth only while the line is dry",
    )
    slope: float = Field(
        0.005, ge=1e-6, le=0.5, description="Energy slope across the line for the normal depth that shares the flow"
    )
    momentum: bool = Field(
        True,
        description="The water enters moving: each cell's share Q brings Q U of momentum normal to the line, U its share "
        "over its flow area across the line, onto the cell's downstream faces (W70). Off: it enters at rest, as in W61. "
        "Uniform step only: with the quadtree or local time stepping it is refused when asked for, dropped with a "
        "warning when left at its default",
    )
    direction: Literal["auto", "left", "right"] = Field(
        "auto",
        description="Which side of the line the water flows to, seen along the line as drawn: 'auto' takes the side "
        "with more active cells, or the lower ground when both sides are in the domain",
    )

    @model_validator(mode="after")
    def _source(self) -> FlowHydrograph:
        if self.times_s is not None and self.step_s is not None:
            raise ValueError("a flow line's table takes times_s or step_s, not both")
        table = (self.times_s is not None or self.step_s is not None) and self.flows is not None
        if table == (self.file is not None):
            raise ValueError("a flow line needs either file, or flows with times_s or step_s")
        if table and self.times_s is not None and len(self.times_s) != len(self.flows):
            raise ValueError("a flow line's table needs one flow per time")
        if table and self.step_s is not None and len(self.flows) < 2:
            raise ValueError("a flow line's table at a step needs two flows at least")
        return self

    def table(self) -> tuple[list[float], list[float]] | None:
        """(times, s; flows, m3/s) of a table given in the job, the step's times written out; None for a file. The
        dock draws the curve from this, the run takes it."""
        if self.flows is None:
            return None
        times = self.times_s if self.times_s is not None else [k * self.step_s for k in range(len(self.flows))]
        return list(times), list(self.flows)


class Boundary(_Part):
    """An open boundary: cells along a line whose level is prescribed; every other edge is a wall. A ``flow`` line
    prescribes no level: its cells stay in the model and take a hydrograph."""

    kind: Literal["stage", "normal", "free", "flow"]
    coordinates: list[tuple[float, float]] = Field(description="Polyline along the boundary cells, m")
    stage: float = Field(0.0, description="Level for kind 'stage', m")
    slope: float = Field(0.005, ge=1e-5, le=0.5, description="Energy slope for kind 'normal'")
    snap_m: float = Field(
        150.0,
        ge=0.0,
        le=5000.0,
        description="A line this far off the active cells still opens the nearest of them, m",
    )
    min_share: float = Field(
        0.6,
        ge=0.0,
        le=1.0,
        description="A line opening less of the domain than this share of its length draws a warning",
    )
    name: str | None = Field(None, description="What warnings and series call a flow line; else 'Inflow line n'")
    flow: FlowHydrograph | None = Field(None, description="The hydrograph of a 'flow' line")

    @model_validator(mode="after")
    def _flow(self) -> Boundary:
        if (self.kind == "flow") != (self.flow is not None):
            raise ValueError("a boundary of kind 'flow' needs a flow hydrograph, and only that kind takes one")
        return self


class InitialLevel(_Part):
    """Water standing at a level when the run starts: a reservoir at its full supply level, say."""

    coordinates: list[tuple[float, float]] = Field(description="Polygon ring, m", min_length=3)
    level: float = Field(description="Water level on the datum of the DEM, m")


class InitialPoint(_Part):
    """Water standing at a level from a point when the run starts (W96): every cell whose ground lies under the level
    and is joined to the point's cell through faces open at it is filled, as a dam's start level fills its pool. A
    point behind a dam fills the reservoir, a point offshore the sea; nothing of the pool is drawn."""

    name: str | None = Field(None, description="What the run's notes call it; else 'Initial point n'")
    x: float = Field(description="Easting, m")
    y: float = Field(description="Northing, m")
    level: float = Field(description="Water level on the datum of the DEM, m")


DAM_EMPTY, DAM_SPILLWAY = "empty", "spillway"


class DamLevel(_Part):
    """Where a dam's pool stands when the run starts. A dam not named here starts empty, as a design run that reads the
    attenuation wants; a scenario sets a level, a breach from a full pool say."""

    name: str = Field(
        description="A reservoir of the lumped network that routes in this run, else a crest line or embankment on the "
        "grid, by name"
    )
    start: Literal["empty", "spillway"] | float = Field(
        DAM_EMPTY,
        description="'empty'; 'spillway', the lowest spillway crest; or a water level on the datum of the DEM, m",
    )


BREACH_ESTIMATORS = (
    "froehlich_2008", "macdonald_langridge_monopolis", "von_thun_gillette", "froehlich_2016", "xu_zhang_2009"
)


class BreachEstimator(_Part):
    """Breach width, side slopes and formation time from the dam and its pool, by a published regression (HEC TD-39;
    Froehlich 2016 and Xu and Zhang 2009 as West, Morris and Hassan tabulate them, HR Wallingford HRPP770, 2018)."""

    method: Literal[
        "froehlich_2008", "macdonald_langridge_monopolis", "von_thun_gillette", "froehlich_2016", "xu_zhang_2009"
    ]
    pool_volume_m3: float = Field(gt=0.0, description="Water in the pool when the breach starts, m3")
    water_depth_m: float | None = Field(
        None, gt=0.0, description="Depth of water over the breach bottom at failure, m; the breach height if not given"
    )
    dam_type: Literal["earthfill", "core_or_rockfill"] = Field(
        "earthfill", description="MacDonald and Langridge-Monopolis: earthfill, or a clay core or rockfill dam"
    )
    erodibility: Literal["erodible", "resistant"] = Field(
        "erodible", description="Von Thun and Gillette: easily erodible or erosion resistant"
    )
    crest_width_m: float = Field(5.0, ge=0.0, le=200.0, description="MacDonald: crest width of the dam, m")
    upstream_slope: float = Field(3.0, ge=0.0, le=20.0, description="MacDonald: upstream face, H:V")
    downstream_slope: float = Field(2.5, ge=0.0, le=20.0, description="MacDonald: downstream face, H:V")
    erodibility_class: Literal["high", "medium", "low"] = Field(
        "medium", description="Xu and Zhang: erodibility of the dam's material, high, medium or low"
    )
    dam_height_m: float | None = Field(
        None, gt=0.0, le=500.0, description="Xu and Zhang: height of the dam, m; the breach height if not given"
    )


class Breach(_Part):
    """A breach of a dam line on the grid (W63), after HEC-RAS's user-entered breach: a trapezoid whose bottom falls from
    the dam top (or a pipe that grows from its centre) to ``bottom_z`` while its bottom width grows to its final value,
    over the formation time, linearly or as a sine wave; started by a pool level, a level held for a duration, or a
    time. The faces it covers are rebuilt from the DEM's pixels as it grows."""

    dam: str = Field(description="Name of a crest line or embankment on the grid")
    station_m: float | None = Field(
        None, ge=0.0, description="Breach centre along the dam line from its first vertex, m; the lowest ground if not given"
    )
    mode: Literal["overtopping", "piping"] = "overtopping"
    bottom_z: float = Field(description="Final breach bottom elevation, m")
    bottom_width_m: float | None = Field(None, ge=0.0, le=5000.0, description="Final bottom width, m")
    left_slope: float | None = Field(
        None, ge=0.0, le=10.0, description="Side slope towards the line's first vertex, H:V"
    )
    right_slope: float | None = Field(None, ge=0.0, le=10.0, description="Side slope towards its last vertex, H:V")
    formation_time_s: float | None = Field(None, gt=0.0, le=2.6e6, description="Breach formation time, s")
    progression: Literal["linear", "sine"] = "linear"
    trigger: Literal["level", "level_duration", "time"] = "level"
    trigger_level: float | None = Field(None, description="Pool level that starts the breach, m")
    trigger_duration_s: float | None = Field(
        None, ge=0.0, description="Time the pool must stay at or above the trigger level, s"
    )
    trigger_time_s: float | None = Field(None, ge=0.0, description="Run time at which the breach starts, s")
    weir_coefficient: float = Field(
        1.44, ge=0.5, le=4.0, description="Breach weir C in Q = C L H^1.5, m^0.5/s (HEC-RAS 2.6 in US units)"
    )
    piping_coefficient: float = Field(0.5, gt=0.0, le=1.0, description="Orifice coefficient of the pipe")
    piping_z: float | None = Field(None, description="Initial piping elevation, the pipe's centre, m")
    collapse_ratio: float | None = Field(
        None,
        gt=0.0,
        le=1.0,
        description="Pipe height over breach height at which the roof falls in; otherwise when the pool drops to the "
        "pipe's top or the pipe reaches the dam top",
    )
    update_s: float = Field(5.0, gt=0.0, le=600.0, description="Interval of geometry updates and trigger checks, s")
    estimator: BreachEstimator | None = None

    @model_validator(mode="after")
    def _complete(self) -> Breach:
        if self.estimator is None:
            missing = [
                n for n in ("bottom_width_m", "left_slope", "right_slope", "formation_time_s") if getattr(self, n) is None
            ]
            if missing:
                raise ValueError(f"breach of {self.dam}: give {', '.join(missing)} or an estimator")
        needs = {"level": ("trigger_level",), "level_duration": ("trigger_level", "trigger_duration_s"), "time": ("trigger_time_s",)}
        for n in needs[self.trigger]:
            if getattr(self, n) is None:
                raise ValueError(f"breach of {self.dam}: a '{self.trigger}' trigger needs {n}")
        if self.mode == "piping":
            if self.piping_z is None:
                raise ValueError(f"breach of {self.dam}: piping needs piping_z")
            if self.piping_z < self.bottom_z:
                raise ValueError(f"breach of {self.dam}: piping_z lies below the final bottom")
        return self


class DesignPoint(_Part):
    """A point where depth and level are recorded."""

    name: str
    x: float = Field(description="Easting, m")
    y: float = Field(description="Northing, m")
    drainage_area_km2: float | None = Field(None, gt=0.0, description="For the depth-area study, km2")


class DesignLine(_Part):
    """A line across the flow; discharge is summed over the lattice faces it crosses, positive to its right."""

    name: str
    coordinates: list[tuple[float, float]] = Field(description="Polyline, m", min_length=2)
    drainage_area_km2: float | None = Field(None, gt=0.0, description="For the depth-area study, km2")


class Pixels(_Part):
    """The post-run product: depth and hazard at the terrain pixel, from the saved maps of the run.

    A pixel takes the highest class any limit gives, and H1 where it is wet but under every limit. The engine's
    cell hazard (``maps/hazard.tif``) stays as it is; this is a second, finer reading of the same run.
    """

    enabled: bool = Field(True, description="Make the pixel maps when a run finishes")
    pixel_m: float | None = Field(
        None,
        ge=0.0,
        le=1000.0,
        description="Pixel of the maps of record, a multiple of the DEM pixel, m; 0 means the DEM's; empty takes "
        "the coarsest pixel within auto_pixel_m that gives a cell auto_cell_pixels across (W100)",
    )
    auto_pixel_m: float = Field(
        2.0, gt=0.0, le=1000.0, description="Coarsest pixel the maps of record take when pixel_m is empty, m"
    )
    auto_cell_pixels: int = Field(
        8, ge=1, le=1000, description="Fewest pixels across a cell the maps of record take when pixel_m is empty"
    )
    surface: Literal["continuous", "corners", "cell_fill"] = Field(
        "continuous",
        description="How the water surface is drawn over the terrain pixels (W100): 'continuous' slopes through the "
        "cell corners, each corner taking the levels of the cells joined there and the water each of them holds; "
        "'corners' takes the levels alone, as RAS Mapper's sloping mode; 'cell_fill' fills every cell to its own "
        "water and eases joined edges, the rule of the maps made before W100",
    )
    cell_depth: float = Field(
        0.05,
        ge=0.0,
        le=10.0,
        description="Under surface 'cell_fill' only: a cell whose mean depth never reaches this is left out, m; the "
        "other surfaces map every cell that was ever wet",
    )
    volume_slack: float = Field(
        0.25,
        ge=0.0,
        le=100.0,
        description="On the continuous surfaces: a wet cell may draw this share more water than it holds, or "
        "volume_slack_m of mean depth if more; past it, its surface is lowered until it holds its own, a step at its "
        "edges (steep ground with little water, where a surface through the corners spans a gully)",
    )
    volume_slack_m: float = Field(
        0.03,
        ge=0.0,
        le=10.0,
        description="On the continuous surfaces: the mean depth, m, a wet cell may draw over its own whatever it "
        "holds, so a thin sheet varying from cell to cell is not cut into steps",
    )
    depth_floor: float = Field(
        0.05, ge=0.0, le=10.0, description="Below this a pixel is dry and takes no class, m"
    )
    cell_depth_floor: float | None = Field(
        None,
        ge=0.0,
        le=10.0,
        description="Below this largest depth a cell is left out of the cell maps (maps/: depth, level, speed, hazard, "
        "mean depth), m, as depth_floor leaves a pixel dry; None keeps every cell that was ever wet, as before it "
        "(W101: the dock's one depth threshold for the maps writes it with depth_floor and hazard_depth_floor)",
    )
    hazard_depth_floor: float = Field(
        0.1,
        ge=0.0,
        le=10.0,
        description="Below this depth a pixel takes no hazard class, m, though its depth and speed stay in their "
        "rasters: thin rain-on-grid water off the hazard map (his decision of 2026-11-16); the higher of this and "
        "depth_floor holds",
    )
    hazard_limits: list[tuple[float, float, float]] = Field(
        [(0.3, 0.3, 2.0), (0.6, 0.5, 2.0), (0.6, 1.2, 2.0), (1.0, 2.0, 2.0), (4.0, 4.0, 4.0)],
        min_length=1,
        description="Depth x speed m2/s, depth m, speed m/s: above any of these a pixel leaves H1, then H2, ...",
    )
    link_margin: float = Field(
        0.01, ge=0.0, le=1.0, description="Water must stand this far above the ground of a shared face, m"
    )
    link_ratio: float = Field(
        0.5,
        gt=0.0,
        le=1.0,
        description="Two cells stepping down a slope are one flow if the shallower is this share of the deeper; on "
        "the continuous surfaces, below it the deeper governs the corner they share (depth-weighted)",
    )
    edge_band: float = Field(
        0.3,
        gt=0.0,
        le=0.5,
        description="Under surface 'cell_fill': width beside a cell edge over which two joined cells ease into one "
        "surface, share of a cell",
    )
    edge_passes: int = Field(
        3,
        ge=0,
        le=12,
        description="Under surface 'cell_fill': refills that remove the step at joined cell edges; 0 leaves each cell "
        "a block",
    )
    peak_lift: float = Field(
        3.0,
        ge=1.0,
        le=100.0,
        description="Most a cell's depth x speed is scaled up to the peak the run saw between saved maps",
    )
    batch_pixels: int = Field(
        50_000_000, ge=1_000_000, le=2_000_000_000, description="Pixels handled at a time on the GPU"
    )
    dv_raster: bool = Field(
        False,
        description="Also write the depth x speed raster; the hazard classes are made from it either way (W100)",
    )
    max_error_m: float = Field(
        0.001,
        ge=0.0,
        le=1.0,
        description="Largest error the compression of the depth and speed rasters may make, m or m/s; 0 keeps every "
        "digit (W100)",
    )
    overviews: bool = Field(
        True, description="Build reduced copies inside each raster, so a map far out reads few pixels (W100)"
    )
    overview_wet_share: float = Field(
        0.25,
        ge=0.0,
        le=1.0,
        description="A block of a reduced copy is wet only where at least this share of its pixels is wet and their "
        "mean depth reaches depth_floor; it then holds the mean of its wet pixels (W108: GDAL's average made a block "
        "wet from one wet pixel, so a map seen far out was pale blue everywhere)",
    )

    @model_validator(mode="after")
    def _rising(self) -> Pixels:
        for low, high in zip(self.hazard_limits, self.hazard_limits[1:], strict=False):
            if any(b < a for a, b in zip(low, high, strict=True)):
                raise ValueError("hazard_limits must not fall from one class to the next")
        return self


class Smooth(_Part):
    """The smooth drawing of the pixel maps. The pixel rasters stay the numbers of record."""

    enabled: bool = Field(
        False,
        description="Make smooth class polygons and the depth drawing with the run; off, they are made when a map "
        "sheet needs them (wadi2d drawings). They take several times as long as the rasters of record",
    )
    sigma_px: float = Field(
        1.0, ge=0.25, le=8.0, description="Width of the soft class masks, Gaussian sigma in pixels"
    )
    speckle_m2: float = Field(
        500.0, ge=0.0, le=1.0e6, description="A patch or a hole of a class smaller than this goes, m2"
    )
    simplify_px: float = Field(
        0.1, ge=0.0, le=2.0, description="Polygon vertices closer than this to the line go, pixels"
    )
    block_px: int = Field(
        4096, ge=256, le=32768, description="Pixels along a block, so memory stays bounded on any domain"
    )
    workers: int = Field(0, ge=0, le=256, description="Blocks worked on at once; 0 means half the logical cores")
    domain_sigma_cells: float = Field(
        0.8, ge=0.1, le=8.0, description="Width of the soft domain mask, Gaussian sigma in cells"
    )
    depth_scale: int = Field(
        2, ge=1, le=8, description="Drawing pixels per terrain pixel in the depth drawing"
    )
    depth_sigma_px: float = Field(
        0.7, ge=0.0, le=8.0, description="Width of the blur of the depth drawing, in terrain pixels"
    )
    wet_edge_px: float = Field(
        1.0, gt=0.0, le=8.0, description="Width of the soft wet edge of the depth drawing, in terrain pixels"
    )


class Slider(_Part):
    """The saved maps drawn on demand at the terrain pixel (``wadi2d render``). Nothing is written, and nothing here
    changes a number: these only say how much detail a drawing takes and how long it may wait for it."""

    cell_pixels: float = Field(
        4.0,
        ge=1.0,
        le=64.0,
        description="A cell at least this many screen pixels wide is drawn at the terrain pixel; a smaller one draws "
        "its own value, as the cell slider does",
    )
    ground_wait_s: float = Field(
        0.4,
        ge=0.0,
        le=600.0,
        description="Longest a drawing waits for ground it has not read yet, s; past it the cells are drawn and the "
        "detail follows",
    )
    ground_cache_mb: float = Field(
        2048.0, ge=16.0, le=262144.0, description="Ground of the views drawn so far that is kept in memory, MB"
    )
    ground_workers: int = Field(0, ge=0, le=256, description="Threads reading the DEM; 0 means half the logical cores")
    frames_held: int = Field(3, ge=1, le=64, description="Saved maps kept in memory once read")
    max_pixels: int = Field(
        16_000_000, ge=10_000, le=400_000_000, description="Most pixels one drawing may hold; a larger one is refused"
    )
    buffer: bool = Field(
        True,
        description="Every saved map of the view on screen drawn in the background and held, nearest the slider "
        "first, as a video player buffers (W115): a drag on the slider is answered from memory, or by the nearest "
        "frame drawn until its own is, never a blank",
    )
    buffer_mb: float = Field(
        2048.0, ge=16.0, le=262144.0, description="Most memory the frames of the view on screen may hold, MB"
    )
    buffer_wait_s: float = Field(
        0.05,
        ge=0.0,
        le=10.0,
        description="Longest a request waits for its own frame before the nearest one drawn is shown; QGIS shows a "
        "layer empty past 250 ms of drawing",
    )
    wet_share: float = Field(
        0.5,
        ge=0.0,
        le=1.0,
        description="Zoomed out, where one screen pixel covers several cells, it is wet only where at least this share "
        "of its cells is wet and their mean depth reaches depth_floor (his complaint of 2026-12-02: the highest cell "
        "drew a block wet from one wet cell, so a run seen whole looked flooded everywhere). 0.5 keeps the wet area "
        "of the cells within a few per cent at every zoom; 0.25, the reduced copies' share, still drew W1D T1 half "
        "as wet again as its cells",
    )


class EdgeCheck(_Part):
    """Domain outlines that cut valleys (W78): streams across a closed edge before a run, pools against one after it."""

    enabled: bool = Field(True, description="Look for streams across closed edges before a run and pools after it")
    stream_km2: float = Field(
        0.25, ge=0.0, le=10000.0, description="A stream draining this much at a closed edge is named, km2"
    )
    pixel_m: float = Field(10.0, gt=0.0, le=200.0, description="Pixel of the stream analysis, m")
    beyond_m: float = Field(
        1000.0, ge=0.0, le=50000.0, description="Ground read past the domain, so a stream's way beyond the edge is seen, m"
    )
    max_pixels: int = Field(
        6_000_000, ge=10_000, le=200_000_000, description="Most pixels of the analysis; the pixel doubles until it fits"
    )
    line_reach_m: float = Field(
        150.0, ge=0.0, le=5000.0, description="A boundary line or inflow point this close to a crossing opens it, m"
    )
    cluster_m: float = Field(
        200.0, ge=0.0, le=10000.0, description="Crossings of one kind closer than this are one place, m"
    )
    flat_m: float = Field(
        0.3, ge=0.0, le=10.0, description="Level spread along the edge within which deep water is a pool, m"
    )
    pool_cells: int = Field(
        5,
        ge=1,
        le=100000,
        description="Cells of water at the pool's level, joined to it, that make it a pool; fewer is a bowl of edge cells "
        "whose ground falls outward past a divide",
    )
    max_listed: int = Field(10, ge=1, le=1000, description="Places named one by one in the warnings, of each kind")


class Outputs(_Part):
    map_every_s: float = Field(
        900.0,
        ge=0.0,
        le=86400.0,
        description="Seconds between saved maps; 900 for design work, 300 for an animation; 0 disables",
    )
    series_every_s: float = Field(60.0, ge=1.0, le=3600.0, description="Point and line series step, s")
    live_every_s: float = Field(
        5.0, ge=0.0, le=3600.0, description="Wall seconds between live rasters; 0 disables"
    )
    live_stride: int = Field(2, ge=1, le=16, description="Cells per live-raster pixel")
    hazard: Literal["dv"] = "dv"
    maxima_every: int = Field(4, ge=1, le=64, description="Steps between updates of the maxima")
    arrival_depth: float = Field(
        0.1, ge=0.0, le=10.0, description="Level above the cell's lowest point that counts as arrival, m"
    )
    speed_depth: float = Field(
        0.05, ge=0.0, le=1.0, description="Cells shallower than this are left out of speed and hazard, m"
    )
    wet_depth: float = Field(
        0.1, ge=0.0, le=10.0, description="Mean depth that counts a cell as wet in the wet area, m"
    )
    edge_depth: float = Field(
        3.0, ge=0.0, le=100.0, description="Depth against a closed domain edge that draws a warning, m"
    )
    edge_check: EdgeCheck = EdgeCheck()
    progress_every_s: float = Field(
        2.0, ge=0.05, le=600.0, description="Wall seconds between progress events and stop checks"
    )
    step_limiter: Literal["off", "progress", "layer"] = Field(
        "off",
        description="Name the cell that sets the time step at every progress event (W85): where it is, its depth, "
        "speed and bed level, the parts of its wave speed and the step without its tile. 'progress' writes a 'limiter' "
        "line beside each 'step' line; 'layer' also writes step_limiter.gpkg, one point per cell named. A cell that "
        "leads for hours with a hydraulic depth no ground has is a terrain error to mend",
    )
    frame_bytes_per_cell: float = Field(
        10.0,
        gt=0.0,
        le=100.0,
        description="Disk per cell per saved map, for the estimate, B; the full extent at 30 m gave 10",
    )
    face_discharge: bool = Field(
        True,
        description="Save the discharge through every face with each map, signed, m3/s: a line drawn after the run "
        "then reads the number of record at the map interval",
    )
    pixels: Pixels = Pixels()
    smooth: Smooth = Smooth()
    slider: Slider = Slider()
    terrain_map: bool = Field(False, description="Write the modified terrain as a GeoTIFF with the run")
    points: list[DesignPoint] = []
    lines: list[DesignLine] = []
    observed: list[Observed] = Field(
        [],
        description="Observed flow or level records, each compared after the run with a result line, a result point or a "
        "lumped element: the two series on one time base and the statistics of their agreement (W54)",
    )

    @model_validator(mode="after")
    def _observed_names(self) -> Outputs:
        names = [item.name for item in self.observed]
        if len(set(names)) != len(names):
            raise ValueError("observed records must have different names: their files are kept by name")
        return self


OBSERVED_STORMS = ("hyetograph", "gridded")
"""Rain given as it falls: no depth grid applies. A hyetograph takes no area reduction; a grid of point depths may."""
GAUGE_STORM = "gauges"
"""Rain from station records (W54): observed too, with its own check so the line above stays as it was."""
GIVEN_FACTOR_STORMS = ("uniform", "hypothetical", "gridded")
"""The storms that take an area reduction, so also a given factor (W83)."""
DEPTH_STORM, DEPTH_GRID_STORM = "depth", "depth_grid"
SOURCE_STORMS = (DEPTH_STORM, DEPTH_GRID_STORM)
"""A depth, or a raster of depths, spread in time by storm.pattern, reduced by storm.area_reduction alone (W95)."""
SPLIT_STORMS = (*GIVEN_FACTOR_STORMS, *SOURCE_STORMS)
"""The storms that take storm.area_reduction."""


class Storm(_Part):
    """Rain as a function of time. ``kind`` selects the builder in ``wadi2d.storm``.

    The sources of W95 share one shape: 'depth' is storm.depth_mm, 'depth_grid' the raster storm.depth_grid, each
    spread over storm.duration_min by storm.pattern (uniform, an NRCS type, or a table, by name from data_tables or
    given); 'gridded' is a NetCDF, DSS or GeoTIFF series. Each takes storm.area_reduction, one setting for the lumped
    part and one for the 2D part. The kinds before them stay as they were, and an HMS met file still imports to one.
    """

    kind: Literal[
        "none", "uniform", "hypothetical", "hyetograph", "gridded", "gauges", "depth", "depth_grid"
    ] = "none"
    depth_mm: float = Field(0.0, ge=0.0, le=5000.0, description="Point depth, mm")
    depth_grid: str | None = Field(
        None, description="Raster of depths in mm, replacing depth_mm; each 2D cell takes its own value"
    )
    duration_min: float = Field(60.0, gt=0.0, le=20160.0, description="Storm duration, minutes")
    time_percent: list[float] | None = Field(None, description="Hypothetical pattern, percent of duration")
    depth_percent: list[float] | None = Field(None, description="Hypothetical pattern, percent of depth")
    storm_area_km2: float | None = Field(None, gt=0.0, description="Area at which the ARF table is read")
    arf: ArfTableConfig | None = Field(
        None,
        description="Area-reduction table. The depth of a uniform or hypothetical storm is multiplied by its factor at "
        "storm_area_km2. So is every frame of a gridded storm, for grids of point depths: on 2D cells and under "
        "lumped subbasins alike. None, or no storm area, leaves the rain whole",
    )
    arf_factor: float | None = Field(
        None,
        gt=0.0,
        le=1.0,
        description="A given area-reduction factor, in place of a table and a storm area: every depth of a uniform, "
        "hypothetical or gridded storm is multiplied by it, on 2D cells and under lumped subbasins alike; 0.7 is a "
        "30 % reduction. A depth-area study refuses it (W83)",
    )
    hyetograph_min: list[float] | None = Field(None, description="End of each period, minutes from the start")
    hyetograph_mm: list[float] | None = Field(None, description="Depth in each period, mm")
    rain_file: str | None = Field(None, description="NetCDF file, DSS file, or folder of one GeoTIFF per period")
    rain_variable: str | None = Field(
        None, description="NetCDF variable, or B/C/F of a DSS pathname; None takes the only one there is"
    )
    rain_units: Literal["auto", "mm", "mm/h", "m"] = Field(
        "auto", description="What the rain values are; auto reads the file, and a GeoTIFF has no units so it is mm"
    )
    rain_interval_min: float | None = Field(
        None, gt=0.0, description="Length of a period, for a file that does not say; a GeoTIFF folder always needs it"
    )
    rain_stamp: Literal["end", "start"] = Field(
        "end", description="Whether a time with no bounds closes its period or opens it"
    )
    rain_start: str | None = Field(
        None, description="Date and time the run starts at; None takes the start of the first period"
    )
    gauges: GaugeRain | None = Field(
        None,
        description="Rain gauges and how their rain is spread, for kind 'gauges'; rain_stamp and rain_start apply to "
        "their records as to a rain file",
    )
    pattern: StormPattern | None = Field(
        None, description="How a 'depth' or 'depth_grid' storm falls over storm.duration_min; None is uniform"
    )
    area_reduction: AreaReduction | None = Field(
        None,
        description="The area reduction of the lumped part and of the 2D part, each a curve, a fixed area read on a "
        "curve, or a coefficient; in place of storm.arf, storm.storm_area_km2 and storm.arf_factor, never beside them",
    )

    @model_validator(mode="after")
    def _sources(self) -> Storm:
        if self.kind in SOURCE_STORMS:
            self._check_source()
        elif self.pattern is not None:
            raise ValueError(
                f"storm.pattern spreads a 'depth' or 'depth_grid' storm; a {self.kind} storm keeps its own pattern"
            )
        if self.area_reduction is not None:
            if self.kind not in SPLIT_STORMS:
                raise ValueError(f"a {self.kind} storm takes no area reduction: it is the rain itself")
            if self.arf is not None or self.arf_factor is not None or self.storm_area_km2 is not None:
                raise ValueError(
                    "storm.area_reduction sets the reduction of each part: leave out storm.arf, storm.storm_area_km2 "
                    "and storm.arf_factor; not both"
                )
        return self

    def _check_source(self) -> None:
        if self.arf is not None or self.arf_factor is not None or self.storm_area_km2 is not None:
            raise ValueError(f"a {self.kind} storm takes its area reduction from storm.area_reduction")
        if self.time_percent is not None or self.depth_percent is not None:
            raise ValueError(f"a {self.kind} storm takes its pattern from storm.pattern, not time_percent")
        if self.kind == DEPTH_STORM and (self.depth_grid is not None or self.depth_mm <= 0.0):
            raise ValueError("a depth storm needs storm.depth_mm above zero; a raster of depths is kind 'depth_grid'")
        if self.kind == DEPTH_GRID_STORM and (self.depth_grid is None or self.depth_mm != 0.0):
            raise ValueError("a depth_grid storm needs storm.depth_grid, and takes its depths from it, not depth_mm")
        pattern = self.pattern
        if pattern is None:
            return
        if pattern.kind == PATTERN_SCS and self.duration_min != SCS_DURATION_MIN:
            raise ValueError(
                f"an SCS type {pattern.scs_type} pattern is the NRCS 24-hour distribution: set storm.duration_min "
                f"{SCS_DURATION_MIN:g}, or give the curve as a table in percent to stretch it"
            )
        spans = pattern.values.duration_min() if pattern.values is not None else None
        if spans is not None and abs(spans - self.duration_min) > 1e-9 * self.duration_min:
            raise ValueError(
                f"the pattern ends at {spans:g} min and storm.duration_min is {self.duration_min:g}: make them agree, "
                "or give the pattern's times in percent of the duration"
            )

    @model_validator(mode="after")
    def _pattern(self) -> Storm:
        if self.kind == "hypothetical" and (self.time_percent is None or self.depth_percent is None):
            raise ValueError("a hypothetical storm needs time_percent and depth_percent")
        if self.kind in OBSERVED_STORMS and self.depth_grid is not None:
            raise ValueError(f"a {self.kind} storm takes no depth grid: it is the rain itself")
        if self.kind == "hyetograph" and self.arf is not None:
            raise ValueError("a hyetograph takes no area reduction: it is the rain itself, at one area")
        if self.kind == "hyetograph":
            self._check_hyetograph()
        if self.kind == "gridded" and self.rain_file is None:
            raise ValueError("a gridded storm needs rain_file")
        if self.kind == GAUGE_STORM:
            if self.gauges is None:
                raise ValueError("a gauges storm needs storm.gauges")
            if self.arf is not None or self.depth_grid is not None:
                raise ValueError("a gauges storm takes no area reduction and no depth grid: it is the rain itself")
        if self.arf_factor is not None:
            self._check_given_factor()
        return self

    def _check_given_factor(self) -> None:
        if self.arf is not None or self.storm_area_km2 is not None:
            raise ValueError(
                "storm.arf_factor is a given area reduction: leave out storm.arf and storm.storm_area_km2, or the "
                "factor; not both"
            )
        if self.kind not in GIVEN_FACTOR_STORMS:
            raise ValueError(
                f"a {self.kind} storm takes no area reduction: storm.arf_factor applies to a uniform, hypothetical or "
                "gridded storm"
            )

    def _check_hyetograph(self) -> None:
        ends, depths = self.hyetograph_min, self.hyetograph_mm
        if not ends or not depths or len(ends) != len(depths):
            raise ValueError("a hyetograph needs hyetograph_min and hyetograph_mm, one depth per period")
        if ends[0] <= 0.0 or any(b <= a for a, b in itertools.pairwise(ends)):
            raise ValueError("hyetograph_min must rise from above zero: each value closes a period")
        if min(depths) < 0.0 or sum(depths) <= 0.0:
            raise ValueError("hyetograph_mm cannot go below zero and must hold some rain")


ENTRY_POINT, ENTRY_WADI, ENTRY_EDGE = "point", "wadi", "edge"
EntryRule = Literal["point", "wadi"]
"""Where lumped water enters the grid: at the point given, or on the wadi clear above every line (W41)."""
InflowEntryRule = Literal["point", "wadi", "edge"]
"""An inflow's rule: those two, or on the edge of the catchments it brings in that the mesh leaves out (W105)."""


class Subbasin(_Part):
    """A subbasin of the job. Lumped: its hydrograph enters at ``outlet`` and its polygon masks the rain."""

    name: str
    mode: Literal["lumped", "2d"] = "lumped"
    outlet: tuple[float, float] | None = Field(None, description="Where a lumped hydrograph enters, m")
    entry: EntryRule = Field(
        ENTRY_POINT,
        description="'point' enters at outlet as given. 'wadi' enters at the wadi outlet of the subbasin's polygon on "
        "the run's grid, the cell of largest drainage area inside the polygon eroded by hydrology.entry_erode_m, moved "
        "up the wadi until the cells it reaches are clear of every result and hand-back line; outlet is kept for a "
        "subbasin without a polygon. An HMS import writes 'wadi', because HMS icons are schematic",
    )
    curve_number: float | None = Field(None, gt=0.0, le=100.0, description="CN of a 2D subbasin")
    parameters: dict[str, float] | None = Field(
        None,
        description="Values that stand in for a generated subbasin's, by name (lag_minutes, curve_number, area_km2): "
        "a scenario on basin.json without editing it; the run folder's config holds them",
    )
    storm_area_km2: float | None = Field(
        None,
        gt=0.0,
        description="Area at which storm.arf is read for this lumped subbasin's rain, in place of storm.storm_area_km2: "
        "a subbasin above a dam at the dam's drainage area, as HMS's depth-area analysis at the dam reads it. The 2D "
        "cells and the other subbasins keep the storm's own area. Needs storm.arf; a depth-area study refuses it",
    )

    @model_validator(mode="after")
    def _own_area(self) -> Subbasin:
        if self.storm_area_km2 is not None and self.mode != "lumped":
            raise ValueError(
                f"subbasin {self.name}: storm_area_km2 sets a lumped subbasin's own storm area; a 2D subbasin's rain "
                "falls on the cells, at the storm's area"
            )
        return self


class Inflow(_Part):
    """A hydrograph entering at a point: from ``element`` of the lumped network, or from the table."""

    name: str
    x: float = Field(description="Easting, m")
    y: float = Field(description="Northing, m")
    element: str | None = Field(None, description="Lumped element whose outflow enters here")
    entry: InflowEntryRule = Field(
        ENTRY_POINT,
        description="'point' enters at x, y. 'wadi' starts there and moves up the wadi until the cells it reaches are "
        "clear of every result and hand-back line; a generated basin's inflows are 'wadi'. 'edge' enters at the pour "
        "point of the catchments it brings in that the mesh leaves out (grid.exclude_lumped): the lowest cell on "
        "their whole edge, the wadi just below a dam, wherever x, y lies; with none left out it enters at x, y. "
        "hydrology.lumped_entry 'network' writes it at a last point (W105)",
    )
    times_s: list[float] | None = Field(None, description="Table times, s")
    flows: list[float] | None = Field(None, description="Table discharges, m3/s")
    enters: bool = Field(
        True,
        description="False: the element's water leaves the model there, as at an HMS sink, and nothing enters the grid; "
        "its series is written and the lumped subbasins above it count as carried (hydrology.lumped_entry 'network' "
        "writes it at an outlet of the network, W88)",
    )

    @model_validator(mode="after")
    def _source(self) -> Inflow:
        table = self.times_s is not None and self.flows is not None
        if table == (self.element is not None):
            raise ValueError(f"inflow {self.name} needs either element or times_s and flows")
        if table and len(self.times_s) != len(self.flows):
            raise ValueError(f"inflow {self.name}: one flow per time")
        if not self.enters and self.element is None:
            raise ValueError(f"inflow {self.name}: only an element's water can leave the model instead of entering")
        return self


class Handback(_Part):
    """A line where 2D flow leaves the grid and enters a lumped element, whose route runs during the 2D run.

    Inside the grid the line is a sink: its cells stay dry and take what reaches them from either side. A boundary
    that follows the level would pass water on to the cells beyond it, and that water would miss the reach.
    """

    name: str
    coordinates: list[tuple[float, float]] = Field(description="Polyline across the flow, m", min_length=2)
    element: str = Field(description="Lumped element that receives what crosses the line")
    snap_m: float = Field(
        150.0, ge=0.0, le=5000.0, description="A line this far off the active cells still opens the nearest, m"
    )
    min_share: float = Field(
        0.6,
        ge=0.0,
        le=1.0,
        description="A line opening less of the domain than this share of its length draws a warning",
    )


REACH_HMS, REACH_CONSERVING, REACH_MUSKINGUM = "hms", "conserving", "muskingum"
ReachRouting = Literal["hms", "conserving", "muskingum"]


class MuskingumReach(_Part):
    """K, X and the number of subreaches of one reach routed by Muskingum (W89)."""

    reach: str = Field(description="The reach's name in the HMS basin file or in basin.json")
    k_hours: float = Field(gt=0.0, le=1000.0, description="Muskingum K, the travel time of the flood wave, hours")
    x: float = Field(
        ge=0.0,
        le=0.5,
        description="Muskingum X: 0 is the most attenuation, 0.5 none. HEC-HMS takes 0 to 0.5",
    )
    subreaches: int = Field(
        1,
        ge=1,
        le=10000,
        description="Equal parts the reach is routed in, each with K / subreaches and the same X; about K over the "
        "lumped step. A part is stable while 2KX <= step <= 2K(1-X); outside it the run warns and routes as given, "
        "as HEC-HMS does",
    )


LUMPED_AT_OUTLETS, LUMPED_ON_NETWORK = "outlet", "network"


class Hydrology(_Part):
    """Subbasins, their polygons and the lumped network. Every path is optional: rain-on-grid needs none."""

    hms_basin: str | None = Field(None, description="HEC-HMS .basin file of the lumped network")
    reach_routing: ReachRouting = Field(
        REACH_HMS,
        description="Muskingum-Cunge of every reach, from an HMS file or a generated basin. 'hms' replicates HEC-HMS "
        "4.12 to printed precision and does not conserve volume: 0.2 % on a 26 km reach over a 24 h flood, up to "
        "1.9 x on a 20-minute one. 'conserving' is the mass-conservative, storage-consistent variable-parameter "
        "scheme of Todini (2007): the routed volume equals the inflow volume to round-off, on the same cells and "
        "sub-steps. 'muskingum' routes every such reach by Muskingum, as HEC-HMS 4.12 computes it, with the K, X and "
        "subreaches of hydrology.muskingum: constant numbers, right at the flood they were set for and drifting from "
        "Muskingum-Cunge as the flood grows or shrinks (W89). A reach with no K and X stops an HMS run by name, and "
        "on a generated basin leaves the reach out, its water running on the 2D grid. A reach the HMS file already "
        "routes by Muskingum keeps that method under any of the three",
    )
    muskingum: list[MuskingumReach] = Field(
        [],
        description="K, X and subreaches by reach, for reach_routing 'muskingum'. 'wadi2d muskingum' proposes them "
        "from each reach's section or length; a proposal is shown and nothing is taken from it unless it is written "
        "here",
    )
    reach_manning_n: float | None = Field(
        None,
        gt=0.0,
        le=1.0,
        description="Manning n of every reach of a generated basin (hydrology.basin_json), in place of what 'wadi2d "
        "basin' read from Terrain's Manning along the reach, which is the wadi bed's n of the 2D cells, not a lumped "
        "reach's; None keeps the file's. The owner's HEC-HMS model of Block 2 routes its reaches at 0.1 (W1, W106). An "
        "HMS basin's reaches keep their own",
    )
    reach_manning: dict[str, float] = Field(
        {},
        description="Manning n by reach of a generated basin, over reach_manning_n and the file's (W106)",
    )
    generated_entry: Literal["routes", "last_points", "outlets"] = Field(
        "routes",
        description="What a generated basin (hydrology.basin_json) runs lumped and where its water enters the grid. "
        "'routes', as always: every complete subbasin lumped unless listed 2d, the reaches and reservoirs routing where "
        "they are defined, the water entering at the junctions where they are not, a hand-back where 2D water meets a "
        "routed reach. 'last_points' (Hybrid Lumped, W106): only the subbasins at or above a last point "
        "(hydrology.last_points; every dam by default) are lumped, the rest rain on the grid; the network routes them "
        "down to the lowest last point on their way, whose outflow enters the grid there (entry 'edge': on the edge of "
        "the catchments left out, grid.exclude_lumped), and nothing below a last point is lumped. 'outlets' (Hybrid "
        "2D, W106): the same subbasins lumped, each entering the grid at its own outlet (entry 'wadi', inside its own "
        "polygon, so a dam's own subbasin enters the pool above the crest); no reach and no reservoir is routed "
        "lumped: the grid routes the water, the dams as pools behind their crest lines, and a lumped curve reads every "
        "subbasin at the drainage area of its first last point. An HMS basin reads lumped_entry instead",
    )
    lumped_entry: Literal["outlet", "network"] = Field(
        LUMPED_AT_OUTLETS,
        description="Where an HMS basin's lumped water enters the grid. 'outlet': each lumped subbasin at its own outlet, "
        "the grid routes it from there. 'network': it stays on the HMS reaches, junctions and reservoirs while only "
        "lumped subbasins drain to them, and enters where a rain-on-grid subbasin's water first joins, at that "
        "element's icon or an inflow the job gives from it; at an outlet of the network it leaves the model, as in "
        "HMS. With grid.exclude_lumped the catchments it carries leave the 2D mesh (W88). The water stops at the "
        "lowest last point on its way (hydrology.last_points) and enters there, on the edge of the catchments it "
        "brings in (W105)",
    )
    last_points: list[str] | None = Field(
        None,
        description="Where the lumped model ends (his rule of 2026-11-16, W105): None is every dam of the lumped "
        "network (an HMS reservoir, a generated basin's dam); a list names them all, dams and junctions alike, and [] "
        "none. With lumped_entry 'network' the lumped water enters the grid at the lowest last point on its way, "
        "never further down a reach. With the lumped part of storm.area_reduction a curve, a lumped subbasin that "
        "enters the grid at its own outlet (the grid routes it from there, Hybrid 2D) is read at the drainage area of "
        "the first last point at or below it: one factor per dam, since the 2D routing runs once. A subbasin the "
        "network carries to an entry is read at that entry's area, and every element reported at its own (W98)",
    )
    arf_by_element: bool = Field(
        False,
        description="A lumped-only run (run.lumped_only): every element of the network read at the area-reduction "
        "table of its own drainage area, HMS's depth-area analysis: its sub-network run again with the storm area "
        "set to that area. Needs storm.arf; refused on a run with a 2D part, where one rain falls on the grid (W88)",
    )
    hms_project: str | None = Field(
        None, description="The .hms file, for paired tables; None takes the one beside the basin file"
    )
    hms_sqlite: str | None = Field(None, description="The basin .sqlite holding the subbasin polygons")
    basin_json: str | None = Field(
        None,
        description="basin.json of a basin generated by 'wadi2d basin'; the lumped network and the polygons come from it "
        "and from basin.gpkg beside it. Subbasins are lumped unless listed as 2d or lacking a parameter; inflows and "
        "hand-backs are built from the junction routes",
    )
    polygons: str | None = Field(None, description="GeoJSON of subbasin polygons with a 'name' property")
    time_step_min: float = Field(5.0, gt=0.0, le=60.0, description="Step of the lumped engine, minutes")
    curve_number: float | None = Field(
        None, gt=0.0, le=100.0, description="CN of 2D cells without a better source; None means no losses"
    )
    cn_override: CurveOverride | None = Field(
        None,
        description="CN in place of the CN grid's, the job's and the basin file's, on rain-on-grid cells and lumped "
        "subbasins alike: by land-use class, by CN value range, or by subbasin (W96). None leaves every CN as it was",
    )
    subbasins: list[Subbasin] = []
    inflows: list[Inflow] = []
    handbacks: list[Handback] = []
    inject_radius: float = Field(
        30.0, ge=0.0, le=1000.0, description="Cells this close to an inflow point receive it, m"
    )
    inject_min_depth: float = Field(
        0.1, ge=0.0, le=5.0, description="Cells below this level count as dry for an inflow, m"
    )
    inject_max_offset: float = Field(
        200.0,
        ge=0.0,
        le=5000.0,
        description="An inflow point farther than this from the domain is refused, m",
    )
    entry_erode_m: float = Field(
        80.0,
        ge=0.0,
        le=2000.0,
        description="A 'wadi' entry looks for its wadi outlet this far inside the subbasin's polygon, m: W1's validated "
        "mode (b) rule, so the entry lies above a dam line drawn on the polygon's edge",
    )
    entry_snap_m: float = Field(
        500.0,
        ge=0.0,
        le=5000.0,
        description="With catchments left out of the mesh (grid.exclude_lumped), an entry whose point lies in them "
        "moves to the lowest active cell on their edge within this distance, m: the wadi just outside. None within "
        "it stops the run",
    )
    overlap_share: float = Field(
        0.01,
        ge=0.0,
        le=1.0,
        description="Two subbasin polygons sharing more than this share of the smaller stop the run: a cell never "
        "gets two rainfalls. Less is a sliver along a digitised edge, warned and masked once",
    )

    @model_validator(mode="after")
    def _handback_names(self) -> Hydrology:
        names = [h.name for h in self.handbacks]
        if len(set(names)) != len(names):
            raise ValueError("hand-back names must differ: results are kept by name")
        if self.basin_json is not None and self.hms_basin is not None:
            raise ValueError("one lumped network per job: hydrology.basin_json or hydrology.hms_basin, not both")
        reaches = [m.reach for m in self.muskingum]
        if len(set(reaches)) != len(reaches):
            raise ValueError("hydrology.muskingum names a reach twice")
        if self.last_points is not None and len(set(self.last_points)) != len(self.last_points):
            raise ValueError("hydrology.last_points names an element twice")
        if reaches and self.reach_routing != REACH_MUSKINGUM:
            raise ValueError(
                f"hydrology.muskingum gives K and X for {reaches} but hydrology.reach_routing is "
                f"{self.reach_routing!r}: set it to {REACH_MUSKINGUM!r}, or the numbers would be ignored"
            )
        if self.basin_json is None and self.generated_entry != "routes":
            raise ValueError(
                f"hydrology.generated_entry {self.generated_entry!r} is for a generated basin (hydrology.basin_json); "
                "an HMS basin's lumped water is placed by hydrology.lumped_entry"
            )
        if self.basin_json is not None and self.lumped_entry == LUMPED_ON_NETWORK:
            raise ValueError(
                "hydrology.lumped_entry 'network' is for an HMS basin: a generated basin's lumped water already follows "
                "its reaches where they are defined and enters at the junctions where they are not"
            )
        return self


class Transmission(_Part):
    """Dry-bed transmission loss on 2D routing cells: a rate over the wetted bed, as HEC-HMS's percolation method."""

    enabled: bool = Field(False, description="Off leaves every number as it was")
    rate_mm_h: float = Field(
        25.0, gt=0.0, le=2000.0, description="Infiltration into the wetted bed, mm/h"
    )
    max_depth_mm: float | None = Field(
        None, gt=0.0, description="Total a square metre of bed can take, mm; None means no limit"
    )
    min_depth_m: float = Field(
        0.1,
        ge=0.0,
        le=10.0,
        description="Level above a cell's lowest point that makes it a channel cell, m; thin sheet flow keeps its CN",
    )
    water_share: float = Field(
        0.5, gt=0.0, le=1.0, description="Most of a cell's water one source window may take"
    )
    area: str | None = Field(None, description="Polygons of the bed it applies to; None means every cell")


class ArfStudy(_Part):
    """The depth-area study: one run per storm area, each design point reading its own drainage area."""

    areas_km2: list[float] = Field([], description="Storm areas, km2; empty means log-spaced")
    n_areas: int = Field(6, ge=2, le=32, description="Log-spaced storm areas")
    area_min_km2: float = Field(10.0, gt=0.0, description="Smallest log-spaced storm area, km2")
    area_max_km2: float = Field(600.0, gt=0.0, description="Largest log-spaced storm area, km2")
    exact_points: bool = Field(False, description="Add each design point's drainage area as a storm area")
    bracket: bool = Field(
        False,
        description="Storm areas from the smallest to the largest drainage area of the design lines and of the lumped "
        "elements that take 2D water, log-spaced; areas_km2 and the log-spaced settings are then not used",
    )
    bracket_ratio: float = Field(
        2.0, gt=1.0, le=100.0, description="Widest ratio of neighbouring bracketing storm areas, unless bracket_max caps them"
    )
    bracket_max: int = Field(6, ge=2, le=32, description="Most bracketing storm areas")
    by_arf_step: bool = Field(
        False,
        description="Storm areas from the smallest to the largest drainage area of the design lines and of the lumped "
        "elements that take 2D water, placed so the storm's area-reduction factor changes by at most arf_step_max "
        "between neighbouring runs; areas_km2, the log-spaced and the bracketing settings are then not used",
    )
    arf_step_max: float = Field(
        0.05, gt=0.0, lt=1.0, description="Largest change of the area-reduction factor between neighbouring storm-area runs"
    )
    accumulation: str | None = Field(
        None,
        description="Flow accumulation raster: the composite map's drainage area per cell, and the drainage area of a "
        "line read after the study",
    )
    accumulation_units: Literal["cells", "km2"] = "cells"
    composite: bool = Field(
        True, description="Write the composite maps when accumulation is given; False keeps the raster for lines alone"
    )

    @model_validator(mode="after")
    def _one_rule(self) -> ArfStudy:
        if self.by_arf_step and self.bracket:
            raise ValueError("arf: choose bracket or by_arf_step, not both")
        return self


class Run(_Part):
    duration_s: float = Field(3600.0, ge=1.0, le=2.6e6, description="Simulated time, s")
    backend: Literal["auto", "gpu", "cpu"] = "auto"
    source_every_s: float = Field(
        30.0, ge=1.0, le=600.0, description="Step at which rain and inflows are refreshed, s"
    )
    checkpoint_every_s: float = Field(
        300.0, ge=0.0, le=86400.0, description="Wall seconds between checkpoints; 0 disables"
    )
    balance_every: int = Field(
        8, ge=1, le=64, description="Kept so old jobs load; the balance now counts every step"
    )
    estimate_depth: float = Field(
        7.5,
        gt=0.0,
        le=50.0,
        description="Deepest flowing cell assumed by --dry-run, m; Block 2 at 20 m gave 7.5",
    )
    estimate_speed: float = Field(
        8.0, ge=0.0, le=25.0, description="Fastest flow assumed by --dry-run, m/s; Block 2 at 20 m gave 8"
    )
    estimate_wave: float = Field(
        1.3,
        ge=1.0,
        le=10.0,
        description="Real wave speed over u + sqrt(g h), the wet plan share raises it; Block 2 whole catchment at 20 m gave 1.3",
    )
    estimate_overhead: float = Field(
        1.5, ge=1.0, le=10.0, description="Real step cost over the flat-bed probe; Block 2 at 20 m gave 1.5"
    )
    lumped_only: bool = Field(
        False,
        description="Run the lumped network alone, the HMS way: no grid, no tables, no 2D solver; every element's "
        "inflow and outflow written as a series, the network as map layers. A run whose domain lies wholly under "
        "catchments left out of the mesh runs this way too (W88)",
    )
    model_type: ModelType | None = Field(
        None,
        description="The kind of run, saved so the dock shows its sections (W96): '2d', rain on the grid and no lumped "
        "part; 'lumped', the lumped network alone (sets run.lumped_only when the job does not); 'hybrid_lumped', lumped "
        "catchments left out of the mesh (sets grid.exclude_lumped when the job does not); 'hybrid_2d', lumped "
        "catchments whose cells stay in the mesh. Checked against the rest of the job and refused in words where it "
        "does not fit. None: the job runs as before, its type read from it (wadi2d.config.model_type)",
    )


LAG_KIRPICH, LAG_NRCS, LAG_HMS_KIRPICH = "kirpich", "nrcs", "hms_kirpich"


class BasinSettings(_Part):
    """What ``wadi2d basin`` needs beyond the job: a part of the job, so the run folder records how its basin was made.

    The run never reads it: ``job_hash`` leaves it out, and the basin file's own bytes are what a checkpoint must match.
    """

    lag_method: Literal["kirpich", "nrcs", "hms_kirpich"] = Field(
        LAG_KIRPICH,
        description="Lag of a generated subbasin. 'kirpich': 0.6 x Kirpich's time of concentration, L^0.77 / (52 S^0.385) "
        "minutes, on the 10-85 flow path (three quarters of the longest path) and its slope: the owner's HEC-HMS practice, "
        "the rule the 18 lags of the Block 2 HMS model follow to 0.3 %. 'nrcs': the NRCS watershed lag (NEH 630 chapter 15) "
        "on the longest flow length, the curve number and the mean land slope. 'hms_kirpich': the older name of 'kirpich'. "
        "On Block 2 at 100 yr, NRCS gave 1.05 to 1.58 x the HMS peaks at the five dams and Kirpich 0.88 to 0.98; no gauge "
        "says which is right. Applied when the basin is generated: generate again after changing it",
    )
    stream_threshold_km2: float | None = Field(
        10.0, gt=0.0, description="Drainage area that starts a stream, km2; None breaks at the pour points only"
    )
    analysis_pixel: float | None = Field(
        None, gt=0.0, le=100.0, description="Pixel of the delineation, m; None takes mesh.analysis_pixel"
    )
    max_pixels: int = Field(
        400_000_000, ge=1, description="Largest analysis raster, pixels; a bigger one asks for a coarser pixel"
    )
    snap_m: float = Field(
        100.0, ge=0.0, le=5000.0, description="Reach of a pour point towards the nearest stream, m; 0 keeps its pixel"
    )
    min_reach_m: float = Field(
        100.0, ge=0.0, le=5000.0, description="A shorter link gets no reach: its junctions join directly, m"
    )
    min_subbasin_km2: float = Field(
        0.05, ge=0.0, description="A smaller local catchment joins a neighbour draining to the same junction, km2"
    )
    min_slope: float = Field(1.0e-4, gt=0.0, le=0.1, description="Floor of a reach slope, m/m")
    min_raster_share: float = Field(
        0.9, gt=0.0, le=1.0, description="Share of an element a raster must cover for its mean to count"
    )
    section_spacing_m: float = Field(100.0, gt=0.0, le=5000.0, description="Cross-sections along a reach, m")
    section_half_width_m: float = Field(
        500.0, gt=0.0, le=10000.0, description="Reach of a cross-section from the stream, m"
    )
    section_depth_m: float = Field(
        4.0, gt=0.0, le=50.0, description="Depth above the bed over which the trapezoid is fitted, m"
    )
    section_depths: int = Field(9, ge=3, le=33, description="Depths of the width curve of a section")
    section_search_m: float = Field(
        30.0, ge=0.0, le=500.0, description="How far from the D8 line the bed of a section is looked for, m"
    )
    reservoir_step_m: float = Field(0.5, gt=0.0, le=20.0, description="Rows of a reservoir table, m")
    reservoir_top_m: float = Field(
        10.0, gt=0.0, le=100.0, description="Reservoir table above the dam crest, m"
    )
    dam_min_km2: float = Field(
        1.0, ge=0.0, description="A crest line draining less is a saddle dam: it makes no node, km2"
    )
    wall_raise_m: float = Field(
        100.0,
        gt=0.0,
        le=10000.0,
        description="A delineation wall with no level of its own raises the ground under it by this much, m (W73), after "
        "HEC-HMS's sharp raise",
    )
    dam_join_m: float = Field(
        50.0, ge=0.0, le=2000.0, description="A spillway this close to a crest line belongs to that dam, m"
    )
    handback_span: float = Field(
        1.5,
        ge=1.0,
        le=10.0,
        description="Length of the hand-back line built at a junction with a reach below, as a multiple of the valley "
        "width at section_depth_m above the bed of that reach",
    )
    handback_min_cells: int = Field(
        4, ge=1, le=64, description="A built hand-back line is at least this many cells long, whatever the valley width"
    )


class DomainSettings(_Part):
    """What ``wadi2d domain`` needs beyond the job (W97): completing a drawn outline with the catchments draining into
    it, and aligning an outline to catchment polygons. Not part of a job; the delineation's pixel and stream threshold
    are the job's ``basin`` settings, so the domain and a generated basin read the same D8 lines."""

    keep_m: float = Field(
        50.0,
        gt=0.0,
        le=1000.0,
        description="An edge of the outline this close to a kept line (a boundary line of the job or a line given) is "
        "drawn exactly and stays as drawn: water leaving across it is a downstream edge, water arriving across it is "
        "not added, m",
    )
    outlet_reach_m: float = Field(
        1000.0,
        ge=0.0,
        le=20000.0,
        description="W107, a trim: water that leaves the outline and crosses a kept line within this distance of where "
        "it left reaches a way out of the model, so that edge is a downstream edge drawn short of its boundary line "
        "(his rough Block 2 outline ran 0.1 to 0.7 km off the coast line) and its ground stays, m",
    )
    margin_m: float = Field(
        5000.0,
        gt=0.0,
        le=200000.0,
        description="First reach of the delineation beyond the outline, m; doubled while a catchment runs to the edge "
        "of the window, up to the DEM's own edge",
    )
    align_tolerance_m: float = Field(
        100.0,
        gt=0.0,
        le=5000.0,
        description="Aligning to catchments: a band between the outline and the catchments' outer edge narrower than "
        "twice this is removed, a band of catchment just outside the outline as narrow is added, m",
    )
    join_m: float = Field(
        1.0, ge=0.0, le=100.0, description="Gaps between catchment polygons narrower than twice this are closed, m"
    )


class SnapRow(_Part):
    """A corridor row that lies on a breakline: the row index into the offsets, and the line, or the pieces of it
    (a bank found in parts) as a list of lines."""

    row: int = Field(ge=0)
    coordinates: list[tuple[float, float]] | list[list[tuple[float, float]]] = Field(
        min_length=1, description="The line the row lies on, m, or several lines each of two points or more"
    )

    @model_validator(mode="after")
    def _points(self) -> SnapRow:
        parts = self.coordinates if self.coordinates and isinstance(self.coordinates[0][0], (list, tuple)) else [self.coordinates]
        if any(len(part) < 2 for part in parts):
            raise ValueError(f"snapped row {self.row}: every line needs two points or more")
        return self


class CorridorSpec(_Part):
    """A strip of cells aligned with a line (W45): stations along the centre line, rows at the offsets across it,
    positive to the left of the line's direction; the snapped rows take the ground of their lines. With the floor's
    edges given instead, the corridor is ragged: cells of cell_m across at whole multiples of it either side of the
    centre, as many at each station as fit out to the nearest edge on that side, one at least."""

    name: str
    centre: list[tuple[float, float]] = Field(min_length=2, description="The centre line, m")
    offsets: list[float] = Field([], description="Row offsets across, m, ascending; empty for a ragged corridor")
    snap: list[SnapRow] = []
    edges_left: list[list[tuple[float, float]]] | None = Field(None, description="The floor's left edge, as lines, m")
    edges_right: list[list[tuple[float, float]]] | None = Field(None, description="The floor's right edge, as lines, m")
    cell_m: float | None = Field(None, gt=0.0, description="Cell across of a ragged corridor, m")
    max_cells: int = Field(12, ge=1, le=64, description="Cells on one side of a ragged corridor at most")

    @model_validator(mode="after")
    def _ascending(self) -> CorridorSpec:
        ragged = self.edges_left is not None or self.edges_right is not None
        if ragged:
            if self.edges_left is None or self.edges_right is None or self.cell_m is None:
                raise ValueError(f"corridor {self.name}: a ragged corridor needs edges_left, edges_right and cell_m")
            if any(len(part) < 2 for part in self.edges_left + self.edges_right):
                raise ValueError(f"corridor {self.name}: every edge line needs two points or more")
            return self
        if len(self.offsets) < 2:
            raise ValueError(f"corridor {self.name}: offsets need two values or more")
        if any(b <= a for a, b in zip(self.offsets, self.offsets[1:], strict=False)):
            raise ValueError(f"corridor {self.name}: offsets must ascend")
        if any(r.row >= len(self.offsets) for r in self.snap):
            raise ValueError(f"corridor {self.name}: a snapped row is beyond the offsets")
        return self


STRIP_LINE_KINDS = ("stream", "breakline")


class StripLine(_Part):
    """A line with aligned cells of its own, as a HEC-RAS breakline is set (W109, his request of 2026-11-17): a line of
    his own, or one of Suggest's he edited. The centre generator only (``strips.generator: centres``). A ``stream``
    is a guide line, smoothed where it turns too sharply for a 4-sided cell, its rows repeated out to the floor of
    its wadi unless ``rows`` says how many; a ``breakline`` is followed exactly as drawn, with ``rows`` cells each side
    (the pair and ``strips.hard_rows`` by default). Either way the line is a chain of faces with 4-sided cells either
    side; its faces read the ground along them from the sub-grid tables, so it is no wall: a wall or a crest is a
    terrain object. Beyond its rows the cells are the squares of ``grid.dx``: a line's cells are never coarser."""

    name: str = Field("", description="Name in reports; empty gives its number")
    coordinates: list[tuple[float, float]] = Field(description="Line, m", min_length=2)
    kind: Literal["stream", "breakline"] = Field("stream", description="'stream': a smoothed guide line, rows out to the floor; 'breakline': followed as drawn, fixed rows")
    cell_across_m: float | None = Field(
        None, gt=0.0, le=1000.0, description="Cell across the line, m; None takes grid.dx, and no more than grid.dx is taken"
    )
    cell_along_m: float | None = Field(
        None, gt=0.0, le=1000.0, description="Cell along the line (station spacing), m; None takes grid.dx, no more than grid.dx"
    )
    rows: int | None = Field(
        None, ge=1, le=12,
        description="Cells each side of the line, the one on the line counted; None: out to the floor for a stream, "
        "1 + strips.hard_rows for a breakline",
    )
    enforce: bool = Field(
        False,
        description="Placed before every other line and never giving way to one (the crests and walls of the terrain "
        "objects still come first); off, the line ranks by priority",
    )
    priority: float | None = Field(
        None,
        description="Placing order among the lines that are not enforced, higher first; the automatic streams carry "
        "their drainage area in km2; None places the line before every automatic stream",
    )


class Strips(_Part):
    """Strips of cells aligned with breaklines inside the square tiles (W45). Off, a job runs as before."""

    enabled: bool = Field(False, description="Corridors of cells aligned with breaklines inside the square grid")
    generator: Literal["rings", "centres"] = Field(
        "rings",
        description="How the aligned cells are made. 'rings': corridors of quads along each line with gap triangles"
        " to the squares (W45). 'centres': cells from their centres as a Voronoi diagram (W46, his rules of"
        " 2026-11-08): every breakline a chain of faces with 4-sided cells either side, rows repeated outward to the"
        " bank, polygons of up to max_faces in the transition, no triangle; lines ranked by drainage area, hard lines"
        " (crests, walls) first, a tributary stopping short of the main stream",
    )
    min_area_fraction: float = Field(
        0.4, gt=0.0, le=1.0, description="Centres: a cell under this share of a square merges into its neighbours by losing a centre"
    )
    max_faces: int = Field(8, ge=4, le=16, description="Centres: faces per cell at most, HEC-RAS's 8; a cell over it loses its centre")
    clearance_cells: float = Field(
        2.0, ge=0.5, le=4.0,
        description="Centres: a lower line's station whose cell centres would land within this many cells of a higher"
        " line's ends it there; at two, a cell of the band always separates a tributary's cells from the main stem's"
        " rows, and the main keeps every cell aligned to it (his rule of 2026-11-08)",
    )
    relax_rounds: int = Field(2, ge=0, le=10, description="Centres: rounds of moving the band's lattice centres to their cell's centroid")
    hard_rows: int = Field(1, ge=0, le=6, description="Centres: rows of cells beyond the pair on each side of a hard line (a crest, a wall)")
    gorge_rows: int = Field(
        0, ge=0, le=12,
        description="Centres: cells across the bed of a channel narrower than the pair of cells on its line (W52)."
        " Where the ground stands gorge_wall_m above the bed inside the pair's own cell on both sides of a stream,"
        " the bed between those walls is cut into this many rows of 4-sided cells, half each side of the line, longer"
        " along the flow than across, with one cell beyond each wall taking the rest of the pair's cell; refining the"
        " grid otherwise leaves exactly two cells across such a channel at every cell size (W48). An even number:"
        " the line stays a chain of faces. Published practice asks for 3 to 7 cells across a channel (HEC-RAS 5 to"
        " 7, TUFLOW 3 to 4 with sub-grid sampling, ARR Project 15 at least 5, SEPA 3 to 4). Narrow cells shorten the"
        " explicit step in proportion to their width. 0 leaves the pair as it is",
    )
    gorge_wall_m: float = Field(
        3.0, gt=0.0, le=50.0,
        description="Centres, gorge rows: the ground this high above the bed, read on the DEM's own pixels along each"
        " station's line, is the wall; the rows span the bed between the two walls, m",
    )
    gorge_cell_min_m: float = Field(
        2.0, gt=0.0, le=100.0,
        description="Centres, gorge rows: no row narrower than this, m (a few DEM pixels); a narrower bed gets fewer rows",
    )
    corridors: list[CorridorSpec] = Field([], description="Corridors given outright; empty, they come from the banks file")
    banks: str | None = Field(
        None, description="The Suggest breaklines GeoPackage (breaklines and thalwegs layers): a corridor per bank pair"
    )
    centre: Literal["pairs", "thalweg"] = Field(
        "pairs",
        description="From the banks file, 'pairs' builds a corridor on the mid-line of each left and right bank pair;"
        " 'thalweg' builds it on the thalweg itself between the banks, a thalweg with banks on both sides along under"
        " half its length keeping the squares (his direction of 2026-11-07: the centre lines drive the cells, the"
        " floor's edges say how far they repeat)",
    )
    fixed_cells: bool = Field(
        True,
        description="On the thalweg: cells of cell_min_m across repeated at whole multiples of it out to the floor's"
        " edge on each side, as many as fit at each station, so every cell has that width and the corridor's edge"
        " steps with the floor (his word: not varying cell sizes); off, the rows span the median width and stretch"
        " with it, the edge rows snapped to the banks",
    )
    cell_min_m: float = Field(
        20.0, gt=0.0, le=500.0,
        description="Smallest cell across a corridor from the banks file, m: a narrow wadi gets no finer cells than"
        " this, since the smallest cells set the time step (his rule of 2026-11-07)",
    )
    cell_max_m: float = Field(
        50.0, gt=0.0, le=1000.0, description="Largest cell across a corridor from the banks file, m: a wide wadi gets no coarser cells than this"
    )
    width_fraction: float = Field(
        0.25, gt=0.0, le=1.0,
        description="Cell across as a share of the wadi width between its banks, before the two bounds; 0.25 is four cells across",
    )
    rows_outside: int = Field(
        1, ge=1, le=4,
        description="Rows of cells beyond each bank, at the across size, so the bank's faces lie inside the corridor and"
        " the join to the squares does not",
    )
    min_length_m: float = Field(300.0, ge=20.0, description="A corridor from the banks file shorter than this is not built, m")
    substeps: int = Field(
        0, ge=0, le=64,
        description="The strip takes up to this many steps of its own inside one step of the squares, the squares'"
        " step capped at this multiple of the strip's; 1 steps both together at the smaller step; 0 chooses: 8 on a"
        " grid of two million squares or more, where the squares' step is the cost, else 1",
    )
    along: float | None = Field(None, gt=0.0, description="Station spacing along a corridor, m; None takes grid.dx")
    buffer_cells: float = Field(
        0.5, ge=0.0, le=4.0, description="Lattice cells this many cells from a corridor are replaced too"
    )
    smooth: int = Field(5, ge=1, le=51, description="Running mean on the centre line, points of 10 m")
    lines: list[StripLine] = Field(
        [], description="Lines with aligned cells of their own, beside the banks file's automatic streams (W109)"
    )

    @model_validator(mode="after")
    def _cells(self) -> Strips:
        if self.cell_min_m > self.cell_max_m:
            raise ValueError("strips.cell_min_m must not exceed strips.cell_max_m")
        if self.gorge_rows % 2:
            raise ValueError("strips.gorge_rows must be even: half the rows stand each side of the line, which stays a chain of faces")
        return self


class Breaklines(_Part):
    """What the Suggest breaklines command reads the ground with (W26; the bank rules of W45). The streams, and the
    incision that makes one a defined wadi, are the mesh's (``mesh.stream_area_mid_km2``, ``mesh.incision_depth``)."""

    bank_rise_m: float = Field(
        2.0, gt=0.0, le=50.0,
        description="A bank stands where the ground is this far above the bed of the wadi, m. At 2 m it is the lip of"
        " the active channel, where his strokes and the 0.5 m depth margin of the 100-yr flood lie on Bidah; the 0.2 m"
        " margin lies about 8 m further out, near 4 to 5 m of rise (W45 bank check)",
    )
    bank_method: Literal["rise", "slope"] = Field(
        "rise",
        description="How a bank is found on the ground: 'rise', where the ground first stands bank_rise_m over the bed;"
        " 'slope', the edge of the floodplain, where the ground first climbs more than bank_slope over bank_run_m going"
        " outward and stands bank_rise_m over the bed (his rule of 2026-11-07: under 5 % is floodplain). A depth map,"
        " when given, places the banks instead of either",
    )
    bank_slope: float = Field(
        0.05, gt=0.0, le=2.0, description="For the slope method: ground climbing more than this, m/m, over bank_run_m ends the floodplain"
    )
    bank_run_m: float = Field(
        40.0, gt=0.0, le=500.0, description="For the slope method: the run the slope is read over, m; shorter reads every bar as a wall"
    )
    bank_reach_m: float = Field(
        300.0, gt=0.0, le=5000.0,
        description="How far from the thalweg a bank is looked for, m; past it that side has no bank, and the floor is plain",
    )
    bank_scarp_m: float = Field(
        1.0, gt=0.0, le=50.0,
        description="For the centre generator's floor (W46, his rule of 2026-11-08): going outward, a rise of this much"
        " within bank_scarp_run_m, read on the sub-grid pixels, is the bank where a terrace edge or a channel wall"
        " exists; the rise above the bed, bank_rise_m, decides where none does",
    )
    bank_scarp_run_m: float = Field(10.0, gt=0.0, le=500.0, description="The run the scarp is read over, m; shorter than a cell, else it is the slope again")
    bank_slope_cap: bool = Field(
        True, description="For the centre generator's floor: ground climbing more than bank_slope over bank_run_m ends the bed too, a cap on the rise"
    )
    bank_depth_map: str | None = Field(
        None,
        description="Max-depth raster of a run on this ground (maps/max_depth.tif): a bank is then the edge of the"
        " flooded course, where the depth falls under bank_depth_m for bank_dry_m across; None reads the ground rise",
    )
    bank_depth_m: float = Field(0.2, gt=0.0, le=10.0, description="Depth that counts as flooded course in the depth map, m")
    bank_dry_m: float = Field(10.0, gt=0.0, le=500.0, description="Dry stretch across that ends the flooded course, m")
    bank_offset_cells: float = Field(
        1.0, ge=0.0, le=10.0, description="A bank line stands at least this many cells from the thalweg, which keeps a row of cells of its own"
    )
    section_step_m: float = Field(10.0, gt=0.0, le=200.0, description="Spacing of the sections across a thalweg that find its banks, m")
    bank_jump_steps: float = Field(
        3.0, gt=0.0, description="A bank that moves more than this many section steps between sections starts a new line"
    )
    disc_radius_m: float = Field(
        40.0, gt=0.0, le=500.0,
        description="Top-hat disc radius: a raised feature narrower than twice this stands out of its ground, m. W5: 40 m"
        " finds 82 % of the highway at 0.5 m with the fewest lines elsewhere",
    )
    crest_height_m: float = Field(
        0.5, gt=0.0, le=50.0, description="Top-hat height that counts as a crest, m; an embankment stands 0.5 to 1 m above its fitted ground"
    )
    ground_slope_max: float = Field(
        0.15, gt=0.0, le=5.0,
        description="A crest on ground steeper than this, m/m, is the mountain's own spur and is left out; one across a defined wadi stays",
    )
    min_length_m: float = Field(100.0, gt=0.0, description="A line shorter than this is noise, whatever its height, m")
    road_length_m: float = Field(1000.0, gt=0.0, description="A straight crest at least this long reads as a road, m")
    road_straightness: float = Field(0.9, gt=0.0, le=1.0, description="Chord over length that makes a crest straight")
    smooth_vertices: int = Field(5, ge=1, le=99, description="Moving average over this many vertices before a line is simplified")
    simplify_pixels: float = Field(0.5, ge=0.0, le=10.0, description="Douglas-Peucker tolerance, in analysis pixels")


class RunConfig(_Part):
    """The whole job."""

    project: Project = Project()
    grid: GridConfig = GridConfig()
    mesh: Mesh = Mesh()
    strips: Strips = Strips()
    breaklines: Breaklines = Breaklines()
    terrain: Terrain = Terrain()
    tables: Tables = Tables()
    numerics: Numerics = Numerics()
    storm: Storm = Storm()
    hydrology: Hydrology = Hydrology()
    transmission: Transmission = Transmission()
    boundaries: list[Boundary] = []
    initial_levels: list[InitialLevel] = []
    initial_points: list[InitialPoint] = Field(
        [], description="Levels set from a point: the cells under each level joined to its point's cell start full (W96)"
    )
    dam_levels: list[DamLevel] = []
    breaches: list[Breach] = []
    outputs: Outputs = Outputs()
    run: Run = Run()
    arf: ArfStudy = ArfStudy()
    basin: BasinSettings = BasinSettings()
    data_tables: DataTables = Field(
        DataTables(),
        description="Named rain patterns and area-reduction curves the storm refers to; filled into the storm when the "
        "job is read, so the run and its record hold the numbers (W95)",
    )
    _portable: frozenset[str] = PrivateAttr(default_factory=frozenset)
    """The paths, made absolute, that the job file gave relative: ``config.resolved.json`` writes them relative to the
    run folder again (W111, :mod:`wadi2d.io.job_paths`). Not a field: no job names it and no hash reads it."""

    @model_validator(mode="before")
    @classmethod
    def _stored_tables(cls, data):
        return resolve_tables(data)

    def _lumped_curve(self) -> bool:
        """The lumped part reads a curve at each element's own area (storm.area_reduction, W95)."""
        split = self.storm.area_reduction
        return split is not None and split.lumped is not None and split.lumped.form == ARF_CURVE

    def _reads_a_table(self) -> bool:
        """A table read at an area of each element's own: the old storm.arf, or a lumped curve."""
        if self.storm.area_reduction is not None:
            return self._lumped_curve()
        return self.storm.arf is not None and self.storm.arf_factor is None

    @model_validator(mode="before")
    @classmethod
    def _implied_by_type(cls, data):
        return implied_by_type(data)

    @model_validator(mode="after")
    def _fits_its_type(self) -> RunConfig:
        problems = model_type_problems(self)
        if problems:
            raise ValueError(f"run.model_type {self.run.model_type!r}: " + "; ".join(problems))
        return self

    @model_validator(mode="after")
    def _by_element(self) -> RunConfig:
        if self.hydrology.arf_by_element and not self._reads_a_table():
            raise ValueError(
                "hydrology.arf_by_element reads the area-reduction table at each element's own area: that needs "
                "storm.arf, and no storm.arf_factor, or a lumped curve in storm.area_reduction"
            )
        return self

    @model_validator(mode="after")
    def _split_roughness(self) -> RunConfig:
        r = self.terrain.roughness
        if r is not None and r.form == "split" and not self.strips.enabled:
            raise ValueError(
                "terrain.roughness form 'split' gives the aligned cells their own n, and this job has none "
                "(strips.enabled is off): use form 'uniform'"
            )
        return self

    @model_validator(mode="after")
    def _own_storm_areas(self) -> RunConfig:
        own = [s.name for s in self.hydrology.subbasins if s.storm_area_km2 is not None]
        if own and not self._reads_a_table():
            raise ValueError(
                f"subbasins {', '.join(own)} read the area-reduction table at an area of their own: that needs "
                "storm.arf, and no storm.arf_factor, or a lumped curve in storm.area_reduction"
            )
        return self


def json_schema() -> dict:
    """The JSON Schema of a job file, for the plugin and the documentation."""
    return RunConfig.model_json_schema()


PositiveFloat = Annotated[float, Field(gt=0.0)]
