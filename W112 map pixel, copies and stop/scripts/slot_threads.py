"""Whether empty slots built in threads run side by side (GDAL releases the GIL), on Block 2's 0.5 m raster size; and
whether a raw window LERC-encoded in a memory file reads back as the real file reads it, edge windows included."""

import sys
import threading
import time
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.io import MemoryFile
from rasterio.windows import Window

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wadi2d.io.geotiff import float_record, overview_levels, raster_profile  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "runs" / "slot_test"
OUT.mkdir(parents=True, exist_ok=True)


def slots(path, shape, results, key):
    prof = float_record(raster_profile(shape, 0.5, 400000, 2800000, "EPSG:32640"), 0.001)
    t = time.time()
    with rasterio.open(path, "w", dtype="float32", nodata=-9999.0, **prof) as dst:
        with rasterio.Env(GDAL_NUM_THREADS="ALL_CPUS"):
            dst.build_overviews(overview_levels(shape), Resampling.nearest)
    results[key] = time.time() - t


shape = (93600, 97640)
results: dict = {}
t = time.time()
slots(OUT / "one.tif", shape, results, "one")
print("one alone", round(results["one"], 1))
threads = [threading.Thread(target=slots, args=(OUT / f"p{i}.tif", shape, results, i)) for i in range(4)]
t = time.time()
for th in threads:
    th.start()
ticks = 0
while any(th.is_alive() for th in threads):  # the main thread keeps working: it is starved if the GIL is held
    s = time.time()
    np.sum(np.ones(10_000_000))
    ticks += 1
for th in threads:
    th.join()
print("four in threads", round(time.time() - t, 1), {k: round(v, 1) for k, v in results.items()}, "main ticks", ticks)

# raw values (not decoded ones) through the real writer at a 2048 window and an edge window, against a memory file
rng = np.random.default_rng(1)
H, W = 2048 + 700, 2048 + 333
raw = (rng.gamma(1.5, 0.8, (H, W)) + rng.normal(0, 1e-4, (H, W))).astype(np.float32)
raw[rng.random((H, W)) < 0.3] = -9999.0
raw[:, 1500:1600] = -9999.0
prof = float_record(raster_profile((H, W), 0.5, 400000, 2800000, "EPSG:32640"), 0.001)
with rasterio.open(OUT / "raw.tif", "w", dtype="float32", nodata=-9999.0, **prof) as dst:
    for r0 in (0, 2048):
        for c0 in (0, 2048):
            h, w = min(2048, H - r0), min(2048, W - c0)
            dst.write(raw[r0 : r0 + h, c0 : c0 + w], 1, window=Window(c0, r0, w, h))
with rasterio.open(OUT / "raw.tif") as src:
    back = src.read(1)
same = True
for r0 in (0, 2048):
    for c0 in (0, 2048):
        h, w = min(2048, H - r0), min(2048, W - c0)
        mp = {**prof, "width": w, "height": h, "compress": "lerc"}
        with MemoryFile() as mem:
            with mem.open(dtype="float32", nodata=-9999.0, **mp) as d:
                d.write(raw[r0 : r0 + h, c0 : c0 + w], 1)
            with mem.open() as d:
                again = d.read(1)
        eq = np.array_equal(again, back[r0 : r0 + h, c0 : c0 + w])
        lossy = not np.array_equal(again, raw[r0 : r0 + h, c0 : c0 + w])
        print("window", r0, c0, (h, w), "memory file == real file:", eq, "| lossy:", lossy)
        same &= eq
print("all equal:", same)
