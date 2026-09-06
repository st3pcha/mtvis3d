from pathlib import Path
import numpy as np
import pytest

from mtvis.io_parsers import (
    _round_positive_monotonic,
    _take_float_tokens,
    build_modem_data_from_stations,
    build_modem_ws_model_from_stations,
    load_site_coords_from_dat,
    load_rho_content,
    load_ws_content,
    modem_covariance_to_string,
    modem_ws_model_to_string,
    model_local_bounds_to_latlon,
    project_stations_to_model_xy_m,
    read_edi_content,
    read_modem_content,
    read_edi_file,
    read_edi_folder,
    read_modem_file,
    read_topography_xyz_content,
)
from mtvis.mt_data_structures import Component, ComponentData, FrequencyData, StationData


def test_custom_model_origin_center_latlon_matches_actual_origin():
    stations = [
        StationData(name="S1", lat=25.56, lon=92.10, x=np.nan, y=np.nan, z=0.0),
        StationData(name="S2", lat=25.57, lon=92.12, x=np.nan, y=np.nan, z=0.0),
    ]
    projection = project_stations_to_model_xy_m(stations)
    projected_east = np.asarray(projection["east"], dtype=float).reshape(-1)
    projected_north = np.asarray(projection["north"], dtype=float).reshape(-1)
    for index, station in enumerate(stations):
        station.x = float(projected_east[index])
        station.y = float(projected_north[index])

    custom_east = float(projection["center_east"]) + 8000.0
    custom_north = float(projection["center_north"]) + 6000.0
    model = build_modem_ws_model_from_stations(
        stations=stations,
        core_cell_size_x=1000.0,
        core_cell_size_y=1000.0,
        horizontal_pad_count_x=1,
        horizontal_pad_first_x=1000.0,
        horizontal_pad_factor_x=1.2,
        horizontal_pad_count_y=1,
        horizontal_pad_first_y=1000.0,
        horizontal_pad_factor_y=1.2,
        vertical_count=3,
        vertical_first=100.0,
        vertical_factor=1.2,
        initial_resistivity=100.0,
        local_origin_east=custom_east,
        local_origin_north=custom_north,
        allocate_res_model=False,
    )

    projected_center = model_local_bounds_to_latlon(
        np.array([0.0]),
        np.array([0.0]),
        custom_east,
        custom_north,
        model["projection_epsg"],
    )

    assert projected_center is not None
    center_lat, center_lon = projected_center
    assert model["center_east"] == pytest.approx(custom_east)
    assert model["center_north"] == pytest.approx(custom_north)
    assert model["center_lat"] == pytest.approx(center_lat[0])
    assert model["center_lon"] == pytest.approx(center_lon[0])


def test_take_float_tokens_preserves_index_and_mid_line_stop():
    lines = [
        "# comment",
        "",
        "0.5 1.621e+06\t-3",
        "4 5 6",
        "7 8",
    ]

    values, index = _take_float_tokens(lines, 0, 5)

    np.testing.assert_allclose(values, np.array([0.5, 1.621e6, -3.0, 4.0, 5.0]))
    assert index == 4


def test_take_float_tokens_raises_with_actual_filled_count():
    with pytest.raises(ValueError, match="expected 4, got 3"):
        _take_float_tokens(["1 2", "# skip", "3"], 0, 4)


def test_round_positive_monotonic_sig_figs_preserves_padding_growth():
    values = np.array(
        [
            1000.0,
            1350.0,
            1822.5,
            2460.375,
            3321.50625,
            4484.0334375,
            6053.445140625,
            8172.15093984375,
            11032.403268789064,
        ]
    )

    rounded = _round_positive_monotonic(values, sig_figs=3)

    np.testing.assert_allclose(
        rounded,
        np.array(
            [
                1000.0,
                1350.0,
                1820.0,
                2460.0,
                3320.0,
                4480.0,
                6050.0,
                8170.0,
                11000.0,
            ]
        ),
    )


def test_read_topography_xyz_content_reads_regular_grid():
    content = "\n".join(
        [
            "0 0 10",
            "10 0 20",
            "0 5 -2",
            "10 5 0",
        ]
    )

    topo = read_topography_xyz_content(content, source_name="surface.xyz")

    assert topo["source_name"] == "surface.xyz"
    assert topo["meta"]["format"] == "regular_xyz"
    assert topo["meta"]["coordinate_system"] == "projected"
    assert topo["meta"]["nx"] == 2
    assert topo["meta"]["ny"] == 2
    assert topo["meta"]["spacing_x"] == pytest.approx(10.0)
    assert topo["meta"]["spacing_y"] == pytest.approx(5.0)
    assert topo["meta"]["has_relief"] is True
    assert topo["meta"]["has_bathymetry"] is True
    np.testing.assert_allclose(
        np.asarray(topo["z_grid"], dtype=float),
        np.array([[10.0, 20.0], [-2.0, 0.0]]),
    )


def test_read_topography_xyz_content_projects_geographic_lonlat_grid():
    content = "\n".join(
        [
            "92.0500 25.5600 1000",
            "92.0503 25.5600 1005",
            "92.0500 25.5603 1010",
            "92.0503 25.5603 1015",
        ]
    )

    topo = read_topography_xyz_content(content, source_name="geo_surface.xyz")

    assert topo["meta"]["coordinate_system"] == "geographic"
    assert topo["meta"]["model_epsg"] == 32646
    assert topo["meta"]["input_x_min"] == pytest.approx(92.05)
    assert topo["meta"]["input_y_min"] == pytest.approx(25.56)
    assert topo["meta"]["x_min"] != pytest.approx(topo["meta"]["input_x_min"])
    assert topo["meta"]["y_min"] != pytest.approx(topo["meta"]["input_y_min"])
    assert np.all(np.diff(np.asarray(topo["x_values"], dtype=float)) > 0.0)
    assert np.all(np.diff(np.asarray(topo["y_values"], dtype=float)) > 0.0)
    np.testing.assert_allclose(
        np.asarray(topo["z_grid"], dtype=float),
        np.array([[1000.0, 1005.0], [1010.0, 1015.0]]),
    )


def test_read_topography_xyz_content_reads_asc_grid_with_north_to_south_rows():
    content = "\n".join(
        [
            "ncols 3",
            "nrows 2",
            "xllcorner 1000",
            "yllcorner 2000",
            "cellsize 5",
            "NODATA_value -9999",
            "1 2 3",
            "4 5 6",
        ]
    )

    topo = read_topography_xyz_content(content, source_name="surface.asc")

    assert topo["source_name"] == "surface.asc"
    assert topo["meta"]["nx"] == 3
    assert topo["meta"]["ny"] == 2
    np.testing.assert_allclose(
        np.asarray(topo["x_values"], dtype=float),
        np.array([1002.5, 1007.5, 1012.5]),
    )
    np.testing.assert_allclose(
        np.asarray(topo["y_values"], dtype=float),
        np.array([2002.5, 2007.5]),
    )
    np.testing.assert_allclose(
        np.asarray(topo["z_grid"], dtype=float),
        np.array([[4.0, 5.0, 6.0], [1.0, 2.0, 3.0]]),
    )


def test_read_topography_xyz_content_rejects_incomplete_grid():
    content = "\n".join(
        [
            "0 0 10",
            "10 0 20",
            "0 5 -2",
        ]
    )

    with pytest.raises(ValueError, match="complete regular grid|missing nodes"):
        read_topography_xyz_content(content, source_name="surface.xyz")


def test_decimate_regular_grid_block_averages():
    from mtvis.io_parsers import _decimate_regular_grid

    x = np.array([0.0, 1.0, 2.0, 3.0])
    y = np.array([0.0, 1.0, 2.0, 3.0])
    z = np.arange(16, dtype=float).reshape(4, 4)

    x_dec, y_dec, z_dec = _decimate_regular_grid(x, y, z, 2)

    assert x_dec.tolist() == [0.5, 2.5]
    assert y_dec.tolist() == [0.5, 2.5]
    np.testing.assert_allclose(z_dec, np.array([[2.5, 4.5], [10.5, 12.5]]))

    _, _, z_same = _decimate_regular_grid(x, y, z, 1)
    assert z_same is z


def test_read_topography_decimation_block_averages():
    lines = [
        f"{ix} {iy} {iy * 4 + ix}"
        for iy in range(4)
        for ix in range(4)
    ]

    topo = read_topography_xyz_content("\n".join(lines), decimation=2)

    assert topo["meta"]["decimation_factor"] == 2
    assert topo["meta"]["nx"] == 2
    assert topo["meta"]["ny"] == 2
    np.testing.assert_allclose(
        np.asarray(topo["z_grid"], dtype=float),
        np.array([[2.5, 4.5], [10.5, 12.5]]),
    )


def test_aggregate_regular_surface_to_grid_averages_coarse_cells():
    from mtvis.io_parsers import (
        _aggregate_regular_surface_to_grid,
        _interpolate_regular_surface_to_grid,
    )

    x = np.array([0.0, 1.0, 2.0])
    y = np.array([0.0, 1.0, 2.0])
    z = np.array(
        [
            [0.0, 0.0, 0.0],
            [0.0, 90.0, 0.0],
            [0.0, 0.0, 0.0],
        ]
    )

    bilinear, _ = _interpolate_regular_surface_to_grid(x, y, z, np.array([1.0]), np.array([1.0]))
    aggregate, clipped = _aggregate_regular_surface_to_grid(
        x,
        y,
        z,
        np.array([0.0, 2.0]),
        np.array([0.0, 2.0]),
    )

    assert clipped == 0
    assert bilinear[0, 0] == pytest.approx(90.0)
    assert aggregate[0, 0] == pytest.approx(10.0)


def test_aggregate_regular_surface_to_grid_keeps_fine_cells_bilinear():
    from mtvis.io_parsers import _aggregate_regular_surface_to_grid

    x = np.array([0.0, 1.0, 2.0])
    y = np.array([0.0, 1.0, 2.0])
    z = np.array(
        [
            [0.0, 0.0, 0.0],
            [0.0, 90.0, 0.0],
            [0.0, 0.0, 0.0],
        ]
    )

    aggregate, _ = _aggregate_regular_surface_to_grid(
        x,
        y,
        z,
        np.array([0.75, 1.25]),
        np.array([0.75, 1.25]),
    )

    assert aggregate[0, 0] == pytest.approx(90.0)


def test_apply_positive_edge_taper_leaves_negative_cells_unchanged():
    from mtvis.io_parsers import _apply_positive_edge_taper

    grid = np.array(
        [
            [10.0, -5.0, 10.0],
            [20.0, 30.0, 40.0],
            [10.0, -2.0, 10.0],
        ]
    )

    tapered = _apply_positive_edge_taper(grid, 1)

    assert tapered[0, 0] == pytest.approx(30.0)
    assert tapered[1, 1] == pytest.approx(30.0)
    assert tapered[0, 1] == pytest.approx(-5.0)
    assert tapered[2, 1] == pytest.approx(-2.0)


def test_apply_positive_edge_taper_can_target_one_padding_side():
    from mtvis.io_parsers import _apply_positive_edge_taper

    grid = np.array([[10.0, 20.0], [100.0, 200.0], [100.0, 200.0]])
    tapered = _apply_positive_edge_taper(
        grid,
        {"south": 1},
        pad_count_x=0,
        pad_count_y=1,
    )

    assert tapered[0].tolist() == pytest.approx([150.0, 150.0])
    np.testing.assert_allclose(tapered[1:], grid[1:])


def test_reproject_geographic_surface_axes_uses_target_station_epsg():
    from mtvis.io_parsers import _reproject_geographic_surface_axes

    pyproj = pytest.importorskip("pyproj")
    meta = {
        "coordinate_system": "geographic",
        "input_x_min": 92.0,
        "input_x_max": 92.4,
        "input_y_min": 25.5,
        "input_y_max": 25.9,
        "center_lon": 92.2,
        "center_lat": 25.7,
    }

    result = _reproject_geographic_surface_axes(meta, 5, 5, 32646)

    assert result is not None
    east_axis, north_axis = result
    transformer = pyproj.Transformer.from_crs(
        pyproj.CRS.from_epsg(4326),
        pyproj.CRS.from_epsg(32646),
        always_xy=True,
    )
    lon = np.linspace(92.0, 92.4, 5)
    lat = np.linspace(25.5, 25.9, 5)
    expected_east, _ = transformer.transform(lon, np.full(lon.shape, 25.7))
    _, expected_north = transformer.transform(np.full(lat.shape, 92.2), lat)
    np.testing.assert_allclose(east_axis, expected_east)
    np.testing.assert_allclose(north_axis, expected_north)

    other = _reproject_geographic_surface_axes(meta, 5, 5, 32645)
    assert other is not None
    assert not np.allclose(other[0], east_axis)


def test_reproject_geographic_surface_axes_skips_projected_and_missing_epsg():
    from mtvis.io_parsers import _reproject_geographic_surface_axes

    assert _reproject_geographic_surface_axes(
        {"coordinate_system": "projected"}, 5, 5, 32646
    ) is None
    geographic_meta = {
        "coordinate_system": "geographic",
        "input_x_min": 92.0,
        "input_x_max": 92.4,
        "input_y_min": 25.5,
        "input_y_max": 25.9,
        "center_lon": 92.2,
        "center_lat": 25.7,
    }
    assert _reproject_geographic_surface_axes(geographic_meta, 5, 5, None) is None


def test_topography_display_latlon_uses_believed_coordinate_system():
    from mtvis.io_parsers import _topography_display_latlon

    meta = {
        "coordinate_system": "geographic",
        "input_x_min": 92.0,
        "input_x_max": 92.4,
        "input_y_min": 25.5,
        "input_y_max": 25.9,
    }
    x_idx = np.array([0, 2, 4])
    y_idx = np.array([0, 4])

    result = _topography_display_latlon(
        meta,
        np.zeros(5, dtype=float),
        np.zeros(5, dtype=float),
        x_idx,
        y_idx,
        None,
    )

    assert result is not None
    lat_grid, lon_grid = result
    np.testing.assert_allclose(lon_grid[0], np.linspace(92.0, 92.4, 5)[x_idx])
    np.testing.assert_allclose(lat_grid[:, 0], np.linspace(25.5, 25.9, 5)[y_idx])


def test_build_modem_ws_model_geographic_relief_reports_station_epsg():
    pytest.importorskip("pyproj")
    stations = [
        StationData(
            name="ST01", lat=25.69, lon=92.19, x=np.nan, y=np.nan, z=0.0,
            frequencies=[]
        ),
        StationData(
            name="ST02", lat=25.71, lon=92.21, x=np.nan, y=np.nan, z=0.0,
            frequencies=[]
        ),
    ]
    projection = project_stations_to_model_xy_m(stations)
    for station, east_value, north_value in zip(
        stations,
        np.asarray(projection["x"], dtype=float),
        np.asarray(projection["y"], dtype=float),
    ):
        station.x = float(east_value)
        station.y = float(north_value)

    topography = {
        "source_name": "geo_surface.xyz",
        "x_values": [0.0, 1.0, 2.0],
        "y_values": [0.0, 1.0, 2.0],
        "z_grid": [[10.0] * 3 for _ in range(3)],
        "meta": {
            "coordinate_system": "geographic",
            "model_epsg": 32646,
            "center_lon": 92.2,
            "center_lat": 25.7,
            "input_x_min": 92.1,
            "input_x_max": 92.3,
            "input_y_min": 25.6,
            "input_y_max": 25.8,
        },
    }

    model = build_modem_ws_model_from_stations(
        stations=stations,
        core_cell_size_x=1000.0,
        core_cell_size_y=1000.0,
        horizontal_pad_count_x=0,
        horizontal_pad_first_x=1000.0,
        horizontal_pad_factor_x=1.0,
        horizontal_pad_count_y=0,
        horizontal_pad_first_y=1000.0,
        horizontal_pad_factor_y=1.0,
        vertical_count=2,
        vertical_first=100.0,
        vertical_factor=1.0,
        initial_resistivity=100.0,
        core_count_x=4,
        core_count_y=4,
        core_margin_cells=0,
        local_origin_east=0.0,
        local_origin_north=0.0,
        topography=topography,
    )

    assert model["topography_active"] is True
    assert model["topography_coordinate_system"] == "geographic"
    assert model["topography_projected_with_epsg"] == projection["model_epsg"]
    assert model["topography_alignment_residual_m"] < 1.0


def test_fit_air_to_relief_uniform_matches_existing_trim():
    from mtvis.io_parsers import _fit_air_to_relief

    first_cell = 50.0
    target = 230.0
    count = int(np.ceil(target / first_cell - 1e-12))

    fitted, info = _fit_air_to_relief(
        np.full(count, first_cell),
        target,
    )

    expected_top_to_bottom = np.full(count, first_cell)
    expected_top_to_bottom[0] -= count * first_cell - target
    assert fitted[::-1] == pytest.approx(expected_top_to_bottom)
    assert info == {"excess_cells_dropped": 0, "autofill_height_m": 0.0}


def test_fit_air_to_relief_reports_overshoot_and_undershoot():
    from mtvis.io_parsers import _fit_air_to_relief

    fitted, info = _fit_air_to_relief(np.full(10, 50.0), 120.0)
    assert float(np.sum(fitted)) == pytest.approx(120.0)
    assert info["excess_cells_dropped"] == 10 - fitted.size

    fitted, info = _fit_air_to_relief(np.array([50.0, 50.0]), 230.0)
    assert float(np.sum(fitted)) == pytest.approx(230.0)
    assert info["autofill_height_m"] == pytest.approx(130.0)


def test_localize_relief_extremes_site_core_padding():
    from mtvis.io_parsers import _localize_relief_extremes

    grid = np.array(
        [
            [10.0, 11.0, 12.0, 13.0],
            [14.0, 100.0, 200.0, 15.0],
            [16.0, 300.0, 50.0, 17.0],
            [18.0, 19.0, 20.0, 21.0],
        ],
        dtype=float,
    )

    extremes = _localize_relief_extremes(
        grid,
        np.array([1, 2]),
        np.array([1, 2]),
        (1, 3, 1, 3),
    )

    assert extremes["site_min"] == pytest.approx(50.0)
    assert extremes["site_max"] == pytest.approx(100.0)
    assert extremes["core_max"] == pytest.approx(300.0)
    assert extremes["pad_min"] == pytest.approx(10.0)
    assert extremes["pad_max"] == pytest.approx(21.0)


def test_build_modem_ws_model_custom_air_blocks_fit_and_extremes():
    stations = [
        StationData(
            name="ST01", lat=0.0, lon=0.0, x=-5.0, y=-5.0, z=0.0,
            frequencies=[]
        ),
        StationData(
            name="ST02", lat=0.0, lon=0.0, x=5.0, y=5.0, z=0.0,
            frequencies=[]
        ),
    ]
    topography = {
        "source_name": "surface.xyz",
        "x_values": [-5.0, 5.0],
        "y_values": [-5.0, 5.0],
        "z_grid": [[0.0, 14.0], [0.0, 14.0]],
        "meta": {"format": "regular_xyz"},
    }

    model = build_modem_ws_model_from_stations(
        stations=stations,
        core_cell_size_x=10.0,
        core_cell_size_y=10.0,
        horizontal_pad_count_x=0,
        horizontal_pad_first_x=10.0,
        horizontal_pad_factor_x=1.0,
        horizontal_pad_count_y=0,
        horizontal_pad_first_y=10.0,
        horizontal_pad_factor_y=1.0,
        vertical_count=1,
        vertical_first=10.0,
        vertical_factor=1.0,
        initial_resistivity=100.0,
        core_count_x=2,
        core_count_y=2,
        core_margin_cells=0,
        local_origin_east=0.0,
        local_origin_north=0.0,
        topography=topography,
        air_first_cell=2.0,
        air_blocks=[{"count": 20, "factor": 1.0}],
    )

    assert model["topography_air_layers"] == 7
    assert model["sea_level_depth_m"] == pytest.approx(14.0)
    assert model["dz"][:7].tolist() == pytest.approx([2.0] * 7)
    assert model["air_excess_cells_dropped"] == 13
    assert model["air_autofill_height_m"] == pytest.approx(0.0)
    assert model["relief_extremes_m"]["site_max"] is not None


def test_read_modem_file_skips_short_rows(tmp_path: Path):
    content = "\n".join(
        [
            "# header",
            "1.0 ST01 0 0 1000 2000 0 ZXY 1.0 2.0",  # 10 fields -> should be skipped
            "2.0 ST01 0 0 1000 2000 0 ZXY 3.0 4.0 0.1",  # 11 fields -> valid
        ]
    )
    file_path = tmp_path / "sample.dat"
    file_path.write_text(content, encoding="utf-8")

    dataset = read_modem_file(str(file_path), units="km")
    assert len(dataset.stations) == 1
    st = dataset.stations[0]
    assert st.name == "ST01"
    assert len(st.frequencies) == 1
    assert st.frequencies[0].zxy is not None
    assert st.frequencies[0].zxy.real == 3.0


def test_read_modem_content_skips_short_rows():
    content = "\n".join(
        [
            "# header",
            "1.0 ST01 0 0 1000 2000 0 ZXY 1.0 2.0",
            "2.0 ST01 0 0 1000 2000 0 ZXY 3.0 4.0 0.1",
        ]
    )
    dataset = read_modem_content(content, source_name="inline.dat", units="km")
    assert len(dataset.stations) == 1
    station = dataset.stations[0]
    assert station.name == "ST01"
    assert len(station.frequencies) == 1
    assert station.frequencies[0].zxy is not None
    assert station.frequencies[0].zxy.real == 3.0

    unswapped = read_modem_content(
        content,
        source_name="inline.dat",
        units="km",
        swap_xy_to_internal=False,
    )
    assert unswapped.stations[0].x == pytest.approx(1.0)
    assert unswapped.stations[0].y == pytest.approx(2.0)


def test_read_modem_content_normalizes_impedance_units_from_v_per_m_over_t():
    content = "\n".join(
        [
            "# header",
            "> Full_Impedance",
            "> exp(+i\\omega t)",
            "> [V/m]/[T]",
            "> 0",
            "2.0 ST01 0 0 1000 2000 0 ZXY 1000.0 0.0 100.0",
            "2.0 ST01 0 0 1000 2000 0 ZYX 2000.0 0.0 200.0",
        ]
    )

    dataset = read_modem_content(content, source_name="inline_units.dat", units="m")
    station = dataset.stations[0]
    freq = station.frequencies[0]

    assert dataset.metadata["impedance_units_internal"] == "[mV/km]/[nT]"
    assert freq.zxy is not None
    assert freq.zyx is not None
    assert freq.zxy.real == pytest.approx(1.0)
    assert freq.zxy.error == pytest.approx(0.1)


def test_load_site_coords_from_dat_without_pandas(tmp_path: Path):
    content = "\n".join(
        [
            "# header",
            "1.0 ST01 0 0 1000 2000 0 ZXY 1.0 0.0 0.1",
            "1.0 ST01 0 0 1000 2000 0 ZYX 2.0 0.0 0.1",
            "1.0 ST02 0 0 3000 4000 -500 ZXY 3.0 0.0 0.1",
        ]
    )
    file_path = tmp_path / "coords.dat"
    file_path.write_text(content, encoding="utf-8")

    coords_km = load_site_coords_from_dat(str(file_path), units="km")
    coords_m = load_site_coords_from_dat(str(file_path), units="m")

    assert coords_km is not None
    assert coords_m is not None
    assert coords_km.shape == (2, 3)
    assert coords_m.shape == (2, 3)
    np.testing.assert_allclose(coords_km, np.array([[2.0, 1.0, 0.0], [4.0, 3.0, -0.5]]))
    np.testing.assert_allclose(coords_m, np.array([[2000.0, 1000.0, 0.0], [4000.0, 3000.0, -500.0]]))


def test_read_modem_content_reads_wave_signs_from_headers():
    content = "\n".join(
        [
            "# header",
            "> Full_Impedance",
            "> exp(-i\\omega t)",
            "> [mV/km]/[nT]",
            "> 0",
            "2.0 ST01 0 0 1000 2000 0 ZXY 1.0 0.0 0.1",
            "2.0 ST01 0 0 1000 2000 0 ZYX 2.0 0.0 0.2",
            "> Full_Vertical_Components",
            "> exp(+i\\omega t)",
            "> []",
            "> 0",
            "2.0 ST01 0 0 1000 2000 0 TX 0.1 0.0 0.01",
            "> Full_Interstation_TF",
            "> exp(-i\\omega t)",
            "> []",
            "> 0",
            "2.0 ST01 0 0 1000 2000 0 BASE 0 0 1500 2500 0 MXX 0.7 -0.1 0.02",
        ]
    )

    dataset = read_modem_content(content, source_name="inline_signs.dat", units="m")

    assert dataset.metadata["wave_sign_impedance"] == "-"
    assert dataset.metadata["wave_sign_tipper"] == "+"
    assert dataset.metadata["wave_sign_magnetic"] == "-"


def test_read_modem_content_splits_concatenated_station_z_and_remote_name():
    content = "\n".join(
        [
            "# header",
            "> Full_Interstation_TF",
            "> exp(-i\\omega t)",
            "> []",
            "> 0",
            (
                "5.000000E+03 S12429 0.000 0.000 -58000.000 -38000.000 "
                "0.000S10101 0.000 0.000 -150000.000 -150000.000 0.000 "
                "MXX 8.425532E-03 -1.196621E-02 1.000000E+13 "
                "0.000 90.000 0.000 90.000"
            ),
        ]
    )

    dataset = read_modem_content(content, source_name="inline_concat.dat", units="m")

    station = dataset.stations[0]
    freq = station.frequencies[0]
    assert station.name == "S12429"
    assert station.remote_name == "S10101"
    assert station.x == pytest.approx(-38000.0)
    assert station.y == pytest.approx(-58000.0)
    assert freq.mxx is not None
    assert freq.mxx.real == pytest.approx(8.425532e-03)
    assert freq.mxx.imag == pytest.approx(-1.196621e-02)
    assert freq.mxx.error == pytest.approx(1.0e13)


def test_read_modem_content_keeps_decimal_station_z_separate_from_remote_name():
    content = "\n".join(
        [
            "# header",
            "> Full_Interstation_TF",
            "> exp(-i\\omega t)",
            "> []",
            "> 0",
            (
                "1.00000e-01 S10101 0.000000 0.000000 -150000.000 150000.000 "
                "0.000 S10101 0.000000 0.000000 -150000.000 150000.000 "
                "0.000 MXX 0.000000e+00 0.000000e+00 1.000000e+00"
            ),
        ]
    )

    dataset = read_modem_content(content, source_name="inline_decimal_z.dat", units="m")

    station = dataset.stations[0]
    freq = station.frequencies[0]
    assert station.name == "S10101"
    assert station.remote_name == "S10101"
    assert station.z == pytest.approx(0.0)
    assert freq.mxx is not None
    assert freq.mxx.error == pytest.approx(1.0)


def test_station_apparent_resistivity_uses_internal_mv_per_km_over_nt_units():
    station = StationData(
        name="ST01",
        lat=0.0,
        lon=0.0,
        x=0.0,
        y=0.0,
        z=0.0,
        frequencies=[
            FrequencyData(
                period=2.0,
                zxy=ComponentData(
                    period=2.0,
                    component=Component.ZXY,
                    real=1.0,
                    imag=0.0,
                    error=0.1,
                ),
                zyx=ComponentData(
                    period=2.0,
                    component=Component.ZYX,
                    real=2.0,
                    imag=0.0,
                    error=0.2,
                ),
            )
        ],
    )

    assert station.get_rho_xy(is_log=False) == pytest.approx([0.4])
    assert station.get_rho_yx(is_log=False) == pytest.approx([1.6])
    assert station.get_rho_xy(is_log=True) == pytest.approx([np.log10(0.4)])


def test_load_ws_content_linear():
    ws_text = "\n".join(
        [
            "# mtvis model_top_elevation_m=1432.5 sea_level_depth_m=1432.5 air_layers=4 relief_min_m=850 relief_max_m=1432.5",
            "2 3 2 0 LINEAR",
            "1000 1000",
            "1000 2000 3000",
            "50 100",
            "",
            "1 2",
            "3 4",
            "5 6",
            "",
            "7 8",
            "9 10",
            "11 12",
            "",
            "-1000 -2000 0",
            "0.0",
        ]
    )

    grid = load_ws_content(ws_text, source_name="inline.ws", units="km")
    assert grid is not None
    assert grid.GetDimensions() == (4, 3, 3)
    assert grid.GetNumberOfCells() == 12

    resistivity = grid.GetCellData().GetArray("resistivity")
    assert resistivity is not None
    assert resistivity.GetNumberOfTuples() == 12
    assert float(resistivity.GetTuple1(0)) == 2.0
    assert float(resistivity.GetTuple1(11)) == 11.0
    assert [float(resistivity.GetTuple1(i)) for i in range(6)] == pytest.approx(
        [2.0, 4.0, 6.0, 1.0, 3.0, 5.0]
    )

    unswapped_grid = load_ws_content(
        ws_text,
        source_name="inline.ws",
        units="km",
        swap_xy_to_internal=False,
    )
    assert unswapped_grid.GetDimensions() == (3, 4, 3)
    unswapped_resistivity = unswapped_grid.GetCellData().GetArray("resistivity")
    assert [
        float(unswapped_resistivity.GetTuple1(i)) for i in range(6)
    ] == pytest.approx([5.0, 6.0, 3.0, 4.0, 1.0, 2.0])
    model_top = grid.GetFieldData().GetArray("model_top_elevation_m")
    assert model_top is not None
    assert model_top.GetTuple1(0) == pytest.approx(1432.5)


def test_modem_ws_model_roundtrip_uses_north_then_east_file_order():
    dx = np.array([100.0, 200.0], dtype=float)  # easting widths
    dy = np.array([10.0, 20.0, 30.0], dtype=float)  # northing widths
    dz = np.array([5.0], dtype=float)
    res_model = np.array(
        [
            [
                [11.0, 12.0],
                [21.0, 22.0],
                [31.0, 32.0],
            ]
        ],
        dtype=float,
    )
    origin = (1000.0, 2000.0, 50.0)  # east, north, z in internal convention

    ws_text = modem_ws_model_to_string(
        dx=dx,
        dy=dy,
        dz=dz,
        res_model=res_model,
        origin=origin,
        rotation=0.0,
        comment="# roundtrip",
    )
    lines = ws_text.splitlines()

    assert lines[1] == "3 2 1 0 LINEAR"
    assert lines[2] == "10 20 30"
    assert lines[3] == "100 200"
    assert lines[6] == "31 21 11"
    assert lines[7] == "32 22 12"
    assert lines[9].split() == ["2000.000000", "1000.000000", "50.000000"]

    grid = load_ws_content(ws_text, source_name="roundtrip.ws", units="m")
    assert grid is not None
    assert grid.GetDimensions() == (3, 4, 2)

    resistivity = grid.GetCellData().GetArray("resistivity")
    values = [float(resistivity.GetTuple1(i)) for i in range(resistivity.GetNumberOfTuples())]
    assert values == pytest.approx(res_model.reshape(-1).tolist())

    x_coords = [float(grid.GetXCoordinates().GetTuple1(i)) for i in range(grid.GetXCoordinates().GetNumberOfTuples())]
    y_coords = [float(grid.GetYCoordinates().GetTuple1(i)) for i in range(grid.GetYCoordinates().GetNumberOfTuples())]
    z_coords = [float(grid.GetZCoordinates().GetTuple1(i)) for i in range(grid.GetZCoordinates().GetNumberOfTuples())]

    assert x_coords == pytest.approx([1000.0, 1100.0, 1300.0])
    assert y_coords == pytest.approx([2000.0, 2010.0, 2030.0, 2060.0])
    assert z_coords == pytest.approx([50.0, 55.0])


def test_load_rho_content_supports_loge_and_spaced_blank_blocks():
    rho_text = "\n".join(
        [
            "# test rho",
            "2 1 1 0 LOGE",
            "1000 2000",
            "3000",
            "4000",
            "   ",
            f"{np.log(10.0):.12g} {np.log(100.0):.12g}",
            "   ",
            "-500 -600 0",
        ]
    )

    grid = load_rho_content(rho_text, source_name="inline.rho")
    assert grid is not None
    assert grid.GetDimensions() == (2, 3, 2)
    assert grid.GetNumberOfCells() == 2

    resistivity = grid.GetCellData().GetArray("resistivity")
    assert resistivity is not None
    values = [float(resistivity.GetTuple1(i)) for i in range(resistivity.GetNumberOfTuples())]
    assert values == pytest.approx([100.0, 10.0], rel=1e-5, abs=1e-5)


def test_load_rho_content_rejects_vtk_cell_connectivity_as_header():
    vtk_cell_row = "8 0 1 2 3 4 5 6 7"

    assert load_rho_content(vtk_cell_row, source_name="wrong.rho") is None


def test_read_edi_file_impedance_components():
    file_path = Path("test_files/125-116.edi")
    dataset = read_edi_file(str(file_path))

    assert len(dataset.stations) == 1
    station = dataset.stations[0]

    assert station.name == "125-116"
    assert station.x == station.lon
    assert station.y == station.lat
    assert station.z == 750.0
    assert len(station.frequencies) > 0
    assert any(freq.zxy is not None for freq in station.frequencies)
    assert any(freq.zyx is not None for freq in station.frequencies)


def test_read_edi_file_tipper_components():
    file_path = Path("test_files/DM0wFIN_W.EDI")
    dataset = read_edi_file(str(file_path))

    assert len(dataset.stations) == 1
    station = dataset.stations[0]

    assert station.name == "DM0"
    assert len(station.frequencies) > 0
    assert any(freq.tx is not None for freq in station.frequencies)
    assert any(freq.ty is not None for freq in station.frequencies)


def test_read_edi_file_horizontal_magnetic_tensor_components():
    file_path = Path("test_files/125-116.edi")
    dataset = read_edi_file(str(file_path))

    assert len(dataset.stations) == 1
    station = dataset.stations[0]

    assert len(station.frequencies) > 0
    assert any(freq.mxx is not None for freq in station.frequencies)
    assert any(freq.mxy is not None for freq in station.frequencies)
    assert any(freq.myx is not None for freq in station.frequencies)
    assert any(freq.myy is not None for freq in station.frequencies)


def test_read_edi_content_remote_reference_block():
    content = "\n".join(
        [
            "{",
            '  "Site": "RH_TEST",',
            '  "RH": {',
            '    "FileName": "BASE001",',
            '    "Latitude": 52.107083333333335,',
            '    "Longitude": 118.97058333333334,',
            '    "Elevation": 645.0',
            "  }",
            "}",
            ">HEAD",
            "  DATAID=RH_TEST",
            "  LAT=52:30:00N",
            "  LONG=119:30:00E",
            "  ELEV=100",
            "",
            ">=MTSECT",
            "  NFREQ=1",
            "",
            ">FREQ // 1",
            "  1.0",
            "",
            ">MXXR // 1",
            "  1.0",
            ">MXXI // 1",
            "  -1.0",
            "",
            ">END",
        ]
    )

    dataset = read_edi_content(content, source_name="inline.edi")
    station = dataset.stations[0]

    assert station.remote_name == "BASE001"
    assert np.isclose(station.remote_lat, 52.107083333333335)
    assert np.isclose(station.remote_lon, 118.97058333333334)
    assert np.isclose(station.remote_elevation, 645.0)
    assert station.frequencies[0].mxx is not None


def test_read_edi_folder_reads_multiple_files():
    dataset = read_edi_folder("test_files")
    station_names = {station.name for station in dataset.stations}

    assert len(dataset.stations) >= 4
    assert "125-116" in station_names
    assert "175-110" in station_names
    assert "DM0" in station_names


def test_read_edi_file_partial_only_tipper(tmp_path: Path):
    content = "\n".join(
        [
            ">HEAD",
            "  DATAID=T_ONLY",
            "  LAT=55:00:00",
            "  LONG=33:00:00",
            "  ELEV=123",
            "  EMPTY=1.0E+32",
            "",
            ">=MTSECT",
            "  NFREQ=2",
            "",
            ">FREQ // 2",
            "  1.0 0.5",
            "",
            ">TXR.EXP // 2",
            "  0.1 0.2",
            ">TXI.EXP // 2",
            "  -0.3 -0.4",
            ">TYR.EXP // 2",
            "  0.5 0.6",
            ">TYI.EXP // 2",
            "  -0.7 -0.8",
            "",
            ">END",
        ]
    )
    file_path = tmp_path / "t_only.edi"
    file_path.write_text(content, encoding="utf-8")

    dataset = read_edi_file(str(file_path))
    station = dataset.stations[0]

    assert station.name == "T_ONLY"
    assert len(station.frequencies) == 2
    assert any(f.tx is not None for f in station.frequencies)
    assert any(f.ty is not None for f in station.frequencies)
    assert all(f.zxx is None and f.zxy is None and f.zyx is None and f.zyy is None for f in station.frequencies)


def test_read_edi_file_partial_only_impedance_no_var(tmp_path: Path):
    content = "\n".join(
        [
            ">HEAD",
            "  DATAID=Z_ONLY",
            "  LAT=54:30:00",
            "  LONG=32:30:00",
            "  ELEV=321",
            "",
            ">=MTSECT",
            "  NFREQ=2",
            "",
            ">FREQ // 2",
            "  10.0 1.0",
            "",
            ">ZXYR // 2",
            "  1.0 2.0",
            ">ZXYI // 2",
            "  -3.0 -4.0",
            "",
            ">END",
        ]
    )
    file_path = tmp_path / "z_only.edi"
    file_path.write_text(content, encoding="utf-8")

    dataset = read_edi_file(str(file_path))
    station = dataset.stations[0]

    assert station.name == "Z_ONLY"
    assert len(station.frequencies) == 2
    assert all(f.zxy is not None for f in station.frequencies)
    assert all(f.zxy.error == 0.0 for f in station.frequencies)
    assert all(f.tx is None and f.ty is None for f in station.frequencies)


def test_read_edi_file_latlon_with_direction_suffix(tmp_path: Path):
    content = "\n".join(
        [
            ">HEAD",
            "  DATAID=DIR_COORDS",
            "  LAT=52:30:00N",
            "  LONG=119:30:00E",
            "  ELEV=100",
            "",
            ">=MTSECT",
            "  NFREQ=1",
            "",
            ">FREQ // 1",
            "  1.0",
            "",
            ">ZXYR // 1",
            "  1.0",
            ">ZXYI // 1",
            "  -1.0",
            "",
            ">END",
        ]
    )
    file_path = tmp_path / "dir_coords.edi"
    file_path.write_text(content, encoding="utf-8")

    dataset = read_edi_file(str(file_path))
    station = dataset.stations[0]

    assert station.lat == 52.5
    assert station.lon == 119.5


def test_read_edi_content_reads_signconvention_metadata():
    content = "\n".join(
        [
            ">HEAD",
            "  DATAID=SIGN_TEST",
            "  LAT=52:30:00N",
            "  LONG=119:30:00E",
            "  ELEV=100",
            "",
            ">INFO",
            "  SIGNCONVENTION=-",
            "",
            ">=MTSECT",
            "  NFREQ=1",
            "",
            ">FREQ // 1",
            "  1.0",
            "",
            ">ZXYR // 1",
            "  1.0",
            ">ZXYI // 1",
            "  -1.0",
            "",
            ">END",
        ]
    )

    dataset = read_edi_content(content, source_name="sign_test.edi")

    assert dataset.metadata["wave_sign_impedance"] == "-"
    assert dataset.metadata["wave_sign_tipper"] == "-"
    assert dataset.metadata["wave_sign_magnetic"] == "-"
    assert dataset.metadata["wave_sign_impedance_source"] == "header"


def test_read_edi_content_infers_signconvention_from_impedance_when_missing():
    content = "\n".join(
        [
            ">HEAD",
            "  DATAID=INFER_SIGN_TEST",
            "  LAT=52:30:00N",
            "  LONG=119:30:00E",
            "  ELEV=100",
            "",
            ">=MTSECT",
            "  NFREQ=1",
            "",
            ">FREQ // 1",
            "  1.0",
            "",
            ">ZXYR // 1",
            "  1.0",
            ">ZXYI // 1",
            "  1.0",
            ">ZYXR // 1",
            "  -1.0",
            ">ZYXI // 1",
            "  -1.0",
            "",
            ">END",
        ]
    )

    dataset = read_edi_content(content, source_name="infer_sign_test.edi")

    assert dataset.metadata["wave_sign_impedance"] == "+"
    assert dataset.metadata["wave_sign_tipper"] == "+"
    assert dataset.metadata["wave_sign_magnetic"] == "+"
    assert dataset.metadata["wave_sign_impedance_source"] == "inferred_from_impedance"


def test_read_edi_content_defaults_signconvention_metadata_to_plus_without_impedance():
    content = "\n".join(
        [
            ">HEAD",
            "  DATAID=DEFAULT_SIGN_TEST",
            "  LAT=52:30:00N",
            "  LONG=119:30:00E",
            "  ELEV=100",
            "",
            ">=MTSECT",
            "  NFREQ=1",
            "",
            ">FREQ // 1",
            "  1.0",
            "",
            ">TXR.EXP // 1",
            "  0.1",
            ">TXI.EXP // 1",
            "  -0.2",
            "",
            ">END",
        ]
    )

    dataset = read_edi_content(content, source_name="default_sign_test.edi")

    assert dataset.metadata["wave_sign_impedance"] == "+"
    assert dataset.metadata["wave_sign_tipper"] == "+"
    assert dataset.metadata["wave_sign_magnetic"] == "+"
    assert dataset.metadata["wave_sign_impedance_source"] == "default"


def test_build_modem_data_from_stations_applies_error_ceil():
    station = StationData(
        name="ST01",
        lat=52.0,
        lon=119.0,
        x=0.0,
        y=0.0,
        z=0.0,
        frequencies=[
            FrequencyData(
                period=1.0,
                zxy=ComponentData(
                    period=1.0,
                    component=Component.ZXY,
                    real=3.0,
                    imag=4.0,
                    error=50.0,
                ),
                zyx=ComponentData(
                    period=1.0,
                    component=Component.ZYX,
                    real=0.0,
                    imag=20.0,
                    error=50.0,
                ),
            )
        ],
    )

    with_ceil = build_modem_data_from_stations(
        stations=[station],
        use_edi_periods=True,
        impedance_error_value=0.05,
        impedance_error_floor=True,
        impedance_error_ceil=True,
    )
    without_ceil = build_modem_data_from_stations(
        stations=[station],
        use_edi_periods=True,
        impedance_error_value=0.05,
        impedance_error_floor=True,
        impedance_error_ceil=False,
    )

    zxy_with_ceil = next(
        line for line in with_ceil["text"].splitlines() if " ZXY " in line
    )
    zxy_without_ceil = next(
        line for line in without_ceil["text"].splitlines() if " ZXY " in line
    )

    error_with_ceil = float(zxy_with_ceil.split()[-1])
    error_without_ceil = float(zxy_without_ceil.split()[-1])

    assert np.isclose(error_with_ceil, 10.0)
    assert np.isclose(error_without_ceil, 50.0)


def test_impedance_errors_use_only_available_off_diagonal_components():
    station = StationData(
        name="ST01",
        lat=52.0,
        lon=119.0,
        x=0.0,
        y=0.0,
        z=0.0,
        frequencies=[
            FrequencyData(
                period=1.0,
                zyy=ComponentData(1.0, Component.ZYY, 2.0, 0.0, 0.0),
            ),
            FrequencyData(
                period=10.0,
                zxy=ComponentData(10.0, Component.ZXY, 3.0, 4.0, 50.0),
                zyy=ComponentData(10.0, Component.ZYY, 2.0, 0.0, 50.0),
            ),
        ],
    )

    result = build_modem_data_from_stations(
        stations=[station],
        use_edi_periods=True,
        impedance_error_value=0.05,
        impedance_error_floor=True,
        impedance_error_ceil=True,
    )
    lines = result["text"].splitlines()
    zxy_line = next(line for line in lines if " ZXY " in line)
    zyy_lines = [line for line in lines if " ZYY " in line]

    assert np.isclose(float(zxy_line.split()[-1]), 5.0)
    assert len(zyy_lines) == 1
    assert np.isclose(float(zyy_lines[0].split()[-1]), 5.0)


def test_build_modem_data_from_stations_can_ignore_input_impedance_errors():
    station = StationData(
        name="ST01",
        lat=52.0,
        lon=119.0,
        x=1000.0,
        y=2000.0,
        z=0.0,
        frequencies=[
            FrequencyData(
                period=1.0,
                zxy=ComponentData(1.0, Component.ZXY, 3.0, 4.0, 2.0e15),
                zyx=ComponentData(1.0, Component.ZYX, 0.0, 20.0, 2.0e15),
            )
        ],
    )

    result = build_modem_data_from_stations(
        stations=[station],
        use_edi_periods=True,
        impedance_mode="off_diagonal",
        impedance_error_value=0.1,
        impedance_error_floor=True,
        impedance_error_ceil=False,
        ignore_input_impedance_errors=True,
    )

    zxy_line = next(line for line in result["text"].splitlines() if " ZXY " in line)
    assert np.isclose(float(zxy_line.split()[-1]), 1.0)


def test_build_modem_data_from_stations_can_ignore_input_tipper_and_magnetic_errors():
    station = StationData(
        name="ST01",
        lat=52.0,
        lon=119.0,
        x=1000.0,
        y=2000.0,
        z=0.0,
        remote_name="BASE01",
        remote_lat=51.95,
        remote_lon=118.95,
        remote_elevation=10.0,
        frequencies=[
            FrequencyData(
                period=1.0,
                tx=ComponentData(1.0, Component.TX, 0.1, -0.2, 2.0e15),
                ty=ComponentData(1.0, Component.TY, 0.3, -0.4, 2.0e15),
                mxx=ComponentData(1.0, Component.MXX, 0.7, -0.1, 2.0e15),
                mxy=ComponentData(1.0, Component.MXY, 0.2, 0.3, 2.0e15),
                myx=ComponentData(1.0, Component.MYX, -0.2, 0.4, 2.0e15),
                myy=ComponentData(1.0, Component.MYY, 0.8, -0.5, 2.0e15),
            )
        ],
    )

    result = build_modem_data_from_stations(
        stations=[station],
        use_edi_periods=True,
        impedance_mode="none",
        include_tipper=True,
        include_magnetic=True,
        tipper_default_error=0.03,
        ignore_input_tipper_errors=True,
        ignore_input_magnetic_errors=True,
    )

    tx_line = next(line for line in result["text"].splitlines() if " TX " in line)
    mxx_line = next(line for line in result["text"].splitlines() if " MXX " in line)

    assert np.isclose(float(tx_line.split()[-1]), 0.03)
    assert np.isclose(float(mxx_line.split()[-1]), 0.05)


def test_build_modem_data_from_stations_error_floor_controls_all_components():
    station = StationData(
        name="ST01",
        lat=52.0,
        lon=119.0,
        x=1000.0,
        y=2000.0,
        z=0.0,
        remote_name="BASE01",
        remote_lat=51.95,
        remote_lon=118.95,
        remote_elevation=10.0,
        frequencies=[
            FrequencyData(
                period=1.0,
                tx=ComponentData(1.0, Component.TX, 0.1, -0.2, 0.01),
                mxx=ComponentData(1.0, Component.MXX, 0.7, -0.1, 0.02),
            )
        ],
    )

    floor_on = build_modem_data_from_stations(
        stations=[station],
        use_edi_periods=True,
        impedance_mode="none",
        include_tipper=True,
        include_magnetic=True,
        impedance_error_floor=True,
        tipper_default_error=0.03,
        magnetic_default_error=0.05,
    )
    floor_off = build_modem_data_from_stations(
        stations=[station],
        use_edi_periods=True,
        impedance_mode="none",
        include_tipper=True,
        include_magnetic=True,
        impedance_error_floor=False,
        tipper_default_error=0.03,
        magnetic_default_error=0.05,
    )

    tx_floor_on = next(line for line in floor_on["text"].splitlines() if " TX " in line)
    mxx_floor_on = next(line for line in floor_on["text"].splitlines() if " MXX " in line)
    tx_floor_off = next(line for line in floor_off["text"].splitlines() if " TX " in line)
    mxx_floor_off = next(line for line in floor_off["text"].splitlines() if " MXX " in line)

    assert np.isclose(float(tx_floor_on.split()[-1]), 0.03)
    assert np.isclose(float(mxx_floor_on.split()[-1]), 0.05)
    assert np.isclose(float(tx_floor_off.split()[-1]), 0.01)
    assert np.isclose(float(mxx_floor_off.split()[-1]), 0.02)


def test_build_modem_data_from_stations_supports_offdiag_tipper_and_magnetic():
    station = StationData(
        name="ST01",
        lat=52.0,
        lon=119.0,
        x=0.0,
        y=0.0,
        z=0.0,
        remote_name="BASE01",
        remote_lat=51.95,
        remote_lon=118.95,
        remote_elevation=10.0,
        frequencies=[
            FrequencyData(
                period=1.0,
                zxx=ComponentData(1.0, Component.ZXX, 1.0, 0.0, 0.1),
                zxy=ComponentData(1.0, Component.ZXY, 3.0, 4.0, 0.2),
                zyx=ComponentData(1.0, Component.ZYX, 0.0, 20.0, 0.3),
                zyy=ComponentData(1.0, Component.ZYY, 2.0, 0.0, 0.1),
                tx=ComponentData(1.0, Component.TX, 0.1, -0.2, 0.0),
                ty=ComponentData(1.0, Component.TY, 0.3, -0.4, 0.5),
                mxx=ComponentData(1.0, Component.MXX, 0.7, -0.1, 0.0),
                mxy=ComponentData(1.0, Component.MXY, 0.2, 0.3, 0.6),
                myx=ComponentData(1.0, Component.MYX, -0.2, 0.4, 0.7),
                myy=ComponentData(1.0, Component.MYY, 0.8, -0.5, 0.8),
            )
        ],
    )

    result = build_modem_data_from_stations(
        stations=[station],
        use_edi_periods=True,
        impedance_mode="off_diagonal",
        include_tipper=True,
        include_magnetic=True,
        impedance_error_floor=True,
        impedance_error_ceil=True,
        wave_sign_impedance="-",
        wave_sign_tipper="+",
        wave_sign_magnetic="-",
    )

    text = result["text"]
    assert "> Off_Diagonal_Impedance" in text
    assert "> Full_Vertical_Components" in text
    assert "> Full_Interstation_TF" in text
    assert "> exp(-i\\omega t)" in text
    assert "> exp(+i\\omega t)" in text
    assert text.index("> Full_Interstation_TF") < text.rindex("> exp(-i\\omega t)")
    assert "> Full_Impedance" not in text
    assert " ZXX " not in text
    assert " ZYY " not in text
    assert " TX " in text
    assert " MXX " in text
    assert text.index("> Off_Diagonal_Impedance") < text.index(" ZXY ")
    assert text.index("> Full_Vertical_Components") < text.index(" TX ")
    assert text.index("> Full_Interstation_TF") < text.index(" MXX ")
    assert text.count("# Software: mtvis, ") == 3

    tx_line = next(line for line in text.splitlines() if " TX " in line)
    ty_line = next(line for line in text.splitlines() if " TY " in line)
    mxx_line = next(line for line in text.splitlines() if " MXX " in line)
    assert np.isclose(float(tx_line.split()[-1]), 0.02)
    assert np.isclose(float(ty_line.split()[-1]), 0.5)
    assert np.isclose(float(mxx_line.split()[-1]), 0.05)

    dataset = read_modem_content(text, source_name="inline.dat", units="m")
    parsed_station = dataset.stations[0]
    parsed_freq = parsed_station.frequencies[0]

    assert parsed_station.remote_name == "BASE01"
    assert parsed_freq.zxy is not None
    assert parsed_freq.zyx is not None
    assert parsed_freq.zxx is None
    assert parsed_freq.zyy is None
    assert parsed_freq.tx is not None
    assert parsed_freq.ty is not None
    assert parsed_freq.mxx is not None
    assert parsed_freq.mxy is not None
    assert parsed_freq.myx is not None
    assert parsed_freq.myy is not None


def test_build_modem_data_from_stations_writes_modem_x_as_north_and_reads_back():
    station = StationData(
        name="ST01",
        lat=52.0,
        lon=119.0,
        x=0.0,
        y=0.0,
        z=0.0,
        frequencies=[
            FrequencyData(
                period=1.0,
                zxy=ComponentData(1.0, Component.ZXY, 3.0, 4.0, 0.2),
                zyx=ComponentData(1.0, Component.ZYX, 0.0, 20.0, 0.3),
            )
        ],
    )
    station_2 = StationData(
        name="ST02",
        lat=52.01,
        lon=119.02,
        x=0.0,
        y=0.0,
        z=0.0,
        frequencies=[
            FrequencyData(
                period=1.0,
                zxy=ComponentData(1.0, Component.ZXY, 1.0, 2.0, 0.2),
                zyx=ComponentData(1.0, Component.ZYX, 3.0, 4.0, 0.3),
            )
        ],
    )
    stations = [station, station_2]
    projection = project_stations_to_model_xy_m(stations)

    result = build_modem_data_from_stations(
        stations=stations,
        use_edi_periods=True,
        impedance_mode="off_diagonal",
    )
    data_line = next(
        line
        for line in result["text"].splitlines()
        if " ST02 " in f" {line} " and " ZXY " in line
    )
    parts = data_line.split()

    assert float(parts[4]) == pytest.approx(float(projection["y"][1]))
    assert float(parts[5]) == pytest.approx(float(projection["x"][1]))

    dataset = read_modem_content(result["text"], source_name="inline.dat", units="m")
    parsed_station = next(item for item in dataset.stations if item.name == "ST02")
    assert parsed_station.x == pytest.approx(float(projection["x"][1]))
    assert parsed_station.y == pytest.approx(float(projection["y"][1]))


def test_build_modem_data_from_stations_can_flatten_station_elevation():
    stations = [
        StationData(
            name="ST01",
            lat=0.0,
            lon=0.0,
            x=0.0,
            y=0.0,
            z=750.0,
            frequencies=[
                FrequencyData(
                    period=1.0,
                    zxy=ComponentData(1.0, Component.ZXY, 1.0, 2.0, 0.2),
                    zyx=ComponentData(1.0, Component.ZYX, 3.0, 4.0, 0.3),
                )
            ],
        ),
        StationData(
            name="ST02",
            lat=0.0,
            lon=0.0,
            x=1000.0,
            y=0.0,
            z=125.0,
            frequencies=[
                FrequencyData(
                    period=1.0,
                    zxy=ComponentData(1.0, Component.ZXY, 5.0, 6.0, 0.2),
                    zyx=ComponentData(1.0, Component.ZYX, 7.0, 8.0, 0.3),
                )
            ],
        ),
    ]

    flattened = build_modem_data_from_stations(
        stations=stations,
        use_edi_periods=True,
        impedance_mode="off_diagonal",
        flatten_station_elevation=True,
    )
    preserved = build_modem_data_from_stations(
        stations=stations,
        use_edi_periods=True,
        impedance_mode="off_diagonal",
    )

    flattened_line = next(
        line
        for line in flattened["text"].splitlines()
        if " ST01 " in f" {line} " and " ZXY " in line
    )
    preserved_line = next(
        line
        for line in preserved["text"].splitlines()
        if " ST01 " in f" {line} " and " ZXY " in line
    )

    assert float(flattened_line.split()[6]) == pytest.approx(0.0)
    assert float(preserved_line.split()[6]) == pytest.approx(750.0)


def test_build_modem_data_from_stations_keeps_local_xy_without_fake_zero_zero_geography():
    stations = [
        StationData(
            name="ST01",
            lat=0.0,
            lon=0.0,
            x=1500.0,
            y=-1500.0,
            z=0.0,
            frequencies=[
                FrequencyData(
                    period=1.0,
                    zxy=ComponentData(1.0, Component.ZXY, 1.0, 2.0, 0.2),
                    zyx=ComponentData(1.0, Component.ZYX, 3.0, 4.0, 0.3),
                )
            ],
        ),
        StationData(
            name="ST02",
            lat=0.0,
            lon=0.0,
            x=1100.0,
            y=-900.0,
            z=0.0,
            frequencies=[
                FrequencyData(
                    period=1.0,
                    zxy=ComponentData(1.0, Component.ZXY, 5.0, 6.0, 0.2),
                    zyx=ComponentData(1.0, Component.ZYX, 7.0, 8.0, 0.3),
                )
            ],
        ),
    ]

    result = build_modem_data_from_stations(
        stations=stations,
        use_edi_periods=True,
        impedance_mode="off_diagonal",
        local_origin_east=0.0,
        local_origin_north=0.0,
    )

    lines = result["text"].splitlines()
    assert "model_EPSG:unknown" in lines[0]
    assert lines[6] == ">   0.000000   0.000000       0.00"

    st02_line = next(
        line
        for line in lines
        if " ST02 " in f" {line} " and " ZXY " in line
    )
    parts = st02_line.split()
    assert float(parts[4]) == pytest.approx(-900.0)
    assert float(parts[5]) == pytest.approx(1100.0)


def test_build_modem_data_from_stations_keeps_local_xy_with_projected_origin():
    stations = [
        StationData(
            name="ST01",
            lat=43.9900,
            lon=145.7700,
            x=np.nan,
            y=np.nan,
            z=0.0,
            frequencies=[
                FrequencyData(
                    period=1.0,
                    zxy=ComponentData(1.0, Component.ZXY, 1.0, 2.0, 0.2),
                    zyx=ComponentData(1.0, Component.ZYX, 3.0, 4.0, 0.3),
                )
            ],
        ),
        StationData(
            name="ST02",
            lat=43.9901,
            lon=145.7702,
            x=np.nan,
            y=np.nan,
            z=0.0,
            frequencies=[
                FrequencyData(
                    period=1.0,
                    zxy=ComponentData(1.0, Component.ZXY, 5.0, 6.0, 0.2),
                    zyx=ComponentData(1.0, Component.ZYX, 7.0, 8.0, 0.3),
                )
            ],
        ),
    ]
    projection = project_stations_to_model_xy_m(stations)
    projected_x = np.asarray(projection["x"], dtype=float)
    projected_y = np.asarray(projection["y"], dtype=float)
    for station, east_local, north_local in zip(stations, projected_x, projected_y):
        station.x = float(east_local)
        station.y = float(north_local)

    result = build_modem_data_from_stations(
        stations=stations,
        use_edi_periods=True,
        impedance_mode="off_diagonal",
        local_origin_east=float(projection["center_east"]),
        local_origin_north=float(projection["center_north"]),
    )

    st02_line = next(
        line
        for line in result["text"].splitlines()
        if " ST02 " in f" {line} " and " ZXY " in line
    )
    parts = st02_line.split()
    assert float(parts[4]) == pytest.approx(float(projected_y[1]), abs=1e-3)
    assert float(parts[5]) == pytest.approx(float(projected_x[1]), abs=1e-3)


def test_build_modem_data_from_stations_converts_absolute_projected_xy_with_origin():
    stations = [
        StationData(
            name="ST01",
            lat=43.9900,
            lon=145.7700,
            x=np.nan,
            y=np.nan,
            z=0.0,
            frequencies=[
                FrequencyData(
                    period=1.0,
                    zxy=ComponentData(1.0, Component.ZXY, 1.0, 2.0, 0.2),
                    zyx=ComponentData(1.0, Component.ZYX, 3.0, 4.0, 0.3),
                )
            ],
        ),
        StationData(
            name="ST02",
            lat=43.9901,
            lon=145.7702,
            x=np.nan,
            y=np.nan,
            z=0.0,
            frequencies=[
                FrequencyData(
                    period=1.0,
                    zxy=ComponentData(1.0, Component.ZXY, 5.0, 6.0, 0.2),
                    zyx=ComponentData(1.0, Component.ZYX, 7.0, 8.0, 0.3),
                )
            ],
        ),
    ]
    projection = project_stations_to_model_xy_m(stations)
    projected_x = np.asarray(projection["x"], dtype=float)
    projected_y = np.asarray(projection["y"], dtype=float)
    projected_east = np.asarray(projection["east"], dtype=float)
    projected_north = np.asarray(projection["north"], dtype=float)
    for station, east_abs, north_abs in zip(stations, projected_east, projected_north):
        station.x = float(east_abs)
        station.y = float(north_abs)

    result = build_modem_data_from_stations(
        stations=stations,
        use_edi_periods=True,
        impedance_mode="off_diagonal",
        local_origin_east=float(projection["center_east"]),
        local_origin_north=float(projection["center_north"]),
    )

    st02_line = next(
        line
        for line in result["text"].splitlines()
        if " ST02 " in f" {line} " and " ZXY " in line
    )
    parts = st02_line.split()
    assert float(parts[4]) == pytest.approx(float(projected_y[1]), abs=1e-3)
    assert float(parts[5]) == pytest.approx(float(projected_x[1]), abs=1e-3)


def test_build_modem_data_from_stations_centers_and_projects_stations_for_topography():
    stations = [
        StationData(
            name="ST01",
            lat=0.0,
            lon=0.0,
            x=4.0,
            y=-4.0,
            z=0.0,
            frequencies=[
                FrequencyData(
                    period=1.0,
                    zxy=ComponentData(1.0, Component.ZXY, 1.0, 2.0, 0.2),
                    zyx=ComponentData(1.0, Component.ZYX, 3.0, 4.0, 0.3),
                )
            ],
        ),
        StationData(
            name="ST02",
            lat=0.0,
            lon=0.0,
            x=4.0,
            y=4.0,
            z=0.0,
            frequencies=[
                FrequencyData(
                    period=1.0,
                    zxy=ComponentData(1.0, Component.ZXY, 5.0, 6.0, 0.2),
                    zyx=ComponentData(1.0, Component.ZYX, 7.0, 8.0, 0.3),
                )
            ],
        ),
    ]
    topography = {
        "source_name": "surface.xyz",
        "x_values": [-5.0, 5.0],
        "y_values": [-5.0, 5.0],
        "z_grid": [
            [12.0, -8.0],
            [0.0, 5.0],
        ],
        "meta": {"format": "regular_xyz"},
    }
    model = build_modem_ws_model_from_stations(
        stations=stations,
        core_cell_size_x=10.0,
        core_cell_size_y=10.0,
        horizontal_pad_count_x=0,
        horizontal_pad_first_x=10.0,
        horizontal_pad_factor_x=1.0,
        horizontal_pad_count_y=0,
        horizontal_pad_first_y=10.0,
        horizontal_pad_factor_y=1.0,
        vertical_count=2,
        vertical_first=10.0,
        vertical_factor=1.0,
        initial_resistivity=100.0,
        core_count_x=2,
        core_count_y=2,
        core_margin_cells=0,
        local_origin_east=0.0,
        local_origin_north=0.0,
        topography=topography,
    )

    result = build_modem_data_from_stations(
        stations=stations,
        use_edi_periods=True,
        impedance_mode="off_diagonal",
        local_origin_east=0.0,
        local_origin_north=0.0,
        mesh_dx=model["dx"],
        mesh_dy=model["dy"],
        mesh_dz=model["dz"],
        mesh_origin=model["origin"],
        mesh_res_model=model["res_model"],
        mesh_covariance_mask=model["covariance_mask"],
        mesh_water_depth_grid=model["topography_water_depth_grid"],
        mesh_sea_level_depth_m=model["sea_level_depth_m"],
        center_stations_to_mesh_cells=True,
        project_stations_on_topography=True,
        model_metadata=model,
    )

    st01_line = next(
        line
        for line in result["text"].splitlines()
        if " ST01 " in f" {line} " and " ZXY " in line
    )
    st02_line = next(
        line
        for line in result["text"].splitlines()
        if " ST02 " in f" {line} " and " ZXY " in line
    )

    st01_parts = st01_line.split()
    st02_parts = st02_line.split()

    assert float(st01_parts[4]) == pytest.approx(-5.0)
    assert float(st01_parts[5]) == pytest.approx(5.0)
    assert float(st01_parts[6]) == pytest.approx(12.001)
    assert float(st02_parts[4]) == pytest.approx(5.0)
    assert float(st02_parts[5]) == pytest.approx(5.0)
    assert float(st02_parts[6]) == pytest.approx(2.001)
    assert result["centered_station_count"] == 2
    assert result["projected_station_count"] == 2
    assert result["water_station_names"] == ["ST01"]
    assert result["text"].startswith("# mtvis model_top_elevation_m=12")
    parsed = read_modem_content(result["text"], source_name="topography.dat", units="m")
    assert parsed.metadata["model_top_elevation_m"] == pytest.approx(12.0)
    assert "Topo-aware .dat: stations centered to mesh cells: 2" in result["warning"]
    assert "Topo-aware .dat: stations projected to model topography: 2" in result["warning"]


def test_topography_station_elevation_uses_explicit_mask_for_sea_surface_and_bottom():
    from mtvis.io_parsers import _topography_station_elevation_from_mesh_column

    kwargs = {
        "res_column": np.array([1e12, 0.3, 0.6, 100.0]),
        "z_edges": np.array([0.0, 10.0, 20.0, 30.0, 40.0]),
        "air_resistivity": 1e12,
        "ocean_resistivity": 0.3,
        "covariance_mask_column": np.array([0, 9, 1, 1]),
        "water_depth_m": 15.0,
        "sea_level_depth_m": 10.0,
    }

    assert _topography_station_elevation_from_mesh_column(
        **kwargs, ocean_bottom=False
    ) == pytest.approx(10.001)
    assert _topography_station_elevation_from_mesh_column(
        **kwargs, ocean_bottom=True
    ) == pytest.approx(30.001)


def test_build_modem_data_from_stations_uses_common_remote_reference_fallback():
    station_with_remote = StationData(
        name="ST01",
        lat=52.0,
        lon=119.0,
        x=0.0,
        y=0.0,
        z=0.0,
        remote_name="BASE01",
        remote_lat=51.95,
        remote_lon=118.95,
        remote_elevation=10.0,
        frequencies=[
            FrequencyData(
                period=1.0,
                mxx=ComponentData(1.0, Component.MXX, 0.7, -0.1, 0.1),
            )
        ],
    )
    station_without_remote = StationData(
        name="ST02",
        lat=52.1,
        lon=119.1,
        x=0.0,
        y=0.0,
        z=0.0,
        remote_name="",
        remote_lat=None,
        remote_lon=None,
        remote_elevation=None,
        frequencies=[
            FrequencyData(
                period=1.0,
                mxx=ComponentData(1.0, Component.MXX, 0.8, -0.2, 0.1),
            )
        ],
    )

    result = build_modem_data_from_stations(
        stations=[station_with_remote, station_without_remote],
        use_edi_periods=True,
        impedance_mode="none",
        include_magnetic=True,
    )

    text = result["text"]
    magnetic_lines = [line for line in text.splitlines() if " MXX " in line]
    assert len(magnetic_lines) == 2
    st02_line = next(line for line in magnetic_lines if " ST02 " in f" {line} ")
    parts = st02_line.split()
    assert parts[7] == "BASE01"
    assert "резервная базовая станция BASE01" in result["warning"]
    assert "для 1 станций" in result["warning"]
    assert "Пропущены координаты базовой станции" not in result["warning"]


def test_build_modem_ws_model_from_stations():
    dataset = read_edi_file("test_files/125-116.edi")
    station = dataset.stations[0]

    model = build_modem_ws_model_from_stations(
        stations=[station],
        core_cell_size_x=1000.0,
        core_cell_size_y=1000.0,
        horizontal_pad_count_x=2,
        horizontal_pad_first_x=1000.0,
        horizontal_pad_factor_x=1.5,
        horizontal_pad_count_y=2,
        horizontal_pad_first_y=1000.0,
        horizontal_pad_factor_y=1.5,
        vertical_count=5,
        vertical_first=100.0,
        vertical_factor=1.2,
        initial_resistivity=100.0,
    )

    assert model["core_margin_cells"] == 5
    assert model["dx"].size == 15
    assert model["dy"].size == 15
    assert model["dz"].size == 5
    assert model["res_model"].shape == (5, 15, 15)
    assert float(model["res_model"][0, 0, 0]) == 100.0
    assert np.allclose(model["dx"], np.round(model["dx"]))
    assert np.allclose(model["dy"], np.round(model["dy"]))
    assert np.allclose(model["dz"], np.round(model["dz"]))


def test_build_modem_ws_model_from_stations_ignores_fake_zero_zero_geography_for_local_xy():
    stations = [
        StationData(
            name="ST01",
            lat=0.0,
            lon=0.0,
            x=1500.0,
            y=-1500.0,
            z=0.0,
            frequencies=[],
        ),
        StationData(
            name="ST02",
            lat=0.0,
            lon=0.0,
            x=1100.0,
            y=-900.0,
            z=0.0,
            frequencies=[],
        ),
    ]

    model = build_modem_ws_model_from_stations(
        stations=stations,
        core_cell_size_x=100.0,
        core_cell_size_y=100.0,
        horizontal_pad_count_x=1,
        horizontal_pad_first_x=100.0,
        horizontal_pad_factor_x=1.2,
        horizontal_pad_count_y=1,
        horizontal_pad_first_y=100.0,
        horizontal_pad_factor_y=1.2,
        vertical_count=3,
        vertical_first=50.0,
        vertical_factor=1.2,
        initial_resistivity=100.0,
        local_origin_east=0.0,
        local_origin_north=0.0,
    )

    assert model["center_east"] == pytest.approx(0.0)
    assert model["center_north"] == pytest.approx(0.0)
    assert model["projection_epsg"] is None
    assert np.isnan(model["center_lat"])
    assert np.isnan(model["center_lon"])


def test_build_modem_ws_model_from_stations_adds_topography_air_and_ocean_cells():
    stations = [
        StationData(
            name="ST01",
            lat=0.0,
            lon=0.0,
            x=-5.0,
            y=-5.0,
            z=0.0,
            frequencies=[],
        ),
        StationData(
            name="ST02",
            lat=0.0,
            lon=0.0,
            x=5.0,
            y=5.0,
            z=0.0,
            frequencies=[],
        ),
    ]
    topography = {
        "source_name": "surface.xyz",
        "x_values": [-5.0, 5.0],
        "y_values": [-5.0, 5.0],
        "z_grid": [
            [12.0, -8.0],
            [0.0, 5.0],
        ],
        "meta": {"format": "regular_xyz"},
    }

    model = build_modem_ws_model_from_stations(
        stations=stations,
        core_cell_size_x=10.0,
        core_cell_size_y=10.0,
        horizontal_pad_count_x=0,
        horizontal_pad_first_x=10.0,
        horizontal_pad_factor_x=1.0,
        horizontal_pad_count_y=0,
        horizontal_pad_first_y=10.0,
        horizontal_pad_factor_y=1.0,
        vertical_count=2,
        vertical_first=10.0,
        vertical_factor=1.0,
        initial_resistivity=100.0,
        core_count_x=2,
        core_count_y=2,
        core_margin_cells=0,
        local_origin_east=0.0,
        local_origin_north=0.0,
        topography=topography,
    )

    assert model["topography_active"] is True
    assert model["topography_source_name"] == "surface.xyz"
    assert model["topography_air_layers"] == 2
    assert model["sea_level_depth_m"] == pytest.approx(12.0)
    assert model["res_model"].shape == (4, 2, 2)

    air_value = pytest.approx(1e12)
    ocean_value = pytest.approx(1.0 / (0.8 / 0.3 + 0.2 / 100.0))
    earth_value = pytest.approx(100.0)

    # y=-5, x=-5 -> relief +12 m: model top is pinned to the relief maximum.
    assert model["res_model"][0, 0, 0] == earth_value
    assert model["res_model"][1, 0, 0] == earth_value

    # y=-5, x=5 -> bathymetry -8 m: two air layers above sea level, then one ocean layer.
    assert model["res_model"][0, 0, 1] == air_value
    assert model["res_model"][1, 0, 1] == air_value
    assert model["res_model"][2, 0, 1] == ocean_value
    assert model["covariance_mask"][0, 0, 1] == 0
    assert model["covariance_mask"][2, 0, 1] == 1
    assert model["ocean_mode"] == "sea"
    assert model["ocean_mixed_cell_count"] == 1
    assert model["ocean_conductance_error_percent"] == pytest.approx(0.0)

    # y=5, x=5 -> relief +5 m: top layer is air, next layer is earth.
    assert model["res_model"][0, 1, 1] == air_value
    assert model["res_model"][1, 1, 1] == earth_value


def test_build_modem_ws_model_without_water_keeps_negative_dry_relief():
    stations = [
        StationData(name="ST01", lat=0.0, lon=0.0, x=-5.0, y=-5.0, z=0.0, frequencies=[]),
        StationData(name="ST02", lat=0.0, lon=0.0, x=5.0, y=5.0, z=0.0, frequencies=[]),
    ]
    topography = {
        "source_name": "surface.xyz",
        "x_values": [-5.0, 5.0],
        "y_values": [-5.0, 5.0],
        "z_grid": [[12.0, -8.0], [0.0, 5.0]],
        "meta": {"format": "regular_xyz"},
    }

    model = build_modem_ws_model_from_stations(
        stations=stations,
        core_cell_size_x=10.0,
        core_cell_size_y=10.0,
        horizontal_pad_count_x=0,
        horizontal_pad_first_x=10.0,
        horizontal_pad_factor_x=1.0,
        horizontal_pad_count_y=0,
        horizontal_pad_first_y=10.0,
        horizontal_pad_factor_y=1.0,
        vertical_count=2,
        vertical_first=10.0,
        vertical_factor=1.0,
        initial_resistivity=100.0,
        core_count_x=2,
        core_count_y=2,
        core_margin_cells=0,
        local_origin_east=0.0,
        local_origin_north=0.0,
        topography=topography,
        topography_sampling_mode="bilinear",
        air_resistivity=1.0,
        ocean_mode="none",
    )

    assert model["res_model"][0, 0, 1] == pytest.approx(1e8)
    assert model["air_resistivity_ohm_m"] == pytest.approx(1e8)
    assert model["res_model"][2, 0, 1] == pytest.approx(100.0)
    assert model["covariance_mask"][2, 0, 1] == 1
    assert model["topography_reference_elevation_m"] == pytest.approx(-8.0)
    assert model["model_top_elevation_m"] == pytest.approx(12.0)
    assert not np.any(model["covariance_mask"] == 9)


def test_build_modem_ws_model_sea_blends_partial_cell_only():
    stations = [
        StationData(name="ST01", lat=0.0, lon=0.0, x=-5.0, y=-5.0, z=0.0, frequencies=[]),
        StationData(name="ST02", lat=0.0, lon=0.0, x=5.0, y=5.0, z=0.0, frequencies=[]),
    ]
    topography = {
        "source_name": "surface.xyz",
        "x_values": [-5.0, 5.0],
        "y_values": [-5.0, 5.0],
        "z_grid": [[12.0, -12.0], [0.0, 5.0]],
        "meta": {"format": "regular_xyz"},
    }

    model = build_modem_ws_model_from_stations(
        stations=stations,
        core_cell_size_x=10.0,
        core_cell_size_y=10.0,
        horizontal_pad_count_x=0,
        horizontal_pad_first_x=10.0,
        horizontal_pad_factor_x=1.0,
        horizontal_pad_count_y=0,
        horizontal_pad_first_y=10.0,
        horizontal_pad_factor_y=1.0,
        vertical_count=3,
        vertical_first=10.0,
        vertical_factor=1.0,
        initial_resistivity=100.0,
        core_count_x=2,
        core_count_y=2,
        core_margin_cells=0,
        local_origin_east=0.0,
        local_origin_north=0.0,
        topography=topography,
        ocean_mode="sea",
    )

    expected_blend = 1.0 / (0.2 / 0.3 + 0.8 / 100.0)
    assert model["res_model"][2, 0, 1] == pytest.approx(0.3)
    assert model["covariance_mask"][2, 0, 1] == 9
    assert model["res_model"][3, 0, 1] == pytest.approx(expected_blend)
    assert model["covariance_mask"][3, 0, 1] == 1

    frozen = build_modem_ws_model_from_stations(
        stations=stations,
        core_cell_size_x=10.0,
        core_cell_size_y=10.0,
        horizontal_pad_count_x=0,
        horizontal_pad_first_x=10.0,
        horizontal_pad_factor_x=1.0,
        horizontal_pad_count_y=0,
        horizontal_pad_first_y=10.0,
        horizontal_pad_factor_y=1.0,
        vertical_count=3,
        vertical_first=10.0,
        vertical_factor=1.0,
        initial_resistivity=100.0,
        core_count_x=2,
        core_count_y=2,
        core_margin_cells=0,
        local_origin_east=0.0,
        local_origin_north=0.0,
        topography=topography,
        ocean_mode="sea",
        ocean_fix_threshold=0.2,
    )
    assert frozen["covariance_mask"][3, 0, 1] == 9


def test_build_modem_ws_model_does_not_add_full_air_cap_above_relief():
    stations = [
        StationData(
            name="ST01",
            lat=0.0,
            lon=0.0,
            x=-5.0,
            y=-5.0,
            z=0.0,
            frequencies=[],
        ),
        StationData(
            name="ST02",
            lat=0.0,
            lon=0.0,
            x=5.0,
            y=5.0,
            z=0.0,
            frequencies=[],
        ),
    ]
    topography = {
        "source_name": "surface.xyz",
        "x_values": [-5.0, 5.0],
        "y_values": [-5.0, 5.0],
        "z_grid": [
            [0.0, 14.0],
            [0.0, 14.0],
        ],
        "meta": {"format": "regular_xyz"},
    }

    model = build_modem_ws_model_from_stations(
        stations=stations,
        core_cell_size_x=10.0,
        core_cell_size_y=10.0,
        horizontal_pad_count_x=0,
        horizontal_pad_first_x=10.0,
        horizontal_pad_factor_x=1.0,
        horizontal_pad_count_y=0,
        horizontal_pad_first_y=10.0,
        horizontal_pad_factor_y=1.0,
        vertical_count=1,
        vertical_first=10.0,
        vertical_factor=1.0,
        initial_resistivity=100.0,
        core_count_x=2,
        core_count_y=2,
        core_margin_cells=0,
        local_origin_east=0.0,
        local_origin_north=0.0,
        topography=topography,
    )

    assert model["topography_air_layers"] == 2
    assert model["sea_level_depth_m"] == pytest.approx(14.0)
    assert model["dz"][:2].tolist() == pytest.approx([4.0, 10.0])
    assert not np.all(model["res_model"][0] >= 0.9e12)


def test_build_modem_ws_model_adds_air_only_for_positive_relief_range_above_minimum():
    stations = [
        StationData(
            name="ST01",
            lat=0.0,
            lon=0.0,
            x=-5.0,
            y=-5.0,
            z=0.0,
            frequencies=[],
        ),
        StationData(
            name="ST02",
            lat=0.0,
            lon=0.0,
            x=5.0,
            y=5.0,
            z=0.0,
            frequencies=[],
        ),
    ]
    topography = {
        "source_name": "high_land.xyz",
        "x_values": [-5.0, 5.0],
        "y_values": [-5.0, 5.0],
        "z_grid": [
            [2000.0, 3000.0],
            [2000.0, 3000.0],
        ],
        "meta": {"format": "regular_xyz"},
    }

    model = build_modem_ws_model_from_stations(
        stations=stations,
        core_cell_size_x=10.0,
        core_cell_size_y=10.0,
        horizontal_pad_count_x=0,
        horizontal_pad_first_x=10.0,
        horizontal_pad_factor_x=1.0,
        horizontal_pad_count_y=0,
        horizontal_pad_first_y=10.0,
        horizontal_pad_factor_y=1.0,
        vertical_count=1,
        vertical_first=100.0,
        vertical_factor=1.0,
        initial_resistivity=100.0,
        core_count_x=2,
        core_count_y=2,
        core_margin_cells=0,
        local_origin_east=0.0,
        local_origin_north=0.0,
        topography=topography,
    )

    assert model["topography_surface_min_m"] == pytest.approx(2000.0)
    assert model["topography_surface_max_m"] == pytest.approx(3000.0)
    assert model["topography_reference_elevation_m"] == pytest.approx(2000.0)
    assert model["topography_air_layers"] == 10
    assert model["sea_level_depth_m"] == pytest.approx(3000.0)
    assert model["res_model"].shape == (11, 2, 2)

    air_value = pytest.approx(1e12)
    earth_value = pytest.approx(100.0)

    assert np.all(model["res_model"][:10, :, 0] == air_value)
    assert np.all(model["res_model"][:, :, 1] == earth_value)
    assert model["res_model"][10, 0, 0] == earth_value


def test_build_modem_ws_model_aligns_absolute_topography_with_local_station_xy():
    geo_stations = [
        StationData(
            name="ST01",
            lat=43.9900,
            lon=145.7700,
            x=np.nan,
            y=np.nan,
            z=0.0,
            frequencies=[],
        ),
        StationData(
            name="ST02",
            lat=43.9901,
            lon=145.7702,
            x=np.nan,
            y=np.nan,
            z=0.0,
            frequencies=[],
        ),
    ]
    projection = project_stations_to_model_xy_m(geo_stations)
    projected_x = np.asarray(projection["x"], dtype=float)
    projected_y = np.asarray(projection["y"], dtype=float)
    assert projected_x.size == 2
    assert projected_y.size == 2

    local_offset_x = -1.0
    local_offset_y = 2.0
    for station, east_value, north_value in zip(geo_stations, projected_x, projected_y):
        station.x = float(east_value + local_offset_x)
        station.y = float(north_value + local_offset_y)

    topography_center_east = float(projection["center_east"] - local_offset_x)
    topography_center_north = float(projection["center_north"] - local_offset_y)
    topography = {
        "source_name": "utm_surface.xyz",
        "x_values": [topography_center_east - 5.0, topography_center_east + 5.0],
        "y_values": [topography_center_north - 5.0, topography_center_north + 5.0],
        "z_grid": [
            [12.0, -8.0],
            [0.0, 5.0],
        ],
        "meta": {"format": "regular_xyz"},
    }

    model = build_modem_ws_model_from_stations(
        stations=geo_stations,
        core_cell_size_x=10.0,
        core_cell_size_y=10.0,
        horizontal_pad_count_x=0,
        horizontal_pad_first_x=10.0,
        horizontal_pad_factor_x=1.0,
        horizontal_pad_count_y=0,
        horizontal_pad_first_y=10.0,
        horizontal_pad_factor_y=1.0,
        vertical_count=2,
        vertical_first=10.0,
        vertical_factor=1.0,
        initial_resistivity=100.0,
        core_count_x=2,
        core_count_y=2,
        core_margin_cells=0,
        local_origin_east=0.0,
        local_origin_north=0.0,
        topography=topography,
    )

    assert model["center_east"] == pytest.approx(0.0)
    assert model["center_north"] == pytest.approx(0.0)
    assert model["topography_center_east"] == pytest.approx(topography_center_east)
    assert model["topography_center_north"] == pytest.approx(topography_center_north)
    assert model["topography_alignment_residual_m"] < 0.1
    assert model["topography_clipped_model_cells"] == 0
    assert model["res_model"].shape == (4, 2, 2)

    air_value = pytest.approx(1e12)
    ocean_value = pytest.approx(1.0 / (0.8 / 0.3 + 0.2 / 100.0))
    earth_value = pytest.approx(100.0)

    assert model["res_model"][0, 0, 0] == earth_value
    assert model["res_model"][1, 0, 0] == earth_value
    assert model["res_model"][0, 0, 1] == air_value
    assert model["res_model"][1, 0, 1] == air_value
    assert model["res_model"][2, 0, 1] == ocean_value
    assert model["res_model"][0, 1, 1] == air_value
    assert model["res_model"][1, 1, 1] == earth_value


def test_build_modem_ws_model_aligns_absolute_topography_with_absolute_station_xy():
    geo_stations = [
        StationData(
            name="ST01",
            lat=43.9900,
            lon=145.7700,
            x=np.nan,
            y=np.nan,
            z=0.0,
            frequencies=[],
        ),
        StationData(
            name="ST02",
            lat=43.9901,
            lon=145.7702,
            x=np.nan,
            y=np.nan,
            z=0.0,
            frequencies=[],
        ),
    ]
    projection = project_stations_to_model_xy_m(geo_stations)
    projected_east = np.asarray(projection["east"], dtype=float)
    projected_north = np.asarray(projection["north"], dtype=float)
    assert projected_east.size == 2
    assert projected_north.size == 2

    absolute_offset_x = -1.0
    absolute_offset_y = 2.0
    for station, east_value, north_value in zip(geo_stations, projected_east, projected_north):
        station.x = float(east_value + absolute_offset_x)
        station.y = float(north_value + absolute_offset_y)

    model_origin_east = float(projection["center_east"] + absolute_offset_x)
    model_origin_north = float(projection["center_north"] + absolute_offset_y)
    topography_center_east = float(projection["center_east"])
    topography_center_north = float(projection["center_north"])
    topography = {
        "source_name": "utm_surface.xyz",
        "x_values": [topography_center_east - 5.0, topography_center_east + 5.0],
        "y_values": [topography_center_north - 5.0, topography_center_north + 5.0],
        "z_grid": [
            [12.0, -8.0],
            [0.0, 5.0],
        ],
        "meta": {"format": "regular_xyz"},
    }

    model = build_modem_ws_model_from_stations(
        stations=geo_stations,
        core_cell_size_x=10.0,
        core_cell_size_y=10.0,
        horizontal_pad_count_x=0,
        horizontal_pad_first_x=10.0,
        horizontal_pad_factor_x=1.0,
        horizontal_pad_count_y=0,
        horizontal_pad_first_y=10.0,
        horizontal_pad_factor_y=1.0,
        vertical_count=2,
        vertical_first=10.0,
        vertical_factor=1.0,
        initial_resistivity=100.0,
        core_count_x=2,
        core_count_y=2,
        core_margin_cells=0,
        local_origin_east=model_origin_east,
        local_origin_north=model_origin_north,
        topography=topography,
    )

    assert model["center_east"] == pytest.approx(model_origin_east)
    assert model["center_north"] == pytest.approx(model_origin_north)
    assert model["topography_center_east"] == pytest.approx(topography_center_east)
    assert model["topography_center_north"] == pytest.approx(topography_center_north)
    assert model["topography_alignment_residual_m"] < 0.1
    assert model["topography_clipped_model_cells"] == 0
    assert model["res_model"].shape == (4, 2, 2)

    air_value = pytest.approx(1e12)
    ocean_value = pytest.approx(1.0 / (0.8 / 0.3 + 0.2 / 100.0))
    earth_value = pytest.approx(100.0)

    assert model["res_model"][0, 0, 0] == earth_value
    assert model["res_model"][1, 0, 0] == earth_value
    assert model["res_model"][0, 0, 1] == air_value
    assert model["res_model"][1, 0, 1] == air_value
    assert model["res_model"][2, 0, 1] == ocean_value
    assert model["res_model"][0, 1, 1] == air_value
    assert model["res_model"][1, 1, 1] == earth_value


def test_modem_ws_model_to_string():
    dataset = read_edi_file("test_files/125-116.edi")
    station = dataset.stations[0]

    model = build_modem_ws_model_from_stations(
        stations=[station],
        core_cell_size_x=1000.0,
        core_cell_size_y=1000.0,
        horizontal_pad_count_x=1,
        horizontal_pad_first_x=1000.0,
        horizontal_pad_factor_x=2.0,
        horizontal_pad_count_y=1,
        horizontal_pad_first_y=1000.0,
        horizontal_pad_factor_y=2.0,
        vertical_count=3,
        vertical_first=100.0,
        vertical_factor=2.0,
        initial_resistivity=50.0,
    )

    ws_text = modem_ws_model_to_string(
        dx=model["dx"],
        dy=model["dy"],
        dz=model["dz"],
        res_model=model["res_model"],
        origin=model["origin"],
        rotation=model["rotation"],
    )
    lines = ws_text.splitlines()

    assert lines[0].startswith("#")
    assert "LINEAR" in lines[1]
    header_parts = lines[1].split()
    assert int(header_parts[0]) == model["dy"].size
    assert int(header_parts[1]) == model["dx"].size
    assert len(lines[2].split()) == model["dy"].size
    assert len(lines[3].split()) == model["dx"].size
    assert len(lines[4].split()) == model["dz"].size

    nz, ny, nx = model["res_model"].shape
    index = 5
    for _ in range(nz):
        assert lines[index] == ""
        index += 1
        for _ in range(nx):
            assert lines[index] != ""
            assert len(lines[index].split()) == ny
            index += 1

    assert lines[index] == ""
    origin_parts = [float(value) for value in lines[index + 1].split()]
    assert origin_parts[0] == pytest.approx(model["origin"][1])
    assert origin_parts[1] == pytest.approx(model["origin"][0])


def test_modem_covariance_to_string():
    text = modem_covariance_to_string(
        nx=42,
        ny=66,
        nz=59,
        smoothing_horizontal=0.3,
        smoothing_vertical=0.3,
        smoothing_iterations=2,
    )
    lines = text.splitlines()

    assert lines[17] == "66 42 59"
    x_values = " ".join(lines[19:25]).split()
    y_values = " ".join(lines[26:32]).split()
    assert len(x_values) == 59
    assert len(y_values) == 59
    assert all(value == "0.3" for value in x_values)
    assert all(value == "0.3" for value in y_values)
    assert lines[33] == "0.3"
    assert lines[35] == "2"
    assert lines[37] == "0"


def test_modem_covariance_to_string_writes_air_and_ocean_masks():
    mask_model = np.array(
        [
            [[1, 9], [0, 1]],
            [[1, 1], [9, 0]],
        ],
        dtype=int,
    )

    text = modem_covariance_to_string(
        nx=2,
        ny=2,
        nz=2,
        smoothing_horizontal=0.3,
        smoothing_vertical=0.3,
        smoothing_iterations=1,
        mask_model=mask_model,
    )
    lines = [line.strip() for line in text.splitlines()]

    layer1_idx = lines.index("1 1")
    assert lines[layer1_idx + 1].split() == ["0", "1"]
    assert lines[layer1_idx + 2].split() == ["1", "9"]

    layer2_idx = lines.index("2 2")
    assert lines[layer2_idx + 1].split() == ["9", "0"]
    assert lines[layer2_idx + 2].split() == ["1", "1"]


def test_build_modem_ws_model_core_cells_are_axis_independent_with_margin():
    stations = [
        StationData(
            name="S1",
            lat=52.0000,
            lon=119.0000,
            x=0.0,
            y=0.0,
            z=0.0,
            frequencies=[],
        ),
        StationData(
            name="S2",
            lat=52.0100,
            lon=119.0300,
            x=3000.0,
            y=2000.0,
            z=0.0,
            frequencies=[],
        ),
    ]

    model = build_modem_ws_model_from_stations(
        stations=stations,
        core_cell_size_x=1000.0,
        core_cell_size_y=500.0,
        horizontal_pad_count_x=1,
        horizontal_pad_first_x=1000.0,
        horizontal_pad_factor_x=1.2,
        horizontal_pad_count_y=1,
        horizontal_pad_first_y=1000.0,
        horizontal_pad_factor_y=1.2,
        vertical_count=4,
        vertical_first=50.0,
        vertical_factor=1.2,
        initial_resistivity=100.0,
    )

    assert model["core_margin_cells"] == 5
    assert model["raw_core_nx"] == 3
    assert model["raw_core_ny"] == 4
    assert model["core_nx"] == 13
    assert model["core_ny"] == 14
    assert model["dx"].size == 15
    assert model["dy"].size == 16
    assert model["extent_x_m"] == 13000.0
    assert model["extent_y_m"] == 7000.0
