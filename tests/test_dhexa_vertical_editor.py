import copy
import inspect
import json
from types import SimpleNamespace

import numpy as np
import pytest
from dash.exceptions import PreventUpdate

from mtvis.app import app
from mtvis.callbacks import model_building_callbacks as callbacks
from mtvis.dhexa_planner import plan_dhexa_mesh
from mtvis.femtic_export import build_femtic_rectangular_meshgen
from mtvis.model_building_helpers import (
    _make_padding_block_editor_rows,
    _recommend_ws_parameters,
    stations_from_store_payload,
)
from test_dhexa_callback_state import (
    _callback_function,
    _component_text,
    _live_chain_fixture,
)


def _named_callback(name):
    return next(
        item for item in app.callback_map.values()
        if item.get("callback") and item["callback"].__wrapped__.__name__ == name
    )


def _function(name):
    return _named_callback(name)["callback"].__wrapped__


def _reference(parameters, payload):
    builder = inspect.getclosurevars(_function("update_dhexa_plan")).nonlocals[
        "_build_recommended_reference_model"
    ]
    return builder(
        stations_from_store_payload(payload), parameters,
        parameters["local_origin_east"], parameters["local_origin_north"],
    )


def _chain(**overrides):
    payload, meta, original = _live_chain_fixture()
    physical = dict(
        period_min=1.0, period_max=1000.0, rho=100.0, depth_factor=2.0
    )
    physical.update(overrides)
    shared = _function("update_regular_recommendations")(
        payload, meta, physical["period_min"], physical["period_max"],
        physical["rho"], physical["depth_factor"],
        original["local_origin_east"], original["local_origin_north"],
    )
    parameters = _function("update_dhexa_recommendations")(
        payload, meta, physical["period_min"], physical["period_max"],
        physical["rho"], physical["depth_factor"],
        original["local_origin_east"], original["local_origin_north"],
    )
    return payload, shared, parameters


def _plan(parameters, payload, first=None, blocks=None):
    return _function("update_dhexa_plan")(
        parameters, payload,
        parameters["vertical_first"] if first is None else first,
        parameters["vertical_blocks"] if blocks is None else blocks,
    )[0]


def _trigger(monkeypatch, *ids):
    monkeypatch.setattr(
        callbacks, "callback_context",
        SimpleNamespace(
            triggered_id=ids[0],
            triggered_prop_ids={str(index): item for index, item in enumerate(ids)},
        ),
    )


def test_initial_vertical_and_serialized_air_match_previous_production_path():
    payload, shared, parameters = _chain()
    regular = _recommend_ws_parameters(
        stations_from_store_payload(payload), cells_between_points=5,
        physical_recommendations=shared,
    )
    reference = _reference(parameters, payload)
    old = plan_dhexa_mesh(reference)
    new = _plan(parameters, payload)
    np.testing.assert_array_equal(
        new["initial_model"]["dz"], _reference(regular, payload)["dz"]
    )
    for key in ("dx", "dy", "dz", "origin"):
        assert new["initial_model"][key] == old["initial_model"][key]
    assert new["cuboids"] == old["cuboids"]
    assert new["metrics"]["initial_nx"] == old["metrics"]["initial_nx"]
    assert new["metrics"]["initial_ny"] == old["metrics"]["initial_ny"]
    old_export = build_femtic_rectangular_meshgen(model=old["initial_model"], initial_resistivity=100)
    new_export = build_femtic_rectangular_meshgen(model=new["initial_model"], initial_resistivity=100)
    assert new_export["text"] == old_export["text"]
    assert new_export["air_layer_count"] == old_export["air_layer_count"]


def test_editable_callbacks_have_separate_state_and_no_cross_dependencies():
    regular_names = {
        "update_vertical_blocks_store", "render_vertical_blocks",
        "recalc_rho_dependent_recommendations", "build_preview_model_store",
    }
    dhexa_names = {
        "update_dhexa_vertical_blocks_store", "render_dhexa_vertical_blocks",
        "recalc_dhexa_vertical_recommendations", "update_dhexa_plan",
    }
    for name in regular_names | dhexa_names:
        callback = _named_callback(name)
        forbidden = "dhexa-vertical" if name in regular_names else "ws-vertical"
        dependencies = callback["inputs"] + callback["state"]
        assert not any(forbidden in item["id"] for item in dependencies)
    reference = _named_callback("update_dhexa_recommendations")
    assert not any("regular-period" in item["id"] for item in reference["inputs"])
    outputs = _named_callback("import_model_building_data_callback")["output"]
    assert {item.component_id for item in outputs} >= {
        "ws-vertical-first", "dhexa-vertical-first",
        "ws-vertical-factor", "dhexa-vertical-factor",
        "ws-vertical-blocks-store", "dhexa-vertical-blocks-store",
    }


def test_growth_edits_are_independent_and_use_the_same_block_editing(monkeypatch):
    regular = [{"count": 48, "factor": 1.2}]
    dhexa = copy.deepcopy(regular)
    _trigger(monkeypatch, {"type": "ws-pad-block-factor", "axis": "z", "index": 0})
    edited_regular = _function("update_vertical_blocks_store")(
        0, 0, [48], [1.3], regular, 1.2
    )
    assert dhexa == regular == [{"count": 48, "factor": 1.2}]
    _trigger(monkeypatch, {"type": "dhexa-pad-block-factor", "axis": "z", "index": 0})
    edited_dhexa = _function("update_dhexa_vertical_blocks_store")(
        0, 0, [48], [1.1], dhexa, 1.2
    )
    assert regular == dhexa == [{"count": 48, "factor": 1.2}]
    assert edited_regular == [{"count": 48.0, "factor": 1.3}]
    assert edited_dhexa == [{"count": 48.0, "factor": 1.1}]


@pytest.mark.parametrize("first,growth", [(50.0, 1.2), (None, 1.1)])
def test_vertical_edits_reach_reference_and_all_downstream_outputs(
    monkeypatch, first, growth
):
    payload, shared, parameters = _chain()
    old = _plan(parameters, payload)
    captured = []
    def capture(model):
        captured.append(model)
        return plan_dhexa_mesh(model)
    monkeypatch.setattr(callbacks, "plan_dhexa_mesh", capture)
    blocks = [{"count": parameters["vertical_count"], "factor": growth}]
    new = _plan(parameters, payload, first, blocks)
    assert new["initial_model"]["dz"] != old["initial_model"]["dz"]
    np.testing.assert_array_equal(captured[0]["dz"], new["initial_model"]["dz"])
    assert captured[0]["res_model"] is None
    # Regular edits keep the chosen layer count; growth edits change thickness/depth.
    assert new["metrics"]["initial_nz"] == old["metrics"]["initial_nz"]
    assert new["metrics"]["depth_km"] != old["metrics"]["depth_km"]
    assert new["metrics"]["estimated_global_total_cells"] != old["metrics"][
        "estimated_global_total_cells"
    ]
    for key in ("dx", "dy"):
        np.testing.assert_array_equal(captured[0][key], _reference(parameters, payload)[key])
        assert new["initial_model"][key] == old["initial_model"][key]
    for before, after in zip(old["cuboids"]["items"], new["cuboids"]["items"]):
        for key in ("a_km", "b_km", "lh_km", "subdivision_level"):
            assert before[key] == after[key]
    assert [item["c_km"] for item in new["cuboids"]["items"]] != [
        item["c_km"] for item in old["cuboids"]["items"]
    ]
    assert new["cuboids"]["center_z_km"] != old["cuboids"]["center_z_km"]
    old_export = build_femtic_rectangular_meshgen(model=old["initial_model"], initial_resistivity=100)
    new_export = build_femtic_rectangular_meshgen(model=new["initial_model"], initial_resistivity=100)
    def z_grid(export):
        return export["text"].split("Z_COORDINATES")[1].split("INITIAL_RESISTIVITY")[0]
    assert z_grid(new_export) != z_grid(old_export)
    assert _function("update_dhexa_vertical_depth")(new) == (
        f'{sum(new["initial_model"]["dz"]):.1f}'
    )
    summary = _function("update_active_dhexa_plan")
    active, text, _ = summary("automatic", new, [], 0, 0, 0, 0)
    assert f'{new["metrics"]["estimated_global_total_cells"]:,}' in _component_text(text)
    generated = {
        "actual_final_elements": 123, "plan": dict(old, mode="automatic"),
        "obs_site_template": None, "topography_provenance": {"enabled": False},
    }
    actual = _function("update_dhexa_actual_metrics")
    assert "stale" in _component_text(actual(
        generated, None, active, False, None, False, None, 3, 3, 0.001
    ), locale="en")
    regular = _recommend_ws_parameters(
        stations_from_store_payload(payload), physical_recommendations=shared
    )
    assert regular["vertical_blocks"] == parameters["vertical_blocks"]
    if growth < 1.2:
        assert sum(new["initial_model"]["dz"]) < sum(old["initial_model"]["dz"])


@pytest.mark.parametrize("overrides", [
    {"rho": 400.0}, {"period_min": 0.1},
    {"period_max": 250.0}, {"depth_factor": 4.0},
])
def test_physical_update_matches_regular_reset_and_preserve_semantics(overrides):
    payload, shared, parameters = _chain(**overrides)
    current_blocks = [{"count": 9, "factor": 1.1}, {"count": 11, "factor": 1.3}]
    saved = copy.deepcopy(current_blocks)
    regular_result = _function("recalc_rho_dependent_recommendations")(
        5, shared, payload, [{"count": 6, "factor": 1.35}],
        [{"count": 6, "factor": 1.35}], 12, current_blocks,
    )
    dhexa_result = _function("recalc_dhexa_vertical_recommendations")(
        parameters, 12, current_blocks
    )
    assert dhexa_result == (regular_result[2], regular_result[3])
    assert dhexa_result[0] == parameters["vertical_first"]
    assert sum(int(item["count"]) for item in dhexa_result[1]) == parameters["vertical_count"]
    assert [item["factor"] for item in dhexa_result[1]] == [1.1, 1.3]
    assert current_blocks == saved


def test_repeat_import_restores_both_editors_from_recommendations(monkeypatch):
    from mtvis.mt_data_structures import MTDataset
    payload, _, _ = _chain()
    stations = stations_from_store_payload(payload)
    imported = _function("import_model_building_data_callback")
    globals_ = inspect.getclosurevars(imported).nonlocals
    monkeypatch.setattr(callbacks, "callback_context", SimpleNamespace(triggered_id="edi-upload"))
    # Existing import accepts real parser datasets; avoid file I/O in this focused test.
    reader = globals_["_read_model_building_source_dataset"]
    dataset = MTDataset(stations=stations)
    closure = next(
        cell for cell in imported.__closure__ if cell.cell_contents is reader
    )
    monkeypatch.setattr(closure, "cell_contents", lambda **kw: (dataset, 4, [], "edi", "EDI"))
    result = imported(["data:text/plain;base64,aW5wdXQ="], None, ["s.edi"], None, "open-street-map", "no_labels", 2, 2)
    outputs = _named_callback("import_model_building_data_callback")["output"]
    values = {item.component_id: value for item, value in zip(outputs, result)}
    assert len(result) == len(outputs)
    for field in ("first", "factor", "blocks-store"):
        assert values[f"dhexa-vertical-{field}"] == values[f"ws-vertical-{field}"]
    assert values["dhexa-vertical-factor"] == 1.2

    monkeypatch.setattr(closure, "cell_contents", lambda **kw: (MTDataset(), 0, [], "edi", "EDI"))
    failed = imported(["invalid"], None, ["s.edi"], None, "open-street-map", "no_labels", 2, 2)
    assert len(failed) == len(outputs)
    from dash import no_update
    assert all(
        value is no_update for item, value in zip(outputs, failed)
        if item.component_id.startswith("dhexa-vertical-")
    )


def test_add_remove_handles_all_triggers_and_validation_matches_regular(monkeypatch):
    current = [{"count": 10, "factor": 1.1}]
    _trigger(
        monkeypatch,
        {"type": "dhexa-pad-block-factor", "axis": "z", "index": 0},
        "dhexa-vertical-blocks-add",
    )
    editor = _function("update_dhexa_vertical_blocks_store")
    added = editor(1, 0, [10], [1.1], current, 1.3)
    assert added == [{"count": 5.0, "factor": 1.3}] * 2
    _trigger(monkeypatch, "dhexa-vertical-blocks-remove")
    assert editor(1, 1, [5, 5], [1.3, 1.3], added, 1.2) == [
        {"count": 10.0, "factor": 1.2}
    ]
    with pytest.raises(PreventUpdate):
        editor(1, 2, [10], [1.2], current, 1.2)
    _trigger(monkeypatch, {"type": "dhexa-pad-block-factor", "axis": "z", "index": 0})
    for count, growth in ((-1, 1.2), (1, -1), (1, float("nan")), (None, 1.2)):
        with pytest.raises(PreventUpdate):
            editor(0, 0, [count], [growth], current, 1.2)


def test_vertical_layout_matches_regular_controls_and_has_no_air_controls():
    from test_main_layout import _find_component_by_id
    for field in ("vertical-first", "vertical-factor", "vertical-blocks-add",
                  "vertical-blocks-remove", "vertical-count", "depth-z-info"):
        regular = _find_component_by_id(app.layout, f"ws-{field}")
        dhexa = _find_component_by_id(app.layout, f"dhexa-{field}")
        assert regular is not None and dhexa is not None
        regular_props = regular.to_plotly_json()["props"].copy()
        dhexa_props = dhexa.to_plotly_json()["props"].copy()
        regular_props.pop("id")
        dhexa_props.pop("id")
        assert regular_props == dhexa_props
    regular_rows = _make_padding_block_editor_rows("z", [{"count": 10, "factor": 1.1}])
    dhexa_rows = _make_padding_block_editor_rows(
        "z", [{"count": 10, "factor": 1.1}], id_prefix="dhexa"
    )
    encode = lambda item: json.dumps(item.to_plotly_json(), default=lambda x: x.to_plotly_json())
    assert encode(regular_rows[0]).replace("ws-pad-block", "dhexa-pad-block").replace(
        "regular-block-z-", "dhexa-block-z-"
    ) == encode(dhexa_rows[0])
    for name in ("update_dhexa_plan", "update_dhexa_vertical_blocks_store"):
        callback = _named_callback(name)
        assert not any("air" in item["id"] for item in callback["inputs"] + callback["state"])


def test_dash_plan_update_uses_editor_inputs_and_invalid_first_clears_plan():
    payload, _, parameters = _chain()
    callback = _named_callback("update_dhexa_plan")
    output = next(key for key, value in app.callback_map.items() if value is callback)
    inputs = [
        dict(item, value=value)
        for item, value in zip(callback["inputs"], [
            parameters, payload, 50, [{"count": 48, "factor": 1.1}],
        ])
    ]
    def post():
        return app.server.test_client().post("/_dash-update-component", json={
            "output": output,
            "outputs": [
                {"id": "dhexa-plan-store", "property": "data"},
                {"id": "dhexa-plan-validation", "property": "children"},
            ],
            "inputs": inputs, "state": [],
            "changedPropIds": ["dhexa-vertical-first.value", "dhexa-vertical-blocks-store.data"],
        })
    response = post()
    assert response.status_code == 200
    assert response.get_json()["response"]["dhexa-plan-store"]["data"]["initial_model"]["dz"][0] == 50
    inputs[3]["value"] = [{"count": 90, "factor": 1.1}]
    changed_count = post().get_json()["response"]["dhexa-plan-store"]["data"]
    assert changed_count["metrics"]["initial_nz"] == 90
    assert len(changed_count["initial_model"]["dz"]) == 90
    inputs[2]["value"] = None
    assert post().get_json()["response"]["dhexa-plan-store"]["data"] is None


def test_dhexa_vertical_output_ownership_and_acyclic_recommendation_chain():
    names = (
        "import_model_building_data_callback", "recalc_dhexa_vertical_recommendations",
        "update_dhexa_vertical_blocks_store", "render_dhexa_vertical_blocks",
        "update_dhexa_plan", "update_dhexa_vertical_depth",
    )
    owners = {}
    for name in names:
        callback = _named_callback(name)
        outputs = callback["output"]
        if not isinstance(outputs, list):
            outputs = [outputs]
        for output in outputs:
            if output.component_id.startswith("dhexa-"):
                key = (output.component_id, output.component_property)
                owners.setdefault(key, []).append(output)
    assert all(
        sum(not output.allow_duplicate for output in outputs) == 1
        for outputs in owners.values()
    )
    recommendation = _named_callback("recalc_dhexa_vertical_recommendations")
    assert [item["id"] for item in recommendation["inputs"]] == [
        "dhexa-recommendations-store"
    ]
    reference = _named_callback("update_dhexa_recommendations")
    assert not any("vertical" in item["id"] for item in reference["inputs"])
    assert not any("plan" in item["id"] for item in recommendation["inputs"])
