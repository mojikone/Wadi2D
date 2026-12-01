# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""W112: the size of the maps of record said before the run, from the pixel the engine will take."""

from __future__ import annotations

import itertools

import pytest
from wadi2d_qgis import map_size
from wadi2d_qgis.job_builder import Feature, snap_dx

from wadi2d.products.ground import auto_stride as engine_auto_stride

BLOCK2_BOX = (407646.5, 2700025.4, 456466.5, 2746825.4)
"""His W106 run's raster box at 0.5 m: 97,640 x 93,600 pixels."""


def block2(**more) -> dict:
    return {"pixel": 0.5, "dx": 20.0, "extent": BLOCK2_BOX, "pixels": True, **more}


@pytest.mark.parametrize(
    "dx, native, least, coarsest, across",
    list(itertools.product((5.0, 10.0, 20.0, 30.0, 40.0, 50.0), (0.5, 1.0, 2.0, 5.0), (1, 2), (1.0, 2.0, 5.0), (4, 8))),
)
def test_the_automatic_pixel_is_the_engines(dx, native, least, coarsest, across) -> None:
    assert map_size.auto_stride(dx, native, least, coarsest, across) == engine_auto_stride(dx, native, least, coarsest, across)


def test_the_pixel_of_each_choice() -> None:
    assert map_size.map_pixel(-1.0, 20.0, 0.5, 2.0, 8) == 2.0
    assert map_size.map_pixel(-1.0, 10.0, 0.5, 2.0, 8) == 1.0, "up to 2 m: 10 m cells take 1 m"
    assert map_size.map_pixel(0.0, 20.0, 0.5, 2.0, 8) == 0.5, "finest: the terrain's own pixel"
    assert map_size.map_pixel(4.0, 20.0, 0.5, 2.0, 8) == 4.0
    assert map_size.snap(20.2, 0.5) == snap_dx(20.2, 0.5)


def test_his_block_2_run_is_very_large_and_the_automatic_pixel_is_not() -> None:
    finest = map_size.size_of(block2(), 0.0)
    assert finest.pixel_m == 0.5 and round(finest.pixels / 1e9, 2) == 9.14
    assert map_size.too_large(finest)
    automatic = map_size.size_of(block2(), -1.0)
    assert automatic.pixel_m == 2.0 and round(automatic.pixels / 1e9, 2) == 0.57
    assert not map_size.too_large(automatic)
    assert map_size.too_large(map_size.size_of(block2(), 1.0)), "1 m on Block 2: 2.3 G pixels"
    words = map_size.warning_words(finest, automatic)
    assert "0.5 m" in words and "9.1 billion" in words and "48.8 x 46.8 km" in words
    assert "The automatic pixel, 2 m, gives about 571 million pixels a raster, about 0.5 GB" in words


def test_the_box_comes_from_the_domain_polygons() -> None:
    ring = [[0.0, 0.0], [100.0, 0.0], [100.0, 50.0], [0.0, 50.0], [0.0, 0.0]]
    other = [[200.0, -10.0, 5.0], [260.0, -10.0, 5.0], [260.0, 20.0, 5.0], [200.0, -10.0, 5.0]]
    values = {"domain": [Feature("Polygon", [ring]), Feature("Polygon", [other])], "extent": (0, 0, 1, 1)}
    assert map_size.box_of(values) == (0.0, -10.0, 260.0, 50.0)
    assert map_size.box_of({"extent": (1, 2, 3, 4)}) == (1.0, 2.0, 3.0, 4.0)
    assert map_size.box_of({}) is None


def test_what_cannot_be_told_is_not_warned_of() -> None:
    assert map_size.size_of(block2(geographic=True), 0.0) is None
    assert map_size.size_of(block2(pixel=0.0), 0.0) is None
    assert not map_size.too_large(None)
