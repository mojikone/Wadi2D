"""Which tiles refine: the rules of the mesher, as pure array arithmetic on the lattice of finest tiles.

Refine where the ground or the flow changes, not where it is steep. A uniform slope stays coarse: the sub-grid tables carry
its storage and conveyance. Defined wadis stay fine by drainage area, because W3 measured that refining by change of slope
alone lost 18 % of a wadi peak. Lines that must sit on faces of the finest lattice, and zones, are the user's.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import shapely
from rasterio import features
from rasterio.transform import Affine

from wadi2d.config.schema import Mesh, RefineLine
from wadi2d.mesh.streams import Terrain, incision, slope_change
from wadi2d.solver.layout import TILE


@dataclass
class Lattice:
    """The lattice of finest tiles: origin at the padded grid's north-west corner."""

    x0: float
    y0: float
    dx: float
    ny: int
    nx: int

    @property
    def size(self) -> float:
        return self.dx * TILE

    def transform(self) -> Affine:
        return Affine(self.size, 0.0, self.x0, 0.0, -self.size, self.y0)


def rung(size: float, dx: float, top: int) -> int:
    """The level of a wanted cell size: the quadtree only doubles, so down to the ladder, never coarser than asked."""
    return int(np.clip(np.floor(np.log2(size / dx) + 1e-9), 0, top))


def squares(flags: np.ndarray, per_square: int) -> np.ndarray:
    """Count of True pixels per lattice square, for pixels aligned to the lattice."""
    ny, nx = flags.shape[0] // per_square, flags.shape[1] // per_square
    return (
        flags[: ny * per_square, : nx * per_square].reshape(ny, per_square, nx, per_square).sum(axis=(1, 3))
    )


def stream_levels(t: Terrain, inside: np.ndarray, cfg: Mesh, per_square: int, top: int) -> np.ndarray:
    """Wanted level per lattice square from defined wadis: finest on the big ones, one step coarser on the small."""
    wadi = (incision(t.z, t.pixel, cfg.incision_width) >= cfg.incision_depth) & inside
    big = squares((t.area >= cfg.stream_area_fine_km2 * 1e6) & wadi, per_square) >= cfg.stream_pixels
    small = squares((t.area >= cfg.stream_area_mid_km2 * 1e6) & wadi, per_square) >= cfg.stream_pixels
    level = np.full(big.shape, top, np.int32)
    level[small] = max(top - 1, 0)
    level[big] = 0
    return level


def break_levels(t: Terrain, inside: np.ndarray, cfg: Mesh, per_square: int, top: int) -> np.ndarray:
    """Wanted level per lattice square from banks and slope breaks, one step finer than coarse at most."""
    out = np.full((inside.shape[0] // per_square, inside.shape[1] // per_square), top, np.int32)
    if cfg.break_depth <= 0.0 or top == 0:
        return out
    change = slope_change(t.z, t.pixel, cfg.coarse_dx) >= cfg.break_depth
    share = squares(change & inside, per_square) / np.maximum(squares(inside, per_square), 1)
    out[share >= cfg.break_share] = top - 1
    return out


def steep_levels(z: np.ndarray, pixel: float, inside: np.ndarray, per_square: int, top: int, threshold: float) -> np.ndarray:
    """Wanted level per lattice square from steep ground (W82, his rule of 2026-11-15): an aligned block of 2 x 2
    squares coarsens one step where the mean slope of its pixels inside the domain exceeds ``threshold``, a block of
    2^s x 2^s squares s steps where all four of its blocks one step down do. Everything else stays at level 0."""
    ny, nx = inside.shape[0] // per_square, inside.shape[1] // per_square
    out = np.zeros((ny, nx), np.int32)
    if top == 0 or threshold <= 0.0:
        return out
    gy, gx = np.gradient(np.where(np.isfinite(z), z, np.nan), pixel)
    slope = np.hypot(gx, gy)
    ok = inside & np.isfinite(slope)
    total = squares(np.where(ok, slope, 0.0), per_square).astype(np.float64)
    count = squares(ok, per_square).astype(np.float64)
    below = None  # the previous step's verdict per block, True where it coarsened (or holds nothing)
    for s in range(1, top + 1):
        size = 1 << s
        by, bx = ny // size, nx // size
        t = total[: by * size, : bx * size].reshape(by, size, bx, size).sum(axis=(1, 3))
        c = count[: by * size, : bx * size].reshape(by, size, bx, size).sum(axis=(1, 3))
        if s == 1:
            steep = (c > 0) & (t > threshold * np.maximum(c, 1.0))
            empty = c == 0
        else:
            sub = below[: by * 2, : bx * 2].reshape(by, 2, bx, 2).all(axis=(1, 3))
            steep = (c > 0) & sub
            empty = c == 0
        hit = np.kron(steep, np.ones((size, size), bool))
        out[: by * size, : bx * size][hit] = s
        below = steep | empty
    return out


def line_levels(lines: list[list[tuple[float, float]]], lat: Lattice, reach: float, top: int) -> np.ndarray:
    """Level 0 on the squares a line touches, within ``reach`` of it: faces of a line must be on the finest lattice."""
    out = np.full((lat.ny, lat.nx), top, np.int32)
    shapes = [shapely.LineString(c).buffer(reach) for c in lines]
    if shapes:
        hit = features.rasterize(
            [(s, 1) for s in shapes],
            out_shape=out.shape,
            transform=lat.transform(),
            all_touched=True,
            dtype="uint8",
        ).astype(bool)
        out[hit] = 0
    return out


def zone_levels(cfg: Mesh, lat: Lattice, top: int) -> np.ndarray:
    """Wanted level from the user's zones; a later zone does not coarsen an earlier one."""
    out = np.full((lat.ny, lat.nx), top, np.int32)
    for zone in cfg.zones:
        level = rung(zone.dx, lat.dx, top)
        hit = features.rasterize(
            [(shapely.Polygon(zone.coordinates), 1)], out_shape=out.shape, transform=lat.transform(), all_touched=True,
            dtype="uint8",
        ).astype(bool)  # fmt: skip
        out[hit] = np.minimum(out[hit], level)
    return out


def band_levels(lines: list[RefineLine], lat: Lattice, top: int) -> np.ndarray:
    """Wanted level from the user's lines: near cells for ``rows`` each side, then each doubling out to far for as many.

    A square counts when the band touches it, so a band is never narrower than asked and usually wider: it is made of
    whole tiles. Past the far size the line has no say, and the 2:1 balance grades on to what the other rules want.
    """
    out = np.full((lat.ny, lat.nx), top, np.int32)
    for item in lines:
        line = shapely.LineString(item.coordinates)
        reach = 0.0
        for level in range(rung(item.near_dx, lat.dx, top), rung(item.far_dx, lat.dx, top) + 1):
            reach += item.rows * lat.dx * (1 << level)
            hit = features.rasterize(
                [(line.buffer(reach), 1)], out_shape=out.shape, transform=lat.transform(), all_touched=True, dtype="uint8"
            ).astype(bool)
            out[hit] = np.minimum(out[hit], level)
    return out


__all__ = [
    "Lattice", "band_levels", "break_levels", "line_levels", "rung", "squares", "steep_levels", "stream_levels", "zone_levels",
]  # fmt: skip
