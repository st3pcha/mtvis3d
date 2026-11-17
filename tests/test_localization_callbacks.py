import copy
from types import SimpleNamespace

import pytest

from mtvis.callbacks.localization_callbacks import PILOT_LABELS
from mtvis.i18n import resolve_locale, translate
from test_main_layout import _find_component_by_id
from test_visualization_loading import _LoadApp
from test_visualization_loading import OBS_TEXT
from test_rho_z_export import _grid


@pytest.fixture
def application():
    from mtvis import app
    return app


def test_selector_and_registered_outputs_are_text_only(application):
    app = application.app
    selector = _find_component_by_id(app.layout, "ui-language")
    assert selector.value == "ru"
    assert selector.data == [{"label": "RU", "value": "ru"}, {"label": "EN", "value": "en"}]
    assert selector.persistence is True and selector.persistence_type == "local"
    dependencies = app.server.test_client().get("/_dash-dependencies").get_json()
    assert len({item["output"] for item in dependencies}) == len(dependencies)
    consumers = [item for item in dependencies if {"id": "ui-language", "property": "value"} in item["inputs"]]
    assert len(consumers) == 1
    assert not consumers[0]["prevent_initial_call"]
    for component_id, prop, key in PILOT_LABELS:
        assert prop in ("children", "label")
        component = _find_component_by_id(app.layout, component_id)
        assert getattr(component, prop) == translate(key, "ru")
        # There is no downstream route from translated properties to scientific work.
        assert all({"id": component_id, "property": prop} not in item["inputs"] for item in dependencies)


@pytest.mark.parametrize("locale", ["ru", "en", "ru", "en", "en", "unknown", "zh-CN", None])
def test_real_dash_requests_preserve_state_and_never_compute(application, monkeypatch, locale):
    from mtvis import io_parsers, sections_plotting, vtk_render

    observations = io_parsers.read_modem_content(OBS_TEXT, source_name="obs.dat", units="km")
    monkeypatch.setattr(application.runtime, "obs_data", observations)
    monkeypatch.setattr(application.runtime, "cache_dataset", _grid())
    monkeypatch.setattr(application.runtime, "slot_load_seq", {"grid": 7, "obs": 8, "mod": 0})
    numerical_snapshot = copy.deepcopy(observations)

    def forbidden(*args, **kwargs):
        pytest.fail("Language selection invoked numerical work")

    for module, name in [
        (io_parsers, "read_modem_content"),
        (io_parsers, "build_modem_ws_model_from_stations"),
        (vtk_render, "create_vtk_visualization"),
        (sections_plotting, "create_profile_heatmap_plotly"),
        (sections_plotting, "create_obs_curves_sections_plotly"),
        (sections_plotting, "create_inversion_rms_plotly"),
    ]:
        monkeypatch.setattr(module, name, forbidden)
    before = application.runtime.get_runtime_state()
    labels = copy.deepcopy(application.LABELS)
    layout = repr(application.app.layout)
    values = {("ui-language", "value"): locale,
              ("active-profile-store", "data"): {"points": [{"x": 1, "y": 2}]},
              ("main-tabs", "value"): "2d-slices", ("slice-max-depth", "value"): 12.3}
    snapshot = copy.deepcopy(values)
    response = _LoadApp.call(SimpleNamespace(app=application.app), "tab-model-building-label.children",
                             values, "ui-language.value")
    assert response.status_code == 200
    payload = response.get_json()["response"]
    assert payload == {component_id: {prop: translate(key, resolve_locale(locale))}
                       for component_id, prop, key in PILOT_LABELS}
    assert application.runtime.get_runtime_state() == before
    assert application.runtime.obs_data == numerical_snapshot
    assert application.LABELS == labels and application.runtime.labels is application.LABELS
    assert repr(application.app.layout) == layout
    assert values == snapshot


def test_independent_clients_and_repeated_roundtrip(application):
    app = application.app
    key, spec = next((key, spec) for key, spec in app.callback_map.items()
                     if {"id": "ui-language", "property": "value"} in spec["inputs"])
    clients = [app.server.test_client(), app.server.test_client()]
    for client, locale in [(clients[0], "en"), (clients[1], "ru"),
                           (clients[0], "en"), (clients[0], "ru")]:
        response = client.post("/_dash-update-component", json={
            "output": key,
            "outputs": [{"id": cid, "property": prop} for cid, prop, _ in PILOT_LABELS],
            "inputs": [{"id": "ui-language", "property": "value", "value": locale}],
            "state": [], "changedPropIds": ["ui-language.value"],
        })
        assert response.status_code == 200
        assert response.get_json()["response"]["tab-visualization-label"]["children"] == translate("tabs.visualization", locale)
