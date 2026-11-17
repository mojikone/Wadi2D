"""The domain completed from a drawn outline (W97, W107), on two valleys known without any delineation.

Two V valleys run south to a sea (no ground south of SEA_ROW), split by a ridge; outer ridges close them west and east,
and a ridge at HEAD_ROW closes them north, beyond which the ground falls to the DEM's north edge. So valley A's
catchment is the rectangle of columns A_WEST..A_EAST and rows HEAD_ROW + 1 .. SEA_ROW - 1, and every test knows it.

W107: a completion keeps every pixel of ground under the outline and adds what drains in; W97's cut back is the trim,
asked for with ``trim=True``.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import rasterio
import shapely
from rasterio.transform import Affine

from wadi2d.config.schema import BasinSettings, DomainSettings
from wadi2d.domain.outline import ADDED, ELSEWHERE, NOT_ADDED, REMOVED, complete_outline, kept_lines
from wadi2d.run import load_job

pytest.importorskip("whitebox")

PIXEL = 10.0
NY, NX = 300, 200
X0, Y0 = 500_000.0, 2_500_000.0
CRS = "EPSG:32640"
BED, BED_SLOPE, SIDE_SLOPE, NORTH_FALL = 100.0, 0.02, 0.05, 0.03
AXES = (-31, 60, 151, 242)
"""Valley axes by column; the two off the DEM make the outer ridges, half a pixel off a column so no pixel ties."""
SEA_ROW, HEAD_ROW = 280, 40
A_WEST, A_EAST = 15, 105
"""Valley A's catchment by column, inclusive: the ridges lie half-way between its axis and its neighbours'."""
THRESHOLD = BasinSettings(stream_threshold_km2=0.1)
CORNER = 1e-6
"""Exact, the corners too: where a rough edge meets the kept sea edge, the last row steps over the rough edge within half
a pixel of the sea edge's end, and the rough edge, nearer, is the one it crosses."""


def x_at(col: float) -> float:
    return X0 + col * PIXEL


def y_at(row: float) -> float:
    return Y0 - row * PIXEL


def ground() -> np.ndarray:
    rows, cols = np.mgrid[0:NY, 0:NX]
    along = np.where(
        rows >= HEAD_ROW,
        BED + (NY - rows) * PIXEL * BED_SLOPE,
        BED + (NY - HEAD_ROW) * PIXEL * BED_SLOPE - (HEAD_ROW - rows) * PIXEL * NORTH_FALL,
    )
    across = np.min(np.abs(cols[..., None] - np.array(AXES)), axis=-1) * PIXEL * SIDE_SLOPE
    z = along + across
    z[rows >= SEA_ROW] = -9999.0
    return z


def box(c0: float, r0: float, c1: float, r1: float) -> shapely.Polygon:
    """Columns c0..c1 and rows r0..r1 as edges of the pixel lattice."""
    return shapely.box(x_at(c0), y_at(r1), x_at(c1), y_at(r0))


CATCHMENT_A = box(A_WEST, HEAD_ROW + 1, A_EAST + 1, SEA_ROW)
SEA = [(x_at(0), y_at(SEA_ROW)), (x_at(111), y_at(SEA_ROW))]
"""The job's sea line along valley A's mouth, to the rough outline's east edge, as a boundary line lies on the domain's
own edge. W107: a line run on across valley B's mouth too would make B's water a way out of the model within
``outlet_reach_m`` of where it leaves, so a trim would keep the slope of B inside the outline near the sea."""


def _geojson(path: Path, geometry: shapely.Geometry) -> Path:
    feature = {"type": "Feature", "properties": {}, "geometry": shapely.geometry.mapping(geometry)}
    path.write_text(json.dumps({"type": "FeatureCollection", "features": [feature]}), encoding="utf-8")
    return path


def make_job(folder: Path, outline: shapely.Geometry, boundaries: list | None = None) -> Path:
    dem = folder / "dem.tif"
    with rasterio.open(dem, "w", driver="GTiff", height=NY, width=NX, count=1, dtype="float32", nodata=-9999.0,
                       crs=CRS, transform=Affine(PIXEL, 0.0, X0, 0.0, -PIXEL, Y0)) as dst:  # fmt: skip
        dst.write(ground().astype(np.float32), 1)
    job = {
        "grid": {"dx": 20.0, "domain": str(_geojson(folder / "outline.geojson", outline))},
        "mesh": {"analysis_pixel": PIXEL},
        "terrain": {"dem": str(dem)},
        "boundaries": boundaries if boundaries is not None else [{"kind": "normal", "coordinates": SEA}],
        "basin": {"stream_threshold_km2": 0.1},
    }
    path = folder / "job.json"
    path.write_text(json.dumps(job), encoding="utf-8")
    return path


ROUGH = box(25, 150, 111, SEA_ROW)
"""Valley A drawn roughly: 10 columns short of its west ridge, 5 over its east ridge into valley B, cut at row 150, and
exactly on the sea."""


def complete(job: Path, outline: shapely.Geometry = ROUGH, trim: bool = False, **settings):
    cfg = load_job(job)
    return complete_outline(cfg, outline, kept_lines(cfg, None), THRESHOLD, DomainSettings(**settings), trim)


def test_a_cut_catchment_is_completed_and_the_overreach_trimmed(tmp_path: Path) -> None:
    done = complete(make_job(tmp_path, ROUGH), trim=True)
    assert done.polygon.symmetric_difference(CATCHMENT_A).area <= CORNER
    r = done.report
    assert r["mode"] == "trim" and r["elsewhere_km2"] == 0.0
    # columns 106 to 110, rows 150 to 279
    assert r["removed_km2"] == pytest.approx(5 * 130 * PIXEL**2 / 1e6)
    added = (CATCHMENT_A.area - CATCHMENT_A.intersection(ROUGH).area) / 1e6
    assert r["added_km2"] == pytest.approx(added)
    assert (
        len(r["catchments_added"]) == 1 and r["catchments_added"][0]["km2"] > 0.1
    )  # the valley above row 150
    assert (
        r["catchments_removed"] == [] and r["slivers_removed_km2"] > 0.0
    )  # valley B's slope, under the threshold
    kinds = {c.kind for c in done.changes}
    assert kinds == {ADDED, REMOVED}


def test_without_kept_lines_nothing_is_cut(tmp_path: Path) -> None:
    done = complete(make_job(tmp_path, ROUGH, boundaries=[]))
    assert done.report["removed_km2"] == 0.0
    assert done.polygon.symmetric_difference(CATCHMENT_A.union(ROUGH)).area < 1e-6


OVERREACH = box(A_EAST + 1, 150, 111, SEA_ROW)
"""Columns 106 to 110, rows 150 to 279: valley B's slope inside the rough outline, draining east across its edge."""


def test_complete_adds_what_drains_in_and_removes_nothing(tmp_path: Path) -> None:
    """W107: the same outline and the same kept sea line as the trim above; the overreach into valley B stays, named as
    the ground a trim would take, and the catchment above row 150 and west of column 25 is added."""
    done = complete(make_job(tmp_path, ROUGH))
    r = done.report
    assert r["mode"] == "complete" and r["removed_km2"] == 0.0
    assert done.polygon.symmetric_difference(CATCHMENT_A.union(ROUGH)).area <= CORNER
    assert r["kept_km2"] == pytest.approx(r["ground_km2"]) == pytest.approx(ROUGH.area / 1e6)
    assert r["added_km2"] == pytest.approx((CATCHMENT_A.area - CATCHMENT_A.intersection(ROUGH).area) / 1e6)
    assert r["elsewhere_km2"] == pytest.approx(OVERREACH.area / 1e6)
    elsewhere = [c for c in done.changes if c.kind == ELSEWHERE]
    assert shapely.union_all([c.geometry for c in elsewhere]).symmetric_difference(OVERREACH).area <= CORNER
    assert REMOVED not in {c.kind for c in done.changes}


DOWNSTREAM_CUT = box(25, 150, 111, 200)
"""Valley A drawn roughly and cut across at row 200, 80 rows short of the sea, with no line there: the user's
downstream edge."""


def test_an_outline_cut_across_a_valley_keeps_its_ground(tmp_path: Path) -> None:
    """His Block 2 test in small (W107): the water of every pixel leaves across an edge on no kept line. W97 removed it
    all; the completion keeps it and adds the valley above; the command names the stream that needs an outflow line."""
    job = make_job(tmp_path, DOWNSTREAM_CUT)
    done = complete(job, DOWNSTREAM_CUT)
    r = done.report
    above = box(A_WEST, HEAD_ROW + 1, A_EAST + 1, 200)
    assert r["removed_km2"] == 0.0 and r["kept_km2"] == pytest.approx(DOWNSTREAM_CUT.area / 1e6)
    assert done.polygon.symmetric_difference(above.union(DOWNSTREAM_CUT)).area <= CORNER
    assert done.polygon.area >= DOWNSTREAM_CUT.area
    with pytest.raises(ValueError, match="no ground drains"):  # a trim, the sea line 800 m on, past a 500 m reach
        complete(job, DOWNSTREAM_CUT, trim=True, outlet_reach_m=500.0)
    from wadi2d.engine.cli import main

    assert main(["domain", str(job), "--out", str(tmp_path / "out"), "--outline", str(_geojson(tmp_path / "cut.geojson", DOWNSTREAM_CUT)),
                 "--threshold-km2", "0.1"]) == 0  # fmt: skip
    report = json.loads((tmp_path / "out" / "domain_report.json").read_text(encoding="utf-8"))
    (stream,) = [row for row in report["leaving"] if row["area_km2"] > 1.0]
    assert stream["y"] == pytest.approx(y_at(200), abs=PIXEL) and A_WEST < (stream["x"] - X0) / PIXEL < A_EAST + 1


INTO_THE_SEA = box(25, 150, 111, 295)
"""The sea edge drawn 15 rows out in the sea, on no kept line, as his rough Block 2 outline drew it 0.1 to 0.7 km out."""


def test_a_sea_edge_drawn_in_the_sea(tmp_path: Path) -> None:
    """The ground ends inside the outline, so the sea is no domain, the coast is its edge, and a trim keeps what drains
    to the sea there with no kept line near the drawn edge (W97 removed it)."""
    north = [(x_at(0), y_at(20)), (x_at(NX), y_at(20))]  # a kept line far from every edge of this outline
    job = make_job(tmp_path, INTO_THE_SEA, [{"kind": "normal", "coordinates": north}])
    done = complete(job, INTO_THE_SEA)
    sea = box(25, SEA_ROW, 111, 295)
    assert done.report["no_ground_km2"] == pytest.approx(sea.area / 1e6)
    assert done.polygon.symmetric_difference(CATCHMENT_A.union(ROUGH)).area <= CORNER, "the coast is the edge"
    trimmed = complete(job, INTO_THE_SEA, trim=True)
    assert trimmed.polygon.symmetric_difference(CATCHMENT_A).area <= CORNER
    assert trimmed.report["removed_km2"] == pytest.approx(OVERREACH.area / 1e6)


def test_a_boundary_line_inside_the_outline_is_a_way_out(tmp_path: Path) -> None:
    """A kept line across valley A at row 230, the outline drawn past it to row 260 on land: a trim keeps the valley
    whose water crosses the line, and takes the strip below it, whose water leaves across the drawn edge."""
    across = [(x_at(0), y_at(230)), (x_at(111), y_at(230))]
    outline = box(25, 150, 111, 260)
    job = make_job(tmp_path, outline, [{"kind": "normal", "coordinates": across}])
    trimmed = complete(job, outline, trim=True)
    upstream = box(A_WEST, HEAD_ROW + 1, A_EAST + 1, 230)
    # the line's pixels (rows 229 and 230, all touched) are a way out: the valley to row 231 stays, give or take that row
    assert trimmed.polygon.symmetric_difference(upstream).area <= 2 * (A_EAST + 1 - A_WEST) * PIXEL**2
    assert trimmed.report["removed_km2"] > 0.0
    kept = complete(job, outline)
    assert kept.report["removed_km2"] == 0.0 and kept.report["elsewhere_km2"] > 0.0


SHORT_OF_THE_SEA = box(25, 150, 111, 250)
"""The downstream edge drawn on land 300 m short of the sea line, as his Block 2 outline crossed the wadis' mouths up to
0.7 km inside the coast line."""


def test_a_downstream_edge_drawn_short_of_its_line(tmp_path: Path) -> None:
    """W107: valley A's water leaves across the drawn south edge and crosses the sea line 300 m on: a trim keeps it and
    takes only valley B's slope; with an outlet reach under 300 m nothing reaches a way out."""
    job = make_job(tmp_path, SHORT_OF_THE_SEA)
    trimmed = complete(job, SHORT_OF_THE_SEA, trim=True)
    assert trimmed.polygon.symmetric_difference(box(A_WEST, HEAD_ROW + 1, A_EAST + 1, 250)).area <= CORNER
    assert trimmed.report["removed_km2"] == pytest.approx(box(A_EAST + 1, 150, 111, 250).area / 1e6)
    with pytest.raises(ValueError, match="no ground drains"):
        complete(job, SHORT_OF_THE_SEA, trim=True, outlet_reach_m=200.0)


def test_water_arriving_across_a_kept_edge_stays_outside(tmp_path: Path) -> None:
    north = [(x_at(0), y_at(150)), (x_at(NX), y_at(150))]
    job = make_job(
        tmp_path, ROUGH, [{"kind": "normal", "coordinates": SEA}, {"kind": "normal", "coordinates": north}]
    )
    done = complete(job)
    assert done.polygon.bounds[3] == pytest.approx(y_at(150))  # the north edge stays as drawn
    assert done.report["catchments_not_added"] and any("needs an inflow" in n for n in done.report["notes"])
    assert NOT_ADDED in {c.kind for c in done.changes}


def test_the_window_widens_until_the_catchment_is_whole(tmp_path: Path) -> None:
    done = complete(make_job(tmp_path, ROUGH), trim=True, margin_m=100.0)
    assert done.report["window"]["widened"] >= 1
    assert done.polygon.symmetric_difference(CATCHMENT_A).area <= CORNER


def test_the_command_writes_the_domain(tmp_path: Path) -> None:
    from wadi2d.engine.cli import main
    from wadi2d.io.geopackage import layer_names
    from wadi2d.terrain.vector import read_features

    job = make_job(tmp_path, ROUGH)
    assert main(["domain", str(job), "--out", str(tmp_path / "out"), "--threshold-km2", "0.1", "--trim"]) == 0
    ((_p, polygon),) = read_features(tmp_path / "out" / "domain.geojson")
    assert polygon.symmetric_difference(CATCHMENT_A).area <= CORNER
    assert set(layer_names(tmp_path / "out" / "domain.gpkg")) >= {"domain", "changes"}
    report = json.loads((tmp_path / "out" / "domain_report.json").read_text(encoding="utf-8"))
    assert report["mode"] == "trim" and report["stream_threshold_km2"] == 0.1
    assert main(["domain", str(job), "--out", str(tmp_path / "plain"), "--threshold-km2", "0.1"]) == 0
    ((_p, polygon),) = read_features(tmp_path / "plain" / "domain.geojson")
    assert polygon.symmetric_difference(CATCHMENT_A.union(ROUGH)).area <= CORNER, "without --trim nothing is removed"
    assert json.loads((tmp_path / "plain" / "domain_report.json").read_text(encoding="utf-8"))["mode"] == "complete"
    for row in report["leaving"]:  # W106: each stream leaving by a closed edge, with a line along the edge to open it
        assert row["area_km2"] > 0.0 and len(row["coordinates"]) >= 2
