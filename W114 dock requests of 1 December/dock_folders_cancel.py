"""W114 through the real dock (his requests of 2026-12-01), on Bidah in a throwaway project folder:
- a saved project with no model: its runs go beside it, runs/<model>, then runs/<type>/<model> once a type is chosen;
- a folder he types stays when the type changes; emptied, the default comes back;
- the cell size sits in Mesh, not Terrain;
- Build mesh with no rain set builds the cells (the Storm section is not finished);
- Suggest breaklines: the button gives its place to the bar; a click on the bar cancels; the words are one line
  with Details, the whole text in the log.

Run: powershell -File tests/dock/run_check.ps1 "W114 dock requests of 1 December/dock_folders_cancel.py" <throwaway folder> -Name w114
"""

import os
import shutil
import time
from pathlib import Path

PROJECT = Path(os.environ.get("W114_PROJECT", r"C:\w114_dock\Folders test"))


def scenario(h):
    from qgis.core import QgsProject
    from qgis.PyQt.QtCore import QPoint, Qt
    from qgis.PyQt.QtTest import QTest

    h.VENV = Path(r"D:\Mojtaba\Renardet\Wadi2D\.venv\Scripts\python.exe")
    if PROJECT.exists():
        shutil.rmtree(PROJECT)
    PROJECT.mkdir(parents=True)
    ground = h.Bidah()
    project = QgsProject.instance()
    qgz = PROJECT / "Folders test.qgz"
    h.check("project saved", project.write(str(qgz)))
    dock = yield from h.open_dock(all_sections=False)
    from wadi2d_qgis.brief import full_text

    folder = dock.panel.folder.filePath()
    h.check("a new project's runs go beside it", Path(folder) == PROJECT / "runs" / "Model 1", folder)
    dock.types.choose("2d")
    folder = dock.panel.folder.filePath()
    h.check("the type chosen gives runs/2D/<model>", Path(folder) == PROJECT / "runs" / "2D" / "Model 1", folder)
    h.check("the cell size is in Mesh", hasattr(dock.mesh, "dx") and not hasattr(dock.terrain, "dx"))
    mine = str(PROJECT / "my own runs")
    dock.panel.folder.setFilePath(mine)
    dock.types.choose("hybrid_2d")
    h.check("a folder he chose stays when the type changes", dock.panel.folder.filePath() == mine, dock.panel.folder.filePath())
    dock.panel.folder.setFilePath("")
    folder = dock.panel.folder.filePath()
    h.check("emptied, the default comes back", Path(folder) == PROJECT / "runs" / "Hybrid 2D" / "Model 1", folder)
    dock.types.choose("2d")

    # Build mesh with the Storm section not finished
    dock.terrain.dem.setLayer(ground.dem)
    dock.terrain.domain.setLayer(ground.domain)
    dock.mesh.dx.setValue(30.0)
    dock.boundaries.layer.setLayer(ground.mixed)
    h.check("Run would refuse it (no rain)", dock._checked_values(lambda *_: None) is None)
    dock.mesh.preview_button.click()
    h.check("Build mesh's button gives its place to the bar", dock.mesh.preview_button.isHidden() and dock.mesh.preview_busy.busy)
    yield lambda: not dock.mesh.preview_busy.busy
    said = full_text(dock.mesh.summary)
    h.check("Build mesh needs no rain", "cells" in said.lower() and "rain" not in said.lower(), said)
    h.check("the button comes back", not dock.mesh.preview_button.isHidden())

    # Suggest breaklines, cancelled from its bar
    dock.mesh.suggest_button.click()
    yield lambda: dock.mesh.suggest_busy.busy
    started = time.monotonic()
    yield lambda: time.monotonic() - started > 1.5 or not dock.mesh.suggest_busy.busy
    if dock.mesh.suggest_busy.busy:
        QTest.mouseClick(dock.mesh.suggest_busy, Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
        yield lambda: not dock.mesh.suggest_busy.busy
        said = full_text(dock.mesh.suggest_words)
        h.check("a click on the bar cancels Suggest", said.startswith("Cancelled"), said)
    else:
        h.check("Suggest finished before the click (no cancel to test)", False, full_text(dock.mesh.suggest_words))
    dock.mesh.suggest_button.click()
    yield lambda: dock.mesh.suggest_busy.busy
    yield lambda: not dock.mesh.suggest_busy.busy
    said, shown = full_text(dock.mesh.suggest_words), dock.mesh.suggest_words.text()
    h.check("Suggest's outcome is one line with Details", "Details" in shown and len(said) > len(shown) - 40, shown)
    h.check("the whole outcome is kept", "File" in said or ".gpkg" in said, said)
    h.check("Suggest wrote under this project", str(PROJECT) in said, said)
    h.widget_shot("mesh_section", dock.mesh)
