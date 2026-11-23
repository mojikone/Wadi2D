# Wadi2D. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Progress of the dock's long actions, as JSON lines on stdout (W109).

``wadi2d breaklines``, ``domain``, ``basin`` and ``mesh`` take minutes on Block 2, and the dock showed only "working"
(his note of 2026-11-17). Each command turns this on with :func:`to_stdout`; the library calls :func:`stage` where a
stage begins and :func:`part` inside a loop that knows its count. Off, which it is for every library caller and test,
both do nothing. A line reads ``{"ev": "progress", "task": ..., "stage": ..., "pct": ...}``; the plugin parses each as
it arrives, and the command's own last event (``breaklines``, ``domain`` ...) is still the one its parser looks for.
"""

from __future__ import annotations

import json
import sys
import time

EVENT = "progress"
EVERY_S = 0.25
"""Within a stage, a line at most this often, so a loop over thousands of streams does not flood the pipe."""

_task: str | None = None
_last = {"stage": None, "pct": -1.0, "t": 0.0}


def to_stdout(task: str) -> None:
    """Report the stages of ``task`` from now on (a command does this once, before its work)."""
    global _task
    _task = task
    _last.update(stage=None, pct=-1.0, t=0.0)


def off() -> None:
    global _task
    _task = None


def stage(words: str, pct: float) -> None:
    """A stage begins at ``pct`` per cent of the whole action."""
    _emit(words, pct, force=True)


def part(done: int, count: int, words: str, lo: float, hi: float) -> None:
    """``done`` of ``count`` items of a stage running from ``lo`` to ``hi`` per cent."""
    if count <= 0:
        return
    _emit(words, lo + (hi - lo) * min(max(done / count, 0.0), 1.0), force=False)


def _emit(words: str, pct: float, force: bool) -> None:
    if _task is None:
        return
    now = time.monotonic()
    pct = float(min(max(pct, 0.0), 100.0))
    if not force and words == _last["stage"] and (now - _last["t"] < EVERY_S or pct - _last["pct"] < 1.0):
        return
    _last.update(stage=words, pct=pct, t=now)
    print(json.dumps({"ev": EVENT, "task": _task, "stage": words, "pct": round(pct, 1)}), flush=True)
    sys.stdout.flush()


__all__ = ["EVENT", "off", "part", "stage", "to_stdout"]
