"""W111 phase 2, after dock_models.py: its "Two models" project folder moved, opened in another QGIS. Both models and
both runs come back at the moved place, and the engine draws one of them. Then a dock filled before the project is
saved, saved, and saved again elsewhere (Save As): the entry and the readable copy follow each folder.

Run: powershell -File tests/dock/run_check.ps1 "W111 one project file/dock_models_moved.py" <throwaway folder> -Name w111mm
"""

import json
import os
import struct
from pathlib import Path

OLD = Path(os.environ.get("W111_MODELS", r"C:\w111_dock\w111_models\Two models"))
MOVED = Path(os.environ.get("W111_MODELS_MOVED", r"C:\w111_dock\w111_models_moved\Two models moved"))


def scenario(h):
    from qgis.core import QgsProject

    h.VENV = Path(r"D:\Mojtaba\Renardet\Wadi2D\.venv\Scripts\python.exe")
    h.check("the old project folder is gone", not OLD.exists())
    dock = yield from h.open_dock(all_sections=False)
    from wadi2d_qgis import render_client
    from wadi2d_qgis.model_store import ENTRY_KEY, ENTRY_SCOPE

    project, bar, links = QgsProject.instance(), dock.models_bar, dock.model
    names = lambda: [bar.pick.itemText(i) for i in range(bar.pick.count())]  # noqa: E731

    h.log("=== 1 the moved project: both models, both runs at the moved place")
    h.check("project read", project.read(str(MOVED / "Two models.qgz")))
    yield lambda: True
    h.check("both models", names() == ["2D", "2D fine"], names())
    runs = {m: Path(r) for m, r, _p in links.index_runs()}
    h.check("both runs at the moved place, inside the project", runs == {"2D": MOVED / "runs" / "2D", "2D fine": MOVED / "runs" / "2D fine"} and all(p for _m, _r, p in links.index_runs()), runs)
    bar.pick.activated.emit(bar.pick.findText("2D fine"))
    yield lambda: True
    h.check("2D fine in the dock with its moved folder and DEM", Path(dock.panel.folder.filePath()) == MOVED / "runs" / "2D fine" and Path(dock.terrain.dem_layer().source()).resolve() == (MOVED / "data" / "dem.tif").resolve(), (dock.panel.folder.filePath(), dock.terrain.dem_layer().source()))
    h.check("nothing unrestored", "Could not be restored" not in bar.message.text(), bar.message.text())
    run = MOVED / "runs" / "2D fine"
    panel = dock.panel
    yield lambda: panel.pixel_frames_button.isEnabled()
    panel.pixel_frames_button.click()
    yield lambda: panel.pixel_frames_button.isEnabled() and "Starting" not in panel.message.text()
    layers = [ly for ly in project.mapLayers().values() if ly.providerType() == "wadi2d_slider"]
    if layers:
        frames = layers[0].dataProvider().info["frames_s"]
        e = dock.terrain.domain.currentLayer().extent()
        head, payload = render_client.existing(run).ask(
            {"op": "values", "t": frames[-1], "extent": [e.xMinimum(), e.yMinimum(), e.xMaximum(), e.yMaximum()], "width": 300, "height": 300, "field": "depth", "nodata": -1.0}
        )
        wet = sum(1 for v in struct.unpack(f"{300 * 300}f", payload) if v > 0.0)
        h.log(f"renderer: {head}, {wet} wet pixels")
        h.check("the engine draws the moved run", head.get("ok") and wet > 100, wet)
    else:
        h.check("the pixel slider layer of the moved run", False, panel.message.text())

    h.log("=== 2 a dock filled before the project is saved, saved, then saved elsewhere")
    project.clear()
    yield lambda: True
    dem = h.add_raster(MOVED / "data" / "dem.tif", "dem")
    dock.terrain.dem.setLayer(dem)
    dock.panel.folder.setFilePath(str(MOVED / "runs" / "fresh"))
    links.keep()
    entry, _ = project.readEntry(ENTRY_SCOPE, ENTRY_KEY, "")
    held = json.loads(entry)["models"][0]["doc"]["sections"]["terrain"]["widgets"]["dem"]["source"]
    h.check("unsaved: the entry names the DEM absolute", Path(held).is_absolute(), held)
    first = MOVED / "Fresh.qgz"
    h.check("saved", project.write(str(first)))
    entry, _ = project.readEntry(ENTRY_SCOPE, ENTRY_KEY, "")
    held = json.loads(entry)["models"][0]["doc"]["sections"]["terrain"]["widgets"]["dem"]["source"]
    copy = json.loads((MOVED / "Fresh.wadi2d.json").read_text(encoding="utf-8"))["models"][0]["doc"]["sections"]["terrain"]["widgets"]["dem"]["source"]
    h.check("saved: the entry and the readable copy relative to its folder", held == "./data/dem.tif" and copy == "./data/dem.tif", (held, copy))
    second = MOVED / "elsewhere" / "Fresh again.qgz"
    second.parent.mkdir(exist_ok=True)
    h.check("saved as elsewhere", project.write(str(second)))
    entry, _ = project.readEntry(ENTRY_SCOPE, ENTRY_KEY, "")
    held = json.loads(entry)["models"][0]["doc"]["sections"]["terrain"]["widgets"]["dem"]["source"]
    copy_path = second.with_name("Fresh again.wadi2d.json")
    copy = json.loads(copy_path.read_text(encoding="utf-8"))["models"][0]["doc"]["sections"]["terrain"]["widgets"]["dem"]["source"] if copy_path.is_file() else None
    h.log(f"after Save As: entry {held}, copy {copy}")
    h.check("after Save As both follow the new folder (the DEM now outside it, absolute)", Path(held).is_absolute() and copy == held, (held, copy))
    project.setDirty(False)
