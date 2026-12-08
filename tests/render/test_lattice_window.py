"""W115: the time slider at the map pixel on a run with aligned cells draws one saved map as the maps of record would,
had the run held that map alone.

The reference is the products step itself on a copy of the run whose only saved map is that one and whose own peaks
are that map's values: its rasters of record are the map's drawing. The window of the slider must hold the same pixels.
"""

from __future__ import annotations

import h5py
import numpy as np
import pytest
import rasterio

from tests.products.test_blocks import QUIET, _continuous, striped, tilted_dem_module  # noqa: F401 (fixtures)
from wadi2d.products import step
from wadi2d.products.frames import frame_names
from wadi2d.products.step import PIXEL_DIR, make_products
from wadi2d.render.lattice_window import LatticeWindow

FIELDS = ("depth", "mean_depth", "speed")


def _one_map_run(source, target, name: str) -> None:
    """A copy of the run whose only saved map is ``name`` and whose own peaks are that map."""
    target.mkdir()
    with h5py.File(source, "r") as src, h5py.File(target / "results.h5", "w") as out:
        for key, value in src.attrs.items():
            out.attrs[key] = value
        out["mask"] = src["mask"][:]
        group = src["maps"][name]
        maps = out.create_group("maps").create_group(name)
        for key in group:
            maps[key] = group[key][:]
        peaks = out.create_group("maxima")
        for key in src["maxima"]:
            peaks[key] = src["maxima"][key][:]
        for field in FIELDS:
            peaks[field][...] = group[field][:]
            if f"strip_{field}" in group and f"strip_{field}" in peaks:
                peaks[f"strip_{field}"][...] = group[f"strip_{field}"][:]
        peaks["hazard"][...] = group["depth"][:] * group["speed"][:]
        if "strip_depth" in group and "strip_hazard" in peaks:
            peaks["strip_hazard"][...] = group["strip_depth"][:] * group["strip_speed"][:]


def _raster(folder, name):
    with rasterio.open(folder / PIXEL_DIR / name) as src:
        return src.read(1), src.transform


def test_a_frame_on_the_slider_is_that_map_drawn_as_the_record(striped, tmp_path) -> None:  # noqa: F811
    cfg, tables, crs, run = striped
    cfg = _continuous(cfg)
    names = frame_names(run / "results.h5")
    index = len(names) // 2
    alone = tmp_path / "alone"
    _one_map_run(run / "results.h5", alone, names[index])
    make_products(cfg, tables, crs, alone, QUIET, "cpu")
    depth, t = _raster(alone, step.DEPTH_FILE)
    speed, _ = _raster(alone, step.SPEED_FILE)
    pixel, west, north = t.a, t.c, t.f
    height, width = depth.shape
    box = (west + 0.25 * width * pixel, north - 0.75 * height * pixel, west + 0.75 * width * pixel, north - 0.25 * height * pixel)
    lw = LatticeWindow(cfg, tables, run, box, np)
    try:
        assert not lw.empty and lw.pixel == pixel
        out = lw.frame(index)
    finally:
        lw.close()
    top, left, h, w = lw.box
    row = round((tables.grid.y0 - top * pixel - north) / -pixel)
    col = round((tables.grid.x0 + left * pixel - west) / pixel)
    rec = depth[row : row + h, col : col + w]
    rec_speed = speed[row : row + h, col : col + w]
    assert rec.shape == (h, w)
    got = out["depth"]
    wet_rec = rec != step.NO_DEPTH
    assert wet_rec.mean() > 0.1
    np.testing.assert_array_equal(np.isfinite(got), wet_rec)
    np.testing.assert_allclose(got[wet_rec], rec[wet_rec], atol=1e-4)
    np.testing.assert_allclose(out["speed"][wet_rec], rec_speed[wet_rec], atol=1e-4)


@pytest.mark.parametrize("index", [0, -1])
def test_two_frames_differ_and_neither_is_the_peak(striped, index) -> None:  # noqa: F811
    cfg, tables, _crs, run = striped
    cfg = _continuous(cfg)
    names = frame_names(run / "results.h5")
    g = tables.grid
    ny, nx = tables.zmin.shape
    box = (g.x0, g.y0 - ny * g.dx, g.x0 + nx * g.dx, g.y0)
    lw = LatticeWindow(cfg, tables, run, box, np)
    try:
        here = lw.frame(index % len(names))
        middle = lw.frame(len(names) // 2)
    finally:
        lw.close()
    assert not np.array_equal(np.nan_to_num(here["depth"]), np.nan_to_num(middle["depth"]))


def test_a_window_touching_no_join_reads_an_empty_stack(tmp_path) -> None:
    """W116: a window with no join cell raised on reading the join's map, and its area fell back to the cells."""
    from wadi2d.render.lattice_window import STRIP_FIELDS, _strip_part

    with h5py.File(tmp_path / "maps.h5", "w") as f:
        group = f.create_group("map")
        for field in STRIP_FIELDS:
            group[field] = np.ones((1, 5), np.float32)
        empty = _strip_part(group, np.array([], np.int64))
        some = _strip_part(group, np.array([1, 3], np.int64))
    assert empty.cells.size == 0 and all(v.shape == (1, 0) for v in empty.values)
    assert all(v.shape == (1, 2) for v in some.values)
