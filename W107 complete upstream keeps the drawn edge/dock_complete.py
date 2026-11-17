"""W107 through the real dock: Complete upstream keeps the drawn edge, Trim to the catchments is its own button.

His 0.5.0 test in small, on Bidah at 30 m: a scratch (memory) rough outline, Bidah's domain drawn 200 m inside its
edge, so its downstream edge lies 200 m short of every outlet and no edge is a kept one (keep_m 50). Under W97's rule
the ground draining across that edge was removed; Complete upstream now keeps all of it and adds what drains in, and
says so; Trim to the catchments cuts back only what reaches no way out; the scratch layer is said to be lost on
closing; a run folder that does not exist is never written beside; Align stays as it was.

    powershell -File tests/dock/run_check.ps1 "<this file>" <throwaway folder>
"""

import json
from pathlib import Path


def scenario(h):
    from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer

    ground = h.Bidah()
    dock = yield from h.open_dock()
    t = dock.terrain
    h.RUNS.mkdir(parents=True, exist_ok=True)
    run = h.RUNS / "w107_run"
    run.mkdir(exist_ok=True)  # the Run section's output folder exists, as after a run
    h.set_rain_job(dock, ground, "w107_run", dx=30.0, rain=10.0, hours=0.25, sim_hours=0.25, pixels=False)
    t.setCollapsed(False)
    whole = QgsGeometry.unaryUnion([f.geometry() for f in ground.domain.getFeatures()])
    drawn = whole.buffer(-200.0, 8)
    rough = QgsVectorLayer(f"Polygon?crs={ground.crs.authid()}", "test rough outline", "memory")
    feature = QgsFeature()
    feature.setGeometry(drawn)
    rough.dataProvider().addFeatures([feature])
    QgsProject.instance().addMapLayer(rough)
    h.log(f"Bidah's domain {whole.area() / 1e6:.3f} km2, the scratch outline {drawn.area() / 1e6:.3f} km2, 200 m inside")

    def report():
        return json.loads((Path(dock.domain_links.folder) / "domain_report.json").read_text(encoding="utf-8"))

    def press(button):
        button.click()
        yield lambda: dock.domain_links.query is None and t.complete_button.isEnabled()
        h.log(f"{button.text()}: {t.outline_words.text()}")

    h.log("=== 1 three buttons in the box")
    h.check(
        "Complete upstream, Trim to the catchments, Align to catchments",
        [b.text() for b in (t.complete_button, t.trim_button, t.align_button)]
        == ["Complete upstream", "Trim to the catchments", "Align to catchments"] and t.trim_button.isVisibleTo(t),
    )
    h.check("Trim's tip says what it removes", "remove the ground whose water leaves" in t.trim_button.toolTip(), t.trim_button.toolTip())

    h.log("=== 2 Complete upstream on the scratch outline")
    t.outline.setLayer(rough)
    yield from press(t.complete_button)
    r = report()
    words = t.outline_words.text()
    h.check("the outline is a scratch layer and works", r["mode"] == "complete" and rough.providerType() == "memory", r["mode"])
    h.check("nothing of the ground removed", r["removed_km2"] == 0.0 and abs(r["kept_km2"] - r["ground_km2"]) < 1e-6, (r["removed_km2"], r["kept_km2"], r["ground_km2"]))
    h.check("the domain holds the outline and what drains in", r["domain_km2"] >= 0.99 * r["outline_km2"] and r["added_km2"] > 0.0, (r["outline_km2"], r["domain_km2"], r["added_km2"]))
    h.check("said: added, kept, nothing removed", words.startswith(f"Domain {r['domain_km2']:,.2f} km2 from the outline of") and "Added, draining into the outline" in words and "nothing was removed" in words, words[:300])
    h.check("no warning on the size", "Check this first" not in words, words[:120])
    h.check("said: the scratch layer is lost on closing", 'the rough outline "test rough outline" is a scratch layer' in words and "Make Permanent" in words, words[-300:])
    h.check("written beside the run folder", Path(dock.domain_links.folder) == h.RUNS / "w107_run_domain", dock.domain_links.folder)
    chosen = t.domain.currentLayer()
    h.check("chosen as Terrain's domain", chosen is not None and chosen.name().startswith("Domain completed upstream"), chosen.name() if chosen else None)
    leaving = dock.domain_links.leaving
    h.check(
        "the streams leaving across the drawn edge named, with the button",
        bool(leaving) and t.outflow_button.isVisibleTo(t) and t.outflow_button.text().startswith(f"Add {len(leaving)} outflow line"),
        (len(leaving), t.outflow_button.text()),
    )
    completed_km2 = r["domain_km2"]

    h.log("=== 3 Trim to the catchments")
    yield from press(t.trim_button)
    r = report()
    words = t.outline_words.text()
    h.check("a trim, asked for", r["mode"] == "trim" and "completed upstream and trimmed to the catchments" in words, words[:200])
    h.check("its words say what was removed and why, or that nothing was", ("Removed:" in words and "because its water leaves" in words) or "Nothing was removed" in words, words[:600])
    h.check(
        "the ground draining to the outlets 200 m on kept: not his 0.15 km2",
        r["domain_km2"] >= 0.5 * r["outline_km2"] and r["domain_km2"] <= completed_km2 + 1e-6,
        (r["outline_km2"], r["domain_km2"], completed_km2, r["removed_km2"]),
    )
    h.check("a new folder, the first kept", Path(dock.domain_links.folder) == h.RUNS / "w107_run_domain_2" and (h.RUNS / "w107_run_domain" / "domain.geojson").is_file(), dock.domain_links.folder)
    chosen = t.domain.currentLayer()
    h.check("Terrain's domain the trimmed one", chosen is not None and chosen.name().startswith("Domain trimmed to the catchments"), chosen.name() if chosen else None)

    h.log("=== 4 a run folder that does not exist")
    gone = h.RUNS / "old worker" / "w107_run"
    gone.parent.mkdir(parents=True, exist_ok=True)  # the folder above it is there, as in his test
    dock.panel.folder.setFilePath(str(gone))
    dock.model_bar.run_folder.setFilePath(str(run))
    yield from press(t.complete_button)
    words = t.outline_words.text()
    h.check("written beside the run opened in the dock", Path(dock.domain_links.folder) == h.RUNS / "w107_run_domain_3", dock.domain_links.folder)
    h.check("and said so first", words.startswith(f"The Run section's output folder {gone} does not exist") and "run opened in the dock" in words, words[:300])
    h.check("nothing beside the missing folder", not (gone.parent / "w107_run_domain").exists())
    dock.model_bar.run_folder.setFilePath("")
    yield from press(t.complete_button)
    words = t.outline_words.text()
    h.check("with no run opened, a temporary folder, said", "temporary folder" in words and not Path(dock.domain_links.folder).is_relative_to(h.RUNS), (dock.domain_links.folder, words[:200]))
    dock.panel.folder.setFilePath(str(run))

    h.log("=== 5 Align to catchments, as before")
    t.outline_catchments.setLayer(ground.domain)
    yield from press(t.align_button)
    words = t.outline_words.text()
    h.check("aligned to the one catchment, in words", "aligned to 1 catchment" in words, words[:200])

    h.log("=== 6 the outflow lines added")
    yield from press(t.complete_button)
    count = sum(1 for _ in ground.mixed.getFeatures())
    added = dock.domain_links.add_outflows()
    h.check("one line per stream, in Boundaries", len(added) > 0 and sum(1 for _ in ground.mixed.getFeatures()) == count + len(added), (count, added))
