# W112 map pixel, copies and stop

**Live iteration** (2026-11-24), branch `fix/map-pixel-copies-stop` off `feature/fast-products` (`af8a936`). Not merged,
not pushed. His request of 2026-11-24 ("yes add ... and do it"), after his W106 2D run (`runs\Hybrid2D_5`) drew its
maps at 0.5 m because the Run section's Map pixel box read 0.00, sat at 95 % in the zoomed-out copies stage, and
could not be cancelled.

**What his run actually did** (read from its folder, nothing written there): the maps stage ran 04:44 to 04:57, then
the copies stage (W108's `remake_copies`) ran 04:57 to 05:47, **50 minutes**, and the run finished normally at 05:47
(`done`, products finished). The engine was never killed, so a Stop pressed then would have been deaf: `remake_copies`
asked nobody, and the dock kills after 30 s. Its rasters grew from 5.3 GB to 9.0 GB in that stage (the old nearest
copies left as dead blocks, the new copies written losslessly).

## Item 2: the copies built while each block is drawn

- **[Certain, measured]** Block 2 Hybrid2D_5 at 0.5 m (93,600 x 97,640 pixels a raster), remade on a copy in
  `runs/Hybrid2D_5_copy` (never in W106): **copies stage after the maps 85 s, against 50 min on his run.** Whole step
  1,172 s: grid and cell maps 112 s, maps 974 s (his run's maps stage about 13 min by file times; two test suites ran
  beside mine for 4.5 min of it), copies and layers 85 s. Rasters 6.8 GB (depth 2.6, level 2.0, speed 2.1, hazard 0.2)
  against his 9.0 GB. `logs/remake_block2_new.json`. Host peak memory: not measured (the counter call failed);
  the design holds about 1 GB of windows waiting plus the coarsest copies (a few MB) [Likely].
- How: each window, as each raster writes it, is handed to `RecordCopies` (`wadi2d/products/overviews.py`); when all
  rasters have written it, a worker (8) works out its tile of every copy with `remake_copies`' own functions
  (`wet_blocks`, `block_mean`, `block_mode`) from **the values the file will hold**: a LERC window is encoded in memory
  with the raster's own error and blocks and read back (`held_values`; equal to the file's decode, edge windows too,
  tested on raw values). The slots are made empty when a raster is opened (GDAL nearest on an empty sparse file:
  about 20 s a raster at Block 2's 0.5 m size, and it holds Python while it runs); the copies wait in scratch rasters in
  `pixels/.copies.tmp/` (the coarsest, under 16 pixels a window, in memory), then go into the slots after the full
  resolution is closed, one level at a time through one handle (W108's rule), the rasters side by side, before the
  rasters take their names. The scratch folder is removed in every case.
- **Kept**: the full resolution to the bit (test: the same run with and without copies); `wadi2d copies RUN` and
  `remake_copies` unchanged except a stop check between strips; a run on a mesh (quadtree), or a raster wider than
  524,288 pixels (a copy's block wider than a window), keeps GDAL's slots and the remake after.
- **The proof on Block 2** (`scripts/compare_copies.py`, `logs/compare_block2.json`): the base commit's
  `remake_copies` (the file of `af8a936`, sharing no W112 code) run on a copy of these four rasters. **Every copy from
  the 2nd to the 256th (8 levels x 4 rasters) equals it to the digit, and the full resolution is untouched.** The
  smallest copy (512) differs in 5,589 of 34,953 pixels (hazard 1,440): the remake reads that factor as 511 (below); the
  copies built here equal, in every pixel of every raster, that copy worked out with the base module's own functions at
  512 on strips of 1,024 rows. **The base remake took 3,148 s (52.5 min) on these rasters, against 85 s.**
- **Found, for his decision: the remake's smallest copy is cut to the wrong blocks.** `remake_copies` reads the factors
  back from rasterio, which reports the last one short when a side is no multiple of it (511 for 512 on Block 2 at
  0.5 m, 127 for 128 on W106's Hybrid2D at 2 m) and cuts that copy's blocks to it, anchored at each 1,024-row strip. The
  copies built here take the factor the slot was made with (512). The two differ only in that smallest copy (183 x 191
  pixels, what QGIS shows with the whole map in a few hundred pixels). Fixing `remake_copies` (one line: the factors
  from `overview_levels`) is his call; not done.
- Also found: copies written through an update handle are stored losslessly (GDAL drops LERC's error on update), in
  W108's remake as here; so the copies take more room than the full resolution needs. Not changed.

## Item 4: Stop through the whole run

- The copies stage hears a stop between every write (both the new copies and `remake_copies`): tests stop it there
  and find no raster, no `.tmp`, no scratch left.
- **A Stop pressed in the solver's last window was swallowed**: `_finish` removed the stop file when the run finished,
  so the maps went on until the dock's kill. Now the file stays for a finished run and the maps stop at once, the run
  staying finished (test).
- The dock says "Stopping the pixel maps: they stop within seconds and leave no half-made raster. The run itself is
  finished and saved." in the map stage, and a **Stop beside Check and run** (the footer, always in sight) shows while
  a run and its maps go: his "no way to cancel" [Likely] was the Run section's Stop out of sight below the sections.
- **Checked and not changed**: the dock's kill does reach the engine. The engine runs under the venv's `python.exe`, a
  launcher whose child is the interpreter; killing the launcher ends the child too (test, both kill paths).
- **Stop at scale** (`scripts/stop_at_scale.py`, `logs/stop_at_scale.json`): the Block 2 copy's maps made again from the
  command line, the stop file touched once the rasters were being sealed (copies 122 of 17,392 writes): **the engine
  exited 1.5 s later** (code 6, "Pixel maps stopped on request"), the rasters already there untouched, no `.tmp`, no
  scratch, the stop file cleared.

## Item 1: Map pixel as a plain choice

"Automatic (up to 2 m, by the rule)", "Finest terrain", "Custom (m)" with a metres box shown for Custom. The model,
the job and older checks keep the one number (`map_pixel`: -1 automatic and no `pixel_m` in the job, 0 finest, else
metres); the choice and the box are not saved (`state_skip`) and follow the number both ways. "Up to 2 m", not "2 m":
the rule gives 1 m on 10 m cells over a 0.5 m terrain.

## Item 3: very large maps said before the run

`plugin/wadi2d_qgis/map_size.py` (no Qt): the pixel the engine will take (its `auto_stride` mirrored; a test holds
them equal over 192 cases), the pixels over the domain's bounding box (the most a raster can take: his 9.1 G at 0.5 m
on Block 2), and the size on disk at 0.8 bytes a pixel of the box (measured on Block 2 at 0.5 m, an estimate). At 2 G
pixels or more (Block 2 at 1 m and finer; 0.57 G at 2 m) Run shows the words and two buttons beside it, "Use the
automatic 2 m and run" (only when it is coarser) and "Run at 0.5 m"; no dialog. The dock's change is one line in
`start_run`.

## [PRESERVE-CHECK] followed

- KEEP: the full-resolution rasters, their compression and nodata; `wadi2d copies`; the mesh path's copies; W108's
  wet-share rule and arithmetic; the job and model values of the map pixel; the Run section's Stop and its 30 s kill;
  the stop file's handling for stopped and failed runs; every other section.
- CHANGE: copies built while drawn (new `RecordCopies`, `BandWriter` slots, `seal`/`commit`); stop checks in the copies;
  the stop file kept after a finished run; the map pixel's widget; the size warning; the stop words; a footer Stop.
- FILES: `wadi2d/products/overviews.py`, `wadi2d/products/step.py`, `wadi2d/io/geotiff.py`, `wadi2d/run.py` (`_finish`,
  two lines), `plugin/wadi2d_qgis/sections/run.py`, `plugin/wadi2d_qgis/map_size.py` (new), `progress.py`,
  `status_bars.py`, `status_links.py`, `dock.py` (`start_run` one line, `stop_run`, `_running`). W111's files (model store,
  paths) untouched; `dock.py` hunks lie away from W111's.

## Tests

Written first and seen to fail where they could: `tests/products/test_record_copies.py` (7: the copies against the
remake to the digit on a raster of two windows and a part each way with a window never written, from the file's values
not the raw ones, nothing left beside the rasters, the anchoring at 512 where the remake reads 511, a stop while the
copies are written, which rasters fit, the remake's stop), `tests/products/test_record_copies_run.py` (3: a real run's
copies against the remake to the digit on 0.5 m ground with 512-pixel windows, so all three ways of waiting run; the
full resolution equal with and without copies; a stop after the drawing leaves no raster), `test_step.py::
test_a_stop_in_the_last_window_stops_the_maps_too` (failed before the `_finish` change), `tests/plugin/test_map_size.py`
(292, the engine's rule over 192 cases), `tests/plugin/test_kill_tree.py` (2). Suites: products and render 294 passed
(after item 2), plugin 1,064 passed, engine stop/resume/checkpoint 28 passed. **Full suite** (the coordinator's verbose rerun, `logs/full_suite_rerun.log`):
**3,454 passed, 10 skipped, 3 failed in 34 min.** The three failures are `tests/hms/test_hms_block2.py::test_nals` and
two of `tests/hydrology/test_block2_replication.py`: they count the elements of his HMS project (now 281 in Basin 3
where the tests expect 97; 5,356 comparisons where they expect 2,964). The peaks they compare still match HMS to the
printed digit, and no W112 file reads HMS. His project changed, not this branch [Likely]; not run on the base to prove
it. **A first full run hung** at test 2,491, `tests/products/test_blocks.py::test_many_blocks_are_the_whole_run_to_the_digit`
(8-pixel windows, the copies path), at 0 CPU for 48 min, and was stopped. In the rerun, with a fault dump armed, it
passed at the same place. It also passed alone and in 8 more runs of the many-blocks tests (`logs/hang_*.log`). The
cause is not found. [Guessing] a lock wait between the copies' workers (LERC encoded in memory files) and the
writers' GDAL threads, or something left by earlier tests in the same process. **Open, and it should block a merge
until it is understood or seen not to return.**

After the advisor's review, two small fixes: the stop file kept for the maps is cleared when a finished run ends,
heard or not (test: maps off, stop pressed in the last window, no stop file left), and "Run at this pixel" answers one
press of Run.

## Real dock

`dock_map_pixel_stop.py` through the real dock (`tests/dock/run_check.ps1`, throwaway profile, QGIS 3.44.8), Bidah on
the 0.5 m terrain so Finest and Automatic differ, the warning's threshold lowered to 5 x 10^7 pixels in the scenario so
Bidah's 241 M pixels at 0.5 m trip it (`logs/dock/log_dock_map_pixel_stop.txt`, screenshots beside it): **34 of 34.**
Item 1: three choices in words, the choice in sight and the old box not, Finest 0, Custom its metres, Automatic -1 and no
`pixel_m` in the job, the model saves only `map_pixel`, saved 0, 2.5 and -1 read back as Finest, Custom and Automatic,
the number set by a script sets the choice, Finest writes `pixel_m` 0. Item 3: Run did not start, the warning beside it
named 0.5 m, the pixels, the size and the automatic 2 m; "Use the automatic 2 m and run" took -1 and ran, maps at 2 m,
copies tagged wet-share, no scratch; warned again at 0.5 m, "Run at 0.5 m" ran. Item 4: the footer's Stop showed while
the run went; in the map stage (maps 1 of 19) Run's Stop and the footer's were in the open and enabled; the footer's
Stop wrote the stop file, the dock said the maps were stopping, the engine stopped them in 1.4 s, said so, was not
killed, left nothing half-made; the footer's Stop went away. A first run of the scenario failed one check on my own
parse of the `done` line; fixed and run twice more, 34 of 34 each.

## Not done

- ~~The full-suite hang above: one occurrence, cause not found.~~ **Found and fixed, 2026-12-01 (his "Find it", then
  "Make sure it wont stuck"):** a stress run of `test_many_blocks_are_the_whole_run_to_the_digit` froze in both of two
  processes (after 69 and 12 repeats), one writer thread inside GDAL's `dst.write`, everything else idle. Not W112's:
  with the copies switched off it froze too (after 43 and 20), and with the copies' in-memory compression on one thread
  as well (27, 30). The trigger is W93's four rasters written side by side, each compressing on all cores, so 0.5.0
  carries it [Likely: GDAL's shared compression pool under several writers; not traced inside GDAL]. Two cures, each
  240 repeats with no freeze: each raster on one core (5:30), or one raster writing at a time on all cores (5:05).
  Built: `geotiff.WRITE_LOCK`, every open, write, seal and close of a `BandWriter` holds it; the copies' small LERC
  round trips on one thread. Then the unpatched stress test on the fixed code, 2 x 200 repeats, 400 of 400, no freeze;
  products 274 of 274, render and I/O 34 of 34, a guard test that a write and a close hold the lock. Not timed on
  Block 2: the maps stage may cost a little where the four writes overlapped [Guessing: small, each write still uses
  every core].
- The maps stage on Block 2 took 974 s here against about 13 min (780 s) on his run, by file times. The slots' 80 s
  (GDAL holding Python while it makes them) is part of it; the rest is not explained, and the test suites running
  beside it for 4.5 min are not shown to account for it.
- The remake's last-copy factor (above), his call.
- The pixel and size are not shown beside the choice before Run is pressed; only the warning names them.
- Host peak memory of the new copies on Block 2 not measured.
