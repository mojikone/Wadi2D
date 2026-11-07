# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Breaklines row of Structures, without QGIS: what the job gets from a layer, and that the engine takes it (W36)."""

from __future__ import annotations

import ast
from pathlib import Path

from wadi2d_qgis import job_builder
from wadi2d_qgis.job_builder import Feature, build_job, problems

from tests.plugin.test_contract import full_values
from wadi2d.config import schema as config

LINE = [[400000.0, 2700000.0], [400100.0, 2700050.0]]
LINE_Z = [[400000.0, 2700000.0, 512.0], [400100.0, 2700050.0, 511.0]]
STRUCTURES = Path(job_builder.__file__).with_name("sections") / "structures.py"


def objects_of(tmp_path: Path, *features: Feature) -> list[dict]:
    data = full_values(tmp_path, structures={"breakline": list(features)})
    return build_job(data, tmp_path / "out")["terrain"]["objects"]


def test_a_breakline_with_no_field_reads_the_dem_even_from_a_layer_with_z(tmp_path: Path) -> None:
    plain, with_z = objects_of(tmp_path, Feature("LineString", LINE), Feature("LineString", LINE_Z))
    for entry in (plain, with_z):
        assert entry["kind"] == "breakline"
        assert "z" not in entry and "z_constant" not in entry
    assert with_z["coordinates"] == [[400000.0, 2700000.0], [400100.0, 2700050.0]]


def test_the_elevation_field_overrides_the_ground_line_by_line(tmp_path: Path) -> None:
    given, left = objects_of(
        tmp_path,
        Feature("LineString", LINE_Z, {"crest_z": 513.5}),
        Feature("LineString", LINE, {"crest_z": None}),
    )
    assert given["z_constant"] == 513.5
    assert "z" not in given
    assert "z_constant" not in left


def test_a_breakline_needs_no_elevation_to_run(tmp_path: Path) -> None:
    data = full_values(tmp_path, structures={"breakline": [Feature("LineString", LINE)]})
    assert not [p for p in problems(data) if "elevation" in p]


def test_a_job_with_breaklines_passes_the_engine_validation(tmp_path: Path) -> None:
    data = full_values(tmp_path)
    data["structures"]["breakline"] = [
        Feature("LineString", LINE),
        Feature("LineString", LINE, {"crest_z": 505.0}),
    ]
    parsed = config.RunConfig.model_validate(build_job(data, tmp_path / "out"))
    kinds = [o.kind for o in parsed.terrain.objects]
    assert kinds.count("breakline") == 2
    assert (tmp_path / "out" / "inputs" / "breakline.geojson").is_file()


def test_every_structure_kind_the_dock_sends_is_an_engine_kind() -> None:
    kinds = set(config.TerrainObject.model_fields["kind"].annotation.__args__)
    assert set(job_builder.STRUCTURE_KINDS) <= kinds
    assert "breakline" in job_builder.STRUCTURE_KINDS


def test_the_structures_section_offers_a_breakline_layer_with_an_elevation_field() -> None:
    # read from the source, since the section itself needs QGIS
    tree = ast.parse(STRUCTURES.read_text(encoding="utf-8"))
    related = next(
        node.value for node in tree.body if isinstance(node, ast.Assign) and node.targets[0].id == "RELATED"
    )
    rows = ast.literal_eval(related)
    label, fields = rows["breakline"]
    assert label == "Breaklines"
    assert list(fields) == ["crest_z"]
    assert set(rows) <= set(job_builder.STRUCTURE_KINDS)
