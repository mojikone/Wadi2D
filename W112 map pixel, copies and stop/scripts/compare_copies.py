"""The proof on Block 2 at 0.5 m: the copies W112 built while the maps were drawn against the base commit's
(af8a936) remake_copies run on a copy of the same rasters, every level of every raster with array_equal; the base
remake timed as the 'before'. The base module is the file of that commit (runs/base_overviews.py, written by
``git show af8a936:wadi2d/products/overviews.py``), so the reference shares no W112 code.

usage: python compare_copies.py <pixels folder built by W112> <reference folder> <log json>"""

import importlib.util
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import Window

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("base_overviews", HERE.parent / "runs" / "base_overviews.py")
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

ours, ref, log = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
NAMES = ("pixel_depth.tif", "pixel_speed.tif", "pixel_level.tif", "pixel_hazard.tif")
rule = json.loads((ours.parent / "config.resolved.json").read_text(encoding="utf-8"))["outputs"]["pixels"]
threshold, share = max(rule["depth_floor"], 0.0), rule["overview_wet_share"]
report: dict = {"threshold": threshold, "share": share}

ref.mkdir(parents=True, exist_ok=True)
t = time.monotonic()
for name in NAMES:
    shutil.copy(ours / name, ref / name)
report["copy_s"] = round(time.monotonic() - t, 1)

t = time.monotonic()
done = base.remake_copies(
    ref, "pixel_depth.tif", ("pixel_depth.tif", "pixel_speed.tif", "pixel_dv.tif", "pixel_level.tif"), "pixel_hazard.tif",
    threshold, share,
)  # fmt: skip
report["base_remake_s"] = round(time.monotonic() - t, 1)
report["base_remake_done"] = done


def level(path: Path, i: int) -> np.ndarray:
    with rasterio.open(path, overview_level=i) as src:
        return src.read(1)


rows = []
for name in NAMES:
    with rasterio.open(ours / name) as src:
        count, shape = len(src.overviews(1)), src.shape
        full_ours = None
    for i in range(count):
        a, b = level(ours / name, i), level(ref / name, i)
        differ = int((a != b).sum()) if a.shape == b.shape else -1
        rows.append({"raster": name, "level": i, "shape": list(a.shape), "differ": differ, "equal": differ == 0})
    with rasterio.open(ours / name) as src_a, rasterio.open(ref / name) as src_b:
        same = True
        for r0 in range(0, shape[0], 4096):
            w = Window(0, r0, shape[1], min(4096, shape[0] - r0))
            same &= bool(np.array_equal(src_a.read(1, window=w), src_b.read(1, window=w)))
        rows.append({"raster": name, "level": "full", "equal": same})
report["levels"] = rows

# the last copy as a remake would make it with the factor its slot was made with (512, not the 511 rasterio reads):
# the base module's own functions on strips of 1,024 rows, a multiple of 512, so every block is whole
with rasterio.open(ours / "pixel_depth.tif") as src:
    height, width, nodata = src.height, src.width, src.nodata
    last = len(src.overviews(1)) - 1
    factor = int(2 ** (last + 1))
expected = {name: [] for name in NAMES}
readers = {name: rasterio.open(ours / name) for name in NAMES}
for r0 in range(0, height, 1024):
    w = Window(0, r0, width, min(1024, height - r0))
    depth = readers["pixel_depth.tif"].read(1, window=w)
    wet = (depth != nodata) & np.isfinite(depth)
    keep, mean = base.wet_blocks(depth, wet, factor, threshold, share)
    expected["pixel_depth.tif"].append(np.where(keep, mean, nodata).astype(np.float32))
    for name in ("pixel_speed.tif", "pixel_level.tif"):
        values = readers[name].read(1, window=w)
        own = readers[name].nodata
        m, some = base.block_mean(values, np.isfinite(values) & (values != own), factor)
        expected[name].append(np.where(keep & some, m, own).astype(np.float32))
    classes = readers["pixel_hazard.tif"].read(1, window=w)
    expected["pixel_hazard.tif"].append(np.where(keep, base.block_mode(classes, factor), 0).astype(np.uint8))
for reader in readers.values():
    reader.close()
report["last_level"] = {"factor": factor, "rasterio_reads": None}
with rasterio.open(ours / "pixel_depth.tif") as src:
    report["last_level"]["rasterio_reads"] = src.overviews(1)[-1]
for name in NAMES:
    want = np.vstack(expected[name])
    got = level(ours / name, last)
    theirs = level(ref / name, last)
    report["last_level"][name] = {
        "ours_equal_true_factor": bool(np.array_equal(got, want)),
        "base_remake_differs_from_true_factor": int((theirs != want).sum()),
        "pixels": int(want.size),
    }
log.write_text(json.dumps(report, indent=1), encoding="utf-8")
print(json.dumps({k: v for k, v in report.items() if k != "levels"}, indent=1))
print("levels not equal:", [r for r in rows if not r["equal"]])
