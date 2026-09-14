# Regular / D-Hexa branch ownership audit

Date: 2026-09-14. Scope: current working tree, including the uncommitted Phase-1 independent D-Hexa Z editor. Production and tests are read-only. This report is the only new artifact. No application server, browser, makeDHexaMesh, heavy mesh generation or test execution was used.

## 1. Executive summary and evidence

Regular and D-Hexa already own different horizontal realizations, earth Z editors, plans, generation buttons, downloads and statuses. They do **not** yet own independent physical/data/relief inputs. The remaining shared editable inputs are `dat-period-min/max`, density, impedance/tipper selection and errors, `ws-initial-resistivity`, `ws-depth-factor`, `ws-origin-easting/northing`, `use-topography-checkbox`, and import-time `topography-decimation`.

The principal coupling is `update_shared_physical_recommendations` → `shared-physical-recommendations-store` → Regular recommendation application and D-Hexa reference recommendations. The store contains source facts alongside edited physical configuration and calculated workflow targets. It must cease being joint runtime truth. Another coupling is `update_apparent_rho_figure`: changing `ws-rho-mode-select` writes the common initial resistivity, rather than only changing a graph.

Recommendation: **option B**, using the existing source metadata store as the source-only record, with `regular-recommendations-store` and `dhexa-recommendations-store`. Do not add a second physical source store containing the same facts. Keep one raw observation source and one full-resolution topography source; process them under two private configurations. Preserve existing helper formulas and numerical defaults.

Safest sequence: A data/period/error ownership, B rho/depth, C local origin, D relief processing, E remove transitional shared recommendations, F consolidate callbacks/provenance/cache, G horizontal D-Hexa controls. Branch recommendation projections and export freshness must be introduced during A–D as needed; waiting until E/F to isolate them would leave earlier phases incomplete.

Evidence labels: **P** = confirmed by current production source; **H** = historical project checkpoint, not newly executed; **T** = target design; **V** = future verification required. All current dependencies below are P unless marked otherwise. Numerical invariance after refactoring is a requirement, not an executed result of this audit.

Read first: `DHEXA_BUILDER_CURRENT_LOGIC.md`, including its Phase-1 checkpoint and ownership/algorithm sections; `REPO_MAP.md`, `DASH_CORE.md`, and relevant current HANDOFF checkpoints (Regular exact relief sampling, D-Hexa topology/provenance/performance, shared physical inputs, observation preparation). Historical descriptions of independent depth factor or spacing/5 are superseded by current source.

### Current source anchors

All callback function names below refer to [model_building_callbacks.py](../../mtvis/callbacks/model_building_callbacks.py). Current key lines: import 1382; shared physics 1671; D reference 1728; topo import 1766; coverage 1887; Regular recommendation application 2029; preview 2801; D Z recommendations 2898; D Z editing 2929; D plan 2972; active plan 3093; obs auto/custom/active 3123/3143/3184; actual metrics 3293; map 3369; slices 3469; apparent rho 4129; ModEM generation 4535; mixed FEMTIC generation 5111.

Other primary sources: [layout stores](../../mtvis/layout/main_layout.py#L3218); [physical formulas and recommendation builder](../../mtvis/model_building_helpers.py#L47); [station payload](../../mtvis/model_building_helpers.py#L1348); [projection](../../mtvis/io_parsers.py#L1003); [topography parser](../../mtvis/io_parsers.py#L219); [Regular mesh/relief](../../mtvis/io_parsers.py#L2236); [observation preparation](../../mtvis/io_parsers.py#L3476); [D planner](../../mtvis/dhexa_planner.py); [FEMTIC serializers](../../mtvis/femtic_export.py).

## 2. Current architecture and callback coupling graph

```mermaid
flowchart TD
  RAW[EDI / DAT upload contents and filenames] --> IMP[import_model_building_data_callback]
  IMP --> SRC[edi-stations-store + model-building-meta-store + source-kind]
  IMP --> RC[Regular controls / blocks]
  IMP --> DZ[D-Hexa Z controls / blocks]
  IMP --> DATA[Shared dat periods / data controls]
  PHY[Shared ws rho / depth factor / origin] --> SH[update_shared_physical_recommendations]
  DATA --> SH
  SRC --> SH
  SH --> PS[shared-physical-recommendations-store]
  PS --> RR[recalc_rho_dependent_recommendations]
  RR --> RC
  PS --> DR[update_dhexa_reference_parameters]
  SRC --> DR
  DR --> DP[dhexa-reference-parameters-store]
  DP --> DZR[recalc_dhexa_vertical_recommendations]
  DZR --> DZ
  DP --> PLAN[update_dhexa_plan]
  DZ --> PLAN
  SRC --> PLAN
  PLAN --> AUTO[dhexa-plan-store]
  AUTO --> ACTIVE[update_active_dhexa_plan / manual controls]
  ACTIVE --> AP[dhexa-active-plan-store]
  AP --> OS[obs auto/custom/active templates]
  SRC --> OS
  TOPO[Topo upload/path + shared decimation] --> TI[import_topography_xyz_callback]
  TI --> TG[topography-grid-store + meta]
  ENABLE[Shared relief enabled] --> PREV[build_preview_model_store]
  TG --> PREV
  RC --> PREV
  PHY --> PREV
  PREV --> RP[ws-preview-model-store]
  RP --> COVER[update_topography_coverage_for_current_model]
  COVER --> TM[topography-meta-store: includes Regular coverage]
  RAW --> MODEM[generate_ws_model_callback]
  RC --> MODEM
  DATA --> MODEM
  TG --> MODEM
  RAW --> FEM[generate_femtic_mesh_callback: routes two buttons]
  DATA --> FEM
  PHY --> FEM
  RC --> FEM
  AP --> FEM
  OS --> FEM
  TG --> FEM
  ENABLE --> FEM
  FEM --> OUT[Private downloads/statuses; D generated metrics]
  RP --> DISPLAY[Shared routed map/slices and total comparison]
  AP --> DISPLAY
  OS --> DISPLAY
  OUT --> STALE[D actual freshness display]
  AP --> STALE
  OS --> STALE
  TM --> STALE
  RP -. comparison only .-> STALE
  RM[ws-rho-mode-select] --> RHO[update_apparent_rho_figure]
  SRC --> RHO
  RHO --> PHY
```

One import legitimately writes both branches on source replacement. `generate_femtic_mesh_callback` legitimately routes downloads with `no_update` for the inactive branch, but reads genuinely common data/rho/relief inputs. Its declaration includes irrelevant Regular geometry States for D execution and irrelevant D plan/obs States for Regular execution. Declaration alone is not numerical coupling: D selects `active_dhexa_plan.initial_model/cuboids`; only Regular calls `build_preview_model_from_controls`.

Shared map/slice callbacks write a **presentation surface**, not either branch model. They select models by `mesh-strategy-tabs`; retain shared rendering code. Map guard uses first `triggered_id`, whereas slices inspect all triggered IDs. Coalesced events remain a presentation synchronization risk; do not interpret a suppressed redraw as independent physical state.

## 3. Inventory and classification A / B / C

A = source or source-derived metadata, replaced only by source events. B = reusable code; no owned editable state. C = workflow/presentation/cache runtime state. A store can contain both A and C fields; split that object, do not classify its mixture as permissible shared source. C presentation surfaces below are an explicitly justified display exception, not geometry truth.

Abbreviations: I import; S shared physics; R Regular recommendation application; D D reference/plan; P Regular preview; W ModEM generation; F mixed FEMTIC generation; O obs template chain; M routed map/slices; X actual metrics/compare. Exact reader/writer declarations for **every callback dependency** are in the final mechanically extracted ledger, including pattern IDs and display outputs.

| ID / store / object | Current owner | Current readers | Current writers | Regular dependency? | D-Hexa dependency? | User editable? | Raw/source-derived? | Mutable runtime state? | Should remain shared? | Should split? | Proposed Regular replacement | Proposed D-Hexa replacement | Notes / risks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| edi-upload contents/filename; model-building-dat-upload contents/filename | source, A | I,W,F | upload components | yes | yes | source replacement | raw text | source replacement only | yes | no | source reference | source reference | Export reparses active originals, not plotted curves |
| model-building-source-kind.data | source, A | error availability,W,F | I | yes | yes | by upload | source discriminator | source replacement only | yes | no | source reference | source reference | Last triggered upload chooses active type |
| edi-stations-store.data | source summary, A | S,R,D,P,O,M,rho graph,coverage,origin info,W | I | yes | yes | no | projected geometry/curves | replaced by import | yes | no | source-stations-store reference | same reference | No complete frequencies; no branch-local XY here |
| model-building-meta-store.data | source, A | S | I | yes | yes | no | raw period bounds/q10/signs/units | replaced by import | yes | no | source-metadata-store reference | same reference | Existing fields source-only; cannot supply active branch periods |
| dat-period-min.value | joint C | S,total label,W,F | I,user | yes | yes | yes | no | yes | no | yes | regular-period-min | dhexa-period-min | Mesh + exported frequency selection |
| dat-period-max.value | joint C | S,total label,W,F | I,user | yes | yes | yes | no | yes | no | yes | regular-period-max | dhexa-period-max | Padding and target depth |
| dat-periods-per-decade.value | joint C | total label,W,F | I,user | yes | yes | yes | no | yes | no | yes | regular-periods-per-decade | dhexa-periods-per-decade | Export only, not current mesh recommendation |
| dat-impedance-mode.value | joint C | W,F | user | yes | yes | yes | no | yes | no | yes | regular-impedance-mode | dhexa-impedance-mode | full/off_diagonal/none |
| dat-include-tipper.checked | joint C | W,F | user | yes | yes | yes | no | yes | no | yes | regular-include-tipper | dhexa-include-tipper | FEMTIC masks missing T even with impedance sections |
| dat-impedance-error-value.value | joint C | W,F | user | yes | yes | yes | no | yes | no | yes | regular-impedance-error-value | dhexa-impedance-error-value | 0.05 default |
| dat-tipper-error-value.value | joint C | W,F | user | yes | yes | yes | no | yes | no | yes | regular-tipper-error-value | dhexa-tipper-error-value | 0.02 default |
| dat-use-error-floor.checked / disabled | joint C | W,F | user / source availability | yes | yes | yes | no | yes | no | yes | regular-use-error-floor | dhexa-use-error-floor | Disabled for DAT; values still passed |
| dat-use-error-ceil.checked / disabled | joint C | W,F | user / source availability | yes | yes | yes | no | yes | no | yes | regular-use-error-ceil | dhexa-use-error-ceil | No independent numeric cap control |
| dat-include-magnetic.checked | Regular C | W | user | yes | no | yes | no | yes | no | no new D equivalent | regular-include-magnetic | absent | F explicitly uses include_magnetic=False |
| ws-initial-resistivity.value | joint C | S,P,W,F | I,user,update_apparent_rho_figure | yes | yes | yes | no | yes | no | yes | regular-initial-resistivity | dhexa-initial-resistivity | Plot mode is an additional physical writer |
| ws-rho-mode-select.value | graph with C physical side effect | rho graph → shared rho | user | yes | indirect yes | yes | no | yes | no physical sharing | yes side effect | regular-rho-mode-select | dhexa-rho-mode-select if same existing selection interaction is exposed | Can share pure statistic computation |
| ws-depth-factor.value | joint C | I,S | user | yes | yes | yes | no | yes | no | yes | regular-depth-factor | dhexa-depth-factor | Import currently reads one existing factor |
| ws-origin-easting / ws-origin-northing.value | joint C | S,P,W,F,core recalc,geo info | I,user | yes | yes | yes | no | yes | no | yes | regular-origin-easting/northing | dhexa-origin-easting/northing | Explicit local frame, not inferred CRS |
| shared-physical-recommendations-store.data | mixed A+C | R,D | S | yes | yes | indirect | mixed | yes | no | yes | regular-recommendations-store | dhexa-recommendations-store | Source facts remain in source metadata |
| topography-upload.contents/filename; path/big-file controls | source access, A | topo import | user source replacement | yes | yes | source access | raw text / external path | source replacement | yes | no | shared raw reference | same reference | Disk contents can change between reads |
| topography-decimation.value | joint C | topo import → both consumers | user | yes | yes | yes | no | yes | no | yes | regular-topography-decimation | dhexa-topography-decimation | Processing before source store loses resolution/edges |
| topography-grid-store.data | processed mixed A+C | P,W,F,M,coverage | topo import | yes | yes | indirect | processed/decimated/projected | yes | raw replacement only | yes processing | regular-relief config/derived results | dhexa-relief config/derived results | One source-topography-store at factor=1; do not duplicate raw grid |
| topography-meta-store.data | mixed A+C | W,F,M,X | topo import,Regular coverage | yes | yes | indirect | mixed | yes | source fields only | yes | regular-relief-meta-store | dhexa-relief-meta-store | Hash refers to processed axes/Z, not raw file bytes |
| use-topography-checkbox.checked | joint C | P,W,F,X,Regular air UI | user | yes | yes | yes | no | yes | no | yes | regular-use-topography-checkbox | dhexa-use-topography-checkbox | D reference plan remains relief-free |
| topography-sampling-mode, land-taper-{north,south,east,west}-cells | Regular C | P,W | user | yes | no | yes | no | yes | no | already private | regular-topography-* | absent | Reuse current Regular processing |
| topography-ocean-mode/resistivity/fix-threshold/station-position; air-resistivity | Regular C | P (except station-position),W | user | yes | no | yes | no | yes | no | already private | regular-topography-* | absent | D FEMTIC land-only; not a marine port |
| ws-cells-between-points; core sizes/counts/margins; pad first/factor/blocks X/Y | Regular C | core/recommendation/edit callbacks,P,W,F Regular path | I,user,Regular callbacks | yes | declaration only in F | yes | no | yes | no | already private | retain ws-* until optional mechanical rename | absent | D automatic divisor=3; Regular default=5 |
| ws-vertical-first/factor/blocks-store; count; pattern editor controls | Regular C | Regular editor,P,W,F Regular path | I,user,Regular recommendation/editor | yes | declaration only in F | yes (count display no) | no | yes | no | already private | retain ws-* | existing dhexa-vertical-* | No shared editable earth Z |
| ws-air-mode/first-cell/blocks-store and editor controls | Regular C | Regular air callbacks,P,W | user,Regular callbacks | yes | no | yes | no | yes | no | already private | retain ws-air-* | absent | FEMTIC air constructed by serializer, not this editor |
| ws-preview-model-store.data | Regular C | Regular info/air,W-related UI,M,X comparison,coverage | P | yes | display only | no | no | yes | display reads only | no | existing store | no geometry replacement | Contains material/relief/geometry, not shared source |
| dhexa-reference-parameters-store.data | D recommendation C | D Z recommendation,D plan | D reference callback | no | yes | not directly | no | yes | no | already private | absent | dhexa-recommendations-store | Already private realization but common physical parent |
| dhexa-vertical-first/factor/blocks-store and pattern controls | D C | D editor/plan | I,user,D Z callbacks | no | yes | yes | no | yes | no | already private | absent | retain existing IDs | Factor is default for add/remove, effective growth is in blocks |
| dhexa-plan-store / dhexa-active-plan-store; mode/manual table/centers/rotation | D C | D plan/manual/obs/F/M/X | D callbacks,user | no geometry | yes | manual controls yes | no | yes | no | already private | absent | retain | Cuboid center is not local absolute origin |
| obs-site-enabled/mode/custom-table; auto/active-template stores | D C | O,F,M,X | O,user | no | yes | controls yes | no | yes | no | already private | absent | dhexa-obs-site-* optional rename | “Shared template” means among D sites, not between workflows |
| femtic-topography-max-points/search-radius/epsilon | Regular export C | F Regular path | user | yes | no | yes | no | yes | no | already private | regular-femtic-topography-* | existing dhexa-topography-* | Two IDW configurations already separated |
| dhexa-topography-max-points/search-radius/epsilon | D export C | F D path,X | user | no | yes | yes | no | yes | no | already private | existing Regular controls | retain | N is nearest-point limit, not decimation |
| cov-create-enabled/smoothing-horizontal/vertical/iterations; model-export-basename | Regular export C | W | user | yes | no | yes | no | yes | no | already private | retain / regular-* | absent | Preserve .ws/.dat/.cov export |
| downloads, generation statuses/buttons; D generated metrics | branch C | user,X | W,F; D validation | branch | branch | buttons only | no | yes | no | already private | ws/dat/cov/femtic downloads/statuses | dhexa-package/status/metrics | Routed F returns inactive no_update |
| _DHEXA_GEOMETRY_CACHE / LOCK | D execution C | _run_make_dhexa_mesh_package | same wrapper / clear | Regular bypasses reuse | yes | no | no | yes | no joint cache | already D scoped | none | existing D cache | Process global; one entry; no source facts stored as workflow truth |
| map/slices/tab/label/basemap/station-label/raster/cuboid visibility/zoom/recenter | presentation C exception | M,user | render/recenter/style callbacks,user | display | display | display controls | no | yes | shared display surface justified | separate branch view preferences if strict preview ownership includes preferences | Regular view settings if persisted | D view settings if persisted | Never read figures to build meshes or observations |
| Pure recommendation/projection/parser/series/serializer helpers | B | I,R,D,P,W,F,O,M | none (fresh return values) | yes | yes | no | code | no workflow state | yes | no | same functions | same functions | Runtime injection/logging and executable runner are not pure helpers |

This table distinguishes actual dependencies from merely declared States. The exact ledger at the end resolves every reader/writer name, property and pattern ID; grouped families above are exhaustive ownership decisions, not prefix guesses.

## 4. Data and observation configuration

| Configuration | Currently shared? | Regular / ModEM reads? | D / FEMTIC reads? | Mesh recommendations? | Exported observations? | obs_site membership? | Target |
|---|---|---|---|---|---|---|---|
| Tmin/Tmax | yes | yes | yes | yes, S | yes | potentially via surviving frequencies | independent branch-period-min/max |
| periods per decade | yes | yes | yes | no | yes | potentially | independent branch-periods-per-decade |
| impedance mode | yes | yes | yes | no | yes | potentially | independent branch-impedance-mode |
| include tipper | yes | yes | yes | no | yes | potentially | independent branch-include-tipper |
| include magnetic | Regular only | yes | no | no | ModEM only | no D effect | regular-include-magnetic only |
| Z error fraction, floor, ceil | yes | yes | yes | no | yes | can affect valid section/data selection; verify boundary cases | independent branch-error controls |
| T absolute error | yes | yes | yes | no | yes | can affect valid T selection; verify boundary cases | independent branch-tipper-error |
| station inclusion/exclusion | no explicit editable selector found | source stations + data survival | source stations + data survival | all source stations today | selected valid data | exact final observe subset | Do not invent a new UI; future selector would be branch C |
| interpolation/extrapolation | common fixed policy, not editable state | regular log grid, no extrapolation | same preparer, no extrapolation | density no | yes | potentially | shared code, private args |
| input error override | common source-conditioned policy | ignore input errors for DAT | same | no | yes | boundary dependent | retain policy from shared source kind |
| wave signs / internal units | source metadata | yes | yes | no | yes | not intended selection | retain source A; conversion B |
| flatten/center/project station elevation; ocean seafloor | Regular policy/settings | yes | F does not pass Regular snapping controls | no physical recommendations | coordinates in ModEM .dat | D sites flat Z=0 | private Regular policy |
| FEMTIC owner element mode/control.dat | fixed export policy | Regular FEMTIC yes | yes | no | owner mode=-1 | no geometric selection | B default builder + private export result |

`generate_femtic_mesh_callback` prepares observations for **both FEMTIC routes** at lines 5325–5370: original source → `build_modem_data_from_stations` with common periods/errors/components, `use_edi_periods=False`, `interpolate_extrapolate=False` → `read_modem_content` → `build_femtic_observe_data_from_stations`. ModEM uses the same preparer in `generate_ws_model_callback`, with its Regular relief coordinate arguments. There is no persistent common full prepared-observation store today.

For FEMTIC, magnetic is forced off. No impedance and no selected tipper is an error. The observe builder is called with `include_tipper=(include_tipper or include_impedance)` to retain FEMTIC section/masking semantics. D obs sites are built from **indices returned by the final observe serializer**, not blindly from all source stations (5379–5389). UI automatic template/count and plotted sites use source stations and can therefore differ from actual exported membership. Phase A must retain the final selection rule and, if synchronizing UI membership, use D-owned prepared metadata rather than Regular preparation.

Floor/ceil disabled for DAT comes from `update_dat_error_checkbox_availability`; the generator still receives their checked values, while ignore-input flags change error computation. Keep this exact behavior during ownership migration. `dat-use-error-ceil` is a boolean enabling the computed cap, not a numeric maximum-error field. No separate editable preprocessing, extrapolation, wave-sign, frequency-list, component-per-station or station-exclusion control was found in this builder.

## 5. Resistivity, depth and numerical recommendations

One UI value, `ws-initial-resistivity`, initializes Regular `res_model` and is passed directly to `build_femtic_rectangular_meshgen(initial_resistivity=...)` on **both** routes (5292). D reference creation has `allocate_res_model=False`: it does not own a shared 3D material array. Sharing is the scalar field, not a material object.

`rho_ref=max(input_rho,1.0)` for valid ordinary recommendations; preserve the distinction from actual initial material rho, which can be positive below 1. `p(T,rho)=sqrt(rho*T/(2*pi*mu0))`, `mu0=4*pi*1e-7`. This is the project's penetration-depth formula, not conventional skin depth with an added sqrt(2).

Targets: padding per side `3*p(Tmax,rho_ref)`; depth `depth_factor*p(Tmax,rho_ref)` (factor default 4); first dz `max(round(min(p(Tmin,rho_ref),raw_q10)/5),1)` when q10 exists. Vertical count is the ceiling inverse geometric sum with recommended growth 1.2. Growth/count rounding and builder significant-digit rounding must remain unchanged. Tmax and rho affect padding/depth; depth factor affects depth, not padding; Tmin affects first dz and corresponding count, possibly capped by raw q10.

Callbacks assuming one rho: S, R, D reference, P, W, F, and apparent-rho graph. Apparent-rho graph computes per-period log means and then the exponentiated mean of those means for the chosen plot components, rounds to integer, and writes rho (4360). Import writes rho 100, while the graph later may overwrite it. This ordering is a migration risk and a current initialization behavior to capture before claiming default parity.

Split recommendation state: shared physical store → two branch recommendations; retain D reference realization as D-owned (rename to dhexa-recommendations-store or keep a separate D realization only if actual horizontal editing needs it). Regular currently has no full Regular recommendation store; it applies recommendations directly to controls/blocks. Export consumers are `modem_ws_model_to_string` after material allocation and the FEMTIC meshgen serializer's material line. Preserve existing air/ocean material rules in Regular and land-only FEMTIC handling.

## 6. Origin and coordinate ownership

The imported station store contains x/east and y/north aliases of projected absolute metric coordinates when geographic projection is available; DAT without usable lat/lon retains its source local frame and initializes origins to zero. Do **not** call all DAT XY absolute geographic coordinates. Source coordinates need an explicit frame/CRS designation.

Separate four quantities: source station projected east/north; editable branch absolute/local-frame center (`local_origin_east/north`, model `center_east/north`); branch model lower local corner (`model.origin[0:2]`); D cuboid center in FEMTIC X=north/Y=east. `_pick_node_safe_origin_shift` moves mesh nodes in local space, not source stations. Neither cuboid center nor shifted lower corner is an origin control replacement.

`ws-origin-easting/northing` presently drives both recommendations, Regular preview/export, D initial geometry and observation localization. `update_model_origin_geo_info` derives lat/lon from that edited center. In `_recommend_ws_parameters`, center lat/lon is obtained from projection and can correspond to the selected origin; treat current recommendation center fields as branch-derived, not automatically immutable survey center.

Keep source CRS inference and immutable projected source XY shared if computed in a fixed source frame. Current projection metadata is often reconstructed in helpers/models rather than fully persisted in model-building-meta-store; a target source record must preserve inferred CRS, frame type and raw frame transform. Changing branch origin must not reproject/overwrite source XY. Store or compute branch-local XY privately from the source and branch frame; no need for duplicate raw station arrays.

Regular relief estimates projected alignment from source stations and its model center. D `_prepare_dhexa_topography` copies the model, estimates alignment using that D model's EPSG/center, and exact-projects geographic nodes into fresh 2D east/north grids. Projected topography passes through without conversion; shared arrays must be read-only by convention. FEMTIC observe preparation uses the selected model EPSG/center and serializes local km with axis swapping; ModEM uses metric local coordinates and Regular mesh snapping/elevation policy. Splitting only UI origin while exporters still read ws origin/model center would create misalignment.

Risks: DAT frame ambiguity; source topo geographic inferred EPSG differing from station CRS; approximate projection fallbacks; two-step local subtraction; accidentally treating cuboid center as origin; using Regular coverage as D truth. Require translation/alignment round-trip tests, including nonzero distinct origins and DAT without lat/lon.

## 7. Relief chains and source-store ownership

### Regular chain

Shared upload/path text → parser/ASC conversion/regular-grid validation → **shared block-average decimation** → source geographic axis projection metadata → topography-grid-store. Shared enable plus Regular sampling/taper/ocean/material and air controls → `build_preview_model_from_controls` / `build_modem_ws_model_from_stations`. Geographic relief uses exact point reprojection to station/model CRS when available; fallback axes remain. Local alignment subtracts Regular relief center. Sampling is adaptive footprint aggregation or bilinear; geographic point path uses scattered-surface sampling. Both elevation and water depth are sampled. Positive land taper has four independently editable side counts. Ocean mode/resistivity/fix threshold governs water/material occupancy. Air blocks/first cell and relief fit govern added top layers; covariance distinguishes air/water.

Preview serializes the resulting geometry, relief/material metadata and arrays in ws-preview-model-store; map/slices/info read it. ModEM generation rebuilds from current controls and reparses originals. With relief it centers station XY into mesh cells and projects station Z to occupancy/elevation, supports seafloor, and otherwise flattens elevation. `.ws/.cov/.dat` therefore share the Regular model frame. Regular conforming FEMTIC export is a separate route: it builds via the existing preview helper with relief, strips added topo layers for earth mesh input, exports topo with Regular FEMTIC N/radius/epsilon and uses FEMTIC observation preparation. Its call does not forward all advanced Regular sampling/air/ocean controls used by preview/ModEM; preserving or correcting that semantic difference is separate from ownership migration.

### D-Hexa chain

The same already-decimated shared grid + shared enable → D generation only (the D reference plan is built without relief) → `_prepare_dhexa_topography` exact geographic node projection/alignment → serializer `topo.xyz` in local FEMTIC X=north/Y=east kilometres, positive-down elevation convention → TOPO section with private `dhexa-topography-max-points` (N), radius and epsilon → makeDHexaMesh input boundary. These three parameters control executable interpolation; they do not control raw decimation. No Regular taper, adaptive/bilinear setting, ocean handling, air resistivity/editor or station seafloor setting enters D geometry. Serializer rejects negative elevation/bathymetry (femtic_export.py:330). D obs_site Z remains flat 0 and the observe path does not apply Regular occupancy station-Z correction.

**Decimation is too early (P).** `_decimate_regular_grid` block-averages axes and Z, trims incomplete trailing blocks, and keeps original arrays only if the result would have fewer than two nodes per axis. Parser stores/hash-calculates post-decimation axes/Z (346–446); it does not retain full raw nodes in topography-grid-store. Branches cannot choose distinct resolutions from that store. Current content_sha256 is a processed-grid signature, not a raw upload hash. For migration parse once with factor=1 and call the same decimator privately with each branch factor. Preserve order: native-grid decimation before branch projection, sampling or serialization; moving averaging after projection would alter numbers.

| Store/source | Current contents and ownership | Target field movement |
|---|---|---|
| raw observation uploads | originals held in component contents/filenames; reparsed on export | remain one active source; stable source revision/reference avoids export/import disagreement |
| edi-stations-store | identities, lat/lon, source XY/Z, remote metadata, counts/component summaries, source apparent-rho curves; source-derived A | no editable fields currently need moving; never add branch station selection/local XY here |
| model-building-meta-store | raw min/max/count, raw q10, kind, internal units, wave signs and provenance | retain A; rename source-metadata-store optional, add fixed CRS/frame metadata if needed; selected periods belong to branches |
| topography-grid-store | processed axes/Z, decimation metadata, inferred projection, embedded station coverage | source-topography-store full native grid/reference; decimation/derived projected grids and coverage belong to branch relief |
| topography-meta-store | parser source facts + decimation resolution/hash + station coverage + Regular model coverage | source facts to source-topography-meta-store; processing metadata and model coverage to respective branch relief meta |
| shared-physical-recommendations-store | edited periods/rho/factor/origin + source q10/spacing + workflow targets | remove; source facts referenced from source metadata, each branch owns its recommendation results |

Move exact model-coverage fields: `model_x_min/max`, `model_y_min/max`, `covers_model_extent`, `clipped_model_cells_estimate`, `uncovered_model_sides`. Station coverage fields `station_x_min/max`, `station_y_min/max`, `covers_station_extent` may remain derived source diagnostics only when tied to full source frame; coverage after decimation or branch selection belongs to branch relief metadata. Current topo payload embedded meta and separate meta store diverge when coverage callback updates only the latter. Avoid two runtime authorities.

## 8. Every shared recommendation-store field

Consumers R = Regular recalc; D = D reference recalc then plan/metrics/obs and D Z recommendations. Both callbacks pass the physical dict to `_recommend_ws_parameters`; a field being copied through is distinguished from an effective geometry input below.

| Field | Source / formula | Regular consumer | D consumer | Source-only physical information? | Ownership |
|---|---|---|---|---|---|
| period_min | edited dat Tmin, valid source/fallback range if invalid | R first dz/count | D first dz/count/metrics | no | branch C |
| period_max | edited dat Tmax, valid source/fallback range if invalid | R padding/depth/count | D padding/depth/count/metrics | no | branch C |
| initial_resistivity | valid edited ws rho | R recommendation scalar; direct P/W/F field separately | D recommendation scalar; F direct field separately | no | branch C |
| rho_ref | max(valid rho,1) | R penetration formulas | D formulas/metrics | no | branch C |
| depth_factor | edited ws factor, valid or 4 | R target depth/copy | D target depth/copy/metrics | no | branch C |
| short_period_pd_q10 | import meta: station minimum component penetration at shortest valid raw ZXY/ZYX period, positive q10 | R first dz cap | D first dz cap | yes, as raw q10 | source A; branch result references it |
| station_spacing_m | median positive nearest-neighbour source distances; fallback 5000 | R spacing/core/pad realization | D divisor=3 core/pad realization | yes for fixed source station set/frame | source A; branch subset statistic becomes C |
| recommended_first_dz_m | round(min(p(Tmin,rho_ref),q10)/5), min1 | R editable first/count application | D Z initialization/application | no | branch recommendation C |
| target_depth_m | factor*p(Tmax,rho_ref) | R recommended count | D count/metrics | no | branch recommendation C |
| target_padding_each_side_m | 3*p(Tmax,rho_ref) | R padding counts | D padding/reference/cuboids/metrics | no | branch recommendation C |
| local_origin_east | edited center or rounded inferred source midpoint | R local geometry recommendation | D local geometry | no | branch C |
| local_origin_north | same | R local geometry recommendation | D local geometry | no | branch C |
| center_lat | projection-derived center, potentially edited local center | R returned metadata | D returned metadata | not necessarily | branch C here; distinct immutable survey center A allowed |
| center_lon | same | R returned metadata | D returned metadata | not necessarily | branch C here |

Target: model-building-meta-store (or optional source-metadata-store rename) is the sole source metadata record. Store raw q10/characteristic geometry there once; two recommendation callbacks consume source references plus private config. Do not retain shared targets just because they are calculated by a physical formula. `regular-recommendations-store` is a private recommendation snapshot; `dhexa-recommendations-store` can replace current dhexa-reference-parameters-store without an unnecessary third realization store. Each branch applies results to its own existing controls only.

## 9. Preview, stale, cache and Phase-1 Z

D generated metrics stores the complete plan, normalized obs template, topo provenance, actual count, input/output sizes, timings and geometry fingerprint (5600). Actual freshness compares **whole plan dict equality**, template equality and `_dhexa_topography_provenance`; Regular preview is read only after freshness is established to display total-vs-total comparison. Thus Regular Z/core/pad/advanced relief edits do not mark D stale through the comparison itself. Shared physical edits can change plan/metrics and mark D stale even when a rounded geometry value remains equal. Shared relief toggle/decimation/replacement can mark it stale through topo provenance.

Provenance uses enabled, source name, processed content hash, decimation, N/radius/epsilon. Disabled relief normalizes to `{enabled: False}`. Regular model-coverage changes in the same meta dict are **not** provenance fields, so they do not independently mark D stale. Coverage callback can trigger a redraw of metrics but is not the equality condition.

Gaps: density/errors/components do not occur in current actual freshness inputs; generated obs site membership/coordinates are not stored in its comparison except count/template. Changing these may require a different archive or obs_site geometry without showing stale until generation. Distinguish D geometry freshness (plan + final obs_site text + topo/executable) from D export/archive freshness (also observe.dat/control.dat/material/export config/source revision). No persistent explicit Regular generated-fingerprint/stale store exists; preview is recomputed and old download/status can remain. Target matrices below mark required future invalidation, not an existing Regular stale widget.

`_DHEXA_GEOMETRY_INPUT_NAMES` hashes meshgen.inp, obs_site.dat, topo.xyz and executable bytes. observe.dat/control.dat are intentionally excluded so geometry can be reused for data-only edits when sites remain equal. Material rho is serialized in meshgen and thus conservatively invalidates reuse today. Cache is process-global, lock protected, one retained temporary package; reuse enabled only for D. Regular calls the no-reuse path. It is a D execution cache, not a shared source/branch model cache. Do not introduce shared editable cache truth during F.

Phase 1 is confirmed structurally: Regular reads `ws-vertical-first`/blocks; D plan reads `dhexa-vertical-first`/blocks, makes a private parameter copy, overlays first/count/factor/blocks and builds a private reference. D editor uses `dhexa-pad-block-count/factor` patterns; Regular uses ws patterns. Effective growth lives in each block; total count is rendered, not a shared numeric input. D editing calls the existing `update_vertical_blocks_store(..., id_prefix="dhexa")` with D arguments; the reusable callback body reads callback context, so it is state-safe shared implementation, not strictly a pure helper. Redistribution and series construction are pure reusable code. Source import legitimately initializes both. Physics updates currently reset recommended first/count on **both**, preserving block factors and block number; origin updates can also trigger this broad recommendation application. No cross-editor read remains, but **full physical ownership is not yet independent**. Reuse this exact pattern: shared computation/implementation, private IDs/blocks and arguments, private recommendation input, copy before effective-value overlay, private downstream plan/preview.

## 10. Target architecture and explicit branch state maps

```mermaid
flowchart TD
  S[One raw EDI / DAT source + immutable source metadata] --> RCFG[Regular private config]
  S --> DCFG[D-Hexa private config]
  T[One full-resolution raw topo source] --> RREL[Regular private relief config / processing]
  T --> DREL[D private relief config / processing]
  RCFG --> RR[regular-recommendations-store]
  DCFG --> DR[dhexa-recommendations-store]
  RR --> RE[Regular own XY / Z / material / local frame]
  DR --> DE[D own reference XY / Z / local frame / cuboids]
  RREL --> RE
  DREL --> DX[D topo.xyz and generation inputs]
  RE --> RP[Regular preview / ModEM / conforming FEMTIC]
  DE --> DP[D plan / obs templates / FEMTIC observe and obs_site]
  DP --> DX
  RP -. read only .-> V[Routed display / comparison]
  DP -. read only .-> V
```

No editable config store is necessary merely to mirror every control. Private controls/blocks can remain canonical state; pack validated generation snapshots only where preview/export/freshness must consume identical values. Proposed snapshot names below are for that purpose, not a mandatory parallel state system.

### Regular branch

| Item | Target owner / concrete IDs |
|---|---|
| source references | active source revision + edi-stations-store/model-building-meta-store; source-topography-store reference |
| data config | regular-impedance-mode, regular-include-tipper, regular-include-magnetic |
| period config | regular-period-min/max, regular-periods-per-decade, regular-period-total |
| error config | regular-impedance-error-value, regular-tipper-error-value, regular-use-error-floor/ceil |
| rho / depth factor | regular-initial-resistivity, regular-depth-factor; regular rho graph writer if retained |
| origin / local XY | regular-origin-easting/northing; local coordinates derived in Regular model/export, optional regular-observation-meta-store |
| horizontal grid | existing ws core/margin/pad controls and stores, already Regular; no forced bulk rename |
| vertical grid | existing ws-vertical-first/factor/blocks-store and patterns |
| relief | regular-use-topography-checkbox, regular-topography-decimation; existing advanced controls optionally regular-prefixed; regular-relief-meta-store |
| material | existing Regular model res_model/covariance, private air/ocean settings |
| preview | ws-preview-model-store; branch view preferences if persisted; routed shared rendering surface allowed |
| export state | existing ws/dat/cov/femtic buttons/download/status; regular-export-snapshot/fingerprint if freshness tracking introduced; existing cov/basename and Regular FEMTIC IDW |
| recommendations | regular-recommendations-store from only Regular config + source facts |

### D-Hexa branch

| Item | Target owner / concrete IDs |
|---|---|
| source references | same immutable source references/revision, not duplicate raw arrays |
| data config | dhexa-impedance-mode, dhexa-include-tipper; no invented magnetic export |
| period config | dhexa-period-min/max, dhexa-periods-per-decade, dhexa-period-total |
| error config | dhexa-impedance-error-value, dhexa-tipper-error-value, dhexa-use-error-floor/ceil |
| rho / depth factor | dhexa-initial-resistivity, dhexa-depth-factor |
| origin / local XY | dhexa-origin-easting/northing; initial_model center and D prepared observations |
| horizontal reference | current automatic spacing divisor3/core margins/pad policy; Phase G private dhexa-horizontal-* controls, only after ownership clean |
| vertical grid | retain dhexa-vertical-first/factor/blocks-store and patterns |
| cuboids | retain dhexa-mode/manual-cuboids-table/center/rotation; plan-store and active-plan-store |
| obs_site | existing obs-site-* controls/templates are already D; optional dhexa-obs-site-* rename; D final observation membership metadata |
| relief | dhexa-use-topography-checkbox, dhexa-topography-decimation, existing D N/radius/epsilon; dhexa-relief-meta-store |
| FEMTIC export | existing D button/package/status/generated-metrics; private validated export snapshot/provenance; preserve owner mode and conversions |
| preview/state | D plan/active plan, private view preferences; shared routed renderer reads D only for D presentation |
| recommendations | dhexa-recommendations-store replaces/reference-parameters-store using only D config + source facts |

## 11. Strict shared whitelist

**Shared raw source:** active original EDI/DAT contents and filenames; original station identities/raw frequencies/components/errors/signs; full native topo grid or a stable raw source reference. A disk path is not immutable content: bind any cached source to captured content/signature and explicit source replacement.

**Shared source metadata:** original period bounds/count; original raw q10 (calculated from raw shortest-period off-diagonal data, unaffected by chosen Tmin/errors/rho); fixed inferred source CRS/frame/transform; fixed-frame projected station coordinates; source station characteristic geometry/nearest-neighbour statistic; raw topo source hash, dimensions/native axes/CRS and source-only diagnostics. Raw q10 stays shared because current formulas deliberately use all raw stations; recomputing it for selected periods/components would be a numerical policy change. If branch selection is later introduced, any subset-dependent q10/geometry belongs to that branch. Source CRS is shared inference, not an editable model-frame setting. Source center lat/lon must have a separate name from branch-origin lat/lon.

**Shared pure helpers:** `_penetration_depth_m`, `_positive_quantile`, `_short_period_station_penetration_depths`, `_recommended_vertical_first_m`, `_recommended_target_depth_m`, `_recommend_ws_parameters` (same optional argument can receive a private physical dict); period-grid recommendation/log-grid helpers; parsers/decimator; projection/alignment helpers; geometric-series/block coercion/redistribution and vertical editor helpers; allocation-free reference geometry helpers; planner/validation/serializer and unit/sign conversions; preview serialization/deserialization; plotting calculations with fresh return values. I/O/executable runner and runtime injection are reusable code but **not pure**: share implementation only with explicitly D/Regular-owned arguments/results/cache.

**Display-only cross-branch reads:** Regular total cells in D actual comparison; routed map/slices and strategy label; one common basemap and source station/raw-topo display; comparison warnings. They may modify the common figure, never model/config/recommendation/export/freshness inputs. If “own preview state” includes zoom/preferences, store those separately; one rendered viewport can still be shared. No geometry may depend on the other branch total, figure or tab.

Nothing else is whitelisted as joint mutable workflow state.

## 12. Initialization semantics

Current: last triggered EDI/DAT upload selects kind, parses/projects/sorts station data, calculates Regular recommendations at rho100/divisor5 using the **current shared depth factor**, writes source records and shared periods/density, initializes both Z editors from identical values. The rho graph then can write a data-derived rho. Derived recommendation callbacks subsequently update both branch realizations. Failed import clears source station/meta state but leaves many editor values as no_update; generators must not accept them as a valid previous dataset.

Target: one source event/revision → derive source facts once → each branch independently computes its initial recommendations using its own existing depth factor/default policies → initialize each private control set. Preserve existing defaults and source/error availability rules; capture graph-rho ordering in parity checks. A source event can legitimately initialize both branches, but never initialize D from current Regular edits. Reimport still reinitializes mesh/rho/period recommendations as today; existing errors/relief settings that import does not write remain owned/preserved. No Reset/Restore buttons are proposed.

New EDI/DAT: replace active raw source, invalidate both derived previews/exports, update source metadata, initialize each branch separately. Source type changes by new upload: same rule plus independent error-checkbox availability and source-unit/sign policy. Inactive uploaded content must not become export source accidentally. New topo: replace shared full-resolution source and invalidate enabled branch relief/export results; preserve each branch's enable, decimation, sampling/IDW/air/ocean configuration (current topo import does not reset workflow enable/settings). Source-only raster auto-show can remain a display action. Disabled branch output may remain numerically unchanged while source reference revision advances. CRS inference change caused by source replacement: replace source frame metadata, recompute both branch frame-derived outputs; initialize origins by existing source-import rules. No independent editable CRS selector is invented. Never silently reinterpret an old local DAT origin as UTM.

## 13. Current-vs-target change-impact matrices

Columns: RR/DR recommendations; RM Regular mesh/preview; DP D plan; RT/DT processed relief; MO ModEM observations/export; FO FEMTIC observe.dat; OS exported D obs_site; RS Regular stale; DS D stale. `Y` may recompute/change; `c` conditional on effective rounding, relief enabled, surviving data or selected sites; `–` no dependency; `n` no separate editable control exists today; `a` required archive invalidation, not necessarily geometric stale. Changes to export columns mean the **next export** changes, not automatic export execution. RS is `abs` today because no explicit Regular fingerprint/stale state exists. FO refers to D FEMTIC; Regular conforming FEMTIC follows Regular ownership in target and the shared data inputs today.

### CURRENT (P)

| Edit/event | RR | DR | RM | DP | RT | DT | MO | FO | OS | RS | DS |
|---|---|---|---|---|---|---|---|---|---|---|---|
| upload new EDI/DAT | Y | Y | Y | Y | c | c | Y | Y | c | abs | c |
| Regular Tmin (dat shared) | Y | Y | c | c | c | – | Y | Y | c | abs | c |
| D Tmin | n | n | n | n | n | n | n | n | n | abs | n |
| Regular Tmax (dat shared) | Y | Y | c | c | c | – | Y | Y | c | abs | c |
| D Tmax | n | n | n | n | n | n | n | n | n | abs | n |
| Regular rho (ws shared) | Y | Y | Y | c | c | – | Y | – | c | abs | c |
| D rho | n | n | n | n | n | n | n | n | n | abs | n |
| Regular depth factor (shared) | Y | Y | c | c | c | – | c | – | c | abs | c |
| D depth factor | n | n | n | n | n | n | n | n | n | abs | n |
| Regular origin (shared) | Y | Y | Y | Y | c | c | Y | Y | Y | abs | Y |
| D origin | n | n | n | n | n | n | n | n | n | abs | n |
| Regular Z | – | – | Y | – | c | – | c | – | – | abs | – |
| D Z | – | – | – | Y | – | – | – | – | c | abs | Y |
| Regular horizontal settings | c | – | Y | – | c | – | c | – | – | abs | – |
| D horizontal settings (manual cuboid/center/rotation) | – | – | – | Y | – | – | – | – | c | abs | Y |
| Regular relief enable (shared) | – | – | Y | – | Y | Y | Y | – | – | abs | Y |
| D relief enable | n | n | n | n | n | n | n | n | n | abs | n |
| Regular relief decimation/settings | – | – | c | – | c | c* | c | – | – | abs | c* |
| D relief decimation/settings | – | – | – | – | – | c** | – | – | – | abs | c** |
| raw topo replacement | – | – | c | – | c | c | c | – | – | abs | c |

`c*`: decimation is shared and changes D; Regular advanced settings are private and do not. `c**`: independent D N/radius/epsilon exist and affect D only; independent D decimation does not exist. Private D automatic horizontal reference controls do not yet exist; manual cuboid controls above are current D horizontal edits. R horizontal cells-between recalculates recommendations directly without changing the common physical store; core/pad manual edits do not alter physical recommendations. FO stays unchanged for pure mesh/rho/relief edits except origin/local-coordinate changes: observe preparation does not receive D mesh occupancy. MO includes model/material export, so rho changes it even when ModEM data rows stay equal.

Current density/error/component edits (not extra requested matrix rows): RR/DR/RM/DP unaffected; both observation exports affected; OS may change; DS does **not** track those edits directly. Actual DS can change on source upload because plan/obs/topo snapshots differ, but full source content changes with identical snapshots can go undetected.

### TARGET (T)

| Edit/event | RR | DR | RM | DP | RT | DT | MO | FO | OS | RS | DS |
|---|---|---|---|---|---|---|---|---|---|---|---|
| upload new EDI/DAT | Y | Y | Y | Y | c | c | Y | Y | c | Y | Y/a |
| Regular Tmin | Y | – | c | – | c | – | Y | – | – | Y/a | – |
| D Tmin | – | Y | – | c | – | – | – | Y | c | – | Y/a |
| Regular Tmax | Y | – | c | – | c | – | Y | – | – | Y/a | – |
| D Tmax | – | Y | – | c | – | – | – | Y | c | – | Y/a |
| Regular rho | Y | – | Y | – | c | – | Y | – | – | Y | – |
| D rho | – | Y | – | c | – | – | – | – | c | – | Y/a |
| Regular depth factor | Y | – | c | – | c | – | c | – | – | c | – |
| D depth factor | – | Y | – | c | – | – | – | – | c | – | c |
| Regular origin | Y | – | Y | – | c | – | Y | – | – | Y | – |
| D origin | – | Y | – | Y | – | c | – | Y | Y | – | Y |
| Regular Z | – | – | Y | – | c | – | c | – | – | Y | – |
| D Z | – | – | – | Y | – | – | – | – | c | – | Y |
| Regular horizontal settings | c | – | Y | – | c | – | c | – | – | Y | – |
| D horizontal settings | – | c | – | Y | – | – | – | – | c | – | Y |
| Regular relief enable | – | – | Y | – | Y | – | Y | – | – | Y | – |
| D relief enable | – | – | – | – | – | Y | – | – | – | – | Y |
| Regular relief decimation/settings | – | – | c | – | c | – | c | – | – | c | – |
| D relief decimation/settings | – | – | – | – | – | c | – | – | – | – | c |
| raw topo replacement | – | – | c | – | c | c | c | – | – | c | c |

DS covers private mesh/archive snapshot freshness; geometry and archive must be distinguished so a data-only error change refreshes archive without needlessly regenerating unchanged mesh. Regular conforming FEMTIC is invalidated with Regular export state. Source events may invalidate both; branch edits never invalidate the sibling, even if comparison text rerenders.

## 14. Migration risks

| Risk | Severity | Concrete mitigation / verification |
|---|---|---|
| Multiple writers/allow_duplicate on initialized rho/first/blocks | HIGH | Audit import, graph and recommendation outputs together; preserve prevent_initial_call and deterministic source revision; test settled state, not only one callback invocation |
| Initialization ordering / stale recommendation applied after new import | HIGH | Couple source revision with private snapshots; reject obsolete source/config results; test source replacement during both update chains |
| Manual edits unexpectedly overwritten | HIGH | Keep current first/count refresh and factor/block preservation semantics within each branch; sibling inputs cannot trigger it; test origin/physics refresh explicitly |
| Mixed F routing uses wrong data/relief/rho config | HIGH | Two thin registrations with private States and reusable shared preparation body, or fully private routed inputs with explicit selection; test inactive outputs no_update |
| Origin/CRS/DAT/topo alignment | HIGH | Fixed source frame plus private model centers; coordinate/text round-trip and distinct-origin translation tests |
| Shared decimated topo loses source resolution | HIGH | Full native source, branch decimation before projection; native-grid parity, edge trimming, tiny-grid fallback and independent factors |
| Observation interpolation and final site selection | HIGH | Keep prepare→reparse→observe→returned-index selection; compare periods/errors/masks/site names/coordinates |
| Stale metrics omit data/source changes | HIGH | Separate private geometry vs archive signatures; track final site content and source revision; data-only tests |
| Shared store cleanup changes formulas/default fallbacks | MEDIUM | Preserve helper inputs, rho_ref clamp, q10 origin, rounding/divisors; no policy changes in same commit |
| Callback cycles through recommendations→editable controls | MEDIUM | Recommend from upstream config; downstream grid edits do not feed physical config; graph-only callbacks must not be joint rho writers |
| Duplicate meta authorities / coverage writes | MEDIUM | Source meta read-only after source load; branch coverage only in private derived meta; no Regular coverage input in D freshness |
| Preview synchronization/coalesced triggers | MEDIUM | All-trigger guard tests and active-tab rendering; branch figures must never affect geometry |
| Export buttons validate against wrong source/plan/template | MEDIUM | Branch validation snapshot references current source; invalid source clears effective results; retain private outputs |
| Global cache / locks / source re-import | MEDIUM | Keep D cache explicit and content keyed; verify Regular cannot write D retained entry; observe-only changes rebuild archive correctly |
| Tests implicitly encode shared architecture | MEDIUM | Update dependency assertions in future phases, retain numerical assertions; see future test plan |
| Display-only Regular totals | LOW | Keep cross-read after D freshness check; tests prove comparison never changes signatures |
| Mechanical naming churn | LOW | Rename actual shared controls first; already private ws/obs IDs can stay until meaningful UI work |

## 15. Phased refactor (not implemented)

Every phase changes only ownership unless explicitly stated. Production files affected: layout/main_layout.py, callbacks/model_building_callbacks.py; helpers only when extracting reusable existing computations requires it. No new library is needed.

| Phase / independent commit | Exact state / IDs | Callbacks affected | Expected numerical behavior | Required future tests | Risks / visible UI |
|---|---|---|---|---|---|
| A1 data/errors/period controls and export routing | split all dat shared controls to regular-/dhexa- names listed in §3; regular magnetic only; own period-total labels | import, error availability,total label,W,F | Identical values yield identical prepared periods/errors/masks/observe text; each export uses own config | Two-direction edit isolation; mixed route inactive outputs; source-kind availability; selected final observe indices/sites | HIGH F routing; visibly two private data panels. Independently committable with recommendation projection isolation in A2 or same atomic commit |
| A2 private period recommendation inputs | introduce regular-recommendations-store and dhexa-recommendations-store (or transitional D reference output); share rho/factor/origin temporarily only until B/C | S split projections,R,D reference,D Z/plan | Same Tmin/Tmax and common remaining defaults reproduce current recommendations; period edits change only owning branch | Tmin/Tmax each direction, raw q10 unchanged, capped/rounded cases and preservation | MEDIUM duplicate outputs; A must not finish with periods leaking through the old joint store. Can combine A1/A2 to guarantee complete period isolation |
| B rho + depth factor | regular-/dhexa-initial-resistivity and depth-factor; graph's rho writer branch-owned; private recommendation physical scalars | import,rho graph,R,D/P,W/F | Preserve input vs rho_ref clamp, depth/padding formulas, rho-derived material text and graph-initialized values | Distinct rho/factors, below1 rho, q10 cap, materials, settle import/graph sequence, preserve factors | HIGH initialization; visible private rho/factor fields. Independent after A |
| C origins/local coordinates | regular-/dhexa-origin-easting/northing; source fixed CRS/frame meta; private geo info and derived observation metadata | import,origin info,core recalc,R,D/P,W/F,topo alignment,M | Same origins identical local geometry/data; distinct origins only affect owning frame; no source XY mutation | EDI UTM and DAT local fixtures, translated topo/observe/site text, node-safe shift and axis mapping | HIGH alignment; private origin controls visible. Independent after B |
| D1 full-resolution topo source | source-topography-store/meta-store, parse factor1; existing factors initially applied per consumer | topo import,coverage,P/W/F,provenance | Native decimation before reprojection reproduces current processed grids/hash/text when factors equal | Block averaging/trailing edges/tiny-grid behavior/geographic exact point parity; memory/source immutability | HIGH source processing; independent preparatory commit if all existing consumers preserve current factor |
| D2 private relief configuration | regular-/dhexa-use-topography-checkbox and topography-decimation; regular-relief-meta-store/dhexa-relief-meta-store; retain private Regular advanced and each FEMTIC IDW | topo processing,Regular air UI,P/W/F,coverage,X,M | Same enable/factors/control values preserve Regular and D numerical results; private changes affect only respective processing | Separate enable/factors/N/radius/epsilon; Regular taper/ocean/air; D bathymetry rejection; disabled provenance; both origins | HIGH topo provenance; visible private relief enable/decimation. Independently committable after D1 |
| E recommendation-store cleanup | delete shared-physical-recommendations-store and transitional projections; source-only metadata plus two private recommendation stores | remaining S/R/D consumers,import,Z initialization | No changes to physical formulas; Regular divisor5/current edited divisor and D divisor3 unchanged | Dependency whitelist, per-field recommendation parity, no joint edited target store, manual factor/count preservation | MEDIUM; no necessary new UI. Independent once A–D consumers migrated |
| F callback/stale/cache cleanup | private validated export snapshots/signatures; existing D generated metrics/cache; source revisions and private relief provenance; remove irrelevant States | F registrations/body,X,validators,coverage,routed previews | Mesh text unchanged; correct archive stale and data-only cache reuse; comparison display still works | Independence across every field; coalesced trigger routing; final sites signature; inactive outputs; cache mocked, no heavy execution | HIGH stale/routing; no required new controls; stale messaging may become more accurate. Small separate commits by provenance/routing/display |
| G D horizontal UI | private dhexa-horizontal-* reference parameters and existing D plan controls | D recommendation/plan,F D path,M | Automatic defaults retain divisor3/margins5/pad1.35/planner guards; manual settings explicitly change D only | Default text/arrays parity, manual geometry/validation/isolation, obs policy and serialized air | MEDIUM new editor logic; visible D controls. Independent only after clean ownership |

Do not postpone freshness correctness for new private observations until F: A must bind exported membership/config to D state immediately; F can consolidate representation afterward. Similarly D must move provenance at the same time as decimation. Keep pure code shared; two callback registrations do not justify two copies of the preparation/serialization algorithms.

## 16. Future test plan and independence definition

Tests are designed here, **not added or run**. Use current focused suites: test_dhexa_callback_state.py (dependency/routing/stale), test_dhexa_vertical_editor.py (AST callback bodies/editor/import), test_model_building_helpers.py (recommendation/preview/cache/alignment), test_io_parsers.py (mesh/observation/relief), test_femtic_export.py (text/selection), existing layout/planner tests. Shared dependency assertions around callback-state:281–310 and helper tests `test_selected_periods_and_rho_update_shared_physical_targets` / `test_shared_physical_payload_is_reused_without_regular_grid_state` must become branch ownership assertions while retaining their numerical checks. Vertical tests' `_chain` currently intentionally starts from the shared callback and must be rewired to private physics inputs in B/E.

1. Parametrize **every editable field/pattern** in the ownership ledger, including apparent-rho mode's writer and relief toggles/factors, source-kind availability and manual cuboid/obs edits. Apply each Regular-only edit, settle all affected callbacks, assert D config/recommendation/plan/templates/prepared observations/export texts/provenance/signatures unchanged. Reverse direction for each D-only edit. Compare actual outputs, not only declared absence of IDs. Allow only display/comparison text to change.
2. Source load/replacement: both branches can initialize; source records unchanged by later edits. Test repeated EDI imports, EDI→DAT→EDI, DAT without lat/lon, failure and empty source. Capture settled rho after graph initialization and current manual depth-factor behavior. No obsolete snapshot can be exported.
3. Topo replacement: one native source/revision available to both, branch enable/decimation/advanced/IDW settings preserved, enabled derived outputs refreshed; disabled provenance stays normalized. Set factors 1 and >1 independently, then edit one and compare sibling outputs/source arrays byte-for-byte. Test trimmed edges, insufficient reduced nodes, exact geographic projection and projected-frame path.
4. Numerical parity: same source/settings reproduce current full recommendation dicts, reference dx/dy/dz/origin, serialized meshgen/topo/observe/obs_site texts, Regular material/covariance/data results. Include rho<1, missing q10, short-period q10 cap, invalid/default period/factor fallback, sparse components, zero/one/duplicate station cases and nearest-neighbour fallback discrepancies. Keep Regular default5 vs D3, rounding, Z growth, safe lh, auto Z-center and FEMTIC air unchanged.
5. Observation isolation: independently differing Tmin/Tmax/density/errors/components; verify frequency units/grid/interpolation/no extrapolation, source signs/units, masked components, ordered final station indices, exact obs_site names/coordinates matching final observe stations. No station without an exported observe section becomes a site. Templates remain shared only among D sites.
6. Origin/frame isolation: source projected XY immutable, origin A/B produce own local coordinates; topo/node and observation translations agree in each branch. Verify FEMTIC X=north/Y=east, m→km, flat D site Z; Regular snapping/elevation/ocean behavior unchanged.
7. Vertical reference pattern: independent first/growth/blocks/count edits, add/remove redistribution, combined triggers, preserve manual factors/block count on private physics refresh. Independent first/count editing must not refit depth automatically beyond current semantics.
8. Freshness/cache: compare private geometry and archive signatures; error-only edits with equal sites leave geometry hash reusable but invalidate archive; frequency/component changes that alter sites invalidate D geometry; source revision with equal geometry still refreshes archive. Mock executable/package boundary; no heavy generation needed. Regular-only edits leave D freshness/cache entry untouched; D-only edits leave Regular export snapshot untouched.
9. Callback graph: every non-source output has one branch owner; allowed duplicate writers are within that branch or explicit source initializer; no downstream editor→upstream recommendation cycle. Shared renderer/comparison reads cannot write either branch state. Inactive outputs no_update; combined events and tab changes select current branch model without resetting it.

Completion guarantee: for arbitrary permitted branch-only edit E, sibling canonical config **and all effective numeric/text outputs and freshness signatures** are invariant after callbacks settle. Source replacement is the only joint workflow reset event. Shared raw arrays/metadata are never mutated by branch processing. Default equivalence is checked against the current implementation before deleting transitional adapters.

## 17. Explicit answers to required questions

1. **Still shared editable state:** Tmin/Tmax/density; impedance/tipper selection/errors/floor/ceil; rho/depth/origin; relief enable/import decimation. The rho graph mode indirectly edits both through rho. Magnetic/covariance/advanced Regular relief and both Z editors are already private.
2. **Legitimate source sharing:** original active EDI/DAT observations, identities, source XY/Z/curves/raw metadata, raw topo, inferred fixed source CRS/frame, raw q10 and fixed-source geometry. Current decimated topo cannot be considered the final full raw source.
3. **Helpers:** physical/q10/recommendation, parsers/projection/alignment/decimation, series/block/editor, planners/validation/serializers/unit/sign/plotting helpers with private args and fresh outputs. Runner implementation can be reused but is not pure.
4. **Regular Tmin/Tmax changes D today?** Yes: common dat fields feed both physics and FEMTIC observe preparation; geometry effect may be capped/rounded but dependency is real.
5. **D data configuration changes Regular today?** There is no separately owned D data panel/config. Editing the common settings for D changes Regular's next observations/export and, for periods, recommendations.
6. **Rho one shared control?** Yes, ws-initial-resistivity; import/user/apparent-rho callback all write it; both material exporters read it.
7. **Depth factor shared?** Yes, ws-depth-factor through S and import.
8. **Origin shared?** Yes, ws-origin-easting/northing; D cuboid centers are different D-owned quantities.
9. **Relief enable shared?** Yes, use-topography-checkbox; D reference plan is nevertheless relief-free.
10. **Decimation too early?** Yes, parser block-averages/trims before common store and before branch projection; source resolution is not retained there.
11. **Shared errors?** dat-impedance-error-value, dat-tipper-error-value, dat-use-error-floor, dat-use-error-ceil. DAT ignore-input flags and source-dependent disabled controls are common policy; no separate numeric cap UI.
12. **Mixed stores?** shared-physical-recommendations-store and topography-grid/meta stores. model-building-meta-store is currently source-only; edi-stations-store is an incomplete source-derived summary, not selected branch observations.
13. **Replacement store?** Existing source metadata remains source-only; add private regular-recommendations-store and dhexa-recommendations-store (the latter can replace reference-parameters-store). No shared edited physical recommendation truth.
14. **Harmless display reads?** Regular FEMTIC total comparison in D actual metrics and shared routed map/slices/tab/presentation; no mesh input or signature depends on the other branch preview.
15. **Highest-risk callbacks?** Mixed generate_femtic_mesh_callback, multi-output import, update_apparent_rho_figure, shared physics/recommendation application, topo import/coverage/provenance and actual freshness; their state writers must migrate together.
16. **Incremental split without default changes?** Yes in principle, by private inputs/outputs with unchanged helpers/defaults/order and parity fixtures. Verified numerical equivalence is still future work; especially graph rho initialization, topo processing order and Regular FEMTIC advanced-control omission must be preserved explicitly.
17. **Independence guarantees?** Bidirectional invariance of sibling config/recommendations/geometry/relief/observations/sites/export/freshness/cache after every edit, immutable shared source, joint source reinitialization only, existing numerical parity, read-only comparison, correct callback settled-state behavior (§16).

### Shared helper arguments and non-store runtime objects

| Helper / object | Current callers / arguments crossing ownership | Classification and target |
|---|---|---|
| AppRuntime.read_uploaded_edi_batch/read_uploaded_modem_batch; decode_uploaded_text | I and both exports: active raw contents/filenames; parsers return fresh datasets | Reusable I/O/parser implementation; raw inputs A, returned export-processing objects private; AppRuntime visualization state is not mesh-builder canonical state |
| stations_to_store_payload / stations_from_store_payload | import creates source summary; R/D/P/O/M reconstruct fresh stations; W reconstructs geometry then reparses originals for data | B; payload A; no complete source frequencies in reconstructed stations |
| _recommend_ws_parameters | import,S,R,D reference: stations, default_rho, cells_between_points, local_origin_east/north, period_min/max, depth_factor, short_period_pd_q10, physical_recommendations | B formula implementation; all edited arguments and returned targets C per branch. The optional dict argument need not be duplicated/renamed to achieve private ownership |
| _build_recommended_reference_model | import map and D planner: stations, parameters, origin east/north; forwards geometry/blocks/rho to common mesh builder with allocate_res_model=False | B reusable geometry implementation; parameter dict and temporary arrays private. Import's map calculation is source-event initialization only |
| _build_preview_model_from_controls / build_modem_ws_model_from_stations | P,W,F Regular; D uses common mesh builder through reference helper: stations, own local frame/core/margins/pad/Z/rho; Regular additionally own topo/air/sampling/taper/ocean/material | B implementation, private return; D allocation-free path does not share Regular material arrays |
| project_stations_to_model_xy_m and alignment/projection helpers | import,origin info,recommendations,mesh,data,topo preparation: source stations, model_epsg, local origins/branch center | B; source fixed projected XY A; each call's local XY/center is branch C |
| read_topography_xyz_content / _decimate_regular_grid | common import currently passes edited factor; Regular/D consumers receive processed result | B parser/averager, input raw A; factor/results/projection metadata tied to processing C. Full-resolution source parse is source-only A |
| _prepare_dhexa_topography | F D path: shared processed topo, D model, fresh export stations, projection function | D-specific reusable code, no cross-state mutation; model/topo copies are private C processing; projected input is returned by reference and must not be mutated |
| make_log_period_grid / recommend_dat_period_grid; _interpolate_series_log_period | I/period label/ModEM preparer on both workflows: source frequencies + edited period bounds/density | B; original frequency metadata A; selected output grid/interpolated components C |
| build_modem_data_from_stations | W and both F routes: originals, branch periods/density/errors/components/local model center, source signs/units; W also Regular relief occupancy/coordinate flags | B shared implementation; prepared observations/text are private C; fixed source-kind error override remains common policy |
| read_modem_content → build_femtic_observe_data_from_stations | both F routes: private prepared text→fresh stations/sign/unit metadata, own component inclusion, owner mode=-1 | B; fresh prepared data/result.station_indices private C |
| build_femtic_rectangular_meshgen | both F routes: selected model, common rho today, topo and routed N/radius/epsilon, D-only cuboids | B; arguments become fully private except source references; meshgen/topo/material serialization result C |
| plan_obs_site_template; build_femtic_obs_site/minimal_obs_site | D template chain/F: D plan and source spacing; selected final prepared stations, own enabled/template; Regular gets minimal 0/0 | B; all templates/sites D C, never joint Regular state |
| _coerce_padding_blocks/_redistribute_padding_blocks/_split_counts_even; geometric-series builders | Regular and D editors/recommendations/reference: each branch block list/count/factor/first | B fresh computations; callback body update_vertical_blocks_store reused with private args and prefix, reads Dash context but no sibling controls |
| serialize/deserialize_preview_model; edge/core-bound helpers; draw_grid_slice/create_edi_map_figure | Regular preview and routed presentations; D model passed only on D tab | B transformations/rendering; serialized model C Regular; displayed figures presentation exception, not shared workflow truth |
| _dhexa_topography_provenance / _dhexa_geometry_fingerprint | D generated metrics/current comparison, D runner input texts/executable | Shared function code may remain; output/signature and cache D C, not raw-source metadata |
| configure_runtime injected projection/mesh functions and logger; register_model_building_callbacks helper bindings | app initialization binds implementations; callbacks use them | Reusable service/code references, no editable workflow data. Runtime injection/logger and callback context are not immutable source facts or pure functions; do not create two redundant logger/parser services |
| makeDHexaMesh executable / _run_make_dhexa_mesh_package | both F routes; input_files, D-only reuse flag; executable content enters D fingerprint | Shared executable/service implementation allowed, execution results and cache private. It is side-effecting, not Category-B pure geometry. No execution occurred in this audit |

Small-source caveat: `_recommend_ws_parameters` returns its early default dict before physical fields are added when there are insufficient usable projected points. Current shared callback may consequently store None for its 14-field projection, and downstream direct-key consumers can fail. Preserve/document existing behavior in parity tests rather than silently treating the ordinary multi-station formulas as universal; a robustness fix would be separate scope.

## 18. Exact callback dependency ledger

The following source-extracted ledger enumerates Inputs, States and Outputs for every registered callback in the model-building module, including display-only properties and pattern IDs. It is a declaration ledger; actual routed dependencies and ownership decisions are above. Function locations refer to the audited working tree, not historical HEAD.
| Callback / line | Inputs | States | Outputs |
|---|---|---|---|
| `update_dat_error_checkbox_availability` :1237 | `'model-building-source-kind'.data` | ? | `'dat-use-error-floor'.disabled`<br>`'dat-use-error-ceil'.disabled` |
| `import_model_building_data_callback` :1382 | `'edi-upload'.contents`<br>`'model-building-dat-upload'.contents` | `'edi-upload'.filename`<br>`'model-building-dat-upload'.filename`<br>`'edi-basemap-style'.value`<br>`'edi-station-label-mode'.value`<br>`'ws-depth-factor'.value` | `'model-building-graph'.figure`<br>`'edi-import-status'.children`<br>`'edi-stations-store'.data`<br>`'model-building-source-kind'.data`<br>`'model-building-meta-store'.data`<br>`'edi-recenter-target'.data`<br>`'edi-recenter-timer'.disabled`<br>`'edi-recenter-timer'.n_intervals`<br>`'ws-cells-between-points'.value`<br>`'ws-origin-easting'.value`<br>`'ws-origin-northing'.value`<br>`'ws-core-cell-size-x'.value`<br>`'ws-core-count-x'.value`<br>`'ws-margin-n-x'.value`<br>`'ws-margin-s-x'.value`<br>`'ws-pad-count-x'.children`<br>`'ws-pad-first-x'.value`<br>`'ws-pad-factor-x'.value`<br>`'ws-pad-blocks-x-store'.data`<br>`'ws-core-cell-size-y'.value`<br>`'ws-core-count-y'.value`<br>`'ws-margin-e-y'.value`<br>`'ws-margin-w-y'.value`<br>`'ws-pad-count-y'.children`<br>`'ws-pad-first-y'.value`<br>`'ws-pad-factor-y'.value`<br>`'ws-pad-blocks-y-store'.data`<br>`'ws-vertical-count'.children`<br>`'ws-vertical-first'.value`<br>`'ws-vertical-factor'.value`<br>`'ws-vertical-blocks-store'.data`<br>`'ws-initial-resistivity'.value`<br>`'dat-period-min'.value`<br>`'dat-period-max'.value`<br>`'dat-periods-per-decade'.value`<br>`'dhexa-vertical-first'.value`<br>`'dhexa-vertical-factor'.value`<br>`'dhexa-vertical-blocks-store'.data` |
| `update_shared_physical_recommendations` :1671 | `'edi-stations-store'.data`<br>`'model-building-meta-store'.data`<br>`'dat-period-min'.value`<br>`'dat-period-max'.value`<br>`'ws-initial-resistivity'.value`<br>`'ws-depth-factor'.value`<br>`'ws-origin-easting'.value`<br>`'ws-origin-northing'.value` | ? | `'shared-physical-recommendations-store'.data` |
| `update_dhexa_reference_parameters` :1728 | `'shared-physical-recommendations-store'.data`<br>`'edi-stations-store'.data` | ? | `'dhexa-reference-parameters-store'.data` |
| `import_topography_xyz_callback` :1766 | `'topography-upload'.contents`<br>`'topography-path-btn'.n_clicks`<br>`'topography-path'.n_submit`<br>`'topography-decimation'.value`<br>`'edi-stations-store'.data` | `'topography-upload'.filename`<br>`'topography-path'.value`<br>`'topography-big-file-checkbox'.checked` | `'topography-grid-store'.data`<br>`'topography-meta-store'.data`<br>`'topography-import-status'.children`<br>`'topography-import-stats'.children`<br>`'show-topography-raster-checkbox'.checked` |
| `toggle_topography_source` :1870 | `'topography-big-file-checkbox'.checked` | ? | `'topography-upload-block'.style`<br>`'topography-path-block'.style` |
| `update_topography_coverage_for_current_model` :1887 | `'topography-grid-store'.data`<br>`'edi-stations-store'.data`<br>`'ws-preview-model-store'.data` | ? | `'topography-meta-store'.data [duplicate]`<br>`'topography-import-stats'.children [duplicate]` |
| `update_model_origin_geo_info` :1916 | `'edi-stations-store'.data`<br>`'ws-origin-easting'.value`<br>`'ws-origin-northing'.value` | ? | `'ws-origin-lat-info'.children`<br>`'ws-origin-lon-info'.children` |
| `recalc_core_grid_from_cells_between_points` :1960 | `'ws-cells-between-points'.value` | `'edi-stations-store'.data`<br>`'ws-origin-easting'.value`<br>`'ws-origin-northing'.value` | `'ws-core-cell-size-x'.value [duplicate]`<br>`'ws-core-count-x'.value [duplicate]`<br>`'ws-pad-first-x'.value [duplicate]`<br>`'ws-core-cell-size-y'.value [duplicate]`<br>`'ws-core-count-y'.value [duplicate]`<br>`'ws-pad-first-y'.value [duplicate]` |
| `recalc_rho_dependent_recommendations` :2029 | `'ws-cells-between-points'.value`<br>`'shared-physical-recommendations-store'.data` | `'edi-stations-store'.data`<br>`'ws-pad-blocks-x-store'.data`<br>`'ws-pad-blocks-y-store'.data`<br>`'ws-vertical-first'.value`<br>`'ws-vertical-blocks-store'.data` | `'ws-pad-blocks-x-store'.data [duplicate]`<br>`'ws-pad-blocks-y-store'.data [duplicate]`<br>`'ws-vertical-first'.value [duplicate]`<br>`'ws-vertical-blocks-store'.data [duplicate]` |
| `update_padding_blocks_x_store` :2147 | `'ws-pad-blocks-x-add'.n_clicks`<br>`'ws-pad-blocks-x-remove'.n_clicks`<br>`{'type': 'ws-pad-block-count', 'axis': 'x', 'index': ALL}.value`<br>`{'type': 'ws-pad-block-factor', 'axis': 'x', 'index': ALL}.value` | `'ws-pad-blocks-x-store'.data`<br>`'ws-pad-factor-x'.value` | `'ws-pad-blocks-x-store'.data [duplicate]` |
| `update_padding_blocks_y_store` :2220 | `'ws-pad-blocks-y-add'.n_clicks`<br>`'ws-pad-blocks-y-remove'.n_clicks`<br>`{'type': 'ws-pad-block-count', 'axis': 'y', 'index': ALL}.value`<br>`{'type': 'ws-pad-block-factor', 'axis': 'y', 'index': ALL}.value` | `'ws-pad-blocks-y-store'.data`<br>`'ws-pad-factor-y'.value` | `'ws-pad-blocks-y-store'.data [duplicate]` |
| `update_vertical_blocks_store` :2293 | `'ws-vertical-blocks-add'.n_clicks`<br>`'ws-vertical-blocks-remove'.n_clicks`<br>`{'type': 'ws-pad-block-count', 'axis': 'z', 'index': ALL}.value`<br>`{'type': 'ws-pad-block-factor', 'axis': 'z', 'index': ALL}.value` | `'ws-vertical-blocks-store'.data`<br>`'ws-vertical-factor'.value` | `'ws-vertical-blocks-store'.data [duplicate]` |
| `render_padding_blocks_x` :2370 | `'ws-pad-blocks-x-store'.data` | ? | `'ws-pad-blocks-x-container'.children`<br>`'ws-pad-blocks-x-remove'.disabled`<br>`'ws-pad-count-x'.children [duplicate]` |
| `render_padding_blocks_y` :2388 | `'ws-pad-blocks-y-store'.data` | ? | `'ws-pad-blocks-y-container'.children`<br>`'ws-pad-blocks-y-remove'.disabled`<br>`'ws-pad-count-y'.children [duplicate]` |
| `render_vertical_blocks` :2406 | `'ws-vertical-blocks-store'.data` | ? | `'ws-vertical-blocks-container'.children`<br>`'ws-vertical-blocks-remove'.disabled`<br>`'ws-vertical-count'.children [duplicate]` |
| `toggle_air_editor` :2419 | `'use-topography-checkbox'.checked` | ? | `'ws-air-editor-block'.style` |
| `sync_air_mode_from_store` :2427 | `'use-topography-checkbox'.checked` | `'ws-air-blocks-store'.data` | `'ws-air-mode'.value` |
| `toggle_air_mode_ui` :2437 | `'ws-air-mode'.value` | ? | `'ws-air-auto-note'.style`<br>`'ws-air-blocks-buttons'.style` |
| `set_air_mode` :2459 | `'ws-air-mode'.value` | `'ws-air-blocks-store'.data`<br>`'ws-preview-model-store'.data`<br>`'ws-air-first-cell'.value` | `'ws-air-blocks-store'.data [duplicate]` |
| `render_air_blocks` :2486 | `'ws-air-blocks-store'.data`<br>`'ws-air-first-cell'.value` | ? | `'ws-air-blocks-container'.children`<br>`'ws-air-blocks-remove'.disabled` |
| `update_air_blocks_store` :2522 | `'ws-air-blocks-add'.n_clicks`<br>`'ws-air-blocks-remove'.n_clicks`<br>`{'type': 'ws-pad-block-count', 'axis': 'air', 'index': ALL}.value`<br>`{'type': 'ws-pad-block-factor', 'axis': 'air', 'index': ALL}.value` | `'ws-air-blocks-store'.data` | `'ws-air-blocks-store'.data [duplicate]` |
| `update_dat_total_periods_label` :2580 | `'dat-period-min'.value`<br>`'dat-period-max'.value`<br>`'dat-periods-per-decade'.value` | ? | `'dat-period-total'.children` |
| `update_ws_grid_info` :2615 | `'ws-preview-model-store'.data` | ? | `'ws-core-width-x-info'.children`<br>`'ws-core-total-count-x-info'.children`<br>`'ws-pad-width-x-info'.children`<br>`'ws-core-width-y-info'.children`<br>`'ws-core-total-count-y-info'.children`<br>`'ws-pad-width-y-info'.children`<br>`'ws-depth-z-info'.children`<br>`'ws-total-cells-info'.children`<br>`'femtic-total-cells-info'.children`<br>`'ws-topography-alignment-info'.children`<br>`'ws-air-info'.children` |
| `apply_deferred_map_recenter` :2739 | `'edi-recenter-timer'.n_intervals` | `'edi-recenter-target'.data`<br>`'model-building-graph'.figure` | `'model-building-graph'.figure [duplicate]`<br>`'edi-recenter-target'.data [duplicate]`<br>`'edi-recenter-timer'.disabled [duplicate]` |
| `build_preview_model_store` :2801 | `'edi-stations-store'.data`<br>`'ws-origin-easting'.value`<br>`'ws-origin-northing'.value`<br>`'ws-core-cell-size-x'.value`<br>`'ws-core-count-x'.value`<br>`'ws-margin-n-x'.value`<br>`'ws-margin-s-x'.value`<br>`'ws-pad-first-x'.value`<br>`'ws-pad-blocks-x-store'.data`<br>`'ws-core-cell-size-y'.value`<br>`'ws-core-count-y'.value`<br>`'ws-margin-e-y'.value`<br>`'ws-margin-w-y'.value`<br>`'ws-pad-first-y'.value`<br>`'ws-pad-blocks-y-store'.data`<br>`'ws-vertical-first'.value`<br>`'ws-vertical-blocks-store'.data`<br>`'ws-initial-resistivity'.value`<br>`'use-topography-checkbox'.checked`<br>`'topography-grid-store'.data`<br>`'ws-air-blocks-store'.data`<br>`'ws-air-first-cell'.value`<br>`'topography-sampling-mode'.value`<br>`'topography-land-taper-north-cells'.value`<br>`'topography-land-taper-south-cells'.value`<br>`'topography-land-taper-east-cells'.value`<br>`'topography-land-taper-west-cells'.value`<br>`'topography-ocean-mode'.value`<br>`'topography-ocean-resistivity'.value`<br>`'topography-ocean-fix-threshold'.value`<br>`'topography-air-resistivity'.value` | `'ws-cells-between-points'.value` | `'ws-preview-model-store'.data` |
| `recalc_dhexa_vertical_recommendations` :2898 | `'dhexa-reference-parameters-store'.data` | `'dhexa-vertical-first'.value`<br>`'dhexa-vertical-blocks-store'.data` | `'dhexa-vertical-first'.value [duplicate]`<br>`'dhexa-vertical-blocks-store'.data [duplicate]` |
| `update_dhexa_vertical_blocks_store` :2929 | `'dhexa-vertical-blocks-add'.n_clicks`<br>`'dhexa-vertical-blocks-remove'.n_clicks`<br>`{'type': 'dhexa-pad-block-count', 'axis': 'z', 'index': ALL}.value`<br>`{'type': 'dhexa-pad-block-factor', 'axis': 'z', 'index': ALL}.value` | `'dhexa-vertical-blocks-store'.data`<br>`'dhexa-vertical-factor'.value` | `'dhexa-vertical-blocks-store'.data [duplicate]` |
| `render_dhexa_vertical_blocks` :2945 | `'dhexa-vertical-blocks-store'.data` | ? | `'dhexa-vertical-blocks-container'.children`<br>`'dhexa-vertical-blocks-remove'.disabled`<br>`'dhexa-vertical-count'.children` |
| `update_dhexa_vertical_depth` :2957 | `'dhexa-plan-store'.data` | ? | `'dhexa-depth-z-info'.children` |
| `update_dhexa_plan` :2972 | `'dhexa-reference-parameters-store'.data`<br>`'edi-stations-store'.data`<br>`'dhexa-vertical-first'.value`<br>`'dhexa-vertical-blocks-store'.data` | ? | `'dhexa-plan-store'.data` |
| `update_manual_dhexa_editor` :3041 | `'dhexa-mode'.value`<br>`'dhexa-copy-auto'.n_clicks`<br>`'dhexa-add-level'.n_clicks` | `'dhexa-plan-store'.data`<br>`'dhexa-manual-cuboids-table'.data`<br>`'dhexa-center-x'.value`<br>`'dhexa-center-y'.value`<br>`'dhexa-center-z'.value`<br>`'dhexa-rotation'.value` | `'dhexa-manual-cuboids-table'.data`<br>`'dhexa-center-x'.value`<br>`'dhexa-center-y'.value`<br>`'dhexa-center-z'.value`<br>`'dhexa-rotation'.value` |
| `update_active_dhexa_plan` :3093 | `'dhexa-mode'.value`<br>`'dhexa-plan-store'.data`<br>`'dhexa-manual-cuboids-table'.data`<br>`'dhexa-center-x'.value`<br>`'dhexa-center-y'.value`<br>`'dhexa-center-z'.value`<br>`'dhexa-rotation'.value` | ? | `'dhexa-active-plan-store'.data`<br>`'dhexa-plan-summary'.children`<br>`'dhexa-manual-editor'.style` |
| `update_obs_site_automatic_template` :3123 | `'dhexa-active-plan-store'.data`<br>`'edi-stations-store'.data` | ? | `'obs-site-auto-template-store'.data`<br>`'obs-site-count'.children` |
| `update_obs_site_custom_editor` :3143 | `'obs-site-mode'.value`<br>`'obs-site-copy-auto'.n_clicks`<br>`'obs-site-add-level'.n_clicks` | `'obs-site-auto-template-store'.data`<br>`'obs-site-custom-table'.data` | `'obs-site-custom-table'.data` |
| `update_active_obs_site_template` :3184 | `'obs-site-enabled'.checked`<br>`'obs-site-mode'.value`<br>`'obs-site-auto-template-store'.data`<br>`'obs-site-custom-table'.data`<br>`'edi-stations-store'.data`<br>`'dhexa-active-plan-store'.data` | ? | `'obs-site-active-template-store'.data`<br>`'obs-site-summary'.children`<br>`'obs-site-custom-editor'.style` |
| `validate_dhexa_generation` :3259 | `'dhexa-active-plan-store'.data`<br>`'obs-site-enabled'.checked`<br>`'obs-site-active-template-store'.data` | ? | `'dhexa-generate-button'.disabled` |
| `update_dhexa_preview_label` :3266 | `'mesh-strategy-tabs'.value` | ? | `'dhexa-preview-label'.children` |
| `show_regular_export_controls` :3275 | `'mesh-strategy-tabs'.value` | ? | `'regular-export-controls'.style` |
| `update_dhexa_actual_metrics` :3293 | `'dhexa-generated-metrics-store'.data`<br>`'ws-preview-model-store'.data`<br>`'dhexa-active-plan-store'.data`<br>`'obs-site-enabled'.checked`<br>`'obs-site-active-template-store'.data`<br>`'use-topography-checkbox'.checked`<br>`'topography-meta-store'.data`<br>`'dhexa-topography-max-points'.value`<br>`'dhexa-topography-search-radius'.value`<br>`'dhexa-topography-epsilon'.value` | ? | `'dhexa-actual-metrics'.children` |
| `update_model_building_map_from_preview` :3369 | `'edi-stations-store'.data`<br>`'ws-preview-model-store'.data`<br>`'topography-grid-store'.data`<br>`'topography-meta-store'.data`<br>`'show-topography-raster-checkbox'.checked`<br>`'edi-station-label-mode'.value`<br>`'dhexa-active-plan-store'.data`<br>`'obs-site-active-template-store'.data`<br>`'dhexa-show-cuboids'.checked`<br>`'dhexa-show-obs-site'.checked`<br>`'mesh-strategy-tabs'.value` | `'edi-basemap-style'.value` | `'model-building-graph'.figure [duplicate]` |
| `update_map_style_only` :3434 | `'edi-basemap-style'.value` | `'model-building-graph'.figure` | `'model-building-graph'.figure [duplicate]` |
| `update_ws_slice_figures` :3469 | `'edi-stations-store'.data`<br>`'ws-preview-model-store'.data`<br>`'slice-zoom-core-chip'.checked`<br>`'edi-station-label-mode'.value`<br>`'dhexa-active-plan-store'.data`<br>`'mesh-strategy-tabs'.value` | ? | `'ws-slice-xy-graph'.figure`<br>`'ws-slice-xz-graph'.figure`<br>`'ws-slice-yz-graph'.figure`<br>`'ws-slice-xy-title'.children`<br>`'ws-slice-xz-title'.children`<br>`'ws-slice-yz-title'.children` |
| `override_slice_doubleclick_reset` :4009 | `'ws-slice-xy-graph'.relayoutData`<br>`'ws-slice-xz-graph'.relayoutData`<br>`'ws-slice-yz-graph'.relayoutData` | `'ws-slice-xy-graph'.figure`<br>`'ws-slice-xz-graph'.figure`<br>`'ws-slice-yz-graph'.figure`<br>`'ws-preview-model-store'.data`<br>`'slice-zoom-core-chip'.checked` | `'ws-slice-xy-graph'.figure [duplicate]`<br>`'ws-slice-xz-graph'.figure [duplicate]`<br>`'ws-slice-yz-graph'.figure [duplicate]` |
| `update_apparent_rho_figure` :4129 | `'edi-stations-store'.data`<br>`'ws-rho-mode-select'.value` | ? | `'ws-apparent-rho-graph'.figure`<br>`'ws-initial-resistivity'.value [duplicate]` |
| `generate_ws_model_callback` :4535 | `'ws-generate-button'.n_clicks` | `'edi-stations-store'.data`<br>`'ws-cells-between-points'.value`<br>`'ws-origin-easting'.value`<br>`'ws-origin-northing'.value`<br>`'ws-core-cell-size-x'.value`<br>`'ws-core-count-x'.value`<br>`'ws-margin-n-x'.value`<br>`'ws-margin-s-x'.value`<br>`'ws-pad-first-x'.value`<br>`'ws-pad-blocks-x-store'.data`<br>`'ws-core-cell-size-y'.value`<br>`'ws-core-count-y'.value`<br>`'ws-margin-e-y'.value`<br>`'ws-margin-w-y'.value`<br>`'ws-pad-first-y'.value`<br>`'ws-pad-blocks-y-store'.data`<br>`'ws-vertical-first'.value`<br>`'ws-vertical-blocks-store'.data`<br>`'ws-initial-resistivity'.value`<br>`'model-export-basename'.value`<br>`'dat-period-min'.value`<br>`'dat-period-max'.value`<br>`'dat-periods-per-decade'.value`<br>`'dat-impedance-error-value'.value`<br>`'dat-tipper-error-value'.value`<br>`'dat-use-error-floor'.checked`<br>`'dat-use-error-ceil'.checked`<br>`'dat-impedance-mode'.value`<br>`'dat-include-tipper'.checked`<br>`'dat-include-magnetic'.checked`<br>`'cov-create-enabled'.checked`<br>`'cov-smoothing-horizontal'.value`<br>`'cov-smoothing-vertical'.value`<br>`'cov-smoothing-iterations'.value`<br>`'model-building-source-kind'.data`<br>`'edi-upload'.contents`<br>`'edi-upload'.filename`<br>`'model-building-dat-upload'.contents`<br>`'model-building-dat-upload'.filename`<br>`'use-topography-checkbox'.checked`<br>`'topography-grid-store'.data`<br>`'topography-meta-store'.data`<br>`'ws-air-blocks-store'.data`<br>`'ws-air-first-cell'.value`<br>`'topography-sampling-mode'.value`<br>`'topography-land-taper-north-cells'.value`<br>`'topography-land-taper-south-cells'.value`<br>`'topography-land-taper-east-cells'.value`<br>`'topography-land-taper-west-cells'.value`<br>`'topography-ocean-mode'.value`<br>`'topography-ocean-resistivity'.value`<br>`'topography-ocean-fix-threshold'.value`<br>`'topography-ocean-station-position'.value`<br>`'topography-air-resistivity'.value` | `'ws-download'.data`<br>`'dat-download'.data`<br>`'cov-download'.data`<br>`'ws-generation-status'.children` |
| `generate_femtic_mesh_callback` :5111 | `'femtic-generate-button'.n_clicks`<br>`'dhexa-generate-button'.n_clicks` | `'model-building-source-kind'.data`<br>`'edi-upload'.contents`<br>`'edi-upload'.filename`<br>`'model-building-dat-upload'.contents`<br>`'model-building-dat-upload'.filename`<br>`'dat-period-min'.value`<br>`'dat-period-max'.value`<br>`'dat-periods-per-decade'.value`<br>`'dat-impedance-error-value'.value`<br>`'dat-tipper-error-value'.value`<br>`'dat-use-error-floor'.checked`<br>`'dat-use-error-ceil'.checked`<br>`'dat-impedance-mode'.value`<br>`'dat-include-tipper'.checked`<br>`'ws-cells-between-points'.value`<br>`'ws-origin-easting'.value`<br>`'ws-origin-northing'.value`<br>`'ws-core-cell-size-x'.value`<br>`'ws-core-count-x'.value`<br>`'ws-margin-n-x'.value`<br>`'ws-margin-s-x'.value`<br>`'ws-pad-first-x'.value`<br>`'ws-pad-blocks-x-store'.data`<br>`'ws-core-cell-size-y'.value`<br>`'ws-core-count-y'.value`<br>`'ws-margin-e-y'.value`<br>`'ws-margin-w-y'.value`<br>`'ws-pad-first-y'.value`<br>`'ws-pad-blocks-y-store'.data`<br>`'ws-vertical-first'.value`<br>`'ws-vertical-blocks-store'.data`<br>`'ws-initial-resistivity'.value`<br>`'use-topography-checkbox'.checked`<br>`'topography-grid-store'.data`<br>`'topography-meta-store'.data`<br>`'femtic-topography-max-points'.value`<br>`'femtic-topography-search-radius'.value`<br>`'femtic-topography-epsilon'.value`<br>`'dhexa-topography-max-points'.value`<br>`'dhexa-topography-search-radius'.value`<br>`'dhexa-topography-epsilon'.value`<br>`'dhexa-active-plan-store'.data`<br>`'obs-site-enabled'.checked`<br>`'obs-site-active-template-store'.data` | `'femtic-package-download'.data`<br>`'femtic-generation-status'.children`<br>`'dhexa-package-download'.data`<br>`'dhexa-generation-status'.children`<br>`'dhexa-generated-metrics-store'.data` |

### Exact per-property readers and writers

Ownership and proposed replacements for these properties follow the exhaustive families in ?3. Inputs trigger updates; States are sampled on their callback trigger. A declared routed State is not automatically an effective geometry dependency.

| ID / property | Current readers (Input/State) | Current writers (Output) |
|---|---|---|
| `'cov-create-enabled'.checked` | generate_ws_model_callback:4535 (State) | User/component or layout initial value; no callback writer |
| `'cov-download'.data` |  | generate_ws_model_callback:4535 (Output) |
| `'cov-smoothing-horizontal'.value` | generate_ws_model_callback:4535 (State) | User/component or layout initial value; no callback writer |
| `'cov-smoothing-iterations'.value` | generate_ws_model_callback:4535 (State) | User/component or layout initial value; no callback writer |
| `'cov-smoothing-vertical'.value` | generate_ws_model_callback:4535 (State) | User/component or layout initial value; no callback writer |
| `'dat-download'.data` |  | generate_ws_model_callback:4535 (Output) |
| `'dat-impedance-error-value'.value` | generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | User/component or layout initial value; no callback writer |
| `'dat-impedance-mode'.value` | generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | User/component or layout initial value; no callback writer |
| `'dat-include-magnetic'.checked` | generate_ws_model_callback:4535 (State) | User/component or layout initial value; no callback writer |
| `'dat-include-tipper'.checked` | generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | User/component or layout initial value; no callback writer |
| `'dat-period-max'.value` | update_shared_physical_recommendations:1671 (Input)<br>update_dat_total_periods_label:2580 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output) |
| `'dat-period-min'.value` | update_shared_physical_recommendations:1671 (Input)<br>update_dat_total_periods_label:2580 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output) |
| `'dat-period-total'.children` |  | update_dat_total_periods_label:2580 (Output) |
| `'dat-periods-per-decade'.value` | update_dat_total_periods_label:2580 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output) |
| `'dat-tipper-error-value'.value` | generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | User/component or layout initial value; no callback writer |
| `'dat-use-error-ceil'.checked` | generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | User/component or layout initial value; no callback writer |
| `'dat-use-error-ceil'.disabled` |  | update_dat_error_checkbox_availability:1237 (Output) |
| `'dat-use-error-floor'.checked` | generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | User/component or layout initial value; no callback writer |
| `'dat-use-error-floor'.disabled` |  | update_dat_error_checkbox_availability:1237 (Output) |
| `'dhexa-active-plan-store'.data` | update_obs_site_automatic_template:3123 (Input)<br>update_active_obs_site_template:3184 (Input)<br>validate_dhexa_generation:3259 (Input)<br>update_dhexa_actual_metrics:3293 (Input)<br>update_model_building_map_from_preview:3369 (Input)<br>update_ws_slice_figures:3469 (Input)<br>generate_femtic_mesh_callback:5111 (State) | update_active_dhexa_plan:3093 (Output) |
| `'dhexa-actual-metrics'.children` |  | update_dhexa_actual_metrics:3293 (Output) |
| `'dhexa-add-level'.n_clicks` | update_manual_dhexa_editor:3041 (Input) | User/component or layout initial value; no callback writer |
| `'dhexa-center-x'.value` | update_manual_dhexa_editor:3041 (State)<br>update_active_dhexa_plan:3093 (Input) | update_manual_dhexa_editor:3041 (Output) |
| `'dhexa-center-y'.value` | update_manual_dhexa_editor:3041 (State)<br>update_active_dhexa_plan:3093 (Input) | update_manual_dhexa_editor:3041 (Output) |
| `'dhexa-center-z'.value` | update_manual_dhexa_editor:3041 (State)<br>update_active_dhexa_plan:3093 (Input) | update_manual_dhexa_editor:3041 (Output) |
| `'dhexa-copy-auto'.n_clicks` | update_manual_dhexa_editor:3041 (Input) | User/component or layout initial value; no callback writer |
| `'dhexa-depth-z-info'.children` |  | update_dhexa_vertical_depth:2957 (Output) |
| `'dhexa-generate-button'.disabled` |  | validate_dhexa_generation:3259 (Output) |
| `'dhexa-generate-button'.n_clicks` | generate_femtic_mesh_callback:5111 (Input) | User/component or layout initial value; no callback writer |
| `'dhexa-generated-metrics-store'.data` | update_dhexa_actual_metrics:3293 (Input) | generate_femtic_mesh_callback:5111 (Output) |
| `'dhexa-generation-status'.children` |  | generate_femtic_mesh_callback:5111 (Output) |
| `'dhexa-manual-cuboids-table'.data` | update_manual_dhexa_editor:3041 (State)<br>update_active_dhexa_plan:3093 (Input) | update_manual_dhexa_editor:3041 (Output) |
| `'dhexa-manual-editor'.style` |  | update_active_dhexa_plan:3093 (Output) |
| `'dhexa-mode'.value` | update_manual_dhexa_editor:3041 (Input)<br>update_active_dhexa_plan:3093 (Input) | User/component or layout initial value; no callback writer |
| `'dhexa-package-download'.data` |  | generate_femtic_mesh_callback:5111 (Output) |
| `'dhexa-plan-store'.data` | update_dhexa_vertical_depth:2957 (Input)<br>update_manual_dhexa_editor:3041 (State)<br>update_active_dhexa_plan:3093 (Input) | update_dhexa_plan:2972 (Output) |
| `'dhexa-plan-summary'.children` |  | update_active_dhexa_plan:3093 (Output) |
| `'dhexa-preview-label'.children` |  | update_dhexa_preview_label:3266 (Output) |
| `'dhexa-reference-parameters-store'.data` | recalc_dhexa_vertical_recommendations:2898 (Input)<br>update_dhexa_plan:2972 (Input) | update_dhexa_reference_parameters:1728 (Output) |
| `'dhexa-rotation'.value` | update_manual_dhexa_editor:3041 (State)<br>update_active_dhexa_plan:3093 (Input) | update_manual_dhexa_editor:3041 (Output) |
| `'dhexa-show-cuboids'.checked` | update_model_building_map_from_preview:3369 (Input) | User/component or layout initial value; no callback writer |
| `'dhexa-show-obs-site'.checked` | update_model_building_map_from_preview:3369 (Input) | User/component or layout initial value; no callback writer |
| `'dhexa-topography-epsilon'.value` | update_dhexa_actual_metrics:3293 (Input)<br>generate_femtic_mesh_callback:5111 (State) | User/component or layout initial value; no callback writer |
| `'dhexa-topography-max-points'.value` | update_dhexa_actual_metrics:3293 (Input)<br>generate_femtic_mesh_callback:5111 (State) | User/component or layout initial value; no callback writer |
| `'dhexa-topography-search-radius'.value` | update_dhexa_actual_metrics:3293 (Input)<br>generate_femtic_mesh_callback:5111 (State) | User/component or layout initial value; no callback writer |
| `'dhexa-vertical-blocks-add'.n_clicks` | update_dhexa_vertical_blocks_store:2929 (Input) | User/component or layout initial value; no callback writer |
| `'dhexa-vertical-blocks-container'.children` |  | render_dhexa_vertical_blocks:2945 (Output) |
| `'dhexa-vertical-blocks-remove'.disabled` |  | render_dhexa_vertical_blocks:2945 (Output) |
| `'dhexa-vertical-blocks-remove'.n_clicks` | update_dhexa_vertical_blocks_store:2929 (Input) | User/component or layout initial value; no callback writer |
| `'dhexa-vertical-blocks-store'.data` | recalc_dhexa_vertical_recommendations:2898 (State)<br>update_dhexa_vertical_blocks_store:2929 (State)<br>render_dhexa_vertical_blocks:2945 (Input)<br>update_dhexa_plan:2972 (Input) | import_model_building_data_callback:1382 (Output)<br>recalc_dhexa_vertical_recommendations:2898 (Output)<br>update_dhexa_vertical_blocks_store:2929 (Output) |
| `'dhexa-vertical-count'.children` |  | render_dhexa_vertical_blocks:2945 (Output) |
| `'dhexa-vertical-factor'.value` | update_dhexa_vertical_blocks_store:2929 (State) | import_model_building_data_callback:1382 (Output) |
| `'dhexa-vertical-first'.value` | recalc_dhexa_vertical_recommendations:2898 (State)<br>update_dhexa_plan:2972 (Input) | import_model_building_data_callback:1382 (Output)<br>recalc_dhexa_vertical_recommendations:2898 (Output) |
| `'edi-basemap-style'.value` | import_model_building_data_callback:1382 (State)<br>update_model_building_map_from_preview:3369 (State)<br>update_map_style_only:3434 (Input) | User/component or layout initial value; no callback writer |
| `'edi-import-status'.children` |  | import_model_building_data_callback:1382 (Output) |
| `'edi-recenter-target'.data` | apply_deferred_map_recenter:2739 (State) | import_model_building_data_callback:1382 (Output)<br>apply_deferred_map_recenter:2739 (Output) |
| `'edi-recenter-timer'.disabled` |  | import_model_building_data_callback:1382 (Output)<br>apply_deferred_map_recenter:2739 (Output) |
| `'edi-recenter-timer'.n_intervals` | apply_deferred_map_recenter:2739 (Input) | import_model_building_data_callback:1382 (Output) |
| `'edi-station-label-mode'.value` | import_model_building_data_callback:1382 (State)<br>update_model_building_map_from_preview:3369 (Input)<br>update_ws_slice_figures:3469 (Input) | User/component or layout initial value; no callback writer |
| `'edi-stations-store'.data` | update_shared_physical_recommendations:1671 (Input)<br>update_dhexa_reference_parameters:1728 (Input)<br>import_topography_xyz_callback:1766 (Input)<br>update_topography_coverage_for_current_model:1887 (Input)<br>update_model_origin_geo_info:1916 (Input)<br>recalc_core_grid_from_cells_between_points:1960 (State)<br>recalc_rho_dependent_recommendations:2029 (State)<br>build_preview_model_store:2801 (Input)<br>update_dhexa_plan:2972 (Input)<br>update_obs_site_automatic_template:3123 (Input)<br>update_active_obs_site_template:3184 (Input)<br>update_model_building_map_from_preview:3369 (Input)<br>update_ws_slice_figures:3469 (Input)<br>update_apparent_rho_figure:4129 (Input)<br>generate_ws_model_callback:4535 (State) | import_model_building_data_callback:1382 (Output) |
| `'edi-upload'.contents` | import_model_building_data_callback:1382 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | User/component or layout initial value; no callback writer |
| `'edi-upload'.filename` | import_model_building_data_callback:1382 (State)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | User/component or layout initial value; no callback writer |
| `'femtic-generate-button'.n_clicks` | generate_femtic_mesh_callback:5111 (Input) | User/component or layout initial value; no callback writer |
| `'femtic-generation-status'.children` |  | generate_femtic_mesh_callback:5111 (Output) |
| `'femtic-package-download'.data` |  | generate_femtic_mesh_callback:5111 (Output) |
| `'femtic-topography-epsilon'.value` | generate_femtic_mesh_callback:5111 (State) | User/component or layout initial value; no callback writer |
| `'femtic-topography-max-points'.value` | generate_femtic_mesh_callback:5111 (State) | User/component or layout initial value; no callback writer |
| `'femtic-topography-search-radius'.value` | generate_femtic_mesh_callback:5111 (State) | User/component or layout initial value; no callback writer |
| `'femtic-total-cells-info'.children` |  | update_ws_grid_info:2615 (Output) |
| `'mesh-strategy-tabs'.value` | update_dhexa_preview_label:3266 (Input)<br>show_regular_export_controls:3275 (Input)<br>update_model_building_map_from_preview:3369 (Input)<br>update_ws_slice_figures:3469 (Input) | User/component or layout initial value; no callback writer |
| `'model-building-dat-upload'.contents` | import_model_building_data_callback:1382 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | User/component or layout initial value; no callback writer |
| `'model-building-dat-upload'.filename` | import_model_building_data_callback:1382 (State)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | User/component or layout initial value; no callback writer |
| `'model-building-graph'.figure` | apply_deferred_map_recenter:2739 (State)<br>update_map_style_only:3434 (State) | import_model_building_data_callback:1382 (Output)<br>apply_deferred_map_recenter:2739 (Output)<br>update_model_building_map_from_preview:3369 (Output)<br>update_map_style_only:3434 (Output) |
| `'model-building-meta-store'.data` | update_shared_physical_recommendations:1671 (Input) | import_model_building_data_callback:1382 (Output) |
| `'model-building-source-kind'.data` | update_dat_error_checkbox_availability:1237 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output) |
| `'model-export-basename'.value` | generate_ws_model_callback:4535 (State) | User/component or layout initial value; no callback writer |
| `'obs-site-active-template-store'.data` | validate_dhexa_generation:3259 (Input)<br>update_dhexa_actual_metrics:3293 (Input)<br>update_model_building_map_from_preview:3369 (Input)<br>generate_femtic_mesh_callback:5111 (State) | update_active_obs_site_template:3184 (Output) |
| `'obs-site-add-level'.n_clicks` | update_obs_site_custom_editor:3143 (Input) | User/component or layout initial value; no callback writer |
| `'obs-site-auto-template-store'.data` | update_obs_site_custom_editor:3143 (State)<br>update_active_obs_site_template:3184 (Input) | update_obs_site_automatic_template:3123 (Output) |
| `'obs-site-copy-auto'.n_clicks` | update_obs_site_custom_editor:3143 (Input) | User/component or layout initial value; no callback writer |
| `'obs-site-count'.children` |  | update_obs_site_automatic_template:3123 (Output) |
| `'obs-site-custom-editor'.style` |  | update_active_obs_site_template:3184 (Output) |
| `'obs-site-custom-table'.data` | update_obs_site_custom_editor:3143 (State)<br>update_active_obs_site_template:3184 (Input) | update_obs_site_custom_editor:3143 (Output) |
| `'obs-site-enabled'.checked` | update_active_obs_site_template:3184 (Input)<br>validate_dhexa_generation:3259 (Input)<br>update_dhexa_actual_metrics:3293 (Input)<br>generate_femtic_mesh_callback:5111 (State) | User/component or layout initial value; no callback writer |
| `'obs-site-mode'.value` | update_obs_site_custom_editor:3143 (Input)<br>update_active_obs_site_template:3184 (Input) | User/component or layout initial value; no callback writer |
| `'obs-site-summary'.children` |  | update_active_obs_site_template:3184 (Output) |
| `'regular-export-controls'.style` |  | show_regular_export_controls:3275 (Output) |
| `'shared-physical-recommendations-store'.data` | update_dhexa_reference_parameters:1728 (Input)<br>recalc_rho_dependent_recommendations:2029 (Input) | update_shared_physical_recommendations:1671 (Output) |
| `'show-topography-raster-checkbox'.checked` | update_model_building_map_from_preview:3369 (Input) | import_topography_xyz_callback:1766 (Output) |
| `'slice-zoom-core-chip'.checked` | update_ws_slice_figures:3469 (Input)<br>override_slice_doubleclick_reset:4009 (State) | User/component or layout initial value; no callback writer |
| `'topography-air-resistivity'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State) | User/component or layout initial value; no callback writer |
| `'topography-big-file-checkbox'.checked` | import_topography_xyz_callback:1766 (State)<br>toggle_topography_source:1870 (Input) | User/component or layout initial value; no callback writer |
| `'topography-decimation'.value` | import_topography_xyz_callback:1766 (Input) | User/component or layout initial value; no callback writer |
| `'topography-grid-store'.data` | update_topography_coverage_for_current_model:1887 (Input)<br>build_preview_model_store:2801 (Input)<br>update_model_building_map_from_preview:3369 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_topography_xyz_callback:1766 (Output) |
| `'topography-import-stats'.children` |  | import_topography_xyz_callback:1766 (Output)<br>update_topography_coverage_for_current_model:1887 (Output) |
| `'topography-import-status'.children` |  | import_topography_xyz_callback:1766 (Output) |
| `'topography-land-taper-east-cells'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State) | User/component or layout initial value; no callback writer |
| `'topography-land-taper-north-cells'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State) | User/component or layout initial value; no callback writer |
| `'topography-land-taper-south-cells'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State) | User/component or layout initial value; no callback writer |
| `'topography-land-taper-west-cells'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State) | User/component or layout initial value; no callback writer |
| `'topography-meta-store'.data` | update_dhexa_actual_metrics:3293 (Input)<br>update_model_building_map_from_preview:3369 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_topography_xyz_callback:1766 (Output)<br>update_topography_coverage_for_current_model:1887 (Output) |
| `'topography-ocean-fix-threshold'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State) | User/component or layout initial value; no callback writer |
| `'topography-ocean-mode'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State) | User/component or layout initial value; no callback writer |
| `'topography-ocean-resistivity'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State) | User/component or layout initial value; no callback writer |
| `'topography-ocean-station-position'.value` | generate_ws_model_callback:4535 (State) | User/component or layout initial value; no callback writer |
| `'topography-path'.n_submit` | import_topography_xyz_callback:1766 (Input) | User/component or layout initial value; no callback writer |
| `'topography-path'.value` | import_topography_xyz_callback:1766 (State) | User/component or layout initial value; no callback writer |
| `'topography-path-block'.style` |  | toggle_topography_source:1870 (Output) |
| `'topography-path-btn'.n_clicks` | import_topography_xyz_callback:1766 (Input) | User/component or layout initial value; no callback writer |
| `'topography-sampling-mode'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State) | User/component or layout initial value; no callback writer |
| `'topography-upload'.contents` | import_topography_xyz_callback:1766 (Input) | User/component or layout initial value; no callback writer |
| `'topography-upload'.filename` | import_topography_xyz_callback:1766 (State) | User/component or layout initial value; no callback writer |
| `'topography-upload-block'.style` |  | toggle_topography_source:1870 (Output) |
| `'use-topography-checkbox'.checked` | toggle_air_editor:2419 (Input)<br>sync_air_mode_from_store:2427 (Input)<br>build_preview_model_store:2801 (Input)<br>update_dhexa_actual_metrics:3293 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | User/component or layout initial value; no callback writer |
| `'ws-air-auto-note'.style` |  | toggle_air_mode_ui:2437 (Output) |
| `'ws-air-blocks-add'.n_clicks` | update_air_blocks_store:2522 (Input) | User/component or layout initial value; no callback writer |
| `'ws-air-blocks-buttons'.style` |  | toggle_air_mode_ui:2437 (Output) |
| `'ws-air-blocks-container'.children` |  | render_air_blocks:2486 (Output) |
| `'ws-air-blocks-remove'.disabled` |  | render_air_blocks:2486 (Output) |
| `'ws-air-blocks-remove'.n_clicks` | update_air_blocks_store:2522 (Input) | User/component or layout initial value; no callback writer |
| `'ws-air-blocks-store'.data` | sync_air_mode_from_store:2427 (State)<br>set_air_mode:2459 (State)<br>render_air_blocks:2486 (Input)<br>update_air_blocks_store:2522 (State)<br>build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State) | set_air_mode:2459 (Output)<br>update_air_blocks_store:2522 (Output) |
| `'ws-air-editor-block'.style` |  | toggle_air_editor:2419 (Output) |
| `'ws-air-first-cell'.value` | set_air_mode:2459 (State)<br>render_air_blocks:2486 (Input)<br>build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State) | User/component or layout initial value; no callback writer |
| `'ws-air-info'.children` |  | update_ws_grid_info:2615 (Output) |
| `'ws-air-mode'.value` | toggle_air_mode_ui:2437 (Input)<br>set_air_mode:2459 (Input) | sync_air_mode_from_store:2427 (Output) |
| `'ws-apparent-rho-graph'.figure` |  | update_apparent_rho_figure:4129 (Output) |
| `'ws-cells-between-points'.value` | recalc_core_grid_from_cells_between_points:1960 (Input)<br>recalc_rho_dependent_recommendations:2029 (Input)<br>build_preview_model_store:2801 (State)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output) |
| `'ws-core-cell-size-x'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output)<br>recalc_core_grid_from_cells_between_points:1960 (Output) |
| `'ws-core-cell-size-y'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output)<br>recalc_core_grid_from_cells_between_points:1960 (Output) |
| `'ws-core-count-x'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output)<br>recalc_core_grid_from_cells_between_points:1960 (Output) |
| `'ws-core-count-y'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output)<br>recalc_core_grid_from_cells_between_points:1960 (Output) |
| `'ws-core-total-count-x-info'.children` |  | update_ws_grid_info:2615 (Output) |
| `'ws-core-total-count-y-info'.children` |  | update_ws_grid_info:2615 (Output) |
| `'ws-core-width-x-info'.children` |  | update_ws_grid_info:2615 (Output) |
| `'ws-core-width-y-info'.children` |  | update_ws_grid_info:2615 (Output) |
| `'ws-depth-factor'.value` | import_model_building_data_callback:1382 (State)<br>update_shared_physical_recommendations:1671 (Input) | User/component or layout initial value; no callback writer |
| `'ws-depth-z-info'.children` |  | update_ws_grid_info:2615 (Output) |
| `'ws-download'.data` |  | generate_ws_model_callback:4535 (Output) |
| `'ws-generate-button'.n_clicks` | generate_ws_model_callback:4535 (Input) | User/component or layout initial value; no callback writer |
| `'ws-generation-status'.children` |  | generate_ws_model_callback:4535 (Output) |
| `'ws-initial-resistivity'.value` | update_shared_physical_recommendations:1671 (Input)<br>build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output)<br>update_apparent_rho_figure:4129 (Output) |
| `'ws-margin-e-y'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output) |
| `'ws-margin-n-x'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output) |
| `'ws-margin-s-x'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output) |
| `'ws-margin-w-y'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output) |
| `'ws-origin-easting'.value` | update_shared_physical_recommendations:1671 (Input)<br>update_model_origin_geo_info:1916 (Input)<br>recalc_core_grid_from_cells_between_points:1960 (State)<br>build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output) |
| `'ws-origin-lat-info'.children` |  | update_model_origin_geo_info:1916 (Output) |
| `'ws-origin-lon-info'.children` |  | update_model_origin_geo_info:1916 (Output) |
| `'ws-origin-northing'.value` | update_shared_physical_recommendations:1671 (Input)<br>update_model_origin_geo_info:1916 (Input)<br>recalc_core_grid_from_cells_between_points:1960 (State)<br>build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output) |
| `'ws-pad-blocks-x-add'.n_clicks` | update_padding_blocks_x_store:2147 (Input) | User/component or layout initial value; no callback writer |
| `'ws-pad-blocks-x-container'.children` |  | render_padding_blocks_x:2370 (Output) |
| `'ws-pad-blocks-x-remove'.disabled` |  | render_padding_blocks_x:2370 (Output) |
| `'ws-pad-blocks-x-remove'.n_clicks` | update_padding_blocks_x_store:2147 (Input) | User/component or layout initial value; no callback writer |
| `'ws-pad-blocks-x-store'.data` | recalc_rho_dependent_recommendations:2029 (State)<br>update_padding_blocks_x_store:2147 (State)<br>render_padding_blocks_x:2370 (Input)<br>build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output)<br>recalc_rho_dependent_recommendations:2029 (Output)<br>update_padding_blocks_x_store:2147 (Output) |
| `'ws-pad-blocks-y-add'.n_clicks` | update_padding_blocks_y_store:2220 (Input) | User/component or layout initial value; no callback writer |
| `'ws-pad-blocks-y-container'.children` |  | render_padding_blocks_y:2388 (Output) |
| `'ws-pad-blocks-y-remove'.disabled` |  | render_padding_blocks_y:2388 (Output) |
| `'ws-pad-blocks-y-remove'.n_clicks` | update_padding_blocks_y_store:2220 (Input) | User/component or layout initial value; no callback writer |
| `'ws-pad-blocks-y-store'.data` | recalc_rho_dependent_recommendations:2029 (State)<br>update_padding_blocks_y_store:2220 (State)<br>render_padding_blocks_y:2388 (Input)<br>build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output)<br>recalc_rho_dependent_recommendations:2029 (Output)<br>update_padding_blocks_y_store:2220 (Output) |
| `'ws-pad-count-x'.children` |  | import_model_building_data_callback:1382 (Output)<br>render_padding_blocks_x:2370 (Output) |
| `'ws-pad-count-y'.children` |  | import_model_building_data_callback:1382 (Output)<br>render_padding_blocks_y:2388 (Output) |
| `'ws-pad-factor-x'.value` | update_padding_blocks_x_store:2147 (State) | import_model_building_data_callback:1382 (Output) |
| `'ws-pad-factor-y'.value` | update_padding_blocks_y_store:2220 (State) | import_model_building_data_callback:1382 (Output) |
| `'ws-pad-first-x'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output)<br>recalc_core_grid_from_cells_between_points:1960 (Output) |
| `'ws-pad-first-y'.value` | build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output)<br>recalc_core_grid_from_cells_between_points:1960 (Output) |
| `'ws-pad-width-x-info'.children` |  | update_ws_grid_info:2615 (Output) |
| `'ws-pad-width-y-info'.children` |  | update_ws_grid_info:2615 (Output) |
| `'ws-preview-model-store'.data` | update_topography_coverage_for_current_model:1887 (Input)<br>set_air_mode:2459 (State)<br>update_ws_grid_info:2615 (Input)<br>update_dhexa_actual_metrics:3293 (Input)<br>update_model_building_map_from_preview:3369 (Input)<br>update_ws_slice_figures:3469 (Input)<br>override_slice_doubleclick_reset:4009 (State) | build_preview_model_store:2801 (Output) |
| `'ws-rho-mode-select'.value` | update_apparent_rho_figure:4129 (Input) | User/component or layout initial value; no callback writer |
| `'ws-slice-xy-graph'.figure` | override_slice_doubleclick_reset:4009 (State) | update_ws_slice_figures:3469 (Output)<br>override_slice_doubleclick_reset:4009 (Output) |
| `'ws-slice-xy-graph'.relayoutData` | override_slice_doubleclick_reset:4009 (Input) | User/component or layout initial value; no callback writer |
| `'ws-slice-xy-title'.children` |  | update_ws_slice_figures:3469 (Output) |
| `'ws-slice-xz-graph'.figure` | override_slice_doubleclick_reset:4009 (State) | update_ws_slice_figures:3469 (Output)<br>override_slice_doubleclick_reset:4009 (Output) |
| `'ws-slice-xz-graph'.relayoutData` | override_slice_doubleclick_reset:4009 (Input) | User/component or layout initial value; no callback writer |
| `'ws-slice-xz-title'.children` |  | update_ws_slice_figures:3469 (Output) |
| `'ws-slice-yz-graph'.figure` | override_slice_doubleclick_reset:4009 (State) | update_ws_slice_figures:3469 (Output)<br>override_slice_doubleclick_reset:4009 (Output) |
| `'ws-slice-yz-graph'.relayoutData` | override_slice_doubleclick_reset:4009 (Input) | User/component or layout initial value; no callback writer |
| `'ws-slice-yz-title'.children` |  | update_ws_slice_figures:3469 (Output) |
| `'ws-topography-alignment-info'.children` |  | update_ws_grid_info:2615 (Output) |
| `'ws-total-cells-info'.children` |  | update_ws_grid_info:2615 (Output) |
| `'ws-vertical-blocks-add'.n_clicks` | update_vertical_blocks_store:2293 (Input) | User/component or layout initial value; no callback writer |
| `'ws-vertical-blocks-container'.children` |  | render_vertical_blocks:2406 (Output) |
| `'ws-vertical-blocks-remove'.disabled` |  | render_vertical_blocks:2406 (Output) |
| `'ws-vertical-blocks-remove'.n_clicks` | update_vertical_blocks_store:2293 (Input) | User/component or layout initial value; no callback writer |
| `'ws-vertical-blocks-store'.data` | recalc_rho_dependent_recommendations:2029 (State)<br>update_vertical_blocks_store:2293 (State)<br>render_vertical_blocks:2406 (Input)<br>build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output)<br>recalc_rho_dependent_recommendations:2029 (Output)<br>update_vertical_blocks_store:2293 (Output) |
| `'ws-vertical-count'.children` |  | import_model_building_data_callback:1382 (Output)<br>render_vertical_blocks:2406 (Output) |
| `'ws-vertical-factor'.value` | update_vertical_blocks_store:2293 (State) | import_model_building_data_callback:1382 (Output) |
| `'ws-vertical-first'.value` | recalc_rho_dependent_recommendations:2029 (State)<br>build_preview_model_store:2801 (Input)<br>generate_ws_model_callback:4535 (State)<br>generate_femtic_mesh_callback:5111 (State) | import_model_building_data_callback:1382 (Output)<br>recalc_rho_dependent_recommendations:2029 (Output) |
| `{'type': 'dhexa-pad-block-count', 'axis': 'z', 'index': ALL}.value` | update_dhexa_vertical_blocks_store:2929 (Input) | User/component or layout initial value; no callback writer |
| `{'type': 'dhexa-pad-block-factor', 'axis': 'z', 'index': ALL}.value` | update_dhexa_vertical_blocks_store:2929 (Input) | User/component or layout initial value; no callback writer |
| `{'type': 'ws-pad-block-count', 'axis': 'air', 'index': ALL}.value` | update_air_blocks_store:2522 (Input) | User/component or layout initial value; no callback writer |
| `{'type': 'ws-pad-block-count', 'axis': 'x', 'index': ALL}.value` | update_padding_blocks_x_store:2147 (Input) | User/component or layout initial value; no callback writer |
| `{'type': 'ws-pad-block-count', 'axis': 'y', 'index': ALL}.value` | update_padding_blocks_y_store:2220 (Input) | User/component or layout initial value; no callback writer |
| `{'type': 'ws-pad-block-count', 'axis': 'z', 'index': ALL}.value` | update_vertical_blocks_store:2293 (Input) | User/component or layout initial value; no callback writer |
| `{'type': 'ws-pad-block-factor', 'axis': 'air', 'index': ALL}.value` | update_air_blocks_store:2522 (Input) | User/component or layout initial value; no callback writer |
| `{'type': 'ws-pad-block-factor', 'axis': 'x', 'index': ALL}.value` | update_padding_blocks_x_store:2147 (Input) | User/component or layout initial value; no callback writer |
| `{'type': 'ws-pad-block-factor', 'axis': 'y', 'index': ALL}.value` | update_padding_blocks_y_store:2220 (Input) | User/component or layout initial value; no callback writer |
| `{'type': 'ws-pad-block-factor', 'axis': 'z', 'index': ALL}.value` | update_vertical_blocks_store:2293 (Input) | User/component or layout initial value; no callback writer |

## 19. Phase A checkpoint — independent Data / period / error ownership

Implemented 2026-09-14. Sections 1–18 and their dependency ledger above describe
the pre-Phase-A working tree and remain audit history. This checkpoint supersedes
their shared Data/recommendation ownership statements. Production is the source
of truth; the earlier independent D-Hexa Z editor changes were preserved.

### Controls and initialization

| Regular ID | D-Hexa ID | Property |
|---|---|---|
| `regular-period-min` | `dhexa-period-min` | value |
| `regular-period-max` | `dhexa-period-max` | value |
| `regular-periods-per-decade` | `dhexa-periods-per-decade` | value |
| `regular-impedance-mode` | `dhexa-impedance-mode` | value |
| `regular-include-tipper` | `dhexa-include-tipper` | checked |
| `regular-impedance-error-value` | `dhexa-impedance-error-value` | value |
| `regular-tipper-error-value` | `dhexa-tipper-error-value` | value |
| `regular-use-error-floor` | `dhexa-use-error-floor` | checked / disabled |
| `regular-use-error-ceil` | `dhexa-use-error-ceil` | checked / disabled |
| `regular-period-total` | `dhexa-period-total` | children |

`regular-include-magnetic.checked` remains Regular/ModEM-only. There is no
D-Hexa magnetic control. Both panels use `_data_configuration_panel`, extracted
from the production panel with its existing defaults, choices, numeric bounds,
labels and interaction semantics. No Reset/Restore or recommendation UX was added.

One active original EDI/DAT source, station payload and source metadata remain
shared. No branch observation/raw-source store was added. Successful source
import writes the same source-recommended Tmin/Tmax/density to both branches;
it never reads edited Regular Data controls. Components/errors retain each
panel's existing values on source replacement, matching the old import callback
which only initialized period controls. On first use they have the original
layout defaults. Both branches independently receive the existing source-kind
disabled behavior: floor and ceil are disabled for DAT and enabled for EDI;
their checked values and error mathematics are unchanged. Failed import keeps
both branches' period/Z controls via `no_update`, as before. Source metadata now
contains a lightweight `source_revision` import-event token for export provenance.

### Recommendations and callback registration

`shared-physical-recommendations-store` was removed. The existing D-Hexa
reference store was evolved/renamed to `dhexa-recommendations-store`, alongside
`regular-recommendations-store`; there is no third recommendation authority.

`update_regular_recommendations` and `update_dhexa_recommendations` are private
registrations around `_branch_recommendations` and the existing
`recommend_ws_parameters` helper. Each reads only its own Tmin/Tmax and shared
source facts plus the intentionally temporary shared rho/depth/origin. Regular
recommendation application still uses its editable cells-between policy;
D-Hexa still uses spacing/3. Density/components/errors are absent from physical
recommendation dependencies. First dz, target depth/padding, rounding, q10,
growth factors, reference arrays and planner math were not changed.

`generate_regular_femtic_mesh_callback` and `generate_dhexa_femtic_mesh_callback`
now register separate buttons, Data States and outputs around the existing
`generate_femtic_mesh_callback` implementation. Registration excludes inactive
branch geometry, obs-site and IDW States as well. Private argument preparation
keys upload States by **ID and property**, preserving distinct original contents
and filenames. Inactive results in the shared implementation remain `no_update`;
the wrappers publish only their branch outputs. This is an ownership change,
not a FEMTIC generator/numerical rewrite.

### Observation / final site / freshness flows

Regular ModEM generation reparses the active originals and reads only Regular
period/density/component/error/floor/ceil/magnetic controls. All interpolation,
no-extrapolation, sign/unit, DAT input-error, station and relief handling remains
in the existing algorithms. Regular conforming FEMTIC reads Regular Data controls
and retains its previous `include_magnetic=False` behavior.

D-Hexa generation reads only D-Hexa Data controls and retains this exact chain:
original source → `build_modem_data_from_stations` → reparse prepared ModEM text →
`build_femtic_observe_data_from_stations` → final `station_indices` → prepared
stations filtered in their existing order → `build_femtic_obs_site`. It neither
uses Regular prepared observations nor substitutes all original source stations.
Owner mode, masking and observe section behavior remain unchanged.

Every export rebuilds prepared observations and the archive from the current
branch controls. D generated metrics capture its Data configuration and source
revision. The actual-metrics callback reads all nine D Data controls and source
metadata and marks the previous archive stale when either differs. Regular Data
edits do not change this provenance or the D plan; its preview is read only for
the existing display comparison. Old metrics without a Data snapshot are stale
until regenerated.

The existing geometry fingerprint/cache policy is unchanged: meshgen, final
obs_site, optional topo text and executable identity determine reuse. Data/error
changes with identical geometry/site text may reuse geometry while rebuilding
observe/control/archive. A changed final site package changes the fingerprint.
The stale display still combines geometry and archive freshness rather than
showing separate states (Phase F). Regular has no new stale/archive badge; its
export has no prepared-observation cache and always rebuilds on generation.
Automatic/custom obs-site preview templates remain geometry/template previews;
actual exported membership is resolved by the final observe result at generation.

### Confirmed validation and intentionally remaining sharing

**Controlled experiment:** `tests/branch_data_phase_a_baseline.json` contains
pre-change checksums captured using the actual saved pre-Phase-A callback source
(SHA256 `644f7fc4b29510526d5fe9ed3d01a8fc6722cbb79af413fd07803ddd01adb266`),
with the executable/package boundary replaced by an input capture. Ten cases
cover EDI and DAT with full/off-diagonal/tipper-only modes, changed periods and
density, changed errors and floor/ceil flags. Post-change callbacks exactly
match complete recommendation/plan checksums, Regular `.ws` dimensions and
`.dat` text, both branches' meshgen/observe/obs_site/control text, and final
station indices/prepared ordering. This covers first dz, target depth/padding,
reference dx/dy/dz recommendations, initial Nx/Ny/Nz and cuboid levels/a/b/c.
No makeDHexaMesh, server or browser was run. The EDI parity fixture supplies
parsed production dataset objects; a separate integration test exercises the
actual original DAT upload parser and distinct contents/filename forwarding.

**Tests:** bidirectional Tmin/Tmax/density/impedance/tipper/error/floor/ceil
isolation; unchanged inactive recommendation dictionaries/plans/observe output;
source replacement for EDI/DAT; source-specific disabled controls; private total
period displays; final observe-index/site membership and ordering; all D Data
freshness inputs; source replacement invalidation; geometry fingerprints with
same versus changed final sites. Architectural tests inspect actual registered
Input/State dependencies and walk their store/control writers, with explicit
source and deferred shared physical/relief boundaries. There are no opposite
branch Data dependencies in recommendation, preview/plan or export routes.

Focused changed-subsystem suite: **158 passed** across branch ownership,
D callback state, D Z editor, main layout, recommendation helpers, D planner,
and FEMTIC export. Existing Dash DataTable/pyproj deprecation warnings remain.
Changed Python files compile; `python tools/scan_text_encoding.py --root mtvis`
reports **No encoding issues found (29 files)**. A closing focused ownership
run checks the final dependency assertion and extracted-panel formatting:
**47 passed**. `git diff --check` passes.

**Intentionally shared after A:** original upload contents/files, source kind,
station identities/raw observations/period metadata/signs/units/q10/CRS geometry,
pure helpers; `ws-initial-resistivity`, `ws-depth-factor`, and common origin E/N;
raw/processed topography imports, decimation, enabled relief and associated
metadata coupling; routed display surfaces. `update_apparent_rho_figure` was
inspected and unchanged: its mode/source-driven write to shared rho remains
temporary Phase-B coupling. No Data control was added to that callback.

Phase A files: `mtvis/layout/main_layout.py`,
`mtvis/callbacks/model_building_callbacks.py`,
`tests/test_branch_data_ownership.py`, `tests/branch_data_phase_a_baseline.json`,
`tests/test_dhexa_callback_state.py`, `tests/test_dhexa_vertical_editor.py`,
`tests/test_main_layout.py`, and this audit checkpoint. Existing
`mtvis/model_building_helpers.py` changes belong to the earlier Z-editor work
and were not modified by Phase A.

Stop after A. Rho/depth ownership is B; origin is C; relief/decimation is D;
freshness consolidation is F. No changes to error formulas, interpolation,
planner policies, D horizontal controls, FEMTIC air or relief algorithms.

## Phase B checkpoint — 2026-09-14

Implemented full editable rho/depth-factor ownership separation. Production
controls are `regular-initial-resistivity`, `regular-depth-factor`,
`dhexa-initial-resistivity`, and `dhexa-depth-factor`. The former shared
`ws-initial-resistivity` and `ws-depth-factor` IDs have no production controls
or callback dependencies. Regular retains its existing start-model accordion;
D-Hexa has an equivalent start-model accordion in its own panel. Both rho
controls default to 100 Ohm m; both depth selects default to `"4"`. The existing
3/4/5 options remain, with 6 added to permit the explicitly requested 4/6 state.
No recommendation-status, reset, restore, or Auto/Manual UX was added.

### Source initialization and apparent-rho analysis

Import still initializes rho from the existing `default_rho=100.0` source-load
logic, publishing it independently to both controls. It does not read either
editable rho. Import reads each branch's own depth-factor State, preserving
that value across source replacement as the previous shared implementation
did. Regular import recommendations use Regular depth; D earth-Z initialization
uses D depth and the existing spacing/3 helper policy. D initialization shares
the source-derived q10 and origin; it does not read Regular editable rho/depth.
The subsequent branch callbacks independently recompute from private periods,
rho/depth and the new source metadata. Invalid imports preserve both rho fields
and geometry controls with `no_update`, retaining the existing source-clearing
behavior and updated output arity.

`update_apparent_rho_figure` retains one calculation and the original graph,
component/mode filtering, rounding and no-data behavior. Its explicit outputs
publish the calculated value directly to both independent rho controls; there
is no branch-to-branch copy callback. Source changes and graph-mode changes
continue to overwrite both applied rho fields when the existing analysis
produces a value. A mode/source with no usable value leaves both untouched.

**The shared apparent-rho calculation is intentional source analysis.
The branch rho values themselves are independent editable state.** A future UX
phase may separate live recommended rho from applied/manual rho; this distinction
is NOT implemented in Phase B.

### Private recommendations, materials and freshness

`update_regular_recommendations` reads Regular Tmin/Tmax/rho/depth, shared raw
source facts and temporarily shared origin. Its existing application callback
continues to apply Regular cells-between-points and preserve manual vertical
block factors/count editing semantics. Regular preview, ModEM res_model/model
serialization and conforming FEMTIC material read only Regular rho.

`update_dhexa_recommendations` reads D Tmin/Tmax/rho/depth and the same shared
source facts/origin. The existing private D Z editor, reference model, initial
grid, planner, automatic/manual cuboids, automatic Z-center, safe lh and obs_site
policies are unchanged. D FEMTIC registration reads only D rho; the shared
generator implementation receives the owning branch's material argument.
Physical helper formulas, rho_ref=max(rho,1), q10, rounding, fallback, counts,
growth and clamps were not changed. Actual positive material rho is not clamped
to rho_ref.

D generated metrics now record actual `initial_resistivity`, and actual-metrics
freshness directly compares it with D rho. This detects material changes even
when the rho_ref clamp leaves the complete plan unchanged. D rho changes also
change serialized meshgen input and the existing geometry fingerprint; effective
D depth changes propagate through its reference/plan and stale comparison.
Regular rho/depth changes do not affect D stale predicates or fingerprints.
The existing Regular-preview input to D actual metrics remains comparison-only.
Regular outputs continue to rebuild from their private controls at generation.
Phase-A data-only archive rebuilding and compatible geometry reuse remain intact;
no Phase-F cache/freshness redesign was introduced.

### Validation — controlled experiments and registered callback graph

The ten existing pre-Phase-A baseline cases still match exact recommendation/
plan hashes, ModEM model/data text, both FEMTIC branches' meshgen/observe/obs_site/
control text and final station ordering. Those unchanged artifacts also establish
default Phase-B parity for first dz/depth/padding, reference axes, initial counts,
cuboids, center, safe lh, obs templates and material. A separate production
Regular-preview checksum captured immediately before Phase B is unchanged:
`e8f0ed666055b87cdad8ea74c2f360b349cb21cb9b51cd2b8dc46f58777ae9ea`.

New `tests/test_branch_physics_ownership.py` checks bidirectional rho/depth
isolation with Regular rho=100/D rho=500 and depth=4/6; owning targets/counts,
preview/plan/model/meshgen changes; unchanged sibling recommendations/geometry/
exports and D stale state; source-load/replacement with distinct prior edits;
shared apparent-rho outputs and original mode/no-data semantics; equivalent
private layout controls; actual material 0.25 with physics clamped to rho_ref=1
for each branch; and D 0.25→0.5 material/fingerprint/stale changes with unchanged
plan. ModEM's actual res_model is checked at its production serializer boundary.
Tests walk registered Input/State dependencies through intermediate writers,
with explicit source initialization and deferred origin/relief boundaries.

Changed-subsystem run: 173 passed and one new-test indentation error; after
correcting that test, the entire new physics file passed (16 passed). Across
these runs all 174 distinct focused tests pass, covering branch Data ownership,
physics ownership, D callback state/Z editor, layout, helpers, planner and FEMTIC
export. Changed Python files compile. Encoding scan: no issues, 29 mtvis files.
`git diff --check` passes. Existing Dash DataTable/pyproj deprecation warnings
remain. No server, browser or makeDHexaMesh run was performed; accordion visual
appearance remains a manual acceptance item.

Phase-B files: `mtvis/callbacks/model_building_callbacks.py`,
`mtvis/layout/main_layout.py`, `tests/test_branch_physics_ownership.py`,
`tests/test_branch_data_ownership.py`, `tests/test_dhexa_callback_state.py`,
`tests/test_dhexa_vertical_editor.py`, `tests/test_main_layout.py`, and this audit.
Earlier `mtvis/model_building_helpers.py` edits remain intact and were not changed
by Phase B. Existing Phase-A work and its baseline artifact were preserved.

**Remaining intentional sharing:** raw EDI/DAT/source metadata and pure formulas;
origin E/N until Phase C; topography enable, decimation, source/processed stores
and relief metadata until Phase D; shared apparent-rho graph/source analysis and
routed comparison/display surfaces. Future live-recommendation/applied-rho UX and
Phase-F freshness consolidation are deferred. Stop after Phase B; no origin or
relief separation was started.

## Phase C checkpoint — 2026-09-14

Implemented independent editable model origins. Regular owns
`regular-origin-easting` / `regular-origin-northing`; D-Hexa owns
`dhexa-origin-easting` / `dhexa-origin-northing`. Each panel includes its own
`{branch}-origin-lat-info` / `{branch}-origin-lon-info` display, registered through
the existing pure geographic conversion helper. The old `ws-origin-*` controls
and production callback dependencies are removed. The panels retain the original
NumberInput values/steps, column spans and display styles. No reset/restore or
new recommendation UX was added.

### Source initialization and frame ownership

Only source import writes the four origin controls. It reads neither branch's
editable origin. Both controls receive the same source-load defaults calculated
by the existing recommendation logic, independently of any preceding branch edit.
The source-default calculation is not Regular editable state; its origin is
unaffected by the branch depth-factor States. D initialization uses these named
common source defaults. Replacing the source initializes both branches again.
Failed imports still clear source stores and preserve editable controls using
`no_update`; the return arity includes the two new D origin outputs.

`model-building-meta-store.source_coordinate_frame` records source-only kind,
EPSG, method and initial origin defaults. EDI source station E/N are projected
at import using the accepted CRS-selection policy. DAT without meaningful
geography keeps its raw east/north coordinate frame, EPSG=None and independent
0/0 defaults. Changing an origin translates local coordinates without assigning
DAT a UTM CRS. No raw station arrays were duplicated and projection mathematics
was not changed. `edi-stations-store`, source metadata and shared topo arrays
remain unchanged after either branch origin edit.

### Branch-local construction and export paths

Regular recommendation/core-recalculation, preview, station localization,
geographic center, relief processing, ModEM generation and conforming FEMTIC
generation read Regular origin only. ModEM retains its existing topo-aware
cell-center station placement; direct translation assertions apply before that
derived placement. Source positions reconstruct from direct Regular local XY
plus its editable origin.

D recommendations feed the private reference builder, independent D Z editor,
planner/initial model, cuboids and obs templates. D generation prepares data
through the complete Phase-A path: original upload -> owning ModEM preparation
using D model center/CRS -> reparsed prepared data -> FEMTIC observe preparation
-> final `observe_result.station_indices`. obs_site uses precisely those final
prepared stations, with X=north-local/1000, Y=east-local/1000, Z=0. No Regular
coordinates enter this path. Existing period/error/rho/depth/Z separation and
all planner/refinement/automatic-air algorithms remain intact.

Regular relief aligns through its accepted exact sampling path against the
Regular model frame. D topo.xyz aligns through `_prepare_dhexa_topography` against
the D model frame, retaining exact pointwise geographic projection and the
existing projected-input path without requiring longitude/latitude. Neither
branch mutates shared topo arrays. Geographic and projected topo translations
are checked independently of mesh lower corners or cuboid centers.

`_pick_node_safe_origin_shift` is unchanged. It operates after localization on
private reference geometry. Its mesh lower-corner displacement remains distinct
from editable origin, common cuboid center and station coordinates. Tests
reconstruct the private reference's node-safe displacement and confirm D edits
leave Regular geometry/source positions unchanged.

### Freshness and geometry cache

D actual-metrics freshness directly reads both D origin controls and compares
them with generated `local_origin` provenance. D origin edits become stale even
before plan recomputation; Regular origin edits do not change D stale predicates.
The generator refuses an active plan whose center differs from a supplied finite
D origin, preventing an outdated plan from reaching package/cache generation.
Existing full-plan comparison and meshgen/obs_site/topo fingerprinting remain;
serialized coordinate changes invalidate the existing geometry fingerprint.
Regular-origin changes leave D package inputs and fingerprints unchanged.
The Regular-preview input to actual metrics remains comparison text only.
Regular coverage additions to shared topo metadata are excluded from D provenance.
There is no Phase-F redesign.

### Validation — controlled experiments and production callback registrations

Final focused suite: **191 passed, 12 existing deprecation warnings**, covering
origin/data/physics ownership, D callback state/Z editor, layout, helpers,
planner and FEMTIC serializers. **17 new Phase-C tests** cover bidirectional
origin isolation; direct E/N translation and FEMTIC axis/km conversion;
unchanged source payloads; real EDI and non-geographic DAT upload parsers and
source replacement; geographic origin information; both topo types and DAT
projected topo without lat/lon; final observe/site membership; node-safe geometry;
immediate stale detection/regeneration; outdated-plan rejection; coalesced
origin events; failed/empty sources; actual Inputs/States and recursive store
writers; source-only multi-writers and branch-panel membership.

The ten pre-Phase-A numerical baseline cases and pre-Phase-B preview checksum
still match exactly. Two additional pre-Phase-C production captures, made before
editing, match full recommendation/plan, Regular preview and complete ModEM /
Regular FEMTIC / D FEMTIC input hashes with projected and geographic relief
enabled. This establishes default parity for reference dx/dy/dz, mesh/model
origin metadata, initial grids, cuboid dimensions/centers/safe lh, station
coordinates, observe/obs_site/topo text, meshgen and geometry fingerprints.
Generated provenance adds the owning origin pair; existing current/stale
behavior at unchanged origins is retained. Python compilation, fresh app import,
UTF-8 encoding scan and diff checks pass. No server, browser or heavy
makeDHexaMesh run was performed; visual panel appearance remains manual acceptance.

Phase-C files: `mtvis/callbacks/model_building_callbacks.py`,
`mtvis/layout/main_layout.py`, `tests/test_branch_origin_ownership.py`,
`tests/test_branch_data_ownership.py`, `tests/test_branch_physics_ownership.py`,
`tests/test_dhexa_callback_state.py`, and this appended audit checkpoint.
Earlier working-tree changes, baseline JSON and Phase-A/B history are preserved.

**Intentionally shared relief state:** raw/current topo source, processed topo
grid/meta stores, relief enable, import-time decimation and source/coverage
metadata. Only local alignment is private. Shared source station coordinates,
identities, observations, CRS/frame metadata and pure projection helpers remain
legitimate shared inputs. Phase C is complete. Stop here; Phase D is not begun.

## Phase D1 checkpoint — 2026-09-14

Implemented the full-resolution source/processing boundary only. Phase A/B/C
ownership and their captured numerical expectations remain intact. D2 is not
implemented. Production source and registered callback dependencies are the
authority for this checkpoint.

### Source and derived stores

Previously upload/path -> XYZ/ASC parsing -> shared native block averaging ->
parser geographic-axis projection -> `topography-grid-store` / mixed metadata
-> both branches. Full native nodes and trailing edges were lost before either
branch could process the source; Regular coverage also rewrote the shared meta.

Now upload/path -> `read_topography_xyz_content(..., source_only=True)` ->
`source-topography-store` / `source-topography-meta-store`. This parses once per
source load, without decimation or projection. Decimation and station changes
are no longer import Inputs, so they do not reparse the upload or reread disk.
Explicit path button/submit remains the disk reload operation. XYZ and supported
Esri ASCII conversion use the same existing parser validation, ascending axes,
cell-center conventions, skipped-row and missing-node policies.

`source-topography-store` contains exactly `source_name`, native `x_values`,
native `y_values`, full `z_grid`, and `meta`. Geographic axes are longitude and
latitude; projected input retains its original metric axes. Only one shared
native array authority exists; no D-Hexa source/derived array store was added.

Source meta fields are `source_name`, `format=regular_xyz`,
`parser=read_topography_xyz_content`, `source_kind=regular_xyz|esri_ascii`,
`coordinate_system=projected|geographic`, `source_crs`, `center_lon`,
`center_lat`, `rows_count`, `skipped_lines_count`, native `nx`, `ny`,
`x_min/max`, `y_min/max`, native `spacing_x/y`, original `z_min/max`,
`has_bathymetry`, `has_relief`, `is_regular_grid`, and `source_sha256`.
Path import also records `source_path` as the supplied path identity; the
existing basename `source_name` behavior is preserved. Geographic source CRS
is EPSG:4326. Projected source CRS remains unspecified (`None`) because the
existing parser has no authoritative projected CRS input; none is invented.
The geographic center is the **full native extent** center, preserving the old
projection center even when averaging trims trailing blocks. Neither editable
branch origin nor branch/model coverage appears in source metadata.

Existing `topography-grid-store` and `topography-meta-store` are now explicitly
transitional **Regular-derived** stores. The grid has the legacy processed
axes/Z, legacy parser projection/resolution/decimation metadata, the immutable
source signature reference, and processed station diagnostics. The separate
meta also receives current Regular model coverage. These stores are not shared
source authority and are not D-Hexa generation/freshness dependencies.

### Exact numerical processing and hash semantics

The parser's former downstream body is reused in `process_topography_source`.
It copies native axes/Z, invokes unchanged `_decimate_regular_grid`, then applies
the existing parser geographic axis projection/approximation. It preserves
block averaging of X/Y/Z, trimming incomplete trailing blocks, factor<=1 and
fewer-than-two-nodes fallback, ordinary `mean` handling of special values,
first-spacing versus median-spacing metadata, full-source elevation extrema,
and retained-native bounds/spacing. The default parser API still returns the
legacy effective representation, with one additional `source_sha256` field.

`source_sha256` hashes coordinate interpretation (geographic EPSG:4326 versus
projected unspecified), native dimensions as little-endian int64, and full
native X/Y/Z as contiguous little-endian float64. It does not depend on relief
enable, decimation, branch origin, coverage or interpolation settings. This is
a normalized **parsed source** signature, not a raw-file byte hash: equivalent
text formatting and equivalent ASC/XYZ numeric surfaces may share a signature.
Filename and optional path identity remain separately named source metadata.
Disk reload hashes the actually parsed content rather than only its path.

`content_sha256` retains its exact legacy meaning: little-endian float64
**effective native decimated X/Y/Z**, before projection/alignment. It is only
present on processed metadata/provenance, never on source metadata. It is not
a hash of local coordinates. D provenance includes both named hashes, effective
factor, source basename and unchanged private N/radius/epsilon. The existing
local-origin/full-plan predicates and serialized meshgen/obs_site/topo geometry
fingerprint still identify branch alignment and actual geometry input changes.
Changing coordinate interpretation with identical numeric nodes changes the
source signature even when the legacy effective-node hash cannot distinguish it.

Regular: source + current shared factor -> `process_regular_topography` ->
legacy effective grid and station diagnostics -> unchanged Regular preview,
projection/alignment/sampling/material/station placement, ModEM export and
Regular FEMTIC route. Current Regular taper, ocean, air and interpolation
algorithms and editable Regular origin remain unchanged.

D-Hexa: source + current shared factor -> fresh effective grid during D export
-> unchanged `_prepare_dhexa_topography` -> exact pointwise geographic projection
and D model-origin alignment -> unchanged land-only `topo.xyz` serialization,
FEMTIC X=north/Y=east, km and positive-down Z -> unchanged TOPO N/radius/epsilon.
Projected behavior and bathymetry rejection are unchanged. No averaging moves
after projection, and D N is not reinterpreted as decimation.

### Immutability, coverage, callbacks and freshness

Only `import_topography_xyz_callback` writes either source store. Processing
allocates fresh NumPy arrays and returns fresh nested lists/metadata, including
factor=1 and tiny-grid fallback. Both processing orders (Regular then D, D then
Regular), complete preview/export consumers and deliberate mutation of a returned
derived object leave the source arrays and metadata unchanged and produce
identical branch outputs.

Station extent diagnostics use the existing processed frame and bounds, and
can depend on decimation. They therefore live in Regular-derived grid/meta,
not source meta. Model `model_x_min/max`, `model_y_min/max`,
`covers_model_extent`, `clipped_model_cells_estimate`, and
`uncovered_model_sides` are written only by the existing Regular coverage callback
to `topography-meta-store`. The existing coverage/stats display is retained.
The map reads the transitional effective grid; slices read their existing
branch preview/plan models. Neither display writes source truth.

D actual metrics now derive effective provenance from the source and shared
factor directly, without reading Regular grid/coverage meta. Regular preview
remains comparison text only. Source replacement and factor changes stale an
enabled generated D result; coverage changes leave D current. D-origin changes
stale through the existing origin predicate without changing source signatures.
Relief-off provenance remains exactly `{enabled: False}`. Existing fingerprint
and archive freshness architecture is preserved; no Phase-F redesign or new cache.

### Validation and numerical parity

- Existing ten pre-Phase-A recommendation/export baselines, pre-Phase-B preview
  capture and two projected/geographic pre-Phase-C relief-enabled captures pass
  with their **unchanged expected hashes**. Complete Regular preview, ModEM
  model/data, Regular FEMTIC and D FEMTIC serialized input captures are preserved.
- Two additional effective-grid captures from unmodified pre-D1 production
  parser code at factor=2 match exact axes/Z and all legacy metadata, including
  trimming/resolution/content hash. Projected capture SHA256:
  `48c51a66ffcf568c3a698940b91fb302c8bb486a5f08b38276a4d4bcf284989b`;
  geographic capture SHA256:
  `7e6f2ee08628ce4f27d51285951a699bab89620aba63e11c9599cc9e19459054`.
  These serialize the legacy object with sorted JSON keys, excluding only the
  newly explicit source signature field; they are not updated baseline guesses.
- Direct checks cover factor=1, exact factor=2 X/Y/Z means, 7x5 trailing-block
  trimming, small-axis fallback at factor=3 and factor=99, NaN/Inf propagation
  in the decimator and unchanged parser rejection of missing/nonfinite nodes.
- A wide 6x6 longitude/latitude fixture proves native averaging precedes both
  parser axis projection and D exact point projection. Projection-before-mean
  differs by about 35 m East, while the retained order matches exact projected
  averaged native coordinates. Full branch consumers are order-independent.
- Upload, path and ASC import spies confirm one native parse, no import-time
  decimation, no reparse on factor changes, retained native dimensions, path
  replacement hashing, and no source changes after either consumer.
- Provenance checks cover stable source versus changing effective hash, source
  replacement, coordinate interpretation, source-independent model coverage/D
  origin edits, immediate stale behavior, regeneration, serialized-coordinate
  fingerprint changes and unchanged relief-off behavior. Actual registered
  writers/Inputs/States prove source-only authority and coverage isolation.
- Main focused suite: **256 passed, 50 existing deprecation warnings** across
  `test_topography_source_ownership`, `test_branch_origin_ownership`,
  `test_branch_data_ownership`, `test_branch_physics_ownership`,
  `test_dhexa_callback_state`, `test_dhexa_vertical_editor`, `test_io_parsers`,
  `test_main_layout`, `test_model_building_helpers`, and `test_femtic_export`.
  After strengthening the source signature to include coordinate interpretation,
  the affected D1/Phase-C suites passed again: **33 passed, 2 existing warnings**,
  including all **16 D1 tests** and **17 Phase-C tests**.
- Python compilation, fresh app import through pytest, encoding scan (29 mtvis
  files), and `git diff --check` pass. Exploratory fixture/store-schema failures
  and a transient relief-off result-routing error were fixed before these passing
  runs. No server/browser validation or new heavy makeDHexaMesh generation was
  performed; these checks establish numerical input/preview/export parity rather
  than a newly generated adaptive-mesh acceptance result.

D1 files: `mtvis/io_parsers.py`, `mtvis/callbacks/model_building_callbacks.py`,
`mtvis/layout/main_layout.py`, new `tests/test_topography_source_ownership.py`,
updated fixture/dependency assertions in `tests/test_branch_origin_ownership.py`,
`tests/test_branch_data_ownership.py`, `tests/test_branch_physics_ownership.py`,
`tests/test_dhexa_callback_state.py`, and this appended checkpoint. Earlier
working-tree changes, baseline JSON and Phase-A/B/C history are preserved.

**Still intentionally shared for D2:** `use-topography-checkbox` and
`topography-decimation`, source upload/path selection and immutable source
stores. Existing Regular advanced controls and D N/radius/epsilon remain
branch-specific. No independent relief enable/decimation controls, Auto/Manual,
recommendation/reset UX, ocean/IDW redesign or origin/data/rho/depth changes
were introduced. Phase D1 is complete. STOP; D2 has not begun.

## Phase-D2 checkpoint: private relief processing ownership (2026-09-14)

Phase D2 is complete. This checkpoint appends to, and does not supersede the
historical evidence in, the Phase-A/B/C/D1 checkpoints. Current production source
and the registered callback graph are the authority for the resulting ownership.
No Phase E/F/G, horizontal controls, new relief algorithm or freshness redesign
was introduced.

### Private configuration and shared source boundary

- Regular: `regular-use-topography-checkbox` and
  `regular-topography-decimation`.
- D-Hexa: `dhexa-use-topography-checkbox` and
  `dhexa-topography-decimation`; existing `dhexa-topography-max-points`,
  `dhexa-topography-search-radius`, `dhexa-topography-epsilon` remain D-only.
- Both new enable controls default to False and both factors default to 1,
  independently from component defaults. No callback writes these controls,
  copies sibling values, resets them on disable/enable, or resets them on source
  replacement. Previous shared editable IDs are removed from production.
- One `source-topography-store` and one `source-topography-meta-store` remain
  common and full-resolution, with `import_topography_xyz_callback` their only
  writer. D1 source identity/hash, parser provenance and coordinate interpretation
  are unchanged. Source metadata contains no branch factor/enable, origin,
  processed hash, local coordinates, station diagnostics or model coverage.

### Processing, derived metadata and hashes

Regular source + Regular factor -> `process_regular_topography` ->
`topography-grid-store` / `topography-meta-store` -> unchanged Regular preview,
coverage, ModEM and Regular FEMTIC consumers. These retained IDs are explicitly
documented in production and tested as **Regular-only derived state**, avoiding
mechanical renaming. The coverage callback alone adds current Regular model
extent, covered sides and clipped-cell diagnostics; D never reads either store
as relief truth or freshness input.

D source + D factor -> transient `_effective_topography` during D export and
actual-metrics evaluation -> existing D origin/model-frame alignment and exact
pointwise geographic projection -> unchanged land-only `topo.xyz` / TOPO
serialization and `_dhexa_topography_provenance`. There is no extra persistent
topo array or new D metadata store: generated metrics already retain D's
effective provenance. N/radius/epsilon remain interpolation settings, independent
of the source-grid decimation factor.

Both paths reuse unchanged `process_topography_source` and
`_decimate_regular_grid`. Native-grid averaging precedes projection/alignment.
No adaptive/bilinear sampling, taper, ocean/material, station elevation,
air-layer, covariance, serializer-axis/unit/sign or interpolation math changed.
Regular retains ocean/bathymetry behavior; D continues rejecting negative
elevations. Projected input does not acquire a geographic transformation.

`source_sha256` remains the immutable parsed-source signature. Each branch's
`content_sha256` retains D1's signature of its effective decimated native X/Y/Z.
Distinct factors can produce distinct processed hashes with the same source
signature. Origin/local-coordinate changes remain identified by existing frame,
plan and serialized-geometry predicates, rather than changing native-node hashes.

### Enable, source replacement and D freshness

Regular enable affects its existing relief-off/on preview/export and air-editor
routes only. D disable retains exactly `{"enabled": False}` provenance and the
existing generation route without topo.xyz. Factor edits while disabled remain
preferences; D's normalized disabled output/provenance acquire no factor/hash
noise. Re-enabling applies the latest own factor without resetting it.

D generated freshness consumes only D enable/factor/N/radius/epsilon and the
shared immutable source for relief provenance. Incompatible D relief edits or
enabled-D source replacement stale the previous generated package; regeneration
restores current status. Regular relief, sampling/taper/ocean/air and coverage
edits do not alter D topo.xyz/provenance, its geometry fingerprint or its current
predicate. The actual-metrics callback's existing Regular preview input remains
comparison-text-only and is explicitly excluded from recursive freshness
dependency checks. Existing geometry cache and serialized-file fingerprint code
are unchanged.

Source replacement updates both enabled consumers, source/processed hashes and
relevant D provenance while preserving each branch's enable, factor and advanced
settings. A disabled branch retains its existing disabled output semantics.

### UI and display ownership

The single upload/path/big-file source section is now before the strategy tabs,
in an initially open native Details section, accessible to both branches. The
Regular relief accordion, including its enable/factor, sampling/taper/ocean and
air controls, is inside the Regular TabsPanel. Structural inspection discovered
that this accordion previously sat outside that panel; the nesting is corrected.
D enable/factor are next to the existing D N/radius/epsilon controls in the D
TabsPanel. No private relief controls remain in the sibling panel.

The routed map retains Regular derived relief on Regular and obtains D's
effective source/factor overlay on D, without using Regular processed metadata
for the D overlay. Sibling relief-display events are suppressed. Map/slices
remain presentation outputs and never write topo source or configuration state.
No renderer redesign, browser tooling or application server was used.

### Executed validation and numerical parity

- Final focused suite: **278 passed, 50 existing deprecation warnings**, in
  29.27 seconds, across `test_branch_relief_ownership`,
  `test_topography_source_ownership`, `test_branch_origin_ownership`,
  `test_branch_data_ownership`, `test_branch_physics_ownership`,
  `test_dhexa_callback_state`, `test_dhexa_vertical_editor`, `test_io_parsers`,
  `test_main_layout`, `test_model_building_helpers`, `test_femtic_export`.
  This includes **21 new D2 tests**. Intermediate D2/layout run: 25 passed.
- Unchanged pre-A/B/C and pre-D1 expected captures pass: Regular effective
  axes/grid/processed metadata hash, complete preview/material/occupancy/station
  placement, ModEM model/data, Regular FEMTIC serialized inputs, and D FEMTIC
  topo.xyz/TOPO/meshgen inputs. No baseline expected hash was changed.
- Bidirectional enable/factor tests compare complete Regular grid, preview,
  coverage and exports against complete D input files/provenance and current
  predicates. Independent factors 1/4 and 4/1, both processing orders,
  immutable source arrays/meta, off-state factor edits, restoration and source
  replacement under all four enable combinations pass.
- Geographic/projected tests validate independent factors/origins and serialized
  FEMTIC north/east kilometre coordinates and positive-down elevations against
  exact native decimation/projection. The existing D1 projection-before-mean
  counterexample remains intact. Serialized geometry fingerprint changes only
  with effective D relief inputs in the independence tests.
- Additional checks cover Regular advanced settings versus D freshness,
  independent D N/radius/epsilon with unchanged decimation/topo.xyz, unchanged
  Regular outputs during D edits, Regular-compatible marine input versus D
  bathymetry rejection, recursive registered Input/State/store ancestry,
  source-only writers, no config writers, unique source controls/stores,
  private UI nesting/defaults and routed map source ownership.
- Python compilation and fresh app import through pytest pass. Encoding scan
  reports no issues in 29 mtvis files; `git diff --check` passes (existing Git
  LF/CRLF notices only). Initial new-test schema assumptions were corrected;
  the UI test exposed and verified the production accordion nesting correction.
- No new makeDHexaMesh execution or adaptive-mesh acceptance generation occurred.
  Verification establishes numerical preview/export/input parity and ownership;
  browser appearance remains a manual acceptance item.

D2 files: `mtvis/callbacks/model_building_callbacks.py`,
`mtvis/layout/main_layout.py`, new `tests/test_branch_relief_ownership.py`,
updated tests `test_branch_data_ownership.py`, `test_branch_origin_ownership.py`,
`test_topography_source_ownership.py`, `test_dhexa_callback_state.py`,
`test_main_layout.py`, and this appended audit checkpoint. Earlier working-tree
edits in parsers/helpers, baseline JSON and previous phase files are preserved.

**Still shared after D2:** immutable observation upload/source controls and raw
contents, `model-building-source-kind`, `edi-stations-store`, source-only
`model-building-meta-store`; the single topography upload/path/big-file controls
and immutable source-topography grid/meta; reusable parser/decimator/projection/
sampling/serializer/formula code; routed map/slice figures, basemap/label/raster/
zoom presentation preferences and comparison text. No editable relief enable or
factor, processed topo/coverage metadata or effective physical relief truth is
shared. Phase D2 complete. STOP; Phase E/F/G have not begun.

## Phase E read-only closure checkpoint — 2026-09-14

**Verdict: A. PHASE E ALREADY COMPLETE.** The planned recommendation-store
cleanup was completed incrementally in A–D. No production/test changes are
required for Phase E. This checkpoint is the only audit edit; historical
sections above remain unchanged. This verdict closes store ownership, not every
possible shared UI event or freshness issue.

- Current layout/runtime inventory: `model-building-meta-store` is source-only
  metadata (A); `regular-recommendations-store` is Regular derived state (B);
  `dhexa-recommendations-store` is D derived state (C). No recommendation Store
  in obsolete/shared category D. `dhexa-plan-store`, active plan, Z blocks and
  obs templates are private D realizations, not another recommendation authority.
  Regular padding/Z blocks and preview are private Regular realizations.
- Registered recommendation writers are exactly `update_regular_recommendations`
  and `update_dhexa_recommendations`, one per Store, neither `allow_duplicate`.
  Each reads `edi-stations-store`, `model-building-meta-store` and its own
  period min/max, initial resistivity, depth factor and origin east/north.
  Private edits do not reach the sibling recommendation chain, including through
  editors/relief/plan intermediate Stores. Source import is a legitimate joint
  initialization boundary; its two depth-factor States initialize their own
  branches, not sibling controls.
- Source writers are exclusively observation import for station/meta/source-kind
  and topography import for source-topography grid/meta. Raw period bounds/count,
  raw q10 and source frame/default-origin facts are source-owned; station spacing
  is recomputed from source station coordinates, not a separate shared runtime
  authority. `x/east` and `y/north` are same-payload coordinate aliases. q10 and
  spacing in private recommendation results are derived inputs/snapshots, not
  competing source truth. Branch origin edits leave source coordinates/frame
  unchanged. Source immutability here means no branch-edit writer, not frozen
  Python objects or protection against replacing the source.
- Direct Regular consumer: `recalc_rho_dependent_recommendations`, writing only
  Regular padding/Z controls, then Regular preview/ModEM/FEMTIC and routed display.
  Direct D consumers: `recalc_dhexa_vertical_recommendations` and
  `update_dhexa_plan`, then active plan/cuboids/obs/export and routed display.
  Regular preview in D actual metrics is comparison text only, after the current
  predicate; it does not supply D geometry or freshness truth.
- Physical targets (`recommended_first_dz_m`, `target_depth_m`, padding target,
  rho_ref, active periods, branch origins/centers and mesh dimensions) occur in
  helper locals/fresh results, private recommendations/realizations/provenance,
  serializers and display. No shared Store contains editable/derived physical
  targets consumed by both branches. Shared helper argument
  `physical_recommendations` and internal variable `shared` still exist: the only
  production override caller passes Regular's private recommendation dictionary.
  Helpers allocate fresh dictionaries/lists and retain no recommendation state;
  helper runtime globals hold injected functions/logger only.
- Exact historical production IDs are absent: shared-physical recommendation
  Store, D reference-parameters Store, ws rho/depth/origins, dat period min/max,
  old relief enable/decimation. Test occurrences are historical-baseline support
  or absence assertions. Production wording such as “shared physical limits” in
  `dhexa_planner.py` and `physical_recommendations` naming is retained terminology,
  not an active alias, projection or transitional Store.
- Shared whitelist: raw observation upload/source controls, source-kind,
  station/meta records; full-resolution topo source grid/meta and source access
  controls; source CRS/frame/q10/spacing facts; reusable code; routed figures,
  view preferences and comparison text. D geometry cache is process-global but
  D-only execution state, not joint recommendation state.
  **Strict-whitelist exception:** `ws-rho-mode-select` is mutable source-analysis
  selection, not display-only. `update_apparent_rho_figure` reads it plus source
  stations and writes both private rho controls with `allow_duplicate=True`.
  It can overwrite both applied/manual rho values. This is the explicit retained
  Phase-B behavior, not sibling-state copying or a shared recommendation Store;
  separating analysis recommendation from application remains a UX ownership
  issue outside the original Phase-E store cleanup. Both recursive recommendation
  chains therefore include this shared analysis selector. No other joint mutable
  physical/recommendation authority was found.

Concrete Phase-F entry points (identified only; no design/implementation):

1. `update_dhexa_actual_metrics` currently has one combined mesh/archive-current
   predicate using full plan/template, observation configuration, source revision,
   rho/origin and effective topo provenance. It does not independently represent
   geometry-current versus archive-current; stale text conflates them.
2. Generation already filters final `obs_site.dat` membership using serialized
   observe station indices. Geometry fingerprint already hashes final
   `meshgen.inp`, `obs_site.dat`, optional `topo.xyz` and executable bytes. Metrics
   retain obs count/template and fingerprint, but not a standalone final obs-site
   text signature or observe/control signatures for UI freshness comparison.
3. `source_revision` is an observation-import timestamp, not raw-content identity.
   `observe.dat` configuration/source changes participate in archive freshness;
   `control.dat` is currently generated from fixed owner-element mode, with no
   editable control revision. Track actual serialized archive identity without
   expanding geometry cache keys to archive-only inputs.
4. `_run_make_dhexa_mesh_package_once` already reuses exact D geometry, rewrites
   input files and rebuilds the archive; observe/control-only changes are outside
   its geometry key. Cache scope includes executable identity and output/log
   existence. Preserve these boundaries; no cache refactor is required by E.
5. Actual registered export States already exclude sibling geometry/topography:
   the internal union `all_states` is filtered before registration. Remaining
   redundant inputs include `source-topography-meta-store` in D generation/actual
   metrics (effective source metadata replaces it), and Regular FEMTIC
   `model-building-meta-store` / `regular-topography-decimation` (D metrics/relief
   paths use these arguments; Regular already consumes processed relief).
6. Regular preview updates from own state, but previous ModEM and Regular FEMTIC
   downloads/statuses have no equivalent generated provenance/current predicate.
   Their old export freshness after geometry/data/source/relief edits remains F
   scope. Shared rho-analysis application exception above must remain explicit.

Checks executed against current working tree: production source inspection,
exact historical-ID AST scan across `mtvis`, actual layout Store traversal,
registered callback writer/consumer inspection and recursive Input/State tracing
with source import treated as initialization. Existing ownership graph checks
for data/physics/origin/relief plus focused D callback checks: **16 passed,
2 existing Dash deprecation warnings**. An initial console encoding limitation
was resolved with Python UTF-8 output; no source text was rewritten. No solver,
makeDHexaMesh, heavy mesh generation, server/browser, test edit or production edit.
STOP after audit; Phase F/G not started.

## Phase F1 checkpoint — 2026-09-14

Implemented **D-Hexa geometry versus archive freshness and exact export
signatures**. Phases A/B/C/D1/D2/E are preserved. This checkpoint appends to the
historical audit; it does not reinterpret earlier checkpoints as F1 evidence.

### Shared deterministic preparation and exact identities

`_prepare_femtic_package_inputs` in
`mtvis/callbacks/model_building_callbacks.py` contains the existing validation,
projection, relief preparation, ModEM preparation and FEMTIC serialization
chain. Generation and D-Hexa freshness call the same helper. It returns the
actual `meshgen.inp`, `obs_site.dat`, `observe.dat`, `control.dat` and optional
`topo.xyz` texts, serialization results, diagnostics and preparation timings.
It does not invoke makeDHexaMesh. Regular generation uses the same moved code;
Regular freshness is not implemented.

- **Geometry identity:** the existing `geometry_fingerprint` remains the sole
  geometry signature. `_dhexa_geometry_fingerprint` is unchanged: it hashes
  exact UTF-8 `meshgen.inp`, final `obs_site.dat`, optional `topo.xyz`, with the
  existing filename/length framing, then the executable bytes. No duplicate
  `geometry_signature` field and no observe/control addition to the cache key.
- **Final site identity:** `obs_site_sha256` hashes exactly the text passed to
  the package boundary. Membership still follows raw source → branch ModEM
  preparation → FEMTIC observe serializer → `observe_result.station_indices`
  → prepared stations filtered in their existing order → final obs_site
  serializer. Automatic UI template membership/count is not the authority.
- **Observation identity:** `observe_sha256` hashes exactly `observe.dat`
  UTF-8 text after all effective periods/density/components/errors/coordinates
  and final membership have been applied by the existing serializers.
- **Control identity:** `control_sha256` hashes actual `control.dat` UTF-8
  text, including the current fixed owner-element policy. No editable control
  UI was added. Controlled text changes are tested at the signature helper.
- **Archive identity:** `archive_signature` hashes the geometry fingerprint
  and all actual package-input filename/text pairs, sorted by filename and
  length-framed. It therefore binds observe/control, geometry inputs and any
  additional actual package-level input without broadening geometry reuse.
  It identifies effective serialized export inputs; raw source provenance is
  retained and compared independently.

### Active source content versus import event

`source_content_signature` is deterministic SHA-256 over normalized source kind
(`edi` or `modem_dat`) and the active ordered upload batch. Each active upload's
filename and decoded raw bytes are length-framed. Names/order participate because
batch parsing can use them for source/station interpretation. Inactive uploads,
data-URL MIME framing, wall-clock time, editable branch controls and other
metadata do not participate. Byte-identical active content with identical
names/order/kind therefore retains its signature on re-import. This is raw byte
identity, not a claim that differently encoded or reformatted files are identical.

The signature is written to source metadata at import and independently derived
from the current active raw uploads for generation/freshness.
`source_revision` remains an import-event timestamp and a generated diagnostic
snapshot for compatibility. Timestamp equality is no longer a freshness rule.
Different raw content with identical derived export texts retains the same
archive signature but fails the separate source-content comparison.

### Current predicates and metrics compatibility

For complete F1 generated/current records:

```text
geometry_current = generated.geometry_fingerprint == current.geometry_fingerprint
archive_current  = geometry_current
                   AND generated.archive_signature == current.archive_signature
                   AND generated.source_content_signature == current.source_content_signature
```

Missing/invalid current source, plan, configuration or executable cannot prove
freshness. A generated record missing any required F1 identity is explicitly
legacy/unknown: both predicates are false until regeneration. New fields are
`obs_site_sha256`, `observe_sha256`, `control_sha256`, `archive_signature` and
`source_content_signature`; `geometry_fingerprint` is reused. Plans/templates,
configuration/origin/rho snapshots, topology provenance, counts, timings, sizes
and geometry reuse diagnostics remain available but do not override exact input
equality. This also permits effective no-op control edits to remain current.

`update_dhexa_actual_metrics` reports `Geometry: current/stale / unknown` and
`FEMTIC package: current/stale / unknown` separately, or no generated result.
Geometry-current/archive-stale retains the current generated mesh total; stale
geometry labels the total as previous. The Regular preview is read only for the
existing comparison text after D-Hexa freshness has been determined. Added
dependencies are active observation source kind/contents/filenames. No Regular
editable state, new controls or Auto/Manual behavior was introduced.

### Cache, relief, executable and material boundaries

`_DHEXA_GEOMETRY_CACHE`, `_run_make_dhexa_mesh_package_once`, executable arguments,
ZIP writing and the geometry reuse boundary are unchanged. Archive-only edits
reuse geometry, skip the executable and rebuild the archive with current
observe/control. Final-site changes cause a cache miss. New generation records
become fully current in both cases.

Effective D relief decimation/projection/IDW serialization still follows D1/D2.
Enabled relief uses actual topo text and meshgen TOPO policy; disabled relief
omits topo consistently and keeps provenance `{"enabled": False}`. Inactive D
relief controls and all Regular relief controls do not affect D signatures.
Executable byte changes invalidate geometry even with unchanged mtime. Rho stays
in meshgen and conservatively invalidates geometry/cache. Origin may alter final
sites even when meshgen text is unchanged; an outdated plan origin is unknown
until the plan is recomputed.

### Verified tests and parity

Current controlled evidence (no heavy executable, solver, server or browser):

- **35 F1 cases passed** in `tests/test_dhexa_export_freshness.py`: unchanged
  inputs and diagnostic-only plan changes; impedance/tipper errors under both
  source kinds; component/period changes in final station indices; real DAT
  value-only and final-site source edits; identical re-import events and
  distinct raw provenance with identical exports; rho/origin; enabled relief
  factor/N/radius/epsilon/disable; Regular-only edits and inactive D relief
  edits; executable bytes with preserved mtime; each missing required identity;
  invalid current inputs/no generated result; control/additional package inputs.
- The real cache and ZIP writer run around a mocked subprocess. Error-only
  regeneration makes **one** mock executable call across two generations,
  retains geometry members and writes changed observations. Final-site changes
  make **two** calls and change actual obs_site text/hash. Status checks make
  no executable calls. Regeneration restores both current predicates.
- Nine focused files cover F1, prior branch Data/physics/origin/relief,
  source-topography ownership, D callback state/Z editor and FEMTIC serializers:
  **199 passed, 1 failed** initially. The sole remaining failure was a legacy
  import mock supplying literal `"input"` instead of a valid upload payload;
  changing it to base64-framed bytes produced **1 passed** on the focused rerun.
  All **200 distinct cases** are verified passing across these runs. Existing
  Dash/pyproj deprecation warnings remain.
- Existing Phase-A baseline hashes were unchanged for ten EDI/DAT data-policy
  combinations, including export texts, recommendation math and final station
  selection. Prior relief/projection/ownership and serializer tests passed.
  Geometry inputs/arguments/cache semantics were moved/reused without numerical
  changes; actual production geometry was not rerun as part of F1 evidence.
- Changed Python files compile; application imports through the focused tests;
  `python tools/scan_text_encoding.py --root mtvis` found no issues (29 files);
  `git diff --check` passed. Browser wording/layout remains manual acceptance.

F1 changes: `mtvis/callbacks/model_building_callbacks.py`,
`tests/test_dhexa_export_freshness.py`, `tests/test_branch_data_ownership.py`,
`tests/test_branch_physics_ownership.py`, `tests/test_branch_relief_ownership.py`,
`tests/test_dhexa_callback_state.py`, `tests/test_dhexa_vertical_editor.py`, and
this checkpoint. Previous working-tree changes are retained. Test updates use
valid raw-source framing/exact serializer identities rather than obsolete
timestamp/snapshot assumptions; baseline hashes were not rewritten.

### Deferred F2/later work — STOP

Regular ModEM/FEMTIC freshness, general callback State cleanup, redundant
topography/meta State removal, routed display refactoring, global cache redesign
and recommended-versus-applied rho UX remain deferred. The retained
`ws-rho-mode-select` cross-branch analysis application exception is unchanged.
D-Hexa horizontal UI/controls are also deferred. **STOP after Phase F1.**

## Local feature checkpoint — generalized error floor / ceil — 2026-09-14

Implemented branch-private global and optional component error parameters after
F1. Historical phases above remain unchanged. This is a local error-policy
feature; F2 and D-Hexa horizontal controls have not begun.

- Existing global floor IDs remain `{branch}-impedance-error-value` and
  `{branch}-tipper-error-value`. New global ceil IDs are
  `{branch}-impedance-error-ceil-value` and `{branch}-tipper-error-ceil-value`,
  where branch is `regular` or `dhexa`.
- Defaults: Z floor **0.05**, Z ceil **1.0**, T floor **0.02**, T ceil **None**;
  use-floor **True**, use-ceil **False**, all twelve component overrides **None**.
  Backward-compatible mapping uses the old Z/T numeric fields as global floors,
  Z ceil 1.0 and no T ceil or overrides, retaining both switches unchanged.
- The existing Data accordion contains two compact rows of global fields and
  the existing switches. Native `html.Details`, initially `open=False`, holds
  the Russian-titled component/Floor/Ceil grid. Each optional NumberInput is
  empty by default. No recommendation/effective labels, resets, component
  switches or mirrored configuration Store were added.
- Explicit private component IDs are
  `{branch}-{component}-error-{floor|ceil}-value`, with components
  `zxx`, `zxy`, `zyx`, `zyy`, `tx`, `ty`. Controls are canonical editable state.
  `mtvis/error_policy.py` provides pure ID/order decoding and resolution into
  fresh per-component dictionaries. None/empty inherits the corresponding
  global value; a numeric override replaces only its own component/bound.
  Empty T ceil inherits global T ceil, with None globally meaning no upper bound.
- Present numbers must be finite and positive. Zero is rejected, never used
  for inheritance. Error NumberInputs retain min 0.001 with clamping disabled;
  backend validation does not clamp and does not enforce floor <= ceil.
- All Z components retain the exact shared target-period reference
  `R = sqrt(abs(|ZXY| * |ZYX|))`, including the existing single-off-diagonal
  fallback. A component's floor and ceil fractions multiply R, never its own
  amplitude. Nominal `floor * R` remains active with floor OFF. With floor ON,
  valid positive source errors participate in max unless ignored. Configured
  ceil, when enabled, applies min last. Invalid/nonpositive nominal error keeps
  the original early source fallback, bypassing the cap exactly as before.
- TX/TY retain independent base/source/floor behavior. Ignored or unavailable
  source errors use the component/global absolute floor. Otherwise floor ON
  takes max with source; floor OFF uses source. Enabled optional absolute ceil
  applies min last. Default None preserves the former unlimited T behavior.
- EDI still parses absolute source errors as sqrt(abs(variance)), with existing
  edge cases. DAT input errors remain ignored by export. Duplicate merging,
  observation/error interpolation and shared Z-reference computation remain
  before floor/ceil. Full/off_diagonal/none, tipper inclusion, DAT checkbox
  availability, serializer fallbacks and the rho analysis exception are unchanged.
- One `build_modem_data_from_stations` implementation serves Regular ModEM and
  both FEMTIC paths. FEMTIC still reparses prepared ModEM text and applies its
  existing units, formatting boundary and excluded-component -1 error markers.
- Both FEMTIC generation and D freshness receive the same new global fields
  and component controls through `_prepare_femtic_package_inputs`. The geometry
  fingerprint/cache key is unchanged. Error-only effective observe edits leave
  geometry current, alter observe/archive hashes and make the archive stale;
  regeneration reuses cached geometry and restores current predicates. Effective
  no-op/inactive edits remain current. Extreme finite nominal values that overflow
  and remove final observation stations alter actual `station_indices` and
  `obs_site.dat`, invalidate geometry and cause a cache miss through the existing
  serialized membership path. No membership prediction from controls was added.

### Verified evidence

- `tests/test_error_policy.py`: global-only formula parity; single/distinct Z
  floors and caps on the same R; distinct T floors/global and component caps;
  None/empty inheritance; switches OFF; floor > ceil; DAT ignored errors;
  post-interpolation reference/error behavior; source/reference fallbacks;
  invalid finite/positive validation; real EDI variance parsing; six EDI/DAT
  component-mode export cases verifying ModEM rounding, FEMTIC Z scaling and
  Z/T masking; both private UI defaults and registered consumers; bidirectional
  global-floor/global-ceil/component export and F1-signature isolation.
- Expanded `tests/test_dhexa_export_freshness.py`: both source kinds with new
  global/component floor/ceil edits; real cache/ZIP writer around a mocked EXE;
  geometry reuse, changed observe/archive, unchanged final sites and regenerated
  freshness; extreme-error final-site change/cache miss; inherited/inactive edits.
- All ten existing EDI/DAT Phase-A baseline captures/hashes passed unchanged,
  including ceil OFF and ON. No expected baseline was updated.
- Final single focused run across error policy, F1, branch data/physics/origin/
  relief, topo source ownership, parsers, FEMTIC serializers, main layout and
  D callback/Z-editor tests: **371 passed**, 110 warnings. Warnings are existing
  Dash/pyproj deprecations and the retained parser's empty-slice warning exercised
  by negative/NaN source-error cases. Application import passed; encoding scan
  found no issues in 30 mtvis files; `git diff --check` passed.
- No production makeDHexaMesh/solver, server or browser verification was run.
  Visual appearance is a manual acceptance item; layout structure/defaults and
  callback/runtime export behavior are tested.

Changed files: `mtvis/error_policy.py`, `mtvis/io_parsers.py`,
`mtvis/callbacks/model_building_callbacks.py`, `mtvis/layout/main_layout.py`,
`tests/test_error_policy.py`, `tests/test_dhexa_export_freshness.py`, and this
appended checkpoint. **STOP after this feature. F2, horizontal controls and
unrelated changes remain deferred.**
