"""A breakline's faces: the ground along the line where the line is a ridge, closed until passed, then capped
at critical flow on the energy head (W36; the ridge rule and the cap of W43).

The bed is 1 m pixels on a 10 m grid whose origin is one padding cell west and north of (0, 320): pixel column c holds
x = c - 10 + 0.5, so a ridge drawn on x = 165.5 sits in pixel column 175, in the middle of the cells 160 to 170.
"""

from __future__ import annotations

import numpy as np
import pytest

from tests.terrain.helpers import GROUND, flat_bed, grid_of, obj
from wadi2d.config.constants import CRITICAL_WEIR_COEFF
from wadi2d.config.schema import Tables, Terrain
from wadi2d.grid.quad import QuadGrid
from wadi2d.tables import ArrayBed, build_tables
from wadi2d.tables.quad import build_quad_tables
from wadi2d.terrain import Ground, apply_objects
from wadi2d.terrain.crest import NORTH, staircase
from wadi2d.terrain.ridge import face_stations

RIDGE = 2.0
"""Height of the ridge above the plain, m."""
NORTH_SOUTH = [(165.5, 300.0), (165.5, 20.0)]
CFG = Terrain()
LIFT_ALL = Terrain(breakline_ridge_cells=0.0)
"""Every pixel to the line's ground, ridge or not: W36 as built, for the tests of the profile machinery."""


def ridged_bed(column: int = 175, height: float = RIDGE) -> ArrayBed:
    """The flat bed with a ridge one pixel wide down one column of pixels."""
    z = flat_bed().z.copy()
    z[:, column] = GROUND + height
    return ArrayBed(z, 1.0)


def edits_of(objects, bed: ArrayBed, cfg: Terrain = CFG):
    grid = grid_of()
    return apply_objects(grid, objects, 1.0, cfg, Ground(bed, grid.x0, grid.y0)), grid


def tables_of(objects, bed: ArrayBed, cfg: Terrain = CFG):
    edits, grid = edits_of(objects, bed, cfg)
    return build_tables(grid, bed, Tables(), 0.03, edits.crest, edits.edit, edits.lining), edits.crest, grid


def west_faces(tables, name: str) -> np.ndarray:
    return tables.grid.from_tiles(getattr(tables, name))


def test_a_ridge_inside_a_cell_closes_the_faces_beside_it_up_to_its_top():
    bed = ridged_bed()
    with_line, crest, grid = tables_of([obj("breakline", NORTH_SOUTH)], bed)
    without = build_tables(grid, bed, Tables(), 0.03)
    column = round((165.5 - grid.x0) / grid.dx)
    rows = np.nonzero(crest.xridge[:, column] >= 0)[0]
    assert rows.size == 28
    assert np.all(crest.ridge == GROUND + RIDGE)
    fl, fl0 = west_faces(with_line, "flx"), west_faces(without, "flx")
    zmin = with_line.zmin
    # the invert of each line face is the ridge top: its depth over the lower cell's lowest point is the ridge height
    np.testing.assert_allclose(fl[rows, column] + zmin[rows, column - 1], GROUND + RIDGE)
    assert np.all(fl0[rows, column] + zmin[rows, column - 1] == GROUND)  # the cell edge alone sees the plain
    # the cap: negative, so the kernel reads the energy head, as it does on a shaped crest
    assert np.all(west_faces(with_line, "cwx")[rows, column] == -CRITICAL_WEIR_COEFF)


def test_without_the_cap_the_faces_carry_no_weir_law():
    with_line, crest, _grid = tables_of([obj("breakline", NORTH_SOUTH)], ridged_bed(), Terrain(breakline_cap=False))
    column = round((165.5 - grid_of().x0) / grid_of().dx)
    rows = np.nonzero(crest.xridge[:, column] >= 0)[0]
    assert rows.size == 28
    assert np.all(west_faces(with_line, "cwx")[rows, column] == 0.0)


def test_a_bank_on_a_slope_is_no_ridge_and_lifts_nothing():
    # a plane rising 1 % east: the ground half a cell east of the line stands above the line, so nothing is lifted
    # and every table is the one without the line (W36's finding, now the rule)
    grid = grid_of()
    ny, nx = grid.shape[0] * 10, grid.shape[1] * 10
    x = grid.x0 + np.arange(nx) + 0.5
    rising = ArrayBed(np.tile(GROUND + 0.01 * x, (ny, 1)), 1.0)
    with_line, crest, _grid = tables_of([obj("breakline", NORTH_SOUTH)], rising)
    without = build_tables(grid, rising, Tables(), 0.03)
    assert crest.ridge is None and not np.any(crest.xridge >= 0)
    for name in ("flx", "frx", "efx", "cwx", "ftabx", "fly", "cwy"):
        np.testing.assert_array_equal(getattr(with_line, name), getattr(without, name), err_msg=name)
    _lifted, crest_all, _grid = tables_of([obj("breakline", NORTH_SOUTH)], rising, LIFT_ALL)
    assert crest_all.ridge is not None  # W36 as built would have walled the slope


def test_the_faces_carry_the_energy_cap_not_the_natural_depth_cap():
    # a ridge exactly on a cell edge is a natural crest without the line, and no crest at all with it
    edge = 170 + 10  # pixel column just east of x = 170, the cell edge the line snaps to
    bed = ridged_bed(edge)
    line = obj("breakline", [(170.0, 300.0), (170.0, 20.0)])
    with_line, crest, grid = tables_of([line], bed)
    without = build_tables(grid, bed, Tables(), 0.03)
    column = round((170.0 - grid.x0) / grid.dx)
    rows = np.nonzero(crest.xridge[:, column] >= 0)[0]
    assert np.all(west_faces(without, "cwx")[rows, column] == pytest.approx(CRITICAL_WEIR_COEFF))
    assert np.all(west_faces(with_line, "cwx")[rows, column] == -CRITICAL_WEIR_COEFF)
    np.testing.assert_array_equal(west_faces(with_line, "flx"), west_faces(without, "flx"))


def test_a_breakline_on_low_ground_changes_no_elevation():
    # the line's ground is the plain, no higher than the cell edges: every table is the one without it
    bed = flat_bed()
    with_line, _crest, grid = tables_of([obj("breakline", NORTH_SOUTH)], bed)
    without = build_tables(grid, bed, Tables(), 0.03)
    for name in (
        "zmin",
        "zbar",
        "hc",
        "dtab",
        "flx",
        "frx",
        "glx",
        "grx",
        "efx",
        "cwx",
        "ftabx",
        "fly",
        "ftaby",
    ):
        np.testing.assert_array_equal(getattr(with_line, name), getattr(without, name), err_msg=name)


def test_an_elevation_given_overrides_the_ground_and_keeps_the_float32_grid():
    line = obj("breakline", NORTH_SOUTH, z_constant=101.3)
    _tables, crest, _grid = tables_of([line], ridged_bed())
    assert np.all(crest.ridge == float(np.float32(101.3)))
    sloped = obj("breakline", NORTH_SOUTH, z=[101.0, 100.5])
    _tables, crest, _grid = tables_of([sloped], flat_bed())
    assert crest.ridge.max() <= 101.0
    assert crest.ridge.min() >= 100.5
    assert crest.ridge.max() - crest.ridge.min() > 0.4


def test_a_profile_follows_the_ground_pixel_by_pixel_whichever_way_the_line_was_drawn():
    grid = grid_of()
    ny, nx = grid.shape[0] * 10, grid.shape[1] * 10
    x = grid.x0 + np.arange(nx) + 0.5
    rising = ArrayBed(np.tile(GROUND + 0.01 * x, (ny, 1)), 1.0)  # rising 1 % east
    east_west = [(300.0, 165.5), (20.0, 165.5)]
    west_east = east_west[::-1]
    a = apply_objects(grid, [obj("breakline", east_west)], 1.0, LIFT_ALL, Ground(rising, grid.x0, grid.y0)).crest
    b = apply_objects(grid, [obj("breakline", west_east)], 1.0, LIFT_ALL, Ground(rising, grid.x0, grid.y0)).crest
    assert a.ridge.shape == b.ridge.shape
    rows_a = a.ridge[a.yridge[a.yridge >= 0]]
    rows_b = b.ridge[b.yridge[b.yridge >= 0]]
    np.testing.assert_array_equal(rows_a, rows_b)
    # along each north face the ground rises west to east, as the builder walks it, by 0.01 a pixel
    np.testing.assert_allclose(np.diff(rows_a, axis=1), 0.01, atol=1e-9)


def test_face_stations_split_each_stretch_evenly_in_the_builders_order():
    grid = grid_of()
    st = staircase(grid, [(20.0, 165.5), (300.0, 165.5)])
    along = face_stations(st, 10, grid.dx, 280.0)
    north = st.axis == NORTH
    assert north.all()
    assert np.all(np.diff(along, axis=1) > 0.0)  # drawn west to east: stations rise with the pixels
    assert along.min() >= 0.0
    assert along.max() <= 280.0


def test_the_length_factor_stays_one_on_a_diagonal():
    diagonal = obj("breakline", [(20.0, 300.0), (300.0, 20.0)])
    crest = edits_of([diagonal], ridged_bed(), LIFT_ALL)[0].crest
    assert np.all(crest.xlen == 1.0)
    assert np.all(crest.ylen == 1.0)
    assert (crest.xridge >= 0).sum() > 20 and (crest.yridge >= 0).sum() > 20


def test_a_breakline_yields_the_faces_a_crest_line_holds():
    dam = obj("crest_line", [(20.0, 160.0), (300.0, 160.0)], z_constant=103.0)
    along = obj(
        "breakline", [(60.0, 160.5), (260.0, 160.5)]
    )  # on the dam's own faces for 200 m, then its own
    crest = edits_of([along, dam], ridged_bed())[0].crest
    held = ~np.isnan(crest.yz)
    assert held.sum() == 28
    assert not np.any(crest.yridge[held] >= 0)
    assert np.all(crest.yc[held] == CRITICAL_WEIR_COEFF)
    assert np.nanmax(crest.yz) == 103.0
    assert crest.ridge is None


def south_end(crest, x: float) -> int:
    column = round((x - grid_of().x0) / grid_of().dx)
    return int(np.nonzero(crest.xridge[:, column] >= 0)[0].max())


def test_two_breaklines_never_join_but_one_joins_a_crest_line():
    # two banks ending two cells apart would close the channel between them if they joined
    left = obj("breakline", [(150.0, 300.0), (150.0, 100.0)])
    right = obj("breakline", [(170.0, 300.0), (170.0, 100.0)])
    crest = edits_of([left, right], flat_bed(), LIFT_ALL)[0].crest
    assert not np.any(crest.yridge >= 0)  # no face runs across between them
    alone = south_end(crest, 150.0)
    dam = obj("crest_line", [(100.0, 85.0), (300.0, 85.0)], z_constant=103.0)
    crest = edits_of([left, dam], flat_bed(), LIFT_ALL)[0].crest
    assert south_end(crest, 150.0) == alone + 1  # walked on past its own end to meet the dam


def test_the_ground_read_is_the_edited_ground():
    # a burn line across a ridge breakline cuts the ridge where it crosses: a cut through a road stays open
    burn = obj("burn_line", [(20.0, 160.5), (300.0, 160.5)], depth=3.0, width=6.0)
    crest = edits_of([obj("breakline", NORTH_SOUTH), burn], ridged_bed())[0].crest
    assert crest.ridge.max() == GROUND + RIDGE
    assert crest.ridge.min() == GROUND + RIDGE - 3.0


def test_a_breakline_without_ground_or_elevation_is_refused():
    with pytest.raises(ValueError, match="no elevation"):
        apply_objects(grid_of(), [obj("breakline", NORTH_SOUTH)], 1.0, CFG)


def test_old_kinds_leave_no_breakline_trace():
    dam = obj("crest_line", [(20.0, 160.0), (300.0, 160.0)], z_constant=103.0)
    crest = edits_of([dam, obj("wall", NORTH_SOUTH)], flat_bed())[0].crest
    assert crest.xridge is None and crest.yridge is None and crest.ridge is None


def test_a_mesh_takes_the_same_faces_as_the_uniform_grid():
    mask = np.zeros((64, 128), bool)
    mask[2:-2, 2:-2] = True
    level = np.array([[0, 0, 1, 1], [0, 0, 1, 1]], np.int32)
    quad = QuadGrid.from_levels(mask, 0.0, 640.0, 10.0, level)
    z = np.full((64 * 10 + 20, 128 * 10 + 20), GROUND)
    z[:, 255 + 10] = GROUND + RIDGE  # x = 255.5, inside the fine tiles
    bed = ArrayBed(z, 1.0, 10, 10)
    line = obj("breakline", [(255.5, 620.0), (255.5, 20.0)])
    edits = apply_objects(quad, [line], 1.0, CFG, Ground(bed, quad.x0, quad.y0))
    tables = build_quad_tables(quad, bed, Tables(), 0.03, edits.crest)
    column = round((255.5 - quad.x0) / quad.dx)
    rows = np.nonzero(edits.crest.xridge[:, column] >= 0)[0]
    flx = quad.from_tiles(tables.flx[: quad.ntiles])
    zmin = tables.zmin
    np.testing.assert_allclose(flx[rows, column] + zmin[rows, column - 1], GROUND + RIDGE)
    assert np.all(quad.from_tiles(tables.cwx[: quad.ntiles])[rows, column] == -CRITICAL_WEIR_COEFF)
    z[:, 1000 + 10] = GROUND + RIDGE  # a ridge under the line: the rule lifts only a ridge, and a lifted face
    coarse = obj("breakline", [(1000.5, 620.0), (1000.5, 20.0)])  # in a coarse tile is refused
    edits = apply_objects(quad, [coarse], 1.0, CFG, Ground(bed, quad.x0, quad.y0))
    with pytest.raises(ValueError, match="coarse tiles"):
        build_quad_tables(quad, bed, Tables(), 0.03, edits.crest)
