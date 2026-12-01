# Wadi2D. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The reduced copies of the rasters of record, the ones QGIS reads when a map is seen from far out (W108).

GDAL's ``average`` and ``mode`` skip nodata, so one wet pixel made its whole block wet: a map of Block 2 seen whole was
pale blue from edge to edge, every hill rill drawn as wide as a block, and the blocks of thin hill water read as light
squares at middle zoom. Here a block of a reduced copy is wet only where at least ``overview_wet_share`` of its pixels
are wet and the mean depth of those wet pixels reaches the depth threshold; it then holds that mean (depth, speed, level,
depth x speed: the mean of their own values over the block's pixels) or the commonest wet class (hazard). The full
resolution is never touched: these are what QGIS draws when zoomed out, not numbers of record.

A run on the lattice works its copies out window by window while the maps are drawn (:class:`RecordCopies`, W112).
:func:`remake_copies` computes them from the full-resolution band a strip of rows at a time and writes them into the
slots :func:`wadi2d.io.geotiff.write_band` and ``BandWriter`` made: a finished run gets new copies without a rerun, and
a run on a mesh gets its copies this way.
"""

from __future__ import annotations

import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import rasterio
from rasterio.io import MemoryFile
from rasterio.transform import Affine
from rasterio.windows import Window

from wadi2d.io.geotiff import overview_levels

STRIP_ROWS = 1024
"""Full-resolution rows read at a time; a multiple of every factor up to 1024."""
CLASSES = 6
"""Hazard classes H1 to H6; 0 is dry."""
WORKERS = 8
"""Windows whose copies are worked out at once beside the drawing (W112): about a second of a core a 2,048-pixel
window on Block 2 at 0.5 m."""
PENDING = 2 * WORKERS
"""Windows waiting for a worker before the drawing is held back: each holds its four tiles, 68 MB at 2,048 pixels."""
SCRATCH_DIR = ".copies.tmp"
"""Beside the rasters while they are drawn, then removed: the finer copies, which cannot wait in memory."""
SCRATCH_BLOCK = 256
"""The scratch rasters' largest block; a copy's tile of a window is one block or several, never part of one."""
TILE_LEAST = 16
"""The smallest block a GeoTIFF takes: the copies of a window smaller than this wait in memory, a few MB in all."""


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
    check=lambda: None,
) -> list[str]:
    """Write the reduced copies of the rasters in ``folder`` by the wet-share rule; the names done. A raster with no
    reduced copies, or missing, is left alone. ``measure_files`` are float rasters whose copies hold their own block
    mean where the depth copy is wet; ``class_file`` the hazard classes. ``check`` is called between strips and may
    raise to stop: before the copies are written, so a stop leaves the rasters as they were (W112)."""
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
    with rasterio.open(path) as src:
        shapes = []
        for i in range(len(factors)):
            with rasterio.open(path, overview_level=i) as level:
                shapes.append(level.shape)
    # every level of every raster computed from the full resolution first, then written one level at a time through
    # one handle: two handles writing one compressed file overwrite each other's directory (W108's first try did)
    levels = {name: [None] * len(factors) for name in targets}
    for name in targets:
        with rasterio.open(folder / name) as src:
            fill = 0 if name == class_file else src.nodata
            dtype = src.dtypes[0]
        for i, shape in enumerate(shapes):
            levels[name][i] = np.full(shape, fill, dtype)
    readers = {name: rasterio.open(folder / name) for name in targets}
    try:
        for r0 in range(0, height, step):
            check()
            window = Window(0, r0, width, min(step, height - r0))
            depth = readers[depth_file].read(1, window=window)
            wet = (depth != nodata) & np.isfinite(depth)
            held = {name: readers[name].read(1, window=window) for name in targets if name != depth_file}
            for i, f in enumerate(factors):
                keep, mean = wet_blocks(depth, wet, f, threshold, share)
                row = r0 // f
                rows = min(keep.shape[0], shapes[i][0] - row)
                cols = min(keep.shape[1], shapes[i][1])
                keep, mean = keep[:rows, :cols], mean[:rows, :cols]
                out = levels[depth_file][i]
                out[row : row + rows, :cols] = np.where(keep, mean, nodata)
                for name, values in held.items():
                    out = levels[name][i]
                    if name == class_file:
                        out[row : row + rows, :cols] = np.where(keep, block_mode(values, f)[:rows, :cols], 0)
                    else:
                        own = readers[name].nodata
                        m, some = block_mean(values, np.isfinite(values) & (values != own), f)
                        out[row : row + rows, :cols] = np.where(keep & some[:rows, :cols], m[:rows, :cols], own)
    finally:
        for reader in readers.values():
            reader.close()
    for name in targets:
        for i, band in enumerate(levels[name]):
            with rasterio.open(folder / name, "r+", overview_level=i) as dst:
                dst.write(band, 1)
            levels[name][i] = None
    for name in targets:
        with rasterio.open(folder / name, "r+") as dst:
            dst.update_tags(ns="rio_overview", resampling="wet_share")
    return targets


def level_shape(shape: tuple[int, int], factor: int) -> tuple[int, int]:
    """The shape GDAL gives a reduced copy: each side divided by the factor, rounded up."""
    return -(-shape[0] // factor), -(-shape[1] // factor)


def held_values(tile: np.ndarray, profile: dict) -> np.ndarray:
    """What the file will read for a window of a raster of record: under LERC the window encoded in memory with the
    raster's own error and blocks and read back, the same values to the bit, edge windows too (W112); else the tile."""
    if not str(profile.get("compress", "")).upper().startswith("LERC"):
        return tile
    shown = {**profile, "height": tile.shape[0], "width": tile.shape[1], "compress": "LERC", "num_threads": "1"}
    # one thread: a window is small, and eight copy workers compressing on all cores share GDAL's pool (W112's freeze)
    with MemoryFile() as memory:
        with memory.open(dtype=tile.dtype.name, **shown) as dst:
            dst.write(tile, 1)
        with memory.open() as src:
            return src.read(1)


class RecordCopies:
    """The reduced copies of the rasters of record, worked out window by window while the maps are drawn (W112).

    W108's remake read every raster again once it was written, 9.1 G pixels a raster at 0.5 m on Block 2: 50 minutes
    at 95 % with no word and no stop. Here each window, as each raster writes it, gives its tile of every copy by the
    rule and the arithmetic of :func:`remake_copies`, from the values the file will hold (:func:`held_values`). A copy
    whose window tile makes whole blocks waits in a scratch raster beside the maps, the coarsest in memory; once a
    raster's full resolution is closed they go into the slots made empty when it was opened, before it takes its name.

    The windows lie on a lattice of ``window`` pixels from the raster's corner, each written once, so every block of
    a copy up to ``window`` pixels across lies inside one window: :meth:`fits` says whether a raster's copies all do.
    """

    def __init__(
        self,
        folder: Path,
        shape: tuple[int, int],
        depth: str,
        measures: tuple[str, ...],
        classes: str | None,
        threshold: float,
        share: float,
        window: int,
        float_profile: dict,
        check=lambda: None,
        nodata: float = -9999.0,
    ) -> None:
        self.folder, self.shape, self.window = Path(folder), tuple(shape), int(window)
        self.depth, self.measures, self.classes = depth, tuple(measures), classes
        self.names = (depth, *self.measures, *((classes,) if classes else ()))
        self.threshold, self.share, self.profile, self.check = threshold, share, float_profile, check
        self.fill = {name: (0 if name == classes else nodata) for name in self.names}
        self.dtype = {name: (np.uint8 if name == classes else np.float32) for name in self.names}
        self.factors = overview_levels(self.shape)
        if not self.fits(self.shape, self.window):
            raise ValueError(f"the copies of a {self.shape} raster do not fit windows of {self.window} pixels")
        self.lock = threading.Lock()
        self.pending: dict[tuple[int, int], dict] = {}
        self.windows: list[tuple[int, int, int, int]] = []
        self.futures: list = []
        self.error: BaseException | None = None
        self.room = threading.Semaphore(PENDING)
        self.pool = ThreadPoolExecutor(WORKERS)
        self.scratch_dir = self.folder / SCRATCH_DIR
        self.scratch: dict[tuple[str, int], object] = {}
        self.scratch_lock: dict[tuple[str, int], threading.Lock] = {}
        self.memory: dict[tuple[str, int], np.ndarray] = {}
        for f in self.factors:
            across = self.window // f
            for name in self.names:
                if across >= TILE_LEAST:
                    self.scratch_lock[(name, f)] = threading.Lock()
                else:
                    self.memory[(name, f)] = np.full(level_shape(self.shape, f), self.fill[name], self.dtype[name])
        self.units, self.units_done = 0, 0

    @staticmethod
    def fits(shape: tuple[int, int], window: int) -> bool:
        """Whether a raster has copies and every one of their blocks lies inside one window."""
        factors = overview_levels(shape)
        return bool(factors) and max(factors) <= window and window % max(factors) == 0

    # the slots, made empty when a raster is opened: cheap then, its full resolution sparse (Block 2 at 0.5 m, 20 s)

    def make_slots(self, dst) -> None:
        from rasterio.enums import Resampling

        with rasterio.Env(GDAL_NUM_THREADS="ALL_CPUS"):
            dst.build_overviews(self.factors, Resampling.nearest)

    # the windows as the rasters write them

    def take(self, name: str, row: int, col: int, tile: np.ndarray) -> None:
        """A window ``name`` wrote at (row, col); its copies are worked out once every raster has written it."""
        with self.lock:
            if self.error is not None:
                raise self.error
            got = self.pending.setdefault((row, col), {})
            if name in got:
                raise ValueError(f"the window at ({row}, {col}) of {name} was written twice")
            got[name] = tile
            whole = len(got) == len(self.names)
            if whole:
                del self.pending[(row, col)]
                self.windows.append((row, col, *tile.shape))
        if whole:
            self.room.acquire()  # the drawing waits while the workers are behind
            future = self.pool.submit(self._work, row, col, got)
            future.add_done_callback(self._done)
            with self.lock:
                self.futures.append(future)

    def _done(self, future) -> None:
        self.room.release()
        if not future.cancelled() and future.exception() is not None:
            with self.lock:
                self.error = self.error or future.exception()

    def _work(self, row: int, col: int, tiles: dict) -> None:
        held = {name: tiles[name] if name == self.classes else held_values(tiles[name], self.profile) for name in tiles}
        depth = held[self.depth]
        wet = (depth != self.fill[self.depth]) & np.isfinite(depth)
        for f in self.factors:
            out = {}
            keep, mean = wet_blocks(depth, wet, f, self.threshold, self.share)
            out[self.depth] = np.where(keep, mean, self.fill[self.depth]).astype(self.dtype[self.depth])
            for name in self.measures:
                values, own = held[name], self.fill[name]
                m, some = block_mean(values, np.isfinite(values) & (values != own), f)
                out[name] = np.where(keep & some, m, own).astype(self.dtype[name])
            if self.classes:
                out[self.classes] = np.where(keep, block_mode(held[self.classes], f), 0).astype(self.dtype[self.classes])
            for name, tile in out.items():
                self._keep(name, f, row // f, col // f, tile)

    def _keep(self, name: str, f: int, r: int, c: int, tile: np.ndarray) -> None:
        if (name, f) in self.memory:
            self.memory[(name, f)][r : r + tile.shape[0], c : c + tile.shape[1]] = tile
            return
        with self.scratch_lock[(name, f)]:
            dst = self.scratch.get((name, f))
            if dst is None:
                dst = self.scratch[(name, f)] = self._open_scratch(name, f)
            dst.write(tile, 1, window=Window(c, r, tile.shape[1], tile.shape[0]))

    def _open_scratch(self, name: str, f: int):
        self.scratch_dir.mkdir(parents=True, exist_ok=True)
        height, width = level_shape(self.shape, f)
        block = min(SCRATCH_BLOCK, self.window // f)
        return rasterio.open(
            self._scratch_path(name, f), "w", driver="GTiff", height=height, width=width, count=1,
            dtype=np.dtype(self.dtype[name]).name, nodata=self.fill[name], tiled=True, blockxsize=block,
            blockysize=block, compress="deflate", zlevel=1, sparse_ok=True, BIGTIFF="IF_SAFER",
            transform=self.profile.get("transform", Affine.identity()) * Affine.scale(f), crs=self.profile.get("crs"),
        )  # fmt: skip

    def _scratch_path(self, name: str, f: int) -> Path:
        return self.scratch_dir / f"{Path(name).stem}_{f}.tif"

    def wait(self) -> None:
        """Every window's copies worked out and the scratch rasters closed; a worker's error raised here."""
        with self.lock:
            futures = list(self.futures)
            left = dict(self.pending)
        for future in futures:
            future.result()
        if left:
            raise ValueError(f"{len(left)} windows were written by some rasters and not by the others")
        for dst in self.scratch.values():
            dst.close()
        self.units = len(self.names) * sum(self._steps(f) for f in self.factors)

    # into a raster's slots, once its full resolution is closed

    def _steps(self, f: int) -> int:
        """The writes a copy takes into its slot: the whole copy, each window, or each strip."""
        across = self.window // f
        if across < TILE_LEAST:
            return 1
        return len(self.windows) if across % SCRATCH_BLOCK == 0 else len(self._strips(f))

    def _strips(self, f: int) -> list[tuple[int, int, int, int]]:
        """Rows of a copy one scratch block high, each from the first written window's column to the last one's,
        widened to whole blocks: (row, height, column, width)."""
        height, width = level_shape(self.shape, f)
        found: dict[int, list[int]] = {}
        for row, col, h, w in self.windows:
            r0, r1 = row // f, -(-(row + h) // f)
            for strip in range(r0 // SCRATCH_BLOCK, -(-r1 // SCRATCH_BLOCK)):
                span = found.setdefault(strip, [width, 0])
                span[0], span[1] = min(span[0], col // f), max(span[1], -(-(col + w) // f))
        out = []
        for strip, (c0, c1) in sorted(found.items()):
            c0 = c0 // SCRATCH_BLOCK * SCRATCH_BLOCK
            c1 = min(-(-c1 // SCRATCH_BLOCK) * SCRATCH_BLOCK, width)
            r0 = strip * SCRATCH_BLOCK
            out.append((r0, min(SCRATCH_BLOCK, height - r0), c0, c1 - c0))
        return out

    def write_into(self, name: str, path: Path) -> None:
        """The copies of ``name`` into the slots of ``path``, one level at a time through one handle (W108)."""
        for i, f in enumerate(self.factors):
            self.check()
            with rasterio.open(path, "r+", overview_level=i) as dst:
                if (name, f) in self.memory:
                    dst.write(self.memory[(name, f)], 1)
                    self._count()
                    continue
                source = self._scratch_path(name, f)
                if not source.is_file():  # nothing written: the slot stays empty, which reads dry
                    for _ in range(self._steps(f)):
                        self._count()
                    continue
                with rasterio.open(source) as src:
                    if (self.window // f) % SCRATCH_BLOCK == 0:
                        parts = [(row // f, -(-h // f), col // f, -(-w // f)) for row, col, h, w in self.windows]
                    else:
                        parts = self._strips(f)
                    for r, h, c, w in parts:
                        self.check()
                        part = Window(c, r, w, h)
                        dst.write(src.read(1, window=part), 1, window=part)
                        self._count()
        with rasterio.open(path, "r+") as dst:
            dst.update_tags(ns="rio_overview", resampling="wet_share")

    def _count(self) -> None:
        with self.lock:
            self.units_done += 1

    def progress(self) -> tuple[int, int]:
        with self.lock:
            return self.units_done, max(self.units, 1)

    def __enter__(self) -> RecordCopies:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.pool.shutdown(wait=True, cancel_futures=True)
        for dst in self.scratch.values():
            if not dst.closed:
                dst.close()
        self.scratch.clear()
        self.memory.clear()
        shutil.rmtree(self.scratch_dir, ignore_errors=True)


__all__ = ["RecordCopies", "block_mean", "block_mode", "held_values", "level_shape", "remake_copies", "wet_blocks"]
