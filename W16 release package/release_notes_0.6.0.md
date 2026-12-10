Wadi2D 0.6.0. Install: unzip `Wadi2D-0.6.0-windows.zip`, close QGIS, double-click `install_wadi2d.bat`, as for 0.5.0. A new install over 0.5.0 replaces the plugin and updates the engine in place.

## New since 0.5.0

**Complete upstream only adds.**
- Complete upstream now adds every catchment that drains into your outline and never cuts your drawn edge. The downstream edge you drew stays where you drew it.
- **Trim to the catchments** is a separate button. It removes ground whose water reaches no way out: a kept edge, the sea, a boundary line, or a boundary line within 1,000 m past the drawn edge.
- Both actions say in words what they changed. A warning appears when the result is under half or over three times the area you drew.
- Ground with no terrain under it is called "outside the terrain", not "the sea".

**Maps seen from far out.**
- When zoomed out, QGIS draws reduced copies of each map. These copies are now wet only where enough of the block is wet. One wet pixel no longer makes a 128 m block wet.
- Seen whole, Block 2 now shows its wadis instead of pale blue from edge to edge. The light squares at middle zoom are gone.
- The full-resolution maps are unchanged, value for value.
- `wadi2d copies RUN` remakes the copies of a finished run without rerunning it.
- Speed and water level now load in colour, not QGIS's grey.

**The Mesh section rebuilt.**
- **A Mesh lines table** with any number of line layers and a row per line. Each line can have its own aligned cells: a cell size, a number of rows, and a priority.
- **A line you draw wins the shared cells over the automatic streams by default.** The priority column sets any line's order: a priority under a stream's drainage area (km²) gives way to that stream. Enforce puts a line before everything but crests and walls. Among automatic streams, the main stem wins.
- **Refinement polygons**, each with its own cell size.
- A line's cell too small for the solver is refused in words. A line finer than the squares with one row is told to take two.
- **A progress bar under the button of each long action:** Suggest breaklines; Complete upstream, Trim and Align (one bar for the row); Generate basin; Build mesh. Each bar names its stage and fills with the percentage, and the button reads "working" until the action ends.

## Known limits

- **Hill streams draining under about 1 km² still draw patchy at close zoom.** They are finer than the cells. No drawing rule tried joins them, and neither do aligned cells along them. The likely cure is cells along the hill streams themselves, not built.
- The cell maps (one value per cell) have no reduced copies yet.
- A job the dock did not write opens without its Mesh lines (`strips.lines`).
- Aligned streams inside coarse quadtree hills: design only.
- Map numbers at full resolution are unchanged against 0.5.0. Only the zoomed-out view differs.
- Not tested on a PC other than the build PC.

## What was tested on this build

(Filled in after the tests.)
