# W82 aligned streams in coarse hills

Status: built and raced, 2026-11-15; one GPU run owed (Block 2 at 20 m for the time column); branch `feature/strips-in-quadtree` (off `main` = `feature/fast-products`), not merged, not pushed.

His choice of 2026-11-15, option A: the quadtree ladder 20, 40, 80 m; tiles on continuous steep ground coarsen; the aligned
centre mesh (W46) keeps 20 m cells along the 1 km2 streams; the plains stay at 20 m; local time stepping lets coarse tiles
step longer. The piece W45 and W46 left unbuilt: a stream must no longer force its tile fine.

## The rule for the race, written before the runs

Faydh 01, W56's 20 m centre job, dam axis, against the converged 5 m squares, **1,796.2 m3/s**. The 20 m aligned mesh with
every tile at 20 m reads +3.5 % (W56). **Pass: the hills at 40 m and at 80 m read within +/-5.5 % of 1,796.2** (that +3.5 %
plus 2 points, the coordinator's suggestion), and the books close under 1e-6. Cell counts and run times are recorded, not
gated.

## What is built

- **The steep rule** (`mesh.steep_slope`, 0 off, 0.20 his rule; `mesh/refine.py: steep_levels`). An aligned block of 2 x 2
  lattice squares (1,280 m at 20 m cells) coarsens to 40 m where the mean slope of its 5 m analysis pixels inside the domain
  exceeds the threshold; a block of 4 x 4 squares (2,560 m) to 80 m where all four of its 40 m blocks do. With the rule on, the
  stream and slope-break rules are off and no stream analysis runs: the streams are the strip's. Zones, mesh lines, and the
  lines that must sit on finest faces (crests, walls, boundaries, design lines) still refine as before.
- **The strip inside coarse tiles** (`strips/quad.py`). The centre generator runs on the finest lattice under the mesh, as
  on the uniform grid. A coarse cell is one cell, so where the strip takes part of one it takes all of it: the rest of that
  cell becomes squares of the strip at 20 m (`forced` in `centres.lattice_centres`), framed by the finest positions round
  them, so the strip's edge stays on lattice edges and its cells tile the hole to the digit. The quadtree is rebuilt from the
  same wanted levels with the hole taken out. The ghosts are the cells beyond the strip's edge, fine or coarse; a coarse
  ghost's edge carries two or four strip faces, summed into its one closed face as on the uniform grid.
- **Ghosts of any size in the hybrid step** (`strips/hybrid.py`, `strips/hybrid_gpu.py`, `solver/poly/gpu.py`,
  `kernels/poly.cu`). The ghost's Perot and Green-Gauss sums, its advection rate, its outflow limit, its source term and the
  interface velocity use the ghost's own cell size, read from its area, in place of the grid's one `dx`; on the uniform grid
  the numbers are the same. A coarse ghost's sides that face a tile of another size count as closed for its gradient and
  advection sums only (its discharges still enter its Perot sum).
- **The run** (`run.py: _mesh_strip_tables`): a job with `mesh.enabled` and `strips.enabled` (generator `centres`) now runs,
  where it was refused. The strip's tiles are pinned to the smallest step, as on the uniform grid's local stepping (W45).

## Tests (`tests/strips/test_strips_in_quadtree.py`, CPU)

| Test | Result |
|---|---|
| A V valley, steep west at 40 m, gentle east at 20 m: the strip and the cells left tile the mesh's domain | to 1e-9; cells 0.8 x the uniform aligned mesh's or fewer |
| Still water 30 to 56 m deep, the coarse ghosts beside the strip wet, 300 s | volume to 1e-10, squares under 1e-5 m/s, strip cells 6e-6 m/s; at 340 m deep 9e-5 m/s, the quadtree alone 3e-5 |
| A 20 mm storm through the coarse hills against the same job on the uniform aligned mesh | books under 1e-6 on both; peak 30.51 against 29.29 m3/s, +4.2 % (rule 5 %) |
| W3's channel, 3 of 4 blocks at 40 m, the strip inside them (rule 3 % of normal depth) | 0 degrees 1.003, 45 degrees 1.008 |

## Found on the way

- **Initial water levels on a quadtree read the polygon at the finest cells**: a coarse cell partly outside the polygon starts
  with the mean of a raster that is dry outside it, so a level polygon drawn to the domain's edge started the coarse cells that
  straddle the north and west edges up to 98 m low on this valley, and the "still" water ran at 2.5 m/s. Not caused here; the
  test draws its polygon past the edge. A user's reservoir polygon ending inside coarse cells gets the same partial fill.

## Faydh 01 race (`race.py`, jobs and results in `runs/`, `race.json`)

W56's `ce20` job, 16 h, local radius, dam axis; `q40` and `q80` the same job with `mesh.enabled`, `steep_slope` 0.20,
`coarse_dx` 40 or 80, local time stepping on. GPU, one job at a time, the card otherwise idle (a CPU run of mine beside it).

| Run | Squares (20 / 40 / 80 m) | Strip cells | Cells | Peak, m3/s | Against 1,796.2 | Pass (5.5 %) | Steps | Loop, s | Tables, s | Books |
|---|---|---|---|---|---|---|---|---|---|---|
| `ce20`, all 20 m | 165,249 | 22,504 | 187,753 | 1,859.6 | +3.53 % | yes | 96,904 | 50.3 | 94.6 | -1.6e-8 |
| `q40`, hills 40 m | 45,070 | 25,747 | 70,817 | 1,865.6 | +3.86 % | yes | 102,233 | 78.0 | 143.5 | -1.8e-8 |
| `q80`, hills to 80 m | 20,703 (5,929 / 7,104 / 7,670) | 31,035 | 51,738 | 1,839.8 | +2.43 % | yes | 102,137 | 91.1 | 145.1 | -1.9e-8 |
| `ce20c`, CPU twin | | | | 1,875.8 | +4.43 % | yes | | 1,416.0 | 79.1 | 4.5e-9 |
| `q40c`, CPU twin | | | | 1,852.4 | +3.13 % | yes | | 1,237.0 | 132.9 | 3.9e-9 |
| `q80c`, CPU twin | | | | 1,853.3 | +3.18 % | yes | | 1,399.6 | 291.6 | 4.5e-9 |

- **The rule passes at 40 and 80 m on both backends**: against the all-20 m aligned mesh the coarse hills move the dam-axis
  peak by +0.3 and -1.1 points on the GPU, -1.3 and -1.3 points on the CPU. The two backends part by up to 0.9 % on the same
  job, the run's own sensitivity (W33), so the hills' effect is inside that noise. CPU times are not clean: they shared
  the machine with other workers' tests and the Block 2 builds.
- **3.6 x fewer cells, and slower on the GPU**: 91 s against 50 s. The step is the strip's 20 m cells' (dt min 0.09 s,
  the steps the same within 5 %), every hill tile holds a ghost of the strip and is pinned to the smallest step, so local
  stepping saves nothing (3,907,683 tile-steps in 102,137 steps: 38.3 of the 39 tiles every step), and a quadtree step launches about three times the kernels of a uniform one. W10 found the
  same below about 1 M cells; Faydh has 0.19 M. The strip grows by 8,500 cells (the rest of the coarse cells it reaches
  into, at 20 m).
- Tables take 50 s longer: the centre generator runs twice (the second time with the forced squares) and the quadtree's
  tables are not cached.

## Block 2 (`block2.py`, jobs and results in `runs_block2/`)

W79's full-2D aligned job (20 m, centre generator, the five dams on the grid, 251 mm in 24 h with the ARF), the first 13 h,
through the storm's peak, no maps; `b40` and `b80` with the mesh on, `steep_slope` 0.20, local stepping on. GPU, one job
at a time. The 20 m column is W79's own `run1_full_2d_aligned` read over the same 13 h: **not like for like on time** (it
wrote a map every 900 s, local stepping off). The clean `b20` run was stopped before it reached the GPU, on the
coordinator's word that the owner's W79 reruns come first; it is owed.

| | 20 m everywhere (W79) | Hills 40 m (`b40`) | Hills to 80 m (`b80`) |
|---|---|---|---|
| Squares | 2,941,116 | 1,426,159 | 1,182,091 |
| Strip cells | 542,980 | 588,284 | 649,336 |
| Cells | 3,484,096 | 2,014,443 (0.58 x) | 1,831,427 (0.53 x) |
| Tiles | 3,604 | 1,847 | 1,565 |
| Steps in 13 h | about 74,300 | 66,353 | 66,193 |
| Solver, s per simulated hour | 31.7 (with maps) | 26.4 | 25.1 |
| Tile-steps over tiles x steps | | 0.93 | 0.92 |
| Tables, s | 1,493 | 2,731 | 3,190 |
| Books | 7e-9 | -1e-9 | -3e-9 |
| Bidah 03 inflow peak, m3/s | 415.6 | 400.7 (-3.6 %) | 391.1 (-5.9 %) |
| Faydh 01 inflow | 1,573.0 | 1,557.8 (-1.0 %) | 1,513.4 (-3.8 %) |
| R2A inflow | 2,523.0 | 2,504.4 (-0.7 %) | 2,446.1 (-3.0 %) |
| R5A inflow | 1,111.7 | 1,100.2 (-1.0 %) | 1,083.0 (-2.6 %) |
| Z4C inflow | 1,435.1 | 1,432.2 (-0.2 %) | 1,415.4 (-1.4 %) |

- **Cells nearly halve, the time falls by about a fifth** [the 20 m time is not clean]. The step is still the 20 m
  cells' (dt min 0.29 s); 92 to 93 % of the tiles step every smallest step, because a tile that holds a ghost of the strip is
  pinned and nearly every hill tile holds one. The saving is the cell count alone, less the quadtree's extra launches.
- **Going from 40 to 80 m buys 9 % of the cells and costs 2 to 2.5 more points at the dams.** The plain's 20 m squares and
  the strip are what is left; the strip grows 106,000 cells at 80 m (the rest of the coarse cells it reaches into, as 20 m
  squares).
- **Every dam inflow peak falls as the hills coarsen**, 0.2 to 3.6 % at 40 m and 1.4 to 5.9 % at 80 m, Bidah 03 the most. No
  rule was set for Block 2 before the runs, so none is called passed or failed. [Likely] the coarse hillslope cells
  deliver their rain to the streams a little later and flatter (W10: a coarse cell on a slope reads shallower); Faydh's own
  race moved +0.3 and -1.1 points, on a domain whose hills are a smaller share.
- **The tables take twice as long**: the centre generator runs twice (the second time with the forced squares), and the
  quadtree's tables are not cached. Other workers' builds shared the CPU.

## Not done

- The clean 20 m Block 2 run for the time column (`b20`: about 25 min of tables, 7 min of GPU).
- The strip's tiles stepping longer than the strip: today a ghost's tile is pinned to the smallest step, so local time
  stepping has almost nothing to act on. Letting a coarse tile step 2 or 4 strip steps needs the strip sub-stepped inside
  each level's step, a change to the level stepper and the hybrid hooks; not attempted.
- The rest of a coarse cell joins the strip as 20 m squares. Larger polygons there (or the ghost cell split by the strip's
  edge) would take most of the strip's growth back; not built.
- The products: pixel maps, the time slider and Make map on a run with the mesh and strips together are untested; the race
  and Block 2 runs wrote series only. The dock has no control for `mesh.steep_slope`. Resume, a breach, inflow lines and
  hand-backs on the mixed mesh are untested. The ring generator (`strips.generator: rings`) is refused with the mesh.
- A lumped subbasin's inflow entering a coarse cell beside the strip, and boundary lines: boundaries refine their tiles
  (`mesh.refine_lines`), so the strip's keep-out ring is on 20 m cells as before; not tested apart from the two real jobs.

## Sources

- HEC-RAS 2025 mesh generation (CWEMF 2024, `cwemf.org/wp/wp-content/uploads/2024/11/18.6-RAS-2025-Mesh-Gneration-Explicit-Solver.pdf`): a refined channel flanked by coarse overbanks, sizes graded along the arcs.
- RAS Commander, flowline refinement regions (`ras-commander.readthedocs.io/en/latest/user-guide/flowline-refinement-regions/`), after HEC's "Aligning Cell Faces in Channels with Refinement Regions".
- TUFLOW TT153 quadtree and SGS (`tuflow.com/training/training-catalogue/tt153-quadtree-and-sub-grid-sampling/`) and the 2020-10 release notes: coarse HPC cells carry channels at any orientation with SGS. How TUFLOW HPC steps a quadtree's levels was not found in what was read [not checked].
