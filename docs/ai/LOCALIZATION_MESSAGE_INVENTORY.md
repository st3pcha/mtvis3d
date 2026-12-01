# Инвентаризация пользовательских сообщений mtvis3D — 2026-11-17

Это статическая проверка актуального production-кода, без запуска браузера,
построения VTK или научных расчётов. Просмотрены Python-файлы mtvis и JavaScript
assets, layout, владельцы Outputs и пути публикации результатов. Комментарии,
docstrings, print/logger/warnings, технические значения и пользовательские данные
не считаются пользовательскими сообщениями автоматически. Кириллический фрагмент
исходника сам по себе не доказывает пропуск перевода.

## P1 — исправлено в текущем этапе

- 3D: сообщения загрузки, удаления данных/профиля/файлов сходимости, сброса
  настроек, ошибок путей и файлов, пропущенных файлов и импорта имён станций CSV.
- 2D: отсутствие модели/профиля/observe.dat/УЭС, подсказка профиля, устаревший
  результат, неверные пределы шкалы, ошибки порядка точек/ячеек и построения.
- Псевдоразрезы: отсутствие model/obs, параметров и периодов, ошибки согласования,
  неоднозначность/отсутствие станций, предупреждение о разных именах,
  устаревший результат и ошибки построения.
- Добавлено 58 ключей RU/EN. В JSON 67 исходных фрагментов отмечены localized_p1
  со ссылками translation_keys. Их исходные формулировки ниже сохранены для
  прослеживаемости; они больше не являются пропусками. Синтетическая строка
  loaded_model_dat_name классифицирована internal_metadata: UI использует
  file_info с настоящими именами файлов и локализованным счётчиком.

Использованы существующие message/render_message, bound_text и единственный
владелец vis-dynamic-text children/title. Вычислительные callback и владельцы
их Outputs сохранены. Новые P1-привязки публикуют пустые children/title до
лёгкого текстового callback: первый непустой текст использует актуальный язык,
включая результат запроса, начатого до переключения. Дополнительное текстовое
обновление асинхронно; отсутствие промежуточного RU проверено на payload Dash,
визуальная задержка в браузере не проверялась.

MessageText сохраняет прежний строковый RU-интерфейс парсеров/построителей,
но несёт явный ключ с параметрами до границы публикации. Объединение сообщений
сохраняет эти привязки. Произвольные исключения, имена файлов/станций, номера
строк и значения данных остаются буквальной диагностикой; поиска/замены нет.
CSV title переводится вместе с сообщением и сохраняет полный список ошибок.
При смене языка изменяются только children/title привязанных Span; графики,
массивы, состояние и no_update/PreventUpdate не меняются.

Проверки: 251 целевой тест пройден (P1, загрузка, CSV, dynamic/static i18n,
slice/pseudo Plotly, каталоги, coverage). Проверены RU→EN→RU, первый EN,
пустые/ошибочные состояния, поздняя загрузка, запрет загрузчиков/построителей
при смене языка, уникальные Dash Outputs и отсутствие динамических Graph.
Полный pytest, браузер/MCP и тяжёлые расчёты не запускались.

Оставлены P2: PNG, Rho(Z), JS-масштабирование и подробная диагностика.
Остаточных P1 из этой карты нет. Для P2 и перевода произвольной технической
диагностики нужен отдельно согласованный этап; текущая задача их не меняет.

## Ранее исправлено

Фактический путь исходного сообщения:
vtk_render.create_vtk_visualization(dataset=None) → status_children →
visualization_callbacks.update_visualization → HTML-область vtk-status-message.
Это HTML под сценой, а не текст или геометрия внутри VTK.

| Состояние | Исходная русская формулировка | Ключ RU/EN |
|---|---|---|
| Нет модели | Модель не загружена. Импортируйте файл ModEM (.rho, .ws) или FEMTIC (.vtk). | vis.status.no_model |
| Пустой фильтр УЭС | Нет ячеек с ρ в заданных диапазонах; показана вся модель. | vis.status.empty_intervals |
| Нет поля | ⚠️ Поле '{field}' не найдено | vis.status.missing_field |
| Ошибка визуализации | Ошибка: {error} | vis.status.error |
| Неверные границы интервала УЭС | до ≤ от | sections.to + sections.from |

Текстовый результат проходит через невидимый vtk-status-source Store и единственного
владельца vtk-status-message.children в localization_callbacks. Видимый статус
формируется сразу на текущем языке, включая позднее поступление результата.
Переключение языка не вызывает VTK renderer, чтение файлов или расчёт камеры.
Существующие scene/camera/colorbar Outputs и содержимое сцены сохранены.
Названия полей и исходная диагностика ошибки/traceback остаются буквальными.
Ошибка интервала переводится существующим callback валидации. При смене только
языка численные интервалы и стили строк возвращают no_update: фильтр VTK не запускается.

## Исходные шаблоны обработанных разделов

Ниже — полный список рассмотренных исходных шаблонов в активных путях,
рассмотренных в этой карте. P1 исправлены выше, P2 оставлены. Строки f-string показаны как шаблоны кода;
это не значения данных. Повторяющиеся части одного сообщения могут занимать
несколько строк; количество фрагментов не равно количеству сообщений UI.

Приоритеты:

- P1: 2D/псевдоразрезы — отсутствие данных, ошибки, устаревший результат и подсказка
  профиля; 3D — ошибки загрузки/CSV. Они часто встречаются
  при работе с неполным набором данных.
- P2: PNG, выгрузка Rho(Z), предупреждение масштабирования и подробные сведения.

P1 переведены через явные результаты сообщений без добавления языка как Input
вычислительных callbacks. Для P2 сохранены прежние исключения: смешанные
download/вычислительные Outputs и независимые от Dash JS-сообщения требуют
отдельного решения. Массовый перевод парсеров и JS-экспорта в этап не входит.

### 3D-визуализация — P1 исправлены, PNG (P2) оставлен

Пути: загрузка/очистка и сброс настроек, чтение путей/CSV, ошибки имён станций,
обработка файлов, клиентский PNG-экспорт. Ошибки CSV ниже
действительно попадают в панель файлов через metadata.issues/metadata_error;
они не ошибочно отнесены к внутренним logger-сообщениям.

| Источник (функция, строка на дату проверки) | Шаблон |
|---|---|
| mtvis/callbacks/visualization_callbacks.py:126 (module) | пределы шкал сброшены |
| mtvis/callbacks/visualization_callbacks.py:127 (module) | все настройки сброшены |
| mtvis/callbacks/visualization_callbacks.py:130 (module) | Наблюденные и модельные данные удалены |
| mtvis/callbacks/visualization_callbacks.py:131 (module) | Наблюденные данные удалены |
| mtvis/callbacks/visualization_callbacks.py:132 (module) | Модельные данные удалены |
| mtvis/callbacks/visualization_callbacks.py:139 (_data_removal_status) |  при загрузке модели |
| mtvis/callbacks/visualization_callbacks.py:139 (_data_removal_status) | : модель другого размера |
| mtvis/callbacks/visualization_callbacks.py:143 (_data_removal_status) | файлы сходимости удалены |
| mtvis/callbacks/visualization_callbacks.py:145 (_data_removal_status) | профиль удален |
| mtvis/callbacks/visualization_callbacks.py:1096 (load_station_names) | f'Имена пунктов МТЗ: {failure}' |
| mtvis/callbacks/visualization_callbacks.py:1289 (_read_path_text) | f'Не указан путь к файлу: {what}' |
| mtvis/callbacks/visualization_callbacks.py:1292 (_read_path_text) | f'Файл не найден: {cleaned}' |
| mtvis/callbacks/visualization_callbacks.py:1340 (load_visualization_inputs_callback) | модель |
| mtvis/callbacks/visualization_callbacks.py:1372 (load_visualization_inputs_callback) | Поддерживаются только .rho, .ws и .vtk для модели |
| mtvis/callbacks/visualization_callbacks.py:1375 (load_visualization_inputs_callback) | f'Не удалось прочитать файл модели: {file_name}' |
| mtvis/callbacks/visualization_callbacks.py:1409 (load_visualization_inputs_callback) | мод. данные |
| mtvis/callbacks/visualization_callbacks.py:1420 (_model_files_info) | без имени |
| mtvis/callbacks/visualization_callbacks.py:1442 (load_visualization_inputs_callback) | без имени |
| mtvis/callbacks/visualization_callbacks.py:1452 (load_visualization_inputs_callback) | Не удалось прочитать FEMTIC result .csv |
| mtvis/callbacks/visualization_callbacks.py:1453 (load_visualization_inputs_callback) | f'FEMTIC result CSV ({len(femtic_texts)} файл.)' |
| mtvis/callbacks/visualization_callbacks.py:1460 (load_visualization_inputs_callback) | Пропущены не FEMTIC result CSV:  |
| mtvis/callbacks/visualization_callbacks.py:1481 (load_visualization_inputs_callback) | Файл модельных данных не распознан:  |
| mtvis/callbacks/visualization_callbacks.py:1494 (load_visualization_inputs_callback) | набл. данные |
| mtvis/callbacks/visualization_callbacks.py:1522 (load_visualization_inputs_callback) | f'Не удалось прочитать obs .dat: {file_name}' |
| mtvis/callbacks/visualization_callbacks.py:1533 (load_visualization_inputs_callback) | f'Имена пунктов МТЗ: {error}' |
| mtvis/callbacks/visualization_callbacks.py:1597 (load_visualization_inputs_callback) | Профиль удален: в его коридоре меньше 2 пунктов новых данных |
| mtvis/callbacks/visualization_callbacks.py:1658 (load_visualization_inputs_callback) | f'Ошибка загрузки: {error}' |
| mtvis/callbacks/visualization_callbacks.py:2266 (register_visualization_callbacks [JavaScript]) | return "3D-сцена не найдена"; |
| mtvis/callbacks/visualization_callbacks.py:2357 (register_visualization_callbacks [JavaScript]) | return "Не удалось сохранить PNG"; |
| mtvis/callbacks/visualization_callbacks.py:2366 (register_visualization_callbacks [JavaScript]) | return `Сохранено: ${output.width}×${output.height} px`; |
| mtvis/femtic_station_metadata.py:188 (read_femtic_stations_csv) | Сначала загрузите наблюдённые данные FEMTIC observe.dat |
| mtvis/femtic_station_metadata.py:198 (read_femtic_stations_csv) | CSV пуст: отсутствует заголовок |
| mtvis/femtic_station_metadata.py:201 (read_femtic_stations_csv) | CSV: повторяющиеся названия столбцов |
| mtvis/femtic_station_metadata.py:204 (read_femtic_stations_csv) | CSV: отсутствуют столбцы  |
| mtvis/femtic_station_metadata.py:213 (read_femtic_stations_csv) | число полей не соответствует заголовку |
| mtvis/femtic_station_metadata.py:218 (read_femtic_stations_csv) | f'неизвестный station_type {kind!r}' |
| mtvis/femtic_station_metadata.py:221 (read_femtic_stations_csv) | f"ID {site_id} ({kind or 'MT/VTF'}) отсутствует в observe.dat" |
| mtvis/femtic_station_metadata.py:223 (read_femtic_stations_csv) | f'ID {site_id} неоднозначен: укажите station_type MT/VTF' |
| mtvis/femtic_station_metadata.py:227 (read_femtic_stations_csv) | f'повторная строка для {key[0]} ID {site_id}; строки не применены' |
| mtvis/femtic_station_metadata.py:230 (read_femtic_stations_csv) | f'{key[0]} ID {site_id} повторяется в observe.dat' |
| mtvis/femtic_station_metadata.py:239 (read_femtic_stations_csv) | f'{field}: требуется конечное число' |
| mtvis/femtic_station_metadata.py:242 (read_femtic_stations_csv) | latitude вне диапазона -90..90 |
| mtvis/femtic_station_metadata.py:244 (read_femtic_stations_csv) | longitude вне диапазона -180..180 |
| mtvis/femtic_station_metadata.py:248 (read_femtic_stations_csv) | f"{key[0]} ID {site_id}: координаты не совпадают с observe.dat (X север={header['model_x_km']}, Y восток={header['model_y_km']}, км)" |
| mtvis/femtic_station_metadata.py:254 (read_femtic_stations_csv) | f'CSV, строка {line}: {error}' |
| mtvis/femtic_station_metadata.py:256 (read_femtic_stations_csv) | f'CSV, строка {reader.line_num}: {error}' |
| mtvis/femtic_station_metadata.py:266 (read_femtic_stations_csv) | f'CSV: конфликт {field} у записей одного пункта {keys}; строки не применены' |
| mtvis/femtic_station_metadata.py:271 (read_femtic_stations_csv) | CSV не содержит записей станций |

### 2D-срезы — P1 исправлены, Rho(Z)/JS (P2) оставлены

Пути: состояния без модели/профиля, валидация пределов, ошибки построителя,
выгрузка Rho(Z), ResizeObserver в slice_figure_fit.js. Успешный status_msg
построителя при наличии фигуры callback не отображает: такие строки исключены
из списка пропусков, а не объявлены непереведённым видимым успехом.

| Источник (функция, строка на дату проверки) | Шаблон |
|---|---|
| mtvis/assets/slice_figure_fit.js:85 (JavaScript) | (flat ? "Разрез слишком плоский" : "Разрез слишком узкий") + |
| mtvis/assets/slice_figure_fit.js:86 (JavaScript) | ": нарисован с растяжением по вертикали " + |
| mtvis/assets/slice_figure_fit.js:88 (JavaScript) | " вместо " + |
| mtvis/assets/slice_figure_fit.js:90 (JavaScript) | (flat ? " (высота" : " (ширина") + |
| mtvis/assets/slice_figure_fit.js:91 (JavaScript) | " разреза — не меньше " + |
| mtvis/callbacks/analysis_callbacks.py:562 (create_heatmap_callback) | ❌ Загрузите модель |
| mtvis/callbacks/analysis_callbacks.py:572 (create_heatmap_callback) | Построить разрез |
| mtvis/callbacks/analysis_callbacks.py:587 (create_heatmap_callback) | ❌ Сопротивление на шкале должно быть больше нуля |
| mtvis/callbacks/analysis_callbacks.py:682 (create_heatmap_callback) | f'❌ Ошибка: {str(error)}' |
| mtvis/callbacks/analysis_callbacks.py:2088 (export_depth_profile_callback) | Выберите пункт МТЗ (нужны наблюденные или модельные данные) |
| mtvis/callbacks/analysis_callbacks.py:2093 (export_depth_profile_callback) | f'Не удалось выгрузить Rho(Z): {error}' |
| mtvis/sections_plotting.py:3206 (_create_profile_heatmap_figure) | ❌ Ошибка: Модель не загружена |
| mtvis/sections_plotting.py:3215 (_create_profile_heatmap_figure) | ❌ Ошибка: Для FEMTIC загрузите observe.dat |
| mtvis/sections_plotting.py:3217 (_create_profile_heatmap_figure) | ❌ Ошибка: Профиль не загружен |
| mtvis/sections_plotting.py:3265 (_create_profile_heatmap_figure) | ❌ Ошибка: Не найдены данные сопротивления |
| mtvis/sections_plotting.py:3308 (_create_profile_heatmap_figure) | ❌ Ошибка: не удалось упорядочить точки профиля |
| mtvis/sections_plotting.py:3329 (_create_profile_heatmap_figure) | ❌ Ошибка: не удалось построить профильные ячейки |
| mtvis/sections_plotting.py:3545 (_create_profile_heatmap_figure) | f'❌ Ошибка создания heatmap: {str(e)}' |
| mtvis/sections_plotting.py:7456 (export_vertical_profile_at_station) | Модель не загружена |
| mtvis/sections_plotting.py:7458 (export_vertical_profile_at_station) | Выгрузка Rho(Z) доступна только для прямоугольной сетки (ModEM) |
| mtvis/sections_plotting.py:7470 (export_vertical_profile_at_station) | В модели не найдены значения УЭС по ячейкам |
| mtvis/sections_plotting.py:7494 (export_vertical_profile_at_station) | f'Rho(Z) под пунктом МТЗ {STATION_NAMES.label(station)}: ячейка ({x_centers[x_idx]:.3f}, {y_centers[y_idx]:.3f}) км, слоев {len(rho_profile)}' |

### Псевдоразрезы — P1 исправлены

Пути: нет model/obs, устаревший результат, отсутствующие параметры/периоды,
ошибки согласования и построения. Обёртка Graph/Alert имеет существующего владельца;
её сообщения используют отложенные bound_text-привязки без смены владельца.

| Источник (функция, строка на дату проверки) | Шаблон |
|---|---|
| mtvis/callbacks/analysis_callbacks.py:872 (create_pseudo_section_callback) | ❌ Загрузите model/obs данные |
| mtvis/callbacks/analysis_callbacks.py:880 (create_pseudo_section_callback) | Построить псевдоразрезы |
| mtvis/callbacks/analysis_callbacks.py:1001 (create_pseudo_section_callback) | f'❌ Ошибка: {str(error)}' |
| mtvis/sections_plotting.py:3779 (create_multiple_pseudo_sections_plotly) | ❌ Не указаны параметры для отображения |
| mtvis/sections_plotting.py:3802 (create_multiple_pseudo_sections_plotly) | ❌ Не удалось согласовать станции model.dat и obs.dat |
| mtvis/sections_plotting.py:3809 (create_multiple_pseudo_sections_plotly) | ❌ Нет валидных периодов для построения псевдоразрезов |
| mtvis/sections_plotting.py:4409 (create_multiple_pseudo_sections_plotly) | f'❌ Ошибка построения псевдоразрезов: {str(e)}' |

### Общие сообщения 2D-срезов и псевдоразрезов — P1 исправлены

| Источник (функция, строка на дату проверки) | Шаблон |
|---|---|
| mtvis/callbacks/analysis_callbacks.py:29 (module) | Нарисуйте профиль на вкладке «3D-визуализация» |
| mtvis/callbacks/analysis_callbacks.py:39 (_stale_note) | f'Данные или профиль изменились — нажмите «{button_label}»' |
| mtvis/sections_plotting.py:1734 (_station_match_status_messages) | f"⚠ Часть станций сопоставлена по координатам при разных именах ({len(name_mismatches)}): {', '.join(samples)}" |
| mtvis/sections_plotting.py:1747 (_station_match_error_messages) | f'❌ Не удалось сопоставить по координатам станции model.dat ({len(names)}): {_format_sample_names(names)}' |
| mtvis/sections_plotting.py:1753 (_station_match_error_messages) | f'❌ Неоднозначное сопоставление станций model.dat по координатам ({len(names)}): {_format_sample_names(names)}' |

## Набл./мод. кривые — RU/EN

| Участок | Проверенное покрытие |
|---|---|
| Настройки и экспорт | Заголовки, данные и интервалы, режимы станций, поля выбора и пагинации, компоненты и панели, конвенции стрелок, шкалы и их границы, оформление, формат экспоненты, кнопка PNG и разрешение. Числа, обозначения компонентов и множители ×1–×4 общие для RU/EN. |
| Сообщения и станции | Подсказка без данных, отсутствие выбранных компонентов, пустой результат, ошибка построения, заголовки страниц в режимах сравнения и сетки, синтетическое имя безымянного пикета. Имена станций и детали исключений передаются буквально. |
| Plotly и HTML | ρ/φ, \|Z\|/φ и Re/Im Z, в том числе диагонали и раздельные панели. Re/Im Wzx/Wzy и стрелки Визе/Паркинсона. Оси, заголовки, обозначения наблюденных и модельных кривых, подсказки интервалов, периоды и азимуты стрелок, панель инструментов Plotly и её подсказки PNG. |

В режиме одного пикета при пустом выборе используется первый пикет, в сравнении
по умолчанию берутся до трёх. Частично отсутствующие переходные функции
отфильтровываются. Если выбранные функции или валидные точки полностью
отсутствуют, отображается переведённый alert. Подробность исключения внутри
построителя остаётся в журнале.

Статические строки и варианты защищены тестом раскладки, включая подписи без
кириллицы. Динамические HTML-привязки и Plotly-фигура локализуются в
`localization.js` до вставки ответа. Смена языка патчит текущую фигуру
и резервные подписи станций. CSV-обновление патчит имена своим существующим
путём. `localized_curves` хранит прежние шаблоны и ключи новых привязок.

## Анализ невязок nRMS — RU/EN

| Участок | Проверенное покрытие |
|---|---|
| Настройки карт и панелей | Три вида карты, выбор одной компоненты, все периоды / декада / один период, динамическая подпись периода или декады, номер, символы и круги, подписи станций, панели, шкала и палитра. |
| Периоды, станции и оформление | RMS по декадам / каждый период, сводка Z и W / отдельные компоненты, семейство и размер шрифта, размеры графиков, запись степеней, обе кнопки PNG и разрешение. Построение запускается при открытии вкладки с данными или изменении параметров. |
| Сообщения | Нет наблюдённых или модельных данных, нет пар станций по координатам, нет валидных невязок на общих периодах и компонентах, выбранная компонента недоступна, нет значений для карты выбранного периода или декады, использована первая доступная декада, ошибка построения. Детали исключения передаются буквально. |
| Карты Plotly | Смещённые символы, круги одной компоненты и сетка карт по компонентам. Заголовки одного периода и диапазона, оси расстояния и географических координат, hover с пунктом МТЗ, инструментальная панель и уведомления PNG. |
| Диаграммы Plotly | Отдельные и совмещённые панели по периодам и станциям. Перевод заголовков, осей и hover. Включены Zxx, Zxy, Zyx, Zyy, Wzx, Wzy и сводки Z/W. Обозначения компонент в легенде, nRMS на осях и цветовой шкале, палитры, шрифты и степени сохраняются. |

На этой вкладке сводки по декадам и станциям используют RMS. Медианы, квантили,
горизонтальные межстанционные функции M и другие режимы невязок по итерациям
относятся к вкладке «Сходимость». Для карты одной компоненты выбор обязателен,
а при пустом или устаревшем коде построитель по-прежнему подставляет Zxy. Независимый
от языка номер вида `#1` используется для станции с пустым именем. Имена из
наблюдённых данных и CSV показываются буквально.

В обоих каталогах добавлено по 49 ключей. `localized_nrms` связывает прежние
шаблоны и проверенные ветви с ключами. Проверка исходников охватывает функции
компоновки nRMS в общем файле раскладки. Целевой тест раскладки проверяет все
текстовые свойства и подписи вариантов, включая английские строки. Dash и
Node-тесты проверяют сохранённый EN, смену языка, новые и поздние ответы,
текстовые патчи и обновление имён станций.

## Сходимость инверсии и невязки по итерациям — RU/EN

| Участок | Проверенное покрытие |
|---|---|
| Статические настройки | Импорт журналов и откликов, подсказки форматов, показ только RMS / nRMS, подписи по α, выбор шкал, группировки и статистик, компоненты и пункты, пределы и отметка итерации, расширенные допуски, оформление, PNG и CSV. Пустой выбор компонент или пунктов означает все доступные значения. Графики строятся автоматически при загрузке и смене настроек. |
| Динамические сообщения | Пустые загрузки, смешанные форматы, отсутствующие номера/записи итераций, ошибки чтения, отсутствие наблюдений и совпадений, пустые диапазоны и выборки, недоступные компоненты, исключённые наблюдения и файлы, счётчики файлов/итераций/N, совпадение или превышение допуска nRMS, ошибки расчёта и построения. Имена файлов, пунктов и подробности произвольных исключений остаются буквальными. |
| Сходимость ModEM | Modular_NLCG `.log` / `.txt`, один или несколько журналов, режим RMS / nRMS. Панели подписывают nRMS, траекторию nRMS–m², полный f, m², вклады RMS² и λ·m² и параметр λ. Покрыты START, принятые итерации, сеансы, рестарты, пересчёт при смене λ, стили линий и доли вкладов. Имена журналов, номера, математические обозначения и прочерк недоступного значения в hover передаются буквально. Прямой вызов построителя использует тот же набор панелей. |
| Сходимость FEMTIC | `.cnv` с одним или несколькими файлами, в том числе с подписями по начальному α. Оси и hover различают RMS, невязку данных, шероховатость модели, целевой функционал и столбец Damp. Учитывается стартовая итерация 0. |
| Невязки по итерациям | ModEM `*_NNN.dat` с наблюдениями и FEMTIC `result_*_iterN.csv` с Obs/SD. Z, W (типпер; коды TX/TY) и M (горизонтальная межстанционная магнитная передаточная функция) там, где их читает входной формат. FEMTIC CSV в текущем загрузчике даёт Z и W. Охвачены все семь группировок, отдельные и объединённые серии, Re/Im, RMS и MSF/ERR, MED, L2, квантили и вложенные квантильные полосы, OVERALL, N и маркеры RMS из журнала. |
| Графики и экспорт | Оси, заголовки панелей, легенды, hover, единицы и Plotly modebar. Qxx, MED, L2, MSF, ERR и обозначения компонент сохраняются в подписях. CSV сохраняет прежние заголовки, коды и записи единиц, включая `безразм.`. Имена PNG и параметры разрешения сохраняются. |

В каждом каталоге 122 новых ключа. `localized_convergence` помечает прежние
строки и проверенные ветви, включая англоязычные подписи исходных графиков.
Guard охватывает `misfit_history.py` и функции обеих секций в общем layout.
Тест раскладки сверяет все видимые текстовые свойства и подписи вариантов,
включая строки без кириллицы.

Статические подписи и подсказки получают сохранённый EN до гидратации Dash.
Поздние ответы подставляют текущий язык до вставки. Готовые графики
обновляются через текстовые Patch и `set_props`. В вычислительных зависимостях
языка нет. Выбранные значения, данные, оси, видимость и `uirevision`
сохраняются при смене языка. Замена отклика с теми же именем и длиной
инвалидирует кэш по содержимому. Для проверки использованы синтетические файлы
ModEM и FEMTIC. Реальные журналы и визуальная приёмка остаются ручными.

## Другие вкладки — только перечень для следующих этапов

| Вкладка | Состояния и подтверждённые примеры | Источники |
|---|---|---|
| Построение модели | Статические группы/поля; пустые карты «Импортируйте .edi файлы», «Нет данных»; «Импорт не удался»; сведения о топографии/воде/воздухе; итоги .dat и генерации ModEM/FEMTIC; «makeDHexaMesh завершён за … с» и ошибки импорта/экспорта | layout/main_layout.py вне _visualization_panel; callbacks/model_building_callbacks.py; plotly_views.py; model_building_helpers.py; доступные пользователю предупреждения io_parsers.py |

Вложенные исключения импортёров тоже могут попадать
в UI как буквальная диагностика; их перевод требует структурированных кодов
ошибок, а не поиска/замены уже сформированного текста.

## Что не является новым пропуском

- Начальные RU-строки осей/hover/легенд в построителях уже связаны с
  slice_text_bindings и меняются текстовым Patch; это проверяется тестами.
- Коды направлений, технические IDs/value, формулы и научные единицы сохраняются.
  Заголовки столбцов экспортируемого Rho(Z) — содержимое файла, а не UI-подсказка.
- create_profile_pseudo_section_plotly и export_profile_map_perpendicular не имеют
  найденных production-вызовов. Активная вкладка использует create_multiple_pseudo_sections_plotly.
- Успешные сведения построителя 2D, отброшенные callback при публикации фигуры,
  не отображаются пользователю.
- AppRuntime.error_message начального состояния и field_options с «Без цветового
  кодирования» не читаются текущими визуальными контролами. Само наличие этих
  строк не означает, что они видимы. Console/logging/traceback — отдельная диагностика.
- Геометрический текст/оси VTK и нарисованная цветовая шкала исключены из этого этапа.

## Лёгкая проверка после каждого этапа

1. Запустить python -X utf8 tools/check_localization_coverage.py. Проверка не
   импортирует приложение и не выполняет callbacks. Новый или изменённый сырой
   кириллический шаблон в проверяемых динамических путях даст UNREVIEWED; удалённый
   шаблон даст STALE REVIEW. Исключения явно классифицированы в
   localization_message_inventory.json, с причиной для каждой записи.
   Классификации localized_p1, localized_curves, localized_nrms и
   localized_convergence хранят прежний шаблон и ключ
   перевода. Шаблон исключён из ожидаемых
   сырых строк. Возвращение такого шаблона в код даст UNREVIEWED, удаление ключа
   из RU/EN-каталога — MISSING KEY. Другие исключения по-прежнему сверяются точно.
2. После изменения перевода/публикации сообщения запустить соответствующий тест
   состояния: отсутствие данных, первый EN, RU→EN→RU и поздний результат. Тест
   должен блокировать построители/загрузчики при смене языка и проверять Outputs.
3. Для статического UI продолжать тесты полноты layout и сохранения value/state;
   для Plotly — существующие тесты текстовых привязок и Patch.
4. После следующего этапа повторить python -X utf8 tools/check_localization_coverage.py --all
   и вручную классифицировать новые активные пути. Не обновлять исключения вслепую.

Ограничение проверки: это контроль рассмотренных исходных шаблонов, а не доказательство
полной runtime-локализации. Англоязычные сообщения без кириллицы, перенос уже
разрешённой строки в новый вызов внутри той же функции, внешние тексты исключений
и frontend-гонки требуют целевых тестов/ручного просмотра. Браузер, полный pytest
и тяжёлые вычисления не запускались.
