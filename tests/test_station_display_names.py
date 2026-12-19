import copy
import inspect
import json
from types import SimpleNamespace

import numpy as np
import plotly.graph_objects as go
import plotly.io as pio
import pytest
import pyvista as pv
from dash import no_update

from mtvis import sections_plotting
from mtvis.callbacks import analysis_callbacks, visualization_callbacks
from mtvis.femtic_obs_loader import load_femtic_obs_content
from mtvis.femtic_station_metadata import StationNames, read_femtic_stations_csv, station_label_patch
from mtvis.mt_data_structures import MTDataset
from mtvis.station_matching import match_station_pairs_by_xy
from test_rho_z_export import _callbacks
from test_station_metadata_import import OBSERVE, _csv, _manual, _rows
from test_visualization_loading import OBS_TEXT, _LoadApp


def _names(rows=None):
    observed = load_femtic_obs_content(OBSERVE)
    names = StationNames.from_datasets(observed, None, "load-1")
    metadata = read_femtic_stations_csv(_csv(rows), observed)
    return observed, names, names.with_metadata(metadata)


def test_names_are_display_only_and_mt_vtf_use_verified_point_indices():
    observed, before, named = _names()
    snapshot = copy.deepcopy(observed)
    assert [before.label(s) for s in observed.stations] == [s.name for s in observed.stations]
    assert [named.label(s) for s in observed.stations] == ["Same name", "Same name"]
    assert len(set(named.option_labels(observed.stations))) == 2
    assert len(named.points) == 2
    assert observed == snapshot
    assert named.with_metadata(None).labels == before.labels


def test_partial_csv_falls_back_without_using_filename():
    rows = _rows()
    for row in rows:
        if row["femtic_id"] in {19, 8}:
            row["site_name"] = ""
    observed, _, named = _names(rows)
    assert sorted(named.label(s) for s in observed.stations) == ["FEM19", "Same name"]


def test_calculated_labels_follow_existing_xy_pairing_even_when_names_differ():
    observed, _, named = _names()
    calculated = copy.deepcopy(observed)
    for s in calculated.stations:
        s.name = "calculated-" + s.name
    metadata = read_femtic_stations_csv(_csv(), observed)
    original = StationNames.from_datasets(observed, calculated, "load-1")
    assert [original.label(s) for s in calculated.stations] == [s.name for s in calculated.stations]
    result = original.with_metadata(metadata)
    assert [result.label(s) for s in calculated.stations] == ["Same name"] * 2
    assert [result.key(s) for s in calculated.stations] == [named.key(s) for s in observed.stations]


def test_identity_survives_reordering_and_modem_never_uses_femtic_names():
    observed, _, named = _names()
    reordered = copy.deepcopy(observed)
    reordered.stations.reverse()
    for row in reordered.metadata["femtic_station_records"]:
        row["station_index"] = 1 - row["station_index"]
    other = StationNames.from_datasets(reordered, None, "load-2")
    assert [other.key(s) for s in reordered.stations] == [named.key(s) for s in reversed(observed.stations)]
    modem = MTDataset(stations=copy.deepcopy(observed.stations))
    unchanged = StationNames.from_datasets(modem, None, "modem").with_metadata(
        read_femtic_stations_csv(_csv(), observed)
    )
    assert [unchanged.label(s) for s in modem.stations] == [s.name for s in modem.stations]


def test_patch_only_contains_text_destinations_and_ignores_other_loads():
    observed, before, named = _names()
    fig = go.Figure(go.Scatter(x=[1, 2], y=[3, 4], customdata=[s.name for s in observed.stations]))
    before.bind_figure(fig, ["data", 0, "customdata"], observed.stations)
    figure = fig.to_plotly_json()
    original = copy.deepcopy(figure)
    patch = station_label_patch(figure, named).to_plotly_json()
    assert [item["location"] for item in patch["operations"]] == [["data", 0, "customdata"]]
    assert patch["operations"][0]["params"]["value"] == ["Same name"] * 2
    assert figure == original
    other_load = StationNames.from_datasets(observed, None, "load-2").with_metadata(
        read_femtic_stations_csv(_csv(), observed)
    )
    assert station_label_patch(figure, other_load) is no_update


@pytest.mark.parametrize("kind", ["MT", "VTF"])
def test_mt_only_and_vtf_only_keep_original_record_identity(kind):
    mt, vtf = OBSERVE.split("VTF", 1)
    text = mt + "END\n" if kind == "MT" else "VTF" + vtf
    observed = load_femtic_obs_content(text)
    metadata = read_femtic_stations_csv(_csv([r for r in _rows() if r["station_type"] == kind]), observed)
    names = StationNames.from_datasets(observed, None, kind).with_metadata(metadata)
    assert len(names.points) == 2 and metadata.point_count == 2
    assert [names.label(s) for s in observed.stations] == ["Same name"] * 2


def test_same_numeric_id_at_different_mt_vtf_points_remains_type_specific():
    text = "MT 1\n7 7 0 2 1\n0\nVTF 1\n7 7 0 -3 -4\n0\nEND\n"
    observed = load_femtic_obs_content(text)
    rows = [_rows()[0], {**_rows()[3], "femtic_id": 7, "site_name": "Other point"}]
    metadata = read_femtic_stations_csv(_csv(rows), observed)
    names = StationNames.from_datasets(observed, None, "load-1").with_metadata(metadata)
    reloaded = load_femtic_obs_content(text)
    other = StationNames.from_datasets(reloaded, None, "load-2")
    assert len(set(names.keys.values())) == 2
    assert [names.key(s) for s in observed.stations] == [other.key(s) for s in reloaded.stations]
    assert sorted(names.label(s) for s in observed.stations) == ["Other point", "Same name"]


def _figures(monkeypatch, names, observed, calculated):
    grid = pv.RectilinearGrid(np.arange(-5., 6.), np.arange(-5., 6.), np.array([0., 1., 2.]))
    grid.cell_data["resistivity"] = np.full(grid.n_cells, 100.)
    for key, value in {
        "STATION_NAMES": names, "cache_dataset": grid, "obs_data": observed, "model_data": calculated,
        "LABELS": {"rho": "rho", "distance": "Distance", "period": "Period", "points": "Sites",
                   "site": "Site", "rho_app": "rho", "col_titles": ["Obs", "Model", "Difference"]},
        "JET_COLORMAP": "Viridis", "RDBL_COLORMAP": "RdBu",
    }.items():
        monkeypatch.setattr(sections_plotting, key, value)
    profile = {"points": [
        {"x": s.x, "y": s.y, "name": s.name, "station_key": names.key(s), "station_source": names.source}
        for s in observed.stations
    ], "corridor_width_km": 1.}
    heatmap, message = sections_plotting.create_profile_heatmap_plotly(
        active_profile=profile, max_depth_auto=False, max_depth=2., equal_axis_scale=False,
    )
    assert heatmap is not None, message
    params = [base + "_" + kind for base in ("rhoxy", "rhoyx", "phxy", "phyx")
              for kind in ("o", "m", "diff")]
    pseudo, message = sections_plotting.create_multiple_pseudo_sections_plotly(
        calculated, observed, params, {}, active_profile=profile,
    )
    assert pseudo is not None, message
    return {
        "heatmap": heatmap, "pseudo": pseudo,
        "curves-single": sections_plotting.create_obs_curves_sections_plotly(observed, model_data=calculated),
        "curves-grid": sections_plotting.create_obs_curves_sections_plotly(
            observed, model_data=calculated, view_mode="grid"),
        "rms-map": sections_plotting.create_inversion_rms_plotly(observed, calculated, selected_panels=["map"]),
        "rms-bars": sections_plotting.create_inversion_rms_plotly(
            observed, calculated, selected_panels=["period", "station"]),
        "profile": visualization_callbacks._build_profile_selection_figure(calculated, observed, profile, names),
    }, profile


def _apply_patch(value, patch):
    result = copy.deepcopy(value)
    for operation in patch.to_plotly_json()["operations"]:
        assert operation["operation"] == "Assign"
        node = result
        for part in operation["location"][:-1]:
            node = node[part]
        node[operation["location"][-1]] = operation["params"]["value"]
    return result


def test_all_existing_figures_update_only_labels_and_keep_duplicate_nrms_categories(monkeypatch):
    observed, before, _ = _names()
    calculated = copy.deepcopy(observed)
    before = StationNames.from_datasets(observed, calculated, "load-1")
    named = before.with_metadata(read_femtic_stations_csv(_csv(), observed))
    snapshot = copy.deepcopy((observed, calculated))
    pairs_before = [(p.model_station.name, p.obs_station.name)
                    for p in match_station_pairs_by_xy(calculated.stations, observed.stations).pairs]
    figures, profile = _figures(monkeypatch, before, observed, calculated)
    for kind, fig in figures.items():
        assert fig is not None, kind
        original = json.loads(pio.to_json(fig))
        assert original["layout"]["meta"]["station_label_bindings"], kind
        patch = station_label_patch(original, named)
        assert patch is not no_update, kind
        updated = _apply_patch(original, patch)
        for binding in original["layout"]["meta"]["station_label_bindings"]:
            node = updated
            for part in binding["path"]:
                node = node[part]
            expected = [prefix + named.labels.get(key, fallback) for key, fallback, prefix in
                        zip(binding["keys"], binding["fallbacks"], binding["prefixes"])]
            assert node == (expected[0] if binding["scalar"] else expected), (kind, binding)
        for operation in patch.to_plotly_json()["operations"]:
            assert operation["location"][-1] in {"customdata", "text", "ticktext", "observed_curves_title", 3}
    bars = figures["rms-bars"]
    station_bars = [trace for trace in bars.data if trace.type == "bar" and trace.customdata is not None]
    assert station_bars and all(len(set(trace.x)) == 2 for trace in station_bars)
    assert (observed, calculated) == snapshot
    assert pairs_before == [(p.model_station.name, p.obs_station.name)
                            for p in match_station_pairs_by_xy(calculated.stations, observed.stations).pairs]
    assert profile["points"][0]["name"] == observed.stations[0].name
    # Figures built after an automatic sidecar import use the same resolver immediately.
    named_figures, _ = _figures(monkeypatch, named, observed, calculated)
    assert named_figures["curves-single"].layout.meta["observed_curves_title"] == "Same name"
    assert all(list(t.customdata) == ["Same name"] * 2 for t in named_figures["rms-bars"].data
               if t.type == "bar" and t.customdata is not None)


def test_label_callbacks_preserve_selection_page_profile_and_never_call_plotters(monkeypatch):
    app = _LoadApp()
    app.upload("vis-obs-dat-upload", OBSERVE, "observe.dat")
    state = app.runtime.get_runtime_state()
    observed = state["obs_data"]
    old_names = state["station_names"]
    figure = go.Figure(go.Scatter(x=[1, 2], y=[3, 4], customdata=[s.name for s in observed.stations]))
    old_names.bind_figure(figure, ["data", 0, "customdata"], observed.stations)
    figure = json.loads(pio.to_json(figure))
    keys = {str(i): old_names.key(s) for i, s in enumerate(observed.stations)}

    def forbidden(*args, **kwargs):
        pytest.fail("CSV refresh invoked numerical or matching work")

    monkeypatch.setattr("mtvis.femtic_station_metadata.match_station_pairs_by_xy", forbidden)
    monkeypatch.setattr(sections_plotting, "_station_curve_arrays", forbidden)
    monkeypatch.setattr(sections_plotting, "_component_rms_values_for_pair", forbidden)
    assert _manual(app, _csv()).status_code == 200
    state.update(app.runtime.get_runtime_state())
    callbacks = _callbacks(state)  # Its plotter dependencies are None: none may be called.
    monkeypatch.setattr(analysis_callbacks, "ctx", SimpleNamespace(triggered_prop_ids={"station-labels-version.data": 1}))
    container = {"type": "Div", "props": {"children": [
        {"type": "Div", "props": {"children": observed.stations[0].name,
            "data-station-key": old_names.key(observed.stations[0]), "data-station-source": old_names.source,
            "data-station-fallback": observed.stations[0].name}},
        {"type": "Graph", "props": {"figure": figure}},
    ]}}
    for name in ("create_heatmap_callback", "create_pseudo_section_callback", "create_obs_curves_section_callback",
                 "create_rms_section_callback"):
        callback = callbacks[name]
        values = {"current_children": container, "current_map_fig": figure, "current_side_fig": figure}
        args = []
        for parameter in inspect.signature(callback).parameters.values():
            args.append(container if parameter.kind == inspect.Parameter.VAR_POSITIONAL else values.get(parameter.name))
        result = callback(*args)
        patches = [item for item in result if hasattr(item, "to_plotly_json")]
        assert patches, name
        assert all(item is no_update or hasattr(item, "to_plotly_json") for item in result), name
    options = callbacks["refresh_observed_station_options"](None, 1, "1", ["0", "1"], keys)
    assert options[1] is no_update and options[3] is no_update
    assert len({option["label"] for option in options[0]}) == 2
    assert options[4] == keys
    export_options, selected = callbacks["populate_export_depth_stations"](None, 1, observed.stations[1].name)
    assert selected == observed.stations[1].name
    assert [item["value"] for item in export_options] == [s.name for s in observed.stations]
    # An unbuilt/hidden plot stays unbuilt; a label event does not mark it outdated.
    for name in ("create_heatmap_callback", "create_pseudo_section_callback", "create_obs_curves_section_callback",
                 "create_rms_section_callback"):
        args = [None for _ in inspect.signature(callbacks[name]).parameters.values()]
        assert all(item is no_update for item in callbacks[name](*args))
    profile = {"points": [{"x": 1., "y": 2., "name": observed.stations[0].name,
                            "station_key": old_names.key(observed.stations[0]),
                            "station_source": old_names.source}], "corridor_width_km": 0.7}
    original_profile = copy.deepcopy(profile)
    normalized = visualization_callbacks._coerce_active_profile(profile)
    assert normalized == profile
    profile_callback = next(spec["callback"].__wrapped__ for spec in app.app.callback_map.values()
                            if "callback" in spec and spec["callback"].__wrapped__.__name__ == "present_profile_selection_view")
    monkeypatch.setattr(visualization_callbacks, "ctx", SimpleNamespace(triggered_prop_ids={"station-labels-version.data": 1}))
    monkeypatch.setattr(visualization_callbacks, "_build_profile_selection_figure", forbidden)
    result = profile_callback(None, "ru", 1, figure)
    assert result is not no_update
    assert profile == original_profile
    assert not app.vtk_calls


def test_selection_is_transferred_by_identity_after_reload_not_shared_caption(monkeypatch):
    observed, _, names = _names()
    keys = {str(i): names.key(s) for i, s in enumerate(observed.stations)}
    reordered = copy.deepcopy(observed)
    reordered.stations.reverse()
    for row in reordered.metadata["femtic_station_records"]:
        row["station_index"] = 1 - row["station_index"]
    new_names = StationNames.from_datasets(reordered, None, "new-load").with_metadata(
        read_femtic_stations_csv(_csv(), reordered))
    callbacks = _callbacks({"obs_data": reordered, "model_data": None, "station_names": new_names})
    monkeypatch.setattr(analysis_callbacks, "ctx", SimpleNamespace(triggered_prop_ids={"loaded-data-version.data": 1}))
    result = callbacks["refresh_observed_station_options"](None, None, "0", ["0", "1"], keys)
    assert result[1] == "1" and result[3] == ["1", "0"]


def test_button_visibility_uses_observations_format_in_both_load_modes():
    app = _LoadApp()
    callback = next(spec["callback"].__wrapped__ for spec in app.app.callback_map.values()
                    if "vis-station-names-block.style" in str(spec.get("output")))
    assert callback(None) == {"display": "none"}
    app.upload("vis-obs-dat-upload", OBS_TEXT, "observe.dat")
    assert callback(None) == {"display": "none"}
    app.upload("vis-obs-dat-upload", OBSERVE, "observe.dat")
    assert callback(None) == {}
    app.runtime.clear_loaded_state()
    assert callback(None) == {"display": "none"}


def test_repeated_csv_partial_csv_and_replaced_observations_do_not_reuse_names():
    app = _LoadApp()
    app.upload("vis-obs-dat-upload", OBSERVE, "observe.dat")
    observed = app.runtime.obs_data
    snapshot = copy.deepcopy(observed)
    versions = (app.runtime.get_runtime_state()["data_version"], app.runtime.grid_size_version)
    for label in ("First", "Second"):
        rows = _rows()
        for row in rows:
            row["site_name"] = label
        _manual(app, _csv(rows))
        assert [app.runtime.station_names.label(s) for s in observed.stations] == [label] * 2
    _manual(app, _csv([_rows()[0]]))
    assert sorted(app.runtime.station_names.label(s) for s in observed.stations) == ["FEM19", "Same name"]
    assert observed == snapshot and app.runtime.obs_data is observed
    assert (app.runtime.get_runtime_state()["data_version"], app.runtime.grid_size_version) == versions
    app.upload("vis-obs-dat-upload", OBSERVE, "replacement.dat")
    assert all(app.runtime.station_names.label(s) == s.name for s in app.runtime.obs_data.stations)
    app.runtime.clear_loaded_state()
    assert app.runtime.station_names == StationNames()


def test_rho_z_keeps_values_and_output_filename_when_display_name_changes(monkeypatch):
    from test_rho_z_export import _grid

    observed, original, named = _names()
    monkeypatch.setattr(sections_plotting, "cache_dataset", _grid())
    monkeypatch.setattr(sections_plotting, "STATION_NAMES", original)
    state = {"obs_data": observed, "model_data": None, "station_names": original}
    callbacks = _callbacks(state)
    station = observed.stations[0]
    download_before, status_before = callbacks["export_depth_profile_callback"](1, station.name)
    monkeypatch.setattr(sections_plotting, "STATION_NAMES", named)
    state["station_names"] = named
    download_after, status_after = callbacks["export_depth_profile_callback"](1, station.name)
    assert download_after == download_before
    before = json.loads(status_before.to_plotly_json()["props"]["data-i18n"])["text"]
    after = json.loads(status_after.to_plotly_json()["props"]["data-i18n"])["text"]
    assert before["key"] == "slice.rhoz_exported"
    assert before["params"]["station"] == station.name
    assert after == {**before, "params": {**before["params"], "station": "Same name"}}


def test_dash_dispatches_label_patches_through_the_existing_output_owners():
    app = _LoadApp()
    dependencies = dict.fromkeys(inspect.signature(analysis_callbacks.register_analysis_callbacks).parameters)
    dependencies.update(app=app.app, get_runtime_state=app.runtime.get_runtime_state)
    analysis_callbacks.register_analysis_callbacks(**dependencies)
    app.upload("vis-obs-dat-upload", OBSERVE, "observe.dat")
    observed = app.runtime.obs_data
    names = app.runtime.station_names
    fig = go.Figure(go.Scatter(customdata=[s.name for s in observed.stations]))
    names.bind_figure(fig, ["data", 0, "customdata"], observed.stations)
    figure = json.loads(pio.to_json(fig))
    component = {"type": "Graph", "namespace": "dash_core_components", "props": {"figure": figure}}
    _manual(app, _csv())
    values = {
        ("station-labels-version", "data"): app.runtime.station_labels_revision,
        ("profile-heatmap-container", "children"): component,
        ("pseudo-section-container", "children"): component,
        ("observed-curves-section", "children"): component,
        ("inversion-rms-map-graph", "figure"): figure,
        ("inversion-rms-side-graph", "figure"): figure,
        ("profile-selection-graph", "figure"): figure,
    }
    for marker in ("profile-heatmap-container.children", "pseudo-section-container.children",
                   "observed-curves-section.children", "inversion-rms-map-graph.figure",
                   "profile-selection-graph.figure"):
        response = app.call(marker, values, "station-labels-version.data")
        assert response.status_code == 200, response.data
        assert '"__dash_patch_update"' in response.get_data(as_text=True)
    values.update({
        ("observed-curves-station-select", "value"): "1",
        ("observed-curves-station-multiselect", "value"): ["0", "1"],
        ("observed-curves-station-identities", "data"): {
            str(i): names.key(s) for i, s in enumerate(observed.stations)},
    })
    response = app.call("observed-curves-station-select.data", values, "station-labels-version.data")
    assert response.status_code == 200
    result = response.get_json()["response"]
    assert set(result["observed-curves-station-select"]) == {"data"}
    assert set(result["observed-curves-station-multiselect"]) == {"data"}
    assert not app.vtk_calls
