from dash import dash_table, dcc, html
import dash_mantine_components as dmc
from dash_iconify import DashIconify
import dash_vtk
import numpy as np
from mtvis.error_policy import ERROR_COMPONENTS
from mtvis.vtk_render import FACING_AXES_DEFAULT_PERCENTS


def _help_icon(help_text):
    """Info icon with a styled hover tooltip."""
    return dmc.Tooltip(
        label=help_text,
        multiline=True,
        w=260,
        withArrow=True,
        withinPortal=True,
        zIndex=10000,
        position="right",
        styles={
            "tooltip": {
                "backgroundColor": "#FFFFFF",
                "color": "#2C3440",
                "border": "1px solid #D7DEE8",
                "boxShadow": "0 8px 22px rgba(25, 35, 52, 0.12)",
                "fontSize": "13px",
                "lineHeight": "1.5",
                "padding": "8px 10px",
            }
        },
        transitionProps={"transition": "fade", "duration": 120},
        children=DashIconify(
            icon="material-symbols-light:info-outline",
            width=18,
            color="#7A8797",
            style={
                "display": "inline-flex",
                "alignItems": "center",
                "lineHeight": "1",
                "cursor": "help",
                "marginLeft": "6px",
            },
        ),
    )


def _build_clip_km_block():
    """Km clip bounds for unstructured (FEMTIC) grids; hidden for ModEM."""
    label_style = {"fontSize": "11px"}
    input_styles = {
        "input": {"height": "24px", "minHeight": "24px", "fontSize": "11px"}
    }
    rows = []
    for axis, axis_label, bound_labels in (
        ("x", "Easting, км:", ("Запад:", "Восток:")),
        ("y", "Northing, км:", ("Юг:", "Север:")),
        ("z", "Ось глубин, км:", ("Верх:", "Низ:")),
    ):
        fields = []
        for bound, bound_label in zip(("min", "max"), bound_labels):
            fields.append(html.Label(bound_label, style=label_style))
            fields.append(
                dmc.NumberInput(
                    id=f"clip-km-{axis}-{bound}",
                    value=None,
                    step=1,
                    decimalScale=3,
                    size="xs",
                    w="100%",
                    style={"minWidth": 0},
                    styles=input_styles,
                )
            )
        rows.append(
            html.Div(
                [
                    html.Label(axis_label, style={"fontWeight": "bold"}),
                    html.Div(
                        fields,
                        style={
                            "display": "grid",
                            "gridTemplateColumns": "repeat(2, 24px minmax(0, 1fr))",
                            "columnGap": "4px",
                            "alignItems": "center",
                        },
                    ),
                ],
                style={"marginBottom": "10px"},
            )
        )
    return html.Div(rows, id="clip-km-block", style={"display": "none"})


def build_app_layout(
    field_options,
    max_x,
    max_y,
    max_z,
    clean_values,
    slice_tab_layout,
    profile_station_info_text,
    loaded_grid_name,
    cache_dataset,
    error_message,
    create_empty_edi_map_figure,
    make_padding_block_editor_rows,
    create_empty_mesh_slice_figure,
    labels=None,
):
    labels = labels or {}

    def _label(key, fallback):
        return labels.get(key, fallback)

    def _origin_controls(branch):
        return dmc.AccordionItem(
            value="origin",
            children=[
                dmc.AccordionControl(
                    "Система координат и origin",
                    icon=DashIconify(icon="tabler:map-pin", width=20),
                    styles={"control": {"backgroundColor": "#E7F3ED"}},
                ),
                dmc.AccordionPanel(dmc.Grid([
                    *[
                        dmc.GridCol(dmc.NumberInput(
                            id=f"{branch}-origin-{axis}",
                            label=f"Сдвиг нуля ({label}), м",
                            value=0, step=100, allowDecimal=True, w="100%",
                        ), span={"base": 12, "md": 4})
                        for axis, label in (("easting", "Easting"), ("northing", "Northing"))
                    ],
                    *[
                        dmc.GridCol(html.Div([
                            html.Div(label, style={"fontSize": "0.85rem", "marginBottom": "4px"}),
                            html.Div(id=f"{branch}-origin-{axis}-info", style={
                                "height": "36px", "padding": "7px 10px",
                                "border": "1px solid #ced4da", "borderRadius": "4px",
                                "background": "#f8f9fa",
                            }),
                        ]), span={"base": 12, "md": 2})
                        for axis, label in (("lat", "Широта центра сетки"), ("lon", "Долгота центра сетки"))
                    ],
                ], gutter="md")),
            ],
        )

    def _dhexa_physical_controls():
        return dmc.AccordionItem(
            value="start",
            children=[
                dmc.AccordionControl(
                    "Стартовая/априорная модель",
                    icon=DashIconify(icon="tabler:cube", width=20),
                    styles={"control": {"backgroundColor": "#F8ECE8"}},
                ),
                dmc.AccordionPanel(dmc.Grid([
                    dmc.GridCol(dmc.NumberInput(
                        id="dhexa-initial-resistivity",
                        label="УЭС полупространства, Ом·м",
                        value=100, min=0.01, step=10,
                        allowDecimal=True, w="100%",
                    ), span={"base": 12, "md": 6}),
                    dmc.GridCol(dmc.Select(
                        id="dhexa-depth-factor",
                        label="Множитель рекомендуемой максимальной глубины",
                        value="4", clearable=False,
                        data=[{"value": str(n), "label": str(n)} for n in (3, 4, 5, 6)],
                        w="100%",
                    ), span={"base": 12, "md": 6}),
                ], gutter="md")),
            ],
        )

    def _data_configuration_panel(id_prefix):
        title = (
            "Параметры файла данных ModEM (.dat)"
            if id_prefix == "regular"
            else "Параметры данных FEMTIC (observe.dat)"
        )
        return dmc.AccordionItem(
            value="dat",
            children=[
                dmc.AccordionControl(
                    title,
                    icon=DashIconify(icon="tabler:file-description", width=20),
                    styles={"control": {"backgroundColor": "#F9F0E5"}},
                ),
                dmc.AccordionPanel(children=[
                    dmc.Grid(
                        [
                            dmc.GridCol(
                                dmc.Select(
                                    id=f"{id_prefix}-impedance-mode",
                                    label="Блок импеданса",
                                    value="full",
                                    clearable=False,
                                    data=[
                                        {
                                            "value": "full",
                                            "label": "Full_Impedance (ZXX, ZXY, ZYX, ZYY)",
                                        },
                                        {
                                            "value": "off_diagonal",
                                            "label": "Off_Diagonal_Impedance (ZXY, ZYX)",
                                        },
                                        {
                                            "value": "none",
                                            "label": "Без импедансов",
                                        },
                                    ],
                                    w="100%",
                                ),
                                span={"base": 12, "md": 5},
                            ),
                            dmc.GridCol(
                                dmc.Checkbox(
                                    id=f"{id_prefix}-include-tipper",
                                    label="Добавить типперы T",
                                    checked=False,
                                    color="blue",
                                    mt=30,
                                ),
                                span={"base": 12, "md": 3},
                            ),
                            *([
                                dmc.GridCol(
                                    dmc.Checkbox(
                                        id=f"{id_prefix}-include-magnetic",
                                        label="Добавить магнитный тензор M",
                                        checked=False,
                                        color="blue",
                                        mt=30,
                                    ),
                                    span={"base": 12, "md": 4},
                                ),
                            ] if id_prefix == "regular" else []),
                        ],
                        gutter="md",
                        mt="sm",
                    ),
                    dmc.Grid(
                        [
                            dmc.GridCol(
                                dmc.NumberInput(
                                    id=f"{id_prefix}-impedance-error-value",
                                    label="Error-floor Z, доля",
                                    value=0.05,
                                    min=0.001,
                                    clampBehavior="none",
                                    step=0.01,
                                    allowDecimal=True,
                                    decimalScale=4,
                                    w="100%",
                                ),
                                span=6,
                            ),
                            dmc.GridCol(
                                dmc.NumberInput(
                                    id=f"{id_prefix}-tipper-error-value",
                                    label="Error-floor T, abs",
                                    value=0.02,
                                    min=0.001,
                                    clampBehavior="none",
                                    step=0.01,
                                    allowDecimal=True,
                                    decimalScale=4,
                                    w="100%",
                                ),
                                span=6,
                            ),
                            *[
                                dmc.GridCol(dmc.NumberInput(
                                    id=f"{id_prefix}-{kind}-error-ceil-value",
                                    label=label, value=value, min=0.001,
                                    clampBehavior="none", step=0.01,
                                    allowDecimal=True, decimalScale=4, w="100%",
                                ), span=6)
                                for kind, label, value in (
                                    ("impedance", "Error-ceil Z, доля", 1.0),
                                    ("tipper", "Error-ceil T, abs", None),
                                )
                            ],
                        ],
                        gutter="md",
                        mt="sm",
                    ),
                    dmc.Group(
                        [
                            dmc.Checkbox(
                                id=f"{id_prefix}-use-error-floor",
                                label="Использовать error-floor",
                                checked=True,
                                color="blue",
                            ),
                            dmc.Checkbox(
                                id=f"{id_prefix}-use-error-ceil",
                                label="Использовать error-ceil",
                                checked=False,
                                color="blue",
                            ),
                        ],
                        gap="xl",
                        mt="sm",
                    ),
                    html.Details(
                        id=f"{id_prefix}-component-error-section",
                        open=False,
                        children=[
                            html.Summary("Индивидуальные floor / ceil по компонентам"),
                            dmc.Grid([
                                *[
                                    dmc.GridCol(dmc.Text(label, size="sm"), span=4)
                                    for label in ("Компонента", "Floor", "Ceil")
                                ],
                                *[
                                    item
                                    for component in ERROR_COMPONENTS
                                    for item in (
                                        dmc.GridCol(dmc.Text(component.upper(), size="sm"), span=4),
                                        *[
                                            dmc.GridCol(dmc.NumberInput(
                                                id=f"{id_prefix}-{component}-error-{bound}-value",
                                                value=None, placeholder="общее", min=0.001,
                                                clampBehavior="none", step=0.01,
                                                allowDecimal=True, decimalScale=4, w="100%",
                                                **{"aria-label": f"{component.upper()} {bound}"},
                                            ), span=4)
                                            for bound in ("floor", "ceil")
                                        ],
                                    )
                                ],
                            ], gutter="xs", mt="xs"),
                        ],
                        style={"marginTop": "12px"},
                    ),
                    dmc.Grid(
                        [
                            dmc.GridCol(
                                dmc.NumberInput(
                                    id=f"{id_prefix}-period-min",
                                    label="Период min, с",
                                    value=0.01,
                                    min=1e-6,
                                    step=0.01,
                                    allowDecimal=True,
                                    decimalScale=6,
                                    w="100%",
                                ),
                                span={"base": 12, "md": 3},
                            ),
                            dmc.GridCol(
                                dmc.NumberInput(
                                    id=f"{id_prefix}-period-max",
                                    label="Период max, с",
                                    value=1000.0,
                                    min=1e-6,
                                    step=1.0,
                                    allowDecimal=True,
                                    decimalScale=6,
                                    w="100%",
                                ),
                                span={"base": 12, "md": 3},
                            ),
                            dmc.GridCol(
                                dmc.NumberInput(
                                    id=f"{id_prefix}-periods-per-decade",
                                    label="Периодов на декаду",
                                    value=5,
                                    min=0.1,
                                    step=1,
                                    allowDecimal=True,
                                    w="100%",
                                ),
                                span={"base": 12, "md": 3},
                            ),
                            dmc.GridCol(
                                html.Div(
                                    [
                                        html.Div(
                                            "Всего периодов",
                                            style={
                                                "fontSize": "0.85rem",
                                                "marginBottom": "4px",
                                            },
                                        ),
                                        html.Div(
                                            id=f"{id_prefix}-period-total",
                                            style={
                                                "height": "36px",
                                                "padding": "7px 10px",
                                                "border": "1px solid #ced4da",
                                                "borderRadius": "4px",
                                                "background": "#f8f9fa",
                                            },
                                        ),
                                    ]
                                ),
                                span={"base": 12, "md": 3},
                            ),
                        ],
                        gutter="md",
                        mt="md",
                    ),
                ]),
            ],
        )

    def _vertical_grid_panel(id_prefix="ws"):
        return dmc.AccordionItem(
            value="z",
            children=[
                dmc.AccordionControl("Вертикальная ось Z", icon=DashIconify(icon="tabler:stack-2", width=20), styles={"control": {"backgroundColor": "#ECECF7"}}),
                dmc.AccordionPanel(
                    dmc.Grid(
                        [
                            dmc.GridCol(
                                html.Div(
                                    [
                                        html.Div(
                                            "Всего слоев по Z",
                                            style={
                                                "fontSize": "0.85rem",
                                                "marginBottom": "4px",
                                            },
                                        ),
                                        html.Div(
                                            id=f"{id_prefix}-vertical-count",
                                            children="45",
                                            style={
                                                "height": "36px",
                                                "padding": "7px 10px",
                                                "border": "1px solid #ced4da",
                                                "borderRadius": "4px",
                                                "background": "#f8f9fa",
                                            },
                                        ),
                                    ]
                                ),
                                span={"base": 12, "md": 3},
                            ),
                            dmc.GridCol(
                                dmc.NumberInput(
                                    id=f"{id_prefix}-vertical-first",
                                    label="Верхний слой, м",
                                    value=50,
                                    min=1,
                                    step=10,
                                    allowDecimal=True,
                                    w="100%",
                                ),
                                span={"base": 12, "md": 3},
                            ),
                            dmc.GridCol(
                                dmc.NumberInput(
                                    id=f"{id_prefix}-vertical-factor",
                                    label="Рост Z (коэф. нового блока)",
                                    value=1.2,
                                    min=0.001,
                                    step=0.05,
                                    allowDecimal=True,
                                    decimalScale=2,
                                    w="100%",
                                ),
                                span={"base": 12, "md": 3},
                            ),
                            dmc.GridCol(
                                dmc.Group(
                                    [
                                        dmc.Button(
                                            "Добавить блок",
                                            id=f"{id_prefix}-vertical-blocks-add",
                                            variant="light",
                                            size="xs",
                                        ),
                                        dmc.Button(
                                            "Удалить последний",
                                            id=f"{id_prefix}-vertical-blocks-remove",
                                            variant="outline",
                                            color="red",
                                            size="xs",
                                            disabled=True,
                                        ),
                                    ],
                                    gap="xs",
                                ),
                                span=12,
                            ),
                            dmc.GridCol(
                                html.Div(
                                make_padding_block_editor_rows(
                                        "z", [{"count": 45, "factor": 1.2}], id_prefix=id_prefix
                                    ),
                                    id=f"{id_prefix}-vertical-blocks-container",
                                ),
                                span=12,
                            ),
                            dmc.GridCol(
                                html.Div(
                                    [
                                        html.Div(
                                            "Итоговая глубина Z, м",
                                            style={
                                                "fontSize": "0.85rem",
                                                "marginBottom": "4px",
                                            },
                                        ),
                                        html.Div(
                                            id=f"{id_prefix}-depth-z-info",
                                            style={
                                                "minHeight": "36px",
                                                "padding": "7px 10px",
                                                "border": "1px solid #ced4da",
                                                "borderRadius": "4px",
                                                "background": "#f8f9fa",
                                            },
                                        ),
                                    ]
                                ),
                                span={"base": 12, "md": 3},
                            ),
                        ],
                        gutter="md",
                    ),
                ),
            ],
        )

    colormap_options = [
        {"label": "Rainbow Desaturated", "value": "Rainbow Desaturated"},
        {"label": "jet", "value": "jet"},
        {"label": "Cool to Warm (Extended)", "value": "Cool to Warm (Extended)"},
        {"label": "BuRd", "value": "BuRd"},
        {"label": "nic_Edge", "value": "nic_Edge"},
        {"label": "Rainbow Blended Grey", "value": "Rainbow Blended Grey"},
        {"label": "erdc_rainbow_bright", "value": "erdc_rainbow_bright"},
        {"label": "erdc_rainbow_dark", "value": "erdc_rainbow_dark"},
        {"label": "Spectral_lowBlue", "value": "Spectral_lowBlue"},
    ]

    return dmc.MantineProvider(
        html.Div(
            [
                dcc.Store(
                    id="active-profile-store",
                    data={"points": [], "corridor_width_km": 5.0},
                ),
                dcc.Store(id="vtk-camera-refit-request"),
                dcc.Store(id="vtk-native-axes-styled"),
                dmc.Tabs(
                    id="main-tabs",
                    value="model-building",
                    children=[
                        dmc.TabsList(
                            [
                                dmc.TabsTab("Построение модели", value="model-building"),
                                dmc.TabsTab("Визуализация", value="visualization"),
                                dmc.TabsTab("Набл./мод. данные", value="observed-curves"),
                                dmc.TabsTab("nRMS", value="nrms"),
                                dmc.TabsTab("2D срезы", value="2d-slices"),
                                dmc.TabsTab("Псевдоразрезы", value="pseudo-section"),
                            ]
                        ),
                        dmc.TabsPanel(
                            value="visualization",
                            children=[
                                html.Div(
                                    [
                                        html.Div(
                                            [
                                                html.Div(
                                                    [
                                                        html.H3("Настройки визуализации"),
                                                        html.Div(
                                                            [
                                                                html.H4("Загрузка файлов"),
                                                                dmc.Group(
                                                                    gap=4,
                                                                    align="center",
                                                                    style={"marginBottom": "10px"},
                                                                    children=[
                                                                        dcc.Checklist(
                                                                            id="vis-load-method",
                                                                            options=[
                                                                                {
                                                                                    "label": "Большая модель/данные",
                                                                                    "value": "path",
                                                                                }
                                                                            ],
                                                                            value=[],
                                                                        ),
                                                                        _help_icon(
                                                                            "Загрузка по пути на диске, минуя браузер - "
                                                                            "для больших файлов (.ws / .dat), которые "
                                                                            "не открываются обычной загрузкой"
                                                                        ),
                                                                    ],
                                                                ),
                                                                dmc.SegmentedControl(
                                                                    id="vis-file-axis-order",
                                                                    value="north_east",
                                                                    data=[
                                                                        {
                                                                            "label": "X = Northing",
                                                                            "value": "north_east",
                                                                        },
                                                                        {
                                                                            "label": "X = Easting",
                                                                            "value": "east_north",
                                                                        },
                                                                    ],
                                                                    fullWidth=True,
                                                                    size="xs",
                                                                    style={"marginBottom": "10px"},
                                                                ),
                                                                html.Div(
                                                                    id="vis-upload-block",
                                                                    children=dmc.Stack(
                                                                        gap="xs",
                                                                        children=[
                                                                            dcc.Upload(
                                                                                id="vis-grid-upload",
                                                                                multiple=False,
                                                                                accept=".rho,.RHO,.ws,.WS,.vtk,.VTK",
                                                                                children=dmc.Button(
                                                                                    "Импорт модели (.rho / .ws / .vtk)",
                                                                                    variant="outline",
                                                                                    size="xs",
                                                                                ),
                                                                                style={
                                                                                    "width": "100%",
                                                                                    "border": "none",
                                                                                    "background": "transparent",
                                                                                    "padding": "0",
                                                                                },
                                                                            ),
                                                                            dcc.Upload(
                                                                                id="vis-model-dat-upload",
                                                                                multiple=True,
                                                                                accept=".dat,.DAT,.csv,.CSV",
                                                                                children=dmc.Button(
                                                                                    "Мод. данные (ModEM .dat / FEMTIC .csv)",
                                                                                    variant="outline",
                                                                                    size="xs",
                                                                                ),
                                                                                style={
                                                                                    "width": "100%",
                                                                                    "border": "none",
                                                                                    "background": "transparent",
                                                                                    "padding": "0",
                                                                                },
                                                                            ),
                                                                            dcc.Upload(
                                                                                id="vis-obs-dat-upload",
                                                                                multiple=False,
                                                                                accept=".dat,.DAT",
                                                                                children=dmc.Button(
                                                                                    "Набл. данные (ModEM .dat / FEMTIC .dat)",
                                                                                    variant="outline",
                                                                                    size="xs",
                                                                                ),
                                                                                style={
                                                                                    "width": "100%",
                                                                                    "border": "none",
                                                                                    "background": "transparent",
                                                                                    "padding": "0",
                                                                                },
                                                                            ),
                                                                        ],
                                                                    ),
                                                                ),
                                                                html.Div(
                                                                    id="vis-path-block",
                                                                    style={"display": "none"},
                                                                    children=dmc.Stack(
                                                                        gap="xs",
                                                                        children=[
                                                                            dmc.TextInput(
                                                                                id="vis-grid-path",
                                                                                placeholder="Путь к модели (.ws / .rho / .vtk)",
                                                                                size="xs",
                                                                                rightSectionWidth=34,
                                                                                rightSectionPointerEvents="all",
                                                                                rightSection=dmc.ActionIcon(
                                                                                    "→",
                                                                                    id="vis-grid-path-btn",
                                                                                    variant="filled",
                                                                                    size="sm",
                                                                                    radius="sm",
                                                                                ),
                                                                            ),
                                                                            dmc.TextInput(
                                                                                id="vis-model-dat-path",
                                                                                placeholder="Путь к мод. данным (ModEM .dat / FEMTIC .csv)",
                                                                                size="xs",
                                                                                rightSectionWidth=34,
                                                                                rightSectionPointerEvents="all",
                                                                                rightSection=dmc.ActionIcon(
                                                                                    "→",
                                                                                    id="vis-model-dat-path-btn",
                                                                                    variant="filled",
                                                                                    size="sm",
                                                                                    radius="sm",
                                                                                ),
                                                                            ),
                                                                            dmc.TextInput(
                                                                                id="vis-obs-dat-path",
                                                                                placeholder="Путь к набл. данным (obs .dat / FEMTIC observe.dat)",
                                                                                size="xs",
                                                                                rightSectionWidth=34,
                                                                                rightSectionPointerEvents="all",
                                                                                rightSection=dmc.ActionIcon(
                                                                                    "→",
                                                                                    id="vis-obs-dat-path-btn",
                                                                                    variant="filled",
                                                                                    size="sm",
                                                                                    radius="sm",
                                                                                ),
                                                                            ),
                                                                        ],
                                                                    ),
                                                                ),
                                                                dmc.Button(
                                                                    "Новый набор / очистить всё",
                                                                    id="vis-clear-loaded-data",
                                                                    variant="subtle",
                                                                    color="red",
                                                                    size="xs",
                                                                    fullWidth=True,
                                                                ),
                                                                dcc.Location(
                                                                    id="vis-reset-location",
                                                                    refresh=True,
                                                                ),
                                                                html.Div(
                                                                    id="vis-load-status",
                                                                    style={
                                                                        "marginTop": "8px",
                                                                        "fontSize": "12px",
                                                                        "color": "#374151",
                                                                    },
                                                                ),
                                                            ],
                                                            style={"marginBottom": "16px"},
                                                        ),
                                                        html.Div(
                                                            [
                                                                dcc.Checklist(
                                                                    id="field-dropdown",
                                                                    options=[
                                                                        {
                                                                            "label": "Раскрасить по УЭС",
                                                                            "value": "Cell:resistivity",
                                                                        }
                                                                    ],
                                                                    value=["Cell:resistivity"],
                                                                ),
                                                            ],
                                                            style={"marginBottom": "20px"},
                                                        ),
                                                        html.Hr(),
                                                        html.Div(
                                                            [
                                                                html.H4("Обрезка модели"),
                                                                html.P(
                                                                    f"Размеры модели: {max_x+1}x{max_y+1}x{max_z+1}",
                                                                    id="model-dims-info",
                                                                    style={
                                                                        "fontSize": "12px",
                                                                        "color": "#666",
                                                                    },
                                                                ),
                                                                _build_clip_km_block(),
                                                                html.Div(
                                                                    id="clip-cells-block",
                                                                    children=[
                                                                html.Div(
                                                                    [
                                                                        html.Label(
                                                                            "Easting, ячейки:",
                                                                            style={
                                                                                "fontWeight": "bold"
                                                                            },
                                                                        ),
                                                                        html.Div(
                                                                            [
                                                                                html.Div(
                                                                                    [
                                                                                        html.Label(
                                                                                            "Запад:",
                                                                                            style={
                                                                                                "fontSize": "11px",
                                                                                            },
                                                                                        ),
                                                                                        dmc.NumberInput(
                                                                                            id="clip-x-start",
                                                                                            value=0,
                                                                                            min=0,
                                                                                            max=max_x,
                                                                                            step=1,
                                                                                            allowDecimal=False,
                                                                                            allowNegative=False,
                                                                                            size="xs",
                                                                                            w="100%",
                                                                                            style={"minWidth": 0},
                                                                                            styles={
                                                                                                "input": {
                                                                                                    "height": "24px",
                                                                                                    "minHeight": "24px",
                                                                                                    "fontSize": "11px",
                                                                                                },
                                                                                            },
                                                                                        ),
                                                                                    ],
                                                                                    style={"display": "contents"},
                                                                                ),
                                                                                html.Div(
                                                                                    [
                                                                                        html.Label(
                                                                                            "Восток:",
                                                                                            style={
                                                                                                "fontSize": "11px",
                                                                                            },
                                                                                        ),
                                                                                        dmc.NumberInput(
                                                                                            id="clip-x-end",
                                                                                            value=0,
                                                                                            min=0,
                                                                                            max=max_x,
                                                                                            step=1,
                                                                                            allowDecimal=False,
                                                                                            allowNegative=False,
                                                                                            size="xs",
                                                                                            w="100%",
                                                                                            style={"minWidth": 0},
                                                                                            styles={
                                                                                                "input": {
                                                                                                    "height": "24px",
                                                                                                    "minHeight": "24px",
                                                                                                    "fontSize": "11px",
                                                                                                },
                                                                                            },
                                                                                        ),
                                                                                    ],
                                                                                    style={"display": "contents"},
                                                                                ),
                                                                            ],
                                                                            style={
                                                                                "display": "grid",
                                                                                "gridTemplateColumns": "repeat(2, 36px minmax(0, 1fr))",
                                                                                "columnGap": "4px",
                                                                                "alignItems": "center",
                                                                            },
                                                                        ),
                                                                    ],
                                                                    style={
                                                                        "marginBottom": "10px"
                                                                    },
                                                                ),
                                                                html.Div(
                                                                    [
                                                                        html.Label(
                                                                            "Northing, ячейки:",
                                                                            style={
                                                                                "fontWeight": "bold"
                                                                            },
                                                                        ),
                                                                        html.Div(
                                                                            [
                                                                                html.Div(
                                                                                    [
                                                                                        html.Label(
                                                                                            "Юг:",
                                                                                            style={
                                                                                                "fontSize": "11px",
                                                                                            },
                                                                                        ),
                                                                                        dmc.NumberInput(
                                                                                            id="clip-y-start",
                                                                                            value=0,
                                                                                            min=0,
                                                                                            max=max_y,
                                                                                            step=1,
                                                                                            allowDecimal=False,
                                                                                            allowNegative=False,
                                                                                            size="xs",
                                                                                            w="100%",
                                                                                            style={"minWidth": 0},
                                                                                            styles={
                                                                                                "input": {
                                                                                                    "height": "24px",
                                                                                                    "minHeight": "24px",
                                                                                                    "fontSize": "11px",
                                                                                                },
                                                                                            },
                                                                                        ),
                                                                                    ],
                                                                                    style={"display": "contents"},
                                                                                ),
                                                                                html.Div(
                                                                                    [
                                                                                        html.Label(
                                                                                            "Север:",
                                                                                            style={
                                                                                                "fontSize": "11px",
                                                                                            },
                                                                                        ),
                                                                                        dmc.NumberInput(
                                                                                            id="clip-y-end",
                                                                                            value=0,
                                                                                            min=0,
                                                                                            max=max_y,
                                                                                            step=1,
                                                                                            allowDecimal=False,
                                                                                            allowNegative=False,
                                                                                            size="xs",
                                                                                            w="100%",
                                                                                            style={"minWidth": 0},
                                                                                            styles={
                                                                                                "input": {
                                                                                                    "height": "24px",
                                                                                                    "minHeight": "24px",
                                                                                                    "fontSize": "11px",
                                                                                                },
                                                                                            },
                                                                                        ),
                                                                                    ],
                                                                                    style={"display": "contents"},
                                                                                ),
                                                                            ],
                                                                            style={
                                                                                "display": "grid",
                                                                                "gridTemplateColumns": "repeat(2, 36px minmax(0, 1fr))",
                                                                                "columnGap": "4px",
                                                                                "alignItems": "center",
                                                                            },
                                                                        ),
                                                                    ],
                                                                    style={
                                                                        "marginBottom": "10px"
                                                                    },
                                                                ),
                                                                html.Div(
                                                                    [
                                                                        html.Label(
                                                                            "Ось глубин, ячейки:",
                                                                            style={
                                                                                "fontWeight": "bold"
                                                                            },
                                                                        ),
                                                                        html.Div(
                                                                            [
                                                                                html.Div(
                                                                                    [
                                                                                        html.Label(
                                                                                            "Верх:",
                                                                                            style={
                                                                                                "fontSize": "11px",
                                                                                            },
                                                                                        ),
                                                                                        dmc.NumberInput(
                                                                                            id="clip-z-start",
                                                                                            value=0,
                                                                                            min=0,
                                                                                            max=max_z,
                                                                                            step=1,
                                                                                            allowDecimal=False,
                                                                                            allowNegative=False,
                                                                                            size="xs",
                                                                                            w="100%",
                                                                                            style={"minWidth": 0},
                                                                                            styles={
                                                                                                "input": {
                                                                                                    "height": "24px",
                                                                                                    "minHeight": "24px",
                                                                                                    "fontSize": "11px",
                                                                                                },
                                                                                            },
                                                                                        ),
                                                                                    ],
                                                                                    style={"display": "contents"},
                                                                                ),
                                                                                html.Div(
                                                                                    [
                                                                                        html.Label(
                                                                                            "Низ:",
                                                                                            style={
                                                                                                "fontSize": "11px",
                                                                                            },
                                                                                        ),
                                                                                        dmc.NumberInput(
                                                                                            id="clip-z-end",
                                                                                            value=0,
                                                                                            min=0,
                                                                                            max=max_z,
                                                                                            step=1,
                                                                                            allowDecimal=False,
                                                                                            allowNegative=False,
                                                                                            size="xs",
                                                                                            w="100%",
                                                                                            style={"minWidth": 0},
                                                                                            styles={
                                                                                                "input": {
                                                                                                    "height": "24px",
                                                                                                    "minHeight": "24px",
                                                                                                    "fontSize": "11px",
                                                                                                },
                                                                                            },
                                                                                        ),
                                                                                    ],
                                                                                    style={"display": "contents"},
                                                                                ),
                                                                            ],
                                                                            style={
                                                                                "display": "grid",
                                                                                "gridTemplateColumns": "repeat(2, 36px minmax(0, 1fr))",
                                                                                "columnGap": "4px",
                                                                                "alignItems": "center",
                                                                            },
                                                                        ),
                                                                    ],
                                                                    style={
                                                                        "marginBottom": "10px"
                                                                    },
                                                                ),
                                                                    ],
                                                                ),
                                                                dmc.Group(
                                                                    [
                                                                        dmc.Button(
                                                                            "Обрезать до ядра",
                                                                            id="clip-to-core-button",
                                                                            variant="outline",
                                                                            size="xs",
                                                                        ),
                                                                        dmc.Button(
                                                                            "Сбросить",
                                                                            id="clip-reset-button",
                                                                            variant="outline",
                                                                            size="xs",
                                                                        ),
                                                                        html.Div(
                                                                            id="clip-to-core-status",
                                                                            style={
                                                                                "fontSize": "12px",
                                                                                "color": "#4b5563",
                                                                            },
                                                                        ),
                                                                    ],
                                                                    gap="xs",
                                                                    align="center",
                                                                ),
                                                                dcc.Store(id="clip-to-core-trigger"),
                                                                dcc.Store(id="clip-km-dataset-id"),
                                                            ],
                                                            style={
                                                                "backgroundColor": "#f0f0f0",
                                                                "padding": "15px",
                                                                "borderRadius": "5px",
                                                                "marginBottom": "20px",
                                                            },
                                                        ),
                                                        dcc.Checklist(
                                                            id="show-stations",
                                                            options=[
                                                                {
                                                                    "label": " Показать маркеры станций",
                                                                    "value": "show",
                                                                }
                                                            ],
                                                            value=["show"],
                                                            style={
                                                                "marginBottom": "15px",
                                                            },
                                                        ),
                                                        html.Details(
                                                            [
                                                                html.Summary(
                                                                    "Marker settings",
                                                                    style={
                                                                        "cursor": "pointer",
                                                                        "fontWeight": "bold",
                                                                        "fontSize": "13px",
                                                                    },
                                                                ),
                                                                html.Div(
                                                                    [
                                                                        html.Div(
                                                                            [
                                                                                html.Label(
                                                                                    "Shape",
                                                                                    style={
                                                                                        "display": "block",
                                                                                        "fontSize": "12px",
                                                                                        "marginBottom": "4px",
                                                                                    },
                                                                                ),
                                                                                dmc.Select(
                                                                                    id="station-marker-shape",
                                                                                    value="pyramid",
                                                                                    clearable=False,
                                                                                    size="xs",
                                                                                    data=[
                                                                                        {"value": "sphere", "label": "Sphere"},
                                                                                        {"value": "cube", "label": "Cube"},
                                                                                        {"value": "cone", "label": "Cone"},
                                                                                        {"value": "pyramid", "label": "Pyramid"},
                                                                                    ],
                                                                                ),
                                                                            ],
                                                                            style={"flex": "1 1 160px"},
                                                                        ),
                                                                        html.Div(
                                                                            [
                                                                                html.Label(
                                                                                    "Size, % of XY span",
                                                                                    style={
                                                                                        "display": "block",
                                                                                        "fontSize": "12px",
                                                                                        "marginBottom": "4px",
                                                                                    },
                                                                                ),
                                                                                dmc.NumberInput(
                                                                                    id="station-marker-size-percent",
                                                                                    value=0.35,
                                                                                    min=0.05,
                                                                                    max=3.0,
                                                                                    step=0.05,
                                                                                    allowDecimal=True,
                                                                                    size="xs",
                                                                                    debounce=300,
                                                                                ),
                                                                            ],
                                                                            style={"flex": "1 1 160px"},
                                                                        ),
                                                                        html.Div(
                                                                            [
                                                                                html.Label(
                                                                                    "Color",
                                                                                    style={
                                                                                        "display": "block",
                                                                                        "fontSize": "12px",
                                                                                        "marginBottom": "4px",
                                                                                    },
                                                                                ),
                                                                                dmc.ColorInput(
                                                                                    id="station-marker-color",
                                                                                    value="#4b5563",
                                                                                    size="xs",
                                                                                    format="hex",
                                                                                    withPicker=True,
                                                                                    style={
                                                                                        "width": "110px",
                                                                                    },
                                                                                ),
                                                                            ],
                                                                            style={"flex": "0 0 auto"},
                                                                        ),
                                                                    ],
                                                                    style={
                                                                        "display": "flex",
                                                                        "flexWrap": "wrap",
                                                                        "gap": "12px",
                                                                        "marginTop": "10px",
                                                                    },
                                                                ),
                                                            ],
                                                            style={
                                                                "marginBottom": "14px",
                                                                "padding": "8px 10px",
                                                                "backgroundColor": "#f8f9fa",
                                                                "border": "1px solid #e5e7eb",
                                                                "borderRadius": "6px",
                                                            },
                                                        ),
                                                        html.Div(
                                                            [
                                                                html.P(
                                                    profile_station_info_text,
                                                                    id="profile-stations-info",
                                                                    style={
                                                                        "fontSize": "12px",
                                                                        "color": "#7f8c8d",
                                                                    },
                                                                ),
                                                            ]
                                                        ),
                                                        html.Div(
                                                            [
                                                                html.H3(
                                                                    "Профильная обрезка",
                                                                    style={
                                                                        "color": "#2c3e50"
                                                                    },
                                                                ),
                                                                html.Hr(),
                                                                dcc.Checklist(
                                                                    id="use-profile-cut",
                                                                    options=[
                                                                        {
                                                                            "label": " Включить обрезку по профилю",
                                                                            "value": "enabled",
                                                                        }
                                                                    ],
                                                                    value=[],
                                                                    style={
                                                                        "marginBottom": "15px",
                                                                    },
                                                                ),
                                                                html.Label(
                                                                    "Направление профиля:",
                                                                    style={
                                                                        "fontWeight": "bold",
                                                                        "marginBottom": "5px",
                                                                        "display": "none",
                                                                    },
                                                                ),
                                                                dcc.RadioItems(
                                                                    id="profile-direction",
                                                                    options=[
                                                                        {
                                                                            "label": " Вдоль Востока (расширение по Северу)",
                                                                            "value": "x",
                                                                        },
                                                                        {
                                                                            "label": " Вдоль Севера (расширение по Востоку)",
                                                                            "value": "y",
                                                                        },
                                                                    ],
                                                                    value="y",
                                                                    style={
                                                                        "marginBottom": "15px",
                                                                        "display": "none"
                                                                    },
                                                                ),
                                                                dcc.Checklist(
                                                                    id="invert-profile-cut",
                                                                    options=[
                                                                        {
                                                                            "label": "Инвертировать сторону обрезки",
                                                                            "value": "invert",
                                                                        }
                                                                    ],
                                                                    value=[],
                                                                    style={
                                                                        "marginBottom": "10px"
                                                                    },
                                                                ),
                                                                html.Div(
                                                                    [
                                                                        html.P(
                                                                            "Профильная обрезка создаст вертикальную стенку вдоль линии станций",
                                                                            style={
                                                                                "fontSize": "12px",
                                                                                "color": "#7f8c8d",
                                                                                "fontStyle": "italic",
                                                                            },
                                                                        )
                                                                    ]
                                                                ),
                                                            ],
                                                            style={
                                                                "padding": "20px",
                                                                "backgroundColor": "#ecf0f1",
                                                                "marginBottom": "20px",
                                                                "borderRadius": "8px",
                                                                "border": "1px solid #bdc3c7",
                                                            },
                                                        ),
                                                        html.Div(
                                                            [
                                                                dmc.Text(
                                                                    "Цветовая шкала",
                                                                    w=600,
                                                                    size="sm",
                                                                    style={
                                                                        "margin-bottom": "40px"
                                                                    },
                                                                ),
                                                                dmc.RangeSlider(
                                                                    id="color-range-slider",
                                                                    value=[
                                                                        np.min(
                                                                            clean_values
                                                                        ),
                                                                        np.max(
                                                                            clean_values
                                                                        ),
                                                                    ],
                                                                    min=np.min(
                                                                        clean_values
                                                                    ),
                                                                    max=np.max(
                                                                        clean_values
                                                                    ),
                                                                    labelAlwaysOn=True,
                                                                    styles={
                                                                        "track": {
                                                                            "backgroundColor": "#e9ecef"
                                                                        },
                                                                        "bar": {
                                                                            "backgroundColor": "#339af0"
                                                                        },
                                                                        "markLabel": {
                                                                            "fontSize": "11px"
                                                                        },
                                                                    },
                                                                ),
                                                            ],
                                                            style={},
                                                        ),
                                                        dmc.Grid(
                                                            [
                                                                dmc.GridCol(
                                                                    [
                                                                        dmc.NumberInput(
                                                                            id="value-min",
                                                                            value=np.min(
                                                                                clean_values
                                                                            ),
                                                                            decimalScale=2,
                                                                            step=1,
                                                                            debounce=500,
                                                                            allowDecimal=True,
                                                                            w="100%",
                                                                        )
                                                                    ],
                                                                    span=6,
                                                                ),
                                                                dmc.GridCol(
                                                                    [
                                                                        dmc.NumberInput(
                                                                            id="value-max",
                                                                            value=np.max(
                                                                                clean_values
                                                                            ),
                                                                            decimalScale=2,
                                                                            step=1,
                                                                            debounce=500,
                                                                            allowDecimal=True,
                                                                            w="100%",
                                                                        )
                                                                    ],
                                                                    span=6,
                                                                ),
                                                            ],
                                                            gutter="md",
                                                        ),
                                                        html.Div(
                                                            [
                                                                html.Label(
                                                                    "Цветовая карта:",
                                                                    style={
                                                                        "fontWeight": "bold"
                                                                    },
                                                                ),
                                                                dcc.Dropdown(
                                                                    id="colormap-dropdown",
                                                                    options=colormap_options or [
                                                                        {
                                                                            "label": "KAAMS",
                                                                            "value": "KAAMS",
                                                                        },
                                                                        {
                                                                            "label": "Cool to Warm",
                                                                            "value": "Cool to Warm",
                                                                        },
                                                                        {
                                                                            "label": "Cool to Warm (Extended)",
                                                                            "value": "Cool to Warm (Extended)",
                                                                        },
                                                                        {
                                                                            "label": "Warm to Cool",
                                                                            "value": "Warm to Cool",
                                                                        },
                                                                        {
                                                                            "label": "Warm to Cool (Extended)",
                                                                            "value": "Warm to Cool (Extended)",
                                                                        },
                                                                        {
                                                                            "label": "Rainbow Desaturated",
                                                                            "value": "Rainbow Desaturated",
                                                                        },
                                                                        {
                                                                            "label": "Cold and Hot",
                                                                            "value": "Cold and Hot",
                                                                        },
                                                                        {
                                                                            "label": "Black-Body Radiation",
                                                                            "value": "Black-Body Radiation",
                                                                        },
                                                                        {
                                                                            "label": "X Ray",
                                                                            "value": "X Ray",
                                                                        },
                                                                        {
                                                                            "label": "Grayscale",
                                                                            "value": "Grayscale",
                                                                        },
                                                                        {
                                                                            "label": "BkRd",
                                                                            "value": "BkRd",
                                                                        },
                                                                        {
                                                                            "label": "BkGn",
                                                                            "value": "BkGn",
                                                                        },
                                                                        {
                                                                            "label": "BkBu",
                                                                            "value": "BkBu",
                                                                        },
                                                                        {
                                                                            "label": "BkMa",
                                                                            "value": "BkMa",
                                                                        },
                                                                        {
                                                                            "label": "BkCy",
                                                                            "value": "BkCy",
                                                                        },
                                                                        {
                                                                            "label": "Black, Blue and White",
                                                                            "value": "Black, Blue and White",
                                                                        },
                                                                        {
                                                                            "label": "Black, Orange and White",
                                                                            "value": "Black, Orange and White",
                                                                        },
                                                                        {
                                                                            "label": "Linear YGB 1211g",
                                                                            "value": "Linear YGB 1211g",
                                                                        },
                                                                        {
                                                                            "label": "Linear Green (Gr4L)",
                                                                            "value": "Linear Green (Gr4L)",
                                                                        },
                                                                        {
                                                                            "label": "Linear Blue (8_31f)",
                                                                            "value": "Linear Blue (8_31f)",
                                                                        },
                                                                        {
                                                                            "label": "Blue to Red Rainbow",
                                                                            "value": "Blue to Red Rainbow",
                                                                        },
                                                                        {
                                                                            "label": "Red to Blue Rainbow",
                                                                            "value": "Red to Blue Rainbow",
                                                                        },
                                                                        {
                                                                            "label": "Rainbow Blended White",
                                                                            "value": "Rainbow Blended White",
                                                                        },
                                                                        {
                                                                            "label": "Rainbow Blended Grey",
                                                                            "value": "Rainbow Blended Grey",
                                                                        },
                                                                        {
                                                                            "label": "Rainbow Blended Black",
                                                                            "value": "Rainbow Blended Black",
                                                                        },
                                                                        {
                                                                            "label": "Blue to Yellow",
                                                                            "value": "Blue to Yellow",
                                                                        },
                                                                        {
                                                                            "label": "blot",
                                                                            "value": "blot",
                                                                        },
                                                                        {
                                                                            "label": "CIELab Blue to Red",
                                                                            "value": "CIELab Blue to Red",
                                                                        },
                                                                        {
                                                                            "label": "Jet",
                                                                            "value": "jet",
                                                                        },
                                                                        {
                                                                            "label": "Rainbow",
                                                                            "value": "rainbow",
                                                                        },
                                                                        {
                                                                            "label": "erdc_rainbow_bright",
                                                                            "value": "erdc_rainbow_bright",
                                                                        },
                                                                        {
                                                                            "label": "erdc_rainbow_dark",
                                                                            "value": "erdc_rainbow_dark",
                                                                        },
                                                                        {
                                                                            "label": "nic_CubicL",
                                                                            "value": "nic_CubicL",
                                                                        },
                                                                        {
                                                                            "label": "nic_CubicYF",
                                                                            "value": "nic_CubicYF",
                                                                        },
                                                                        {
                                                                            "label": "gist_earth",
                                                                            "value": "gist_earth",
                                                                        },
                                                                        {
                                                                            "label": "2hot",
                                                                            "value": "2hot",
                                                                        },
                                                                        {
                                                                            "label": "erdc_red2yellow_BW",
                                                                            "value": "erdc_red2yellow_BW",
                                                                        },
                                                                        {
                                                                            "label": "erdc_marine2gold_BW",
                                                                            "value": "erdc_marine2gold_BW",
                                                                        },
                                                                        {
                                                                            "label": "erdc_blue2gold_BW",
                                                                            "value": "erdc_blue2gold_BW",
                                                                        },
                                                                        {
                                                                            "label": "erdc_sapphire2gold_BW",
                                                                            "value": "erdc_sapphire2gold_BW",
                                                                        },
                                                                        {
                                                                            "label": "erdc_red2purple_BW",
                                                                            "value": "erdc_red2purple_BW",
                                                                        },
                                                                        {
                                                                            "label": "erdc_purple2pink_BW",
                                                                            "value": "erdc_purple2pink_BW",
                                                                        },
                                                                        {
                                                                            "label": "erdc_pbj_lin",
                                                                            "value": "erdc_pbj_lin",
                                                                        },
                                                                        {
                                                                            "label": "erdc_blue2green_muted",
                                                                            "value": "erdc_blue2green_muted",
                                                                        },
                                                                        {
                                                                            "label": "erdc_blue2green_BW",
                                                                            "value": "erdc_blue2green_BW",
                                                                        },
                                                                        {
                                                                            "label": "GREEN-WHITE_LINEAR",
                                                                            "value": "GREEN-WHITE_LINEAR",
                                                                        },
                                                                        {
                                                                            "label": "erdc_green2yellow_BW",
                                                                            "value": "erdc_green2yellow_BW",
                                                                        },
                                                                        {
                                                                            "label": "blue2cyan",
                                                                            "value": "blue2cyan",
                                                                        },
                                                                        {
                                                                            "label": "erdc_blue2cyan_BW",
                                                                            "value": "erdc_blue2cyan_BW",
                                                                        },
                                                                        {
                                                                            "label": "erdc_blue_BW",
                                                                            "value": "erdc_blue_BW",
                                                                        },
                                                                        {
                                                                            "label": "BLUE-WHITE",
                                                                            "value": "BLUE-WHITE",
                                                                        },
                                                                        {
                                                                            "label": "erdc_purple_BW",
                                                                            "value": "erdc_purple_BW",
                                                                        },
                                                                        {
                                                                            "label": "erdc_magenta_BW",
                                                                            "value": "erdc_magenta_BW",
                                                                        },
                                                                        {
                                                                            "label": "magenta",
                                                                            "value": "magenta",
                                                                        },
                                                                        {
                                                                            "label": "RED-PURPLE",
                                                                            "value": "RED-PURPLE",
                                                                        },
                                                                        {
                                                                            "label": "erdc_red_BW",
                                                                            "value": "erdc_red_BW",
                                                                        },
                                                                        {
                                                                            "label": "RED_TEMPERATURE",
                                                                            "value": "RED_TEMPERATURE",
                                                                        },
                                                                        {
                                                                            "label": "erdc_orange_BW",
                                                                            "value": "erdc_orange_BW",
                                                                        },
                                                                        {
                                                                            "label": "heated_object",
                                                                            "value": "heated_object",
                                                                        },
                                                                        {
                                                                            "label": "erdc_gold_BW",
                                                                            "value": "erdc_gold_BW",
                                                                        },
                                                                        {
                                                                            "label": "erdc_brown_BW",
                                                                            "value": "erdc_brown_BW",
                                                                        },
                                                                        {
                                                                            "label": "copper_Matlab",
                                                                            "value": "copper_Matlab",
                                                                        },
                                                                        {
                                                                            "label": "pink_Matlab",
                                                                            "value": "pink_Matlab",
                                                                        },
                                                                        {
                                                                            "label": "bone_Matlab",
                                                                            "value": "bone_Matlab",
                                                                        },
                                                                        {
                                                                            "label": "gray_Matlab",
                                                                            "value": "gray_Matlab",
                                                                        },
                                                                        {
                                                                            "label": "Purples",
                                                                            "value": "Purples",
                                                                        },
                                                                        {
                                                                            "label": "Blues",
                                                                            "value": "Blues",
                                                                        },
                                                                        {
                                                                            "label": "Greens",
                                                                            "value": "Greens",
                                                                        },
                                                                        {
                                                                            "label": "PuBu",
                                                                            "value": "PuBu",
                                                                        },
                                                                        {
                                                                            "label": "BuPu",
                                                                            "value": "BuPu",
                                                                        },
                                                                        {
                                                                            "label": "BuGn",
                                                                            "value": "BuGn",
                                                                        },
                                                                        {
                                                                            "label": "GnBu",
                                                                            "value": "GnBu",
                                                                        },
                                                                        {
                                                                            "label": "GnBuPu",
                                                                            "value": "GnBuPu",
                                                                        },
                                                                        {
                                                                            "label": "BuGnYl",
                                                                            "value": "BuGnYl",
                                                                        },
                                                                        {
                                                                            "label": "PuRd",
                                                                            "value": "PuRd",
                                                                        },
                                                                        {
                                                                            "label": "RdPu",
                                                                            "value": "RdPu",
                                                                        },
                                                                        {
                                                                            "label": "Oranges",
                                                                            "value": "Oranges",
                                                                        },
                                                                        {
                                                                            "label": "Reds",
                                                                            "value": "Reds",
                                                                        },
                                                                        {
                                                                            "label": "RdOr",
                                                                            "value": "RdOr",
                                                                        },
                                                                        {
                                                                            "label": "BrOrYl",
                                                                            "value": "BrOrYl",
                                                                        },
                                                                        {
                                                                            "label": "RdOrYl",
                                                                            "value": "RdOrYl",
                                                                        },
                                                                        {
                                                                            "label": "CIELab_blue2red",
                                                                            "value": "CIELab_blue2red",
                                                                        },
                                                                        {
                                                                            "label": "blue2yellow",
                                                                            "value": "blue2yellow",
                                                                        },
                                                                        {
                                                                            "label": "erdc_blue2gold",
                                                                            "value": "erdc_blue2gold",
                                                                        },
                                                                        {
                                                                            "label": "erdc_blue2yellow",
                                                                            "value": "erdc_blue2yellow",
                                                                        },
                                                                        {
                                                                            "label": "erdc_cyan2orange",
                                                                            "value": "erdc_cyan2orange",
                                                                        },
                                                                        {
                                                                            "label": "erdc_purple2green",
                                                                            "value": "erdc_purple2green",
                                                                        },
                                                                        {
                                                                            "label": "erdc_purple2green_dark",
                                                                            "value": "erdc_purple2green_dark",
                                                                        },
                                                                        {
                                                                            "label": "coolwarm",
                                                                            "value": "coolwarm",
                                                                        },
                                                                        {
                                                                            "label": "BuRd",
                                                                            "value": "BuRd",
                                                                        },
                                                                        {
                                                                            "label": "Spectral_lowBlue",
                                                                            "value": "Spectral_lowBlue",
                                                                        },
                                                                        {
                                                                            "label": "GnRP",
                                                                            "value": "GnRP",
                                                                        },
                                                                        {
                                                                            "label": "GYPi",
                                                                            "value": "GYPi",
                                                                        },
                                                                        {
                                                                            "label": "GnYlRd",
                                                                            "value": "GnYlRd",
                                                                        },
                                                                        {
                                                                            "label": "GBBr",
                                                                            "value": "GBBr",
                                                                        },
                                                                        {
                                                                            "label": "PuOr",
                                                                            "value": "PuOr",
                                                                        },
                                                                        {
                                                                            "label": "PRGn",
                                                                            "value": "PRGn",
                                                                        },
                                                                        {
                                                                            "label": "PiYG",
                                                                            "value": "PiYG",
                                                                        },
                                                                        {
                                                                            "label": "OrPu",
                                                                            "value": "OrPu",
                                                                        },
                                                                        {
                                                                            "label": "BrBG",
                                                                            "value": "BrBG",
                                                                        },
                                                                        {
                                                                            "label": "GyRd",
                                                                            "value": "GyRd",
                                                                        },
                                                                        {
                                                                            "label": "erdc_divHi_purpleGreen",
                                                                            "value": "erdc_divHi_purpleGreen",
                                                                        },
                                                                        {
                                                                            "label": "erdc_divHi_purpleGreen_dim",
                                                                            "value": "erdc_divHi_purpleGreen_dim",
                                                                        },
                                                                        {
                                                                            "label": "erdc_divLow_icePeach",
                                                                            "value": "erdc_divLow_icePeach",
                                                                        },
                                                                        {
                                                                            "label": "erdc_divLow_purpleGreen",
                                                                            "value": "erdc_divLow_purpleGreen",
                                                                        },
                                                                        {
                                                                            "label": "Haze_green",
                                                                            "value": "Haze_green",
                                                                        },
                                                                        {
                                                                            "label": "Haze_lime",
                                                                            "value": "Haze_lime",
                                                                        },
                                                                        {
                                                                            "label": "Haze",
                                                                            "value": "Haze",
                                                                        },
                                                                        {
                                                                            "label": "Haze_cyan",
                                                                            "value": "Haze_cyan",
                                                                        },
                                                                        {
                                                                            "label": "nic_Edge",
                                                                            "value": "nic_Edge",
                                                                        },
                                                                        {
                                                                            "label": "erdc_iceFire_H",
                                                                            "value": "erdc_iceFire_H",
                                                                        },
                                                                        {
                                                                            "label": "erdc_iceFire_L",
                                                                            "value": "erdc_iceFire_L",
                                                                        },
                                                                        {
                                                                            "label": "hsv",
                                                                            "value": "hsv",
                                                                        },
                                                                        {
                                                                            "label": "hue_L60",
                                                                            "value": "hue_L60",
                                                                        },
                                                                        {
                                                                            "label": "Spectrum",
                                                                            "value": "Spectrum",
                                                                        },
                                                                        {
                                                                            "label": "Warm",
                                                                            "value": "Warm",
                                                                        },
                                                                        {
                                                                            "label": "Cool",
                                                                            "value": "Cool",
                                                                        },
                                                                        {
                                                                            "label": "Blues",
                                                                            "value": "Blues",
                                                                        },
                                                                        {
                                                                            "label": "Wild Flower",
                                                                            "value": "Wild Flower",
                                                                        },
                                                                        {
                                                                            "label": "Citrus",
                                                                            "value": "Citrus",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Purple-Orange (11)",
                                                                            "value": "Brewer Diverging Purple-Orange (11)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Purple-Orange (10)",
                                                                            "value": "Brewer Diverging Purple-Orange (10)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Purple-Orange (9)",
                                                                            "value": "Brewer Diverging Purple-Orange (9)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Purple-Orange (8)",
                                                                            "value": "Brewer Diverging Purple-Orange (8)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Purple-Orange (7)",
                                                                            "value": "Brewer Diverging Purple-Orange (7)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Purple-Orange (6)",
                                                                            "value": "Brewer Diverging Purple-Orange (6)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Purple-Orange (5)",
                                                                            "value": "Brewer Diverging Purple-Orange (5)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Purple-Orange (4)",
                                                                            "value": "Brewer Diverging Purple-Orange (4)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Purple-Orange (3)",
                                                                            "value": "Brewer Diverging Purple-Orange (3)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Spectral (11)",
                                                                            "value": "Brewer Diverging Spectral (11)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Spectral (10)",
                                                                            "value": "Brewer Diverging Spectral (10)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Spectral (9)",
                                                                            "value": "Brewer Diverging Spectral (9)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Spectral (8)",
                                                                            "value": "Brewer Diverging Spectral (8)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Spectral (7)",
                                                                            "value": "Brewer Diverging Spectral (7)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Spectral (6)",
                                                                            "value": "Brewer Diverging Spectral (6)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Spectral (5)",
                                                                            "value": "Brewer Diverging Spectral (5)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Spectral (4)",
                                                                            "value": "Brewer Diverging Spectral (4)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Spectral (3)",
                                                                            "value": "Brewer Diverging Spectral (3)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Brown-Blue-Green (11)",
                                                                            "value": "Brewer Diverging Brown-Blue-Green (11)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Brown-Blue-Green (10)",
                                                                            "value": "Brewer Diverging Brown-Blue-Green (10)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Brown-Blue-Green (9)",
                                                                            "value": "Brewer Diverging Brown-Blue-Green (9)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Brown-Blue-Green (8)",
                                                                            "value": "Brewer Diverging Brown-Blue-Green (8)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Brown-Blue-Green (7)",
                                                                            "value": "Brewer Diverging Brown-Blue-Green (7)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Brown-Blue-Green (6)",
                                                                            "value": "Brewer Diverging Brown-Blue-Green (6)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Brown-Blue-Green (5)",
                                                                            "value": "Brewer Diverging Brown-Blue-Green (5)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Brown-Blue-Green (4)",
                                                                            "value": "Brewer Diverging Brown-Blue-Green (4)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Diverging Brown-Blue-Green (3)",
                                                                            "value": "Brewer Diverging Brown-Blue-Green (3)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Blue-Green (9)",
                                                                            "value": "Brewer Sequential Blue-Green (9)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Blue-Green (8)",
                                                                            "value": "Brewer Sequential Blue-Green (8)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Blue-Green (7)",
                                                                            "value": "Brewer Sequential Blue-Green (7)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Blue-Green (6)",
                                                                            "value": "Brewer Sequential Blue-Green (6)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Blue-Green (5)",
                                                                            "value": "Brewer Sequential Blue-Green (5)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Blue-Green (4)",
                                                                            "value": "Brewer Sequential Blue-Green (4)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Blue-Green (3)",
                                                                            "value": "Brewer Sequential Blue-Green (3)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Yellow-Orange-Brown (9)",
                                                                            "value": "Brewer Sequential Yellow-Orange-Brown (9)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Yellow-Orange-Brown (8)",
                                                                            "value": "Brewer Sequential Yellow-Orange-Brown (8)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Yellow-Orange-Brown (7)",
                                                                            "value": "Brewer Sequential Yellow-Orange-Brown (7)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Yellow-Orange-Brown (6)",
                                                                            "value": "Brewer Sequential Yellow-Orange-Brown (6)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Yellow-Orange-Brown (5)",
                                                                            "value": "Brewer Sequential Yellow-Orange-Brown (5)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Yellow-Orange-Brown (4)",
                                                                            "value": "Brewer Sequential Yellow-Orange-Brown (4)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Yellow-Orange-Brown (3)",
                                                                            "value": "Brewer Sequential Yellow-Orange-Brown (3)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Blue-Purple (9)",
                                                                            "value": "Brewer Sequential Blue-Purple (9)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Blue-Purple (8)",
                                                                            "value": "Brewer Sequential Blue-Purple (8)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Blue-Purple (7)",
                                                                            "value": "Brewer Sequential Blue-Purple (7)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Blue-Purple (6)",
                                                                            "value": "Brewer Sequential Blue-Purple (6)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Blue-Purple (5)",
                                                                            "value": "Brewer Sequential Blue-Purple (5)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Blue-Purple (4)",
                                                                            "value": "Brewer Sequential Blue-Purple (4)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Sequential Blue-Purple (3)",
                                                                            "value": "Brewer Sequential Blue-Purple (3)",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Qualitative Accent",
                                                                            "value": "Brewer Qualitative Accent",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Qualitative Dark2",
                                                                            "value": "Brewer Qualitative Dark2",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Qualitative Set2",
                                                                            "value": "Brewer Qualitative Set2",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Qualitative Pastel2",
                                                                            "value": "Brewer Qualitative Pastel2",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Qualitative Pastel1",
                                                                            "value": "Brewer Qualitative Pastel1",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Qualitative Set1",
                                                                            "value": "Brewer Qualitative Set1",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Qualitative Paired",
                                                                            "value": "Brewer Qualitative Paired",
                                                                        },
                                                                        {
                                                                            "label": "Brewer Qualitative Set3",
                                                                            "value": "Brewer Qualitative Set3",
                                                                        },
                                                                        {
                                                                            "label": "Traffic Lights",
                                                                            "value": "Traffic Lights",
                                                                        },
                                                                        {
                                                                            "label": "Traffic Lights For Deuteranopes",
                                                                            "value": "Traffic Lights For Deuteranopes",
                                                                        },
                                                                        {
                                                                            "label": "Traffic Lights For Deuteranopes 2",
                                                                            "value": "Traffic Lights For Deuteranopes 2",
                                                                        },
                                                                        {
                                                                            "label": "Muted Blue-Green",
                                                                            "value": "Muted Blue-Green",
                                                                        },
                                                                        {
                                                                            "label": "Green-Blue Asymmetric Divergent (62Blbc)",
                                                                            "value": "Green-Blue Asymmetric Divergent (62Blbc)",
                                                                        },
                                                                        {
                                                                            "label": "Asymmtrical Earth Tones (6_21b)",
                                                                            "value": "Asymmtrical Earth Tones (6_21b)",
                                                                        },
                                                                        {
                                                                            "label": "Yellow 15",
                                                                            "value": "Yellow 15",
                                                                        },
                                                                        {
                                                                            "label": "Magma (matplotlib)",
                                                                            "value": "Magma",
                                                                        },
                                                                    ],
                                                                    value="Rainbow Desaturated",
                                                                    disabled=False,
                                                                ),
                                                            ],
                                                            style={"marginBottom": "20px"},
                                                        ),
                                                        html.Details(
                                                            [
                                                                html.Summary(
                                                                    "Границы элементов",
                                                                    style={
                                                                        "cursor": "pointer",
                                                                        "fontWeight": 600,
                                                                        "marginBottom": "8px",
                                                                    },
                                                                ),
                                                                dcc.Checklist(
                                                                    id="edges-checkbox",
                                                                    options=[
                                                                        {
                                                                            "label": "Показать границы элементов",
                                                                            "value": "show",
                                                                        }
                                                                    ],
                                                                    value=[],
                                                                    style={"marginBottom": "8px"},
                                                                ),
                                                                dmc.Grid(
                                                                    gutter="xs",
                                                                    children=[
                                                                        dmc.GridCol(
                                                                            html.Div(
                                                                                [
                                                                                    html.Label(
                                                                                        "Цвет",
                                                                                        style={
                                                                                            "display": "block",
                                                                                            "fontSize": "12px",
                                                                                            "marginBottom": "4px",
                                                                                        },
                                                                                    ),
                                                                                    dmc.ColorInput(
                                                                                        id="edge-color",
                                                                                        value="#111827",
                                                                                        size="xs",
                                                                                        format="hex",
                                                                                        withPicker=True,
                                                                                        style={
                                                                                            "width": "100%",
                                                                                        },
                                                                                    ),
                                                                                ]
                                                                            ),
                                                                            span=12,
                                                                        ),
                                                                    ],
                                                                ),
                                                            ],
                                                            style={"marginBottom": "20px"},
                                                        ),
                                                        html.Details(
                                                            [
                                                                html.Summary(
                                                                    "Освещение",
                                                                    style={
                                                                        "cursor": "pointer",
                                                                        "fontWeight": 600,
                                                                        "marginBottom": "8px",
                                                                    },
                                                                ),
                                                                dcc.Checklist(
                                                                    id="lighting-enabled-checkbox",
                                                                    options=[
                                                                        {
                                                                            "label": "Включить освещение",
                                                                            "value": "enabled",
                                                                        }
                                                                    ],
                                                                    value=[],
                                                                    style={"marginBottom": "8px"},
                                                                ),
                                                                dmc.Grid(
                                                                    gutter="xs",
                                                                    children=[
                                                                        dmc.GridCol(
                                                                            dmc.NumberInput(
                                                                                id="lighting-ambient",
                                                                                label="Ambient",
                                                                                value=0.35,
                                                                                min=0.0,
                                                                                max=1.0,
                                                                                step=0.05,
                                                                                debounce=500,
                                                                                size="xs",
                                                                            ),
                                                                            span=6,
                                                                        ),
                                                                        dmc.GridCol(
                                                                            dmc.NumberInput(
                                                                                id="lighting-diffuse",
                                                                                label="Diffuse",
                                                                                value=0.75,
                                                                                min=0.0,
                                                                                max=1.0,
                                                                                step=0.05,
                                                                                debounce=500,
                                                                                size="xs",
                                                                            ),
                                                                            span=6,
                                                                        ),
                                                                    ],
                                                                ),
                                                            ],
                                                            style={"marginBottom": "20px"},
                                                        ),
                                                        html.Div(
                                                            [
                                                                html.Div(
                                                                    _label("axes_mode", "Axes display mode"),
                                                                    style={"fontWeight": 600},
                                                                ),
                                                                dcc.RadioItems(
                                                                    id="vtk-axes-mode",
                                                                    options=[
                                                                        {
                                                                            "label": _label("axes_mode_legacy", "Fixed"),
                                                                            "value": "legacy",
                                                                        },
                                                                        {
                                                                            "label": _label("axes_mode_facing", "Flexible"),
                                                                            "value": "facing",
                                                                        },
                                                                        {
                                                                            "label": _label("axes_mode_native", "VTK"),
                                                                            "value": "native",
                                                                        },
                                                                        {
                                                                            "label": _label("axes_mode_off", "Hide axes"),
                                                                            "value": "off",
                                                                        },
                                                                    ],
                                                                    value="facing",
                                                                    labelStyle={"display": "block"},
                                                                ),
                                                                html.Div(
                                                                    _label("axes_line_tone", "Axes and grid lines"),
                                                                    style={"fontWeight": 600, "marginTop": "8px"},
                                                                ),
                                                                dcc.RadioItems(
                                                                    id="vtk-axes-line-tone",
                                                                    options=[
                                                                        {
                                                                            "label": _label("axes_line_tone_light", "Light"),
                                                                            "value": "light",
                                                                        },
                                                                        {
                                                                            "label": _label("axes_line_tone_dark", "Dark"),
                                                                            "value": "dark",
                                                                        },
                                                                    ],
                                                                    value="dark",
                                                                    inline=True,
                                                                    labelStyle={"marginRight": "12px"},
                                                                ),
                                                                dcc.Checklist(
                                                                    id="vtk-hidpi-checkbox",
                                                                    options=[
                                                                        {
                                                                            "label": _label("vtk_hidpi", "Sharp rendering (HiDPI)"),
                                                                            "value": "enabled",
                                                                        }
                                                                    ],
                                                                    value=["enabled"],
                                                                    style={"marginTop": "8px"},
                                                                ),
                                                            ],
                                                            style={"marginBottom": "20px"},
                                                        ),
                                                        html.Div(
                                                            [
                                                                dcc.Checklist(
                                                                    id="hide-air-cells-checkbox",
                                                                    options=[
                                                                        {
                                                                            "label": "Скрыть ячейки воздуха",
                                                                            "value": "hide",
                                                                        }
                                                                    ],
                                                                    value=["hide"],
                                                                ),
                                                            ],
                                                            style={"marginBottom": "20px"},
                                                        ),
                                                        html.Div(
                                                            [
                                                                dcc.Checklist(
                                                                    id="hide-high-resistivity-cells-checkbox",
                                                                    options=[
                                                                        {
                                                                            "label": _label(
                                                                                "hide_high_resistivity_cells",
                                                                                "Hide cells with \u03c1 \u2265 threshold",
                                                                            ),
                                                                            "value": "hide",
                                                                        }
                                                                    ],
                                                                    value=[],
                                                                ),
                                                                dmc.NumberInput(
                                                                    id="high-resistivity-threshold",
                                                                    label=_label(
                                                                        "high_resistivity_threshold",
                                                                        "\u03c1 threshold, \u03a9\u22c5m",
                                                                    ),
                                                                    value=300,
                                                                    min=1,
                                                                    step=10,
                                                                    debounce=500,
                                                                    size="xs",
                                                                    style={"marginTop": "6px"},
                                                                ),
                                                            ],
                                                            style={"marginBottom": "20px"},
                                                        ),
                                                        html.Details(
                                                            id="vtk-legacy-axis-settings",
                                                            children=[
                                                                html.Summary(
                                                                    _label("axis_settings", "Axis settings"),
                                                                    style={
                                                                        "cursor": "pointer",
                                                                        "fontWeight": 600,
                                                                        "marginBottom": "8px",
                                                                    },
                                                                ),
                                                                dmc.Grid(
                                                                    gutter="xs",
                                                                    children=[
                                                                        dmc.GridCol(
                                                                            dmc.NumberInput(
                                                                                id="vtk-axis-label-scale",
                                                                                label=_label("axis_label_size", "Axis label size"),
                                                                                value=None,
                                                                                min=0.1,
                                                                                step=0.1,
                                                                                debounce=500,
                                                                                size="xs",
                                                                            ),
                                                                            span=6,
                                                                        ),
                                                                        dmc.GridCol(
                                                                            dmc.NumberInput(
                                                                                id="vtk-axis-number-scale",
                                                                                label=_label("tick_label_size", "Tick label size"),
                                                                                value=None,
                                                                                min=0.1,
                                                                                step=0.1,
                                                                                debounce=500,
                                                                                size="xs",
                                                                            ),
                                                                            span=6,
                                                                        ),
                                                                        dmc.GridCol(
                                                                            dmc.NumberInput(
                                                                                id="vtk-axis-tick-length",
                                                                                label=_label("tick_length", "Tick length"),
                                                                                value=None,
                                                                                min=0.1,
                                                                                step=0.5,
                                                                                debounce=500,
                                                                                size="xs",
                                                                            ),
                                                                            span=6,
                                                                        ),
                                                                        dmc.GridCol(
                                                                            dmc.NumberInput(
                                                                                id="vtk-axis-label-offset",
                                                                                label=_label("axis_label_offset", "Axis label offset"),
                                                                                value=None,
                                                                                min=0.1,
                                                                                step=0.5,
                                                                                debounce=500,
                                                                                size="xs",
                                                                            ),
                                                                            span=6,
                                                                        ),
                                                                        dmc.GridCol(
                                                                            dmc.NumberInput(
                                                                                id="vtk-axis-x-tick-step",
                                                                                label=_label("x_tick_step", "X tick step"),
                                                                                value=None,
                                                                                min=0.001,
                                                                                step=1,
                                                                                debounce=500,
                                                                                size="xs",
                                                                            ),
                                                                            span=4,
                                                                        ),
                                                                        dmc.GridCol(
                                                                            dmc.NumberInput(
                                                                                id="vtk-axis-y-tick-step",
                                                                                label=_label("y_tick_step", "Y tick step"),
                                                                                value=None,
                                                                                min=0.001,
                                                                                step=1,
                                                                                debounce=500,
                                                                                size="xs",
                                                                            ),
                                                                            span=4,
                                                                        ),
                                                                        dmc.GridCol(
                                                                            dmc.NumberInput(
                                                                                id="vtk-axis-z-tick-step",
                                                                                label=_label("z_tick_step", "Z tick step"),
                                                                                value=None,
                                                                                min=0.001,
                                                                                step=1,
                                                                                debounce=500,
                                                                                size="xs",
                                                                            ),
                                                                            span=4,
                                                                        ),
                                                                    ],
                                                                ),
                                                            ],
                                                            open=False,
                                                            style={"display": "none"},
                                                        ),
                                                        html.Details(
                                                            id="vtk-native-axis-settings",
                                                            children=[
                                                                html.Summary(
                                                                    _label("axis_settings", "Axis settings"),
                                                                    style={
                                                                        "cursor": "pointer",
                                                                        "fontWeight": 600,
                                                                        "marginBottom": "8px",
                                                                    },
                                                                ),
                                                                dmc.Grid(
                                                                    gutter="xs",
                                                                    children=[
                                                                        dmc.GridCol(
                                                                            dmc.NumberInput(
                                                                                id="vtk-native-axis-title-size",
                                                                                label=_label("native_axis_title_size", "Axis labels, px"),
                                                                                value=11,
                                                                                min=6,
                                                                                max=72,
                                                                                step=1,
                                                                                debounce=500,
                                                                                size="xs",
                                                                            ),
                                                                            span=6,
                                                                        ),
                                                                        dmc.GridCol(
                                                                            dmc.NumberInput(
                                                                                id="vtk-native-axis-tick-size",
                                                                                label=_label("native_axis_tick_size", "Tick labels, px"),
                                                                                value=11,
                                                                                min=6,
                                                                                max=72,
                                                                                step=1,
                                                                                debounce=500,
                                                                                size="xs",
                                                                            ),
                                                                            span=6,
                                                                        ),
                                                                    ],
                                                                ),
                                                                dcc.Checklist(
                                                                    id="vtk-native-axis-grid",
                                                                    options=[
                                                                        {
                                                                            "label": _label("axis_grid", "Grid lines"),
                                                                            "value": "show",
                                                                        }
                                                                    ],
                                                                    value=["show"],
                                                                    style={"marginTop": "6px"},
                                                                ),
                                                            ],
                                                            open=True,
                                                            style={"display": "none"},
                                                        ),
                                                        html.Details(
                                                            id="vtk-facing-axis-settings",
                                                            children=[
                                                                html.Summary(
                                                                    _label("axis_settings", "Axis settings"),
                                                                    style={
                                                                        "cursor": "pointer",
                                                                        "fontWeight": 600,
                                                                        "marginBottom": "8px",
                                                                    },
                                                                ),
                                                                html.Div(
                                                                    _label("facing_axis_sizes_hint", "Sizes are % of the model box diagonal"),
                                                                    style={"fontSize": "12px", "color": "#6b7280", "marginBottom": "4px"},
                                                                ),
                                                                dmc.Grid(
                                                                    gutter="xs",
                                                                    children=[
                                                                        *[
                                                                            dmc.GridCol(
                                                                                dmc.NumberInput(
                                                                                    id=component_id,
                                                                                    label=_label(label_key, fallback),
                                                                                    value=FACING_AXES_DEFAULT_PERCENTS[style_key],
                                                                                    min=0.1,
                                                                                    max=20,
                                                                                    step=0.1,
                                                                                    decimalScale=2,
                                                                                    debounce=500,
                                                                                    size="xs",
                                                                                ),
                                                                                span=6,
                                                                            )
                                                                            for component_id, style_key, label_key, fallback in (
                                                                                ("vtk-facing-axis-title-size", "label_size_pct", "facing_axis_title_size", "Axis labels, %"),
                                                                                ("vtk-facing-axis-number-size", "number_size_pct", "facing_axis_number_size", "Tick labels, %"),
                                                                                ("vtk-facing-axis-tick-length", "tick_length_pct", "facing_axis_tick_length", "Tick length, %"),
                                                                                ("vtk-facing-axis-gap", "gap_pct", "facing_axis_gap", "Label gap, %"),
                                                                            )
                                                                        ],
                                                                        *[
                                                                            dmc.GridCol(
                                                                                dmc.NumberInput(
                                                                                    id=f"vtk-facing-axis-{axis_name}-step",
                                                                                    label=_label(f"{axis_name}_tick_step", f"{axis_name.upper()} step, km"),
                                                                                    value=None,
                                                                                    placeholder=_label("auto_value", "auto"),
                                                                                    min=0.001,
                                                                                    debounce=500,
                                                                                    size="xs",
                                                                                ),
                                                                                span=4,
                                                                            )
                                                                            for axis_name in ("x", "y", "z")
                                                                        ],
                                                                    ],
                                                                ),
                                                                dcc.Checklist(
                                                                    id="vtk-facing-axis-grid",
                                                                    options=[
                                                                        {
                                                                            "label": _label("axis_grid", "Grid lines"),
                                                                            "value": "show",
                                                                        }
                                                                    ],
                                                                    value=["show"],
                                                                    style={"marginTop": "6px"},
                                                                ),
                                                                dcc.Checklist(
                                                                    id="vtk-facing-axis-front-edges",
                                                                    options=[
                                                                        {
                                                                            "label": _label("axis_front_edges", "Front frame edges"),
                                                                            "value": "show",
                                                                        }
                                                                    ],
                                                                    value=["show"],
                                                                ),
                                                            ],
                                                            open=True,
                                                            style={"marginBottom": "20px"},
                                                        ),
                                                        html.Div(
                                                            [
                                                                dcc.Checklist(
                                                                    id="invert-colormap-checkbox",
                                                                    options=[
                                                                        {
                                                                            "label": "Инвертированная цветовая шкала",
                                                                            "value": "show",
                                                                        }
                                                                    ],
                                                                    value=["show"],
                                                                ),
                                                            ],
                                                            style={"marginBottom": "20px"},
                                                        ),
                                                        html.Div(
                                                            [
                                                                dmc.Stack(
                                                                    gap="xs",
                                                                    children=[
                                                                        dmc.Button(
                                                                            "Скачать модель (.vtk)",
                                                                            id="download-model-vtk-button",
                                                                            variant="outline",
                                                                            size="xs",
                                                                            fullWidth=True,
                                                                            disabled=True,
                                                                            leftSection=DashIconify(
                                                                                icon="tabler:download",
                                                                                width=16,
                                                                            ),
                                                                        ),
                                                                        dmc.Button(
                                                                            "Скачать станции (.vtk)",
                                                                            id="download-sites-vtk-button",
                                                                            variant="outline",
                                                                            size="xs",
                                                                            fullWidth=True,
                                                                            disabled=True,
                                                                            leftSection=DashIconify(
                                                                                icon="tabler:map-pin-down",
                                                                                width=16,
                                                                            ),
                                                                        ),
                                                                    ],
                                                                ),
                                                                dcc.Download(id="download-model-vtk"),
                                                                dcc.Download(id="download-sites-vtk"),
                                                            ],
                                                            style={"marginBottom": "16px"},
                                                        ),
                                                        html.Div(
                                                            [
                                                                html.H4(
                                                                    "Информация о файле"
                                                                ),
                                                                html.P(
                                                                    f"Файл модели: {loaded_grid_name}"
                                                                    if loaded_grid_name
                                                                    else "Файл модели: не загружен",
                                                                    id="model-file-info",
                                                                ),
                                                                html.P(
                                                                    f"Ячеек: {cache_dataset.GetNumberOfCells() if cache_dataset else 0}",
                                                                    id="model-cells-info",
                                                                ),
                                                                html.P(
                                                                    error_message or "",
                                                                    id="model-error-info",
                                                                    style={"color": "red"},
                                                                ),
                                                            ],
                                                            style={
                                                                "backgroundColor": "#f8f9fa",
                                                                "padding": "15px",
                                                                "borderRadius": "5px",
                                                            },
                                                        ),
                                                    ],
                                                    style={
                                                        "width": "300px",
                                                        "minWidth": "300px",
                                                        "maxWidth": "300px",
                                                        "padding": "20px",
                                                        "backgroundColor": "#ffffff",
                                                        "borderRight": "1px solid #dee2e6",
                                                        "overflowY": "auto",
                                                    },
                                                ),
                                                html.Div(
                                                    [
                                                        html.Div(
                                                            [
                                                                html.Div(
                                                                    dash_vtk.View(
                                                                        id="vtk-viewer",
                                                                        children=[],
                                                                        background=[1, 1, 1],
                                                                        pickingModes=["hover"],
                                                                        cameraViewUp=[0, 0, -1],
                                                                        cameraParallelProjection=False,
                                                                        style={"height": "70vh", "width": "100%"},
                                                                    ),
                                                                    style={
                                                                        "width": "80%",
                                                                        "display": "inline-block",
                                                                        "verticalAlign": "top",
                                                                    },
                                                                ),
                                                                html.Div(
                                                                    id="vtk-colorbar-container",
                                                                    style={
                                                                        "width": "10%",
                                                                        "display": "inline-block",
                                                                        "verticalAlign": "top",
                                                                        "paddingLeft": "20px",
                                                                        "paddingRight": "10px",
                                                                        "height": "70vh",
                                                                    },
                                                                ),
                                                            ],
                                                            style={
                                                                "display": "flex",
                                                                "alignItems": "stretch",
                                                                "justifyContent": "space-between",
                                                                "marginBottom": "12px",
                                                            },
                                                        ),
                                                        html.Div(
                                                            id="vtk-status-message",
                                                            style={"marginBottom": "8px"},
                                                        ),
                                                        html.Div(
                                                            id="vtk-legend-info",
                                                            style={"marginBottom": "16px"},
                                                        ),
                                                        dmc.Paper(
                                                            withBorder=True,
                                                            radius="sm",
                                                            p="md",
                                                            style={"marginTop": "12px"},
                                                            children=[
                                                                html.Div(
                                                                    "Выбор профиля",
                                                                    style={
                                                                        "fontWeight": 700,
                                                                        "marginBottom": "8px",
                                                                    },
                                                                ),
                                                                html.Div(
                                                                    "Можно кликать по пикетам для добавления вершин или рисовать ломаный профиль свободно инструментом Draw open path. Коридор и тот же профиль используются в 2D срезах, Псевдоразрезах и 3D обрезке.",
                                                                    style={
                                                                        "fontSize": "12px",
                                                                        "color": "#4b5563",
                                                                        "marginBottom": "8px",
                                                                    },
                                                                ),
                                                                dcc.Graph(
                                                                    id="profile-selection-graph",
                                                                    figure={
                                                                        "data": [],
                                                                        "layout": {
                                                                            "height": 420,
                                                                            "margin": {"l": 40, "r": 20, "t": 20, "b": 40},
                                                                        },
                                                                    },
                                                                    style={"height": "420px"},
                                                                    config={
                                                                        "displaylogo": False,
                                                                        "modeBarButtonsToRemove": ["select2d", "lasso2d"],
                                                                        "modeBarButtonsToAdd": ["drawopenpath", "drawline", "eraseshape"],
                                                                        "edits": {"shapePosition": True},
                                                                    },
                                                                ),
                                                                dmc.Group(
                                                                    [
                                                                        dmc.NumberInput(
                                                                            id="profile-corridor-width",
                                                                            label="Ширина коридора, км",
                                                                            value=5.0,
                                                                            min=0,
                                                                            step=0.5,
                                                                            debounce=300,
                                                                            allowDecimal=True,
                                                                            style={"width": "220px"},
                                                                        ),
                                                                        dmc.Button(
                                                                            "Отменить последнюю точку",
                                                                            id="profile-selection-undo-button",
                                                                            variant="outline",
                                                                            size="xs",
                                                                        ),
                                                                        dmc.Button(
                                                                            "Очистить профиль",
                                                                            id="profile-selection-clear-button",
                                                                            variant="outline",
                                                                            color="red",
                                                                            size="xs",
                                                                        ),
                                                                    ],
                                                                    gap="xs",
                                                                    align="flex-end",
                                                                ),
                                                                html.Div(
                                                                    id="profile-selection-status",
                                                                    style={
                                                                        "marginTop": "8px",
                                                                        "fontSize": "12px",
                                                                        "color": "#374151",
                                                                    },
                                                                ),
                                                            ],
                                                        ),
                                                    ],
                                                    style={
                                                        "flex": "1",
                                                        "minWidth": "0",
                                                        "height": "100vh",
                                                        "overflowY": "auto",
                                                        "padding": "12px",
                                                    },
                                                ),
                                            ],
                                            style={
                                                "display": "flex",
                                                "flexDirection": "row",
                                                "height": "100vh",
                                                "overflow": "hidden",
                                            },
                                        ),
                                    ],
                                    style={
                                        "margin": "0",
                                        "padding": "0",
                                        "fontFamily": "Arial, sans-serif",
                                    },
                                )
                            ],
                        ),
                        dmc.TabsPanel(
                            value="observed-curves",
                            children=[
                                dcc.Store(
                                    id="observed-curves-layout-settings-store",
                                    data={
                                        "single": {"figure_width": 100, "subplot_height": 320},
                                        "compare": {"figure_width": 100, "subplot_height": 260},
                                        "grid": {"figure_width": 100, "subplot_height": 260},
                                    },
                                ),
                                html.Div(
                                    [
                                        dmc.Text("Данные", size="sm", style={"fontWeight": 600, "marginBottom": "6px"}),
                                        dmc.Group(
                                            [
                                                dmc.Checkbox(
                                                    id="observed-curves-show-observed",
                                                    label="Наблюденные",
                                                    checked=True,
                                                    size="sm",
                                                ),
                                                dmc.Checkbox(
                                                    id="observed-curves-show-modelled",
                                                    label="Модельные",
                                                    checked=True,
                                                    size="sm",
                                                ),
                                            ],
                                            gap="md",
                                            style={"marginBottom": "10px"},
                                        ),
                                        dmc.Text(
                                            "Выбор типа визуализации",
                                            size="sm",
                                            style={"fontWeight": 600, "marginBottom": "6px"},
                                        ),
                                        dmc.SegmentedControl(
                                            id="observed-curves-view-mode",
                                            value="grid",
                                            data=[
                                                {"value": "single", "label": "Один пикет"},
                                                {"value": "compare", "label": "Выбор пикетов"},
                                                {"value": "grid", "label": "Все пикеты"},
                                            ],
                                            size="sm",
                                            style={"marginBottom": "10px"},
                                        ),
                                        dmc.Grid(
                                            gutter="xs",
                                            children=[
                                                dmc.GridCol(
                                                    dmc.Select(
                                                        id="observed-curves-station-select",
                                                        label="Выбор пикета",
                                                        data=[],
                                                        value=None,
                                                        searchable=True,
                                                        clearable=False,
                                                        size="sm",
                                                    ),
                                                    id="observed-curves-station-select-col",
                                                    span={"base": 12, "md": 3},
                                                ),
                                                dmc.GridCol(
                                                    dmc.MultiSelect(
                                                        id="observed-curves-station-multiselect",
                                                        label="Выбор пикетов",
                                                        data=[],
                                                        value=[],
                                                        searchable=True,
                                                        clearable=True,
                                                        size="sm",
                                                    ),
                                                    id="observed-curves-station-multiselect-col",
                                                    span={"base": 12, "md": 4},
                                                ),
                                                dmc.GridCol(
                                                    dmc.NumberInput(
                                                        id="observed-curves-columns",
                                                        label="Кол. столбов",
                                                        value=3,
                                                        min=1,
                                                        max=8,
                                                        step=1,
                                                        allowDecimal=False,
                                                        size="sm",
                                                    ),
                                                    id="observed-curves-columns-col",
                                                    span={"base": 6, "md": 2},
                                                ),
                                                dmc.GridCol(
                                                    dmc.NumberInput(
                                                        id="observed-curves-stations-per-page",
                                                        label="Кол. пикетов на стр.",
                                                        value=12,
                                                        min=1,
                                                        max=80,
                                                        step=1,
                                                        allowDecimal=False,
                                                        size="sm",
                                                    ),
                                                    id="observed-curves-stations-per-page-col",
                                                    span={"base": 6, "md": 2},
                                                ),
                                                dmc.GridCol(
                                                    dmc.NumberInput(
                                                        id="observed-curves-page",
                                                        label="Выбор страницы",
                                                        value=1,
                                                        min=1,
                                                        max=1,
                                                        step=1,
                                                        allowDecimal=False,
                                                        size="sm",
                                                    ),
                                                    id="observed-curves-page-col",
                                                    span={"base": 6, "md": 2},
                                                ),
                                            ],
                                            style={"marginBottom": "10px"},
                                        ),
                                        dmc.Text(
                                            "Настройки визуализации",
                                            size="sm",
                                            style={"fontWeight": 600, "marginBottom": "6px"},
                                        ),
                                        dmc.Grid(
                                            gutter="xs",
                                            children=[
                                                dmc.GridCol(
                                                    dmc.Chip(
                                                        "Дов. интервалы",
                                                        id="observed-curves-show-ci",
                                                        checked=True,
                                                        size="sm",
                                                        variant="light",
                                                    ),
                                                    span={"base": 6, "md": 2},
                                                ),
                                                dmc.GridCol(
                                                    dmc.NumberInput(
                                                        id="observed-curves-figure-width",
                                                        label="Ширина рисунка, %",
                                                        value=100,
                                                        min=30,
                                                        max=100,
                                                        step=5,
                                                        allowDecimal=False,
                                                        size="sm",
                                                    ),
                                                    span={"base": 6, "md": 2},
                                                ),
                                                dmc.GridCol(
                                                    dmc.NumberInput(
                                                        id="observed-curves-subplot-height",
                                                        label="Высота панели, px",
                                                        value=260,
                                                        min=120,
                                                        max=700,
                                                        step=20,
                                                        allowDecimal=False,
                                                        size="sm",
                                                    ),
                                                    span={"base": 6, "md": 2},
                                                ),
                                                dmc.GridCol(
                                                    dmc.NumberInput(
                                                        id="observed-curves-font-size",
                                                        label="Размер шрифта",
                                                        value=14,
                                                        min=8,
                                                        max=32,
                                                        step=1,
                                                        allowDecimal=False,
                                                        size="sm",
                                                    ),
                                                    span={"base": 6, "md": 2},
                                                ),
                                                dmc.GridCol(
                                                    dmc.NumberInput(
                                                        id="observed-curves-line-width",
                                                        label="Толщина линии",
                                                        value=2,
                                                        min=0.5,
                                                        max=8,
                                                        step=0.5,
                                                        allowDecimal=True,
                                                        decimalScale=1,
                                                        size="sm",
                                                    ),
                                                    span={"base": 6, "md": 2},
                                                ),
                                                dmc.GridCol(
                                                    dmc.NumberInput(
                                                        id="observed-curves-marker-size",
                                                        label="Размер маркера",
                                                        value=6,
                                                        min=1,
                                                        max=18,
                                                        step=1,
                                                        allowDecimal=False,
                                                        size="sm",
                                                    ),
                                                    span={"base": 6, "md": 2},
                                                ),
                                                dmc.GridCol(
                                                    html.Div(
                                                        [
                                                            dmc.Text(
                                                                "Формат экспоненты",
                                                                size="xs",
                                                                style={"fontWeight": 600, "marginBottom": "4px"},
                                                            ),
                                                            dmc.SegmentedControl(
                                                                id="observed-curves-exponent-format",
                                                                value="power",
                                                                data=[
                                                                    {"value": "none", "label": "none"},
                                                                    {"value": "E", "label": "E"},
                                                                    {"value": "power", "label": "power"},
                                                                    {"value": "SI", "label": "SI"},
                                                                    {"value": "B", "label": "B"},
                                                                ],
                                                                size="sm",
                                                            ),
                                                        ]
                                                    ),
                                                    span={"base": 12, "md": 4},
                                                ),
                                            ],
                                            style={"marginBottom": "10px"},
                                        ),
                                        html.Div(
                                            id="observed-curves-scale-section",
                                            children=[
                                                dmc.Text("Масштаб", size="sm", style={"fontWeight": 600, "marginBottom": "6px"}),
                                                html.Div(
                                                    [
                                                        html.Div(
                                                            [
                                                                dmc.Chip(
                                                                    "Общий диапазон периодов",
                                                                    id="observed-curves-common-period-range",
                                                                    checked=True,
                                                                    size="sm",
                                                                    variant="light",
                                                                ),
                                                                html.Div(
                                                                    [
                                                                        html.Div(
                                                                            dmc.NumberInput(
                                                                                id="observed-curves-period-min",
                                                                                label="T min, с",
                                                                                value=None,
                                                                                min=0,
                                                                                step=0.1,
                                                                                allowDecimal=True,
                                                                                size="sm",
                                                                            ),
                                                                            id="observed-curves-period-min-col",
                                                                        ),
                                                                        html.Div(
                                                                            dmc.NumberInput(
                                                                                id="observed-curves-period-max",
                                                                                label="T max, с",
                                                                                value=None,
                                                                                min=0,
                                                                                step=0.1,
                                                                                allowDecimal=True,
                                                                                size="sm",
                                                                            ),
                                                                            id="observed-curves-period-max-col",
                                                                        ),
                                                                    ],
                                                                    style={"display": "flex", "gap": "10px"},
                                                                ),
                                                            ],
                                                            id="observed-curves-common-period-range-col",
                                                        ),
                                                        html.Div(
                                                            [
                                                                html.Div(
                                                                    [
                                                                        dmc.Chip(
                                                                            "Общий диапазон верт. шкал",
                                                                            id="observed-curves-common-y-range",
                                                                            checked=True,
                                                                            size="sm",
                                                                            variant="light",
                                                                        ),
                                                                        html.Div(
                                                                            dmc.Checkbox(
                                                                                id="observed-curves-y-range-include-ci",
                                                                                label="с учетом дов. интервалов",
                                                                                checked=True,
                                                                                size="sm",
                                                                            ),
                                                                            id="observed-curves-y-range-include-ci-col",
                                                                        ),
                                                                    ],
                                                                    style={"display": "flex", "alignItems": "center", "gap": "12px"},
                                                                ),
                                                                html.Div(
                                                                    [
                                                                        html.Div(
                                                                            dmc.NumberInput(
                                                                                id="observed-curves-rho-min",
                                                                                label="Rho_a min, Ом·м",
                                                                                value=None,
                                                                                min=0,
                                                                                step=1,
                                                                                allowDecimal=True,
                                                                                size="sm",
                                                                            ),
                                                                            id="observed-curves-rho-min-col",
                                                                        ),
                                                                        html.Div(
                                                                            dmc.NumberInput(
                                                                                id="observed-curves-rho-max",
                                                                                label="Rho_a max, Ом·м",
                                                                                value=None,
                                                                                min=0,
                                                                                step=1,
                                                                                allowDecimal=True,
                                                                                size="sm",
                                                                            ),
                                                                            id="observed-curves-rho-max-col",
                                                                        ),
                                                                        html.Div(
                                                                            dmc.NumberInput(
                                                                                id="observed-curves-zmag-min",
                                                                                label="|Z| min, [mV/km]/[nT]",
                                                                                value=None,
                                                                                min=0,
                                                                                step=0.1,
                                                                                allowDecimal=True,
                                                                                size="sm",
                                                                            ),
                                                                            id="observed-curves-zmag-min-col",
                                                                        ),
                                                                        html.Div(
                                                                            dmc.NumberInput(
                                                                                id="observed-curves-zmag-max",
                                                                                label="|Z| max, [mV/km]/[nT]",
                                                                                value=None,
                                                                                min=0,
                                                                                step=0.1,
                                                                                allowDecimal=True,
                                                                                size="sm",
                                                                            ),
                                                                            id="observed-curves-zmag-max-col",
                                                                        ),
                                                                        html.Div(
                                                                            dmc.NumberInput(
                                                                                id="observed-curves-phase-min",
                                                                                label="φ min, °",
                                                                                value=None,
                                                                                step=1,
                                                                                allowDecimal=True,
                                                                                size="sm",
                                                                            ),
                                                                            id="observed-curves-phase-min-col",
                                                                        ),
                                                                        html.Div(
                                                                            dmc.NumberInput(
                                                                                id="observed-curves-phase-max",
                                                                                label="φ max, °",
                                                                                value=None,
                                                                                step=1,
                                                                                allowDecimal=True,
                                                                                size="sm",
                                                                            ),
                                                                            id="observed-curves-phase-max-col",
                                                                        ),
                                                                        html.Div(
                                                                            dmc.NumberInput(
                                                                                id="observed-curves-reim-min",
                                                                                label="Re/Im min",
                                                                                value=None,
                                                                                step=0.1,
                                                                                allowDecimal=True,
                                                                                size="sm",
                                                                            ),
                                                                            id="observed-curves-reim-min-col",
                                                                        ),
                                                                        html.Div(
                                                                            dmc.NumberInput(
                                                                                id="observed-curves-reim-max",
                                                                                label="Re/Im max",
                                                                                value=None,
                                                                                step=0.1,
                                                                                allowDecimal=True,
                                                                                size="sm",
                                                                            ),
                                                                            id="observed-curves-reim-max-col",
                                                                        ),
                                                                    ],
                                                                    style={
                                                                        "display": "flex",
                                                                        "flexWrap": "wrap",
                                                                        "gap": "10px",
                                                                    },
                                                                ),
                                                            ],
                                                            id="observed-curves-common-y-range-col",
                                                        ),
                                                    ],
                                                    style={
                                                        "display": "flex",
                                                        "alignItems": "flex-start",
                                                        "gap": "18px",
                                                        "flexWrap": "wrap",
                                                    },
                                                ),
                                            ],
                                            style={"marginBottom": "10px"},
                                        ),
                                        dmc.Text(
                                            "Выбор компонент",
                                            size="sm",
                                            style={"fontWeight": 600, "marginBottom": "6px"},
                                        ),
                                        dmc.SegmentedControl(
                                            id="observed-curves-component-preset",
                                            value="rho_xy_yx_phase_xy_yx",
                                            data=[
                                                {"value": "rho_xy_yx_phase_xy_yx", "label": "Rhoxy+Rhoyx+PhaseZxy+PhaseZyx"},
                                                {"value": "rho_xy_phase_xy", "label": "Rhoxy+PhaseZxy"},
                                                {"value": "rho_yx_phase_yx", "label": "Rhoyx+PhaseZyx"},
                                                {"value": "tx_ty_real_imag", "label": "Tx+Ty(Re+Im)"},
                                                {"value": "tx_real_imag", "label": "Tx(Re+Im)"},
                                                {"value": "ty_real_imag", "label": "Ty(Re+Im)"},
                                                {"value": "zxx_abs_phase", "label": "|Zxx|+PhaseZxx"},
                                                {"value": "zyy_abs_phase", "label": "|Zyy|+PhaseZyy"},
                                            ],
                                            size="sm",
                                            style={"marginBottom": "10px", "overflowX": "auto"},
                                        ),
                                    ],
                                    style={
                                        "border": "1px solid #e5e7eb",
                                        "borderRadius": "6px",
                                        "padding": "12px",
                                        "marginBottom": "12px",
                                    },
                                ),
                                html.Div(
                                    id="observed-curves-section",
                                    style={
                                        "width": "100%",
                                        "min-height": "600px",
                                        "border": "1px dashed #ccc" if True else None,
                                    },
                                ),
                            ],
                        ),
                        dmc.TabsPanel(
                            value="nrms",
                            children=[
                                html.Div(
                                    [
                                        dmc.Stack(
                                            gap="xs",
                                            children=[
                                                dmc.Grid(
                                                    gutter="xs",
                                                    children=[
                                                        dmc.GridCol(
                                                            dmc.MultiSelect(
                                                                id="inversion-rms-panels",
                                                                label="Панели",
                                                                value=["map", "period", "station"],
                                                                data=[
                                                                    {"value": "map", "label": "Карта"},
                                                                    {"value": "period", "label": "nRMS по периодам"},
                                                                    {"value": "station", "label": "nRMS по станциям"},
                                                                ],
                                                                size="sm",
                                                            ),
                                                            span={"base": 12, "md": 3},
                                                        ),
                                                    ],
                                                ),
                                                dmc.Grid(
                                                    gutter="xs",
                                                    children=[
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="inversion-rms-min",
                                                                label="nRMS min",
                                                                value=0,
                                                                min=0,
                                                                max=1000,
                                                                step=0.5,
                                                                allowDecimal=True,
                                                                decimalScale=2,
                                                                size="sm",
                                                            ),
                                                            span={"base": 6, "md": 1},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="inversion-rms-max",
                                                                label="nRMS max",
                                                                value=5,
                                                                min=0.1,
                                                                max=1000,
                                                                step=0.5,
                                                                allowDecimal=True,
                                                                decimalScale=2,
                                                                size="sm",
                                                            ),
                                                            span={"base": 6, "md": 1},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.Select(
                                                                id="inversion-rms-colorscale",
                                                                label="Цветовая шкала",
                                                                value="RdYlGn_r",
                                                                data=[
                                                                    {"value": "Jet", "label": "Jet"},
                                                                    {"value": "Turbo", "label": "Turbo"},
                                                                    {"value": "Rainbow", "label": "Rainbow"},
                                                                    {"value": "RdBu_r", "label": "RdBu_r"},
                                                                    {"value": "Reds", "label": "Reds"},
                                                                    {"value": "RdYlGn_r", "label": "RdYlGn_r"},
                                                                    {"value": "Spectral_r", "label": "Spectral_r"},
                                                                    {"value": "balance", "label": "balance"},
                                                                    {"value": "curl", "label": "curl"},
                                                                    {"value": "Portland", "label": "Portland"},
                                                                ],
                                                                size="sm",
                                                            ),
                                                            span={"base": 12, "md": 1},
                                                        ),
                                                    ],
                                                ),
                                                dmc.Grid(
                                                    gutter="xs",
                                                    children=[
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="inversion-rms-figure-width",
                                                                label="Ширина рисунка, %",
                                                                value=100,
                                                                min=20,
                                                                max=100,
                                                                step=5,
                                                                size="sm",
                                                            ),
                                                            span={"base": 6, "md": 1},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="inversion-rms-figure-height",
                                                                label="Высота рисунка, px",
                                                                value=860,
                                                                min=320,
                                                                max=4000,
                                                                step=20,
                                                                size="sm",
                                                            ),
                                                            span={"base": 6, "md": 1},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="inversion-rms-map-symbol-size",
                                                                label="Размер символа",
                                                                value=8,
                                                                min=2,
                                                                max=60,
                                                                step=1,
                                                                size="sm",
                                                            ),
                                                            span={"base": 6, "md": 1},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="inversion-rms-map-symbol-spacing",
                                                                label="Расстояние между символами",
                                                                value=1.0,
                                                                min=0,
                                                                max=10,
                                                                step=0.1,
                                                                allowDecimal=True,
                                                                decimalScale=2,
                                                                size="sm",
                                                            ),
                                                            span={"base": 6, "md": 2},
                                                        ),
                                                    ],
                                                ),
                                                dmc.Grid(
                                                    gutter="xs",
                                                    children=[
                                                        dmc.GridCol(
                                                            html.Div(
                                                                [
                                                                    dmc.Text("Формат экспоненты", size="sm", style={"fontWeight": 600}),
                                                                    dmc.SegmentedControl(
                                                                        id="inversion-rms-exponent-format",
                                                                        value="power",
                                                                        data=[
                                                                            {"value": "none", "label": "none"},
                                                                            {"value": "E", "label": "E"},
                                                                            {"value": "power", "label": "power"},
                                                                            {"value": "SI", "label": "SI"},
                                                                            {"value": "B", "label": "B"},
                                                                        ],
                                                                        size="sm",
                                                                    ),
                                                                ]
                                                            ),
                                                            span={"base": 12, "md": 2},
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                [
                                                                    dmc.Text("nRMS по периодам", size="sm", style={"fontWeight": 600}),
                                                                    dmc.SegmentedControl(
                                                                        id="inversion-rms-period-aggregation",
                                                                        value="decade",
                                                                        data=[
                                                                            {"value": "decade", "label": "Среднее по декадам"},
                                                                            {"value": "period", "label": "Каждый период"},
                                                                        ],
                                                                        size="sm",
                                                                    ),
                                                                ]
                                                            ),
                                                            span={"base": 12, "md": 2},
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                [
                                                                    dmc.Text("nRMS summary по станциям", size="sm", style={"fontWeight": 600}),
                                                                    dmc.SegmentedControl(
                                                                        id="inversion-rms-summary-mode",
                                                                        value="summary",
                                                                        data=[
                                                                            {"value": "summary", "label": "TF summary"},
                                                                            {"value": "components", "label": "Компоненты"},
                                                                        ],
                                                                        size="sm",
                                                                    ),
                                                                ]
                                                            ),
                                                            span={"base": 12, "md": 2},
                                                        ),
                                                    ],
                                                ),
                                                dmc.Grid(
                                                    gutter="xs",
                                                    align="end",
                                                    children=[
                                                        dmc.GridCol(
                                                            html.Div(
                                                                [
                                                                    dmc.Text("Карта nRMS", size="sm", style={"fontWeight": 600}),
                                                                    dmc.SegmentedControl(
                                                                        id="inversion-rms-map-period-mode",
                                                                        value="all",
                                                                        data=[
                                                                            {"value": "all", "label": "Все периоды"},
                                                                            {"value": "decade", "label": "По декадам"},
                                                                            {"value": "period", "label": "Один период"},
                                                                        ],
                                                                        size="sm",
                                                                    ),
                                                                ]
                                                            ),
                                                            span={"base": 12, "md": 2.2},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.Checkbox(
                                                                id="inversion-rms-show-station-labels",
                                                                label="Подписи станций",
                                                                checked=False,
                                                                size="sm",
                                                                style={"marginBottom": "8px"},
                                                            ),
                                                            span={"base": 12, "md": 3},
                                                        ),
                                                    ],
                                                ),
                                                dmc.Grid(
                                                    gutter="xs",
                                                    children=[
                                                        dmc.GridCol(
                                                            dmc.Select(
                                                                id="inversion-rms-map-period",
                                                                label="Период, с",
                                                                data=[],
                                                                value=None,
                                                                size="sm",
                                                            ),
                                                            id="inversion-rms-map-period-col",
                                                            style={"display": "none"},
                                                            span={"base": 6, "md": 2},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="inversion-rms-map-period-index",
                                                                label="Номер периода",
                                                                value=1,
                                                                min=1,
                                                                max=1,
                                                                step=1,
                                                                size="sm",
                                                            ),
                                                            id="inversion-rms-map-period-index-col",
                                                            style={"display": "none"},
                                                            span={"base": 6, "md": 2},
                                                        ),
                                                    ],
                                                ),
                                                dmc.Grid(
                                                    gutter="xs",
                                                    children=[
                                                        dmc.GridCol(
                                                            dmc.Select(
                                                                id="inversion-rms-map-render-mode",
                                                                label="Тип карты nRMS",
                                                                value="offset_symbols",
                                                                data=[
                                                                    {"value": "offset_symbols", "label": "Компоненты рядом"},
                                                                    {"value": "component_bubbles", "label": "Компонента кругами"},
                                                                    {"value": "component_bubble_maps", "label": "Карты по компонентам"},
                                                                ],
                                                                size="sm",
                                                            ),
                                                            span={"base": 12, "md": 2},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.Select(
                                                                id="inversion-rms-map-component",
                                                                label="Компонента карты",
                                                                value="Zxy",
                                                                data=[
                                                                    {"value": "Zxx", "label": "Zxx"},
                                                                    {"value": "Zxy", "label": "Zxy"},
                                                                    {"value": "Zyx", "label": "Zyx"},
                                                                    {"value": "Zyy", "label": "Zyy"},
                                                                    {"value": "Tx", "label": "Tx"},
                                                                    {"value": "Ty", "label": "Ty"},
                                                                ],
                                                                size="sm",
                                                            ),
                                                            span={"base": 12, "md": 2},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="inversion-rms-map-bubble-radius",
                                                                label="Радиус круга",
                                                                value=12,
                                                                min=2,
                                                                max=120,
                                                                step=1,
                                                                size="sm",
                                                            ),
                                                            span={"base": 6, "md": 1},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="inversion-rms-map-bubble-opacity",
                                                                label="Прозрачность",
                                                                value=1,
                                                                min=0.05,
                                                                max=1,
                                                                step=0.05,
                                                                allowDecimal=True,
                                                                decimalScale=2,
                                                                size="sm",
                                                            ),
                                                            span={"base": 6, "md": 1},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="inversion-rms-map-bubble-line-width",
                                                                label="Контур",
                                                                value=0.7,
                                                                min=0,
                                                                max=10,
                                                                step=0.1,
                                                                allowDecimal=True,
                                                                decimalScale=2,
                                                                size="sm",
                                                            ),
                                                            span={"base": 6, "md": 1},
                                                        ),
                                                    ],
                                                ),
                                            ],
                                        ),
                                    ],
                                    style={
                                        "border": "1px solid #e5e7eb",
                                        "borderRadius": "6px",
                                        "padding": "12px",
                                        "marginTop": "12px",
                                        "marginBottom": "12px",
                                    },
                                ),
                                html.Div(id="rms-analysis-message", style={"width": "100%"}),
                                dcc.Graph(
                                    id="inversion-rms-graph",
                                    figure={},
                                    responsive=True,
                                    style={"display": "none"},
                                    config={
                                        "toImageButtonOptions": {
                                            "format": "png",
                                            "filename": "mt_inversion_rms",
                                            "width": None,
                                            "height": None,
                                            "scale": 4,
                                        },
                                    },
                                ),
                                html.Div(
                                    [
                                        dcc.Graph(
                                            id="inversion-rms-map-graph",
                                            figure={},
                                            responsive=True,
                                            style={"display": "none"},
                                            config={
                                                "toImageButtonOptions": {
                                                    "format": "png",
                                                    "filename": "mt_inversion_rms_map",
                                                    "width": None,
                                                    "height": None,
                                                    "scale": 4,
                                                },
                                            },
                                        ),
                                        dcc.Graph(
                                            id="inversion-rms-side-graph",
                                            figure={},
                                            responsive=True,
                                            style={"display": "none"},
                                            config={
                                                "toImageButtonOptions": {
                                                    "format": "png",
                                                    "filename": "mt_inversion_rms_panels",
                                                    "width": None,
                                                    "height": None,
                                                    "scale": 4,
                                                },
                                            },
                                        ),
                                    ],
                                    id="inversion-rms-split-graphs",
                                    style={"display": "none"},
                                ),
                                html.Div(
                                    [
                                        dmc.Text("Файлы сходимости ModEM/FEMTIC", size="sm", style={"fontWeight": 600}),
                                        dcc.Upload(
                                            id="nlcg-log-upload",
                                            multiple=True,
                                            accept=".log,.LOG,.txt,.TXT,.cnv,.CNV",
                                            children=dmc.Button(
                                                "Импортировать .log / .cnv",
                                                variant="outline",
                                                size="sm",
                                                style={"marginTop": "8px"},
                                            ),
                                            style={
                                                "width": "fit-content",
                                                "border": "none",
                                                "background": "transparent",
                                                "padding": "0",
                                            },
                                        ),
                                        dmc.Grid(
                                            gutter="xs",
                                            style={"marginTop": "10px"},
                                            children=[
                                                dmc.GridCol(
                                                    dmc.NumberInput(
                                                        id="nlcg-log-figure-width",
                                                        label="Ширина рисунка, %",
                                                        value=100,
                                                        min=20,
                                                        max=100,
                                                        step=5,
                                                        size="sm",
                                                    ),
                                                    span={"base": 6, "md": 2},
                                                ),
                                                dmc.GridCol(
                                                    dmc.NumberInput(
                                                        id="nlcg-log-figure-height",
                                                        label="Высота рисунка, px",
                                                        value=780,
                                                        min=280,
                                                        max=3000,
                                                        step=20,
                                                        size="sm",
                                                    ),
                                                    span={"base": 6, "md": 2},
                                                ),
                                                dmc.GridCol(
                                                    dmc.Checkbox(
                                                        id="nlcg-log-show-only-nrms",
                                                        label="показывать только nRMS",
                                                        checked=False,
                                                        size="sm",
                                                        style={"marginTop": "28px"},
                                                    ),
                                                    span={"base": 12, "md": 3},
                                                ),
                                                dmc.GridCol(
                                                    dmc.Checkbox(
                                                        id="nlcg-log-label-by-alpha",
                                                        label=_label(
                                                            "nlcg_label_by_alpha",
                                                            "Legend by \u03b1 for FEMTIC .cnv",
                                                        ),
                                                        checked=False,
                                                        size="sm",
                                                        style={"marginTop": "28px"},
                                                    ),
                                                    span={"base": 12, "md": 3},
                                                ),
                                            ],
                                        ),
                                    ],
                                    style={
                                        "border": "1px solid #e5e7eb",
                                        "borderRadius": "6px",
                                        "padding": "12px",
                                        "marginTop": "12px",
                                        "marginBottom": "12px",
                                    },
                                ),
                                html.Div(id="nlcg-log-section", style={"width": "100%"}),
                            ],
                        ),
                        dmc.TabsPanel(
                            value="2d-slices",
                            children=[
                                dmc.Button(
                                    "Создать Heatmap профиля",
                                    id="create-profile-heatmap-button",
                                    variant="filled",
                                    size="sm",
                                    style={"width": "100%", "margin-bottom": "15px"},
                                ),
                                slice_tab_layout,
                            ],
                        ),
                        dmc.TabsPanel(
                            value="model-building",
                            children=[
                                dmc.Stack(
                                    gap="md",
                                    children=[
                                        dcc.Store(id="edi-stations-store", data=[]),
                                        dcc.Store(id="model-building-source-kind", data=None),
                                        dcc.Store(id="model-building-meta-store", data={}),
                                        dcc.Store(id="regular-recommendations-store", data=None),
                                        dcc.Store(id="dhexa-recommendations-store", data=None),
                                        dcc.Store(id="dhexa-vertical-blocks-store", data=[{"count": 45, "factor": 1.2}]),
                                        dcc.Store(id="edi-recenter-target", data=None),
                                        dcc.Store(id="ws-preview-model-store", data=None),
                                        dcc.Store(id="dhexa-plan-store", data=None),
                                        dcc.Store(id="dhexa-active-plan-store", data=None),
                                        dcc.Store(id="dhexa-generated-metrics-store", data=None),
                                        dcc.Store(id="obs-site-auto-template-store", data=None),
                                        dcc.Store(id="obs-site-active-template-store", data=None),
                                        dcc.Store(id="source-topography-store", data=None),
                                        dcc.Store(id="source-topography-meta-store", data=None),
                                        # Regular-only processed relief and coverage; source stores above are shared.
                                        dcc.Store(id="topography-grid-store", data=None),
                                        dcc.Store(id="topography-meta-store", data=None),
                                        dcc.Store(
                                            id="ws-pad-blocks-x-store",
                                            data=[{"count": 6, "factor": 1.35}],
                                        ),
                                        dcc.Store(
                                            id="ws-pad-blocks-y-store",
                                            data=[{"count": 6, "factor": 1.35}],
                                        ),
                                        dcc.Store(
                                            id="ws-vertical-blocks-store",
                                            data=[{"count": 45, "factor": 1.2}],
                                        ),
                                        dcc.Interval(
                                            id="edi-recenter-timer",
                                            interval=350,
                                            n_intervals=0,
                                            max_intervals=1,
                                            disabled=True,
                                        ),
                                        dcc.Download(id="ws-download"),
                                        dcc.Download(id="dat-download"),
                                        dcc.Download(id="cov-download"),
                                        dcc.Download(id="femtic-package-download"),
                                        dcc.Download(id="dhexa-package-download"),
                                        dmc.Grid(
                                            [
                                                dmc.GridCol(
                                                    dmc.Stack(
                                                        gap="xs",
                                                        children=[
                                                            html.Div(
                                                                style={
                                                                    "display": "flex",
                                                                    "alignItems": "center",
                                                                    "flexWrap": "wrap",
                                                                    "gap": "8px",
                                                                    "marginTop": "6px",
                                                                    "paddingLeft": "10px",
                                                                    "paddingRight": "10px",
                                                                },
                                                                children=[
                                                                    html.Div(
                                                                        "Тип карты",
                                                                        style={"whiteSpace": "nowrap"},
                                                                    ),
                                                                    dmc.Select(
                                                                        id="edi-basemap-style",
                                                                        value="carto-voyager",
                                                                        clearable=False,
                                                                        size="sm",
                                                                        data=[
                                                                            {"value": "carto-voyager", "label": "carto-voyager (default)"},
                                                                            {"value": "satellite-streets", "label": "satellite (with labels)"},
                                                                            {"value": "satellite", "label": "satellite (no labels)"},
                                                                            {"value": "open-street-map", "label": "open-street-map"},
                                                                            {"value": "carto-positron", "label": "carto-positron"},
                                                                            {"value": "carto-positron-nolabels", "label": "carto-positron (no labels)"},
                                                                            {"value": "carto-darkmatter", "label": "carto-darkmatter"},
                                                                            {"value": "carto-darkmatter-nolabels", "label": "carto-darkmatter (no labels)"},
                                                                            {"value": "carto-voyager-nolabels", "label": "carto-voyager (no labels)"},
                                                                            {"value": "white-bg", "label": "empty map"},
                                                                        ],
                                                                        style={"width": "190px"},
                                                                    ),

                                                                    html.Div(
                                                                        "Подписи пикетов",
                                                                        style={"whiteSpace": "nowrap", "marginLeft": "8px"},
                                                                    ),

                                                                    dmc.SegmentedControl(
                                                                        id="edi-station-label-mode",
                                                                        value="from_filenames",
                                                                        data=[
                                                                            {"value": "from_filenames", "label": "Имена edi-файлов"},
                                                                            {"value": "from_sitenames", "label": "Имена точек"},
                                                                            {"value": "no_labels", "label": "Без подписей"},
                                                                        ],
                                                                        size="sm",
                                                                        style={"minWidth": "380px"},
                                                                    ),
                                                                    dmc.Checkbox(
                                                                        id="show-topography-raster-checkbox",
                                                                        label="Показывать рельеф",
                                                                        checked=False,
                                                                        size="sm",
                                                                        ml="md",
                                                                    ),
                                                                ],
                                                            ),
                                                            html.Div(
                                                                id="dhexa-preview-label",
                                                                children="Сейчас отображается: Regular mesh",
                                                                style={"fontSize": "0.85rem", "color": "#4b5563", "paddingLeft": "10px"},
                                                            ),
                                                            dcc.Graph(
                                                                id="model-building-graph",
                                                                figure=create_empty_edi_map_figure("Загрузите .edi файлы для отображения положения станций", map_style="carto-voyager",
                                                                ),
                                                                style={"width": "100%", "height": "360px"},
                                                                config={"displaylogo": False, "toImageButtonOptions": {"format": "png", "filename": "MT_locations_map", "scale": 6}},
                                                            ),
                                                        ],
                                                    ),
                                                    span={"base": 12, "lg": 9},
                                                ),
                                                dmc.GridCol(
                                                    dmc.Stack(
                                                        gap="md",
                                                        style={"height": "360px"},
                                                        children=[
                                                            dmc.Paper(
                                                                withBorder=True,
                                                                radius="sm",
                                                                p="md",
                                                                children=[
                                                                    dcc.Upload(
                                                                        id="edi-upload",
                                                                        multiple=True,
                                                                        accept=".edi",
                                                                        children=dmc.Button(
                                                                            "Импортировать файлы .edi",
                                                                            variant="filled",
                                                                            size="sm",
                                                                            fullWidth=True,
                                                                        ),
                                                                        style={
                                                                            "width": "100%",
                                                                            "border": "none",
                                                                            "borderRadius": "0",
                                                                            "textAlign": "center",
                                                                            "background": "transparent",
                                                                            "padding": "0",
                                                                            "cursor": "pointer",
                                                                        },
                                                                    ),
                                                                ],
                                                            ),
                                                            dmc.Paper(
                                                                withBorder=True,
                                                                radius="sm",
                                                                p="md",
                                                                children=[
                                                                    dcc.Upload(
                                                                        id="model-building-dat-upload",
                                                                        multiple=False,
                                                                        accept=".dat",
                                                                        children=dmc.Button(
                                                                            "Импортировать ModEM .dat",
                                                                            variant="light",
                                                                            size="sm",
                                                                            fullWidth=True,
                                                                        ),
                                                                        style={
                                                                            "width": "100%",
                                                                            "border": "none",
                                                                            "borderRadius": "0",
                                                                            "textAlign": "center",
                                                                            "background": "transparent",
                                                                            "padding": "0",
                                                                            "cursor": "pointer",
                                                                        },
                                                                    ),
                                                                ],
                                                            ),
                                                            dmc.Paper(
                                                                withBorder=True,
                                                                radius="sm",
                                                                p="md",
                                                                style={
                                                                    "flex": "1",
                                                                    "overflowY": "auto",
                                                                },
                                                                children=[
                                                                    html.Div(
                                                                        "Инфо панель",
                                                                        style={
                                                                            "fontWeight": 600,
                                                                            "marginBottom": "8px",
                                                                        },
                                                                    ),
                                                                    html.Div(id="edi-import-status"),
                                                                ],
                                                            ),
                                                        ],
                                                    ),
                                                    span={"base": 12, "lg": 3},
                                                ),
                                            ],
                                            gutter="md",
                                            align="stretch",
                                            style={"marginBottom": "10px"},
                                        ),
                                        dmc.Grid(
                                            [
                                                dmc.GridCol(
                                                    dmc.Paper(
                                            withBorder=True,
                                            radius="sm",
                                            p="md",
                                            children=[
                                                html.Details(
                                                    [
                                                        html.Summary("Shared topography source (Regular / D-Hexa)"),
                                                    dmc.Group(
                                                        [
                                                            dmc.Checkbox(
                                                                id="topography-big-file-checkbox",
                                                                label="Указать путь к файлу рельефа",
                                                                checked=False,
                                                            ),
                                                            _help_icon("Используйте для больших файлов"),
                                                        ],
                                                        gap=4,
                                                        align="center",
                                                        style={"marginBottom": "8px"},
                                                    ),
                                                    html.Div(
                                                        id="topography-upload-block",
                                                        children=dcc.Upload(
                                                            id="topography-upload",
                                                            multiple=False,
                                                            accept=".xyz,.XYZ,.dat,.DAT,.txt,.TXT,.asc,.ASC",
                                                            children=dmc.Button(
                                                                "Загрузить файл рельефа",
                                                                variant="light",
                                                                size="sm",
                                                            ),
                                                            style={
                                                                "width": "fit-content",
                                                                "border": "none",
                                                                "background": "transparent",
                                                                "padding": "0",
                                                            },
                                                        ),
                                                    ),
                                                    html.Div(
                                                        id="topography-path-block",
                                                        style={"display": "none"},
                                                        children=[
                                                            html.Div(
                                                                "The file is read directly from the server's "
                                                                "disk at the given path, without uploading "
                                                                "through the browser.",
                                                                style={
                                                                    "color": "#6b7280",
                                                                    "fontSize": "0.85rem",
                                                                    "marginBottom": "6px",
                                                                },
                                                            ),
                                                            dmc.Group(
                                                                [
                                                                    dmc.TextInput(
                                                                        id="topography-path",
                                                                        placeholder="C:\\path\\to\\relief.xyz",
                                                                        style={"flex": "1"},
                                                                    ),
                                                                    dmc.Button(
                                                                        "Прочитать",
                                                                        id="topography-path-btn",
                                                                        variant="light",
                                                                        size="sm",
                                                                    ),
                                                                ],
                                                                gap="xs",
                                                                align="flex-end",
                                                            ),
                                                        ],
                                                    ),
                                                    ],
                                                    open=True,
                                                    style={"marginBottom": "10px"},
                                                ),
                                                dmc.Tabs(
                                                    id="mesh-strategy-tabs",
                                                    value="regular",
                                                    children=[
                                                        dmc.TabsList(
                                                            [
                                                                dmc.TabsTab("Regular", value="regular"),
                                                                dmc.TabsTab("D-Hexa", value="dhexa"),
                                                            ]
                                                        ),
                                                        dmc.TabsPanel(
                                                            value="regular",
                                                            pt="sm",
                                                            children=[dmc.Accordion(
                                                    multiple=True,
                                                    variant="contained",
                                                    styles={"item": {"backgroundColor": "#ffffff"}, "content": {"backgroundColor": "#ffffff"}},
                                                    value=[
                                                        "origin", "local", "east", "north", "z", "total", "start", "dat",
                                                    ],
                                                    children=[
                                                        _origin_controls("regular"),
                                                        dmc.AccordionItem(
                                                            value="local",
                                                            children=[
                                                                dmc.AccordionControl("Среднее количество ячеек между точками", icon=DashIconify(icon="tabler:grid-dots", width=20), styles={"control": {"backgroundColor": "#E7F3ED"}}),
                                                                dmc.AccordionPanel(
                                                                    dmc.Grid(
                                                                        [
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="ws-cells-between-points",
                                                                label="Среднее количество ячеек между точками",
                                                                value=5,
                                                                min=0.1,
                                                                step=0.5,
                                                                allowDecimal=True,
                                                                decimalScale=2,
                                                                w="100%",
                                                            ),
                                                            span={"base": 12, "md": 4},
                                                        ),
                                                                        ],
                                                                        gutter="md",
                                                                    ),
                                                                ),
                                                            ],
                                                        ),
                                                        dmc.AccordionItem(
                                                            value="east",
                                                            children=[
                                                                dmc.AccordionControl("Ось Y (восток): ядро и паддинг", icon=DashIconify(icon="tabler:arrows-horizontal", width=20), styles={"control": {"backgroundColor": "#E4F1F2"}}),
                                                                dmc.AccordionPanel(
                                                                    dmc.Grid(
                                                                        [
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="ws-core-cell-size-x",
                                                                label="Ячейка ядра (Y), м",
                                                                value=1000,
                                                                min=1,
                                                                step=100,
                                                                allowDecimal=True,
                                                                w="100%",
                                                            ),
                                                            span={"base": 12, "md": 3},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="ws-core-count-x",
                                                                label="Количество ячеек ядра (без отступов)",
                                                                value=20,
                                                                min=1,
                                                                step=1,
                                                                allowDecimal=False,
                                                                w="100%",
                                                            ),
                                                            span={"base": 12, "md": 5},
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                [
                                                                    html.Div(
                                                                        "Итоговая ширина ядра по Y, м",
                                                                        style={
                                                                            "fontSize": "0.85rem",
                                                                            "marginBottom": "4px",
                                                                        },
                                                                    ),
                                                                    html.Div(
                                                                        id="ws-core-width-x-info",
                                                                        style={
                                                                            "height": "36px",
                                                                            "padding": "7px 10px",
                                                                            "border": "1px solid #ced4da",
                                                                            "borderRadius": "4px",
                                                                            "background": "#f8f9fa",
                                                                        },
                                                                    ),
                                                                ]
                                                            ),
                                                            span={"base": 12, "md": 4},
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                style={
                                                                    "borderTop": "1px dashed #d1d5db",
                                                                    "margin": "2px 0 2px 0",
                                                                }
                                                            ),
                                                            span=12,
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                "Отступы ядра по оси Y",
                                                                style={
                                                                    "fontWeight": 600,
                                                                    "color": "#374151",
                                                                },
                                                            ),
                                                            span=12,
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="ws-margin-n-x",
                                                                label="Отступ W, яч",
                                                                value=5,
                                                                min=0,
                                                                step=1,
                                                                allowDecimal=False,
                                                                w="100%",
                                                            ),
                                                            span={"base": 12, "md": 3},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="ws-margin-s-x",
                                                                label="Отступ E, яч",
                                                                value=5,
                                                                min=0,
                                                                step=1,
                                                                allowDecimal=False,
                                                                w="100%",
                                                            ),
                                                            span={"base": 12, "md": 3},
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                [
                                                                    html.Div(
                                                                        "Всего ячеек ядра по оси Y",
                                                                        style={
                                                                            "fontSize": "0.85rem",
                                                                            "marginBottom": "4px",
                                                                        },
                                                                    ),
                                                                    html.Div(
                                                                        id="ws-core-total-count-x-info",
                                                                        style={
                                                                            "height": "36px",
                                                                            "padding": "7px 10px",
                                                                            "border": "1px solid #ced4da",
                                                                            "borderRadius": "4px",
                                                                            "background": "#f8f9fa",
                                                                        },
                                                                    ),
                                                                ]
                                                            ),
                                                            span={"base": 12, "md": 3},
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                style={
                                                                    "borderTop": "1px dashed #d1d5db",
                                                                    "margin": "2px 0 2px 0",
                                                                }
                                                            ),
                                                            span=12,
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                "Паддинг по оси Y",
                                                                style={
                                                                    "fontWeight": 600,
                                                                    "color": "#374151",
                                                                },
                                                            ),
                                                            span=12,
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                [
                                                                    html.Div(
                                                                        "Всего паддинг-ячеек по оси Y",
                                                                        style={
                                                                            "fontSize": "0.85rem",
                                                                            "marginBottom": "4px",
                                                                        },
                                                                    ),
                                                                    html.Div(
                                                                        id="ws-pad-count-x",
                                                                        children="6",
                                                                        style={
                                                                            "height": "36px",
                                                                            "padding": "7px 10px",
                                                                            "border": "1px solid #ced4da",
                                                                            "borderRadius": "4px",
                                                                            "background": "#f8f9fa",
                                                                        },
                                                                    ),
                                                                ]
                                                            ),
                                                            span={"base": 12, "md": 4},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="ws-pad-first-x",
                                                                label="Паддинг по Y: 1-я ячейка, м",
                                                                value=1000,
                                                                min=1,
                                                                step=100,
                                                                allowDecimal=True,
                                                                w="100%",
                                                            ),
                                                            span={"base": 12, "md": 4},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="ws-pad-factor-x",
                                                                label="Паддинг по Y: коэф. нового блока",
                                                                value=1.35,
                                                                min=0.001,
                                                                step=0.1,
                                                                allowDecimal=True,
                                                                decimalScale=2,
                                                                w="100%",
                                                            ),
                                                            span={"base": 12, "md": 4},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.Group(
                                                                [
                                                                    dmc.Button(
                                                                        "Добавить блок",
                                                                        id="ws-pad-blocks-x-add",
                                                                        variant="light",
                                                                        size="xs",
                                                                    ),
                                                                    dmc.Button(
                                                                        "Удалить последний",
                                                                        id="ws-pad-blocks-x-remove",
                                                                        variant="outline",
                                                                        color="red",
                                                                        size="xs",
                                                                        disabled=True,
                                                                    ),
                                                                ],
                                                                gap="xs",
                                                            ),
                                                            span=12,
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                            make_padding_block_editor_rows(
                                                                    "x", [{"count": 6, "factor": 1.35}]
                                                                ),
                                                                id="ws-pad-blocks-x-container",
                                                            ),
                                                            span=12,
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                [
                                                                    html.Div(
                                                                        "Итоговая ширина паддинга по Y, м",
                                                                        style={
                                                                            "fontSize": "0.85rem",
                                                                            "marginBottom": "4px",
                                                                        },
                                                                    ),
                                                                    html.Div(
                                                                        id="ws-pad-width-x-info",
                                                                        style={
                                                                            "height": "36px",
                                                                            "padding": "7px 10px",
                                                                            "border": "1px solid #ced4da",
                                                                            "borderRadius": "4px",
                                                                            "background": "#f8f9fa",
                                                                        },
                                                                    ),
                                                                ]
                                                            ),
                                                            span={"base": 12, "md": 4},
                                                        ),
                                                                        ],
                                                                        gutter="md",
                                                                    ),
                                                                ),
                                                            ],
                                                        ),
                                                        dmc.AccordionItem(
                                                            value="north",
                                                            children=[
                                                                dmc.AccordionControl("Ось X (север): ядро и паддинг", icon=DashIconify(icon="tabler:arrows-vertical", width=20), styles={"control": {"backgroundColor": "#E6EEF6"}}),
                                                                dmc.AccordionPanel(
                                                                    dmc.Grid(
                                                                        [
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="ws-core-cell-size-y",
                                                                label="Ячейка ядра (X), м",
                                                                value=1000,
                                                                min=1,
                                                                step=100,
                                                                allowDecimal=True,
                                                                w="100%",
                                                            ),
                                                            span={"base": 12, "md": 3},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="ws-core-count-y",
                                                                label="Количество ячеек ядра (без отступов)",
                                                                value=20,
                                                                min=1,
                                                                step=1,
                                                                allowDecimal=False,
                                                                w="100%",
                                                            ),
                                                            span={"base": 12, "md": 5},
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                [
                                                                    html.Div(
                                                                        "Итоговая ширина ядра по X, м",
                                                                        style={
                                                                            "fontSize": "0.85rem",
                                                                            "marginBottom": "4px",
                                                                        },
                                                                    ),
                                                                    html.Div(
                                                                        id="ws-core-width-y-info",
                                                                        style={
                                                                            "height": "36px",
                                                                            "padding": "7px 10px",
                                                                            "border": "1px solid #ced4da",
                                                                            "borderRadius": "4px",
                                                                            "background": "#f8f9fa",
                                                                        },
                                                                    ),
                                                                ]
                                                            ),
                                                            span={"base": 12, "md": 4},
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                style={
                                                                    "borderTop": "1px dashed #d1d5db",
                                                                    "margin": "2px 0 2px 0",
                                                                }
                                                            ),
                                                            span=12,
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                "Отступы ядра по оси X",
                                                                style={
                                                                    "fontWeight": 600,
                                                                    "color": "#374151",
                                                                },
                                                            ),
                                                            span=12,
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="ws-margin-e-y",
                                                                label="Отступ N, яч",
                                                                value=5,
                                                                min=0,
                                                                step=1,
                                                                allowDecimal=False,
                                                                w="100%",
                                                            ),
                                                            span={"base": 12, "md": 3},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="ws-margin-w-y",
                                                                label="Отступ S, яч",
                                                                value=5,
                                                                min=0,
                                                                step=1,
                                                                allowDecimal=False,
                                                                w="100%",
                                                            ),
                                                            span={"base": 12, "md": 3},
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                [
                                                                    html.Div(
                                                                        "Всего ячеек ядра по оси X",
                                                                        style={
                                                                            "fontSize": "0.85rem",
                                                                            "marginBottom": "4px",
                                                                        },
                                                                    ),
                                                                    html.Div(
                                                                        id="ws-core-total-count-y-info",
                                                                        style={
                                                                            "height": "36px",
                                                                            "padding": "7px 10px",
                                                                            "border": "1px solid #ced4da",
                                                                            "borderRadius": "4px",
                                                                            "background": "#f8f9fa",
                                                                        },
                                                                    ),
                                                                ]
                                                            ),
                                                            span={"base": 12, "md": 3},
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                style={
                                                                    "borderTop": "1px dashed #d1d5db",
                                                                    "margin": "2px 0 2px 0",
                                                                }
                                                            ),
                                                            span=12,
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                "Паддинг по оси X",
                                                                style={
                                                                    "fontWeight": 600,
                                                                    "color": "#374151",
                                                                },
                                                            ),
                                                            span=12,
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                [
                                                                    html.Div(
                                                                        "Всего паддинг-ячеек по оси X",
                                                                        style={
                                                                            "fontSize": "0.85rem",
                                                                            "marginBottom": "4px",
                                                                        },
                                                                    ),
                                                                    html.Div(
                                                                        id="ws-pad-count-y",
                                                                        children="6",
                                                                        style={
                                                                            "height": "36px",
                                                                            "padding": "7px 10px",
                                                                            "border": "1px solid #ced4da",
                                                                            "borderRadius": "4px",
                                                                            "background": "#f8f9fa",
                                                                        },
                                                                    ),
                                                                ]
                                                            ),
                                                            span={"base": 12, "md": 4},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="ws-pad-first-y",
                                                                label="Паддинг по X: 1-я ячейка, м",
                                                                value=1000,
                                                                min=1,
                                                                step=100,
                                                                allowDecimal=True,
                                                                w="100%",
                                                            ),
                                                            span={"base": 12, "md": 4},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="ws-pad-factor-y",
                                                                label="Паддинг по X: коэф. нового блока",
                                                                value=1.35,
                                                                min=0.001,
                                                                step=0.1,
                                                                allowDecimal=True,
                                                                decimalScale=2,
                                                                w="100%",
                                                            ),
                                                            span={"base": 12, "md": 4},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.Group(
                                                                [
                                                                    dmc.Button(
                                                                        "Добавить блок",
                                                                        id="ws-pad-blocks-y-add",
                                                                        variant="light",
                                                                        size="xs",
                                                                    ),
                                                                    dmc.Button(
                                                                        "Удалить последний",
                                                                        id="ws-pad-blocks-y-remove",
                                                                        variant="outline",
                                                                        color="red",
                                                                        size="xs",
                                                                        disabled=True,
                                                                    ),
                                                                ],
                                                                gap="xs",
                                                            ),
                                                            span=12,
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                            make_padding_block_editor_rows(
                                                                    "y", [{"count": 6, "factor": 1.35}]
                                                                ),
                                                                id="ws-pad-blocks-y-container",
                                                            ),
                                                            span=12,
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                [
                                                                    html.Div(
                                                                        "Итоговая ширина паддинга по X, м",
                                                                        style={
                                                                            "fontSize": "0.85rem",
                                                                            "marginBottom": "4px",
                                                                        },
                                                                    ),
                                                                    html.Div(
                                                                        id="ws-pad-width-y-info",
                                                                        style={
                                                                            "height": "36px",
                                                                            "padding": "7px 10px",
                                                                            "border": "1px solid #ced4da",
                                                                            "borderRadius": "4px",
                                                                            "background": "#f8f9fa",
                                                                        },
                                                                    ),
                                                                ]
                                                            ),
                                                            span={"base": 12, "md": 4},
                                                        ),
                                                                        ],
                                                                        gutter="md",
                                                                    ),
                                                                ),
                                                            ],
                                                        ),
                                                        _vertical_grid_panel(),
                                                        dmc.AccordionItem(
                                                            value="total",
                                                            children=[
                                                                dmc.AccordionControl("Общее количество ячеек модели", icon=DashIconify(icon="tabler:sum", width=20), styles={"control": {"backgroundColor": "#F1EBF5"}}),
                                                                dmc.AccordionPanel(
                                                                    dmc.Grid(
                                                                        [
                                                        dmc.GridCol(
                                                            html.Div(
                                                                id="ws-total-cells-info",
                                                                style={
                                                                    "minHeight": "36px",
                                                                    "padding": "7px 10px",
                                                                    "border": "1px solid #ced4da",
                                                                    "borderRadius": "4px",
                                                                    "background": "#f8f9fa",
                                                                },
                                                            ),
                                                            span={"base": 12, "md": 6},
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                id="femtic-total-cells-info",
                                                                style={
                                                                    "minHeight": "36px",
                                                                    "padding": "7px 10px",
                                                                    "border": "1px solid #ced4da",
                                                                    "borderRadius": "4px",
                                                                    "background": "#f8f9fa",
                                                                },
                                                            ),
                                                            span={"base": 12, "md": 6},
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(
                                                                id="ws-topography-alignment-info",
                                                                style={
                                                                    "color": "#92400e",
                                                                    "fontSize": "0.9rem",
                                                                },
                                                            ),
                                                            span=12,
                                                        ),
                                                                        ],
                                                                        gutter="md",
                                                                    ),
                                                                ),
                                                            ],
                                                        ),
                                                        dmc.AccordionItem(
                                                            value="start",
                                                            children=[
                                                                dmc.AccordionControl("Стартовая/априорная модель", icon=DashIconify(icon="tabler:cube", width=20), styles={"control": {"backgroundColor": "#F8ECE8"}}),
                                                                dmc.AccordionPanel(
                                                                    dmc.Grid(
                                                                        [
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="regular-initial-resistivity",
                                                                label="УЭС полупространства, Ом·м",
                                                                value=100,
                                                                min=0.01,
                                                                step=10,
                                                                allowDecimal=True,
                                                                w="100%",
                                                            ),
                                                            span={"base": 12, "md": 6},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.Select(
                                                                id="regular-depth-factor",
                                                                label="Множитель рекомендуемой максимальной глубины",
                                                                value="4",
                                                                clearable=False,
                                                                data=[
                                                                    {"value": "3", "label": "3"},
                                                                    {"value": "4", "label": "4"},
                                                                    {"value": "5", "label": "5"},
                                                                    {"value": "6", "label": "6"},
                                                                ],
                                                                w="100%",
                                                            ),
                                                            span={"base": 12, "md": 6},
                                                        ),
                                                        dmc.GridCol(
                                                            html.Div(style={"height": 0}),
                                                            span=12,
                                                        ),
                                                                        ],
                                                                        gutter="md",
                                                                    ),
                                                                ),
                                                            ],
                                                        ),
                                                        _data_configuration_panel("regular"),
                                                    ],
                                                ),
                                            dmc.Accordion(
                                                multiple=True,
                                                variant="contained",
                                                styles={"item": {"backgroundColor": "#ffffff"}, "content": {"backgroundColor": "#ffffff"}},
                                                value=["relief"],
                                                children=[
                                                        dmc.AccordionItem(
                                                            value="relief",
                                                            children=[
                                                                dmc.AccordionControl(
                                                                    dmc.Group(
                                                                        [
                                                                            html.Div("Рельеф и глубины"),
                                                                _help_icon(
                                                                    "Формат файла: регулярная сетка XYZ (x y z) или ESRI ASCII (.asc). "
                                                                    "Координаты — проекционные (м) или географические (широта/долгота). "
                                                                    "Z — высоты в метрах: положительные — суша, отрицательные — глубины моря."
                                                                ),
                                                                        ],
                                                                        gap=4,
                                                                        align="center",
                                                                    ),
                                                                    icon=DashIconify(icon="tabler:mountain", width=20),
                                                                    styles={"control": {"backgroundColor": "#F6EBEF"}},
                                                                ),
                                                                dmc.AccordionPanel(
                                                                    children=[
                                                        dmc.Divider(my="sm"),
                                                        dmc.Checkbox(
                                                            id="regular-use-topography-checkbox",
                                                            label="Учитывать рельеф при генерации файлов моделей",
                                                            checked=False,
                                                            mb="sm",
                                                        ),
                                                        dmc.Group(
                                                            [
                                                                dmc.NumberInput(
                                                                    id="regular-topography-decimation",
                                                                    label="Прореживание сетки",
                                                                    value=1,
                                                                    min=1,
                                                                    step=1,
                                                                    allowDecimal=False,
                                                                    debounce=500,
                                                                    style={"maxWidth": "240px"},
                                                                ),
                                                                _help_icon(
                                                                    "Averages the relief grid in N×N node blocks before use. 1 = no decimation."
                                                                ),
                                                            ],
                                                            gap=4,
                                                            align="flex-end",
                                                        ),
                                                        dmc.Grid(
                                                            [
                                                                dmc.GridCol(
                                                                    dmc.Select(
                                                                        id="topography-sampling-mode",
                                                                        label="Расчёт высоты рельефа",
                                                                        value="adaptive",
                                                                        clearable=False,
                                                                        data=[
                                                                            {"value": "adaptive", "label": "Автоматически"},
                                                                            {"value": "bilinear", "label": "По центру ячейки"},
                                                                        ],
                                                                        size="sm",
                                                                    ),
                                                                    span={"base": 12, "md": 4},
                                                                ),
                                                                dmc.GridCol(
                                                                    dmc.Select(
                                                                        id="topography-ocean-mode",
                                                                        label="Учёт моря",
                                                                        value="sea",
                                                                        clearable=False,
                                                                        data=[
                                                                            {"value": "none", "label": "Без воды"},
                                                                            {"value": "sea", "label": "Море"},
                                                                        ],
                                                                        size="sm",
                                                                    ),
                                                                    span={"base": 12, "md": 4},
                                                                ),
                                                                dmc.GridCol(
                                                                    dmc.NumberInput(
                                                                        id="topography-ocean-resistivity",
                                                                        label="УЭС моря, Ом·м",
                                                                        value=0.3,
                                                                        min=0.001,
                                                                        step=0.1,
                                                                        allowDecimal=True,
                                                                        size="sm",
                                                                    ),
                                                                    span={"base": 12, "md": 4},
                                                                ),
                                                                dmc.GridCol(
                                                                    html.Details(
                                                                        [
                                                                            html.Summary("Расширенные настройки моря"),
                                                                            dmc.NumberInput(
                                                                                id="topography-ocean-fix-threshold",
                                                                                label="Порог закрепления воды",
                                                                                value=1.0,
                                                                                min=0.0,
                                                                                max=1.0,
                                                                                step=0.05,
                                                                                allowDecimal=True,
                                                                                size="sm",
                                                                                mt="xs",
                                                                            ),
                                                                        ]
                                                                    ),
                                                                    span={"base": 12, "md": 4},
                                                                ),
                                                                dmc.GridCol(
                                                                    dmc.Select(
                                                                        id="topography-ocean-station-position",
                                                                        label="Морские станции",
                                                                        value="surface",
                                                                        clearable=False,
                                                                        data=[
                                                                            {"value": "surface", "label": "На поверхности воды"},
                                                                            {"value": "seafloor", "label": "На морском дне"},
                                                                        ],
                                                                        size="sm",
                                                                    ),
                                                                    span={"base": 12, "md": 4},
                                                                ),
                                                                dmc.GridCol(
                                                                    dmc.Select(
                                                                        id="topography-air-resistivity",
                                                                        label="УЭС воздуха",
                                                                        value="1e12",
                                                                        clearable=False,
                                                                        data=[
                                                                            {"value": "1e8", "label": "10^8 Ом·м"},
                                                                            {"value": "1e10", "label": "10^10 Ом·м"},
                                                                            {"value": "1e12", "label": "10^12 Ом·м"},
                                                                        ],
                                                                        size="sm",
                                                                    ),
                                                                    span={"base": 12, "md": 4},
                                                                ),
                                                                *[
                                                                    dmc.GridCol(
                                                                        dmc.NumberInput(
                                                                            id=f"topography-land-taper-{side}-cells",
                                                                            label=f"Сглаживание суши: {label}, яч.",
                                                                            value=0,
                                                                            min=0,
                                                                            step=1,
                                                                            allowDecimal=False,
                                                                            size="sm",
                                                                        ),
                                                                        span={"base": 6, "md": 3},
                                                                    )
                                                                    for side, label in (
                                                                        ("north", "север"),
                                                                        ("south", "юг"),
                                                                        ("east", "восток"),
                                                                        ("west", "запад"),
                                                                    )
                                                                ],
                                                            ],
                                                            gutter="xs",
                                                            style={"marginTop": "8px"},
                                                        ),
                                                        dmc.Divider(my="sm"),
                                                        html.Div(
                                                            id="topography-import-status",
                                                            style={"marginTop": "8px"},
                                                        ),
                                                        html.Div(
                                                            id="topography-import-stats",
                                                            style={"marginTop": "8px"},
                                                        ),
                                                        dmc.Divider(my="sm"),
                                                        dcc.Store(id="ws-air-blocks-store"),
                                                        html.Div(
                                                            id="ws-air-editor-block",
                                                            style={"marginTop": "12px"},
                                                            children=[
                                                                html.Div(
                                                                    "Настройка слоёв воздуха",
                                                                    style={
                                                                        "fontWeight": 600,
                                                                        "marginBottom": "6px",
                                                                    },
                                                                ),
                                                                dmc.NumberInput(
                                                                    id="ws-air-first-cell",
                                                                    label="Первая ячейка воздуха, м",
                                                                    description="Air first cell size; air auto-fits to the relief height.",
                                                                    value=50,
                                                                    min=1,
                                                                    step=10,
                                                                    allowDecimal=True,
                                                                    style={"maxWidth": "280px"},
                                                                ),
                                                                dmc.SegmentedControl(
                                                                    id="ws-air-mode",
                                                                    value="fixed",
                                                                    data=[
                                                                        {"value": "fixed", "label": "Фиксированный шаг"},
                                                                        {"value": "blocks", "label": "Настраиваемые блоки"},
                                                                    ],
                                                                    size="sm",
                                                                    style={"marginTop": "8px"},
                                                                ),
                                                                html.Div(
                                                                    "Воздух рассчитывается автоматически с равномерным шагом. "
                                                                    "Выберите «Настраиваемые блоки», чтобы настроить слои.",
                                                                    id="ws-air-auto-note",
                                                                    style={
                                                                        "color": "#6b7280",
                                                                        "fontSize": "0.85rem",
                                                                        "margin": "8px 0",
                                                                    },
                                                                ),
                                                                html.Div(
                                                                    id="ws-air-info",
                                                                    style={"marginBottom": "12px"},
                                                                ),
                                                                html.Div(
                                                                    id="ws-air-blocks-buttons",
                                                                    style={"display": "none"},
                                                                    children=dmc.Group(
                                                                        [
                                                                            dmc.Button(
                                                                                "Добавить блок",
                                                                                id="ws-air-blocks-add",
                                                                                variant="light",
                                                                                size="xs",
                                                                            ),
                                                                            dmc.Button(
                                                                                "Удалить последний блок",
                                                                                id="ws-air-blocks-remove",
                                                                                variant="outline",
                                                                                color="red",
                                                                                size="xs",
                                                                                disabled=True,
                                                                            ),
                                                                        ],
                                                                        gap="xs",
                                                                        style={"marginTop": "8px", "marginBottom": "6px"},
                                                                    ),
                                                                ),
                                                                html.Div(id="ws-air-blocks-container"),
                                                            ],
                                                        ),
                                                                    ],
                                                                ),
                                                            ],
                                                        ),
                                                    ],
                                                ),
                                                            ],
                                                        ),
                                                html.Div(
                                                    id="regular-export-controls",
                                                    children=dmc.Accordion(
                                                        multiple=True,
                                                        variant="contained",
                                                        styles={"item": {"backgroundColor": "#ffffff"}, "content": {"backgroundColor": "#ffffff"}},
                                                        value=["cov", "export", "femtic"],
                                                        children=[
                                                        dmc.AccordionItem(
                                                            value="cov",
                                                            children=[
                                                                dmc.AccordionControl("Параметры файла ковариации ModEM (.cov)", icon=DashIconify(icon="tabler:layers-subtract", width=20), styles={"control": {"backgroundColor": "#F7F3E5"}}),
                                                                dmc.AccordionPanel(
                                                dmc.Grid(
                                                    [
                                                        dmc.GridCol(
                                                            dmc.Checkbox(
                                                                id="cov-create-enabled",
                                                                label="Создать .cov файл",
                                                                checked=True,
                                                                color="blue",
                                                            ),
                                                            span={"base": 12, "md": 3},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="cov-smoothing-horizontal",
                                                                label="Сглаживание по X/Y",
                                                                value=0.3,
                                                                min=0.0,
                                                                step=0.1,
                                                                allowDecimal=True,
                                                                decimalScale=3,
                                                                w="100%",
                                                            ),
                                                            span={"base": 12, "md": 3},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="cov-smoothing-vertical",
                                                                label="Сглаживание по Z",
                                                                value=0.3,
                                                                min=0.0,
                                                                step=0.1,
                                                                allowDecimal=True,
                                                                decimalScale=3,
                                                                w="100%",
                                                            ),
                                                            span={"base": 12, "md": 3},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="cov-smoothing-iterations",
                                                                label="Количество сглаживаний",
                                                                value=2,
                                                                min=0,
                                                                step=1,
                                                                allowDecimal=False,
                                                                w="100%",
                                                            ),
                                                            span={"base": 12, "md": 3},
                                                        ),
                                                    ],
                                                    gutter="md",
                                                    mt="sm",
                                                ),
                                                                ),
                                                            ],
                                                        ),
                                                        dmc.AccordionItem(
                                                            value="export",
                                                            children=[
                                                                dmc.AccordionControl("Экспорт файлов модели", icon=DashIconify(icon="tabler:package-export", width=20), styles={"control": {"backgroundColor": "#EEF2E7"}}),
                                                                dmc.AccordionPanel(
                                                                    children=[
                                                dmc.Group(
                                                    [
                                                        html.Div(
                                                            [
                                                                html.Div(
                                                                    "Базовое имя файлов",
                                                                    style={
                                                                        "fontSize": "0.85rem",
                                                                        "marginBottom": "4px",
                                                                    },
                                                                ),
                                                                dcc.Input(
                                                                    id="model-export-basename",
                                                                    type="text",
                                                                    value="start_model",
                                                                    style={
                                                                        "minWidth": "260px",
                                                                        "height": "36px",
                                                                        "padding": "0 10px",
                                                                        "border": "1px solid #ced4da",
                                                                        "borderRadius": "4px",
                                                                    },
                                                                ),
                                                            ],
                                                        ),
                                                        dmc.Button(
                                                            "Сгенерировать файлы",
                                                            id="ws-generate-button",
                                                            variant="filled",
                                                        ),
                                                    ],
                                                    align="flex-end",
                                                    mt="sm",
                                                ),
                                                html.Div(
                                                    id="ws-generation-status",
                                                    style={"marginTop": "8px"},
                                                ),
                                                                    ],
                                                                ),
                                                            ],
                                                        ),
                                                        dmc.AccordionItem(
                                                            value="femtic",
                                                            children=[
                                                                dmc.AccordionControl(
                                                                    "Экспорт FEMTIC mesh",
                                                                    icon=DashIconify(icon="tabler:hexagon", width=20),
                                                                    styles={"control": {"backgroundColor": "#E8F1EB"}},
                                                                ),
                                                                dmc.AccordionPanel(
                                                                    children=[
                                                                        html.Div(
                                                                            "Экспорт конформной FEMTIC Hexa-сетки из текущей Regular mesh. Локальное сгущение отключено.",
                                                                            style={"color": "#6b7280", "fontSize": "0.9rem", "marginBottom": "10px"},
                                                                        ),
                                                                        dmc.Grid(
                                                                            [
                                                                                dmc.GridCol(
                                                                                    dmc.NumberInput(
                                                                                        id="femtic-topography-max-points",
                                                                                        label="Точек рельефа для расчёта",
                                                                                        description="Сколько ближайших точек участвует в расчёте.",
                                                                                        value=3,
                                                                                        min=1,
                                                                                        step=1,
                                                                                        allowDecimal=False,
                                                                                        w="100%",
                                                                                    ),
                                                                                    span={"base": 12, "md": 4},
                                                                                ),
                                                                                dmc.GridCol(
                                                                                    dmc.NumberInput(
                                                                                        id="femtic-topography-search-radius",
                                                                                        label="Радиус поиска точек, км",
                                                                                        description="Максимальное расстояние до используемых точек.",
                                                                                        value=3.0,
                                                                                        min=0.000001,
                                                                                        step=0.1,
                                                                                        allowDecimal=True,
                                                                                        decimalScale=6,
                                                                                        w="100%",
                                                                                    ),
                                                                                    span={"base": 12, "md": 4},
                                                                                ),
                                                                                dmc.GridCol(
                                                                                    dmc.NumberInput(
                                                                                        id="femtic-topography-epsilon",
                                                                                        label="Защитная поправка расстояния, км",
                                                                                        description="Предотвращает деление на ноль; обычно менять не требуется.",
                                                                                        value=0.001,
                                                                                        min=0.000001,
                                                                                        step=0.001,
                                                                                        allowDecimal=True,
                                                                                        decimalScale=6,
                                                                                        w="100%",
                                                                                    ),
                                                                                    span={"base": 12, "md": 4},
                                                                                ),
                                                                            ],
                                                                            gutter="md",
                                                                            mb="sm",
                                                                        ),
                                                                        dmc.Button(
                                                                            "Сформировать FEMTIC mesh",
                                                                            id="femtic-generate-button",
                                                                            variant="light",
                                                                        ),
                                                                        html.Div(
                                                                            id="femtic-generation-status",
                                                                            style={"marginTop": "8px"},
                                                                        ),
                                                                    ],
                                                                ),
                                                            ],
                                                        ),
                                                    ],
                                                ),
                                                        ),
                                                        dmc.TabsPanel(
                                                            value="dhexa",
                                                            pt="sm",
                                                            children=dmc.Stack(
                                                                gap="sm",
                                                                children=[
                                                                    dmc.Accordion(
                                                                        multiple=True,
                                                                        variant="contained",
                                                                        value=["origin", "start", "dat"],
                                                                        children=[_origin_controls("dhexa"), _dhexa_physical_controls(), _data_configuration_panel("dhexa")],
                                                                    ),
                                                                    dmc.Group(
                                                                        [
                                                                            dmc.Checkbox(id="dhexa-show-cuboids", label="Global D-Hexa cuboids", checked=True, size="sm"),
                                                                            dmc.Checkbox(id="dhexa-show-obs-site", label="Obs-site refinement", checked=True, size="sm"),
                                                                        ],
                                                                        gap="md",
                                                                    ),
                                                                    dmc.Accordion(
                                                                        children=[_vertical_grid_panel("dhexa")],
                                                                        multiple=True,
                                                                        value=["z"],
                                                                    ),
                                                                    dmc.SegmentedControl(
                                                                        id="dhexa-mode",
                                                                        value="automatic",
                                                                        data=[
                                                                            {"value": "automatic", "label": "Automatic from recommendations"},
                                                                            {"value": "manual", "label": "Manual / Custom"},
                                                                        ],
                                                                        fullWidth=True,
                                                                    ),
                                                                    dmc.Paper(
                                                                        withBorder=True,
                                                                        radius="sm",
                                                                        p="sm",
                                                                        children=html.Div(id="dhexa-plan-summary"),
                                                                    ),
                                                                    html.Div(
                                                                        id="dhexa-actual-metrics",
                                                                        children="Actual generated D-Hexa total: — (makeDHexaMesh ещё не запускался).",
                                                                        style={"fontWeight": 600},
                                                                    ),
                                                                    html.Div(
                                                                        id="dhexa-manual-editor",
                                                                        style={"display": "none"},
                                                                        children=[
                                                                            html.Div("Global CUBOID settings", style={"fontWeight": 600}),
                                                                            dmc.Grid(
                                                                                [
                                                                                    dmc.GridCol(dmc.NumberInput(id="dhexa-center-x", label="Center X / North, km", decimalScale=6), span={"base": 12, "md": 3}),
                                                                                    dmc.GridCol(dmc.NumberInput(id="dhexa-center-y", label="Center Y / East, km", decimalScale=6), span={"base": 12, "md": 3}),
                                                                                    dmc.GridCol(dmc.NumberInput(id="dhexa-center-z", label="Center Z, km", decimalScale=6), span={"base": 12, "md": 3}),
                                                                                    dmc.GridCol(dmc.NumberInput(id="dhexa-rotation", label="Rotation, °", decimalScale=4), span={"base": 12, "md": 3}),
                                                                                ],
                                                                                gutter="xs",
                                                                            ),
                                                                            dash_table.DataTable(
                                                                                id="dhexa-manual-cuboids-table",
                                                                                columns=[
                                                                                    {"name": "a (X/N), km", "id": "a_km", "type": "numeric"},
                                                                                    {"name": "b (Y/E), km", "id": "b_km", "type": "numeric"},
                                                                                    {"name": "c (Z), km", "id": "c_km", "type": "numeric"},
                                                                                    {"name": "Upper-limit lh, km", "id": "lh_km", "type": "numeric"},
                                                                                ],
                                                                                data=[],
                                                                                editable=True,
                                                                                row_deletable=True,
                                                                                style_table={"overflowX": "auto", "marginTop": "8px"},
                                                                                style_cell={"padding": "6px", "fontFamily": "inherit"},
                                                                            ),
                                                                            dmc.Group(
                                                                                [
                                                                                    dmc.Button("Добавить уровень", id="dhexa-add-level", variant="light", size="xs"),
                                                                                    dmc.Button("Copy current automatic plan", id="dhexa-copy-auto", variant="outline", size="xs"),
                                                                                ],
                                                                                gap="xs",
                                                                                mt="xs",
                                                                            ),
                                                                        ],
                                                                    ),
                                                                    dmc.Divider(label="Observation-site refinement", labelPosition="left"),
                                                                    dmc.Checkbox(
                                                                        id="obs-site-enabled",
                                                                        label="Уплотнение около пунктов наблюдения",
                                                                        checked=False,
                                                                    ),
                                                                    dmc.Group(
                                                                        [
                                                                            dmc.SegmentedControl(
                                                                                id="obs-site-mode",
                                                                                value="automatic",
                                                                                data=[
                                                                                    {"value": "automatic", "label": "Automatic"},
                                                                                    {"value": "custom", "label": "Custom template"},
                                                                                ],
                                                                            ),
                                                                            html.Div([html.Strong("Stations: "), html.Span(id="obs-site-count", children="0")]),
                                                                        ],
                                                                        gap="md",
                                                                    ),
                                                                    dmc.Paper(
                                                                        withBorder=True,
                                                                        radius="sm",
                                                                        p="sm",
                                                                        children=html.Div(id="obs-site-summary"),
                                                                    ),
                                                                    html.Div(
                                                                        id="obs-site-custom-editor",
                                                                        style={"display": "none"},
                                                                        children=[
                                                                            dash_table.DataTable(
                                                                                id="obs-site-custom-table",
                                                                                columns=[
                                                                                    {"name": "Horizontal length, km", "id": "length_km", "type": "numeric"},
                                                                                    {"name": "Upper-limit lh, km", "id": "lh_km", "type": "numeric"},
                                                                                    {"name": "Oblateness (< 1)", "id": "oblateness", "type": "numeric"},
                                                                                ],
                                                                                data=[],
                                                                                editable=True,
                                                                                row_deletable=True,
                                                                                style_table={"overflowX": "auto"},
                                                                                style_cell={"padding": "6px", "fontFamily": "inherit"},
                                                                            ),
                                                                            dmc.Group(
                                                                                [
                                                                                    dmc.Button("Добавить уровень", id="obs-site-add-level", variant="light", size="xs"),
                                                                                    dmc.Button("Copy automatic template", id="obs-site-copy-auto", variant="outline", size="xs"),
                                                                                ],
                                                                                gap="xs",
                                                                                mt="xs",
                                                                            ),
                                                                        ],
                                                                    ),
                                                                    html.Div(
                                                                        "Рельеф makeDHexaMesh",
                                                                        style={"fontWeight": 600},
                                                                    ),
                                                                    dmc.Checkbox(
                                                                        id="dhexa-use-topography-checkbox",
                                                                        label="Учитывать рельеф при генерации файлов моделей",
                                                                        checked=False,
                                                                        mb="sm",
                                                                    ),
                                                                    dmc.Group(
                                                                        [
                                                                            dmc.NumberInput(
                                                                                id="dhexa-topography-decimation",
                                                                                label="Прореживание сетки",
                                                                                value=1,
                                                                                min=1,
                                                                                step=1,
                                                                                allowDecimal=False,
                                                                                debounce=500,
                                                                                style={"maxWidth": "240px"},
                                                                            ),
                                                                            _help_icon(
                                                                                "Averages the relief grid in N×N node blocks before use. 1 = no decimation."
                                                                            ),
                                                                        ],
                                                                        gap=4,
                                                                        align="flex-end",
                                                                    ),
                                                                    dmc.Grid(
                                                                        [
                                                                            dmc.GridCol(
                                                                                dmc.NumberInput(
                                                                                    id="dhexa-topography-max-points",
                                                                                    label="Точек рельефа",
                                                                                    value=3,
                                                                                    min=1,
                                                                                    step=1,
                                                                                    allowDecimal=False,
                                                                                    w="100%",
                                                                                ),
                                                                                span={"base": 12, "md": 4},
                                                                            ),
                                                                            dmc.GridCol(
                                                                                dmc.NumberInput(
                                                                                    id="dhexa-topography-search-radius",
                                                                                    label="Радиус, км",
                                                                                    value=3.0,
                                                                                    min=0.000001,
                                                                                    step=0.1,
                                                                                    decimalScale=6,
                                                                                    w="100%",
                                                                                ),
                                                                                span={"base": 12, "md": 4},
                                                                            ),
                                                                            dmc.GridCol(
                                                                                dmc.NumberInput(
                                                                                    id="dhexa-topography-epsilon",
                                                                                    label="ε, км",
                                                                                    value=0.001,
                                                                                    min=0.000001,
                                                                                    step=0.001,
                                                                                    decimalScale=6,
                                                                                    w="100%",
                                                                                ),
                                                                                span={"base": 12, "md": 4},
                                                                            ),
                                                                        ],
                                                                        gutter="md",
                                                                    ),
                                                                    dmc.Button(
                                                                        "Сформировать D-Hexa mesh",
                                                                        id="dhexa-generate-button",
                                                                        variant="filled",
                                                                        disabled=True,
                                                                    ),
                                                                    html.Div(
                                                                        id="dhexa-generation-status",
                                                                        style={"marginTop": "8px"},
                                                                    ),
                                                                ],
                                                            ),
                                                        ),
                                                    ],
                                                ),
                                            ],
                                        ),
                                                    span={"base": 12, "xl": 6},
                                                ),
                                                dmc.GridCol(
                                                    dmc.Stack(
                                                        gap="sm",
                                                        children=[
                                                            dmc.Paper(
                                                                withBorder=True,
                                                                radius="sm",
                                                                p="sm",
                                                                children=[
                                                                    html.Div(
                                                                        "Настройки визуализации срезов",
                                                                        style={"fontWeight": 600},
                                                                    ),

                                                                    dmc.Chip(
                                                                        "Зум на ядро",
                                                                        id="slice-zoom-core-chip",
                                                                        checked=False,
                                                                        size="sm",
                                                                        variant="light",
                                                                    ),
                                                                ],
                                                            ),
                                                            dmc.Paper(
                                                                withBorder=True,
                                                                radius="sm",
                                                                p="sm",
                                                                children=[
                                                                    html.Div(
                                                                        "Срез Восток-Север",
                                                                        id="ws-slice-xy-title",
                                                                        style={"fontWeight": 600},
                                                                    ),
                                                                    dcc.Graph(
                                                                        id="ws-slice-xy-graph",
                                                                        figure=create_empty_mesh_slice_figure(""),
                                                                        style={
                                                                            "height": "auto",
                                                                            "aspectRatio": "1 / 1",
                                                                            "minHeight": "360px",
                                                                        },
                                                                        config={"displaylogo": False, "modeBarButtonsToRemove": ["select2d", "lasso2d"], "toImageButtonOptions": {"format": "png", "filename": "XY_slice", "scale": 6}},
                                                                    ),
                                                                ],
                                                            ),
                                                            dmc.Paper(
                                                                withBorder=True,
                                                                radius="sm",
                                                                p="sm",
                                                                children=[
                                                                    html.Div(
                                                                        "Срез Восток-Глубина",
                                                                        id="ws-slice-xz-title",
                                                                        style={"fontWeight": 600},
                                                                    ),
                                                                    dcc.Graph(
                                                                        id="ws-slice-xz-graph",
                                                                        figure=create_empty_mesh_slice_figure(""),
                                                                        style={"height": "320px"},
                                                                        config={"displaylogo": False, "modeBarButtonsToRemove": ["select2d", "lasso2d"], "toImageButtonOptions": {"format": "png", "filename": "XZ_slice", "scale": 6}},
                                                                    ),
                                                                ],
                                                            ),
                                                            dmc.Paper(
                                                                withBorder=True,
                                                                radius="sm",
                                                                p="sm",
                                                                children=[
                                                                    html.Div(
                                                                        "Срез Север-Глубина",
                                                                        id="ws-slice-yz-title",
                                                                        style={"fontWeight": 600},
                                                                    ),
                                                                    dcc.Graph(
                                                                        id="ws-slice-yz-graph",
                                                                        figure=create_empty_mesh_slice_figure(""),
                                                                        style={"height": "320px"},
                                                                        config={"displaylogo": False, "modeBarButtonsToRemove": ["select2d", "lasso2d"], "toImageButtonOptions": {"format": "png", "filename": "YZ_slice", "scale": 6}},
                                                                    ),
                                                                ],
                                                            ),
                                                            dmc.Paper(
                                                                withBorder=True,
                                                                radius="sm",
                                                                p="sm",
                                                                children=[
                                                                    html.Div(
                                                                        "\u041a\u0430\u0436\u0443\u0449\u0435\u0435\u0441\u044f \u0441\u043e\u043f\u0440\u043e\u0442\u0438\u0432\u043b\u0435\u043d\u0438\u0435",
                                                                        style={"fontWeight": 600},
                                                                    ),
                                                                    dmc.Select(
                                                                        id="ws-rho-mode-select",
                                                                        value="both",
                                                                        data=[
                                                                            {"value": "both", "label": "\u03c1xy \u0438 \u03c1yx"},
                                                                            {"value": "rho_xy", "label": "\u03c1xy"},
                                                                            {"value": "rho_yx", "label": "\u03c1yx"},
                                                                            {"value": "rho_eff", "label": "\u03c1eff"},
                                                                        ],
                                                                        allowDeselect=False,
                                                                        searchable=False,
                                                                        style={"maxWidth": "300px", "marginTop": "8px", "marginBottom": "8px"},
                                                                    ),
                                                                    dcc.Graph(
                                                                        id="ws-apparent-rho-graph",
                                                                        figure=create_empty_mesh_slice_figure("", "\u0418\u043c\u043f\u043e\u0440\u0442\u0438\u0440\u0443\u0439\u0442\u0435 .edi \u0444\u0430\u0439\u043b\u044b"),
                                                                        style={"height": "425px"},
                                                                        config={"displaylogo": False, "modeBarButtonsToRemove": ["select2d", "lasso2d"], "toImageButtonOptions": {"format": "png", "filename": "apparent_resistivity", "scale": 6}},
                                                                    ),
                                                                ],
                                                            ),
                                                        ],
                                                    ),
                                                    span={"base": 12, "xl": 6}, style={"position": "sticky", "top": "8px", "alignSelf": "flex-start", "maxHeight": "calc(100vh - 24px)", "overflowY": "auto", "overflowX": "hidden"},
                                                ),
                                            ],
                                            gutter="md",
                                            align="stretch",
                                        ),
                                    ],
                                )
                            ],
                        ),
                        dmc.TabsPanel(
                            value="pseudo-section",
                            children=[
                                dmc.Flex(
                                    [
                                        dmc.Button(
                                            "Создать псевдоразрезы",
                                            id="create-pseudo-section-button",
                                            variant="filled",
                                            size="sm",
                                            style={
                                                "width": "100%",
                                                "margin-bottom": "15px",
                                            },
                                        ),
                                        dmc.Grid(
                                            [
                                                dmc.GridCol(
                                                    [
                                                        html.Div(
                                                            id="pseudo-section-container",
                                                            style={
                                                                "width": "100%",
                                                                "min-height": "600px",
                                                                "border": (
                                                                    "1px dashed #ccc"
                                                                    if True
                                                                    else None
                                                                ),
                                                            },
                                                        ),
                                                    ],
                                                    span={"base": 12, "md": 11, "lg": 11},
                                                ),
                                                dmc.GridCol(
                                                    [
                                                        dmc.Flex(
                                                            [
                                                                dmc.Checkbox(
                                                                    id="rms-checkbox",
                                                                    label="Кобинация Rho/Ph + RMS",
                                                                    checked=False,
                                                                    color="blue",
                                                                ),
                                                                dmc.NumberInput(
                                                                    id="rho-pseudo-min",
                                                                    label="Rho min",
                                                                    step=1,
                                                                    debounce=500,
                                                                    allowDecimal=True,
                                                                    w="100%",
                                                                ),
                                                                dmc.NumberInput(
                                                                    id="rho-pseudo-max",
                                                                    label="Rho max",
                                                                    step=1,
                                                                    debounce=500,
                                                                    allowDecimal=True,
                                                                    w="100%",
                                                                ),
                                                                dmc.NumberInput(
                                                                    id="phase-pseudo-min",
                                                                    label="Phase min",
                                                                    step=1,
                                                                    debounce=500,
                                                                    allowDecimal=True,
                                                                    w="100%",
                                                                ),
                                                                dmc.NumberInput(
                                                                    id="phase-pseudo-max",
                                                                    label="Phase max",
                                                                    step=1,
                                                                    debounce=500,
                                                                    allowDecimal=True,
                                                                    w="100%",
                                                                ),
                                                                dmc.NumberInput(
                                                                    id="rho-diff-pseudo-min",
                                                                    label="Rho diff min",
                                                                    step=0.1,
                                                                    debounce=500,
                                                                    allowDecimal=True,
                                                                    w="100%",
                                                                ),
                                                                dmc.NumberInput(
                                                                    id="rho-diff-pseudo-max",
                                                                    label="Rho diff max",
                                                                    step=0.1,
                                                                    debounce=500,
                                                                    allowDecimal=True,
                                                                    w="100%",
                                                                ),
                                                                dmc.NumberInput(
                                                                    id="phase-diff-pseudo-min",
                                                                    label="Phase diff min",
                                                                    step=1,
                                                                    debounce=500,
                                                                    allowDecimal=True,
                                                                    w="100%",
                                                                ),
                                                                dmc.NumberInput(
                                                                    id="phase-diff-pseudo-max",
                                                                    label="Phase diff max",
                                                                    step=1,
                                                                    debounce=500,
                                                                    allowDecimal=True,
                                                                    w="100%",
                                                                ),
                                                                dmc.Checkbox(
                                                                    id="type-rms-checkbox",
                                                                    label="RMS как среднее арифетическое",
                                                                    checked=False,
                                                                    color="blue",
                                                                ),
                                                                dmc.NumberInput(
                                                                    id="rms-min",
                                                                    label="Rms min",
                                                                    step=0.5,
                                                                    debounce=500,
                                                                    value=0,
                                                                    allowDecimal=True,
                                                                    w="100%",
                                                                ),
                                                                dmc.NumberInput(
                                                                    id="rms-max",
                                                                    label="Rms max",
                                                                    step=0.5,
                                                                    debounce=500,
                                                                    value=5,
                                                                    allowDecimal=True,
                                                                    w="100%",
                                                                ),
                                                            ],
                                                            direction="column",
                                                            gap="md",
                                                        )
                                                    ],
                                                    span={"base": 12, "md": 1, "lg": 1},
                                                ),
                                            ],
                                            gutter="xl",
                                            align="stretch",
                                        ),
                                    ],
                                    direction="column",
                                )
                            ],
                        ),
                    ],
                )
            ]
        )
    )









