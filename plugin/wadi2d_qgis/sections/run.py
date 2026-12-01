# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""8. Run: where the results go, estimate, run, stop, and what is happening now. The simulated time, the saved maps
and the engine choice moved to the Simulation section (W99)."""

from __future__ import annotations

from qgis.gui import QgsFileWidget
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import map_size, section_status, settings, style
from ..brief import tell
from ..job_builder import (
    DV_RASTER,
    PIXEL_M,
    PIXELS_ON,
    SMOOTH_ON,
    SMOOTH_TIP,
    STEP_LIMITER,
)
from ..map_size import AUTO_ACROSS, AUTO_PIXEL
from .common import Section

THRESHOLD_M = 0.1
"""His one depth threshold for the maps (W101), 0.1 m: the pixel maps, the hazard, the cell maps, the time slider and
the layers drawn in QGIS."""
THRESHOLD_UNSET = -0.001
THRESHOLD_UNSET_WORDS = "The engine's own floors"
"""A model from before the threshold: the job writes none, the engine keeps 0.05 m for depth, 0.1 m for the hazard, and
the cell maps every wet cell, as they did."""
THRESHOLD_TIP = (
    "Water shallower than this is left out of every map: pixel depth, speed, level and hazard, the cell maps, the time "
    "slider, and the depth layers QGIS draws. One value for the files and the screen"
)
AUTO, FINEST, CUSTOM = "automatic", "finest", "custom"
MAP_PIXEL_CHOICES = (("Automatic (up to 2 m, by the rule)", AUTO), ("Finest terrain", FINEST), ("Custom (m)", CUSTOM))
"""His word of 2026-11-24 (W112): a plain choice where the box read 0.00 and he could not tell it meant the terrain's
own pixel, 0.5 m on Block 2: 9.1 G pixels a raster. The job keeps its values: -1 (no pixel_m) automatic, 0 finest."""
AUTOMATIC_M, FINEST_M = -1.0, 0.0
CUSTOM_M = 2.0
"""The custom pixel offered first: the automatic rule's coarsest."""
MAP_PIXEL_TIP = (
    "The pixel of the depth, speed, level and hazard rasters of record. Automatic: the coarsest pixel up to 2 m that "
    "divides the cell and gives it 8 pixels across (2 m on 20 m cells over a 0.5 m terrain). Finest terrain: the "
    "terrain's own pixel, 16 times the pixels of 2 m at 0.5 m. Custom: a multiple of the terrain's pixel"
)
WINDOW_WORDS = "Map a window at the terrain's finest resolution"
"""His item 7 (W101): named for the terrain's own pixel, which differs between projects; the tooltip gives it."""
COLOURS = {"info": "#444444", "note": "#a06000", "good": "#1a7a30", "bad": "#b00020"}
BACKGROUNDS = (("Hillshade of the DEM", "hillshade"), ("Satellite (needs internet; check the licence)", "satellite"))


class RunSection(Section):
    heading = "8. Run"
    key = "run"
    state_skip = ("duration", "maps", "backend", "map_pixel_choice", "map_pixel_custom")
    """The Simulation section's widgets, which older dock checks reach from here. The depth threshold is the model's
    since W101 (it writes the maps' floors); before, the display cutoff was a QGIS setting alone. The map pixel is saved
    as the one number it always was (``map_pixel``); the choice and the custom box only show it (W112)."""

    def build(self) -> None:
        self.folder = QgsFileWidget()
        self.folder.setStorageMode(QgsFileWidget.GetDirectory)
        self.folder.setDialogTitle("Output folder")
        self.pixels = QCheckBox("Make pixel depth and hazard maps after the run")
        self.pixels.setChecked(True)
        self.smooth = QCheckBox("Smooth map polygons and depth picture (slower)")
        self.smooth.setChecked(False)
        self.smooth.setToolTip(SMOOTH_TIP)
        self._smooth_default = False
        self.pixels.toggled.connect(self._pixels_toggled)
        self._has_maps = True
        self.map_pixel_choice = QComboBox()  # W112: what the value means, in words
        for label, kind in MAP_PIXEL_CHOICES:
            self.map_pixel_choice.addItem(label, kind)
        self.map_pixel_custom = QDoubleSpinBox()
        self.map_pixel_custom.setDecimals(2)
        self.map_pixel_custom.setRange(0.01, 1000.0)
        self.map_pixel_custom.setValue(CUSTOM_M)
        self.map_pixel_custom.setSuffix(" m")
        self.map_pixel_custom.setToolTip("A multiple of the terrain's pixel; the engine refuses one that is not")
        self.map_pixel = QDoubleSpinBox()  # his item 7 (W101): the pixel of the maps of record, empty the rule
        self.map_pixel.setDecimals(2)
        self.map_pixel.setRange(-1.0, 1000.0)  # -1 is Automatic; 0 is the DEM's own pixel, as the engine reads it
        self.map_pixel.setSpecialValueText("Automatic")
        self.map_pixel.setValue(AUTOMATIC_M)
        self.map_pixel.setSuffix(" m")
        self.map_pixel.hide()  # the saved value: the choice above shows it and sets it (W112)
        self.size_note = self._text_label()  # W112: very large rasters, said before the run
        self.size_auto_button = QPushButton("Use the automatic pixel and run")
        self.size_keep_button = QPushButton("Run at this pixel")
        self.size_box = QWidget()
        size_rows = QVBoxLayout(self.size_box)
        size_rows.setContentsMargins(0, 0, 0, 0)
        size_buttons = QHBoxLayout()
        size_buttons.addWidget(self.size_auto_button)
        size_buttons.addWidget(self.size_keep_button)
        size_rows.addWidget(self.size_note)
        size_rows.addLayout(size_buttons)
        self.size_box.hide()
        self.size_auto_button.clicked.connect(self._size_take_automatic)
        self.size_keep_button.clicked.connect(self._size_keep)
        self._size_kept: float | None = None
        """The pixel he chose to keep after the warning, for the next press of Run alone."""
        self.map_pixel_choice.currentIndexChanged.connect(self._map_pixel_chosen)
        self.map_pixel_custom.valueChanged.connect(self._map_pixel_chosen)
        self.map_pixel.valueChanged.connect(self._map_pixel_shown)
        self._map_pixel_shown(self.map_pixel.value())
        self.dv_raster = QCheckBox("Depth x speed raster")
        self.dv_raster.setChecked(False)
        self.limiter = QCheckBox("Name the cell that sets the time step")
        self.limiter.setChecked(False)
        self._has_limiter = True
        self.on_running = lambda _running: None
        """Told when a run starts and ends: the dock passes it on to the Simulation section, whose maps and engine
        choices are held while a run is going, as they were when they sat here."""
        self.estimate_button = QPushButton("Estimate")
        self.run_button = QPushButton("Run")
        self.stop_button = QPushButton("Stop")
        self.stop_button.setEnabled(False)
        self.estimate_label = self._text_label()
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.status = self._text_label()
        self.message = self._text_label()
        self.open_button = QPushButton("Open results folder")
        self.open_button.hide()
        self.background = QComboBox()
        for label, value in BACKGROUNDS:
            self.background.addItem(label, value)
        self.cutoff = QDoubleSpinBox()  # his one depth threshold for the maps (W101): files and screen alike
        self.cutoff.setDecimals(3)
        self.cutoff.setSingleStep(0.01)
        self.cutoff.setRange(THRESHOLD_UNSET, style.DEPTH_CUTOFF_MAX_M)
        self.cutoff.setSpecialValueText(THRESHOLD_UNSET_WORDS)
        self.cutoff.setSuffix(" m")
        self.cutoff.setValue(THRESHOLD_M)
        self.cutoff.setToolTip(THRESHOLD_TIP)
        self.cutoff.valueChanged.connect(self._cutoff_changed)
        self._cutoff_changed(self.cutoff.value())
        self.map_title = QLineEdit()
        self.map_title.setPlaceholderText("The name of the run")
        self.map_button = QPushButton("Make map")
        self.map_button.setEnabled(False)
        self.map_button.setToolTip(
            "Three A3 sheets from the last finished run: setup, depth, hazard, as a PDF. A run that made no smooth "
            "polygons and depth picture has them made first, from its pixel rasters"
        )
        self.frames_button = QPushButton("Time slider")
        self.frames_button.setEnabled(False)
        self.frames_button.setToolTip("The saved frames of the last finished run as one layer that moves with the Temporal Controller")
        self.pixel_frames_button = QPushButton("Time slider at the pixel")
        self.pixel_frames_button.setEnabled(False)
        self.pixel_frames_button.setToolTip(
            "The saved frames of the last finished run drawn at the terrain pixel for what is on screen, as RAS Mapper "
            "draws them: nothing is written per frame"
        )
        self.window_button = QPushButton(WINDOW_WORDS)
        self.window_button.setEnabled(False)
        self.lines_button = QPushButton("Result lines")
        self.lines_button.setEnabled(False)
        self.lines_button.setToolTip("Hydrograph, depth and water surface on a line: upfront ones, or one drawn now over the saved frames")
        self.results_button = QPushButton("Results \N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK}")  # W101 item 6
        self.results_button.setEnabled(False)
        self.results_button.setToolTip(
            "The results page of the last finished run: its elements of record, runs compared, and the maps and tools"
        )
        self.workbook_button = QPushButton("Dam workbook...")
        self.workbook_button.setToolTip(
            "The dam-site Excel workbook from finished runs, one per return period: inflow, and outflow where a "
            "reservoir routes, at the dams and design lines you tick"
        )

        buttons = QWidget()
        row = QHBoxLayout(buttons)
        row.setContentsMargins(0, 0, 0, 0)
        for button in (self.estimate_button, self.run_button, self.stop_button):
            row.addWidget(button)
        self.form.addRow("Output folder", self.folder)
        self.form.addRow(self.pixels)
        pixel_row = QWidget()
        pixel_line = QHBoxLayout(pixel_row)
        pixel_line.setContentsMargins(0, 0, 0, 0)
        for widget in (self.map_pixel_choice, self.map_pixel_custom, self.map_pixel):
            pixel_line.addWidget(widget)
        self.form.addRow("Map pixel", pixel_row)
        self.form.addRow(self.dv_raster)
        self.form.addRow("Depth threshold for the maps", self.cutoff)
        self.form.addRow(self.smooth)
        self.form.addRow(self.limiter)
        self.form.addRow(buttons)
        self.form.addRow(self.size_box)
        self.form.addRow(self.estimate_label)
        self.form.addRow(self.bar)
        self.form.addRow(self.status)
        self.form.addRow(self.message)
        self.form.addRow(self.open_button)
        self.form.addRow("Map title", self.map_title)
        self.form.addRow("Map background", self.background)
        self.form.addRow(self.results_button)
        # Make map, the two time sliders, the window, Result lines and the workbook are laid out on the results page
        # (W101 item 6): ``tools`` names them for the dock, which moves them there
        self.tools = (
            self.map_button, self.frames_button, self.pixel_frames_button, self.window_button, self.lines_button,
            self.workbook_button,
        )  # fmt: skip

    @staticmethod
    def _text_label() -> QLabel:
        label = QLabel()
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        return label

    def apply_schema(self, schema) -> None:
        self.pixels.setChecked(bool(schema.default(PIXELS_ON, True)))
        self.pixels.setToolTip(schema.tip(PIXELS_ON))
        self.limiter.setToolTip(schema.tip(STEP_LIMITER))
        self._has_limiter = schema.has(STEP_LIMITER)  # an engine from before W85 would refuse the field
        self.limiter.setEnabled(self._has_limiter)
        self._smooth_default = bool(schema.default(SMOOTH_ON, False))
        self.smooth.setChecked(self._smooth_default)
        self.map_pixel.setToolTip(f"{schema.tip(PIXEL_M)}. Automatic leaves it to that rule; 0 is the DEM's own pixel")
        self.map_pixel_choice.setToolTip(MAP_PIXEL_TIP)
        self._auto_rule = (schema.default(AUTO_PIXEL, 2.0), schema.default(AUTO_ACROSS, 8))
        self.dv_raster.setToolTip(schema.tip(DV_RASTER))
        self.dv_raster.setChecked(bool(schema.default(DV_RASTER, False)))
        self._has_maps = schema.has(PIXEL_M) and schema.has(DV_RASTER)  # an engine before W100 would refuse them
        self._pixels_toggled(self.pixels.isChecked())

    def _pixels_toggled(self, on: bool) -> None:
        """The polygons and the picture are drawn from the pixel maps: none without them; nor a pixel or a raster."""
        self.smooth.setEnabled(on and self.pixels.isEnabled())
        for widget in (self.map_pixel, self.map_pixel_choice, self.map_pixel_custom, self.dv_raster):
            widget.setEnabled(on and self.pixels.isEnabled() and self._has_maps)

    # The map pixel (W112): one saved number, -1 automatic, 0 the terrain's finest, else metres; shown as a choice.

    def _map_pixel_chosen(self, *_args) -> None:
        kind = self.map_pixel_choice.currentData()
        self.map_pixel_custom.setVisible(kind == CUSTOM)
        value = {AUTO: AUTOMATIC_M, FINEST: FINEST_M}.get(kind, self.map_pixel_custom.value())
        if self.map_pixel.value() != value:
            self.map_pixel.setValue(value)

    def _map_pixel_shown(self, value: float) -> None:
        """The saved number, set by a restore, an imported job or a script, shown as the choice that means it."""
        kind = AUTO if value < 0.0 else FINEST if value == 0.0 else CUSTOM
        for widget in (self.map_pixel_choice, self.map_pixel_custom):
            widget.blockSignals(True)
        self.map_pixel_choice.setCurrentIndex(self.map_pixel_choice.findData(kind))
        if kind == CUSTOM:
            self.map_pixel_custom.setValue(value)
        for widget in (self.map_pixel_choice, self.map_pixel_custom):
            widget.blockSignals(False)
        self.map_pixel_custom.setVisible(kind == CUSTOM)
        self.size_box.hide()  # a warning about another pixel no longer holds

    # Very large rasters, said before the run (W112): the dock asks ``size_ok`` when Run is pressed.

    def size_ok(self, values: dict) -> bool:
        """Whether the run may start: True unless its map pixel makes very large rasters and he has not said to keep
        it; then the warning and its two answers are shown beside Run and False comes back."""
        if not values.get("pixels", True):
            return True
        coarsest, across = getattr(self, "_auto_rule", (2.0, 8))
        found = map_size.size_of(values, self.map_pixel.value(), coarsest, across)
        if found is None or not map_size.too_large(found) or self._size_kept == self.map_pixel.value():
            self.size_box.hide()
            self._size_kept = None  # one press of "Run at": the next run at that pixel is warned of again
            return True
        automatic = map_size.size_of(values, AUTOMATIC_M, coarsest, across)
        self.size_note.setText(map_size.warning_words(found, automatic))
        self.size_note.setStyleSheet(f"color: {COLOURS['note']};")
        self.size_keep_button.setText(f"Run at {map_size.metres(found.pixel_m)}")
        coarser = automatic is not None and automatic.pixel_m > found.pixel_m
        self.size_auto_button.setVisible(coarser)  # offered only where it makes the maps smaller
        if coarser:
            self.size_auto_button.setText(f"Use the automatic {map_size.metres(automatic.pixel_m)} and run")
        self.size_box.show()
        return False

    def _size_take_automatic(self) -> None:
        self.size_box.hide()
        self.map_pixel.setValue(AUTOMATIC_M)
        self.run_button.click()

    def _size_keep(self) -> None:
        self.size_box.hide()
        self._size_kept = self.map_pixel.value()
        self.run_button.click()

    def _cutoff_changed(self, value: float) -> None:
        """The layers drawn in QGIS take the threshold the files are written with; a model from before it keeps the
        display cutoff it had."""
        if value >= 0.0:
            settings.set_depth_cutoff(value)
            style.restyle_depth_layers()

    def chosen_smooth(self) -> bool | None:
        """Whether the run draws its polygons and depth picture, or None for the engine's own default."""
        wanted = self.smooth.isChecked() and self.pixels.isChecked()
        return wanted if wanted != self._smooth_default else None

    def standing(self, kind=None):
        return section_status.run(self.folder.filePath(), self.pixels.isChecked())

    def values(self, crs) -> dict:
        return {
            "output": self.folder.filePath(),
            "pixels": self.pixels.isChecked(),
            "smooth": self.chosen_smooth(),
            "step_limiter": self.limiter.isChecked() and self._has_limiter,
            "map_pixel": self.map_pixel.value() if self._has_maps and self.map_pixel.value() >= 0.0 else None,
            "dv_raster": self._has_maps and self.dv_raster.isChecked(),
            "map_threshold": self.cutoff.value() if self.cutoff.value() >= 0.0 else None,
        }

    def set_running(self, running: bool) -> None:
        self.run_button.setEnabled(not running)
        self.estimate_button.setEnabled(not running)
        self.folder.setEnabled(not running)
        self.stop_button.setEnabled(running)
        if running:
            self.frames_button.setEnabled(False)
            self.pixel_frames_button.setEnabled(False)
            self.lines_button.setEnabled(False)
            self.window_button.setEnabled(False)
        self.on_running(running)
        self.pixels.setEnabled(not running)
        self.smooth.setEnabled(not running and self.pixels.isChecked())
        for widget in (self.map_pixel, self.map_pixel_choice, self.map_pixel_custom, self.dv_raster):
            widget.setEnabled(not running and self.pixels.isChecked() and self._has_maps)
        self.limiter.setEnabled(not running and self._has_limiter)
        if running:
            self.map_button.setEnabled(False)
            self.bar.setValue(0)
            self.open_button.hide()

    def show_state(self, state) -> None:
        self.bar.setValue(state.percent)
        self.status.setText(state.status)

    def say(self, text: str, tone: str = "info") -> None:
        self.message.setStyleSheet(f"color: {COLOURS[tone]};")
        tell(self.message, text, tone)  # one line here, the whole text in the log (his word of 2026-12-01)
