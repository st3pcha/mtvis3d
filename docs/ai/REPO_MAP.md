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
экспорт в FEMTIC-совместимые структуры. D-Hexa строит собственную опорную
геометрию, на её основе рассчитываются начальная сетка и глобальные CUBOIDS.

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

## Документация

| Роль | Документы |
|---|---|
| Постоянные инструкции | [AGENTS.md](../../AGENTS.md), [порядок работы](WORKFLOW_RULES.md), [кодировка](ENCODING_RULES.md), [ограничения среды](ENVIRONMENT_LIMITS.md) |
| Архитектура | [ядро Dash и визуализация](DASH_CORE.md), [Regular/D-Hexa и экспорт FEMTIC](DHEXA_BUILDER_CURRENT_LOGIC.md), [локализация](LOCALIZATION.md) |
| Спецификации | [загрузка и смена набора](FEATURE_SPEC_DATA_LOADING.md), [обрезка FEMTIC](FEATURE_SPEC_FEMTIC_CLIP.md), [сходимость и история невязок](FEATURE_SPEC_MISFIT_HISTORY.md), [рельеф ModEM](FEATURE_SPEC_MODEM_TOPOGRAPHY.md) |
| Внешний технический ориентир | [сопоставление с mtpy](REFERENCE_MTPY_TOPOGRAPHY.md) |
| Текущее состояние | [HANDOFF.md](HANDOFF.md), [ACTIVE_AREA.md](ACTIVE_AREA.md) |
| Локализация, данные и правила проверки | [инвентаризация](LOCALIZATION_MESSAGE_INVENTORY.md), [проверяемый JSON](localization_message_inventory.json), [проверка покрытия](../../tools/check_localization_coverage.py), [регрессии](../../tests/test_localization_message_coverage.py) |

## Внешний архив

Исторические материалы этой ревизии хранятся в
`B:\Work\ModEM_read_output\mtvis3d_audit_archive`. В корне архива находятся
оригиналы `HANDOFF.md`, `ACTIVE_AREA.md`, прежние спецификации
`DHEXA_BUILDER_CURRENT_LOGIC.md` и `FEATURE_SPEC_DATA_LOADING.md`, отчёты
по сходимости, D-Hexa и рельефу ModEM, а также `promts.txt` и
`VIS_TAB_RENAMES.md`. Оригинал `LOCALIZATION_FINAL_AUDIT.md` лежит рядом
с `localization_final_screenshots/`. Привязки исторических ссылок к
исходникам относятся к исходному расположению и ревизии отчёта.
