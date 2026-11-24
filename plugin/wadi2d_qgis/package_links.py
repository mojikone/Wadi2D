# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Package project in the dock (W111 phase 3): the box in the Model section, its clicks, the zip made in the
background. The rules are :mod:`package`'s.

Package lists the paths outside the project folder first. With some listed, Copy them in copies them into the
project's ``external`` folder and points the project's layers and the dock's file fields at the copies; the button
then packages without them. A project that is not saved, or holds changes not saved, is refused: the zip takes the
``.qgz`` as it is on disk.
"""

from __future__ import annotations

import os
from pathlib import Path

from qgis.core import QgsApplication, QgsProject, QgsTask
from qgis.gui import QgsFileWidget
from qgis.PyQt.QtCore import QObject, Qt, QTimer
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from . import package
from .model_store import project_folder
from .protocol import PROGRESS_FILE

PACKAGE = "Package project"
WITHOUT = "Package without them"
NOT_SAVED = "Save the project first: the package takes the .qgz as it is on disk."
UNSAVED = "The project holds changes not saved: save it first, as the package takes the .qgz as it is on disk."
OUTSIDE = (
    "{count} outside the project folder and would not travel in the zip: {shown}. Copy them in to put copies "
    "in the project's external folder and point the project at them, or package without them."
)
COPIED = (
    "{count} copied into {folder}; the project's layers and the dock now name the copies. Runs made before keep the "
    "old paths in their own files. Save the project, then package it."
)
PLANNED = "Packaging {files} files, {size:.1f} MB..."
DONE = "Packaged {files} files, {size:.1f} MB, into {zip}."
STOPPED = "The packaging was stopped; no zip was left."
RESULTS_TIP = "A run's results.h5 holds every saved map and series: the large part (11 GB on Block 2's 2D run)"


class PackageBox(QGroupBox):
    def __init__(self) -> None:
        super().__init__(PACKAGE)
        column = QVBoxLayout(self)
        column.addWidget(QLabel("Runs to put in the zip, with their rasters:"))
        self.runs = QListWidget()
        self.runs.setMaximumHeight(110)
        column.addWidget(self.runs)
        self.with_results = QCheckBox("With each run's results.h5 (large)")
        self.with_results.setToolTip(RESULTS_TIP)
        column.addWidget(self.with_results)
        self.target = QgsFileWidget()
        self.target.setStorageMode(QgsFileWidget.SaveFile)
        self.target.setFilter("Zip (*.zip)")
        self.target.setDialogTitle("The package")
        row = QHBoxLayout()
        row.addWidget(QLabel("Zip"))
        row.addWidget(self.target, 1)
        column.addLayout(row)
        buttons = QHBoxLayout()
        self.copy_button = QPushButton("Copy them in")
        self.copy_button.setEnabled(False)
        self.package_button = QPushButton(PACKAGE)
        buttons.addStretch(1)
        buttons.addWidget(self.copy_button)
        buttons.addWidget(self.package_button)
        column.addLayout(buttons)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextInteractionFlags(Qt.TextSelectableByMouse)
        column.addWidget(self.message)


def _file(source: str) -> str:
    return os.path.normcase(os.path.normpath(source.split("|")[0])) if source else ""


class PackageLinks(QObject):
    def __init__(self, dock) -> None:
        super().__init__(dock)
        self.dock = dock
        self.box = dock.model_bar.package
        self.outside: list[str] = []
        self.copied: set[str] = set()
        """Paths copied in already: a run made before still names them in its own job, and is not asked about again."""
        self.confirmed: list[str] | None = None
        self.task: QgsTask | None = None
        self.result: dict | None = None
        self.planned = (0, 0)
        self._done = [0, 0]
        self._timer = QTimer(self)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self._poll)
        self.box.package_button.clicked.connect(self.package)
        self.box.copy_button.clicked.connect(self.copy_in)
        dock.model_bar.collapsedStateChanged.connect(lambda collapsed: None if collapsed else self.list_runs())

    def say(self, text: str) -> None:
        self.box.message.setText(text)
        if text:
            self.dock.model_bar.setCollapsed(False)

    def list_runs(self) -> None:
        """The runs of every model, ticked when inside the project folder; then every other run folder found under the
        project folder, "not in a model" and not ticked: a run nobody chose does not go in unseen."""
        held = {self.box.runs.item(i).data(Qt.UserRole): self.box.runs.item(i).checkState() for i in range(self.box.runs.count())}
        self.box.runs.clear()
        root = project_folder()
        known = set()
        for model, run, portable in self.dock.model.index_runs():
            if not (run / PROGRESS_FILE).is_file():
                continue
            self._item(f"{model} / {run.name}" + ("" if portable else " (outside the project folder)"), run, held, portable)
            known.add(_file(str(run)))
        for run in package.find_runs(root) if root else []:
            if _file(str(run)) not in known:
                self._item(f"{Path(run).relative_to(root).as_posix()} (not in a model)", run, held, False)
        self._default_target(root)

    def _item(self, label: str, run: Path, held: dict, ticked: bool) -> None:
        item = QListWidgetItem(label)
        item.setData(Qt.UserRole, str(run))
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
        item.setCheckState(held.get(str(run), Qt.Checked if ticked else Qt.Unchecked))
        self.box.runs.addItem(item)

    def _default_target(self, root: str) -> None:
        if root and not self.box.target.filePath():
            name = Path(QgsProject.instance().fileName()).stem or Path(root).name
            self.box.target.setFilePath(str(Path(root).parent / f"{name}.zip"))

    def _runs(self) -> tuple[list[Path], list[Path]]:
        chosen, dropped = [], []
        for i in range(self.box.runs.count()):
            item = self.box.runs.item(i)
            (chosen if item.checkState() == Qt.Checked else dropped).append(Path(item.data(Qt.UserRole)))
        return chosen, dropped

    def package(self) -> None:
        """List the paths outside first; package once they are copied in or the list is seen."""
        project, root = QgsProject.instance(), project_folder()
        if not root:
            self.say(NOT_SAVED)
            return
        self.dock.model.keep()
        if project.isDirty():
            self.say(UNSAVED)
            return
        self.list_runs()
        chosen, dropped = self._runs()
        docs = [model["doc"] for model in self.dock.model.index["models"]]
        self.outside = [path for path in package.outside_paths(docs, chosen, root) if path not in self.copied]
        if self.outside and self.confirmed != self.outside:
            shown = "; ".join(self.outside[:6]) + (f"; and {len(self.outside) - 6} more" if len(self.outside) > 6 else "")
            count = "1 path lies" if len(self.outside) == 1 else f"{len(self.outside)} paths lie"
            self.say(OUTSIDE.format(count=count, shown=shown))
            self.box.copy_button.setEnabled(True)
            self.box.package_button.setText(WITHOUT)
            self.confirmed = list(self.outside)
            return
        target = self.box.target.filePath()
        if not target:
            self.say("Choose where the zip goes.")
            return
        if package.under(target, root) and not Path(target).suffix:
            self.say("The zip is a file, not a folder.")
            return
        files = package.plan(root, dropped, self.box.with_results.isChecked(), target)
        self.planned = (len(files), package.size_of(files))
        self._start(root, dropped, self.box.with_results.isChecked(), target)

    def _start(self, root: str, dropped: list[Path], with_results: bool, target: str) -> None:
        self.result = None
        self._done = [0, 0]
        links = self

        def work(task):
            def told(done: int, total: int) -> bool:
                links._done = [done, total]
                task.setProgress(100.0 * done / max(total, 1))
                return not task.isCanceled()

            links.result = package.build(root, dropped, with_results, target, told)
            return True

        self.task = QgsTask.fromFunction(PACKAGE, work)
        self.box.package_button.setEnabled(False)
        self.say(PLANNED.format(files=self.planned[0], size=self.planned[1] / 1e6))
        QgsApplication.taskManager().addTask(self.task)
        self._timer.start()

    def _poll(self) -> None:
        if self.result is None:
            done, total = self._done
            if total:
                self.say(f"Packaging: {done} of {total} files, {self.planned[1] / 1e6:.1f} MB in all...")
            if self.task is not None and self.task.status() in (QgsTask.Terminated,):
                self._finish()
            return
        self._finish()

    def _finish(self) -> None:
        self._timer.stop()
        self.box.package_button.setEnabled(True)
        self.box.package_button.setText(PACKAGE)
        self.box.copy_button.setEnabled(False)
        self.confirmed = None
        found = self.result
        self.task = None
        if found is None or found.get("stopped"):
            self.say(STOPPED)
            return
        self.say(DONE.format(files=found["files"], size=found["bytes"] / 1e6, zip=found["zip"]))

    def busy(self) -> bool:
        return self.task is not None

    def copy_in(self) -> dict[str, str]:
        """The listed paths copied into the project; every layer and file field naming one points at its copy."""
        root = project_folder()
        if not root or not self.outside:
            return {}
        moved = package.copy_in(self.outside, root)
        self.copied |= set(moved)
        by_file = {_file(old): new for old, new in moved.items()}
        for layer in QgsProject.instance().mapLayers().values():
            source = layer.source()
            new = by_file.get(_file(source))
            if new is not None:
                _head, bar, rest = source.partition("|")
                layer.setDataSource(f"{Path(new).as_posix()}{bar}{rest}", layer.name(), layer.providerType())
        from .widget_state import inputs

        for section in self.dock.sections:
            for _path, widget in inputs(section, getattr(section, "state_skip", ())):
                if isinstance(widget, QgsFileWidget) and by_file.get(_file(widget.filePath())):
                    widget.setFilePath(by_file[_file(widget.filePath())])
        self.dock.model.keep()
        QgsProject.instance().setDirty(True)
        self.box.copy_button.setEnabled(False)
        self.box.package_button.setText(PACKAGE)
        self.confirmed = None
        self.say(COPIED.format(count=len(moved), folder=Path(root) / package.EXTERNAL))
        return moved
