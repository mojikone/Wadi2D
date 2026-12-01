# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Copy and paste between a dock table and Excel, without Qt (his request of 2026-12-01: fill the Mesh lines table fast).

Excel puts a block on the clipboard as rows of tab-separated cells, each row ended by a line break; that is what Copy
writes and what Paste reads. A single cell pasted over a selection of many fills every selected cell, as Excel does.
"""

from __future__ import annotations

import re

YES = frozenset({"yes", "y", "true", "1", "x", "on", "enforce", "enforced", "✓", "✔"})
NO = frozenset({"no", "n", "false", "0", "", "off", "-"})


def to_text(block: list[list[str]]) -> str:
    """A block of cells as Excel takes it; a tab or a line break inside a cell becomes a space."""
    clean = lambda text: " ".join(str(text).split()) if any(c in str(text) for c in "\t\r\n") else str(text)  # noqa: E731
    return "".join("\t".join(clean(cell) for cell in row) + "\n" for row in block)


def from_text(text: str) -> list[list[str]]:
    """The block in a clipboard's text: rows by line break (the last one Excel adds is dropped), cells by tab."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [line.split("\t") for line in lines]


def drop_header(block: list[list[str]], headers: list[str]) -> list[list[str]]:
    """The block without its first row when that row is a run of the table's own headers (a copy made with them, from
    any column)."""
    flat = [" ".join(h.split()).lower() for h in headers]
    first = [" ".join(c.split()).lower() for c in block[0]] if block else []
    if first and any(flat[k : k + len(first)] == first for k in range(len(flat) - len(first) + 1)):
        return block[1:]
    return block


def targets(
    block: list[list[str]], top: int, left: int, rows: int, columns: int, selected: list[tuple[int, int]] | None = None
) -> tuple[list[tuple[int, int, str]], int]:
    """Where each pasted value lands: ``(row, column, text)``, and how many values fell outside the table.

    One value over a selection of several cells fills each of them; otherwise the block is laid from the top-left
    selected cell (``top``, ``left``) down and right."""
    if len(block) == 1 and len(block[0]) == 1 and selected and len(selected) > 1:
        return [(r, c, block[0][0]) for r, c in sorted(selected)], 0
    out, lost = [], 0
    for i, line in enumerate(block):
        for j, text in enumerate(line):
            r, c = top + i, left + j
            if r < rows and c < columns:
                out.append((r, c, text))
            else:
                lost += 1
    return out, lost


def choice_of(text: str, words: dict[str, str]) -> str:
    """A list cell's key from what was pasted: the key itself, its words, or the words' first word, any case."""
    said = " ".join(str(text).split()).lower()
    for key, word in words.items():
        if said in (key.lower(), word.lower(), word.split(":")[0].lower()):
            return key
    raise ValueError(f"{text}: one of {', '.join(words.values())}")


def flag_of(text: str) -> bool:
    said = " ".join(str(text).split()).lower()
    if said in YES:
        return True
    if said in NO:
        return False
    raise ValueError(f"{text}: yes or no")


_THOUSANDS = re.compile(r"^[-+]?\d{1,3}(,\d{3})+(\.\d+)?$")
_CLOCK = re.compile(r"^(\d+):([0-5]\d)(?::([0-5]\d(?:\.\d+)?))?$")
_LOOSE = re.compile(r"[\t;,]|\s+")
CLOCK_UNITS = {"minutes": 1.0, "hours": 1.0 / 60.0}


def plain_number(text: str, clock: str | None = None) -> str:
    """A spreadsheet's number as the table reads it: thousands separators dropped (``1,234.5``), a percent sign
    dropped (``12%`` is 12, as shown), and with ``clock`` a time of day (``1:30``) in that unit, minutes or hours.
    Anything else comes back as it was, for the table's own check to take or refuse."""
    said = str(text).strip()
    if _THOUSANDS.match(said):
        return said.replace(",", "")
    if said.endswith("%"):
        bare = said[:-1].strip()
        try:
            float(bare)
        except ValueError:
            return said
        return bare
    found = _CLOCK.match(said)
    if found and clock in CLOCK_UNITS:
        minutes = int(found.group(1)) * 60 + int(found.group(2)) + float(found.group(3) or 0.0) / 60.0
        return f"{minutes * CLOCK_UNITS[clock]:.10g}"
    return said


def line_cells(line: str) -> list[str]:
    """The cells of one pasted line: by tab when there is one (Excel), else by semicolon, else by commas and spaces."""
    if "\t" in line:
        return [cell.strip() for cell in line.split("\t")]
    if ";" in line:
        return [cell.strip() for cell in line.split(";")]
    return [cell for cell in _LOOSE.split(line.strip()) if cell]


__all__ = [
    "choice_of", "drop_header", "flag_of", "from_text", "line_cells", "plain_number", "targets", "to_text",
]  # fmt: skip
