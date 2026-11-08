# W47: the face section read at the level carried to the face (2026-11-08, `feature/centre-mesh`)

His go, after the W46 hunt ("ok, build"). Live: the kernels changed here are in the engine on this branch; the
numbers below are the first on them. Superseded by nothing yet.

## What W46 found

On Faydh's main stem the aligned strip under-attenuated a flood by 4 % over 14 km at 20 and 10 m alike against
squares converged to 0.2 %, because at the same steady discharge its water surface lay 0.20 m (20 m) and 0.08 m
(10 m) below the converged one and it held 9 and 4 % less water with the same storage tables. On a straight valley
squares and aligned cells shared that depression to the digit (2.5 % of the stored water at 20 m, 1.0 % at 10 m),
about half the bed's drop within a cell; on real channels the squares' staircase deepening hid it. [Likely] The
reading behind it: a face took its section at the upwind cell's level over the face's own invert, a level held half
a cell upstream of the face, so a cell conveying the right discharge through its downstream face stood too low along
its length.

## The change (`wadi2d/solver/cpu/kernels.py`, `gpu/kernels/faces.cu`, `poly/kernel.py`, `gpu/kernels/poly.cu`)

1. **The face section is read at the level carried to the face.** Where both sides of a face are wet (the downstream
   side over `e_wet`), the depth for the face table is the mean of the two cells' levels over the face invert; at a
   front, the downstream side dry, the upwind reading stays, so a dam-break front and a wetting sheet advance as
   before. The dry test on the upwind side, the thin-sheet section and the disconnected drive, the crest faces (a
   weir reads the upstream head), friction and the time step are unchanged.
2. **On polygons the advection flux reads the upwind cell's rate.** With the section at the mean level, the mean of
   the two cells' Perot rates left a standing wave of 20 % in the level along a uniform channel (the upwind depth had
   been damping it); the upwind cell's rate alone leaves none, and the polygon kernel then gives the tile kernel's
   depth to four digits on the same lattice. The lattice's own advection, upwinded already, is untouched.

Both CUDA twins carry the same statements in the same order.

## The test (`tests/solver/test_face_level.py`)

W3's channel at a slope of 1 % with 300 m3/s at 20 m, where the old reading is 0.1 m on a normal depth of 1.25 m:
the depth at the axis within 1.5 % of the normal depth on the tile kernel and on the polygon kernel laid over the
same lattice. Before the change both read 0.966 of the normal depth; after it both read 1.010.

## Results, all on the GPU unless said

**W3's channel** (`tests/solver/test_poly.py`, a 60 m bed at 0.2 % with 60 m3/s, three cells wide at 20 m, CPU; the
depth at the axis over the normal depth):

| | Tiles, before | Tiles, after | Polygons on the lattice, before | Polygons, after |
|---|---|---|---|---|
| 0 degrees | 0.986 | 1.007 | 0.986 | 1.007 |
| 45 degrees | 1.026 | **1.071** | 1.026 | **1.048** |

**The straight synthetic valley at steady state** (`W46 .../probe_wave/straight`, 300 m3/s ramped over an hour, 1 %,
a 40 m bed, normal depth 2.111 m): the water stored after the change is 770.1 (20 m squares), 770.1 (20 m centres,
the same cells), 771.2 (10 m) and 772.9 (5 m) thousand m3, equal to 0.4 %, where before it was 742.9, 754.1 and
762.1, falling 2.5 % and 1.0 % short at 20 and 10 m; the strip's depth on the axis is 2.111 m, the normal depth to
four digits. **On a resolved prismatic channel the change does what it was built to do.**

**Faydh's main stem, 4 to 20 km, the flash flood with no rain** (`reach_long` before, `W47/reach_long_after`; the
peak 18 km down against the 2 m squares):

| | Squares 20 m | Squares 10 m | Squares 5 m | Strip 10 m | Strip 20 m |
|---|---|---|---|---|---|
| Before | -5.0 % | -0.7 % | +0.2 % | +3.7 % | +4.2 % |
| After | -3.6 % | -0.5 % | -0.7 % | +2.7 % | **+0.6 %** |

**The same reach at a steady 300 m3/s**, the final surface read from the saved frames (`steady_surfaces.py`; the
maxima rasters carry the arrival transient and are not the steady surface, which is why the W46 reading of the
squares differs from this one), inside the 20 m strip's footprint against the 2 m squares:

| After the change | Squares 5 m | Squares 10 m | Squares 20 m | Strip 10 m | Strip 20 m |
|---|---|---|---|---|---|
| Surface, mean | +0.035 m | +0.054 m | +0.120 m | -0.060 m | -0.101 m |
| Water held | +1.7 % | +2.8 % | +6.5 % | -2.5 % | -4.0 % |

Before, by the balance's stored water in the whole reach: squares 5 m -0.7 %, 10 m -1.1 %, 20 m +1.0 %, strip 10 m
-4.2 %, strip 20 m -9.3 %. [Certain, measured] The strip's deficit halves; the coarse squares now stand above the
fine ones (the staircase's deepening of a one-cell channel, unmasked), and the lattice converges more slowly than
before (5 m and 2 m 1.7 % apart where they were 0.7 %).

**The Faydh race** (`race_after_fix.py`, the W45 and W46 race jobs rerun, the dam axis at 16 h):

| Run | Peak before | Peak after | Change |
|---|---|---|---|
| 20 m squares | 1,835.2 | 1,800.1 | -1.9 % |
| W45 ring corridors, 20 m | 1,879.9 | 1,837.1 | -2.3 % |
| Centres, 20 m | 1,987.0 | 1,966.3 | -1.0 % |
| 10 m squares | 1,871.3 | 1,833.9 | -2.0 % |
| Centres, 10 m | 1,918.8 | 1,896.8 | -1.1 % |
| 5 m squares | 1,887.1 | 1,854.2 | -1.7 % |

[Certain, measured] **The change does not close the race.** Every peak falls 1 to 2 %; the centre mesh at 20 m
stands +9.2 % over the 20 m squares (was +8.3 %) and +6.0 % over the 5 m squares (was +5.3 %), at 10 m +2.3 % (was
+1.7 %). The flood routed down the strip is now right at 20 m, and the rain-fed excess at the axis is untouched, so
the rain-fed delivery into the strip carries a mechanism the flood alone does not exercise and this change does not
reach. A second change tried on the way, the polygon's thin-sheet section as the cell volume over the face spacing
(the kernel comparison's inconsistency), moved the centre peak 0.3 % and was taken out.

**The test suite** (`pytest_full.log`, `pytest_poly_strips.log`): 22 of about 1,860 fail, in five groups, each a
place where the mean of the two levels is not the level at the face:

1. *Boundary faces.* The earthworks trapezoid at 0 degrees runs at 1.258, 1.359 and 1.539 m against a normal depth
   of 1.243 m at its three stations, deepening toward the outlet: at a boundary cell whose depth is reset or held,
   the mean reading halves the outflow face's section and a backwater climbs the channel. MacDonald's three
   profiles (dx 5 m) carry 11 % less discharge for the same reason, and the lined channel, the channel between dykes
   and the products tests downstream of these go with them. The boundary face must keep the upwind reading, which
   needs the face to know it is one.
2. *Crest faces.* The two overtopped-dyke tests: the crest's section is read at the mean where its cap reads the
   upstream head, so less than critical flow passes. A crest face must keep the upwind reading; not done here.
3. *Tile interfaces.* The four quad tests: between cells of two sizes the face is not midway between the centres,
   so the mean is not the level at the face; the carry must weight the two levels by their distances.
4. *Fronts.* Ritter's dam break on a dry bed reads twice the depth near the tip on both backends: the switch from
   the mean to the upwind reading at a downstream depth of `e_wet` is a step, and just behind the tip the mean halves
   the section. The carry must fade toward the upwind reading as the downstream side thins, as the thin-sheet limit
   already fades by the fourth power of the depth ratio.
5. *The staircase.* W3's channel at 45 degrees on squares, 7 % deep on tiles and 5 % on polygons over a 3 % rule: the
   old reading's depression had been cancelling half the staircase's own deepening; this one is real and was always
   in the stored water. The aligned cells have no staircase, which is their point.

## The full form (`410446c` and after, same branch)

His "Go": the carry made aware of what the first form was not. A face now reads the upwind level alone at a crest
(the cap reads the upstream head), against a boundary cell (a per-cell flag `bnd` in the state arrays, set with the
boundary cells and exchanged into the halos, so both kernels know one), and at a front, into which the carry fades
as the downstream depth over the face invert falls from `carry_fade_to` (0.5) to `carry_fade_from` (0.25) of the
upwind one (`Numerics`, through the record into both kernels' constants). Elsewhere the level is carried by where
the face stands between the two centres: a half on the lattice, a third of the way from the fine centre on a quad
interface (`tface`, from the interface's side), and on polygons each face's own fraction from its geometry
(`PolyMesh.tf`, since a relaxed band cell is not exactly bisected). Four kernels, both polygon backends, the level
and quad callers and the strips' hybrid carry it; the modules import and the GPU compiles.

**What it mended** (`pytest_quad_iface_weights.log`, `pytest_earthworks_products_full_form.log`,
`pytest_strips_full_form.log`): the earthworks channels run at normal depth again (the boundary flag), the planar
flow across quad interfaces and the mesh pixels' step (the interface weight), the two overtopped dykes (the crest
rule), the strips' whole suite. **What stays failing**, with the ladder's numbers on the old kernels beside, read
on a worktree of `feature/centre-mesh` with the same script (`ladder_before.json`, `ladder_after.json`):

| Analytic case | Old kernels | Full form | Limit |
|---|---|---|---|
| Ritter dam break, depth RMSE, m | 0.0085 | 0.0117 | 0.01 |
| MacDonald subcritical, depth RMSE, m | 0.0100 | 0.0206 | 0.015 |
| MacDonald supercritical, depth RMSE, m (discharge carried) | 0.0105 (1.000) | 0.0341 (0.986) | 0.012 |
| MacDonald jump, depth RMSE, m (discharge carried) | 0.0324 (1.000) | 0.0581 (0.959) | 0.05 |
| Quad dam break into coarse cells, against the uniform run | passed | 0.0223 | 0.02 |
| W6's 45-degree channel, 3 cells, depth error, % | 0.13 | 3.86 | 3 |
| W3's channel, tiles, 0 / 45 degrees, depth over normal | 0.986 / 1.025 | 1.007 / 1.069 | 3 % |
| W3's channel, polygons on the lattice, 0 / 45 degrees | 0.986 / 1.013 | 1.007 / 1.048 | 3 % |

[Certain, measured] **The carry is right where friction sets the depth and wrong where inertia does.** On W3's
aligned channel and the straight valley, friction-dominated uniform flow on coarse cells, it takes the depth from
1.4 % low to 0.7 % high and makes the stored water equal across cell sizes. On MacDonald's profiles it deepens the
body 1 to 9 % and, in the supercritical and jump cases, passes 1.4 and 4 % less discharge than the inlet imposes,
where the upwind reading matched them to 1 %: in rapidly varied flow the depth at a face is the upstream cell's, as
the characteristics say, and the mean pulls in the downstream cell. Ritter's rarefaction is the same story in time.
And W6's 45-degree staircase was not a cancelled error: the dry-face fix had made it right to 0.13 % with the
upwind reading, and the carry makes it 3.9 % deep, so on an oblique channel of squares the carry over-corrects as
well. The old reading is the consistent one for the scheme as built; its one fault is the friction-dominated uniform
flow on a slope, where it under-reads the stored water by half the bed's drop within a cell.

[Likely] The form that would hold both is regime-aware: carry the level into the friction's hydraulic radius alone
(the conveyance the face is read with) and keep the upwind depth for the transported section, the pressure and the
momentum, or fade the carry with the Froude number of the face. Neither is a day's work with the ladder as the gate;
it is a scheme study with its own W. The race does not depend on it: with the first form the Faydh gap did not
move, and the full form's rules (crest, boundary, interface, a front's fade) do not touch the strip's channel
faces, where the downstream depth stands at 0.75 to 0.9 of the upwind one and the carry is full.

## Where it stands

[Certain] On branch `feature/face-level`, off `feature/centre-mesh`, the full form built and gated: 8 of about
1,860 tests fail, all analytic cases of rapidly varied or oblique flow listed above, none by more than the table
shows; `feature/centre-mesh` keeps the old kernels and passes. Not shippable as it stands, for the reason above,
and the Faydh race is not its to close. His call: a regime-aware carry as a study of its own, or the branch
shelved and the 3 % rule read against the converged peak at 10 m, where both constructions already pass.
