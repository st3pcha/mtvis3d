from dash import dcc, html
import dash_mantine_components as dmc

from mtvis.layout.nrms_tab_layout import _HIDDEN, _captioned, _number, _segmented
from mtvis.layout.pseudo_section_tab_layout import _SETTINGS_PANEL_WIDTH, _section_title

_COMPONENT_PRESETS = [
    {"value": "rho_xy_yx_phase_xy_yx", "label": "Rhoxy+Rhoyx+PhaseZxy+PhaseZyx"},
    {"value": "rho_xy_phase_xy", "label": "Rhoxy+PhaseZxy"},
    {"value": "rho_yx_phase_yx", "label": "Rhoyx+PhaseZyx"},
    {"value": "tx_ty_real_imag", "label": "Tx+Ty(Re+Im)"},
    {"value": "tx_real_imag", "label": "Tx(Re+Im)"},
    {"value": "ty_real_imag", "label": "Ty(Re+Im)"},
    {"value": "induction_arrows", "label": "Индукционные стрелки"},
    {"value": "zxx_abs_phase", "label": "|Zxx|+PhaseZxx"},
    {"value": "zyy_abs_phase", "label": "|Zyy|+PhaseZyy"},
]


def _bound_input(component_id, step, min_value=None):
    return dmc.NumberInput(
        id=component_id,
        value=None,
        min=min_value,
        step=step,
        allowDecimal=True,
        w="100%",
    )


def _bounds_grid(block_id, rows):
    """Rows of «от / до» inputs; the block and each row can be hidden by their ids.

    A row with ``max_only`` set has just the «до» input (a symmetric axis).
    """
    cells = [html.Div(), dmc.Text("от", size="xs", c="dimmed"), dmc.Text("до", size="xs", c="dimmed")]
    for row_id, label, prefix, step, min_value, *max_only in rows:
        cells.append(
            html.Div(
                [
                    dmc.Text(label, size="sm"),
                    html.Div() if max_only else _bound_input(f"{prefix}-min", step, min_value),
                    _bound_input(f"{prefix}-max", step, min_value),
                ],
                id=row_id,
                style={"display": "contents"},
            )
        )
    return html.Div(
        html.Div(
            cells,
            style={
                "display": "grid",
                "gridTemplateColumns": "128px minmax(0, 1fr) minmax(0, 1fr)",
                "gap": "6px 8px",
                "alignItems": "center",
            },
        ),
        id=block_id,
    )


def _data_section():
    return dmc.Stack(
        gap=10,
        children=[
            _section_title("Данные"),
            dmc.Group(
                [
                    dmc.Checkbox(id="observed-curves-show-observed", label="Наблюденные", checked=True),
                    dmc.Checkbox(id="observed-curves-show-modelled", label="Модельные", checked=True),
                ],
                gap="md",
            ),
            dmc.Checkbox(id="observed-curves-show-ci", label="Доверительные интервалы", checked=True),
        ],
    )


def _stations_section():
    return dmc.Stack(
        gap=10,
        children=[
            _section_title("Пикеты"),
            _segmented(
                "observed-curves-view-mode",
                "grid",
                [("single", "Один пикет"), ("compare", "Выбор пикетов"), ("grid", "Все пикеты")],
            ),
            html.Div(
                dmc.Select(
                    id="observed-curves-station-select",
                    label="Выбор пикета",
                    data=[],
                    value=None,
                    searchable=True,
                    clearable=False,
                ),
                id="observed-curves-station-select-col",
                style=_HIDDEN,
            ),
            html.Div(
                dmc.MultiSelect(
                    id="observed-curves-station-multiselect",
                    label="Выбор пикетов",
                    data=[],
                    value=[],
                    searchable=True,
                    clearable=True,
                ),
                id="observed-curves-station-multiselect-col",
                style=_HIDDEN,
            ),
            dmc.Grid(
                [
                    dmc.GridCol(
                        _number("observed-curves-columns", "Столбцов", 4, 1, 8, 1),
                        id="observed-curves-columns-col",
                        span=6,
                    ),
                    dmc.GridCol(
                        _number("observed-curves-stations-per-page", "Пикетов на странице", 24, 1, 80, 1),
                        id="observed-curves-stations-per-page-col",
                        span=6,
                    ),
                    dmc.GridCol(
                        _number("observed-curves-page", "Страница", 1, 1, 1, 1),
                        id="observed-curves-page-col",
                        span=6,
                    ),
                ],
                gutter="md",
            ),
        ],
    )


def _components_section():
    return dmc.Stack(
        gap=10,
        children=[
            _section_title("Компоненты"),
            dmc.Select(
                id="observed-curves-component-preset",
                value="rho_xy_yx_phase_xy_yx",
                data=_COMPONENT_PRESETS,
                clearable=False,
                allowDeselect=False,
            ),
            html.Div(
                dmc.Stack(
                    gap=10,
                    children=[
                        _captioned(
                            "Направление стрелок",
                            _segmented(
                                "observed-curves-arrow-convention",
                                "wiese",
                                [("wiese", "Визе"), ("parkinson", "Паркинсон")],
                            ),
                        ),
                        _number("observed-curves-arrow-period-step", "Шаг по периодам", 1, 1, 100, 1),
                    ],
                ),
                id="observed-curves-arrow-settings",
                style=_HIDDEN,
            ),
        ],
    )


def _scale_section():
    return html.Div(
        id="observed-curves-scale-section",
        children=dmc.Stack(
            gap=10,
            children=[
                dmc.Divider(),
                _section_title("Масштаб"),
                dmc.Checkbox(
                    id="observed-curves-common-period-range",
                    label="Общий диапазон периодов",
                    checked=True,
                ),
                _bounds_grid(
                    "observed-curves-period-range-fields",
                    [("observed-curves-period-row", "T, с", "observed-curves-period", 0.1, 0)],
                ),
                dmc.Checkbox(
                    id="observed-curves-common-y-range",
                    label="Общий диапазон верт. шкал",
                    checked=True,
                ),
                html.Div(
                    dmc.Checkbox(
                        id="observed-curves-y-range-include-ci",
                        label="с учетом дов. интервалов",
                        checked=True,
                    ),
                    id="observed-curves-y-range-include-ci-col",
                ),
                _bounds_grid(
                    "observed-curves-y-range-fields",
                    [
                        ("observed-curves-rho-row", "ρa, Ом·м", "observed-curves-rho", 1, 0),
                        ("observed-curves-zmag-row", "|Z|, [mV/km]/[nT]", "observed-curves-zmag", 0.1, 0),
                        ("observed-curves-phase-row", "φ, °", "observed-curves-phase", 1, None),
                        ("observed-curves-reim-row", "Re/Im", "observed-curves-reim", 0.1, None),
                        ("observed-curves-arrow-row", "|W|", "observed-curves-arrow", 0.05, 0, True),
                    ],
                ),
            ],
        ),
    )


def _appearance_section():
    return dmc.Stack(
        gap=10,
        children=[
            _section_title("Оформление"),
            dmc.Grid(
                [
                    dmc.GridCol(_number("observed-curves-figure-width", "Ширина рисунка, %", 100, 30, 100, 5), span=6),
                    dmc.GridCol(_number("observed-curves-subplot-height", "Высота панели, px", 170, 120, 700, 20), span=6),
                    dmc.GridCol(_number("observed-curves-font-size", "Размер шрифта", 16, 8, 32, 1), span=6),
                    dmc.GridCol(
                        _number("observed-curves-line-width", "Толщина линии", 1.5, 0.5, 8, 0.5, decimals=True),
                        span=6,
                    ),
                    dmc.GridCol(_number("observed-curves-marker-size", "Размер маркера", 4, 1, 18, 1), span=6),
                    dmc.GridCol(
                        _number("observed-curves-frame-width", "Толщина рамки, px", 0.5, 0, 4, 0.5, decimals=True),
                        span=6,
                    ),
                ],
                gutter="md",
            ),
            _captioned(
                "Формат экспоненты",
                _segmented(
                    "observed-curves-exponent-format",
                    "power",
                    [("none", "none"), ("E", "E"), ("power", "power"), ("SI", "SI"), ("B", "B")],
                ),
            ),
        ],
    )


def build_observed_curves_tab_layout():
    left_container = html.Div(
        [
            html.Div(id="observed-curves-section", style={"width": "100%"}),
        ],
        id="observed-curves-tab-container-left",
        style={
            "flex": "1",
            "minWidth": "0",
            "height": "100%",
            "overflow": "auto",
            "padding": "12px",
            "boxSizing": "border-box",
        },
    )
    controls = dmc.Stack(
        gap=14,
        children=[
            _data_section(),
            dmc.Divider(),
            _stations_section(),
            dmc.Divider(),
            _components_section(),
            _scale_section(),
            dmc.Divider(),
            _appearance_section(),
        ],
    )
    right_container = html.Div(
        controls,
        id="observed-curves-tab-controls-right",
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
        [
            dcc.Store(
                id="observed-curves-layout-settings-store",
                data={
                    "single": {"figure_width": 100, "subplot_height": 320},
                    "compare": {"figure_width": 100, "subplot_height": 170},
                    "grid": {"figure_width": 100, "subplot_height": 170},
                },
            ),
            # True: the curves changed while the tab was hidden.
            dcc.Store(id="observed-curves-outdated", data=True),
            html.Div(
                id="observed-curves-tab-row",
                style={
                    "display": "flex",
                    # Full window height minus the main tab bar.
                    "height": "calc(100vh - 42px)",
                    "overflow": "hidden",
                },
                children=[left_container, right_container],
            ),
        ]
    )
