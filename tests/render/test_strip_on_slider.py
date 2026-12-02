"""The time slider draws a run's aligned cells on the squares they replaced (his complaint of 2026-12-02: the wadis
were blank on the slider), from the placement the run folder keeps."""

from __future__ import annotations

from pathlib import Path

import h5py
import numpy as np

from wadi2d.config.schema import RunConfig
from wadi2d.products.cell_maps import load_strip_lattice, save_strip_lattice
from wadi2d.render.run_source import STRIP_NOTE, RunSource, _place_strip


def _run(tmp_path: Path) -> RunSource:
    mask = np.ones((4, 5), bool)
    mask[1, 1:4] = False  # the squares an aligned strip replaced
    with h5py.File(tmp_path / "results.h5", "w") as f:
        group = f.create_group("maps").create_group("t000000600")
        for name in ("depth", "mean_depth", "speed"):
            group[name] = np.where(mask, 0.2, 0.0).astype(np.float32)
        group["strip_depth"] = np.array([[1.5, 2.5]], np.float32)
        group["strip_mean_depth"] = np.array([[1.0, 2.0]], np.float32)
        group["strip_speed"] = np.array([[3.0, 4.0]], np.float32)
    cfg = RunConfig.model_validate({})
    return RunSource(tmp_path, cfg, 0.0, 100.0, 20.0, mask, "", ["t000000600"], np.array([600.0]))


def test_the_placement_round_trips(tmp_path: Path) -> None:
    where = (np.array([1, 1, 1]), np.array([1, 2, 3]), np.array([0, 0, 1]))
    save_strip_lattice(tmp_path, where)
    back = load_strip_lattice(tmp_path)
    assert all(np.array_equal(a, b) for a, b in zip(where, back, strict=True))
    assert load_strip_lattice(tmp_path / "none") is None


def test_the_aligned_cells_are_drawn_on_their_squares(tmp_path: Path) -> None:
    source = _run(tmp_path)
    save_strip_lattice(tmp_path, (np.array([1, 1, 1]), np.array([1, 2, 3]), np.array([0, 0, 1])))
    _place_strip(source, lambda _text: None)
    assert source.note == STRIP_NOTE and source.mask[1, 1:4].all()
    data = source.window(0, (0, 4), (0, 5))
    assert np.array_equal(data["depth"][1, 1:4], [1.5, 1.5, 2.5])
    assert np.array_equal(data["mean_depth"][1, 1:4], [1.0, 1.0, 2.0])
    assert np.array_equal(data["speed"][1, 1:4], [3.0, 3.0, 4.0])
    assert np.all(data["depth"][0] == np.float32(0.2))  # the squares keep their own


def test_a_run_with_no_placement_and_no_cache_says_so(tmp_path: Path) -> None:
    source = _run(tmp_path)
    _place_strip(source, lambda _text: None)
    assert source.strip is None and "not drawn" in source.note
