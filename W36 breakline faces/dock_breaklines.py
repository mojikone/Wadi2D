"""W36 through the real dock: Bidah with the suggested bank lines as Breaklines, against the same run with none.

The user's path: Suggest breaklines in the Mesh section, keep the stream banks, choose that layer as Breaklines under
Structures with no field, run; then an elevation field on one line. Each run is checked by its job and its peaks.
"""

import json
import sqlite3

from qgis.core import QgsProject, QgsWkbTypes

RULE = 0.03
"""The peak at each dam line within 3 % of the run with no lines: the rule of W36's bank runs."""
FLOWING = 1.0
"""m3/s: Block 2's dam lines outside Bidah's domain carry nothing and are left out of the comparison."""


def layers_named(prefix):
    return [ly for ly in QgsProject.instance().mapLayers().values() if ly.name().startswith(prefix)]


def scenario(h):
    from pathlib import Path

    h.VENV = Path(
        r"D:\Mojtaba\Renardet\Wadi2D\.venv\Scripts\python.exe"
    )  # a worktree has no venv; the engine is this checkout's
    ground = h.Bidah()
    dock = yield from h.open_dock()
    from wadi2d_qgis import suggest_lines  # on the path once the dock is open

    s = dock.structures
    s.setCollapsed(False)
    h.log("=== 1 the row")
    h.check("a Breaklines layer in Structures", "breakline" in s.layers, list(s.layers))
    label = s.form.labelForField(s.layers["breakline"])
    h.check(
        "labelled Breaklines",
        label is not None and label.text() == "Breaklines",
        label.text() if label else None,
    )
    h.check(
        "with an optional elevation field",
        list(s.fields["breakline"]) == ["crest_z"],
        list(s.fields["breakline"]),
    )
    h.widget_shot("structures", s)

    h.log("=== 2 Bidah at 20 m with no lines")
    h.set_rain_job(dock, ground, "none", dx=20.0)
    dock.points.layer.setLayer(ground.lines)  # the dam lines of record, so each run has its peaks
    yield from h.run(dock)
    folder = h.RUNS / "none"
    done = h.events(folder, "done")
    h.check("run without lines finished", done and done[-1]["code"] == 0, dock.panel.message.text())
    plain = {
        name: peak for name, peak in h.peaks(folder).items() if peak > FLOWING
    }  # the lines in Bidah's domain
    h.log(f"peaks without lines {plain}")
    h.check("the dam lines in the domain give peaks", len(plain) >= 1, plain)

    h.log("=== 3 suggest, keep the banks")
    dock.panel.folder.setFilePath(str(h.RUNS / "banks"))
    dock.mesh.suggest_button.click()
    yield lambda: dock.panel.message.text() != suggest_lines.WORKING
    h.check("suggested", dock.panel.message.text().startswith("Suggested"), dock.panel.message.text())
    gpkg = h.RUNS / "banks_breaklines" / "suggested_breaklines.gpkg"
    suggestion = layers_named("Suggested breaklines")[0]
    banks = [f for f in suggestion.getFeatures() if f["kind"] == "stream bank"]
    h.check("banks found", len(banks) >= 2, len(banks))
    features = []
    for n, f in enumerate(banks):
        for part in f.geometry().constParts():
            coords = [[v.x(), v.y(), v.z()] for v in part.vertices()]
            given = round(sum(c[2] for c in coords) / len(coords) + 0.5, 2) if n == 0 else None
            features.append(h.line(coords, name=f"bank {n + 1}", z_given=given))
    layer = h.add_vector(h.geojson("bank_breaklines", features), "bank breaklines", ground.crs)
    h.check(
        "bank layer has Z on its vertices",
        QgsWkbTypes.hasZ(layer.wkbType()),
        QgsWkbTypes.displayString(layer.wkbType()),
    )
    with sqlite3.connect(gpkg) as db:
        n_banks = db.execute("SELECT count(*) FROM breaklines WHERE kind = 'stream bank'").fetchone()[0]
    h.check("every bank of the file", len(banks) == n_banks, (len(banks), n_banks))

    h.log("=== 4 the banks as breaklines, no field")
    s.layers["breakline"].setLayer(layer)
    dock.panel.folder.setFilePath(str(h.RUNS / "with_breaklines"))
    yield from h.run(dock)
    folder = h.RUNS / "with_breaklines"
    done = h.events(folder, "done")
    h.check("run with breaklines finished", done and done[-1]["code"] == 0, dock.panel.message.text())
    job = json.loads((folder / "job.json").read_text(encoding="utf-8"))
    objects = job["terrain"]["objects"]
    h.check(
        "every line became a breakline",
        len(objects) == len(features) and all(o["kind"] == "breakline" for o in objects),
        (len(objects), len(features)),
    )
    h.check(
        "none carries an elevation: the DEM is read", not any("z" in o or "z_constant" in o for o in objects)
    )
    h.check("the engine took them", (folder / "config.resolved.json").is_file())
    lined = h.peaks(folder)
    h.log(f"peaks with breaklines {lined}")
    for name, peak in plain.items():
        ratio = lined.get(name, 0.0) / peak if peak else 0.0
        h.check(
            f"{name} within 3 % of the run with no lines",
            abs(ratio - 1.0) <= RULE,
            f"{lined.get(name)} against {peak}, {100 * (ratio - 1):+.1f} %",
        )
    start_plain, start_lined = h.events(h.RUNS / "none", "start")[-1], h.events(folder, "start")[-1]
    h.check(
        "the same cells",
        start_plain["cells"] == start_lined["cells"],
        (start_plain["cells"], start_lined["cells"]),
    )
    h.log(
        f"steps without lines {h.events(h.RUNS / 'none', 'done')[-1].get('steps')}, with {done[-1].get('steps')}"
    )
    h.render("breaklines", [layer, ground.dem], layer.extent().center(), 40000)
    h.render(
        "breaklines_close",
        [layer, ground.dem],
        next(layer.getFeatures()).geometry().centroid().asPoint(),
        3000,
    )

    h.log("=== 5 an elevation field on one line")
    s.fields["breakline"]["crest_z"].setField("z_given")
    dock.panel.folder.setFilePath(str(h.RUNS / "with_field"))
    yield from h.run(dock)
    folder = h.RUNS / "with_field"
    done = h.events(folder, "done")
    h.check("run with a field finished", done and done[-1]["code"] == 0, dock.panel.message.text())
    objects = json.loads((folder / "job.json").read_text(encoding="utf-8"))["terrain"]["objects"]
    first = features[0]["properties"]["z_given"]
    h.check(
        "the line with a value takes it",
        objects[0].get("z_constant") == first,
        (objects[0].get("z_constant"), first),
    )
    h.check("the lines without one read the DEM", not any("z_constant" in o or "z" in o for o in objects[1:]))
    h.log(f"peaks with the field {h.peaks(folder)}")
    s.layers["breakline"].setLayer(None)
    h.shot("end")
