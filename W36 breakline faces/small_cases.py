"""The numbers behind the solver tests of W36, printed: spill levels of the bank case, the flume ratios, still water.

usage: python small_cases.py [cpu|gpu]      writes small_cases_<backend>.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests.solver import test_breakline_flow as cases  # noqa: E402
from wadi2d.config.schema import Numerics  # noqa: E402
from wadi2d.solver.model import Model  # noqa: E402

HERE = Path(__file__).resolve().parent


def still(level: float, backend: str) -> dict:
    tg, z, line = cases.road_on_a_slope()
    tables = cases.tables_for(tg, z, [line])
    m = Model(tables, Numerics(dt_every=1), backend)
    cases.fill_to(m, tg, level)
    v0, d0 = m.volume(), m.field("d").copy()
    m.advance(600.0)
    return {
        "level": level,
        "max_u": float(np.abs(m.field("u")).max()),
        "max_v": float(np.abs(m.field("v")).max()),
        "volume_change": m.volume() / v0 - 1.0,
        "max_level_change_m": float(np.abs(m.field("d") - d0).max()),
    }


def main() -> None:
    backend = sys.argv[1] if len(sys.argv) > 1 else "cpu"
    out = {"backend": backend}
    out["still_over_the_road"] = still(cases.PLAIN + 2.0, backend)
    out["still_against_the_road"] = still(cases.PLAIN - 5.0, backend)
    held, spilled = cases.spill_level(True, backend)
    leaked, _ = cases.spill_level(False, backend)
    out["banks"] = {"levee_top_m": cases.LEVEE, "spill_level_with_lines_m": held, "outside_at_end_m3": spilled,
                    "spill_level_without_lines_m": leaked, "bed_m": cases.BED}  # fmt: skip
    if backend == "cpu":
        out["flume_ratio_breakline"] = cases.flume("breakline")
        out["flume_ratio_crest_line"] = cases.flume("crest_line")
    print(json.dumps(out, indent=1))
    (HERE / f"small_cases_{backend}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
