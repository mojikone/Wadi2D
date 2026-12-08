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


def start(run: str, backend: str = "auto") -> dict:
    """Open the run and its renderer in this process; what the server needs to know of it."""
    global _renderer
    from wadi2d.render import lattice_window
    from wadi2d.render.renderer import FrameRenderer
    from wadi2d.render.run_source import open_run

    lattice_window.WINDOWS_KEPT = WINDOWS_KEPT
    source = open_run(Path(run))
    _renderer = FrameRenderer(source, backend)
    lattice, store = _renderer.lattice, _renderer.store
    if lattice is not None:  # its tables read and its aligned cells laid out before the server says ready, so the
        lattice.pool.submit(lambda: None).result()  # first visitor's first area waits only for its own cells (W116)
    pixel = lattice.map_pixel if lattice is not None else (store.pixel if store is not None else source.dx)
    return {"backend": _renderer.backend, "map_pixel": pixel}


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
