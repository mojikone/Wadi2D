"""Cells of a job's mesh with its strip, without running it (W82): builds the tables through ``prepare_grid`` on the
CPU and prints the squares by size, the strip's cells and the ghosts by size, and the build time.

    python "W82 aligned streams in coarse hills/count_cells.py" JOB.json [more jobs]
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wadi2d.config.schema import RunConfig  # noqa: E402
from wadi2d.run import prepare_grid  # noqa: E402


def count(path: Path) -> dict:
    cfg = RunConfig.model_validate(json.loads(path.read_text(encoding="utf-8")))
    t0 = time.perf_counter()
    tables, _crs = prepare_grid(cfg, Path(cfg.grid.cache_dir or (path.parent / "cache")))
    grid = tables.grid
    out = {"job": path.stem, "build_s": round(time.perf_counter() - t0, 1)}
    if getattr(grid, "quad", False):
        sizes = grid.tile_dx
        cells = grid.cells.sum(axis=(1, 2))
        out["squares"] = int(cells[1:].sum())
        out["squares_by_size"] = {f"{s:g} m": int(cells[sizes == s].sum()) for s in np.unique(sizes[1:])}
        out["tiles_by_size"] = {f"{s:g} m": int((sizes[1:] == s).sum()) for s in np.unique(sizes[1:])}
    else:
        out["squares"] = int(grid.mask.sum())
    strip = getattr(tables, "strip", None)
    if strip is not None:
        mesh = strip.mesh
        out["strip_cells"] = int(mesh.real)
        side = np.sqrt(mesh.area[mesh.real :])
        out["ghosts_by_size"] = {f"{s:g} m": int((np.round(side) == s).sum()) for s in np.unique(np.round(side))}
        out["replaced_squares"] = int(strip.strip.masked[0].size)
        out["notes"] = [n for n in strip.strip.notes if "quadtree" in n]
    out["cells"] = out["squares"] + out.get("strip_cells", 0)
    return out


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        print(json.dumps(count(Path(arg))), flush=True)
