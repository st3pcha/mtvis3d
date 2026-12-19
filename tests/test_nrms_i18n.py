import copy
from dataclasses import replace
from types import SimpleNamespace

from dash import no_update
import numpy as np
import pytest

from mtvis import sections_plotting as plotting
from mtvis.femtic_station_metadata import StationNames
from mtvis.i18n import translate
from mtvis.layout.nrms_tab_layout import (
    NRMS_CHOICE_LABELS, NRMS_GRAPH_IDS, NRMS_TEXT_LABELS, build_nrms_tab_layout,
)
from mtvis.mt_data_structures import MTDataset
from mtvis.slice_i18n import slice_text_patch
from test_localization_callbacks import _expected_payload
from test_sections_plotting import _make_station_with_impedance_periods
from test_slice_i18n import _apply
from test_startup_localization import _run_js
from test_visualization_dynamic_i18n import _bound_nodes, _post_text, _raw
from test_visualization_loading import _LoadApp


COMPONENTS = ("Zxx", "Zxy", "Zyx", "Zyy", "Wzx", "Wzy")
COMPONENT_ATTRS = ("zxx", "zxy", "zyx", "zyy", "tx", "ty")
MAP_ID, SIDE_ID = NRMS_GRAPH_IDS


@pytest.fixture
def application():
    from mtvis import app
    return app


@pytest.fixture
def datasets(monkeypatch):
    observed = MTDataset(stations=[
        _make_station_with_impedance_periods(name, index, index, [1., 4., 20.],
                                             include_additional=True, include_tipper=True)
        for index, name in enumerate(("  Станция A / Site A  ", "Станция Б"))
    ])
    modelled = copy.deepcopy(observed)
    for i, station in enumerate(modelled.stations, 1):
        for j, frequency in enumerate(station.frequencies, 1):
            for k, attr in enumerate(COMPONENT_ATTRS, 1):
                component = getattr(frequency, attr)
                component.real += float(np.sqrt(2)) * component.error * i * j * k
    names = StationNames.from_datasets(observed, modelled, "nrms-test")
    monkeypatch.setattr(plotting, "STATION_NAMES", names)
    return observed, modelled, names


def test_every_static_label_is_bound_or_a_technical_name():
    layout = _raw(build_nrms_tab_layout())
    bindings = {(cid, prop) for cid, prop, _ in NRMS_TEXT_LABELS + NRMS_CHOICE_LABELS}
    period_label = ("inversion-rms-map-period", "label")
    expected = _expected_payload("ru")
    invariant = {
        "nRMS", "×1", "×2", "×3", "×4", *COMPONENTS,
        "Jet", "Turbo", "Rainbow", "RdBu_r", "Reds", "RdYlGn_r", "Spectral_r", "balance", "curl", "Portland",
        "Segoe UI", "Arial", "Helvetica", "Open Sans", "Calibri", "Verdana", "Times New Roman", "Georgia",
    }
    seen = set()

    def visit(value, path=None):
        if isinstance(value, list):
            for item in value:
                visit(item, path)
        elif isinstance(value, str):
            assert value in invariant, (path, value)
        elif isinstance(value, dict) and "props" in value:
            props = value["props"]
            cid = props.get("id")
            for prop in ("children", "label", "placeholder", "title", "description", "nothingFoundMessage", "data"):
                path = (cid, prop)
                if path in bindings:
                    seen.add(path)
                    assert props[prop] == expected[cid][prop]
                elif path == period_label:
                    assert props[prop] == translate("period", "ru")
                elif prop == "data":
                    for option in props.get(prop, []):
                        visit(option["label"] if isinstance(option, dict) else option, path)
                elif prop in props:
                    visit(props[prop], path)

    visit(layout)
    assert seen == bindings


def _clientside_callback(app, spec):
    function = spec["clientside_function"]
    script = next(script for script in app._inline_scripts if function["function_name"] in script)
    return [script, function["namespace"], function["function_name"]]


def test_saved_en_and_static_round_trip_keep_nrms_controls(application):
    app = application.app
    client = app.server.test_client()
    dependencies = client.get("/_dash-dependencies").get_json()
    assert len({spec["output"] for spec in dependencies}) == len(dependencies)
    label = next(spec for spec in dependencies if spec["output"] == "inversion-rms-map-period.label")
    assert not label["prevent_initial_call"]
    assert all({"id": "ui-language", "property": "value"} not in spec["inputs"]
               for spec in dependencies if any(marker in spec["output"] for marker in
                                              ("rms-analysis-message.children", "inversion-rms-map-period.data")))

    labels = {}
    for locale in ("ru", "en"):
        response = _LoadApp.call(SimpleNamespace(app=app), "tab-nrms-label.children",
                                 {("ui-language", "value"): locale}, "ui-language.value")
        assert response.status_code == 200
        labels[locale] = {cid: props for cid, props in response.get_json()["response"].items()
                          if cid.startswith("inversion-rms-") or cid == "tab-nrms-label"}
    _run_js("""
function registered([script, namespace, name]) {
    eval(script);
    return window.dash_clientside[namespace][name];
}
const periodLabel = registered(input.callback);
index(input.layout);
const original = structuredClone(input.layout);
prepareLayout(input.layout);
index(input.layout);
for (const [id, props] of Object.entries(input.labels.en)) {
    for (const [prop, text] of Object.entries(props)) assert.deepEqual(propsById.get(id)[prop], text, id);
}
const period = propsById.get("inversion-rms-map-period");
assert.equal(period.label, "Period, s");
for (const id of input.graphs) assert.equal(propsById.get(id).config.locale, "en-US");
const mode = propsById.get("inversion-rms-map-period-mode");
mode.value = "decade";
period.value = "10";
period.data = [{value: "10", label: "10 - 100"}];
const panels = propsById.get("inversion-rms-panels");
panels.value = ["map"];
const component = propsById.get("inversion-rms-map-component");
component.value = "Wzy";
const lower = propsById.get("inversion-rms-min");
lower.value = 1.5;
for (const locale of ["ru", "en", "ru"]) {
    for (const [id, props] of Object.entries(input.labels[locale])) Object.assign(propsById.get(id), props);
    assert.equal(periodLabel(locale, "period"), input.periodLabels[locale][0]);
    period.label = periodLabel(locale, mode.value);
    assert.equal(period.label, input.periodLabels[locale][1]);
    assert.deepEqual([mode.value, period.value, panels.value, component.value, lower.value],
                     ["decade", "10", ["map"], "Wzy", 1.5]);
    assert.deepEqual(period.data, [{value: "10", label: "10 - 100"}]);
}
saved = null;
const untouched = structuredClone(original);
prepareLayout(original);
assert.deepEqual(original, untouched);
""", layout=client.get("/_dash-layout").get_json(), labels=labels, saved='["en","ru"]',
        graphs=NRMS_GRAPH_IDS, callback=_clientside_callback(app, label),
        periodLabels={locale: [translate(key, locale) for key in ("period", "nrms.decade_seconds")]
                      for locale in ("ru", "en")})


def _round_trip(figure, *, hidden_trace=True):
    original = _raw(figure)
    original["layout"]["xaxis"].update(range=[0.15, 0.75], autorange=False)
    if hidden_trace:
        original["data"][0]["visible"] = "legendonly"
    shown = copy.deepcopy(original)
    operations = slice_text_patch(shown, "en").to_plotly_json()
    assert all(operation["location"][-1] in {"text", "hovertemplate"}
               for operation in operations["operations"])
    _apply(shown, operations)
    english = copy.deepcopy(shown)
    assert slice_text_patch(shown, "en") is no_update
    _apply(shown, slice_text_patch(shown, "ru").to_plotly_json())
    assert shown == original
    return english


@pytest.mark.parametrize("render_mode,period_mode,component,factor,title", [
    ("offset_symbols", "all", "Zxy", np.sqrt(14 / 3), ""),
    ("component_bubble_maps", "decade", "Zxy", np.sqrt(2.5), "Periods 1–4 s"),
    ("component_bubble_maps", "period", "Zxy", 2., "Period 4 s"),
    *[("component_bubbles", "period", component, 2., "Period 4 s") for component in COMPONENTS],
])
def test_map_modes_bind_titles_axes_and_hover_and_keep_numeric_misfits(
    datasets, render_mode, period_mode, component, factor, title,
):
    observed, modelled, _ = datasets
    is_single = render_mode == "component_bubbles"
    geographic = render_mode == "component_bubble_maps"
    for station in observed.stations:
        station.lon, station.lat = (120 + station.x, 60 + station.y) if geographic else (np.nan, np.nan)
    figure = plotting.create_inversion_rms_plotly(
        observed, modelled, selected_panels=["map"], map_render_mode=render_mode,
        map_period_mode=period_mode, map_period=1 if period_mode == "decade" else 4,
        map_component=component, rms_min=1, rms_max=70, colorscale="Turbo",
    )
    expected_components = (component,) if is_single else COMPONENTS
    assert [trace.name for trace in figure.data] == [f"nRMS {label}" for label in expected_components]
    station_index = {station.name: index for index, station in enumerate(observed.stations, 1)}
    for trace, label in zip(figure.data, expected_components):
        station_order = [station_index[name] for name in trace.text]
        np.testing.assert_allclose(trace.marker.color, factor * (COMPONENTS.index(label) + 1) * np.array(station_order))
        assert trace.marker.cmin == 1 and trace.marker.cmax == 70
        assert "Пункт МТЗ" in trace.hovertemplate
    assert figure.data[0].marker.colorbar.title.text == "nRMS"
    english = _round_trip(figure)
    layout = english["layout"]
    assert layout["title"]["text"] == title
    if geographic:
        assert [a["text"] for a in layout["annotations"][-2:]] == ["Longitude, °", "Latitude, °"]
    else:
        assert [layout[f"{axis}axis"]["title"]["text"] for axis in ("x", "y")] == ["Distance, km"] * 2
    assert all("MT station" in trace["hovertemplate"] for trace in english["data"])
    assert any(observed.stations[0].name in trace["text"] for trace in english["data"])


@pytest.mark.parametrize("panels,aggregation,summary", [
    (["period"], "period", "summary"), (["station"], "period", "components"),
    (["period", "station"], "decade", "summary"),
])
def test_chart_modes_keep_period_categories_and_rms_statistics(datasets, panels, aggregation, summary):
    observed, modelled, _ = datasets
    figure = plotting.create_inversion_rms_plotly(
        observed, modelled, selected_panels=panels, period_aggregation=aggregation, station_summary_mode=summary,
    )
    english = _round_trip(figure)
    assert [a["text"] for a in english["layout"]["annotations"][:len(panels)]] == [
        "nRMS by period" if panel == "period" else "nRMS by station" for panel in panels
    ]
    if "period" in panels:
        periods = np.array([1., 2., 3.]) * np.sqrt(2.5) if aggregation == "period" else [2.5, 3 * np.sqrt(2.5)]
        assert english["layout"]["xaxis"]["title"]["text"] == "Period, s"
        for index, trace in enumerate(figure.data[:6]):
            assert trace.name == f"nRMS {COMPONENTS[index]}"
            np.testing.assert_allclose(trace.y, np.asarray(periods) * (index + 1))
            assert ("Decade" if aggregation == "decade" else "Period") in english["data"][index]["hovertemplate"]
    if "station" in panels:
        offset = 6 if "period" in panels else 0
        axis = "xaxis2" if offset else "xaxis"
        assert english["layout"][axis]["title"]["text"] == "MT station"
        factors = range(1, 7) if summary == "components" else (np.sqrt(7.5), np.sqrt(30.5))
        assert len(figure.data[offset:]) == len(factors)
        for trace, factor in zip(figure.data[offset:], factors):
            station_order = [1 if name == observed.stations[0].name else 2 for name in trace.customdata]
            np.testing.assert_allclose(trace.y, np.array(station_order) * np.sqrt(14 / 3) * factor)
        assert [t["name"] for t in english["data"][offset:]] == (
            [f"nRMS {label}" for label in COMPONENTS] if summary == "components" else ["Z", "W"]
        )


def _nrms_response(application, values=None, event="loaded-data-version.data"):
    inputs = {("main-tabs", "value"): "nrms", ("inversion-rms-map-period-mode", "value"): "period",
              ("inversion-rms-map-period", "value"): "4", ("inversion-rms-show-station-labels", "checked"): True}
    inputs.update(values or {})
    response = _LoadApp.call(SimpleNamespace(app=application.app), "rms-analysis-message.children", inputs, event)
    assert response.status_code == 200, response.get_data(as_text=True)
    return response.get_json()["response"]


@pytest.mark.parametrize("branch,key", [
    ("missing_obs", "nrms.load_obs"), ("missing_model", "nrms.load_model"),
    ("unmatched", "nrms.no_matching_stations"), ("disjoint_periods", "nrms.no_valid_misfits"),
    ("invalid", "nrms.no_valid_misfits"), ("missing_wzy", "nrms.no_component_data"),
    ("missing_period", "nrms.no_map_period_data"), ("missing_decade", "nrms.map_decade_fallback"), ("error", "p1.error"),
])
def test_dynamic_messages_first_response_and_live_switch(application, datasets, monkeypatch, branch, key):
    observed, modelled, names = datasets
    settings, params = {}, {}
    if branch == "unmatched":
        for station in modelled.stations:
            station.x += 30
        settings[("inversion-rms-panels", "value")] = ["period", "station"]
    if branch == "disjoint_periods":
        for station in modelled.stations:
            for frequency in station.frequencies:
                frequency.period += 100
                for attr in COMPONENT_ATTRS:
                    getattr(frequency, attr).period = frequency.period
    if branch in {"invalid", "missing_wzy"}:
        for station in modelled.stations:
            for frequency in station.frequencies:
                if branch == "missing_wzy":
                    frequency.ty = None
                else:
                    for attr in COMPONENT_ATTRS:
                        getattr(frequency, attr).real = np.nan
    if branch == "invalid":
        settings[("inversion-rms-panels", "value")] = ["period", "station"]
    if branch == "missing_wzy":
        settings = {("inversion-rms-map-render-mode", "value"): "component_bubbles",
                    ("inversion-rms-map-component", "value"): "Wzy"}
        params = {"component": "Wzy"}
    elif branch == "missing_period":
        settings[("inversion-rms-map-period", "value")] = "40"
    elif branch == "missing_decade":
        settings.update({("inversion-rms-map-period-mode", "value"): "decade",
                         ("inversion-rms-map-period", "value"): "100"})
    elif branch == "error":
        params = {"error": "Станция Б / diagnostic"}

        def fail(*args, **kwargs):
            raise ValueError(params["error"])

        monkeypatch.setattr(plotting, "create_inversion_rms_plotly", fail)
    monkeypatch.setattr(application.runtime, "obs_data", None if branch == "missing_obs" else observed)
    monkeypatch.setattr(application.runtime, "model_data", None if branch == "missing_model" else modelled)
    monkeypatch.setattr(application.runtime, "station_names", names)
    response = _nrms_response(application, settings)
    nodes = _bound_nodes(response["rms-analysis-message"]["children"])
    assert len(nodes) == 1 and nodes[0]["children"] == ""
    if branch == "missing_decade":
        assert response[MAP_ID]["figure"]["layout"]["title"]["text"] == "Периоды 1 – 4 с"
        assert response[MAP_ID]["figure"]["data"]
    for locale in ("ru", "en", "ru"):
        assert _post_text(application.app, nodes, locale)["nrms-status"]["children"] == translate(key, locale, **params)
    _run_js("""
propsById.set("ui-language", {value: "en"});
prepareResponse({}, input.response);
index(input.response["rms-analysis-message"].children);
assert.equal(propsById.get("nrms-status").children, input.expected);
""", response=response, expected=translate(key, "en", **params))


def test_late_figure_and_csv_patches_preserve_display_state_without_plotters(
    application, datasets, monkeypatch,
):
    observed, modelled, names = datasets
    monkeypatch.setattr(application.runtime, "obs_data", observed)
    monkeypatch.setattr(application.runtime, "model_data", modelled)
    monkeypatch.setattr(application.runtime, "station_names", names)
    response = _nrms_response(application)
    figures = {(id, "figure"): response[id]["figure"] for id in NRMS_GRAPH_IDS}
    new_result = _nrms_response(application, {
        **figures, ("inversion-rms-max", "value"): 9, ("inversion-rms-map-period", "value"): "20",
    })
    assert new_result[MAP_ID]["figure"]["layout"]["uirevision"] != figures[(MAP_ID, "figure")]["layout"]["uirevision"]
    label = "  Имя из CSV / A  "
    monkeypatch.setattr(application.runtime, "station_names", replace(names, labels={key: label for key in names.keys.values()}))

    def forbidden(*args, **kwargs):
        pytest.fail("Text or tab revisit invoked numerical or file work")

    monkeypatch.setattr(plotting, "create_inversion_rms_plotly", forbidden)
    monkeypatch.setattr(application.runtime, "decode_uploaded_text", forbidden)
    assert _nrms_response(application, figures, "main-tabs.value") == {}
    assert _nrms_response(application, {("main-tabs", "value"): "convergence"}, "main-tabs.value") == {}
    cleared = _nrms_response(application, {("main-tabs", "value"): "convergence"})
    assert all(cleared[id]["figure"] == {} for id in NRMS_GRAPH_IDS)
    csv_response = _nrms_response(application, figures, "station-labels-version.data")
    assert set(csv_response) == set(NRMS_GRAPH_IDS)
    for id in NRMS_GRAPH_IDS:
        assert set(csv_response[id]) == {"figure"}
        allowed = {tuple(binding["path"]) for binding in response[id]["figure"]["layout"]["meta"]["station_label_bindings"]}
        assert {tuple(op["location"]) for op in csv_response[id]["figure"]["operations"]} == allowed

    app = application.app
    deps = app.server.test_client().get("/_dash-dependencies").get_json()
    switch = next(spec for spec in deps if spec["clientside_function"] and any(
        "updateNrmsFigures" in script and spec["clientside_function"]["function_name"] in script
        for script in app._inline_scripts
    ))
    _run_js("""
const [script, namespace, name] = input.callback;
eval(script);
const switchLanguage = window.dash_clientside[namespace][name];
const language = {value: "en"};
propsById.set("ui-language", language);
window.dash_clientside.set_props = () => assert.fail("Absent graph was patched");
propsById.set("nrms-rms-figures", {children: []});
switchLanguage();

const payload = structuredClone(input.response);
prepareResponse({}, payload);
const [mapId, sideId] = input.graphs;
assert.equal(payload[mapId].figure.layout.title.text, "Period 4 s");
assert.equal(payload[sideId].figure.layout.annotations[0].text, "nRMS by period");
assert.equal(payload[sideId].figure.layout.annotations[1].text, "nRMS by station");
const late = structuredClone(input.newResult);
prepareResponse({}, late);
assert.equal(late[mapId].figure.layout.title.text, "Period 20 s");
assert.notDeepEqual(late[mapId].figure.data[0].marker.color, payload[mapId].figure.data[0].marker.color);

index(input.layout);
propsById.set("ui-language", language);
const csv = structuredClone(input.csv);
prepareResponse({}, csv);
assert.deepEqual(csv, input.csv);
function apply(target, patch) {
    assert.equal(patch.__dash_patch_update, "__dash_patch_update");
    for (const {operation, location, params} of patch.operations) {
        assert.equal(operation, "Assign");
        location.slice(0, -1).reduce((parent, key) => parent[key], target)[location.at(-1)] = params.value;
    }
}
for (const id of input.graphs) {
    const graph = propsById.get(id);
    graph.figure = payload[id].figure;
    graph.figure.layout.xaxis.range = [0.15, 0.75];
    graph.figure.layout.xaxis.autorange = false;
    graph.figure.data[0].visible = "legendonly";
    apply(graph.figure, csv[id].figure);
}
const baselines = new Map(input.graphs.map(id => [id, structuredClone(propsById.get(id))]));
window.dash_clientside.set_props = (id, props) => {
    const graph = propsById.get(id);
    assert.ok(graph?.figure, `Absent graph was patched: ${id}`);
    const textBindings = graph.figure.layout?.meta?.slice_text_bindings || [];
    const allowed = new Map(textBindings.map(binding =>
        [JSON.stringify(binding.path), binding.presentation[language.value]]));
    for (const [prop, patch] of Object.entries(props)) {
        if (prop === "figure") {
            for (const op of patch.operations) {
                const path = JSON.stringify(op.location);
                assert.ok(allowed.has(path), `Unexpected figure patch: ${id} ${path}`);
                assert.deepEqual(op.params.value, allowed.get(path));
            }
        } else {
            assert.equal(prop, "config");
            assert.deepEqual(patch.operations, [{
                operation: "Assign", location: ["locale"],
                params: {value: language.value === "en" ? "en-US" : "ru"},
            }]);
        }
        apply(graph[prop], patch);
    }
};
for (const locale of ["en", "ru", "en", "ru", "en"]) {
    language.value = locale;
    switchLanguage();
    for (const id of input.graphs) {
        const graph = propsById.get(id);
        assert.equal(graph.config.locale, locale === "en" ? "en-US" : "ru");
        assert.equal(graph.config.locales.ru.dictionary.Zoom, input.zoom);
        assert.ok(JSON.stringify(graph.figure.data).includes(input.label));
    }
}
for (const id of input.graphs) {
    baselines.get(id).config.locale = "en-US";
    assert.deepEqual(propsById.get(id), baselines.get(id));
}
""", response=response, newResult=new_result, csv=csv_response, layout=app.server.test_client().get("/_dash-layout").get_json(),
        graphs=NRMS_GRAPH_IDS, callback=_clientside_callback(app, switch), label=label,
        zoom=translate("curves.modebar.zoom", "ru"))
