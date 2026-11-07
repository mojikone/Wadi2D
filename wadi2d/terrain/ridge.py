"""The ground along a breakline, pixel by pixel on each face of its staircase.

A breakline's faces lie on the lattice, up to half a cell off the line. A face takes the ground of the line itself,
not of the cell edge it sits on: each of the k pixels along a face reads the point of the line at the same share of the
stretch of line that face stands for, in the order the table builder walks the face (west to east on a north face,
north to south on a west face). The table builder then takes the higher of that and the face's own edge, pixel by pixel,
so a breakline only ever adds ground to a face: one drawn over low ground changes no elevation.

The ground is the DEM as the run sees it, every pixel edit of the other objects applied (a channel cut through a road
breakline stays cut), or the line's own ``z`` or ``z_constant`` when given, which overrides it.
"""

from __future__ import annotations

import numpy as np
import shapely

from wadi2d.config.schema import TerrainObject
from wadi2d.tables.builder import BedSource, CrestFaces
from wadi2d.terrain.crest import NORTH, Staircase, elevations_along
from wadi2d.terrain.earthworks import Sampler, as_dem
from wadi2d.terrain.ground import Ground


class EditedBed:
    """A bed whose windows carry the pixel edits of the objects, as the table builder sees them.

    ``steps`` is the list of (object, edit) that ``apply_objects`` fills; it is read when a window is, so it must hold
    every edit by then. ``row_shift`` and ``col_shift`` move a window counted from the bed's origin to one counted from
    the grid origin, which is what an edit expects.
    """

    def __init__(self, bed: BedSource, steps: list, row_shift: int, col_shift: int) -> None:
        self.bed = bed
        self.steps = steps
        self.row_shift = row_shift
        self.col_shift = col_shift

    @property
    def pixel(self) -> float:
        return self.bed.pixel

    def read(self, row0: int, col0: int, nrows: int, ncols: int) -> np.ndarray:
        z = self.bed.read(row0, col0, nrows, ncols)
        for _obj, edit in self.steps:
            edit(z, row0 + self.row_shift, col0 + self.col_shift)
        return z


def edited_ground(ground: Sampler | None, x0: float, y0: float, steps: list) -> Sampler | None:
    """``ground`` with the edits in ``steps`` applied, for a grid with origin (x0, y0); any other sampler as it is."""
    if not isinstance(ground, Ground):
        return ground
    pixel = ground.bed.pixel
    rows = round((y0 - ground.y0) / pixel)
    cols = round((ground.x0 - x0) / pixel)
    return Ground(EditedBed(ground.bed, steps, rows, cols), ground.x0, ground.y0)


def face_stations(st: Staircase, k: int, dx: float, length: float) -> np.ndarray:
    """(faces, k) distance along the true line of each pixel of each face, in the table builder's order."""
    half = 0.5 * st.factor * dx
    start, end = st.s - half, st.s + half
    share = (np.arange(k) + 0.5) / k
    forward = (st.axis == NORTH) == (st.side > 0)
    span = (end - start)[:, None]
    along = np.where(forward[:, None], start[:, None] + share * span, end[:, None] - share * span)
    return np.clip(along, 0.0, length)


def ridge_profiles(
    obj: TerrainObject, st: Staircase, k: int, dx: float, ground: Sampler | None
) -> np.ndarray:
    """(faces, k) ground along the line at each pixel of each face of ``st``."""
    line = shapely.LineString(obj.coordinates)
    along = face_stations(st, k, dx, line.length)
    if obj.z is not None or obj.z_constant is not None:
        z = elevations_along(obj.coordinates, obj.z, obj.z_constant, along.ravel())
        return as_dem(z).reshape(along.shape)
    if ground is None:
        name = f" {obj.name}" if obj.name else ""
        raise ValueError(f"breakline{name} has no elevation and no ground to read one from")
    points = shapely.line_interpolate_point(line, along.ravel())
    x, y = shapely.get_coordinates(points).T
    return np.asarray(ground(x, y), dtype=np.float64).reshape(along.shape)


def lay_ridges(crest: CrestFaces, ridges: list[np.ndarray], st: Staircase, profiles: np.ndarray) -> None:
    """Give each face of ``st`` its profile, where no other object holds that face; two breaklines on one face keep the
    higher ground, pixel by pixel. Rows are appended to ``ridges``; ``crest.xridge`` and ``yridge`` point into it.
    """
    if crest.xridge is None:
        crest.xridge = np.full(crest.xz.shape, -1, np.int32)
        crest.yridge = np.full(crest.yz.shape, -1, np.int32)
    lanes = (
        (NORTH, crest.yz, crest.yc, crest.ywall, crest.yridge),
        (1 - NORTH, crest.xz, crest.xc, crest.xwall, crest.xridge),
    )
    for axis, zz, cc, wall, rows in lanes:
        on = st.axis == axis
        j, i, found = st.j[on], st.i[on], profiles[on]
        free = np.isnan(zz[j, i]) & (cc[j, i] == 0.0)
        if wall is not None:
            free &= ~wall[j, i]
        for jj, ii, profile in zip(j[free], i[free], found[free], strict=True):
            row = rows[jj, ii]
            if row < 0:
                rows[jj, ii] = len(ridges)
                ridges.append(profile.copy())
            else:
                np.fmax(ridges[row], profile, out=ridges[row])
