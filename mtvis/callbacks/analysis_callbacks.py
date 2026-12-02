import csv
import io
import math
import re
from uuid import uuid4

import dash_mantine_components as dmc
from dash import Input, Output, State, ctx, dcc, html, no_update

from mtvis.callbacks.visualization_callbacks import _coerce_active_profile, _pick_profile_dataset
from mtvis.femtic_station_metadata import StationNames, station_label_patch
from mtvis.i18n import ACTIVE_LOCALES, message, message_source, message_text, render_message, translate
from mtvis.visualization_i18n import bound_text
from mtvis.layout.nrms_tab_layout import PLOTLY_RU_DICTIONARY, convergence_hint
from mtvis.layout.pseudo_section_tab_layout import _SETTINGS_PANEL_WIDTH
from mtvis.misfit_history import (
    DEFAULT_PERIOD_RTOL,
    DEFAULT_Q67_FRACTION,
    DEFAULT_Q75_FRACTION,
    GROUPINGS,
    compare_with_log,
    history_from_files,
    history_statistics,
    statistics_table_rows,
)
from mtvis.sections_plotting import (
    _profile_heatmap_viewport_from_relayout,
    create_misfit_history_figure,
    observed_panel_groups,
)

_CLEARED_BUILD_STATE = {"shown": None, "stale": False}


def _triggered_only_by_data_version() -> bool:
    return set(getattr(ctx, "triggered_prop_ids", None) or {}) == {"loaded-data-version.data"}


def _stale_note(button_key: str):
    return bound_text(message("p1.stale", button=message(button_key)),
                      f"stale-{button_key}", defer=True)


def _legend_sample(color, dash, with_marker, open_marker=False):
    """Curve sample of the header legend: the curve's dash pattern and marker."""
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)px\s*,\s*(\d+(?:\.\d+)?)px\s*", str(dash or ""))
    if match:
        on, off = float(match.group(1)), float(match.group(2))
    elif dash and dash != "solid":
        on, off = 5.0, 3.0
    else:
        on, off = None, None
    line_style = {"position": "absolute", "left": 0, "right": 0, "top": "4px", "height": "2px"}
    if on is None:
        line_style["background"] = color
    else:
        line_style["background"] = (
            f"repeating-linear-gradient(90deg, {color} 0 {on:g}px, transparent {on:g}px {on + off:g}px)"
        )
    parts = [html.Span(style=line_style)]
    if with_marker:
        parts.append(
            html.Span(
                style={
                    "position": "absolute",
                    "left": "10px",
                    "top": "2px",
                    "width": "6px",
                    "height": "6px",
                    "borderRadius": "50%",
                    "boxSizing": "border-box",
                    **({"border": f"1.5px solid {color}", "background": "white"} if open_marker else {"background": color}),
                }
            )
        )
    return html.Span(
        parts,
        style={"position": "relative", "display": "inline-block", "width": "26px", "height": "10px", "marginRight": "6px"},
    )


def _legend_label(meta, fallback, trace_index):
    """«before symbol after» with the source (obs/calc) stacked over the lower index."""
    parts = (meta or {}).get("legend_label") if isinstance(meta, dict) else None
    if not parts or len(parts) != 5:
        return html.Span(fallback)
    before, symbol, lower, after, upper = (str(part) for part in parts)
    source = {"obs": "vis.observed", "calc": "vis.modelled"}[upper]
    indices = html.Span(
        [bound_text(message(f"curves.source.{upper}"), f"curves-source-{trace_index}", title=message(source)),
         html.Span(lower or " ")],
        style={
            "display": "inline-flex",
            "flexDirection": "column",
            "fontSize": "0.72em",
            "lineHeight": 1.05,
            "marginLeft": "1px",
        },
    )
    return html.Span(
        [before, symbol, indices, after],
        style={"display": "inline-flex", "alignItems": "center", "whiteSpace": "pre"},
    )


# «Компоненты» controls of the curves tab, in the order of observed_panel_selection.
_OBSERVED_PANEL_INPUTS = (
    ("observed-curves-z-components", "value"),
    ("observed-curves-z-quantity", "value"),
    ("observed-curves-z-panels", "value"),
    ("observed-curves-induction-arrows", "checked"),
    ("observed-curves-tipper-curves", "checked"),
    ("observed-curves-w-components", "value"),
    ("observed-curves-w-parts", "value"),
    ("observed-curves-w-one-panel", "checked"),
    ("observed-curves-reim-one-panel", "checked"),
)
# «Масштаб» row id stem -> scale key of observed_panel_groups.
_OBSERVED_SCALE_ROWS = {
    "rho": "rho",
    "rho-diag": "rho_diag",
    "zmag": "magnitude",
    "zmag-diag": "magnitude_diag",
    "phase": "phase",
    "phase-diag": "phase_diag",
    "zreim": "z_reim",
    "zreim-diag": "z_reim_diag",
    "wreim": "w_reim",
    "arrow": "arrow",
}


def observed_panel_selection(
    z_components, z_quantity, z_panels, induction_arrows, tipper_curves, w_components, w_parts, w_one_panel,
    reim_one_panel,
):
    return {
        "z_components": list(z_components or []),
        "z_quantity": z_quantity or "rho",
        "z_panels": z_panels or "common",
        "induction_arrows": bool(induction_arrows),
        "tipper_curves": bool(tipper_curves),
        "w_components": list(w_components or []),
        "w_parts": list(w_parts or []),
        "w_one_panel": bool(w_one_panel),
        "reim_one_panel": bool(reim_one_panel),
    }


def _profile_hint(target):
    return dmc.Text(bound_text(message("p1.profile_hint"), target, defer=True),
                    size="sm", c="dimmed")


def _has_drawn_profile(active_profile) -> bool:
    return len(_coerce_active_profile(active_profile)["points"]) >= 2


def auto_build_action(
    *,
    button: bool,
    profile_changed: bool,
    data_changed: bool,
    tick_changed: bool,
    has_data: bool,
    has_drawn_profile: bool,
    auto_build: bool,
    build_state: dict | None,
) -> str:
    """What a profile figure (2D slice, pseudosections) does on a trigger.

    Returns "clear", "hint", "stale", "build" or "keep". ``build_state`` is the
    tab's store ``{"shown": None | "drawn" | "auto", "stale": bool}``; other
    triggers are display settings.
    """
    shown = (build_state or {}).get("shown")
    if not has_data:
        return "clear"
    if button:
        return "build"
    # The automatic profile (button without a drawn one) lives until the profile changes.
    if not has_drawn_profile and (shown != "auto" or profile_changed):
        return "hint"
    if profile_changed or data_changed:
        return "build" if auto_build else "stale"
    if tick_changed:
        stale = bool((build_state or {}).get("stale"))
        return "build" if auto_build and stale else "keep"
    # Display settings redraw the figure that is shown.
    return "build" if shown else "keep"


def _values_kept_by_identity(previous_keys, previous_values, keys) -> list[str]:
    """Keep stations by their original identities, independently of visible text."""
    previous_keys = previous_keys or {}
    value_by_key = {key: value for value, key in keys.items()}
    kept = []
    for value in previous_values or []:
        new_value = value_by_key.get(previous_keys.get(value))
        if new_value is not None and new_value not in kept:
            kept.append(new_value)
    return kept


def register_analysis_callbacks(
    app,
    logger,
    get_runtime_state,
    get_custom_color_map,
    create_profile_heatmap_plotly,
    estimate_profile_heatmap_max_depth,
    create_multiple_pseudo_sections_plotly,
    create_obs_curves_sections_plotly,
    create_inversion_rms_plotly,
    parse_modular_nlcg_log,
    parse_femtic_cnv,
    create_nlcg_log_figure,
    decode_uploaded_text,
    export_vertical_profile_at_station,
):
    def _visible_style(is_visible):
        return {} if is_visible else {"display": "none"}

    def _bounds_row_style(is_visible):
        # Row cells sit directly in the «от / до» grid.
        return {"display": "contents"} if is_visible else {"display": "none"}


    def _percent_width(value, default=100):
        try:
            width = int(value)
        except (TypeError, ValueError):
            width = default
        width = max(20, min(100, width))
        return f"{width}%"

    def _period_values_from_runtime_state():
        state = get_runtime_state()
        obs_data = state.get("obs_data")
        if obs_data is None or not getattr(obs_data, "stations", None):
            return []

        periods = set()
        for station in obs_data.stations:
            for frequency in getattr(station, "frequencies", []) or []:
                period = getattr(frequency, "period", None)
                if period is None:
                    continue
                try:
                    period_value = float(period)
                except (TypeError, ValueError):
                    continue
                if math.isfinite(period_value) and period_value > 0.0:
                    periods.add(period_value)

        return sorted(periods)

    def _period_label(period):
        return f"{period:.12g}"

    def _period_options_from_runtime_state():
        return [
            {"value": _period_label(period), "label": _period_label(period)}
            for period in _period_values_from_runtime_state()
        ]

    def _decade_options_from_runtime_state():
        decades = {}
        for period in _period_values_from_runtime_state():
            exponent = int(math.floor(math.log10(period)))
            decades.setdefault(exponent, []).append(period)

        options = []
        for exponent in sorted(decades):
            start = 10.0 ** exponent
            end = 10.0 ** (exponent + 1)
            options.append(
                {
                    "value": _period_label(start),
                    "label": f"{_period_label(start)} - {_period_label(end)}",
                }
            )
        return options

    def _percent_value(value, default=100, minimum=30, maximum=100):
        try:
            number = int(value)
        except (TypeError, ValueError):
            number = default
        return max(minimum, min(maximum, number))

    def _figure_height_px(value, default=780, minimum=280, maximum=4000):
        try:
            number = int(value)
        except (TypeError, ValueError):
            number = default
        return max(minimum, min(maximum, number))

    def _subplot_height_value(value, default=140, minimum=120, maximum=700):
        try:
            number = int(value)
        except (TypeError, ValueError):
            number = default
        return max(minimum, min(maximum, number))

    def _default_observed_layout_settings():
        return {
            "single": {"figure_width": 100, "subplot_height": 320},
            "compare": {"figure_width": 100, "subplot_height": 140},
            "grid": {"figure_width": 100, "subplot_height": 140},
        }

    def _normalized_observed_layout_settings(settings):
        defaults = _default_observed_layout_settings()
        if not isinstance(settings, dict):
            settings = {}
        normalized = {}
        for mode, mode_defaults in defaults.items():
            mode_settings = settings.get(mode, {})
            if not isinstance(mode_settings, dict):
                mode_settings = {}
            normalized[mode] = {
                "figure_width": _percent_value(
                    mode_settings.get("figure_width"),
                    default=mode_defaults["figure_width"],
                ),
                "subplot_height": _subplot_height_value(
                    mode_settings.get("subplot_height"),
                    default=mode_defaults["subplot_height"],
                ),
            }
        return normalized

    def _observed_curve_header(fig):
        meta = getattr(getattr(fig, "layout", None), "meta", None) or {}
        title = meta.get("observed_curves_title", "")
        title_binding = next((binding for binding in meta.get("slice_text_bindings", [])
                              if binding["path"] == ["layout", "meta", "observed_curves_title"]), None)
        title_children = title
        if title_binding:
            title_children = bound_text(message(title_binding["key"], **title_binding["params"]), "curves-header-title")
        legend_items = []
        seen_names = set()
        for index, trace in enumerate(getattr(fig, "data", []) or []):
            if not getattr(trace, "showlegend", False):
                continue
            name = str(getattr(trace, "name", "") or "").strip()
            if not name or name in seen_names:
                continue
            seen_names.add(name)
            line = getattr(trace, "line", None)
            color = getattr(line, "color", "#1f77b4") if line is not None else "#1f77b4"
            dash = getattr(line, "dash", "solid") if line is not None else "solid"
            with_marker = "markers" in str(getattr(trace, "mode", "") or "")
            trace_meta = getattr(trace, "meta", None)
            open_marker = isinstance(trace_meta, dict) and bool(trace_meta.get("open_marker"))
            legend_items.append(
                html.Div(
                    [
                        _legend_sample(color, dash, with_marker, open_marker),
                        _legend_label(trace_meta, name, index),
                    ],
                    style={
                        "display": "inline-flex",
                        "alignItems": "center",
                        "whiteSpace": "nowrap",
                        "fontSize": "13px",
                        "lineHeight": "18px",
                    },
                )
            )
        return html.Div(
            [
                html.Div(
                    title_children,
                    **{
                        "data-station-key": meta.get("station_title_key"),
                        "data-station-source": meta.get("station_label_source"),
                        "data-station-fallback": meta.get("station_title_fallback", title),
                    },
                    style={
                        "fontSize": "17px",
                        "lineHeight": "22px",
                        "fontWeight": 500,
                        "color": "#0f2f66",
                        "marginBottom": "4px",
                    },
                )
                if title
                else None,
                html.Div(
                    legend_items,
                    style={
                        "display": "flex",
                        "flexWrap": "wrap",
                        "gap": "4px 14px",
                        "alignItems": "center",
                        "marginBottom": "6px",
                    },
                )
                if legend_items
                else None,
            ],
            style={"padding": "0 0 2px 0"},
        )

    def _page_count_for_observed_curves(view_mode, selected_values, stations_per_page):
        state = get_runtime_state()
        obs_data = state["obs_data"]
        model_data = state["model_data"]
        primary_data = (
            obs_data
            if obs_data is not None and getattr(obs_data, "stations", None)
            else model_data
        )
        stations = getattr(primary_data, "stations", None) if primary_data is not None else None
        if not stations or view_mode == "single":
            return 1
        try:
            per_page = int(stations_per_page)
        except (TypeError, ValueError):
            per_page = 12
        per_page = max(1, per_page)
        if view_mode == "compare":
            count = len(selected_values or [])
            if count == 0:
                count = min(3, len(stations))
        else:
            count = len(stations)
        return max(1, (count + per_page - 1) // per_page)

    @app.callback(
        Output("slice-max-depth", "value"),
        [
            Input("loaded-grid-size-version", "data"),
        ],
    )
    def populate_slice_max_depth(_grid_size_version):
        # Grid-dependent: kept for a model of the same size.
        del _grid_size_version
        try:
            max_depth = estimate_profile_heatmap_max_depth()
        except Exception:
            logger.exception("Failed to estimate profile heatmap max depth")
            return no_update
        if max_depth is None:
            return no_update
        return round(float(max_depth), 1)

    @app.callback(
        Output("slice-raster-settings", "style"),
        [
            Input("loaded-data-version", "data"),
        ],
    )
    def toggle_slice_raster_settings(_data_version):
        # The raster size applies only to the FEMTIC tetra/DHexa section.
        dataset = get_runtime_state()["cache_dataset"]
        is_unstructured = dataset is not None and dataset.IsA("vtkUnstructuredGrid")
        return {} if is_unstructured else {"display": "none"}

    @app.callback(
        [
            Output("profile-heatmap-container", "children"),
            Output("profile-heatmap-viewport", "data"),
            Output("slice-auto-color-range", "data"),
            Output("slice-build-note", "children"),
            Output("slice-build-state", "data"),
        ],
        [
            Input("create-profile-heatmap-button", "n_clicks"),
            Input("slice-value-min", "value"),
            Input("slice-value-max", "value"),
            Input("slice-max-depth", "value"),
            Input("slice-hide-air-cells", "checked"),
            Input("slice-vertical-exaggeration", "value"),
            Input("slice-section-height", "value"),
            Input("slice-colorbar-length", "value"),
            Input("colorscale-stops", "data"),
            Input("colorscale-name", "value"),
            Input("invert-colors", "checked"),
            Input("profile-build-request", "data"),
            Input("slice-raster-width", "value"),
            Input("slice-raster-height", "value"),
            Input("slice-font-size", "value"),
            Input("slice-font-family", "value"),
            Input("slice-legend-layout", "value"),
            Input("slice-station-size", "value"),
            Input("slice-direction-show", "checked"),
            Input("slice-direction-left", "value"),
            Input("slice-direction-right", "value"),
            Input("profile-heatmap-graph", "relayoutData", allow_optional=True),
            Input("loaded-data-version", "data"),
            Input("slice-auto-build", "value"),
            Input("station-labels-version", "data"),
        ],
        State("active-profile-store", "data"),
        State("slice-build-state", "data"),
        State("profile-heatmap-viewport", "data"),
        State("slice-auto-color-range", "data"),
        State("profile-heatmap-container", "children"),
        State("ui-language", "value"),
    )
    def create_heatmap_callback(
        n_clicks,
        val_min,
        val_max,
        max_depth,
        hide_air_cells,
        vertical_exaggeration,
        section_height,
        colorbar_length,
        stops,
        cmap_name,
        invert,
        _profile_request,
        raster_width,
        raster_height,
        font_size,
        font_family,
        legend_layout,
        station_size,
        show_direction,
        direction_left,
        direction_right,
        relayout_data,
        _data_version,
        auto_build,
        _labels_version,
        active_profile,
        build_state,
        stored_viewport,
        stored_auto_range,
        current_children,
        locale="ru",
    ):
        unchanged = (no_update,)
        keep = (no_update, no_update, *unchanged, no_update, no_update)
        if set(ctx.triggered_prop_ids) == {"station-labels-version.data"}:
            return (
                station_label_patch(current_children, get_runtime_state()["station_names"]),
                *keep[1:],
            )

        # Resizes (the figure fit, the window) send relayoutData without axis
        # ranges: nothing to redraw, and the last zoom must stay in effect.
        # Dash may deliver such a resize together with another change (e.g. a
        # new profile): that one must still redraw.
        triggers = set(ctx.triggered_prop_ids)
        if "profile-heatmap-graph.relayoutData" in triggers:
            if _profile_heatmap_viewport_from_relayout(relayout_data) is not None:
                stored_viewport = relayout_data
            elif triggers == {"profile-heatmap-graph.relayoutData"}:
                return keep

        button = "create-profile-heatmap-button.n_clicks" in triggers and bool(n_clicks)
        has_drawn_profile = _has_drawn_profile(active_profile)
        action = auto_build_action(
            button=button,
            profile_changed="profile-build-request.data" in triggers,
            data_changed="loaded-data-version.data" in triggers,
            tick_changed="slice-auto-build.value" in triggers,
            has_data=get_runtime_state()["cache_dataset"] is not None,
            has_drawn_profile=has_drawn_profile,
            auto_build=bool(auto_build),
            build_state=build_state,
        )
        if action == "keep":
            return keep
        if action == "clear":
            # No model («Очистить данные»): the figure goes; the button says why.
            figure = dmc.Alert(bound_text(message("p1.slice.load"), "slice-message", defer=True), color="red") if button else ""
            return figure, None, *unchanged, "", _CLEARED_BUILD_STATE
        if action == "hint":
            return _profile_hint("slice-message"), None, *unchanged, "", _CLEARED_BUILD_STATE
        if action == "stale":
            shown = (build_state or {}).get("shown")
            return (
                no_update if shown else "",
                no_update,
                *unchanged,
                _stale_note("slice.build"),
                {"shown": shown, "stale": True},
            )
        built_state = {"shown": "drawn" if has_drawn_profile else "auto", "stale": False}

        # Empty field (None or "") = from the section. A non-positive value:
        # keep the current section while typing.
        val_min = None if val_min == "" else val_min
        val_max = None if val_max == "" else val_max
        if not all(
            value is None or (isinstance(value, (int, float)) and value > 0)
            for value in (val_min, val_max)
        ):
            if button:
                return dmc.Alert(
                    bound_text(message("p1.slice.positive"), "slice-message", defer=True),
                    color="red",
                ), no_update, *unchanged, no_update, no_update
            return keep

        try:
            logger.info(f"[Heatmap update] Min={val_min}, Max={val_max}")
            logger.info(f"[Heatmap update] Color nodes: {stops}")

            cmap = get_custom_color_map(
                cmap_name,  # empty name -> default scale
                nodes=stops,
                invert=bool(invert),
            )

            # A new profile or new data: the full section (the same grid keeps
            # the Plotly zoom through uirevision).
            if triggers & {
                "create-profile-heatmap-button.n_clicks",
                "slice-max-depth.value",
                "profile-build-request.data",
                "loaded-data-version.data",
                "slice-auto-build.value",
            }:
                stored_viewport = None

            # A zoomed section is rasterized over the visible part only: its
            # empty bounds come from the last full section, not from the zoom.
            color_range = [val_min, val_max]
            if stored_viewport is not None and stored_auto_range:
                color_range = [
                    stored_auto_range[0] if val_min is None else val_min,
                    stored_auto_range[1] if val_max is None else val_max,
                ]

            fig, status_msg = create_profile_heatmap_plotly(
                max_depth_auto=max_depth in (None, ""),
                max_depth=max_depth,
                color_range=color_range,
                colorscale=cmap,
                active_profile=active_profile,
                hide_air_cells=bool(hide_air_cells),
                # Empty exaggeration field: stretch the section over the panel.
                equal_axis_scale=vertical_exaggeration not in (None, ""),
                vertical_exaggeration=vertical_exaggeration,
                section_height=section_height,
                colorbar_length=colorbar_length,
                viewport=stored_viewport,
                raster_size=(raster_width, raster_height),
                font_size=font_size,
                font_family=font_family,
                legend_layout=legend_layout,
                station_size=station_size,
                show_direction=show_direction,
                direction_left=direction_left,
                direction_right=direction_right,
            )

            if fig is not None:
                from mtvis.slice_i18n import localize_slice_figure

                localize_slice_figure(fig, locale)
                auto_range = (fig.layout.meta or {}).get("autoColorRange")
                if auto_range:
                    auto_outputs = (auto_range,)
                else:
                    auto_outputs = unchanged
                return html.Div(
                    [
                        dcc.Graph(
                            id="profile-heatmap-graph",
                            figure=fig,
                            responsive=True,
                            config={
                                "locale": "ru",
                                "locales": {"ru": {"dictionary": PLOTLY_RU_DICTIONARY}},
                                "modeBarButtonsToRemove": ["select2d", "lasso2d"],
                                "toImageButtonOptions": {
                                    "format": "png",
                                    "filename": "profile_heatmap",
                                    "height": None,
                                    "width": None,
                                    "scale": 6,
                                }
                            },
                            style={"width": "100%", "height": "100%"},
                        )
                    ],
                    # A new colorbar orientation needs a fresh plot: Plotly.react
                    # does not redraw it cleanly in place.
                    key=f"profile-{fig.layout.uirevision}-{fig.data[0].colorbar.orientation}",
                    style={"width": "100%", "height": "100%"},
                ), stored_viewport, *auto_outputs, "", built_state
            return dmc.Alert(bound_text(message_source(status_msg), "slice-message", defer=True), color="red"), stored_viewport, *unchanged, "", built_state

        except Exception as error:
            return (
                dmc.Alert(bound_text(message("p1.error", error=message_source(error)), "slice-message", defer=True), color="red"),
                no_update,
                *unchanged,
                "",
                built_state,
            )

    # A profile edit reaches the 2D slice and pseudosections at once, a station
    # click (or undo) 1 s after the last one. Map zoom/pan rewrites the store
    # with the same profile: no request then.
    app.clientside_callback(
        """
        function(profile) {
            // Values only: clicks and the relayout handler order point keys differently.
            const key = JSON.stringify(profile ? [
                (profile.points || []).map(function (p) { return [p.x, p.y, p.name]; }),
                profile.corridor_width_km,
            ] : null);
            if (key === window._mtvisProfileBuildKey) {
                return;
            }
            window._mtvisProfileBuildKey = key;
            clearTimeout(window._mtvisProfileBuildTimer);
            const delay = profile && profile.edit === "click" ? 1000 : 0;
            window._mtvisProfileBuildTimer = setTimeout(function () {
                window.dash_clientside.set_props(
                    "profile-build-request", {data: {t: Date.now()}}
                );
            }, delay);
        }
        """,
        Input("active-profile-store", "data"),
        prevent_initial_call=True,
    )

    # Pseudosection build triggers, with the size of the figure panel: measured
    # when the tab is visible, else the last measured size, else estimated from
    # the window (the layout of pseudo_section_tab_layout).
    app.clientside_callback(
        """
        function(nClicks, profileRequest, dataVersion, autoBuild) {
            const reasons = window.dash_clientside.callback_context.triggered.map(
                function (item) { return item.prop_id; }
            );
            let size = null;
            const panel = document.getElementById("pseudo-tab-container-left");
            if (panel) {
                const style = window.getComputedStyle(panel);
                const width = Math.floor(
                    panel.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)
                );
                const height = Math.floor(
                    panel.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom)
                );
                if (width > 50 && height > 50) {
                    size = {width: width, height: height};
                    window._mtvisPseudoPanelSize = size;
                }
            }
            if (!size) {
                size = window._mtvisPseudoPanelSize;
            }
            if (!size) {
                const probe = document.createElement("div");
                probe.style.cssText = "position:absolute;visibility:hidden;overflow:scroll;width:100px;height:100px";
                document.body.appendChild(probe);
                const scrollbar = probe.offsetWidth - probe.clientWidth;
                probe.remove();
                size = {
                    width: Math.floor(window.innerWidth - __SETTINGS_WIDTH__ - 24 - scrollbar),
                    height: Math.floor(window.innerHeight - 42 - 24),
                };
            }
            return {reasons: reasons, width: size.width, height: size.height, t: Date.now()};
        }
        """.replace("__SETTINGS_WIDTH__", _SETTINGS_PANEL_WIDTH.removesuffix("px")),
        Output("pseudo-section-request", "data"),
        Input("create-pseudo-section-button", "n_clicks"),
        Input("profile-build-request", "data"),
        Input("loaded-data-version", "data"),
        Input("pseudo-auto-build", "value"),
        prevent_initial_call=True,
    )

    @app.callback(
        Output("pseudo-section-container", "children"),
        Output("pseudo-build-note", "children"),
        Output("pseudo-build-state", "data"),
        [
            Input("pseudo-section-request", "data"),
            Input("pseudo-misfit-mode", "value"),
            Input("rho-pseudo-min", "value"),
            Input("rho-pseudo-max", "value"),
            Input("phase-pseudo-min", "value"),
            Input("phase-pseudo-max", "value"),
            Input("rho-diff-pseudo-min", "value"),
            Input("rho-diff-pseudo-max", "value"),
            Input("phase-diff-pseudo-min", "value"),
            Input("phase-diff-pseudo-max", "value"),
            Input("pseudo-rms-averaging", "value"),
            Input("rms-min", "value"),
            Input("rms-max", "value"),
            Input("pseudo-direction-show", "checked"),
            Input("pseudo-direction-left", "value"),
            Input("pseudo-direction-right", "value"),
            Input("pseudo-font-family", "value"),
            Input("pseudo-font-size", "value"),
            Input("pseudo-title-font-size", "value"),
            Input("pseudo-figure-width", "value"),
            Input("pseudo-figure-height", "value"),
            Input("pseudo-rho-colorscale", "value"),
            Input("pseudo-rho-invert", "checked"),
            Input("pseudo-phase-colorscale", "value"),
            Input("pseudo-phase-invert", "checked"),
            Input("pseudo-residual-colorscale", "value"),
            Input("pseudo-residual-invert", "checked"),
            Input("station-labels-version", "data"),
        ],
        State("active-profile-store", "data"),
        State("pseudo-auto-build", "value"),
        State("pseudo-build-state", "data"),
        State("pseudo-section-container", "children"),
        State("ui-language", "value"),
    )
    def create_pseudo_section_callback(
        request,
        misfit_mode,
        rho_min,
        rho_max,
        phase_min,
        phase_max,
        rho_diff_min,
        rho_diff_max,
        phase_diff_min,
        phase_diff_max,
        rms_averaging,
        rms_min,
        rms_max,
        show_direction,
        direction_left,
        direction_right,
        font_family,
        font_size,
        title_font_size,
        figure_width,
        figure_height,
        rho_scale,
        rho_invert,
        phase_scale,
        phase_invert,
        residual_scale,
        residual_invert,
        _labels_version,
        active_profile,
        auto_build,
        build_state,
        current_children,
        locale,
    ):
        if set(ctx.triggered_prop_ids) == {"station-labels-version.data"}:
            return (
                station_label_patch(current_children, get_runtime_state()["station_names"]),
                no_update, no_update,
            )
        request = request if isinstance(request, dict) else {}
        # Profile, data and tick changes come through the request (with the panel size).
        reasons = (
            set(request.get("reasons") or [])
            if "pseudo-section-request.data" in set(ctx.triggered_prop_ids)
            else set()
        )
        button = "create-pseudo-section-button.n_clicks" in reasons
        state = get_runtime_state()
        model_data = state["model_data"]
        obs_data = state["obs_data"]
        has_drawn_profile = _has_drawn_profile(active_profile)
        action = auto_build_action(
            button=button,
            profile_changed="profile-build-request.data" in reasons,
            data_changed="loaded-data-version.data" in reasons,
            tick_changed="pseudo-auto-build.value" in reasons,
            has_data=model_data is not None and obs_data is not None,
            has_drawn_profile=has_drawn_profile,
            auto_build=bool(auto_build),
            build_state=build_state,
        )
        if action == "keep":
            return no_update, no_update, no_update
        if action == "clear":
            # Data removed: the figure goes; the «Построить» button says why.
            figure = dmc.Alert(bound_text(message("p1.pseudo.load"), "pseudo-message", defer=True), color="red") if button else ""
            return figure, "", _CLEARED_BUILD_STATE
        if action == "hint":
            return _profile_hint("pseudo-message"), "", _CLEARED_BUILD_STATE
        if action == "stale":
            shown = (build_state or {}).get("shown")
            return (
                no_update if shown else "",
                _stale_note("pseudo.build"),
                {"shown": shown, "stale": True},
            )
        built_state = {"shown": "drawn" if has_drawn_profile else "auto", "stale": False}

        color_ranges = {}
        for key, low, high in (
            ("rho", rho_min, rho_max),
            ("phase", phase_min, phase_max),
            ("rho_diff", rho_diff_min, rho_diff_max),
            ("phase_diff", phase_diff_min, phase_diff_max),
        ):
            if low not in (None, "") and high not in (None, ""):
                color_ranges[key] = [low, high]

        try:
            rms_params_to_plot = None
            if misfit_mode == "rms":
                params_to_plot = [
                    "rhoxy_o",
                    "rhoxy_m",
                    "rhoyx_o",
                    "rhoyx_m",
                    "phxy_o",
                    "phxy_m",
                    "phyx_o",
                    "phyx_m",
                    "rms_main",
                    "rms_add",
                ]
                rms_low = 0.0 if rms_min in (None, "") else float(rms_min)
                rms_high = 5.0 if rms_max in (None, "") else float(rms_max)
                if rms_high <= rms_low:
                    rms_high = rms_low + 1.0
                rms_params_to_plot = {
                    "is_mean": rms_averaging == "mean",
                    "rms_range": [rms_low, rms_high],
                }
            else:
                params_to_plot = [
                    "rhoxy_o",
                    "rhoxy_m",
                    "rhoxy_diff",
                    "rhoyx_o",
                    "rhoyx_m",
                    "rhoyx_diff",
                    "phxy_o",
                    "phxy_m",
                    "phxy_diff",
                    "phyx_o",
                    "phyx_m",
                    "phyx_diff",
                ]
            fig_pseudo_section, status_msg = create_multiple_pseudo_sections_plotly(
                model_data,
                obs_data,
                params_to_plot,
                color_ranges,
                rms_params_to_plot,
                active_profile=active_profile,
                show_direction=show_direction,
                direction_left=direction_left,
                direction_right=direction_right,
                font_family=font_family,
                font_size=font_size,
                title_font_size=title_font_size,
                figure_width=figure_width,
                figure_height=figure_height,
                container_width=request.get("width"),
                container_height=request.get("height"),
                rho_colorscale=get_custom_color_map(rho_scale, invert=bool(rho_invert)),
                phase_colorscale=get_custom_color_map(phase_scale, invert=bool(phase_invert)),
                residual_colorscale=get_custom_color_map(
                    residual_scale, invert=bool(residual_invert)
                ),
            )

            if fig_pseudo_section is None:
                return (
                    dmc.Alert(bound_text(message_source(status_msg), "pseudo-message", defer=True), color="red", style={"whiteSpace": "pre-line"}),
                    "",
                    built_state,
                )
            from mtvis.slice_i18n import localize_slice_figure

            localize_slice_figure(fig_pseudo_section, locale)
            graph = dcc.Graph(
                id="pseudo-section-graph",
                figure=fig_pseudo_section,
                responsive=False,
                style={
                    "width": f"{fig_pseudo_section.layout.width}px",
                    "height": f"{fig_pseudo_section.layout.height}px",
                },
                config={
                    "locale": "ru",
                    "locales": {"ru": {"dictionary": PLOTLY_RU_DICTIONARY}},
                    "modeBarButtonsToRemove": ["select2d", "lasso2d"],
                    "toImageButtonOptions": {
                        "format": "png",
                        "filename": "mt_pseudo_sections_combined",
                        "width": None,
                        "height": None,
                        "scale": 6,
                    },
                },
            )
            # Only warnings are shown; a successful build needs no message.
            if not status_msg:
                return graph, "", built_state
            # Below the figure, so that the figure keeps the panel height.
            return html.Div(
                [
                    graph,
                    dmc.Alert(
                        bound_text(message_source(status_msg), "pseudo-message", defer=True),
                        color="yellow",
                        style={"marginTop": "12px", "whiteSpace": "pre-line"},
                    ),
                ]
            ), "", built_state

        except Exception as error:
            return dmc.Alert(bound_text(message("p1.error", error=message_source(error)), "pseudo-message", defer=True), color="red"), "", built_state

    @app.callback(
        [
            Output("pseudo-residual-ranges", "style"),
            Output("pseudo-rms-settings", "style"),
        ],
        Input("pseudo-misfit-mode", "value"),
    )
    def pseudo_section_inputs_visibility(misfit_mode):
        hidden = {"display": "none"}
        if misfit_mode == "rms":
            return hidden, {}
        return {}, hidden

    @app.callback(
        [
            Output("observed-curves-scale-section", "style"),
            Output("observed-curves-station-select-col", "style"),
            Output("observed-curves-station-multiselect-col", "style"),
            Output("observed-curves-columns-col", "style"),
            Output("observed-curves-stations-per-page-col", "style"),
            Output("observed-curves-page-col", "style"),
            Output("observed-curves-period-range-fields", "style"),
            Output("observed-curves-y-range-include-ci-col", "style"),
            Output("observed-curves-y-range-fields", "style"),
            *[Output(f"observed-curves-{row}-row", "style") for row in _OBSERVED_SCALE_ROWS],
            Output("observed-curves-arrow-settings", "style"),
            Output("observed-curves-tipper-curves-settings", "style"),
            Output("observed-curves-w-one-panel-col", "style"),
            Output("observed-curves-reim-one-panel-col", "style"),
        ],
        [
            Input("observed-curves-view-mode", "value"),
            Input("observed-curves-common-period-range", "checked"),
            Input("observed-curves-common-y-range", "checked"),
            *[Input(component_id, prop) for component_id, prop in _OBSERVED_PANEL_INPUTS],
        ],
    )
    def observed_curve_control_visibility(
        view_mode,
        common_period_range,
        common_y_range,
        *panel_values,
    ):
        is_single = view_mode == "single"
        is_selected = view_mode == "compare"
        is_grid_like = view_mode in {"compare", "grid"}
        show_common_period_fields = is_grid_like and bool(common_period_range)
        show_common_y_fields = is_grid_like and bool(common_y_range)

        selection = observed_panel_selection(*panel_values)
        scale_keys = {group["scale_key"] for group in observed_panel_groups(selection)}

        return [
            _visible_style(is_grid_like),
            _visible_style(is_single),
            _visible_style(is_selected),
            _visible_style(is_grid_like),
            _visible_style(is_grid_like),
            _visible_style(is_grid_like),
            _visible_style(show_common_period_fields),
            _visible_style(show_common_y_fields),
            _visible_style(show_common_y_fields),
            *[_bounds_row_style(scale_key in scale_keys) for scale_key in _OBSERVED_SCALE_ROWS.values()],
            _visible_style(selection["induction_arrows"]),
            _visible_style(selection["tipper_curves"]),
            _visible_style(selection["tipper_curves"] and len(selection["w_components"]) == 2),
            _visible_style(selection["z_quantity"] == "reim" or selection["tipper_curves"]),
        ]

    @app.callback(
        Output("observed-curves-layout-settings-store", "data"),
        [
            Input("observed-curves-figure-width", "value"),
            Input("observed-curves-subplot-height", "value"),
        ],
        [
            State("observed-curves-view-mode", "value"),
            State("observed-curves-layout-settings-store", "data"),
        ],
    )
    def save_observed_curve_layout_settings(figure_width, subplot_height, view_mode, settings):
        settings = _normalized_observed_layout_settings(settings)
        view_mode = view_mode if view_mode in settings else "grid"
        settings[view_mode] = {
            "figure_width": _percent_value(figure_width, default=settings[view_mode]["figure_width"]),
            "subplot_height": _subplot_height_value(subplot_height, default=settings[view_mode]["subplot_height"]),
        }
        return settings

    @app.callback(
        [
            Output("observed-curves-figure-width", "value"),
            Output("observed-curves-subplot-height", "value"),
        ],
        Input("observed-curves-view-mode", "value"),
        State("observed-curves-layout-settings-store", "data"),
    )
    def load_observed_curve_layout_settings(view_mode, settings):
        settings = _normalized_observed_layout_settings(settings)
        view_mode = view_mode if view_mode in settings else "grid"
        mode_settings = settings[view_mode]
        return mode_settings["figure_width"], mode_settings["subplot_height"]

    @app.callback(
        [
            Output("observed-curves-page", "max"),
            Output("observed-curves-page", "value"),
        ],
        [
            Input("observed-curves-view-mode", "value"),
            Input("observed-curves-station-multiselect", "value"),
            Input("observed-curves-stations-per-page", "value"),
            Input("loaded-data-version", "data"),
        ],
        State("observed-curves-page", "value"),
    )
    def update_observed_curve_page_max(
        view_mode,
        selected_values,
        stations_per_page,
        data_version,
        page_value,
    ):
        del data_version
        page_count = _page_count_for_observed_curves(view_mode, selected_values, stations_per_page)
        try:
            page_value = int(page_value)
        except (TypeError, ValueError):
            page_value = 1
        return page_count, max(1, min(page_value, page_count))

    @app.callback(
        Output("observed-curves-section", "children"),
        Output("observed-curves-outdated", "data"),
        [
            Input("main-tabs", "value"),
            Input("observed-curves-view-mode", "value"),
            Input("observed-curves-show-observed", "checked"),
            Input("observed-curves-show-modelled", "checked"),
            Input("observed-curves-station-select", "value"),
            Input("observed-curves-station-multiselect", "value"),
            Input("observed-curves-subplot-height", "value"),
            Input("observed-curves-columns", "value"),
            Input("observed-curves-font-size", "value"),
            Input("observed-curves-line-width", "value"),
            Input("observed-curves-marker-size", "value"),
            Input("observed-curves-frame-width", "value"),
            Input("observed-curves-stations-per-page", "value"),
            Input("observed-curves-page", "value"),
            Input("observed-curves-show-ci", "checked"),
            Input("observed-curves-figure-width", "value"),
            Input("observed-curves-exponent-format", "value"),
            Input("observed-curves-common-period-range", "checked"),
            Input("observed-curves-period-min", "value"),
            Input("observed-curves-period-max", "value"),
            Input("observed-curves-common-y-range", "checked"),
            Input("observed-curves-y-range-include-ci", "checked"),
            Input("observed-curves-arrow-convention", "value"),
            Input("observed-curves-arrow-period-step", "value"),
            Input("loaded-data-version", "data"),
            Input("station-labels-version", "data"),
            *[Input(component_id, prop) for component_id, prop in _OBSERVED_PANEL_INPUTS],
            # Bounds of the «Масштаб» rows: min, max (|W| has max only).
            *[
                Input(f"observed-curves-{row}-{bound}", "value")
                for row in _OBSERVED_SCALE_ROWS
                for bound in (("max",) if row == "arrow" else ("min", "max"))
            ],
        ],
        State("observed-curves-outdated", "data"),
        State("observed-curves-section", "children"),
    )
    def create_obs_curves_section_callback(
        active_tab,
        view_mode,
        show_observed,
        show_modelled,
        station_value,
        station_values,
        subplot_height,
        n_columns,
        font_size,
        line_width,
        marker_size,
        frame_width,
        stations_per_page,
        page,
        show_ci,
        figure_width,
        exponent_format,
        common_period_range,
        period_min,
        period_max,
        common_y_range,
        y_range_include_ci,
        arrow_convention,
        arrow_period_step,
        data_version,
        _labels_version,
        *values,
    ):
        del data_version
        if set(ctx.triggered_prop_ids) == {"station-labels-version.data"}:
            return (
                station_label_patch(values[-1], get_runtime_state()["station_names"]),
                no_update,
            )
        panel_count = len(_OBSERVED_PANEL_INPUTS)
        panel_selection = observed_panel_selection(*values[:panel_count])
        bounds = iter(values[panel_count:-2])
        outdated = values[-2]
        y_manual_ranges = {
            scale_key: (None if row == "arrow" else next(bounds), next(bounds))
            for row, scale_key in _OBSERVED_SCALE_ROWS.items()
        }

        # Built only while the tab is visible; changes meanwhile wait for its opening.
        tab_switch_only = set(ctx.triggered_prop_ids) == {"main-tabs.value"}
        if active_tab != "observed-curves":
            return no_update, (no_update if tab_switch_only else True)
        if tab_switch_only and not outdated:
            return no_update, no_update

        state = get_runtime_state()
        obs_data = state["obs_data"]
        model_data = state["model_data"]
        has_obs = obs_data is not None and bool(getattr(obs_data, "stations", None))
        has_model = model_data is not None and bool(getattr(model_data, "stations", None))
        if not has_obs and not has_model:
            return dmc.Text(bound_text(message("curves.hint", tab=message("tabs.visualization")),
                                       "curves-status"), size="sm", c="dimmed"), False
        if not observed_panel_groups(panel_selection):
            return dmc.Text(bound_text(message("curves.no_components"), "curves-status"),
                            size="sm", c="dimmed"), False

        try:
            fig_pseudo_section = create_obs_curves_sections_plotly(
                obs_data,
                n_columns=n_columns,
                model_data=model_data,
                view_mode=view_mode,
                panel_selection=panel_selection,
                show_observed=show_observed,
                show_modelled=show_modelled,
                selected_station=station_value,
                selected_stations=station_values,
                subplot_height=subplot_height,
                font_size=font_size,
                line_width=line_width,
                marker_size=marker_size,
                frame_width=frame_width,
                stations_per_page=stations_per_page,
                page=page,
                show_confidence_intervals=show_ci,
                exponent_format=exponent_format,
                common_period_range=common_period_range,
                period_min=period_min,
                period_max=period_max,
                common_y_range=common_y_range,
                y_range_include_ci=y_range_include_ci,
                y_manual_ranges=y_manual_ranges,
                arrow_convention=arrow_convention,
                arrow_period_step=arrow_period_step,
            )

            if fig_pseudo_section is not None:
                graph_width = _percent_value(figure_width)
                # A new build resets the view as before. Text patches keep this revision.
                if fig_pseudo_section.layout.uirevision is None:
                    fig_pseudo_section.update_layout(uirevision=uuid4().hex)
                return html.Div(
                    [
                        _observed_curve_header(fig_pseudo_section),
                        dcc.Graph(
                            id="observed-curves-graph",
                            figure=fig_pseudo_section,
                            responsive=True,
                            style={
                                "width": f"{graph_width}%",
                                "height": f"{fig_pseudo_section.layout.height}px",
                                "marginLeft": "auto",
                                "marginRight": "auto",
                            },
                            config={
                                "locale": "ru",
                                "locales": {"ru": {"dictionary": PLOTLY_RU_DICTIONARY}},
                                "modeBarButtonsToRemove": ["select2d", "lasso2d"],
                                "toImageButtonOptions": {
                                    "format": "png",
                                    "filename": "mt_observed_section",
                                    "width": None,
                                    "height": None,
                                    "scale": 6,
                                },
                            },
                        )
                    ]
                ), False
            return dmc.Alert(
                bound_text(message("curves.empty"), "curves-status"), color="red"
            ), False

        except Exception as error:
            return dmc.Alert(bound_text(message("p1.error", error=message_source(error)),
                                        "curves-status"), color="red"), False

    @app.callback(
        Output("observed-curves-png-row", "style"),
        Input("observed-curves-section", "children"),
    )
    def update_observed_curves_png_row(children):
        # Built curves come as a Div (header + graph); hints and errors do not.
        return _visible_style(isinstance(children, dict) and children.get("type") == "Div")

    @app.callback(
        [
            Output("observed-curves-station-select", "data"),
            Output("observed-curves-station-select", "value"),
            Output("observed-curves-station-multiselect", "data"),
            Output("observed-curves-station-multiselect", "value"),
            Output("observed-curves-station-identities", "data"),
            Output("observed-curves-station-option-messages", "data"),
        ],
        [
            Input("loaded-data-version", "data"),
            Input("station-labels-version", "data"),
        ],
        [
            State("observed-curves-station-select", "value"),
            State("observed-curves-station-multiselect", "value"),
            State("observed-curves-station-identities", "data"),
        ],
    )
    def refresh_observed_station_options(
        data_version,
        _labels_version,
        previous_value,
        previous_values,
        previous_keys,
    ):
        del data_version

        state = get_runtime_state()
        obs_data = state["obs_data"]
        model_data = state["model_data"]
        primary_data = (
            obs_data
            if obs_data is not None and getattr(obs_data, "stations", None)
            else model_data
        )
        if primary_data is None or not getattr(primary_data, "stations", None):
            return [], None, [], [], {}, {}

        names = state.get("station_names", StationNames())
        labels = names.option_labels(primary_data.stations)
        keys = {str(index): names.key(station) or str(station.name)
                for index, station in enumerate(primary_data.stations)}
        options = []
        option_messages = {}
        for index, station in enumerate(primary_data.stations):
            value = str(index)
            label = labels[index]
            if not label.strip():
                source = message("curves.station_fallback", site=message("site"), number=index + 1)
                option_messages[value] = {locale: render_message(source, locale) for locale in ACTIVE_LOCALES}
                label = option_messages[value]["ru"]
            options.append({"value": value, "label": label})
        default_value = options[0]["value"] if options else None
        default_values = [option["value"] for option in options[: min(3, len(options))]]
        # Values remain indices; a separate map survives label changes and reordering.
        kept_value = next(
            iter(_values_kept_by_identity(previous_keys, [previous_value], keys)), None
        )
        kept_values = _values_kept_by_identity(previous_keys, previous_values, keys)
        label_only = set(ctx.triggered_prop_ids) == {"station-labels-version.data"}
        return (
            options,
            no_update if label_only else (kept_value if kept_value is not None else default_value),
            options,
            no_update if label_only else (kept_values or default_values),
            keys,
            option_messages,
        )

    @app.callback(
        [
            Output("inversion-rms-map-period-col", "style"),
            Output("inversion-rms-map-period-index-col", "style"),
        ],
        Input("inversion-rms-map-period-mode", "value"),
    )
    def update_rms_map_period_controls_visibility(period_mode):
        visible = _visible_style(period_mode in ("period", "decade"))
        return visible, visible

    @app.callback(
        [
            Output("inversion-rms-colorscale-col", "style"),
            Output("inversion-rms-map-settings", "style"),
            Output("inversion-rms-period-settings", "style"),
            Output("inversion-rms-station-settings", "style"),
            Output("inversion-rms-map-component-col", "style"),
            Output("inversion-rms-map-symbol-settings", "style"),
            Output("inversion-rms-map-bubble-settings", "style"),
        ],
        [
            Input("inversion-rms-panels", "value"),
            Input("inversion-rms-map-render-mode", "value"),
        ],
    )
    def update_rms_settings_visibility(panels, render_mode):
        # No panel ticked draws all three (create_inversion_rms_plotly).
        panels = panels or ["map", "period", "station"]
        has_map = "map" in panels
        return (
            _visible_style(has_map),
            _visible_style(has_map),
            _visible_style("period" in panels),
            _visible_style("station" in panels),
            _visible_style(render_mode == "component_bubbles"),
            _visible_style(render_mode == "offset_symbols"),
            _visible_style(render_mode != "offset_symbols"),
        )

    @app.callback(
        Output("nlcg-log-label-by-alpha-col", "style"),
        Input("nlcg-log-upload", "filename"),
    )
    def update_nlcg_alpha_visibility(filenames):
        names = filenames if isinstance(filenames, list) else [filenames]
        return _visible_style(any((name or "").lower().endswith(".cnv") for name in names))

    @app.callback(
        [
            Output("inversion-rms-map-period", "data"),
            Output("inversion-rms-map-period", "value"),
            Output("inversion-rms-map-period-index", "max"),
        ],
        [
            Input("main-tabs", "value"),
            Input("loaded-data-version", "data"),
            Input("inversion-rms-map-period-mode", "value"),
            Input("inversion-rms-map-period-index", "value"),
        ],
        [
            State("inversion-rms-map-period", "value"),
            State("inversion-rms-map-period", "data"),
        ],
    )
    def update_rms_map_period_options(
        active_tab,
        _data_version,
        period_mode,
        period_index,
        current_value,
        current_data,
    ):
        if active_tab != "nrms":
            if ctx.triggered_id == "loaded-data-version":
                return [], None, 1
            return no_update, no_update, no_update
        if ctx.triggered_id == "main-tabs" and (period_mode == "all" or current_data):
            return no_update, no_update, no_update

        if period_mode == "all":
            return [], None, 1
        if period_mode == "decade":
            options = _decade_options_from_runtime_state()
        else:
            options = _period_options_from_runtime_state()
        if not options:
            return [], None, 1

        values = [option["value"] for option in options]
        selected = current_value if current_value in values else values[0]
        try:
            index = int(period_index or 1) - 1
        except (TypeError, ValueError):
            index = 0
        if 0 <= index < len(values):
            selected = values[index]
        return options, selected, len(values)

    def _rms_map_graph_style(map_fig, width_percent):
        size = map_fig.layout.meta["rmsMapSize"]
        slope, offset = float(size["a"]), float(size["b"])
        # Height follows the width (equal x/y scale, no empty margins); a map taller
        # than the window gets narrower instead. cqw: the figures block width.
        width = f"min({width_percent}cqw, (100vh - 70px - ({offset:.1f}px)) / {slope:.6f})"
        return {
            "width": width,
            "height": f"calc({width} * {slope:.6f} + ({offset:.1f}px))",
            "minHeight": "240px",
            "marginLeft": "auto",
            "marginRight": "auto",
        }

    def _rms_alert(source, color):
        return dmc.Alert(bound_text(source, "nrms-status", defer=True), color=color)

    @app.callback(
        Output("rms-analysis-message", "children"),
        Output("inversion-rms-map-graph", "figure"),
        Output("inversion-rms-map-graph", "style"),
        Output("inversion-rms-side-graph", "figure"),
        Output("inversion-rms-side-graph", "style"),
        Output("inversion-rms-map-png-row", "style"),
        Output("inversion-rms-side-png-row", "style"),
        [
            Input("main-tabs", "value"),
            Input("loaded-data-version", "data"),
            Input("inversion-rms-min", "value"),
            Input("inversion-rms-max", "value"),
            Input("inversion-rms-show-station-labels", "checked"),
            Input("inversion-rms-figure-width", "value"),
            Input("inversion-rms-figure-height", "value"),
            Input("inversion-rms-map-symbol-size", "value"),
            Input("inversion-rms-map-symbol-spacing", "value"),
            Input("inversion-rms-colorscale", "value"),
            Input("inversion-rms-panels", "value"),
            Input("inversion-rms-exponent-format", "value"),
            Input("inversion-rms-summary-mode", "value"),
            Input("inversion-rms-map-period-mode", "value"),
            Input("inversion-rms-map-period", "value"),
            Input("inversion-rms-map-period-index", "value"),
            Input("inversion-rms-period-aggregation", "value"),
            Input("inversion-rms-map-render-mode", "value"),
            Input("inversion-rms-map-component", "value"),
            Input("inversion-rms-map-bubble-radius", "value"),
            Input("inversion-rms-map-bubble-opacity", "value"),
            Input("inversion-rms-map-bubble-line-width", "value"),
            Input("inversion-rms-font-family", "value"),
            Input("inversion-rms-font-size", "value"),
            Input("station-labels-version", "data"),
        ],
        [
            State("inversion-rms-map-graph", "figure"),
            State("inversion-rms-side-graph", "figure"),
        ],
    )
    def create_rms_section_callback(
        active_tab,
        _data_version,
        rms_min,
        rms_max,
        show_station_labels,
        figure_width,
        figure_height,
        map_symbol_size,
        map_symbol_spacing,
        colorscale,
        panels,
        exponent_format,
        summary_mode,
        map_period_mode,
        map_period,
        map_period_index,
        period_aggregation,
        map_render_mode,
        map_component,
        map_bubble_radius,
        map_bubble_opacity,
        map_bubble_line_width,
        font_family,
        font_size,
        _labels_version,
        current_map_fig,
        current_side_fig,
    ):
        if set(ctx.triggered_prop_ids) == {"station-labels-version.data"}:
            names = get_runtime_state()["station_names"]
            return (
                no_update, station_label_patch(current_map_fig, names), no_update,
                station_label_patch(current_side_fig, names), no_update, no_update, no_update,
            )
        hidden = {"display": "none"}
        cleared = ("", {}, hidden, {}, hidden, hidden, hidden)
        has_existing_figure = any(
            isinstance(figure, dict) and bool(figure.get("data"))
            for figure in (current_map_fig, current_side_fig)
        )
        if active_tab != "nrms":
            if ctx.triggered_id == "loaded-data-version":
                return cleared
            return (no_update,) * len(cleared)
        if ctx.triggered_id == "main-tabs" and has_existing_figure:
            return (no_update,) * len(cleared)

        state = get_runtime_state()
        obs_data = state["obs_data"]
        model_data = state["model_data"]
        if obs_data is None or not getattr(obs_data, "stations", None):
            return (_rms_alert(message("nrms.load_obs"), "gray"), *cleared[1:])
        if model_data is None or not getattr(model_data, "stations", None):
            return (_rms_alert(message("nrms.load_model"), "gray"), *cleared[1:])

        selected_panels = panels or ["map", "period", "station"]
        chart_panels = [panel for panel in selected_panels if panel in {"period", "station"}]
        graph_width = _percent_value(figure_width)
        figure_kwargs = dict(
            rms_min=rms_min,
            rms_max=rms_max,
            show_station_labels=show_station_labels,
            figure_height=figure_height,
            map_symbol_size=map_symbol_size,
            map_symbol_spacing=map_symbol_spacing,
            colorscale=colorscale,
            exponent_format=exponent_format,
            station_summary_mode=summary_mode,
            map_period_mode=map_period_mode,
            map_period=map_period,
            map_period_index=map_period_index,
            period_aggregation=period_aggregation,
            map_render_mode=map_render_mode,
            map_component=map_component,
            map_bubble_radius=map_bubble_radius,
            map_bubble_opacity=map_bubble_opacity,
            map_bubble_line_width=map_bubble_line_width,
            font_family=font_family,
            font_size=font_size,
        )
        try:
            notice = None
            map_fig, map_style = {}, hidden
            if "map" in selected_panels:
                map_fig = create_inversion_rms_plotly(obs_data, model_data, selected_panels=["map"], **figure_kwargs)
                if map_fig is None:
                    return (_rms_alert(message("nrms.no_matching_stations"), "red"), *cleared[1:])
                map_style = _rms_map_graph_style(map_fig, graph_width)
                notice = map_fig.layout.meta.get("nrms_notice")
            side_fig, side_style = {}, hidden
            if chart_panels:
                side_fig = create_inversion_rms_plotly(obs_data, model_data, selected_panels=chart_panels, **figure_kwargs)
                if side_fig is None:
                    return (_rms_alert(message("nrms.no_matching_stations"), "red"), *cleared[1:])
                notice = notice or side_fig.layout.meta.get("nrms_notice")
                side_style = {
                    "width": f"{graph_width}%",
                    "height": f"{_figure_height_px(figure_height, default=400, minimum=200)}px",
                    "marginLeft": "auto",
                    "marginRight": "auto",
                    "marginTop": "12px",
                }
            return (
                _rms_alert(notice, "gray") if notice else "",
                map_fig,
                map_style,
                side_fig,
                side_style,
                _visible_style(map_style is not hidden),
                _visible_style(side_style is not hidden),
            )
        except Exception as error:
            return (_rms_alert(message("p1.error", error=error), "red"), *cleared[1:])

    # «Сохранить PNG» under the nRMS figures: the figure as shown, times the scale.
    for prefix, filename in (
        ("inversion-rms-map", "mt_inversion_rms_map"),
        ("inversion-rms-side", "mt_inversion_rms_panels"),
        ("nlcg-log", "convergence_history"),
        ("misfit-history", "misfit_history"),
        ("observed-curves", "mt_observed_section"),
    ):
        app.clientside_callback(
            """
            async function(nClicks, scale) {
                if (!nClicks) return window.dash_clientside.no_update;
                const graph = document.querySelector("#%s-graph .js-plotly-plot");
                if (!graph?._fullLayout) return {key: "vis.png_no_plot"};
                const width = graph._fullLayout.width;
                const height = graph._fullLayout.height;
                scale = Number(scale) || 3;
                try {
                    await window.Plotly.downloadImage(graph, {
                        format: "png", filename: "%s", width, height, scale,
                    });
                    return {key: "vis.png_saved", params: {
                        width: Math.round(width * scale), height: Math.round(height * scale),
                    }};
                } catch (error) {
                    console.error("Plotly PNG export failed", error);
                    return {key: "vis.png_failure"};
                }
            }
            """
            % (prefix, filename),
            Output(f"{prefix}-png-source", "data"),
            Input(f"{prefix}-png-button", "n_clicks"),
            State(f"{prefix}-png-scale", "value"),
            prevent_initial_call=True,
        )

    @app.callback(
        [
            Output("nlcg-log-section", "children"),
            Output("nlcg-log-graph", "figure"),
            Output("nlcg-log-graph", "style"),
            Output("nlcg-log-png-row", "style"),
        ],
        [
            Input("nlcg-log-upload", "contents"),
            Input("nlcg-log-upload", "filename"),
            Input("nlcg-log-figure-width", "value"),
            Input("nlcg-log-figure-height", "value"),
            Input("nlcg-log-show-only-nrms", "checked"),
            Input("nlcg-log-label-by-alpha", "checked"),
            Input("nlcg-log-font-family", "value"),
            Input("nlcg-log-font-size", "value"),
            Input("nlcg-log-line-width", "value"),
            Input("nlcg-log-marker-size", "value"),
            Input("nlcg-log-exponent-format", "value"),
            Input("loaded-data-version", "data"),
        ],
    )
    def create_nlcg_log_section_callback(
        contents,
        filename,
        figure_width,
        figure_height,
        show_only_nrms,
        label_by_alpha,
        font_family,
        font_size,
        line_width,
        marker_size,
        exponent_format,
        _data_version,
    ):
        if _triggered_only_by_data_version():
            # Data removal clears the log by emptying the upload contents.
            return no_update, no_update, no_update, no_update
        hidden = {"display": "none"}
        if not contents:
            return convergence_hint("convergence.hint", "nlcg-log-hint"), {}, hidden, hidden

        def failed(key, **params):
            return dmc.Alert(bound_text(message(key, **params), "nlcg-log-error"), color="red"), {}, hidden, hidden

        try:
            content_items = contents if isinstance(contents, list) else [contents]
            filename_items = filename if isinstance(filename, list) else [filename]
            filename_items = filename_items + [None] * (len(content_items) - len(filename_items))

            file_types = []
            for item_name in filename_items[: len(content_items)]:
                lower_name = (item_name or "").lower()
                file_types.append("cnv" if lower_name.endswith(".cnv") else "log")
            if len(set(file_types)) > 1:
                return failed("convergence.mixed")

            convergence_files = []
            source_type = file_types[0] if file_types else "log"
            for content_item, item_name in zip(content_items, filename_items):
                text_item = decode_uploaded_text(content_item)
                iterations_item = (
                    parse_femtic_cnv(text_item)
                    if source_type == "cnv"
                    else parse_modular_nlcg_log(text_item, include_events=True)
                )
                if not any(row.get("event") in {None, "start", "accepted"} for row in iterations_item):
                    return failed(
                        "convergence.no_iterations",
                        filename=item_name or message("convergence.uploaded_file", suffix=""),
                    )
                alpha_values = [
                    row.get("alpha")
                    for row in iterations_item
                    if source_type == "cnv" and row.get("alpha") is not None
                ]
                alpha_label = None
                if alpha_values:
                    alpha_label = f"α = {float(alpha_values[0]):.6g}"
                convergence_files.append(
                    {
                        "filename": item_name or "uploaded file",
                        "label": item_name or "uploaded file",
                        "label_source": None if item_name else message("convergence.uploaded_file", suffix=""),
                        "alpha_label": alpha_label,
                        "source_type": source_type,
                        "iterations": iterations_item,
                    }
                )

            if source_type == "cnv" and label_by_alpha:
                used_labels = {}
                for file_info in convergence_files:
                    base_label = file_info.get("alpha_label") or file_info["filename"]
                    count = used_labels.get(base_label, 0) + 1
                    used_labels[base_label] = count
                    file_info["label"] = (
                        f"{base_label} ({count})" if count > 1 else base_label
                    )
                    if file_info.get("alpha_label"):
                        file_info["label_source"] = None
                    elif file_info.get("label_source") and count > 1:
                        file_info["label_source"] = message("convergence.uploaded_file", suffix=f" ({count})")
        except Exception as error:
            return failed("convergence.read_error", details=message_source(error))

        height = _figure_height_px(figure_height, maximum=3000)
        try:
            fig = create_nlcg_log_figure(
                convergence_files,
                figure_height=height,
                show_only_nrms=show_only_nrms,
                font_family=font_family,
                font_size=font_size,
                line_width=line_width,
                marker_size=marker_size,
                exponent_format=exponent_format,
            )
        except Exception as error:
            return failed("convergence.plot_error", details=message_source(error))
        if fig is None or not fig.data:
            return failed("convergence.build_error")
        if fig.layout.uirevision is None:
            fig.update_layout(uirevision=uuid4().hex)

        last_rms = next(row.get("rms") for row in reversed(convergence_files[-1]["iterations"])
                        if row.get("event") in {None, "start", "accepted"})
        iteration_count = sum(row.get("event") in {None, "accepted"}
                              for item in convergence_files for row in item["iterations"])
        summary = dmc.Alert(
            bound_text(message(
                "convergence.femtic_summary" if source_type == "cnv" else "convergence.summary",
                files=len(convergence_files),
                iterations=iteration_count,
                metric="RMS" if source_type == "cnv" else "nRMS",
                last=f"{float(last_rms):.4g}" if last_rms is not None else message("convergence.not_available"),
            ), "nlcg-log-summary"),
            color="blue",
            style={"marginBottom": "10px"},
        )
        graph_style = {
            "width": _percent_width(figure_width),
            "height": f"{height}px",
            "marginLeft": "auto",
            "marginRight": "auto",
        }
        return summary, fig, graph_style, {}

    # «Невязки по итерациям»: parsed responses are kept until the files, the
    # period tolerance or the loaded observations change; filters only re-run norms.
    misfit_cache = {"key": None, "history": None, "statistics": None}

    def _misfit_history(contents, filenames, period_rtol, data_version):
        key = (tuple(filenames), tuple(contents), period_rtol, data_version)
        if misfit_cache["key"] != key:
            named_texts = [
                (name or message_text("convergence.uploaded_file", suffix=""), decode_uploaded_text(item))
                for item, name in zip(contents, filenames)
            ]
            misfit_cache.update(key=None, history=None, statistics=None)
            history = history_from_files(named_texts, get_runtime_state()["obs_data"], period_rtol=period_rtol)
            misfit_cache.update(key=key, history=history)
        return misfit_cache["history"]

    def _convergence_log_rows(contents, filenames):
        if not contents:
            return []
        content_items = contents if isinstance(contents, list) else [contents]
        name_items = filenames if isinstance(filenames, list) else [filenames]
        if len(content_items) != 1:
            return []  # several runs: no single log to compare with
        text = decode_uploaded_text(content_items[0])
        if (name_items[0] or "").lower().endswith(".cnv"):
            return parse_femtic_cnv(text)
        return parse_modular_nlcg_log(text)

    def _optional_number(value):
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) else None

    @app.callback(
        Output("misfit-history-section", "children"),
        Output("misfit-history-graph", "figure"),
        Output("misfit-history-graph", "style"),
        Output("misfit-history-png-row", "style"),
        Output("misfit-history-components", "data"),
        Output("misfit-history-stations", "data"),
        Input("misfit-history-upload", "contents"),
        Input("misfit-history-upload", "filename"),
        Input("misfit-history-quantity", "value"),
        Input("misfit-history-mode", "value"),
        Input("misfit-history-statistics", "value"),
        Input("misfit-history-view", "value"),
        Input("misfit-history-norm", "value"),
        Input("misfit-history-grouping", "value"),
        Input("misfit-history-combine", "value"),
        Input("misfit-history-overall", "checked"),
        Input("misfit-history-shared-y", "checked"),
        Input("misfit-history-show-n", "checked"),
        Input("misfit-history-show-error", "checked"),
        Input("misfit-history-vertical-gap", "value"),
        Input("misfit-history-horizontal-gap", "value"),
        Input("misfit-history-components", "value"),
        Input("misfit-history-stations", "value"),
        Input("misfit-history-period-min", "value"),
        Input("misfit-history-period-max", "value"),
        Input("misfit-history-iteration-min", "value"),
        Input("misfit-history-iteration-max", "value"),
        Input("misfit-history-final-iteration", "value"),
        Input("misfit-history-columns", "value"),
        Input("misfit-history-row-height", "value"),
        Input("misfit-history-y-scale", "value"),
        Input("misfit-history-q67-fraction", "value"),
        Input("misfit-history-q75-fraction", "value"),
        Input("misfit-history-period-rtol", "value"),
        Input("misfit-history-log-tolerance", "value"),
        Input("nlcg-log-upload", "contents"),
        Input("nlcg-log-upload", "filename"),
        Input("nlcg-log-figure-width", "value"),
        Input("nlcg-log-font-family", "value"),
        Input("nlcg-log-font-size", "value"),
        Input("misfit-history-line-width", "value"),
        Input("misfit-history-marker-size", "value"),
        Input("nlcg-log-exponent-format", "value"),
        Input("loaded-data-version", "data"),
    )
    def create_misfit_history_callback(
        contents,
        filenames,
        quantity,
        mode,
        selected_statistics,
        view,
        norm,
        grouping,
        combine,
        show_overall,
        shared_y,
        show_n,
        show_error,
        vertical_gap,
        horizontal_gap,
        components,
        stations,
        period_min,
        period_max,
        iteration_min,
        iteration_max,
        final_iteration,
        columns,
        row_height,
        y_scale,
        q67_fraction,
        q75_fraction,
        period_rtol,
        log_tolerance,
        log_contents,
        log_filenames,
        figure_width,
        font_family,
        font_size,
        line_width,
        marker_size,
        exponent_format,
        data_version,
    ):
        hidden = {"display": "none"}
        if not contents:
            misfit_cache.update(key=None, history=None, statistics=None)
            return convergence_hint("history.hint", "misfit-history-hint"), {}, hidden, hidden, [], []
        component_options, station_options = [], []

        def failed(key, **params):
            alert = dmc.Alert(bound_text(message(key, **params), "misfit-history-error"), color="red")
            return alert, {}, hidden, hidden, component_options, station_options

        content_items = contents if isinstance(contents, list) else [contents]
        name_items = filenames if isinstance(filenames, list) else [filenames]
        name_items = list(name_items) + [None] * (len(content_items) - len(name_items))
        rtol = _optional_number(period_rtol)
        rtol = rtol if rtol is not None and rtol >= 0 else DEFAULT_PERIOD_RTOL
        try:
            history = _misfit_history(content_items, name_items, rtol, data_version)
        except Exception as error:
            misfit_cache.update(statistics=None)
            return failed("history.read_error", details=error)

        component_options = [{"value": name, "label": name} for name in history.components]
        station_options = [{"value": name, "label": name} for name in history.stations]
        selected_components = [name for name in components or [] if name in history.components]

        def fraction(value, default):
            number = _optional_number(value)
            return number if number is not None and 0 < number < 1 else default

        try:
            statistics = history_statistics(
                history,
                components=selected_components,
                stations=[name for name in stations or [] if name in history.stations],
                period_range=(_optional_number(period_min), _optional_number(period_max)),
                iteration_range=(_optional_number(iteration_min), _optional_number(iteration_max)),
                grouping=grouping if grouping in GROUPINGS else "component_part",
                # «Все нормы» draws one sample per panel: a group is always pooled there.
                combine=mode != "groups" or combine == "combine",
                split_units=quantity == "MSF",
                q67_fraction=fraction(q67_fraction, DEFAULT_Q67_FRACTION),
                q75_fraction=fraction(q75_fraction, DEFAULT_Q75_FRACTION),
            )
        except ValueError as error:
            misfit_cache.update(statistics=None)
            return failed("history.error_detail", details=error)
        except Exception as error:
            misfit_cache.update(statistics=None)
            return failed("history.calculate_error", details=error)
        misfit_cache["statistics"] = statistics

        try:
            comparison = compare_with_log(statistics, _convergence_log_rows(log_contents, log_filenames))
        except Exception:
            comparison = None
        lines = [
            message(
                "history.summary",
                source="FEMTIC" if history.source_type == "femtic" else "ModEM",
                files=len(content_items),
                iterations=len(history.iterations),
                first=history.iterations[0],
                last=history.iterations[-1],
                observations=len(history.keys),
                total=statistics["full_N"],
                selected=statistics["overall"]["N"],
            ),
            *history.notes,
        ]
        color = "blue"
        if unavailable := [name for name in components or [] if name not in selected_components]:
            key = "history.unavailable_components" if selected_components else "history.component_fallback"
            lines.append(message(key, components=", ".join(unavailable)))
            color = "yellow"
        if comparison is not None:
            tolerance = _optional_number(log_tolerance)
            tolerance = tolerance if tolerance is not None and tolerance >= 0 else 1e-5
            matched = comparison["max_difference"] <= tolerance
            lines.append(message(
                "history.log_match" if matched else "history.log_mismatch",
                iterations=comparison["count"], difference=comparison["max_difference"], tolerance=tolerance,
            ))
            if not matched:
                color = "yellow"
        summary = dmc.Alert(
            [html.Div(bound_text(line, f"misfit-history-summary-{index}")) for index, line in enumerate(lines)],
            color=color,
            style={"marginBottom": "10px"},
        )
        try:
            fig = create_misfit_history_figure(
                statistics,
                mode="groups" if mode == "groups" else "norms",
                quantity=quantity or "RMS",
                selected_statistics=selected_statistics,
                norm=norm or "L2",
                view=view or "bands",
                show_overall=bool(show_overall),
                shared_y=bool(shared_y),
                show_n=bool(show_n),
                show_error=show_error is not False,
                vertical_gap_px=vertical_gap,
                horizontal_gap_percent=horizontal_gap,
                log_comparison=comparison,
                final_iteration=_optional_number(final_iteration),
                columns=columns,
                row_height=row_height,
                y_scale=y_scale or "auto",
                font_family=font_family,
                font_size=font_size,
                line_width=line_width,
                marker_size=marker_size,
                exponent_format=exponent_format,
            )
        except Exception as error:
            return failed("history.build_error", details=error)
        if fig is None:
            return failed("history.empty_figure")
        if fig.layout.uirevision is None:
            fig.update_layout(uirevision=uuid4().hex)
        graph_style = {
            "width": _percent_width(figure_width),
            "height": f"{fig.layout.height}px",
            "marginLeft": "auto",
            "marginRight": "auto",
        }
        return summary, fig, graph_style, {}, component_options, station_options

    @app.callback(
        Output("misfit-history-norms-settings", "style"),
        Output("misfit-history-groups-settings", "style"),
        Output("misfit-history-show-error-col", "style"),
        Input("misfit-history-mode", "value"),
        Input("misfit-history-quantity", "value"),
    )
    def update_misfit_history_mode_visibility(mode, quantity):
        return _visible_style(mode != "groups"), _visible_style(mode == "groups"), _visible_style(quantity == "MSF")

    @app.callback(
        Output("misfit-history-download", "data"),
        Input("misfit-history-csv-button", "n_clicks"),
        prevent_initial_call=True,
    )
    def download_misfit_history_table(_n_clicks):
        statistics = misfit_cache.get("statistics")
        if not statistics:
            return no_update
        rows = statistics_table_rows(statistics)
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=list(dict.fromkeys(key for row in rows for key in row)))
        writer.writeheader()
        for row in rows:
            writer.writerow({key: format(value, ".10g") if isinstance(value, float) else value for key, value in row.items()})
        return dcc.send_string(buffer.getvalue(), "misfit_history.csv")

    def _export_depth_stations():
        state = get_runtime_state()
        dataset = _pick_profile_dataset(state["model_data"], state["obs_data"])
        return list(dataset.stations) if dataset is not None else []

    @app.callback(
        Output("export-depth-station", "data"),
        Output("export-depth-station", "value"),
        Input("loaded-data-version", "data"),
        Input("station-labels-version", "data"),
        State("export-depth-station", "value"),
    )
    def populate_export_depth_stations(_data_version, _labels_version, current):
        stations = _export_depth_stations()
        names = [str(station.name) for station in stations]
        labels = get_runtime_state().get("station_names", StationNames()).option_labels(stations)
        options = list({name: {"value": name, "label": label} for name, label in zip(names, labels)}.values())
        if current in names:
            return options, current
        return options, (names[0] if names else None)

    @app.callback(
        Output("export-depth-download", "data"),
        Output("export-depth-status", "children"),
        Input("export-depth-res", "n_clicks"),
        State("export-depth-station", "value"),
        prevent_initial_call=True,
    )
    def export_depth_profile_callback(n_clicks, station_name):
        if not n_clicks:
            return no_update, no_update
        station = next(
            (s for s in _export_depth_stations() if str(s.name) == station_name),
            None,
        )
        if station is None:
            return no_update, bound_text(message("slice.rhoz_select_station"), "rhoz-status", defer=True)
        try:
            text, status = export_vertical_profile_at_station(station)
        except Exception as error:
            logger.exception("Rho(Z) export failed")
            status = message("slice.rhoz_export_error", error=error)
            text = None
        notice = bound_text(status, "rhoz-status", defer=True)
        if text is None:
            return no_update, notice
        safe_name = re.sub(r"[^\w.-]+", "_", str(station.name))
        return dcc.send_string(text, f"Rho(Z)_{safe_name}.txt"), notice
