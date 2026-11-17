import copy
import inspect
import json
from types import SimpleNamespace

import plotly.graph_objects as go
from plotly.utils import PlotlyJSONEncoder
import pytest
from dash import no_update

from mtvis import sections_plotting as plotting
from mtvis.femtic_station_metadata import StationNames, station_label_patch
from mtvis.i18n import translate
from mtvis.slice_i18n import localize_slice_figure, slice_text_patch


def _apply(value, patch):
    for operation in patch["operations"]:
        assert operation["operation"] == "Assign"
        node = value
        for part in operation["location"][:-1]:
            node = node[part]
        node[operation["location"][-1]] = operation["params"]["value"]


def _figure(monkeypatch, compact=False, override=None):
    figure = go.Figure(go.Heatmap(z=[[1, 2]], x=[0, 1, 2], y=[0, 1],
                                 zmin=1, zmax=2, text=[[10, 100]],
                                 hovertemplate="%{customdata:.3~r}" if compact else "%{text}"))
    figure.add_trace(go.Scatter(x=[1], y=[0], name="Пункты МТЗ", customdata=["User station"],
                               visible="legendonly"))
    names = StationNames(source="test", labels={})
    names.bind_keys(figure, ["data", 1, "customdata"], ["key"], ["User station"])
    figure.update_layout(xaxis_title="Расстояние, км", yaxis_title="Глубина, км", uirevision="fixed")
    monkeypatch.setattr(plotting, "_create_profile_heatmap_figure", lambda **kw: (figure, "ok"))
    monkeypatch.setattr(plotting, "_heatmap_profile_end_labels", lambda *a: (override or "З", "В"))
    result, _ = plotting.create_profile_heatmap_plotly(color_range=[10, 100], direction_left=override)
    return result


@pytest.mark.parametrize("compact", [False, True])
@pytest.mark.parametrize("override", [None, "З", "My end"])
def test_text_roundtrip_and_station_patch_commute(monkeypatch, compact, override):
    figure = _figure(monkeypatch, compact, override)
    localize_slice_figure(figure, "ru")
    original = json.loads(json.dumps(figure, cls=PlotlyJSONEncoder))
    current = copy.deepcopy(original)
    current["layout"]["xaxis"]["range"] = [0.25, 1.5]
    before = copy.deepcopy(current)
    english = slice_text_patch(current, "en").to_plotly_json()
    allowed = {tuple(binding["path"]) for binding in original["layout"]["meta"]["slice_text_bindings"]}
    assert all(tuple(op["location"]) in allowed for op in english["operations"])
    _apply(current, english)
    assert current["layout"]["xaxis"]["title"]["text"] == "Distance, km"
    assert current["layout"]["annotations"][0]["text"] == f"<b>{override or 'W'}</b>"
    assert current["layout"]["annotations"][1]["text"] == "<b>E</b>"
    assert current["data"][1]["customdata"] == ["User station"]
    assert current["data"][1]["name"] == translate("points", "en")
    assert current["data"][0]["hovertemplate"].endswith("Ohm·m<extra></extra>")
    assert ("%{customdata:.3~r}" in current["data"][0]["hovertemplate"]) == compact
    assert slice_text_patch(current, "en") is no_update
    _apply(current, slice_text_patch(current, "ru").to_plotly_json())
    assert current == before  # Arrays, zoom, style, meta, visibility and ordering.
    names = StationNames(source="test", labels={"key": "Новое имя / custom"})
    first, second = copy.deepcopy(before), copy.deepcopy(before)
    _apply(first, station_label_patch(first, names).to_plotly_json())
    _apply(first, slice_text_patch(first, "en").to_plotly_json())
    _apply(second, slice_text_patch(second, "en").to_plotly_json())
    _apply(second, station_label_patch(second, names).to_plotly_json())
    assert first == second
    assert first["data"][1]["customdata"] == ["Новое имя / custom"]


def test_dash_language_and_late_results_are_text_only(monkeypatch):
    from mtvis import app as application
    figure = _figure(monkeypatch)
    localize_slice_figure(figure, "ru")
    raw = json.loads(json.dumps(figure, cls=PlotlyJSONEncoder))
    def forbidden(*args, **kwargs):
        pytest.fail("Language invoked section construction")
    monkeypatch.setattr(plotting, "create_profile_heatmap_plotly", forbidden)
    monkeypatch.setattr(plotting, "_create_profile_heatmap_figure", forbidden)
    app = application.app
    owners = [(key, spec) for key, spec in app.callback_map.items()
              if spec.get("no_output") and {"id": "profile-heatmap-container", "property": "children"} in spec["inputs"]]
    assert len(owners) == 1
    key, _ = owners[0]
    heavy = next(spec for key, spec in app.callback_map.items() if "profile-heatmap-container.children" in key)
    assert {"id": "ui-language", "property": "value"} not in heavy["inputs"]
    assert {"id": "ui-language", "property": "value"} in heavy["state"]
    assert all({"id": "profile-heatmap-graph", "property": "figure"} not in spec["inputs"]
               for spec in app.callback_map.values())
    container = {"props": {"children": [{"props": {"id": "profile-heatmap-graph", "figure": raw}}]}}
    for locale, trigger in [("en", "ui-language.value"), ("ru", "ui-language.value"),
                            ("en", "profile-heatmap-container.children")]:
        response = app.server.test_client().post("/_dash-update-component", json={
            "output": key,
            "outputs": [],
            "inputs": [{"id": "ui-language", "property": "value", "value": locale},
                       {"id": "profile-heatmap-container", "property": "children", "value": container}],
            "state": [{"id": "profile-heatmap-graph", "property": "figure", "value": raw}],
            "changedPropIds": [trigger],
        })
        assert response.status_code in (200, 204)
        if locale == "en":
            patch = response.get_json()["sideUpdate"]["profile-heatmap-graph"]["figure"]
            assert all(op["location"][-1] in ("text", "name", "hovertemplate") for op in patch["operations"])
        else:
            assert response.get_json() is None or not response.get_json().get("response")
    assert slice_text_patch(None, "en") is no_update
    assert slice_text_patch({}, "en") is no_update


def test_new_build_uses_language_state(monkeypatch):
    from mtvis import app as application
    figure = _figure(monkeypatch)
    spec = next(spec for key, spec in application.app.callback_map.items()
                if "profile-heatmap-container.children" in key)
    callback = spec["callback"].__wrapped__
    # Exercise the actual callback, replacing only the costly plot dependency.
    monkeypatch.setattr(plotting, "_create_profile_heatmap_figure", lambda **kw: (figure, "ok"))
    from mtvis.callbacks import analysis_callbacks
    monkeypatch.setattr(analysis_callbacks, "ctx", SimpleNamespace(triggered_prop_ids={"create-profile-heatmap-button.n_clicks": 1}))
    monkeypatch.setattr(application.runtime, "cache_dataset", object())
    values = dict.fromkeys(inspect.signature(callback).parameters)
    values.update(n_clicks=1, locale="en", cmap_name="logS", raster_width=100, raster_height=100)
    result = callback(**values)
    graph = result[0].children[0]
    assert graph.figure.layout.yaxis.title.text == "Depth, km"
    assert graph.figure.data[1].name == translate("points", "en")
