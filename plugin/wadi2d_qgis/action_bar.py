# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""A long action's button turns into its progress bar, and a click on the bar cancels it (his word of 2026-12-01; the
bar itself since 2026-11-17, W109).

Suggest breaklines, Complete upstream, Trim, Align, Generate basin and Build mesh take seconds to minutes on Block 2.
While one works its button is hidden and the bar stands in its place: it moves while the engine starts, then fills with
the percentage and names the stage the engine reports (``wadi2d.engine.steps``). A click on the bar cancels: ignored in
the first second (a double click that started it must not stop it), asked first once it has run a minute (minutes of
work are not thrown away by a stray click). The engine and every process it started are ended.
"""

from __future__ import annotations

import time

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QMessageBox, QProgressBar

from .progress import bar_text

STARTING = "Starting the engine"
CANCEL_HINT = "click to cancel"
CANCELLING = "Cancelling..."
HEIGHT = 22
GRACE_S = 1.0
"""A click this soon after the start is the second half of the click that started it."""
ASK_AFTER_S = 60.0
"""A click after this long asks before throwing the work away."""


def click_means(elapsed_s: float) -> str:
    """What a click on the bar does after ``elapsed_s``: "ignore", "cancel" or "ask"."""
    if elapsed_s < GRACE_S:
        return "ignore"
    return "ask" if elapsed_s >= ASK_AFTER_S else "cancel"


class ActionBar(QProgressBar):
    """The bar of one button: hidden at rest; :meth:`begin`, :meth:`watch` the query, :meth:`step` per event,
    :meth:`end`. ``stands_in`` is what the bar replaces while busy: the button, or the row of buttons it shares."""

    def __init__(self, button, parent=None, stands_in=None) -> None:
        super().__init__(parent)
        self.button = button
        self.stands_in = stands_in
        self._query = None
        self._started = 0.0
        self.setMinimumHeight(HEIGHT)
        self.setMaximumHeight(HEIGHT)
        self.setTextVisible(True)
        self.setAlignment(Qt.AlignCenter)
        self.setCursor(Qt.PointingHandCursor)
        self.hide()

    @property
    def busy(self) -> bool:
        return not self.isHidden()

    def _hidden(self):
        return self.stands_in if self.stands_in is not None else self.button

    def begin(self, words: str = STARTING, button=None) -> None:
        """The button gives its place to a moving bar until the engine says how far it is. ``button``: one of several
        sharing the bar (Complete upstream, Trim and Align), the one pressed."""
        if button is not None:
            self.button = button
        self._started = time.monotonic()
        self._query = None
        self.setRange(0, 0)
        self._words(words)
        self.setToolTip(f"{self.button.text()}: click the bar to cancel")
        self._hidden().hide()
        self.show()

    def watch(self, query) -> None:
        """The engine query a click cancels (anything with ``cancel()``)."""
        self._query = query

    def step(self, event: dict) -> None:
        if self.format() == CANCELLING:
            return
        pct, text = bar_text(event)
        if self.maximum() != 100:
            self.setRange(0, 100)
        self.setValue(pct)
        self._words(text)

    def _words(self, text: str) -> None:
        self.setFormat(f"{text} - {CANCEL_HINT}" if text else CANCEL_HINT)

    def mousePressEvent(self, event) -> None:  # Qt's name
        event.accept()
        if not self.busy or self._query is None or self.format() == CANCELLING:
            return
        elapsed = time.monotonic() - self._started
        what = click_means(elapsed)
        if what == "ignore":
            return
        if what == "ask":
            asked = QMessageBox.question(
                self, "Wadi2D", f"Cancel {self.button.text()}? It has been working for {elapsed / 60:.0f} min.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )  # fmt: skip
            if asked != QMessageBox.Yes or not self.busy:
                return
        self.cancel()

    def cancel(self) -> None:
        if self._query is None:
            return
        self.setFormat(CANCELLING)
        self._query.cancel()

    def end(self) -> None:
        self.hide()
        self._query = None
        self.setRange(0, 100)
        self.setValue(0)
        self._hidden().show()
        self.button.setEnabled(True)


__all__ = ["CANCELLING", "STARTING", "ActionBar", "click_means"]
