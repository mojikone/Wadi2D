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

from maxtiles import pack

_renderer = None


def start(run: str, backend: str = "auto") -> dict:
    """Open the run and its renderer in this process; what the server needs to know of it."""
    global _renderer
    from wadi2d.render.renderer import FrameRenderer
    from wadi2d.render.run_source import open_run

    source = open_run(Path(run))
    _renderer = FrameRenderer(source, backend)
    lattice, store = _renderer.lattice, _renderer.store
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


def point(t: float, x: float, y: float) -> dict:
    return _renderer.point(t, x, y)


def failures() -> dict:
    lattice = _renderer.lattice
    if lattice is None:
        return {"map_pixel_failed": "", "windows_failed": 0}
    return {"map_pixel_failed": lattice.failed, "windows_failed": len(lattice.window_failed)}
