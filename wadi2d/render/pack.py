# Wadi2D. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""What the time slider needs of a run's tables, kept in the run folder: ``slider_pack.h5`` (W115).

The slider's drawing at the map pixel reads few of the run's tables: the grid, each cell's lowest ground, the two face
grounds the products' sills come from, and the aligned cells' geometry with a few of their mesh's fields; about 0.4 GB
of W1D T1's 3.1 GB. Without this file the slider built the full tables first from the run's grid cache, and a cache
that did not match the code, or a run opened on another PC, built them again: 631 s for W1D T1, the run's own start.

The file is plain arrays in HDF5, rebuilt into a fixed list of the engine's own classes: a run folder passed between
PCs carries no pickle, so opening one runs no code from it. Every field left out is absent from the rebuilt objects,
so a drawing that ever reaches for one fails loudly instead of drawing something wrong. ``wadi2d products`` and the end
of every run write it; the slider writes it once for a run made before it existed, after building the tables.
"""

from __future__ import annotations

from pathlib import Path

import h5py
import numpy as np

PACK = "slider_pack.h5"
FORMAT = "1"
TOP = ("zmin", "frx", "fry")
GRID = ("mask", "tile_of", "tiles", "nbr")
GEOMETRY = ("x", "y", "ring_start", "ring_node", "face_node", "face_cell")
MESH = ("left", "right", "nx", "ny", "xf", "yf", "zf", "zmin")
"""The fields the drawing reads, found by taking every field away and giving back what it reached for, then checked
against the code of the products' pixels, join and readers (2026-12-02)."""


def _put(group, name: str, value) -> None:
    value = np.asarray(value)
    if value.ndim and value.size > 1024:
        group.create_dataset(name, data=value, compression="lzf", chunks=True)
    else:
        group.create_dataset(name, data=value)


def write_pack(run: Path, tables) -> Path:
    """The slider's part of ``tables`` into ``run``/slider_pack.h5, written whole or not at all."""
    path = Path(run) / PACK
    temporary = path.with_suffix(".tmp")
    grid = tables.grid
    with h5py.File(temporary, "w") as f:
        f.attrs["format"] = FORMAT
        g = f.create_group("grid")
        g.attrs["x0"], g.attrs["y0"], g.attrs["dx"] = float(grid.x0), float(grid.y0), float(grid.dx)
        for name in GRID:
            _put(g, name, getattr(grid, name))
        for name in TOP:
            _put(f, name, getattr(tables, name))
        strip = getattr(tables, "strip", None)
        if strip is not None:
            s = f.create_group("strip")
            geometry = strip.strip.geometry
            for name in GEOMETRY:
                _put(s, f"geometry_{name}", getattr(geometry, name))
            # each ring's area and centre, by the geometry's own loop (18 s on W1D T1 if not held from the build): the
            # slider's aligned cells laid out in a second where they took 12 to 18 s on every open
            for name, values in zip(("area", "cx", "cy"), geometry.areas_centroids(), strict=True):
                _put(s, f"geometry_{name}", values)
            rows, cols = strip.strip.masked
            _put(s, "masked_rows", rows)
            _put(s, "masked_cols", cols)
            _put(s, "kept", strip.kept)
            mesh = strip.mesh
            s.attrs["mesh_dx"] = float(mesh.dx)
            s.attrs["mesh_real"] = int(mesh.real)
            for name in MESH:
                _put(s, f"mesh_{name}", getattr(mesh, name))
    temporary.replace(path)
    return path


def _bare(cls, **fields):
    """An object of one of the engine's dataclasses with these fields alone: no constructor runs."""
    made = object.__new__(cls)
    for name, value in fields.items():
        object.__setattr__(made, name, value)
    return made


def read_pack(run: Path, shape: tuple[int, int], x0: float, y0: float, dx: float):
    """The slider's tables from ``run``/slider_pack.h5, or None when there is none, or it is of another format or
    another grid than the run's saved maps."""
    from wadi2d.grid.tiles import TileGrid
    from wadi2d.solver.poly.mesh import PolyMesh
    from wadi2d.strips.build import StripTables
    from wadi2d.strips.geometry import MeshGeometry
    from wadi2d.strips.mesher import StripMesh
    from wadi2d.tables.builder import GridTables

    path = Path(run) / PACK
    if not path.is_file():
        return None
    try:
        with h5py.File(path, "r") as f:
            if str(f.attrs.get("format", "")) != FORMAT:
                return None
            g = f["grid"]
            gx0, gy0, gdx = (float(g.attrs[k]) for k in ("x0", "y0", "dx"))
            if tuple(g["mask"].shape) != tuple(shape) or abs(gx0 - x0) > 1e-6 or abs(gy0 - y0) > 1e-6 or abs(gdx - dx) > 1e-9:
                return None
            grid = _bare(TileGrid, x0=gx0, y0=gy0, dx=gdx, **{name: g[name][()] for name in GRID})  # its tiles as built
            tables = _bare(GridTables, grid=grid, **{name: f[name][()] for name in TOP})
            strip = None
            if "strip" in f:
                s = f["strip"]
                geometry = _bare(MeshGeometry, **{name: s[f"geometry_{name}"][()] for name in GEOMETRY})
                if "geometry_area" in s:  # held as the geometry holds its own answer, checked by its bytes on use
                    held = tuple(s[f"geometry_{name}"][()] for name in ("area", "cx", "cy"))
                    geometry.__dict__["_areas"] = (geometry._fingerprint(), held)
                mesher = _bare(StripMesh, geometry=geometry, masked=(s["masked_rows"][()], s["masked_cols"][()]))
                mesh = _bare(
                    PolyMesh, dx=float(s.attrs["mesh_dx"]), nreal=int(s.attrs["mesh_real"]),
                    **{name: s[f"mesh_{name}"][()] for name in MESH},
                )  # fmt: skip
                strip = _bare(StripTables, strip=mesher, mesh=mesh, kept=s["kept"][()])
            object.__setattr__(tables, "strip", strip)
            return tables
    except (OSError, KeyError, ValueError, TypeError):
        return None


MISSING = (
    "This run has no slider pack yet: its tables are read once (from its cache, or built again, as long as its start "
    "took), and the pack is written into the run folder for next time."
)


def slider_tables(cfg, run: Path, shape: tuple[int, int], x0: float, y0: float, dx: float, say=lambda _text: None):
    """The tables the slider draws with: the run's pack, or the full tables read once and the pack written from them
    (the full ones kept when the run folder cannot be written). Raises ValueError when the tables built from the run's
    job do not lie on its saved maps."""
    from wadi2d.run import prepare_grid

    found = read_pack(run, shape, x0, y0, dx)
    if found is not None:
        return found
    say(MISSING)
    cache = Path(cfg.grid.cache_dir) if cfg.grid.cache_dir else Path(run) / "cache"
    tables, _crs = prepare_grid(cfg, cache)
    grid = tables.grid
    if grid.mask.shape != tuple(shape) or abs(grid.x0 - x0) > 1e-6 or abs(grid.y0 - y0) > 1e-6 or abs(grid.dx - dx) > 1e-9:
        raise ValueError("the tables built from this run's job do not lie on its saved maps")
    try:
        write_pack(run, tables)
    except OSError:  # a run folder that cannot be written: drawn from the full tables this time
        return tables
    return read_pack(run, shape, x0, y0, dx) or tables  # the lean copy: the full tables' 3 GB go


__all__ = ["MISSING", "PACK", "read_pack", "slider_tables", "write_pack"]
