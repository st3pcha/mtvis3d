from dash import dcc, html
import dash_mantine_components as dmc
import numpy as np

from mtvis.color_scales import DEFAULT_SCALE, SCALE_OPTIONS, default_nodes
from mtvis.layout.main_layout import _field_caption, _help_icon
from mtvis.plotly_views import COLORBAR_EDITOR_CONFIG
from mtvis.sections_plotting import (
    SLICE_COLORBAR_LENGTH_DEFAULT,
    SLICE_COLORBAR_LENGTH_RANGE,
    SLICE_SECTION_HEIGHT_RANGE,
    SLICE_VERTICAL_EXAGGERATION_DEFAULT,
    SLICE_VERTICAL_EXAGGERATION_RANGE,
    SLICE_FONT_FAMILY_DEFAULT,
    SLICE_FONT_FAMILY_OPTIONS,
    SLICE_FONT_SIZE_DEFAULT,
    SLICE_FONT_SIZE_RANGE,
    SLICE_LEGEND_LAYOUT_DEFAULT,
    SLICE_STATION_SIZE_DEFAULT,
    SLICE_STATION_SIZE_RANGE,
    SLICE_RASTER_DEFAULT_SIZE,
    SLICE_RASTER_MAX_SIZE,
    SLICE_RASTER_MIN_SIZE,
)


def _section_title(text):
    return dmc.Title(text, order=5, mb=-4)


def build_slice_tab_layout(clean_values, labels=None):
    labels = labels or {}

    def _label(key, fallback):
        return labels.get(key, fallback)

    # Empty colour range = taken from the section (see create_heatmap_callback).
    del clean_values

    # Same split as «Визуализация»: the section and the settings scroll separately.
    slice_tab_left_container = html.Div(
        id="slice-tab-container-left",
        style={
            "flex": "1",
            "minWidth": "0",
            "height": "100%",
            "overflowY": "auto",
            "padding": "12px",
            "boxSizing": "border-box",
        },
        children=[
            html.Div(
                id="profile-heatmap-container",
                style={"width": "100%", "height": "100%"},
            ),
            # Last zoom of the section (relayoutData with axis ranges).
            dcc.Store(id="profile-heatmap-viewport"),
        ],
    )

    # The scroll box is a plain div: a fixed-height Stack would squeeze its
    # children (buttons have overflow: hidden and shrink to nothing).
    slice_tab_controls = dmc.Stack(
        gap=14,
        children=[
            dmc.Button(
                "Построить разрез",
                id="create-profile-heatmap-button",
                variant="filled",
                size="sm",
                fullWidth=True,
            ),
            # Grey note: the figure is older than the profile or the data.
            dmc.Text(id="slice-build-note", size="sm", c="dimmed", mt=-8),
            # Orange note: the drawn stretch differs from the requested one
            # (filled by assets/slice_figure_fit.js, no callback writes it).
            dmc.Text(id="slice-fit-note", size="sm", c="orange", mt=-8, style={"display": "none"}),
            # {"shown": None | "drawn" | "auto", "stale": bool} (create_heatmap_callback).
            dcc.Store(id="slice-build-state"),
            # Colour scale first, as in the «Цветовая шкала» section of «Визуализация».
            _section_title(html.Span("Цветовая шкала", id="slice-colors-title")),
            dmc.Group(
                [
                    dmc.Select(
                        id="colorscale-name",
                        label="Палитра",
                        value=DEFAULT_SCALE,
                        data=[dict(option) for option in SCALE_OPTIONS],
                        searchable=True,
                        clearable=False,
                        allowDeselect=False,
                        style={"flex": "1", "minWidth": 0},
                    ),
                    # Padding centres the checkbox on the 36px select box.
                    html.Div(
                        dmc.Checkbox(id="invert-colors", label="Инвертировать", checked=True),
                        style={"paddingBottom": "10px"},
                    ),
                ],
                gap="sm",
                align="flex-end",
                wrap="nowrap",
            ),
            html.Div(
                [
                    _field_caption(html.Span("Узлы палитры", id="slice-palette-nodes-caption")),
                    dcc.Graph(
                        id="colorbar-editor",
                        style={"height": "60px", "width": "100%"},
                        config=COLORBAR_EDITOR_CONFIG,
                    ),
                    dmc.Button(
                        "Сбросить узлы", id="reset-nodes", size="xs", variant="default", mt=4
                    ),
                    dcc.Store(
                        id="colorscale-stops",
                        data=default_nodes(DEFAULT_SCALE),
                    ),
                ]
            ),
            # Rounded data range of the last full (unzoomed) section: kept while
            # zoomed, so that the colours do not change with the zoom.
            dcc.Store(id="slice-auto-color-range"),
            dmc.SimpleGrid(
                cols=2,
                spacing="md",
                children=[
                    dmc.NumberInput(
                        id="slice-value-min",
                        label="Минимум, Ом·м",
                        value=None,
                        placeholder="авто",
                        step=1,
                        debounce=500,
                        allowDecimal=True,
                        w="100%",
                    ),
                    dmc.NumberInput(
                        id="slice-value-max",
                        label="Максимум, Ом·м",
                        value=None,
                        placeholder="авто",
                        step=1,
                        debounce=500,
                        allowDecimal=True,
                        w="100%",
                    ),
                ],
            ),
            dmc.Divider(),
            _section_title(html.Span("Масштаб разреза", id="slice-scale-title")),
            dmc.Grid(
                [
                    dmc.GridCol(
                        dmc.NumberInput(
                            id="slice-max-depth",
                            label=_label("slice_max_depth", "Max depth, km"),
                            value=None,
                            placeholder="авто",
                            step=1,
                            debounce=500,
                            allowDecimal=True,
                            w="100%",
                        ),
                        span=6,
                    ),
                    dmc.GridCol(
                        dmc.NumberInput(
                            id="slice-vertical-exaggeration",
                            label=dmc.Group(
                                [
                                    html.Span(
                                        _label("slice_vertical_exaggeration", "Vertical exaggeration"),
                                        id="slice-vertical-exaggeration-label",
                                    ),
                                    _help_icon(
                                        html.Span("Во сколько раз вертикальный масштаб крупнее "
                                        "горизонтального: 1 — без искажения, 5 — глубины "
                                        "растянуты в 5 раз. Рисунок подстраивается под "
                                        "пропорции разреза. Пустое поле — разрез "
                                        "растягивается на всю панель без сохранения пропорций.",
                                        id="slice-vertical-exaggeration-help")
                                    ),
                                ],
                                gap=4,
                                wrap="nowrap",
                            ),
                            value=SLICE_VERTICAL_EXAGGERATION_DEFAULT,
                            placeholder="по окну",
                            min=SLICE_VERTICAL_EXAGGERATION_RANGE[0],
                            max=SLICE_VERTICAL_EXAGGERATION_RANGE[1],
                            step=1,
                            debounce=500,
                            allowDecimal=True,
                            w="100%",
                        ),
                        span=6,
                    ),
                    dmc.GridCol(
                        dmc.NumberInput(
                            id="slice-section-height",
                            label=dmc.Group(
                                [
                                    html.Span("Высота разреза, px", id="slice-section-height-label"),
                                    _help_icon(
                                        html.Span("Высота самого разреза, без подписей и шкалы. "
                                        "Ширина следует из длины профиля. При одинаковой "
                                        "глубине, растяжении по вертикали и высоте "
                                        "разрезы по разным профилям получают один масштаб "
                                        "и одинаковые шрифты, и их удобно сводить в один "
                                        "рисунок. Пустое поле — вписать разрез в окно.",
                                        id="slice-section-height-help")
                                    ),
                                ],
                                gap=4,
                                wrap="nowrap",
                            ),
                            value=None,
                            placeholder="по окну",
                            min=SLICE_SECTION_HEIGHT_RANGE[0],
                            max=SLICE_SECTION_HEIGHT_RANGE[1],
                            step=50,
                            debounce=500,
                            allowDecimal=False,
                            w="100%",
                        ),
                        span=6,
                    ),
                    dmc.GridCol(
                        dmc.Checkbox(
                            id="slice-hide-air-cells",
                            label=_label("slice_hide_air_cells", "Hide air cells"),
                            checked=True,
                            mt=28,
                        ),
                        span=6,
                    ),
                ],
                gutter="md",
            ),
            dmc.Divider(),
            _section_title(html.Span("Оформление", id="slice-appearance-title")),
            dmc.Grid(
                [
                    dmc.GridCol(
                        dmc.Select(
                            id="slice-font-family",
                            label="Шрифт",
                            value=SLICE_FONT_FAMILY_DEFAULT,
                            data=[dict(option) for option in SLICE_FONT_FAMILY_OPTIONS],
                            clearable=False,
                            allowDeselect=False,
                        ),
                        span=6,
                    ),
                    dmc.GridCol(
                        dmc.NumberInput(
                            id="slice-font-size",
                            label="Размер шрифта, px",
                            value=SLICE_FONT_SIZE_DEFAULT,
                            min=SLICE_FONT_SIZE_RANGE[0],
                            max=SLICE_FONT_SIZE_RANGE[1],
                            step=1,
                            debounce=500,
                            allowDecimal=False,
                            w="100%",
                        ),
                        span=6,
                    ),
                    dmc.GridCol(
                        dmc.NumberInput(
                            id="slice-station-size",
                            label="Размер значков пунктов, px",
                            value=SLICE_STATION_SIZE_DEFAULT,
                            min=SLICE_STATION_SIZE_RANGE[0],
                            max=SLICE_STATION_SIZE_RANGE[1],
                            step=1,
                            debounce=500,
                            allowDecimal=False,
                            w="100%",
                        ),
                        span=6,
                    ),
                    dmc.GridCol(
                        dmc.NumberInput(
                            id="slice-colorbar-length",
                            label=dmc.Group(
                                [
                                    html.Span("Длина шкалы, %", id="slice-colorbar-length-label"),
                                    _help_icon(
                                        html.Span("Доля высоты разреза, если шкала справа, "
                                        "или его ширины, если шкала сверху. "
                                        "Не короче 80 и не длиннее 600 px.",
                                        id="slice-colorbar-length-help")
                                    ),
                                ],
                                gap=4,
                                wrap="nowrap",
                            ),
                            value=SLICE_COLORBAR_LENGTH_DEFAULT,
                            min=SLICE_COLORBAR_LENGTH_RANGE[0],
                            max=SLICE_COLORBAR_LENGTH_RANGE[1],
                            step=5,
                            debounce=500,
                            allowDecimal=False,
                            w="100%",
                        ),
                        span=6,
                    ),
                    dmc.GridCol(
                        html.Div(
                            [
                                _field_caption(html.Span("Шкала и легенда", id="slice-legend-caption")),
                                dmc.SegmentedControl(
                                    id="slice-legend-layout",
                                    value=SLICE_LEGEND_LAYOUT_DEFAULT,
                                    data=[
                                        {"label": "Справа", "value": "vertical"},
                                        {"label": "Сверху", "value": "horizontal"},
                                    ],
                                    fullWidth=True,
                                ),
                            ]
                        ),
                        span=12,
                    ),
                ],
                gutter="md",
            ),
            dmc.Checkbox(
                id="slice-direction-show",
                label="Стороны света на концах профиля",
                checked=True,
            ),
            dmc.Grid(
                [
                    dmc.GridCol(
                        dmc.TextInput(
                            id="slice-direction-left",
                            label="Левый конец",
                            placeholder="авто",
                            debounce=500,
                        ),
                        span=6,
                    ),
                    dmc.GridCol(
                        dmc.TextInput(
                            id="slice-direction-right",
                            label="Правый конец",
                            placeholder="авто",
                            debounce=500,
                        ),
                        span=6,
                    ),
                ],
                gutter="md",
            ),
            dmc.Divider(),
            _section_title(html.Span("Дополнительно", id="slice-advanced-title")),
            # Shown only for FEMTIC tetra/DHexa models (see analysis_callbacks).
            html.Div(
                id="slice-raster-settings",
                style={"display": "none"},
                children=[
                    _field_caption(html.Span("Разрешение растра, px", id="slice-raster-caption")),
                    dmc.Grid(
                        [
                            dmc.GridCol(
                                dmc.NumberInput(
                                    id="slice-raster-width",
                                    label="По горизонтали",
                                    value=SLICE_RASTER_DEFAULT_SIZE[0],
                                    min=SLICE_RASTER_MIN_SIZE,
                                    max=SLICE_RASTER_MAX_SIZE[0],
                                    step=100,
                                    debounce=500,
                                    allowDecimal=False,
                                    w="100%",
                                ),
                                span=6,
                            ),
                            dmc.GridCol(
                                dmc.NumberInput(
                                    id="slice-raster-height",
                                    label="По вертикали",
                                    value=SLICE_RASTER_DEFAULT_SIZE[1],
                                    min=SLICE_RASTER_MIN_SIZE,
                                    max=SLICE_RASTER_MAX_SIZE[1],
                                    step=100,
                                    debounce=500,
                                    allowDecimal=False,
                                    w="100%",
                                ),
                                span=6,
                            ),
                        ],
                        gutter="md",
                    ),
                    dmc.Text(
                        "Чем больше, тем детальнее разрез и дольше расчет. "
                        f"По умолчанию {SLICE_RASTER_DEFAULT_SIZE[0]} × {SLICE_RASTER_DEFAULT_SIZE[1]}.",
                        id="slice-raster-help",
                        size="xs",
                        c="dimmed",
                        mt=4,
                    ),
                ],
            ),
            html.Div(
                [
                    _field_caption(html.Span("Кривая ρ(z) под пунктом МТЗ", id="slice-depth-curve-caption")),
                    dmc.Group(
                        [
                            dmc.Select(
                                id="export-depth-station",
                                placeholder="Загрузите пункты МТЗ",
                                data=[],
                                value=None,
                                searchable=True,
                                clearable=False,
                                allowDeselect=False,
                                style={"flex": "1", "minWidth": 0},
                            ),
                            dmc.Button(
                                "Выгрузить",
                                id="export-depth-res",
                                variant="default",
                            ),
                        ],
                        gap="sm",
                        wrap="nowrap",
                    ),
                    dmc.Text(id="export-depth-status", size="xs", c="dimmed", mt=4),
                    dcc.Download(id="export-depth-download"),
                ]
            ),
        ],
    )
    slice_tab_right_container = html.Div(
        slice_tab_controls,
        id="slice-tab-controls-right",
        style={
            "width": "500px",
            "minWidth": "500px",
            "height": "100%",
            "overflowY": "auto",
            "padding": "12px",
            "boxSizing": "border-box",
            "backgroundColor": "#f8f9fa",
            "borderLeft": "1px solid #e5e7eb",
        },
    )

    return html.Div(
        id="slice-tab-row",
        style={
            "display": "flex",
            # Full window height minus the main tab bar.
            "height": "calc(100vh - 42px)",
            "overflow": "hidden",
        },
        children=[slice_tab_left_container, slice_tab_right_container],
    )
