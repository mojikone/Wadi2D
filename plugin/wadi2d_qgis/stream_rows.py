# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The rows of the Mesh lines table, without Qt (W109, his requests of 2026-11-17).

Any number of line layers, each line a row: its kind, the cells along and across it, the rows each side, the far size,
enforce and priority, as a HEC-RAS breakline is set. A blank number is the automatic one: the squares' cell for along
and across, the wadi's floor for the rows of a stream, the pair and the hard rows for a breakline, the coarsest cell
for the far size.

What a row becomes in the job:

- ``stream`` and ``breakline``: a line of ``strips.lines`` with its own controls, on the aligned centre mesh. The far
  size there is the squares' own: a line's cells are never coarser than the squares around it.
- ``refine``: a refinement line of the quadtree (``mesh.lines``: near, rows, far), on the quadtree only.
- ``off``: nothing.

Suggest fills the table: its thalwegs come as streams found from the ground (``found``), which go to the job through
the Suggest file as before (chained into stems) until a row of them is edited, when that line is written with its own
controls and placed before the automatic streams; the streams then give way to it where they meet. Its breakline layer
comes in as ``off``: banks are refinement lines, never barriers (his rule of 2026-11-07), and crests belong in
Structures; a row switched on is his choice. So a model with no row edited and no layer of his own writes the job it
wrote before.
"""

from __future__ import annotations

from dataclasses import dataclass

STREAM, BREAKLINE, REFINE, OFF = "stream", "breakline", "refine", "off"
KINDS = (STREAM, BREAKLINE, REFINE, OFF)
KIND_WORDS = {
    STREAM: "Stream: aligned cells",
    BREAKLINE: "Breakline: faces on it",
    REFINE: "Refinement only",
    OFF: "Not used",
}
ALIGNED_KINDS = (STREAM, BREAKLINE)
AUTO = ""
FACE_FLOOR = 0.15
"""The solver's least face centre distance as a share of the squares' cell (``wadi2d.solver.poly.mesh.DN_MIN``): a
line's cell under it is refused, as the engine refuses it."""
"""A blank cell: the automatic value."""


@dataclass
class StreamRow:
    layer: str
    """The QGIS layer id."""
    fid: int
    label: str
    kind: str = STREAM
    across: float | None = None
    along: float | None = None
    rows: int | None = None
    far: float | None = None
    enforce: bool = False
    priority: float | None = None
    found: bool = False
    """A thalweg Suggest found: goes to the job through the Suggest file until edited."""
    edited: bool = False


def number(text) -> float | None:
    """A table cell's number, None when blank; ``ValueError`` in words for anything else."""
    if text is None:
        return None
    text = str(text).strip().replace(",", "")
    if text == AUTO or text.lower() in ("auto", "-"):
        return None
    value = float(text)
    if value != value or value <= 0.0:
        raise ValueError(f"{text}: give a number above zero, or leave it blank for the automatic value")
    return value


def shown(value: float | None) -> str:
    return AUTO if value is None else f"{value:g}"


def set_value(row: StreamRow, column: str, value) -> None:
    """A value typed in the table; a found stream becomes his own line once edited."""
    if column == "kind":
        if value not in KINDS:
            raise ValueError(f"{value}: a kind is one of {', '.join(KINDS)}")
        row.kind = value
    elif column == "rows":
        got = number(value)
        row.rows = None if got is None else max(1, min(12, round(got)))
    elif column == "enforce":
        row.enforce = bool(value)
    elif column == "priority":
        text = str(value).strip() if value is not None else ""
        row.priority = None if text in (AUTO, "auto") else float(text)
    elif column in ("across", "along", "far"):
        setattr(row, column, number(value))
    else:
        raise KeyError(column)
    row.edited = True


def new_rows(layer: str, lines: list[dict], kind: str, found: bool = False) -> list[StreamRow]:
    """Rows of a layer seen for the first time; ``lines`` hold fid and label."""
    return [StreamRow(layer, line["fid"], line["label"], kind, found=found) for line in lines]


def merge(layer: str, lines: list[dict], old: list[StreamRow], kind: str, found: bool = False) -> list[StreamRow]:
    """The layer's rows as the layer is now: a line kept keeps what was set on it, a new one starts afresh."""
    known = {row.fid: row for row in old if row.layer == layer}
    out = []
    for line in lines:
        row = known.get(line["fid"])
        if row is None:
            out.extend(new_rows(layer, [line], kind, found))
        else:
            row.label = line["label"]
            out.append(row)
    return out


def written(row: StreamRow) -> bool:
    """Whether a row reaches the job as a line of its own."""
    return row.kind != OFF and (not row.found or row.edited)


def strip_line(row: StreamRow, coordinates: list) -> dict:
    """``strips.lines`` of a stream or breakline row; only what was set, so the engine's defaults stay its own."""
    out: dict = {"name": row.label, "coordinates": [list(p[:2]) for p in coordinates], "kind": row.kind}
    for key, value in (("cell_across_m", row.across), ("cell_along_m", row.along), ("rows", row.rows), ("priority", row.priority)):
        if value is not None:
            out[key] = value
    if row.enforce:
        out["enforce"] = True
    return out


def refine_line(row: StreamRow, finest: float, coarsest: float, default_rows: int) -> dict:
    """The properties of ``mesh.lines`` for a refinement row: near is the cell across, else the finest."""
    near = row.across if row.across is not None else finest
    far = row.far if row.far is not None else coarsest
    return {"name": row.label, "near_dx": near, "rows": row.rows if row.rows is not None else default_rows, "far_dx": max(far, near)}


def row_problems(rows: list[StreamRow], dx: float, aligned: bool, quadtree: bool) -> list[str]:
    """What the engine would refuse, said before the run (it says it too, by line)."""
    found = []
    for row in rows:
        if not written(row):
            continue
        if row.kind in ALIGNED_KINDS:
            if not aligned:
                found.append(f"{row.label}: a {row.kind} needs the aligned centre mesh (Mesh kind); choose it, or set the line to Not used.")
            for word, size in (("across", row.across), ("along", row.along)):
                if size is not None and dx and size > dx + 1e-9:
                    found.append(f"{row.label}: the cell {word} ({size:g} m) is coarser than the squares ({dx:g} m); the aligned cells go no coarser.")
                if size is not None and dx and size < FACE_FLOOR * dx - 1e-9:
                    found.append(f"{row.label}: the cell {word} ({size:g} m) is under {FACE_FLOOR * dx:g} m, the least face distance the solver takes on {dx:g} m squares.")
        elif row.kind == REFINE and not quadtree:
            found.append(f"{row.label}: refinement only works with the quadtree (Mesh kind); the squares and the aligned mesh keep one cell size.")
    return found


def row_notes(rows: list[StreamRow], dx: float) -> list[str]:
    """What is allowed but probably not meant (W109's hill test): a line finer than the squares with one row widens that
    row to meet the squares, so the cell asked is not the cell got."""
    return [
        f"{row.label}: one row of cells finer than the squares widens to meet them ({row.across:g} m asked gave about"
        f" {0.5 * (row.across + 0.75 * dx):.0f} m or so by the geometry; 5 m gave 8.3 m on the W108 hill test); give two rows or more."
        for row in rows
        if written(row) and row.kind in ALIGNED_KINDS and row.across is not None and dx and row.across < dx and row.rows == 1
    ]


def far_shown(row: StreamRow, dx: float) -> str:
    """The far cell a row gets, for the table: the squares' on the aligned mesh, its own on the quadtree."""
    if row.kind in ALIGNED_KINDS:
        return f"{dx:g} (the squares)" if dx else "the squares"
    return shown(row.far)


__all__ = [
    "ALIGNED_KINDS", "AUTO", "BREAKLINE", "KINDS", "KIND_WORDS", "OFF", "REFINE", "STREAM", "StreamRow",
    "far_shown", "merge", "new_rows", "number", "refine_line", "row_notes", "row_problems", "set_value", "shown", "strip_line",
    "written",
]  # fmt: skip
