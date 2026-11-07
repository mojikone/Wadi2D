"""CPU twin against the GPU on water spilling over breakline banks, a fixed step of 0.2 s for 120 s: the differences.

usage: python twin.py          writes twin.json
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


def main() -> None:
    tg, z, lines = cases.banks(True)
    tables = cases.tables_for(tg, z, lines)
    out = {}
    for name in ("cpu", "gpu"):
        m = Model(tables, Numerics(dt_every=1, dt_max=0.2), name)
        inside = np.zeros(tg.shape, bool)
        inside[cases.CHANNEL, 1:41] = True
        cases.fill_to(m, tg, cases.LEVEE + 0.3, inside)
        m.advance(120.0)
        out[name] = (m.field("h").astype(np.float64), m.field("qy").astype(np.float64), m.stepper.nsteps)
    (h0, q0, n0), (h1, q1, n1) = out["cpu"], out["gpu"]
    result = {
        "steps": [n0, n1],
        "max_depth_difference_m": float(np.abs(h0 - h1).max()),
        "max_qy_difference_m3s": float(np.abs(q0 - q1).max()),
        "max_qy_m3s": float(np.abs(q0).max()),
        "outside_depth_max_m": float(h0[cases.OUTSIDE].max()),
    }
    print(json.dumps(result, indent=1))
    (Path(__file__).with_name("twin.json")).write_text(json.dumps(result, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
