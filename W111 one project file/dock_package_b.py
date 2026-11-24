"""W111 phase 3 through the real dock, part B: the zip of part A unzipped elsewhere, the original folder and the outside
input moved away, opened in another QGIS: the model and its run in the dock, the run's maps drawn from the unzipped
folder.

Run: powershell -File tests/dock/run_check.ps1 "W111 one project file/dock_package_b.py" <throwaway folder> -Name w111pb
"""

import os
import struct
from pathlib import Path

ROOT = Path(os.environ.get("W111_PACKAGE", r"C:\w111_dock\w111_package"))
UNZIPPED = Path(os.environ.get("W111_UNZIPPED", r"C:\w111_dock\w111_unzipped")) / "Packed project"


def scenario(h):
    from qgis.core import QgsProject

    h.VENV = Path(r"D:\Mojtaba\Renardet\Wadi2D\.venv\Scripts\python.exe")
    h.check("the original project and the outside input are gone", not (ROOT / "Packed project").exists() and not (ROOT / "outside the project").exists())
    dock = yield from h.open_dock(all_sections=False)
    project = QgsProject.instance()
    h.check("the unzipped project opens", project.read(str(UNZIPPED / "Packed project.qgz")))
    yield lambda: True
    said = dock.model_bar.message.text()
    h.check("its model is in the dock, nothing unrestored", "Could not be restored" not in said, said)
    names = [dock.models_bar.pick.itemText(i) for i in range(dock.models_bar.pick.count())]
    h.check("its model listed", names == ["2D"], names)
    dem = dock.terrain.dem_layer()
    h.check("the DEM is the unzipped one", dem is not None and Path(dem.source()).resolve() == (UNZIPPED / "data" / "dem.tif").resolve(), dem.source() if dem else None)
    outs = dock.boundaries.layer.currentLayer()
    h.check("the copied input is the unzipped one", outs is not None and Path(outs.source().split("|")[0]).resolve() == (UNZIPPED / "external" / "outlets.geojson").resolve(), outs.source() if outs else None)
    run = UNZIPPED / "runs" / "2D"
    runs = [str(r) for _m, r, _p in dock.model.index_runs()]
    h.check("its run registered at the unzipped place", [Path(r).resolve() for r in runs] == [run.resolve()], runs)

    panel = dock.panel
    panel.folder.setFilePath(str(run))
    yield lambda: panel.pixel_frames_button.isEnabled()
    panel.pixel_frames_button.click()
    yield lambda: panel.pixel_frames_button.isEnabled() and "Starting" not in panel.message.text()
    from wadi2d_qgis import render_client

    layers = [ly for ly in project.mapLayers().values() if ly.providerType() == "wadi2d_slider"]
    h.check("the pixel slider layer of the unzipped run", bool(layers) and layers[0].isValid())
    if layers:
        frames = layers[0].dataProvider().info["frames_s"]
        extent = dock.terrain.domain.currentLayer().extent()
        c = extent.center()
        box = [c.x() - 1500.0, c.y() - 1500.0, c.x() + 1500.0, c.y() + 1500.0]
        head, payload = render_client.existing(run).ask(
            {"op": "values", "t": frames[-1], "extent": box, "width": 300, "height": 300, "field": "depth", "nodata": -1.0}
        )
        wet = sum(1 for v in struct.unpack(f"{300 * 300}f", payload) if v > 0.0)
        h.log(f"renderer: {head}, {wet} wet pixels")
        h.check("the engine draws the unzipped run", head.get("ok") and wet > 50, (head.get("detail"), wet))
    project.setDirty(False)
