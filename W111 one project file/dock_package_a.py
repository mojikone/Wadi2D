"""W111 phase 3 through the real dock, part A: Package project. A saved project with one input outside its folder,
a run; Package lists the outside path, Copy them in, the project saved, two zips (with and without results.h5).
Part B (dock_package_b.py) opens the unzipped project in another QGIS after the original folder is moved away.

Run: powershell -File tests/dock/run_check.ps1 "W111 one project file/dock_package_a.py" <throwaway folder> -Name w111pa
"""

import json
import os
import shutil
import zipfile
from pathlib import Path

ROOT = Path(os.environ.get("W111_PACKAGE", r"C:\w111_dock\w111_package"))
PROJECT = ROOT / "Packed project"
OUTSIDE = ROOT / "outside the project"
DEM_5M = Path(r"D:\Mojtaba\Renardet\2224 WS11\Batinah\Block 2\Hydrology\Terrain\GGC_2_MERGE_HDSM_5.tif")


def scenario(h):
    from osgeo import gdal
    from qgis.core import QgsProject

    h.VENV = Path(r"D:\Mojtaba\Renardet\Wadi2D\.venv\Scripts\python.exe")
    if ROOT.exists():
        shutil.rmtree(ROOT)
    ground = h.Bidah()
    data = PROJECT / "data"
    data.mkdir(parents=True)
    OUTSIDE.mkdir(parents=True)
    e = ground.domain.extent()
    gdal.Translate(str(data / "dem.tif"), str(DEM_5M), projWin=[e.xMinimum() - 300, e.yMaximum() + 300, e.xMaximum() + 300, e.yMinimum() - 300])
    (data / "domain.geojson").write_text((h.VALIDATION / "domain_Bidah03.geojson").read_text(encoding="utf-8"), encoding="utf-8")
    crs = {"type": "name", "properties": {"name": "EPSG:32640"}}
    lines = [h.line(k["coordinates"], kind="normal", value=0.01) for k in ground.outlets_data]
    (OUTSIDE / "outlets.geojson").write_text(json.dumps({"type": "FeatureCollection", "crs": crs, "features": lines}), encoding="utf-8")
    project = QgsProject.instance()
    for layer in list(project.mapLayers().values()):
        project.removeMapLayer(layer.id())
    dem = h.add_raster(data / "dem.tif", "dem")
    dom = h.add_vector(data / "domain.geojson", "domain", dem.crs())
    outs = h.add_vector(OUTSIDE / "outlets.geojson", "outlets", dem.crs())
    project.setCrs(dem.crs())
    qgz = PROJECT / "Packed project.qgz"
    h.check("project saved", project.write(str(qgz)))
    dock = yield from h.open_dock()
    t, hy = dock.terrain, dock.hydrology
    hy.folder.setFilePath("")
    t.dem.setLayer(dem)
    t.dx.setValue(20.0)
    t.domain.setLayer(dom)
    hy.rain.setValue(40.0)
    hy.hours.setValue(0.25)
    dock.boundaries.layer.setLayer(outs)
    dock.points.layer.setLayer(None)
    dock.panel.duration.setValue(0.5)
    dock.panel.pixels.setChecked(True)
    dock.panel.folder.setFilePath(str(PROJECT / "runs" / "2D"))
    yield from h.run(dock)
    run = PROJECT / "runs" / "2D"
    h.check("the run finished", h.events(run, "done")[-1].get("code") == 0)
    job = json.loads((run / "job.json").read_text(encoding="utf-8"))
    h.check("the job names its DEM relative", job["terrain"]["dem"] == "../../data/dem.tif", job["terrain"]["dem"])

    links, box = dock.package_links, dock.model_bar.package
    h.log("=== 1 Package refuses a project with changes not saved, then lists the path outside")
    dock.model.keep()
    project.setDirty(True)
    box.package_button.click()
    h.check("a project with changes not saved is refused", "save it first" in box.message.text(), box.message.text())
    h.check("project saved", project.write(str(qgz)))
    box.package_button.click()
    h.log(f"package box: {box.message.text()}")
    h.check("the path outside the project is listed first", "outlets.geojson" in box.message.text() and box.copy_button.isEnabled(), box.message.text())
    h.check("the button offers to package without them", box.package_button.text() == "Package without them")
    h.check("the run is listed to go in", box.runs.count() == 1 and "2D / 2D" in box.runs.item(0).text(), [box.runs.item(i).text() for i in range(box.runs.count())])

    h.log("=== 2 Copy them in: a copy in external/, the layer pointed at it")
    moved = links.copy_in()
    h.check("copied into external", (PROJECT / "external" / "outlets.geojson").is_file(), moved)
    h.check("the outlets layer names the copy", Path(outs.source().split("|")[0]).resolve() == (PROJECT / "external" / "outlets.geojson").resolve(), outs.source())
    h.check("project saved", project.write(str(qgz)))
    entry = json.loads((PROJECT / "Packed project.wadi2d.json").read_text(encoding="utf-8"))
    held = entry["models"][0]["doc"]["sections"]["boundaries"]["widgets"]["layer"]["source"]
    h.check("the readable copy names the copy relative", held.startswith("./external/outlets.geojson"), held)

    h.log("=== 3 the zip, with results.h5 on the tick")
    box.with_results.setChecked(True)
    target = ROOT / "with results.zip"
    box.target.setFilePath(str(target))
    box.package_button.click()
    yield lambda: links.task is None and "Packaged" in box.message.text() or "stopped" in box.message.text()
    h.log(f"package box: {box.message.text()}")
    with zipfile.ZipFile(target) as z:
        names = set(z.namelist())
    top = "Packed project/"
    h.check("the zip holds the project, its readable copy, its inputs and the copied input", {top + "Packed project.qgz", top + "Packed project.wadi2d.json", top + "data/dem.tif", top + "external/outlets.geojson"} <= names, sorted(names)[:12])
    h.check("and the run with its rasters and results.h5", top + "runs/2D/results.h5" in names and any(n.startswith(top + "runs/2D/pixels/") for n in names))
    h.check("never the caches or a checkpoint", not any("wadi2d_cache" in n or n.endswith("checkpoint.h5") for n in names))
    box.with_results.setChecked(False)
    small = ROOT / "rasters only.zip"
    box.target.setFilePath(str(small))
    box.package_button.click()
    yield lambda: links.task is None and "Packaged" in box.message.text() and str(small) in box.message.text()
    with zipfile.ZipFile(small) as z:
        names = set(z.namelist())
    h.check("by default no results.h5, the rasters in", top + "runs/2D/results.h5" not in names and any(n.startswith(top + "runs/2D/pixels/") for n in names))
    h.log(f"sizes: with results {target.stat().st_size / 1e6:.1f} MB, rasters only {small.stat().st_size / 1e6:.1f} MB")
