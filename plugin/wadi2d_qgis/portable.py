# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Paths written relative to the project folder, so a project moved or sent with its runs still opens (W111). No Qt.

The rule, one for the job and the model documents:

- **Written**: a path to a file or folder under the project folder is written relative to the folder of the file
  that holds it (``job.json``'s run folder, the ``.qgz``'s folder, a scenario's folder), with a leading ``./`` or
  ``../`` and forward slashes, as QGIS writes its own. A path outside the project folder stays absolute and is listed
  as not portable. With no project folder (an unsaved project), or a holder outside it, every path stays absolute.
- **Read**: a text that begins ``./`` or ``../`` is a path relative to the folder of the file it came from.

What is a path is told by the text, not by a list of fields: on writing, an absolute path on a drive (under the
project folder, whether it is there yet or not; listed as outside only when it is there); on reading, the ``./`` and
``../`` mark. A layer's source keeps what follows its
file (``|layername=...``). Interface: :func:`to_portable`, :func:`to_absolute`, :func:`read_job`, :func:`under`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

HERE, UP = "./", "../"
SOURCE_PARTS = "|"
"""What separates a layer's file from the layer inside it in a QGIS source."""


def _norm(path: str | Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def under(path: str | Path, root: str | Path | None) -> bool:
    """``path`` is ``root`` or lies inside it, by Windows' rules (no case, either slash)."""
    if not root:
        return False
    inner, outer = _norm(path), _norm(root)
    return inner == outer or inner.startswith(outer.rstrip(os.sep) + os.sep)


def is_relative(value: object) -> bool:
    return isinstance(value, str) and value.replace("\\", "/").startswith((HERE, UP))


def _split(text: str) -> tuple[str, str]:
    head, bar, rest = text.partition(SOURCE_PARTS)
    return head, f"{bar}{rest}"


def _absolute_path(text: str) -> bool:
    """An absolute path on a drive or a share; a DSS pathname (``/A/B/...``) is not one."""
    if not text or len(text) > 1024 or "\n" in text:
        return False
    path = Path(text)
    return path.is_absolute() and bool(path.drive or text.startswith(("\\\\", "//")))


def _there(text: str) -> bool:
    """The file or folder is there, or the folder that will hold it."""
    try:
        return Path(text).exists() or Path(text).parent.is_dir()
    except OSError:
        return False


def relative_text(path: str | Path, folder: str | Path) -> str | None:
    """``path`` relative to ``folder``, marked; None on another drive."""
    try:
        text = Path(os.path.relpath(path, folder)).as_posix()
    except ValueError:
        return None
    return _marked(text)


def _marked(text: str) -> str:
    """A relative path with its mark: ``.`` and ``..`` end in a slash, a path not going up begins ``./``."""
    if text in (".", ".."):
        return f"{text}/"
    return text if text.startswith(UP) else f"{HERE}{text}"


def to_portable(data, base: str | Path, root: str | Path | None):
    """``data`` with every path under ``root`` relative to ``base``; and the paths left absolute because they lie
    outside ``root`` (each once). ``base`` outside ``root``, or no ``root``: nothing changes, and nothing is listed."""
    outside: list[str] = []
    if not root or not under(base, root):
        return data, outside

    def walk(value):
        if isinstance(value, dict):
            return {key: walk(item) for key, item in value.items()}
        if isinstance(value, list):
            return [walk(item) for item in value]
        if isinstance(value, tuple):
            return [walk(item) for item in value]
        if not isinstance(value, str):
            return value
        head, rest = _split(value)
        if not _absolute_path(head):
            return value
        if under(head, root):  # a folder a run will make is a path too: the output folder before the first run
            text = relative_text(head, base)
            if text is not None:
                return f"{text}{rest}"
        if _there(head) and head not in outside:
            outside.append(head)
        return value

    return walk(data), outside


def absolute_text(text: str, base: str | Path) -> str:
    head, rest = _split(text)
    return f"{Path(os.path.normpath(Path(base) / head)).as_posix()}{rest}"


def to_absolute(data, base: str | Path):
    """``data`` with every ``./`` and ``../`` path made absolute from ``base``; the rest as it was."""
    if isinstance(data, dict):
        return {key: to_absolute(item, base) for key, item in data.items()}
    if isinstance(data, list):
        return [to_absolute(item, base) for item in data]
    return absolute_text(data, base) if is_relative(data) else data


def read_job(path: str | Path) -> dict:
    """A job file, a run's ``job.json`` or ``config.resolved.json``, with its relative paths taken from its folder."""
    source = Path(path)
    return to_absolute(json.loads(source.read_text(encoding="utf-8")), source.parent)


def outside_words(paths: list[str], what: str = "These inputs") -> str:
    """The note on paths outside the project folder: written absolute, so the project does not carry them."""
    if not paths:
        return ""
    shown = "; ".join(paths[:6]) + (f"; and {len(paths) - 6} more" if len(paths) > 6 else "")
    return f"{what} lie outside the project folder and stay absolute, not portable with the project: {shown}."
