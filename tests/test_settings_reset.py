from dash import no_update

from mtvis.app import app
from mtvis.callbacks.settings_reset_callbacks import (
    DISPLAY_SETTING_IDS,
    LIMIT_SETTING_IDS,
    RESET_ALL,
    RESET_LIMITS,
    RESET_NOTHING,
    SHARED_OUTPUT_IDS,
    reset_values,
    settings_defaults_from_layout,
)

ALL_IDS = (*LIMIT_SETTING_IDS, *DISPLAY_SETTING_IDS)


def test_defaults_come_from_the_built_layout():
    defaults = settings_defaults_from_layout(app.layout, ALL_IDS)
    assert len(defaults) == len(ALL_IDS) == len(set(ALL_IDS))
    assert defaults["slice-value-min"] == ("value", None)
    assert defaults["value-min"] == defaults["value-max"] == ("value", None)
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
        if component_id in (
            "value-min",
            "slice-value-max",
            "colormap-dropdown",
            "profile-station-cut-tolerance",
            "slice-direction-left",
        ):
            current.append("changed")
        else:
            current.append(default)
    ids = list(defaults)

    def changed(values):
        return {ids[i]: value for i, value in enumerate(values) if value is not no_update}

    assert changed(reset_values(RESET_NOTHING, defaults, current)) == {}
    # «Пределы шкал» empties the typed 3D limit too (back to auto). Limit fields get
    # "": a NumberInput set to None keeps showing its old number.
    assert changed(reset_values(RESET_LIMITS, defaults, current)) == {
        "value-min": "",
        "slice-value-max": "",
    }
    # Group B fields with an empty default also get "" (NumberInput and TextInput).
    assert changed(reset_values(RESET_ALL, defaults, current)) == {
        "value-min": "",
        "slice-value-max": "",
        "colormap-dropdown": defaults["colormap-dropdown"][1],
        "profile-station-cut-tolerance": "",
        "slice-direction-left": "",
    }
    # An already empty field ("" or None) is not resent.
    emptied = ["" if value == "changed" and ids[i] != "colormap-dropdown" else value
               for i, value in enumerate(current)]
    assert changed(reset_values(RESET_ALL, defaults, emptied)) == {
        "colormap-dropdown": defaults["colormap-dropdown"][1],
    }


def test_reset_callback_is_registered():
    assert any(
        {"id": "settings-reset-request", "property": "data"} in spec["inputs"]
        for spec in app.callback_map.values()
    )


def _callback_outputs():
    for key in app.callback_map:
        yield from key[2:-2].split("...") if key.startswith("..") else [key]


def test_each_output_has_at_most_one_plain_writer():
    # Dash rejects two plain writers; allow_duplicate outputs end in "@hash".
    plain = [output for output in _callback_outputs() if "@" not in output]
    assert len(plain) == len(set(plain))


def test_reset_outputs_are_plain_unless_shared():
    # A callback waits for the reset only through plain outputs (one 3D render per load).
    reset_key = next(
        key
        for key, spec in app.callback_map.items()
        if {"id": "settings-reset-request", "property": "data"} in spec["inputs"]
    )
    duplicated = {
        output.split(".")[0] for output in reset_key[2:-2].split("...") if "@" in output
    }
    assert duplicated == SHARED_OUTPUT_IDS


def test_page_load_clears_data_of_the_previous_page():
    # A new page shows nothing loaded; data kept on the server would be drawn
    # in the 3D view with the start camera (only the colour bar visible).
    from mtvis.app import runtime

    generation = runtime.get_runtime_state()["data_version"]["generation"]
    runtime.cache_dataset = object()
    assert app.server.test_client().get("/_dash-layout").status_code == 200
    state = runtime.get_runtime_state()
    assert state["cache_dataset"] is None
    assert state["data_version"]["generation"] == generation + 1
