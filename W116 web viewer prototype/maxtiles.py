"""W116: the maximum-depth raster read and packed for the browser, in worker processes of their own.

The server's own process draws the animation, which holds Python's lock most of the time; a tile read beside it waited
for that lock at every step (median 0.4 s a tile, 4.4 s the slowest, where it takes 5 ms alone). Here a tile is read in
another process, so the animation never delays it. Only numpy, rasterio and Pillow are needed.
"""

from __future__ import annotations

import io

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.windows import from_bounds

MAX_FILES = {"depth": "pixel_depth.tif", "speed": "pixel_speed.tif", "hazard": "pixel_hazard.tif"}
SCALE = {"depth": 100.0, "speed": 100.0, "hazard": 1.0}
"""Depth and speed in centimetres (a 2 m frame of W1D T1 in 93 kB where millimetres took 223 kB); hazard its class."""

_open: dict = {}


def pack(values: np.ndarray, field: str) -> bytes:
    """(h, w) float32, NaN dry, to a PNG: the value in red (high byte) and green (low byte), alpha 0 where dry."""
    values = np.asarray(values, np.float32)
    dry = ~np.isfinite(values)
    code = np.clip(np.rint(np.nan_to_num(values) * SCALE[field]), 1, 65535).astype(np.uint16)
    return pack_codes(np.where(dry, 0, code).astype(np.uint16))


LOG8 = (0.01, 60.0)
"""The 8-bit form's range (depth m, speed m/s): 0 dry, codes 1 to 255 spaced evenly on a log scale from the low end to
the high end, 3.5 % a step (3.5 mm at 0.1 m). The browser turns a code back with the same two numbers."""


def pack8(values: np.ndarray) -> bytes:
    """(h, w) float32, NaN dry, to an 8-bit grey PNG of :data:`LOG8` codes (W116: 40 % fewer bytes than :func:`pack`
    and a quarter of its time; the value under the cursor is still read exact from the engine)."""
    values = np.asarray(values, np.float32)
    wet = np.isfinite(values)
    low, high = LOG8
    scaled = np.log(np.clip(np.where(wet, values, low), low, high) / low) * (254.0 / np.log(high / low))
    code = np.where(wet, np.clip(np.rint(scaled) + 1, 1, 255), 0).astype(np.uint8)
    out = io.BytesIO()
    Image.fromarray(code, "L").save(out, format="PNG", compress_level=6)
    return out.getvalue()


def pack_codes(code: np.ndarray) -> bytes:
    """(h, w) uint16 already in the units sent, 0 dry, to the same PNG as :func:`pack`."""
    rgba = np.zeros(code.shape + (4,), np.uint8)
    rgba[..., 0] = code >> 8
    rgba[..., 1] = code & 255
    rgba[..., 3] = np.where(code == 0, 0, 255)
    out = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(out, format="PNG", compress_level=6)  # 19 ms for 1366 x 768
    return out.getvalue()


def read_max(path: str, field: str, xmin: float, ymin: float, xmax: float, ymax: float, w: int, h: int):
    """The raster of record over an extent at w x h: the part it covers read alone (GDAL takes its reduced copies when
    zoomed out), NaN elsewhere and where dry. The raster is opened once per process; one thread at a time."""
    values = np.full((h, w), np.nan, np.float32)
    src = _open.get(path)
    if src is None:  # opened once (opening it on every request cost 1.3 to 1.8 s each)
        src = _open[path] = rasterio.open(path)
    left, bottom, right, top = src.bounds
    cx0, cy0, cx1, cy1 = max(xmin, left), max(ymin, bottom), min(xmax, right), min(ymax, top)
    if cx1 > cx0 and cy1 > cy0:  # the part the raster covers, read alone: a boundless read went through a warped
        # copy, slow and blind to the raster's reduced copies (2.8 s at 1:39,000)
        sx, sy = w / (xmax - xmin), h / (ymax - ymin)
        c0, c1 = round((cx0 - xmin) * sx), round((cx1 - xmin) * sx)
        r0, r1 = round((ymax - cy1) * sy), round((ymax - cy0) * sy)
        if c1 > c0 and r1 > r0:
            window = from_bounds(cx0, cy0, cx1, cy1, src.transform)
            part = src.read(1, window=window, out_shape=(r1 - r0, c1 - c0), resampling=Resampling.nearest)
            part = part.astype(np.float32)
            part[(part == src.nodata) | (part <= -9000)] = np.nan
            values[r0:r1, c0:c1] = part
    if field == "hazard":
        values[values <= 0] = np.nan
    return values, src.res[0]


def tile(path: str, field: str, xmin: float, ymax: float, res: float, size: int) -> tuple[bytes, float]:
    """One tile, packed: its top-left corner, its pixel and its side in pixels."""
    values, pixel = read_max(path, field, xmin, ymax - size * res, xmin + size * res, ymax, size, size)
    return pack(values, field), pixel
