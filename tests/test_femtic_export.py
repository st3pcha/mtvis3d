import numpy as np
import pytest

from mtvis.femtic_export import (
    build_femtic_basic_control,
    build_femtic_minimal_obs_site,
    build_femtic_obs_site,
    build_femtic_observe_data_from_stations,
    build_femtic_rectangular_meshgen,
)
from mtvis.io_parsers import build_modem_data_from_stations, read_modem_content
from mtvis.mt_data_structures import Component, ComponentData, FrequencyData, StationData


def test_build_femtic_rectangular_meshgen_uses_local_km_edges_with_projected_metadata():
    model = {
        "dx": np.array([1000.0, 2000.0], dtype=float),
        "dy": np.array([500.0, 1500.0, 1000.0], dtype=float),
        "dz": np.array([100.0, 300.0], dtype=float),
        "origin": (-1500.0, -1000.0, 0.0),
        "center_east": 20_641_000.0,
        "center_north": 5_784_000.0,
        "projection_epsg": 32648,
    }

    result = build_femtic_rectangular_meshgen(
        model=model,
        initial_resistivity=100.0,
    )
    lines = result["text"].splitlines()
    z_start = lines.index("Z_COORDINATES") + 1
    z_end = lines.index("INITIAL_RESISTIVITY")
    z_values = [float(value) for value in lines[z_start:z_end]]

    assert lines[0] == "DIVISION_NUMBERS"
    assert lines[1] == "3 2 4"
    assert lines[2] == "X_COORDINATES"
    assert lines[3:7] == ["-1", "-0.5", "1", "2"]
    assert lines[7] == "Y_COORDINATES"
    assert lines[8:11] == ["-1.5", "-0.5", "1.5"]
    assert lines[11] == "Z_COORDINATES"
    assert len(z_values) == 5
    assert z_values[0] == pytest.approx(-0.3)
    assert z_values[-3:] == [0.0, 0.1, 0.4]
    assert "TOPO" not in lines
    assert result["coordinate_mode"] == "local_km"
    assert result["projection_epsg"] == 32648
    assert result["air_layer_count"] == 2


def test_build_femtic_rectangular_meshgen_falls_back_to_local_km():
    model = {
        "dx": np.array([2000.0], dtype=float),
        "dy": np.array([3000.0], dtype=float),
        "dz": np.array([500.0], dtype=float),
        "origin": (0.0, 0.0, 0.0),
        "center_east": 0.0,
        "center_north": 0.0,
        "projection_epsg": None,
    }

    result = build_femtic_rectangular_meshgen(
        model=model,
        initial_resistivity=250.0,
        air_resistivity=1.0e12,
    )
    lines = result["text"].splitlines()
    z_start = lines.index("Z_COORDINATES") + 1
    z_end = lines.index("INITIAL_RESISTIVITY")
    z_values = [float(value) for value in lines[z_start:z_end]]

    assert lines[1] == "1 1 2"
    assert lines[3:5] == ["0", "3"]
    assert lines[6:8] == ["0", "2"]
    assert len(z_values) == 3
    assert z_values[-2:] == [0.0, 0.5]
    assert z_values[0] == pytest.approx(-0.5)
    assert lines[-5:] == ["INITIAL_RESISTIVITY", "250", "AIR_RESISTIVITY", "1.00E+12", "END"]
    assert result["coordinate_mode"] == "local_km"
    assert result["air_layer_count"] == 1


def test_build_femtic_rectangular_meshgen_writes_nested_cuboids():
    model = {
        "dx": [4000.0, 4000.0],
        "dy": [4000.0, 4000.0],
        "dz": [100.0, 300.0],
        "origin": (-4000.0, -4000.0, 0.0),
    }
    cuboids = {
        "center_x_km": 0.5,
        "center_y_km": -0.25,
        "center_z_km": 0.0,
        "rotation_deg": 0.0,
        "items": [
            {"a_km": 2.0, "b_km": 4.0, "c_km": 1.0, "lh_km": 0.5},
            {"a_km": 4.0, "b_km": 8.0, "c_km": 2.0, "lh_km": 1.0},
        ],
    }

    result = build_femtic_rectangular_meshgen(
        model=model,
        initial_resistivity=100.0,
        cuboids=cuboids,
    )
    lines = result["text"].splitlines()
    start = lines.index("CUBOIDS")

    assert lines[start : start + 6] == [
        "CUBOIDS",
        "0.5 -0.25 0",
        "0",
        "2",
        "2 4 1 0.5",
        "4 8 2 1",
    ]
    assert result["cuboid_count"] == 2


def test_build_femtic_rectangular_meshgen_rejects_non_nested_cuboids():
    model = {
        "dx": [4000.0],
        "dy": [4000.0],
        "dz": [100.0],
        "origin": (0.0, 0.0, 0.0),
    }
    cuboids = {
        "center_x_km": 0.0,
        "center_y_km": 0.0,
        "center_z_km": 0.0,
        "rotation_deg": 0.0,
        "items": [
            {"a_km": 2.0, "b_km": 2.0, "c_km": 2.0, "lh_km": 0.5},
            {"a_km": 1.0, "b_km": 3.0, "c_km": 3.0, "lh_km": 1.0},
        ],
    }

    with pytest.raises(ValueError, match="must be non-decreasing"):
        build_femtic_rectangular_meshgen(
            model=model,
            initial_resistivity=100.0,
            cuboids=cuboids,
        )


def test_build_femtic_rectangular_meshgen_writes_land_topography():
    model = {
        # The outer padding is intentionally far beyond the local DEM. The IDW
        # radius must be passed through, not expanded to cover padding nodes.
        "dx": np.array([3_600_000.0, 1000.0, 3_600_000.0], dtype=float),
        "dy": np.array([3_600_000.0, 1000.0, 3_600_000.0], dtype=float),
        "dz": np.array([100.0, 300.0], dtype=float),
        "origin": (-3_600_500.0, -3_600_500.0, 0.0),
        "topography_center_east": 500_000.0,
        "topography_center_north": 6_000_000.0,
    }
    topography = {
        "x_values": [499_500.0, 500_500.0],
        "y_values": [5_999_500.0, 6_000_500.0],
        "z_grid": [[100.0, 150.0], [200.0, 250.0]],
    }

    result = build_femtic_rectangular_meshgen(
        model=model,
        initial_resistivity=100.0,
        topography=topography,
        topography_max_points=3,
        topography_search_radius_km=3.0,
        topography_epsilon_km=0.001,
    )

    assert result["text"].splitlines()[-6:] == [
        "TOPO",
        "topo.xyz",
        "3",
        "3",
        "0.001",
        "END",
    ]
    assert result["topography_text"].splitlines() == [
        "-0.5\t-0.5\t-0.1",
        "-0.5\t0.5\t-0.15",
        "0.5\t-0.5\t-0.2",
        "0.5\t0.5\t-0.25",
    ]
    assert result["topography_point_count"] == 4

    topography["z_grid"][0][0] = -1.0
    with pytest.raises(ValueError, match="does not support bathymetry"):
        build_femtic_rectangular_meshgen(
            model=model,
            initial_resistivity=100.0,
            topography=topography,
        )


def test_build_femtic_minimal_obs_site_matches_empty_example():
    result = build_femtic_minimal_obs_site()
    assert result["text"] == "0\n0\n"
    assert result["site_count"] == 0


def test_build_femtic_obs_site_writes_shared_nested_template_in_femtic_xy():
    stations = [
        StationData(name="A", lat=0.0, lon=0.0, x=1000.0, y=2000.0, z=123.0),
        StationData(name="B", lat=0.0, lon=0.0, x=3000.0, y=4000.0, z=456.0),
    ]
    template = {
        "items": [
            {"length_km": 4.0, "lh_km": 1.25, "oblateness": 0.0},
            {"length_km": 8.0, "lh_km": 2.5, "oblateness": 0.25},
        ]
    }

    result = build_femtic_obs_site(stations=stations, template=template)

    assert result["text"].splitlines() == [
        "2",
        "2 1 0",
        "2",
        "4 1.25 0",
        "8 2.5 0.25",
        "4 3 0",
        "2",
        "4 1.25 0",
        "8 2.5 0.25",
        "0",
    ]
    assert result["site_count"] == 2


def test_build_femtic_obs_site_rejects_invalid_oblateness_and_nesting():
    station = StationData(name="A", lat=0.0, lon=0.0, x=1000.0, y=2000.0, z=0.0)
    with pytest.raises(ValueError, match="smaller than 1"):
        build_femtic_obs_site(
            stations=[station],
            template={"items": [{"length_km": 4.0, "lh_km": 1.0, "oblateness": 1.0}]},
        )
    with pytest.raises(ValueError, match="non-decreasing"):
        build_femtic_obs_site(
            stations=[station],
            template={
                "items": [
                    {"length_km": 4.0, "lh_km": 1.0, "oblateness": 0.0},
                    {"length_km": 3.0, "lh_km": 2.0, "oblateness": 0.0},
                ]
            },
        )


def test_build_femtic_basic_control_writes_minimal_dhexa_defaults():
    result = build_femtic_basic_control(num_threads=8)
    lines = result["text"].splitlines()

    assert lines[0:4] == ["NUM_THREADS", "8", "MESH_TYPE", "2"]
    assert "INV_METHOD" in lines
    assert "DATA_SPACE_METHOD" in lines
    assert "OUTPUT_PARAM" in lines
    assert "0\t4" in lines
    assert lines[lines.index("OWNER_ELEMENT") + 1] == "-1"
    assert "RESISTIVITY_BOUNDS" not in lines
    assert "DISTORTION" in lines
    assert "TRADE_OFF_PARAM" in lines
    assert "DECREASE_THRESHOLD" not in lines
    assert "STEP_LENGTH" in lines
    step_index = lines.index("STEP_LENGTH")
    assert lines[step_index + 1 : step_index + 4] == ["1\t0.01\t4", "2", "0.5\t2"]
    assert lines[-1] == "END"
    assert result["mesh_type"] == 2
    assert result["inv_method"] == 1
    assert result["data_space_method"] == 1


def test_build_femtic_basic_control_uses_default_thread_helper(monkeypatch):
    monkeypatch.setattr("mtvis.femtic_export._default_femtic_num_threads", lambda: 6)

    result = build_femtic_basic_control()

    assert result["num_threads"] == 6
    assert result["text"].splitlines()[1] == "6"


def test_build_femtic_basic_control_can_switch_owner_element_mode():
    result = build_femtic_basic_control(owner_element_mode=0)

    assert result["owner_element_mode"] == 0
    assert result["text"].splitlines()[result["text"].splitlines().index("OWNER_ELEMENT") + 1] == "0"


def test_build_femtic_observe_data_writes_mt_and_vtf_sections():
    station = StationData(
        name="ST01",
        lat=0.0,
        lon=0.0,
        x=20638544.16,
        y=5788726.337,
        z=0.0,
        frequencies=[
            FrequencyData(
                period=10000.0,
                zxx=ComponentData(10000.0, Component.ZXX, 10.0, 20.0, 0.0),
                zxy=ComponentData(10000.0, Component.ZXY, 30.0, 40.0, 0.0),
                zyx=ComponentData(10000.0, Component.ZYX, 50.0, 60.0, 0.0),
                zyy=ComponentData(10000.0, Component.ZYY, 70.0, 80.0, 0.0),
                tx=ComponentData(10000.0, Component.TX, 0.1, 0.2, 0.0),
                ty=ComponentData(10000.0, Component.TY, 0.3, 0.4, 0.0),
            )
        ],
    )

    result = build_femtic_observe_data_from_stations(stations=[station])
    lines = result["text"].splitlines()

    assert lines[0] == "MT\t1"
    assert lines[1] == "1\t2\t0\t5788.726337\t20638.54416"
    assert lines[2] == "1"
    mt_tokens = lines[3].split("\t")
    assert len(mt_tokens) == 17
    assert float(mt_tokens[0]) == pytest.approx(1.0 / 10000.0)
    assert float(mt_tokens[1]) == pytest.approx(10.0 * np.pi / 2500.0)
    assert float(mt_tokens[2]) == pytest.approx(-20.0 * np.pi / 2500.0)
    assert float(mt_tokens[9]) == pytest.approx(max(abs(float(mt_tokens[1])), abs(float(mt_tokens[2]))) * 0.2)

    assert lines[4] == "VTF\t1"
    assert lines[5] == "2\t2\t1\t5788.726337\t20638.54416"
    assert lines[6] == "1"
    vtf_tokens = lines[7].split("\t")
    assert len(vtf_tokens) == 9
    assert float(vtf_tokens[0]) == pytest.approx(1.0 / 10000.0)
    assert float(vtf_tokens[1]) == pytest.approx(0.1)
    assert float(vtf_tokens[2]) == pytest.approx(-0.2)
    assert float(vtf_tokens[5]) == pytest.approx(0.1)
    assert lines[-1] == "END"


def test_build_femtic_observe_data_masks_missing_components():
    station = StationData(
        name="PARTIAL",
        lat=0.0,
        lon=0.0,
        x=1000.0,
        y=2000.0,
        z=0.0,
        frequencies=[
            FrequencyData(
                period=10.0,
                zxx=ComponentData(10.0, Component.ZXX, 1.0, 2.0, 3.0),
                zxy=ComponentData(10.0, Component.ZXY, 4.0, 5.0, 6.0),
                tx=ComponentData(10.0, Component.TX, 0.1, 0.2, 0.03),
            ),
            FrequencyData(period=100.0),
        ],
    )

    result = build_femtic_observe_data_from_stations(stations=[station])
    lines = result["text"].splitlines()
    mt_tokens = lines[3].split("\t")
    vtf_tokens = lines[7].split("\t")
    scale = np.pi / 2500.0

    assert lines[2] == "1"
    assert len(mt_tokens) == 17
    assert [float(value) for value in mt_tokens[5:9]] == [0.0, 0.0, 0.0, 0.0]
    assert [float(value) for value in mt_tokens[13:17]] == [-1.0, -1.0, -1.0, -1.0]
    assert float(mt_tokens[1]) == pytest.approx(1.0 * scale)
    assert float(mt_tokens[2]) == pytest.approx(-2.0 * scale)
    assert float(mt_tokens[9]) == pytest.approx(3.0 * scale)

    assert lines[6] == "1"
    assert len(vtf_tokens) == 9
    assert [float(value) for value in vtf_tokens[3:5]] == [0.0, 0.0]
    assert [float(value) for value in vtf_tokens[7:9]] == [-1.0, -1.0]
    assert result["masked_impedance_components"] == 2
    assert result["masked_tipper_components"] == 1


def test_build_femtic_observe_data_masks_diagonals_without_main_impedance():
    station = StationData(
        name="DIAGONAL_ONLY",
        lat=0.0,
        lon=0.0,
        x=1000.0,
        y=2000.0,
        z=0.0,
        frequencies=[
            FrequencyData(
                period=10.0,
                zxx=ComponentData(10.0, Component.ZXX, 1.0, 2.0, 3.0),
                zyy=ComponentData(10.0, Component.ZYY, 4.0, 5.0, 6.0),
            )
        ],
    )

    result = build_femtic_observe_data_from_stations(
        stations=[station],
        include_tipper=False,
    )
    tokens = result["text"].splitlines()[3].split("\t")

    assert [float(value) for value in tokens[9:17]] == [-1.0] * 8
    assert result["masked_impedance_components"] == 4


def test_build_femtic_observe_data_can_disable_tipper_section():
    station = StationData(
        name="ST01",
        lat=0.0,
        lon=0.0,
        x=1000.0,
        y=2000.0,
        z=0.0,
        frequencies=[
            FrequencyData(
                period=100.0,
                zxx=ComponentData(100.0, Component.ZXX, 1.0, 2.0, 0.0),
                zxy=ComponentData(100.0, Component.ZXY, 3.0, 4.0, 0.0),
                zyx=ComponentData(100.0, Component.ZYX, 5.0, 6.0, 0.0),
                zyy=ComponentData(100.0, Component.ZYY, 7.0, 8.0, 0.0),
                tx=ComponentData(100.0, Component.TX, 0.1, 0.2, 0.0),
                ty=ComponentData(100.0, Component.TY, 0.3, 0.4, 0.0),
            )
        ],
    )

    result = build_femtic_observe_data_from_stations(
        stations=[station],
        include_tipper=False,
    )

    assert result["has_impedance"] is True
    assert result["has_tipper"] is False
    assert result["text"].startswith("MT\t1\n1\t1\t2\t1\n")
    assert "VTF\t" not in result["text"]


def test_build_femtic_observe_data_can_disable_impedance_section():
    station = StationData(
        name="ST01",
        lat=0.0,
        lon=0.0,
        x=1000.0,
        y=2000.0,
        z=0.0,
        frequencies=[
            FrequencyData(
                period=100.0,
                zxx=ComponentData(100.0, Component.ZXX, 1.0, 2.0, 0.0),
                zxy=ComponentData(100.0, Component.ZXY, 3.0, 4.0, 0.0),
                zyx=ComponentData(100.0, Component.ZYX, 5.0, 6.0, 0.0),
                zyy=ComponentData(100.0, Component.ZYY, 7.0, 8.0, 0.0),
                tx=ComponentData(100.0, Component.TX, 0.1, 0.2, 0.0),
                ty=ComponentData(100.0, Component.TY, 0.3, 0.4, 0.0),
            )
        ],
    )

    result = build_femtic_observe_data_from_stations(
        stations=[station],
        include_impedance=False,
    )

    assert result["has_impedance"] is False
    assert result["has_tipper"] is True
    assert result["text"].startswith("VTF\t1\n1\t1\t1\t2\t1\n")
    assert "MT\t" not in result["text"]


def test_build_femtic_observe_data_adds_dummy_vtf_station_for_mt_when_owner_is_individual():
    station = StationData(
        name="ST01",
        lat=0.0,
        lon=0.0,
        x=1000.0,
        y=2000.0,
        z=0.0,
        frequencies=[
            FrequencyData(
                period=100.0,
                zxx=ComponentData(100.0, Component.ZXX, 1.0, 2.0, 0.0),
                zxy=ComponentData(100.0, Component.ZXY, 3.0, 4.0, 0.0),
                zyx=ComponentData(100.0, Component.ZYX, 5.0, 6.0, 0.0),
                zyy=ComponentData(100.0, Component.ZYY, 7.0, 8.0, 0.0),
            )
        ],
    )

    result = build_femtic_observe_data_from_stations(
        stations=[station],
        include_impedance=True,
        include_tipper=True,
    )
    lines = result["text"].splitlines()

    assert lines[0] == "MT\t1"
    assert lines[1] == "1\t2\t0\t2\t1"
    assert lines[4] == "VTF\t1"
    assert lines[5] == "2\t2\t1\t2\t1"
    assert lines[6] == "0"


def test_build_femtic_observe_data_uses_component_errors_when_available():
    station = StationData(
        name="ST01",
        lat=0.0,
        lon=0.0,
        x=1000.0,
        y=2000.0,
        z=0.0,
        frequencies=[
            FrequencyData(
                period=100.0,
                zxx=ComponentData(100.0, Component.ZXX, 1.0, 2.0, 3.0),
                zxy=ComponentData(100.0, Component.ZXY, 4.0, 5.0, 6.0),
                zyx=ComponentData(100.0, Component.ZYX, 7.0, 8.0, 9.0),
                zyy=ComponentData(100.0, Component.ZYY, 10.0, 11.0, 12.0),
                tx=ComponentData(100.0, Component.TX, 0.1, 0.2, 0.03),
                ty=ComponentData(100.0, Component.TY, 0.3, 0.4, 0.04),
            )
        ],
    )

    result = build_femtic_observe_data_from_stations(stations=[station])
    lines = result["text"].splitlines()
    mt_tokens = lines[3].split("\t")
    vtf_tokens = lines[7].split("\t")

    assert float(mt_tokens[9]) == pytest.approx(3.0 * np.pi / 2500.0)
    assert float(mt_tokens[10]) == pytest.approx(3.0 * np.pi / 2500.0)
    assert float(mt_tokens[11]) == pytest.approx(6.0 * np.pi / 2500.0)
    assert float(vtf_tokens[5]) == pytest.approx(0.03)
    assert float(vtf_tokens[7]) == pytest.approx(0.04)


def test_build_femtic_observe_data_flips_imag_sign_for_plus_source_to_femtic_minus():
    station = StationData(
        name="ST01",
        lat=0.0,
        lon=0.0,
        x=1000.0,
        y=2000.0,
        z=0.0,
        frequencies=[
            FrequencyData(
                period=10.0,
                zxx=ComponentData(10.0, Component.ZXX, 1.0, 2.0, 0.0),
                zxy=ComponentData(10.0, Component.ZXY, 3.0, 4.0, 0.0),
                zyx=ComponentData(10.0, Component.ZYX, 5.0, 6.0, 0.0),
                zyy=ComponentData(10.0, Component.ZYY, 7.0, 8.0, 0.0),
                tx=ComponentData(10.0, Component.TX, 0.1, 0.2, 0.0),
                ty=ComponentData(10.0, Component.TY, 0.3, 0.4, 0.0),
            )
        ],
    )

    result = build_femtic_observe_data_from_stations(
        stations=[station],
        source_wave_sign_impedance="+",
        source_wave_sign_tipper="+",
    )
    lines = result["text"].splitlines()
    mt_tokens = lines[3].split("\t")
    vtf_tokens = lines[7].split("\t")

    assert float(mt_tokens[0]) == pytest.approx(0.1)
    assert float(mt_tokens[2]) == pytest.approx(-2.0 * np.pi / 2500.0)
    assert float(vtf_tokens[0]) == pytest.approx(0.1)
    assert float(vtf_tokens[2]) == pytest.approx(-0.2)


def test_build_femtic_observe_data_scales_vmt_internal_units():
    station = StationData(
        name="ST01",
        lat=0.0,
        lon=0.0,
        x=1000.0,
        y=2000.0,
        z=0.0,
        frequencies=[
            FrequencyData(
                period=2.0,
                zxx=ComponentData(2.0, Component.ZXX, 1.0, 2.0, 3.0),
                zxy=ComponentData(2.0, Component.ZXY, 4.0, 5.0, 6.0),
                zyx=ComponentData(2.0, Component.ZYX, 7.0, 8.0, 9.0),
                zyy=ComponentData(2.0, Component.ZYY, 10.0, 11.0, 12.0),
            )
        ],
    )

    result = build_femtic_observe_data_from_stations(
        stations=[station],
        include_tipper=False,
        impedance_units_internal="[V/m]/[T]",
    )
    lines = result["text"].splitlines()
    mt_tokens = lines[3].split("\t")
    vmt_scale = 4.0 * np.pi * 1.0e-7

    assert float(mt_tokens[0]) == pytest.approx(0.5)
    assert float(mt_tokens[1]) == pytest.approx(1.0 * vmt_scale)
    assert float(mt_tokens[2]) == pytest.approx(-2.0 * vmt_scale)
    assert float(mt_tokens[9]) == pytest.approx(3.0 * vmt_scale)


def test_femtic_observe_can_follow_prepared_modem_periods_and_errors():
    station = StationData(
        name="ST01",
        lat=0.0,
        lon=0.0,
        x=1000.0,
        y=2000.0,
        z=0.0,
        frequencies=[
            FrequencyData(
                period=10.0,
                zxx=ComponentData(10.0, Component.ZXX, 10.0, 20.0, 0.0),
                zxy=ComponentData(10.0, Component.ZXY, 30.0, 40.0, 0.0),
                zyx=ComponentData(10.0, Component.ZYX, 50.0, 60.0, 0.0),
                zyy=ComponentData(10.0, Component.ZYY, 70.0, 80.0, 0.0),
            ),
            FrequencyData(
                period=100.0,
                zxx=ComponentData(100.0, Component.ZXX, 15.0, 25.0, 0.0),
                zxy=ComponentData(100.0, Component.ZXY, 35.0, 45.0, 0.0),
                zyx=ComponentData(100.0, Component.ZYX, 55.0, 65.0, 0.0),
                zyy=ComponentData(100.0, Component.ZYY, 75.0, 85.0, 0.0),
            ),
        ],
    )

    modem_result = build_modem_data_from_stations(
        stations=[station],
        use_edi_periods=False,
        target_periods=np.array([10.0, 100.0], dtype=float),
        interpolate_extrapolate=False,
        impedance_error_value=0.05,
        impedance_error_floor=True,
        impedance_error_ceil=True,
        impedance_mode="full",
        include_tipper=False,
        include_magnetic=False,
        ignore_input_impedance_errors=True,
        wave_sign_impedance="+",
    )
    prepared_dataset = read_modem_content(
        modem_result["text"],
        source_name="prepared_modem_for_femtic.dat",
        units="m",
    )

    result = build_femtic_observe_data_from_stations(
        stations=prepared_dataset.stations,
        include_impedance=True,
        include_tipper=False,
        source_wave_sign_impedance=str(prepared_dataset.metadata.get("wave_sign_impedance", "+")),
        impedance_units_internal=str(prepared_dataset.metadata.get("impedance_units_internal", "[mV/km]/[nT]")),
    )

    lines = result["text"].splitlines()
    prepared_freqs = sorted(prepared_dataset.stations[0].frequencies, key=lambda item: item.period, reverse=True)
    mt_rows = [lines[3 + index].split("\t") for index in range(len(prepared_freqs))]
    scale = np.pi / 2500.0

    assert lines[2] == str(len(prepared_freqs))
    assert len(mt_rows) == modem_result["periods_count"] == 2
    assert float(mt_rows[0][0]) == pytest.approx(1.0 / prepared_freqs[0].period)
    assert float(mt_rows[1][0]) == pytest.approx(1.0 / prepared_freqs[1].period)
    assert float(mt_rows[0][3]) == pytest.approx(prepared_freqs[0].zxy.real * scale)
    assert float(mt_rows[0][4]) == pytest.approx(-prepared_freqs[0].zxy.imag * scale)
    assert float(mt_rows[0][11]) == pytest.approx(prepared_freqs[0].zxy.error * scale)
    assert float(mt_rows[1][11]) == pytest.approx(prepared_freqs[1].zxy.error * scale)


def test_femtic_observe_can_follow_partial_off_diagonal_modem_data():
    station = StationData(
        name="OFFDIAG",
        lat=0.0,
        lon=0.0,
        x=1000.0,
        y=2000.0,
        z=0.0,
        frequencies=[
            FrequencyData(
                period=10.0,
                zxy=ComponentData(10.0, Component.ZXY, 3.0, 4.0, 0.0),
                zyx=ComponentData(10.0, Component.ZYX, 5.0, 6.0, 0.0),
            )
        ],
    )

    modem_result = build_modem_data_from_stations(
        stations=[station],
        use_edi_periods=True,
        impedance_mode="off_diagonal",
        include_tipper=False,
        include_magnetic=False,
    )
    prepared_dataset = read_modem_content(
        modem_result["text"],
        source_name="prepared_off_diagonal.dat",
        units="m",
    )
    result = build_femtic_observe_data_from_stations(
        stations=prepared_dataset.stations,
        include_impedance=True,
        include_tipper=False,
        source_wave_sign_impedance=str(prepared_dataset.metadata.get("wave_sign_impedance", "+")),
        impedance_units_internal=str(
            prepared_dataset.metadata.get("impedance_units_internal", "[mV/km]/[nT]")
        ),
    )
    mt_tokens = result["text"].splitlines()[3].split("\t")

    assert [float(value) for value in mt_tokens[1:3]] == [0.0, 0.0]
    assert [float(value) for value in mt_tokens[7:9]] == [0.0, 0.0]
    assert [float(value) for value in mt_tokens[9:11]] == [-1.0, -1.0]
    assert [float(value) for value in mt_tokens[15:17]] == [-1.0, -1.0]
    assert result["masked_impedance_components"] == 2
