import base64
import io
import subprocess
import zipfile

import numpy as np
import pytest

from mtvis import model_building_helpers as helpers
from mtvis.femtic_export import (
    build_femtic_minimal_obs_site,
    build_femtic_rectangular_meshgen,
)
from mtvis.io_parsers import build_modem_ws_model_from_stations
from mtvis.mt_data_structures import Component, ComponentData, FrequencyData, StationData


def test_run_make_dhexa_mesh_package(monkeypatch, tmp_path):
    from mtvis.callbacks.model_building_callbacks import (
        MAKE_DHEXA_MESH_EXE,
        _run_make_dhexa_mesh_package,
    )

    assert MAKE_DHEXA_MESH_EXE.is_file()
    executable_path = tmp_path / "makeDHexaMesh.exe"
    executable_path.write_bytes(b"test")

    def fake_run(command, *, cwd, **kwargs):
        for file_name in (
            "mesh.dat",
            "resistivity_block_iter0.dat",
            "MeshData.vtk",
            "depth.vtk",
        ):
            (cwd / file_name).write_text(file_name, encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, stdout="completed", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = _run_make_dhexa_mesh_package(
        {"meshgen.inp": "MESHGEN\n", "topo.xyz": "0 0 0\n"},
        executable_path=executable_path,
    )

    archive_bytes = base64.b64decode(result["download"]["content"])
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        assert set(archive.namelist()) == {
            "meshgen.inp",
            "topo.xyz",
            "mesh.dat",
            "resistivity_block_iter0.dat",
            "MeshData.vtk",
            "depth.vtk",
            "makeDHexaMesh.log",
        }
    assert result["executable_seconds"] >= 0.0
    assert result["postprocessing_seconds"] >= 0.0
    assert result["archive_seconds"] >= 0.0


@pytest.fixture
def cached_dhexa_runner(monkeypatch, tmp_path):
    from mtvis.callbacks.model_building_callbacks import (
        _clear_dhexa_geometry_cache,
        _run_make_dhexa_mesh_package,
    )

    _clear_dhexa_geometry_cache()
    executable_path = tmp_path / "makeDHexaMesh.exe"
    executable_path.write_bytes(b"test executable")
    calls = []
    failures = set()

    def fake_run(command, *, cwd, **kwargs):
        meshgen = (cwd / "meshgen.inp").read_text(encoding="utf-8")
        calls.append(meshgen)
        if meshgen in failures:
            return subprocess.CompletedProcess(command, 1, stdout="", stderr="failed")
        for file_name in ("mesh.dat", "resistivity_block_iter0.dat"):
            (cwd / file_name).write_text(
                f"{file_name}:{meshgen}", encoding="utf-8"
            )
        (cwd / "MeshData.vtk").write_text(
            "# vtk DataFile Version 2.0\nCELLS 7 0\n", encoding="utf-8"
        )
        if (cwd / "topo.xyz").is_file():
            (cwd / "depth.vtk").write_text("depth", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, stdout="completed", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    def run(files):
        return _run_make_dhexa_mesh_package(
            files,
            executable_path=executable_path,
            reuse_geometry=True,
        )

    run.executable_path = executable_path
    yield run, calls, failures
    _clear_dhexa_geometry_cache()


def _cached_dhexa_inputs(**changes):
    files = {
        "meshgen.inp": "geometry A\n",
        "obs_site.dat": "site A\n",
        "observe.dat": "observe A\n",
        "control.dat": "control A\n",
    }
    files.update(changes)
    return files


def test_dhexa_geometry_reuse_calls_executable_once_for_identical_input(
    cached_dhexa_runner,
):
    run, calls, _ = cached_dhexa_runner

    cold = run(_cached_dhexa_inputs())
    warm = run(_cached_dhexa_inputs())

    assert len(calls) == 1
    assert cold["geometry_reused"] is False
    assert warm["geometry_reused"] is True
    assert warm["executable_seconds"] == 0.0


def test_dhexa_geometry_reuse_rebuilds_export_only_files(cached_dhexa_runner):
    run, calls, _ = cached_dhexa_runner
    run(_cached_dhexa_inputs())

    warm = run(_cached_dhexa_inputs(**{"observe.dat": "observe B\n"}))

    with zipfile.ZipFile(
        io.BytesIO(base64.b64decode(warm["download"]["content"]))
    ) as archive:
        assert archive.read("observe.dat") == b"observe B\n"
    assert len(calls) == 1
    assert warm["geometry_reused"] is True


def test_dhexa_geometry_reuse_ignores_control_and_regular_only_changes(
    cached_dhexa_runner,
):
    run, calls, _ = cached_dhexa_runner
    run(_cached_dhexa_inputs())

    # Regular-only state never enters the D-Hexa package inputs.
    warm = run(_cached_dhexa_inputs(**{"control.dat": "control B\n"}))

    assert len(calls) == 1
    assert warm["geometry_reused"] is True


def test_dhexa_geometry_reuse_invalidates_for_meshgen_change(cached_dhexa_runner):
    run, calls, _ = cached_dhexa_runner
    run(_cached_dhexa_inputs())

    changed = run(_cached_dhexa_inputs(**{"meshgen.inp": "geometry B\n"}))

    assert len(calls) == 2
    assert changed["geometry_reused"] is False


def test_dhexa_geometry_reuse_invalidates_for_topography_hash_change(
    cached_dhexa_runner,
):
    run, calls, _ = cached_dhexa_runner
    run(_cached_dhexa_inputs(**{"topo.xyz": "0 0 1\n"}))

    changed = run(_cached_dhexa_inputs(**{"topo.xyz": "0 0 2\n"}))

    assert len(calls) == 2
    assert changed["geometry_reused"] is False


def test_dhexa_geometry_reuse_invalidates_for_obs_site_change(cached_dhexa_runner):
    run, calls, _ = cached_dhexa_runner
    run(_cached_dhexa_inputs())

    changed = run(_cached_dhexa_inputs(**{"obs_site.dat": "site B\n"}))

    assert len(calls) == 2
    assert changed["geometry_reused"] is False


def test_dhexa_geometry_reuse_invalidates_for_executable_change(
    cached_dhexa_runner,
):
    run, calls, _ = cached_dhexa_runner
    run(_cached_dhexa_inputs())
    run.executable_path.write_bytes(b"changed executable")
    changed = run(_cached_dhexa_inputs())

    assert len(calls) == 2
    assert changed["geometry_reused"] is False


def test_failed_dhexa_generation_does_not_replace_reusable_geometry(
    cached_dhexa_runner,
):
    run, calls, failures = cached_dhexa_runner
    run(_cached_dhexa_inputs())
    failures.add("geometry B\n")

    with pytest.raises(RuntimeError, match="failed"):
        run(_cached_dhexa_inputs(**{"meshgen.inp": "geometry B\n"}))
    recovered = run(_cached_dhexa_inputs())

    assert len(calls) == 2
    assert recovered["geometry_reused"] is True


def test_successful_dhexa_generation_replaces_previous_reusable_geometry(
    cached_dhexa_runner,
):
    run, calls, _ = cached_dhexa_runner
    run(_cached_dhexa_inputs())
    replacement = run(_cached_dhexa_inputs(**{"meshgen.inp": "geometry B\n"}))

    old_again = run(_cached_dhexa_inputs())

    assert replacement["geometry_reused"] is False
    assert old_again["geometry_reused"] is False
    assert calls == ["geometry A\n", "geometry B\n", "geometry A\n"]


def test_make_dhexa_mesh_synthetic_land_relief_preserves_topology_and_axes():
    from mtvis.callbacks.model_building_callbacks import (
        _run_make_dhexa_mesh_package,
    )

    model = {
        "dx": [2000.0, 2000.0],
        "dy": [2000.0, 2000.0],
        "dz": [500.0, 1500.0],
        "origin": (-2000.0, -2000.0, 0.0),
        "topography_center_east": 500_000.0,
        "topography_center_north": 6_000_000.0,
    }
    cuboids = {
        "center_x_km": 0.0,
        "center_y_km": 0.0,
        "center_z_km": 0.0,
        "rotation_deg": 0.0,
        "items": [{"a_km": 4.0, "b_km": 4.0, "c_km": 4.0, "lh_km": 1.0}],
    }
    topography = {
        "x_values": [498_000.0, 500_000.0, 502_000.0],
        "y_values": [5_998_000.0, 6_000_000.0, 6_002_000.0],
        "z_grid": [
            [100.0, 100.0, 100.0],
            [200.0, 200.0, 200.0],
            [400.0, 400.0, 400.0],
        ],
    }
    flat = build_femtic_rectangular_meshgen(
        model=model,
        initial_resistivity=100.0,
        cuboids=cuboids,
    )
    relief = build_femtic_rectangular_meshgen(
        model=model,
        initial_resistivity=100.0,
        cuboids=cuboids,
        topography=topography,
        topography_max_points=3,
        topography_search_radius_km=10.0,
        topography_epsilon_km=0.001,
    )
    obs_site = build_femtic_minimal_obs_site()["text"]

    def _run(meshgen, include_topography):
        files = {"meshgen.inp": meshgen["text"], "obs_site.dat": obs_site}
        if include_topography:
            files["topo.xyz"] = meshgen["topography_text"]
        result = _run_make_dhexa_mesh_package(files, timeout_seconds=60)
        with zipfile.ZipFile(
            io.BytesIO(base64.b64decode(result["download"]["content"]))
        ) as archive:
            lines = archive.read("MeshData.vtk").decode("utf-8").splitlines()
        points_index = next(
            index for index, line in enumerate(lines) if line.startswith("POINTS ")
        )
        point_count = int(lines[points_index].split()[1])
        cells_index = next(
            index for index, line in enumerate(lines) if line.startswith("CELLS ")
        )
        point_values = np.asarray(
            " ".join(lines[points_index + 1 : cells_index]).split(), dtype=float
        )
        points = point_values[: 3 * point_count].reshape((-1, 3))
        cell_count = int(lines[cells_index].split()[1])
        cells = [
            tuple(int(value) for value in line.split()[1:])
            for line in lines[cells_index + 1 : cells_index + 1 + cell_count]
        ]
        return points, cells

    flat_points, flat_cells = _run(flat, False)
    relief_points, relief_cells = _run(relief, True)

    assert len(relief_cells) == len(flat_cells)
    assert relief_cells == flat_cells
    np.testing.assert_allclose(relief_points[:, :2], flat_points[:, :2])
    surface = np.isclose(flat_points[:, 2], 0.0)
    assert np.any(surface)
    assert np.all(relief_points[surface, 2] < 0.0)
    south = relief_points[surface & np.isclose(flat_points[:, 0], -2000.0), 2]
    north = relief_points[surface & np.isclose(flat_points[:, 0], 2000.0), 2]
    assert np.mean(north) < np.mean(south)


def test_relief_bounds_in_station_frame_projected_and_geographic():
    from mtvis.callbacks.model_building_callbacks import _relief_bounds_in_station_frame
    from mtvis.io_parsers import _reproject_geographic_surface_axes

    projected_meta = {
        "coordinate_system": "projected",
        "x_min": 100.0,
        "x_max": 200.0,
        "y_min": 300.0,
        "y_max": 400.0,
    }
    assert _relief_bounds_in_station_frame(projected_meta, 32646) == (
        100.0,
        200.0,
        300.0,
        400.0,
    )

    pytest.importorskip("pyproj")
    geographic_meta = {
        "coordinate_system": "geographic",
        "nx": 5,
        "ny": 5,
        "input_x_min": 92.0,
        "input_x_max": 92.4,
        "input_y_min": 25.5,
        "input_y_max": 25.9,
        "center_lon": 92.2,
        "center_lat": 25.7,
        "x_min": 92.0,
        "x_max": 92.4,
        "y_min": 25.5,
        "y_max": 25.9,
    }
    bounds = _relief_bounds_in_station_frame(geographic_meta, 32646)
    reprojected = _reproject_geographic_surface_axes(
        geographic_meta, 5, 5, 32646
    )

    assert reprojected is not None
    east_axis, north_axis = reprojected
    assert bounds == pytest.approx(
        (
            float(np.min(east_axis)),
            float(np.max(east_axis)),
            float(np.min(north_axis)),
            float(np.max(north_axis)),
        )
    )


def test_prepare_dhexa_topography_projects_each_geographic_point_once():
    pyproj = pytest.importorskip("pyproj")
    from mtvis.callbacks.model_building_callbacks import _prepare_dhexa_topography
    from mtvis.io_parsers import (
        project_stations_to_model_xy_m,
        read_topography_xyz_content,
    )

    stations = [
        StationData(name="A", lat=25.60, lon=92.00, x=0.0, y=0.0, z=0.0),
        StationData(name="B", lat=25.70, lon=92.10, x=0.0, y=0.0, z=0.0),
    ]
    projection = project_stations_to_model_xy_m(stations=stations, model_epsg=32646)
    for station, east, north in zip(
        stations, projection["east"], projection["north"]
    ):
        station.x = float(east)
        station.y = float(north)
    topography = read_topography_xyz_content(
        "\n".join(
            [
                f"{lon} {lat} {elevation}"
                for lat, elevations in (
                    (23.0, (100, 200, 300)),
                    (25.0, (400, 500, 600)),
                    (27.0, (700, 800, 900)),
                )
                for lon, elevation in zip((89.0, 92.0, 95.0), elevations)
            ]
        ),
        source_name="wide_geographic.xyz",
    )
    model = {
        "projection_epsg": 32646,
        "center_east": projection["center_east"],
        "center_north": projection["center_north"],
        "topography_center_east": projection["center_east"],
        "topography_center_north": projection["center_north"],
    }

    prepared, prepared_model = _prepare_dhexa_topography(
        topography, model, stations, project_stations_to_model_xy_m
    )
    result = build_femtic_rectangular_meshgen(
        model={
            "dx": [1000.0],
            "dy": [1000.0],
            "dz": [1000.0],
            "origin": (0.0, 0.0, 0.0),
            **prepared_model,
        },
        initial_resistivity=500.0,
        topography=prepared,
    )
    serialized = np.asarray(
        [
            [float(value) for value in line.split()]
            for line in result["topography_text"].splitlines()
        ]
    )
    lon_grid, lat_grid = np.meshgrid((89.0, 92.0, 95.0), (23.0, 25.0, 27.0))
    transformer = pyproj.Transformer.from_crs(4326, 32646, always_xy=True)
    expected_east, expected_north = transformer.transform(lon_grid, lat_grid)
    recovered_east = (
        serialized[:, 1] * 1000.0 + prepared_model["topography_center_east"]
    )
    recovered_north = (
        serialized[:, 0] * 1000.0 + prepared_model["topography_center_north"]
    )

    np.testing.assert_allclose(
        recovered_east, np.asarray(expected_east).ravel(), atol=1e-6
    )
    np.testing.assert_allclose(
        recovered_north, np.asarray(expected_north).ravel(), atol=1e-6
    )
    np.testing.assert_allclose(
        serialized[:, 2], -np.arange(100.0, 1000.0, 100.0) / 1000.0
    )
    assert prepared_model["topography_center_east"] == pytest.approx(
        projection["center_east"]
    )
    assert prepared_model["topography_center_north"] == pytest.approx(
        projection["center_north"]
    )


def test_prepare_dhexa_topography_keeps_projected_input_unchanged():
    from mtvis.callbacks.model_building_callbacks import _prepare_dhexa_topography

    topography = {
        "x_values": [499_000.0, 501_000.0],
        "y_values": [5_999_000.0, 6_001_000.0],
        "z_grid": [[100.0, 200.0], [300.0, 400.0]],
        "meta": {"coordinate_system": "projected"},
    }
    model = {
        "projection_epsg": 32646,
        "center_east": 500_000.0,
        "center_north": 6_000_000.0,
    }

    prepared, _ = _prepare_dhexa_topography(topography, model, [], lambda **_: {})

    assert prepared is topography


def test_topography_alignment_warning_text_thresholds():
    from mtvis.callbacks.model_building_callbacks import (
        topography_alignment_warning_text,
    )

    base = {
        "topography_active": True,
        "topography_coordinate_system": "geographic",
        "topography_projected_with_epsg": 32646,
    }
    assert topography_alignment_warning_text(
        {**base, "topography_alignment_residual_m": 50.0}
    ) == ""

    message = topography_alignment_warning_text(
        {**base, "topography_alignment_residual_m": 1500.0}
    )
    assert "1500" in message
    assert "EPSG:32646" in message


def test_default_air_blocks_segments_and_degeneracy():
    assert helpers._default_air_blocks({}, 50.0) == [
        {"count": 1.0, "factor": 1.0}
    ]
    extremes = {
        "grid_min": 0.0,
        "grid_max": 3000.0,
        "site_min": 1000.0,
        "site_max": 1200.0,
        "core_max": 2000.0,
        "pad_max": 3000.0,
    }

    blocks = helpers._default_air_blocks(extremes, 100.0)

    assert len(blocks) >= 3
    assert all(block["factor"] == 1.0 for block in blocks)
    assert all(block["count"] >= 1 for block in blocks)


def test_preview_model_serialization_round_trips_topography_fields():
    model = {
        "dx": np.array([100.0], dtype=float),
        "dy": np.array([100.0], dtype=float),
        "dz": np.array([50.0], dtype=float),
        "origin": (0.0, 0.0, 0.0),
        "core_nx": 1,
        "core_ny": 1,
        "projection_epsg": 32646,
        "topography_active": True,
        "topography_alignment_residual_m": 1234.5,
        "topography_coordinate_system": "geographic",
        "topography_projected_with_epsg": 32646,
        "air_excess_cells_dropped": 4,
        "relief_extremes_m": {"grid_min": 0.0, "grid_max": 200.0},
    }

    restored = helpers._deserialize_preview_model(
        helpers._serialize_preview_model(model)
    )

    assert restored is not None
    assert restored["topography_active"] is True
    assert restored["topography_alignment_residual_m"] == 1234.5
    assert restored["topography_coordinate_system"] == "geographic"
    assert restored["topography_projected_with_epsg"] == 32646
    assert restored["air_excess_cells_dropped"] == 4
    assert restored["relief_extremes_m"]["grid_max"] == 200.0


def test_topography_air_budget_and_extremes_text():
    from mtvis.callbacks.model_building_callbacks import (
        _topography_relief_extremes_text,
        topography_air_budget_text,
    )

    assert topography_air_budget_text({"topography_active": True}) == ""
    warning = topography_air_budget_text(
        {"topography_active": True, "air_autofill_height_m": 80.0}
    )
    assert "80" in warning
    assert "не покрывает" in warning

    text = _topography_relief_extremes_text(
        {
            "topography_active": True,
            "relief_extremes_m": {
                "site_min": 100.0,
                "site_max": 200.0,
                "core_min": 50.0,
                "core_max": 300.0,
                "pad_min": 10.0,
                "pad_max": 400.0,
            },
        }
    )
    assert "станции 100..200" in text
    assert "ядро 50..300" in text
    assert "паддинг 10..400" in text


def test_ocean_diagnostic_messages_cover_modes_and_warnings():
    from mtvis.callbacks.model_building_callbacks import ocean_diagnostic_messages

    dry = ocean_diagnostic_messages(
        {
            "topography_active": True,
            "ocean_mode": "none",
            "topography_negative_node_count": 3,
        }
    )
    assert "3 отрицательных" in dry[0][0]
    assert dry[0][1] is False

    sea = ocean_diagnostic_messages(
        {
            "topography_active": True,
            "ocean_mode": "sea",
            "ocean_conductance_error_percent": 11.0,
            "ocean_conductance_core_error_percent": -2.0,
            "ocean_mixed_cell_count": 4,
            "ocean_mixed_core_cell_count": 2,
            "ocean_recommended_first_cell_m": 8.0,
        },
        {"water_station_names": ["ST01"]},
    )
    assert "+11.00%" in sea[0][0]
    assert sea[0][1] is True
    assert any("ST01" in text and warning for text, warning in sea)
    assert any("8.0 м" in text for text, _warning in sea)


def test_read_topography_disk_path_reads_and_validates(tmp_path):
    from mtvis.callbacks.model_building_callbacks import _read_topography_disk_path

    relief = tmp_path / "relief.xyz"
    relief.write_text("0 0 10\n1 0 20\n", encoding="utf-8")

    text, name = _read_topography_disk_path(f'  "{relief}"  ')

    assert "0 0 10" in text
    assert name == "relief.xyz"
    with pytest.raises(ValueError):
        _read_topography_disk_path("   ")
    with pytest.raises(ValueError):
        _read_topography_disk_path(str(tmp_path / "missing.xyz"))


def test_split_counts_even_balanced_distribution():
    assert helpers._split_counts_even(10, 3) == [4, 3, 3]


def test_split_counts_even_handles_zero_total():
    assert helpers._split_counts_even(0, 4) == [0, 0, 0, 0]


def test_coerce_padding_blocks_enforces_min_total_count():
    blocks = helpers._coerce_padding_blocks(
        raw_blocks=[{"count": 1, "factor": 1.2}, {"count": 1, "factor": 1.4}],
        default_count=0,
        default_factor=1.2,
        min_total_count=5,
    )
    counts = [int(block["count"]) for block in blocks]
    assert sum(counts) == 5
    assert counts == [3, 2]


def test_coerce_padding_blocks_uses_defaults_for_invalid_input():
    blocks = helpers._coerce_padding_blocks(
        raw_blocks=None,
        default_count=6,
        default_factor=1.35,
        min_total_count=0,
    )
    assert blocks == [{"count": 6.0, "factor": 1.35}]


def test_padding_total_count_matches_sum():
    total = helpers._padding_total_count(
        raw_blocks=[{"count": 2, "factor": 1.1}, {"count": 5, "factor": 1.3}],
        min_total_count=0,
    )
    assert total == 7


def test_redistribute_padding_blocks_preserves_block_structure():
    blocks = helpers._redistribute_padding_blocks(
        raw_blocks=[{"count": 2, "factor": 1.1}, {"count": 5, "factor": 1.3}],
        target_total_count=10,
        default_count=10,
        default_factor=1.2,
        min_total_count=0,
    )
    assert blocks == [{"count": 5.0, "factor": 1.1}, {"count": 5.0, "factor": 1.3}]


def test_build_preview_model_from_controls_rejects_invalid_sizes(monkeypatch):
    monkeypatch.setattr(
        helpers,
        "build_modem_ws_model_from_stations",
        lambda **kwargs: kwargs,
    )

    with np.testing.assert_raises(ValueError):
        helpers._build_preview_model_from_controls(
            stations=[],
            cells_between_points=5,
            local_origin_east=0,
            local_origin_north=0,
            core_cell_size_x=0,
            core_cell_size_y=100,
            core_count_x_base=10,
            core_count_y_base=10,
            margin_n_x=1,
            margin_s_x=1,
            margin_e_y=1,
            margin_w_y=1,
            horizontal_pad_first_x=100,
            horizontal_pad_blocks_x=[{"count": 2, "factor": 1.2}],
            horizontal_pad_first_y=100,
            horizontal_pad_blocks_y=[{"count": 2, "factor": 1.2}],
            vertical_first=50,
            vertical_blocks=[{"count": 5, "factor": 1.2}],
            initial_resistivity=100,
        )


def test_round_to_step():
    assert np.isclose(helpers._round_to_step(123.0, 10.0), 120.0)
    assert np.isclose(helpers._round_to_step(126.0, 10.0), 130.0)


def test_preview_model_serialization_preserves_east_north_aliases():
    model = {
        "dx": np.array([100.0, 200.0], dtype=float),
        "dy": np.array([10.0, 20.0], dtype=float),
        "dz": np.array([5.0], dtype=float),
        "origin": (1000.0, 2000.0, 50.0),
        "core_nx": 2,
        "core_ny": 2,
        "projection_epsg": 32646,
        "center_east": 1234.0,
        "center_north": 5678.0,
        "center_lat": 52.0,
        "center_lon": 119.0,
        "topography_air_layers": 3,
    }

    serialized = helpers._serialize_preview_model(model)
    assert serialized["east_widths"] == [100.0, 200.0]
    assert serialized["north_widths"] == [10.0, 20.0]
    assert serialized["origin_east"] == 1000.0
    assert serialized["origin_north"] == 2000.0

    restored = helpers._deserialize_preview_model(serialized)
    assert restored is not None
    assert restored["origin_east"] == 1000.0
    assert restored["origin_north"] == 2000.0
    assert restored["east_widths"].tolist() == [100.0, 200.0]
    assert restored["north_widths"].tolist() == [10.0, 20.0]
    assert restored["topography_air_layers"] == 3


def test_preview_model_serialization_replaces_nan_geo_center_with_none_in_store():
    model = {
        "dx": np.array([100.0], dtype=float),
        "dy": np.array([200.0], dtype=float),
        "dz": np.array([50.0], dtype=float),
        "origin": (0.0, 0.0, 0.0),
        "core_nx": 1,
        "core_ny": 1,
        "projection_epsg": None,
        "center_east": 0.0,
        "center_north": 0.0,
        "center_lat": np.nan,
        "center_lon": np.nan,
    }

    serialized = helpers._serialize_preview_model(model)
    assert serialized["center_lat"] is None
    assert serialized["center_lon"] is None

    restored = helpers._deserialize_preview_model(serialized)
    assert restored is not None
    assert np.isnan(restored["center_lat"])
    assert np.isnan(restored["center_lon"])


def test_build_preview_model_from_controls_includes_topography_air_layers(monkeypatch):
    monkeypatch.setattr(
        helpers,
        "build_modem_ws_model_from_stations",
        build_modem_ws_model_from_stations,
    )
    stations = [
        StationData(name="ST01", lat=0.0, lon=0.0, x=-5.0, y=-5.0, z=0.0),
        StationData(name="ST02", lat=0.0, lon=0.0, x=5.0, y=5.0, z=0.0),
    ]
    topography = {
        "source_name": "surface.xyz",
        "x_values": [-5.0, 5.0],
        "y_values": [-5.0, 5.0],
        "z_grid": [[0.0, 14.0], [0.0, 14.0]],
        "meta": {"format": "regular_xyz"},
    }

    model = helpers._build_preview_model_from_controls(
        stations=stations,
        cells_between_points=5.0,
        local_origin_east=0.0,
        local_origin_north=0.0,
        core_cell_size_x=10.0,
        core_cell_size_y=10.0,
        core_count_x_base=2,
        core_count_y_base=2,
        margin_n_x=0,
        margin_s_x=0,
        margin_e_y=0,
        margin_w_y=0,
        horizontal_pad_first_x=10.0,
        horizontal_pad_blocks_x=[{"count": 0, "factor": 1.0}],
        horizontal_pad_first_y=10.0,
        horizontal_pad_blocks_y=[{"count": 0, "factor": 1.0}],
        vertical_first=10.0,
        vertical_blocks=[{"count": 1, "factor": 1.0}],
        initial_resistivity=100.0,
        topography=topography,
    )

    assert model["topography_air_layers"] == 2
    assert np.asarray(model["dz"], dtype=float).tolist()[:2] == [4.0, 10.0]


def test_station_store_payload_roundtrip_supports_east_north_aliases():
    station = StationData(
        name="ST01",
        lat=52.0,
        lon=119.0,
        x=1500.0,
        y=-250.0,
        z=10.0,
        frequencies=[],
    )

    payload = helpers.stations_to_store_payload([station])
    assert payload[0]["east"] == 1500.0
    assert payload[0]["north"] == -250.0

    payload_without_xy = [{key: value for key, value in payload[0].items() if key not in {"x", "y"}}]
    restored = helpers.stations_from_store_payload(payload_without_xy)

    assert len(restored) == 1
    assert restored[0].x == 1500.0
    assert restored[0].y == -250.0


def test_recommend_dat_period_grid_keeps_raw_data_bounds():
    station = StationData(
        name="ST01",
        lat=0.0,
        lon=0.0,
        x=0.0,
        y=0.0,
        z=0.0,
        frequencies=[
            FrequencyData(
                period=12.5,
                zxy=ComponentData(12.5, Component.ZXY, 1.0, 0.0, 0.1),
            ),
            FrequencyData(
                period=9876.5,
                zxy=ComponentData(9876.5, Component.ZXY, 1.0, 0.0, 0.1),
            ),
        ],
    )

    result = helpers._recommend_dat_period_grid([station])
    assert result["period_min"] == 12.5
    assert result["period_max"] == 9876.5
    assert result["periods_per_decade"] == 5.0


@pytest.mark.parametrize(("period", "rho", "expected_m"), [
    (1.0, 1.0, 503.292121),
    (0.01, 100.0, 503.292121),
    (2.0, 8.0, 2013.168484),
    (100.0, 25.0, 25164.606052),
])
def test_classical_skin_depth_in_metres(period, rho, expected_m):
    assert helpers._skin_depth_m(period, rho) == pytest.approx(expected_m, rel=1e-8)


def test_recommended_vertical_first_prefers_q10_from_each_stations_shortest_usable_period():
    stations = [
        StationData(
            name="ST01",
            lat=0.0,
            lon=0.0,
            x=0.0,
            y=0.0,
            z=0.0,
            frequencies=[
                FrequencyData(
                    period=4.0,
                    zxy=ComponentData(4.0, Component.ZXY, 0.1, 0.0, 0.1),
                ),
                FrequencyData(
                    period=1.0,
                    zxy=ComponentData(1.0, Component.ZXY, np.sqrt(5), 0.0, 0.1),
                    zyx=ComponentData(1.0, Component.ZYX, 5.0, 0.0, 0.1),
                ),
            ],
        ),
        StationData(
            name="ST02", lat=0.0, lon=0.0, x=5000.0, y=0.0, z=0.0,
            frequencies=[
                FrequencyData(period=0.5),
                FrequencyData(
                    period=2.0,
                    zyx=ComponentData(2.0, Component.ZYX, np.sqrt(5), 0.0, 0.1),
                ),
            ],
        ),
    ]

    # rho_a * T is 1 and 4 at the selected periods (1 and 2 s).
    assert helpers._short_period_station_skin_depths(stations) == pytest.approx(
        [503.292121, 1006.584242]
    )
    vertical_first = helpers._recommended_vertical_first_m(
        stations,
        rho_ref=100.0,
        period_min=1.0,
    )
    # Linear Q10 is 553.621333 m, so the first layer is 111 m.
    assert vertical_first == 111.0


def test_recommended_vertical_first_prefers_halfspace_when_it_is_shallower():
    stations = [
        StationData(
            name="ST01",
            lat=0.0,
            lon=0.0,
            x=0.0,
            y=0.0,
            z=0.0,
            frequencies=[
                FrequencyData(
                    period=1.0,
                    zxy=ComponentData(1.0, Component.ZXY, 22.360679775, 0.0, 0.1),
                    zyx=ComponentData(1.0, Component.ZYX, 22.360679775, 0.0, 0.1),
                )
            ],
        )
    ]

    vertical_first = helpers._recommended_vertical_first_m(
        stations,
        rho_ref=1.0,
        period_min=1.0,
    )
    assert vertical_first == 101.0


def test_recommended_vertical_first_has_one_meter_minimum():
    vertical_first = helpers._recommended_vertical_first_m(
        [],
        rho_ref=100.0,
        period_min=1.0,
        data_q10_skin_depth=2.0,
    )
    assert vertical_first == 1.0


def test_recommended_target_depth_scales_with_user_depth_factor():
    depth_3 = helpers._recommended_target_depth_m(
        rho_ref=1.0,
        period_max=1.0,
        depth_factor=3.0,
    )
    depth_5 = helpers._recommended_target_depth_m(
        rho_ref=1.0,
        period_max=1.0,
        depth_factor=5.0,
    )

    assert depth_3 == pytest.approx(3.0 * 503.292121)
    assert depth_5 == pytest.approx(5.0 * 503.292121)


def test_recommend_ws_parameters_uses_depth_factor_for_vertical_count():
    stations = [
        StationData(
            name="ST01",
            lat=0.0,
            lon=0.0,
            x=0.0,
            y=0.0,
            z=0.0,
            frequencies=[
                FrequencyData(
                    period=1.0,
                    zxy=ComponentData(1.0, Component.ZXY, 10.0, 0.0, 0.1),
                    zyx=ComponentData(1.0, Component.ZYX, 10.0, 0.0, 0.1),
                ),
                FrequencyData(
                    period=100.0,
                    zxy=ComponentData(100.0, Component.ZXY, 10.0, 0.0, 0.1),
                    zyx=ComponentData(100.0, Component.ZYX, 10.0, 0.0, 0.1),
                ),
            ],
        ),
        StationData(
            name="ST02",
            lat=0.0,
            lon=0.0,
            x=1000.0,
            y=0.0,
            z=0.0,
            frequencies=[
                FrequencyData(
                    period=1.0,
                    zxy=ComponentData(1.0, Component.ZXY, 10.0, 0.0, 0.1),
                    zyx=ComponentData(1.0, Component.ZYX, 10.0, 0.0, 0.1),
                ),
                FrequencyData(
                    period=100.0,
                    zxy=ComponentData(100.0, Component.ZXY, 10.0, 0.0, 0.1),
                    zyx=ComponentData(100.0, Component.ZYX, 10.0, 0.0, 0.1),
                ),
            ],
        ),
    ]

    rec_3 = helpers._recommend_ws_parameters(
        stations,
        default_rho=100.0,
        cells_between_points=5.0,
        period_min=1.0,
        period_max=100.0,
        depth_factor=3.0,
    )
    rec_5 = helpers._recommend_ws_parameters(
        stations,
        default_rho=100.0,
        cells_between_points=5.0,
        period_min=1.0,
        period_max=100.0,
        depth_factor=5.0,
    )

    assert rec_3["vertical_first"] == rec_5["vertical_first"]
    assert rec_5["vertical_count"] > rec_3["vertical_count"]


def test_selected_periods_and_rho_update_shared_physical_targets():
    stations = [
        StationData(name="S1", lat=0.0, lon=0.0, x=0.0, y=0.0, z=0.0),
        StationData(name="S2", lat=0.0, lon=0.0, x=5000.0, y=0.0, z=0.0),
    ]
    base = helpers._recommend_ws_parameters(
        stations,
        default_rho=100.0,
        period_min=0.01,
        period_max=100.0,
        short_period_pd_q10=1.0e9,
    )
    lower_maximum_frequency = helpers._recommend_ws_parameters(
        stations,
        default_rho=100.0,
        period_min=1.0,
        period_max=100.0,
        short_period_pd_q10=1.0e9,
    )
    lower_minimum_frequency = helpers._recommend_ws_parameters(
        stations,
        default_rho=100.0,
        period_min=0.01,
        period_max=1000.0,
        short_period_pd_q10=1.0e9,
    )
    higher_rho = helpers._recommend_ws_parameters(
        stations,
        default_rho=400.0,
        period_min=0.01,
        period_max=100.0,
        short_period_pd_q10=1.0e9,
    )

    assert lower_maximum_frequency["recommended_first_dz_m"] > base["recommended_first_dz_m"]
    assert lower_minimum_frequency["target_depth_m"] > base["target_depth_m"]
    assert (
        lower_minimum_frequency["target_padding_each_side_m"]
        > base["target_padding_each_side_m"]
    )
    assert higher_rho["recommended_first_dz_m"] > base["recommended_first_dz_m"]
    assert higher_rho["target_depth_m"] > base["target_depth_m"]
    assert higher_rho["target_padding_each_side_m"] > base["target_padding_each_side_m"]


def test_shared_physical_payload_is_reused_without_regular_grid_state():
    stations = [
        StationData(name="S1", lat=0.0, lon=0.0, x=0.0, y=0.0, z=0.0),
        StationData(name="S2", lat=0.0, lon=0.0, x=5000.0, y=0.0, z=0.0),
    ]
    physical = helpers._recommend_ws_parameters(
        stations,
        default_rho=400.0,
        period_min=1.0,
        period_max=1000.0,
        short_period_pd_q10=1.0e9,
    )
    shared_names = (
        "period_min",
        "period_max",
        "initial_resistivity",
        "rho_ref",
        "short_period_pd_q10",
        "station_spacing_m",
        "recommended_first_dz_m",
        "target_depth_m",
        "target_padding_each_side_m",
    )
    payload = {name: physical[name] for name in shared_names}

    reference = helpers._recommend_ws_parameters(
        stations,
        default_rho=1.0,
        cells_between_points=5.0,
        period_min=0.001,
        period_max=0.01,
        physical_recommendations=payload,
    )
    fallback_reference = helpers._recommend_ws_parameters(
        stations,
        default_rho=100.0,
        cells_between_points=5.0,
        period_min=0.01,
        period_max=100.0,
    )

    for name in shared_names:
        assert reference[name] == physical[name]
    assert reference["vertical_count"] != fallback_reference["vertical_count"]
    assert (
        reference["horizontal_pad_count_x"]
        > fallback_reference["horizontal_pad_count_x"]
    )
