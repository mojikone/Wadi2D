# W107 complete upstream keeps the drawn edge

**Status (2026-11-17): built on `fix/complete-upstream` off `main` at `83bd416` (v0.5.0); not merged, nothing pushed.
Live. W97's default (the cut back) is superseded: it is now the Trim to the catchments button, only when pressed.**

## What failed him on 0.5.0

[Certain, from his saved project and the run's files, copied into `his_test/`] In the W106 project, Hybrid 2D scenario
open, he drew a memory layer "test rough outline" round Block 2 (1,532.8 km2, mountains to the sea) and pressed
Complete upstream. The domain came out at **0.15 km2** ("only a line"): 1,440.2 km2 removed, 0.0002 km2 added.

The cause was W97's rule: a pixel stayed only where its water last left the outline across a **kept edge**, a part of
the outline within 50 m of a kept line (the scenario's six boundary lines). His sea edge was drawn 0.1 to 0.7 km off the
scenario's coast line, so every pixel draining to the sea left "across a rough edge" and was cut. His requirement (W94,
Domain) is the opposite: the downstream part is the user's, the mountain edge is adjusted, every catchment draining in
is dissolved into the drawn area.

The dock also wrote that result beside the run folder the opened run's saved model named, a folder in an old worker
tree that no longer held the run (the saved models were fixed by the coordinator; the dock's rule is fixed here).

## What changed

**Complete upstream** (`wadi2d domain`, the default; `wadi2d/domain/outline.py`): every pixel of ground under the
outline stays, and every catchment draining into it is added. An edge where water leaves is the downstream edge, kept as
drawn; the streams there are named for outflow lines (W106's list and its Add N outflow lines there button). A pixel
outside whose water enters across a kept edge is still not added (it needs an inflow), as in W97. **Nothing is removed.**

**Trim to the catchments** (`wadi2d domain --trim`, a button of its own): the same completion, then a pixel stays only
where its water reaches a way out of the model, one of four:

1. it last leaves the outline across a kept edge (W97);
2. it reaches the end of the ground inside the outline (the sea, the DEM's edge; W97 needed a kept line within 50 m);
3. it passes over a kept line lying inside the outline, farther than 50 m from its edge (his north outflow lines, which
   his outline was drawn 0.4 to 1.3 km past);
4. it crosses a kept line, or ends within 50 m of one, within `DomainSettings.outlet_reach_m` (1,000 m) of where it
   left: a downstream edge drawn short of its line.

The rest is removed: ground whose water leaves across a side edge and runs on elsewhere. Way 4 was added after the
first Block 2 run (below): without it the trim took 757 km2 of his wadis.

**Both**: the part of the outline with no ground under it (the sea, 92.4 km2 of his outline) is no domain; the edge
follows where the ground ends there (`_assemble`), so the drawn edge's band no longer rings the sea back in.

**Align to catchments** is unchanged.

**The dock** (`plugin/wadi2d_qgis/domain_rows.py`, `domain_links.py`, `sections/terrain.py`):

- three buttons: Complete upstream, Trim to the catchments, Align to catchments; the box's note and Trim's tip say what
  each removes;
- the words after Complete or Trim say what was added, what was kept, what was removed and why, the ground a trim would
  take (shown on the map as Drains elsewhere), the outline with no ground; they open with **Check this first** when the
  domain is under half or over three times the area drawn;
- a scratch (memory) outline or kept-edge layer works, and the words say QGIS loses it on closing unless saved, and
  where the domain itself is saved;
- the domain is never written beside a run folder that does not exist: beside the run opened in the dock (Open a run),
  else in a temporary folder, said first in the words.

## Block 2 with his own outline

`scripts/s01_his_outline.py` runs `wadi2d domain` as the dock does, on the dock's own domain job of his test (the
scenario's terrain, walls, burns, basin settings at 5 m and 7.5 km2, its six boundary lines as kept lines); the
comparison with W79's hand-made domain is `scripts/s02_against_w79.py`. Numbers in `his_outline.json`,
`his_outline_first_trim.json` (the trim before way 4) and `against_w79.json`; the domains in `runs/` (out of git).

| km2 | 0.5.0 (W97) | Complete upstream | Trim, ways 1 to 3 only | **Trim to the catchments** |
|---|---|---|---|---|
| Domain | 0.15 | **1,539.41** | 683.33 | **1,408.87** |
| Ground under his outline kept (of 1,440.38) | 0.15 | 1,440.38 | 683.65 | 1,325.59 |
| Added, draining in | 0.0002 | 99.02 | 13.45 | 83.35 |
| Removed | 1,440.19 | 0 | 756.74 | 114.80 |
| Kept, drains elsewhere (what a trim takes) | | 130.46 | | |
| W79's domain (1,398.90) inside / left out | | 1,396.91 / 1.99 | | 1,393.60 / 5.30 |
| Beyond W79's domain | | 142.50 | | 15.27 |
| Symmetric difference with W79's | | 144.48 | | 20.57 |

- [Certain] **Complete upstream keeps all 1,440.4 km2 of ground under his outline and adds 99.0 km2 draining into it:
  1,539.4 km2, never 0.15.** 92.4 km2 of his outline is sea with no ground and is left out. No size warning (1.00 of
  the area drawn).
- [Certain] **Trim to the catchments gives 1,408.9 km2 against W79's 1,398.9 km2**; of the 130.5 km2 it takes, 127.2 km2
  lies outside W79's domain and 3.3 km2 inside it (W97 found the D8 lines and HMS's delineation part on the plain by
  this much). Removed: five catchments over 7.5 km2, 26.6 km2 at (436,663, 2,700,373) and 23.9 km2 at
  (423,198, 2,698,558) on the south edge, 10.8, 8.2 and 7.9 km2 at the south-east and south, and 37.4 km2 of slivers.
  W97's own check (a rough outline 1 to 3 km off, the sea edge drawn exactly) read 1,401.4 km2 and 10.5 km2 of
  symmetric difference; his outline is rougher at the sea and the north.
- [Certain] **Without way 4 the trim was wrong**: 683.3 km2, 756.7 km2 removed. His NE edge crosses the mouths of the
  big wadis on land, 0.1 to 0.7 km short of the coast line (428.7 km2 at (445,703, 2,739,253), 271.1 km2 at
  (455,693, 2,717,168)), so their water left across a drawn edge and met the coast line only beyond it.
- [Certain] The scenario's three north outflow lines (716, 493 and 400 m, Wadi HAT's) lie 0.7 to 1.3 km **inside** the
  completed domain, and on the trimmed domain's edge (0 to 6 m). After Complete upstream they are no longer on an edge;
  [Likely, not tested] a run would hold their cells at the prescribed level in the middle of the domain (a boundary is
  "cells along a line whose level is prescribed"), so with this outline either trim, or draw the north edge on them, or
  add the outflow lines the dock proposes and delete them.
- [Certain] Streams named for outflow lines: 52 after Complete upstream, 22 after the trim; the largest after the trim
  153.4 km2 at (445,705, 2,739,258), where his drawn NE edge crosses land short of the coast line, and 145.9 km2 at
  (448,930, 2,731,250) where the DEM ends 0.15 km or more from the coast line.
- Time: 86 s and 101 s of engine (124 s and 139 s with the edge check), on the DEM's chunk store of his test's folder.

## Tests

- `tests/domain/test_outline.py` 10 of 10. W97's cut tests run as trims; W97's fixture sea line now runs along valley
  A's mouth only (a boundary line lies on the domain's edge; one run on across valley B's mouth would make B's water a
  way out within 1 km, so a trim would keep B's slope near the sea). New: the completion adds what drains in and removes
  nothing; an outline cut across a valley at its downstream end keeps its ground and the command names the stream there;
  a sea edge drawn in the sea (the coast becomes the edge, a trim keeps what reaches the sea); a kept line inside the
  outline; a downstream edge drawn 300 m short of its line (kept at a 1,000 m reach, refused at 200 m).
- `tests/domain/test_align.py` 5 of 5; `tests/plugin/test_domain_rows.py` 9 of 9; `tests/plugin/test_contract.py`
  105 of 105; `tests/engine/test_edge_valleys.py` 16 of 16.
- Real dock (`dock_complete.py`, `tests/dock/run_check.ps1`, throwaway QGIS 3.44.8 profile, closed by the harness), on
  Bidah at 30 m with a memory layer outline drawn 200 m inside Bidah's domain: **24 of 24** on the committed code
  (`logs/log_dock_complete.txt`; an earlier run before the words' last edit also 24 of 24). Three buttons; Complete
  upstream on the scratch outline keeps all 22.73 km2 and adds 12.89 km2 (35.62 km2), said so, the scratch layer named,
  written beside the run folder, 7 streams named with the button; Trim keeps it all (the outlets lie 200 m beyond the
  drawn edge, within the reach); a missing run folder falls back beside the opened run, then to a temporary folder,
  nothing written beside the missing one; Align as before; the outflow lines added.

## Not done

- The full suite (one file at a time, the files above).
- A run on the completed or the trimmed Block 2 domain; what a boundary line inside the domain does in a run.
- `outlet_reach_m` has no dock control (1,000 m from the engine's default); `keep_m` neither, as before.
- The dock's words come from the report of this engine; an older engine's report would read partly (no ground, kept and
  drains-elsewhere areas missing).
