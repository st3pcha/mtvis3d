import math

import pytest

from mtvis.femtic_csv_loader import (
    is_femtic_result_csv,
    load_femtic_result_csvs,
    with_coordinates_by_name,
)
from mtvis.femtic_obs_loader import _SI_TO_INTERNAL_IMPEDANCE
from mtvis.mt_data_structures import MTDataset, StationData


_MT_HEADER = (
    "StaID,Freq[Hz],Re(Zxx)_Cal,Im(Zxx)_Cal,Re(Zxy)_Cal,Im(Zxy)_Cal,"
    "Re(Zyx)_Cal,Im(Zyx)_Cal,Re(Zyy)_Cal,Im(Zyy)_Cal,"
    "Re(Zxx)_Res,Im(Zxx)_Res,Re(Zxy)_Res,Im(Zxy)_Res,Re(Zyx)_Res,Im(Zyx)_Res,Re(Zyy)_Res,Im(Zyy)_Res,"
    "Re(Zxx)_Obs,Im(Zxx)_Obs,Re(Zxy)_Obs,Im(Zxy)_Obs,Re(Zyx)_Obs,Im(Zyx)_Obs,Re(Zyy)_Obs,Im(Zyy)_Obs,"
    "Re(Zxx)_SD,Im(Zxx)_SD,Re(Zxy)_SD,Im(Zxy)_SD,Re(Zyx)_SD,Im(Zyx)_SD,Re(Zyy)_SD,Im(Zyy)_SD,"
)
_VTF_HEADER = (
    "StaID,Freq[Hz],Re(Tzx)_Cal,Im(Tzx)_Cal,Re(Tzy)_Cal,Im(Tzy)_Cal,"
    "Re(Tzx)_Res,Im(Tzx)_Res,Re(Tzy)_Res,Im(Tzy)_Res,"
    "Re(Tzx)_Obs,Im(Tzx)_Obs,Re(Tzy)_Obs,Im(Tzy)_Obs,"
    "Re(Tzx)_SD,Im(Tzx)_SD,Re(Tzy)_SD,Im(Tzy)_SD,"
)


def _row(values):
    return ",".join(f"{v:g}" for v in values) + ","


def _sample_csv(freq):
    mt_cal = [0.1, 0.0, 2.0, -1.0, -1.8, 0.9, 0.05, 0.0]
    mt_res = [0.0] * 8
    mt_obs = [0.1, 0.0, 1.9, -1.1, -1.7, 0.8, 0.04, 0.0]
    mt_sd = [0.01, 0.01, 0.02, 0.02, 0.02, 0.02, 0.01, 0.01]
    vtf_cal = [0.3, -0.1, -0.2, 0.05]
    vtf_res = [0.0] * 4
    vtf_obs = [0.28, -0.09, -0.19, 0.04]
    vtf_sd = [0.05, 0.05, 0.05, 0.05]
    lines = [
        "MT,",
        _MT_HEADER,
        _row([1, freq] + mt_cal + mt_res + mt_obs + mt_sd),
        "VTF,",
        _VTF_HEADER,
        _row([2, freq] + vtf_cal + vtf_res + vtf_obs + vtf_sd),
    ]
    return "\n".join(lines) + "\n"


def _csv_with_vtf_id(vtf_id):
    """One MT site (id 1) + one VTF site (id vtf_id) at one frequency."""
    mt = [1, 100.0, 0.1, 0.0, 2.0, -1.0, -1.8, 0.9, 0.05, 0.0] + [0.0] * 8 + \
         [0.1, 0.0, 1.9, -1.1, -1.7, 0.8, 0.04, 0.0] + [0.01] * 8
    vtf = [vtf_id, 100.0, 0.3, -0.1, -0.2, 0.05] + [0.0] * 4 + \
          [0.28, -0.09, -0.19, 0.04] + [0.05] * 4
    return "\n".join(["MT,", _MT_HEADER, _row(mt), "VTF,", _VTF_HEADER, _row(vtf)]) + "\n"


def test_mt_vtf_merge_independent_of_vtf_base():
    # femtic_export numbers VTF as nMT+1 (e.g. 2 here); femticPy uses 1001+.
    # Both must merge MT id 1 and its VTF into a single station 'FEM1'.
    for vtf_id in (2, 19, 1001):
        ds = load_femtic_result_csvs([_csv_with_vtf_id(vtf_id)], which="cal")
        assert [s.name for s in ds.stations] == ["FEM1"], f"vtf_id={vtf_id}"
        st = ds.stations[0]
        fd = st.frequencies[0]
        assert fd.zxy is not None and fd.tx is not None, f"vtf_id={vtf_id}"


def test_is_femtic_result_csv():
    assert is_femtic_result_csv(_sample_csv(1.0)) is True
    assert is_femtic_result_csv("MT\t18\n1\t19\t0\t-3.5\t1.2\n") is False  # observe.dat
    assert is_femtic_result_csv("# header\n> Full_Impedance\n0.1 S 0 0 0 0 0 ZXY 1 1 0.1") is False


def test_load_result_csv_calc_and_merge():
    # Two frequencies -> aggregated into one station with both MT + VTF.
    texts = [_sample_csv(100.0), _sample_csv(1.0)]
    cal = load_femtic_result_csvs(texts, which="cal")
    assert cal is not None
    assert [s.name for s in cal.stations] == ["FEM1"]  # MT id 1, VTF id 2 merged
    st = cal.stations[0]
    assert len(st.frequencies) == 2

    fd = next(f for f in st.frequencies if math.isclose(f.period, 0.01))  # freq 100
    # Impedance scaled; imag sign flipped.
    assert fd.zxy.real == pytest.approx(2.0 * _SI_TO_INTERNAL_IMPEDANCE)
    assert fd.zxy.imag == pytest.approx(1.0 * _SI_TO_INTERNAL_IMPEDANCE)  # -(-1.0)
    assert fd.zxy.error == pytest.approx(0.02 * _SI_TO_INTERNAL_IMPEDANCE)
    # Tipper dimensionless, imag flipped.
    assert fd.tx.real == pytest.approx(0.3)
    assert fd.tx.imag == pytest.approx(0.1)
    assert fd.ty.real == pytest.approx(-0.2)

    # No coordinates from CSV.
    assert st.x == 0.0 and st.y == 0.0

    # 'obs' selects the observed columns.
    obs = load_femtic_result_csvs(texts, which="obs")
    fdo = next(f for f in obs.stations[0].frequencies if math.isclose(f.period, 0.01))
    assert fdo.zxy.real == pytest.approx(1.9 * _SI_TO_INTERNAL_IMPEDANCE)

    # Coordinate merge by station name.
    coord_ds = MTDataset(stations=[
        StationData(name="FEM1", lat=0.0, lon=0.0, x=12.0, y=-34.0, z=0.0),
    ])
    merged = with_coordinates_by_name(cal, coord_ds)
    assert merged.stations[0].x == pytest.approx(12.0)
    assert merged.stations[0].y == pytest.approx(-34.0)
    assert merged.stations[0].frequencies is cal.stations[0].frequencies
    assert cal.stations[0].x == 0.0
    assert merged.metadata == cal.metadata
