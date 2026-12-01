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
from .run_folders import inputs_folder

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
ALL, STREAMS, BANKS, CRESTS = "breaklines", "streams", "banks", "crests"
"""What one press makes (his word of 2026-12-01: each on its own); the name is also its folder under inputs/."""
PARTS = {ALL: (STREAMS, BANKS, CRESTS), STREAMS: (STREAMS,), BANKS: (BANKS,), CRESTS: (CRESTS,)}
WORKING_OF = {
    ALL: WORKING,
    STREAMS: "Reading the ground and tracing its streams...",
    BANKS: "Reading the ground and finding the banks of the streams...",
    CRESTS: "Reading the ground and finding its crests (roads, dykes, dams)...",
}
STREAMS_FILE = "streams_given.geojson"


def breaklines_args(
    job: Path | str, out_dir: Path | str, part: str = ALL, streams: Path | str | None = None
) -> list[str]:
    """The arguments of ``wadi2d breaklines``: every part as before, or one; ``streams``, lines for the banks and
    crests in place of the streams traced again."""
    args = ["breaklines", str(job), "--out", str(out_dir)]
    if part != ALL:
        args += ["--only", ",".join(PARTS[part])]
    if streams:
        args += ["--streams", str(streams)]
    return args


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


def output_folder(run_folder: str, project_dir: str = "", kind: str = "breaklines") -> Path:
    """The project's ``inputs/<kind>/`` once the project is saved (his word of 2026-12-01: shared by every model, never
    beside one run); else beside the run folder, so the file outlives the session; a temporary folder when none is
    chosen yet.

    A folder that already holds a suggestion is never written again: the user may have edited it, and QGIS may still
    hold it open. The next one goes to a numbered sibling, as runs do.
    """
    saved = inputs_folder(project_dir, kind)
    if saved is not None:
        return saved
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
    parts = event.get("parts") or list(PARTS[ALL])
    if parts == [BANKS]:
        return f"Suggested banks: {event['banks']}"
    if parts == [CRESTS]:
        return f"Crests found: {event['crests']}"
    return f"{LAYER_TITLE}: {event['banks']} banks, {event['crests']} crests"


def summary_text(event: dict) -> str:
    parts = event.get("parts") or list(PARTS[ALL])
    if parts == [STREAMS]:
        return (
            f"Found {event['thalwegs']} streams, {event.get('thalweg_km', 0):g} km, from the ground at {event['pixel_m']:g} m. "
            "They are listed in the Mesh lines table and can guide the aligned centre mesh. "
            f"File: {event['path']}"
        )
    if parts == [BANKS]:
        rule = event.get("bank_rule")
        return (
            f"Suggested {event['banks']} bank lines, {event.get('bank_km', 0):g} km, along {event['thalwegs']} streams."
            + (f" Banks: {rule}." if rule else "")
            + " They come into the Mesh lines table as Not used: refinement lines, never barriers. "
            f"File: {event['path']}"
        )
    if parts == [CRESTS]:
        kinds = ", ".join(f"{n} {kind}" for kind, n in event.get("crest_kinds", {}).items())
        return (
            f"Found {event['crests']} crests" + (f" ({kinds})" if kinds else "") + f", {event.get('crest_km', 0):g} km. "
            "Delete what is wrong, then choose the layer as Crest lines in this section; its vertices carry the ground "
            f"elevation. File: {event['path']}"
        )
    return _all_text(event)


def _all_text(event: dict) -> str:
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

    def start(self, part: str = ALL, bar=None, words=None) -> None:
        """One press: ``part`` is all three, or the streams, the banks or the crests alone (his word of 2026-12-01);
        ``bar`` and ``words`` the button's own, the Mesh section's by default."""
        from qgis.core import QgsProject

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
            self.part = part
            self._bar, self._words_label = bar, words
            self.folder = output_folder(dock.panel.folder.filePath(), QgsProject.instance().absolutePath(), part)
            job = write_job(preview_job(values, self.folder), self.folder)
            given = self._streams_given(dem.crs()) if part in (BANKS, CRESTS) else None
        except (LayerError, OSError) as error:
            dock.panel.say(str(error), "bad")
            return
        working = WORKING_OF[part]
        dock.panel.say(working, "info")
        self._busy(True, working)
        self.query = EngineQuery(settings.engine_text(), dock)
        self.query.done.connect(self._done)
        bar = self._bar_now()
        if bar is not None:
            self.query.progress.connect(bar.step)
            bar.watch(self.query)  # a click on the bar cancels it
        self.query.start(breaklines_args(job, self.folder, part, given), TIMEOUT_S)

    def _streams_given(self, crs):
        """The stream layer chosen for the banks and crests, written for the engine with its drainage area when it
        carries one; None to trace the streams again."""
        mesh = getattr(self.dock, "mesh", None)
        chooser = getattr(mesh, "banks_from", None)
        layer = chooser.currentLayer() if chooser is not None else None
        if layer is None:
            return None
        from .job_builder import layer_features, write_geojson

        fields = {"area_km2": "area_km2"} if layer.fields().indexOf("area_km2") >= 0 else {}
        return write_geojson(self.folder / STREAMS_FILE, layer_features(layer, crs, fields), crs.authid())

    def _bar_now(self):
        if getattr(self, "_bar", None) is not None:
            return self._bar
        return getattr(self.section, "suggest_busy", None) if self.section is not None else None

    def _label_now(self):
        if getattr(self, "_words_label", None) is not None:
            return self._words_label
        return getattr(self.section, "suggest_words", None) if self.section is not None else None

    def _busy(self, on: bool, words: str) -> None:
        """The bar and the words beside the button: the engine's stage and percentage while it works, the outcome
        after (W109)."""
        bar, label = self._bar_now(), self._label_now()
        if bar is None or label is None:
            return
        if on:
            bar.begin()
        else:
            bar.end()
        tell(label, words)
        label.setVisible(bool(words))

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

        from .layer_groups import (
            MESH,
            SLOT_BANKS,
            SLOT_CRESTS,
            SLOT_STREAMS,
            SLOT_SUGGEST,
            STRUCTURES,
            add_layer,
            clear_slot,
            input_group,
            model_name,
        )

        part = getattr(self, "part", ALL)
        model = model_name(self.dock.panel.folder.filePath())
        # each part replaces only its own last layers (his word of 2026-12-01); all three replace every one of them
        cleared = {ALL: (SLOT_SUGGEST, SLOT_STREAMS, SLOT_BANKS, SLOT_CRESTS), STREAMS: (SLOT_STREAMS,),
                   BANKS: (SLOT_BANKS,), CRESTS: (SLOT_CRESTS,)}[part]  # fmt: skip
        for slot in cleared:
            clear_slot(model, slot)
        self.layer_ids = [old for old in self.layer_ids if QgsProject.instance().mapLayer(old) is not None]
        reference = QgsVectorLayer.LayerOptions()
        reference.forceReadOnly = True
        thalwegs = lines = None
        if event.get("thalweg_layer"):
            thalwegs = QgsVectorLayer(f"{event['path']}|layername={event['thalweg_layer']}", THALWEG_TITLE, "ogr", reference)
        if event.get("layer"):
            lines = QgsVectorLayer(f"{event['path']}|layername={event['layer']}", layer_title(event), "ogr")
        lines_slot = {BANKS: SLOT_BANKS, CRESTS: SLOT_CRESTS}.get(part, SLOT_SUGGEST)
        lines_group = STRUCTURES if part == CRESTS else MESH  # crests are Structures' lines
        placed = ((thalwegs, style_thalwegs, SLOT_STREAMS, MESH), (lines, style_breaklines, lines_slot, lines_group))
        for layer, style, slot, where in placed:
            if layer is None or not layer.isValid():
                continue
            style(layer)
            add_layer(input_group(model, where), layer, slot, index=0)
            self.layer_ids.append(layer.id())
        if lines is not None and lines.isValid():
            lines.startEditing()
        if thalwegs is not None and thalwegs.isValid():
            self._streams_found(thalwegs)
        self._fill_table(thalwegs, lines if part != CRESTS else None)

    def _streams_found(self, thalwegs) -> None:
        """New streams guide what follows: the banks and crests read them, and the aligned mesh when none is chosen."""
        mesh = getattr(self.dock, "mesh", None)
        if mesh is None:
            return
        if getattr(mesh, "banks_from", None) is not None:
            mesh.banks_from.setLayer(thalwegs)
        if mesh.corridor_layer.currentLayer() is None:
            mesh.corridor_layer.setLayer(thalwegs)

    def _fill_table(self, thalwegs, lines) -> None:
        """Suggest fills the Mesh lines table (W109): its streams as found, each going to the run through the file as
        before until its row is edited; its banks and crests as Not used. The last suggestion's rows go."""
        from .stream_rows import OFF, STREAM

        table = getattr(self.section, "streams", None)
        if table is None:
            return
        part = getattr(self, "part", ALL)
        made = {ALL: {STREAMS, BANKS, ALL}, STREAMS: {STREAMS}, BANKS: {BANKS}, CRESTS: set()}[part]
        old = [key for key, how in table.layers.items() if how.get("suggest") is True or how.get("suggest") in made]
        for layer_id in old:  # a suggestion made before the split (True) is replaced by any part
            table.remove_layer(layer_id)
        for layer, kind, found, tag in ((thalwegs, STREAM, True, STREAMS), (lines, OFF, False, ALL if part == ALL else BANKS)):
            if layer is not None and layer.isValid():
                table.add_layer(layer, kind, found)
                table.layers[layer.id()]["suggest"] = tag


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


def suggest_breaklines(section, part: str = ALL, bar=None, words=None) -> None:
    """What a Suggest button does: the Mesh section's three (all, streams, banks) and Structures' crests. One
    suggestion at a time per dock, whichever section asked."""
    dock = dock_of(section)
    if dock is None:
        return
    mesh = getattr(dock, "mesh", section)
    suggester = getattr(mesh, "suggester", None)
    if suggester is None or suggester.dock is not dock:
        suggester = mesh.suggester = Suggester(dock, mesh)
    suggester.start(part, bar, words)
