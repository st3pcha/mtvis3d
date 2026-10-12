# Feature spec: data loading, project switching, auto-build

Date: 2026-10-05. Status: stages 1-2 implemented (2026-10-06), stages 3-6 (2026-10-11,
all browser-tested). Branch to start
from: `vis-upload-buttons`. Implement stage by stage (see "Stages"); every
stage must leave the app working and ship with its own tests.

## Problem (found 2026-10-05, analysis only)

- `AppRuntime` (one per Python process) holds the grid, observed data
  (`obs_data`) and modelled data (`model_data`). The load callback
  `load_visualization_inputs_callback` (`visualization_callbacks.py`) reads the
  whole state at the start, replaces the loaded slot and writes the whole state
  back at the end. Consequences:
  - Project mixing: a new grid keeps the previous obs/mod data; nothing tells
    the user. FEMTIC file names repeat across versions (`observe.dat`,
    `result_0_iterN.csv`), so the status line cannot show it either.
  - Lost update: two overlapping loads (heavy grid + obs loaded meanwhile)
    overwrite each other's slot. Confirmed in-process (Flask test client,
    Sung `result_3_iter7.vtk` + Shillong `observe.dat`): obs lost after the
    grid finished. In the browser the renderer also drops the older request's
    result (`eDuplicates` in dash-renderer), so page and server disagree.
- FEMTIC CSV coordinates are copied in place, by site name, from whatever obs
  is loaded (`merge_coordinates_by_name`); sites missing from a new obs keep
  stale coordinates.
- Dependent views listen to text (`vis-load-status.children`,
  `model-file-info.children`). Pseudosections and the NLCG log never react to a
  load. The drawn profile is reset by any obs/mod **upload** (even same
  project, even a failed parse) but not by path loads or a new grid.
- Every grid load resets field, cell clipping, colour range, edges, palette
  inversion, profile cut, station display and the camera; obs-only loads also
  refit the camera (`model-file-info.children` is a refit trigger). The curves
  station selection jumps to the first station on every load.
- With «Обрезка вдоль профиля» on and no drawn profile, the 3D cut runs along
  all stations (`vtk_render.py`, `clipping_profile_points = station_coords`).
- «Очистить все данные» = `clear_loaded_state()` + full page reload via
  `dcc.Location(refresh=True)`. Works in one tab, but resets every setting and
  the «Построение модели» tab, and a load still in flight writes its data back
  after the clear.
- `inversion_proc` is built on every load and never used.
- Caches reviewed, OK: `profile_slice_geometry` canonical cache and
  `sections_plotting` locator/raster caches (keys include VTK MTimes, cleared
  on dataset change); station projection surface (object identity); font/glyph
  `lru_cache`; D-Hexa geometry cache (SHA-256 of contents); 2D-slice
  `uirevision` (hash of cell edges: same grid keeps zoom). Weak spots:
  module-global data copies in `sections_plotting`/`vtk_render`
  (`configure_runtime`) can mix data if a load commits mid-plot (transient);
  `clip-km-dataset-id` stores Python `id()` of the grid, safe only while the
  old grid is alive (breaks once "clear" stops reloading the page).

## User scenarios (from the user)

Loading («Визуализация»):

- L1. Load the heavy model and, while it parses, load obs and mod data. Must
  stay possible and fast.
- L2. Previous iteration, same grid: keep obs/mod and all settings.
- L3. Model from another project (other region, maybe FEMTIC instead of
  ModEM): old obs/mod must go.
- L4. Compare inversion versions of one project (grid usually the same, not
  always). Sometimes new mod data are loaded to check fit, sometimes only the
  model matters and the mod data version is irrelevant.
- L5. Model only, quick look. L6. Obs only, data quality. L7. Swap obs for the
  same model (error floors, subset, tipper). L8. Several FEMTIC CSV files of
  one run. L9. Re-read a file changed on disk (path load).

Profiles / sections:

- P1. Only the 3D model, no profile: 2D slice and pseudosection tabs do no work.
- P2. Most common: cut the model along a profile and look at its 2D slice;
  pseudosections not needed.
- P3. Same slice of another iteration or inversion setting (same grid): same
  profile, zoom and fixed colour limits.
- P4. 2D slice and pseudosections.
- No drawn profile = no 2D slice and no pseudosections. The automatic profile
  through all stations is a rare fallback; data usually has many profiles.

## Agreed behaviour

### 1. Load options (section «Загрузка данных»)

Two controls, no blocking dialogs. Both always start from the defaults (not
remembered between sessions or after a reload; may be added later). Applied
only after a **successful** model load (a failed load changes nothing).

- «При загрузке модели удалять наблюденные и модельные данные»:
  «Не удалять» / «Если модель другого размера» (default) / «Всегда».
- «При загрузке модели сбрасывать»: «Ничего» (default) / «Пределы шкал» /
  «Все настройки».

Timing rule (L1): only data loaded **before** the model load started may be
removed; obs/mod loaded while the model was parsing belong to the new model.

"Same size" (no file names involved): rectilinear grid = equal dimensions and
cell edges (tolerance); unstructured grid = equal cell type, cell count and
bounds (tolerance). First model of a session: nothing to compare, nothing
removed.

When data are removed by the option, the NLCG/cnv log is cleared too, and the
load status says what was removed and why, e.g. «Наблюденные и модельные
данные удалены: модель другого размера».

### 2. Settings groups

| Group | Contents | Behaviour |
|---|---|---|
| A. Grid-dependent | cell clipping values and limits, km clipping, camera, auto axis-tick steps, 2D max depth | automatic, no option: kept for the same size, reset for a different size |
| B. Display preferences | 3D: field, palette, inversion, nodes, edges, lighting, hide air / high-resistivity, markers, axes mode and style; 2D slice, pseudosection, curves and nRMS display settings | reset only by «Все настройки» |
| C. Colour-scale limits | 3D range, 2D min/max, pseudosection ranges, curves period/y limits, nRMS range | empty = auto (section 3); emptied by «Пределы шкал» and «Все настройки» |
| D. Profile | drawn profile, corridor width, «Обрезка вдоль профиля» switch | follows the data (section 5), not the settings options |

Never reset by the options: the two load options themselves, the auto-build
ticks (section 6), the «Построение модели» tab. Obs/mod-only loads never reset
settings and never refit the camera. The curves station selection is kept if
the station still exists.

Implementation note: group B/C defaults are read once from the built layout
(walk `app.layout`, initial `value`/`checked` of the listed ids), so a reset
cannot drift from the layout. Keep the id lists as constants next to the
callbacks.

### 3. Colour limits: empty = auto

Every limit field works like «2D срезы» already does (`slice-value-min/max`):
empty = from the data, placeholder shows the auto value («авто: 3»), a typed
value is fixed and survives model loads.

- Already so: 2D slice, pseudosection ρ/φ/Δ ranges (`_range_input`), curves
  limits (value None).
- nRMS (`inversion-rms-min/max`, `rms-min/max`): fixed defaults 0 / 5;
  «Пределы шкал» restores the defaults.
- 3D (`color-range-slider` + `value-min/max`, synced in
  `colorbar_callbacks.sync_color_range`): needs an auto state. Fields may be
  empty (placeholder = auto range of the current model); the slider shows the
  effective range; moving the slider writes numbers into the fields (fixed);
  clearing a field returns that bound to auto. Exact interaction to settle in
  its stage.

### 4. File-set panel and warnings

Three rows: «Модель» / «Наблюденные данные» / «Модельные данные». Each shows
the file name, the folder for path loads (uploads have no path in the
browser), size, load time and what was read (cells / stations / periods), and
the «Оси файла» setting used for that file.

All warnings are **red** text in this panel:

- data kept from before the current model and the model has a different size;
- few stations inside the model's horizontal extent;
- observed vs modelled stations: matched pairs by XY
  (`match_station_pairs_by_xy`), e.g. «совпадают 80 из 119»;
- observed vs modelled periods differ;
- FEMTIC CSV: sites that got no coordinates;
- «Оси файла» differed between the loaded files;
- FEMTIC iteration numbers in file names differ (model iter11, mod iter12).

No logic uses file names; names are for orientation only.

### 5. Profile rules

- The drawn profile is removed when obs/mod were removed by the data option,
  by «Очистить данные», or when newly loaded obs/mod have fewer than 2
  stations inside the profile corridor (checked by coordinates). It is kept
  for a new model with data kept and for new mod data of the same project.
  Limitation: two projects both centred near local (0, 0) may pass; the red
  warnings are the second safety net.
- «Обрезка вдоль профиля» is a preference: the 3D cut is applied only while a
  drawn profile exists. Profile removed → no cut, switch stays on; a new
  profile → cut again without touching the switch. The automatic cut through
  all stations is dropped; the hidden `profile-direction` radio then has no
  role.

### 6. Auto-build of 2D slice and pseudosections

Two ticks next to the profile editor (excluded from the settings reset):
«Строить 2D срез автоматически» (default on), «Строить псевдоразрезы
автоматически» (default off). The «Построить» buttons stay as forced rebuild.

| Situation | Tick on | Tick off |
|---|---|---|
| no drawn profile | empty, hint «Нарисуйте профиль» | same |
| profile drawn/changed, or its data replaced | rebuild | figure kept + grey note «Данные или профиль изменились — нажмите «Построить»» |
| needed data removed (2D: model; pseudo: obs+mod) | figure cleared | figure cleared |
| «Построить» pressed | rebuild | rebuild |

- «Построить» with no drawn profile is the only way to get the automatic
  profile through all stations.
- A drawn line arrives as one relayout event: rebuild at once. A profile built
  by clicking stations: rebuild ~1 s after the last click.
- 2D zoom kept for the same grid (existing `uirevision`); typed limits kept.

nRMS and «Набл./мод. данные»: no ticks. Build when the tab is opened (nRMS
already does); on a data change rebuild only if the tab is visible, otherwise
on the next opening.

### 7. Buttons

- «Очистить данные» in «Загрузка данных» (replaces «Очистить все данные»):
  removes model, obs, mod, profile, figures and NLCG log; keeps all settings;
  no page reload.
- «Сбросить приложение» top right, in the tab row: today's behaviour (server
  clear + page reload, everything to defaults including «Построение модели»).
  One click (the two-click confirmation was removed at the user's request,
  2026-10-11). Neutral styling.

## Safety rules (stage 1, before any visible change)

- S1. Loads parse in parallel as now (L1 stays fast). The commit writes only
  the loaded slot into the current state, under one `threading.Lock`; values
  derived from several slots (FEMTIC CSV coordinates, warnings) are computed
  from the state at commit time.
- S2. Generation number in `AppRuntime`: «Очистить данные» and «Сбросить
  приложение» increment it; a load that started under an older generation
  discards its result.
- S3. Per-slot sequence numbers (taken when a load starts) implement the
  timing rule of section 1.
- S4. One `dcc.Store` (e.g. `loaded-data-version`:
  `{generation, grid, obs, mod}` counters) is written by every load and clear;
  dependent callbacks listen to it instead of status text.
- S5. `clip-km-dataset-id` uses the grid counter instead of `id()`.
- S6. FEMTIC CSV coordinates are not mutated in place across obs changes:
  re-derive from the current obs at commit; unmatched sites get no
  coordinates (and a warning), never stale ones.
- S7. Remove `inversion_proc` (computed, never used).

Stage 1 as implemented (`app_runtime.py`): `begin_load()` returns a
`LoadTicket(generation, seq)` from one global, increasing load counter;
`commit_loaded_slots(ticket, {slot: (data, name)})` (slots `grid`/`obs`/`mod`)
writes under `_state_lock` only slots whose stored start seq
(`slot_load_seq`) is older than the ticket, so an older-started load of the
same slot never overwrites a newer one (matches the browser, which also
drops the older response). The timing rule of section 1 compares
`slot_load_seq["obs"/"mod"]` with the grid ticket's seq.

Stage 2 as implemented: `get_runtime_state()["data_version"]` =
`{generation, grid, obs, mod}` (the slot stamps above serve as counters);
store `loaded-data-version` (main layout) is written by the load callback and
the clear callback. All former listeners of `vis-load-status.children` /
`model-file-info.children` (3D render + camera refit set, axis style, clip-km,
profile view, download buttons, 2D max depth / raster block, curves, nRMS,
Rho(Z) stations) listen to the store; pseudosections and the NLCG log have it
as an Input but return `no_update` when it is the only trigger (until stages
4/6). `clip-km-dataset-id` = `[generation, grid]`. FEMTIC CSV coordinates:
`femtic_csv_loader.with_coordinates_by_name` (replaces
`merge_coordinates_by_name`) builds a new dataset at every obs/mod commit;
unmatched sites get NaN (station matching already treats them as unmatched).

Stage 3 as implemented (agreed with the user 2026-10-11): `mtvis/loaded_file_set.py`
(`grid_size_signature` / `same_grid_size` = the "same size" rule of section 1, reuse
in stage 4; `file_set_warnings`; `build_file_set_panel`). Box `vis-file-set-panel`
replaces `model-file-info` / `model-cells-info` / `model-dims-info` /
`model-error-info` (and the `build_app_layout` parameters `loaded_grid_name`,
`cache_dataset`, `error_message`). Row time = file modification date (upload
`last_modified` or `stat().st_mtime`), not the load time. Model row: rectilinear
«сетка nx×ny×nz»; unstructured (FEMTIC DHexa / tetra) «гексаэдры / тетраэдры, N
узлов» - no logical dims. `vis-load-status` keeps only errors and notes (skipped
files); the «Обновлено: ...» line is gone. `commit_loaded_slots(ticket, loaded,
file_info)` stores per-slot file info; `AppRuntime._update_data_grid_signatures`
assigns each obs/mod slot to a grid (the grid current at its commit; a new grid also
takes data loaded during its parse and data loaded before any grid) and sets
`data_from_other_grid`. Warning rules: stations outside the grid XY bounds - any
(skipped for FEMTIC CSV, coordinates come from obs); iteration numbers - `iterN`
(FEMTIC) and `NLCG_NNN` (ModEM) in model and mod names; periods equal within 1e-3
in log10.

Stage 4 as implemented (texts agreed with the user 2026-10-11): two controls, first in
the «Дополнительно» section of the visualization sidebar (moved there by the user from
«Загрузка данных»), all choices visible (the user found pop-up
selects hard to use): `vis-load-remove-data` radio group (`never` / `other_size` /
`always`) and `vis-load-reset-settings` segmented control (`nothing` / `limits` / `all`).
`commit_loaded_slots(..., remove_data=)` returns `CommitResult(committed, removed,
grid_resized)`; removal happens under the lock, only after a previous model existed
(also for «Всегда»), only for slots with `slot_load_seq < ticket.seq` (timing rule),
and stamps the slot with the grid ticket so a load of that slot started earlier is
refused. `grid_resized` (first model or other size) increments
`AppRuntime.grid_size_version` -> store `loaded-grid-size-version`, the trigger of
group A: cell clip values/max, km clip (`sync_clip_km_block`), legacy axis style /
tick steps (`populate_axis_style_controls`), 2D max depth, and the camera refit
(`_VTK_CAMERA_REFIT_TRIGGER_PROPS` lost `loaded-data-version`). The 3D colour range
(no auto state before stage 5) takes the new model's range on a size change or a
reset. The load callback no longer writes field, edges, palette inversion, profile cut
switches, `profile-direction`, station display. Group B/C reset:
`mtvis/callbacks/settings_reset_callbacks.py` (`LIMIT_SETTING_IDS`,
`DISPLAY_SETTING_IDS`, defaults walked from `app.layout` through every component prop,
outputs only values that differ); request store `settings-reset-request`. Status
parts (joined «; », first letter capitalised): «Наблюденные [и модельные] / Модельные
данные удалены: модель другого размера» (or «... удалены при загрузке модели» for
«Всегда»), «файлы сходимости удалены» (`nlcg-log-upload` contents/filename -> None),
«профиль удален», «Профиль удален: в его коридоре меньше 2 пунктов новых данных»
(`sections_plotting.count_stations_in_profile_corridor`, the same station selection
as the 2D slice / pseudosections, checked for each newly committed obs/mod),
«пределы шкал сброшены» / «все настройки сброшены». Obs/mod uploads no longer reset the
profile by themselves. Curves station selection is kept by station name
(`_values_kept_by_label`). «Очистить данные» (`clear_loaded_data`): runtime clear, empty
panel/status, profile, log and upload contents (same file can be loaded again), no
reload; 2D slice and pseudosections clear when their data are gone (the «Построить»
button still reports «Загрузите ...»). «Сбросить данные и настройки» (tab row,
`app-reset-button`): one click -> `reset_application` (server clear + reload; the
two-click confirmation and `app-reset-request` were removed later). 3D
profile cut only with a drawn profile (automatic cut through all stations dropped;
`profile-direction` is passed through but has no effect). Upload contents are emptied
by the load callback after every upload (success or error): the renderer calls back
only when `contents` changes, so after a removal the same file could not be uploaded
again (found in the browser); it also stops resending a large model with later loads.
The load callback is registered once per slot (same body, `load_slot` wrappers, all
outputs `allow_duplicate`): with one shared callback the renderer dropped the model
response when obs/mod were uploaded while the model parsed (confirmed in the browser
with Shillong ver1: grid-size store, colour range and km clip never arrived, the 3D
view showed only the colour bar). Each slot callback has only its own upload contents
as input, so obs/mod requests no longer carry the model file.

Stage 5 as implemented (interaction and texts agreed with the user 2026-10-11): the
hidden `color-range-slider` is only the holder of the effective 3D range (no visible
slider, so "moving the slider" does not apply). `value-min` / `value-max` start empty
(placeholder «авто»). Store `color-auto-range` = rounded range of the current model
(`pretty_resistivity_range`), written by the load callback for every committed model
(any size) and set to None by «Очистить данные». `colorbar_callbacks.sync_color_range`
(inputs: both fields + the store) writes the slider value/min/max =
`effective_color_range` (typed bound fixed and used as typed, no rounding; empty or
"" = auto) and the placeholders «авто: 3» / «авто: 1000» (`:g`, as in 2D) or plain
«авто» without a model. The fields are never written by callbacks except the settings
reset, so typed values survive model loads and «Очистить данные». Invalid pair
(min >= max) or no auto range: the slider keeps the last valid range, no error text;
an unchanged range is not resent (no extra 3D render). `value-min` / `value-max` joined
`LIMIT_SETTING_IDS` (default None), so «Пределы шкал» / «Все настройки» return both
bounds to auto. Found in the browser: a dmc NumberInput set to None by a callback keeps
showing its old number (the app then used auto while the field showed a value; this
also hit the stage-4 reset of the 2D / pseudosection / curves limits). The reset now
sends "" to limit fields (`settings_reset_callbacks._reset_value`); erasing a field by
hand sends "" as well, and every limit consumer treats "" as empty. Follow-up: group B
fields with an empty default (cut tolerance, axis steps, 2D section height,
pseudosection figure size, direction labels) also get ""; the reset and
`sync_clip_km_block` outputs are plain (not `allow_duplicate`), so a load renders the
3D view once (HANDOFF 2026-10-11). Stopgap removed: the load callback lost the slider and field min/max
outputs (24 outputs now). Known limitation (as before): a plain page reload with a model
still in the server shows the static layout (empty fields, slider 1..10000) until the
next model load.

Stage 6 as implemented (interaction and texts agreed with the user 2026-10-11): ticks
`slice-auto-build` (on) and `pseudo-auto-build` (off) under the corridor row of «Выбор
профиля» (`_checkbox`, value `["on"]` / `[]`; not in the reset id lists). Hint in the
empty figure area «Нарисуйте профиль на вкладке «Визуализация»» (`PROFILE_HINT`); grey
note under the tab's button «Данные или профиль изменились — нажмите «Построить разрез»»
/ «… «Построить псевдоразрезы»» (`slice-build-note`, `pseudo-build-note`). Builds run at
once also while the tab is hidden (user's choice; the 2D figure fits its panel when the
tab opens through the `slice_figure_fit.js` ResizeObserver). The decision table is one
pure function `analysis_callbacks.auto_build_action` -> clear / hint / stale / build /
keep, with the tab's store `slice-build-state` / `pseudo-build-state` = `{"shown": None |
"drawn" | "auto", "stale"}`: no data -> clear; button -> build (automatic profile through
all stations when none is drawn); no drawn profile -> hint, except a shown automatic
figure, which follows settings and data until the profile changes; profile or data
change -> build with the tick, else stale (figure kept, note; empty area if nothing was
shown); switching a tick on rebuilds a stale figure (user's choice); display settings
redraw only a shown figure (also a stale one, which clears the note). Profile trigger:
store `profile-build-request`, written by a no-output clientside callback on
`active-profile-store` with `set_props` after a timer: 1 s when the store carries
`"edit": "click"` (station click or undo in `update_active_profile_store`), else at once
(drawn line, corridor width, removal); the same point values + width as last time (map
zoom / pan) send nothing. 2D: Inputs `profile-build-request`, `loaded-data-version`,
`slice-auto-build`; the profile is a State; the stored viewport resets on profile, data
and tick builds (the same grid keeps the Plotly zoom through `uirevision`; a zoomed
FEMTIC raster is redrawn full-size until the next zoom). Pseudosections: the clientside
`pseudo-section-request` = `{reasons: triggered prop ids, width, height, t}` for the
button, profile request, data version and tick; panel size measured when visible, else
the last measured size, else estimated from the window (settings column
`_SETTINGS_PANEL_WIDTH`, 42 px tab bar, 12 px padding, scrollbar width). The server
callback lost the `active-profile-store` / `loaded-data-version` Inputs (they come as
reasons). Curves tab: Input `main-tabs` + store `observed-curves-outdated`; built only
while visible, changes meanwhile rebuild on the next opening. nRMS unchanged (already
lazy). Load status (user's request): `visualization_callbacks.LoadStatusBatch` keeps the
lines of overlapping loads (a batch lasts while any load runs; «Очистить данные» empties
it), so the last response shows all of them, errors in red; a single line renders as
before.

## Affected code

- `mtvis/app_runtime.py`: lock, generation, slot counters, commit helper,
  `clear_loaded_state`.
- `mtvis/callbacks/visualization_callbacks.py`: `load_visualization_inputs_callback`,
  `clear_visualization_and_reload`, `update_active_profile_store`,
  `update_profile_selection_view`, `sync_clip_km_block`,
  `populate_axis_style_controls`, `update_visualization`,
  `_VTK_CAMERA_REFIT_TRIGGER_PROPS`, `toggle_vtk_download_buttons`.
- `mtvis/callbacks/analysis_callbacks.py`: `populate_slice_max_depth`,
  `toggle_slice_raster_settings`, `create_heatmap_callback`,
  `create_pseudo_section_callback` (+ clientside request),
  `update_observed_curve_page_max`, `create_obs_curves_section_callback`,
  `refresh_observed_station_options`, `update_rms_map_period_options`,
  `create_rms_section_callback`, `create_nlcg_log_section_callback`,
  `populate_export_depth_stations`.
- `mtvis/callbacks/colorbar_callbacks.py`: `sync_color_range` (3D auto).
- `mtvis/vtk_render.py`: profile cut without drawn profile.
- `mtvis/femtic_csv_loader.py`: `merge_coordinates_by_name` use (S6).
- `mtvis/layout/main_layout.py`, `slice_tab_layout.py`,
  `pseudo_section_tab_layout.py`: new controls, file-set panel, buttons.
- `mtvis/model_building_*`: untouched.

## Stages

1. Safety (S1-S3, S7). No visible change. Tests: overlapping grid + obs loads
   keep both slots (the in-process probe as a test with small files); a load
   started before a clear is discarded; existing tests pass.
2. Plumbing (S4-S6). Version store, clip-km fix, FEMTIC coordinates. Existing
   behaviour kept except pseudosections/NLCG now receive the signal (used in
   stage 5). Tests: version counters, CSV coordinates after an obs swap.
3. File-set panel and red warnings (read-only).
4. Load options, groups A-D, profile rules, «Очистить данные», «Сбросить
   приложение». Tests: same/different size decisions, timing rule, profile
   kept/removed, settings reset from layout defaults.
5. Colour limits empty = auto (3D auto state, «Пределы шкал»).
6. Auto-build ticks, no automatic profile, profile-cut rule, click pause,
   lazy curves tab, stale notes.

After each stage: focused tests, `python tools/scan_text_encoding.py --root
mtvis`, short HANDOFF checkpoint. Manual acceptance on the real models
(Shillong, Sung FEMTIC versions, ModEM SUNG) for L1-L4 and P1-P4.

## Open questions

- Remember the options between sessions (browser store)? Not now.
- Side-by-side comparison of two slices (P3) is out of scope; PNG export is
  the workaround.
- Exact 3D auto-range interaction: settled in stage 5 (see "Stage 5 as implemented").
