# W115 time slider aligned cells and zoom-out

His three points of 2026-12-02 on the W1D T1 run (20 m squares with cells aligned along the thalwegs, 192 maps every
15 min, 48 h):

1. **The wadis were blank on the time slider.** Neither slider drew the aligned cells: the pixel slider drew the
   squares one value a cell and left the aligned cells out; the cell mesh layer held squares only.
2. **Seen zoomed out, the run looked flooded everywhere.** The pixel slider's cell drawing gave a screen pixel the
   deepest of the cells under it, so one wet 20 m cell made an 80 m block wet (the W108 fault, on the slider).
3. **The plain "Time slider" hung QGIS and blinked at every step.** It wrote all frames as one mesh file, 2.6 GB on
   W1D T1 (4.0 M cells x 192 frames), which QGIS reads whole at every step. His word: not needed.

## What changed

- **Aligned cells on the slider.** A run writes `strip_lattice.npz` beside its maps: for each 20 m square an aligned
  cell replaced, that cell (the cell maps' own rule, W86). The slider paints each frame's aligned-cell depth, mean depth
  and speed onto those squares. A run made before this has it worked out once from the strip in its grid cache (1 s on
  W1D T1, 796,119 squares) and kept in the run folder; never a table rebuild. Drawn one value a cell; the aligned cells
  are not drawn at the terrain pixel on the slider (the pixel rasters of record are).
- **Zoom-out by wet share.** A block of cells under one screen pixel is wet only where at least
  `outputs.slider.wet_share` (new, 0.5) of its domain cells are wet and their mean depth reaches the depth floor; it
  holds their mean (hazard: their commonest class). Measured on W1D T1 at hour 24, depth floor 0.1 m:

  | Drawing of the whole run | Screen wet |
  |---|---|
  | Cell by cell (the truth at 20 m) | 32 % |
  | Deepest cell of a block (before) | 55 % |
  | Wet share 0.25 (the raster copies' share) | 44 to 50 % |
  | Wet share 0.5 (now) | 33 to 34 % |

  0.25 still drew the run half as wet again as its cells, so the slider takes 0.5; the raster copies keep 0.25 (his
  W108 choice) until he says otherwise.
- **The plain "Time slider" button is out of the dock.** `wadi2d frames RUN` still writes the mesh file from the
  command line.
- Found on the way and fixed (`b33f33a`): Make map greyed "Time slider at the pixel" and "Window" while it worked and
  never gave them back.

## Checks

- Real dock in a throwaway QGIS on his run, read only, 8 of 8 (`logs/dock_slider_w1d.txt`): the button gone, the pixel
  slider opens in 4 s and says the aligned cells are drawn, the whole run at 1:277,000 is 25 % blue on the picture
  (`shots/render_whole_1_277000_h24.png`), a wadi on aligned cells is drawn (`shots/render_wadi_1_20000_h24.png`).
- Tests: render, plugin and cell-map tests pass, with a new `tests/render/test_strip_on_slider.py` and the zoom-out test
  rewritten to the wet-share rule; the frozen schema sample updated for the new setting. Full suite not run.

## Not done

- The aligned cells at the terrain pixel on the slider (zoomed in they are 20 m blocks, as the squares are).
- The slider's message still says "Identify reads ... at the terrain pixel" on a run drawn one value a cell.
