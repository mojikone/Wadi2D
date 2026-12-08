"""W116: the engine's slider drawing in a worker process of its own; the web server runs several and gives each a share
of the frames.

His word of 2026-12-08, the wait for a view's 2 m frames too long: one drawing at a time (0.26 to 0.37 s a 2 m frame,
a whole view 41 to 47 s) inside the web server's own process. Here each worker holds its own ``FrameRenderer`` for the
run (slider pack, aligned-cell windows, its GPU context) and draws one frame at a time, exactly, with no buffer of its
own: the server sends frame i to worker i modulo their number, so each worker's windows serve every frame it is given.
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
from maxtiles import pack

_renderer = None
WINDOWS_KEPT = 10
"""Aligned-cell windows a worker keeps laid out (the engine keeps 2, for QGIS's one view): with the animation in pieces
kept by place, a view's window and those of the strips a pan adds are each asked for again by the next frames (W116;
about 230 MB of memory and 15 MB of card a 2.56 km window on W1D T1)."""
REUSE_RATIO = 4.0
"""A window kept serves a part of it up to a quarter of its area (``LatticeDetail.reuse_ratio``): the page asks for
the pieces of one batch at a time, so a part is the pieces of a batch that lack a frame."""
TABLE_WORKERS = 2
"""Reading threads a worker uses (the engine takes one per physical core, 16 here): three workers at 16 each were 48
threads on 16 cores, and a window's lay-out waited on them; at 2 a new 4 m area's median 1.1 to 0.7 s, 8 m first sharp
4.2 to 2.75 s; 1 was no better (W116)."""
OPEN_CHUNKS = 2048
"""DEM chunks a worker keeps mapped (the engine keeps 96, about 96 km2 at 0.5 m): a window at the 10 m step spans
about 180 of them, so with 96 every read opened its chunk files again (436 opens a window). Mapped files are address
space the system can take back, not memory held (W116: a second 4 m window 0.84 to 0.49 s, 10 m 1.07 to 0.71 s)."""


def start(run: str, backend: str = "auto") -> dict:
    """Open the run and its renderer in this process; what the server needs to know of it."""
    global _renderer
    import os

    from wadi2d.tables.parallel import TABLE_WORKERS_ENV

    os.environ[TABLE_WORKERS_ENV] = str(TABLE_WORKERS)  # this worker's own process only
    from wadi2d.demstore import chunks
    from wadi2d.render import lattice_window
    from wadi2d.render.renderer import FrameRenderer
    from wadi2d.render.run_source import open_run

    lattice_window.WINDOWS_KEPT = WINDOWS_KEPT
    chunks.OPEN_CHUNKS = OPEN_CHUNKS
    source = open_run(Path(run))
    _renderer = FrameRenderer(source, backend)
    lattice, store = _renderer.lattice, _renderer.store
    if lattice is not None:
        lattice.reuse_ratio = REUSE_RATIO  # a part of an area already laid out is drawn on its window (W116)
        # its tables read and its aligned cells laid out before the server says ready, so the first visitor's first
        # area waits only for its own cells (W116)
        lattice.pool.submit(lambda: None).result()
        for step in lattice.steps:  # and each coarser pixel's strip reader and terrain edit too (1 to 2 s each)
            if abs(step - lattice.map_pixel) > 1e-9:
                lattice.pool.submit(_warm_step, lattice, step).result()
    pixel = lattice.map_pixel if lattice is not None else (store.pixel if store is not None else source.dx)
    return {"backend": _renderer.backend, "map_pixel": pixel}


def _warm_step(lattice, step: float) -> None:
    """What every window at the pixel ``step`` shares, made on a window of one cell, as the engine does at the map
    pixel (``LatticeDetail._warm``)."""
    from contextlib import suppress

    s = lattice.source
    rows, cols = s.strip[0], s.strip[1]
    if rows.size == 0:
        return
    r, c = int(rows[0]), int(cols[0])
    with suppress(Exception):  # a drawing asked for later meets the same fault and says it
        lattice._build((r, r + 1, c, c + 1, step)).close()


def frame(t: float, extent: tuple[float, float, float, float], w: int, h: int, field: str) -> tuple[bytes, dict]:
    """One saved map over a view at full detail, packed for the browser, and what it is."""
    from wadi2d.products.pixels import to_host
    from wadi2d.render.view import View

    start_s = time.perf_counter()
    drawn = _renderer.draw(t, View.of(extent, int(w), int(h)), field, None, aside=True)
    drew = time.perf_counter() - start_s
    body = pack(to_host(drawn.values), field)
    return body, {
        "X-Frame": str(drawn.frame), "X-Detail": drawn.detail, "X-Pixel-M": f"{drawn.pixel_m:g}",
        "X-Pending": str(drawn.pending), "X-Draw-Ms": f"{drew * 1000:.1f}",
    }  # fmt: skip


def parts(
    t: float, extent: tuple[float, float, float, float], w: int, h: int, side: int, offsets: list, field: str,
    enc: int = 16, sent: float | None = None,
) -> tuple[list[bytes], dict]:  # fmt: skip
    """A box of the animation's pieces drawn at full detail in one go, then each piece wanted (its column and row in
    the box) packed alone, or nothing where no water is in it. ``enc`` 8 packs depth and speed in 8 bits
    (:func:`maxtiles.pack8`); ``sent`` the wall clock when the server handed the job over, for its wait."""
    from maxtiles import pack8

    from wadi2d.products.pixels import to_host
    from wadi2d.render.view import View

    start_s = time.perf_counter()
    waited = max(time.time() - sent, 0.0) if sent is not None else 0.0
    drawn = _renderer.draw(t, View.of(extent, int(w), int(h)), field, None, aside=True)
    drew = time.perf_counter() - start_s
    values = to_host(drawn.values)
    out = []
    for col, row in offsets:
        piece = values[row * side : (row + 1) * side, col * side : (col + 1) * side]
        if not np.isfinite(piece).any():
            out.append(b"")
        else:
            out.append(pack8(piece) if enc == 8 else pack(piece, field))
    packed = time.perf_counter() - start_s - drew
    return out, {
        "X-Frame": str(drawn.frame), "X-Detail": drawn.detail, "X-Pixel-M": f"{drawn.pixel_m:g}",
        "X-Pending": str(drawn.pending), "X-Draw-Ms": f"{drew * 1000:.1f}", "X-Pack-Ms": f"{packed * 1000:.1f}",
        "X-Queue-Ms": f"{waited * 1000:.1f}", "X-Enc": str(enc),
    }  # fmt: skip


def point(t: float, x: float, y: float) -> dict:
    return _renderer.point(t, x, y)


def failures() -> dict:
    lattice = _renderer.lattice
    if lattice is None:
        return {"map_pixel_failed": "", "windows_failed": 0}
    return {"map_pixel_failed": lattice.failed, "windows_failed": len(lattice.window_failed)}
