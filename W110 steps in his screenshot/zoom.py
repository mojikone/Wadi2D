import numpy as np, rasterio, geopandas as gpd, matplotlib, pyogrio
matplotlib.use("Agg"); import matplotlib.pyplot as plt
from rasterio.windows import from_bounds
from shapely.geometry import box
R = "W106 Block 2 from the dock, gaps fixed/runs/2D/"
print(pyogrio.list_layers(R + "maps/strip_mesh.gpkg"))
spots = {"1 top-left": (432150, 2716035), "2 bank notch": (432350, 2715995), "3 left thread": (432141, 2715865),
         "4 top-right": (432975, 2716030), "5 mid": (432589, 2715547), "6 mid2": (432711, 2715535), "7 bowl": (432900, 2715300)}
h = 80
fig, axes = plt.subplots(2, 4, figsize=(24, 12)); axes = axes.ravel()
for ax, (name, (x, y)) in zip(axes, spots.items()):
    b = (x - h, y - h, x + h, y + h)
    with rasterio.open(R + "pixels/pixel_depth.tif") as s:
        a = s.read(1, window=from_bounds(*b, s.transform), masked=True)
    ax.imshow(a, extent=(b[0], b[2], b[1], b[3]), cmap="Blues", vmin=0, vmax=4, interpolation="nearest")
    for lay in pyogrio.list_layers(R + "maps/strip_mesh.gpkg")[:, 0]:
        g = gpd.read_file(R + "maps/strip_mesh.gpkg", layer=lay, bbox=box(*b))
        if len(g): g.boundary.plot(ax=ax, color="orange", linewidth=0.5) if g.geom_type.iloc[0].endswith("Polygon") else g.plot(ax=ax, color="orange", linewidth=0.5)
    g = gpd.read_file(R + "cell_grid.gpkg", bbox=box(*b))
    if len(g): g.plot(ax=ax, color="red", linewidth=0.4)
    ax.set_xlim(b[0], b[2]); ax.set_ylim(b[1], b[3]); ax.set_title(name)
axes[-1].axis("off"); fig.tight_layout(); fig.savefig(r"%s/shots/zooms2.png" % "C:/Users/mojtaba/AppData/Local/Temp/claude/0411bb1eda7ca588/563cf3f8-070b-42eb-82ea-489205b14695/scratchpad", dpi=90)
