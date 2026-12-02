import json
from pathlib import Path
import shutil
import subprocess

import plotly.graph_objects as go
import pytest

from mtvis.callbacks.localization_callbacks import localization_hooks
from mtvis.i18n import message
from mtvis.loaded_file_set import build_file_set_panel
from mtvis.slice_i18n import bind_figure_text
from mtvis.visualization_i18n import bound_text
from test_localization_callbacks import _expected_payload
from test_visualization_dynamic_i18n import _raw


ASSET = Path(__file__).resolve().parents[1] / "mtvis" / "assets" / "localization.js"
JS_SETUP = """
const input = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const assert = require("node:assert/strict");
let saved = input.saved;
const propsById = new Map();
window = {
    localStorage: {getItem(key) {
        assert.equal(key, "_dash_persistence.ui-language.value.true");
        return saved;
    }},
    dash_component_api: {getLayout(id) {
        return {props: propsById.get(typeof id === "object" ? id.target : id)};
    }},
};
require(input.asset);
const prepareLayout = eval(input.hooks.layout_post);
const prepareResponse = eval(input.hooks.request_post);
function index(node) {
    if (Array.isArray(node)) node.forEach(index);
    else if (node?.namespace && node.props) {
        const {id} = node.props;
        if (id) propsById.set(typeof id === "object" ? id.target : id, node.props);
        Object.values(node.props).forEach(index);
    }
}
"""


def _run_js(script, **payload):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is required for the Dash hook regression")
    result = subprocess.run(
        [node, "-e", JS_SETUP + script],
        input=json.dumps(dict(payload, asset=str(ASSET), hooks=localization_hooks())).encode(),
        capture_output=True, timeout=15, check=False,
    )
    assert result.returncode == 0, result.stderr.decode("utf-8", errors="replace")


def test_persisted_en_is_in_first_props_of_all_lazy_uploads():
    from mtvis.app import app

    client = app.server.test_client()
    document = client.get("/").get_data(as_text=True)
    assert document.index("/assets/localization.js") < document.index('id="_dash-renderer"')
    assert "window.mtvisLocalization.prepareLayout" in document
    assert "window.mtvisLocalization.prepareResponse" in document
    _run_js("""
const uploadIds = ["vis-grid-upload", "vis-obs-dat-upload", "vis-model-dat-upload"];
const captions = ["Model", "Observed data", "Modelled data"];
index(input.layout);
const firstButtons = uploadIds.map(id => propsById.get(id).children);
const liveLabels = uploadIds.map(id => input.expected[id + "-button"].children);
assert.deepEqual(liveLabels, captions);
assert.deepEqual(firstButtons.map(button => button.props.children), input.ruCaptions);

const enLayout = structuredClone(input.layout);
prepareLayout(enLayout);
const png = {key: "vis.png_saved", params: {width: 800, height: 600}};
assert.equal(window.mtvisLocalization.formatClientMessage(png, "en"), "Saved: 800×600 px");
assert.equal(window.mtvisLocalization.formatClientMessage(png, "ru"), "Сохранено: 800×600 px");
assert.equal(window.mtvisLocalization.formatClientMessage(null, "en"), "");
index(enLayout);
assert.equal(propsById.get("ui-language").value, "ru");  // Dash restores the selector next.
assert.equal(propsById.get("ui-language").persistence_type, "local");
assert.equal(propsById.get("ui-language").persistence, true);
assert.equal(propsById.get("vis-section-load-title").children, "Load data");
for (const id of ["value-min", "value-max", "slice-value-min", "slice-value-max"]) {
    assert.equal(propsById.get(id).placeholder, input.auto);
}
for (const [id, labels] of Object.entries(input.expected)) {
    for (const [prop, value] of Object.entries(labels)) {
        assert.deepEqual(propsById.get(id)[prop], value, id + "." + prop);
    }
}
// A suspended Upload can keep the child passed at its first render.
// Its first visible props must already be EN without a server response or click.
const uploads = uploadIds.map(id => propsById.get(id));
assert.deepEqual(uploads.map(props => props.children.props.children), captions);
assert.deepEqual(uploads.map(props => props.multiple), [false, false, true]);
assert.deepEqual(uploads.map(props => props.accept), [
    ".rho,.RHO,.ws,.WS,.vtk,.VTK", ".dat,.DAT", ".dat,.DAT,.csv,.CSV",
]);
for (const [i, slot] of ["grid", "obs", "mod"].entries()) {
    assert.equal(propsById.get("files-" + slot + "-title").children, captions[i]);
    assert.equal(propsById.get("files-" + slot + "-empty").children, " — not loaded");
}
for (const [id, labels] of Object.entries(input.ru)) {
    Object.assign(propsById.get(id), labels);
}
assert.deepEqual(uploads.map(props => props.children.props.children), input.ruCaptions);
for (const [id, labels] of Object.entries(input.expected)) {
    Object.assign(propsById.get(id), labels);
}
assert.deepEqual(uploads.map(props => props.children.props.children), captions);
for (const [id, labels] of Object.entries(input.ru)) {
    Object.assign(propsById.get(id), labels);
}
assert.deepEqual(uploads.map(props => props.children.props.children), input.ruCaptions);
for (saved of [null, '["ru","ru"]', '["en","en"]', 'invalid']) {
    const original = structuredClone(input.layout);
    prepareLayout(original);
    assert.deepEqual(original, input.layout);
}
""", layout=client.get("/_dash-layout").get_json(), saved='["en","ru"]',
        expected=_expected_payload("en"), ru=_expected_payload("ru"), auto="auto",
        ruCaptions=["Модель", "Наблюденные данные", "Модельные данные"])


def test_late_response_uses_locale_at_insertion_without_rebuilding():
    figure = go.Figure(go.Scatter(x=[2, 4], y=[3, 9], name="Моё имя"))
    figure.update_xaxes(title="Расстояние, км")
    bind_figure_text(figure, [{"path": ["layout", "xaxis", "title", "text"], "key": "distance"}])
    figure = _raw(figure)
    note = _raw(bound_text(message("vis.model"), "test-note", defer=True, title=message("vis.observed")))
    _run_js("""
const language = {value: "en"};
propsById.set("ui-language", language);
propsById.set("test-note", input.note.props);
const patternId = '{"target":"test-note","type":"vis-dynamic-text"}';
for (const locale of ["en", "ru", "en"]) {
    language.value = locale;
    const response = {
        "vis-file-set-panel": {children: structuredClone(input.panel)},
        "vis-load-status": {children: structuredClone(input.note)},
        "profile-heatmap-container": {children: {
            namespace: "dash_core_components", type: "Graph",
            props: {figure: structuredClone(input.figure)},
        }},
        [patternId]: {children: "old snapshot", title: "old snapshot"},
    };
    prepareResponse({}, response);
    index(response["vis-file-set-panel"].children);
    assert.equal(propsById.get("files-grid-title").children, input.expected[locale][0]);
    assert.equal(propsById.get("files-obs-title").children, input.expected[locale][1]);
    assert.equal(propsById.get("files-mod-title").children, input.expected[locale][2]);
    assert.equal(response["vis-load-status"].children.props.children, input.expected[locale][0]);
    assert.deepEqual(response[patternId], {
        children: input.expected[locale][0], title: input.expected[locale][1],
    });
    const figure = response["profile-heatmap-container"].children.props.figure;
    assert.equal(figure.layout.xaxis.title.text, input.expected[locale][3]);
    assert.deepEqual(figure.data, input.figure.data);
    assert.deepEqual(figure.layout.meta, input.figure.layout.meta);
}
prepareResponse({}, {"clip-to-core-status": {children: null}});
""", panel=_raw(build_file_set_panel(None, "ru")), note=note, figure=figure,
        expected={"ru": ["Модель", "Наблюденные данные", "Модельные данные", "Расстояние, км"],
                  "en": ["Model", "Observed data", "Modelled data", "Distance, km"]})
