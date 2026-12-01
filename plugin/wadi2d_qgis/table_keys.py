# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Copy and paste with Excel on every table of the dock (his word of 2026-12-01: "make all tables possible to directly
paste from excel").

:func:`enable_all` walks the dock once it is built and gives each table Ctrl+C, Ctrl+V and a right-click Copy and
Paste. A pasted value goes in as if typed: into the cell's own editor when the cell holds a widget (a list, a number
box, a tick, a file chooser), else as the cell's text, so the table's own check takes or refuses it exactly as it
would a typed value. A cell that cannot be typed into (a name from a layer, a result) is skipped. A table with an
"Add row" button beside it grows to take the whole block; one without keeps its rows (they come from a layer). One
value over a selection of many fills each. What could not go in is said in the QGIS message bar, and in full in the
Log Messages panel. The Mesh lines table keeps its own (:mod:`sections.stream_table`).
"""

from __future__ import annotations

from qgis.PyQt.QtCore import QEvent, QObject, Qt
from qgis.PyQt.QtGui import QGuiApplication, QKeySequence
from qgis.PyQt.QtWidgets import (
    QAbstractSpinBox,
    QAction,
    QCheckBox,
    QComboBox,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

from .table_clip import drop_header, flag_of, from_text, plain_number, targets, to_text

MARK = "wadi2d_clipboard"
"""A table already given its clipboard (the Mesh lines table has its own)."""
ADD_WORDS = "Add row"


class TableClip(QObject):
    """Ctrl+C and Ctrl+V on one table, and its right-click Copy and Paste."""

    def __init__(self, table: QTableWidget, add_button: QPushButton | None = None) -> None:
        super().__init__(table)
        self.table = table
        self.add_button = add_button
        table.setProperty(MARK, True)
        table.installEventFilter(self)
        if table.contextMenuPolicy() != Qt.ActionsContextMenu:
            table.setContextMenuPolicy(Qt.ActionsContextMenu)
        for words, act in (("Copy (Ctrl+C)", self.copy), ("Copy with headers", lambda: self.copy(True)),
                           ("Paste (Ctrl+V)", self.paste)):  # fmt: skip
            action = QAction(words, table)
            action.triggered.connect(lambda _=False, act=act: act())
            table.addAction(action)
        self.said: list[str] = []

    def eventFilter(self, _watched, event):  # Qt's name
        if event.type() in (QEvent.ShortcutOverride, QEvent.KeyPress):
            for keys, act in ((QKeySequence.Copy, self.copy), (QKeySequence.Paste, self.paste)):
                if event.matches(keys):
                    if event.type() == QEvent.KeyPress:
                        act()
                    event.accept()
                    return True
        return False

    # Copy

    def headers(self) -> list[str]:
        out = []
        for column in range(self.table.columnCount()):
            item = self.table.horizontalHeaderItem(column)
            out.append(" ".join((item.text() if item is not None else "").split()))
        return out

    def cell_text(self, row: int, column: int) -> str:
        widget = self.table.cellWidget(row, column)
        if isinstance(widget, QComboBox):
            return widget.currentText()
        if isinstance(widget, QAbstractSpinBox):
            return widget.text()
        if isinstance(widget, QCheckBox):
            return "yes" if widget.isChecked() else "no"
        if widget is not None and hasattr(widget, "filePath"):
            return widget.filePath()
        if isinstance(widget, QLineEdit):
            return widget.text()
        item = self.table.item(row, column)
        if item is None:
            return ""
        if item.flags() & Qt.ItemIsUserCheckable and not item.text():
            return "yes" if item.checkState() == Qt.Checked else "no"
        return item.text()

    def copy(self, headers: bool = False) -> None:
        chosen = {(index.row(), index.column()) for index in self.table.selectedIndexes()}
        if not chosen and self.table.currentRow() >= 0:
            chosen = {(self.table.currentRow(), self.table.currentColumn())}
        if not chosen:
            return
        rows = range(min(r for r, _ in chosen), max(r for r, _ in chosen) + 1)
        columns = range(min(c for _, c in chosen), max(c for _, c in chosen) + 1)
        names = self.headers()
        block = [[names[c] for c in columns]] if headers else []
        block += [[self.cell_text(r, c) if (r, c) in chosen else "" for c in columns] for r in rows]
        QGuiApplication.clipboard().setText(to_text(block))

    # Paste

    def paste(self) -> None:
        block = drop_header(from_text(QGuiApplication.clipboard().text()), self.headers())
        if not block:
            return
        chosen = [(index.row(), index.column()) for index in self.table.selectedIndexes()]
        if not chosen:
            start = (max(self.table.currentRow(), 0), max(self.table.currentColumn(), 0))
            chosen = [start]
        top, left = min(r for r, _ in chosen), min(c for _, c in chosen)
        if self.add_button is not None and not (len(block) == 1 and len(block[0]) == 1):
            short = top + len(block) - self.table.rowCount()
            for _ in range(max(0, short)):
                self.add_button.click()  # the table's own Add row: whatever it does for a new row, it does here
        cells, lost = targets(block, top, left, self.table.rowCount(), self.table.columnCount(), chosen)
        self.said, landed, skipped = [], 0, 0
        for row, column, text in cells:
            try:
                if self.put(row, column, text):
                    landed += 1
                else:
                    skipped += 1
            except ValueError as problem:
                self.said.append(f"row {row + 1}, {self.headers()[column] or f'column {column + 1}'}: {problem}")
        if lost:
            self.said.append(f"{lost} value{'s' if lost != 1 else ''} fell past the table's last row or column")
        if skipped:
            self.said.append(f"{skipped} cell{'s' if skipped != 1 else ''} that cannot be typed into were left as they were")
        if self.said:
            self._tell(landed)

    def put(self, row: int, column: int, text: str) -> bool:
        """``text`` into one cell as typing would put it; False for a cell nobody can type into."""
        widget = self.table.cellWidget(row, column)
        if widget is not None:
            if not widget.isEnabled():
                return False
            if isinstance(widget, QComboBox):
                said = " ".join(text.split()).lower()
                for n in range(widget.count()):
                    data = widget.itemData(n)
                    if said in (widget.itemText(n).lower(), str(data).lower() if data is not None else None):
                        widget.setCurrentIndex(n)
                        return True
                if widget.isEditable():
                    widget.setEditText(text)
                    return True
                raise ValueError(f"{text}: one of {', '.join(widget.itemText(n) for n in range(widget.count()))}")
            if isinstance(widget, QAbstractSpinBox):
                plain = plain_number(text)
                if plain == "":
                    return True
                widget.setValue(float(plain) if hasattr(widget, "decimals") else round(float(plain)))
                return True
            if isinstance(widget, QCheckBox):
                widget.setChecked(flag_of(text))
                return True
            if hasattr(widget, "setFilePath"):
                widget.setFilePath(text.strip())
                return True
            if isinstance(widget, QLineEdit):
                widget.setText(text)
                return True
            return False
        clock = getattr(self.table.parentWidget(), "clock", None)  # a pattern's unit for 0:15 (PairTable)
        item = self.table.item(row, column)
        if item is None:
            if not self.table.editTriggers():
                return False
            item = QTableWidgetItem("")
            self.table.setItem(row, column, item)  # then its text, so the table hears of it as of a typed value
            item.setText(plain_number(text, clock))
            return True
        flags = item.flags()
        if flags & Qt.ItemIsUserCheckable and not flags & Qt.ItemIsEditable:
            item.setCheckState(Qt.Checked if flag_of(text) else Qt.Unchecked)
            return True
        if not flags & Qt.ItemIsEditable or not flags & Qt.ItemIsEnabled:
            return False
        item.setText(plain_number(text, clock))
        return True

    def _tell(self, landed: int) -> None:
        from qgis.core import Qgis, QgsMessageLog

        from .brief import LOG_TAG

        head = f"Pasted {landed} value{'s' if landed != 1 else ''}; not all went in"
        whole = f"{head}: " + "; ".join(self.said) + "."
        QgsMessageLog.logMessage(whole, LOG_TAG, Qgis.Warning, notifyUser=False)
        try:
            from qgis.utils import iface

            iface.messageBar().pushWarning("Wadi2D", whole if len(whole) < 300 else f"{head}: see Log Messages, tab Wadi2D.")
        except Exception:  # no interface (tests): the log holds it
            pass


def add_button_of(table: QTableWidget) -> QPushButton | None:
    """The one "Add row" button in the widget that holds the table (a table with rows of its own); None when there is
    none, or more than one (a holder of several tables: which button grows which is not known)."""
    holder = table.parentWidget()
    if holder is None:
        return None
    found = [button for button in holder.findChildren(QPushButton) if button.text() == ADD_WORDS]
    tables = [t for t in holder.findChildren(QTableWidget)]
    return found[0] if len(found) == 1 and len(tables) == 1 else None


def enable(table: QTableWidget) -> TableClip | None:
    if table.property(MARK):
        return None
    return TableClip(table, add_button_of(table))


def enable_all(root) -> int:
    """Every table under ``root`` without a clipboard of its own; how many were given one."""
    count = 0
    for table in root.findChildren(QTableWidget):
        if enable(table) is not None:
            count += 1
    return count


__all__ = ["TableClip", "add_button_of", "enable", "enable_all"]
