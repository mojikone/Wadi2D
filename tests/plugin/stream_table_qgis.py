# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""On QGIS's own Python: the Mesh lines table (W109). His own line layer listed, a row edited, the job it writes, the
state saved and restored, Suggest's found streams kept out of the job until edited, a refinement row on the quadtree.
Started by ``test_stream_table_qgis.py``; prints ``STREAM TABLE PASSED`` as its last line."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugin"))

from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsVectorLayer,
)

app = QgsApplication([], True)
app.initQgis()

from qgis.PyQt.QtCore import Qt  # noqa: E402
from wadi2d_qgis.mesh_kinds import ALIGNED, QUADTREE  # noqa: E402
from wadi2d_qgis.sections.mesh import MeshSection  # noqa: E402
from wadi2d_qgis.sections.stream_table import ACROSS_C, ENFORCE_C, KIND_C  # noqa: E402
from wadi2d_qgis.stream_rows import KIND_WORDS, OFF, REFINE, STREAM  # noqa: E402

CRS = QgsCoordinateReferenceSystem("EPSG:32640")


def lines(name: str, *runs) -> QgsVectorLayer:
    layer = QgsVectorLayer("LineString?crs=EPSG:32640&field=name:string", name, "memory")
    features = []
    for label, pts in runs:
        f = QgsFeature(layer.fields())
        f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in pts]))
        f.setAttribute("name", label)
        features.append(f)
    layer.dataProvider().addFeatures(features)
    QgsProject.instance().addMapLayer(layer)
    return layer


mine = lines("my streams", ("upper", [(0, 0), (500, 0)]), ("lower", [(0, 100), (500, 100)]))
found = lines("Thalwegs", ("t1", [(0, 300), (900, 300)]))

section = MeshSection()
section.set_finest(20.0)
section.set_kind(ALIGNED)
before = section.values(CRS)
assert "strips" in before and "lines" not in before["strips"], "an empty table writes the job it wrote"

table = section.streams
table.add_layer(mine, STREAM)
table.add_layer(found, STREAM, found=True)
assert len(table.rows) == 3 and table.table.rowCount() == 3
out = section.values(CRS)["strips"]["lines"]
assert [line["name"] for line in out] == ["upper", "lower"], "his lines go in; the found stream waits to be edited"
assert out[0] == {"name": "upper", "coordinates": [[0.0, 0.0], [500.0, 0.0]], "kind": STREAM}

table.table.item(0, ACROSS_C).setText("10")  # typed in the table
table.table.item(1, ENFORCE_C).setCheckState(Qt.Checked)
kind = table.table.item(2, KIND_C)
kind.setData(Qt.UserRole, "breakline")
assert table.table.item(2, KIND_C).text() == KIND_WORDS["breakline"], "the kind shown in words"
out = {line["name"]: line for line in section.values(CRS)["strips"]["lines"]}
assert out["upper"]["cell_across_m"] == 10.0 and out["lower"]["enforce"] is True
assert out["t1"]["kind"] == "breakline", "an edited found stream becomes a line of its own"

table.table.item(0, ACROSS_C).setText("40")  # coarser than the squares: said before the run
assert not table.words.isHidden() and "coarser than the squares" in table.words.text()
assert any("coarser" in p for p in section.values(CRS)["mesh_line_problems"])
table.table.item(0, ACROSS_C).setText("10")

saved = section.state()
again = MeshSection()
again.set_finest(20.0)
again.set_kind(ALIGNED)
again.restore(saved)
assert [(r.label, r.kind, r.across, r.enforce, r.edited) for r in again.streams.rows] == [
    (r.label, r.kind, r.across, r.enforce, r.edited) for r in table.rows
], "the table comes back as it was saved"
assert again.values(CRS)["strips"]["lines"] == section.values(CRS)["strips"]["lines"]

for row in table.rows:
    row.kind = OFF
row = table.rows[0]
row.kind = REFINE
table._draw()
section.set_kind(QUADTREE)
quad = section.values(CRS)
assert [f.properties["name"] for f in quad["mesh"]["lines"]] == ["upper"], "a refinement row is a quadtree line"
assert quad["mesh"]["lines"][0].properties["near_dx"] == 10.0

table.remove_layer(mine.id())
assert all(r.layer == found.id() for r in table.rows)

# Refinement polygons with their own size (phase 3): the field fills the rows, a typed size stays, the job carries each
zones = QgsVectorLayer("Polygon?crs=EPSG:32640&field=name:string&field=size:double", "zones", "memory")
features = []
for label, size, x in (("fan", 10.0, 0.0), ("town", 20.0, 1000.0)):
    f = QgsFeature(zones.fields())
    f.setGeometry(QgsGeometry.fromRect(QgsGeometry.fromPointXY(QgsPointXY(x, 0)).buffer(100, 4).boundingBox()))
    f.setAttribute("name", label)
    f.setAttribute("size", size)
    features.append(f)
zones.dataProvider().addFeatures(features)
QgsProject.instance().addMapLayer(zones)
section.coarse.setMaximum(1000.0)
section.coarse.setValue(80.0)
section.zones.setLayer(zones)
assert section.values(CRS)["mesh"]["zones_unset"], "no field and nothing typed: the zones need their sizes"
section.zone_dx.setField("size")
quad = section.values(CRS)["mesh"]
assert [z.properties["dx"] for z in quad["zones"]] == [10.0, 20.0] and not quad["zones_unset"], "an older model's job"
section.zone_table.table.item(1, 1).setText("40")
assert [z.properties["dx"] for z in section.values(CRS)["mesh"]["zones"]] == [10.0, 40.0], "a typed size stays"
assert section.zone_table.table.item(1, 2).text() == "40", "on the ladder of 20 m up to the coarsest"

# The zones saved and restored: a typed size stays typed, the rest follow the field
saved = section.state()
older = {**saved, "rows": {k: v for k, v in saved["rows"].items() if k != "zone_table"}}  # a model from before W109
for state, want in ((saved, [10.0, 40.0]), (older, [10.0, 20.0])):
    back = MeshSection()
    back.set_finest(20.0)
    back.set_kind(QUADTREE)
    back.coarse.setMaximum(1000.0)
    back.restore(state)
    got = [z.properties["dx"] for z in back.values(CRS)["mesh"]["zones"]]
    assert got == want, (got, want)
print("STREAM TABLE PASSED")
