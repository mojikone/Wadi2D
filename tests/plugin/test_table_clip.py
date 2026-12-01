# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Copy and paste between a dock table and Excel (his request of 2026-12-01), without Qt."""

from __future__ import annotations

import pytest
from wadi2d_qgis.stream_rows import KIND_WORDS
from wadi2d_qgis.table_clip import choice_of, drop_header, flag_of, from_text, targets, to_text


def test_excel_text_round_trips_and_its_last_line_break_is_not_a_row() -> None:
    block = [["Stream: aligned cells", "12", ""], ["Not used", "", "3"]]
    assert from_text(to_text(block)) == block
    assert from_text("a\tb\r\nc\td\r\n") == [["a", "b"], ["c", "d"]]
    assert to_text([["two\nlines", "tab\there"]]) == "two lines\ttab here\n"


def test_headers_of_any_columns_are_dropped_and_values_are_kept() -> None:
    headers = ["Layer", "Line", "Kind", "Across,\nm"]
    assert drop_header([["Kind", "Across, m"], ["Stream", "5"]], headers) == [["Stream", "5"]]
    assert drop_header([["Stream", "5"]], headers) == [["Stream", "5"]]


def test_a_block_lands_from_the_top_left_and_what_falls_outside_is_counted() -> None:
    cells, lost = targets([["a", "b"], ["c", "d"]], 1, 2, rows=2, columns=3)
    assert cells == [(1, 2, "a")] and lost == 3


def test_one_value_fills_every_selected_cell() -> None:
    cells, lost = targets([["6"]], 0, 4, rows=9, columns=9, selected=[(2, 4), (0, 4), (1, 4)])
    assert cells == [(0, 4, "6"), (1, 4, "6"), (2, 4, "6")] and lost == 0


def test_kinds_and_ticks_read_as_typed() -> None:
    assert choice_of("Breakline", KIND_WORDS) == "breakline"
    assert choice_of("stream: aligned cells", KIND_WORDS) == "stream"
    assert choice_of("not used", KIND_WORDS) == choice_of("off", KIND_WORDS) == "off"
    with pytest.raises(ValueError, match="one of"):
        choice_of("river", KIND_WORDS)
    assert flag_of("Yes") and flag_of("x") and not flag_of("") and not flag_of("FALSE")
    with pytest.raises(ValueError):
        flag_of("maybe")


def test_excel_numbers_read_as_shown() -> None:
    from wadi2d_qgis.table_clip import line_cells, plain_number

    assert plain_number("1,234.5") == "1234.5" and plain_number("12,345,678") == "12345678"
    assert plain_number("12%") == "12" and plain_number("abc%") == "abc%"
    assert plain_number("0:15", "minutes") == "15" and plain_number("1:30", "hours") == "1.5"
    assert plain_number("0:15") == "0:15", "a time with no unit is left for the table's own check"
    assert plain_number("12,5") == "12,5", "a decimal comma is not guessed"
    assert line_cells("1,234.5\t0:15") == ["1,234.5", "0:15"], "Excel's tab wins over its commas"
    assert line_cells("1;2") == ["1", "2"] and line_cells("1, 2") == ["1", "2"]


def test_the_paste_button_takes_excel_rows_and_says_what_it_could_not() -> None:
    from wadi2d_qgis.storm_rows import pasted_rows, skipped_lines

    text = "Time\tDepth\r\n0:15\t1,234.5\r\n0:30\t12%\r\nn/a\tx\r\n"
    assert pasted_rows(text, 2, "minutes") == [(15.0, 1234.5), (30.0, 12.0)]
    assert skipped_lines(text, 2, "minutes") == ["n/a\tx"], "the heading line is not a fault"
    assert pasted_rows("1 2\n3 4") == [(1.0, 2.0), (3.0, 4.0)], "text files as before"
