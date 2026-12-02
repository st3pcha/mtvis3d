import pytest

from mtvis.app import app
from mtvis.i18n import translate
from mtvis.io_parsers import project_stations_to_model_xy_m
from mtvis.model_building_helpers import _recommend_ws_parameters, stations_to_store_payload
from mtvis.mt_data_structures import Component, ComponentData, FrequencyData, StationData


def _callback(output_fragment):
    return next(
        callback
        for output, callback in app.callback_map.items()
        if output_fragment in output
    )


def _dependencies(callback, kind):
    return {
        (item["id"], item["property"])
        for item in callback[kind]
    }


def _callback_function(output_fragment):
    return _callback(output_fragment)["callback"].__wrapped__


def _live_chain_fixture():
    stations = []
    for index, (east, north) in enumerate(
        ((0.0, 0.0), (5000.0, 0.0), (0.0, 5000.0), (5000.0, 5000.0))
    ):
        frequencies = [
            FrequencyData(
                period=period,
                zxy=ComponentData(period, Component.ZXY, 1.0, 0.0, 0.1),
            )
            for period in (1.0, 1000.0)
        ]
        stations.append(
            StationData(
                name=f"S{index}",
                lat=24.8 + north / 1_000_000.0,
                lon=92.8 + east / 1_000_000.0,
                x=east,
                y=north,
                z=0.0,
                frequencies=frequencies,
            )
        )

    projection = project_stations_to_model_xy_m(stations=stations, model_epsg=None)
    for station, east, north in zip(
        stations, projection["east"], projection["north"]
    ):
        station.x = float(east)
        station.y = float(north)

    parameters = _recommend_ws_parameters(
        stations,
        default_rho=100.0,
        cells_between_points=5.0,
    )
    return (
        stations_to_store_payload(stations),
        {"short_period_pd_q10": parameters["short_period_pd_q10"]},
        parameters,
    )


def _run_automatic_plan_chain(payload, meta, parameters, *, rho, period_max):
    reference = _callback_function("dhexa-recommendations-store.data")(
        payload,
        meta,
        1.0,
        period_max,
        rho,
        2.0,
        parameters["local_origin_east"],
        parameters["local_origin_north"],
    )
    automatic = _callback_function("dhexa-plan-store.data")(
        reference, payload, reference["vertical_first"], reference["vertical_blocks"]
    )[0]
    active = _callback_function("dhexa-active-plan-store.data")(
        "automatic", automatic, [], 0.0, 0.0, 0.0, 0.0
    )[0]
    return automatic, active


def _post_slice_update(client, payload, plan, active_tab, changed_properties):
    output = next(
        key for key in app.callback_map if "ws-slice-xy-title.children" in key
    )
    outputs = [
        {"id": "ws-slice-xy-graph", "property": "figure"},
        {"id": "ws-slice-xz-graph", "property": "figure"},
        {"id": "ws-slice-yz-graph", "property": "figure"},
        {"id": "ws-slice-xy-title", "property": "children"},
        {"id": "ws-slice-xz-title", "property": "children"},
        {"id": "ws-slice-yz-title", "property": "children"},
    ]
    inputs = [
        {"id": "edi-stations-store", "property": "data", "value": payload},
        {"id": "ws-preview-model-store", "property": "data", "value": None},
        {"id": "slice-zoom-core-chip", "property": "checked", "value": False},
        {"id": "edi-station-label-mode", "property": "value", "value": "no_labels"},
        {"id": "dhexa-active-plan-store", "property": "data", "value": plan},
        {"id": "mesh-strategy-tabs", "property": "value", "value": active_tab},
    ]
    return client.post(
        "/_dash-update-component",
        json={
            "output": output,
            "outputs": outputs,
            "inputs": inputs,
            "state": [],
            "changedPropIds": changed_properties,
        },
    )


def _component_text(value, locale="ru"):
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        return " ".join(_component_text(item, locale) for item in value)
    props = getattr(value, "to_plotly_json", lambda: {})().get("props", {})
    if "data-i18n-presentation" in props:
        return props["data-i18n-presentation"][locale][0]
    return _component_text(props.get("children"), locale) if value is not None else ""


def _regular_preview(nx=223, ny=98):
    return {
        "dx": [1000.0] * nx,
        "dy": [1000.0] * ny,
        "dz": [1.0] + [700.0] * 47,
        "origin": [0.0, 0.0, 0.0],
        "topography_air_layers": 0,
    }


def test_strategy_tab_only_drives_explicit_preview_callbacks():
    affected_outputs = {
        output
        for output, callback in app.callback_map.items()
        if ("mesh-strategy-tabs", "value") in _dependencies(callback, "inputs")
    }

    assert len(affected_outputs) == 4
    assert "dhexa-preview-label.children" in affected_outputs
    assert "regular-export-controls.style" in affected_outputs
    assert any(output.startswith("model-building-graph.figure@") for output in affected_outputs)
    assert any("ws-slice-xy-graph.figure" in output for output in affected_outputs)

    slices = _callback("ws-slice-xy-graph.figure")
    assert ("dhexa-active-plan-store", "data") in _dependencies(slices, "inputs")


@pytest.mark.parametrize(
    ("new_rho", "new_period_max"),
    ((400.0, 1000.0), (100.0, 250.0)),
)
def test_live_dhexa_plan_change_redraws_slices_without_tab_switch(
    new_rho, new_period_max
):
    payload, meta, parameters = _live_chain_fixture()
    old_automatic, old_active = _run_automatic_plan_chain(
        payload, meta, parameters, rho=100.0, period_max=1000.0
    )
    new_automatic, new_active = _run_automatic_plan_chain(
        payload, meta, parameters, rho=new_rho, period_max=new_period_max
    )

    assert new_automatic != old_automatic
    assert new_active != old_active
    assert (
        new_active["metrics"]["estimated_global_total_cells"]
        != old_active["metrics"]["estimated_global_total_cells"]
    )

    client = app.server.test_client()
    old_slices = _post_slice_update(
        client,
        payload,
        old_active,
        "dhexa",
        ["dhexa-active-plan-store.data"],
    )
    live_slices = _post_slice_update(
        client,
        payload,
        new_active,
        "dhexa",
        ["ws-preview-model-store.data", "dhexa-active-plan-store.data"],
    )
    switched_slices = _post_slice_update(
        client,
        payload,
        new_active,
        "dhexa",
        ["mesh-strategy-tabs.value"],
    )

    assert old_slices.status_code == 200
    assert live_slices.status_code == 200
    assert switched_slices.status_code == 200
    old, live, switched = (
        response.get_json()["response"] for response in (old_slices, live_slices, switched_slices)
    )
    for result in (old, live, switched):
        for component_id, props in result.items():
            if component_id.endswith("-graph"):
                assert props["figure"]["layout"].pop("uirevision").startswith("mesh-slices-")
    assert live != old
    assert switched == live


def test_regular_ignores_dhexa_only_slice_update():
    payload, meta, parameters = _live_chain_fixture()
    _, active = _run_automatic_plan_chain(
        payload, meta, parameters, rho=400.0, period_max=1000.0
    )

    response = _post_slice_update(
        app.server.test_client(),
        payload,
        active,
        "regular",
        ["dhexa-active-plan-store.data"],
    )

    assert response.status_code == 204


def test_manual_dhexa_keeps_cuboids_but_redraws_evaluated_domain():
    payload, meta, parameters = _live_chain_fixture()
    old_automatic, _ = _run_automatic_plan_chain(
        payload, meta, parameters, rho=100.0, period_max=1000.0
    )
    new_automatic, _ = _run_automatic_plan_chain(
        payload, meta, parameters, rho=400.0, period_max=1000.0
    )
    cuboids = old_automatic["cuboids"]
    rows = [
        {name: item[name] for name in ("a_km", "b_km", "c_km", "lh_km")}
        for item in cuboids["items"]
    ]
    evaluate = _callback_function("dhexa-active-plan-store.data")
    controls = (
        rows,
        cuboids["center_x_km"],
        cuboids["center_y_km"],
        cuboids["center_z_km"],
        cuboids["rotation_deg"],
    )
    old_active = evaluate("manual", old_automatic, *controls)[0]
    new_active = evaluate("manual", new_automatic, *controls)[0]

    assert [
        {name: item[name] for name in ("a_km", "b_km", "c_km", "lh_km")}
        for item in new_active["cuboids"]["items"]
    ] == rows
    assert new_active["initial_model"] != old_active["initial_model"]

    old_slices = _post_slice_update(
        app.server.test_client(),
        payload,
        old_active,
        "dhexa",
        ["dhexa-active-plan-store.data"],
    )
    new_slices = _post_slice_update(
        app.server.test_client(),
        payload,
        new_active,
        "dhexa",
        ["ws-preview-model-store.data", "dhexa-active-plan-store.data"],
    )
    assert new_slices.status_code == 200
    assert new_slices.data != old_slices.data


def test_recommendations_do_not_overwrite_manual_global_or_custom_obs_rows():
    automatic = _callback("dhexa-plan-store.data")
    reference = _callback("dhexa-recommendations-store.data")
    regular = _callback("regular-recommendations-store.data")
    manual_editor = _callback("dhexa-manual-cuboids-table.data")
    custom_obs = _callback("obs-site-custom-table.data")

    automatic_inputs = _dependencies(automatic, "inputs")
    assert automatic_inputs == {
        ("dhexa-recommendations-store", "data"),
        ("edi-stations-store", "data"),
        ("dhexa-vertical-first", "value"),
        ("dhexa-vertical-blocks-store", "data"),
    }
    assert ("ws-preview-model-store", "data") not in automatic_inputs

    reference_inputs = _dependencies(reference, "inputs")
    assert reference_inputs == {
        ("edi-stations-store", "data"),
        ("model-building-meta-store", "data"),
        ("dhexa-period-min", "value"),
        ("dhexa-period-max", "value"),
        ("dhexa-initial-resistivity", "value"),
        ("dhexa-depth-factor", "value"),
        ("dhexa-origin-easting", "value"),
        ("dhexa-origin-northing", "value"),
    }
    regular_inputs = _dependencies(regular, "inputs")
    assert {
        ("model-building-meta-store", "data"),
        ("regular-period-min", "value"),
        ("regular-period-max", "value"),
        ("regular-initial-resistivity", "value"),
        ("regular-depth-factor", "value"),
        ("regular-origin-easting", "value"),
        ("regular-origin-northing", "value"),
    } <= regular_inputs
    assert ("ws-cells-between-points", "value") not in reference_inputs
    assert ("ws-cells-between-points", "value") not in regular_inputs
    assert not any(item[0].startswith("ws-core-") for item in reference_inputs)
    assert not any(item[0].startswith("ws-pad-") for item in reference_inputs)
    assert not any(item[0].startswith("ws-vertical-") for item in reference_inputs)
    assert ("dhexa-plan-store", "data") in _dependencies(manual_editor, "state")
    assert ("dhexa-plan-store", "data") not in _dependencies(manual_editor, "inputs")
    assert ("obs-site-auto-template-store", "data") in _dependencies(custom_obs, "state")
    assert ("obs-site-auto-template-store", "data") not in _dependencies(custom_obs, "inputs")


def test_automatic_dhexa_core_target_is_one_third_characteristic_spacing():
    payload, meta, parameters = _live_chain_fixture()

    automatic, _ = _run_automatic_plan_chain(
        payload, meta, parameters, rho=100.0, period_max=1000.0
    )

    spacing_km = automatic["metrics"]["station_spacing_km"]
    expected_target_km = round(100.0 * spacing_km / 3.0) / 100.0
    assert automatic["metrics"]["core_resolution_km"] == pytest.approx(
        expected_target_km
    )


def test_generation_uses_current_selected_plans_and_only_button_triggers_it():
    generation = _callback("dhexa-generated-metrics-store.data")
    dhexa_validation = _callback("dhexa-generate-button.disabled")
    actual_metrics = _callback("dhexa-actual-metrics.children")

    assert _dependencies(generation, "inputs") == {
        ("dhexa-generate-button", "n_clicks"),
    }
    assert "femtic-generate-button.disabled" not in app.callback_map
    assert _dependencies(dhexa_validation, "inputs") == {
        ("dhexa-active-plan-store", "data"),
        ("obs-site-enabled", "checked"),
        ("obs-site-active-template-store", "data"),
    }
    state = _dependencies(generation, "state")
    assert ("dhexa-active-plan-store", "data") in state
    assert ("obs-site-enabled", "checked") in state
    assert ("obs-site-active-template-store", "data") in state
    assert ("source-topography-store", "data") in state
    assert ("source-topography-meta-store", "data") in state
    assert ("dhexa-topography-decimation", "value") in state
    actual_inputs = _dependencies(actual_metrics, "inputs")
    assert ("ws-preview-model-store", "data") in actual_inputs
    assert {
        ("dhexa-use-topography-checkbox", "checked"),
        ("source-topography-meta-store", "data"),
        ("source-topography-store", "data"),
        ("dhexa-topography-decimation", "value"),
        ("dhexa-topography-max-points", "value"),
        ("dhexa-topography-search-radius", "value"),
        ("dhexa-topography-epsilon", "value"),
    } <= actual_inputs
    assert not any(
        component.startswith("topography-land-taper-")
        or component in {
            "topography-sampling-mode",
            "topography-ocean-mode",
            "topography-ocean-resistivity",
            "topography-ocean-fix-threshold",
            "topography-ocean-station-position",
        }
        for component, _ in actual_inputs
    )


def test_summary_estimate_follows_automatic_and_manual_active_plan():
    payload, meta, parameters = _live_chain_fixture()
    automatic, active = _run_automatic_plan_chain(
        payload, meta, parameters, rho=100.0, period_max=1000.0
    )
    summary = _callback_function("dhexa-active-plan-store.data")

    automatic_text = _component_text(
        summary("automatic", automatic, [], 0.0, 0.0, 0.0, 0.0)[1], locale="en",
    )
    assert (
        f"Rough D-Hexa global total estimate: "
        f"{active['metrics']['estimated_global_total_cells']:,}"
    ) in automatic_text

    cuboids = automatic["cuboids"]
    rows = [
        {
            "a_km": item["a_km"],
            "b_km": item["b_km"],
            "c_km": item["c_km"],
            "lh_km": item["lh_km"] * 1.5,
        }
        for item in cuboids["items"]
    ]
    manual, manual_summary, _ = summary(
        "manual",
        automatic,
        rows,
        cuboids["center_x_km"],
        cuboids["center_y_km"],
        cuboids["center_z_km"],
        cuboids["rotation_deg"],
    )
    manual_text = _component_text(manual_summary, locale="en")
    assert manual["metrics"]["estimated_global_total_cells"] != active["metrics"][
        "estimated_global_total_cells"
    ]
    assert (
        f"Rough D-Hexa global total estimate: "
        f"{manual['metrics']['estimated_global_total_cells']:,}"
    ) in manual_text


def test_generated_total_is_current_only_for_the_same_plan_and_obs_state(monkeypatch):
    from test_branch_data_ownership import (
        _export, _install_source, _dhexa_status, _invoke, _prepare_values, _recommend_and_plan,
    )
    _install_source(monkeypatch)
    values = _prepare_values()
    _recommend_and_plan(values)
    old_plan = values["dhexa-active-plan-store"]
    _, result = _export("dhexa", values, monkeypatch)
    generated = dict(result[2], actual_final_elements=267_360)
    values["dhexa-generated-metrics-store"] = generated
    values["dhexa-initial-resistivity"] = 400.
    _recommend_and_plan(values)
    new_plan = values["dhexa-active-plan-store"]
    values["dhexa-initial-resistivity"] = 100.
    values["dhexa-active-plan-store"] = old_plan
    regular_preview = _regular_preview()
    changed_regular_preview = _regular_preview(nx=224)
    regular_info = _callback_function("femtic-total-cells-info.children")(regular_preview)[8]
    values["ws-preview-model-store"] = regular_preview
    current = _dhexa_status(values)
    values["ws-preview-model-store"] = changed_regular_preview
    changed_regular = _dhexa_status(values)
    values["ws-preview-model-store"] = regular_preview
    values["dhexa-active-plan-store"] = new_plan
    changed_plan = _dhexa_status(values)
    values["dhexa-active-plan-store"] = old_plan
    values["obs-site-enabled"] = False
    changed_obs = _dhexa_status(values)

    assert "Current Regular FEMTIC mesh total: 1,376,802 elements" in current
    assert "earth 1,048,992 + air 327,810" in current
    assert "D-Hexa has 80.6% fewer elements" in current
    assert translate("regular.current_femtic_mesh", "ru") in _component_text(regular_info)
    assert "1 376 802" in _component_text(regular_info)
    assert "global refinement + obs_site" in current
    assert "766,458" not in current
    assert changed_regular != current
    assert "Current Regular FEMTIC mesh total: 1,382,976 elements" in changed_regular
    assert "D-Hexa has 80.7% fewer elements" in changed_regular
    assert "Previous generated D-Hexa" not in changed_regular
    assert "stale" not in changed_regular
    assert generated["plan"] == old_plan
    assert "Previous generated D-Hexa total" in changed_plan
    assert "stale" in changed_plan
    assert "stale" in changed_obs


def test_generated_total_provenance_tracks_enabled_relief_and_dhexa_idw_only():
    from mtvis.callbacks.model_building_callbacks import (
        _dhexa_topography_provenance,
    )

    topography = {
        "source_name": "surface.xyz",
        "meta": {
            "source_name": "surface.xyz",
            "content_sha256": "abc",
            "decimation_factor": 2,
        },
    }
    meta = dict(topography["meta"])

    disabled = _dhexa_topography_provenance(
        False, topography, meta, 3, 3.0, 0.001
    )
    disabled_changed = _dhexa_topography_provenance(
        False, topography, meta, 8, 20.0, 0.5
    )
    enabled = _dhexa_topography_provenance(
        True, topography, meta, 3, 3.0, 0.001
    )

    assert disabled == disabled_changed == {"enabled": False}
    assert enabled == {
        "enabled": True,
        "source_name": "surface.xyz",
        "content_sha256": "abc",
        "source_sha256": None,
        "decimation_factor": 2,
        "max_points": 3,
        "search_radius_km": 3.0,
        "epsilon_km": 0.001,
    }
    assert enabled != _dhexa_topography_provenance(
        True, topography, meta, 4, 3.0, 0.001
    )
    changed_meta = {**meta, "content_sha256": "def"}
    assert enabled != _dhexa_topography_provenance(
        True, topography, changed_meta, 3, 3.0, 0.001
    )


def test_dhexa_summary_names_the_internal_reference_unambiguously():
    from mtvis.callbacks.model_building_callbacks import _dhexa_plan_summary

    plan = {
        "mode": "automatic",
        "metrics": {
            "station_spacing_km": 5.0,
            "core_resolution_km": 1.0,
            "achieved_min_edge_km": 1.0,
            "initial_nx": 2,
            "initial_ny": 2,
            "initial_nz": 2,
            "initial_cells": 8,
            "domain_east_km": 10.0,
            "domain_north_km": 10.0,
            "depth_km": 5.0,
            "first_vertical_cell_km": 0.1,
            "reference_regular_cells": 100,
            "estimated_global_total_cells": 80,
        },
        "cuboids": {
            "center_x_km": 0.0,
            "center_y_km": 0.0,
            "center_z_km": 0.0,
            "rotation_deg": 0.0,
            "items": [
                {
                    "lh_km": 1.0,
                    "a_km": 2.0,
                    "b_km": 2.0,
                    "c_km": 2.0,
                    "expected_edge_km": 1.0,
                }
            ],
        },
        "warnings": [],
    }

    text = _component_text(_dhexa_plan_summary(plan, 267_360, 766_458), locale="en")
    assert "Characteristic station spacing" in text
    assert "Automatic D-Hexa core/background edge target" in text
    assert "temporary spacing heuristic" not in text
    assert "Internal D-Hexa reference envelope: 100 earth cells" in text
    assert "Internal D-Hexa reference envelope total: 766,458 elements" in text
    assert "Actual generated D-Hexa total: 267,360 elements" in text
    assert "Rough D-Hexa global total estimate: 80" in text
    assert "air included, obs_site and residual balancing excluded" in text
    assert "%" not in text
    assert "Reference Regular" not in text
    assert "Current Regular" not in text
