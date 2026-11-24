# W113 layer tree like RAS Mapper (design note, live; nothing built)

His request of 2026-11-24: in a QGIS project that is already open, the plugin's layers go under one top group
"Wadi 2D Runs"; under it the model types in the dock's order (2D, Lumped, Hybrid Lumped, Hybrid 2D); under each model
the RAS Mapper pattern: Geometry (the model's elements: 2D flow area, boundary conditions, ...), Plans, Event
conditions, Results, Map Layers, Terrains. "Manage it logically and professionally to avoid confusion"; my ideas for
the best use; Fable 5.2 to supervise.

Revision 2: rewritten after Fable 5.2's review (section at the end). The first draft drew inputs over results and left
nine layer kinds with no place or two.

## Where it stands today [Certain, `plugin/wadi2d_qgis/layer_groups.py`]

```
Wadi2D - <model>              one group per model, named after the Run section's output folder (W68)
    Results - <run>           one per run folder, newest on top, drawn over the inputs
        Lines | Time slider | Lumped network, the HMS way | Model setup | Flood maps
        Pixel rasters, the numbers of record | Cell maps
    Inputs                    Terrain | Boundaries | Structures | Hydrology | Mesh
```

Each layer the plugin adds carries a slot; a rerun replaces only its own slot's layers; a layer the user moved or put
inside a group is never deleted. Several kinds land outside this pattern today: the live depth during a run, a line
drawn with no run, a layer re-added when a model is restored, a window drawn at the DEM pixel, the depth-area study's
groups. The group name follows the output folder, which put his 2D run under "Wadi2D - Hybrid2D" (2026-11-24).

## The tree (top to bottom is also the drawing order in QGIS)

```
Wadi 2D Runs
    2D - <model name>                 one group per model, always "type - name" from the project index (W111);
    Lumped - <model name>             models in the dock's type order, then by name
    Hybrid Lumped - <model name>
    Hybrid 2D - <model name>
        Results                       one group per run, newest on top
            <Run 3, 24 Nov 04:28, 20 m cells>
                Maps of record        Depth (max) | Water level (max) | Speed (max) | Hazard
                Time slider           the frames on the time slider
                Lines drawn after the run
                Lumped network results    elements with their peaks, the hydrographs
                Hazard polygons and depth drawing    when made
                Windows at the terrain's pixel       when drawn
                Cell maps             one value per cell, closed
                As run                what this run used: domain, cell grid and aligned cells, boundary lines, design
                                      lines, inflows, settings (today's "Model setup")  [his "Plans", see decision 2]
            <Run 2 ...>               unticked: only the newest run of a model draws
            Live                      the depth while a run goes, removed when it ends
        Event conditions              rain (Preview rain's storm map, gridded rain), rain gauges, flow and level gauges,
                                      initial conditions (initial water polygons, dam start levels); inflow tables are
                                      tables, not layers, and show in the dock
        Geometry                      what the user edits, before any run
            2D flow area              domain (and the domain made from an outline), mesh preview, Mesh lines,
                                      refinement polygons, suggested breaklines and thalwegs
            Boundary conditions       boundary lines (flow, stage, normal depth, free)
            Structures                crest lines, spillways, dams, embankments and channels, breach
            Terrain modifications     the change and the modified ground (Preview terrain)
            Hydrologic elements       subbasins, reaches, junctions, reservoirs, basin points and their snapped lines,
                                      last points
            Reference lines and points   design lines and points (results of record are read on them)
            Checks                    terrain pits and domain-edge checks before a run
    Map Layers                        shared: reference layers (imagery, survey, his shapefiles), at the bottom
    Terrains                          shared: the DEM(s), at the very bottom
```

- **Drawing order.** QGIS draws the tree from the bottom up, so the DEM is drawn first and each model's Results last:
  maps are never covered by subbasin fills, the mesh preview or the storm map. This is today's rule ("results drawn
  over the inputs") kept, and his list's order for Map Layers and Terrains (last) kept.
- **Visibility.** Only the newest run of each model is ticked; older runs stay, unticked, newest first. Picking a
  model in the dock (W111's Models bar) expands its group and collapses the others; collapsing does not hide, so a
  switch "show one model's results at a time" unticks the other models' Results groups. No mutually exclusive group
  is used (QGIS applies it to direct children only, so it cannot span models).
- **A group is made when it first gets a layer**, in its fixed place, so a Lumped model shows only Results, Event
  conditions and Geometry > Hydrologic elements, and a small 2D model no empty Structures.
- **His own layers are never moved without asking.** The DEM and his domain stay where he put them; an "Organise
  layers" action lists the layers the dock uses and, on his yes, moves the DEM into Terrains, his reference layers into
  Map Layers and his model layers into the model's Geometry and Event conditions. Until then Terrains and Map Layers
  hold only what the plugin adds or he moves there.
- **One place for each layer kind**, each marked by what it is:

| Layer kind (today's slot or caller) | Place | Is |
|---|---|---|
| maps of record, time slider, lines after the run, flood drawing, cell maps (`result_layers.py`) | Results > run | result |
| model setup: domain, cell grid, aligned cells, boundaries, inflows, design lines as run | Results > run > As run | as-run copy |
| lumped network with peaks (`network_layers.py`) | Results > run > Lumped network results | result |
| live depth (`live_layer.py`) | Results > Live | result, temporary |
| window at the DEM pixel (`window_links.py`) | Results > run > Windows | result |
| a line drawn with no run (`line_tool.py`) | Results > Lines drawn (model level) | result |
| depth-area study runs | Results > "Depth-area study - <name>" > run | result |
| storm map, gridded rain preview (`SLOT_RAIN`) | Event conditions | input |
| rain, flow and level gauges; initial water, dam start levels | Event conditions | input |
| mesh preview, suggested breaklines (`SLOT_MESH`, `SLOT_SUGGEST`), domain from outline (`SLOT_DOMAIN`) | Geometry > 2D flow area | input |
| boundary lines | Geometry > Boundary conditions | input |
| crest lines, spillways, shaped objects, breach | Geometry > Structures | input |
| terrain change, modified ground (`SLOT_TERRAIN`) | Geometry > Terrain modifications | input |
| generated basin, basin points, snapped lines (`SLOT_BASIN`, `SLOT_BASIN_POINTS`, `SLOT_SNAPPED`) | Geometry > Hydrologic elements | input |
| design lines and points | Geometry > Reference lines and points | input |
| terrain and edge checks (`SLOT_CHECKS`, `SLOT_EDGE`) | Geometry > Checks | check |
| a layer re-added when a model is restored (`widget_state.py`) | where the dock section using it belongs | input |

- **Words that collided are renamed**: "Flood maps" becomes "Hazard polygons and depth drawing" (beside his "Map
  Layers"); "Lines" becomes "Lines drawn after the run" (beside "Reference lines"); the record rasters sit in "Maps of
  record" with "(max)" in their names, apart from "Cell maps".
- **Runs and models are keyed to the project index** (W111), not to folder names: a run belongs to the model that ran
  it, and its title is a person's ("Run 3, 24 Nov 04:28, 20 m cells"), the folder in its tooltip.
- **Existing projects**: the old "Wadi2D - <model>" groups are moved once into the new tree, with a message; nothing
  is deleted.
- **Right-click** on a model group: "Open in the dock"; on a run: "Open results", "Compare with...".

## Where this departs from his list, and why

1. **Terrains and Map Layers once, at the bottom of "Wadi 2D Runs", not under each model.** Four models on one DEM
   would draw it four times and need four ticks to hide it; RAS Mapper keeps both at the project level [Likely, not
   re-read for this note]. A model's own terrain changes stay in its Geometry.
2. **Plans.** A Wadi2D run is a RAS plan computed. Kept as his separate "Plans" group, it repeats every run twice
   (once in Plans, once in Results) and draws the same domain three times (Geometry, Plans, Results); RAS Mapper, as
   far as known, keeps the as-run geometry inside each result and has no Plans node [Likely]. Recommended: fold it into
   each run as "As run". His call.
3. **Results above Geometry inside a model**, against his listed order, because the tree is the drawing order.
4. **No level for the type alone.** "2D > Faydh 10 m > Geometry > 2D flow area > layer" is six deep; "2D - Faydh 10 m
   > Geometry > 2D flow area > layer" is five, the depth of RAS Mapper's Geometries > geometry > feature.

## Order and blast radius

[BROAD]: `layer_groups.py` (pattern, names, slots), every caller in the table, the migration of old trees, and the
tests that read group names. Build after W111 merges (it gives models their names and runs their owners), on its own
branch, tested through the real dock on Bidah and on a copy of W106's project with its four models.

## For his decision

**Decided 2026-11-24, his "Yes, all five": the recommended answer to each of the five below.**

1. Terrains and Map Layers shared at the bottom (recommended), or repeated under each model.
2. Plans folded into each run as "As run" (recommended), or a separate Plans group per model.
3. Results above Geometry in each model (recommended, drawing order), or his listed order.
4. Groups always "type - name" (recommended), or a type group holding model groups.
5. The extras: only the newest run ticked; one model's results at a time (a switch); Organise layers; right-click
   actions. All, some, or none.

## Fable 5.2's review of revision 1 (2026-11-24, read-only) and what changed

- The draft drew inputs over results (Terrains, Map Layers and Geometry above Results); now Results are on top in each
  model and the shared groups at the bottom.
- Visibility had no mechanism; now: newest run ticked, a switch unticks other models, no exclusive groups.
- Nine layer kinds had no place (live depth, terrain and edge checks, domain from outline, snapped lines, windows,
  lines drawn with no run, restored layers, study groups) and seven had two; now the table gives each one place.
- "2D" for the first model and "2D - name" for the second was inconsistent and still guessed models from folder
  names; now always "type - name" from the project index.
- Plans as a second per-run group doubled the runs; now a decision, folding recommended.
- Colliding words ("Map Layers" and "Flood maps", "Reference lines" and "Result lines", "Depth" twice) renamed.
