# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""How large the maps of record will be, said before a run starts (W112). No Qt here.

His W106 run drew its maps at the terrain's own 0.5 m because the map pixel read 0.00: 9.1 G pixels a raster over the
domain's box, 1.5 to 2 GB a file, an hour in the map stage. The pixel is worked out here as the engine will work it
out (:func:`auto_stride` mirrors ``wadi2d.products.ground.auto_stride``, a test holds them equal), and the count is
over the domain's bounding box, the most the rasters can take; their size on disk is an estimate from that run.
"""

from __future__ import annotations

from dataclasses import dataclass

AUTO_PIXEL = "outputs.pixels.auto_pixel_m"
AUTO_ACROSS = "outputs.pixels.auto_cell_pixels"
LARGE_PIXELS = 2.0e9
"""A raster this many pixels or more is very large: Block 2's box at 1 m and finer; at the automatic 2 m it is 0.6 G."""
BYTES_PER_PIXEL = 0.8
"""Bytes on disk the four rasters of record and their copies take per pixel of the box, measured on Block 2 at 0.5 m
(W112: 6.8 GB over 9.14 G pixels, 0.78): an estimate, for a flood that wets about an eighth of its domain's box."""
BILLION = 1.0e9
GB = 1.0e9


@dataclass
class MapSize:
    pixel_m: float
    pixels: float
    """Pixels a raster takes over the domain's bounding box: the most it can take."""
    disk_bytes: float
    width_m: float
    height_m: float


def snap(dx: float, native: float) -> float:
    """The cell size the engine is given: the nearest multiple of the terrain's pixel (``job_builder.snap_dx``)."""
    return dx if native <= 0 else max(1, round(dx / native)) * native


def auto_stride(dx: float, native: float, least: int, coarsest_m: float, across: int) -> int:
    """The engine's rule for a map pixel left automatic (W100): the coarsest stride of the terrain's pixel that
    divides the cell, stays within ``coarsest_m`` and gives a cell ``across`` pixels; never finer than ``least``."""
    cells = round(dx / native)
    best = max(least, 1)
    for stride in range(best, cells + 1):
        if stride * native > coarsest_m * (1.0 + 1e-9) or cells // stride < across:
            break
        if cells % stride == 0 and stride % max(least, 1) == 0:
            best = stride
    return best


def map_pixel(value: float, dx: float, native: float, coarsest_m: float, across: int, least: int = 1) -> float:
    """The pixel of the maps of record: ``value`` -1 automatic, 0 the terrain's finest, else metres."""
    if value < 0.0:
        return auto_stride(snap(dx, native), native, least, coarsest_m, across) * native
    if value == 0.0:
        return native * max(least, 1)
    return value


def box_of(values: dict) -> tuple[float, float, float, float] | None:
    """The domain's bounding box from the dock's values: its polygons, or the extent a run without one takes."""
    domain = values.get("domain")
    if domain:
        xs, ys = [], []

        def walk(item) -> None:
            if item and isinstance(item[0], (int, float)):
                xs.append(float(item[0]))
                ys.append(float(item[1]))
                return
            for inner in item:
                walk(inner)

        for feature in domain:
            walk(feature.coordinates)
        return (min(xs), min(ys), max(xs), max(ys)) if xs else None
    extent = values.get("extent")
    return tuple(float(v) for v in extent) if extent else None


def size_of(values: dict, value: float, coarsest_m: float = 2.0, across: int = 8) -> MapSize | None:
    """The rasters a run of these values would draw with map pixel ``value``; None when it cannot be told."""
    native, dx = float(values.get("pixel") or 0.0), float(values.get("dx") or 0.0)
    box = box_of(values)
    if native <= 0.0 or dx <= 0.0 or box is None or values.get("geographic"):
        return None
    pixel = map_pixel(value, dx, native, coarsest_m, across)
    width, height = box[2] - box[0], box[3] - box[1]
    pixels = (width / pixel) * (height / pixel)
    return MapSize(pixel, pixels, pixels * BYTES_PER_PIXEL, width, height)


def too_large(size: MapSize | None) -> bool:
    return size is not None and size.pixels >= LARGE_PIXELS


def metres(value: float) -> str:
    return f"{value:g} m"


def _amount(size: MapSize) -> str:
    gb = size.disk_bytes / GB
    disk = f"{gb:.0f} GB" if gb >= 10 else f"{gb:.1f} GB" if gb >= 0.1 else f"{size.disk_bytes / 1e6:.0f} MB"
    count = f"{size.pixels / BILLION:.1f} billion" if size.pixels >= BILLION else f"{size.pixels / 1e6:.0f} million"
    return f"about {count} pixels a raster, about {disk} on disk"


def warning_words(size: MapSize, automatic: MapSize | None) -> str:
    """What the warning says: the pixel, the count and the size, and what the automatic pixel would give."""
    box = f"{size.width_m / 1000.0:.1f} x {size.height_m / 1000.0:.1f} km"
    words = (
        f"Very large maps: at {metres(size.pixel_m)} the domain's box ({box}) is {_amount(size)} for the depth, speed, "
        "level and hazard rasters, and the map stage after the run takes long in proportion."
    )
    if automatic is not None and automatic.pixel_m != size.pixel_m:
        words += f" The automatic pixel, {metres(automatic.pixel_m)}, gives {_amount(automatic)}."
    return words + " A window at the terrain's finest resolution can be drawn after the run where the detail is needed."


__all__ = ["MapSize", "auto_stride", "box_of", "map_pixel", "metres", "size_of", "too_large", "warning_words"]
