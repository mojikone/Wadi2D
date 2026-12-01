# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Where the dock's model is kept, and how it comes back (W99).

- **With the QGIS project**, as one text entry of the project's own properties. In the project and not in a file
  beside it, because a layer choice is a layer id, which means something only inside that project; because it is saved
  and renamed with the project in one go, so the two cannot part; and because an unsaved project has no place for a
  file beside it. The copies anyone can read without QGIS are the next two.
- **In every run folder**, ``model.wadi2d.json`` beside ``job.json``, written when Run is pressed: Open a run refills
  the dock from it. A run from before W99 has only its job: :mod:`job_reader` takes what the job can tell.
- **As scenarios**, named copies in ``scenarios/`` inside the output folder; since W111 a scenario file is offered
  as a model ("Add as model"), and the Models bar makes new models.

Since W111 the entry is the **project index** (:mod:`project_index`): every model of the project with its document and
its runs, one of them in the dock; the Models bar picks, makes, copies, renames and deletes them, and a plain-text copy
of the index is written beside the ``.qgz`` every time the project is saved.

The entry is kept up to date by a timer that compares the dock with what was last written: every widget of every
section would otherwise need its own change signal wired, and a new widget would be forgotten. A change marks the
project as modified, so QGIS asks to save on closing, as it does for a moved layer.
"""

from __future__ import annotations

import configparser
import contextlib
import traceback
from pathlib import Path

from qgis.core import Qgis, QgsMessageLog, QgsProject
from qgis.PyQt.QtCore import QObject, QTimer

from . import model_doc, project_index, run_folders
from .layer_groups import find_model, model_name, model_title, set_naming
from .portable import read_job
from .widget_state import NOTE

ENTRY_SCOPE = "Wadi2D"
LOG_TAG = "Wadi2D"
ENTRY_KEY = "model"
KEEP_MS = 2000
"""How often the dock is compared with the project's copy."""
RESTORED = "The model was restored from the QGIS project."
NOT_RESTORED = "Could not be restored:"
ADDED = "On the way:"
NO_FOLDER = "Choose the output folder in Run first: scenarios are kept inside it."
NO_NAME = "Give the scenario a name."
NO_RUN = "There is no run in this folder: it holds neither a saved model nor a job."
PICKED = "Model {name} is in the dock."
NEW_FOLDER = "Its runs go to {folder}."
NO_NEW_FOLDER = "Choose its output folder in Run: the project is not saved, so it has no runs folder yet."
DELETED = "Model {name} left the project's list; its run folders and its layer group are kept as they were."
RENAMED = "Model {old} is now {new}; its runs and its output folder stay where they are."
OFFER = "Scenario files of this model's folder can join the project as models: Add as model, in the Model box."
BUSY = "A run is going: switch, make or delete models when it ends, so its results land in the model that ran it."
COPY_FAILED = "The project's readable copy of its models could not be written: {problem}"
NO_IMPORT_FOLDER = (
    "Choose the output folder in Run first: the job's lines and polygons are written there, beside the model."
)


def project_folder() -> str:
    """The folder of the saved QGIS project, the root of every relative path (W111); empty when it is not saved."""
    return QgsProject.instance().absolutePath()


def plugin_version() -> str:
    parser = configparser.ConfigParser()
    try:
        parser.read(Path(__file__).with_name("metadata.txt"), encoding="utf-8")
        return parser.get("general", "version", fallback="")
    except (configparser.Error, OSError):
        return ""


def outcome(first: str, words: list[str]) -> str:
    """What was done, what was added to the project on the way, and what could not be restored."""
    news = [text[len(NOTE) :] for text in words if text.startswith(NOTE)]
    lost = [text for text in words if not text.startswith(NOTE)]
    parts = [first]
    if news:
        parts.append(f"{ADDED} {'; '.join(text.rstrip('.') for text in news)}.")
    if lost:
        parts.append(f"{NOT_RESTORED} {'; '.join(text.rstrip('.') for text in lost)}.")
    return " ".join(parts)


def labelled(section, words: list[str]) -> list[str]:
    """A section's words with its heading; news keeps its mark and needs no heading."""
    return [text if text.startswith(NOTE) else f"{section.heading}, {text}" for text in words]


class ModelLinks(QObject):
    """The dock's model in and out of the project, a run folder and the scenarios."""

    def __init__(self, dock) -> None:
        super().__init__(dock)
        self.dock = dock
        self.bar = dock.model_bar
        self.models = dock.models_bar
        self.index: dict | None = None
        self.ready = False
        self._applying = False
        self._last = ""
        self._pristine: dict | None = None
        self._said: set[str] = set()
        self._version = plugin_version()
        self._timer = QTimer(self)
        self._timer.setInterval(KEEP_MS)
        self._timer.timeout.connect(self.keep)
        project = QgsProject.instance()
        project.readProject.connect(self._project_read)
        project.cleared.connect(self._project_cleared)
        project.writeProject.connect(self._project_writing)
        self.bar.open_run_button.clicked.connect(lambda: self.open_run(self.bar.run_folder.filePath()))
        self.bar.save_button.clicked.connect(lambda: self.save_scenario(self.bar.scenario_name.text()))
        self.bar.import_button.clicked.connect(self._choose_job)
        self.comparison = None
        """The last comparison of an imported job with the dock's: (words, what differs by section) (W101)."""
        self.bar.open_button.clicked.connect(lambda: self.add_scenario(self.bar.scenarios.currentData()))
        dock.panel.folder.fileChanged.connect(self.list_scenarios)
        dock.panel.folder.fileChanged.connect(lambda *_: self.publish())
        m = self.models
        m.pick.activated.connect(lambda number: self.pick(m.pick.itemData(number)))
        m.new_button.clicked.connect(lambda: self.new_model(m.name.text()))
        m.duplicate_button.clicked.connect(lambda: self.duplicate(m.name.text()))
        m.rename_button.clicked.connect(lambda: self.rename(m.name.text()))
        m.delete_button.clicked.connect(lambda: self.delete())

    # The document

    def collect(self) -> dict:
        sections = {section.key: section.state() for section in self.dock.sections}
        return model_doc.new_doc(sections, self._version, **self.dock.model_parts())

    def apply(self, doc: dict, add_missing: bool = False) -> list[str]:
        """Fill the dock from a document; what could not be restored, section by section."""
        words = [
            f"{NOTE}{text}" for text in doc.get(model_doc.MIGRATED, [])
        ]  # what an older format's way up changed
        self._applying = True
        try:
            self.dock.set_model_parts(doc)
            for section in self.dock.sections:
                state = doc["sections"].get(section.key)
                if state is None:
                    continue
                try:
                    words += labelled(section, section.restore(state, add_missing))
                except (KeyError, TypeError, ValueError, AttributeError) as problem:  # a file edited by hand
                    words.append(f"{section.heading}, its saved state could not be read ({problem})")
        finally:
            self._applying = False
        self.dock.model_applied()
        return words

    # The QGIS project

    def start(self) -> None:
        """The engine has answered and every section holds its defaults: from now on the model is kept."""
        self._pristine = {**self.collect(), **self.dock.fresh_parts()}
        self.ready = True
        self.restore_from_project()
        self.list_scenarios()
        self._timer.start()

    def restore_from_project(self) -> None:
        text, found = QgsProject.instance().readEntry(ENTRY_SCOPE, ENTRY_KEY, "")
        if not found or not text:  # no saved model: the DEM of a run in the project, never a run's raster (W101)
            self.dock.terrain.choose_default_dem()
            self.fill_default_folder()  # beside the project, never another project's folder (2026-12-01)
            self.index = project_index.new_index(self.collect())
            self._last = self._mark()
            self.publish()
            return
        try:
            index, old = project_index.loads(text, project_folder())
        except ValueError as problem:
            self.bar.say(str(problem))
            self.index = project_index.new_index(self.collect())
            self.publish()
            return
        self.index = index
        words = self.apply(project_index.current(index)["doc"])
        project_index.keep_doc(self.index, self.collect())
        self._last = self._mark()
        self.publish()
        said = outcome(RESTORED, words) if words else ""
        if old and model_doc.list_scenarios(self.model_folder()):
            said = f"{said} {OFFER}".strip()
        self.bar.say(said)

    def keep(self, force: bool = False) -> None:
        """Write the index into the project when it differs from what was last written there; ``force`` writes it
        anyway (the project is being saved, so a format-8 entry becomes an index on disk)."""
        if not self.ready or self._applying or self.index is None:
            return
        try:
            doc = self.collect()
        except Exception:  # keeping the model must never stop the dock, nor say so every two seconds
            self._log_once("The model could not be read from the dock, so the project's copy is not kept")
            return
        before = project_index.current(self.index)["name"]
        project_index.keep_doc(self.index, doc)
        mark = self._mark()
        if mark != self._last or force:
            root = project_folder()
            QgsProject.instance().writeEntry(ENTRY_SCOPE, ENTRY_KEY, project_index.dumps(self.index, root, root))
            self._last = mark
        if project_index.current(self.index)["name"] != before:
            self.publish()

    def _mark(self) -> str:
        """What was written: the index, and the folder its paths are relative to, so a Save As elsewhere rewrites it."""
        return f"{project_folder()}|{project_index.fingerprint(self.index) if self.index else ''}"

    def _project_read(self, *_) -> None:
        if self.ready:
            self.restore_from_project()

    def reset(self) -> None:
        """The dock as it stood when the engine first answered: every section at its defaults."""
        if self.ready and self._pristine is not None:
            self.apply(self._pristine)

    def fill_default_folder(self) -> None:
        """His layout (2026-12-01): an empty output folder, or one still at a default, becomes this project's
        ``runs/<type>/<model>``; a folder he chose is left as it is (:mod:`run_folders`)."""
        root = project_folder()
        if not root:
            return
        current = self.dock.panel.folder.filePath()
        shown = project_index.current(self.index) if self.index else None
        name = project_index.shown_name(shown) if shown else project_index.FIRST
        types = getattr(self.dock, "types", None)  # made after this, and a folder may change before it is
        wanted = run_folders.follows(current, root, types.kind if types else None, name)
        if wanted != current:
            self.dock.panel.folder.setFilePath(wanted)

    def _project_cleared(self) -> None:
        """A new project, or the moment before another is read: the dock goes back to its defaults."""
        if self.ready:
            self.reset()
            self.index = project_index.new_index(self.collect())
            self._last = self._mark()
            self.publish()
            self.bar.say("")

    def _project_writing(self, *_) -> None:
        self.fill_default_folder()  # a project saved for the first time now has a folder for its runs
        self.keep(force=True)
        self.write_copy()

    def write_copy(self) -> Path | None:
        """The index as plain text beside the ``.qgz`` (his decision 1 of 2026-11-24): the models readable, comparable
        in git and recoverable without QGIS. A copy that cannot be written is said, and saves the project all the same."""
        name = QgsProject.instance().fileName()
        if not name or self.index is None:
            return None
        path = project_index.copy_path(name)
        try:
            root = project_folder()
            path.write_text(project_index.dumps(self.index, root, root), encoding="utf-8")
        except OSError as problem:
            self.models.say(COPY_FAILED.format(problem=problem))
            return None
        return path

    # The models of the project (W111)

    def publish(self) -> None:
        """The Models bar, the layer groups' names and the next run's target, from the index."""
        if self.index is None:
            return
        self.models.show_models(project_index.names(self.index), self.index["current"])
        shown = project_index.current(self.index)
        runs = {run: m["name"] for m in self.index["models"] if m.get("named") for run in m["runs"]}
        set_naming(shown["name"] if shown.get("named") else None, runs)
        folder = self.model_folder()
        if folder:
            from .protocol import next_run_dir

            target = str(next_run_dir(folder))
        else:
            target = ""
        self.models.show_target(target, model_title(model_name(folder)))

    def model_names(self) -> list[str]:
        return project_index.names(self.index) if self.index else []

    def current_name(self) -> str:
        return self.index["current"] if self.index else ""

    def pick(self, name: str | None) -> list[str]:
        """The model ``name`` into the dock; the one shown is kept first. Its layer group opens."""
        if not self.ready or self.index is None or not name or name == self.index["current"]:
            return []
        if self._busy():
            self.models.show_models(project_index.names(self.index), self.index["current"])
            return []
        target = project_index.find(self.index, name)
        if target is None:
            return []
        self.keep()
        self.reset()
        words = self.apply(target["doc"], add_missing=True)
        self.index["current"] = name
        project_index.keep_doc(self.index, self.collect())
        self.keep(force=True)
        self.publish()
        group = find_model(model_name(self.model_folder()))
        if group is not None:
            group.setExpanded(True)
        self.models.say(outcome(PICKED.format(name=name), words))
        self.list_scenarios()
        return words

    def _added(self, doc: dict, name: str, folder_words: str = "") -> str:
        model = project_index.add(self.index, doc, name or f"Model {len(self.index['models']) + 1}")
        self.pick(model["name"])
        if folder_words:
            self.models.say(f"{self.models.message.text()} {folder_words}".strip())
        return model["name"]

    def new_model(self, name: str = "") -> str | None:
        """A model with every section at its defaults, its runs in a folder of its own under the project's runs."""
        if not self.ready or self.index is None or self._pristine is None or self._busy():
            return None
        self.keep()
        wanted = project_index.unique(self.index, name or f"Model {len(self.index['models']) + 1}")
        folder = run_folders.default_folder(project_folder(), None, wanted)  # runs/<model> until a type is chosen
        doc = project_index.with_folder(self._pristine, folder)
        return self._added(doc, wanted, NEW_FOLDER.format(folder=folder) if folder else NO_NEW_FOLDER)

    def duplicate(self, name: str = "") -> str | None:
        """A copy of the model shown, its runs in a folder of its own beside the original's."""
        if not self.ready or self.index is None or self._busy():
            return None
        self.keep()
        shown = project_index.current(self.index)
        wanted = project_index.unique(self.index, name or f"{project_index.shown_name(shown)} copy")
        held = project_index.folder_of(shown["doc"])
        folder = run_folders.default_folder(project_folder(), shown["doc"].get("model_type"), wanted)
        if not folder and held:  # an unsaved project: beside the original's, as before
            folder = str(Path(held).with_name(model_doc.safe_name(wanted)))
        doc = project_index.with_folder(shown["doc"], folder)
        return self._added(doc, wanted, NEW_FOLDER.format(folder=folder) if folder else NO_NEW_FOLDER)

    def rename(self, name: str) -> str | None:
        if not self.ready or self.index is None:
            return None
        old_group = model_name(self.model_folder())
        old = self.index["current"]
        try:
            new = project_index.rename(self.index, old, name)
        except ValueError as problem:
            self.models.say(str(problem))
            return None
        group = find_model(old_group)
        if group is not None:
            from .layer_groups import KEY

            group.setName(model_title(new))
            group.setCustomProperty(KEY, new)
            for child in group.children():  # its Inputs carry the model's key too
                if child.customProperty(KEY) == old_group:
                    child.setCustomProperty(KEY, new)
        self.keep(force=True)
        self.publish()
        self.models.say(RENAMED.format(old=old, new=new))
        return new

    def delete(self) -> str | None:
        """The model shown leaves the list; the first other one comes into the dock. Nothing on disk is touched."""
        if not self.ready or self.index is None or self._busy():
            return None
        gone = self.index["current"]
        try:
            project_index.remove(self.index, gone)
        except ValueError as problem:
            self.models.say(str(problem))
            return None
        self.reset()
        words = self.apply(project_index.current(self.index)["doc"], add_missing=True)
        project_index.keep_doc(self.index, self.collect())
        self.keep(force=True)
        self.publish()
        self.models.say(f"{DELETED.format(name=gone)} {outcome(PICKED.format(name=self.index['current']), words)}")
        return gone

    def add_scenario(self, path: str | None) -> str | None:
        """A scenario file of the model's folder joins the project as a model of its own name (his decision 2)."""
        return self.add_document(path, Path(path).name[: -len(model_doc.SCENARIO_SUFFIX)] if path else "")

    def add_document(self, path: str | Path | None, name: str = "", runs: list[str] | None = None) -> str | None:
        """Any model document (a scenario, a run's ``model.wadi2d.json``) joins the project as a named model, with
        ``runs`` as its runs, and comes into the dock."""
        if not self.ready or self.index is None or not path or self._busy():
            return None
        try:
            doc = model_doc.read_doc(path)
        except (OSError, ValueError) as problem:
            self.bar.say(str(problem))
            return None
        self.keep()
        model = project_index.add(self.index, doc, name or Path(path).parent.name, [str(run) for run in runs or []])
        self.pick(model["name"])
        return model["name"]

    def _busy(self) -> bool:
        """A run going in the dock: the model in it stays until the run ends (its results go to its group)."""
        if getattr(self.dock, "run", None) is not None:
            self.models.say(BUSY)
            return True
        return False

    def register_run(self, run_folder: Path | str) -> None:
        """A run pressed: its folder joins the runs of the model in the dock."""
        if self.index is None:
            return
        project_index.add_run(self.index, self.index["current"], run_folder)
        self.keep(force=True)
        self.publish()

    def index_runs(self) -> list[tuple[str, Path, bool]]:
        return project_index.all_runs(self.index, project_folder()) if self.index else []

    # A run folder

    def write_run_copy(self, run_folder: Path | str) -> None:
        """The model that made a run, into its folder. A copy that cannot be made or written stops no run."""
        try:
            model_doc.write_doc(Path(run_folder) / model_doc.MODEL_FILE, self.collect(), project_folder())
        except OSError:
            pass
        except Exception:
            self._log_once(f"The model of the run in {run_folder} could not be saved beside its job")

    def _log_once(self, words: str) -> None:
        """A fault of the saved model, into the Wadi2D log with its traceback, once for each kind."""
        if words not in self._said:
            self._said.add(words)
            QgsMessageLog.logMessage(f"{words}: {traceback.format_exc()}", LOG_TAG, Qgis.Warning)

    def open_run(self, folder: str) -> None:
        """Refill the dock from a finished run: its saved model, or what its job can tell."""
        if not self.ready:
            return
        root = Path(folder) if folder else None
        if root is None or not root.is_dir():
            self.bar.say(NO_RUN)
            return
        from .job_import import find_job

        saved, job = root / model_doc.MODEL_FILE, find_job(root)  # job.json, else the engine's config.resolved.json (W101)
        if saved.is_file():
            try:
                doc = model_doc.read_doc(saved)
            except (OSError, ValueError) as problem:
                self.bar.say(str(problem))
                return
            self.reset()
            words = self.apply(doc, add_missing=True)
            self.bar.say(outcome(f"The model of run {root.name} is in the dock.", words))
        elif job is not None:
            from .job_reader import refill

            try:
                original = read_job(job)  # its relative paths from its own folder (W111)
                words = refill(self, original, root)
            except (OSError, ValueError) as problem:
                self.bar.say(f"The job of run {root.name} could not be read: {problem}")
                return
            first = f"Run {root.name} has no saved model: the dock holds what its {job.name} tells."
            self.bar.say(outcome(first, words))
            self._said_first = self.bar.message.text()
            self.compare_job(original)
        else:
            self.bar.say(NO_RUN)
            return
        self.keep()
        self.dock.show_run(str(root))

    # A job the dock did not write (W101)

    def _choose_job(self) -> None:
        from qgis.PyQt.QtWidgets import QFileDialog

        path, _filter = QFileDialog.getOpenFileName(self.bar, "A job to import", self.model_folder(), "Jobs (*.json)")
        if path:
            self.import_job(path)

    def import_job(self, path: str) -> list[str]:
        """Fill the dock from a job file anywhere: its inline lines and polygons go into a GeoPackage in the output
        folder, beside the model, and the output folder stays the model's. The comparison follows."""
        from .job_reader import refill

        folder = self.model_folder()
        if not self.ready or not path:
            return []
        if not folder:
            self.bar.say(NO_IMPORT_FOLDER)
            return []
        try:
            original = read_job(path)
            words = refill(self, original, Path(path).parent, folder)
        except (OSError, ValueError) as problem:
            self.bar.say(f"The job could not be read: {problem}")
            return []
        self.dock.panel.folder.setFilePath(folder)  # the model's folder, not the folder the job came from
        self.bar.say(outcome(f"The job {Path(path).name} is in the dock.", words))
        self.keep()
        self._said_first = self.bar.message.text()
        self.compare_job(original)
        return words

    def compare_job(self, original: dict) -> None:
        """The job the dock writes now against ``original``: what it cannot hold yet, by section, in the Model box."""
        from .job_reader import compare

        self.comparison = None
        self._compared = getattr(self, "_compared", 0) + 1
        asked = self._compared
        held = getattr(self, "_said_first", None) or self.bar.message.text()  # the import's own words, once

        def done(words: list[str], found) -> None:
            if asked != self._compared:  # a later comparison was asked for: this answer is out of date
                return
            self.comparison = (words, found)
            self.bar.say(f"{held} {' '.join(text.rstrip('.') + '.' for text in words)}".strip())

        compare(self, original, done)

    # Scenarios

    def model_folder(self) -> str:
        return self.dock.panel.folder.filePath()

    def list_scenarios(self, *_) -> None:
        self.bar.show_scenarios(model_doc.list_scenarios(self.model_folder()))

    def save_scenario(self, name: str) -> Path | None:
        if not self.ready:
            return None
        folder, name = self.model_folder(), model_doc.safe_name(name or "")
        if not folder or not name:
            self.bar.say(NO_FOLDER if not folder else NO_NAME)
            return None
        try:
            path = model_doc.write_doc(model_doc.scenario_path(folder, name), self.collect(), project_folder())
        except OSError as problem:
            self.bar.say(f"The scenario could not be written: {problem}")
            return None
        self.list_scenarios()
        self.bar.scenarios.setCurrentIndex(max(self.bar.scenarios.findText(name), 0))
        self.bar.say(f"Scenario {name} saved: {path}")
        return path

    def open_scenario(self, path: str | None) -> None:
        if not self.ready or not path:
            return
        try:
            doc = model_doc.read_doc(path)
        except (OSError, ValueError) as problem:
            self.bar.say(str(problem))
            return
        self.reset()
        words = self.apply(doc, add_missing=True)
        name = Path(path).name[: -len(model_doc.SCENARIO_SUFFIX)]
        self.bar.say(outcome(f"Scenario {name} is in the dock.", words))
        self.keep()

    def release(self) -> None:
        """QGIS is closing or the plugin is being reloaded: no more reading of widgets that are going away."""
        self._timer.stop()
        self.ready = False
        project = QgsProject.instance()
        for signal, slot in (
            (project.readProject, self._project_read),
            (project.cleared, self._project_cleared),
            (project.writeProject, self._project_writing),
        ):
            with contextlib.suppress(TypeError, RuntimeError):
                signal.disconnect(slot)
