# W108 map quality: why the rasters do not look right in QGIS (diagnosis, 2026-11-23)

His review of 2026-11-23: light squares that seem to match cells, a look unlike "perfect" outputs, a zoom-out that
is dense with every mountain stream, and streams patchy at zoom-in, on every raster (depth, speed, level, hazard).
Checked on W106's 2D run (`runs/2D`, 20 m aligned mesh, maps at 2 m). Nothing changed in the engine or plugin yet.

## 1. Zoom-out density: found, cause proven

- [Certain] The reduced copies QGIS reads when zoomed out are built with GDAL `average` (depth, speed, level) and
  `mode` (hazard), which skip nodata. One wet 2 m pixel makes its whole 128 m block wet, holding the mean of its wet
  pixels. At the 128 m copy: 86,306 blocks wet as stored, 26,177 with dry pixels counted as zero depth and the
  0.1 m threshold applied after (`shots/zoom_out_stored_vs_dry_as_zero.png`). The second keeps the main wadis and
  drops the haze of thin hill water, [Likely] as a RAS Mapper map does at that scale (not checked against one).
- Fix (not built): depth's copies averaged with dry as zero, then cut at the threshold; speed and level masked by
  depth's own copy; hazard's mode counting dry pixels. The full-resolution numbers do not change, so finished runs
  get new copies without a rerun.

## 2. Patchy hill streams: located, no drawing rule fixes it

- [Certain] Patchy threads are hill streams on 20 m square cells outside the aligned corridors; their wet pieces end
  on cell lines (`shots/hill_streams_on_cell_lines.png`). A 2 to 4 m thread in a 20 m cell on a steep slope holds a
  mean depth of a few centimetres; the cell's one level wets only its lowest pixels.
- One window (800 m, 2 m pixels) remade from the saved results with one rule changed each
  (`shots/hill_window_four_rules.png`, `scripts/win_variants.py`):

  | Rule | Wet pixels at 0.1 m | Pieces | Water drawn (pixel depth sum) |
  |---|---|---|---|
  | As run (continuous) | 12,064 | 423 | 5,244 |
  | Corners alone (RAS Mapper's sloping mode) | 8,800 | 154 | 4,292 |
  | Volume cap off (slack 100) | 19,079 | 239 | 12,286 |
  | Threshold 0.01 m (counted at 0.1 m; see below) | 12,089 | 423 | 5,387 |
  | Cell fill (before W100) | 6,326 | 34 | 3,069 |

- More remakes (`shots/hill_window_pixel_and_join.png`): the threshold run recounted at 0.01, 0.03, 0.05 and
  0.1 m gives 434, 441, 430 and 423 pieces; the terrain's own 0.5 m pixel 578 pieces at 0.1 m (604 at 0.03 m);
  the join ratio near zero (0.01, the lowest the schema takes) 432 pieces.
- [Likely] Lifting the volume cap joins more of each thread but draws 2.3 times the cell water as dark bars along
  cell rows; the threshold, the map pixel and the join rule leave the threads broken. The thread is finer than the
  cell, so the cure is cells that follow hill streams (the Mesh rebuild: aligned streams in the hills), not a
  drawing rule. A rule drawing threads from the saved face discharges is a possible second route, a research item
  first.

## 3. Light squares: [Likely] the same reduced copies

- [Certain] At full resolution, depth and level jumps show no preference for cell edges; speed jumps sit 1.5 to 1.7
  times more often on cell edges (`scripts/edges2.py`). Only 31 isolated wet cells exist over the whole run.
- [Certain] The 32 m reduced copy as stored paints the hills in pale 32 m blocks, the size of a cell to the eye;
  counted with dry as zero it keeps the wadis and the blocks go (`shots/mid_zoom_copies_8m_32m.png`: 84,054 blocks
  wet against 19,323; at 8 m 491,780 against 275,902 with the threads kept).
- [Likely] These are the squares he sees at middle zoom; not confirmed against his screen. His saved project shows
  the orange 20 m cell grid ticked under Model setup from 1:20,000 in, a different thing.
- A hillshade cross-hatch seen in a first render was the 5 m DEM's hillshade, not his output.
- Corrected copies of the 2D run for his review: `runs/2D_fixed_copies/` (`scripts/fixed_copies.py`), the full
  resolution unchanged, only the reduced copies remade.

## 4. Also found

- Speed and water level load with no style (QGIS's grey stretch); depth has no smooth resampling. Both make the
  maps look unlike a finished product.

## 5. Done on 2026-11-23 (surgical, committed, not pushed)

- Corrected reduced copies of the 2D run written for his review: `runs/2D_fixed_copies/pixels/` (gitignored; full
  resolution identical, only the copies remade); `shots/qgis_out_depth_before_after.png` drawn by QGIS with the
  plugin's depth style: before, the whole domain pale blue; after, the wadis. The engine still writes the old
  copies: changing it is [BROAD] and waits for his go.
- Speed and water level of record load in colour (`style_pixel_speed`, `style_pixel_level`), `4b457e4`.
- Suggest breaklines shows a busy bar and its outcome beside its button, `e380a88`.
- Domain words say "outside the terrain" where they said "the sea", `d584182`.
- Tests: the plugin folder 100 % on the venv, the new QGIS checks (`test_suggest_busy_qgis.py`,
  `test_record_styles_qgis.py`) and smoke and sheets pass.

## 6. Checks after review (2026-11-23)

- [Certain] The hill window's threads lie outside every aligned corridor: Suggest's thalwegs start at 1.04 km2
  (767 streams of 1 km2 and more), and the window's streams drain less (`shots/hill_window_corridors.png`). So the
  Mesh rebuild reaches them only with corridors on smaller streams, a lower Suggest threshold: more cells and time.
  [Likely] aligned cells along a thread draw it joined; not tested.
- Middle zooms through QGIS with the plugin's style (`shots/mid_*km_stored_dryzero_share25.png`, at 4.4, 8.8, 17.6
  and 35.2 km across): both corrected sets clear the haze; dry as zero dims the tributaries (depth times the wet
  share); the wet mean where a quarter of the block is wet keeps their true colour and drops the specks. My pick,
  his to judge: the second.
- Suggest's busy bar: W26's dock scenario in a throwaway QGIS 3.44.8, Suggest and a run after it, 32 of 32. The new
  QGIS checks and the smoke test pass on QGIS 3.36.2 too.

## 7. The engine change, his go of 2026-11-23 ("your pick")

- `2c7bc93`: `wadi2d/products/overviews.py`. Every run writes its reduced copies by the wet-share rule: a block is wet
  where at least `outputs.pixels.overview_wet_share` (0.25) of its pixels are wet and their mean depth reaches
  `depth_floor`; it holds that mean; speed, level and depth x speed follow the depth copy; hazard takes the commonest
  wet class. The full resolution is unchanged. `wadi2d copies RUN` remakes a finished run's copies, no rerun.
- **A fault of mine, found and fixed the same hour (`9a9e644`)**: the first version opened one write handle per level
  at once; on the W106 rasters (LERC) they overwrote each other's directory and the 4 to 16 m levels no longer
  decoded; the full resolution was intact (every block read). Now every level is computed first and written through
  one handle at a time; the test writes LERC and reads every level back, and fails on the first version.
- W106's three 2D runs repaired (`scripts/repair_rasters.py`): each raster written afresh from its full resolution,
  values identical to the bit (checked), then the copies remade once; every level of all twelve rasters reads.
  `shots/w106_2d_after_engine_copies.png`: the 2D run through QGIS after it.
- Tests: `tests/products` and `tests/render` pass; the schema sample regenerated for the new field.
- Not changed: the quadtree path's copies are still built with average then replaced by the remake (wasted time,
  same result); the cell maps (`maps/`) have no reduced copies at all.
