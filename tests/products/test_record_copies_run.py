# Wadi2D. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The copies built while a real run's maps are drawn (W112): W108's remake of the same rasters gives them to the
digit, the full resolution is what it was, and a stop while they are written leaves nothing behind."""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import pytest
import rasterio

from tests.engine.conftest import X0, Y0, job, write_dem
from tests.products.test_step import wadi
from wadi2d.products import step
from wadi2d.products.overviews import SCRATCH_DIR, remake_copies
from wadi2d.products.step import PIXEL_DIR, ProductsStopped, Watch, make_products
from wadi2d.run import prepare_grid, run_job

WINDOW = 512
"""Windows of the test: a 0.5 m raster of 1,200 x 640 pixels is then six windows, edge ones cut short, and its
copies take all three ways of waiting (whole blocks, strips, memory) as Block 2's do at 2,048."""
RASTERS = (step.DEPTH_FILE, step.SPEED_FILE, step.LEVEL_FILE, step.HAZARD_FILE)


def fine_job(tmp: Path, **pixels):
    dem = write_dem(tmp / "wadi.tif", wadi(1200, 640, 0.5), 0.5)
    return job(
        dem, 30, 16, 20.0,
        terrain={"manning": 0.04},
        storm={"kind": "uniform", "depth_mm": 120.0, "duration_min": 30.0},
        boundaries=[{"kind": "free", "coordinates": [(X0 + 590.0, Y0), (X0 + 590.0, Y0 - 320.0)]}],
        run={"duration_s": 1800.0, "backend": "cpu", "source_every_s": 30.0},
        outputs={"map_every_s": 600.0, "pixels": {"pixel_m": 0.0, **pixels}},
    )  # fmt: skip


def _levels(path: Path) -> list[np.ndarray]:
    with rasterio.open(path) as src:
        count = len(src.overviews(1))
    out = []
    for i in range(count):
        with rasterio.open(path, overview_level=i) as level:
            out.append(level.read(1))
    return out


@pytest.fixture(scope="module")
def ran(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("fine")
    cfg = fine_job(tmp, enabled=False)
    tables, crs = prepare_grid(cfg, tmp / "cache")
    summary = run_job(cfg, tmp / "run", tables=(tables, crs))
    assert summary.exit_code == 0, summary.message
    return tmp, tables, crs


def _products(ran, folder: str, monkeypatch, watch=None, **pixels) -> Path:
    tmp, tables, crs = ran
    monkeypatch.setattr(step, "WINDOW", WINDOW)
    cfg = fine_job(tmp, **pixels)
    run = tmp / folder
    if not run.exists():
        shutil.copytree(tmp / "run", run)
    watch = watch or Watch(lambda *_a, **_k: None, lambda: False, step.STAGES_RECORD)
    make_products(cfg, tables, crs, run, watch, "cpu")
    return run / PIXEL_DIR


def test_the_copies_of_a_run_equal_the_remake_to_the_digit(ran, monkeypatch, tmp_path) -> None:
    folder = _products(ran, "built", monkeypatch)
    with rasterio.open(folder / step.DEPTH_FILE) as src:
        assert src.shape[0] > WINDOW and src.shape[1] > 2 * WINDOW and src.overviews(1) == [2, 4, 8]
        assert src.tags(ns="rio_overview") == {"resampling": "wet_share"}
    assert not (folder / SCRATCH_DIR).exists() and not list(folder.glob("*.tmp.*"))
    for name in RASTERS:
        shutil.copy(folder / name, tmp_path / name)
    rule = fine_job(ran[0]).outputs.pixels  # the run's own depth floor and wet share
    remake_copies(tmp_path, step.DEPTH_FILE, step.MEASURE_FILES, step.HAZARD_FILE, rule.depth_floor, rule.overview_wet_share)
    for name in RASTERS:
        ours, theirs = _levels(folder / name), _levels(tmp_path / name)
        assert any((level != (0 if name == step.HAZARD_FILE else step.NO_DEPTH)).any() for level in ours)
        for i, (a, b) in enumerate(zip(ours, theirs, strict=True)):
            assert np.array_equal(a, b), f"{name} level {i}: {int((a != b).sum())} pixels differ"


def test_the_full_resolution_is_the_one_written_without_copies(ran, monkeypatch) -> None:
    built = _products(ran, "with_copies", monkeypatch)
    plain = _products(ran, "without_copies", monkeypatch, overviews=False)
    for name in RASTERS:
        with rasterio.open(built / name) as a, rasterio.open(plain / name) as b:
            assert np.array_equal(a.read(1), b.read(1))
            assert b.overviews(1) == []


def test_a_stop_while_the_copies_are_written_leaves_no_raster(ran, monkeypatch) -> None:
    seen = {"drawn": False}

    def emit(_kind, **event) -> None:  # the drawing's last word: from here on the copies are being written
        if event.get("stage") == "maps" and event.get("done") == event.get("of"):
            seen["drawn"] = True

    watch = Watch(emit, lambda: seen["drawn"], step.STAGES_RECORD)
    tmp = ran[0]
    shutil.copytree(tmp / "run", tmp / "stopped")
    with pytest.raises(ProductsStopped):
        _products(ran, "stopped", monkeypatch, watch)
    folder = tmp / "stopped" / PIXEL_DIR
    assert seen["drawn"]
    assert not any((folder / name).exists() for name in RASTERS)
    assert not list(folder.glob("*.tmp.*")) and not (folder / SCRATCH_DIR).exists()
