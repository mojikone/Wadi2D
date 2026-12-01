# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Where a model's runs go by default (his layout of 2026-12-01): beside the QGIS project, a folder per model type and
in it a folder per model, its runs numbered beside it as they always were (``protocol.next_run_dir``)::

    <project folder>/runs/2D/Model 1         the first run
    <project folder>/runs/2D/Model 1_2       the next one, never over the first
    <project folder>/runs/Hybrid Lumped/Faydh 10 m

Never another project's folder: until W111 the dock opened every project on the last folder any project used. A folder
the user chose stays his; only an empty one, or one still at a default, follows the project, the type and the name.
Plain Python, no Qt.
"""

from __future__ import annotations

import os
from pathlib import Path

from .model_doc import safe_name
from .model_types import TYPES

RUNS_DIR = "runs"


def default_folder(project_dir: str, kind: str | None, name: str) -> str:
    """The model's default output folder; empty while the project is not saved (it has no folder yet)."""
    if not project_dir:
        return ""
    parts = [RUNS_DIR] + ([TYPES[kind].title] if kind in TYPES else []) + [safe_name(name) or "Model"]
    return str(Path(project_dir, *parts))


def _same(a: str, b: str) -> bool:
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def is_default(folder: str, project_dir: str, name: str) -> bool:
    """Whether ``folder`` is still a default of this model under any type (so it may follow the type chosen)."""
    if not folder or not project_dir:
        return False
    return any(_same(folder, default_folder(project_dir, kind, name)) for kind in (None, *TYPES))


def follows(folder: str, project_dir: str, kind: str | None, name: str) -> str:
    """The folder the dock should hold now: the default when the folder is empty or a default, else the folder."""
    wanted = default_folder(project_dir, kind, name)
    if wanted and (not folder or is_default(folder, project_dir, name)):
        return wanted
    return folder


__all__ = ["RUNS_DIR", "default_folder", "follows", "is_default"]
