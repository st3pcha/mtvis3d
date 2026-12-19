import base64
import copy
import hashlib
import io
import subprocess
from types import SimpleNamespace
import zipfile

import pytest

from mtvis.app import app
from mtvis.callbacks import model_building_callbacks as builder
from mtvis.dhexa_planner import evaluate_dhexa_plan
from test_branch_data_ownership import _named, _prepare_values, _recommend_and_plan
from test_dhexa_export_freshness import _relief_setup, environment
from test_model_builder_i18n import _call, _props
from test_nrms_i18n import _clientside_callback
from test_startup_localization import _run_js
from test_visualization_dynamic_i18n import _bound_nodes, _post_text


_REAL_SUBPROCESS_RUN = subprocess.run

# SHA-256 from the same serializers and deterministic subprocess fixture on 4eb8fd8.
# Only meshgen.inp was recaptured for the skin-depth recommendations (X/Y/Z and CUBOIDS).
_COMMON_FILES = {
    "control.dat": "4fecf5fa7824afa72b709c6866b82907e415d1a8dba832fd96b22bfff87af970",
    "makeDHexaMesh.log": "a7df3e1a056608e7aef44641848bd8b8dd3db8ad8ea950ef17865a4eec81f09a",
    **dict.fromkeys(
        ("mesh.dat", "resistivity_block_iter0.dat", "MeshData.vtk"),
        "57b662d76b2899d5685d6f4b893dd799acb831de113bda4a0bfd5b61ce0f7374",
    ),
}
_BASELINE = {
    False: {
        "meshgen.inp": "99050382115588df7e573f675f35896c2008a3f6561950d43c096ded61e8cdab",
        "obs_site.dat": "52f96c26a39ed25108a6db43d6e11c6051eba8a498a5baab1891adfa7ac7c262",
        "observe.dat": "5bf051d217df89ac6f7a9f00b234ceb90b73279131921fabc38865182777ce5f",
        "stations.csv": "7dbe413bcd31db5c4dba0ad9a9d9e4bc2e2257b58c55f416eb38cbab0492b62d",
    },
    True: {
        "meshgen.inp": "b4ac3e0a97cea326602697e3c27af659666ab85ed7dc5191d2d9d52e41cde5fe",
        "obs_site.dat": "0ab3d5afced672b5d59b393f307327a807e663379b10a4afb5b9afab166de456",
        "observe.dat": "76b19f6192ef264c253cfb76f598f419cab966223a27e1813572072f1e0bb743",
        "stations.csv": "94f4d3f06e928ac1f45cc01f0c0cdd0148bb90a9642ce4fcd560c83be82af523",
        "topo.xyz": "ff3e5feaaa9b1121cf658752ee182561e181a34ca3fb9432a2fa40bfbb7275e8",
        "depth.vtk": "6b7a81b44ac925e7ccde27144caeb90f2e8986b019057e12c6fcda75884ad2fe",
    },
}


def _dashboard_values(name, values):
    callback = _named(name)
    return {
        (dep["id"], dep["property"]): values.get((dep["id"], dep["property"]), values.get(dep["id"]))
        for dep in callback["inputs"] + callback["state"]
    }


def _generation(values):
    return _call(
        "dhexa-package-download.data", "dhexa-generate-button.n_clicks",
        _dashboard_values("generate_dhexa_femtic_mesh_callback", values),
    )


@pytest.mark.parametrize("with_relief", [False, True])
def test_dhexa_package_baseline(environment, monkeypatch, with_relief):
    values, _, calls = environment
    if with_relief:
        values = _relief_setup(monkeypatch, geographic=True)
        automatic = values["dhexa-active-plan-store"]
        cuboids = {**automatic["cuboids"], "rotation_deg": 15.0}
        values["dhexa-active-plan-store"] = evaluate_dhexa_plan(automatic, cuboids)
    else:
        values["obs-site-enabled"] = False
    expected = {**_COMMON_FILES, **_BASELINE[with_relief]}
    results = []
    initial_metrics = None
    initial_files = None
    for locale in ("ru", "en"):
        _call("tab-model-building-label.children", "ui-language.value", {("ui-language", "value"): locale})
        response = _generation(values)
        metrics = response["dhexa-generated-metrics-store"]["data"]
        download = response["dhexa-package-download"]["data"]
        assert download["filename"] == "femtic_model.zip"
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(download["content"]))) as archive:
            files = {name: archive.read(name) for name in archive.namelist()}
        assert {name: hashlib.sha256(content).hexdigest() for name, content in files.items()} == expected
        assert files["makeDHexaMesh.log"] == b"mock geometry\n"
        assert metrics["actual_final_elements"] == 1
        assert metrics["geometry_reused"] is (locale == "en")
        if initial_metrics is None:
            initial_metrics = metrics
            initial_files = files
        assert files == initial_files
        assert builder._dhexa_freshness(initial_metrics, metrics) == (True, True)
        values["dhexa-generated-metrics-store"] = metrics
        freshness = _call("dhexa-actual-metrics.children", "dhexa-generated-metrics-store.data",
                          _dashboard_values("update_dhexa_actual_metrics", values))
        results.append({**response, **freshness})
        assert len(calls) == 1

    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "run", _REAL_SUBPROCESS_RUN)
        _run_js(r"""
const language = {value: "ru"};
propsById.set("ui-language", language);
for (const [i, response] of input.results.entries()) {
    const snapshot = structuredClone(response);
    for (const locale of ["ru", "en", "ru"]) {
        language.value = locale;
        const arriving = structuredClone(response);
        prepareResponse({}, arriving);
        for (const props of Object.values(arriving)) index(props.children);
        assert.equal(propsById.get("dhexa-actual-result").children.startsWith(
            locale === "en" ? "Geometry: current; FEMTIC package: current." :
                "Геометрия: актуальна. Пакет FEMTIC: актуален."), true);
        const summary = [...propsById.entries()].filter(([id]) => id.startsWith("dhexa-femtic-export-"))
            .map(([, props]) => props.children).join("\n");
        assert.match(summary, locale === "en" ? /D-Hexa package ready/ : /Пакет D-Hexa готов/);
        assert.match(summary, /FEMTIC.*exp\(-iωt\)/);
        assert.match(summary, input.relief ? /IDW N=3/ : /TOPO/);
        if (input.relief) assert.match(summary, locale === "en" ? /IDW coverage depends/ : /Покрытие IDW зависит/);
        if (i === 1 && locale === "en") assert.match(summary, /geometry reused/);
        for (const id of ["dhexa-generated-metrics-store", "dhexa-package-download"]) {
            assert.deepEqual(arriving[id], snapshot[id]);
        }
    }
}
""", results=results, relief=with_relief)


def test_dhexa_editor_labels_persist_without_writing_values():
    store = "dhexa-vertical-blocks-store"
    initial = {(store, "data"): [{"count": 10, "factor": 1.1}]}
    added = _call(f"{store}.data", "dhexa-vertical-blocks-add.n_clicks", initial)[store]["data"]
    edited = [{**added[0], "factor": 1.125}, added[1]]
    removed = _call(f"{store}.data", "dhexa-vertical-blocks-remove.n_clicks",
                    {(store, "data"): edited})[store]["data"]
    assert len(added) == 2 and len(removed) == 1
    rows = [_call("dhexa-vertical-blocks-container.children", f"{store}.data", {(store, "data"): data})
            for data in (edited, removed)]
    labels = {
        locale: _call("tab-model-building-label.children", "ui-language.value", {("ui-language", "value"): locale})
        for locale in ("ru", "en")
    }
    _run_js(r"""
prepareLayout(input.layout);
index(input.layout);
assert.equal(propsById.get("dhexa-vertical-title").children, "Vertical discretization");
assert.equal(propsById.get("dhexa-block-z-0-title").children, "Block 1");
assert.match(propsById.get("dhexa-actual-result").children, /no generated result/);
assert.match(propsById.get("dhexa-plan-input").children, /Import observations/);
assert.match(propsById.get("dhexa-obs-disabled").children, /disabled .*obs_site\.dat/);
assert.deepEqual(propsById.get("dhexa-mode").data, [
    {label:"Automatic from recommendations", value:"automatic"}, {label:"Manual", value:"manual"},
]);
assert.deepEqual(propsById.get("obs-site-mode").data.map(option => option.value), ["automatic", "custom"]);
const state = [
    ["mesh-strategy-tabs", "value", "dhexa"],
    ["dhexa-mode", "value", "manual"],
    ["obs-site-mode", "value", "custom"],
    ["dhexa-center-z", "value", 12],
    ["dhexa-topography-search-radius", "value", 0.125],
    ["dhexa-manual-cuboids-table", "data", [{a_km: 2, b_km: 3, c_km: 4, lh_km: 0.5}]],
    ["obs-site-custom-table", "data", [{length_km: 1.125, lh_km: 0.2, oblateness: 0.75}]],
    ["dhexa-manual-cuboids-table", "active_cell", {row: 0, column: 0, column_id: "a_km"}],
    ["obs-site-custom-table", "selected_cells", [{row: 0, column: 0, column_id: "length_km"}]],
    ["ws-vertical-first", "value", 64],
];
for (const [id, prop, value] of state) propsById.get(id)[prop] = value;
const snapshot = structuredClone(state);
const language = propsById.get("ui-language");
for (const locale of ["ru", "en", "ru"]) {
    language.value = locale;
    for (const [id, labels] of Object.entries(input.labels[locale])) Object.assign(propsById.get(id), labels);
    for (const [id, prop, value] of snapshot) assert.deepEqual(propsById.get(id)[prop], value, id);
    for (const table of ["dhexa-manual-cuboids-table", "obs-site-custom-table"]) {
        const props = propsById.get(table);
        assert.ok(props.editable && props.row_deletable);
        assert.equal(props.columns[1].type, "numeric");
    }
    assert.equal(propsById.get("dhexa-manual-cuboids-table").columns[3].name,
        locale === "en" ? "Upper-limit edge lh, km" : "Предельное ребро lh, км");
    for (const [i, original] of input.rows.entries()) {
        const response = structuredClone(original);
        prepareResponse({}, response);
        const rows = response["dhexa-vertical-blocks-container"].children;
        assert.equal(rows.length, input.values[i].length);
        for (const [j, row] of rows.entries()) {
            const [title, count, factor] = row.props.children.map(col => col.props.children.props);
            assert.equal(title.children.props.children, (locale === "en" ? "Block " : "Блок ") + (j + 1));
            assert.equal(count.label.props.children, locale === "en" ? "Cells" : "Ячеек");
            assert.deepEqual(count.id, {axis:"z", index:j, type:"dhexa-pad-block-count"});
            assert.equal(count.value, input.values[i][j].count);
            assert.equal(factor.value, input.values[i][j].factor);
        }
    }
}
""", layout=app.server.test_client().get("/_dash-layout").get_json(), saved='["en","ru"]',
        labels=labels, rows=rows, values=[edited, removed])


def test_dhexa_planning_editors_publish_localized_results_without_recomputation(monkeypatch):
    values = _prepare_values()
    _recommend_and_plan(values)
    plan_values = _dashboard_values("update_dhexa_plan", values)
    planned = _call("dhexa-plan-store.data", "dhexa-vertical-first.value", plan_values)
    automatic = planned["dhexa-plan-store"]["data"]
    automatic_reply = _call("dhexa-plan-summary.children", "dhexa-plan-store.data", _props(planned))
    empty_reply = _call("dhexa-plan-store.data", "dhexa-recommendations-store.data")
    invalid = _call("dhexa-plan-store.data", "dhexa-vertical-first.value",
                    {**plan_values, ("dhexa-vertical-first", "value"): 0})

    manual = {**_props(planned), ("dhexa-mode", "value"): "manual"}
    copied = _call("dhexa-manual-cuboids-table.data", "dhexa-copy-auto.n_clicks", manual)
    manual.update(_props(copied))
    added = _call("dhexa-manual-cuboids-table.data", "dhexa-add-level.n_clicks", manual)
    cuboids = added["dhexa-manual-cuboids-table"]["data"]
    assert len(cuboids) == len(automatic["cuboids"]["items"]) + 1
    cuboids = cuboids[:-1]  # DataTable sends the remaining rows after deletion.
    cuboids[0]["a_km"] *= 0.9
    manual[("dhexa-manual-cuboids-table", "data")] = cuboids
    manual_reply = _call("dhexa-plan-summary.children", "dhexa-manual-cuboids-table.data", manual)
    manual_plan = manual_reply["dhexa-active-plan-store"]["data"]
    assert [row["a_km"] for row in manual_plan["cuboids"]["items"]] == [row["a_km"] for row in cuboids]
    invalid_cuboids = _call("dhexa-plan-summary.children", "dhexa-manual-cuboids-table.data",
                            {**manual, ("dhexa-manual-cuboids-table", "data"): []})
    assert invalid_cuboids["dhexa-active-plan-store"]["data"] is None

    obs = {**_props(manual_reply), ("edi-stations-store", "data"): values["edi-stations-store"],
           ("obs-site-enabled", "checked"): True}
    automatic_obs = _call("obs-site-auto-template-store.data", "dhexa-active-plan-store.data", obs)
    obs.update(_props(automatic_obs))
    automatic_obs_reply = _call("obs-site-summary.children", "obs-site-auto-template-store.data", obs)
    obs[("obs-site-mode", "value")] = "custom"
    custom = _call("obs-site-custom-table.data", "obs-site-copy-auto.n_clicks", obs)
    obs.update(_props(custom))
    added = _call("obs-site-custom-table.data", "obs-site-add-level.n_clicks", obs)
    rows = added["obs-site-custom-table"]["data"]
    assert len(rows) == len(custom["obs-site-custom-table"]["data"]) + 1
    rows = rows[:-1]
    rows[0]["oblateness"] = 0.25
    obs[("obs-site-custom-table", "data")] = rows
    custom_reply = _call("obs-site-summary.children", "obs-site-custom-table.data", obs)
    assert custom_reply["obs-site-active-template-store"]["data"]["items"][0]["oblateness"] == 0.25
    invalid_obs = _call("obs-site-summary.children", "obs-site-custom-table.data",
                        {**obs, ("obs-site-custom-table", "data"): [{**rows[0], "oblateness": 1.0}]})
    assert invalid_obs["obs-site-active-template-store"]["data"] is None
    disabled = _call("obs-site-summary.children", "obs-site-enabled.checked")
    assert disabled["obs-site-active-template-store"]["data"] is None
    zero_level = copy.deepcopy(manual_plan)
    zero_level["cuboids"]["items"][0]["subdivision_level"] = 0
    automatic_error = _call("obs-site-auto-template-store.data", "dhexa-active-plan-store.data",
                            {**obs, ("dhexa-active-plan-store", "data"): zero_level})
    assert "obs-site-auto-template-store" not in automatic_error

    replies = [automatic_reply, empty_reply, invalid, manual_reply, invalid_cuboids,
               automatic_obs_reply, custom_reply, invalid_obs, automatic_error, disabled]
    deps = app.server.test_client().get("/_dash-dependencies").get_json()
    for spec in deps:
        if any(f"{stem}." in spec["output"] for stem in (
            "dhexa-plan-store", "dhexa-active-plan-store", "dhexa-generated-metrics-store",
            "dhexa-recommendations-store", "obs-site-active-template-store", "obs-site-auto-template-store",
            "dhexa-package-download", "dhexa-actual-metrics",
        )):
            assert {"id": "ui-language", "property": "value"} not in spec["inputs"] + spec["state"]
    snapshot = copy.deepcopy(replies)

    def forbidden(*args, **kwargs):
        pytest.fail("Language switch ran planning, serialization, or generation")

    for name in ("plan_dhexa_mesh", "evaluate_dhexa_plan", "plan_obs_site_template",
                 "_effective_topography", "_run_make_dhexa_mesh_package", "build_femtic_obs_site"):
        monkeypatch.setattr(builder, name, forbidden)
    for locale in ("ru", "en", "ru"):
        for reply in replies:
            nodes = _bound_nodes(reply)
            outputs = _post_text(app, nodes, locale)
            assert {node["id"]["target"]: node["data-i18n-presentation"][locale][0] for node in nodes} == {
                target: props["children"] for target, props in outputs.items()
            }
    assert replies == snapshot
    _run_js(r"""
const language = {value: "ru"};
propsById.set("ui-language", language);
// The replies were built before the locale change.
language.value = "en";
for (const response of input.replies) {
    const snapshot = structuredClone(response);
    prepareResponse({}, response);
    for (const props of Object.values(response)) index(props.children);
    for (const [id, props] of Object.entries(response)) if ("data" in props) assert.deepEqual(props, snapshot[id]);
}
const shown = id => propsById.get(id).children;
assert.match(shown("dhexa-plan-metric-0"), /Mode: Manual.*Stations: 4/);
assert.match(shown("dhexa-plan-metric-7"), /Rough D-Hexa global total estimate/);
assert.match(shown("dhexa-plan-threshold"), /Manual lh.*balancing/);
assert.match(shown("dhexa-plan-warning-0"), /smaller than the automatic recommendation/);
assert.match(shown("dhexa-plan-input"), /Top layer thickness must be finite and positive/);
assert.match(shown("dhexa-cuboids-error"), /CUBOIDS must contain at least one level/);
assert.match(shown("dhexa-obs-count"), /shared custom template/i);
assert.match(shown("dhexa-obs-error"), /obs_site oblateness must be finite and smaller than 1/);
assert.match(shown("dhexa-obs-automatic-error"), /Subdivision level must be a positive integer/);
assert.match(shown("dhexa-obs-disabled"), /obs_site\.dat = 0\/0/);
""", replies=replies)


def test_dhexa_late_map_and_slice_text_patch_preserves_geometry():
    values = _prepare_values()
    _recommend_and_plan(values)
    outputs = {}
    for marker, callback in (
        ("model-building-graph.figure@", "update_model_building_map_from_preview"),
        ("ws-slice-xy-title.children", "update_ws_slice_figures"),
    ):
        args = _dashboard_values(callback, values)
        args.update({
            ("mesh-strategy-tabs", "value"): "dhexa",
            ("edi-basemap-style", "value"): "open-street-map",
            ("dhexa-show-cuboids", "checked"): True,
            ("dhexa-show-obs-site", "checked"): True,
        })
        outputs.update(_call(marker, "mesh-strategy-tabs.value", args))
    deps = app.server.test_client().get("/_dash-dependencies").get_json()
    spec = next(spec for spec in deps
                if spec.get("clientside_function") and spec["inputs"] == [{"id": "ui-language", "property": "value"}])
    _run_js(r"""
const language = {value: "en"};
propsById.set("ui-language", language);
prepareResponse({}, input.response);
const graphs = ["model-building-graph", "ws-slice-xy-graph"];
for (const id of graphs) {
    const figure = input.response[id].figure;
    figure.data[0].visible = "legendonly";
    if (figure.layout.xaxis) figure.layout.xaxis.range = [3, 5];
    if (figure.layout.map) figure.layout.map.zoom = 6;
    propsById.set(id, {id, figure, config: {locale:"en-US"}});
}
const [script, namespace, name] = input.callback;
window.dash_clientside = {};
eval(script);
window.dash_clientside.set_props = (id, patch) => {
    const graph = propsById.get(id);
    for (const [prop, value] of Object.entries(patch)) {
        for (const {operation, location, params} of value.operations) {
            assert.equal(operation, "Assign");
            assert.ok(prop === "config" ? String(location) === "locale" :
                graph.figure.layout.meta.slice_text_bindings.some(binding => String(binding.path) === String(location)));
            const parent = location.slice(0, -1).reduce((obj, key) => obj[key], graph[prop]);
            parent[location.at(-1)] = params.value;
        }
    }
};
const snapshot = () => graphs.map(id => structuredClone(propsById.get(id)));
const before = snapshot();
function check(locale) {
    const map = propsById.get(graphs[0]).figure;
    const slice = propsById.get(graphs[1]).figure;
    const global = map.data.find(trace => trace.name ===
        (locale === "en" ? "Global D-Hexa refinement L0" : "Глобальное сгущение D-Hexa L0"));
    const obs = map.data.find(trace => trace.name ===
        (locale === "en" ? "obs_site refinement L0" : "Сгущение obs_site L0"));
    assert.match(global.hovertemplate, locale === "en" ? /core.*rotation/ : /ядро.*поворот/);
    assert.match(obs.hovertemplate, locale === "en" ? /oblateness/ : /сплюснутость/);
    const level = slice.data.find(trace => trace.name ===
        (locale === "en" ? "Planned D-Hexa L0" : "План D-Hexa L0"));
    assert.match(level.hovertemplate, locale === "en" ? /km/ : /км/);
    assert.ok(map.data.some(trace => trace.customdata?.some?.(row => row[0] === "ALL")));
    assert.equal(map.layout.map.zoom, 6);
    assert.deepEqual(slice.layout.xaxis.range, [3, 5]);
}
check("en");
let russian;
for (const locale of ["ru", "en", "ru"]) {
    language.value = locale;
    window.dash_clientside[namespace][name]();
    check(locale);
    if (locale === "en") assert.deepEqual(snapshot(), before);
    else if (russian) assert.deepEqual(snapshot(), russian);
    else russian = snapshot();
}
""", response=outputs, callback=_clientside_callback(app, spec))


def test_dhexa_generation_diagnostics_keep_external_details(environment, monkeypatch):
    values, executable, calls = environment
    missing_relief = _generation({**values, "dhexa-use-topography-checkbox": True})
    marine = _generation(_relief_setup(monkeypatch, marine=True))
    assert not calls
    raw_log = "raw generator: missing field, строка 17"
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs:
                        SimpleNamespace(returncode=7, stdout=raw_log, stderr=""))
    failed = _generation(values)

    def timeout(arguments, **kwargs):
        raise subprocess.TimeoutExpired(arguments, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", timeout)
    timed_out = _generation(values)
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs:
                        SimpleNamespace(returncode=0, stdout="", stderr=""))
    missing_output = _generation(values)
    executable.unlink()
    missing_executable = _generation(values)
    errors = [missing_relief, marine, failed, timed_out, missing_output, missing_executable]
    for result in errors:
        assert "dhexa-package-download" not in result and "dhexa-generated-metrics-store" not in result
    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "run", _REAL_SUBPROCESS_RUN)
        _run_js(r"""
const language = {value: "en"};
propsById.set("ui-language", language);
for (const [locale, regexes] of [
    ["en", [/XYZ grid has not been loaded/, /does not support bathymetry/, /exited with code 7/,
        /1800/, /mesh\.dat.*MeshData\.vtk/, /not found/]],
    ["ru", [/XYZ-сетка не загружена/, /не поддерживает батиметрию/, /завершился с кодом 7/,
        /1800/, /mesh\.dat.*MeshData\.vtk/, /не найден/]],
]) {
    language.value = locale;
    for (const [i, response] of input.errors.entries()) {
        const late = structuredClone(response);
        prepareResponse({}, late);
        index(late["dhexa-generation-status"].children);
        const text = propsById.get("dhexa-femtic-error-0").children;
        assert.match(text, regexes[i]);
        if (i === 2) assert.ok(text.includes(input.log));
    }
}
""", errors=errors, log=raw_log)
