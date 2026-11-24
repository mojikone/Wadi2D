"""Whether a LERC raster created with its slots, then opened again for update, encodes new windows with the error it
was made with: a raw window written through the update handle against the same window LERC-encoded in memory."""

import sys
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
H, W = 3000, 2500
prof = float_record(raster_profile((H, W), 0.5, 400000, 2800000, "EPSG:32640"), 0.001)
rng = np.random.default_rng(2)
raw = (rng.gamma(1.5, 0.8, (2048, 2048))).astype(np.float32)
raw[rng.random(raw.shape) < 0.3] = -9999.0
with rasterio.open(OUT / "upd.tif", "w", dtype="float32", nodata=-9999.0, **prof) as dst:
    dst.build_overviews(overview_levels((H, W)), Resampling.nearest)
for options in ({}, {"max_z_error": 0.001}):
    with rasterio.open(OUT / "upd.tif", "r+", **options) as dst:
        dst.write(raw, 1, window=Window(0, 0, 2048, 2048))
    with rasterio.open(OUT / "upd.tif") as src:
        back = src.read(1, window=Window(0, 0, 2048, 2048))
    mp = {**prof, "width": 2048, "height": 2048, "compress": "lerc"}
    with MemoryFile() as mem:
        with mem.open(dtype="float32", nodata=-9999.0, **mp) as d:
            d.write(raw, 1)
        with mem.open() as d:
            again = d.read(1)
    print(options, "update == memory LERC:", np.array_equal(back, again), "| exact raw kept:", np.array_equal(back, raw))
