"""W115: the time slider's pack: what its drawing needs of a run's tables, kept in the run folder as plain arrays."""

from __future__ import annotations

import h5py
import numpy as np
import pytest

from tests.products.test_blocks import _continuous, striped, tilted_dem_module  # noqa: F401 (fixtures)
from wadi2d.products.frames import frame_names
from wadi2d.render.lattice_window import LatticeWindow
from wadi2d.render.pack import PACK, read_pack, slider_tables, write_pack


def _grid_of(tables):
    g = tables.grid
    return g.mask.shape, g.x0, g.y0, g.dx


def test_a_frame_drawn_from_the_pack_is_the_frame_drawn_from_the_tables(striped, tmp_path) -> None:  # noqa: F811
    cfg, tables, _crs, run = striped
    cfg = _continuous(cfg)
    write_pack(tmp_path, tables)
    lean = read_pack(tmp_path, *_grid_of(tables))
    assert lean is not None and lean.strip is not None
    with pytest.raises(AttributeError):
        _ = lean.ftabx  # the flow tables are left out: a drawing reaching for them fails loudly
    g = tables.grid
    ny, nx = g.mask.shape
    box = (g.x0, g.y0 - ny * g.dx, g.x0 + nx * g.dx, g.y0)
    names = frame_names(run / "results.h5")
    for frame in (len(names) // 2, len(names) - 1):
        a = LatticeWindow(cfg, tables, run, box, np).frame(frame)
        b = LatticeWindow(cfg, lean, run, box, np).frame(frame)
        for field in a:
            np.testing.assert_array_equal(np.nan_to_num(a[field]), np.nan_to_num(b[field]), err_msg=field)


def test_a_pack_of_another_grid_or_format_is_not_used(striped, tmp_path) -> None:  # noqa: F811
    _cfg, tables, _crs, _run = striped
    write_pack(tmp_path, tables)
    shape, x0, y0, dx = _grid_of(tables)
    assert read_pack(tmp_path, (shape[0] + 1, shape[1]), x0, y0, dx) is None
    assert read_pack(tmp_path, shape, x0 + 1.0, y0, dx) is None
    with h5py.File(tmp_path / PACK, "a") as f:
        f.attrs["format"] = "0"
    assert read_pack(tmp_path, shape, x0, y0, dx) is None
    assert read_pack(tmp_path / "none", shape, x0, y0, dx) is None


def test_a_run_without_a_pack_gets_one_from_its_tables(striped, tmp_path) -> None:  # noqa: F811
    cfg, tables, _crs, run = striped
    folder = tmp_path / "run"
    folder.mkdir()
    said = []
    found = slider_tables(cfg, folder, *_grid_of(tables), said.append)
    assert said and (folder / PACK).is_file() and found.strip is not None
    again = []
    slider_tables(cfg, folder, *_grid_of(tables), again.append)
    assert not again  # read from the pack, nothing built


def test_a_finished_run_writes_its_pack(striped) -> None:  # noqa: F811
    _cfg, tables, _crs, run = striped
    assert read_pack(run, *_grid_of(tables)) is not None
