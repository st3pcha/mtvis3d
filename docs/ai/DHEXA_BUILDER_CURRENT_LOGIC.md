# D-Hexa mesh builder: current production logic

Дата: 2026-09-14. Revision: 2f4f550456d0f2aed1f79305081eab50a5666175.

Начальный аудит на указанной revision: рабочее дерево было чистое; единственная
разрешённая запись в рамках аудита — этот отчёт.
Production и tests не изменены. makeDHexaMesh, application server и browser не
запускались; actual mesh и ZIP не создавались.

Аудит основан на production source, а не только на HANDOFF. Числа Silchar
пересчитаны в памяти на настоящих 40 EDI stations через существующие
recommendations, production callback bodies, planner и serializer, Python -B.
Bodies callbacks извлечены из AST source; registration decorators сняты только
в памяти, функции не изменялись. Counterfactual Nx/Ny рассчитаны математикой
существующего planner, без изменения его production policy.

## Phase 1 checkpoint — independent D-Hexa earth Z editor

Production now reuses the current Regular «Вертикальная ось Z» component and
block-editing behavior with independent D-Hexa IDs/state. No Reset/Restore,
Auto/Manual switch, badges, extra status labels or air controls were added
inside this panel. The existing cuboid mode switch remains unrelated to earth Z.

Changed files: `mtvis/layout/main_layout.py`,
`mtvis/model_building_helpers.py`,
`mtvis/callbacks/model_building_callbacks.py`,
`tests/test_dhexa_callback_state.py`,
`tests/test_dhexa_vertical_editor.py`, and this document.

Data flow: shared physics → existing `_recommend_ws_parameters` →
`dhexa-reference-parameters-store` (recommendation) →
`recalc_dhexa_vertical_recommendations` →
independent `dhexa-vertical-first` + `dhexa-vertical-blocks-store` →
`update_dhexa_plan` overlays effective first/count/factor/blocks on a private
parameter copy → `_build_recommended_reference_model` →
earth `dz[]` → unchanged planner → active plan/serializer/preview/summary/stale state.

Import initializes both editors from the same recommendation, with separately
owned controls/stores. Subsequent editing never reads the other editor.
Shared physical updates follow Regular exactly: first dz returns to its
recommendation; total layer count returns to its recommended count, split evenly
over the existing number of blocks; block growth factors and the new-block
growth field are preserved. Manual first/growth/count changes alone do not
recompute the layer count to fit the physical target depth. Add/remove preserves
total layers, splits counts evenly and assigns the new-block growth to all
resulting blocks, as Regular does. Reimport initializes the recommended settings
again; there is no separate reset interaction or modified state.

New panel IDs: `dhexa-vertical-count`, `dhexa-vertical-first`,
`dhexa-vertical-factor`, `dhexa-vertical-blocks-add`,
`dhexa-vertical-blocks-remove`, `dhexa-vertical-blocks-container`,
`dhexa-depth-z-info`; editable store `dhexa-vertical-blocks-store`;
pattern types `dhexa-pad-block-count/factor`, axis `z`.
Callbacks: recommendation update above, `update_dhexa_vertical_blocks_store`,
`render_dhexa_vertical_blocks`, `update_dhexa_vertical_depth`;
the existing import and plan callbacks gained only the required D-Hexa outputs/inputs.

Validated: 89 focused tests passed, including existing Regular helpers/layout,
D-Hexa planner/state, new independent editing, import success/failure,
recommendation preservation, multiple triggers, count changes, output ownership,
reference dz, cuboid c/Z-center, serialized Z/air and stale-state propagation.
Real 40-station Silchar planner-only check, same audited inputs:

| Earth settings | Earth Nz | Actual depth km | Initial XY | Cuboids | Z-center km | Air Nz | Full Nz | Rough global total |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| Recommended 89 m / 1.20 | 48 | 2811.841 | 13×13 | 8 | 3.8915 | 15 | 63 | 236769 |
| Manual 50 m / 1.10, keep count | 48 | 48.010 | 13×13 | 8 | 8.252 | 10 | 58 | 411760 |
| Manual 50 m / 1.10, edit count | 90 | 2656.011 | 13×13 | 8 | 8.252 | 16 | 106 | 463909 |

Manual 48-layer cuboid c km:
16.504, 48.762, 79.516, 79.516, 79.516, 79.516, 79.516, 79.516.
Reference dx/dy, initial XY, cuboid a/b, subdivision levels and safe lh stayed
identical. Recommended initial geometry/cuboids and complete serialized grid text,
including air, match the pre-editor production path numerically.
FEMTIC automatic air construction is unchanged; only its earth dz input can change.
The single full-component comparison against HEAD confirms the Regular Z subtree
is unchanged and the D-Hexa Z subtree is identical after ID remapping.
Changed Python files compile; mtvis encoding scan passes (29 files);
git diff --check passes. No makeDHexaMesh, server or browser was run.
Field clipping remains a manual UI acceptance check. The audit sections below retain historical source line numbers
for the revision above; changed ownership/semantics are updated where relevant.

## 0. Выводы и доказательность

- D-Hexa создаёт собственную rectilinear reference geometry: dx/dy/dz, origin,
  core/padding/projection metadata. Используется общий Regular/ModEM mesh helper
  с allocate_res_model=False: res_model и covariance_mask равны None.
- Текущая Regular grid/tab не является входом D-Hexa. Shared controls с ws- ids
  (rho/depth factor/origin) действительно влияют; Regular grid editors — нет.
- Global background target: median положительных nearest-neighbour distances
  /3, rounding к 10 м, min10 м. Upper clamp отсутствует.
- Target padding per side = 3*p(Tmax,rho_ref); pad growth1.35, first=core edge.
  Reference core дополнительно имеет5 uniform margin cells с каждой стороны.
- Recommended earth growth1.2; effective first/count/growth come from the independent
  D-Hexa Z editor. Initial earth dz сохраняются. Air строится отдельно serializer:
  first=min earth dz, growth2, geometric sum closest to actual earth depth.
- Initial Nx/Ny выбираются формулой с outer coarse-level transition guard;
  fixed13, preferred8 levels и odd/even constraints отсутствуют.
- Cuboid a/b — охват reference cells с widths строго меньше parent threshold;
  explicit extra balancing halo/margin отсутствует. Cuboid levels могут пропускаться.
- Cuboid earth bottom выбирается по dz<=attainable child edge E, не по safe lh.
- Silchar: reference154 east ×79 north ×48 earth; initial13×13×48 earth;
  serializer добавляет15 air layers → DIVISION_NUMBERS 13 13 63; cuboids8.

**Подтверждено production code:** формулы, dependencies, defaults, serializers и
overrides. **Подтверждено source data + controlled in-memory calculation:**
Silchar numbers ниже. **Подтверждено retained experiment, не повторено здесь:**
strict executable split behaviour и motivation for safe lh/2:1 guard.
**Не проверено:** actual adaptive cell count, deformation, residual balancing,
generation performance и browser layout. Rough estimate не заменяет actual mesh.

## 1. Complete builder chain

### 1.1 Exact source map

Сокращения ниже обозначают именно эти locations; номера фиксируются на revision
выше. Links ведут к source относительно docs/ai.

| Код | Exact file / function |
|---|---|
| APP | [mtvis/app.py:115](../../mtvis/app.py#L115) model_building_helpers.configure_runtime; [app.py:170](../../mtvis/app.py#L170) register_model_building_callbacks; :178 передаёт _recommend_ws_parameters как recommend_ws_parameters |
| UI | [layout/main_layout.py:3102](../../mtvis/layout/main_layout.py#L3102) stores; controls около3347,4181,4427,4560,4842–4999 |
| UP | [app_runtime.py:86](../../mtvis/app_runtime.py#L86) AppRuntime.read_uploaded_edi_batch / read_uploaded_modem_batch -> decode_uploaded_text -> io_parsers.read_edi_content / read_modem_content; injected through APP:174-175 |
| IMP | [callbacks/model_building_callbacks.py:1241](../../mtvis/callbacks/model_building_callbacks.py#L1241) _read_model_building_source_dataset; :1262 _populate_projected_station_xy; :1379 import_model_building_data_callback |
| STORE | [model_building_helpers.py:1348](../../mtvis/model_building_helpers.py#L1348) stations_to_store_payload; :1390 stations_from_store_payload |
| PROJ | [io_parsers.py:1003](../../mtvis/io_parsers.py#L1003) project_stations_to_model_xy_m |
| PHYS | [model_building_helpers.py:47](../../mtvis/model_building_helpers.py#L47) _penetration_depth_m; :72 _short_period_station_penetration_depths; :114 _recommended_vertical_first_m; :137 _recommended_target_depth_m |
| REC | [model_building_helpers.py:156](../../mtvis/model_building_helpers.py#L156) _recommend_ws_parameters, particularly274–433 |
| SH | [callbacks/model_building_callbacks.py:1662](../../mtvis/callbacks/model_building_callbacks.py#L1662) update_shared_physical_recommendations |
| RP | [callbacks/model_building_callbacks.py:1719](../../mtvis/callbacks/model_building_callbacks.py#L1719) update_dhexa_reference_parameters |
| REF | [callbacks/model_building_callbacks.py:1288](../../mtvis/callbacks/model_building_callbacks.py#L1288) _build_recommended_reference_model; :186 _dhexa_reference_model |
| MESH | [io_parsers.py:2236](../../mtvis/io_parsers.py#L2236) build_modem_ws_model_from_stations; particularly2430–2524,2867,2948 onward |
| SERIES | [io_parsers.py:1250](../../mtvis/io_parsers.py#L1250) _make_geometric_series; :1318 _make_geometric_series_blocks; :1354 _round_positive_monotonic |
| SHIFT | [io_parsers.py:1387](../../mtvis/io_parsers.py#L1387) _pick_node_safe_origin_shift |
| PLAN | [dhexa_planner.py:341](../../mtvis/dhexa_planner.py#L341) plan_dhexa_mesh; :34 _required_interval |
| PC | [callbacks/model_building_callbacks.py:2875](../../mtvis/callbacks/model_building_callbacks.py#L2875) update_dhexa_plan |
| LH | [dhexa_planner.py:44](../../mtvis/dhexa_planner.py#L44) attainable_horizontal_edge_km; :58 automatic_lh_interval_km |
| ZC | [dhexa_planner.py:333](../../mtvis/dhexa_planner.py#L333) _shift_automatic_cuboids_down |
| MAN | [dhexa_planner.py:211](../../mtvis/dhexa_planner.py#L211) evaluate_dhexa_plan; callbacks:2933 update_manual_dhexa_editor, :2985 update_active_dhexa_plan |
| OBS | [dhexa_planner.py:286](../../mtvis/dhexa_planner.py#L286) plan_obs_site_template; callbacks:3015 update_obs_site_automatic_template, :3035 update_obs_site_custom_editor, :3076 update_active_obs_site_template |
| TOPO | [io_parsers.py:219](../../mtvis/io_parsers.py#L219) read_topography_xyz_content; :2021 _reproject_geographic_surface_points; callbacks:1757 import_topography_xyz_callback, :470 _prepare_dhexa_topography |
| SER | [femtic_export.py:260](../../mtvis/femtic_export.py#L260) build_femtic_rectangular_meshgen; :194 _model_edges_km; :223 _make_air_edges_km |
| OSER | [femtic_export.py:721](../../mtvis/femtic_export.py#L721) build_femtic_obs_site; :714 build_femtic_minimal_obs_site; :154 _station_xy_km |
| GEN | [callbacks/model_building_callbacks.py:5003](../../mtvis/callbacks/model_building_callbacks.py#L5003) generate_femtic_mesh_callback, particularly5121–5292 |
| STALE | [callbacks/model_building_callbacks.py:3185](../../mtvis/callbacks/model_building_callbacks.py#L3185) update_dhexa_actual_metrics; :512 _dhexa_topography_provenance; :56 _dhexa_geometry_fingerprint |

### 1.2 Exact input/output transitions

| Transition | Callback/helper | Input fields | Output fields |
|---|---|---|---|
| Uploaded observations → parsed stations | IMP _read_model_building_source_dataset → UP AppRuntime.read_uploaded_edi_batch/read_uploaded_modem_batch -> io_parsers.read_edi_content/read_modem_content | edi-upload or model-building-dat-upload contents/filenames, source kind | dataset.stations, metadata, imported/skipped counts |
| Geographic stations → absolute metric XY | IMP _populate_projected_station_xy → PROJ | station.lat/lon; inferred EPSG | station.x=east, station.y=north; projection.east/north/x/y/center_east/center_north/model_epsg/valid_mask |
| Import → stores/initial controls | IMP → REC/_recommend_dat_period_grid/STORE | parsed frequencies/coords; ws-depth-factor | edi-stations-store; model-building-meta-store including raw q10; initial Regular recommendation and dat-period-min/max |
| Physical controls → shared recommendation | SH → REC/PHYS | edi-stations-store.data, model-building-meta-store.data, dat-period-min/max.value, ws-initial-resistivity.value, ws-depth-factor.value, ws-origin-easting/northing.value | shared-physical-recommendations-store.data, exact14 fields below |
| Shared physics → private recommendation | RP → REC | shared store + station store; explicit DHEXA_BACKGROUND_RESOLUTION_SPACING_DIVISOR=3.0 | dhexa-reference-parameters-store.data: core sizes/counts/margins, horizontal_pad_count/first/factor/blocks_x/y, vertical_count/first/factor/blocks, physical fields |
| Recommendation + D-Hexa earth Z state → reference geometry | PC → REF _build_recommended_reference_model → MESH → SERIES/SHIFT | stations, private parameters/local origin with D-Hexa first/count/factor/blocks overlay, allocate_res_model=False; no topo | temporary model.dx/dy/dz/origin/core/pad/shift/projection metadata; res_model=None/covariance_mask=None |
| Reference normalization | REF _dhexa_reference_model | model.dz/topography_air_layers/origin | earth-only dz; origin Z=0; other metadata preserved |
| Reference → automatic D-Hexa plan | PLAN → ZC/LH/_estimate_cells | reference.dx/dy/dz/origin/core_cell_size_x_m/core_cell_size_y_m/rotation/metadata | initial_model/cuboids/metrics/warnings; PC adds station/physical metrics; dhexa-plan-store.data |
| Automatic/manual → active plan | MAN callbacks | dhexa-mode, auto plan, dhexa-manual-cuboids-table a_km/b_km/c_km/lh_km, dhexa-center-x/y/z, dhexa-rotation | dhexa-active-plan-store.data with mode; summary/editor; invalid→None |
| Active plan → automatic obs template | OBS callbacks | active plan + original station store | obs-site-auto-template-store.data with two items; count |
| Obs disabled/auto/custom → active template | OBS callbacks + OSER validation | obs-site-enabled, obs-site-mode, automatic template, custom length_km/lh_km/oblateness, stations, active plan | obs-site-active-template-store.data or None; summary/style |
| Relief upload/path → store | TOPO import | topography-upload or path/big-file mode, topography-decimation; stations for coverage metadata | topography-grid-store x_values/y_values/z_grid/meta; topography-meta-store content_sha256/source/CRS/decimation |
| D export → prepared relief | GEN → TOPO _prepare_dhexa_topography | use-topography-checkbox, raw relief, initial model EPSG/center metadata, re-parsed original stations | model copy.topography_center_east/north; geographic surface copy.east_grid/north_grid 2D; projected source passes through |
| Initial model + cuboids + topo → meshgen | GEN → SER | model, UI initial_resistivity, cuboids, optional topo, D topo N/radius/epsilon | serializer dict.text/nx/ny/nz/air_layer_count/topography_text/cuboid_count/metrics; meshgen.inp and optional topo.xyz |
| Observations → selected local stations | GEN → io_parsers.build_modem_data_from_stations/read_modem_content → femtic_export.build_femtic_observe_data_from_stations | original source data, period min/max/density, components/errors, model EPSG/center_east/north | prepared local stations; observe.dat; observe_result.station_indices |
| Selected sites/template → obs_site | GEN:5270 → OSER | prepared stations included in observe sections, enabled/active template | obs_site.dat/site_count; disabled text0/0 |
| Input texts → executable boundary | GEN:5285 onward | meshgen.inp/obs_site.dat/optional topo.xyz/observe.dat/control.dat | input_files dict passed to _run_make_dhexa_mesh_package; audit does not call it |

Exact shared fields: period_min, period_max, initial_resistivity, rho_ref,
depth_factor, short_period_pd_q10, station_spacing_m, recommended_first_dz_m,
target_depth_m, target_padding_each_side_m, local_origin_east, local_origin_north,
center_lat, center_lon.

STORE rebuild creates stations with frequencies=[]: stored curves serve plotting,
not full source frequencies. q10 therefore comes from import metadata; current
Tmin/Tmax come from explicit controls. q10 is not recomputed from newly selected
Tmin. Original observations are re-parsed for export, not taken as full frequencies
from edi-stations-store.

### 1.3 Dependency graph

~~~mermaid
flowchart TD
  S[Uploaded EDI / ModEM stations] --> I[Import: projected XY + raw-data q10]
  I --> SS[edi-stations-store]
  I --> M[model-building-meta-store]
  P[Tmin / Tmax / rho / depth factor / origin] --> SH[shared-physical-recommendations-store]
  SS --> SH
  M --> SH
  SH --> RP[dhexa-reference-parameters-store: divisor 3]
  SS --> RP
  RP --> ZE[Independent D-Hexa Z controls / blocks]
  ZE --> R[Private rectilinear dx / dy / dz + origin; no 3D volume]
  RP --> R
  SS --> R
  R --> G[Uniform initial XY; preserved earth dz]
  R --> C[Global footprints and earth bottoms]
  G --> L[Serialized parent-child safe lh]
  C --> Z[Common downward Z-center]
  Z --> A[Automatic or manual active cuboids]
  L --> A
  G --> A
  A --> O[Automatic or custom shared obs-site template]
  SS --> O
  T[Shared topo source / decimation / enabled] --> TP[Exact geographic point projection and alignment]
  A --> TP
  A --> SER[Serializer: air + X/Y/Z + CUBOIDS + TOPO]
  TP --> SER
  N[D topo N / radius / epsilon] --> SER
  S --> OBS[Period/component preparation and observe station selection]
  P --> OBS
  A --> OBS
  O --> OS[obs_site.dat for selected local stations]
  OBS --> OS
  SER --> F[meshgen.inp + optional topo.xyz]
  REG[Regular controls / ws-preview-model-store] --> CMP[Regular comparison and shared display]
  A --> CMP
~~~

Graph expresses dependencies. Actual PLAN order: geometry/bottoms → Z-center →
initial_model → safe lh fields → estimate. Safe lh is not an input to auto Z-center.

## 2. Parameter ownership table

S=shared physical/data input; D=private D-Hexa state/policy; R=Regular-only.
REC/PLAN/etc refer to exact source map above. “Indirect” means physical changes
can change the value; there is no separate D-Hexa control.

| Parameter | Physical meaning | Units | Source | Formula/default | Dynamic or fixed | User editable? | Shared / Regular-only / D-Hexa-only | What changes it | What it affects | Where serialized |
|---|---|---|---|---|---|---|---|---|---|---|
| Stations XY | Survey geometry | m | IMP/PROJ/STORE | EDI projected; DAT XY | dynamic | upload | S | source/CRS | spacing/core/positions | grid bounds indirectly; obs_site/observe XY |
| Station elevation/Z | Source elevation | m | source/STORE | source value | dynamic | upload | S | source | not auto grid/site Z; topo has own elevations | obs_site fixed0; observe coordinate row has no explicit Z |
| Tmin | Shortest export period | s | dat-period-min/SH | imported min or valid override | dynamic | yes shared | S | control/import | pmin/first dz; selected observations | Z indirectly; observe frequencies |
| Tmax | Longest export period | s | dat-period-max/SH | imported max or valid override | dynamic | yes shared | S | control/import | pmax/depth/padding | XYZ/cuboids indirectly; observations |
| rho / initial_resistivity | Halfspace physical reference + initial material rho | ohm m | ws-initial-resistivity/SH/REC | imported/default100; positive; rho_ref=max(rho,1) | dynamic with fixed floor | yes shared | S | control | penetration/depth/padding/material | INITIAL_RESISTIVITY,6 decimals |
| Depth factor | Desired depth multiplier | dimensionless | ws-depth-factor/PHYS |4; invalid fallback4 | dynamic/default fixed | yes shared | S | control | earth count/Z/air/available bottoms | Z indirectly |
| Characteristic station spacing | Median positive NN distance | m | REC:274–293 | median NN; usual no-positive-NN fallback5000 | dynamic | indirect | S | station XY | background h | no direct keyword |
| Obs/display spacing | NN median for local sites/metrics | km | callbacks:203 | includes zero NN; <2→NaN | dynamic | indirect | D helper on S data | stations | obs lengths/metric | obs lengths indirectly |
| q10 penetration metric | Low source short-period penetration percentile | m | PHYS/import metadata | per-station minimum XY/YX p at shortest usable period, then quantile.10 | dynamic on import | no direct | S | input frequencies/impedance | controlling first dz | Z indirectly |
| Halfspace pmin/pmax | Used penetration length | m | PHYS:47 | sqrt(rho*T/(2*pi*mu0)); mu0=4*pi*1e-7 | dynamic | via T/rho | S | T/rho | dz/depth/padding | indirectly |
| First earth dz | Surface earth thickness | m | PHYS:114/RP | max(round(min(pmin,q10)/5),1); no q10→pmin | dynamic | yes, D-Hexa upper-layer field | S recommendation/D editor | Tmin/rho/q10 or D editor | ref/initial Z/cuboid bottoms/air | Z_COORDINATES |
| Target max depth | Desired earth bottom | m | PHYS:137 | depth_factor*pmax | dynamic | via S, no direct D depth | S | Tmax/rho/factor | earth count | Z indirectly; actual can overshoot |
| Target horizontal padding | Extra extent each side beyond core margins | m | REC:355–363 |3*pmax | dynamic/multiplier fixed | no D padding control | S recommendation | Tmax/rho | padding count/domain | XY indirectly |
| Background target resolution | Desired global core edge | m | RP/REC:302 | max(10,10*np.round(spacing/3/10)) | dynamic | no direct D control | D from S spacing | spacing/divisor | refXY/initialXY/levels | indirectly XY/CUBOIDS |
| Spacing divisor | Station-density engineering ratio | dimensionless | callbacks:39 |3.0 | fixed | no | D | production constant | target h | indirect |
| Base reference core counts | Bbox cells | count | REC:310–312 | max(1,ceil(max(station extent,h)/h)) per axis | dynamic | no D control | D | bbox/h | core lengths | XY/a/b indirectly |
| Core directional margins | Extra uniform cells each side | cells | REC:314–319 |5 on all4 sides | fixed | no D control | D; R has own editors | policy | core/domain/footprints | XY/a/b indirectly |
| Padding first edge | First cell outside uniform core | m | REC:366–367 |h per axis, duplicates core edge | dynamic rule fixed | no D control | D |h | geometric sequence | XY indirectly |
| Padding growth | Raw consecutive edge ratio | dimensionless | REC:364–365 |1.35 both axes | fixed | no D control | D; R separate | policy | domain/M/footprints/N | XY/cuboids indirectly |
| Number padding cells/stopping | Minimum raw geometric count covering target | count | REC:369–391 |ceil(log(1+P*(g-1)/first)/log(g)) | dynamic | no D control | D |P/h/g | reference extent | indirectly |
| Actual padding extent | Rounded pad sum | m | MESH/SERIES |sum(round3sig(first*g^k)); no last trim | dynamic | no D control | D |sequence/count | domain/grid/levels | XY |
| Vertical growth | Raw earth thickness ratio | dimensionless | REC:416 + D Z blocks |recommended1.2 | editable | yes, block factors/new-block field | D; R separate | D editor | Z/bottoms; recommended count from physics | Z indirectly |
| Earth layer count | Count of earth dz | count | REC:433 + D Z blocks |recommended ceil(log(1+D*(1.2-1)/first)/log(1.2)); effective sum(block counts) | dynamic | yes, block counts | D |physics recommendation or D editor | initial earth Nz/full Nz | full DIVISION_NUMBERS after air |
| Actual earth depth | Rounded earth sum | m | MESH/SERIES |sum(rounded effective block dz), full last cell | dynamic | derived from D Z fields | D |first/count/growth | bottoms/air target | final Z |
| First air dz | Air cell adjacent to reference ground | km | SER:293 |min(earth dz)/1000 | dynamic | no D control | D/FEMTIC |earth dz |air sequence | Z |
| Air growth | Upward air thickness ratio | dimensionless | femtic_export:11/:219 |2.0 | fixed | no D UI; API allows | D/FEMTIC |policy/API |air count/top | Z indirectly |
| Air target/count/top | Closest geometric sum to actual earth depth | km/count | SER:223 |append iff next total is strictly closer; top=-sum | dynamic | no D control | D/FEMTIC |earth sum/min dz |air/full Nz | DIVISION_NUMBERS/Z |
| Nominal air_layer_count | API argument | count | SER signature |default7, unused in body | fixed unused | no D UI | D/FEMTIC API |nothing |nothing |nowhere |
| Air resistivity | Initial air material rho | ohm m | femtic_export:12/SER |1e10 | fixed GEN path | no D UI; API allows | D/FEMTIC |policy/API |materials | AIR_RESISTIVITY |
| Initial Nx internal east | Coarse east cell count | count | PLAN:374 |max(1,ceil(L_east/Htarget)) | dynamic | no | D |domain/h/M |topology/E/levels | serializer Y count |
| Initial Ny internal north | Coarse north cell count | count | PLAN:375 |max(1,ceil(L_north/Htarget)) | dynamic | no | D |domain/h/M |topology/E/levels | serializer X count |
| Initial Nz / initial_nz | Earth-only count in plan | count | PLAN metrics |len(ref dz) | dynamic | no | D |earth controls |earth initial_cells |not full serialized Nz |
| Serialized Nz | Air+earth layers | count | SER |len(dz)+air count | dynamic | no | D/FEMTIC |earth/air |full initial geometry | DIVISION_NUMBERS |
| Initial XY widths | Uniform coarse widths per axis | m | PLAN:376–387 |L_east/Nx, L_north/Ny; diff(linspace) | dynamic | no | D |Nx/Ny/domain |E/lh/levels | X/Y_COORDINATES swapped |
| Initial XY extents | Entire private reference outer bounds | m→km | PLAN:385–387 |preserve reference first/last nodes | dynamic | no D control | D |core/pad/SHIFT |domain | X/Y_COORDINATES |
| Initial Z coordinates | Negative air,0 ground, positive earth | km | SER:194/:223/:309 |concat(air[:-1],r_[0,cumsum(dz)]/1000) | dynamic | no D control | D |earth/air |vertical geometry | Z_COORDINATES |
| z=0 | Undeformed reference surface | km | REF:199/SER:213/:256 |origin Z normalized; earth rebased; air final0 | fixed semantic | no | D/FEMTIC |not user setting |interface/site/TOPO semantics |explicit Z0; obs_site Z0 |
| Reference level count r | Dyadic largest reference edge versus h | count | PLAN:363 |max(1,ceil(log2(M/h))) | dynamic | no | D |outer pad edge/h |initial coarse target |not direct |
| Initial sizing exponent j | Outer transition guard exponent | count | PLAN:369 |max(1,r-1) | dynamic rule fixed | no | D |r |Htarget/NxNy |indirect |
| Global cuboid count | Retained dyadic zone count | count | PLAN:406–444 |n=max(1,ceil(log2(H/h))); skip empty/duplicate | dynamic | manual row count | D |XY thresholds/manual rows |global zones | CUBOIDS count |
| Cuboid a | Full north footprint | km | PLAN:415–421 |2*max(Cnorth-lo,hi-Cnorth)/1000 | dynamic | manual only | D |refdy threshold/center |north reach | CUBOIDS a |
| Cuboid b | Full east footprint | km | PLAN:411–421 |2*max(Ceast-lo,hi-Ceast)/1000 | dynamic | manual only | D |refdx threshold/center |east reach | CUBOIDS b |
| Raw cuboid c | Pre-shift full depth length | km | PLAN:428–439 |2*B; B=last cumulative dz with dz<=E; fallback first | dynamic | no separate raw UI | D |dz/E |intended bottom |not serialized raw |
| Final cuboid c | Full length around common Z | km | ZC |2*(B-Cz) | dynamic | manual only | D |B/min B |earth/air reach | CUBOIDS c |
| Common X/Y center | Center finest required reference intervals | km | PLAN:389–401 |interval midpoints; fallback entire-axis midpoint | dynamic | manual only | D |refXY/threshold/SHIFT |all footprints | CUBOIDS X=north/Y=east |
| Common Z center | Common downward shift | km positive down | ZC |min(B_i)/2 | dynamic | manual only | D |smallest B |air reach | CUBOIDS center Z |
| Rotation | Cuboid footprint orientation | degrees | PLAN:446/MESH |auto0; finite metadata else0 | fixed auto/manual dynamic | manual only | D |field |zones, not rotation of initial coordinate arrays | CUBOIDS rotation |
| Attainable edge E | Dyadic max horizontal child edge | km | PLAN:427 |H/2^level; H=max(initial dx,dy)/1000 | dynamic | manual via lh | D |H/level |depth selection/obs |diagnostic, no separate keyword |
| Safe global lh | Strict split limit inside child-parent interval | km | LH |serialized midpoint with quarter margins/fallback fractions | dynamic/policy fixed | auto no; manual literal | D |serialized initial widths/level |split stop | CUBOIDS lh,12 decimals |
| obs_site enabled | Optional station-local refinement | bool | UI:4901/GEN |defaultFalse | dynamic | yes | D |checkbox |local refinement |disabled0/0 or site rows |
| obs_site levels | Per-site shared template count | count | OBS |auto exactly2; custom>=1 | fixed auto | custom rows | D |mode/table |zones |per-site count |
| Obs inner target | One dyadic step finer than global | km | OBS:297 |e_local=globalE/2 | dynamic rule fixed | custom via lh | D |active global edge |local resolution |safe local lh indirectly |
| Obs inner length | Local characteristic zone size | km | OBS:301 |min(max(3*localE,spacing),6*localE) | dynamic/bounds fixed | custom only | D |spacing/globalE |local footprint |obs_site length |
| Obs outer length | Local transition zone size | km | OBS:302 |max(2*inner,3*globalE) | dynamic/multipliers fixed | custom only | D |inner/globalE |transition |obs_site length |
| Obs lh | Local and global split limits | km | OBS:303–308/LH |safe at global_level+1 and global_level | dynamic | custom literal | D |initial geometry/global level |local stop |obs_site lh |
| Oblateness | Executable local shape parameter | dimensionless | OBS/OSER |auto0; custom finite<1; negative allowed | fixed auto | custom | D |table |local zone shape |obs_site third field |
| Obs site XYZ | Selected local observation positions | km | GEN:5270/OSER |X=station.y/1000,Y=station.x/1000,Z=0 | dynamicXY/fixedZ |source/origin, no site editor | D on S data |observations/origin |local positions/count |obs_site coordinates |
| Origin E/N | Absolute origin for local frame | m | UI/SH/PROJ |rounded projected bbox midpoint or explicit override | dynamic | yes shared | S |controls/stations |metadata/local observations/topo |subtracted for sites/topo, not absolute grid coords |
| Model CRS/EPSG | Common metric projection | EPSG | PROJ/MESH |UTM inferred from bbox geographic center; one CRS | dynamic | no dedicated D CRS UI | S |lat/lon/API EPSG |geometry alignment |metadata only; no EPSG keyword |
| Topo source/enabled | Terrain input | m/bool | TOPO stores/shared switch |complete regular XYZ/ASC parser; optional decimation | dynamic |yes upload/path/switch | S input/D export |source/decimation |future deformation |topo.xyz/TOPO |
| Topo N | Maximum interpolation points | count | UI:4960/SER |3; positive integer | dynamic/default fixed |yes D | D |control |interpolation |TOPO N |
| Topo radius | Interpolation search radius | km | UI:4972/SER |3.0; positive | dynamic/default fixed |yes D | D |control |interpolation |TOPO radius |
| Topo epsilon | Interpolation distance parameter | km | UI:4984/SER |.001; positive | dynamic/default fixed |yes D | D |control |interpolation |TOPO epsilon |
| Periods per decade | Observation resampling density | count/log decade | _recommend_dat_period_grid/GEN |default5 | dynamic |yes export | S/export |control |selected frequencies/sites, not global plan |observe; site membership indirectly |
| Regular cells-between-points | Regular core density | dimensionless | ws-cells-between-points |default5 | dynamic |yes R | R |control |Regular XY/comparison only |no D serialization |
| Regular padding/first/growth/margins | User Regular horizontal sequence | mixed |R editors/stores |editable blocks/fields | dynamic |yes R | R |editors |Regular mesh/comparison |no D serialization |
| Regular vertical first/growth/blocks | User Regular earth sequence | mixed |R editors/stores |editable; default growth1.2 | dynamic |yes R | R |editors |Regular mesh/comparison |no D serialization |
| Regular air/sampling/taper/ocean/material | Regular relief/occupancy controls | mixed |R editors |existing R policies | dynamic |yes R | R |editors |Regular grid/occupancy/comparison |no D serialization |

**Currently nonexistent D-Hexa controls:** direct physical padding override,
manual initial Nx/Ny or coarse dx/dy, direct max-depth field and air blocks.
First dz/earth growth/block counts now use the independent D-Hexa Z editor.
Remaining computed policies have no D UI controls. Explicit a/b
balancing halo cell count does not exist. air_layer_count exists in API but has
no effect. Helper API parameters are not evidence of UI override ownership.

## 3. Shared physics versus private D-Hexa versus Regular

### A. Shared physical recommendations

Stations, raw-data q10, Tmin/Tmax, rho, depth factor and local origin supply
shared recommendations: spacing, first dz, target depth, target padding, origin.
Shared store contains no current Regular arrays/blocks.

SH calls REC with divisor3 but returns only shared_names: core/padding growth/
vertical blocks from that call are not shared store fields. RP calls REC again
to construct private realization. Regular controls can diverge from these
recommendations without affecting D-Hexa.

### B. Regular-only dependency check

| Control/state | Any numerical influence on D builder? | Exact checked path |
|---|---|---|
| ws-cells-between-points |No |SH/RP/PC do not read it; RP explicitly uses3.0 |
| Regular core size/count/directional margins |No |REF reads private parameters |
| Regular padding blocks |No |REF passes RP horizontal_pad_blocks_x/y |
| Regular padding first/growth |No |REC private first=h/growth1.35 |
| Regular vertical first/blocks/growth |No |REF passes independent D-Hexa editor values; recommended growth1.2 |
| Regular air first/blocks/mode |No |REF gets no air/topo; SER builds FEMTIC air |
| Regular topo sampling/adaptive/taper/ocean/air resistivity |No |D GEN uses initial_model/raw topo, separate IDW |
| Regular FEMTIC topo N/radius/epsilon |No |D trigger selects dhexa_topography_* fields |
| ws-preview-model-store |No generation/planner |STALE reads it only after current check for comparison; plots have routing |
| ws-initial-resistivity/depth-factor/origin-* |Yes |explicit shared physical inputs SH |
| dat-period-min/max |Yes |SH physics plus observation preparation |
| Shared topo switch/store/decimation |Yes when enabled |D preparation/export; private reference geometry remains unchanged |

GEN declares R controls among State because one callback serves both buttons.
D branch:5121 selects active_dhexa_plan.initial_model/cuboids. Only else branch
calls build_preview_model_from_controls. Declared common State is not a
numerical dependency when this branch does not read it.

Existing tests read: tests/test_dhexa_callback_state.py covers routing, live
shared-input changes, manual preservation and Regular comparison. Suite not run.

### C. D-Hexa private automatic policies

/3; target round10/min10; margins5; pad first=h/growth1.35; earth growth1.2;
node-safe reference-origin shift; initial outer-level guard; thresholds/dedup;
dz-based bottoms/common Z; safe lh; two-level obs multipliers; serializer air.
Complete hidden inventory in §18.

## 4. What exactly is the reference envelope?

REF calls MESH with allocate_res_model=False and no topography. It is a full
rectilinear geometric dict, not just bbox limits:

~~~python
reference_model = {
    "dx": np.ndarray(shape=(nx_reference,), dtype=float),  # east widths, m
    "dy": np.ndarray(shape=(ny_reference,), dtype=float),  # north widths, m
    "dz": np.ndarray(shape=(nz_earth,), dtype=float),      # earth widths, m
    "origin": (east_lower_local_m, north_lower_local_m, 0.0),
    "rotation": 0.0,
    "res_model": None, "covariance_mask": None,
    "core_cell_size_x_m": h_east, "core_cell_size_y_m": h_north,
    "core_nx": ..., "core_ny": ..., "base_core_nx": ..., "base_core_ny": ...,
    "pad_blocks_x": ..., "pad_blocks_y": ..., "vertical_blocks": ...,
    "pad_extent_x_m": 2*sum(pad_x), "pad_extent_y_m": 2*sum(pad_y),
    "origin_shift_x_m": ..., "origin_shift_y_m": ...,
    "center_east": absolute_origin_east,
    "center_north": absolute_origin_north,
    "projection_epsg": ...,
    # additional shared helper metadata
}
east_edges = origin[0] + np.r_[0, np.cumsum(dx)]
north_edges = origin[1] + np.r_[0, np.cumsum(dy)]
earth_edges = np.r_[0, np.cumsum(dz)]
~~~

_dhexa_reference_model shallow-copies dict, removes topography_air_layers from
dz and sets originZ=0. Normal private path has no topo air already. Reference
arrays are temporary callback memory; output store holds initial arrays and
reference counts/diagnostics, not the complete reference model.

**Versus default Regular recommendation:** XY differs because default R divisor5
versus private3 (Silchar970 m versus1620 m). This changes core counts/pad first/
count/extents. Default margins5 and pad/earth growth1.35/1.2 are same policies;
earth dz same with same physical inputs. Current R overrides/relief alter
actual R preview. R preview can allocate3D material/topo/ocean state; private
geometry never does that in this path.

## 5. Horizontal core resolution

REC:274–303:

~~~python
d2 = sum((points[:, None, :] - points[None, :, :])**2, axis=2)
fill_diagonal(d2, inf)
nn = sqrt(min(d2, axis=1))
nn = nn[isfinite(nn) & (nn > 0)]
spacing = median(nn) if len(nn) else 5000.0
# a valid shared station_spacing_m overrides the locally calculated spacing
h = max(10.0, 10.0 * np.round((spacing / 3.0) / 10.0))
~~~

Median nearest neighbour, not pairwise mean, not q10. np.round uses nearest,
ties-to-even. No upper clamp; lower10 m. Divisor constant callbacks:39.
Regular cells-between-points has no influence.

Small counts: callbacks returnNone for empty stations. REC returns defaults
early if projection has fewer than2 usable points: core1000 m, base20/total30,
pad6/factor1.4, vertical45/first50/factor1.2; not a full /3 physical derivation.
Two distinct points give their separation. Duplicate NN zeros filtered in REC;
all coincident may enter projection/default path.

Separate metrics/obs helper _median_station_spacing_km includes zero NN and
returnsNaN for<2 points. OBS replaces invalid/nonpositive spacing by4*globalE.
This discrepancy is real but does not affect normal Silchar.

Silchar spacing4851.922810281391 m → raw/3=1617.307603427130 m → h1620 m.
Attainable max global child edge1569.242788461539 m.

## 6. Horizontal padding — full trace

Used penetration metric:

~~~text
mu0 = 4*pi*1e-7
p(T,rho) = sqrt(rho*T/(2*pi*mu0))
P_per_side = 3*p(Tmax,rho_ref)
~~~

It lacks the sqrt(2) factor of conventional skin depth sqrt(2*rho/(omega*mu0));
calling it classical skin depth without this distinction would be inaccurate.
Source code calls it penetration depth. Depth factor affects earth depth, not P.
Station bbox affects uniform core extent, not physical extra-padding P.

Core count=ceil(max(bbox extent,h)/h)+5+5. Padding starts beyond these margins.
First=h, g1.35, axes counted separately but same current P/h/g:

~~~python
n_pad = ceil(log(1 + P*(g-1)/max(first, 1)) / log(g))
raw_pad[k] = first*g**k  # k=0..n_pad-1; first is h, not 1.35*h
pad = round_positive_monotonic(raw_pad, sig_figs=3)
dx = concat(pad_east[::-1], full(core_nx,h_east), pad_east)
dy = concat(pad_north[::-1], full(core_ny,h_north), pad_north)
~~~

SERIES recurrence equivalent to powers except floating-point ulps. Rounding to
3 significant figures; clamp>=1 m; nondecreasing. No max cell/count cap, no last
cell trim, no re-fit sum after rounding. Count is minimum unrounded geometric
sum covering target. g<=1 has linear count fallback branch in REC but current
private1.35 does not enter it. Negative/positive padding mirrors; no directional
D override. SHIFT translates entire axis without changing widths.

Silchar pmax632.085026906588 km; targetP1896.255080719764 km/side; first1.620 km,
g1.35, n21; raw sum2521.503825484628 km; rounded2520.500 km; max cell655 km.
Core east112*1.62=181.440 km; north37*1.62=59.940 km. Full domains5222.440 km
east/5100.940 km north. This explains reference shape: uniform bbox+margin core,
duplicated first pad edge, rounded geometric sequence, count overshoot, mirrors.

## 7. Initial X/Y grid — actual causality

PLAN:359–387, all lengths meters:

~~~python
h = min(core_cell_size_x_m, core_cell_size_y_m)
# absent/invalid core metadata falls back to min reference dx/dy
M = max(max(reference_dx), max(reference_dy))
r = max(1, ceil(log2(M/h)))
j = max(1, r-1)
Htarget = h*2**j
Nx_east = max(1, ceil(L_east/Htarget))
Ny_north = max(1, ceil(L_north/Htarget))
H_east = L_east/Nx_east
H_north = L_north/Ny_north
H = max(H_east,H_north)
n = max(1,ceil(log2(H/h)))
initial_east_edges = linspace(ref_east_first,ref_east_last,Nx_east+1)
initial_north_edges = linspace(ref_north_first,ref_north_last,Ny_north+1)
~~~

Causality: physics/h→reference arrays/domain/M→reference dyadic range r→guard
j=r-1→desired coarse edge→Nx/Ny→actual H→global dyadic n. Not “choose8 then13”.

Source comment documents guard: leave outermost coarse reference level in initial
mesh for makeDHexaMesh2:1 neighbour balancing. This audit confirms current rule
and motivation, not universal optimum/correctness for all possible references.

XY uniform separately, axis widths can differ; diff(linspace) has tiny ulps.
Only min Nx/Ny1 and min dyadic counts1, no max caps, odd/even requirement,
preferred number13 or8, aspect-ratio correction. Outer bounds copied exactly.

Reference core initially centers around chosen local origin with margins, SHIFT
avoids station-on-reference-nodes. PLAN does not repeat station-node avoidance
on coarse grid and does not put stations at coarse cell centers.

Silchar M655/h1.62→r9,j8,Htarget414.72 km:
ceil(5222.44/414.72)=13; ceil(5100.94/414.72)=13.
Actual eastH401.72615384615386 km/north392.38 km; n8.

## 8. Why not four initial cells?

Current code has no manual initial N UI. Counterfactual: same reference arrays,
bounds/dz, forced uniform N each axis, downstream existing thresholds/skip/Z
applied mathematically. No executable run/new production heuristic.

| Initial N×N | North coarse km | East coarse H km | Candidate n | Retained cuboids | Finest E km | Earth initial cells | Air+earth initial cells | Rough global total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|2×2 |2550.470 |2611.220 |11 |10 (levels11…2) |1.275009766 |192 |252 |277884 |
|4×4 |1275.235 |1305.610 |10 |10 (10…1) |1.275009766 |768 |1008 |277884 |
|8×8 |637.6175 |652.805 |9 |9 (9…1) |1.275009766 |3072 |4032 |277884 |
|current13×13 |392.380 |401.726153846 |8 |8 (8…1) |1.569242788 |8112 |10647 |236769 |
|20×20 |255.047 |261.122 |8 |8 (8…1) |1.020007813 |19200 |25200 |354252 |

Rough totals use §9.1 node-touching quadtree formula with 1D axis counts instead
of2D meshgrid (axis-aligned0 rotation); current13 matches production236769.
Include air, exclude obs/residual balancing/relief. Not actual final counts.

Equal2/4/8 estimates result from nested even grids on same bounds and same finest
dyadic lattice;2×2 skips repeated outer footprint. Dataset-specific equality.
Unrefined background has N² cells per each63 layers. Smaller N saves initial
storage but needs more splits and broader outer restoration; coarse2/4 edges
exceed largest reference655 km. 2:1 balancing may propagate splits to adjacent
background, exact cost unknown without executable.20×20 increases baseline and
overshoots finer dyadic resolution, so is not necessarily cheaper.

13×13 is formula output containing an engineering transition guard, not magic13
and not proven global optimum. Conditional “four initial cells” meaning2×2 versus
“4×4” are both covered above.

## 9. Number of cuboids

n=max(1,ceil(log2(H/h))) with max actual initial width across both axes. If axes
differ, larger one sets n; smaller attains a smaller child edge at same level.
No max n.

Loop n→1 inner/fine first. Each parent thresholdH/2^(level-1) yields intervals.
Any empty axis→skip. Same north/east lengths as previous retained footprint
(rtol0,atol1e-9 meters)→skip, even if candidate depth/lh might differ.
No retained cuboids→ValueError. One row per retained level, not always per
candidate level. Silchar H/h≈247.979→n8; all8 footprints differ→8rows.

### 9.1 Rough estimate semantics

[dhexa_planner.py:169](../../mtvis/dhexa_planner.py#L169) _estimate_cells:
same air sequence; parent dyadic horizontal nodes at each level; count parents
with any node inside oriented cuboid and vertical layers with either Z edge
inside. For missing levels picks an available outer row requiring that level.

~~~python
rough_total = Nx*Ny*(earth_layers+air_layers) + 3*sum(partitions_per_level)
# one horizontal quadtree parent -> four children, net +3
~~~

metrics.initial_cells/reference_regular_cells are earth-only.
estimated_global_total_cells is global including air, excludes obs/residual
balancing. Metadata vertical_policy="refine while regular dz <= horizontal lh"
is imprecise: actual PLAN compares dz with expected child edgeE, not safe numeric
lh. Reference_regular naming is internal reference, not current Regular grid.

## 10. Cuboid a/b — exact algorithm

_required_interval:34:

~~~python
mask = reference_widths < threshold*(1-1e-12)
ids = flatnonzero(mask)
interval = (edges[ids[0]],edges[ids[-1]+1]) if ids.size else None
T = H/2**(level-1)  # parent edge, not E and not safe lh
east_interval = required_interval(east_edges,dx,T)
north_interval = required_interval(north_edges,dy,T)
b = 2*max(Ceast-east_lo,east_hi-Ceast)/1000
a = 2*max(Cnorth-north_lo,north_hi-Cnorth)/1000
~~~

Min/max охват all matching reference cells on each axis, including possible gaps.
Axes independent; symmetrize relative to common finest center. Asymmetric
reference can produce excess on one side: not fixed margin.

**Explicit added halo cells=0; extra margin=0.** Five core margin cells already
in reference. Boundaries are reference nodes, no snapping to initial coarse
nodes. Node-touching/balancing may split cells outside exact cuboid bbox.

Silchar lengths km (a=north,b=east):

| level | Child E | Parent/reference threshold T | East interval before symmetrization | North interval before symmetrization | Added margin | Final a | Final b |
|---:|---:|---:|---|---|---:|---:|---:|
|8 |1.569242788 |3.138485577 |-97.480…97.480 |-36.001…37.459 |0 |73.460 |194.960 |
|7 |3.138485577 |6.276971154 |-106.850…106.850 |-45.371…46.829 |0 |92.200 |213.700 |
|6 |6.276971154 |12.553942308 |-123.920…123.920 |-62.441…63.899 |0 |126.340 |247.840 |
|5 |12.553942308 |25.107884615 |-179.120…179.120 |-117.641…119.099 |0 |236.740 |358.240 |
|4 |25.107884615 |50.215769231 |-255.720…255.720 |-194.241…195.699 |0 |389.940 |511.440 |
|3 |50.215769231 |100.431538462 |-395.220…395.220 |-333.741…335.199 |0 |668.940 |790.440 |
|2 |100.431538462 |200.863076923 |-846.220…846.220 |-784.741…786.199 |0 |1570.940 |1692.440 |
|1 |200.863076923 |401.726153846 |-1471.220…1471.220 |-1409.741…1411.199 |0 |2820.940 |2942.440 |

Level8 pad widths1620/2190/2950 m pass T3138.4856 m;3990 does not.
Included pad sum per side6.760 km →a59.940+2*6.760=73.460,
b181.440+2*6.760=194.960. Level7 adds3990/5380 m →included16.130 km.
All b-a121.500 km reflects core extent difference with identical padding.

## 11. Cuboid c / earth bottom

PLAN:427–439:

~~~python
E_m = H_m/2**level
ids = flatnonzero(dz <= E_m*(1+1e-12))
last_edge = ids[-1]+1 if len(ids) else 1
B_km = cumulative_dz[last_edge]/1000
raw_c_km = 2*B_km
~~~

Monotonic geometric dz gives last layer <=E. Arbitrary nonmonotonic API reference
uses last matching index, not first failing stop. No separate cuboid depth
multiplier. Physical depth factor already sets available dz. Neither parentT
nor safe lh used. If no matching layer, reaches bottom first earth layer.

| level | Horizontal E km | Last included / next excluded dz m | Earth layers | Intended bottom B km | Raw c at Z0 km | Final c at Z3.8915 km |
|---:|---:|---|---:|---:|---:|---:|
|8 |1.569242788 |1371 /1645 |16 |7.783 |15.566 |7.783 |
|7 |3.138485577 |2843 /3412 |20 |16.615 |33.230 |25.447 |
|6 |6.276971154 |5896 /7075 |24 |34.930 |69.860 |62.077 |
|5 |12.553942308 |12226 /14671 |28 |72.909 |145.818 |138.035 |
|4 |25.107884615 |21126 /25352 |31 |126.311 |252.622 |244.839 |
|3 |50.215769231 |43808 /52569 |35 |262.400 |524.800 |517.017 |
|2 |100.431538462 |90840 /109008 |39 |544.592 |1089.184 |1081.401 |
|1 |200.863076923 |188366 /226039 |43 |1129.748 |2259.496 |2251.713 |

Deepest5 earth layers lack direct outer global-zone reach. Actual touching/
balancing can extend partitions; intended B is not an exact final-cell boundary.

## 12. Common X/Y center and origin

Three distinct concepts:

1. center_east/center_north: absolute projected local-frame origin (user override
   or rounded bbox midpoint), Silchar545976/2738646 m.
2. model.origin[0:2]: local lower outer node after core and SHIFT,
   Silchar-2611220/-2549741 m.
3. cuboid center X/Y: midpoint finest required intervals, FEMTIC X=north,Y=east.
   Not station centroid.

PLAN finest thresholdH/2^(n-1); center=(lo+hi)/2 per axis; missing interval uses
entire-axis midpoint. Same center for every outer level.

MESH base-core minimum=-.5*base_count*h-negative_margin*h. SHIFT independently
compares stations to all reference axis nodes. If minimum distance<
max(1 m,.02*h), scans19 fractions.05… .95*h, maximizes minimum distance;
requires improvement>1e-9 m. Only mesh origin shifts, stations unchanged.
No coarse-node station alignment after planner.

Silchar east shift0/north.45*1620=729 m. Finest north[-36.001,37.459] km midpoint
.729; east symmetric midpoint0. Thus cuboid X/Y=.729/0. Symmetric current domain
also has that midpoint; asymmetric reference need not share all midpoint notions.

## 13. Automatic Z-center

ZC:333:

~~~python
B = [0.5*item["c_km"] for item in cuboids]  # raw c=2*intended bottom
Cz = 0.5*min(B)
for item,bottom in zip(cuboids,B):
    item["c_km"] = 2*(bottom-Cz)
~~~

Bottom preserved Cz+c/2=B. Top becomes2*Cz-B instead of-B.
Cz<=B_i/2 keeps surface0 inside all (minimal-B finest top exactly0).
Maximal common safe downward center reduces above-ground reach; does not change
air grid. Exact actual air-element savings not measured here.

Silchar minB7.783→Cz3.8915 km; finest old[-7.783,+7.783]→[0,+7.783];
outerB1129.748→[-1121.965,+1129.748]. Every c decreases7.783 km.
Manual center/c not passed through auto ZC.

## 14. Safe lh

attainable_horizontal_edge_km(H,requested):
requested>=H→H; otherwise H/2**ceil(log2(H/requested)).
lh is upper-limit split stop, not literal promised final cell size.

Retained threshold experiment (tmp/diagnostics/dhexa_lh_threshold_experiment.py,
strict model around:76) documents split when edge>lh and relevant node inside.
Literal mathematical lh=E is unsafe because initial nodes serialized12 decimals
km, executable subtracts/dyadically divides; child width may exceed literal E by
ulps and split once more. Behaviour not newly executed in this audit.

LH:60 uses actual serialized initial coordinates:

~~~python
dxs = diff([float(f"{v:.12f}") for v in initial_east_edges_km])
dys = diff([float(f"{v:.12f}") for v in initial_north_edges_km])
lower = max(max(dxs),max(dys))/2**level
upper = max(min(dxs),min(dys))/2**(level-1)
if not lower < upper: raise ValueError
margin = .25*(upper-lower)
for fraction in (.5,.375,.625):
    lh = float(f"{lower + fraction*(upper-lower):.12f}")
    if lh-lower >= margin and upper-lh >= margin:
        return lower,lh,upper
raise ValueError
~~~

Upper is max(axis minima), not min of all parents, matching max-horizontal-edge
constraint. Serialized widths must positive; level>=1. Validation checks rounded
lh and both quarter margins. Serializer does not repeat interval check.
Fallback fractions yes; unsafe literal-E fallback no. Highly nonuniform API
initial axes can have no common safe interval; production axes uniform.

| Silchar case | Physical/requested target km | Attainable max E km | Serialized lower km | Parent upper km | Safe lh km |
|---|---:|---:|---:|---:|---:|
|global finest |1.620 (raw/3=1.617307603) |1.5692427884615385 |1.5692427884615396 |3.1384855769230686 |2.353864182692 |
|obs inner |globalE/2=.7846213942307693 |.7846213942307693 |.7846213942307698 |1.5692427884615343 |1.176932091346 |
|obs outer |globalE |1.5692427884615385 |1.5692427884615396 |3.1384855769230686 |2.353864182692 |

Global smaller north child392.38/256=1.532734375 km. E above means max/east.
Safe lh≈1.5E can exceed physical target while attainable edge remains<=target.

Manual lh: positive finite/nondecreasing, expected dyadic edge recomputed for
diagnostics, literal serialization; no safe-margin adjustment. Boundary-equality
precision risk remains by design of current override.

## 15. obs_site

Automatic exactly2 template rows, shared by all sites: inner one dyadic horizontal
level finer than active finest global; outer active global edge. Fixed engineering
policy, not physically derived number2.

~~~python
g = plan.metrics.achieved_min_edge_km
global_level = plan.cuboids.items[0].subdivision_level
e_local = g/2
s = median_station_spacing_km(stations)
if not finite(s) or s<=0: s=4*g
inner_length = min(max(3*e_local,s),6*e_local)
outer_length = max(2*inner_length,3*g)
inner_lh = safe_interval(initial_model,global_level+1)
outer_lh = safe_interval(initial_model,global_level)
oblateness = 0
~~~

| Silchar row | Length km | Safe lh km | Expected E km | Oblateness | subdivision |
|---|---:|---:|---:|---:|---:|
|inner |4.707728365384615 |1.176932091346 |.7846213942307693 |0 |9 |
|outer |9.41545673076923 |2.353864182692 |1.5692427884615385 |0 |8 |

s4.851922810281391 km exceeds6*localE cap4.707728365384615, so cap active.
UI obs-site-enabled=False by default, mode automatic. Accepted local-refinement
case requires enabling checkbox. Disabled file always two lines0/0.

Summary validates/counts original store stations (40 here); actual export reparses
observations, resamples period grid without extrapolation, builds observe and
selects union via observe_result.station_indices. Actual obs_site may contain
fewer stations than summary if observations excluded. Period density/components
can change local-site membership without changing global planner.

XYZ local: X=station.y/1000,Y=station.x/1000,Z=0. Imported elevation not used;
site Z not sampled from topo. Zero is undeformed reference-surface location.
observe XY serialization6 decimals km, obs_site12, same underlying coordinates;
printed difference up to~.5mm per axis.

Custom validates length/lh positive finite/nondecreasing; oblateness finite<1,
negative allowed. One common custom template, no per-site override editor.
Nonzero oblateness executable shape semantics not recovered from binary here;
not a physical vertical-grid control. Auto0 is default shape parameter.
Add-level doubles length/lh, preserves oblateness.

## 16. Vertical initial grid

### Earth

Phase 1: the formulas below describe recommendation initialization only.
The effective earth grid comes from the copied Regular-style D-Hexa Z editor:
positive first dz, editable per-block count/factor, new-block factor, Add/Remove,
derived total count and depth (meters, one decimal). Existing shared block
helpers and mesh series/validation are reused; there are no new earth/air controls.
Recommended count updates on shared physics, not on manual Z edits.

For each source station: shortest positive period with usable apparent XY/YX
resistivity → min component p. Matching shortest periods merge with
rtol0/atol=max(1e-12,abs(T)*1e-9). Positive finite per-station depths→quantile.10.
This q10 is not current selected-period statistic or station-spacing percentile.

~~~python
pmin = sqrt(rho_ref*Tmin/(2*pi*mu0))
controlling = min(pmin,q10) if q10 is not None else pmin
first = max(round(controlling/5),1)
D = depth_factor*pmax
g = 1.2
n = ceil(log(1+D*(g-1)/max(first,1))/log(g))
raw_dz[k] = first*g**k
dz = round_positive_monotonic(raw_dz,decimals=0)
earth_edges_km = r_[0,cumsum(dz)]/1000
~~~

Fallback penetration pmin180m/pmax3500m; depth factor invalid→4.
REC invalid/missing either period endpoint tries source frequency min/max;
without frequencies uses.01/100s for both. Callback-rebuilt station frequencies
empty: invalid endpoint can reset both to defaults; metadata period range not
automatic SH replacement. REC does not itself check Tmin<=Tmax.

First whole-meter Python round; dz whole-meter rounding/clamp>=1/nondecreasing.
Count before rounding, full last layer, no last-cell trimming. PLAN preserves
earth dz unchanged. SER normalizes earth first Z to0 and excludes air duplicate0.

Silchar q10443.65992542241605 m <pmin2516.460605224352 m →first89m.
n48; target2528.3401076263526 km; raw earth sum2811.843178299 km;
rounded actual2811.841 km. Changing Tmin currently may leave dz unchanged while
q10 controls; dependency becomes active if pmin drops below q10.

### Air

~~~python
first_air = min(dz)/1000
target_air = actual_earth_depth_km
growth = 2
widths_surface_up = [first_air]
total = first_air
while abs(total+widths_surface_up[-1]*growth-target_air) < abs(total-target_air):
    widths_surface_up.append(widths_surface_up[-1]*growth)
    total += widths_surface_up[-1]
air_edges = top_down_cumsum(widths_surface_up[::-1],start=-total)
air_edges[-1] = 0
~~~

Nearest geometric sum, not “always cover earth depth”; equal error→stop.
At least1 air layer. Invalid growth<=1/nonfinite fallback2. air_layer_count7
signature argument not read. Relief height does not set air count/extent; relief
above prebuilt air top errors rather than extends.

Silchar first.089km, growth2,15layers, top-2916.263km. Earth48+air15=63.
Earth first dz/growth/block counts are now independently editable in D-Hexa Z.
Air first/target/growth/count policies remain automatic and hidden, with no air UI.

## 17. Change-impact matrix

Δ=can change numerics; rounding/clamps/thresholds may keep previous value.
= no numerical dependency. M=metadata/recalculation without these dimension
changes. XY=local position/alignment. D=only through available earth layers.
A=automatic downstream (manual literal may persist). ON=enabled topo only.
I=observation site membership. HYP=control does not exist.
Matrix automatic builder unless row explicitly manual. “Geometry” means future
generation inputs; no binary run. Recompute does not imply every value differs.

| If user changes… | first dz | target depth | padding | reference envelope | initial Nx/Ny | initial Z | cuboid count | cuboid a/b | cuboid c | Z-center | lh | obs_site | topo | generated geometry | Regular comparison only |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
|Tmin |Δ |= |= |ΔZ |= |Δ |= |= |Δ |Δ |= |I; template= |= |ΔZ/sites, possibly equal under q10 |no |
|Tmax |= |Δ |Δ |ΔXYZ |Δ |Δ |Δ |Δ |Δ |Δ |Δ |A template+I |= source |Δ |no |
|rho |Δ |Δ |Δ |ΔXYZ |Δ |Δ |Δ |Δ |Δ |Δ |Δ |A template |= source |Δ + initial rho even if geometry equal |no |
|depth factor |= |Δ |= |ΔZ |= |Δ |= |= |D |D |= |template= |= |ΔZ; zones only if depth bounds relevant |no |
|stations |Δq10 on import |= with fixedT/rho |Δsequence ifh changes, targetP= |ΔXY/Z/M |Δ |Δ viaq10 |Δ |Δ |Δ |Δ |Δ |ΔXY/count/template/I |ON CRS/alignment |Δ |no |
|origin |= |= |= |M; widths/local nodes normally= |= |= |= |= normally |= |= |normally= |XY |ON XY |Δsites/topo positions; grid bounds normally= |no |
|topo source/decimation/enabled/IDW |= |= |= |= |= |= |= |= |= |= |= |= template/siteZ |ON Δ |ON deformation inputΔ |no |
|Regular cells-between-points |= |= |= |= |= |= |= |= |= |= |= |= |= |= |yes |
|Regular padding/core/margins |= |= |= |= |= |= |= |= |= |= |= |= |= |= |yes |
|Regular vertical/air controls |= |= |= |= |= |= |= |= |= |= |= |= |= |= |yes |
|D-Hexa /3 policy code change |= |= |Δsequence, targetP= |ΔXY |Δ |= |Δ |Δ |Δ viaE |Δ |Δ |A template |= |Δ |no |
|future D-Hexa padding |HYP |HYP |HYP |HYP |HYP |HYP |HYP |HYP |HYP |HYP |HYP |HYP |HYP |no current action |not current control |
|manual cuboid fields/center/lh |= |= |= |= |= |= |Δrows |literal |literal |literal |literal; E recomputed |A template via activeE/level |= |Δzones, initial grid= |no |
|obs_site custom/enabled |= |= |= |= |= |= |= |= |= |= |= |Δlocal/template |= |Δlocal refinement |no |

Origin caveat: normal valid-all-XY path translates station locals without
changing bbox/spacing or widths; SHIFT scans translation cycle. Local sites/
topo translate, reference local lower nodes usually invariant except numerical
boundary cases. Mixed/invalid-coordinate/fallback projection paths not promised
invariant.

Shared changes trigger SH→RP→PC even if quantized values same. Manual active plan
re-evaluates preserved rows against newly automatic initial_model. STALE compares
full plan/template/provenance: metadata-only changes may mark old metrics stale
even when serialized geometry cache can reuse exact input texts later.

Future D padding has no actual action now. Inference if implemented: padding→
referenceXY→initialXY→levels/a/b/E→c/Z-center/obs; first dz/physical depth need
not change. This is future dependency interpretation, not current feature.

## 18. Fixed/hidden inventory

Exact engineering values are not physical laws. Undocumented reasons explicitly
labelled; UI/keep recommendations are audit judgement, no changes.

| Name | Value | Code location | Reason/history if documented | Physical justification | Candidate for UI? | Keep internal? |
|---|---|---|---|---|---|---|
|Background divisor |3.0 |callbacks:39/RP:1726 |HANDOFF2026-09-12 + tmp/diagnostics/dhexa_ratio_sensitivity/REPORT.md, accepted /3 vs/5,/4,/2 |spacing relevant scale; exact divisor heuristic |physical target yes, raw divisor not necessary |default may remain |
|Target rounding/floor |10m step/min10m |REC:302–303 |provenance unknown |engineering quantization |no separate |yes |
|Reference margins |5cells each side |REC:314–319 |engineering heuristic / provenance unknown |survey buffer motivation, exact5 not law |physical/directional buffer advanced |default internal |
|Padding multiplier |3*pmax |REC:363 |comment conservative halfspace-based bound |penetration-scale extent, exact3 heuristic |physical padding yes |default suggestion |
|First padding edge |core h |REC:366–367 |engineering heuristic / provenance unknown |core continuity |advanced if needed |default internal |
|Padding growth |1.35 |REC:364–365 |engineering heuristic / provenance unknown |coarsening, no exact physical value |yes growth |default internal |
|Padding rounding |3sig figures/min1m |MESH:2474/:2485/SERIES |numerical convention |none |no |yes |
|First dz ratio |controlling p/5 |PHYS:134 |engineering heuristic / provenance unknown |resolve shallow penetration |first dz yes |ratio default |
|First dz rounding/floor |integer m/min1m |PHYS:134 |numerical convention |no unique physical floor |dz yes, rounding no |rounding internal |
|Earth growth |1.2 |REC:416 |engineering heuristic / provenance unknown |coarsen at depth |yes |default internal |
|Earth count/last-cell |ceil raw geometric count/no trim |REC:433/MESH |implementation convention / provenance unknown |cover target with full layers |target depth/growth yes |bookkeeping internal |
|Depth factor |default/fallback4 |PHYS:137–153 |engineering multiplier |multiple penetration lengths |already shared UI |default internal |
|rho_ref floor |1ohm m |REC:348 |engineering clamp / provenance unknown |not universal physical lower bound |document; no invented fix |assess separately |
|NN fallback |5000m; <2 separate defaults |REC:286 |engineering fallback / provenance unknown |no universal dataset-independent physics |no normal UI |fallback internal |
|Node-safe shift |19fractions.05–.95; tolerance max1m/.02h; improvement1e-9m |SHIFT |comment avoid station-on-node |numerical placement |no |yes |
|Initial transition guard |r-1,min1 |PLAN:368–370 |explicit source2:1 balancing comment |topological transition |coarse sizing advanced, guard hidden |yes |
|Initial/levels minima |Nx/Ny/r/j/n>=1,no maxima |PLAN:363–383 |implementation boundaries |nonempty dimensions |not ordinary UI |yes |
|Threshold tolerance |width<T*(1-1e-12) |required_interval:39 |numerical comparator |none |no |yes |
|Duplicate footprint |rtol0/atol1e-9m |PLAN:422–425 |dedup engineering / provenance unknown |none |no |yes |
|a/b explicit halo |absent,margin0 |PLAN:411–425 |no implementation found |N/A |not a current parameter |N/A |
|Depth selection |dz<=E*(1+1e-12); fallback first |PLAN:428–430 |engineering heuristic / provenance unknown |limit deep horizontal overresolution; exact threshold not EM law |advanced reach if needed |tolerance hidden |
|Common Z |minB/2,c=2(B-Z) |ZC |HANDOFF2026-09-11/current_dhexa_z_center experiment |preserve earth/surface, reduce air zones |manual center already advanced |auto formula internal |
|Safe lh |12decimals km;.25 margins; fractions.5,.375,.625 |LH:60–96/SER:59 |retained strict-threshold experiment, docstring |numeric safety |no |yes |
|Air first/target |min earth dz/actual earth depth |SER:293–298 |source nearest-total comment; target rationale unknown |exact target=earth heuristic |physical air controls candidate |default internal |
|Air growth |2.0 |femtic_export:11/:219 |engineering heuristic / provenance unknown |coarsen upward |air control candidate |default internal |
|Nominal air count |7 unused |SER signature/femtic_export:10 |API residue, provenance unknown |no current effect |no |no active policy |
|Air rho |1e10 |femtic_export:12 |FEMTIC default/provenance unknown |highly resistive air |advanced if needed |normal default |
|Obs level/edge |2rows,innerE/2/outerE |OBS:297/:310–329 |source one-level-finer note; exact policy engineering |finer local observations |local strength candidate |template default |
|Obs multipliers |inner3…6localE; outer max2inner/3globalE |OBS:301–302 |engineering heuristic / provenance unknown |local neighborhood/transition motivation |physical local length yes |multipliers can remain |
|Obs spacing fallback |4globalE |OBS:300 |engineering heuristic / provenance unknown |fallback scale |no |yes |
|Obs oblateness/Z |0/0km |OBS/OSER:758 |default shape/reference-surface semantics |full binary shape semantics not established |custom oblateness already advanced |Z semantic internal |
|Topo defaults |N3/radius3km/epsilon.001km |femtic_export:13–15/UI |accepted inputs, optimum not established |spatial interpolation controls |already D UI |defaults retained |
|Topo eligibility |finite nonnegative land elevations,fit air |SER:337–364 |explicit Stage1 bathymetry rejection |implementation scope, not general D limit |document boundary |no new policy |

## 19. Auto versus manual override semantics

| Area | Automatic | Manual override | Automatic downstream remains? | Shared changes/preservation | Stale/invalid |
|---|---|---|---|---|---|
|Initial grid |RP recommendation + independent D earth Z editor / REF / PLAN; SER air |earth first/count/block growth, same UI as Regular; no manual XY/air |XY/planner/air remain automatic |shared physics resets first/recommended total while preserving block factors and number of blocks; reimport initializes |invalid plan disables; edits mark generated geometry stale |
|Cuboids |reference footprints/bottoms |a/b/c/lh rows/count |auto initial_model; evaluate E/estimate/warnings |manual rows persist, initial grid changes |invalid→activeNone; changed plan stale |
|Center/rotation |fine interval center/ZC/rotation0 |literal X/Y/Z/rotation |no postoverride auto center; initial origin still auto |persists except explicit Copy |finite validate/coverage warnings |
|lh |safe intervals |literal lh |attainable E/subdivision diagnostics only |lh persists, E can change with H |no safety adjustment |
|obs_site |disabled default;2row auto if enabled |common custom length/lh/oblateness rows |auto recommendation still exists, custom expectedE/validation |rows persist except Copy; auto tracks active global E |invalid enabled template disables |
|Topo |shared source/switch,projection/alignment |upload/path/decimation/D N/radius/epsilon |private grid remains auto/topo-independent |source/settings persist, origin changes alignment |validation/provenance stale when enabled |

MAN editor takes auto plan as State. Enter manual with empty editor copies auto
rows/center; existing rows retained across switches/shared changes; explicit
dhexa-copy-auto replaces. Add-level doubles last a/b/c/lh. Active callback takes
auto plan as Input, evaluates preserved table against new automatic grid.
Manual cuboids do not freeze initial grid.

evaluate validates positive finite/nondecreasing a/b/c/lh, finite center/rotation,
>=1row. No exactly8 count/cap, automatic coverage correction or safe-lh rewriting.
Smaller/coarser/out-of-core suggestions produce warnings rather than fixes.

OBS custom editor same preserve/Copy logic; adds doubled length/lh, same
oblateness. Always common template, no individual-site override.

**Boundary finding:** manual global lh>=H yields subdivision_level0 and can pass
evaluate_dhexa_plan. Auto obs helper then requests safe global level0, rejected
by LH(level>=1); automatic obs callback does not catch ValueError. Confirmed
source-level inconsistency, not reproduced browser failure; not fixed.

STALE compares saved full plan, enabled template and topo enabled/hash/source/
decimation/N/radius/epsilon. R preview used only for comparison. Mode/metadata
changes can mark stale even when geometry texts same.
STALE has no separate Inputs for all export-only period density/component/error
controls; selected observation-site membership changes may not pre-mark label
stale. Next generation fingerprint includes actual obs_site text, so geometry
cache invalidates if sites differ. UI provenance limitation, not absent export
dependency.

Fingerprint hashes meshgen.inp/obs_site.dat/optional topo.xyz and executable
SHA256; absent file differs from present. observe.dat/control.dat not directly
geometry fingerprint fields, but observe selection can change obs_site.
No cache/executable execution here.

## 20. Current Silchar end-to-end example

### 20.1 Inputs → physical recommendation

Source B:\Work\GEMRC\Projects\SPL_SILCHAR2023,40 real EDI, inferred EPSG32646.
Explicit accepted controls Tmin.1s/Tmax6309.148264984227s/rho500/depth factor4.
Origin545976/2738646m from imported recommendation. Source q10 imported from
raw frequencies; changing initial import rho100 to500 does not change data q10.

~~~text
station spacing                    4851.922810281391 m
raw-data q10 penetration             443.65992542241605 m
halfspace p(Tmin,rho)                2516.460605224352 m
first dz                              89 m
halfspace p(Tmax,rho)                 632.085026906588 km
target max earth depth              2528.3401076263526 km
target padding per side             1896.2550807197642 km
raw spacing/3                          1.617307603427130 km
rounded background h                   1.620 km
~~~

### 20.2 Exact private reference arrays

Meters:

~~~python
pad = np.array([
  1620,2190,2950,3990,5380,7260,9810,13200,17900,24100,32600,44000,
  59400,80100,108000,146000,197000,266000,359000,485000,655000,
],dtype=float)
reference_dx = np.r_[pad[::-1],np.full(112,1620.0),pad] #154 east cells
reference_dy = np.r_[pad[::-1],np.full(37,1620.0),pad]  #79 north cells
reference_dz = np.array([
  89,107,128,154,185,221,266,319,383,459,551,661,794,952,1143,1371,
  1645,1975,2369,2843,3412,4094,4913,5896,7075,8490,10188,12226,
  14671,17605,21126,25352,30422,36507,43808,52569,63083,75700,
  90840,109008,130810,156972,188366,226039,271247,325496,390596,468715,
],dtype=float) #48 earth layers
reference_origin = (-2611220.0,-2549741.0,0.0)
~~~

Base core102east/27north +5each side→112/37; pad21each side.
Reference earth cells154*79*48=583968; no3D volume. Shift east0/north729m.
Totals5222.44east/5100.94north/2811.841earth km.

### 20.3 Initial13×13 and complete Z

M655/h1.62→r9,j8,Htarget414.72km→Nx13/Ny13.
Actual coarse east401.72615384615386/north392.38km→n8→E1.5692427884615385km.

Serialized axes k=0…13:

~~~text
FEMTIC X_k = -2549.741 + k*392.38          km (north)
FEMTIC Y_k = -2611.22  + k*(5222.44/13)    km (east)
~~~

SER prints12 decimals km with trailing zeros removed. Complete earth/air nodes:

~~~text
Earth Z km:
0,.089,.196,.324,.478,.663,.884,1.150,1.469,1.852,2.311,2.862,
3.523,4.317,5.269,6.412,7.783,9.428,11.403,13.772,16.615,20.027,
24.121,29.034,34.930,42.005,50.495,60.683,72.909,87.580,105.185,
126.311,151.663,182.085,218.592,262.400,314.969,378.052,453.752,
544.592,653.600,784.410,941.382,1129.748,1355.787,1627.034,1952.530,
2343.126,2811.841

Air Z km:
-2916.263,-1458.087,-728.999,-364.455,-182.183,-91.047,-45.479,
-22.695,-11.303,-5.607,-2.759,-1.335,-.623,-.267,-.089,0

serialized Z = air[:-1] + earth =64 coordinates/63 layers
~~~

Plan initial_nz48/initial_cells8112 earth-only. Serializer full initial total
13*13*63=10647. Rough global including air236769; obs excluded; no actual mesh.

### 20.4 Global final cuboid serialized values

Derivation thresholds/bottoms/rawc→finalc given in §10/11:

~~~text
CUBOIDS
0.729 0 3.8915
0
8
73.46 194.96 7.783 2.353864182692
92.2 213.7 25.447 4.707728365385
126.34 247.84 62.077 9.415456730769
236.74 358.24 138.035 18.830913461538
389.94 511.44 244.839 37.661826923077
668.94 790.44 517.017 75.323653846154
1570.94 1692.44 1081.401 150.647307692307
2820.94 2942.44 2251.713 301.294615384615
~~~

### 20.5 obs_site and accepted topo

Enabled automatic per-site text:

~~~text
<north_local_km> <east_local_km> 0
2
4.707728365385 1.176932091346 0
9.415456730769 2.353864182692 0
~~~

File begins selected site count, ends0 line-site count. Source count40 confirmed;
actual observe preparation not executed in audit, so count40 in final obs file
conditional on all40 surviving requested period/component export. Disabled0/0.

Real accepted topo source available:
B:\Work\GEMRC\Projects\Silchar\Silchar_3D_DHexa\topo_true.dat.
Read-only parsing/projection decimation1 confirms63×98=6174points;
elevation4.3793827310831…2713.547829907m.
Content SHA256=f3a0356e29847c02cf4ade85b0c4622984bdccb01d5961b252e8ef7c7fa47ddc.
Exact local north range-90.6793566829511…87.83666215744894km;
east-133.10771089453488…120.56117536892032km.
topo.xyz rows X=north,Y=east,Z=-elevation/1000, row-major ravel.
Z range-2.713547829907…-.0043793827310831km fits current air.

ON serializer adds:

~~~text
TOPO
topo.xyz
3
3
0.001
END
~~~

Initial/reference/cuboids unaffected by topo switch. N/radius/epsilon affect
later executable interpolation/deformation, not planner.

TOPO import accepts complete regular XYZ/ASC (finite/unique/regular spacing),
sorts axes, optionally decimates. Hash covers final retained original axes and
z_grid as little-endian float64. Geographic parser initially returns rectified
projected axes plus original input min/max metadata. D preparation reconstructs
lon/lat axis grids and projects every point to model EPSG, providing2D
east_grid/north_grid. Alignment helper uses median station-versus-projected
offsets: center_east=projection_center_east-offset_x+station_origin_east (north
analogous), retaining residual metadata.

Projected source passes through: no arbitrary projected-CRS-to-projected-CRS
transform in _prepare_dhexa_topography. Missing geographic EPSG/pyproj/metadata
can returnNone and retain rectified source representation, not universally error.
Pointwise projection guarantee requires valid geographic metadata/CRS path.
Serializer rejects negative elevations/bathymetry, nonfinite data, bad shape/
alignment, invalid IDW values, relief exceeding air top. No ocean occupancy
logic on D branch.

### 20.6 meshgen summary and historical discrepancies

~~~text
DIVISION_NUMBERS 13 13 63
X_COORDINATES:14 north nodes [-2549.741,2551.199] km
Y_COORDINATES:14 east nodes  [-2611.22,2611.22] km
Z_COORDINATES:64nodes [-2916.263,2811.841] km, exact0 included
INITIAL_RESISTIVITY 500
AIR_RESISTIVITY 1.00E+10
CUBOIDS8, center(.729,0,3.8915), rotation0
TOPO optional; accepted ON6174points/N3/radius3/epsilon.001
END
~~~

Retained tmp/diagnostics/dhexa_ratio_sensitivity/ratio_3/plan.json has older
physical settings, earth44/initial11×11/global7. /3 filename does not establish
current rho500/Tmin.1 provenance. Earlier HANDOFF10×10×44/safe1.410... belongs
to older settings too. Shared first footprints can match while whole plan differs.

Requested13×13×63/eight footprints/.729center verified by current code/data.
But planner initial_nz is48, not63;63 is serializer stage.
Previously documented external test_mtvis_pointwise/meshgen.inp absent at that
path now; not used as currently read benchmark. Recalculation uses source EDI.

## 21. User-facing interpretation — recommendations only

### A. Physical controls

Future understandable D controls: horizontal background target m/km, padding
per side km, max depth km, air height/first/growth, local station refinement
length/strength. Current direct controls now include earth first dz/block
count/growth in the copied Regular-style D-Hexa Z panel, plus:
shared T/rho/depth factor/origin; obs enabled/auto/custom; topo upload/switch/
decimation and D IDW. Remaining computed policies not currently user controls.

Display target versus realization: h1.62→E1.56924km; target padding1896.255→
actual2520.5km; target depth2528.340→actual2811.841km.
Safe lh2.353864km is implementation split limit, not target resolution.

### B. Advanced controls

Directional padding/buffers and initial Nx/Ny/coarse dx/dy are future candidates,
not current D UI. Manual common center/rotation/cuboid a/b/c/lh and obs shared
custom templates already advanced. Explain manual cuboids do not freeze initial
grid. CRS/source alignment needs accurate advanced guidance, no invented selector.

### C. Internal implementation

Keep safe-lh decimal fractions/margins, numerical tolerances, deduplication,
quadtree/node-touch bookkeeping and outer transition guard internal. No existing
a/b balancing-halo slider to expose. Users need physical target/actual dimensions
and rough-versus-generated labels.

## 22. Explicit FAQ

1. **Есть ли внутри D-Hexa настоящая Regular mesh?** Есть собственная rectilinear
   reference geometry через общий helper. Нет текущего R preview и3D material volume.
2. **Зависит ли D-Hexa от текущей Regular tab?** Не от grid controls/state. Shared
   ws- physics влияет. R preview только comparison/display.
3. **Что определяет global target cell size?** Median positive station NN /3,
   rounding10m/min10m; attainable actual dyadic.
4. **Что определяет padding extent?** Target3*p(Tmax,rho_ref) per side, minimum
   full geometric count сovershoot. Core bbox/margins отдельно.
5. **Что определяет padding growth?** Fixed hidden1.35, не Regular editor и не
   derived physical value.
6. **Почему initial13×13, а не4×4?** Largest reference edge→dyadic range→outer
   guard→target414.72km→ceil13 per axis.4×4 needs more outer splits; actual economy
   not proven without executable.
7. **Почему сейчас8 cuboids?** H/h requires8 dyadic steps и8different footprints;
   general skip possible.
8. **Почему такие a/b?** Reference widths<parent threshold→min/max intervals→
   symmetrize around common fine center. Explicit added margin0.
9. **Почему такие depths?** Last earth dz<=attainable child E→cumulative B;
   common Z shift preserves B while shrinking c.
10. **Почему center не0/0/0?** Fine required bbox/mesh shift gives north.729km,
    downward minB/2 givesZ3.8915km. Not station centroid.
11. **Что делает obs_site поверх cuboids?** Optional local inner zone one dyadic
    horizontal step finer, outer at global edge, around selected local sites.
12. **Какие fixed heuristics?** /3,pad3/growth1.35/first=h,margins5,firstdz ratio5,
    earth1.2,air2/target=earth,outer guard,obs2/multipliers/fallbacks. Numeric safety
    tolerances separate from physical recommendations.
13. **Что разумно в UI?** Physical target/padding/dz/depth/growth/air/local controls;
    directional/coarse/manual advanced as needed. Safe margins/bookkeeping internal.

## 23. Verification and stop

All23 requested audit topics included: exact source chain/fields, formulas,
parameter ownership, reference structures, dependency graph, padding/initial/
cuboid/depth/lh/obs/TOPO/vertical algorithms, counterfactuals, change-impact
matrix, hidden-policy inventory, override semantics, current real Silchar
walkthrough, recommendations and FAQ.

Narrow source inspections + lightweight in-memory calculations only. No new
tests/production files, no fixes/heuristics, no heavy generation. UTF-8 source
read correctly; existing Russian UI files not rewritten. No HANDOFF/ACTIVE_AREA
housekeeping. Final check verifies this Markdown as UTF-8 and only changed file.

Discrepancies explicitly retained: earth-versus-serialized Nz, unused nominal
air count, skipped levels/no extra a/b halo, dz-versus-E metadata wording,
manual level0→auto obs boundary, observation membership/UI-provenance limits,
older /3 artifact provenance. Audit stops after this report.
