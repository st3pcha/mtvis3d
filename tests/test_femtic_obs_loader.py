import math

import pytest

from mtvis.femtic_obs_loader import (
    is_femtic_obs_content,
    load_femtic_obs_content,
    _SI_TO_INTERNAL_IMPEDANCE,
)
from mtvis.mt_data_structures import Component


def _sample_observe_dat():
    # 1 MT site (2 freqs) + 1 VTF site at the SAME coordinates -> one merged station.
    return "\n".join(
        [
            "MT\t1",
            "1\t10\t0\t-3.5\t1.2",
            "2",
            # freq ReZxx ImZxx ReZxy ImZxy ReZyx ImZyx ReZyy ImZyy | 8 errors (paired)
            "10000\t999\t999\t2.0\t0.0\t-2.0\t0.0\t0.1\t0.0\t-1\t-1\t0.02\t0.02\t0.02\t0.02\t0.01\t0.01",
            "0.1\t0.05\t0.0\t0.5\t0.0\t-0.5\t0.0\t0.05\t0.0\t0.01\t0.01\t0.02\t0.02\t0.02\t0.02\t0.01\t0.01",
            "VTF\t1",
            "2\t10\t1\t-3.5\t1.2",
            "1",
            # freq ReTx ImTx ReTy ImTy | 4 errors (paired)
            "10000\t0.3\t-0.1\t-0.2\t0.05\t0.02\t0.02\t0.02\t0.02",
        ]
    )


def test_is_femtic_obs_content_detection():
    assert is_femtic_obs_content(_sample_observe_dat()) is True
    # ModEM-style content must NOT be detected as FEMTIC.
    modem = "# header\n> Full_Impedance\n0.1 STN 0 0 0 0 0 ZXY 1 1 0.1"
    assert is_femtic_obs_content(modem) is False
    assert is_femtic_obs_content("0.1 1.0 2.0\n") is False


def test_load_femtic_obs_basic_merge_and_scaling():
    ds = load_femtic_obs_content(_sample_observe_dat(), source_name="t.dat", units="km")
    assert ds is not None
    # MT and VTF at same coords merge into a single station.
    assert len(ds.stations) == 1
    st = ds.stations[0]
    assert st.x == pytest.approx(1.2)
    assert st.y == pytest.approx(-3.5)
    assert st.z == 0.0
    # Two periods from the MT block.
    assert len(st.frequencies) == 2

    # period = 1/frequency
    periods = sorted(f.period for f in st.frequencies)
    assert periods == pytest.approx([1.0 / 10000.0, 1.0 / 0.1])

    # Impedance scaled SI -> internal [mV/km]/[nT].
    fd = next(f for f in st.frequencies if math.isclose(f.period, 1.0 / 10000.0))
    assert fd.zxx is None
    assert fd.zxy is not None
    assert fd.zxy.real == pytest.approx(2.0 * _SI_TO_INTERNAL_IMPEDANCE)
    assert fd.zxy.error == pytest.approx(0.02 * _SI_TO_INTERNAL_IMPEDANCE)

    # Tipper present, dimensionless (no scaling). Imag sign is flipped on read
    # (FEMTIC "-" wave sign -> internal "+"), so file ImTx=-0.1 -> +0.1.
    assert fd.tx is not None
    assert fd.tx.real == pytest.approx(0.3)
    assert fd.tx.imag == pytest.approx(0.1)
    assert fd.ty.real == pytest.approx(-0.2)
    assert fd.ty.imag == pytest.approx(-0.05)  # file ImTy=0.05 -> -0.05

    # Apparent resistivity sanity: rho = 0.2*T*|Z|^2 with internal units.
    rho = ds.stations[0].get_rho_xy(is_log=False)
    assert all(r > 0 for r in rho)


def test_load_femtic_obs_units_metres():
    ds = load_femtic_obs_content(_sample_observe_dat(), source_name="t.dat", units="m")
    st = ds.stations[0]
    assert st.x == pytest.approx(1200.0)
    assert st.y == pytest.approx(-3500.0)


def test_load_femtic_obs_can_keep_file_xy_order():
    ds = load_femtic_obs_content(
        _sample_observe_dat(),
        source_name="t.dat",
        units="km",
        swap_xy_to_internal=False,
    )
    st = ds.stations[0]
    assert st.x == pytest.approx(-3.5)
    assert st.y == pytest.approx(1.2)


def test_load_femtic_obs_normalizes_vtf_only_station_id():
    content = "\n".join(
        [
            "MT 1",
            "1001 1001 0 0",
            "1",
            "1 1 1 1 1 1 1 1 1 0.1 0.1 0.1 0.1 0.1 0.1 0.1 0.1",
            "VTF 2",
            "2001 2001 0 0",
            "1",
            "1 1 1 1 1 0.1 0.1 0.1 0.1",
            "2002 2002 1 1",
            "1",
            "1 1 1 1 1 0.1 0.1 0.1 0.1",
        ]
    )

    ds = load_femtic_obs_content(content)

    assert {station.name for station in ds.stations} == {"FEM1001", "FEM1002"}


def test_femtic_obs_roundtrip_against_writer():
    """Reader must invert the femtic_export writer (Task C verification)."""
    from mtvis.femtic_export import build_femtic_observe_data_from_stations
    from mtvis.mt_data_structures import (
        ComponentData,
        Component,
        FrequencyData,
        StationData,
    )

    freqs = []
    for period in (0.01, 1.0):
        fd = FrequencyData(period=period)
        fd.zxx = ComponentData(period, Component.ZXX, 10.0, 5.0, 1.0)
        fd.zxy = ComponentData(period, Component.ZXY, 100.0, -50.0, 2.0)
        fd.zyx = ComponentData(period, Component.ZYX, -90.0, 40.0, 2.0)
        fd.zyy = ComponentData(period, Component.ZYY, -8.0, 3.0, 1.0)
        fd.tx = ComponentData(period, Component.TX, 0.3, -0.1, 0.05)
        fd.ty = ComponentData(period, Component.TY, -0.2, 0.05, 0.05)
        freqs.append(fd)
    # Internal convention: x = east, y = north (metres).
    src = StationData(name="S1", lat=0.0, lon=0.0, x=1234.0, y=-5678.0, z=0.0,
                      frequencies=freqs)

    written = build_femtic_observe_data_from_stations(
        stations=[src],
        source_wave_sign_impedance="+",
        source_wave_sign_tipper="+",
    )
    ds = load_femtic_obs_content(written["text"], source_name="rt.dat", units="m")

    assert len(ds.stations) == 1
    st = ds.stations[0]

    # Impedance + tipper values round-trip exactly (scale and imag sign invert).
    fd = next(f for f in st.frequencies if math.isclose(f.period, 1.0))
    assert fd.zxy.real == pytest.approx(100.0, rel=1e-6)
    assert fd.zxy.imag == pytest.approx(-50.0, rel=1e-6)
    assert fd.zyx.real == pytest.approx(-90.0, rel=1e-6)
    assert fd.zxx.error == pytest.approx(1.0, rel=1e-6)
    assert fd.tx.real == pytest.approx(0.3, rel=1e-6)
    assert fd.tx.imag == pytest.approx(-0.1, rel=1e-6)
    assert fd.ty.imag == pytest.approx(0.05, rel=1e-6)

    # Coordinates round-trip through FEMTIC (X=north, Y=east) back to the app's
    # internal convention (x=east, y=north).
    assert st.x == pytest.approx(src.x)
    assert st.y == pytest.approx(src.y)


def test_vtf_site_names_from_coordinates_and_block_base():
    # femticPy numbering: MT 1001.., VTF 2001.. (VTF 2001 skipped: no tipper).
    # VTF 2002 shares FEM1002's coordinates; VTF 2003 is a tipper-only site.
    mt_row = "10\t0\t0\t1\t0\t-1\t0\t0\t0" + "\t0.1" * 8
    vtf_row = "10\t0.3\t0\t0\t0" + "\t0.05" * 4
    content = "\n".join([
        "MT\t2",
        "1001\t1001\t0\t0.0", "1", mt_row,
        "1002\t1002\t5.0\t0.0", "1", mt_row,
        "VTF\t2",
        "2002\t2002\t5.0\t0.0", "1", vtf_row,
        "2003\t2003\t9.0\t0.0", "1", vtf_row,
        "END",
    ])
    ds = load_femtic_obs_content(content)
    assert sorted(ds.station_names) == ["FEM1001", "FEM1002", "FEM1003"]
    assert ds.metadata["femtic_vtf_site_names"] == {2002: "FEM1002", 2003: "FEM1003"}
