# W111 one project file (built on `feature/one-project-file`, 2026-11-24; design note first, the three phases after it)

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
  job and outline tests): 989 passed, none failed (`logs/phase1_engine.log`, 27 min).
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

## Phase 2, the project index and the Models bar: [PRESERVE-CHECK] (before the edits, 2026-11-24)

The coordinator added an item from his test of 2026-11-24. His 2D run landed in the layer group "Wadi2D - Hybrid2D",
because the group is named after the Run section's output folder, which still read `runs\Hybrid2D` from an earlier
model. So:

- A model's layer group is named after the model's name in the index.
- The output folder's name is the fallback only where no model has been given a name.
- The dock says which folder and group the next run writes to, before Run is pressed.

- **KEEP**:
  - Every section, its state and restore, and the model document's format (9).
  - The run copy `model.wadi2d.json`; Open a run; Import a job.
  - The `save_scenario`/`open_scenario` methods, which the older dock scripts call.
  - The layer tree's pattern inside a model's group.
  - A project of format 8, and a new project: one model whose name, and whose layer group's name, follow its output
    folder as before. Every existing dock check and `groups_qgis.py` see the groups they saw.
- **CHANGE**:
  - The `Wadi2D/model` entry holds an index: models with name, model type, output folder, runs and their whole
    document, plus the current one. A format-8 entry becomes an index of one unnamed model. An older plugin reading the
    index refuses it in words ("not a Wadi2D model file").
  - On every save, a readable copy `<project>.wadi2d.json` is written beside the `.qgz`.
  - A Models bar at the top of the dock: pick, New, Duplicate, Rename, Delete, and the next run's folder and group.
    - Picking a model keeps the shown one and puts the picked one in the dock, then expands its layer group.
    - New starts at the defaults, with its output folder `<project>/runs/<name>`, or none when the project is not
      saved. Duplicate copies the shown model, with its output folder a sibling named after the copy. Both keep a
      second model out of the first one's folder and group.
    - From the second model on, every model's name is fixed. A named model's group is its name, whatever its folder
      says.
    - Rename retitles the group. Delete removes the model from the list only; files and layers stay.
  - Run registers the run folder under its model. The Results page's Compare list shows every run of every model, as
    `model / run`, with "not portable" for a run folder outside the project folder.
  - Scenarios become models (decision 2):
    - The Model box's "Save as scenario" row is hidden.
    - "Open scenario" becomes "Add as model", which adds the chosen scenario file as a named model. Nothing is
      converted silently.
    - The two methods stay for the old scripts.
- **FILES**:
  - New: `project_index.py` (no Qt) and `models_bar.py`.
  - Changed: `model_store.py` (the index, the bar's actions, the readable copy), `layer_groups.py` (`set_naming`,
    `model_name`, `model_of_run`), `model_bar.py` (the scenario rows), `dock.py` (the bar's place, the run's
    registration) and `results_links.py` (the runs by model).

## Phase 2: what was built and tested (2026-11-24)

**Built.**

- `project_index.py`, with no Qt:
  - It holds the index: format `wadi2d-project` 1, every model with its name, a `named` flag, its type, output folder,
    runs and document, and the current model.
  - The migration from a format-8 entry.
  - The names and their rules: unique; from the second model on every name is fixed.
  - Rename, remove (the last model stays), the runs of every model with a flag for those outside the project folder,
    and the readable copy's path.
  - Every path in it follows phase 1's rule, relative to the `.qgz` folder.
- `model_store.py`:
  - The entry is the index, rewritten when anything in it changes, and always when the project is saved. On every save
    the readable copy `<project>.wadi2d.json` is written beside the `.qgz`.
  - Pick, New, Duplicate, Rename, Delete and Add as model. `add_document` adds any model document, a run's
    `model.wadi2d.json` among them.
  - Run registers its folder under the model in the dock.
- `models_bar.py`: the Models bar over the dock's pages, so it shows on the start page, the model and the results. It
  holds the list, a name field and the four buttons. **Under them, the next run's folder and layer group, said before
  Run is pressed** (the coordinator's item).
- `layer_groups.py`: `set_naming`. A named model's layer group is its name, and so are its runs' results groups,
  whatever the Run section's output folder says. With no named model (format 8, a new project, one model) the group
  follows the output folder as before. **This fixes his case only once his models are named.** His W106 project
  opens as one unnamed model, whose group still follows Run's folder ("Wadi2D - Hybrid2D" while it reads
  `runs\Hybrid2D`), until he renames it or makes a second model. The bar names that group before Run either way. For
  his decision: name the migrated model at once, after its folder, so it no longer drifts.
- `model_store.py`, after the advisor's review: while a run is going, Pick, New, Duplicate, Delete and Add as model are
  refused in words, so a run's results land in the model that ran it. Generate basin, Suggest and the other engine
  actions are not guarded; switching during one of them is untested.
- `model_bar.py`: "Save as scenario" hidden, and "Open scenario" made "Add as model" (decision 2). A format-8 project
  with scenario files in its model's folder says they can be added.
- `results_links.py`: the Compare list shows `model / run` for every run of every model, with "(outside the project
  folder: not portable)" for a run folder outside the project folder (decision 3).

**Tests.**

- `tests/plugin/test_project_index.py`, 6 of 6: the migration, the names, rename and delete, relative after a move,
  the newer format refused, the copy's path.
- Plugin suite: 784 passed (`logs/phase2_plugin.log`), `groups_qgis.py` on QGIS among them.
- Real dock, `dock_models.py`, QGIS 3.44.8, 42 of 42 (`logs/dock_models.txt`):
  - Bidah in a throwaway project folder:
    - One model named after its folder; the bar says "Its next run: folder ...\runs\2D, layer group "Wadi2D - 2D"",
      and the run lands there.
    - Duplicate "2D fine" gets its own folder `runs\2D fine` and its own group. Its 10 m run lands in it, and the first
      group holds only its own run.
    - His case: with model "2D fine" in the dock and Run's folder set to `runs\2D`, the group stays "Wadi2D - 2D fine".
    - Picking a model brings back its cell size and folder and expands its group.
    - New, Rename and Delete work, and the folders are untouched.
    - The Results page lists "2D / 2D" and "2D fine / 2D fine".
    - On saving, the readable copy lists both models with runs `./runs/2D` and `./runs/2D fine`. Cleared and read
      again, both models are back with the current one in the dock.
    - A format-8 project with a scenario file: one model named after its folder, the file offered, and Add as model
      gives two models.
  - **W106's four Block 2 models in one project index**, from `runs/{2D,Lumped,HybridLumped,Hybrid2D}/model.wadi2d.json`,
    read only, nothing run:
    - Each was added as a named model with its run, and picked in turn with its type and its folder.
    - Their runs are flagged outside the project folder.
    - Saved, cleared and read again, all four come back.
    - Nothing in W106 was written by this check. The script compared the top-level files of the four run folders
      before and after. Afterwards every file under the whole W106 folder was listed by its write time, read only: in
      and after the check's window (04:48:11 to 04:48:42) the only files written were under `runs\Hybrid2D_5` (its
      `progress.jsonl` and pixel rasters, 04:56 to 04:57). That is his own run, folder made at 04:21, before the
      check, in his open QGIS. No `-wal`, `-shm` or `.aux.xml` file under W106 bears a time in the window.
    - Words on the way: Lumped's document says "4b. Area reduction, grid.curve: no choice "Curve"". That is W106's
      own document of format 7 restored on this dock; it is not new to W111.

**Not done or not tested in phase 2.**

- The four W106 models were not run or mapped from the index. Their output folders are W106's run folders, so a run
  from them would write into W106, which this check must not do.
- Delete asks for no confirmation; it removes only the list entry and says so.
- Expanding a picked model's group does not collapse the others.
- W99's two save-and-reopen dock scripts (`dock_model_saved_a.py`/`_b.py`) could not be used as a regression. Part A
  stops at `StormSection.design_depth`, a widget W101 removed, so it is stale on the base too. Part B depends on part
  A's files.

**Full suite at the end** (`logs/full_suite.log`, 35 min, started before the last follow-up commit; the plugin suite
rerun after it, 789 passed, `logs/final_plugin.log`): **3,173 passed, 10 skipped, 4 failed. None of the four comes
from W111.**

- Three fail on the base commit `af8a936` too, run from its own tree: `test_hms_block2.py::test_nals`,
  `test_block2_replication.py::test_grid_depth_equals_every_depth_hms_logged[3]` and `::test_whole_basin_replicates...`.
  They read his live Block 2 HEC-HMS project, whose Basin 3 now logs 281 depths where the tests expect 97, so the
  project has changed since the tests were written. [Likely]
- `test_barriers.py::test_a_wall_sends_the_water_above_it_round_its_ends` ("WhiteboxTools filled no walled ground")
  failed under the load of the dock checks running beside the suite. Rerun alone on the branch, its file passes 10 of
  10. It passes on the base too.

**Every W111 dock check rerun at the final code (after the advisor's review; logs replaced):**

- Phase 1, `dock_portable_a.py` 14 of 14 and `dock_portable_b.py` 16 of 16. Both were updated for the index: part A
  reads the model from the index, and in part B the scenario file now joins as a model.
- `dock_models.py`, 43 of 43, now also checking that a migrated unnamed model's group follows its folder.
- `dock_models_moved.py`, 14 of 14 (`logs/dock_models_moved.txt`), new:
  - `Two models` was moved (the old path gone) and opened in a second QGIS. Both models are back, with both runs at the
    moved place and inside the project. "2D fine" comes up with its moved folder and DEM, and the engine draws its
    run: 12,979 wet pixels.
  - A dock filled before the project is saved holds absolute paths. Saved, its entry and readable copy say
    `./data/dem.tif`.
  - After Save As into a subfolder, both name the DEM absolute (now outside the new folder) and agree. The entry
    follows the project folder on Save As.
- `dock_package_a.py` 18 of 18 and `dock_package_b.py` 11 of 11.

## Phase 3, Package project: [PRESERVE-CHECK], what was built and tested (2026-11-24)

- **KEEP**: everything of phases 1 and 2. Package only adds a box and reads; Copy them in is the one action that
  changes the project, and only on the user's click.
- **CHANGE**: a "Package project" box in the Model section. It lists the runs of every model (checked, but a run
  outside the project folder unchecked), has a results.h5 tick (off) and the zip's path, defaulting to
  `<project's parent>/<project>.zip`, outside the folder.
  - Package refuses a project that is not saved, or that has changes not saved, because the zip takes the `.qgz` as it
    is on disk.
  - It lists the paths the models and the chosen runs' jobs name outside the project folder, then offers Copy them in
    or "Package without them".
  - Copy them in copies each path into `<project>/external/` with its side files (`.aux.xml`, a shapefile's parts).
    It then points the project's layers and the dock's file fields at the copies.
  - The zip is made in a QGIS background task into `<zip>.part`, renamed when done, so a stop leaves nothing.
  - In the zip: the `.qgz`, the readable copy, the inputs and model documents, and the chosen runs with their rasters.
  - Left out: `results.h5` unless ticked, checkpoints, `wadi2d_cache`, a run folder's own `cache`, runs not chosen, and
    the zip itself.
- **FILES**: new `package.py` (no Qt) and `package_links.py`; `model_bar.py` (the box) and `dock.py` (its links).
- After the advisor's review: every run folder under the project folder that no model lists (a migrated project lists
  none) is shown as "<path> (not in a model)" and is left out unless ticked, so a run nobody chose does not go in
  unseen. Package says the number of files and the size before it zips.

**Tests.**

- `tests/plugin/test_package.py`, 4 of 4: the contents, the tick, a stop leaving no zip, and the outside paths listed
  once and copied in with their side files. A taken name gets a number.
- Plugin suite: 788 passed (`logs/phase3_plugin.log`).
- Real dock, QGIS 3.44.8:
  - `dock_package_a.py`, 18 of 18 (`logs/dock_package_a.txt`):
    - A Bidah project whose outlets layer lies outside its folder.
    - Package refuses changes not saved, then names the outside outlets file. Copy them in puts it in `external/`, the
      layer names the copy, and the readable copy says `./external/outlets.geojson`.
    - The zips: 17.1 MB with results.h5, 14.5 MB without. Both hold the rasters, and neither holds a cache or a
      checkpoint.
  - The zip was unzipped elsewhere, and the original project folder and the outside folder were moved away.
  - `dock_package_b.py`, 11 of 11 (`logs/dock_package_b.txt`), in a second QGIS:
    - The unzipped `.qgz` opens with its model, its DEM, the copied outlets and its run, all at the unzipped place.
    - The engine draws the unzipped run on the pixel slider: 26,396 wet pixels.

**Not done, or for his decision.**

- Copy them in does not rewrite the files of runs made before it. Their `job.json` and `config.resolved.json` keep the
  outside path, and a remake of such a run's products on another PC would not find that input. The run's own maps and
  slider read only its folder and the DEM.
- Not tested: a project the size of Block 2 (a zip of tens of GB, with `results.h5` many times that), a stop pressed
  during packaging (there is no Stop button: QGIS's task bar cancels the task), and a path on a network share.
