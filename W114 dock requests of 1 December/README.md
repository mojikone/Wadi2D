# W114 dock requests of 1 December (live)

His test of a new project (`W1D T1`, in his `Wadi 2D test` folder) on 2026-12-01, and what he asked from it. Branch
`fix/mesh-check-table-copy` (off `a40d247`), not merged, not pushed; installed in his QGIS profile on his word (the
profile's plugin link points at this branch's `plugin/wadi2d_qgis`; the main checkout's folder is the way back).

| His request | Built |
|---|---|
| Build mesh refused ("Set the depth and how many hours the rain lasts") | Build mesh checks only what shapes the cells; rain, its reduction, gauges, run times, dam start levels, breaches, initial water and CN edits are set aside for the mesh's job; Run keeps the whole check |
| The Mesh lines table cannot be filled from Excel | Ctrl+C / Ctrl+V as Excel's block; one value into every selected cell; Copy with headers on a right-click |
| The cell size belongs in Mesh, not Terrain | Moved; model format 10 carries an older model's value across; a run's job refills Mesh |
| Masses of text while something runs; the button should become a progress bar that cancels on a click | The six long actions' button gives its place to its bar; a click cancels (ignored the first second, asked after a minute; the engine's process tree ended, `taskkill /T`); the Run line and action outcomes show one sentence and Details, the whole text in Log Messages, tab Wadi2D |
| Runs by default in subfolders of the project's folder, by type | `<project>/runs/<type>/<model>`, runs numbered beside it; never another project's folder (the dock used to open every project on the last folder any project used, which is how `W1D T1` pointed at W106); a folder he chose stays; emptied, the default comes back; an unsaved project gets one when first saved |

| Where the layers he makes are stored; streams and breaklines made separately | Everything the dock makes from the ground goes to `<project>/inputs/<kind>/<kind>_N` (domain, streams, banks, crests, all three), numbered, never written over, shared by every model; an unsaved project keeps the old places. Suggest split: Find streams, Suggest banks, All three in Mesh, Find crests in Structures; the engine's `wadi2d breaklines --only streams,banks,crests --streams <his lines>`. Block 2 timed: ground 33 s, flow directions 13 s, streams 15 s, banks 15 s, crests 192 s, so Find streams takes about a minute of the 4.5. One grid cache per project under `runs/` (else each type folder would hold its own copy of the DEM store, 23 GB on Block 2) |

Checks: plugin tests 803 of 803; the real dock `dock_folders_cancel.py`, 16 of 16 (`logs/`): the folders, the cell
size in Mesh, Build mesh with no rain (31,971 cells of 30 m on Bidah), Suggest cancelled from its bar and its outcome as
one line with Details. A cancel with a batch launcher was also checked: the launched Python ended, code "Cancelled.".

Then: engine tests of the split 26 of 26 (banks and crests from his own stream lines equal those found together; a line
with no area reads it from the ground); plugin tests 808; the real dock `dock_split_suggest.py`, 16 of 16 (`logs/`):
streams alone (21 on Bidah), banks along them (114, as All three gives on the same job), crests in Structures, each
file under `inputs/`, nothing beside the run folder. His QGIS runs this branch's engine through `engine_here.py` (not
committed) named in the plugin's `engine.txt` (gitignored); both go when the branch is merged.

Then his request "make all tables possible to directly paste from excel": every table of the dock (26) takes Ctrl+C,
Ctrl+V and a right-click Copy / Paste (`table_keys.py`): a value goes in as typed (into the cell's list, number box,
tick or file chooser, else its text), so each table's own check takes or refuses it; a read-only cell is skipped; a
table with its own Add row grows to the block; rows from a layer are never added; one value fills a selection;
Excel's `1,234.5`, `12%` (as shown, 12) and `0:15` (in a pattern's minutes or hours) read; what did not go in is said
in the message bar and the log. The Paste buttons read the same forms and no longer fail without a word. Plugin tests
811; the real dock `dock_table_paste.py` 6 of 6 (a pattern and an ARF curve pasted into Data tables and kept).
Found: the plugin's own tests rewrite `plugin/wadi2d_qgis/engine.txt` to the main checkout's engine; restored after
each test run while his QGIS reads this folder.

Not covered: Run keeps its own Stop; the depth-area study, Preview rain and Make map have no clickable bar; no human
hand has clicked the bar; dock scenarios of earlier W folders that set `terrain.dx` need `mesh.dx` to be rerun (39
files, records, left as they are; `tests/dock/harness.py` updated). His `W1D T1` project keeps its W106 folder, which he
chose (empty the box and the default comes).
