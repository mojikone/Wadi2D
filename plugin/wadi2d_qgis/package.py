# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Package project (W111 phase 3): the project folder in one zip for someone else, who unzips it, opens the ``.qgz`` and
finds every model and run in the dock. No Qt here; :mod:`package_links` asks and shows.

What goes in, his decision 4 of 2026-11-24: the ``.qgz``, its readable copy, its inputs and model documents, and the
chosen runs with their rasters; a run's ``results.h5`` (the large part, 11 GB on Block 2's 2D run) only on a tick. Left
out always: the engine's caches (``wadi2d_cache``, rebuilt on the first run), checkpoints, runs not chosen, and the
zip itself. Paths outside the project folder cannot travel in it: :func:`outside_paths` lists them first, and
:func:`copy_in` copies them into ``external/`` inside the folder.
"""

from __future__ import annotations

import os
import shutil
import zipfile
from collections.abc import Callable
from pathlib import Path

from .portable import to_portable, under

CACHE_DIR = "wadi2d_cache"
"""The dock's cache beside the runs: rebuilt by the first run on the other PC."""
RUN_CACHE = "cache"
"""The engine's own cache inside a run folder, when a job names none."""
PROGRESS = "progress.jsonl"
RESULTS = "results.h5"
CHECKPOINT = "checkpoint.h5"
EXTERNAL = "external"
"""Where :func:`copy_in` puts the files that lay outside the project folder."""
JOB_FILES = ("job.json", "config.resolved.json")


def _norm(path: Path | str) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def outside_paths(documents: list, runs: list[Path], root: Path | str) -> list[str]:
    """Every file or folder the models and the chosen runs' jobs name outside ``root``, each once, in order."""
    found: list[str] = []
    for doc in documents:
        found += [path for path in to_portable(doc, root, root)[1] if path not in found]
    from .portable import read_job

    for run in runs:
        for name in JOB_FILES:
            if (Path(run) / name).is_file():
                try:
                    job = read_job(Path(run) / name)
                except (OSError, ValueError):
                    continue
                found += [path for path in to_portable(job, run, root)[1] if path not in found]
    return [path for path in found if not _in_cache(path)]


def _in_cache(path: str) -> bool:
    return any(part.lower() == CACHE_DIR for part in Path(path).parts)


def _a_cache(folder: Path, name: str) -> bool:
    return name.lower() == CACHE_DIR or (name.lower() == RUN_CACHE and (folder / PROGRESS).is_file())


def _skipped(path: Path, root: Path, dropped: set[str], with_results: bool, out: Path) -> bool:
    if _norm(path) == _norm(out) or _norm(path) == _norm(Path(out).with_name(f"{Path(out).name}.part")):
        return True
    if any(_norm(parent) in dropped for parent in path.parents):
        return True
    if path.name == CHECKPOINT:
        return True
    return path.name == RESULTS and not with_results


def find_runs(root: Path | str) -> list[Path]:
    """Every run folder under the project folder (a folder holding ``progress.jsonl``), caches aside, by path: a
    project of format 8 registers none, and its runs must be listed all the same, not zipped unseen."""
    found = []
    for folder, subfolders, names in os.walk(root):
        here = Path(folder)
        subfolders[:] = sorted(name for name in subfolders if not _a_cache(here, name))
        if PROGRESS in names:
            found.append(here)
    return sorted(found)


def size_of(files: list[Path]) -> int:
    return sum(path.stat().st_size for path in files)


def plan(root: Path | str, dropped: list[Path], with_results: bool, out: Path | str) -> list[Path]:
    """The files that go into the zip, by path, in a stable order."""
    base, target = Path(root), Path(out)
    gone = {_norm(run) for run in dropped}
    files = []
    for folder, subfolders, names in os.walk(base):
        here = Path(folder)
        subfolders[:] = sorted(
            name for name in subfolders if not _a_cache(here, name) and _norm(here / name) not in gone
        )
        files += [here / name for name in sorted(names) if not _skipped(here / name, base, gone, with_results, target)]
    return files


def build(
    root: Path | str, dropped: list[Path], with_results: bool, out: Path | str,
    progress: Callable[[int, int], bool] | None = None,
) -> dict:  # fmt: skip
    """The zip; ``progress(done, total)`` is told after each file and stops the packaging when it returns False.
    Returns what went in: files, bytes, and whether it was stopped."""
    files = plan(root, dropped, with_results, out)
    base = Path(root)
    total = len(files)
    size = 0
    target = Path(out)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f"{target.name}.part")
    with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        for number, path in enumerate(files, 1):
            arcname = Path(base.name) / path.relative_to(base)
            stored = path.suffix.lower() in (".tif", ".h5", ".gpkg", ".zip", ".nc", ".dss")  # already compressed or big
            z.write(path, arcname.as_posix(), zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED)
            size += path.stat().st_size
            if progress is not None and progress(number, total) is False:
                z.close()
                partial.unlink(missing_ok=True)
                return {"files": number, "bytes": size, "stopped": True, "zip": ""}
    partial.replace(target)
    return {"files": total, "bytes": size, "stopped": False, "zip": str(target)}


def copy_in(paths: list[str], root: Path | str) -> dict[str, str]:
    """Each path outside the project copied into ``external/`` inside it, a file with its side files (``dem.tif`` with
    ``dem.tif.aux.xml``, a shapefile's parts); ``{old: new}``. A name already taken by another file gets a number."""
    folder = Path(root) / EXTERNAL
    folder.mkdir(parents=True, exist_ok=True)
    moved: dict[str, str] = {}
    for text in paths:
        source = Path(text)
        if not source.exists() or under(source, root):
            continue
        target = folder / source.name
        number = 2
        while target.exists():
            target = folder / f"{source.stem}_{number}{source.suffix}"
            number += 1
        if source.is_dir():
            shutil.copytree(source, target)
        else:
            shutil.copy2(source, target)
            for side in source.parent.glob(f"{source.stem}.*"):
                if side != source and side.is_file():
                    shutil.copy2(side, target.with_name(target.stem + side.name[len(source.stem):]))
        moved[text] = str(target)
    return moved
