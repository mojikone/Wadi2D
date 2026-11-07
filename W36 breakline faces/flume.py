"""Overtopping a breakline in a flume, against critical flow: nothing caps it now, so how much does it pass?

usage: python flume.py [cpu|gpu]        writes flume_<backend>.json and prints a table

A flat frictionless-ish channel (n 0.012), 4 cells wide, a crest P = 3 m high across it. The west end is held at
crest + head, the east end is a free outfall; the crest is far enough from both for the flow to settle. Four ways in:

* ``breakline_face``: a flat bed and a breakline at a cell face with ``z_constant`` = P: the face carries the crest and no
  weir law. The case the owner asked for.
* ``breakline_ridge``: a ridge one pixel wide in the DEM, in the middle of a cell, and a breakline along it reading the
  ground: the face takes the ridge from the line, half a cell away.
* ``crest_line``: the same face as a crest line, capped at critical flow (the control: about 1.0 by design).
* ``natural``: the ridge pixel on the face itself and no line: a natural crest, capped too.

Ratio = q / (C H^1.5), C = (2/3) sqrt(2 g / 3), H the energy head over the crest five cells upstream. Steady when
the discharge over the last 60 s moves less than 0.5 %.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # this checkout
from wadi2d.config.constants import CRITICAL_WEIR_COEFF, G
from wadi2d.config.schema import Numerics, Tables, Terrain, TerrainObject
from wadi2d.grid import TileGrid
from wadi2d.solver.backend import BoundaryCells
from wadi2d.solver.model import Model
from wadi2d.tables import ArrayBed, build_tables
from wadi2d.tables.builder import hbar_at_level
from wadi2d.terrain import Ground, apply_objects

HERE = Path(__file__).resolve().parent
CREST = 3.0
NY = 4
N = 0.012
PIXELS = 10
"""Pixels along a cell."""


def flume(way: str, head: float, dx: float, backend: str, length_cells: int = 80) -> dict:
    nx = length_cells
    tg = TileGrid.from_mask(np.ones((NY, nx), bool), 0.0, 0.0, dx)
    p = dx / PIXELS
    gy, gx = tg.shape[0] * PIXELS, tg.shape[1] * PIXELS
    z = np.zeros((gy, gx))
    i_crest = 1 + nx // 2
    """Grid column whose west face is the crest face."""
    x_face = tg.x0 + i_crest * dx
    objects = []
    if way == "breakline_face":
        objects = [
            TerrainObject(
                kind="breakline", coordinates=[(x_face, tg.y0), (x_face, tg.y0 - 40 * dx)], z_constant=CREST
            )
        ]
    elif way == "crest_line":
        objects = [
            TerrainObject(
                kind="crest_line", coordinates=[(x_face, tg.y0), (x_face, tg.y0 - 40 * dx)], z_constant=CREST
            )
        ]
    elif way == "breakline_ridge":
        mid = x_face - 0.5 * dx
        column = round((mid - tg.x0) / p - 0.5)
        z[:, column] = CREST
        line_x = tg.x0 + (column + 0.5) * p
        objects = [TerrainObject(kind="breakline", coordinates=[(line_x, tg.y0), (line_x, tg.y0 - 40 * dx)])]
    elif way == "natural":
        z[:, i_crest * PIXELS] = CREST  # the pixel just east of the face
    bed = ArrayBed(z, p)
    edits = apply_objects(tg, objects, p, Terrain(), Ground(bed, tg.x0, tg.y0))
    tables = build_tables(tg, bed, Tables(), N, edits.crest, edits.edit, edits.lining)
    m = Model(tables, Numerics(cfl=0.4), backend)
    level = CREST + head
    h0 = np.zeros(tg.shape)
    h0[:, : i_crest - (1 if way == "breakline_ridge" else 0)] = 1.0
    h0 = np.where(
        h0 > 0, hbar_at_level(level, tables.zmin, tg.from_tiles(tables.hc), tg.from_tiles(tables.dtab)), 0.0
    )
    m.set_depth(h0 * tg.mask)
    west = [m.cell_state_index(j + 1, c) for j in range(NY) for c in (1, 2, 3)]
    east = [m.cell_state_index(j + 1, nx) for j in range(NY)]
    cells = np.array(west + east, np.int32)
    kind = np.array([0] * len(west) + [1] * len(east), np.int32)
    held = np.array([level] * len(west) + [0.0] * len(east), np.float32)
    m.set_boundary(BoundaryCells(cells, np.zeros(cells.size, np.int32), kind, held, held))
    t, series = 0.0, []
    face = i_crest if way != "breakline_ridge" else i_crest - 1
    probe = face - 5
    while t < 1800.0:
        t += 10.0
        m.advance(t)
        qx = m.field("qx")
        series.append(float(qx[1 : 1 + NY, face].sum()) / (NY * dx))
        if t >= 300.0 and len(series) > 7:
            last = np.array(series[-7:])
            if abs(last.max() - last.min()) <= 0.005 * abs(last.mean()):
                break
    q = float(np.mean(series[-6:]))
    d = m.field("d")
    zmin = tables.zmin
    up_level = float((zmin + d)[1 : 1 + NY, probe].mean())
    up_depth = up_level - float(zmin[1 : 1 + NY, probe].mean())
    u_up = q / max(up_depth, 1e-6)
    energy = up_level + u_up * u_up / (2.0 * G) - CREST
    critical = CRITICAL_WEIR_COEFF * energy**1.5
    return {
        "way": way, "head_m": head, "dx": dx, "backend": backend, "t_s": t,
        "q_m2s": round(q, 4), "energy_head_m": round(energy, 4), "critical_m2s": round(critical, 4),
        "ratio": round(q / critical, 4), "steps": m.stepper.nsteps,
    }  # fmt: skip


def main() -> None:
    backend = sys.argv[1] if len(sys.argv) > 1 else "cpu"
    rows = []
    cases = [(w, 1.0, 10.0) for w in ("breakline_face", "breakline_ridge", "crest_line", "natural")]
    cases += [("breakline_face", h, 10.0) for h in (0.3, 0.6, 1.5)]
    cases += [("breakline_face", 1.0, dx) for dx in (5.0, 20.0)]
    cases += [("crest_line", h, 10.0) for h in (0.3, 0.6, 1.5)]
    for way, head, dx in cases:
        row = flume(way, head, dx, backend)
        rows.append(row)
        print(json.dumps(row), flush=True)
    (HERE / f"flume_{backend}.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
