# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The one dock: seven sections, top to bottom, and the wiring between them and the engine."""

from __future__ import annotations

import json
import shutil
import tempfile
import traceback
from pathlib import Path

from qgis.core import Qgis, QgsMessageLog, QgsProject
from qgis.gui import QgsDockWidget
from qgis.PyQt.QtCore import Qt, QTimer, QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import look, settings
from .basin_layers import load_basin_layers
from .basin_point_rows import snapped_rows, snapped_words
from .basin_points import BasinPointsLinks, show_snapped
from .brief import full_text, tell
from .check_layers import clear_terrain_checks, load_terrain_checks
from .cn_holes import check_job
from .domain_links import DomainLinks
from .edge_layers import clear_edge_checks, load_edge_checks
from .engine_process import DrawingRun, EngineQuery, EngineRun, StudyRun
from .gauge_rows import joined_gauges
from .inflow_points import InflowPointLinks
from .job_builder import (
    LayerError,
    SchemaView,
    basin_job,
    build_job,
    hms_import_args,
    merge_hms,
    merge_notes,
    mesh_values,
    notes,
    problems,
    snap_dx,
    write_geojson,
    write_job,
)
from .layer_groups import SLOT_BASIN, clear_slot, find_run_results, model_name
from .live_layer import LiveLayer, load_maps, mark_cell, remove_marker, show_built_mesh
from .map_sheets import build_book, export_pdf, sheets_file
from .mesh_kinds import built_words
from .model_bar import ModelBar
from .model_store import ModelLinks, project_folder
from .models_bar import ModelsBar
from .muskingum_query import MuskingumLinks
from .network_layers import load_network
from .package_links import PackageLinks
from .portable import outside_words, to_portable
from .preview import TerrainPreview, zoom_to
from .profile_editor import ProfileEditor
from .profile_view import ProfileDialog
from .progress import run_is_live, stop_words
from .protocol import (
    BASIN_DIR,
    COMPOSITE_DIR,
    EXIT_STOPPED,
    FRAMES_TIMEOUT_S,
    POUR_POINTS_FILE,
    STUDY_TABLE,
    basin_args,
    engine_error_text,
    estimate_text,
    exit_message,
    has_drawings,
    is_lumped_run,
    mesh_args,
    next_run_dir,
    next_study_dir,
    parse_basin,
    parse_estimate,
    parse_mesh,
    run_args,
)
from .rain_query import StormLinks
from .result_layers import has_products, load_cell_grid, load_drawings, load_products, load_strip_mesh
from .result_lines import ResultLinesPanel
from .results_links import ResultsLinks
from .results_page import ResultsPage
from .run_folders import cache_folder
from .section_card import SectionCard
from .sections.basin_rows import basin_problems
from .sections.boundaries import BoundariesSection
from .sections.gauges import GaugesSection
from .sections.hydrology import HydrologySection
from .sections.mesh import MeshSection
from .sections.points import PointsSection
from .sections.reduction import AreaReductionSection
from .sections.run import RunSection
from .sections.simulation import SimulationSection
from .sections.storm import StormSection
from .sections.structures import StructuresSection
from .sections.study import StudySection
from .sections.tables import DataTablesSection
from .sections.terrain import TerrainSection
from .start_page import ModelHeader, StartPage
from .status_bars import Footer, StepStrip
from .status_links import StatusLinks
from .storm_rows import rain_args, rain_reply
from .structures_query import StructuresLinks
from .study_rows import (
    ARF_STEP,
    arf_step_areas,
    arf_step_text,
    form_problems,
    read_study,
    study_areas,
    study_job,
    study_notes,
    study_problems,
)
from .table_keys import enable_all
from .time_layer import has_frames, has_results, load_frames
from .type_links import TypeLinks
from .window_links import WindowLinks
from .window_rows import tip_text

LOG_TAG = "Wadi2D"
LUMPED_RUN_NOTE = (
    "A run of the lumped network alone, the HMS way: no grid, so no maps and no time slider. Its catchments, reaches "
    "and junctions are on the map with their peaks; Result lines, or a right-click on one, shows its hydrograph."
)
HMS_JOB = "hms_import.json"
SCHEMA_FAILED = (
    "These sections could not take the engine's settings, so their fields may hold old defaults and bounds: "
    "{sections}. The other sections are in order; the Wadi2D log panel has the detail."
)

FIRST_START_NOTE = "The first estimate can take a minute while the engine starts."
DRAWING_NOTE = (
    "This run has no smooth polygons and depth picture yet: the sheets are drawn from them, so the engine makes "
    "them now from the run's pixel rasters. The map follows. Tick them in the Run section to have them with a run."
)
FRAMES_NOTE = (
    "Use the Temporal Controller to step through the flood. These are cells; the pixel rasters stay the numbers of record. "
    "The date on the slider is a stand-in: 1 January 2000, 00:00, is the start of the run."
)


SLIDER_POLL_MS = 250


def slider_note(ready: dict) -> str:
    """What the dock says once the layer is in, from what the drawing process said it can do."""
    every = ready["frames_s"][1] - ready["frames_s"][0] if len(ready["frames_s"]) > 1 else 0.0
    if ready["detail"] == "pixel":
        how = (
            f"Drawn at the terrain pixel ({ready['pixel_m']:g} m) where a {ready['dx']:g} m cell is at least "
            f"{ready['cell_pixels']:g} screen pixels wide; further out each cell is drawn by its own value."
        )
    else:
        how = "Drawn one value a cell."
    note = f" {ready['note']}" if ready.get("note") else ""
    return (
        f"Use the Temporal Controller to step through the flood: {len(ready['frames_s'])} saved maps, about every "
        f"{every / 60.0:g} min; each step shows the last saved map at or before its time. {how}{note} "
        "Identify reads depth, speed and class at the terrain pixel. The pixel rasters stay the numbers of record. "
        "The date on the slider is a stand-in: 1 January 2000, 00:00, is the start of the run."
    )


class Wadi2DDock(QgsDockWidget):
    def __init__(self, iface, parent=None) -> None:
        super().__init__("Wadi2D", parent)
        self.setObjectName("Wadi2DDock")
        self.iface = iface
        self.schema: SchemaView | None = None
        self.run: EngineRun | None = None
        self.live = LiveLayer()
        self.marker = None
        self.results_dir: Path | None = None
        self._crs = ""
        self._query: EngineQuery | None = None
        self._schema_query: EngineQuery | None = None
        self._rain_query: EngineQuery | None = None
        self._scratch: str | None = None
        self._mesh_layer: str | None = None
        self._mesh_folder: str | None = None
        self._mesh_folder_next = ""
        self._book = None
        self.line_panel: ResultLinesPanel | None = None
        self.drawing: DrawingRun | None = None
        self._open_shown = False

        self.terrain = TerrainSection(iface.mapCanvas())
        self.mesh = MeshSection(iface.mapCanvas())
        self.hydrology = HydrologySection()
        self.storm = StormSection()
        self.hydrology.rain, self.hydrology.hours = self.storm.rain, self.storm.hours  # older dock checks reach them here
        self.tables = DataTablesSection()  # named patterns and area-reduction curves (W101)
        self.reduction = AreaReductionSection()  # the lumped and the 2D part of the area reduction (W101)
        self.structures = StructuresSection()
        self.boundaries = BoundariesSection()
        self.points = PointsSection()
        self.gauges = GaugesSection(iface.mapCanvas())
        self.simulation = SimulationSection()  # when, how long, the steps, the saved maps, the engine (W99 step 4)
        self.storm.set_start_field(self.simulation.start)  # the run's one start, which these two read
        self.gauges.set_start_field(self.simulation.start)
        self.panel = RunSection()
        # the simulated time, the saved maps and the engine choice moved to Simulation: older dock checks reach them here
        self.panel.duration, self.panel.maps, self.panel.backend = (
            self.simulation.duration, self.simulation.maps, self.simulation.backend,
        )  # fmt: skip
        self.panel.chosen_backend = self.simulation.chosen_backend
        self.panel.on_running = self._running
        self.study = StudySection()
        self.study_run: StudyRun | None = None
        self._study_dir: Path | None = None
        self.sections = (
            self.terrain, self.mesh, self.hydrology, self.tables, self.storm, self.reduction, self.structures,
            self.boundaries, self.points, self.gauges, self.simulation, self.panel, self.study,
        )  # fmt: skip

        self.engine_label = QLabel("Looking for the engine...")
        self.engine_label.setWordWrap(True)
        self.engine_button = QPushButton("Engine...")
        top = QHBoxLayout()
        top.setContentsMargins(look.PAD, look.GAP, look.PAD, 0)
        top.addWidget(self.engine_label, 1)
        top.addWidget(self.engine_button)
        self.model_bar = ModelBar()
        self.models_bar = ModelsBar()  # every model of the project, picked at the top of the dock (W111)
        dark = look.is_dark(self.palette())  # a dark QGIS theme takes the palette's dark counterpart
        self.cards = {section.key: SectionCard(section) for section in self.sections}  # each section in a card (W99)
        body = QWidget()
        body.setObjectName(look.BODY)
        body.setAttribute(Qt.WA_StyledBackground, True)
        column = QVBoxLayout(body)
        column.setContentsMargins(look.BODY_MARGIN, look.GAP, look.BODY_MARGIN, look.GAP)  # with the card's own edge, the side margin the sections had
        column.setSpacing(look.GAP)
        column.addWidget(self.model_bar)
        for section in self.sections:
            column.addWidget(self.cards[section.key])
        column.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(body)
        self.scroll = scroll
        # Two pages (W99): the model types to choose from, and the model: its header and the step strip over the
        # sections, the footer under them.
        self.start_page = StartPage()
        self.header = ModelHeader(dark)
        self.strip = StepStrip()
        self.footer = Footer()
        start_scroll = QScrollArea()
        start_scroll.setWidgetResizable(True)
        start_scroll.setFrameShape(QFrame.NoFrame)
        start_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # the cards wrap their words: no sideways scroll
        start_scroll.setWidget(self.start_page)
        model_page = QWidget()
        model_column = QVBoxLayout(model_page)
        model_column.setContentsMargins(0, 0, 0, 0)
        model_column.setSpacing(0)
        model_column.addWidget(self.header)
        model_column.addWidget(self.strip)
        model_column.addWidget(scroll, 1)
        model_column.addWidget(self.footer)
        self.results_page = ResultsPage()  # W101 item 6: a finished run's elements, runs compared, maps and tools
        for button in self.panel.tools:
            self.results_page.tools.addWidget(button)
        self.pages = QStackedWidget()
        self.pages.addWidget(start_scroll)
        self.pages.addWidget(model_page)
        self.pages.addWidget(self.results_page)
        frame = QWidget()
        frame.setObjectName(look.FRAME)
        frame.setAttribute(Qt.WA_StyledBackground, True)
        frame_column = QVBoxLayout(frame)
        frame_column.setContentsMargins(0, 0, 0, 0)
        frame_column.addLayout(top)
        frame_column.addWidget(self.models_bar)
        frame_column.addWidget(self.pages, 1)
        frame.setStyleSheet(look.sheet(dark))  # matched by the frame's own object names: the sections keep the QGIS theme
        self.setWidget(frame)

        self.engine_button.clicked.connect(self.open_settings)
        self.hydrology.hms_changed.connect(self.storm.hms_changed)
        self.hydrology.hms_changed.connect(self.reduction.set_hms)
        self.storm.source_changed.connect(self.reduction.set_source)
        self.tables.tables_changed.connect(self._tables_changed)
        self.reduction.set_source(self.storm.kind.currentData())
        self.hydrology.basin.generate_requested.connect(self.generate_basin)
        self.basin_points = BasinPointsLinks(self)  # the Basin points layer and its clicks (W73)
        self.inflow_points = InflowPointLinks(self)  # the point inflows table's clicks (W103)
        self.last_point_clicks = InflowPointLinks(self, self.hydrology.last_points)  # the last points' (W105)
        self._basin_query: EngineQuery | None = None
        self._basin_model = model_name(None)
        self.storm.rain_file_changed.connect(self.read_rain_file)
        self.storm_links = StormLinks(self)  # Preview rain and the Storm section's summaries (W65)
        self.structures_links = StructuresLinks(self)  # an HMS basin's reservoirs, read only (W75)
        self.muskingum_links = MuskingumLinks(self)  # the reach table's Propose K and X (W89)
        self.panel.estimate_button.clicked.connect(self.estimate)
        self.mesh.preview_button.clicked.connect(self.preview_mesh)
        self.mesh.dx.valueChanged.connect(self._finest_changed)
        self.terrain.dem.layerChanged.connect(self._finest_changed)
        self.panel.run_button.clicked.connect(self.start_run)
        self.panel.stop_button.clicked.connect(self.stop_run)
        self.panel.open_button.clicked.connect(self.open_results)
        self.panel.map_button.clicked.connect(self.make_map)
        self.panel.frames_button.clicked.connect(self.time_slider)
        self.panel.pixel_frames_button.clicked.connect(self.pixel_slider)
        self._slider_client = None
        self._slider_timer = QTimer(self)
        self._slider_timer.timeout.connect(self._slider_poll)
        self.panel.lines_button.clicked.connect(lambda: self.result_lines())
        self.panel.workbook_button.clicked.connect(self.dam_workbook)
        self.workbook_dialog = None
        self.study.start_button.clicked.connect(self.start_study)
        self.study.stop_button.clicked.connect(self.stop_study)
        self.study.open_button.clicked.connect(self.open_study)
        self.study.lines_button.clicked.connect(self.study_lines)
        self.study.context = self._study_context
        self.panel.folder.fileChanged.connect(self._folder_chosen)
        self.preview = TerrainPreview(iface.mapCanvas(), self)
        self.preview.finished.connect(self._previewed)
        self.structures.preview_button.clicked.connect(self.preview_terrain)
        self.structures.profile_button.clicked.connect(self.show_profile)
        self.editor: ProfileEditor | None = None
        self.structures.edit_requested.connect(self.edit_profile)
        self.model = ModelLinks(self)  # the model saved with the project, in each run folder, as scenarios (W99)
        self.panel.folder.fileChanged.connect(lambda text: None if text else self.model.fill_default_folder())
        self.types = TypeLinks(self)  # the model type: the start page, the sections shown, the type in the job (W99)
        enable_all(self)  # Excel's copy and paste on every table (his word of 2026-12-01)
        self.status_links = StatusLinks(self)  # each section's status on its card, the strip and the footer (W99)
        self.window_links = WindowLinks(self)  # a window of a finished run at the DEM's pixel (W101, his item 7)
        self.domain_links = DomainLinks(self)  # Terrain's domain from a rough outline (W101 item 5)
        self.results_links = ResultsLinks(self)  # the results page (W101 item 6)
        self.package_links = PackageLinks(self)  # Package project, in the Model box (W111)

        self.load_engine()
        self.attach_if_live(settings.last_run())

    # The engine: defaults come from its schema, and nothing runs without them.

    def load_engine(self) -> None:
        self._set_ready(False)
        self.engine_label.setText("Looking for the engine...")
        self._schema_query = EngineQuery(settings.engine_text(), self)
        self._schema_query.done.connect(self._schema_read)
        self._schema_query.start(["schema"])

    def _schema_read(self, code: int, out: str, err: str) -> None:
        try:
            schema = SchemaView(json.loads(out))
        except ValueError:
            schema = None
        if code != 0 or schema is None:
            self.engine_label.setText("Engine not found. Run install_wadi2d.bat from the release, or press Engine... to set its path.")
            QgsMessageLog.logMessage(f"wadi2d schema: exit {code}. {err}", LOG_TAG, Qgis.Warning)
            return
        held = self.model.collect() if self.model.ready else None  # a second answer (Engine...) resets every field
        self.schema = schema
        failed = []
        for section in self.sections:
            try:
                section.apply_schema(schema)
            except Exception as problem:  # one section's error must not stop the dock halfway, with no word
                failed.append(f"{section.heading} ({type(problem).__name__}: {problem})")
                QgsMessageLog.logMessage(f"{section.heading}: {traceback.format_exc()}", LOG_TAG, Qgis.Critical)
        self.types.apply_schema(schema)
        self._finest_changed()
        self.engine_label.setText(f"Engine ready. {SCHEMA_FAILED.format(sections='; '.join(failed))}" if failed else "Engine ready.")
        self._set_ready(True)
        if held is None:
            self.model.start()
        else:
            self.model.apply(held)

    # The saved model (W99): what the dock itself adds to the sections' states, and what follows a refill.

    def model_parts(self) -> dict:
        return self.types.parts()

    def fresh_parts(self) -> dict:
        return self.types.fresh()

    def set_model_parts(self, doc: dict) -> None:
        self.types.set_parts(doc)

    def model_applied(self, job_type: str | None = None, infer: bool = False) -> None:
        self._finest_changed()
        self.types.restored(job_type, infer)
        self.status_links.refresh()

    def show_run(self, folder: str) -> None:
        """A finished run opened into the dock: its results are the ones Make map and the sliders work on."""
        self._folder_chosen(folder)

    def _finest_changed(self, *_) -> None:
        """The mesh's finest cell is the Terrain section's, snapped as the job will snap it."""
        dem = self.terrain.dem_layer()
        pixel = dem.rasterUnitsPerPixelX() if dem is not None else 0.0
        if pixel:
            self.mesh.dx.setSingleStep(pixel)  # the cell size steps by the DEM pixel, as it did under Terrain
        self.mesh.set_finest(snap_dx(self.mesh.dx.value(), pixel))
        self.panel.window_button.setToolTip(tip_text(pixel or None))

    def _set_ready(self, ready: bool) -> None:
        idle = self.run is None and self.study_run is None and self.drawing is None
        self.panel.run_button.setEnabled(ready and idle)
        self.panel.estimate_button.setEnabled(ready and idle)
        self.mesh.preview_button.setEnabled(ready and idle)  # Build mesh, on every kind (W101 item 4)
        self.study.start_button.setEnabled(ready and idle)

    def open_settings(self) -> None:
        dialog = settings.EngineDialog(self)
        if dialog.exec_():
            self.load_engine()

    # What a rain file holds, from the engine: QGIS does not load a second HDF5 library.

    def read_rain_file(self) -> None:
        if self._rain_query is not None:
            self._rain_query.done.disconnect(self._rain_read)  # an older answer must not overwrite this one
        self._rain_query = EngineQuery(settings.engine_text(), self)
        self._rain_query.done.connect(self._rain_read)
        self._rain_query.start(rain_args(self.storm.grid_values()))

    def _rain_read(self, code: int, out: str, err: str) -> None:
        try:
            if code != 0:
                raise ValueError(engine_error_text(err))
            self.storm.show_rain(rain_reply(out))
        except ValueError as problem:
            self.storm.show_rain_problem(f"The rain file could not be read. {problem}")

    # From the widgets to a job.

    def raw_values(self) -> dict:
        """What the sections hold, before the model type has its say."""
        dem = self.terrain.dem_layer()
        if dem is None:
            return {}
        crs = dem.crs()
        values: dict = {}
        for section in self.sections:
            values.update(section.values(crs))
        return joined_gauges(values)  # the Storm section's rain gauges and 7b's flow and level gauges, one table (W77)

    def _collect(self) -> dict:
        return self.types.values(self.raw_values())  # the type's own values laid over the dock's (W99)

    def _tables_changed(self) -> None:
        """Data tables changed: the patterns and curves the other sections choose by name follow (W101)."""
        store = self.tables.store
        self.storm.set_patterns(store["patterns"])
        self.reduction.set_curves(store["arf_curves"])

    def _checked_values(self, say=None, study: bool = False) -> dict | None:
        """``study``: the check before a depth-area study, whose 2D part reads the study's areas (W101)."""
        say = say or self.panel.say
        try:
            values = self._collect()
        except LayerError as error:
            say(str(error), "bad")
            return None
        if study:
            values["for_study"] = True
        found = problems(values)
        if found:
            say(" ".join(found), "bad")
            return None
        return values

    def _prepare(self, values: dict, out: Path, then, failed=None, say=None) -> None:
        """Write the job in ``out``, through ``hms-import`` for an HMS project, then call ``then(job_path)``.

        ``failed`` and ``say`` speak for the section that asked: Run's by default."""
        failed, say = failed or self._job_failed, say or self.panel.say
        job = build_job(values, out)
        hms = values.get("hms")
        if not hms:
            then(write_job(job, out))
            return
        imported = out / HMS_JOB
        out.mkdir(parents=True, exist_ok=True)

        def merged(code: int, _out: str, err: str) -> None:
            if code != 0:
                failed(f"The HMS project could not be read. {engine_error_text(err)}")
                return
            data = json.loads(imported.read_text(encoding="utf-8"))
            try:
                complete = merge_hms(job, data, hms)
            except ValueError as error:  # what the import lacks, in the dock's words
                failed(str(error))
                return
            for note in merge_notes(job, complete, data):
                say(note, "note")
            then(write_job(complete, out))

        self._query = EngineQuery(settings.engine_text(), self)
        self._query.done.connect(merged)
        self._query.start(hms_import_args(hms, imported))

    def _safely(self, values: dict, out: Path, then, failed=None, say=None) -> None:
        try:
            self._prepare(values, out, then, failed, say)
        except OSError as problem:
            (failed or self._job_failed)(f"The job could not be written: {problem}")

    def _job_failed(self, text: str) -> None:
        self.panel.set_running(False)
        self._set_ready(self.schema is not None)
        self.panel.estimate_label.clear()
        self.panel.status.clear()
        self.panel.say(text, "bad")
        self._drop_scratch()

    # Estimate.

    def estimate(self) -> None:
        values = self._checked_values()
        if values is None:
            return
        self.panel.estimate_label.setText("Estimating...")
        self.panel.status.setText(FIRST_START_NOTE)
        self.panel.estimate_button.setEnabled(False)
        self._scratch = tempfile.mkdtemp(prefix="wadi2d_estimate_")
        values["output"] = self._scratch
        self._safely(values, Path(self._scratch), self._run_dry)

    def _run_dry(self, job: Path) -> None:
        self._query = EngineQuery(settings.engine_text(), self)
        self._query.done.connect(self._estimated)
        self._query.start(run_args(job, self._scratch, dry_run=True))

    def _estimated(self, code: int, out: str, err: str) -> None:
        self.panel.status.clear()
        self.panel.estimate_button.setEnabled(self.schema is not None)
        estimate = parse_estimate(out) if code == 0 else None
        if estimate is None:
            self.panel.estimate_label.setText(f"{exit_message(code)} {engine_error_text(err)}")
        else:
            self.panel.estimate_label.setText(estimate_text(estimate))
        self._drop_scratch()

    # Build mesh: the cells a run would step, before any run, on every kind of mesh (W101 item 4).

    def preview_mesh(self) -> None:
        say = lambda text, _tone="": tell(self.mesh.summary, text)  # noqa: E731 - the Mesh section speaks for itself
        try:  # the mesh's own check: rain, run times and the like shape no cell (his word, 2026-12-01)
            values, found = mesh_values(self._collect())
        except LayerError as error:
            say(str(error))
            return
        if found:
            say(" ".join(found))
            return
        self.mesh.preview_busy.begin()  # the bar beside the button, the stage and its percentage (W109)
        tell(self.mesh.summary, "Building the mesh: reading the ground and the streams...")
        chosen = self.panel.folder.filePath()
        self._scratch = tempfile.mkdtemp(prefix="wadi2d_estimate_")
        values["output"] = self._scratch
        self._safely(values, Path(self._scratch), lambda job: self._run_mesh(job, chosen), self._mesh_failed, say)

    def _mesh_failed(self, text: str) -> None:
        tell(self.mesh.summary, text)
        self.mesh.preview_busy.end()
        self.mesh.preview_button.setEnabled(self.schema is not None)
        self._drop_scratch()

    def _run_mesh(self, job: Path, chosen: str = "") -> None:
        if chosen:  # the run's own cache: the DEM's store and the domain mask are read once for both (W84)
            data = json.loads(job.read_text(encoding="utf-8"))
            data["grid"]["cache_dir"] = str(cache_folder(Path(chosen).resolve()))
            job.write_text(json.dumps(data, indent=2), encoding="utf-8")
        folder = tempfile.mkdtemp(prefix="wadi2d_mesh_")
        self._mesh_folder_next = folder
        self._query = EngineQuery(settings.engine_text(), self)
        self._query.done.connect(self._meshed)
        self._query.progress.connect(self.mesh.preview_busy.step)
        self.mesh.preview_busy.watch(self._query)  # a click on the bar cancels it
        self._query.start(mesh_args(job, folder))

    def _meshed(self, code: int, out: str, err: str) -> None:
        self.mesh.preview_busy.end()
        self.mesh.preview_button.setEnabled(self.schema is not None)
        self._drop_scratch()
        event = parse_mesh(out) if code == 0 else None
        if event is None:
            tell(self.mesh.summary, f"The mesh was not built. {exit_message(code)} {engine_error_text(err)}".strip())
            shutil.rmtree(self._mesh_folder_next, ignore_errors=True)
            return
        summary = json.loads(Path(event["summary"]).read_text(encoding="utf-8"))
        sizes = [float(size.split()[0]) for size in summary["tiles_by_size"]]
        shown = show_built_mesh(event, sizes, model_name(self.panel.folder.filePath()))
        self._mesh_layer = shown[0] if shown else None
        if self._mesh_folder:
            shutil.rmtree(self._mesh_folder, ignore_errors=True)
        self._mesh_folder = self._mesh_folder_next
        tell(self.mesh.summary, built_words(summary))

    def _drop_scratch(self) -> None:
        if self._scratch:
            shutil.rmtree(self._scratch, ignore_errors=True)
            self._scratch = None

    # Run.

    def start_run(self) -> None:
        values = self._checked_values()
        if values is None or not self.panel.size_ok(values):  # W112: very large maps are said first, beside Run
            return
        self._clear_last_run()
        chosen = Path(values["output"])
        out = next_run_dir(chosen)
        clear_edge_checks(out)
        clear_terrain_checks(out)
        values["name"] = out.name
        settings.set_last_folder(str(chosen))
        self.panel.set_running(True)
        self.study.start_button.setEnabled(False)
        messages = list(notes(values))
        if out != chosen:
            messages.insert(0, f"That folder already holds a run; this one goes to {out.name}.")
        self.panel.say(" ".join(messages) or "Starting...", "note" if messages else "info")
        self._crs = values["crs"]
        self._safely(values, out, lambda job: self._launch(job, out))

    def _launch(self, job: Path, out: Path) -> None:
        data = json.loads(job.read_text(encoding="utf-8"))
        try:  # W106: a CN grid's holes on rained cells, said before the run rather than refused after the tables
            holes = check_job(data)
        except Exception as problem:  # the check is the dock's courtesy: the engine still has the last word
            QgsMessageLog.logMessage(f"CN grid check skipped: {problem}", LOG_TAG, Qgis.Warning)
            holes = None
        said = []
        if holes is not None:
            words, refused = holes
            if refused:
                self._job_failed(words)
                return
            said.append(words)
        portable, outside = to_portable(data, out, project_folder())  # W111: a project moved with its runs opens
        if portable != data:
            job.write_text(json.dumps(portable, indent=2), encoding="utf-8")
        said.append(outside_words(outside))
        if any(said):
            self.panel.say(" ".join(words for words in said if words), "note")
        duration = data["run"]["duration_s"]
        self.run = EngineRun(settings.engine_text(), self)
        self._follow(self.run)
        settings.set_last_run(str(out))
        self.model.write_run_copy(out)
        self.model.register_run(out)  # the run joins its model's runs in the project index (W111)
        self.run.start(job, out, self._crs, duration)

    def attach_if_live(self, folder: str) -> bool:
        """Pick up a run already going in ``folder``, for instance after QGIS was restarted."""
        if self.run is not None or not folder or not run_is_live(folder):
            return False
        self.run = EngineRun("", self)
        self._follow(self.run)
        self.panel.set_running(True)
        self.study.start_button.setEnabled(False)
        self.panel.say(f"Following the run in {Path(folder).name}.", "note")
        settings.set_last_run(folder)
        self.run.attach(folder)
        self.types.show_model()  # not behind the start page (W99)
        return True

    def _follow(self, run: EngineRun) -> None:
        run.updated.connect(self._updated)
        run.received.connect(self._received)
        run.ended.connect(self._ended)

    def _folder_chosen(self, folder: str) -> None:
        if self.attach_if_live(folder) or self.run is not None:
            return
        if folder and has_products(folder):  # a finished run: its sheets can be made at any time
            self.results_dir = Path(folder)
            self.panel.map_button.setEnabled(True)
        if folder and has_results(folder):
            self.results_dir = Path(folder)
            self.panel.frames_button.setEnabled(has_frames(folder))
            self.panel.pixel_frames_button.setEnabled(has_frames(folder))
            self.panel.lines_button.setEnabled(True)
            self.panel.window_button.setEnabled(True)
            self.panel.results_button.setEnabled(True)
        if folder and is_lumped_run(folder) and find_run_results(folder) is None:  # the HMS way: its network is the map
            load_network(folder, Path(folder).name)
            self.panel.say(LUMPED_RUN_NOTE, "note")

    def _updated(self, state) -> None:
        self.panel.show_state(state)
        if self.run is not None:
            self.live.update(self.run.out_dir)

    def _received(self, event: dict) -> None:
        if event.get("ev") == "warn":
            self.panel.say(str(event.get("message", "")), "note")
        elif event.get("ev") == "basin":  # the run's own word on each junction of a generated basin
            self.hydrology.basin.show_routes(event)

    # The basin from the DEM: the engine delineates, this side keeps the files beside the runs and shows them.

    def generate_basin(self) -> None:
        box = self.hydrology.basin
        try:
            values = self._collect()
        except LayerError as error:
            box.say(str(error))
            return
        found = basin_problems(values)
        if found:
            box.say(" ".join(found))
            return
        out = Path(values["output"]) / BASIN_DIR
        self._basin_model = model_name(values["output"])
        pour = None
        try:
            data = basin_job(values, out)
            # the run's own cache, as Build mesh reads it (W104): the DEM's store is made once for the basin, the
            # domain, the mesh and the runs; beside the basin folder it was a second copy, 27 GB on Block 2
            data["grid"]["cache_dir"] = str(cache_folder(Path(values["output"]).resolve()))
            job = write_job(data, out)
            points = values["basin"]["pour_points"]
            if points:
                pour = write_geojson(out / POUR_POINTS_FILE, points, values["crs"])
        except (OSError, ValueError) as problem:
            box.say(f"The basin job could not be written: {problem}")
            return
        box.set_busy(True)
        box.say("Reading the ground and the streams...")
        clear_slot(self._basin_model, SLOT_BASIN)  # an open basin.gpkg cannot be replaced on Windows (W73)
        box.generate_busy.begin()
        self._basin_query = EngineQuery(settings.engine_text(), self)
        self._basin_query.done.connect(self._basin_made)
        self._basin_query.progress.connect(box.generate_busy.step)
        box.generate_busy.watch(self._basin_query)  # a click on the bar cancels it
        self._basin_query.start(basin_args(job, out, pour))

    def _basin_made(self, code: int, out: str, err: str) -> None:
        box = self.hydrology.basin
        box.generate_busy.end()
        box.set_busy(True)
        self._basin_query = None
        event = parse_basin(out) if code == 0 else None
        if event is None:
            box.set_busy(False)
            box.say(f"{exit_message(code)} {engine_error_text(err)}".strip())
            return
        try:
            box.take(event)
            layers = load_basin_layers(event["geometry"], self._basin_model)
            rows = snapped_rows(box.model or {})  # W106: each point's stream and drainage area, before any run
            if rows:
                box.say(f"{full_text(box.summary)} {snapped_words(rows)}")
                dem = self.terrain.dem_layer()
                if dem is not None:
                    show_snapped(rows, dem.crs(), self._basin_model)
        finally:
            box.set_busy(False)
        if layers:
            zoom_to(self.iface.mapCanvas(), layers[0])
        else:
            box.say(f"{full_text(box.summary)} The layers of basin.gpkg could not be loaded.")

    def _running(self, running: bool) -> None:
        """A run starts or ends: the Simulation section's choices are held, the footer's Stop shows (W112)."""
        self.simulation.set_running(running)
        self.footer.set_running(running)

    def stop_run(self) -> None:
        if self.run is not None:
            self.panel.stop_button.setEnabled(False)
            self.panel.say(stop_words(self.run.state))
            self.run.stop()
        elif self.drawing is not None:
            self.panel.stop_button.setEnabled(False)
            self.panel.say("Stopping the drawing. The run and its rasters stay as they are.")
            self.drawing.stop()

    # The depth-area study: the job of a run plus its storm areas, one engine process for all its runs.

    def _study_context(self) -> dict | None:
        """The design lines and the storm, for the storm areas the study will run; None when they cannot be read."""
        dem = self.terrain.dem_layer()
        crs = dem.crs() if dem is not None else QgsProject.instance().crs()
        try:
            return {
                **self.storm.values(crs), **self.reduction.values(crs), **self.tables.values(crs),
                **self.points.values(crs),
            }  # fmt: skip
        except LayerError:
            return None

    def start_study(self) -> None:
        box = self.study
        values = self._checked_values(box.say, study=True)
        if values is None:
            return
        values.pop("for_study", None)
        form = box.form_values()
        found = study_problems(values) + form_problems(form)
        if found:
            box.say(" ".join(found), "bad")
            return
        areas = arf_step_areas(form, values) if form["spacing"] == ARF_STEP else study_areas(form)
        chosen = Path(values["output"])
        out = next_study_dir(chosen)
        values["name"] = out.name
        values["study"] = study_job(form)
        settings.set_last_folder(str(chosen))
        box.set_running(True)
        self.panel.run_button.setEnabled(False)
        self.panel.estimate_button.setEnabled(False)
        count = f"{len(areas)} runs" if areas else "Storm areas picked when it starts"
        messages = [f"{count}, into {out.name}.", *notes(values), *study_notes(values, areas)]
        if form["spacing"] == ARF_STEP and areas:
            messages.insert(1, arf_step_text(areas, form["arf_step"]))
        box.say(" ".join(messages), "note" if len(messages) > 1 else "info")
        self._crs = values["crs"]
        self._study_dir = out

        def launch(job: Path) -> None:
            if form["spacing"] == ARF_STEP and not areas:  # the HMS project's table: known once the job is written
                table = (json.loads(job.read_text(encoding="utf-8")).get("storm") or {}).get("arf")
                found = arf_step_areas(form, values, table) if table else None
                if found:
                    box.say(f"{arf_step_text(found, form['arf_step'])} Into {out.name}.", "info")
            self._launch_study(job, out)

        self._safely(values, out, launch, self._study_failed, box.say)

    def _launch_study(self, job: Path, out: Path) -> None:
        self.model.write_run_copy(out)
        self.study_run = StudyRun(settings.engine_text(), self)
        self.study_run.updated.connect(self.study.show_state)
        self.study_run.ended.connect(self._study_ended)
        self.study_run.start(job, out, self._crs, None)

    def _study_failed(self, text: str) -> None:
        self.study.set_running(False)
        self._set_ready(self.schema is not None)
        self.study.say(text, "bad")

    def stop_study(self) -> None:
        if self.study_run is not None:
            self.study.stop_button.setEnabled(False)
            self.study.say("Stopping: the run in progress finishes its step and writes its maps, then the study ends.")
            self.study_run.stop()

    def _study_ended(self, state) -> None:
        study, self.study_run = self.study_run, None
        box = self.study
        box.set_running(False)
        self._set_ready(self.schema is not None)
        box.show_state(state)
        if state.succeeded:
            try:
                rows, kind, on_grid = read_study(study.out_dir)
            except (OSError, ValueError, KeyError) as problem:
                box.say(f"The study finished, but its table could not be read: {problem}", "bad")
                return
            box.show_table(rows, kind or state.table_type, on_grid, study.out_dir / STUDY_TABLE)
            box.bar.setValue(100)
            load_maps(study.out_dir, f"{study.out_dir.name} composite", folder=COMPOSITE_DIR)  # only if one was made
        else:
            box.open_button.setVisible(study.out_dir.is_dir())
        tone = "good" if state.succeeded and not state.warnings else ("bad" if state.error else "note")
        box.say(state.outcome(), tone)
        QgsMessageLog.logMessage(f"{study.out_dir}: {state.outcome()}", LOG_TAG, Qgis.Info)

    def open_study(self) -> None:
        if self._study_dir is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._study_dir)))

    def study_lines(self) -> None:
        """The Result lines panel on the finished study: a line reads the runs either side of its own area (W53)."""
        if self._study_dir is None:
            return
        if self.line_panel is None:
            self.line_panel = ResultLinesPanel(self.iface, self.iface.mainWindow())
        self.line_panel.open_run(self._study_dir)

    # Preview: the terrain as the objects leave it, with no run.

    def preview_terrain(self) -> None:
        box = self.structures
        try:
            values = self._collect()
        except LayerError as error:
            box.preview_label.setText(str(error))
            return
        box.preview_button.setEnabled(False)
        box.profile_button.hide()
        box.preview_label.setText("Working out the terrain...")
        self.preview.start(values)

    def _previewed(self, text: str, worked: bool) -> None:
        box = self.structures
        box.preview_button.setEnabled(True)
        box.preview_label.setText(text)
        box.profile_button.setVisible(worked and bool(self.preview.data))
        if self.editor is not None and self.editor.waiting:
            self.editor.previewed(text, worked, self.preview.data if worked else [])

    def show_profile(self) -> None:
        ProfileDialog(self.preview.data, self).exec_()

    # The profile editor: it writes a file, and the job finds the file. Only its preview passes through here.

    def edit_profile(self, kind: str) -> None:
        box = self.structures
        dem = self.terrain.dem_layer()
        if dem is None:
            box.preview_label.setText("Choose a DEM layer first: the editor draws the ground from it.")
            return
        if self.editor is not None and not self.editor.close():
            return
        layer = box.layers[kind].currentLayer()
        crs = dem.crs()
        try:
            if not box.lines(kind, crs):
                box.preview_label.setText(f'Layer "{layer.name()}" has no lines to edit.')
                return
        except LayerError as error:
            box.preview_label.setText(str(error))
            return

        def fetch() -> list:
            return box.lines(kind, crs) if box.layers[kind].currentLayer() is layer else []

        self.editor = ProfileEditor(kind, layer, fetch, dem, box.profiles, self.preview.canvas, self)
        box.layers[kind].layerChanged.connect(self.editor.close)  # it edits this layer, and asks about unsaved points
        self.editor.preview_wanted.connect(self.preview_profile)
        self.editor.saved.connect(box.refresh_profiles)
        self.editor.closed.connect(self._editor_closed)
        self.editor.show()

    def _editor_closed(self) -> None:
        self.editor = None

    def preview_profile(self, kind: str, key: str, table: str) -> None:
        """Preview terrain with these points standing in for what is saved on one line."""
        box = self.structures
        if self.preview.running:
            self.editor.previewed("A preview is already running. Press Preview terrain again when it ends.", False, [])
            return
        box.profiles.draft = (kind, key, table)
        try:
            self.preview_terrain()
        finally:
            box.profiles.draft = None
        if self.editor is not None and self.editor.waiting and not self.preview.running:  # the job could not be written
            self.editor.previewed(box.preview_label.text(), False, [])

    def _ended(self, state) -> None:
        run, self.run = self.run, None
        self.panel.set_running(False)
        self._set_ready(self.schema is not None)
        self.panel.show_state(state)
        self.live.clear()
        self.results_dir = run.out_dir
        products = has_products(run.out_dir)
        loaded = load_maps(run.out_dir, run.out_dir.name, tucked=products)
        if products:
            load_products(run.out_dir, run.out_dir.name)
        load_cell_grid(run.out_dir, run.out_dir.name)
        load_strip_mesh(run.out_dir, run.out_dir.name)
        load_network(run.out_dir, run.out_dir.name)
        load_edge_checks(run.out_dir)
        load_terrain_checks(run.out_dir)
        self.panel.open_button.setVisible(bool(loaded))
        self.panel.map_button.setEnabled(products)
        self.panel.frames_button.setEnabled(has_frames(run.out_dir))
        self.panel.pixel_frames_button.setEnabled(has_frames(run.out_dir))
        self.panel.lines_button.setEnabled(has_results(run.out_dir))
        self.panel.window_button.setEnabled(has_results(run.out_dir))
        self.panel.results_button.setEnabled(has_results(run.out_dir))
        if self.line_panel is not None and self.line_panel.isVisible() and has_results(run.out_dir):
            self.line_panel.open_run(run.out_dir)
        if state.succeeded:
            self.panel.bar.setValue(100)
        calm = state.succeeded and not state.warnings
        tone = "good" if calm else ("note" if state.succeeded or state.exit_code == EXIT_STOPPED else "bad")
        self.panel.say(state.outcome(), tone)
        if state.error_xy:
            self.marker = mark_cell(self.iface.mapCanvas(), state.error_xy, run.crs)
        QgsMessageLog.logMessage(f"{run.out_dir}: {state.outcome()} ({len(loaded)} maps)", LOG_TAG, Qgis.Info)

    def _clear_last_run(self) -> None:
        remove_marker(self.iface.mapCanvas(), self.marker)
        self.marker = None
        self.panel.estimate_label.clear()

    def open_results(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.results_dir)))

    # The map sheets. QGIS's layout export belongs to the main thread, so this waits: seconds on a small run, about
    # 2 min on 15,000 km2.

    def make_map(self) -> None:
        if self.results_dir is None or self.drawing is not None:
            return
        if has_drawings(self.results_dir):
            self._write_sheets()
        else:
            self._draw_first()

    # A run makes its smooth polygons and depth picture only when ticked. The sheets are drawn from them, so a run
    # without them has the engine make them now, from its pixel rasters, and the sheets follow.

    def _draw_first(self) -> None:
        self._open_shown = self.panel.open_button.isVisible()
        self.drawing = DrawingRun(settings.engine_text(), self)
        self.drawing.updated.connect(self.panel.show_state)
        self.drawing.ended.connect(self._drawn)
        try:
            self.drawing.start_drawing(self.results_dir)
        except (OSError, ValueError) as problem:
            self.drawing = None
            self.panel.say(f"The map could not be made: {problem}", "bad")
            return
        self.panel.set_running(True)
        self.study.start_button.setEnabled(False)
        self.panel.show_state(self.drawing.state)  # the drawing's words at once, not the finished run's clock
        self.panel.say(DRAWING_NOTE, "note")

    def _drawn(self, state) -> None:
        drawing, self.drawing = self.drawing, None
        run = drawing.out_dir
        self.panel.set_running(False)
        self._set_ready(self.schema is not None)
        self.panel.open_button.setVisible(self._open_shown)
        self.panel.map_button.setEnabled(has_products(run))
        self.panel.frames_button.setEnabled(has_frames(run))
        self.panel.pixel_frames_button.setEnabled(has_frames(run))  # set_running(True) greyed it; give it back
        self.panel.lines_button.setEnabled(has_results(run))
        self.panel.window_button.setEnabled(has_results(run))
        if not state.succeeded or not has_drawings(run):
            tone = "note" if state.exit_code == EXIT_STOPPED else "bad"
            self.panel.say(f"The map was not made. {state.outcome()}", tone)
            return
        self.panel.bar.setValue(100)
        self.results_dir = run
        load_drawings(run, run.name)
        self._write_sheets()

    def _write_sheets(self) -> None:
        self.panel.say("Making the map...")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        try:
            self._drop_book()
            self._book = build_book(
                self.results_dir, self.panel.map_title.text(), self.panel.background.currentData()
            )
            path = export_pdf(self._book, sheets_file(self.results_dir))
            self._book.layout.setName(f"Wadi2D {self.results_dir.name}")
            QgsProject.instance().layoutManager().addLayout(self._book.layout)
        except (OSError, ValueError, RuntimeError, KeyError) as problem:
            self.panel.say(f"The map could not be made: {problem}", "bad")
        else:
            self.panel.say(f"Map written: {path}", "good")
        finally:
            QApplication.restoreOverrideCursor()

    # The time slider: the engine writes the file, QGIS reads it. Reading a large mesh holds QGIS up, so that says so first.

    def time_slider(self) -> None:
        if self.results_dir is None:
            return
        self.panel.frames_button.setEnabled(False)
        self.panel.say("Writing the saved frames to one file...")
        self._query = EngineQuery(settings.engine_text(), self)
        self._query.done.connect(self._frames_written)
        self._query.start(["frames", str(self.results_dir)], FRAMES_TIMEOUT_S)

    def _frames_written(self, code: int, _out: str, err: str) -> None:
        self.panel.frames_button.setEnabled(True)
        if code != 0:
            self.panel.say(f"{exit_message(code)} {engine_error_text(err)}", "bad")
            return
        self.panel.say("Reading the frames into QGIS. A large run takes minutes, and QGIS waits meanwhile.")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        try:
            layer = load_frames(self.results_dir, self.iface.mapCanvas(), self.iface.mainWindow())
        finally:
            QApplication.restoreOverrideCursor()
        if layer is None:
            self.panel.say("QGIS could not read the frames file.", "bad")
        else:
            self.panel.say(FRAMES_NOTE, "good")

    # The time slider at the pixel (W51): an engine process the plugin keeps open draws what is on screen. It is started
    # here and the layer added once it is ready, so QGIS never waits for it.

    def pixel_slider(self) -> None:
        from . import render_client

        if self.results_dir is None:
            return
        self.panel.pixel_frames_button.setEnabled(False)
        self.panel.say("Starting the drawing process for this run...")
        self._slider_client = render_client.client_for(
            self.results_dir, settings.engine_text(), self.simulation.chosen_backend()
        )
        self._slider_timer.start(SLIDER_POLL_MS)
        self._slider_poll()

    def _slider_poll(self) -> None:
        from . import slider_layer

        client = self._slider_client
        if client is None:
            self._slider_timer.stop()
            return
        if not client.settled:
            if client.waiting:
                self.panel.say(client.waiting)
            return
        self._slider_timer.stop()
        self._slider_client = None
        self.panel.pixel_frames_button.setEnabled(self.results_dir is not None)
        if client.ready is None:
            self.panel.say(f"The time slider at the pixel could not start: {client.error}", "bad")
            return
        layer = slider_layer.load_slider(client.run, self.iface.mapCanvas(), self.iface.mainWindow())
        if layer is None:
            self.panel.say("QGIS could not open the time slider at the pixel.", "bad")
            return
        self.panel.say(slider_note(client.ready), "good")

    def result_lines(self, run: Path | None = None, wanted: str | None = None) -> None:
        """The Result lines panel on a run, the last finished one by default; ``wanted`` an element shown first."""
        run = run or self.results_dir
        if run is None:
            return
        if self.line_panel is None:
            self.line_panel = ResultLinesPanel(self.iface, self.iface.mainWindow())
        self.line_panel.open_run(run, wanted)

    def dam_workbook(self) -> None:
        """The dam workbook dialog (W60), the last finished run as its first return period."""
        from .workbook_dialog import WorkbookDialog

        if self.workbook_dialog is None or not self.workbook_dialog.isVisible():
            self.workbook_dialog = WorkbookDialog(self.results_dir, self)
        self.workbook_dialog.show()
        self.workbook_dialog.raise_()

    def _drop_book(self) -> None:
        """The last sheets and the layers that only they use; layouts of the same name go too."""
        if self._book is None:
            return
        project = QgsProject.instance()
        manager = project.layoutManager()
        for layout in manager.printLayouts():
            if layout is self._book.layout or layout.name() == self._book.layout.name():
                manager.removeLayout(layout)
        project.removeMapLayers([layer.id() for layer in self._book.layers])
        self._book = None

    def release(self) -> None:
        """Leave a running engine alone: QGIS is closing or the plugin is being reloaded."""
        self.model.release()
        self.status_links.release()
        if self.run is not None:
            self.run.release()
            self.run = None
        if self.study_run is not None:
            self.study_run.release()
            self.study_run = None
        if self.drawing is not None:
            self.drawing.release()
            self.drawing = None
        self.live.clear()
        self._clear_last_run()
        self._drop_book()
        if self.line_panel is not None:
            self.line_panel.release()
            self.line_panel = None
        from . import render_client

        self._slider_timer.stop()
        self._slider_client = None
        render_client.close_all()
