import math

import dash
from dash import Input, Output, State, no_update

from mtvis import plotly_views
from mtvis.i18n import translate


MIN_COLOR_INPUT_VALUE = 1.0e-12


def _finite_positive_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("color range value must be finite")
    if number < MIN_COLOR_INPUT_VALUE:
        number = MIN_COLOR_INPUT_VALUE
    return number


def effective_color_range(val_min, val_max, auto_range):
    """3D range: a typed bound is fixed, an empty one comes from ``auto_range``.

    None when a bound is unknown or the pair is invalid (min >= max).
    """
    auto_min, auto_max = auto_range if auto_range else (None, None)
    low = auto_min if val_min in (None, "") else val_min
    high = auto_max if val_max in (None, "") else val_max
    if low is None or high is None:
        return None
    low = _finite_positive_float(low)
    high = _finite_positive_float(high)
    if low >= high:
        return None
    return [low, high]


def auto_placeholders(auto_range, locale="ru"):
    if not auto_range:
        return (translate("auto_value", locale),) * 2
    return tuple(translate("sections.auto_limit", locale, value=f"{value:g}") for value in auto_range)


def register_colorbar_callbacks(app, logger):
    @app.callback(
        Output("slice-value-min", "placeholder"),
        Output("slice-value-max", "placeholder"),
        Input("slice-auto-color-range", "data"),
        Input("ui-language", "value"),
    )
    def localize_slice_placeholders(auto_range, locale):
        return auto_placeholders(auto_range, locale)

    @app.callback(
        Output("value-min", "placeholder"),
        Output("value-max", "placeholder"),
        Input("color-auto-range", "data"),
        Input("ui-language", "value"),
    )
    def localize_visualization_placeholders(auto_range, locale):
        return auto_placeholders(auto_range, locale)

    @app.callback(
        [
            Output("color-range-slider", "value"),
            Output("color-range-slider", "min", allow_duplicate=True),
            Output("color-range-slider", "max", allow_duplicate=True),
        ],
        [
            Input("value-min", "value"),
            Input("value-max", "value"),
            Input("color-auto-range", "data"),
        ],
        State("color-range-slider", "value"),
        prevent_initial_call=True,
    )
    def sync_color_range(val_min, val_max, auto_range, current_range):
        try:
            next_range = effective_color_range(val_min, val_max, auto_range)
        except (TypeError, ValueError) as exc:
            logger.exception("Color range update failed: %s", exc)
            next_range = None
        # Invalid pair: the 3D view keeps the last valid range. An unchanged range
        # is not resent, so that the 3D view is not rendered again.
        if next_range is None or next_range == current_range:
            return no_update, no_update, no_update
        return next_range, next_range[0], next_range[1]

    # «2D срезы» and «Визуализация» get the same colour-node editor.
    register_node_editor(
        app,
        name_id="colorscale-name",
        invert=("invert-colors", "checked", bool),
        stops_id="colorscale-stops",
        editor_id="colorbar-editor",
        reset_id="reset-nodes",
    )
    register_node_editor(
        app,
        name_id="colormap-dropdown",
        invert=("invert-colormap-checkbox", "value", lambda value: "show" in (value or [])),
        stops_id="vis-colorscale-stops",
        editor_id="vis-colorbar-editor",
        reset_id="vis-reset-nodes",
    )


def _editor_figure(cmap_name, stops, invert):
    base = plotly_views.get_custom_color_map(cmap_name, nodes=stops, invert=invert)
    nodes = [point for point, _ in base]
    colors = [color for _, color in base]
    return plotly_views.make_colorbar_editor_figure(colors, nodes)


def register_node_editor(app, *, name_id, invert, stops_id, editor_id, reset_id):
    """Colour-bar editor: draggable node lines, reset, invert.

    invert = (component id, property, function turning the value into bool).
    """
    invert_id, invert_prop, is_inverted = invert

    @app.callback(
        Output(stops_id, "data"),
        [Input(name_id, "value"), Input(reset_id, "n_clicks")],
        State(stops_id, "data"),
        prevent_initial_call=True,
    )
    def sync_stops_on_cmap_or_reset(cmap_name, _reset_clicks, _stops):
        # Scales differ in node count and spacing, so a new scale (like
        # «Сбросить узлы») starts from its own default nodes.
        base = plotly_views.get_custom_color_map(cmap_name)
        return [node for node, _ in base]

    @app.callback(
        Output(editor_id, "figure"),
        Input(name_id, "value"),
        Input(invert_id, invert_prop),
        State(stops_id, "data"),
    )
    def init_colorbar_editor(cmap_name, invert_value, stops):
        return _editor_figure(cmap_name, stops, is_inverted(invert_value))

    @app.callback(
        Output(stops_id, "data", allow_duplicate=True),
        Input(editor_id, "relayoutData"),
        State(stops_id, "data"),
        State(name_id, "value"),
        State(invert_id, invert_prop),
        prevent_initial_call=True,
    )
    def on_colorbar_drag(relayout, stops, cmap_name, invert_value):
        if not relayout:
            raise dash.exceptions.PreventUpdate

        moved = {}
        for key, value in relayout.items():
            if key.startswith("shapes[") and (
                key.endswith(".x0") or key.endswith(".x1")
            ):
                try:
                    index = int(key.split("[")[1].split("]")[0])
                    moved[index] = float(value)
                except (TypeError, ValueError, IndexError):
                    continue

        if not moved:
            raise dash.exceptions.PreventUpdate

        full = plotly_views.move_colorscale_nodes(
            stops, cmap_name, moved, invert=is_inverted(invert_value)
        )
        if full is None:
            raise dash.exceptions.PreventUpdate
        return full

    @app.callback(
        Output(editor_id, "figure", allow_duplicate=True),
        Input(stops_id, "data"),
        State(name_id, "value"),
        State(invert_id, invert_prop),
        prevent_initial_call=True,
    )
    def refresh_editor(stops, cmap_name, invert_value):
        return _editor_figure(cmap_name, stops, is_inverted(invert_value))
