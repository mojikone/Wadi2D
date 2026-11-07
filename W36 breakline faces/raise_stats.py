"""How far the bank breaklines raise the faces they take, and where those faces sit against the wadi bed.

usage: python raise_stats.py          writes raise_stats.json

For each W26 case and cell size: the breakline faces, how much each one's invert rises over the face without the line
(the line's ground above the cell edge), and how high the raised invert stands above the deeper of its two cells' lowest
points (zmin): the depth the deeper cell must hold before the face passes. A face standing metres above the bed of a gorge cell is a face the flood must cross over. Tables come from
the same cache as the runs (`cache/`), so nothing is rebuilt that the runs built.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[0]))
sys.path.insert(0, str(HERE))
import bank_runs  # noqa: E402, I001
from wadi2d.config.schema import RunConfig  # noqa: E402
from wadi2d.run import prepare_grid  # noqa: E402
from wadi2d.terrain import Ground, RasterBed, apply_objects  # noqa: E402


def stats(values: np.ndarray) -> dict:
    if values.size == 0:
        return {}
    q = np.percentile(values, [50, 90, 99])
    return {"median": round(float(q[0]), 3), "p90": round(float(q[1]), 3), "p99": round(float(q[2]), 3),
            "max": round(float(values.max()), 3)}  # fmt: skip


def one(case: str, dx: float) -> dict:
    data = bank_runs.base(case, dx, "cache")
    data["terrain"]["objects"] = []
    plain = RunConfig.model_validate(data)
    data["terrain"]["objects"] = bank_runs.bank_lines(case, False)
    lined = RunConfig.model_validate(data)
    t0 = prepare_grid(plain, HERE / "cache")[0]
    t1 = prepare_grid(lined, HERE / "cache")[0]
    grid = t1.grid
    with RasterBed(lined.terrain.dem, lined.terrain.pixel_stride) as bed:
        bed.bind(grid.x0, grid.y0)
        crest = apply_objects(
            grid, lined.terrain.objects, bed.pixel, lined.terrain, Ground(bed, grid.x0, grid.y0)
        ).crest
    out = {"case": case, "dx": dx}
    for name, rows in (("x", crest.xridge), ("y", crest.yridge)):
        on = rows >= 0
        fl0 = grid.from_tiles(getattr(t0, f"fl{name}"))[on]
        fl1 = grid.from_tiles(getattr(t1, f"fl{name}"))[on]
        fr1 = grid.from_tiles(getattr(t1, f"fr{name}"))[on]
        opened = fl1 < 1e5
        rise = (fl1 - fl0)[opened]
        over_bed = np.maximum(fl1, fr1)[opened]  # invert over the deeper cell's lowest point
        out[f"{name}_faces"] = int(on.sum())
        out[f"{name}_rise_m"] = stats(rise)
        out[f"{name}_raised_share"] = round(float((rise > 0.01).mean()), 3)
        out[f"{name}_raised_over_0p5m_share"] = round(float((rise > 0.5).mean()), 3)
        out[f"{name}_invert_over_deeper_cell_bottom_m"] = stats(over_bed)
    return out


def main() -> None:
    rows = [one(case, dx) for case in ("bidah", "faydh") for dx in (10.0, 20.0)]
    for r in rows:
        print(json.dumps(r))
    (HERE / "raise_stats.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
