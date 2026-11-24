"""W110: each W106 run's maps of record before and after the mean-depth join, read in strips."""
import json, numpy as np, rasterio
from rasterio.windows import Window
R = "D:/Mojtaba/Renardet/Wadi2D/W106 Block 2 from the dock, gaps fixed/runs/"
for run in ("2D", "HybridLumped", "Hybrid2D"):
    old, new = R + run + "/pixels_before_W110/", R + run + "/pixels/"
    tot = {"vol_old": 0.0, "vol_new": 0.0, "wet_old": 0, "wet_new": 0, "moved": 0, "moved_big": 0}
    with rasterio.open(old + "pixel_depth.tif") as a, rasterio.open(new + "pixel_depth.tif") as b:
        px = a.res[0] ** 2
        for r0 in range(0, a.height, 2048):
            w = Window(0, r0, a.width, min(2048, a.height - r0))
            x = a.read(1, window=w); y = b.read(1, window=w)
            x = np.where(x > -1, x, 0.0).astype(np.float64); y = np.where(y > -1, y, 0.0).astype(np.float64)
            tot["vol_old"] += x.sum() * px; tot["vol_new"] += y.sum() * px
            tot["wet_old"] += int((x >= 0.1).sum()); tot["wet_new"] += int((y >= 0.1).sum())
            d = np.abs(y - x); tot["moved"] += int((d > 0.05).sum()); tot["moved_big"] += int((d > 0.5).sum())
    ko = json.load(open(old + "pixels.json"))["class_km2"]; kn = json.load(open(new + "pixels.json"))["class_km2"]
    km2 = px / 1e6
    print(f"{run}: water drawn {tot['vol_old']/1e6:.2f} -> {tot['vol_new']/1e6:.2f} Mm3 ({100*(tot['vol_new']/tot['vol_old']-1):+.2f} %); "
          f"over 0.1 m {tot['wet_old']*km2:.1f} -> {tot['wet_new']*km2:.1f} km2; pixels moved >5 cm {tot['moved']*km2:.2f} km2, >0.5 m {tot['moved_big']*km2:.2f} km2")
    print("   hazard km2 old", ko); print("   hazard km2 new", kn)
