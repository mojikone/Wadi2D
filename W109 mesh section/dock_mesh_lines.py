"""W109 through the real dock: the bars beside the long actions, the Mesh lines table, a line of his own, Build mesh per
line, on Bidah then on Block 2 (W106's completed domain and its Suggest file, read-only).

Run: powershell -File tests/dock/run_check.ps1 "W109 mesh section/dock_mesh_lines.py" <throwaway folder>
"""

import json
from pathlib import Path

W106 = Path(r"D:\Mojtaba\Renardet\Wadi2D\W106 Block 2 from the dock, gaps fixed\runs")
BLOCK2_DEM = Path(r"D:\Mojtaba\Renardet\2224 WS11\Batinah\Block 2\Hydrology\Terrain\GGC_2_MERGE_HDSM.tif")


def scenario(h):
    import time

    from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer
    from qgis.PyQt.QtCore import Qt

    h.VENV = Path(r"D:\Mojtaba\Renardet\Wadi2D\.venv\Scripts\python.exe")
    ground = h.Bidah()
    dock = yield from h.open_dock()
    from wadi2d_qgis.action_bar import BUSY_SUFFIX
    from wadi2d_qgis.sections.stream_table import ACROSS_C, ROWS_C
    from wadi2d_qgis.stream_rows import OFF, STREAM

    m = dock.mesh
    m.setCollapsed(False)
    h.set_rain_job(dock, ground, "w109_bidah", dx=20.0, rain=20.0, hours=0.25, sim_hours=0.25, pixels=False)
    m.set_kind("aligned")

    def watch(bar, button, seen):
        def busy():
            if not bar.isHidden():
                seen["shown"] = True
                seen["max"] = max(seen.get("max", 0), bar.value() if bar.maximum() == 100 else 0)
                if bar.maximum() == 100 and bar.format():
                    seen.setdefault("stages", set()).add(bar.format().split(":")[0])
                seen["busy_text"] = seen.get("busy_text") or button.text().endswith(BUSY_SUFFIX)
            return bar.isHidden()

        return busy

    h.log("=== 1 Suggest breaklines: the bar fills beside its button, the table fills")
    seen: dict = {}
    m.suggest_button.click()
    yield watch(m.suggest_busy, m.suggest_button, seen)
    yield lambda: getattr(m, "suggester", None) is not None and m.suggester.query is None
    h.log(f"Suggest bar: {seen}")
    h.check("the bar showed beside Suggest and filled", seen.get("shown") and seen.get("max", 0) >= 35, seen)
    h.check("it named stages", len(seen.get("stages", ())) >= 2, seen.get("stages"))
    h.check("the button said it was busy and came back", seen.get("busy_text") and m.suggest_button.text() == "Suggest breaklines")
    kinds = {(r.kind, r.found) for r in m.streams.rows}
    h.check("the table holds Suggest's streams as found and its banks and crests as not used", (STREAM, True) in kinds and (OFF, False) in kinds, kinds)
    lines = [ly for ly in QgsProject.instance().mapLayers().values() if ly.name().startswith("Suggested breaklines")][0]
    if lines.isEditable():
        lines.commitChanges()
    m.corridor_layer.setLayer(lines)
    values = m.values(ground.crs)
    h.check("an untouched table writes the job it wrote: no lines of its own", "lines" not in values.get("strips", {}), values.get("strips"))

    h.log("=== 2 his own line: a stream drawn by him, 10 m across, two rows each side")
    thalwegs = [ly for ly in QgsProject.instance().mapLayers().values() if ly.name().startswith("Thalwegs")][0]
    first = max(thalwegs.getFeatures(), key=lambda feature: feature.geometry().length())  # the first is 60 m long: too short to stand
    mine = QgsVectorLayer(f"LineString?crs={ground.crs.authid()}&field=name:string", "my streams", "memory")
    f = QgsFeature(mine.fields())
    geometry = QgsGeometry(first.geometry())
    geometry.translate(0.0, 0.0)
    f.setGeometry(geometry)
    f.setAttribute("name", "my stream")
    mine.dataProvider().addFeatures([f])
    QgsProject.instance().addMapLayer(mine)
    m.streams.add_layer(mine, STREAM)
    number = next(i for i, r in enumerate(m.streams.rows) if r.layer == mine.id())
    m.streams.table.item(number, ACROSS_C).setText("10")
    m.streams.table.item(number, ROWS_C).setText("2")
    own = m.values(ground.crs)["strips"]["lines"]
    h.check("his line in the job with its own controls", len(own) == 1 and own[0]["cell_across_m"] == 10.0 and own[0]["rows"] == 2, own)

    h.log("=== 3 Build mesh: the bar, and the words per line")
    seen = {}
    started = time.monotonic()
    m.preview_button.click()
    yield watch(m.preview_busy, m.preview_button, seen)
    yield lambda: m.preview_button.isEnabled()
    h.log(f"Build mesh {time.monotonic() - started:.0f} s, bar {seen}: {m.summary.text()}")
    h.check("the bar showed beside Build mesh and filled", seen.get("shown") and seen.get("max", 0) >= 50, seen)
    h.check("Build mesh names his line with its cells", "my stream:" in m.summary.text() and "asked 10 m across" in m.summary.text(), m.summary.text()[:600])
    summary = json.loads((Path(dock._mesh_folder) / "mesh.json").read_text(encoding="utf-8"))
    row = next((r for r in summary.get("lines", []) if r.get("own")), {})
    h.check("its cells are 10 m across", row.get("cells", 0) > 0 and row.get("smallest_m", 99) < 15.0, row)

    h.log("=== 4 a run with his line")
    yield from h.run(dock)
    folder = h.RUNS / "w109_bidah"
    done = [json.loads(x) for x in (folder / "progress.jsonl").read_text(encoding="utf-8").splitlines() if '"done"' in x]
    h.check("the run finished with his line in the mesh", bool(done) and done[-1].get("status") == "finished", done[-1] if done else None)
    job = json.loads((folder / "job.json").read_text(encoding="utf-8"))
    h.check("the job carries strips.lines", len(job["strips"].get("lines", [])) == 1, job["strips"].keys())

    h.log("=== 4b Complete upstream and Generate basin: their bars beside their buttons")
    t = dock.terrain
    t.outline.setLayer(ground.domain)
    seen = {}
    t.complete_button.click()
    yield watch(t.outline_busy, t.complete_button, seen)
    yield lambda: dock.domain_links.query is None and t.complete_button.isEnabled()
    h.log(f"Complete upstream bar {seen}: {t.outline_words.text()[:300]}")
    h.check("Complete upstream's bar showed and filled through its stages", seen.get("shown") and seen.get("max", 0) >= 50 and len(seen.get("stages", ())) >= 3, seen)
    h.check("its button said busy and came back", seen.get("busy_text") and t.complete_button.text() == "Complete upstream")
    box = dock.hydrology.basin
    box.setChecked(True)
    box.threshold.setValue(1.0)
    seen = {}
    box.generate_button.click()
    yield watch(box.generate_busy, box.generate_button, seen)
    yield lambda: dock._basin_query is None
    h.log(f"Generate basin bar {seen}: {box.summary.text()[:300]}")
    h.check("Generate basin's bar showed and filled through its stages", seen.get("shown") and seen.get("max", 0) >= 50 and len(seen.get("stages", ())) >= 3, seen)
    h.check("its button came back", box.generate_button.text() == "Generate basin")
    box.setChecked(False)

    h.log("=== 5 Block 2: W106's completed domain and Suggest file, Build mesh")
    project = QgsProject.instance()
    from qgis.core import QgsRasterLayer

    dem = QgsRasterLayer(str(BLOCK2_DEM), "Block 2 terrain")
    project.addMapLayer(dem)
    domain = QgsVectorLayer(str(W106 / "2D" / "inputs" / "domain.geojson"), "Block 2 domain", "ogr")
    bounds = QgsVectorLayer(str(W106 / "2D" / "inputs" / "boundaries.geojson"), "Block 2 boundaries", "ogr")
    suggested = QgsVectorLayer(f"{W106 / '2D_breaklines' / 'suggested_breaklines.gpkg'}|layername=breaklines", "Block 2 suggested", "ogr")
    for layer in (domain, bounds, suggested):
        layer.setCrs(dem.crs())
        project.addMapLayer(layer)
    h.check("Block 2 layers valid", all(x.isValid() for x in (dem, domain, bounds, suggested)), [x.isValid() for x in (dem, domain, bounds, suggested)])
    dock.terrain.dem.setLayer(dem)
    dock.terrain.dx.setValue(20.0)
    dock.terrain.domain.setLayer(domain)
    dock.boundaries.layer.setLayer(bounds)
    m.streams.remove_layer(mine.id())
    m.set_kind("aligned")
    m.corridor_layer.setLayer(suggested)
    dock.panel.folder.setFilePath(str(h.RUNS / "w109_block2"))
    seen = {}
    started = time.monotonic()
    m.preview_button.click()
    yield watch(m.preview_busy, m.preview_button, seen)
    yield lambda: m.preview_button.isEnabled()
    took = time.monotonic() - started
    h.log(f"Block 2 Build mesh {took:.0f} s, bar {seen}: {m.summary.text()[:1500]}")
    built = json.loads((Path(dock._mesh_folder) / "mesh.json").read_text(encoding="utf-8")) if dock._mesh_folder else {}
    h.log("Block 2 mesh.json: " + json.dumps({k: built.get(k) for k in ("cells", "squares", "aligned", "smallest_m", "replaced")}))
    h.check("Block 2 built aligned", built.get("kind") == "aligned" and built.get("aligned", 0) > 100000, {k: built.get(k) for k in ("kind", "aligned")})
    h.check("its bar filled through the stages", seen.get("max", 0) >= 50 and len(seen.get("stages", ())) >= 3, seen)
    h.check("Build mesh reports per line", len(built.get("lines", [])) > 50, len(built.get("lines", [])))
