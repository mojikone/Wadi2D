"""W111 phase 2 through the real dock: the project index and the Models bar.

Part 1, Bidah in a throwaway project folder:
- two models, each with its own run, folder and layer group (his test of 2026-11-24);
- New, Rename and Delete;
- the readable copy beside the .qgz, the Results page's runs by model;
- the project reopened with both models;
- a project of format 8 with a scenario file, offered and added as a model.
Part 2: W106's four Block 2 models in one project index, from their runs' model.wadi2d.json (read only, nothing run,
nothing written into W106).

Run: powershell -File tests/dock/run_check.ps1 "W111 one project file/dock_models.py" <throwaway folder> -Name w111m
"""

import json
import os
import shutil
from pathlib import Path

PROJECT = Path(os.environ.get("W111_MODELS", r"C:\w111_dock\w111_models\Two models"))
DEM_5M = Path(r"D:\Mojtaba\Renardet\2224 WS11\Batinah\Block 2\Hydrology\Terrain\GGC_2_MERGE_HDSM_5.tif")
W106 = Path(r"D:\Mojtaba\Renardet\Wadi2D\W106 Block 2 from the dock, gaps fixed\runs")
FOUR = (("2D", "2D", "2d"), ("Lumped", "Lumped", "lumped"), ("HybridLumped", "Hybrid Lumped", "hybrid_lumped"),
        ("Hybrid2D", "Hybrid 2D", "hybrid_2d"))  # fmt: skip


def _ground(h, root: Path):
    from osgeo import gdal

    ground = h.Bidah()
    data = root / "data"
    data.mkdir(parents=True, exist_ok=True)
    e = ground.domain.extent()
    gdal.Translate(str(data / "dem.tif"), str(DEM_5M), projWin=[e.xMinimum() - 300, e.yMaximum() + 300, e.xMaximum() + 300, e.yMinimum() - 300])
    (data / "domain.geojson").write_text((h.VALIDATION / "domain_Bidah03.geojson").read_text(encoding="utf-8"), encoding="utf-8")
    crs = {"type": "name", "properties": {"name": "EPSG:32640"}}
    lines = [h.line(k["coordinates"], kind="normal", value=0.01) for k in ground.outlets_data]
    (data / "outlets.geojson").write_text(json.dumps({"type": "FeatureCollection", "crs": crs, "features": lines}), encoding="utf-8")
    return data


def _setup(h, dock, data, folder: Path, dx: float):
    from qgis.core import QgsProject

    project = QgsProject.instance()
    find = lambda name: next(ly for ly in project.mapLayers().values() if ly.name() == name)  # noqa: E731
    t, hy = dock.terrain, dock.hydrology
    hy.folder.setFilePath("")
    t.dem.setLayer(find("dem"))
    t.dx.setValue(dx)
    t.domain.setLayer(find("domain"))
    hy.rain.setValue(40.0)
    hy.hours.setValue(0.25)
    dock.boundaries.layer.setLayer(find("outlets"))
    dock.points.layer.setLayer(None)
    dock.panel.duration.setValue(0.5)
    dock.panel.pixels.setChecked(False)
    dock.panel.folder.setFilePath(str(folder))


def scenario(h):
    from qgis.core import QgsProject

    h.VENV = Path(r"D:\Mojtaba\Renardet\Wadi2D\.venv\Scripts\python.exe")
    if PROJECT.exists():
        shutil.rmtree(PROJECT)
    data = _ground(h, PROJECT)
    project = QgsProject.instance()
    for layer in list(project.mapLayers().values()):
        project.removeMapLayer(layer.id())
    dem = h.add_raster(data / "dem.tif", "dem")
    h.add_vector(data / "domain.geojson", "domain", dem.crs())
    h.add_vector(data / "outlets.geojson", "outlets", dem.crs())
    project.setCrs(dem.crs())
    qgz = PROJECT / "Two models.qgz"
    h.check("project saved", project.write(str(qgz)))
    dock = yield from h.open_dock()
    from wadi2d_qgis import project_index
    from wadi2d_qgis.layer_groups import find_model, model_name

    bar, links = dock.models_bar, dock.model
    names = lambda: [bar.pick.itemText(i) for i in range(bar.pick.count())]  # noqa: E731

    h.log("=== 1 one model, named after its folder until it is given a name; the next run's target said before Run")
    h.check("one model to start", bar.pick.count() == 1, names())
    _setup(h, dock, data, PROJECT / "runs" / "2D", 20.0)
    links.keep()
    h.check("the unnamed model follows its folder", names() == ["2D"], names())
    h.check("the bar says where the next run goes", "runs/2D" in bar.target.text().replace("\\", "/") and "Wadi2D \u2013 2D" in bar.target.text(), bar.target.text())
    yield from h.run(dock)
    run_a = PROJECT / "runs" / "2D"
    h.check("run 1 finished", h.events(run_a, "done")[-1].get("code") == 0)
    h.check("its results in the group Wadi2D \u2013 2D", find_model("2D") is not None and h.group_of("Wadi2D \u2013 2D") is not None)
    h.check("the run is the model's", [str(r) for r in project_index.current(links.index)["runs"]] == [str(run_a)], project_index.current(links.index)["runs"])

    h.log("=== 2 Duplicate: a second model with its own folder and group; his case, a folder left from another model")
    bar.name.setText("2D fine")
    bar.duplicate_button.click()
    yield lambda: True
    h.check("two models, the copy shown", names() == ["2D", "2D fine"] and bar.pick.currentText() == "2D fine", (names(), bar.pick.currentText()))
    folder = Path(dock.panel.folder.filePath())
    h.check("the copy's runs go to a folder of its own", folder.name == "2D fine" and folder.parent == PROJECT / "runs", str(folder))
    h.check("the bar names its group", "Wadi2D \u2013 2D fine" in bar.target.text(), bar.target.text())
    dock.terrain.dx.setValue(10.0)
    yield from h.run(dock)
    run_b = PROJECT / "runs" / "2D fine"
    h.check("run 2 finished", h.events(run_b, "done")[-1].get("code") == 0)
    h.check("its results in the group Wadi2D \u2013 2D fine", h.group_of("Wadi2D \u2013 2D fine") is not None)
    first = h.group_of("Wadi2D \u2013 2D")
    kids = [c.name() for c in first.children()] if first is not None else []
    h.check("the first model's group keeps only its own run", "Results \u2013 2D" in kids and not any("fine" in k for k in kids), kids)
    dock.panel.folder.setFilePath(str(PROJECT / "runs" / "2D"))  # his case: the folder of another model in Run
    links.keep()
    h.check("a named model's group is its name, whatever the folder says", model_name(dock.panel.folder.filePath()) == "2D fine" and "Wadi2D \u2013 2D fine" in bar.target.text(), (model_name(dock.panel.folder.filePath()), bar.target.text()))
    dock.panel.folder.setFilePath(str(run_b))

    h.log("=== 3 picking a model puts it in the dock and opens its group")
    bar.pick.setCurrentIndex(bar.pick.findText("2D"))
    bar.pick.activated.emit(bar.pick.findText("2D"))
    yield lambda: True
    h.check("model 2D back: 20 m and its folder", dock.terrain.dx.value() == 20.0 and Path(dock.panel.folder.filePath()) == run_a, (dock.terrain.dx.value(), dock.panel.folder.filePath()))
    h.check("its group expanded", first is not None and first.isExpanded())
    h.check("nothing lost on the way", "Could not be restored" not in bar.message.text(), bar.message.text())
    bar.pick.activated.emit(bar.pick.findText("2D fine"))
    yield lambda: True
    h.check("model 2D fine back: 10 m", dock.terrain.dx.value() == 10.0, dock.terrain.dx.value())

    h.log("=== 4 New, Rename, Delete")
    bar.name.setText("Spare")
    bar.new_button.click()
    yield lambda: True
    h.check("New: a model at the defaults with a runs folder of its own", bar.pick.currentText() == "Spare" and Path(dock.panel.folder.filePath()) == PROJECT / "runs" / "Spare", (bar.pick.currentText(), dock.panel.folder.filePath(), bar.message.text()))
    bar.name.setText("Spare two")
    bar.rename_button.click()
    yield lambda: True
    h.check("Rename", names() == ["2D", "2D fine", "Spare two"], names())
    bar.delete_button.click()
    yield lambda: True
    h.check("Delete leaves two, the first in the dock", names() == ["2D", "2D fine"] and bar.pick.currentText() == "2D", (names(), bar.message.text()))
    h.check("its folders untouched", run_a.is_dir() and run_b.is_dir())

    h.log("=== 5 the Results page lists the runs by model")
    dock.results_links.open(run_a)
    labels = [dock.results_page.runs.item(i).text() for i in range(dock.results_page.runs.count())]
    h.check("runs by model", "2D / 2D" in labels and "2D fine / 2D fine" in labels, labels)
    dock.types.show_model()

    h.log("=== 6 saved, the readable copy beside it, reopened")
    h.check("project saved", project.write(str(qgz)))
    copy = PROJECT / "Two models.wadi2d.json"
    held = json.loads(copy.read_text(encoding="utf-8")) if copy.is_file() else {}
    h.check("the readable copy lists both models and their runs relative", [m["name"] for m in held.get("models", [])] == ["2D", "2D fine"] and held["models"][1]["runs"] == ["./runs/2D fine"], [(m["name"], m["runs"]) for m in held.get("models", [])])
    project.clear()
    yield lambda: True
    h.check("project read again", project.read(str(qgz)))
    yield lambda: True
    h.check("both models back, the current one in the dock", names() == ["2D", "2D fine"] and bar.pick.currentText() == "2D" and dock.terrain.dx.value() == 20.0, (names(), bar.pick.currentText(), dock.terrain.dx.value()))

    h.log("=== 7 a project of format 8 and its scenario file: one model, the file offered as a model")
    from wadi2d_qgis import model_doc
    from wadi2d_qgis.model_store import ENTRY_KEY, ENTRY_SCOPE

    doc = links.collect()
    old_folder = PROJECT / "runs" / "old"
    doc = {**json.loads(json.dumps(doc)), "version": 8}
    doc["sections"]["run"]["widgets"]["folder"] = str(old_folder)
    model_doc.write_doc(model_doc.scenario_path(old_folder, "wide"), {**doc, "version": 8})
    old_qgz = PROJECT / "Old format.qgz"
    project.clear()
    yield lambda: True
    for path, name in ((data / "dem.tif", "dem"),):
        h.add_raster(path, name)
    links.ready = False  # saved as an older plugin saved it: the entry is the one model document of format 8
    project.writeEntry(ENTRY_SCOPE, ENTRY_KEY, json.dumps(doc))
    h.check("an old project saved", project.write(str(old_qgz)))
    links.ready = True
    project.clear()
    yield lambda: True
    project.read(str(old_qgz))
    yield lambda: True
    h.check("format 8: one model named after its folder", names() == ["old"], names())
    h.check("an unnamed migrated model: its group still follows its folder", "Wadi2D – old" in bar.target.text(), bar.target.text())
    h.check("the scenario file offered", "Add as model" in dock.model_bar.message.text(), dock.model_bar.message.text())
    dock.model_bar.open_button.click()
    yield lambda: True
    h.check("Add as model: two models", names() == ["old", "wide"] and bar.pick.currentText() == "wide", names())

    h.log("=== 8 W106's four Block 2 models in one project index (read only)")
    project.clear()
    yield lambda: True
    four_qgz = PROJECT / "Block 2 four models.qgz"
    project.write(str(four_qgz))
    first_name = names()[0]
    before = {p: p.stat().st_mtime for name, _n, _t in FOUR for p in (W106 / name).iterdir() if p.is_file()}
    for folder, name, _kind in FOUR:
        links.add_document(W106 / folder / "model.wadi2d.json", name, [W106 / folder])
        yield lambda: True
        h.log(f"{name}: {bar.message.text()[:300]}")
    links.pick(first_name)
    links.delete()
    yield lambda: True
    h.check("the four models listed", names() == [n for _f, n, _t in FOUR], names())
    for folder, name, kind in FOUR:
        links.pick(name)
        yield lambda: True
        shown = links.collect()
        h.check(f"{name}: its type and its folder", shown.get("model_type") == kind and Path(dock.panel.folder.filePath()) == W106 / folder, (shown.get("model_type"), dock.panel.folder.filePath()))
    runs = links.index_runs()
    h.check("each run listed under its model, flagged outside the project", [(m, r.name, p) for m, r, p in runs] == [(n, f, False) for f, n, _t in FOUR], runs)
    h.check("four models saved", project.write(str(four_qgz)))
    project.clear()
    yield lambda: True
    project.read(str(four_qgz))
    yield lambda: True
    h.check("the four come back from the .qgz", names() == [n for _f, n, _t in FOUR], names())
    after = {p: p.stat().st_mtime for p in before}
    h.check("nothing in W106 was written", before == after and not (W106 / "2D_2").exists())
    project.setDirty(False)
