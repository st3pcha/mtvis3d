"""Text-only outputs. No model state or numerical functions are dependencies."""

from dash import Input, Output, State, ctx

from mtvis.i18n import resolve_locale, translate
from mtvis.sections_plotting import SLICE_RASTER_DEFAULT_SIZE
from mtvis.slice_i18n import slice_text_patch


PILOT_LABELS = (
    ("tab-model-building-label", "children", "tabs.model_building"),
    ("tab-visualization-label", "children", "tabs.visualization"),
    ("tab-slices-label", "children", "tabs.slices"),
    ("tab-curves-label", "children", "tabs.curves"),
    ("tab-pseudo-label", "children", "tabs.pseudo"),
    ("tab-nrms-label", "children", "tabs.nrms"),
    ("tab-convergence-label", "children", "tabs.convergence"),
    ("app-reset-button", "children", "actions.reset"),
    ("vis-clear-loaded-data", "children", "actions.clear_data"),
    ("slice-max-depth", "label", "slice_max_depth"),
    ("slice-hide-air-cells", "label", "slice_hide_air_cells"),
)


SECTION_LABELS = (
    ("slice-auto-build-label", "children", "slice.auto_build"),
    ("pseudo-auto-build-label", "children", "pseudo.auto_build"),
    ("create-profile-heatmap-button", "children", "slice.build"),
    ("slice-colors-title", "children", "slice.colors"),
    ("colorscale-name", "label", "slice.palette"),
    ("invert-colors", "label", "sections.invert"),
    ("slice-palette-nodes-caption", "children", "slice.palette_nodes"),
    ("reset-nodes", "children", "slice.reset_nodes"),
    ("slice-value-min", "label", "slice.value_min"),
    ("slice-value-max", "label", "slice.value_max"),
    ("slice-scale-title", "children", "slice.scale"),
    ("slice-vertical-exaggeration-label", "children", "slice_vertical_exaggeration"),
    ("slice-vertical-exaggeration-help", "children", "slice.exaggeration_help"),
    ("slice-section-height-label", "children", "slice.section_height"),
    ("slice-section-height-help", "children", "slice.height_help"),
    ("slice-font-size", "label", "slice.font_size"),
    ("slice-station-size", "label", "slice.station_size"),
    ("slice-colorbar-length-label", "children", "slice.colorbar_length"),
    ("slice-colorbar-length-help", "children", "slice.colorbar_help"),
    ("slice-legend-caption", "children", "slice.legend"),
    ("slice-advanced-title", "children", "slice.advanced"),
    ("slice-raster-caption", "children", "slice.raster"),
    ("slice-raster-width", "label", "slice.raster_width"),
    ("slice-raster-height", "label", "slice.raster_height"),
    ("slice-raster-help", "children", "slice.raster_help"),
    ("slice-depth-curve-caption", "children", "slice.depth_curve"),
    ("export-depth-station", "placeholder", "slice.load_stations"),
    ("export-depth-res", "children", "slice.export"),
    ("create-pseudo-section-button", "children", "pseudo.build"),
    ("pseudo-misfit-title", "children", "pseudo.misfit"),
    ("pseudo-misfit-help", "children", "pseudo.misfit_help"),
    ("pseudo-mode-rms", "label", "pseudo.mode_rms"),
    ("pseudo-mode-residual", "label", "pseudo.mode_residual"),
    ("pseudo-rms-range-caption", "children", "pseudo.axis_limits"),
    ("pseudo-averaging-caption", "children", "pseudo.averaging"),
    ("pseudo-averaging-help", "children", "pseudo.averaging_help"),
    ("pseudo-colors-title", "children", "pseudo.colors"),
    ("pseudo-data-caption", "children", "pseudo.data"),
    ("pseudo-rho-range-units", "children", "sections.rho_units_suffix"),
    ("pseudo-residual-caption", "children", "pseudo.residuals"),
    ("pseudo-residual-help", "children", "pseudo.residual_help"),
    ("pseudo-font-size", "label", "pseudo.font_size"),
    ("pseudo-title-font-size", "label", "pseudo.title_size"),
    ("pseudo-figure-width-label", "children", "pseudo.figure_width"),
    ("pseudo-figure-size-help", "children", "pseudo.figure_size_help"),
    ("pseudo-figure-height", "label", "pseudo.figure_height"),
    *((f"{prefix}-appearance-title", "children", "sections.appearance")
      for prefix in ("slice", "pseudo")),
    *((f"{prefix}-font-family", "label", "sections.font") for prefix in ("slice", "pseudo")),
    *((f"{prefix}-direction-show", "label", "sections.directions") for prefix in ("slice", "pseudo")),
    *((f"{prefix}-direction-{side}", "label", f"sections.{side}_end")
      for prefix in ("slice", "pseudo") for side in ("left", "right")),
    *((component_id, "placeholder", "auto_value") for component_id in (
        "slice-max-depth", "slice-direction-left", "slice-direction-right",
        "pseudo-direction-left", "pseudo-direction-right", "rms-min", "rms-max",
        "rho-pseudo-min", "rho-pseudo-max", "phase-pseudo-min", "phase-pseudo-max",
        "rho-diff-pseudo-min", "rho-diff-pseudo-max", "phase-diff-pseudo-min", "phase-diff-pseudo-max",
    )),
    *((component_id, "placeholder", "sections.fit_window") for component_id in (
        "slice-vertical-exaggeration", "slice-section-height", "pseudo-figure-width", "pseudo-figure-height",
    )),
    *((f"pseudo-{quantity}-invert", "label", "sections.invert") for quantity in ("rho", "phase", "residual")),
    *((f"pseudo-{block}-{bound}", "children", f"sections.{bound}")
      for block in ("rms-range", "data-ranges", "residual-range-grid") for bound in ("from", "to")),
    *((f"pseudo-{block}-caption", "children", "pseudo.scale_limits")
      for block in ("data-ranges", "residual-range-grid")),
    *((component_id, "children", "sections.apparent_subscript") for component_id in (
        "pseudo-rho-subscript", "pseudo-rho-range-subscript", "pseudo-rho-diff-subscript",
    )),
)

TEXT_LABELS = PILOT_LABELS + SECTION_LABELS
CHOICE_LABELS = (
    ("slice-legend-layout", (("vertical", "slice.legend_right"), ("horizontal", "slice.legend_top"))),
    ("pseudo-rms-averaging", (("rms", "pseudo.average_rms"), ("mean", "pseudo.average_mean"))),
)


def register_localization_callbacks(app) -> None:
    @app.callback(
        Output("pseudo-section-graph", "figure"),
        Input("ui-language", "value"),
        Input("pseudo-section-container", "children"),
        State("pseudo-section-graph", "figure", allow_optional=True),
    )
    def update_pseudo_figure_text(locale, children, current_figure):
        # Container arrivals include late builds and station-only text patches.
        if "pseudo-section-container.children" in ctx.triggered_prop_ids:
            props = children.get("props", {}) if isinstance(children, dict) else {}
            if props.get("id") == "pseudo-section-graph":
                current_figure = props.get("figure")
            else:
                current_figure = next((item.get("props", {}).get("figure")
                                       for item in props.get("children", [])
                                       if isinstance(item, dict)
                                       and item.get("props", {}).get("id") == "pseudo-section-graph"), None)
        return slice_text_patch(current_figure, locale)

    @app.callback(
        Output("profile-heatmap-graph", "figure"),
        Input("ui-language", "value"),
        Input("profile-heatmap-container", "children"),
        State("profile-heatmap-graph", "figure", allow_optional=True),
    )
    def update_slice_figure_text(locale, children, current_figure):
        # A late build result must use the current language, not its request's.
        if "profile-heatmap-container.children" in ctx.triggered_prop_ids:
            graph = ((children or {}).get("props", {}).get("children") or []) if isinstance(children, dict) else []
            current_figure = next((item.get("props", {}).get("figure") for item in graph
                                   if isinstance(item, dict) and item.get("props", {}).get("id") == "profile-heatmap-graph"), None)
        return slice_text_patch(current_figure, locale)

    @app.callback(
        [Output(component_id, prop) for component_id, prop, _key in TEXT_LABELS]
        + [Output(component_id, "data") for component_id, _choices in CHOICE_LABELS],
        Input("ui-language", "value"),
    )
    def update_labels(locale):
        locale = resolve_locale(locale)
        return [translate(key, locale, width=SLICE_RASTER_DEFAULT_SIZE[0],
                          height=SLICE_RASTER_DEFAULT_SIZE[1])
                for _component_id, _prop, key in TEXT_LABELS] + [
            [{"label": translate(key, locale), "value": value} for value, key in choices]
            for _component_id, choices in CHOICE_LABELS
        ]
