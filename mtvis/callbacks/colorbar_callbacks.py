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

    @app.callback(
        Output("colorscale-stops", "data"),
        [Input("colorscale-name", "value"), Input("reset-nodes", "n_clicks")],
        State("colorscale-stops", "data"),
        prevent_initial_call=True,
    )
    def sync_stops_on_cmap_or_reset(cmap_name, _reset_clicks, stops):
        cmap = cmap_name or "rainbow_new"
        target = plotly_views.CMAP_DEFAULT_NODES.get(cmap, [0.0, 1.0])
        ctx = callback_context
        trigger = ctx.triggered[0]["prop_id"].split(".")[0] if ctx.triggered else ""
        if trigger == "reset-nodes":
            return target
        return plotly_views.remap_stops(stops, len(target))

    @app.callback(
        Output("colorbar-editor", "figure"),
        Input("colorscale-name", "value"),
        Input("invert-colors", "checked"),
        State("colorscale-stops", "data"),
    )
    def init_colorbar_editor(cmap_name, invert, stops):
        base = plotly_views.get_custom_color_map(cmap_name, nodes=stops, invert=invert)
        nodes = [point for point, _ in base]
        colors = [color for _, color in base]
        return plotly_views.make_colorbar_editor_figure(colors, nodes)

    @app.callback(
        Output("colorscale-stops", "data", allow_duplicate=True),
        Input("colorbar-editor", "relayoutData"),
        State("colorscale-stops", "data"),
        State("colorscale-name", "value"),
        prevent_initial_call=True,
    )
    def on_colorbar_drag(relayout, stops, cmap_name):
        if not relayout:
            raise dash.exceptions.PreventUpdate

        cmap = cmap_name or "rainbow_new"
        target = plotly_views.CMAP_DEFAULT_NODES.get(cmap, [0.0, 1.0])
        interior_len = len(target) - 2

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

        prev_full = plotly_views.remap_stops(stops, len(target))
        eps = max(1e-6, 1.0 / (5000 * max(1, interior_len)))
        full = prev_full.copy()

        for idx, new_x in moved.items():
            j = idx + 1
            left = full[j - 1]
            right = full[j + 1]
            full[j] = min(max(new_x, left + eps), right - eps)

        return full

    @app.callback(
        Output("colorbar-editor", "figure", allow_duplicate=True),
        Input("colorscale-stops", "data"),
        State("colorscale-name", "value"),
        State("invert-colors", "checked"),
        prevent_initial_call=True,
    )
    def refresh_editor(stops, cmap_name, invert):
        base = plotly_views.get_custom_color_map(cmap_name, nodes=stops, invert=invert)
        nodes = [point for point, _ in base]
        colors = [color for _, color in base]
        return plotly_views.make_colorbar_editor_figure(colors, nodes)
