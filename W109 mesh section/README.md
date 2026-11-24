# W109 mesh section: the Mesh section rebuild (his go of 2026-11-23)

Branch `feature/mesh-section-v2` off `feature/fast-products` (`7239a26`); not merged, not pushed. His requests of
2026-11-17 (W94 README, last paragraphs) and W108's finding (patchy hill threads on 20 m squares draining under 1 km2,
outside every aligned corridor).

## Phase 1: a progress bar beside every long action (`d3ec5d9`, `03d7fb8`)

- KEEP: the Run section's message line, every command's own last event and its parser, EngineQuery's `done` (the
  whole stdout), the other 17 users of EngineQuery.
- CHANGE: `wadi2d breaklines`, `domain` (complete, trim, align), `basin` and `mesh` print
  `{"ev": "progress", "task", "stage", "pct"}` lines on stdout, flushed, before their own event (`wadi2d/engine/steps.py`;
  off for every library caller and after each command). EngineQuery gains a `progress` signal. A bar under each button
  (`plugin/wadi2d_qgis/action_bar.py`): it moves while the engine starts, then fills with the percentage and names the
  stage; the button reads "...: working..." and waits. Complete upstream, Trim and Align share one bar under their row,
  the pressed button the busy one. Suggest's moving bar of `e380a88` became this bar.
- Stages: Suggest 5 (reading the ground, flow, streams, the banks stream by stream, crests, writing); domain 4 to 6
  (reading, flow directions, following the water, the edge, a widening, the streams that leave); basin 6; Build mesh 4
  on squares, 6 with the aligned cells (the floor line by line, the placing, writing).
- Tests: `tests/engine/test_steps.py` (3), `tests/plugin/test_action_progress.py` (3), the CLI tests of Suggest and the
  basin read the progress lines, `test_suggest_busy_qgis.py` extended (the percentage, the stage, the busy button, the
  shared bar).

## Phase 2: the Mesh lines table and `strips.lines` (`648bf66`, `906da8f`)

- KEEP: the automatic aligned mesh round Suggest's streams (his word of 2026-11-17), chained into stems from the Suggest
  file as before; the quadtree's own refinement-lines table (untouched; its rows and the new table's refinement rows
  both go to `mesh.lines`); every job without lines of its own: hash and grid cache key identical (checked on the 14
  reachable W1xx and W79 jobs against `7239a26`, `logs/hash_base_7239a26.json` against `logs/hash_branch.json`, 9 of
  them with strips).
- CHANGE, engine: `strips.lines` (`StripLine`: name, coordinates, kind `stream` or `breakline`, `cell_across_m`,
  `cell_along_m`, `rows`, `enforce`, `priority`). The centre generator takes each line's own cell across (the pair and
  the rows) and along (the station spacing), its own rows each side (the one on the line counted), `breakline` followed
  as drawn (no smoothing; a bend too sharp for a 4-sided cell said), `enforce` placed first and never giving way,
  `priority` the placing order beside the automatic streams' km2 (none: before every automatic stream). A small cell is
  judged against its own line's cells. A line of his own whose wadi has no floor on both sides keeps a pair of cells
  there, where an automatic stream keeps the squares. Refused in words: a cell coarser than the squares (`grid.dx`),
  lines on the ring generator. Build mesh reports each line: its cells, its smallest cell, the cell asked, the mesher's
  words of it (`mesh.json` `lines`, and in the dock's words).
- CHANGE, dock: the "Mesh lines" box (aligned and quadtree kinds): any number of line layers, a row per line (layer,
  line, kind, across, along, rows each side, far, enforce, priority; blank is automatic), plain table items so 767 rows
  stay light. Suggest lists its two layers: the thalwegs as found streams (written to the job only once a row is edited;
  then placed before the automatic streams, which give way where they meet), the banks and crests as Not used (banks
  are refinement lines, never barriers; crests belong in Structures). So an untouched model writes the job it wrote.
  Kinds a mesh kind cannot honour are said before the run. The model document is format 8; an older model changes not
  at all (no rows: an empty table).
- What "far size" means here: on the aligned mesh the far cell is the squares' own (a line's cells are never coarser
  than the squares round them, shown read-only); on the quadtree a refinement row's far size is the quadtree's.
- FILES: `wadi2d/config/schema.py`, `wadi2d/strips/{centres,placing,build}.py`, `wadi2d/mesh/preview.py`,
  `wadi2d/run.py` (hash and grid key), `plugin/wadi2d_qgis/{stream_rows,mesh_kinds,job_builder,model_doc,suggest_lines}.py`,
  `plugin/wadi2d_qgis/sections/{mesh,stream_table}.py`; the frozen schema sample; four tests pinned to format 7 now 8.
- Tests: `tests/engine/test_strip_lines.py` (7: rows, a finer cell tiling the squares, the two refusals, a breakline's
  bend, enforce against a stream, the hash), `tests/plugin/test_stream_rows.py` (5), `tests/plugin/stream_table_qgis.py`
  on QGIS 3.44.8 (his layer, edits in the table, the job, save and restore, found rows, refinement rows on the quadtree).
- An old job's aligned mesh is the same to the last digit on the branch as on `7239a26` (every cell's ring, the
  counts), built by `wadi2d mesh` under both trees (`scripts/same_mesh.py`): the hill job at 0.1 km2 (4,479 aligned
  cells); Block 2 in `logs/same_mesh_block2.log`.
- Not done: a job imported into the dock with `strips.lines` (no such job exists) drops them and does not refill the
  table; the quadtree's old refinement-lines table and the new table both stand (to fold into one when he says); no
  accuracy or mass check of a run on his fine cells (the Bidah run through the dock finished; nothing compared).

## Phase 3: refinement polygons with their own cell size (`673ac93`)

- Each polygon of the zones layer a row, its size typed there or read from the size field, the size the quadtree gives it
  beside it; a row nobody typed follows the field, so an older model writes the job it wrote. Quadtree only: the squares
  and the aligned mesh keep one cell size, said under the table. `plugin/wadi2d_qgis/sections/zone_table.py`; checked in
  `stream_table_qgis.py`.

## Phase 4: hill streams under 1 km2 (numbers below)

The W108 hill window (430400-431200 E, 2735600-2736400 N) on W106's 2D job (20 m, centre generator, 251 mm 24 h storm,
CN 88, the first 24 h), its outline grown by 600 m and completed upstream by `wadi2d domain` (6.63 km2; the window alone,
0.90 km2, lost most stations to the free edge round it: `logs/hill_try1_window_only.*`), a free outflow line along the
domain's edge, the dams' far objects dropped. GPU, one run at a time. Pieces: the window's 2 m pixel depth of record at
0.1 m and over, 8-connected; W106's own run counts 423 by the same count, W108's figure. Script
`scripts/hill_threads.py`, runs `runs/hill_wide/` (gitignored), logs `logs/hill_wide_*.log`, picture
`shots/hill_window_threads.png` (squares, t0.1, own0.1a5r3).

| Variant | Lines with cells | Aligned cells (in window) | Cells | Smallest, m | dt min, s | Steps (24 h) | Loop, s | Wet px | Pieces | Water drawn |
|---|---|---|---|---|---|---|---|---|---|---|
| squares | 0 | 0 | 16,579 | 20.0 | 0.74 | 59,886 | 11.7 | 11,557 | 408 | 5,018 |
| t1.0 (W106's rule) | 2 | 1,209 (15) | 16,523 | 17.9 | 0.74 | 59,119 | 31.8 | 11,530 | 409 | 4,988 |
| t0.3 | 7 of 8 | 2,550 (88) | 16,454 | 16.1 | 0.74 | 59,931 | 28.9 | 11,455 | 422 | 4,803 |
| t0.1 | 15 of 20 | 4,479 (363) | 16,360 | 13.5 | 0.48 | 60,578 | 33.4 | 10,776 | 470 | 4,166 |
| own0.1 (his lines, W109) | 25 of 32 | 4,471 (364) | 16,361 | 13.5 | 0.50 | 60,977 | 30.0 | 10,738 | 476 | 4,078 |
| own0.1, 10 m across, 1 row | 28 of 32 | 5,693 (451) | 17,664 | 8.3 | 0.24 | 80,016 | 40.1 | 10,840 | 450 | 4,014 |
| own0.1, 10 m across, 2 rows | 27 of 32 | 7,773 (631) | 19,210 | 7.2 | 0.44 | 75,924 | 38.1 | 11,295 | 448 | 4,158 |
| own0.1, 5 m across, 3 rows | 27 of 32 | 10,029 (797) | 21,591 | 5.7 | 0.24 | 108,140 | 51.9 | 11,071 | 447 | 3,920 |

- [Certain] No variant draws the threads joined: pieces rise from 408 on squares to 447-476 with streams down to
  0.1 km2, and the water drawn in the window falls 5,018 to 3,920-4,166 (the aligned course is narrower and deeper).
- [Certain, `shots/hill_window_threads.png`] Suggest's streams at 0.1 km2 reach only the window's main valley and two
  corners; the patchy threads W108 saw are hillside rills draining under 0.1 km2, still on squares there.
- So the rills themselves were put on aligned cells (after review): Suggest at 0.02 km2, as found streams (`t0.02`)
  and as his own lines at 5 m across, 10 m along, 3 rows each side (`own0.02a5r3`; 115 of 165 lines placed, the
  top-left Y among them, `shots/hill_window_rills.png`):

  | Variant | Aligned (in window) | Cells | Smallest, m | dt min, s | Steps | Loop, s | Pieces (window) | Water drawn (window) |
  |---|---|---|---|---|---|---|---|---|
  | t0.02 | 7,896 (827) | 16,184 | 14.0 | 0.57 | 63,289 | 32.2 | 480 | 4,281 |
  | own0.02a5r3 | 16,967 (1,879) | 24,546 | 5.2 | 0.23 | 125,431 | 58.3 | 462 | 3,758 |

  Counted only inside own0.02a5r3's aligned cells in the window (96,700 pixels), against the same pixels of the other
  runs: squares 227 pieces and 4,621 of water drawn, t0.02 282 and 3,879, own0.02a5r3 258 and 3,301, t0.1 284 and
  3,770 (`scripts/footprint_pieces.py`). Inside t0.1's cells: squares 60 pieces, t0.1 108, 5 m own lines 86.
- [Certain, for this window and storm] Aligned cells on the rills, 20 m or 5 m across, draw them in more pieces and with
  less water than the 20 m squares do, inside the very cells that follow them; the picture shows the rills on aligned
  cells thinner and broken where the squares draw a continuous band. [Likely] the aligned cells gather the rill's flow
  into a narrower, faster course, so fewer of its pixels stand 0.1 m deep; [Guessing] the squares' wider band is partly
  the drawing spreading each cell's water. Which is nearer the real depth is not known without a finer reference run.
- So W108's [Likely] cure (cells that follow hill streams) does not join the threads at 0.1 m; the cure, if one is
  wanted, is the drawing (W108's second route, threads from the saved face discharges) or a check against a fine
  squares run, not the aligned mesh. Default threshold left at 1 km2.
- Cost, on this 6.6 km2 domain: aligned cells x3.7 from 1 to 0.1 km2 (they replace squares, cells -1 %); the smallest
  cell 20 to 13.5 m and dt min 0.74 to 0.48 s; steps +1 % at 20 m across, +27 to +81 % with his finer cells (10 m, 5 m).
  The loop's seconds here are launch-bound (1,209 aligned cells cost 20 s over the squares' 12): not a Block 2 forecast.
  [Guessing, from the counts] on Block 2 the 0.1 km2 rule would multiply the 767 streams of 1 km2 several times over.
- Found and noted (W109 engine): a line finer than the squares widens its outermost row to meet them (the nearest kept
  square stands 0.75 of a square from the line's centres), so 5 m across with one row gave 8.3 m cells; with three rows
  the inner rows are 5 m (smallest 5.7 m). Give two rows or more to a fine line; not yet said in Build mesh's words.

## Phase 5: coarse mountain cells with the aligned streams: design note only

Not merged, not built: the brief allowed a build only if clearly bounded, and it is not.

- [Certain] Merging `feature/strips-in-quadtree` (W82, off `bc40b35`) into this branch conflicts in six files, among them
  the strip's CUDA kernel (`poly.cu`), `strips/hybrid.py`, `strips/centres.py`, `strips/build.py` and `run.py`
  (`git merge-tree`, 2026-11-23). Resolving the kernels by hand is a change of its own, with its own GPU and CPU race.
- [Certain, W82 record] W82 is accurate (Faydh 01 within the rule at 40 and 80 m hills; Block 2 cells 3.48 M to
  2.01 M and 1.83 M) and no faster: nearly every hill tile holds a ghost of the strip and is pinned to the strip's
  step (92 to 93 % of tiles step every smallest step on Block 2), so local stepping saves 8 %.
- Published practice, read for this note:
  - [Likely, from TUFLOW's wiki FAQ] TUFLOW HPC's quadtree takes one adaptive step for the whole model; it does not step
    the nest levels apart, and a refined cell's small step is everyone's. So TUFLOW gets no gain of this kind at all:
    its quadtree pays in cell count only, and the FAQ warns a quadtree saving under about 30 % of the cells can run
    slower than the uniform grid.
  - [Likely, from the abstract and a later paper's reading of it] PARFLOOD (Dazzi et al. 2018, Adv. Water Resour. 111,
    274-288) steps each block of its block-uniform quadtree at a power-of-two multiple of the smallest step, every cell
    of a block at the block's own smallest allowable step. A block holding one fine cell is pinned, as ours are: the
    later cell-level schemes (Water 2022, 14, 922) were written for exactly that cost. How PARFLOOD treats the interface
    fluxes between classes is not in what I could read; Hoang et al. 2019 (J. Comput. Phys.) give high-order interface
    values at intermediate levels, mass-conservative.
- What would give the gain, in order of size:
  1. Ghost tiles unpinned by flux accumulation (Berger-Colella refluxing, the AMR standard): a coarse tile beside the strip
     steps at its own class (2 or 4 times the strip's); the strip's faces to that tile accumulate their discharge over
     the strip's substeps, and the coarse tile takes the sum once per its own step; the strip reads the coarse cell's
     level held (or interpolated in time) between. Mass closes by construction. Touches the hybrid join on both
     backends (`hybrid.py`, `hybrid_gpu.py`, `poly.cu`), the tile-class scheduler (`solver/lts`), the resume state.
     [Guessing] 4 to 6 agent-days with the race; the gain is bounded by the hill share of the cells (Block 2: hills at 40
     m are 1.43 M of 2.01 M cells stepping at twice the step: about 1.5 x on the solver loop, if the strip's own cells
     do not dominate).
  2. Strip classes: the strip itself split by cell size and stepped in classes; needed only when the strip's cells differ
     (W109 now lets a line's cells be finer than the squares), after 1.
  3. Not chosen: a semi-implicit step in the strip (a different engine, HEC-RAS's answer).
- Sources: [TUFLOW Quadtree and SGS FAQ](https://wiki.tuflow.com/Quadtree_and_Sub-Grid_Sampling_FAQ),
  [TUFLOW HPC adaptive timestepping](https://wiki.tuflow.com/HPC_Adaptive_Timestepping),
  [Dazzi et al. 2018, post-print](https://air.unipr.it/bitstream/11381/2836093/7/pagination_ADWR_3028%20%281%29.pdf),
  [Vacondio et al. 2017, block-uniform quadtree](https://air.unipr.it/bitstream/11381/2819318/4/Vacondio_et_al-2017-EnvironmModell%26Softw_VERS_POST_PRINT.pdf),
  [Water 2022, 14, 922, cell-level LTS](https://mdpi.com/2073-4441/14/6/922),
  [Water 2020, 12, 1148, LTS interface fluxes](https://mdpi.com/2073-4441/12/4/1148),
  [Hoang et al. 2019](https://people.math.sc.edu/wangzhu/reference/Hoang2019_YJCPH_8439.pdf). Read through a search
  engine's summaries, not the full papers.
- Before building 1: the clean W82 Block 2 20 m time run it owes, so the gain is measured against the right base; a rule
  set before the runs (dam inflow peaks within W82's own band, the books under 1e-6, the solver loop at least 1.3 x
  faster at 40 m hills); his go, since it touches the kernels.

## Checks at the end

- Plugin folder on the venv: 770 collected, all pass (QGIS checks included), after every phase
  (`logs/phase*_plugin.log`).
- Touched engine tests (strips, breaklines, domain, basin, mesh, left-out, resume, the new ones): 365 run, 364 pass;
  the one failure, `test_barriers.py::test_a_wall_sends_the_water_above_it_round_its_ends` ("WhiteboxTools filled no
  walled ground"), ran beside a dock scenario and passes alone (10 of 10 in its file): [Likely] WhiteboxTools under load,
  not this branch (`logs/final_engine.log`).
- W26's dock scenario (`W26 suggested breaklines/dock_suggest.py`) in a throwaway QGIS 3.44.8: 32 of 32.
- This folder's `dock_mesh_lines.py` in a throwaway QGIS 3.44.8, 21 of 21 (`logs/log_w109.txt`), all six bars driven: Complete upstream's bar to 90 % through 5 stages, Generate basin's to 92 % through 4 (Trim and Align share Complete's bar and wiring, not clicked); Suggest's bar filled to
  97 % through 5 stages and its button said busy; the table took Suggest's streams as found and its banks and crests as
  not used; an untouched table wrote no lines; his own line (Bidah's longest thalweg drawn as his, 10 m across, 2 rows)
  went to the job and Build mesh said "my stream: 694 cells, smallest cell 11.82 m (asked 10 m across, 20 m along)"; a
  run with it finished. Block 2 on W106's completed domain and Suggest file: Build mesh through the dock in 174 s, the bar
  through 7 stages, 3,461,603 cells (531,451 aligned, 2,930,152 squares), 393 lines reported, 61 with no cell and the
  mesher's words for each. The first try (`logs/dock_w109_try1.txt`, 15 of 17) took Suggest's first thalweg, 60 m long,
  as his line: too short to stand, said so in words; the scenario now takes the longest.

## For his decision

- **Decided, his word of 2026-11-23: his drawn line wins by default** ("the user needs that breakline that he has
  drawn, so it wins"), and the user sets the priority per line in the Mesh lines table. Kept as built: a line of his
  with no priority is placed before every automatic stream; a priority under a stream's km2 places it after that
  stream; enforce places it before everything but the terrain's crests and walls. This replaces his 2026-11-08 "main
  stem wins" rule for his own lines; among the automatic streams the main stem still wins. Test:
  `tests/engine/test_strip_lines.py::test_his_drawn_line_wins_by_default_and_a_low_priority_gives_way`.
- A model saved on this branch is format 8: the released 0.5.0 refuses it in words (a newer format).
- A line finer than the squares with one row widens that row to meet them: the dock says so under the table; the engine
  does not, and Build mesh shows the smallest cell got beside the cell asked.

## What changes for existing models

- Nothing in a job a model wrote before (hash and cache keys identical); every cached strip mesh rebuilds once (the
  builder's code changed, as each strip change has).
- The long actions' buttons read "...: working..." while busy, and their bars show under them.
- `wadi2d breaklines`, `domain`, `basin` and `mesh` print progress lines before their last event: a script reading their
  whole stdout as one JSON object must read the last line (the plugin's parsers always did; one test did not, fixed).
- The model document is format 8.
