"""A drawing of a run: which frame, how fine, and by which rule.

A view where a cell is at least ``outputs.slider.cell_pixels`` screen pixels wide is drawn at the pixel, on the
ground at the coarsest pixel step no coarser than a screen pixel. Ground not read yet is waited for a moment; past
that the drawing takes a coarser ground already here, or the cell values, and says how many tiles are still to come,
so the caller can ask again. Further out, cells are drawn by their own values. Time is not interpolated: a drawing
shows the last saved map at or before the time asked for.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from wadi2d.demstore import cache_folder
from wadi2d.products.pixels import array_module, halo
from wadi2d.render.cells import draw_cells
from wadi2d.render.frame_pixels import FIELDS, WindowPixels
from wadi2d.render.ground_store import GroundStore
from wadi2d.render.run_source import CELLS, PIXEL, RunSource
from wadi2d.render.view import View
from wadi2d.solver.layout import TILE

GPU, CPU = "gpu", "cpu"
WINDOWS_HELD = 2
"""Windows kept ready: the map canvas and one other drawing."""


@dataclass
class Drawn:
    values: object
    """(height, width) float32 on the device or the host, NaN where dry."""
    frame: int
    t_s: float
    detail: str
    pixel_m: float
    """Metres one drawn value covers."""
    pending: int = 0
    """Tiles of ground still being read for a finer drawing of this view."""


def _served(drawn: Drawn) -> Drawn:
    """A held frame as a drawing is answered: float32, as drawn (it is held at half precision)."""
    if drawn.values.dtype == np.float32:
        return drawn
    return replace(drawn, values=drawn.values.astype(np.float32))


class FrameRenderer:
    def __init__(self, source: RunSource, backend: str = "auto") -> None:
        self.source = source
        self.xp = array_module(backend)
        self.rule = source.cfg.outputs.pixels
        self.slider = source.cfg.outputs.slider
        self.store = None
        if source.detail == PIXEL:
            cache = cache_folder(source.cfg, source.run)
            self.store = GroundStore(source.cfg, source.tables.grid, source.tables.datum, cache)
        self.windows: dict[tuple, WindowPixels] = {}
        self.note = ""
        import threading
        from concurrent.futures import ThreadPoolExecutor

        self.draw_lock = threading.RLock()
        self.select_lock = threading.Lock()
        """One drawing at a time: the buffer's worker and a request drawing for itself share the windows and the card."""
        self.buffer = None
        """The view being filled now; ``buffers`` holds the last few by their view and field."""
        self.buffers: dict = {}
        self.worker = ThreadPoolExecutor(1, thread_name_prefix="buffer")
        from wadi2d.render.buffer import budget_bytes

        self.buffer_bytes = budget_bytes(self.slider.buffer_mb)
        """All views' frames together, sized once from the memory free as the slider starts (W115)."""
        self.lattice = None
        if source.strip is not None:  # aligned cells: the map pixel from the products' own drawing (W115)
            from wadi2d.render.lattice_window import LatticeDetail

            self.lattice = LatticeDetail(source, self.xp)

    @property
    def backend(self) -> str:
        return CPU if self.xp is np else GPU

    def close(self) -> None:
        for buffer in self.buffers.values():
            buffer.cancel()
        self.worker.shutdown(wait=False, cancel_futures=True)
        if self.store is not None:
            self.store.close()
        if self.lattice is not None:
            self.lattice.close()

    def _to_host(self) -> None:
        """The card is full, perhaps with someone else's work: this process draws on the CPU from here on."""
        self.windows.clear()
        self.xp.get_default_memory_pool().free_all_blocks()
        self.xp = np
        self.note = "The drawing did not fit on the GPU, so it is made on the CPU, more slowly."

    def draw(self, t_s: float | None, view: View, field: str, wait_s: float | None = None, aside: bool = False) -> Drawn:
        """One field of the frame at ``t_s`` over a view. ``wait_s`` None waits for the ground however long it takes.

        ``aside`` marks a drawing beside the main one (a value under the cursor): it leaves the main one's reads alone."""
        if field not in FIELDS:
            raise ValueError(f"no field {field!r}: one of {', '.join(FIELDS)}")
        if view.width * view.height > self.slider.max_pixels:
            raise ValueError(f"a drawing of {view.width} x {view.height} pixels is over outputs.slider.max_pixels")
        if aside or not self.slider.buffer:
            return self.locked_draw(t_s, view, field, wait_s, aside)
        return self._buffered(t_s, view, field, wait_s)

    def locked_draw(self, t_s, view: View, field: str, wait_s, aside: bool = False) -> Drawn:
        """One drawing made now, one at a time."""
        with self.draw_lock:
            try:
                return self._draw(t_s, view, field, wait_s, aside)
            except Exception as error:
                if self.xp is np or type(error).__name__ != "OutOfMemoryError":
                    raise
                self._to_host()
                return self._draw(t_s, view, field, wait_s, aside)

    def _buffered(self, t_s, view: View, field: str, wait_s) -> Drawn:
        """The frame from the view's buffer (W115): its own when ready within ``buffer_wait_s``, else the nearest
        drawn, told ``pending``; the first frame of a new view is waited for."""
        from wadi2d.render.buffer import VIEWS_KEPT, ViewBuffer, fill

        frame = self.source.frame_at(t_s)
        key = (view, field)
        with self.select_lock:  # requests from several threads at once (a web viewer, W116) pick one buffer
            buffer = self.buffer
            if buffer is None or buffer.key != key:
                if buffer is not None:
                    buffer.cancel()  # its frames stay; it is filled again when it is shown again
                buffer = self.buffers.pop(key, None)
                budget = self.buffer_bytes / VIEWS_KEPT
                if buffer is None:
                    buffer = ViewBuffer(key, len(self.source.names), budget)
                buffer.resume()
                self.buffers[key] = buffer
                while len(self.buffers) > VIEWS_KEPT:
                    self.buffers.pop(next(iter(self.buffers))).cancel()
                self.buffer = buffer
                buffer.aim(frame)
                self.worker.submit(fill, self, buffer, view, field)
            else:
                buffer.aim(frame)
        if wait_s is None:  # asked to wait for the detail however long it takes, as a drawing was
            found = buffer.take_final(frame, None)
            if found is not None:
                return _served(found)
        found = buffer.take(frame, self.slider.buffer_wait_s)
        if found is not None and frame in buffer.final:
            return _served(found)
        near = buffer.nearest(frame)
        if near is None:  # a new view: its first frame, drawn at once by the worker
            near = buffer.take(frame, None if wait_s is None else max(wait_s, 1.0) + 30.0)
            if near is None:
                return self.locked_draw(t_s, view, field, wait_s)
        if near.frame != frame or frame not in buffer.final:
            near = replace(near, pending=max(near.pending, 1))
        return _served(near)

    def _draw(self, t_s, view: View, field: str, wait_s, aside: bool) -> Drawn:
        source = self.source
        frame = source.frame_at(t_s)
        at = float(source.times[frame])
        pending = 0
        if self.store is not None and source.dx / view.screen_m >= self.slider.cell_pixels:
            rows, cols = view.cells(source.x0, source.y0, source.dx, source.shape, halo(self.rule))
            if rows[1] <= rows[0] or cols[1] <= cols[0]:
                nothing = self.xp.full((view.height, view.width), self.xp.nan, self.xp.float32)
                return Drawn(nothing, frame, at, PIXEL, self.store.pixel)
            m, pending = self._ground(view, rows, cols, wait_s, aside)
            if m is not None:
                window = self._window(m, rows, cols)
                values = window.draw(source.window(frame, rows, cols), view, source.x0, source.y0, field)
                return Drawn(values, frame, at, PIXEL, window.pixel, pending)
        if self.lattice is not None and self.lattice.step_for(view.screen_m) is not None:
            found = self.lattice.draw(frame, view, field, None if aside else wait_s, ahead=not self.slider.buffer)
            if found is not None:
                return Drawn(found[0], frame, at, PIXEL, found[1])
            key = self.lattice._key(view, self.lattice.step_for(view.screen_m))
            stopped = self.lattice.failed or key in self.lattice.window_failed
            pending = 0 if stopped else 1  # the frame at the map pixel is being worked: ask again
        values, size = draw_cells(self.xp, source, frame, view, field, self.rule, self.slider.wet_share)
        if not aside and not self.slider.buffer:  # the buffer reads ahead itself, in the order it wants (W115)
            rows, cols = view.cells(source.x0, source.y0, source.dx, source.shape)
            n = max(int(np.ceil(view.screen_m / source.dx - 1e-6)), 1)  # the rows draw_cells reads, its blocks whole
            rows = (rows[0] // n * n, min(-(-rows[1] // n) * n, source.shape[0]))
            cols = (cols[0] // n * n, min(-(-cols[1] // n) * n, source.shape[1]))
            if rows[1] > rows[0] and cols[1] > cols[0]:
                source.read_ahead(frame, rows, cols)
        return Drawn(values, frame, at, CELLS, size, pending)

    def _tiles(self, rows: tuple[int, int], cols: tuple[int, int]) -> list[tuple[int, int]]:
        """The tiles of the window that hold a kept cell."""
        keep = self.source.tables.keep
        found = []
        for tile_row in range(rows[0] // TILE, -(-rows[1] // TILE)):
            for tile_col in range(cols[0] // TILE, -(-cols[1] // TILE)):
                r = (max(tile_row * TILE, rows[0]), min((tile_row + 1) * TILE, rows[1]))
                c = (max(tile_col * TILE, cols[0]), min((tile_col + 1) * TILE, cols[1]))
                if keep[r[0] : r[1], c[0] : c[1]].any():
                    found.append((tile_row, tile_col))
        return found

    def _ground(self, view: View, rows, cols, wait_s, aside: bool) -> tuple[int | None, int]:
        """The pixel step whose ground is here for this window, and the tiles still coming for the one wanted."""
        store = self.store
        tiles = self._tiles(rows, cols)
        wanted = store.step_for(view.screen_m)
        keys = [(wanted, *tile) for tile in tiles]
        store.want(keys, also=aside)
        pending = store.wait(keys, wait_s)
        if pending == 0:
            return wanted, 0
        for m in store.steps:  # a coarser ground read for an earlier view, finest first
            if m > wanted and store.missing([(m, *tile) for tile in tiles]) == 0:
                return m, pending
        return None, pending

    def _window(self, m: int, rows, cols) -> WindowPixels:
        key = (m, rows, cols)
        window = self.windows.pop(key, None)
        if window is None:
            window = WindowPixels(self.xp, self.source.tables, self.store, m, rows, cols, self.rule)
        self.windows[key] = window
        while len(self.windows) > WINDOWS_HELD:
            self.windows.pop(next(iter(self.windows)))
        return window

    def point(self, t_s: float | None, x: float, y: float) -> dict:
        """Depth, speed and class under a point at the finest the run can be drawn, with the frame they belong to."""
        source = self.source
        size = self.store.pixel if self.store is not None else source.dx
        half = min(size, source.dx / self.slider.cell_pixels) / 2.0  # one screen pixel, small enough to be drawn at the pixel
        view = View.of((x - half, y - half, x + half, y + half), 1, 1)
        found = {}
        for field in FIELDS:
            drawn = self.draw(t_s, view, field, None, aside=True)
            value = float(drawn.values[0, 0])
            found[field] = None if np.isnan(value) else round(value, 4)
        return {**found, "frame": drawn.frame, "t_s": drawn.t_s, "detail": drawn.detail, "pixel_m": drawn.pixel_m}
