# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""5. Structures: line layers for crests, walls, spillways, burn lines, embankments and channels, each with its fields;
where each dam's pool and any other pond stand when the run starts; breaches of named dam lines."""

from __future__ import annotations

from qgis.core import QgsMapLayerProxyModel, QgsWkbTypes
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtWidgets import QCheckBox, QFormLayout, QLabel, QPushButton, QWidget

from .. import section_status
from ..action_bar import ActionBar
from ..breach_rows import BreachRow
from ..dam_rows import START_EMPTY, DamRow, dam_problems
from ..job_builder import ELEVATED_KINDS, SPILLWAY_C, layer_features
from ..profile_table import EDGE_KINDS, ProfileStore, apply_levels, keyed
from ..shaped import SHAPED_KINDS
from ..suggest_lines import CRESTS, suggest_breaklines
from .breach_table import BreachTable
from .common import Section, field_combo, layer_combo
from .shaped_rows import ROWS, ProfileRow, ShapedRows, lines_of
from .start_water import StartWater

NAME_FIELDS = ("name", "Name", "NAME")
"""A field that names a structure; a crest line's name names its reservoir in a generated basin."""
RELATED = {
    "crest_line": ("Crest lines", {"crest_z": "Crest elevation field"}),
    "wall": ("Walls", {}),
    "spillway": (
        "Spillways",
        {"crest_z": "Crest elevation field", "coefficient": "C field", "length": "Length field"},
    ),
    "burn_line": ("Burn lines", {"crest_z": "Invert elevation field"}),
}


class StructuresSection(Section):
    heading = "5. Structures (optional)"
    start_collapsed = True
    key = "structures"
    state_rows = (("start_water", DamRow, "fill"), ("breaches", BreachRow, "fill"))
    edit_requested = pyqtSignal(str)
    """The profile editor is wanted for this kind."""

    def build(self) -> None:
        self.layers = {}
        self.fields = {}
        self.profiles = ProfileStore()
        self.profile_rows = {}
        for kind, (label, wanted) in RELATED.items():
            picker = layer_combo(QgsMapLayerProxyModel.LineLayer, "None")
            self.layers[kind] = picker
            self.form.addRow(label, picker)
            rows = QWidget()
            rows.hide()
            sub = QFormLayout(rows)
            sub.setContentsMargins(0, 0, 0, 0)
            self.fields[kind] = {key: field_combo(picker) for key in wanted}
            for key, text in wanted.items():
                sub.addRow(text, self.fields[kind][key])
            if kind in EDGE_KINDS:
                self.profile_rows[kind] = ProfileRow(kind, picker, self.profiles)
                sub.addRow("Elevations along the line", self.profile_rows[kind])
            self.form.addRow(rows)
            picker.layerChanged.connect(lambda layer, box=rows: box.setVisible(layer is not None))
        self.shaped = {}
        for kind in SHAPED_KINDS:
            picker = layer_combo(QgsMapLayerProxyModel.LineLayer, "None")
            self.layers[kind] = picker
            self.form.addRow(ROWS[kind][0], picker)
            self.shaped[kind] = ShapedRows(kind, picker, self.profiles)
            self.fields[kind] = self.shaped[kind].fields
            self.profile_rows[kind] = self.shaped[kind].profile_row
            self.form.addRow(self.shaped[kind])
        for kind, row in self.profile_rows.items():
            row.button.clicked.connect(lambda _checked=False, name=kind: self.edit_requested.emit(name))
        self.start_water = StartWater(self.layers)
        self.form.addRow(self.start_water)
        self.breaches = BreachTable(lambda: [row.name for row in self.start_water.rows])
        for picker in self.start_water.pickers.values():
            picker.layerChanged.connect(self.breaches.fill)
        self.form.addRow(self.breaches)
        self.terrain_map = QCheckBox("Write the modified terrain with the run")
        self.crests_button = QPushButton("Find crests (roads, dykes, dams)")  # from Suggest, on its own (2026-12-01)
        self.crests_button.setToolTip(
            "Raised lines of the ground by the top-hat, each with its kind; along the streams chosen in Mesh for the dams. "
            "Delete what is wrong, then choose the layer as Crest lines above. On Block 2 about 3 minutes"
        )
        self.crests_busy = ActionBar(self.crests_button)
        self.crests_words = QLabel("")
        self.crests_words.setWordWrap(True)
        self.crests_words.hide()
        self.form.addRow(self.crests_button)
        self.form.addRow(self.crests_busy)
        self.form.addRow(self.crests_words)
        self.crests_button.clicked.connect(
            lambda: suggest_breaklines(self, CRESTS, self.crests_busy, self.crests_words)
        )
        self.preview_button = QPushButton("Preview terrain")
        self.profile_button = QPushButton("Sections and long profile...")
        self.profile_button.hide()
        self.preview_label = QLabel()
        self.preview_label.setWordWrap(True)
        self.preview_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.form.addRow(self.terrain_map)
        self.form.addRow(self.preview_button)
        self.form.addRow(self.profile_button)
        self.form.addRow(self.preview_label)

    def apply_schema(self, schema) -> None:
        tip = schema.tip(SPILLWAY_C)
        self.fields["spillway"]["coefficient"].setToolTip(tip)
        for rows in self.shaped.values():
            rows.apply_schema(schema)
        self.start_water.apply_schema(schema)
        self.breaches.apply_schema(schema)

    def standing(self, kind=None):
        chosen, no_elevation = {}, []
        for name, picker in self.layers.items():
            layer = picker.currentLayer()
            if layer is None:
                continue
            label = RELATED[name][0] if name in RELATED else ROWS[name][0]
            chosen[label] = layer.name()
            if name not in ELEVATED_KINDS or QgsWkbTypes.hasZ(layer.wkbType()):
                continue
            if not self.fields[name]["crest_z"].currentField() and not self.profiles.count(layer, name):
                no_elevation.append(label)
        rows = self.start_water.rows
        set_dams = sum(1 for row in rows if row.start != START_EMPTY)
        return section_status.structures(chosen, no_elevation, dam_problems(rows), set_dams, len(self.breaches.rows))

    def values(self, crs) -> dict:
        structures = {}
        for kind, picker in self.layers.items():
            layer = picker.currentLayer()
            if layer is None:
                continue
            if kind in self.shaped:
                structures[kind] = self.shaped[kind].features(crs)
                continue
            structures[kind] = [
                apply_levels(feature, self.profiles.table(layer, kind, key)) for key, _fid, feature in self._parts(kind, crs)
            ]
        return {
            "structures": structures,
            "terrain_map": self.terrain_map.isChecked(),
            **self.start_water.values(crs),
            **self.breaches.values(),
        }

    def _parts(self, kind: str, crs) -> list:
        layer = self.layers[kind].currentLayer()
        chosen = {key: combo.currentField() for key, combo in self.fields[kind].items()}
        name = next((f for f in NAME_FIELDS if f in layer.fields().names()), None)
        if name:  # a crest line's name names the reservoir of a generated basin
            chosen["name"] = name
        if "delineate" in layer.fields().names():  # a line's own tick for the basin's delineation (W73)
            chosen["delineate"] = "delineate"
        return keyed(layer_features(layer, crs, chosen, with_id=True))

    def lines(self, kind: str, crs) -> list:
        """The lines of one kind for the profile editor."""
        return self.shaped[kind].lines(crs) if kind in self.shaped else lines_of(kind, self._parts(kind, crs))

    def refresh_profiles(self) -> None:
        for row in self.profile_rows.values():
            row.refresh()
