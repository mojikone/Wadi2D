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

from qgis.PyQt.QtCore import QPoint, Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from qgis.PyQt.QtWidgets import QHBoxLayout, QPushButton, QWidget  # noqa: E402
from wadi2d_qgis import action_bar  # noqa: E402
from wadi2d_qgis.action_bar import CANCELLING, ActionBar, click_means  # noqa: E402
from wadi2d_qgis.brief import full_text  # noqa: E402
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


class Query:
    """Stands for an EngineQuery: counts the cancels."""

    def __init__(self) -> None:
        self.cancels = 0

    def cancel(self) -> None:
        self.cancels += 1


section = MeshSection()
section.show()
assert section.suggest_busy.isHidden() and section.suggest_words.isHidden(), "nothing beside the button at rest"
dock = Dock()
suggester = Suggester(dock, section)
suggester._busy(True, WORKING)
assert not section.suggest_busy.isHidden(), "the bar shows while it works"
assert section.suggest_button.isHidden(), "the button gives its place to the bar (his word of 2026-12-01)"
assert full_text(section.suggest_words) == WORKING and not section.suggest_words.isHidden()
assert section.suggest_busy.maximum() == 0, "a moving bar until the engine gives its first percentage"
assert section.suggest_busy.format().endswith("click to cancel"), section.suggest_busy.format()
section.suggest_busy.step({"ev": "progress", "task": "suggest", "stage": "Tracing the streams", "pct": 35.4})
assert section.suggest_busy.maximum() == 100 and section.suggest_busy.value() == 35, "the bar fills with the percentage"
assert section.suggest_busy.text().startswith("Tracing the streams"), section.suggest_busy.text()

# A click cancels: ignored in the first second, asked after a minute, at once between
query = Query()
section.suggest_busy.watch(query)
assert [click_means(s) for s in (0.3, 5.0, 75.0)] == ["ignore", "cancel", "ask"]
QTest.mouseClick(section.suggest_busy, Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
assert query.cancels == 0, "the click that started it does not stop it"
section.suggest_busy._started -= 5.0
QTest.mouseClick(section.suggest_busy, Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
assert query.cancels == 1 and section.suggest_busy.format() == CANCELLING, "a click on the bar cancels"
QTest.mouseClick(section.suggest_busy, Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
assert query.cancels == 1, "once"
section.suggest_busy.step({"stage": "Late news", "pct": 50})
assert section.suggest_busy.format() == CANCELLING, "the engine's last words do not hide that it is cancelling"

asked = []
action_bar.QMessageBox.question = staticmethod(lambda *a, **k: asked.append(a[2]) or action_bar.QMessageBox.No)
long = ActionBar(QPushButton("Generate basin"))
long.begin()
long.watch(query)
long._started -= 90.0
QTest.mouseClick(long, Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
assert asked and "Generate basin" in asked[0] and query.cancels == 1, "after a minute it asks; No keeps it going"
long.end()

suggester._done(-2, "", "")  # what the engine query reports once cancelled
assert section.suggest_busy.isHidden() and not section.suggest_button.isHidden(), "the bar goes and the button returns"
assert full_text(section.suggest_words).startswith("Cancelled."), full_text(section.suggest_words)
assert dock.panel.said and dock.panel.said[-1][1] == "bad", "the Run section still says it too"
assert section.suggest_button.text() == "Suggest breaklines" and section.suggest_button.isEnabled()

# One line beside the button, the whole message in the log with a Details link
suggester._busy(False, "Suggested 12 bank lines along 3 thalwegs. Banks: ground 2 m over the bed. File: C:/x.gpkg")
assert full_text(section.suggest_words).endswith("File: C:/x.gpkg"), "nothing is lost"
assert "Details" in section.suggest_words.text() and "File:" not in section.suggest_words.text(), section.suggest_words.text()
alone = Suggester(dock)  # a suggester with no section still works, as before
alone._busy(True, WORKING)

# Build mesh's bar, and one bar standing in for a row of three buttons (Complete upstream, Trim, Align)
assert section.preview_busy.isHidden()
section.preview_busy.begin()
assert section.preview_button.isHidden() and not section.preview_busy.isHidden()
section.preview_busy.end()
assert not section.preview_button.isHidden() and section.preview_button.text() == "Build mesh"
row = QWidget()
first, second = QPushButton("Complete upstream"), QPushButton("Trim to the catchments")
line = QHBoxLayout(row)
line.addWidget(first)
line.addWidget(second)
row.show()
shared = ActionBar(first, stands_in=row)
shared.begin(button=second)
assert row.isHidden() and "Trim to the catchments" in shared.toolTip()
shared.step({"stage": "Flow directions over the window", "pct": 25})
shared.end()
assert not row.isHidden() and second.isEnabled() and second.text() == "Trim to the catchments"
print("SUGGEST BUSY PASSED")
