"""F1 exact input freshness, with the real cache/ZIP writer and a mocked EXE."""
import base64
import copy
import hashlib
import io
import os
import zipfile
from types import SimpleNamespace

import pytest

from mtvis.callbacks import model_building_callbacks as callbacks
from mtvis.io_parsers import build_modem_data_from_stations, read_modem_content
from test_branch_data_ownership import (
    _capture_observe_selection, _install_source, _dhexa_status, _invoke, _named,
    _prepare_values, _recommend_and_plan, _replace_cell, _source,
)
from test_branch_relief_ownership import _setup as _relief_setup


def _payload(raw):
    return "data:application/octet-stream;base64," + base64.b64encode(raw).decode()


@pytest.fixture
def environment(monkeypatch, tmp_path):
    _install_source(monkeypatch)
    values = _prepare_values()
    _recommend_and_plan(values)
    executable = tmp_path / "makeDHexaMesh.exe"
    executable.write_bytes(b"mock executable v1")
    monkeypatch.setattr(callbacks, "MAKE_DHEXA_MESH_EXE", executable)
    calls = []

    def run(arguments, **kwargs):
        assert arguments == [str(executable)]
        assert {k: v for k, v in kwargs.items() if k != "cwd"} == {
            "capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace",
            "timeout": 1800, "check": False,
            "creationflags": getattr(callbacks.subprocess, "CREATE_NO_WINDOW", 0),
        }
        directory = kwargs["cwd"]
        calls.append(directory)
        for name in ("mesh.dat", "resistivity_block_iter0.dat", "MeshData.vtk"):
            (directory / name).write_text("CELLS 1 9\n", encoding="utf-8")
        if (directory / "topo.xyz").exists():
            (directory / "depth.vtk").write_text("mock depth\n", encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="mock geometry", stderr="")

    package = callbacks._run_make_dhexa_mesh_package
    monkeypatch.setattr(callbacks.subprocess, "run", run)
    monkeypatch.setattr(callbacks, "_run_make_dhexa_mesh_package", lambda files, **kwargs: package(
        files, executable_path=executable, **kwargs,
    ))
    callbacks._clear_dhexa_geometry_cache()
    yield values, executable, calls
    callbacks._clear_dhexa_geometry_cache()


def _generate(values):
    download, status, metrics = _invoke("generate_dhexa_femtic_mesh_callback", values)
    assert isinstance(metrics, dict), str(status)
    values["dhexa-generated-metrics-store"] = metrics
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(download["content"]))) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    for field, name in (("obs_site_sha256", "obs_site.dat"),
                        ("observe_sha256", "observe.dat"), ("control_sha256", "control.dat")):
        assert metrics[field] == hashlib.sha256(files[name]).hexdigest()
    return files, metrics


def _status(values, geometry=True, archive=True):
    text = _dhexa_status(values)
    assert f"Geometry: {'current' if geometry else 'stale / unknown'};" in text
    assert f"FEMTIC package: {'current' if archive else 'stale / unknown'}." in text
    return text


def test_unchanged_and_diagnostic_snapshots_do_not_override_exact_inputs(environment):
    values, _, calls = environment
    _, metrics = _generate(values)
    _status(values)
    values["dhexa-active-plan-store"] = copy.deepcopy(values["dhexa-active-plan-store"])
    values["dhexa-active-plan-store"]["metrics"]["station_count"] = 999
    values["model-building-meta-store"]["source_revision"] = "new import event"
    _status(values)
    assert metrics["plan"] != values["dhexa-active-plan-store"]
    assert len(calls) == 1  # Freshness does not cross the executable boundary.


@pytest.mark.parametrize("kind", ["edi", "modem_dat"])
@pytest.mark.parametrize("field,value", [
    ("impedance-error-value", .2), ("tipper-error-value", .15),
    ("impedance-error-ceil-value", .01), ("tipper-error-ceil-value", .01),
    ("zxy-error-floor-value", .2), ("zyx-error-ceil-value", .01),
    ("tx-error-floor-value", .3), ("ty-error-ceil-value", .01),
])
def test_data_only_edit_reuses_geometry_and_rebuilds_archive(environment, kind, field, value):
    values, _, calls = environment
    values["model-building-source-kind"] = {"kind": kind}
    values["dhexa-use-error-ceil"] = True
    before_files, before = _generate(values)
    values[f"dhexa-{field}"] = value
    text = _status(values, archive=False)
    assert "Actual generated D-Hexa total" in text
    assert len(calls) == 1
    after_files, after = _generate(values)
    assert before["geometry_fingerprint"] == after["geometry_fingerprint"]
    assert before["obs_site_sha256"] == after["obs_site_sha256"]
    assert before["observe_sha256"] != after["observe_sha256"]
    assert before["archive_signature"] != after["archive_signature"]
    for name in ("meshgen.inp", "obs_site.dat", "mesh.dat", "resistivity_block_iter0.dat", "MeshData.vtk"):
        assert before_files[name] == after_files[name]
    assert after["geometry_reused"] and len(calls) == 1
    _status(values)


def test_extreme_error_changes_final_sites_through_serialized_results(environment, monkeypatch):
    import numpy as np

    values, _, calls = environment
    values["model-building-source-kind"] = {"kind": "modem_dat"}
    selection = _capture_observe_selection(monkeypatch)
    before_files, before = _generate(values)
    # Finite positive input, but N overflows for SHORT's exported Z components.
    values["dhexa-zxy-error-floor-value"] = 1e308
    values["dhexa-zyx-error-floor-value"] = 1e308
    with np.errstate(over="ignore", invalid="ignore"):
        _status(values, geometry=False, archive=False)
        after_files, after = _generate(values)
    assert selection[0]["indices"] != selection[-1]["indices"]
    assert before_files["obs_site.dat"] != after_files["obs_site.dat"]
    assert before["geometry_fingerprint"] != after["geometry_fingerprint"]
    assert not after["geometry_reused"] and len(calls) == 2
    with np.errstate(over="ignore", invalid="ignore"):
        _status(values)


def test_inherited_and_inactive_error_edits_remain_current(environment):
    values, _, calls = environment
    files, before = _generate(values)
    values["dhexa-zxy-error-floor-value"] = values["dhexa-impedance-error-value"]
    values["dhexa-tipper-error-ceil-value"] = 0.01  # Ceil is disabled.
    values["dhexa-impedance-error-ceil-value"] = 0.01
    _status(values)
    after_files, after = _generate(values)
    assert after_files["observe.dat"] == files["observe.dat"]
    assert after["archive_signature"] == before["archive_signature"]
    assert after["geometry_reused"] and len(calls) == 1
    values["dhexa-zxy-error-floor-value"] = ""
    values["dhexa-tipper-error-ceil-value"] = ""
    _status(values)


@pytest.mark.parametrize("change", [{"impedance-mode": "none"}, {"period-min": 10.}])
def test_final_serialized_sites_change_causes_cache_miss(environment, monkeypatch, change):
    values, _, calls = environment
    selection = _capture_observe_selection(monkeypatch)
    before_files, before = _generate(values)
    plan = copy.deepcopy(values["dhexa-active-plan-store"])
    template = copy.deepcopy(values["obs-site-active-template-store"])
    values.update({f"dhexa-{field}": value for field, value in change.items()})
    _status(values, geometry=False, archive=False)
    after_files, after = _generate(values)
    assert selection[0]["indices"] != selection[-1]["indices"]
    assert int(before_files["obs_site.dat"].splitlines()[0]) == len(selection[0]["indices"])
    assert int(after_files["obs_site.dat"].splitlines()[0]) == len(selection[-1]["indices"])
    assert before_files["obs_site.dat"] != after_files["obs_site.dat"]
    assert before["obs_site_sha256"] != after["obs_site_sha256"]
    assert before["geometry_fingerprint"] != after["geometry_fingerprint"]
    assert before_files["meshgen.inp"] == after_files["meshgen.inp"]
    assert plan == values["dhexa-active-plan-store"] and template == values["obs-site-active-template-store"]
    assert not after["geometry_reused"] and len(calls) == 2
    _status(values)


@pytest.mark.parametrize("edit", ["values", "sites"])
def test_real_dat_source_edits_use_exact_final_text(environment, monkeypatch, edit):
    values, _, calls = environment
    values["model-building-source-kind"] = {"kind": "modem_dat"}
    dataset = _source()

    def replace_raw_source():
        raw = build_modem_data_from_stations(
            stations=dataset.stations, include_tipper=True,
        )["text"].encode()
        values["model-building-dat-upload"] = _payload(raw)

    def reader(**kwargs):
        raw = base64.b64decode(kwargs["dat_contents"].split(",", 1)[1]).decode()
        parsed = read_modem_content(raw, source_name="active.dat", units="m")
        return parsed, 1, [], "modem_dat", "ModEM DAT"

    _replace_cell(monkeypatch, _named("generate_ws_model_callback")["callback"].__wrapped__,
                  "_read_model_building_source_dataset", reader)
    replace_raw_source()
    before_files, before = _generate(values)
    if edit == "values":
        for frequency in dataset.stations[0].frequencies:
            frequency.zxy.real += 2.
    else:
        dataset.stations.pop(1)  # SHORT survives the actual final export preparation.
    replace_raw_source()
    _status(values, geometry=(edit == "values"), archive=False)
    after_files, after = _generate(values)
    assert before["observe_sha256"] != after["observe_sha256"]
    assert before["archive_signature"] != after["archive_signature"]
    assert before["source_content_signature"] != after["source_content_signature"]
    same_sites = edit == "values"
    assert (before_files["obs_site.dat"] == after_files["obs_site.dat"]) == same_sites
    assert (before["obs_site_sha256"] == after["obs_site_sha256"]) == same_sites
    assert (before["geometry_fingerprint"] == after["geometry_fingerprint"]) == same_sites
    assert after["geometry_reused"] == same_sites
    assert len(calls) == (1 if same_sites else 2)
    _status(values)


@pytest.mark.parametrize("kind", ["edi", "modem_dat"])
def test_source_identity_reimport_and_distinct_provenance_with_equal_outputs(environment, kind):
    values, _, calls = environment
    values["model-building-source-kind"] = {"kind": kind}
    key = "model-building-dat-upload" if kind == "modem_dat" else "edi-upload"
    _, before = _generate(values)
    values["model-building-meta-store"]["source_revision"] = "new timestamp"
    raw = base64.b64decode(values[key].split(",", 1)[1])
    # MIME framing is not source content, and inactive uploads are irrelevant.
    values[key] = "data:text/plain;base64," + base64.b64encode(raw).decode()
    inactive = "edi-upload" if kind == "modem_dat" else "model-building-dat-upload"
    values[inactive] = _payload(b"unrelated replacement")
    _status(values)
    _, identical = _generate(values)
    assert identical["source_content_signature"] == before["source_content_signature"]
    values[key] = _payload(raw + b"\nchanged raw provenance")
    _status(values, archive=False)
    _, distinct = _generate(values)
    assert distinct["source_content_signature"] != before["source_content_signature"]
    assert distinct["archive_signature"] == before["archive_signature"]
    assert distinct["geometry_fingerprint"] == before["geometry_fingerprint"]
    assert distinct["geometry_reused"] and len(calls) == 1
    _status(values)


@pytest.mark.parametrize("kind,trigger", [("edi", "edi-upload"), ("modem_dat", "model-building-dat-upload")])
def test_identical_import_events_store_stable_source_identity(environment, monkeypatch, kind, trigger):
    values, _, calls = environment
    values.update({"edi-basemap-style": "open-street-map", "edi-station-label-mode": "no_labels"})
    monkeypatch.setattr(callbacks, "callback_context", SimpleNamespace(triggered_id=trigger))
    callback = _named("import_model_building_data_callback")

    def import_source():
        result = _invoke("import_model_building_data_callback", values)
        values.update({o.component_id: v for o, v in zip(callback["output"], result, strict=True)})
        _recommend_and_plan(values)
        return values["model-building-meta-store"]

    first_meta = import_source()
    _, metrics = _generate(values)
    second_meta = import_source()
    assert first_meta["source_revision"] != second_meta["source_revision"]
    assert first_meta["source_content_signature"] == second_meta["source_content_signature"]
    assert metrics["source_content_signature"] == second_meta["source_content_signature"]
    _status(values)
    assert len(calls) == 1


@pytest.mark.parametrize("field,value", [("initial-resistivity", 400.), ("origin-easting", 3500.)])
def test_rho_and_origin_invalidate_geometry(environment, field, value):
    values, _, calls = environment
    before_files, before = _generate(values)
    values[f"dhexa-{field}"] += value
    _status(values, geometry=False, archive=False)
    _recommend_and_plan(values)
    after_files, after = _generate(values)
    assert before["geometry_fingerprint"] != after["geometry_fingerprint"]
    changed_input = "meshgen.inp" if field == "initial-resistivity" else "obs_site.dat"
    assert before_files[changed_input] != after_files[changed_input]
    assert not after["geometry_reused"] and len(calls) == 2
    _status(values)


@pytest.mark.parametrize("field,value", [
    ("use-topography-checkbox", False), ("topography-decimation", 2),
    ("topography-max-points", 8), ("topography-search-radius", 20.), ("topography-epsilon", .5),
])
def test_effective_relief_inputs_invalidate_geometry(environment, monkeypatch, field, value):
    _, _, calls = environment
    values = _relief_setup(monkeypatch, factors=(1, 1))
    before_files, before = _generate(values)
    values[f"dhexa-{field}"] = value
    _status(values, geometry=False, archive=False)
    after_files, after = _generate(values)
    assert (before_files["meshgen.inp"], before_files.get("topo.xyz")) != (
        after_files["meshgen.inp"], after_files.get("topo.xyz"))
    assert before["geometry_fingerprint"] != after["geometry_fingerprint"]
    assert not after["geometry_reused"] and len(calls) == 2
    if not value:
        assert after["topography_provenance"] == {"enabled": False}
        assert "topo.xyz" not in after_files
    _status(values)


def test_disabled_relief_controls_and_regular_edits_are_not_dhexa_truth(environment):
    values, _, calls = environment
    _, before = _generate(values)
    values.update({
        "regular-period-min": 10., "regular-period-max": 100., "regular-periods-per-decade": 2.,
        "regular-impedance-mode": "none", "regular-include-tipper": False,
        "regular-impedance-error-value": .9, "regular-tipper-error-value": .8,
        "regular-use-error-floor": False, "regular-use-error-ceil": True,
        "regular-initial-resistivity": 500., "regular-origin-easting": 123., "regular-origin-northing": 456.,
        "regular-use-topography-checkbox": True, "regular-topography-decimation": 8,
        "femtic-topography-max-points": 99, "femtic-topography-search-radius": 90., "femtic-topography-epsilon": 5.,
        "dhexa-topography-decimation": 8, "dhexa-topography-max-points": 10,
        "dhexa-topography-search-radius": 20., "dhexa-topography-epsilon": .7,
    })
    _status(values)
    _, after = _generate(values)
    assert callbacks._dhexa_freshness(before, after) == (True, True)
    assert after["topography_provenance"] == {"enabled": False}
    assert after["geometry_reused"] and len(calls) == 1
    callback = _named("update_dhexa_actual_metrics")
    editable_ids = {d["id"] for d in callback["inputs"] + callback["state"]}
    assert not any(name.startswith(("regular-", "femtic-")) for name in editable_ids)
    assert {name for name in editable_ids if name.startswith("ws-")} == {"ws-preview-model-store"}


def test_executable_bytes_change_with_same_mtime_invalidates_geometry(environment):
    values, executable, calls = environment
    _, before = _generate(values)
    stat = executable.stat()
    executable.write_bytes(b"mock executable v2")
    os.utime(executable, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    _status(values, geometry=False, archive=False)
    _, after = _generate(values)
    assert before["geometry_fingerprint"] != after["geometry_fingerprint"]
    assert not after["geometry_reused"] and len(calls) == 2
    _status(values)


@pytest.mark.parametrize("missing", [
    "geometry_fingerprint", "obs_site_sha256", "observe_sha256", "control_sha256",
    "archive_signature", "source_content_signature",
])
def test_legacy_metrics_are_unknown_until_regeneration(environment, missing):
    values, _, calls = environment
    _, metrics = _generate(values)
    values["dhexa-generated-metrics-store"] = {k: v for k, v in metrics.items() if k != missing}
    _status(values, geometry=False, archive=False)
    assert len(calls) == 1
    _generate(values)
    _status(values)
    assert len(calls) == 1


@pytest.mark.parametrize("field,value", [
    ("edi-upload", None), ("edi-upload", "malformed payload"),
    ("dhexa-active-plan-store", None), ("dhexa-impedance-mode", "invalid"),
])
def test_invalid_current_inputs_do_not_claim_freshness(environment, field, value):
    values, _, calls = environment
    _generate(values)
    values[field] = value
    _status(values, geometry=False, archive=False)
    assert len(calls) == 1


def test_no_generated_result(environment):
    values, _, calls = environment
    assert "no generated result" in _dhexa_status(values)
    assert not calls


@pytest.mark.parametrize("name", ["control.dat", "additional-package-input.txt"])
def test_archive_signature_binds_all_package_inputs_without_broadening_geometry(environment, name):
    values, executable, _ = environment
    files, metrics = _generate(values)
    inputs = {name: files[name].decode() for name in ("meshgen.inp", "obs_site.dat", "observe.dat", "control.dat")}
    before = callbacks._dhexa_export_signatures(inputs, metrics["source_content_signature"], executable)
    inputs[name] = inputs.get(name, "") + "changed\n"
    after = callbacks._dhexa_export_signatures(inputs, metrics["source_content_signature"], executable)
    assert before["geometry_fingerprint"] == after["geometry_fingerprint"]
    assert before["archive_signature"] != after["archive_signature"]
    if name == "control.dat":
        assert before["control_sha256"] != after["control_sha256"]
    assert callbacks._dhexa_freshness(before, after) == (True, False)
