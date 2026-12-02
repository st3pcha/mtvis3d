import numpy as np
import pyvista as pv
import pytest

from mtvis import sections_plotting
from mtvis.i18n import render_message
from mtvis.mt_data_structures import Component, ComponentData, FrequencyData, MTDataset, StationData
from mtvis.sections_plotting import (
    _aligned_profile_station_lists,
    _ordered_profile_stations,
    _ordered_stations_along_polyline,
    _plotly_heatmap_edges_from_centers,
    _profile_depth_axis_from_z_coords,
    _profile_axis_range,
    _resolve_aligned_profile_context,
    _trim_manual_profile_samples_to_station_span,
    configure_runtime,
    create_multiple_pseudo_sections_plotly,
    create_inversion_rms_plotly,
    create_obs_curves_sections_plotly,
    find_n_perpendicular_cells,
    observed_panel_groups,
)


def _make_station(name: str, east: float, north: float) -> StationData:
    return StationData(
        name=name,
        lat=0.0,
        lon=0.0,
        x=east,
        y=north,
        z=0.0,
    )


def _hexa_grid(
    dimensions: tuple[int, int, int] = (4, 4, 4),
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> pv.UnstructuredGrid:
    x, y, z = np.meshgrid(
        np.arange(dimensions[0], dtype=float) + origin[0],
        np.arange(dimensions[1], dtype=float) + origin[1],
        np.arange(dimensions[2], dtype=float) + origin[2],
        indexing="ij",
    )
    return pv.StructuredGrid(x, y, z).cast_to_unstructured_grid()


def test_unstructured_profile_markers_follow_local_heatmap_surface(monkeypatch):
    monkeypatch.setattr(
        sections_plotting,
        "LABELS",
        {"rho": "rho", "distance": "distance"},
    )
    stations = [
        _make_station("A", east=0.0, north=0.0),
        _make_station("B", east=1.0, north=0.0),
        _make_station("C", east=2.0, north=0.0),
    ]
    heatmap = np.asarray(
        [
            [1.0, 12.0, 12.0],
            [1.0, 1.0, 12.0],
            [1.0, 1.0, 1.0],
        ]
    )

    figure, _ = sections_plotting._build_unstructured_profile_heatmap_figure(
        heatmap_data=heatmap,
        profile_distances=np.asarray([0.0, 1.0, 2.0]),
        sample_distance=1.0,
        depth_edges=np.asarray([-1.0, 0.0, 1.0, 2.0]),
        station_distances=np.asarray([0.0, 1.0, 2.0]),
        ordered_profile_stations=stations,
        is_manual_profile=False,
        color_range=None,
        colorscale="Jet",
        equal_axis_scale=False,
        status_name="Tetra",
        depth_count_label="levels",
    )

    assert np.asarray(figure.data[1].y, dtype=float) == pytest.approx(
        [-1.0, 0.0, 1.0]
    )
    assert np.asarray(figure.data[0].x, dtype=float) == pytest.approx(
        [-0.5, 0.5, 1.5, 2.5]
    )
    assert np.asarray(figure.data[0].y, dtype=float) == pytest.approx(
        [-1.0, 0.0, 1.0, 2.0]
    )
    assert figure.layout.margin.t == 45
    assert not figure.layout.shapes


def test_dhexa_profile_heatmap_uses_canonical_geometry(monkeypatch):
    grid = _hexa_grid()
    centers = grid.cell_centers().points
    grid.cell_data["resistivity"] = np.where(
        centers[:, 1] < 1.5,
        10.0,
        np.where(centers[:, 1] > 1.5, 30.0, 100.0),
    )
    stations = MTDataset(
        stations=[
            _make_station("A", east=0.5, north=1.5),
            _make_station("B", east=1.5, north=1.5),
            _make_station("C", east=2.5, north=1.5),
        ]
    )
    monkeypatch.setattr(sections_plotting, "cache_dataset", grid)
    monkeypatch.setattr(sections_plotting, "obs_data", stations)
    monkeypatch.setattr(sections_plotting, "model_data", None)
    monkeypatch.setattr(
        sections_plotting,
        "LABELS",
        {"rho": "rho", "distance": "distance"},
    )
    monkeypatch.setattr(
        sections_plotting,
        "_get_unstructured_profile_raster",
        lambda **_: pytest.fail("legacy sampler was called"),
    )

    figure, status = sections_plotting.create_profile_heatmap_plotly(
        sample_distance=1.2,
        max_depth_auto=False,
        max_depth=3.0,
        colorscale="Jet",
        equal_axis_scale=False,
    )

    repeated, _ = sections_plotting.create_profile_heatmap_plotly(
        sample_distance=0.01,
        max_depth_auto=False,
        max_depth=3.0,
        colorscale="Jet",
        equal_axis_scale=False,
    )

    heatmap = np.asarray(figure.data[0].z, dtype=float)
    assert status.startswith("✅ canonical cell-driven slice")
    assert heatmap.shape == (500, 800)
    assert np.any(np.isfinite(heatmap))
    np.testing.assert_allclose(
        np.asarray(repeated.data[0].z, dtype=float), heatmap, equal_nan=True
    )


def test_dhexa_profile_heatmap_includes_earth_above_zero(monkeypatch):
    grid = _hexa_grid(origin=(0.0, 0.0, -1.0))
    centers = grid.cell_centers().points
    grid.cell_data["resistivity"] = np.where(
        centers[:, 1] < 1.5,
        10.0,
        np.where(centers[:, 1] > 1.5, 30.0, 100.0),
    )
    stations = MTDataset(
        stations=[
            _make_station("A", east=0.5, north=1.5),
            _make_station("B", east=1.5, north=1.5),
            _make_station("C", east=2.5, north=1.5),
        ]
    )
    monkeypatch.setattr(sections_plotting, "cache_dataset", grid)
    monkeypatch.setattr(sections_plotting, "obs_data", stations)
    monkeypatch.setattr(sections_plotting, "model_data", None)
    monkeypatch.setattr(
        sections_plotting,
        "LABELS",
        {"rho": "rho", "distance": "distance"},
    )

    figure, status = sections_plotting.create_profile_heatmap_plotly(
        max_depth_auto=False,
        max_depth=2.0,
        colorscale="Jet",
        equal_axis_scale=False,
    )

    assert status.startswith("✅ canonical cell-driven slice")
    assert float(figure.data[0].y[0]) < 0.0
    assert np.asarray(figure.data[1].y, dtype=float) == pytest.approx(-1.0)


def test_unstructured_profile_heatmap_air_toggle_changes_visibility(monkeypatch):
    grid = _hexa_grid()
    centers = np.asarray(grid.cell_centers().points)
    grid.cell_data["resistivity"] = np.where(centers[:, 2] < 1.0, 1e12, 100.0)
    stations = MTDataset(
        stations=[
            _make_station("A", east=0.5, north=1.5),
            _make_station("B", east=1.5, north=1.5),
            _make_station("C", east=2.5, north=1.5),
        ]
    )
    monkeypatch.setattr(sections_plotting, "cache_dataset", grid)
    monkeypatch.setattr(sections_plotting, "obs_data", stations)
    monkeypatch.setattr(sections_plotting, "model_data", None)
    monkeypatch.setattr(
        sections_plotting,
        "LABELS",
        {"rho": "rho", "distance": "distance"},
    )
    canonical_objects = []
    original_get_canonical = sections_plotting._get_unstructured_canonical_profile_slice

    def record_canonical(*args, **kwargs):
        canonical = original_get_canonical(*args, **kwargs)
        canonical_objects.append(canonical)
        return canonical

    monkeypatch.setattr(
        sections_plotting, "_get_unstructured_canonical_profile_slice", record_canonical
    )
    monkeypatch.setattr(
        sections_plotting,
        "_get_unstructured_profile_raster",
        lambda **_: pytest.fail("legacy sampler was called"),
    )

    hidden, _ = sections_plotting.create_profile_heatmap_plotly(
        sample_distance=1.0,
        max_depth_auto=False,
        max_depth=3.0,
        hide_air_cells=True,
        equal_axis_scale=False,
    )
    visible, _ = sections_plotting.create_profile_heatmap_plotly(
        sample_distance=1.0,
        max_depth_auto=False,
        max_depth=3.0,
        hide_air_cells=False,
        equal_axis_scale=False,
    )

    assert float(np.asarray(hidden.data[0].y, dtype=float)[0]) == pytest.approx(0.0)
    assert np.isnan(np.asarray(hidden.data[0].z, dtype=float)[0]).all()
    assert float(np.asarray(visible.data[0].y, dtype=float)[0]) == pytest.approx(0.0)
    assert np.asarray(visible.data[0].z, dtype=float)[0] == pytest.approx(12.0)
    assert canonical_objects[0] is canonical_objects[1]


def test_tetra_profile_heatmap_uses_canonical_geometry(monkeypatch):
    grid = pv.ImageData(dimensions=(4, 4, 4)).triangulate()
    centers = grid.cell_centers().points
    grid.cell_data["resistivity"] = np.where(
        centers[:, 1] < 1.0,
        10.0,
        np.where(centers[:, 1] > 2.0, 30.0, 100.0),
    )
    stations = MTDataset(
        stations=[
            _make_station("A", east=0.5, north=1.5),
            _make_station("B", east=1.5, north=1.5),
            _make_station("C", east=2.5, north=1.5),
        ]
    )
    monkeypatch.setattr(sections_plotting, "cache_dataset", grid)
    monkeypatch.setattr(sections_plotting, "obs_data", stations)
    monkeypatch.setattr(sections_plotting, "model_data", None)
    monkeypatch.setattr(
        sections_plotting,
        "LABELS",
        {"rho": "rho", "distance": "distance"},
    )
    monkeypatch.setattr(
        sections_plotting,
        "_get_unstructured_profile_raster",
        lambda **_: pytest.fail("legacy sampler was called"),
    )

    figure, status = sections_plotting.create_profile_heatmap_plotly(
        sample_distance=1.2,
        max_depth_auto=False,
        max_depth=3.0,
        colorscale="Jet",
        equal_axis_scale=False,
    )

    heatmap = np.asarray(figure.data[0].z, dtype=float)
    assert status.startswith("✅ canonical cell-driven slice")
    assert heatmap.shape == (500, 800)
    assert np.any(np.isfinite(heatmap))


def test_tetra_profile_heatmap_includes_earth_above_zero(monkeypatch):
    grid = pv.ImageData(
        dimensions=(4, 4, 4),
        origin=(0.0, 0.0, -1.0),
    ).triangulate()
    centers = grid.cell_centers().points
    grid.cell_data["resistivity"] = np.where(
        centers[:, 1] < 1.0,
        10.0,
        np.where(centers[:, 1] > 2.0, 30.0, 100.0),
    )
    stations = MTDataset(
        stations=[
            _make_station("A", east=0.5, north=1.5),
            _make_station("B", east=1.5, north=1.5),
            _make_station("C", east=2.5, north=1.5),
        ]
    )
    monkeypatch.setattr(sections_plotting, "cache_dataset", grid)
    monkeypatch.setattr(sections_plotting, "obs_data", stations)
    monkeypatch.setattr(sections_plotting, "model_data", None)
    monkeypatch.setattr(
        sections_plotting,
        "LABELS",
        {"rho": "rho", "distance": "distance"},
    )

    figure, status = sections_plotting.create_profile_heatmap_plotly(
        sample_distance=1.2,
        max_depth_auto=False,
        max_depth=2.0,
        colorscale="Jet",
        equal_axis_scale=False,
    )

    assert status.startswith("✅ canonical cell-driven slice")
    assert float(figure.data[0].y[0]) < 0.0
    assert np.asarray(figure.data[1].y, dtype=float) == pytest.approx(-1.0)


def test_unstructured_profile_heatmap_reuses_raster_for_style_changes(monkeypatch):
    grid = pv.ImageData(dimensions=(4, 4, 4)).triangulate()
    grid.cell_data["resistivity"] = np.full(grid.n_cells, 20.0)
    stations = MTDataset(
        stations=[
            _make_station("A", east=0.5, north=1.5),
            _make_station("B", east=1.5, north=1.5),
            _make_station("C", east=2.5, north=1.5),
        ]
    )
    monkeypatch.setattr(sections_plotting, "cache_dataset", grid)
    monkeypatch.setattr(sections_plotting, "obs_data", stations)
    monkeypatch.setattr(sections_plotting, "model_data", None)
    monkeypatch.setattr(
        sections_plotting,
        "LABELS",
        {"rho": "rho", "distance": "distance"},
    )

    raster_calls = 0
    canonical_objects = []
    original_rasterize = sections_plotting._rasterize_canonical_profile_slice
    original_get_canonical = sections_plotting._get_unstructured_canonical_profile_slice

    def count_raster_calls(*args, **kwargs):
        nonlocal raster_calls
        raster_calls += 1
        return original_rasterize(*args, **kwargs)

    def record_canonical(*args, **kwargs):
        canonical = original_get_canonical(*args, **kwargs)
        canonical_objects.append(canonical)
        return canonical

    monkeypatch.setattr(
        sections_plotting,
        "_rasterize_canonical_profile_slice",
        count_raster_calls,
    )
    monkeypatch.setattr(
        sections_plotting, "_get_unstructured_canonical_profile_slice", record_canonical
    )
    monkeypatch.setattr(
        sections_plotting,
        "_get_unstructured_profile_raster",
        lambda **_: pytest.fail("legacy sampler was called"),
    )

    first_figure, _ = sections_plotting.create_profile_heatmap_plotly(
        sample_distance=1.2,
        max_depth_auto=False,
        max_depth=3.0,
        color_range=[1.0, 100.0],
        colorscale="Jet",
        equal_axis_scale=False,
    )
    second_figure, _ = sections_plotting.create_profile_heatmap_plotly(
        sample_distance=1.2,
        max_depth_auto=False,
        max_depth=3.0,
        color_range=[10.0, 1000.0],
        colorscale="Viridis",
        equal_axis_scale=False,
    )
    equal_scale_figure, _ = sections_plotting.create_profile_heatmap_plotly(
        sample_distance=1.2,
        max_depth_auto=False,
        max_depth=3.0,
        color_range=[10.0, 1000.0],
        colorscale="Viridis",
        equal_axis_scale=True,
    )

    assert raster_calls == 1
    assert canonical_objects[0] is canonical_objects[1] is canonical_objects[2]
    assert np.asarray(second_figure.data[0].z) == pytest.approx(
        np.asarray(first_figure.data[0].z)
    )
    assert float(first_figure.data[0].zmin) == pytest.approx(0.0)
    assert float(second_figure.data[0].zmin) == pytest.approx(1.0)
    assert first_figure.layout.uirevision == second_figure.layout.uirevision
    assert second_figure.layout.uirevision != equal_scale_figure.layout.uirevision
    assert equal_scale_figure.layout.xaxis.scaleanchor == "y"


def test_unstructured_profile_heatmap_depth_changes_only_rerasterize(monkeypatch):
    grid = pv.ImageData(dimensions=(4, 4, 7)).triangulate()
    grid.cell_data["resistivity"] = np.full(grid.n_cells, 20.0)
    stations = MTDataset(
        stations=[
            _make_station("A", east=0.5, north=1.5),
            _make_station("B", east=1.5, north=1.5),
            _make_station("C", east=2.5, north=1.5),
        ]
    )
    monkeypatch.setattr(sections_plotting, "cache_dataset", grid)
    monkeypatch.setattr(sections_plotting, "obs_data", stations)
    monkeypatch.setattr(sections_plotting, "model_data", None)
    monkeypatch.setattr(
        sections_plotting,
        "LABELS",
        {"rho": "rho", "distance": "distance"},
    )

    raster_depths = []
    canonical_objects = []
    original_rasterize = sections_plotting._rasterize_canonical_profile_slice
    original_get_canonical = sections_plotting._get_unstructured_canonical_profile_slice

    def record_raster_depth(*args, **kwargs):
        raster_depths.append(float(kwargs["z_max"]))
        return original_rasterize(*args, **kwargs)

    def record_canonical(*args, **kwargs):
        canonical = original_get_canonical(*args, **kwargs)
        canonical_objects.append(canonical)
        return canonical

    monkeypatch.setattr(
        sections_plotting,
        "_rasterize_canonical_profile_slice",
        record_raster_depth,
    )
    monkeypatch.setattr(
        sections_plotting, "_get_unstructured_canonical_profile_slice", record_canonical
    )
    monkeypatch.setattr(
        sections_plotting,
        "_get_unstructured_profile_raster",
        lambda **_: pytest.fail("legacy sampler was called"),
    )

    figures = []
    for depth in (4.0, 2.0, 3.0, 5.0):
        figure, _ = sections_plotting.create_profile_heatmap_plotly(
            sample_distance=0.5,
            max_depth_auto=False,
            max_depth=depth,
            hide_air_cells=True,
            equal_axis_scale=False,
        )
        figures.append(figure)

    assert raster_depths == pytest.approx([4.0, 2.0, 3.0, 5.0])
    assert all(item is canonical_objects[0] for item in canonical_objects)
    assert [float(np.asarray(figure.data[0].y)[-1]) for figure in figures] == [
        4.0,
        2.0,
        3.0,
        5.0,
    ]


def test_unstructured_profile_heatmap_zoom_rerasterizes_without_rebuild(monkeypatch):
    grid = pv.ImageData(dimensions=(4, 4, 4)).triangulate()
    grid.cell_data["resistivity"] = np.full(grid.n_cells, 20.0)
    stations = MTDataset(
        stations=[
            _make_station("A", east=0.5, north=1.5),
            _make_station("B", east=1.5, north=1.5),
            _make_station("C", east=2.5, north=1.5),
        ]
    )
    monkeypatch.setattr(sections_plotting, "cache_dataset", grid)
    monkeypatch.setattr(sections_plotting, "obs_data", stations)
    monkeypatch.setattr(sections_plotting, "model_data", None)
    monkeypatch.setattr(
        sections_plotting, "LABELS", {"rho": "rho", "distance": "distance"}
    )
    raster_calls = []
    canonical_objects = []
    original_rasterize = sections_plotting._rasterize_canonical_profile_slice
    original_get_canonical = sections_plotting._get_unstructured_canonical_profile_slice

    def record_raster(*args, **kwargs):
        raster_calls.append(
            (kwargs["s_min"], kwargs["s_max"], kwargs["z_min"], kwargs["z_max"])
        )
        return original_rasterize(*args, **kwargs)

    def record_canonical(*args, **kwargs):
        canonical = original_get_canonical(*args, **kwargs)
        canonical_objects.append(canonical)
        return canonical

    monkeypatch.setattr(
        sections_plotting, "_rasterize_canonical_profile_slice", record_raster
    )
    monkeypatch.setattr(
        sections_plotting, "_get_unstructured_canonical_profile_slice", record_canonical
    )
    full, _ = sections_plotting.create_profile_heatmap_plotly(
        max_depth_auto=False,
        max_depth=3.0,
        colorscale="Jet",
        equal_axis_scale=False,
    )
    zoom_relayout = {
        "xaxis.range[0]": 0.75,
        "xaxis.range[1]": 1.25,
        "yaxis.range[0]": 2.0,
        "yaxis.range[1]": 0.5,
    }
    zoom, _ = sections_plotting.create_profile_heatmap_plotly(
        max_depth_auto=False,
        max_depth=3.0,
        colorscale="Jet",
        equal_axis_scale=False,
        viewport=zoom_relayout,
    )
    restyled, _ = sections_plotting.create_profile_heatmap_plotly(
        max_depth_auto=False,
        max_depth=3.0,
        color_range=[1.0, 100.0],
        colorscale="Viridis",
        equal_axis_scale=False,
        viewport=zoom_relayout,
    )
    reset, _ = sections_plotting.create_profile_heatmap_plotly(
        max_depth_auto=False,
        max_depth=3.0,
        colorscale="Jet",
        equal_axis_scale=False,
        viewport={"xaxis.autorange": True, "yaxis.autorange": True},
    )

    assert len(raster_calls) == 3
    assert raster_calls[1] == pytest.approx((0.75, 1.25, 0.5, 2.0))
    assert all(item is canonical_objects[0] for item in canonical_objects)
    assert np.asarray(zoom.data[0].x, dtype=float)[[0, -1]] == pytest.approx(
        [0.75, 1.25]
    )
    assert np.asarray(zoom.data[0].y, dtype=float)[[0, -1]] == pytest.approx(
        [0.5, 2.0]
    )
    assert full.layout.uirevision == zoom.layout.uirevision
    assert zoom.layout.uirevision == restyled.layout.uirevision
    assert np.asarray(reset.data[0].x, dtype=float)[[0, -1]] == pytest.approx(
        np.asarray(full.data[0].x, dtype=float)[[0, -1]]
    )


def test_unstructured_profile_legacy_fallback_is_explicit(monkeypatch, caplog):
    sentinel = object()
    monkeypatch.setattr(
        sections_plotting, "_USE_LEGACY_UNSTRUCTURED_PROFILE_FALLBACK", True
    )
    monkeypatch.setattr(
        sections_plotting,
        "_create_legacy_unstructured_profile_heatmap_plotly",
        lambda **_: (sentinel, "legacy"),
    )

    figure, status = sections_plotting._create_unstructured_profile_heatmap_plotly(
        station_dataset=MTDataset(stations=[]),
        sample_distance=None,
        max_depth_auto=False,
        max_depth=1.0,
        color_range=None,
        colorscale="Jet",
        active_profile=None,
        hide_air_cells=False,
        equal_axis_scale=False,
        viewport=None,
    )

    assert figure is sentinel
    assert status == "legacy"
    assert "explicit fallback flag enabled" in caplog.text


def test_manual_bent_profile_station_chainage_matches_canonical_display(monkeypatch):
    grid = pv.ImageData(dimensions=(4, 4, 4)).triangulate()
    grid.cell_data["resistivity"] = np.full(grid.n_cells, 20.0)
    stations = MTDataset(
        stations=[
            _make_station("A", east=0.5, north=1.5),
            _make_station("B", east=1.5, north=1.5),
            _make_station("C", east=1.5, north=2.5),
        ]
    )
    monkeypatch.setattr(sections_plotting, "cache_dataset", grid)
    monkeypatch.setattr(sections_plotting, "obs_data", stations)
    monkeypatch.setattr(sections_plotting, "model_data", None)
    monkeypatch.setattr(
        sections_plotting, "LABELS", {"rho": "rho", "distance": "distance"}
    )

    figure, _ = sections_plotting.create_profile_heatmap_plotly(
        max_depth_auto=False,
        max_depth=3.0,
        colorscale="Jet",
        equal_axis_scale=False,
        active_profile={
            "points": [[0.0, 1.5], [1.5, 1.5], [1.5, 3.0]],
            "corridor_width_km": 0.1,
        },
    )

    assert np.asarray(figure.data[1].x, dtype=float) == pytest.approx([0.0, 1.0, 2.0])


def test_rectilinear_profile_markers_follow_local_heatmap_surface(monkeypatch):
    grid = pv.RectilinearGrid(
        np.arange(4, dtype=float),
        np.arange(4, dtype=float),
        np.asarray([0.0, 1.0, 3.0, 7.0]),
    )
    resistivity = np.full((3, 3, 3), 10.0)
    resistivity[0, :, 1] = 1.0e12
    resistivity[:2, :, 2] = 1.0e12
    grid.cell_data["resistivity"] = resistivity.ravel()
    stations = MTDataset(
        stations=[
            _make_station("A", east=0.5, north=1.5),
            _make_station("B", east=1.5, north=1.5),
            _make_station("C", east=2.5, north=1.5),
        ]
    )
    monkeypatch.setattr(sections_plotting, "cache_dataset", grid)
    monkeypatch.setattr(sections_plotting, "obs_data", stations)
    monkeypatch.setattr(sections_plotting, "model_data", None)
    monkeypatch.setattr(
        sections_plotting,
        "LABELS",
        {"rho": "rho", "distance": "distance"},
    )

    figure, _ = sections_plotting.create_profile_heatmap_plotly(
        sample_distance=0.5,
        max_depth_auto=False,
        max_depth=7.0,
        colorscale="Jet",
        active_profile={
            "points": [[0.5, 1.5], [2.5, 1.5]],
            "corridor_width_km": 0.5,
        },
        equal_axis_scale=False,
    )

    assert np.asarray(figure.data[1].y, dtype=float) == pytest.approx(
        [0.0, 1.0, 3.0]
    )
    assert np.asarray(figure.data[0].y, dtype=float) == pytest.approx(
        [0.0, 1.0, 3.0, 7.0]
    )
    station_x = np.asarray(figure.data[1].x, dtype=float)
    x_axis_range = np.asarray(figure.layout.xaxis.range, dtype=float)
    assert x_axis_range[0] <= np.min(station_x)
    assert x_axis_range[1] >= np.max(station_x)
    # Default: colorbar and legend right of the plot.
    assert figure.data[0].colorbar.orientation == "v"
    # Pixels (the browser sets the real length); first draw: 60 % of 500 px.
    assert figure.data[0].colorbar.lenmode == "pixels"
    assert figure.data[0].colorbar.len == 300
    assert figure.layout.font.size == sections_plotting.SLICE_FONT_SIZE_DEFAULT
    # Frame sides end at the ground, no full-height y axis lines.
    assert figure.layout.yaxis.showline is False
    sides = [shape for shape in figure.layout.shapes if shape.xref == "x domain"]
    assert sorted(shape.x0 for shape in sides) == [0.0, 1.0]
    assert all(shape.y0 == pytest.approx(7.0) for shape in sides)
    assert all(shape.y1 == pytest.approx(0.0) for shape in sides)
    assert figure.layout.meta["sliceFit"] == {
        "plotHeight": None,
        "stretch": None,
        "colorbarLength": 60,
    }

    exaggerated, _ = sections_plotting.create_profile_heatmap_plotly(
        sample_distance=0.5,
        max_depth_auto=False,
        max_depth=7.0,
        colorscale="Jet",
        equal_axis_scale=True,
        vertical_exaggeration=5,
        section_height=400,
        legend_layout="horizontal",
        colorbar_length=80,
    )

    # V:H = 5: one km along the profile spans 1/5 of a km in depth.
    assert exaggerated.layout.xaxis.scaleanchor == "y"
    assert exaggerated.layout.xaxis.scaleratio == pytest.approx(0.2)
    assert exaggerated.data[0].colorbar.orientation == "h"
    assert exaggerated.data[0].colorbar.len == 400
    assert exaggerated.layout.meta["sliceFit"] == {
        "plotHeight": 400,
        "stretch": 5.0,
        "colorbarLength": 80,
    }


def test_profile_heatmap_rejects_femtic_results_without_observe(monkeypatch):
    grid = pv.ImageData(dimensions=(2, 2, 2)).cast_to_unstructured_grid()
    model_data = MTDataset(
        stations=[_make_station("FEM1", east=0.0, north=0.0)],
        metadata={"source_format": "FEMTIC_result_csv"},
    )
    monkeypatch.setattr(sections_plotting, "cache_dataset", grid)
    monkeypatch.setattr(sections_plotting, "obs_data", None)
    monkeypatch.setattr(sections_plotting, "model_data", model_data)

    figure, status = sections_plotting.create_profile_heatmap_plotly()

    assert figure is None
    assert "observe.dat" in status


def test_rectilinear_perpendicular_average_keeps_left_right_semantics():
    result = find_n_perpendicular_cells(
        point_coords=np.asarray([1.5, 1.5]),
        perp_direction=np.asarray([0.0, 1.0]),
        x_coords=np.asarray([0.0, 1.0, 2.0, 3.0]),
        y_coords=np.asarray([0.0, 1.0, 2.0, 3.0]),
        resistivity_slice=np.asarray(
            [
                [10.0, 10.0, 10.0],
                [100.0, 100.0, 100.0],
                [30.0, 30.0, 30.0],
            ]
        ),
    )

    assert result["method"] == "1_left_1_right"
    assert result["avg_value"] == pytest.approx(20.0)


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ({"central": 100.0}, 2.0),
        ({"left": 10.0, "right": 1000.0}, 2.0),
        ({"left": 10.0}, 1.0),
        ({"right": 1000.0}, 3.0),
        ({}, None),
    ],
)
def test_profile_log10_finalization(values, expected):
    result = sections_plotting._finalize_profile_log10(**values)
    if expected is None:
        assert np.isnan(result)
    else:
        assert result == pytest.approx(expected)


def test_profile_cell_selection_uses_deterministic_central_tie_break():
    geometry = {
        "central": [
            {"cell_id": 2, "projection": 0.0, "center_distance": 1.0},
            {"cell_id": 1, "projection": 0.0, "center_distance": 1.0},
            {"cell_id": 0, "projection": 0.01, "center_distance": 0.1},
        ],
        "left": [],
        "right": [],
        "central_tolerance": 0.1,
    }
    result = sections_plotting._select_profile_cell_values(
        geometry,
        np.asarray([10.0, 100.0, 1000.0]),
        np.asarray([True, True, True]),
        np.asarray([False, False, False]),
    )

    assert result["central"] == 1
    assert result["log10_rho"] == pytest.approx(2.0)


def test_profile_cell_selection_skips_invalid_and_stops_at_air():
    geometry = {
        "central": [],
        "left": [
            {"cell_id": 0, "projection": -1.0, "center_distance": 1.0},
            {"cell_id": 1, "projection": -2.0, "center_distance": 2.0},
        ],
        "right": [
            {"cell_id": 2, "projection": 1.0, "center_distance": 1.0},
            {"cell_id": 3, "projection": 2.0, "center_distance": 2.0},
        ],
        "central_tolerance": 1e-9,
    }
    result = sections_plotting._select_profile_cell_values(
        geometry,
        np.asarray([np.nan, 10.0, 1e12, 1000.0]),
        np.asarray([False, True, False, True]),
        np.asarray([False, False, True, False]),
    )

    assert result["left"] == 1
    assert result["right"] is None
    assert result["log10_rho"] == pytest.approx(1.0)

    visible_air = sections_plotting._select_profile_cell_values(
        geometry,
        np.asarray([np.nan, 10.0, 1e12, 1000.0]),
        np.asarray([False, True, False, True]),
        np.asarray([False, False, True, False]),
        hide_air_cells=False,
    )
    assert visible_air["left"] == 1
    assert visible_air["right"] == 2
    assert visible_air["log10_rho"] == pytest.approx(6.5)


def test_profile_normals_use_unit_segment_bisector_and_incoming_uturn():
    short_next = np.asarray([[0.0, 0.0], [4.0, 0.0], [4.0, 1.0]])
    long_next = np.asarray([[0.0, 0.0], [4.0, 0.0], [4.0, 20.0]])
    short_normals = sections_plotting._local_perpendicular_directions(
        short_next, np.asarray([1.0, 0.0])
    )
    long_normals = sections_plotting._local_perpendicular_directions(
        long_next, np.asarray([1.0, 0.0])
    )

    assert short_normals[0] == pytest.approx([0.0, 1.0])
    assert short_normals[1] == pytest.approx([-2**-0.5, 2**-0.5])
    assert long_normals[1] == pytest.approx(short_normals[1])

    uturn = sections_plotting._local_perpendicular_directions(
        np.asarray([[0.0, 0.0], [1.0, 0.0], [0.0, 1e-12]]),
        np.asarray([1.0, 0.0]),
    )
    assert uturn[1] == pytest.approx([0.0, 1.0])


def test_rectilinear_profile_columns_are_exact_nonuniform_intervals():
    columns = sections_plotting._rectilinear_profile_columns(
        np.asarray([[0.5, 0.5], [3.5, 0.5]]),
        np.asarray([0.0, 1.0, 3.0, 4.0]),
        np.asarray([0.0, 2.0]),
    )

    assert [(item["x_idx"], item["y_idx"]) for item in columns] == [
        (0, 0),
        (1, 0),
        (2, 0),
    ]
    assert [item["distance_end"] - item["distance_start"] for item in columns] == pytest.approx(
        [0.5, 2.0, 0.5]
    )


def test_rectilinear_profile_columns_do_not_merge_reentry_to_same_cell():
    columns = sections_plotting._rectilinear_profile_columns(
        np.asarray([[0.25, 0.25], [0.75, 0.25], [0.25, 0.25]]),
        np.asarray([0.0, 1.0]),
        np.asarray([0.0, 1.0]),
    )

    assert len(columns) == 2
    assert [(item["x_idx"], item["y_idx"]) for item in columns] == [(0, 0), (0, 0)]
    assert columns[0]["distance_end"] == pytest.approx(columns[1]["distance_start"])


def test_rectilinear_side_traversal_handles_center_offcenter_invalid_and_air():
    x_coords = np.asarray([0.0, 1.0])
    y_coords = np.asarray([0.0, 1.0, 2.0, 3.0])
    normal = np.asarray([0.0, 1.0])
    central_geometry = sections_plotting._rectilinear_ray_geometry(
        np.asarray([0.5, 1.5]), normal, x_coords, y_coords
    )
    central = sections_plotting._select_profile_cell_values(
        central_geometry,
        np.asarray([10.0, 100.0, 30.0]),
        np.asarray([True, True, True]),
        np.asarray([False, False, False]),
    )
    assert central["central"] == 1
    assert central["log10_rho"] == pytest.approx(2.0)

    offcenter_geometry = sections_plotting._rectilinear_ray_geometry(
        np.asarray([0.5, 1.4]), normal, x_coords, y_coords
    )
    offcenter = sections_plotting._select_profile_cell_values(
        offcenter_geometry,
        np.asarray([10.0, 100.0, 30.0]),
        np.asarray([True, True, True]),
        np.asarray([False, False, False]),
    )
    assert (offcenter["left"], offcenter["right"]) == (0, 1)
    assert offcenter["log10_rho"] == pytest.approx(1.5)

    invalid = sections_plotting._select_profile_cell_values(
        offcenter_geometry,
        np.asarray([10.0, np.nan, 1000.0]),
        np.asarray([True, False, True]),
        np.asarray([False, False, False]),
    )
    assert (invalid["left"], invalid["right"]) == (0, 2)
    assert invalid["log10_rho"] == pytest.approx(2.0)

    air = sections_plotting._select_profile_cell_values(
        offcenter_geometry,
        np.asarray([10.0, 1e12, 1000.0]),
        np.asarray([True, False, True]),
        np.asarray([False, True, False]),
    )
    assert air["left"] is None and air["right"] is None
    assert np.isnan(air["log10_rho"])


def test_rectilinear_corner_crossing_ignores_touch_only_side_cells():
    geometry = sections_plotting._rectilinear_ray_geometry(
        np.asarray([1.0, 1.0]),
        np.asarray([1.0, 1.0]),
        np.asarray([0.0, 1.0, 2.0]),
        np.asarray([0.0, 1.0, 2.0]),
    )

    assert [item["cell_id"] for item in geometry["left"]] == [0]
    assert [item["cell_id"] for item in geometry["right"]] == [3]


def _make_tetra_pair(*, left_apex_y: float = -1.0) -> pv.UnstructuredGrid:
    points = np.asarray(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0],
            [0.0, left_apex_y, 0.0],
            [0.0, 1.0, 0.0],
        ]
    )
    cells = np.asarray([4, 0, 2, 1, 3, 4, 0, 1, 2, 4])
    return pv.UnstructuredGrid(
        cells,
        np.full(2, pv.CellType.TETRA, dtype=np.uint8),
        points,
    )


def test_tetra_walk_central_containing_side_opposite_continuation_and_small_cell():
    for left_apex_y in (-1.0, -0.05):
        grid = _make_tetra_pair(left_apex_y=left_apex_y)
        grid.cell_data["resistivity"] = np.asarray([10.0, 100.0])
        cache = sections_plotting._get_unstructured_sampling_cache(grid)

        center = np.asarray(cache["centers"][1])
        central = sections_plotting._sample_unstructured_profile_point(
            cache, center, np.asarray([0.0, 1.0])
        )
        assert central["central"] == 1
        assert central["log10_rho"] == pytest.approx(2.0)

        point = np.asarray([0.2, 0.02 if left_apex_y == -0.05 else 0.1, 0.2])
        offcenter = sections_plotting._sample_unstructured_profile_point(
            cache, point, np.asarray([0.0, 1.0])
        )
        assert (offcenter["left"], offcenter["right"]) == (0, 1)
        assert offcenter["log10_rho"] == pytest.approx(1.5)
        assert offcenter["containing_noncentral"] is True


def test_tetra_walk_shared_face_is_deterministic_and_air_is_terminal():
    grid = _make_tetra_pair()
    grid.cell_data["resistivity"] = np.asarray([10.0, 100.0])
    cache = sections_plotting._get_unstructured_sampling_cache(grid)
    point = np.asarray([0.2, 0.0, 0.2])
    first = sections_plotting._sample_unstructured_profile_point(
        cache, point, np.asarray([1.0, 0.0])
    )
    second = sections_plotting._sample_unstructured_profile_point(
        cache, point, np.asarray([1.0, 0.0])
    )
    assert first == second
    assert np.isfinite(first["log10_rho"])

    grid.cell_data["resistivity"] = np.asarray([10.0, 1e12])
    cache = sections_plotting._get_unstructured_sampling_cache(grid)
    air = sections_plotting._sample_unstructured_profile_point(
        cache, np.asarray([0.2, 0.1, 0.2]), np.asarray([0.0, 1.0])
    )
    assert air["left"] is None and air["right"] is None
    assert np.isnan(air["log10_rho"])


def _make_hexa_strip(*, deformed: bool = False) -> pv.UnstructuredGrid:
    points = []
    point_ids = {}
    for z_index, z_value in enumerate((0.0, 1.0)):
        for y_index, y_value in enumerate((0.0, 1.0, 2.0, 3.0)):
            for x_index, x_value in enumerate((0.0, 1.0)):
                point_ids[(x_index, y_index, z_index)] = len(points)
                shift = 0.15 * y_value if deformed and z_index else 0.0
                relief = 0.12 * x_value * y_value if deformed and z_index else 0.0
                points.append((x_value + shift, y_value, z_value + relief))
    cells = []
    for y_index in range(3):
        cells.extend(
            [
                8,
                point_ids[(0, y_index, 0)],
                point_ids[(1, y_index, 0)],
                point_ids[(1, y_index + 1, 0)],
                point_ids[(0, y_index + 1, 0)],
                point_ids[(0, y_index, 1)],
                point_ids[(1, y_index, 1)],
                point_ids[(1, y_index + 1, 1)],
                point_ids[(0, y_index + 1, 1)],
            ]
        )
    return pv.UnstructuredGrid(
        np.asarray(cells),
        np.full(3, pv.CellType.HEXAHEDRON, dtype=np.uint8),
        np.asarray(points),
    )


def test_dhexa_walk_handles_central_offcenter_invalid_air_and_deformation():
    for deformed in (False, True):
        grid = _make_hexa_strip(deformed=deformed)
        grid.cell_data["resistivity"] = np.asarray([10.0, 100.0, 30.0])
        cache = sections_plotting._get_unstructured_sampling_cache(grid)
        central = sections_plotting._sample_unstructured_profile_point(
            cache, np.asarray([0.65 if deformed else 0.5, 1.5, 0.5]), np.asarray([0.0, 1.0])
        )
        assert central["central"] == 1
        assert central["log10_rho"] == pytest.approx(2.0)

        offcenter = sections_plotting._sample_unstructured_profile_point(
            cache, np.asarray([0.65 if deformed else 0.5, 1.4, 0.5]), np.asarray([0.0, 1.0])
        )
        assert (offcenter["left"], offcenter["right"]) == (0, 1)
        assert offcenter["log10_rho"] == pytest.approx(1.5)

        grid.cell_data["resistivity"] = np.asarray([10.0, np.nan, 1000.0])
        cache = sections_plotting._get_unstructured_sampling_cache(grid)
        invalid = sections_plotting._sample_unstructured_profile_point(
            cache, np.asarray([0.65 if deformed else 0.5, 1.4, 0.5]), np.asarray([0.0, 1.0])
        )
        assert (invalid["left"], invalid["right"]) == (0, 2)

        grid.cell_data["resistivity"] = np.asarray([10.0, 1e12, 1000.0])
        cache = sections_plotting._get_unstructured_sampling_cache(grid)
        air = sections_plotting._sample_unstructured_profile_point(
            cache, np.asarray([0.65 if deformed else 0.5, 1.4, 0.5]), np.asarray([0.0, 1.0])
        )
        assert air["left"] is None and air["right"] is None
        assert np.isnan(air["log10_rho"])


def test_unstructured_shared_face_perturbation_is_deterministic():
    grid = _make_hexa_strip()
    grid.cell_data["resistivity"] = np.asarray([10.0, 100.0, 30.0])
    cache = sections_plotting._get_unstructured_sampling_cache(grid)

    first = sections_plotting._sample_unstructured_profile_point(
        cache, np.asarray([0.5, 1.0, 0.5]), np.asarray([1.0, 0.0])
    )
    second = sections_plotting._sample_unstructured_profile_point(
        cache, np.asarray([0.5, 1.0, 0.5]), np.asarray([1.0, 0.0])
    )

    assert first == second
    assert np.isfinite(first["log10_rho"])


def test_tetra_walk_keeps_nearby_small_cells_and_air_barrier():
    grid = pv.ImageData(dimensions=(2, 4, 2)).triangulate()
    centers = np.asarray(grid.cell_centers().points)
    grid.cell_data["resistivity"] = np.where(
        centers[:, 1] < 1.0,
        10.0,
        np.where(centers[:, 1] > 2.0, 1000.0, 100.0),
    )
    cache = sections_plotting._get_unstructured_sampling_cache(grid)
    sample = sections_plotting._sample_unstructured_profile_point(
        cache, np.asarray([0.5, 1.4, 0.5]), np.asarray([0.0, 1.0])
    )

    assert np.isfinite(sample["log10_rho"])
    assert sample["visited_left"] <= 3
    assert sample["visited_right"] <= 3

    containing_id = int(cache["locator"].FindCell(np.asarray([0.5, 1.4, 0.5])))
    grid.cell_data["resistivity"][containing_id] = 1e12
    cache = sections_plotting._get_unstructured_sampling_cache(grid)
    air = sections_plotting._sample_unstructured_profile_point(
        cache, np.asarray([0.5, 1.4, 0.5]), np.asarray([0.0, 1.0])
    )
    assert np.isnan(air["log10_rho"])


def _make_station_with_impedance_periods(
    name: str,
    east: float,
    north: float,
    periods: list[float],
    *,
    include_additional: bool = False,
    include_tipper: bool = False,
) -> StationData:
    station = _make_station(name, east, north)
    for period in periods:
        component_zxx = ComponentData(
            period=period,
            component=Component.ZXX,
            real=1.0,
            imag=0.5,
            error=0.1,
        )
        component_xy = ComponentData(
            period=period,
            component=Component.ZXY,
            real=1.0,
            imag=1.0,
            error=0.1,
        )
        component_yx = ComponentData(
            period=period,
            component=Component.ZYX,
            real=1.0,
            imag=-1.0,
            error=0.1,
        )
        component_zyy = ComponentData(
            period=period,
            component=Component.ZYY,
            real=1.0,
            imag=-0.5,
            error=0.1,
        )
        component_tx = ComponentData(
            period=period,
            component=Component.TX,
            real=0.1,
            imag=0.2,
            error=0.05,
        )
        component_ty = ComponentData(
            period=period,
            component=Component.TY,
            real=-0.1,
            imag=0.2,
            error=0.05,
        )
        station.frequencies.append(
            FrequencyData(
                period=period,
                zxx=component_zxx if include_additional else None,
                zxy=component_xy,
                zyx=component_yx,
                zyy=component_zyy if include_additional else None,
                tx=component_tx if include_tipper else None,
                ty=component_ty if include_tipper else None,
            )
        )
    return station


def test_profile_depth_axis_converts_femtic_negative_z_to_depth_down():
    depth_edges, z_cell_indices = _profile_depth_axis_from_z_coords(
        np.array([-118.0, -10.0, 0.0], dtype=float)
    )

    assert z_cell_indices.tolist() == [1, 0]
    assert depth_edges == pytest.approx([0.0, 10.0, 118.0])


def test_profile_depth_axis_trims_femtic_air_above_zero_surface():
    depth_edges, z_cell_indices = _profile_depth_axis_from_z_coords(
        np.array([-114.0, -10.0, 0.0, 2.0, 8.0], dtype=float)
    )

    assert z_cell_indices.tolist() == [2, 3]
    assert depth_edges == pytest.approx([0.0, 2.0, 8.0])


def test_profile_depth_axis_keeps_positive_depth_order():
    depth_edges, z_cell_indices = _profile_depth_axis_from_z_coords(
        np.array([0.0, 10.0, 118.0], dtype=float)
    )

    assert z_cell_indices.tolist() == [0, 1]
    assert depth_edges == pytest.approx([0.0, 10.0, 118.0])


def test_ordered_profile_stations_follow_profile_direction_not_dataset_x_sort():
    dataset = MTDataset(
        stations=[
            _make_station("B", east=0.1, north=2.0),
            _make_station("A", east=0.2, north=0.0),
            _make_station("C", east=0.0, north=1.0),
        ]
    )

    ordered_stations, ordered_coords, ordered_distances, profile_axis = (
        _ordered_profile_stations(dataset)
    )

    assert [station.name for station in ordered_stations] == ["A", "C", "B"]
    assert ordered_coords.shape == (3, 2)
    assert np.all(np.diff(ordered_distances) > 0.0)
    assert abs(float(profile_axis[1])) >= abs(float(profile_axis[0]))


def test_aligned_profile_station_lists_match_obs_by_station_name_after_ordering():
    model_dataset = MTDataset(
        stations=[
            _make_station("B", east=0.1, north=2.0),
            _make_station("A", east=0.2, north=0.0),
            _make_station("C", east=0.0, north=1.0),
        ]
    )
    obs_dataset = MTDataset(
        stations=[
            _make_station("C", east=0.0, north=1.0),
            _make_station("B", east=0.1, north=2.0),
            _make_station("A", east=0.2, north=0.0),
        ]
    )

    model_stations, obs_stations, coords, profile_axis, match_result = _aligned_profile_station_lists(
        model_dataset, obs_dataset
    )

    assert [station.name for station in model_stations] == ["A", "C", "B"]
    assert [station.name for station in obs_stations] == ["A", "C", "B"]
    assert coords.shape == (3, 2)
    assert abs(float(profile_axis[1])) >= abs(float(profile_axis[0]))
    assert match_result is not None
    assert not match_result.has_errors


def test_profile_axis_range_handles_single_station_profile():
    axis_range = _profile_axis_range(np.array([12.0], dtype=float), fallback_step=4.0)
    assert axis_range == [10.0, 14.0]


def test_ordered_stations_along_polyline_uses_chainage_and_corridor():
    dataset = MTDataset(
        stations=[
            _make_station("A", east=0.0, north=0.0),
            _make_station("B", east=1.0, north=0.1),
            _make_station("C", east=1.0, north=1.0),
            _make_station("D", east=2.0, north=1.0),
            _make_station("OUT", east=2.0, north=2.0),
        ]
    )

    profile_points = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [2.0, 1.0]], dtype=float)
    ordered_stations, ordered_coords, chainages, offsets = _ordered_stations_along_polyline(
        dataset,
        profile_points,
        corridor_width_km=0.4,
    )

    assert [station.name for station in ordered_stations] == ["A", "B", "C", "D"]
    assert ordered_coords.shape == (4, 2)
    assert np.allclose(chainages, [0.0, 1.1, 2.0, 3.0])
    assert np.allclose(offsets, [0.0, 0.0, 0.0, 0.0], atol=0.1000001)


def test_resolve_aligned_profile_context_uses_manual_polyline_distances():
    model_dataset = MTDataset(
        stations=[
            _make_station("A", east=0.0, north=0.0),
            _make_station("B", east=1.0, north=1.0),
            _make_station("C", east=2.0, north=0.0),
            _make_station("D", east=10.0, north=10.0),
        ]
    )
    obs_dataset = MTDataset(
        stations=[
            _make_station("C", east=2.0, north=0.0),
            _make_station("A", east=0.0, north=0.0),
            _make_station("B", east=1.0, north=1.0),
            _make_station("D", east=10.0, north=10.0),
        ]
    )
    active_profile = {
        "points": [
            {"name": "A", "x": 0.0, "y": 0.0},
            {"name": "B", "x": 1.0, "y": 1.0},
            {"name": "C", "x": 2.0, "y": 0.0},
        ],
        "corridor_width_km": 1.0,
    }

    model_stations, obs_stations, coords, distances, axis, is_manual, match_result = (
        _resolve_aligned_profile_context(model_dataset, obs_dataset, active_profile)
    )

    assert is_manual is True
    assert [station.name for station in model_stations] == ["A", "B", "C"]
    assert [station.name for station in obs_stations] == ["A", "B", "C"]
    assert coords.shape == (3, 2)
    assert np.allclose(distances, [0.0, np.sqrt(2.0), 2.0 * np.sqrt(2.0)])
    assert abs(float(axis[0])) > 0.0
    assert match_result is not None
    assert not match_result.has_errors


def test_trim_manual_profile_samples_to_station_span_removes_profile_tails():
    distances = np.arange(0.0, 10.5, 0.5, dtype=float)
    points = np.column_stack([distances, np.zeros_like(distances)])
    station_distances = np.array([2.0, 5.0, 8.0], dtype=float)

    trimmed_points, trimmed_distances = _trim_manual_profile_samples_to_station_span(
        points,
        distances,
        station_distances,
        sample_distance=0.5,
        is_manual_profile=True,
    )

    assert trimmed_points.shape[0] == trimmed_distances.size
    assert trimmed_distances[0] >= 1.75
    assert trimmed_distances[-1] <= 8.25
    assert 2.0 in trimmed_distances
    assert 8.0 in trimmed_distances


def test_plotly_heatmap_edges_from_centers_matches_render_extent():
    centers = np.array([0.25, 0.75, 1.75], dtype=float)

    edges = _plotly_heatmap_edges_from_centers(centers, fallback_step=0.5)

    assert np.allclose(edges, [0.0, 0.5, 1.25, 2.25])


def test_multiple_pseudo_sections_aligns_stations_with_missing_periods():
    configure_runtime(
        labels={
            "north": "N",
            "south": "S",
            "west": "W",
            "east": "E",
            "points": "points",
            "distance": "Distance, km",
            "period": "Period, s",
            "col_titles": ["Observed", "Model", "Residual"],
            "rho_app": "rho",
        },
        jet_colormap="Viridis",
        rdbl_colormap="RdBu",
    )
    model_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods("A", 0.0, 0.0, [1.0, 10.0]),
            _make_station_with_impedance_periods("B", 1.0, 0.0, [1.0]),
        ]
    )
    obs_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods("A", 0.0, 0.0, [1.0, 10.0]),
            _make_station_with_impedance_periods("B", 1.0, 0.0, [1.0]),
        ]
    )

    fig, status_msg = create_multiple_pseudo_sections_plotly(
        model_dataset,
        obs_dataset,
        [
            "rhoxy_o",
            "rhoxy_m",
            "rhoxy_diff",
            "rhoyx_o",
            "rhoyx_m",
            "rhoyx_diff",
            "phxy_o",
            "phxy_m",
            "phxy_diff",
            "phyx_o",
            "phyx_m",
            "phyx_diff",
        ],
        {},
    )

    assert fig is not None, status_msg
    first_heatmap = next(trace for trace in fig.data if trace.type == "heatmap")
    z_values = np.asarray(first_heatmap.z, dtype=float)
    assert z_values.shape == (2, 2)
    assert np.isnan(z_values[1, 1])
    assert "После согласования периодов/компонент часть ячеек пустая" not in status_msg


def test_multiple_pseudo_sections_keeps_observed_station_geometry_when_model_sparse():
    configure_runtime(
        labels={
            "north": "N",
            "south": "S",
            "west": "W",
            "east": "E",
            "points": "points",
            "distance": "Distance, km",
            "period": "Period, s",
            "col_titles": ["Observed", "Model", "Residual"],
            "rho_app": "rho",
        },
        jet_colormap="Viridis",
        rdbl_colormap="RdBu",
    )
    model_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods("A", 0.0, 0.0, [1.0]),
            _make_station_with_impedance_periods("C", 2.0, 0.0, [1.0]),
        ]
    )
    obs_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods("A", 0.0, 0.0, [1.0]),
            _make_station_with_impedance_periods("B", 1.0, 0.0, [1.0]),
            _make_station_with_impedance_periods("C", 2.0, 0.0, [1.0]),
        ]
    )

    fig, status_msg = create_multiple_pseudo_sections_plotly(
        model_dataset,
        obs_dataset,
        [
            "rhoxy_o",
            "rhoxy_m",
            "rhoxy_diff",
            "rhoyx_o",
            "rhoyx_m",
            "rhoyx_diff",
            "phxy_o",
            "phxy_m",
            "phxy_diff",
            "phyx_o",
            "phyx_m",
            "phyx_diff",
        ],
        {},
    )

    assert fig is not None, status_msg
    heatmaps = [trace for trace in fig.data if trace.type == "heatmap"]
    assert len(heatmaps[0].x) == 3
    model_heatmap = heatmaps[1]
    model_values = np.asarray(model_heatmap.z, dtype=float)
    assert model_values.shape == (1, 3)
    assert np.isnan(model_values[0, 1])


def test_inversion_rms_map_keeps_observed_station_geometry_when_model_sparse():
    configure_runtime(
        labels={
            "period": "Period, s",
            "site": "Site",
        }
    )
    model_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods("A", 0.0, 0.0, [1.0], include_additional=True, include_tipper=True),
            _make_station_with_impedance_periods("C", 2.0, 0.0, [1.0], include_additional=True, include_tipper=True),
        ]
    )
    obs_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods("A", 0.0, 0.0, [1.0], include_additional=True, include_tipper=True),
            _make_station_with_impedance_periods("B", 1.0, 0.0, [1.0], include_additional=True, include_tipper=True),
            _make_station_with_impedance_periods("C", 2.0, 0.0, [1.0], include_additional=True, include_tipper=True),
        ]
    )

    fig = create_inversion_rms_plotly(
        obs_dataset,
        model_dataset,
        selected_panels=["map"],
        show_station_labels=False,
    )
    charts = create_inversion_rms_plotly(obs_dataset, model_dataset, selected_panels=["station"])

    assert fig is not None
    assert "Stations" not in {getattr(trace, "name", None) for trace in fig.data}
    zxy_trace = next(trace for trace in fig.data if trace.name == "nRMS Zxy")
    assert list(zxy_trace.text) == ["A", "C"]
    assert len(zxy_trace.x) == 2
    station_summary_trace = next(trace for trace in charts.data if trace.type == "bar")
    assert list(station_summary_trace.x) == ["A", "B", "C"]
    assert np.isnan(np.asarray(station_summary_trace.y, dtype=float)[1])


def test_observed_curves_selected_grid_uses_selected_pagination_and_error_bars():
    configure_runtime(
        labels={
            "period": "Period, s",
            "site": "Site",
            "rho_app": "rho",
        }
    )
    obs_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods("A", 0.0, 0.0, [1.0, 10.0]),
            _make_station_with_impedance_periods("B", 1.0, 0.0, [1.0]),
            _make_station_with_impedance_periods("C", 2.0, 0.0, [100.0]),
        ]
    )

    fig = create_obs_curves_sections_plotly(
        obs_dataset,
        n_columns=2,
        view_mode="compare",
        selected_stations=["0", "1", "2"],
        stations_per_page=2,
        page=1,
        show_modelled=False,
        show_confidence_intervals=True,
        common_period_range=True,
    )

    assert fig is not None
    annotation_texts = [annotation.text for annotation in fig.layout.annotations]
    assert "A" in annotation_texts
    assert "B" in annotation_texts
    assert "C" not in annotation_texts
    assert fig.layout.xaxis.range[0] < 0.0
    assert fig.layout.xaxis.range[1] > 2.0
    assert fig.layout.xaxis.title.text in (None, "")
    assert fig.layout.xaxis3.title.text == "Period, s"
    assert any(getattr(trace.error_y, "visible", False) for trace in fig.data)


@pytest.mark.parametrize("font_size", [8, 14, 32])
def test_observed_curves_station_panels_close_stations_apart(font_size):
    # rho + phase panels of a station sit close, period labels only under the
    # lower one; between stations the labels and next caption fit.
    configure_runtime(labels={"period": "Period, s", "site": "Site", "rho_app": "rho"})
    obs_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods(name, float(i), 0.0, [1.0, 10.0])
            for i, name in enumerate("ABCD")
        ]
    )
    fig = create_obs_curves_sections_plotly(
        obs_dataset, n_columns=2, view_mode="grid", subplot_height=120, font_size=font_size,
        show_modelled=False,
    )

    layout = fig.layout
    plot_px = layout.height - layout.margin.t - layout.margin.b
    # Rows: A/B rho (y, y2), A/B phase (y3, y4), spacer, C/D rho (y5, y6).
    within_px = (layout.yaxis.domain[0] - layout.yaxis3.domain[1]) * plot_px
    between_px = (layout.yaxis3.domain[0] - layout.yaxis5.domain[1]) * plot_px
    tick_px = font_size - 2  # power format
    assert within_px >= 5 + 4  # outside tick marks of the upper panel
    assert between_px >= 5 + 1.5 * tick_px + 1.2 * font_size + 6
    assert within_px < between_px / 2
    assert layout.xaxis.showticklabels is False
    assert layout.xaxis3.showticklabels is True


@pytest.mark.parametrize("frame_width", [0.0, 1.0, 2.5])
def test_observed_curves_frame_width_and_zero_line(frame_width):
    configure_runtime(labels={"period": "Period, s", "site": "Site", "rho_app": "rho"})
    obs_dataset = MTDataset(stations=[_make_station_with_impedance_periods("A", 0.0, 0.0, [1.0, 10.0])])
    fig = create_obs_curves_sections_plotly(
        obs_dataset, view_mode="compare", selected_stations=["0"], show_modelled=False,
        frame_width=frame_width,
    )

    rho_axis, phase_axis = fig.layout.yaxis, fig.layout.yaxis2
    for axis in (fig.layout.xaxis, rho_axis, fig.layout.xaxis2, phase_axis):
        assert axis.showline is (frame_width > 0)
        if frame_width > 0:
            assert axis.mirror is True and axis.linewidth == frame_width
    # y = 0 is a dotted grid line like the others: no zeroline, linear ticks start at 0.
    for axis in (rho_axis, phase_axis):
        assert axis.zeroline is False
    assert phase_axis.showgrid is True and phase_axis.griddash == "dot"
    assert phase_axis.tick0 in (None, 0)


def _panel_keys(groups):
    return [(group["scale_key"], [spec.component for spec in group["traces"]]) for group in groups]


def test_observed_panel_groups_default_is_offdiagonal_rho_phase_and_arrows():
    groups = observed_panel_groups()

    assert [group["scale_key"] for group in groups] == ["rho", "phase", "arrow", "arrow"]
    assert [group.get("arrow_part") for group in groups[2:]] == ["real", "imag"]
    assert [spec.component for spec in groups[0]["traces"]] == [Component.ZXY, Component.ZYX]


def test_observed_panel_groups_z_panel_layouts():
    full = {"z_components": ["yy", "xy", "xx", "yx"], "induction_arrows": False}

    common = observed_panel_groups({**full, "z_panels": "common"})
    assert _panel_keys(common) == [
        ("rho", [Component.ZXY, Component.ZYX, Component.ZXX, Component.ZYY]),
        ("phase", [Component.ZXY, Component.ZYX, Component.ZXX, Component.ZYY]),
    ]
    # Diagonal phases are not folded into 0-90°.
    assert [spec.value_kind for spec in common[1]["traces"]] == ["phase", "phase", "phase_signed", "phase_signed"]

    diag = observed_panel_groups({**full, "z_panels": "diag", "z_quantity": "abs"})
    assert _panel_keys(diag) == [
        ("magnitude", [Component.ZXY, Component.ZYX]),
        ("phase", [Component.ZXY, Component.ZYX]),
        ("magnitude_diag", [Component.ZXX, Component.ZYY]),
        ("phase_diag", [Component.ZXX, Component.ZYY]),
    ]

    each = observed_panel_groups({**full, "z_panels": "each", "z_components": ["xy", "xx"]})
    assert _panel_keys(each) == [
        ("rho", [Component.ZXY]),
        ("phase", [Component.ZXY]),
        ("rho_diag", [Component.ZXX]),
        ("phase_diag", [Component.ZXX]),
    ]


def test_observed_panel_groups_re_im_on_one_panel_and_tipper_curves():
    groups = observed_panel_groups(
        {
            "z_components": ["xy"],
            "z_quantity": "reim",
            "induction_arrows": False,
            "tipper_curves": True,
            "w_one_panel": False,
            "reim_one_panel": True,
        }
    )

    assert [group["scale_key"] for group in groups] == ["z_reim", "w_reim", "w_reim"]
    z_specs = groups[0]["traces"]
    assert [(spec.value_kind, spec.marker) for spec in z_specs] == [("real", "circle"), ("imag", "circle-open")]
    assert z_specs[0].legend_label != z_specs[1].legend_label
    assert [spec.component for group in groups[1:] for spec in group["traces"]] == [
        Component.TX,
        Component.TX,
        Component.TY,
        Component.TY,
    ]

    only_real = observed_panel_groups(
        {"z_components": [], "induction_arrows": True, "tipper_curves": True, "w_parts": ["real"]}
    )
    assert [(group["scale_key"], group.get("arrow_part")) for group in only_real] == [
        ("arrow", "real"),
        ("w_reim", None),
    ]
    assert observed_panel_groups({"z_components": [], "induction_arrows": False}) == []


def test_observed_curves_full_tensor_legend_one_entry_per_component():
    configure_runtime(labels={"period": "Period, s", "site": "Site", "rho_app": "rho"})
    obs_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods("A", 0.0, 0.0, [1.0, 10.0], include_additional=True)
        ]
    )
    fig = create_obs_curves_sections_plotly(
        obs_dataset,
        view_mode="single",
        show_modelled=False,
        panel_selection={"z_components": ["xy", "yx", "xx", "yy"], "z_panels": "diag"},
    )

    assert fig is not None
    # No tipper in the data: the arrow panels are dropped, 4 Z panels stay.
    assert [annotation.text for annotation in fig.layout.annotations][:4] == [
        "ρ<sub>xy</sub> / ρ<sub>yx</sub>",
        "φ<sub>xy</sub> / φ<sub>yx</sub>",
        "ρ<sub>xx</sub> / ρ<sub>yy</sub>",
        "φ<sub>xx</sub> / φ<sub>yy</sub>",
    ]
    legend = [tuple(trace.meta["legend_label"]) for trace in fig.data if trace.showlegend]
    assert legend == [("", "Z", key, "", "obs") for key in ("xy", "yx", "xx", "yy")]
    zyy_phase = next(trace for trace in fig.data if trace.name == "φ<sup>набл.</sup><sub>yy</sub>")
    assert np.allclose(zyy_phase.y, np.degrees(np.arctan2(-0.5, 1.0)))


def test_multiple_pseudo_sections_matches_truncated_names_by_coordinates():
    configure_runtime(
        labels={
            "north": "N",
            "south": "S",
            "west": "W",
            "east": "E",
            "points": "points",
            "distance": "Distance, km",
            "period": "Period, s",
            "col_titles": ["Observed", "Model", "Residual"],
            "rho_app": "rho",
        },
        jet_colormap="Viridis",
        rdbl_colormap="RdBu",
    )
    model_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods("A", 0.0, 0.0, [1.0, 10.0]),
            _make_station_with_impedance_periods("B_TRUNCATED", 1.0, 0.0, [1.0, 10.0]),
        ]
    )
    obs_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods("A", 0.0, 0.0, [1.0, 10.0]),
            _make_station_with_impedance_periods("B_FULL_NAME", 1.0, 0.0, [1.0, 10.0]),
        ]
    )

    fig, status_msg = create_multiple_pseudo_sections_plotly(
        model_dataset,
        obs_dataset,
        [
            "rhoxy_o",
            "rhoxy_m",
            "rhoxy_diff",
            "rhoyx_o",
            "rhoyx_m",
            "rhoyx_diff",
            "phxy_o",
            "phxy_m",
            "phxy_diff",
            "phyx_o",
            "phyx_m",
            "phyx_diff",
        ],
        {},
    )

    assert fig is not None, status_msg
    assert "сопоставлена по координатам при разных именах" in status_msg
    first_heatmap = next(trace for trace in fig.data if trace.type == "heatmap")
    assert np.asarray(first_heatmap.z, dtype=float).shape == (2, 2)


def test_inversion_rms_plotly_resets_plotly_state_when_rms_limits_change():
    configure_runtime(
        labels={
            "period": "Period, s",
            "site": "Site",
        }
    )
    model_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods("A", 0.0, 0.0, [1.0, 10.0]),
            _make_station_with_impedance_periods("B", 1.0, 0.0, [1.0, 10.0]),
        ]
    )
    obs_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods("A", 0.0, 0.0, [1.0, 10.0]),
            _make_station_with_impedance_periods("B", 1.0, 0.0, [1.0, 10.0]),
        ]
    )

    initial_fig = create_inversion_rms_plotly(
        obs_dataset,
        model_dataset,
        rms_min=0,
        rms_max=5,
        selected_panels=["period", "station"],
    )
    updated_fig = create_inversion_rms_plotly(
        obs_dataset,
        model_dataset,
        rms_min=1,
        rms_max=3,
        selected_panels=["period", "station"],
    )
    updated_map = create_inversion_rms_plotly(
        obs_dataset,
        model_dataset,
        rms_min=1,
        rms_max=3,
        selected_panels=["map"],
    )

    assert initial_fig.layout.uirevision != updated_fig.layout.uirevision

    layout = updated_fig.to_dict()["layout"]
    nrms_yaxes = [
        axis
        for name, axis in layout.items()
        if name.startswith("yaxis") and axis.get("title", {}).get("text") == "nRMS"
    ]
    assert nrms_yaxes
    assert all(axis["range"] == [1, 3] for axis in nrms_yaxes)
    assert all(axis["autorange"] is False for axis in nrms_yaxes)

    map_marker = next(trace.marker for trace in updated_map.data if getattr(trace.marker, "showscale", False))
    assert map_marker.cauto is False
    assert map_marker.cmin == 1
    assert map_marker.cmax == 3


def test_inversion_rms_charts_stand_side_by_side_with_wider_station_panel():
    configure_runtime(
        labels={
            "period": "Period, s",
            "site": "Site",
        }
    )
    periods = [10 ** exponent for exponent in np.linspace(-4, 1, 24)]
    model_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods("A", 0.0, 0.0, periods),
            _make_station_with_impedance_periods("B", 1.0, 0.0, periods),
        ]
    )
    obs_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods("A", 0.0, 0.0, periods),
            _make_station_with_impedance_periods("B", 1.0, 0.0, periods),
        ]
    )

    fig = create_inversion_rms_plotly(
        obs_dataset,
        model_dataset,
        selected_panels=["period", "station"],
        period_aggregation="period",
        figure_height=520,
    )

    assert fig.layout.yaxis.domain == fig.layout.yaxis2.domain
    period_width = fig.layout.xaxis.domain[1] - fig.layout.xaxis.domain[0]
    station_width = fig.layout.xaxis2.domain[1] - fig.layout.xaxis2.domain[0]
    assert station_width / period_width == pytest.approx(2.0)
    assert fig.layout.height == 520
    legends = [annotation.text for annotation in fig.layout.annotations if "■" in annotation.text]
    assert legends[-1].endswith("</span> W")


def test_inversion_rms_map_and_charts_are_separate_figures():
    configure_runtime(labels={"period": "Period, s", "site": "Site"})
    dataset = MTDataset(stations=[_make_station_with_impedance_periods("A", 0.0, 0.0, [1.0])])

    with pytest.raises(ValueError):
        create_inversion_rms_plotly(dataset, dataset, selected_panels=["map", "period"])


def test_inversion_rms_every_period_matches_femtic_rounded_periods():
    configure_runtime(labels={"period": "Period, s", "site": "Site"})
    obs_periods = [1.0 / 0.158489405776, 1.0 / 0.251188643151, 1.0 / 0.398107170553]
    model_periods = [1.0 / 0.1584894, 1.0 / 0.2511886, 1.0 / 0.3981072]
    model_dataset = MTDataset(
        stations=[_make_station_with_impedance_periods("FEM1", 0.0, 0.0, model_periods)]
    )
    obs_dataset = MTDataset(
        stations=[_make_station_with_impedance_periods("FEM1", 0.0, 0.0, obs_periods)]
    )

    fig = create_inversion_rms_plotly(
        obs_dataset,
        model_dataset,
        selected_panels=["period"],
        period_aggregation="period",
    )

    zxy_trace = next(trace for trace in fig.data if trace.name == "nRMS Zxy")
    assert len(zxy_trace.x) == 3
    assert np.asarray(zxy_trace.y, dtype=float) == pytest.approx([0.0, 0.0, 0.0])


def test_inversion_rms_map_component_bubbles_use_selected_component_and_circle_settings():
    configure_runtime(labels={"period": "Period, s", "site": "Site"})
    model_dataset = MTDataset(
        stations=[_make_station_with_impedance_periods("A", 0.0, 0.0, [1.0])]
    )
    obs_dataset = MTDataset(
        stations=[_make_station_with_impedance_periods("A", 0.0, 0.0, [1.0])]
    )

    fig = create_inversion_rms_plotly(
        obs_dataset,
        model_dataset,
        selected_panels=["map"],
        map_render_mode="component_bubbles",
        map_component="Zyx",
        map_bubble_radius=14,
        map_bubble_opacity=0.55,
        map_bubble_line_width=1.3,
    )

    assert len(fig.data) == 1
    trace = fig.data[0]
    assert trace.name == "nRMS Zyx"
    assert trace.marker.symbol == "circle"
    assert trace.marker.size == 28
    # The opacity is in the palette, so the colour bar fades the same way.
    assert trace.marker.opacity is None
    assert all(color.startswith("rgba(") and color.endswith(",0.55)") for _position, color in trace.marker.colorscale)
    assert trace.marker.line.color == "black"
    assert trace.marker.line.width == 1.3
    assert trace.marker.showscale is True


def test_inversion_rms_map_period_mode_titles_axes_and_period():
    configure_runtime(labels={"period": "Period, s", "site": "Site"})
    model_dataset = MTDataset(
        stations=[_make_station_with_impedance_periods("A", 0.0, 0.0, [1.0, 10.0])]
    )
    obs_dataset = MTDataset(
        stations=[_make_station_with_impedance_periods("A", 0.0, 0.0, [1.0, 10.0])]
    )

    fig = create_inversion_rms_plotly(
        obs_dataset,
        model_dataset,
        selected_panels=["map"],
        map_period_mode="period",
        map_period=10.0,
        map_render_mode="component_bubbles",
    )

    assert fig.layout.xaxis.title.text == "Расстояние, км"
    assert fig.layout.yaxis.title.text == "Расстояние, км"
    assert fig.layout.title.text == "Период 10 с"


def test_inversion_rms_map_decade_mode_uses_selected_decade_only():
    configure_runtime(labels={"period": "Period, s", "site": "Site"})
    model_station = _make_station_with_impedance_periods("A", 0.0, 0.0, [1.0, 10.0])
    obs_station = _make_station_with_impedance_periods("A", 0.0, 0.0, [1.0, 10.0])
    model_station.frequencies[0].zxy.real = 2.0
    model_dataset = MTDataset(stations=[model_station])
    obs_dataset = MTDataset(stations=[obs_station])

    all_fig = create_inversion_rms_plotly(
        obs_dataset,
        model_dataset,
        selected_panels=["map"],
    )
    decade_fig = create_inversion_rms_plotly(
        obs_dataset,
        model_dataset,
        selected_panels=["map"],
        map_period_mode="decade",
        map_period=10.0,
    )

    all_zxy = next(trace for trace in all_fig.data if trace.name == "nRMS Zxy")
    decade_zxy = next(trace for trace in decade_fig.data if trace.name == "nRMS Zxy")
    assert np.asarray(all_zxy.marker.color, dtype=float)[0] > 0.0
    assert np.asarray(decade_zxy.marker.color, dtype=float)[0] == pytest.approx(0.0)


def test_inversion_rms_map_component_bubble_maps_create_one_circle_map_per_component():
    configure_runtime(labels={"period": "Period, s", "site": "Site"})
    model_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods(
                "A", 0.0, 0.0, [1.0], include_additional=True, include_tipper=True
            ),
            _make_station_with_impedance_periods(
                "B", 1.0, 0.0, [1.0], include_additional=True, include_tipper=True
            ),
        ]
    )
    obs_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods(
                "A", 0.0, 0.0, [1.0], include_additional=True, include_tipper=True
            ),
            _make_station_with_impedance_periods(
                "B", 1.0, 0.0, [1.0], include_additional=True, include_tipper=True
            ),
        ]
    )

    fig = create_inversion_rms_plotly(
        obs_dataset,
        model_dataset,
        selected_panels=["map"],
        map_render_mode="component_bubble_maps",
        map_bubble_radius=10,
    )

    assert [trace.name for trace in fig.data] == [
        "nRMS Zxx",
        "nRMS Zxy",
        "nRMS Zyx",
        "nRMS Zyy",
        "nRMS Wzx",
        "nRMS Wzy",
    ]
    assert all(trace.marker.symbol == "circle" for trace in fig.data)
    assert all(trace.marker.size == 20 for trace in fig.data)
    assert all(trace.marker.line.color == "black" for trace in fig.data)
    assert all(trace.marker.line.width == 0.7 for trace in fig.data)
    assert sum(bool(trace.marker.showscale) for trace in fig.data) == 1
    badges = [annotation.text for annotation in fig.layout.annotations if "<sub>" in annotation.text]
    assert badges == [
        "Z<sub>xx</sub>",
        "Z<sub>xy</sub>",
        "Z<sub>yx</sub>",
        "Z<sub>yy</sub>",
        "W<sub>zx</sub>",
        "W<sub>zy</sub>",
    ]
    assert not fig.layout.title.text
    # An east-west line of sites: one map per row.
    assert [trace.xaxis for trace in fig.data] == ["x", "x2", "x3", "x4", "x5", "x6"]
    assert fig.layout.xaxis.domain == fig.layout.xaxis6.domain
    assert fig.layout.xaxis5.showticklabels is False
    assert fig.layout.xaxis6.showticklabels is True
    assert all(fig.layout[f"yaxis{suffix}"].showticklabels is True for suffix in ("", "2", "6"))


def test_inversion_rms_map_height_follows_width_with_equal_scale():
    configure_runtime(labels={"period": "Period, s", "site": "Site"})
    stations = [
        _make_station_with_impedance_periods(name, east, north, [1.0], include_additional=True, include_tipper=True)
        for name, east, north in (("A", 0.0, 0.0), ("B", 100.0, 0.0), ("C", 50.0, 60.0))
    ]
    dataset = MTDataset(stations=stations)

    fig = create_inversion_rms_plotly(dataset, dataset, selected_panels=["map"])

    width = 1200.0
    size = fig.layout.meta["rmsMapSize"]
    height = size["a"] * width + size["b"]
    margin = fig.layout.margin
    plot_width = (width - margin.l - margin.r) * (fig.layout.xaxis.domain[1] - fig.layout.xaxis.domain[0])
    plot_height = (height - margin.t - margin.b) * (fig.layout.yaxis.domain[1] - fig.layout.yaxis.domain[0])
    x_span = fig.layout.xaxis.range[1] - fig.layout.xaxis.range[0]
    y_span = fig.layout.yaxis.range[1] - fig.layout.yaxis.range[0]
    assert plot_height / plot_width == pytest.approx(y_span / x_span)


def test_rms_map_grid_follows_survey_shape():
    grid = sections_plotting._rms_map_grid
    assert grid(6, 0.7) == (2, 3)
    assert grid(6, 0.25) == (3, 2)
    assert grid(6, 3.5) == (1, 6)


def test_rms_period_labels_and_map_title():
    label = sections_plotting._format_rms_period_label
    assert label(1000.0, "power") == "10<sup>3</sup>"
    assert label(0.002, "power") == "2·10<sup>-3</sup>"
    title = sections_plotting._rms_map_period_title
    assert title("decade", None, [0.01, 0.0251, 0.063]) == "Периоды 0.01 – 0.063 с"
    assert title("decade", None, [1000.0, 6309.57]) == "Периоды 1000 – 6310 с"
    assert title("all", 1.0, None) == ""


def test_inversion_rms_maps_skip_missing_tipper_components():
    configure_runtime(labels={"period": "Period, s", "site": "Site"})
    model_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods("A", 0.0, 0.0, [1.0], include_additional=True),
            _make_station_with_impedance_periods("B", 1.0, 0.0, [1.0], include_additional=True),
        ]
    )
    obs_dataset = MTDataset(
        stations=[
            _make_station_with_impedance_periods("A", 0.0, 0.0, [1.0], include_additional=True),
            _make_station_with_impedance_periods("B", 1.0, 0.0, [1.0], include_additional=True),
        ]
    )

    offset_fig = create_inversion_rms_plotly(
        obs_dataset,
        model_dataset,
        selected_panels=["map"],
    )
    bubble_maps_fig = create_inversion_rms_plotly(
        obs_dataset,
        model_dataset,
        selected_panels=["map"],
        map_render_mode="component_bubble_maps",
    )

    assert "nRMS Wzx" not in {trace.name for trace in offset_fig.data}
    assert "nRMS Ty" not in {trace.name for trace in offset_fig.data}
    assert "nRMS Wzx" not in {trace.name for trace in bubble_maps_fig.data}
    assert "nRMS Ty" not in {trace.name for trace in bubble_maps_fig.data}


def test_profile_heatmap_empty_color_bounds_come_from_rounded_section_range(monkeypatch):
    import plotly.graph_objects as go

    def fake_figure(**kwargs):
        fake_figure.color_range = kwargs["color_range"]
        z = np.log10([[3.7, 120.0], [np.nan, 2345.0]])
        return go.Figure(go.Heatmap(z=z, zmin=z[0, 0], zmax=np.log10(2345.0))), "ok"

    monkeypatch.setattr(sections_plotting, "_create_profile_heatmap_figure", fake_figure)

    figure, _ = sections_plotting.create_profile_heatmap_plotly(
        color_range=[None, 500.0], show_direction=False
    )

    # Any empty bound: the section is built without a fixed range.
    assert fake_figure.color_range is None
    assert figure.layout.meta["autoColorRange"] == [3.0, 3000.0]
    assert figure.data[0].zmin == pytest.approx(np.log10(3.0))
    assert figure.data[0].zmax == pytest.approx(np.log10(500.0))

    figure, _ = sections_plotting.create_profile_heatmap_plotly(
        color_range=[10.0, 1000.0], show_direction=False
    )
    assert fake_figure.color_range == [10.0, 1000.0]
    assert figure.layout.meta["autoColorRange"] is None


def test_rounded_section_color_range_rounds_outward_to_one_digit():
    rounded = sections_plotting._rounded_section_color_range
    assert rounded(np.log10([0.37, 95.0])) == (0.3, 100.0)
    assert rounded(np.log10([1.0, 1000.0])) == (1.0, 1000.0)
    assert rounded(np.log10([5.0, 5.0])) == (5.0, 8.0)
    assert rounded(np.array([np.nan])) is None


@pytest.mark.parametrize("with_rms", [False, True])
def test_multiple_pseudo_sections_pixel_layout(with_rms):
    configure_runtime(
        labels={
            "points": "points",
            "distance": "Distance, km",
            "period": "Period, s",
            "col_titles": ["Observed", "Model", "Residual"],
            "rho_app": "rho",
        },
        jet_colormap="Viridis",
        rdbl_colormap="RdBu",
    )
    stations = [
        _make_station_with_impedance_periods(name, float(i), 0.0, [0.1, 1.0, 10.0])
        for i, name in enumerate("ABC")
    ]
    if with_rms:
        params = ["rhoxy_o", "rhoxy_m", "rhoyx_o", "rhoyx_m", "phxy_o", "phxy_m",
                  "phyx_o", "phyx_m", "rms_main", "rms_add"]
        rms = {"is_mean": False, "rms_range": [0, 5]}
    else:
        params = [f"{q}_{kind}" for q in ("rhoxy", "rhoyx", "phxy", "phyx")
                  for kind in ("o", "m", "diff")]
        rms = None

    fig, status_msg = create_multiple_pseudo_sections_plotly(
        MTDataset(stations=stations),
        MTDataset(stations=stations),
        params,
        {},
        rms,
        container_width=900,
        figure_height=700,
    )

    assert fig is not None, status_msg
    assert status_msg == ""  # success is silent
    assert (fig.layout.width, fig.layout.height) == (900, 700)
    rows = 5 if with_rms else 4
    cols = 2 if with_rms else 3
    heights = set()
    for row in range(1, rows + 1):
        for col in range(1, cols + 1):
            subplot = fig.get_subplot(row, col)
            assert subplot.xaxis.showticklabels == (row == rows)
            assert subplot.yaxis.showticklabels == (col == 1)
            heights.add(round(subplot.yaxis.domain[1] - subplot.yaxis.domain[0], 9))
    assert len(heights) == 1  # equal panels
    assert sum(trace.showscale is True for trace in fig.data if trace.type == "heatmap") == (
        2 if with_rms else 4
    )



@pytest.mark.parametrize(
    ("span", "axis_px", "step"),
    [
        (90.0, 140.0, 30.0),  # short panel: 4 + 1 ticks at most
        (90.0, 400.0, 10.0),  # tall panel: 9 + 1
        (100.0, 140.0, 30.0),
        (180.0, 140.0, 45.0),
        (360.0, 140.0, 90.0),
        (2000.0, 140.0, 540.0),  # beyond 180°: multiples of 180
        (12.0, 140.0, None),  # a step under 5° is left to Plotly
    ],
)
def test_angle_tick_step(span, axis_px, step):
    assert sections_plotting._angle_tick_step(span, axis_px) == step


def test_curve_label_text_puts_the_source_above_the_index():
    label = ("Re ", "W", "zx", "")
    text = sections_plotting._curve_label_text(label, "calc")
    assert text == "Re W<sup>мод.</sup><sub>zx</sub>"
    assert render_message(text.source, "en") == "Re W<sup>calc</sup><sub>zx</sub>"
