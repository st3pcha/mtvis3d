from dash import dash_table, dcc, html
import dash_mantine_components as dmc
from dash_iconify import DashIconify
import dash_vtk
import numpy as np
from mtvis.app_runtime import (
    REMOVE_DATA_ALWAYS,
    REMOVE_DATA_IF_OTHER_SIZE,
    REMOVE_DATA_NEVER,
)
from mtvis.callbacks.settings_reset_callbacks import RESET_ALL, RESET_LIMITS, RESET_NOTHING
from mtvis.color_scales import DEFAULT_SCALE, SCALE_OPTIONS, default_nodes
from mtvis.plotly_views import COLORBAR_EDITOR_CONFIG, PLOTLY_RU_DICTIONARY
from mtvis.error_policy import ERROR_COMPONENTS
from mtvis.i18n import message, message_text, translate
from mtvis.visualization_i18n import bound_text
from mtvis.loaded_file_set import build_file_set_panel
from mtvis.vtk_render import FACING_AXES_DEFAULT_PERCENTS


BUILDER_GRAPH_IDS = (
    "model-building-graph", "ws-slice-xy-graph", "ws-slice-xz-graph",
    "ws-slice-yz-graph", "ws-apparent-rho-graph",
)


DHEXA_TABLE_COLUMNS = {
    "dhexa-manual-cuboids-table": (("a_km", "a"), ("b_km", "b"), ("c_km", "c"), ("lh_km", "lh")),
    "obs-site-custom-table": (("length_km", "length"), ("lh_km", "lh"), ("oblateness", "oblateness_bound")),
}


def dhexa_table_columns(table_id: str, locale: str) -> list[dict[str, str]]:
    return [
        {"id": column, "name": translate(f"dhexa.{key}", locale), "type": "numeric"}
        for column, key in DHEXA_TABLE_COLUMNS[table_id]
    ]


def _builder_graph_config(filename):
    return {
        "displaylogo": False,
        "modeBarButtonsToRemove": ["select2d", "lasso2d"],
        "toImageButtonOptions": {"format": "png", "filename": filename, "scale": 6},
        "locale": "ru",
        "locales": {"ru": {"dictionary": PLOTLY_RU_DICTIONARY}},
    }


def _help_icon(help_text, component_id=None):
    """Info icon with a styled hover tooltip."""
    return dmc.Tooltip(
        **({"id": component_id} if component_id else {}),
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
# Reset in the tab row: one click clears the data and reloads the page.
APP_RESET_LABEL = "Сбросить данные и настройки"
_VIS_ICON = "#6b7280"
_UPLOAD_WRAPPER_STYLE = {
    "width": "100%",
    "border": "none",
    "background": "transparent",
    "padding": "0",
}
_CLIP_AXES = (("x", "Y (З–В)"), ("y", "X (Ю–С)"), ("z", "Z (глубина)"))
VIS_PALETTE_LABELS = (
    ("Rainbow Desaturated", "vis.palette.rainbow_desaturated"),
    ("jet", "vis.palette.jet"),
    ("Cool to Warm (Extended)", "vis.palette.cool_to_warm"),
    ("BuRd", "vis.palette.burd"),
    ("nic_Edge", "vis.palette.nic_edge"),
    ("Rainbow Blended Grey", "vis.palette.rainbow_grey"),
    ("erdc_rainbow_bright", "vis.palette.rainbow_bright"),
    ("erdc_rainbow_dark", "vis.palette.rainbow_dark"),
    ("Spectral_lowBlue", "vis.palette.spectral_low_blue"),
    ("Rainbow", "vis.palette.rainbow"),
    ("Blue-White-Red", "vis.palette.blue_white_red"),
    ("haxby", "vis.palette.haxby"),
    ("BgR", "vis.palette.bgr"),
    ("logS", "vis.palette.logs"),
    ("Sediments", "vis.palette.sediments"),
    ("Sediments_2", "vis.palette.sediments_2"),
    ("Sediments_3", "vis.palette.sediments_3"),
    ("Sediments_4", "vis.palette.sediments_4"),
)


def _vis_section(value, title, icon, children):
    """Accordion section of the visualization sidebar."""
    return dmc.AccordionItem(
        value=value,
        children=[
            dmc.AccordionControl(
                title,
                id=f"vis-section-{value}-title",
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
            **({"id": f"{component_id}-label"} if isinstance(label, str) else {}),
            value=option_value,
            label=label,
            size="xs",
            color=_VIS_ACCENT,
            styles={"label": {"fontSize": "var(--mantine-font-size-sm)"}},
        ),
    )


def _field_caption(text, component_id=None):
    """Caption above a control that has no own label (matches input labels)."""
    return dmc.Text(text, size="sm", fw=500, mb=4,
                    **({"id": component_id} if component_id else {}))


def _blocks_reset_note(component_id):
    """Adding or removing a layer/padding block rewrites all blocks of the editor."""
    return dmc.Text(translate("regular.blocks_reset_warning", "ru"), id=component_id,
                    size="xs", c="dimmed", mt=6)


def _clip_bounds_grid(block_id, caption, rows, style=None, *, from_text="от", to_text="до", text_ids=False):
    """Axis rows × «от / до» inputs of the model clipping block."""
    cells = [html.Div(), *[
        dmc.Text(text, size="xs", c="dimmed",
                 **({"id": f"{block_id}-{bound}"} if text_ids else {}))
        for bound, text in (("from", from_text), ("to", to_text))
    ]]
    for index, (axis_label, inputs) in enumerate(rows):
        cells.append(dmc.Text(axis_label, size="sm",
                              **({"id": f"{block_id}-axis-{index}"} if text_ids else {})))
        cells.extend(inputs)
    return html.Div(
        [
            dmc.Text(caption, size="xs", c="dimmed", mb=4,
                     **({"id": f"{block_id}-caption"} if text_ids else {})),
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


RHO_INTERVAL_COUNT = 5


def _rho_interval_row_style(visible):
    """Grid row «☐ от – до» of the 3D resistivity intervals."""
    return {
        "display": "grid" if visible else "none",
        "gridTemplateColumns": "24px minmax(0, 1fr) 10px minmax(0, 1fr)",
        "gap": "6px",
        "alignItems": "center",
        "marginBottom": "6px",
    }


def _rho_interval_input(component_id, placeholder):
    return dmc.NumberInput(
        id=component_id,
        value=None,
        placeholder=placeholder,
        min=0,
        allowNegative=False,
        allowDecimal=True,
        hideControls=True,
        debounce=500,
        w="100%",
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
    return _clip_bounds_grid("clip-cells-block", "Число отсекаемых ячеек", rows, text_ids=True)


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
        "clip-km-block", "Координаты, км", rows, style={"display": "none"}, text_ids=True
    )


_UPLOAD_ICONS = {
    "model": "lucide:box",
    "observed": "lucide:chart-scatter",
    "modelled": "lucide:chart-line",
}


def _upload_button(component_id, label, extensions, accept, multiple, tone, compact=False):
    return dcc.Upload(
        id=component_id,
        multiple=multiple,
        accept=accept,
        children=dmc.Button(
            label,
            id=f"{component_id}-button",
            leftSection=DashIconify(
                icon="lucide:tags" if compact else _UPLOAD_ICONS[tone],
                width=16, className="vis-load-icon"
            ),
            rightSection=html.Span(
                [html.Span(ext.strip()) for ext in extensions.split("·")],
                className="vis-load-formats",
            ),
            variant="default",
            fullWidth=True,
            justify="space-between",
            # Colours: mtvis/assets/visualization_tab.css
            className=f"vis-load-btn vis-load-btn--{tone}" + (" vis-load-btn--compact" if compact else ""),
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
    create_empty_edi_map_figure,
    make_padding_block_editor_rows,
    create_empty_mesh_slice_figure,
    labels=None,
    pseudo_section_tab_layout=None,
    nrms_tab_layout=None,
    observed_curves_tab_layout=None,
    convergence_tab_layout=None,
):
    labels = labels or {}

    def _label(key, fallback):
        return labels.get(key, fallback)

    def _origin_controls(branch):
        return dmc.AccordionItem(
            value="origin",
            children=[
                dmc.AccordionControl(
                    translate("builder.origin", "ru"), id=f"{branch}-origin-title",
                    icon=DashIconify(icon="tabler:map-pin", width=20),
                    styles={"control": {"backgroundColor": "#E7F3ED"}},
                ),
                dmc.AccordionPanel(dmc.Grid([
                    *[
                        dmc.GridCol(dmc.NumberInput(
                            id=f"{branch}-origin-{axis}",
                            label=translate(f"builder.origin_{axis}", "ru"),
                            value=0, step=100, allowDecimal=True, w="100%",
                        ), span={"base": 12, "md": 4})
                        for axis in ("easting", "northing")
                    ],
                    *[
                        dmc.GridCol(html.Div([
                            html.Div(translate(f"builder.origin_{axis}", "ru"), id=f"{branch}-origin-{axis}-caption", style={"fontSize": "0.85rem", "marginBottom": "4px"}),
                            html.Div(id=f"{branch}-origin-{axis}-info", style={
                                "height": "36px", "padding": "7px 10px",
                                "border": "1px solid #ced4da", "borderRadius": "4px",
                                "background": "#f8f9fa",
                            }),
                        ]), span={"base": 12, "md": 2})
                        for axis in ("lat", "lon")
                    ],
                ], gutter="md")),
            ],
        )

    def _dhexa_physical_controls():
        return dmc.AccordionItem(
            value="start",
            children=[
                dmc.AccordionControl(
                    translate("dhexa.starting_model", "ru"), id='dhexa-starting-model-title',
                    icon=DashIconify(icon="tabler:cube", width=20),
                    styles={"control": {"backgroundColor": "#F8ECE8"}},
                ),
                dmc.AccordionPanel(dmc.Grid([
                    dmc.GridCol(dmc.NumberInput(
                        id="dhexa-initial-resistivity",
                        label=translate("builder.halfspace_rho", "ru"),
                        value=100, min=0.01, step=10,
                        allowDecimal=True, w="100%",
                    ), span={"base": 12, "md": 6}),
                    dmc.GridCol(dmc.Select(
                        id="dhexa-depth-factor",
                        label=translate("builder.depth_factor", "ru"),
                        value="4", clearable=False,
                        data=[{"value": str(n), "label": str(n)} for n in (3, 4, 5, 6)],
                        w="100%",
                    ), span={"base": 12, "md": 6}),
                ], gutter="md")),
            ],
        )

    def _data_configuration_panel(id_prefix):
        return dmc.AccordionItem(
            value="dat",
            children=[
                dmc.AccordionControl(
                    translate(f"builder.{id_prefix}_observations", "ru"), id=f"{id_prefix}-observations-title",
                    icon=DashIconify(icon="tabler:file-description", width=20),
                    styles={"control": {"backgroundColor": "#F9F0E5"}},
                ),
                dmc.AccordionPanel(children=[
                    dmc.Grid(
                        [
                            dmc.GridCol(
                                dmc.Select(
                                    id=f"{id_prefix}-impedance-mode",
                                    label=translate("builder.impedance_block", "ru"),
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
                                            "label": translate("builder.impedance_none", "ru"),
                                        },
                                    ],
                                    w="100%",
                                ),
                                span={"base": 12, "md": 5},
                            ),
                            dmc.GridCol(
                                dmc.Checkbox(
                                    id=f"{id_prefix}-include-tipper",
                                    label=translate("builder.include_tipper", "ru"),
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
                                        label=translate("regular.include_magnetic", "ru"),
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
                                    label=translate("builder.impedance_floor", "ru"),
                                    description=translate("builder.impedance_error_unit", "ru"),
                                    inputWrapperOrder=["label", "input", "description", "error"],
                                    value=5,
                                    min=0.1,
                                    clampBehavior="none",
                                    step=1,
                                    allowDecimal=True,
                                    decimalScale=2,
                                    w="100%",
                                ),
                                span=6,
                            ),
                            dmc.GridCol(
                                dmc.NumberInput(
                                    id=f"{id_prefix}-tipper-error-value",
                                    label=translate("builder.tipper_floor", "ru"),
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
                                    label=translate(f"builder.{kind}_error_ceil", "ru"),
                                    clampBehavior="none", allowDecimal=True, w="100%", **options,
                                ), span=6)
                                for kind, options in (
                                    ("impedance", dict(
                                        description=translate("builder.impedance_error_unit", "ru"),
                                        inputWrapperOrder=["label", "input", "description", "error"],
                                        value=100, min=0.1, step=1, decimalScale=2,
                                    )),
                                    ("tipper", dict(value=None, min=0.001, step=0.01, decimalScale=4)),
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
                                label=translate("builder.use_error_floor", "ru"),
                                checked=True,
                                color="blue",
                            ),
                            dmc.Checkbox(
                                id=f"{id_prefix}-use-error-ceil",
                                label=translate("builder.use_error_ceil", "ru"),
                                checked=False,
                                color="blue",
                            ),
                        ],
                        gap="xl",
                        mt="sm",
                    ),
                    dmc.Text(
                        translate("builder.dat_errors_note", "ru"),
                        id=f"{id_prefix}-dat-errors-note",
                        size="xs",
                        c="dimmed",
                        mt="xs",
                        style={"display": "none"},
                    ),
                    html.Details(
                        id=f"{id_prefix}-component-error-section",
                        open=False,
                        children=[
                            html.Summary(translate("builder.error_by_component", "ru"), id=f"{id_prefix}-error-by-component-title"),
                            dmc.Grid([
                                *[
                                    dmc.GridCol(dmc.Text(translate(f"builder.error_col_{column}", "ru"), id=f"{id_prefix}-error-column-{column}", size="sm"), span=4)
                                    for column in ("component", "floor", "ceil")
                                ],
                                *[
                                    item
                                    for component in ERROR_COMPONENTS
                                    for item in (
                                        dmc.GridCol(dmc.Text(
                                            component.upper() + (", %" if component[0] == "z" else ""),
                                            id=f"{id_prefix}-error-row-{component}", size="sm",
                                        ), span=4),
                                        *[
                                            dmc.GridCol(dmc.NumberInput(
                                                id=f"{id_prefix}-{component}-error-{bound}-value",
                                                value=None, placeholder=translate("builder.general_error", "ru"),
                                                clampBehavior="none", allowDecimal=True, w="100%",
                                                **(dict(min=0.1, step=1, decimalScale=2) if component[0] == "z"
                                                   else dict(min=0.001, step=0.01, decimalScale=4)),
                                                **{"aria-labelledby": (
                                                    f"{id_prefix}-error-row-{component} {id_prefix}-error-column-{bound}"
                                                )},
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
                                    label=translate("builder.period_min", "ru"),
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
                                    label=translate("builder.period_max", "ru"),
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
                                    label=translate("builder.periods_per_decade", "ru"),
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
                                            translate("builder.period_total", "ru"), id=f"{id_prefix}-period-total-caption",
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
                dmc.AccordionControl(
                    translate("regular.vertical", "ru"),
                    id=f"{id_prefix}-vertical-title",
                    icon=DashIconify(icon="tabler:stack-2", width=20),
                    styles={"control": {"backgroundColor": "#ECECF7"}},
                ),
                dmc.AccordionPanel(
                    dmc.Grid(
                        [
                            dmc.GridCol(
                                html.Div(
                                    [
                                        html.Div(
                                            translate("regular.vertical_total", "ru"),
                                            id=f"{id_prefix}-vertical-total-caption",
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
                                    label=translate("regular.vertical_first", "ru"),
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
                                    label=translate("regular.vertical_factor", "ru"),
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
                                            translate("regular.add_block", "ru"),
                                            id=f"{id_prefix}-vertical-blocks-add",
                                            variant="light",
                                            size="xs",
                                        ),
                                        dmc.Button(
                                            translate("regular.remove_block", "ru"),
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
                            dmc.GridCol(_blocks_reset_note(f"{id_prefix}-vertical-blocks-note"), span=12, pt=0),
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
                                            translate("regular.mesh_depth", "ru"),
                                            id=f"{id_prefix}-vertical-depth-caption",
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

    palette_keys = dict(VIS_PALETTE_LABELS)
    colormap_options = [{**option, "label": _label(palette_keys[option["value"]], option["label"])}
                        for option in SCALE_OPTIONS]

    def _axis_settings_block(block_id, children, style=None):
        return html.Div(
            dmc.Stack(
                [_field_caption(_label("axis_settings", "Настройки осей"), f"{block_id}-caption"), *children],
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
                    _upload_button(
                        "vis-station-names-upload", "Имена пунктов МТЗ", ".csv", ".csv,.CSV",
                        multiple=False, tone="observed", compact=True,
                    ),
                    id="vis-station-names-block",
                    style={"display": "none"},
                ),
                dcc.Store(id="station-labels-version", data=0),
                dcc.Store(id="observed-curves-station-identities", data={}),
                # Loaded files and red warnings; refilled by the load callback.
                html.Div(
                    build_file_set_panel(None),
                    id="vis-file-set-panel",
                    style=_INFO_BOX_STYLE,
                ),
                # Load errors and notes; the load callback fills it with a box styled like the one above.
                html.Div(id="vis-load-status"),
                dcc.Store(id="settings-reset-request"),
                dmc.Button(
                    "Очистить данные",
                    id="vis-clear-loaded-data",
                    fullWidth=True,
                    variant="default",
                    className="vis-load-btn vis-load-btn--neutral",
                ),
                dcc.Location(id="vis-reset-location", refresh=True),
                # Loaded-data counters; dependent views listen to this, not to status text.
                dcc.Store(
                    id="loaded-data-version",
                    data={"generation": 0, "grid": 0, "obs": 0, "mod": 0},
                ),
                # Changes only for a model of another size: grid-dependent settings follow it.
                dcc.Store(id="loaded-grid-size-version", data=0),
                dmc.Group(
                    [
                        _checkbox("vis-load-method", "path", "Загрузка по пути к файлу"),
                        _help_icon(
                            "Файлы читаются напрямую с диска, без передачи через "
                            "браузер. Используйте для больших файлов (.ws, .dat), "
                            "которые не загружаются обычным способом.",
                            "vis-load-method-help",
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
                dmc.Divider(label="Вдоль профиля", id="vis-profile-cut-title", labelPosition="left"),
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
                    id="vis-profile-cut-help",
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
                            value=None,
                            placeholder="авто",
                            decimalScale=2,
                            step=1,
                            debounce=500,
                            allowDecimal=True,
                            w="100%",
                        ),
                        dmc.NumberInput(
                            id="value-max",
                            label="Максимум, Ом·м",
                            value=None,
                            placeholder="авто",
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
                        _field_caption("Узлы палитры", "vis-palette-nodes-caption"),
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
                # Hidden range holder: the effective 3D range (typed bounds, empty =
                # the current model's auto range from color-auto-range).
                html.Div(
                    dmc.RangeSlider(
                        id="color-range-slider",
                        value=[np.min(clean_values), np.max(clean_values)],
                        min=np.min(clean_values),
                        max=np.max(clean_values),
                    ),
                    style={"display": "none"},
                ),
                dcc.Store(id="color-auto-range"),
                # A ticked last row reveals the next one (see update_resistivity_intervals).
                html.Div(
                    [
                        _field_caption(_label("resistivity_intervals", "Показывать только ячейки с ρ, Ом·м"),
                                       "vis-resistivity-intervals-caption"),
                        *[
                            html.Div(
                                [
                                    _checkbox(f"rho-interval-{index}-enabled", "show", None),
                                    _rho_interval_input(f"rho-interval-{index}-min", "от −∞"),
                                    dmc.Text("–", size="sm", c="dimmed"),
                                    _rho_interval_input(f"rho-interval-{index}-max", "до +∞"),
                                ],
                                id=f"rho-interval-{index}-row",
                                style=_rho_interval_row_style(index == 0),
                            )
                            for index in range(RHO_INTERVAL_COUNT)
                        ],
                        dcc.Store(id="rho-intervals-store", data=[]),
                    ]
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
                dmc.Divider(label="Оси", id="vis-axes-title", labelPosition="left"),
                dmc.Select(
                    id="vtk-axes-mode",
                    label=_label("axes_mode", "Режим отображения осей"),
                    data=[
                        {"label": _label("axes_mode_legacy", "Фиксированные"), "value": "legacy"},
                        {"label": _label("axes_mode_facing", "Адаптивные"), "value": "facing"},
                        {"label": _label("axes_mode_native", "VTK"), "value": "native"},
                        {"label": _label("axes_mode_off", "Не показывать"), "value": "off"},
                    ],
                    value="native",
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
                ),
                _axis_settings_block(
                    "vtk-facing-axis-settings",
                    [
                        html.Div(
                            [
                                _field_caption(_label("facing_view_corner", "Начальный вид сверху, с угла"),
                                               "vis-facing-view-corner-caption"),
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
                            id="vis-facing-axis-sizes-hint",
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
                    style={"display": "none"},
                ),
                html.Div(
                    [
                        _field_caption(_label("axes_line_tone", "Цвет линий осей и сетки"),
                                       "vis-axes-line-tone-caption"),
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
                # Load options: always start from the defaults, never reset by settings resets.
                # All choices stay visible (no pop-up lists): one click selects.
                html.Div(
                    [
                        _field_caption("При загрузке модели удалять наблюденные и модельные данные",
                                       "vis-load-remove-data-caption"),
                        dmc.RadioGroup(
                            dmc.Stack(
                                [
                                    dmc.Radio(
                                        id=f"vis-load-remove-data-{value}-label",
                                        value=value,
                                        label=label,
                                        size="xs",
                                        color=_VIS_ACCENT,
                                        styles={"label": {"fontSize": "var(--mantine-font-size-sm)"}},
                                    )
                                    for value, label in (
                                        (REMOVE_DATA_NEVER, "Не удалять"),
                                        (REMOVE_DATA_IF_OTHER_SIZE, "Если модель другого размера"),
                                        (REMOVE_DATA_ALWAYS, "Всегда"),
                                    )
                                ],
                                gap=6,
                            ),
                            id="vis-load-remove-data",
                            value=REMOVE_DATA_IF_OTHER_SIZE,
                        ),
                    ]
                ),
                html.Div(
                    [
                        _field_caption("При загрузке модели сбрасывать", "vis-load-reset-settings-caption"),
                        dmc.SegmentedControl(
                            id="vis-load-reset-settings",
                            value=RESET_NOTHING,
                            data=[
                                {"label": "Ничего", "value": RESET_NOTHING},
                                {"label": "Пределы шкал", "value": RESET_LIMITS},
                                {"label": "Все настройки", "value": RESET_ALL},
                            ],
                            fullWidth=True,
                        ),
                    ]
                ),
                html.Div(
                    [
                        _field_caption("Направление оси X в файлах", "vis-file-axis-order-caption"),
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
                            id="vis-file-axis-order-help",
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
                dmc.Text("Выбор профиля", id="vis-profile-selection-title", fw=600, mb=4),
                dmc.Text(
                    translate(
                        "vis.profile_selection_help", "ru",
                        draw_open_path=translate("vis.tool.draw_open_path", "ru"),
                        draw_line=translate("curves.modebar.draw_line", "ru"),
                        slices=translate("tabs.slices", "ru"),
                        pseudo=translate("tabs.pseudo", "ru"),
                    ),
                    id="vis-profile-selection-help",
                    size="xs",
                    c="dimmed",
                    mb="xs",
                ),
                dcc.Store(id="profile-selection-source"),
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
                        "locale": "ru",
                        "locales": {"ru": {"dictionary": PLOTLY_RU_DICTIONARY}},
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
                # Not touched by the settings reset (see settings_reset_callbacks).
                dmc.Group(
                    [
                        _checkbox(
                            "slice-auto-build", "on",
                            html.Span("Строить разрез автоматически", id="slice-auto-build-label"),
                            checked=True,
                        ),
                        _checkbox("pseudo-auto-build", "on", html.Span(
                            "Строить псевдоразрезы автоматически", id="pseudo-auto-build-label"
                        )),
                    ],
                    gap="lg",
                    mt="xs",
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
                        dmc.Text("Разрешение", id="vis-png-resolution-caption", size="sm", c="dimmed"),
                        dmc.SegmentedControl(
                            id="vtk-png-export-scale",
                            data=[{"label": f"×{factor}", "value": str(factor)} for factor in (1, 2, 3, 4)],
                            value="3",
                            size="xs",
                        ),
                        _checkbox("vtk-png-export-trim", "trim", "Обрезать белые поля", checked=True),
                            dcc.Store(id="vtk-png-source"),
                            dmc.Text(id="vtk-png-export-status", size="sm", c="dimmed", **{"aria-live": "polite"}),
                    ],
                    gap="sm",
                    align="center",
                    mb=8,
                ),
                dcc.Store(id="vtk-status-source"),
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
                # active-profile-store after the click pause (written clientside, set_props).
                dcc.Store(id="profile-build-request"),
                dcc.Store(id="vtk-camera-refit-request"),
                dcc.Store(id="vtk-native-axes-styled"),
                dmc.Tabs(
                    id="main-tabs",
                    value="model-building",
                    children=[
                        html.Div(
                            [
                                dmc.TabsList([
                                dmc.TabsTab(html.Span("Подготовка инверсии", id="tab-model-building-label"), value="model-building"),
                                dmc.TabsTab(html.Span("3D-визуализация", id="tab-visualization-label"), value="visualization"),
                                dmc.TabsTab(html.Span("Разрезы УЭС", id="tab-slices-label"), value="2d-slices"),
                                dmc.TabsTab(html.Span("Набл./мод. кривые", id="tab-curves-label"), value="observed-curves"),
                                dmc.TabsTab(html.Span("Псевдоразрезы", id="tab-pseudo-label"), value="pseudo-section"),
                                dmc.TabsTab(html.Span("Анализ невязок", id="tab-nrms-label"), value="nrms"),
                                dmc.TabsTab(html.Span("Сходимость", id="tab-convergence-label"), value="convergence"),
                                ], style={"flex": 1, "minWidth": 0, "flexWrap": "nowrap", "overflowX": "auto", "scrollbarWidth": "none"}),
                                html.Div(
                                    [
                                    dmc.Button(
                                        APP_RESET_LABEL,
                                        id="app-reset-button",
                                        variant="default",
                                        size="xs",
                                        className="vis-secondary-btn",
                                    ),
                                    dmc.SegmentedControl(
                                    id="ui-language",
                                    data=[{"label": "RU", "value": "ru"}, {"label": "EN", "value": "en"}],
                                    value="ru",
                                    persistence=True,
                                    persistence_type="local",
                                    size="xs",
                                    attributes={"aria-label": "RU / EN"},
                                    style={"alignSelf": "center", "flexShrink": 0},
                                    ),
                                    ],
                                    style={
                                        "marginLeft": "auto",
                                        "display": "flex",
                                        "alignItems": "center",
                                        "flexShrink": 0,
                                        "gap": "10px",
                                        "paddingRight": "8px",
                                    },
                                ),
                            ],
                            style={"display": "flex", "alignItems": "center"},
                        ),
                        _visualization_panel(),
                        dmc.TabsPanel(
                            value="observed-curves",
                            children=observed_curves_tab_layout,
                        ),
                        dmc.TabsPanel(
                            value="nrms",
                            children=nrms_tab_layout,
                        ),
                        dmc.TabsPanel(
                            value="convergence",
                            children=convergence_tab_layout,
                        ),
                        dmc.TabsPanel(
                            value="2d-slices",
                            children=slice_tab_layout,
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
                                                                        translate("builder.map_style", "ru"), id='builder-map-style',
                                                                        style={"whiteSpace": "nowrap"},
                                                                    ),
                                                                    dmc.Select(
                                                                        id="edi-basemap-style",
                                                                        value="carto-voyager",
                                                                        clearable=False,
                                                                        size="sm",
                                                                        data=[
                                                                            {"value": "carto-voyager", "label": translate("builder.basemap_default", "ru")},
                                                                            {"value": "satellite-streets", "label": translate("builder.basemap_satellite_labels", "ru")},
                                                                            {"value": "satellite", "label": translate("builder.basemap_satellite", "ru")},
                                                                            {"value": "open-street-map", "label": "open-street-map"},
                                                                            {"value": "carto-positron", "label": "carto-positron"},
                                                                            {"value": "carto-positron-nolabels", "label": translate("builder.basemap_positron_no_labels", "ru")},
                                                                            {"value": "carto-darkmatter", "label": "carto-darkmatter"},
                                                                            {"value": "carto-darkmatter-nolabels", "label": translate("builder.basemap_darkmatter_no_labels", "ru")},
                                                                            {"value": "carto-voyager-nolabels", "label": translate("builder.basemap_voyager_no_labels", "ru")},
                                                                            {"value": "white-bg", "label": translate("builder.basemap_empty", "ru")},
                                                                        ],
                                                                        style={"width": "250px"},
                                                                    ),

                                                                    html.Div(
                                                                        translate("builder.station_labels", "ru"), id='builder-station-labels',
                                                                        style={"whiteSpace": "nowrap", "marginLeft": "8px"},
                                                                    ),

                                                                    dmc.SegmentedControl(
                                                                        id="edi-station-label-mode",
                                                                        value="from_filenames",
                                                                        data=[
                                                                            {"value": "from_filenames", "label": translate("builder.label_filenames", "ru")},
                                                                            {"value": "from_sitenames", "label": translate("builder.label_stations", "ru")},
                                                                            {"value": "no_labels", "label": translate("builder.label_none", "ru")},
                                                                        ],
                                                                        size="sm",
                                                                        style={"minWidth": "380px"},
                                                                    ),
                                                                    dmc.Checkbox(
                                                                        id="show-topography-raster-checkbox",
                                                                        label=translate("builder.show_topography", "ru"),
                                                                        checked=False,
                                                                        size="sm",
                                                                        ml="md",
                                                                    ),
                                                                ],
                                                            ),
                                                            html.Div(
                                                                id="dhexa-preview-label",
                                                                children=bound_text(message("builder.preview_regular"), "dhexa-preview-label"),
                                                                style={"fontSize": "0.85rem", "color": "#4b5563", "paddingLeft": "10px"},
                                                            ),
                                                            dcc.Graph(
                                                                id="model-building-graph",
                                                                figure=create_empty_edi_map_figure(
                                                                    message_text("builder.map_upload_hint"), map_style="carto-voyager",
                                                                ),
                                                                style={"width": "100%", "height": "360px"},
                                                                config=_builder_graph_config("MT_locations_map"),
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
                                                                            translate("builder.upload_edi", "ru"), id='builder-upload-edi',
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
                                                                            translate("builder.upload_dat", "ru"), id='builder-upload-dat',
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
                                                                        translate("builder.data_info", "ru"), id='builder-data-info',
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
                                                        html.Summary(translate("builder.topography_source", "ru"), id='builder-topography-source'),
                                                    dmc.Group(
                                                        [
                                                            dmc.Checkbox(
                                                                id="topography-big-file-checkbox",
                                                                label=translate("builder.topography_path", "ru"),
                                                                checked=False,
                                                            ),
                                                            _help_icon(translate("builder.topography_path_help", "ru"), 'builder-topography-path-help'),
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
                                                            accept=".xyz,.XYZ,.dat,.DAT,.txt,.TXT,.asc,.ASC,.grd,.GRD",
                                                            children=dmc.Button(
                                                                translate("builder.upload_topography", "ru"), id='builder-upload-topography',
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
                                                                translate("builder.topography_disk_help", "ru"), id='builder-topography-disk-help',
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
                                                                        translate("builder.read_topography", "ru"),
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
                                                                dmc.AccordionControl(translate("regular.cells_between", "ru"), id="ws-cells-between-title", icon=DashIconify(icon="tabler:grid-dots", width=20), styles={"control": {"backgroundColor": "#E7F3ED"}}),
                                                                dmc.AccordionPanel(
                                                                    dmc.Grid(
                                                                        [
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="ws-cells-between-points",
                                                                label=translate("regular.cells_between", "ru"),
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
                                                                dmc.AccordionControl(translate("regular.east_grid", "ru"), id="ws-east-grid-title", icon=DashIconify(icon="tabler:arrows-horizontal", width=20), styles={"control": {"backgroundColor": "#E4F1F2"}}),
                                                                dmc.AccordionPanel(
                                                                    dmc.Grid(
                                                                        [
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="ws-core-cell-size-x",
                                                                label=translate("regular.east_cell", "ru"),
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
                                                                label=translate("regular.core_cell_count", "ru"),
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
                                                                        translate("regular.east_core_width", "ru"), id="ws-east-core-width-caption",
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
                                                                translate("regular.east_core_margins", "ru"), id="ws-east-margins-title",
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
                                                                label=translate("regular.west_margin", "ru"),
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
                                                                label=translate("regular.east_margin", "ru"),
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
                                                                        translate("regular.east_core_total", "ru"), id="ws-east-core-count-caption",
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
                                                                translate("regular.east_padding", "ru"), id="ws-east-padding-title",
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
                                                                        translate("regular.east_padding_total", "ru"), id="ws-east-padding-count-caption",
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
                                                                label=translate("regular.east_padding_first", "ru"),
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
                                                                label=translate("regular.east_padding_factor", "ru"),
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
                                                                        translate("regular.add_block", "ru"),
                                                                        id="ws-pad-blocks-x-add",
                                                                        variant="light",
                                                                        size="xs",
                                                                    ),
                                                                    dmc.Button(
                                                                        translate("regular.remove_block", "ru"),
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
                                                        dmc.GridCol(_blocks_reset_note("ws-pad-blocks-x-note"), span=12, pt=0),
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
                                                                        translate("regular.east_padding_width", "ru"), id="ws-east-padding-width-caption",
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
                                                                dmc.AccordionControl(translate("regular.north_grid", "ru"), id="ws-north-grid-title", icon=DashIconify(icon="tabler:arrows-vertical", width=20), styles={"control": {"backgroundColor": "#E6EEF6"}}),
                                                                dmc.AccordionPanel(
                                                                    dmc.Grid(
                                                                        [
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="ws-core-cell-size-y",
                                                                label=translate("regular.north_cell", "ru"),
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
                                                                label=translate("regular.core_cell_count", "ru"),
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
                                                                        translate("regular.north_core_width", "ru"), id="ws-north-core-width-caption",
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
                                                                translate("regular.north_core_margins", "ru"), id="ws-north-margins-title",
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
                                                                label=translate("regular.north_margin", "ru"),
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
                                                                label=translate("regular.south_margin", "ru"),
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
                                                                        translate("regular.north_core_total", "ru"), id="ws-north-core-count-caption",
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
                                                                translate("regular.north_padding", "ru"), id="ws-north-padding-title",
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
                                                                        translate("regular.north_padding_total", "ru"), id="ws-north-padding-count-caption",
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
                                                                label=translate("regular.north_padding_first", "ru"),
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
                                                                label=translate("regular.north_padding_factor", "ru"),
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
                                                                        translate("regular.add_block", "ru"),
                                                                        id="ws-pad-blocks-y-add",
                                                                        variant="light",
                                                                        size="xs",
                                                                    ),
                                                                    dmc.Button(
                                                                        translate("regular.remove_block", "ru"),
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
                                                        dmc.GridCol(_blocks_reset_note("ws-pad-blocks-y-note"), span=12, pt=0),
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
                                                                        translate("regular.north_padding_width", "ru"), id="ws-north-padding-width-caption",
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
                                                                dmc.AccordionControl(translate("regular.total_cells", "ru"), id="ws-total-cells-title", icon=DashIconify(icon="tabler:sum", width=20), styles={"control": {"backgroundColor": "#F1EBF5"}}),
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
                                                                dmc.AccordionControl(translate("builder.starting_model", "ru"), id='regular-starting-model-title', icon=DashIconify(icon="tabler:cube", width=20), styles={"control": {"backgroundColor": "#F8ECE8"}}),
                                                                dmc.AccordionPanel(
                                                                    dmc.Grid(
                                                                        [
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="regular-initial-resistivity",
                                                                label=translate("builder.halfspace_rho", "ru"),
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
                                                                label=translate("builder.depth_factor", "ru"),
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
                                                                            html.Div(translate("builder.relief_trace", "ru"), id="ws-relief-title"),
                                                                _help_icon(
                                                                    translate("regular.relief_help", "ru"), "ws-relief-help"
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
                                                            label=translate("builder.use_topography", "ru"),
                                                            checked=False,
                                                            mb="sm",
                                                        ),
                                                        dmc.Group(
                                                            [
                                                                dmc.NumberInput(
                                                                    id="regular-topography-decimation",
                                                                    label=translate("builder.decimation", "ru"),
                                                                    value=1,
                                                                    min=1,
                                                                    step=1,
                                                                    allowDecimal=False,
                                                                    debounce=500,
                                                                    style={"maxWidth": "240px"},
                                                                ),
                                                                _help_icon(
                                                                    translate("builder.decimation_help", "ru"), 'regular-topography-decimation-help'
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
                                                                        label=translate("regular.relief_sampling", "ru"),
                                                                        value="adaptive",
                                                                        clearable=False,
                                                                        data=[
                                                                            {"value": "adaptive", "label": translate("regular.sampling_adaptive", "ru")},
                                                                            {"value": "bilinear", "label": translate("regular.sampling_bilinear", "ru")},
                                                                        ],
                                                                        size="sm",
                                                                    ),
                                                                    span={"base": 12, "md": 4},
                                                                ),
                                                                dmc.GridCol(
                                                                    dmc.Select(
                                                                        id="topography-ocean-mode",
                                                                        label=translate("regular.ocean_mode", "ru"),
                                                                        value="sea",
                                                                        clearable=False,
                                                                        data=[
                                                                            {"value": "none", "label": translate("regular.ocean_none", "ru")},
                                                                            {"value": "sea", "label": translate("regular.ocean_sea", "ru")},
                                                                        ],
                                                                        size="sm",
                                                                    ),
                                                                    span={"base": 12, "md": 4},
                                                                ),
                                                                dmc.GridCol(
                                                                    dmc.NumberInput(
                                                                        id="topography-ocean-resistivity",
                                                                        label=translate("regular.ocean_resistivity", "ru"),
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
                                                                            html.Summary(translate("regular.ocean_advanced", "ru"), id="ws-ocean-advanced-title"),
                                                                            dmc.NumberInput(
                                                                                id="topography-ocean-fix-threshold",
                                                                                label=translate("regular.ocean_fixed_threshold", "ru"),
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
                                                                        label=translate("regular.ocean_station_position", "ru"),
                                                                        value="surface",
                                                                        clearable=False,
                                                                        data=[
                                                                            {"value": "surface", "label": translate("regular.ocean_station_surface", "ru")},
                                                                            {"value": "seafloor", "label": translate("regular.ocean_station_bottom", "ru")},
                                                                        ],
                                                                        size="sm",
                                                                    ),
                                                                    span={"base": 12, "md": 4},
                                                                ),
                                                                dmc.GridCol(
                                                                    dmc.Select(
                                                                        id="topography-air-resistivity",
                                                                        label=translate("regular.air_resistivity", "ru"),
                                                                        value="1e12",
                                                                        clearable=False,
                                                                        data=[
                                                                            {"value": "1e8", "label": translate("regular.air_rho_8", "ru")},
                                                                            {"value": "1e10", "label": translate("regular.air_rho_10", "ru")},
                                                                            {"value": "1e12", "label": translate("regular.air_rho_12", "ru")},
                                                                        ],
                                                                        size="sm",
                                                                    ),
                                                                    span={"base": 12, "md": 4},
                                                                ),
                                                                *[
                                                                    dmc.GridCol(
                                                                        dmc.NumberInput(
                                                                            id=f"topography-land-taper-{side}-cells",
                                                                            label=translate(f"regular.taper_{side}", "ru"),
                                                                            value=0,
                                                                            min=0,
                                                                            step=1,
                                                                            allowDecimal=False,
                                                                            size="sm",
                                                                        ),
                                                                        span={"base": 6, "md": 3},
                                                                    )
                                                                    for side in ("north", "south", "east", "west")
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
                                                                    translate("regular.air_editor", "ru"), id="ws-air-editor-title",
                                                                    style={
                                                                        "fontWeight": 600,
                                                                        "marginBottom": "6px",
                                                                    },
                                                                ),
                                                                dmc.NumberInput(
                                                                    id="ws-air-first-cell",
                                                                    label=translate("regular.air_first", "ru"),
                                                                    description=translate("regular.air_first_help", "ru"),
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
                                                                        {"value": "fixed", "label": translate("regular.air_fixed", "ru")},
                                                                        {"value": "blocks", "label": translate("regular.air_blocks", "ru")},
                                                                    ],
                                                                    size="sm",
                                                                    style={"marginTop": "8px"},
                                                                ),
                                                                html.Div(
                                                                    translate("regular.air_auto_note", "ru"),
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
                                                                                translate("regular.add_block", "ru"),
                                                                                id="ws-air-blocks-add",
                                                                                variant="light",
                                                                                size="xs",
                                                                            ),
                                                                            dmc.Button(
                                                                                translate("regular.remove_block", "ru"),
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
                                                                dmc.AccordionControl(translate("regular.cov_settings", "ru"), id="ws-cov-title", icon=DashIconify(icon="tabler:layers-subtract", width=20), styles={"control": {"backgroundColor": "#F7F3E5"}}),
                                                                dmc.AccordionPanel(
                                                dmc.Grid(
                                                    [
                                                        dmc.GridCol(
                                                            dmc.Checkbox(
                                                                id="cov-create-enabled",
                                                                label=translate("regular.cov_enable", "ru"),
                                                                checked=True,
                                                                color="blue",
                                                            ),
                                                            span={"base": 12, "md": 3},
                                                        ),
                                                        dmc.GridCol(
                                                            dmc.NumberInput(
                                                                id="cov-smoothing-horizontal",
                                                                label=translate("regular.cov_horizontal", "ru"),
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
                                                                label=translate("regular.cov_vertical", "ru"),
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
                                                                label=translate("regular.cov_iterations", "ru"),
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
                                                                dmc.AccordionControl(translate("regular.model_export", "ru"), id="ws-model-export-title", icon=DashIconify(icon="tabler:package-export", width=20), styles={"control": {"backgroundColor": "#EEF2E7"}}),
                                                                dmc.AccordionPanel(
                                                                    children=[
                                                dmc.Group(
                                                    [
                                                        html.Div(
                                                            [
                                                                html.Div(
                                                                    translate("regular.export_basename", "ru"), id="ws-basename-caption",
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
                                                            translate("regular.generate_modem", "ru"),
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
                                                                    translate("regular.femtic_export", "ru"), id="ws-femtic-export-title",
                                                                    icon=DashIconify(icon="tabler:hexagon", width=20),
                                                                    styles={"control": {"backgroundColor": "#E8F1EB"}},
                                                                ),
                                                                dmc.AccordionPanel(
                                                                    children=[
                                                                        html.Div(
                                                                            translate("regular.femtic_export_help", "ru"), id="ws-femtic-export-help",
                                                                            style={"color": "#6b7280", "fontSize": "0.9rem", "marginBottom": "10px"},
                                                                        ),
                                                                        dmc.Grid(
                                                                            [
                                                                                dmc.GridCol(
                                                                                    dmc.NumberInput(
                                                                                        id="femtic-topography-max-points",
                                                                                        label=translate("regular.femtic_idw_points", "ru"),
                                                                                        description=translate("regular.femtic_idw_points_help", "ru"),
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
                                                                                        label=translate("regular.femtic_idw_radius", "ru"),
                                                                                        description=translate("regular.femtic_idw_radius_help", "ru"),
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
                                                                                        label=translate("regular.femtic_idw_epsilon", "ru"),
                                                                                        description=translate("regular.femtic_idw_epsilon_help", "ru"),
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
                                                                            translate("regular.generate_femtic", "ru"),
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
                                                                            dmc.Checkbox(id="dhexa-show-cuboids", label=translate("dhexa.show_cuboids", "ru"), checked=True, size="sm"),
                                                                            dmc.Checkbox(id="dhexa-show-obs-site", label=translate("dhexa.show_obs_plan", "ru"), checked=True, size="sm"),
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
                                                                            {"value": "automatic", "label": translate("dhexa.plan_automatic", "ru")},
                                                                            {"value": "manual", "label": translate("dhexa.plan_manual", "ru")},
                                                                        ],
                                                                        fullWidth=True,
                                                                    ),
                                                                    dmc.Paper(
                                                                        withBorder=True,
                                                                        radius="sm",
                                                                        p="sm",
                                                                        children=[
                                                                            html.Div(
                                                                                bound_text(message("dhexa.import"), "dhexa-plan-input"),
                                                                                id="dhexa-plan-validation",
                                                                            ),
                                                                            html.Div(id="dhexa-plan-summary"),
                                                                        ],
                                                                    ),
                                                                    html.Div(
                                                                        id="dhexa-actual-metrics",
                                                                        children=bound_text(message("dhexa.no_result"), "dhexa-actual-result"),
                                                                        style={"fontWeight": 600},
                                                                    ),
                                                                    html.Div(
                                                                        id="dhexa-manual-editor",
                                                                        style={"display": "none"},
                                                                        children=[
                                                                            html.Div(translate("dhexa.cuboids_title", "ru"), id="dhexa-cuboids-title", style={"fontWeight": 600}),
                                                                            dmc.Grid(
                                                                                [
                                                                                    dmc.GridCol(dmc.NumberInput(id="dhexa-center-x", label=translate("dhexa.center_x", "ru"), decimalScale=6), span={"base": 12, "md": 3}),
                                                                                    dmc.GridCol(dmc.NumberInput(id="dhexa-center-y", label=translate("dhexa.center_y", "ru"), decimalScale=6), span={"base": 12, "md": 3}),
                                                                                    dmc.GridCol(dmc.NumberInput(id="dhexa-center-z", label=translate("dhexa.center_z", "ru"), decimalScale=6), span={"base": 12, "md": 3}),
                                                                                    dmc.GridCol(dmc.NumberInput(id="dhexa-rotation", label=translate("dhexa.rotation", "ru"), decimalScale=4), span={"base": 12, "md": 3}),
                                                                                ],
                                                                                gutter="xs",
                                                                            ),
                                                                            dash_table.DataTable(
                                                                                id="dhexa-manual-cuboids-table",
                                                                                columns=dhexa_table_columns("dhexa-manual-cuboids-table", "ru"),
                                                                                data=[],
                                                                                editable=True,
                                                                                row_deletable=True,
                                                                                style_table={"overflowX": "auto", "marginTop": "8px"},
                                                                                style_cell={"padding": "6px", "fontFamily": "inherit"},
                                                                            ),
                                                                            dmc.Group(
                                                                                [
                                                                                    dmc.Button(translate("dhexa.add_level", "ru"), id="dhexa-add-level", variant="light", size="xs"),
                                                                                    dmc.Button(translate("dhexa.copy_plan", "ru"), id="dhexa-copy-auto", variant="outline", size="xs"),
                                                                                ],
                                                                                gap="xs",
                                                                                mt="xs",
                                                                            ),
                                                                        ],
                                                                    ),
                                                                    dmc.Divider(id="obs-site-heading", label=translate("dhexa.show_obs", "ru"), labelPosition="left"),
                                                                    dmc.Checkbox(
                                                                        id="obs-site-enabled",
                                                                        label=translate("dhexa.show_obs", "ru"),
                                                                        checked=False,
                                                                    ),
                                                                    dmc.Group(
                                                                        [
                                                                            dmc.SegmentedControl(
                                                                                id="obs-site-mode",
                                                                                value="automatic",
                                                                                data=[
                                                                                    {"value": "automatic", "label": translate("dhexa.automatic", "ru")},
                                                                                    {"value": "custom", "label": translate("dhexa.custom", "ru")},
                                                                                ],
                                                                            ),
                                                                            html.Div([html.Strong(translate("dhexa.stations", "ru"), id="obs-site-count-caption"), html.Span(id="obs-site-count", children="0")]),
                                                                        ],
                                                                        gap="md",
                                                                    ),
                                                                    dmc.Paper(
                                                                        withBorder=True,
                                                                        radius="sm",
                                                                        p="sm",
                                                                        children=[
                                                                            html.Div(id="obs-site-template-validation"),
                                                                            html.Div(
                                                                                bound_text(message("dhexa.obs_disabled"), "dhexa-obs-disabled"),
                                                                                id="obs-site-summary",
                                                                            ),
                                                                        ],
                                                                    ),
                                                                    html.Div(
                                                                        id="obs-site-custom-editor",
                                                                        style={"display": "none"},
                                                                        children=[
                                                                            dash_table.DataTable(
                                                                                id="obs-site-custom-table",
                                                                                columns=dhexa_table_columns("obs-site-custom-table", "ru"),
                                                                                data=[],
                                                                                editable=True,
                                                                                row_deletable=True,
                                                                                style_table={"overflowX": "auto"},
                                                                                style_cell={"padding": "6px", "fontFamily": "inherit"},
                                                                            ),
                                                                            dmc.Group(
                                                                                [
                                                                                    dmc.Button(translate("dhexa.add_level", "ru"), id="obs-site-add-level", variant="light", size="xs"),
                                                                                    dmc.Button(translate("dhexa.copy_template", "ru"), id="obs-site-copy-auto", variant="outline", size="xs"),
                                                                                ],
                                                                                gap="xs",
                                                                                mt="xs",
                                                                            ),
                                                                        ],
                                                                    ),
                                                                    html.Div(
                                                                        translate("dhexa.topography", "ru"), id="dhexa-topography-title",
                                                                        style={"fontWeight": 600},
                                                                    ),
                                                                    html.Div(id="dhexa-topography-status"),
                                                                    dmc.Checkbox(
                                                                        id="dhexa-use-topography-checkbox",
                                                                        label=translate("builder.use_topography", "ru"),
                                                                        checked=False,
                                                                        mb="sm",
                                                                    ),
                                                                    dmc.Group(
                                                                        [
                                                                            dmc.NumberInput(
                                                                                id="dhexa-topography-decimation",
                                                                                label=translate("builder.decimation", "ru"),
                                                                                value=1,
                                                                                min=1,
                                                                                step=1,
                                                                                allowDecimal=False,
                                                                                debounce=500,
                                                                                style={"maxWidth": "240px"},
                                                                            ),
                                                                            _help_icon(
                                                                                translate("builder.decimation_help", "ru"), 'dhexa-topography-decimation-help'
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
                                                                                    label=translate("regular.femtic_idw_points", "ru"),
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
                                                                                    label=translate("regular.femtic_idw_radius", "ru"),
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
                                                                                    label=translate("regular.femtic_idw_epsilon", "ru"),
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
                                                                        translate("dhexa.generate", "ru"),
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
                                                                        translate("builder.slice_settings", "ru"), id='builder-slice-settings',
                                                                        style={"fontWeight": 600},
                                                                    ),

                                                                    dmc.Chip(
                                                                        translate("builder.zoom_core", "ru"),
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
                                                                        bound_text(message("builder.slice_xy"), "ws-slice-xy-title"),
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
                                                                        config=_builder_graph_config("XY_slice"),
                                                                    ),
                                                                ],
                                                            ),
                                                            dmc.Paper(
                                                                withBorder=True,
                                                                radius="sm",
                                                                p="sm",
                                                                children=[
                                                                    html.Div(
                                                                        bound_text(message("builder.slice_xz"), "ws-slice-xz-title"),
                                                                        id="ws-slice-xz-title",
                                                                        style={"fontWeight": 600},
                                                                    ),
                                                                    dcc.Graph(
                                                                        id="ws-slice-xz-graph",
                                                                        figure=create_empty_mesh_slice_figure(""),
                                                                        style={"height": "320px"},
                                                                        config=_builder_graph_config("XZ_slice"),
                                                                    ),
                                                                ],
                                                            ),
                                                            dmc.Paper(
                                                                withBorder=True,
                                                                radius="sm",
                                                                p="sm",
                                                                children=[
                                                                    html.Div(
                                                                        bound_text(message("builder.slice_yz"), "ws-slice-yz-title"),
                                                                        id="ws-slice-yz-title",
                                                                        style={"fontWeight": 600},
                                                                    ),
                                                                    dcc.Graph(
                                                                        id="ws-slice-yz-graph",
                                                                        figure=create_empty_mesh_slice_figure(""),
                                                                        style={"height": "320px"},
                                                                        config=_builder_graph_config("YZ_slice"),
                                                                    ),
                                                                ],
                                                            ),
                                                            dmc.Paper(
                                                                withBorder=True,
                                                                radius="sm",
                                                                p="sm",
                                                                children=[
                                                                    html.Div(
                                                                        translate("builder.apparent_rho", "ru"), id='builder-apparent-rho',
                                                                        style={"fontWeight": 600},
                                                                    ),
                                                                    dmc.Select(
                                                                        id="ws-rho-mode-select",
                                                                        value="both",
                                                                        data=[
                                                                            {"value": "both", "label": translate("builder.rho_both", "ru")},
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
                                                                        figure=create_empty_mesh_slice_figure("", message_text("builder.import_edi_hint")),
                                                                        style={"height": "425px"},
                                                                        config=_builder_graph_config("apparent_resistivity"),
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
                            children=pseudo_section_tab_layout,
                        ),
                    ],
                )
            ]
        )
    )









