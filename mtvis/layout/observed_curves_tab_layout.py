from dash import dcc, html
import dash_mantine_components as dmc

from mtvis.i18n import translate
from mtvis.layout.nrms_tab_layout import _HIDDEN, _captioned, _number, _png_export_row, _segmented
from mtvis.layout.pseudo_section_tab_layout import _SETTINGS_PANEL_WIDTH, _section_title

_PREFIX = "observed-curves-"
_LABELS = {
    "show-observed": "curves.observed",
    "show-modelled": "curves.modelled",
    "show-ci": "curves.ci",
    "station-select": "curves.station_select",
    "station-multiselect": "curves.station_multiselect",
    "columns": "curves.columns",
    "stations-per-page": "curves.stations_per_page",
    "page": "curves.page",
    "induction-arrows": "curves.arrows",
    "reim-one-panel": "curves.reim_one_panel",
    "common-period-range": "curves.common_period",
    "common-y-range": "curves.common_y",
    "y-range-include-ci": "curves.include_ci",
    "arrow-period-step": "curves.period_step",
    "figure-width": "curves.figure_width",
    "subplot-height": "curves.panel_height",
    "font-size": "curves.font_size",
    "line-width": "curves.line_width",
    "marker-size": "curves.marker_size",
    "frame-width": "curves.frame_width",
}
_CAPTIONS = {
    "data-caption": "curves.data",
    "stations-caption": "vis.map.stations",
    "components-caption": "curves.components",
    "impedance-caption": "curves.impedance",
    "quantity-caption": "curves.quantities",
    "panels-caption": "curves.panels",
    "tipper-caption": "curves.tipper",
    "arrow-convention-caption": "curves.arrow_convention",
    "tipper-curves-caption": "curves.w_curves",
    "w-one-panel-join": "curves.w_join",
    "w-one-panel-caption": "curves.w_one_panel",
    "scale-caption": "curves.scale",
    "period-caption": "curves.period_short",
    "rho-caption": "curves.rho_scale",
    "rho-diag-caption": "curves.rho_diag_scale",
    "zmag-caption": "curves.figure.z_magnitude",
    "zmag-diag-caption": "curves.zmag_diag_scale",
    "phase-diag-caption": "curves.phase_diag_scale",
    "zreim-diag-caption": "curves.zreim_diag_scale",
    "appearance-caption": "sections.appearance",
    "exponent-format-caption": "curves.exponent_format",
    "png-button": "vis.png_save",
    "png-resolution-caption": "vis.png_resolution",
}
_CHOICES = {
    "view-mode": (("single", "curves.single"), ("compare", "curves.station_multiselect"), ("grid", "curves.grid")),
    "z-quantity": (("rho", "curves.rho_phase"), ("abs", "curves.abs_phase"), ("reim", "curves.reim")),
    "z-panels": (("common", "curves.common"), ("diag", "curves.diag"), ("each", "curves.each")),
    "arrow-convention": (("wiese", "curves.wiese"), ("parkinson", "curves.parkinson")),
    "exponent-format": (("none", "curves.exp_none"), ("E", "curves.exp_e"), ("power", "curves.exp_power"),
                        ("SI", "curves.exp_si"), ("B", "curves.exp_b")),
}
CURVE_TEXT_LABELS = (
    *((_PREFIX + suffix, "label", key) for suffix, key in _LABELS.items()),
    *((_PREFIX + suffix, "children", key) for suffix, key in _CAPTIONS.items()),
    *((f"{_PREFIX}{kind}-range-fields-{bound}", "children", f"sections.{bound}")
      for kind in ("period", "y") for bound in ("from", "to")),
)
CURVE_CHOICE_LABELS = tuple((_PREFIX + suffix, "data", choices) for suffix, choices in _CHOICES.items())


def _label(suffix):
    return translate(_LABELS[suffix], "ru")


def _caption(suffix):
    return html.Span(translate(_CAPTIONS[suffix], "ru"), id=_PREFIX + suffix)


def _choice(suffix, value):
    return _segmented(_PREFIX + suffix, value, [(option, translate(key, "ru")) for option, key in _CHOICES[suffix]])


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
    cells = [html.Div(), *[
        dmc.Text(translate(f"sections.{bound}", "ru"), id=f"{block_id}-{bound}", size="xs", c="dimmed")
        for bound in ("from", "to")
    ]]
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
            _section_title(_caption("data-caption")),
            dmc.Group(
                [
                    dmc.Checkbox(id="observed-curves-show-observed", label=_label("show-observed"), checked=True),
                    dmc.Checkbox(id="observed-curves-show-modelled", label=_label("show-modelled"), checked=True),
                ],
                gap="md",
            ),
            dmc.Checkbox(id="observed-curves-show-ci", label=_label("show-ci"), checked=True),
        ],
    )


def _stations_section():
    return dmc.Stack(
        gap=10,
        children=[
            _section_title(_caption("stations-caption")),
            _choice("view-mode", "grid"),
            html.Div(
                dmc.Select(
                    id="observed-curves-station-select",
                    label=_label("station-select"),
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
                    label=_label("station-multiselect"),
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
                        _number("observed-curves-columns", _label("columns"), 4, 1, 8, 1),
                        id="observed-curves-columns-col",
                        span=6,
                    ),
                    dmc.GridCol(
                        _number("observed-curves-stations-per-page", _label("stations-per-page"), 24, 1, 80, 1),
                        id="observed-curves-stations-per-page-col",
                        span=6,
                    ),
                    dmc.GridCol(
                        _number("observed-curves-page", _label("page"), 1, 1, 1, 1),
                        id="observed-curves-page-col",
                        span=6,
                    ),
                ],
                gutter="md",
            ),
        ],
    )


def _chips(component_id, value, options):
    return dmc.ChipGroup(
        dmc.Group(
            [dmc.Chip(label, value=option_value, size="sm", variant="light") for option_value, label in options],
            gap=6,
        ),
        id=component_id,
        value=value,
        multiple=True,
    )


def _subsection_title(text):
    return dmc.Text(text, size="sm", fw=600)


# Settings shown under their checkbox sit indented to its label.
_INDENTED = {"paddingLeft": "30px"}


def _components_section():
    return dmc.Stack(
        gap=10,
        children=[
            _section_title(_caption("components-caption")),
            _subsection_title(_caption("impedance-caption")),
            _chips(
                "observed-curves-z-components",
                ["xy", "yx"],
                [("xy", "xy"), ("yx", "yx"), ("xx", "xx"), ("yy", "yy")],
            ),
            _captioned(
                _caption("quantity-caption"),
                _choice("z-quantity", "rho"),
            ),
            _captioned(
                _caption("panels-caption"),
                _choice("z-panels", "common"),
            ),
            _subsection_title(_caption("tipper-caption")),
            dmc.Checkbox(id="observed-curves-induction-arrows", label=_label("induction-arrows"), checked=True),
            html.Div(
                dmc.Stack(
                    gap=10,
                    children=[
                        _captioned(
                            _caption("arrow-convention-caption"),
                            _choice("arrow-convention", "wiese"),
                        ),
                        _number("observed-curves-arrow-period-step", _label("arrow-period-step"), 1, 1, 100, 1),
                    ],
                    style=_INDENTED,
                ),
                id="observed-curves-arrow-settings",
            ),
            dmc.Checkbox(
                id="observed-curves-tipper-curves",
                label=[_caption("tipper-curves-caption"), html.Sub("zx"), ", W", html.Sub("zy")],
                checked=False,
            ),
            html.Div(
                dmc.Stack(
                    gap=10,
                    children=[
                        _chips(
                            "observed-curves-w-components",
                            ["zx", "zy"],
                            [("zx", ["W", html.Sub("zx")]), ("zy", ["W", html.Sub("zy")])],
                        ),
                        html.Div(
                            dmc.Checkbox(
                                id="observed-curves-w-one-panel",
                                label=["W", html.Sub("zx"), _caption("w-one-panel-join"), html.Sub("zy"),
                                       _caption("w-one-panel-caption")],
                                checked=True,
                            ),
                            id="observed-curves-w-one-panel-col",
                        ),
                    ],
                    style=_INDENTED,
                ),
                id="observed-curves-tipper-curves-settings",
                style=_HIDDEN,
            ),
            _captioned("Re / Im", _chips("observed-curves-w-parts", ["real", "imag"], [("real", "Re"), ("imag", "Im")])),
            html.Div(
                dmc.Checkbox(id="observed-curves-reim-one-panel", label=_label("reim-one-panel"), checked=False),
                id="observed-curves-reim-one-panel-col",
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
                _section_title(_caption("scale-caption")),
                dmc.Checkbox(
                    id="observed-curves-common-period-range",
                    label=_label("common-period-range"),
                    checked=True,
                ),
                _bounds_grid(
                    "observed-curves-period-range-fields",
                    [("observed-curves-period-row", _caption("period-caption"), "observed-curves-period", 0.1, 0)],
                ),
                dmc.Checkbox(
                    id="observed-curves-common-y-range",
                    label=_label("common-y-range"),
                    checked=True,
                ),
                html.Div(
                    dmc.Checkbox(
                        id="observed-curves-y-range-include-ci",
                        label=_label("y-range-include-ci"),
                        checked=True,
                    ),
                    id="observed-curves-y-range-include-ci-col",
                ),
                _bounds_grid(
                    "observed-curves-y-range-fields",
                    [
                        ("observed-curves-rho-row", _caption("rho-caption"), "observed-curves-rho", 1, 0),
                        ("observed-curves-rho-diag-row", _caption("rho-diag-caption"), "observed-curves-rho-diag", 1, 0),
                        ("observed-curves-zmag-row", _caption("zmag-caption"), "observed-curves-zmag", 0.1, 0),
                        ("observed-curves-zmag-diag-row", _caption("zmag-diag-caption"), "observed-curves-zmag-diag", 0.1, 0),
                        ("observed-curves-phase-row", "φ, °", "observed-curves-phase", 1, None),
                        ("observed-curves-phase-diag-row", _caption("phase-diag-caption"), "observed-curves-phase-diag", 1, None),
                        ("observed-curves-zreim-row", "Re/Im Z", "observed-curves-zreim", 0.1, None),
                        ("observed-curves-zreim-diag-row", _caption("zreim-diag-caption"), "observed-curves-zreim-diag", 0.1, None),
                        ("observed-curves-wreim-row", "Re/Im W", "observed-curves-wreim", 0.1, None),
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
            _section_title(_caption("appearance-caption")),
            dmc.Grid(
                [
                    dmc.GridCol(_number("observed-curves-figure-width", _label("figure-width"), 100, 30, 100, 5), span=6),
                    dmc.GridCol(_number("observed-curves-subplot-height", _label("subplot-height"), 140, 120, 700, 20), span=6),
                    dmc.GridCol(_number("observed-curves-font-size", _label("font-size"), 14.5, 8, 32, 0.5, decimals=True), span=6),
                    dmc.GridCol(
                        _number("observed-curves-line-width", _label("line-width"), 1.5, 0.5, 8, 0.5, decimals=True),
                        span=6,
                    ),
                    dmc.GridCol(_number("observed-curves-marker-size", _label("marker-size"), 4, 1, 18, 1), span=6),
                    dmc.GridCol(
                        _number("observed-curves-frame-width", _label("frame-width"), 0.5, 0, 4, 0.5, decimals=True),
                        span=6,
                    ),
                ],
                gutter="md",
            ),
            _captioned(
                _caption("exponent-format-caption"),
                _choice("exponent-format", "power"),
            ),
        ],
    )


def build_observed_curves_tab_layout():
    left_container = html.Div(
        [
            html.Div(id="observed-curves-section", style={"width": "100%"}),
            _png_export_row("observed-curves", resolution=_caption("png-resolution-caption")),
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
                    "compare": {"figure_width": 100, "subplot_height": 140},
                    "grid": {"figure_width": 100, "subplot_height": 140},
                },
            ),
            # True: the curves changed while the tab was hidden.
            dcc.Store(id="observed-curves-outdated", data=True),
            dcc.Store(id="observed-curves-station-option-messages", data={}),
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
