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

## Phase 1, relative paths: [PRESERVE-CHECK] (written before the edits, 2026-11-24)

- **KEEP** (not touched):
  - `job_hash`, the grid and strip cache keys, and every reading of the water.
  - The resolution rule already in `load_job`: a relative path is relative to the job file.
  - An old job with absolute paths: its `job.json`, `config.resolved.json` and hash, byte for byte as before.
  - An unsaved QGIS project: the dock writes every path absolute, as today.
  - The model document in memory, its fingerprint, every section's `state`/`restore`, and layer choices by id first.
  - The scratch jobs of Estimate, Build mesh, Preview, Suggest, Complete upstream and Generate basin, absolute as today.
- **CHANGE**:
  - Engine: one list of every path slot in a job (`wadi2d/io/job_paths.py`). `resolve_paths` uses it. Three slots the
    old list missed now resolve against the job folder: `boundaries[].flow.file`, `strips.banks` and
    `breaklines.bank_depth_map`. Before, a relative one was read against the working folder.
  - Engine: a path the job gives relative is written relative to the run folder in `config.resolved.json`, and an
    absolute one stays absolute. Every reader of `config.resolved.json` goes through one function that resolves against
    the run folder.
  - Dock, Run only: when the QGIS project is saved, every path in `job.json` under the project folder is written
    relative to the run folder (`./...`, `../...`). Paths outside it stay absolute and are named as not portable in a
    note on Run.
  - Dock, model documents (the project entry, the run copy, the scenario files): paths under the project folder are
    written relative to the file's own folder (the `.qgz` folder for the entry) and resolved on read. Model format 9,
    with an identity migration from 8. The entry is rewritten when the project folder changes (Save As).
  - Plugin readers of a run's job (Open run, Import a job, the Results rows, the default DEM, the map notes) resolve
    `./` and `../` paths against the job's folder.
- **FILES**:
  - Engine: `wadi2d/io/job_paths.py` (new); `wadi2d/run.py` (`load_job`, `resolve_paths`, the three writes of
    `config.resolved.json`); the readers in `products/runner.py`, `products/result_lines.py`,
    `products/study_lines.py`, `products/time_slider.py`, `render/run_source.py`, `workbook/study.py`,
    `engine/observed.py` and `engine/cli.py` (`window`).
  - Plugin: `portable.py` (new, no Qt); `dock.py` (`_launch`); `model_store.py`; `model_doc.py` (format 9);
    `job_reader.py`, `results_links.py`, `dem_choice.py`, `map_notes.py`.
  - As built, the FILES list differed in three ways. `engine/cli.py` (`window`) reads only the pixel settings and was
    left alone. `wadi2d/config/schema.py` gained one private attribute on `RunConfig`, `_portable`. It is not a field:
    no job names it, the JSON Schema and every hash are unchanged. `job_reader.py` needed no edit, because `refill` is
    given the job already resolved by `model_store`.

## Phase 1, relative paths: what was built and tested (2026-11-24)

**Built.**

- **Engine** (`wadi2d/io/job_paths.py`):
  - One walk over every path slot of a job, `map_paths`: `PATH_FIELDS` plus the section tables, `boundaries[].flow.file`,
    `strips.banks`, `breaklines.bank_depth_map`, gauge and observed files, the land rasters and `data_tables.file`. A
    guard test reads the JSON Schema for every text field that looks like a path and fails on one the walk does not
    cover.
  - `load_job` makes every path absolute and remembers which the job gave relative.
  - The three writes of `config.resolved.json` go through `write_resolved`. It writes those paths relative to the run
    folder (`../../data/dem.tif`). A job with none writes `model_dump_json` exactly as before.
  - The nine readers of `config.resolved.json` (three in products, Result lines, study lines, time slider, renderer, workbook,
    observed) go through `read_resolved`, which resolves against the run folder.
- **Dock**:
  - `portable.py`, with no Qt. With the project saved, Run rewrites `job.json` with every path under the project folder
    relative to the run folder, marked `./` or `../`. A path outside the folder stays absolute and is named in a note
    ("... lie outside the project folder and stay absolute, not portable ..."). An unsaved project, or a run folder
    outside the project folder, writes the job as before. A path under the project folder counts even before it exists
    (the output folder before the first run).
  - Model documents: the project's entry, the run copy and the scenario files write their paths relative to their own
    file's folder (the entry: the `.qgz` folder) and read them back absolute. The document in memory, its fingerprint
    and every section are unchanged.
  - Model format 9 (identity migration from 8). The entry is rewritten when the project folder changes (Save As).
  - Open run, Import a job, the Results rows, the default DEM and the map notes read a job's `./` and `../` paths from
    its own folder.

**Tests.**

- New tests: `tests/engine/test_job_paths.py`, 7 of 7. They cover the schema guard, every slot once, the old text byte
  for byte, the `./` and `../` marks, a path on another drive, a relative job hashing as its absolute twin, and a real
  CPU run read back after its project was copied away and the old ground deleted. `tests/plugin/test_portable.py`, 8 of
  8, ends with a dock-style job resolved by the real `load_job`, all 8 slots absolute.
- Plugin suite: 778 passed (770 on the base, plus 8 new). The only edits to old tests are five `VERSION == 8` asserts
  changed to 9 (`logs/phase1_plugin.log`).
- Old jobs (`scripts/hash_check.py`, `logs/hash_base_af8a936.json` against `logs/hash_branch_phase1.json`): 63 jobs.
  They are W1's 36 validation jobs, every `job.json` of W106's runs, and W79/W45/W57 jobs. 56 were hashed and 7
  skipped for missing inputs, the same on both trees. All 63 are identical in `job_hash` and in the sha256 of the
  `config.resolved.json` text they write.
- Engine tests in the touched folders (`tests/engine`, `products`, `render`, `workbook`, and the section, rain, basin
  job and outline tests): `logs/phase1_engine.log`, count below.
- Real dock, QGIS 3.44.8, throwaway profiles (`logs/dock_portable_a.txt`, `logs/dock_portable_b.txt`):
  - Part A, 14 of 14 (`dock_portable_a.py`). A project folder holding its own clipped 5 m Bidah DEM, domain and outlets
    is saved as `Bidah project.qgz` and runs a 20 m Bidah job to the end. `job.json`, `config.resolved.json`, the run's
    model copy, a scenario and the project's entry all name the DEM and the folders relative. No JSON the dock or the
    engine wrote (the engine's DEM cache aside) names the project folder absolute.
  - The folder was then **moved** (Move-Item, the old path gone).
  - Part B, 16 of 16 (`dock_portable_b.py`), in a second QGIS:
    - The moved `.qgz` opens with the model in the dock and nothing unrestored: DEM, domain and output folder are the
      moved ones.
    - Open run and the scenario come back whole.
    - The pixel slider layer loads, and the engine's renderer draws the moved run from its `config.resolved.json` and
      the moved DEM: 22,045 wet pixels of 90,000 at cell detail, and 680 at the 5 m pixel near the deepest water.
    - A new run in the moved project finishes, its job relative too.

**What changed in behaviour beyond the text of paths.** Three slots that a relative path never reached are now
resolved against the job folder: `boundaries[].flow.file`, `strips.banks` and `breaklines.bank_depth_map`. Before, a
relative one was read from the working folder. A job that gave one of them relative now hashes with the absolute path.
No job the dock ever wrote did this; the dock wrote all three absolute.

**For his decision.** A moved project's paths resolve to new absolute paths, so `job_hash` and the grid cache keys of
its jobs change. After a move, a run rebuilds its tables once, and a checkpoint made before the move will not resume.

**Not done in phase 1.**

- Runs made before W111 (W106's among them) keep absolute paths in their files and still break when moved. Only runs
  made from now on are portable.
- The scratch jobs (Estimate, Build mesh, Preview, Suggest, Complete upstream, Generate basin) stay absolute. They live
  in temp folders, or are remade on each click.
- `basin.json`, written by `wadi2d basin`, was not checked for absolute paths of its own.
