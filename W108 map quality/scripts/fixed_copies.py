"""Copies of a run's pixel rasters with the reduced copies (overviews) remade the proposed way, for review in QGIS.

Depth: the mean over each block with dry pixels as zero depth, then cut at the run's depth threshold.
Speed and level: the mean over the block's wet pixels, kept only where the depth copy is wet.
Hazard: the commonest class over the block counting dry pixels, kept only where the depth copy is wet.
The full-resolution band is copied unchanged. Run with QGIS's Python (GDAL bindings): python fixed_copies.py RUN OUT.
"""

import shutil
import sys
from pathlib import Path

import numpy as np
from osgeo import gdal

gdal.UseExceptions()
RUN, OUT = Path(sys.argv[1]), Path(sys.argv[2])
THRESHOLD = float(sys.argv[3]) if len(sys.argv) > 3 else 0.1
SHARE = float(sys.argv[4]) if len(sys.argv) > 4 else 0.0
"""0: depth averaged with dry as zero; above 0: the mean of the wet pixels where at least this share of the block is wet."""
FACTORS = (2, 4, 8, 16, 32, 64, 128)
OUT.mkdir(parents=True, exist_ok=True)


def blocks(a, f):
    h, w = -(-a.shape[0] // f) * f, -(-a.shape[1] // f) * f
    p = np.zeros((h, w), a.dtype)
    p[: a.shape[0], : a.shape[1]] = a
    return p.reshape(h // f, f, w // f, f)


def load(name):
    ds = gdal.Open(str(RUN / "pixels" / f"pixel_{name}.tif"))
    b = ds.GetRasterBand(1)
    return b.ReadAsArray(), b.GetNoDataValue()


depth, dnod = load("depth")
wet = depth != dnod
d0 = np.where(wet, depth, 0.0).astype(np.float32)
copies = {}
for f in FACTORS:
    m = blocks(d0, f).mean(axis=(1, 3))
    if SHARE > 0.0:
        share = blocks(wet, f).mean(axis=(1, 3))
        m = np.where(share > 0, m / np.maximum(share, 1e-9), 0.0)
        copies[f] = (share >= SHARE) & (m >= THRESHOLD)
    else:
        copies[f] = m >= THRESHOLD
    copies[("depth", f)] = np.where(copies[f], m, dnod).astype(np.float32)
del d0

for name in ("depth", "speed", "level", "hazard"):
    src = RUN / "pixels" / f"pixel_{name}.tif"
    if not src.is_file():
        continue
    dst = OUT / src.name
    shutil.copy2(src, dst)
    ds = gdal.Open(str(dst), gdal.GA_Update)
    ds.BuildOverviews("NEAREST", list(FACTORS))  # the slots; every one is overwritten below
    band = ds.GetRasterBand(1)
    if name != "depth":
        a, nod = load(name)
        good = a != nod if name != "hazard" else a > 0
    for i, f in enumerate(FACTORS):
        ov = band.GetOverview(i)
        rows, cols = ov.YSize, ov.XSize
        keep = copies[f][:rows, :cols]
        if name == "depth":
            out = copies[("depth", f)][:rows, :cols]
        elif name == "hazard":
            cls = blocks(np.where(good, a, 0).astype(np.uint8), f)
            counts = np.stack([(cls == k).sum(axis=(1, 3)) for k in range(7)])
            out = np.where(keep, counts[1:].argmax(axis=0) + 1, 0).astype(np.uint8)[:rows, :cols]
        else:
            s = blocks(np.where(good, a, 0).astype(np.float64), f).sum(axis=(1, 3))
            n = blocks(good.astype(np.int32), f).sum(axis=(1, 3))
            mean = np.where(n > 0, s / np.maximum(n, 1), nod)
            out = np.where(keep[: mean.shape[0], : mean.shape[1]], mean[:rows, :cols], nod).astype(np.float32)
        ov.WriteArray(out[:rows, :cols])
    ds.FlushCache()
    ds = None
    print(name, "done", flush=True)
