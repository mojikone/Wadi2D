"""W111 phase 1 through the real dock, part B: the project of part A after its folder was moved, opened in another
QGIS: the model back in the dock, the run opened, its maps drawn by the engine from the moved folder, a new run.

Run: powershell -File tests/dock/run_check.ps1 "W111 one project file/dock_portable_b.py" <throwaway folder> -Name w111b
"""

import json
import os
from pathlib import Path

MOVED = Path(os.environ.get("W111_MOVED", r"C:\w111_dock\w111_moved\Bidah project moved"))
OLD = Path(os.environ.get("W111_PROJECT", r"C:\w111_dock\w111_project\Bidah project"))


def scenario(h):
    from qgis.core import QgsProject, QgsRectangle

    h.VENV = Path(r"D:\Mojtaba\Renardet\Wadi2D\.venv\Scripts\python.exe")
    h.check("the old project folder is gone", not OLD.exists(), str(OLD))
    dock = yield from h.open_dock(all_sections=False)
    project = QgsProject.instance()
    qgz = MOVED / "Bidah project.qgz"

    h.log("=== 1 the moved project opens with its model in the dock")
    h.check("project read", project.read(str(qgz)), str(qgz))
    yield lambda: True
    said = dock.model_bar.message.text()
    h.log(f"model box: {said}")
    h.check("nothing the model could not restore", "Could not be restored" not in said, said)
    dem = dock.terrain.dem_layer()
    h.check("the DEM is the moved project's", dem is not None and Path(dem.source()).resolve() == (MOVED / "data" / "dem.tif").resolve(), dem.source() if dem else None)
    folder = dock.panel.folder.filePath()
    h.check("the output folder is the moved one", Path(folder).resolve() == (MOVED / "runs" / "bidah").resolve(), folder)
    domain = dock.terrain.domain.currentLayer()
    h.check("the domain layer is the moved one", domain is not None and Path(domain.source().split("|")[0]).resolve() == (MOVED / "data" / "domain.geojson").resolve(), domain.source() if domain else None)

    h.log("=== 2 Open run on the moved run folder")
    run = MOVED / "runs" / "bidah"
    dock.model_bar.run_folder.setFilePath(str(run))
    dock.model_bar.open_run_button.click()
    yield lambda: True
    said = dock.model_bar.message.text()
    h.log(f"model box: {said}")
    h.check("the run's model is in the dock", "is in the dock" in said and "Could not be restored" not in said, said)
    dock.model_bar.scenarios.setCurrentIndex(max(dock.model_bar.scenarios.findText("first"), 0))
    dock.model_bar.open_button.click()
    yield lambda: True
    said = dock.model_bar.message.text()
    h.check("the scenario file joins as a model with everything restored", "Model first is in the dock" in dock.models_bar.message.text() and "Could not be restored" not in dock.models_bar.message.text(), dock.models_bar.message.text())

    h.log("=== 3 the engine draws the moved run's maps at the pixel (it reads config.resolved.json and the DEM)")
    panel = dock.panel
    panel.folder.setFilePath(str(run))
    yield lambda: panel.pixel_frames_button.isEnabled()
    panel.pixel_frames_button.click()
    yield lambda: panel.pixel_frames_button.isEnabled() and "Starting" not in panel.message.text()
    h.log(f"dock: {panel.message.text()}")
    layers = [ly for ly in project.mapLayers().values() if ly.providerType() == "wadi2d_slider"]
    h.check("the pixel slider layer", bool(layers) and layers[0].isValid(), [ly.name() for ly in layers])
    if layers:
        import struct

        from qgis.utils import iface

        from wadi2d_qgis import render_client

        provider = layers[0].dataProvider()
        frames = provider.info["frames_s"]
        extent = dock.terrain.domain.currentLayer().extent()
        box = [extent.xMinimum(), extent.yMinimum(), extent.xMaximum(), extent.yMaximum()]
        head, payload = render_client.existing(run).ask(
            {"op": "values", "t": frames[-1], "extent": box, "width": 300, "height": 300, "field": "depth", "nodata": -1.0}
        )
        wet = sum(1 for v in struct.unpack(f"{300 * 300}f", payload) if v > 0.0)
        h.log(f"renderer: {head}, {len(frames)} frames, {wet} wet pixels of 90,000 at the last map")
        h.check("the engine drew wet pixels from the moved folder", wet > 100, wet)
        values = struct.unpack(f"{300 * 300}f", payload)
        deepest = max(range(len(values)), key=values.__getitem__)
        row, col = divmod(deepest, 300)
        cx = box[0] + (col + 0.5) * (box[2] - box[0]) / 300
        cy = box[3] - (row + 0.5) * (box[3] - box[1]) / 300
        near = [cx - 150.0, cy - 150.0, cx + 150.0, cy + 150.0]
        head, payload = render_client.existing(run).ask(
            {"op": "values", "t": frames[-1], "extent": near, "width": 300, "height": 300, "field": "depth", "nodata": -1.0}
        )
        fine = sum(1 for v in struct.unpack(f"{300 * 300}f", payload) if v > 0.0)
        h.log(f"renderer near the deepest water: {head}, {fine} wet pixels")
        h.check("and at the pixel, the moved DEM read", head.get("detail") == "pixel" and fine > 100, (head.get("detail"), fine))
        iface.mapCanvas().temporalController().setCurrentFrameNumber(len(frames) - 1)
        block = provider.block(1, QgsRectangle(extent), 300, 300)
        shown = sum(1 for r in range(300) for c in range(300) if block.value(r, c) > 0.0)
        h.check("and the layer shows them on the slider", shown > 100, shown)

    h.log("=== 4 a new run in the moved project")
    yield from h.run(dock)
    runs = sorted((MOVED / "runs").glob("bidah*"))
    newest = max(runs, key=lambda p: p.stat().st_mtime)
    done = h.events(newest, "done")
    h.check("a new run finished in the moved project", newest != run and bool(done) and done[-1].get("code") == 0, (newest.name, done[-1] if done else panel.message.text()))
    job = json.loads((newest / "job.json").read_text(encoding="utf-8"))
    h.check("its job is relative too", job["terrain"]["dem"] == "../../data/dem.tif", job["terrain"]["dem"])
