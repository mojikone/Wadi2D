# W116 web viewer prototype

His request of 2026-12-08: the depth layer that streams in QGIS, in a browser, at the highest quality and user
experience; show how fast, for the depth animation and the 2 m maximum depth; hazard and arrival time after his approval;
his domain omanfp.com later (the sewer app's way: this PC, a Cloudflare named tunnel, Cloudflare Access sign-in).

## How it works

- `server.py`: FastAPI on this PC (127.0.0.1:8793 when online, 8790 before 2026-12-08's move; 8765 is the sewer app's) in front of the engine's own
  `FrameRenderer`: the same drawing as the QGIS slider (2 m on aligned cells from the slider pack, the per-view buffer,
  cells by mean depth when zoomed out). `/api/frame` gives one saved map over a view, `/api/max` the raster of record
  (`pixels/pixel_depth.tif`, its reduced copies when zoomed out), `/api/point` the exact values under the cursor.
- The wire carries depth, not pictures: centimetres in a PNG's red and green bytes, alpha clear where dry (a 2 m frame
  of W1D T1 93 kB; millimetres took 223 kB). The browser colours it with the plugin's depth colours, so the threshold
  changes at once.
- `index.html`: OpenLayers in the run's UTM (EPSG:32640), the flood layer drawn without resampling, Esri World Imagery
  reprojected under it. The browser buffers every frame of the view, the slider's first then outward (two ahead for
  each behind), and keeps 96 coloured frames nearest the slider; a frame not ready shows the nearest one at full detail.
- Engine changes for it: the renderer's buffer choice under a lock (requests from many threads), and frames a request
  waits for in full drawn before those merely near the focus (an early one waited 62 s); since his "Speed up", what
  every window of a run shares worked once a run, and a view inside a window already laid out drawn on it
  (`reuse_ratio`, set by the viewer only; see "A new area's layout").

### Tiles, second build (his "build tiles for both", 2026-12-08)

His two faults: the animation drew coarse pixels zoomed in, and the max depth showed the previous zoom for a while.
- The coarse pixels: one failed window had switched the map pixel off for the whole run, unrecorded. Now a failed
  window falls back to cells alone and is printed; an empty window answers at once (it had hung 90 s).
- One grid for both layers (`/api/info` `grid`): origin at the run's lattice corner, levels 512, 256 ... 4, 2 m a pixel
  (the map pixel), 256-pixel tiles; the map zooms by those levels (and 1 and 0.5 m past the map pixel).
- Max depth: real tiles (`/api/max_tile`), read from the raster of record in two worker processes of their own
  (`maxtiles.py`): in the server's process a tile waited for the animation's drawing, median 0.4 s, 4.4 s the slowest.
  The browser keeps every tile (a day), the server the last 4,096; coloured on the graphics card (WebGL), so the
  threshold restyles at once. A zoom shows the coarser tiles it holds until the finer come.
- Animation: the view rounded out to the grid at its level (half-tile steps) is one block; the browser keeps 6 blocks
  with their frames, so a return to a zoom or place is drawn from memory, and a pan inside a block or a zoom past 2 m
  reuses it. Until a new block has a frame of its own, the blocks already held stand in (coarse under fine); then its
  own picture alone (a stand-in under its clear dry pixels had shown water there). A frame still coming is asked again,
  never kept.
- Engine: frames a request waits for in full now come before the focus. Each frame the page asked for moved the
  focus, so the slider's own frame on a first 4 m zoom waited 46 s for its neighbours.
- His test of it, the same day: the max depth good; the player ran on over frames not loaded after a zoom. Now it
  steps only to a frame the view holds, otherwise waits with "Loading frames... k/n" beside the time and resumes when
  1.5 s of frames ahead are in (as a video player rebuffers); while playing it fetches ahead only, round to the start;
  a strip under the slider shows the frames the view holds. Found on the way: a 2 m or 4 m window touching no join
  between aligned cells and squares crashed on reading the join's map (an empty cell list), so those areas were drawn
  at the 20 m cells: fixed in the engine (`_strip_part`), no window fails now on the places that did.

### Preview and drawing workers (his "Build both", 2026-12-08)

His word: the wait for a new view's frames too long; a coarser layer to show what to expect, with a note. Measured
first: a 20 m frame drawn on demand was no faster than a 2 m one (200 to 500 ms against 260 to 370 ms), each reading
the run's whole saved maps and aligned cells.
- `preview.py`: every frame drawn once by the slider's own coarse rule (`draw_cells`: wet by a cell's mean depth, the
  aligned cells on their squares; coarser levels wet by the share of their cells) and kept as centimetres at the cell
  size and 2 to 32 times it, `web_preview.h5` in the run folder beside `slider_pack.h5`: W1D T1 in 74 s, 92 MB. Checked
  against `draw_cells`: the same wet cells, depths within the 5 mm of the rounding. The server builds it by itself when
  it is missing or older than the results (about 60 s while it serves; the page says so meanwhile).
- `/api/preview`: all 192 frames of a view in one request at the cells or coarser (at most 150,000 cells a frame):
  1.4 to 1.9 MB on the wire, read in 66 to 204 ms. The page shows a frame's preview (its own time) until its full
  detail is in, with "Preview at 20 m · full detail loading k/192" beside the time, and the player plays on it.
- `drawer.py`: the 2 m drawing in three worker processes, frame i to worker i modulo 3, each with its own renderer,
  no buffer; the server holds 1.5 GB of drawn frames. Warm, 9.5 to 10.4 frames/s against 4.6 for one (the card is
  shared: 6 at once gained 10 %); about 1.5 to 2.5 GB of card each.

| | Before | Now |
|---|---|---|
| A new 2 m view: its time on screen | 1.5 to 3.3 s (the first 2 m frame) | 0.2 s (the preview) |
| A new 2 m view: first 2 m frame | 1.7 to 2.5 s | 2.5 to 3.7 s (each worker lays out the window) |
| A new 2 m view: all 192 frames at 2 m | 41 to 47 s | 18.8 s |
| Playing from new places at 4 fps (a zoom mid-play) | 71 steps, waits 2.5 and 3.2 s | 93 steps, 22 on the preview, one wait of 0.11 s |

Measured (`measure_tiles.py`, headless Chrome 1366 x 768, W1D T1, server just started unless said):

| | Time |
|---|---|
| A zoom or pan redrawn on screen (a stand-in or its own) | 3 to 40 ms |
| Own frame, first visit: whole run / 2 m / 4 m | 1.4 to 1.7 s / 1.7 to 2.0 s / 1.5 to 3.3 s |
| Own frame, back to a zoom or place seen, or 1 m past the map pixel | 0.0 s |
| Whole 2 m view (192 frames) in the browser | 41 s (the block is 1,536 x 896, 1.3 x the screen); 2.9 s when the server already holds it |
| Drawn at, zoomed in | 2 m (the map pixel); 4 m at 1:15,000; 4 m for an 8 m level, 10 m for 16 m |
| Max depth tile in the browser | median 9 to 51 ms, slowest 100 ms; a new view complete in 0.06 to 0.26 s |
| Playback from a new place, a zoom to another new place mid-play | 4 fps: 71 steps, waits 2.5 and 3.2 s (start, zoom); 8 fps: 103 steps, four waits of 1.9 to 3.5 s; every step on a frame the screen showed but the one a zoom landed on |
| Max depth, back to a zoom seen | no tile asked again |

Screenshots `measure/tiles_*.png`, numbers `measure/tiles.json`.

### Why a pan or zoom dropped the 2 m frames (his question, 2026-12-08)

His word: as soon as he moves the map, every 2 m frame loaded disappears and everything loads again. The cause, in the
page: the animation lives in one block the size of the view (rounded to 128 pixels). A pan past it makes a new block;
its preview took the screen ahead of the old block's 2 m frames, and all 192 frames of the whole new view were asked
for again, the part already loaded included (the server's frames are kept by view, so the overlap was drawn again too).
A zoom does the same at its level. Nothing is lost on a return only while the old block is one of the last six.

Found on the way, in the engine, and fixed (`fe0ebd5`, values unchanged, `tests/render`): a window read the aligned
cells' map over the whole span between its first and last cell (a 1.3 km window's 400 cells spread over 575,000: 80 ms
of a 140 ms frame); now only the chunks they fall in (1 to 2 ms). The run's maxima are read once, not per window (0.4 s
of a 1.05 s window). The view's block on W1D T1 at 2 m: 0.265 to 0.20 s a frame.

The cure proposed: the animation in fixed tiles, each kept by its own place. His go the same evening: "Build 128-cell
tiles". Built and measured (below); the 128-cell tile drawn and sent whole did not hold, and was changed.

### Animation in pieces kept by place (his go of 2026-12-08, built the same evening)

- First build, tiles of 128 cells (2.56 km, 1,280 pixels at 2 m) drawn and sent whole, each owned by one worker: pans
  and returns asked for nothing, but four tiles under a 2 m screen covered six times its area, and a fresh 2 m view
  took 76 s and 395 MB (a wet tile frame 510 kB, 0.10 s to draw and 0.07 s to pack; one worker held two of the four
  tiles). The estimate of 21 s had counted the engine alone and not the area sent.
- As built: the browser keeps pieces of 320 pixels on the grid at each level (640 m at 2 m, 1.28 km at 4 m, 2.56 km at
  8 m, 5.12 km at 16 m), each by its place. For a frame it asks `/api/parts` for the pieces of the screen it lacks;
  the server draws the box round them in one go (the worker whose turn the frame is: frames rotate over the three),
  packs each piece alone, keeps them (1.5 GB), and sends them in one answer. Zoomed in, the preview's tile of the same
  cells stands in until a piece comes (`/api/ptile`, 128 or 256 cells, 16 frames a request, gzip of the centimetres
  byte-shuffled: a wet 10 km tile 1.56 MB against 2.07 MB plain). Zoomed out (32 m a pixel and wider) the animation
  is the preview's own tiles of 512 pixels at the level no finer than the screen (one preview pixel 1 to 2 screen
  pixels; the engine's coarse drawing before was at the screen pixel).
- On screen, one source a piece so a dry pixel never shows water from under it: its own frame; else finer pieces of
  this time covering it whole (a zoom out); else one source holding it (a coarser piece, the preview); else its own
  older frame. Playback steps only to a frame every piece holds at full detail or, zoomed in, in the preview.
- Workers keep 10 windows of aligned cells laid out (the engine keeps 2 for QGIS): about 230 MB of memory and 15 MB
  of card a 2.56 km window.

Measured (`measure_pans.py`, headless Chrome 1366 x 768, W1D T1, frame 91, server just started; `measure/pans*.json`,
screenshots `measure/pans_*.png`):

| Step | Pieces | Already in the browser | Own frame on screen | All 192 frames | Engine requests, MB |
|---|---|---|---|---|---|
| Whole run (preview 160 m) | 1 | 0 | 0.23 s | 0.09 s | 0 (12 preview) |
| Wadi, 2 m | 15 | 0 | 3.0 s | 15.4 s | 192, 104 MB |
| Pan half a screen east | 15 | 9 | 1.3 s | 8.6 s | 192, 30 MB |
| Pan back | 15 | 15 | at once | at once | 0 |
| Zoom out to 4 m | 15 | 0 | 3.2 s | 12.5 s | 192, 122 MB |
| Zoom in to 2 m again | 15 | 15 | at once | at once | 0 |
| Whole run, then the wadi at 2 m again | 1, 15 | all | at once | at once | 0 |
| Wadi, 8 m / 16 m (a new page) | 20 / 20 | 0 | 3.4 / 5.5 s | 38.7 / 35.1 s | 192, 126 / 67 MB |
| Wadi, 32 m (preview 40 m) | 4 | 0 | 0.24 s | 0.96 s | 0 (48 preview) |
| 1 m, past the map pixel | 6 (2 m) | 0 | 0.11 s (from the server's memory) | | 63 |

Playback: 8 frames a second on a view in the browser, 59 steps, every one on its own frames; 4 frames a second
started at a new place, 47 steps, no wait (the first steps on the preview). No error in any step. Before (the view's
block): a fresh 2 m view 18.8 s, a pan or zoom asked for all 192 frames again. `measure_tiles.py` and `measure.py`
read the block page's internals and no longer run on this page.

Moving while it loads (`measure_moving.py`, server just restarted; `measure/moving.json`, `moving_*.png`): a fresh 2 m
view shows the 20 m preview of the same time in 0.05 s and its own 2 m frame in 5.5 s (`moving_2m_stand_in.png`,
`moving_2m_own.png`). Moving 3 s into a new place, a half-screen pan, a zoom out to 4 m and back to 2 m, each before
the last had loaded: no loaded frame was ever dropped (8, 31, 53, 72 frames of pieces kept, then 2,320), every step
on its own frame or the preview and none blank, the view back at 2 m whole 45.5 s after the zoom back
(`moving_final.png`), no error. The engine drew 203 boxes, median 272 ms; 10 took over 0.8 s, the longest 4.5 s (a
new box shape lays out its aligned cells once). Against a fresh 2 m view of 15 pieces, all 192 frames in 15.4 s, the
20 pieces after the moves took 45.5 s with 72 piece-frames already in; 203 draws of about 0.3 s over three workers
account for some 20 to 25 s of it, the rest is not explained. The run's first own-frame times are 3.0 to 5.5 s.
(Superseded by the streaming build: 23.0 s, see "Checked last" below.)

The 8 and 16 m stand-ins (`measure_standin.py`: the page's piece requests held unanswered so only the preview can
draw; `measure/standin.json`, `standin_*.png`): at the wadi and at a view lying wholly on the grid, at 8 and 16 m, all
20 pieces drawn from the 20 m preview within 0.2 s, none waiting, no blank piece. The first try in
`measure_moving.py` did not catch it (its 16 m row reads no stand-in and an own frame at 0.0 s): its wait for a
screen of stand-ins only timed out after 30 s, by when the own frames had come; the cause of that is not established.

### Streaming, as the QGIS slider (his word of 2026-12-08: "feel like streaming as you did in QGIS")

Read as two numbers: how soon a move (Play, a drag, a pan) shows a sharp picture, and how much of playing is sharp.
`measure_stream.py`: on a server just started, at 2, 8 and 16 m, Play at 4 frames a second on arrival (12 s), a drag
of 30 frames in 1.5 s, three half-screen pans while playing; on this PC and on a link held to 30 Mbit/s down
(`measure/stream_*.json`).

Found first:
- A 2 m frame of the view's 15 pieces: 0.2 s to draw, 0.05 to 0.14 s to pack in the 16-bit form. A new area: 1.4 s
  alone to lay out its window at 2 m (engine code shared with the maps of record, not touched in this step; my
  reading then, "three quarters of it the terrain objects' edits", was wrong: they cost 0.001 to 0.03 s a window, see
  "A new area's layout" below), 4.7 to 7 s at 8 and 16 m, each worker its own; then 0.55 to 0.7 s a frame there.
- This PC uploads at 141 Mbit/s (Cloudflare's speed test): a viewer's own link sets the pace over the internet.
- The stall at the start of play: on this PC the browser opens six connections to the server (HTTP/1.1), and the six
  frame requests waiting on a new area's layout held them all, so the preview (66 ms when it got through) queued
  behind them for seconds. Through the tunnel the browser speaks HTTP/2 and has no such limit.
- My earlier guess for the 45.5 s after moving (leftover requests) was wrong: the page held at most 6 in flight.

Built (viewer only; engine untouched):
- The server's one queue for the drawing workers (`Dispatch`): a job goes to the first worker free, the frame on the
  screen now first, and one whose browser has gone (a move, a cancel) is dropped before it is drawn (4 of 4 in the
  check). Starlette's `is_disconnected()` never fires under the access middleware; the request's own messages are read.
- The page: while playing it asks for the frames the playhead will reach when they can arrive (recent wait x frames a
  second ahead) and cancels those passed or off the screen; paused, the slider's frame goes first, past the cap. On
  this PC 4 frame and 2 preview requests at once; through the tunnel 6 and 6.
- Play waits up to 2.5 s for sharp frames before it starts ("Starting…"), as a video does; then plays on the preview.
- Pieces in 8 bits: depth on a log scale from 0.01 to 60 m, 255 steps of 3.5 % (3.5 mm at 0.1 m), a grey PNG: 27 to
  38 % fewer bytes and a quarter of the packing time; the browser reads the codes back exactly (checked); the threshold
  cuts in the same units, as centimetres did. Hazard, the max-depth tiles and the value under the cursor unchanged; a
  tab opened before gets the 16-bit form.
- Stand-ins drawn smoothed, not as 20 m blocks; at 8 m and wider a preview four times coarser (a tile or two a
  screen) comes first, then the 20 m one, which there is a tile a piece.
- The workers lay out the run's aligned cells before the server says ready.

| | before, this PC | after | before, 30 Mbit/s | after |
|---|---|---|---|---|
| 2 m, Play on arrival: first sharp | 2.7 s, after a 2.7 s stall | 1.9 to 2.0 s, no stall | 2.0 s, 2.3 s stall | 2.1 to 2.4 s, no stall |
| 2 m, share of play sharp | 97 % (after the stall) | 85 to 93 % | 53 % | 83 to 89 % |
| 2 m, drag, sharp after letting go | at once | at once | 1.2 s | at once |
| 2 m, pans while playing: share sharp | 58 % | 67 to 70 % | 53 % | 68 % |
| 8 / 16 m, stalls at the start of play | 4.7 / 7.7 s | none | 7.6 / 10.2 s | none |
| 8 / 16 m, share of play sharp | 0 / 0 % | 26 to 27 / 12 to 26 % | 77 / 16 % (stalled) | 17 to 22 / 4 to 10 % |
| 8 / 16 m, drag, sharp after letting go | 1.9 / 3.5 s | 0.9 to 1.4 s | 1.9 / 2.9 s | 1.2 s |

The "after" column is the first streaming build (`fc50940`), before the read-ahead fix below; a 12 s play reads at
most 48 frames ahead either way [Likely unchanged]. Shares before and in the first build are of pictures drawn; with the coarse stand-in they are of time on screen
(the blank share, of pictures 7 to 31 %, is 0 to 2 % of the time). At 8 and 16 m playing stays mostly on the
smoothed preview: the engine draws a screen there in 0.55 to 0.7 s, under the play rate, and lays out each new area
in 5 s or more. Five workers did not help on this PC (only 4 requests leave the browser at once; each worker lays out
its own copy of every new area): 2 m 80 %, 8 m 17 %; three kept. Not tested: the tunnel itself (HTTP/2) from outside,
a phone, his own eye on the feel.

Checked last (`measure/final/`, `measure/longplay_*.json`):
- A loop found and fixed (`06c7a95`): while playing the page asked up to a whole run ahead, and its own clean-up
  cancels any frame more than half a run ahead as passed, so a long play asked, cancelled and asked again. The ask
  now stops at half a run. `measure_longplay.py`, 60 s of play at 2 m, 4 frames a second: on this PC and on 30 Mbit/s
  alike 192 requests, 192 frames drawn, 192 in the browser, none cancelled, 95.6 MB; sharp all the time from 10 s on
  (31 to 79 % in the first 5 s). The lead (frames the playhead passes while one is fetched) is now held to a quarter
  of the run, so a window is always asked and a stale long wait is measured again (at half it could, at 8 frames a
  second and a 12 s mean wait, leave play asking for nothing; never seen); the 60 s play unchanged with it
  (`longplay_local_cap.json`).
- A fresh 2 m view filled while paused, the same probe on the build before streaming and on this one, each on a server
  just started: 19.2 s against 16.0 s; a half-screen pan 10.8 and 11.4 s against 10.0 and 10.1 s (workers busy 82 %
  against 91 %). `measure_pans.py` alone cannot rank the builds: on this build three runs gave a fresh 2 m view in
  20.8, 23.7 and 14.4 s and a pan in 14.0, 14.7 and 8.9 s (`measure/final/pans.json`, `final_h2caps/pans.json`,
  `final/pans_2.json`), the build before one run, 17.1 and 9.1 s; the two slow runs came back to back. The third run:
  own frame 1.9 s at 2 m, 1.2 s after a pan, 3.2 s at 4 m; 67 MB where 104 MB were. `final_h2caps/` is the same test
  with the page told to use the tunnel's 6 and 6 requests over this PC's HTTP/1.1: not faster here, so the local cap of
  4 and 2 costs nothing measurable. The table above with 15.4 s is the build before streaming.
- Moving while it loads, remeasured: the view back at 2 m whole 23.0 s after the zoom back (was 45.5 s), the 2 m own
  frame 1.9 s (was 5.5 s), no loaded frame dropped, no error; 208 draws of 0.27 s median over three workers are 19 s of
  it. So the 45.5 s was mostly workers left idle, not drawing [Likely: one run each].

### A new area's layout (his "Speed up", 2026-12-08)

Found, timing one window's lay-out stage by stage on W1D T1:
- Each new window worked again what is the same for the whole run: the strip's join with the squares (0.17 s), the
  face sills (0.07 to 0.08 s), the ground over the datum, the terrain objects' edit in the cell reader (0.09 s), the
  strip's extent (0.07 s), and a test of every square of the join against the window (0.08 s); at each coarser pixel
  the first window also searched the strip's node slots (about 1 s).
- The terrain objects' edits themselves: 0.001 to 0.03 s a window. My earlier "three quarters of it" was wrong.
- The engine keeps 96 DEM chunks open; a window at 4 or 10 m spans about 180, so it opened chunk files 436 times.
- Three workers each read on 16 threads, 48 threads on 16 cores, and a lay-out waited on them.
- Pieces first on the screen at different moments were asked for in one request, and the engine laid out their union
  as a third window: about half the lay-outs during pans.

Built:
- Engine (`f27618a`, shared with the QGIS slider): the run-wide parts worked once a run and held; the node slots taken
  from the rings when no ring holds a node twice (checked against the search on every slot); the strip's extent worked
  once; the join tested only near the window. Every pixel identical to the bit at HEAD on his run, which carries 225
  terrain objects (pit fills): 63 arrays, 21 million wet pixels at 2, 4 and 10 m, each window built after the one
  before was closed. The maps of record go through the same join test, node slots, extent and cell reader: same
  results by the products tests, not rerun on a real run.
- Engine (`4d5c717`): `reuse_ratio`, off by default (QGIS as before): a view inside a window already laid out at the
  same pixel is drawn on it up to that many times its own area; the viewer sets 4. Same pixels (checked at 2, 4, 10 m).
- Viewer: 2 reading threads a worker (1 was no better), 2,048 DEM chunks mapped, each coarser pixel's set-up made
  before the server says ready, and a frame's request never joins two batches of pieces.

One window's lay-out alone: 2 m 0.92 to 1.20 s to 0.38 to 0.70 s, 4 m 1.0 to 2.7 s to 0.47 s, 10 m 1.3 to 2.8 s to
0.58 to 0.65 s. `measure_stream.py`, the build before (`4498eab`, engine and viewer) and this one, each on a server
just started (`measure/layout/`):

| | before, this PC | after | before, 30 Mbit/s | after |
|---|---|---|---|---|
| 2 m, Play: first sharp | 2.1 s | 1.3 s | 2.1 s | 1.3 s |
| 2 m, share of play sharp | 83 % | 90 % | 83 % | 89 % |
| 2 m, pans while playing: share sharp | 69 % | 86 % | 66 % | 84 % |
| 8 m, Play: first sharp | 7.3 s | 2.7 s | 8.4 s | 2.6 s |
| 8 m, share of play sharp | 30 % | 60 % | 21 % | 54 % |
| 8 m, pans while playing: share sharp | 0 % | 35 % | 0 % | 46 % |
| 16 m, Play: first sharp | 9.0 s | 4.0 s | 10.0 s | 5.9 s |
| 16 m, share of play sharp | 17 % | 54 % | 10 % | 38 % |
| 16 m, pans while playing: share sharp | 0 % | 17 % | 0 % | 36 % |
| 8 / 16 m, drag: sharp after letting go | 1.4 / 1.6 s | 0.8 / 1.2 s | 1.3 / 1.3 s | 1.0 / 1.1 s |

No stalls in any run. A fresh 2 m view filled while paused is drawing-bound and unchanged (16.1 and 16.0 s against 15.9
and 15.8 s; a half-screen pan 10.1 and 9.9 s against 9.9 and 9.9 s; interleaved, `fill_ab.json`); 60 s of play at 2 m
192 requests for 192 frames, none cancelled, 83 % sharp in the first 5 s (31 to 79 % before), sharp after. One run by
mistake on a server that had laid the same areas out gave a first sharp frame in 0.4 to 0.6 s at every zoom (not
kept): what is left at 8 and 16 m is still lay-out and drawing, not the network [Likely].

Tests at HEAD (`4d5c717` with the viewer commit): 934 passed, render, products, DEM store, strips and the plugin's
slider and map tests (`measure/layout/tests_at_head.txt`); the full suite not run. The slider in the real dock, W115's
three scenarios in throwaway QGIS profiles on his run: 10 of 10, 8 of 8 (drag), 7 of 7 (playback, every step within
QGIS's 250 ms) (`measure/layout/real_dock_*.txt`). His QGIS takes the change at its next restart.

Left, each a choice: every one of the three workers still lays out its own copy of each new area (sending an area's
frames to the worker holding it trades against spreading them); an 8 m screen is drawn at the 4 m pixel (four times
its pixels) and 16 m at 10 m, because the pixels are the map pixel times divisors of the cell (a 5 or 8 m step is an
engine rule); about 0.2 s of every window's lay-out is fixed.

### Play's start on a new area (his "Your recommendation", 2026-12-08)

My recommendation was a coarser drawing pixel at 8 and 16 m; measured, it is withdrawn. The engine's frame times on
an 8 m screen: 0.30 s at the 4 m pixel, 0.24 s at 5 m, 0.13 s at 10 m. On a 16 m screen: 0.30 s at 10 m, 0.62 s at
5 m. The cost is per cell, not per pixel, so a coarser pixel buys about 20 % at 8 m and nothing at 16 m.

A timed trace of Play on a new area found the start, not the drawing:
- At 8 m the three workers each lay the same new area out at once, 1.3 s each against about 0.6 s alone. The first
  sharp frame came at 2.89 s.
- At 16 m Play stopped waiting at 2.5 s and moved on. `prune()` then cancelled frames 40 to 43 and 46 to 49 just
  before they arrived, and the first sharp frame came at 5.34 s.
- The read-ahead's latency took the first request's wait, lay-out included, as a frame's time. The lead jumped
  about 13 frames, past the frames just drawn.

The fix, in the page only (`index.html`):
- Play waits up to 8 s while no sharp frame has come (`START_HOLD_MAX_S`), and 2.5 s as before once one has.
- A request whose pieces hold no frame yet stays out of the latency estimate.

Measured on CPU servers only, because the four W117 runs hold the GPU. The old and new pages alternated, each on a
fresh server, by `measure/start/trace_measure.py`; logs are `measure/start/cpu_*.log`.

| First sharp frame on Play (share of 12 s of play sharp) | Old page, run 1 | Old page, run 2 | New page, run 1 | New page, run 2 |
|---|---|---|---|---|
| 2 m | 1.37 s (90 %) | 1.13 s (92 %) | 1.21 s (90 %) | 1.29 s (91 %) |
| 8 m | none in 12 s (0 %) | none (0 %) | 4.23 s (5 %) | 3.36 s (4 %) |
| 16 m | none (0 %) | none (0 %) | 5.91 s (4 %) | none (0 %) |

On the CPU the old page never shows a sharp frame at 8 or 16 m within 12 s; the new one does at 8 m every time. Play
after the start is drawing-bound on the CPU (4 to 5 % sharp) and says nothing about the GPU.

On the GPU, after W117: three pairs, old and new page alternating, each on a fresh server (`measure/start/gpu_*.log`).
"Started" is the time from pressing Play to the frames moving, so a longer hold cannot pass for a sharper start.

| | Old page (3 runs) | New page (3 runs) |
|---|---|---|
| 2 m: started / first sharp / share sharp | 1.5 to 1.8 s / 1.2 to 1.6 s / 88 to 91 % | 1.7 to 1.8 s / 1.5 to 1.6 s / 88 to 89 % |
| 8 m | 2.5 s / 2.5 to 3.0 s / 53 to 67 % | 2.7 to 2.8 s / 2.6 to 3.0 s / 49 to 65 % |
| 16 m (old page: 2 runs) | 2.5 s / 5.5 to 5.8 s / 34 to 36 % | 2.6 to 3.2 s / 3.2 to 4.6 s / 48 to 50 % |

At 16 m the new page shows its first sharp frame about 2 s sooner and keeps a third more of play sharp, for a start
0.1 to 0.7 s later. At 2 and 8 m the two pages are within each other's spread. Three runs a side; the spread is wide.

**A freeze, older than this change.** The first old-page GPU run froze at 16 m: about 12 s after Play the page's main
thread stopped answering, and the renderer was killed 535 s later. The new page's GPU run at 10:44 stalled the same
way: 2.4 h with its output discarded, so the first reading, a stalled harness, is withdrawn. Two freezes in eight GPU runs of this test,
both at 16 m during play; none in four CPU runs. A visitor's tab would hang the same way [Likely]. Not caught:
`measure/start/catch_freeze.py`, which pauses the page's debugger when a call gets no answer and prints the JavaScript
stack, ran eight times on fresh GPU servers with the new page and saw no freeze (`measure/start/catch/`). Two in sixteen
GPU runs in all, one on each page; the cause is open.

The live server reads `index.html` on every request, so https://wadi2d.omanfp.com has served this page since the edit.

## Measured (`measure.py`, a fresh headless Chrome, 1366 x 768, his W1D T1 run, this PC's RTX 5080)

| | Whole run (cells, 100 m) | 1:39,000 (10 m) | 1:3,667 on a wadi (2 m) |
|---|---|---|---|
| First frame | at once (1.95 s from opening the page) | 3.5 s | 1.2 s |
| Whole view (192 frames) in the browser | 69 s, 6 MB | 46 s, 69 MB | 28 s, 15.5 MB |
| Fast drag, 3 frames every 60 ms | 0.5 ms a step at most, 100 of 102 on their own frame | 0.4 ms, 100 of 101 | 0.4 ms, 100 of 101 |
| Playback at 8 frames a second | 48 of 48 on their own frame | 48 of 48 | 48 of 48 |
| Max depth raster (2 m), server, idle, first read | about 0.6 s | 69 ms | 40 ms |

A view seen before is drawn from the server's cache (19 ms in the browser). While the animation of another view is still
being drawn the max depth waited 0.6 to 3 s: the drawing runs in the web server's own process; the cure is the engine's
render process beside it, as QGIS has it. `measure/`: `measure.json`, screenshots, a GIF of a drag and playback at 1:3,667.

### The whole run kept in the browser (his "build it", 2026-12-08, after the early-warning site's way)

His ask: as the early-warning site does, download the whole file with the playback bar showing its progress, then
replay seamlessly, the site working as now meanwhile. Only the coarse layer can be whole: [Likely] the run at 2 m is
3 to 5 GB (wet ground under 3 % of a frame, still about 26 million pixels at 2 m); measured on W1D T1 in the page's
8-bit form, all 192 frames: 69 MB at 20 m, 21 MB at 40 m, 4.6 MB at 80 m. His choice: twice the cell size and coarser.

- `preview.build_bundle`: the preview's levels 1 to 5 (40 to 640 m on W1D T1) as one file per 16 frames, the same tile
  bodies `/api/ptile` sends, and an index; `web_bundle/<version>/` beside `web_preview.h5`, the version naming the
  preview as it is (a rebuilt preview gives new addresses). W1D T1: 29.1 MB in 12 files (0.13 to 6.7 MB), 8.5 s,
  made by the server at its start and on the first ask (`/api/bundle`); the files at `/bundle/<version>/<file>`,
  `Cache-Control: public, max-age=31536000, immutable`, ranges served.
- The page (`startBundle`): starts once the first view holds its frame; fetches from the slider's 16 frames onward in
  pieces of 1 MB, each only while the screen holds its own frame and Play waits for nothing; keeps each file in the
  browser's storage (Cache Storage, older versions dropped); a preview tile in hand is unpacked there in place of a
  request. A second strip under the slider fills by 16 frames as files arrive; the stats panel says MB done or "in this
  browser"; off with data saver, without `DecompressionStream`, or with `?bundle=0` in the address.
- Measured on this PC (`measure_bundle.py`, `measure/bundle/`): the whole run in 0.5 to 0.7 s; then playing 8 s at
  8 frames a second at 32, 64 and 128 m: 0 preview requests, 0 stalls; at 16 m the 80 m stand-ins unpacked in the page,
  the 20 m tiles under each piece still from the server (180 requests: level 0 is not in the file); a second visit
  with the same profile: all 12 files from the browser, 0 requests. On a 10 Mbit/s line the first sharp 2 m frame on
  arrival: 1.47 to 1.53 s with the file downloading, 1.48 to 1.52 s with it off (three pairs, frames held by the server).
- Cloudflare keeps its own copy (checked 2026-12-09 through the service token): every file `cf-cache-status: HIT`,
  6.7 MB in 0.6 to 1.3 s to this PC; `/api/*` stays `DYNAMIC` (not kept), as intended.
- Not done: the 2 m pieces kept in the browser between visits; a phone.

## Online: https://wadi2d.omanfp.com (his go of 2026-12-08)

- The sewer app's pattern, kept apart from it: this PC, a separate Cloudflare named tunnel `wadi2d` (created with the
  existing account certificate), its own config `C:\Users\mojtaba\.cloudflared\wadi2d.yml` (ingress
  wadi2d.omanfp.com to http://127.0.0.1:8793, then 404), log `%LOCALAPPDATA%\cloudflared\wadi2d.log`, the DNS CNAME
  made by `tunnel route dns`. Nothing of the sewer tunnel `w19`, its config, port 8765 or its Access application touched.
- **Kept online by a scheduled task since 2026-12-08 (his "Yes set it up"):** "Wadi2D viewer online" runs
  `online/keep_online.py` with pythonw at logon and every minute; it starts the server
  (`python server.py <run> --port 8793`, settings in `online/online.json`) and the tunnel
  (`cloudflared tunnel --no-autoupdate --config <wadi2d.yml> --logfile <wadi2d.log> run wadi2d`, always with --config)
  when either is not running, never stops anything, and writes each start to `online/keep_online.log`;
  `online/install_task.ps1` registers it. Why: both had been started by hand from a Claude session and both died
  unseen on 8 December (the tunnel at 18:25 UTC with no shutdown line, the server later with no error), and port 8790
  is shared with a plain file server of another of his products, which the tunnel then served at this address. Port
  8793 is the viewer's alone: a stopped viewer now gives an error page, never another product. A hung server (process
  alive, not answering) is not caught. Health check: `cloudflared tunnel --config <wadi2d.yml> info wadi2d` lists a
  connector and http://127.0.0.1:8793/api/stats answers; a 302 from the public address proves nothing (Access answers
  at Cloudflare's edge with the tunnel dead). The task runs only while he is logged on to Windows (Interactive, no
  stored password): after a restart or power cut the site stays down until he logs on, at the PC or by Remote
  Desktop, then returns within a minute.
- **Sign-in lasts 1 week (his "Yes extend", 2026-12-10):** the wadi2d application's session duration raised from
  24 hours to 1 week; his "Me" policy follows the application's. His report that morning that the site was down was
  the sign-in page after 24 hours; server, tunnel and keeper were fine.
- **The public address from this PC without a login (his "1", 2026-12-09):** Access service token `claude-wadi2d`
  (1 year, to 9 Dec 2027) let in by the reusable policy `claude-service-token` (Action Service Auth) added to the
  wadi2d application beside his "Me"; its values in `%USERPROFILE%\.cloudflared\wadi2d_claude_token.json` (out of git);
  `online/check_public.ps1 [-Path /api/stats]` fetches through Cloudflare with it and prints status and cache status,
  never the token. The viewer took the token's signed JWT unchanged (team and audience already checked). The token's
  first secret reached a tool output (Cloudflare's new `cfast_` secrets slipped past a hex-only filter) and was revoked
  at once by a second rotation; the secret in the file was copied by the page's own copy button, never read.
- The server refuses every request that came through Cloudflare without a valid Access token signed by his team
  (`keyvanlu-m.cloudflareaccess.com`); checked from outside: 403 on the page and the data. His Access application for the
  subdomain (Zero Trust > Access > Applications > Add > Self-hosted, subdomain wadi2d, domain omanfp.com, policy "Me")
  was added by him the same day; its tag is pinned (`WADI2D_ACCESS_AUD`), so only its tokens are taken.

## Not done

Hazard and arrival time (his approval first); a preview for speed and hazard; a new area's layout (0.4 to 0.7 s a
window since his "Speed up", each of the three workers its own copy); playing sharp at 8 and 16 m (54 to 60 % of play
on this PC; drawn at the 4 and 10 m pixels); the bytes of a 2 m view on the internet (63 MB for 12 s of play at 2 m in 8 bits); the tunnel timed from
outside; a phone layout check.
