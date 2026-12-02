# HANDOFF

## Checkpoint 2026-12-03 — построение модели, локализация D-Hexa

- Добавлено 113 ключей в каждый каталог RU/EN. Локализованы автоматический
  и ручной планы, базовая сетка, вертикальный редактор, CUBOIDS и obs_site.
  Покрыты добавление, удаление, правка и копирование блоков, физические
  рекомендации, геометрические предупреждения, пороги `lh` и оценки.
  Оценочное число ячеек в плане и фактическое число элементов в VTK имеют
  разные подписи. Наложения CUBOIDS/obs_site используют общие привязки
  карты и срезов.
- В D-Hexa виден статус общего импорта рельефа. Сводка экспорта показывает
  параметры IDW, диапазон Z и охват базовой сетки горизонтальными
  границами точек рельефа. Охват границ — информационная проверка.
  Фактическое покрытие IDW зависит от радиуса и расположения точек.
- Локализованы результаты генерации, время по этапам, переиспользование
  геометрии, актуальность геометрии и пакета, подготовка наблюдений и
  диагностика экспорта FEMTIC. Сводка показывает целевой знак
  `exp(-iωt)` из сериализатора. В ручной ветви obs_site восстановлен
  отсутствовавший импорт функции расчёта ожидаемого ребра. Ошибки
  планировщика и автоматического obs_site теперь возвращают локализованное
  сообщение по тому же вычислительному событию.
- Сохранённый EN в начальной раскладке, поздние ответы, RU→EN→RU,
  допустимые и ошибочные правки, текущая и устаревшая геометрия, различия
  актуальности пакета и геометрии проверены через Dash и Node. Смена языка
  назначает подписи, оставляя числовые параметры, строки таблиц,
  пользовательские имена, массивы, масштаб, видимость и сигнатуры прежними.
  Команда, аргументы процесса и ключи переиспользования проверены на границе
  вызова makeDHexaMesh.
- В RU и EN с исходными байтами HEAD `4eb8fd8` совпали 9 файлов внутри
  ZIP для автоматического плана без рельефа и obs_site и 11 для ручного
  плана с географическим рельефом и пользовательским obs_site. Вызваны
  реальные сериализаторы, запись временных входных файлов и упаковщик.
  На вход подан фиксированный синтетический набор станций. Заглушка
  генератора записала три файла сетки, `depth.vtk` при рельефе и передала
  тестовый вывод журнала. Сравнение SHA-256 относится
  к содержимому файлов ZIP. Заголовки ZIP содержат метки времени.
- Шесть новых тестов в `test_dhexa_i18n.py` прошли. Целевой набор
  дал 420 passed, 5 failed. Все пять падений воспроизведены на чистом
  `4eb8fd8`: два исторических сравнения хешей Regular FEMTIC с рельефом
  в `test_branch_origin_ownership.py` и три проверки, которые используют
  словарные Dash ID как ключи в тестах владения origin, physics и relief.
  Проверка покрытия просмотрела 83 фрагмента, проверка кодировки — 50
  файлов. Синтаксис Python/JS и `git diff --check` прошли.
- Рабочие файлы `layout/main_layout.py`,
  `callbacks/{model_building,localization}_callbacks.py`,
  `dhexa_planner.py`, `femtic_export.py`, `model_building_helpers.py`,
  `plotly_views.py` и `locales/{ru,en}.json`. Обновлены
  `tools/check_localization_coverage.py` и обе инвентаризации.
  Проверки в `tests/test_{dhexa_callback_state,dhexa_export_freshness,dhexa_vertical_editor}.py`,
  `tests/test_{branch_data_ownership,branch_origin_ownership,branch_physics_ownership,branch_relief_ownership,topography_source_ownership}.py`
  и `tests/test_{error_policy,localization_callbacks,model_builder_i18n,plotly_views,regular_i18n}.py`
  учитывают новые презентационные свойства и неизменные численные контракты.

### Ручная приёмка D-Hexa

1. Сохранить EN, заново открыть пустую вкладку D-Hexa и проверить первый кадр.
   Загрузить станции и рельеф, переключить язык во время расчёта и сверить
   сводки, легенды, hover и подписи. Изменить масштаб и видимость слоёв.
2. Скопировать автоматический план в ручной и шаблон obs_site в
   пользовательский. Добавить, изменить и удалить блоки Z, строки CUBOIDS и
   obs_site. Переключить RU→EN→RU во время редактирования и сравнить числа,
   выделение и фокус таблиц. Переключить ветку сетки и проверить Regular.
3. Сформировать небольшую D-Hexa-сетку с наземным рельефом и без него,
   включая один сценарий с obs_site. Проверить состояния свежести после
   смены языка, изменения только наблюдений и изменения геометрии.
   Сверить содержимое выгруженных файлов и исходный журнал генератора.

Первый кадр браузера, жесты Plotly, фокус DataTable и нативный makeDHexaMesh
остаются ручными проверками. Намеренные исключения перечислены в
[инвентаризации](LOCALIZATION_MESSAGE_INVENTORY.md).

## Checkpoint 2026-12-02 — построение модели, локализация Regular

- Локализованы горизонтальная и вертикальная дискретизация, ядро, отступы,
  паддинг, настройки и редактор воздушных слоёв. Динамические строки X/Y,
  Z и воздуха публикуют связанные подписи и сохраняют ID, численные
  значения и пользовательские правки при смене языка.
- Покрыты текущие размеры, число базовых и итоговых ячеек ModEM и FEMTIC,
  обработанный рельеф, покрытие станций и сетки, совмещение, перепады,
  воздушный бюджет, параметры моря и морские рекомендации. Дополнительное
  прореживание карты описано отдельно от параметра прореживания расчётной
  сетки рельефа. Общие карта, срезы и ρ используют привязки этапа 1.
- Локализованы подготовка M, ковариация и результаты экспорта ModEM/Regular
  FEMTIC. Включены частичный успех .ws/.cov без .dat, несовместимые секции,
  батиметрия FEMTIC, валидация параметров, предупреждения о базовой станции,
  сводки записи, ошибки и вывод генератора. Целевой знак в сводке Regular
  соответствует `DEFAULT_FEMTIC_TARGET_WAVE_SIGN`. Технический вывод
  генератора и детали внешних исключений отображаются буквально.
- Добавлено 243 ключа в каждый каталог. Рабочие изменения в
  `layout/main_layout.py`, `callbacks/{model_building,localization}_callbacks.py`,
  `model_building_helpers.py`, `i18n.py`, `io_parsers.py`,
  `femtic_export.py`, `error_policy.py` и каталогах. Обновлены
  `check_localization_coverage.py` и обе инвентаризации, добавлен
  `test_regular_i18n.py`. В `test_dhexa_callback_state.py` проверяется
  равенство срезов после исключения намеренно уникальной ревизии выдачи,
  и ожидается переведённый заголовок сводки Regular.
- Восемь проверок Regular прошли. Целевой набор дал 285 passed, 2 failed,
  3 deselected. Оба падения относятся к ранее известным проверкам
  владения callbacks, которые используют словарные ID как ключи
  Python-словаря. Дополнительная проверка парсеров и экспорта дала 28
  passed и 41 deselected. Покрытие — 97 исходных фрагментов, кодировки —
  50 файлов. Синтаксис Python/JS и `git diff --check` прошли.
- Сравнены .ws, .dat, .cov и каждый файл в ZIP Regular FEMTIC при RU и
  EN. Реальные сериализаторы и упаковщик получили синтетические данные с
  M и типпером. Для ModEM проверено море, для FEMTIC — рельеф суши, а
  также оба экспорта без рельефа. По SHA-256 содержимое совпало с HEAD
  `531fdc8` для 12 файлов без рельефа и 14 с рельефом. Внешний
  makeDHexaMesh в проверке заменён детерминированным результатом.

### Ручная приёмка Regular

1. Сохранить EN и открыть пустую вкладку Regular. Проверить первый кадр
   подписей, всплывающие подсказки, прочерки и пустой предварительный просмотр.
2. Загрузить станции, добавить и удалить блоки X/Y, Z и воздуха. Задать
   разные значения, сменить RU → EN → RU и проверить их вместе с итогами
   вычислений. Переключиться в D-Hexa и обратно, проверить независимые настройки.
3. Загрузить рельеф, покрывающий станции и только часть сетки. Проверить
   непокрытые края, предельные значения, перепады и воздушный бюджет.
   Сменить язык во время расчёта, сверить текст, положение карты и масштаб.
4. Экспортировать .ws/.dat/.cov с M и Regular FEMTIC с наземным рельефом.
   Повторить с другим языком, сверить имена и содержимое файлов. Проверить
   отказ с отключёнными секциями и частичный результат ModEM.

Оба ранее отмеченных ограничения импорта EDI сохраняются. Фактический первый
кадр браузера, жесты и реальный вызов makeDHexaMesh остались за рамками
проверок этапа Regular.

## Checkpoint 2026-12-02 — построение модели, общая локализация RU/EN

- Локализованы общий импорт EDI и ModEM .dat, сведения и ошибки источника,
  координаты и предупреждения UTM, конвенция времени Z/T/M. В обеих
  ветвях переведены начало отсчёта, ρ полупространства, множитель глубины,
  параметры периодов, импеданс, типперы и общие/покомпонентные пороги
  погрешности. Источник рельефа, чтение с диска, сообщения о
  восстановлении высот и одинаковые параметры прореживания покрыты.
- Карта станций, восток–север, восток–глубина, север–глубина и график
  ρxy/ρyx/ρeff используют готовые текстовые привязки и локаль Plotly.
  Режимы подписей, названия файлов и станций, координаты, массивы,
  видимость и масштаб сохраняются. Язык не входит в зависимости
  вычислительных callbacks. Новый результат и явный сброс по
  двойному клику получают собственную ревизию, переключение языка
  сохраняет текущую.
- Добавлено 157 ключей в каждый каталог. Обновлены
  `layout/{main_layout,nrms_tab_layout}.py`,
  `callbacks/{model_building,localization}_callbacks.py`,
  `{app_runtime,io_parsers,plotly_views}.py`, каталоги RU/EN.
  Хуки `localization.js` переиспользованы. Изменены проверка покрытия
  и обе инвентаризации, добавлен `test_model_builder_i18n.py`,
  обновлены проверки подписей в `test_error_policy.py`.
- Четыре новых теста прошли. Целевой набор дал 256 passed, 2 failed,
  3 deselected. Обе ошибки воспроизведены на чистом HEAD в тестах
  `test_callback_source_authority_and_derived_metadata_ownership` и
  `test_actual_callback_dependencies_have_no_cross_branch_data_paths`
  используют словарный ID как ключ Python-словаря. Тесты Flask и Node
  проверяют сохранённый EN до гидратации, поздний результат и RU→EN→RU
  с загруженными данными, включая реальные ответы обеих ветвей.
  Проверка покрытия просмотрела 76 исходных фрагментов, проверка
  кодировки — 50 файлов. Синтаксис Python/JS и `git diff --check` прошли.
- Сгущения CUBOIDS/obs_site, редакторы, специализированные диагностики
  рельефа и экспорта остаются в этапах своих ветвей. Границы, исключения
  и существующий HTTP 500 при смешанном корректном и повреждённом
  upload payload описаны в [инвентаризации](LOCALIZATION_MESSAGE_INVENTORY.md).
  Пакетное объединение EDI сохраняет прежнюю подстановку знака из-за
  отсутствия метаданных исходных файлов в объединённом наборе.

### Ручная приёмка

1. Сохранить EN, открыть вкладку сначала без данных, проверить три кнопки
   импорта, информацию о данных, карту и пустые срезы на первом кадре.
2. Загрузить EDI со станциями из двух зон UTM и отдельно ModEM .dat
   с локальными координатами. Проверить EPSG, X ModEM на север и Y на
   восток, конвенцию времени, буквальные имена и сообщения об отказе.
3. Подключить рельеф загрузкой и через путь на сервере. В Regular
   проверить общий статус и диагностировать заполненные высоты. Выбрать
   разные параметры прореживания в двух ветвях и проверить слой при
   переходе между ними.
4. В обеих ветвях задать разные origin, границы периодов и пороги Z/T.
   Сменить язык при ожидаемом ответе. Затем увеличить карту и срезы,
   скрыть трассу ρ и переключить RU→EN→RU. Проверить сохранение чисел,
   масштаба, видимости, состояния панелей, текст modebar и двойной клик.

Проверка фактического первого кадра браузера, интерактивных жестов и
размещения длинных подписей остаётся ручной. Браузер, полный pytest
и тяжёлая генерация сеток не запускались.

## Checkpoint 2026-12-01 — ModEM NLCG convergence

- `mt_data_analysis.py` reads `Completed NLCG iteration` and the paired
  `with` as accepted states. It preserves printed tokens, reads each finite E/D
  field independently, reports `alpha_next`, and converts the integer
  nanosecond field from the matching `NLCG Iteration` timer. `include_events`
  adds START, trials and restarts. Session markers and numbering resets prevent
  stale pairs. The default accepted-only view serves RMS comparison, which
  excludes iteration numbers shared by multiple ModEM sessions.
- `sections_plotting.py` and the Dash upload callback show nRMS by iteration,
  the nRMS–m² trajectory, printed f and m², separate RMS² and λ·m² curves and
  stepped λ. The m² and contribution axes are linear. The f and λ axes use
  log only for positive series. The START square is iteration 0 and is excluded
  from the accepted count. A `to` diamond and dotted recalculation segments
  place the objective and regularization changes at the same accepted iteration.
  A restart without a λ update marks the current λ. Trials and gaps remain
  distinct from accepted states. Multi-file visibility follows the file legend.
- PNG paths and the iteration-misfit CSV schema are unchanged. ModEM parser
  fields are `f`, `m2`, `rms`, `lambda`, `alpha_next`, `elapsed_seconds`,
  `rms_squared`, and `weighted_model_penalty`, with printed tokens and session
  metadata. Removed the shared aliases for data misfit, roughness, objective
  and damping from ModEM rows. The FEMTIC parser and charts retain their fields.
- Verified the audit manifest by SHA-256. The 51 ModEM files contain 1,414
  accepted states versus 1,403 in the baseline. The 11 recovered rows have
  overflowed α. Prior f, m², RMS, λ and α values agree. The 64 eight-digit and
  714 nine-digit timer values match the writer's unit. All objective values
  agree within their print intervals. The corpus has 51 START states,
  74 printed λ updates and 12 orthogonality restarts. All 576 rows in the
  47 distinct actual FEMTIC `.cnv` files match the baseline. Full and RMS-only
  figure JSON agrees for representatives of all four CNV schemas.
- Checked actual Dash responses using `res0_oldVer/Modular_NLCG.log` and
  `B_exact_G2D_v2_NLCG.log`, including a two-file upload with a fragment ending
  at the first `to`. Regression tests exercise session gaps, RMS matching, CSV,
  and RU/EN startup, late responses and text-only figure patches. The localization
  architecture is in [LOCALIZATION.md](LOCALIZATION.md), linked from `AGENTS.md`.
  The inventories record the new strings and technical literals.
- Focused suite passed 129 tests with one skip for the unavailable Example 1
  dataset. The localization guard reviewed 72 fragments. Python compilation,
  the 50-file encoding scan and `git diff --check` passed.

Manual acceptance:

1. Load `res0_oldVer/Modular_NLCG.log`. Check START at 0, accepted iteration 14
   and the count of 56. Confirm the nRMS-only view includes START.
2. Load a copy of the first 23 lines of `B_exact_G2D_v2_NLCG.log` with the old
   log. Inspect the λ step from 10 to 1 at iteration 2, the dotted segments
   for f and λ·m², the unchanged nRMS trajectory and the file legend controls.
3. Join two NLCG logs in a temporary upload. Check the original numbers,
   separate line segments and session hover. For RMS comparison, check that a
   model iteration present in both sessions has no arbitrary log marker.
4. Save EN, reload, upload a log and switch languages during a build. On the
   finished graph zoom, hide a file and switch languages again. Check marker
   hover, zoom, visibility, PNG downloads and the iteration-misfit CSV.

Browser rendering and browser downloads remain manual checks. A solitary
START record uses a format shared by ModEM writers. An identified DCG or L-BFGS
run is excluded. Concatenation without a boundary marker or numbering reset
cannot be resolved from the visible NLCG records alone.

## Checkpoint 2026-11-30 - Inversion convergence and iteration misfits RU/EN

- Localized the complete settings panels, upload help, empty/error/success
  messages, comparison warnings, and PNG and CSV controls. The charts bind
  panel titles, axes, legends, hover, units and the Plotly modebar. File names,
  station names, exception details and export data remain literal.
- ModEM `.log` / `.txt` and FEMTIC `.cnv` use source-specific captions. The
  ModEM multi-file fields retain their existing f, m² and λ mappings. FEMTIC
  labels RMS, Misfit, Roughness, ObjFunc and Damp independently. Covered the
  full and RMS-only views, filename and α legends, and the direct ModEM
  builder with step length and elapsed time.
- Iteration misfits cover the seven panel groupings, Z/W/M via ModEM DAT
  and Z/W via FEMTIC result CSV, MED, L2, Q10–Q90 and the three quantile
  bands, grouped or pooled curves, OVERALL, and log RMS markers. The RMS and
  MSF/ERR calculations and CSV columns/units are unchanged. An empty
  component selection still uses every available component.
- Startup and response hooks use the effective locale before displaying
  text. A locale-only Patch preserves selections, traces, ranges, zoom,
  visibility and uirevision. Matching, statistics and plot builders have
  no language Input. A replacement response file with the same name and
  length now invalidates the parse cache when its content differs.
- Added 122 keys per catalog. Changed `layout/nrms_tab_layout.py`,
  `callbacks/{analysis,localization}_callbacks.py`, `misfit_history.py`,
  `sections_plotting.py`, `assets/localization.js`, the RU/EN catalogs,
  the coverage guard and inventories, and
  `tests/{test_convergence_i18n,test_nrms_i18n,test_sections_plotting}.py`.
- Focused verification closed with 250 passing tests and one skip for the
  unavailable real ModEM Example 1 data (248 in the main run and two
  individually rechecked after updating test expectations). Coverage
  reviewed 72 source fragments. Python and JS syntax, the 50-file encoding
  scan and `git diff --check` passed. Flask/Node tests used synthetic logs
  and responses. Browser rendering and real exports remain manual checks.

Manual acceptance:

1. Save EN, reload and open Convergence with empty inputs. Check both first
   upload captions and hints, then switch RU → EN → RU.
2. Load single and multiple ModEM logs, then FEMTIC convergence files. Try
   the RMS-only view and FEMTIC α captions. Replace one file, and switch
   languages while a build is pending. Check the first text of the result.
3. Load iteration responses, filter by component/station/iteration, and try
   MED, the quantile bands, grouped MSF/ERR, and log comparison. Zoom and
   hide a trace before switching languages. Check that the filters, axes
   and trace visibility are retained. Replace a response using the same
   filename and verify that the graph values change.
4. Check mixed/invalid uploads and a log with RMS outside tolerance. Test
   both PNG export paths and CSV, then revisit the nRMS and curve tabs
   with the same loaded data.

## Checkpoint 2026-11-28 - nRMS RU/EN

- Localized the nRMS settings, period/decade selector, panel controls, PNG rows
  and messages for missing data, unmatched stations, unavailable components
  and periods, empty results, and errors. An alert identifies the existing
  first-decade fallback when the selected decade has no valid misfits.
- Covered offset symbols, single-component bubbles, component mini-maps,
  and separate or combined charts by period and station. The supported
  components are Zxx, Zxy, Zyx, Zyy, Wzx and Wzy. Period bins and Z/W station
  summaries keep the existing RMS aggregation. Named stations keep literal
  captions. A station with a blank name uses its ordinal, such as `#1`.
- Reused the text registry, bound_text, Plotly bindings and localization.js
  hooks. Startup and late response hooks present the current language before
  insertion. A clientside Patch updates only bound text and the modebar locale.
  Graph builders and period options have no language Input. The existing
  uirevision and CSV station-label patches are retained.
- Added 49 keys per RU/EN catalog. Changed layout/nrms_tab_layout.py,
  callbacks/{analysis,localization}_callbacks.py, sections_plotting.py,
  assets/localization.js, locales/{ru,en}.json, the coverage guard and inventory,
  and tests/{test_nrms_i18n,test_localization_callbacks}.py.
- Focused regressions passed (138 passed, 1 skipped for unavailable
  convergence reference data, and 13 existing nRMS plotting tests passed
  separately). The guard reviewed 84 source fragments. Python and JS syntax,
  UTF-8 scan and git diff --check passed.
- Manual acceptance covers first paint with persisted EN, late build or empty
  result after switching language, zoom and trace visibility, CSV label
  updates, modebar tooltips and both PNG export paths. Convergence, iteration
  misfits and other tabs remain outside this stage.

## Checkpoint 2026-11-28 - Observed/modelled curves RU/EN

- Localized the curve controls, station modes and pagination, component and
  scale settings, appearance, PNG controls, status messages and plot text.
  Added 82 keys to each of the RU and EN catalogs. Curve modes cover Z
  resistivity/phase, magnitude/phase and Re/Im, Wzx/Wzy Re/Im and Wiese/Parkinson
  induction arrows. Source labels, CI hover, units, and Plotly modebar are bound.
- Reused the static label and choice registry, MessageText and bound_text,
  slice_text_bindings and the localization.js layout/response hooks. New and
  late responses use the selected language before insertion. A clientside
  callback reads the current section and applies a Dash text Patch only when a
  graph is present. Each new figure gets a UI revision if the builder supplied
  none, so text and modebar updates share the live zoom and visibility revision.
- Maintained the lazy/stale flow, observed/modelled pairing, CSV label updates,
  selected station identities and pages, arrays and error bars, and both PNG
  export paths. Blank station labels use a translated fallback; named stations
  use their literal labels. Empty station selections retain the existing defaults.
  Unavailable components are filtered as before. The existing alert is
  translated when nothing can be plotted; detailed diagnostics stay literal.
- Changed observed_curves_tab_layout.py, the shared PNG row in nrms_tab_layout.py,
  callbacks/{analysis,localization}_callbacks.py, sections_plotting.py,
  slice_i18n.py, assets/localization.js, locales/{ru,en}.json, the guard and
  inventory, and tests/{test_observed_curves_i18n,test_localization_callbacks,
  test_sections_plotting}.py.
- Focused suite: 159 passed. Final focused recheck: 21 passed. Coverage: 99
  reviewed fragments, with the curves
  layout and localization.js added to the guard. Python and JS syntax, encoding
  scan and git diff --check passed. The Node checks replay real Dash responses.
  Browser paint, modebar rendering, zoom gestures and actual PNG downloads
  remain manual checks. Other tabs' P2 and the next localization stage are pending.

## Checkpoint 2026-11-28 - Persisted EN and empty-page startup

- The three upload buttons already live inside dcc.Upload in the initial layout.
  Dash 4.1.0 suspends the Upload subtree for async-upload.js. A newly hydrated
  DashWrapper takes its parent's supplied component snapshot on the first
  render. This can be the original RU snapshot even after update_labels has
  written EN to the live layout. The file-set box and heading have separate
  presentation paths. No callback creates the upload cards.
- The renderer's layout_post hook applies EN to existing bound labels, empty
  statuses and automatic placeholders before hydration. It reads the pinned
  Dash persistence record without changing it or the selector default.
  request_post applies the current locale to explicit HTML and Plotly text
  bindings in arriving responses before insertion. Existing Outputs, IDs,
  ALL handling, set_props patches and data/figure builders are retained.
- Changed app.py, callbacks/localization_callbacks.py, assets/localization.js,
  visualization_i18n.py, slice_i18n.py and the existing profile/section figure
  binding calls. Added Node regressions over the real Flask layout, plus
  assertions for empty Clear data status and the general Reset response.
- In-process Flask replay with an empty layout and EN: 122 registered callbacks,
  62 initially eligible server callbacks, 59 HTTP 200 and 3 HTTP 204. Static
  dependency layers contained 40 / 9 / 7 / 3 / 1 / 2 callbacks. The measured
  requests totalled 165 ms sequentially (median 1.26 ms), including ~19 ms
  across nine locale consumers. The two palette editors cost ~29 ms each and
  the empty profile source ~17 ms per request. VTK returned the no-model status
  before geometry, and file parsers and numerical section builders were idle.
- Key chains: rho intervals / axis controls → 3D update → VTK status;
  profile source → map presentation, and profile status / section results →
  dynamic text; slice build → auto-range placeholders. D-Hexa recommendations
  → plan → active plan → automatic obs-site → active obs-site → validation /
  metrics is the longest static chain, including when the stores are empty.
- Warm HTML/layout/dependencies requests were ~3 / 23 / 2 ms. Initial script
  tags total ~2.13 MB uncompressed, and async-upload.js adds 19.4 kB on demand.
  A separate importtime run measured ~3.66 s in mtvis.app in a new process.
  Request replay excludes browser scheduling, script execution and React paint.
- Clear data empties vis-load-status. General Reset clears runtime and reloads
  via dcc.Location. The existing removal and settings-reset notices are for
  automatic actions during loads. No notification or startup optimization added.
- Focused suite: 244 passed, and four of those tests passed again with the final
  startup and Clear/Reset assertions. Coverage: 110 reviewed source fragments.
  Browser paint and the historical 7.5–7.9 s measurement remain unverified on
  this checkout. Full pytest, browser automation and heavy runs were omitted.

## Checkpoint 2026-11-18 - Remaining P1 messages in 3D, slices and pseudosections

- Localized the inventory's remaining P1 load/remove/reset/path/file/CSV statuses,
  section empty/profile/stale/parameter/build errors, and pseudosection
  periods/station-matching/build warnings and errors. Added 58 RU/EN keys.
- Reused message/render_message and bound_text. MessageText retains the existing
  RU string API while carrying explicit message descriptors through builders,
  ValueError and CSV metadata; arbitrary parser diagnostics stay literal.
- P1 Span children/title are initially empty until the existing sole text
  presenter renders the current locale, including late load results. Existing
  computational/container Outputs, no_update/PreventUpdate, scientific paths,
  figures, data and exports are preserved. No locale Input reaches a builder.
  The extra text presentation is asynchronous; browser latency was not measured.
- Updated LOCALIZATION_MESSAGE_INVENTORY.md and its JSON classifications:
  67 original fragments are localized_p1 with translation_keys, 110 raw fragments
  remain explicitly reviewed. Synthetic loaded_model_dat_name is internal
  metadata, not a visible message. Coverage still rejects new/reintroduced raw
  strings and now rejects missing RU/EN keys for localized_p1 records.
- Changed: i18n.py, visualization_i18n.py, loaded_file_set.py,
  femtic_station_metadata.py, sections_plotting.py,
  callbacks/{analysis,visualization,localization}_callbacks.py, locales/{ru,en}.json;
  tools/check_localization_coverage.py, tests/{test_p1_message_i18n (new),
  test_visualization_loading,test_station_metadata_import,
  test_visualization_dynamic_i18n,test_localization_callbacks}.py,
  inventory/report and this checkpoint.
- Validation: 251 focused tests passed (18 dependency deprecation warnings).
  Covers empty/error/stale states, first EN, RU/EN roundtrips, late results,
  literal data, forbidden builders/loaders during translation, unique Dash
  Outputs, optional absent dynamic graphs and numeric Plotly preservation.
  Coverage: 110 raw fragments reviewed, no gaps; py_compile, encoding scan
  (49 mtvis files) and git diff --check passed.
- No remaining inventory P1. P2 PNG/Rho(Z)/JS scaling, detailed parser diagnostics
  and other tabs remain outside this task. No full pytest, browser/MCP, heavy
  calculations or commits; no next task started.

## Checkpoint 2026-11-17 - Conditional-message inventory and no-model status

- Confirmed the reported no-model text originates in vtk_render's HTML
  status_children, not VTK scene geometry. Localized that message, empty-rho-filter
  fallback, missing-field warning and render-error prefix with four RU/EN keys.
  Raw field names, exception details and tracebacks stay literal.
- The renderer now publishes its status children to vtk-status-source.data;
  a sole lightweight vtk-status-message.children owner renders explicit existing
  bound_text descriptors in the current language. Untranslated results remain
  invisible until presentation, including late source arrivals. Scene/camera/
  colorbar outputs and numerical paths are unchanged; locale is not a renderer
  Input. This first-frame fix is specific to these new status messages.
- Also fixed the existing interval-validation error using sections.from/to.
  On language-only events, filter data and row styles are no_update; only error
  text changes. No VTK rebuild or scientific callback is invoked by this path.
- Added LOCALIZATION_MESSAGE_INVENTORY.md with all reviewed outstanding active
  templates in 3D/slices/pseudosections, priorities/reasons, and a brief inventory
  of model-building/curves/nRMS/convergence messages. Other tabs are unchanged.
  Mixed graph/download/numerical callbacks, parsers, PNG and ResizeObserver notes
  remain deferred rather than mass-patched. Non-visible builder successes,
  literal scientific/export labels and uncalled legacy helpers are distinguished
  from actual user-visible omissions.
- Added tools/check_localization_coverage.py: a small AST/JS source guard with
  177 explicitly classified fragments in localization_message_inventory.json.
  --all inventories production candidates; default mode flags new/stale raw
  templates in six reviewed dynamic source files. It excludes docstrings and
  console diagnostics and complements existing static-layout/Plotly tests; it
  does not claim complete runtime coverage or detect English-only omissions.
- Changed this step: vtk_render.py, visualization_i18n.py,
  callbacks/{visualization_callbacks,localization_callbacks}.py,
  layout/main_layout.py, locales/{ru,en}.json, tests/test_localization_callbacks.py,
  tests/test_localization_message_coverage.py (new), the guard/review/report above,
  and this checkpoint. Pre-existing working-tree changes were retained.
- Validation: main focused run 139 passed; after the additional validation-message
  fix, 11 focused cases/rechecks passed (overlap is not a unique test total).
  Cases cover actual no-model callback transport, first visible EN, RU/EN/RU,
  late results, no locale-triggered VTK/loading, preserved details/styles,
  interval no_update, unique Output ownership and guard detection of a new empty
  branch while ignoring logs/docstrings. Syntax, mtvis encoding scan (49 files)
  and source guard passed. Existing DataTable deprecation warnings only.
- No browser/MCP, full pytest, heavy calculations, commits or Git mutations.
  Frontend visual acceptance remains manual; no other tabs or VTK labels/axes/
  rendered colorbar were localized.

## Checkpoint 2026-11-17 - Dynamic localization stabilization

- Clip Reset removes the bound status span by returning empty children. The
  dynamic ALL binding reader now keeps a no_update slot for absent/invalid
  bindings, including None, null JSON and missing text; unexpected translation
  errors still propagate. Neither output array is filtered or reordered.
- bound_text and file-panel builders accept an explicit locale. Grid/obs/mod
  loading, station-name upload, clear-data, clip and active-profile callbacks
  read ui-language as State and publish their bound text in that language.
  Stored message keys/parameters still support translation without recomputation.
- Audited profile-map presentation, slice/pseudosection builders and auto-limit
  placeholders: they already use the selected locale before visible publication.
  Their geometry, numeric state and callback ownership remain unchanged, including
  optional dynamic graph State plus set_props for absent/late figures.
- Changed: visualization_i18n.py, loaded_file_set.py,
  callbacks/{localization_callbacks,visualization_callbacks}.py,
  tests/test_visualization_dynamic_i18n.py and this checkpoint.
- Validation: 45 dynamic-localization cases pass, including real Dash load,
  clip/reset/profile/name-upload/clear Outputs, missing ALL entries, RU/EN/RU,
  registry State-only locale dependencies and blocked-load language changes.
  The combined focused run also passed 105 existing cases across loading,
  static localization, slice/pseudosection i18n, auto ranges, file panels and
  text dependencies. Its sole failure was a new assertion naming the inner load
  function instead of the registered load_slot wrapper; corrected and retested.
- Limitation: an in-flight callback retains its request locale. Parent arrivals
  retranslate its completed result using the current locale; the delayed-load
  test confirms correction both ways, but a brief old-language frame remains
  possible. To eliminate it, publish completed data/messages to stores and render
  visible text clientside with the current locale. That architecture change was
  not introduced. Existing literal parser/load diagnostics remain outside scope.
- No browser/MCP, local server, full pytest, commits or history changes. Manual
  visual acceptance remains with the user.

## Checkpoint 2026-11-17 - Dynamic 3D-tab text and profile-map localization

- File-set summaries/warnings, clip-to-core explanations, MT station count and
  profile metrics/direction now carry language-independent message descriptors.
  Existing parent Output owners remain intact. An ALL-pattern presentation
  callback changes only bound span text/title on language or result arrivals;
  it never reloads files, recomputes matching/period counts or detects the core.
  File names, folders, timestamps, numeric formatting and user names stay literal.
  The original RU station caption remains 'Пунктов МТЗ: N'; noun-after-number
  summaries use RU/EN plural forms, including 1/2/5/11/21 cases.
- Profile geometry construction now publishes its completed figure to the
  profile-selection-source Store. A sole graph.figure presentation owner reuses
  slice_text_patch and station_label_patch; language/name changes patch the live
  figure, and new/late source arrivals get the current locale and station names.
  Map axes, legend, hover and empty-map annotations are bound. No trace ordering,
  arrays, coordinates, zoom, uirevision, drawing settings or VTK changes.
- Profile status retains its completed length/width/azimuth; locale changes only
  render its message. Automatic compass direction is translated there; no new
  direction decorations were added to the map. UI references in the two profile
  help texts use shared title keys and RU guillemets / EN curly double quotes,
  including the existing 'Draw open path' tool name.
- Changed this step: mtvis/{app,i18n,loaded_file_set,slice_i18n}.py,
  mtvis/visualization_i18n.py (new), layout/main_layout.py,
  callbacks/{visualization_callbacks,localization_callbacks}.py,
  locales/{ru,en}.json; tests/test_visualization_dynamic_i18n.py (new),
  tests/{test_localization_callbacks,test_visualization_i18n,
  test_callback_text_dependencies,test_station_display_names,
  test_visualization_loading}.py and this checkpoint. Prior static-stage changes
  already in the working tree were preserved.
- Validation: 204 targeted cases passed across two runs (202 initially; two test
  harness failures corrected and rechecked: ALL wildcard IDs in an ownership
  Counter and single-Output request serialization). Tests cover actual Dash text
  requests, RU/EN roundtrip, late results, plural forms, stored clip/profile
  metrics, text-only map patches, preserved Plotly state, station-patch
  compatibility and unique registered Outputs. Syntax and mtvis encoding scan
  passed (49 files); existing DataTable/VTK deprecation warnings only.
- Still untranslated: general load errors/notes, raw parser/station-metadata
  diagnostic strings, VTK render status, PNG export status and resistivity-input
  validation errors. VTK scene labels/axes and its rendered colorbar remain out
  of scope. Manual frontend/async acceptance is pending; no browser/MCP, full
  pytest, heavy calculations or commits were run.

## Checkpoint 2026-11-17 - Static 3D visualization interface localization

- Added 92 RU/EN keys; existing catalog entries and Russian wording are unchanged.
  All seven visualization sidebar sections, upload/path controls and help,
  clipping/corridor controls, color-scale controls and interval placeholders,
  lighting/HiDPI/axis settings, station markers, load/reset/file-axis choices,
  VTK export, PNG controls and profile-selection instructions now have text
  bindings. Descriptive palette labels have RU translations; canonical preset
  values and technical names such as jet, BuRd, nic_Edge, haxby, BgR and logS stay
  literal. Only the visualization palette selector uses the new display labels.
- Extended the existing localization callback; choice bindings now name their
  display property (data or options). Only existing leaf text/choice labels are
  assigned. Layout helpers add addresses without replacing control/container
  children. VTK scene, camera, editor figures and data/model state are untouched.
- Transferred value-min/max placeholder ownership from sync_color_range to a
  presentation callback using color-auto-range and language, as for 2D slices.
  Range calculations, inputs and the three numerical outputs are unchanged.
- Dynamic text remains deferred: vis-file-set-panel (loaded files, metadata and
  warnings), vis-load-status, profile-stations-info, clip-to-core-status,
  profile-selection-status, vtk-status-message, vtk-png-export-status and
  resistivity-interval validation errors. VTK text/axes and the rendered colorbar,
  Plotly text and other tabs are outside this stage.
- Changed: mtvis/layout/main_layout.py, callbacks/{localization_callbacks,
  colorbar_callbacks}.py, locales/{ru,en}.json, tests/test_visualization_i18n.py
  (new), tests/test_localization_callbacks.py, tests/test_color_range_auto.py,
  and this checkpoint.
- Validation: 93 targeted cases passed across two runs (91 initially; two test
  harness issues fixed and rechecked: dictionary-order-sensitive repr comparison
  and ambiguous substring matching of 3D versus slice placeholder Outputs).
  Tests cover RU/EN roundtrips, static-text completeness, technical values,
  state/camera/editor preservation, Output ownership and no numerical consumers.
  Syntax and mtvis encoding checks passed (48 files). One normalized comparison
  against the pre-edit layout confirmed original IDs, structure, styles and
  values; all new IDs are unique. Existing DataTable deprecation warnings only.
- Remaining: manual visual acceptance of longer palette labels, sidebar captions
  and segmented choices at existing sizes. No layout changes were made or browser
  overflow claimed. No browser/MCP, full pytest, heavy computations or commits.

## Checkpoint 2026-11-17 - Plotly pseudosection figure localization

- Pseudosections now record explicit text destinations using the existing
  slice_text_bindings and slice_i18n engine. Translates column headings, period
  and distance titles, rho color-scale annotations, heatmap/station hover text,
  station legend and automatic compass labels. Technical nRMS/component labels,
  formulas, station names and user direction overrides remain literal.
- The build callback applies language State before returning the graph. A sole
  pseudo-section-graph.figure owner patches only bound strings on language or
  container arrivals, correcting late results using the current language. Both
  direct graphs and warning-wrapped graphs are supported. Missing/empty figures
  are no-ops; this build path returns alerts outside Plotly for errors/no data,
  and those messages remain outside the figure-localization scope.
- Geometry, margins, title wrapping, arrays, trace order, scientific computations
  and caches are unchanged. The existing line breaks are retained across locale
  switches; narrow-panel text fit still needs manual visual acceptance.
- Changed: sections_plotting.py, slice_i18n.py, callbacks/{analysis_callbacks,
  localization_callbacks}.py, locales/{ru,en}.json, tests/test_pseudo_i18n.py
  (new), tests/test_localization_callbacks.py and this checkpoint.
- Validation: 118 targeted tests passed, covering both modes, narrow/normal
  widths, RU/EN roundtrip, EN builds, late results, station-patch commutation,
  Plotly state preservation, missing figures and unique Dash Outputs. Syntax
  check and mtvis encoding scan passed (48 files). Two existing DataTable
  deprecation warnings. No browser/MCP, full pytest or heavy computations.
- Remaining: manual visual/async acceptance after application restart. No
  other graph families, VTK, model-build messages or Git state were changed.

## Checkpoint 2026-11-17 - Plotly i18n pilot: model vertical section only

- Build path: analysis create_heatmap_callback -> AppRuntime -> sections_plotting
  create_profile_heatmap_plotly (Regular or canonical FEMTIC raster). Final styling
  now records slice_text_bindings in figure.layout.meta alongside independent
  station_label_bindings. slice_i18n.py translates only bound text destinations.
- Added depth axis, distance/depth/rho hover text (regular and compact transport),
  station legend/hover, rho colorbar and automatic compass text. User direction
  overrides and station names stay verbatim. Four new RU/EN keys; existing keys
  cover distance, resistivity, stations and compass points. No coordinate/style,
  numeric array, trace order, uirevision or scientific algorithm changes.
- A sole figure-property owner in localization_callbacks returns text-only Patch.
  Inputs: language and heatmap container children; live figure is optional State.
  The container owner gets language as State and applies text before sending a
  new graph. Container arrivals retrigger presentation with the current language,
  correcting builds that finish after a language change. No figure Input feeds
  computation; the existing non-range relayout guard remains unchanged.
- Changed: slice_i18n.py (new), sections_plotting.py,
  callbacks/{analysis_callbacks,localization_callbacks}.py, locales/{ru,en}.json,
  tests/test_slice_i18n.py (new), tests/test_localization_callbacks.py, this file.
- Validation: 98 passed in slice i18n, static localization, catalogs, callback text
  dependencies and station-display-name tests. Tests cover RU->EN->RU, EN build,
  late RU result under EN, no graph/no bindings, text-only patch destinations,
  arrays/ranges/visibility/style preservation and commuting station/language
  patches. Plot construction is mocked in callback tests; no heavy calculations.
  Compile, encoding scan and diff check passed. Two DataTable deprecation warnings.
- Manual frontend acceptance remains: Plotly/relayout behavior, appearance and
  async interaction in the browser. No browser/MCP or full pytest; no commits.

## Checkpoint 2026-11-17 - stage 4A follow-up: slice auto placeholders

- Moved the two slice limit placeholder Outputs from create_heatmap_callback to
  a lightweight colorbar callback consuming slice-auto-color-range and ui-language.
  The heatmap still publishes the same automatic range; all return branches were
  shortened by the two removed presentation outputs. No locale input reaches it.
- auto_placeholders now accepts an optional locale (default RU, preserving 3D
  callers), using auto_value and the new sections.auto_limit RU/EN key. Numeric
  formatting remains :g; empty ranges show auto without assigning field values.
- Focused i18n, localization, color-range and text-dependency checks: 84 passed.
  Real Dash POSTs cover RU/EN switching and range updates, sole Output ownership,
  placeholder-only responses and unchanged runtime/layout. Compile and encoding
  scan passed. No browser/MCP, full pytest, commits or pushes.

## Checkpoint 2026-11-17 - i18n stage 4A: slices and pseudosections

- Extended the existing single language callback with explicit text bindings for
  both section tabs: headings, labels, buttons, tooltips, static placeholders,
  legend placement, averaging/misfit modes and apparent-resistivity notation.
  Included the two auto-build captions in main_layout. Added 59 keys per RU/EN
  catalog; existing catalog entries are unchanged. Palette/font names remain
  canonical names. Choice labels change with their technical values preserved.
- Layout edits only add text addresses; the shared clipping-grid helper accepts
  optional from/to captions, leaving other callers unchanged. No tab rebuild,
  new runtime state, scientific callback edit or language dependency was added.
- Deferred dynamic text: slice/pseudo build notes, profile/data hints, errors and
  warnings inside figure containers; slice-fit-note in slice_figure_fit.js;
  depth-export
  status; Plotly titles, axes, legends and generated direction labels.
- Changed: layout/{slice_tab_layout,pseudo_section_tab_layout,main_layout}.py,
  callbacks/localization_callbacks.py, locales/{ru,en}.json,
  tests/{test_localization_callbacks,test_main_layout}.py and this checkpoint.
- Validation: 79 passed in i18n/localization/main-layout/text-dependency tests;
  after adding the EN static-text completeness case, localization alone passed
  all 12 cases. Real Dash POSTs cover RU->EN->RU and user-state preservation;
  translated properties have one owner each and no downstream computational
  Inputs. One normalized HEAD/layout comparison confirmed original IDs, values,
  RU text, structure and styles. Python compile and mtvis encoding scan passed.
- Browser/manual appearance and actual frontend switching remain user acceptance
  items. No full pytest, browser/MCP checks, commits, pushes or history changes.

## Checkpoint 2026-11-17 - i18n stage 3: RU/EN text-only pilot

- Added compact `ui-language` Mantine SegmentedControl in the main TabsList.
  Technical values are ru/en, default ru, persistence=True, persistence_type=local.
  Built-in Dash persistence restores the saved value before initial callbacks;
  no bootstrap Store/callback can overwrite it. Current mounted tabs retain their
  own selection; a new page takes the last browser-profile preference. No language
  global, data-store change, reload or synchronization cycle.
- `callbacks/localization_callbacks.py` owns 11 text outputs: seven tab captions,
  reset and clear-data buttons, slice max-depth and hide-air labels. Tab captions
  have small addressable spans; tab values and existing component IDs stay fixed.
  Unknown/inactive locales resolve to RU for presentation. Added nine semantic
  keys to RU/EN; original 48 keys remain hash-checked unchanged. zh-CN stays empty.
  No operation-status localization in this pilot: existing owners stay untouched.
- Tests: 78 passed across localization, i18n, main layout and stage-2 dependency
  checks. Real Dash POSTs cover repeated switching, invalid locales, independent
  clients, loaded data and version preservation, immutable global labels and
  forbidden numerical calls. No pilot text output is an Input to another callback.
- Browser on isolated test server :8067: clean profile defaults RU; RU->EN->RU
  on 2D sections retains active tab and depth 12.3; one language POST only;
  new page restores EN; existing tab stays EN when another switches to RU;
  independent browser context defaults RU; no console errors. Header fits at
  1216 px viewport. Browser test used no loaded model; loaded-state checks are
  automated. Compile, encoding scan and diff check passed.
- Future work: extend explicit text bindings per owner; Plotly text Patch must
  reuse numeric arrays and preserve uirevision/state. Do not add locale to geometry
  caches or rebuild VTK. Full suite not repeated; three baseline failures from
  stage 2 remain outside scope. Full localization is not started.

## Checkpoint 2026-11-17 - i18n stage 2: display text is no longer a data event

- Removed `profile-stations-info.children` Input and its unused argument from
  `update_observed_curve_page_max`, `create_obs_curves_section_callback`,
  `refresh_observed_station_options` and `update_visualization`. No new signals.
  All four already consume `loaded-data-version.data`; caption writers (three
  load slots and clear) publish that version in the same response. Slot stamps
  cover replacements even with unchanged station counts; generation covers clear.
- Profile events still use `active-profile-store` / `profile-build-request`;
  station-name patches use `station-labels-version`. Curve selectors/pages use
  the loaded datasets, not the drawn profile. Numerical bodies, Outputs,
  initialization, no_update/PreventUpdate, runtime reset and i18n catalogs are
  unchanged. AST comparison against HEAD confirmed only the redundant Input,
  argument and del entries were removed from the two production modules.
- Added `tests/test_callback_text_dependencies.py` (8 passing cases): actual
  /_dash-dependencies, caption writers, absence of caption consumers, real Dash
  POSTs for data replacement/clear, page/options, curves, VTK data/profile/settings
  triggers, lazy curves, label-only no_update and palette PreventUpdate. Updated
  two positional calls in `test_station_display_names.py` for the shorter signature.
- Other presentation Inputs: observed-curves children only toggle PNG visibility;
  VTK children drive clientside styling/rendering; relayoutData/clickData carry
  user interactions. Future programmatic relayout during localization needs
  separate acceptance checks; no additional direct text-to-computation signal found.
- Full pytest: 1018 passed, 1 skipped, 3 failed. All three failures reproduced
  with original HEAD callbacks substituted in memory (working files untouched):
  projected/geographic Regular FEMTIC parity hashes in test_branch_origin_ownership,
  plus extra `res` directory in tmp/diagnostics/.../test_static_packages.py.
  Compile, encoding scan and diff check passed. No browser verification.
- Next: explicitly authorized localization stage; do not route future language
  changes through data/profile versions or replace the full layout/VTK scene.

## Checkpoint 2026-11-17 - i18n stage 1: infrastructure only

- Extracted the original 48 RU/EN keys from `app.py` to UTF-8
  `mtvis/locales/ru.json` and `en.json`, preserving every value and list shape.
  `zh-CN.json` is empty and inactive.
- `mtvis/i18n.py` loads immutable catalogs once. Explicit-locale APIs:
  `translate`, `get_labels`, `is_valid_locale`, `resolve_locale`, `plural_form`;
  `load_catalog` rejects duplicate JSON keys, and `validate_catalogs` strictly
  checks RU/EN completeness, message shapes, placeholders and format specs.
  Runtime RU fallback does not bypass the release check. JSON edits need restart.
- `app.py` obtains detached compatibility dictionaries; `LABELS = STRINGS["ru"]`
  and the AppRuntime/sections_plotting label path stay unchanged. No language UI,
  stores, callback changes, scientific changes, or dependencies were added.
- Validation: `tests/test_i18n.py`, `test_main_layout.py`, `test_app_runtime.py`:
  64 passed (10 existing Dash DataTable deprecation warnings); encoding scan clean.
  Legacy values are locked by pre-extraction canonical SHA256 hashes in tests.
- Next: stage 2 removes computation triggers based on display text, especially
  `profile-stations-info.children`, before any language selector is activated.
  Browser checks and heavy numerical runs were not performed.

## Checkpoint 2026-11-15 - 3D resistivity intervals («тела» по ρ)

- The single «Скрывать ячейки с ρ ≥» field is replaced in «Цвет» by up to 5
  rows «☐ от – до» (`rho-interval-{i}-enabled/min/max`, `RHO_INTERVAL_COUNT` in
  `main_layout.py`). Ticking the last row reveals the next; empty bounds are open,
  intervals are [от, до), min ≥ max shows «до ≤ от» under «до» and skips the row.
  A cleared field arrives as "" and counts as empty. No defaults.
- The store is written only when the active intervals change, so typing in an
  unticked row does not re-render the scene or refit the camera.
- `update_resistivity_intervals` writes `rho-intervals-store` (the only render
  input; also a camera-refit trigger). `vtk_render._filter_resistivity_intervals_for_visualization`
  blanks cells outside the union; an open top stops at `AIR_RESISTIVITY_MIN`.
  `_filter_resistivity_ceiling_for_visualization` (FEMTIC air) now delegates to it.
- If no cell matches, the whole model is shown with a status warning (an empty
  scene would drop the fixed dash_vtk slots). The matplotlib colorbar fades hidden
  ranges (`_hidden_color_spans`, white `axhspan`), so screenshot export shows them.
- Settings reset lists the 15 row IDs (literal 5 there: layout imports that module).
- Validation: focused vtk_render / visualization callbacks / settings reset tests
  (83 passed), colorbar overlay position checked, encoding scan clean. Not run:
  browser check of the rows and the 3D view.

## Checkpoint 2026-10-23 - Automatic FEMTIC station display names

- `StationNames` in `femtic_station_metadata.py` resolves validated `site_name`
  through original typed records and observed/calculated XY pairs. Raw names,
  IDs, matching, numerical exports and the EDI preparation label system stay intact.
- Runtime owns a label revision; existing callbacks patch figure text and HTML
  captions without invoking plot calculations. Selection uses original identity;
  nRMS categories and profile vertices keep their internal keys.
- The compact tags upload is shared by both load methods and visible only for
  FEMTIC observations. Its label is `Имена пунктов МТЗ`.
- Validation: 288 focused tests passed; encoding scan and diff check passed.
  Real SUNG: 36 records / 18 points, no CSV issues; MT104/VTF204 labels verified,
  repeated uploads leave data/versions unchanged, no VTK calls, source hashes intact.
- Remaining: manual browser acceptance for CSV refresh, zoom/legend/selection
  retention, profile clicks and button visibility. No source switch or name editor.

## Checkpoint 2026-10-12 - Surfer ASCII GRD and shared NoData reconstruction

- `io_parsers.read_topography_xyz_content` detects Surfer ASCII `DSAA` by
  content, validates its header/value count and reads arrays without XYZ text
  expansion. Binary Surfer and other GRD variants report an explicit error.
- Incomplete regular XYZ/ASC/GRD grids retain native missing heights as JSON
  nulls in shared source `z_grid`. Import computes `filled_z_grid` once using
  eight original nearest neighbours, IDW power 2, without a search-radius cutoff.
  Geographic distances are great-circle distances; projected inputs use metres.
- `process_topography_source` copies the cached complete native grid before
  unchanged branch-specific decimation/projection. Original finite heights,
  source provenance, model interpolation and external padding policies remain
  intact. Complete inputs bypass reconstruction and retain legacy metadata/hashes.
- Existing upload accepts `.grd`; existing status/statistics report the filled
  count/fraction and maximum nearest-source distance. No new settings or map
  overlay. Main files: `io_parsers.py`, `model_building_callbacks.py`,
  `main_layout.py`; focused tests include `test_topography_grd.py`.
- Validation: focused parser/source ownership/relief/layout checks passed,
  including exact pre-D1 projected/geographic hashes, complete FEMTIC XYZ/padding
  parameters, compilation and text
  encoding checks passed. Real Shillong GRD: 149661 missing nodes filled in
  17.82 s; all 1588008 original heights preserved exactly; nearest distance up
  to 156.13 km. Derived grids at decimation 1 and 3 are finite.
- Not run: browser checks, makeDHexaMesh or inversion. Large unsupported regions
  have estimated terrain; existing FEMTIC negative-elevation restriction remains.

## Checkpoint 2026-10-12 - 2D slice size limits with a warning; pixel colorbar; zoom keeps clicks

- Branch `vis-upload-buttons`, uncommitted, on top of d1762af. Behaviour and texts
  agreed with the user.
- Blank graph cause: at «Растяжение по вертикали» 0.1 the plot shrank to 60 px; the
  colorbar (fraction 0.6 = 36 px) was shorter than its pads + title, Plotly 3.4.0
  threw "Something went wrong with axis scaling"; it draws the colorbar with the
  previous plot size, so every later figure threw too.
- Fix: colorbar `lenmode="pixels"` (`sections_plotting.py`, first draw 60 % of
  500 px); `assets/slice_figure_fit.js` sets it to «Длина шкалы, %» of the section
  side, kept in 80-600 px (no warning, help text says so). The earlier workaround
  (minPlotSize, refit after page errors) is removed.
- Section >= 80 px on each side: a too flat / narrow section is drawn with another
  stretch (`xaxis.scaleratio` relayout), orange note `slice-fit-note` under the
  build button: «Разрез слишком плоский|узкий: нарисован с растяжением по вертикали
  X вместо Y (высота|ширина разреза — не меньше 80 px).» With an empty height the
  section always fits the panel; a set «Высота разреза» is always kept (field min
  50 -> 80). `meta.sliceFit` now has `stretch` and `colorbarLength`.
- Short bar: labels thinned in the browser (first, last, those one label apart);
  vertical bar: legend lifted above the section top when the centred bar would
  reach it. Refits: up to 10, stop on a repeated target (from narrow to flat Plotly
  squeezes the plot to 64 px and each refit gains ~16 px).
- Accepted / residual: scale on top + 80 px section -> legend and bar overlap in
  the header (user: leave); set height + small stretch -> wide figure (user: leave);
  Plotly ignores 1 px autosize changes -> plot can stay 1 px short (few px gap at
  very flat stretch); older x-tick oscillation (stretch 1, short deep profile:
  frame ~50 px taller than the section); font 36 + stretch 30 may stop early.
- Profile: a map zoom / pan (relayout without shapes) no longer rewrites the store
  (PreventUpdate): its answer carried the request's points and dropped station clicks
  made meanwhile (seen: zoom + 3 fast clicks -> 2). Also no 3D re-render on zoom.
- Browser (port 8061, SUNG, profile 1.2 km, 1280x720): 0.1 + depth 1 -> section
  507x79, drawn 0.16, note; bar 10 % / 100 % / font 36 -> no errors, labels apart;
  stretch 30 / 100 -> 80 px wide, drawn 1.3; height 200 + stretch 5 -> 80x200,
  drawn 0.49; height 1000 + bar 100 % -> 600 px; scale on top, empty stretch,
  cleared profile (note hidden) ok; 0 page errors. Zoom + 3 fast clicks -> 3
  vertices (earlier run). Tests `test_map_zoom_keeps_profile_store`, updated
  `test_sections_plotting.py` (pixel bar, meta).
- Harness: with the Browser pane hidden, patch `requestAnimationFrame` to a timer
  in the page and emit `plotly_click` on the map to add stations.
- Final browser check before merge (all checklist items pass). Known, left by the user:
  real station clicks < ~0.12 s apart still lose vertices (the clientside callback reads
  `clickData` when it runs; two clicks before it runs merge into one); vtk.js
  `getViewMatrix` console errors after «Очистить данные» + a new load (the empty scene
  unmounts the slots; sending `_scene_slots` placeholders instead was tried and is worse:
  `mapScalars` errors from the reused surface PolyData); depth ticks overlap on an
  80 px section (`nticks=10`); font 36 + flat section -> 7 px colour bar.

## Checkpoint 2026-10-11 - Fast station clicks keep every vertex; module logger

- Branch `vis-upload-buttons`, uncommitted, on top of the stage 6 changes.
- Cause: each click POSTed `update_active_profile_store` with the store as State; the
  Dash 4.0.0 renderer drops a pending request of the same callback when it is
  triggered again (`eDuplicates` in `dash_renderer`), so with clicks faster than the
  server answered only the first and last vertex were kept.
- Fix (`visualization_callbacks.py`): a clientside callback appends the clicked station
  to `active-profile-store` (allow_duplicate output; the server callback stays the
  one plain writer for undo / clear / corridor / drawn line). It keeps the store's
  corridor width, `"edit": "click"`, and ignores a repeated click on the last vertex
  (no store write). Residual, older: a server answer (undo / width / zoom) still in
  flight carries the old points and can drop a click made meanwhile.
- `logger = logging.getLogger(__name__)` at module level (pyflakes: undefined name in
  `_bounds_for_cell_clip`).
- Tests: `test_station_clicks_append_in_browser`,
  `test_profile_undo_marks_click_pause_and_drawn_line_does_not`.
- Browser (port 8061, SUNG by path): 4 clicks at 300 ms -> 4 vertices; 6 more at
  100 ms + a repeat -> 10; undo -> 9; width 3 -> click keeps 3; clear -> empty; 2D
  rebuilt after the pause; no console or server errors.

## Checkpoint 2026-10-11 - Data loading stage 6: auto-build of 2D slice and pseudosections

- Branch `vis-upload-buttons`, uncommitted, on top of 7fddcf9. Texts and interaction
  agreed with the user; details in the spec, "Stage 6 as implemented".
- Choices: builds run at once even when the tab is hidden; short hint «Нарисуйте профиль
  на вкладке «Визуализация»»; note under the «Построить …» button; switching a tick on
  rebuilds a stale figure; overlapping-load status notes are kept (`LoadStatusBatch`).
- Files: `analysis_callbacks.py` (`auto_build_action`, 2D / pseudo callbacks, profile
  request + pseudo request clientside, lazy curves), `visualization_callbacks.py`
  (`"edit": "click"` in the profile store, `LoadStatusBatch`), `main_layout.py` (ticks,
  `profile-build-request`, `observed-curves-outdated`), `slice_tab_layout.py` /
  `pseudo_section_tab_layout.py` (notes, build-state stores).
- Tests: new `tests/test_auto_build.py` (decision table); `test_visualization_loading.py`
  (status note of an overlapping load, batch, click marker).
- Browser check (user's request; port 8061, ModEM SUNG by path from
  `mtvis3d_12.06.26/temp/SUNG_test_data`, viewport emulated 1280x720): hint in both tabs
  without a profile; drawn line -> one background 2D build; station clicks -> build after
  the pause; map zoom -> nothing (bug found and fixed: the dedupe key compared point
  dicts whose key order differs between click and relayout writes; now values only);
  tick off -> figure kept + note, tick on -> rebuild; pseudo button size = panel
  (861x654) and a background build on a fresh page (estimate) gave the same size; mod
  reload -> 2D + pseudo rebuilt, hidden curves only marked outdated, one 3D render;
  curves build on opening, reopen = empty response; clear profile -> hint; button without
  profile -> automatic profile, kept on a setting change; «Очистить данные» -> both
  cleared, button -> «Загрузите model/obs данные». No app console or server errors.
- Test-harness pitfall: while the Browser pane is hidden the page does not paint, so
  requestAnimationFrame / ResizeObserver / Plotly sizing stall (a background 2D figure
  looked stuck at 700x450). Emulate a viewport (resize_window) and take a screenshot to
  let frames run; then the existing `slice_figure_fit.js` fits it (no JS change needed).
- Seen, not fixed (older behaviour): station clicks faster than ~0.3 s lose vertices
  (the renderer drops the pending request of the same callback); with a busy server
  (3D re-render per click) clicks ~0.9 s apart can give one extra 2D build.
- Next: commit when the user asks.

## Checkpoint 2026-10-11 - One-click app reset; full browser test of stages 4-5

- Branch `vis-upload-buttons`, uncommitted. «Сбросить данные и настройки» resets on one
  click: `reset_application` listens to `app-reset-button.n_clicks`; the clientside
  two-click callback, store `app-reset-request` and `APP_RESET_CONFIRM_LABEL` removed.
  Test `test_reset_application_clears_and_reloads` triggers the button.
- Validation: full suite 789 passed + 1 known failure (dhexa relief); encoding scan clean.
- Browser (port 8061, SUNG + Shillong ver2 by path): load options, L1 overlap, file
  panel + red warnings, resets (nothing / limits / all, group A kept for same size),
  3D auto limits, invalid pair, typed limits across loads, one render per load, camera
  refit (desktop width), «Очистить данные», profile rules, 2D / pseudo / curves / nRMS,
  one-click reset: all passed.
- Observations (not fixed): a status note from one slot is overwritten by a later
  slot's response in overlapping loads; interim 3D renders during overlapping loads (or
  right after page start) can use the previous colour range for a moment, because the
  server state already holds the new model; one double parse of Shillong seen once,
  not reproduced; vtk.js `getViewMatrix` console errors in `resetCamera` seen once, not
  reproduced; a narrow 3D area crops the model sides (vtk.js fits vertically); hidden
  km clip fields keep showing old text after a ModEM load (store values are None).
- Next: user decides on commit; stage 6 (auto-build) after that.

## Checkpoint 2026-10-11 - Stage 5 follow-ups: one 3D render per load, group B reset to ""

- Branch `vis-upload-buttons`, still uncommitted (on top of the stage 5 changes).
- Double 3D render, cause: the Dash 4.0.0 renderer names an `allow_duplicate` output
  `prop@hash`, so a callback with that prop as an input does not wait for the writer
  (`getReadyCallbacks`). Load -> `sync_clip_km_block` (km clip fields, on every grid
  size change) and load -> `reset_settings_to_defaults` -> `sync_color_range` reached
  `update_visualization` after it had already run.
- Fix: plain outputs in `sync_clip_km_block` (km fields) and in the reset callback
  except `SHARED_OUTPUT_IDS` (5 ids that other callbacks also write). Load-slot
  outputs keep `allow_duplicate` (L1 unchanged). Rule: a prop may have one plain
  writer; tests `test_each_output_has_at_most_one_plain_writer`,
  `test_reset_outputs_are_plain_unless_shared`.
- Group B: `_reset_value(prop, default)` sends "" for every `value` field with a None
  default (11 group B ids + limits). Consumers already took "" as empty, except the
  profile station cut tolerance in `update_visualization` (now `not in (None, "")`).
- Browser (port 8061, render count from the server log). Before: SUNG 2, Shillong 2,
  SUNG + reset limits 2 (first with the old typed limits). Same-size reload 1.
  After: 1 in every case (also "all settings" + size change, clip to core).
  Camera refit works. The 11 fields show empty after «Все настройки». No errors.
- Validation: full suite 789 passed, 1 known failure (dhexa relief); encoding scan clean.
- Next: user's manual check, commit when asked, then stage 6.

## Checkpoint 2026-10-11 - Data loading stage 5: 3D colour limits empty = auto

- Branch `vis-upload-buttons` (uncommitted, on top of ee18151). Interaction and texts
  agreed with the user (placeholders «авто» / «авто: 3»; no other new text). Details in
  the spec, "Stage 5 as implemented".
- `value-min` / `value-max`: start empty; new store `color-auto-range` (model's rounded
  range) from the load callback (every model) and «Очистить данные» (None).
  `colorbar_callbacks.sync_color_range` = fields + store -> hidden slider (effective
  range) + placeholders; helpers `effective_color_range`, `auto_placeholders`. Typed
  values are no longer rounded or rewritten. Invalid pair keeps the last range.
- `LIMIT_SETTING_IDS` + `value-min`, `value-max`. Stage-4 stopgap removed (load
  callback 24 outputs).
- Tests: new `tests/test_color_range_auto.py`; `test_visualization_loading.py` and
  `test_settings_reset.py` updated.
- User report «остается, но не срабатывает» -> checked in the built-in browser (server
  on port 8061, `.claude/launch.json` config `mtvis-stage5`, loads by path, typing via
  input events): typed limits survive ver2 -> SUNG -> ver1 and the 3D log shows the
  right range. Real bug: a NumberInput set to None by a callback keeps its old text
  (reset to auto looked like a kept value). Fix: the reset sends "" to limit fields.
  Rechecked: «Пределы шкал» empties both fields visibly, 3D uses the auto range.
- Open (fixed in the checkpoint above): group B fields with empty defaults reset to
  None; double 3D render per load.
- Next: user's manual browser check, then stage 6.

## Checkpoint 2026-10-11 - Data loading stage 4: load options, settings groups, clear/reset

- Branch `vis-upload-buttons` (uncommitted, on top of e2525d0). Texts agreed with the
  user; top-right button named «Сбросить данные и настройки» (user's choice). Details
  in the spec, "Stage 4 as implemented".
- Runtime: `commit_loaded_slots(..., remove_data=)` -> `CommitResult`;
  `grid_size_version`. Layout: `vis-load-remove-data`, `vis-load-reset-settings`,
  stores `loaded-grid-size-version`, `settings-reset-request`, `app-reset-request`,
  button `app-reset-button`, «Очистить данные». New module
  `mtvis/callbacks/settings_reset_callbacks.py` (registered in `app.py`).
- Load callback: 27 outputs (lost the group B outputs; + grid size store, profile,
  log upload, reset request). Profile removal moved from `update_active_profile_store`
  to the load / clear callbacks. 3D profile cut needs a drawn profile.
- Tests: `tests/test_visualization_loading.py` (removal by size / never / always,
  timing rule, profile kept/removed, log, group A outputs, camera refit, station
  selection by name, reset request, clear, reset, profile cut),
  `tests/test_settings_reset.py` (defaults from the built layout, scopes).
- Browser (user's report + check in the built-in browser): after a removal the same
  data file could not be uploaded again (Dash calls back only when upload `contents`
  change). Fix: the load callback empties the used upload (30 outputs now). Checked in
  the browser on a second server: same files load after removal and after «Очистить
  данные»; two-click reset reverts after 3 s and reloads on the second click;
  «Все настройки» resets; no console or server errors. Files were fed by synthetic
  drag-and-drop on the inner drop zone, models by path.
- L1 bug (user, Shillong ver1: model upload, obs + 25 CSVs during parse -> only the
  colour bar): the renderer dropped the model response of the shared load callback.
  Fix: one load callback per slot (`slot_inputs` loop, all outputs allow_duplicate).
  Checked in the browser on a second server: model, obs, mod all applied, camera refit,
  km clip and colour range set; same-file re-upload still works. Load options moved to
  the top of «Дополнительно» (radio group + segmented control, user's request).
  Full suite 779 passed, 1 known failure (DHexa relief).
- Next: user's manual acceptance, then stage 5 (3D colour range auto state).

## Checkpoint 2026-10-11 - Data loading stage 3: file-set panel and red warnings

- Branch `vis-upload-buttons` (uncommitted). New `mtvis/loaded_file_set.py`: panel
  rows («Модель» / «Наблюденные данные» / «Модельные данные»: name, folder for path
  loads, what was read, size, «оси: X — ...», file modification date) and red
  warnings (data from a model of another size, stations outside the model XY,
  station pairs by XY, periods, FEMTIC CSV sites without coordinates, X direction,
  `iterN` / `NLCG_NNN` numbers). Texts and rules agreed with the user; details in the
  spec, "Stage 3 as implemented".
- `vis-file-set-panel` replaces the four `model-*-info` outputs of the load
  callback (29 outputs now); `vis-load-status` shows only errors/notes. New States:
  upload `last_modified`. `AppRuntime`: `slot_file_info`, grid signatures,
  `data_from_other_grid` (in `get_runtime_state`). `_format_model_dims_info` and its
  test removed; `build_app_layout` lost `loaded_grid_name`, `cache_dataset`,
  `error_message`.
- Tests: `tests/test_loaded_file_set.py` (same size, grid ownership incl. timing
  rule, every warning, Russian plurals, panel rows, upload size), load probe checks
  the panel. Full suite 759 passed, 1 known failure (DHexa relief). Probe on real
  files: Shillong vtk + observe.dat + CSVs - no warnings; ModEM SUNG model with
  Shillong data kept - «... остались от модели другого размера» + 26/119 outside.
- Manual browser check by the user (2026-10-11): all OK, including L1 (Sung tetra
  model upload, observe.dat uploaded while it parses: panel and 3D show both). The
  feared drop of the older load response (`eDuplicates`) did not show up. Next:
  stage 4.

## Checkpoint 2026-10-06 - Data loading stage 2: version store, clip-km id, FEMTIC coordinates

- Branch `vis-upload-buttons` (uncommitted). `dcc.Store("loaded-data-version")`
  `{generation, grid, obs, mod}` written by the load and clear callbacks
  (values from `get_runtime_state()["data_version"]`). Every callback that
  listened to `vis-load-status.children` / `model-file-info.children` now
  listens to the store (`_VTK_CAMERA_REFIT_TRIGGER_PROPS` too, so obs-only
  loads still refit the camera - stage 4 changes that). Pseudosections and
  NLCG log: store Input, `no_update` when it is the only trigger
  (`_triggered_only_by_data_version`).
- `clip-km-dataset-id` = `[generation, grid]` instead of `id()`.
- S6: `with_coordinates_by_name` (new dataset, NaN for unmatched sites)
  replaces the in-place `merge_coordinates_by_name`; applied at every obs/mod
  commit in `AppRuntime.commit_loaded_slots`. Probe on Shillong (observe.dat
  with half the sites + result CSVs): nRMS and curves build, pseudosections
  give the existing «Не удалось сопоставить по координатам ... (60)» error.
- Tests: `test_visualization_loading.py` (+ version counters, CSV
  coordinates after an obs swap, version in the load response),
  `test_femtic_csv_loader.py`, `test_rho_z_export.py` (one input fewer).
  Full suite 750 passed, 1 known failure (DHexa relief).
- Not checked in the live browser. Next: stage 3 (file-set panel, red
  warnings).

## Checkpoint 2026-10-06 - Data loading stage 1: safe commit (no visible change)

- Branch `vis-upload-buttons` (uncommitted). `AppRuntime`: `_state_lock`,
  `generation` (incremented by `clear_loaded_state`), `begin_load()` ->
  `LoadTicket`, `commit_loaded_slots()` writes only the loaded slots and
  skips results of loads started before a clear or before a newer load of the
  same slot; FEMTIC CSV coordinate merge and grid meta refresh happen at
  commit. `get_runtime_state` / `get_visualization_meta` read under the lock.
  `set_runtime_state` and `inversion_proc` removed (also
  `inversion_analysis_cls` / `refresh_visualization_cache_state` parameters
  of `register_visualization_callbacks`).
- `load_visualization_inputs_callback` parses into `loaded_slots`, commits;
  a fully discarded load -> PreventUpdate; grid-reset outputs only when the
  grid slot was committed.
- Tests: `tests/test_visualization_loading.py` (runtime commit rules + Flask
  test-client probe: obs uploaded while the grid parses survives; grid load
  started before a clear is discarded). Full suite: 748 passed, 1 known
  failure (DHexa relief). Run pytest with `--basetemp` in a writable folder
  (default `pytest-of-Nemo` temp is access-denied here).
- Not checked in the live browser. Next: stage 2 (version store, clip-km id,
  FEMTIC coordinates S6).

## Checkpoint 2026-10-05 - Data loading / project switching: design agreed

- Analysis only, no code changed. Agreed design and stage plan in
  `docs/ai/FEATURE_SPEC_DATA_LOADING.md` (load options, settings groups,
  empty = auto colour limits, red warnings, profile rules, auto-build ticks,
  «Очистить данные» / «Сбросить приложение», safety rules S1-S7).
- Confirmed in-process: overlapping loads lose a slot (lost update); a new
  grid keeps the previous project's obs/mod data.
- Next: stage 1 (safe commit, generation number, slot counters, remove
  `inversion_proc`), no visible change.

## Checkpoint 2026-10-05 - Pseudosections tab: pixel layout, new settings

- Branch `vis-upload-buttons` (uncommitted). Tab layout moved to
  `mtvis/layout/pseudo_section_tab_layout.py` (passed into `build_app_layout`
  as `pseudo_section_tab_layout`, like «2D срезы»): left figure panel
  `pseudo-tab-container-left` and right 500 px settings panel scroll separately.
- `create_multiple_pseudo_sections_plotly` lays the figure out in px from the
  font size (`f` labels, `h` titles): row labels, period title (annotation,
  one per row or one shared if the panel is too low), y tick labels only in
  column 1, x tick labels/title only in the bottom row, gaps 0.75 f, ρ/φ
  colorbars (rows 1-2 / 3-4) right of the model column, residual colorbars on
  the right, rotated colorbar titles (centre-anchored: edge anchors of rotated
  annotations drift ~10 px), legend in one line at the bottom. Explicit
  `width/height`, `autoexpand=False`. Panel width None = fill
  `container_width` (clientside callback stores the panel width at the click in
  `pseudo-section-request`; the server callback listens to that store, not to
  the button). Auto ρ range rounded outward (`_rounded_section_color_range`),
  ticks via `_nice_resistivity_colorbar_ticks` / `_nice_linear_ticks`.
- Success returns an empty status (no alert); station-matching warnings still
  show as a yellow alert above the figure.
- UI: «Невязка» SegmentedControl `pseudo-misfit-mode` (`residual`/`rms`)
  replaces `rms-checkbox`; nRMS settings and the residual colour ranges are
  hidden per mode; colour ranges in «от/до» grids (`_clip_bounds_grid`);
  «Оформление»: `pseudo-font-family`, `pseudo-font-size` (16),
  `pseudo-title-font-size` (20), `pseudo-panel-width` (empty = по окну),
  `pseudo-panel-height` (150). New labels `rho_diff`/`phase_diff` in STRINGS.
- Verified: kaleido renders on ModEM SUNG (fit 930 px, RMS mode, 500x220 @20/26,
  150x80 @12/14 Times); focused + full tests (1 unrelated failure in
  test_model_building_helpers DHexa relief). Not checked in the live app
  (clientside width, panel scroll).
- Not changed: residual colour ranges are min..max of the data (white not
  necessarily at 0).
- Follow-up (same day): colorbar titles are now horizontal above the bars
  (title top = upper panel top, bar end = lower panel bottom; zone width =
  max(bar + tick labels, title)); text widths per character (digits 0.56 em).
  Panel sizes replaced by figure sizes `pseudo-figure-width/height` (empty =
  panel size at the click; the request store carries width and height).
  «Невязка» is a RadioGroup, default `rms` («Графики nRMS» first, then
  «Псевдоразрезы невязок»); `type-rms-checkbox` -> SegmentedControl
  `pseudo-rms-averaging` (`rms`/`mean`, «Усреднение по периодам»). Palettes:
  `pseudo-{rho,phase,residual}-colorscale` + `-invert` (defaults in
  `PSEUDO_COLORSCALE_DEFAULTS` reproduce the old look; Δφ uses the residual
  palette reversed). Settings panel 380 px. Warnings alert is below the figure.

## Checkpoint 2026-10-04 - Page load "Updating..." 12 s -> 7.7 s

- Measured in headless Chrome (choreographer, CDP), no model, until the tab
  title stops being "Updating...": HEAD 12.1-12.7 s, before 00b2381 (14df745)
  6.6-6.8 s, now 7.5-7.9 s.
- Cause (regression, ~5-6.5 s): the native-axes/HiDPI clientside callback
  (`vtk-native-axes-styled`) polled 50 x 100 ms for `vtk-model-surface`;
  without a model the scene is `[]`, so it always waited out the 5 s (longer
  while the page is busy). Fix: it returns no_update at once when the new
  `children` tree has no component with that id; otherwise unchanged.
- Not causes: server callbacks (63 requests, 4-25 ms each); Iconify / Carto
  basemap fetches (blocking them changes nothing); `slice_figure_fit.js`
  (not in the profile); axes default `native`.
- Remaining ~5.5 s "Updating..." is the initial callback cascade (~8
  dependent waves); CPU is mostly dash_renderer (~4.6 s self time) + react /
  dmc / plotly rendering. It was ~5 s on 2026-09-16 too; +0.5-1 s since then
  from 5 more initial callbacks and a bigger layout (93 vs 84 callbacks).
- Found while checking: vtk.js objects are frozen (`Object.isFrozen(cubeAxes)`),
  so the tick-thinning wrappers and `__mtvisTickThinning` in that callback are
  never installed; line colour, HiDPI and font scaling do work. Not fixed.

## Checkpoint 2026-10-04 - 2D section figure fits the section

- Branch `vis-upload-buttons` (uncommitted). Cause of the empty space: the
  figure was panel-sized; equal scale (`scaleanchor`, `constrain="domain"`)
  only shrank the plot domain, while colorbar/legend stayed in paper fractions.
- `mtvis/assets/slice_figure_fit.js`: after each draw (`plotly_afterplot`) and
  on panel resize it reads `_fullLayout` (margins `_size`, axis ranges,
  `scaleratio`) and sets the `#profile-heatmap-graph` box to section + margins,
  as large as fits `#slice-tab-container-left` (object-fit: contain), or with
  the section (plot area) height `layout.meta.sliceFit.plotHeight` from
  «Высота разреза, px» (`slice-section-height`): same depth + V:H + height =
  same km scale and fonts for profiles of any length (for merged figures).
  Stretch mode (no scaleanchor) fills the panel width. Max 4 refits per 1.5 s (automargin). Modebar PNG (width/
  height null) takes the fitted size, so it is tight.
- UI: «Вертикальное преувеличение» (`slice-vertical-exaggeration`, default 1,
  empty = stretch over the panel, help icon) replaces the «Равный масштаб
  осей» checkbox; `xaxis.scaleratio = 1/V`. «Длина шкалы, %»
  (`slice-colorbar-length`, default 60) = fraction of the plot height (right)
  or width (top). Right layout: legend and colorbar at x=1 shifted in px
  (`_SLICE_SIDE_GAP_PX`, legend `indentation`, colorbar `xpad`) so the bar is
  centred under the legend symbol (20 px from the legend's left edge).
- Frame: y axis lines are off; `_add_section_frame` draws the side lines only
  up to the ground at the section ends (2D section) or the station line
  (pseudosections). Full-height lines rose through air/marker strip and
  looked like long ticks at the top corners.
- Callback: `dcc.Store profile-heatmap-viewport` keeps the last relayoutData
  with axis ranges; relayoutData without ranges (`{"autosize": true}` from
  resizes) returns no_update only when it is the sole trigger (checks
  `ctx.triggered_prop_ids`, not `triggered_id`): Dash can batch it with a
  profile change, which must still redraw.
- `AppRuntime.create_profile_heatmap_plotly` lists the arguments explicitly:
  new section options must be added there too.
- Verified: focused tests; Flask test client (autosize -> no update); the JS
  run with plotly.js in headless Chrome on Shillong (V=1/5/20, top/right,
  width 1000, stretch): domains ~[0,1]. Not checked in the live Dash app.
- Known limit: a very flat section at V=1 gives a short plot, so a vertical
  colorbar is short too; use V>1 or «Сверху».
- Follow-up: legend `bgcolor` transparent (its white box, starting at the
  plot edge, covered the last station and the frame once fitted). Direction
  labels (Ю/С etc.) now sit outside the top corners (`xanchor` right/left,
  `_SLICE_END_LABEL_GAP_PX`); the right margin is widened for the right label
  since annotations do not drive automargin. Checked with kaleido only.
- «Минимум, Ом·м» / «Максимум, Ом·м» (`slice-value-min/max`) are empty by
  default = from the section: `create_profile_heatmap_plotly` builds with no
  fixed range when a bound is None, rounds the data range outward to one
  significant digit (`_rounded_section_color_range`: 3.7..2345 -> 3..3000),
  fills only the empty bound(s), writes `layout.meta["autoColorRange"]`. The
  callback shows it as the placeholders («авто: 3») and keeps it in
  `slice-auto-color-range`; a zoomed redraw (rasterized over the visible part
  only) reuses that stored range, so colours do not shift with the zoom.
  Not checked end-to-end with a loaded model in the live app.

## Checkpoint 2026-09-29 - 3D axes display modes

- Branch `vtk-axes-modes`. Visualization tab: radio `vtk-axes-mode`
  "Режим отображения осей" replaces "Показать оси координат": `legacy`
  "Фиксированный", `facing` "Гибкий" (default), `native` "VTK", `off`
  "Отключить оси". Each mode shows only its own settings block
  (`vtk-{legacy,native,facing}-axis-settings`, the latter two open).
- `legacy`: unchanged mirrored-east scene and `create_publication_axes_system`;
  its sizes are model km (labels say "км", not px).
- `facing`, `native`, `off` render the scene as X=north, Y=east, Z=depth
  (right-handed with Z down, so no east mirroring): surface points and station
  markers swap east/north; `vtk_render.compute_start_camera(...,
  north_east_down=True)` gives the same world start view. Payload carries
  `north_east_down`; changing the mode refits the camera.
- Why the built-in axes were off before: they print raw scene coordinates,
  which were mirrored in east.
- `facing`: `create_camera_facing_axes` — text in the plane facing the start
  camera, labels on box outline edges, sizes in % of the box diagonal
  (defaults 1.6/1.6/1.0/0.8), auto tick steps grown until labels fit, manual
  steps in km, overlapping corner labels skipped. Grid on all walls except the
  top ("Линии сетки"), full frame optional ("Передние рёбра рамки").
- `native`: `showCubeAxes`/`cubeAxesStyle` on the surface representation
  (`id=vtk-model-surface`), fonts 11 px. vtk.js grid is off; our full frame and
  wall grid (`create_native_axes_frame`, d3 `ticks(5)` positions) are drawn
  instead. dash_vtk has no props for the line color or tick count: the
  clientside hook (store `vtk-native-axes-styled`) reaches
  `fiber.stateNode.cubeAxes`, recolors lines and wraps
  `updatePolyData`/`updateTextData` to keep every k-th tick so labels do not
  overlap in the view where faces last changed (zoom alone does not re-thin).
- Scene slots (`_scene_slots`): dash_vtk 0.0.9 leaves a removed
  representation's vtkCubeAxesActor on the camera; the next camera change
  throws in `getViewMatrix` and Dash's error boundary reverts the last UI change
  (frozen viewer, radio flipping back, dead "Обрезать до ядра"). Every render
  now sends the same 6 representations with stable ids, placeholders in unused
  slots and all PolyData cell arrays.
- Clip labels: verified internal x = easting, y = northing for ModEM and FEMTIC
  (FEMTIC loader swaps file columns). "Обрезка модели" now says Easting/
  Northing/Ось глубин with Запад/Восток, Юг/Север, Верх/Низ (cells and km);
  "Ядро (...)"/"Обрезка до ядра" status texts use the same names.
- Bold lines: not double drawing (coincident opaque lines hit the same
  pixels). This vtk.js calls plain `gl.lineWidth` (WebGL caps it at 1, so
  legacy widths 2/3 do nothing) and the dash_vtk View sizes its canvas in CSS
  pixels (`setSize(getBoundingClientRect())`, no devicePixelRatio), so scaled
  Windows displays stretch and blur 1 px lines. New controls under the mode
  radio: `vtk-axes-line-tone` "Тёмные" (default, old 0/0.6) / "Светлые"
  (frame/ticks 0.4, grid 0.82), via `AXES_LINE_TONES`; `vtk-hidpi-checkbox`
  "Чёткий рендер (HiDPI)" (default on): the native clientside hook (now run
  in every mode) overrides `view.onResize` to render at devicePixelRatio and
  scales vtk.js label sizes/offsets by it; unchecking deletes the override.
- Dotted grid: grid lines lay on the walls, coplanar with the model's outer
  faces and black cell edges (z-fighting; ticks often coincide with core cell
  edges). All modes move wall grid lines outward by 1e-3 of the box diagonal
  (`_GRID_WALL_OFFSET_PER_DIAGONAL`), so the grid now shows cleanly over the
  camera-facing sides and is hidden behind the model on the far walls.
- Font: native `fontFamily` "Helvetica, Arial, sans-serif". Facing and legacy
  text use `_text_polydata`: matplotlib `TextPath` of the first installed of
  Arial/Helvetica/Liberation Sans/DejaVu Sans, triangulated by
  `vtkContourTriangulator`, scaled so digits match vtkVectorText (1.12);
  vtkVectorText stays as the fallback. SUNG model: axes payload legacy
  93 -> 77 KiB, facing 166 -> 131 KiB; render time unchanged (one-time font
  load ~80 ms).
- Tests: vtk_render/visualization callbacks/layout 77 passed; encoding scan
  clean. Full suite: pytest tmp dir `PermissionError` in the sandbox and a
  `makeDHexaMesh.exe` crash, both outside this change.
- Not done: browser acceptance of all modes, especially the native clientside
  hook (line color, tick thinning) and the HiDPI checkbox.

## Checkpoint 2026-09-29 - FEMTIC km clipping and core detection

- Spec: `docs/ai/FEATURE_SPEC_FEMTIC_CLIP.md`. Branch `femtic-km-clipping`.
- Unstructured (FEMTIC DHEXA/tetra) grids now use km clip fields
  (`clip-km-{x,y,z}-{min,max}`) instead of hidden cell-count fields; whole cells
  are kept if they reach into the box in X/Y and have their centre inside in Z
  (`vtk_render.clip_unstructured_by_box_overlap`).
- "Обрезать до ядра": FEMTIC X/Y from stations (+10 % of the longer side) or
  from the most common hexa cell size; tetra without stations → message.
  Z bottom for ModEM and FEMTIC = `min(W, 150 km, L15)` snapped to the nearest layer
  edge (`_core_bottom_edge`). ModEM X/Y and top unchanged. New "Сбросить".
- `result_0_iter9.vtk`: core X −207.9…96.1, Y −57.4…150.6, Z bottom 177.9 km;
  370169 → 308590 cells. Tests: visualization callbacks/vtk_render/layout
  58 passed; encoding scan clean; app import registers the new callbacks.
- Not done: browser/UI acceptance (manual); top-of-model rule for ModEM files
  with negative origin_z (postponed by the user).

## Checkpoint 2026-09-12 - Regular geographic relief exact-point sampling

- Regular geographic relief now projects every retained lon/lat source node to
  the station/model EPSG and samples the actual Regular cell centers from that
  scattered surface. The rectilinear Regular mesh itself is unchanged.
- One `matplotlib.tri` triangulation is shared by elevation and water-depth
  sampling. SciPy 1.15.3 is installed locally but is not declared in
  `requirements.txt`, so no new production dependency was added. Outside the
  convex hull, the nearest boundary edge is continued linearly and never
  returns NaN. Adaptive mode still replaces a center value when at least four
  exact projected source points fall inside the actual model cell.
- Projected topography, relief-off Regular generation, taper/ocean/air rules,
  station XY placement, and the D-Hexa preparation/serialization path remain
  on their existing branches.
- Silchar (`rho=500`, `T=0.1..6309.148 s`, depth factor 4, cells-between 5,
  adaptive, taper 0, sea) retained identical `223 x 98 x 48` Regular
  X/Y/earth geometry. OLD/NEW exact-reference core RMS is
  `32.764/3.455 m`; median `4.949/~0 m`; P95 `74.799/~0 m`; max
  `241.724/171.288 m`. Station-cell RMS is `25.789/0.833 m`, max
  `129.396/3.057 m`. The rare core maximum is a triangulation/fallback
  definition residual; SciPy `LinearNDInterpolator` and matplotlib choose a
  different diagonal at a small number of cells.
- Occupancy changed in 19674 columns and 38/40 station-owning columns; maximum
  top-layer index change is 18. Air cells changed `498776 -> 467719`; the
  land-only source has zero ocean cells before and after. Production station-Z
  calculation changed all 40 stations, median `67.596 m`, max `110.404 m`,
  while horizontal cell assignment remained identical.
- Validation: full changed Regular/D-Hexa helper suites `109 passed`; compile,
  UTF-8 scan, and `git diff --check` passed (line-ending warnings only).

## Checkpoint 2026-09-12 - D-Hexa performance audit and safe optimization

- Added exact serialized-geometry fingerprinting and one-entry process-local
  reuse of the last successful D-Hexa outputs. Identical geometry, error-floor
  changes, control/export-only changes, and Regular-only state now avoid an
  executable rerun; geometry/topo/obs/executable changes invalidate.
- Candidate generation is isolated and atomic with respect to cache state:
  failures preserve the previous successful directory, successful misses
  replace it, and old artifacts are cleaned.
- D-Hexa ZIP now uses deflate level 3 after exact pointwise Silchar measurement:
  4.648 s / 23.023 MB at level 6, 1.914 s / 26.349 MB at level 3, and
  0.562 s / 159.211 MB stored. Regular compression is unchanged.
- One controlled `/3` cold run plus warm reuse measured 20.269 s versus
  1.750 s; warm skipped the 18.306 s executable and repeat VTK parse. All
  archive members and retained geometry outputs were byte-identical; both
  paths reported 251839 cells.
- Bundled binary is 64-bit MinGW GCC 13.2 C++, serial by import/symbol evidence,
  and contains optimization artifacts. Source/build files are absent, so no
  binary replacement or parallel rewrite was attempted.
- Full report: `docs/ai/DHEXA_PERFORMANCE_AUDIT.md`.

## Checkpoint 2026-09-12 - Current completed D-Hexa state

- `/3 D-Hexa background policy`: the automatic core/background target is the
  characteristic station spacing divided by three; the production serializer
  reproduces the retained `/3` candidate byte-for-byte.
- `safe lh`: automatic global and `obs_site` levels serialize a deterministic
  value safely inside the strict child-stop/parent-split interval while manual
  values remain literal.
- `automatic Z-center`: automatic global cuboids are shifted downward to the
  maximal safe common center, preserving their intended earth bottoms while
  reducing unnecessary air refinement.
- `obs_site`: disabled, automatic, and custom refinement paths, shared station
  selection, local FEMTIC coordinates, serialization, planning, and provenance
  handling are complete.
- `D-Hexa point-by-point geographic relief projection`: every geographic
  relief point is projected into the D-Hexa EPSG before serialization; the
  real Silchar exact-point horizontal residual is now approximately zero.
- `corrected rough estimator`: the estimate now counts the generated air and
  node-touching quadtree partitions for the global cuboids. It is explicitly a
  rough global total; `obs_site` and residual makeDHexaMesh balancing remain
  excluded.
- `current Regular vs actual D-Hexa comparison`: for the current pointwise
  relief run, D-Hexa versus colleague RMS is `79.15 m` on the station bbox,
  `61.73 m` at 40 station positions, `166.60 m` on the source-topography bbox,
  and `261.14 m` over the full overlap. The remaining mismatch is consistent
  with different relief density, IDW settings, coverage, and mesh geometry.

## NEXT TASKS

A. D-Hexa generation/export performance audit
B. Regular geographic-relief approximation audit
C. Final mtvis vs colleague comparison
D. Final stabilization/merge

## Checkpoint 2026-09-12 - D-Hexa geographic topography point projection

- Fixed the confirmed D-Hexa geographic-relief positioning defect. The shared
  Regular representation remains rectilinear, while `_prepare_dhexa_topography`
  now projects every geographic `(lon, lat)` pair to a 2D East/North grid and
  `build_femtic_rectangular_meshgen` serializes those scattered points as
  FEMTIC `X=north`, `Y=east`, `Z=-elevation` relative to the existing origin.
- Projected-input topography, relief values/count/decimation, relief-off output,
  planner/cuboids/obs-site, observe export, and production defaults were not
  changed. Existing content SHA-256 provenance continues to cover the original
  axes and elevations; D-Hexa IDW provenance behavior remains unchanged.
- Wide-grid regression recovers exact EPSG point coordinates from serialized
  local FEMTIC coordinates and covers axis order, Z sign, common origin, and
  the unchanged projected-input path.
- Real Silchar regenerated separately at
  `B:\Work\GEMRC\Projects\Silchar\Silchar_3D_DHexa\test_mtvis_pointwise` with
  rho 500 ohm m, T=0.1..6309.148264984227 s, EPSG:32646, and unchanged
  N/radius/epsilon `3 / 3 km / 0.001 km`. `meshgen.inp`, `obs_site.dat`,
  `observe.dat`, and `control.dat` match the retained comparison inputs; the
  current obs-site serializer differs from the retained file only by up to
  0.000499 mm of additional decimal precision.
- Source exact-point UTM versus serialized D-Hexa residual improved from
  459.397 m RMS / 1440.154 m max to 3.00e-8 m RMS / 5.74e-8 m max. All 6174
  elevations remained equal within 5.01e-10 m.
- Actual mtvis-versus-colleague RMS changed: station bbox +10 km
  80.33 -> 79.15 m; 40 station positions 63.83 -> 61.73 m; source-topo bbox
  167.81 -> 166.60 m; full overlap 261.16 -> 261.14 m. Best tested horizontal
  shift remains 0/0 km. Remaining mismatch is consistent with the already
  confirmed different topo density, IDW settings, coverage, and mesh geometry.
- Focused checks: 65 D-Hexa/export/callback tests and 11 Regular-topography
  tests passed; changed modules compile; UTF-8 scan and `git diff --check`
  passed.

Remaining:
- Regular still consumes the existing rectified-axis geographic representation.
  This is only a potential approximation issue for wide DEMs and needs a
  separate Regular comparison/audit before being classified as a bug.

## Checkpoint 2026-09-12 - D-Hexa shared land relief

- Completed the missing D-Hexa relief integration around the already present
  shared switch/XYZ store, native `TOPO` serializer, D-Hexa IDW controls, and
  ZIP packaging.
- Geographic relief is reprojected once to the D-Hexa station/model EPSG;
  shared station-origin alignment then drives local FEMTIC `X=north`,
  `Y=east`, kilometre coordinates and `Z=-elevation/1000`.
- Added one import-time SHA-256 for the final parsed/decimated surface. D-Hexa
  generated-state provenance now tracks relief enabled/hash/source plus IDW
  max-points/radius/epsilon. Relief or D-Hexa IDW changes mark the previous
  mesh/archive stale; Regular-only relief settings and all relief controls
  while relief is off do not affect D-Hexa provenance.
- Added separate timings for topography preparation, executable,
  postprocessing, and archive creation without performance changes.
- Synthetic packaged-executable OFF/ON test: 64 cells in both runs, identical
  connectivity and X/Y node coordinates, deformed surface Z with the correct
  land sign, and no north/east swap.
- Relief-off production `/3` regeneration of serialized inputs is
  byte-identical to the retained baseline: `meshgen.inp`
  `a95dfd7e...b712`, `obs_site.dat` `a6b61366...9039`, and no `TOPO`; the
  observe/control serializers and plan/cuboid algorithms are untouched.
- Focused checks: `18 passed`; UTF-8 scan passed for 29 files.

Remaining:
- Real-data run is pending because the repository contains no relief input.
- Bathymetry/sea material semantics remain out of this land-relief patch and
  negative elevations still fail before the executable is launched.
- No existing shared vertical-slice relief trace exists; the current shared
  map raster was retained without inventing an exact generated-mesh preview.

## Checkpoint 2026-09-12 - D-Hexa background policy `/3`

- Current automatic D-Hexa core/background resolution is characteristic
  station spacing divided by `3`. It is an internal engineering default, not
  a FEMTIC requirement, not a Regular-style user control, and has no dependency
  on `ws-cells-between-points`.
- Ran only the three new unique production-relevant combined cases `/4`, `/3`,
  and `/2`; reused the post-Z-center `/5` baseline metrics. Topography remained
  off and production planner/safe-lh/Z-center/obs-site logic was unchanged.
- Retained separate inputs, logs, `MeshData.vtk`, plans, and results under
  `tmp/diagnostics/dhexa_ratio_sensitivity/ratio_{4,3,2}/`.
- Total active-cell reductions versus `/5` are `/4 -21.39%`, `/3 -34.34%`,
  and `/2 -54.92%`.
- Actual representative NN-path coverage supports `/3`, not `/2`, as the
  coarsest balanced candidate: `/3` retains 6/9/9/8 intersected surface cells
  for min/Q25/median/Q75, while `/2` retains 4/6/7/6. Larger `/2` obs zones
  increase geometric coverage but do not compensate for its coarser local edge.
- `/3` was selected: it retained at least six actual cells on representative
  NN paths while reducing total cells by `34.34%` versus `/5`; `/2` dropped the
  shortest representative path to four cells and was considered too coarse. See
  `tmp/diagnostics/dhexa_ratio_sensitivity/REPORT.md` for the complete report.
- The patched production Silchar callback chain serializes byte-for-byte to the
  saved `/3` candidate: `meshgen.inp` SHA-256 `a95dfd7e446c96925611c7a39868f5e63d931e1b66e7f67672a33b4277b6b712`
  and `obs_site.dat` SHA-256 `a6b613668a1dcf75ce8eb9df8720453cfd742f9495cae07d4eab4f754ff97039`.
- Focused validation: planner `18 passed`; D-Hexa callback/dependency tests
  `11 passed`.

## Checkpoint 2026-09-11 - Automatic global CUBOID shifted below surface

Implemented:
- Confirmed from planner code that the old automatic `c/2` was each level's
  intended earth bottom at common `Z=0`.
- Automatic global CUBOIDS now derive the maximal safe common downward center,
  `Z = min(bottom/2)`, and shorten each `c` to preserve its old bottom and keep
  the surface inside. No arbitrary offset is used.
- Manual center/c, custom obs-site, `a/b/lh/levels`, the rough estimator,
  `station_spacing / 5`, and finest-target policy are unchanged.

Current versus candidate Silchar executable results:
- Global: `406948 / 292052 / 114896` total/earth/air versus
  `349384 / 287900 / 61484`.
- Global+obs: `432532 / 307796 / 124736` versus
  `383536 / 303644 / 79892`.
- Air fell by `53412` (`46.49%`) global and `44844` (`35.95%`) combined;
  totals fell by `57564` (`14.15%`) and `48996` (`11.33%`).
- Minimum horizontal edges stayed `0.892690429688 km` global and
  `0.446298828125 km` combined. Executable coverage checks reached every old
  intended earth bottom.

Validation:
- Focused planner tests: `18 passed`; changed files compile; diff check passed.
- Full inputs/results: `tmp/diagnostics/current_dhexa_z_center/`.

Remaining:
- The unchanged `47408` rough earth estimate remains inaccurate versus the new
  same-provenance actual global earth count `287900`.
- Estimator and final finest-target policy remain separate follow-up stages.

## Checkpoint 2026-09-11 - D-Hexa estimator/provenance contract fixed

Implemented:
- Reproduced the current Silchar automatic plan through production callbacks:
  raw Tmin/Tmax `0.06309148264984227/6309.148264984227 s`, rho `100 Ohm m`,
  depth factor `4`, station spacing `4.851922810 km`, initial `10 x 10 x 44`,
  eight cuboids, safe finest `lh=1.410146484375 km`, 40 stations, and rough
  estimate `47408` earth cells.
- Made the preview contract explicit: the internal reference envelope and
  rough estimate are earth-only; the estimate is global-only and excludes
  obs-site and balancing. Removed its ambiguous savings percentage.
- Generated metrics now retain the complete active plan, normalized obs state,
  and same-generation equivalent Regular total. Plan or obs changes mark the
  old actual as stale; total-vs-total savings are shown only for a match.
- Confirmed the saved `411042/436368` actuals came from an older
  `15 x 11 x 33` earth plan. Its serialized input reproduces `444879` estimated
  earth cells, not the historical displayed `366687`.

Validation:
- Focused planner/callback-state tests: `27 passed`.
- Changed modules compile; UTF-8 scan passed.

Accuracy/provenance:
- Old same-plan global comparison: estimate `444879` earth versus actual
  `289506` earth, `+155373` / `+53.7%`.
- Old generated combined total `436368` versus equivalent Regular total
  `721600` is `39.5%` smaller.
- Current live-plan estimate `47408` cannot be compared to those actuals; a new
  generation is required. Estimator internals, Z-center, and finest-target
  policy were not changed.

## Checkpoint 2026-09-11 - Live D-Hexa slice redraw fixed

Implemented:
- Confirmed through the real Dash update endpoint that rho/Tmax changes already
  produced new automatic and active/evaluated D-Hexa plans.
- Fixed the slice trigger guard that inspected only `ctx.triggered_id`. When
  Regular preview and active D-Hexa plan updates were coalesced, the preview ID
  appeared first and incorrectly caused `PreventUpdate` with a new plan present.
- Preview-only updates are still ignored while D-Hexa is active; D-Hexa-only
  updates are still ignored while Regular is active. Manual cuboids remain
  literal while their evaluated domain and slices follow shared physical state.

Validation:
- Live callback regression covers rho, Tmax, background Regular isolation,
  latest-plan tab switching, and manual-plan reevaluation without a tab switch.
- Focused callback-state tests: `8 passed`.

## Checkpoint 2026-09-11 - Raw import period bounds verified

Implemented:
- EDI import now populates `dat-period-min/max` with the exact global raw
  impedance-period bounds instead of expanding them to decade boundaries.
- The selected period controls remain the only input range for shared physical
  recommendations; there is no shared-store-to-controls callback cycle.
- Planned slices consume `dhexa-active-plan-store` and use its current initial
  model and evaluated automatic/manual cuboids; the later checkpoint records
  the coalesced-trigger gate fix required for reliable live redraw.
- The completed automatic `lh`, cuboid, obs-site, estimator, and Z-center logic
  was not changed.

Silchar verification:
- 40 stations; raw `fmin=0.0001585 Hz`, `fmax=15.85 Hz`, hence
  `Tmin=0.06309148264984227 s`, `Tmax=6309.148264984227 s`.
- Production callback invocation confirmed that physically effective Tmin,
  Tmax, and rho changes alter the automatic plan and D-Hexa slice figures;
  D-Hexa-only plan events leave Regular unchanged.
- Focused helper/callback tests: `32 passed`; changed helper compilation and
  `mtvis.app` import passed.

## Checkpoint 2026-09-11 - Serializer-safe automatic D-Hexa lh

Implemented:
- Automatic global CUBOIDS and automatic obs-site levels now keep the same
  desired dyadic actual edges but serialize `lh` strictly inside the common
  child-stop/parent-split interval derived from serialized initial X/Y edges.
- The deterministic midpoint is accepted only after the production 12-decimal
  serialization round-trip retains at least a quarter-interval margin.
- Manual global and custom obs-site `lh` values remain literal and unchanged.
- Diagnostics now distinguish the physical target, expected actual edge, and
  upper-limit `lh`. Estimator and Z-center logic were not changed.

Validation:
- Focused planner/export tests: `38 passed`; callback-state tests: `4 passed`.
- Synthetic executable H=8 km, desired E=4 km, automatic lh=6 km produced
  exactly E=4 km (392 cells), not E/2.
- Same production baseline, global-only: `411042` cells (`289506` earth,
  `121536` air), minimum horizontal edge `0.911298828 km`, finest level L5.
- Same production baseline, global+obs: `436368` cells (`305787` earth,
  `130581` air), minimum horizontal edge `0.455599609 km`, finest level L6.
- Production finest global mapping: physical target `0.97 km`, desired E
  `0.9209375 km`, old lh `0.9209375 km`, new/serialized lh `1.38140625 km`.

Remaining:
- Z-center/air refinement, estimator/provenance mismatch, and the final D-Hexa
  finest-target policy remain separate follow-up work.


## Checkpoint 2026-09-11 - Shared physical recommendations wired to both mesh strategies

Implemented:
- Added one `shared-physical-recommendations-store` carrying selected Tmin/Tmax,
  source short-period q10, station spacing, input/effective half-space
  resistivity, recommended first dz, target depth, target padding per side, and
  the common origin/center.
- Existing `dat-period-min/max` now trigger physical recommendation updates.
  Regular keeps its existing cells-between/core/padding/vertical discretization;
  automatic D-Hexa consumes the same physical targets without reading Regular
  preview, core controls, padding stores, or vertical stores.
- Preserved the current D-Hexa core-target numerical behavior as a temporary
  D-Hexa-specific station-spacing divisor. Global CUBOIDS, obs-site planning,
  estimator, generation, strict-lh behavior, and material serialization were
  not changed.
- Renamed the UI metric to `Internal D-Hexa reference envelope`, returned the
  single shared origin controls to the top of the Regular panel, and removed
  the D-Hexa initial-grid checkbox and map drawing. Initial-grid statistics,
  global cuboid contours, and obs-site contours remain.

Validation:
- App import passed.
- Focused helper/callback/planner/layout/map regression suite: `57 passed`.
- UTF-8 scan passed; `git diff --check` found no whitespace errors.
- No browser/MCP verification was performed, per task scope.

Remaining:
- The final D-Hexa finest-target policy remains intentionally unresolved; the
  current spacing/5 numerical heuristic is preserved but no longer owned by
  the Regular control.
- Existing generated-count/estimator limitations and generated-VTK preview
  status are unchanged.

## Checkpoint 2026-09-11 - Regular / D-Hexa architecture separated

Implemented:
- Audited from the confirmed pre-D-Hexa commit `027ce8f` and preserved the
  Regular UI defaults, preview model, ModEM controls, and conforming FEMTIC
  generation path.
- Split state ownership: only stations/data, local origin, relief, initial
  resistivity, and data-export settings are shared. D-Hexa recommendation and
  plan state no longer read Regular cells-between, depth-factor, or preview.
- Removed the extra preview-source selector. The strategy tab now chooses the
  displayed model: Regular model with no D-Hexa layers, or the planned D-Hexa
  initial grid with cuboid/obs-site overlays. Inactive-strategy updates do not
  redraw the active preview.
- Restored separate Regular and D-Hexa FEMTIC controls, buttons, statuses, and
  downloads. D-Hexa plan/obs validation only controls the D-Hexa button.
- D-Hexa map rendering now draws the exact planned initial-grid boundaries,
  not only an outer-domain rectangle.

Validation:
- Python compile and app import passed.
- Focused tests: `17 passed`; expanded relevant suite: `95 passed`.
- No browser/runtime UI automation was performed, per task scope.

## Checkpoint 2026-09-10 - Editable global/obs-site D-Hexa workflow

Implemented:
- Recovered the interrupted work from clean commit `dc2d27a`; no partial Python
  edit was present. Automatic and Manual global plans are separate. Entering
  Manual copies Automatic once; subsequent recommendation changes recalculate
  the manual plan against the new initial mesh without overwriting its cuboid
  rows or center/rotation. Copy Automatic, add, edit, and row deletion are
  available with hard nesting/finite/positive validation and soft coverage or
  economy warnings.
- Observation-site refinement is independently disabled/enabled and
  Automatic/Custom. Both modes use one shared template for the exact station
  subset written to `observe.dat`; FEMTIC X=north/Y=east coordinates are local
  kilometres and site Z remains flat `0`. Disabled output remains `0\n0\n`.
- Automatic obs-site policy is deliberately small: local `lh` is one dyadic
  level finer than the global finest `lh`; inner length is
  `min(max(3*local_lh, station_spacing), 6*local_lh)`, outer length is
  `max(2*inner_length, 3*global_lh)`, outer `lh=global_lh`, and oblateness is
  zero. Controlled Silchar output confirmed one actual extra local level, so
  no survey-specific tuning was added.
- Map and shared slices expose deterministic Regular versus Planned D-Hexa
  semantics and planned initial/global/obs-site overlays. Generated D-Hexa is
  explicitly unavailable/disabled because the temporary VTK is not retained.
  Tab changes do not reset physical state or run the executable.
- The pre-run count is now labelled a rough direct-refinement estimate. It omits
  node-expanded regions and makeDHexaMesh 2:1 boundary balancing; a soft warning
  is shown when even this estimate is not smaller than Regular. Requested
  `lh`, pre-balancing attainable dyadic side, and actual generated cell count
  are not presented as the same quantity.

Controlled Silchar validation (`cells-between-stations=5`, no topography):
- 40 EDI stations; median nearest-neighbour spacing `4.8519 km`; Regular earth
  grid `905784` cells, domain `2406.65 x 2285.40 km`, earth depth `1355.787 km`.
- Planned initial FEMTIC grid including generated air: `10 x 10 x 58`; eight
  global cuboids; finest global `lh=0.94010 km`; rough estimate `47408`.
- Global-only executable run: exit `0`, `891622` cells, `1008012` points, and
  `0.470 km` minimum horizontal side at the inspected station.
- Automatic shared obs template: `2.8203 km / lh 0.47005 km` and
  `5.6406 km / lh 0.94010 km`, oblateness `0`; serialized 40 sites, local
  X=north/Y=east km, Z=`0`, trailing line count=`0`.
- Global plus obs-site run: exit `0`, `964882` cells, `1094997` points, and
  `0.235 km` minimum horizontal side at the same station. Obs refinement added
  `73260` cells (`8.2%` over global-only) and exactly one actual dyadic level.
- Equivalent Regular FEMTIC count including 14 generated air layers is
  `1193988`; the final controlled mesh is `19.2%` smaller. The `47408` rough
  estimate is therefore not an actual-count predictor.

Controlled `lh` threshold isolation (flat synthetic mesh, no stations/topography):
- Initial mesh: `7 x 7 x 2`, uniform horizontal `H=8 km`, one full-domain
  CUBOID. For `lh = H+eps, H, H-eps, H/2+eps, H/2, H/2-eps,
  H/4+eps, H/4, H/4-eps`, actual sides were respectively
  `H, H, H/2, H/2, H/2, H/4, H/4, H/4, H/8`; levels were
  `0,0,1,1,1,2,2,2,3`; totals were
  `98,98,392,392,392,1568,1568,1568,6272`.
- The source and binary use the strict test `edge > upperLimit`; the bundled
  executable is byte-identical to the executable beside the inspected source
  (`SHA-256 C3DF0525AE8A886E46E13BBF9C650208CB8774AAF6C564F77018563E6ECD904B`).
- An equivalent localized global CUBOID, obs-site CUBOID, and both combined at
  `lh=H/4-eps` each produced `464` cells with level histogram
  `L0=80, L1=40, L2=56, L3=288`. Direct-only emulation matched exactly, so
  balancing added no cells there; node-based membership created the footprint.
- A non-decimal equality probe reproduced the old one-level-finer minimum in
  only part of the mesh. Adding `1e-9 km` above the boundary stopped it. The
  cause is strict comparison at a floating/serialized equality boundary, not a
  hidden half-edge interpretation and not balancing.

Silchar colleague evidence (read-only):
- Candidate `meshgen.inp` has `18 x 15 x 118`, five global cuboids, zero
  rotation, domain `10320 x 10200 km`, Z `-13107.15..12045.682 km`, and global
  `lh=4.999..79.9 km`. Candidate `obs_site.dat` has 40 sites and the common
  `4/1.249/0`, `8/2.499/0` template.
- Root `MeshData.vtk` has `349903` points and `318243` cells. The ver3 mesh.dat
  starts with the same `349903` nodes and first coordinates, supporting—but not
  by itself proving—the candidate-input association. Actual finest horizontal
  sides are `2.5 km` globally and `0.625 km` near obs sites.
- The colleague and mtvis counts are not direct efficiency peers: their domain,
  depth, initial grid, and requested resolution differ materially.

Validation:
- Focused planner/export/helper/layout/map/callback-state run: `76 passed`.
- Full suite: `311 passed`; app import and changed-module compilation passed.
- Encoding scan found no issues; diff check found no whitespace errors.
- Threshold follow-up: bundled binary sweep completed; focused
  planner/export/callback/layout tests `40 passed`; changed-module compilation,
  UTF-8 scan, and diff check passed.

Remaining:
- Manual browser visual acceptance was intentionally not run.
- Generated VTK preview remains unavailable until output retention/loading is
  designed; only planned overlays and the generated actual count are retained.
- The planner's dyadic mapping is physically correct and was not changed.
  Automatic values remain exactly on a threshold and can be numerically fragile
  after serialization; if this matters in practice, move automatic `lh` to a
  serializer-aware value strictly inside the same proven dyadic interval. Do
  not apply an unexplained survey-specific factor.
- Keep the current obs heuristic and `dz <= lh` global depth policy provisional;
  change them only with broader survey evidence, not to optimize one cell count.

## Checkpoint 2026-08-27 - Stable 3D station anchors across clipping

Implemented:
- ModEM, DHEXA, and tetra 3D station markers now derive their anchor from the
  original loaded model instead of the current display-clipped geometry.
- Rectilinear/ModEM anchors use the exact upper non-air cell edge; the previous
  positive-down offset based on the largest Z layer was removed.
- Unstructured anchors use a cached air-filtered surface of the original grid,
  so profile/core/manual clipping and style restyling do not reproject markers
  onto deeper remaining faces.
- Marker geometry and the 2D section-marker pipeline remain unchanged.

Validation:
- Modified modules compile.
- Focused `tests/test_vtk_render.py`: `37 passed`.
- Regression coverage confirms exact rectilinear contact and that profile
  clipping keeps unstructured projection tied to the original surface.
- `python tools/scan_text_encoding.py --root mtvis` passed.

Remaining:
- Restart the app and visually verify real ModEM, DHEXA, and tetra models with
  profile clipping toggled. Markers over removed cells should remain at their
  original anchors and appear suspended in space.

## Checkpoint 2026-08-27 - Import-time X/Y convention selector

Implemented:
- Added an unlocked visualization-import selector with the existing default
  `X=northing, Y=easting` and the alternative `X=easting, Y=northing`.
- The selector is callback `State`: changing it does not mutate or redraw
  loaded data; the value is used only by the next upload/path import.
- ModEM `.rho/.ws/.dat` and FEMTIC `.vtk/observe.dat` normalize either file
  convention to internal `x=easting, y=northing`. FEMTIC result CSV is
  unchanged because coordinates are merged from observed data.
- The import status reports the convention applied to the import.

Validation:
- Modified modules compile; five targeted new scenarios pass.
- The broader focused run reached `96 passed`; six unrelated EDI tests require
  missing local `test_files` fixtures.
- Text encoding scan passed.

Remaining verification:
- Check one real non-default `.rho/.ws` producer if its scalar traversal differs
  from the assumed row-major X/Y convention.

## Checkpoint 2026-08-27 - Deterministic equal-scale depth updates

Final acceptance:
- User confirmed the depth-change/equal-scale result is correct. The shared
  viewport and modebar-overlap fix applies to ModEM, DHEXA, and tetra; the real
  ModEM workflow was the final reported control scenario. This stage is closed.

Implemented:
- The profile Graph wrapper now uses the existing geometry-scoped
  `uirevision` as its React `key`. Geometry/max-depth/equal-scale changes mount
  a clean Plotly graph, while color-only changes keep the same graph and zoom.
- Kept the established `xaxis.scaleanchor="y"`; no axis-policy, sampling, or
  dynamic-container change was introduced.
- Increased the profile-figure top margin from `16` to `45 px` in both the
  ModEM/rectilinear and shared tetra/DHEXA builders so the modebar does not
  overlap station markers or the upper raster edge.

Root cause and validation:
- Plotly.js `3.1.0` reproduced the stale constraint state: after
  `Plotly.react` from depth `50` to `10`, the requested Y range was ignored and
  the computed range remained `[50, -2]`. Explicit domains, `autorange=False`,
  and a changed `uirevision` did not clear it.
- A fresh Plotly graph produced the required `[10, -2]` range and compressed
  Y domain without expanding X.
- Real Dash browser smoke on a synthetic rectilinear model confirmed Graph
  remount for `50 -> 10`, no remount for a color-only change, preserved full X
  range, compressed Y domain, and runtime top margin `45 px`.
- Focused sections: `33 passed`; compile and encoding checks passed.

## Checkpoint 2026-08-27 - Unified 2D heatmap viewport and markers

Implemented:
- ModEM/rectilinear and shared tetra/DHEXA figures now pass exact X/Y cell
  edges to Plotly Heatmap instead of asking Plotly to infer cell geometry from
  centres.
- One shared X-range rule uses the union of valid raster bounds and all finite
  station positions. This fixes clipped outer ModEM markers without changing
  profile sampling.
- All three model branches use the same station marker trace and existing
  local-earth-surface lookup.
- A geometry-scoped `uirevision` preserves interactive zoom across color-only
  restyling and resets it when raster geometry or equal-axis mode changes.
- Equal-axis `constrain="domain"` remains unchanged; unused figure domain is
  expected when the data and container aspect ratios differ.

Validation:
- Focused sections: `33 passed`; modified-module compilation and encoding scan
  passed.
- Regression coverage confirms exact nonuniform ModEM depth edges, exact
  unstructured raster edges, visible manual-profile endpoint markers, stable
  color-only `uirevision`, and one cached unstructured spatial sample.

Remaining:
- User-side visual acceptance on the reported real ModEM model and repeated
  zoom/reset/equal-scale interactions.

## Checkpoint 2026-08-27 - Physical tetra/DHEXA sections and fast restyling

Implemented:
- Tetra and DHEXA 2D sections now share physical-Z left/right cell sampling;
  deformed DHEXA relief is no longer flattened into representative layers.
- Unstructured heatmaps include earth above `Z=0` and keep `max_depth` relative
  to zero. Tetra, DHEXA, and ModEM/rectilinear 2D figures project each station
  marker onto the local upper earth edge of the displayed raster; common
  horizontal picket lines were removed.
- Switched VTK probing from `vtkStaticCellLocator` to exact
  `vtkCellTreeLocator` and added a one-entry server raster cache. Style-only
  color/equal-axis changes do not repeat the spatial probe.

Validation:
- Focused sections: `33 passed`; compile and encoding scan passed.
- Real SUNG tetra: first section `1.33 s`, restyle `0.020 s` (`63 x 153`).
- Real Silchar DHEXA: first section `0.469 s`, restyle `0.033 s` (`12 x 1181`);
  sampled upper boundary spans `1.516 km` instead of appearing flat.
- Real Silchar station markers occupy five local surface levels over a
  `1.213 km` Z span.

Not implemented:
- No profile-corridor filtering, resolution reduction, loading indicator,
  exact polygonal section renderer, or ModEM changes.

## Checkpoint 2026-08-06 - FEMTIC land-relief stage closure

Stage outcome:
- The existing shared relief input and switch now feed both ModEM and FEMTIC;
  no separate FEMTIC relief module was added.
- Conforming FEMTIC export writes `TOPO`/`topo.xyz`, exposes the three native
  IDW parameters, runs the packaged `mtvis/bin/makeDHexaMesh.exe`, and returns
  one ZIP with inputs, outputs, and the process log.
- Relief-deformed logical DHEXA grids remain `vtkUnstructuredGrid` but retain
  logical edges for cell-count clipping, core detection, axes, and camera fit.
  Core clipping preserves the top surface (`Z start=0`); air is hidden by the
  independent default resistivity filter.
- Real SUNG FEMTIC/ModEM relief agreement is strong on the auto-core:
  `r=0.99757`, slope `0.9890`, MAE `6.19 m`, RMSE `7.85 m` after the constant
  internal-Z-origin offset is removed.

Problems resolved:
- Removed the false `3587.13 km` IDW-radius preflight requirement caused by
  demanding DEM coverage at far padding nodes.
- Removed the environment-specific executable path; the binary is resolved
  relative to the package.
- Corrected the assumption that a relief-deformed conforming mesh should be a
  `vtkRectilinearGrid`; logical structure is tracked without changing its VTK
  geometry type.
- Corrected automatic core Z cropping, post-crop camera framing, and air-driven
  axis scaling.
- The failed camera-reset suppression based on an incorrect dash-vtk diagnosis
  was reverted.

Possibly extra or still experimental:
- Station markers currently use `GeometryRepresentation` for both rectilinear
  and unstructured grids. This was introduced to test the reproducible
  `FEMTIC obs -> model.ws` dash-vtk `getViewMatrix` failure by eliminating a
  `GeometryRepresentation -> GlyphRepresentation` child-type transition. It
  is backend-tested but not yet browser-accepted and may be reverted if it is
  not causal.
- Cached logical/visible DHEXA bounds and generalized geometry-event camera
  refitting are useful for the accepted visualization pipeline, but should not
  grow into a separate DHEXA scene framework.

Changed stage code:
- `mtvis/femtic_export.py`
- `mtvis/callbacks/model_building_callbacks.py`
- `mtvis/layout/main_layout.py`
- `mtvis/femtic_vtk_loader.py`
- `mtvis/app_runtime.py`
- `mtvis/vtk_render.py`
- `mtvis/callbacks/visualization_callbacks.py`
- focused tests for those modules
- `mtvis/bin/makeDHexaMesh.exe`

Remaining / next stages:
1. Browser-repeat `FEMTIC model -> FEMTIC obs -> model.ws`; keep or revert the
   unified marker representation strictly from that result.
2. Add optional observation-site refinement using one agreed shared nested-zone
   template before considering per-site overrides.
3. Add independent `CUBOIDS` refinement zones, starting with the smallest
   useful unrotated single-level UI; nested levels/rotation only if required.
4. Treat bathymetry/`SEA_DEPTH` as a separate stage because its exact-Z-edge
   and sea semantics differ from the current ModEM water model.
5. Optimize the C++ topography search or cap repeated warnings only if runtime
   remains unacceptable after geometry acceptance.

## Checkpoint 2026-08-06 - SUNG FEMTIC/ModEM relief comparison

- Compared the FEMTIC deformed air/earth surface from `MeshData.vtk` with the
  discretized ModEM air/earth boundary from `model.ws` in internal east/north,
  positive-down kilometres.
- On the FEMTIC auto-core (`2754` paired columns), Pearson `r=0.99757`, fitted
  slope `0.9890`, and mean vertical-datum offset `1.39488 km`.
- After removing that constant offset: MAE `6.19 m`, RMSE `7.85 m`, 95th
  absolute error `15.05 m`, maximum `39.76 m`.
- No code changes were needed; this is a read-only generation acceptance check.

## Checkpoint 2026-08-05 - FEMTIC relief-grid clipping pipeline accepted

- Logical DHEXA core clipping now preserves the relief surface (`Z start=0`)
  and trims only the deep bottom; air remains a separate enabled-by-default
  resistivity filter.
- Geometry changes refit the camera from final rendered bounds, while
  style-only changes preserve the view. Axis auto-style uses cached exact
  non-air Z bounds.
- Real SUNG result: grid `135 x 88 x 59`, core `79 x 32`, clipping `X 27/27`,
  `Y 27/27`, `Z 0/16`, visible axis Z range `-1.383..6.539 km`.
- Focused FEMTIC/VTK/callback/runtime suite: `58 passed`. Browser visual
  acceptance remains.

## Checkpoint 2026-08-05 - FEMTIC relief-grid horizontal clipping

Runtime status: pipeline review required before acceptance. X/Y limits and
logical core detection work on real SUNG data, but automatic core clipping
currently removes top layers (`Z start=37`) and post-clip camera/axes/label
behavior is not aligned with the rectilinear workflow.

Pipeline findings:
- Core clipping must not remove the top of a relief grid. Preserve all top
  layers (`Z start=0`); expose terrain by the separate air-cell visibility
  filter, and trim only the deep bottom automatically.
- The renderer computes final surface bounds after clipping/filtering, but
  camera reset is limited to model load/core-trigger events.
- Axis geometry uses final bounds, while UI axis-style overrides are predicted
  in a separate callback; for DHEXA that prediction currently retains full Z,
  so tick spacing, labels, and offsets stay scaled to the original model.
- Next step must define one effective-bounds/post-clip contract shared by
  rectilinear and DHEXA branches before changing code.

Implemented:
- Conforming FEMTIC meshes deformed only by relief remain
  `vtkUnstructuredGrid`, but now retain logical internal X/Y edges as field
  data when their node/cell counts prove tensor topology.
- Existing X/Y cell-count controls are translated to physical box bounds and
  use the existing unstructured-grid clip; custom axes use the same bounds.
- Locally refined/non-tensor DHEXA grids are unchanged.

Changed code:
- `mtvis/femtic_vtk_loader.py`
- `mtvis/vtk_render.py`
- `mtvis/app_runtime.py`
- `mtvis/callbacks/visualization_callbacks.py`
- `tests/test_femtic_vtk_loader.py`
- `tests/test_app_runtime.py`
- `tests/test_visualization_callbacks.py`

Validation:
- Modified-module compilation passed.
- Focused UI-limit, core-detection, and relief-deformed clipping tests passed.
- Real SUNG file loaded as logical `135 x 88 x 59`; core detection returned
  `X 27/27`, `Y 27/27`, `Z 37/16`.
- Text encoding scan passed.

## Checkpoint 2026-08-05 - FEMTIC conforming land-topography export

Implemented:
- Extended the existing conforming FEMTIC export with optional `TOPO` and
  `topo.xyz`; no separate relief module or upload path was added.
- `topo.xyz` uses makeDHexaMesh axes/units: X = local north km, Y = local east
  km, Z positive downward.
- Added editable IDW controls with defaults: maximum points `3`, search radius
  `3.0 km`, epsilon `0.001 km`.
- Reused the current topography alignment and stripped ModEM-only relief air
  layers before generating FEMTIC air layers.
- Added land-only validation for bathymetry, invalid coordinates/alignment,
  non-positive IDW settings, and relief above the FEMTIC air-layer top.
- The existing FEMTIC button now runs `makeDHexaMesh.exe` and downloads one
  `femtic_model.zip` containing all inputs, model outputs, and the process log.
- Flat export remains unchanged when topography is disabled; `CUBOIDS` and
  observation-site refinement remain out of scope.

Changed code:
- `mtvis/femtic_export.py`
- `mtvis/callbacks/model_building_callbacks.py`
- `mtvis/layout/main_layout.py`
- `tests/test_femtic_export.py`
- `tests/test_model_building_helpers.py`

Validation:
- Modified-module compilation passed.
- Focused FEMTIC export and packaging suites: `44 passed`.
- Text encoding scan and narrow diff check passed.

Real-data correction:
- SUNG initially reported a required IDW radius of `3587.13 km` because an
  added preflight guard incorrectly required the local DEM to cover every far
  geometric-padding node.
- Removed that guard and preserved the user-entered radius unchanged.
- Verified that SUNG coordinate frames are aligned within hundreds of metres;
  the error was not a metre/kilometre or X/Y conversion defect.
- The focused suite still passes with a regression fixture whose padding is
  deliberately thousands of kilometres beyond the local DEM.

Next minimal step:
- Run the SUNG land-topography set from the UI and inspect `depth.vtk` from the
  downloaded archive; then proceed to observation-site refinement only after
  user acceptance.

Local build/run feasibility 2026-08-05:
- The reference Makefile names Intel `icpc`, but the source has no external
  dependencies and compiles unchanged with installed MinGW `g++`.
- The Windows executable (`340348` bytes) is included at
  `mtvis/bin/makeDHexaMesh.exe` and resolved relative to the package.
- A minimal smoke-run completed and produced `mesh.dat`,
  `resistivity_block_iter0.dat`, and `MeshData.vtk`; `depth.vtk` is emitted by
  the topography branch.
- The executable takes no CLI arguments and reads/writes fixed filenames in
  its current working directory. Runtime integration uses an isolated per-run
  temporary directory and deletes it after building the ZIP.

## Checkpoint 2026-08-04 - Relief and sea algorithm agreement implemented

Implemented:
- Replaced legacy `off/depth/resistivity` sea modes with `none/sea`; default is
  `sea`. Water-filled cells are always mixed through conductivity, then frozen
  with mask 9 only when their water fraction reaches the advanced threshold
  (default `1.0`, tolerance `1e-6`).
- `none` keeps negative relief as dry ground, uses the minimum sampled relief as
  datum, and never creates mask 9.
- Land sampling defaults to adaptive footprint averaging. Land-only edge taper
  is independently configurable for north/south/east/west padding and targets
  the inner regional land elevation.
- Air, normal model, and fixed sea use explicit masks 0/1/9 in model building,
  covariance export, and station elevation placement.
- Offshore stations default to the sea surface and can be placed on the
  discretized seafloor.
- WS and DAT headers now store model-top elevation, sea-level depth, air-layer
  count, and relief range; the loaders restore these metadata.
- Export status reports signed sea-conductance errors, relief-edge sea
  continuation, wet stations, mixed cells in the core, maximum rock above water,
  and a recommended first underwater cell thickness.
- Sea resistivity remains `0.3 Ohm*m`; air resistivity remains `1e12 Ohm*m` and
  is clamped to at least `1e8 Ohm*m`.

Real-data acceptance:
- SUNG: 18 EDI stations, `SUNG_COP30.xyz` decimated x8. Both modes built an
  `11x11x36` model; no water or mask 9 was expected or produced. WS/DAT/COV
  generation and WS/DAT readback passed.
- Kunashir: 292 stations from `data.dat` and the full `100x98`
  `topo_kunashir_with_sea.dat`. `none` produced no mask 9. `sea` built an
  `11x11x48` model with 87 fixed-sea cells and 29 mixed cells (one in the core).
  Signed conductance error rounded to `+0.000%` whole-grid and `-0.000%` core.
- Kunashir diagnostics for this acceptance mesh: recommended first underwater
  cell `5.4 m`, maximum rock above water in the core `42.1 m`, 19 sea cells
  continued beyond DEM coverage, and no stations inside water.

Validation:
- Modified-module compilation and `import mtvis.app` passed.
- Focused layout/helper tests: `29 passed`; focused relief/sea/mask/metadata
  tests: `16 passed`.
- Full suite: `219 passed`; 6 failures only because the repository lacks
  `test_files/125-116.edi`, `test_files/DM0wFIN_W.EDI`, and the `test_files`
  folder used by those tests.
- Text encoding scan and `git diff --check` passed.

Remaining:
- Run the generated production files in the real ModEM executable.
- Decide whether layered water distribution is justified by the production
  mesh. The current Kunashir acceptance has only one mixed core cell, although
  its rock cap is about 42 m.
- Configurable sea level and smooth interpolation/averaging transition remain
  intentionally postponed.

## Checkpoint 2026-07-29 - FEMTIC observed/model pseudo-section fixes

Implemented:
- FEMTIC `observe.dat` components with negative standard errors are no longer
  converted into observed `ComponentData`; their dummy values do not enter
  curves or pseudo-sections.
- Loading only `observe.dat` no longer dereferences a missing VTK model while
  formatting visualization status.
- VTF-only FEMTIC stations are normalized to the MT-equivalent `StaID` using
  the dynamic MT/VTF block offset already used by the result CSV loader.
- Manual-profile pseudo-sections match the complete observed/model station
  sets before applying the profile corridor, so stations outside the selected
  profile are not reported as unmatched.

Changed code:
- `mtvis/femtic_obs_loader.py`
- `mtvis/callbacks/visualization_callbacks.py`
- `mtvis/sections_plotting.py`
- `tests/test_femtic_obs_loader.py`
- `tests/test_visualization_callbacks.py`
- `tests/test_sections_plotting.py`

Validation:
- FEMTIC observe loader: 5 focused tests passed.
- Visualization callback helpers: 11 focused tests passed.
- Manual-profile alignment regression: 1 focused test passed.
- Real Silchar DHEXA acceptance with `observe.dat` and 30
  `result_*_iter2.csv` files: 40 observed stations, 40 model stations,
  40 coordinate merges, 40 station pairs, no unmatched stations.
- Real narrow manual profile selected 2 stations while retaining 40 valid
  global pairs and no matching errors.
- Compile and encoding scans passed.

Remaining / risks:
- Current pseudo-sections intentionally remain raw, without interpolation.
  The Silchar union grid has 71 periods for 40 stations and is sparse:
  observed impedance matrices are about 30-34% finite, model matrices about
  40% finite, and residual matrices about 21-25% finite.
- Do not hide negative-error masks or irregular station frequencies by
  interpolation unless an explicit interpolated display mode is requested.
- VTF canonicalization assumes the same positional MT/VTF block-offset rule
  as the existing FEMTIC result CSV loader.
- Next minimal step: user-side browser confirmation of the corrected Silchar
  manual-profile pseudo-section; otherwise stop.

## Checkpoint 2026-07-29 - FEMTIC DHEXA visualization and 2D sections

Implemented:
- Added FEMTIC `vtkUnstructuredGrid`/DHEXA visualization without changing the existing rectilinear path.
- Added dynamic vertical layers, core/manual vertical clipping, whole-cell clipping, and server-side vertical station markers.
- Added DHEXA 2D profile heatmaps while preserving the existing left/right profile averaging and fallback behavior.
- Projected DHEXA stations onto the first visible surface face; verified the reported FEM1005 and FEM1007 cases.

Changed code:
- `mtvis/femtic_vtk_loader.py`
- `mtvis/app_runtime.py`
- `mtvis/callbacks/visualization_callbacks.py`
- `mtvis/vtk_render.py`
- `mtvis/sections_plotting.py`
- `tests/test_femtic_vtk_loader.py`
- `tests/test_app_runtime.py`
- `tests/test_visualization_callbacks.py`
- `tests/test_vtk_render.py`
- `tests/test_sections_plotting.py`

Validation:
- DHEXA 3D focused suite: 48 tests passed.
- DHEXA 2D focused suite: 29 tests passed; compile, application import, and encoding scan passed.
- Real `result_0_iter2.vtk` plus `observe.dat`: 40 stations, 83 layers, 1181 profile columns, 98023 finite heatmap values, about 7.7 seconds.

Remaining:
- User-side visual acceptance of the real DHEXA 2D section.
- Initial DHEXA camera framing still uses full dataset bounds; it differs from rectilinear framing and was diagnosed but not changed.
- Add locator caching only if repeated DHEXA section interaction proves too slow.

## Checkpoint 2026-07-16 - Partial FEMTIC observe export

Implemented:

- FEMTIC `observe.dat` now keeps a frequency row when at least one requested
  impedance or tipper component is finite.
- Missing complex components are serialized as `Real=0`, `Imag=0`, with both
  standard errors set to `-1`, so FEMTIC excludes them from inversion.
- Fully empty MT/VTF frequency rows are still omitted.
- Existing conversion, wave-sign handling, and positive component errors are
  unchanged for present data.
- FEMTIC off-diagonal impedance export is now accepted; missing diagonal
  components are disabled through negative standard errors.
- Export status reports masked complex-component counts for `Z` and `T`.
- ModEM list serialization was not changed: the ModEM user guide explicitly
  allows missing components as absent list rows.

Changed code:

- `mtvis/femtic_export.py`
- `mtvis/callbacks/model_building_callbacks.py`
- `tests/test_femtic_export.py`

Validation:

- `python -m py_compile mtvis\femtic_export.py mtvis\callbacks\model_building_callbacks.py tests\test_femtic_export.py`
- `python -m pytest -q tests\test_femtic_export.py` (`16 passed`)
- `python tools\scan_text_encoding.py --root mtvis`
- Real `SIL27.edi` acceptance generated
  `B:\Work\GEMRC\Projects\SPL_SILCHAR2023\SIL27_observe_partial_test.dat`:
  one MT station with 18 rows, one VTF station with 20 rows, 36 masked `Z`
  components and no masked `T` components.
- Every generated MT row has 17 fields; missing `ZYX/ZYY` values are `0` and
  their four error fields are `-1`.

Remaining / risks:

- The generated file has not yet been run through the FEMTIC executable; the
  masking contract is based on the FEMTIC guide rule that negative SE disables
  the corresponding component.
- EDI batch import still drops per-file wave-sign metadata and falls back to
  `exp(+i\omega t)` downstream; this is a separate existing issue.
- Next minimal step: inspect or run the generated SIL27 file in FEMTIC, then
  address wave-sign metadata propagation separately.

## Checkpoint 2026-07-13 - Control diff and full backend acceptance

Reference check:

- Compared only relief/ocean/model-building zones against
  `B:\Work\GEMRC\Projects\mtvis\mtvis3d_12.06.26`.
- Files checked: `mtvis/io_parsers.py`,
  `mtvis/callbacks/model_building_callbacks.py`,
  `mtvis/layout/main_layout.py`, `mtvis/model_building_helpers.py`.
- Reference has no additional relief UI ids missing from current.
- Current-only Stage 4/5/6 controls and wiring:
  `topography-sampling-mode`, `topography-land-taper-cells`,
  `topography-ocean-mode`, `topography-ocean-resistivity`,
  `topography-air-resistivity`, `topography_sampling_mode`,
  `topography_land_taper_cells`, `ocean_mode`.
- Reference only had `air_resistivity`/`ocean_resistivity` and center-sample
  ocean assignment; current has explicit `covariance_mask`, footprint average,
  taper, and ocean modes.

Full backend acceptance:

- SUNG:
  18 EDI stations, `SUNG_COP30.xyz` decimated x4, geographic and
  projected-payload branches, bilinear/adaptive/depth/resistivity modes,
  custom air blocks, `.ws/.dat/.cov` export and `.ws/.dat` roundtrip.
- Kunashir:
  292 stations from `data.dat`, `topo_kunashir_with_sea.dat` decimated x3,
  Z `-200..808.6 m`, ocean modes `off/depth/resistivity`, `.ws/.dat/.cov`
  export and `.ws/.dat` roundtrip.
- Kunashir ocean results:
  `off` mask9 `0`;
  `depth` mask9 `1285`, fixed partial sea cells `322`;
  `resistivity` mask9 `962`, free blended partial cells `322`.
- Warning remains: Kunashir generated mesh has 1266 clipped topography cells
  because DEM coverage is smaller than the padded mesh.

Validation:

- `python -m py_compile mtvis\io_parsers.py mtvis\model_building_helpers.py mtvis\callbacks\model_building_callbacks.py mtvis\layout\main_layout.py tests\test_io_parsers.py tests\test_main_layout.py`
- `python -m pytest -q tests\test_io_parsers.py -k "aggregate_regular_surface_to_grid or positive_edge_taper or ocean or topography_air_and_ocean or covariance_to_string_writes_air_and_ocean_masks"`
  (`7 passed`)
- `python -m pytest -q tests\test_main_layout.py tests\test_app_runtime.py`
  (`6 passed`)
- `python -c "import mtvis.app; print('ok')"`
- `python tools\scan_text_encoding.py --root mtvis`

## Checkpoint 2026-07-13 - Final merge acceptance

Acceptance on real data:

- Real input folder:
  `B:\Work\GEMRC\Projects\SUNG-AMT-3D-inputs_ver1`.
- Read 18 EDI stations from `EDI`.
- Read real DEM files:
  `Relief\SUNG_COP30.xyz` (`324 x 504`, Z `852.000..1432.393`,
  geographic, EPSG 32646) and `Relief\SUNG_COP90_output_hh.xyz`
  decimated x4 (`26 x 40`, Z `888.787..1400.477`, geographic, EPSG 32646).
- Built real-data models for:
  bilinear/depth, adaptive/depth, adaptive/off, adaptive/resistivity.
- Generated custom-air model with `air_first_cell=25` and air blocks.
- Exported `.ws`, `.dat`, `.cov` payloads from the adaptive/resistivity model.
- `.dat` acceptance: 18 stations, 456 rows, 26 periods, 18 stations centered,
  18 stations projected to topography.
- Note: SUNG DEM is all positive relief, so real-data ocean cells are not
  present; ocean behavior is covered by focused regression tests.

Kunashir ocean acceptance:

- Real folder: `B:\Work\nikita\kunashir`.
- Used `data.dat` as ModEM station/data source: 292 stations.
- Used `topo_kunashir_with_sea.dat` as projected XYZ DEM, decimated x3:
  `32 x 33`, Z `-200.000..808.596`.
- Built adaptive relief models for ocean modes:
  `off`, `depth`, `resistivity`.
- Results:
  `off` mask9 `0`;
  `depth` mask9 `1284`, including 322 conductance-exact partial fixed sea
  cells;
  `resistivity` mask9 `961` plus 322 free blended partial cells.
- Export acceptance from `resistivity`: `.ws` payload, `.dat` with 292
  stations and 12110 rows, `.cov` payload.
- Warning: generated model has 1266 clipped topography cells because the DEM
  coverage is much smaller than the generated padded mesh. Ocean logic passed,
  but production mesh/DEM coverage should be reviewed.

Validation:

- `python -m py_compile mtvis\io_parsers.py mtvis\model_building_helpers.py mtvis\callbacks\model_building_callbacks.py mtvis\layout\main_layout.py tests\test_io_parsers.py tests\test_main_layout.py`
- `python -m pytest -q tests\test_io_parsers.py -k "aggregate_regular_surface_to_grid or positive_edge_taper or ocean or topography_air_and_ocean or covariance_to_string_writes_air_and_ocean_masks"`
  (`7 passed`)
- `python -m pytest -q tests\test_main_layout.py tests\test_app_runtime.py`
  (`6 passed`)
- `python -c "import mtvis.app; print('ok')"`
- `python tools\scan_text_encoding.py --root mtvis`

## Checkpoint 2026-07-13 - Stage 6 advanced relief panel

Implemented:

- Added advanced relief controls to the model-builder relief accordion:
  `topography-sampling-mode`, `topography-land-taper-cells`,
  `topography-ocean-mode`, `topography-ocean-resistivity`,
  `topography-air-resistivity`.
- Wired the controls into preview model rebuilding and final `.ws/.dat/.cov`
  export.
- Kept defaults aligned with existing behavior and Stage 5 sign-off:
  bilinear sampling, taper `0`, ocean `depth`, sea rho `0.3`, air rho `1e12`.
- Updated layout tests for the new controls and defaults.

Validation:

- `python -m py_compile mtvis\layout\main_layout.py mtvis\callbacks\model_building_callbacks.py mtvis\model_building_helpers.py tests\test_main_layout.py`
- `python -m pytest -q tests\test_main_layout.py tests\test_app_runtime.py`
  (`6 passed`)
- `python -c "import mtvis.app; print('ok')"`
- `python tools\scan_text_encoding.py --root mtvis`

## Checkpoint 2026-07-13 - Stage 5 ocean handling

Implemented:

- Confirmed project semantics from user: `.cov` mask `0` = air, `9` = ocean,
  `1` = normal model cell.
- Added `ocean_mode` to `build_modem_ws_model_from_stations`:
  `off`, `depth` default, `resistivity`.
- Treated `air_resistivity` and `ocean_resistivity` as resistivity values
  (`rho_air`, `rho_sea`), not conductivity/sigma.
- Clamped `air_resistivity` to at least `1e8` so existing air detection
  `res >= 1e8` remains valid.
- `off`: no ocean cells; negative relief remains normal model cells.
- `depth`: water overlap is fixed ocean mask `9`; partial cells get
  conductance-exact effective resistivity.
- `resistivity`: full water cells are fixed ocean mask `9`; partial cells are
  blended by conductivity and remain free mask `1`.
- `build_modem_ws_model_from_stations` now returns explicit
  `covariance_mask`; `.cov` export uses it when available instead of guessing
  ocean from resistivity.

Validation:

- `python -m py_compile mtvis\io_parsers.py mtvis\callbacks\model_building_callbacks.py tests\test_io_parsers.py`
- `python -m pytest -q tests\test_io_parsers.py -k "ocean or topography_air_and_ocean or covariance_to_string_writes_air_and_ocean_masks"`
  (`4 passed`)
- `python tools\scan_text_encoding.py --root mtvis`

## Checkpoint 2026-07-13 - Stage 4 footprint topography sampling

Implemented:

- Added adaptive/footprint topography sampling in `mtvis/io_parsers.py`.
- Kept `build_modem_ws_model_from_stations` default behavior as bilinear.
- Added `topography_sampling_mode` with adaptive aliases:
  `adaptive`, `footprint`, `mean`, `average`.
- Added finite-node summed-area tables for coarse model-cell footprint means;
  fine cells still use existing bilinear center sampling.
- Added optional positive-land edge taper through
  `topography_land_taper_cells`, default off and not wired into UI.
- Added focused tests in `tests/test_io_parsers.py` for coarse-cell averaging,
  fine-cell bilinear fallback, and land-only taper behavior.

Validation:

- `python -m py_compile mtvis\io_parsers.py tests\test_io_parsers.py`
- `python -m pytest -q tests\test_io_parsers.py -k "aggregate_regular_surface_to_grid or positive_edge_taper"`
  (`3 passed`)
- `python tools\scan_text_encoding.py --root mtvis`

Note:

- Full `tests\test_io_parsers.py` was attempted and reached `60 passed`, but
  failed on six pre-existing `FileNotFoundError` cases because
  `test_files/*.edi` fixtures are unavailable in this environment.

## Checkpoint 2026-06-29 - VTK/download audit

Audited nine reference-only functions.

Transferred missing behavior:

- model and station VTK downloads, using binary legacy VTK base64 payloads;
- download button enable/disable callback;
- low-memory VTK ghost-cell blanking for air/resistivity hiding;
- materialization of blanking only for unstructured profile results;
- per-axis clip clamping so an invalid axis no longer discards valid clipping
  on the other axes.

Intentionally not transferred:

- `_station_span_for_marker_size`: current
  `_characteristic_station_marker_span_from_coords` is equivalent and tested;
- `show_auto_axis_style_hints` and `_hint`: current callback populates actual
  control values and is stronger than reference placeholders; reference hint
  text is also corrupted.

Validation:

- VTK/callback/layout tests: `39 passed`.
- `py_compile`, full app import, and encoding scan passed.

Changed files:

- `mtvis/vtk_render.py`
- `mtvis/callbacks/visualization_callbacks.py`
- `mtvis/layout/main_layout.py`
- `tests/test_vtk_render.py`
- `tests/test_visualization_callbacks.py`
- `tests/test_main_layout.py`

## Checkpoint 2026-06-29 - Model-builder accordion

Implemented:

- Reorganized the model-builder controls into one 11-item `dmc.Accordion`.
- Preserved all 91 component ids in the replaced two-column region.
- Kept relief generation opt-in (`use-topography-checkbox.checked=False`).
- Moved FEMTIC mesh export into the final accordion item.
- Applied the requested section order, labels, tint backgrounds, icons, local
  field row layout, sticky right slice column, air-control size, and `.cov`
  default.
- Added and pinned `dash-iconify==0.1.2` in `requirements.txt`.

Validation:

- `python -m py_compile mtvis\layout\main_layout.py` passed.
- `python -c "import mtvis.app"` passed.
- Layout/runtime tests: `6 passed`.
- Encoding scan passed.
- Playwright/Edge at `http://127.0.0.1:8051`: 11 expandable controls,
  11 open initially, 10 after collapsing one item, no page/callback errors.

Changed files:

- `mtvis/layout/main_layout.py`
- `requirements.txt`
- `tests/test_main_layout.py`

## Checkpoint 2026-06-28 - Real-data acceptance and coordinate frames

Implemented:

- Completed acceptance on 18 SUNG EDI stations and real SUNG COP30/COP90 relief.
- Verified geographic/projected relief, decimation, fixed/custom air, and
  `.ws/.dat/.cov` generation; WS/DAT round trips preserved all cells/stations.
- Unified map and XY/XZ/YZ hover diagnostics as model-local ModEM X/Y,
  absolute UTM E/N, and latitude/longitude.
- Fixed `center_lat/lon` for custom model origins.
- Replaced station-affine/map-bbox outline fallbacks with exact inverse
  projection, densified rectangle edges, and a guard that skips geographically
  misleading huge-padding outlines.
- Added logging for preview-model and preview-map failures.

Validation:

- Browser upload/path acceptance passed before the coordinate edit: 18 EDI,
  COP30 upload, COP90 path, automatic relief-map display, no callback errors.
- Focused coordinate/relief/air/runtime tests: `31 passed`.
- `py_compile` and `python tools/scan_text_encoding.py --root mtvis` passed.
- Post-edit browser comparison was stopped because the local single-process
  development server repeatedly stalled after interrupted upload requests;
  no server traceback was produced. Final browser QA is deferred until the
  accordion step to avoid repeated heavy UI runs.

Changed files:

- `mtvis/io_parsers.py`
- `mtvis/plotly_views.py`
- `mtvis/callbacks/model_building_callbacks.py`
- `tests/test_io_parsers.py`
- `tests/test_plotly_views.py`

## Checkpoint 2026-06-28 - Relief branch merge without deferred TASKs

Implemented:

- Merged block-average relief decimation and vectorized regular-grid loading
  while preserving the current ASC converter and newer ModEM numeric parser.
- Geographic relief is rebuilt in the station EPSG; model coverage checks use
  relief bounds in that same frame. Alignment metadata is serialized into the
  preview and shown in preview/export diagnostics.
- Added configurable exact-fit air blocks, localized station/core/padding relief
  extrema, overshoot/undershoot diagnostics, preview serialization, editor UI,
  disk-path relief loading, and callback/export wiring.
- Relief map raster now uses the believed input CRS with no three-station gate
  and the fixed Surfer-derived `[-4000, 4500] m` colorscale.
- Kept `use-topography-checkbox` opt-in (`checked=False`).

Intentionally deferred:

- `TASK_accordion_ws_block.md`.
- `TASK_fix_map_coordinate_frames.md`, including local/UTM hover unification,
  exact model outlines, perimeter densification, and large-outline guards.
- Unrelated external VTK download/blanking and axis-hint functions.

Validation:

- Targeted relief/parser tests: `17 passed`.
- Helper/layout/map tests: `33 passed`.
- Full suite: `180 passed`, `6 failed` only because `test_files/*.edi` fixtures
  are absent.
- `import mtvis.app`, `py_compile`, `git diff --check`, and
  `python tools/scan_text_encoding.py --root mtvis` passed.
- Playwright/Edge smoke test at `http://127.0.0.1:8050`: default relief off,
  air editor appears when enabled, path mode toggles correctly, decimation accepts
  a new value; no callback or page errors.

## Checkpoint 2026-06-19 - Padding significant-figure rounding

Implemented:

- Verified `TASK_padding_sigfig_rounding.md` against current code: horizontal
  model-building padding still used fixed decimal rounding derived from core
  cell size, while vertical `dz` used `decimals=0`.
- Reworked `_round_positive_monotonic` so callers can request either fixed
  decimal rounding or N significant figures.
- Switched horizontal `pad_x` and `pad_y` rounding in
  `build_modem_ws_model_from_stations` to `sig_figs=3`.
- Kept vertical `dz` rounding unchanged with `decimals=0`.
- Removed the old fixed-km rounding helper and confirmed repo-wide search no
  longer finds its name.
- Added a focused regression test for the 1000 m / factor 1.35 padding series.

Changed files:

- `mtvis/io_parsers.py`
- `tests/test_io_parsers.py`
- `docs/ai/ACTIVE_AREA.md`
- `docs/ai/HANDOFF.md`

Validation:

- `python -m py_compile mtvis/io_parsers.py tests/test_io_parsers.py`
- `python -m pytest -q tests/test_io_parsers.py::test_round_positive_monotonic_sig_figs_preserves_padding_growth`
  (`1 passed`)
- `python -m pytest -q tests/test_model_building_helpers.py tests/test_io_parsers.py -k "model"`
  (`25 passed`, `2 failed` only because `test_files/125-116.edi` is missing)
- `python tools/scan_text_encoding.py --root mtvis`

## Checkpoint 2026-06-19 - Large ModEM/WS load memory and path import

Implemented:

- Confirmed the handoff issue was still current in code:
  `_take_float_tokens` built a full Python float list, `_build_rectilinear_grid`
  filled VTK cell data in a per-cell Python loop, and Visualization loading had
  no server-side path option.
- Changed `_take_float_tokens` to parse numeric tokens into a preallocated numpy
  array in bounded chunks. This keeps existing parser semantics while avoiding
  the large temporary Python float list for multi-million-cell WS models.
- Changed `_build_rectilinear_grid` to create the resistivity VTK cell array
  through `numpy_to_vtk` with `deep=True` and `VTK_FLOAT`, preserving float32 VTK
  storage and cell ordering.
- Added a Visualization load-method toggle:
  the default remains browser `dcc.Upload`; path mode shows three server-side
  path inputs for model grid, model/calculated data, and observed data.
- Extended the existing visualization load callback so path and upload inputs
  reuse the same ModEM/FEMTIC parser and runtime state paths. Only the triggered
  branch loads, so stale upload contents are not reprocessed by path actions.
- Added focused parser tests and a layout-id smoke test for the new controls.

Changed files:

- `mtvis/io_parsers.py`
- `mtvis/layout/main_layout.py`
- `mtvis/callbacks/visualization_callbacks.py`
- `tests/test_io_parsers.py`
- `tests/test_main_layout.py`
- `docs/ai/ACTIVE_AREA.md`
- `docs/ai/HANDOFF.md`

Validation:

- `python -m py_compile mtvis\io_parsers.py mtvis\layout\main_layout.py mtvis\callbacks\visualization_callbacks.py tests\test_io_parsers.py tests\test_main_layout.py tests\test_visualization_callbacks.py`
- focused parser pytest for `_take_float_tokens` and existing WS load tests:
  `4 passed`
- `python -m pytest -q tests\test_main_layout.py tests\test_visualization_callbacks.py`:
  `6 passed`
- `python -c 'import mtvis.app; print(123)'`
- `python tools/scan_text_encoding.py --root mtvis`

Remaining:

- Real large-file performance/memory still needs validation on the target
  243 MB `.ws` file.
- Browser smoke test should confirm the toggle reveals path fields and Enter or
  the path button loads a real server-side file without browser upload.

## Checkpoint 2026-06-16 - Visualization lighting/boundaries and ASC relief

Implemented:

- Added Esri ASCII grid `.asc` relief support by converting detected ASC
  headers/data to regular `x y z` text before the existing topography parser.
- Added `.asc,.ASC` to the topography upload accept filter.
- Added a focused ASC regression test for north-to-south raster orientation.
- Added closed Visualization-tab details blocks for:
  `Границы элементов` with color, line width, and opacity controls;
  `Освещение` with a master checkbox plus ambient/diffuse/specular/specular
  power material controls.
- Changed model boundary rendering from surface `edgeVisibility` to a separate
  unlit wireframe overlay. This lets boundary opacity/line width/color be
  controlled independently and avoids changing the colored surface material.
- Kept lighting disabled by default. With lighting disabled, surface material
  stays at the old color-faithful settings: ambient `1.0`, diffuse/specular
  `0.0`, and `lighting=False`.

Changed files:

- `mtvis/io_parsers.py`
- `mtvis/layout/main_layout.py`
- `mtvis/callbacks/visualization_callbacks.py`
- `mtvis/vtk_render.py`
- `tests/test_io_parsers.py`
- `tests/test_vtk_render.py`
- `docs/ai/ACTIVE_AREA.md`
- `docs/ai/HANDOFF.md`

Validation:

- `python -m py_compile mtvis\io_parsers.py mtvis\layout\main_layout.py mtvis\callbacks\visualization_callbacks.py mtvis\vtk_render.py tests\test_io_parsers.py tests\test_vtk_render.py`
- `python -m pytest -q tests\test_io_parsers.py -k topography` (`8 passed`)
- `python -m pytest -q tests\test_vtk_render.py` (`24 passed`)
- `python -c 'import mtvis.app; print(123)'`
- `python tools/scan_text_encoding.py --root mtvis`

Notes:

- A combined `tests\test_io_parsers.py tests\test_vtk_render.py` run was
  attempted before correcting the two new tests and also hit the known missing
  `test_files/*.edi` fixtures. After corrections, targeted topography and VTK
  tests pass.
- Browser visual verification is still needed for the lighting material controls
  and the separate wireframe boundary overlay on real models.
- The ASC implementation follows the requested minimal converter behavior:
  `NODATA_value` cells are skipped. Existing XYZ validation still requires a
  complete regular grid, so ASC rasters with interior NODATA holes remain a
  separate follow-up if needed.

Follow-up fix:

- Fixed a Dash VTK camera instability reproduced while changing boundary
  controls with high-resistivity cell hiding enabled.
- The visualization callback no longer sends a new `vtk-viewer.triggerRender`
  token for style-only boundary/lighting controls. Scene `children` still update,
  but the extra forced render tick is suppressed to avoid destabilizing the
  interactor/camera.
- Geometry/data controls, including high-resistivity hiding and threshold
  changes, still trigger normal rendering.
- Validation:
  `python -m py_compile mtvis\callbacks\visualization_callbacks.py tests\test_visualization_callbacks.py`;
  `python -m pytest -q tests\test_visualization_callbacks.py` (`5 passed`);
  `python -c 'import mtvis.app; print(123)'`;
  `python tools/scan_text_encoding.py --root mtvis`.

Follow-up fix:

- Fixed black off-model patches introduced by the separate element-boundary
  overlay.
- The first attempted repair, converting overlay polygons to
  `PolyData(lines=...)`, did not remove the artifacts.
- Final repair removed the second boundary actor and restored the old working
  surface-actor edge path: boundaries are rendered through `edgeVisibility` on
  the model surface itself.
- Boundary color is now set through `edgeColor`.
- Boundary opacity and line width controls were removed. True independent edge
  alpha requires a separate actor and can reintroduce the artifacts; line width
  is not reliable/effective in the current vtk.js/WebGL rendering path.
- Validation:
  `python -m py_compile mtvis\layout\main_layout.py mtvis\callbacks\visualization_callbacks.py mtvis\vtk_render.py tests\test_vtk_render.py tests\test_visualization_callbacks.py`;
  `python -m pytest -q tests\test_vtk_render.py tests\test_visualization_callbacks.py` (`29 passed`);
  `python -c 'import mtvis.app; print(123)'`;
  `python tools/scan_text_encoding.py --root mtvis`.

Follow-up simplification:

- Removed `Specular` and `Specular power` lighting controls after user
  confirmation that they do not visibly affect the current Dash VTK surface
  rendering.
- Lighting controls now expose only master enable, `Ambient`, and `Diffuse`.
- The renderer keeps `specular=0.0` when lighting is enabled.
- Validation:
  `python -m py_compile mtvis\layout\main_layout.py mtvis\callbacks\visualization_callbacks.py mtvis\vtk_render.py tests\test_vtk_render.py tests\test_visualization_callbacks.py`;
  `python -m pytest -q tests\test_vtk_render.py tests\test_visualization_callbacks.py` (`29 passed`);
  `python -c 'import mtvis.app; print(123)'`;
  `python tools/scan_text_encoding.py --root mtvis`.

## Checkpoint 2026-06-16 - ModEM 3D marker scale and cell colors

Implemented:

- Diagnosed `B:\Work\GEMRC\Projects\NE_India_modeling_ModEM_ver0`:
  `model.ws` full XY bounds are about 11340 x 11184 km, while 1674 stations
  occupy about 531 x 339 km and all stations are inside both full and core
  bounds.
- Fixed oversized 3D station markers on large padded ModEM grids by scaling
  marker glyphs from the station XY footprint when stations are available,
  falling back to model bounds only when station span is unavailable.
- Kept the diagnostic output inside `logger.info`; no new UI text or controls
  were added.
- Fixed 3D cell color smoothing for cell-data models by reading surface
  `CellData` directly and passing one scalar per surface face instead of doing
  a cell-to-point-to-cell averaging round trip.
- Added focused VTK tests for station-footprint marker span and flat cell-data
  color values.

Changed files:

- `mtvis/vtk_render.py`
- `tests/test_vtk_render.py`
- `docs/ai/ACTIVE_AREA.md`
- `docs/ai/HANDOFF.md`

Validation:

- `python -m py_compile mtvis\vtk_render.py`
- `python -m pytest -q tests\test_vtk_render.py` (`23 passed`)
- `python tools\scan_text_encoding.py --root mtvis`
- `python tools\scan_text_encoding.py --root .` still reports only the known
  pre-existing issues in `docs/ai/ENCODING_RULES.md` and
  `docs/ai/ENVIRONMENT_LIMITS.md`

Remaining:

- Browser visual check on `NE_India_modeling_ModEM_ver0/model.ws` plus
  `data.dat`: full-grid station markers should remain compact without
  requiring core crop, and high-contrast cell boundaries should look flat and
  crisp.

Короткий checkpoint без подробной спецификации.

## Done

## Checkpoint 2026-06-03 - ModEM data error-floor semantics

Implemented:

- Changed ModEM `.dat` export so the `dat-use-error-floor` checkbox controls
  floor mechanics for all exported components, not only impedance.
- For Z, floor still means input component error can raise the geometric-mean
  impedance error when enabled.
- For T and magnetic components, floor now means default absolute error is a
  minimum only when enabled; when disabled, a finite positive input component
  error is used directly, with default used only as fallback.
- Updated the generated ModEM `.dat` metadata header from
  `impedance_error_floor` to `error_floor` to reflect the broader behavior.
- `dat-use-error-ceil` remains impedance-only and is now unchecked by default in
  the model-building UI.
- Added a targeted regression test for `TX` and `MXX` floor on/off behavior.

Files changed in this checkpoint:

- `mtvis/io_parsers.py`
- `tests/test_io_parsers.py`
- `mtvis/layout/main_layout.py`
- `docs/ai/HANDOFF.md`
- `docs/ai/ACTIVE_AREA.md`

Validation done:

- `python -m py_compile mtvis\io_parsers.py`
- `python -m py_compile mtvis\layout\main_layout.py`
- `python -m pytest -q tests\test_io_parsers.py -k "build_modem_data_from_stations"`
- `python -c "import mtvis.app; print('ok')"`
- `python tools/scan_text_encoding.py --root mtvis`

Validation note:

- Full `python -m pytest -q tests\test_io_parsers.py` was attempted and failed
  only on missing `test_files/*.edi` fixtures in the current working tree; the
  targeted ModEM data export tests passed.

Still open:

- If users depend on the old metadata header key
  `impedance_error_floor`, consider either preserving it as an alias/comment or
  documenting the renamed `error_floor` field.
- UI label text could be revisited so `Error-floor T, abs` and the shared
  checkbox make the global floor behavior explicit.

## Checkpoint 2026-06-03 - FEMTIC import integration

Implemented:

- Wired copied FEMTIC loaders into visualization imports:
  `.vtk` model grid, `observe.dat`, and multi-file `result_*.csv`.
- `vis-model-dat-upload` now accepts multiple ModEM/FEMTIC model-data files;
  the ModEM single-file path is preserved by normalizing upload values to lists.
- FEMTIC result CSV coordinates are merged from loaded observed data by station
  name, both when CSV is loaded after obs and when obs is loaded after CSV.
- 3D station markers/profile auto-direction can fall back to observed data when
  model/calculated data has no coordinates.
- Air resistivity detection now uses `>= 1e8` consistently for VTK rendering
  cleanup/colorbar, covariance mask export, and topography covariance masks.
- Core clipping now starts at the first non-negative Z node when an air column
  exists above datum, and clip-to-core reframes the camera on cropped bounds.
- Pseudo-section period matching now clusters near-identical periods in log10
  space to avoid FEMTIC observe/result precision-twin rows.
- `ACTIVE_AREA.md` was updated for the FEMTIC scope.
- Follow-up UI polish:
  the visualization upload buttons now keep the restored 300 px settings column
  and show full labels through `dmc.Tooltip` on hover.

Validation done:

- `python -m py_compile mtvis\vtk_render.py mtvis\io_parsers.py mtvis\callbacks\model_building_callbacks.py mtvis\layout\main_layout.py mtvis\callbacks\visualization_callbacks.py mtvis\sections_plotting.py mtvis\femtic_vtk_loader.py mtvis\femtic_obs_loader.py mtvis\femtic_csv_loader.py`
- `python -m pytest -q tests\test_femtic_vtk_loader.py tests\test_femtic_obs_loader.py tests\test_femtic_csv_loader.py tests\test_pseudo_periods.py`
- `python -m pytest -q tests\test_vtk_render.py tests\test_io_parsers.py tests\test_visualization_callbacks.py tests\test_femtic_vtk_loader.py tests\test_femtic_obs_loader.py tests\test_femtic_csv_loader.py tests\test_pseudo_periods.py`
- `python -c "import mtvis.app; print('ok')"`
- `python tools/scan_text_encoding.py --root mtvis`
- `git diff --check -- docs/ai/ACTIVE_AREA.md mtvis/vtk_render.py mtvis/io_parsers.py mtvis/callbacks/model_building_callbacks.py mtvis/layout/main_layout.py mtvis/callbacks/visualization_callbacks.py mtvis/sections_plotting.py tests/test_vtk_render.py`
- Follow-up tooltip validation:
  `python -m py_compile mtvis\layout\main_layout.py`;
  `python -c "import mtvis.app; print('ok')"`;
  `python tools/scan_text_encoding.py --root mtvis`.

Still open:

- Browser/UI verification with real FEMTIC `.vtk`, `observe.dat`, and all
  `result_*.csv` selected together.
- Browser-check FEMTIC marker/model alignment after import-side X/Y conversion.
  Axis rule is fixed: FEMTIC file X = northing, file Y = easting; internal
  app coordinates are x = easting, y = northing.
- Tetrahedral FEMTIC `.vtk` remains unsupported by the copied loader.

## Checkpoint 2026-05-29 - observed/modelled curve viewer UI revision

Implemented:

- Renamed `observed-curves` tab to `Набл./мод. данные`.
- Reordered curve-viewer controls into data, visualization mode, station/page controls, visualization settings, scale settings, and component selection rows.
- Changed mode labels to `Один пикет`, `Выбор пикетов`, `Все пикеты`; default is now `Все пикеты`.
- Reworked the old comparison mode into selected-station grid mode with pagination.
- Added observed-only confidence intervals as Plotly error bars.
- Added figure width, log-axis exponent format, common period range, and common vertical range controls.
- Labeled impedance magnitude scale controls in internal units `[mV/km]/[nT]`; importer confirms ModEM `[V/m]/[T]` is normalized to `[mV/km]/[nT]`.

Files changed in this checkpoint:

- `docs/ai/ACTIVE_AREA.md`
- `docs/ai/HANDOFF.md`
- `mtvis/layout/main_layout.py`
- `mtvis/callbacks/analysis_callbacks.py`
- `mtvis/sections_plotting.py`
- `tests/test_sections_plotting.py`

Validation done:

- `python -m py_compile mtvis\layout\main_layout.py mtvis\callbacks\analysis_callbacks.py mtvis\sections_plotting.py`
- `python -m pytest -q tests\test_sections_plotting.py`
- `python -c "import mtvis.app; print('ok')"`
- `python tools/scan_text_encoding.py --root mtvis`

Still open:

- Browser/UI visual verification with real observed/modelled data.
- Visual tuning of dense error bars if real multi-station pages become noisy.
- Final judgement of exponent label styles for log axes in Plotly.

## Checkpoint 2026-06-02 - observed/modelled curve viewer polish

Implemented:

- `Выбор страницы` now receives a dynamic max page count and clamps current value when selected stations or stations-per-page change.
- `Формат экспоненты` now has a label and displays raw Plotly values:
  `none`, `E`, `power`, `SI`, `B`.
- The `Масштаб` block is hidden completely in `Один пикет` mode.
- Scale controls were re-laid out into stable period and vertical-scale blocks instead of one sparse grid.
- Common period ranges now include small log-scale padding so traces do not touch the axis boundary.
- Period-axis title is shown only on the bottom figure row.
- Observed-curve title and legend were moved apart in the top margin to avoid overlap on multi-row figures.

Validation done:

- `python -m py_compile mtvis\layout\main_layout.py mtvis\callbacks\analysis_callbacks.py mtvis\sections_plotting.py`
- `python -m pytest -q tests\test_sections_plotting.py`
- `python -c "import mtvis.app; print('ok')"`
- `python tools/scan_text_encoding.py --root mtvis`

Still open:

- Browser/UI verification with real data is still needed for exact spacing judgement.

## Checkpoint 2026-05-15 - inversion result analysis first pass

Implemented:

- Reworked `observed-curves` from all-stations-only output into a controlled viewer:
  single station, selected-station comparison, and paginated station grid.
- Added observed/modelled overlays using the existing loaded `obs_data` and `model_data`.
- Added component presets:
  `Rhoxy+Rhoyx+PhaseZxy+PhaseZyx`,
  `Rhoxy+PhaseZxy`,
  `Rhoyx+PhaseZyx`,
  `Tx+Ty(Re+Im)`,
  `Tx(Re+Im)`,
  `Ty(Re+Im)`,
  `|Zxx|+PhaseZxx`,
  `|Zyy|+PhaseZyy`.
- Added minimal curve controls:
  subplot height, columns, font size, line width, marker size, stations per page, page.
- Added RMS residual block similar in purpose to `mtpy` `Residual.plot_rms`:
  station RMS map/plan, RMS by period, RMS by station.
- Added `Modular_NLCG.log` upload/parser and iteration plots for:
  `rms`, `f`, `m2`, `alpha`, `lambda`, elapsed seconds.

Files changed in this checkpoint:

- `mtvis/layout/main_layout.py`
- `mtvis/callbacks/analysis_callbacks.py`
- `mtvis/sections_plotting.py`
- `mtvis/mt_data_analysis.py`
- `mtvis/app_runtime.py`
- `mtvis/app.py`
- `tests/test_mt_data_analysis.py`
- `docs/ai/ACTIVE_AREA.md`
- `docs/ai/HANDOFF.md`

Validation done:

- `python -m py_compile` for changed Python modules
- `python -m pytest -q tests\test_mt_data_analysis.py`
- `python -m pytest -q tests\test_app_runtime.py tests\test_mt_data_analysis.py`
- `python -m pytest -q tests\test_callbacks_utils.py`
- `python -c "import mtvis.app; print('ok')"`
- synthetic Plotly figure smoke test for observed/modelled curves, RMS, and NLCG log
- Dash startup/HTTP smoke test on `http://127.0.0.1:8053/`
- `python tools/scan_text_encoding.py --root mtvis`
- `git diff --check -- <changed files>`

Still open:

- Browser/UI verification with real SUNG `model.dat`, `obs.dat`, and `Modular_NLCG.log`.
- Human visual judgement of whether comparison-mode legend is too verbose for multi-component presets.
- The RMS map uses lon/lat when available, otherwise local `x/y`; it is intentionally a Plotly summary, not a basemap clone of `mtpy`.
- During HTTP smoke test a duplicate `rms-min/rms-max` id conflict with pseudo-section controls was found and fixed by renaming the new inversion controls to `inversion-rms-*`.
- Follow-up adjustment:
  observed/modelled curves now render automatically after `model.dat` / `obs.dat`
  upload status changes and after control changes. The previous manual refresh
  button was removed.
- Follow-up adjustment:
  the curve viewer supports `obs_data` only, `model_data` only, and combined
  observed/modelled overlay. If both are loaded, `obs_data` remains the primary
  station list and matched model curves are overlaid.
- MCP/UI check:
  synthetic `model.dat` and `obs.dat` were uploaded through the browser,
  observed/modelled curves rendered automatically, height control affected the
  actual Plotly graph height, RMS rendered, and synthetic `Modular_NLCG.log`
  rendered.
- MCP/UI check found and fixed a grid pagination edge case:
  when requested page exceeded max page, the viewer now clamps to the last
  available page before selecting stations and composing the title.
- Follow-up adjustment for curve readability:
  tipper presets now split ReT and ImT into separate panes,
  observed/modelled visibility checkboxes were added,
  compare mode keeps component color families distinct and uses station-specific
  shades inside those families,
  and axes use plain numeric tick formatting instead of SI prefixes where
  Plotly allows it.
- Follow-up adjustment for analysis plots:
  RMS-by-period is a grouped bar chart by period, the RMS legends are local
  annotation legends near their own bar panels, and NLCG log plots now have
  grid lines.
- Follow-up adjustment after review:
  compare mode no longer uses one color per station. Component families keep
  distinct hues (`Zxy` blue, `Zyx` red, etc.) and stations use shades within
  each family.
- Follow-up adjustment after review:
  RMS-by-period was changed from stacked line panes to a grouped bar chart by
  period, closer to the `mtpy` presentation and less visually noisy than
  overplotted lines.
- Follow-up adjustment after review:
  observed curve axes now use Plotly `~g` numeric formatting to trim trailing
  zeroes, and the RMS block uses local annotation legends near the period and
  station-summary bar panels instead of one shared legend.
- Final state before handoff:
  manual curve refresh is removed, curves auto-render from the existing
  observed/modelled uploads, model-only and obs-only views are allowed,
  Plotly height is controlled by subplot height with `responsive=False`, and
  only the bottom subplot in each station block keeps the period axis title.

Risks:

- `observed-curves` now has more controls and more callback inputs; browser check is needed for the exact dmc component behavior.
- Large projects should use the grid pagination controls instead of trying to render all stations on one page.
- Real SUNG data should still be used for final visual tuning of RMS local
  legends and subplot spacing.

- topo-aware export path для ModEM выделен и документирован
- созданы отдельные docs для:
  scope,
  feature spec,
  mtpy reference,
  validation
- обычные stable maps (`REPO_MAP`, `DASH_CORE`) очищены от feature-specific detail
- в UI убран термин `topo-aware` из пользовательских текстов
- после импорта `XYZ` добавлены отдельные статусы:
  покрытие станций,
  покрытие текущей сетки,
  предупреждение про крайние значения файла вне покрытия
- генерация с учетом рельефа и глубин теперь блокируется,
  если файл не покрывает станции
- подтверждено, что различие положения ocean в raw `.ws` и raw `.cov`
  объясняется north-axis flip, а не ошибкой маски
- текущая карта `model-building` расширена без новой архитектуры:
  добавлены границы покрытия файла рельефа,
  всей сетки модели
  и ядра сетки на той же географической карте
- старт карты скорректирован:
  временный внешний contour на первом draw убран,
  начальный фокус снова на ядре сетки
- в карту добавлен включаемый слой `Рельеф и глубины`
  на основе regular `XYZ`,
  выключенный по умолчанию
- relief-layer уже донастроен по читаемости:
  более контрастная палитра,
  более плиточный вид,
  менее агрессивный downsample
- отдельный runtime-fact:
  `square` symbol в текущем `Scattermap` оказался ненадёжным,
  давал невидимые маркеры при живых hover,
  поэтому от него отказались
- visibility-regression relief-layer закрыт:
  hover без видимых маркеров был связан с marker symbol,
  а не с потерей topo data или поломкой callback chain

## Not Closed

- нет финальной проверки через реальный запуск полученных topo-aware файлов в ModEM
- offshore station `z` ещё не подтверждён рабочим примером
- topo coverage по краям mesh не идеален
- не решено,
  нужен ли отдельный contour-layer поверх текущего raster-like слоя

## Main Risks

- смешение local `x/y` и absolute projected `E/N`
- ложное ощущение корректности без ModEM runtime check
- silent damage при проблемах кодировки, если нарушить `ENCODING_RULES.md`
- без карты в `model-building` пользователю трудно понять,
  как topo coverage соотносится с текущей сеткой
- при добавлении raster легко перегрузить карту,
  если сделать его слишком контрастным или включённым по умолчанию
- текущий relief-layer является raster-like представлением через цветную сетку,
  а не полноценным геопривязанным image overlay

## Checkpoint 2026-05-03

Done:

- Fixed topo air-cap generation: added topography layers now sum to the actual relief range instead of rounding sea-level depth up to a full first vertical cell.
- Simplified 3D hide-air logic: visualization now treats only fixed `1.0e12` resistivity as air, while keeping top-connected filtering to avoid removing deep high-resistivity bodies.
- Updated model-building cell summary: total cells now show total, base grid, and cells added by topography layers.
- Kept final depth display as depth below zero only; topography-added layers are excluded from the depth value.
- Fixed Dash dependency cycle by separating topography XYZ import from model-coverage metadata refresh.

Files changed in this checkpoint:

- `mtvis/io_parsers.py`
- `mtvis/vtk_render.py`
- `mtvis/model_building_helpers.py`
- `mtvis/callbacks/model_building_callbacks.py`
- `mtvis/layout/main_layout.py`
- `tests/test_io_parsers.py`
- `tests/test_vtk_render.py`
- `tests/test_model_building_helpers.py`

Still open:

- Real ModEM runtime validation of generated topo-aware `.ws/.cov/.dat` remains not closed.
- Browser/UI visual confirmation after the dependency-cycle fix was not performed in this checkpoint.
- Offshore station `z` convention remains unresolved.

Risks:

- The topography preview now depends on uploaded topography when the topo checkbox is enabled; coverage metadata refresh is intentionally split from grid import to avoid cycles.
- The first topography-added layer can be a thin residual layer; this is expected but may look unusual in layer-by-layer UI inspection.
- Shell output for Russian docs may show mojibake; avoid full-file rewrites.

Next minimal step:

- Start the app and verify the model-building tab with a real XYZ upload: no dependency-cycle error, cell summary split is visible, final depth excludes topography-added layers, and map coverage stats still refresh.

## Checkpoint 2026-05-12

Done:

- Fixed visualization color range calculation so fixed air resistivity `1.0e12` is excluded from auto min/max.
- Changed visualization color-range fallback from `1..1000` to `1..10000`.
- Kept VTK coloring in log10 space, but made the matplotlib colorbar show linear resistivity labels in `Ом·м`.
- Made color range inputs and slider sync tolerate user-entered ranges outside the current model-derived range.
- Added pretty rounding for color range values:
  thousands to tens,
  values above one to integers,
  subunit values to compact decimals.
- Replaced ugly colorbar tick labels like `777.174` with nice physical ticks:
  decades for wide ranges,
  and `1/2/5 × 10^n` ticks for narrower ranges.
- Updated colorbar tick selection again so range endpoints are included by default,
  while internal ticks are still chosen from nice log-scale values and thinned by log spacing.
- Internal ticks too close to range endpoints are suppressed with `endpoint_gap = 0.12`
  in `log10` space, roughly a `×1.32` multiplicative distance.

Files changed in this checkpoint:

- `mtvis/vtk_render.py`
- `mtvis/app_runtime.py`
- `mtvis/callbacks/visualization_callbacks.py`
- `mtvis/callbacks/colorbar_callbacks.py`
- `mtvis/callbacks_utils.py`
- `mtvis/layout/main_layout.py`
- `tests/test_vtk_render.py`
- `tests/test_callbacks_utils.py`

Validation done:

- `python -m pytest -q tests\test_vtk_render.py`
- `python -m pytest -q tests\test_callbacks_utils.py`
- targeted `py_compile` checks for changed modules
- `python -c "import mtvis.app; print('ok')"`
- `python tools/scan_text_encoding.py --root mtvis`

Still open:

- Browser/UI confirmation of the visualization tab was not performed in this checkpoint.
- Colorbar tick density may need a visual pass on very narrow or unusual resistivity ranges.
- Very wide ranges can still require a visual judgement call on which decade ticks to skip.

Risks:

- The visible colorbar ticks are now intentionally "nice" ticks, not necessarily exact range endpoints.
- Manual color range input is rounded outward after debounce; this improves readability but may surprise users expecting exact typed values.
- The `endpoint_gap = 0.12` threshold is heuristic and may need tuning after browser review on real models.

Next minimal step:

- Run the Dash app, load a real `.rho/.ws` model with air cells, and verify:
  color range ignores air,
  manual min/max stays editable,
  and the colorbar labels are visually clean.

## Checkpoint 2026-05-13

Done:

- Fixed pseudo-section station pairing so `model.dat` and `obs.dat` are no longer matched only by exact station name.
- Added coordinate-based station matching in local ModEM `x/y` with a small tolerance.
- Preserved strict failure for unsafe cases:
  unmatched model stations or ambiguous coordinate matches stop plotting with an error status.
- Truncated/different station names are now accepted when local coordinates match.
- Pseudo-section status now reports useful name mismatch diagnostics in the existing status area under the button.
- Removed the user-facing warning about sparse period/component cells; missing periods are represented as gaps without noisy status text.
- Fixed `Rho/Ph + RMS` mode for the same real files by computing RMS on the already matched station pairs.
- Kept `InversionAnalysis` compatible with coordinate-based pairing so standalone RMS paths no longer depend on exact station names.

Files changed in this checkpoint:

- `mtvis/station_matching.py`
- `mtvis/sections_plotting.py`
- `mtvis/callbacks/analysis_callbacks.py`
- `mtvis/mt_data_analysis.py`
- `tests/test_sections_plotting.py`
- `tests/test_mt_data_analysis.py`

Validation done:

- `python -m pytest -q tests\test_sections_plotting.py tests\test_mt_data_analysis.py tests\test_app_runtime.py`
- targeted `py_compile` checks for changed modules
- `python -c "import mtvis.app; print('ok')"`
- `python tools/scan_text_encoding.py --root mtvis`
- Manual non-browser reproduction on:
  `Modular_NLCG_048.dat` + `data.dat`
  for regular pseudo-sections and `Rho/Ph + RMS`.

Still open:

- Browser/UI confirmation after Dash restart was not performed in this checkpoint.
- The coordinate match tolerance is currently fixed at `1e-3 km`.
- The `.rho` grid was not needed for this isolated pseudo-section/RMS reproduction.

Risks:

- If two stations are closer than the coordinate tolerance, matching may become ambiguous and intentionally stop plotting.
- If future datasets have coordinate rounding larger than `1e-3 km`, the tolerance may need to become configurable or adaptive.
- RMS arrays can contain `NaN` for components with no overlapping periods; Plotly will show gaps.

Next minimal step:

- Restart Dash, load the same `.rho`, model `.dat`, and obs `.dat`, then verify in the browser:
  regular pseudo-sections,
  `Rho/Ph + RMS`,
  and the status message under the pseudo-section button.

## Checkpoint 2026-05-13 Visualization UI/Colormaps

Done:

- Applied sections 1-11 from external visualization task plan.
- Removed the old visualization tab title.
- Replaced `field-dropdown` UI with a single checklist option:
  `Раскрасить по УЭС`.
- Updated visualization upload defaults:
  field coloring on,
  edges off,
  axes on,
  colormap inversion on,
  profile cut inversion off.
- Removed the zombie callback that disabled `colormap-dropdown`.
- Added `mtvis/vtk_color_maps.py` with RGBPoints for the 9 allowed vtk.js presets.
- Updated VTK visualization coloring:
  default colormap is now `jet`,
  3D colormap inversion mirrors scalar values instead of swapping `colorDataRange`,
  matplotlib colorbar uses the same vtk.js preset colors and `LogNorm`.
- Preserved the local "nice" matplotlib colorbar ticks:
  `_nice_resistivity_colorbar_ticks(...)` still chooses readable physical
  values and `_format_resistivity_tick(...)` keeps labels like
  `0.079, 1, 10, 100, 1000, 7740` instead of forcing mathtext `10^n`.
- Minor ticks are kept as unlabeled log-scale marks via `NullFormatter()`;
  matplotlib minor labels like `3 × 10^3` are intentionally suppressed so the
  scale uses one label style.
- Kept the existing color-range behavior for air:
  `_coerce_resistivity_color_range(...)` already excludes fixed `1.0e12`
  air values from auto min/max.
- Did not keep the external plan's extra `rho >= 1e9` clipping,
  because it is broader than the existing documented behavior and could hide
  real high-resistivity values.

Files changed in this checkpoint:

- `mtvis/layout/main_layout.py`
- `mtvis/callbacks/visualization_callbacks.py`
- `mtvis/vtk_render.py`
- `mtvis/vtk_color_maps.py`
- `docs/ai/HANDOFF.md`

Validation done:

- `python -m py_compile mtvis\layout\main_layout.py`
- `python -m py_compile mtvis\callbacks\visualization_callbacks.py`
- `python -m py_compile mtvis\vtk_render.py`
- `python -m py_compile mtvis\vtk_color_maps.py`
- `python -m pytest -q tests\test_vtk_render.py`
- `python -m pytest -q tests\test_app_runtime.py tests\test_vtk_render.py`
- `python -m pytest -q tests\test_callbacks_utils.py`
- `python -c "import mtvis.app; print('ok')"`
- direct `make_matplotlib_cmap(...)` check for all 9 presets
- `python tools/scan_text_encoding.py --root mtvis`
- `git diff --check -- mtvis/layout/main_layout.py mtvis/callbacks/visualization_callbacks.py mtvis/vtk_render.py mtvis/vtk_color_maps.py`

Still open:

- Browser/UI confirmation was performed on the real SUNG file set via Dash on
  `http://127.0.0.1:8051` with debug/hot reload disabled.
- Tested files:
  `Modular_NLCG_048.rho`,
  `Modular_NLCG_048.dat`,
  `data.dat`.
- Confirmed after upload:
  model dimensions `156×79×119`,
  `1426620` source cells,
  rendered colored cells `104182` with hidden air,
  `18` stations,
  color range `0.079 - 7740 Ом·м`.
- Confirmed UI defaults after upload:
  field coloring on,
  edges off,
  axes on,
  hidden-air on,
  colormap inversion on,
  profile-cut inversion off.
- Confirmed `Раскрасить по УЭС` toggles to neutral mode and back without
  callback/JS errors.
- Confirmed the dropdown exposes all 9 expected colormap names.
- Confirmed `nic_Edge` can be selected through the UI, updates the legend,
  renders a visible VTK canvas and a matplotlib side colorbar image.
- Confirmed colormap inversion and hidden-air toggles update without
  callback/JS errors.
- Fixed visualization upload state handling after browser review:
  loading `model.dat` or `obs.dat` no longer reprocesses the already uploaded
  `.rho/.ws` content and no longer resets model controls such as clipping,
  color range, field coloring, edges, axes, hidden-air, or colormap inversion.
- Added `profile-stations-info.children` as a visualization render trigger so
  station markers can appear after `.dat` upload without pretending that the
  model grid changed.

Still open:

- Full visual judgement of "all 9 presets are never one-color" was not
  performed manually one by one; only dropdown presence and representative
  `nic_Edge`/`jet` UI switching were checked.
- The external plan expected unchecking "Скрыть ячейки воздуха" to stretch the
  displayed range to `1e11..1e12`. On this dataset/current implementation the
  displayed slider/legend range remained `0.079 - 7740 Ом·м`; this matches the
  existing documented fixed-air exclusion behavior but differs from that plan
  checklist item.
- Need final human visual judgement of cube/colorbar color agreement during a
  live browser run.
- Need browser re-check of the latest `.dat` upload fix:
  load `.rho`, change a model control, then load `model.dat`/`obs.dat` and
  confirm the control is preserved while stations appear.

Risks:

- Existing working tree had many unrelated dirty files before this checkpoint; only the files listed above belong to this task.
- The global `git diff --check` still reports a pre-existing trailing whitespace warning in `mtvis/callbacks/model_building_callbacks.py`.

Next minimal step:

- Start Dash, load the real SUNG `.rho`, change one or two model controls,
  then load `model.dat` and `obs.dat` and verify:
  controls are preserved,
  stations appear,
  and the matplotlib colorbar shows only the intended major labels plus
  unlabeled minor ticks.

## Next Minimal Step

Если понадобится следующий шаг по карте:

1. решить, нужен ли отдельный contour-layer
2. если нужен, сделать его отдельным toggle
3. если contour-layer не нужен, донастроить текущий raster-style:
   opacity,
   colorscale,
   плотность ячеек

## Checkpoint 2026-06-02 nRMS

Implemented:

- Added a separate `nRMS` tab and moved the standalone inversion RMS/NLCG analysis UI out of `observed-curves`.
- Added nRMS controls for figure width/height, map symbol size/spacing, color scale, panel selection, exponent format, station summary mode, map period mode, period aggregation, and subplot spacing.
- Added map period controls: `Все периоды` by default, or one selected period from the loaded observed periods with a numeric period index for arrow stepping.
- Removed the manual `Построить nRMS` button; nRMS now auto-builds when the `nRMS` tab is active and both `obs.dat` and `model.dat` are loaded, then updates on control changes.
- Revised nRMS/NLCG graph sizing to match the working observed-curves pattern:
  centered outer wrapper with percent width and non-responsive Plotly graph using figure height.
- Added visible `Формат экспоненты` label for nRMS-by-period labels.
- Removed temporary horizontal/vertical spacing controls from the nRMS UI.
- Fixed NLCG long y-axis labels by wrapping label text and increasing plot margins/title standoff.
- Switched nRMS and NLCG `dcc.Graph` back to responsive sizing with explicit CSS height to fix the first render in the hidden tab.
- Replaced map station label text trace with angled annotations to reduce label collisions.
- Corrected nRMS-by-period bars back to a categorical bar axis with manually formatted period labels.
  Plotly numeric log axes make bar widths collapse by period coordinate, so `Формат экспоненты` is now applied to category labels instead.
- Moved angled map station annotations back above the station centers instead of offsetting them far to the side.
- Reworked nRMS legend composition:
  map component legend is hidden because marker color encodes nRMS via the colorbar,
  map colorbar is placed next to the map subplot,
  and RMS bar panels use local annotation legends attached to their own subplot domains.
- Updated nRMS component bar palette and changed TF summary colors to a teal/rose pair.
- Reordered the top nRMS control block into stable rows:
  panel selector,
  nRMS/color scale,
  figure/map symbol sizing,
  exponent/period/station summary modes,
  map mode plus station-label toggle,
  and one-period controls on a conditional row.
- Added RMS station summary mode switch:
  transfer-function summary (`Z summary`, `Tipper summary`) or per-component bars.
- Changed RMS-by-period default aggregation to decade averages, with an option for every period.
- Updated `Modular_NLCG.log` plots:
  panel titles removed,
  y-axis labels renamed,
  x-axis titles shown only on the bottom row,
  x axes start at iteration 1,
  nRMS y-axis starts at 0,
  `f`, `m2`, and `lambda` use log y-scale,
  axes are visibly framed,
  figure width/height controls added,
  and `показывать только nRMS` added.

Files changed in this checkpoint:

- `docs/ai/ACTIVE_AREA.md`
- `docs/ai/HANDOFF.md`
- `mtvis/layout/main_layout.py`
- `mtvis/callbacks/analysis_callbacks.py`
- `mtvis/sections_plotting.py`
- `mtvis/app_runtime.py`

Validation:

- `python -m py_compile mtvis\layout\main_layout.py mtvis\callbacks\analysis_callbacks.py mtvis\sections_plotting.py mtvis\app_runtime.py`
- `python -m pytest -q tests\test_mt_data_analysis.py tests\test_sections_plotting.py`
- `python -c "import mtvis.app; print('ok')"`
- synthetic Plotly smoke test for `create_inversion_rms_plotly` and `create_nlcg_log_figure`
- `python tools/scan_text_encoding.py --root mtvis`

Notes and remaining checks:

- nRMS calculation formula was not changed. Current code uses the same formula in `sections_plotting.py` and `InversionAnalysis`: `sqrt(|obs-model|^2 / (2 * err^2))`, matching stations by XY and periods by close numeric equality.
- Parser currently visualizes the final `with:` values after `Completed NLCG iteration`, not the earlier `STARTLS` values. This confirms which `rms` and `alpha` fields are plotted by the current app.
- Browser/UI verification with real SUNG `obs.dat`, `model.dat`, and `Modular_NLCG.log` is still needed for final legend/layout tuning.
- Exact parity with local `mtpy` figures still needs side-by-side comparison using the local notebook/environment.

## Checkpoint 2026-06-02 nRMS Plotly State

Implemented:

- Fixed nRMS range/color-scale state drift after changing `nRMS min/max` and then clicking inside the Plotly figure.
- `create_inversion_rms_plotly` now:
  - sets map marker color scaling with `cauto=False` plus explicit `cmin/cmax`,
  - sets nRMS bar-panel y-axes with explicit `range` and `autorange=False`,
  - sets `layout.uirevision` from `rms_min`, `rms_max`, and color scale so Plotly discards stale client axis/color state when limits change.
- The nRMS `dcc.Graph` is now a stable layout component:
  the callback updates only its `figure` and `style`, plus a separate message block.
  This avoids replacing the whole graph container on every `nRMS min/max` change,
  which could reset scroll position and leave stale Plotly client state visible.
- Plotly double-click reset was intentionally left enabled; it is not the failure mode.
- Added a regression test that verifies changed nRMS limits produce a changed `uirevision`, fixed nRMS y-axis ranges, and non-auto map color scaling.

Files changed in this checkpoint:

- `mtvis/sections_plotting.py`
- `mtvis/callbacks/analysis_callbacks.py`
- `mtvis/layout/main_layout.py`
- `tests/test_sections_plotting.py`
- `docs/ai/HANDOFF.md`

Validation:

- `python -m py_compile mtvis\layout\main_layout.py mtvis\callbacks\analysis_callbacks.py mtvis\sections_plotting.py`
- `python -m pytest -q tests\test_sections_plotting.py`
- `python -c "import mtvis.app; print('ok')"`
- `python tools/scan_text_encoding.py --root mtvis`

## Checkpoint 2026-06-02 nRMS Period/Station Gap

Implemented:

- Added dynamic vertical spacing for nRMS layouts where `nRMS по периодам` is stacked above `nRMS summary по станциям`.
- The larger gap applies only in `Каждый период` mode, where long period category labels need extra room.
- The spacing is based on figure height and keeps a minimum visual gap between the two panels instead of using one fixed normalized value.
- Added a regression test for the period/station subplot domain gap at small figure height.

Files changed in this checkpoint:

- `mtvis/sections_plotting.py`
- `tests/test_sections_plotting.py`
- `docs/ai/HANDOFF.md`

Validation:

- `python -m py_compile mtvis\sections_plotting.py`
- `python -m pytest -q tests\test_sections_plotting.py`
- `python -c "import mtvis.app; print('ok')"`
- `python tools/scan_text_encoding.py --root mtvis`

## Checkpoint 2026-06-03 nRMS Bubble Map Modes

Implemented:

- Kept the existing nRMS map mode with component-offset square markers.
- Added `Тип карты nRMS` control with three modes:
  `Компоненты рядом`,
  `Компонента кругами`,
  `Карты по компонентам`.
- Added `Компонента карты` control for the single-component bubble map mode.
- Added shared bubble controls on the bottom nRMS settings row:
  `Радиус круга` and `Прозрачность`.
- `Компонента кругами` draws one selected component as station-centered circles.
- `Карты по компонентам` draws six small maps (`Zxx`, `Zxy`, `Zyx`, `Zyy`, `Tx`, `Ty`) with the same circle radius/opacity and a shared color scale.
- In component small-multiple mode, station labels are shown only on the first mini-map to avoid recreating the overlap problem.
- Bubble maps are discrete station-centered visualizations; no interpolation is introduced.

Files changed in this checkpoint:

- `docs/ai/ACTIVE_AREA.md`
- `docs/ai/HANDOFF.md`
- `mtvis/layout/main_layout.py`
- `mtvis/callbacks/analysis_callbacks.py`
- `mtvis/sections_plotting.py`
- `tests/test_sections_plotting.py`

Validation:

- `python -m py_compile mtvis\layout\main_layout.py mtvis\callbacks\analysis_callbacks.py mtvis\sections_plotting.py`
- `python -m pytest -q tests\test_sections_plotting.py`
- `python -c "import mtvis.app; print('ok')"`
- `python tools/scan_text_encoding.py --root mtvis`

## Checkpoint 2026-06-03 nRMS Compact Bubble Mini-Maps

Implemented:

- Tightened `Карты по компонентам` mini-map layout so the six component maps behave like one compact map block.
- Reduced horizontal spacing between component mini-maps.
- Reduced vertical spacing between the two mini-map rows to leave mainly room for component titles.
- In component mini-map mode, x tick labels/titles are shown only on the bottom row and y tick labels/titles only on the left column.
- Shortened the shared colorbar for compact mini-map mode.

Files changed in this checkpoint:

- `mtvis/sections_plotting.py`
- `tests/test_sections_plotting.py`
- `docs/ai/HANDOFF.md`

Validation:

- `python -m py_compile mtvis\sections_plotting.py`
- `python -m pytest -q tests\test_sections_plotting.py`
- `python -c "import mtvis.app; print('ok')"`
- `python tools/scan_text_encoding.py --root mtvis`

Follow-up:

- Component mini-map mode now uses weighted subplot columns when period/station panels are also shown:
  the three mini-map columns together occupy roughly the same width as the former single map,
  and the right period/station column keeps roughly the same width as in single-map mode.
- Mini-map vertical spacing was reduced further so the two component rows sit closer together.
- Later follow-up changed the app-level rendering for this case:
  when `Карты по компонентам` and right-side period/station panels are both visible,
  the callback now renders two independent stable `dcc.Graph` components.
  The left graph contains only component mini-maps; the right graph contains only period/station panels.
  This keeps the right-side charts' layout independent from map colorbar, map axes, and mini-map spacing.
- Split rendering now uses a 60/40 width ratio: component mini-maps on the left, period/station panels on the right.
- nRMS station labels are now disabled by default.
- In map one-period mode, the map vertical axis title remains `Latitude`/`Y`; the selected period is no longer appended to the axis title.
- Bubble map default radius is now 12, and bubble markers have no outer outline.

Additional validation:

- `python -m pytest -q tests\test_sections_plotting.py`
- `python -m py_compile mtvis\layout\main_layout.py mtvis\callbacks\analysis_callbacks.py`
- `python -c "import mtvis.app; print('ok')"`

## Stop Checkpoint 2026-06-03 nRMS Map UI

Implemented:

- nRMS map now has three render modes:
  component-offset symbols,
  selected-component bubbles,
  and component bubble mini-maps.
- Bubble controls are available in the lower nRMS settings row:
  selected component, circle radius, and opacity.
- Component mini-maps can render independently from the right-side period/station charts.
  This keeps the right charts' spacing and labels independent from map axes/colorbar layout.
- Split mini-map rendering uses a 60/40 width ratio.
- Station labels are disabled by default.
- One-period map mode no longer appends the selected period to the vertical map axis title.
- Bubble default radius is 12 and bubble markers have no outline.

Code files changed in this stage:

- `mtvis/layout/main_layout.py`
- `mtvis/callbacks/analysis_callbacks.py`
- `mtvis/sections_plotting.py`
- `tests/test_sections_plotting.py`

Docs updated:

- `docs/ai/ACTIVE_AREA.md`
- `docs/ai/HANDOFF.md`

Remaining:

- Browser/UI visual review with real data is still needed for final judgement of the 60/40 split, bubble radius/opacity defaults, and colorbar placement.
- Exact parity with `mtpy` figures remains a separate comparison task.

Risks:

- Dense station clusters can still overlap in bubble modes if radius is too high; this is now user-controlled.
- Split rendering means nRMS map and right-side panels are separate Plotly figures in one visual row, so export/screenshot behavior is per-figure rather than one combined image.

Next minimal step:

- Run the nRMS tab with real `obs.dat`/`model.dat`, compare the three map modes at default settings, and tune only radius/opacity/split ratio if visual review shows a clear issue.
# Handoff 2026-06-12 - Visualization, 2D slices, convergence files

Implemented:

- Visualization tab:
  - added render-time high-resistivity cell hiding with default threshold
    `rho >= 300 Ohm*m`;
  - kept existing top-connected air-cell hiding separate from the new threshold
    filter;
  - renamed custom VTK axis labels to `Y, km`, `X, km`, `Z, km`;
  - moved custom axis edge config to explicit VTK edges
    `x=back_bottom`, `y=left_bottom`, `z=back_left`;
  - added manual axis overrides for label size, tick-label size, tick length,
    label offset, and X/Y/Z tick steps;
  - changed the resistivity colorbar title to `rho, Ohm*m` using Greek/symbol
    glyphs in the rendered label.
- 2D slices:
  - added max-depth control; blank value uses the same core-depth logic as the
    visualization core crop;
  - added enabled-by-default `Hide air cells`, using the Visualization
    top-connected air mask behavior rather than the `rho >= 300` threshold.
- RMS/convergence:
  - added FEMTIC `.cnv` parser for `Iter# Retrial# Alpha Damp Roughness Misfit
    RMS ObjFunc`;
  - the `.cnv` parser now maps values by header names, so variants with extra
    columns such as `Beta`, `Beta1`, `Beta2`, `Distortion`, `Gain`, and
    `Rotation` import through the same graph path;
  - made convergence upload accept multiple same-type files (`.log` or `.cnv`);
  - mixed `.log + .cnv` batches are rejected in the first pass;
  - multi-file plots use file-based colors and legends;
  - FEMTIC `.cnv` legend labels can optionally use alpha values.

Changed files:

- `mtvis/app.py`
- `mtvis/app_runtime.py`
- `mtvis/mt_data_analysis.py`
- `mtvis/sections_plotting.py`
- `mtvis/vtk_render.py`
- `mtvis/callbacks/analysis_callbacks.py`
- `mtvis/callbacks/visualization_callbacks.py`
- `mtvis/layout/main_layout.py`
- `mtvis/layout/slice_tab_layout.py`
- `tests/test_mt_data_analysis.py`
- `tests/test_vtk_render.py`
- `docs/ai/ACTIVE_AREA.md`
- `docs/ai/HANDOFF.md`

Validation:

- `python -m py_compile mtvis\mt_data_analysis.py mtvis\sections_plotting.py mtvis\app_runtime.py mtvis\callbacks\analysis_callbacks.py mtvis\callbacks\visualization_callbacks.py mtvis\vtk_render.py mtvis\layout\main_layout.py mtvis\layout\slice_tab_layout.py mtvis\app.py`
- `python -m pytest -q tests\test_mt_data_analysis.py tests\test_vtk_render.py tests\test_sections_plotting.py`
- `python -c "import mtvis.app; print('ok')"`
- `python tools/scan_text_encoding.py --root .`

Remaining checks for the user:

- visual confirmation that the custom 3D axes are on the requested lower
  south/west faces for the current default camera;
- visual confirmation that Z-axis tick labels and title face the camera well
  enough after the `back_left` rotation;
- decide whether the high-resistivity filter should be enabled by default for
  all models, because it can hide real resistive structures above 300 Ohm*m;
- verify 2D slice max-depth auto value against the existing core-crop button on
  real models;
- verify FEMTIC `.cnv` alpha legend labels on real multi-alpha result folders.

Follow-up fixes 2026-06-12:

- `rho >= threshold` hiding is unchecked by default.
- Custom axis controls are now under a closed `Axis settings` details block.
- Axis controls are populated with the current auto values for the loaded model.
- Display `X tick step` now maps to the internal northing/Y axis; display
  `Y tick step` maps to the internal easting/X axis.
- Fractional tick labels use compact float formatting instead of `int()`, so
  `0.5` steps no longer collapse to duplicate integer labels.
- Tick labels are shifted by estimated text width so their centers align better
  with tick marks.
- The display Y axis edge moved to the opposite bottom face; Z text orientation
  was restored.
- The colorbar title now uses matplotlib mathtext for `rho, Ohm*m` to avoid a
  missing-glyph square for the multiplication dot.
- `Axis label offset` now acts as a direct model-coordinate distance rather
  than being scaled/clamped by the old adaptive helper.
- Axis control defaults are recomputed from current clipped bounds when clip
  fields or the core-crop trigger change.
- Custom axis titles and tick labels are now centered by their generated VTK
  text bounds against the real target coordinate, not by text-length heuristics.

Follow-up fixes 2026-06-12, heatmap:

- Profile heatmap no longer reserves a fixed 3 km band above the surface; the
  station marker band is a small depth-relative padding.
- `find_n_perpendicular_cells()` now returns complete `cell1/cell2` metadata
  for `single_neighbor` and `single_fallback`; consumers no longer substitute
  profile-point coordinates.
- Profile heatmap uses Dash/Plotly responsive sizing: graph height is 70% of
  the 2D-slice container and the figure layout is autosized.
- Physical 1:1 X/Y scaling is preserved with `xaxis.scaleanchor = "y"` /
  `scaleratio = 1`, with X constrained by domain so wide containers should
  shrink plot domain instead of expanding X data range.
- Manual profile samples are trimmed around the first/last projected stations
  in the corridor with half-sample padding; distances are rebased after
  trimming so the visible section starts from zero.
- Profile heatmap traces use cell-center coordinates, and X range is derived
  from Plotly-inferred heatmap boundaries to avoid edge/center mismatch on
  uneven cell widths.
- For manual profile heatmaps, final X range is clipped to first/last valid
  heatmap column centers and intersected with first/last projected station
  positions to suppress edge-padding tails.
- Added focused tests for station-span trim and Plotly heatmap boundary math.
- Validation: `python -m py_compile mtvis\sections_plotting.py tests\test_sections_plotting.py`;
  `python -m pytest -q tests\test_sections_plotting.py`;
  `python tools/scan_text_encoding.py --root mtvis`.
- Remaining user-side check: visually confirm on the real
  `Modular_NLCG_047.rho/.dat` profile that the right-side blank gap is gone;
  if Plotly still expands the range, next minimal step is CSS/layout sizing of
  the graph width from `x_range / y_range`.

## Stop Checkpoint 2026-06-12 - FEMTIC/UI polish and 2D depth axis

Implemented:

- nRMS `Каждый период` now matches FEMTIC observed/result periods with small
  precision differences by grouping period values with the existing log-space
  tolerance instead of relying on exact float keys.
- Added Russian/English label keys and wired them into the Visualization,
  nRMS, and 2D-slice layout builders for:
  high-resistivity hiding, axis settings, axis label/tick controls,
  FEMTIC alpha legend naming, `Max depth`, and `Hide air cells`.
- Removed the 2D-slice `Max depth` helper text
  `Empty value uses the core-crop depth`.
- Rounded the auto-filled 2D-slice `Max depth` value to one decimal place.
- Fixed FEMTIC 2D profile depth normalization for real `.vtk` grids whose Z
  edges contain an air/above-surface part before `0`:
  e.g. `[-114.681, ..., 0.0, ..., 126.625]` now renders as depth
  `0 .. 126.625 km` and uses only cells below the zero surface for the profile
  heatmap. This addresses station markers and the top Z axis appearing near
  `-118 km`.

Code files changed in this stage:

- `mtvis/app.py`
- `mtvis/layout/main_layout.py`
- `mtvis/layout/slice_tab_layout.py`
- `mtvis/callbacks/analysis_callbacks.py`
- `mtvis/sections_plotting.py`
- `tests/test_sections_plotting.py`

Validation:

- `python -m py_compile mtvis\sections_plotting.py tests\test_sections_plotting.py`
- `python -m pytest -q tests\test_sections_plotting.py` (`20 passed`)
- `python tools/scan_text_encoding.py --root mtvis`
- Real FEMTIC file spot-check:
  `B:\Work\GEMRC\Projects\SUNG-AMT-3D-inputs_ver1\FEMTIC\ver1_Z-W_1000Ohmm\res\sung_iter7\result_0_iter7.vtk`
  has source Z range `-114.681 .. 126.625 km`, nearest surface `0.0`,
  and the updated helper returns depth `0 .. 126.625 km` with cell indices
  starting at the zero-surface layer.
- `python -c "import mtvis.app; print('ok')"`

Remaining:

- User-side app restart is required after code changes; Dash may otherwise keep
  old callback/layout code.
- Browser/UI visual confirmation is still needed on the real FEMTIC folder to
  confirm 2D station markers and the profile top are now at depth `0`.
- 3D Z-axis title still needs a final decision: the current issue is visual
  offset of the rotated text bounding box, not only `z_label_offset`.

Risk:

- FEMTIC Z normalization intentionally drops above-surface/air cells for 2D
  profile heatmaps when the surface node is inside the Z array. This is correct
  for depth plots, but should be visually checked on any dataset where negative
  Z values are not air/elevation.
- Z-axis title offset in 3D should be fixed with bounding-box edge alignment if
  a precise visual offset is required; manual `label_scale` constants are a
  brittle tuning path.

Next minimal step:

- Restart the app, load the real `sung_iter7` FEMTIC files, and verify the 2D
  slice top/station markers. If 3D Z title spacing still matters, implement a
  small text bounding-box edge alignment helper for the Z title X edge.

## Stop Checkpoint 2026-06-15 - FEMTIC sparse result data and data-only plots

Implemented:

- FEMTIC `observe.dat` station geometry is now preferred for profile station
  order, 2D profile context, pseudo-sections, and nRMS station matching when
  calculated FEMTIC result CSV files cover only a subset of stations.
- nRMS maps no longer draw gray placeholder stations when a station has no
  finite nRMS for the selected map mode/period/component.
- nRMS bubble maps have black circle outlines again, with a new `Контур`
  control next to opacity for outline width.
- FEMTIC result CSV upload now separates real result CSV files from service
  files in the same upload batch. Files such as `control.dat` are skipped or
  reported as non-fatal warnings instead of raising a load exception and
  breaking the existing runtime state.
- Pseudo-sections no longer require a loaded VTK/grid model. They require only
  observed and calculated response data (`obs_data` and `model_data`), so they
  can be viewed in data-only workflows.

Code files changed in this stage:

- `mtvis/app_runtime.py`
- `mtvis/callbacks/analysis_callbacks.py`
- `mtvis/callbacks/visualization_callbacks.py`
- `mtvis/layout/main_layout.py`
- `mtvis/sections_plotting.py`
- `tests/test_app_runtime.py`
- `tests/test_sections_plotting.py`
- `tests/test_visualization_callbacks.py`

Validation:

- `python -m pytest -q tests\test_sections_plotting.py` (`24 passed`)
- `python -m py_compile mtvis\sections_plotting.py mtvis\layout\main_layout.py mtvis\callbacks\analysis_callbacks.py tests\test_sections_plotting.py`
- `python -m pytest -q tests\test_app_runtime.py tests\test_visualization_callbacks.py` (`5 passed`)
- `python -m py_compile mtvis\callbacks\visualization_callbacks.py mtvis\callbacks\analysis_callbacks.py`
- `python -m pytest -q tests\test_visualization_callbacks.py tests\test_sections_plotting.py tests\test_app_runtime.py` (`29 passed`)
- `python tools/scan_text_encoding.py --root mtvis`
- `python -c "import mtvis.app; print('ok')"`
- Real FEMTIC smoke checks:
  `ver1_Z-W_1000Ohmm/new_test` with `observe.dat` and all
  `result_0..25_iter7.csv` loads 18 observed/model stations for nRMS and builds
  pseudo-sections with `cache_dataset=None`;
  sparse single-file CSV mode shows only stations with finite calculated data
  and no gray placeholders.
- Reference FEMTIC smoke check:
  `ver5_alpha10_dist2` with `observe.dat` and `result_0..20_iter12.csv` keeps
  18 station nRMS coverage.

Remaining:

- Browser/UI visual confirmation is still needed after app restart for:
  nRMS map modes, bubble outline width control, no-gray-station behavior, and
  pseudo-sections without VTK loaded.
- 2D model slices still correctly require a loaded grid/model; only data-derived
  plots were made independent of VTK.

Risks:

- Split FEMTIC CSV batches may include unrelated files. Current behavior is
  intentionally tolerant and non-fatal, but the UI status only lists the first
  few skipped names.
- Sparse calculated responses produce station-summary bars with missing values
  where no model data exists; maps hide those points instead of drawing
  placeholders.
- Data-only pseudo-sections depend on both observed and calculated response
  datasets being loaded and station-matched; observed-only pseudo-section
  rendering was not added.

Next minimal step:

- Restart the Dash app and load the reported FEMTIC `new_test` folder using
  `observe.dat` plus all result CSV files but no VTK. Verify nRMS and
  pseudo-sections in the browser, then repeat with the VTK grid added to confirm
  the data-only path and full-model path behave the same for response plots.

## Stop Checkpoint 2026-08-05 - Explicit visualization dataset reset

Implemented:

- Added a `Новый набор / очистить всё` button to the Visualization import panel.
- The reset clears the loaded grid, observed/calculated datasets,
  `inversion_proc`, loaded file names, derived visualization metadata, active
  profile, and clip-to-core state.
- `AppRuntime.clear_loaded_state()` also clears the synchronized references in
  `vtk_render` and `sections_plotting`, so old heavy datasets are no longer kept
  alive by those module-level runtime bindings.
- Normal uploads still replace only the selected input. Automatic clearing on
  every upload was intentionally not added because it would break sequential
  loading of a grid, observed data, and calculated responses.

Code files changed in this stage:

- `mtvis/app.py`
- `mtvis/app_runtime.py`
- `mtvis/callbacks/visualization_callbacks.py`
- `mtvis/layout/main_layout.py`
- `tests/test_app_runtime_clear.py`

Validation:

- `python -m py_compile mtvis\app_runtime.py mtvis\app.py mtvis\layout\main_layout.py mtvis\callbacks\visualization_callbacks.py tests\test_app_runtime_clear.py`
- `python -m pytest -q tests\test_app_runtime_clear.py tests\test_app_runtime.py tests\test_visualization_callbacks.py tests\test_main_layout.py` (`19 passed`)
- `python tools/scan_text_encoding.py --root mtvis` (`No encoding issues found`, 27 files)

Remaining:

- Restart the Dash app and verify the reset button in the browser with a real
  loaded model/observed/calculated dataset set.

Risks:

- Reset is explicit. Replacing one input without first starting a new set still
  intentionally preserves the other loaded inputs.
- Runtime state remains process-global and is suitable for the current local
  single-user application, not a multi-user hosted deployment.

Next minimal step:

- Load a complete real dataset, click `Новый набор / очистить всё`, confirm that
  model/data/profile/clip information is cleared, then load only one input and
  confirm no data from the previous set appears.

## Stop Checkpoint 2026-08-05 - Full VTK context reset

Implemented:

- Kept the existing runtime reset, browser-field clearing, parser dimension
  guard, and upload filename/content signature guard; they cover separate
  failure layers and remain required.
- Confirmed in the installed dash_vtk 0.0.9 bundle that geometry
  representations own `vtkCubeAxesActor` instances whose deleted state can
  remain subscribed to the camera and later fail in `getViewMatrix`.
- Both attempted in-page workarounds were removed: deferred camera updates and
  preserving a hidden VTK tree did not eliminate the library lifecycle error.
- Reset is now atomic from the UI perspective: one server callback clears all
  Python runtime state and then changes a `dcc.Location` query token with
  `refresh=True`, forcing the browser to destroy the entire old VTK context.
- Upload/path/profile/clip reset callbacks are no longer needed because the
  refreshed page recreates all controls from their initial layout state.
- Camera outputs were restored to the original render callback after both the
  server-side store chain and clientside Promise experiments failed browser
  acceptance. `cameraPosition` and `cameraViewUp` again follow the previously
  working direct model-load path; reset tokens remain clip-to-core only.

Code files changed in this stage:

- `mtvis/callbacks/visualization_callbacks.py`
- `mtvis/layout/main_layout.py`
- `tests/test_visualization_callbacks.py`

Validation:

- `python -c "import mtvis.app; print('ok')"` (`ok`)
- Focused runtime reset and upload signature tests (`2 passed`)
- `python tools/scan_text_encoding.py --root mtvis`
  (`No encoding issues found`, 27 files)
- User browser acceptance confirmed that reset no longer produces the
  dash_vtk `getViewMatrix` error and a new model loads successfully afterward.
- Same-grid `.rho` replacement preserves the current camera, while a different
  grid or `.rho`/`.vtk` transition applies the configured start view correctly.

Remaining:

- No required work remains for the reset failure.
- Accepted limitation: the first `.rho` loaded after the full reset reload uses
  the dash_vtk default camera rather than the configured start view.

Risks:

- Reset intentionally reloads the whole page, so other unsaved UI control state
  is also returned to layout defaults.
- dash_vtk 0.0.9 exposes no scene-ready event, so automatically reapplying the
  custom camera after a full reload would require another timing workaround or
  a maintained frontend patch.

Next minimal step:

- Stop here. Revisit only if the accepted post-reset camera limitation becomes
  important enough to justify a dedicated frontend solution.

## Stop Checkpoint 2026-08-29 - Canonical 2D profile slicing

Production architecture:

- `mesh -> canonical cell-driven geometry -> cached display raster -> Plotly`.
- Tetra profiles use direct exact cell/plane intersection.
- DHEXA profiles use VTK cutter-based canonical geometry with shared ownership.
- Canonical geometry is independent of raster budget and sample distance; the
  raster is only a rendering layer.
- Zoom, depth, air visibility, style, and equal-axis changes reuse cached
  canonical geometry without another mesh traversal.
- The legacy point/ray sampler remains as an explicit fallback/reference;
  normal tetra and DHEXA paths do not call it.
- Viewport data is forwarded through the analysis callback, `AppRuntime`, and
  sections plotting.

Validation:

- Focused fallback/cache/viewport invariants: `7 passed`.
- Closing profile geometry, rasterizer, sections, runtime, callback, and layout
  suite: `114 passed`.
- Python compile, fresh `import mtvis.app`, encoding scan, and diff checks pass.

Remaining:

- The main performance cost is the cold canonical build for a new profile,
  especially on tetra meshes above one million cells. Further optimization or
  parallelization is not required without a separate task.
- Prototype and benchmark artifacts under `tmp/diagnostics` are not production
  files and must not be included in the production commit.

Next minimal step:

- Begin new functionality rather than continuing the 2D sampling redesign.

## Stop Checkpoint 2026-09-06 - Reproducible public installation

Implemented:

- Runtime dependencies are pinned to the tested set in `requirements.txt`.
  Python 3.11-3.12 is the supported range; the current environment is Python
  3.11.
- Dash is pinned to 4.1.0. Dash 4.4.1 reproduced a dash_vtk lifecycle failure
  (`getViewMatrix`) when replacing the VTK subtree; 4.1.0 passed browser
  acceptance including clip-to-core.
- The application uses the unmodified PyPI `dash-vtk 0.0.9`. References to the
  former local-only `jet_r` preset and unsupported Python `showScalarBar` prop
  were removed.
- `psutil` remains optional inside the FEMTIC core-count helper and is not an
  installation dependency; PowerShell and `os.cpu_count()` fallbacks remain.
- `run.py` starts normally by default and enables Dash debug mode only with
  `--debug`. README installation and compatibility notes match this behavior.
- Python caches, virtual environments, local test data, and temporary artifacts
  are covered by `.gitignore`. Tests that depended on untracked `test_files`
  data and the redundant optional requirements file were removed.
- Browser inspection confirmed the blank first VTK frame was caused by the
  camera retaining the default clipping range `[0.01, 1000.01]` after actors
  were mounted. A second camera reset is requested in the browser after two
  paint frames and a 750 ms delay so both regular and heavier unstructured
  scenes can finish mounting before the reset.

Validation:

- `python -m pip check` (`No broken requirements found`).
- Full test suite: `292 passed`.
- Changed Python files compile, `import mtvis.app` succeeds, encoding scan and
  `git diff --check` pass.

Remaining:

- Dependency upgrades should be tested as one set, including manual VTK model
  load and clip-to-core checks. Do not upgrade Dash independently while
  `dash-vtk 0.0.9` remains the renderer.

## 2026-10-25 — «Сходимость»: невязки по итерациям

- Added legacy MED/Q67/Q75/L2 residual norms over saved iterations (ModEM
  `*_NNN.dat` + loaded obs, FEMTIC `result_*_iterN.csv`), inverted components
  only, with advanced «Дополнительно» settings and CSV export.
- Spec and validation: `docs/ai/FEATURE_SPEC_MISFIT_HISTORY.md`.
- Changed: `mtvis/misfit_history.py` (new), `sections_plotting.py`,
  `layout/nrms_tab_layout.py`, `callbacks/analysis_callbacks.py`,
  `callbacks/visualization_callbacks.py` (clear-data resets the upload),
  `callbacks/settings_reset_callbacks.py`, `tests/test_misfit_history.py`.
- Next: real FEMTIC result CSV check; deferred ModEM log parser fix (START,
  data_misfit); reader support for other inverted data types.
