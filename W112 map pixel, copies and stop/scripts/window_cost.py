"""Cost of the wet-share copies of one 2048 x 2048 window of W106's 0.5 m maps (read only), and of a LERC round trip
in memory, to choose how the copies are built while the maps are drawn."""

import sys
import time
from pathlib import Path

import numpy as np
import rasterio
from rasterio.io import MemoryFile
from rasterio.windows import Window

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wadi2d.products.overviews import block_mean, block_mode, wet_blocks  # noqa: E402

RUN = Path(r"D:\Mojtaba\Renardet\Wadi2D\W106 Block 2 from the dock, gaps fixed\runs\Hybrid2D_5\pixels")
FACTORS = [2, 4, 8, 16, 32, 64, 128, 256, 512]
with rasterio.open(RUN / "pixel_hazard.tif") as src:
    # the window with most wet pixels among a few candidates near the middle
    best, where = -1, None
    for r in range(20, 30):
        for c in range(20, 30):
            w = Window(c * 2048, r * 2048, 2048, 2048)
            n = int((src.read(1, window=w, out_shape=(256, 256)) > 0).sum())
            if n > best:
                best, where = n, w
print("window", where, "wet share of a coarse read", best / 65536)
with rasterio.open(RUN / "pixel_depth.tif") as src:
    t = time.time()
    depth = src.read(1, window=where)
    print("read depth", round(time.time() - t, 3))
    prof = src.profile
with rasterio.open(RUN / "pixel_speed.tif") as src:
    speed = src.read(1, window=where)
with rasterio.open(RUN / "pixel_hazard.tif") as src:
    haz = src.read(1, window=where)
wet = (depth != -9999.0) & np.isfinite(depth)
print("wet share", wet.mean())
t = time.time()
for f in FACTORS:
    keep, mean = wet_blocks(depth, wet, f, 0.1, 0.25)
print("wet_blocks, 9 levels", round(time.time() - t, 3))
t = time.time()
for f in FACTORS:
    block_mean(speed, np.isfinite(speed) & (speed != -9999.0), f)
print("block_mean, 9 levels", round(time.time() - t, 3))
t = time.time()
for f in FACTORS:
    block_mode(haz, f)
print("block_mode, 9 levels", round(time.time() - t, 3))

# the LERC round trip: the window written alone into a memory file with the raster's own profile, read back
prof.update(width=2048, height=2048, compress="lerc", max_z_error=0.001)
prof.pop("blockxsize", None)
prof.update(blockxsize=256, blockysize=256, tiled=True)
for p in ("zlevel", "predictor"):
    prof.pop(p, None)
t = time.time()
with MemoryFile() as mem:
    with mem.open(**prof) as dst:
        dst.write(depth, 1)
    with mem.open() as back:
        again = back.read(1)
print("LERC round trip", round(time.time() - t, 3), "equal to the file's values:", bool(np.array_equal(again, depth)))
