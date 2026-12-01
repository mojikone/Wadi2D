# Wadi2D. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The reduced copies worked out while the windows are drawn (W112): the same copies as W108's remake of the finished
rasters, to the digit, without reading them again; and a stop heard while they are written."""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import pytest
import rasterio

from wadi2d.io.geotiff import BandWriter, float_record, overview_levels, raster_profile
from wadi2d.products import overviews
from wadi2d.products.overviews import RecordCopies, block_mean, block_mode, remake_copies, wet_blocks

NO = -9999.0
WINDOW = 2048
DEPTH, SPEED, LEVEL, HAZARD = "pixel_depth.tif", "pixel_speed.tif", "pixel_level.tif", "pixel_hazard.tif"


class Stopped(RuntimeError):
    pass


def _scene(shape, seed: int = 3) -> dict[str, np.ndarray]:
    """Thin rills, a wadi, scattered wet pixels and a dry band: raw float32 values, not yet through LERC."""
    rng = np.random.default_rng(seed)
    h, w = shape
    depth = np.full(shape, NO, np.float32)
    depth[:, ::37] = rng.uniform(0.01, 0.3, (h, len(range(0, w, 37))))
    depth[h // 3 : h // 3 + 700, :] = rng.gamma(2.0, 0.7, (700, w))
    scatter = rng.random(shape) < 0.05
    depth[scatter] = rng.uniform(0.0, 2.0, int(scatter.sum()))
    depth[:, w // 2 : w // 2 + 300] = NO
    wet = depth != NO
    speed = np.where(wet, rng.uniform(0.0, 4.0, shape), NO).astype(np.float32)
    level = np.where(wet, 250.0 + rng.normal(0.0, 3.0, shape) + depth, NO).astype(np.float32)
    hazard = np.where(wet, rng.integers(1, 7, shape), 0).astype(np.uint8)
    return {DEPTH: depth, SPEED: speed, LEVEL: level, HAZARD: hazard}


def _draw(folder: Path, scene: dict, error: float = 0.001, stopped=lambda: False, skip=()) -> RecordCopies:
    """The rasters written window by window as the maps stage writes them, the copies taken from each window."""
    shape = scene[DEPTH].shape
    profile = raster_profile(shape, 0.5, 400000.0, 2800000.0, "EPSG:32640")
    floats = float_record(profile, error)

    def check() -> None:
        if stopped():
            raise Stopped

    copies = RecordCopies(folder, shape, DEPTH, (SPEED, LEVEL), HAZARD, 0.1, 0.25, WINDOW, floats, check)
    with copies:
        writers = {
            HAZARD: BandWriter(folder / HAZARD, profile, np.uint8, 0, None, copies=copies),
            **{name: BandWriter(folder / name, floats, np.float32, NO, None, copies=copies) for name in (DEPTH, SPEED, LEVEL)},
        }
        try:
            for r0 in range(0, shape[0], WINDOW):
                for c0 in range(0, shape[1], WINDOW):
                    if (r0, c0) in skip:  # a window with nothing in it is never written
                        continue
                    for name, writer in writers.items():
                        tile = scene[name][r0 : r0 + WINDOW, c0 : c0 + WINDOW]
                        writer.write(tile, r0, c0)
                        copies.take(name, r0, c0, tile)
            copies.wait()
            for writer in writers.values():
                writer.seal()
            for writer in writers.values():
                writer.commit()
        finally:
            for writer in writers.values():
                writer.__exit__(None if all(w.committed for w in writers.values()) else RuntimeError, None, None)
    return copies


def _levels(path: Path) -> list[np.ndarray]:
    with rasterio.open(path) as src:
        count = len(src.overviews(1))
    out = []
    for i in range(count):
        with rasterio.open(path, overview_level=i) as level:
            out.append(level.read(1))
    return out


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    """Two windows and a part each way, so edge windows hold blocks cut by the raster's edge; every factor exact."""
    folder = tmp_path_factory.mktemp("drawn")
    scene = _scene((2 * WINDOW + 512, 2 * WINDOW + 1024))
    _draw(folder, scene, skip={(WINDOW, 0)})
    return folder, scene


def test_the_copies_equal_the_remake_of_the_finished_rasters_to_the_digit(drawn, tmp_path) -> None:
    folder = drawn[0]
    for name in (DEPTH, SPEED, LEVEL, HAZARD):
        shutil.copy(folder / name, tmp_path / name)
    with rasterio.open(tmp_path / DEPTH) as src:
        assert src.overviews(1) == overview_levels(src.shape) == [2, 4, 8, 16, 32]
    done = remake_copies(tmp_path, DEPTH, (DEPTH, SPEED, "pixel_dv.tif", LEVEL), HAZARD, 0.1, 0.25)
    assert done == [DEPTH, SPEED, LEVEL, HAZARD]
    for name in done:
        ours, theirs = _levels(folder / name), _levels(tmp_path / name)
        assert len(ours) == len(theirs) == 5
        for i, (a, b) in enumerate(zip(ours, theirs, strict=True)):
            assert a.dtype == b.dtype and a.shape == b.shape
            assert np.array_equal(a, b), f"{name} level {i}: {int((a != b).sum())} pixels differ"
        with rasterio.open(folder / name) as src:
            assert src.tags(ns="rio_overview") == {"resampling": "wet_share"}


def test_the_copies_come_from_what_the_file_holds_not_the_raw_values(drawn) -> None:
    folder, scene = drawn
    with rasterio.open(folder / DEPTH) as src:
        held = src.read(1)
    assert not np.array_equal(held, scene[DEPTH]), "LERC within 1 mm: the file is not the raw values"
    wet = (held != NO) & np.isfinite(held)
    keep, mean = wet_blocks(held, wet, 2, 0.1, 0.25)
    expected = np.where(keep, mean, NO).astype(np.float32)
    expected[WINDOW // 2 : WINDOW, : WINDOW // 2] = NO  # the window never written reads dry
    assert np.array_equal(_levels(folder / DEPTH)[0], expected)
    speed = _levels(folder / SPEED)[0]
    with rasterio.open(folder / SPEED) as src:
        values = src.read(1)
    m, some = block_mean(values, np.isfinite(values) & (values != NO), 2)
    want = np.where(keep & some, m, NO).astype(np.float32)
    want[WINDOW // 2 : WINDOW, : WINDOW // 2] = NO
    assert np.array_equal(speed, want)
    hazard = _levels(folder / HAZARD)[1]
    with rasterio.open(folder / HAZARD) as src:
        classes = src.read(1)
    keep4, _mean = wet_blocks(held, wet, 4, 0.1, 0.25)
    want4 = np.where(keep4, block_mode(classes, 4), 0)
    want4[WINDOW // 4 : WINDOW // 2, : WINDOW // 4] = 0
    assert np.array_equal(hazard, want4)


def test_nothing_is_left_beside_the_rasters(drawn) -> None:
    folder = drawn[0]
    assert sorted(p.name for p in folder.iterdir()) == sorted([DEPTH, SPEED, LEVEL, HAZARD])


def test_the_copies_are_anchored_on_the_raster_where_the_remake_reads_a_factor_short(tmp_path) -> None:
    """A side that is no multiple of the coarsest factor: GDAL rounds its last copy up, rasterio reads the factor
    back one short (511 for 512 on Block 2 at 0.5 m), and the remake cuts that copy's blocks to it. The copies here
    take the factor the slot was made with."""
    shape = (1100, 97640)  # Block 2's width at 0.5 m
    scene = _scene(shape, seed=5)
    _draw(tmp_path, scene)
    with rasterio.open(tmp_path / DEPTH) as src:
        held = src.read(1)
        assert overview_levels(src.shape)[-1] == 512 and src.overviews(1)[-1] == 511
    wet = (held != NO) & np.isfinite(held)
    keep, mean = wet_blocks(held, wet, 512, 0.1, 0.25)
    ours = _levels(tmp_path / DEPTH)[-1]
    assert ours.shape == (3, 191) and np.array_equal(ours, np.where(keep, mean, NO).astype(np.float32))
    other = tmp_path / "remade"
    other.mkdir()
    for name in (DEPTH, SPEED, LEVEL, HAZARD):
        shutil.copy(tmp_path / name, other / name)
    remake_copies(other, DEPTH, (SPEED, LEVEL), HAZARD, 0.1, 0.25)
    for ours_level, theirs_level in zip(_levels(tmp_path / DEPTH)[:-1], _levels(other / DEPTH)[:-1], strict=True):
        assert np.array_equal(ours_level, theirs_level), "every copy but the last is the remake's"
    assert not np.array_equal(ours, _levels(other / DEPTH)[-1]), "the remake's last copy is cut to 511 pixels"


def test_a_stop_while_the_copies_are_written_leaves_no_raster_and_no_scratch(tmp_path) -> None:
    calls = []

    def stopped() -> bool:
        calls.append(1)
        return len(calls) > 3  # past the drawing: the copies' own writes hear it

    scene = _scene((WINDOW + 512, WINDOW + 512))
    with pytest.raises(Stopped):
        _draw(tmp_path, scene, stopped=stopped)
    assert list(tmp_path.iterdir()) == []


def test_a_raster_too_wide_for_its_windows_is_left_to_the_remake() -> None:
    assert RecordCopies.fits((4096, 4096), WINDOW)
    assert not RecordCopies.fits((4096, 600_000), WINDOW)
    assert not RecordCopies.fits((100, 100), WINDOW), "no copies at all on a raster under a block"


def test_the_remake_hears_a_stop_between_strips(tmp_path) -> None:
    scene = _scene((WINDOW + 512, WINDOW + 512))
    _draw(tmp_path, scene)

    def check() -> None:
        raise Stopped

    with pytest.raises(Stopped):
        remake_copies(tmp_path, DEPTH, (SPEED,), HAZARD, 0.1, 0.25, check=check)
    assert overviews.STRIP_ROWS <= 2 * WINDOW
