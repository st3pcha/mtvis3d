import copy
from dataclasses import replace
import inspect
import json
import re
from types import SimpleNamespace

from dash import no_update
import plotly.graph_objects as go
from plotly.utils import PlotlyJSONEncoder
import pytest

from mtvis import sections_plotting as plotting
from mtvis.femtic_station_metadata import StationNames, station_label_patch
from mtvis.i18n import get_labels, translate
from mtvis.slice_i18n import localize_slice_figure, slice_text_patch
from mtvis.mt_data_structures import MTDataset
from test_sections_plotting import _make_station_with_impedance_periods
from test_slice_i18n import _apply


def _raw(figure):
    return json.loads(json.dumps(figure, cls=PlotlyJSONEncoder))


def _figure(monkeypatch, rms=False, width=900, override=None, show_direction=True):
    dataset = MTDataset(stations=[
        _make_station_with_impedance_periods(name, i, 0., [0.1, 1., 10.], include_additional=True)
        for i, name in enumerate(("User station / С", "Station B", "Station C"))
    ])
    names = StationNames.from_datasets(dataset, dataset, "pseudo-test")
    for key, value in {"LABELS": get_labels("ru"), "STATION_NAMES": names,
                       "JET_COLORMAP": "Viridis", "RDBL_COLORMAP": "RdBu"}.items():
        monkeypatch.setattr(plotting, key, value)
    params = [f"{q}_{kind}" for q in ("rhoxy", "rhoyx", "phxy", "phyx")
              for kind in (("o", "m") if rms else ("o", "m", "diff"))]
    if rms:
        params += ["rms_main", "rms_add"]
    figure, message = plotting.create_multiple_pseudo_sections_plotly(
        dataset, dataset, params, {}, {"rms_range": [0, 5]} if rms else None,
        figure_width=width, figure_height=700, direction_left=override,
        show_direction=show_direction,
    )
    assert figure is not None, message
    return figure, names


@pytest.mark.parametrize("rms", [False, True])
@pytest.mark.parametrize("width", [300, 900])
@pytest.mark.parametrize("override,show_direction", [(None, True), ("З", True), ("My end", False)])
def test_pseudo_roundtrip_preserves_data_state_and_station_patches(
    monkeypatch, rms, width, override, show_direction,
):
    figure, names = _figure(monkeypatch, rms, width, override, show_direction)
    original = _raw(figure)
    original["layout"].update(uirevision="keep", showlegend=False)
    original["layout"]["xaxis"]["range"] = [0.25, 1.5]
    original["layout"]["yaxis"]["range"] = [0.5, -0.5]
    original["data"][1]["visible"] = "legendonly"
    current = copy.deepcopy(original)
    patch = slice_text_patch(current, "en").to_plotly_json()
    bindings = current["layout"]["meta"]["slice_text_bindings"]
    allowed = {tuple(binding["path"]) for binding in bindings}
    assert all(tuple(op["location"]) in allowed for op in patch["operations"])
    assert all(op["location"][-1] in ("text", "hovertemplate", "name") for op in patch["operations"])
    _apply(current, patch)
    # Every change, including in the EN state, is limited to a bound text property.
    restored = copy.deepcopy(current)
    for path in allowed:
        left, right = restored, original
        for part in path[:-1]:
            left, right = left[part], right[part]
        left[path[-1]] = right[path[-1]]
    assert restored == original
    annotations = [a["text"] for a in current["layout"]["annotations"]]
    assert any("Observed" in text for text in annotations)
    assert any("Model" in text for text in annotations)
    assert any("Period, s" == text for text in annotations)
    assert ("Δlg ρ<sub>a</sub>" in annotations) == (not rms)
    if override and show_direction:
        assert f"<b>{override}</b>" in annotations
    if show_direction and override is None:
        assert "<b>W</b>" in annotations and "<b>E</b>" in annotations
    for trace in current["data"]:
        if trace["type"] == "heatmap":
            assert "Distance:" in trace["hovertemplate"] and "Period:" in trace["hovertemplate"]
        if trace.get("customdata"):
            assert trace["customdata"][0] == "User station / С"
            assert "Distance:" in trace["hovertemplate"]
        if trace.get("name", "").startswith("nRMS"):
            assert trace["name"] in ("nRMS Zxy", "nRMS Zyx", "nRMS Zxx", "nRMS Zyy")
    assert not re.search("[А-Яа-я]", " ".join(annotations)) or (override == "З" and show_direction)
    assert slice_text_patch(current, "en") is no_update
    _apply(current, slice_text_patch(current, "ru").to_plotly_json())
    assert current == original
    renamed = replace(names, labels={key: "Новое пользовательское имя / custom" for key in names.keys.values()})
    first, second = copy.deepcopy(original), copy.deepcopy(original)
    _apply(first, station_label_patch(first, renamed).to_plotly_json())
    _apply(first, slice_text_patch(first, "en").to_plotly_json())
    _apply(second, slice_text_patch(second, "en").to_plotly_json())
    _apply(second, station_label_patch(second, renamed).to_plotly_json())
    assert first == second


def _container(raw, wrapped):
    graph = {"props": {"id": "pseudo-section-graph", "figure": raw}}
    return {"props": {"children": [graph, {"props": {"children": "Warning"}}]}} if wrapped else graph


@pytest.mark.parametrize("wrapped", [False, True])
def test_dash_switch_and_late_results_never_build(monkeypatch, wrapped):
    from mtvis import app as application
    figure, _ = _figure(monkeypatch)
    raw = _raw(figure)
    english = go.Figure(raw)
    localize_slice_figure(english, "en")
    def forbidden(*args, **kwargs):
        pytest.fail("Language change invoked pseudosection construction")
    monkeypatch.setattr(plotting, "create_multiple_pseudo_sections_plotly", forbidden)
    monkeypatch.setattr(plotting, "_resolve_aligned_profile_context", forbidden)
    app = application.app
    dependencies = app.server.test_client().get("/_dash-dependencies").get_json()
    outputs = [spec["output"] for spec in dependencies]
    assert len(outputs) == len(set(outputs))
    owners = [(key, spec) for key, spec in app.callback_map.items()
              if spec.get("no_output") and {"id": "pseudo-section-container", "property": "children"} in spec["inputs"]]
    assert len(owners) == 1
    key, _ = owners[0]
    assert all({"id": "pseudo-section-graph", "property": "figure"} not in spec["inputs"]
               for spec in dependencies)
    heavy = next(spec for key, spec in app.callback_map.items() if "pseudo-section-container.children" in key)
    assert {"id": "ui-language", "property": "value"} not in heavy["inputs"]
    assert {"id": "ui-language", "property": "value"} in heavy["state"]
    for locale, trigger, live in [
        ("en", "ui-language.value", raw), ("ru", "ui-language.value", _raw(english)),
        # A late RU result must be read from the container even when live State is EN or absent.
        ("en", "pseudo-section-container.children", _raw(english)),
        ("en", "pseudo-section-container.children", None),
    ]:
        response = app.server.test_client().post("/_dash-update-component", json={
            "output": key,
            "outputs": [],
            "inputs": [{"id": "ui-language", "property": "value", "value": locale},
                       {"id": "pseudo-section-container", "property": "children", "value": _container(raw, wrapped)}],
            "state": [{"id": "pseudo-section-graph", "property": "figure", "value": live}],
            "changedPropIds": [trigger],
        })
        assert response.status_code == 200
        result = copy.deepcopy(raw if trigger.endswith("children") else live)
        _apply(result, response.get_json()["sideUpdate"]["pseudo-section-graph"]["figure"])
        expected = go.Figure(raw)
        localize_slice_figure(expected, locale)
        assert result == _raw(expected)


@pytest.mark.parametrize("status", ["", "Warning"])
@pytest.mark.parametrize("locale", ["en", "ru"])
def test_new_build_uses_language_state(monkeypatch, status, locale):
    from mtvis import app as application
    from mtvis.callbacks import analysis_callbacks
    figure, _ = _figure(monkeypatch)
    spec = next(spec for key, spec in application.app.callback_map.items()
                if "pseudo-section-container.children" in key)
    callback = spec["callback"].__wrapped__
    monkeypatch.setattr(plotting, "create_multiple_pseudo_sections_plotly", lambda **kw: (figure, status))
    monkeypatch.setattr(analysis_callbacks, "ctx", SimpleNamespace(triggered_prop_ids={"pseudo-section-request.data": 1}))
    monkeypatch.setattr(application.runtime, "model_data", object())
    monkeypatch.setattr(application.runtime, "obs_data", object())
    values = dict.fromkeys(inspect.signature(callback).parameters)
    values.update(request={"reasons": ["create-pseudo-section-button.n_clicks"]}, locale=locale,
                  rho_scale="Rainbow", phase_scale="Rainbow", residual_scale="Blue-White-Red")
    result = callback(**values)
    graph = result[0].children[0] if status else result[0]
    assert graph.id == "pseudo-section-graph"
    assert any(a.text.replace("<br>", " ") == translate("pseudo.figure.observed", locale)
               for a in graph.figure.layout.annotations)
    assert slice_text_patch(_raw(graph.figure), locale) is no_update


@pytest.mark.parametrize("empty", [None, {}, {"data": [], "layout": {}}, {"props": {"children": "Error"}}])
def test_missing_or_empty_figures_do_not_patch(empty):
    assert slice_text_patch(empty, "en") is no_update


def test_empty_container_discards_stale_live_figure(monkeypatch):
    from mtvis import app as application
    from mtvis.callbacks import localization_callbacks
    figure, _ = _figure(monkeypatch)
    callback = next(spec["callback"].__wrapped__ for spec in application.app.callback_map.values()
                    if spec.get("no_output") and {"id": "pseudo-section-container", "property": "children"} in spec["inputs"])
    monkeypatch.setattr(localization_callbacks, "ctx", SimpleNamespace(
        triggered_prop_ids={"pseudo-section-container.children": 1}))
    monkeypatch.setattr(localization_callbacks, "set_props", lambda *a: pytest.fail("Patched an absent graph"))
    assert callback("en", None, _raw(figure)) is None
    assert callback("en", {"props": {"children": "Error"}}, _raw(figure)) is None
