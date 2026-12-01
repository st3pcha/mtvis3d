import base64
import copy
import re

import numpy as np
import pytest

from mtvis import io_parsers, sections_plotting as plotting
from mtvis.callbacks import analysis_callbacks as analysis
from mtvis.femtic_csv_loader import load_femtic_result_csvs
from mtvis.i18n import render_message
from mtvis.layout.nrms_tab_layout import (
    CONVERGENCE_CHOICE_LABELS, CONVERGENCE_GRAPH_IDS, CONVERGENCE_TEXT_LABELS,
    build_convergence_tab_layout,
)
from mtvis.misfit_history import build_history, history_statistics
from mtvis.mt_data_analysis import parse_modular_nlcg_log
from mtvis.slice_i18n import slice_text_patch
from test_femtic_csv_loader import _sample_csv
from test_localization_callbacks import _expected_payload
from test_main_layout import _find_component_by_id
from test_misfit_history import _dataset
from test_nrms_i18n import _clientside_callback
from test_slice_i18n import _apply
from test_startup_localization import _run_js
from test_visualization_dynamic_i18n import _bound_nodes, _post_text, _raw
from test_visualization_loading import _LoadApp


LOG_ID, HISTORY_ID = CONVERGENCE_GRAPH_IDS
STATION = "Пункт_A"
CNV = (
    "Iter# Retrial Alpha Damp Roughness Misfit RMS ObjFunc\n"
    "0 0 0.5 2 3 40 5 60\n1 0 0.5 2 4 20 3 30\n"
)


def _modem_log(rms=4):
    return (
        "Completed NLCG iteration 1\nElapsed Time: 0:00:02:500\n"
        f"with: f= 27 m2= 9 rms= {rms} lambda= 2 alpha= 0.5\n"
    )


def _modem_dat(level=None):
    blocks = (
        ("Full_Impedance", "[mV/km]/[nT]", "ZXY", 5, 8),
        ("Full_Vertical_Components", "[]", "TX", 7, 10),
        ("Full_Interstation_TF", "[]", "BASE 0 0 0 0 0 MXX", 9, 12),
    )
    return "\n".join(
        f"> {kind}\n> exp(-i\\omega t)\n> {unit}\n> 0\n"
        f"1 {STATION} 0 0 0 0 0 {component} "
        f"{real if level is None else level} {imag if level is None else level} 1"
        for kind, unit, component, real, imag in blocks
    )


def _upload(prefix, *files):
    return {
        (f"{prefix}-upload", "filename"): [name for name, _ in files],
        (f"{prefix}-upload", "contents"): [
            "data:text/plain;base64," + base64.b64encode(text.encode()).decode() for _, text in files
        ],
    }


@pytest.fixture
def application():
    from mtvis import app
    return app


def _call(application, marker, overrides=None, trigger="nlcg-log-upload.contents"):
    app = application.app
    spec = next(spec for key, spec in app.callback_map.items() if marker in key)
    defaults = {
        (dep["id"], dep["property"]): getattr(
            _find_component_by_id(app.layout, dep["id"]), dep["property"], None
        )
        for dep in spec["inputs"] + spec["state"]
    }
    response = _LoadApp.call(application, marker, {**defaults, **(overrides or {})}, trigger)
    assert response.status_code == 200, response.get_data(as_text=True)
    return response.get_json()["response"]


def _log(application, values=None):
    return _call(application, "nlcg-log-section.children", values)


def _history(application, values=None):
    return _call(application, "misfit-history-section.children", values, "misfit-history-upload.contents")


def _check_messages(application, response, section):
    nodes = _bound_nodes(response[section]["children"])
    assert nodes
    for locale in ("ru", "en", "ru"):
        rendered = _post_text(application.app, nodes, locale)
        for node in nodes:
            assert rendered[node["id"]["target"]]["children"] == node["data-i18n-presentation"][locale][0]
    return [node["data-i18n-presentation"]["en"][0] for node in nodes]


def _english(figure):
    original = _raw(figure)
    updated = copy.deepcopy(original)
    _apply(updated, slice_text_patch(updated, "en").to_plotly_json())
    english = copy.deepcopy(updated)
    _apply(updated, slice_text_patch(updated, "ru").to_plotly_json())
    assert updated == original
    return english


def test_all_static_text_is_bound_or_technical():
    bindings = {(cid, prop) for cid, prop, _ in CONVERGENCE_TEXT_LABELS + CONVERGENCE_CHOICE_LABELS}
    seen = set()
    ru = _expected_payload("ru")
    technical = {
        "Q10", "Q25", "Q33", "MED", "Q67", "Q75", "Q90", "L2", "×1", "×2", "×3", "×4",
        "Segoe UI", "Arial", "Helvetica", "Open Sans", "Calibri", "Verdana", "Times New Roman", "Georgia",
    }

    def visit(value):
        if isinstance(value, list):
            for child in value:
                visit(child)
        elif isinstance(value, str):
            assert value in technical
        elif isinstance(value, dict) and "props" in value:
            props = value["props"]
            if "data-i18n" in props:
                assert props["children"] == props["data-i18n-presentation"]["ru"][0]
                return
            cid = props.get("id")
            for prop in ("children", "label", "placeholder", "title", "description", "nothingFoundMessage", "data"):
                if (cid, prop) in bindings:
                    seen.add((cid, prop))
                    assert props[prop] == ru[cid][prop]
                elif prop == "data":
                    for option in props.get(prop, ()):
                        visit(option["label"] if isinstance(option, dict) else option)
                elif prop in props:
                    visit(props[prop])

    visit(_raw(build_convergence_tab_layout()))
    assert seen == bindings


@pytest.mark.parametrize("source,extension,text", [("modem", "LOG", _modem_log()), ("femtic", "cnv", CNV)])
def test_convergence_file_formats_modes_and_replacement(application, source, extension, text):
    filename = f"Журнал.{extension}"
    second_name = "other.txt" if source == "modem" else "other.cnv"
    two_files = _upload("nlcg-log", (filename, text), (second_name, text))
    response = _log(application, two_files)
    english = _english(response[LOG_ID]["figure"])
    assert [trace["name"] for trace in english["data"][:2]] == [filename, second_name]
    assert english["data"][0]["x"] == ([1] if source == "modem" else [0, 1])
    assert english["data"][0]["y"] == ([4.0] if source == "modem" else [5.0, 3.0])
    assert "Iteration" in english["data"][0]["hovertemplate"]
    assert filename in english["data"][0]["hovertemplate"]
    assert len(english["data"]) == 12
    assert english["layout"]["yaxis"]["title"]["text"] == ("nRMS" if source == "modem" else "RMS")
    assert english["data"][2]["x"] == ([9.0] if source == "modem" else [3.0, 4.0])
    assert english["data"][2]["y"] == ([27.0] if source == "modem" else [40.0, 20.0])
    assert english["layout"]["xaxis2"]["title"]["text"] == (
        "Normalized model<br>norm, m²" if source == "modem" else "Model roughness"
    )
    assert english["layout"]["yaxis2"]["title"]["text"] == (
        "Penalty functional,<br>f" if source == "modem" else "Data misfit"
    )
    assert english["layout"]["yaxis5"]["title"]["text"] == (
        "Penalty functional,<br>f" if source == "modem" else "Objective function"
    )
    assert english["layout"]["yaxis6"]["title"]["text"] == (
        "Regularization<br>parameter, λ" if source == "modem" else "Damping coefficient"
    )
    summary, = _check_messages(application, response, "nlcg-log-section")
    assert f"Files: 2, iterations: {2 if source == 'modem' else 4}" in summary
    rms_only = _log(application, {
        **two_files, ("nlcg-log-show-only-nrms", "checked"): True, ("nlcg-log-label-by-alpha", "checked"): True,
    })[LOG_ID]["figure"]
    assert len(rms_only["data"]) == 2
    if source == "femtic":
        assert [trace["name"] for trace in rms_only["data"]] == ["α = 0.5", "α = 0.5 (2)"]
    changed = text.replace("rms= 4", "rms= 7").replace("20 3 30", "20 7 30")
    new = _log(application, _upload("nlcg-log", (filename, changed)))[LOG_ID]["figure"]
    assert new["data"][0]["y"][-1] == 7.0
    assert new["layout"]["uirevision"] != english["layout"]["uirevision"]


def test_direct_modem_series_keep_their_own_meanings():
    english = _english(plotting.create_nlcg_log_figure(parse_modular_nlcg_log(_modem_log())))
    assert [trace["y"][0] for trace in english["data"]] == [4.0, 27.0, 9.0, 0.5, 2.0, 2.5]
    assert "Line-search" in english["data"][3]["name"]
    assert english["data"][-1]["name"] == "Elapsed time, s"


def test_real_modem_callbacks_keep_zwm_quantiles_log_comparison_and_refresh(application, monkeypatch):
    obs = io_parsers.read_modem_content(_modem_dat(), source_name="obs.dat")
    monkeypatch.setattr(application.runtime, "obs_data", obs)
    filename = "Отклик_001.dat"
    models = _upload("misfit-history", (filename, _modem_dat(2)), ("Отклик_002.dat", _modem_dat(3)),
                     ("Имя_без_итерации.dat", _modem_dat()))
    values = {
        **models, **_upload("nlcg-log", ("one.log", _modem_log(9))),
        ("misfit-history-grouping", "value"): "type",
        ("misfit-history-statistics", "value"): ["Q10", "Q25", "Q33", "MED", "Q67", "Q75", "Q90", "L2"],
        ("misfit-history-show-n", "checked"): True,
        ("misfit-history-final-iteration", "value"): 2,
    }
    response = _history(application, values)
    assert response["misfit-history-stations"]["data"] == [{"label": STATION, "value": STATION}]
    assert [option["value"] for option in response["misfit-history-components"]["data"]] == ["ZXY", "TX", "MXX"]
    msgs = _check_messages(application, response, "misfit-history-section")
    assert any("Имя_без_итерации.dat" in msg for msg in msgs)
    assert any("exceeds tolerance" in msg for msg in msgs)
    assert "N = 6" in msgs[0]
    assert response["misfit-history-section"]["children"]["props"]["color"] == "yellow"

    figure = _english(response[HISTORY_ID]["figure"])
    assert [a["text"] for a in figure["layout"]["annotations"]] == ["Z (N=2)", "W (N=2)", "M (N=2)", "Overall (N=6)"]
    assert figure["layout"]["shapes"][0]["x0"] == 2
    overall = figure["data"][24:]
    assert [trace["x"] for trace in overall[:-1]] == [[1, 2]] * 8
    med = next(trace for trace in overall if trace["name"] == "Median (MED)")
    np.testing.assert_allclose(med["y"], [6.5, 5.5])
    q75 = next(trace for trace in overall if "Quantile Q75" in trace["hovertemplate"])
    assert q75["y"] == [8.0, 7.0] and "Quantile interval Q25–Q75" in q75["name"]
    assert overall[-1]["name"] == "Logged RMS" and overall[-1]["y"] == [9.0]
    l2 = np.sqrt(np.mean(np.array([3, 6, 5, 8, 7, 10]) ** 2))
    assert next(t for t in overall if t["name"] == "L2 (nRMS)")["y"][0] == pytest.approx(l2)
    csv = _call(application, "misfit-history-download.data", {
        ("misfit-history-csv-button", "n_clicks"): 1,
    }, "misfit-history-csv-button.n_clicks")["misfit-history-download"]["data"]
    assert csv["filename"] == "misfit_history.csv"
    assert csv["content"].startswith("iteration,panel,series,unit,N,MSF_Q10")
    assert "1,OVERALL,OVERALL,безразм.,6," in csv["content"]

    replacement = {**values, **_upload("misfit-history", (filename, _modem_dat(4)),
                                       ("Отклик_002.dat", _modem_dat(3)), ("Имя_без_итерации.dat", _modem_dat()))}
    assert len(replacement["misfit-history-upload", "contents"][0]) == len(models["misfit-history-upload", "contents"][0])
    updated = _history(application, replacement)[HISTORY_ID]["figure"]
    assert updated["data"][0]["y"][0] != figure["data"][0]["y"][0]
    assert updated["data"][0]["y"][1] == figure["data"][0]["y"][1]
    matched = _history(application, {**values, **_upload("nlcg-log", ("same.log", _modem_log(l2)))})
    msgs = _check_messages(application, matched, "misfit-history-section")
    assert any("agrees within tolerance" in msg for msg in msgs)
    assert matched["misfit-history-section"]["children"]["props"]["color"] == "blue"


@pytest.mark.parametrize("grouping", ["component_part", "component", "main_additional", "type", "part", "single", "decade"])
def test_groupings_keep_graph_text_semantics_and_dimensions(grouping):
    keys = [(STATION, 0.1, name) for name in ("ZXX", "ZXY", "TX", "TY", "MXX", "MXY")]
    obs = _dataset({key: (3 + 4j, 1.) for key in keys})
    cal = _dataset({key: (1 + 1j, 1.) for key in keys})
    stats = history_statistics(build_history(obs, {0: cal}), grouping=grouping, split_units=True)
    figure = _english(plotting.create_misfit_history_figure(stats, mode="groups", quantity="MSF", norm="Q67"))
    titles = [annotation["text"] for annotation in figure["layout"]["annotations"]]
    assert not any(re.search("[А-Яа-яЁё]", title) for title in titles)
    if grouping == "main_additional":
        assert titles == ["Z main components", "Z additional components", "W", "M main components", "M additional components"]
    if grouping == "decade":
        assert all("10<sup>-1</sup>–10<sup>0</sup> s" in title for title in titles)
    assert all("Quantile Q67" in trace["hovertemplate"] for trace in figure["data"])
    axes = [props for key, props in figure["layout"].items() if key.startswith("yaxis") and "type" in props]
    assert {axis["type"] for axis in axes} == {"linear", "log"}
    assert any("[mV/km]/[nT]" in axis["title"]["text"] for axis in axes)
    assert any("dimensionless" in axis["title"]["text"] for axis in axes)


def test_femtic_result_csv_uses_z_w_and_reports_unavailable_m(application):
    first, second = _sample_csv(1.0), _sample_csv(1.0).replace(",0.3,-0.1,", ",0.4,-0.1,")
    response = _history(application, {
        **_upload("misfit-history", ("result_1_iter0.csv", first), ("result_1_iter1.csv", second)),
        ("misfit-history-components", "value"): ["MXX", "TX"],
        ("misfit-history-mode", "value"): "groups",
        ("misfit-history-quantity", "value"): "MSF",
    })
    assert [item["value"] for item in response["misfit-history-components"]["data"]] == ["ZXX", "ZXY", "ZYX", "ZYY", "TX", "TY"]
    msgs = _check_messages(application, response, "misfit-history-section")
    assert msgs[0].startswith("FEMTIC:") and msgs[0].endswith("selected N = 2")
    assert msgs[1] == "Unavailable transfer function components: MXX"
    english = _english(response[HISTORY_ID]["figure"])
    assert english["data"][0]["x"] == [0, 1]
    cal = [load_femtic_result_csvs([text]).stations[0].frequencies[0].tx.real for text in (first, second)]
    np.testing.assert_allclose(english["data"][0]["y"], np.abs(np.asarray(cal) - 0.28))
    assert "dimensionless" in english["layout"]["yaxis"]["title"]["text"]


def test_misfit_observation_notes_keep_counts_and_ru_string_api():
    keys = [(name, 1.0, "ZXY") for name in ("Valid", "ZeroError", "MissingResponse")]
    obs = _dataset({key: (1 + 1j, error) for key, error in zip(keys, (1., 0., 1.))})
    cal = _dataset({keys[0]: (0j, 1.)})
    history = build_history(obs, {1: cal})
    assert history.keys == keys[:1]
    assert history.notes[0].endswith(": 1")
    assert [render_message(note.source, "en") for note in history.notes] == [
        "Observations skipped because their error was nonpositive or nonnumeric: 1",
        "Observations excluded because at least one iteration had no unique response: 1",
    ]


@pytest.mark.parametrize("files,phrase", [
    ([], "Use “Import .log / .cnv”"),
    ([("Файл.txt", "bad header")], "No iterations found in Файл.txt"),
    ([("one.log", _modem_log()), ("two.cnv", CNV)], "Load only ModEM .log files"),
    ([("one.cnv", "Iter# Retrial\n0 0\n")], "Could not build convergence plots"),
])
def test_convergence_empty_and_error_messages(application, files, phrase):
    response = _log(application, _upload("nlcg-log", *files))
    assert response[LOG_ID] == {"figure": {}, "style": {"display": "none"}}
    msg, = _check_messages(application, response, "nlcg-log-section")
    assert phrase in msg


@pytest.mark.parametrize("case,phrase", [
    ("none", "Use “Import .dat / .csv responses”"),
    ("mixed", "Load only ModEM .dat files or only FEMTIC result .csv files"),
    ("no_name", "No iteration number found"),
    ("no_obs", "Load obs.dat observations on the"),
    ("duplicate", "Multiple responses for iteration 1: А_001.dat, Б_001.dat"),
    ("unreadable", "Could not read the response files"),
    ("invalid", "No observations have a positive error"),
    ("unmatched", "No observations match the responses"),
    ("iteration_filter", "No iterations in the selected range"),
    ("period_filter", "Empty selection. Check the components"),
])
def test_misfit_empty_and_error_messages(application, monkeypatch, case, phrase):
    text = _modem_dat()
    if case == "invalid":
        text = "\n".join(line[:-1] + "0" if line.startswith("1 ") else line for line in text.splitlines())
    obs = io_parsers.read_modem_content(text, source_name="obs.dat")
    monkeypatch.setattr(application.runtime, "obs_data", None if case == "no_obs" else obs)
    files = {
        "none": [],
        "mixed": [("one_001.dat", text), ("result_1_iter1.csv", _sample_csv(1.0))],
        "no_name": [("one.dat", text)],
        "duplicate": [("А_001.dat", text), ("Б_001.dat", text)],
        "unreadable": [("result_iter1.csv", "\n".join(_sample_csv(1.0).splitlines()[:2]))],
        "unmatched": [("one_001.dat", text.replace(STATION, "Other"))],
    }.get(case, [("one_001.dat", text)])
    values = _upload("misfit-history", *files)
    if case == "iteration_filter":
        values["misfit-history-iteration-min", "value"] = 10
    if case == "period_filter":
        values["misfit-history-period-max", "value"] = 0.1
    response = _history(application, values)
    assert response[HISTORY_ID] == {"figure": {}, "style": {"display": "none"}}
    msg, = _check_messages(application, response, "misfit-history-section")
    assert phrase in msg


def test_read_and_plot_failures_keep_external_details(application, monkeypatch):
    details = "Путь A/Файл.dat: literal failure ρ"

    def failure(*args, **kwargs):
        raise RuntimeError(details)

    bad_log = _log(application, {
        ("nlcg-log-upload", "filename"): ["run.cnv"], ("nlcg-log-upload", "contents"): ["broken payload"],
    })
    msg, = _check_messages(application, bad_log, "nlcg-log-section")
    assert msg.endswith("Could not read convergence file: Invalid upload payload")

    csv_values = _upload("misfit-history", ("result_1_iter1.csv", _sample_csv(1.0)))
    for keyword, begin in (
        ("history_from_files", "❌ Misfits by iteration:"),
        ("history_statistics", "Could not calculate misfits by iteration:"),
        ("create_misfit_history_figure", "Could not build misfit plots:"),
    ):
        with monkeypatch.context() as patch:
            patch.setattr(analysis, keyword, failure)
            result = _history(application, csv_values)
            msg, = _check_messages(application, result, "misfit-history-section")
            assert msg == f"{begin} {details}"
    monkeypatch.setattr(plotting, "create_nlcg_log_figure", failure)
    result = _log(application, _upload("nlcg-log", ("run.cnv", CNV)))
    msg, = _check_messages(application, result, "nlcg-log-section")
    assert msg == f"Could not build convergence plots: {details}"
    monkeypatch.setattr(analysis, "create_misfit_history_figure", lambda *_args, **_kwargs: None)
    result = _history(application, csv_values)
    msg, = _check_messages(application, result, "misfit-history-section")
    assert msg == "No valid misfits to plot"


def test_startup_late_arrivals_and_live_text_patches(application, monkeypatch):
    app = application.app
    client = app.server.test_client()
    deps = client.get("/_dash-dependencies").get_json()
    assert len({spec["output"] for spec in deps}) == len(deps)
    for graph in CONVERGENCE_GRAPH_IDS:
        outputs = [spec for spec in deps if f"{graph}.figure" in spec["output"]]
        assert len(outputs) == 1
        assert {"id": "ui-language", "property": "value"} not in outputs[0]["inputs"]
    switch = next(spec for spec in deps if spec["clientside_function"] and any(
        "updateDirectFigures" in script and spec["clientside_function"]["function_name"] in script
        for script in app._inline_scripts
    ))
    first = {**_log(application), **_history(application)}
    prepared = {
        **_log(application, _upload("nlcg-log", ("run.cnv", CNV))),
        **_history(application, _upload("misfit-history", ("result_iter0.csv", _sample_csv(1.0)))),
    }
    errors = {
        **_log(application, _upload("nlcg-log", ("failed.cnv", ""))),
        **_history(application, _upload("misfit-history", ("filename.txt", ""))),
    }

    def forbidden(*args, **kwargs):
        pytest.fail("Language change called scientific work or loaded files")

    monkeypatch.setattr(application.runtime, "decode_uploaded_text", forbidden)
    monkeypatch.setattr(analysis, "history_statistics", forbidden)
    monkeypatch.setattr(analysis, "history_from_files", forbidden)
    monkeypatch.setattr(analysis, "create_misfit_history_figure", forbidden)
    monkeypatch.setattr(plotting, "create_nlcg_log_figure", forbidden)
    labels = {}
    for locale in ("ru", "en"):
        result = _call(application, "tab-convergence-label.children", {
            ("ui-language", "value"): locale,
        }, "ui-language.value")
        labels[locale] = {cid: props for cid, props in result.items()
                          if cid.startswith(("nlcg-log-", "misfit-history-", "tab-convergence-"))}
        for section in ("nlcg-log-section", "misfit-history-section"):
            for data in (first, prepared):
                nodes = _bound_nodes(data[section]["children"])
                rendered = _post_text(app, nodes, locale)
                for node in nodes:
                    assert rendered[node["id"]["target"]]["children"] == node["data-i18n-presentation"][locale][0]
        assert result["tab-nrms-label"]["children"] == _expected_payload(locale)["tab-nrms-label"]["children"]

    _run_js("""
const [script, namespace, name] = input.callback;
eval(script);
const switchLanguage = window.dash_clientside[namespace][name];
window.dash_clientside.set_props = () => assert.fail("An absent graph was patched");
switchLanguage();

prepareLayout(input.layout);
index(input.layout);
const language = propsById.get("ui-language");
assert.equal(language.value, "ru");
assert.equal(propsById.get("nlcg-log-upload").children.props.children, "Import .log / .cnv");
assert.equal(propsById.get("misfit-history-upload").children.props.children, "Import .dat / .csv responses");
assert.match(propsById.get("nlcg-log-hint").children, /^Use .* to load ModEM/);
assert.match(propsById.get("misfit-history-hint").children, /^Use .* to load iteration responses/);
for (const [id, props] of Object.entries(input.labels.en)) {
    for (const [prop, value] of Object.entries(props)) assert.deepEqual(propsById.get(id)[prop], value, id);
}
const [logGraph, historyGraph] = input.graphs;
const configs = new Map();
for (const id of input.graphs) {
    const config = propsById.get(id).config;
    assert.equal(config.locale, "en-US");
    assert.equal(config.locales.ru.dictionary.Zoom, "Масштабирование");
    assert.equal(config.toImageButtonOptions.format, "png");
    assert.equal(config.toImageButtonOptions.filename, id === logGraph ? "convergence_history" : "misfit_history");
    configs.set(id, structuredClone(config));
}
const selection = {"misfit-history-components": ["MXX", "TX"], "misfit-history-iteration-min": 1,
                   "misfit-history-iteration-max": 7, "misfit-history-y-scale": "linear",
                   "misfit-history-stations": ["Пункт_A"], "nlcg-log-exponent-format": "SI"};
for (const [id, value] of Object.entries(selection)) propsById.get(id).value = value;
let originals;
const applied = new Set();
function boundNodes(node) {
    if (Array.isArray(node)) return node.flatMap(boundNodes);
    if (!node?.props) return [];
    return node.props["data-i18n-presentation"] ? [node.props] : boundNodes(node.props.children);
}
window.dash_clientside.set_props = (id, props) => {
    if (!input.graphs.includes(id)) return;
    applied.add(id);
    const graph = propsById.get(id);
    const allowed = graph.figure.layout?.meta?.slice_text_bindings?.map(binding => JSON.stringify(binding.path)) || [];
    for (const [prop, patch] of Object.entries(props)) {
        assert.equal(patch.__dash_patch_update, "__dash_patch_update");
        for (const {operation, location, params} of patch.operations) {
            assert.equal(operation, "Assign");
            assert(prop === "figure" ? allowed.includes(JSON.stringify(location)) :
                   prop === "config" && JSON.stringify(location) === '["locale"]');
            location.slice(0, -1).reduce((parent, key) => parent[key], graph[prop])[location.at(-1)] = params.value;
        }
    }
};
for (const locale of ["en", "ru", "en", "ru", "en"]) {
    language.value = locale;
    for (const [id, props] of Object.entries(input.labels[locale])) Object.assign(propsById.get(id), props);
    for (const [id, value] of Object.entries(selection)) assert.deepEqual(propsById.get(id).value, value);
    switchLanguage();
    for (const id of input.graphs) assert.equal(propsById.get(id).config.locale, locale === "en" ? "en-US" : "ru");
    for (const source of [input.empty, input.prepared, input.errors]) {
        const incoming = structuredClone(source);
        prepareResponse({}, incoming);
        for (const id of ["nlcg-log-section", "misfit-history-section"]) {
            const notes = boundNodes(incoming[id].children);
            assert(notes.length);
            for (const note of notes) assert.equal(note.children, note["data-i18n-presentation"][locale][0]);
        }
        for (const id of input.graphs) {
            const figure = incoming[id].figure;
            for (const binding of figure.layout?.meta?.slice_text_bindings || []) {
                assert.deepEqual(binding.path.reduce((parent, part) => parent[part], figure), binding.presentation[locale]);
            }
        }
        if (!originals && source === input.prepared) {
            for (const id of [logGraph, historyGraph]) {
                const figure = incoming[id].figure;
                Object.assign(figure.layout.xaxis, {range: [0.4, 1.3], autorange: false});
                figure.data[0].visible = "legendonly";
                propsById.get(id).figure = figure;
            }
            originals = input.graphs.map(id => structuredClone(propsById.get(id).figure));
        }
    }
}
assert.deepEqual([...applied].sort(), [...input.graphs].sort());
for (const [i, id] of input.graphs.entries()) {
    assert.deepEqual(propsById.get(id).figure, originals[i]);
    assert.deepEqual(propsById.get(id).config, configs.get(id));
}
""", layout=client.get("/_dash-layout").get_json(), saved='["en","ru"]', labels=labels,
        graphs=CONVERGENCE_GRAPH_IDS, empty=first, prepared=prepared, errors=errors,
        callback=_clientside_callback(app, switch))
