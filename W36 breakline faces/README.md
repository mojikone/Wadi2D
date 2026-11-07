# W36 breakline faces

**Status (2026-11-07): built and tested on `feature/breakline-faces`, from local `main` at `94ba97e`, not merged,
nothing pushed. The rule fails on one case of four: bank lines as breaklines keep the dam peak within 3 % of no lines on
Bidah at 10 and 20 m and on Faydh 01 at 10 m (-1.3, -2.2, -2.4 %), and lose 11.1 % on Faydh 01 at 20 m, against 10 to
36 % as crest lines in W26.** Two findings need his word. A face up to half a cell off the line takes the line's ground,
and on a gorge wall that is ground far above the face: at Faydh 20 m half the faces rise more than 0.5 m, a tenth more
than 4.3 m. Lifting only where the line is a ridge brings all four within 0.3 % of no lines, which also shows a bank on a
slope is no ridge and a breakline there adds nothing. And nothing caps the flow over a breakline: a thin crest overtopped
in a flume passes 2.6 to 3.8 times critical flow. Old jobs: 750 of 750 fingerprint items identical to `main`. Full suite
1,816 of 1,816 (29 new: 13 terrain, 8 solver with the GPU, 2 old-job hashes, 6 plugin); through the real dock 21 of 21.

## [PRESERVE-CHECK]

Written before the first edit.

- KEEP: every existing terrain kind (`crest_line`, `wall`, `spillway`, `burn_line`, `embankment`, `channel`,
  `channel_dyke`) and what it does to the faces: crest elevation, length factor, weir coefficient, natural crests, walls,
  joins, spillway snapping, the shaped crest runs; the kernels `faces.cu` and the CPU twin, untouched; every existing
  job's tables and run to the last digit (proved by fingerprints of `main` against this branch, and a test); the job
  schema for every existing field; the Structures section's existing rows, the profile editor, the start-water table;
  `plugin/wadi2d_qgis/sections/run.py` and every other dock section, not touched.
- CHANGE: a new terrain kind `breakline`. Its staircase faces take the ground along the line (the DEM by default, `z` or
  `z_constant` to override), pixel by pixel along each face, as the higher of the face's own edge and that ground; they
  carry no weir law (coefficient 0) and are left out of the natural-crest detection; the length factor stays 1. Engine
  pieces: the kind in the schema; one registry class; a per-face ground profile in `CrestFaces` read by the table
  builder (uniform grid and quadtree); a `free` mask in the face arrays that keeps the weir law off those faces; the
  mesh refines along breaklines as along crest lines; a breakline counts as a barrier a shaped object's end may tie
  to. `apply_objects` creates its list of pixel edits before the face set, so a breakline reads the edited ground: an
  order change, no change of what any other object gets. Plugin: a "Breaklines" row in Structures with an optional
  elevation field, the kind in `job_builder.py`.
- FILES: `wadi2d/config/schema.py` (kind literal); `wadi2d/terrain/objects.py` (`Breakline`, `FaceSet` fields, the
  list of edits made earlier, the ridge rows stacked at the end); new `wadi2d/terrain/ridge.py`;
  `wadi2d/tables/builder.py` (`CrestFaces` fields, `build_tables`, `_faces`); `wadi2d/tables/core.py` (`tile_tables`
  takes the profiles); `wadi2d/tables/quad.py` (the same on a mesh); `wadi2d/mesh/build.py` (`must_be_fine`);
  `wadi2d/terrain/checks.py` (`BARRIER_KINDS`); `plugin/wadi2d_qgis/sections/structures.py` (`RELATED`);
  `plugin/wadi2d_qgis/job_builder.py` (`STRUCTURE_KINDS`, `_object`); new tests under `tests/terrain/`,
  `tests/solver/`, `tests/plugin/`; this folder.

Amended on the way, nothing removed: `tests/plugin/schema_sample.json` gains the kind (a contract test holds it equal to
the engine's schema); `tests/engine/test_old_jobs_unchanged.py`, the test that holds old jobs to `main`; a paragraph in
`plugin/wadi2d_qgis/README.md` on what a breakline is for, rewritten after the rule's result.

## The rule, fixed before the first bank run (2026-11-07)

W26's four bank-line cases, Bidah and Faydh 01 at 10 m and 20 m, W26's own jobs and lines, the banks as breaklines
reading the DEM ground (what the dock sends from the suggestion layer with no elevation field). **Pass: on every one of
the four, the peak at the case's `axis` line (the dam line) lies within 3 % of the same run with no lines, rerun on this
branch.** The run with no lines is rerun rather than taken from W26, so both sides of the comparison are this code; W26's
crest-line numbers are set beside them as they were recorded. Reported whether it passes or not. The diagnostics
(`breakline_z`, `breakline_cap`) are not part of the rule.

## Design

**The name, `breakline`.** It is his word for the thing (decision 2, "a breakline on high ground is a wall until
overtopped", and his rules of 2026-11-01 for bank lines), HEC-RAS's word for a line that puts the faces on the terrain,
and the name the Suggest button already gives its layer. `crest_line` stays the weir.

**Where the line's ground lies, and how the face table uses it.** A staircase snaps every vertex to its nearest lattice
corner, so a face lies up to half a cell off the true line. The face takes the ground of the line, not of its own edge:
the k pixels along a face (k = cell / pixel) stand for the stretch of line the walk gives that face, and pixel q reads
the line at (q + 0.5) / k of that stretch, in the order the table builder walks the face (west to east on a north face,
north to south on a west face), so the profile does not depend on which way the line was drawn (test). The face table
is then built from the higher of the face's own edge (the larger of the two pixels that meet there, as before) and the
line's ground, pixel by pixel (`tile_tables`, `_raise_to`). So:

- a breakline only ever adds ground: one drawn over low ground changes no table (test, all arrays equal);
- a face is closed until the level passes the lowest point of the line's ground over that face, and above it conveys
  over the line's own profile, so a road with a sag opens at the sag first;
- a ridge in the middle of a cell, which the cell edges never see, becomes a barrier: the bank case below spills at the
  levee top, 101.01 m against 101.00, where without the lines it leaks at the bed, 99.00 m.

Rejected: one flat elevation per face, the crest line's way. Over a 20 m face a bank on a 3 % valley falls 0.6 m: a flat
maximum closes the low end that long, a flat mean misplaces both ends.

**The ground is the edited ground.** The line reads the DEM through every pixel edit of the other objects (burn lines,
embankments, channels), so a cut across a road breakline stays cut (test). That is why `apply_objects` makes its list of
edits before the face set: the breaklines come last and read it then. An `elevation` (`z` per vertex or `z_constant`)
overrides the ground, rounded to float32 as a DEM holds it, so still water cancels at the face.

**No weir law.** Every breakline face has coefficient 0 and is masked out of the natural-crest detection (`free` in
`builder._faces` and `quad._opening`). The kernels are not touched: `cw == 0` is already the plain momentum face, on the
GPU and in the CPU twin.

**Length factor 1.** Flow through a staircase face is that face's normal velocity times its own width, and summed over a
staircase that is exactly the flow across the true line at any angle (at 45 degrees: n faces of each axis carry
h dx (u + v), the line of length n dx sqrt 2 carries h (u + v) / sqrt 2 per metre). The factor exists for the weir law,
whose discharge per metre does not know the direction. A crest line puts 0.71 on every face of a 45-degree line, which
also cuts what flows along it [Likely part of W26's loss with the lines below the ground; not separated here].

**Who owns a face.** Breaklines run last and take only faces no crest line, spillway, shaped crest or wall holds (test).
Two breaklines on one face keep the higher ground pixel by pixel. A breakline end joins another barrier line within
`terrain.join_cells`, as a crest line does, but never another breakline: W26's banks are separate lines two to three cells
apart, and joined ends would close the wadi (test).

**On a mesh.** Breaklines refine like crest lines (`must_be_fine`); their faces must lie in finest tiles, a coarse one is
refused (test); profiles reach own faces and the interface faces of a fine tile beside a coarser one.

**Cost.** A job without breaklines carries `None` and the kernel gets a 1 x 1 x 1 placeholder: no memory, no work. With
them, two int32 index grids and one profile row of k float64 per breakline face. Building Bidah's 82 lines at 10 m added
under a second to the tables.

## Results

### Old jobs, to the last bit

`old_jobs_check.py`, W25's fingerprint script with three jobs added for the face tables: every existing kind on one valley
(crest line, spillway, wall, burn line, embankment, channel, channel with dykes) on the CPU and on the GPU, and a shaped
crest on a mesh, whose 18 table arrays are hashed too; with W25's rain, hyetograph with local stepping, table inflow with
stage and initial water, and the Block 2 hybrid at 40 m for 6 h on the GPU. `main` at `94ba97e` was exported with
`git archive` and run from a scratch folder, then this branch: **750 of 750 items identical**, every dataset of
`results.h5`, every GeoTIFF band, every series and the numbers of the done event (`old_jobs_compare.txt`). The test
`tests/engine/test_old_jobs_unchanged.py` holds the tables of the every-kind job and of the mesh job to `main`'s hashes.

### The small cases (tests in `tests/solver/test_breakline_flow.py`, numbers from `small_cases.py`, `twin.py`)

| Case | CPU | GPU |
|---|---|---|
| Still water at 102 m over a plane falling 5 %, a road 1.5 m high on a breakline across it, 600 s | u, v, volume and level change all 0 | the same, 0 |
| Still water at 95 m: a lake on the slope split by the road where it stands above the surface | max speed 2.5e-6 m/s, level 2.9e-6 m, volume 5e-10 | 4.3e-6 m/s, 7.6e-6 m, 6e-10 |
| Channel between two levees 1 px wide in the middle of the bank cells, filled at 4 m3/s: channel level when water first stands outside | **101.010 m with the lines, levee top 101.000**; 99.00 m without (the bed: the levees are relief inside a cell) | 101.010 m; 99.00 m |
| The same, then spilling: water outside at 6,000 s | 7,765 m3 | 7,765 m3 |
| Twin, water 0.3 m over the levees, fixed step 0.2 s, 120 s | 600 steps each; depth differs by 2.7e-5 m at most, north-face discharge by 8.4e-5 m3/s | |

### Overtopping in a flume, against critical flow (`flume.py`, `flume_cpu.json`)

Flat channel, n 0.012, crest 3 m high, head held upstream, free outfall; ratio = q / (1.7046 H^1.5), H the energy head five
cells upstream.

| Crest as | Head, m | Cell, m | q, m2/s | Ratio to critical |
|---|---|---|---|---|
| breakline, elevation on the face | 0.3 | 10 | 1.058 | **3.81** |
| breakline, elevation on the face | 0.6 | 10 | 2.620 | **3.35** |
| breakline, elevation on the face | 1.0 | 10 | 4.889 | **2.92** |
| breakline, elevation on the face | 1.5 | 10 | 7.987 | **2.62** |
| breakline, elevation on the face | 1.0 | 5 | 4.981 | 2.95 |
| breakline, elevation on the face | 1.0 | 20 | 4.793 | 2.87 |
| breakline reading a DEM ridge half a cell off the face | 1.0 | 10 | 4.856 | 2.90 |
| crest line (the cap) | 0.3, 0.6, 1.0, 1.5 | 10 | 0.259, 0.737, 1.590, 2.914 | 0.997, 0.994, 0.987, 0.977 |
| a DEM ridge on the face, no line (natural crest, the cap) | 1.0 | 10 | 1.590 | 0.987 |

[Certain, measured] With nothing to cap it, a free overfall over a breakline passes 2.6 to 3.8 times critical flow, more
at low heads, hardly depending on the cell. [Likely] The face carries the whole upstream depth over the crest, where real
flow drops to two thirds of the head, at a speed set by the full head over one cell; the staggered momentum face has no
critical section of its own, which is why decision 19 caps crest faces. A road overtopped with the water below it on the
far side is the case: a breakline passes about three times what it can.

### The rule (`bank_runs.py`, `run_rule.sh`, `results.jsonl`, `collect.py` writes `rule_table.md`, `rule.json`)

The no-line runs on this branch repeat W26's to the step (78,914, 42,220, 154,391, 88,589 steps; the same peaks), so W26's
crest-line rows compare like for like. GPU shared with other work: steps are what the solver took, no timings.

| Case | Cell | Run | Lines | Steps | Peak at axis, m3/s | Against no lines | Wet, km2 |
|---|---|---|---|---|---|---|---|
| Bidah | 10 m | no lines | 0 | 78,914 | 621.9 | | 3.283 |
| Bidah | 10 m | **bank lines as breaklines** | 82 | 75,290 | 614.0 | **-1.3 %, pass** | 3.282 |
| Bidah | 10 m | bank lines as crest lines (W26) | 82 | 262,274 | 561.4 | -9.7 % | 3.284 |
| Bidah | 20 m | no lines | 0 | 42,220 | 601.6 | | 3.679 |
| Bidah | 20 m | **bank lines as breaklines** | 82 | 45,159 | 588.5 | **-2.2 %, pass** | 3.683 |
| Bidah | 20 m | bank lines as crest lines (W26) | 82 | 131,495 | 471.3 | -21.6 % | 3.711 |
| Faydh 01 | 10 m | no lines | 0 | 154,391 | 1,873.8 | | 4.433 |
| Faydh 01 | 10 m | **bank lines as breaklines** | 225 | 157,121 | 1,829.2 | **-2.4 %, pass** | 4.481 |
| Faydh 01 | 10 m | bank lines as crest lines (W26) | 225 | 276,629 | 1,310.1 | -30.1 % | 4.623 |
| Faydh 01 | 20 m | no lines | 0 | 88,589 | 1,835.2 | | 5.398 |
| Faydh 01 | 20 m | **bank lines as breaklines** | 225 | 98,419 | 1,631.9 | **-11.1 %, fail** | 5.478 |
| Faydh 01 | 20 m | bank lines as crest lines (W26) | 225 | 140,498 | 1,183.2 | -35.5 % | 5.619 |

**3 of 4: the rule fails.** The second design line of each case moves with the first within 0.3 points. Mass error 2e-8
throughout. The steps, which crest lines tripled, rise at most 11.1 % over no lines (Bidah 10 m takes 4.6 % fewer).

### Why Faydh at 20 m, and what the diagnostics say

`raise_stats.py`, `raise_stats.json`: the breakline faces' invert against the same face with no line.

| Case | Cell | Breakline faces | Rise, median / p90 / max, m (west faces) | Faces rising over 0.5 m | Invert over the deeper cell's bottom, median / p90 |
|---|---|---|---|---|---|
| Bidah | 10 m | 4,347 | 0.13 / 0.82 / 6.8 | 20 %, 17 % | 0.7 / 2.1 m |
| Bidah | 20 m | 2,148 | 0.28 / 1.10 / 6.4 | 33 %, 27 % | 0.9 / 2.2 m |
| Faydh 01 | 10 m | 14,680 | 0.38 / 3.34 / 19.5 | 43 %, 41 % | 1.8 / 8.9 m |
| Faydh 01 | 20 m | 7,207 | 0.55 / 4.39 / 22.1 | 52 %, 49 % | 2.2 / 9.9 m |

(the two shares are west and north faces). [Likely, from these and the ridge-only runs] The staircase lies up to half a
cell off the line, 10 m at 20 m cells. A bank line on a gorge wall carries the wall's ground at the line onto a face down
in the gorge: a wall up to 22 m high where the face stood a cell's width inside the wadi, which narrows the flood section
by up to half a cell on every bank. Faydh's gorge is narrower and its walls steeper than Bidah's, and 20 m doubles the
offset, so Faydh at 20 m loses most. It is the geometry of the lines meeting the lattice, not the face law.

| Diagnostic, not part of the rule | Bidah 10 m | Bidah 20 m | Faydh 10 m | Faydh 20 m |
|---|---|---|---|---|
| breaklines with the natural-crest cap kept on their faces | -1.8 % | -2.6 % | -5.8 % | -13.0 % |
| breaklines with the layer's vertex Z as the elevation | -1.7 % | | -3.7 % | |
| breaklines lifting a pixel only where the line stands above the ground half a cell out on both sides | -0.0 % | +0.0 % | -0.0 % | -0.3 % |

The cap costs more than it saves on these lines: the owner's "no weir law" is the better of the two for banks. The
vertex Z of the suggestion stands above the DEM between simplified vertices, as W26 said, and costs a little more than the
DEM; this is why the dock does not read Z on a breakline layer. Lifting only on a ridge leaves the four cases where they
were with no lines, and that is the uncomfortable half of the finding: **a stream bank on a slope is not a ridge, so a
bank breakline either does nothing (the face on the high side already stands on higher ground than the line) or walls in
the gorge (the face on the low side); it never helps.** What a breakline does that nothing else does is a ridge inside a
cell, a levee, a road or a dyke crest: the levee case above holds to 101.01 m where without it the water leaves at 99 m.

### Through the real dock

`dock_breaklines.py` on `tests/dock/harness.py`, QGIS 3.44.8, throwaway profile, the dock's Bidah ground (the 5 m GGC
terrain, the Bidah 03 domain), 20 m, rain 60 mm/h for 1 h, 1.5 h simulated: **21 of 21** (`log_dock_breaklines.txt`;
renders in `dock_renders/`, looked at: the row sits between Burn lines and Embankments, the banks draw either side of the
wadi). The path is the user's: a run with no lines; Suggest breaklines in the Mesh section (148 bank lines along 21
thalwegs, 423 crests); the banks put on a layer with Z on its vertices and chosen as Breaklines with no field; a run. Every
line reaches the job as a `breakline` with no elevation, the engine takes them, the same 71,934 cells; the two dam lines in
the domain read 323.8 and 336.2 m3/s against 327.8 and 340.3 with no lines, **-1.2 % each**, steps 5,061 against 4,947.
An elevation field holding a value on one line only: that line carries `z_constant` 263.53, the others none, and the run
finishes. Two earlier passes failed on the scenario, not the plugin: it had no design lines, then it compared Block 2's
dam lines outside the domain, which carry nothing (`0/0`); both fixed in the scenario.

## What he must decide

1. **The rule failed on Faydh 01 at 20 m.** Keep the breakline as built (the ground of the line on a face up to half a cell
   off it), with the advice in the dock's README that banks stay refinement lines and breaklines are for ridges? Or make
   the ridge test of the diagnostic the product rule: a face pixel lifts only where the line stands above the ground half
   a cell out on both sides, which keeps all four cases within 0.3 % of no lines and still holds the levee case (checked by
   hand on the test bed, not run as a test)? The second makes a bank breakline a no-op by construction, which is what it
   is on a slope. My pick [Likely]: the second, with the half-cell distance a named setting.
2. **Nothing caps a free overfall over a breakline: 2.6 to 3.8 times critical flow.** Keep it (his instruction, and the cap
   costs the banks more: Faydh 10 m -5.8 % with it against -2.4 % without), with overtopped roads and dams left to Crest
   lines? Or cap only a face whose downstream level stands below its invert, the free overfall, which the bank runs never
   see because their faces are drowned? The second is a change to both kernels and is not built or tested here.
3. Whether the Suggest message, which still sends the layer to Crest lines, should name Breaklines or Refinement lines
   instead. Not changed here: the message is his call once 1 is decided.

## Not tested

A road, levee or dyke on real ground through a flood, the case a breakline is for (only the synthetic levee). Breaklines
on a mesh through a run (tables only: the faces equal the uniform grid's, a coarse tile refused). A resume, the full
extent, an ARF study, the CPU backend for the bank runs (GPU only; the twin is checked on the levee case). A breakline
crossing a spillway, or tied to a shaped crest on real data. The profile editor for breaklines: not wired, a breakline
takes a field or the DEM. The terrain preview refuses a job whose only structures are breaklines, as it does crest lines,
since they change no pixel. The ridge-only rule as a test of its own. Another PC: `tests/engine/test_old_jobs_unchanged.py`
holds hashes made on this CPU, and another CPU may round the builder's cube roots differently; the fingerprint script is
the arbiter then.

## Rerun

```
.venv\Scripts\python "W36 breakline faces\old_jobs_check.py" run base <work> <folder holding main's wadi2d and tests>
.venv\Scripts\python "W36 breakline faces\old_jobs_check.py" run branch <work> .
.venv\Scripts\python "W36 breakline faces\old_jobs_check.py" compare "W36 breakline faces\old_jobs_base.json" "W36 breakline faces\old_jobs_branch.json"
.venv\Scripts\python "W36 breakline faces\flume.py" cpu
.venv\Scripts\python "W36 breakline faces\small_cases.py" cpu|gpu
.venv\Scripts\python "W36 breakline faces\twin.py"
sh "W36 breakline faces/run_rule.sh"         # the rule's eight runs, then the cap and Z diagnostics
sh "W36 breakline faces/run_ridge.sh"        # the ridge-only diagnostic
.venv\Scripts\python "W36 breakline faces\raise_stats.py"
.venv\Scripts\python "W36 breakline faces\collect.py"
powershell -File tests\dock\run_check.ps1 "<full Windows path>\W36 breakline faces\dock_breaklines.py" <throwaway folder> -Copy "<full Windows path>\W36 breakline faces"
```

The terrain of the frozen cases is not committed; `bank_runs.py` reads it through W1's and W11's jobs from the main
checkout and never writes there. Runs and caches stay out of git (`.gitignore`).

