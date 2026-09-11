import numpy as np

from mtvis import plotly_views
from mtvis.mt_data_structures import MTDataset, StationData


def test_remap_stops_changes_length():
    old_stops = [0.0, 0.5, 1.0]
    remapped = plotly_views.remap_stops(old_stops, 5)
    assert len(remapped) == 5
    assert remapped[0] == 0.0
    assert remapped[-1] == 1.0


def test_get_custom_color_map_invert_keeps_nodes():
    normal = plotly_views.get_custom_color_map("RdBl")
    inverted = plotly_views.get_custom_color_map("RdBl", invert=True)
    assert [n for n, _ in normal] == [n for n, _ in inverted]
    assert [c for _, c in normal] == list(reversed([c for _, c in inverted]))


def test_topography_raster_uses_believed_crs_with_one_station():
    station = StationData(
        name="S1",
        lat=25.5,
        lon=92.0,
        x=0.0,
        y=0.0,
        z=0.0,
    )
    topography = {
        "x_values": [0.0, 1.0],
        "y_values": [0.0, 1.0],
        "z_grid": [[-10.0, 0.0], [100.0, 200.0]],
        "meta": {
            "coordinate_system": "geographic",
            "input_x_min": 92.0,
            "input_x_max": 92.1,
            "input_y_min": 25.5,
            "input_y_max": 25.6,
        },
    }

    trace = plotly_views._topography_raster_trace(
        [station],
        topography,
        core_model=None,
    )

    assert trace is not None
    assert len(trace.lat) == 4
    assert len(trace.lon) == 4
    assert trace.marker.cmin == plotly_views.RELIEF_CMIN_M
    assert trace.marker.cmax == plotly_views.RELIEF_CMAX_M


def test_create_edi_map_figure_adds_model_and_topography_polygons():
    def fake_project_stations_to_model_xy_m(
        stations,
        model_epsg=None,
        local_origin_east=None,
        local_origin_north=None,
    ):
        east = np.asarray([float(station.lon) * 1000.0 for station in stations], dtype=float)
        north = np.asarray([float(station.lat) * 1000.0 for station in stations], dtype=float)
        center_east = (
            float(local_origin_east)
            if local_origin_east is not None
            else float(0.5 * (np.min(east) + np.max(east)))
        )
        center_north = (
            float(local_origin_north)
            if local_origin_north is not None
            else float(0.5 * (np.min(north) + np.max(north)))
        )
        return {
            "x": east - center_east,
            "y": north - center_north,
            "east": east,
            "north": north,
            "center_lat": float(np.mean([station.lat for station in stations])),
            "center_lon": float(np.mean([station.lon for station in stations])),
            "center_east": center_east,
            "center_north": center_north,
        }

    plotly_views.configure_map_runtime(
        project_stations_to_model_xy_m_fn=fake_project_stations_to_model_xy_m
    )

    dataset = MTDataset(
        stations=[
            StationData(name="S1", lat=50.0, lon=100.0, x=100000.0, y=50000.0, z=0.0),
            StationData(name="S2", lat=50.1, lon=100.2, x=100200.0, y=50100.0, z=0.0),
            StationData(name="S3", lat=50.2, lon=100.1, x=100100.0, y=50200.0, z=0.0),
        ]
    )
    model = {
        "dx": np.array([50.0, 50.0, 50.0, 50.0], dtype=float),
        "dy": np.array([60.0, 60.0, 60.0, 60.0], dtype=float),
        "origin": (-100.0, -120.0, 0.0),
        "core_nx": 2,
        "core_ny": 2,
        "center_east": 100100.0,
        "center_north": 50100.0,
        "center_lat": 50.1,
        "center_lon": 100.1,
        "projection_epsg": 32654,
    }
    topography_meta = {
        "x_min": 99920.0,
        "x_max": 100320.0,
        "y_min": 49920.0,
        "y_max": 50320.0,
    }

    figure = plotly_views.create_edi_map_figure(
        dataset,
        core_model=model,
        topography_meta=topography_meta,
    )

    trace_names = [trace.name for trace in figure.data if getattr(trace, "name", None)]
    assert "Покрытие файла рельефа" in trace_names
    assert "Вся сетка модели" in trace_names
    assert "Ядро сетки модели" in trace_names
    assert "MT станции" in trace_names


def test_create_edi_map_figure_can_skip_outer_model_outline():
    def fake_project_stations_to_model_xy_m(
        stations,
        model_epsg=None,
        local_origin_east=None,
        local_origin_north=None,
    ):
        east = np.asarray([float(station.lon) * 1000.0 for station in stations], dtype=float)
        north = np.asarray([float(station.lat) * 1000.0 for station in stations], dtype=float)
        center_east = (
            float(local_origin_east)
            if local_origin_east is not None
            else float(0.5 * (np.min(east) + np.max(east)))
        )
        center_north = (
            float(local_origin_north)
            if local_origin_north is not None
            else float(0.5 * (np.min(north) + np.max(north)))
        )
        return {
            "x": east - center_east,
            "y": north - center_north,
            "east": east,
            "north": north,
            "center_lat": float(np.mean([station.lat for station in stations])),
            "center_lon": float(np.mean([station.lon for station in stations])),
            "center_east": center_east,
            "center_north": center_north,
        }

    plotly_views.configure_map_runtime(
        project_stations_to_model_xy_m_fn=fake_project_stations_to_model_xy_m
    )

    dataset = MTDataset(
        stations=[
            StationData(name="S1", lat=50.0, lon=100.0, x=100000.0, y=50000.0, z=0.0),
            StationData(name="S2", lat=50.1, lon=100.2, x=100200.0, y=50100.0, z=0.0),
            StationData(name="S3", lat=50.2, lon=100.1, x=100100.0, y=50200.0, z=0.0),
        ]
    )
    model = {
        "dx": np.array([50.0, 50.0, 50.0, 50.0], dtype=float),
        "dy": np.array([60.0, 60.0, 60.0, 60.0], dtype=float),
        "origin": (-100.0, -120.0, 0.0),
        "core_nx": 2,
        "core_ny": 2,
        "center_east": 100100.0,
        "center_north": 50100.0,
        "center_lat": 50.1,
        "center_lon": 100.1,
        "projection_epsg": 32654,
    }

    figure = plotly_views.create_edi_map_figure(
        dataset,
        core_model=model,
        show_outer_model_outline=False,
    )

    trace_names = [trace.name for trace in figure.data if getattr(trace, "name", None)]
    assert "Вся сетка модели" not in trace_names
    assert "Ядро сетки модели" in trace_names


def test_create_edi_map_figure_adds_planned_dhexa_and_obs_overlays(monkeypatch):
    def fake_project(
        stations,
        model_epsg=None,
        local_origin_east=None,
        local_origin_north=None,
    ):
        east = np.asarray([station.x for station in stations], dtype=float)
        north = np.asarray([station.y for station in stations], dtype=float)
        return {
            "x": east - 100000.0,
            "y": north - 50000.0,
            "east": east,
            "north": north,
            "center_lat": 50.0,
            "center_lon": 100.0,
            "center_east": 100000.0,
            "center_north": 50000.0,
        }

    plotly_views.configure_map_runtime(project_stations_to_model_xy_m_fn=fake_project)
    monkeypatch.setattr(
        plotly_views.io_parsers,
        "model_local_bounds_to_latlon",
        lambda east, north, *_args: (
            50.0 + np.asarray(north) * 1.0e-5,
            100.0 + np.asarray(east) * 1.0e-5,
        ),
    )
    station = StationData(
        name="S1", lat=50.0, lon=100.0, x=100000.0, y=50000.0, z=0.0
    )
    model = {
        "dx": [1000.0, 1000.0],
        "dy": [1000.0, 1000.0],
        "origin": [-1000.0, -1000.0, 0.0],
        "core_nx": 2,
        "core_ny": 2,
        "center_east": 100000.0,
        "center_north": 50000.0,
    }
    plan = {
        "initial_model": model,
        "cuboids": {
            "center_x_km": 0.0,
            "center_y_km": 0.0,
            "center_z_km": 0.0,
            "rotation_deg": 0.0,
            "items": [
                {"a_km": 2.0, "b_km": 2.0, "c_km": 2.0, "lh_km": 0.5}
            ],
        },
    }
    template = {
        "items": [{"length_km": 1.0, "lh_km": 0.25, "oblateness": 0.0}]
    }

    figure = plotly_views.create_edi_map_figure(
        MTDataset(stations=[station]),
        core_model=model,
        dhexa_plan=plan,
        obs_site_template=template,
        show_dhexa_initial=True,
        show_dhexa_cuboids=True,
        show_obs_site=True,
    )

    trace_names = {trace.name for trace in figure.data if getattr(trace, "name", None)}
    assert {
        "D-Hexa initial domain",
        "D-Hexa initial grid",
        "Global D-Hexa L0",
        "Obs-site refinement L0",
    } <= trace_names


def test_create_edi_map_figure_focuses_on_core_bounds_not_topography_extent():
    def fake_project_stations_to_model_xy_m(
        stations,
        model_epsg=None,
        local_origin_east=None,
        local_origin_north=None,
    ):
        east = np.asarray([float(station.lon) * 1000.0 for station in stations], dtype=float)
        north = np.asarray([float(station.lat) * 1000.0 for station in stations], dtype=float)
        center_east = (
            float(local_origin_east)
            if local_origin_east is not None
            else float(0.5 * (np.min(east) + np.max(east)))
        )
        center_north = (
            float(local_origin_north)
            if local_origin_north is not None
            else float(0.5 * (np.min(north) + np.max(north)))
        )
        return {
            "x": east - center_east,
            "y": north - center_north,
            "east": east,
            "north": north,
            "center_lat": float(np.mean([station.lat for station in stations])),
            "center_lon": float(np.mean([station.lon for station in stations])),
            "center_east": center_east,
            "center_north": center_north,
        }

    plotly_views.configure_map_runtime(
        project_stations_to_model_xy_m_fn=fake_project_stations_to_model_xy_m
    )

    dataset = MTDataset(
        stations=[
            StationData(name="S1", lat=50.0, lon=100.0, x=100000.0, y=50000.0, z=0.0),
            StationData(name="S2", lat=50.1, lon=100.2, x=100200.0, y=50100.0, z=0.0),
            StationData(name="S3", lat=50.2, lon=100.1, x=100100.0, y=50200.0, z=0.0),
        ]
    )
    model = {
        "dx": np.array([50.0, 50.0, 50.0, 50.0], dtype=float),
        "dy": np.array([60.0, 60.0, 60.0, 60.0], dtype=float),
        "origin": (-100.0, -120.0, 0.0),
        "core_nx": 2,
        "core_ny": 2,
        "center_east": 100100.0,
        "center_north": 50100.0,
        "center_lat": 50.1,
        "center_lon": 100.1,
        "projection_epsg": 32654,
    }
    topography_meta = {
        "x_min": 95000.0,
        "x_max": 105000.0,
        "y_min": 45000.0,
        "y_max": 55000.0,
    }

    figure = plotly_views.create_edi_map_figure(
        dataset,
        core_model=model,
        topography_meta=topography_meta,
    )

    core_trace = next(trace for trace in figure.data if getattr(trace, "name", None) == "Ядро сетки модели")
    expected_center_lat = float(0.5 * (np.min(np.asarray(core_trace.lat)) + np.max(np.asarray(core_trace.lat))))
    expected_center_lon = float(0.5 * (np.min(np.asarray(core_trace.lon)) + np.max(np.asarray(core_trace.lon))))

    assert float(figure.layout.map.center.lat) == expected_center_lat
    assert float(figure.layout.map.center.lon) == expected_center_lon


def test_create_edi_map_figure_adds_relief_raster_trace_when_enabled():
    def fake_project_stations_to_model_xy_m(
        stations,
        model_epsg=None,
        local_origin_east=None,
        local_origin_north=None,
    ):
        east = np.asarray([float(station.lon) * 1000.0 for station in stations], dtype=float)
        north = np.asarray([float(station.lat) * 1000.0 for station in stations], dtype=float)
        center_east = (
            float(local_origin_east)
            if local_origin_east is not None
            else float(0.5 * (np.min(east) + np.max(east)))
        )
        center_north = (
            float(local_origin_north)
            if local_origin_north is not None
            else float(0.5 * (np.min(north) + np.max(north)))
        )
        return {
            "x": east - center_east,
            "y": north - center_north,
            "east": east,
            "north": north,
            "center_lat": float(np.mean([station.lat for station in stations])),
            "center_lon": float(np.mean([station.lon for station in stations])),
            "center_east": center_east,
            "center_north": center_north,
        }

    plotly_views.configure_map_runtime(
        project_stations_to_model_xy_m_fn=fake_project_stations_to_model_xy_m
    )

    dataset = MTDataset(
        stations=[
            StationData(name="S1", lat=50.0, lon=100.0, x=100000.0, y=50000.0, z=0.0),
            StationData(name="S2", lat=50.1, lon=100.2, x=100200.0, y=50100.0, z=0.0),
            StationData(name="S3", lat=50.2, lon=100.1, x=100100.0, y=50200.0, z=0.0),
        ]
    )
    model = {
        "dx": np.array([50.0, 50.0, 50.0, 50.0], dtype=float),
        "dy": np.array([60.0, 60.0, 60.0, 60.0], dtype=float),
        "origin": (-100.0, -120.0, 0.0),
        "core_nx": 2,
        "core_ny": 2,
        "center_east": 100100.0,
        "center_north": 50100.0,
        "center_lat": 50.1,
        "center_lon": 100.1,
        "projection_epsg": 32654,
    }
    topography_grid = {
        "x_values": [99920.0, 100120.0, 100320.0],
        "y_values": [49920.0, 50120.0, 50320.0],
        "z_grid": [
            [-200.0, -100.0, 0.0],
            [10.0, 120.0, 240.0],
            [50.0, 200.0, 400.0],
        ],
    }
    topography_meta = {
        "x_min": 99920.0,
        "x_max": 100320.0,
        "y_min": 49920.0,
        "y_max": 50320.0,
    }

    figure = plotly_views.create_edi_map_figure(
        dataset,
        core_model=model,
        topography_grid=topography_grid,
        topography_meta=topography_meta,
        show_topography_raster=True,
    )

    relief_trace = next(
        trace for trace in figure.data if getattr(trace, "name", None) == "Рельеф и глубины"
    )
    assert relief_trace.mode == "markers"
    assert len(relief_trace.lat) == 9
    assert len(relief_trace.lon) == 9


def test_single_station_map_uses_exact_outlines_and_three_frame_hover():
    center_east = 410000.0
    center_north = 2828000.0
    station_latlon = plotly_views.io_parsers.model_local_bounds_to_latlon(
        np.array([100.0]),
        np.array([-200.0]),
        center_east,
        center_north,
        32646,
    )
    assert station_latlon is not None
    station_lat, station_lon = station_latlon
    dataset = MTDataset(
        stations=[
            StationData(
                name="S1",
                lat=float(station_lat[0]),
                lon=float(station_lon[0]),
                x=center_east + 100.0,
                y=center_north - 200.0,
                z=0.0,
            )
        ]
    )
    model = {
        "dx": np.array([1000.0, 500.0, 500.0, 1000.0]),
        "dy": np.array([1000.0, 500.0, 500.0, 1000.0]),
        "origin": (-1500.0, -1500.0, 0.0),
        "core_nx": 2,
        "core_ny": 2,
        "center_east": center_east,
        "center_north": center_north,
        "center_lat": float(station_lat[0]),
        "center_lon": float(station_lon[0]),
        "projection_epsg": 32646,
    }

    figure = plotly_views.create_edi_map_figure(dataset, core_model=model)

    core_trace = next(trace for trace in figure.data if trace.name == "Ядро сетки модели")
    model_trace = next(trace for trace in figure.data if trace.name == "Вся сетка модели")
    station_trace = next(trace for trace in figure.data if trace.name == "MT станции")
    station_data = np.asarray(station_trace.customdata, dtype=object)

    assert len(core_trace.lat) == 193
    assert len(model_trace.lat) == 193
    assert np.ptp(np.asarray(model_trace.lon, dtype=float)) > np.ptp(
        np.asarray(core_trace.lon, dtype=float)
    )
    assert station_data.shape == (1, 8)
    assert float(station_data[0, 4]) == center_east + 100.0
    assert float(station_data[0, 5]) == center_north - 200.0
    assert float(station_data[0, 6]) == 100.0
    assert float(station_data[0, 7]) == -200.0
    assert "ModEM X (С)" in station_trace.hovertemplate
    assert "UTM E" in station_trace.hovertemplate


def test_huge_projected_outline_is_not_drawn():
    lat, lon = plotly_views._project_rect_bounds_to_latlon(
        x_min=-10_000_000.0,
        x_max=10_000_000.0,
        y_min=-10_000_000.0,
        y_max=10_000_000.0,
        center_east=410000.0,
        center_north=2828000.0,
        epsg=32646,
        what="тестовый контур",
    )

    assert lat.size == 0
    assert lon.size == 0
