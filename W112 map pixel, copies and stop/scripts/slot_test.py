"""How cheaply the slots of the reduced copies can be made on a Block 2 sized raster (93,600 x 97,640 at 0.5 m)."""

import os
import sys
import time
import types
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.windows import Window

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wadi2d.io.geotiff import float_record, overview_levels, raster_profile  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "runs" / "slot_test"
OUT.mkdir(parents=True, exist_ok=True)
shape = (93600, 97640)
prof = float_record(raster_profile(shape, 0.5, 400000, 2800000, "EPSG:32640"), 0.001)
levels = overview_levels(shape)
print(levels)
for mode in ["nearest_first"]:
    path = OUT / f"{mode}.tif"
    t = time.time()
    with rasterio.open(path, "w", dtype="float32", nodata=-9999.0, **prof) as dst:
        if mode == "none":
            try:
                dst.build_overviews(levels, types.SimpleNamespace(name="none", value=99))
            except Exception as e:  # noqa: BLE001
                print("none failed", repr(e))
        else:
            with rasterio.Env(GDAL_NUM_THREADS="ALL_CPUS"):
                dst.build_overviews(levels, Resampling.nearest)
        print(mode, "slots", round(time.time() - t, 2))
        dst.write(np.full((2048, 2048), 1.5, np.float32), 1, window=Window(4096, 4096, 2048, 2048))
    print(mode, "total", round(time.time() - t, 2), os.path.getsize(path))
    with rasterio.open(path) as s:
        print(s.overviews(1))
    with rasterio.open(path, overview_level=0) as lv:
        a = lv.read(1, window=Window(2048, 2048, 1024, 1024))
        print("level 0 after a full-res write:", a.min(), a.max(), lv.shape)
