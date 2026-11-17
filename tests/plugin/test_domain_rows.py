# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""W101 item 5: the domain from an outline, its folder, its command, its refusals, its words, and the job it reads."""

from __future__ import annotations

from wadi2d_qgis.domain_rows import (
    ALIGN,
    COMPLETE,
    DOMAIN_FILE,
    TRIM,
    domain_args,
    domain_problems,
    domain_words,
    output_folder,
)
from wadi2d_qgis.job_builder import Feature, domain_job

from wadi2d.config.schema import RunConfig


def test_a_new_folder_beside_the_run_each_time(tmp_path) -> None:
    first = output_folder(str(tmp_path / "run"))
    assert first == tmp_path / "run_domain"
    first.mkdir()
    (first / DOMAIN_FILE).write_text("{}", encoding="utf-8")
    assert output_folder(str(tmp_path / "run")) == tmp_path / "run_domain_2", "never written over"
    assert output_folder("").is_dir(), "a temporary one with no output folder"


def test_the_command_and_its_refusals() -> None:
    assert domain_args("j.json", "out", "o.geojson", None, None) == ["domain", "j.json", "--out", "out", "--outline", "o.geojson"]
    assert domain_args("j", "o", "a", "k", "c")[-4:] == ["--keep", "k", "--align", "c"]
    assert domain_args("j", "o", "a", None, None, trim=True)[-1] == "--trim", "W107: the trim only when asked for"
    assert "--trim" not in domain_args("j", "o", "a", None, None)
    assert domain_problems(TRIM, True, True, False) == []
    assert domain_problems(COMPLETE, True, True, False) == []
    assert any("catchments to align to" in p for p in domain_problems(ALIGN, True, True, False))
    assert any("rough outline" in p for p in domain_problems(COMPLETE, True, False, False))


def test_the_report_in_words() -> None:
    """W107: what was added, kept and removed, and why, for Complete upstream and for the trim."""
    complete = {
        "mode": COMPLETE, "outline_km2": 18.2, "ground_km2": 17.9, "no_ground_km2": 0.3, "domain_km2": 20.8,
        "kept_km2": 17.9, "added_km2": 2.9, "removed_km2": 0.0, "not_added_km2": 0.4, "elsewhere_km2": 0.13,
        "catchments_added": [{"km2": 2.5}, {"km2": 0.3}], "slivers_added_km2": 0.1, "catchments_removed": [],
        "slivers_removed_km2": 0.0, "catchments_not_added": [{"km2": 0.4}], "catchments_elsewhere": [],
        "slivers_elsewhere_km2": 0.13, "kept_lines": 3, "stream_threshold_km2": 1.0, "pixel_m": 10.0,
        "notes": ["2 holes inside the domain filled, 0.010 km2"],
    }  # fmt: skip
    text = domain_words(complete)
    assert text.startswith(
        "Domain 20.80 km2 from the outline of 18.20 km2, completed upstream. Added, draining into the outline: 2.90 km2 "
        "(2 catchments with a stream over 1 km2, 0.10 km2 in smaller pieces). Kept: all 17.90 km2 of ground under the "
        "outline; nothing was removed"
    )
    assert "0.13 km2 drains away across a side edge" in text and "Trim to the catchments would remove it" in text
    assert "0.30 km2 of the outline with no ground under it (the sea" in text
    assert "across kept edges: 0.40 km2 (1 catchment with a stream over 1 km2); each needs an inflow there." in text
    assert "holes inside the domain filled" in text and "Check this" not in text
    trim = {**complete, "mode": TRIM, "domain_km2": 20.67, "kept_km2": 17.77, "removed_km2": 0.13, "elsewhere_km2": 0.0,
            "catchments_removed": [], "slivers_removed_km2": 0.13}  # fmt: skip
    text = domain_words(trim)
    assert text.startswith("Domain 20.67 km2 from the outline of 18.20 km2, completed upstream and trimmed to the catchments.")
    assert "Removed: 0.13 km2 (no catchment with a stream over 1 km2, 0.13 km2 in smaller pieces), because its water" in text
    assert "Kept: 17.77 km2 of the 17.90 km2 of ground under the outline." in text and "would remove" not in text


def test_a_domain_far_from_the_area_drawn_is_said_first() -> None:
    """W107: his 0.5.0 test, a trim in all but name, left 0.15 of 1,532.80 km2; under half or over three times the area
    drawn, the words open with it, and say why where the report tells."""
    his = {
        "mode": TRIM, "outline_km2": 1532.7957, "ground_km2": 1440.19, "no_ground_km2": 92.6, "domain_km2": 0.1545,
        "kept_km2": 0.15, "added_km2": 0.0002, "removed_km2": 1440.04, "not_added_km2": 0.0011, "elsewhere_km2": 0.0,
        "catchments_added": [], "slivers_added_km2": 0.0002, "catchments_removed": [{"km2": 359.2}] * 15,
        "slivers_removed_km2": 83.57, "catchments_not_added": [], "kept_lines": 12, "stream_threshold_km2": 7.5,
        "pixel_m": 5.0, "notes": [],
    }  # fmt: skip
    text = domain_words(his)
    assert text.startswith("Check this first: the domain is less than half the outline drawn, 0.15 km2 of 1,532.80 km2.")
    assert "The trim removed most of it" in text and "use Complete upstream, which removes nothing" in text
    sea = {**his, "mode": COMPLETE, "domain_km2": 600.0, "no_ground_km2": 900.0, "removed_km2": 0.0}
    assert "Most of the outline has no ground under it" in domain_words(sea)
    grown = {**his, "mode": COMPLETE, "domain_km2": 5000.0, "removed_km2": 0.0}
    assert domain_words(grown).startswith("Check this first: the domain is 3.3 times the outline drawn")
    assert not domain_words({**his, "mode": COMPLETE, "domain_km2": 1500.0, "removed_km2": 0.0}).startswith("Check")


def test_never_beside_a_run_folder_that_does_not_exist(tmp_path) -> None:
    """W107: his saved model named a run folder in a worker's folder that no longer held it."""
    from wadi2d_qgis.domain_rows import domain_folder

    run = tmp_path / "runs" / "Hybrid2D"
    run.mkdir(parents=True)
    assert domain_folder(str(run)) == (tmp_path / "runs" / "Hybrid2D_domain", "")
    gone = tmp_path / "old worker" / "runs" / "Hybrid2D"
    gone.parent.mkdir(parents=True)  # the folder above it is there, as in his test
    folder, words = domain_folder(str(gone), str(run))
    assert folder == tmp_path / "runs" / "Hybrid2D_domain" and "does not exist" in words and "run opened in the dock" in words
    folder, words = domain_folder(str(gone), "")
    assert folder.is_dir() and not folder.is_relative_to(tmp_path) and "temporary folder" in words
    assert not (gone.parent / "Hybrid2D_domain").exists()


def test_a_scratch_outline_is_said_to_be_lost_on_closing() -> None:
    from wadi2d_qgis.domain_rows import scratch_words

    words = scratch_words([("rough outline", "test rough outline")], "D:/m/runs/Hybrid2D_domain")
    assert 'the rough outline "test rough outline" is a scratch layer' in words and "loses it when it closes" in words
    assert "Make Permanent" in words and "D:/m/runs/Hybrid2D_domain" in words
    assert "are scratch layers" in scratch_words([("rough outline", "a"), ("kept-edge layer", "b")], "f")
    assert scratch_words([], "f") == ""
    align = {
        "mode": ALIGN, "outline_km2": 20.0, "domain_km2": 20.5, "catchments": 1, "rim_removed_km2": 0.1,
        "gap_added_km2": 0.6, "tolerance_m": 100.0, "cell_m": 30.0, "cells_outside_catchments": 0,
        "outside_catchments_km2": 0.0, "cells_outside_catchments_before": 120, "notes": [],
    }  # fmt: skip
    text = domain_words(align)
    assert "aligned to 1 catchment: a rim of 0.10 km2" in text and "(were 120)" in text


def test_the_job_keeps_the_boundary_lines_where_they_lie(tmp_path) -> None:
    dem = tmp_path / "dem.tif"
    dem.write_bytes(b"x")
    flow = Feature("LineString", [[0.0, 0.0], [0.0, 100.0]], {"kind": "flow", "file": None})
    values = {
        "dem": str(dem), "crs": "EPSG:32640", "dx": 10.0, "manning": 0.04, "duration_h": 1.0, "output": str(tmp_path),
        "extent": (0.0, 0.0, 100.0, 100.0), "rain_mm_h": 10.0, "rain_hours": 1.0, "boundaries": [flow],
        "basin": {"json": None, "settings": {"stream_threshold_km2": 2.0, "lag_method": "hms_kirpich"}},
    }  # fmt: skip
    job = domain_job(values, tmp_path / "d")
    assert job["boundaries"] == [{"kind": "free", "coordinates": [[0.0, 0.0], [0.0, 100.0]]}], "a flow line with no hydrograph yet"
    cfg = RunConfig.model_validate(job)
    assert cfg.basin.stream_threshold_km2 == 2.0, "the basin's own streams"
    assert "hydrology" not in job or not job["hydrology"].get("basin_json"), "no basin of its own"


def test_align_aligns_terrains_domain_before_the_rough_outline() -> None:
    """W106 gap 4: after Complete upstream the domain is the completed layer, and Align reads it, saying which."""
    from wadi2d_qgis.domain_rows import align_source

    which, words = align_source("Domain completed upstream, 1,399.36 km2", "rough outline")
    assert which == "domain" and "Domain completed upstream" in words
    which, words = align_source(None, "rough outline")
    assert which == "outline" and "rough outline" in words and "no domain yet" in words
    assert align_source(None, None) is None
    assert domain_problems(ALIGN, True, False, True, True) == []  # the domain alone is enough to align
    assert any("Terrain's domain or the rough outline" in p for p in domain_problems(ALIGN, True, False, True, False))


def test_the_streams_leaving_a_new_domain_in_words() -> None:
    """W106 gap 9: after Complete upstream, what leaves by a closed edge, the largest first, and the button's promise."""
    from wadi2d_qgis.domain_rows import leaving_words, outflow_name

    rows = [{"x": 441114.0, "y": 2740396.0, "area_km2": 35.72}, {"x": 452352.0, "y": 2715540.0, "area_km2": 269.87, "no_ground": True}]
    words = leaving_words(rows)
    assert words.index("269.87 km2") < words.index("35.72 km2") and "where the DEM ends" in words
    assert "2 streams leave this domain" in words and "Add outflow lines there" in words
    assert "1 stream leaves" in leaving_words(rows[:1]) and leaving_words([]) == ""
    assert outflow_name(rows[1]) == "Outflow 269.9 km2"
