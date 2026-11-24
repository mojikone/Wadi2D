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

No code changed. The rasters of record are as the run wrote them.
