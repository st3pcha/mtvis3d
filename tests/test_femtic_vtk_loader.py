import pytest

from mtvis import vtk_render
from mtvis.femtic_vtk_loader import load_femtic_vtk_content


def _build_two_cell_vtk():
    """Minimal FEMTIC-style grid: 2 hexahedra side by side along X.

    Nodes (m): x in {0, 1000, 2000}, y in {0, 1000}, z in {0, 1000}.
    -> grid dimensions (3, 2, 2) nodes, 2 cells.
    Cell 0 (x in 0..1000) resistivity 100; cell 1 (x in 1000..2000) resistivity 1e10 (air).
    """
    # 12 points: ordered so that point index = ix + iy*3 + iz*6
    points = []
    for iz, z in enumerate((0.0, 1000.0)):
        for iy, y in enumerate((0.0, 1000.0)):
            for ix, x in enumerate((0.0, 1000.0, 2000.0)):
                points.append(f"{x} {y} {z}")

    def p(ix, iy, iz):
        return ix + iy * 3 + iz * 6

    # VTK hexahedron vertex order
    def hexa(ix):
        n = [
            p(ix, 0, 0), p(ix + 1, 0, 0), p(ix + 1, 1, 0), p(ix, 1, 0),
            p(ix, 0, 1), p(ix + 1, 0, 1), p(ix + 1, 1, 1), p(ix, 1, 1),
        ]
        return "8 " + " ".join(str(v) for v in n)

    lines = [
        "# vtk DataFile Version 2.0",
        "synthetic",
        "ASCII",
        "DATASET UNSTRUCTURED_GRID",
        f"POINTS {len(points)} float",
        *points,
        "CELLS 2 18",
        hexa(0),
        hexa(1),
        "CELL_TYPES 2",
        "12",
        "12",
        "CELL_DATA 2",
        "SCALARS blockIDs int",
        "LOOKUP_TABLE default",
        "0",
        "1",
        "SCALARS Resistivity[Ohm-m] float",
        "LOOKUP_TABLE default",
        "100",
        "1e+10",
        "SCALARS Level int",
        "LOOKUP_TABLE default",
        "0",
        "1",
    ]
    return "\n".join(lines)


def _build_two_tetra_vtk():
    return "\n".join(
        [
            "# vtk DataFile Version 2.0",
            "synthetic tetra",
            "ASCII",
            "DATASET UNSTRUCTURED_GRID",
            "POINTS 5 float",
            "0 0 0",
            "1000 0 0",
            "0 1000 0",
            "0 0 1000",
            "1000 1000 1000",
            "CELLS 2 10",
            "4 0 1 2 3",
            "4 1 2 3 4",
            "CELL_TYPES 2",
            "10",
            "10",
            "CELL_DATA 2",
            "SCALARS blockIDs int",
            "LOOKUP_TABLE default",
            "0",
            "1",
            "SCALARS Resistivity[Ohm-m] float",
            "LOOKUP_TABLE default",
            "10",
            "30",
        ]
    )


def test_load_femtic_vtk_content_basic():
    grid = load_femtic_vtk_content(_build_two_cell_vtk(), source_name="t.vtk", units="km")
    assert grid is not None
    # FEMTIC file axes are X=northing, Y=easting; internal VTK grid axes are
    # X=easting, Y=northing.
    assert grid.GetDimensions() == (2, 3, 2)
    assert grid.GetNumberOfCells() == 2

    resistivity = grid.GetCellData().GetArray("resistivity")
    assert resistivity is not None
    values = [float(resistivity.GetTuple1(i)) for i in range(resistivity.GetNumberOfTuples())]
    # Cell 0 is at x in 0..1000 (lowest X) -> VTK cell id 0; air cell at higher X -> id 1.
    assert values == pytest.approx([100.0, 1e10])

    # Units km -> node coordinates converted from metres after the X/Y swap.
    xc = grid.GetXCoordinates()
    yc = grid.GetYCoordinates()
    assert [xc.GetValue(i) for i in range(xc.GetNumberOfTuples())] == pytest.approx([0.0, 1.0])
    assert [yc.GetValue(i) for i in range(yc.GetNumberOfTuples())] == pytest.approx([0.0, 1.0, 2.0])

    unswapped_grid = load_femtic_vtk_content(
        _build_two_cell_vtk(),
        source_name="t.vtk",
        units="km",
        swap_xy_to_internal=False,
    )
    assert unswapped_grid.GetDimensions() == (3, 2, 2)
    unswapped_x = unswapped_grid.GetXCoordinates()
    unswapped_y = unswapped_grid.GetYCoordinates()
    assert [
        unswapped_x.GetValue(i) for i in range(unswapped_x.GetNumberOfTuples())
    ] == pytest.approx([0.0, 1.0, 2.0])
    assert [
        unswapped_y.GetValue(i) for i in range(unswapped_y.GetNumberOfTuples())
    ] == pytest.approx([0.0, 1.0])


def test_load_femtic_vtk_preserves_tetrahedra():
    grid = load_femtic_vtk_content(
        _build_two_tetra_vtk(),
        source_name="tetra.vtk",
        units="km",
    )

    assert grid.IsA("vtkUnstructuredGrid")
    assert grid.GetNumberOfCells() == 2
    assert [grid.GetCellType(index) for index in range(2)] == [10, 10]
    assert grid.GetPoint(1) == pytest.approx((0.0, 1.0, 0.0))
    resistivity = grid.GetCellData().GetArray("resistivity")
    assert [resistivity.GetTuple1(i) for i in range(2)] == pytest.approx([10.0, 30.0])
    block_ids = grid.GetCellData().GetArray("blockIDs")
    assert [block_ids.GetTuple1(i) for i in range(2)] == pytest.approx([0.0, 1.0])


def test_load_femtic_vtk_preserves_deformed_hexahedra():
    vtk = _build_two_cell_vtk().replace(
        "1000.0 1000.0 1000.0",
        "1200.0 1000.0 1000.0",
    )

    grid = load_femtic_vtk_content(vtk, source_name="deformed.vtk", units="km")

    assert grid.IsA("vtkUnstructuredGrid")
    assert grid.GetNumberOfCells() == 2
    assert grid.GetPoint(10) == pytest.approx((1.0, 1.2, 1.0))
    resistivity = grid.GetCellData().GetArray("resistivity")
    assert [resistivity.GetTuple1(i) for i in range(2)] == pytest.approx([100.0, 1e10])
    level = grid.GetCellData().GetArray("Level")
    assert [level.GetTuple1(i) for i in range(2)] == pytest.approx([0.0, 1.0])


def test_deformed_conforming_grid_supports_horizontal_cell_clip(monkeypatch):
    vtk = _build_two_cell_vtk().replace(
        "1000.0 1000.0 1000.0",
        "1000.0 1000.0 1200.0",
    )

    grid = load_femtic_vtk_content(vtk, source_name="relief.vtk", units="km")
    bounds = vtk_render.get_unstructured_horizontal_clip_bounds(
        grid,
        clip_cells_y=(1, 0),
    )
    captured = {}

    def capture_box(dataset, bounds_min, bounds_max):
        captured["bounds"] = (*bounds_min, *bounds_max)
        return dataset

    monkeypatch.setattr(vtk_render, "clip_unstructured_by_box", capture_box)
    vtk_render.create_vtk_visualization(
        grid,
        field_name="resistivity",
        data_type="Cell",
        show_axes=False,
        clip_y_start=1,
    )

    assert grid.IsA("vtkUnstructuredGrid")
    assert bounds == pytest.approx((0.0, 1.0, 1.0, 2.0))
    assert captured["bounds"] == pytest.approx((0.0, 1.0, 0.0, 1.0, 2.0, 1.2))


def test_load_femtic_vtk_rejects_wrong_dataset():
    vtk = _build_two_cell_vtk().replace(
        "DATASET UNSTRUCTURED_GRID", "DATASET STRUCTURED_POINTS"
    )
    with pytest.raises(ValueError):
        load_femtic_vtk_content(vtk, source_name="bad.vtk", units="km")
