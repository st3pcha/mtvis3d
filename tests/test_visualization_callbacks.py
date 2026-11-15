import base64
import numpy as np
import pyvista as pv
import vtk

from mtvis.callbacks.visualization_callbacks import (
    _axes_settings_block_styles,
    _core_bottom_edge,
    _detect_core_run_from_widths,
    _detect_visualization_core_clip,
    _grid_upload_matches_filename,
    _km_clip_bounds,
    _pick_profile_dataset,
    _resistivity_interval_rows,
    _sites_vtk_download_payload,
    _should_refit_vtk_camera,
    _should_suppress_vtk_trigger_render,
    _vtk_binary_download_payload,
)
from mtvis.mt_data_structures import MTDataset, StationData
from mtvis.vtk_render import clip_unstructured_by_box_overlap


class _FakeVtkArray:
    def __init__(self, values):
        self._values = list(values)

    def GetNumberOfTuples(self):
        return len(self._values)

    def GetValue(self, index):
        return self._values[index]


def test_grid_upload_requires_filename_and_content_to_match():
    vtk_text = "# vtk DataFile Version 2.0\nDATASET UNSTRUCTURED_GRID"
    rho_text = "78 155 118 0 LINEAR"

    assert _grid_upload_matches_filename(vtk_text, "model.vtk")
    assert _grid_upload_matches_filename(rho_text, "model.rho")
    assert not _grid_upload_matches_filename(vtk_text, "model.rho")
    assert not _grid_upload_matches_filename(rho_text, "model.vtk")


class _FakeRectilinearGrid:
    def __init__(self, x_edges, y_edges, z_edges=None):
        self._x = _FakeVtkArray(x_edges)
        self._y = _FakeVtkArray(y_edges)
        self._z = _FakeVtkArray(z_edges if z_edges is not None else [0.0, 1.0])

    def IsA(self, class_name):
        return class_name == "vtkRectilinearGrid"

    def GetXCoordinates(self):
        return self._x

    def GetYCoordinates(self):
        return self._y

    def GetZCoordinates(self):
        return self._z


def test_detect_core_run_from_widths_uses_central_low_width_zone():
    widths = np.array([8.0, 4.0, 1.3, 1.0, 1.15, 1.0, 1.3, 4.0, 8.0])
    assert _detect_core_run_from_widths(widths) == (2, 7)


def test_detect_visualization_core_clip_returns_padding_cell_counts():
    grid = _FakeRectilinearGrid(
        x_edges=[0.0, 8.0, 12.0, 14.0, 15.0, 16.0, 17.0, 19.0, 23.0, 31.0],
        y_edges=[0.0, 6.0, 9.0, 10.0, 11.0, 12.0, 13.0, 16.0, 22.0],
        z_edges=[0.0, 2.0, 4.0, 6.0, 8.0, 10.0, 12.0, 14.0],
    )

    clip = _detect_visualization_core_clip(grid)

    assert clip == {
        "clip_x_start": 2,
        "clip_x_end": 2,
        "clip_y_start": 1,
        "clip_y_end": 1,
        "clip_z_start": 0,
        "clip_z_end": 2,
        "core_nx": 3,
        "core_ny": 4,
    }


def _dhexa_like_grid():
    """Core of 1 km cells (-6..6) inside 1 padding cell per side, 1 air layer on top."""
    edges = np.asarray([-10.0, -6.0, *np.arange(-5.0, 6.0), 6.0, 10.0])
    z_edges = np.asarray([-2.0, *np.arange(0.0, 11.0)])
    grid = pv.RectilinearGrid(edges, edges, z_edges).cast_to_unstructured_grid()
    centers_z = np.asarray(grid.cell_centers().points)[:, 2]
    grid.cell_data["resistivity"] = np.where(centers_z < 0.0, 1e10, 100.0)
    return grid


def test_detect_visualization_core_clip_uses_most_common_hexa_cell_size():
    clip = _detect_visualization_core_clip(_dhexa_like_grid())

    # 10 earth layers: the lowest 15 % (1 layer) is padding, so L15 = 9 < W = 12.
    assert clip == {"clip_bounds": (-6.0, 6.0, -6.0, 6.0, 0.0, 9.0)}


def test_detect_visualization_core_clip_prefers_station_bbox_with_margin():
    stations = np.asarray([[-1.0, -1.0, 0.0], [3.0, 1.0, 0.0]])

    clip = _detect_visualization_core_clip(_dhexa_like_grid(), stations)

    # margin = 10 % of 4 km; W = 4.8 km, moved down to the next layer edge.
    assert np.allclose(clip["clip_bounds"], (-1.4, 3.4, -1.4, 1.4, 0.0, 5.0))


def test_detect_visualization_core_clip_tetra_needs_stations():
    grid = _dhexa_like_grid().triangulate()
    stations = np.asarray([[-1.0, -1.0, 0.0], [3.0, 1.0, 0.0]])

    assert _detect_visualization_core_clip(grid) is None
    clip = _detect_visualization_core_clip(grid, stations)
    assert np.allclose(clip["clip_bounds"], (-1.4, 3.4, -1.4, 1.4, 0.0, 4.8))


def test_core_bottom_edge_is_capped_at_150_km():
    edges = np.arange(0.0, 1001.0, 50.0)

    assert _core_bottom_edge(edges, 400.0) == 150.0
    assert _core_bottom_edge(edges[:2], 0.0) is None


def test_km_clip_bounds_requires_six_ordered_values():
    assert _km_clip_bounds([0, 1, 0, 1, 0, 1]) == (0.0, 1.0, 0.0, 1.0, 0.0, 1.0)
    assert _km_clip_bounds([None] * 6) is None
    assert _km_clip_bounds([1, 0, 0, 1, 0, 1]) is None


def test_clip_unstructured_by_box_overlap_keeps_whole_cells():
    grid = pv.RectilinearGrid(
        np.asarray([0.0, 1.0, 2.0, 4.0, 8.0]), np.arange(0.0, 3.0), np.arange(0.0, 3.0)
    ).cast_to_unstructured_grid()

    # Face on a cell boundary: the neighbour that only touches it is dropped.
    on_edge = pv.wrap(clip_unstructured_by_box_overlap(grid, (0.0, 2.0, 0.0, 2.0, 0.0, 2.0)))
    assert on_edge.n_cells == 8
    assert on_edge.bounds[1] == 2.0

    # Face inside a coarse cell: the whole cell is kept and sticks out.
    crossing = pv.wrap(clip_unstructured_by_box_overlap(grid, (0.0, 3.0, 0.0, 2.0, 0.0, 2.0)))
    assert crossing.n_cells == 12
    assert crossing.bounds[1] == 4.0

    # Z uses cell centres: the lower layer reaches in but its centre (1.5) is outside.
    shallow = pv.wrap(clip_unstructured_by_box_overlap(grid, (0.0, 2.0, 0.0, 2.0, 0.0, 1.4)))
    assert shallow.n_cells == 4
    assert shallow.bounds[5] == 1.0


def test_pick_profile_dataset_prefers_observed_station_geometry():
    model_data = MTDataset(
        stations=[
            StationData(name=f"FEM{i}", lat=0.0, lon=0.0, x=float(i), y=0.0, z=0.0)
            for i in range(1, 7)
        ]
    )
    obs_data = MTDataset(
        stations=[
            StationData(name=f"FEM{i}", lat=0.0, lon=0.0, x=float(i), y=0.0, z=0.0)
            for i in range(1, 19)
        ]
    )

    assert _pick_profile_dataset(model_data, obs_data) is obs_data


def test_pick_profile_dataset_rejects_coordinate_less_femtic_results():
    model_data = MTDataset(
        stations=[
            StationData(name="FEM1", lat=0.0, lon=0.0, x=0.0, y=0.0, z=0.0)
        ],
        metadata={"source_format": "FEMTIC_result_csv"},
    )

    assert _pick_profile_dataset(model_data, None) is None


def test_should_suppress_vtk_trigger_render_for_style_only_controls():
    assert _should_suppress_vtk_trigger_render(
        {"edge-color.value"}
    )
    assert _should_suppress_vtk_trigger_render(
        {"edges-checkbox.value", "lighting-ambient.value", "lighting-diffuse.value"}
    )


def test_should_not_suppress_vtk_trigger_render_for_geometry_controls():
    assert not _should_suppress_vtk_trigger_render({"rho-intervals-store.data"})
    assert not _should_suppress_vtk_trigger_render(
        {"edge-color.value", "clip-x-start.value"}
    )


def test_resistivity_interval_rows_reveal_next_row_and_skip_invalid():
    intervals, visible_rows, invalid = _resistivity_interval_rows(
        [True, True, False, False, False],
        ["", 100, None, None, None],
        [1, 10, None, None, None],
    )
    assert intervals == [[None, 1]]
    assert visible_rows == 3
    assert invalid == [False, True, False, False, False]

    assert _resistivity_interval_rows([False] * 5, [None] * 5, [None] * 5) == ([], 1, [False] * 5)
    assert _resistivity_interval_rows([True] * 5, [None] * 5, [None] * 5)[1] == 5


def test_camera_refits_only_for_geometry_changes():
    assert _should_refit_vtk_camera({"clip-x-start.value"})
    assert _should_refit_vtk_camera({"hide-air-cells-checkbox.value"})
    assert not _should_refit_vtk_camera({"edge-color.value"})


def test_axes_mode_change_refits_camera_for_new_scene_frame():
    assert _should_refit_vtk_camera({"vtk-axes-mode.value"})
    assert _should_refit_vtk_camera({"vtk-facing-view-corner.value"})
    assert not _should_refit_vtk_camera({"vtk-native-axis-tick-size.value"})


def test_axes_settings_blocks_follow_selected_mode():
    hidden = {"display": "none"}

    for index, mode in enumerate(("legacy", "native", "facing")):
        styles = _axes_settings_block_styles(mode)
        assert styles[index] != hidden
        assert [style for style in styles if style == hidden] == [hidden, hidden]
    assert _axes_settings_block_styles("off") == (hidden, hidden, hidden)
    assert _axes_settings_block_styles("unknown") == _axes_settings_block_styles("facing")


def test_vtk_binary_download_payload_round_trips_dataset():
    grid = vtk.vtkImageData()
    grid.SetDimensions(3, 2, 2)

    payload = _vtk_binary_download_payload(grid, "model.vtk")
    raw = base64.b64decode(payload["content"])
    reader = vtk.vtkDataSetReader()
    reader.ReadFromInputStringOn()
    reader.SetInputString(raw)
    reader.Update()

    assert payload["filename"] == "model.vtk"
    assert payload["base64"] is True
    assert reader.GetOutput().GetNumberOfCells() == grid.GetNumberOfCells()


def test_sites_vtk_download_payload_round_trips_vertices():
    payload = _sites_vtk_download_payload(
        np.array([[1.0, 2.0], [3.0, 4.0]], dtype=float),
        "sites.vtk",
    )
    raw = base64.b64decode(payload["content"])
    reader = vtk.vtkPolyDataReader()
    reader.ReadFromInputStringOn()
    reader.SetInputString(raw)
    reader.Update()
    polydata = reader.GetOutput()

    assert polydata.GetNumberOfPoints() == 2
    assert polydata.GetNumberOfVerts() == 2
