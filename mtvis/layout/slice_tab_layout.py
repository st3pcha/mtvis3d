from dash import dcc, html
import dash_mantine_components as dmc
import numpy as np

from mtvis.color_scales import DEFAULT_SCALE, SCALE_OPTIONS, default_nodes
from mtvis.plotly_views import COLORBAR_EDITOR_CONFIG
from mtvis.sections_plotting import (
    SLICE_RASTER_DEFAULT_SIZE,
    SLICE_RASTER_MAX_SIZE,
    SLICE_RASTER_MIN_SIZE,
)


def build_slice_tab_layout(clean_values, labels=None):
    labels = labels or {}

    def _label(key, fallback):
        return labels.get(key, fallback)

    clean_values = np.asarray(clean_values, dtype=float)
    if clean_values.size == 0 or not np.all(np.isfinite(clean_values)):
        clean_values = np.array([1.0, 1000.0], dtype=float)

    slice_tab_left_container = html.Div(
        id="slice-tab-container-left",
        style={
            "flex": "3",
            "minWidth": "700px",
            "padding": "5px",
            "border": "1px dashed #ccc",
        },
        children=[
            html.Div(
                id="profile-heatmap-container",
                style={"width": "100%", "height": "85vh"},
            ),
        ],
    )

    slice_tab_right_container = dmc.Stack(
        id="slice-tab-controls-right",
        gap=14,
        style={
            "width": "500px",
            "minWidth": "500px",
            "padding": "12px",
            "border": "1px solid #e5e7eb",
            "background": "white",
        },
        children=[
            dmc.Grid(
                [
                    dmc.GridCol(
                        dmc.NumberInput(
                            id="slice-value-min",
                            label="Сопротивление min",
                            description="Минимальное сопротивление на цветовой шкале",
                            value=float(np.min(clean_values)),
                            step=1,
                            debounce=500,
                            allowDecimal=True,
                            w="100%",
                        ),
                        span=6,
                    ),
                    dmc.GridCol(
                        dmc.NumberInput(
                            id="slice-value-max",
                            label="Сопротивление max",
                            description="Максимальное сопротивление на цветовой шкале",
                            value=float(np.max(clean_values)),
                            step=1,
                            debounce=500,
                            allowDecimal=True,
                            w="100%",
                        ),
                        span=6,
                    ),
                ],
                gutter="md",
            ),
            dmc.Grid(
                [
                    dmc.GridCol(
                        dmc.NumberInput(
                            id="slice-max-depth",
                            label=_label("slice_max_depth", "Max depth, km"),
                            value=None,
                            step=1,
                            debounce=500,
                            allowDecimal=True,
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
                    dmc.GridCol(
                        dmc.Checkbox(
                            id="slice-equal-axis-scale",
                            label=_label("slice_equal_axis_scale", "Equal axis scale"),
                            checked=True,
                            mt=8,
                        ),
                        span=6,
                    ),
                ],
                gutter="md",
            ),
            # Shown only for FEMTIC tetra/DHexa models (see analysis_callbacks).
            html.Div(
                id="slice-raster-settings",
                style={"display": "none"},
                children=dmc.Grid(
                    [
                        dmc.GridCol(
                            dmc.NumberInput(
                                id="slice-raster-width",
                                label="Растр по горизонтали, пикс.",
                                description="Больше — четче, но медленнее",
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
                                label="Растр по вертикали, пикс.",
                                description="По умолчанию 800 × 500",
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
            ),
            dmc.Divider(),
            dmc.Title("Параметры цветовой шкалы", order=5, mb=4),
            dmc.Select(
                id="colorscale-name",
                label="Цветовая шкала",
                value=DEFAULT_SCALE,
                data=[dict(option) for option in SCALE_OPTIONS],
                searchable=True,
                clearable=False,
                allowDeselect=False,
                mb=6,
            ),
            dmc.Checkbox(
                id="invert-colors",
                label="Инвертировать цвета",
                checked=True,
                mb=2,
            ),
            dcc.Graph(
                id="colorbar-editor",
                style={"height": "60px", "width": "100%"},
                config=COLORBAR_EDITOR_CONFIG,
            ),
            dmc.Button("Сбросить узлы", id="reset-nodes", size="xs", variant="default"),
            dcc.Store(
                id="colorscale-stops",
                data=default_nodes(DEFAULT_SCALE),
            ),
            dmc.Divider(),
            dmc.Select(
                id="export-depth-station",
                label="Пункт МТЗ для выгрузки Rho(Z)",
                placeholder="Загрузите пункты МТЗ",
                data=[],
                value=None,
                searchable=True,
                clearable=False,
                allowDeselect=False,
            ),
            dmc.Button(
                "Выгрузить Rho(Z) под выбранным пунктом МТЗ",
                id="export-depth-res",
                size="xs",
                variant="default",
            ),
            dmc.Text(id="export-depth-status", size="xs", c="dimmed"),
            dcc.Download(id="export-depth-download"),
        ],
    )

    return html.Div(
        id="slice-tab-row",
        style={
            "display": "grid",
            "gridTemplateColumns": "1fr 500px",
            "gap": "16px",
            "alignItems": "start",
            "width": "100%",
        },
        children=[slice_tab_left_container, slice_tab_right_container],
    )
