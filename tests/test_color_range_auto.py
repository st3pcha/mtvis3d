"""3D colour range: empty limit field = auto (stage 5 of the data-loading spec)."""

import pytest

from mtvis.app import app
from mtvis.callbacks.colorbar_callbacks import auto_placeholders, effective_color_range

AUTO = [3.0, 1000.0]


def test_empty_bounds_are_auto_and_typed_bounds_are_fixed():
    assert effective_color_range(None, None, AUTO) == AUTO
    assert effective_color_range(10, None, AUTO) == [10.0, 1000.0]
    assert effective_color_range(None, 500, AUTO) == [3.0, 500.0]
    # Typed values are used as typed (no rounding).
    assert effective_color_range(2.5, 777.7, AUTO) == [2.5, 777.7]


def test_cleared_field_returns_bound_to_auto():
    # A cleared Mantine NumberInput sends "".
    assert effective_color_range("", 500, AUTO) == [3.0, 500.0]
    assert effective_color_range(10, "", AUTO) == [10.0, 1000.0]


def test_typed_values_survive_a_new_model():
    new_model_auto = [0.5, 20.0]
    assert effective_color_range(10, 500, new_model_auto) == [10.0, 500.0]
    assert effective_color_range(10, None, new_model_auto) == [10.0, 20.0]


def test_invalid_or_unknown_range_gives_none():
    assert effective_color_range(2000, None, AUTO) is None
    assert effective_color_range(500, 100, AUTO) is None
    assert effective_color_range(None, 500, None) is None
    assert effective_color_range(10, 500, None) == [10.0, 500.0]


def test_placeholders_show_auto_values():
    assert auto_placeholders(None) == ("авто", "авто")
    assert auto_placeholders(AUTO) == ("авто: 3", "авто: 1000")
    assert auto_placeholders(None, "en") == ("auto", "auto")
    assert auto_placeholders([0.1, 600], "en") == ("auto: 0.1", "auto: 600")
    assert auto_placeholders([0.1, 600], "unknown") == ("авто: 0.1", "авто: 600")


@pytest.mark.parametrize("prefix,store", [("slice-", "slice-auto-color-range"), ("", "color-auto-range")])
def test_placeholder_roundtrip_is_display_only(monkeypatch, prefix, store):
    import copy
    from mtvis import app as application

    def forbidden(*args, **kwargs):
        raise AssertionError("Placeholder localization invoked plotting")

    monkeypatch.setattr(application.runtime, "create_profile_heatmap_plotly", forbidden)
    monkeypatch.setattr(application.runtime, "create_vtk_visualization", forbidden)
    from mtvis.callbacks import colorbar_callbacks
    monkeypatch.setattr(colorbar_callbacks, "_editor_figure", forbidden)
    low_id, high_id = f"{prefix}value-min", f"{prefix}value-max"
    key, spec = next((key, spec) for key, spec in app.callback_map.items()
                     if any(out.component_id == low_id and out.component_property == "placeholder"
                            for out in (spec["output"] if isinstance(spec["output"], list) else [spec["output"]])))
    assert [(out.component_id, out.component_property) for out in spec["output"]] == [
        (low_id, "placeholder"), (high_id, "placeholder")]
    assert spec["inputs"] == [{"id": store, "property": "data"},
                              {"id": "ui-language", "property": "value"}]
    assert not spec["state"]
    for cid in (low_id, high_id):
        owners = [out for item in app.callback_map.values()
                  for out in (item["output"] if isinstance(item["output"], list) else [item["output"]])
                  if out.component_id == cid and out.component_property == "placeholder"]
        assert len(owners) == 1
        assert all({"id": cid, "property": "placeholder"} not in item["inputs"]
                   for item in app.callback_map.values())
    before = copy.deepcopy(application.runtime.get_runtime_state())
    layout = repr(app.layout)
    for locale, bounds, changed, expected in [
        ("ru", [0.1, 600], "ui-language.value", ("авто: 0.1", "авто: 600")),
        ("en", [0.1, 600], "ui-language.value", ("auto: 0.1", "auto: 600")),
        ("en", [2, 800], f"{store}.data", ("auto: 2", "auto: 800")),
        ("ru", [2, 800], "ui-language.value", ("авто: 2", "авто: 800")),
        ("en", None, f"{store}.data", ("auto", "auto")),
    ]:
        response = app.server.test_client().post("/_dash-update-component", json={
            "output": key,
            "outputs": [{"id": out.component_id, "property": out.component_property} for out in spec["output"]],
            "inputs": [{"id": store, "property": "data", "value": bounds},
                       {"id": "ui-language", "property": "value", "value": locale}],
            "state": [], "changedPropIds": [changed],
        })
        assert response.status_code == 200
        assert response.get_json()["response"] == {
            low_id: {"placeholder": expected[0]},
            high_id: {"placeholder": expected[1]},
        }
    assert application.runtime.get_runtime_state() == before
    assert repr(app.layout) == layout


def _sync(val_min, val_max, auto_range, current_range, changed="value-min.value"):
    output_key = next(key for key in app.callback_map if "color-range-slider.value" in key)
    outputs = [
        {"id": part.split(".", 1)[0], "property": part.split(".", 1)[1].split("@")[0]}
        for part in output_key.strip(".").split("...")
    ]
    body = {
        "output": output_key,
        "outputs": outputs,
        "inputs": [
            {"id": "value-min", "property": "value", "value": val_min},
            {"id": "value-max", "property": "value", "value": val_max},
            {"id": "color-auto-range", "property": "data", "value": auto_range},
        ],
        "state": [{"id": "color-range-slider", "property": "value", "value": current_range}],
        "changedPropIds": [changed],
    }
    response = app.server.test_client().post("/_dash-update-component", json=body)
    assert response.status_code in (200, 204)
    return response.get_json()["response"] if response.status_code == 200 else {}


def test_sync_callback_writes_only_effective_range():
    response = _sync(10, None, AUTO, [1.0, 10000.0])
    assert response["color-range-slider"] == {"value": [10.0, 1000.0], "min": 10.0, "max": 1000.0}
    assert set(response) == {"color-range-slider"}


def test_sync_callback_follows_new_auto_range_and_skips_unchanged_range():
    response = _sync(None, None, [0.5, 20.0], AUTO, changed="color-auto-range.data")
    assert response["color-range-slider"]["value"] == [0.5, 20.0]

    unchanged = _sync(None, None, AUTO, AUTO, changed="color-auto-range.data")
    assert unchanged == {}


def test_sync_callback_keeps_last_range_for_invalid_pair():
    response = _sync(2000, None, AUTO, AUTO)
    assert response == {}
