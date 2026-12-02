from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from typing import Any

import numpy as np
import vtk
from vtk.util.numpy_support import numpy_to_vtk, vtk_to_numpy

from mtvis.i18n import message_text
from mtvis.vtk_render import AIR_RESISTIVITY_MIN


_ALGORITHM_VERSION = 1
_DISPLAY_RASTER_SUPERSAMPLING = 2
_TETRA_EDGES = ((0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3))
_HEXA_EDGES = (
    (0, 1),
    (1, 2),
    (2, 3),
    (3, 0),
    (4, 5),
    (5, 6),
    (6, 7),
    (7, 4),
    (0, 4),
    (1, 5),
    (2, 6),
    (3, 7),
)


@dataclass(frozen=True)
class CanonicalProfileSlice:
    profile_vertices: np.ndarray
    vertices: np.ndarray
    vertex_offsets: np.ndarray
    profile_segment_indices: np.ndarray
    bounds: np.ndarray
    areas: np.ndarray
    ownership_offsets: np.ndarray
    source_cell_ids: np.ndarray
    rho: np.ndarray
    is_air: np.ndarray
    diagnostics: dict[str, Any]

    @property
    def fragment_count(self) -> int:
        return int(self.profile_segment_indices.size)

    @property
    def ownership_count(self) -> int:
        return int(self.source_cell_ids.size)

@dataclass(frozen=True)
class CanonicalProfileRaster:
    log10_rho: np.ndarray
    chainage_edges: np.ndarray
    depth_edges: np.ndarray
    diagnostics: dict[str, Any]


@dataclass
class _CanonicalCache:
    dataset_key: tuple[Any, ...]
    prepared_dataset: Any
    locator: Any
    points: np.ndarray
    offsets: np.ndarray
    connectivity: np.ndarray
    cell_type: int
    resistivity: np.ndarray
    min_z: float
    max_z: float
    slice_key: tuple[Any, ...] | None = None
    canonical_slice: CanonicalProfileSlice | None = None


_cache_lock = threading.RLock()
_canonical_cache: _CanonicalCache | None = None


def _readonly(values: Any, dtype: Any | None = None) -> np.ndarray:
    array = np.ascontiguousarray(values, dtype=dtype)
    array.setflags(write=False)
    return array


def _vtk_identity(value: Any) -> str:
    get_address = getattr(value, "GetAddressAsString", None)
    return str(get_address("")) if get_address is not None else str(id(value))


def _resistivity_array(dataset) -> Any:
    array = dataset.GetCellData().GetArray("resistivity")
    if array is None or array.GetNumberOfTuples() != dataset.GetNumberOfCells():
        raise ValueError(message_text("sections.cell_resistivity", source_locale="en"))
    return array


def _dataset_cache_key(dataset) -> tuple[Any, ...]:
    if dataset is None or not dataset.IsA("vtkUnstructuredGrid"):
        raise ValueError(message_text("sections.profile_grid_required", source_locale="en"))
    resistivity = _resistivity_array(dataset)
    points = dataset.GetPoints()
    cells = dataset.GetCells()
    return (
        _ALGORITHM_VERSION,
        _vtk_identity(dataset),
        int(dataset.GetMTime()),
        int(dataset.GetNumberOfPoints()),
        int(dataset.GetNumberOfCells()),
        _vtk_identity(points),
        int(points.GetMTime()),
        _vtk_identity(cells),
        int(cells.GetMTime()),
        _vtk_identity(resistivity),
        int(resistivity.GetMTime()),
    )


def _cell_type(dataset) -> int:
    cell_types = vtk.vtkCellTypes()
    dataset.GetCellTypes(cell_types)
    values = [cell_types.GetCellType(index) for index in range(cell_types.GetNumberOfTypes())]
    if values not in ([vtk.VTK_TETRA], [vtk.VTK_HEXAHEDRON]):
        raise ValueError(message_text("sections.profile_cell_types", source_locale="en"))
    return int(values[0])


def _prepare_dataset(dataset, dataset_key: tuple[Any, ...]) -> _CanonicalCache:
    prepared = vtk.vtkUnstructuredGrid()
    prepared.ShallowCopy(dataset)
    prepared.GetCellData().RemoveArray("source_cell_id")
    source_ids = numpy_to_vtk(
        np.arange(prepared.GetNumberOfCells(), dtype=np.int64),
        deep=True,
        array_type=vtk.VTK_ID_TYPE,
    )
    source_ids.SetName("source_cell_id")
    prepared.GetCellData().AddArray(source_ids)

    locator = vtk.vtkStaticCellLocator()
    locator.SetDataSet(prepared)
    locator.BuildLocator()
    cells = prepared.GetCells()
    resistivity = vtk_to_numpy(_resistivity_array(prepared)).astype(float, copy=False)
    earth_cell_ids = np.flatnonzero(
        np.isfinite(resistivity)
        & (resistivity > 0.0)
        & (resistivity < AIR_RESISTIVITY_MIN)
    )
    if earth_cell_ids.size:
        earth = _extract_cells(prepared, earth_cell_ids.tolist())
        min_z = min(float(earth.GetBounds()[4]), 0.0)
    else:
        min_z = 0.0
    max_z = float(prepared.GetBounds()[5])
    return _CanonicalCache(
        dataset_key=dataset_key,
        prepared_dataset=prepared,
        locator=locator,
        points=vtk_to_numpy(prepared.GetPoints().GetData()).astype(float, copy=False),
        offsets=vtk_to_numpy(cells.GetOffsetsArray()).astype(np.int64, copy=False),
        connectivity=vtk_to_numpy(cells.GetConnectivityArray()).astype(np.int64, copy=False),
        cell_type=_cell_type(prepared),
        resistivity=resistivity,
        min_z=min_z,
        max_z=max_z,
    )


def _normalize_profile(profile_vertices: Any) -> np.ndarray:
    profile = np.asarray(profile_vertices, dtype=float)
    if profile.ndim != 2 or profile.shape[1] != 2 or profile.shape[0] < 2:
        raise ValueError(message_text("sections.profile_vertices", source_locale="en"))
    if not np.all(np.isfinite(profile)):
        raise ValueError(message_text("sections.profile_finite", source_locale="en"))
    if np.any(np.linalg.norm(np.diff(profile, axis=0), axis=1) <= 0.0):
        raise ValueError(message_text("sections.profile_zero_segment", source_locale="en"))
    return np.ascontiguousarray(profile)


def _tolerance(dataset) -> float:
    bounds = np.asarray(dataset.GetBounds(), dtype=float)
    spans = bounds[[1, 3, 5]] - bounds[[0, 2, 4]]
    scale = max(float(np.max(np.abs(bounds))), float(np.max(spans)), 1.0)
    return max(scale * 1.0e-11, 1.0e-10)


def _segment_frame(profile: np.ndarray, segment_index: int, offset: float) -> dict[str, Any]:
    start = profile[segment_index]
    delta = profile[segment_index + 1] - start
    length = float(np.linalg.norm(delta))
    tangent = delta / length
    return {
        "start": start,
        "length": length,
        "tangent": tangent,
        "normal": np.asarray([-tangent[1], tangent[0], 0.0]),
        "offset": float(offset),
    }


def _finite_plane_candidates(
    state: _CanonicalCache,
    frame: dict[str, Any],
    min_z: float,
    max_z: float,
    tolerance: float,
) -> tuple[list[int], int]:
    ids = vtk.vtkIdList()
    state.locator.FindCellsAlongPlane(
        [*frame["start"], 0.0], frame["normal"], tolerance, ids
    )
    plane_count = ids.GetNumberOfIds()
    selected: list[int] = []
    bounds = [0.0] * 6
    start = frame["start"]
    tangent = frame["tangent"]
    length = frame["length"]
    for index in range(plane_count):
        cell_id = int(ids.GetId(index))
        state.prepared_dataset.GetCellBounds(cell_id, bounds)
        if bounds[5] < min_z - tolerance or bounds[4] > max_z + tolerance:
            continue
        projections = (
            (bounds[0] - start[0]) * tangent[0]
            + (bounds[2] - start[1]) * tangent[1],
            (bounds[0] - start[0]) * tangent[0]
            + (bounds[3] - start[1]) * tangent[1],
            (bounds[1] - start[0]) * tangent[0]
            + (bounds[2] - start[1]) * tangent[1],
            (bounds[1] - start[0]) * tangent[0]
            + (bounds[3] - start[1]) * tangent[1],
        )
        if max(projections) >= -tolerance and min(projections) <= length + tolerance:
            selected.append(cell_id)
    return selected, plane_count


def _deduplicate_loop(vertices: np.ndarray, tolerance: float) -> np.ndarray:
    kept: list[np.ndarray] = []
    tolerance_squared = tolerance * tolerance
    for vertex in vertices:
        delta = vertex - kept[-1] if kept else None
        if delta is None or float(delta @ delta) > tolerance_squared:
            kept.append(vertex)
    if len(kept) > 1:
        delta = kept[0] - kept[-1]
        if float(delta @ delta) <= tolerance_squared:
            kept.pop()
    return np.asarray(kept, dtype=float)


def _clip_half_plane(
    vertices: np.ndarray,
    axis: int,
    bound: float,
    keep_greater: bool,
    tolerance: float,
) -> np.ndarray:
    if vertices.size == 0:
        return vertices

    def inside(point: np.ndarray) -> bool:
        delta = float(point[axis] - bound)
        return delta >= -tolerance if keep_greater else delta <= tolerance

    output: list[np.ndarray] = []
    previous = vertices[-1]
    previous_inside = inside(previous)
    for current in vertices:
        current_inside = inside(current)
        if current_inside != previous_inside:
            denominator = float(current[axis] - previous[axis])
            if abs(denominator) > tolerance:
                ratio = (bound - float(previous[axis])) / denominator
                output.append(previous + ratio * (current - previous))
        if current_inside:
            output.append(current)
        previous = current
        previous_inside = current_inside
    return np.asarray(output, dtype=float)


def _clip_rectangle(
    vertices: np.ndarray,
    min_s: float,
    max_s: float,
    min_z: float,
    max_z: float,
    tolerance: float,
) -> np.ndarray:
    if vertices.shape[0] >= 3 and (
        np.all(vertices[:, 0] >= min_s - tolerance)
        and np.all(vertices[:, 0] <= max_s + tolerance)
        and np.all(vertices[:, 1] >= min_z - tolerance)
        and np.all(vertices[:, 1] <= max_z + tolerance)
    ):
        return _deduplicate_loop(vertices, tolerance)
    clipped = vertices
    for axis, bound, keep_greater in (
        (0, min_s, True),
        (0, max_s, False),
        (1, min_z, True),
        (1, max_z, False),
    ):
        clipped = _clip_half_plane(clipped, axis, bound, keep_greater, tolerance)
        if clipped.shape[0] < 3:
            return np.empty((0, 2), dtype=float)
    return _deduplicate_loop(clipped, tolerance)


def _polygon_area(vertices: np.ndarray) -> float:
    if vertices.shape[0] < 3:
        return 0.0
    x_values = vertices[:, 0]
    y_values = vertices[:, 1]
    # Same arrays as np.roll(values, -1), without its per-call overhead (hot path).
    return 0.5 * abs(
        float(
            np.dot(x_values, np.concatenate((y_values[1:], y_values[:1])))
            - np.dot(y_values, np.concatenate((x_values[1:], x_values[:1])))
        )
    )


def _raw_fragment(
    source_cell_id: int,
    segment_index: int,
    vertices: np.ndarray,
    resistivity: np.ndarray,
    tolerance: float,
) -> tuple[int, np.ndarray, tuple[int, float, bool], float] | None:
    vertices = np.asarray(vertices, dtype=float)
    area = _polygon_area(vertices)
    if vertices.shape[0] < 3 or area <= max(tolerance * tolerance, 1.0e-18):
        return None
    cross = (vertices[1, 0] - vertices[0, 0]) * (vertices[2, 1] - vertices[1, 1]) - (
        vertices[1, 1] - vertices[0, 1]
    ) * (vertices[2, 0] - vertices[1, 0])
    if cross < 0.0:
        vertices = vertices[::-1]
        area = _polygon_area(vertices)
    rho = float(resistivity[source_cell_id])
    owner = (
        int(source_cell_id),
        rho,
        bool(np.isfinite(rho) and rho >= AIR_RESISTIVITY_MIN),
    )
    return int(segment_index), vertices, owner, area


def _cell_points(state: _CanonicalCache, cell_ids: list[int]) -> np.ndarray:
    ids = np.asarray(cell_ids, dtype=np.int64)
    point_count = 4 if state.cell_type == vtk.VTK_TETRA else 8
    starts = state.offsets[ids]
    sizes = state.offsets[ids + 1] - starts
    if not np.all(sizes == point_count):
        raise ValueError(message_text("sections.profile_connectivity", source_locale="en"))
    connectivity_indices = starts[:, None] + np.arange(point_count)
    return state.points[state.connectivity[connectivity_indices]]


def _direct_edge_fragments(
    state: _CanonicalCache,
    cell_ids: list[int],
    frame: dict[str, Any],
    segment_index: int,
    min_z: float,
    max_z: float,
    tolerance: float,
) -> list[tuple[int, np.ndarray, tuple[int, float, bool], float]]:
    if not cell_ids:
        return []
    points_by_cell = _cell_points(state, cell_ids)
    origin = np.asarray([*frame["start"], 0.0])
    signed_by_cell = (points_by_cell - origin) @ frame["normal"]
    edges = _TETRA_EDGES if state.cell_type == vtk.VTK_TETRA else _HEXA_EDGES
    fragments = []
    for cell_id, points, signed in zip(cell_ids, points_by_cell, signed_by_cell):
        intersections = [points[index] for index in np.flatnonzero(np.abs(signed) <= tolerance)]
        for left, right in edges:
            if signed[left] * signed[right] < -(tolerance * tolerance):
                ratio = signed[left] / (signed[left] - signed[right])
                intersections.append(points[left] + ratio * (points[right] - points[left]))
        unique: list[np.ndarray] = []
        tolerance_squared = tolerance * tolerance
        for point in intersections:
            for kept in unique:
                delta = point - kept
                if float(delta @ delta) <= tolerance_squared:
                    break
            else:
                unique.append(point)
        if len(unique) < 3:
            continue
        points_on_plane = np.asarray(unique)
        local = np.column_stack(
            (
                (points_on_plane[:, :2] - frame["start"]) @ frame["tangent"]
                + frame["offset"],
                points_on_plane[:, 2],
            )
        )
        center = np.mean(local, axis=0)
        order = np.argsort(np.arctan2(local[:, 1] - center[1], local[:, 0] - center[0]))
        local = _clip_rectangle(
            local[order],
            frame["offset"],
            frame["offset"] + frame["length"],
            min_z,
            max_z,
            tolerance,
        )
        fragment = _raw_fragment(
            cell_id, segment_index, local, state.resistivity, tolerance
        )
        if fragment is not None:
            fragments.append(fragment)
    return fragments


def _extract_cells(dataset, cell_ids: list[int]):
    ids = vtk.vtkIdList()
    for cell_id in cell_ids:
        ids.InsertNextId(cell_id)
    extract = vtk.vtkExtractCells()
    extract.SetInputData(dataset)
    extract.SetCellList(ids)
    extract.Update()
    output = vtk.vtkUnstructuredGrid()
    output.ShallowCopy(extract.GetOutput())
    return output


def _cutter_fragments(
    state: _CanonicalCache,
    cell_ids: list[int],
    frame: dict[str, Any],
    segment_index: int,
    min_z: float,
    max_z: float,
    tolerance: float,
) -> list[tuple[int, np.ndarray, tuple[int, float, bool], float]]:
    if not cell_ids:
        return []
    subset = _extract_cells(state.prepared_dataset, cell_ids)
    plane = vtk.vtkPlane()
    plane.SetOrigin(*frame["start"], 0.0)
    plane.SetNormal(frame["normal"])
    cutter = vtk.vtkCutter()
    cutter.SetInputData(subset)
    cutter.SetCutFunction(plane)
    cutter.SetValue(0, 0.0)
    cutter.GenerateCutScalarsOff()
    cutter.GenerateTrianglesOff()
    cutter.Update()
    output = cutter.GetOutput()
    source_ids = output.GetCellData().GetArray("source_cell_id")
    if source_ids is None:
        raise RuntimeError(message_text("sections.profile_cut_id_missing", source_locale="en"))

    fragments = []
    for output_id in range(output.GetNumberOfCells()):
        cell = output.GetCell(output_id)
        if cell.GetNumberOfPoints() < 3:
            continue
        source_cell_id = int(round(source_ids.GetTuple1(output_id)))
        if not 0 <= source_cell_id < state.resistivity.size:
            raise RuntimeError(message_text("sections.profile_cut_id_invalid", source_locale="en"))
        points = np.asarray(
            [cell.GetPoints().GetPoint(index) for index in range(cell.GetNumberOfPoints())]
        )
        local = np.column_stack(
            (
                (points[:, :2] - frame["start"]) @ frame["tangent"] + frame["offset"],
                points[:, 2],
            )
        )
        local = _clip_rectangle(
            local,
            frame["offset"],
            frame["offset"] + frame["length"],
            min_z,
            max_z,
            tolerance,
        )
        fragment = _raw_fragment(
            source_cell_id, segment_index, local, state.resistivity, tolerance
        )
        if fragment is not None:
            fragments.append(fragment)
    return fragments


def _geometry_key(segment_index: int, vertices: np.ndarray, tolerance: float) -> tuple[Any, ...]:
    quantized = np.rint(vertices / tolerance).astype(np.int64)
    order = np.lexsort((quantized[:, 1], quantized[:, 0]))
    return int(segment_index), tuple(map(tuple, quantized[order]))


def _pack_fragments(
    profile: np.ndarray,
    raw_fragments: list[tuple[Any, ...]],
    tolerance: float,
    diagnostics: dict[str, Any],
) -> CanonicalProfileSlice:
    grouped: dict[tuple[Any, ...], dict[str, Any]] = {}
    for fragment in raw_fragments:
        segment_index, vertices, owner = fragment[:3]
        area = fragment[3] if len(fragment) == 4 else _polygon_area(vertices)
        key = _geometry_key(segment_index, vertices, tolerance)
        group = grouped.setdefault(
            key,
            {
                "segment_index": segment_index,
                "vertices": vertices,
                "area": area,
                "owners": {},
            },
        )
        group["owners"][owner[0]] = owner
    for group in grouped.values():
        vertices = group["vertices"]
        group["bounds"] = (
            np.min(vertices[:, 0]),
            np.max(vertices[:, 0]),
            np.min(vertices[:, 1]),
            np.max(vertices[:, 1]),
        )
    groups = sorted(
        grouped.values(),
        key=lambda item: (
            item["segment_index"],
            float(item["bounds"][0]),
            float(item["bounds"][2]),
            tuple(sorted(item["owners"])),
        ),
    )

    vertex_offsets = np.zeros(len(groups) + 1, dtype=np.int64)
    ownership_offsets = np.zeros(len(groups) + 1, dtype=np.int64)
    if groups:
        vertex_offsets[1:] = np.cumsum([len(item["vertices"]) for item in groups])
        ownership_offsets[1:] = np.cumsum([len(item["owners"]) for item in groups])
        vertices = np.concatenate([item["vertices"] for item in groups])
    else:
        vertices = np.empty((0, 2), dtype=float)
    segment_indices = np.asarray([item["segment_index"] for item in groups], dtype=np.int32)
    bounds = np.asarray([item["bounds"] for item in groups], dtype=float).reshape((-1, 4))
    areas = np.asarray([item["area"] for item in groups], dtype=float)
    owners = [
        owner
        for item in groups
        for owner in sorted(item["owners"].values(), key=lambda value: value[0])
    ]
    source_cell_ids = np.asarray([owner[0] for owner in owners], dtype=np.int64)
    rho = np.asarray([owner[1] for owner in owners], dtype=float)
    is_air = np.asarray([owner[2] for owner in owners], dtype=bool)
    packed = CanonicalProfileSlice(
        profile_vertices=_readonly(profile, float),
        vertices=_readonly(vertices, float),
        vertex_offsets=_readonly(vertex_offsets, np.int64),
        profile_segment_indices=_readonly(segment_indices, np.int32),
        bounds=_readonly(bounds, float),
        areas=_readonly(areas, float),
        ownership_offsets=_readonly(ownership_offsets, np.int64),
        source_cell_ids=_readonly(source_cell_ids, np.int64),
        rho=_readonly(rho, float),
        is_air=_readonly(is_air, bool),
        diagnostics=diagnostics,
    )
    diagnostics["fragments"] = packed.fragment_count
    diagnostics["ownership_records"] = packed.ownership_count
    return packed


def _update_summary_diagnostics(canonical: CanonicalProfileSlice) -> None:
    source_ids = canonical.source_cell_ids
    canonical.diagnostics["distinct_source_cells"] = int(np.unique(source_ids).size)
    canonical.diagnostics["cell_segment_visits"] = len(
        {
            (int(canonical.profile_segment_indices[fragment_index]), int(source_id))
            for fragment_index in range(canonical.fragment_count)
            for source_id in source_ids[
                canonical.ownership_offsets[fragment_index]
                : canonical.ownership_offsets[fragment_index + 1]
            ]
        }
    )
    canonical.diagnostics["earth_ownership_records"] = int(
        np.count_nonzero(~canonical.is_air)
    )
    canonical.diagnostics["air_ownership_records"] = int(
        np.count_nonzero(canonical.is_air)
    )


def _build_canonical_profile_slice(
    state: _CanonicalCache, profile: np.ndarray
) -> CanonicalProfileSlice:
    dataset = state.prepared_dataset
    min_z, max_z = state.min_z, state.max_z
    tolerance = _tolerance(dataset)
    raw_fragments = []
    segment_metrics = []
    offset = 0.0
    for segment_index in range(profile.shape[0] - 1):
        frame = _segment_frame(profile, segment_index, offset)
        candidates, plane_candidates = _finite_plane_candidates(
            state, frame, min_z, max_z, tolerance
        )
        supplements = 0
        if state.cell_type == vtk.VTK_TETRA:
            fragments = _direct_edge_fragments(
                state, candidates, frame, segment_index, min_z, max_z, tolerance
            )
        else:
            fragments = _cutter_fragments(
                state, candidates, frame, segment_index, min_z, max_z, tolerance
            )
            cutter_visits = {(item[0], item[2][0]) for item in fragments}
            direct = _direct_edge_fragments(
                state, candidates, frame, segment_index, min_z, max_z, tolerance
            )
            missing = [item for item in direct if (item[0], item[2][0]) not in cutter_visits]
            supplements = len(missing)
            fragments.extend(missing)
        raw_fragments.extend(fragments)
        segment_metrics.append(
            {
                "segment_index": segment_index,
                "chainage_offset": offset,
                "length": frame["length"],
                "plane_candidates": plane_candidates,
                "finite_candidates": len(candidates),
                "raw_fragments": len(fragments),
                "direct_boundary_supplements": supplements,
            }
        )
        offset += frame["length"]
    diagnostics = {
        "algorithm_version": _ALGORITHM_VERSION,
        "cell_type": "tetra" if state.cell_type == vtk.VTK_TETRA else "hexa",
        "z_range": (min_z, max_z),
        "segments": segment_metrics,
    }
    packed = _pack_fragments(profile, raw_fragments, tolerance, diagnostics)
    _update_summary_diagnostics(packed)
    return packed


def build_unstructured_canonical_profile_slice(
    dataset, profile_vertices: Any
) -> CanonicalProfileSlice:
    profile = _normalize_profile(profile_vertices)
    state = _prepare_dataset(dataset, _dataset_cache_key(dataset))
    return _build_canonical_profile_slice(state, profile)


def get_unstructured_canonical_profile_slice(
    dataset, profile_vertices: Any
) -> CanonicalProfileSlice:
    global _canonical_cache
    profile = _normalize_profile(profile_vertices)
    dataset_key = _dataset_cache_key(dataset)
    slice_key = (dataset_key, profile.shape, profile.tobytes())
    with _cache_lock:
        if _canonical_cache is None or _canonical_cache.dataset_key != dataset_key:
            _canonical_cache = _prepare_dataset(dataset, dataset_key)
        if (
            _canonical_cache.slice_key == slice_key
            and _canonical_cache.canonical_slice is not None
        ):
            return _canonical_cache.canonical_slice
        canonical = _build_canonical_profile_slice(_canonical_cache, profile)
        _canonical_cache.slice_key = slice_key
        _canonical_cache.canonical_slice = canonical
        return canonical


def clip_canonical_profile_slice_to_depth(
    canonical: CanonicalProfileSlice, max_depth: float
) -> CanonicalProfileSlice:
    depth = float(max_depth)
    if not np.isfinite(depth):
        raise ValueError(message_text("sections.depth_finite", source_locale="en"))
    z_range = canonical.diagnostics.get("z_range", (0.0, depth))
    scale = max(abs(float(z_range[0])), abs(float(z_range[1])), 1.0)
    tolerance = max(scale * 1.0e-11, 1.0e-10)
    raw_fragments = []
    for fragment_index in range(canonical.fragment_count):
        start = canonical.vertex_offsets[fragment_index]
        end = canonical.vertex_offsets[fragment_index + 1]
        vertices = canonical.vertices[start:end]
        if canonical.bounds[fragment_index, 2] > depth + tolerance:
            continue
        if canonical.bounds[fragment_index, 3] > depth:
            vertices = _clip_half_plane(vertices, 1, depth, False, tolerance)
        vertices = _deduplicate_loop(np.asarray(vertices, dtype=float), tolerance)
        if (
            vertices.shape[0] < 3
            or _polygon_area(vertices) <= max(tolerance * tolerance, 1.0e-18)
        ):
            continue
        cross = (vertices[1, 0] - vertices[0, 0]) * (
            vertices[2, 1] - vertices[1, 1]
        ) - (vertices[1, 1] - vertices[0, 1]) * (
            vertices[2, 0] - vertices[1, 0]
        )
        if cross < 0.0:
            vertices = vertices[::-1]
        owner_start = canonical.ownership_offsets[fragment_index]
        owner_end = canonical.ownership_offsets[fragment_index + 1]
        for owner_index in range(owner_start, owner_end):
            owner = (
                int(canonical.source_cell_ids[owner_index]),
                float(canonical.rho[owner_index]),
                bool(canonical.is_air[owner_index]),
            )
            raw_fragments.append(
                (
                    int(canonical.profile_segment_indices[fragment_index]),
                    vertices,
                    owner,
                )
            )
    diagnostics = dict(canonical.diagnostics)
    diagnostics["clipped_max_depth"] = depth
    clipped = _pack_fragments(
        canonical.profile_vertices, raw_fragments, tolerance, diagnostics
    )
    _update_summary_diagnostics(clipped)
    return clipped


def clear_unstructured_canonical_profile_cache() -> None:
    global _canonical_cache
    with _cache_lock:
        _canonical_cache = None


def _display_values(
    canonical: CanonicalProfileSlice, hide_air_cells: bool
) -> np.ndarray:
    if canonical.fragment_count == 0:
        return np.empty(0, dtype=float)
    active = np.isfinite(canonical.rho) & (canonical.rho > 0.0)
    if hide_air_cells:
        active &= ~canonical.is_air
    logs = np.zeros(canonical.ownership_count, dtype=float)
    np.log10(canonical.rho, out=logs, where=active)
    offsets = canonical.ownership_offsets[:-1]
    sums = np.add.reduceat(logs, offsets)
    counts = np.add.reduceat(active.astype(np.int32), offsets)
    values = np.full(canonical.fragment_count, np.nan, dtype=float)
    np.divide(sums, counts, out=values, where=counts > 0)
    return values


def _visible_fragment_geometry(
    canonical: CanonicalProfileSlice,
    fragment_indices: np.ndarray,
    *,
    s_min: float,
    s_max: float,
    z_min: float,
    z_max: float,
    tolerance: float,
) -> tuple[np.ndarray, dict[int, np.ndarray], int]:
    clipped: dict[int, np.ndarray] = {}
    kept = []
    clipped_count = 0
    for fragment_index in fragment_indices:
        bounds = canonical.bounds[fragment_index]
        if (
            bounds[0] >= s_min - tolerance
            and bounds[1] <= s_max + tolerance
            and bounds[2] >= z_min - tolerance
            and bounds[3] <= z_max + tolerance
        ):
            kept.append(int(fragment_index))
            continue
        start = canonical.vertex_offsets[fragment_index]
        end = canonical.vertex_offsets[fragment_index + 1]
        vertices = _clip_rectangle(
            canonical.vertices[start:end],
            s_min,
            s_max,
            z_min,
            z_max,
            tolerance,
        )
        if vertices.shape[0] < 3 or _polygon_area(vertices) <= tolerance * tolerance:
            continue
        index = int(fragment_index)
        clipped[index] = vertices
        kept.append(index)
        clipped_count += 1
    return np.asarray(kept, dtype=np.int64), clipped, clipped_count


def _rasterize_fragment_masks(
    canonical: CanonicalProfileSlice,
    fragment_indices: np.ndarray,
    clipped: dict[int, np.ndarray],
    values: np.ndarray,
    *,
    s_min: float,
    z_min: float,
    pixel_width: float,
    pixel_height: float,
    width_px: int,
    height_px: int,
) -> tuple[np.ndarray, np.ndarray, int]:
    from PIL import Image, ImageDraw

    supersampling = _DISPLAY_RASTER_SUPERSAMPLING
    high_width = width_px * supersampling
    high_height = height_px * supersampling
    subpixel_area = pixel_width * pixel_height / (supersampling * supersampling)
    id_values = np.full(fragment_indices.size + 1, np.nan, dtype=float)
    polygons: list[tuple[int, np.ndarray]] = []
    fallback: list[tuple[int, np.ndarray, float]] = []
    offsets = canonical.vertex_offsets
    counts = np.diff(offsets)
    if canonical.fragment_count:
        canonical_areas = canonical.areas
        transformed_vertices = np.column_stack(
            (
                (canonical.vertices[:, 0] - s_min) / pixel_width * supersampling,
                (canonical.vertices[:, 1] - z_min) / pixel_height * supersampling,
            )
        )
        centroids = np.add.reduceat(transformed_vertices, offsets[:-1], axis=0)
        centroids /= counts[:, None]
        transformed_vertices += (
            np.sign(np.repeat(centroids, counts, axis=0) - transformed_vertices)
            * 1.0e-7
        )
    else:
        canonical_areas = np.empty(0, dtype=float)
        transformed_vertices = np.empty((0, 2), dtype=float)
    for raster_id, fragment_index in enumerate(fragment_indices, start=1):
        index = int(fragment_index)
        id_values[raster_id] = values[index]
        vertices = clipped.get(index)
        if vertices is None:
            start = offsets[index]
            end = offsets[index + 1]
            vertices = canonical.vertices[start:end]
            area = canonical_areas[index]
            transformed = transformed_vertices[start:end]
        else:
            area = _polygon_area(vertices)
            transformed = np.column_stack(
                (
                    (vertices[:, 0] - s_min) / pixel_width * supersampling,
                    (vertices[:, 1] - z_min) / pixel_height * supersampling,
                )
            )
            transformed += (
                np.sign(np.mean(transformed, axis=0) - transformed) * 1.0e-7
            )
        if area <= 0.0:
            continue
        if area < subpixel_area:
            fallback.append((raster_id, vertices, area))
            continue
        polygons.append((raster_id, transformed))

    def draw(order) -> np.ndarray:
        image = Image.new("I", (high_width, high_height), 0)
        painter = ImageDraw.Draw(image)
        for raster_id, transformed in order:
            painter.polygon([tuple(point) for point in transformed], fill=raster_id)
        return np.asarray(image)

    forward = draw(polygons)
    reverse = draw(reversed(polygons))
    forward_active = forward > 0
    reverse_active = reverse > 0
    active = forward_active | reverse_active
    sample_values = np.zeros(forward.shape, dtype=float)
    sample_values[forward_active] = id_values[forward[forward_active]]
    only_reverse = reverse_active & ~forward_active
    sample_values[only_reverse] = id_values[reverse[only_reverse]]
    disagreement = forward_active & reverse_active & (forward != reverse)
    sample_values[disagreement] = 0.5 * (
        id_values[forward[disagreement]] + id_values[reverse[disagreement]]
    )
    low_shape = (height_px, supersampling, width_px, supersampling)
    numerator = sample_values.reshape(low_shape).sum(axis=(1, 3))
    denominator = active.reshape(low_shape).sum(axis=(1, 3)).astype(float)

    seen = np.zeros(fragment_indices.size + 1, dtype=bool)
    seen[np.unique(forward)] = True
    seen[np.unique(reverse)] = True
    fallback.extend(
        (
            raster_id,
            np.column_stack(
                (
                    s_min + transformed[:, 0] / supersampling * pixel_width,
                    z_min + transformed[:, 1] / supersampling * pixel_height,
                )
            ),
            subpixel_area,
        )
        for raster_id, transformed in polygons
        if not seen[raster_id]
    )
    for raster_id, vertices, area in fallback:
        center = np.mean(vertices, axis=0)
        x_index = min(width_px - 1, max(0, int((center[0] - s_min) / pixel_width)))
        y_index = min(height_px - 1, max(0, int((center[1] - z_min) / pixel_height)))
        weight = min(area / subpixel_area, 1.0)
        denominator[y_index, x_index] += weight
        numerator[y_index, x_index] += weight * id_values[raster_id]
        seen[raster_id] = True
    return numerator.ravel(), denominator.ravel(), int(np.count_nonzero(seen[1:]))


def rasterize_canonical_profile_slice(
    canonical: CanonicalProfileSlice,
    *,
    s_min: float,
    s_max: float,
    z_min: float,
    z_max: float,
    width_px: int,
    height_px: int,
    hide_air_cells: bool,
) -> CanonicalProfileRaster:
    bounds = np.asarray([s_min, s_max, z_min, z_max], dtype=float)
    if not np.all(np.isfinite(bounds)) or s_min >= s_max or z_min >= z_max:
        raise ValueError(message_text("sections.view_bounds", source_locale="en"))
    if (
        not isinstance(width_px, (int, np.integer))
        or not isinstance(height_px, (int, np.integer))
        or isinstance(width_px, (bool, np.bool_))
        or isinstance(height_px, (bool, np.bool_))
        or width_px <= 0
        or height_px <= 0
    ):
        raise ValueError(message_text("sections.raster_dimensions", source_locale="en"))
    width = int(width_px)
    height = int(height_px)
    pixel_width = (float(s_max) - float(s_min)) / width
    pixel_height = (float(z_max) - float(z_min)) / height
    tolerance = max(pixel_width, pixel_height) * 1.0e-10

    values = _display_values(canonical, bool(hide_air_cells))
    if canonical.fragment_count:
        visible_mask = (
            (canonical.bounds[:, 1] >= s_min)
            & (canonical.bounds[:, 0] <= s_max)
            & (canonical.bounds[:, 3] >= z_min)
            & (canonical.bounds[:, 2] <= z_max)
            & np.isfinite(values)
        )
        bounds_visible = np.flatnonzero(visible_mask)
    else:
        bounds_visible = np.empty(0, dtype=np.int64)

    visible, clipped, clipped_count = _visible_fragment_geometry(
        canonical,
        bounds_visible,
        s_min=float(s_min),
        s_max=float(s_max),
        z_min=float(z_min),
        z_max=float(z_max),
        tolerance=tolerance,
    )

    numerator, denominator, contributing = _rasterize_fragment_masks(
        canonical,
        visible,
        clipped,
        values,
        s_min=float(s_min),
        z_min=float(z_min),
        pixel_width=pixel_width,
        pixel_height=pixel_height,
        width_px=width,
        height_px=height,
    )

    raster = np.full(width * height, np.nan, dtype=float)
    np.divide(numerator, denominator, out=raster, where=denominator > 0.0)
    raster = _readonly(raster.reshape((height, width)), float)
    chainage_edges = _readonly(np.linspace(s_min, s_max, width + 1), float)
    depth_edges = _readonly(np.linspace(z_min, z_max, height + 1), float)
    diagnostics = {
        "width_px": width,
        "height_px": height,
        "supersampling": _DISPLAY_RASTER_SUPERSAMPLING,
        "bounds_filtered_fragments": int(bounds_visible.size),
        "visible_fragments": int(visible.size),
        "clipped_fragments": clipped_count,
        "contributing_fragments": int(contributing),
        "nan_fraction": float(np.count_nonzero(~np.isfinite(raster)) / raster.size),
    }
    return CanonicalProfileRaster(
        log10_rho=raster,
        chainage_edges=chainage_edges,
        depth_edges=depth_edges,
        diagnostics=diagnostics,
    )
