# Wadi2D. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The view buffer's order of work (W116)."""

from __future__ import annotations

import threading

from wadi2d.render.buffer import ViewBuffer


def _waiting(buffer: ViewBuffer, frame: int) -> threading.Thread:
    """A request waiting in full for ``frame``, as the web viewer's are."""
    thread = threading.Thread(target=buffer.take_final, args=(frame, 5.0), daemon=True)
    thread.start()
    while frame not in buffer.wanted:
        pass
    return thread


def test_a_frame_waited_for_is_drawn_before_a_focus_moved_by_later_requests() -> None:
    buffer = ViewBuffer("view", 192, float("inf"))
    first = _waiting(buffer, 60)  # the slider's frame, asked first
    buffer.aim(60)
    later = _waiting(buffer, 64)  # its neighbours asked after it move the focus away
    buffer.aim(64)
    assert buffer.next_frame() == 60
    buffer.put(60, _Drawn(), final=True)
    assert buffer.next_frame() == 64
    buffer.put(64, _Drawn(), final=True)
    first.join(1.0)
    later.join(1.0)
    assert not first.is_alive() and not later.is_alive()


def test_with_nothing_waited_for_the_focus_comes_first_then_its_neighbours_ahead_before_behind() -> None:
    buffer = ViewBuffer("view", 10, float("inf"))
    buffer.aim(4)
    assert buffer.next_frame() == 4
    buffer.put(4, _Drawn(), final=True)
    assert buffer.next_frame() == 5
    buffer.put(5, _Drawn(), final=True)
    assert buffer.next_frame() == 3


class _Drawn:
    class values:  # stands for an array: its size is all the buffer reads
        nbytes = 1
