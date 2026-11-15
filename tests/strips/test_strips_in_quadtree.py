"""Aligned strips inside coarse quadtree tiles (W82): a valley whose steep west half coarsens to 40 m while its
thalweg keeps the centre generator's 20 m aligned cells, and a gentle east half that stays at 20 m. Still water stays
still on the mixed mesh, the books close, and the strip carries a flood through the coarse tiles as the uniform
aligned mesh does."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from tests.engine.conftest import X0, Y0, job, write_dem
from wadi2d.forcing import initial_depth
from wadi2d.run import prepare_grid, run_job
from wadi2d.solver.model import Model
from wadi2d.strips.hybrid import make_hybrid

PIXEL = 5.0
DX = 20.0
NX, NY = 128, 48  # 2,560 x 960 m of cells
MID = NY * DX / 2.0
FALL = 0.01


def valley_z() -> np.ndarray:
    """A V valley along x falling 1 % east; its sides 30 % in the west, easing to 1 % from x 1,100 to 1,400 m."""
    nx, ny = int(NX * DX / PIXEL), int(NY * DX / PIXEL)
    x = (np.arange(nx) + 0.5) * PIXEL
    y = (np.arange(ny) + 0.5) * PIXEL
    side = np.interp(x, [0.0, 1100.0, 1400.0, 1e9], [0.30, 0.30, 0.01, 0.01])
    return 200.0 - FALL * x[None, :] + side[None, :] * np.abs(y[:, None] - MID)


@pytest.fixture
def valley(tmp_path: Path) -> tuple[Path, Path]:
    import fiona
    from shapely.geometry import LineString, mapping

    dem = write_dem(tmp_path / "valley.tif", valley_z(), PIXEL)
    gpkg = tmp_path / "lines.gpkg"
    schema = {"geometry": "LineString", "properties": {"area_km2": "float", "incised_m": "float"}}
    with fiona.open(gpkg, "w", driver="GPKG", layer="thalwegs", schema=schema, crs="EPSG:32640") as dst:
        line = LineString([(X0 + 70.0, Y0 - MID), (X0 + NX * DX - 150.0, Y0 - MID)])
        dst.write({"geometry": mapping(line), "properties": {"area_km2": 5.0, "incised_m": 2.0}})
    return dem, gpkg


def valley_job(dem: Path, gpkg: Path, mesh: bool, **parts):
    data = {
        "strips": {"enabled": True, "generator": "centres", "banks": str(gpkg), "along": DX},
        "run": {"backend": "cpu", **parts.pop("run", {})},
    }
    if mesh:
        data["mesh"] = {"enabled": True, "coarse_dx": 2 * DX, "steep_slope": 0.20, "min_dx": DX}
    return job(dem, NX, NY, DX, **data, **parts)


def test_steep_tiles_coarsen_and_the_strip_runs_through_them(valley, tmp_path) -> None:
    dem, gpkg = valley
    tables, _crs = prepare_grid(valley_job(dem, gpkg, True), tmp_path / "cache")
    grid = tables.grid
    assert getattr(grid, "quad", False)
    assert set(np.unique(grid.level[1:]).tolist()) == {0, 1}, "the steep west coarsens, the gentle east stays fine"
    strip = tables.strip
    mesh = strip.mesh
    n = mesh.real
    ghost_area = mesh.area[n:]
    assert (np.isclose(ghost_area, (2 * DX) ** 2)).any() and (np.isclose(ghost_area, DX**2)).any(), "ghosts of both sizes"
    # the strip and the cells left tile the domain: nothing lost where coarse cells were taken whole
    whole = float(grid.mask.sum()) * DX * DX + float(mesh.area[:n].sum())
    bare = job(dem, NX, NY, DX, mesh={"enabled": True, "coarse_dx": 2 * DX, "steep_slope": 0.20, "min_dx": DX})
    squares_only = prepare_grid(bare, tmp_path / "cache_q")[0].grid
    assert whole == pytest.approx(float(squares_only.mask.sum()) * DX * DX, rel=1e-9)
    assert np.array_equal(squares_only.level, grid.level) or squares_only.ntiles >= grid.ntiles
    first = prepare_grid(valley_job(dem, gpkg, False), tmp_path / "cache_u")[0]
    cells_quad = grid.cell_count + n
    cells_uniform = int(first.grid.mask.sum()) + first.strip.mesh.real
    assert cells_quad < 0.8 * cells_uniform


def _still(cfg, tmp_path, seconds: float):
    tables, _crs = prepare_grid(cfg, tmp_path / "cache")
    model = Model(tables, cfg.numerics, "cpu")
    hybrid = make_hybrid(model, tables.strip.mesh, cfg.strips.substeps)
    start, wet = hybrid.strip_initial_depth(cfg.initial_levels)
    model.set_depth(initial_depth(cfg.initial_levels, tables, wet))
    hybrid.set_strip_depth(start)
    before = hybrid.volume()
    hybrid.advance(seconds)
    return model, hybrid, before


def test_still_water_stays_still_on_the_mixed_mesh(valley, tmp_path) -> None:
    dem, gpkg = valley
    box = [(X0 - 200, Y0 + 200), (X0 + NX * DX + 200, Y0 + 200), (X0 + NX * DX + 200, Y0 - NY * DX - 200), (X0 - 200, Y0 - NY * DX - 200)]  # past the edge, which a coarse cell straddles
    level = 230.0  # 30 to 56 m on the thalweg: the coarse ghosts beside the strip are wet
    cfg = valley_job(dem, gpkg, True, initial_levels=[{"coordinates": box, "level": level}])
    model, hybrid, before = _still(cfg, tmp_path, 300.0)
    assert hybrid.volume() == pytest.approx(before, rel=1e-6)
    speed = np.nan_to_num(model.cell_speed())
    assert float(speed.max()) < 1e-4
    s = hybrid.state
    n = hybrid.nreal
    assert float(np.abs(s.q).max()) < 0.05  # m3/s through a strip face of 20 m in 30 m of water and more
    assert float(np.hypot(s.Ux[:n], s.Uy[:n]).max()) < 1e-4
    assert int(((s.h[n:] > 0) & (hybrid.gdx > 1.5 * DX)).sum()) > 30, "coarse ghosts are wet"


def test_a_flood_through_the_coarse_hills_closes_the_books_and_peaks_as_on_the_uniform_aligned_mesh(valley, tmp_path) -> None:
    dem, gpkg = valley
    east = X0 + NX * DX - 30.0
    parts = {
        "storm": {"kind": "uniform", "depth_mm": 20.0, "duration_min": 20.0},
        "boundaries": [{"kind": "free", "coordinates": [(east, Y0), (east, Y0 - NY * DX)]}],
        "outputs": {"lines": [{"name": "out", "coordinates": [(X0 + 2200.0, Y0), (X0 + 2200.0, Y0 - NY * DX)]}],
                    "series_every_s": 30.0},
        "run": {"duration_s": 2400.0},
    }  # fmt: skip
    peaks = {}
    for name, mesh in (("uniform", False), ("quad", True)):
        s = run_job(valley_job(dem, gpkg, mesh, **parts), tmp_path / name)
        assert s.exit_code == 0, s.message
        assert abs(s.balance.relative) < 1e-6, (name, s.balance)
        rows = (tmp_path / name / "series" / "line_out.csv").read_text(encoding="utf-8").splitlines()[1:]
        peaks[name] = max(abs(float(r.split(",")[1])) for r in rows)
    print("W82 flood peaks", peaks)
    assert peaks["quad"] == pytest.approx(peaks["uniform"], rel=0.05)


def run_quad_channel(theta: float, floor_m: float = 70.0) -> tuple[float, int, int, int]:
    """W3's channel (tests.strips.test_centres.run_centre_channel) on a quadtree: three of its four 1,280 m blocks at
    40 m, the south-east one at 20 m, the axis on the centre generator's cells inside the coarse tiles. Returns the
    depth at the axis over normal depth, the steps, the strip's cells and its coarse ghosts."""
    from tests.solver.test_poly import BANK, SIDE, T_END, B, K, Q, S, channel, normal_depth
    from tests.solver.test_poly import DX as CDX
    from tests.strips.test_mesher import HALF, _bed
    from wadi2d.config.schema import Numerics, Tables
    from wadi2d.grid.quad import QuadGrid
    from wadi2d.solver.backend import BoundaryCells
    from wadi2d.solver.state import level_of
    from wadi2d.strips.centres import CentreSettings, Line, build_centre_mesh, stations_of
    from wadi2d.strips.hybrid import HybridCpu, ghosts_for
    from wadi2d.strips.quad import settle_on_quad
    from wadi2d.strips.tables import Pixels, build_poly_tables
    from wadi2d.tables import ArrayBed
    from wadi2d.tables.builder import hbar_at_level
    from wadi2d.tables.quad import build_quad_tables

    th = np.radians(theta)
    ca, sa = np.cos(th), np.sin(th)
    xm, ym = 0.5 * SIDE * CDX, -0.5 * SIDE * CDX
    tg, _t, _sc, _tc = channel(theta)  # its padded raster (one cell north and west, 128 x 128) is the quadtree's
    _tg, _t2, _sc2, _tc2, z = _bed(theta)
    level = np.ones((tg.shape[0] // 32, tg.shape[1] // 32), np.int32)
    level[2:, 2:] = 0
    first = QuadGrid.from_levels(tg.mask, tg.x0, tg.y0, CDX, level)
    first.lattice_level = level
    line = Line("axis", np.array([[xm - HALF * ca, ym - HALF * sa], [xm + HALF * ca, ym + HALF * sa]]), rank=50.0)
    s = CentreSettings(dx=CDX)
    pts, _n, _w = stations_of(line, s)
    floors = [(np.full(pts.shape[0], floor_m), np.full(pts.shape[0], floor_m))]
    grid, strip = settle_on_quad(first, lambda lat, forced: build_centre_mesh(lat, [line], floors, s, forced=forced))
    tables = build_quad_tables(grid, ArrayBed(z, CDX / K), Tables(), 0.03)
    model = Model(tables, Numerics(), "cpu")
    ghosts = ghosts_for(strip.geometry, model, tables)
    mesh, _kept = build_poly_tables(strip.geometry, Pixels(z, grid.x0, grid.y0, CDX / K), Tables(), CDX, 0.03, ghosts=ghosts)
    hybrid = HybridCpu(model, mesh, 1)
    yn = normal_depth(B, BANK, Q)
    ny, nx = grid.shape
    jj, ii = np.mgrid[0:ny, 0:nx]
    cx, cy = grid.xy_of(jj, ii)
    sc = (cx - xm) * ca + (cy - ym) * sa
    tc = -(cx - xm) * sa + (cy - ym) * ca
    hc, dtab = grid.from_tiles(tables.hc), grid.from_tiles(tables.dtab)
    wet = (np.abs(tc) < B / 2 + BANK * yn + 2 * CDX) & grid.mask
    hb = np.where(wet, hbar_at_level(100.0 - sc * S + yn, tables.zmin, hc, dtab), 0.0)
    model.set_depth(hb)
    n = hybrid.nreal
    s_cell = (mesh.cx[:n] - xm) * ca + (mesh.cy[:n] - ym) * sa
    t_cell = -(mesh.cx[:n] - xm) * sa + (mesh.cy[:n] - ym) * ca
    strip_wet = np.abs(t_cell) < B / 2 + BANK * yn + 2 * CDX
    hybrid.set_strip_depth(np.where(strip_wet, hybrid.strip_hbar_at_level(100.0 - s_cell * S + yn), 0.0))
    lim = 0.45 * SIDE * CDX
    up = (sc > -lim) & (sc < -lim + 6 * CDX) & (np.abs(tc) < B / 2 + CDX) & grid.mask
    model.set_source(np.where(up, Q / (up.sum() * CDX * CDX), 0.0))
    down = (sc > lim - 6 * CDX) & (sc < lim) & (np.abs(tc) < B + 3 * CDX) & grid.mask
    dj, di = np.nonzero(down)
    index = np.array([model.cell_state_index(int(j), int(i)) for j, i in zip(dj, di, strict=True)], np.int64)
    held, first_at = np.unique(index, return_index=True)
    t, oj, oi = grid.locate_raster(dj[first_at], di[first_at])
    h_cell = grid.to_tiles(hb, np.float64)[t, oj, oi]
    d0 = level_of(h_cell, tables.hc[t, oj, oi].astype(np.float64), tables.dtab[t, oj, oi].astype(np.float64))
    zero = np.zeros(held.size, np.int32)
    model.set_boundary(BoundaryCells(held.astype(np.int32), zero, zero.copy(), d0.astype(np.float32), h_cell.astype(np.float32)))
    hybrid.advance(T_END)
    middle = (np.abs(s_cell) < 0.15 * SIDE * CDX) & (np.abs(t_cell) < 0.51 * CDX)
    depth = float(np.mean((mesh.zmin[:n] + hybrid.state.d[:n] + s_cell * S - 100.0)[middle]))
    return depth / yn, model.stepper.nsteps, n, int((hybrid.gdx > 1.5 * CDX).sum())


@pytest.mark.parametrize("theta", [0.0, 45.0])
def test_w3s_channel_through_coarse_tiles_holds_the_rule(theta: float) -> None:
    """W3's rule, 3 % of the normal depth at the axis, with the strip inside 40 m tiles (W82)."""
    ratio, steps, n, coarse = run_quad_channel(theta)
    print("W82 channel", theta, ratio, steps, n, coarse)
    assert coarse > 50, "the strip's edge meets coarse cells"
    assert ratio == pytest.approx(1.0, abs=0.03), (ratio, steps, n, coarse)
