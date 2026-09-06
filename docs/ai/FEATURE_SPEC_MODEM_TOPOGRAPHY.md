# FEATURE_SPEC_MODEM_TOPOGRAPHY

Спецификация topo-aware export для ModEM в текущем проекте.

## 3D Station Marker Contract

- For stations inside the loaded model domain, the 3D marker anchor is the
  station X/Y position projected to the upper earth surface of the original
  loaded model.
- The anchor is independent of profile, core, manual-cell, air, and
  resistivity display clipping. Removing the supporting cells leaves the
  marker suspended at its original model-space position.
- Rectilinear/ModEM markers contact the exact first non-air Z edge; no offset
  derived from deep or padding-layer thickness is applied.
- The marker body extends outward from that anchor, while its tip/contact point
  remains on the original surface.
- This is a 3D visualization rule only. It does not change topo-aware export or
  the station elevations written to ModEM `.dat`.

## What Topo-Aware Export Should Do

При включённом topo-aware режиме export должен:

- принять station dataset
- принять регулярный topo `XYZ`
- встроить relief/bathymetry в модель
- выдать согласованный набор:
  `.ws`, `.cov`, `.dat`

## Inputs

- station dataset:
  `.edi` или готовый ModEM `.dat`
- topo grid:
  регулярный `XYZ`, одна строка = `x y z`

Local machine path examples:

- `B:\Work\nikita\kunashir\topo_kunashir_with_sea.dat`
- `B:\Work\ModEM\Про ModEM\ModEM_UserGuide.pdf`

## Outputs

- topo-aware `.ws`
- topo-aware `.cov`
- topo-aware `.dat`

## How Topography Affects `.ws`

- по умолчанию поверхность рассчитывается автоматически:
  интерполяция по центру для ячеек мельче DEM и среднее по площади для более
  крупных ячеек; принудительная интерполяция по центру остаётся отдельным режимом
- сглаживание суши в паддинге задаётся независимо для севера, юга, востока и
  запада, по умолчанию выключено и ведёт к средней высоте суши на внутренней
  опорной границе
- воздушные слои покрывают диапазон рельефа, но полностью пустые слои воздуха
  выше максимальной отметки не создаются
- сопротивление воздуха задаётся в Ом·м, по умолчанию `1e12`, с нижним
  ограничением `1e8`
- режимы моря: `none` (`Без воды`) и `sea` (`Море`, по умолчанию)
- в режиме `none` отрицательные отметки считаются сухой землёй, datum равен
  минимальной sampled-отметке, маска `9` не создаётся
- в режиме `sea` доля воды определяется из средней по площади толщины воды;
  частичная ячейка смешивается через проводимость:
  `sigma = f/rho_sea + (1-f)/rho_cell`, затем `rho = 1/sigma`
- сопротивление моря задаётся в Ом·м, по умолчанию `0.3`
- ячейка закрепляется маской `9`, если доля воды не меньше расширенного порога
  минус `1e-6`; порог по умолчанию `1.0`, поэтому закрепляется только чистое море

## How Topography Affects `.cov`

- `.cov` должен отражать topo-aware model zones
- `0` используется для air
- `9` используется для ocean
- `1` используется для обычных и смешанных свободных ячеек модели
- writer получает готовые air/sea masks от model builder и не восстанавливает
  их по значениям сопротивления
- raw block `.cov` нельзя сравнивать с raw layer `.ws` без учёта файлового порядка:
  для mask blocks используется north-axis flip

## How Topography Affects `.dat`

- stations должны быть согласованы с topo-aware mesh
- при topo-режиме station `X/Y` могут измениться,
  потому что станция ставится в центр ячейки
- station `Z` рассчитывается по готовой маске модели
- морская станция по умолчанию ставится на поверхность воды; отдельная настройка
  ставит её на нижнюю границу ячейки, содержащей расчётное морское дно

## Model Elevation Metadata

- `origin_z` сохраняет своё определённое ModEM назначение и не используется как
  абсолютная географическая высота
- комментарии `.ws` и `.dat` записывают абсолютную отметку верха модели,
  глубину уровня моря от верха модели, число воздушных слоёв и диапазон рельефа
- loaders читают эти значения обратно для восстановления абсолютных отметок

## 2D Section Station Markers

- в ModEM/rectilinear 2D-срезе каждый пикет должен находиться на локальной
  верхней границе земли именно отображаемого растра
- локальная поверхность определяется верхней гранью первой земной строки в
  ближайшей доступной профильной колонке; земля определяется тем же порогом
  `rho < AIR_RESISTIVITY_MIN`, что и остальная визуализация
- показанный воздух не считается поверхностью для пикета
- общая горизонтальная линия пикетов/поверхности не рисуется
- проекция использует готовый 2D-растр и не запускает отдельный 3D/VTK surface
  lookup; правило одинаково для ModEM, DHEXA и tetra
- все ветки передают Heatmap точные границы ячеек по X/Y; для неравномерной
  ModEM-сетки геометрия строк не должна восстанавливаться из центров
- начальный X-диапазон объединяет границы валидного растра и позиции всех
  конечных пикетов, поэтому крайние пикеты ручного профиля остаются видимыми
- изменение только цветовой шкалы сохраняет пользовательский zoom; изменение
  геометрии растра или режима равного масштаба сбрасывает его
- изменение геометрии/глубины или режима равного масштаба создаёт чистый
  Plotly Graph, чтобы ранее вычисленный constraint-range не переносился на
  новую геометрию; style-only обновление Graph не пересоздаёт
- при равном физическом масштабе допустимо свободное поле области графика,
  если соотношение сторон данных не совпадает с контейнером
- modebar располагается в верхнем поле фигуры и не перекрывает пикеты или
  верхнюю границу разреза

## Confirmed By Current Project

- topo input принят как regular `XYZ`
- topo-aware `.ws` уже реализован
- topo-aware `.cov` уже реализован
- topo-aware `.dat` уже реализован
- в topo `.dat` stations center to mesh cells
- в topo `.dat` stations project to model topography
- в UI пользовательские тексты переведены на более общий язык:
  `с учетом рельефа и глубин`
- после импорта `XYZ` UI показывает:
  покрытие станций,
  покрытие текущей сетки,
  warning про использование крайних значений файла вне покрытия
- если файл рельефа не покрывает станции,
  генерация блокируется

## Confirmed By Manual

Подтверждено по ModEM User Guide:

- topography влияет не на один файл, а на согласованный набор `.ws/.cov/.dat`
- air должен быть отражён и в модели, и в `.cov`
- ocean/bathymetry требует отдельной маркировки
- station elevation должен быть согласован с моделью

## Fixed Choices

- при включённом море отрицательные `z` во входном `XYZ` трактуются как
  bathymetry; отдельная land/ocean mask на этом этапе не используется
- текущая water resistivity берётся как `0.3 Ohm*m`
- текущая air resistivity берётся как `1e12 Ohm*m`
- текущий topo `.dat` ориентируется на station-at-cell-center behavior
- если topo не покрывает часть текущей сетки,
  вне покрытия используются крайние значения файла, а не реальная экстраполяция

## Needs Verification

- runtime check на реальном запуске в ModEM
- внешний рабочий пример для проверки обоих положений offshore station `z`
- влияние clipped topo coverage по краям mesh
- минимальный формат map visualization в `model-building`
- необходимость послойного распределения воды после анализа числа смешанных
  ячеек и толщины породы над водой на окончательной производственной сетке
- configurable sea level и плавный переход между interpolation/averaging
  намеренно отложены на следующий этап
