import time, sys, numpy as np, rasterio
from pathlib import Path
from wadi2d.io.job_paths import read_resolved
from wadi2d.run import prepare_grid
from wadi2d.products.pixels import array_module
from wadi2d.render.lattice_window import LatticeWindow
run = Path(r"D:/Mojtaba/Renardet/2224 WS11/Wadi 2D test/W2D test 1/Output1/Hybrid2D")
cfg = read_resolved(run)
t = time.time(); tables, crs = prepare_grid(cfg, Path(cfg.grid.cache_dir)); print("tables", round(time.time()-t), "s", flush=True)
lat = np.load(run / "strip_lattice.npz"); i = len(lat["rows"]) // 2
g = tables.grid; x = g.x0 + (lat["cols"][i] + .5) * g.dx; y = g.y0 - (lat["rows"][i] + .5) * g.dx
win = (x - 1500, y - 1500, x + 1500, y + 1500)
xp = array_module("gpu")
t = time.time(); lw = LatticeWindow(cfg, tables, run, win, xp); print("window ready", round(time.time()-t, 1), "s box", lw.box, "pixel", lw.pixel, flush=True)
for f in (96, 191):
    t = time.time(); out = lw.frame(f); print("frame", f, round(time.time()-t, 2), "s wet", round(float(np.isfinite(out["depth"]).mean()), 3), "max", np.nanmax(out["depth"]), flush=True)
np.save(r"C:/Users/mojtaba/AppData/Local/Temp/claude/0411bb1eda7ca588/563cf3f8-070b-42eb-82ea-489205b14695/scratchpad/lw_f96.npy", lw.frame(96)["depth"])
# frame <= record maximum
top, left, h, w = lw.box
with rasterio.open(run / "pixels/pixel_depth.tif") as r:
    col0 = int(round((g.x0 + left * lw.pixel - r.transform.c) / lw.pixel)); row0 = int(round((r.transform.f - (g.y0 - top * lw.pixel)) / lw.pixel))
    rec = r.read(1, window=((row0, row0 + h), (col0, col0 + w)), boundless=True, fill_value=-9999)
rec = np.where(rec <= -9000, np.nan, rec)
d = out["depth"]
both = np.isfinite(d) & np.isfinite(rec)
print("pixels wet in frame 191:", int(np.isfinite(d).sum()), "| over the record max by >1 cm:", int((d[both] > rec[both] + 0.01).sum()), "| wet where record dry:", int((np.isfinite(d) & ~np.isfinite(rec)).sum()))
lw.close()
