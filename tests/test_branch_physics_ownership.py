import copy
from types import SimpleNamespace

import numpy as np
import pytest
from dash import no_update
from dash._utils import stringify_id

from mtvis.callbacks import model_building_callbacks as callbacks
from test_branch_data_ownership import (
    _export, _hash, _install_source, _dhexa_status, _invoke, _named, _prepare_values,
    _recommend_and_plan, _replace_cell, _use_pre_skin_depth_formula, app,
)
from test_main_layout import _find_component_by_id


def _preview(values):
    values = values.copy()
    c = _named("build_preview_model_store")
    for dep in c["inputs"] + c["state"]:
        if dep["id"] not in values:
            component = _find_component_by_id(app.layout, dep["id"])
            values[dep["id"]] = getattr(component, dep["property"], None)
    return _invoke("build_preview_model_store", values)


def test_default_preview_matches_pre_phase_b_capture(monkeypatch):
    _use_pre_skin_depth_formula(monkeypatch)
    values = _prepare_values()
    _recommend_and_plan(values)
    # Captured from production immediately before the Phase-B edits.
    assert _hash(_preview(values)) == "e8f0ed666055b87cdad8ea74c2f360b349cb21cb9b51cd2b8dc46f58777ae9ea"


@pytest.mark.parametrize("branch", ["regular", "dhexa"])
@pytest.mark.parametrize("field,value", [("initial-resistivity", 200.), ("depth-factor", 8.)])
def test_bidirectional_physics_recommendations_geometry_exports_and_freshness(monkeypatch, tmp_path, branch, field, value):
    _install_source(monkeypatch)
    values = _prepare_values()
    values.update({"dhexa-initial-resistivity": 500., "dhexa-depth-factor": 6.})
    before = copy.deepcopy(_recommend_and_plan(values))
    preview = _preview(values)
    modem, _ = _export("modem", values, monkeypatch)
    regular, _ = _export("regular", values, monkeypatch)
    dhexa, generated = _export("dhexa", values, monkeypatch)
    values["dhexa-generated-metrics-store"] = generated[2]
    freshness = _dhexa_status(values)
    assert "stale" not in freshness
    sibling = "dhexa" if branch == "regular" else "regular"
    sibling_controls = {f: values[f"{sibling}-{f}"] for f in ("initial-resistivity", "depth-factor")}
    values[f"{branch}-{field}"] = value
    after = _recommend_and_plan(values)
    new_preview = _preview(values)
    new_modem, _ = _export("modem", values, monkeypatch)
    new_regular, _ = _export("regular", values, monkeypatch)
    new_dhexa, _ = _export("dhexa", values, monkeypatch)
    assert sibling_controls == {f: values[f"{sibling}-{f}"] for f in sibling_controls}
    owner = 0 if branch == "regular" else 1
    assert before[owner]["target_depth_m"] != after[owner]["target_depth_m"]
    if field == "initial-resistivity":
        assert before[owner]["target_padding_each_side_m"] != after[owner]["target_padding_each_side_m"]
    else:
        assert before[owner]["target_padding_each_side_m"] == after[owner]["target_padding_each_side_m"]
        assert before[owner]["vertical_count"] != after[owner]["vertical_count"]
    executable = tmp_path / "makeDHexaMesh.exe"
    executable.write_bytes(b"fingerprint-only")
    fingerprint = lambda files: callbacks._dhexa_geometry_fingerprint(files, executable)
    if branch == "regular":
        assert before[1:] == after[1:]
        assert dhexa == new_dhexa
        assert fingerprint(dhexa) == fingerprint(new_dhexa)
        assert freshness == _dhexa_status(values)
        assert preview != new_preview
        assert modem["model.ws"] != new_modem["model.ws"]
        assert regular["meshgen.inp"] != new_regular["meshgen.inp"]
    else:
        assert before[0] == after[0]
        assert preview == new_preview
        assert modem == new_modem
        assert regular == new_regular
        assert before[2] != after[2]
        assert dhexa["meshgen.inp"] != new_dhexa["meshgen.inp"]
        assert fingerprint(dhexa) != fingerprint(new_dhexa)
        assert "stale" in _dhexa_status(values)
    expected_rho = values["dhexa-initial-resistivity"]
    assert f"INITIAL_RESISTIVITY\n{expected_rho:g}" in new_dhexa["meshgen.inp"]


@pytest.mark.parametrize("mode,expected", [("both", 12), ("rho_xy", 12), ("rho_yx", 12), ("rho_eff", no_update)])
def test_shared_apparent_rho_event_preserves_old_mode_behavior(mode, expected):
    values = _prepare_values()
    values.update({"regular-initial-resistivity": 100., "dhexa-initial-resistivity": 500.,
                   "ws-rho-mode-select": mode})
    result = _invoke("update_apparent_rho_figure", values)
    assert result[1] == result[2] == expected
    c = _named("update_apparent_rho_figure")
    assert [o.component_id for o in c["output"][1:]] == [
        "regular-initial-resistivity", "dhexa-initial-resistivity",
    ]
    assert {d["id"] for d in c["inputs"] + c["state"]} == {
        "edi-stations-store", "ws-rho-mode-select",
    }
    assert _invoke("update_apparent_rho_figure", {"ws-rho-mode-select": mode})[1:] == (no_update, no_update)


@pytest.mark.parametrize("branch", ["regular", "dhexa"])
def test_rho_ref_clamps_physics_but_preserves_actual_material(monkeypatch, branch):
    _install_source(monkeypatch)
    values = _prepare_values()
    values[f"{branch}-initial-resistivity"] = 0.25
    recs = _recommend_and_plan(values)
    rec = recs[0 if branch == "regular" else 1]
    pmax = 503.292121 * np.sqrt(values[f"{branch}-period-max"])
    assert rec["target_depth_m"] == pytest.approx(values[f"{branch}-depth-factor"] * pmax)
    assert rec["target_padding_each_side_m"] == pytest.approx(3 * pmax)
    pmin = 503.292121 * np.sqrt(values[f"{branch}-period-min"])
    assert rec["vertical_first"] == max(round(min(pmin, 1000.) / 5), 1)
    assert rec["initial_resistivity"] == 0.25
    files, _ = _export(branch, values, monkeypatch)
    assert "INITIAL_RESISTIVITY\n0.25" in files["meshgen.inp"]
    if branch == "regular":
        import inspect
        body = _named("generate_ws_model_callback")["callback"].__wrapped__
        serializer = inspect.getclosurevars(body).nonlocals["modem_ws_model_to_string"]
        def serialize(**kwargs):
            assert np.all(kwargs["res_model"] == 0.25)
            return serializer(**kwargs)
        _replace_cell(monkeypatch, body, "modem_ws_model_to_string", serialize)
        modem, _ = _export("modem", values, monkeypatch)
        assert modem["model.ws"]


def test_material_change_below_rho_ref_clamp_still_invalidates_dhexa(monkeypatch, tmp_path):
    _install_source(monkeypatch)
    values = _prepare_values()
    values["dhexa-initial-resistivity"] = 0.25
    before = _recommend_and_plan(values)
    files, result = _export("dhexa", values, monkeypatch)
    values["dhexa-generated-metrics-store"] = result[2]
    assert "stale" not in _dhexa_status(values)
    values["dhexa-initial-resistivity"] = 0.5
    after = _recommend_and_plan(values)
    assert before[2] == after[2]
    assert before[1]["rho_ref"] == after[1]["rho_ref"] == 1.
    assert "stale" in _dhexa_status(values)
    updated, result = _export("dhexa", values, monkeypatch)
    executable = tmp_path / "makeDHexaMesh.exe"
    executable.write_bytes(b"fingerprint-only")
    assert callbacks._dhexa_geometry_fingerprint(files, executable) != callbacks._dhexa_geometry_fingerprint(updated, executable)
    values["dhexa-generated-metrics-store"] = result[2]
    assert "stale" not in _dhexa_status(values)


@pytest.mark.parametrize("kind,trigger", [("edi", "edi-upload"), ("modem_dat", "model-building-dat-upload")])
def test_import_replacement_uses_source_rho_and_private_depth_factors(monkeypatch, kind, trigger):
    _install_source(monkeypatch)
    values = _prepare_values()
    values.update({"edi-basemap-style": "open-street-map", "edi-station-label-mode": "no_labels",
                   "regular-initial-resistivity": 200., "dhexa-initial-resistivity": 500.,
                   "regular-depth-factor": 4., "dhexa-depth-factor": 6.})
    monkeypatch.setattr(callbacks, "callback_context", SimpleNamespace(triggered_id=trigger))
    c = _named("import_model_building_data_callback")
    for _ in range(2):
        result = _invoke("import_model_building_data_callback", values)
        assert len(result) == len(c["output"])
        values.update({o.component_id: v for o, v in zip(c["output"], result, strict=True)})
        assert values["regular-initial-resistivity"] == values["dhexa-initial-resistivity"] == 100.
        assert values["regular-depth-factor"] == 4. and values["dhexa-depth-factor"] == 6.
        assert values["ws-vertical-blocks-store"] != values["dhexa-vertical-blocks-store"]
        before = _recommend_and_plan(values)
        assert before[1]["target_depth_m"] == pytest.approx(before[0]["target_depth_m"] * 1.5)
        values["regular-initial-resistivity"] = 300.
        assert _recommend_and_plan(values)[1:] == before[1:]


def test_callback_graph_has_private_physics_through_intermediate_stores():
    targets = {
        "regular": ["update_regular_recommendations", "recalc_rho_dependent_recommendations",
                    "build_preview_model_store", "generate_ws_model_callback", "generate_regular_femtic_mesh_callback"],
        "dhexa": ["update_dhexa_recommendations", "recalc_dhexa_vertical_recommendations",
                  "update_dhexa_plan", "update_active_dhexa_plan", "generate_dhexa_femtic_mesh_callback",
                  "update_dhexa_actual_metrics"],
    }
    writers = {}
    for c in app.callback_map.values():
        outputs = c.get("output", [])
        for output in outputs if isinstance(outputs, list) else [outputs]:
            writers.setdefault((stringify_id(output.component_id), output.component_property), []).append(c)
        assert not any(stringify_id(d["id"]) in {"ws-initial-resistivity", "ws-depth-factor"}
                       for d in c["inputs"] + c["state"])
    for branch, names in targets.items():
        sibling = "dhexa" if branch == "regular" else "regular"
        forbidden = {f"{sibling}-initial-resistivity", f"{sibling}-depth-factor"}
        for name in names:
            pending, seen = [_named(name)], set()
            while pending:
                c = pending.pop()
                if id(c) in seen:
                    continue
                seen.add(id(c))
                for dep in c["inputs"] + c["state"]:
                    key = stringify_id(dep["id"])
                    assert key not in forbidden, (name, dep)
                    if key in {"edi-stations-store", "model-building-meta-store",
                               "regular-origin-easting", "regular-origin-northing",
                               "source-topography-store", "source-topography-meta-store",
                               "topography-grid-store", "topography-meta-store"}:
                        continue
                    if name == "update_dhexa_actual_metrics" and key == "ws-preview-model-store":
                        continue  # Existing comparison display, excluded from stale predicate.
                    for writer in writers.get((key, dep["property"]), []):
                        writer_name = writer["callback"].__wrapped__.__name__ if writer.get("callback") else ""
                        if writer_name in {"import_model_building_data_callback", "update_apparent_rho_figure"}:
                            continue  # Explicit source initialization/recommendation boundary.
                        pending.append(writer)


def test_physical_controls_are_private_equivalent_and_allow_six():
    for field in ("initial-resistivity", "depth-factor"):
        r = _find_component_by_id(app.layout, f"regular-{field}").to_plotly_json()["props"].copy()
        d = _find_component_by_id(app.layout, f"dhexa-{field}").to_plotly_json()["props"].copy()
        r.pop("id"); d.pop("id")
        assert r == d
    assert "6" in {item["value"] for item in d["data"]}
    assert _find_component_by_id(app.layout, "ws-initial-resistivity") is None
    assert _find_component_by_id(app.layout, "ws-depth-factor") is None
