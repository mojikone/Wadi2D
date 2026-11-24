# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""W111 phase 3: Package project's rules, what goes in the zip and what is copied in; no QGIS needed."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from wadi2d_qgis import package


def _touch(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "Block 2"
    for name in (
        "Block 2.qgz", "Block 2.wadi2d.json", "data/dem.tif", "data/domain.geojson",
        "runs/2D/progress.jsonl", "runs/2D/results.h5", "runs/2D/checkpoint.h5", "runs/2D/pixels/pixel_depth.tif",
        "runs/2D/model.wadi2d.json", "runs/2D/cache/tiles.npy", "runs/Lumped/progress.jsonl",
        "runs/Lumped/series/S1.csv", "runs/wadi2d_cache/dem_1/r0.npy", "inputs/cache/mine.geojson",
    ):  # fmt: skip
        _touch(root / name)
    return root


def _names(zip_path: Path) -> set[str]:
    with zipfile.ZipFile(zip_path) as z:
        return set(z.namelist())


def test_the_zip_holds_the_project_and_the_chosen_runs_without_caches_checkpoints_or_results(tmp_path):
    root = _project(tmp_path)
    out = tmp_path / "Block 2.zip"
    report = package.build(root, [root / "runs" / "Lumped"], False, out)
    names = _names(out)
    assert {"Block 2/Block 2.qgz", "Block 2/Block 2.wadi2d.json", "Block 2/data/dem.tif",
            "Block 2/runs/2D/pixels/pixel_depth.tif", "Block 2/runs/2D/model.wadi2d.json"} <= names  # fmt: skip
    assert "Block 2/inputs/cache/mine.geojson" in names, "a folder of his named cache is not the engine's"
    assert not any("Lumped" in n or "wadi2d_cache" in n or n.endswith(("results.h5", "checkpoint.h5", "tiles.npy")) for n in names), names
    assert report["files"] == len(names) and not report["stopped"] and not out.with_name("Block 2.zip.part").exists()


def test_results_h5_goes_in_on_the_tick_and_a_zip_inside_the_folder_leaves_itself_out(tmp_path):
    root = _project(tmp_path)
    out = root / "Block 2.zip"
    package.build(root, [], True, out)
    names = _names(out)
    assert "Block 2/runs/2D/results.h5" in names and "Block 2/runs/Lumped/series/S1.csv" in names
    assert not any(n.endswith(".zip") or n.endswith(".part") for n in names)


def test_a_stop_leaves_no_zip(tmp_path):
    root = _project(tmp_path)
    out = tmp_path / "p.zip"
    report = package.build(root, [], False, out, lambda done, total: done < 3)
    assert report["stopped"] and not out.exists() and not out.with_name("p.zip.part").exists()


def test_paths_outside_are_listed_once_from_the_models_and_the_runs_jobs(tmp_path):
    root = _project(tmp_path)
    away = _touch(tmp_path / "elsewhere" / "cn.tif")
    _touch(tmp_path / "elsewhere" / "cn.tif.aux.xml")
    doc = {"sections": {"terrain": {"widgets": {"dem": {"source": str(root / "data" / "dem.tif")},
                                                "cn": {"source": str(away)}}}}}  # fmt: skip
    _touch(root / "runs" / "2D" / "job.json", json.dumps({"terrain": {"dem": "../../data/dem.tif", "cn_raster": str(away)}}))
    assert package.outside_paths([doc, doc], [root / "runs" / "2D"], root) == [str(away)]
    moved = package.copy_in([str(away)], root)
    copy = Path(moved[str(away)])
    assert copy == root / "external" / "cn.tif" and copy.is_file() and (root / "external" / "cn.tif.aux.xml").is_file()
    again = package.copy_in([str(away)], root)
    assert Path(again[str(away)]).name == "cn_2.tif", "a name taken by an earlier copy gets a number"


def test_every_run_folder_under_the_project_is_found_so_none_is_zipped_unseen(tmp_path):
    root = _project(tmp_path)
    _touch(root / "old runs" / "first" / "progress.jsonl")
    _touch(root / "runs" / "wadi2d_cache" / "x" / "progress.jsonl")  # a cache holds no run
    found = package.find_runs(root)
    assert found == sorted([root / "old runs" / "first", root / "runs" / "2D", root / "runs" / "Lumped"])
    files = package.plan(root, [root / "old runs" / "first"], False, tmp_path / "p.zip")
    assert not any("old runs" in str(f) for f in files)
    assert package.size_of(files) == sum(f.stat().st_size for f in files)
