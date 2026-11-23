"""Bank lines: sections across each thalweg, a bank where the ground rises out of the channel, one line per side.

The rules they follow, his of 2026-11-01: a row of cells runs along the thalweg with a bank line either side,
never a line on the thalweg; one bank only where one bank exists; no bank where the stream is not incised, so a
wadi crossing an open plain gets none and the flow finds its own way. The bank stands where the ground is
``bank_rise_m`` above the bed, at least one cell from the thalweg, and no further than ``bank_reach_m``; past that,
that side has no bank. Given a run's depth map, the bank is the edge of the flooded course instead: where the depth
falls under ``bank_depth_m`` for ``bank_dry_m`` across (his check of 2026-11-07: the flow runs inside the wadi course).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import shapely

from wadi2d.breaklines.pixels import length_of, simplify, smooth
from wadi2d.breaklines.settings import LEFT, RIGHT, Settings
from wadi2d.breaklines.thalweg import Thalweg
from wadi2d.breaklines.window import Window
from wadi2d.config.schema import Mesh
from wadi2d.engine import steps
from wadi2d.mesh.streams import incision

CLEAR_PASSES = 5
"""Pushes of a bank point away from a bend of its thalweg; a sharper bend than that breaks the line."""


@dataclass
class Bank:
    xy: np.ndarray
    """(n, 2) plan vertices."""
    side: str
    incised_m: float
    """Mean incision of the sections that placed it."""
    area_km2: float


def sections(xy: np.ndarray, step: float) -> tuple[np.ndarray, np.ndarray]:
    """Centres every ``step`` along a polyline and the unit normal to its left, looking downstream."""
    seg = np.diff(xy, axis=0)
    seg_len = np.hypot(*seg.T)
    along = np.concatenate(([0.0], np.cumsum(seg_len)))
    if along[-1] <= 0.0:
        return np.zeros((0, 2)), np.zeros((0, 2))
    s = np.arange(0.0, along[-1] + 1e-9, step)
    k = np.clip(np.searchsorted(along, s, side="right") - 1, 0, len(seg) - 1)
    frac = np.where(seg_len[k] > 0.0, (s - along[k]) / np.maximum(seg_len[k], 1e-12), 0.0)
    centres = xy[k] + seg[k] * frac[:, None]
    direction = seg[k] / np.maximum(seg_len[k], 1e-12)[:, None]
    left = np.column_stack((-direction[:, 1], direction[:, 0]))
    return centres, left


def _bed(win: Window, centres: np.ndarray, normals: np.ndarray) -> np.ndarray:
    """Lowest ground within a pixel of each centre across the line: the smoothed thalweg sits a little off the pit."""
    offsets = np.array([-1.0, -0.5, 0.0, 0.5, 1.0]) * win.pixel
    z = win.sample(win.z, centres[None, :, :] + normals[None, :, :] * offsets[:, None, None])
    return np.nanmin(z, axis=0)


def bank_points(
    win: Window,
    centres: np.ndarray,
    normals: np.ndarray,
    bed: np.ndarray,
    sign: float,
    rise: float,
    reach: float,
    offset: float,
) -> np.ndarray:
    """One bank point per section, NaN where that side has no bank within ``reach`` of the thalweg."""
    distances = np.arange(win.pixel, reach + 1e-9, win.pixel)
    z = win.sample(win.z, centres[None, :, :] + sign * normals[None, :, :] * distances[:, None, None])
    risen = (z - bed[None, :]) >= rise
    off = np.isnan(z)
    first = np.argmax(risen, axis=0)
    found = risen.any(axis=0)
    seen_off = np.cumsum(off, axis=0)[first, np.arange(len(bed))] > 0
    ok = found & ~seen_off
    d = np.where(ok, np.maximum(distances[first], offset), np.nan)
    return centres + sign * normals * d[:, None]


def slope_points(
    win: Window,
    centres: np.ndarray,
    normals: np.ndarray,
    bed: np.ndarray,
    sign: float,
    slope: float,
    run: float,
    rise: float,
    reach: float,
    offset: float,
) -> np.ndarray:
    """One bank point per section at the edge of the floodplain: the first distance out from the thalweg where the
    ground climbs more than ``slope`` over the next ``run`` metres and already stands ``rise`` over the bed; NaN where
    no such wall lies within ``reach``, which is a plain. His rule of 2026-11-07: under 5 % is floodplain. On the
    Bidah windows this edge lies within 1 m of his strokes and 3 m inside the 0.5 m depth margin of the 100-yr flood."""
    distances = np.arange(win.pixel, reach + run + 1e-9, win.pixel)
    z = win.sample(win.z, centres[None, :, :] + sign * normals[None, :, :] * distances[:, None, None])
    steps = max(1, int(round(run / win.pixel)))
    n = distances.size - steps
    if n <= 0:
        return np.full(centres.shape, np.nan)
    ahead = (z[steps:] - z[:n]) / (steps * win.pixel)
    wall = (ahead > slope) & ((z[:n] - bed[None, :]) >= rise) & (distances[:n, None] <= reach + 1e-9)
    off = np.isnan(z[:n])
    first = np.argmax(wall, axis=0)
    found = wall.any(axis=0)
    seen_off = np.cumsum(off, axis=0)[first, np.arange(len(bed))] > 0
    ok = found & ~seen_off
    d = np.where(ok, np.maximum(distances[first], offset), np.nan)
    return centres + sign * normals * d[:, None]


def flood_points(
    win: Window,
    depth: np.ndarray,
    centres: np.ndarray,
    normals: np.ndarray,
    sign: float,
    depth_m: float,
    dry_m: float,
    reach: float,
    offset: float,
) -> np.ndarray:
    """One bank point per section at the edge of the flooded course: the first stretch of ``dry_m`` across whose
    depth stays under ``depth_m``. NaN where the course is dry at the thalweg, or never dries within ``reach``."""
    distances = np.arange(win.pixel, reach + 1e-9, win.pixel)
    d = win.sample(depth, centres[None, :, :] + sign * normals[None, :, :] * distances[:, None, None])
    wet = np.nan_to_num(d, nan=0.0) > depth_m
    n_dry = max(1, int(np.ceil(dry_m / win.pixel)))
    if wet.shape[0] < n_dry:
        return np.full(centres.shape, np.nan)
    dry = (~wet).astype(np.int64)
    sums = np.cumsum(np.vstack((np.zeros((1, dry.shape[1]), np.int64), dry)), axis=0)
    full = (sums[n_dry:] - sums[:-n_dry]) == n_dry  # full[i]: samples i .. i + n_dry - 1 are all dry
    found = full.any(axis=0)
    first = np.argmax(full, axis=0)
    flooded = wet[: min(3, wet.shape[0])].any(axis=0)
    ok = found & flooded
    dist = np.where(ok, np.maximum(distances[first], offset), np.nan)
    return centres + sign * normals * dist[:, None]


def split_runs(points: np.ndarray, jump: float) -> list[np.ndarray]:
    """Indices of consecutive finite points, split where one is missing or the bank jumps by over ``jump``."""
    out: list[list[int]] = []
    current: list[int] = []
    for n, p in enumerate(points):
        if not np.all(np.isfinite(p)) or (current and np.hypot(*(p - points[current[-1]])) > jump):
            if current:
                out.append(current)
            current = []
        if np.all(np.isfinite(p)):
            current.append(n)
    if current:
        out.append(current)
    return [np.array(run) for run in out if len(run) >= 2]


def banks_of(
    win: Window,
    cut: np.ndarray,
    thalweg: Thalweg,
    others: list[shapely.LineString],
    mesh: Mesh,
    settings: Settings,
    depth: np.ndarray | None = None,
) -> list[Bank]:
    """The banks of one thalweg; ``others`` are the other thalwegs, so a bank breaks where it meets a tributary's
    mouth. With ``depth``, a run's maximum depth over the window, the banks are the edges of the flooded course."""
    centres, normals = sections(thalweg.xy, settings.section_step_m)
    if len(centres) == 0:
        return []
    incised = win.sample(cut, centres)
    keep = incised >= mesh.incision_depth
    bed = _bed(win, centres, normals)
    reach = settings.bank_reach_m
    offset = settings.bank_offset_cells * win.dx
    jump = settings.bank_jump_steps * settings.section_step_m
    own = shapely.LineString(thalweg.xy)
    tree = shapely.STRtree(others) if others else None
    out = []
    for side, sign in ((LEFT, 1.0), (RIGHT, -1.0)):
        if depth is None and settings.bank_method == "slope":
            points = slope_points(
                win, centres, normals, bed, sign, settings.bank_slope, settings.bank_run_m, settings.bank_rise_m, reach, offset
            )
        elif depth is None:
            points = bank_points(win, centres, normals, bed, sign, settings.bank_rise_m, reach, offset)
        else:
            points = flood_points(
                win, depth, centres, normals, sign, settings.bank_depth_m, settings.bank_dry_m, reach, offset
            )
        points = clear_of(points, sign * normals, own, offset)
        points[~keep] = np.nan
        if others:
            points[near_thalweg(points, others, offset)] = np.nan
        for run in split_runs(points, jump):
            line = simplify(
                smooth(points[run], settings.smooth_vertices), settings.simplify_pixels * win.pixel
            )
            for xy in clear_vertices(line, own, tree, offset):
                if length_of(xy) < settings.min_length_m:
                    continue
                out.append(Bank(xy, side, float(np.nanmean(incised[run])), thalweg.area_km2))
    return out


def clear_vertices(
    xy: np.ndarray, own: shapely.LineString, others: shapely.STRtree | None, offset: float
) -> list[np.ndarray]:
    """The smoothed line's vertices pushed ``offset`` clear of the own thalweg, and the line broken at a tributary.

    Smoothing cuts chords inside a bend, so a vertex can land nearer the thalweg than the points it came from. Each
    vertex moves straight away from the nearest point of the thalweg; one that cannot clear, or that lies within
    ``offset`` of another thalweg, ends the line there.
    """
    out = np.asarray(xy, np.float64).copy()
    for _pass in range(CLEAR_PASSES):
        nearest = shapely.get_coordinates(shapely.shortest_line(shapely.points(out), own))[1::2]
        away = out - nearest
        dist = np.hypot(*away.T)
        gap = offset - dist
        push = (gap > 1e-9) & (dist > 0.0)
        if not push.any():
            break
        out[push] += away[push] * (gap[push] / dist[push])[:, None]
    bad = shapely.distance(shapely.points(out), own) < offset - 1e-6
    if others is not None:
        bad[np.unique(others.query(shapely.points(out), predicate="dwithin", distance=offset)[0])] = True
    pieces, current = [], []
    for vertex, drop in zip(out, bad, strict=True):
        if drop:
            if len(current) >= 2:
                pieces.append(np.array(current))
            current = []
        else:
            current.append(vertex)
    if len(current) >= 2:
        pieces.append(np.array(current))
    return pieces


def clear_of(
    points: np.ndarray, outward: np.ndarray, thalweg: shapely.LineString, offset: float
) -> np.ndarray:
    """Points pushed outward until each stands ``offset`` from the thalweg line, not only from its own section.

    At a bend the next reach of the line comes nearer than the section's centre did. Each push moves a point by what
    it lacks; one still short after the last is dropped, and its line breaks there.
    """
    out = points.copy()
    for _pass in range(CLEAR_PASSES):
        finite = np.all(np.isfinite(out), axis=1)
        if not finite.any():
            break
        gap = offset - shapely.distance(shapely.points(out[finite]), thalweg)
        short = gap > 1e-9
        rows = np.flatnonzero(finite)[short]
        out[rows] += outward[rows] * gap[short][:, None]
    finite = np.all(np.isfinite(out), axis=1)
    still = np.zeros(len(out), bool)
    still[finite] = shapely.distance(shapely.points(out[finite]), thalweg) < offset - 1e-6
    out[still] = np.nan
    return out


def near_thalweg(points: np.ndarray, thalwegs: list[shapely.LineString], offset: float) -> np.ndarray:
    """Which points lie within ``offset`` of one of ``thalwegs``: a bank there would close a tributary with a crest face.

    The bank's own thalweg is not among them: a meander brings its own bank within a cell of the next bend.
    """
    finite = np.all(np.isfinite(points), axis=1)
    out = np.zeros(len(points), bool)
    if finite.any():
        shapes = shapely.points(points[finite])
        tree = shapely.STRtree(thalwegs)
        hit = np.unique(tree.query(shapes, predicate="dwithin", distance=offset)[0])
        out[np.flatnonzero(finite)[hit]] = True
    return out


def all_banks(
    win: Window, thalwegs: list[Thalweg], mesh: Mesh, settings: Settings, depth: np.ndarray | None = None
) -> list[Bank]:
    cut = incision(win.z, win.pixel, mesh.incision_width)
    lines = [shapely.LineString(t.xy) if len(t.xy) >= 2 else None for t in thalwegs]
    out = []
    for n, t in enumerate(thalwegs):
        others = [ln for m, ln in enumerate(lines) if m != n and ln is not None]
        out += banks_of(win, cut, t, others, mesh, settings, depth)
        steps.part(n + 1, len(thalwegs), f"Finding the banks of {len(thalwegs)} streams", 45.0, 85.0)
    return out
