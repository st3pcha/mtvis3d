"""
Loader for FEMTIC-produced legacy ASCII .vtk files (DATASET UNSTRUCTURED_GRID).

This module is intentionally self-contained so it can evolve independently of the
ModEM .rho/.ws parsers maintained in ``io_parsers.py``. Rectilinear inputs reuse
the shared ``_build_rectilinear_grid`` helper; deformed or locally refined inputs
remain ``vtkUnstructuredGrid`` objects with their original connectivity.

Assumptions / limitations (see ``load_femtic_vtk_content`` for raised errors):
- The dataset must be an UNSTRUCTURED_GRID containing only linear tetrahedra
  (VTK cell type 10) or only hexahedra (VTK cell type 12).
- Both axis-aligned tensor meshes and non-tensor/deformed hexahedral meshes are
  supported; tetrahedral meshes remain ``vtkUnstructuredGrid`` objects.
- FEMTIC horizontal axes follow the ModEM file convention: X = northing,
  Y = easting. They are converted to the app's internal grid convention:
  X/easting, Y/northing. No Z sign flip is applied.
- The cell scalar ``Resistivity[Ohm-m]`` is normalized to ``resistivity``;
  auxiliary cell arrays are preserved for unstructured grids.
"""

from __future__ import annotations

import logging
from typing import List, Optional

import numpy as np
import pyvista as pv
import vtk

from mtvis.io_parsers import _build_rectilinear_grid
from mtvis.i18n import message_text

logger = logging.getLogger(__name__)

# VTK_TETRA / VTK_HEXAHEDRON
_VTK_TETRA = 10
_VTK_HEXAHEDRON = 12
# FEMTIC resistivity name as written in the .vtk file.
_RESISTIVITY_SCALAR_NAME = "Resistivity"


def _floats_from_lines(lines: List[str]) -> np.ndarray:
    """Parse a contiguous block of whitespace-separated numeric lines."""
    if not lines:
        return np.empty(0, dtype=float)
    text = " ".join(lines)
    try:
        # About 2.5x faster than np.fromstring on large blocks, same values.
        return np.array(text.split(), dtype=float)
    except ValueError:
        # A non-numeric token (e.g. a following section): keep the old behaviour
        # of parsing up to it.
        return np.fromstring(text, sep=" ")


def _find_header(lines: List[str], keyword: str, start: int = 0) -> int:
    """Return index of the first line whose first token equals ``keyword``."""
    for index in range(start, len(lines)):
        stripped = lines[index].strip()
        if not stripped:
            continue
        if stripped.split(None, 1)[0] == keyword:
            return index
    return -1


def _find_scalars(lines: List[str], name_substring: str, start: int = 0) -> int:
    """Return index of a ``SCALARS <name> ...`` line whose name matches."""
    for index in range(start, len(lines)):
        stripped = lines[index].strip()
        if not stripped.startswith("SCALARS"):
            continue
        parts = stripped.split()
        if len(parts) >= 2 and name_substring in parts[1]:
            return index
    return -1


def load_femtic_vtk_content(
    content: str,
    source_name: str = "uploaded.vtk",
    units: str = "km",
    swap_xy_to_internal: bool = True,
):
    """
    Parse a FEMTIC legacy-ASCII .vtk payload into a VTK grid.

    Axis-aligned tensor hexahedral meshes become ``vtkRectilinearGrid``;
    tetrahedral and other hexahedral meshes remain ``vtkUnstructuredGrid``.
    """
    lines = content.splitlines()

    # --- dataset type -----------------------------------------------------
    dataset_idx = _find_header(lines, "DATASET")
    if dataset_idx < 0:
        raise ValueError(message_text("vis.vtk_dataset_missing", source_locale="en", name=source_name))
    dataset_parts = lines[dataset_idx].split()
    if len(dataset_parts) < 2 or dataset_parts[1] != "UNSTRUCTURED_GRID":
        raise ValueError(message_text(
            "vis.vtk_dataset_type", source_locale="en", name=source_name,
            kind=dataset_parts[1] if len(dataset_parts) > 1 else "?",
        ))

    # --- POINTS -----------------------------------------------------------
    points_idx = _find_header(lines, "POINTS", dataset_idx)
    cells_idx = _find_header(lines, "CELLS", points_idx)
    cell_types_idx = _find_header(lines, "CELL_TYPES", cells_idx)
    cell_data_idx = _find_header(lines, "CELL_DATA", cell_types_idx)
    if min(points_idx, cells_idx, cell_types_idx, cell_data_idx) < 0:
        raise ValueError(message_text("vis.vtk_sections", source_locale="en", name=source_name))

    n_points = int(lines[points_idx].split()[1])
    points = _floats_from_lines(lines[points_idx + 1 : cells_idx])
    if points.size != 3 * n_points:
        raise ValueError(message_text(
            "vis.vtk_point_coordinates", source_locale="en", name=source_name,
            expected=3 * n_points, actual=int(points.size),
        ))
    points = points.reshape((n_points, 3))

    # --- CELLS (connectivity) --------------------------------------------
    n_cells = int(lines[cells_idx].split()[1])
    cells_flat = _floats_from_lines(lines[cells_idx + 1 : cell_types_idx]).astype(np.int64)
    # --- CELL_TYPES -------------------------------------------------------
    cell_types = _floats_from_lines(
        lines[cell_types_idx + 1 : cell_data_idx]
    ).astype(np.int64)
    if cell_types.size != n_cells:
        raise ValueError(message_text(
            "vis.vtk_type_count", source_locale="en", name=source_name,
            expected=n_cells, actual=int(cell_types.size),
        ))
    is_tetrahedral = bool(np.all(cell_types == _VTK_TETRA))
    is_hexahedral = bool(np.all(cell_types == _VTK_HEXAHEDRON))
    if not is_tetrahedral and not is_hexahedral:
        unique_types = np.unique(cell_types).tolist()
        raise ValueError(message_text(
            "vis.vtk_cell_types", source_locale="en", name=source_name,
            kinds=repr(unique_types), tetra=_VTK_TETRA, hexa=_VTK_HEXAHEDRON,
        ))

    vertices_per_cell = 4 if is_tetrahedral else 8
    row_width = vertices_per_cell + 1
    if cells_flat.size != row_width * n_cells:
        raise ValueError(message_text(
            "vis.vtk_vertices", source_locale="en", name=source_name, count=vertices_per_cell,
        ))
    cells = cells_flat.reshape((n_cells, row_width))
    if not np.all(cells[:, 0] == vertices_per_cell):
        raise ValueError(message_text("vis.vtk_connectivity", source_locale="en", name=source_name))
    connectivity = cells[:, 1:]

    # --- Resistivity scalar ----------------------------------------------
    res_idx = _find_scalars(lines, _RESISTIVITY_SCALAR_NAME, cell_data_idx)
    if res_idx < 0:
        raise ValueError(message_text(
            "vis.vtk_resistivity_array", source_locale="en", name=source_name, scalar=_RESISTIVITY_SCALAR_NAME,
        ))
    # Values start after the LOOKUP_TABLE line, run until the next SCALARS/section.
    values_start = res_idx + 2
    next_scalars = _find_scalars(lines, "", values_start)
    values_end = next_scalars if next_scalars > 0 else len(lines)
    resistivity = _floats_from_lines(lines[values_start:values_end])
    if resistivity.size < n_cells:
        raise ValueError(message_text(
            "vis.vtk_resistivity_count", source_locale="en", name=source_name,
            expected=n_cells, actual=int(resistivity.size),
        ))
    resistivity = resistivity[:n_cells]

    if is_tetrahedral:
        reader = vtk.vtkUnstructuredGridReader()
        reader.ReadFromInputStringOn()
        reader.SetInputString(content)
        reader.ReadAllScalarsOn()
        reader.Update()
        grid = pv.wrap(reader.GetOutput())
        point_columns = [1, 0, 2] if swap_xy_to_internal else [0, 1, 2]
        internal_points = np.asarray(grid.points)[:, point_columns].copy()
        if units.lower() == "km":
            internal_points /= 1000.0
        grid.points = internal_points
        grid.cell_data["resistivity"] = resistivity
        grid.set_active_scalars("resistivity")
        logger.info(
            "Created tetrahedral VTK UnstructuredGrid from FEMTIC .vtk %s: %d cells",
            source_name,
            grid.GetNumberOfCells(),
        )
        return grid

    # --- Reconstruct the rectilinear node grid ---------------------------
    file_x_edges = np.unique(points[:, 0])
    file_y_edges = np.unique(points[:, 1])
    z_edges = np.unique(points[:, 2])
    n_file_x, n_file_y, n_cz = (
        file_x_edges.size - 1,
        file_y_edges.size - 1,
        z_edges.size - 1,
    )
    if n_file_x < 1 or n_file_y < 1 or n_cz < 1:
        raise ValueError(message_text("vis.vtk_dimensions", source_locale="en", name=source_name))
    if n_file_x * n_file_y * n_cz != n_cells:
        reader = vtk.vtkUnstructuredGridReader()
        reader.ReadFromInputStringOn()
        reader.SetInputString(content)
        reader.ReadAllScalarsOn()
        reader.Update()
        grid = pv.wrap(reader.GetOutput())
        point_columns = [1, 0, 2] if swap_xy_to_internal else [0, 1, 2]
        internal_points = np.asarray(grid.points)[:, point_columns].copy()
        if units.lower() == "km":
            internal_points /= 1000.0
        grid.points = internal_points
        grid.cell_data["resistivity"] = resistivity
        grid.set_active_scalars("resistivity")
        horizontal_node_count = file_x_edges.size * file_y_edges.size
        logical_z_nodes = (
            n_points // horizontal_node_count
            if horizontal_node_count and n_points % horizontal_node_count == 0
            else 0
        )
        if (
            logical_z_nodes >= 2
            and n_file_x * n_file_y * (logical_z_nodes - 1) == n_cells
        ):
            if swap_xy_to_internal:
                internal_x_edges = file_y_edges.astype(float, copy=True)
                internal_y_edges = file_x_edges.astype(float, copy=True)
            else:
                internal_x_edges = file_x_edges.astype(float, copy=True)
                internal_y_edges = file_y_edges.astype(float, copy=True)
            if units.lower() == "km":
                internal_x_edges /= 1000.0
                internal_y_edges /= 1000.0
            grid.field_data["_mtvis_dhexa_logical_x_edges"] = internal_x_edges
            grid.field_data["_mtvis_dhexa_logical_y_edges"] = internal_y_edges
        logger.info(
            "Created VTK UnstructuredGrid from FEMTIC .vtk %s: %d cells",
            source_name,
            grid.GetNumberOfCells(),
        )
        return grid

    # Map each cell center to internal VTK order (X/easting fastest, then
    # Y/northing, then Z).
    cx = points[:, 0][connectivity].mean(axis=1)
    cy = points[:, 1][connectivity].mean(axis=1)
    cz = points[:, 2][connectivity].mean(axis=1)
    file_i = np.searchsorted(file_x_edges, cx) - 1
    file_j = np.searchsorted(file_y_edges, cy) - 1
    k = np.searchsorted(z_edges, cz) - 1
    if (
        file_i.min() < 0 or file_i.max() >= n_file_x
        or file_j.min() < 0 or file_j.max() >= n_file_y
        or k.min() < 0 or k.max() >= n_cz
    ):
        raise ValueError(message_text("vis.vtk_centres_outside", source_locale="en", name=source_name))

    if swap_xy_to_internal:
        n_internal_x = n_file_y
        n_internal_y = n_file_x
        internal_i = file_j
        internal_j = file_i
        x_edges = file_y_edges
        y_edges = file_x_edges
    else:
        n_internal_x = n_file_x
        n_internal_y = n_file_y
        internal_i = file_i
        internal_j = file_j
        x_edges = file_x_edges
        y_edges = file_y_edges
    vtk_cell_id = (
        internal_i
        + internal_j * n_internal_x
        + k * (n_internal_x * n_internal_y)
    )

    rho_ordered = np.empty(n_cells, dtype=float)
    rho_ordered[vtk_cell_id] = resistivity

    if units.lower() == "km":
        x_edges = x_edges / 1000.0
        y_edges = y_edges / 1000.0
        z_edges = z_edges / 1000.0

    grid = _build_rectilinear_grid(
        x_edges=x_edges,
        y_edges=y_edges,
        z_edges=z_edges,
        rho_values=rho_ordered,
    )
    logger.info(
        "Created VTK RectilinearGrid from FEMTIC .vtk %s: %s",
        source_name,
        grid.GetDimensions(),
    )
    return grid


def load_femtic_vtk_file(vtk_path: str, units: str = "km"):
    """Read a FEMTIC .vtk file from disk. Returns ``None`` on I/O error."""
    try:
        with open(vtk_path, "r", encoding="utf-8", errors="replace") as file:
            content = file.read()
    except OSError:
        logger.exception("Failed to load FEMTIC .vtk file: %s", vtk_path)
        return None
    return load_femtic_vtk_content(content=content, source_name=vtk_path, units=units)
