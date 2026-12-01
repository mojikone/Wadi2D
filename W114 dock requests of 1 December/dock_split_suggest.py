"""W114 through the real dock: Find streams, Suggest banks and Find crests each on its own, every file under the
project's inputs folder (his requests of 2026-12-01), on Bidah in a throwaway project folder.

Run: powershell -File tests/dock/run_check.ps1 "W114 dock requests of 1 December/dock_split_suggest.py" <throwaway folder> -Name w114s
"""

import os
import shutil
from pathlib import Path

PROJECT = Path(os.environ.get("W114_PROJECT", r"C:\w114_dock\Split test"))


def scenario(h):
    from qgis.core import QgsProject

    h.VENV = Path(r"D:\Mojtaba\Renardet\Wadi2D\.venv\Scripts\python.exe")
    if PROJECT.exists():
        shutil.rmtree(PROJECT)
    PROJECT.mkdir(parents=True)
    ground = h.Bidah()
    project = QgsProject.instance()
    h.check("project saved", project.write(str(PROJECT / "Split test.qgz")))
    dock = yield from h.open_dock(all_sections=False)
    dock.types.choose("2d")
    from wadi2d_qgis.brief import full_text
    from wadi2d_qgis.layer_groups import STRUCTURES, input_group, model_name

    dock.terrain.dem.setLayer(ground.dem)
    dock.terrain.domain.setLayer(ground.domain)
    mesh = dock.mesh
    inputs = PROJECT / "inputs"

    mesh.streams_button.click()
    yield lambda: mesh.suggest_busy.busy
    yield lambda: not mesh.suggest_busy.busy
    said = full_text(mesh.suggest_words)
    h.check("Find streams says what it found", said.startswith("Found ") and "streams" in said, said)
    h.check("streams under inputs/streams", (inputs / "streams" / "streams_1" / "suggested_breaklines.gpkg").is_file(), said)
    thalwegs = mesh.banks_from.currentLayer()
    h.check("the banks follow the streams found", thalwegs is not None and "Thalwegs" in thalwegs.name())
    h.check("the aligned mesh takes them", mesh.corridor_layer.currentLayer() is thalwegs)
    names = [ly.name() for ly in project.mapLayers().values()]
    h.check("no banks or crests made", not any(n.startswith(("Suggested", "Crests")) for n in names), names)

    mesh.banks_button.click()
    yield lambda: mesh.suggest_busy.busy
    yield lambda: not mesh.suggest_busy.busy
    said = full_text(mesh.suggest_words)
    h.check("Suggest banks along the streams found", said.startswith("Suggested ") and "bank lines" in said, said)
    h.check("banks under inputs/banks", (inputs / "banks" / "banks_1" / "suggested_breaklines.gpkg").is_file())
    h.check("the streams layer is still there", project.mapLayer(thalwegs.id()) is not None)

    s = dock.structures
    s.crests_button.click()
    yield lambda: s.crests_busy.busy
    yield lambda: not s.crests_busy.busy
    said = full_text(s.crests_words)
    h.check("Find crests in Structures", said.startswith("Found ") and "crests" in said, said)
    h.check("crests under inputs/crests", (inputs / "crests" / "crests_1" / "suggested_breaklines.gpkg").is_file())
    group = input_group(model_name(dock.panel.folder.filePath()), STRUCTURES)
    in_structures = [node.name() for node in group.findLayers()]
    h.check("the crests sit in the model's Structures group", any(n.startswith("Crests found") for n in in_structures), in_structures)
    h.check("streams and banks still there", project.mapLayer(thalwegs.id()) is not None
            and any(ly.name().startswith("Suggested banks") for ly in project.mapLayers().values()))
    h.check("nothing written beside the run folder", not any(Path(dock.panel.folder.filePath()).parent.glob("*_breaklines*")))
    h.widget_shot("mesh_buttons", mesh.lines_box)
