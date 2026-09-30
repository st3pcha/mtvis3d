# ACTIVE_AREA

## Active Revision 2026-09-29 - 3D axes modes

Files: `mtvis/vtk_render.py`, `mtvis/callbacks/visualization_callbacks.py`,
`mtvis/layout/main_layout.py`, `mtvis/app.py` (labels).

Pipeline: `vtk-axes-mode` → `update_visualization` → `create_vtk_visualization(
axes_mode, native_axes_style, facing_axes_style)` → `_build_axes_representations`
(legacy/facing) or `_native_cube_axes_props` (native, on the surface rep).

Risky zones:
- Never let a render remove a dash_vtk representation: a removed one leaves
  its vtkCubeAxesActor on the camera, the next camera change throws in
  `getViewMatrix`, and Dash reverts the last UI change (looks like a frozen
  viewer and dead buttons). All scene output goes through `_scene_slots`
  (fixed slots, stable ids, placeholders, all PolyData cell arrays sent).
- Two scene frames: legacy mirrors east; facing/native/off swap east/north. Any new
  scene geometry (markers, profiles, overlays) must go through the same frame,
  and the camera must come from `compute_start_camera(north_east_down=...)`.
- Native line color and tick thinning rely on dash_vtk 0.0.9 internals via
  React fiber; a dash_vtk/React upgrade can silently disable them. The same
  holds for the HiDPI checkbox (override of the View's `onResize`).
  The PNG export button (clientside, `vtk-png-export-button`) reaches the
  View the same way and uses `openglRenderWindow.setSize/captureNextImage`.
- Facing text is oriented for the start camera only; the server has no camera
  feedback after manual rotation.

Open questions:
- Browser acceptance of all modes (default is now `facing`).

## Active Revision 2026-09-12 - Regular geographic relief exact-point sampling

Current state:
- Geographic Regular relief uses exact pointwise EPSG projection followed by
  direct scattered sampling on actual Regular cell centers. Adaptive cell means
  use exact projected point containment; elevation and water depth share one
  triangulation. Projected input and D-Hexa remain unchanged.
- The existing matplotlib dependency supplies triangulation because SciPy is
  installed locally but is not a declared production dependency. Outside-hull
  queries continue the nearest boundary edge linearly without NaNs.
- Silchar X/Y/earth geometry is identical at `223 x 98 x 48`. Exact-reference
  RMS improved `32.764 -> 3.455 m` in the core and `25.789 -> 0.833 m` at
  station cells; station-cell max improved `129.396 -> 3.057 m`.
- Silchar occupancy changed in 19674 columns and 38/40 station columns; air
  cells changed `498776 -> 467719`. All 40 station Z values changed (median
  `67.596 m`, max `110.404 m`) with identical horizontal cell assignment.
- Focused Regular/D-Hexa helper suites: `109 passed`; compile, UTF-8, and diff
  checks passed.

## Active Revision 2026-09-12 - D-Hexa performance audit and reuse

Current state:
- D-Hexa generation fingerprints exact `meshgen.inp`, `obs_site.dat`, optional
  `topo.xyz`, and bundled executable bytes. Matching last-successful geometry
  skips `makeDHexaMesh` and the repeat VTK cell-count read while rebuilding
  current observe/control/archive outputs.
- Cache is process-local, single-entry, locked, and backed by one managed
  `TemporaryDirectory`. Failed candidates do not replace the last successful
  state; successful misses replace and clean the previous state.
- D-Hexa ZIP uses measured deflate level 3; Regular keeps its prior default.
  Exact pointwise benchmark: 4.648 s / 23.023 MB at level 6 versus 1.914 s /
  26.349 MB at level 3.
- Controlled `/3` cold/warm: 20.269 s / 1.750 s, with 18.306 s executable time
  cold and zero warm. All geometry/export members were byte-identical, with
  251839 cells in both.
- Full pipeline, duplicate-work, executable, archive, invalidation, identity,
  and risk report: `docs/ai/DHEXA_PERFORMANCE_AUDIT.md`.

Remaining:
- Cold generation remains dominated by the serial bundled executable. Its
  source/build files are absent, so no rebuild, parallel algorithm, or mesh
  geometry/default change was attempted.

## Active Revision 2026-09-12 - D-Hexa shared land relief completed

Current state:
- D-Hexa generation uses the existing shared relief switch and parsed XYZ
  store. Geographic axes are reprojected once to the station/model EPSG and
  the existing station-origin alignment is reused before native FEMTIC
  serialization (`X=north`, `Y=east`, km, positive-down Z).
- Final parsed/decimated relief receives one SHA-256 fingerprint at import.
  Generated D-Hexa provenance now includes relief enabled/hash/source and the
  three D-Hexa IDW controls. Relief/IDW changes mark the previous generated
  mesh/archive stale; relief-off provenance ignores all relief parameters.
- Relief runs report separate topography preparation, makeDHexaMesh,
  postprocessing, and archive timings.
- Bundled executable synthetic OFF/ON validation kept 64 cells and identical
  connectivity/horizontal node coordinates; ON moved surface Z upward with
  the correct positive-down sign and preserved north/east orientation.
- Relief-off `/3` production inputs remain byte-identical to the retained
  baseline: `meshgen.inp` SHA-256 `a95dfd7e...b712` and `obs_site.dat`
  SHA-256 `a6b61366...9039`; `TOPO` is absent. Observe/control serializers and
  the automatic plan/cuboids were not changed.

Validation:
- Focused D-Hexa/FEMTIC/parser/callback checks: `18 passed`.
- UTF-8 scan: `29` files, no issues.

Remaining:
- D-Hexa bathymetry/ocean material handling remains intentionally separate;
  the current supported path rejects negative elevations before execution.
- No real relief input exists in this repository, so the requested real-data
  D-Hexa run is pending.
- Planned vertical slices have no existing shared relief-surface trace to
  reuse; the shared map relief raster remains unchanged.

## Active Revision 2026-09-12 - D-Hexa background policy selected

Current state:
- The automatic D-Hexa core/background target is now the characteristic
  station spacing divided by `3`. This is an internal D-Hexa engineering
  default, not a FEMTIC requirement or a Regular-style user control.
- Production-relevant `global + automatic obs_site`, topography-off runs were
  completed for the three unique new Silchar plans `/4`, `/3`, and `/2`.
  The existing post-Z-center `/5` combined result remains the baseline.
- Total/earth/air results are `/5 383536/303644/79892`, `/4
  301509/239874/61635`, `/3 251839/199487/52352`, and `/2
  172909/138485/34424`.
- Actual nearest-neighbour path coverage favors `/3` as the coarsest balanced
  candidate: all representative paths retain at least six surface cells;
  `/2` drops the closest representative pair to four cells despite its larger
  obs-site zone.
- `/3` was selected because representative paths retain at least six actual
  surface cells while total cells are `34.34%` below `/5`; `/2` dropped the
  shortest representative path to four cells. Full report and retained
  per-ratio inputs/VTKs are in `tmp/diagnostics/dhexa_ratio_sensitivity/`.
- The earlier `/5` baseline VTK was not retained, so its actual path-cell
  counts were not fabricated or replaced with an analytical proxy.

## Active Revision 2026-09-11 - Automatic global CUBOID Z-center

Current state:
- The current 40-EDI Silchar callback plan was regenerated from raw periods
  `0.06309148264984227..6309.148264984227 s`: `10 x 10 x 44` earth cells,
  eight global cuboids, station spacing `4.851922810 km`, and rough earth
  estimate `47408`.
- The planner's previous `c = 2 * refinement_depth` at common `Z=0` meant that
  `c/2` was the intended earth bottom and the same thickness was mirrored into
  air. Automatic plans now use `Z = min(intended_bottom / 2)` and
  `c = 2 * (intended_bottom - Z)`. Every old earth bottom, surface inclusion,
  horizontal geometry, `lh`, and subdivision level is preserved.
- Manual global center/c and custom obs-site settings remain literal. The
  estimator, `station_spacing / 5`, and final finest-target policy were not
  changed.

Controlled executable evidence (flat/no topography, same serialized inputs):
- Current global: `406948` total, `292052` earth, `114896` air; candidate:
  `349384 / 287900 / 61484` (`-14.15%` total, `-46.49%` air).
- Current global+obs: `432532 / 307796 / 124736`; candidate:
  `383536 / 303644 / 79892` (`-11.33%` total, `-35.95%` air).
- Minimum horizontal edges stayed `0.892690429688 km` global and
  `0.446298828125 km` with obs. Actual refinement reached every previous
  intended earth bottom; all global/obs horizontal levels were unchanged.
- Exact serialized inputs and full metrics are in
  `tmp/diagnostics/current_dhexa_z_center/`.

Validation:
- Focused planner tests: `18 passed`; changed files compile; diff check passed.

Remaining:
- The unchanged rough estimate `47408` still materially underestimates the new
  same-provenance actual global earth count `287900`.
- Do not continue automatically into estimator work or final finest-target
  policy.

## Active Revision 2026-09-11 - D-Hexa estimator/provenance contract

Current state:
- A fresh 40-EDI Silchar production callback chain with raw periods
  `0.06309148264984227..6309.148264984227 s`, rho `100 Ohm m`, and depth
  factor `4` produces an automatic `10 x 10 x 44` earth plan with eight global
  cuboids and a rough estimate of `47408` earth cells.
- The rough estimate is global-CUBOIDS-only and excludes air, obs-site
  refinement, node-expanded membership, and 2:1 balancing. The UI no longer
  presents it as a total or computes savings against a total Regular grid.
- Generated counts are total element counts. They retain the complete active
  plan, normalized obs enabled/template state, and the same-generation
  equivalent Regular total. A changed plan or obs state marks the old result
  as previous/stale and suppresses its percentage comparison.
- The saved post-lh actuals (`411042` global-only / `436368` global+obs) belong
  to the older serialized `15 x 11 x 33` earth plan, not the current raw-period
  UI plan. Its exact-input earth estimate is reproducibly `444879`; the older
  displayed `366687` is not reproducible from that serialized input.
- Same-plan old-baseline comparison: `444879` estimated earth cells versus
  `289506` actual earth cells, an overestimate of `155373` (`53.7%`). The
  estimator was not expanded into a makeDHexaMesh simulation.

Validation:
- Focused planner/callback-state tests: `27 passed`.
- Changed modules compile; UTF-8 scan passed.

Remaining:
- The current `47408` live-plan estimate has no same-provenance generated
  actual yet. Regenerate before judging its accuracy.
- Do not continue into Z-center or finest-target policy changes.

## Active Revision 2026-09-11 - Serializer-safe automatic D-Hexa lh

Current state:
- Automatic global and obs-site `lh` values are now thresholds strictly inside
  the serialized dyadic child/parent interval. Desired actual edge hierarchy,
  cuboid/obs geometry, and physical targets are unchanged.
- Manual global CUBOIDS and Custom obs-site keep literal user `lh` values.
- Controlled production results are `411042` global-only cells and `436368`
  global+obs cells, versus the `721600` equivalent Regular FEMTIC baseline.

Remaining:
- Do not continue automatically into Z-center/air refinement, estimator or
  provenance changes, or final finest-target policy tuning.


## Active Revision 2026-09-11 - Regular / D-Hexa state separation

Current state:
- Commit `027ce8f` is the confirmed pre-D-Hexa Regular behavior boundary.
- Stations/data, local origin, relief, initial resistivity, and data-export
  settings are shared. Regular geometry, preview, FEMTIC controls, and download
  remain Regular-owned.
- D-Hexa now owns an independent recommendation seed, automatic/manual plan,
  obs-site template, FEMTIC controls, download, and generation status. Its seed
  uses stations plus shared origin and does not consume Regular cells-between,
  depth-factor, or preview state.
- The active tab selects presentation only. Regular renders the Regular model
  without D-Hexa overlays; D-Hexa renders its planned initial grid plus the
  selected cuboid/obs-site overlays. Cross-strategy store updates are ignored by
  the inactive preview.
- Regular FEMTIC generation follows the `027ce8f` control/model/air-layer path;
  D-Hexa validation and generation no longer disable or replace the Regular
  button/output.

Validation:
- Import and changed-module compilation passed.
- Focused architecture/preview tests: `17 passed`.
- Expanded layout, preview, planner, FEMTIC, helper, and runtime tests:
  `95 passed`.

## Active Revision 2026-09-10 - Recommendation-driven editable D-Hexa

Current state:
- Automatic global CUBOIDS derive from the shared Regular recommendation.
  Manual rows/center/rotation persist across recommendation changes and are
  re-evaluated against the new initial mesh; Copy Automatic is explicit.
- Independent obs-site refinement supports disabled `0/0`, Automatic, and a
  persistent Custom shared template. Generation serializes the current active
  global plan and the exact selected observation-station subset with local
  FEMTIC X=north/Y=east km and flat Z=0.
- Map/slices show explicit Regular or Planned D-Hexa overlays. Generated D-Hexa
  is not claimed because temporary `MeshData.vtk` output is not retained.

Controlled evidence:
- Silchar default (`cells-between=5`): Regular earth `905784`; rough global
  estimate `47408`; actual global-only `891622`; actual global+automatic-obs
  `964882`. The 40-site template added one actual local level (`0.470 ->
  0.235 km`) and `73260` cells.
- Synthetic flat `7 x 7 x 2` initial mesh with exact `H=8 km` confirms the
  strict dyadic rule: equality stops subdivision, while any `lh` just below a
  threshold selects the next level. Global CUBOID, equivalent obs-site CUBOID,
  and both together produced the same localized mesh. Direct-only emulation
  matched all counts, so 2:1 balancing did not add cells in this control.
- The earlier one-level Silchar result is consistent with exact-threshold
  floating-point sensitivity: independently serialized coordinates can yield
  an edge infinitesimally greater than the serialized `lh`. A non-decimal
  synthetic equality probe reproduced mixed extra subdivision; a positive
  `1e-9 km` probe offset removed it. This is not a different physical `lh` rule.
- The estimator is a rough direct-refinement estimate, not an actual predictor;
  makeDHexaMesh node membership and 2:1 balancing dominate the difference.
  The cells-between=7 estimate exceeding Regular is surfaced as a warning and
  was not tuned away.

Validation:
- Focused D-Hexa/state tests: `76 passed`; full suite: `311 passed`.
- Compile/import, UTF-8 scan, and diff check passed.
- Threshold follow-up: bundled binary sweep completed; focused
  planner/export/callback/layout tests `40 passed`; compile, UTF-8, and diff
  checks passed.

Remaining:
- Manual visual acceptance of the editor and overlays.
- Generated VTK preview/output retention is a separate future change.
- Automatic thresholds still sit exactly on dyadic boundaries. Do not add an
  arbitrary compensation factor; if exact-boundary sensitivity becomes a
  practical issue, choose a serializer-aware value strictly inside the proven
  interval for the same desired dyadic level.

## Active Revision 2026-08-27 - Stable 3D station anchors

Current task:
- Keep every 3D station marker at one model-space anchor when profile, core,
  manual-cell, air, or resistivity display clipping changes the visible model.
- Preserve the accepted behavior where markers over removed geometry remain
  visible at their original positions.

Minimal scope:
- `mtvis/vtk_render.py`
- `tests/test_vtk_render.py`

Pipeline decisions:
1. Marker X/Y continue to come from the loaded station dataset.
2. Marker Z is projected against the original loaded model, not the current
   display surface.
3. Rectilinear models use the exact first non-air Z edge with no inward lift.
4. DHEXA/tetra use one cached air-filtered original surface; display clipping
   and style changes do not alter that projection surface.
5. This revision changes only 3D visualization and does not change exported
   ModEM `.dat` station elevations or 2D section-marker placement.

Implemented / validated:
- Focused renderer suite: `37 passed`; compile and encoding checks passed.

Risky zones / open question:
- Original unstructured surface caching must be invalidated when the loaded
  model object changes; runtime configuration now clears the one-entry cache.
- Real browser acceptance remains for ModEM, DHEXA, and tetra with profile
  clipping toggled, including markers whose supporting cells are removed.

## Active Revision 2026-08-27 - Import-time horizontal axis convention

Current task:
- Support two horizontal coordinate conventions for visualization imports:
  file `X=northing, Y=easting` (existing default) and file
  `X=easting, Y=northing`.
- Normalize both variants to the unchanged internal contract
  `x=easting, y=northing` at import time.

Minimal scope:
- `mtvis/layout/main_layout.py`
- `mtvis/callbacks/visualization_callbacks.py`
- `mtvis/io_parsers.py`
- `mtvis/femtic_vtk_loader.py`
- `mtvis/femtic_obs_loader.py`
- focused tests for those import paths

Pipeline decisions:
1. The axis selector is callback `State`, not `Input`; changing it does not
   redraw or mutate already-loaded data.
2. The selected convention applies only to the next grid/model/observed-data
   import, including path-based loading.
3. No selector lock, runtime convention state, or dynamic axis conversion is
   added.
4. FEMTIC result CSV remains unchanged because its station coordinates are
   merged from observed data.

Risky zones / open question:
- Grid scalar ordering must stay aligned with swapped horizontal dimensions.
- Existing ModEM/FEMTIC default behavior must remain unchanged.
- Verify one real non-default `.rho/.ws` producer if its scalar traversal
  differs from the assumed row-major X/Y convention.

## Active Revision 2026-08-27 - Partial tetrahedral FEMTIC visualization

Current task:
- Add partial loading support for tetrahedral FEMTIC VTK meshes, limited at
  first to 3D model viewing and existing 2D slice workflows.
- Match the accepted hexahedral integration where topology allows, without
  generalizing export, logical-grid controls, or analysis paths prematurely.
- Implementation is authorized with strict topology dispatch: existing
  rectilinear and DHEXA behavior must remain unchanged.

Confirmed target input:
- `B:\Work\GEMRC\Projects\SUNG-AMT-3D-inputs_ver1\FEMTIC\ver1_tetr\res_conv0.1\result_0_iter12.vtk`
- The chat renderer escaped underscores in the originally displayed path; they
  are parts of directory/file names, not additional path separators.
- The first tetrahedral 2D view must preserve the current profile semantics:
  use values from cells on both sides of the local profile direction and
  average them, rather than treating a cell touched by the center line as the
  only representative value.

Real-file diagnosis:
- Legacy ASCII VTK 2.0 `UNSTRUCTURED_GRID`, 116 MB, 218154 points, and 1338378
  homogeneous linear tetrahedra (`CELL_TYPES = 10`).
- Resistivity is the expected cell array `Resistivity[Ohm-m]`; auxiliary cell
  arrays include `blockIDs` and sensitivity fields.
- The mesh has 202582 unique node Z coordinates, so a DHEXA-style vertical
  layer reconstruction is not applicable.
- `blockIDs` groups have identical resistivity internally but highly variable
  tetra counts; they are inversion-parameter groups, not a uniform six-tetra
  reconstruction of hexahedral cells.
- Native VTK load took about 8.45 s. Full outer-surface extraction took about
  0.94 s and produced 812 triangles.
- Removing the 362336 air tetrahedra left 976042 earth cells; extraction took
  about 0.18 s and their visible surface took about 2.20 s to build, producing
  18762 triangles. The existing generic 3D surface path is therefore suitable.
- One combined PyVista/VTK probe of 97042 left/right profile-depth points took
  about 8.0 s and returned valid cell arrays for every sampled point in the
  diagnostic plane, comparable to the accepted real DHEXA heatmap runtime.

Confirmed minimal scope after diagnosis:
- `mtvis/femtic_vtk_loader.py`
- `mtvis/sections_plotting.py`
- `tests/test_femtic_vtk_loader.py`
- `tests/test_sections_plotting.py`

Read-only compatibility boundaries unless focused validation proves otherwise:
- `mtvis/vtk_render.py`
- `mtvis/app_runtime.py`
- `mtvis/callbacks/visualization_callbacks.py`

Candidate pipeline:
1. Detect and parse tetrahedral VTK cells without changing the ModEM or DHEXA
   import paths.
2. Preserve tetra connectivity plus cell resistivity in the existing
   `vtkUnstructuredGrid` runtime representation.
3. Reuse the current unstructured 3D surface/filter/color pipeline where its
   assumptions are topology-independent.
4. Add a tetra-specific 2D sampling branch that batch-probes physical points on
   both sides of each profile/depth sample, then applies the existing linear
   left/right averaging contract; keep the accepted DHEXA path unchanged.
5. Keep logical core-cell controls and tensor-grid metadata disabled when they
   cannot be proven for a tetrahedral mesh.

Confirmed implementation decisions:
- Dispatch the new loader/section behavior only for homogeneous
  `VTK_TETRA = 10`; preserve existing rectilinear and DHEXA branches.
- Use one batch probe for physical left/right points with offset equal to half
  the heatmap raster step.
- Keep the current linear-resistivity average before `log10` conversion.
- Keep the regular Plotly heatmap and cap its pixel count at approximately
  100000; exact tetrahedral intersection polygons remain out of scope.
- Add no corridor-width control in the first stage.

Implementation checkpoint 2026-08-27:
- `mtvis/femtic_vtk_loader.py` accepts homogeneous linear tetrahedral
  `CELL_TYPES = 10`, preserves connectivity/auxiliary arrays, applies the
  existing FEMTIC X/Y swap and unit conversion, and normalizes cell
  `Resistivity[Ohm-m]` to `resistivity`.
- Existing homogeneous hexahedral parsing and rectilinear/DHEXA dispatch remain
  unchanged; unsupported or mixed cell types fail explicitly.
- `mtvis/sections_plotting.py` dispatches only homogeneous tetra grids to one
  batched physical left/right probe, averages valid linear resistivities, and
  uses the existing regular Plotly heatmap presentation.
- Tetra raster spacing uses a robust sampled cell-size estimate and scales up
  only when needed to keep the heatmap near the 100000-pixel cap.
- Existing DHEXA and rectilinear section branches remain behaviorally
  unchanged. Non-hexa logical clipping/core detection already fails closed for
  tetra grids, so no callback or renderer change was needed.

Validation:
- Modified modules compile.
- Focused loader/sections suite: `33 passed`.
- Real target loader/slice smoke: `vtkUnstructuredGrid`, 1338378 cells,
  `VTK_TETRA = 10`; a `10 x 101` profile-depth raster produced 1010 finite
  pixels.
- `python tools/scan_text_encoding.py --root mtvis` passed; focused
  `git diff --check` reported only the existing Windows LF/CRLF warning.

Relief-aware section diagnosis 2026-08-27:
- New question: profile heatmaps currently use a zero-based depth axis and may
  omit earth cells whose relief surface is above internal Z=0.
- Implementation is authorized for tetra and DHEXA only; the rectilinear
  ModEM branch must remain completely unchanged.
- Minimal scope remains `mtvis/sections_plotting.py`, with
  `mtvis/vtk_render.py` and loaded relief metadata as read-only references.
- Preserve existing flat-model behavior and the accepted left/right averaging
  semantics while deciding whether heatmap Y should represent absolute model Z
  or depth below a local relief surface.

Confirmed current behavior:
- The shared rectilinear/DHEXA depth helper finds the Z edge nearest zero,
  discards preceding negative-Z cells, and rebuilds the displayed depth axis
  from zero. ModEM applies its air mask only after this truncation.
- The tetra branch independently creates depth edges from `0` to `max_depth`
  and probes those positive-down Z values.
- Consequently, all three branches can omit valid earth cells above internal
  Z=0; hiding air does not recover those cells.
- Existing 3D station projection already has both required surface providers:
  first non-air rectilinear layer and first vertical-ray hit on an air-filtered
  unstructured surface.

Candidate staged solution:
1. Leave the ModEM/rectilinear branch completely unchanged.
2. Add no display mode, selector, or new control. DHEXA and tetra sections keep
   the existing internal positive-down Z/depth convention.
3. For DHEXA and tetra only, extend the displayed/sampled top above Z=0 far
   enough to include real non-air cells intersecting the profile. Keep
   `max_depth` as the positive-down bottom limit relative to Z=0.
4. Preserve current DHEXA logical-layer candidate selection and left/right
   averaging. Use DHEXA-specific vertical indexing instead of changing the
   shared rectilinear depth helper; trim only leading rows that contain no
   valid profile cells.
5. For tetra, start the existing physical left/right batch probe at the upper
   non-air earth bound and continue to `max_depth`; trim leading all-NaN rows.
6. Flat DHEXA/tetra models must retain their current zero-based result.

Confirmed relief implementation inputs and marker decision:
- Tetra real target remains
  `B:\Work\GEMRC\Projects\SUNG-AMT-3D-inputs_ver1\FEMTIC\ver1_tetr\res_conv0.1\result_0_iter12.vtk`.
- DHEXA real target is
  `B:\Work\GEMRC\Projects\Silchar_3D_DHexa\ver1\res\result_0_iter13.vtk`.
- Station markers are projected onto the local upper earth edge of the
  displayed raster in every 2D-section branch. No separate marker UI or extra
  VTK surface query is used.

Relief implementation checkpoint 2026-08-27:
- Only `mtvis/sections_plotting.py` and focused section tests changed. The
  ModEM/rectilinear branch and its shared zero-based helper were not modified.
- Tetra sampling now spans from the upper non-air earth bound to `max_depth`,
  retains the existing left/right batch probe, and trims leading rows with no
  valid profile samples.
- DHEXA keeps its existing logical layers, nine-neighbor candidate locator,
  and left/right averaging, but selects original internal-Z layers from the
  upper non-air earth bound to the layer enclosing `max_depth`.
- Both branches keep flat-model behavior and place all station markers at the
  upper edge of the first populated row.

Earlier relief validation before local marker projection:
- Modified module compilation passed; focused section suite: `30 passed`.
- Real SUNG tetra smoke: raster `17 x 101`, 1649 finite pixels, first center
  `Z=-1.2171 km`, common marker row `Z=-1.3146 km`.
- Real Silchar DHEXA smoke: raster `31 x 2041`, 63271 finite pixels, first
  center `Z=-2.5815 km`, common marker row `Z=-3.3815 km`; the lower bound
  retained the established enclosing-layer behavior near `max_depth=2 km`.
- Encoding scan passed. Focused diff check reported only existing Windows
  LF/CRLF warnings.

Local marker projection checkpoint 2026-08-27:
- One shared helper maps every station distance to the nearest raster column
  containing earth (`rho < AIR_RESISTIVITY_MIN`) and uses the upper edge of its
  first earth row. Visible air is ignored as a marker surface.
- Applied to the shared tetra/DHEXA figure builder and the existing
  ModEM/rectilinear figure; horizontal picket/surface lines were removed.
- Real Silchar DHEXA: 40 markers follow five local raster-surface levels over a
  `1.213 km` Z span.
- Focused section suite: `33 passed`; compilation and encoding scan passed.

2D viewport and edge-marker implementation 2026-08-27:
- User acceptance: real DHEXA and tetra markers follow the surface, but zooming
  can leave white regions below or beside the heatmap until repeated reset or
  equal-axis toggling. A real ModEM section additionally loses the outermost
  profile markers and initially shows a small white strip below the raster.
- The common correction is implemented and focused validation passes.
- Minimal scope: shared profile-marker placement, Plotly heatmap X/Y geometry,
  and initial/relayout axis constraints in `mtvis/sections_plotting.py`, plus
  focused section tests. Sampling, model loaders, and topography generation are
  out of scope.
- Confirmed manual-profile reproduction: ModEM marker X values `[0, 1, 2]`
  were rendered with axis range `[0.375, 2.0]`; the first marker is outside and
  the last is exactly on the boundary because the rectilinear branch replaces
  valid cell edges with centres and intersects rather than unions station
  extents.
- Confirmed geometry mismatch: nonuniform ModEM depth edges are used for the
  axis range while Heatmap receives only centres. Plotly supports `M+1/N+1`
  X/Y arrays as exact cell edges, so the initial bottom strip can be corrected
  without approximation.
- Equal-axis `constrain="domain"` necessarily leaves unused figure domain when
  data and container aspect ratios differ; removing every such margin would
  require relaxing equal scale, cropping data, or dynamically matching the
  graph aspect ratio.
- Rebuilding figures without a geometry-scoped `uirevision` can reset or
  perturb interactive zoom; `scaleanchor` also intentionally couples zoom on
  both axes.
- Implemented common algorithms: station-surface lookup, marker trace styling,
  marker-aware X extent, and initial axis-range construction. Branches provide
  only their raster data and exact cell edges.
- Every profile Heatmap receives exact X/Y edges. The shared X range is the
  union of valid raster and finite station extents, so manual ModEM endpoint
  markers remain visible.
- Geometry-scoped `uirevision` stays stable for color-only changes and changes
  with raster geometry or equal-axis mode. `constrain="domain"` remains for
  geometrically correct equal scale; its outside-domain margin is expected.
- Focused section suite: `33 passed`; compilation and encoding scan passed.
- Runtime root cause was subsequently reproduced on Plotly.js `3.1.0`:
  `Plotly.react` retained the old constraint-expanded Y range after a depth
  geometry change even with explicit new ranges and changed `uirevision`.
- The callback now keys its Graph wrapper by geometry-scoped `uirevision`.
  Depth/geometry/equal-scale changes therefore mount a clean Graph; color-only
  changes retain the Graph and interactive zoom.
- Synthetic Dash browser smoke confirmed `50 -> 10` remount, full X range,
  compressed Y domain, no color-only remount, and a `45 px` top margin.
- User accepted the corrected shared behavior. The depth-change, equal-scale
  viewport, white-strip, and modebar-overlap fix applies to ModEM, DHEXA, and
  tetra; the real ModEM workflow was the final control scenario. The item is
  closed.

Post-implementation section diagnostic 2026-08-27:
- User reports that the Silchar DHEXA relief appears flat in the 2D heatmap and
  that the SUNG tetra heatmap is very slow; changing color limits can stall the
  application without a warning.
- Corrected pipeline was confirmed and implemented in `sections_plotting.py`;
  no callback/layout change was needed.
- Minimal scope: `mtvis/sections_plotting.py` and the existing 2D heatmap
  callback in `mtvis/callbacks/analysis_callbacks.py`; real Silchar/SUNG inputs
  are read-only acceptance references. ModEM remains out of scope.

Confirmed diagnosis:
- DHEXA rows still use one representative Z value per logical layer. Relief
  deformation inside a layer is therefore flattened onto one Heatmap row. A
  read-only Silchar check along the 40-point automatic station profile found a
  first-visible-surface Z span of about `1.19 km`, so the flat-looking section
  is not explained by flat source geometry alone.
- The heatmap callback has color limits, colorscale stops/name, inversion, and
  equal-axis mode as direct inputs to the same full build. Every style-only
  edit therefore repeats tetra cell-size analysis, earth-bound extraction, and
  the expensive left/right VTK probe.
- The tetra probe can contain about twice the capped `100000` raster pixels
  because both sides of the profile are sampled. Multiple queued color edits
  can serialize several such probes and make the local Dash process appear
  frozen without a progress indication.

Candidate corrections to evaluate:
1. Verify the physical Silchar surface along the actual station/profile path
   before changing DHEXA rendering.
2. User confirmed moving DHEXA to the same physical-Z left/right sampling
   semantics as tetra. One physical algorithm should naturally render both
   deformed and flat DHEXA; a separate relief/non-relief mode is not required.
3. Do not add a loading indicator yet.
4. User confirmed a reusable dataset locator and a one-entry server-side raster
   cache, with style-only inputs excluded from the raster key. Do not add
   profile-corridor source filtering and do not reduce raster resolution.
5. Do not introduce exact per-cell polygon section rendering unless regular
   physical sampling proves insufficient; it is a materially larger rendering
   pipeline and complicates left/right averaging.

Physical unstructured section checkpoint 2026-08-27:
- Tetra and DHEXA now share one physical-Z raster sampler with the established
  left/right linear-resistivity average. A flat DHEXA naturally remains flat;
  there is no relief mode or separate flat-grid branch.
- Removed the misleading horizontal surface line from unstructured heatmaps.
  User confirmed projecting every marker onto the local displayed surface for
  all 2D-section branches, including ModEM/rectilinear, DHEXA, and tetra. Do
  not restore a common picket line and do not change branch sampling semantics.
- `vtkCellTreeLocator` is used as the VTK resampling locator prototype. On the
  real SUNG tetra acceptance it produced the same `63 x 153` raster in `1.33 s`
  versus about `54 s` with `vtkStaticCellLocator`.
- A locked one-entry server-side raster cache is keyed by dataset geometry and
  resistivity mtimes, resolved profile geometry/type, sample distance, depth,
  and air filtering. Color range, colorscale, inversion, and equal-axis mode
  are excluded; changing those inputs rebuilds only the Plotly figure.
- Real SUNG tetra: 8779 finite pixels, eight sampled surface levels spanning
  `0.364 km`; style-only rebuild `0.020 s`, identical raster values.
- Real Silchar DHEXA: raster `12 x 1181`, 9224 finite pixels, six sampled
  surface levels spanning `1.516 km`; first build `0.469 s`, style-only rebuild
  `0.033 s`, identical raster values.
- Focused section suite: `31 passed`; compilation and encoding scan passed.
- Deliberately not implemented: profile-corridor filtering, resolution
  reduction, loading indicator, or polygonal cell-section rendering. ModEM
  remains unchanged except for the now-confirmed local station-marker
  projection in its existing 2D-section figure.

Relief-section risky zones:
- A profile crosses a spatially varying surface, so one global vertical offset
  cannot represent local depth below relief.
- Tetra meshes have no shared vertical layers; DHEXA has dynamic layer
  geometry; rectilinear ModEM stores relief through air/earth cell masks on
  fixed Z edges.
- Removing air after sampling is not equivalent to moving each profile column
  to its local earth surface.
- Local-depth coordinates can warp cells vertically and make equal-axis-scale
  geometry no longer represent absolute model coordinates.
- Station markers, max-depth clipping, hover labels, and exported depth curves
  must use the same chosen vertical datum.

Risky zones:
- The current FEMTIC loader may assume DHEXA cell arity/order while parsing
  `CELLS` and `CELL_TYPES`.
- 3D rendering, clipping, core detection, axes, and camera fitting may mix
  topology-independent unstructured behavior with DHEXA-only logical metadata.
- The existing unstructured 2D branch is confirmed DHEXA-specific: it requires
  eight-node cells and reconstructed vertical layers.
- Resistivity can be cell data or point data; silently accepting the wrong
  association would miscolor cells and slices.
- FEMTIC file axes remain X=northing, Y=easting and must still be converted to
  internal x=easting, y=northing.
- Large tetrahedral meshes can make browser payloads and repeated slice
  recomputation materially heavier than current hexahedral models.

Open questions:
1. Browser visual acceptance of the real tetra 3D scene and a production-size
   profile heatmap remains user-side validation.
2. Point-associated resistivity, mixed cell types, exact tetra intersection
   polygons, and a configurable corridor width remain out of scope until a
   concrete input or visualization requirement needs them.

## Active Revision 2026-08-06 - FEMTIC land-relief stage closure

Current scope:
- Stage-1 conforming land-relief export and logical DHEXA visualization are
  complete and backend-validated.
- The only active acceptance item is the browser transition
  `FEMTIC model -> FEMTIC obs -> model.ws` after unifying station markers on
  `GeometryRepresentation`.
- Until that check is complete, do not start observation-site or `CUBOIDS`
  refinement implementation.

Current minimal files:
- `mtvis/vtk_render.py`
- `mtvis/callbacks/visualization_callbacks.py`
- `tests/test_vtk_render.py`
- `tests/test_visualization_callbacks.py`

Accepted pipeline:
1. Reuse the shared relief upload/alignment and shared relief switch.
2. Export a flat conforming FEMTIC base mesh plus `TOPO`/`topo.xyz`; let
   makeDHexaMesh subdivide first and deform the surface second.
3. Run the packaged executable from an isolated internal working directory and
   return one ZIP; no absolute external executable path or extra UI stage.
4. Keep relief-deformed conforming output as `vtkUnstructuredGrid`, preserving
   proven logical edges only as metadata for controls and core detection.
5. Keep the relief surface during core clipping (`Z start=0`), trim only the
   bottom, and hide air through the separate default resistivity filter.
6. Refit camera and axis style from clipped/visible geometry without resetting
   the camera for style-only changes.

Confirmed validation:
- Real SUNG logical grid `135 x 88 x 59`, core `79 x 32`, auto clip
  `X 27/27`, `Y 27/27`, `Z 0/16`.
- FEMTIC versus ModEM relief on the auto-core: `r=0.99757`, slope `0.9890`,
  MAE `6.19 m`, RMSE `7.85 m`, P95 `15.05 m` after removing the constant
  internal-Z-origin offset (`1.39488 km`).

Risky zones:
- The current uniform `GeometryRepresentation` marker path is an experiment,
  not yet a confirmed dash-vtk fix. Do not add delays, forced view remounts, or
  more camera workarounds before the exact browser sequence is retested.
- FEMTIC IDW generation remains brute-force over all topography points for
  every surface point; repeated padding warnings add log overhead but are not
  mesh-generation failures.
- Land-only FEMTIC relief is accepted; bathymetry and `SEA_DEPTH` remain a
  separate semantic problem.
- Nonconforming site/cuboid refinement changes cell topology and must preserve
  the irregular-DHEXA fallback rather than assuming logical tensor indexing.

Open questions and staged plan:
1. Does uniform `GeometryRepresentation` remove the observed-to-WS
   `getViewMatrix` failure? If not, revert it and inspect station-scene callback
   ordering with the exact trigger.
2. Observation-site refinement: one shared nested-zone template for all sites
   or per-site overrides? Start with the shared template unless real inputs
   require exceptions.
3. `CUBOIDS`: start with unrotated single-level independent zones; add nested
   levels and rotation only from a concrete model requirement.
4. Decide separately whether C++ IDW acceleration/log suppression is worth
   maintaining in the packaged executable.
5. Postpone bathymetry/`SEA_DEPTH` until its datum, exact-edge, and sea-cell
   contract is specified.

## Active Revision 2026-08-05 - FEMTIC topography export planning

Current task:
- diagnose and plan FEMTIC model export with relief through the existing
  model-building workflow;
- compare the current exporter with `makeDHexaMesh-2.0` and its user guide;
- determine the minimum UI needed for cuboid refinement zones and optional
  refinement around observation sites.

Confirmed minimal scope for the first implementation stage:
- `mtvis/femtic_export.py`
- `mtvis/callbacks/model_building_callbacks.py`
- `mtvis/layout/main_layout.py`
- `tests/test_femtic_export.py`
- external read-only reference:
  `B:\Work\FEMTIC\makeDHexaMesh-2.0` and
  `doc\How_To_Use_makeDHexaMesh.pdf`

Confirmed pipeline:
1. Reuse the current topography upload/store and the same alignment metadata
   calculated by the ModEM preview path.
2. Keep the flat initial X/Y/Z mesh. Strip ModEM-only relief air layers before
   FEMTIC mesh serialization, following the existing grid-summary path.
3. Write `topo.xyz` in FEMTIC local kilometres with X = north, Y = east, and
   Z positive downward; append `TOPO` parameters to `meshgen.inp`.
4. Let makeDHexaMesh perform subdivision on the flat mesh first and surface
   deformation second. Do not export a pre-deformed ModEM mesh.
5. A conforming relief mesh uses no `CUBOIDS` and `obs_site.dat` remains
   `0\n0\n`. Nonconforming refinement is a later explicit stage.
6. Add UI only for information absent from the current pipeline: point-zone
   templates around stations and independent nested `CUBOIDS` groups.
7. Do not invoke the external mesh generator until input export is accepted.

Confirmed stage-1 UI decision:
- expose all three makeDHexaMesh IDW parameters in the existing FEMTIC
  accordion;
- defaults: maximum points `3`, search radius `3.0 km`, epsilon `0.001 km`;
- keep the current topography upload and `use-topography-checkbox`; do not add
  another upload block or a separate FEMTIC relief module.
- Rename the shared checkbox so its label is neutral for both ModEM and FEMTIC;
  keep one common relief switch rather than adding an export-specific switch.

Stage-1 implementation checkpoint:
- `build_femtic_rectangular_meshgen` optionally writes the makeDHexaMesh
  `TOPO` block and returns `topo.xyz` in local kilometres with X = north,
  Y = east, and Z positive downward.
- The FEMTIC callback reuses the current topography store/alignment, removes
  ModEM-only relief air layers from the base Z mesh, and downloads `topo.xyz`.
- The existing flat export remains unchanged when topography is disabled.
- Land-only guards reject bathymetry, invalid alignment/data, insufficient IDW
  radius, and relief above the FEMTIC air-layer top.
- Focused FEMTIC export suite: `18 passed`; compile and encoding checks passed.

Resolved diagnostic 2026-08-05:
- Real SUNG export reports required IDW radius `3587.13 km` for
  `SUNG_COP30.xyz`.
- Root cause: the added preflight guard incorrectly required every far outer
  padding node to have a topography point within the IDW radius. The geometric
  padding intentionally extends thousands of kilometres beyond the DEM.
- Real coordinate frames are aligned: COP30 center is about
  `E=411594 m, N=2827820 m`; the SUNG model center is about
  `E=411409 m, N=2827995 m`.
- Removed the unrequested coverage guard; the exporter now passes the
  user-entered makeDHexaMesh radius unchanged. The confirmed axis swap and
  metre-to-kilometre conversion remain in place.

Risky zones:
- FEMTIC file-axis convention: file X = northing, file Y = easting;
- vertical sign, elevation datum, and sea/air semantics differing between the
  ModEM model and makeDHexaMesh inputs;
- confusing mesh refinement regions with resistivity/model regions;
- nonconforming hanging-node constraints and refinement-level transitions;
- changing existing ModEM relief export behavior while sharing its inputs;
- adding speculative UI before the required makeDHexaMesh file contract is
  confirmed.

Open questions:
- Stage 1 scope: land relief only, or land plus bathymetry/sea?
- `SEA_DEPTH` requires an exact existing Z edge and has different semantics
  from the current ModEM sea model; decide whether it is postponed.
- Observation-site refinement does not follow from `observe.dat`; choose one
  shared nested-zone template for all stations or per-station overrides.
- Independent refinement areas can be represented by repeated `CUBOIDS`
  sections; decide whether the first UI needs rotation and multiple nested
  levels or one unrotated level per area.
- Local execution is feasible: the source uses only the C++ standard library,
  compiles with the installed MinGW `g++`, reads fixed input names from its
  working directory, and writes FEMTIC model files there.
- Confirmed runtime UX: reuse the existing FEMTIC generation button. One click
  writes inputs to an internal per-run temporary working directory, runs the
  prebuilt executable, and downloads one ZIP containing inputs, outputs, and
  the process log. No additional user-visible stage or button is added.
- Start with a synchronous local subprocess and a timeout. Add background-job
  machinery only if real SUNG generation is too slow for the local callback.
- Keep the compiled `makeDHexaMesh.exe` as an application file at
  `mtvis/bin/makeDHexaMesh.exe`; do not compile on each export click.
- Implemented 2026-08-05: the existing FEMTIC button now runs the compiled
  executable in an automatically cleaned per-run directory and downloads
  `femtic_model.zip` with inputs, generated model files, and the process log.
- Implemented relocation: the callback resolves `mtvis/bin/makeDHexaMesh.exe`
  relative to its own module; no environment-specific absolute path remains.
- SUNG runtime diagnostic: `makeDHexaMesh` performs a full linear scan of all
  `163296` topography points for each surface interpolation point (about
  `12104` points for the current `88 x 135` horizontal mesh), approaching two
  billion distance calculations. This is the primary topography bottleneck.
- The same run emitted `7401` non-fatal warnings for padding nodes outside the
  3 km search radius; repeated `std::cerr << ... << std::endl` flushes add
  overhead and produce a 1.34 MB log, but are not generation errors.
- Output volume is also material: about 400 MB of ASCII model/VTK files before
  ZIP compression. Decide separately whether to optimize the reference C++
  topography lookup and cap repeated warnings after accepting model geometry.
- SUNG `MeshData.vtk` has fully structured logical topology in the current
  conforming run (`88 x 135 x 59 = 700920` cells; no partitioned elements),
  but relief makes Z coordinates depend on X/Y. The FEMTIC writer therefore
  serializes it as `UNSTRUCTURED_GRID`, and it is not geometrically rectilinear.
- The current loader only promotes a FEMTIC mesh to `vtkRectilinearGrid` when
  global unique X/Y/Z edges form a tensor product. Relief breaks the unique-Z
  test, so the grid correctly remains `vtkUnstructuredGrid` despite its regular
  logical indexing.
- Implemented pipeline: logical DHEXA core clipping keeps `Z start=0`, trims
  only the deep bottom, and leaves air visibility to the existing enabled-by-
  default resistivity filter.
- Geometry-changing controls now refit the camera from final rendered bounds;
  style-only controls preserve the current view. Axis auto-style excludes the
  exact cached Z bounds of FEMTIC air cells while retaining the relief surface.
- Real SUNG acceptance: logical grid `135 x 88 x 59`, core `79 x 32`, clipping
  `X 27/27`, `Y 27/27`, `Z 0/16`; axis bounds after air exclusion are
  approximately `Z=-1.383..6.539 km` instead of `-1048.570..6.539 km`.
- Read-only SUNG relief comparison against the generated ModEM `model.ws`:
  after interpolating the ModEM air/earth boundary to FEMTIC cell centers and
  removing the constant vertical-datum offset, the auto-core has Pearson
  `r=0.99757`, slope `0.9890`, MAE `6.19 m`, RMSE `7.85 m`, and 95th absolute
  error `15.05 m`. The recovered mean datum offset is `1.39488 km`.
- Irregular DHEXA fallback and the existing `vtkUnstructuredGrid` type remain
  unchanged. Browser-side visual acceptance is the only remaining step.
- Implemented experiment for the corrected trigger: station markers now use
  `GeometryRepresentation` for both rectilinear and unstructured grids while
  retaining their separate surface-projection algorithms. This removes the
  marker component-type transition during FEMTIC-observed to `model.ws` scene
  replacement. The unrelated camera-reset suppression was reverted. Focused
  VTK/callback tests and app import pass; the reported browser sequence remains
  the acceptance check.

## Active Revision 2026-08-04 - Relief and sea acceptance

Current implementation:
- Sea modes are `none/sea`; `sea` is default and mixes partial cells through
  conductivity. Mask 9 freezing is controlled by an advanced water-fraction
  threshold, default `1.0`.
- Adaptive footprint land sampling is default. Land taper is independent per
  padding side and disabled by default.
- Explicit masks drive covariance export and station placement. Offshore
  stations default to the sea surface with a seafloor option.
- Absolute model-top metadata round-trips through WS and DAT headers.
- Required sea diagnostics are shown in export status.

Primary files:
- `mtvis/io_parsers.py`
- `mtvis/model_building_helpers.py`
- `mtvis/callbacks/model_building_callbacks.py`
- `mtvis/layout/main_layout.py`
- focused tests in `tests/test_io_parsers.py`,
  `tests/test_model_building_helpers.py`, and `tests/test_main_layout.py`

Acceptance state:
- Synthetic relief/sea/mask/metadata checks passed.
- Real SUNG and Kunashir WS/DAT/COV backend round trips passed.
- Full suite: 219 passed; six EDI-fixture tests cannot run because
  `test_files` is absent.
- Kunashir acceptance mesh: one mixed core cell, 42.1 m maximum rock above
  water in the core, recommended first underwater cell 5.4 m, 19 sea cells
  beyond DEM coverage.

Open checks:
- Production ModEM executable run.
- Team decision on layered water distribution after reviewing production-mesh
  diagnostics; configurable sea level and smooth sampling transition remain
  postponed.

## Active Revision 2026-07-28 - Nonconforming hexahedral visualization

Current task: diagnose and add visualization support for grid models with
deformed hexahedra, hanging nodes, and related nonconforming geometry.

Minimal scope:

- `requirements.txt`
- `mtvis/vtk_render.py`
- `mtvis/femtic_vtk_loader.py`
- `mtvis/femtic_obs_loader.py`
- `mtvis/app_runtime.py`
- `mtvis/callbacks/visualization_callbacks.py` only if the loaded grid type is
  discarded before rendering
- one focused VTK test in `tests/test_vtk_render.py` or the existing FEMTIC
  loader test module

Pipeline to verify:

1. Detect which installed VTK/PyVista/Dash VTK APIs already represent
   unstructured hexahedral or polyhedral cells.
2. Trace loaded point coordinates and cell connectivity from the model loader
   into the Dash VTK representation.
3. Keep runtime cache metadata valid for datasets without `GetDimensions()`.
4. Keep FEMTIC observed-station coordinates visible on both full and
   profile-clipped DHEXA models.
5. Recover the shared vertical DHEXA layer index and map Z clipping counts to
   whole-cell selection without assuming globally identical Z coordinates.
6. Preserve existing rectilinear ModEM/FEMTIC behavior.
7. Add the smallest adapter only where the current pipeline assumes orthogonal
   rectilinear cells.

Risky zones:

- flattening deformed cells back to axis-aligned coordinate arrays;
- wrong VTK cell types or connectivity offsets;
- duplicated geometric points at hanging-node interfaces producing visible
  cracks or incorrect picking;
- cell-data order changing relative to resistivity values;
- browser-side vtk.js support differing from Python VTK/PyVista support.
- shared runtime metadata assuming every dataset is structured.
- station/model coordinate or Z-frame mismatches hidden by profile clipping.
- grouping deformed DHEXA cells into incorrect vertical columns or layer ranks.

Open questions:

- whether future target files contain cell types other than linear
  `VTK_HEXAHEDRON` (`12`).

Implementation checkpoint 2026-07-28:

- Confirmed installed VTK/PyVista support for `vtkUnstructuredGrid`.
- Confirmed the existing Dash VTK pipeline already extracts and renders the
  surface of an arbitrary VTK dataset through `vtkGeometryFilter`.
- Preserved the existing `vtkRectilinearGrid` path for tensor meshes.
- Added an unstructured fallback in `mtvis/femtic_vtk_loader.py` that preserves
  deformed/non-tensor hexahedral points, connectivity, cell order, axis
  conversion, units, and resistivity.
- Focused loader tests pass (`3 passed`); compile and encoding checks pass.

Real-data diagnostic 2026-07-28:

- `MeshData.vtk` is a legacy ASCII `UNSTRUCTURED_GRID` with 349903 points and
  318243 linear hexahedra; surface extraction yields 108912 points and 155652
  polygons.
- Loading takes about 4.2 s and surface extraction about 0.15 s in the current
  environment; the existing full renderer smoke test succeeds.
- Import currently fails afterward because `AppRuntime` calls
  `GetDimensions()` unconditionally; the unstructured clipping branch repeats
  the same invalid assumption when clipping is nonzero.
- 44124 cells have resistivity `>= 1e8`; default air hiding must use the
  existing generic cell filtering path for unstructured datasets.
- Paired DHEXA files contain 349903 nodes, 318243 elements, an
  element-to-block map, and 274120 resistivity blocks; no parser for this
  two-file format exists yet.

Implementation checkpoint 2026-07-28:

- `AppRuntime` now treats logical dimensions as rectilinear-only metadata.
- Unstructured loader output preserves auxiliary arrays including FEMTIC
  `Level`.
- DHEXA automatic core bounds use the `Level > base level` footprint expanded
  by one minimum base-level cell, with depth based on the horizontal core span.
- Unstructured core clipping uses `vtkExtractGeometry` to retain whole cells;
  on the real model it took about 0.05 s, while `vtkClipDataSet` exceeded 60 s.
- Default air hiding now filters unstructured cells at the shared
  `AIR_RESISTIVITY_MIN` threshold.
- Real `MeshData.vtk` acceptance passed through loader, runtime metadata,
  core detection, air filtering, and scene creation. Core bounds:
  X `2558.650..2918.650 km`, Y `305.976..785.976 km`,
  Z `-2.549..417.451 km`.
- Validation: focused tests `43 passed`, compile check passed, encoding scan
  passed.

Diagnostic checkpoint 2026-07-28 - stations and manual DHEXA clipping:

- Real `observe.dat` loads 40 unique stations; all station X/Y coordinates are
  inside the detected core bounds.
- Full-model ray projection currently chooses the maximum Z intersection.
  With FEMTIC positive-down Z this selects the model bottom
  (`12045.700 km`) instead of the top surface (`about -0.031 km`), explaining
  why markers only become visible after profile clipping.
- Minimum-Z intersection is the correct shared fix for unstructured
  positive-down geometry; rectilinear projection is unchanged.
- Base-level DHEXA horizontal edges are recoverable exactly from `Level=0`
  cell bounds: 15 base cells in X and 18 in Y on the real model.
- Their widths preserve the expected geometric padding sequence
  (`2560, 1280, 640, ... 40 ... 640, 1280, 2560 km`).
- Clipping changes are deferred. The previous conclusion about disabling
  vertical count clipping was incorrect: DHEXA has shared structured vertical
  layers, so Z can be mapped by layer index if this work is resumed.
- User confirmed that direct paired DHEXA `.dat` import is not needed.

Vertical clipping diagnostic 2026-07-28:

- Horizontal footprint columns have different local cell counts because
  refinement occupies only parts of the model.
- At base `Level=0`, 230 complete columns each contain exactly 118 vertical
  cells.
- Their 119 median vertical edges are strictly increasing; corresponding
  deformed edges vary by at most about `1.62 km` across columns because of
  topography.
- Existing Z start/end counts can therefore map to these representative edges.
  `vtkExtractGeometry` with boundary-cell retention preserves whole cells that
  cross the representative clipping plane.
- No new UI is needed: unstructured runtime metadata can expose
  `max_z = 118`; horizontal count controls remain unchanged/out of this step.

Implementation checkpoint 2026-07-28 - stations and vertical clipping:

- Unstructured station projection now selects the minimum-Z ray intersection
  on the air-filtered FEMTIC surface. The rectilinear projection path is
  unchanged.
- DHEXA vertical edges are detected and cached per loaded model from complete
  base-level columns; no layer count is hardcoded.
- `AppRuntime.max_z` now exposes the detected per-model layer count. The
  existing Z start/end controls use those edges and retain whole intersecting
  cells through the existing unstructured box clip.
- Horizontal count clipping remains unsupported for unstructured refinement;
  this change enables only the confirmed shared vertical layering.
- Real acceptance: `MeshData.vtk` reports 119 edges / 118 layers;
  all 40 `observe.dat` stations project to the visible air-filtered surface
  (`Z -0.922..1.543 km`), and a scene clipped by 10 vertical layers is created
  successfully.
- Validation: focused tests `45 passed`, compile check passed, encoding scan
  passed.

Diagnostic checkpoint 2026-07-28 - FEMTIC result VTK:

- `result_0_iter3.vtk` is incomplete: it ends with the `BlockIDs` cell array
  and has no `Resistivity[Ohm-m]`, `Sensitivity`, or
  `NormalizedSensitivity`. No matching iter3 result CSV or resistivity block
  file was produced.
- The FEMTIC log also ends during the iter3 forward/sensitivity calculation,
  without a normal completion record. The scheduler error file is empty, so
  the exact external job termination reason is not recorded in these files.
- The loader correctly rejects iter3 because resistivity is mandatory for a
  model visualization; accepting it would display only geometry/block IDs,
  not the inversion result.
- Completed `result_0_iter2.vtk` loads and renders unchanged as a
  `vtkUnstructuredGrid` with 318243 cells and arrays `BlockIDs`,
  `Resistivity[Ohm-m]`, `Sensitivity`, `NormalizedSensitivity`, plus normalized
  `resistivity`.
- Completed result VTK files do not contain `Level`; geometric fallback support
  is required for automatic core detection and vertical-layer count.

Fallback diagnostic 2026-07-28 - result VTK without `Level`:

- `MeshData.vtk` and completed `result_0_iter2.vtk` have identical cell
  connectivity and point coordinates equal within about `1.1e-5 km`; a second
  mesh file is not required.
- Vertical edges can be recovered from all fixed-hexahedron XY footprint
  columns when `Level` is absent. Real acceptance returns 119 strictly
  increasing edges / 118 layers in about 0.48 s.
- The base horizontal spacing can be recovered from cells on the outer padding
  boundary. On the real result model it is `40 x 40 km`.
- Treating cells smaller than that boundary spacing as refined, then expanding
  their footprint by one base cell, reproduces the Level-based core bounds
  exactly: X `2558.650..2918.650 km`, Y `305.976..785.976 km`.
- The fallback must fail closed if there are no smaller interior cells, if
  refinement reaches the outer model boundary, or if the derived core is not
  strictly smaller than the full XY model bounds.

Implementation checkpoint 2026-07-28 - result VTK clipping:

- `get_unstructured_vertical_edges` keeps the base-Level path when `Level`
  exists and uses all hexahedral footprint columns when it does not.
- Unstructured core detection keeps the Level-based path and falls back to
  outer-padding spacing plus the finer-cell footprint for completed result VTK.
- Added fail-closed checks for missing boundary spacing, absent interior
  refinement, refinement touching the outer boundary, and a derived core that
  is not smaller than the full model.
- Real `result_0_iter2.vtk` acceptance returns 118 layers and the expected core
  bounds X `2558.650..2918.650 km`, Y `305.976..785.976 km`,
  Z `-2.549..417.451 km`; combined core and 10-layer clipping renders
  successfully.
- Validation: focused tests `43 passed`, compile check passed, encoding scan
  passed.

Diagnostic checkpoint 2026-07-28 - station markers below surface:

- All 40 observed-station rays intersect the air-filtered surface on both the
  full and core-clipped `result_0_iter2.vtk`; surface geometry and XY
  projection are correct, and no station uses the fallback Z.
- The projection then adds a positive `z_lift`. FEMTIC/ModEM visualization Z is
  positive downward, so this moves marker anchors below the surface.
- On the full result model the lift is about `1.205 km` because it is derived
  from the entire model depth including padding; after core clipping it is
  about `0.050 km`.
- Marker glyph sources are already offset toward negative Z and touch their
  anchor at the surface. Removing or changing the additional lift is currently
  a candidate fix only for the unstructured path: the user reports correct
  placement on a real rectilinear FEMTIC result, so that branch must be measured
  separately and preserved unless the reference check proves otherwise.
- Real rectilinear reference acceptance (`result_0_iter20.vtk` plus
  `observe.dat`) has a flat detected surface at `Z=0`, 18 stations, and a
  `0.057 km` lift derived from its largest vertical cell. The user confirms its
  visual placement is correct.
- The DHEXA discrepancy is specific to the unstructured formula, which derives
  a `1.205 km` lift from the entire deep model span.

Implementation checkpoint 2026-07-28 - unstructured station Z:

- Unstructured station markers are now anchored directly at the upper
  ray-intersection surface; the model-depth-derived positive lift was removed.
- Rectilinear station projection is unchanged.
- Real full-model acceptance on `result_0_iter2.vtk` places all 40 stations at
  surface Z values `-0.948..2.056 km`; the first station is at
  `-0.03145 km`, with no former `+1.205 km` depth shift.
- Validation: focused tests `43 passed`, compile check passed, encoding scan
  passed.

User acceptance follow-up 2026-07-28:

- Anchoring unstructured glyphs exactly at the ray-intersection surface removed
  the incorrect model-depth shift but is not sufficient visually: some markers
  remain occluded and become visible only when their size is increased.
- Local VTK source bounds confirm that pyramid, sphere, and cube markers occupy
  relative Z `[-2R, 0]`; they point out of the positive-down model but touch the
  surface with zero clearance.
- The initial depth-occlusion explanation was rejected by the real screenshot:
  the refined central surface cell is unobstructed, yet only the marker top
  emerges when marker size is increased.
- Server-side ray coordinates and Python VTK source bounds are correct, so the
  remaining uncertain transform is the browser-side `GlyphRepresentation`
  application of source center/orientation/scale.

Implementation checkpoint 2026-07-28 - marker surface clearance:

- Unstructured markers now receive a negative-Z clearance of `0.25R` after
  surface projection, where `R` is the selected marker radius.
- Rectilinear projection and marker placement remain unchanged.
- On the real Silchar result the default radius is `0.2923 km`, giving a
  `0.0731 km` clearance; the first marker moves from the surface at
  `-0.03145 km` to `-0.10453 km`.
- Validation: focused tests `44 passed`, compile check passed, encoding scan
  passed.
- Remaining check: user-side visual acceptance on the full-depth DHEXA scene.

Rejected after user visual acceptance:

- The `0.25R` unstructured clearance is heuristic and did not solve the hidden
  markers. It has been removed.
- The next non-heuristic plan is to materialize unstructured marker geometry
  server-side with Python VTK and send explicit world-space PolyData to Dash
  VTK. This removes browser-side glyph source transforms while preserving the
  existing rectilinear marker path.

Implementation checkpoint 2026-07-28 - explicit DHEXA markers:

- Unstructured markers are now materialized server-side from the existing
  Python VTK cube/cone/sphere sources and sent as explicit world-space
  `PolyData` points and polygons.
- The browser no longer applies glyph source center, direction, or scale for
  DHEXA markers. Rectilinear markers retain the existing
  `GlyphRepresentation` path.
- The heuristic `0.25R` clearance was removed; each explicit marker occupies
  exact relative Z `[-2R, 0]` and touches its projected surface anchor.
- Real Silchar acceptance produces 200 explicit points and 840 polygon entries
  for 40 default pyramids; marker Z is `-1.533..2.056 km`, with the maximum
  endpoint equal to the projected surface anchors.
- Validation: focused tests `45 passed`, compile check passed, encoding scan
  passed.
- User-side visual acceptance still shows marker penetration into the
  deformed surface.

Diagnostic checkpoint 2026-07-28 - local surface orientation:

- The explicit marker PolyData proves that browser glyph transforms were not
  the whole problem: markers now render, but their global-horizontal contact
  face intersects tilted DHEXA surface cells.
- Real air-filtered top-face normals have tilt percentiles
  `0.0 / 0.57 / 7.73 / 16.38 / 24.90 degrees`
  for minimum/median/90th/99th/maximum.
- A finite cube or pyramid aligned to global Z can therefore touch the
  ray-intersection point while penetrating the same local surface face away
  from that point.
- The next exact fix is to retain the intersected surface cell ID, compute its
  outward normal, and rotate each explicit unstructured marker so its contact
  axis follows that local normal. No empirical Z clearance is required;
  rectilinear markers remain unchanged.

Implementation checkpoint 2026-07-28 - surface-normal marker orientation:

- Unstructured ray projection now retains the selected surface cell ID and
  returns its normalized inward direction together with the exact hit point.
- Explicit marker PolyData is rotated from local +Z into that direction before
  translation to the hit point. The marker occupies normal extent `[-2R, 0]`,
  so its contact face/tip is tangent to the selected surface face and its body
  extends outward.
- East-axis mirroring also reflects the marker normal. Rectilinear projection
  and its existing glyph path remain unchanged.
- Real Silchar cube acceptance: 40 station normals tilt
  `0.05..11.14 degrees`; each cube has 24 explicit points and measured normal
  extent `-0.58464..3.1e-14 km`, confirming exact contact without a heuristic
  gap.
- Validation: focused tests `46 passed`, compile check passed, encoding scan
  passed.
- User-side visual acceptance still fails: small markers remain hidden at a
  subset of refined station locations, while increasing marker size exposes
  only their upper part.

Open diagnostic after explicit geometry and normal orientation:

- Browser glyph transforms and global-Z orientation are no longer plausible
  primary causes; both were removed or made explicit without resolving the
  station-dependent burial depth.
- The remaining suspect is surface-hit selection. `vtkGeometryFilter` exposes
  multiple internal faces at nonconforming coarse/refined interfaces, and
  station XY positions can lie exactly on refinement vertices or edges.
- Current `vtkOBBTree` gathers all intersections and selects minimum Z. If the
  true top face is missed at an edge/vertex, this can select a deeper internal
  face while still reporting a successful ray.
- Next diagnostic/fix candidate: cast from above the model and use
  `vtkCellLocator` with a numerical intersection tolerance to return the first
  visible face and its cell ID. Compare against OBB results before replacing
  the locator.

Confirmed root cause 2026-07-28 - missed top faces at refinement edges:

- User identified hidden stations `FEM1005` and `FEM1007`.
- For `FEM1005`, current OBB intersections start at `Z=1.5169 km`, while
  `vtkCellLocator` cast from above finds the first visible face at
  `Z=-0.4136 km`; the marker is buried by about `1.93 km`.
- For `FEM1007`, OBB starts at `Z=1.3031 km`, while the first visible face is
  `Z=-0.7679 km`; burial is about `2.07 km`.
- The default marker height is about `0.585 km`, explaining why both markers
  are fully hidden and only emerge when their size is increased substantially.
- Root cause: zero-width OBB multi-intersection misses the true top face at
  refinement edges/vertices and still succeeds on a deeper internal face.
- Exact fix: replace unstructured OBB multi-hit/min-Z selection with
  `vtkCellLocator` first-hit selection along a ray cast from above to below,
  using only a scale-relative numerical intersection tolerance. Reuse the
  returned cell ID for the already implemented local-normal orientation.

Implementation checkpoint 2026-07-28 - first visible DHEXA surface:

- Unstructured station projection now uses `vtkCellLocator` and casts from
  above the model toward depth, selecting the first visible face with a
  scale-relative numerical tolerance.
- Explicit unstructured marker geometry is translated to the projected point
  without rotation, so markers remain aligned with global `+Z`. Rectilinear
  station projection and marker rendering are unchanged.
- Real acceptance:
  `FEM1005` now projects to `Z=-0.41358 km` instead of `1.51692 km`;
  `FEM1007` projects to `Z=-0.76792 km` instead of `1.30310 km`.
- All 40 observed stations receive finite top-surface hits in
  `Z=-1.28210..-0.01357 km`; the explicit-marker scene builds without a status
  error.
- Validation: focused tests `46 passed`, compile check passed, encoding scan
  passed.
- Remaining check: user-side visual acceptance after application restart.
- Open question: DHEXA scenes no longer reproduce the established
  rectilinear camera angles and zoom; compare only the camera/bounds setup
  before changing rendering behavior.
- Air-display diagnosis: the current DHEXA result contains 44,124 air cells
  spanning `Z=-13107.20..-0.01 km`; the app pipeline preserves the full bounds
  when air is shown and changes the visible top to `Z=-2.55 km` when hidden.
  The thin visual appearance comes from rendering only the opaque external
  surface, which removes internal faces between adjacent air cells.
- DHEXA core clipping now converts the detected Z bounds to enclosing dynamic
  vertical-layer counts and populates the manual top/bottom controls. The core
  trigger keeps full Z bounds, so subsequent arrow changes expand or trim the
  currently visible layers while preserving horizontal core bounds.
- Real `result_0_iter2.vtk` acceptance: 118 vertical cells map to `top=12`,
  `bottom=7`; changing top to `11/12/13` changes the rendered top monotonically.
- Validation: focused tests `47 passed` and compile check passed.
- Confirmed defect: `vtkExtractGeometry` with `ExtractBoundaryCellsOn()` keeps
  whole DHEXA cells intersected by a bottom clip plane, producing downward
  remnants. The first real-model bottom boundary intersects 322 cells.
- Corrected diagnosis: the intersected cells belong to the two adjacent layers;
  their centers are correctly separated by the representative boundary. Local
  face offsets are only about `0.1 km` above and `1.1 km` below that boundary,
  while retaining lower boundary cells extends remnants by thousands of km.
- Implemented fix: vertical DHEXA clipping now keeps whole hexahedra by cell
  center after the existing horizontal core-box selection. Exact geometric
  splitting is not used.
- Real acceptance: bottom counts `0/1/2` produce scene bottoms at
  `Z=12045.70/6412.77/3596.31 km`; count `1` no longer retains boundary cells
  extending to `12045 km`.
- Validation: focused tests `48 passed` and compile check passed.

## Active Revision 2026-07-29 - DHEXA 2D sections

Current task:

- diagnose and plan 2D profile heatmap support for `vtkUnstructuredGrid`;
- preserve the existing rectilinear section pipeline unchanged.

Minimal scope:

- `mtvis/sections_plotting.py`
- targeted section-plotting tests
- reuse existing VTK/PyVista sampling primitives where possible

Pipeline to verify:

1. profile coordinates and depth sampling;
2. rectilinear cell lookup currently based on `GetDimensions()`;
3. unstructured cell/value sampling onto the Plotly heatmap grid;
4. behavior outside the DHEXA mesh and across hanging-node boundaries.

Risky zones:

- accidentally changing established rectilinear heatmaps;
- treating nonuniform DHEXA cells as a regular array;
- excessive sampling cost on the 318k-cell real model;
- incorrect cell-data versus point-data interpolation.

Open questions:

- whether the existing profile heatmap grid can be filled directly with
  `vtkProbeFilter`/PyVista sampling;
- whether empty samples outside the unstructured mesh should remain `NaN`.

Diagnosis:

- The current heatmap is fully rectilinear: it calls `GetDimensions()`, reads
  X/Y/Z coordinate arrays, reshapes resistivity to `(z, y, x)`, and performs
  array-index lookup. A `GetDimensions()` guard alone cannot add DHEXA support.
- Installed PyVista sampling correctly returns DHEXA cell-data `resistivity`
  and `vtkValidPointMask`; invalid samples can remain `NaN`.
- Real batch acceptance sampled 52,416 profile/depth points across 96 dynamic
  depth layers in about `5.1 s`, with all points valid.
- The existing rectilinear branch should remain unchanged; add a separate
  unstructured sampling branch and share only the Plotly figure finalization.
- Confirmed requirement: DHEXA sections must preserve the established
  cross-profile sampling/averaging semantics (cells from both sides of the
  local profile direction), not reduce the section to a single center-line
  probe.
- Current rectilinear semantics: inspect the local `3x3` cell neighborhood,
  classify centers by signed projection onto the local profile perpendicular,
  average the nearest valid left/right cells, then use two-cell or single-cell
  fallbacks.
- DHEXA transfer plan: extract that candidate-selection logic into a shared
  helper; retain the rectilinear `3x3` candidate source and use a per-layer
  `vtkStaticPointLocator` over DHEXA cell centers as the unstructured candidate
  source.
- Real locator prototype: 96 layers and 52,416 nine-neighbor queries completed
  in about `0.57 s`, without interpolating cell-data resistivity.

Implementation checkpoint:

- `create_profile_heatmap_plotly` now dispatches `vtkUnstructuredGrid` to a
  DHEXA-specific candidate source while preserving the rectilinear array path.
- Rectilinear `3x3` and DHEXA nine-nearest candidates share the same extracted
  left/right averaging and fallback helper.
- DHEXA depth rows use dynamic vertical layers; auto depth is derived from the
  observed/modelled station footprint and snapped to a layer boundary.
- Real `result_0_iter2.vtk + observe.dat` acceptance: 40 stations, 83 depth
  layers, 1,181 profile columns, 98,023 finite values, about `7.7 s`.
- Validation: `29 passed` for focused sections/runtime tests, compile and app
  import checks passed, encoding scan passed.
- Remaining check: user-side visual acceptance of the DHEXA 2D section.

Final active scope (2026-07-29):
- Main code: `mtvis/femtic_vtk_loader.py`, `mtvis/app_runtime.py`, `mtvis/callbacks/visualization_callbacks.py`, `mtvis/vtk_render.py`, and `mtvis/sections_plotting.py`, with focused tests for each affected path.
- Pipeline: FEMTIC VTK load -> DHEXA metadata/layers -> 3D clipping and station projection, or DHEXA layer candidates -> existing profile-side averaging -> Plotly heatmap.
- Open checks: live visual acceptance of the DHEXA 2D section and, separately, whether DHEXA-specific initial camera framing is needed.
- Risk: the real DHEXA heatmap currently takes about 7.7 seconds; locator caching is deferred until repeated interaction shows it is necessary.

## Active Revision 2026-06-29 - Stage 4 footprint sampling

Stage 6 checkpoint 2026-07-13:

- Added advanced relief controls in `mtvis/layout/main_layout.py`:
  sampling mode, land taper cells, ocean mode, sea resistivity, air
  resistivity.
- Wired those controls through `mtvis/callbacks/model_building_callbacks.py`
  into preview rebuilding and final `.ws/.dat/.cov` export.
- Extended `mtvis/model_building_helpers.py` so preview generation accepts the
  same relief parameters as the final builder.
- Focused validation passed:
  `python -m pytest -q tests\test_main_layout.py tests\test_app_runtime.py`
  (`6 passed`), app import OK, encoding scan OK.
- Next step: final acceptance pass on real EDI/DEM plus merge percentage
  summary.

Stage 5 checkpoint 2026-07-13:

- User confirmed `.cov` mask semantics: `0` air, `9` ocean, `1` normal model.
- Added ocean handling modes in `mtvis/io_parsers.py`:
  `off`, `depth` default, `resistivity`.
- `depth` uses fixed ocean mask `9` and conductance-exact effective
  resistivity for partial water cells.
- `resistivity` uses fixed mask `9` only for full water cells; partial water
  cells are conductivity-blended free model cells with mask `1`.
- `air_resistivity` is clamped to at least `1e8`.
- Model builder now returns explicit `covariance_mask`; topography `.cov`
  export in `mtvis/callbacks/model_building_callbacks.py` uses it when
  available.
- Focused validation passed:
  `python -m pytest -q tests\test_io_parsers.py -k "ocean or topography_air_and_ocean or covariance_to_string_writes_air_and_ocean_masks"`
  (`4 passed`).

Completed before this stage:

- coordinate-frame TASK;
- 11-section model-builder accordion;
- VTK/download audit with six missing behaviors transferred and three
  duplicates/regressions skipped;
- VTK/callback/layout validation: `39 passed`.

Current Stage 4 scope from `DESIGN_relief_phase3_resampling.md`:

- summed-area tables for finite-node count and elevation sum;
- per-cell adaptive bilinear/footprint-mean sampling;
- optional land-only padding taper, default off;
- preserve flat-hold outside DEM coverage;
- expose computational parameters only; UI controls remain Stage 6;
- keep current build default bilinear until Stage 6 explicitly wires Auto.

Implementation checkpoint 2026-07-13:

- Added adaptive/footprint topography sampling in `mtvis/io_parsers.py`.
- Existing bilinear sampling remains the default for
  `build_modem_ws_model_from_stations`.
- New `topography_sampling_mode` accepts `bilinear` or adaptive aliases
  (`adaptive`, `footprint`, `mean`, `average`).
- Added finite-node prefix sums for coarse footprint means; fine cells fall
  back to bilinear center sampling.
- Added optional positive-land edge taper via `topography_land_taper_cells`,
  default off and not wired to UI yet.
- Focused Stage 4 tests passed:
  `python -m pytest -q tests\test_io_parsers.py -k "aggregate_regular_surface_to_grid or positive_edge_taper"`
  (`3 passed`).
- `python -m py_compile mtvis\io_parsers.py tests\test_io_parsers.py` passed.
- `python tools\scan_text_encoding.py --root mtvis` passed.
- Full `tests\test_io_parsers.py` currently has pre-existing environment
  failures because `test_files/*.edi` fixtures are unavailable in this run.

Primary files:

- `mtvis/io_parsers.py`
- `tests/test_io_parsers.py`

Next exact read target:

- the topography block in `build_modem_ws_model_from_stations`, around the
  current `_interpolate_regular_surface_to_grid` call and model cell edges.

## Active Revision 2026-06-29 - Accordion complete, VTK audit next

Completed layout scope:

- 11-section model-builder accordion with all existing ids preserved;
- FEMTIC export moved into the accordion;
- `dash-iconify==0.1.2` declared and used for section/help icons;
- sticky independent right slice column;
- browser interaction smoke test passed.

Next active task:

- inventory the nine VTK/download helpers present in the external branch;
- compare behavior against the current newer VTK pipeline;
- transfer only behavior that is still absent and useful;
- avoid replacing current lighting, boundary, clipping, and sparse FEMTIC
  improvements with older reference implementations.

## Active Revision 2026-06-28 - Coordinate frames complete, accordion next

Completed coordinate correctness scope:

- map and slice hovers now expose the same ModEM-local, absolute UTM, and
  geographic coordinates;
- custom origin drives the stored geographic center marker;
- model/core/relief outlines are exact inverse projections or are omitted with
  a warning;
- outlines are perimeter-densified and guarded against extreme UTM distortion;
- one-station and huge-padding regression coverage is present.

Next active task:

- `TASK_accordion_ws_block.md` in `md_26.06.2026`;
- layout-only regrouping in `mtvis/layout/main_layout.py`;
- preserve all component ids and callback contracts;
- decide whether `dash-iconify` is added to `requirements.txt` before using it.

Validation baseline: focused coordinate/relief/air/runtime tests `31 passed`;
encoding scan passed.

## Active Revision 2026-06-28 - Relief merge baseline

Current merged scope is the pre-TASK relief/model-building branch:

- vectorized XYZ/ASC relief import plus block-average decimation and disk path;
- station-EPSG geographic relief projection and coverage/alignment diagnostics;
- configurable exact-fit air blocks with preview/export diagnostics and UI;
- believed-CRS map raster with fixed relief colorscale.

Primary files:

- `mtvis/io_parsers.py`
- `mtvis/model_building_helpers.py`
- `mtvis/callbacks/model_building_callbacks.py`
- `mtvis/layout/main_layout.py`
- `mtvis/plotly_views.py`
- focused tests in `tests/test_io_parsers.py`,
  `tests/test_model_building_helpers.py`, `tests/test_main_layout.py`, and
  `tests/test_plotly_views.py`

Risk boundaries:

- Preserve current ASC and ModEM parser behavior.
- Keep topography opt-in by default.
- Do not fold in accordion or coordinate-frame TASK changes implicitly.
- Any later map-outline/hover work must be handled as the separate coordinate
  TASK and tested against this EPSG baseline.

## Active Revision 2026-06-19 - Model-building padding significant-figure rounding

Current task: verify and fix
`B:\Work\GEMRC\Projects\mtvis\TASK_padding_sigfig_rounding.md`: horizontal
model-building padding cells should be rounded to 3 significant figures instead
of a fixed kilometer-scale decimal precision derived from core cell size.

Minimal scope:

- `mtvis/io_parsers.py`
- focused parser/model-building tests only if existing tests cover the helper
  narrowly

Pipeline to inspect:

1. `build_modem_ws_model_from_stations` builds horizontal padding width series.
2. `_round_positive_monotonic` rounds padding widths and enforces positive,
   non-decreasing values.
3. Vertical `dz` rounding must remain fixed decimal rounding with
   `decimals=0`.

Risky zones:

- Do not change vertical `dz` rounding behavior.
- Do not alter station parsing, WS export structure, or unrelated ModEM import
  behavior in `io_parsers.py`.
- Remove the retired fixed-decimal rounding helper only if it has no remaining
  callers.
- Keep edits minimal because `io_parsers.py` is shared by import and export
  workflows.

Open questions:

- Whether current code still has the fixed-km padding helper and call sites.
- Whether existing tests avoid missing external `tests/test_files/*.edi`
  fixtures for the relevant model-building path.

Implementation checkpoint 2026-06-19:

- Confirmed the issue was still current: horizontal `pad_x` and `pad_y` used
  fixed decimal rounding derived from core cell size, while `dz` used
  `decimals=0`.
- Replaced the fixed-km horizontal rounding path with 3-significant-figure
  rounding in `_round_positive_monotonic`.
- Removed the retired fixed-decimal helper; repo-wide search no longer finds
  the removed helper name.
- Kept vertical `dz` rounding unchanged as `decimals=0`.
- Added a focused regression test for the 1000 m / factor 1.35 padding series.
- Validation:
  `python -m py_compile mtvis/io_parsers.py tests/test_io_parsers.py` passed;
  `python -m pytest -q tests/test_io_parsers.py::test_round_positive_monotonic_sig_figs_preserves_padding_growth`
  passed;
  `python -m pytest -q tests/test_model_building_helpers.py tests/test_io_parsers.py -k "model"`
  had 25 passed and 2 unrelated `FileNotFoundError` failures for missing
  `test_files/125-116.edi`;
  `python tools/scan_text_encoding.py --root mtvis` passed.

## Active Revision 2026-06-19 - Large ModEM/WS load memory and path import

Current task: verify and fix the handoff issue from
`B:\Work\GEMRC\Projects\mtvis\FIX_HANDOFF_ws_memory.md`: large ModEM/WS
model loads can run out of memory or parse slowly on the server, and browser
uploads can crash before the server receives the file because `dcc.Upload`
base64-encodes the whole model in the browser.

Minimal scope:

- `mtvis/io_parsers.py`
- `mtvis/layout/main_layout.py`
- `mtvis/callbacks/visualization_callbacks.py`
- focused tests in parser/callback/layout test files only if existing helpers
  make them narrow

Pipeline to inspect:

1. ModEM/WS text import parses many float tokens into a rectilinear VTK grid.
2. `_build_rectilinear_grid` transfers the parsed resistivity values into VTK
   cell data.
3. Visualization-tab file inputs currently use `dcc.Upload` for grid, model
   data, and observed data.
4. The visualization load callback decodes upload contents and dispatches to
   the existing ModEM/FEMTIC loaders.
5. The new path-load option, if still missing, should bypass browser upload
   while reusing the same existing parser/runtime paths.

Risky zones:

- Do not alter ModEM/WS cell ordering, returned parser index semantics, or
  existing `.rho/.ws/.vtk/.dat/.csv` dispatch behavior.
- Avoid extra full-size Python lists or joined strings for large numeric
  blocks.
- Files with Russian UI text must be read as UTF-8, patched minimally, and
  checked with the encoding scanner after edits.
- `dcc.Upload(multiple=True)` model-data behavior from the FEMTIC integration
  must remain compatible.
- Path-load inputs must not reprocess stale upload contents; only the triggered
  input should load.

Open questions:

- Whether current code already contains any part of the handoff fix.
- Whether existing tests expose narrow helpers for `_take_float_tokens`,
  VTK array transfer, callback registration, and new layout IDs.
- Real large-file performance still needs user-side validation on the target
  243 MB `.ws` file after code-level verification passes.

Implementation checkpoint 2026-06-19:

- Confirmed the issue was still present in current code:
  `_take_float_tokens` accumulated all values as Python floats, VTK cell data
  was filled through a per-cell `SetValue()` loop, and no visualization
  path-load UI/callback IDs existed.
- Reworked `_take_float_tokens` to fill a preallocated numpy array from bounded
  token chunks while preserving blank/comment skipping, mid-line stop behavior,
  returned index semantics, and `ValueError` on short input.
- Reworked `_build_rectilinear_grid` to create the resistivity cell array with
  `vtk.util.numpy_support.numpy_to_vtk(..., deep=True, array_type=vtk.VTK_FLOAT)`.
- Added a Visualization-tab load-method toggle. Default keeps the existing
  `dcc.Upload` buttons; path mode shows server-side path text inputs for model
  grid, model/calculated data, and observed data.
- Extended the existing visualization load callback so path loads and upload
  loads reuse the same parser/runtime dispatch paths. Path triggers do not
  reprocess stale upload contents.
- Added focused tests for token parsing semantics and the new layout IDs.
- Validation passed:
  `python -m py_compile mtvis\io_parsers.py mtvis\layout\main_layout.py mtvis\callbacks\visualization_callbacks.py tests\test_io_parsers.py tests\test_main_layout.py tests\test_visualization_callbacks.py`;
  focused parser pytest for `_take_float_tokens` and WS load tests (`4 passed`);
  `python -m pytest -q tests\test_main_layout.py tests\test_visualization_callbacks.py` (`6 passed`);
  `python -c 'import mtvis.app; print(123)'`;
  `python tools/scan_text_encoding.py --root mtvis`.
- Remaining: real target `.ws` performance/memory and browser path-load smoke
  should be verified on the user's large model file.

## Active Revision 2026-06-16 - Visualization light/boundary controls and ASC relief import

Current task: discuss and implement a small visualization/import patch:
add explicit 3D lighting controls, move/extend element boundary controls, and
support Esri ASCII grid `.asc` relief files through the existing topography
import path.

Minimal scope:

- `mtvis/layout/main_layout.py`
- `mtvis/callbacks/visualization_callbacks.py`
- `mtvis/vtk_render.py`
- `mtvis/io_parsers.py`
- focused tests in `tests/test_io_parsers.py`, `tests/test_vtk_render.py`,
  and callback/layout tests only if existing helpers make them narrow

Pipeline to inspect:

1. Visualization tab layout defines upload controls, render controls, and
   collapsible/detail blocks.
2. Visualization callbacks collect UI values and call the VTK render helper.
3. `vtk_render.py` serializes model surfaces, optional element boundaries,
   lighting/material settings, camera, axes, and station markers for Dash VTK.
4. Topography upload still goes through `read_topography_xyz_content`; `.asc`
   support should be an in-memory pre-conversion to normal XYZ text before the
   existing parser/validation/projection pipeline.

Risky zones:

- Dash VTK lighting may be affected by actor/property settings on surfaces,
  boundary actors, and renderer/global view defaults; diagnose current behavior
  before adding controls.
- Lighting improves volume perception but changes perceived resistivity colors;
  a master lighting checkbox must be able to disable lighting entirely.
- Boundary controls should not change the default rendered model semantics or
  force lighting on.
- Files with Russian UI labels must be patched minimally and checked with the
  encoding scanner after edits.
- `.asc` import must not alter existing `.xyz`, `.dat`, or `.txt` topography
  behavior.

Open questions:

- Which Dash VTK properties are currently responsible for the observed lighting
  change when element boundaries are enabled.
- Browser visual confirmation is still needed for the new lighting material
  controls and separate wireframe boundary overlay.
- If users need true light source position/intensity controls, verify whether
  the current Dash VTK component stack exposes renderer lights separately from
  actor material properties.
- New issue after the first patch: changing boundary controls or repeatedly
  toggling element boundaries can destabilize the Dash VTK camera, causing
  abrupt/chaotic rotation. Diagnose the viewer update/camera trigger path before
  changing render geometry further.
- New issue after separate boundary overlay: `polys` with wireframe
  representation can render black filled/offset artifacts in Dash VTK. Boundary
  overlay should be serialized as real `PolyData(lines=...)`, not polygon cells
  with `representation=1`.

Implementation checkpoint 2026-06-16:

- Added Esri ASCII grid `.asc` relief import as an in-memory pre-conversion to
  regular XYZ text at the start of `read_topography_xyz_content`.
- Added `.asc,.ASC` to the topography upload accept filter.
- Added a focused ASC orientation test: ASC north-to-south raster rows map to
  ascending-y `z_grid`, with the first ASC row ending up at the northern row.
- Moved visualization element boundaries into a closed `Границы элементов`
  details block and added color, line width, and opacity controls.
- Added a closed `Освещение` details block with a master checkbox and material
  controls for ambient, diffuse, specular, and specular power.
- `vtk_render.py` now renders model boundaries as a separate unlit wireframe
  overlay. The colored surface keeps `edgeVisibility=False`, so boundaries no
  longer change the surface material path.
- Lighting is off by default and off mode preserves the old surface material:
  full ambient, no diffuse/specular, `lighting=False`.
- Validation passed:
  `python -m py_compile mtvis\io_parsers.py mtvis\layout\main_layout.py mtvis\callbacks\visualization_callbacks.py mtvis\vtk_render.py tests\test_io_parsers.py tests\test_vtk_render.py`;
  `python -m pytest -q tests\test_io_parsers.py -k topography` (`8 passed`);
  `python -m pytest -q tests\test_vtk_render.py` (`24 passed`);
  `python -c 'import mtvis.app; print(123)'`;
  `python tools/scan_text_encoding.py --root mtvis`.
- Full `tests\test_io_parsers.py tests\test_vtk_render.py` was attempted and
  failed only on the known missing `test_files/*.edi` fixtures plus the two new
  tests before they were corrected; targeted topography and VTK tests pass.

Follow-up checkpoint 2026-06-16 - Dash VTK camera stability:

- User reproduced chaotic/sharp camera rotation while changing boundary controls
  with high-resistivity cell hiding enabled.
- Root-cause hypothesis in current code: the visualization callback sent a fresh
  `vtk-viewer.triggerRender` token for every style-only control change while
  also replacing scene `children`, which can destabilize the Dash VTK interactor
  when the rendered geometry is already filtered.
- Added `_should_suppress_vtk_trigger_render()` so boundary and lighting style
  controls update scene children without forcing a separate `triggerRender`
  tick.
- Geometry/data controls, including high-resistivity hiding and threshold
  changes, still receive a normal render token.
- Validation passed:
  `python -m py_compile mtvis\callbacks\visualization_callbacks.py tests\test_visualization_callbacks.py`;
  `python -m pytest -q tests\test_visualization_callbacks.py` (`5 passed`);
  `python -c 'import mtvis.app; print(123)'`;
  `python tools/scan_text_encoding.py --root mtvis`.

Follow-up checkpoint 2026-06-16 - Boundary overlay black artifacts:

- User reported black off-model patches after enabling the new element boundary
  overlay.
- First attempted fix converted the overlay from polygon cells to
  `PolyData(lines=...)`, but the artifacts still remained.
- Broader conclusion: the second boundary actor itself is unsafe in the current
  Dash VTK scene. It can create depth/render-order artifacts even without the
  high-resistivity filter.
- Final fix restored the old working rendering path: element boundaries are
  drawn through `edgeVisibility` on the same surface actor.
- Boundary color is passed to the surface actor via `edgeColor`.
- Boundary opacity and line width controls were removed: true independent alpha
  requires a separate actor and reintroduces the artifact risk, while `lineWidth`
  is not reliable/effective in the current vtk.js/WebGL path.
- Validation passed:
  `python -m py_compile mtvis\layout\main_layout.py mtvis\callbacks\visualization_callbacks.py mtvis\vtk_render.py tests\test_vtk_render.py tests\test_visualization_callbacks.py`;
  `python -m pytest -q tests\test_vtk_render.py tests\test_visualization_callbacks.py` (`29 passed`);
  `python -c 'import mtvis.app; print(123)'`;
  `python tools/scan_text_encoding.py --root mtvis`.

Follow-up checkpoint 2026-06-16 - Lighting controls simplification:

- User confirmed `Specular` and `Specular power` do not produce a visible
  effect in the current Dash VTK surface path.
- Removed `Specular` and `Specular power` controls from the Visualization UI,
  callback inputs, render helper signature, and tests.
- Lighting controls now expose only the useful first-pass set:
  master enable, `Ambient`, and `Diffuse`.
- `vtk_render.py` keeps `specular=0.0` in the material when lighting is enabled.
- Validation passed:
  `python -m py_compile mtvis\layout\main_layout.py mtvis\callbacks\visualization_callbacks.py mtvis\vtk_render.py tests\test_vtk_render.py tests\test_visualization_callbacks.py`;
  `python -m pytest -q tests\test_vtk_render.py tests\test_visualization_callbacks.py` (`29 passed`);
  `python -c 'import mtvis.app; print(123)'`;
  `python tools/scan_text_encoding.py --root mtvis`.

## Active Revision 2026-06-15 - ModEM 3D station alignment and cell colors

Current task: diagnose ModEM 3D visualization issues where station markers can
appear far from the model on large full grids but align after clipping to the
core, and evaluate the separate 3D cell color smoothing task from
`B:\Work\GEMRC\Projects\mtvis\TASK_fix_3d_cell_color_smoothing.md`.

Minimal scope:

- `mtvis/vtk_render.py`
- `mtvis/io_parsers.py` only for confirming ModEM grid/station coordinate
  conventions and cell-data creation
- `mtvis/callbacks/visualization_callbacks.py` only for confirming uploaded
  model/data wiring, station marker source, and clip-to-core behavior
- focused tests in `tests/test_vtk_render.py` and callback/parser tests only if
  the inspected code exposes a narrow helper to cover

Pipeline to inspect:

1. ModEM `.rho` / `.ws` parsing creates a rectilinear VTK grid with resistivity
   stored as cell data.
2. ModEM `.dat` or response data supplies station coordinates for 3D markers.
3. Visualization callbacks pass model grid, optional station data, clip ranges,
   and core-crop settings into `create_vtk_visualization`.
4. `vtk_render.py` extracts visible surface faces and serializes points, polys,
   colors, and station markers for `dash_vtk`.
5. Clip-to-core changes the rendered/camera bounds and may also change which
   coordinate origin mismatch is visually exposed.

Risky zones:

- Mixing local model `x/y` coordinates with absolute projected station
  `E/N` coordinates.
- Internal axis convention differences: display labels can swap X/Y while the
  underlying app coordinates remain x=easting, y=northing.
- Clip-to-core can hide coordinate-origin mistakes by shrinking/reframing the
  model around the area where stations happen to be near the core.
- Cell-data colors must remain per-cell/per-face; converting cell data to point
  data smooths high-contrast cell boundaries.
- Large models can create many surface faces, so any fix should avoid expanding
  geometry or adding per-point duplication unless required.
- Files with Russian UI text must be patched minimally and checked for encoding
  damage.

Open questions:

- Browser visual confirmation is still needed on
  `B:\Work\GEMRC\Projects\NE_India_modeling_ModEM_ver0` after app restart.
- If markers still look displaced after the size fix, the next diagnostic is a
  browser-side check of camera framing and mirrored display coordinates, not a
  parser-wide coordinate rewrite.

Implementation checkpoint 2026-06-16:

- Real-file diagnosis on `NE_India_modeling_ModEM_ver0` found that all 1674
  stations are inside both full model bounds and auto core bounds.
- The apparent "flying stations" issue was caused by marker glyph size being
  scaled from huge full-model padded bounds:
  full model about 11340 x 11184 km, station footprint about 531 x 339 km,
  default marker size about 39 km before core crop and about 2 km after core
  crop.
- `mtvis/vtk_render.py` now scales station glyphs from station XY footprint
  when available, falling back to model bounds only if station span cannot be
  computed.
- Diagnostic marker sizing output remains in `logger.info`; no UI elements were
  added.
- Cell-data color smoothing was fixed by reading `surface_data.GetCellData()`
  directly for `data_type == "Cell"` and passing one scalar per surface face.
  The point-data averaging branch remains unchanged.
- Focused tests were added in `tests/test_vtk_render.py` for station-footprint
  marker span and flat cell-data scalar output.
- Validation passed:
  `python -m py_compile mtvis\vtk_render.py`;
  `python -m pytest -q tests\test_vtk_render.py` (`23 passed`);
  `python tools\scan_text_encoding.py --root mtvis`.
- Full encoding scan still reports only the known pre-existing issues in
  `docs/ai/ENCODING_RULES.md` and `docs/ai/ENVIRONMENT_LIMITS.md`.

## Active Revision 2026-06-15

Current task: stabilize FEMTIC observed/result-data workflows where calculated
CSV responses may cover fewer stations than `observe.dat`, and keep data-only
plots usable without an imported VTK/grid model.

Minimal scope:

- `mtvis/app_runtime.py`
- `mtvis/callbacks/analysis_callbacks.py`
- `mtvis/callbacks/visualization_callbacks.py`
- `mtvis/layout/main_layout.py`
- `mtvis/sections_plotting.py`
- focused tests in `tests/test_app_runtime.py`,
  `tests/test_sections_plotting.py`, and `tests/test_visualization_callbacks.py`

Pipeline changes:

1. FEMTIC `observe.dat` remains the primary station geometry/order when present.
2. FEMTIC calculated CSV responses are matched into that observed station
   context by station name/coordinates.
3. nRMS maps and summaries tolerate sparse calculated coverage:
   maps show only stations with finite values, while summary bars can retain
   missing values.
4. Pseudo-sections use observed/calculated response data only and do not require
   `cache_dataset` / VTK grid state.
5. Model-data upload tolerates service files such as `control.dat` in FEMTIC
   result folders without raising a fatal import error.

Risky zones:

- Do not reintroduce model-data station order as the profile/station source when
  observed data has the complete geometry.
- Data-derived plots should not depend on VTK `cache_dataset`; real 2D model
  slices still should.
- Sparse result CSV sets must not draw gray placeholder nRMS map stations that
  imply valid values.
- Upload tolerance must not hide a genuinely valid ModEM `model.dat` when it is
  selected alone.
- Files with Russian UI text must be patched minimally and checked for encoding
  damage.

Open questions:

- Browser confirmation is still needed for the real `new_test` FEMTIC folder:
  nRMS map modes, bubble outline width, no placeholder stations, and
  pseudo-sections with no VTK loaded.
- Observed-only pseudo-section rendering remains out of scope; current data-only
  pseudo-sections still require both observed and calculated responses.

Implementation checkpoint 2026-06-15:

- Preferred observed station geometry in profile/nRMS/pseudo-section alignment.
- Restored black outlines on nRMS bubble maps and added the `Контур` outline
  width control.
- Removed gray fallback station traces from nRMS maps when no finite nRMS is
  available for a point.
- Made FEMTIC result CSV upload skip non-result files and downgrade
  unrecognized model-data `.dat` files to non-fatal status messages.
- Removed the VTK/grid requirement from pseudo-section callback logic.
- Validation passed:
  `python -m pytest -q tests\test_visualization_callbacks.py tests\test_sections_plotting.py tests\test_app_runtime.py` (`29 passed`);
  `python tools/scan_text_encoding.py --root mtvis`;
  real smoke test for `new_test` built pseudo-sections with `cache_dataset=None`
  and 18 observed/model stations.

## Active Revision 2026-06-12

Current task: add an nRMS map period mode grouped by decades and stop drawing
empty tipper markers when tipper components are absent.

Latest note 2026-06-12 - nRMS period grouping:

- Scope is limited to the analysis/nRMS map UI, callback orchestration, and the
  plotting/data helper code directly used by nRMS map figures.
- Add a third period mode between all periods and one period:
  `By decades`. A decade bucket may contain one or more periods.
- In `By decades` mode, show one extra selector analogous to the existing
  single-period selector, but selecting a decade bucket.
- Preserve the compact all-period mode and the existing single-period mode.
- Fix tipper component rendering so absent tipper data does not create empty
  square/circle markers.

Minimal scope:

- `mtvis/layout/main_layout.py`
- `mtvis/callbacks/analysis_callbacks.py`
- `mtvis/mt_data_analysis.py`
- `mtvis/sections_plotting.py`
- targeted tests for nRMS period grouping and missing tipper components if
  existing structure supports this

Main pipeline:

1. User loads observed/modelled MT data.
2. nRMS map controls choose period aggregation mode:
   all periods, decade bucket, or one period.
3. Callback prepares the selected period subset and component families.
4. nRMS map figure draws only component markers with actual data.

Risky zones:

- Existing mode values and Dash IDs must remain compatible with current
  callbacks.
- Decade grouping should be deterministic on sorted positive periods and should
  tolerate incomplete buckets.
- Missing tipper handling must not hide real impedance components or valid
  partial tipper data.
- Files contain Russian UI labels; use minimal patches and run the encoding
  scan after edits.

Open questions:

- Exact decade label format should follow existing period label formatting if
  available; otherwise use a compact numeric range label.
- Whether decade buckets should be powers-of-ten ranges or consecutive groups
  of ten sorted periods needs confirmation from current implementation context.

Implementation checkpoint 2026-06-12:

- Added `By decades` / `По декадам` as a third nRMS map period mode.
- Reused the existing map period selector/index controls with dynamic labels:
  `Period` for single-period mode and `Decade` for decade mode.
- Decade buckets use powers-of-ten ranges based on positive observed periods;
  incomplete buckets are allowed.
- nRMS map traces are now skipped when a component has no finite values, so
  absent tippers no longer draw empty square/circle markers.
- Added focused tests for decade map filtering and missing-tipper map traces.
- Validation:
  `python -m py_compile mtvis\sections_plotting.py mtvis\callbacks\analysis_callbacks.py mtvis\layout\main_layout.py tests\test_sections_plotting.py`;
  `python -m pytest -q tests\test_sections_plotting.py` (22 passed);
  `python tools/scan_text_encoding.py --root mtvis`;
  `python -c "import mtvis.app; print('ok')"`.

Latest note 2026-06-12 - FEMTIC/UI polish:

- Scope now includes Russian UI label wiring for selected Visualization, nRMS,
  and 2D-slice controls; keys are stored in `mtvis/app.py` and passed into
  `build_app_layout()` / `build_slice_tab_layout()`.
- nRMS `Каждый период` for FEMTIC uses tolerant period grouping so rounded
  FEMTIC result periods match observed periods.
- 2D profile heatmap now normalizes FEMTIC Z edges to depth below the nearest
  zero-surface node. Real checked case:
  `result_0_iter7.vtk` from `sung_iter7` has `Z=-114.681..126.625 km` with
  surface at `0.0`; 2D depth now becomes `0..126.625 km` and above-surface
  cells are skipped.
- Current risky zone: 2D FEMTIC datasets where negative Z is not air/elevation
  need visual confirmation because the heatmap intentionally drops layers above
  the zero-surface for depth plotting.
- Current open 3D-axis question: Z title X offset is affected by rotated VTK
  text bounding-box geometry. If exact visual offset is needed, implement
  bounding-box edge alignment for the Z title rather than tuning
  `z_label_offset` / `label_scale` constants.

Minimal scope:

- `mtvis/layout/main_layout.py`
- `mtvis/callbacks/visualization_callbacks.py`
- `mtvis/vtk_render.py`
- `mtvis/plotly_views.py`
- `mtvis/layout/slice_tab_layout.py`
- `mtvis/callbacks/analysis_callbacks.py`
- `mtvis/sections_plotting.py`
- `mtvis/io_parsers.py`
- `tests/test_sections_plotting.py`
- targeted tests for parser/VTK/callback helpers if existing structure supports
  them

Main subsystem changes:

1. Visualization tab:
   add a resistivity upper-threshold air/cell masking control, revise 3D axis
   labels/placement, update colorbar title, and add limited axis typography/tick
   controls.
2. 2D slices tab:
   add manual max-depth control with core-crop default and add enabled-by-default
   air-cell hiding.
3. RMS/convergence tab:
   extend ModEM log upload to support FEMTIC `.cnv`, multiple uploaded files,
   file-based coloring, legends, and optional FEMTIC alpha labels.
4. Profile heatmap stabilization:
   keep 1:1 X/Y scale, responsive graph height, manual-profile trim/rebase, and
   Plotly center/range handling to remove blank tails.

Risky zones:

- 3D axes may depend on Plotly scene-axis limitations; some requested edge
  placement may need workarounds or a VTK/Plotly-specific compromise.
- Shared visualization masking must not mutate loaded model data; it should be a
  render-time filter.
- 2D slice default max depth should follow the existing core-crop algorithm
  without duplicating divergent depth logic.
- Multiple convergence files change the RMS plot color semantics and legend
  structure; existing single-file ModEM behavior must remain compatible.
- FEMTIC `.cnv` parsing needs confirmation against a real sample before locking
  field names and alpha extraction.
- Profile heatmap has competing constraints: physical 1:1 scale, responsive
  container sizing, manual profile trimming, and Plotly heatmap center/range
  semantics. Wide containers may still require graph-width sizing rather than
  X-range expansion.

Open questions:

- Whether the 300 Ohm-m threshold should hide cells with `rho >= threshold` only,
  or also treat non-finite/zero values as hidden.
- Whether X/Y label rename should also change internal coordinate names, or only
  display labels.
- Exact manual axis control set for the first pass: font size, tick step, tick
  length, axis-title standoff, and whether defaults are automatic.
- Whether multi-file convergence upload should allow mixed `.log` and `.cnv` in
  one plot or reject mixed formats.
- Default state for FEMTIC alpha legend naming.
- Whether the final manual-profile heatmap still needs CSS/layout width control
  based on `x_range / y_range` if Plotly continues to create blank right-side
  tails on real data.

Decisions clarified 2026-06-12:

- The 2D slices checkbox `Hide air cells` should copy the existing Visualization
  tab air-cell hiding behavior; it is not the same as the new high-resistivity
  threshold filter.
- Mixed convergence uploads are out of scope for the first pass: handle multiple
  `.log` files or multiple `.cnv` files, but not a mixed batch.
- 3D axes are custom Dash VTK geometry/text axes in `mtvis/vtk_render.py`
  (`create_publication_axes_system` and `create_axis_labels_3d`), so axis edge
  placement and text rotation should be implemented there, not through Plotly
  scene axis settings.

Implementation checkpoint 2026-06-12:

- Implemented the visualization, 2D slice, and convergence-file changes in the
  scoped files.
- Validation passed for py_compile, focused parser/VTK/plotting tests, Dash app
  import, and encoding scan.
- Encoding scan still reports pre-existing issues only in
  `docs/ai/ENCODING_RULES.md` and `docs/ai/ENVIRONMENT_LIMITS.md`.
- User-side visual checks remain needed for custom 3D axis face placement,
  vertical-axis text readability, default high-resistivity threshold behavior,
  2D core-depth default on real models, and FEMTIC alpha legend labels.
- Follow-up heatmap fixes added manual profile trim/rebase, cell-center heatmap
  coordinates, Plotly-derived X range, 1:1 scale lock on X-to-Y, 70% container
  graph height, and focused tests.
- Current validation: `python -m py_compile mtvis\sections_plotting.py tests\test_sections_plotting.py`;
  `python -m pytest -q tests\test_sections_plotting.py` (16 passed);
  `python tools/scan_text_encoding.py --root mtvis`.
- Remaining user-side visual check: real manual profile on
  `Modular_NLCG_047.rho/.dat` must confirm the right blank tail is resolved; if
  not, next minimal step is graph width from aspect ratio.

Current active scope: FEMTIC import integration for visualization, observed/model
data loading, RMS coordinate merge, air masking, and pseudo-section period
matching. Detailed checkpoint: `Active Revision 2026-06-03`.

Latest active note 2026-06-03 - ModEM `.dat` error-floor semantics:

- `dat-use-error-floor` now controls floor mechanics for all exported component
  families in `build_modem_data_from_stations`, not only impedance.
- Z keeps the existing geometric-mean base error and optional input-error floor.
- T and magnetic components now use their default absolute errors as floors only
  when the shared checkbox is enabled; with floor disabled, finite positive
  component errors are written directly and defaults are fallback-only.
- The generated ModEM `.dat` metadata header now writes `error_floor: ...`
  because the behavior is no longer impedance-only.
- `dat-use-error-ceil` remains impedance-only and is unchecked by default in the
  model-building UI.
- Open risk: decide whether old consumers need the previous
  `impedance_error_floor` header key preserved as compatibility metadata.

Текущая рабочая область: recommendation-driven adaptive D-Hexa mesh workflow.

## Active Revision 2026-09-10 - Adaptive D-Hexa planner

Implemented scope:
- `mtvis/dhexa_planner.py`
- `mtvis/femtic_export.py`
- `mtvis/callbacks/model_building_callbacks.py`
- `mtvis/layout/main_layout.py`
- focused planner/FEMTIC/layout tests

Pipeline:
1. Existing `_recommend_ws_parameters` and Regular preview remain the physical
   source of truth.
2. The planner treats current `dx/dy/dz`, outer extents, and core cell size as
   the reference resolution envelope.
3. It creates a coarser exact-domain initial X/Y mesh and nested dyadic
   CUBOIDS, retaining the existing Z coordinates and recommended depth.
4. The current FEMTIC exporter serializes CUBOIDS, runs the packaged binary,
   and reports both estimated and actual element counts.
5. Global CUBOIDS and future local `obs_site.dat` refinement remain separate.

Open checks:
- browser acceptance of the Regular/D-Hexa subview layout;
- real-survey comparison of the `dz <= lh` cuboid-depth rule;
- future observation-site refinement.

Do not add a second recommendation engine or tune physical depth/padding/core
resolution solely to improve D-Hexa reduction metrics.

## Goal

Добавить крупный блок анализа результатов инверсии:

- аналог `mtpy` `residual.plot_rms` для визуализации RMS/residual по станциям
- модельные кривые в блок `observed-curves`
- минимальные настройки визуализации кривых
- отдельный блок парсинга `Modular_NLCG.log` и графиков параметров по итерациям

Референсы для диагностики:

- notebook: `B:\Work\ModEM_read_output\mt_examples-main\notebooks\mtpy\14_modem_outputs.ipynb`
- example log: `B:\Work\GEMRC\Projects\SUNG-AMT-3D-inputs_ver1\ModEM\ver2_Z-W_0.2-0.2-1_500Ohmm\res\Modular_NLCG.log`
- environment module: `mtpy`

## Files In Scope

Минимальный ожидаемый scope, который нужно подтвердить перед кодом:

- `mtvis/layout/main_layout.py`
- `mtvis/callbacks/analysis_callbacks.py`
- `mtvis/mt_data_analysis.py`
- `mtvis/io_parsers.py`
- `mtvis/app_runtime.py`
- targeted tests for parsers/analysis callbacks if existing test structure supports this

Кандидаты, только если текущая реализация уже держит там нужные figure helpers:

- `mtvis/sections_plotting.py`
- `mtvis/plotly_views.py`

## Why These Files

- `main_layout.py`
  UI вкладок, controls, upload blocks, `dcc.Graph`, `dcc.Store`.

- `analysis_callbacks.py`
  callback orchestration для observed curves, pseudo-sections, profile heatmaps.

- `mt_data_analysis.py`
  вероятное место для расчета кривых, residual/RMS, подготовки данных для Plotly.

- `io_parsers.py`
  вероятное место для parser-only логики: ModEM `.dat` и `Modular_NLCG.log`.

- `app_runtime.py`
  общий runtime state для uploaded observed/modelled data, если текущие callbacks уже читают данные через runtime.

## Main Pipeline

1. Пользователь загружает observed `.dat`.
2. Пользователь загружает model response `.dat` или final/inversion response file.
3. Приложение хранит observed/modelled datasets в существующем runtime/state path.
4. В `observed-curves` появляются overlay-кривые observed vs modelled.
5. Пользователь выбирает preset компонент:
   - `Rhoxy+Rhoyx+PhaseZxy+PhaseZyx`
   - `Rhoxy+PhaseZxy`
   - `Rhoyx+PhaseZyx`
   - `Tx+Ty(Re+Im)`
   - `Tx(Re+Im)`
   - `Ty(Re+Im)`
   - `|Zxx|+PhaseZxx`
   - `|Zyy|+PhaseZyy`
6. Пользователь настраивает только базовые параметры:
   - высота одного сабплота
   - количество столбцов
   - размер шрифта
   - толщина линии
   - размер маркеров
7. Новый residual/RMS block строит summary, близкий по назначению к `mtpy` `residual.plot_rms`.
8. Новый NLCG log block читает `Modular_NLCG.log` и строит графики изменения параметров по итерациям.

## Entry Points To Verify

- layout IDs для текущей вкладки `observed-curves`
- callback, который сейчас строит observed curves
- структура parsed MT data в runtime/state
- parser path для ModEM `.dat`
- наличие существующих test fixtures для `.dat`
- фактический формат `Modular_NLCG.log`
- фактическое поведение `mtpy` notebook для `residual.plot_rms`

## Safe Change Zones

- добавление новых controls и graphs в analysis UI
- локальные parser helpers для `Modular_NLCG.log`
- локальные figure builders для observed/modelled overlays
- локальные figure builders для RMS/residual summaries
- targeted tests для parser-only logic

## Risky Change Zones

- изменение существующего формата runtime state для already-loaded observed data
- изменение parser behavior для существующих `.dat` workflows
- смешение observed data, model response data и model mesh data в одном state без явных names
- тяжелая отрисовка всех станций/периодов без downsampling или user-controlled layout
- callback cycles между upload state, controls и graph outputs
- копирование кода из `mtpy` напрямую вместо адаптации поведения

## What Not To Touch

Без явной причины не трогать:

- topo-aware `model-building` export path
- `mtvis/vtk_render.py`
- `mtvis/femtic_export.py`
- low-level 3D visualization coloring
- общий Dash wiring в `mtvis/app.py`, кроме случая, если новый callback group уже требует регистрации

Также не надо:

- перечитывать весь репозиторий ради этой задачи
- делать byte-to-byte копию `mtpy`
- менять public behavior существующих observed curves без необходимости

## Current Checkpoint 2026-05-15

Scope switched from topo-aware `model-building` export to inversion-result analysis.

Implemented first pass:

1. `observed-curves` now has controlled modes:
   single station,
   selected-station comparison,
   paginated grid.
2. Observed curves can overlay modelled curves from existing loaded `model_data`.
3. Added component presets and minimal style controls.
4. Added RMS residual block in the spirit of `mtpy` `Residual.plot_rms`.
5. Added parser and plots for `Modular_NLCG.log`.

Validation done:

- `python -m py_compile` for changed Python modules
- `python -m pytest -q tests\test_mt_data_analysis.py`
- `python -m pytest -q tests\test_app_runtime.py tests\test_mt_data_analysis.py`
- `python -m pytest -q tests\test_callbacks_utils.py`
- `python -c "import mtvis.app; print('ok')"`
- synthetic Plotly figure smoke test
- Dash startup/HTTP smoke test on `http://127.0.0.1:8053/`
- `python tools/scan_text_encoding.py --root mtvis`

Issue fixed during validation:

- New inversion RMS controls initially reused existing pseudo-section IDs
  `rms-min` / `rms-max`.
  They were renamed to `inversion-rms-*`.

Follow-up behavior change:

- Observed/modelled curves auto-render after `model.dat` / `obs.dat` upload status changes
  and after curve-control changes.
- The previous manual refresh button was removed.
- The curve viewer supports:
  obs-only,
  model-only,
  obs+model overlay.
- MCP/UI verification with synthetic uploads confirmed:
  auto-render,
  observed/modelled overlay,
  height control,
  RMS rendering,
  and `Modular_NLCG.log` rendering.
- Grid pagination now clamps page to the available range before selecting stations.
- Tipper presets now split real and imaginary parts into separate panes.
- Observed/modelled visibility checkboxes are available in the curve viewer.
- Compare mode keeps component color families distinct and uses station-specific shades inside those families.
- RMS-by-period is a grouped bar chart by period, closer to `mtpy`, instead of overplotted lines or separated line panes.
- RMS legends are local annotation legends near their own bar panels.
- Observed curve tick labels use Plotly `~g` trimmed plain numeric formatting.
- NLCG log plots have grid lines.

Next minimal step:

- Browser/UI verification with real `obs.dat`, `model.dat`, and `Modular_NLCG.log`.
- Tune RMS local legend annotation placement or observed-curve spacing only if the live UI is still hard to read.

## Active Revision 2026-05-29

Current task: refine the `observed-curves` viewer after the first large inversion-result analysis pass.

Minimal scope:

- `mtvis/layout/main_layout.py`
- `mtvis/callbacks/analysis_callbacks.py`
- `mtvis/sections_plotting.py`
- targeted tests for observed/modelled curve plotting if existing tests support this

Pipeline changes:

1. Rename the tab from `Набл. данные` to `Набл./мод. данные`.
2. Reorder the curve viewer controls into rows:
   - data visibility
   - visualization mode
   - mode-specific station/page controls
   - visualization settings
   - scale settings
   - component preset
3. Rename mode labels to:
   - `Один пикет`
   - `Выбор пикетов`
   - `Все пикеты`
4. Make `Все пикеты` the default mode.
5. Replace the old overplotted comparison behavior with selected-station grid behavior.
6. Add observed-only confidence/error bars.
7. Add figure-width, axis exponent-format, shared period range, and shared vertical range controls.

Decisions confirmed:

- Confidence intervals are shown only for observed data.
- Confidence intervals are Plotly error bars, not shaded bands.
- For `Все пикеты`, the common period range is calculated from all stations, not only the current page.
- Impedance magnitude controls should be labeled in the project's normalized impedance units `[mV/km]/[nT]`, unless parser inspection proves otherwise.

Risky zones:

- Dash callback cycles or missing component IDs after conditional UI changes.
- Incorrect use of `ComponentData.error` for derived values:
  apparent resistivity, phase, and magnitude need distinct error conversion.
- Shared axis ranges must not be calculated only from the current page in `Все пикеты`.
- Existing coordinate-based observed/modelled station matching must remain unchanged.
- Files with Russian UI text must be patched minimally and checked for encoding damage.

Open questions:

- Exact visual density of error bars on dense multi-station pages may need browser tuning.
- Manual vertical range controls may need follow-up labels if users expect SI impedance units instead of normalized ModEM/internal units.

## Active Revision 2026-06-02

Current task: move and extend RMS/nRMS analysis into a separate Dash tab, then refine `Modular_NLCG.log` plots.

Minimal scope:

- `mtvis/layout/main_layout.py`
- `mtvis/callbacks/analysis_callbacks.py`
- `mtvis/sections_plotting.py`
- `mtvis/mt_data_analysis.py` only for confirming `Modular_NLCG.log` parsed fields and nRMS semantics
- `mtvis/app_runtime.py` only if runtime wrapper signatures need to pass new plotting options
- targeted tests for RMS/NLCG plotting if existing tests support this

Pipeline changes:

1. Move the standalone inversion RMS block from `observed-curves` into a new `nRMS` tab.
2. Add nRMS figure controls for figure width/height, period-axis exponent format, map marker size/spacing, panel selection, summary mode, map period mode, period aggregation mode, color scale, and subplot spacing.
3. Allow RMS station summary to switch between transfer-function summary and per-component summary.
4. Allow RMS map to show either all-period component nRMS or one selected period.
5. Allow RMS-by-period to show decade averages by default, with an option for individual periods.
6. Refine `Modular_NLCG.log` figures: nRMS naming, axis ranges/scales, visible axes, optional nRMS-only view, and width/height controls.
7. Add alternative nRMS map render modes:
   keep the existing component-offset square markers,
   add single selected-component bubble map,
   and add component small-multiple bubble maps.
8. Render component small-multiple bubble maps independently from the period/station panels when both are visible, so right-side chart layout does not change with map mode.

Risky zones:

- nRMS calculation must keep the existing observed/modelled station matching and period matching unchanged.
- Per-period map mode must not silently compare non-matching periods.
- Dense station/component map markers can become unreadable if marker spacing is too small or too large.
- Bubble-map radius/opacity must not imply interpolated continuous values; it remains station-centered discrete nRMS.
- Plotly subplot domains and legends can overlap when panel selection changes.
- `Modular_NLCG.log` contains several RMS/alpha-like values; parser conclusions must be stated explicitly.

Open questions:

- Alternative map mode decision:
  supplement component-offset square markers with station-centered bubble maps:
  a selected single component and component small multiples, both controlled by common circle radius/opacity settings.
- Exact `mtpy` parity should be confirmed against the local notebook/environment when available, without copying code directly.

## Open Questions

- Какой файл считать modelled response для overlay-кривых: отдельный ModEM response `.dat`, последний `Modular_NLCG_*.dat`, или пользователь выбирает явно.
- Нужно ли residual/RMS считать только по impedance, только по tipper, или по обоим, если данные есть.
- Нужна ли station selection/filtering в первом проходе или достаточно существующего выбора станций.
- Должен ли NLCG log загружаться отдельным upload control или автоматически искаться рядом с загруженными результатами.
- Какие именно параметры из `Modular_NLCG.log` считать обязательными для графиков, если формат стабильный, но количество итераций меняется.
# Active Revision 2026-06-03

Current task: integrate FEMTIC file import into the existing mtvis3d codebase using
the local integration notes at
`B:\Work\GEMRC\Projects\mtvis\FEMTIC_INTEGRATION\FEMTIC_INTEGRATION.md`.

Minimal scope:

- `mtvis/femtic_vtk_loader.py`
- `mtvis/femtic_obs_loader.py`
- `mtvis/femtic_csv_loader.py`
- `mtvis/vtk_render.py`
- `mtvis/io_parsers.py`
- `mtvis/callbacks/model_building_callbacks.py`
- `mtvis/layout/main_layout.py`
- `mtvis/callbacks/visualization_callbacks.py`
- `mtvis/sections_plotting.py`
- targeted FEMTIC and pseudo-section tests already copied into `tests/`

Pipeline changes:

1. Load FEMTIC rectilinear hexahedral `.vtk` models through the visualization
   grid upload while preserving the current VTK rendering pipeline.
2. Load FEMTIC `observe.dat` through the observed-data upload and keep ModEM
   `.dat` parsing unchanged by content detection.
3. Load one or more FEMTIC `result_*.csv` files through the model-data upload,
   aggregate calculated responses, and merge station coordinates from
   `observe.dat` when available.
4. Use observed data as a fallback station-marker source when calculated/model
   data has no coordinates.
5. Treat resistivity `>= 1e8` as air consistently for FEMTIC and ModEM
   visualization/masks/colorbar cleanup.
6. Cluster near-identical periods in pseudo-section period grids so FEMTIC
   observe/result precision differences do not create duplicate blank rows.

Risky zones:

- Existing ModEM `.rho/.ws/.dat` import behavior must remain unchanged.
- FEMTIC file axis rule is fixed: file X = northing, file Y = easting.
  Import must convert this to internal x = easting, y = northing before
  trusting marker/model alignment. FEMTIC export already follows this rule.
- `dcc.Upload(multiple=True)` changes callback value shapes and can break the
  existing single ModEM model-data path if not normalized carefully.
- CSV model responses have no coordinates until merged from FEMTIC observed
  data; RMS and markers must handle both load orders.
- Air threshold changes affect automatic colorbar limits and covariance masks.
- Files with Russian UI text must be patched minimally and checked for encoding
  damage.

Open questions:

- Recheck FEMTIC marker/model alignment in the browser after import-side X/Y
  conversion changes.
- Browser verification is still needed for upload UX, marker placement, camera
  framing, and crop-to-core behavior.
- Tetrahedral FEMTIC `.vtk` remains out of scope unless a real dataset requires
  it.

## Active Revision 2026-07-29 - FEMTIC observed/model pseudo-sections

Current task: stabilize FEMTIC `observe.dat` plus `result_*.csv` comparison and
manual-profile pseudo-sections on the Silchar DHEXA dataset.

Scope delta:

- `mtvis/femtic_obs_loader.py`
- `mtvis/callbacks/visualization_callbacks.py`
- `mtvis/sections_plotting.py`
- existing focused tests for those files

Pipeline changes:

1. Negative FEMTIC standard errors mark an absent complex component; the
   corresponding dummy values are discarded during observed-data import.
2. An observed dataset can be loaded without a VTK model; visualization status
   reports that model dimensions are unavailable instead of dereferencing
   `None`.
3. VTF-only stations use a canonical MT-equivalent `StaID`, derived from the
   dynamic MT/VTF block offset, so `observe.dat` and result CSV names agree.
4. Manual-profile rendering matches complete observed/model station sets
   before filtering the ordered stations to the selected corridor.

Confirmed state:

- Real Silchar `observe.dat` plus 30 `result_*_iter2.csv` files produce
  40 coordinate merges and 40 station pairs with no unmatched stations.
- A real narrow manual profile selects only its local stations without
  reporting the stations outside the corridor as unmatched.
- Raw pseudo-sections deliberately preserve missing values. On the full
  Silchar set, the common grid contains 71 periods for 40 stations and is
  sparse; no interpolation is currently applied.

Risky zones:

- Do not weaken global ModEM coordinate matching to solve FEMTIC identity
  issues; FEMTIC IDs must be canonicalized at import.
- Do not turn negative-error dummy components back into plotted values.
- Any future smoothing must remain an explicit display choice and must not
  extrapolate outside measured support or silently erase missing-data masks.

Open questions:

- Leave raw pseudo-sections unchanged unless the user requests a separate
  interpolated mode.
- If interpolation is requested, define how masked components and irregular
  station frequencies remain visible/auditable.

## Closed Revision 2026-08-29 - Canonical 2D profile slicing

Current state:

- The production pipeline is `mesh -> canonical cell-driven geometry -> cached
  display raster -> Plotly`.
- Rectilinear grids keep exact regular profile intervals. Unstructured tetra
  and DHEXA grids use canonical geometry that is independent of raster budget
  and sample distance.
- Zoom, depth, air visibility, style, and equal-axis changes reuse cached
  canonical geometry. The legacy point/ray sampler remains an explicit
  fallback/reference and is not used by normal tetra or DHEXA runs.
- The callback, `AppRuntime.create_profile_heatmap_plotly()`, and sections
  plotting call chain consistently forward the display viewport.

Next step:

- Start a new functional task. Do not continue redesign or cold-build
  optimization without a separate request.
