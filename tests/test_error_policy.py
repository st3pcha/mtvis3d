"""Generalized errors at the production ModEM serialization boundary."""
import copy

import pytest

from mtvis.app import app
from mtvis.error_policy import (
    ERROR_COMPONENTS, component_error_input_ids, component_error_overrides,
    resolve_error_policy,
)
from mtvis.i18n import translate
from mtvis.io_parsers import build_modem_data_from_stations, read_edi_content, read_modem_content
from mtvis.mt_data_structures import Component, ComponentData, FrequencyData, StationData
from test_branch_data_ownership import (
    _export, _install_source, _invoke, _named, _prepare_values, _recommend_and_plan,
)
from test_main_layout import _collect_component_ids, _find_component_by_id


def _station(periods=(1.0,), z_error=50.0, t_errors=(0.4, 0.8)):
    station = StationData(name="POLICY", lat=52.0, lon=119.0, x=0.0, y=0.0, z=0.0)
    station.frequencies = []
    for period in periods:
        frequency = FrequencyData(period=period)
        for name, real, imag, error in (
            ("zxx", 100.0, 0.0, z_error), ("zxy", 3.0, 4.0, z_error),
            ("zyx", 0.0, 20.0, z_error), ("zyy", 200.0, 0.0, z_error),
            ("tx", 0.1, 0.0, t_errors[0]), ("ty", 0.2, 0.0, t_errors[1]),
        ):
            setattr(frequency, name, ComponentData(period, Component(name.upper()), real, imag, error))
        station.frequencies.append(frequency)
    return station


def _errors(station=None, **kwargs):
    options = dict(use_edi_periods=True, include_tipper=True, impedance_error_ceil=False)
    options.update(kwargs)
    result = build_modem_data_from_stations(stations=[station or _station()], **options)
    return {
        (float(fields[0]), fields[-4].lower()): float(fields[-1])
        for line in result["text"].splitlines()
        if line and line[0] not in "#>"
        for fields in [line.split()]
    }


@pytest.mark.parametrize("options,z,t", [
    ({}, [50.0] * 4, [0.4, 0.8]),
    ({"impedance_error_floor": False}, [0.5] * 4, [0.4, 0.8]),
    ({"ignore_input_impedance_errors": True, "ignore_input_tipper_errors": True},
     [0.5] * 4, [0.02] * 2),
    ({"impedance_error_ceil": True}, [10.0] * 4, [0.4, 0.8]),
    ({"component_error_overrides": {"zxy": {"floor": 0.03}}, "impedance_error_floor": False},
     [0.5, 0.3, 0.5, 0.5], [0.4, 0.8]),
    ({"component_error_overrides": {"zyx": {"ceil": 0.10}}, "impedance_error_ceil": True},
     [10.0, 10.0, 1.0, 10.0], [0.4, 0.8]),
    ({"component_error_overrides": {
        "zxx": {"floor": 0.01}, "zxy": {"floor": 0.02},
        "zyx": {"floor": 0.03}, "zyy": {"floor": 0.04}}, "impedance_error_floor": False},
     [0.1, 0.2, 0.3, 0.4], [0.4, 0.8]),
    ({"component_error_overrides": {
        "zxx": {"floor": 0.01, "ceil": 0.02}, "zxy": {"floor": 0.02, "ceil": 0.04},
        "zyx": {"floor": 0.03, "ceil": 0.06}, "zyy": {"floor": 0.04, "ceil": 0.08}},
      "impedance_error_ceil": True}, [0.2, 0.4, 0.6, 0.8], [0.4, 0.8]),
    ({"component_error_overrides": {"tx": {"floor": 0.5}, "ty": {"floor": 0.9}}},
     [50.0] * 4, [0.5, 0.9]),
    ({"component_error_overrides": {"tx": {"floor": 0.5}, "ty": {"floor": 0.9}},
      "impedance_error_floor": False}, [0.5] * 4, [0.4, 0.8]),
    ({"tipper_error_ceil_value": 0.10, "impedance_error_ceil": True},
     [10.0] * 4, [0.1] * 2),
    ({"tipper_error_ceil_value": 0.10, "impedance_error_ceil": True,
      "component_error_overrides": {"tx": {"ceil": 0.03}, "ty": {"ceil": 0.20}}},
     [10.0] * 4, [0.03, 0.20]),
    ({"tipper_error_ceil_value": None, "impedance_error_ceil": True,
      "component_error_overrides": {"tx": {"ceil": None}, "ty": {"ceil": None}}},
     [10.0] * 4, [0.4, 0.8]),
    ({"impedance_error_ceil_value": 0.01, "tipper_error_ceil_value": 0.01,
      "component_error_overrides": {"zxy": {"ceil": 0.001}, "tx": {"ceil": 0.001}}},
     [50.0] * 4, [0.4, 0.8]),
    ({"impedance_error_value": 0.2, "impedance_error_ceil_value": 0.01,
      "tipper_default_error": 0.5, "tipper_error_ceil_value": 0.01,
      "impedance_error_ceil": True}, [0.1] * 4, [0.01] * 2),
    ({"ignore_input_impedance_errors": True, "ignore_input_tipper_errors": True,
      "impedance_error_ceil": True, "tipper_error_ceil_value": 0.1,
      "component_error_overrides": {"zxy": {"floor": 0.03}, "zyx": {"ceil": 0.01},
                                    "tx": {"floor": 0.2}, "ty": {"floor": 0.04}}},
     [0.5, 0.3, 0.1, 0.5], [0.1, 0.04]),
])
def test_numerical_matrix(options, z, t):
    actual = _errors(**options)
    assert actual == {(1.0, name): value for name, value in zip(ERROR_COMPONENTS, z + t, strict=True)}


@pytest.mark.parametrize("source_error", [0.0, -1.0, float("nan")])
@pytest.mark.parametrize("ignore", [False, True])
def test_t_fallback_uses_component_floor_then_ceil(source_error, ignore):
    errors = _errors(_station(t_errors=(source_error, source_error)),
                     ignore_input_tipper_errors=ignore, impedance_error_floor=False,
                     impedance_error_ceil=True, tipper_error_ceil_value=0.10,
                     component_error_overrides={"tx": {"floor": 0.20}, "ty": {"floor": 0.04}})
    assert errors[1.0, "tx"] == 0.10
    assert errors[1.0, "ty"] == 0.04


def test_resolution_is_pure_and_empty_is_inheritance():
    overrides = {"zxy": {"floor": "", "ceil": 0.10}, "tx": {"ceil": None}}
    original = copy.deepcopy(overrides)
    policy = resolve_error_policy(t_ceil=0.20, overrides=overrides)
    assert policy["zxy"] == {"floor": 0.05, "ceil": 0.10}
    assert policy["tx"] == {"floor": 0.02, "ceil": 0.20}
    assert resolve_error_policy(t_ceil="")["ty"]["ceil"] is None
    assert overrides == original
    assert component_error_overrides((None,) * 12) == {
        component: {"floor": None, "ceil": None} for component in ERROR_COMPONENTS
    }


@pytest.mark.parametrize("value", [0, -0.1, float("nan"), float("inf"), -float("inf"), "bad"])
@pytest.mark.parametrize("field", ["z_floor", "z_ceil", "t_floor", "t_ceil", "override_floor", "override_ceil"])
def test_invalid_values_are_rejected_without_clamping(field, value):
    kwargs = {field: value} if not field.startswith("override") else {
        "overrides": {"tx": {field.split("_")[1]: value}}
    }
    with pytest.raises(ValueError, match="finite and > 0"):
        resolve_error_policy(**kwargs)


def test_overrides_follow_interpolation_of_data_and_absolute_errors():
    station = _station(periods=(1.0, 100.0))
    station.frequencies[0].zxy.real, station.frequencies[0].zxy.imag = 4.0, 0.0
    station.frequencies[0].zyx.imag = 16.0
    station.frequencies[1].zxy.real, station.frequencies[1].zxy.imag = 16.0, 0.0
    station.frequencies[1].zyx.imag = 36.0
    station.frequencies[0].zxy.error = 1.0
    station.frequencies[1].zxy.error = 9.0
    errors = _errors(station, use_edi_periods=False, period_min=1.0, period_max=100.0,
                     periods_per_decade=1.0, impedance_error_floor=True,
                     component_error_overrides={"zxy": {"floor": 0.4}, "zyx": {"floor": 0.03}})
    # At 10s: |ZXY|=10, |ZYX|=26, R=sqrt(260), source absolute error=5.
    assert errors[10.0, "zxy"] == pytest.approx(0.4 * 260 ** 0.5, rel=1e-6)
    assert errors[10.0, "zyx"] == 50.0
    nominal = _errors(station, use_edi_periods=False, period_min=1.0, period_max=100.0,
                       periods_per_decade=1.0, impedance_error_floor=False,
                       component_error_overrides={"zyx": {"floor": 0.03}})
    assert nominal[10.0, "zyx"] == pytest.approx(0.03 * 260 ** 0.5, rel=1e-6)


@pytest.mark.parametrize("missing", ["zxy", "zyx", "both"])
def test_z_reference_fallback_and_early_source_fallback_are_preserved(missing):
    station = _station()
    frequency = station.frequencies[0]
    if missing in ("zxy", "both"):
        frequency.zxy = None
    if missing in ("zyx", "both"):
        frequency.zyx = None
    errors = _errors(station, impedance_error_ceil=True,
                     component_error_overrides={"zxx": {"floor": 0.03, "ceil": 0.1}})
    assert errors[1.0, "zxx"] == {"zxy": 2.0, "zyx": 0.5, "both": 50.0}[missing]


def test_real_edi_variances_are_parsed_before_component_policy():
    content = ">HEAD\nDATAID=POLICY\nLAT=52\nLONG=119\n>FREQ // 1\n1\n"
    for name, value in (("ZXYR", 3), ("ZXYI", 4), ("ZXY.VAR", -2500),
                        ("ZYXR", 0), ("ZYXI", 20), ("ZYX.VAR", 2500),
                        ("TXR.EXP", 0.1), ("TXI.EXP", 0), ("TXVAR.EXP", 0.16)):
        content += f">{name} // 1\n{value}\n"
    station = read_edi_content(content + ">END").stations[0]
    assert station.frequencies[0].zxy.error == 50.0
    assert station.frequencies[0].tx.error == 0.4
    errors = _errors(station, impedance_error_ceil=True, tipper_error_ceil_value=0.2,
                     component_error_overrides={"zyx": {"ceil": 0.1}, "tx": {"ceil": 0.03}})
    assert errors == {(1.0, "zxy"): 10.0, (1.0, "zyx"): 1.0, (1.0, "tx"): 0.03}


@pytest.mark.parametrize("kind", ["edi", "modem_dat"])
@pytest.mark.parametrize("mode", ["full", "off_diagonal", "none"])
def test_component_policy_reaches_all_exports_with_scaling_and_masks(monkeypatch, kind, mode):
    _install_source(monkeypatch)
    values = _prepare_values()
    values["model-building-source-kind"] = {"kind": kind}
    values["regular-include-magnetic"] = False
    caps = [0.005, 0.006, 0.007, 0.008, 0.01, 0.02]
    for branch in ("regular", "dhexa"):
        values[f"{branch}-impedance-mode"] = mode
        values[f"{branch}-use-error-ceil"] = True
        for i, component in enumerate(ERROR_COMPONENTS):
            values[f"{branch}-{component}-error-floor-value"] = 0.1 + i * 0.01
            values[f"{branch}-{component}-error-ceil-value"] = caps[i]
    _recommend_and_plan(values)
    modem, _ = _export("modem", values, monkeypatch)
    station = next(s for s in read_modem_content(modem["data.dat"]).stations if s.name == "ALL")
    frequency = station.frequencies[0]
    expected = [float(f"{cap * 20 ** 0.5:.6e}") for cap in caps[:4]] + caps[4:]
    selected_z = ERROR_COMPONENTS[:4] if mode == "full" else ("zxy", "zyx") if mode == "off_diagonal" else ()
    for name, error in zip(ERROR_COMPONENTS, expected, strict=True):
        component = getattr(frequency, name)
        if name in selected_z or name.startswith("t"):
            assert component.error == error
        else:
            assert component is None
    for branch in ("regular", "dhexa"):
        files, _ = _export(branch, values, monkeypatch)
        lines = files["observe.dat"].splitlines()
        if selected_z:
            row = lines[3].split()
            for i, name in enumerate(ERROR_COMPONENTS[:4]):
                exported = [float(row[9 + 2 * i]), float(row[10 + 2 * i])]
                target = expected[i] * 3.141592653589793 / 2500 if name in selected_z else -1.0
                assert exported == pytest.approx([target, target], abs=5e-13)
        vtf = next(i for i, line in enumerate(lines) if line.startswith("VTF"))
        row = lines[vtf + 3].split()
        assert [float(v) for v in row[5:9]] == caps[4:5] * 2 + caps[5:6] * 2


@pytest.mark.parametrize("branch", ["regular", "dhexa"])
def test_branch_error_ui_defaults_and_private_callbacks(branch):
    section = _find_component_by_id(app.layout, f"{branch}-component-error-section")
    assert section.open is False
    assert section.children[0].children == translate("builder.error_by_component", "ru")
    ids = component_error_input_ids(branch)
    assert len(ids) == 12
    assert _collect_component_ids(section) == {
        section.id, *ids, f"{branch}-error-by-component-title",
        *(f"{branch}-error-column-{column}" for column in ("component", "floor", "ceil")),
        *(f"{branch}-error-row-{component}" for component in ERROR_COMPONENTS),
    }
    for control_id in ids:
        control = _find_component_by_id(section, control_id)
        assert control.value is None
        assert control.clampBehavior == "none"
    for name, value, label in (
        ("impedance-error-value", 0.05, "builder.impedance_floor"),
        ("tipper-error-value", 0.02, "builder.tipper_floor"),
        ("impedance-error-ceil-value", 1.0, "builder.impedance_error_ceil"),
        ("tipper-error-ceil-value", None, "builder.tipper_error_ceil"),
    ):
        control = _find_component_by_id(app.layout, f"{branch}-{name}")
        assert control.value == value
        assert control.label == translate(label, "ru")
        assert "recommend" not in control.label.lower()
        assert "effective" not in control.label.lower()
    assert _find_component_by_id(app.layout, f"{branch}-use-error-floor").checked is True
    assert _find_component_by_id(app.layout, f"{branch}-use-error-ceil").checked is False
    consumers = [f"generate_{branch}_femtic_mesh_callback"]
    consumers += ["generate_ws_model_callback"] if branch == "regular" else ["update_dhexa_actual_metrics"]
    for name in consumers:
        callback = _named(name)
        dependencies = {d["id"] for d in callback["inputs"] + callback["state"]}
        assert set(ids) <= dependencies
        sibling = "dhexa" if branch == "regular" else "regular"
        assert not set(component_error_input_ids(sibling)) & dependencies


@pytest.mark.parametrize("branch", ["regular", "dhexa"])
@pytest.mark.parametrize("field,value", [
    ("impedance-error-value", 0.2), ("impedance-error-ceil-value", 0.01),
    ("zxy-error-floor-value", 0.2), ("zyx-error-ceil-value", 0.01),
    ("tipper-error-ceil-value", 0.01), ("tx-error-ceil-value", 0.01),
])
def test_bidirectional_export_and_f1_signature_isolation(monkeypatch, branch, field, value):
    _install_source(monkeypatch)
    values = _prepare_values()
    for owner in ("regular", "dhexa"):
        values[f"{owner}-use-error-ceil"] = True
    _recommend_and_plan(values)
    modem, _ = _export("modem", values, monkeypatch)
    regular, _ = _export("regular", values, monkeypatch)
    dhexa, result = _export("dhexa", values, monkeypatch)
    before_metrics = result[-1]
    values["dhexa-generated-metrics-store"] = before_metrics
    status = _invoke("update_dhexa_actual_metrics", values)
    values[f"{branch}-{field}"] = value
    after_modem, _ = _export("modem", values, monkeypatch)
    after_regular, _ = _export("regular", values, monkeypatch)
    after_dhexa, result = _export("dhexa", values, monkeypatch)
    if branch == "regular":
        assert after_dhexa == dhexa
        for key in ("geometry_fingerprint", "observe_sha256", "archive_signature"):
            assert result[-1][key] == before_metrics[key]
        assert _invoke("update_dhexa_actual_metrics", values) == status
        assert after_modem != modem and after_regular != regular
    else:
        assert after_modem == modem and after_regular == regular
        assert after_dhexa["observe.dat"] != dhexa["observe.dat"]
