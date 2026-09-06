# DASH_CORE

Короткая карта ядра Dash-приложения. Без feature-специфики.

## App Init

`mtvis/app.py`:

1. создаёт `dash.Dash`
2. создаёт `AppRuntime`
3. собирает layout
4. регистрирует callback groups

## AppRuntime

`mtvis/app_runtime.py` хранит общее runtime state приложения.

Главные роли:

- loaded model / observed data state
- upload decoding
- shared runtime metadata for UI
- bridge between callbacks and heavier plotting/data logic

Важно:

- основной state живёт не только в `dcc.Store`
- тяжёлое состояние держится в `AppRuntime`

## Layout

Основной layout собирается в `mtvis/layout/main_layout.py`.

Главные вкладки:

- `model-building`
- `visualization`
- `observed-curves`
- `2d-slices`
- `pseudo-section`

Отдельный layout для 2D slices вынесен в `mtvis/layout/slice_tab_layout.py`.

## Callback Groups

### `model_building_callbacks.py`

Роль:

- import station data
- mesh recommendations
- preview model
- export pipelines

### `visualization_callbacks.py`

Роль:

- load ready-made `.rho/.ws/.dat`
- update active profile
- build 3D visualization flow

### `analysis_callbacks.py`

Роль:

- observed curves
- pseudo-sections
- profile heatmaps

### `colorbar_callbacks.py`

Роль:

- sync color scale controls
- rebuild editable colorbar state

## High-Level Data Flow

Общий flow:

1. `dcc.Upload` получает файл
2. `AppRuntime` декодирует payload
3. `io_parsers` превращает текст в project data structures
4. callbacks обновляют state, controls и figures

## Boundaries

- `DASH_CORE.md` описывает только ядро Dash.
- Детали topo-aware ModEM вынесены в отдельные docs.
