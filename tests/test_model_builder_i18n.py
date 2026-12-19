import base64
import copy
from types import SimpleNamespace

import numpy as np
import pytest

from mtvis.app import app, runtime
from mtvis.layout.main_layout import BUILDER_GRAPH_IDS
from test_main_layout import _find_component_by_id
from test_nrms_i18n import _clientside_callback
from test_startup_localization import _run_js
from test_visualization_dynamic_i18n import _bound_nodes, _post_text, _raw
from test_visualization_loading import _LoadApp


def _call(marker, trigger, values=None):
    key, spec = next(
        (key, spec) for key, spec in app.callback_map.items() if marker in key
        and any(f"{dep['id']}.{dep['property']}" == trigger for dep in spec["inputs"])
    )
    defaults = {
        (dep["id"], dep["property"]): _raw(getattr(
            _find_component_by_id(app.layout, dep["id"]), dep["property"], None,
        ))
        for dep in spec["inputs"] + spec["state"]
    }
    response = _LoadApp.call(SimpleNamespace(app=app), key, {**defaults, **(values or {})}, trigger)
    assert response.status_code == 200, response.get_data(as_text=True)
    return response.get_json()["response"]


def _upload(text):
    return "data:text/plain;base64," + base64.b64encode(text.encode()).decode()


def _edi(name, lat, lon):
    return _upload(
        f'>HEAD\nDATAID="{name}"\nLAT={lat}\nLONG={lon}\nELEV=0\n'
        ">FREQ // 2\n10 1\n>ZXYR // 2\n4 4\n>ZXYI // 2\n2 2\n"
        ">ZYXR // 2\n-4 -4\n>ZYXI // 2\n-2 -2\n>END\n"
    )


def _props(response):
    return {(cid, prop): value for cid, props in response.items() for prop, value in props.items()}


def test_persisted_en_and_static_labels_keep_model_builder_values():
    client = app.server.test_client()
    deps = client.get("/_dash-dependencies").get_json()
    assert len({spec["output"] for spec in deps}) == len(deps)
    for spec in deps:
        if any(f"{cid}.figure" in spec["output"] for cid in BUILDER_GRAPH_IDS):
            assert {"id": "ui-language", "property": "value"} not in spec["inputs"] + spec["state"]
    labels = {
        lang: _call("tab-model-building-label.children", "ui-language.value", {("ui-language", "value"): lang})
        for lang in ("ru", "en")
    }
    _run_js("""
index(input.layout);
const persistedState = Object.fromEntries([
    ["regular-period-min", ["value", 0.125]],
    ["dhexa-period-max", ["value", 60]],
    ["regular-depth-factor", ["value", "5"]],
    ["dhexa-depth-factor", ["value", "6"]],
    ["dhexa-impedance-mode", ["value", "off_diagonal"]],
    ["regular-include-tipper", ["checked", true]],
    ["regular-use-error-ceil", ["checked", true]],
    ["dhexa-zxy-error-floor-value", ["value", 0.01]],
    ["dhexa-origin-easting", ["value", 625000]],
    ["dhexa-topography-decimation", ["value", 3]],
    ["regular-component-error-section", ["open", true]],
    ["edi-station-label-mode", ["value", "from_sitenames"]],
    ["mesh-strategy-tabs", ["value", "dhexa"]],
]);
for (const [id, [prop, value]] of Object.entries(persistedState)) propsById.get(id)[prop] = value;
const choices = ["edi-basemap-style", "edi-station-label-mode", "ws-rho-mode-select",
    "regular-impedance-mode", "dhexa-impedance-mode"];
const values = id => propsById.get(id).data.map(option => option.value);
const before = choices.map(values);
prepareLayout(input.layout);
const buttons = ["edi-upload", "model-building-dat-upload", "topography-upload"];
assert.deepEqual(buttons.map(id => propsById.get(id).children.props.children),
    ["Import .edi files", "Import ModEM .dat", "Upload topography file"]);
assert.equal(propsById.get("builder-topography-path-help").label, "Use for large files");
assert.equal(propsById.get("regular-period-min").label, "Minimum period, s");
for (const branch of ["regular", "dhexa"]) {
    assert.equal(propsById.get(`${branch}-depth-factor`).label, "Target depth (in skin depths)");
    assert.equal(input.labels.ru[`${branch}-depth-factor`].label, "Целевая глубина (в толщинах скин-слоя)");
}
assert.equal(propsById.get("dhexa-zxy-error-floor-value").placeholder, "Global");
const labelledBy = propsById.get("dhexa-zxy-error-floor-value")["aria-labelledby"].split(" ");
assert.deepEqual(labelledBy.map(id => propsById.get(id).children), ["ZXY", "Floor"]);
assert.equal(propsById.get("model-building-graph").figure.layout.annotations[0].text,
    "Upload .edi files to show station locations");
for (const id of input.graphs) assert.equal(propsById.get(id).config.locale, "en-US");
for (const lang of ["ru", "en", "ru"]) {
    for (const [id, labels] of Object.entries(input.labels[lang])) Object.assign(propsById.get(id), labels);
    for (const [id, [prop, value]] of Object.entries(persistedState)) {
        assert.equal(propsById.get(id)[prop], value, id);
    }
    assert.deepEqual(choices.map(values), before);
}
""", layout=client.get("/_dash-layout").get_json(), saved='["en","ru"]',
        labels=labels, graphs=BUILDER_GRAPH_IDS)


def test_shared_import_relief_and_plots_replay_both_branches(monkeypatch):
    read_edi = runtime.io_parsers.read_edi_content

    def read_with_one_failure(content, source_name):
        if source_name == "Пропуск.edi":
            raise ValueError("literal parser diagnostic")
        return read_edi(content, source_name)

    with monkeypatch.context() as patch:
        patch.setattr(runtime.io_parsers, "read_edi_content", read_with_one_failure)
        imported = _call("edi-import-status.children", "edi-upload.contents", {
            ("edi-upload", "contents"): [
                _edi("Пикет_A", 51.00, 5.96), _edi("B", 51.05, 6.05), _upload(">END"),
            ],
            ("edi-upload", "filename"): ["данные_A.edi", "B.edi", "Пропуск.edi"],
        })
    stations = imported["edi-stations-store"]["data"]
    assert {station["name"] for station in stations} == {"Пикет_A", "B"}
    assert imported["model-building-meta-store"]["data"]["period_count"] == 4
    regular_period = imported["regular-period-min"]["value"]
    assert regular_period == imported["dhexa-period-min"]["value"]
    assert regular_period == 0.1
    payload = _props(imported)
    topo = _call("source-topography-store.data", "topography-upload.contents", {
        **payload,
        ("topography-upload", "contents"): _upload(
            "5.9 50.9 0\n6.0 50.9 100\n6.1 50.9 0\n"
            "5.9 51.0 20\n6.1 51.0 80\n5.9 51.1 -10\n6.0 51.1 200\n6.1 51.1 20"
        ),
        ("topography-upload", "filename"): "рельеф.xyz",
    })
    payload.update(_props(topo))
    payload.update(_props(_call("topography-grid-store.data", "source-topography-store.data", payload)))
    payload.update(_props(_call("ws-preview-model-store.data", "edi-stations-store.data", payload)))
    payload.update(_props(_call("dhexa-recommendations-store.data", "edi-stations-store.data", payload)))
    payload.update(_props(_call("dhexa-plan-store.data", "dhexa-recommendations-store.data", payload)))
    payload.update(_props(_call("dhexa-active-plan-store.data", "dhexa-plan-store.data", payload)))
    rho = _call("ws-apparent-rho-graph.figure", "edi-stations-store.data", payload)
    assert rho["regular-initial-resistivity"] == rho["dhexa-initial-resistivity"]
    assert rho["regular-initial-resistivity"]["value"] > 0
    assert all(value > 0 for value in rho["ws-apparent-rho-graph"]["figure"]["data"][0]["y"])

    responses = []
    for branch in ("regular", "dhexa"):
        values = {**payload, ("mesh-strategy-tabs", "value"): branch}
        responses.append({
            **_call("model-building-graph.figure@", "mesh-strategy-tabs.value", values),
            **_call("ws-slice-xy-title.children", "mesh-strategy-tabs.value", values),
            **_call("dhexa-preview-label.children", "mesh-strategy-tabs.value", values),
            **rho,
        })
    for response in responses:
        assert set(BUILDER_GRAPH_IDS) <= response.keys()
        assert max(trace.get("marker", {}).get("cmax", -np.inf)
                   for trace in response["model-building-graph"]["figure"]["data"]) > 0
        assert "uirevision" in response["ws-slice-xz-graph"]["figure"]["layout"]
    assert "Planned D-Hexa" in str(responses[1]["ws-slice-xy-title"])

    nodes = _bound_nodes([imported["edi-import-status"]["children"],
                          topo["topography-import-status"]["children"],
                          topo["dhexa-topography-status"]["children"]])
    assert len(nodes) == len({node["id"]["target"] for node in nodes})
    before = copy.deepcopy(payload)

    def forbidden(*args, **kwargs):
        pytest.fail("Language switch tried to decode, reproject, or process data")

    from mtvis import io_parsers
    from mtvis.callbacks import model_building_callbacks
    monkeypatch.setattr(runtime, "decode_uploaded_text", forbidden)
    monkeypatch.setattr(io_parsers, "read_topography_xyz_content", forbidden)
    monkeypatch.setattr(model_building_callbacks, "_effective_topography", forbidden)
    for lang in ("ru", "en", "ru"):
        outputs = _post_text(app, nodes, lang)
        assert {node["id"]["target"]: node["data-i18n-presentation"][lang][0] for node in nodes} == {
            target: props["children"] for target, props in outputs.items()
        }
    assert payload == before

    spec = next(spec for spec in app.server.test_client().get("/_dash-dependencies").get_json()
                if spec.get("clientside_function") and spec["inputs"] == [{"id": "ui-language", "property": "value"}])
    _run_js(r"""
const language = {value: "en"};
propsById.set("ui-language", language);
window.dash_clientside = {};
const [script, namespace, name] = input.callback;
eval(script);
const toggle = window.dash_clientside[namespace][name];
function applyPatch(target, operations) {
    for (const {operation, location, params} of operations) {
        assert.equal(operation, "Assign");
        const parent = location.slice(0, -1).reduce((obj, key) => (obj[key] ??= {}), target);
        parent[location.at(-1)] = params.value;
    }
}
for (const response of input.responses) {
    language.value = "en";
    const arriving = structuredClone(response);
    prepareResponse({}, arriving);
    for (const [id, props] of Object.entries(arriving)) index(props.children);
    assert.match(propsById.get("builder-projection-warning").children, /multiple UTM zones/);
    assert.match(propsById.get("builder-import-skipped").children, /Skipped: Пропуск\.edi: literal parser diagnostic/);
    assert.match(propsById.get("builder-relief-loaded").children, /рельеф\.xyz.*Missing elevations filled: 1/);
    assert.match(propsById.get("dhexa-relief-loaded").children, /рельеф\.xyz.*Missing elevations filled: 1/);
    assert.match(propsById.get("ws-slice-xy-title").children, /East–North/);
    for (const id of input.graphs) {
        const figure = arriving[id].figure;
        figure.data[0].visible = "legendonly";
        if (figure.layout.xaxis) figure.layout.xaxis.range = [0.2, 0.7];
        if (figure.layout.map) {
            figure.layout.map.center = {lat: 51, lon: 6};
            figure.layout.map.zoom = 3;
        }
        propsById.set(id, {id, figure, config: {locale: "en-US"}});
    }
    const snapshot = Object.fromEntries(input.graphs.map(id => [id, structuredClone(propsById.get(id))]));
    window.dash_clientside.set_props = (id, patch) => {
        assert.ok(input.graphs.includes(id), id);
        const target = propsById.get(id);
        for (const [prop, value] of Object.entries(patch)) {
            assert.deepEqual(value.operations.map(op => op.location).filter(path => !(
                prop === "config" ? path.length === 1 && path[0] === "locale" :
                    target.figure.layout.meta.slice_text_bindings.some(binding => String(binding.path) === String(path))
            )), []);
            applyPatch(target[prop], value.operations);
        }
    };
    let ruSnapshot;
    for (const lang of ["ru", "en", "ru"]) {
        language.value = lang;
        toggle();
        const map = propsById.get("model-building-graph").figure;
        assert.ok(map.data.some(trace => trace.name === (lang === "en" ? "MT stations" : "MT станции")));
        assert.ok(map.data.some(trace => trace.customdata?.some?.(row => row[0] === "Пикет_A")));
        const xz = propsById.get("ws-slice-xz-graph").figure;
        assert.equal(xz.layout.yaxis.title.text, lang === "en" ? "Depth, km" : "Глубина, км");
        const current = Object.fromEntries(input.graphs.map(id => [id, structuredClone(propsById.get(id))]));
        if (lang === "en") assert.deepEqual(current, snapshot);
        else if (ruSnapshot) assert.deepEqual(current, ruSnapshot);
        else ruSnapshot = current;
    }
    assert.deepEqual(arriving["dhexa-initial-resistivity"], response["dhexa-initial-resistivity"]);
}
""", responses=[{**imported, **topo, **item} for item in responses], graphs=BUILDER_GRAPH_IDS,
        callback=_clientside_callback(app, spec))


def test_common_empty_and_error_messages_present_at_insertion():
    bad_import = _call("edi-import-status.children", "edi-upload.contents", {
        ("edi-upload", "contents"): ["invalid"], ("edi-upload", "filename"): ["ошибка.edi"],
    })
    bad_relief = _call("source-topography-store.data", "topography-path-btn.n_clicks", {
        ("topography-big-file-checkbox", "checked"): True, ("topography-path", "value"): "",
    })
    errors = {
        **bad_import, **bad_relief,
        **_call("regular-period-total.children", "regular-period-max.value", {("regular-period-max", "value"): 0}),
        **_call("dhexa-period-total.children", "dhexa-period-max.value", {("dhexa-period-max", "value"): 0}),
    }
    _run_js(r"""
propsById.set("ui-language", {value: "en"});
prepareResponse({}, input.errors);
for (const props of Object.values(input.errors)) index(props.children);
assert.match(propsById.get("builder-import-error").children, /ошибка\.edi: invalid upload payload/);
assert.match(propsById.get("builder-relief-error").children, /No topography file path was specified/);
assert.match(propsById.get("dhexa-relief-error").children, /No topography file path was specified/);
assert.equal(propsById.get("regular-period-total-error").children, "error");
assert.equal(propsById.get("dhexa-period-total-error").children, "error");
assert.equal(input.errors["model-building-graph"].figure.layout.annotations[0].text, "Import failed");
assert.deepEqual(input.errors["edi-stations-store"].data, []);
""", errors=errors)


def test_modem_dat_without_lat_lon_keeps_local_coordinates_and_header_sign():
    response = _call("edi-import-status.children", "model-building-dat-upload.contents", {
        ("model-building-dat-upload", "filename"): "Наблюдения.dat",
        ("model-building-dat-upload", "contents"): _upload(
            "> Full_Impedance\n> exp(-i\\omega t)\n> [mV/km]/[nT]\n> 0 0 0\n> 1 1\n> 0\n> 0\n"
            "1.0 ST01 0 0 100 200 0 ZXY 1.0 0.0 0.1"
        ),
    })
    metadata = response["model-building-meta-store"]["data"]
    assert metadata["source_coordinate_frame"]["kind"] == "local"
    assert metadata["wave_sign_impedance"] == "-"
    for branch in ("regular", "dhexa"):
        assert response[f"{branch}-origin-easting"]["value"] == 0
        assert response[f"{branch}-origin-northing"]["value"] == 0
    before = copy.deepcopy(response["edi-stations-store"]["data"])
    nodes = _bound_nodes(response["edi-import-status"]["children"])
    translated = _post_text(app, nodes, "en")
    assert translated["builder-data-source"]["children"] == "Source: ModEM .dat"
    assert translated["builder-data-east"]["children"] == "East: 200.0 .. 200.0 m"
    assert translated["builder-data-north"]["children"] == "North: 100.0 .. 100.0 m"
    assert "Z exp(-iωt)" in translated["builder-source-tf-convention"]["children"]
    _run_js(r"""
propsById.set("ui-language", {value: "en"});
prepareResponse({}, input.response);
assert.match(input.response["model-building-graph"].figure.layout.annotations[0].text,
    /local east\/north coordinates/);
assert.deepEqual(input.response["edi-stations-store"].data, input.before);
""", response=response, before=before)
