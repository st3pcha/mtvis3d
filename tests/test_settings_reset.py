from dash import no_update

from mtvis.app import app
from mtvis.callbacks.settings_reset_callbacks import (
    DISPLAY_SETTING_IDS,
    LIMIT_SETTING_IDS,
    RESET_ALL,
    RESET_LIMITS,
    RESET_NOTHING,
    reset_values,
    settings_defaults_from_layout,
)

ALL_IDS = (*LIMIT_SETTING_IDS, *DISPLAY_SETTING_IDS)


def test_defaults_come_from_the_built_layout():
    defaults = settings_defaults_from_layout(app.layout, ALL_IDS)
    assert len(defaults) == len(ALL_IDS) == len(set(ALL_IDS))
    assert defaults["slice-value-min"] == ("value", None)
    assert defaults["inversion-rms-max"] == ("value", 5)
    assert defaults["colormap-dropdown"][0] == "value"
    assert defaults["observed-curves-show-observed"] == ("checked", True)
    assert defaults["vis-colorscale-stops"][0] == "data"
    # Found inside a non-children prop (leftSection).
    assert defaults["hide-high-resistivity-cells-checkbox"] == ("value", [])


def test_never_reset_ids_are_not_listed():
    never_reset = {
        "vis-load-remove-data",
        "vis-load-reset-settings",
        "vis-file-axis-order",
        "vis-load-method",
        "use-profile-cut",
        "profile-corridor-width",
        "slice-max-depth",
        "clip-x-start",
        "clip-km-x-min",
        "color-range-slider",
        "observed-curves-station-select",
    }
    assert not never_reset & set(ALL_IDS)


def test_reset_scopes_change_only_differing_values():
    defaults = settings_defaults_from_layout(app.layout, ALL_IDS)
    current = []
    for component_id, (_prop, default) in defaults.items():
        if component_id in ("slice-value-max", "colormap-dropdown"):
            current.append("changed")
        else:
            current.append(default)
    ids = list(defaults)

    def changed(values):
        return {ids[i]: value for i, value in enumerate(values) if value is not no_update}

    assert changed(reset_values(RESET_NOTHING, defaults, current)) == {}
    assert changed(reset_values(RESET_LIMITS, defaults, current)) == {"slice-value-max": None}
    assert changed(reset_values(RESET_ALL, defaults, current)) == {
        "slice-value-max": None,
        "colormap-dropdown": defaults["colormap-dropdown"][1],
    }


def test_reset_callback_is_registered():
    assert any(
        {"id": "settings-reset-request", "property": "data"} in spec["inputs"]
        for spec in app.callback_map.values()
    )
