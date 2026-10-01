import math

import dash
from dash import Input, Output, State, callback_context, no_update

from mtvis import callbacks_utils, plotly_views


MIN_COLOR_INPUT_VALUE = 1.0e-12


def _finite_positive_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("color range value must be finite")
    if number < MIN_COLOR_INPUT_VALUE:
        number = MIN_COLOR_INPUT_VALUE
    return number


def register_colorbar_callbacks(app, logger):
    @app.callback(
        [
            Output("color-range-slider", "value"),
            Output("color-range-slider", "min", allow_duplicate=True),
            Output("color-range-slider", "max", allow_duplicate=True),
            Output("value-min", "value"),
            Output("value-max", "value"),
        ],
        [
            Input("color-range-slider", "value"),
            Input("value-min", "value"),
            Input("value-max", "value"),
        ],
        [
            State("color-range-slider", "min"),
            State("color-range-slider", "max"),
        ],
        prevent_initial_call=True,
    )
    def sync_color_range(selected_range, val_min, val_max, slider_min, slider_max):
        try:
            ctx = callback_context
            trigger = ctx.triggered[0]["prop_id"].split(".")[0] if ctx.triggered else ""

            if trigger == "color-range-slider":
                if not selected_range or len(selected_range) != 2:
                    return no_update, no_update, no_update, no_update, no_update
                next_range = [
                    _finite_positive_float(selected_range[0]),
                    _finite_positive_float(selected_range[1]),
                ]
                next_range = callbacks_utils.pretty_resistivity_range(
                    next_range[0],
                    next_range[1],
                )
                if next_range[0] >= next_range[1]:
                    return no_update, no_update, no_update, no_update, no_update
                return next_range, no_update, no_update, next_range[0], next_range[1]

            next_range = callbacks_utils.safe_slider_range(val_min, val_max)
            if next_range is None:
                return no_update, no_update, no_update, no_update, no_update
            next_range = [
                _finite_positive_float(next_range[0]),
                _finite_positive_float(next_range[1]),
            ]
            next_range = callbacks_utils.pretty_resistivity_range(
                next_range[0],
                next_range[1],
            )
            if next_range[0] >= next_range[1]:
                return no_update, no_update, no_update, no_update, no_update

            try:
                current_slider_min = _finite_positive_float(slider_min)
                current_slider_max = _finite_positive_float(slider_max)
            except (TypeError, ValueError):
                current_slider_min, current_slider_max = next_range
            next_slider_min = min(current_slider_min, next_range[0])
            next_slider_max = max(current_slider_max, next_range[1])
            return next_range, next_slider_min, next_slider_max, next_range[0], next_range[1]
        except (TypeError, ValueError) as exc:
            logger.exception("Color range update failed: %s", exc)
            return no_update, no_update, no_update, no_update, no_update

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
