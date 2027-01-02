"""«При загрузке модели сбрасывать»: reset settings groups B and C to the layout defaults.

The load callback writes ``settings-reset-request`` (``{"scope": ..., "token": ...}``)
after a successful model load. Defaults are read once from the built layout, so a
reset cannot drift from it. Never reset here: the load options, «Оси файла», the
grid-dependent settings (group A: clipping, camera, legacy axis style, 2D max depth),
the profile (group D), selections (stations, pages, periods) and «Подготовка инверсии».
"""

from __future__ import annotations

from typing import Any

from dash import Input, Output, State, no_update
from dash.development.base_component import Component

RESET_NOTHING = "nothing"
RESET_LIMITS = "limits"
RESET_ALL = "all"

# Group C: colour-scale and axis limits (empty = auto, except nRMS defaults 0 / 5).
LIMIT_SETTING_IDS = (
    "value-min",
    "value-max",
    "slice-value-min",
    "slice-value-max",
    "rho-pseudo-min",
    "rho-pseudo-max",
    "phase-pseudo-min",
    "phase-pseudo-max",
    "rho-diff-pseudo-min",
    "rho-diff-pseudo-max",
    "phase-diff-pseudo-min",
    "phase-diff-pseudo-max",
    "rms-min",
    "rms-max",
    "observed-curves-period-min",
    "observed-curves-period-max",
    "observed-curves-rho-min",
    "observed-curves-rho-max",
    "observed-curves-zmag-min",
    "observed-curves-zmag-max",
    "observed-curves-phase-min",
    "observed-curves-phase-max",
    "observed-curves-rho-diag-min",
    "observed-curves-rho-diag-max",
    "observed-curves-zmag-diag-min",
    "observed-curves-zmag-diag-max",
    "observed-curves-phase-diag-min",
    "observed-curves-phase-diag-max",
    "observed-curves-zreim-min",
    "observed-curves-zreim-max",
    "observed-curves-zreim-diag-min",
    "observed-curves-zreim-diag-max",
    "observed-curves-wreim-min",
    "observed-curves-wreim-max",
    "observed-curves-arrow-max",
    "inversion-rms-min",
    "inversion-rms-max",
    "misfit-history-period-min",
    "misfit-history-period-max",
    "misfit-history-iteration-min",
    "misfit-history-iteration-max",
)

# Group B: display preferences of 3D, 2D slices, pseudosections, curves and nRMS.
DISPLAY_SETTING_IDS = (
    # 3D: colour
    "field-dropdown",
    "colormap-dropdown",
    "invert-colormap-checkbox",
    "vis-colorscale-stops",
    # RHO_INTERVAL_COUNT rows of main_layout (layout imports this module).
    *(
        f"rho-interval-{index}-{part}"
        for index in range(5)
        for part in ("enabled", "min", "max")
    ),
    "edges-checkbox",
    "edge-color",
    "hide-air-cells-checkbox",
    # 3D: scene and axes
    "lighting-enabled-checkbox",
    "lighting-ambient",
    "lighting-diffuse",
    "vtk-hidpi-checkbox",
    "vtk-axes-mode",
    "vtk-native-axis-title-size",
    "vtk-native-axis-tick-size",
    "vtk-native-axis-grid",
    "vtk-facing-view-corner",
    "vtk-facing-axis-title-size",
    "vtk-facing-axis-number-size",
    "vtk-facing-axis-tick-length",
    "vtk-facing-axis-gap",
    "vtk-facing-axis-x-step",
    "vtk-facing-axis-y-step",
    "vtk-facing-axis-z-step",
    "vtk-facing-axis-grid",
    "vtk-facing-axis-front-edges",
    "vtk-axes-line-tone",
    "vtk-png-export-scale",
    "vtk-png-export-trim",
    # 3D: stations and profile cut details (the cut switch itself is group D)
    "show-stations",
    "station-marker-shape",
    "station-marker-color",
    "station-marker-size-percent",
    "invert-profile-cut",
    "cut-profile-stations",
    "profile-station-cut-tolerance",
    # 2D slices
    "colorscale-name",
    "invert-colors",
    "colorscale-stops",
    "slice-vertical-exaggeration",
    "slice-section-height",
    "slice-hide-air-cells",
    "slice-font-family",
    "slice-font-size",
    "slice-station-size",
    "slice-colorbar-length",
    "slice-legend-layout",
    "slice-direction-show",
    "slice-direction-left",
    "slice-direction-right",
    "slice-raster-width",
    "slice-raster-height",
    # Pseudosections
    "pseudo-misfit-mode",
    "pseudo-rms-averaging",
    "pseudo-rho-colorscale",
    "pseudo-rho-invert",
    "pseudo-phase-colorscale",
    "pseudo-phase-invert",
    "pseudo-residual-colorscale",
    "pseudo-residual-invert",
    "pseudo-font-family",
    "pseudo-font-size",
    "pseudo-title-font-size",
    "pseudo-direction-show",
    "pseudo-direction-left",
    "pseudo-direction-right",
    "pseudo-figure-width",
    "pseudo-figure-height",
    # Observed / modelled curves
    "observed-curves-layout-settings-store",
    "observed-curves-show-observed",
    "observed-curves-show-modelled",
    "observed-curves-view-mode",
    "observed-curves-columns",
    "observed-curves-stations-per-page",
    "observed-curves-show-ci",
    "observed-curves-figure-width",
    "observed-curves-subplot-height",
    "observed-curves-font-size",
    "observed-curves-line-width",
    "observed-curves-marker-size",
    "observed-curves-frame-width",
    "observed-curves-exponent-format",
    "observed-curves-common-period-range",
    "observed-curves-common-y-range",
    "observed-curves-y-range-include-ci",
    "observed-curves-z-components",
    "observed-curves-z-quantity",
    "observed-curves-z-panels",
    "observed-curves-induction-arrows",
    "observed-curves-tipper-curves",
    "observed-curves-w-components",
    "observed-curves-w-parts",
    "observed-curves-w-one-panel",
    "observed-curves-reim-one-panel",
    "observed-curves-arrow-convention",
    "observed-curves-arrow-period-step",
    # nRMS and convergence log
    "inversion-rms-panels",
    "inversion-rms-colorscale",
    "inversion-rms-figure-width",
    "inversion-rms-figure-height",
    "inversion-rms-map-symbol-size",
    "inversion-rms-map-symbol-spacing",
    "inversion-rms-exponent-format",
    "inversion-rms-period-aggregation",
    "inversion-rms-summary-mode",
    "inversion-rms-map-period-mode",
    "inversion-rms-show-station-labels",
    "inversion-rms-map-render-mode",
    "inversion-rms-map-component",
    "inversion-rms-map-bubble-radius",
    "inversion-rms-map-bubble-opacity",
    "inversion-rms-map-bubble-line-width",
    "inversion-rms-font-family",
    "inversion-rms-font-size",
    "inversion-rms-map-png-scale",
    "inversion-rms-side-png-scale",
    "observed-curves-png-scale",
    "nlcg-log-figure-width",
    "nlcg-log-figure-height",
    "nlcg-log-show-only-nrms",
    "nlcg-log-label-by-alpha",
    "nlcg-log-font-family",
    "nlcg-log-font-size",
    "nlcg-log-line-width",
    "nlcg-log-marker-size",
    "nlcg-log-exponent-format",
    "nlcg-log-png-scale",
    "misfit-history-quantity",
    "misfit-history-mode",
    "misfit-history-statistics",
    "misfit-history-view",
    "misfit-history-norm",
    "misfit-history-grouping",
    "misfit-history-combine",
    "misfit-history-overall",
    "misfit-history-shared-y",
    "misfit-history-line-width",
    "misfit-history-marker-size",
    "misfit-history-columns",
    "misfit-history-vertical-gap",
    "misfit-history-horizontal-gap",
    "misfit-history-show-n",
    "misfit-history-show-error",
    "misfit-history-row-height",
    "misfit-history-y-scale",
    "misfit-history-q67-fraction",
    "misfit-history-q75-fraction",
    "misfit-history-period-rtol",
    "misfit-history-log-tolerance",
    "misfit-history-png-scale",
)

# Reset ids that other callbacks also write. Only these get allow_duplicate: Dash
# renames such an output ("value@hash"), so a callback with that input no longer
# waits for the reset and runs twice (a double 3D render on a load with a reset).
SHARED_OUTPUT_IDS = frozenset(
    {
        "vis-colorscale-stops",
        "colorscale-stops",
        "observed-curves-layout-settings-store",
        "observed-curves-figure-width",
        "observed-curves-subplot-height",
    }
)

# Mantine components whose state is ``checked`` rather than ``value``.
_CHECKED_COMPONENTS = {"Checkbox", "Chip", "Switch"}


def _iter_components(node):
    if isinstance(node, (list, tuple)):
        for item in node:
            yield from _iter_components(item)
        return
    if not isinstance(node, Component):
        return
    yield node
    # Controls may sit in any component-valued prop (children, leftSection, label...).
    for prop_name in node._prop_names:
        value = getattr(node, prop_name, None)
        if isinstance(value, (Component, list, tuple)):
            yield from _iter_components(value)


def _state_prop(component: Component) -> str:
    if type(component).__name__ in _CHECKED_COMPONENTS:
        return "checked"
    if type(component).__name__ == "Store":
        return "data"
    return "value"


def settings_defaults_from_layout(layout, component_ids) -> dict[str, tuple[str, Any]]:
    """``{id: (prop, initial value)}`` of the listed ids in the built layout."""
    wanted = set(component_ids)
    defaults = {}
    for component in _iter_components(layout):
        component_id = getattr(component, "id", None)
        if isinstance(component_id, str) and component_id in wanted:
            prop = _state_prop(component)
            defaults[component_id] = (prop, getattr(component, prop, None))
    missing = wanted - defaults.keys()
    if missing:
        raise ValueError(f"Settings reset ids not in the layout: {sorted(missing)}")
    return defaults


def _reset_value(prop, default):
    # A NumberInput or TextInput set to None keeps showing its old text (found in
    # the browser); "" clears it, like erasing the field by hand. Every field with
    # an empty default treats "" as empty (auto limit, auto step, default label).
    return "" if default is None and prop == "value" else default


def reset_values(scope, defaults, current_values) -> list:
    """Default for each id the scope resets and that differs from the current value."""
    reset_ids = set(LIMIT_SETTING_IDS)
    if scope == RESET_ALL:
        reset_ids |= set(DISPLAY_SETTING_IDS)
    elif scope != RESET_LIMITS:
        reset_ids = set()
    values = []
    for (component_id, (prop, default)), current in zip(defaults.items(), current_values):
        value = _reset_value(prop, default)
        if component_id in reset_ids and current not in (value, default):
            values.append(value)
        else:
            values.append(no_update)
    return values


def register_settings_reset_callbacks(app) -> None:
    defaults = settings_defaults_from_layout(
        app.layout, (*LIMIT_SETTING_IDS, *DISPLAY_SETTING_IDS)
    )

    @app.callback(
        [
            Output(component_id, prop, allow_duplicate=component_id in SHARED_OUTPUT_IDS)
            for component_id, (prop, _default) in defaults.items()
        ],
        Input("settings-reset-request", "data"),
        [State(component_id, prop) for component_id, (prop, _default) in defaults.items()],
        prevent_initial_call=True,
    )
    def reset_settings_to_defaults(request, *current_values):
        scope = request.get("scope") if isinstance(request, dict) else None
        return reset_values(scope, defaults, current_values)
