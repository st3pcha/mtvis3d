import copy
from dataclasses import replace
from types import SimpleNamespace

from dash import no_update
import pytest

from mtvis import sections_plotting as plotting
from mtvis.femtic_station_metadata import StationNames, station_label_patch
from mtvis.i18n import translate
from mtvis.layout.observed_curves_tab_layout import (
    CURVE_CHOICE_LABELS,
    CURVE_TEXT_LABELS,
    build_observed_curves_tab_layout,
)
from mtvis.mt_data_structures import MTDataset
from mtvis.slice_i18n import localize_slice_figure, slice_text_patch
from test_localization_callbacks import _expected_payload
from test_sections_plotting import _make_station_with_impedance_periods
from test_slice_i18n import _apply
from test_startup_localization import _run_js
from test_visualization_dynamic_i18n import _bound_nodes, _post_text, _raw
from test_visualization_loading import _LoadApp


def test_all_visible_static_text_is_bound_or_scientific():
    layout = _raw(build_observed_curves_tab_layout())
    bindings = {(cid, prop) for cid, prop, _ in CURVE_TEXT_LABELS + CURVE_CHOICE_LABELS}
    expected = _expected_payload("ru")
    invariant = {"xy", "yx", "xx", "yy", "W", ", W", "zx", "zy", "Re", "Im", "Re / Im",
                 "|Z|, [mV/km]/[nT]", "φ, °", "Re/Im Z", "Re/Im W", "|W|", "×1", "×2", "×3", "×4"}
    seen = set()

    def visit(value, path=None):
        if isinstance(value, list):
            for child in value:
                visit(child, path)
        elif isinstance(value, str):
            assert value in invariant, (path, value)
        elif isinstance(value, dict) and "props" in value:
            props = value["props"]
            for prop in ("children", "label", "placeholder", "title", "description", "nothingFoundMessage", "data"):
                cid = props.get("id")
                path = (cid, prop)
                if path in bindings:
                    seen.add(path)
                    assert props[prop] == expected[cid][prop]
                elif prop == "data":
                    choices = props.get(prop)
                    for choice in choices if isinstance(choices, list) else ():
                        if isinstance(choice, dict) and "label" in choice:
                            visit(choice["label"], path)
                elif prop in props:
                    visit(props[prop], path)

    visit(layout)
    assert seen == bindings


@pytest.fixture
def datasets(monkeypatch):
    observed = MTDataset(stations=[
        _make_station_with_impedance_periods(name, index, 0, [1., 10.],
                                             include_additional=True, include_tipper=True)
        for index, name in enumerate((" Станция A / Site A ", "Станция Б"))
    ])
    modelled = copy.deepcopy(observed)
    names = StationNames.from_datasets(observed, modelled, "curves-test")
    monkeypatch.setattr(plotting, "LABELS", {})
    monkeypatch.setattr(plotting, "STATION_NAMES", names)
    return observed, modelled, names


@pytest.mark.parametrize("quantity,panels,combined,convention,axis,caption", [
    ("rho", "common", False, "wiese", "ρ<sub>a</sub>, Ω·m",
     "φ<sub>xy</sub> / φ<sub>yx</sub> / φ<sub>xx</sub> / φ<sub>yy</sub>"),
    ("abs", "diag", False, "parkinson", "|Z|, mV/(km·nT)", "|Z<sub>xx</sub>| / |Z<sub>yy</sub>|"),
    ("reim", "each", True, "wiese", "Re, Im Z", "Re, Im Z<sub>xy</sub>"),
])
def test_plot_families_keep_arrays_arrows_errors_and_live_view(datasets, quantity, panels, combined,
                                                            convention, axis, caption):
    observed, modelled, _ = datasets
    figure = plotting.create_obs_curves_sections_plotly(
        observed, model_data=modelled, arrow_convention=convention,
        panel_selection={"z_components": ["xy", "yx", "xx", "yy"], "z_quantity": quantity, "z_panels": panels,
                         "tipper_curves": True, "w_one_panel": combined, "reim_one_panel": combined},
    )
    assert figure is not None
    figure.update_layout(uirevision="retained")
    localize_slice_figure(figure, "ru")
    original = _raw(figure)
    original["layout"]["xaxis"]["range"] = [0.2, 0.8]
    original["layout"]["xaxis"]["autorange"] = False
    curve = next(trace for trace in original["data"] if "error_y" in trace)
    curve["visible"] = "legendonly"
    assert curve["error_y"]["visible"] is True
    translated = copy.deepcopy(original)
    patch = slice_text_patch(translated, "en").to_plotly_json()
    allowed = {tuple(binding["path"]) for binding in original["layout"]["meta"]["slice_text_bindings"]}
    assert all(tuple(operation["location"]) in allowed for operation in patch["operations"])
    _apply(translated, patch)
    layout = translated["layout"]
    assert layout["meta"]["observed_curves_title"] == observed.stations[0].name
    assert layout["yaxis"]["title"]["text"] == axis
    assert any(axis.get("title", {}).get("text") == "Period, s"
               for key, axis in layout.items() if key.startswith("xaxis"))
    annotations = {annotation["text"] for annotation in layout["annotations"]}
    assert {caption, "Induction arrows, Re W", "Induction arrows, Im W"} <= annotations
    assert any("W<sub>zx</sub>" in text for text in annotations)
    assert any("W<sub>zy</sub>" in text for text in annotations)
    traces = translated["data"]
    labels = [trace.get("name", "") for trace in traces]
    assert any("<sup>obs</sup>" in name for name in labels)
    assert any("<sup>calc</sup>" in name for name in labels)
    assert any("Confidence intervals" in trace.get("hovertemplate", "") for trace in traces)
    for trace in (trace for trace in traces if trace.get("hovertemplate") == "%{text}<extra></extra>"):
        assert trace["text"][0].startswith("T = 1 s<br>obs: |W| = ")
        assert "<br>calc: |W| = " in trace["text"][0]
        assert "Azimuth = " in trace["text"][0]
    assert slice_text_patch(translated, "en") is no_update
    _apply(translated, slice_text_patch(translated, "ru").to_plotly_json())
    assert translated == original


@pytest.fixture
def application():
    from mtvis import app
    return app


def _call(application, marker, values, event):
    response = _LoadApp.call(SimpleNamespace(app=application.app), marker, values, event)
    assert response.status_code == 200, response.get_data(as_text=True)
    return response.get_json()["response"]


def _curves(application, **settings):
    values = {
        ("main-tabs", "value"): "observed-curves", ("observed-curves-outdated", "data"): True,
        ("observed-curves-view-mode", "value"): "grid", ("observed-curves-z-components", "value"): ["xy"],
        ("observed-curves-z-quantity", "value"): "rho", ("observed-curves-show-observed", "checked"): True,
        ("observed-curves-show-modelled", "checked"): True, ("observed-curves-show-ci", "checked"): True,
        ("observed-curves-stations-per-page", "value"): 1, ("observed-curves-page", "value"): 2,
    }
    values.update(settings.get("values", {}))
    return _call(application, "observed-curves-section.children", values,
                 settings.get("event", "loaded-data-version.data"))


@pytest.mark.parametrize("branch,key", [
    ("no_data", "curves.hint"), ("no_components", "curves.no_components"),
    ("no_tipper", "curves.empty"), ("error", "p1.error"),
])
def test_status_first_response_and_live_text_switch(application, datasets, monkeypatch, branch, key):
    observed, _, _ = datasets
    monkeypatch.setattr(application.runtime, "obs_data", None if branch == "no_data" else observed)
    monkeypatch.setattr(application.runtime, "model_data", None)
    values = {}
    if branch in {"no_components", "no_tipper"}:
        values["observed-curves-z-components", "value"] = []
    if branch == "no_tipper":
        for station in observed.stations:
            for frequency in station.frequencies:
                frequency.tx = frequency.ty = None
        values["observed-curves-induction-arrows", "checked"] = True
        values["observed-curves-w-parts", "value"] = ["real", "imag"]
    if branch == "error":
        def fail(*args, **kwargs):
            raise ValueError("Моя ошибка / diagnostic")
        monkeypatch.setattr(plotting, "create_obs_curves_sections_plotly", fail)
    response = _curves(application, values=values)
    children = response["observed-curves-section"]["children"]
    nodes = _bound_nodes(children)
    assert len(nodes) == 1
    assert response["observed-curves-outdated"]["data"] is False
    params = ({"tab": translate("tabs.visualization", "en")} if branch == "no_data" else
              {"error": "Моя ошибка / diagnostic"} if branch == "error" else {})
    assert nodes[0]["data-i18n-presentation"]["en"][0] == translate(key, "en", **params)
    for locale in ("ru", "en", "ru"):
        assert _post_text(application.app, nodes, locale)["curves-status"]["children"] == (
            nodes[0]["data-i18n-presentation"][locale][0]
        )
    _run_js("""
const payload = structuredClone(input.response);
propsById.set("ui-language", {value: "en"});
prepareResponse({}, payload);
index(payload["observed-curves-section"].children);
assert.equal(propsById.get("curves-status").children, input.en);
propsById.set("observed-curves-section", payload["observed-curves-section"]);
const getLayout = window.dash_component_api.getLayout;
window.dash_component_api.getLayout = id => {
    assert.notEqual(id, "observed-curves-graph", "Dash getLayout requires a mounted ID");
    return getLayout(id);
};
window.dash_clientside = {set_props() { assert.fail("Graph absent"); }};
window.mtvisLocalization.updateObservedCurves();
""", response=response, en=nodes[0]["data-i18n-presentation"]["en"][0])


def test_persisted_en_covers_all_tab_control_props(application):
    client = application.app.server.test_client()
    _run_js("""
prepareLayout(input.layout);
index(input.layout);
for (const [id, labels] of Object.entries(input.expected)) {
    for (const [prop, value] of Object.entries(labels)) assert.deepEqual(propsById.get(id)[prop], value, id);
}
assert.equal(propsById.get("observed-curves-view-mode").value, "grid");
assert.equal(propsById.get("observed-curves-page").value, 1);
assert.equal(propsById.get("observed-curves-png-scale").value, "3");
""", layout=client.get("/_dash-layout").get_json(), saved='["en","ru"]',
        expected={cid: props for cid, props in _expected_payload("en").items()
                  if cid.startswith("observed-curves-") or cid == "tab-curves-label"})


def test_latest_locale_and_station_rename_patch_preserve_real_curve_props(application, datasets, monkeypatch):
    observed, modelled, names = datasets
    monkeypatch.setattr(application.runtime, "obs_data", observed)
    monkeypatch.setattr(application.runtime, "model_data", modelled)
    monkeypatch.setattr(application.runtime, "station_names", names)
    response = _curves(application)
    section = response["observed-curves-section"]["children"]
    graph = section["props"]["children"][1]["props"]
    assert graph["figure"]["layout"]["uirevision"]
    assert graph["config"]["toImageButtonOptions"]["filename"] == "mt_observed_section"
    assert graph["config"]["toImageButtonOptions"]["scale"] == 6
    renamed = replace(names, labels={names.key(observed.stations[1]): "Моё CSV имя"})
    monkeypatch.setattr(application.runtime, "station_names", renamed)
    patch = _curves(application, values={("observed-curves-section", "children"): section},
                    event="station-labels-version.data")
    assert list(patch) == ["observed-curves-section"]
    station_patch = patch["observed-curves-section"]["children"]
    assert station_patch == station_label_patch(section, renamed).to_plotly_json()
    notes = _bound_nodes(section)
    text_en = _post_text(application.app, notes, "en")
    assert text_en["curves-header-title"]["children"] == "Stations 2-2 of 2 · page 2/2"
    assert {item["title"] for key, item in text_en.items() if key.startswith("curves-source-")} == {
        "Observed data", "Modelled data",
    }

    def forbidden(*args, **kwargs):
        pytest.fail("Locale switching reached loading or scientific code")

    monkeypatch.setattr(plotting, "create_obs_curves_sections_plotly", forbidden)
    monkeypatch.setattr(application.runtime, "decode_uploaded_text", forbidden)
    dependencies = application.app.server.test_client().get("/_dash-dependencies").get_json()
    assert len({item["output"] for item in dependencies}) == len(dependencies)
    assert not any("observed-curves-graph" in item["output"] for item in dependencies)
    ui_language = {"id": "ui-language", "property": "value"}
    assert all(ui_language not in item["inputs"] for item in dependencies
               if any(f"observed-curves-{stem}" in item["output"]
                      for stem in ("section.children", "page.max", "station-select.data")))
    assert any(item.get("no_output") and item.get("clientside_function") and item["inputs"] == [ui_language]
               for item in dependencies)

    _run_js("""
function apply(value, patch) {
    assert.equal(patch.__dash_patch_update, "__dash_patch_update");
    for (const {operation, location, params} of patch.operations) {
        assert.equal(operation, "Assign");
        const parent = location.slice(0, -1).reduce((obj, key) => obj[key], value);
        parent[location.at(-1)] = params.value;
    }
}
const language = {value: "en"};
propsById.set("ui-language", language);
const next = structuredClone(input.response);
prepareResponse({}, next);
const section = next["observed-curves-section"].children;
index(section);
propsById.set("observed-curves-section", next["observed-curves-section"]);
const graph = propsById.get("observed-curves-graph");
assert.equal(graph.config.locale, "en-US");
assert.equal(propsById.get("curves-header-title").children, "Stations 2-2 of 2 · page 2/2");
assert.ok(graph.figure.data.some(trace => trace.name?.includes("<sup>calc</sup>")));
const allowed = new Set(graph.figure.layout.meta.slice_text_bindings.map(b => JSON.stringify(b.path)));
const curve = graph.figure.data.find(trace => trace.error_y);
curve.visible = "legendonly";
graph.figure.layout.xaxis.range = [0.2, 0.8];
graph.figure.layout.xaxis.autorange = false;
const baseline = structuredClone(graph);
window.dash_clientside = {set_props(id, props) {
    assert.equal(id, "observed-curves-graph");
    for (const [key, patch] of Object.entries(props)) {
        for (const operation of patch.operations) {
            if (key === "figure") assert.ok(allowed.has(JSON.stringify(operation.location)));
            else assert.deepEqual(operation.location, ["locale"]);
        }
        apply(graph[key], patch);
    }
}};
const localize = window.mtvisLocalization.updateObservedCurves;
language.value = "ru";
localize("ru");
assert.equal(graph.config.locale, "ru");
assert.equal(graph.config.locales.ru.dictionary.Zoom, input.zoom);
apply(section, input.stationPatch);
apply(baseline, {__dash_patch_update: "__dash_patch_update", operations:
    input.stationPatch.operations.map(op => ({...op, location: op.location.slice(4)}))});
language.value = "en";
localize("en");
assert.deepEqual(graph, baseline);
assert.equal(graph.figure.layout.annotations[0].text, input.renamed);
language.value = "ru";
localize();
const russian = structuredClone(graph);
language.value = "en";
localize();
language.value = "ru";
localize();
assert.deepEqual(graph, russian);
// The request was produced in RU. The current selection wins on each arrival.
for (const locale of ["ru", "en", "ru"]) {
    language.value = locale;
    const late = structuredClone(input.response);
    prepareResponse({}, late);
    index(late["observed-curves-section"].children);
    assert.equal(propsById.get("curves-header-title").children, input.titles[locale]);
}
""", response=response, stationPatch=station_patch, renamed="Моё CSV имя", zoom="Масштабирование",
        titles={"ru": "Станции 2-2 из 2 · страница 2/2", "en": "Stations 2-2 of 2 · page 2/2"})


def test_station_option_fallback_and_user_labels_switch_without_touching_values(application, datasets, monkeypatch):
    observed, _, names = datasets
    observed.stations[0].name = ""
    monkeypatch.setattr(application.runtime, "obs_data", observed)
    monkeypatch.setattr(application.runtime, "station_names", names)
    response = _call(application, "observed-curves-station-select.data", {}, "loaded-data-version.data")
    _run_js("""
const language = {value: "en"};
propsById.set("ui-language", language);
prepareResponse({}, input.response);
for (const [id, props] of Object.entries(input.response)) propsById.set(id, props);
const select = propsById.get("observed-curves-station-select");
const multi = propsById.get("observed-curves-station-multiselect");
window.dash_clientside = {set_props(id, props) {
    assert.deepEqual(Object.keys(props), ["data"]);
    const [op] = props.data.operations;
    assert.deepEqual(op.location, [0, "label"]);
    propsById.get(id).data[0].label = op.params.value;
}};
for (const [locale, label] of [["en", "Site 1"], ["ru", input.fallback], ["en", "Site 1"]]) {
    language.value = locale;
    window.mtvisLocalization.updateObservedCurves();
    assert.deepEqual(select.data, [{value: "0", label}, {value: "1", label: input.literal}]);
    assert.deepEqual(multi.data, select.data);
    assert.equal(select.value, "0");
    assert.deepEqual(multi.value, ["0", "1"]);
}
""", response=response, fallback="Пикет 1", literal=observed.stations[1].name)


def test_synthetic_title_and_compare_default_selection_are_bound(datasets):
    observed, _, _ = datasets
    observed.stations[0].name = ""
    single = plotting.create_obs_curves_sections_plotly(observed, selected_station=None)
    compare = plotting.create_obs_curves_sections_plotly(observed, view_mode="compare", selected_stations=[])
    for figure, expected in [(single, "Site 1"), (compare, "Selected stations: 2 · page 1/1")]:
        localize_slice_figure(figure, "en")
        assert figure.layout.meta["observed_curves_title"] == expected
