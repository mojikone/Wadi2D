# W111 one project file (design note, live; nothing built)

His request of 2026-11-24: one file that, when opened, brings back every model run in a project, as a HEC-RAS `.prj`
or a QGIS `.qgz` does, so that a user, or someone trying the plugin, opens one project and the dock is filled.

## Where it stands today [Certain, read from the plugin]

- **One model per QGIS project.** The dock's whole state is one versioned document (`model_doc.py`, format 8) kept in
  the `.qgz` as one project entry (`Wadi2D/model`, `model_store.py`), refreshed every 2 s. A second model in the same
  project replaces the first in the dock; the only way to keep both is a named scenario file.
- **Copies elsewhere.** Every run folder holds `model.wadi2d.json` beside `job.json` (Open a run refills the dock);
  scenarios are files in `<output folder>/scenarios/`.
- **Layers.** A layer choice is saved by its id, its source and its name (`widget_state.py`); the source is the
  absolute path. The layer tree has one group per model, `Wadi2D - <output folder>`, with `Inputs` and one
  `Results - <run>` per run (`layer_groups.py`).
- **Paths are absolute** in the model document, `job.json` and `config.resolved.json`. Evidence that this breaks:
  W106's runs were built in a worker folder and moved; on 2026-11-24 the dock's domain still pointed into the worker
  folder, and remaking W106's maps needed the paths rewritten in memory (W110 `scripts/remake_w106.py`). A project
  zipped and sent to another PC would break the same way.

## How the others do it [Likely, from their file formats as known; not re-read for this note]

| | Project file | What it lists | Results |
|---|---|---|---|
| HEC-RAS | `.prj`, plain text | geometries `.g01`, flows `.u01`, plans `.p01` (a plan = one geometry + one flow + settings), the current plan | `.p01.hdf` beside the plan |
| HEC-HMS | `.hms`, plain text | basin models, met models, controls, runs (a run = basin + met + control) | DSS and a results folder |
| QGIS | `.qgz` (zip of `.qgs`) | layers, styles, layouts; paths relative to the project by default | none |

The pattern to copy is HMS's and RAS's: **a project lists models; a model owns its runs; every path is relative to
the project folder.**

## The proposal

1. **The `.qgz` stays the one file the user opens.** It already carries the dock's model and the layers; a second file
   type would be a second thing to keep in step. Inside it, the single `Wadi2D/model` entry becomes a **project
   index**: a list of models, each with its name, model type, its model document and its output folder, plus which
   model is current. A plain-text copy (`<project>.wadi2d.json`) is written beside the `.qgz` on every save, so the
   models can be read, compared in git and recovered without QGIS (the same reasoning as the run-folder copies).
2. **A Models bar at the top of the dock**, the RAS plan list: pick a model (2D, Lumped, Hybrid Lumped, Hybrid 2D or
   any name), New, Duplicate ("save plan as"), Rename, Delete. Picking one swaps the dock's state and expands that
   model's layer group; the others stay in the project untouched.
3. **Runs belong to their model.** Pressing Run adds the run folder to its model's list; the Results page lists runs
   by model, and Compare (built) reads across models.
4. **Every path relative to the project folder**: layer sources in the model documents, and the paths in `job.json`
   and `config.resolved.json`; the engine resolves them against the job's own folder. A path outside the project folder
   (the DEM on another drive) stays absolute and is named as not portable.
5. **Package project**: one dock action that zips the project folder for someone else: the `.qgz`, its inputs, the
   model documents and the chosen runs' rasters. `results.h5` is optional, being the large part (11 GB for Block 2's
   2D run). Before zipping it lists every path outside the folder and offers to copy it in. This is the "someone
   trying the plugin" case: they unzip, open the `.qgz`, and every model and run is in the dock.
6. **Old projects open as before**: a project with today's single entry becomes an index with one model named after
   its output folder. Scenario files beside it are offered as models ("Add as model"), not converted silently.

## For his decision

**Decided 2026-11-24, his "Yes, all four": the recommended answer to each of the four below.**

1. Index in the `.qgz` with a readable copy beside it (recommended), or a separate project file the `.qgz` points to.
2. Scenarios become models, one concept (recommended), or both kept.
3. A run folder outside the project folder: allowed and flagged not portable (recommended), or refused.
4. Package project: rasters by default, `results.h5` on a tick (recommended), or everything.

## Cost and order [Guessing]

[BROAD]: it touches the plugin's model store, the dock's top bar, the results page and the engine's path reading. In
order, each tested through the real dock: relative paths in the engine and the dock first (it fixes the W106 kind of
breakage on its own, about a day); then the project index, the Models bar and the migration (two to three days); then
Package project (about a day). Block 2's four W106 models in one project are the end-to-end check: open the `.qgz`
on another folder or PC, all four in the dock, each run's maps loading.
