# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The rows of the Mesh lines table (W109), without Qt: what each kind writes, what stays automatic, what is refused."""

from __future__ import annotations

import pytest
from wadi2d_qgis.stream_rows import (
    BREAKLINE,
    OFF,
    REFINE,
    STREAM,
    StreamRow,
    merge,
    new_rows,
    number,
    refine_line,
    row_problems,
    set_value,
    strip_line,
    written,
)

from wadi2d.config.schema import RefineLine, StripLine

XY = [[0.0, 0.0, 12.5], [100.0, 0.0, 11.0]]


def test_blank_is_automatic_and_only_what_was_set_is_written() -> None:
    row = StreamRow("L", 1, "mine")
    assert written(row)
    line = strip_line(row, XY)
    assert line == {"name": "mine", "coordinates": [[0.0, 0.0], [100.0, 0.0]], "kind": STREAM}
    StripLine.model_validate(line)  # the engine reads it as it is
    for column, text in (("across", "10"), ("along", "15"), ("rows", "3"), ("priority", "50"), ("enforce", True), ("kind", BREAKLINE)):
        set_value(row, column, text)
    line = strip_line(row, XY)
    assert line["cell_across_m"] == 10.0 and line["cell_along_m"] == 15.0 and line["rows"] == 3 and line["priority"] == 50.0
    assert line["enforce"] is True and line["kind"] == BREAKLINE
    StripLine.model_validate(line)
    set_value(row, "across", "")
    assert row.across is None and number("auto") is None
    with pytest.raises(ValueError):
        number("-4")


def test_a_found_stream_reaches_the_job_only_once_edited() -> None:
    (row,) = new_rows("T", [{"fid": 7, "label": "t7"}], STREAM, found=True)
    assert not written(row), "it goes through the Suggest file, chained into stems, as before"
    set_value(row, "rows", "2")
    assert written(row) and row.edited
    off = StreamRow("B", 1, "bank 1", OFF)
    assert not written(off)


def test_merge_keeps_what_was_set_and_drops_lines_gone() -> None:
    old = new_rows("L", [{"fid": 1, "label": "a"}, {"fid": 2, "label": "b"}], STREAM)
    set_value(old[0], "across", "5")
    rows = merge("L", [{"fid": 1, "label": "a renamed"}, {"fid": 3, "label": "c"}], old, BREAKLINE)
    assert [(r.fid, r.label, r.kind, r.across) for r in rows] == [(1, "a renamed", STREAM, 5.0), (3, "c", BREAKLINE, None)]


def test_a_refinement_row_is_a_quadtree_line() -> None:
    row = StreamRow("L", 1, "road", REFINE)
    props = refine_line(row, 10.0, 80.0, 4)
    assert props == {"name": "road", "near_dx": 10.0, "rows": 4, "far_dx": 80.0}
    RefineLine.model_validate({**props, "coordinates": [(0, 0), (1, 1)]})
    set_value(row, "across", "20")
    set_value(row, "far", "10")
    assert refine_line(row, 10.0, 80.0, 4)["far_dx"] == 20.0, "far never under near"


def test_what_the_engine_would_refuse_is_said_before_the_run() -> None:
    wide = StreamRow("L", 1, "wide", STREAM, across=40.0)
    road = StreamRow("L", 2, "road", REFINE)
    said = row_problems([wide, road], 20.0, aligned=True, quadtree=False)
    assert any("wide" in s and "coarser than the squares" in s for s in said)
    assert any("road" in s and "quadtree" in s for s in said)
    assert any("aligned centre mesh" in s for s in row_problems([StreamRow("L", 3, "s")], 20.0, aligned=False, quadtree=True))
    assert row_problems([StreamRow("L", 4, "x", OFF, across=99.0)], 20.0, aligned=False, quadtree=False) == []
    assert any("least face distance" in s for s in row_problems([StreamRow("L", 5, "hair", across=2.0)], 20.0, True, False))


def test_a_fine_line_with_one_row_is_told_to_take_two() -> None:
    from wadi2d_qgis.stream_rows import row_notes

    fine = StreamRow("L", 1, "rill", STREAM, across=5.0, rows=1)
    assert row_notes([fine], 20.0) and "two rows" in row_notes([fine], 20.0)[0]
    assert row_problems([fine], 20.0, aligned=True, quadtree=False) == [], "a note, not a refusal"
    fine.rows = 3
    assert row_notes([fine], 20.0) == []
