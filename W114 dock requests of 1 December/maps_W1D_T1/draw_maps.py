"""Max depth, hazard and speed of his W1D T1 run (2026-12-01), at 16 m over a hillshade, for his phone. Read only."""
from pathlib import Path

import fiona
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio
import shapely.geometry
from matplotlib.colors import BoundaryNorm, ListedColormap, LinearSegmentedColormap
from matplotlib.patches import Patch
from rasterio.enums import Resampling
from rasterio.warp import reproject

RUN = Path(r"D:\Mojtaba\Renardet\2224 WS11\Wadi 2D test\W2D test 1\Output1\Hybrid2D\pixels")
DEM5 = Path(r"D:\Mojtaba\Renardet\2224 WS11\Batinah\Block 2\Hydrology\Terrain\GGC_2_MERGE_HDSM_5.tif")
OUT = Path(__file__).parent
STEP = 8  # 2 m pixels read 8 to 1: 16 m


def read(name, resampling=None):
    """The whole 2 m map, then the largest value of each 8 x 8 block: a thin wadi keeps its deepest pixel."""
    with rasterio.open(RUN / f"pixel_{name}.tif") as s:
        h, w = s.height // STEP, s.width // STEP
        a = s.read(1, window=((0, h * STEP), (0, w * STEP)))
        nodata = s.nodata
        transform = s.transform * s.transform.scale(STEP, STEP)
        crs = s.crs
    a = a.astype(np.float32)
    if nodata is not None:
        a[a == nodata] = -np.inf if name != "hazard" else 0
    block = a.reshape(h, STEP, w, STEP).max(axis=(1, 3))
    block[~np.isfinite(block)] = 0.0
    return np.ma.masked_less_equal(block, 0.0), transform, crs, (h, w)


depth, T, crs, shape = read("depth", Resampling.max)
speed, _, _, _ = read("speed", Resampling.max)
hazard, _, _, _ = read("hazard", Resampling.max)
ground = np.full(shape, np.nan, np.float32)
with rasterio.open(DEM5) as d:
    reproject(rasterio.band(d, 1), ground, dst_transform=T, dst_crs=crs, resampling=Resampling.average, dst_nodata=np.nan)
gy, gx = np.gradient(np.nan_to_num(ground, nan=np.nanmean(ground)), 16.0)
az, alt = np.radians(315), np.radians(45)
shade = np.sin(alt) * np.cos(np.arctan(np.hypot(gx, gy))) + np.cos(alt) * np.sin(np.arctan(np.hypot(gx, gy))) * np.cos(az - np.arctan2(-gx, gy))
shade = np.where(np.isfinite(ground), np.clip(shade, 0, 1), np.nan)
left, top = T.c, T.f
extent = (left, left + T.a * shape[1], top + T.e * shape[0], top)
layers = {"boundaries": [shapely.geometry.shape(f["geometry"]) for f in fiona.open(RUN / "map_layers.gpkg", layer="boundaries")],
          # the job's own domain: the maps' layer of that name traces round the aligned-cell corridors
          "domain": [shapely.geometry.shape(f["geometry"]) for f in fiona.open(RUN.parent / "inputs" / "domain.geojson")]}


def outline(ax):
    from shapely.ops import unary_union

    whole = unary_union(layers["domain"])  # the domain's outer edge only: the layer's inner pieces follow the wadis
    for p in getattr(whole, "geoms", [whole]):
        if p.area > 0.01 * whole.area:
            ax.plot(*p.exterior.xy, color="#222222", lw=0.6)
    for g in layers["boundaries"]:
        for p in getattr(g, "geoms", [g]):
            ax.plot(*p.xy, color="#e0001b", lw=1.4)


def frame(title, note):
    fig, ax = plt.subplots(figsize=(10, 11), dpi=220)
    ax.imshow(shade, extent=extent, cmap="gray", vmin=-0.6, vmax=1, alpha=0.4, interpolation="bilinear")
    ax.set_title(title, fontsize=13, loc="left", fontweight="bold")
    ax.text(0.0, -0.035, note, transform=ax.transAxes, fontsize=7.5, color="#444444", va="top")
    ax.set_xticks([]), ax.set_yticks([])
    x0, y0 = extent[0] + 0.04 * (extent[1] - extent[0]), extent[2] + 0.04 * (extent[3] - extent[2])
    ax.plot([x0, x0 + 10000], [y0, y0], color="black", lw=3)
    ax.text(x0 + 5000, y0 + 700, "10 km", ha="center", fontsize=8)
    ax.annotate("N", xy=(0.95, 0.95), xytext=(0.95, 0.88), xycoords="axes fraction", ha="center", fontsize=10,
                arrowprops=dict(arrowstyle="-|>", color="black"))
    return fig, ax


NOTE = "W1D T1, 2D model, 48 h simulated; maxima over the run; drawn at 16 m from the 2 m maps of record (largest pixel kept). Water under 0.1 m not shown."

# Depth
bounds = [0.1, 0.3, 0.6, 1.0, 2.0, 3.0, 5.0, 50.0]
cols = ["#deebf7", "#a2cae5", "#73b2d8", "#4292c6", "#2171b5", "#08519c", "#08306b"]
fig, ax = frame(f"Maximum depth (deepest {float(depth.max()):.1f} m)", NOTE)
d = np.ma.masked_less(depth, 0.1)
ax.imshow(d, extent=extent, cmap=ListedColormap(cols), norm=BoundaryNorm(bounds, len(cols)), interpolation="nearest")
outline(ax)
ax.legend(handles=[Patch(color=c, label=f"{a:g} to {b:g} m" if b < 50 else f"over {a:g} m") for c, a, b in zip(cols, bounds, bounds[1:])],
          loc="lower right", fontsize=7.5, title="Depth", title_fontsize=8, framealpha=0.9)
fig.savefig(OUT / "W1D_T1_max_depth.png", bbox_inches="tight"); plt.close(fig)

# Hazard H1-H6 (AIDR, the classes the run wrote)
aidr = ["#0000ff", "#0080ff", "#00ffff", "#00ff00", "#ffff00", "#ff0000"]
words = ["H1 safe for people, vehicles, buildings", "H2 unsafe for small vehicles", "H3 unsafe for vehicles, children, elderly",
         "H4 unsafe for people and vehicles", "H5 unsafe for all; buildings need design", "H6 unsafe for all; buildings vulnerable"]
fig, ax = frame("Maximum flood hazard (AIDR H1 to H6)", NOTE)
hz = np.ma.masked_less(hazard, 1)
ax.imshow(hz, extent=extent, cmap=ListedColormap(aidr), norm=BoundaryNorm(np.arange(0.5, 7.5, 1), 6), interpolation="nearest")
outline(ax)
ax.legend(handles=[Patch(color=c, label=w) for c, w in zip(aidr, words)], loc="lower right", fontsize=7, title="Hazard", title_fontsize=8, framealpha=0.9)
fig.savefig(OUT / "W1D_T1_max_hazard.png", bbox_inches="tight"); plt.close(fig)

# Speed
sb = [0.0, 0.5, 1.0, 2.0, 3.0, 4.0, 5.0, 25.0]
sc = ["#2c7bb6", "#6ea8cf", "#abd9e9", "#ffffbf", "#fdd28a", "#fdae61", "#d7191c"]
fig, ax = frame(f"Maximum velocity (fastest {float(speed.max()):.1f} m/s)", NOTE)
s = np.ma.masked_where(np.ma.getmaskarray(d) | (speed <= 0), speed)
ax.imshow(s, extent=extent, cmap=ListedColormap(sc), norm=BoundaryNorm(sb, len(sc)), interpolation="nearest")
outline(ax)
ax.legend(handles=[Patch(color=c, label=f"{a:g} to {b:g} m/s" if b < 25 else f"over {a:g} m/s") for c, a, b in zip(sc, sb, sb[1:])],
          loc="lower right", fontsize=7.5, title="Velocity", title_fontsize=8, framealpha=0.9)
fig.savefig(OUT / "W1D_T1_max_velocity.png", bbox_inches="tight"); plt.close(fig)
print("maps written", float(depth.max()), float(speed.max()), int(hazard.max()))
