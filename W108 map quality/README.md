# W108 map quality: why the rasters do not look right in QGIS (diagnosis, 2026-11-23)

His review of 2026-11-23: light squares that seem to match cells, a look unlike "perfect" outputs, a zoom-out that
is dense with every mountain stream, and streams patchy at zoom-in, on every raster (depth, speed, level, hazard).
Checked on W106's 2D run (`runs/2D`, 20 m aligned mesh, maps at 2 m). Nothing changed in the engine or plugin yet.

## 1. Zoom-out density: found, cause proven

- [Certain] The reduced copies QGIS reads when zoomed out are built with GDAL `average` (depth, speed, level) and
  `mode` (hazard), which skip nodata. One wet 2 m pixel makes its whole 128 m block wet, holding the mean of its wet
  pixels. At the 128 m copy: 86,306 blocks wet as stored, 26,177 with dry pixels counted as zero depth and the
  0.1 m threshold applied after (`shots/zoom_out_stored_vs_dry_as_zero.png`). The second keeps the main wadis and
  drops the haze of thin hill water, as a RAS Mapper map does at that scale.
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
  | Threshold 0.01 m | 12,089 | 423 | 5,387 |
  | Cell fill (before W100) | 6,326 | 34 | 3,069 |

- [Likely] Lifting the volume cap joins more of each thread but draws 2.3 times the cell water as dark bars along
  cell rows; the other rules cut more. The thread is finer than the cell, so the cure is cells that follow hill
  streams (the Mesh rebuild: aligned streams in the hills), not a drawing rule. A rule drawing threads from the saved
  face discharges is a possible second route, a research item first.

## 3. Light squares: not located

- [Certain] At full resolution, depth and level jumps show no preference for cell edges; speed jumps sit 1.5 to 1.7
  times more often on cell edges (`scripts/edges2.py`). Only 31 isolated wet cells exist over the whole run.
- A hillshade cross-hatch seen in a first render was the 5 m DEM's hillshade, not his output.
- Needed: a screenshot or a coordinate of the squares he sees, and at which zoom.

## 4. Also found

- Speed and water level load with no style (QGIS's grey stretch); depth has no smooth resampling. Both make the
  maps look unlike a finished product.
