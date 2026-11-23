"""Repair a run's rasters of record whose reduced levels W108's first remake damaged: each raster written afresh from its
full resolution (same profile, same tiling, so LERC lands every value on the same grid), then the copies remade once.
Checks the full resolution equal to the old file's and every level readable. Usage: python repair_rasters.py RUN."""

import sys
from pathlib import Path

import numpy as np
import rasterio

from wadi2d.engine.cli import main
from wadi2d.io.geotiff import write_band

run = Path(sys.argv[1])
folder = run / "pixels"
names = ("pixel_depth.tif", "pixel_speed.tif", "pixel_level.tif", "pixel_hazard.tif", "pixel_dv.tif")
for name in names:
    path = folder / name
    if not path.is_file():
        continue
    with rasterio.open(path) as src:
        band = src.read(1)
        profile = {k: v for k, v in src.profile.items() if k not in ("dtype", "nodata", "count")}
        profile.update(count=1)
        nodata = src.nodata
        tags = src.tags() or None
        if src.compression and src.compression.name.upper().startswith("LERC"):
            profile["compress"] = "LERC_DEFLATE"
            profile["max_z_error"] = float(src.tags(ns="IMAGE_STRUCTURE").get("MAX_Z_ERROR", 0.0))
    fresh = folder / f"{path.stem}.fresh{path.suffix}"
    write_band(fresh, band, profile, nodata, tags, "nearest")
    with rasterio.open(fresh) as check:
        same = np.array_equal(check.read(1), band)
    if not same:
        fresh.unlink()
        raise SystemExit(f"{name}: the rewrite changed values; left as it was")
    fresh.replace(path)
    print(name, "rewritten, values identical", flush=True)
code = main(["copies", str(run)])
for name in names:
    path = folder / name
    if not path.is_file():
        continue
    with rasterio.open(path) as src:
        count = len(src.overviews(1))
    for level in range(count):
        with rasterio.open(path, overview_level=level) as o:
            o.read(1)
    print(name, "every level reads", flush=True)
raise SystemExit(code)
