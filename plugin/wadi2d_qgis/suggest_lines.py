# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Suggest breaklines: the engine reads the ground, the dock loads what it wrote as an editable layer.

Reached from the Mesh section's button. The job is the dock's own, as the terrain preview writes it; the engine's
``breaklines`` command writes a GeoPackage beside the run folder; the layer comes in editing, styled by kind, with
the thalwegs beneath it as a read-only reference. The user deletes what is wrong and saves. The bank lines are
refinement lines for the Mesh section: the layer's near_dx, rows and far_dx fields fill its table. They are never
barriers (his rule of 2026-11-07): a face on high ground already reads that ground from the sub-grid tables, and a bank
loaded as a crest line costs the dam peak 10 to 36 % (W26). The road, dam and dyke crests are crest lines for the
Structures section, where every vertex carries its ground elevation, so no field is needed, and a crest face passes at
most critical flow.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from .brief import tell
from .job_builder import LayerError, preview_job, write_job
from .protocol import engine_error_text, exit_message

TIMEOUT_S = 3600
"""The streams of a large window take minutes; the full extent at 5 m could take most of an hour."""
FOLDER_SUFFIX = "_breaklines"
FILE = "suggested_breaklines.gpkg"
"""What the engine names the file; the plugin reads the path from the engine's event and uses this only to number folders."""
TEMP_PREFIX = "wadi2d_breaklines_"
LAYER_TITLE = "Suggested breaklines"
THALWEG_TITLE = "Thalwegs, reference only, never breaklines"
KINDS = (  # kind in the layer, colour, legend
    ("stream bank", "#0a63c9", "Stream bank, at ground level"),
    ("dam", "#d40000", "Dam, or a road with a culvert"),
    ("road", "#303030", "Road"),
    ("other crest", "#e07b00", "Other crest"),
)
WORKING = "Reading the ground, its streams and its crests..."


def breaklines_args(job: Path | str, out_dir: Path | str) -> list[str]:
    """The arguments of ``wadi2d breaklines``."""
    return ["breaklines", str(job), "--out", str(out_dir)]


def parse_breaklines(out: str) -> dict | None:
    """The event the command prints last, or None."""
    for line in reversed(out.strip().splitlines()):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("ev") == "breaklines":
            return event
    return None


def output_folder(run_folder: str) -> Path:
    """Beside the run folder, so the file outlives the session; a temporary folder when none is chosen yet.

    A folder that already holds a suggestion is never written again: the user may have edited it, and QGIS may still
    hold it open. The next one goes to a numbered sibling, as runs do.
    """
    if not run_folder:
        return Path(tempfile.mkdtemp(prefix=TEMP_PREFIX))
    base = Path(run_folder)
    candidate = base.with_name(base.name + FOLDER_SUFFIX)
    number = 1
    while (candidate / FILE).exists():
        number += 1
        candidate = base.with_name(f"{base.name}{FOLDER_SUFFIX}_{number}")
    return candidate


def layer_title(event: dict) -> str:
    return f"{LAYER_TITLE}: {event['banks']} banks, {event['crests']} crests"


def summary_text(event: dict) -> str:
    kinds = ", ".join(f"{n} {kind}" for kind, n in event.get("crest_kinds", {}).items())
    crests = f"{event['crests']} crests ({kinds})" if kinds else "no crests"
    rule = event.get("bank_rule")
    banks_by = f" Banks: {rule}." if rule else ""
    return (
        f"Suggested {event['banks']} bank lines along {event['thalwegs']} thalwegs and {crests}, "
        f"from the ground at {event['pixel_m']:g} m.{banks_by} The layer is in editing: delete what is wrong and save it. Use the "
        "bank lines as Refinement lines in the Mesh section, where their near_dx, rows and far_dx fill the table; they "
        "are not barriers, so never load them as Crest lines. Load only the road, dam and dyke crests as Crest lines "
        "under Structures, where their vertices carry the ground elevation and a crest face passes at most critical flow. "
        f"File: {event['path']}"
    )


def suggest_problems(values: dict) -> list[str]:
    """What stops a suggestion: it needs the ground, and a depth map for the banks only if one is chosen."""
    if not values.get("dem"):
        return ["Choose a DEM layer backed by a file."]
    found = ["The DEM must be in a projected CRS, in metres."] if values.get("geographic") else []
    if (values.get("breaklines") or {}).get("depth_map_unset"):
        found.append("The depth map for the banks must be a raster layer backed by a file: a run's max_depth.tif, or none.")
    return found


def dock_of(widget):
    """The dock a section sits in: a section never knows it, so the button looks up."""
    while widget is not None and not (hasattr(widget, "sections") and hasattr(widget, "panel")):
        widget = widget.parent()
    return widget


class Suggester:
    """One suggestion at a time for one dock; the layers it added are replaced by the next."""

    def __init__(self, dock, section=None) -> None:
        self.dock = dock
        self.section = section
        """The Mesh section whose button started it: its busy bar and words sit beside the button."""
        self.query = None
        self.layer_ids: list[str] = []
        self.folder: Path | None = None

    def start(self) -> None:
        from . import settings
        from .engine_process import EngineQuery

        dock = self.dock
        if self.query is not None:
            dock.panel.say("A suggestion is already running.", "note")
            return
        dem = dock.terrain.dem_layer()
        if dem is None:
            dock.panel.say("Choose a DEM layer first.", "bad")
            return
        try:
            values: dict = {}
            for section in dock.sections:
                values.update(section.values(dem.crs()))
            found = suggest_problems(values)
            if found:
                dock.panel.say(" ".join(found), "bad")
                return
            self.folder = output_folder(dock.panel.folder.filePath())
            job = write_job(preview_job(values, self.folder), self.folder)
        except (LayerError, OSError) as error:
            dock.panel.say(str(error), "bad")
            return
        dock.panel.say(WORKING, "info")
        self._busy(True, WORKING)
        self.query = EngineQuery(settings.engine_text(), dock)
        self.query.done.connect(self._done)
        if self.section is not None and hasattr(self.section, "suggest_busy"):
            self.query.progress.connect(self.section.suggest_busy.step)
            self.section.suggest_busy.watch(self.query)  # a click on the bar cancels it
        self.query.start(breaklines_args(job, self.folder), TIMEOUT_S)

    def _busy(self, on: bool, words: str) -> None:
        """The bar and the words beside the button: the engine's stage and percentage while it works, the outcome
        after (W109)."""
        section = self.section
        if section is None or not hasattr(section, "suggest_busy"):
            return
        if on:
            section.suggest_busy.begin()
        else:
            section.suggest_busy.end()
        tell(section.suggest_words, words)
        section.suggest_words.setVisible(bool(words))

    def _done(self, code: int, out: str, err: str) -> None:
        self.query = None
        event = parse_breaklines(out) if code == 0 else None
        if event is None:
            words = f"{exit_message(code)} {engine_error_text(err)}"
            self._busy(False, words)
            self.dock.panel.say(words, "bad")
            return
        self._load(event)
        self._busy(False, summary_text(event))
        self.dock.panel.say(summary_text(event), "info")

    def _load(self, event: dict) -> None:
        from qgis.core import QgsProject, QgsVectorLayer

        from .layer_groups import MESH, SLOT_SUGGEST, add_layer, clear_slot, input_group, model_name

        model = model_name(self.dock.panel.folder.filePath())
        clear_slot(model, SLOT_SUGGEST)  # the last suggestion still in the model's Mesh group; one moved out stays
        self.layer_ids = [old for old in self.layer_ids if QgsProject.instance().mapLayer(old) is not None]
        group = input_group(model, MESH)
        reference = QgsVectorLayer.LayerOptions()
        reference.forceReadOnly = True
        thalwegs = QgsVectorLayer(
            f"{event['path']}|layername={event['thalweg_layer']}", THALWEG_TITLE, "ogr", reference
        )
        lines = QgsVectorLayer(f"{event['path']}|layername={event['layer']}", layer_title(event), "ogr")
        for layer, style in ((thalwegs, style_thalwegs), (lines, style_breaklines)):
            if not layer.isValid():
                continue
            style(layer)
            add_layer(group, layer, SLOT_SUGGEST, index=0)
            self.layer_ids.append(layer.id())
        if lines.isValid():
            lines.startEditing()
        self._fill_table(thalwegs, lines)

    def _fill_table(self, thalwegs, lines) -> None:
        """Suggest fills the Mesh lines table (W109): its streams as found, each going to the run through the file as
        before until its row is edited; its banks and crests as Not used. The last suggestion's rows go."""
        from .stream_rows import OFF, STREAM

        table = getattr(self.section, "streams", None)
        if table is None:
            return
        for layer_id in [key for key, how in table.layers.items() if how.get("suggest")]:
            table.remove_layer(layer_id)
        for layer, kind, found in ((thalwegs, STREAM, True), (lines, OFF, False)):
            if layer.isValid():
                table.add_layer(layer, kind, found)
                table.layers[layer.id()]["suggest"] = True


def style_breaklines(layer) -> None:
    from qgis.core import QgsCategorizedSymbolRenderer, QgsLineSymbol, QgsRendererCategory

    categories = [
        QgsRendererCategory(kind, QgsLineSymbol.createSimple({"color": colour, "width": "1.1"}), legend)
        for kind, colour, legend in KINDS
    ]
    layer.setRenderer(QgsCategorizedSymbolRenderer("kind", categories))


def style_thalwegs(layer) -> None:
    from qgis.core import QgsLineSymbol, QgsSingleSymbolRenderer

    symbol = QgsLineSymbol.createSimple({"color": "#22a7f0", "width": "0.5", "line_style": "dash"})
    layer.setRenderer(QgsSingleSymbolRenderer(symbol))


def suggest_breaklines(section) -> None:
    """What the Mesh section's button does."""
    dock = dock_of(section)
    if dock is None:
        return
    suggester = getattr(section, "suggester", None)
    if suggester is None or suggester.dock is not dock:
        suggester = section.suggester = Suggester(dock, section)
    suggester.start()
