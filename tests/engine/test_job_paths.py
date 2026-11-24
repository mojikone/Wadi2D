"""W111: a job's paths relative to its folder, kept relative in config.resolved.json, a moved run still read."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from tests.engine.conftest import X0, Y0, tilted_box, write_dem
from wadi2d.config.schema import RunConfig, json_schema
from wadi2d.io.job_paths import (
    CONFIG_FILE,
    is_relative_text,
    map_paths,
    path_values,
    read_resolved,
    relative_to,
    resolve_paths,
    resolved_text,
)
from wadi2d.run import job_hash, load_job, run_job

SLOTS = {
    ("GridConfig", "domain"), ("GridConfig", "cache_dir"), ("Terrain", "dem"), ("Terrain", "manning_raster"),
    ("Terrain", "cn_raster"), ("Storm", "depth_grid"), ("Storm", "rain_file"), ("Hydrology", "hms_basin"),
    ("Hydrology", "hms_project"), ("Hydrology", "hms_sqlite"), ("Hydrology", "basin_json"), ("Hydrology", "polygons"),
    ("Transmission", "area"), ("ArfStudy", "accumulation"), ("Strips", "banks"), ("Breaklines", "bank_depth_map"),
    ("Section", "table"), ("FlowHydrograph", "file"), ("Gauge", "file"), ("Observed", "file"), ("Roughness", "raster"),
    ("Roughness", "land_use"), ("CurveOverride", "land_use"), ("DataTables", "file"),
}  # fmt: skip
"""Every path slot of a job, by the schema's model and field: what :func:`map_paths` walks."""
NOT_PATHS = {
    ("BasinSettings", "lag_method"), ("FlowHydrograph", "record"), ("Gauge", "record"), ("Gauge", "hms_gage"),
    ("Hydrology", "reach_routing"), ("MuskingumReach", "reach"), ("Observed", "record"), ("Roughness", "form"),
    ("Storm", "rain_variable"), ("Storm", "rain_units"), ("Strips", "generator"), ("Strips", "centre"),
}  # fmt: skip
"""Text fields whose words name a file or a path and that hold none: a DSS pathname, a choice, a name."""
LOOKS_LIKE_A_PATH = re.compile(r"file|raster|folder|geojson|geotiff|polygons|path", re.IGNORECASE)


def _text_fields(schema: dict):
    for name, model in [("RunConfig", schema), *schema.get("$defs", {}).items()]:
        for key, prop in (model.get("properties") or {}).items():
            text = prop.get("type") == "string" or any(
                o.get("type") == "string" for o in prop.get("anyOf") or []
            )
            if text and (
                LOOKS_LIKE_A_PATH.search(prop.get("description") or "") or LOOKS_LIKE_A_PATH.search(key)
            ):
                yield name, key


def test_every_text_field_that_reads_like_a_path_is_a_slot_the_paths_walk_covers():
    found = set(_text_fields(json_schema()))
    assert found - NOT_PATHS <= SLOTS, sorted(found - NOT_PATHS - SLOTS)


def _every_slot(cfg: RunConfig, value) -> RunConfig:
    """``cfg`` with every path slot set to ``value(name)``, models copied without validation: each slot once."""
    c = cfg
    one = lambda name: value(name)  # noqa: E731
    flow = c.boundaries[0].flow.model_copy(update={"file": one("flow.csv")})
    obj = c.terrain.objects[0]
    rough = c.terrain.roughness.model_copy(update={"raster": one("n.tif"), "land_use": one("lu_n.tif")})
    terrain = c.terrain.model_copy(update={
        "dem": one("dem.tif"), "manning_raster": one("manning.tif"), "cn_raster": one("cn.tif"), "roughness": rough,
        "objects": [obj.model_copy(update={"section": obj.section.model_copy(update={"table": one("sec.csv")})})],
    })  # fmt: skip
    hydro = c.hydrology.model_copy(update={
        "hms_basin": one("b.basin"), "hms_project": one("p.hms"), "hms_sqlite": one("b.sqlite"),
        "basin_json": one("basin.json"), "polygons": one("polys.geojson"),
        "cn_override": c.hydrology.cn_override.model_copy(update={"land_use": one("lu_cn.tif")}),
    })  # fmt: skip
    gauges = c.storm.gauges.model_copy(
        update={"gauges": [g.model_copy(update={"file": one("rain.csv")}) for g in c.storm.gauges.gauges]}
    )
    storm = c.storm.model_copy(
        update={"depth_grid": one("depth.tif"), "rain_file": one("rain.nc"), "gauges": gauges}
    )
    return c.model_copy(update={
        "grid": c.grid.model_copy(update={"domain": one("domain.geojson"), "cache_dir": one("cache")}),
        "terrain": terrain, "hydrology": hydro, "storm": storm,
        "boundaries": [c.boundaries[0].model_copy(update={"flow": flow})],
        "transmission": c.transmission.model_copy(update={"area": one("bed.geojson")}),
        "arf": c.arf.model_copy(update={"accumulation": one("acc.tif")}),
        "strips": c.strips.model_copy(update={"banks": one("banks.gpkg")}),
        "breaklines": c.breaklines.model_copy(update={"bank_depth_map": one("max_depth.tif")}),
        "outputs": c.outputs.model_copy(update={"observed": [o.model_copy(update={"file": one("obs.csv")}) for o in c.outputs.observed]}),
        "data_tables": c.data_tables.model_copy(update={"file": one("tables.json")}),
    })  # fmt: skip


@pytest.fixture
def shapes() -> RunConfig:
    """A job holding one of every part that carries a path, its paths absolute; nothing of it is read."""
    return RunConfig.model_validate({
        "grid": {"dx": 4.0, "extent": [X0, Y0 - 96.0, X0 + 200.0, Y0]},
        "terrain": {"dem": "C:/a/dem.tif", "roughness": {"form": "grid", "raster": "C:/a/n.tif"},
                    "objects": [{"kind": "embankment", "coordinates": [[X0, Y0], [X0 + 50.0, Y0]],
                                 "section": {"rows": [{"station": 0.0, "crest_z": 101.0}]}}]},
        "hydrology": {"cn_override": {"by": "land_use", "land_use": "C:/a/lu.tif", "classes": [{"code": 1, "curve_number": 80}]}},
        "storm": {"kind": "gauges", "gauges": {"gauges": [{"name": "g", "x": X0, "y": Y0, "file": "C:/a/g.csv"}]}},
        "boundaries": [{"kind": "flow", "coordinates": [[X0, Y0], [X0, Y0 - 50.0]], "flow": {"file": "C:/a/q.csv"}}],
        "outputs": {"observed": [{"name": "o", "file": "C:/a/o.csv", "compare": "line", "target": "x"}]},
    })  # fmt: skip


def test_the_walk_reaches_every_slot_once_and_resolve_makes_each_absolute(shapes, tmp_path):
    relative = _every_slot(shapes, lambda name: f"./in/{name}")
    values = path_values(relative)
    assert len(values) == len(SLOTS) and all(is_relative_text(v) for v in values), values
    resolved = resolve_paths(relative, tmp_path)
    assert all(Path(v).is_absolute() for v in path_values(resolved))
    assert sorted(path_values(resolved)) == sorted(
        str((tmp_path / "in" / Path(v).name).resolve()) for v in values
    )
    assert resolved._portable == frozenset(path_values(resolved))
    run = tmp_path / "runs" / "r1"
    text = json.loads(resolved_text(resolved, run))
    assert text["terrain"]["dem"] == "../../in/dem.tif"
    assert text["boundaries"][0]["flow"]["file"] == "../../in/flow.csv"
    assert text["strips"]["banks"] == "../../in/banks.gpkg"


def test_an_absolute_job_writes_the_text_it_always_wrote(shapes, tmp_path):
    cfg = resolve_paths(shapes, tmp_path)
    assert cfg._portable == frozenset()
    assert resolved_text(cfg, tmp_path / "run") == shapes.model_dump_json(indent=2)


def test_relative_to_marks_its_paths_and_keeps_a_path_on_another_drive(tmp_path):
    assert relative_to(str(tmp_path / "a" / "b.tif"), tmp_path) == "./a/b.tif"
    assert relative_to(str(tmp_path / "b.tif"), tmp_path / "run") == "../b.tif"
    assert relative_to(str(tmp_path), tmp_path / "run") == "../" and relative_to(str(tmp_path), tmp_path) == "./"
    other = "Q:/elsewhere/b.tif" if not str(tmp_path).upper().startswith("Q:") else "R:/elsewhere/b.tif"
    assert relative_to(other, tmp_path) == other


def _project(root: Path) -> Path:
    """A project folder: its DEM, and a job beside its runs naming it relative."""
    (root / "data").mkdir(parents=True)
    write_dem(root / "data" / "tilted.tif", tilted_box(100, 48, 2.0, 0.01), 2.0)
    job = {
        "project": {"name": "moved"},
        "grid": {"dx": 4.0, "extent": [X0, Y0 - 96.0, X0 + 200.0, Y0], "cache_dir": "../cache"},
        "terrain": {"dem": "../../data/tilted.tif", "manning": 0.04},
        "storm": {"kind": "uniform", "depth_mm": 10.0, "duration_min": 5.0},
        "run": {"backend": "cpu", "duration_s": 120.0},
        "outputs": {
            "map_every_s": 0.0,
            "live_every_s": 0.0,
            "series_every_s": 30.0,
            "pixels": {"enabled": False},
        },
    }
    folder = root / "runs" / "r1"
    folder.mkdir(parents=True)
    (folder / "job.json").write_text(json.dumps(job), encoding="utf-8")
    return folder / "job.json"


def test_a_relative_job_hashes_as_its_absolute_twin(tmp_path):
    path = _project(tmp_path / "p")
    relative = load_job(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["terrain"]["dem"] = str((tmp_path / "p" / "data" / "tilted.tif").resolve())
    data["grid"]["cache_dir"] = str((tmp_path / "p" / "runs" / "cache").resolve())
    twin = path.with_name("twin.json")
    twin.write_text(json.dumps(data), encoding="utf-8")
    assert job_hash(relative) == job_hash(load_job(twin))
    assert relative.terrain.dem == load_job(twin).terrain.dem


def test_a_run_of_a_relative_job_is_read_back_after_its_project_is_moved(tmp_path):
    path = _project(tmp_path / "p")
    summary = run_job(load_job(path), path.parent)
    assert summary.exit_code == 0, summary.message
    written = json.loads((path.parent / CONFIG_FILE).read_text(encoding="utf-8"))
    assert written["terrain"]["dem"] == "../../data/tilted.tif" and written["grid"]["cache_dir"] == "../cache"
    assert read_resolved(path.parent).model_dump() == load_job(path).model_dump()
    moved = (
        tmp_path / "elsewhere" / "p2"
    )  # the cache's arrays stay mapped in this process: copied, and the old ground gone
    shutil.copytree(tmp_path / "p", moved)
    shutil.rmtree(tmp_path / "p" / "data")
    assert not (tmp_path / "p" / "data" / "tilted.tif").exists()
    again = read_resolved(moved / "runs" / "r1")
    assert (
        Path(again.terrain.dem) == (moved / "data" / "tilted.tif").resolve()
        and Path(again.terrain.dem).is_file()
    )
    assert Path(again.grid.cache_dir) == (moved / "runs" / "cache").resolve()


def test_map_paths_with_nothing_to_change_is_the_same_job(shapes):
    assert map_paths(shapes, lambda value: value) is shapes
