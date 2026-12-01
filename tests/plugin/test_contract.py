# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The plugin against the real engine's schema. These tests may import the engine; the plugin never does."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from wadi2d_qgis import entry_rows, job_builder
from wadi2d_qgis.job_builder import Feature, SchemaView, basin_job, build_job, merge_hms, preview_job
from wadi2d_qgis.sections import basin_rows
from wadi2d_qgis.shaped import END_KEYS, LINING, OBJECT_PATH, SECTION_PATH, SHAPE_KEYS, SHAPED_KINDS

config = pytest.importorskip("wadi2d.config.schema")
SAMPLE = Path(__file__).with_name("schema_sample.json")
PATHS = (
    job_builder.DX,
    job_builder.MANNING,
    job_builder.DURATION,
    job_builder.RAIN_DEPTH,
    job_builder.RAIN_DURATION,
    job_builder.CURVE_NUMBER,
    job_builder.SUBBASIN_MODE,
    job_builder.BOUNDARY_KIND,
    job_builder.BOUNDARY_STAGE,
    job_builder.BOUNDARY_SLOPE,
    job_builder.SPILLWAY_C,
    job_builder.MESH_ENABLED,
    job_builder.MESH_COARSE,
    job_builder.MESH_FINE_AREA,
    job_builder.MESH_MID_AREA,
    job_builder.MESH_ZONE_DX,
    job_builder.MESH_LINE_NEAR,
    job_builder.MESH_LINE_ROWS,
    job_builder.MESH_LINE_FAR,
    job_builder.LOCAL_STEPS,
    job_builder.MAP_EVERY,
    job_builder.PIXELS_ON,
    job_builder.SMOOTH_ON,
    job_builder.EXCLUDE_LUMPED,
    job_builder.LUMPED_ENTRY,
    job_builder.LUMPED_ONLY,
    job_builder.ARF_BY_ELEMENT,
    job_builder.BACKEND,
    job_builder.BREAK_RISE,
    job_builder.BREAK_REACH,
    job_builder.BREAK_DEPTH,
    job_builder.BREAK_CREST,
    job_builder.BREAK_DISC,
    job_builder.BREAK_SLOPE,
    job_builder.BREAK_OFFSET,
    job_builder.STRIPS_ENABLED,
    job_builder.STRIPS_CELL_MIN,
    job_builder.STRIPS_CELL_MAX,
    job_builder.STRIPS_FRACTION,
    job_builder.STRIPS_OUTSIDE,
    basin_rows.STREAM_THRESHOLD,
    basin_rows.LAG_METHOD,
    basin_rows.REACH_ROUTING,
    basin_rows.BASIN_JSON,
    basin_rows.HANDBACK_ELEMENT,
    basin_rows.TRANSMISSION_ON,
    basin_rows.TRANSMISSION_RATE,
    *(SECTION_PATH + key for key in SHAPE_KEYS),
    *(OBJECT_PATH + key for key in (*END_KEYS, LINING)),
    entry_rows.STORM_AREA,
    entry_rows.SUBBASIN_ENTRY,
    entry_rows.SUBBASIN_OUTLET,
    entry_rows.INFLOW_ELEMENT,
    entry_rows.INFLOW_ENTRY,
    entry_rows.INFLOW_ENTERS,
)


@pytest.fixture
def real() -> SchemaView:
    return SchemaView(config.json_schema())


@pytest.mark.parametrize("path", PATHS)
def test_every_path_the_dock_binds_exists_in_the_engine(real: SchemaView, path: str) -> None:
    assert real.has(path)


def test_the_entry_rules_the_dock_offers_are_the_engines_and_point_is_its_default(real: SchemaView) -> None:
    """W103: a job read back pins an entry the job leaves out at the engine's default. W105: an inflow also takes
    'edge', the pour point of the catchments it brings in."""
    for path in (entry_rows.SUBBASIN_ENTRY, entry_rows.INFLOW_ENTRY):
        assert real.default(path) == entry_rows.ENTRY_POINT
    assert set(real.enum(entry_rows.SUBBASIN_ENTRY)) == {entry_rows.ENTRY_POINT, entry_rows.ENTRY_WADI}
    assert set(real.enum(entry_rows.INFLOW_ENTRY)) == {entry_rows.ENTRY_POINT, entry_rows.ENTRY_WADI, entry_rows.ENTRY_EDGE}
    assert set(entry_rows.ENTRY_WORDS) - {None} == set(real.enum(entry_rows.SUBBASIN_ENTRY))
    assert set(entry_rows.INFLOW_ENTRY_WORDS) == set(real.enum(entry_rows.INFLOW_ENTRY))
    assert real.default(entry_rows.INFLOW_ENTERS) is True


def test_the_last_points_are_the_engines_field_and_none_is_its_default(real: SchemaView) -> None:
    """W105: the dock writes the list only off the engine's default, every dam."""
    from wadi2d_qgis import last_point_rows

    assert real.has(last_point_rows.LAST_POINTS)
    assert real.default(last_point_rows.LAST_POINTS, "absent") is None


def test_every_reach_routing_scheme_of_the_engine_has_words_in_the_dock(real: SchemaView) -> None:
    assert set(real.enum(basin_rows.REACH_ROUTING)) == set(basin_rows.ROUTING_WORDS)
    assert real.default(basin_rows.REACH_ROUTING) == "hms"


def test_every_engine_choice_has_words_in_the_dock_and_the_default_is_automatic(real: SchemaView) -> None:
    assert set(real.enum(job_builder.BACKEND)) == set(job_builder.BACKEND_WORDS)
    assert real.default(job_builder.BACKEND) == "auto"


def test_a_cpu_choice_from_the_dock_is_a_valid_job_and_the_default_is_left_out(tmp_path: Path) -> None:
    chosen = build_job(full_values(tmp_path, backend="cpu"), tmp_path / "out")
    assert config.RunConfig.model_validate(chosen).run.backend == "cpu"
    left = build_job(full_values(tmp_path, backend=None), tmp_path / "out")
    assert "backend" not in left["run"]
    assert config.RunConfig.model_validate(left).run.backend == "auto"


def test_the_smooth_tick_is_a_valid_job_and_the_default_is_left_out(tmp_path: Path) -> None:
    """W50: the polygons and the depth picture are off unless ticked; the job says so only when ticked."""
    assert config.RunConfig().outputs.smooth.enabled is False
    left = build_job(full_values(tmp_path, smooth=None), tmp_path / "out")
    assert "smooth" not in left["outputs"]
    ticked = build_job(full_values(tmp_path, smooth=True), tmp_path / "out")
    assert config.RunConfig.model_validate(ticked).outputs.smooth.enabled is True
    off = build_job(full_values(tmp_path, pixels=False, smooth=True), tmp_path / "out")
    assert config.RunConfig.model_validate(off).outputs.pixels.enabled is False


def test_every_study_path_the_dock_binds_exists_and_every_unit_has_words(real: SchemaView) -> None:
    from wadi2d_qgis import study_rows as s

    for path in (s.AREA_COUNT, s.AREA_MIN, s.AREA_MAX, s.BRACKET_RATIO, s.BRACKET_MAX, s.UNITS, "arf.bracket"):
        assert real.has(path), path
    assert set(real.enum(s.UNITS)) == set(s.UNIT_WORDS)


@pytest.mark.parametrize(
    "changes",
    [
        {"spacing": "listed", "listed": "90, 10, 30, 30, 20.971"},
        {"spacing": "spaced", "count": 6, "smallest": 10.0, "largest": 600.0},
        {"spacing": "spaced", "count": 7, "smallest": 3.3, "largest": 777.0},
        {"spacing": "spaced", "count": 2, "smallest": 20.971, "largest": 211.085},
    ],
)
def test_the_storm_areas_the_dock_shows_are_the_engines(tmp_path: Path, changes: dict) -> None:
    """The label answers at every key press, so it does the sum itself; this keeps it the engine's sum."""
    from wadi2d_qgis import study_rows as s

    from wadi2d.arf import storm_areas

    form = {"spacing": "bracket", "listed": "", "count": 6, "smallest": 10.0, "largest": 600.0, "composite": False,
            "accumulation": None, "units": "cells", **changes}  # fmt: skip
    job = build_job({**full_values(tmp_path), "study": s.study_job(form)}, tmp_path / "out")
    assert s.study_areas(form) == storm_areas(config.RunConfig.model_validate(job))


@pytest.mark.parametrize(
    ("low", "high", "largest", "whole_below"),
    [(10.0, 2000.0, 0.05, False), (10.0, 2000.0, 0.02, False), (0.5, 50.0, 0.01, False), (0.5, 50.0, 0.01, True),
     (20.971, 211.085, 0.013, False), (74.3, 74.3, 0.05, False)],
)  # fmt: skip
def test_the_arf_step_areas_the_dock_shows_are_the_engines(tmp_path: Path, low, high, largest, whole_below) -> None:
    """The dock places the ARF-step runs itself, to show them before the study; this keeps them the engine's."""
    from wadi2d_qgis import study_rows as s

    from wadi2d.arf import storm_areas

    table = {
        "areas_km2": [1.0, 5.0, 10.0, 20.0, 30.0, 40.0, 50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0],
        "factors": [0.999, 0.994, 0.987, 0.976, 0.965, 0.956, 0.948, 0.913, 0.864, 0.776, 0.694, 0.606],
        "reduces_below_table": not whole_below,
    }  # fmt: skip
    form = {"spacing": s.ARF_STEP, "listed": "", "count": 6, "smallest": 10.0, "largest": 600.0, "arf_step": largest,
            "composite": False, "accumulation": None, "units": "cells"}  # fmt: skip
    lines = [Feature("LineString", [[0.0, 0.0], [1.0, 1.0]], {"name": f"L{n}", s.AREA_KEY: a}) for n, a in enumerate((low, high))]
    values = {**full_values(tmp_path), "design": lines}
    job = build_job({**values, "study": s.study_job(form)}, tmp_path / "out")
    job["storm"] = {"kind": "hypothetical", "depth_mm": 100.0, "duration_min": 1440.0, "time_percent": [0.0, 100.0],
                    "depth_percent": [0.0, 100.0], "arf": table}  # fmt: skip
    engine = storm_areas(config.RunConfig.model_validate(job))
    assert s.arf_step_areas(form, values, table) == pytest.approx(engine, rel=1e-12)
    from wadi2d_qgis import study_rows as s

    form = {"spacing": "bracket", "listed": "", "count": 6, "smallest": 10.0, "largest": 600.0, "composite": True,
            "accumulation": str(tmp_path / "acc.tif"), "units": "km2"}  # fmt: skip
    line = Feature("LineString", [[400000.0, 2700000.0], [400100.0, 2700050.0]], {"drainage_area_km2": 20.971})
    job = build_job({**full_values(tmp_path, design=[line]), "study": s.study_job(form)}, tmp_path / "out")
    cfg = config.RunConfig.model_validate(job)
    assert cfg.arf.bracket and cfg.arf.accumulation_units == "km2"
    assert cfg.outputs.lines[0].drainage_area_km2 == 20.971


def test_the_suggest_settings_from_the_dock_pass_the_engine_validation(tmp_path: Path, real: SchemaView) -> None:
    from wadi2d_qgis.suggest_lines import suggest_problems

    lines = {
        "bank_rise_m": 3.0, "bank_reach_m": 250.0, "bank_depth_m": 0.3, "crest_height_m": 0.7, "disc_radius_m": 30.0,
        "ground_slope_max": 0.2, "bank_depth_map": str(tmp_path / "dem.tif"), "depth_map_unset": False,
    }  # fmt: skip
    job = build_job(full_values(tmp_path, breaklines=lines), tmp_path / "out")
    parsed = config.RunConfig.model_validate(job)
    assert parsed.breaklines.bank_rise_m == 3.0 and parsed.breaklines.bank_depth_map.endswith("dem.tif")
    assert set(job_builder.BREAK_KEYS) <= set(config.Breaklines.model_fields) and "depth_map_unset" not in job["breaklines"]
    without = build_job(full_values(tmp_path, breaklines={**lines, "bank_depth_map": None, "depth_map_unset": True}), tmp_path / "o2")
    assert "bank_depth_map" not in without["breaklines"]
    assert config.RunConfig.model_validate(without).breaklines.bank_depth_map is None
    assert suggest_problems(full_values(tmp_path, breaklines={**lines, "depth_map_unset": True})) == [
        "The depth map for the banks must be a raster layer backed by a file: a run's max_depth.tif, or none."
    ]
    assert suggest_problems(full_values(tmp_path, breaklines=lines)) == []
    assert real.default(job_builder.BREAK_RISE) == 2.0
    assert "breaklines" not in build_job(full_values(tmp_path), tmp_path / "o3")


def test_the_lumped_entry_words_name_every_choice_the_engine_has(real: SchemaView) -> None:
    assert set(real.enum(job_builder.LUMPED_ENTRY)) == set(job_builder.LUMPED_ENTRY_WORDS)


def test_the_frozen_sample_still_matches_the_engine() -> None:
    assert json.loads(SAMPLE.read_text("utf-8")) == config.json_schema()


def test_schema_view_resolves_references_lists_and_nullable_fields(real: SchemaView) -> None:
    low, high = real.bounds(job_builder.DX)
    assert low < high
    assert real.default(job_builder.MANNING) > 0.0
    assert real.tip(job_builder.DX)
    assert set(real.enum(job_builder.BOUNDARY_KIND)) == {"stage", "normal", "free", "flow"}
    assert real.bounds(job_builder.CURVE_NUMBER)[1] == 100.0
    assert not real.has("grid.no_such_field")


def full_values(tmp_path: Path, **changes) -> dict:
    dem = tmp_path / "dem.tif"
    dem.write_bytes(b"x")
    line = [[400000.0, 2700000.0], [400100.0, 2700050.0]]
    ring = [[[400000.0, 2699000.0], [401000.0, 2699000.0], [401000.0, 2700000.0], [400000.0, 2699000.0]]]
    base = {
        "dem": str(dem), "crs": "EPSG:32640", "pixel": 0.5, "dx": 20.0, "manning": 0.04,
        "domain": [Feature("Polygon", ring)], "rain_mm_h": 25.0, "rain_hours": 6.0, "curve_number": 80.0,
        "duration_h": 12.0,
        "structures": {
            "crest_line": [Feature("LineString", line, {"crest_z": 512.0})],
            "wall": [Feature("LineString", line)],
            "spillway": [Feature("LineString", line, {"crest_z": 510.0, "coefficient": 2.1, "length": 50.0})],
            "burn_line": [Feature("LineString", line, {"crest_z": 498.0})],
        },
        "boundaries": [
            Feature("LineString", line, {"kind": "normal", "value": 0.01}),
            Feature("LineString", line, {"kind": "stage", "value": 2.0}),
            Feature("LineString", line, {"kind": "free", "value": None}),
        ],
        "design": [Feature("Point", [400050.0, 2699500.0], {"name": "Dam"}), Feature("LineString", line)],
    }  # fmt: skip
    return {**base, **changes}


def test_a_full_job_passes_the_engine_validation(tmp_path: Path) -> None:
    job = build_job(full_values(tmp_path), tmp_path / "out")
    parsed = config.RunConfig.model_validate(job)
    assert parsed.grid.dx == 20.0
    assert len(parsed.terrain.objects) == 4
    assert parsed.storm.kind == "uniform"
    assert parsed.storm.depth_mm == 150.0
    assert parsed.outputs.points[0].name == "Dam"


def test_a_flow_line_reaches_the_engine_with_its_file_and_one_without_stops_the_run(tmp_path: Path) -> None:
    line = [[400000.0, 2700000.0], [400100.0, 2700050.0]]
    flow = Feature("LineString", line, {"kind": "flow", "value": None, "file": "D:/inflow.csv"})
    parsed = config.RunConfig.model_validate(build_job(full_values(tmp_path, boundaries=[flow]), tmp_path / "out"))
    (b,) = parsed.boundaries
    assert b.kind == "flow" and b.flow.file == "D:/inflow.csv" and b.flow.distribution == "normal_depth"
    bare = Feature("LineString", line, {"kind": "flow", "value": None, "file": None})
    assert any("needs its hydrograph" in p for p in job_builder.problems(full_values(tmp_path, boundaries=[bare])))  # a file or a typed table (W101)
    assert not any("needs its hydrograph" in p for p in job_builder.problems(full_values(tmp_path, boundaries=[flow])))


def test_a_flow_line_s_momentum_and_direction_reach_the_engine_only_off_their_defaults(tmp_path: Path) -> None:
    """W75: the Boundaries table's two columns; the engine's defaults are the table's (W70)."""
    from wadi2d_qgis.boundary_rows import DIRECTIONS, MOMENTUM_DEFAULT, job_properties, new_row

    flow_field = config.FlowHydrograph.model_fields
    assert flow_field["momentum"].default is MOMENTUM_DEFAULT and flow_field["direction"].default == DIRECTIONS[0]
    assert set(DIRECTIONS) == set(flow_field["direction"].annotation.__args__)
    line = [[400000.0, 2700000.0], [400100.0, 2700050.0]]
    plain = new_row({"fid": 1, "label": "L", "kind": "flow", "file": "D:/q.csv"}, "flow", None, {})
    assert "momentum" not in job_properties(plain) and "direction" not in job_properties(plain)
    own = new_row({"fid": 2, "label": "M", "kind": "flow", "file": "D:/q.csv", "momentum": "no", "direction": "Left"},
                  "flow", None, {})  # fmt: skip
    features = [Feature("LineString", line, job_properties(row)) for row in (plain, own)]
    parsed = config.RunConfig.model_validate(build_job(full_values(tmp_path, boundaries=features), tmp_path / "out"))
    first, second = parsed.boundaries
    assert first.flow.momentum is True and first.flow.direction == "auto"
    assert "momentum" not in first.flow.model_fields_set  # left to the engine: a quadtree drops it with a warning
    assert second.flow.momentum is False and second.flow.direction == "left"


def test_the_table_s_ladder_is_the_engines() -> None:
    """The table answers at every key press, so it does the sum itself; this is what keeps it the engine's sum."""
    from wadi2d_qgis.mesh_rows import rung_size

    from wadi2d.mesh.build import line_sizes

    ladders = [(10.0, 40.0), (10.0, 80.0), (5.0, 40.0), (0.5, 8.0), (20.0, 20.0), (7.0, 56.0), (2.5, 160.0)]
    fractions = (0.1, 0.5, 0.99, 1.0, 1.01, 1.5, 1.999, 2.0, 2.5, 3.0, 4.0, 7.9, 8.0, 15.0, 16.0, 33.0, 100.0)
    for finest, coarsest in ladders:
        for fraction in fractions:
            near = min(finest * fraction, 300.0)
            far = near * 3.0
            job = {
                "grid": {"dx": finest},
                "mesh": {
                    "enabled": True, "coarse_dx": coarsest,
                    "lines": [{"coordinates": [(0.0, 0.0), (1.0, 1.0)], "near_dx": near, "far_dx": far}],
                },
            }  # fmt: skip
            got = line_sizes(config.RunConfig.model_validate(job))[0]
            assert rung_size(near, finest, coarsest) == got["near"], (finest, coarsest, near)
            assert rung_size(far, finest, coarsest) == got["far"], (finest, coarsest, far)


def test_the_note_on_tiles_is_the_engines() -> None:
    from wadi2d.solver.layout import TILE

    assert job_builder.TILE_CELLS == TILE


def test_the_rows_in_a_job_pass_the_engine_validation(tmp_path: Path) -> None:
    line = Feature("LineString", [[0.0, 0.0], [10.0, 0.0]], {"name": "Wadi", "near_dx": 15.0, "rows": 6, "far_dx": 30.0})
    mesh = {"coarse_dx": 80.0, "fine_km2": 10.0, "mid_km2": 1.0, "zones": [], "lines": [line]}
    parsed = config.RunConfig.model_validate(build_job(full_values(tmp_path, mesh=mesh), tmp_path / "out"))
    assert parsed.mesh.lines[0].rows == 6
    assert parsed.mesh.lines[0].near_dx == 15.0


def test_a_mesh_without_lines_from_the_dock_is_what_the_engine_had_before(tmp_path: Path) -> None:
    mesh = {"coarse_dx": 80.0, "fine_km2": 10.0, "mid_km2": 1.0, "zones": [], "lines": []}
    parsed = config.RunConfig.model_validate(build_job(full_values(tmp_path, mesh=mesh), tmp_path / "out"))
    assert parsed.mesh.lines == []


def test_the_cell_grid_names_are_the_engines() -> None:
    from wadi2d_qgis import protocol

    from wadi2d.products import cell_grid

    assert protocol.CELL_GRID_FILE == cell_grid.CELL_GRID_FILE
    assert protocol.CELL_GRID_LAYER == cell_grid.CELL_GRID_LAYER


def test_every_shaped_kind_the_dock_offers_is_an_engine_kind() -> None:
    kinds = config.TerrainObject.model_fields["kind"].annotation.__args__
    assert set(SHAPED_KINDS) == set(config.SHAPED_KINDS)
    assert set(SHAPED_KINDS) <= set(kinds)


def test_jobs_with_every_shaped_object_pass_the_engine_validation(tmp_path: Path) -> None:
    table = tmp_path / "s.csv"
    table.write_text("station,bed_z,left_top_z,right_top_z\n0,100,103,102\n100,99,102,101\n", encoding="utf-8")
    line = [[400000.0, 2700000.0], [400100.0, 2700050.0]]
    structures = {
        "embankment": [Feature("LineString", line, {"crest_z": 110.0, "width": 6.0, "openings": "10-20 left; 40-50"})],
        "channel": [
            Feature("LineString", line, {"bed_start_z": 100.0, "bed_slope": 0.01, "width": 4.0, "lining_n": 0.02}),
        ],
        "channel_dyke": [
            Feature("LineString", line, {"table": str(table), "start_end": "taper", "taper_length": 30.0}),
            Feature("LineString", line, {"crest_z": 99.0, "top_z": 103.0, "end_end": "closed"}),
            Feature("LineString", line, {"crest_z": 99.0, "freeboard": 0.5, "water_depth": 2.0}),
        ],
    }
    data = full_values(tmp_path, structures=structures, terrain_map=True)
    parsed = config.RunConfig.model_validate(build_job(data, tmp_path / "out"))
    assert [o.kind for o in parsed.terrain.objects].count("channel_dyke") == 3
    assert parsed.outputs.terrain_map is True
    assert parsed.terrain.objects[0].openings[0].side == "left"
    assert config.RunConfig.model_validate(preview_job(data, tmp_path / "p")).storm.kind == "none"


def test_an_extent_job_passes_the_engine_validation(tmp_path: Path) -> None:
    values = full_values(tmp_path, domain=None, extent=(400000.0, 2699000.0, 401000.0, 2700000.0))
    assert config.RunConfig.model_validate(build_job(values, tmp_path / "out")).grid.extent is not None


def test_an_hms_job_passes_the_engine_validation(tmp_path: Path) -> None:
    job = build_job(full_values(tmp_path, hms={"folder": "x"}), tmp_path / "out")
    imported = {
        "storm": {"kind": "uniform", "depth_mm": 120.0, "duration_min": 1440.0},
        "hydrology": {"hms_basin": "b.basin", "subbasins": [{"name": "S1", "mode": "lumped"}]},
        "run": {"duration_s": 7200.0},
    }
    merged = merge_hms(job, imported, {"modes": {"S1": "2d"}})
    parsed = config.RunConfig.model_validate(merged)
    assert parsed.hydrology.subbasins[0].mode == "2d"


@pytest.mark.data
def test_the_block_2_project_goes_through_the_real_import_into_a_valid_job(
    hms_project_dir: Path, tmp_path: Path
) -> None:
    from wadi2d.engine.cli import main

    found = job_builder.hms_files(hms_project_dir)
    assert "FM_100yr.met" in found["met"]
    names = job_builder.hms_subbasins(hms_project_dir / "Basin_1.basin")
    assert len(names) == 18
    modes = dict.fromkeys(names, "lumped") | {names[0]: "2d"}
    hms = {
        "folder": str(hms_project_dir),
        "basin": "Basin_1.basin",
        "met": "FM_100yr.met",
        "control": "Control_1.control",
        "modes": modes,
    }
    imported = tmp_path / "hms_import.json"
    assert main(job_builder.hms_import_args(hms, imported)) == 0
    job = build_job(full_values(tmp_path, hms=hms), tmp_path / "out")
    merged = merge_hms(job, json.loads(imported.read_text("utf-8")), hms)
    parsed = config.RunConfig.model_validate(merged)
    assert parsed.storm.kind == "hypothetical"
    assert parsed.run.duration_s > 3600.0
    assert parsed.hydrology.hms_basin.endswith("Basin_1.basin")
    assert parsed.hydrology.subbasins[0].mode == "2d"
    assert parsed.hydrology.subbasins[0].outlet is not None
    assert parsed.hydrology.curve_number == 80.0
    assert parsed.terrain.manning == 0.04


def test_the_map_interval_and_the_pixel_switch_reach_a_valid_job(tmp_path: Path, real: SchemaView) -> None:
    values = full_values(tmp_path, map_every_s=300.0, pixels=False)
    job = build_job(values, tmp_path / "run")
    assert job["outputs"]["map_every_s"] == 300.0
    assert job["outputs"]["pixels"]["enabled"] is False
    config.RunConfig.model_validate(job)
    assert real.default(job_builder.MAP_EVERY) == 900.0
    assert real.default(job_builder.PIXELS_ON) is True


def test_pixel_maps_stay_on_unless_switched_off(tmp_path: Path) -> None:
    job = build_job(full_values(tmp_path, pixels=True), tmp_path / "run")
    assert "pixels" not in job["outputs"]


def test_handbacks_and_the_bed_loss_pass_through_the_dock_untouched() -> None:
    """D6c and D6d have no dock rows yet: a job that carries them keeps them, and the engine takes it."""
    line = {"name": "Line", "coordinates": [[0.0, 0.0], [0.0, 100.0]], "element": "R1"}
    bed = {"enabled": True, "rate_mm_h": 25.0}
    job = {"hydrology": {"handbacks": [line]}, "transmission": bed, "run": {"duration_s": 60.0}}
    imported = {"hydrology": {"hms_basin": "x.basin"}, "run": {"duration_s": 3600.0}}
    merged = merge_hms(job, imported, {"modes": {}})
    assert merged["hydrology"]["handbacks"] == [line]
    assert merged["transmission"] == bed
    cfg = config.RunConfig.model_validate(merged)
    assert cfg.hydrology.handbacks[0].element == "R1"
    assert cfg.transmission.enabled


def test_a_generated_basin_job_and_its_generation_job_pass_the_engine_validation(tmp_path: Path, real: SchemaView) -> None:
    line = [[400000.0, 2700000.0], [400100.0, 2700050.0]]
    basin = {
        "json": str(tmp_path / "wadi2d_basin" / "basin.json"),
        "settings": {"stream_threshold_km2": 10.0, "lag_method": "hms_kirpich"},
        "pour_points": [],
        "modes": {"S1": "lumped", "S2": "2d"},
    }
    values = full_values(
        tmp_path, basin=basin, transmission={"rate_mm_h": 25.0},
        handbacks=[Feature("LineString", line, {"name": "Wadi", "element": "R1"})],
    )  # fmt: skip
    parsed = config.RunConfig.model_validate(build_job(values, tmp_path / "out"))
    assert parsed.hydrology.basin_json.endswith("basin.json")
    assert [(s.name, s.mode) for s in parsed.hydrology.subbasins] == [("S1", "lumped"), ("S2", "2d")]
    assert parsed.basin.lag_method == "hms_kirpich" and parsed.basin.stream_threshold_km2 == 10.0
    assert parsed.hydrology.handbacks[0].element == "R1" and parsed.hydrology.handbacks[0].name == "Wadi"
    assert parsed.transmission.enabled and parsed.transmission.rate_mm_h == 25.0
    made = config.RunConfig.model_validate(basin_job(values, tmp_path / "wadi2d_basin"))
    assert made.hydrology.basin_json is None and made.storm.kind == "none" and not made.transmission.enabled
    assert made.basin.lag_method == "hms_kirpich" and made.outputs.points[0].name == "Dam"
    assert set(real.enum(basin_rows.LAG_METHOD)) == set(basin_rows.LAG_WORDS)
    assert real.default(basin_rows.TRANSMISSION_ON) is False


def test_the_route_names_of_the_rows_are_the_engines() -> None:
    from wadi2d.basin.job import MODE_2D, MODE_LUMPED
    from wadi2d.basin.routes import ROUTE_NONE, ROUTE_REACH

    assert (basin_rows.MODE_LUMPED, basin_rows.MODE_2D) == (MODE_LUMPED, MODE_2D)
    assert (basin_rows.ROUTE_REACH, basin_rows.ROUTE_NONE) == (ROUTE_REACH, ROUTE_NONE)


def test_the_basin_point_kinds_and_the_delineation_defaults_are_the_engines() -> None:
    from wadi2d_qgis import basin_point_rows as rows

    from wadi2d.basin.diversion import METHODS, NEEDS, TABLE_PARAMETERS
    from wadi2d.basin.points import DIVERSION_FIELDS, POINT_KINDS

    assert rows.POINT_KINDS == POINT_KINDS
    assert rows.DIVERSION_METHODS == METHODS and set(rows.DIVERSION_NEEDS) == set(NEEDS)  # W75
    assert rows.DIVERSION_EDITS == DIVERSION_FIELDS and rows.TABLE_PARAMETERS == TABLE_PARAMETERS
    assert set(DIVERSION_FIELDS) <= {name for name, _type in rows.POINT_FIELDS}
    line = [(0.0, 0.0), (10.0, 0.0)]
    shaped = {"section": {"crest_z": 2.0, "bed_z": 0.0, "left_top_z": 2.0, "right_top_z": 2.0}}
    engine_default = {
        kind
        for kind in rows.DELINEATE_KINDS
        if config.TerrainObject(
            kind=kind, coordinates=line, z_constant=1.0, depth=1.0, **(shaped if kind in SHAPED_KINDS else {})
        ).delineates
    }
    assert engine_default == set(rows.DELINEATE_DEFAULT)


def test_the_delineation_ticks_reach_the_generation_job_only(tmp_path: Path) -> None:
    ticks = {"crest_line": True, "wall": False, "burn_line": True}
    settings = {"stream_threshold_km2": 10.0, "lag_method": "kirpich"}
    basin = {"json": None, "settings": settings, "pour_points": [], "delineate": ticks}
    values = full_values(tmp_path, basin=basin)
    made = config.RunConfig.model_validate(basin_job(values, tmp_path / "wadi2d_basin"))
    by_kind = {o.kind: o.delineates for o in made.terrain.objects}
    assert by_kind == {"crest_line": True, "wall": False, "spillway": False, "burn_line": True}
    run = build_job({**values, "basin": {**basin, "json": str(tmp_path / "basin.json")}}, tmp_path / "out")
    assert all("delineate" not in o for o in run["terrain"]["objects"])


def test_a_mesh_job_with_the_storm_unfinished_is_a_valid_job(tmp_path: Path) -> None:
    """Build mesh's stand-in rain (2026-12-01) must be a job the engine reads."""
    meshed, found = job_builder.mesh_values(full_values(tmp_path, rain_mm_h=0.0, rain_hours=0.0, storm=None))
    assert found == []
    config.RunConfig.model_validate(build_job(meshed, tmp_path / "out"))
