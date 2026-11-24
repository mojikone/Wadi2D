"""Every path a job holds, in one list, and the three things done with them (W111).

- :func:`resolve_paths`: a relative path is relative to the job file's folder; the run sees every path absolute.
- :func:`write_resolved`: ``config.resolved.json`` keeps the job's own form. A path the job gave relative is written
  relative to the run folder, so a project moved with its runs still opens; one it gave absolute stays absolute, and a
  job with no relative path writes the file it always wrote, byte for byte.
- :func:`read_resolved`: every reader of a run's ``config.resolved.json`` resolves its relative paths against the run
  folder.

A relative path is written with a leading ``./`` or ``../`` and forward slashes, as QGIS writes its own, so whoever reads
the file can tell a path from a name. The list is :data:`PATH_FIELDS` plus the paths held in lists and sub-parts,
walked by :func:`map_paths`; a path slot added to the schema is added here, and a test reads every slot of a full job.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path

from wadi2d.config.rain import absolute_store
from wadi2d.config.schema import RunConfig
from wadi2d.land import LAND_PATHS

CONFIG_FILE = "config.resolved.json"
PATH_FIELDS = (
    ("grid", "domain"),
    ("grid", "cache_dir"),
    ("terrain", "dem"),
    ("terrain", "manning_raster"),
    ("terrain", "cn_raster"),
    ("storm", "depth_grid"),
    ("storm", "rain_file"),
    ("hydrology", "hms_basin"),
    ("hydrology", "hms_project"),
    ("hydrology", "hms_sqlite"),
    ("hydrology", "basin_json"),
    ("hydrology", "polygons"),
    ("transmission", "area"),
    ("arf", "accumulation"),
)
"""The paths of a job that are fields of a part; the rest are walked by :func:`map_paths`. All are input files but
``grid.cache_dir``, a folder the run makes."""
MORE_FIELDS = (("strips", "banks"), ("breaklines", "bank_depth_map"))
"""Two paths the job's paths were not resolved for before W111: a relative one was read from the working folder."""
HERE, UP = "./", "../"


def _copy(model, **update):
    return model.model_copy(update=update)


def map_paths(cfg: RunConfig, change: Callable[[str], str]) -> RunConfig:
    """The same job with ``change`` applied once to every path it holds; with nothing changed, the same object."""
    parts: dict = {}
    for part, name in (*PATH_FIELDS, *MORE_FIELDS):
        value = getattr(getattr(cfg, part), name)
        new = None if value is None else change(value)
        if new != value:
            parts.setdefault(part, {})[name] = new
    objects = [_object(obj, change) for obj in cfg.terrain.objects]
    if any(new is not old for new, old in zip(objects, cfg.terrain.objects, strict=True)):
        parts.setdefault("terrain", {})["objects"] = objects
    for part, sub, name in LAND_PATHS:
        holder = getattr(getattr(cfg, part), sub)
        value = None if holder is None else getattr(holder, name)
        new = None if value is None else change(value)
        if new != value:
            parts.setdefault(part, {})[sub] = _copy(parts.get(part, {}).get(sub, holder), **{name: new})
    storm = cfg.storm
    if storm.gauges is not None:
        gauges = [g if g.file is None else _changed(g, "file", change) for g in storm.gauges.gauges]
        if any(new is not old for new, old in zip(gauges, storm.gauges.gauges, strict=True)):
            parts.setdefault("storm", {})["gauges"] = _copy(storm.gauges, gauges=gauges)
    observed = [_changed(o, "file", change) for o in cfg.outputs.observed]
    if any(new is not old for new, old in zip(observed, cfg.outputs.observed, strict=True)):
        parts.setdefault("outputs", {})["observed"] = observed
    if cfg.data_tables.file is not None:
        new = change(cfg.data_tables.file)
        if new != cfg.data_tables.file:
            parts["data_tables"] = {"file": new}
    update = {part: _copy(getattr(cfg, part), **fields) for part, fields in parts.items()}
    lines = [_boundary(line, change) for line in cfg.boundaries]
    if any(new is not old for new, old in zip(lines, cfg.boundaries, strict=True)):
        update["boundaries"] = lines
    return cfg.model_copy(update=update) if update else cfg


def _changed(model, name: str, change):
    value = getattr(model, name)
    new = change(value)
    return model if new == value else _copy(model, **{name: new})


def _object(obj, change):
    section = obj.section
    if section is None or section.table is None:
        return obj
    new = _changed(section, "table", change)
    return obj if new is section else _copy(obj, section=new)


def _boundary(line, change):
    flow = line.flow
    if flow is None or flow.file is None:
        return line
    new = _changed(flow, "file", change)
    return line if new is flow else _copy(line, flow=new)


def path_values(cfg: RunConfig) -> list[str]:
    """Every path the job holds, as it holds it."""
    found: list[str] = []

    def keep(value: str) -> str:
        found.append(value)
        return value

    map_paths(cfg, keep)
    return found


def _absolute(base: Path) -> Callable[[str], str]:
    return lambda value: value if Path(value).is_absolute() else str((base / value).resolve())


def resolve_paths(cfg: RunConfig, base: Path) -> RunConfig:
    """The same job with every path absolute, a relative one taken from ``base``; it remembers which were relative,
    so :func:`write_resolved` writes them relative again."""
    given = {(base / value).resolve() for value in path_values(cfg) if not Path(value).is_absolute()}
    out = map_paths(cfg, _absolute(base))
    out._portable = frozenset(str(path) for path in given) | cfg._portable
    return out


def relative_to(path: str, folder: Path | str) -> str:
    """``path`` relative to ``folder`` with a leading ``./`` or ``../`` and forward slashes; absolute when the two
    are on different drives."""
    try:
        text = Path(os.path.relpath(path, folder)).as_posix()
    except ValueError:
        return path
    if text in (".", ".."):
        return f"{text}/"
    return text if text.startswith(UP) else f"{HERE}{text}"


def is_relative_text(value: object) -> bool:
    """A path written relative by this module or by the dock: ``./...`` or ``../...``, either slash."""
    return isinstance(value, str) and value.replace("\\", "/").startswith((HERE, UP))


def resolved_text(cfg: RunConfig, out: Path | str) -> str:
    """The text of ``config.resolved.json`` for a run in ``out``: the job's relative paths relative to ``out``."""
    portable = cfg._portable
    if not portable:
        return cfg.model_dump_json(indent=2)
    return map_paths(
        cfg, lambda value: relative_to(value, out) if value in portable else value
    ).model_dump_json(indent=2)


def write_resolved(cfg: RunConfig, out: Path | str) -> Path:
    path = Path(out) / CONFIG_FILE
    path.write_text(resolved_text(cfg, out), encoding="utf-8")
    return path


def job_from_text(text: str, base: Path, as_json: bool = False) -> RunConfig:
    """A job validated from its text with every path absolute, a relative one taken from ``base``. The tables file is
    made absolute before validation, which reads it, and is remembered as relative like the rest. ``as_json``
    validates the text in JSON mode, as the readers of ``config.resolved.json`` always did, when no tables file needs
    moving."""
    data = json.loads(text)
    stored = absolute_store(data, base)
    if as_json and stored is data:
        cfg = RunConfig.model_validate_json(text)
    else:
        cfg = RunConfig.model_validate(stored)
    if stored is not data:
        cfg._portable = frozenset({stored["data_tables"]["file"]})
    return resolve_paths(cfg, base)


def read_resolved(run: Path | str) -> RunConfig:
    """A run's ``config.resolved.json`` as the run had it: every path absolute, relative ones from the run folder."""
    folder = Path(run)
    return job_from_text((folder / CONFIG_FILE).read_text(encoding="utf-8"), folder, as_json=True)
