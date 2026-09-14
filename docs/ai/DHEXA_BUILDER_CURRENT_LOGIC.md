# D-Hexa mesh builder

This guide describes the D-Hexa implementation at this revision. The reference
mesh supplies the extents, vertical layering and target sizes for planning.

## Builder chain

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

## Parameter ownership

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

## Geometry and serialization

The reference grid uses median nearest-station spacing with a private divisor
of 3, 10 m rounding and a minimum size of 10 m. It adds five uniform core
margin cells per side. The first horizontal padding cell has the core width
and the padding grows geometrically by 1.35.

The initial horizontal grid is uniform on each axis and preserves the
reference bounds. Its coarse level leaves room for 2:1 balancing.

~~~python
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
~~~

For each candidate level, cover intervals whose reference widths are below
the parent threshold. Symmetrize them about the common finest-level centre.
Skip empty and duplicate footprints without adding halo cells. Select the
bottom through the last qualifying earth layer. With intended bottoms B,
the vertical centre is min(B)/2 and each height is 2*(B-Cz). This preserves
the intended bottoms and includes the surface. Choose lh strictly inside the
serialized-edge interval between stopping a child and splitting its parent.

The D-Hexa earth editor provides the effective positive layers. For the
recommendation, derive a Q10 from the per-station shortest usable periods
and the smaller positive Zxy/Zyx penetration estimate. At this revision
the half-space estimate used sqrt(rho*T/(2*pi*mu0)). The first layer is
the smaller controlling estimate divided by five, rounded to metres with
a minimum of 1 m. Earth layer growth is 1.2. The count is rounded up before
rounding thicknesses. The serializer prepends air based on min(dz) with
growth 2 and serializes the shared Z=0 interface once.

The geometry planner estimates horizontal subdivision by adding three
children net per split. Local obs_site refinement and residual balancing
are outside this estimate. Manual overrides remain until explicitly
replaced by the automatic plan. The observation serializer selects stations
after period and component handling. The coordinate convention is FEMTIC
X=north, Y=east, depth positive. The obs_site input uses horizontal station
coordinates in kilometres and Z=0.

## Topography input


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
