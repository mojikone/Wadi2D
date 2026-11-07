"""Breaklines in the running solver (W36): still water stays still, banks hold until passed, and the backends agree.

Beds are 1 m pixels on 10 m cells, read from the padded grid's own origin, so a pixel at column c, row r of the bed has
its centre at (x0 + c + 0.5, y0 - r - 0.5).
"""

from __future__ import annotations

import numpy as np
import pytest

from wadi2d.config.constants import CRITICAL_WEIR_COEFF, G
from wadi2d.config.schema import Numerics, Tables, Terrain, TerrainObject
from wadi2d.grid import TileGrid
from wadi2d.solver.backend import BoundaryCells
from wadi2d.solver.model import Model
from wadi2d.tables import ArrayBed, build_tables
from wadi2d.tables.builder import hbar_at_level
from wadi2d.terrain import Ground, apply_objects

BACKENDS = ["cpu", pytest.param("gpu", marks=pytest.mark.gpu)]
DX, K = 10.0, 10
PLAIN, BED, LEVEE = 100.0, 99.0, 101.0
"""The bank case: floodplain, channel bed and the top of the two levees, m."""


def tables_for(
    tg: TileGrid, z: np.ndarray, lines: list[TerrainObject], n: float = 0.03, cfg: Terrain | None = None
):
    bed = ArrayBed(z, DX / K)
    edits = apply_objects(tg, lines, DX / K, cfg or Terrain(), Ground(bed, tg.x0, tg.y0))
    return build_tables(tg, bed, Tables(), n, edits.crest, edits.edit, edits.lining)


def fill_to(m: Model, tg: TileGrid, level: np.ndarray | float, where: np.ndarray | None = None) -> None:
    t = m.tables
    h = hbar_at_level(level, t.zmin, tg.from_tiles(t.hc), tg.from_tiles(t.dtab))
    if where is not None:
        h = np.where(where, h, 0.0)
    m.set_depth(h * tg.mask)


def road_on_a_slope():
    """A plane falling 5 % east with a road 1.5 m high and 2 m wide on a diagonal, and a breakline along it."""
    tg = TileGrid.from_mask(np.ones((26, 26), bool), 0.0, 0.0, DX)
    ny, nx = tg.shape[0] * K, tg.shape[1] * K
    east = (np.arange(nx) + 0.5) * (DX / K)
    south = (np.arange(ny) + 0.5) * (DX / K)
    xx, yy = np.meshgrid(east, south)
    z = PLAIN - 0.05 * xx + 1.5 * (np.abs(xx - yy) / np.sqrt(2.0) < 1.0)
    line = TerrainObject(
        kind="breakline", coordinates=[(tg.x0 + 30.0, tg.y0 - 30.0), (tg.x0 + 250.0, tg.y0 - 250.0)]
    )
    return tg, z.astype(np.float32).astype(np.float64), line


@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize("level", [PLAIN + 2.0, PLAIN - 5.0], ids=["over the road", "against the road"])
def test_still_water_across_a_breakline_on_sloping_ground_stays_still(backend, level):
    tg, z, line = road_on_a_slope()
    tables = tables_for(tg, z, [line])
    m = Model(tables, Numerics(dt_every=1), backend)
    fill_to(m, tg, level)
    v0 = m.volume()
    d0 = m.field("d").copy()
    m.advance(60.0)
    assert np.abs(m.field("u")).max() < 1e-4
    assert np.abs(m.field("v")).max() < 1e-4
    assert abs(m.volume() / v0 - 1.0) < 1e-6
    assert np.abs(m.field("d") - d0).max() < 1e-4


def banks(levees_as_lines: bool):
    """A channel two cells wide between two levees one pixel wide, each in the middle of the cell beside the channel.

    Rows 4 and 5 of the grid are the channel (bed 99 m, reaching 2 m into rows 3 and 6), the levees (101 m) stand at
    35.5 m and 64.5 m south of the grid's north edge, the plain (100 m) beyond. The cell edges at 40 m and 60 m see only
    the channel bed, so without a line the levees are relief inside a cell and hold nothing.
    """
    tg = TileGrid.from_mask(np.ones((8, 40), bool), 0.0, 0.0, DX)
    ny, nx = tg.shape[0] * K, tg.shape[1] * K
    south = np.arange(ny) + 0.5
    profile = np.full(ny, PLAIN)
    profile[(south > 38.0) & (south < 62.0)] = BED
    profile[(south > 35.0) & (south < 36.0)] = LEVEE
    profile[(south > 64.0) & (south < 65.0)] = LEVEE
    z = np.tile(profile[:, None], (1, nx))
    lines = []
    if levees_as_lines:
        for y in (35.5, 64.5):
            lines.append(
                TerrainObject(kind="breakline", coordinates=[(tg.x0, tg.y0 - y), (tg.x0 + 420.0, tg.y0 - y)])
            )
    return tg, z, lines


CHANNEL = slice(4, 6)
OUTSIDE = [1, 2, 3, 6, 7, 8]


def spill_level(levees_as_lines: bool, backend: str = "cpu") -> tuple[float, float]:
    """Channel level when water first stands outside the levees, and the volume outside at the end, m and m3."""
    tg, z, lines = banks(levees_as_lines)
    tables = tables_for(tg, z, lines)
    m = Model(tables, Numerics(), backend)
    rate = np.zeros(tg.shape)
    rate[CHANNEL, 1:3] = 4.0 / (4 * DX * DX)  # 4 m3/s into the west end of the channel
    m.set_source(rate)
    first, t = None, 0.0
    while t < 6000.0:
        t += 20.0
        m.advance(t)
        h = m.field("h").astype(np.float64)
        outside = float(h[OUTSIDE, 1:41].sum()) * DX * DX
        level = float((tables.zmin + m.field("d"))[CHANNEL, 20].mean())
        if first is None and outside > 1.0:
            first = level
    return (np.nan if first is None else first), outside


def test_a_channel_between_breakline_banks_holds_until_the_level_passes_the_bank_ground():
    held, spilled = spill_level(True)
    assert held == pytest.approx(LEVEE, abs=0.03)
    assert spilled > 1000.0  # and then it spills


def test_without_the_lines_the_same_levees_hold_nothing():
    leaked, _ = spill_level(False)
    assert leaked < BED + 0.3


def flume(way: str, head: float = 1.0, cap: bool = True) -> float:
    """Unit discharge over a crest 3 m high across a flume, as a share of critical flow for the energy head."""
    crest, ny, nx = 3.0, 4, 80
    tg = TileGrid.from_mask(np.ones((ny, nx), bool), 0.0, 0.0, DX)
    i_crest = 1 + nx // 2
    x_face = tg.x0 + i_crest * DX
    z = np.zeros((tg.shape[0] * K, tg.shape[1] * K))
    on_face = [(x_face, tg.y0), (x_face, tg.y0 - 400.0)]
    lines = [TerrainObject(kind=way, coordinates=on_face, z_constant=crest)]
    tables = tables_for(tg, z, lines, n=0.012, cfg=Terrain(breakline_cap=cap))
    m = Model(tables, Numerics(cfl=0.4), "cpu")
    level = crest + head
    up = np.zeros(tg.shape, bool)
    up[:, :i_crest] = True
    fill_to(m, tg, level, up)
    west = [m.cell_state_index(j + 1, c) for j in range(ny) for c in (1, 2, 3)]
    east = [m.cell_state_index(j + 1, nx) for j in range(ny)]
    cells = np.array(west + east, np.int32)
    kind = np.array([0] * len(west) + [1] * len(east), np.int32)
    held = np.array([level] * len(west) + [0.0] * len(east), np.float32)
    m.set_boundary(BoundaryCells(cells, np.zeros(cells.size, np.int32), kind, held, held))
    m.advance(400.0)
    q = float(m.field("qx")[1 : 1 + ny, i_crest].sum()) / (ny * DX)
    probe = i_crest - 5
    up_level = float((tables.zmin + m.field("d"))[1 : 1 + ny, probe].mean())
    speed = q / (up_level - float(tables.zmin[1 : 1 + ny, probe].mean()))
    energy = up_level + speed * speed / (2.0 * G) - crest
    return q / (CRITICAL_WEIR_COEFF * energy**1.5)


def test_overtopping_a_breakline_is_capped_at_critical_flow_as_a_crest_line_is():
    # the cap, TUFLOW HPC's way (his word of 2026-11-07): a thin crest carried as a breakline passes critical flow
    # for the upstream energy head, as the same face does as a crest line; without the cap, W36's 2.9 times that
    assert flume("breakline") == pytest.approx(1.0, rel=0.03)
    assert flume("crest_line") == pytest.approx(0.99, rel=0.03)
    assert flume("breakline", cap=False) == pytest.approx(2.92, rel=0.03)


@pytest.mark.gpu
def test_cpu_and_gpu_agree_on_water_spilling_over_breakline_banks():
    tg, z, lines = banks(True)
    tables = tables_for(tg, z, lines)
    out = {}
    for name in ("cpu", "gpu"):
        m = Model(
            tables, Numerics(dt_every=1, dt_max=0.2), name
        )  # a fixed step, so the kernels alone are compared
        inside = np.zeros(tg.shape, bool)
        inside[CHANNEL, 1:41] = True
        fill_to(m, tg, LEVEE + 0.3, inside)
        m.advance(120.0)
        out[name] = (m.field("h"), m.field("qy"), m.stepper.nsteps)
    assert out["cpu"][2] == out["gpu"][2]
    assert out["cpu"][0][OUTSIDE].max() > 0.01  # water has crossed the banks in both
    assert np.abs(out["cpu"][0] - out["gpu"][0]).max() < 1e-3
    assert np.abs(out["cpu"][1] - out["gpu"][1]).max() < 0.05
