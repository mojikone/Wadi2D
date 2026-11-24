import sys, numpy as np, rasterio, geopandas as gpd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
from rasterio.windows import from_bounds
from shapely.geometry import box
base = "W106 Block 2 from the dock, gaps fixed/runs/"
cx, cy = float(sys.argv[1]), float(sys.argv[2]); half = float(sys.argv[3]); out = sys.argv[4]
b = (cx - half, cy - half * 0.6, cx + half, cy + half * 0.6)
fig, axes = plt.subplots(1, 2, figsize=(22, 7))
for ax, r in zip(axes, ["2D", "HybridLumped"]):
    with rasterio.open(base + r + "/pixels/pixel_depth.tif") as s:
        w = from_bounds(*b, s.transform); a = s.read(1, window=w, masked=True)
    ax.imshow(a, extent=(b[0], b[2], b[1], b[3]), cmap="Blues", vmin=0, vmax=4, interpolation="nearest")
    g = gpd.read_file(base + r + "/cell_grid.gpkg", bbox=box(*b))
    g.clip(box(*b)).plot(ax=ax, color="red", linewidth=0.25)
    ax.set_title(r); ax.set_xlim(b[0], b[2]); ax.set_ylim(b[1], b[3])
fig.tight_layout(); fig.savefig(out, dpi=110)
