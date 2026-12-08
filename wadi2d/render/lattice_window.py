# Wadi2D. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""One saved map of a run with aligned cells at the map pixel over a window, for the time slider (W115).

His rule of 2026-12-02: the map pixel chosen for the run is the pixel of every output, the slider too. On a run with
aligned cells the squares and the aligned cells meet through the join of the continuous surface (W100), so a frame is
drawn by the same lines of code as the maps of record (:mod:`wadi2d.products.step`), on the cells round a window, with
one saved map and without the run's own peaks. What a window needs from the ground, the aligned cells' pixels and the
join is read once; each frame then reads its one saved map and works its blocks. A pixel inside the window is what the
maps of record would hold there if the run had only that map, to the digit, by the products' own halo rule.
"""

from __future__ import annotations

from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path

import h5py
import numpy as np

from wadi2d.config.schema import RunConfig
from wadi2d.demstore import cache_folder
from wadi2d.products.blocks import (
    SQUARE_HOST_BYTES,
    SQUARE_PIXEL_BYTES,
    Stack,
    device_budget,
    plan_bands,
    plan_blocks,
    square_window_pixels,
)
from wadi2d.products.frames import FIELDS, STRIP_FIELDS, frame_names, run_maxima, strip_run_maxima
from wadi2d.products.ground import BUILD_EDIT, CellReader, face_sills
from wadi2d.products.hazard import DRY
from wadi2d.products.pixels import CELL_FILL, halo, kept_cells
from wadi2d.products.step import (
    NO_DEPTH,
    STAGES_RECORD,
    WINDOW,
    Lattice,
    Tally,
    Watch,
    _box_of,
    _join_lattice,
    _write_block,
    window_box,
    window_cells,
)

HOST_ROOM = 2.0e9
"""Host bytes a window's blocks may hold at once; a slider window is far under it."""


def _square_part(group, rows: np.ndarray, cols: np.ndarray, a: int, b: int) -> Stack:
    """One saved map at kept cells ``[a, b)`` of (rows, cols), read over their bounding box only."""
    r, c = rows[a:b], cols[a:b]
    r0, r1, c0, c1 = int(r.min()), int(r.max()) + 1, int(c.min()), int(c.max()) + 1
    values = tuple(np.asarray(group[field][r0:r1, c0:c1], np.float32)[r - r0, c - c0][None, :] for field in FIELDS)
    return Stack(np.arange(a, b), values)


def _strip_part(group, cells: np.ndarray) -> Stack | None:
    """One saved map at aligned cells ``cells`` (rising), read over their span only."""
    if STRIP_FIELDS[0] not in group:
        return None
    if cells.size == 0:  # a window touching no join (W116: it raised, and the area was drawn at the 20 m cells)
        return Stack(cells, tuple(np.zeros((1, 0), np.float32) for _ in STRIP_FIELDS))
    lo, hi = int(cells[0]), int(cells[-1]) + 1
    runs = _chunk_runs(group[STRIP_FIELDS[0]], cells)
    if runs is None:
        values = tuple(np.asarray(group[field][0, lo:hi], np.float32)[cells - lo][None, :] for field in STRIP_FIELDS)
        return Stack(cells, values)
    values = []
    for field in STRIP_FIELDS:  # the chunks the cells fall in, not the span between them (W116: a 1.3 km window's
        data, out = group[field], np.empty(cells.size, np.float32)  # 400 cells spread over 575,000: 80 ms to 1 ms)
        for a, b, i, j in runs:
            out[i:j] = np.asarray(data[0, a:b], np.float32)[cells[i:j] - a]
        values.append(out[None, :])
    return Stack(cells, tuple(values))


RUNS_MOST = 1000
"""More runs of chunks than this and the span is read whole: as fast by then."""


def _chunk_runs(data, cells: np.ndarray) -> list[tuple[int, int, int, int]] | None:
    """Spans [a, b) of whole chunks holding ``cells`` (rising), each with the cells [i, j) inside it; None when the
    dataset is not chunked along the cells or the runs are too many."""
    chunks = data.chunks
    if chunks is None or len(chunks) != 2:
        return None
    size, end = int(chunks[1]), int(data.shape[1])
    held = cells // size
    breaks = np.flatnonzero(np.diff(held) > 1) + 1
    if breaks.size >= RUNS_MOST:
        return None
    starts, stops = np.r_[0, breaks], np.r_[breaks, cells.size]
    return [(int(held[i]) * size, min((int(held[j - 1]) + 1) * size, end), int(i), int(j)) for i, j in zip(starts, stops, strict=True)]


def _held(shared: dict | None, key, read):
    """What ``read`` gives, kept in ``shared`` for every window of the run when there is one (read only after)."""
    if shared is None:
        return read()
    if key not in shared:
        shared[key] = _Kept(read())
    return shared[key].value


class _Kept:
    """A value held in ``shared`` with nothing to close (``LatticeDetail.close`` closes what ``shared`` holds)."""

    def __init__(self, value) -> None:
        self.value = value

    def close(self) -> None:
        self.value = None


class _Band:
    """One raster of a window held in memory, written as the products step writes its files."""

    def __init__(self, shape: tuple[int, int], dtype, fill) -> None:
        self.values = np.full(shape, fill, dtype)
        self.path = Path("memory")

    def write(self, tile: np.ndarray, row: int, col: int) -> None:
        self.values[row : row + tile.shape[0], col : col + tile.shape[1]] = tile


class LatticeWindow:
    """The cells round a window of a run with aligned cells, ready to draw any of its saved maps at the map pixel."""

    def __init__(
        self, cfg: RunConfig, tables, run: Path, window: tuple[float, float, float, float], xp, shared: dict | None = None
    ) -> None:
        """``shared`` holds what every window of the run at one pixel can share, kept across windows: the aligned
        cells laid out (18 s on W1D T1, the same for every window)."""
        from wadi2d.products.strip_pixels import StripReader

        self.cfg, self.tables, self.run, self.window, self.xp = cfg, tables, Path(run), window, xp
        rule = self.rule = cfg.outputs.pixels
        results = self.results = self.run / "results.h5"
        self.names = frame_names(results)
        peak = _held(shared, ("maxima", results), lambda: run_maxima(results))  # read once a run, not a window (0.4 s)
        keep_all = kept_cells(peak["mean_depth"], rule)
        datum = float(tables.zmin[keep_all].min()) if keep_all.any() else 0.0  # the whole run's datum, as the record's
        grid = tables.grid
        keep = keep_all & window_cells(keep_all.shape, grid.x0, grid.y0, grid.dx, window, halo(rule) + 1)
        self.held = ExitStack()
        cache = cache_folder(cfg, self.run)
        # what is the same for every window of the run is worked once and held in ``shared`` (W116: each new window
        # of the web viewer worked it again, about half a second of every window's lay-out on W1D T1): the terrain
        # objects' edit at this pixel, the ground and face sills over the datum, the strip's join
        edit_key = ("edit", rule.pixel_m)
        edit = shared[edit_key].value if shared is not None and edit_key in shared else BUILD_EDIT
        reader = self.reader = self.held.enter_context(
            CellReader(cfg, tables, keep, datum=datum, cache=cache, edit=edit)
        )
        if shared is not None and edit_key not in shared:
            shared[edit_key] = _Kept(reader.edit)
        rows, cols, k = reader.rows, reader.cols, reader.k
        strips, extent = None, None
        strip_peak = None
        if getattr(tables, "strip", None) is not None:
            strip_peak = _held(shared, ("strip_maxima", results), lambda: strip_run_maxima(results))
        if strip_peak is not None:
            key = ("strips", reader.pixel, reader.datum)
            strips = None if shared is None else shared.get(key)
            if strips is None:
                strips = StripReader(cfg, tables, tables.strip, reader.datum, cache)
                if shared is None:
                    self.held.callback(strips.close)
                else:
                    shared[key] = strips  # closed by the owner of ``shared``
            extent = strips.extent()
            strips = None if extent is None else strips
        self.strips = strips
        self.box = None
        if rows.size == 0 and strips is None:
            return
        box = window_box(_box_of(rows, cols, k, extent), grid.x0, grid.y0, reader.pixel, window)
        if box is None:
            return
        self.box = box
        self.pixel = reader.pixel
        shape = (-(-box[2] // WINDOW), -(-box[3] // WINDOW))
        square_pixels = square_window_pixels(rows, cols, k, WINDOW, box[0], box[1], shape)
        strip_pixels = np.zeros(shape) if strips is None else strips.window_pixels(WINDOW, box[0], box[1], shape)
        room, _cap = device_budget(xp, rule.batch_pixels, 1.0)
        on_card, on_host = (0, 0) if strips is None else (strips.pixel_bytes, strips.host_bytes)
        costs = [
            square_pixels * SQUARE_PIXEL_BYTES,
            strip_pixels * on_card,
            square_pixels * SQUARE_HOST_BYTES + strip_pixels * on_host,
        ]
        bands = [(band, plan_blocks(costs, [room, room, HOST_ROOM], band)) for band in plan_bands(square_pixels.sum(axis=1), np.inf)]
        watch = Watch(lambda *_a, **_k: None, lambda: False, STAGES_RECORD)
        lattice = Lattice(
            xp, rule, watch, reader, strips, box, keep.shape,
            _held(shared, ("below", datum), lambda: (tables.zmin - datum).astype(np.float32)),
            _held(shared, ("sills", datum), lambda: face_sills(tables, datum)),
            tuple(peak[name][rows, cols] for name in ("depth", "mean_depth", "speed", "hazard")),
            strip_peak, 1, sum(len(blocks) for _band, blocks in bands),
        )  # fmt: skip
        lattice.with_peak = False
        lattice.tidy = False
        self.parts_held: dict = {}
        self.join_all = None
        if strips is not None and rule.surface != CELL_FILL:
            from wadi2d.products.strip_join import strip_join

            whole = _held(shared, ("join", datum), lambda: strip_join(tables, datum))
            # the join's cells; their one map read with each frame
            _join_lattice(lattice, tables, keep, results, [], whole)
            self.join_all = lattice.join_stack
        self.lattice = lattice
        self.jobs = [(n, block) for n, (_band, blocks) in enumerate(bands) for block in blocks]
        self.runs = [lattice.cell_rows(*band) for band, _blocks in bands]
        self.grounds = {n: reader.read(*self.runs[n]) for n in {n for n, _block in self.jobs}}
        self.parts, listed = {}, None
        if strips is not None:
            listed = np.zeros(strips.n, bool)
            for _n, block in self.jobs:
                own = strips.cells_in(*lattice.rect(block))
                if own.any():
                    sets = strips.sets(own, rule)
                    listed |= sets[1]
                    self.parts[block] = strips.block(*sets)
        self.strip_cells = None if listed is None else np.flatnonzero(listed)

    def close(self) -> None:
        from contextlib import suppress

        from rasterio.errors import EnvError

        with suppress(EnvError):  # rasterio's per-thread environment, gone with another window's close: handles closed
            self.held.close()

    @property
    def empty(self) -> bool:
        return self.box is None

    def frame(self, index: int) -> dict[str, np.ndarray]:
        """Saved map ``index`` over the window's pixel box: depth and speed (NaN where dry) and the hazard class
        (0 where off the map), as the maps of record draw them."""
        box, lattice = self.box, self.lattice
        shape = (box[2], box[3])
        hazard = _Band(shape, np.uint8, DRY)
        depth, speed = _Band(shape, np.float32, NO_DEPTH), _Band(shape, np.float32, NO_DEPTH)
        name = [self.names[index]]
        rows, cols = self.reader.rows, self.reader.cols
        a0 = min((self.runs[n][0] for n, _b in self.jobs), default=0)
        b0 = max((self.runs[n][1] for n, _b in self.jobs), default=0)
        stack, strip_stack = None, None
        with h5py.File(self.results, "r") as f:  # the window's part of the map alone: the whole map took 0.3 s
            group = f["maps"][name[0]]
            if b0 > a0:
                stack = _square_part(group, rows, cols, a0, b0)
            if self.strip_cells is not None and self.strip_cells.size:
                strip_stack = _strip_part(group, self.strip_cells)
            if self.join_all is not None:  # one map of the join's cells, not all of them (22 s on W1D T1)
                lattice.join_stack = _strip_part(group, self.join_all.cells)
        tally = Tally()
        lattice.done = 0
        for n, block in self.jobs:
            squares = lattice.squares(block, self.runs[n][0], self.grounds[n], stack, (0.0, 1.0))
            part = self.parts.get(block)
            strip = lattice.strip(block, None if part is None else replace(part), strip_stack, (0.0, 1.0))
            _write_block(lattice, block, squares, strip, hazard, [depth, speed, None, None], tally, None, self.parts_held)
            lattice.done += 1
        dry = depth.values == NO_DEPTH
        return {
            "depth": np.where(dry, np.nan, depth.values).astype(np.float32),
            "speed": np.where(speed.values == NO_DEPTH, np.nan, speed.values).astype(np.float32),
            "hazard": hazard.values,
        }



SNAP_CELLS = 64
"""A window's edges snap outward to this many cells, so a pan inside it draws from the window already worked."""
WINDOWS_KEPT = 2
FRAMES_KEPT = 16
FRAME_WAIT_S = 2.0
"""Longest a drawing waits for a frame of a window already worked (0.6 to 0.9 s a 3 km window of W1D T1 at 2 m): the
animation steps from frame to frame at the map pixel instead of flashing the cells between them."""
AHEAD = 4
"""Frames worked ahead of the one drawn, for the animation's next steps."""
POINT_WAIT_S = 30.0
CLOSE_WAIT_S = 10.0
"""Longest a value under the cursor waits for a window not worked yet; the cell's own value is given after it."""


class LatticeDetail:
    """The time slider at the map pixel on a run with aligned cells: the run's tables read once, in the background
    (from its cache; built again when the cache is stale, as a remake of its maps does), then windows and frames worked
    on one thread beside the drawing. Until a frame is ready the caller draws the cells and is told more is coming."""

    def __init__(self, source, xp) -> None:
        from collections import OrderedDict
        from concurrent.futures import ThreadPoolExecutor

        self.source, self.xp = source, xp
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="lattice")
        self.windows: OrderedDict = OrderedDict()
        self.frames: OrderedDict = OrderedDict()
        self.tables = self.pool.submit(self._read_tables)
        self.failed: str = ""
        """Set only when the run's tables cannot be had: then no window can be drawn at the map pixel."""
        self.window_failed: dict = {}
        """A window whose drawing failed, by its key, and why: that area alone falls back to the cells (W116: one fault
        anywhere had switched the map pixel off for the whole run, unrecorded)."""
        self.shared: dict = {}
        self.reuse_ratio = 0.0
        """A window kept laid out serves a view inside it when it is at most this many times the view's own window's
        area (W116: the web viewer asks for parts of an area it has laid out, each part's own lay-out 0.3 to 1.5 s);
        0, as QGIS has it, lays every view's window out tight, so a zoom in draws its frames on the smaller window."""
        self.pool.submit(self._warm)
        from wadi2d.products.ground import bed_stride
        from wadi2d.terrain import RasterBed

        with RasterBed(source.cfg.terrain.dem) as probe:
            native = probe.native
            stride = bed_stride(source.cfg, native)
        self.map_pixel = stride * native
        per_cell = max(round(source.dx / self.map_pixel), 1)
        self.steps = [self.map_pixel * m for m in range(1, per_cell) if per_cell % m == 0]
        """Pixels a frame may be drawn at, finest first: the map pixel of the record (his rule of 2026-12-02) and its
        multiples that fit a cell, coarser ones for views further out (W1D T1: 2, 4 and 10 m in 20 m cells)."""

    def step_for(self, screen_m: float) -> float | None:
        """The coarsest pixel no coarser than a screen pixel; the map pixel when the view is closer; None when a cell
        is under a screen pixel, and the cells are drawn."""
        if screen_m >= self.source.dx or not self.steps:
            return None
        fits = [p for p in self.steps if p <= screen_m * (1.0 + 1e-9)]
        return max(fits) if fits else self.steps[0]

    def _read_tables(self):
        """The run's slider pack (W115: 0.4 s and 169 MB for W1D T1, where its full tables were 7 s and 3.1 GB from
        the cache, 631 s when built again), written once from the full tables for a run made before it."""
        from wadi2d.render.pack import slider_tables

        s = self.source
        return slider_tables(s.cfg, s.run, s.shape, s.x0, s.y0, s.dx)

    def _warm(self) -> None:
        """The aligned cells laid out at the map pixel as soon as the tables are read, on a window of one cell, so the
        first view zoomed in waits only for its own cells (W1D T1: 14 s to 1.3 s)."""
        s = self.source
        rows, cols = s.strip[0], s.strip[1]
        if rows.size == 0:
            return
        x, y = s.x0 + (cols[0] + 0.5) * s.dx, s.y0 - (rows[0] + 0.5) * s.dx
        from contextlib import suppress

        with suppress(Exception):  # a drawing asked for later meets the same fault and says it
            LatticeWindow(s.cfg, self.tables.result(), s.run, (x - 1.0, y - 1.0, x + 1.0, y + 1.0), self.xp, self.shared).close()

    def close(self) -> None:
        """The windows' readers closed on the thread that opened them: GDAL's environment is the thread's own, and a
        close from another thread raised "No GDAL environment exists" as the slider closed."""
        from concurrent.futures import TimeoutError as Waited
        from contextlib import suppress

        def shut() -> None:
            from rasterio.errors import EnvError

            for window in reversed(list(self.windows.values())):
                if window.done() and window.exception() is None:
                    window.result().close()
            for held in self.shared.values():
                with suppress(EnvError):
                    held.close()

        for queued in list(self.frames.values()):
            queued.cancel()
        with suppress(Waited, RuntimeError):  # still working past the wait, or already shut: the process ends anyway
            self.pool.submit(shut).result(timeout=CLOSE_WAIT_S)
        self.pool.shutdown(wait=False, cancel_futures=True)

    def _key(self, view, step: float) -> tuple:
        """The window round a view at a pixel: its cells snapped outward to ``SNAP_CELLS``."""
        s = self.source
        (r0, r1), (c0, c1) = view.cells(s.x0, s.y0, s.dx, s.shape)
        return (r0 // SNAP_CELLS * SNAP_CELLS, -(-r1 // SNAP_CELLS) * SNAP_CELLS,
                c0 // SNAP_CELLS * SNAP_CELLS, -(-c1 // SNAP_CELLS) * SNAP_CELLS, step)  # fmt: skip

    def _holding(self, key) -> tuple:
        """The kept window, at the same pixel, that holds ``key``'s cells and is no more than ``reuse_ratio`` times its
        area, the smallest such; ``key`` itself when it is kept, or when none does."""
        if self.reuse_ratio <= 0.0 or key in self.windows:
            return key
        r0, r1, c0, c1, step = key
        area = (r1 - r0) * (c1 - c0)
        best, best_area = key, None
        for k in self.windows:
            holds = k[0] <= r0 and k[1] >= r1 and k[2] <= c0 and k[3] >= c1
            if k[4] != step or k in self.window_failed or not holds:
                continue
            a = (k[1] - k[0]) * (k[3] - k[2])
            if a <= self.reuse_ratio * area and (best_area is None or a < best_area):
                best, best_area = k, a
        return best

    def _window(self, key):
        found = self.windows.pop(key, None)
        if found is None:
            found = self.pool.submit(self._build, key)
        self.windows[key] = found
        while len(self.windows) > WINDOWS_KEPT:
            self.windows.popitem(last=False)  # a frame still queued on it holds it; the collector closes its files
        return found

    def _build(self, key) -> LatticeWindow:
        s = self.source
        r0, r1, c0, c1, step = key
        extent = (s.x0 + c0 * s.dx, s.y0 - r1 * s.dx, s.x0 + c1 * s.dx, s.y0 - r0 * s.dx)
        cfg = s.cfg
        if abs(step - self.map_pixel) > 1e-9:  # a coarser pixel for a view further out, by the same rule
            pixels = cfg.outputs.pixels.model_copy(update={"pixel_m": step})
            cfg = cfg.model_copy(update={"outputs": cfg.outputs.model_copy(update={"pixels": pixels})})
        return LatticeWindow(cfg, self.tables.result(), s.run, extent, self.xp, self.shared)

    def _frame(self, key, frame: int):
        window = self._window(key)
        held = (key, frame)
        found = self.frames.pop(held, None)
        if found is None:
            found = self.pool.submit(lambda: window.result().frame(frame) if not window.result().empty else None)
        self.frames[held] = found
        while len(self.frames) > FRAMES_KEPT:
            self.frames.popitem(last=False)
        return found, window

    def draw(self, frame: int, view, field: str, wait_s: float | None, ahead: bool = True):
        """(values on the view, metres a value covers), or None while the frame is being worked or cannot be."""
        if self.failed:
            return None
        from concurrent.futures import TimeoutError as Waited

        step = self.step_for(view.screen_m)
        if step is None:
            return None
        key = self._holding(self._key(view, step))
        if key in self.window_failed:
            return None
        found, window = self._frame(key, frame)
        wait = POINT_WAIT_S if wait_s is None else wait_s
        if window.done():
            wait = max(wait, FRAME_WAIT_S)
        for later in range(frame + 1, min(frame + 1 + (AHEAD if ahead else 0), len(self.source.names))):
            if (key, later) not in self.frames:
                self._frame(key, later)
                self.frames.move_to_end((key, frame))  # the one drawn stays the newest held
        try:
            out = found.result(timeout=wait)
        except Waited:
            return None
        except Exception as error:  # the tables (every window) or this window could not be had: the cells instead
            import sys
            import traceback

            said = f"{type(error).__name__}: {error}"
            if self.tables.done() and self.tables.exception() is not None:
                self.failed = said
            else:
                self.window_failed[key] = said
                self.windows.pop(key, None)
            print(f"map-pixel drawing failed for window {key}: {said}", file=sys.stderr, flush=True)
            traceback.print_exception(error, file=sys.stderr)
            return None
        if out is None:
            if window.done() and window.exception() is None and window.result().empty:  # no water can be here: drawn
                nothing = np.full((view.height, view.width), np.nan, np.float32)  # empty at the map pixel, at once
                return (nothing if self.xp is np else self.xp.asarray(nothing)), step
            return None
        lw = window.result()
        top, left, height, width = lw.box
        rows, cols = view.samples(self.source.x0, self.source.y0, lw.pixel)
        rows, cols = rows - top, cols - left
        inside = ((rows >= 0) & (rows < height))[:, None] & ((cols >= 0) & (cols < width))[None, :]
        values = out[field]
        if field == "hazard":
            values = np.where(values > DRY, values, np.nan).astype(np.float32)
        picked = values[np.clip(rows, 0, height - 1)[:, None], np.clip(cols, 0, width - 1)[None, :]]
        drawn = np.where(inside, picked, np.nan).astype(np.float32)
        return (drawn if self.xp is np else self.xp.asarray(drawn)), lw.pixel


__all__ = ["LatticeDetail", "LatticeWindow"]
