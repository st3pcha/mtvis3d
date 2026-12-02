# Feature spec: data loading, project switching, auto-build

## Current behaviour

### 1. Load options (visualization sidebar «Дополнительно»)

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

For bounds with automatic mode, an empty value follows the data and a typed
value survives model loads. A model-load settings reset can restore defaults.

- Already so: 2D slice, pseudosection ρ/φ/Δ ranges (`_range_input`), curves
  limits (value None).
- nRMS (`inversion-rms-min/max`, `rms-min/max`): fixed defaults 0 / 5;
  «Пределы шкал» restores the defaults.
- 3D uses `value-min/max`. The hidden `color-range-slider` stores the effective
  range. `colorbar_callbacks.sync_color_range` combines typed bounds with
  `color-auto-range`. Empty bounds use the rounded model range and show that
  value as a hint. Invalid pairs keep the last valid range. Resets send `""`
  to empty numeric fields because programmatic `None` can leave an old number
  visible. A plain page reload while a model is retained on the server uses
  static layout defaults until another model load.

### 4. File-set panel and warnings

Three rows: «Модель» / «Наблюденные данные» / «Модельные данные». Each shows
the file name, the folder for path loads (uploads have no path in the
browser), size, file modification time and what was read (grid dimensions or
unstructured grid cells and nodes, stations, periods), and
the «Оси файла» setting used for that file.

All warnings are **red** text in this panel:

- data kept from before the current model and the model has a different size;
- any station outside the model's horizontal extent (FEMTIC result CSV
  uses observed coordinates and skips this separate bounds check);
- observed vs modelled stations: matched pairs by XY
  (`match_station_pairs_by_xy`), e.g. «совпадают 80 из 119»;
- observed vs modelled periods differ;
- FEMTIC CSV: sites that got no coordinates;
- «Оси файла» differed between the loaded files;
- model and result iteration numbers inferred from file names differ
  (`iterN` for FEMTIC, `NLCG_NNN` for ModEM).

File names serve as evidence for the iteration warning. Geometry size and
slot retention are decided from metadata and load order.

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
- The reset button (`app-reset-button`) in the tab row clears the server and
  reloads the page in one click. Settings return to defaults, including those
  in «Построение модели».

## Runtime contract

- `AppRuntime.begin_load()` returns a ticket with a generation and start
  sequence. Parsing runs outside the state lock. `commit_loaded_slots`
  commits the changed slot under the lock using current state, rejects older
  starts for that slot and discards results from a generation invalidated by
  clear/reset. Grid-load removal uses the same start sequence and protects
  obs/mod loads started during a grid parse.
- Each slot has a request wrapper with only its own upload contents as input.
  This prevents the browser renderer from discarding the slower grid response
  after another slot responds, and avoids resending the grid with obs/mod.
  Contents are cleared on success or error to permit the same-file retry.
  `LoadStatusBatch` accumulates results from overlapping loads.
- `loaded-data-version` publishes `{generation, grid, obs, mod}`.
  Grid-size changes publish `loaded-grid-size-version`, which drives
  grid-dependent defaults and camera refit. The km clip dataset identity is
  `[generation, grid]`. Status labels carry only presentation.
- FEMTIC result coordinates are rederived from the current observations
  on obs/mod commit via `femtic_csv_loader.with_coordinates_by_name`.
  Unmatched sites get NaN. The original science values and station names
  are preserved.
- `loaded_file_set.py` centralizes size signatures and mismatch warnings.
  Period comparison uses a tolerance of 1e-3 in log10. The runtime keeps the
  grid signature associated with each obs/mod slot for the mixed-set warning.
- `settings_reset_callbacks.py` reads display and limit defaults from the
  layout and emits changed values only. Curves keep a selected station by
  station name if it is still available.
- `analysis_callbacks.auto_build_action` selects clear, hint, stale, build
  or keep. Auto-build can run while a tab is hidden. Enabling the tick
  rebuilds a stale figure. A shown automatic profile may follow settings
  and data until the drawn profile changes. Display settings redraw an
  existing figure. The client sends `profile-build-request` only for a
  change in points or corridor width. Station edits use the one-second
  debounce. The pseudosection request also carries panel dimensions,
  falling back to the last measurement or a window estimate.

## Verification and limits

- The completed stages were checked in the browser with Shillong, SUNG FEMTIC
  and ModEM SUNG. The concurrency regression for a slow grid and faster
  observations motivated the per-slot wrappers. Detailed scenarios and
  results are preserved in the original spec and HANDOFF in the
  [external archive](REPO_MAP.md#внешний-архив).
- The two load options reset on reload. Side-by-side comparison of two
  sections remains outside the current feature.
