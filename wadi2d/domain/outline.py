"""A 2D domain completed from a drawn outline (W97, W107): every catchment draining into the outline is added and
nothing of the ground inside it is removed; cutting it back to the catchments is a choice of its own, the trim.

The user draws the downstream part (to the sea, say) and an approximate edge towards the mountains. The rule, pixel by
pixel on the basin generator's D8 lines (the same reading, breach, walls and burns):

- **Complete** (the default since W107): a pixel whose way down passes through the outline belongs to the domain, so
  the ground inside it always does. An edge where water leaves the outline is the user's downstream edge and stays as
  drawn; ``wadi2d domain`` names the streams there that need an outflow line. Before W107 the ground whose water left
  across an edge not drawn on a kept line was cut back, and with a sea edge drawn roughly that was nearly all of it
  (his Block 2 test of 2026-11-17: 1,440 of 1,533 km2 removed, 0.15 km2 left).
- **Trim** (``trim=True``, W97's cut, only when chosen): a pixel stays where its water reaches a way out of the model:
  it last leaves the outline across a **kept edge**, or it reaches the end of the ground inside the outline (the sea,
  the DEM's edge), or it passes over a kept line lying inside the outline, or it crosses a kept line within
  ``outlet_reach_m`` of where it left (a downstream edge drawn short of its line). The rest is removed: ground whose
  water leaves across a side edge and runs on elsewhere (a divide overshot in the mountains, a neighbour's valley).
  W97's cut was the first two ways alone, the second only within ``keep_m`` of a kept line.
- Either way, a pixel outside whose water enters across a kept edge is not added: the drawn edge stays, and the report
  names the inflow it then needs.

Kept lines are the job's boundary lines and any lines given. A **kept edge** is a part of the outline within ``keep_m``
of a kept line and within 30 degrees of its direction (a rough edge meeting a kept one at a corner is not); water
crosses it where its D8 step over the outline lies within a pixel of it. Water crosses a kept line inside or outside the
outline where its way passes a pixel the line touches farther than ``keep_m`` from the outline's edge. The domain's
edge follows the analysis pixels where it moved and where the
ground ends (ground-less parts of the outline, the sea, are no domain), the drawn outline elsewhere. The stream
threshold of the job's basin settings names the changes: an entry or an exit draining at least that much is a
catchment, the rest are hillslope slivers.

Interface: :class:`Change`, :class:`Completed`, :func:`complete_outline`, :func:`kept_lines`, :func:`read_outline`.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import rasterio
import shapely
from rasterio import features
from rasterio.windows import from_bounds

from wadi2d.basin.barriers import ground_edits
from wadi2d.basin.delineate import Surface, analysis_pixel, flow_surface
from wadi2d.basin.kernels import NONE
from wadi2d.config.schema import BasinSettings, DomainSettings, RunConfig
from wadi2d.demstore import cache_folder, open_bed
from wadi2d.demstore.coarse import read_coarse_from
from wadi2d.domain.walks import first_marked, gate_in, last_inside, passes
from wadi2d.engine import steps as progress
from wadi2d.terrain.vector import read_features

ADDED, REMOVED, NOT_ADDED, ELSEWHERE = "added", "removed", "not added", "drains elsewhere"
"""Kinds of a change: ground joined to the outline, ground taken out of it (a trim), ground draining in across a kept
edge that stays outside, and ground kept whose water leaves across a side edge, which a trim would take (W107)."""
COMPLETE, TRIM = "complete", "trim"
"""The report's ``mode``: completed upstream, or completed and trimmed to the catchments (W107)."""
NO_THRESHOLD_KM2 = 1.0
"""What names a catchment among the changes when the basin settings break at the pour points only."""
EDGE_BAND_PIXELS = 1.5
"""Half-width of the band round the drawn outline where it replaces the pixel staircase, where nothing moved."""
MAX_GROWS = 8
STEP_REACH = 0.75
"""A D8 step crosses an edge when its middle lies this many pixels from it: every step over a straight edge does."""
PARALLEL_SINE = 0.5
"""An edge of the outline is drawn on a kept line where it runs within 30 degrees of it: a rough edge meeting a kept one
at a corner is not, however close to the line its first metres lie."""


@dataclass
class Change:
    """One piece of ground the completion moved, or would have."""

    kind: str
    geometry: shapely.Geometry
    km2: float
    x: float
    """Where its water crosses the outline: the pixel inside on the edge, m."""
    y: float
    catchment: bool
    """It drains at least the stream threshold through one crossing; else the hillslope slivers of that kind."""


@dataclass
class Completed:
    polygon: shapely.Polygon
    changes: list[Change]
    report: dict = field(default_factory=dict)


def read_outline(path: str | Path, crs: str = "") -> shapely.Geometry:
    """The polygons of a layer joined."""
    shapes = [shapely.make_valid(s) for _p, s in read_features(path, crs) if s.geom_type.endswith("Polygon")]
    if not shapes:
        raise ValueError(f"{path}: no polygon")
    return shapely.union_all(shapes)


def kept_lines(cfg: RunConfig, path: str | Path | None, crs: str = "") -> list[shapely.Geometry]:
    """The job's boundary lines and the lines of a layer (a polygon gives its outline)."""
    lines: list[shapely.Geometry] = [
        shapely.LineString(b.coordinates) for b in cfg.boundaries if len(b.coordinates) > 1
    ]
    if path is not None:
        for _p, shape in read_features(path, crs):
            lines.append(shape.boundary if shape.geom_type.endswith("Polygon") else shape)
    return lines


def _window(dem: str, wanted: tuple[float, float, float, float], pixel: float):
    """West and north edge, rows, columns of the analysis raster on DEM pixel corners, and which sides reach the DEM's
    edge (west, south, east, north)."""
    with rasterio.open(dem) as src:
        t, b = src.transform, src.bounds
    xmin, ymin = max(wanted[0], b.left), max(wanted[1], b.bottom)
    xmax, ymax = min(wanted[2], b.right), min(wanted[3], b.top)
    if xmin >= xmax or ymin >= ymax:
        raise ValueError(f"the outline {wanted} does not meet the DEM {tuple(b)}")
    window = from_bounds(xmin, ymin, xmax, ymax, t).round_offsets(op="floor")
    x0, y0 = t * (window.col_off, window.row_off)
    ny, nx = int(np.ceil((y0 - ymin) / pixel)), int(np.ceil((xmax - x0) / pixel))
    # inside the raster, so the chunk store can give GDAL's means (``demstore.coarse``); a part pixel at its edge goes
    ny = min(ny, int(np.floor((y0 - b.bottom) / pixel + 1e-9)))
    nx = min(nx, int(np.floor((b.right - x0) / pixel + 1e-9)))
    at_dem =(x0 <= b.left + pixel, y0 - ny * pixel <= b.bottom + pixel, x0 + nx * pixel >= b.right - pixel,
              y0 >= b.top - pixel)  # fmt: skip
    return x0, y0, ny, nx, at_dem


def _border(mask: np.ndarray) -> tuple[bool, bool, bool, bool]:
    """Does the mask touch the west, south, east, north edge of its raster."""
    return bool(mask[:, 0].any()), bool(mask[-1, :].any()), bool(mask[:, -1].any()), bool(mask[0, :].any())


@dataclass
class _Pixels:
    surface: Surface
    drawn: np.ndarray
    """Under the outline, ground or not."""
    inside: np.ndarray
    """Under the outline, on ground."""
    domain: np.ndarray
    first: np.ndarray
    last: np.ndarray
    not_added: np.ndarray
    elsewhere: np.ndarray
    """Water through the outline that reaches no way out of the model: what a trim removes (W107)."""
    notes: list[str]


def kept_edges(outline: shapely.Geometry, kept: list[shapely.Geometry], keep_m: float, piece_m: float):
    """The outline's edges drawn on a kept line: pieces of ``piece_m`` of its boundary within ``keep_m`` of a kept
    line and within 30 degrees of its direction there, and the rest of it; either None when empty."""
    lines = [part for geom in kept for part in shapely.get_parts(geom) if part.length > 0.0]
    segments, rough = [], []
    for ring in shapely.get_parts(outline.boundary):
        xy = np.asarray(ring.segmentize(piece_m).coords)
        if len(xy) < 2:
            continue
        a, b = xy[:-1], xy[1:]
        mid, d = shapely.points(0.5 * (a + b)), b - a
        best, sine = np.full(len(a), np.inf), np.ones(len(a))
        for line in lines:
            distance = shapely.distance(line, mid)
            along = shapely.line_locate_point(line, mid)
            p = shapely.line_interpolate_point(line, np.maximum(along - 1.0, 0.0))
            q = shapely.line_interpolate_point(line, np.minimum(along + 1.0, line.length))
            lx, ly = shapely.get_x(q) - shapely.get_x(p), shapely.get_y(q) - shapely.get_y(p)
            across = np.abs(d[:, 0] * ly - d[:, 1] * lx) / np.maximum(np.hypot(*d.T) * np.hypot(lx, ly), 1e-9)
            closer = distance < best
            best[closer], sine[closer] = distance[closer], across[closer]
        on = (best <= keep_m) & (sine <= PARALLEL_SINE)
        segments.extend(shapely.linestrings(np.stack([a[on], b[on]], axis=1)))
        rough.extend(shapely.linestrings(np.stack([a[~on], b[~on]], axis=1)))
    return (
        shapely.multilinestrings(segments) if segments else None,
        shapely.multilinestrings(rough) if rough else None,
    )


def _across_kept(
    surface: Surface, frm: np.ndarray, to: np.ndarray, edges, kept: list[shapely.Geometry], keep_m: float
) -> np.ndarray:
    """Do the D8 steps ``frm`` to ``to`` cross a kept edge: the step's middle within ``STEP_REACH`` pixels of a kept
    edge and nearer to it than to any rough edge (at a corner the rough edge is the one crossed). ``edges`` are
    :func:`kept_edges`' pair. A step off the ground (``to`` NONE: the sea, say) needs its pixel within ``keep_m`` of a
    kept line."""
    fx, fy = surface.xy(frm)
    off = to == NONE
    tx, ty = surface.xy(np.where(off, frm, to))
    points = shapely.points(0.5 * (fx + tx), 0.5 * (fy + ty))
    on, rough = edges
    near = np.zeros(frm.size, dtype=bool)
    if on is not None:
        to_kept = shapely.distance(on, points)
        near = to_kept <= STEP_REACH * surface.pixel
        if rough is not None:
            near &= to_kept < shapely.distance(rough, points)
    ends = shapely.distance(shapely.union_all(kept), points) <= keep_m
    return np.where(off, ends, near)


def _line_marks(surface: Surface, kept: list[shapely.Geometry], outline: shapely.Geometry, keep_m: float) -> np.ndarray:
    """Pixels where water reaches a kept line, farther than ``keep_m`` from the outline's edge (W107), inside it or
    outside: the pixels the line touches, and the last pixels of ground within ``keep_m`` of it (a sea line on the
    coast, which the water ends at rather than crosses). Water there leaves the model by that line: inside the outline,
    as across the outflow lines his rough outline of Block 2 drew 0.4 to 1.3 km past; outside, as at the coast line it
    stopped short of. A line on the edge is a kept edge's business, and the end of a line beside a rough edge a
    corner's."""
    mark = np.zeros(surface.valid.size, dtype=bool)
    for line in kept:
        for part in shapely.get_parts(line):
            if part.geom_type == "LineString" and part.length > 0.0:
                mark[surface.line_pixels([(x, y) for x, y, *_z in part.coords])] = True
    ends = np.flatnonzero(surface.valid & (surface.down == NONE))
    if ends.size and kept:
        x, y = surface.xy(ends)
        mark[ends[shapely.distance(shapely.union_all(kept), shapely.points(x, y)) <= keep_m]] = True
    flat = np.flatnonzero(mark)
    mark[:] = False
    if flat.size:
        x, y = surface.xy(flat)
        mark[flat[shapely.distance(outline.boundary, shapely.points(x, y)) > keep_m]] = True
    return mark


def _classify(
    cfg: RunConfig, outline: shapely.Geometry, kept: list[shapely.Geometry], settings: DomainSettings,
    basin: BasinSettings, window: tuple[float, float, int, int], pixel: float, crs: str, bed, trim: bool,
) -> _Pixels:  # fmt: skip
    keep_m = settings.keep_m
    x0, y0, ny, nx = window
    progress.stage(f"Reading the ground at {pixel:g} m ({ny * nx / 1e6:.1f} M pixels)", 5.0)
    z = read_coarse_from(bed, cfg.terrain.dem, x0, y0, ny, nx, pixel, 1)
    notes: list[str] = []
    progress.stage("Flow directions over the window", 25.0)
    surface = flow_surface(z, pixel, x0, y0, crs, ground_edits(cfg, z, pixel, x0, y0, basin, notes))
    drawn = features.geometry_mask(
        [outline], out_shape=z.shape, transform=surface.transform, invert=True
    ).ravel()
    inside = drawn & surface.valid
    progress.stage("Following the water of every pixel", 55.0)
    if not inside.any():
        raise ValueError("no ground of the DEM under the outline")
    down = surface.down
    gate = gate_in(down, surface.order, inside)
    last = last_inside(down, surface.order, inside)
    entered = gate != NONE
    first = np.where(entered, down[np.where(entered, gate, 0)], NONE)
    reached = last != NONE
    exits = np.unique(last[reached])
    out = np.zeros(inside.size, dtype=bool)
    out[exits] = down[exits] == NONE  # the ground ends inside the outline: the sea, the DEM's edge
    not_added = np.zeros(inside.size, dtype=bool)
    over = np.zeros(inside.size, dtype=bool)
    if kept:
        edges = kept_edges(outline, kept, keep_m, pixel)
        steps = exits[~out[exits]]
        out[steps] = _across_kept(surface, steps, down[steps], edges, kept, keep_m)
        gates = np.unique(gate[entered])
        arrives = np.zeros(inside.size, dtype=bool)
        arrives[gates] = _across_kept(surface, gates, down[gates], edges, kept, keep_m)
        not_added = ~inside & reached & arrives[np.where(entered, gate, 0)]
        marks = _line_marks(surface, kept, outline, keep_m)
        over = passes(down, surface.order, marks & drawn)
        steps = exits[~out[exits]]  # leaving onto ground: a line crossed soon after is the edge's way out
        line = first_marked(down, surface.order, marks)[down[steps]]
        met = line != NONE
        ex, ey = surface.xy(steps[met])
        lx, ly = surface.xy(line[met])
        out[steps[met]] = np.hypot(lx - ex, ly - ey) <= settings.outlet_reach_m
    leaves_model = reached & (out[np.where(reached, last, 0)] | over)
    elsewhere = reached & ~leaves_model & ~not_added
    domain = reached & ~not_added  # W107: all the ground inside, and everything draining into it
    if trim:
        domain &= leaves_model
    return _Pixels(surface, drawn, inside, domain, first, last, not_added, elsewhere, notes)


def _polygons(mask: np.ndarray, surface: Surface) -> list[shapely.Polygon]:
    """The pieces of a mask, largest first."""
    if not mask.any():
        return []
    found = features.shapes(
        mask.reshape(surface.shape).astype(np.uint8),
        mask=mask.reshape(surface.shape),
        transform=surface.transform,
    )
    return sorted((shapely.geometry.shape(g) for g, _v in found), key=lambda p: p.area, reverse=True)


def _changes(
    kind: str, mask: np.ndarray, crossing: np.ndarray, px: _Pixels, threshold_km2: float
) -> list[Change]:
    """The pixels of one kind, grouped by where their water crosses the outline: one change per crossing that drains
    at least the threshold, the rest as one change of slivers."""
    surface = px.surface
    if not mask.any():
        return []
    where = crossing[mask]
    crossings, counts = np.unique(where, return_counts=True)
    big = counts * surface.km2_per_pixel >= threshold_km2
    label = np.zeros(mask.size, dtype=np.int32)
    rank = np.zeros(crossings.size, dtype=np.int32)
    rank[big] = np.arange(1, int(big.sum()) + 1)
    slivers = int(big.sum()) + 1
    rank[~big] = slivers
    label[mask] = rank[np.searchsorted(crossings, where)]
    grid = label.reshape(surface.shape)
    pieces: dict[int, list[shapely.Geometry]] = {}
    for geom, value in features.shapes(grid, mask=grid > 0, transform=surface.transform):
        pieces.setdefault(int(value), []).append(shapely.geometry.shape(geom))
    out: list[Change] = []
    for n, flat in enumerate(crossings[big]):
        x, y = surface.xy(flat)
        out.append(Change(kind, shapely.union_all(pieces[n + 1]), float(counts[big][n] * surface.km2_per_pixel),
                          float(x), float(y), True))  # fmt: skip
    if (~big).any():
        x, y = surface.xy(crossings[~big][np.argmax(counts[~big])])
        out.append(Change(kind, shapely.union_all(pieces[slivers]), float(counts[~big].sum() * surface.km2_per_pixel),
                          float(x), float(y), False))  # fmt: skip
    return sorted(out, key=lambda c: (not c.catchment, -c.km2))


def _assemble(
    outline: shapely.Geometry, px: _Pixels, moved: list[Change], notes: list[str], window: shapely.Polygon
) -> tuple[shapely.Polygon, float, float]:
    """The domain polygon: the pixels' outline where the edge moved or the ground ends under the outline, the drawn
    outline elsewhere. Returns it, the area of the pieces left apart and the area of the holes filled, km2."""
    pieces = _polygons(px.domain, px.surface)
    if not pieces:
        raise ValueError(
            "no ground drains through the outline to a kept edge, a kept line inside it or the end of the ground: "
            "check the kept lines"
        )
    pixel = px.surface.pixel
    band = outline.boundary.buffer(EDGE_BAND_PIXELS * pixel).intersection(window)  # past the DEM is no ground
    # W107: no drawn edge where no ground is (a sea edge drawn out in the sea), or its strip would ring the sea back in
    away = [c.geometry for c in moved] + _polygons(px.drawn & ~px.surface.valid, px.surface)
    if away:
        band = band.difference(shapely.union_all(away).buffer(EDGE_BAND_PIXELS * pixel))
    whole = shapely.union_all(pieces)
    shaped = shapely.make_valid(shapely.union(whole.difference(band), outline.intersection(band)))
    parts = sorted(getattr(shaped, "geoms", [shaped]), key=lambda g: g.area, reverse=True)
    parts = [p for p in parts if p.geom_type == "Polygon"]
    domain = parts[0]
    apart = sum(p.area for p in parts[1:]) / 1e6
    if apart > 0.0:
        notes.append(f"{len(parts) - 1} pieces apart from the domain left out, {apart:.3f} km2")
    filled = shapely.Polygon(domain.exterior)
    holes = (filled.area - domain.area) / 1e6
    if holes > 0.0:
        notes.append(f"{len(domain.interiors)} holes inside the domain filled, {holes:.3f} km2")
    return shapely.set_precision(filled, 0.01), apart, holes


def complete_outline(
    cfg: RunConfig,
    outline: shapely.Geometry,
    kept: list[shapely.Geometry],
    basin: BasinSettings,
    settings: DomainSettings,
    trim: bool = False,
) -> Completed:
    """The outline completed with every catchment draining into it, all its ground kept; with ``trim``, cut back where
    its water reaches no way out of the model (W107; W97's cut was always on). ``kept`` are the lines the exact edges
    and the boundary lines lie on."""
    if cfg.terrain.dem is None:
        raise ValueError("the domain needs terrain.dem")
    started = time.perf_counter()
    pixel = analysis_pixel(cfg, basin)
    threshold = basin.stream_threshold_km2 or NO_THRESHOLD_KM2
    with rasterio.open(cfg.terrain.dem) as src:
        crs = src.crs.to_wkt() if src.crs is not None else ""
    margin, grows, xmin, ymin, xmax, ymax = settings.margin_m, 0, *outline.bounds
    with open_bed(
        cfg, cache_folder(cfg), stride=1
    ) as bed:  # the job's chunk store, when it has a cache folder
        while True:
            x0, y0, ny, nx, at_dem = _window(
                cfg.terrain.dem, (xmin - margin, ymin - margin, xmax + margin, ymax + margin), pixel
            )
            if ny * nx > basin.max_pixels:
                raise ValueError(f"the domain's delineation would take {ny * nx:,} pixels of {pixel} m, above "
                                 f"max_pixels {basin.max_pixels:,}: use a coarser analysis pixel")  # fmt: skip
            px = _classify(cfg, outline, kept, settings, basin, (x0, y0, ny, nx), pixel, crs, bed, trim)
            ground = px.domain.reshape(px.surface.shape) & np.isfinite(px.surface.z)
            touching = _border(ground)
            short = [t and not d for t, d in zip(touching, at_dem, strict=True)]
            if not any(short) or grows == MAX_GROWS:
                break
            margin *= 2.0
            grows += 1
            progress.stage("A catchment reaches the window's edge: widening it", 5.0)
    notes = px.notes
    if any(short):
        notes.append(
            "a catchment still runs to the edge of the analysis window after the last widening: it is cut there"
        )
    if any(t and d for t, d in zip(touching, at_dem, strict=True)):
        notes.append(
            "a catchment runs to the edge of the DEM: the ground beyond it is not known and is not in the domain"
        )
    added = ~px.inside & px.domain
    removed = px.inside & ~px.domain
    elsewhere = px.elsewhere & px.domain  # kept, a trim would take it; none after a trim
    changes = (
        _changes(ADDED, added, px.first, px, threshold)
        + _changes(REMOVED, removed, px.last, px, threshold)
        + _changes(NOT_ADDED, px.not_added, px.first, px, threshold)
        + _changes(ELSEWHERE, elsewhere, px.last, px, threshold)
    )
    moved = [c for c in changes if c.kind in (ADDED, REMOVED)]
    progress.stage("Drawing the domain's edge", 80.0)
    window = shapely.box(x0, y0 - ny * pixel, x0 + nx * pixel, y0)
    polygon, apart, holes = _assemble(outline, px, moved, notes, window)
    km2 = px.surface.km2_per_pixel
    bare = float((px.drawn & ~px.surface.valid).sum()) * km2 + outline.difference(window).area / 1e6

    def listed(kind: str) -> list[dict]:
        return [{"km2": round(c.km2, 4), "x": round(c.x, 1), "y": round(c.y, 1)}
                for c in changes if c.kind == kind and c.catchment]  # fmt: skip

    def slivers(kind: str) -> float:
        return round(sum(c.km2 for c in changes if c.kind == kind and not c.catchment), 4)

    for c in changes:
        if c.kind == NOT_ADDED and c.catchment:
            notes.append(f"{c.km2:.2f} km2 drains in across a kept edge at ({c.x:.0f}, {c.y:.0f}) and stays outside: "
                         "it needs an inflow there")  # fmt: skip
    report = {
        "mode": TRIM if trim else COMPLETE,
        "pixel_m": pixel,
        "stream_threshold_km2": threshold,
        "window": {"x0": x0, "y0": y0, "rows": ny, "columns": nx, "margin_m": margin, "widened": grows},
        "kept_lines": len(kept),
        "outline_km2": round(outline.area / 1e6, 4),
        "ground_km2": round(float(px.inside.sum()) * km2, 4),
        "no_ground_km2": round(bare, 4),
        "domain_km2": round(polygon.area / 1e6, 4),
        "kept_km2": round(float((px.inside & px.domain).sum()) * km2, 4),
        "added_km2": round(float(added.sum()) * km2, 4),
        "removed_km2": round(float(removed.sum()) * km2, 4),
        "not_added_km2": round(float(px.not_added.sum()) * km2, 4),
        "elsewhere_km2": round(float(elsewhere.sum()) * km2, 4),
        "catchments_added": listed(ADDED),
        "slivers_added_km2": slivers(ADDED),
        "catchments_removed": listed(REMOVED),
        "slivers_removed_km2": slivers(REMOVED),
        "catchments_not_added": listed(NOT_ADDED),
        "catchments_elsewhere": listed(ELSEWHERE),
        "slivers_elsewhere_km2": slivers(ELSEWHERE),
        "pieces_apart_km2": round(apart, 4),
        "holes_filled_km2": round(holes, 4),
        "seconds": round(time.perf_counter() - started, 1),
        "notes": notes,
    }
    return Completed(polygon, changes, report)
