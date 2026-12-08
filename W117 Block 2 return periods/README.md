# W117 Block 2 return periods

The owner's approval, given in the flood early-warning session on 2026-12-08 and relayed by it: "Yes to 1 to 5".
Decision 2 was "Run Wadi2D for Block 2 at 10, 50, 100 and 500 years, so the map can follow the forecast". Decision 4
was "Put a Wadi2D depth animation of Block 2 on the public site, as static files". The early-warning console reads
these runs; it changes nothing here.

## What is run

Block 2 Hybrid Lumped at 10, 50, 100 and 500 years. Each is the W106 200-year job
(`W106 Block 2 from the dock, gaps fixed/runs/HybridLumped/job.json`) with its storm depth changed, made by
`make_jobs.py` into `jobs/`. The 200-year job's paths pointed at the worker folder W106 was built in. They are moved
to the same files in the main W106 folder, all checked to exist. Nothing else differs:
- the same domain, 20 m grid, aligned cells, basin, last points and 48 h;
- ARF by the "ARF FM" curve at each last point's area for the lumped part, and at 100 km2 for the 2D part;
- the same outputs.

| Return period | 24 h point depth, mm | Source |
|---|---|---|
| 10 years | 105.5 | `FM_10yr.met` |
| 50 years | 168.1 | `FM_50yr.met` |
| 100 years | 205.4 | `FM_100yr.met` |
| 200 years (W106, already run) | 251.0 | `FM_200yr.met` |
| 500 years | 327.2 | `FM_500yr.met` |

All the met files are the owner's HEC-HMS files in `2224 WS11/Batinah/Block 2/Hydrology/HEC_HMS_Block_02`. All five
storms use the "FM 10-1000yr" specified pattern and the "ARF FM" reduction table.

The dry run of the 10-year job: 1,336,935 cells in 1,472 tiles, about 0.42 s a step, solver about 6 min, 193 maps.

## Outputs

`runs/HybridLumped_<rp>yr/` holds:
- `pixels/pixel_depth.tif` and `pixel_hazard.tif` at 2 m, with the wet-share overviews;
- `maps/`, the 20 m cell maps;
- `results.h5`, 192 frames every 15 min;
- `web_preview.h5`, built by `W116 web viewer prototype/preview.py` after the run.

W106 HybridLumped's own `web_preview.h5` is built the same way, in its run folder.

Arrival time: `maps/arrival.tif` is blank on the aligned cells, so in the wadis (16.5 % of W1D T1's cells reaching
0.1 m, 18.5 % of W106 HybridLumped's). The early-warning console takes the first frame at 0.1 m or more instead.

## Status

Done on 2026-12-08, 13:08 to 14:18. `run_all.ps1` ran the four one after another, 16 to 20 min each from start to
maps. The run folders (19 GB) are kept out of git. The four runs are logged in `logs/run_<rp>.txt` and their previews
in `logs/preview_<rp>.txt`. `logs/run_all.txt` holds only its first line: my log watcher held the file, and the
script's later lines could not be written. The runs themselves were not affected.

Inflow peak at each last point, m3/s, from `network_peaks.csv`; the 200-year row is W106's own run:

| Return period | Bidah 03 | Faydh 01 | R5A | R2A | Z4C | HAT-J4 | Z4C outflow | Wet area, km2 | Mass error | Solver loop, s | Preview, MB |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 10 years | 162 | 428 | 419 | 701 | 691 | 963 | 570 | 57.6 | 1.0e-09 | 814 | 19.2 |
| 50 years | 292 | 750 | 746 | 1,326 | 1,285 | 1,864 | 1,213 | 88.6 | 1.1e-09 | 784 | 26.0 |
| 100 years | 369 | 940 | 946 | 1,717 | 1,658 | 2,432 | 1,577 | 105.6 | -5.8e-09 | 776 | 29.2 |
| 200 years (W106) | 463 | 1,173 | 1,205 | 2,198 | 2,126 | 3,142 | 2,027 | 122.0 | -8.8e-09 | 948 | 32 |
| 500 years | 618 | 1,559 | 1,654 | 3,006 | 2,931 | 4,360 | 2,798 | 142.9 | -9.3e-09 | 801 | 37.3 |

Every peak rises with the return period, and every run ended with its 2 m depth and hazard rasters, its 20 m cell
maps and its preview.

**W106's first preview had no wadis.** W106's saved config names its cache in the worker folder W106 was built in.
That folder no longer holds the aligned cells, so the preview builder could not place them. It drew the 200-year
animation without the aligned cells and said nothing: 203,544 wet cells at the fullest frame, against 278,598 for the
100-year run. All three of the main W106 cache's aligned-cell files from before December place the cells exactly as
the W117 runs do (246,761 squares). That placement is now saved in W106's run folder as `strip_lattice.npz`, which is
what the engine itself does once it finds the cache. The preview was rebuilt: 332,261 wet cells at its fullest frame,
32 MB, between the 100 and the 500 years. The builder now prints the run's note when it cannot place a run's aligned
cells (`e345c4d`).

Not checked here: the maps opened in QGIS, and the animation viewed in the browser.
