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

Checks: plugin tests 803 of 803; the real dock `dock_folders_cancel.py`, 16 of 16 (`logs/`): the folders, the cell
size in Mesh, Build mesh with no rain (31,971 cells of 30 m on Bidah), Suggest cancelled from its bar and its outcome as
one line with Details. A cancel with a batch launcher was also checked: the launched Python ended, code "Cancelled.".

Not covered: Run keeps its own Stop; the depth-area study, Preview rain and Make map have no clickable bar; no human
hand has clicked the bar; dock scenarios of earlier W folders that set `terrain.dx` need `mesh.dx` to be rerun (39
files, records, left as they are; `tests/dock/harness.py` updated). His `W1D T1` project keeps its W106 folder, which he
chose (empty the box and the default comes).
