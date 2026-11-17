"""W107 on Block 2: his own rough outline of 2026-11-17 completed upstream and trimmed, through ``wadi2d domain`` as
the dock runs it.

    python s01_his_outline.py [complete|trim|both]

Inputs, copied unchanged into ``his_test/`` from the folder the dock wrote on his test (the old worker folder of W106,
``runs/Hybrid2D_domain``): ``outline.geojson`` (his memory layer "test rough outline", 1,532.8 km2), ``keep.geojson``
(the six lines of the scenario's Boundaries layer), ``job.json`` (the dock's domain job: the Hybrid 2D scenario's
terrain, its walls and burns, its basin settings, its six boundary lines as free lines, the DEM's chunk store in that
folder's ``runs/wadi2d_cache``), and his ``domain_report.json`` (0.15 km2). Writes ``runs/<mode>/`` (out of git) and
``his_outline.json`` here: the reports' areas and the streams leaving the domain.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
REPO = HERE.parent
TEST = HERE / "his_test"
RUNS = HERE / "runs"
sys.path.insert(0, str(REPO))
from wadi2d.engine.cli import main  # noqa: E402

KEYS = (
    "mode", "outline_km2", "ground_km2", "no_ground_km2", "domain_km2", "kept_km2", "added_km2", "removed_km2",
    "not_added_km2", "elsewhere_km2", "catchments_added", "slivers_added_km2", "catchments_removed",
    "slivers_removed_km2", "catchments_elsewhere", "slivers_elsewhere_km2", "catchments_not_added",
    "pieces_apart_km2", "holes_filled_km2", "kept_lines", "pixel_m", "stream_threshold_km2", "window", "seconds",
    "notes",
)  # fmt: skip


def run(mode: str) -> dict:
    out = RUNS / mode
    args = ["domain", str(TEST / "job.json"), "--out", str(out), "--outline", str(TEST / "outline.geojson"),
            "--keep", str(TEST / "keep.geojson")] + (["--trim"] if mode == "trim" else [])  # fmt: skip
    started = time.perf_counter()
    code = main(args)
    if code != 0:
        return {"mode": mode, "exit": code}
    report = json.loads((out / "domain_report.json").read_text(encoding="utf-8"))
    found = {k: report[k] for k in KEYS if k in report}
    found["leaving"] = [{k: row[k] for k in ("x", "y", "area_km2", "no_ground")} for row in report.get("leaving", [])]
    found["wall_s"] = round(time.perf_counter() - started, 1)
    return found


def main_() -> None:
    which = sys.argv[1] if len(sys.argv) > 1 else "both"
    modes = ["complete", "trim"] if which == "both" else [which]
    path = HERE / "his_outline.json"
    held = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    before = json.loads((TEST / "domain_report.json").read_text(encoding="utf-8"))
    held["his_test_0.5.0"] = {k: before[k] for k in ("outline_km2", "domain_km2", "added_km2", "removed_km2", "seconds")}
    for mode in modes:
        held[mode] = run(mode)
        print(mode, {k: held[mode].get(k) for k in ("domain_km2", "kept_km2", "added_km2", "removed_km2", "elsewhere_km2")})
    path.write_text(json.dumps(held, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main_()
