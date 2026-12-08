"""W117: Block 2 Hybrid Lumped at 10, 50, 100 and 500 years, each the W106 200-year job with its storm depth changed.

The depths are the 24 h point depths of the owner's HEC-HMS met files (FM_<rp>yr.met, Block 2), all on the same
"FM 10-1000yr" pattern and "ARF FM" table as the 200-year. The 200-year job's paths point at the worker folder W106
was built in; they are moved to the same files in the main W106 folder. python make_jobs.py
"""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCE = ROOT / "W106 Block 2 from the dock, gaps fixed" / "runs" / "HybridLumped" / "job.json"
WORKER = str(ROOT / ".claude" / "worktrees" / "agent-a357ccab85f712ea9") + "\\"
MET = Path(r"D:\Mojtaba\Renardet\2224 WS11\Batinah\Block 2\Hydrology\HEC_HMS_Block_02")
PERIODS = (10, 50, 100, 500)


def met_depth(rp: int) -> float:
    for line in (MET / f"FM_{rp}yr.met").read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("Storm Depth:"):
            return float(line.split(":", 1)[1])
    raise ValueError(f"no storm depth in FM_{rp}yr.met")


def moved(value):
    if isinstance(value, dict):
        return {k: moved(v) for k, v in value.items()}
    if isinstance(value, list):
        return [moved(v) for v in value]
    if isinstance(value, str) and value.startswith(WORKER):
        return str(ROOT) + "\\" + value[len(WORKER):]
    return value


def main() -> None:
    job = moved(json.loads(SOURCE.read_text(encoding="utf-8")))
    assert job["storm"]["kind"] == "depth" and job["storm"]["depth_mm"] == met_depth(200), "not the 200-year job"
    (HERE / "jobs").mkdir(exist_ok=True)
    for rp in PERIODS:
        one = json.loads(json.dumps(job))
        one["storm"]["depth_mm"] = met_depth(rp)
        path = HERE / "jobs" / f"HybridLumped_{rp}yr.json"
        path.write_text(json.dumps(one, indent=1), encoding="utf-8")
        missing = [p for p in _paths(one) if not Path(p).exists()]
        print(f"{path.name}: {one['storm']['depth_mm']} mm; paths missing: {missing}")


def _paths(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _paths(v)
    elif isinstance(value, list):
        for v in value:
            yield from _paths(v)
    elif isinstance(value, str) and len(value) > 3 and value[1:3] == ":\\":
        yield value


if __name__ == "__main__":
    main()
