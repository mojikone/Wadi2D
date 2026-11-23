# Wadi2D. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The reduced copies of the rasters of record, the ones QGIS reads when a map is seen from far out (W108).

GDAL's ``average`` and ``mode`` skip nodata, so one wet pixel made its whole block wet: a map of Block 2 seen whole was
pale blue from edge to edge, every hill rill drawn as wide as a block, and the blocks of thin hill water read as light
squares at middle zoom. Here a block of a reduced copy is wet only where at least ``overview_wet_share`` of its pixels
are wet and the mean depth of those wet pixels reaches the depth threshold; it then holds that mean (depth, speed, level,
depth x speed: the mean of their own values over the block's pixels) or the commonest wet class (hazard). The full
resolution is never touched: these are what QGIS draws when zoomed out, not numbers of record.

The copies are computed from the full-resolution band a strip of rows at a time and written into the slots
:func:`wadi2d.io.geotiff.write_band` and ``BandWriter`` made, so a finished run gets new copies without a rerun.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import Window

STRIP_ROWS = 1024
"""Full-resolution rows read at a time; a multiple of every factor up to 1024."""
CLASSES = 6
"""Hazard classes H1 to H6; 0 is dry."""


def _blocks(a: np.ndarray, f: int, fill) -> np.ndarray:
    """``a`` padded to whole blocks of ``f`` with ``fill`` and viewed as (rows, f, cols, f)."""
    h, w = -(-a.shape[0] // f) * f, -(-a.shape[1] // f) * f
    if (h, w) != a.shape:
        p = np.full((h, w), fill, a.dtype)
        p[: a.shape[0], : a.shape[1]] = a
        a = p
    return a.reshape(h // f, f, w // f, f)


def wet_blocks(depth: np.ndarray, wet: np.ndarray, f: int, threshold: float, share: float) -> tuple[np.ndarray, np.ndarray]:
    """For blocks of ``f`` x ``f`` pixels: whether each is wet on the reduced copy, and the mean depth of its wet
    pixels. A pixel outside the raster counts as neither wet nor dry."""
    inside = _blocks(np.ones(depth.shape, bool), f, False).sum(axis=(1, 3))
    count = _blocks(wet, f, False).sum(axis=(1, 3))
    total = _blocks(np.where(wet, depth, 0.0).astype(np.float64), f, 0.0).sum(axis=(1, 3))
    mean = np.where(count > 0, total / np.maximum(count, 1), 0.0)
    keep = (count > 0) & (count >= share * inside) & (mean >= threshold)
    return keep, mean


def block_mean(values: np.ndarray, valid: np.ndarray, f: int) -> tuple[np.ndarray, np.ndarray]:
    """The mean of the valid values over each block, and whether it has any."""
    count = _blocks(valid, f, False).sum(axis=(1, 3))
    total = _blocks(np.where(valid, values, 0.0).astype(np.float64), f, 0.0).sum(axis=(1, 3))
    return np.where(count > 0, total / np.maximum(count, 1), 0.0), count > 0


def block_mode(classes: np.ndarray, f: int) -> np.ndarray:
    """The commonest wet class of each block, 0 where it has none; ties to the higher class."""
    b = _blocks(classes, f, 0)
    counts = np.stack([(b == k).sum(axis=(1, 3)) for k in range(CLASSES, 0, -1)])
    best = CLASSES - counts.argmax(axis=0)
    return np.where(counts.max(axis=0) > 0, best, 0).astype(classes.dtype)


def _factors(src) -> list[int]:
    return list(src.overviews(1))


def remake_copies(
    folder: Path,
    depth_file: str,
    measure_files: tuple[str, ...],
    class_file: str | None,
    threshold: float,
    share: float,
) -> list[str]:
    """Write the reduced copies of the rasters in ``folder`` by the wet-share rule; the names done. A raster with no
    reduced copies, or missing, is left alone. ``measure_files`` are float rasters whose copies hold their own block
    mean where the depth copy is wet; ``class_file`` the hazard classes."""
    folder = Path(folder)
    path = folder / depth_file
    if not path.is_file():
        return []
    with rasterio.open(path) as src:
        factors = _factors(src)
        height, width, nodata = src.height, src.width, src.nodata
    if not factors:
        return []
    others = [name for name in measure_files if name != depth_file and (folder / name).is_file()]
    targets = [depth_file, *others] + ([class_file] if class_file and (folder / class_file).is_file() else [])
    def same(name: str) -> bool:  # every raster must hold the same slots, or it is left as it was
        with rasterio.open(folder / name) as src:
            return _factors(src) == factors and src.shape == (height, width)

    targets = [name for name in targets if same(name)]
    step = max(STRIP_ROWS, max(factors))
    with rasterio.open(path) as depth_src:
        sources = {name: rasterio.open(folder / name) for name in targets if name != depth_file}
        sinks = {name: [rasterio.open(folder / name, "r+", overview_level=i) for i in range(len(factors))] for name in targets}
        try:
            for r0 in range(0, height, step):
                rows = min(step, height - r0)
                window = Window(0, r0, width, rows)
                depth = depth_src.read(1, window=window)
                wet = (depth != nodata) & np.isfinite(depth)
                held = {name: src.read(1, window=window) for name, src in sources.items()}
                for i, f in enumerate(factors):
                    keep, mean = wet_blocks(depth, wet, f, threshold, share)
                    out_row = r0 // f
                    sink = sinks[depth_file][i]
                    keep = keep[: sink.height - out_row, : sink.width]
                    target = Window(0, out_row, keep.shape[1], keep.shape[0])
                    sink.write(np.where(keep, mean[: keep.shape[0], : keep.shape[1]], nodata).astype(np.float32), 1, window=target)
                    for name, src in sources.items():
                        values = held[name]
                        if name == class_file:
                            band = np.where(keep, block_mode(values, f)[: keep.shape[0], : keep.shape[1]], 0).astype(values.dtype)
                        else:
                            own = src.nodata
                            valid = np.isfinite(values) & (values != own)
                            m, some = block_mean(values, valid, f)
                            m, some = m[: keep.shape[0], : keep.shape[1]], some[: keep.shape[0], : keep.shape[1]]
                            band = np.where(keep & some, m, own).astype(np.float32)
                        sinks[name][i].write(band, 1, window=target)
        finally:
            for src in sources.values():
                src.close()
            for opened in sinks.values():
                for sink in opened:
                    sink.close()
    for name in targets:
        with rasterio.open(folder / name, "r+") as dst:
            dst.update_tags(ns="rio_overview", resampling="wet_share")
    return targets


__all__ = ["block_mean", "block_mode", "remake_copies", "wet_blocks"]
