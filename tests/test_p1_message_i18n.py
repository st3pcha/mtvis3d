import copy
import inspect
import json
import threading
from types import SimpleNamespace

from dash import no_update
import numpy as np
import pytest

from mtvis import sections_plotting as plotting
from mtvis.callbacks import analysis_callbacks, visualization_callbacks
from mtvis.callbacks.localization_callbacks import register_localization_callbacks
from mtvis.femtic_obs_loader import load_femtic_obs_content
from mtvis.femtic_station_metadata import read_femtic_stations_csv
from mtvis.i18n import (
    join_messages, message, message_source, message_text, render_message, translate,
)
from mtvis.station_matching import match_station_pairs_by_xy
from mtvis.visualization_i18n import bound_text
from test_station_metadata_import import OBSERVE, _csv, _rows
from test_visualization_dynamic_i18n import _bound_nodes, _callback, _post_text, _raw
from test_visualization_loading import _LoadApp, RHO_TEXT, _payload


def _roundtrip(app, tree, monkeypatch, arrival):
    raw = _raw(tree)
    before = copy.deepcopy(raw)
    nodes = _bound_nodes(raw)
    assert nodes
    # No request-locale text is published before the locale presenter runs.
    assert all(node["children"] == "" and node["title"] == "" for node in nodes)

    def forbidden(*args, **kwargs):
        pytest.fail("Text presentation invoked loading or section construction")

    for name in ("create_profile_heatmap_plotly", "_create_profile_heatmap_figure",
                 "create_multiple_pseudo_sections_plotly", "_resolve_aligned_profile_context"):
        monkeypatch.setattr(plotting, name, forbidden)
    for name in ("_build_profile_selection_figure", "_detect_visualization_core_clip"):
        monkeypatch.setattr(visualization_callbacks, name, forbidden)
    for locale, trigger in [("en", arrival), ("ru", "ui-language.value"),
                            ("en", "ui-language.value"), ("ru", "ui-language.value"),
                            ("en", arrival)]:
        shown = _post_text(app, nodes, locale, trigger)
        assert len(shown) == len(nodes)
        for node in nodes:
            binding = json.loads(node["data-i18n"])
            assert shown[node["id"]["target"]] == {
                "children": render_message(binding["text"], locale),
                "title": render_message(binding["title"], locale) or "",
            }
    assert raw == before


@pytest.mark.parametrize("tab", ["slice", "pseudo"])
@pytest.mark.parametrize("state", ["empty", "clear", "hint", "stale", "invalid", "error", "builder_error"])
def test_actual_section_states_and_locale_changes(monkeypatch, tab, state):
    from mtvis import app as application

    callback = _callback(application.app, "create_heatmap_callback" if tab == "slice"
                         else "create_pseudo_section_callback")
    values = dict.fromkeys(inspect.signature(callback).parameters)
    values.update(locale="en", auto_build=True, cmap_name="logS",
                  rho_scale="Rainbow", phase_scale="Rainbow", residual_scale="Blue-White-Red")
    click = "create-profile-heatmap-button.n_clicks" if tab == "slice" else "pseudo-section-request.data"
    values.update(n_clicks=1, request={"reasons": ["create-pseudo-section-button.n_clicks"]})
    monkeypatch.setattr(analysis_callbacks, "ctx", SimpleNamespace(triggered_prop_ids={click: 1}))
    for attr in ("cache_dataset", "model_data", "obs_data"):
        monkeypatch.setattr(application.runtime, attr, None if state in {"empty", "clear"} else object())
    if state == "empty":
        values.update(n_clicks=0, request={"reasons": ["loaded-data-version.data"]})
        if tab == "slice":
            monkeypatch.setattr(analysis_callbacks, "ctx", SimpleNamespace(
                triggered_prop_ids={"loaded-data-version.data": 1}))
    elif state in {"hint", "stale"}:
        values.update(n_clicks=0, request={"reasons": ["profile-build-request.data"]})
        if tab == "slice":
            monkeypatch.setattr(analysis_callbacks, "ctx", SimpleNamespace(
                triggered_prop_ids={"profile-build-request.data": 1}))
        if state == "stale":
            values.update(auto_build=False, active_profile={"points": [[0, 0], [1, 1]]},
                          build_state={"shown": "drawn", "stale": False})
    elif state == "invalid":
        values.update(val_min=-1, rms_min="invalid", misfit_mode="rms")
    elif state in {"error", "builder_error"}:
        def build(**kwargs):
            if state == "error":
                raise ValueError("literal parser / Мой файл.vtk: token=7")
            return None, message_text("p1.slice.cells" if tab == "slice" else "p1.pseudo.periods")
        monkeypatch.setattr(plotting, "_create_profile_heatmap_figure" if tab == "slice"
                            else "create_multiple_pseudo_sections_plotly", build)
    runtime_before = application.runtime.get_runtime_state()
    result = callback(**{key: value for key, value in values.items()
                         if key in inspect.signature(callback).parameters})
    assert application.runtime.get_runtime_state() == runtime_before
    if state == "empty":
        assert result[0] == ""
        return
    if state == "stale":
        assert result[0] is no_update
        assert result[-1] == {"shown": "drawn", "stale": True}
    tree = result[-2] if state == "stale" else result[0]
    _roundtrip(application.app, tree, monkeypatch,
               "slice-build-note.children" if tab == "slice" and state == "stale"
               else "pseudo-build-note.children" if state == "stale"
               else "profile-heatmap-container.children" if tab == "slice"
               else "pseudo-section-container.children")
    if state == "error":
        binding = json.loads(_bound_nodes(_raw(tree))[0]["data-i18n"])["text"]
        assert "literal parser / Мой файл.vtk: token=7" in render_message(binding, "en")


@pytest.mark.parametrize("event", ["path", "empty_path", "invalid_data", "unrecognized", "station_csv"])
def test_load_failures_are_deferred_and_preserve_runtime(monkeypatch, event):
    harness = _LoadApp()
    register_localization_callbacks(harness.app)
    before = harness.runtime.get_runtime_state()
    if event in {"path", "empty_path"}:
        response = harness.call("vis-load-status.children", {
            ("vis-grid-path", "value"): "   " if event == "empty_path" else "B:/missing/Моя модель.rho",
            ("vis-grid-path-btn", "n_clicks"): 1, ("ui-language", "value"): "en",
        }, "vis-grid-path-btn.n_clicks")
    elif event == "invalid_data":
        response = harness.upload("vis-obs-dat-upload", "bad data", "наблюдения.dat")
    elif event == "station_csv":
        response = harness.call("station-labels-version.data", {
            ("vis-station-names-upload", "contents"): _payload("bad"),
            ("vis-station-names-upload", "filename"): "Мои станции.csv",
        }, "vis-station-names-upload.contents")
    else:
        response = harness.upload("vis-model-dat-upload", "bad data", "Мой model.dat")
    assert response.status_code == 200, response.get_data(as_text=True)
    outputs = response.get_json()["response"]
    target = "vis-file-set-panel" if event == "station_csv" else "vis-load-status"
    tree = outputs[target]["children"]
    if event == "station_csv":
        tree = next(node for node in _bound_nodes(tree) if node["id"]["target"] == "files-name-issues")
        tree = {"props": tree}
    monkeypatch.setattr(harness.runtime, "decode_uploaded_text",
                        lambda *a, **kw: pytest.fail("Locale decoded a file"))
    _roundtrip(harness.app, tree, monkeypatch, f"{target}.children")
    after = harness.runtime.get_runtime_state()
    assert after["data_version"] == before["data_version"]
    assert after["cache_dataset"] is before["cache_dataset"]


@pytest.mark.parametrize("case", ["header", "columns", "row", "type", "id", "finite",
                                  "latitude", "longitude", "coordinates", "duplicate", "conflict", "empty"])
def test_csv_diagnostics_have_explicit_keys_and_preserve_records(monkeypatch, case):
    from mtvis import app as application
    observed = load_femtic_obs_content(OBSERVE)
    before = copy.deepcopy(observed)
    rows = _rows()
    content = None
    if case == "header":
        content = ""
    elif case == "columns":
        content = "site_name\nИмя\n"
    elif case == "row":
        content = _csv() + "extra,fields\n"
    elif case in {"type", "id", "finite", "latitude", "longitude", "coordinates"}:
        field, value = {"type": ("station_type", "Unknown"), "id": ("femtic_id", 999),
                        "finite": ("model_x_km", "nan"), "latitude": ("latitude", 91),
                        "longitude": ("longitude", 181), "coordinates": ("model_y_km", 999)}[case]
        rows[0][field] = value
    elif case == "duplicate":
        rows.append(dict(rows[0]))
    elif case == "conflict":
        rows[2]["site_name"] = "Пользовательское имя"
    elif case == "empty":
        rows = []
    try:
        metadata = read_femtic_stations_csv(content if content is not None else _csv(rows), observed)
        issues = list(metadata.issues)
    except ValueError as error:
        issues = [message_source(error)]
    assert issues
    value = join_messages(issues)
    assert isinstance(message_source(value), list)
    tree = bound_text(value, "csv-test", defer=True, title=value)
    _roundtrip(application.app, tree, monkeypatch, "vis-file-set-panel.children")
    assert observed == before


@pytest.mark.parametrize("kind", ["parameters", "periods", "match", "align", "exception", "no_model", "no_profile"])
def test_builder_early_errors_keep_string_api_and_structured_result(monkeypatch, kind):
    from mtvis import app as application
    if kind in {"no_model", "no_profile"}:
        monkeypatch.setattr(plotting, "cache_dataset", None if kind == "no_model" else object())
        monkeypatch.setattr(plotting, "obs_data", None)
        monkeypatch.setattr(plotting, "model_data", None)
        figure, status = plotting._create_profile_heatmap_figure()
    else:
        stations = [SimpleNamespace(name="Моё имя", x=0., y=0.)]
        match = match_station_pairs_by_xy(stations, [] if kind == "match" else stations)
        def context(*a, **kw):
            if kind == "exception":
                raise ValueError("literal diagnostic / исходник")
            ordered = [] if kind == "align" else stations
            return ordered, ordered, np.array([[0., 0.]]), np.array([0.]), "x", False, match
        monkeypatch.setattr(plotting, "_resolve_aligned_profile_context", context)
        monkeypatch.setattr(plotting, "_selected_periods_for_pseudo_sections", lambda *a: np.array([]))
        figure, status = plotting.create_multiple_pseudo_sections_plotly(
            None, None, [] if kind == "parameters" else ["rhoxy_o"], {}, None)
    assert figure is None and isinstance(status, str) and status
    assert not isinstance(message_source(status), str)
    _roundtrip(application.app, bound_text(status, "builder-test", defer=True), monkeypatch,
               "pseudo-section-container.children")


def test_status_batch_and_nested_errors_keep_bindings(monkeypatch):
    from mtvis import app as application
    batch = visualization_callbacks.LoadStatusBatch()
    batch.start()
    batch.start()
    removed = visualization_callbacks._data_removal_status(["obs", "mod"], "always", True, True)
    batch.add(join_messages(removed, "; "))
    error = ValueError(message_text("p1.load.not_found", path="B:/Данные/модель.rho"))
    lines = batch.add(message_text("p1.load.error", error=message_source(error)), True)
    tree = visualization_callbacks._load_status_block(lines)
    _roundtrip(application.app, tree, monkeypatch, "vis-load-status.children")
    for locale in ("en", "ru"):
        assert "B:/Данные/модель.rho" in render_message(message_source(lines[1][0]), locale)


@pytest.mark.parametrize("old,current", [("ru", "en"), ("en", "ru")])
def test_p1_late_reset_result_is_never_shown_in_request_language(monkeypatch, old, current):
    harness = _LoadApp()
    register_localization_callbacks(harness.app)
    responses = []
    worker = threading.Thread(target=lambda: responses.append(harness.upload(
        "vis-grid-upload", RHO_TEXT, "Моя модель.rho",
        {("ui-language", "value"): old, ("vis-load-reset-settings", "value"): "limits"})))
    worker.start()
    try:
        assert harness.grid_started.wait(5)
        # Locale changes while the original load is still blocked.
        assert not _post_text(harness.app, [], current)
    finally:
        harness.release_grid.set()
        worker.join(10)
    assert not worker.is_alive() and responses[0].status_code == 200
    result = responses[0].get_json()["response"]
    nodes = _bound_nodes(result["vis-load-status"]["children"])
    assert len(nodes) == 1 and nodes[0]["children"] == ""
    version = harness.runtime.get_runtime_state()["data_version"]
    monkeypatch.setattr(harness.runtime, "decode_uploaded_text",
                        lambda *a, **kw: pytest.fail("Locale decoded a file"))
    shown = _post_text(harness.app, nodes, current, "vis-load-status.children")
    assert shown["load-status-0"]["children"] == translate("p1.load.reset_limits", current)
    assert harness.runtime.get_runtime_state()["data_version"] == version


@pytest.mark.parametrize("kind", ["names", "ambiguous"])
def test_station_matching_diagnostics_keep_user_names(monkeypatch, kind):
    from mtvis import app as application
    model = [SimpleNamespace(name="Моё имя", x=0., y=0.)]
    observed = [SimpleNamespace(name="Другое имя", x=0., y=0.)]
    if kind == "ambiguous":
        observed.append(SimpleNamespace(name="Same XY", x=0., y=0.))
    matched = match_station_pairs_by_xy(model, observed)
    values = (plotting._station_match_status_messages(matched) if kind == "names"
              else plotting._station_match_error_messages(matched))
    assert values and "Моё имя" in str(values)
    _roundtrip(application.app, bound_text(join_messages(values), "match-test", defer=True),
               monkeypatch, "pseudo-section-container.children")


def test_p1_outputs_keep_owners_and_do_not_trigger_builders():
    from mtvis.app import app
    dependencies = app.server.test_client().get("/_dash-dependencies").get_json()
    assert len({item["output"] for item in dependencies}) == len(dependencies)
    for name in ("create_heatmap_callback", "create_pseudo_section_callback"):
        spec = next(spec for spec in app.callback_map.values() if "callback" in spec
                    and spec["callback"].__wrapped__.__name__ == name)
        assert {"id": "ui-language", "property": "value"} not in spec["inputs"]
        assert {"id": "ui-language", "property": "value"} in spec["state"]
    for prop in ("slice-build-note", "pseudo-build-note", "vis-load-status"):
        consumers = [item for item in dependencies
                     if {"id": prop, "property": "children"} in item["inputs"]]
        assert len(consumers) == 1 and "vis-dynamic-text" in consumers[0]["output"]
