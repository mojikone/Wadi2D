"""The numbers behind the still-water test of tests/strips/test_strips_in_quadtree.py, printed (W82)."""

import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import fiona  # noqa: E402
from shapely.geometry import LineString, mapping  # noqa: E402

from tests.engine.conftest import X0, Y0  # noqa: E402
from tests.strips import test_strips_in_quadtree as T  # noqa: E402

tmp = Path(tempfile.mkdtemp())
dem = T.write_dem(tmp / "v.tif", T.valley_z(), T.PIXEL)
gpkg = tmp / "l.gpkg"
schema = {"geometry": "LineString", "properties": {"area_km2": "float", "incised_m": "float"}}
with fiona.open(gpkg, "w", driver="GPKG", layer="thalwegs", schema=schema, crs="EPSG:32640") as d:
    line = LineString([(X0 + 70, Y0 - T.MID), (X0 + T.NX * T.DX - 150, Y0 - T.MID)])
    d.write({"geometry": mapping(line), "properties": {"area_km2": 5.0, "incised_m": 2.0}})
box = [(X0 - 200, Y0 + 200), (X0 + T.NX * T.DX + 200, Y0 + 200), (X0 + T.NX * T.DX + 200, Y0 - T.NY * T.DX - 200), (X0 - 200, Y0 - T.NY * T.DX - 200)]
level = float(sys.argv[1]) if len(sys.argv) > 1 else 195.0
mode = sys.argv[2] if len(sys.argv) > 2 else "quad"
if mode == "u40":  # uniform 40 m squares, no strip, no mesh
    from tests.engine.conftest import job
    from wadi2d.forcing import initial_depth
    from wadi2d.run import prepare_grid
    from wadi2d.solver.model import Model

    cfg = job(dem, T.NX // 2, T.NY // 2, 2 * T.DX, initial_levels=[{"coordinates": box, "level": level}])
    tables, _ = prepare_grid(cfg, tmp / "cache")
    model = Model(tables, cfg.numerics, "cpu")
    model.set_depth(initial_depth(cfg.initial_levels, tables))
    v0 = model.volume()
    model.advance(300.0)
    sp = np.nan_to_num(model.cell_speed())
    print("uniform 40 m: relative volume", model.volume() / v0 - 1, "max speed", float(sp.max()))
    raise SystemExit
if mode == "bare":  # the quadtree alone, no strip
    from tests.engine.conftest import job
    from wadi2d.forcing import initial_depth
    from wadi2d.run import prepare_grid
    from wadi2d.solver.model import Model

    cfg = job(dem, T.NX, T.NY, T.DX, mesh={"enabled": True, "coarse_dx": 2 * T.DX, "steep_slope": float(sys.argv[3]) if len(sys.argv) > 3 else 0.20, "min_dx": T.DX},
              initial_levels=[{"coordinates": box, "level": level}])
    tables, _ = prepare_grid(cfg, tmp / "cache")
    model = Model(tables, cfg.numerics, "cpu")
    model.set_depth(initial_depth(cfg.initial_levels, tables))
    from wadi2d.solver.state import state_to_tiles

    eta = state_to_tiles(model.grid, np.asarray(model.host.to_state(tables.zmin)) + np.asarray(model.backend.d if hasattr(model.backend, "d") else 0))
    wet = state_to_tiles(model.grid, np.asarray(model.backend.h)) > 0
    lvl = np.broadcast_to(model.grid.level[:, None, None], wet.shape)
    for s_ in (0, 1):
        on = wet & (lvl == s_) & model.grid.cells
        if on.any():
            print("start level error, tiles at level", s_, float(np.abs(eta[on] - level).max()))
    v0 = model.volume()
    model.advance(300.0)
    sp = np.nan_to_num(model.cell_speed())
    print("bare quad: relative volume", model.volume() / v0 - 1, "max speed", float(sp.max()))
    j, i = np.unravel_index(int(sp.argmax()), sp.shape)
    lv = model.grid.from_tiles(np.broadcast_to(model.grid.level[:, None, None], (model.grid.ntiles, 32, 32)).astype(np.int32))
    print("at raster", j, i, "x", model.grid.x0 + (i + 0.5) * model.grid.dx - X0, "y off mid", Y0 - (model.grid.y0 - (j + 0.5) * model.grid.dx) - T.MID, "level", lv[j, i])
    for lvl in (0, 1):
        on = (lv == lvl) & model.grid.mask
        print("tiles at level", lvl, "max speed", float(sp[on].max()) if on.any() else None)
    h0 = initial_depth(cfg.initial_levels, tables)
    print("depth there", float(h0[j, i]))
    raise SystemExit
cfg = T.valley_job(dem, gpkg, mode == "quad", initial_levels=[{"coordinates": box, "level": level}])
model, hybrid, before = T._still(cfg, tmp, 300.0)
s, n = hybrid.state, hybrid.nreal
print("tiles by level", np.bincount(model.grid.level[1:]).tolist() if mode == "quad" else "uniform", "cells", int(model.grid.mask.sum()), "strip", n,
      "ghosts", hybrid.ghost.size, "coarse ghosts", int((hybrid.gdx > 30).sum()),
      "wet coarse ghosts", int(((s.h[n:] > 0) & (hybrid.gdx > 30)).sum()))
print("relative volume change", hybrid.volume() / before - 1.0)
print("max square speed", float(np.nan_to_num(model.cell_speed()).max()), "m/s; max strip face q", float(np.abs(s.q).max()),
      "m3/s; max strip cell speed", float(np.hypot(s.Ux[:n], s.Uy[:n]).max()), "m/s")
