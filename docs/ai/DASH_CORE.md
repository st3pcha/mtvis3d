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
- `nrms`
- `convergence`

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
- nRMS, история сходимости и невязок по итерациям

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

- Загрузка и очистка публикуют `loaded-data-version`. Зависимые
  вычислительные callbacks читают версию данных, текст статуса относится к
  представлению. См. [контракт загрузки](FEATURE_SPEC_DATA_LOADING.md) и
  [локализацию](LOCALIZATION.md).
- 2D-сечения tetra и D-Hexa строятся по канонической геометрии пересечения
  ячеек с профилем. Для tetra используется прямое пересечение с плоскостью,
  для D-Hexa — VTK cutter с общим правилом владения. Растр служит для
  отображения. Его бюджет и шаг отображения не определяют каноническую
  геометрию. Изменения масштаба, глубины, видимости воздуха и стиля
  используют её кэш. Старый точечный sampler оставлен как явный fallback.
  В проверках закрытия этапа прошло 114 целевых тестов. Основная стоимость
  остаётся на первом построении нового профиля, особенно для tetra свыше
  миллиона элементов.
- Имена FEMTIC из `stations.csv` проходят через `StationNames` в
  `femtic_station_metadata.py`. Пары наблюдений и расчётов сопоставляются
  по исходным записям и координатам. Обновление имён патчит видимый текст,
  а ключи выбора, категории nRMS, вершины профиля и численные выгрузки
  используют исходные идентификаторы.
- Контракты положения станций в 3D и 2D описаны в
  [спецификации рельефа](FEATURE_SPEC_MODEM_TOPOGRAPHY.md).
