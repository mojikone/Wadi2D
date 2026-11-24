# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Models bar at the top of the dock (W111): every model of the project, as HEC-RAS lists its plans. Pick one, or
make a New one, Duplicate the one shown, Rename it, Delete it from the project. Under it, where the next run of the
model shown goes: its folder and its layer group. Widgets and words only; :mod:`model_store` does the work."""

from __future__ import annotations

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from . import look

PICK_TIP = "The models of this QGIS project; the one shown is in the dock. Each keeps its own sections and runs."
NAME_TIP = "The name for New, Duplicate and Rename; left empty, New and Duplicate choose one"
NEW_TIP = "A new model with every section at its defaults; its runs go to a folder of its own"
DUPLICATE_TIP = "A copy of the model shown, to change one thing: its runs go to a folder of its own"
RENAME_TIP = "The model shown takes the name typed; its runs and its folder stay where they are"
DELETE_TIP = "The model shown leaves the project's list; its run folders and layers are not touched"
TARGET = "Its next run: folder {folder}, layer group “{group}”."
NO_TARGET = "Its next run: choose the output folder in Run first."


class ModelsBar(QWidget):
    def __init__(self) -> None:
        super().__init__()
        column = QVBoxLayout(self)
        column.setContentsMargins(look.PAD, look.GAP, look.PAD, 0)
        column.setSpacing(2)
        row = QHBoxLayout()
        self.pick = QComboBox()
        self.pick.setToolTip(PICK_TIP)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Model name")
        self.name.setToolTip(NAME_TIP)
        self.new_button = QPushButton("New")
        self.duplicate_button = QPushButton("Duplicate")
        self.rename_button = QPushButton("Rename")
        self.delete_button = QPushButton("Delete")
        for button, tip in (
            (self.new_button, NEW_TIP), (self.duplicate_button, DUPLICATE_TIP),
            (self.rename_button, RENAME_TIP), (self.delete_button, DELETE_TIP),
        ):  # fmt: skip
            button.setToolTip(tip)
        label = QLabel("Model")
        row.addWidget(label)
        row.addWidget(self.pick, 2)
        row.addWidget(self.name, 1)
        column.addLayout(row)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        for button in (self.new_button, self.duplicate_button, self.rename_button, self.delete_button):
            buttons.addWidget(button)
        column.addLayout(buttons)
        self.target = QLabel(NO_TARGET)
        self.target.setWordWrap(True)
        self.target.setTextInteractionFlags(Qt.TextSelectableByMouse)
        column.addWidget(self.target)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.message.hide()
        column.addWidget(self.message)

    def show_models(self, names: list[str], current: str) -> None:
        """The models in the list, the current one shown; no signal on the way."""
        self.pick.blockSignals(True)
        self.pick.clear()
        for name in names:
            self.pick.addItem(name, name)
        self.pick.setCurrentIndex(max(self.pick.findData(current), 0))
        self.pick.blockSignals(False)
        self.delete_button.setEnabled(len(names) > 1)

    def show_target(self, folder: str, group: str) -> None:
        self.target.setText(TARGET.format(folder=folder, group=group) if folder else NO_TARGET)

    def say(self, text: str) -> None:
        self.message.setText(text)
        self.message.setVisible(bool(text))
