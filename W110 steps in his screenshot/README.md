# W110 steps in his screenshot (live)

His screenshot of 2026-11-24: the W106 2D run's pixel depth at 1:3,562, near 432,000 to 433,400 E, 2,715,270 to
2,716,110 N, seven spots circled. The view is the full-resolution 2 m raster, not the reduced copies (W108), so the
wet-share copies do not touch it. The main wadi lies on aligned cells (centre mesh, 20 m), the hills on 20 m squares.

Method: each circle located on the map (`zoom.py`, image `zooms_on_his_circles.png`, aligned cells orange, squares
red), then ground (GGC 0.5 m DEM), pixel depth and pixel level sampled on lines across each one.

| Spot | What it is | Evidence |
|---|---|---|
| 1, top-left edge | **Real bank, not a defect** [Certain] | at x 432,180 the ground rises 279.7 to 292.1 m in 10 m right at the corridor edge; the water (280.84 m) ends on it |
| 6, mid lower edge | **Real bank** [Certain] | at x 432,670 the ground rises 264.8 to 270.2 m in 6 m; the edge is where the surface meets it |
| 2, notch in the channel | **Drawing step inside the channel** [Certain that it is there, cause not isolated] | along y 2,715,992 the level drops 0.67 m (277.64 to 276.97) at one cell edge and rises 0.70 m (277.33 to 278.03) at the next, on a flat bed (275.8 m); across x 432,335 one aligned cell's surface tilts 2.2 m (276.23 to 278.44) across the channel |
| 5, light patch at the bend | **Surface draped on the bank** [Likely a drawing fault] | the level falls 268.30 to 266.16 m over 20 m with the ground, about 1 to 1.4 m deep on a 13 % bank |
| 7, bowl bottom | **Step where the aligned channel meets the squares** [Certain that it is there] | at y 2,715,305 the level drops 257.53 to 257.07 m at the square row's edge, then climbs to 259.38 m up the bank, 1.7 m above the channel's water, with 0.7 to 1.1 m depth on the bank |
| 3, 4, hill threads | **Known limit**: hill streams under about 1 km2 finer than the cells (W108, W109) | not re-examined |

Reading [Likely]: the surface through the nodes of the aligned cells, and where they meet the squares, steps and tilts
by up to 0.7 m between cells and 2 m within one, on water that should be near level across the channel. Not isolated:
whether a single frame already holds the step or the maximum over 192 frames builds it; whether the node mean of the
per-cell fill moves, its cap at unjoined faces, or the strip-to-square join (`wadi2d/products/strip_pixels.py`,
`_add_continuous`, `_meet_squares`) makes it. Next test: draw the peak frame alone on this window.

## The cause, isolated (same day, on his go)

Window 432,280 to 432,960 E, 2,715,270 to 2,716,040 N drawn again with `wadi2d window` at the record's 2 m pixel,
the engine patched in memory only (`scripts/`; the run's settings carry the worker-folder paths, rewritten in memory,
the run's files untouched). Lines across spots 2, 5 and 7 in `lines_five_drawings.txt`, maps in `five_drawings.png`.

1. **Not the pseudo-frame of each cell's own peak** [Certain]: the saved frames alone draw the same steps (spot 2
   0.66 m, 2 m of tilt across one cell, spot 7's dip); the peaks add about 5 cm.
2. **Not the per-cell fill move alone** [Certain]: with plain node means (`surface: corners`) the steps shrink but stay
   (spot 2 0.24 to 0.5 m, spot 7 0.5 m).
3. **The join test** [Certain on this window]: two cells whose levels do not both stand over their shared face are
   still joined as "one flow stepping down a slope" when their depths are alike (`link_ratio` 0.5), and the depth is
   the cell's level over its LOWEST pixel. At spot 2 the channel cell 107718 (level 277.25 m, 1.64 m over its lowest
   pixel, mean 1.03 m) is joined to the bank triangle 431902 (level 281.58 m, 1.05 m over a pit, mean depth 0.004 m):
   1.05 is over half of 1.64, so the 4 mm film's level enters the channel cell's nodes, lifts its bank side and the
   fill drops the rest: 2.2 m of tilt, 0.7 m steps. The squares use the same test with the same depth
   (`surface.face_joins`, `pixels.py` `_joins`), the aligned cells too (`strip_pixels.py` `_add_continuous`).
4. **The test on mean depth removes them** (`before_after_mean_depth_join.png`): spot 2 level flat across the channel
   (277.26 to 277.29 m, was 276.23 to 278.25) and smooth along it (277.95 to 276.90, no step); spot 5 no longer
   draped on the bank (266.5 to 266.9 m, the 267.5 m bank pixel dry); spot 7 flat at 257.9 m, no dip. Water drawn in
   the window 117.2 to 114.9 thousand m3 (-2.0 %), area over 0.1 m 10.23 to 9.42 ha (-8 %), the difference being water
   painted on banks. Spot 7's channel reads 0.24 m higher than the record (257.91 against 257.67 m), not explained yet.

Not done: the change in the engine (a [BROAD] change to the maps of record, his go needed), the strip-to-square join
(`_meet_squares`, still on the lowest-pixel depth, not patched in this test), the whole run remade and its map volume
against the run's, the time slider's rule, the tests.

## Built on his go (branch `fix/join-mean-depth`, not merged)

His "Yes, build it" of 2026-11-24. The "alike" part of the join test on the continuous surface reads the mean depth:
`surface.face_joins` (squares, and through `PixelMaxima` the time slider's `PixelFrame`), `strip_pixels`
`_add_continuous` (aligned cells) and `_meet_squares` (aligned cells against squares, the squares' join record
carrying the mean depth as an eleventh row). Not touched: the "submerged" join, spills into dry cells, the fill moves
and their caps, `cell_fill` and the old W9 test (`face_links`), the solver.

- New test `test_a_film_over_a_pit_on_the_bank_does_not_tilt_the_channel`: failed on the old code (the channel drawn
  1.31 to 2.60 m where it is 1.6 m), passes.
- Tests: products, render, strips 373 of 373; the other map-drawing tests (left-out catchments, earthworks, map
  controls, MacDonald) 50 of 50. Full suite not run.
- His window drawn by the branch's own engine (`scripts/branch_window.py`): spots 2, 5 and 7 equal the patched test to
  the centimetre (`lines_six_drawings.txt`, `six_drawings.png`); 232 of 23,663 wet pixels (1 %) differ from the test
  by over 0.1 m, small patches where squares meet the aligned cells, mostly less water drawn: the same rule at that
  join, which the test had not patched. Water drawn in the window 115.1 thousand m3 against the record's 117.2.

## Merged and W106 remade (his "Merge and remake", same day)

`fix/join-mean-depth` fast-forwarded into `feature/fast-products` (not pushed). The maps of record of W106's three 2D
runs remade with it (`scripts/remake_w106.py`: `wadi2d products`' own `remake`, the runs' worker-folder paths
rewritten in memory, the run files untouched); the previous maps kept beside them as `pixels_before_W110`. The first
try failed on 2D and Hybrid Lumped because QGIS held their rasters open (Windows refuses the replace; the old maps
stayed whole); he closed the window and they were remade. His screenshot's extent before and after:
`his_screenshot_before_after.png`.

| Run | Water drawn (peak map), Mm3 | Over 0.1 m, km2 | Moved over 0.5 m, km2 | H1 / H6, km2 |
|---|---|---|---|---|
| 2D | 340.54 to 334.29 (-1.84 %) | 283.5 to 268.1 | 8.36 | 75.95 to 69.29 / 43.68 to 43.65 |
| Hybrid Lumped | 131.06 to 129.79 (-0.97 %) | 183.3 to 178.7 | 0.60 | 56.49 to 53.63 / 12.86 to 12.85 |
| Hybrid 2D | 254.37 to 253.06 (-0.52 %) | 211.9 to 207.2 | 0.63 | 57.41 to 54.45 / 32.94 to 32.94 |

The water taken off is thin water once painted on banks and hill sides beside deeper cells; H6 does not move.

Not done: where the 8.4 km2 of the 2D run that moved over 0.5 m lie (not looked at one by one), spot 7's channel
0.24 m above the old map, the full suite, the release.
