"""Block 2 at 20 m aligned, with the hills at 40 m and at 80 m (W82): cell counts and time per simulated hour.

W79's full-2D aligned job (`run1_full_2d_aligned`, 20 m, centre generator, the five dams on the grid) run for the first
13 h, through the 24 h storm's peak at 12 h, with no maps; `b20` as it is (its lattice tables from W79's cache), `b40`
and `b80` with the quadtree on, steep tiles (mean slope over 20 %) coarse, local time stepping on.

    python "W82 aligned streams in coarse hills/block2.py" [build|run|report|all] [names ...]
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
SOURCE = Path(r"D:\Mojtaba\Renardet\Wadi2D\W79 Block 2 four ways\jobs\run1_full_2d_aligned.json")
WORK = HERE / "runs_block2"
NAMES = ("b20", "b40", "b80")
HOURS = 13.0


def build(names: list[str]) -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    for name in names:
        job = json.loads(SOURCE.read_text(encoding="utf-8"))
        job["project"]["name"] = f"w82_{name}"
        job["run"]["duration_s"] = HOURS * 3600.0
        out = job["outputs"]
        out["map_every_s"] = 0.0
        out["pixels"]["enabled"] = False
        if name != "b20":
            job["grid"]["cache_dir"] = str(WORK / "cache")
            job["mesh"].update({"enabled": True, "coarse_dx": 40.0 if name == "b40" else 80.0, "steep_slope": 0.20, "min_dx": 20.0})
            job["numerics"]["local_time_stepping"] = True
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


def peaks(folder: Path) -> dict:
    out = {}
    for f in sorted((folder / "series").glob("line_*.csv")):
        rows = f.read_text(encoding="utf-8").splitlines()[1:]
        if rows:
            q = np.abs(np.array([float(r.split(",")[1]) for r in rows]))
            out[f.stem[5:]] = round(float(q.max()), 1)
    return out


def report(names: list[str]) -> dict:
    out = {}
    for name in names:
        prog = WORK / name / "progress.jsonl"
        if not prog.is_file():
            continue
        events = [json.loads(s) for s in prog.read_text(encoding="utf-8").splitlines() if s.strip()]
        done = [e for e in events if e.get("ev") == "done"]
        if not done:
            print(f"{name}: not finished")
            continue
        d = done[-1]
        strips = [e for e in events if e.get("kind") == "strips"]
        out[name] = {
            "tables_s": d.get("tables_s"), "loop_s": d.get("loop_s"), "steps": d.get("steps"),
            "s_per_hour": round(d["loop_s"] / HOURS, 1) if d.get("loop_s") else None,
            "balance": (d.get("balance") or {}).get("relative_error"),
            "strip_cells": (strips[0].get("cells", 0) + strips[0].get("triangles", 0)) if strips else None,
            "peaks": peaks(WORK / name),
        }  # fmt: skip
        print(name, json.dumps(out[name]))
    (WORK / "block2.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    names = [a for a in sys.argv[2:] if a in NAMES] or list(NAMES)
    if what in ("build", "all"):
        build(names)
    if what in ("run", "all"):
        for name in names:
            run(name)
    if what in ("report", "all"):
        report(names)
