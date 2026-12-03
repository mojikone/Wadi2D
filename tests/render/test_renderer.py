"""A frame drawn on demand against the product step: the same rule, the same numbers, on a real run."""

from __future__ import annotations

import time

import h5py
import numpy as np
import pytest

from tests.render.conftest import CELL, PIXEL, Finished, read_record, whole_domain
from wadi2d.products import step
from wadi2d.products.pixels import array_module, halo, to_host
from wadi2d.products.time_slider import cell_frame, run_mesh
from wadi2d.render.renderer import FrameRenderer
from wadi2d.render.run_source import CELLS, open_run
from wadi2d.render.run_source import PIXEL as AT_PIXEL
from wadi2d.render.view import View

RULE_TOLERANCE = 2e-4
"""Metres. The fill stops within 1e-4 m, and a window and the whole domain reach that from a few float32 bits apart."""
PEAK_FRAME = 5


@pytest.fixture(scope="module")
def renderer(finished: Finished):
    made = drawing_alone(FrameRenderer(open_run(finished.run), "cpu"))
    yield made
    made.close()


def drawing_alone(made: FrameRenderer) -> FrameRenderer:
    """The drawing itself, not through the view's buffer (W115), which holds frames at half precision: these tests
    hold the rule to its digits; the buffer has its own."""
    made.slider = made.slider.model_copy(update={"buffer": False})
    return made


def native(extent, pixel: float = PIXEL) -> View:
    return View.of(extent, round((extent[2] - extent[0]) / pixel), round((extent[3] - extent[1]) / pixel))


def same(drawn: np.ndarray, record: np.ndarray, tolerance: float) -> float:
    """The largest difference; dry must be dry in both."""
    assert drawn.shape == record.shape
    assert np.array_equal(np.isnan(drawn), np.isnan(record))
    wet = ~np.isnan(record)
    assert wet.any()
    worst = float(np.abs(drawn[wet] - record[wet]).max())
    assert worst <= tolerance, worst
    return worst


def test_the_run_opens_at_the_pixel(renderer) -> None:
    source = renderer.source
    assert source.detail == AT_PIXEL and source.note == ""
    assert len(source.names) == 8
    assert renderer.store.pixel == PIXEL and renderer.store.steps == [1, 2, 4, 8]


@pytest.mark.parametrize("frame", [2, PEAK_FRAME, 7])
def test_a_frame_at_the_native_pixel_is_what_the_product_step_computes(finished, renderer, frame) -> None:
    yardstick = whole_domain(finished, frame)
    t = float(renderer.source.times[frame])
    drawn = {field: renderer.draw(t, native(yardstick.extent), field) for field in ("depth", "speed", "hazard")}
    assert all(d.frame == frame and d.detail == AT_PIXEL and d.pixel_m == PIXEL for d in drawn.values())
    same(to_host(drawn["depth"].values), yardstick.depth, RULE_TOLERANCE)
    same(to_host(drawn["speed"].values), yardstick.speed, RULE_TOLERANCE)
    classes = np.nan_to_num(to_host(drawn["hazard"].values), nan=0.0).astype(np.uint8)
    assert (classes != yardstick.hazard).mean() < 1e-4  # a pixel on a class limit may fall either side of it


def test_a_window_inside_the_domain_equals_the_whole_domain_answer(finished, renderer) -> None:
    """The view's cells are cut out with a margin; inside it nothing may show that the window has an edge."""
    yardstick = whole_domain(finished, PEAK_FRAME)
    west, south, east, north = yardstick.extent
    reach = halo(finished.cfg.outputs.pixels) * CELL
    assert east - west > 2 * reach + 6 * CELL, "the domain must be wider than the window, or this proves nothing"
    middle = round((west + east) / 2.0 / CELL) * CELL
    extent = (middle - 2 * CELL, south, middle + 4 * CELL, north)
    window = yardstick.window(extent)
    drawn = renderer.draw(float(renderer.source.times[PEAK_FRAME]), native(extent), "depth")
    same(to_host(drawn.values), yardstick.depth[window], RULE_TOLERANCE)


def test_the_highest_of_the_frames_is_the_record_where_its_peak_is_a_saved_frame(peak_from_a_frame) -> None:
    folder, _peak = peak_from_a_frame
    record_depth, extent = read_record(folder, step.DEPTH_FILE)
    record_speed, _ = read_record(folder, step.SPEED_FILE)
    made = drawing_alone(FrameRenderer(open_run(folder), "cpu"))
    try:
        highest = {"depth": np.full(record_depth.shape, np.nan, np.float32), "speed": np.full(record_depth.shape, np.nan, np.float32)}
        for t in made.source.times:
            for field, held in highest.items():
                highest[field] = np.fmax(held, to_host(made.draw(float(t), native(extent), field).values))
    finally:
        made.close()
    wet = ~np.isnan(record_depth)
    assert wet.sum() > 1000
    # the record's depth is the highest depth; a pixel is on it when its highest depth passes the floor
    assert np.array_equal(np.isnan(highest["depth"]), ~wet)
    assert float(np.abs(highest["depth"][wet] - record_depth[wet]).max()) <= RULE_TOLERANCE
    assert float(np.abs(np.nan_to_num(highest["speed"][wet]) - record_speed[wet]).max()) <= RULE_TOLERANCE


def test_no_frame_stands_above_the_record_of_the_real_run(finished, renderer) -> None:
    record, extent = read_record(finished.run, step.DEPTH_FILE)
    for t in renderer.source.times:
        drawn = to_host(renderer.draw(float(t), native(extent), "depth").values)
        over = np.nan_to_num(drawn) - np.nan_to_num(record)
        assert float(over.max()) <= RULE_TOLERANCE


COARSE_SHARE = 0.1
"""On the continuous surface (W100) a coarser drawing reads the same surface over ground read one pixel in two, and
a cell's move to hold its water is found over those pixels: the water drawn changes by a little."""


def test_a_coarser_pixel_draws_about_the_same_water(finished, renderer) -> None:
    """One pixel in every two: the water drawn (depth times pixel area) is the native drawing's within a tenth. Under
    W9's rule this test held each cell's mean depth to 2e-4 m: that rule refilled every cell, this one does not."""
    source = renderer.source
    extent = source.extent()
    t = float(source.times[PEAK_FRAME])
    coarse = renderer.draw(t, native(extent, 2 * PIXEL), "depth")
    assert coarse.detail == AT_PIXEL and coarse.pixel_m == 2 * PIXEL
    fine = to_host(renderer.draw(t, native(extent, PIXEL), "depth").values)
    water_fine = float(np.nansum(fine)) * PIXEL**2
    water_coarse = float(np.nansum(to_host(coarse.values))) * (2 * PIXEL) ** 2
    assert water_fine > 0.0
    assert water_coarse == pytest.approx(water_fine, rel=COARSE_SHARE)


def test_far_out_a_cell_draws_the_cell_slider_s_numbers_where_its_mean_is_wet(finished, renderer) -> None:
    source = renderer.source
    west, south, east, north = source.extent()
    view = View.of((west, south, east, north), round((east - west) / CELL), round((north - south) / CELL))
    with h5py.File(source.results, "r") as f:
        group = f["maps"][source.names[PEAK_FRAME]]
        depth, speed, mean_depth = group["depth"][:], group["speed"][:], group["mean_depth"][:]
    mesh = run_mesh(finished.run, finished.cfg)
    cells = cell_frame(depth, speed, mesh, finished.cfg.outputs.pixels)
    thin = mean_depth[mesh.rows, mesh.columns] < finished.cfg.outputs.pixels.depth_floor  # wet by its mean (2026-12-02)
    rows, cols = view.samples(source.x0, source.y0, CELL)
    for field in ("depth", "speed", "hazard"):
        drawn = renderer.draw(float(source.times[PEAK_FRAME]), view, field)
        assert drawn.detail == CELLS and drawn.pixel_m == CELL
        got = to_host(drawn.values)[np.searchsorted(rows, mesh.rows), np.searchsorted(cols, mesh.columns)]
        expected = np.where((cells[field] < 0.0) | thin, np.nan, cells[field])  # the file's fill value is a dry cell
        assert np.array_equal(np.isnan(got), np.isnan(expected))
        assert np.nanmax(np.abs(got - expected)) < 1e-6


def test_further_out_a_block_is_wet_by_the_share_of_its_wet_cells(renderer) -> None:
    """His zoom-out complaint of 2026-12-02: a block is wet only where at least ``outputs.slider.wet_share`` of its
    domain cells are wet (by their mean depth) and that mean reaches the floor; it then holds their mean. The highest cell, before,
    drew a block wet from one wet cell."""
    source = renderer.source
    rule, share = renderer.rule, renderer.slider.wet_share
    west, north = source.x0, source.y0
    ny, nx = source.shape
    whole = (west, north - ny * CELL, west + nx * CELL, north)
    one = to_host(renderer.draw(float(source.times[PEAK_FRAME]), View.of(whole, nx, ny), "depth").values)
    mean_depth = source.window(source.frame_at(float(source.times[PEAK_FRAME])), (0, ny), (0, nx))["mean_depth"]
    view = View.of(whole, nx // 3 + 1, ny // 3 + 1)
    three = renderer.draw(float(source.times[PEAK_FRAME]), view, "depth")
    assert three.detail == CELLS and three.pixel_m == 3 * CELL
    by, bx = -(-ny // 3), -(-nx // 3)
    wet = np.zeros((by * 3, bx * 3), bool)
    wet[:ny, :nx] = np.isfinite(one)
    room = np.zeros((by * 3, bx * 3), bool)
    room[:ny, :nx] = source.mask
    depth = np.zeros((by * 3, bx * 3))
    depth[:ny, :nx] = np.nan_to_num(one)
    spread = np.zeros((by * 3, bx * 3))
    spread[:ny, :nx] = np.where(np.isfinite(one), mean_depth, 0.0)
    count = wet.reshape(by, 3, bx, 3).sum(axis=(1, 3))
    cells = room.reshape(by, 3, bx, 3).sum(axis=(1, 3))
    mean = depth.reshape(by, 3, bx, 3).sum(axis=(1, 3)) / np.maximum(count, 1)
    spread_mean = spread.reshape(by, 3, bx, 3).sum(axis=(1, 3)) / np.maximum(count, 1)
    keep = (count > 0) & (count >= share * cells) & (spread_mean >= rule.depth_floor)
    blocks = np.where(keep, mean, np.nan)
    rows, cols = view.samples(west, north, 3 * CELL)
    inside = (rows[:, None] < by) & (cols[None, :] < bx)
    expected = np.where(inside, blocks[np.minimum(rows, by - 1)[:, None], np.minimum(cols, bx - 1)[None, :]], np.nan)
    got = to_host(three.values)
    assert np.array_equal(np.isnan(got), np.isnan(expected))
    assert np.allclose(got[~np.isnan(got)], expected[~np.isnan(expected)], rtol=1e-5)
    assert np.isfinite(got).sum() > 20
    lone = (count == 1) & (cells >= 2)  # a block with one wet cell among several is dry now
    assert np.isnan(blocks[lone]).all()


def test_time_shows_the_last_frame_at_or_before_it(renderer) -> None:
    source = renderer.source
    times = source.times
    assert source.frame_at(times[0] - 100.0) == 0
    assert source.frame_at(times[3]) == 3
    assert source.frame_at(times[3] + 0.4 * (times[4] - times[3])) == 3
    assert source.frame_at(times[4] - 0.3) == 4  # within half a second of a frame is that frame
    assert source.frame_at(times[-1] + 9e9) == len(times) - 1
    assert source.frame_at(None) == len(times) - 1


def test_a_point_reads_the_native_pixel(finished, renderer) -> None:
    yardstick = whole_domain(finished, PEAK_FRAME)
    wet = np.argwhere(~np.isnan(yardstick.depth))
    row, col = wet[len(wet) // 2]
    x = yardstick.extent[0] + (col + 0.3) * PIXEL
    y = yardstick.extent[3] - (row + 0.6) * PIXEL
    found = renderer.point(float(renderer.source.times[PEAK_FRAME]), x, y)
    assert found["frame"] == PEAK_FRAME and found["detail"] == AT_PIXEL and found["pixel_m"] == PIXEL
    assert found["depth"] == pytest.approx(float(yardstick.depth[row, col]), abs=RULE_TOLERANCE)
    assert found["speed"] == pytest.approx(float(yardstick.speed[row, col]), abs=RULE_TOLERANCE)
    assert found["hazard"] == float(yardstick.hazard[row, col])
    dry = renderer.point(float(renderer.source.times[PEAK_FRAME]), yardstick.extent[0] - 500.0, y)
    assert dry["depth"] is None and dry["hazard"] is None


def test_ground_not_read_yet_draws_cells_first_and_the_pixels_when_it_is_here(finished) -> None:
    made = drawing_alone(FrameRenderer(open_run(finished.run), "cpu"))
    try:
        store = made.store
        read = store._read

        def slow(key):
            time.sleep(0.4)
            return read(key)

        store._read = slow
        source = made.source
        view = native(source.extent())
        t = float(source.times[PEAK_FRAME])
        first = made.draw(t, view, "depth", 0.0)
        assert first.detail == CELLS and first.pending > 0
        second = made.draw(t, view, "depth", None)
        assert second.detail == AT_PIXEL and second.pending == 0 and second.pixel_m == PIXEL
        coarse_view = native(source.extent(), 2 * PIXEL)
        assert made.draw(t, coarse_view, "depth", None).pixel_m == 2 * PIXEL
        store.tiles = type(store.tiles)((key, tile) for key, tile in store.tiles.items() if key[0] == 2)
        fallback = made.draw(t, view, "depth", 0.0)  # the finer ground is gone again: the coarser one stands in
        assert fallback.detail == AT_PIXEL and fallback.pixel_m == 2 * PIXEL and fallback.pending > 0
    finally:
        made.close()


def test_a_drawing_too_large_is_refused(renderer) -> None:
    with pytest.raises(ValueError, match="max_pixels"):
        renderer.draw(None, View.of(renderer.source.extent(), 8000, 8000), "depth")
    with pytest.raises(ValueError, match="no field"):
        renderer.draw(None, View.of(renderer.source.extent(), 8, 8), "level")


@pytest.mark.gpu
def test_gpu_and_cpu_draw_the_same(finished, renderer) -> None:
    pytest.importorskip("cupy")
    if array_module("auto") is np:
        pytest.skip("no GPU")
    on_gpu = drawing_alone(FrameRenderer(open_run(finished.run), "gpu"))
    try:
        assert on_gpu.backend == "gpu"
        t = float(renderer.source.times[PEAK_FRAME])
        west, south, east, north = renderer.source.extent()
        for pixel in (PIXEL, 2 * PIXEL, CELL, 3 * CELL):
            view = native((west, south, east, north), pixel)
            for field, tolerance in (("depth", 1e-3), ("speed", 1e-3)):
                a = to_host(on_gpu.draw(t, view, field).values)
                b = to_host(renderer.draw(t, view, field).values)
                assert (np.isnan(a) != np.isnan(b)).mean() < 1e-4
                both = ~np.isnan(a) & ~np.isnan(b)
                assert float(np.abs(a[both] - b[both]).max()) <= tolerance
            a = np.nan_to_num(to_host(on_gpu.draw(t, view, "hazard").values))
            b = np.nan_to_num(to_host(renderer.draw(t, view, "hazard").values))
            assert (a != b).mean() < 1e-4
    finally:
        on_gpu.close()


@pytest.mark.parametrize("part", ["mesh", "strips"])
def test_a_mesh_or_aligned_cells_draw_cell_values_and_say_so(finished, tmp_path, part) -> None:
    """Pixels on a quadtree or beside aligned cells are not drawn on demand yet: such a run falls back to its cells."""
    import json
    import shutil

    shutil.copy(finished.run / "results.h5", tmp_path / "results.h5")
    config = json.loads((finished.run / "config.resolved.json").read_text(encoding="utf-8"))
    config[part]["enabled"] = True
    (tmp_path / "config.resolved.json").write_text(json.dumps(config), encoding="utf-8")
    made = drawing_alone(FrameRenderer(open_run(tmp_path), "cpu"))
    try:
        assert made.source.detail == CELLS and made.store is None
        assert ("mesh" if part == "mesh" else "aligned") in made.source.note
        west, south, east, north = made.source.extent()
        drawn = made.draw(None, native((west, south, east, north), PIXEL), "depth")
        assert drawn.detail == CELLS and drawn.pixel_m == CELL and (np.nan_to_num(to_host(drawn.values)) > 0).any()
    finally:
        made.close()


def test_a_drag_is_answered_from_the_view_s_buffer_and_never_blank(finished) -> None:
    """W115: every frame of the view is drawn in the background, nearest the slider first; a frame asked for before it
    is drawn is answered at once by the nearest drawn one, told pending, then by its own; once the view is buffered a
    drag anywhere is answered from memory with the frame's own numbers, held at half precision."""
    made = FrameRenderer(open_run(finished.run), "cpu")
    try:
        source = made.source
        view = native(source.extent())
        frames = len(source.names)
        alone = drawing_alone(FrameRenderer(open_run(finished.run), "cpu"))
        try:
            exact = {n: to_host(alone.draw(float(source.times[n]), view, "depth", None).values) for n in range(frames)}
        finally:
            alone.close()
        first = made.draw(float(source.times[0]), view, "depth", None)
        assert first.frame == 0 and first.pending == 0
        buffer = made.buffer
        deadline = time.perf_counter() + 120.0
        while len(buffer.final) < frames and time.perf_counter() < deadline:
            time.sleep(0.05)
        assert len(buffer.final) == frames
        for n in (frames - 1, 2, frames // 2, 0, frames - 3):  # a drag back and forth
            start = time.perf_counter()
            got = made.draw(float(source.times[n]), view, "depth", 0.4)
            assert time.perf_counter() - start < 0.05
            assert got.frame == n and got.pending == 0
            held, own = to_host(got.values), exact[n]  # held at half precision: within its rounding
            np.testing.assert_array_equal(np.isnan(held), np.isnan(own))
            np.testing.assert_allclose(held[~np.isnan(held)], own[~np.isnan(own)], rtol=1e-3, atol=1e-4)
        other = View.of(view_extent := source.extent(), view.width // 2, view.height // 2)
        assert other.width < view.width and view_extent
        made.buffer.cancel()
        fresh = made.draw(float(source.times[frames - 1]), other, "depth", 0.4)  # a new view: its first frame
        assert fresh.frame == frames - 1
        jump = made.draw(float(source.times[0]), other, "depth", 0.4)  # far from anything drawn yet
        assert not np.all(np.isnan(to_host(jump.values))) or jump.frame == 0
        assert jump.frame == 0 or jump.pending > 0
    finally:
        made.close()
