"""W26's bank-line cases with the banks as breaklines, against the same runs with no lines (the rule of W36).

usage: python bank_runs.py bidah|faydh NAME dx MODE

MODE is one of
  none            no lines: the reference of the rule
  breakline       W26's suggested bank lines as breaklines reading the DEM ground: what the dock sends from the layer
  breakline_z     the same lines with the layer's vertex elevations as the override (diagnostic)
  breakline_cap   breaklines with the natural-crest cap kept on their faces (diagnostic: the weir law only where a face
                  stands above the mean bed of both cells); its tables go to their own cache, since the job alone cannot
                  tell them apart
  breakline_ridge breaklines that lift a face only where the line's ground is a ridge: above the ground half a cell
                  out on both sides (diagnostic, found after the rule: a bank on a slope is no ridge, and its ground
                  carried half a cell into a gorge walls it in); its own cache

The runs are W26's: the rain-on-grid head-to-head jobs frozen in W1 (Bidah) and W11 (Faydh 01), cut to 16 h, which holds
the peak, maps off, the bank lines of W26's suggestion (`W26 suggested breaklines/suggested/<case>/`), nothing tuned.
Results append to results.jsonl.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
import shapely

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # this checkout, not the installed one
from wadi2d.breaklines.settings import BANK, FILE  # noqa: E402
from wadi2d.config.schema import RunConfig  # noqa: E402
from wadi2d.run import load_job, run_job  # noqa: E402

HERE = Path(__file__).resolve().parent
W26 = ROOT / "W26 suggested breaklines" / "suggested"
W1 = ROOT / "W1 research and design note" / "validation" / "ras_rain_on_grid"
W11 = ROOT / "W11 validation round two" / "t2_faydh"
CASES = {
    "bidah": {"job": W1 / "jobs" / "10m_n050_em.json", "domain20": W1 / "domain_wadi_20m.geojson"},
    "faydh": {"job": W11 / "jobs" / "10m_n050_em.json", "domain20": W11 / "domain_wadi_20m.geojson"},
}
DURATION_S = 16 * 3600.0
MODES = ("none", "breakline", "breakline_z", "breakline_cap", "breakline_ridge")
CACHES = {"breakline_cap": "cache_cap", "breakline_ridge": "cache_ridge"}


def ridge_only(original):
    """``ridge_profiles`` keeping a pixel only where the line stands above the ground half a cell out on both sides."""
    from wadi2d.terrain.ridge import face_stations

    def profiles(obj, st, k, dx, ground):
        found = original(obj, st, k, dx, ground)
        line = shapely.LineString(obj.coordinates)
        along = face_stations(st, k, dx, line.length).ravel()
        here = shapely.get_coordinates(shapely.line_interpolate_point(line, along))
        ahead = shapely.get_coordinates(
            shapely.line_interpolate_point(line, np.minimum(along + 0.5, line.length))
        )
        behind = shapely.get_coordinates(shapely.line_interpolate_point(line, np.maximum(along - 0.5, 0.0)))
        tangent = ahead - behind
        tangent /= np.maximum(np.hypot(*tangent.T), 1e-9)[:, None]
        normal = np.column_stack((-tangent[:, 1], tangent[:, 0])) * (0.5 * dx)
        left = ground(*(here + normal).T)
        right = ground(*(here - normal).T)
        ridge = found.ravel() > np.maximum(left, right)
        return np.where(ridge, found.ravel(), np.nan).reshape(found.shape)

    return profiles


def base(case: str, dx: float, cache: str) -> dict:
    cfg = load_job(CASES[case]["job"])
    data = cfg.model_dump(mode="json")
    data["grid"]["dx"] = dx
    data["grid"]["cache_dir"] = str(HERE / cache)
    if dx == 20.0:
        data["grid"]["domain"] = str(CASES[case]["domain20"])
    data["outputs"]["map_every_s"] = 0.0
    data["outputs"]["live_every_s"] = 0.0
    data["run"]["duration_s"] = DURATION_S
    data["run"]["backend"] = "gpu"
    return data


def bank_lines(case: str, with_z: bool) -> list[dict]:
    """The bank lines of W26's suggestion as breaklines; with ``with_z`` the vertex elevations override the ground."""
    db = sqlite3.connect(W26 / case / FILE)
    out = []
    for blob, kind in db.execute("SELECT geom, kind FROM breaklines"):
        if kind != BANK:
            continue
        for part in shapely.from_wkb(blob[40:]).geoms:
            coords = np.asarray(part.coords)
            entry = {"kind": "breakline", "coordinates": coords[:, :2].tolist()}
            if with_z:
                entry["z"] = coords[:, 2].tolist()
            out.append(entry)
    db.close()
    return out


def main() -> None:
    case, name, dx, mode = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4]
    if mode not in MODES:
        raise SystemExit(f"mode must be one of {MODES}")
    data = base(case, dx, CACHES.get(mode, "cache"))
    lines = [] if mode == "none" else bank_lines(case, mode == "breakline_z")
    data["terrain"]["objects"] = lines
    if mode == "breakline_cap":
        import wadi2d.tables.builder as builder

        builder.free_of_weir = lambda rows: None  # the diagnostic: natural crests stay on breakline faces
    if mode == "breakline_ridge":
        import wadi2d.terrain.objects as objects

        objects.ridge_profiles = ridge_only(objects.ridge_profiles)
    summary = run_job(RunConfig.model_validate(data), HERE / "runs" / name)
    row = {
        "case": case,
        "name": name,
        "dx": dx,
        "mode": mode,
        "lines": len(lines),
        "status": summary.status,
        "dt_min": summary.dt_min,
        "message": summary.message[:200],
        "cells": summary.cells,
        "steps": summary.steps,
        "mass": summary.balance.relative,
        "wet_km2": summary.wet_area_km2,
        "peaks": {k: [round(v[0], 2), round(v[1])] for k, v in summary.peaks.items()},
    }
    with (HERE / "results.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
