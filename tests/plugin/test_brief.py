# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""One line in the dock, the rest in the log (his word of 2026-12-01), without Qt."""

from __future__ import annotations

from wadi2d_qgis.brief import LIMIT, first_line
from wadi2d_qgis.protocol import EXIT_CANCELLED, exit_message


def test_the_first_sentence_stays_and_the_rest_is_said_to_be_there() -> None:
    suggest = (
        "Suggested 6220 bank lines along 1085 thalwegs and 21076 crests (20298 other crest, 775 dam, 3 road), from the "
        "ground at 5 m. Banks: ground 2 m over the bed of the wadi. File: D:/x/suggested_breaklines.gpkg"
    )
    line, more = first_line(suggest)
    assert line.endswith("from the ground at 5 m.") and more
    assert first_line("Set the depth and how many hours the rain lasts.") == (
        "Set the depth and how many hours the rain lasts.", False,
    )  # fmt: skip
    assert first_line("") == ("", False)


def test_decimals_are_not_sentence_ends_and_a_long_line_is_cut_at_a_word() -> None:
    assert first_line("Cell 0.5 m and 2.5 m wide. Next.")[0] == "Cell 0.5 m and 2.5 m wide."
    line, more = first_line("word " * 100)
    assert more and len(line) <= LIMIT + 1 and line.endswith("\u2026") and " wor\u2026" not in line


def test_a_cancel_has_its_own_words() -> None:
    assert exit_message(EXIT_CANCELLED) == "Cancelled."  # the bar's click rule is tested on QGIS (suggest_busy_qgis)
