# Сходимость инверсии и история невязок

«Сходимость» → «Невязки по итерациям»: legacy MSF2GMT residual norms over the
saved responses of every inversion iteration. Ported from the prototype
`E:\Varentsov\Codes\_INTERFACE\58-3Dinv-error-plot` (`inv3d.py`), whose
audit tooling (SHA256 manifests, print-precision bounds, `.res` checks,
dataset-specific error-rule check) was deliberately not carried over.

## Files

- `mtvis/misfit_history.py`: alignment, `legacy_norms`, `history_statistics`,
  log comparison, CSV rows, `history_from_files` (ModEM / FEMTIC inputs).
- `mtvis/sections_plotting.py::create_misfit_history_figure`.
- `mtvis/layout/nrms_tab_layout.py::_misfit_history_settings` and the graph
  under the convergence graph.
- `mtvis/callbacks/analysis_callbacks.py::create_misfit_history_callback`,
  `download_misfit_history_table`; parsed history cached in a closure until
  files, period tolerance or `loaded-data-version` change.
- `tests/test_misfit_history.py` (Example 1 regression skipped if absent).

## Inputs

- ModEM: responses `*_NNN.dat` (iteration = `_NNN` before the extension),
  observations = runtime `obs_data`. Files without `_NNN` are skipped with a note.
- FEMTIC: `result_*_iterN.csv`; observations and SD from the `_Obs`/`_SD`
  columns of the first iteration's files.
- Optional log check: a single ModEM `.log` or FEMTIC `.cnv` from the
  convergence upload.

## Contract

- Space = the inverted components present in the observations (any of the
  supported components, no fixed Z / Z+W set). Re and Im separately, each
  divided by the observed error; response errors ignored.
- Key = station name, component, period within `period_rtol` (default 5.5e-6).
  A key is kept only if every iteration has exactly one response; the rest are
  dropped with a note (fixed selection over iterations).
- MED / Q67 / Q75 / L2 of MSF = |obs-mod|, ERR = error, RMS = d/e per
  `<component>_<part>`; OVERALL = norms of the pooled individual r.
  Q67/Q75 = rank `int(f·N+0.5)` on the descending sort, f = 0.33 / 0.25.
- Q33 / Q25 = symmetric lower percentiles, ranks `int((1-f)·N+0.5)`.
- `full_rms` = L2 of all r, no filters: equals ModEM `rms` (2N normalization).

## Display modes

- «Все нормы»: one panel per component part (Z<sub>xy</sub> Re …), any of
  Q10/Q25/Q33/MED/Q67/Q75/Q90/L2 (Q10/Q90 off by default; ranks 0.90/0.10, not
  editable). Default view «Полосы»: nested Q10–Q90 (dotted edge), Q25–Q75,
  Q33–Q67 fills with thin edges, MED/L2 as lines; «Линии» draws every norm.
- The panel grouping selector is shared by both modes (default: one panel per
  component part). In «Все нормы» a group is always pooled into one sample,
  so its bands stay readable.
- «Одна норма, группы» (L2 by default): panels by grouping — by component
  (Re + Im, default), main / additional / W (main: Zxy, Zyx, Mxx, Myy), data
  type (Z, W, M), Re / Im, one common panel, period decades. «Отдельные линии»
  draws each component part (colour = component, Im dotted); «Объединить»
  recalculates the norm over the pooled values of the panel.
- MSF mode: MSF solid, ERR (norm of observed σ) dashed, one ERR curve per
  component; panels mixing units are split by data type.
- OVERALL panel (RMS only) and a shared Y scale (per unit in MSF mode) are
  checkboxes, both on by default. Y label: `|d_obs − d_mod| / σ` or
  `|d_obs − d_mod|, σ` with the unit; L2 is labelled «L2 (nRMS)» in RMS mode.
- «Ось Y»: Авто / log / linear. Авто = log for |Δ|/σ and Z residuals, linear
  for W and M residuals (prototype: log everywhere except phase). Future
  phase / log10 rho / PT residuals -> linear (comment in `panel_is_log`).
- Own line width / marker size (default 0 = no markers); row height 250 px; 4 columns;
  vertical gap in px (95) and horizontal gap in % (8).
- MSF is in data units (|obs − mod|), not in σ; ERR is the same norm of the
  observed error σ (the data file's Error column). «Линии ERR (σ)» hides ERR;
  a panel with a single ERR curve draws it black; in the bands view ERR is
  drawn for MED and L2 only.
- Panel titles Re(Z<sub>xy</sub>); N (individual values in the panel sample)
  only with «N в заголовках» (off by default).

## Что показывают журналы сходимости

Общий путь проходит через `mt_data_analysis.py`, upload callback в
`analysis_callbacks.py` и фигуры в `sections_plotting.py`. Пакет загрузки
содержит журналы одного источника. «Только RMS / nRMS» сохраняет первую
панель с исходными численными значениями.

### ModEM NLCG

- Принятое состояние — пара `Completed NLCG iteration` и `with:`.
  Строгие конечные поля E/D разбираются независимо. Переполненный α
  остаётся неизвестным. `alpha_next` относится к следующему линейному
  поиску. Таймер `NLCG Iteration` содержит целую наносекундную дробную часть.
- `f = RMS² + λ·m²`, где `m²` — нормированный модельный штраф в
  преобразованных координатах относительно опорной модели. Поля
  `f`, `m2`, `rms_squared` и `weighted_model_penalty` хранят разные
  величины. Пробные оценки, START и рестарты доступны как события.
  START отдельно виден при X=0. Строка `to:` описывает пересчёт на той
  же модели после изменения λ. Один START не идентифицирует оптимизатор.
- Панели показывают nRMS по итерации, траекторию nRMS–m², напечатанный f,
  m², два вклада и ступенчатый λ. m² и вклады допускают ноль на
  линейных осях. Рестарты и недоступные точки отделяются от принятых
  состояний. Траектория проходит по одному пробегу инверсии. Для
  сравнения отдельных оптимумов с фиксированными λ нужны отдельные прогоны.
- `compare_with_log` использует принятые состояния и исключает номер
  итерации при конфликте между сеансами. START не входит в эту сверку.

### FEMTIC

- `Misfit` — сумма квадратов нормированных отклонений, `Roughness` —
  пространственная шероховатость, `ObjFunc` — полный функционал схемы,
  `Damp` — множитель шага Gauss–Newton. Базовый вклад регуляризации
  равен α²·Roughness. Дополнительные штрафы зависят от схемы заголовка.
  `Damp` и ModEM λ имеют разный смысл.
- Строки `.cnv` могут описывать оценённые, в том числе отклонённые
  попытки. `Retrial#` сохраняет их идентичность. `# End` может
  следовать за исчерпанием повторов и сам по себе не доказывает принятие.
  При нескольких строках на итерацию сверка RMS сейчас берёт последнее
  численное значение. В проверенном Silchar для итерации 12 это
  0.8651654 при других попытках 1.218066 и 0.887898. Для численной сверки
  нужны согласованные наблюдения и явная связь выходного CSV с попыткой.

### Доказательства и границы

В проверке 2026-12-01 на 51 ModEM-журнале восстановлены 11 строк с
переполненным α, всего 1414 принятых состояний. Проверка функционала
сошлась в пределах точности печати. Все 576 строк 47 реальных FEMTIC
CNV и фигуры четырёх схем совпали с базой. Проверены реальные ответы
Dash и текстовые RU/EN-патчи. Источники Fortran, ревизии, корпус и
диагностика сопоставления перечислены в `CONVERGENCE_LOG_AUDIT.md`
во [внешнем архиве](REPO_MAP.md#внешний-архив). Ревизия доступного
исходника сама по себе не доказывает происхождение исполняемого файла.

## Reference FORTRAN (read 2026-10-29)

`E:\Varentsov\Codes\Inv2D\ILozovsky\CODE\UTILS\Msf2gmt\MSF2GMT.FOR`
(`DT_MSFE`, `QUANTL5`) and `Msf2rms\MSF2RMS.FOR` confirm: D = |obs − mod|,
E = observed error of the same node, R = D/E; L2 = sqrt(mean(x²)) of each;
quantiles by `QUANTL5` on each of D, E, R with ranks .25/.33/.67/.75·N+0.5
(Q75/Q67/Q33/Q25; Q33/Q25 computed but not printed there); global RMS L2 and
quantiles from the pooled R of all components (MSF/ERR have no global value).
2D-only: log10 ρ with error σ/(ln10·ρ), phase error capped at 90°, phase
difference wrapped. `RMED` (sorts into WORK) is from an external library not
found in `Inv2D`; descending order is inferred from the Q75-at-rank-.25N labels.

## Validation (2026-10-25, spyder-env)

- Example 1 (85 states, N=2200): RMS 0 = 7.0922867869868, 84 = 1.2709170649328,
  OVERALL Q67 0 / 84 = 5.3154757319 / 0.9737368767 — identical to the
  prototype; max |Δ| to the ModEM log = 4.79e-7 over 84 logged iterations.
- Headless callback: first load 2.4 s, filter change 0.15 s.

## Open

- Derived ρ/φ diagnostics of the prototype dropped by decision (only inverted
  components). Directly inverted ρ/φ, phase tensor, FEMTIC HTF etc. need reader
  support first (separate step; parked until real inverted data of those types
  is available for verification).
- FEMTIC RMS parity needs matching real result CSVs and CNV attempts.
  The controlled fixture uses Misfit = N·RMS². The final RU/EN audit
  exercised the interface with example files from different runs.
- Parked: reference lines at the expected norms of ideal Gaussian residuals
  (Q25 0.32, Q33 0.43, MED 0.67, Q67 0.97, Q75 1.15, L2 1.00).
