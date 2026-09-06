import base64
import numpy as np
import pyvista as pv
import vtk

from mtvis.callbacks.visualization_callbacks import (
    _detect_core_run_from_widths,
    _detect_visualization_core_clip,
    _format_model_dims_info,
    _grid_upload_matches_filename,
    _pick_profile_dataset,
    _sites_vtk_download_payload,
    _should_refit_vtk_camera,
    _should_suppress_vtk_trigger_render,
    _unstructured_vertical_clip_counts,
    _vtk_binary_download_payload,
)
from mtvis.mt_data_structures import MTDataset, StationData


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


def test_format_model_dims_info_without_model():
    assert _format_model_dims_info(None, 0, 0, 0) == "Размеры модели: не загружены"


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
        "clip_z_end": 3,
        "core_nx": 3,
        "core_ny": 4,
    }


def test_detect_visualization_core_clip_uses_logical_dhexa_edges():
    x_edges = np.asarray([-10.0, -6.0, -3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 6.0, 10.0])
    y_edges = x_edges.copy()
    z_edges = np.asarray([-100.0, -10.0, 0.0, 1.0, 2.0, 4.0, 8.0])
    grid = pv.RectilinearGrid(x_edges, y_edges, z_edges).cast_to_unstructured_grid()
    grid.field_data["_mtvis_dhexa_logical_x_edges"] = x_edges
    grid.field_data["_mtvis_dhexa_logical_y_edges"] = y_edges
    grid.cell_data["Level"] = np.zeros(grid.n_cells, dtype=int)

    clip = _detect_visualization_core_clip(grid)

    assert clip == {
        "clip_x_start": 1,
        "clip_x_end": 1,
        "clip_y_start": 1,
        "clip_y_end": 1,
        "clip_z_start": 0,
        "clip_z_end": 0,
        "core_nx": 6,
        "core_ny": 6,
    }
    assert _format_model_dims_info(grid, 10, 10, 4) == (
        "Логическая DHexa-сетка: 10×10×4 ячеек"
    )


def test_detect_visualization_core_clip_returns_dhexa_bounds():
    cubes = [
        (-3.0, -1.0, -3.0, -1.0),
        (0.0, 1.0, 0.0, 1.0),
        (2.0, 4.0, 2.0, 4.0),
    ]
    points = []
    cells = []
    for x0, x1, y0, y1 in cubes:
        offset = len(points)
        points.extend(
            [
                (x0, y0, 0.0),
                (x1, y0, 0.0),
                (x1, y1, 0.0),
                (x0, y1, 0.0),
                (x0, y0, 1.0),
                (x1, y0, 1.0),
                (x1, y1, 1.0),
                (x0, y1, 1.0),
            ]
        )
        cells.extend([8, *range(offset, offset + 8)])
    grid = pv.UnstructuredGrid(
        np.asarray(cells),
        np.full(3, pv.CellType.HEXAHEDRON, dtype=np.uint8),
        np.asarray(points),
    )
    grid.cell_data["Level"] = np.asarray([0, 1, 0])
    grid.cell_data["resistivity"] = np.asarray([100.0, 100.0, 100.0])

    clip = _detect_visualization_core_clip(grid)

    assert clip == {"clip_bounds": (-2.0, 3.0, -2.0, 3.0, 0.0, 1.0)}


def test_unstructured_vertical_clip_counts_enclose_core_bounds():
    clip = _unstructured_vertical_clip_counts(
        np.asarray([-10.0, -5.0, 0.0, 10.0, 30.0]),
        z_min=-4.0,
        z_max=8.0,
    )

    assert clip == (1, 1, -5.0, 10.0)


def test_detect_visualization_core_clip_without_level_uses_padding_geometry():
    cubes = [
        (0.0, 2.0, 0.0, 2.0),
        (8.0, 10.0, 0.0, 2.0),
        (0.0, 2.0, 8.0, 10.0),
        (8.0, 10.0, 8.0, 10.0),
        (4.0, 5.0, 4.0, 5.0),
        (5.0, 6.0, 4.0, 5.0),
        (4.0, 5.0, 5.0, 6.0),
        (5.0, 6.0, 5.0, 6.0),
    ]
    points = []
    cells = []
    for x0, x1, y0, y1 in cubes:
        offset = len(points)
        points.extend(
            [
                (x0, y0, 0.0),
                (x1, y0, 0.0),
                (x1, y1, 0.0),
                (x0, y1, 0.0),
                (x0, y0, 1.0),
                (x1, y0, 1.0),
                (x1, y1, 1.0),
                (x0, y1, 1.0),
            ]
        )
        cells.extend([8, *range(offset, offset + 8)])
    grid = pv.UnstructuredGrid(
        np.asarray(cells),
        np.full(len(cubes), pv.CellType.HEXAHEDRON, dtype=np.uint8),
        np.asarray(points),
    )
    grid.cell_data["resistivity"] = np.full(len(cubes), 100.0)

    clip = _detect_visualization_core_clip(grid)

    assert clip == {"clip_bounds": (2.0, 8.0, 2.0, 8.0, 0.0, 1.0)}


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
    assert not _should_suppress_vtk_trigger_render({"hide-high-resistivity-cells-checkbox.value"})
    assert not _should_suppress_vtk_trigger_render({"high-resistivity-threshold.value"})
    assert not _should_suppress_vtk_trigger_render(
        {"edge-color.value", "clip-x-start.value"}
    )


def test_camera_refits_only_for_geometry_changes():
    assert _should_refit_vtk_camera({"clip-x-start.value"})
    assert _should_refit_vtk_camera({"hide-air-cells-checkbox.value"})
    assert not _should_refit_vtk_camera({"edge-color.value"})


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
