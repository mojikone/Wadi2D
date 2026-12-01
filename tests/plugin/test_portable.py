# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""W111: paths written relative to the project folder and read back absolute, in the job and the model documents."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from wadi2d_qgis import model_doc
from wadi2d_qgis.portable import (
    is_relative,
    outside_words,
    read_job,
    to_absolute,
    to_portable,
    under,
)

X0, Y0 = 400000.0, 2700000.0


def _touch(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "Project one"
    for name in ("data/dem.tif", "data/n.tif", "data/cn.tif", "runs/r1/inputs/domain.geojson", "data/banks.gpkg"):
        _touch(root / name)
    _touch(root / "data" / "q.csv", "time,flow\n0,1\n")
    return root


def test_under_ignores_case_and_slashes(tmp_path):
    assert under(str(tmp_path / "A" / "b.tif").upper(), tmp_path)
    assert under((tmp_path / "A").as_posix(), str(tmp_path) + "\\")
    assert not under(str(tmp_path) + "_other/b.tif", tmp_path)
    assert not under(str(tmp_path / "b.tif"), None)


def test_paths_under_the_project_go_relative_to_the_holder_and_the_rest_are_listed(project, tmp_path):
    outside = _touch(tmp_path / "elsewhere" / "dem.tif")
    run = project / "runs" / "r1"
    job = {
        "project": {"name": "r1"},
        "grid": {"domain": str(run / "inputs" / "domain.geojson"), "cache_dir": str(project / "runs" / "cache")},
        "terrain": {"dem": str(project / "data" / "dem.tif"), "manning_raster": str(outside)},
        "boundaries": [{"kind": "flow", "flow": {"file": (project / "data" / "q.csv").as_posix(), "record": "/A/B/FLOW//1HOUR/X/"}}],
        "outputs": {"points": [{"name": "S1", "x": X0, "y": Y0}]},
    }
    portable, left = to_portable(job, run, project)
    assert portable["grid"]["domain"] == "./inputs/domain.geojson"
    assert portable["grid"]["cache_dir"] == "../cache"
    assert portable["terrain"]["dem"] == "../../data/dem.tif"
    assert portable["boundaries"][0]["flow"]["file"] == "../../data/q.csv"
    assert portable["boundaries"][0]["flow"]["record"] == "/A/B/FLOW//1HOUR/X/"  # a DSS pathname is no path
    assert portable["terrain"]["manning_raster"] == str(outside) and left == [str(outside)]
    assert portable["outputs"] == job["outputs"] and portable["project"] == job["project"]
    back = to_absolute(portable, run)
    assert Path(back["terrain"]["dem"]) == project / "data" / "dem.tif"
    assert Path(back["grid"]["cache_dir"]) == project / "runs" / "cache"
    assert "outside the project folder" in outside_words(left) and outside_words([]) == ""


def test_nothing_moves_without_a_project_folder_or_for_a_holder_outside_it(project, tmp_path):
    job = {"terrain": {"dem": str(project / "data" / "dem.tif")}}
    assert to_portable(job, project / "runs" / "r1", None) == (job, [])
    assert to_portable(job, tmp_path / "away", project) == (job, [])


def test_a_layer_source_keeps_its_layer_and_other_sources_are_left_alone(project):
    gpkg = f"{(project / 'data' / 'banks.gpkg').as_posix()}|layername=banks"
    saved = {"layer": {"id": "x_1", "source": gpkg, "provider": "ogr"},
             "memory": {"source": "LineString?crs=EPSG:32640&field=name:string", "provider": "memory"},
             "web": {"source": "type=xyz&url=https://tile.example/{z}/{x}/{y}.png", "provider": "wms"}}  # fmt: skip
    portable, _left = to_portable(saved, project, project)
    assert portable["layer"]["source"] == "./data/banks.gpkg|layername=banks"
    assert portable["memory"] == saved["memory"] and portable["web"] == saved["web"]
    assert to_absolute(portable, project)["layer"]["source"] == gpkg


def test_read_job_takes_relative_paths_from_its_folder(project):
    job = _touch(project / "runs" / "r1" / "job.json", json.dumps({"terrain": {"dem": "../../data/dem.tif", "name": "S1"}}))
    read = read_job(job)
    assert Path(read["terrain"]["dem"]) == project / "data" / "dem.tif" and read["terrain"]["name"] == "S1"
    assert is_relative("./a") and is_relative("..\\a") and not is_relative("a/b") and not is_relative(3)


def test_a_document_is_written_relative_and_read_back_absolute_after_a_move(project, tmp_path):
    dem = {"id": "dem_1", "source": (project / "data" / "dem.tif").as_posix(), "name": "dem", "provider": "gdal"}
    doc = model_doc.new_doc({"terrain": {"widgets": {"dem": dem}}, "run": {"widgets": {"folder": str(project / "runs")}}})
    copy = model_doc.write_doc(project / "runs" / "r1" / model_doc.MODEL_FILE, doc, project)
    text = json.loads(copy.read_text(encoding="utf-8"))
    assert text["version"] == model_doc.VERSION == 10
    assert text["sections"]["terrain"]["widgets"]["dem"]["source"] == "../../data/dem.tif"
    assert text["sections"]["run"]["widgets"]["folder"] == "../"
    moved = tmp_path / "moved" / "Project one"
    moved.parent.mkdir()
    project.rename(moved)
    back = model_doc.read_doc(moved / "runs" / "r1" / model_doc.MODEL_FILE)
    assert Path(back["sections"]["terrain"]["widgets"]["dem"]["source"]) == moved / "data" / "dem.tif"
    assert Path(back["sections"]["run"]["widgets"]["folder"]) == moved / "runs"
    assert model_doc.fingerprint(back) != model_doc.fingerprint(doc)  # the same model at its new place


def test_the_project_copy_is_relative_to_the_project_folder_and_format_8_reads_as_it_was(project):
    doc = model_doc.new_doc({"terrain": {"widgets": {"dem": {"source": str(project / "data" / "dem.tif")}}}})
    text = model_doc.portable_text(doc, project, project)
    assert json.loads(text)["sections"]["terrain"]["widgets"]["dem"]["source"] == "./data/dem.tif"
    assert model_doc.loads_from(text, project)["sections"] == to_absolute(json.loads(text), project)["sections"]
    old = {**doc, "version": 8}
    assert model_doc.loads(json.dumps(old))["sections"] == doc["sections"]


def test_a_portable_dock_job_is_read_by_the_engine_with_every_path_absolute(project):
    """The engine side of the rule: every path the dock writes relative, load_job makes absolute again."""
    from wadi2d.io.job_paths import is_relative_text, path_values
    from wadi2d.run import load_job

    run = project / "runs" / "r1"
    job = {
        "grid": {"dx": 4.0, "domain": str(run / "inputs" / "domain.geojson"), "cache_dir": str(project / "runs" / "cache")},
        "terrain": {"dem": str(project / "data" / "dem.tif"), "manning_raster": str(project / "data" / "n.tif"),
                    "cn_raster": str(project / "data" / "cn.tif")},
        "strips": {"enabled": True, "banks": str(project / "data" / "banks.gpkg")},
        "breaklines": {"bank_depth_map": str(project / "data" / "dem.tif")},
        "boundaries": [{"kind": "flow", "coordinates": [[X0, Y0], [X0, Y0 - 40.0]], "flow": {"file": str(project / "data" / "q.csv")}}],
    }  # fmt: skip
    portable, left = to_portable(job, run, project)
    assert not left
    path = run / "job.json"
    path.write_text(json.dumps(portable), encoding="utf-8")
    cfg = load_job(path)
    values = path_values(cfg)
    assert len(values) == 8 and not any(is_relative_text(v) for v in values), values
    assert all(Path(v).is_absolute() for v in values)
    assert Path(cfg.boundaries[0].flow.file) == (project / "data" / "q.csv").resolve()
    assert Path(cfg.strips.banks) == (project / "data" / "banks.gpkg").resolve()
