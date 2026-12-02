import copy
import inspect
import logging
from unittest.mock import Mock

import plotly.graph_objects as go
import pytest

from mtvis.callbacks import analysis_callbacks
from test_visualization_loading import OBS_TEXT, _LoadApp


TARGETS = {
    "update_observed_curve_page_max",
    "create_obs_curves_section_callback",
    "refresh_observed_station_options",
    "update_visualization",
}
TEXT_INPUT = {"id": "profile-stations-info", "property": "children"}
DATA_INPUT = {"id": "loaded-data-version", "property": "data"}


@pytest.fixture
def load_app(monkeypatch):
    vtk = Mock(return_value={"scene_children": [], "status_children": []})
    monkeypatch.setattr(_LoadApp, "_record_vtk_call", vtk)
    harness = _LoadApp()
    curves = Mock(return_value=go.Figure(go.Scatter(x=[1, 2], y=[10, 20])))
    curves.return_value.update_layout(height=320)
    dependencies = dict.fromkeys(inspect.signature(analysis_callbacks.register_analysis_callbacks).parameters)
    dependencies.update(
        app=harness.app, logger=logging.getLogger(__name__),
        get_runtime_state=harness.runtime.get_runtime_state,
        create_obs_curves_sections_plotly=curves,
    )
    analysis_callbacks.register_analysis_callbacks(**dependencies)
    return harness, vtk, curves


def _specs(app):
    return {spec["callback"].__wrapped__.__name__: spec
            for spec in app.callback_map.values() if "callback" in spec}


def _values():
    return {
        ("main-tabs", "value"): "observed-curves",
        ("observed-curves-view-mode", "value"): "grid",
        ("observed-curves-z-components", "value"): ["xy"],
        ("observed-curves-stations-per-page", "value"): 1,
        ("observed-curves-page", "value"): 2,
        ("observed-curves-station-select", "value"): "1",
        ("observed-curves-station-multiselect", "value"): ["0", "1"],
        ("observed-curves-outdated", "data"): True,
    }


def test_full_registered_dependency_graph_has_no_caption_consumers():
    from mtvis.app import app

    response = app.server.test_client().get("/_dash-dependencies")
    assert response.status_code == 200
    dependencies = response.get_json()
    assert all(TEXT_INPUT not in spec["inputs"] for spec in dependencies
               if "vis-dynamic-text" not in spec["output"])
    outputs = [spec["output"] for spec in dependencies]
    assert len(outputs) == len(set(outputs))
    specs = _specs(app)
    for name in TARGETS:
        assert DATA_INPUT in specs[name]["inputs"]
        entry = next(item for item in dependencies if item["output"] == next(
            key for key, value in app.callback_map.items() if value is specs[name]))
        assert not entry["prevent_initial_call"]
    # Every caption writer also publishes the real data event in the same response.
    producers = [spec for spec in dependencies if "profile-stations-info.children" in spec["output"]]
    assert len(producers) == 4  # clear plus grid/obs/mod load callbacks
    assert all("loaded-data-version.data" in spec["output"] for spec in producers)


def test_text_event_has_no_registered_route_to_computation(load_app, monkeypatch):
    harness, vtk, curves = load_app
    def forbidden(*args, **kwargs):
        pytest.fail("Display text reached numerical work")

    monkeypatch.setattr(harness.runtime, "decode_uploaded_text", forbidden)
    monkeypatch.setattr(harness.runtime, "create_profile_heatmap_plotly", forbidden)
    before = harness.runtime.get_runtime_state()
    # A Dash renderer schedules callbacks by their registered Inputs, not by Outputs.
    triggered = [spec for spec in harness.app.callback_map.values() if TEXT_INPUT in spec["inputs"]]
    assert triggered == []
    vtk.assert_not_called()
    curves.assert_not_called()
    assert harness.runtime.get_runtime_state() == before


@pytest.mark.parametrize("upload_id", ["vis-obs-dat-upload", "vis-model-dat-upload"])
def test_load_replace_and_clear_still_update_stations_pages_and_curves(load_app, upload_id):
    harness, vtk, curves = load_app
    values = _values()
    for text, expected_count in [(OBS_TEXT, 2), (OBS_TEXT.replace("ST02", "ST03"), 2)]:
        response = harness.upload(upload_id, text, "data.dat")
        assert response.status_code == 200
        published = response.get_json()["response"]
        values["loaded-data-version", "data"] = published["loaded-data-version"]["data"]
        stations = harness.call("observed-curves-station-identities.data", values, "loaded-data-version.data")
        assert stations.status_code == 200
        options = stations.get_json()["response"]["observed-curves-station-select"]["data"]
        assert len(options) == expected_count
        assert [option["value"] for option in options] == ["0", "1"]
        assert options[-1]["label"] == ("ST03" if "ST03" in text else "ST02")
        page = harness.call("observed-curves-page.max", values, "loaded-data-version.data")
        assert page.get_json()["response"]["observed-curves-page"] == {"max": 2, "value": 2}
        figure = harness.call("observed-curves-section.children", values, "loaded-data-version.data")
        assert figure.status_code == 200
        children = figure.get_json()["response"]["observed-curves-section"]["children"]["props"]["children"]
        assert children[1]["props"]["figure"]["data"][0]["y"] == [10, 20]
    assert curves.call_count == 2
    previous_version = values["loaded-data-version", "data"]
    cleared = harness.call("vis-file-set-panel.children", {}, "vis-clear-loaded-data.n_clicks")
    assert cleared.status_code == 200
    version = cleared.get_json()["response"]["loaded-data-version"]["data"]
    assert version["generation"] > previous_version["generation"]
    values["loaded-data-version", "data"] = version
    stations = harness.call("observed-curves-station-identities.data", values, "loaded-data-version.data")
    assert stations.get_json()["response"]["observed-curves-station-select"] == {"data": [], "value": None}
    page = harness.call("observed-curves-page.max", values, "loaded-data-version.data")
    assert page.get_json()["response"]["observed-curves-page"] == {"max": 1, "value": 1}
    assert harness.call("observed-curves-section.children", values, "loaded-data-version.data").status_code == 200
    assert curves.call_count == 2
    vtk.assert_not_called()


@pytest.mark.parametrize("event", [
    "loaded-data-version.data", "active-profile-store.data", "field-dropdown.value",
])
def test_vtk_keeps_data_profile_and_parameter_triggers(load_app, event):
    harness, vtk, _curves = load_app
    profile = {"points": [{"x": 0., "y": 0.}, {"x": 1., "y": 1.}], "corridor_width_km": 2.}
    snapshot = copy.deepcopy(profile)
    values = {("active-profile-store", "data"): profile,
              ("field-dropdown", "value"): "Cell:resistivity",
              ("use-profile-cut", "value"): ["enabled"],
              ("invert-profile-cut", "value"): [],
              ("show-stations", "value"): []}
    response = harness.call("vtk-viewer.children", values, event)
    assert response.status_code == 200
    vtk.assert_called_once()
    assert vtk.call_args.kwargs["field_name"] == "resistivity"
    assert vtk.call_args.kwargs["profile_points"].tolist() == [[0., 0.], [1., 1.]]
    assert vtk.call_args.kwargs["use_profile"] is True
    assert profile == snapshot


def test_hidden_curves_stay_lazy_and_label_refresh_preserves_no_update(load_app):
    harness, vtk, curves = load_app
    harness.upload("vis-obs-dat-upload", OBS_TEXT, "obs.dat")
    values = {**_values(), ("main-tabs", "value"): "visualization"}
    response = harness.call("observed-curves-section.children", values, "loaded-data-version.data")
    assert response.get_json()["response"] == {"observed-curves-outdated": {"data": True}}
    # Caption changes cannot mark curves stale; a real label event only patches existing text.
    response = harness.call("observed-curves-section.children", values, "station-labels-version.data")
    assert response.status_code == 200
    assert response.get_json()["response"] == {}
    assert harness.call("vtk-viewer.children", {}, "colormap-dropdown.value").status_code == 204
    vtk.assert_not_called()
    curves.assert_not_called()
