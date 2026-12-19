import base64
import copy
import hashlib
import inspect
import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest
from dash import no_update

from mtvis.app import app
from mtvis.callbacks import model_building_callbacks as callbacks
from mtvis.femtic_export import build_femtic_observe_data_from_stations
from mtvis.io_parsers import build_modem_data_from_stations, read_modem_content
from mtvis import model_building_helpers
from mtvis.model_building_helpers import (
    _recommend_ws_parameters, stations_to_store_payload,
)
from mtvis.mt_data_structures import (
    Component, ComponentData, FrequencyData, MTDataset, StationData,
    MU0,
)
from test_main_layout import _find_component_by_id


DATA_FIELDS = {
    "period-min": "value", "period-max": "value",
    "periods-per-decade": "value", "impedance-mode": "value",
    "include-tipper": "checked", "impedance-error-value": "value",
    "tipper-error-value": "value", "use-error-floor": "checked",
    "use-error-ceil": "checked",
}
DEFAULT_CONFIG = {
    "period-min": 0.1, "period-max": 1000.0, "periods-per-decade": 5.0,
    "impedance-mode": "full", "include-tipper": True,
    "impedance-error-value": 0.05, "tipper-error-value": 0.02,
    "use-error-floor": True, "use-error-ceil": False,
}


def _named(name, application=app):
    return next(
        c for c in application.callback_map.values()
        if c.get("callback") and c["callback"].__wrapped__.__name__ == name
    )


def _invoke(name, values, application=app):
    c = _named(name, application)
    args = [values.get((d["id"], d["property"]), values.get(d["id"])) for d in c["inputs"] + c["state"]]
    return c["callback"].__wrapped__(*args)


def _dhexa_status(values):
    status = _invoke("update_dhexa_actual_metrics", values)
    return status.to_plotly_json()["props"]["data-i18n-presentation"]["en"][0]


def _source():
    stations = []
    for index, (name, periods, components) in enumerate([
        ("ALL", (0.001, 0.1, 1., 10., 100., 1000.), tuple(Component)),
        ("SHORT", (0.001, 0.1, 1.), (Component.ZXY, Component.ZYX)),
        ("TIPPER", (10., 100., 1000.), (Component.TX, Component.TY)),
        ("DIAGONALS", (0.001, 0.1, 1., 10., 100., 1000.), (Component.ZXX, Component.ZYY)),
    ]):
        frequencies = []
        for period in periods:
            data = FrequencyData(period=period)
            for component in components:
                scale = 0.1 if component in (Component.TX, Component.TY) else 4.0
                setattr(data, component.value.lower(), ComponentData(
                    period, component, scale * (index + 1), scale / 2, 0.04,
                ))
            frequencies.append(data)
        stations.append(StationData(
            name=name, lat=24.8 + (index // 2) * 0.05,
            lon=92.8 + (index % 2) * 0.05, x=(index % 2) * 5000.,
            y=(index // 2) * 5000., z=0., frequencies=frequencies,
        ))
    return MTDataset(stations=stations, metadata={
        "wave_sign_impedance": "-", "wave_sign_tipper": "+",
        "wave_sign_magnetic": "-", "impedance_units_internal": "[mV/km]/[nT]",
    })


def _replace_cell(monkeypatch, function, name, replacement):
    original = inspect.getclosurevars(function).nonlocals[name]
    cell = next(c for c in function.__closure__ if c.cell_contents is original)
    monkeypatch.setattr(cell, "cell_contents", replacement)


def _prepare_values(application=app):
    dataset = _source()
    # Match the EDI projection performed by production import and export.
    from mtvis.io_parsers import project_stations_to_model_xy_m
    projected = project_stations_to_model_xy_m(dataset.stations)
    for station, east, north in zip(dataset.stations, projected["east"], projected["north"]):
        station.x, station.y = float(east), float(north)
    p = _recommend_ws_parameters(dataset.stations)
    values = {
        "edi-upload": "data:application/octet-stream;base64," + base64.b64encode(b"active EDI test source").decode(),
        ("edi-upload", "filename"): ["test.edi"],
        "model-building-dat-upload": "data:application/octet-stream;base64," + base64.b64encode(b"active DAT test source").decode(),
        ("model-building-dat-upload", "filename"): ["test.dat"],
        "edi-stations-store": stations_to_store_payload(dataset.stations),
        "model-building-meta-store": {"short_period_pd_q10": 1000., "source_revision": "test-source"},
        "model-building-source-kind": {"kind": "edi"},
        "regular-initial-resistivity": 100., "regular-depth-factor": 4.,
        "dhexa-initial-resistivity": 100., "dhexa-depth-factor": 4.,
        "ws-cells-between-points": 5.,
        "regular-origin-easting": p["local_origin_east"], "regular-origin-northing": p["local_origin_north"],
        "dhexa-origin-easting": p["local_origin_east"], "dhexa-origin-northing": p["local_origin_north"],
        "ws-generate-button": 1, "femtic-generate-button": 1, "dhexa-generate-button": 1,
        "model-export-basename": "parity", "cov-create-enabled": False,
        "regular-use-topography-checkbox": False, "dhexa-use-topography-checkbox": False,
        "regular-topography-decimation": 1, "dhexa-topography-decimation": 1,
        "obs-site-enabled": True,
        "obs-site-active-template-store": {"items": [
            {"length_km": 1., "lh_km": 0.5, "oblateness": 0.},
        ]},
    }
    for branch in ("regular", "dhexa", "dat"):
        values.update({f"{branch}-{key}": value for key, value in DEFAULT_CONFIG.items()})
        values[f"{branch}-include-magnetic"] = True if branch != "dhexa" else False
    for branch in ("femtic", "dhexa"):
        values.update({f"{branch}-topography-max-points": 3,
                       f"{branch}-topography-search-radius": 3., f"{branch}-topography-epsilon": 0.001})
    return values


def _recommend_and_plan(values, application=app, legacy=False):
    if legacy:
        physical = _invoke("update_shared_physical_recommendations", values, application)
        values["shared-physical-recommendations-store"] = physical
        dhexa = _invoke("update_dhexa_reference_parameters", values, application)
        regular = _recommend_ws_parameters(
            _source().stations, cells_between_points=5,
            local_origin_east=values["regular-origin-easting"],
            local_origin_north=values["regular-origin-northing"], physical_recommendations=physical,
        )
        values["dhexa-reference-parameters-store"] = dhexa
    else:
        regular = _invoke("update_regular_recommendations", values, application)
        dhexa = _invoke("update_dhexa_recommendations", values, application)
        values["regular-recommendations-store"] = regular
        values["dhexa-recommendations-store"] = dhexa
    # Production Regular applies its cells-between policy to the private physical targets.
    from mtvis.model_building_helpers import stations_from_store_payload
    regular = _recommend_ws_parameters(
        stations_from_store_payload(values["edi-stations-store"]),
        cells_between_points=values["ws-cells-between-points"],
        local_origin_east=values["regular-origin-easting"], local_origin_north=values["regular-origin-northing"],
        physical_recommendations=regular,
    )
    for axis in ("x", "y"):
        values[f"ws-core-cell-size-{axis}"] = regular[f"core_cell_size_{axis}"]
        values[f"ws-core-count-{axis}"] = regular[f"core_count_base_{axis}"]
        values[f"ws-pad-first-{axis}"] = regular[f"horizontal_pad_first_{axis}"]
        values[f"ws-pad-blocks-{axis}-store"] = regular[f"horizontal_pad_blocks_{axis}"]
    for side, axis in (("n", "x"), ("s", "x"), ("e", "y"), ("w", "y")):
        values[f"ws-margin-{side}-{axis}"] = regular[f"margin_{side}_{axis}"]
    for branch, params in (("ws", regular), ("dhexa", dhexa)):
        values[f"{branch}-vertical-first"] = params["vertical_first"]
        values[f"{branch}-vertical-blocks-store"] = params["vertical_blocks"]
    plan_result = _invoke("update_dhexa_plan", values, application)
    plan = plan_result if legacy else plan_result[0]
    values["dhexa-active-plan-store"] = dict(plan, mode="automatic")
    return regular, dhexa, plan


def _install_source(monkeypatch, application=app, module=callbacks):
    function = _named("generate_ws_model_callback", application)["callback"].__wrapped__
    def reader(**kwargs):
        source = kwargs["source_kind"]
        kind = source.get("kind", "edi") if isinstance(source, dict) else source
        return copy.deepcopy(_source()), 4, [], kind, "EDI" if kind == "edi" else "ModEM .dat"
    _replace_cell(monkeypatch, function, "_read_model_building_source_dataset", reader)


def _capture_package(monkeypatch, module=callbacks):
    captured = []
    def package(files, **kwargs):
        captured.append(copy.deepcopy(files))
        return {
            "download": {"content": "test", "filename": "femtic_model.zip"},
            "file_names": list(files), "actual_final_elements": 100,
            "geometry_reused": False,
            "geometry_fingerprint": module._dhexa_geometry_fingerprint(files, module.MAKE_DHEXA_MESH_EXE),
            "archive_size": 0, "input_sizes": {}, "output_sizes": {},
            **{k: 0. for k in ("elapsed_seconds", "input_write_seconds", "executable_seconds",
                              "postprocessing_seconds", "archive_seconds", "response_preparation_seconds")},
        }
    monkeypatch.setattr(module, "_run_make_dhexa_mesh_package", package)
    return captured


def _export(branch, values, monkeypatch, application=app, module=callbacks, legacy=False):
    if branch == "modem":
        result = _invoke("generate_ws_model_callback", values, application)
        assert result[1] is not no_update
        return {"model.ws": result[0]["content"], "data.dat": result[1]["content"]}, result
    captured = _capture_package(monkeypatch, module)
    if legacy:
        monkeypatch.setattr(module, "callback_context", SimpleNamespace(
            triggered_id="dhexa-generate-button" if branch == "dhexa" else "femtic-generate-button"))
        result = _invoke("generate_femtic_mesh_callback", values, application)
    else:
        result = _invoke(f"generate_{branch}_femtic_mesh_callback", values, application)
    assert len(captured) == 1, str(result)
    return captured[0], result


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _use_pre_skin_depth_formula(monkeypatch):
    def historical_depth(period, resistivity):
        if period is None or resistivity is None:
            return None
        if not (math.isfinite(period) and math.isfinite(resistivity) and period > 0 and resistivity > 0):
            return None
        return math.sqrt(resistivity / ((2.0 * math.pi / period) * MU0))

    monkeypatch.setattr(model_building_helpers, "_skin_depth_m", historical_depth)


def _capture_observe_selection(monkeypatch, application=app, legacy=False):
    name = "generate_femtic_mesh_callback" if legacy else "generate_dhexa_femtic_mesh_callback"
    body = _named(name, application)["callback"].__wrapped__
    if not legacy:
        body = inspect.getclosurevars(body).nonlocals["generate_femtic_mesh_callback"]
        body = inspect.getclosurevars(body).nonlocals["_prepare_femtic_package_inputs"]
    records = []
    def observe(**kwargs):
        result = build_femtic_observe_data_from_stations(**kwargs)
        records.append({"indices": result["station_indices"],
                        "prepared_names": [s.name for s in kwargs["stations"]]})
        return result
    _replace_cell(monkeypatch, body, "build_femtic_observe_data_from_stations", observe)
    return records


@pytest.mark.parametrize("source_kind", ["edi", "modem_dat"])
@pytest.mark.parametrize("historical_formula", [True, False], ids=["historical", "skin_depth"])
@pytest.mark.parametrize("changes", [
    {}, {"impedance-mode": "off_diagonal", "include-tipper": False},
    {"impedance-mode": "none", "include-tipper": True},
    {"use-error-floor": False, "use-error-ceil": True, "impedance-error-value": 0.2},
    {"period-min": 0.001, "period-max": 100., "periods-per-decade": 3., "tipper-error-value": 0.1},
])
def test_pre_phase_a_numerical_parity(monkeypatch, source_kind, changes, historical_formula):
    if historical_formula:
        _use_pre_skin_depth_formula(monkeypatch)
    _install_source(monkeypatch)
    selection = _capture_observe_selection(monkeypatch)
    values = _prepare_values()
    values["model-building-source-kind"] = {"kind": source_kind}
    for branch in ("regular", "dhexa"):
        values.update({f"{branch}-{key}": value for key, value in changes.items()})
    recommendations = _recommend_and_plan(values)
    actual = {"recommendations": _hash(recommendations)}
    for branch in ("modem", "regular", "dhexa"):
        files, _ = _export(branch, values, monkeypatch)
        actual[branch] = {key: _hash(text) for key, text in files.items() if key != "stations.csv"}
    actual["station_selection"] = selection
    baseline = json.loads(Path(__file__).with_name("branch_data_phase_a_baseline.json").read_text(encoding="utf-8"))
    expected = baseline[f"{source_kind}:{_hash(changes)}"]
    if not historical_formula:
        assert actual.pop("recommendations") != expected.pop("recommendations")
        for branch, name in (("modem", "model.ws"), ("regular", "meshgen.inp"), ("dhexa", "meshgen.inp")):
            assert actual[branch].pop(name) != expected[branch].pop(name)
    assert actual == expected


@pytest.mark.parametrize("branch", ["regular", "dhexa"])
@pytest.mark.parametrize("field,value", [
    ("period-min", 0.001), ("period-max", 100.), ("periods-per-decade", 2.),
    ("impedance-mode", "off_diagonal"), ("include-tipper", False),
    ("impedance-error-value", 0.2), ("tipper-error-value", 0.1),
    ("use-error-floor", False), ("use-error-ceil", True),
])
def test_bidirectional_data_isolation(monkeypatch, branch, field, value):
    _install_source(monkeypatch)
    values = _prepare_values()
    before_recs = _recommend_and_plan(values)
    before_modem, _ = _export("modem", values, monkeypatch)
    before_d, _ = _export("dhexa", values, monkeypatch)
    before_config = {k: values[f"dhexa-{k}"] for k in DATA_FIELDS}
    values[f"{branch}-{field}"] = value
    after_recs = _recommend_and_plan(values)
    after_modem, _ = _export("modem", values, monkeypatch)
    after_d, _ = _export("dhexa", values, monkeypatch)
    if branch == "regular":
        assert before_recs[1:] == after_recs[1:]
        assert before_d == after_d
        assert before_config == {k: values[f"dhexa-{k}"] for k in DATA_FIELDS}
    else:
        assert before_recs[0] == after_recs[0]
        assert before_modem == after_modem
    if field in ("period-min", "period-max"):
        assert before_recs[0 if branch == "regular" else 1] != after_recs[0 if branch == "regular" else 1]
    else:
        assert before_recs == after_recs
    # Ceil may be inactive under production floor/ceil semantics; ownership still holds.
    if field not in ("use-error-floor", "use-error-ceil"):
        assert (before_modem["data.dat"] != after_modem["data.dat"] if branch == "regular"
                else before_d["observe.dat"] != after_d["observe.dat"])


def test_actual_callback_dependencies_have_no_cross_branch_data_paths():
    regular_data = {f"regular-{k}" for k in DATA_FIELDS} | {"regular-include-magnetic"}
    dhexa_data = {f"dhexa-{k}" for k in DATA_FIELDS}
    targets = {
        "regular": ["update_regular_recommendations", "recalc_rho_dependent_recommendations",
                    "build_preview_model_store", "generate_ws_model_callback", "generate_regular_femtic_mesh_callback"],
        "dhexa": ["update_dhexa_recommendations", "recalc_dhexa_vertical_recommendations",
                  "update_dhexa_plan", "update_active_dhexa_plan", "generate_dhexa_femtic_mesh_callback"],
    }
    # Walk the actual Input/State graph, including intermediate store/control writers.
    writers = {}
    for c in app.callback_map.values():
        outputs = c.get("output", [])
        for output in outputs if isinstance(outputs, list) else [outputs]:
            writers.setdefault((output.component_id_str(), output.component_property), []).append(c)
    for branch, names in targets.items():
        forbidden = dhexa_data if branch == "regular" else regular_data
        for name in names:
            pending, seen = [_named(name)], set()
            while pending:
                c = pending.pop()
                if id(c) in seen:
                    continue
                seen.add(id(c))
                for dep in c["inputs"] + c["state"]:
                    assert dep["id"] not in forbidden, (name, dep)
                    if dep["id"] in ("edi-stations-store", "model-building-meta-store", "regular-initial-resistivity", "dhexa-initial-resistivity",
                                     "regular-origin-easting", "regular-origin-northing",
                                     "dhexa-origin-easting", "dhexa-origin-northing",
                                     "source-topography-store", "source-topography-meta-store",
                                     "topography-grid-store", "topography-meta-store"):
                        continue  # Source import and the explicitly deferred physical writers.
                    pending.extend(writers.get((dep["id"], dep["property"]), []))
    legacy_ids = {f"dat-{field}" for field in DATA_FIELDS}
    assert not any(d["id"] in legacy_ids for c in app.callback_map.values() for d in c["inputs"] + c["state"] if isinstance(d["id"], str))


def test_branch_data_layout_preserves_controls_and_regular_only_magnetic():
    for field in DATA_FIELDS:
        regular = _find_component_by_id(app.layout, f"regular-{field}")
        dhexa = _find_component_by_id(app.layout, f"dhexa-{field}")
        assert regular is not None and dhexa is not None
        r, d = regular.to_plotly_json()["props"].copy(), dhexa.to_plotly_json()["props"].copy()
        r.pop("id"); d.pop("id")
        assert r == d
    assert _find_component_by_id(app.layout, "regular-include-magnetic") is not None
    assert _find_component_by_id(app.layout, "dhexa-include-magnetic") is None


@pytest.mark.parametrize("kind,disabled", [("edi", False), ("modem_dat", True)])
def test_source_error_control_availability(kind, disabled):
    assert _invoke("update_dat_error_checkbox_availability", {"model-building-source-kind": {"kind": kind}}) == (disabled,) * 4


def test_final_dhexa_sites_follow_final_observe_sections(monkeypatch):
    _install_source(monkeypatch)
    selection = _capture_observe_selection(monkeypatch)
    site_names = []
    original_site = callbacks.build_femtic_obs_site
    def sites(**kwargs):
        site_names.append([s.name for s in kwargs["stations"]])
        return original_site(**kwargs)
    monkeypatch.setattr(callbacks, "build_femtic_obs_site", sites)
    values = _prepare_values()
    _recommend_and_plan(values)
    def selected(files):
        return int(files["obs_site.dat"].splitlines()[0])
    all_files, _ = _export("dhexa", values, monkeypatch)
    values["regular-period-min"] = 10.
    regular_edit, _ = _export("dhexa", values, monkeypatch)
    assert all_files == regular_edit
    values["dhexa-period-min"] = 10.
    long_files, _ = _export("dhexa", values, monkeypatch)
    assert selected(long_files) < selected(all_files)
    values["dhexa-impedance-mode"] = "none"
    tipper_files, _ = _export("dhexa", values, monkeypatch)
    assert selected(tipper_files) == 2
    assert tipper_files["obs_site.dat"] != all_files["obs_site.dat"]
    for trace, names in zip(selection, site_names, strict=True):
        assert names == [name for i, name in enumerate(trace["prepared_names"]) if i in trace["indices"]]
    assert site_names[-1] == ["ALL", "TIPPER"]
    assert len(selection[-1]["indices"]) == 2 < len(selection[0]["indices"])


@pytest.mark.parametrize("field,value", [
    ("period-min", 0.001), ("period-max", 100.), ("periods-per-decade", 2.),
    ("impedance-mode", "off_diagonal"), ("include-tipper", False),
    ("impedance-error-value", 0.2), ("tipper-error-value", 0.1),
    ("use-error-floor", False), ("use-error-ceil", True),
])
def test_dhexa_archive_freshness_has_private_data_ownership(monkeypatch, field, value):
    _install_source(monkeypatch)
    values = _prepare_values()
    _recommend_and_plan(values)
    _, result = _export("dhexa", values, monkeypatch)
    values["dhexa-generated-metrics-store"] = result[2]
    current = _dhexa_status(values)
    assert "stale" not in current
    values[f"regular-{field}"] = value
    assert _dhexa_status(values) == current
    values[f"dhexa-{field}"] = value
    changed_files, _ = _export("dhexa", values, monkeypatch)
    # Exact effective text is authoritative; inactive floor/ceil edits may be no-ops.
    changed_identity = callbacks._dhexa_export_signatures(changed_files, result[2]["source_content_signature"])
    changed = changed_identity["archive_signature"] != result[2]["archive_signature"]
    assert ("stale" in _dhexa_status(values)) == changed
    _, updated = _export("dhexa", values, monkeypatch)
    values["dhexa-generated-metrics-store"] = updated[2]
    assert "stale" not in _dhexa_status(values)
    values["model-building-meta-store"] = dict(values["model-building-meta-store"], source_revision="new-source")
    assert "stale" not in _dhexa_status(values)


@pytest.mark.parametrize("kind,trigger", [("edi", "edi-upload"), ("modem_dat", "model-building-dat-upload")])
def test_source_replacement_initializes_both_period_panels_without_reading_regular_edits(monkeypatch, kind, trigger):
    _install_source(monkeypatch)
    values = _prepare_values()
    values["edi-basemap-style"] = "open-street-map"
    values["edi-station-label-mode"] = "no_labels"
    values["regular-period-min"], values["dhexa-period-min"] = 10., 100.
    values["regular-impedance-error-value"], values["dhexa-impedance-error-value"] = 0.2, 0.1
    monkeypatch.setattr(callbacks, "callback_context", SimpleNamespace(triggered_id=trigger))
    c = _named("import_model_building_data_callback")
    first = _invoke("import_model_building_data_callback", values)
    assert len(first) == len(c["output"])
    values.update({o.component_id: v for o, v in zip(c["output"], first)})
    for field in ("period-min", "period-max", "periods-per-decade"):
        assert values[f"regular-{field}"] == values[f"dhexa-{field}"]
    assert values["regular-period-min"] == 0.001
    assert values["regular-impedance-error-value"] == 0.2
    assert values["dhexa-impedance-error-value"] == 0.1
    old_revision = values["model-building-meta-store"]["source_revision"]
    dataset = _source()
    for station in dataset.stations:
        for frequency in station.frequencies:
            frequency.period *= 10.
            for component in Component:
                data = frequency.get_component(component)
                if data:
                    data.period = frequency.period
    function = c["callback"].__wrapped__
    _replace_cell(monkeypatch, function, "_read_model_building_source_dataset",
                  lambda **kwargs: (copy.deepcopy(dataset), 4, [], kind, kind))
    values["regular-period-min"] = 300.
    second = _invoke("import_model_building_data_callback", values)
    values.update({o.component_id: v for o, v in zip(c["output"], second)})
    assert values["regular-period-min"] == values["dhexa-period-min"] == 0.01
    assert values["model-building-meta-store"]["source_revision"] != old_revision
    before = _recommend_and_plan(values)
    values["regular-period-max"] = 100.
    after = _recommend_and_plan(values)
    assert before[1:] == after[1:]


def test_period_total_displays_use_private_grids():
    cbs = [c for c in app.callback_map.values() if c.get("callback") and
           c["callback"].__wrapped__.__name__ == "update_dat_total_periods_label"]
    assert len(cbs) == 2
    counts = {}
    for c in cbs:
        branch = c["output"].component_id.split("-")[0]
        assert {d["id"] for d in c["inputs"]} == {
            f"{branch}-period-min", f"{branch}-period-max", f"{branch}-periods-per-decade"}
        counts[branch] = c["callback"].__wrapped__(1., 100., 5. if branch == "regular" else 2.)
    assert counts["regular"] != counts["dhexa"]


def test_geometry_fingerprint_reuses_only_compatible_final_sites(monkeypatch, tmp_path):
    _install_source(monkeypatch)
    values = _prepare_values()
    _recommend_and_plan(values)
    before, _ = _export("dhexa", values, monkeypatch)
    executable = tmp_path / "makeDHexaMesh.exe"
    executable.write_bytes(b"fingerprint-test-only")
    fingerprint = lambda files: callbacks._dhexa_geometry_fingerprint(files, executable)
    values["dhexa-impedance-error-value"] = 0.2
    errors, _ = _export("dhexa", values, monkeypatch)
    assert before["observe.dat"] != errors["observe.dat"]
    assert before["obs_site.dat"] == errors["obs_site.dat"]
    assert fingerprint(before) == fingerprint(errors)
    values["dhexa-period-min"] = 10.
    changed_sites, _ = _export("dhexa", values, monkeypatch)
    assert before["obs_site.dat"] != changed_sites["obs_site.dat"]
    assert fingerprint(before) != fingerprint(changed_sites)


def test_femtic_registrations_preserve_distinct_raw_contents_and_filenames(monkeypatch):
    values = _prepare_values()
    selection = _capture_observe_selection(monkeypatch)
    raw = build_modem_data_from_stations(stations=_source().stations, include_tipper=True)["text"]
    contents = ["data:text/plain;base64," + base64.b64encode(raw.encode()).decode()]
    filenames = ["source.dat"]
    values.update({
        "model-building-source-kind": {"kind": "modem_dat"},
        ("model-building-dat-upload", "contents"): contents,
        ("model-building-dat-upload", "filename"): filenames,
    })
    _recommend_and_plan(values)
    ws = _named("generate_ws_model_callback")["callback"].__wrapped__
    original_reader = inspect.getclosurevars(ws).nonlocals["_read_model_building_source_dataset"]
    def reader(**kwargs):
        assert kwargs["dat_contents"] == contents
        assert kwargs["dat_filenames"] == filenames
        return original_reader(**kwargs)
    _replace_cell(monkeypatch, ws, "_read_model_building_source_dataset", reader)
    for branch in ("regular", "dhexa"):
        files, _ = _export(branch, values, monkeypatch)
        assert files["observe.dat"].endswith("END\n")
        assert "ALL" in selection[-1]["prepared_names"]
    files, _ = _export("modem", values, monkeypatch)
    assert read_modem_content(files["data.dat"]).stations
