# Wadi2D. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Every saved map of the view on screen, worked in the background and held, as a video player buffers (W115).

His word of 2026-12-02: the slider must stream as he drags it, without a delay or a blink, on QGIS's own settings
(the canvas shows a layer empty while it draws past 250 ms). Prepared frames ahead helped only forward playback; a
drag jumps to frames nobody prepared, and the cells drawn meanwhile flipped the picture to 20 m blocks and back.

Here one worker draws every frame of the view, nearest the frame last asked for first, a little ahead of it before
behind it. A request takes its own frame when it is ready within ``outputs.slider.buffer_wait_s``; otherwise the
nearest frame already drawn at the same detail, told ``pending`` so the layer asks again; never a blank and never a
coarser picture once the view holds a frame. A new view (a pan, a zoom, another field) starts a new buffer and the old
one stops after the frame in hand; the last ``VIEWS_KEPT`` views keep their frames, so going back to one (an overview
panel, a second map view, a pan back) is answered from memory and its filling resumes. The frames are held on the
host, within ``outputs.slider.buffer_mb`` across the views kept.
"""

from __future__ import annotations

import os
import threading
from dataclasses import replace

import numpy as np

FREE_SHARE = 0.25
"""The buffers take at most this share of the memory free when the slider starts (``buffer_mb`` stays the ceiling): a
PC of 16 GB with 6 GB free gives them 1.5 GB."""
HELD = np.float16
"""Frames are held at half precision: a depth of 10 m to about 1 cm, of 1 m to a millimetre, a class exactly; half the
memory. A value read under the cursor is drawn apart, at full precision."""
VIEWS_KEPT = 3
QUICK_WAIT_S = 0.4
"""The first frame of a view drawn with no more wait for its detail than a drawing had before (the cells of a run
with aligned cells, say, while its window is worked): something on screen at once, the exact frame following."""
RETRY_PAUSE_S = 0.5
"""A frame whose detail was still coming is drawn again after this, once every other frame is drawn."""


def free_bytes() -> float:
    """The memory free now, bytes; infinity when it cannot be read."""
    try:
        import psutil

        return float(psutil.virtual_memory().available)
    except ImportError:
        pass
    try:
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (name, ctypes.c_ulonglong) for name in ("total", "free", "page", "page_free", "virtual", "virtual_free", "extended")
            ]  # fmt: skip

        status = Status()
        status.length = ctypes.sizeof(Status)
        if ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(status)):
            return float(status.free)
    except (AttributeError, OSError):
        pass
    try:
        return float(os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE"))
    except (AttributeError, ValueError, OSError):
        return float("inf")


def budget_bytes(ceiling_mb: float) -> float:
    """What the buffers of all views kept may hold: the setting, or a share of the memory free, the less."""
    return min(ceiling_mb * 1024.0**2, FREE_SHARE * free_bytes())


class ViewBuffer:
    """The frames of one view and one field: drawn ones, final or not yet, and which to draw next."""

    def __init__(self, key, frames: int, budget_bytes: float) -> None:
        self.key = key
        self.frames = frames
        self.budget = budget_bytes
        self.drawn: dict = {}
        """Frame: its :class:`wadi2d.render.renderer.Drawn`, values on the host."""
        self.final: set[int] = set()
        self.focus = 0
        self.cancelled = False
        """Stopped: another view is being filled. Its frames stay, and filling resumes when it is shown again."""
        self.held = 0
        self.tries: dict[int, int] = {}
        self.wanted: dict[int, None] = {}
        """Frames a request is waiting for in full, oldest first: drawn before the focus's neighbours (W116: a web
        viewer asking for several frames at once moved the focus with each, and an early one waited 62 s)."""
        self.lock = threading.Condition()

    def cancel(self) -> None:
        with self.lock:
            self.cancelled = True
            self.lock.notify_all()

    def resume(self) -> None:
        with self.lock:
            self.cancelled = False

    def aim(self, frame: int) -> None:
        with self.lock:
            self.focus = frame
            self.lock.notify_all()

    def put(self, frame: int, drawn, final: bool) -> None:
        with self.lock:
            old = self.drawn.get(frame)
            if old is not None:
                self.held -= old.values.nbytes
            self.drawn[frame] = drawn
            self.held += drawn.values.nbytes
            if final:
                self.final.add(frame)
            self.lock.notify_all()

    def full(self) -> bool:
        return self.held >= self.budget

    def next_frame(self) -> int | None:
        """The frame to draw next: one a request is waiting for in full, oldest first; the focus; the nearest to the
        focus not drawn, ahead before behind; then one whose detail was still coming; None when every frame is final,
        or the budget is spent and the focus is drawn."""
        with self.lock:
            focus = self.focus
            # before the focus (W116: each new request moved the focus, which was drawn first, and the frame on the
            # web page's slider waited 46 s while its neighbours were asked for)
            for frame in list(self.wanted):
                if frame in self.final:
                    del self.wanted[frame]
                else:
                    return frame
            if focus not in self.final:  # the frame on screen, its detail waited for
                return focus
            missing = [n for n in range(self.frames) if n not in self.drawn]
            if missing and (not self.full() or focus in missing):
                return min(missing, key=lambda n: (2 * abs(n - focus) - (1 if n > focus else 0), n))
            waiting = [n for n in self.drawn if n not in self.final]
            if waiting:
                return min(waiting, key=lambda n: abs(n - focus))
            return None

    def take(self, frame: int, timeout: float):
        """Frame ``frame`` if it is drawn within ``timeout`` s, else None."""
        with self.lock:
            self.lock.wait_for(lambda: frame in self.drawn or self.cancelled, timeout=timeout)
            return self.drawn.get(frame)

    def take_final(self, frame: int, timeout: float | None):
        """Frame ``frame`` once drawn with its detail, within ``timeout`` s (None: however long), else None; while
        it waits, it is drawn before any frame merely near the focus."""
        with self.lock:
            if frame not in self.final:
                self.wanted[frame] = None
                self.lock.notify_all()
            self.lock.wait_for(lambda: frame in self.final or self.cancelled, timeout=timeout)
            return self.drawn.get(frame) if frame in self.final else None

    def nearest(self, frame: int):
        """The drawn frame nearest ``frame``, a final one before one whose detail was still coming; None when none."""
        with self.lock:
            if not self.drawn:
                return None
            best = min(self.drawn, key=lambda n: (n not in self.final, abs(n - frame), n > frame))
            return self.drawn[best]


def fill(renderer, buffer: ViewBuffer, view, field: str) -> None:
    """The worker: the frames of ``buffer`` drawn by ``renderer`` until it is cancelled or done."""
    source = renderer.source
    while not buffer.cancelled:
        frame = buffer.next_frame()
        if frame is None:
            return
        buffer.tries[frame] = buffer.tries.get(frame, 0) + 1
        if buffer.tries[frame] > 2:  # its detail did not come in a full wait: not again at once
            with buffer.lock:
                buffer.lock.wait_for(lambda: buffer.cancelled, timeout=RETRY_PAUSE_S)
            if buffer.cancelled:
                return
        quick = not buffer.drawn  # the first frame of the view: at once, as the drawing did before
        t = float(source.times[frame])
        try:
            drawn = renderer.locked_draw(t, view, field, QUICK_WAIT_S if quick else None)
        except Exception:  # the request that asked for it meets the same fault and says it
            return
        values = drawn.values
        if not isinstance(values, np.ndarray):
            from wadi2d.products.pixels import to_host

            values = to_host(values)
        buffer.put(frame, replace(drawn, values=np.ascontiguousarray(values, HELD)), drawn.pending == 0)


__all__ = ["ViewBuffer", "fill"]
