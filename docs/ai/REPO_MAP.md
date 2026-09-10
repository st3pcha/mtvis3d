# REPO_MAP

Короткая стабильная карта проекта. Без текущих feature-деталей.

## Entry Point

- `run.py`
  Запускает `app` из `mtvis.app`.

- `mtvis/app.py`
  Центральная сборка приложения:
  `Dash`, `AppRuntime`, layout, callback registration.

## Main Areas

### Dash Core

- `mtvis/app.py`
- `mtvis/app_runtime.py`
- `mtvis/layout/main_layout.py`

Ответственность:
инициализация приложения, runtime state, сборка основного layout.

### Model Building / Export

- `mtvis/callbacks/model_building_callbacks.py`
- `mtvis/model_building_helpers.py`
- `mtvis/io_parsers.py`
- `mtvis/mt_data_structures.py`

Ответственность:
импорт station data, рекомендации по сетке, preview model, экспорт ModEM/FEMTIC.

### Visualization

- `mtvis/callbacks/visualization_callbacks.py`
- `mtvis/vtk_render.py`
- `mtvis/plotly_views.py`

Ответственность:
загрузка готовых моделей, 3D view, map/profile-related figures.

### Analysis / Sections

- `mtvis/callbacks/analysis_callbacks.py`
- `mtvis/sections_plotting.py`
- `mtvis/mt_data_analysis.py`

Ответственность:
heatmaps, pseudo-sections, observed curves, profile/depth outputs.

### FEMTIC Export

- `mtvis/femtic_export.py`
- `mtvis/dhexa_planner.py`

Ответственность:
экспорт в FEMTIC-совместимые структуры и преобразование существующей Regular
resolution envelope в adaptive D-Hexa initial mesh + global CUBOIDS.

## Key Stable Files

1. `run.py`
2. `mtvis/app.py`
3. `mtvis/app_runtime.py`
4. `mtvis/layout/main_layout.py`
5. `mtvis/callbacks/model_building_callbacks.py`
6. `mtvis/io_parsers.py`
7. `mtvis/model_building_helpers.py`
8. `mtvis/mt_data_structures.py`
9. `mtvis/callbacks/visualization_callbacks.py`
10. `mtvis/vtk_render.py`
11. `mtvis/sections_plotting.py`
12. `mtvis/mt_data_analysis.py`
13. `mtvis/femtic_export.py`

## Rule of Thumb

- `REPO_MAP.md` отвечает только за стабильную верхнеуровневую карту.
- Текущий topo-aware ModEM scope вынесен в:
  `ACTIVE_AREA.md`,
  `FEATURE_SPEC_MODEM_TOPOGRAPHY.md`,
  `REFERENCE_MTPY_TOPOGRAPHY.md`,
  `VALIDATION_MODEM_TOPOGRAPHY.md`.
