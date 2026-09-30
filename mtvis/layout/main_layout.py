from dash import dash_table, dcc, html
import dash_mantine_components as dmc
from dash_iconify import DashIconify
import dash_vtk
import numpy as np
from mtvis.color_scales import DEFAULT_SCALE, SCALE_OPTIONS, default_nodes
from mtvis.plotly_views import COLORBAR_EDITOR_CONFIG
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


# Read-only value box, same look as the info fields of the model-building tab.
_INFO_BOX_STYLE = {
    "padding": "7px 10px",
    "border": "1px solid #ced4da",
    "borderRadius": "4px",
    "background": "#f8f9fa",
    "fontSize": "13px",
    "lineHeight": "1.5",
    "color": "#374151",
}
# Graphite accent of the visualization sidebar (checked checkboxes); section icons
# are a quieter grey. Buttons and the focus ring: mtvis/assets/visualization_tab.css.
_VIS_ACCENT = "#3d4650"
_VIS_ICON = "#6b7280"
_UPLOAD_WRAPPER_STYLE = {
    "width": "100%",
    "border": "none",
    "background": "transparent",
    "padding": "0",
}
_CLIP_AXES = (("x", "X (восток)"), ("y", "Y (север)"), ("z", "Z (глубина)"))


def _vis_section(value, title, icon, children):
    """Accordion section of the visualization sidebar."""
    return dmc.AccordionItem(
        value=value,
        children=[
            dmc.AccordionControl(
                title,
                icon=DashIconify(icon=icon, width=18, color=_VIS_ICON),
            ),
            dmc.AccordionPanel(dmc.Stack(children, gap="md")),
        ],
    )


def _checkbox(component_id, option_value, label, checked=False):
    """Single Mantine checkbox that keeps the list value of dcc.Checklist."""
    return dmc.CheckboxGroup(
        id=component_id,
        value=[option_value] if checked else [],
        children=dmc.Checkbox(
            value=option_value,
            label=label,
            size="xs",
            color=_VIS_ACCENT,
            styles={"label": {"fontSize": "var(--mantine-font-size-sm)"}},
        ),
    )


def _field_caption(text):
    """Caption above a control that has no own label (matches input labels)."""
    return dmc.Text(text, size="sm", fw=500, mb=4)


def _clip_bounds_grid(block_id, caption, rows, style=None):
    """Axis rows × «от / до» inputs of the model clipping block."""
    cells = [html.Div(), dmc.Text("от", size="xs", c="dimmed"), dmc.Text("до", size="xs", c="dimmed")]
    for axis_label, inputs in rows:
        cells.append(dmc.Text(axis_label, size="sm"))
        cells.extend(inputs)
    return html.Div(
        [
            dmc.Text(caption, size="xs", c="dimmed", mb=4),
            html.Div(
                cells,
                style={
                    "display": "grid",
                    "gridTemplateColumns": "88px minmax(0, 1fr) minmax(0, 1fr)",
                    "gap": "6px 8px",
                    "alignItems": "center",
                },
            ),
        ],
        id=block_id,
        style=style or {},
    )


def _build_clip_cells_block(max_by_axis):
    """Cell-index clip bounds for rectilinear (ModEM) grids."""
    rows = [
        (
            axis_label,
            [
                dmc.NumberInput(
                    id=f"clip-{axis}-{bound}",
                    value=0,
                    min=0,
                    max=max_by_axis[axis],
                    step=1,
                    allowDecimal=False,
                    allowNegative=False,
                    w="100%",
                )
                for bound in ("start", "end")
            ],
        )
        for axis, axis_label in _CLIP_AXES
    ]
    return _clip_bounds_grid("clip-cells-block", "Номера ячеек", rows)


def _build_clip_km_block():
    """Km clip bounds for unstructured (FEMTIC) grids; hidden for ModEM."""
    rows = [
        (
            axis_label,
            [
                dmc.NumberInput(
                    id=f"clip-km-{axis}-{bound}",
                    value=None,
                    step=1,
                    decimalScale=3,
                    w="100%",
                )
                for bound in ("min", "max")
            ],
        )
        for axis, axis_label in _CLIP_AXES
    ]
    return _clip_bounds_grid(
        "clip-km-block", "Координаты, км", rows, style={"display": "none"}
    )


def _upload_button(component_id, label, extensions, accept, multiple, tone):
    return dcc.Upload(
        id=component_id,
        multiple=multiple,
        accept=accept,
        children=dmc.Button(
            [html.Span(className="vis-load-dot"), label],
            variant="default",
            fullWidth=True,
            justify="space-between",
            rightSection=html.Span(extensions, className="vis-load-ext"),
            # Colours: mtvis/assets/visualization_tab.css
            className=f"vis-load-btn vis-load-btn--{tone}",
        ),
        style=_UPLOAD_WRAPPER_STYLE,
    )


def _path_input(component_id, label, placeholder):
    return dmc.TextInput(
        id=component_id,
        label=label,
        placeholder=placeholder,
        rightSectionWidth=36,
        rightSectionPointerEvents="all",
        rightSection=dmc.ActionIcon(
            DashIconify(icon="tabler:arrow-right", width=16),
            id=f"{component_id}-btn",
            variant="default",
            className="vis-secondary-btn",
            size="md",
        ),
    )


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

    colormap_options = [dict(option) for option in SCALE_OPTIONS]

    def _axis_settings_block(block_id, children, style=None):
        return html.Div(
            dmc.Stack(
                [_field_caption(_label("axis_settings", "Настройки осей")), *children],
                gap="sm",
            ),
            id=block_id,
            style=style or {},
        )

    def _visualization_panel():
        load_section = _vis_section(
            "load",
            "Загрузка данных",
            "tabler:upload",
            [
                html.Div(
                    id="vis-upload-block",
                    children=dmc.Stack(
                        gap="xs",
                        children=[
                            _upload_button(
                                "vis-grid-upload",
                                "Модель",
                                ".rho · .ws · .vtk",
                                ".rho,.RHO,.ws,.WS,.vtk,.VTK",
                                multiple=False,
                                tone="model",
                            ),
                            _upload_button(
                                "vis-obs-dat-upload",
                                "Наблюденные данные",
                                ".dat",
                                ".dat,.DAT",
                                multiple=False,
                                tone="observed",
                            ),
                            _upload_button(
                                "vis-model-dat-upload",
                                "Модельные данные",
                                ".dat · .csv",
                                ".dat,.DAT,.csv,.CSV",
                                multiple=True,
                                tone="modelled",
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
                            _path_input(
                                "vis-grid-path",
                                "Модель",
                                "Путь к файлу .rho, .ws или .vtk",
                            ),
                            _path_input(
                                "vis-obs-dat-path",
                                "Наблюденные данные",
                                "Путь к ModEM .dat или FEMTIC observe.dat",
                            ),
                            _path_input(
                                "vis-model-dat-path",
                                "Модельные данные",
                                "Путь к ModEM .dat или FEMTIC .csv",
                            ),
                        ],
                    ),
                ),
                html.Div(
                    [
                        html.Div(
                            f"Файл модели: {loaded_grid_name}"
                            if loaded_grid_name
                            else "Файл модели: не загружен",
                            id="model-file-info",
                        ),
                        html.Div(
                            f"Ячеек: {cache_dataset.GetNumberOfCells() if cache_dataset else 0}",
                            id="model-cells-info",
                        ),
                        html.Div(
                            f"Размеры модели: {max_x + 1}×{max_y + 1}×{max_z + 1}",
                            id="model-dims-info",
                        ),
                        html.Div(
                            error_message or "",
                            id="model-error-info",
                            style={"color": "#b91c1c"},
                        ),
                    ],
                    style=_INFO_BOX_STYLE,
                ),
                # The load callback fills it with a box styled like the one above.
                html.Div(id="vis-load-status"),
                dmc.Button(
                    "Очистить все данные",
                    id="vis-clear-loaded-data",
                    fullWidth=True,
                    variant="default",
                    className="vis-load-btn vis-load-btn--neutral",
                ),
                dcc.Location(id="vis-reset-location", refresh=True),
                dmc.Group(
                    [
                        _checkbox("vis-load-method", "path", "Загрузка по пути к файлу"),
                        _help_icon(
                            "Файлы читаются напрямую с диска, без передачи через "
                            "браузер. Используйте для больших файлов (.ws, .dat), "
                            "которые не загружаются обычным способом."
                        ),
                    ],
                    gap=4,
                    align="center",
                ),
            ],
        )

        clip_section = _vis_section(
            "clip",
            "Обрезка модели",
            "tabler:crop",
            [
                _build_clip_cells_block({"x": max_x, "y": max_y, "z": max_z}),
                _build_clip_km_block(),
                dmc.Group(
                    [
                        dmc.Button(
                            "Обрезать до ядра",
                            id="clip-to-core-button",
                            variant="default",
                            className="vis-secondary-btn",
                            size="xs",
                        ),
                        dmc.Button(
                            "Сбросить",
                            id="clip-reset-button",
                            variant="default",
                            className="vis-secondary-btn",
                            size="xs",
                        ),
                    ],
                    gap="xs",
                    grow=True,
                ),
                html.Div(
                    id="clip-to-core-status",
                    style={"fontSize": "13px", "color": "#4b5563"},
                ),
                dcc.Store(id="clip-to-core-trigger"),
                dcc.Store(id="clip-km-dataset-id"),
                dmc.Divider(label="Вдоль профиля", labelPosition="left"),
                _checkbox("use-profile-cut", "enabled", "Обрезать модель вдоль профиля"),
                _checkbox("invert-profile-cut", "invert", "Отсекать противоположную сторону"),
                _checkbox("cut-profile-stations", "cut", "Скрывать пункты МТЗ на отсеченной стороне", checked=True),
                dmc.NumberInput(
                    id="profile-station-cut-tolerance",
                    label="Допуск для пунктов МТЗ, км",
                    description="Пункты ближе к линии обрезки остаются видны",
                    value=None,
                    placeholder="авто: ½ ширины коридора",
                    min=0,
                    step=0.5,
                    allowDecimal=True,
                    debounce=500,
                ),
                # Kept for callbacks; the direction now comes from the drawn profile.
                dcc.RadioItems(
                    id="profile-direction",
                    options=[
                        {"label": "Вдоль оси восток", "value": "x"},
                        {"label": "Вдоль оси север", "value": "y"},
                    ],
                    value="y",
                    style={"display": "none"},
                ),
                dmc.Text(
                    "Профиль задается на карте «Выбор профиля», под 3D-визуализацией.",
                    size="xs",
                    c="dimmed",
                ),
            ],
        )

        color_section = _vis_section(
            "color",
            "Цветовая шкала",
            "tabler:palette",
            [
                _checkbox("field-dropdown", "Cell:resistivity", "Раскрашивать по УЭС", checked=True),
                dmc.SimpleGrid(
                    cols=2,
                    spacing="xs",
                    children=[
                        dmc.NumberInput(
                            id="value-min",
                            label="Минимум, Ом·м",
                            value=np.min(clean_values),
                            decimalScale=2,
                            step=1,
                            debounce=500,
                            allowDecimal=True,
                            w="100%",
                        ),
                        dmc.NumberInput(
                            id="value-max",
                            label="Максимум, Ом·м",
                            value=np.max(clean_values),
                            decimalScale=2,
                            step=1,
                            debounce=500,
                            allowDecimal=True,
                            w="100%",
                        ),
                    ],
                ),
                dmc.Group(
                    [
                        dmc.Select(
                            id="colormap-dropdown",
                            label="Палитра",
                            data=colormap_options,
                            value=DEFAULT_SCALE,
                            searchable=True,
                            clearable=False,
                            allowDeselect=False,
                            style={"flex": "1", "minWidth": 0},
                        ),
                        # Padding centres the checkbox on the 36px select box.
                        html.Div(
                            _checkbox("invert-colormap-checkbox", "show", "Инвертировать", checked=True),
                            style={"paddingBottom": "10px"},
                        ),
                    ],
                    gap="sm",
                    align="flex-end",
                    wrap="nowrap",
                ),
                # Same node editor as in «2D срезы»: drag the lines to move palette nodes.
                html.Div(
                    [
                        _field_caption("Узлы палитры"),
                        dcc.Graph(
                            id="vis-colorbar-editor",
                            style={"height": "60px", "width": "100%"},
                            config=COLORBAR_EDITOR_CONFIG,
                        ),
                        dmc.Button(
                            "Сбросить узлы",
                            id="vis-reset-nodes",
                            variant="default",
                            className="vis-secondary-btn",
                            size="xs",
                            mt=4,
                        ),
                        dcc.Store(
                            id="vis-colorscale-stops",
                            data=default_nodes(DEFAULT_SCALE),
                        ),
                    ]
                ),
                # Hidden range holder: callbacks keep the colour range in it.
                html.Div(
                    dmc.RangeSlider(
                        id="color-range-slider",
                        value=[np.min(clean_values), np.max(clean_values)],
                        min=np.min(clean_values),
                        max=np.max(clean_values),
                    ),
                    style={"display": "none"},
                ),
                dmc.NumberInput(
                    id="high-resistivity-threshold",
                    label=_label("hide_high_resistivity_cells", "Скрывать ячейки с ρ ≥"),
                    value=300,
                    min=1,
                    step=10,
                    debounce=500,
                    leftSectionWidth=36,
                    leftSectionPointerEvents="all",
                    leftSection=_checkbox("hide-high-resistivity-cells-checkbox", "hide", None),
                    rightSectionWidth=52,
                    rightSection=dmc.Text("Ом·м", size="sm", c="dimmed"),
                    rightSectionPointerEvents="none",
                    hideControls=True,
                ),
                html.Div(
                    [
                        _checkbox("edges-checkbox", "show", "Показывать границы ячеек"),
                        dmc.ColorInput(
                            id="edge-color",
                            value="#111827",
                            format="hex",
                            withPicker=True,
                            w=120,
                        ),
                    ],
                    style={
                        "display": "flex",
                        "alignItems": "center",
                        "justifyContent": "space-between",
                        "gap": "8px",
                    },
                ),
            ],
        )

        scene_section = _vis_section(
            "scene",
            "Сцена",
            "tabler:box",
            [
                _checkbox("lighting-enabled-checkbox", "enabled", "Включить освещение"),
                dmc.SimpleGrid(
                    cols=2,
                    spacing="xs",
                    children=[
                        dmc.NumberInput(
                            id="lighting-ambient",
                            label="Фоновое",
                            value=0.35,
                            min=0.0,
                            max=1.0,
                            step=0.05,
                            debounce=500,
                        ),
                        dmc.NumberInput(
                            id="lighting-diffuse",
                            label="Диффузное",
                            value=0.75,
                            min=0.0,
                            max=1.0,
                            step=0.05,
                            debounce=500,
                        ),
                    ],
                ),
                _checkbox("vtk-hidpi-checkbox", "enabled", _label("vtk_hidpi", "Высокое разрешение (HiDPI)"), checked=True),
                dmc.Divider(label="Оси", labelPosition="left"),
                dmc.Select(
                    id="vtk-axes-mode",
                    label=_label("axes_mode", "Режим отображения осей"),
                    data=[
                        {"label": _label("axes_mode_legacy", "Фиксированные"), "value": "legacy"},
                        {"label": _label("axes_mode_facing", "Адаптивные"), "value": "facing"},
                        {"label": _label("axes_mode_native", "VTK"), "value": "native"},
                        {"label": _label("axes_mode_off", "Не показывать"), "value": "off"},
                    ],
                    value="facing",
                    clearable=False,
                    allowDeselect=False,
                ),
                _axis_settings_block(
                    "vtk-legacy-axis-settings",
                    [
                        dmc.SimpleGrid(
                            cols=2,
                            spacing="xs",
                            children=[
                                dmc.NumberInput(
                                    id=component_id,
                                    label=_label(label_key, fallback),
                                    value=None,
                                    min=0.1,
                                    step=step,
                                    debounce=500,
                                )
                                for component_id, label_key, fallback, step in (
                                    ("vtk-axis-label-scale", "axis_label_size", "Размер подписей осей, км", 0.1),
                                    ("vtk-axis-number-scale", "tick_label_size", "Размер подписей делений, км", 0.1),
                                    ("vtk-axis-tick-length", "tick_length", "Длина делений, км", 0.5),
                                    ("vtk-axis-label-offset", "axis_label_offset", "Отступ подписей осей", 0.5),
                                )
                            ],
                        ),
                        dmc.SimpleGrid(
                            cols=3,
                            spacing="xs",
                            children=[
                                dmc.NumberInput(
                                    id=f"vtk-axis-{axis_name}-tick-step",
                                    label=_label(f"{axis_name}_tick_step", f"Шаг по {axis_name.upper()}, км"),
                                    value=None,
                                    min=0.001,
                                    step=1,
                                    debounce=500,
                                )
                                for axis_name in ("x", "y", "z")
                            ],
                        ),
                    ],
                    style={"display": "none"},
                ),
                _axis_settings_block(
                    "vtk-native-axis-settings",
                    [
                        dmc.SimpleGrid(
                            cols=2,
                            spacing="xs",
                            children=[
                                dmc.NumberInput(
                                    id=component_id,
                                    label=_label(label_key, fallback),
                                    value=11,
                                    min=6,
                                    max=72,
                                    step=1,
                                    debounce=500,
                                )
                                for component_id, label_key, fallback in (
                                    ("vtk-native-axis-title-size", "native_axis_title_size", "Подписи осей, px"),
                                    ("vtk-native-axis-tick-size", "native_axis_tick_size", "Подписи делений, px"),
                                )
                            ],
                        ),
                        _checkbox("vtk-native-axis-grid", "show", _label("axis_grid", "Координатная сетка"), checked=True),
                    ],
                    style={"display": "none"},
                ),
                _axis_settings_block(
                    "vtk-facing-axis-settings",
                    [
                        html.Div(
                            [
                                _field_caption(_label("facing_view_corner", "Начальный вид сверху, с угла")),
                                dmc.SegmentedControl(
                                    id="vtk-facing-view-corner",
                                    data=[
                                        {"label": _label(f"view_corner_{corner}", fallback), "value": corner}
                                        for corner, fallback in (
                                            ("south_west", "ЮЗ"),
                                            ("south_east", "ЮВ"),
                                            ("north_east", "СВ"),
                                            ("north_west", "СЗ"),
                                        )
                                    ],
                                    value="south_west",
                                    fullWidth=True,
                                ),
                            ]
                        ),
                        dmc.Text(
                            _label("facing_axis_sizes_hint", "Размеры — в % от диагонали модели"),
                            size="xs",
                            c="dimmed",
                        ),
                        dmc.SimpleGrid(
                            cols=2,
                            spacing="xs",
                            children=[
                                dmc.NumberInput(
                                    id=component_id,
                                    label=_label(label_key, fallback),
                                    value=FACING_AXES_DEFAULT_PERCENTS[style_key],
                                    min=0.1,
                                    max=20,
                                    step=0.1,
                                    decimalScale=2,
                                    debounce=500,
                                )
                                for component_id, style_key, label_key, fallback in (
                                    ("vtk-facing-axis-title-size", "label_size_pct", "facing_axis_title_size", "Подписи осей, %"),
                                    ("vtk-facing-axis-number-size", "number_size_pct", "facing_axis_number_size", "Подписи делений, %"),
                                    ("vtk-facing-axis-tick-length", "tick_length_pct", "facing_axis_tick_length", "Длина делений, %"),
                                    ("vtk-facing-axis-gap", "gap_pct", "facing_axis_gap", "Отступ подписей, %"),
                                )
                            ],
                        ),
                        dmc.SimpleGrid(
                            cols=3,
                            spacing="xs",
                            children=[
                                dmc.NumberInput(
                                    id=f"vtk-facing-axis-{axis_name}-step",
                                    label=_label(f"{axis_name}_tick_step", f"Шаг по {axis_name.upper()}, км"),
                                    value=None,
                                    placeholder=_label("auto_value", "авто"),
                                    min=0.001,
                                    debounce=500,
                                )
                                for axis_name in ("x", "y", "z")
                            ],
                        ),
                        _checkbox("vtk-facing-axis-grid", "show", _label("axis_grid", "Координатная сетка"), checked=True),
                        _checkbox("vtk-facing-axis-front-edges", "show", _label("axis_front_edges", "Передние ребра рамки"), checked=True),
                    ],
                ),
                html.Div(
                    [
                        _field_caption(_label("axes_line_tone", "Цвет линий осей и сетки")),
                        dmc.SegmentedControl(
                            id="vtk-axes-line-tone",
                            data=[
                                {"label": _label("axes_line_tone_light", "Светлые"), "value": "light"},
                                {"label": _label("axes_line_tone_dark", "Темные"), "value": "dark"},
                            ],
                            value="dark",
                            fullWidth=True,
                        ),
                    ]
                ),
            ],
        )

        stations_section = _vis_section(
            "stations",
            "Пункты МТЗ",
            "tabler:map-pin",
            [
                _checkbox("show-stations", "show", "Показывать пункты МТЗ", checked=True),
                dmc.SimpleGrid(
                    cols=2,
                    spacing="xs",
                    children=[
                        dmc.Select(
                            id="station-marker-shape",
                            label="Форма маркера",
                            value="pyramid",
                            clearable=False,
                            allowDeselect=False,
                            data=[
                                {"value": "sphere", "label": "Сфера"},
                                {"value": "cube", "label": "Куб"},
                                {"value": "cone", "label": "Конус"},
                                {"value": "pyramid", "label": "Пирамида"},
                            ],
                        ),
                        dmc.ColorInput(
                            id="station-marker-color",
                            label="Цвет маркера",
                            value="#4b5563",
                            format="hex",
                            withPicker=True,
                        ),
                    ],
                ),
                dmc.NumberInput(
                    id="station-marker-size-percent",
                    label="Размер маркера, %",
                    description="От диагонали отображаемой модели",
                    value=0.6,
                    min=0.05,
                    max=5.0,
                    step=0.05,
                    allowDecimal=True,
                    debounce=300,
                ),
                html.Div(
                    profile_station_info_text,
                    id="profile-stations-info",
                    style=_INFO_BOX_STYLE,
                ),
            ],
        )

        export_section = _vis_section(
            "export",
            "Экспорт",
            "tabler:download",
            [
                dmc.SimpleGrid(
                    cols=2,
                    spacing="xs",
                    children=[
                        dmc.Button(
                            "Модель (.vtk)",
                            id="download-model-vtk-button",
                            variant="default",
                            className="vis-secondary-btn",
                            size="xs",
                            fullWidth=True,
                            disabled=True,
                            leftSection=DashIconify(icon="tabler:download", width=16),
                        ),
                        dmc.Button(
                            "Пункты (.vtk)",
                            id="download-sites-vtk-button",
                            variant="default",
                            className="vis-secondary-btn",
                            size="xs",
                            fullWidth=True,
                            disabled=True,
                            leftSection=DashIconify(icon="tabler:map-pin-down", width=16),
                        ),
                    ],
                ),
                dcc.Download(id="download-model-vtk"),
                dcc.Download(id="download-sites-vtk"),
            ],
        )

        extra_section = _vis_section(
            "extra",
            "Дополнительно",
            "tabler:adjustments-horizontal",
            [
                html.Div(
                    [
                        _field_caption("Направление оси X в файлах"),
                        dmc.SegmentedControl(
                            id="vis-file-axis-order",
                            value="north_east",
                            data=[
                                {"label": "X — север", "value": "north_east"},
                                {"label": "X — восток", "value": "east_north"},
                            ],
                            fullWidth=True,
                        ),
                        dmc.Text(
                            "Учитывается при следующей загрузке файлов.",
                            size="xs",
                            c="dimmed",
                            mt=4,
                        ),
                    ]
                ),
                _checkbox("hide-air-cells-checkbox", "hide", "Скрыть ячейки воздуха", checked=True),
            ],
        )

        sidebar = html.Div(
            dmc.Accordion(
                className="vis-sidebar",
                multiple=True,
                variant="separated",
                radius="md",
                styles={
                    "item": {
                        "backgroundColor": "#ffffff",
                        "border": "1px solid #d5dbe1",
                        "boxShadow": "0 1px 2px rgba(16, 24, 40, 0.05)",
                    },
                    "control": {"paddingLeft": "16px", "paddingRight": "16px"},
                    "content": {"padding": "4px 16px 18px"},
                },
                value=["load", "clip", "color", "scene", "stations", "export", "extra"],
                children=[
                    load_section,
                    clip_section,
                    color_section,
                    scene_section,
                    stations_section,
                    export_section,
                    extra_section,
                ],
            ),
            style={
                "width": "380px",
                "minWidth": "380px",
                "height": "100%",
                "padding": "12px",
                "overflowY": "auto",
                "backgroundColor": "#f8f9fa",
                "borderRight": "1px solid #e5e7eb",
                "boxSizing": "border-box",
            },
        )

        profile_selection = dmc.Paper(
            withBorder=True,
            radius="md",
            p="md",
            children=[
                dmc.Text("Выбор профиля", fw=600, mb=4),
                dmc.Text(
                    "Постройте профиль на карте: последовательно щелкайте по пунктам "
                    "МТЗ — каждый щелчок добавляет вершину ломаной, — или нарисуйте "
                    "линию вручную инструментом «Draw open path» на панели над картой. "
                    "Пункты МТЗ, попадающие в коридор заданной ширины, проецируются "
                    "на профиль. Профиль используется во вкладках «2D срезы» и "
                    "«Псевдоразрезы», а также для обрезки 3D-модели.",
                    size="xs",
                    c="dimmed",
                    mb="xs",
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
                            w=200,
                        ),
                        dmc.Button(
                            "Удалить последнюю вершину",
                            id="profile-selection-undo-button",
                            variant="default",
                            className="vis-secondary-btn",
                            leftSection=DashIconify(icon="tabler:arrow-back-up", width=16),
                        ),
                        dmc.Button(
                            "Очистить профиль",
                            id="profile-selection-clear-button",
                            variant="default",
                            className="vis-secondary-btn",
                            leftSection=DashIconify(icon="tabler:trash", width=16),
                        ),
                    ],
                    gap="xs",
                    align="flex-end",
                ),
                html.Div(
                    id="profile-selection-status",
                    style={"marginTop": "8px", "fontSize": "13px", "color": "#374151"},
                ),
            ],
        )

        view_area = html.Div(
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
                            style={"flex": "1", "minWidth": "0"},
                        ),
                        # The colour bar image keeps its own size (see
                        # create_matplotlib_colorbar), so its text matches the scene.
                        html.Div(
                            id="vtk-colorbar-container",
                            style={
                                "flex": "0 0 auto",
                                "height": "70vh",
                                "display": "flex",
                                "alignItems": "center",
                            },
                        ),
                    ],
                    style={"display": "flex", "gap": "12px", "marginBottom": "8px"},
                ),
                dmc.Group(
                    [
                        dmc.Button(
                            "Сохранить PNG",
                            id="vtk-png-export-button",
                            variant="default",
                            className="vis-secondary-btn",
                            size="xs",
                            leftSection=DashIconify(icon="tabler:photo-down", width=16),
                        ),
                        dmc.Text("Разрешение", size="sm", c="dimmed"),
                        dmc.SegmentedControl(
                            id="vtk-png-export-scale",
                            data=[{"label": f"×{factor}", "value": str(factor)} for factor in (1, 2, 3, 4)],
                            value="3",
                            size="xs",
                        ),
                        _checkbox("vtk-png-export-trim", "trim", "Обрезать белые поля", checked=True),
                        dmc.Text(id="vtk-png-export-status", size="sm", c="dimmed"),
                    ],
                    gap="sm",
                    align="center",
                    mb=8,
                ),
                html.Div(id="vtk-status-message", style={"marginBottom": "12px"}),
                profile_selection,
            ],
            style={
                "flex": "1",
                "minWidth": "0",
                "height": "100%",
                "overflowY": "auto",
                "padding": "12px",
                "boxSizing": "border-box",
            },
        )

        return dmc.TabsPanel(
            value="visualization",
            children=html.Div(
                [sidebar, view_area],
                style={
                    "display": "flex",
                    # Full window height minus the main tab bar.
                    "height": "calc(100vh - 42px)",
                    "overflow": "hidden",
                },
            ),
        )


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
                        _visualization_panel(),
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









