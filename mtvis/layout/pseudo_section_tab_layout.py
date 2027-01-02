from dash import dcc, html
import dash_mantine_components as dmc

from mtvis.color_scales import SCALE_OPTIONS
from mtvis.layout.main_layout import _clip_bounds_grid, _help_icon
from mtvis.sections_plotting import (
    PSEUDO_COLORSCALE_DEFAULTS,
    PSEUDO_FIGURE_HEIGHT_RANGE,
    PSEUDO_FIGURE_WIDTH_RANGE,
    PSEUDO_FONT_SIZE_DEFAULT,
    PSEUDO_FONT_SIZE_RANGE,
    PSEUDO_TITLE_FONT_SIZE_DEFAULT,
    SLICE_FONT_FAMILY_DEFAULT,
    SLICE_FONT_FAMILY_OPTIONS,
)

_SETTINGS_PANEL_WIDTH = "380px"


def _section_title(text, help_text=None):
    title = dmc.Title(text, order=5)
    if help_text is None:
        return dmc.Box(title, mb=-4)
    return dmc.Group([title, _help_icon(help_text)], gap=4, mb=-4)


def _range_input(input_id, step, value=None):
    return dmc.NumberInput(
        id=input_id,
        value=value,
        placeholder="авто",
        step=step,
        debounce=500,
        allowDecimal=True,
        w="100%",
    )


def _labelled(text, help_text):
    return dmc.Group([html.Span(text), _help_icon(help_text)], gap=4, wrap="nowrap")


def _palette_grid(rows):
    """Rows of «quantity | palette | Инвертировать», aligned like the «от / до» grids."""
    cells = []
    for label, key in rows:
        name, invert = PSEUDO_COLORSCALE_DEFAULTS[key]
        cells.extend(
            [
                dmc.Text(label, size="sm"),
                dmc.Select(
                    id=f"pseudo-{key}-colorscale",
                    value=name,
                    data=[dict(option) for option in SCALE_OPTIONS],
                    searchable=True,
                    clearable=False,
                    allowDeselect=False,
                ),
                dmc.Checkbox(id=f"pseudo-{key}-invert", label="Инвертировать", checked=invert),
            ]
        )
    return html.Div(
        cells,
        style={
            "display": "grid",
            "gridTemplateColumns": "88px minmax(0, 1fr) auto",
            "gap": "6px 8px",
            "alignItems": "center",
        },
    )


def _block_caption(text):
    return dmc.Text(text, size="sm", fw=500)


def _range_grid(block_id, caption, rows):
    return _clip_bounds_grid(
        block_id,
        html.Span(caption, id=f"{block_id}-caption"),
        rows,
        from_text=html.Span("от", id=f"{block_id}-from"),
        to_text=html.Span("до", id=f"{block_id}-to"),
    )


def build_pseudo_section_tab_layout():
    # Same split as «2D срезы»: the figure and the settings scroll separately.
    left_container = html.Div(
        id="pseudo-tab-container-left",
        style={
            "flex": "1",
            "minWidth": "0",
            "height": "100%",
            "overflow": "auto",
            # The figure is sized to this panel: keep it when a scrollbar appears.
            "scrollbarGutter": "stable",
            "padding": "12px",
            "boxSizing": "border-box",
        },
        children=[html.Div(id="pseudo-section-container")],
    )

    controls = dmc.Stack(
        gap=14,
        children=[
            dmc.Button(
                "Построить псевдоразрезы",
                id="create-pseudo-section-button",
                variant="filled",
                size="sm",
                fullWidth=True,
            ),
            dmc.Text(id="pseudo-build-note", size="sm", c="dimmed", mt=-8),
            # Build triggers with the size of the figure panel (clientside).
            dcc.Store(id="pseudo-section-request"),
            # {"shown": None | "drawn" | "auto", "stale": bool}.
            dcc.Store(id="pseudo-build-state"),
            _section_title(
                html.Span("Невязка", id="pseudo-misfit-title"),
                html.Span("Невязка по пунктам — нижний ряд рисунка: нормированная невязка "
                "в каждом пункте МТЗ. Псевдоразрезы невязок — третий "
                "столбец: разность наблюденных и модельных lg ρк и φ "
                "на каждом периоде.", id="pseudo-misfit-help"),
            ),
            dmc.RadioGroup(
                id="pseudo-misfit-mode",
                value="rms",
                children=dmc.Stack(
                    [
                        dmc.Radio(label="Невязка по пунктам", value="rms", id="pseudo-mode-rms"),
                        dmc.Radio(label="Псевдоразрезы невязок", value="residual", id="pseudo-mode-residual"),
                    ],
                    gap=8,
                ),
            ),
            html.Div(
                id="pseudo-rms-settings",
                children=dmc.Stack(
                    gap=10,
                    children=[
                        _range_grid(
                            "pseudo-rms-range",
                            "Пределы оси",
                            [
                                (
                                    "nRMS",
                                    [
                                        _range_input("rms-min", 0.5, value=0),
                                        _range_input("rms-max", 0.5, value=5),
                                    ],
                                )
                            ],
                        ),
                        html.Div(
                            [
                                dmc.Group(
                                    [
                                        dmc.Text("Усреднение по периодам", id="pseudo-averaging-caption", size="sm", fw=500),
                                        _help_icon(
                                            html.Span("Нормированная невязка на периоде — "
                                            "|Zнабл − Zмод| / (√2·σ), σ — погрешность "
                                            "наблюдений. nRMS пункта — среднеквадратическое "
                                            "значение этих невязок по всем периодам "
                                            "(обычное определение nRMS). Среднее "
                                            "арифметическое меньше зависит от отдельных "
                                            "выбросов.", id="pseudo-averaging-help")
                                        ),
                                    ],
                                    gap=4,
                                    mb=4,
                                ),
                                dmc.SegmentedControl(
                                    id="pseudo-rms-averaging",
                                    value="rms",
                                    data=[
                                        {"label": "Среднеквадратическое", "value": "rms"},
                                        {"label": "Арифметическое", "value": "mean"},
                                    ],
                                    fullWidth=True,
                                ),
                            ]
                        ),
                    ],
                ),
            ),
            dmc.Divider(),
            _section_title(html.Span("Цветовые шкалы", id="pseudo-colors-title")),
            _block_caption(html.Span("Наблюденные и модельные данные", id="pseudo-data-caption")),
            _palette_grid([(["ρ", html.Sub("к", id="pseudo-rho-subscript")], "rho"), ("φ", "phase")]),
            _range_grid(
                "pseudo-data-ranges",
                "Пределы шкал",
                [
                    (
                        ["ρ", html.Sub("к", id="pseudo-rho-range-subscript"),
                         html.Span(", Ом·м", id="pseudo-rho-range-units")],
                        [_range_input("rho-pseudo-min", 1), _range_input("rho-pseudo-max", 1)],
                    ),
                    (
                        "φ, °",
                        [_range_input("phase-pseudo-min", 1), _range_input("phase-pseudo-max", 1)],
                    ),
                ],
            ),
            html.Div(
                id="pseudo-residual-ranges",
                style={"display": "none"},
                children=dmc.Stack(
                    gap=14,
                    children=[
                        dmc.Group(
                            [
                                _block_caption(html.Span("Невязки (наблюденные − модельные)", id="pseudo-residual-caption")),
                                _help_icon(
                                    html.Span("Одна палитра для обеих невязок; для Δφ она "
                                    "развернута, как шкала φ относительно ρк.", id="pseudo-residual-help")
                                ),
                            ],
                            gap=4,
                        ),
                        _palette_grid([(
                            [html.Span("Δlg ρ", id="pseudo-residual-palette-label"),
                             html.Sub("к", id="pseudo-residual-palette-subscript"), ", Δφ"],
                            "residual",
                        )]),
                        _range_grid(
                            "pseudo-residual-range-grid",
                            "Пределы шкал",
                            [
                                (
                                    [html.Span("Δlg ρ", id="pseudo-rho-diff-label"), html.Sub("к", id="pseudo-rho-diff-subscript")],
                                    [
                                        _range_input("rho-diff-pseudo-min", 0.1),
                                        _range_input("rho-diff-pseudo-max", 0.1),
                                    ],
                                ),
                                (
                                    "Δφ, °",
                                    [
                                        _range_input("phase-diff-pseudo-min", 1),
                                        _range_input("phase-diff-pseudo-max", 1),
                                    ],
                                ),
                            ],
                        ),
                    ],
                ),
            ),
            dmc.Divider(),
            _section_title(html.Span("Оформление", id="pseudo-appearance-title")),
            dmc.Grid(
                [
                    dmc.GridCol(
                        dmc.Select(
                            id="pseudo-font-family",
                            label="Шрифт",
                            value=SLICE_FONT_FAMILY_DEFAULT,
                            data=[dict(option) for option in SLICE_FONT_FAMILY_OPTIONS],
                            clearable=False,
                            allowDeselect=False,
                        ),
                        span=12,
                    ),
                    dmc.GridCol(
                        dmc.NumberInput(
                            id="pseudo-font-size",
                            label="Размер подписей, px",
                            value=PSEUDO_FONT_SIZE_DEFAULT,
                            min=PSEUDO_FONT_SIZE_RANGE[0],
                            max=PSEUDO_FONT_SIZE_RANGE[1],
                            step=1,
                            debounce=500,
                            allowDecimal=False,
                            w="100%",
                        ),
                        span=6,
                    ),
                    dmc.GridCol(
                        dmc.NumberInput(
                            id="pseudo-title-font-size",
                            label="Размер заголовков, px",
                            value=PSEUDO_TITLE_FONT_SIZE_DEFAULT,
                            min=PSEUDO_FONT_SIZE_RANGE[0],
                            max=PSEUDO_FONT_SIZE_RANGE[1],
                            step=1,
                            debounce=500,
                            allowDecimal=False,
                            w="100%",
                        ),
                        span=6,
                    ),
                    dmc.GridCol(
                        dmc.NumberInput(
                            id="pseudo-figure-width",
                            label=_labelled(
                                html.Span("Ширина рисунка, px", id="pseudo-figure-width-label"),
                                html.Span("Размеры всего рисунка; с ними же он сохраняется "
                                "в PNG. Пустое поле — по размеру окна в момент "
                                "построения. Заданные размеры дают одинаковый "
                                "рисунок на любом экране.", id="pseudo-figure-size-help"),
                            ),
                            value=None,
                            placeholder="по окну",
                            min=PSEUDO_FIGURE_WIDTH_RANGE[0],
                            max=PSEUDO_FIGURE_WIDTH_RANGE[1],
                            step=50,
                            debounce=500,
                            allowDecimal=False,
                            w="100%",
                        ),
                        span=6,
                    ),
                    dmc.GridCol(
                        dmc.NumberInput(
                            id="pseudo-figure-height",
                            label="Высота рисунка, px",
                            value=None,
                            placeholder="по окну",
                            min=PSEUDO_FIGURE_HEIGHT_RANGE[0],
                            max=PSEUDO_FIGURE_HEIGHT_RANGE[1],
                            step=50,
                            debounce=500,
                            allowDecimal=False,
                            w="100%",
                        ),
                        span=6,
                    ),
                ],
                gutter="md",
            ),
            dmc.Checkbox(
                id="pseudo-direction-show",
                label="Стороны света на концах профиля",
                checked=True,
            ),
            dmc.Grid(
                [
                    dmc.GridCol(
                        dmc.TextInput(
                            id="pseudo-direction-left",
                            label="Левый конец",
                            placeholder="авто",
                            debounce=500,
                        ),
                        span=6,
                    ),
                    dmc.GridCol(
                        dmc.TextInput(
                            id="pseudo-direction-right",
                            label="Правый конец",
                            placeholder="авто",
                            debounce=500,
                        ),
                        span=6,
                    ),
                ],
                gutter="md",
            ),
        ],
    )
    right_container = html.Div(
        controls,
        id="pseudo-tab-controls-right",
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
        id="pseudo-tab-row",
        style={
            "display": "flex",
            # Full window height minus the main tab bar.
            "height": "calc(100vh - 42px)",
            "overflow": "hidden",
        },
        children=[left_container, right_container],
    )
