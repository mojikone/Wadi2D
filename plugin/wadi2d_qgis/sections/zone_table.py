# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Refinement polygons with their own cell size (W109): each polygon of the zones layer a row, its size typed there or
read from the layer's size field, and the size the quadtree gives it beside it.

Not a widget: the table and its words, which the Mesh section lays out under the zones layer and its field. A size
typed in a row stays; a row nobody typed follows the field, so a model of the older dock (a layer and a field) writes
the job it wrote. The squares and the aligned centre mesh keep one cell size: the zones refine the quadtree only.
"""

from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass

from qgis.core import NULL
from qgis.PyQt.QtCore import QSignalBlocker, Qt
from qgis.PyQt.QtWidgets import QHeaderView, QLabel, QTableWidget, QTableWidgetItem

from ..boundary_rows import as_number, line_label
from ..job_builder import ZONE_DX_FIELD, layer_features
from ..mesh_rows import rung_size

COLUMNS = ["Polygon", "Cell size, m", "Actual, m"]
NAME_C, SIZE_C, ACTUAL_C = range(3)
NOTE = (
    "Each polygon's cell size: typed here, or read from the size field chosen above; the quadtree gives the size on its "
    "ladder (the finest cell times 1, 2, 4 or 8). The squares and the aligned mesh keep one cell size."
)
SHOWN_ROWS = 5


@dataclass
class ZoneRow:
    fid: int
    label: str
    size: float | None = None
    pinned: bool = False


class ZoneTable:
    def __init__(self) -> None:
        self.rows: list[ZoneRow] = []
        self.finest = 0.0
        self.coarsest = 0.0
        self._layer = None
        self._field = ""
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        high = self.table.horizontalHeader().sizeHint().height() + self.table.verticalHeader().defaultSectionSize() * SHOWN_ROWS
        self.table.setMaximumHeight(high + 2 * self.table.frameWidth())
        self.note = QLabel(NOTE)
        self.note.setWordWrap(True)
        self.table.itemChanged.connect(self._edited)

    def set_source(self, layer, field: str) -> None:
        """The zones layer and its size field as chosen above; the rows follow them."""
        if layer is not self._layer:
            with suppress(RuntimeError, TypeError):
                if self._layer is not None:
                    self._layer.dataChanged.disconnect(self._fill)
            if layer is not None:
                layer.dataChanged.connect(self._fill)
            if self._layer is not None:
                self.rows = []
        self._layer, self._field = layer, field or ""
        self._fill()

    def set_sizes(self, finest: float, coarsest: float) -> None:
        self.finest, self.coarsest = finest, coarsest
        self._draw()

    def _fill(self, *_) -> None:
        layer = self._layer
        known = {row.fid: row for row in self.rows}
        out = []
        if layer is not None:
            names = {name.lower(): name for name in layer.fields().names()}
            for number, feature in enumerate(layer.getFeatures(), start=1):
                name = feature[names["name"]] if "name" in names else None
                label = line_label(number, None if name == NULL else name)
                given = as_number(feature[self._field]) if self._field and self._field in layer.fields().names() else None
                row = known.get(feature.id()) or ZoneRow(feature.id(), label)
                row.label = label
                if not row.pinned:
                    row.size = given
                out.append(row)
        self.rows = out
        self._draw()

    def _draw(self) -> None:
        with QSignalBlocker(self.table):
            self.table.setRowCount(len(self.rows))
            for number, row in enumerate(self.rows):
                name = QTableWidgetItem(row.label)
                name.setFlags(name.flags() & ~Qt.ItemIsEditable)
                size = QTableWidgetItem("" if row.size is None else f"{row.size:g}")
                got = rung_size(row.size, self.finest, self.coarsest) if row.size else None
                actual = QTableWidgetItem("" if got is None else f"{got:g}")
                actual.setFlags(actual.flags() & ~Qt.ItemIsEditable)
                if got is not None and got != row.size:
                    actual.setToolTip(f"Asked {row.size:g} m, gets {got:g} m.")
                for column, item in ((NAME_C, name), (SIZE_C, size), (ACTUAL_C, actual)):
                    self.table.setItem(number, column, item)

    def _edited(self, item) -> None:
        if item.column() != SIZE_C or not 0 <= item.row() < len(self.rows):
            return
        row = self.rows[item.row()]
        text = item.text().strip()
        value = as_number(text) if text else None
        row.size = value if value is None or value > 0.0 else None
        row.pinned = True
        self._draw()

    def features(self, crs) -> list:
        """The zones for the job, each carrying its row's size under the size key the job builder reads."""
        from dataclasses import replace

        if self._layer is None:
            return []
        sizes = {row.fid: row.size for row in self.rows}
        return [
            replace(feature, properties={ZONE_DX_FIELD: sizes.get(feature.properties["fid"])})
            for feature in layer_features(self._layer, crs, with_id=True)
        ]

    def unset(self) -> bool:
        """No size field and a row with no size typed: the zones need their sizes."""
        return self._layer is not None and not self._field and any(row.size is None for row in self.rows)


__all__ = ["ZoneRow", "ZoneTable"]
