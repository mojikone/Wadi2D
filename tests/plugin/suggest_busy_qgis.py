# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""On QGIS's own Python: Suggest breaklines shows it is busy beside its button, and its outcome there (his note of
2026-11-17: the message sat only in the Run section). Started by ``test_suggest_busy_qgis.py``; prints
``SUGGEST BUSY PASSED`` as its last line."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugin"))

from qgis.core import QgsApplication  # noqa: E402

app = QgsApplication([], True)
app.initQgis()

from qgis.PyQt.QtWidgets import QPushButton  # noqa: E402
from wadi2d_qgis.action_bar import BUSY_SUFFIX, ActionBar  # noqa: E402
from wadi2d_qgis.sections.mesh import MeshSection  # noqa: E402
from wadi2d_qgis.suggest_lines import WORKING, Suggester  # noqa: E402


class Panel:
    def __init__(self) -> None:
        self.said: list[tuple[str, str]] = []

    def say(self, text: str, kind: str) -> None:
        self.said.append((text, kind))


class Dock:
    def __init__(self) -> None:
        self.panel = Panel()


section = MeshSection()
section.show()
assert section.suggest_busy.isHidden() and section.suggest_words.isHidden(), "nothing beside the button at rest"
dock = Dock()
suggester = Suggester(dock, section)
suggester._busy(True, WORKING)
assert not section.suggest_busy.isHidden(), "the bar shows while it works"
assert not section.suggest_button.isEnabled(), "the button waits while it works"
assert section.suggest_words.text() == WORKING and not section.suggest_words.isHidden()
assert section.suggest_busy.maximum() == 0, "a moving bar until the engine gives its first percentage"
assert section.suggest_button.text().endswith(BUSY_SUFFIX), "the button says it is busy"
section.suggest_busy.step({"ev": "progress", "task": "suggest", "stage": "Tracing the streams", "pct": 35.4})
assert section.suggest_busy.maximum() == 100 and section.suggest_busy.value() == 35, "the bar fills with the percentage"
assert section.suggest_busy.text().startswith("Tracing the streams"), section.suggest_busy.text()
suggester._done(1, "", "")
assert section.suggest_busy.isHidden() and section.suggest_button.isEnabled(), "the bar goes and the button returns"
assert section.suggest_words.text() and not section.suggest_words.isHidden(), "the outcome stays beside the button"
assert dock.panel.said and dock.panel.said[-1][1] == "bad", "the Run section still says it too"
assert section.suggest_button.text() == "Suggest breaklines", "the button's own words come back"
alone = Suggester(dock)  # a suggester with no section still works, as before
alone._busy(True, WORKING)
# Build mesh's bar, and one bar shared by three buttons (Complete upstream, Trim, Align): the pressed one waits
assert section.preview_busy.isHidden()
section.preview_busy.begin()
assert not section.preview_button.isEnabled() and not section.preview_busy.isHidden()
section.preview_busy.end()
assert section.preview_button.isEnabled() and section.preview_button.text() == "Build mesh"
first, second = QPushButton("Complete upstream"), QPushButton("Trim to the catchments")
shared = ActionBar(first)
shared.begin(button=second)
assert second.text() == "Trim to the catchments" + BUSY_SUFFIX and first.text() == "Complete upstream"
shared.step({"stage": "Flow directions over the window", "pct": 25})
shared.end()
assert second.text() == "Trim to the catchments" and second.isEnabled()
print("SUGGEST BUSY PASSED")
