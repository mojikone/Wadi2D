# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The domain from an outline (W101 item 5), without Qt: the folder, the command, what stops it and its words.

``wadi2d domain`` (W97) completes a rough outline with every catchment draining into it, keeping all the ground inside
it (W107), trims it back to the catchments when asked, or aligns an outline to catchment polygons; the edges along the
job's boundary lines and a keep layer stay as drawn. The engine writes ``domain.geojson``, ``domain.gpkg`` (the domain
and what changed) and ``domain_report.json``; these are its words.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from .run_folders import inputs_folder

COMPLETE, TRIM, ALIGN = "complete", "trim", "align"
FOLDER_SUFFIX = "_domain"
TEMP_PREFIX = "wadi2d_domain_"
DOMAIN_FILE, LAYERS_FILE, DOMAIN_LAYER, CHANGES_LAYER = "domain.geojson", "domain.gpkg", "domain", "changes"
OUTLINE_FILE, KEEP_FILE, CATCHMENTS_FILE = "outline.geojson", "keep.geojson", "catchments.geojson"
TIMEOUT_S = 1800
"""Block 2's outline completed in 37 s (W97); the margin doubles while a catchment runs to the window's edge."""
WORKING = {
    COMPLETE: "Completing the outline with the catchments draining into it...",
    TRIM: "Completing the outline and trimming it to the catchments...",
    ALIGN: "Aligning the outline to the catchments...",
}
MOST_NOTES = 4
LOW_SHARE, HIGH_SHARE = 0.5, 3.0
"""The domain against the area drawn: below half of it or above three times, the words open with a warning (W107)."""
MEMORY_PROVIDER = "memory"
"""A scratch layer's provider: QGIS keeps it in memory only (W107)."""


def output_folder(run_folder: str) -> Path:
    """Beside the run folder, so the domain outlives the session; a new numbered one each time, never written over
    (the model may already run on the last one). A temporary folder when no output folder is chosen."""
    if not run_folder:
        return Path(tempfile.mkdtemp(prefix=TEMP_PREFIX))
    base = Path(run_folder)
    candidate = base.with_name(base.name + FOLDER_SUFFIX)
    number = 1
    while (candidate / DOMAIN_FILE).exists():
        number += 1
        candidate = base.with_name(f"{base.name}{FOLDER_SUFFIX}_{number}")
    return candidate


def domain_folder(run_folder: str, opened_run: str = "", project_dir: str = "") -> tuple[Path, str]:
    """Where the domain is written, and words when it is not beside the Run section's output folder (W107). Never
    beside a folder that does not exist: a saved model can name one from another machine or a moved run (his test of
    2026-11-17 wrote into a worker's folder that way). Then beside the run opened in the dock, else a temporary one."""
    saved = inputs_folder(project_dir, "domain")  # the project's inputs/domain/ once it is saved (2026-12-01)
    if saved is not None:
        return saved, ""
    if run_folder and Path(run_folder).is_dir():
        return output_folder(run_folder), ""
    missing = f"The Run section's output folder {run_folder} does not exist" if run_folder else "No output folder is chosen in Run"
    if opened_run and Path(opened_run).is_dir():
        folder = output_folder(opened_run)
        return folder, f"{missing}, so the domain is written beside the run opened in the dock, in {folder}."
    folder = output_folder("")
    return folder, f"{missing}, so the domain is written to a temporary folder, {folder}: choose an output folder to keep it."


def scratch_words(layers: list[tuple[str, str]], folder: Path | str) -> str:
    """Scratch layers among the inputs, as (role, name): QGIS loses them on closing unless saved (W107)."""
    if not layers:
        return ""
    many = len(layers) > 1
    named = " and ".join(f'the {role} "{name}"' for role, name in layers)
    return (
        f" Note: {named} {'are scratch layers' if many else 'is a scratch layer'}, kept in memory only: QGIS loses "
        f"{'them' if many else 'it'} when it closes unless saved (right-click, Make Permanent). The domain itself is "
        f"saved in {folder}."
    )


OUTFLOW_KIND = "normal"
"""What an added outflow line is: normal depth, its slope the Boundaries table's to check (W106)."""


def leaving_words(leaving: list[dict]) -> str:
    """The streams the new domain sends out through closed edges, the largest first, and what the button does."""
    if not leaving:
        return ""
    streams = "; ".join(
        f"{row['area_km2']:,.2f} km2 at ({row['x']:.0f}, {row['y']:.0f})"
        + (", where the DEM ends" if row.get("no_ground") else "")
        for row in sorted(leaving, key=lambda r: -r["area_km2"])
    )
    many = len(leaving) > 1
    return (
        f" {len(leaving)} stream{'s' if many else ''} leave{'' if many else 's'} this domain through a closed edge, "
        f"where the edge is a wall that would dam {'them' if many else 'it'}: {streams}. Add outflow lines there "
        "puts a normal-depth line along the edge at each, to Boundaries; check its slope there."
    )


def outflow_name(row: dict) -> str:
    return f"Outflow {row['area_km2']:,.1f} km2"


def align_source(domain_name: str | None, outline_name: str | None) -> tuple[str, str] | None:
    """What Align to catchments aligns (W106, gap 4 of W104): Terrain's domain when one is chosen, the completed one
    after Complete upstream, else the rough outline; with the words that say which. None with neither."""
    if domain_name:
        return "domain", f'Aligning Terrain\'s domain "{domain_name}" to the catchments...'
    if outline_name:
        return "outline", f'Aligning the rough outline "{outline_name}" to the catchments (Terrain has no domain yet)...'
    return None


def domain_problems(mode: str, has_dem: bool, has_outline: bool, has_catchments: bool, has_domain: bool = False) -> list[str]:
    """``has_domain``: Terrain holds a domain, which Align aligns in place of the rough outline (W106)."""
    found = [] if has_dem else ["Choose the DEM first: the catchments are read on it."]
    if not has_outline and not (mode == ALIGN and has_domain):
        found.append(
            "Choose the rough outline, a polygon layer."
            if mode != ALIGN
            else "Choose Terrain's domain or the rough outline: Align to catchments aligns the domain, or the outline."
        )
    if mode == ALIGN and not has_catchments:
        found.append("Choose the catchments to align to, a polygon layer: the HMS subbasins or a generated basin's.")
    return found


def domain_args(
    job: Path | str, out: Path | str, outline: Path | str, keep: Path | str | None, align: Path | str | None,
    trim: bool = False,
) -> list[str]:  # fmt: skip
    """The arguments of ``wadi2d domain``: the outline completed, trimmed too (W107), or aligned to ``align``."""
    args = ["domain", str(job), "--out", str(out), "--outline", str(outline)]
    if keep:
        args += ["--keep", str(keep)]
    if align:
        args += ["--align", str(align)]
    elif trim:
        args.append("--trim")
    return args


def parse_domain(out: str) -> dict | None:
    """The event the command prints last, or None."""
    for line in reversed(out.strip().splitlines()):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("ev") == "domain":
            return event
    return None


def _km2(value: float) -> str:
    return f"{value:,.2f} km2"


def _catchments(found: list[dict], threshold: str) -> str:
    if not found:
        return f"no catchment with a stream over {threshold}"
    return f"{len(found)} catchment{'' if len(found) == 1 else 's'} with a stream over {threshold}"


def _notes(notes: list[str]) -> str:
    if not notes:
        return ""
    said = " ".join(note.rstrip(".") + "." for note in notes[:MOST_NOTES])
    more = len(notes) - MOST_NOTES
    return " " + said + (f" And {more} more in the report." if more > 0 else "")


def domain_words(report: dict) -> str:
    """The report's areas, in words."""
    if report.get("mode") == ALIGN:
        text = (
            f"Domain {_km2(report['domain_km2'])}, the outline of {_km2(report['outline_km2'])} aligned to "
            f"{report['catchments']} catchment{'' if report['catchments'] == 1 else 's'}: a rim of "
            f"{_km2(report['rim_removed_km2'])} outside them removed, gaps of {_km2(report['gap_added_km2'])} added "
            f"(bands narrower than twice {report['tolerance_m']:g} m)."
        )
        if "cells_outside_catchments" in report:
            text += (
                f" Cells of {report['cell_m']:g} m outside every catchment: {report['cells_outside_catchments']:,}, "
                f"{_km2(report['outside_catchments_km2'])} (were {report['cells_outside_catchments_before']:,})."
            )
        return text + _notes(report.get("notes") or [])
    return size_warning(report) + _completed_words(report) + _notes(report.get("notes") or [])


SHOWN_KM2 = 0.005
"""An area under this is not worth a sentence."""


def size_warning(report: dict) -> str:
    """W107: the domain against the outline drawn, when it is under half or over three times it; first, so it is read."""
    drawn, made = report.get("outline_km2") or 0.0, report.get("domain_km2") or 0.0
    if drawn <= 0.0:
        return ""
    if made > HIGH_SHARE * drawn:
        return (
            f"Check this first: the domain is {made / drawn:.1f} times the outline drawn ({_km2(made)} against "
            f"{_km2(drawn)}): large catchments drain into its edge; check that they belong in the model. "
        )
    if made >= LOW_SHARE * drawn:
        return ""
    text = f"Check this first: the domain is less than half the outline drawn, {_km2(made)} of {_km2(drawn)}."
    if report.get("mode") == TRIM and (report.get("removed_km2") or 0.0) > 0.5 * drawn:
        text += (
            " The trim removed most of it: its water leaves across edges with no boundary line or kept line on its way. "
            "If that is your downstream edge, draw it on the outflow lines or choose them as the edges kept as drawn, "
            "or use Complete upstream, which removes nothing."
        )
    elif (report.get("no_ground_km2") or 0.0) > 0.5 * drawn:
        text += " Most of the outline lies outside the terrain: there is no ground under it."
    return text + " "


def _completed_words(report: dict) -> str:
    """Complete upstream and Trim to the catchments, in words (W107): what was added, kept and removed, and why."""
    added, removed, not_added, elsewhere = (
        report.get(k) or [] for k in ("catchments_added", "catchments_removed", "catchments_not_added", "catchments_elsewhere")
    )
    threshold = f"{report['stream_threshold_km2']:g} km2" if report.get("stream_threshold_km2") else "the threshold"
    trim = report.get("mode") == TRIM
    ground = report.get("ground_km2", report["outline_km2"])
    how = "completed upstream and trimmed to the catchments" if trim else "completed upstream"
    text = f"Domain {_km2(report['domain_km2'])} from the outline of {_km2(report['outline_km2'])}, {how}."
    if report["added_km2"] >= SHOWN_KM2:
        text += (
            f" Added, draining into the outline: {_km2(report['added_km2'])} ({_catchments(added, threshold)}, "
            f"{_km2(report['slivers_added_km2'])} in smaller pieces)."
        )
    else:
        text += " Nothing drains into the outline from outside it."
    if trim:
        if report["removed_km2"] >= SHOWN_KM2:
            text += (
                f" Removed: {_km2(report['removed_km2'])} ({_catchments(removed, threshold)}, "
                f"{_km2(report['slivers_removed_km2'])} in smaller pieces), because its water leaves the outline across "
                "an edge with no boundary line or kept line, passes no boundary line inside it and does not reach the "
                "edge of the terrain inside it."
            )
        else:
            text += " Nothing was removed: all the water reaches a boundary line, a kept edge or the edge of the terrain."
        text += f" Kept: {_km2(report.get('kept_km2', ground))} of the {_km2(ground)} of ground under the outline."
    else:
        text += (
            f" Kept: all {_km2(ground)} of ground under the outline; nothing was removed, also where its water leaves "
            "across the drawn edge, which is the downstream edge."
        )
        if (report.get("elsewhere_km2") or 0.0) >= SHOWN_KM2:
            text += (
                f" Of the domain, {_km2(report['elsewhere_km2'])} drains away across a side edge, reaching no boundary "
                f"line and not the edge of the terrain ({_catchments(elsewhere, threshold)}, "
                f"{_km2(report.get('slivers_elsewhere_km2', 0.0))} in smaller pieces; shown as Drains elsewhere): "
                "Trim to the catchments would remove it."
            )
    if (report.get("no_ground_km2") or 0.0) >= SHOWN_KM2:
        text += (
            f" Not domain: {_km2(report['no_ground_km2'])} of the outline outside the terrain, with no ground under it; "
            "the edge follows where the ground ends there."
        )
    if report.get("not_added_km2"):
        text += (
            f" Not added, draining in across kept edges: {_km2(report['not_added_km2'])} "
            f"({_catchments(not_added, threshold)}); each needs an inflow there."
        )
    return text + f" Kept edges: {report.get('kept_lines', 0)} lines; the ground read at {report.get('pixel_m', 0):g} m."


__all__ = [
    "ALIGN", "COMPLETE", "TRIM", "domain_args", "domain_folder", "domain_problems", "domain_words", "output_folder",
    "parse_domain", "scratch_words", "size_warning",
]  # fmt: skip
