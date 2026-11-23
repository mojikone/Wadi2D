"""W109 phase 4: the window's pixel depth (at least 0.1 m) for each variant side by side, the aligned cells drawn over it.
python hill_picture.py <work folder> <out.png> variant..."""

import sys
from pathlib import Path

import fiona
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import rasterio  # noqa: E402
import shapely.geometry as g  # noqa: E402
from rasterio.windows import from_bounds  # noqa: E402

BOX = (430400.0, 2735600.0, 431200.0, 2736400.0)
work, out, names = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
fig, axes = plt.subplots(1, len(names), figsize=(4.2 * len(names), 4.6), squeeze=False)
box = g.box(*BOX)
for ax, name in zip(axes[0], names, strict=True):
    with rasterio.open(work / name / "run" / "pixels" / "pixel_depth.tif") as src:
        depth = src.read(1, window=from_bounds(*BOX, transform=src.transform), masked=True).filled(0.0)
    shown = np.where(depth >= 0.1, depth, np.nan)
    ax.imshow(shown, extent=(BOX[0], BOX[2], BOX[1], BOX[3]), cmap="Blues", vmin=0.0, vmax=1.0, interpolation="nearest")
    cells = work / name / "mesh" / "strip_mesh.gpkg"
    if cells.exists():
        with fiona.open(cells) as layer:
            for f in layer:
                shape = g.shape(f["geometry"])
                for shape in (getattr(shape, "geoms", None) or [shape]) if box.intersects(shape) else []:
                    x, y = shape.exterior.xy
                    ax.plot(x, y, color="#c05000", linewidth=0.25)
    ax.set_xlim(BOX[0], BOX[2])
    ax.set_ylim(BOX[1], BOX[3])
    ax.set_title(name, fontsize=10)
    ax.set_xticks([])
    ax.set_yticks([])
fig.suptitle("W108 hill window: pixel depth of record at 0.1 m and over (blue, 0 to 1 m), aligned cells (orange)", fontsize=10)
fig.tight_layout()
fig.savefig(out, dpi=150)
print(out)
