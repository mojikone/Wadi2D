# Wadi2D. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Aligned strips inside a quadtree (W82, his option A of 2026-11-15): coarse hill tiles with the streams' 20 m
aligned cells running through them.

The block quadtree keeps its 32 x 32 cells of one size per tile; a stream no longer forces its tile fine. The centre
generator (W46) runs on the finest lattice under the mesh, as it does on the uniform grid. A coarse cell is one cell,
so wherever the strip takes part of one it must take all of it: the rest of that cell becomes squares of the strip at
the finest size (``forced``), framed by the finest positions round them, so the strip's edge stays on lattice edges
and its cells tile the hole exactly. The mesh is then rebuilt from the same wanted levels with the hole taken out,
and the strip's ghosts are the cells beyond its edge, fine or coarse: a coarse ghost's edge carries several strip
faces, whose discharges the interface sums into its one closed face.

Published practice for the layout: HEC-RAS's 2025 mesher builds a refined channel flanked by coarse overbanks with a
graded transition; TUFLOW HPC's quadtree splits cells in four, with sub-grid sampling carrying the channel's
conveyance in coarse cells (W82 README, sources).
"""

from __future__ import annotations

import numpy as np

from wadi2d.grid.quad import QuadGrid
from wadi2d.grid.tiles import TileGrid
from wadi2d.solver.layout import CLOSED, HALO, STRIDE, STRIDE2, TILE
from wadi2d.strips.tables import Ghosts

FORCE_ROUNDS = 3


def fine_lattice(grid: QuadGrid) -> TileGrid:
    """The finest lattice under a quadtree, as a uniform grid on the same raster (no padding: the quadtree's mask is
    whole tiles already)."""
    return TileGrid(grid.x0, grid.y0, grid.dx, grid.mask.copy())


def whole_cells(grid: QuadGrid, hole: np.ndarray) -> np.ndarray:
    """The finest raster cells of every quadtree cell that ``hole`` touches."""
    jj, ii = np.nonzero(hole & grid.mask)
    out = np.zeros_like(hole)
    if jj.size == 0:
        return out
    touched = np.unique(np.asarray(grid.state_index(jj, ii), np.int64))
    aj, ai = np.nonzero(grid.mask)
    every = np.asarray(grid.state_index(aj, ai), np.int64)
    take = np.isin(every, touched)
    out[aj[take], ai[take]] = True
    return out


def strip_on_quad(cfg, grid: QuadGrid):
    """The strip of a job on its quadtree and the quadtree rebuilt without the cells the strip replaces.

    Returns (grid, strip) where the strip's ``masked`` are rows and columns of the grid's own raster."""
    from wadi2d.strips.build import centre_mesh_of

    if cfg.strips.generator != "centres":
        raise ValueError("strips inside a quadtree need strips.generator 'centres' (W82); the ring corridors run on the uniform grid")
    return settle_on_quad(grid, lambda lattice, forced: centre_mesh_of(cfg, lattice, forced))


def settle_on_quad(grid: QuadGrid, make):
    """``strip_on_quad`` with the strip made by ``make(lattice, forced)``: a centre mesh on the finest lattice, the
    squares in ``forced`` (None the first time) taken as well."""
    lattice = fine_lattice(grid)
    strip = make(lattice, None)
    forced = None
    own = None
    for _round in range(FORCE_ROUNDS):
        hole = np.zeros(grid.shape, bool)
        hole[strip.masked] = True
        if own is None:
            own = hole.copy()  # what the generator takes by its own rules, before whole cells
        full = whole_cells(grid, hole)
        if not (full & ~hole).any():
            break
        forced = full if forced is None else (forced | full)
        strip = make(lattice, forced)
    else:
        raise ValueError("the strip's cells do not settle on whole cells of the mesh after three rounds")
    if (hole & ~grid.mask).any():
        raise ValueError("the strip takes cells outside the mesh's active cells")
    mask = grid.mask & ~hole
    rebuilt = QuadGrid.from_levels(mask, grid.x0, grid.y0, grid.dx, grid.lattice_level)
    rebuilt.lattice_level = grid.lattice_level
    strip.notes = list(strip.notes) + [f"strip inside the quadtree: {int(hole.sum())} finest squares replaced, "
                                       f"{int((hole & ~own).sum())} of them the rest of coarse cells"]
    return rebuilt, strip


def cell_geometry(grid: QuadGrid, state: np.ndarray) -> tuple[np.ndarray, ...]:
    """(tile, own row, own column, raster row and column of the cell's north-west finest cell, centre x, y, side)."""
    state = np.asarray(state, np.int64)
    t = state // STRIDE2
    rem = state % STRIDE2
    oj, oi = rem // STRIDE - HALO, rem % STRIDE - HALO
    scale = grid.tile_scale[t]
    row = grid.tiles[t, 0] * TILE + oj * scale
    col = grid.tiles[t, 1] * TILE + oi * scale
    side = grid.tile_dx[t]
    cx = grid.x0 + col * grid.dx + 0.5 * side
    cy = grid.y0 - row * grid.dx - 0.5 * side
    return t, oj, oi, row, col, cx, cy, side


def quad_ghosts(geo, grid: QuadGrid, tables) -> Ghosts:
    """``ghosts_for`` on a quadtree: half a finest cell out along each boundary face's normal, the cell there, fine or
    coarse, with its own centre, ground, tables and area."""
    _area, cx, cy = geo.areas_centroids()
    _length, nfx, nfy, xf, yf = geo.faces(cx, cy)
    boundary = np.nonzero(geo.face_cell[:, 1] < 0)[0]
    px, py = xf[boundary] + 0.5 * grid.dx * nfx[boundary], yf[boundary] + 0.5 * grid.dx * nfy[boundary]
    i = np.floor((px - grid.x0) / grid.dx).astype(np.int64)
    j = np.floor((grid.y0 - py) / grid.dx).astype(np.int64)
    ny, nx = grid.shape
    inside = (i >= 0) & (i < nx) & (j >= 0) & (j < ny)
    active = np.zeros(boundary.size, bool)
    active[inside] = grid.mask[j[inside], i[inside]]
    face_slot = np.full(geo.nfaces, -1, np.int64)
    if not active.any():
        z = np.zeros(0)
        return Ghosts(face_slot, np.zeros(0, np.int64), z, z, z, z, z, np.zeros((0, tables.dtab.shape[-1])), z)
    index = np.asarray(grid.state_index(j[active], i[active]), np.int64)
    state, slot = np.unique(index, return_inverse=True)
    face_slot[boundary[active]] = slot.ravel()
    t, oj, oi, row, col, gx, gy, side = cell_geometry(grid, state)
    return Ghosts(
        face_slot, state, gx.astype(np.float64), gy.astype(np.float64), tables.zmin[row, col].astype(np.float64),
        tables.zbar[row, col].astype(np.float64), tables.hc[t, oj, oi].astype(np.float64),
        tables.dtab[t, oj, oi].astype(np.float64), (side * side).astype(np.float64),
    )  # fmt: skip


def quad_open_flags(grid: QuadGrid, tables, state: np.ndarray) -> tuple[np.ndarray, ...]:
    """Whether each ghost's west, east, north and south lattice faces are open, from the tile face tables. A side on
    a tile edge reads the same-size neighbour's face; a side facing a different size (an interface) counts as closed
    for the ghost's gradient and advection sums, which it only refines."""
    t, oj, oi = cell_geometry(grid, state)[:3]
    flx, fly = np.asarray(tables.flx), np.asarray(tables.fly)
    nt = grid.ntiles

    def face(table, tile, r, c):
        ok = (tile > 0) & (tile < nt)
        out = np.zeros(tile.size, bool)
        out[ok] = table[tile[ok], r[ok], c[ok]] < CLOSED
        return out

    open_w = face(flx, t, oj, oi)
    open_n = face(fly, t, oj, oi)
    east_in = oi + 1 < TILE
    south_in = oj + 1 < TILE
    east_tile = np.where(east_in, t, grid.same[t, 2])
    south_tile = np.where(south_in, t, grid.same[t, 3])
    open_e = face(flx, east_tile, oj, np.where(east_in, oi + 1, 0))
    open_s = face(fly, south_tile, np.where(south_in, oj + 1, 0), oi)
    return open_w, open_e, open_n, open_s


__all__ = ["cell_geometry", "fine_lattice", "quad_ghosts", "quad_open_flags", "settle_on_quad", "strip_on_quad", "whole_cells"]
