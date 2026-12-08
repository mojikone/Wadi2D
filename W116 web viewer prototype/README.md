# W116 web viewer prototype

His request of 2026-12-08: the depth layer that streams in QGIS, in a browser, at the highest quality and user
experience; show how fast, for the depth animation and the 2 m maximum depth; hazard and arrival time after his approval;
his domain omanfp.com later (the sewer app's way: this PC, a Cloudflare named tunnel, Cloudflare Access sign-in).

## How it works

- `server.py`: FastAPI on this PC (127.0.0.1:8790; 8765 is the sewer app's) in front of the engine's own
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
  waits for in full drawn before those merely near the focus (an early one waited 62 s).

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

## Online: https://wadi2d.omanfp.com (his go of 2026-12-08)

- The sewer app's pattern, kept apart from it: this PC, a separate Cloudflare named tunnel `wadi2d` (created with the
  existing account certificate), its own config `C:\Users\mojtaba\.cloudflared\wadi2d.yml` (ingress
  wadi2d.omanfp.com to http://127.0.0.1:8790, then 404), log `%LOCALAPPDATA%\cloudflared\wadi2d.log`, the DNS CNAME
  made by `tunnel route dns`. Nothing of the sewer tunnel `w19`, its config, port 8765 or its Access application touched.
- Started by hand, like the sewer app: the server `python server.py <run> --port 8790` from this folder, and
  `cloudflared tunnel --no-autoupdate --config <wadi2d.yml> --logfile <wadi2d.log> run wadi2d` (always with --config).
- The server refuses every request that came through Cloudflare without a valid Access token signed by his team
  (`keyvanlu-m.cloudflareaccess.com`); checked from outside: 403 on the page and the data. His Access application for the
  subdomain (Zero Trust > Access > Applications > Add > Self-hosted, subdomain wadi2d, domain omanfp.com, policy "Me")
  is his to add in the dashboard; until then nobody can open it. Its tag can then be pinned (`WADI2D_ACCESS_AUD`).

## Not done

His Access application (dashboard); hazard and arrival
time (his approval first); the render in its own process; tiles for sharing between viewers; a phone layout check.
