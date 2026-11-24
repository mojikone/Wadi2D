# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The project index: every model of a QGIS project and its runs, the way a HEC-RAS ``.prj`` lists its plans (W111).
No Qt here; :mod:`model_store` keeps it in the project and on disk.

The index is kept as the project's ``Wadi2D/model`` entry, where format 8 kept one model, and copied as plain text
beside the ``.qgz`` (``<project>.wadi2d.json``) every time the project is saved. Each model holds its name, its model
type, its output folder, its runs (folders) and its whole model document (:mod:`model_doc`); one of them is the
model in the dock. Paths in it follow :mod:`portable`: relative to the ``.qgz``'s folder when under it.

A model is *named* once a user gave it a name (New, Duplicate, Rename, Add as model). An unnamed model, the one a
project of format 8 or a new project starts with, is shown under its output folder's name and its layer group follows
that folder as it always did; a named one keeps its name, and so does its layer group, whatever its folder says.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from . import model_doc
from .portable import to_absolute, to_portable, under

FORMAT = "wadi2d-project"
VERSION = 1
COPY_SUFFIX = ".wadi2d.json"
"""The readable copy beside the ``.qgz``: ``Block 2.qgz`` keeps ``Block 2.wadi2d.json``."""
FIRST = "Model 1"
NO_FOLDER_NAME = "Model"


def folder_of(doc: dict) -> str:
    """The output folder a model document holds (the Run section's)."""
    return ((doc.get("sections") or {}).get("run") or {}).get("widgets", {}).get("folder") or ""


def with_folder(doc: dict, folder: str) -> dict:
    out = copy.deepcopy(doc)
    out.setdefault("sections", {}).setdefault("run", {}).setdefault("widgets", {})["folder"] = folder
    return out


def shown_name(model: dict) -> str:
    """A named model's name; an unnamed one's output folder by name, as its layer group has always been named."""
    if model.get("named"):
        return model["name"]
    return Path(folder_of(model["doc"])).name or model.get("name") or FIRST


def entry(doc: dict, name: str = "", named: bool = False, runs: list[str] | None = None) -> dict:
    return {"name": name, "named": named, "model_type": doc.get("model_type"), "folder": folder_of(doc),
            "runs": list(runs or []), "doc": doc}  # fmt: skip


def new_index(doc: dict) -> dict:
    """An index of one unnamed model: a new project, or a project of format 8 (its one model, named after its folder)."""
    model = entry(doc)
    model["name"] = shown_name(model)
    return {"format": FORMAT, "version": VERSION, "current": model["name"], "models": [model]}


def is_index(data: object) -> bool:
    return isinstance(data, dict) and data.get("format") == FORMAT and isinstance(data.get("models"), list)


def loads(text: str, base: Path | str) -> tuple[dict, bool]:
    """The index in an entry's text, its paths taken from ``base``; and whether it came from format 8 (one model).
    ``ValueError`` says why it cannot be read."""
    try:
        data = json.loads(text)
    except ValueError as problem:
        raise ValueError(f"The project's Wadi2D entry cannot be read: {problem}") from None
    if not is_index(data):
        return new_index(model_doc.loads_from(text, base)), True
    if not isinstance(data.get("version"), int) or data["version"] > VERSION:
        raise ValueError(
            f"This project was saved by a newer Wadi2D (project format {data.get('version')}); this plugin reads "
            f"format {VERSION}. Update the plugin to open it."
        )
    models = []
    for model in data["models"]:
        doc = model_doc.loads(json.dumps(model["doc"]))  # each document brought up to this plugin's format
        held = to_absolute({**model, "doc": doc}, base)
        held["model_type"] = held["doc"].get("model_type")
        held["folder"] = folder_of(held["doc"])
        models.append(held)
    if not models:
        raise ValueError("The project's Wadi2D entry lists no model.")
    out = {**data, "models": models}
    if out.get("current") not in names(out):
        out["current"] = models[0]["name"]
    return out, False


def dumps(index: dict, base: Path | str, root: Path | str | None) -> str:
    """The index as text, its paths under ``root`` relative to ``base``."""
    return json.dumps(to_portable(index, base, root)[0], indent=1)


def fingerprint(index: dict) -> str:
    """What two indexes share when they hold the same models: the documents by their own fingerprint, not the stamp."""
    models = [{**{k: v for k, v in m.items() if k != "doc"}, "doc": model_doc.fingerprint(m["doc"])} for m in index["models"]]
    return json.dumps({"current": index["current"], "models": models}, sort_keys=True, default=str)


def names(index: dict) -> list[str]:
    return [model["name"] for model in index["models"]]


def find(index: dict, name: str) -> dict | None:
    return next((model for model in index["models"] if model["name"] == name), None)


def current(index: dict) -> dict:
    return find(index, index["current"]) or index["models"][0]


def unique(index: dict, wanted: str) -> str:
    """``wanted``, or ``wanted 2``, ``wanted 3``... when a model has it already."""
    wanted = wanted.strip() or FIRST
    taken = {name.lower() for name in names(index)}
    if wanted.lower() not in taken:
        return wanted
    number = 2
    while f"{wanted} {number}".lower() in taken:
        number += 1
    return f"{wanted} {number}"


def keep_doc(index: dict, doc: dict) -> None:
    """The dock's document into the current model; an unnamed model's name follows its folder."""
    model = current(index)
    model.update(doc=doc, model_type=doc.get("model_type"), folder=folder_of(doc))
    if not model.get("named"):
        name = shown_name(model)
        if name != model["name"] and name.lower() not in {n.lower() for n in names(index) if n != model["name"]}:
            model["name"] = index["current"] = name


def fix_names(index: dict) -> None:
    """Every model named as it is shown: from the second model on, a name no longer follows a folder."""
    for model in index["models"]:
        model["named"] = True


def add(index: dict, doc: dict, name: str, runs: list[str] | None = None) -> dict:
    fix_names(index)
    model = entry(doc, unique(index, name), True, runs)
    index["models"].append(model)
    return model


def add_run(index: dict, name: str, run: Path | str) -> None:
    model = find(index, name)
    if model is None:
        return
    text = str(Path(run))
    if all(Path(held) != Path(text) for held in model["runs"]):
        model["runs"].append(text)


def rename(index: dict, old: str, new: str) -> str:
    model = find(index, old)
    if model is None:
        raise ValueError(f"There is no model {old}.")
    new = new.strip()
    if not new:
        raise ValueError("Give the model a name.")
    if new.lower() != old.lower() and new.lower() in {n.lower() for n in names(index)}:
        raise ValueError(f"A model is named {new} already.")
    model.update(name=new, named=True)
    if index["current"] == old:
        index["current"] = new
    return new


def remove(index: dict, name: str) -> None:
    if len(index["models"]) < 2:
        raise ValueError("A project keeps at least one model: make another before deleting this one.")
    index["models"] = [model for model in index["models"] if model["name"] != name]
    if index["current"] == name:
        index["current"] = index["models"][0]["name"]


def all_runs(index: dict, root: Path | str | None) -> list[tuple[str, Path, bool]]:
    """``(model, run folder, portable)`` of every run of every model, by model; portable is false for a run outside
    the project folder (allowed, his decision of 2026-11-24, and flagged)."""
    out = []
    for model in index["models"]:
        for run in model["runs"]:
            out.append((model["name"], Path(run), under(run, root)))
    return out


def copy_path(project_file: Path | str) -> Path:
    """The readable copy of a project: beside it, ``<project>.wadi2d.json``."""
    path = Path(project_file)
    return path.with_name(f"{path.stem}{COPY_SUFFIX}")
