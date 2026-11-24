import sys, numpy as np, rasterio, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
from rasterio.windows import from_bounds
S = sys.argv[1]
dem = r"D:\Mojtaba\Renardet\2224 WS11\Batinah\Block 2\Hydrology\Terrain\GGC_2_MERGE_HDSM.tif"
src = {"record": "D:/Mojtaba/Renardet/Wadi2D/W106 Block 2 from the dock, gaps fixed/runs/2D/pixels/", "frames only": S + "/w110_frames/", "peaks only": S + "/w110_peak/", "no moves": S + "/w110_corners/", "alike on mean": S + "/w110_alike_mean/", "branch": S + "/w110_branch/"}
lines = {"spot 2 along y=2715992": (432300, 2715992, 432360, 2715992, 16),
         "spot 2 across x=432335": (432335, 2715980, 432335, 2716004, 13),
         "spot 5 along y=2715556": (432571, 2715556, 432595, 2715556, 7),
         "spot 7 across x=432880": (432880, 2715315, 432880, 2715291, 13)}
for name, (x0, y0, x1, y1, n) in lines.items():
    xs, ys = np.linspace(x0, x1, n), np.linspace(y0, y1, n)
    with rasterio.open(dem) as d:
        g = np.array([v[0] for v in d.sample(zip(xs, ys))])
    print(name, "\n  ground  " + " ".join(f"{v:7.2f}" for v in g))
    for k, f in src.items():
        with rasterio.open(f + "pixel_depth.tif") as p:
            dep = np.array([v[0] for v in p.sample(zip(xs, ys))])
        lev = np.where(dep > -1, g + dep, np.nan)
        print(f"  {k:12s}" + " ".join(f"{v:7.2f}" for v in lev))
b = (432280, 2715270, 432960, 2716040)
fig, axes = plt.subplots(1, 6, figsize=(48, 9))
for ax, (k, f) in zip(axes, src.items()):
    with rasterio.open(f + "pixel_depth.tif") as s:
        a = s.read(1, window=from_bounds(*b, s.transform), masked=True)
    ax.imshow(a, extent=(b[0], b[2], b[1], b[3]), cmap="Blues", vmin=0, vmax=4, interpolation="nearest"); ax.set_title(k)
fig.tight_layout(); fig.savefig(S + "/shots/three_ways.png", dpi=80)
