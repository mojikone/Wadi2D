# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The domain from an outline (W101 item 5): Terrain's buttons run ``wadi2d domain`` and load the result.

Complete upstream adds what drains in and removes nothing; Trim to the catchments also cuts back what drains away
across a side edge (W107); Align to catchments snaps the edge to polygons. The rough outline, the kept edges and the
catchments are written as GeoJSON in the DEM's CRS beside a job of the terrain and the boundary lines, in a folder
beside the run folder (a new one each time; never beside a run folder that does not exist, W107); the domain the
engine writes is loaded under the model's Inputs > Terrain with what changed, and chosen as Terrain's domain. The
engine works out the domain; this side writes, asks, loads and says.
"""

from __future__ import annotations

import json
from pathlib import Path

from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsFillSymbol,
    QgsProject,
    QgsRendererCategory,
    QgsSingleSymbolRenderer,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QObject

from . import settings
from .brief import tell
from .domain_rows import (
    ALIGN,
    CATCHMENTS_FILE,
    CHANGES_LAYER,
    COMPLETE,
    DOMAIN_LAYER,
    KEEP_FILE,
    MEMORY_PROVIDER,
    OUTFLOW_KIND,
    OUTLINE_FILE,
    TIMEOUT_S,
    TRIM,
    WORKING,
    align_source,
    domain_args,
    domain_folder,
    domain_problems,
    domain_words,
    leaving_words,
    outflow_name,
    parse_domain,
    scratch_words,
)
from .engine_process import EngineQuery
from .job_builder import LayerError, domain_job, layer_features, raster_path, write_geojson, write_job
from .layer_groups import TERRAIN, add_layer, clear_slot, input_group, model_name
from .protocol import engine_error_text, exit_message

SLOT_DOMAIN = "domain from outline"
"""The layers of the last completion or alignment: the next one replaces them, a layer moved out of the group stays."""
TITLES = {
    COMPLETE: "Domain completed upstream", TRIM: "Domain trimmed to the catchments", ALIGN: "Domain aligned to the catchments",
}  # fmt: skip
CHANGE_COLOURS = {
    "added": ("#2e9d4a", "Added: draining in"),
    "removed": ("#d0342c", "Removed by the trim: draining away across a side edge"),
    "drains elsewhere": ("#e0a11e", "Drains elsewhere: kept, Trim to the catchments would remove it"),
    "not added": ("#8a8a8a", "Not added: across a kept edge"),
    "rim removed": ("#d0342c", "Rim removed: outside the catchments"),
    "gap added": ("#2e9d4a", "Gap added: inside the catchments"),
}


def style_domain(layer) -> None:
    symbol = QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "#1a5f9a", "outline_width": "0.6"})
    layer.setRenderer(QgsSingleSymbolRenderer(symbol))


def style_changes(layer) -> None:
    categories = [
        QgsRendererCategory(kind, QgsFillSymbol.createSimple({"color": colour, "outline_style": "no"}), words)
        for kind, (colour, words) in CHANGE_COLOURS.items()
    ]
    layer.setRenderer(QgsCategorizedSymbolRenderer("kind", categories))
    layer.setOpacity(0.55)


class DomainLinks(QObject):
    """Terrain's Complete upstream, Trim to the catchments and Align to catchments."""

    def __init__(self, dock) -> None:
        super().__init__(dock)
        self.dock = dock
        self.query: EngineQuery | None = None
        self.folder: Path | None = None
        self.layers: list = []
        terrain = dock.terrain
        terrain.complete_button.clicked.connect(lambda: self.start(COMPLETE))
        terrain.trim_button.clicked.connect(lambda: self.start(TRIM))
        terrain.align_button.clicked.connect(lambda: self.start(ALIGN))
        terrain.outflow_button.clicked.connect(self.add_outflows)
        self.leaving: list[dict] = []
        self._before = ""
        """What is said ahead of the result: where the domain went when not beside the run folder (W107)."""
        self._scratch: list[tuple[str, str]] = []

    def _say(self, text: str) -> None:
        tell(self.dock.terrain.outline_words, text)

    def _buttons(self, on: bool) -> None:
        self.dock.terrain.complete_button.setEnabled(on)
        self.dock.terrain.trim_button.setEnabled(on)
        self.dock.terrain.align_button.setEnabled(on)

    def start(self, mode: str) -> None:
        terrain = self.dock.terrain
        if self.query is not None:
            self._say("A domain is already being made.")
            return
        dem, outline = terrain.dem_layer(), terrain.outline.currentLayer()
        catchments, keep = terrain.outline_catchments.currentLayer(), terrain.outline_keep.currentLayer()
        domain = terrain.domain.currentLayer()
        found = domain_problems(
            mode, dem is not None and raster_path(dem) is not None, outline is not None, catchments is not None,
            domain is not None,
        )  # fmt: skip
        if found:
            self._say(" ".join(found))
            return
        working = WORKING[mode]
        if mode == ALIGN:  # W106: Terrain's domain (the completed one), else the rough outline, said in words
            which, working = align_source(domain.name() if domain else None, outline.name() if outline else None)
            outline = domain if which == "domain" else outline
        try:
            values: dict = {}
            for section in self.dock.sections:
                values.update(section.values(dem.crs()))
            folder, self._before = domain_folder(
                self.dock.panel.folder.filePath(), self.dock.model_bar.run_folder.filePath(), QgsProject.instance().absolutePath()
            )
            crs = values["crs"]
            outline_file = write_geojson(folder / OUTLINE_FILE, layer_features(outline, dem.crs(), {}), crs)
            keep_file = write_geojson(folder / KEEP_FILE, layer_features(keep, dem.crs(), {}), crs) if keep else None
            align = None
            if mode == ALIGN:
                align = write_geojson(folder / CATCHMENTS_FILE, layer_features(catchments, dem.crs(), {}), crs)
            job = write_job(domain_job(values, folder), folder)
        except (LayerError, OSError) as error:
            self._say(str(error))
            return
        self.folder = folder
        roles = (("rough outline", outline), ("kept-edge layer", keep)) if mode != ALIGN else (("outline", outline), ("catchment layer", catchments))
        self._scratch = [(role, layer.name()) for role, layer in roles if layer is not None and layer.providerType() == MEMORY_PROVIDER]
        self._buttons(False)
        self._say(f"{self._before} {working}".strip())
        pressed = {COMPLETE: terrain.complete_button, TRIM: terrain.trim_button, ALIGN: terrain.align_button}.get(mode)
        terrain.outline_busy.begin(button=pressed)
        self.query = EngineQuery(settings.engine_text(), self)
        self.query.progress.connect(terrain.outline_busy.step)
        terrain.outline_busy.watch(self.query)  # a click on the bar cancels it
        self.query.done.connect(lambda code, out, err: self._done(mode, code, out, err))
        self.query.start(domain_args(job, folder, outline_file, keep_file, align, trim=mode == TRIM), TIMEOUT_S)

    def _done(self, mode: str, code: int, out: str, err: str) -> None:
        self.query = None
        self.dock.terrain.outline_busy.end()
        self._buttons(True)
        event = parse_domain(out) if code == 0 else None
        if event is None:
            self._say(f"{self._before} The domain was not made. {exit_message(code)} {engine_error_text(err)}".strip())
            return
        report = json.loads(Path(event["report"]).read_text(encoding="utf-8"))
        self.layers = self.load(mode, event, report)
        self.leaving = list(report.get("leaving") or [])  # W106: streams out through closed edges
        button = self.dock.terrain.outflow_button
        button.setText(f"Add {len(self.leaving)} outflow line{'s' if len(self.leaving) != 1 else ''} there")
        button.setVisible(bool(self.leaving))
        before = f"{self._before} " if self._before else ""
        self._say(before + domain_words(report) + leaving_words(self.leaving) + scratch_words(self._scratch, self.folder))

    def add_outflows(self) -> list[str]:
        """The outflow lines of the last domain, along its edge, added to the Boundaries layer: a new memory layer in
        Inputs > Boundaries when there is none. Each line's kind is normal depth; its slope is the table's to check."""
        from qgis.core import QgsFeature, QgsGeometry, QgsPointXY

        if not self.leaving:
            return []
        layer = self.dock.boundaries.layer.currentLayer()
        dem = self.dock.terrain.dem_layer()
        if layer is None:
            layer = QgsVectorLayer("LineString?field=name:string&field=kind:string&field=value:double", "Boundary lines", "memory")
            if dem is not None:
                layer.setCrs(dem.crs())
            from .layer_groups import BOUNDARIES

            add_layer(input_group(model_name(self.dock.panel.folder.filePath()), BOUNDARIES), layer, "boundary lines", index=0)
            self.dock.boundaries.layer.setLayer(layer)
        names = layer.fields().names()
        added = []
        features = []
        for row in self.leaving:
            feature = QgsFeature(layer.fields())
            feature.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in row["coordinates"]]))
            if "name" in names:
                feature.setAttribute("name", outflow_name(row))
            if "kind" in names:
                feature.setAttribute("kind", OUTFLOW_KIND)
            features.append(feature)
            added.append(outflow_name(row))
        if layer.isEditable():
            layer.addFeatures(features)
        else:
            layer.dataProvider().addFeatures(features)
            layer.updateExtents()
        layer.triggerRepaint()
        layer.dataChanged.emit()  # the Boundaries table watches it and lists the new lines
        self.leaving = []
        self.dock.terrain.outflow_button.hide()
        self._say(
            f"Added to {layer.name()}: {', '.join(added)}, normal depth; check each slope in the Boundaries table."
        )
        return added

    def load(self, mode: str, event: dict, report: dict) -> list:
        """The domain and what changed, under the model's Inputs > Terrain, the domain chosen in Terrain."""
        model = model_name(self.dock.panel.folder.filePath())
        clear_slot(model, SLOT_DOMAIN)
        group = input_group(model, TERRAIN)
        title = f"{TITLES[mode]}, {report['domain_km2']:,.2f} km2"
        # from the GeoPackage, which names its CRS; the GeoJSON beside it names none and would read as degrees
        domain = QgsVectorLayer(f"{event['layers']}|layername={DOMAIN_LAYER}", title, "ogr")
        changes = QgsVectorLayer(f"{event['layers']}|layername={CHANGES_LAYER}", f"{TITLES[mode]}: what changed", "ogr")
        shown = []
        for layer, style in ((changes, style_changes), (domain, style_domain)):
            if layer.isValid():
                style(layer)
                add_layer(group, layer, SLOT_DOMAIN, index=0)
                shown.append(layer)
        if domain.isValid():
            self.dock.terrain.domain.setLayer(domain)
        return shown


__all__ = ["SLOT_DOMAIN", "DomainLinks"]
