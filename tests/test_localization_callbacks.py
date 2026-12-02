import copy
from collections import Counter
import json
from types import SimpleNamespace

from plotly.utils import PlotlyJSONEncoder
import pytest

from mtvis.callbacks.localization_callbacks import CHOICE_LABELS, LABEL_PROPS, TEXT_LABELS
from mtvis.i18n import resolve_locale, translate
from mtvis.layout.main_layout import DHEXA_TABLE_COLUMNS, dhexa_table_columns
from test_main_layout import _find_component_by_id
from test_visualization_loading import _LoadApp
from test_visualization_loading import OBS_TEXT
from test_rho_z_export import _grid
from mtvis.sections_plotting import SLICE_RASTER_DEFAULT_SIZE


def _expected_payload(locale):
    payload = {}
    for component_id, prop, key in TEXT_LABELS:
        payload.setdefault(component_id, {})[prop] = translate(
            key, resolve_locale(locale), width=SLICE_RASTER_DEFAULT_SIZE[0],
            height=SLICE_RASTER_DEFAULT_SIZE[1],
            profile_selection=translate("vis.profile_selection", locale),
            draw_open_path=translate("vis.tool.draw_open_path", locale),
            slices=translate("tabs.slices", locale), pseudo=translate("tabs.pseudo", locale),
        )
    for component_id, prop, choices in CHOICE_LABELS:
        payload.setdefault(component_id, {})[prop] = [
            {"label": translate(key, resolve_locale(locale)), "value": value}
            for value, key in choices
        ]
    for table_id in DHEXA_TABLE_COLUMNS:
        payload[table_id] = {"columns": dhexa_table_columns(table_id, locale)}
    return payload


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
    status_ids = {"vtk-png-export-status", "inversion-rms-map-png-status", "inversion-rms-side-png-status",
                  "nlcg-log-png-status", "misfit-history-png-status", "observed-curves-png-status"}
    png_consumers = {item["output"].removesuffix(".children"): item for item in consumers
                     if item["output"].removesuffix(".children") in status_ids}
    assert png_consumers.keys() == status_ids
    assert len(consumers) == 11 + len(status_ids)
    for status_id, spec in png_consumers.items():
        source_id = "vtk-png-source" if status_id == "vtk-png-export-status" else status_id.replace("-status", "-source")
        assert spec["inputs"] == [{"id": source_id, "property": "data"}, {"id": "ui-language", "property": "value"}]
        assert spec["clientside_function"] and not spec["state"]
    consumers = [item for item in consumers if "tab-model-building-label.children" in item["output"]]
    assert len(consumers) == 1
    assert not consumers[0]["prevent_initial_call"]
    outputs = [output for spec in app.callback_map.values()
               for output in (spec["output"] if isinstance(spec["output"], list) else [spec["output"]])]
    owners = Counter((str(output.component_id) if isinstance(output.component_id, dict)
                      else output.component_id, output.component_property) for output in outputs)
    for component_id, props in _expected_payload("ru").items():
        component = _find_component_by_id(app.layout, component_id)
        for prop, text in props.items():
            assert prop in ("children", "label", "placeholder", "description", "data", "options", "columns")
            assert getattr(component, prop) == text
            assert owners[component_id, prop] == 1
            # There is no downstream route from translated properties to scientific work.
            assert all({"id": component_id, "property": prop} not in item["inputs"] for item in dependencies)
    assert len(consumers[0]["inputs"]) == 1 and not consumers[0]["state"]


@pytest.mark.parametrize("graph_id,container_id", [
    ("profile-heatmap-graph", "profile-heatmap-container"),
    ("pseudo-section-graph", "pseudo-section-container"),
])
def test_dynamic_graph_callback_registry_and_absent_graphs(application, monkeypatch, graph_id, container_id):
    from mtvis import sections_plotting

    app = application.app
    assert _find_component_by_id(app.layout, graph_id) is None
    assert _find_component_by_id(app.layout, container_id).children is None
    assert not app.config.suppress_callback_exceptions
    dependencies = app.server.test_client().get("/_dash-dependencies").get_json()
    assert len({item["output"] for item in dependencies}) == len(dependencies)
    callbacks = [item for item in dependencies
                 if item.get("no_output") and {"id": container_id, "property": "children"} in item["inputs"]]
    assert len(callbacks) == 1
    callback = callbacks[0]
    assert callback["no_output"] and not callback["prevent_initial_call"]
    assert app.callback_map[callback["output"]]["output"] == []
    assert callback["state"] == [{"id": graph_id, "property": "figure", "allow_optional": True}]
    # Missing graph IDs must have only optional dependencies, never required Outputs.
    for spec in app.callback_map.values():
        outputs = spec["output"] if isinstance(spec["output"], list) else [spec["output"]]
        assert all(output.component_id != graph_id for output in outputs)
        assert all(dep.get("allow_optional") for dep in spec["inputs"] + spec["state"]
                   if dep["id"] == graph_id)

    def forbidden(*args, **kwargs):
        pytest.fail("Absent-graph localization invoked scientific work")

    monkeypatch.setattr(sections_plotting, "create_profile_heatmap_plotly", forbidden)
    monkeypatch.setattr(sections_plotting, "create_multiple_pseudo_sections_plotly", forbidden)
    stale_figure = {"layout": {"xaxis": {"title": {"text": "old"}}, "meta": {
        "slice_text_bindings": [{"path": ["layout", "xaxis", "title", "text"],
                                 "key": "slice.figure.distance"}],
    }}}
    for children in (None, "", {"props": {"children": "Error"}}):
        for locale, trigger, live in [
            ("ru", None, None),
            ("en", "ui-language.value", None),
            ("ru", "ui-language.value", None),
            ("en", f"{container_id}.children", stale_figure),
        ]:
            response = app.server.test_client().post("/_dash-update-component", json={
                "output": callback["output"], "outputs": [],
                "inputs": [{"id": "ui-language", "property": "value", "value": locale},
                           {"id": container_id, "property": "children", "value": children}],
                "state": [{"id": graph_id, "property": "figure", "value": live}],
                "changedPropIds": [trigger] if trigger else [],
            })
            assert response.status_code == 204
            assert not response.data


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
        (sections_plotting, "create_multiple_pseudo_sections_plotly"),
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
    assert payload == _expected_payload(locale)
    assert application.runtime.get_runtime_state() == before
    assert application.runtime.obs_data == numerical_snapshot
    assert application.LABELS == labels and application.runtime.labels is application.LABELS
    assert repr(application.app.layout) == layout
    assert values == snapshot


def test_independent_clients_and_repeated_roundtrip(application):
    app = application.app
    key, spec = next((key, spec) for key, spec in app.callback_map.items()
                     if "tab-model-building-label.children" in key)
    clients = [app.server.test_client(), app.server.test_client()]
    for client, locale in [(clients[0], "en"), (clients[1], "ru"),
                           (clients[0], "en"), (clients[0], "ru")]:
        response = client.post("/_dash-update-component", json={
            "output": key,
            "outputs": [{"id": cid, "property": prop} for cid, prop in LABEL_PROPS],
            "inputs": [{"id": "ui-language", "property": "value", "value": locale}],
            "state": [], "changedPropIds": ["ui-language.value"],
        })
        assert response.status_code == 200
        assert response.get_json()["response"] == _expected_payload(locale)


def test_roundtrip_only_patches_text_and_choice_labels(application):
    layout = copy.deepcopy(application.app.layout)
    user_state = {
        "main-tabs": {"value": "pseudo-section"},
        "slice-max-depth": {"value": 12.3},
        "slice-direction-left": {"value": "Мой левый конец"},
        "pseudo-direction-right": {"value": "Custom right end"},
        "slice-legend-layout": {"value": "horizontal"},
        "pseudo-misfit-mode": {"value": "residual"},
        "pseudo-rms-averaging": {"value": "mean"},
        "pseudo-font-size": {"value": 19},
        "pseudo-direction-show": {"checked": False},
        "slice-auto-build": {"value": []},
        "export-depth-station": {"value": "ST42", "data": [{"label": "My station", "value": "ST42"}]},
        "active-profile-store": {"data": {"points": [{"x": 1, "y": 2}]}},
        "vis-grid-path": {"value": "B:/my/model.vtk"},
        "vis-load-method": {"value": ["path"]},
        "vis-load-reset-settings": {"value": "limits"},
        "vis-load-remove-data": {"value": "always"},
        "vis-file-axis-order": {"value": "east_north"},
        "value-min": {"value": 2.5},
        "value-max": {"value": 777.7},
        "colormap-dropdown": {"value": "Blue-White-Red"},
        "clip-x-start": {"value": 3},
        "clip-km-y-min": {"value": -4.5},
        "use-profile-cut": {"value": ["enabled"]},
        "vtk-axes-mode": {"value": "facing"},
        "vtk-facing-view-corner": {"value": "north_east"},
        "vtk-facing-axis-x-step": {"value": 2.5},
        "vtk-axes-line-tone": {"value": "light"},
        "station-marker-shape": {"value": "cube"},
        "station-marker-color": {"value": "#ff0000"},
        "station-marker-size-percent": {"value": 1.2},
        "profile-corridor-width": {"value": 8.5},
        "vis-colorscale-stops": {"data": [0., 0.25, 1.]},
        "vis-colorbar-editor": {"figure": {"data": [], "layout": {"uirevision": "keep-editor"}}},
        "profile-selection-graph": {"figure": {"data": [{"text": ["Моё имя станции"]}], "layout": {"uirevision": "keep-map"}}},
        "vtk-viewer": {"cameraPosition": [8., 12., -20.], "cameraViewUp": [0., 0., -1.],
                       "triggerResetCamera": 5, "triggerRender": 7},
    }
    for component_id, props in user_state.items():
        component = _find_component_by_id(layout, component_id)
        for prop, value in props.items():
            setattr(component, prop, value)
    before = json.dumps(layout, cls=PlotlyJSONEncoder, sort_keys=True)
    for locale in ("ru", "en", "ru"):
        response = _LoadApp.call(SimpleNamespace(app=application.app), "tab-model-building-label.children",
                                 {("ui-language", "value"): locale}, "ui-language.value")
        assert response.status_code == 200
        for component_id, props in response.get_json()["response"].items():
            component = _find_component_by_id(layout, component_id)
            for prop, value in props.items():
                if prop in ("data", "options"):
                    assert [item["value"] for item in value] == [item["value"] for item in getattr(component, prop)]
                setattr(component, prop, value)
        for component_id, props in user_state.items():
            component = _find_component_by_id(layout, component_id)
            assert all(getattr(component, prop) == value for prop, value in props.items())
    assert json.dumps(layout, cls=PlotlyJSONEncoder, sort_keys=True) == before


def test_english_sections_have_no_unbound_static_russian_text(application):
    layout = copy.deepcopy(application.app.layout)
    for component_id, props in _expected_payload("en").items():
        component = _find_component_by_id(layout, component_id)
        for prop, value in props.items():
            setattr(component, prop, value)

    def check(value):
        if isinstance(value, str):
            assert not any("а" <= char.lower() <= "я" or char.lower() == "ё" for char in value), value
        elif isinstance(value, (list, tuple)):
            for item in value:
                check(item)
        elif isinstance(value, dict):
            for item in value.values():
                check(item)
        elif hasattr(value, "_prop_names"):
            for prop in value._prop_names:
                # These placeholders belong to the computational callback.
                if prop == "placeholder" and getattr(value, "id", None) in ("slice-value-min", "slice-value-max"):
                    continue
                check(getattr(value, prop, None))

    check(_find_component_by_id(layout, "slice-tab-row"))
    check(_find_component_by_id(layout, "pseudo-tab-row"))
