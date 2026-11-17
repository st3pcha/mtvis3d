import copy
import re

from dash import dcc
import dash_mantine_components as dmc
import dash_vtk

from mtvis.callbacks.localization_callbacks import CHOICE_LABELS, VISUALIZATION_LABELS
from mtvis.color_scales import SCALE_OPTIONS
from mtvis.i18n import translate
from mtvis.layout.main_layout import VIS_PALETTE_LABELS
from test_localization_callbacks import _expected_payload
from test_main_layout import _collect_components_by_type, _find_component_by_id


# These containers are populated with load/profile status or rendered scene text.
DYNAMIC_CONTAINERS = {
    "vis-file-set-panel", "vis-load-status", "profile-stations-info",
    "clip-to-core-status", "profile-selection-status", "vtk-status-message",
    "vtk-png-export-status", "vtk-colorbar-container",
}


def test_visualization_english_has_no_unbound_static_russian():
    from mtvis.app import app

    layout = copy.deepcopy(app.layout)
    for cid, props in _expected_payload("en").items():
        component = _find_component_by_id(layout, cid)
        for prop, text in props.items():
            setattr(component, prop, text)
    for cid in ("value-min", "value-max"):
        _find_component_by_id(layout, cid).placeholder = translate("auto_value", "en")

    visited = set()

    def check_text(value):
        if isinstance(value, str):
            assert not re.search("[А-Яа-яЁё]", value), value
        elif isinstance(value, (tuple, list)):
            for item in value:
                check_text(item)
        elif isinstance(value, dict):
            # Choice values and technical keys are never user text.
            check_text(value.get("label"))
        elif hasattr(value, "_prop_names"):
            visit(value)

    def visit(component):
        cid = getattr(component, "id", None)
        if cid in DYNAMIC_CONTAINERS:
            visited.add(cid)
            return
        if isinstance(component, (dcc.Graph, dash_vtk.View)):
            return
        for prop in ("children", "label", "description", "placeholder", "data", "options"):
            check_text(getattr(component, prop, None))

    panel = next(panel for panel in _collect_components_by_type(layout, dmc.TabsPanel)
                 if panel.value == "visualization")
    visit(panel)
    assert visited == DYNAMIC_CONTAINERS


def test_visualization_bindings_only_address_display_properties():
    from mtvis.app import app

    allowed = {"children", "label", "description", "placeholder"}
    for cid, prop, key in VISUALIZATION_LABELS:
        assert prop in allowed
        assert getattr(_find_component_by_id(app.layout, cid), prop) == _expected_payload("ru")[cid][prop]
    assert [value for value, _ in VIS_PALETTE_LABELS] == [item["value"] for item in SCALE_OPTIONS]
    for cid, prop, choices in CHOICE_LABELS:
        assert prop in ("data", "options")
        component = _find_component_by_id(app.layout, cid)
        assert getattr(component, prop) == [
            {"value": value, "label": translate(key, "ru")} for value, key in choices
        ]
    # Color-range synchronization still has exactly its three numerical outputs.
    spec = next(spec for key, spec in app.callback_map.items() if "color-range-slider.value" in key)
    assert [(out.component_id, out.component_property) for out in spec["output"]] == [
        ("color-range-slider", "value"), ("color-range-slider", "min"), ("color-range-slider", "max"),
    ]
    assert {"id": "ui-language", "property": "value"} not in spec["inputs"]


def test_dynamic_visualization_text_is_not_owned_by_locale_callback():
    from mtvis.app import app

    spec = next(spec for key, spec in app.callback_map.items() if "tab-model-building-label.children" in key)
    assert all(output.component_id not in DYNAMIC_CONTAINERS for output in spec["output"])
    assert all(output.component_id not in ("vtk-viewer", "vis-colorbar-editor", "profile-selection-graph")
               for output in spec["output"])
