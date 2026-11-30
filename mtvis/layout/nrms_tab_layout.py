from dash import dcc, html
import dash_mantine_components as dmc
from dash_iconify import DashIconify

from mtvis.i18n import get_labels, translate
from mtvis.layout.main_layout import _clip_bounds_grid
from mtvis.layout.pseudo_section_tab_layout import _SETTINGS_PANEL_WIDTH, _section_title
from mtvis.sections_plotting import SLICE_FONT_FAMILY_DEFAULT, SLICE_FONT_FAMILY_OPTIONS

_RMS_COLORSCALES = [
    "Jet",
    "Turbo",
    "Rainbow",
    "RdBu_r",
    "Reds",
    "RdYlGn_r",
    "Spectral_r",
    "balance",
    "curl",
    "Portland",
]

_HIDDEN = {"display": "none"}

_RMS_PREFIX = "inversion-rms-"
_RMS_LABELS = {
    "map-render-mode": "nrms.map_view",
    "map-component": "nrms.component",
    "map-period-index": "nrms.index",
    "map-symbol-size": "nrms.symbol_size",
    "map-symbol-spacing": "nrms.symbol_spacing",
    "map-bubble-radius": "nrms.bubble_radius",
    "map-bubble-opacity": "nrms.opacity",
    "map-bubble-line-width": "nrms.outline",
    "show-station-labels": "nrms.station_labels",
    "panel-map": "nrms.map",
    "panel-period": "nrms.by_period",
    "panel-station": "nrms.by_station",
    "colorscale": "slice.palette",
    "font-family": "sections.font",
    "font-size": "nrms.font_size",
    "figure-width": "curves.figure_width",
    "figure-height": "nrms.figure_height",
}
_RMS_CAPTIONS = {
    "map-title": "nrms.map",
    "map-period-mode-caption": "nrms.periods",
    "panels-title": "curves.panels",
    "scale-title": "nrms.scale",
    "range-caption": "nrms.limits",
    "range-from": "sections.from",
    "range-to": "sections.to",
    "period-title": "nrms.by_period",
    "period-aggregation-caption": "nrms.grouping",
    "station-title": "nrms.by_station",
    "summary-mode-caption": "nrms.show",
    "appearance-title": "sections.appearance",
    "exponent-format-caption": "curves.exponent_format",
    "map-png-resolution-caption": "vis.png_resolution",
    "side-png-resolution-caption": "vis.png_resolution",
}
_RMS_CHOICES = {
    "map-render-mode": (
        ("offset_symbols", "nrms.offset_symbols"),
        ("component_bubbles", "nrms.component_bubbles"),
        ("component_bubble_maps", "nrms.component_bubble_maps"),
    ),
    "map-period-mode": (("all", "nrms.all"), ("decade", "nrms.decade"), ("period", "nrms.single_period")),
    "period-aggregation": (("decade", "nrms.decade_rms"), ("period", "nrms.each_period")),
    "summary-mode": (("summary", "nrms.z_and_w"), ("components", "curves.components")),
    "exponent-format": (
        ("none", "curves.exp_none"), ("E", "curves.exp_e"), ("power", "nrms.exp_power"),
        ("SI", "curves.exp_si"), ("B", "nrms.exp_b"),
    ),
}
NRMS_TEXT_LABELS = (
    *((_RMS_PREFIX + suffix, "label", key) for suffix, key in _RMS_LABELS.items()),
    *((_RMS_PREFIX + suffix, "children", key) for suffix, key in _RMS_CAPTIONS.items()),
    *((f"{_RMS_PREFIX}{panel}-png-button", "children", "vis.png_save") for panel in ("map", "side")),
)
NRMS_CHOICE_LABELS = tuple((_RMS_PREFIX + suffix, "data", choices) for suffix, choices in _RMS_CHOICES.items())
NRMS_GRAPH_IDS = tuple(f"{_RMS_PREFIX}{panel}-graph" for panel in ("map", "side"))
PLOTLY_RU_DICTIONARY = {
    text: translate(key, "ru")
    for key, text in get_labels("en").items() if key.startswith("curves.modebar.")
}

CONVERGENCE_HINT = "Загрузите файлы ModEM .log или FEMTIC .cnv кнопкой «Импортировать .log / .cnv» справа."


def _png_config(filename):
    return {
        "toImageButtonOptions": {
            "format": "png",
            "filename": filename,
            "width": None,
            "height": None,
            "scale": 4,
        },
        "modeBarButtonsToRemove": ["select2d", "lasso2d"],
    }


def _png_export_row(prefix, *, resolution="Разрешение"):
    """«Сохранить PNG» under a figure, as on the «Визуализация» tab."""
    return dmc.Group(
        [
            dmc.Button(
                "Сохранить PNG",
                id=f"{prefix}-png-button",
                variant="default",
                className="vis-secondary-btn",
                size="xs",
                leftSection=DashIconify(icon="tabler:photo-down", width=16),
            ),
            dmc.Text(resolution, size="sm", c="dimmed"),
            dmc.SegmentedControl(
                id=f"{prefix}-png-scale",
                data=[{"label": f"×{factor}", "value": str(factor)} for factor in (1, 2, 3, 4)],
                value="3",
                size="xs",
            ),
        ],
        id=f"{prefix}-png-row",
        style=_HIDDEN,
        gap="sm",
        align="center",
        justify="center",
        mt=4,
    )


def _segmented(component_id, value, options):
    return dmc.SegmentedControl(
        id=component_id,
        value=value,
        data=[{"value": option_value, "label": label} for option_value, label in options],
        fullWidth=True,
        size="sm",
    )


def _captioned(caption, control):
    return html.Div([dmc.Text(caption, size="sm", fw=500, mb=4), control])


def _number(component_id, label, value, min_value, max_value, step, decimals=False):
    decimal_kwargs = {"allowDecimal": True, "decimalScale": 2} if decimals else {"allowDecimal": False}
    return dmc.NumberInput(
        id=component_id,
        label=label,
        value=value,
        min=min_value,
        max=max_value,
        step=step,
        w="100%",
        **decimal_kwargs,
    )


def _rms_label(suffix):
    return translate(_RMS_LABELS[suffix], "ru")


def _rms_caption(suffix):
    return html.Span(translate(_RMS_CAPTIONS[suffix], "ru"), id=_RMS_PREFIX + suffix)


def _rms_choices(suffix):
    return [(value, translate(key, "ru")) for value, key in _RMS_CHOICES[suffix]]


def _rms_settings():
    map_section = html.Div(
        id="inversion-rms-map-settings",
        children=dmc.Stack(
            gap=10,
            children=[
                dmc.Divider(),
                _section_title(_rms_caption("map-title")),
                dmc.Select(
                    id="inversion-rms-map-render-mode",
                    label=_rms_label("map-render-mode"),
                    value="component_bubble_maps",
                    data=[{"value": value, "label": label} for value, label in _rms_choices("map-render-mode")],
                    clearable=False,
                    allowDeselect=False,
                ),
                html.Div(
                    dmc.Select(
                        id="inversion-rms-map-component",
                        label=_rms_label("map-component"),
                        value="Zxy",
                        data=["Zxx", "Zxy", "Zyx", "Zyy", "Wzx", "Wzy"],
                        clearable=False,
                        allowDeselect=False,
                    ),
                    id="inversion-rms-map-component-col",
                    style=_HIDDEN,
                ),
                _captioned(
                    _rms_caption("map-period-mode-caption"),
                    _segmented(
                        "inversion-rms-map-period-mode",
                        "all",
                        _rms_choices("map-period-mode"),
                    ),
                ),
                dmc.Grid(
                    [
                        dmc.GridCol(
                            dmc.Select(
                                id="inversion-rms-map-period",
                                label=translate("period", "ru"),
                                data=[],
                                value=None,
                                clearable=False,
                                allowDeselect=False,
                            ),
                            id="inversion-rms-map-period-col",
                            style=_HIDDEN,
                            span=8,
                        ),
                        dmc.GridCol(
                            _number("inversion-rms-map-period-index", _rms_label("map-period-index"), 1, 1, 1, 1),
                            id="inversion-rms-map-period-index-col",
                            style=_HIDDEN,
                            span=4,
                        ),
                    ],
                    gutter="md",
                ),
                dmc.Grid(
                    [
                        dmc.GridCol(
                            _number("inversion-rms-map-symbol-size", _rms_label("map-symbol-size"), 8, 2, 60, 1),
                            span=12,
                        ),
                        dmc.GridCol(
                            _number(
                                "inversion-rms-map-symbol-spacing",
                                _rms_label("map-symbol-spacing"),
                                1.0,
                                0,
                                10,
                                0.1,
                                decimals=True,
                            ),
                            span=12,
                        ),
                    ],
                    id="inversion-rms-map-symbol-settings",
                    style=_HIDDEN,
                    gutter="md",
                ),
                dmc.Grid(
                    [
                        dmc.GridCol(
                            _number("inversion-rms-map-bubble-radius", _rms_label("map-bubble-radius"), 5, 2, 120, 1),
                            span=6,
                        ),
                        dmc.GridCol(
                            _number(
                                "inversion-rms-map-bubble-opacity",
                                _rms_label("map-bubble-opacity"),
                                0.8,
                                0.05,
                                1,
                                0.05,
                                decimals=True,
                            ),
                            span=6,
                        ),
                        dmc.GridCol(
                            _number(
                                "inversion-rms-map-bubble-line-width",
                                _rms_label("map-bubble-line-width"),
                                0.7,
                                0,
                                10,
                                0.1,
                                decimals=True,
                            ),
                            span=6,
                        ),
                    ],
                    id="inversion-rms-map-bubble-settings",
                    gutter="md",
                ),
                dmc.Checkbox(
                    id="inversion-rms-show-station-labels",
                    label=_rms_label("show-station-labels"),
                    checked=False,
                ),
            ],
        ),
    )

    return html.Div(
        id="nrms-rms-settings",
        children=dmc.Stack(
            gap=14,
            children=[
                _section_title(_rms_caption("panels-title")),
                dmc.CheckboxGroup(
                    id="inversion-rms-panels",
                    value=["map", "period", "station"],
                    children=dmc.Group(
                        [
                            dmc.Checkbox(id=f"inversion-rms-panel-{panel}", label=_rms_label(f"panel-{panel}"), value=panel)
                            for panel in ("map", "period", "station")
                        ],
                        gap="md",
                    ),
                ),
                dmc.Divider(),
                _section_title(_rms_caption("scale-title")),
                _clip_bounds_grid(
                    "inversion-rms-range",
                    translate(_RMS_CAPTIONS["range-caption"], "ru"),
                    [
                        (
                            "nRMS",
                            [
                                dmc.NumberInput(
                                    id=f"inversion-rms-{bound}",
                                    value=value,
                                    min=min_value,
                                    max=1000,
                                    step=0.5,
                                    allowDecimal=True,
                                    decimalScale=2,
                                    w="100%",
                                )
                                for bound, value, min_value in (("min", 0, 0), ("max", 5, 0.1))
                            ],
                        )
                    ],
                    from_text=translate("sections.from", "ru"),
                    to_text=translate("sections.to", "ru"),
                    text_ids=True,
                ),
                html.Div(
                    dmc.Select(
                        id="inversion-rms-colorscale",
                        label=_rms_label("colorscale"),
                        value="RdYlGn_r",
                        data=_RMS_COLORSCALES,
                        clearable=False,
                        allowDeselect=False,
                    ),
                    id="inversion-rms-colorscale-col",
                ),
                map_section,
                html.Div(
                    id="inversion-rms-period-settings",
                    children=dmc.Stack(
                        gap=10,
                        children=[
                            dmc.Divider(),
                            _section_title(_rms_caption("period-title")),
                            _captioned(
                                _rms_caption("period-aggregation-caption"),
                                _segmented(
                                    "inversion-rms-period-aggregation",
                                    "decade",
                                    _rms_choices("period-aggregation"),
                                ),
                            ),
                        ],
                    ),
                ),
                html.Div(
                    id="inversion-rms-station-settings",
                    children=dmc.Stack(
                        gap=10,
                        children=[
                            dmc.Divider(),
                            _section_title(_rms_caption("station-title")),
                            _captioned(
                                _rms_caption("summary-mode-caption"),
                                _segmented(
                                    "inversion-rms-summary-mode",
                                    "summary",
                                    _rms_choices("summary-mode"),
                                ),
                            ),
                        ],
                    ),
                ),
                dmc.Divider(),
                _section_title(_rms_caption("appearance-title")),
                dmc.Grid(
                    [
                        dmc.GridCol(
                            dmc.Select(
                                id="inversion-rms-font-family",
                                label=_rms_label("font-family"),
                                value=SLICE_FONT_FAMILY_DEFAULT,
                                data=[dict(option) for option in SLICE_FONT_FAMILY_OPTIONS],
                                clearable=False,
                                allowDeselect=False,
                            ),
                            span=6,
                        ),
                        dmc.GridCol(_number("inversion-rms-font-size", _rms_label("font-size"), 14, 6, 40, 1), span=6),
                        dmc.GridCol(_number("inversion-rms-figure-width", _rms_label("figure-width"), 100, 20, 100, 5), span=6),
                        dmc.GridCol(
                            _number("inversion-rms-figure-height", _rms_label("figure-height"), 400, 200, 4000, 20),
                            span=6,
                        ),
                    ],
                    gutter="md",
                ),
                _captioned(
                    _rms_caption("exponent-format-caption"),
                    _segmented(
                        "inversion-rms-exponent-format",
                        "power",
                        _rms_choices("exponent-format"),
                    ),
                ),
            ],
        ),
    )


def _convergence_settings():
    return dmc.Stack(
        gap=14,
        children=[
            _section_title("Сходимость инверсии"),
            dcc.Upload(
                id="nlcg-log-upload",
                multiple=True,
                accept=".log,.LOG,.txt,.TXT,.cnv,.CNV",
                children=dmc.Button(
                    "Импортировать .log / .cnv",
                    variant="outline",
                    size="sm",
                    fullWidth=True,
                ),
            ),
            dmc.Checkbox(id="nlcg-log-show-only-nrms", label="Только nRMS", checked=False),
            html.Div(
                dmc.Checkbox(id="nlcg-log-label-by-alpha", label="Подписи по α", checked=False),
                id="nlcg-log-label-by-alpha-col",
                style=_HIDDEN,
            ),
            dmc.Divider(),
            _section_title("Оформление"),
            dmc.Grid(
                [
                    dmc.GridCol(
                        dmc.Select(
                            id="nlcg-log-font-family",
                            label="Шрифт",
                            value=SLICE_FONT_FAMILY_DEFAULT,
                            data=[dict(option) for option in SLICE_FONT_FAMILY_OPTIONS],
                            clearable=False,
                            allowDeselect=False,
                        ),
                        span=6,
                    ),
                    dmc.GridCol(_number("nlcg-log-font-size", "Размер шрифта, px", 14, 6, 40, 1), span=6),
                    dmc.GridCol(_number("nlcg-log-figure-width", "Ширина рисунка, %", 100, 20, 100, 5), span=6),
                    dmc.GridCol(_number("nlcg-log-figure-height", "Высота рисунка, px", 780, 280, 3000, 20), span=6),
                    dmc.GridCol(
                        _number("nlcg-log-line-width", "Толщина линии", 2, 0.5, 8, 0.5, decimals=True),
                        span=6,
                    ),
                    dmc.GridCol(_number("nlcg-log-marker-size", "Размер маркера", 5, 1, 18, 1), span=6),
                ],
                gutter="md",
            ),
            _captioned(
                "Запись степеней",
                _segmented(
                    "nlcg-log-exponent-format",
                    "power",
                    [("none", "нет"), ("E", "E"), ("power", "10ⁿ"), ("SI", "SI"), ("B", "B")],
                ),
            ),
            _misfit_history_settings(),
        ],
    )


def _optional_bounds(prefix, label, step, decimals):
    """«от / до» pair; empty input means no limit."""
    decimal_kwargs = {"allowDecimal": True} if decimals else {"allowDecimal": False}
    return (
        label,
        [
            dmc.NumberInput(id=f"{prefix}-{bound}", value=None, min=0, step=step, w="100%", **decimal_kwargs)
            for bound in ("min", "max")
        ],
    )


def _misfit_history_settings():
    advanced = dmc.Accordion(
        value=None,
        variant="contained",
        children=dmc.AccordionItem(
            value="advanced",
            children=[
                dmc.AccordionControl("Дополнительно"),
                dmc.AccordionPanel(
                    dmc.Stack(
                        gap=10,
                        children=[
                            dmc.Text(
                                "Ранги legacy-норм по убыванию: Q67 = w[int(0.33·N+0.5)], Q75 = w[int(0.25·N+0.5)]",
                                size="xs",
                                c="dimmed",
                            ),
                            dmc.Grid(
                                [
                                    dmc.GridCol(
                                        _number("misfit-history-q67-fraction", "Доля для Q67", 0.33, 0.01, 0.99, 0.01, decimals=True),
                                        span=6,
                                    ),
                                    dmc.GridCol(
                                        _number("misfit-history-q75-fraction", "Доля для Q75", 0.25, 0.01, 0.99, 0.01, decimals=True),
                                        span=6,
                                    ),
                                    dmc.GridCol(
                                        dmc.NumberInput(
                                            id="misfit-history-period-rtol",
                                            label="Допуск периода (отн.)",
                                            value=5.5e-6,
                                            min=0,
                                            step=1e-6,
                                            allowDecimal=True,
                                            decimalScale=10,
                                            w="100%",
                                        ),
                                        span=6,
                                    ),
                                    dmc.GridCol(
                                        dmc.NumberInput(
                                            id="misfit-history-log-tolerance",
                                            label="Допуск RMS к журналу",
                                            value=1e-5,
                                            min=0,
                                            step=1e-6,
                                            allowDecimal=True,
                                            decimalScale=10,
                                            w="100%",
                                        ),
                                        span=6,
                                    ),
                                ],
                                gutter="md",
                            ),
                        ],
                    )
                ),
            ],
        ),
    )
    return dmc.Stack(
        gap=14,
        children=[
            dmc.Divider(),
            _section_title("Невязки по итерациям"),
            dcc.Upload(
                id="misfit-history-upload",
                multiple=True,
                accept=".dat,.DAT,.csv,.CSV",
                children=dmc.Button(
                    "Импортировать отклики .dat / .csv",
                    variant="outline",
                    size="sm",
                    fullWidth=True,
                ),
            ),
            dmc.Text(
                "ModEM: отклики *_NNN.dat всех итераций, наблюдения — загруженный obs.dat. "
                "FEMTIC: result_*_iterN.csv, наблюдения и ошибки — из тех же файлов.",
                size="xs",
                c="dimmed",
            ),
            _captioned(
                "Величина",
                _segmented(
                    "misfit-history-quantity",
                    "RMS",
                    [("RMS", "|Δ|/σ"), ("MSF", "|Δ| (MSF) и σ (ERR)")],
                ),
            ),
            _captioned(
                "Представление",
                _segmented("misfit-history-mode", "norms", [("norms", "Все нормы"), ("groups", "Одна норма, группы")]),
            ),
            dmc.Select(
                id="misfit-history-grouping",
                label="Группировка панелей",
                value="component_part",
                data=[
                    {"value": "component_part", "label": "По компонентам, Re и Im отдельно"},
                    {"value": "component", "label": "По компонентам (Re + Im)"},
                    {"value": "main_additional", "label": "Главные / Дополнительные / W"},
                    {"value": "type", "label": "По типу данных (Z, W, M)"},
                    {"value": "part", "label": "Re / Im"},
                    {"value": "single", "label": "Общий график"},
                    {"value": "decade", "label": "По декадам периодов"},
                ],
                clearable=False,
                allowDeselect=False,
            ),
            html.Div(
                id="misfit-history-norms-settings",
                children=dmc.Stack(
                    gap=10,
                    children=[
                        dmc.CheckboxGroup(
                            id="misfit-history-statistics",
                            label="Нормы",
                            value=["Q25", "Q33", "MED", "Q67", "Q75", "L2"],
                            children=dmc.Group(
                                [
                                    dmc.Checkbox(label=name, value=name)
                                    for name in ("Q10", "Q25", "Q33", "MED", "Q67", "Q75", "Q90", "L2")
                                ],
                                gap="sm",
                            ),
                        ),
                        _captioned(
                            "Вид",
                            _segmented(
                                "misfit-history-view",
                                "bands",
                                [("bands", "Полосы"), ("lines", "Линии")],
                            ),
                        ),
                        dmc.Text(
                            "Полосы: Q10–Q90, Q25–Q75, Q33–Q67 при обеих отмеченных границах; MED и L2 — линии. "
                            "Компоненты группы объединяются в одну выборку.",
                            size="xs",
                            c="dimmed",
                        ),
                    ],
                ),
            ),
            html.Div(
                id="misfit-history-groups-settings",
                style=_HIDDEN,
                children=dmc.Stack(
                    gap=10,
                    children=[
                        dmc.Select(
                            id="misfit-history-norm",
                            label="Норма",
                            value="L2",
                            data=["Q10", "Q25", "Q33", "MED", "Q67", "Q75", "Q90", "L2"],
                            clearable=False,
                            allowDeselect=False,
                        ),
                        _captioned(
                            "Внутри группы",
                            _segmented(
                                "misfit-history-combine",
                                "separate",
                                [("separate", "Отдельные линии"), ("combine", "Объединить")],
                            ),
                        ),
                    ],
                ),
            ),
            dmc.Group(
                [
                    dmc.Checkbox(id="misfit-history-overall", label="OVERALL", checked=True),
                    dmc.Checkbox(id="misfit-history-shared-y", label="Общая шкала Y", checked=True),
                    dmc.Checkbox(id="misfit-history-show-n", label="N в заголовках", checked=False),
                    html.Div(
                        dmc.Checkbox(id="misfit-history-show-error", label="Линии ERR (σ)", checked=True),
                        id="misfit-history-show-error-col",
                        style=_HIDDEN,
                    ),
                ],
                gap="md",
            ),
            dmc.MultiSelect(
                id="misfit-history-components",
                label="Компоненты (пусто — все)",
                data=[],
                value=[],
                clearable=True,
            ),
            dmc.MultiSelect(
                id="misfit-history-stations",
                label="Пункты (пусто — все)",
                data=[],
                value=[],
                searchable=True,
                clearable=True,
            ),
            _clip_bounds_grid(
                "misfit-history-ranges",
                "Пределы (пусто — без ограничения)",
                [
                    _optional_bounds("misfit-history-period", "Период, с", 0.1, True),
                    _optional_bounds("misfit-history-iteration", "Итерации", 1, False),
                ],
            ),
            dmc.Grid(
                [
                    dmc.GridCol(
                        dmc.NumberInput(
                            id="misfit-history-final-iteration",
                            label="Отметка итерации",
                            value=None,
                            min=0,
                            step=1,
                            allowDecimal=False,
                            w="100%",
                        ),
                        span=6,
                    ),
                    dmc.GridCol(_number("misfit-history-columns", "Столбцов", 4, 1, 6, 1), span=6),
                    dmc.GridCol(
                        _number("misfit-history-vertical-gap", "Промежуток по вертикали, px", 95, 20, 300, 5),
                        span=6,
                    ),
                    dmc.GridCol(
                        _number("misfit-history-horizontal-gap", "Промежуток по горизонтали, %", 8, 1, 30, 1),
                        span=6,
                    ),
                    dmc.GridCol(
                        _number("misfit-history-row-height", "Высота строки, px", 250, 150, 1000, 10),
                        span=6,
                    ),
                    dmc.GridCol(
                        _number("misfit-history-line-width", "Толщина линии", 2, 0.5, 8, 0.5, decimals=True),
                        span=6,
                    ),
                    dmc.GridCol(
                        _number("misfit-history-marker-size", "Маркер (0 — нет)", 0, 0, 18, 1),
                        span=6,
                    ),
                ],
                gutter="md",
            ),
            _captioned(
                "Ось Y",
                _segmented(
                    "misfit-history-y-scale",
                    "auto",
                    [("auto", "Авто"), ("log", "log"), ("linear", "linear")],
                ),
            ),
            dmc.Text(
                "Авто: |Δ|/σ и невязки Z — log; невязки W и M — linear.",
                size="xs",
                c="dimmed",
            ),
            dmc.Button(
                "Сохранить таблицу CSV",
                id="misfit-history-csv-button",
                variant="default",
                size="xs",
                leftSection=DashIconify(icon="tabler:table-down", width=16),
            ),
            advanced,
        ],
    )


def build_nrms_tab_layout():
    plotly_locale = {"locale": "ru", "locales": {"ru": {"dictionary": PLOTLY_RU_DICTIONARY}}}
    rms_figures = html.Div(
        id="nrms-rms-figures",
        children=[
            html.Div(id="rms-analysis-message", style={"width": "100%"}),
            dcc.Graph(
                id="inversion-rms-map-graph",
                figure={},
                responsive=True,
                style=_HIDDEN,
                config={**_png_config("mt_inversion_rms_map"), **plotly_locale},
            ),
            _png_export_row("inversion-rms-map", resolution=_rms_caption("map-png-resolution-caption")),
            dcc.Graph(
                id="inversion-rms-side-graph",
                figure={},
                responsive=True,
                style=_HIDDEN,
                config={**_png_config("mt_inversion_rms_panels"), **plotly_locale},
            ),
            _png_export_row("inversion-rms-side", resolution=_rms_caption("side-png-resolution-caption")),
        ],
        style={"containerType": "inline-size"},
    )
    return _figures_and_settings_row("nrms-tab", rms_figures, _rms_settings())


def build_convergence_tab_layout():
    figure = html.Div(
        [
            html.Div(id="nlcg-log-section", style={"width": "100%"}, children=dmc.Text(CONVERGENCE_HINT, size="sm", c="dimmed")),
            dcc.Graph(
                id="nlcg-log-graph",
                figure={},
                responsive=True,
                style=_HIDDEN,
                config=_png_config("convergence_history"),
            ),
            _png_export_row("nlcg-log"),
            html.Div(id="misfit-history-section", style={"width": "100%", "marginTop": "16px"}),
            dcc.Graph(
                id="misfit-history-graph",
                figure={},
                responsive=True,
                style=_HIDDEN,
                config=_png_config("misfit_history"),
            ),
            _png_export_row("misfit-history"),
            dcc.Download(id="misfit-history-download"),
        ],
    )
    return _figures_and_settings_row("convergence-tab", figure, _convergence_settings())


def _figures_and_settings_row(prefix, figures, settings):
    """Figures on the left, the 380 px settings panel on the right."""
    left_container = html.Div(
        figures,
        id=f"{prefix}-container-left",
        style={
            "flex": "1",
            "minWidth": "0",
            "height": "100%",
            "overflow": "auto",
            "padding": "12px",
            "boxSizing": "border-box",
        },
    )
    right_container = html.Div(
        settings,
        id=f"{prefix}-controls-right",
        style={
            "width": _SETTINGS_PANEL_WIDTH,
            "minWidth": _SETTINGS_PANEL_WIDTH,
            "height": "100%",
            "overflowY": "auto",
            "padding": "12px",
            "boxSizing": "border-box",
            "backgroundColor": "#f8f9fa",
            "borderLeft": "1px solid #e5e7eb",
        },
    )
    return html.Div(
        id=f"{prefix}-row",
        style={
            "display": "flex",
            # Full window height minus the main tab bar.
            "height": "calc(100vh - 42px)",
            "overflow": "hidden",
        },
        children=[left_container, right_container],
    )
