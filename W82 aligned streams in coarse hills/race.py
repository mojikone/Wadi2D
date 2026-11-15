"""Faydh 01 race with the hills coarse (W82): W56's 20 m centre job (`ce20`) as it is, and the same job with the
quadtree on, steep tiles (mean slope over 20 %) at 40 m (`q40`) or up to 80 m (`q80`), the 1 km2 streams on the
centre generator's 20 m aligned cells inside them. Dam-axis peak against the converged 5 m squares, 1,796.2 m3/s.

    python "W82 aligned streams in coarse hills/race.py" [build|run|report|all] [names ...]
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCE = ROOT / "W56 aligned mesh at 5 m on Faydh" / "runs" / "ce20.json"
WORK = HERE / "runs"
NAMES = ("ce20", "q40", "q80", "ce20c", "q40c", "q80c")  # c: the same job on the CPU twin
REFERENCE = 1796.2  # W49 race_faydh_top_fix/sq5, W56
TOLERANCE = 5.5  # %: the 20 m aligned mesh's own +3.5 % (W56) plus 2 points, fixed before the runs


def build(names: list[str]) -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    for name in names:
        job = json.loads(SOURCE.read_text(encoding="utf-8"))
        job["grid"]["cache_dir"] = str(WORK / "cache")
        if name.endswith("c"):
            job["run"]["backend"] = "cpu"
        if not name.startswith("ce20"):
            coarse = 40.0 if name.startswith("q40") else 80.0
            job["mesh"] = {"enabled": True, "coarse_dx": coarse, "steep_slope": 0.20, "min_dx": 20.0}
            job.setdefault("numerics", {})["local_time_stepping"] = True
        (WORK / f"{name}.json").write_text(json.dumps(job, indent=1), encoding="utf-8")
    print("jobs written:", ", ".join(names), flush=True)


def run(name: str) -> None:
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    t0 = time.perf_counter()
    done = subprocess.run([sys.executable, "-m", "wadi2d.engine.cli", "run", str(WORK / f"{name}.json"), "--out", str(WORK / name)],
                          capture_output=True, text=True, cwd=str(ROOT), env=env)
    wall = time.perf_counter() - t0
    (WORK / f"{name}.log").write_text(done.stdout + "\n" + done.stderr, encoding="utf-8")
    (WORK / f"{name}.wall").write_text(f"{wall:.1f}\n{done.returncode}\n", encoding="utf-8")
    print(f"{name}: exit {done.returncode} in {wall:.0f} s", flush=True)


def shape(folder: Path, line: str = "axis") -> dict:
    rows = (folder / "series" / f"line_{line}.csv").read_text(encoding="utf-8").splitlines()[1:]
    a = np.array([[float(v) for v in r.split(",")[:2]] for r in rows])
    t, q = a[:, 0], np.abs(a[:, 1])
    k = int(q.argmax())
    return {"peak": float(q[k]), "at_h": float(t[k] / 3600), "vol_Mm3": float(q.sum() * float(np.median(np.diff(t))) / 1e6)}


def report(names: list[str]) -> dict:
    out = {}
    for name in names:
        if not (WORK / name / "series" / "line_axis.csv").is_file():
            print(f"{name}: no series")
            continue
        r = shape(WORK / name)
        events = [json.loads(s) for s in (WORK / name / "progress.jsonl").read_text(encoding="utf-8").splitlines() if s.strip()]
        done = [e for e in events if e.get("ev") == "done"][-1]
        cells = [e for e in events if e.get("kind") in ("grid", "mesh") or "cells" in e]
        r["tables_s"], r["loop_s"] = done.get("tables_s"), done.get("loop_s")
        r["balance"] = (done.get("balance") or {}).get("relative_error")
        r["tile_steps"] = done.get("tile_steps")
        r["cells"] = next((e.get("cells") for e in cells if e.get("cells")), None)
        strips = [e for e in events if e.get("kind") == "strips"]
        r["strip_cells"] = strips[0].get("cells") + strips[0].get("triangles", 0) if strips else None
        r["wall_s"] = float((WORK / f"{name}.wall").read_text().split()[0]) if (WORK / f"{name}.wall").is_file() else None
        r["vs_ref_pct"] = 100 * (r["peak"] / REFERENCE - 1)
        r["pass"] = abs(r["vs_ref_pct"]) <= TOLERANCE
        out[name] = r
    print(f"{'run':5s} {'peak':>8s} {'vs 1796.2':>10s} {'pass':>5s} {'cells':>9s} {'strip':>7s} {'tables s':>9s} {'loop s':>7s} {'wall s':>7s} {'balance':>9s}")
    for name, r in out.items():
        print(f"{name:5s} {r['peak']:8.1f} {r['vs_ref_pct']:+9.2f} % {str(r['pass']):>5s} {r['cells'] or 0:9d} {r['strip_cells'] or 0:7d} "
              f"{r['tables_s'] or 0:9.1f} {r['loop_s'] or 0:7.1f} {r['wall_s'] or 0:7.0f} {r['balance'] or 0:9.1e}")
    (WORK / "race.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    names = [a for a in sys.argv[2:] if a in NAMES] or list(NAMES[:3])
    if what in ("build", "all"):
        build(names)
    if what in ("run", "all"):
        for name in names:
            run(name)
    if what in ("report", "all"):
        report(names)
