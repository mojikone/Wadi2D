# Wadi2D. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The reduced copies by the wet-share rule (W108): a map seen far out shows the wadi, not every rill."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio

from wadi2d.io.geotiff import float_record, raster_profile, write_band
from wadi2d.products.overviews import block_mode, remake_copies, wet_blocks

NO = -9999.0


def _scene(n: int = 4096) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """A wadi 256 pixels wide 1.5 m deep, one-pixel rills every 16 pixels 0.2 m deep, the rest dry."""
    depth = np.full((n, n), NO, np.float32)
    depth[:, ::16] = 0.2
    depth[1920:2176, :] = 1.5
    speed = np.where(depth != NO, 2.0, NO).astype(np.float32)
    classes = np.where(depth == NO, 0, np.where(depth > 1.0, 4, 1)).astype(np.uint8)
    return depth, speed, classes


def _write(folder: Path, resample: str) -> None:
    depth, speed, classes = _scene()
    profile = raster_profile(depth.shape, 2.0, 400000.0, 2700000.0, "EPSG:32640")
    floats = float_record(profile, 0.001)  # LERC, as the rasters of record: the case two write handles corrupted
    write_band(folder / "pixel_depth.tif", depth, floats, NO, None, resample)
    write_band(folder / "pixel_speed.tif", speed, floats, NO, None, resample)
    write_band(folder / "pixel_hazard.tif", classes, profile, 0, None, "nearest")


def _copy(path: Path, level: int) -> np.ndarray:
    with rasterio.open(path, overview_level=level) as src:
        return src.read(1)


def test_average_made_every_block_wet_and_the_wet_share_keeps_the_wadi(tmp_path: Path) -> None:
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir(), new.mkdir()
    _write(old, "average")
    _write(new, "nearest")
    done = remake_copies(new, "pixel_depth.tif", ("pixel_speed.tif",), "pixel_hazard.tif", 0.1, 0.25)
    assert done == ["pixel_depth.tif", "pixel_speed.tif", "pixel_hazard.tif"]
    with rasterio.open(new / "pixel_depth.tif") as src:
        factors = src.overviews(1)
        full = src.read(1)
    assert np.array_equal(full, _scene()[0]), "the full resolution is the record and stays as written"
    level = factors.index(16)
    before, after = _copy(old / "pixel_depth.tif", level), _copy(new / "pixel_depth.tif", level)
    assert (before != NO).all(), "GDAL's average: one wet rill pixel made every 32 m block wet"
    wet_rows = np.flatnonzero((after != NO).any(axis=1))
    assert wet_rows.min() == 1920 // 16 and wet_rows.max() == 2176 // 16 - 1, "only the wadi's blocks stay wet"
    assert np.allclose(after[128, :], 1.5), "a wadi block holds its wet pixels' mean depth"
    speed = _copy(new / "pixel_speed.tif", level)
    assert np.array_equal(speed != NO, after != NO) and np.allclose(speed[speed != NO], 2.0)
    hazard = _copy(new / "pixel_hazard.tif", level)
    assert set(np.unique(hazard[after != NO])) == {4} and (hazard[after == NO] == 0).all()
    fine = _copy(new / "pixel_depth.tif", factors.index(2))
    assert (fine[:, 0] != NO).sum() > 0, "near in, at 4 m, a rill one pixel wide still shows (half its block wet)"


def test_a_block_counts_only_its_pixels_inside_the_raster() -> None:
    depth = np.full((3, 3), 0.5, np.float32)
    keep, mean = wet_blocks(depth, np.ones((3, 3), bool), 4, 0.1, 0.9)
    assert keep.shape == (1, 1) and bool(keep[0, 0]) and mean[0, 0] == 0.5


def test_the_commonest_wet_class_wins_and_ties_go_to_the_higher() -> None:
    classes = np.array([[1, 1, 3, 3], [0, 0, 0, 2]], np.uint8)
    assert block_mode(classes, 2).tolist() == [[1, 3]]
    assert block_mode(np.array([[1, 2], [0, 0]], np.uint8), 2).tolist() == [[2]]


def test_a_finished_run_gets_new_copies_through_the_command(tmp_path: Path) -> None:
    from wadi2d.engine.cli import main

    run = tmp_path / "run"
    (run / "pixels").mkdir(parents=True)
    _write(run / "pixels", "average")
    (run / "config.resolved.json").write_text('{"outputs": {"pixels": {"depth_floor": 0.1}}}', encoding="utf-8")
    assert main(["copies", str(run)]) == 0
    with rasterio.open(run / "pixels" / "pixel_depth.tif") as src:
        level = src.overviews(1).index(16)
    after = _copy(run / "pixels" / "pixel_depth.tif", level)
    assert (after != NO).sum() == after.shape[1] * (2176 - 1920) // 16


def test_every_level_of_every_raster_reads_back_after_a_remake(tmp_path: Path) -> None:
    """W108's first try opened a write handle per level at once and left levels that no longer decoded."""
    _write(tmp_path, "average")
    remake_copies(tmp_path, "pixel_depth.tif", ("pixel_speed.tif",), "pixel_hazard.tif", 0.1, 0.25)
    remake_copies(tmp_path, "pixel_depth.tif", ("pixel_speed.tif",), "pixel_hazard.tif", 0.1, 0.25)  # twice, as a repair
    for name in ("pixel_depth.tif", "pixel_speed.tif", "pixel_hazard.tif"):
        with rasterio.open(tmp_path / name) as src:
            src.read(1)
            count = len(src.overviews(1))
        for level in range(count):
            _copy(tmp_path / name, level)
