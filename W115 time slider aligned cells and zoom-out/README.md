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

## Zoomed in at the map pixel (his rule of 2026-12-02: the map pixel chosen is every output's pixel)

The slider on square-only runs already stopped at the run's map pixel (the ground is read at the maps' own stride); a
run with aligned cells drew one value a cell. Now, zoomed in (a cell 4 screen pixels or more), a run with aligned
cells is drawn at the map pixel by the products step's own code (`wadi2d/render/lattice_window.py`): the cells round a
window (snapped to 64 cells), the aligned cells' pixels and their join with the squares (W100) read once, then each
frame is the products' blocks with one saved map and no run peaks (`Lattice.with_peak`, default unchanged). The run's
tables are read in the background (from the cache; built again when stale, as a remake of the maps does); until a frame
is ready the cells are drawn and the layer asks again. Two frames ahead are worked for the animation.

On W1D T1 at 2 m: tables rebuilt once in 631 s (the cache was stale against today's code; the cache now holds them), a
3 km window ready in 23 s, a frame 0.65 to 0.94 s; every pixel of frame 191 at or under the record maximum (none over
by 1 cm, none wet where the record is dry; `logs/window_against_record.txt`). In the real dock: first zoomed view at 2 m
after 29 s (tables from the cache and the window), then the next five frames at 2 m in 0.38 to 0.48 s each
(`logs/dock_slider_w1d_map_pixel.txt`, `shots/render_wadi_1_8000_h24_pixel.png`). Test: a frame on a test run with
aligned cells equals the maps of record of a copy of that run holding that one map, within 0.1 mm
(`tests/render/test_lattice_window.py`).

## His screenshot at 13:00 and the blink (same day)

- **Wet everywhere at the height of the rain:** zoomed out, a cell was wet when its lowest point held 0.1 m. At 13:00
  that was 95 % of W1D T1's cells (a rill in each); 15 % held 0.1 m on average and the 2 m maximum map is wet on 16 %.
  A cell is now wet by its mean depth: 14 % of the domain drawn wet at 13:00, 7 % at 24:00. The colour is still the
  depth at the cell's lowest point.
- **Blink at every step:** a zoomed-out step read its saved map from the file in 0.4 to 3 s while QGIS showed the layer
  empty (its canvas refreshes every 250 ms). The next two frames are now read ahead: 0.01 s a step after the first two.

## His playback after the restart (same day)

- **His 1:39,000 view drew 20 m cells:** the products' rule was used only when a cell spanned 4 screen pixels. Now a run
  with aligned cells is drawn by it whenever a cell spans more than one screen pixel, at the coarsest multiple of the
  map pixel the screen resolves (2, 4 or 10 m in W1D T1's 20 m cells): his view at 10 m, first view 38 s, then 0.0 to
  0.5 s a step at 1 frame a second.
- **Still blinking zoomed out:** a frame comes off the disk at 2 to 3 s the first time (0.3 s once the file is in
  memory), and the read-ahead held a lock the drawing waited on. Four frames are now read ahead, with no lock held.
  QGIS also shows a layer empty while it draws (its canvas refreshes every 250 ms, Options > Rendering > Map update
  interval); a step slower than that blinks whatever the plugin does.

## Slow first views at 2 m (same day)

A new area took about 48 s on W1D T1: 7 s reading the tables (once), 22 s reading the join cells' values from all 192
saved maps where a frame needs one, 18 s laying out all 761,578 aligned cells again for every area. Now one map is
read with each frame and the layout is made once, as the slider opens, and shared by every area: a first zoomed view
2.7 s after the slider opened, a further area 1.3 s, a frame 0.7 to 1.0 s. The layer also asks for pending detail for
about three minutes, each ask later than the last (it gave up after 22 s, before a 40 s first view was ready).

## Still not seamless (his word, same day) and the reads

In his QGIS at 1:3,667 the slider drew at 2 m, 0.66 s a frame, so playback stalled and blinked (QGIS refreshes every
250 ms). Compared with RAS Mapper [Likely]: it reads one water level a cell and draws water surface minus terrain at
screen pixels; ours draws the record's rule (each cell's surface moved to hold its exact volume, the aligned cells'
join) at the map pixel. His choice: make the slider exact to the record and as fast as RAS Mapper (option 1: the
surface moves stored per cell per frame when the maps are made, the slider drawing per screen pixel), 2 to 3 days,
not started. First, the reads: a frame read the whole lattice's three fields and every aligned cell (0.3 s of the
0.66 s); now its window's part only: 0.20 s a frame on a 2 km window, the next frames in the real dock 0.17 to 0.33 s
asked back to back, first zoomed view 8 s after the slider opened (`logs/dock_slider_w1d_reads.txt`).

## Playback measured (his word: the best quality, usage no object)

In his live QGIS (the 0.66 s code), stepping a frame a second from an unvisited frame: 3.3 s, then 40 ms and about 500
ms in turn: every second step over QGIS's 250 ms refresh, the blink. A frame's 0.2 s after the reads were cut was
0.07 s of reading, 0.055 s of the card's memory given back after every block (needed for the maps of record, not a
slider window), 0.008 s of the volume fill: the stored-surfaces design (option 1) would have saved the 8 ms, so it was
not built. Instead: the slider skips the per-block collection (`Lattice.tidy`), keeps each block's window layout from
one frame to the next (`_write_block(held=)`), and works four frames ahead. A frame: 0.13 s on 2 km, 0.48 s on 6 km.

Real dock, his run, a step drawn as QGIS draws it (`dock_playback_w1d.py`, `logs/dock_playback_w1d.txt`):

| View | First view ready | Each playback step |
|---|---|---|
| 1:3,667 at 2 m, a step a second | 3.6 s after the slider opened | 17 to 21 ms |
| 1:3,667 at 2 m, two steps a second | 0.2 s | 19 to 23 ms |
| 1:39,000 at 10 m | 3.4 s | 23 to 30 ms |
| The whole run (cells) | 0.5 s | 24 to 132 ms |

The first step after a new view, a jump, took up to 259 ms.

## Dragging the slider: a buffer per view (his word: seamless, as if streaming, on QGIS's own settings)

A drag jumps to frames nobody prepared, and the cells drawn while a frame was worked flipped the picture to 20 m blocks
and back. Now (`wadi2d/render/buffer.py`) one worker draws every saved map of the view on screen, the frame under the
slider first, then outward, ahead before behind, and holds them (`outputs.slider.buffer`, `buffer_mb` 2048 across the
last three views, `buffer_wait_s` 0.05). A request takes its own frame when it is ready within 50 ms, else the nearest
frame drawn at the same detail, told pending so the layer asks again; never a blank, never a coarser picture once the
view holds a frame. Going back to one of the last three views is answered from memory and its filling resumes. The
older look-ahead (four frames after each frame asked for, both in the aligned-cells window and the frame reads) is off
while the buffer drives the order: it queued frames the slider had already left.

Real dock on his run (`dock_drag_w1d.py`, `logs/dock_drag_w1d.txt`), each step drawn as QGIS draws it:

| | 1:3,667 (2 m) | 1:39,000 (10 m) |
|---|---|---|
| First view at the pixel | 1.8 s | 3.2 s |
| Fast drag, three frames every 100 ms | 70 to 91 ms a step, the frame shown 3 to 9 behind | 68 to 99 ms, 3 to 9 behind |
| Whole view buffered | 28 s, 505 MB | 39 s, 505 MB |
| Jumps once buffered | 8 to 13 ms, each its own frame | 8 to 15 ms, each its own frame |

Test: `test_a_drag_is_answered_from_the_view_s_buffer_and_never_blank` (a buffered drag gives each frame's own numbers
to the digit, in under 50 ms).

## Other PCs: the bench (`slider_bench.py`, no data needed)

A synthetic valley 6 x 3 km on a 1 m terrain, a winding wadi with a corridor of aligned cells, 10 m cells (about
180,000), 4 h simulated, 48 maps; then the slider timed as the plugin uses it.

| | This PC, CPU forced (32 threads, 126 GB) | Office PC, CPU (i7-13700, 24 threads, 31.7 GB; GT 730 unusable) |
|---|---|---|
| Run (8 h simulated here, 4 h there) | 828 s | 1,144 s |
| Whole valley: first view, buffered, drag step, jump | 1.5 s, 6 s, under 76 ms, 0 ms | 2.9 s, 7.0 s, under 75 ms, 0 ms |
| Zoomed in (1 m): first view, buffered, drag step, jump | 0.8 s, 12 s, under 77 ms, 0 ms | 0.8 s, 13.5 s, under 77 ms, 0 ms |
| Peak memory of the slider | (not read: fixed after) | 1.81 GB |

Office PC report of 2026-12-02 by its own session (branch at `3172689`, `pip install -e ".[mesh]"`, no errors). The
bench found and fixed the close fault (`5cbc971`). What it does not cover: a run the size of Block 2 or W1D T1 (4.8 M
cells, the slider process 5 to 6 GB on this PC), a run opened on a PC without its grid cache (the tables built again,
631 s for W1D T1 here), a PC with 8 to 16 GB.

## Other PCs: the slider pack and memory sized from what is free

What the bench left open, built on his go: a run opened without a matching grid cache (another PC, or code newer than
the cache) built its full tables before its first 2 m view, 631 s on W1D T1; and the slider held 5 to 6 GB.

- **The slider pack** (`wadi2d/render/pack.py`, `slider_pack.h5` in the run folder, 182 MB for W1D T1): the fields the
  drawing reads, found by taking every table field away and giving back only what it reached for (the grid, each cell's
  lowest ground, the two face grounds of the sills, the aligned cells' geometry with ten of their mesh fields, and each
  ring's area and centre by the geometry's own loop), checked against the code of every path. Plain arrays in HDF5,
  rebuilt into the engine's own classes with every other field absent, so a folder from another PC runs no code and a
  drawing reaching for a missing field fails loudly. Written at the end of every run and by `wadi2d products`; a run
  made before it gets it once, the first time the slider opens it. Frames drawn from it equal those drawn from the full
  tables to the digit (three windows of W1D T1, and `tests/render/test_pack.py`).
- **Memory:** the buffers take at most a quarter of the memory free at start (`buffer_mb` the ceiling), frames held at
  half precision (a value under the cursor is still drawn at full precision), and the frames read from the file at
  most 512 MB.

W1D T1, the slider opened cold and a 2 m view asked for at once:

| | Full tables (before) | Pack, GPU | Pack, CPU |
|---|---|---|---|
| First 2 m view | 24 s (631 s with a stale cache) | 5.0 s | 5.0 s |
| View buffered (192 frames) | 72 s | 53 s | 62 s |
| Slider memory, peak | 3.7 GB (5 to 6 GB in QGIS before) | 2.8 GB | 2.2 GB |

Real dock again with the pack (`logs/dock_drag_w1d_pack.txt`): 8 of 8; first 2 m view 2.0 s, a view's 192 frames 253 MB
at half precision (505 MB before), every drag step under 100 ms. Full suite on the branch (2026-12-03): 3,529 tests,
3 failed, the three known ones that read his live Block 2 HMS project (changed since W111), 10 skipped; the pass
count line was not captured (3,516 by difference).

## Checks

- Real dock in a throwaway QGIS on his run, read only, 8 of 8 (`logs/dock_slider_w1d.txt`): the button gone, the pixel
  slider opens in 4 s and says the aligned cells are drawn, the whole run at 1:277,000 is 25 % blue on the picture
  (`shots/render_whole_1_277000_h24.png`), a wadi on aligned cells is drawn (`shots/render_wadi_1_20000_h24.png`).
- Tests: render, plugin and cell-map tests pass, with a new `tests/render/test_strip_on_slider.py` and the zoom-out test
  rewritten to the wet-share rule; the frozen schema sample updated for the new setting. Full suite not run.

## Not done

- The first zoomed-in view of a window waits for the window (23 to 30 s on W1D T1) and shows the cells meanwhile.
- The slider's message still says "Identify reads ... at the terrain pixel" on a run drawn one value a cell.
