# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Streams, banks and crests each on its own (his word of 2026-12-01), and where they are written; without Qt."""

from __future__ import annotations

from pathlib import Path

from wadi2d_qgis.run_folders import cache_folder, inputs_folder
from wadi2d_qgis.suggest_lines import ALL, BANKS, CRESTS, STREAMS, breaklines_args, layer_title, output_folder, summary_text

EVENT = {
    "path": "x.gpkg", "pixel_m": 5.0, "banks": 12, "crests": 7, "thalwegs": 4, "crest_kinds": {"road": 2, "dam": 5},
    "thalweg_km": 9.5, "bank_km": 3.0, "crest_km": 1.2, "bank_rule": "ground 2 m over the bed of the wadi",
}  # fmt: skip


def test_each_press_asks_the_engine_for_its_own_part() -> None:
    assert breaklines_args("j.json", "out") == ["breaklines", "j.json", "--out", "out"], "All three, as before"
    assert breaklines_args("j.json", "out", STREAMS)[-2:] == ["--only", "streams"]
    assert breaklines_args("j.json", "out", BANKS, "mine.geojson")[-4:] == ["--only", "banks", "--streams", "mine.geojson"]
    assert breaklines_args("j.json", "out", CRESTS)[-2:] == ["--only", "crests"]


def test_each_part_says_what_it_made_and_where() -> None:
    streams = summary_text({**EVENT, "parts": [STREAMS]})
    assert streams.startswith("Found 4 streams, 9.5 km") and streams.endswith("File: x.gpkg") and "bank" not in streams
    assert summary_text({**EVENT, "parts": [BANKS]}).startswith("Suggested 12 bank lines, 3 km, along 4 streams.")
    assert summary_text({**EVENT, "parts": [CRESTS]}).startswith("Found 7 crests (2 road, 5 dam), 1.2 km.")
    assert summary_text(EVENT).startswith("Suggested 12 bank lines along 4 thalwegs"), "an event of before names no parts"
    assert layer_title({**EVENT, "parts": [CRESTS]}) == "Crests found: 7"
    assert layer_title(EVENT) == "Suggested breaklines: 12 banks, 7 crests"


def test_what_the_dock_makes_goes_to_the_projects_inputs_numbered(tmp_path: Path) -> None:
    first = inputs_folder(str(tmp_path), STREAMS)
    assert first == tmp_path / "inputs" / "streams" / "streams_1"
    (first / "suggested_breaklines.gpkg").parent.mkdir(parents=True)
    (first / "suggested_breaklines.gpkg").write_bytes(b"x")
    assert inputs_folder(str(tmp_path), STREAMS).name == "streams_2", "never written over"
    assert output_folder(r"C:\runs\2D\Model 1", str(tmp_path), CRESTS) == tmp_path / "inputs" / "crests" / "crests_1"
    assert output_folder(str(tmp_path / "run"), "", ALL) == tmp_path / "run_breaklines", "an unsaved project: as before"
    assert inputs_folder("", STREAMS) is None


def test_one_grid_cache_for_every_type_of_the_project() -> None:
    root = Path(r"D:\p")
    assert cache_folder(root / "runs" / "2D" / "Model 1") == root / "runs" / "wadi2d_cache"
    assert cache_folder(root / "runs" / "Hybrid Lumped" / "Faydh") == root / "runs" / "wadi2d_cache"
    assert cache_folder(Path(r"D:\old\runs\Hybrid2D")) == Path(r"D:\old\runs\wadi2d_cache"), "a layout of before keeps its own"


def test_the_domain_goes_to_the_projects_inputs_too(tmp_path: Path) -> None:
    from wadi2d_qgis.domain_rows import domain_folder

    folder, words = domain_folder(r"C:\no such folder", "", str(tmp_path))
    assert folder == tmp_path / "inputs" / "domain" / "domain_1" and words == ""
