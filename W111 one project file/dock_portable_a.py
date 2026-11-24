"""W111 phase 1 through the real dock, part A: a saved project whose ground and inputs sit in its own folder, a run.
Part B (dock_portable_b.py) opens the project after the folder is moved, in another QGIS.

Run: powershell -File tests/dock/run_check.ps1 "W111 one project file/dock_portable_a.py" <throwaway folder> -Name w111a
The project goes to <throwaway folder>/w111_project (PROJECT below must match), outside both scenarios' own folders.
"""

import json
import os
import zipfile
from pathlib import Path

PROJECT = Path(os.environ.get("W111_PROJECT", r"C:\w111_dock\w111_project\Bidah project"))
DEM_5M = Path(r"D:\Mojtaba\Renardet\2224 WS11\Batinah\Block 2\Hydrology\Terrain\GGC_2_MERGE_HDSM_5.tif")


def _clip(src: Path, dst: Path, extent, margin: float = 300.0) -> None:
    from osgeo import gdal

    gdal.Translate(
        str(dst), str(src),
        projWin=[extent.xMinimum() - margin, extent.yMaximum() + margin, extent.xMaximum() + margin, extent.yMinimum() - margin],
    )  # fmt: skip


def _texts(folder: Path) -> dict[str, str]:
    """Every JSON file the dock and the engine wrote (the engine's cache aside), and the dock's entry inside the .qgz
    (the rest of the .qgs is QGIS's own: its GPS settings name a layer's file absolute)."""
    import re

    found = {str(p.relative_to(folder)): p.read_text(encoding="utf-8") for p in folder.rglob("*.json") if "wadi2d_cache" not in str(p)}
    for qgz in folder.glob("*.qgz"):
        with zipfile.ZipFile(qgz) as z:
            for name in z.namelist():
                if name.endswith(".qgs"):
                    text = z.read(name).decode("utf-8", "replace")
                    found[f"{qgz.name}/{name} (Wadi2D entry)"] = "".join(re.findall(r"<Wadi2D>.*?</Wadi2D>", text, re.DOTALL))
    return found


def scenario(h):
    from qgis.core import QgsProject

    h.VENV = Path(r"D:\Mojtaba\Renardet\Wadi2D\.venv\Scripts\python.exe")
    ground = h.Bidah()  # read-only: only the extent and the outlet lines are taken from it
    data = PROJECT / "data"
    data.mkdir(parents=True, exist_ok=True)
    _clip(DEM_5M, data / "dem.tif", ground.domain.extent())
    domain = json.loads((h.VALIDATION / "domain_Bidah03.geojson").read_text(encoding="utf-8"))
    (data / "domain.geojson").write_text(json.dumps(domain), encoding="utf-8")
    crs = {"type": "name", "properties": {"name": "EPSG:32640"}}
    lines = [h.line(k["coordinates"], kind="normal", value=0.01) for k in ground.outlets_data]
    (data / "outlets.geojson").write_text(json.dumps({"type": "FeatureCollection", "crs": crs, "features": lines}), encoding="utf-8")
    project = QgsProject.instance()
    for layer in list(project.mapLayers().values()):
        project.removeMapLayer(layer.id())
    dem = h.add_raster(data / "dem.tif", "dem")
    dom = h.add_vector(data / "domain.geojson", "domain", dem.crs())
    outs = h.add_vector(data / "outlets.geojson", "outlets", dem.crs())
    project.setCrs(dem.crs())
    h.check("the project's own ground", dem.isValid() and dom.isValid() and outs.isValid() and dom.featureCount() > 0)

    dock = yield from h.open_dock()
    from wadi2d_qgis.model_store import ENTRY_KEY, ENTRY_SCOPE

    h.log("=== 1 the project saved in its folder, a Bidah run into its runs folder")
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
    runs = PROJECT / "runs" / "bidah"
    dock.panel.folder.setFilePath(str(runs))
    qgz = PROJECT / "Bidah project.qgz"
    h.check("project saved", project.write(str(qgz)), str(qgz))
    yield lambda: True
    yield from h.run(dock)
    done = h.events(runs, "done")
    h.check("the run finished", bool(done) and done[-1].get("code") == 0, done[-1] if done else dock.panel.message.text())

    h.log("=== 2 what was written: paths relative to the run folder and the project folder")
    job = json.loads((runs / "job.json").read_text(encoding="utf-8"))
    h.log(f"job paths: dem {job['terrain']['dem']}, domain {job['grid']['domain']}, cache {job['grid']['cache_dir']}")
    h.check("job.json names the DEM relative", job["terrain"]["dem"] == "../../data/dem.tif", job["terrain"]["dem"])
    h.check("its domain and cache relative", job["grid"]["domain"].startswith("./") and job["grid"]["cache_dir"] == "../wadi2d_cache", job["grid"])
    resolved = json.loads((runs / "config.resolved.json").read_text(encoding="utf-8"))
    h.check("config.resolved.json keeps them relative", resolved["terrain"]["dem"] == "../../data/dem.tif", resolved["terrain"]["dem"])
    copy = json.loads((runs / "model.wadi2d.json").read_text(encoding="utf-8"))
    held = copy["sections"]["terrain"]["widgets"]["dem"]["source"]
    h.check("the run's model copy names the DEM relative to the run", held == "../../data/dem.tif", held)
    dock.model.save_scenario("first")
    scen = json.loads((runs / "scenarios" / "first.wadi2d.json").read_text(encoding="utf-8"))
    h.check("a scenario's paths relative to its folder", scen["sections"]["terrain"]["widgets"]["dem"]["source"] == "../../../data/dem.tif", scen["sections"]["terrain"]["widgets"]["dem"]["source"])
    dock.model.keep()
    entry, _found = project.readEntry(ENTRY_SCOPE, ENTRY_KEY, "")
    doc = json.loads(entry)
    doc = doc["models"][0]["doc"] if "models" in doc else doc  # the project index since phase 2
    h.check("the project's copy relative to the .qgz", doc["sections"]["terrain"]["widgets"]["dem"]["source"] == "./data/dem.tif", doc["sections"]["terrain"]["widgets"]["dem"]["source"])
    h.check("the project's copy names the output folder relative", doc["sections"]["run"]["widgets"]["folder"] == "./runs/bidah", doc["sections"]["run"]["widgets"]["folder"])
    h.check("project saved again", project.write(str(qgz)))
    root = str(PROJECT)
    stale = [name for name, text in _texts(PROJECT).items() if root.replace("\\", "/").lower() in text.replace("\\\\", "/").replace("\\", "/").lower()]
    h.log(f"files naming the project folder absolute: {stale}")
    h.check("no file the dock wrote names the project folder absolute", not stale, stale)
