# VALIDATION_MODEM_TOPOGRAPHY

## Validation 2026-08-27 - Stable 3D Station Anchors

Confirmed by focused synthetic checks:
- rectilinear/ModEM projection returns the exact first non-air Z edge rather
  than adding a positive-down offset based on the largest vertical cell;
- the 3D render path passes the original unstructured dataset and its original
  air-filtered surface to station projection even when profile clipping is on;
- the original unstructured projection surface is cached independently from
  the display-clipped surface.

Related checks:
- `python -m py_compile mtvis\vtk_render.py tests\test_vtk_render.py` passed;
- focused `tests/test_vtk_render.py`: `37 passed`;
- `python tools/scan_text_encoding.py --root mtvis` passed.

Still required:
- real browser acceptance for ModEM, DHEXA, and tetra with profile clipping
  toggled; markers over removed cells should remain at their original anchors.
- No new mtpy comparison was performed in this checkpoint.

## Validation 2026-08-27 - Plotly Constraint-State Remount

User acceptance:
- the originally reported real ModEM workflow now behaves correctly
- the accepted depth-change/equal-scale viewport and modebar-overlap behavior
  is shared by ModEM, DHEXA, and tetra; ModEM was the final control scenario

Isolated Plotly.js `3.1.0` reproduction:
- initial depth `50`: computed Y range `[50, -2]`
- `Plotly.react` to depth `10`, with a new explicit range and changed
  `uirevision`: computed Y range incorrectly remained `[50, -2]`
- explicit `[0, 1]` domains and `autorange=False` did not clear the stale state
- one exact `relayout` or a fresh Graph produced Y range `[10, -2]`, Y domain
  `[0.7891, 1]`, full X range `[0, 165]`, and full X domain

Dash browser smoke on a synthetic rectilinear model:
- changing max depth `50 -> 10` changed the React key and remounted the Graph
- the displayed lower edge became the existing enclosing model edge at
  `15 km`; the old `50 km` range did not remain
- X stayed full at `[0, 165.25]`; Y domain compressed to `[0.8451, 1]`
- changing only color minimum `1 -> 2` did not remount the Graph and preserved
  the same range/domain
- both runtime profile figures use a `45 px` top margin

Related acceptance:
- focused `tests/test_sections_plotting.py`: `33 passed`
- both modified modules compile and the `mtvis` encoding scan passes

Status:
- closed after user acceptance of the shared ModEM/DHEXA/tetra behavior

## Validation 2026-08-27 - Unified 2D Heatmap Geometry And Viewport

Confirmed by focused synthetic checks:
- unstructured tetra/DHEXA figures pass the reconstructed raster edges as
  Heatmap X/Y coordinates
- rectilinear ModEM figures preserve exact nonuniform model depth edges
- the initial X range contains both endpoint markers of a manual ModEM profile
- color-only restyling keeps the same `uirevision`; toggling equal-axis scale
  changes it
- unstructured color/equal-axis restyling still performs one spatial sample
  because the raster cache is reused

Related acceptance:
- focused `tests/test_sections_plotting.py`: `33 passed`
- modified-module compilation and `mtvis` encoding scan passed
- no sampling, loader, topography-generation, or ModEM model-data algorithm was
  changed

Remaining visual check:
- verify the originally reported real ModEM section and repeated
  zoom/reset/equal-scale interactions in the application

## Validation 2026-08-27 - Local 2D Station Marker Projection

Confirmed by focused synthetic checks:
- ModEM/rectilinear markers follow the upper edge of the first displayed earth
  row in the nearest raster column instead of a common horizontal datum
- the shared unstructured figure path gives different marker Z values for a
  stepped surface and ignores visible air (`rho >= AIR_RESISTIVITY_MIN`)
- ModEM/rectilinear and shared tetra/DHEXA figures no longer add a horizontal
  picket/surface line

Related acceptance:
- focused `tests/test_sections_plotting.py`: `33 passed`
- modified-module compilation and `mtvis` encoding scan passed
- real Silchar DHEXA: 40 station markers occupy five local raster-surface
  levels over a `1.213 km` Z span

Scope note:
- the ModEM marker behavior is confirmed synthetically; no new real ModEM
  runtime or mtpy comparison was performed in this checkpoint

## Validation 2026-08-06 - SUNG FEMTIC/ModEM Relief Agreement

Inputs:
- FEMTIC:
  `SUNG-AMT-3D-inputs_ver1/FEMTIC/test_dhexa/MeshData.vtk`
- ModEM:
  `SUNG-AMT-3D-inputs_ver1/ModEM/ver4_Z-W_0.2-0.2-2_1000Ohmm/model.ws`

Method:
- Loaded both files through the application parsers into internal
  `X=east`, `Y=north`, positive-down kilometres.
- Extracted the FEMTIC top face of the first non-air deformed hexahedron in
  each logical column.
- Extracted the ModEM first non-air cell boundary in each rectilinear column
  and interpolated it to FEMTIC horizontal cell centres.
- Compared the common footprint and the FEMTIC automatic core separately.
- Removed only the fitted constant vertical-origin offset before distance-error
  metrics. Pearson correlation and fitted slope do not depend on that offset.

Automatic-core result (`2754` paired columns):
- Pearson `r = 0.9975719780`, `R2 = 0.9951498513`
- fitted ModEM/FEMTIC relief slope `0.9890067784`
- mean internal-Z-origin offset `1.394877883 km`
- aligned MAE `6.192 m`
- aligned RMSE `7.847 m`
- aligned P95 absolute error `15.054 m`
- aligned maximum absolute error `39.759 m`

Whole common footprint (`7458` paired columns):
- Pearson `r = 0.9926982903`
- fitted slope `0.9865543719`
- aligned MAE `10.247 m`
- aligned RMSE `16.308 m`
- aligned P95 absolute error `28.239 m`
- aligned maximum absolute error `193.291 m`

Interpretation:
- The `1.39488 km` value is not a DEM/geodetic datum mismatch. FEMTIC keeps a
  surface-centred local Z, while ModEM sets the top of its air-inclusive model
  to `Z=0`; the models therefore differ by a constant internal Z origin.
- Relief shape and amplitude agree strongly in the working core. Remaining
  differences are consistent with continuous FEMTIC deformation versus ModEM
  horizontal/vertical cell discretization and larger padding influence.
- This is a read-only generation acceptance check; no algorithm or code was
  changed from these measurements.

Related backend checks:
- Real SUNG DHEXA: logical `135 x 88 x 59`, auto-core `79 x 32`, clip
  `X 27/27`, `Y 27/27`, `Z 0/16`.
- Focused FEMTIC/VTK/callback/runtime suite: `58 passed` at pipeline acceptance.
- Uniform station-marker `GeometryRepresentation` experiment: focused
  VTK/callback suite `51 passed`; browser acceptance remains pending.

## Validation 2026-08-04 - Agreed Relief And Sea Algorithm

Synthetic checks confirmed:

- default adaptive land sampling and the forced center-interpolation mode
- independent north/south/east/west land-only padding taper
- `none` uses the minimum relief datum, keeps negative relief dry, and creates
  no mask 9 cells
- `sea` freezes a full-water cell with mask 9 and sea resistivity
- a cell with water fraction `0.2` is mixed through conductivity and remains
  mask 1 with the default freeze threshold
- lowering the freeze threshold to `0.2` freezes that same mixed cell
- whole-grid and core sea conductance are conserved on the synthetic model
- station elevation uses explicit masks and supports sea-surface and
  discretized-seafloor placement
- absolute model-top metadata round-trips through WS and DAT text
- generated topography models contain no completely empty air layer above the
  highest relief cell

Real backend acceptance:

- SUNG: 18 EDI stations and `SUNG_COP30.xyz` decimated x8. `none` and `sea`
  both built `11x11x36` models with no water, as expected. WS/DAT/COV export and
  WS/DAT readback passed.
- Kunashir: 292 stations from `data.dat` and the full `100x98`
  `topo_kunashir_with_sea.dat`. `none` built `11x11x56` with no mask 9. `sea`
  built `11x11x48` with 87 mask 9 cells and 29 mixed cells, one in the core.
- Kunashir signed conductance errors rounded to `+0.000%` for the whole grid and
  `-0.000%` for the core.
- Kunashir diagnostics: recommended first underwater cell `5.4 m`, maximum
  rock above water in the core `42.1 m`, 19 sea cells beyond DEM coverage, and
  no stations inside water.

Automated validation:

- focused layout/helper tests: `29 passed`
- focused relief/sea/mask/metadata tests: `16 passed`
- full suite: `219 passed`; six failures depend only on the absent
  `test_files/125-116.edi`, `test_files/DM0wFIN_W.EDI`, and `test_files` folder
- modified-module compilation, application import, text-encoding scan, and
  `git diff --check` passed

Interpretation:

- the current Kunashir acceptance mesh does not by itself justify immediate
  layered water distribution because only one mixed cell is in the core
- the `42.1 m` rock cap in that cell must be reviewed on the final production
  mesh before closing or starting the layered-water stage
- a real ModEM executable run remains required for final physics acceptance

Проверочные наблюдения по topo-aware ModEM outputs.

## Scope Of Validation

Проверялись два типа результатов:

1. Отдельные topo-aware outputs на Kunashir:
   `kun.ws`, `kun.cov`, `kun.dat`, `kun_rel.ws`, `kun_rel.cov`, `kun_rel.dat`
2. Интеграция рельефа прямо в существующий trio:
   `model_topo.ws`, `cov_topo.cov`, `data_topo.dat`

Local machine path:

- `B:\Work\nikita\kunashir`

## What Was Compared

- flat `.dat` vs generated flat `.dat`
- flat `.ws` vs topo `.ws`
- flat `.cov` vs topo `.cov`
- internal consistency between topo `.ws`, topo `.cov`, topo `.dat`
- station coordinates after topo integration
- raw orientation of ocean masks between `.ws` and `.cov`

## Confirmed Observations: Kunashir Generated Files

### Flat branch

- `kun.dat`
  `292` stations
  `21` periods
  `24220` data rows

- first station line kept local coordinates:
  source `data.dat` first row:
  `-1073.512  -880.423  199`

  generated `kun.dat` first row:
  `-1073.512  -880.423  199`

### Topo branch

- `kun.ws`
  cell counts:
  `103 x 125 x 34`
  no air/ocean cells

- `kun_rel.ws`
  cell counts:
  `103 x 125 x 74`
  air cells:
  `442021`
  ocean cells:
  `9248`

- `kun_rel.cov`
  `74` layer blocks
  mask `0` count:
  `442021`
  mask `9` count:
  `9248`

- `kun_rel.dat`
  `292` stations
  `21` periods
  `24220` data rows

- first station line changed as expected for topo mode:
  from:
  `-1073.512  -880.423  199`
  to:
  `-1080  -860  620.001`

## Confirmed Observations: Existing Trio With Integrated Topography

Files:

- `model_topo.ws`
- `cov_topo.cov`
- `data_topo.dat`

### Model

- original model cells:
  `84 x 102 x 36`

- topo model cells:
  `84 x 102 x 76`

- prepended air layers:
  `40`

- horizontal mesh unchanged:
  confirmed

- origin unchanged:
  confirmed

- old underground `dz` preserved below air:
  confirmed

- surface range on model:
  `-200.0 .. 798.3300921642322 m`

- sea level depth after prepended air:
  `800.0 m`

- clipped model cells:
  `2856`

- projected/local alignment residual:
  `0.037948342923023404 m`

- air cells in `.ws`:
  `295640`

- ground cells in `.ws`:
  `349645`

- ocean cells in `.ws`:
  `5883`

### Covariance

- original `cov.cov` had no layer masks
- `cov_topo.cov` has topo-aware masks
- `cov_topo.cov` dimensions:
  `102 84 76`
- mask counts in `cov_topo.cov` exactly match mask counts derived from `model_topo.ws`
- confirmed masks:
  `0 = air`
  `1 = ground`
  `9 = ocean`

### WS vs COV Raw Orientation

- При прямом сравнении raw layer `.ws` и raw block `.cov`
  ocean patch визуально может оказаться в другом углу.

- Проверено на `model_topo.ws` и `cov_topo.cov`:
  - `direct_equal = False`
  - `north_flip_equal = True`
  - `east_flip_equal = False`
  - `both_flip_equal = False`

- Вывод:
  расхождение объясняется north-axis flip,
  а не неправильной ocean mask.

- Источники для этого вывода:
  - serializer `.cov` в текущем проекте
  - test на `.cov` mask order
  - `mtpy.modeling.modem.convariance.write_covariance_file`

### Correction: ModEM Read Order For `.ws/.cov`

2026-05-01 повторная проверка по `ModEM_UserGuide.pdf` и исходнику
`f90/FIELDS/FiniteDiff3D/sg_scalar.f90::read_iscalar` показала, что
первичный вывод выше был неполным.

- Внутри проекта topo `X/Y` хранится в классическом порядке:
  `X = west->east`, `Y = south->north`.
- `.ws` должен писать слой строками `west->east`, а внутри строки
  `north->south`, потому что ModEM читает `i = Nx..1`.
- `.cov` должен писать mask block строками `north->south`, внутри строки
  `west->east`, потому что `read_iscalar` тоже назначает первую строку в
  `X=Nx`.
- Правильный serializer поэтому делает north/south flip и для `.ws`
  values внутри каждой строки, и для `.cov` mask rows.
- Если исправить только `.cov` под уже записанный старый `.ws`, маски
  становятся согласованы с зеркально записанной моделью, но рельеф остается
  north/south flipped относительно классического topo `Y`.
- Созданы неперезаписывающие файлы:
  `B:\Work\nikita\kunashir\model_topo_cardinal_fixed.ws` и
  `B:\Work\nikita\kunashir\cov_topo_cardinal_fixed.cov`.
- Для этой пары actual ModEM read даёт `0` mismatches между `.ws` air/ocean
  и `.cov` masks: air `{0: 295640}`, ocean `{9: 5883}`,
  ground `{1: 349645}`.
- `model_topo_cardinal_fixed.ws` равен старому `model_topo.ws` после
  north/south flip, то есть исправляет именно стороны света, а не значения
  рельефа.

### Data

- `data_topo.dat` keeps:
  `292` stations
  `21` periods

- for all `292` stations:
  - `X` is exactly at mesh cell center
  - `Y` is exactly at mesh cell center
  - `Z` matches expected elevation from topo-aware model column

- mismatch counters:
  `center_x_mismatch = 0`
  `center_y_mismatch = 0`
  `z_mismatch = 0`

- source station `z` range:
  `41.0 .. 199.0 m`

- topo station `z` range:
  `600.001 .. 780.001 m`

- first station line changed from:
  `-1073.512  -880.423  199`
  to:
  `-1087.500  -902.500  600.001`

## What This Validation Confirms

- topo integration реально добавляет relief + bathymetry в `.ws`
- `.cov` действительно синхронизирован с topo-aware model
- `.dat` действительно синхронизирован с topo-aware mesh
- flat `.dat` regression по local `X/Y` была исправлена
- видимое различие угла ocean в raw `.ws` и raw `.cov`
  само по себе не является признаком ошибки

## Confirmed UI Status Behavior

- после импорта `XYZ` UI показывает покрытие станций
- после импорта `XYZ` UI показывает покрытие текущей сетки
- если часть сетки вне покрытия,
  UI предупреждает про использование крайних значений файла
- если станции вне покрытия,
  генерация блокируется

## Checks Not Yet Performed

- запуск topo-aware trio в реальном ModEM workflow
- внешний рабочий эталон для offshore station `z`
- отдельная оценка влияния clipped topo coverage на inversion behavior
- ручная проверка нового map-preview формата во вкладке `model-building`

## Open Validation Risks

- internal consistency уже подтверждена,
  но runtime correctness в ModEM ещё не подтверждена
- coastal/offshore station convention согласована: sea surface по умолчанию,
  discretized seafloor как отдельная настройка; оба варианта ещё нужно проверить
  реальным запуском ModEM

## 2026-08-05 VTK Reload Regression

- Подтверждён импорт приложения после замены in-page reset на атомарную очистку
  runtime с полным browser reload через `dcc.Location(refresh=True)`.
- Focused regression-проверки полной очистки `AppRuntime` и соответствия
  расширения файла его содержимому: `2 passed`.
- После удаления camera store/Promise подтверждён импорт приложения с исходным
  прямым camera wiring.
- Повторные focused-проверки полной очистки `AppRuntime` и соответствия
  расширения файла его содержимому: `2 passed`.
- Проверка кодировки `mtvis`: проблем не найдено, проверено `27` файлов.
- Browser acceptance: после полного сброса ошибка `getViewMatrix` не возникает,
  следующая модель загружается и визуализируется.
- `.rho` с той же сеткой сохраняет текущую камеру; другая сетка и переходы
  `.rho`/`.vtk` корректно применяют рассчитанный стартовый ракурс.
- Принятое ограничение: первый `.rho` после полного reset/reload открывается с
  камерой dash_vtk по умолчанию, а не с программным стартовым ракурсом.
