# W43 breakline cap

**Status (2026-11-07): built on `feature/breakline-cap`, which carries W36's breakline faces merged onto `main`; not
merged. His rules of 2026-11-07: a breakline is never a barrier, it reflects high ground where the faces fall on it;
the cap is TUFLOW HPC's, on the upstream energy head, tested on the EA benchmarks and the Iber flume before it ships.
Built: the ridge rule (a face lifts only where the line stands above the ground half a cell out on both sides) and the
cap (a lifted face passes at most critical flow on the upstream energy head). In the flume a breakline passes 0.987 to
1.000 of critical at heads of 0.3 to 1.5 m, against 2.6 to 3.8 uncapped; the levee case still holds to 101.01 m; still
water stays still. **Found on the way: the energy-head cap's approach velocity, as W8 built it for shaped crests, read a
gated advection velocity that mirrors the face's own velocity where its neighbour is exactly still; the CPU twin holds
such exact zeros on a symmetric channel and the GPU does not, so the two backends parted by 22 % on the levee faces by
step 50. The head now reads the upstream cell's velocity from its other three faces, raw: the backends agree to 4 um,
and W8's dykes move from 0.9622 / 0.9895 of critical (straight / diagonal) to 0.9627 / 1.0100, inside W8's 5 % rule.
That is an altered behaviour of shaped crests, declared below; it waits for his word.** The EA tests and the Iber flume
are not run yet: see "The gate".

## [PRESERVE-CHECK] [BROAD]

- KEEP: every terrain kind and what it does; W36's breakline as the user sees it (a Breaklines row, the DEM read along
  the line, closed until passed); every old job without a breakline to the last digit, cache key and hash included; the
  kernels' every other step; the natural-crest cap of the DEM's own ridges (depth-based, positive coefficient), untouched.
- CHANGE:
  1. `terrain.breakline_ridge_cells` (0.5): a breakline lifts a face pixel only where the line's ground stands above the
     ground that many cells out on both sides. A bank on a slope lifts nothing; a road, levee or dyke crest lifts its
     faces. 0 lifts every pixel, W36 as built.
  2. `terrain.breakline_cap` (on): a lifted breakline face carries the critical-flow cap on the energy head (the same
     negative-coefficient path W8 built for shaped crests). Off, the face is uncapped, W36 as built.
  3. **The cap's head, both kernels, step [6]:** the approach velocity was `um`/`up`, the gated advection velocities
     (`mirror_dry_faces`: a neighbour face at exactly zero gives this face's own velocity). It is now the upstream cell's
     velocity from its other three faces: the same-axis neighbour face raw, and the mean of the cell's two transverse
     faces; this face's own flow is left out, as D-Flow FM leaves the weir's own out of its upstream velocity. This
     touches every shaped crest (embankment, channel dyke, resolved crest lines with a negative coefficient) wherever the
     upstream face was exactly still or the approach flow was oblique.
- FILES: `wadi2d/config/schema.py`; `wadi2d/terrain/ridge.py` (`ridge_profiles` with the rule, `lay_ridges` with the
  coefficient); `wadi2d/terrain/objects.py` (`Breakline`); `wadi2d/tables/builder.py` and `tables/quad.py` (a breakline
  face keeps its given coefficient); `wadi2d/run.py` (the two settings in the cache key and the hash only when a
  breakline is in the job); `wadi2d/solver/gpu/kernels/faces.cu` and `wadi2d/solver/cpu/kernels.py` (one block each);
  W36's tests amended, four new ones; `tests/plugin/schema_sample.json`.

## The rule, fixed before the runs

1. Still water across a breakline stays still, on both backends (W36's test).
2. The levee case holds to the levee top (101.01 m) and spills after it (W36's test).
3. The flume: a breakline passes 0.97 to 1.01 of critical flow on the energy head at 0.3, 0.6, 1.0 and 1.5 m of head, as
   a crest line does; uncapped it passes W36's 2.6 to 3.8.
4. CPU and GPU within 1e-3 m of depth on the levee case (W36's test).
5. W8's shaped-crest tests pass as they are, within their 5 % rules.
6. W36's four bank cases: within 3 % of no lines (the rule of W36), through the dock on Bidah.

## Results

| Case | Before (W36 branch) | This branch | |
|---|---|---|---|
| Flume, breakline, head 0.3 / 0.6 / 1.0 / 1.5 m | 3.81 / 3.35 / 2.92 / 2.62 x critical | **0.987 / 0.991 / 1.000 / 1.000** | PASS |
| Flume, crest line, the same heads | 0.997 / 0.994 / 0.987 / 0.977 | 0.985 / 0.985 / 0.986 / 0.976 | PASS (within W8's 5 %) |
| Flume, breakline uncapped (`breakline_cap: false`) | | 3.806 / 3.351 / 2.926 / 2.621 | W36 reproduced |
| Levee between two breakline banks, 1 px wide inside the cells | holds to 101.010 m | holds to 101.010 m | PASS |
| Still water over and against a diagonal road, CPU and GPU | 0 | 0 | PASS |
| CPU against GPU, water 0.3 m over the levees, 600 fixed steps of 0.2 s | 2.7e-5 m | **4.1e-6 m**, spilled volume ratio 0.99999 | PASS |
| W8 embankment, straight, against critical along its length | 0.9622 (main) | 0.9627 | PASS |
| W8 embankment, diagonal | 0.9895 (main) | 1.0100 | PASS |
| W36's tests (23), W8's shaped-crest, Block 2 earthworks, mesh and old-job tests (34) | | 57 of 57 | |
| W36's old-jobs fingerprint, today's `main` against this branch, both after the phantom-series change (`W36 breakline faces/old_jobs_base_2b657f7.json`, `old_jobs_cap_c782214.json`) | | **662 of 662 items identical** on all eight jobs, the every-kind jobs with embankments and channel dykes on the CPU and the GPU and the shaped crest on a mesh included: the altered head moves no recorded result | PASS |
| Full suite on the branch (`--ignore=tests/dock`) | W36: 1,816 of 1,816 | 1,876 collected, none failed | PASS |
| W36's dock scenario on Bidah at 20 m, banks as Breaklines (`log_dock_breaklines_w43.txt` in `W36 breakline faces`) | -1.2 % at both dam lines, steps 5,061 against 4,947; 21 of 21 | **-0.0 % at both** (327.7 against 327.8, 340.2 against 340.3 m3/s), steps 4,947 against 4,947: the banks are a no-op, as the rule says; a line given an elevation field lifts and reads -1.8 %; 21 of 21 | PASS |

### The parity finding

The cap's head on a shaped crest (W8) is `eup + ua^2 / 2g`, with `ua` the velocity of the face before this one in the
flow's direction: "the cell before the face has already spent its velocity head". W8 took `ua` from `um` / `up`, the
velocities the momentum advection uses, which pass through `gated`: with `mirror_dry_faces` (on by default) a neighbour
face at exactly zero gives this face's own velocity instead. On the levee case the face between the two channel rows
carries nothing by symmetry. The CPU twin holds it at exactly 0.0 (40 of 40 faces, every step); the GPU holds a residue
of 1e-14 to 1e-11 from step 2 on. So the CPU's cap read the levee face's own velocity head and the GPU's read none:

| Fixed step | CPU levee velocity, m/s | GPU | Capped faces, GPU / CPU |
|---|---|---|---|
| 1 | -0.0588 | -0.0588 | 1.000000 |
| 5 | -0.2912 | -0.2910 | 0.999563 |
| 50 | **-1.129** | **-0.671** | 0.784 |

With `mirror_dry_faces` off both give -0.67129. A face fed its own velocity head is the identity the overfall note of
W40 warned of: the bound then binds on nothing. The raw neighbour alone cured the parity (4e-6 m) but read W8's diagonal
dyke at 0.917 of critical: on a staircase, a crest face's same-axis neighbour is often another face of the same
staircase, closed, so the approach head vanished. The upstream cell's velocity from its other three faces (the same-axis
neighbour raw and the mean of its two transverse faces) keeps the parity and gives the dyke 1.010. It is TUFLOW's
upstream energy on a breakline face and D-Flow FM's upstream velocity with the weir face left out, as far as the
research read them [Likely]; the exact form is this engine's.

## The gate (his word: the EA benchmarks and the Iber flume before it ships)

Not run. What they need, read from `W42 benchmark data`:

- **EA Test 1** (a sill, the one test with a stated answer: peak 10.35 m, final 10.25 m): a water-level boundary that
  follows a time series (9.7 m, then 10.35 from 60 to 660 min, then 9.7). The engine's `stage` boundary holds one level.
  **Needs a stage series on the boundary**, a small feature. The sill is then run as the DEM's own crest and as a
  breakline drawn on it, to show the cap against the stated answer.
- **EA Test 3** (momentum over a 0.25 m obstruction, the full-SWE consensus a 5 to 6 cm rise at point 2): an inflow of
  65.5 m3/s spread along the 100 m left edge of a dry bed. The engine's inflow is a point that shares by depth, all on
  the lowest cell when dry. **Needs a flow boundary along a line.** The obstruction then runs as the DEM's own crest and
  as a breakline.
- **EA Test 7** (Upton-upon-Severn, 1 m LiDAR, 72 h, bank and embankment crest lines with elevations): the levee case
  of record. Control levels 12.13 m (floodplain 1) and about 12.5 m (floodplain 2), read from the crest lines and the
  DEM, not the report's rounded figures. A day's work with the 20 m grid.
- **Iber weir flume** (nine weirs, five oblique): centimetre-scale weirs against a 0.5 m pixel: a synthetic fine DEM or a
  Froude-scaled geometry, to be decided.

## Rerun

```
.venv\Scripts\python -m pytest tests/terrain/test_breakline.py tests/solver/test_breakline_flow.py tests/engine/test_earthworks_solver.py
powershell -File tests\dock\run_check.ps1 "<checkout>\W36 breakline faces\dock_breaklines.py" <throwaway> -Copy "<checkout>\W36 breakline faces"
```
