"""Pilot text-only outputs. No model state or numerical functions are dependencies."""

from dash import Input, Output

from mtvis.i18n import resolve_locale, translate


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


def register_localization_callbacks(app) -> None:
    @app.callback(
        [Output(component_id, prop) for component_id, prop, _key in PILOT_LABELS],
        Input("ui-language", "value"),
    )
    def update_pilot_labels(locale):
        locale = resolve_locale(locale)
        return [translate(key, locale) for _component_id, _prop, key in PILOT_LABELS]
