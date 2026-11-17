import json
import subprocess
import sys

import pytest

from mtvis import vtk_render
from mtvis.callbacks.localization_callbacks import register_localization_callbacks
from mtvis.i18n import message, translate
from mtvis.visualization_i18n import bound_text
from test_visualization_dynamic_i18n import _bound_nodes, _raw
from test_visualization_loading import _LoadApp
from tools.check_localization_coverage import ROOT, REVIEW, source_messages, signature


def _present(app, source, locale, trigger="ui-language.value"):
    response = app.server.test_client().post("/_dash-update-component", json={
        "output": "vtk-status-message.children",
        "outputs": {"id": "vtk-status-message", "property": "children"},
        "inputs": [{"id": "vtk-status-source", "property": "data", "value": source},
                   {"id": "ui-language", "property": "value", "value": locale}],
        "state": [], "changedPropIds": [trigger],
    })
    assert response.status_code == 200, response.get_data(as_text=True)
    assert set(response.get_json()["response"]) == {"vtk-status-message"}
    return response.get_json()["response"]["vtk-status-message"]["children"]


def test_no_model_first_visible_message_is_selected_language_and_switch_never_builds(monkeypatch):
    harness = _LoadApp()
    register_localization_callbacks(harness.app)
    before = harness.runtime.get_runtime_state()
    response = harness.call("vtk-viewer.children", {
        ("use-profile-cut", "value"): [], ("invert-profile-cut", "value"): [],
        ("show-stations", "value"): [],
    }, "loaded-data-version.data")
    assert response.status_code == 200, response.get_data(as_text=True)
    outputs = response.get_json()["response"]
    # The build response transports untranslated text only in a non-visible Store.
    assert "vtk-status-message" not in outputs
    source = outputs["vtk-status-source"]["data"]
    assert _bound_nodes(source)[0]["children"] == translate("vis.status.no_model", "ru")
    assert outputs["vtk-viewer"]["children"] == []

    def forbidden(*args, **kwargs):
        pytest.fail("Message localization invoked loading, VTK or camera work")

    monkeypatch.setattr(vtk_render, "create_vtk_visualization", forbidden)
    monkeypatch.setattr(harness.runtime, "decode_uploaded_text", forbidden)
    for locale, trigger in [("en", "vtk-status-source.data"), ("ru", "ui-language.value"),
                            ("en", "ui-language.value"), ("en", "vtk-status-source.data")]:
        shown = _present(harness.app, source, locale, trigger)
        assert _bound_nodes(shown)[0]["children"] == translate("vis.status.no_model", locale)
        assert shown[0]["props"]["style"] == source[0]["props"]["style"]
    assert len(harness.vtk_calls) == 1
    assert harness.runtime.get_runtime_state() == before


@pytest.mark.parametrize("key,params", [
    ("vis.status.empty_intervals", {}),
    ("vis.status.missing_field", {"field": "Мой field / ρ"}),
    ("vis.status.error", {"error": "literal error / файл.vtk"}),
])
def test_related_statuses_use_current_locale_and_preserve_literal_details(key, params):
    from mtvis.app import app
    source = _raw([bound_text(message(key, **params), "status-test")])
    for locale in ("en", "ru", "en"):
        shown = _present(app, source, locale, "vtk-status-source.data")
        assert _bound_nodes(shown)[0]["children"] == translate(key, locale, **params)
        for value in params.values():
            assert value in _bound_nodes(shown)[0]["children"]


def test_renderer_error_wrapper_keeps_literal_traceback():
    from mtvis.app import app
    # Invalid input fails before any VTK traversal or numerical calculation.
    payload = vtk_render.create_vtk_visualization(object())
    source = _raw(payload["status_children"])
    shown = _present(app, source, "en", "vtk-status-source.data")
    assert _bound_nodes(shown)[0]["children"].startswith("Error: ")
    assert shown[1] == source[1]


def test_interval_error_language_switch_does_not_write_filter_or_styles(monkeypatch):
    harness = _LoadApp()
    def forbidden(*args, **kwargs):
        pytest.fail("Validation text triggered VTK")
    monkeypatch.setattr(vtk_render, "create_vtk_visualization", forbidden)
    values = {
        ("rho-interval-0-enabled", "value"): ["show"],
        ("rho-interval-0-min", "value"): 5,
        ("rho-interval-0-max", "value"): 2,
        ("rho-intervals-store", "data"): [[10, 20]],
    }
    first = harness.call("rho-intervals-store.data", {**values, ("ui-language", "value"): "en"},
                         "rho-interval-0-max.value")
    assert first.status_code == 200
    assert first.get_json()["response"]["rho-interval-0-max"]["error"] == "to ≤ from"
    for locale, expected in (("en", "to ≤ from"), ("ru", "до ≤ от"), ("en", "to ≤ from")):
        response = harness.call("rho-intervals-store.data", {**values, ("ui-language", "value"): locale},
                                "ui-language.value")
        assert response.status_code == 200
        result = response.get_json()["response"]
        assert result["rho-interval-0-max"] == {"error": expected}
        assert all(set(props) == {"error"} for props in result.values())
    assert not harness.vtk_calls


def test_status_has_one_display_owner_and_locale_never_reaches_renderer():
    from mtvis.app import app
    owners = [spec for spec in app.callback_map.values() if str(spec["output"]) == "vtk-status-message.children"]
    assert len(owners) == 1
    assert owners[0]["inputs"] == [{"id": "vtk-status-source", "property": "data"},
                                   {"id": "ui-language", "property": "value"}]
    renderer = next(spec for key, spec in app.callback_map.items() if "vtk-viewer.children" in key)
    assert {"id": "ui-language", "property": "value"} not in renderer["inputs"]
    assert any(out.component_id == "vtk-status-source" and out.component_property == "data"
               for out in renderer["output"])


def test_reviewed_message_coverage():
    result = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "tools/check_localization_coverage.py")],
                            cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stdout + result.stderr
    rows = json.loads(REVIEW.read_text(encoding="utf-8"))
    assert len({signature(row) for row in rows}) == len(rows)
    assert all(row.get("classification") and row.get("reason") for row in rows)


def test_source_guard_finds_new_conditional_message_and_ignores_logs(tmp_path, monkeypatch):
    import tools.check_localization_coverage as checker
    path = tmp_path / "conditional.py"
    path.write_text('def show(data):\n    """Русская документация."""\n'
                    '    logger.info("Внутренний журнал")\n'
                    '    if data is None:\n        return "Новая ошибка для пользователя"\n', encoding="utf-8")
    monkeypatch.setattr(checker, "ROOT", tmp_path)
    rows = source_messages(path)
    assert [(row["function"], row["text"]) for row in rows] == [("show", "Новая ошибка для пользователя")]
