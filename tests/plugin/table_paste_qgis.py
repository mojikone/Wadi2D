# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""On QGIS's own Python: Excel's copy and paste on every table (his word of 2026-12-01). A two-column table with Add
row grows to the block; a table of cell widgets takes lists, numbers and ticks; a read-only cell is skipped; Ctrl+V
and Ctrl+C reach the table. Started by ``test_table_paste_qgis.py``; prints ``TABLE PASTE PASSED`` last."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugin"))

from qgis.core import QgsApplication

app = QgsApplication([], True)
app.initQgis()

from qgis.PyQt.QtCore import QEvent, Qt  # noqa: E402
from qgis.PyQt.QtGui import QGuiApplication, QKeyEvent  # noqa: E402
from qgis.PyQt.QtWidgets import (  # noqa: E402
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTableWidgetSelectionRange,
    QVBoxLayout,
    QWidget,
)
from wadi2d_qgis.sections.pair_table import PairTable  # noqa: E402
from wadi2d_qgis.table_keys import add_button_of, enable_all  # noqa: E402

clip = QGuiApplication.clipboard()


def ctrl(table, key):
    table.setFocus()
    for kind in (QEvent.ShortcutOverride, QEvent.KeyPress):
        QGuiApplication.sendEvent(table, QKeyEvent(kind, key, Qt.ControlModifier))


# Data tables' two columns: Ctrl+V of an Excel block grows the table through its own Add row
root = QWidget()
box = QVBoxLayout(root)
pairs = PairTable("Time", "Depth")
box.addWidget(pairs)
assert add_button_of(pairs.table) is pairs.add_button
changes = []
pairs.changed.connect(lambda: changes.append(1))
pairs.table.setRowCount(1)
pairs.table.setCurrentCell(0, 0)
clip.setText("0\t0\r\n15\t1,234.5\r\n30\t12%\r\n45\t100\r\n")
enable_all(root)
ctrl(pairs.table, Qt.Key_V)
assert pairs.rows() == [(0.0, 0.0), (15.0, 1234.5), (30.0, 12.0), (45.0, 100.0)], pairs.rows()
assert changes, "the table's own changed signal fires, as when typed"

# The Paste button with Excel's times, in the table's unit
clip.setText("Time\tDepth\r\n0:15\t1\r\n0:30\t2\r\n")
pairs.paste_all()
assert pairs.rows() == [(15.0, 1.0), (30.0, 2.0)], pairs.rows()

# A table of cell widgets and a read-only name column (rows from a layer: no growing)
host = QWidget()
table = QTableWidget(2, 4, host)
table.setHorizontalHeaderLabels(["Line", "Kind", "Value", "Momentum"])
for row in range(2):
    name = QTableWidgetItem(f"line {row + 1}")
    name.setFlags(name.flags() & ~Qt.ItemIsEditable)
    table.setItem(row, 0, name)
    kind = QComboBox()
    for key, words in (("normal", "Normal depth"), ("stage", "Stage"), ("flow", "Flow")):
        kind.addItem(words, key)
    table.setCellWidget(row, 1, kind)
    value = QDoubleSpinBox()
    value.setRange(0, 1e6)
    value.setDecimals(4)
    table.setCellWidget(row, 2, value)
    table.setCellWidget(row, 3, QCheckBox())
enable_all(host)
clip.setText("renamed\tStage\t1,250.5\tyes\r\nrenamed\tflow\t0.01\tno\r\n")
table.setRangeSelected(QTableWidgetSelectionRange(0, 0, 0, 0), True)
ctrl(table, Qt.Key_V)
assert table.item(0, 0).text() == "line 1", "a read-only cell is left as it was"
assert table.cellWidget(0, 1).currentData() == "stage" and table.cellWidget(1, 1).currentData() == "flow"
assert table.cellWidget(0, 2).value() == 1250.5 and table.cellWidget(1, 2).value() == 0.01
assert table.cellWidget(0, 3).isChecked() and not table.cellWidget(1, 3).isChecked()
assert table.rowCount() == 2, "rows from a layer are never added"

clip.setText("Weir")  # a word not in the list: refused by name, nothing else changes
table.clearSelection()
table.setRangeSelected(QTableWidgetSelectionRange(0, 1, 0, 1), True)
ctrl(table, Qt.Key_V)
assert table.cellWidget(0, 1).currentData() == "stage"

table.clearSelection()
table.setRangeSelected(QTableWidgetSelectionRange(0, 0, 1, 3), True)
ctrl(table, Qt.Key_C)
assert clip.text() == "line 1\tStage\t1250.5000\tyes\nline 2\tFlow\t0.0100\tno\n", repr(clip.text())

clip.setText("7")  # one value over a column of number boxes fills each
table.clearSelection()
table.setRangeSelected(QTableWidgetSelectionRange(0, 2, 1, 2), True)
ctrl(table, Qt.Key_V)
assert [table.cellWidget(r, 2).value() for r in range(2)] == [7.0, 7.0]
print("TABLE PASTE PASSED")
