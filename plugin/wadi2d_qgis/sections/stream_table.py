# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Mesh lines table of section 2 (W109): any number of line layers, each line a row, as HEC-RAS breaklines are set.

Not a widget: the layer chooser, its buttons, the table and a line of words, which the Mesh section lays out. The rows
are ``stream_rows.StreamRow``; plain table items carry them (no widget per cell: Suggest's thalwegs are 767 rows on
Block 2, more on a lower threshold), the kind edited through a list, Enforce through a tick.
"""

from __future__ import annotations

from contextlib import suppress

from qgis.core import NULL, QgsMapLayerProxyModel, QgsProject
from qgis.PyQt.QtCore import QEvent, QObject, QSignalBlocker, Qt
from qgis.PyQt.QtGui import QGuiApplication, QKeySequence
from qgis.PyQt.QtWidgets import (
    QAction,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from ..boundary_rows import line_label
from ..job_builder import layer_features
from ..stream_rows import (
    ALIGNED_KINDS,
    KIND_WORDS,
    KINDS,
    OFF,
    REFINE,
    STREAM,
    StreamRow,
    far_shown,
    merge,
    refine_line,
    row_notes,
    row_problems,
    set_value,
    shown,
    strip_line,
    written,
)
from ..table_clip import choice_of, drop_header, flag_of, from_text, targets, to_text
from .common import layer_combo

COLUMNS = ["Layer", "Line", "Kind", "Across,\nm", "Along,\nm", "Rows each\nside", "Far,\nm", "Enforce", "Priority"]
LAYER_C, LINE_C, KIND_C, ACROSS_C, ALONG_C, ROWS_C, FAR_C, ENFORCE_C, PRIORITY_C = range(len(COLUMNS))
FIELD_OF = {KIND_C: "kind", ACROSS_C: "across", ALONG_C: "along", ROWS_C: "rows", FAR_C: "far", PRIORITY_C: "priority"}
HEADER_TIPS = {
    KIND_C: "Stream: aligned cells along it, smoothed, rows out to the wadi's floor. Breakline: followed as drawn, faces "
    "on it, fixed rows. Refinement only: finer squares round it (quadtree). Not used: left out.",
    ACROSS_C: "Cell across the line, m. Blank: the squares' cell. Never coarser than the squares.",
    ALONG_C: "Cell along the line (its station spacing), m. Blank: the squares' cell. Never coarser than the squares.",
    ROWS_C: "Cells each side of the line, the one on it counted. Blank: out to the floor for a stream, two for a breakline.",
    FAR_C: "The size the band grades out to: the squares' own on the aligned mesh; the quadtree's far size for a refinement line.",
    ENFORCE_C: "Placed before every other line and never giving way to one.",
    PRIORITY_C: "Placing order of the lines not enforced, higher first; the streams found from the ground carry their "
    "drainage area in km2. Blank: before every one of them.",
}
NOTE = (
    "Each line of every layer listed, as HEC-RAS breaklines are set; a blank number is the automatic one. Suggest "
    "breaklines lists its two layers here: its streams go to the run as found until a row of them is edited, its "
    "banks and crests come in as Not used (banks are refinement lines, never barriers; crests belong in Structures)."
)
SHOWN_ROWS = 8


class KindDelegate(QStyledItemDelegate):
    """The Kind column edited through a list of the four kinds."""

    def createEditor(self, parent, _option, _index):
        box = QComboBox(parent)
        for kind in KINDS:
            box.addItem(KIND_WORDS[kind], kind)
        return box

    def setEditorData(self, editor, index):
        kind = index.data(Qt.UserRole)
        editor.setCurrentIndex(max(0, editor.findData(kind)))

    def setModelData(self, editor, model, index):
        model.setData(index, editor.currentData(), Qt.UserRole)
        model.setData(index, editor.currentText(), Qt.DisplayRole)


class ClipKeys(QObject):
    """Ctrl+C and Ctrl+V on the table itself (an open cell editor keeps its own): Excel's block of cells."""

    def __init__(self, table: StreamTable) -> None:
        super().__init__(table.table)
        self.owner = table

    def eventFilter(self, _watched, event):
        if event.type() in (QEvent.ShortcutOverride, QEvent.KeyPress):
            for keys, act in ((QKeySequence.Copy, self.owner.copy), (QKeySequence.Paste, self.owner.paste)):
                if event.matches(keys):
                    if event.type() == QEvent.KeyPress:
                        act()
                    event.accept()
                    return True
        return False


class StreamTable:
    def __init__(self, canvas=None) -> None:
        self.canvas = canvas
        self.rows: list[StreamRow] = []
        self.layers: dict[str, dict] = {}
        """Layer id to how its new lines start: {"kind", "found"}."""
        self.dx = 0.0
        self.layer = layer_combo(QgsMapLayerProxyModel.LineLayer, "Choose a line layer")
        self.new_kind = QComboBox()
        for kind in KINDS:
            self.new_kind.addItem(KIND_WORDS[kind], kind)
        self.add_button = QPushButton("Add layer")
        self.remove_button = QPushButton("Remove its layer")
        self.remove_button.setToolTip("Takes the layer of the chosen row out of the table; the layer stays in the project")
        self.chooser = QWidget()
        line = QHBoxLayout(self.chooser)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(self.layer, 2)
        line.addWidget(self.new_kind, 1)
        line.addWidget(self.add_button)
        line.addWidget(self.remove_button)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().hide()
        self.table.setItemDelegateForColumn(KIND_C, KindDelegate(self.table))
        for column, tip in HEADER_TIPS.items():
            self.table.horizontalHeaderItem(column).setToolTip(tip)
        high = self.table.horizontalHeader().sizeHint().height() + self.table.verticalHeader().defaultSectionSize() * SHOWN_ROWS
        self.table.setMaximumHeight(high + 2 * self.table.frameWidth())
        self.note = QLabel(NOTE)
        self.note.setWordWrap(True)
        self.words = QLabel("")
        self.words.setWordWrap(True)
        self.words.setStyleSheet("color: #a06000")
        self.words.hide()
        self.add_button.clicked.connect(lambda: self.add_layer(self.layer.currentLayer(), self.new_kind.currentData()))
        self.remove_button.clicked.connect(self._remove_current)
        self.table.itemChanged.connect(self._edited)
        self.table.currentCellChanged.connect(self._flash)
        self._keys = ClipKeys(self)  # Copy and paste with Excel (his request of 2026-12-01)
        self.table.installEventFilter(self._keys)
        self.table.setProperty("wadi2d_clipboard", True)  # the dock's other tables take table_keys; this one its own
        self.table.setContextMenuPolicy(Qt.ActionsContextMenu)
        for words, act in (("Copy (Ctrl+C)", self.copy), ("Copy with headers", lambda: self.copy(True)),
                           ("Paste (Ctrl+V)", self.paste)):  # fmt: skip
            action = QAction(words, self.table)
            action.triggered.connect(lambda _=False, act=act: act())
            self.table.addAction(action)

    # Layers.

    def add_layer(self, layer, kind: str = STREAM, found: bool = False) -> None:
        if layer is None:
            return
        self.layers[layer.id()] = {"kind": kind, "found": found, "name": layer.name()}
        with suppress(RuntimeError, TypeError):
            layer.dataChanged.connect(self.refresh)
        self.refresh()

    def _remove_current(self) -> None:
        number = self.table.currentRow()
        if 0 <= number < len(self.rows):
            self.remove_layer(self.rows[number].layer)

    def remove_layer(self, layer_id: str) -> None:
        self.layers.pop(layer_id, None)
        self.rows = [row for row in self.rows if row.layer != layer_id]
        self._draw()

    def layer_state(self) -> list[dict]:
        return [{"id": key, **value} for key, value in self.layers.items()]

    def restore_layers(self, saved: list[dict]) -> list[str]:
        """The layers a saved model listed, found by id, else by name; what is gone, in words."""
        project = QgsProject.instance()
        gone = []
        self.layers = {}
        for entry in saved or []:
            layer = project.mapLayer(entry.get("id", "")) or next(iter(project.mapLayersByName(entry.get("name", ""))), None)
            if layer is None:
                gone.append(f"Mesh lines: the layer {entry.get('name') or entry.get('id')} is not in the project; its rows are dropped.")
                continue
            if layer.id() != entry.get("id"):
                for row in self.rows:
                    if row.layer == entry.get("id"):
                        row.layer = layer.id()
            self.layers[layer.id()] = {
                "kind": entry.get("kind", STREAM), "found": bool(entry.get("found")), "name": layer.name(),
                **({"suggest": True} if entry.get("suggest") else {}),
            }  # fmt: skip
        self.refresh()
        return gone

    def refresh(self, *_) -> None:
        project = QgsProject.instance()
        out: list[StreamRow] = []
        for layer_id, how in list(self.layers.items()):
            layer = project.mapLayer(layer_id)
            if layer is None:
                self.layers.pop(layer_id)
                continue
            out.extend(merge(layer_id, self._lines(layer), self.rows, how["kind"], how["found"]))
        self.rows = out
        self._draw()

    @staticmethod
    def _lines(layer) -> list[dict]:
        names = {name.lower(): name for name in layer.fields().names()}
        lines = []
        for number, feature in enumerate(layer.getFeatures(), start=1):
            name = feature[names["name"]] if "name" in names else None
            lines.append({"fid": feature.id(), "label": line_label(number, None if name == NULL else name)})
        return lines

    # The table.

    def set_dx(self, dx: float) -> None:
        self.dx = dx
        self._draw()

    def _draw(self) -> None:
        project = QgsProject.instance()
        with QSignalBlocker(self.table):
            self.table.setRowCount(len(self.rows))
            for number, row in enumerate(self.rows):
                layer = project.mapLayer(row.layer)
                cells = {
                    LAYER_C: layer.name() if layer is not None else row.layer,
                    LINE_C: row.label + (" (found)" if row.found and not row.edited else ""),
                    KIND_C: KIND_WORDS[row.kind],
                    ACROSS_C: shown(row.across),
                    ALONG_C: shown(row.along),
                    ROWS_C: "" if row.rows is None else str(row.rows),
                    FAR_C: far_shown(row, self.dx),
                    ENFORCE_C: "",
                    PRIORITY_C: shown(row.priority),
                }
                for column, text in cells.items():
                    item = QTableWidgetItem(text)
                    if column in (LAYER_C, LINE_C) or (column == FAR_C and row.kind in ALIGNED_KINDS):
                        item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                    if column == KIND_C:
                        item.setData(Qt.UserRole, row.kind)
                    if column == ENFORCE_C:
                        item.setFlags((item.flags() | Qt.ItemIsUserCheckable) & ~Qt.ItemIsEditable)
                        item.setCheckState(Qt.Checked if row.enforce else Qt.Unchecked)
                    self.table.setItem(number, column, item)
        self._words()

    def _edited(self, item) -> None:
        number, column = item.row(), item.column()
        if not 0 <= number < len(self.rows):
            return
        row = self.rows[number]
        try:
            if column == ENFORCE_C:
                set_value(row, "enforce", item.checkState() == Qt.Checked)
            elif column == KIND_C:
                set_value(row, "kind", item.data(Qt.UserRole))
            elif column in FIELD_OF:
                set_value(row, FIELD_OF[column], item.text())
            else:
                return
        except ValueError as problem:
            self.words.setText(f"{row.label}: {problem}")
            self.words.show()
        self._draw()

    # Copy and paste with Excel.

    def _cell_text(self, number: int, column: int) -> str:
        if column == ENFORCE_C:
            return "yes" if self.rows[number].enforce else "no"
        item = self.table.item(number, column)
        return item.text() if item is not None else ""

    def copy(self, headers: bool = False) -> None:
        """The selected cells, as the smallest block holding them, onto the clipboard as Excel reads it."""
        chosen = {(index.row(), index.column()) for index in self.table.selectedIndexes()}
        if not chosen:
            return
        rows = range(min(r for r, _ in chosen), max(r for r, _ in chosen) + 1)
        columns = range(min(c for _, c in chosen), max(c for _, c in chosen) + 1)
        block = [[COLUMNS[c] for c in columns]] if headers else []
        block += [[self._cell_text(r, c) if (r, c) in chosen else "" for c in columns] for r in rows]
        QGuiApplication.clipboard().setText(to_text(block))

    def paste(self) -> None:
        """Excel's block from the clipboard into the rows from the top-left selected cell; Layer and Line are read
        only and skipped, a value that does not fit its column is refused by row and the rest still lands."""
        block = drop_header(from_text(QGuiApplication.clipboard().text()), COLUMNS)
        chosen = [(index.row(), index.column()) for index in self.table.selectedIndexes()]
        if not block or not chosen:
            return
        top, left = min(r for r, _ in chosen), min(c for _, c in chosen)
        cells, lost = targets(block, top, left, len(self.rows), len(COLUMNS), chosen)
        said, landed = [], 0
        for number, column, text in cells:
            row = self.rows[number]
            try:
                if column in (LAYER_C, LINE_C) or (column == FAR_C and row.kind in ALIGNED_KINDS):
                    continue  # read only, as when typed
                if column == KIND_C:
                    set_value(row, "kind", choice_of(text, KIND_WORDS))
                elif column == ENFORCE_C:
                    set_value(row, "enforce", flag_of(text))
                else:
                    set_value(row, FIELD_OF[column], text)
                landed += 1
            except ValueError as problem:
                said.append(f"{row.label}: {problem}")
        if lost:
            said.append(f"{lost} pasted value{'s' if lost != 1 else ''} fell past the table's last row or column.")
        self._draw()
        if said:
            more = f" (and {len(said) - 6} more)" if len(said) > 6 else ""
            self.words.setText(f"Pasted {landed} value{'s' if landed != 1 else ''}. " + " ".join(said[:6]) + more)
            self.words.show()

    def _words(self) -> None:
        said = row_problems(self.rows, self.dx, self.aligned, self.quadtree) + row_notes(self.rows, self.dx)
        text = " ".join(said[:6])
        self.words.setText(text)
        self.words.setVisible(bool(text))

    aligned = True
    quadtree = False

    def set_kind(self, aligned: bool, quadtree: bool) -> None:
        self.aligned, self.quadtree = aligned, quadtree
        self._words()

    def _flash(self, number: int, *_) -> None:
        if self.canvas is None or not 0 <= number < len(self.rows):
            return
        layer = QgsProject.instance().mapLayer(self.rows[number].layer)
        if layer is not None:
            self.canvas.flashFeatureIds(layer, [self.rows[number].fid])

    # The job.

    def problems(self) -> list[str]:
        return row_problems(self.rows, self.dx, self.aligned, self.quadtree)

    def job_lines(self, crs, finest: float, coarsest: float, default_rows: int) -> tuple[list[dict], list]:
        """The aligned lines for ``strips.lines`` and the refinement features for ``mesh.lines``, each line as its row
        asks; nothing for a row Not used or a found stream nobody edited."""
        from dataclasses import replace

        project = QgsProject.instance()
        by_key = {(row.layer, row.fid): row for row in self.rows if written(row)}
        lines: list[dict] = []
        refine: list = []
        for layer_id in self.layers:
            layer = project.mapLayer(layer_id)
            if layer is None or not any(key[0] == layer_id for key in by_key):
                continue
            for feature in layer_features(layer, crs, with_id=True):
                row = by_key.get((layer_id, feature.properties["fid"]))
                if row is None:
                    continue
                if row.kind in ALIGNED_KINDS:
                    lines.append(strip_line(row, feature.coordinates))
                elif row.kind == REFINE:
                    refine.append(replace(feature, properties=refine_line(row, finest, coarsest, default_rows)))
        return lines, refine


__all__ = ["COLUMNS", "OFF", "StreamTable"]
