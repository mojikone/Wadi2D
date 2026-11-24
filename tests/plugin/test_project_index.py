# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""W111: the project index, every model of a project and its runs; no QGIS needed."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from wadi2d_qgis import model_doc, project_index as pi


def doc(folder: str = "", model_type: str | None = None, dem: str = "") -> dict:
    sections = {"run": {"widgets": {"folder": folder}}, "terrain": {"widgets": {"dem": {"source": dem}}}}
    return model_doc.new_doc(sections, model_type=model_type, show_all=False)


def test_a_format_8_entry_becomes_one_unnamed_model_named_after_its_folder(tmp_path):
    text = model_doc.dumps({**doc(str(tmp_path / "runs" / "Hybrid2D"), "hybrid_2d"), "version": 8})
    index, old = pi.loads(text, tmp_path)
    assert old and pi.names(index) == ["Hybrid2D"] and index["current"] == "Hybrid2D"
    model = pi.current(index)
    assert not model["named"] and model["model_type"] == "hybrid_2d" and model["runs"] == []
    assert model["doc"]["version"] == model_doc.VERSION


def test_an_unnamed_model_follows_its_folder_and_a_named_one_keeps_its_name(tmp_path):
    index = pi.new_index(doc(str(tmp_path / "a")))
    pi.keep_doc(index, doc(str(tmp_path / "b")))
    assert pi.names(index) == ["b"] and index["current"] == "b"
    second = pi.add(index, doc(str(tmp_path / "c")), "2D")
    assert second["name"] == "2D" and all(m["named"] for m in index["models"])
    index["current"] = "b"
    pi.keep_doc(index, doc(str(tmp_path / "elsewhere")))
    assert pi.names(index) == ["b", "2D"], "from the second model on, a folder no longer renames its model"
    assert pi.shown_name(pi.find(index, "b")) == "b"


def test_names_are_unique_rename_refuses_a_taken_one_and_the_last_model_stays(tmp_path):
    index = pi.new_index(doc(str(tmp_path / "runs" / "2D")))
    assert pi.add(index, doc(), "2D")["name"] == "2D 2"
    with pytest.raises(ValueError, match="already"):
        pi.rename(index, "2D 2", "2d")
    assert pi.rename(index, "2D 2", "Lumped") == "Lumped"
    pi.remove(index, "2D")
    assert pi.names(index) == ["Lumped"] and index["current"] == "Lumped"
    with pytest.raises(ValueError, match="at least one"):
        pi.remove(index, "Lumped")


def test_the_index_is_written_relative_and_read_back_after_a_move(tmp_path):
    root = tmp_path / "Block 2"
    (root / "data").mkdir(parents=True)
    (root / "data" / "dem.tif").write_text("x", encoding="utf-8")
    index = pi.new_index(doc(str(root / "runs" / "2D"), "2d", str(root / "data" / "dem.tif")))
    pi.add(index, doc(str(root / "runs" / "Lumped"), "lumped"), "Lumped")
    pi.add_run(index, "Lumped", root / "runs" / "Lumped")
    pi.add_run(index, "Lumped", root / "runs" / "Lumped")
    pi.add_run(index, "2D", tmp_path / "away" / "2D")
    text = pi.dumps(index, root, root)
    data = json.loads(text)
    lumped = data["models"][1]
    assert lumped["runs"] == ["./runs/Lumped"] and lumped["folder"] == "./runs/Lumped"
    assert data["models"][0]["doc"]["sections"]["terrain"]["widgets"]["dem"]["source"] == "./data/dem.tif"
    moved = tmp_path / "moved" / "Block 2"
    moved.parent.mkdir()
    root.rename(moved)
    back, old = pi.loads(text, moved)
    assert not old and pi.names(back) == ["2D", "Lumped"]
    assert Path(pi.find(back, "Lumped")["runs"][0]) == moved / "runs" / "Lumped"
    runs = pi.all_runs(back, moved)
    assert [(m, p) for m, _r, p in runs] == [("2D", False), ("Lumped", True)], "a run outside the project is flagged"
    assert pi.fingerprint(back) == pi.fingerprint(pi.loads(pi.dumps(back, moved, moved), moved)[0])


def test_a_newer_index_is_refused_in_words_and_a_model_document_is_not_an_index(tmp_path):
    with pytest.raises(ValueError, match="newer Wadi2D"):
        pi.loads(json.dumps({"format": pi.FORMAT, "version": pi.VERSION + 1, "models": []}), tmp_path)
    assert not pi.is_index(doc())
    with pytest.raises(ValueError, match="not a Wadi2D model file"):
        model_doc.loads(pi.dumps(pi.new_index(doc()), tmp_path, None))


def test_the_readable_copy_sits_beside_the_project_file():
    assert pi.copy_path(r"D:\p\Block 2.qgz") == Path(r"D:\p\Block 2.wadi2d.json")
    folder = pi.with_folder(doc("a"), "b")
    assert pi.folder_of(folder) == "b"
