"""W109 phase 4: pieces of the window's wet pixels (0.1 m) counted only inside the aligned cells of one variant, for each
variant: the courses that got aligned cells, apart from the rills that did not.
python footprint_pieces.py <work> <footprint variant> variant..."""

import json
import sys
from pathlib import Path

import fiona
import numpy as np
import rasterio
import shapely.geometry as g
from rasterio import features
from rasterio.windows import from_bounds
from scipy import ndimage

BOX = (430400.0, 2735600.0, 431200.0, 2736400.0)
work, foot, names = Path(sys.argv[1]), sys.argv[2], sys.argv[3:]
with fiona.open(work / foot / "mesh" / "strip_mesh.gpkg") as src:
    shapes = [g.shape(f["geometry"]) for f in src]
box = g.box(*BOX)
shapes = [s for s in shapes if s.intersects(box)]
out = {"footprint": foot}
for name in names:
    with rasterio.open(work / name / "run" / "pixels" / "pixel_depth.tif") as src:
        window = from_bounds(*BOX, transform=src.transform)
        depth = src.read(1, window=window, masked=True).filled(0.0)
        transform = src.window_transform(window)
    inside = features.geometry_mask(shapes, depth.shape, transform, invert=True)
    wet = (depth >= 0.1) & inside
    _l, n8 = ndimage.label(wet, structure=np.ones((3, 3), bool))
    out[name] = {"footprint_px": int(inside.sum()), "wet_px": int(wet.sum()), "pieces_8": int(n8), "depth_sum": round(float(depth[wet].sum()), 1)}
print(json.dumps(out))
