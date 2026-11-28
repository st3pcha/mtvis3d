import copy
from dataclasses import replace
import json
import threading
from types import SimpleNamespace

from dash import no_update
from plotly.utils import PlotlyJSONEncoder
import pytest

from mtvis.callbacks import visualization_callbacks as callbacks
from mtvis.femtic_station_metadata import StationNames, station_label_patch
from mtvis.i18n import message, render_message, translate
from mtvis.loaded_file_set import build_file_set_panel
from mtvis.slice_i18n import slice_text_patch
from mtvis.visualization_i18n import bound_text, station_status_message
from test_loaded_file_set import _dataset, _grid, _info, _state, _station
from test_localization_callbacks import _expected_payload
from test_slice_i18n import _apply


def _raw(value):
    return json.loads(json.dumps(value, cls=PlotlyJSONEncoder))


def _bound_nodes(tree):
    if isinstance(tree, dict):
        props = tree.get("props", {})
        if "data-i18n" in props:
            return [props]
        return [node for value in tree.values() for node in _bound_nodes(value)]
    if isinstance(tree, list):
        return [node for value in tree for node in _bound_nodes(value)]
    return []


def _callback(app, name):
    return next(spec["callback"].__wrapped__ for spec in app.callback_map.values()
                if "callback" in spec and spec["callback"].__wrapped__.__name__ == name)


def _post_text(app, nodes, locale, trigger="ui-language.value"):
    key, spec = next((key, spec) for key, spec in app.callback_map.items()
                     if "vis-dynamic-text" in key)
    values = [locale, [node.get("data-i18n") for node in nodes]] + [""] * (len(spec["inputs"]) - 2)
    response = app.server.test_client().post("/_dash-update-component", json={
        "output": key,
        "outputs": [[{"id": node["id"], "property": prop} for node in nodes]
                    for prop in ("children", "title")],
        "inputs": [{**entry, "value": value} for entry, value in zip(spec["inputs"], values)],
        "state": [], "changedPropIds": [trigger],
    })
    assert response.status_code in (200, 204), response.get_data(as_text=True)
    payload = (response.get_json() or {}).get("response", {})
    return {json.loads(key)["target"]: value for key, value in payload.items()}


def test_file_panel_roundtrip_preserves_names_dates_values_and_no_computation(monkeypatch):
    from mtvis import app as application, loaded_file_set

    observed = _dataset(_station("Пользовательская станция", .5, .5))
    modelled = _dataset(_station("Пользовательская станция", .5, .5), femtic_csv=True)
    state = _state(grid=_grid(), obs=observed, mod=modelled, file_info={
        "grid": _info("Моя модель_iter12.rho", folder="B:/Мои данные/Run"),
        "obs": _info("наблюдения.dat"),
        "mod": _info("а_iter20.csv", "b.csv", "c.csv", "d.csv", axis_order="east_north"),
    }, data_from_other_grid=("obs",))
    panel = _raw(build_file_set_panel(state))
    nodes = _bound_nodes(panel)
    original = {node["id"]["target"]: {"children": node["children"], "title": node["title"]} for node in nodes}
    assert len(original) == len(nodes)
    before = copy.deepcopy(panel)

    def forbidden(*args, **kwargs):
        pytest.fail("Locale selection invoked data, geometry or file-panel construction")

    for module, name in [(loaded_file_set, "build_file_set_panel"),
                         (loaded_file_set, "_unique_log_periods"),
                         (loaded_file_set, "match_station_pairs_by_xy"),
                         (callbacks, "_detect_visualization_core_clip"),
                         (callbacks, "_build_profile_selection_figure"),
                         (callbacks, "estimate_profile_direction")]:
        monkeypatch.setattr(module, name, forbidden)
    monkeypatch.setattr(application.runtime, "create_vtk_visualization", forbidden)
    monkeypatch.setattr(application.runtime, "decode_uploaded_text", forbidden)
    for locale in ("ru", "en", "ru"):
        shown = _post_text(application.app, nodes, locale)
        if locale == "ru":
            assert shown == original
        else:
            assert shown["files-grid-title"]["children"] == "Model"
            assert shown["files-grid-names"]["children"] == "Моя модель_iter12.rho"
            assert shown["files-grid-modified"]["children"] == original["files-grid-modified"]["children"]
            assert shown["files-grid-modified"]["title"] == "File modification date"
            assert shown["files-grid-size"]["children"] == "2,5\u00a0MB · axes: X — north"
            assert shown["files-grid-details"]["children"] == "2 cells · grid 2×1×1"
            assert shown["files-mod-names"]["children"] == "а_iter20.csv, b.csv, c.csv and 1 more"
            assert shown["files-mod-details"]["children"] == "FEMTIC CSV, 4 files · 1 station · 2 periods"
    # A late RU panel arrival is rendered using the current EN locale.
    assert _post_text(application.app, nodes, "en", "vis-file-set-panel.children")["files-grid-title"]["children"] == "Model"
    assert panel == before


@pytest.mark.parametrize("count,ru", [(1, "пункт"), (2, "пункта"), (5, "пунктов"),
                                     (11, "пунктов"), (21, "пункт"), (22, "пункта"), (25, "пунктов")])
def test_station_counts_and_plural_forms(count, ru):
    spec = message("vis.files.count.stations", count=count, number=str(count))
    assert render_message(spec, "ru") == f"{count} {ru}"
    assert render_message(spec, "en") == f"{count} {'station' if count == 1 else 'stations'}"
    status = station_status_message(SimpleNamespace(stations=[None] * count), None)
    # The original RU count caption remains literal; EN has singular and plural.
    assert render_message(status, "ru") == f"Пунктов МТЗ: {count}"
    assert render_message(status, "en") == f"MT {'station' if count == 1 else 'stations'}: {count}"


def _profile():
    dataset = _dataset(_station("Моё имя", 0., 0.), _station("Other", 1., 1.))
    names = StationNames.from_datasets(dataset, dataset, "map-test")
    points = [{"x": s.x, "y": s.y, "name": s.name, "station_key": names.key(s),
               "station_source": names.source} for s in dataset.stations]
    return dataset, names, {"points": points, "corridor_width_km": 2.5}


@pytest.mark.parametrize("empty", [False, True])
def test_map_text_patches_preserve_plotly_state_and_commute_with_station_names(empty):
    dataset, names, profile = _profile()
    figure = callbacks._build_profile_selection_figure(None if empty else dataset, None, profile, names)
    original = _raw(figure)
    original["layout"].update(uirevision="keep", dragmode="drawopenpath", showlegend=False)
    original["layout"]["xaxis"]["range"] = [-.2, .6]
    original["layout"]["yaxis"]["range"] = [-.1, .8]
    if not empty:
        original["data"][0]["visible"] = "legendonly"
    before = copy.deepcopy(original)
    patch = slice_text_patch(original, "en")
    allowed = {tuple(b["path"]) for b in original["layout"]["meta"]["slice_text_bindings"]}
    assert all(tuple(op["location"]) in allowed for op in patch.to_plotly_json()["operations"])
    _apply(original, patch.to_plotly_json())
    if empty:
        assert original["layout"]["annotations"][0]["text"] == "Load model.dat or obs.dat"
    else:
        assert [trace["name"] for trace in original["data"]] == ["Stations", "Corridor", "Active profile"]
        assert original["data"][0]["customdata"][0][3] == "Моё имя"
        assert original["layout"]["xaxis"]["title"]["text"] == "East, km"
    _apply(original, slice_text_patch(original, "ru").to_plotly_json())
    assert original == before
    if not empty:
        renamed = replace(names, labels={key: "Новое имя" for key in names.keys.values()})
        first, second = copy.deepcopy(before), copy.deepcopy(before)
        _apply(first, station_label_patch(first, renamed).to_plotly_json())
        _apply(first, slice_text_patch(first, "en").to_plotly_json())
        _apply(second, slice_text_patch(second, "en").to_plotly_json())
        _apply(second, station_label_patch(second, renamed).to_plotly_json())
        assert first == second


def test_map_presenter_uses_current_locale_and_names_for_late_result(monkeypatch):
    from mtvis import app as application

    dataset, names, profile = _profile()
    raw = _raw(callbacks._build_profile_selection_figure(dataset, dataset, profile, names))
    present = _callback(application.app, "present_profile_selection_view")
    monkeypatch.setattr(application.runtime, "station_names", replace(names, labels={
        key: "Late name / Имя" for key in names.keys.values()}))
    def forbidden(*args, **kwargs):
        pytest.fail("Text presentation rebuilt geometry")
    for name in ("_build_profile_selection_figure", "_build_corridor_polygon_xy", "_active_profile_length_km",
                 "estimate_profile_direction", "_detect_visualization_core_clip"):
        monkeypatch.setattr(callbacks, name, forbidden)
    monkeypatch.setattr(callbacks, "ctx", SimpleNamespace(triggered_prop_ids={"profile-selection-source.data": 1}))
    shown = present(raw, "en", 1, None)
    assert shown["data"][0]["name"] == "Stations"
    assert shown["data"][0]["customdata"][0][3] == "Late name / Имя"
    assert raw["data"][0]["name"] == "Пикеты"
    shown["layout"].update(uirevision="keep", showlegend=False)
    shown["layout"]["xaxis"]["range"] = [0.2, .8]
    before = copy.deepcopy(shown)
    monkeypatch.setattr(callbacks, "ctx", SimpleNamespace(triggered_prop_ids={"ui-language.value": 1}))
    for locale in ("ru", "en"):
        patch = present(raw, locale, 1, shown)
        assert patch is not no_update
        _apply(shown, patch.to_plotly_json())
    assert shown == before


@pytest.mark.parametrize("kind", ["cells", "bounds", "undefined", "undetected"])
@pytest.mark.parametrize("locale", ["ru", "en"])
def test_clip_status_uses_completed_values_without_repeating_detection(monkeypatch, kind, locale):
    from mtvis import app as application
    is_unstructured = kind in ("bounds", "undefined")
    monkeypatch.setattr(application.runtime, "cache_dataset", SimpleNamespace(IsA=lambda _: is_unstructured))
    monkeypatch.setattr(application.runtime, "model_data", None)
    monkeypatch.setattr(application.runtime, "obs_data", None)
    core = None
    if kind == "bounds":
        core = {"clip_bounds": [0., 1., 2., 3., 0., 4.]}
    elif kind == "cells":
        core = dict(clip_x_start=1, clip_x_end=2, clip_y_start=3, clip_y_end=4,
                    clip_z_start=0, clip_z_end=5, core_nx=6, core_ny=7)
    monkeypatch.setattr(callbacks, "_detect_visualization_core_clip", lambda *a: core)
    monkeypatch.setattr(callbacks, "ctx", SimpleNamespace(triggered_id="clip-to-core-button"))
    result = _callback(application.app, "clip_visualization_to_core")(1, 0, locale)
    node = _raw(result[-2])["props"]
    _assert_initial_language(_raw(result[-2]), locale)
    assert _post_text(application.app, [node], locale)["clip-status"]["children"] == node["children"]
    english = _post_text(application.app, [node], "en", "clip-to-core-status.children")["clip-status"]["children"]
    assert "Core" in english or "core" in english


def test_profile_status_and_direction_have_stored_metrics_and_quotes(monkeypatch):
    from mtvis import app as application
    dataset, names, profile = _profile()
    monkeypatch.setattr(application.runtime, "model_data", dataset)
    monkeypatch.setattr(application.runtime, "obs_data", dataset)
    monkeypatch.setattr(application.runtime, "station_names", names)
    build = _callback(application.app, "update_profile_selection_view")
    figure, status = build(None, profile)
    node = _raw(status)["props"]
    original = node["children"]
    assert original.startswith("Активный профиль: 2 вершин, длина 1.41 км, ширина коридора 2.5 км.")
    def forbidden(*a, **kw):
        pytest.fail("Locale change recalculated profile metrics")
    monkeypatch.setattr(callbacks, "_active_profile_length_km", forbidden)
    monkeypatch.setattr(callbacks, "estimate_profile_direction", forbidden)
    en = _post_text(application.app, [node], "en", "profile-selection-status.children")["profile-status"]["children"]
    assert "length 1.41 km, corridor width 2.5 km" in en
    assert "SW → NE (azimuth 45°)" in en
    assert _post_text(application.app, [node], "ru")["profile-status"]["children"] == original
    for locale, left, right in (("ru", "«", "»"), ("en", "“", "”")):
        payload = _expected_payload(locale)
        assert f'{left}{translate("vis.profile_selection", locale)}{right}' in payload["vis-profile-cut-help"]["children"]
        help_text = payload["vis-profile-selection-help"]["children"]
        for key in ("tabs.slices", "tabs.pseudo", "vis.tool.draw_open_path"):
            assert f"{left}{translate(key, locale)}{right}" in help_text


def test_registry_separates_profile_construction_from_locale_and_has_unique_outputs():
    from mtvis.app import app
    dependencies = app.server.test_client().get("/_dash-dependencies").get_json()
    assert len({entry["output"] for entry in dependencies}) == len(dependencies)
    builder = next(spec for key, spec in app.callback_map.items() if "profile-selection-source.data" in key)
    assert builder["inputs"] == [{"id": "loaded-data-version", "property": "data"},
                                 {"id": "active-profile-store", "property": "data"}]
    owners = [spec for spec in app.callback_map.values() if str(spec["output"]) == "profile-selection-graph.figure"]
    assert len(owners) == 1
    assert all({"id": "profile-selection-graph", "property": "figure"} not in spec["inputs"] for spec in dependencies)
    for entry in dependencies:
        if {"id": "ui-language", "property": "value"} in entry["inputs"]:
            assert all(name not in entry["output"] for name in ("vtk-viewer", "active-profile-store", "loaded-data-version"))


@pytest.mark.parametrize("binding", [None, "", "null", "{}", '{"text": null}', "[]", "broken", 42])
def test_missing_bindings_keep_all_output_positions(binding):
    from mtvis.app import app

    nodes = [_raw(bound_text(message("vis.model"), "before"))["props"],
             {"id": {"type": "vis-dynamic-text", "target": "missing"}, "data-i18n": binding},
             _raw(bound_text(message("vis.observed"), "after"))["props"]]
    for locale in ("ru", "en", "ru"):
        shown = _post_text(app, nodes, locale)
        assert set(shown) == {"before", "after"}
        assert shown["before"]["children"] == translate("vis.model", locale)
        assert shown["after"]["children"] == translate("vis.observed", locale)
    assert _post_text(app, [nodes[1]], "en") == {}
    assert _post_text(app, [], "en") == {}


def test_binding_without_attribute_and_missing_all_array():
    from mtvis.app import app

    node = {"id": {"type": "vis-dynamic-text", "target": "removed"}}
    assert _post_text(app, [node], "en", "clip-to-core-status.children") == {}
    assert _callback(app, "update_visualization_dynamic_text")("en", None) == ([], [])


def test_unexpected_translation_errors_are_not_swallowed():
    from mtvis.app import app

    binding = json.dumps({"text": message("unknown.translation.key")})
    with pytest.raises(KeyError):
        _callback(app, "update_visualization_dynamic_text")("en", [binding])


def _assert_initial_language(tree, locale):
    nodes = _bound_nodes(tree)
    assert nodes
    for node in nodes:
        binding = json.loads(node["data-i18n"])
        assert node["children"] == render_message(binding["text"], locale)
        assert node["title"] == (render_message(binding["title"], locale) or "")
    return nodes


@pytest.mark.parametrize("locale", ["ru", "en"])
def test_actual_load_clip_profile_reset_outputs_use_selected_language(monkeypatch, locale):
    from mtvis.callbacks.localization_callbacks import register_localization_callbacks
    from test_visualization_loading import _LoadApp, OBS_TEXT, RHO_TEXT

    load_app = _LoadApp()
    register_localization_callbacks(load_app.app)
    load_app.release_grid.set()
    language = {("ui-language", "value"): locale}
    for upload_id, text, filename in [("vis-grid-upload", RHO_TEXT, "Модель_iter12.rho"),
                                      ("vis-obs-dat-upload", OBS_TEXT, "obs.dat")]:
        response = load_app.upload(upload_id, text, filename, language)
        assert response.status_code == 200, response.get_data(as_text=True)
        outputs = response.get_json()["response"]
        _assert_initial_language(outputs["vis-file-set-panel"]["children"], locale)
        _assert_initial_language(outputs["profile-stations-info"]["children"], locale)
    panel = outputs["vis-file-set-panel"]["children"]
    version = copy.deepcopy(load_app.runtime.get_runtime_state()["data_version"])
    core = dict(clip_x_start=1, clip_x_end=2, clip_y_start=3, clip_y_end=4,
                clip_z_start=0, clip_z_end=5, core_nx=6, core_ny=7)
    monkeypatch.setattr(callbacks, "_detect_visualization_core_clip", lambda *a: core)
    clipped = load_app.call("clip-to-core-status.children", language, "clip-to-core-button.n_clicks")
    assert clipped.status_code == 200, clipped.get_data(as_text=True)
    clip_outputs = clipped.get_json()["response"]
    _assert_initial_language(clip_outputs["clip-to-core-status"]["children"], locale)
    assert clip_outputs["clip-x-start"]["value"] == 1
    profile = {"points": [{"x": 0., "y": 0.}, {"x": 1., "y": 1.}], "corridor_width_km": 2.5}
    built = load_app.call("profile-selection-source.data", {
        **language, ("active-profile-store", "data"): profile,
    }, "active-profile-store.data")
    assert built.status_code == 200, built.get_data(as_text=True)
    profile_node = built.get_json()["response"]["profile-selection-status"]["children"]
    _assert_initial_language(profile_node, locale)
    reset = load_app.call("clip-to-core-status.children", language, "clip-reset-button.n_clicks")
    assert reset.status_code == 200, reset.get_data(as_text=True)
    assert reset.get_json()["response"]["clip-to-core-status"]["children"] == ""
    nodes = _bound_nodes(panel) + [{"id": {"type": "vis-dynamic-text", "target": "clip-status"}}] + _bound_nodes(profile_node)
    for selected in (locale, "ru", "en", "ru"):
        shown = _post_text(load_app.app, nodes, selected, "clip-to-core-status.children")
        assert "clip-status" not in shown
        assert shown["files-grid-title"]["children"] == translate("vis.model", selected)
        assert shown["files-grid-names"]["children"] == "Модель_iter12.rho"
        assert shown["profile-status"]["children"].startswith(translate(
            "vis.profile.active", selected, vertices=2, length=2 ** .5, width=2.5, direction=""))
    assert load_app.runtime.get_runtime_state()["data_version"] == version
    names = load_app.call("station-labels-version.data", {
        **language, ("vis-station-names-upload", "contents"): "invalid CSV",
        ("vis-station-names-upload", "filename"): "stations.csv",
    }, "vis-station-names-upload.contents")
    assert names.status_code == 200, names.get_data(as_text=True)
    names_nodes = _bound_nodes(names.get_json()["response"]["vis-file-set-panel"]["children"])
    issue = next(node for node in names_nodes if node["id"]["target"] == "files-name-issues")
    assert issue["children"] == "" and issue["title"] == ""
    shown = _post_text(load_app.app, names_nodes, locale, "vis-file-set-panel.children")
    assert shown["files-name-issues"]["children"] == translate(
        "p1.csv.error", locale, error="list index out of range")
    _assert_initial_language([{"props": node} for node in names_nodes if node is not issue], locale)
    cleared = load_app.call("vis-file-set-panel.children", language, "vis-clear-loaded-data.n_clicks")
    assert cleared.status_code == 200, cleared.get_data(as_text=True)
    for component_id in ("vis-file-set-panel", "profile-stations-info"):
        _assert_initial_language(cleared.get_json()["response"][component_id]["children"], locale)


def test_new_file_warnings_and_titles_are_already_english():
    state = _state(grid=_grid(), obs=_dataset(_station("Имя", .5, .5)),
                   file_info={"grid": _info("Модель.rho"), "obs": _info("obs.dat")},
                   data_from_other_grid=("obs",))
    nodes = _assert_initial_language(_raw(build_file_set_panel(state, "en")), "en")
    assert any(node["id"]["target"].startswith("files-warning-") for node in nodes)


@pytest.mark.parametrize("arrival", ["vis-file-set-panel.children", "profile-stations-info.children",
                                     "clip-to-core-status.children", "profile-selection-status.children"])
@pytest.mark.parametrize("old,current", [("ru", "en"), ("en", "ru")])
def test_late_status_arrivals_use_current_language(arrival, old, current):
    from mtvis.app import app

    node = _raw(bound_text(message("vis.stations.loaded", count=2), "late", locale=old))["props"]
    shown = _post_text(app, [node], current, arrival)
    assert shown["late"]["children"] == render_message(message("vis.stations.loaded", count=2), current)


def test_all_text_producers_take_locale_as_state_only():
    from mtvis.app import app

    producers = {"load_slot", "load_station_names", "clear_loaded_data",
                 "update_profile_selection_view", "clip_visualization_to_core"}
    found = set()
    for spec in app.callback_map.values():
        callback = spec.get("callback")
        name = callback.__wrapped__.__name__ if callback else ""
        if name in producers:
            found.add(name)
            assert {"id": "ui-language", "property": "value"} in spec["state"]
            assert {"id": "ui-language", "property": "value"} not in spec["inputs"]
    assert found == producers


@pytest.mark.parametrize("old,current", [("ru", "en"), ("en", "ru")])
def test_language_switch_during_blocked_load_corrects_late_outputs(old, current):
    from mtvis.callbacks.localization_callbacks import register_localization_callbacks
    from test_visualization_loading import _LoadApp, RHO_TEXT

    load_app = _LoadApp()
    register_localization_callbacks(load_app.app)
    responses = []
    worker = threading.Thread(target=lambda: responses.append(load_app.upload(
        "vis-grid-upload", RHO_TEXT, "Модель.rho", {("ui-language", "value"): old})))
    worker.start()
    try:
        assert load_app.grid_started.wait(5)
        nodes = _bound_nodes(_raw(build_file_set_panel(None, old)))
        assert _post_text(load_app.app, nodes, current)["files-grid-title"]["children"] == translate("vis.model", current)
    finally:
        load_app.release_grid.set()
        worker.join(10)
    assert not worker.is_alive()
    assert responses[0].status_code == 200, responses[0].get_data(as_text=True)
    outputs = responses[0].get_json()["response"]
    # The request's State is a snapshot; its parent arrival supplies the current locale.
    for component_id in ("vis-file-set-panel", "profile-stations-info"):
        nodes = _assert_initial_language(outputs[component_id]["children"], old)
        corrected = _post_text(load_app.app, nodes, current, f"{component_id}.children")
        for node in nodes:
            binding = json.loads(node["data-i18n"])
            assert corrected[node["id"]["target"]]["children"] == render_message(binding["text"], current)
