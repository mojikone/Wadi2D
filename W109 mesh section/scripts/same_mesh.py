"""W109: an old job's aligned mesh is the same to the last digit on this branch as on 7239a26 (the hash cannot see the
placing loop the branch changed). python same_mesh.py <base tree> <job.json> <out folder>: builds the mesh with
``wadi2d mesh`` under both trees and compares every cell's ring and the counts."""

import json
import subprocess
import sys
from pathlib import Path

import fiona
import numpy as np

PY = r"D:\Mojtaba\Renardet\Wadi2D\.venv\Scripts\python.exe"
BRANCH = Path(__file__).resolve().parents[2]
base, job, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
cells = {}
for name, tree in (("base", base), ("branch", BRANCH)):
    folder = out / name
    code = f"import sys; sys.path.insert(0, r'{tree}'); from wadi2d.engine.cli import main; sys.exit(main())"
    done = subprocess.run([PY, "-c", code, "mesh", str(job), "--out", str(folder)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]
    with fiona.open(folder / "strip_mesh.gpkg") as src:
        cells[name] = [np.asarray(f["geometry"]["coordinates"][0], np.float64) for f in src]
    summary = json.loads((folder / "mesh.json").read_text(encoding="utf-8"))
    cells[name + "_summary"] = {k: summary[k] for k in ("cells", "squares", "aligned", "replaced", "smallest_m2")}
same_count = len(cells["base"]) == len(cells["branch"])
same_rings = same_count and all(a.shape == b.shape and np.array_equal(a, b) for a, b in zip(cells["base"], cells["branch"], strict=True))
print(json.dumps({"base": cells["base_summary"], "branch": cells["branch_summary"], "cells_equal": same_count, "rings_equal": same_rings}))
