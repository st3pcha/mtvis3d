from mtvis.app import app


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


def _component_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        return " ".join(_component_text(item) for item in value)
    return _component_text(getattr(value, "children", None)) if value is not None else ""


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


def test_recommendations_do_not_overwrite_manual_global_or_custom_obs_rows():
    automatic = _callback("dhexa-plan-store.data")
    reference = _callback("dhexa-reference-parameters-store.data")
    shared = _callback("shared-physical-recommendations-store.data")
    manual_editor = _callback("dhexa-manual-cuboids-table.data")
    custom_obs = _callback("obs-site-custom-table.data")

    automatic_inputs = _dependencies(automatic, "inputs")
    assert automatic_inputs == {
        ("dhexa-reference-parameters-store", "data"),
        ("edi-stations-store", "data"),
    }

    reference_inputs = _dependencies(reference, "inputs")
    assert reference_inputs == {
        ("edi-stations-store", "data"),
        ("shared-physical-recommendations-store", "data"),
    }
    shared_inputs = _dependencies(shared, "inputs")
    assert {
        ("model-building-meta-store", "data"),
        ("dat-period-min", "value"),
        ("dat-period-max", "value"),
        ("ws-initial-resistivity", "value"),
        ("ws-depth-factor", "value"),
        ("ws-origin-easting", "value"),
        ("ws-origin-northing", "value"),
    } <= shared_inputs
    assert ("ws-cells-between-points", "value") not in reference_inputs
    assert ("ws-cells-between-points", "value") not in shared_inputs
    assert not any(item[0].startswith("ws-core-") for item in reference_inputs)
    assert not any(item[0].startswith("ws-pad-") for item in reference_inputs)
    assert not any(item[0].startswith("ws-vertical-") for item in reference_inputs)
    assert ("dhexa-plan-store", "data") in _dependencies(manual_editor, "state")
    assert ("dhexa-plan-store", "data") not in _dependencies(manual_editor, "inputs")
    assert ("obs-site-auto-template-store", "data") in _dependencies(custom_obs, "state")
    assert ("obs-site-auto-template-store", "data") not in _dependencies(custom_obs, "inputs")


def test_generation_uses_current_selected_plans_and_only_button_triggers_it():
    generation = _callback("dhexa-generated-metrics-store.data")
    dhexa_validation = _callback("dhexa-generate-button.disabled")

    assert _dependencies(generation, "inputs") == {
        ("femtic-generate-button", "n_clicks"),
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
            "estimated_final_cells": 80,
            "estimated_reduction_percent": 20.0,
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

    text = _component_text(_dhexa_plan_summary(plan))
    assert "Internal D-Hexa reference envelope: 100" in text
    assert "Reference Regular" not in text
