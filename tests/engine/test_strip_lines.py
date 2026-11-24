# Wadi2D tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Lines with aligned cells of their own (``strips.lines``, W109; his request of 2026-11-17): his own line gets aligned
cells with its own controls, as a HEC-RAS breakline does; Build mesh reports each line; a job without lines keeps its
hash and its cache keys."""

from __future__ import annotations

import numpy as np
import pytest

from tests.engine.test_left_out import DX, MID, X0, aligned, valley_job
from tests.engine.test_mesh_preview import preview
from wadi2d.config.schema import RunConfig
from wadi2d.run import job_hash

ALONG = [(X0 + 20.0, MID - 1.0), (X0 + 364.0, MID - 1.0)]
ACROSS = [(X0 + 200.0, MID + 50.0), (X0 + 200.0, MID - 50.0)]


def own(tmp_path, *lines: dict, **strips) -> RunConfig:
    return valley_job(tmp_path, False, strips={"enabled": True, "generator": "centres", "lines": list(lines), **strips})


def line_of(summary: dict, name: str) -> dict:
    return next(row for row in summary["lines"] if row["name"] == name)


def test_his_own_line_alone_gets_aligned_cells_with_its_rows(tmp_path, capsys) -> None:
    cfg = own(tmp_path, {"name": "mine", "coordinates": ALONG, "rows": 2})
    code, event, summary = preview(tmp_path, cfg, "mine", capsys)
    assert code == 0 and summary["kind"] == "aligned", event
    mine = line_of(summary, "mine")
    assert mine["own"] and mine["cells"] > 0 and mine["across_m"] == DX and mine["along_m"] == DX
    assert mine["cells"] <= 4 * mine["stations"], "two cells each side of every station, no more"
    assert mine["cells"] >= 3 * mine["stations"], "and nearly all of them placed"
    assert summary["cells"] == summary["aligned"] + summary["squares"]


def test_a_finer_cell_across_halves_the_cells_and_still_tiles_the_squares(tmp_path, capsys) -> None:
    _code, _event, coarse = preview(tmp_path, own(tmp_path, {"name": "mine", "coordinates": ALONG, "rows": 2}), "c", capsys)
    fine_job = own(tmp_path, {"name": "mine", "coordinates": ALONG, "rows": 4, "cell_across_m": DX / 2.0})
    code, event, fine = preview(tmp_path, fine_job, "f", capsys)
    assert code == 0, event
    mine = line_of(fine, "mine")
    assert mine["across_m"] == DX / 2.0
    assert mine["smallest_m"] < line_of(coarse, "mine")["smallest_m"], "the cells across are narrower"
    assert fine["aligned"] > coarse["aligned"]
    import fiona

    with fiona.open(event["strip_cells"]) as src:
        areas = np.array([f["properties"]["area_m2"] for f in src])
    assert areas.sum() == pytest.approx(fine["replaced"] * DX * DX, rel=1e-9), "the cells tile the squares they replace"


def test_a_cell_coarser_than_the_squares_is_refused_in_words(tmp_path, capsys) -> None:
    cfg = own(tmp_path, {"name": "wide", "coordinates": ALONG, "cell_across_m": 2.0 * DX})
    code, error, _ = preview(tmp_path, cfg, "wide", capsys)
    assert code != 0 and "wide" in error["message"] and "coarser than the squares" in error["message"]


def test_a_cell_under_the_solvers_face_floor_is_refused_in_words(tmp_path, capsys) -> None:
    cfg = own(tmp_path, {"name": "hair", "coordinates": ALONG, "cell_across_m": 0.1 * DX, "rows": 3})
    code, error, _ = preview(tmp_path, cfg, "hair", capsys)
    assert code != 0 and "hair" in error["message"] and "centre distance" in error["message"]


def test_the_ring_generator_refuses_lines_of_their_own(tmp_path, capsys) -> None:
    cfg = own(tmp_path, {"name": "mine", "coordinates": ALONG}, generator="rings", banks=str(aligned(tmp_path)["banks"]))
    code, error, _ = preview(tmp_path, cfg, "rings", capsys)
    assert code != 0 and "centre generator" in error["message"]


def test_a_breakline_is_followed_as_drawn_and_its_sharp_bend_said(tmp_path, capsys) -> None:
    bent = [(X0 + 40.0, MID - 1.0), (X0 + 200.0, MID - 1.0), (X0 + 120.0, MID + 40.0)]
    cfg = own(tmp_path, {"name": "kinked", "coordinates": bent, "kind": "breakline"})
    code, event, summary = preview(tmp_path, cfg, "kinked", capsys)
    assert code == 0, event
    kinked = line_of(summary, "kinked")
    assert any("exact line" in note and "turns" in note for note in kinked["notes"]), kinked


def test_an_enforced_line_keeps_its_cells_and_the_stream_gives_way(tmp_path, capsys) -> None:
    banks = aligned(tmp_path)["banks"]
    cfg = own(tmp_path, {"name": "road", "coordinates": ACROSS, "kind": "breakline", "enforce": True}, banks=banks)
    code, event, summary = preview(tmp_path, cfg, "enforced", capsys)
    assert code == 0, event
    road = line_of(summary, "road")
    assert road["cells"] > 0 and not road["notes"], "placed first, whole"
    stream = next(row for row in summary["lines"] if not row["own"])
    assert any("given up" in note for note in stream["notes"]), stream


def test_his_drawn_line_wins_by_default_and_a_low_priority_gives_way(tmp_path, capsys) -> None:
    """His rule of 2026-11-23: by default the line he drew takes the shared cells; the priority column decides
    otherwise for any one line (a priority under the stream's km2 places it after the stream)."""
    banks = aligned(tmp_path)["banks"]
    cfg = own(tmp_path, {"name": "mine", "coordinates": ACROSS, "kind": "breakline"}, banks=banks)
    code, event, summary = preview(tmp_path, cfg, "default", capsys)
    assert code == 0, event
    mine = line_of(summary, "mine")
    assert mine["cells"] > 0 and not mine["notes"], "his line placed first, whole"
    stream = next(row for row in summary["lines"] if not row["own"])
    assert any("given up" in note for note in stream["notes"]), stream
    low = own(tmp_path, {"name": "mine", "coordinates": ACROSS, "kind": "breakline", "priority": 0.0}, banks=banks)
    code, event, summary = preview(tmp_path, low, "low", capsys)
    assert code == 0, event
    stream = next(row for row in summary["lines"] if not row["own"])
    assert not any("given up" in note for note in stream["notes"]), "the stream keeps its cells"


def test_a_job_without_lines_keeps_its_hash_and_one_with_lines_does_not(tmp_path) -> None:
    plain = valley_job(tmp_path, False, strips=aligned(tmp_path))
    data = plain.model_dump(mode="json")
    data["strips"].pop("lines")
    again = RunConfig.model_validate(data)
    assert job_hash(again) == job_hash(plain)
    lined = own(tmp_path, {"name": "mine", "coordinates": ALONG}, banks=aligned(tmp_path)["banks"])
    assert job_hash(lined) != job_hash(plain)
