"""W109 phase 4: do aligned cells on hill streams below 1 km2 draw W108's patchy threads joined, and what do they cost?

The W108 hill window (430400-431200 E, 2735600-2736400 N) on W106's 2D job (20 m, the aligned centre mesh, 200-yr
storm), completed upstream so its own catchments are whole, run on the engine through its command line:

  squares    no aligned cells
  t1.0       Suggest's streams over 1 km2, the aligned mesh as W106 ran it (the baseline)
  t0.3, t0.1 Suggest's streams over 0.3 and 0.1 km2
  own0.1     the 0.1 km2 streams given as lines of their own (strips.lines, W109): a pair of cells each side where the
             floor rule finds no bank, rather than the squares

Usage: python hill_threads.py <work folder> [variant ...]. Reads W106 read-only; writes only under <work folder>.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import from_bounds
from scipy import ndimage

REPO = Path(__file__).resolve().parents[2]
PY = r"D:\Mojtaba\Renardet\Wadi2D\.venv\Scripts\python.exe"
W106 = Path(r"D:\Mojtaba\Renardet\Wadi2D\W106 Block 2 from the dock, gaps fixed\runs\2D")
BOX = (430400.0, 2735600.0, 431200.0, 2736400.0)
THRESHOLD_M = 0.1
MARGIN_M = float(__import__("os").environ.get("W109_MARGIN_M", "600"))
"""The outline completed upstream is the window grown by this much: the edges where water leaves, and the squares the
strip keeps clear round their boundary cells, stay away from the threads counted (the first try, the window alone,
lost most stations to the edge: logs/hill_try1_window_only.*)."""
OLD = r"\.claude\worktrees\agent-a357ccab85f712ea9"
VARIANTS = ("squares", "t1.0", "t0.3", "t0.1", "own0.1")


def engine(*args: str, log: Path) -> tuple[int, list[dict]]:
    started = time.time()
    done = subprocess.run([PY, "-m", "wadi2d.engine.cli", *args], cwd=REPO, capture_output=True, text=True)
    log.write_text(done.stdout + "\n--- stderr ---\n" + done.stderr, encoding="utf-8")
    events = []
    for line in done.stdout.splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            pass
    print(" ".join(args[:1]), log.stem, done.returncode, f"{time.time() - started:.0f} s", flush=True)
    return done.returncode, events


def base_job() -> dict:
    text = (W106 / "config.resolved.json").read_text(encoding="utf-8")
    text = text.replace(OLD.replace("\\", "\\\\"), "").replace(OLD, "")
    job = json.loads(text)
    job["outputs"]["lines"] = []
    job["outputs"]["points"] = []
    job["run"]["duration_s"] = 86400.0  # the storm's day; the threads peak with it
    job["run"]["checkpoint_every_s"] = 0.0
    job["grid"].pop("cache_dir", None)
    # the dams' crests and spillways lie outside the window's catchments (the run refused: "spillway lies outside the
    # grid"); none stands in it
    job["terrain"]["objects"] = []
    return job


def write(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return path


def domain(work: Path, job: dict) -> dict:
    """The window completed with every catchment draining into it."""
    folder = work / "domain"
    if (folder / "done.json").exists():
        return json.loads((folder / "done.json").read_text(encoding="utf-8"))
    x0, y0, x1, y1 = BOX[0] - MARGIN_M, BOX[1] - MARGIN_M, BOX[2] + MARGIN_M, BOX[3] + MARGIN_M
    box = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {},
           "geometry": {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}}]}  # fmt: skip
    outline = write(folder / "window.geojson", box)
    plain = {**job, "boundaries": [], "strips": {"enabled": False}}
    plain["grid"] = {**job["grid"], "domain": str(outline)}
    code, events = engine("domain", str(write(folder / "job.json", plain)), "--out", str(folder), "--outline", str(outline),
                          log=folder / "engine.log")  # fmt: skip
    event = next(e for e in events if e.get("ev") == "domain")
    write(folder / "done.json", event)
    return event


def outline_ring(path: str) -> list:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    geometry = data["features"][0]["geometry"]
    rings = geometry["coordinates"] if geometry["type"] == "Polygon" else max(geometry["coordinates"], key=lambda p: len(p[0]))
    return rings[0]


def suggest(work: Path, job: dict, km2: float) -> Path:
    folder = work / f"suggest_{km2:g}"
    gpkg = folder / "suggested_breaklines.gpkg"
    if not gpkg.exists():
        cut = {**job, "mesh": {**job.get("mesh", {}), "stream_area_mid_km2": km2, "stream_area_fine_km2": max(km2, 10.0)}}
        engine("breaklines", str(write(folder / "job.json", cut)), "--out", str(folder), log=folder / "engine.log")
    return gpkg


def own_lines(gpkg: Path) -> list[dict]:
    import fiona

    out = []
    with fiona.open(gpkg, layer="thalwegs") as src:
        for n, f in enumerate(src, start=1):
            geometry = f["geometry"]
            parts = geometry["coordinates"] if geometry["type"] == "MultiLineString" else [geometry["coordinates"]]
            for k, part in enumerate(parts):
                if len(part) < 2:
                    continue
                out.append({"name": f"s{n}.{k}_{f['properties']['area_km2']:.2f}km2", "coordinates": [list(p[:2]) for p in part],
                            "kind": "stream", "priority": float(f["properties"]["area_km2"])})  # fmt: skip
    return out


def pieces(raster: Path) -> dict:
    with rasterio.open(raster) as src:
        window = from_bounds(*BOX, transform=src.transform)
        depth = src.read(1, window=window, masked=True).filled(0.0)
        pixel = src.res[0]
    wet = depth >= THRESHOLD_M
    four, n4 = ndimage.label(wet)
    eight, n8 = ndimage.label(wet, structure=np.ones((3, 3), bool))
    return {"pixel_m": pixel, "wet_pixels": int(wet.sum()), "pieces_4": int(n4), "pieces_8": int(n8),
            "depth_sum": round(float(depth[wet].sum()), 1)}  # fmt: skip


def run(work: Path, name: str, job: dict, ring: list, domain_path: str) -> dict:
    folder = work / name
    variant = json.loads(json.dumps(job))
    variant["grid"]["domain"] = domain_path
    variant["grid"]["cache_dir"] = str(work / "cache")
    variant["boundaries"] = [{"name": "edge", "kind": "free", "coordinates": ring}]
    if name == "squares":
        variant["strips"] = {"enabled": False}
    else:
        base, _, rest = name.partition("a")  # own0.1a5r3: his lines with cells of 5 m across, 10 m along, 3 rows
        across, _, rows = rest.partition("r")
        km2 = float(base.lstrip("ownt"))
        gpkg = suggest(work, variant, km2)
        variant["strips"]["banks"] = str(gpkg)
        if name.startswith("own"):
            variant["strips"].pop("banks")
            variant["strips"]["lines"] = own_lines(gpkg)
            if across:
                for line in variant["strips"]["lines"]:
                    line.update(cell_across_m=float(across), cell_along_m=10.0, rows=int(rows or 1))
    job_file = write(work / "jobs" / f"{name}.json", variant)
    mesh_code, mesh_events = engine("mesh", str(job_file), "--out", str(folder / "mesh"), log=work / "jobs" / f"{name}_mesh.log")
    summary = json.loads((folder / "mesh" / "mesh.json").read_text(encoding="utf-8")) if mesh_code == 0 else {}
    started = time.time()
    code, _events = engine("run", str(job_file), "--out", str(folder / "run"), "--backend", "gpu", log=work / "jobs" / f"{name}_run.log")
    wall = time.time() - started
    row = {"variant": name, "mesh_code": mesh_code, "run_code": code, "wall_s": round(wall, 1)}
    if summary.get("strip_cells") or (folder / "mesh" / "strip_mesh.gpkg").exists():
        import fiona
        import shapely.geometry

        window = shapely.geometry.box(*BOX)
        with fiona.open(folder / "mesh" / "strip_mesh.gpkg") as src:
            row["aligned_in_window"] = sum(1 for f in src if window.contains(shapely.geometry.shape(f["geometry"]).centroid))
    if summary:
        lines = summary.get("lines") or []
        notes = summary.get("notes") or []
        row.update(cells=summary["cells"], aligned=summary.get("aligned", 0), smallest_m=summary["smallest_m"],
                   lines=len(lines), lines_with_cells=sum(1 for r in lines if r.get("cells")),
                   kept_squares=sum("keeps the squares" in n for n in notes))  # fmt: skip
    progress = folder / "run" / "progress.jsonl"
    if progress.exists():
        steps = [json.loads(line) for line in progress.read_text(encoding="utf-8").splitlines() if '"step"' in line or '"done"' in line]
        done = [e for e in steps if e.get("ev") == "done"]
        if done:
            row["steps"] = done[-1].get("steps")
            row["loop_s"] = done[-1].get("loop_s")
            row["dt_min_s"] = done[-1].get("dt_min")
            row["mean_dt_s"] = round(variant["run"]["duration_s"] / max(done[-1].get("steps") or 1, 1), 3)
    depth = folder / "run" / "pixels" / "pixel_depth.tif"
    if depth.exists():
        row.update(pieces(depth))
    print(row, flush=True)
    return row


def main() -> None:
    work = Path(sys.argv[1]).resolve()
    names = sys.argv[2:] or list(VARIANTS)
    job = base_job()
    event = domain(work, job)
    ring = outline_ring(event["domain"])
    rows = [run(work, name, job, ring, event["domain"]) for name in names]
    asrun = pieces(W106 / "pixels" / "pixel_depth.tif")
    write(work / f"results_{'_'.join(names)}.json", {"as_run_W106": asrun, "domain": event, "rows": rows})
    print("W106 as run, the same count:", asrun)


if __name__ == "__main__":
    main()
