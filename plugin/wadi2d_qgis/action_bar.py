# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""A progress bar beside a long action's own button (his word of 2026-11-17, W109).

Suggest breaklines, Complete upstream, Trim, Align, Generate basin and Build mesh take seconds to minutes on Block 2,
and the dock said "working" only in the Run section's message line, far from the button, so he saw "nothing happened".
The bar sits under the button: it moves while the engine starts, then fills with the percentage and names the stage the
engine reports (``wadi2d.engine.steps``); the button says it is busy and waits. The Run section's message stays.
"""

from __future__ import annotations

from qgis.PyQt.QtWidgets import QProgressBar

from .progress import bar_text

BUSY_SUFFIX = ": working..."
STARTING = "Starting the engine"
HEIGHT = 18


class ActionBar(QProgressBar):
    """The bar of one button: hidden at rest; :meth:`begin`, :meth:`step` for each event, :meth:`end`."""

    def __init__(self, button, parent=None) -> None:
        super().__init__(parent)
        self.button = button
        self._label = button.text()
        self.setMaximumHeight(HEIGHT)
        self.setTextVisible(True)
        self.hide()

    @property
    def busy(self) -> bool:
        return not self.isHidden()

    def begin(self, words: str = STARTING, button=None) -> None:
        """A moving bar until the engine says how far it is; the button waits and says so. ``button``: one of several
        sharing the bar (Complete upstream, Trim and Align), the one pressed."""
        if button is not None and button is not self.button:
            self.button = button
            self._label = button.text()
        self._label = self.button.text() if not self.button.text().endswith(BUSY_SUFFIX) else self._label
        self.setRange(0, 0)
        self.setFormat(words)
        self.show()
        self.button.setEnabled(False)
        self.button.setText(self._label + BUSY_SUFFIX)

    def step(self, event: dict) -> None:
        pct, text = bar_text(event)
        if self.maximum() != 100:
            self.setRange(0, 100)
        self.setValue(pct)
        self.setFormat(text)

    def end(self) -> None:
        self.hide()
        self.setRange(0, 100)
        self.setValue(0)
        self.button.setText(self._label)
        self.button.setEnabled(True)


__all__ = ["BUSY_SUFFIX", "STARTING", "ActionBar"]
