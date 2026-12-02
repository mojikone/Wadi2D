"""One saved map drawn by its cell values: a view so far out that a cell is a few screen pixels, or a run with no pixels.

The numbers are the cell slider's (:func:`wadi2d.products.time_slider.cell_frame`): the depth at a cell's deepest point,
its speed, and the class those two give; a cell whose mean depth is under the depth floor is dry. Where a screen pixel covers several cells
it takes them as the reduced copies of the rasters do (W108): wet by the share of its cells that are wet, holding their
mean (``outputs.slider.wet_share``).
"""

from __future__ import annotations

import math

import numpy as np

from wadi2d.config.schema import Pixels
from wadi2d.products.hazard import classify, hazard_floor
from wadi2d.products.overviews import CLASSES
from wadi2d.render.frame_pixels import DEPTH, FIELDS, SPEED
from wadi2d.render.frame_pixels import HAZARD as HAZARD_FIELD
from wadi2d.render.run_source import RunSource
from wadi2d.render.view import View


def _blocks(xp, a, n: int, fill):
    """``a`` padded to whole n x n blocks with ``fill``, as (rows, n, cols, n). A last block may hang over the grid."""
    ny, nx = -(-a.shape[0] // n), -(-a.shape[1] // n)
    out = xp.full((ny * n, nx * n), fill, a.dtype)
    out[: a.shape[0], : a.shape[1]] = a
    return out.reshape(ny, n, nx, n)


def _pooled(xp, value, depth, wet, inside, n: int, rule: Pixels, share: float, classes: bool):
    """Each n x n block of cells as one value, by the reduced copies' wet-share rule (W108, his zoom-out complaint of
    2026-12-02): a block is wet only where at least ``share`` (``outputs.slider.wet_share``) of its domain cells are wet and their mean
    depth reaches ``depth_floor``; it then holds the mean of its wet cells' values, or their commonest class (hazard).
    The highest cell of the block, as before, drew a block wet from one wet cell, so rain-on-grid seen from far out
    looked flooded everywhere. NaN where the block is dry."""
    count = _blocks(xp, wet, n, False).sum(axis=(1, 3))
    room = _blocks(xp, inside, n, False).sum(axis=(1, 3))
    deep = _blocks(xp, xp.where(wet, depth, 0.0).astype(xp.float64), n, 0.0).sum(axis=(1, 3))
    mean_depth = deep / xp.maximum(count, 1)
    keep = (count > 0) & (count >= share * room) & (mean_depth >= rule.depth_floor)
    if classes:
        b = _blocks(xp, xp.where(wet, value, 0.0), n, 0.0)
        counts = xp.stack([(b == k).sum(axis=(1, 3)) for k in range(CLASSES, 0, -1)])
        top = (CLASSES - counts.argmax(axis=0)).astype(xp.float32)  # ties to the higher class
        top = xp.where(counts.max(axis=0) > 0, top, xp.nan)
    else:
        total = _blocks(xp, xp.where(wet, value, 0.0).astype(xp.float64), n, 0.0).sum(axis=(1, 3))
        top = (total / xp.maximum(count, 1)).astype(xp.float32)
    return xp.where(keep, top, xp.nan).astype(xp.float32)


def draw_cells(xp, source: RunSource, frame: int, view: View, field: str, rule: Pixels, share: float = 0.5):
    """The field at every screen pixel of the view, float32, NaN where dry, and the metres one drawn value covers."""
    if field not in FIELDS:
        raise ValueError(f"no field {field!r}: one of {', '.join(FIELDS)}")
    dx = source.dx
    n = max(math.ceil(view.screen_m / dx - 1e-6), 1)  # a block no smaller than a screen pixel: no cell falls between two
    nothing = xp.full((view.height, view.width), xp.nan, xp.float32)
    rows, cols = view.cells(source.x0, source.y0, dx, source.shape)
    rows = (rows[0] // n * n, min(-(-rows[1] // n) * n, source.shape[0]))  # from a whole block: they stand still under a pan
    cols = (cols[0] // n * n, min(-(-cols[1] // n) * n, source.shape[1]))
    if rows[1] <= rows[0] or cols[1] <= cols[0]:
        return nothing, dx * n
    data = source.window(frame, rows, cols)
    depth, speed = xp.asarray(data["depth"]), xp.asarray(data["speed"])
    mean_depth = xp.asarray(data["mean_depth"])
    domain = xp.asarray(source.mask[rows[0] : rows[1], cols[0] : cols[1]])
    # wet by the cell's water spread over its area (his complaint of 2026-12-02): its lowest point held 0.1 m in 95 %
    # of W1D T1's cells at the height of the rain, a rill each, where 15 % held it on average and the 2 m maps 16 %
    wet = (mean_depth >= rule.depth_floor) & domain
    if field == DEPTH:
        value = depth
    elif field == SPEED:
        value = speed
    else:
        value = classify(depth, speed, depth * speed, rule, xp).astype(xp.float32)
        value = xp.where(depth < hazard_floor(rule), xp.nan, value)  # thin water off the hazard map
    if field == HAZARD_FIELD:
        wet = wet & ~xp.isnan(value)
    if n > 1:
        value = _pooled(xp, value, mean_depth, wet, domain, n, rule, share, field == HAZARD_FIELD)
    else:
        value = xp.where(wet, value, xp.nan).astype(xp.float32)
    size = dx * n
    block_rows, block_cols = view.samples(source.x0 + cols[0] * dx, source.y0 - rows[0] * dx, size)
    ny, nx = value.shape
    inside = xp.asarray((block_rows >= 0) & (block_rows < ny))[:, None] & xp.asarray((block_cols >= 0) & (block_cols < nx))[None, :]
    picked = value[xp.asarray(np.clip(block_rows, 0, ny - 1))[:, None], xp.asarray(np.clip(block_cols, 0, nx - 1))[None, :]]
    return xp.where(inside, picked, nothing), size
