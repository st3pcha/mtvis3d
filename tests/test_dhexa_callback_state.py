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
        ("ws-origin-easting", "value"),
        ("ws-origin-northing", "value"),
    }
    assert ("ws-cells-between-points", "value") not in reference_inputs
    assert ("ws-depth-factor", "value") not in reference_inputs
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
