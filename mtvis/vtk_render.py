import functools
import math

import numpy as np

from mtvis.i18n import message, message_text
from mtvis.visualization_i18n import bound_text


AIR_RESISTIVITY_MIN = 1.0e8
DEFAULT_RESISTIVITY_COLOR_RANGE = np.array([1.0, 10000.0], dtype=float)
MIN_POSITIVE_RESISTIVITY = 1.0e-12


def _air_resistivity_mask(values: np.ndarray) -> np.ndarray:
    return np.asarray(values, dtype=float) >= AIR_RESISTIVITY_MIN


def _default_resistivity_color_range() -> np.ndarray:
    return DEFAULT_RESISTIVITY_COLOR_RANGE.copy()


def _clean_resistivity_values(values, *, exclude_air: bool = True) -> np.ndarray:
    resistivity_data = np.asarray(values, dtype=float).ravel()
    valid_mask = (
        np.isfinite(resistivity_data)
        & (resistivity_data > 0.0)
    )
    if exclude_air:
        valid_mask &= ~_air_resistivity_mask(resistivity_data)
    return resistivity_data[valid_mask]


def _coerce_resistivity_color_range(color_range, raw_values) -> list[float]:
    fallback_values = _clean_resistivity_values(raw_values)
    if fallback_values.size > 0:
        fallback_min = float(np.nanmin(fallback_values))
        fallback_max = float(np.nanmax(fallback_values))
        if fallback_max <= fallback_min:
            fallback_max = fallback_min * 10.0
        fallback = [fallback_min, fallback_max]
    else:
        fallback = _default_resistivity_color_range().tolist()

    try:
        if color_range is None or len(color_range) != 2:
            return fallback
    except TypeError:
        return fallback

    try:
        color_min = float(color_range[0])
        color_max = float(color_range[1])
    except (TypeError, ValueError):
        return fallback

    if (
        not np.isfinite(color_min)
        or not np.isfinite(color_max)
        or color_min <= 0.0
        or color_max <= color_min
    ):
        return fallback
    return [color_min, color_max]


def _format_resistivity_tick(value: float) -> str:
    number = float(value)
    if not math.isfinite(number):
        return ""
    magnitude = abs(number)
    if magnitude >= 1.0:
        if math.isclose(number, round(number), rel_tol=0.0, abs_tol=1e-9):
            return f"{int(round(number))}"
        return f"{number:.3g}"

    if magnitude == 0.0:
        return "0"
    decimals = max(1, int(math.ceil(-math.log10(magnitude))) + 1)
    return f"{number:.{decimals}f}".rstrip("0").rstrip(".")


def _nice_resistivity_colorbar_ticks(
    data_min: float,
    data_max: float,
    *,
    max_ticks: int = 6,
) -> list[float]:
    if data_min <= 0.0 or data_max <= data_min:
        return []

    log_min = math.log10(data_min)
    log_max = math.log10(data_max)
    endpoint_gap = 0.12
    first_decade = math.ceil(log_min)
    last_decade = math.floor(log_max)
    decade_ticks = [10.0 ** exp for exp in range(first_decade, last_decade + 1)]

    if len(decade_ticks) >= 3:
        internal_ticks = decade_ticks
    else:
        first_exp = math.floor(log_min)
        last_exp = math.ceil(log_max)
        internal_ticks = []
        for exp in range(first_exp, last_exp + 1):
            scale = 10.0 ** exp
            for mantissa in (1.0, 2.0, 5.0):
                tick = mantissa * scale
                if data_min <= tick <= data_max:
                    internal_ticks.append(tick)

    filtered_internal_ticks = []
    for tick in internal_ticks:
        if math.isclose(tick, data_min, rel_tol=1e-12, abs_tol=0.0):
            continue
        if math.isclose(tick, data_max, rel_tol=1e-12, abs_tol=0.0):
            continue
        tick_log = math.log10(tick)
        if tick_log - log_min < endpoint_gap:
            continue
        if log_max - tick_log < endpoint_gap:
            continue
        filtered_internal_ticks.append(tick)

    ticks = [data_min, *filtered_internal_ticks, data_max]
    if len(ticks) <= max_ticks:
        return ticks

    keep_internal_count = max(max_ticks - 2, 0)
    if keep_internal_count == 0:
        return [data_min, data_max]
    target_logs = np.linspace(log_min, log_max, max_ticks)[1:-1]
    selected_internal = []
    for target_log in target_logs:
        remaining_ticks = [
            tick
            for tick in filtered_internal_ticks
            if tick not in selected_internal
        ]
        if not remaining_ticks:
            break
        selected_internal.append(
            min(
                remaining_ticks,
                key=lambda tick: abs(math.log10(tick) - float(target_log)),
            )
        )
    selected_internal.sort()
    return [data_min, *selected_internal, data_max]


def get_scalar_field_names(dataset):
    field_names = []
    point_data = dataset.GetPointData()
    for i in range(point_data.GetNumberOfArrays()):
        array_name = point_data.GetArrayName(i)
        if array_name:
            field_names.append(("Point", array_name))

    cell_data = dataset.GetCellData()
    for i in range(cell_data.GetNumberOfArrays()):
        array_name = cell_data.GetArrayName(i)
        if array_name:
            field_names.append(("Cell", array_name))
    return field_names


def extract_clean_resistivity_values(dataset):
    resistivity_array = dataset.GetCellData().GetScalars("resistivity")
    if resistivity_array is None:
        resistivity_array = dataset.GetCellData().GetScalars()
        if resistivity_array is None:
            resistivity_array = dataset.GetPointData().GetScalars()

    if resistivity_array is None or not hasattr(resistivity_array, "GetNumberOfTuples"):
        return _default_resistivity_color_range()

    resistivity_data = np.array(
        [
            resistivity_array.GetValue(i)
            for i in range(resistivity_array.GetNumberOfTuples())
        ]
    )
    clean_values = _clean_resistivity_values(resistivity_data)
    if len(clean_values) == 0:
        return _default_resistivity_color_range()
    return clean_values


def _nice_step(raw_step: float) -> float:
    if not math.isfinite(raw_step) or raw_step <= 0.0:
        return 1.0

    exponent = math.floor(math.log10(raw_step))
    fraction = raw_step / (10**exponent)

    if fraction < 1.5:
        nice_fraction = 1.0
    elif fraction < 3.0:
        nice_fraction = 2.0
    elif fraction < 7.0:
        nice_fraction = 5.0
    else:
        nice_fraction = 10.0

    return nice_fraction * (10**exponent)


def compute_auto_axes_style(
    bounds: tuple[float, float, float, float, float, float],
    target_major_ticks: int = 6,
) -> dict[str, float | int]:
    xmin, xmax, ymin, ymax, zmin, zmax = [float(value) for value in bounds]
    span_x = max(abs(xmax - xmin), 1e-9)
    span_y = max(abs(ymax - ymin), 1e-9)
    span_z = max(abs(zmax - zmin), 1e-9)
    max_span = max(span_x, span_y, span_z)

    major_tick_spacing_x = _nice_step(span_x / max(target_major_ticks, 1))
    major_tick_spacing_y = _nice_step(span_y / max(target_major_ticks, 1))
    major_tick_spacing_z = _nice_step(span_z / max(target_major_ticks, 1))

    major_tick_counts = [
        max(2, int(math.floor(span_x / major_tick_spacing_x)) + 1),
        max(2, int(math.floor(span_y / major_tick_spacing_y)) + 1),
        max(2, int(math.floor(span_z / major_tick_spacing_z)) + 1),
    ]

    tick_length = min(max(max_span * 0.012, 0.5), 24.0)
    label_scale = min(max(max_span * 0.010, 0.5), 28.0)
    number_scale = min(max(label_scale * 0.58, 0.5), 14.0)
    label_offset = min(max(max_span * 0.10, tick_length * 5), 90.0)
    number_offset = min(max(label_offset * 0.65, tick_length * 2), 45.0)
    tick_number_reduction = max(1, int(math.ceil(max(major_tick_counts) / 5.0)))

    return {
        "major_tick_spacing_x": major_tick_spacing_x,
        "major_tick_spacing_y": major_tick_spacing_y,
        "major_tick_spacing_z": major_tick_spacing_z,
        "tick_length": tick_length,
        "label_scale": label_scale,
        "number_scale": number_scale,
        "label_offset": label_offset,
        "number_offset": number_offset,
        "tick_number_reduction": tick_number_reduction,
    }


def _positive_override(value, fallback):
    try:
        numeric_value = float(value)
    except (TypeError, ValueError):
        return fallback
    if not np.isfinite(numeric_value) or numeric_value <= 0.0:
        return fallback
    return numeric_value


_DEFAULT_PUBLICATION_AXIS_EDGES = {
    "x_edges": ["front_bottom"],
    "y_edges": ["left_bottom"],
    "z_edges": ["back_left"],
}
_DEFAULT_PUBLICATION_AXIS_LABELS = ["Y, km", "X, km", "Z, km"]

AXES_MODE_LEGACY = "legacy"
AXES_MODE_NATIVE = "native"
AXES_MODE_FACING = "facing"
AXES_MODE_OFF = "off"
AXES_MODES = (AXES_MODE_LEGACY, AXES_MODE_FACING, AXES_MODE_NATIVE, AXES_MODE_OFF)
# These modes render in a north/east/down frame. It is right-handed with Z down,
# so the map is not mirrored and scene coordinates equal the displayed
# X=north, Y=east, Z=depth values that the axes print.
_NORTH_EAST_DOWN_AXES_MODES = {AXES_MODE_NATIVE, AXES_MODE_FACING, AXES_MODE_OFF}
_NORTH_EAST_DOWN_AXIS_TITLES = ["X, km", "Y, km", "Z, km"]
MODEL_SURFACE_REPRESENTATION_ID = "vtk-model-surface"
# (frame and tick color, grid color). WebGL draws every line 1 px wide, so the
# tone is the only way to make the axes look lighter.
AXES_LINE_TONES = {
    "light": ([0.4, 0.4, 0.4], [0.82, 0.82, 0.82]),
    "dark": ([0.0, 0.0, 0.0], [0.6, 0.6, 0.6]),
}
DEFAULT_AXES_LINE_TONE = "dark"
# Grid lines on a wall coincide with the model's outer faces and cell edges and
# z-fight with them (dashed grey/black lines); they are moved this share of the
# box diagonal outward from the wall.
_GRID_WALL_OFFSET_PER_DIAGONAL = 1e-3


def axes_line_colors(tone) -> tuple[list, list]:
    return AXES_LINE_TONES.get(tone, AXES_LINE_TONES[DEFAULT_AXES_LINE_TONE])


def normalize_axes_mode(axes_mode) -> str:
    return axes_mode if axes_mode in AXES_MODES else AXES_MODE_FACING


# Start camera corners: (north sign, east sign) of the camera offset.
VIEW_CORNERS = {
    "south_west": (-1.0, -1.0),
    "south_east": (-1.0, 1.0),
    "north_east": (1.0, 1.0),
    "north_west": (1.0, -1.0),
}
DEFAULT_VIEW_CORNER = "south_west"


def normalize_view_corner(view_corner) -> str:
    return view_corner if view_corner in VIEW_CORNERS else DEFAULT_VIEW_CORNER


def compute_start_camera(
    bounds,
    *,
    north_east_down: bool = False,
    view_corner: str = DEFAULT_VIEW_CORNER,
) -> tuple[list[float], list[float]]:
    """Start camera in scene coordinates for (east, north, depth) model bounds.

    The view is from above and from `view_corner`, mostly from its north or
    south side. dash_vtk pairs the position with focal point [0, 0, 0] and
    then resets the camera to the scene bounds.
    """
    xmin, xmax, ymin, ymax, zmin, zmax = [float(value) for value in bounds]
    x_span = max(xmax - xmin, 1.0)
    y_span = max(ymax - ymin, 1.0)
    z_span = max(zmax - zmin, 1.0)
    horizontal_span = max(x_span, y_span)
    center_x = 0.5 * (xmin + xmax)
    center_y = 0.5 * (ymin + ymax)
    height = zmin - 0.35 * max(horizontal_span, z_span)
    north_sign, east_sign = VIEW_CORNERS[normalize_view_corner(view_corner)]
    north = center_y + north_sign * 1.1 * y_span
    east = center_x + east_sign * 0.4 * x_span

    if north_east_down:
        camera_position = [north, east, height]
    else:
        # The mirrored east axis puts west at +X in scene coordinates.
        camera_position = [2.0 * center_x - east, north, height]
    return camera_position, [0.0, 0.0, -1.0]


def _native_cube_axes_props(enabled: bool, style: dict | None) -> dict:
    """GeometryRepresentation props for the built-in vtk.js cube axes."""
    if not enabled:
        return {"showCubeAxes": False}
    style = style or {}
    title_size = _coerce_float_setting(style.get("title_font_size"), 11.0, 6.0, 72.0)
    tick_size = _coerce_float_setting(style.get("tick_font_size"), 11.0, 6.0, 72.0)
    text_style = {
        "fontColor": "black",
        "fontStyle": "normal",
        "fontFamily": "Helvetica, Arial, sans-serif",
    }
    return {
        "showCubeAxes": True,
        "cubeAxesStyle": {
            "axisLabels": _NORTH_EAST_DOWN_AXIS_TITLES,
            "gridLines": False,
            "axisTextStyle": {**text_style, "fontSize": title_size},
            "tickTextStyle": {**text_style, "fontSize": tick_size},
            "tickLabelPixelOffset": round(0.9 * tick_size),
            "axisTitlePixelOffset": round(2.7 * tick_size + 0.5 * title_size),
        },
    }


def _format_axis_tick_label(value: float) -> str:
    if math.isclose(float(value), round(float(value)), abs_tol=1e-9):
        return f"{int(round(float(value)))}"
    return f"{float(value):.6g}"


def _apply_axes_style_overrides(
    axes_style: dict,
    *,
    label_scale=None,
    number_scale=None,
    tick_length=None,
    label_offset=None,
    x_tick_spacing=None,
    y_tick_spacing=None,
    z_tick_spacing=None,
) -> dict:
    style = dict(axes_style)
    style["label_scale"] = _positive_override(label_scale, style["label_scale"])
    style["number_scale"] = _positive_override(number_scale, style["number_scale"])
    style["tick_length"] = _positive_override(tick_length, style["tick_length"])
    style["label_offset"] = _positive_override(label_offset, style["label_offset"])
    style["number_offset"] = min(
        max(style["label_offset"] * 0.55, style["tick_length"] * 1.3),
        45.0,
    )
    # Display X is the internal northing/Y axis, display Y is the internal easting/X axis.
    style["major_tick_spacing_y"] = _positive_override(
        x_tick_spacing,
        style["major_tick_spacing_y"],
    )
    style["major_tick_spacing_x"] = _positive_override(
        y_tick_spacing,
        style["major_tick_spacing_x"],
    )
    style["major_tick_spacing_z"] = _positive_override(
        z_tick_spacing,
        style["major_tick_spacing_z"],
    )
    return style


def _normalize_station_marker_shape(marker_shape: str | None) -> str:
    normalized = str(marker_shape or "").strip().lower()
    if normalized in {"sphere", "cube", "cone", "pyramid"}:
        return normalized
    return "sphere"


DEFAULT_STATION_MARKER_SIZE_PERCENT = 0.6
MAX_STATION_MARKER_SIZE_PERCENT = 5.0


def _coerce_station_marker_size_percent(
    marker_size_percent: float | int | None,
    default: float = DEFAULT_STATION_MARKER_SIZE_PERCENT,
) -> float:
    try:
        value = float(marker_size_percent)
    except (TypeError, ValueError):
        value = default
    if not math.isfinite(value):
        value = default
    return min(max(value, 0.05), MAX_STATION_MARKER_SIZE_PERCENT)


def _parse_hex_color_to_rgb(hex_color: str | None) -> list[float]:
    default_rgb = [75 / 255.0, 85 / 255.0, 99 / 255.0]
    if not isinstance(hex_color, str):
        return default_rgb

    normalized = hex_color.strip().lstrip("#")
    if len(normalized) != 6:
        return default_rgb

    try:
        return [
            int(normalized[0:2], 16) / 255.0,
            int(normalized[2:4], 16) / 255.0,
            int(normalized[4:6], 16) / 255.0,
        ]
    except ValueError:
        return default_rgb


def _coerce_float_setting(value, default: float, minimum: float | None = None, maximum: float | None = None) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        result = float(default)
    if not math.isfinite(result):
        result = float(default)
    if minimum is not None:
        result = max(result, float(minimum))
    if maximum is not None:
        result = min(result, float(maximum))
    return result


def _surface_material_property(
    *,
    lighting_enabled: bool,
    ambient,
    diffuse,
    show_edges: bool,
    edge_color,
    color: list[float] | None = None,
) -> dict:
    material = {
        "edgeVisibility": bool(show_edges),
        "edgeColor": _parse_hex_color_to_rgb(edge_color or "#111827"),
        "opacity": 1.0,
        "representation": 2,
        "interpolation": 0,
    }
    if color is not None:
        material["color"] = color

    if not lighting_enabled:
        material.update(
            {
                "ambient": 1.0,
                "diffuse": 0.0,
                "specular": 0.0,
                "lighting": False,
            }
        )
        return material

    material.update(
        {
            "ambient": _coerce_float_setting(ambient, 0.35, 0.0, 1.0),
            "diffuse": _coerce_float_setting(diffuse, 0.75, 0.0, 1.0),
            "specular": 0.0,
            "lighting": True,
        }
    )
    return material


def _station_marker_radius(bounds, size_percent: float) -> float:
    """Marker radius as a percent of the displayed model diagonal.

    The camera is fitted to the model, so this keeps the on-screen marker size
    constant, like the adaptive axes text, whatever the station layout is.
    """
    box = np.asarray(bounds, dtype=float).reshape((3, 2))
    diagonal = float(np.linalg.norm(box[:, 1] - box[:, 0]))
    if not math.isfinite(diagonal) or diagonal <= 0.0:
        diagonal = 1.0
    return diagonal * float(size_percent) / 100.0


def _build_station_marker_source(
    marker_shape: str | None,
    marker_size: float,
) -> tuple[str, dict[str, object]]:
    shape = _normalize_station_marker_shape(marker_shape)
    radius = max(float(marker_size), 1e-6)

    if shape == "cube":
        return (
            "vtkCubeSource",
            {
                "xLength": radius * 2.0,
                "yLength": radius * 2.0,
                "zLength": radius * 2.0,
                "center": [0.0, 0.0, -radius],
            },
        )

    if shape in {"cone", "pyramid"}:
        return (
            "vtkConeSource",
            {
                "height": radius * 2.0,
                "radius": radius,
                "center": [0.0, 0.0, -radius],
                "direction": [0.0, 0.0, 1.0],
                "resolution": 4 if shape == "pyramid" else 24,
                "capping": True,
            },
        )

    return (
        "vtkSphereSource",
        {
            "radius": radius,
            "center": [0.0, 0.0, -radius],
            "thetaResolution": 20,
            "phiResolution": 20,
        },
    )


def _default_station_marker_z(station: np.ndarray, fallback_z: float = 0.0) -> float:
    if station.shape[0] >= 3:
        try:
            z_value = float(station[2])
        except (TypeError, ValueError):
            z_value = fallback_z
        if math.isfinite(z_value):
            return z_value
    return float(fallback_z)


def _cell_index_from_edges(edges: np.ndarray, value: float) -> int:
    if edges.size < 2:
        return 0
    if not math.isfinite(value):
        return 0
    raw_index = int(np.searchsorted(edges, float(value), side="right") - 1)
    return int(min(max(raw_index, 0), edges.size - 2))


def _project_station_coords_to_rectilinear_topography(
    dataset,
    station_coords: np.ndarray,
) -> np.ndarray | None:
    if not dataset.IsA("vtkRectilinearGrid"):
        return None

    x_coords_vtk = dataset.GetXCoordinates()
    y_coords_vtk = dataset.GetYCoordinates()
    z_coords_vtk = dataset.GetZCoordinates()
    resistivity_array = dataset.GetCellData().GetScalars("resistivity")
    if (
        x_coords_vtk is None
        or y_coords_vtk is None
        or z_coords_vtk is None
        or resistivity_array is None
    ):
        return None

    x_edges = np.asarray(
        [x_coords_vtk.GetValue(index) for index in range(x_coords_vtk.GetNumberOfTuples())],
        dtype=float,
    )
    y_edges = np.asarray(
        [y_coords_vtk.GetValue(index) for index in range(y_coords_vtk.GetNumberOfTuples())],
        dtype=float,
    )
    z_edges = np.asarray(
        [z_coords_vtk.GetValue(index) for index in range(z_coords_vtk.GetNumberOfTuples())],
        dtype=float,
    )
    nx = max(int(x_edges.size - 1), 0)
    ny = max(int(y_edges.size - 1), 0)
    nz = max(int(z_edges.size - 1), 0)
    if nx == 0 or ny == 0 or nz == 0:
        return None

    tuple_count = int(resistivity_array.GetNumberOfTuples())
    if tuple_count != nx * ny * nz:
        return None

    resistivity_values = np.asarray(
        [resistivity_array.GetValue(index) for index in range(tuple_count)],
        dtype=float,
    )
    resistivity_model = resistivity_values.reshape((nz, ny, nx))
    air_mask = _build_top_connected_air_mask_from_model(resistivity_model)
    projected_points: list[list[float]] = []
    for station in np.asarray(station_coords, dtype=float):
        east_value = float(station[0])
        north_value = float(station[1])
        x_index = _cell_index_from_edges(x_edges, east_value)
        y_index = _cell_index_from_edges(y_edges, north_value)
        if air_mask is not None:
            ground_indices = np.flatnonzero(~air_mask[:, y_index, x_index])
        else:
            ground_indices = np.array([0], dtype=int)
        z_index = int(ground_indices[0]) if ground_indices.size else 0
        projected_points.append(
            [
                east_value,
                north_value,
                float(z_edges[z_index]),
            ]
        )

    return np.asarray(projected_points, dtype=float)


def _project_station_coords_to_surface_polydata(
    surface_data,
    station_coords: np.ndarray,
) -> np.ndarray:
    points_array = np.asarray(station_coords, dtype=float)
    if points_array.ndim != 2 or points_array.shape[0] == 0:
        return points_array

    bounds = surface_data.GetBounds() if surface_data is not None else None
    if surface_data is None or surface_data.GetNumberOfPoints() == 0 or bounds is None:
        fallback_z = 0.0
        return np.asarray(
            [
                [float(station[0]), float(station[1]), _default_station_marker_z(station, fallback_z)]
                for station in points_array
            ],
            dtype=float,
        )

    z_span = max(abs(float(bounds[5] - bounds[4])), 1.0)
    z_pad = max(z_span * 2.0, 1.0)
    intersection_tolerance = (
        max(
            abs(float(bounds[1] - bounds[0])),
            abs(float(bounds[3] - bounds[2])),
            1.0,
        )
        * 1e-8
    )

    locator = vtk.vtkCellLocator()
    locator.SetDataSet(surface_data)
    locator.BuildLocator()

    projected_points: list[list[float]] = []
    for station in points_array:
        east_value = float(station[0])
        north_value = float(station[1])
        line_start = [east_value, north_value, float(bounds[4]) - z_pad]
        line_end = [east_value, north_value, float(bounds[5]) + z_pad]
        intersection_t = vtk.mutable(0.0)
        hit_point = [0.0, 0.0, 0.0]
        parametric_coords = [0.0, 0.0, 0.0]
        sub_id = vtk.mutable(0)
        cell_id = vtk.mutable(0)
        cell = vtk.vtkGenericCell()
        hit = locator.IntersectWithLine(
            line_start,
            line_end,
            intersection_tolerance,
            intersection_t,
            hit_point,
            parametric_coords,
            sub_id,
            cell_id,
            cell,
        )
        if hit:
            z_value = float(hit_point[2])
        else:
            z_value = _default_station_marker_z(station, float(bounds[5]))
        projected_points.append([east_value, north_value, z_value])

    return np.asarray(projected_points, dtype=float)


def _project_station_coords_to_model_surface(
    dataset,
    surface_data,
    station_coords: np.ndarray | None,
) -> np.ndarray | None:
    if station_coords is None:
        return None
    points_array = np.asarray(station_coords, dtype=float)
    if points_array.ndim != 2 or points_array.shape[0] == 0 or points_array.shape[1] < 2:
        return None

    rectilinear_projection = _project_station_coords_to_rectilinear_topography(
        dataset,
        points_array,
    )
    if rectilinear_projection is not None:
        return rectilinear_projection

    return _project_station_coords_to_surface_polydata(surface_data, points_array)


def _get_unstructured_station_projection_surface(dataset):
    global _station_projection_surface_cache

    cached_dataset, cached_surface = _station_projection_surface_cache
    if dataset is cached_dataset:
        return cached_surface

    earth_dataset = _materialize_blanking(
        _filter_air_cells_for_visualization(dataset)
    )
    geometry_filter = vtk.vtkGeometryFilter()
    geometry_filter.SetInputData(earth_dataset)
    geometry_filter.Update()
    surface = geometry_filter.GetOutput()
    _station_projection_surface_cache = (dataset, surface)
    return surface


def _build_top_connected_air_mask_from_model(resistivity_model: np.ndarray) -> np.ndarray | None:
    if resistivity_model.ndim != 3 or resistivity_model.size == 0:
        return None

    fixed_air_mask = _air_resistivity_mask(resistivity_model)
    if not fixed_air_mask.any():
        return None

    nz, ny, nx = resistivity_model.shape
    air_mask = np.zeros((nz, ny, nx), dtype=bool)

    for y_index in range(ny):
        for x_index in range(nx):
            column_air = fixed_air_mask[:, y_index, x_index]
            for z_index, is_air in enumerate(column_air):
                if not bool(is_air):
                    break
                air_mask[z_index, y_index, x_index] = True

    if not air_mask.any():
        return None
    return air_mask


def _apply_cell_blanking(dataset, hide_mask):
    """Hide cells with the VTK ghost array while preserving dataset type."""
    from vtk.util.numpy_support import numpy_to_vtk, vtk_to_numpy

    cell_count = int(dataset.GetNumberOfCells())
    hide = np.asarray(hide_mask, dtype=bool).ravel()
    if hide.size != cell_count:
        return dataset

    ghost_name = vtk.vtkDataSetAttributes.GhostArrayName()
    cell_data = dataset.GetCellData()
    existing = cell_data.GetArray(ghost_name) if cell_data is not None else None
    if existing is not None:
        ghost_values = vtk_to_numpy(existing).astype(np.uint8, copy=True)
    else:
        ghost_values = np.zeros(cell_count, dtype=np.uint8)
    ghost_values[hide] |= np.uint8(vtk.vtkDataSetAttributes.HIDDENCELL)

    output = dataset.NewInstance()
    output.ShallowCopy(dataset)
    ghost_array = numpy_to_vtk(
        ghost_values,
        deep=True,
        array_type=vtk.VTK_UNSIGNED_CHAR,
    )
    ghost_array.SetName(ghost_name)
    output.GetCellData().AddArray(ghost_array)
    return output


def _materialize_blanking(dataset):
    """Physically remove ghost-hidden cells from unstructured datasets."""
    if dataset is None or not dataset.IsA("vtkUnstructuredGrid"):
        return dataset

    cell_data = dataset.GetCellData()
    ghost_name = vtk.vtkDataSetAttributes.GhostArrayName()
    ghost = cell_data.GetArray(ghost_name) if cell_data is not None else None
    if ghost is None:
        return dataset

    from vtk.util.numpy_support import vtk_to_numpy

    hidden = vtk_to_numpy(ghost).astype(np.uint8) & np.uint8(
        vtk.vtkDataSetAttributes.HIDDENCELL
    )
    if not hidden.any():
        return dataset
    visible = np.flatnonzero(hidden == 0)
    if visible.size == 0:
        return dataset

    extracted = pv.wrap(dataset).extract_cells(visible)
    output = vtk.vtkUnstructuredGrid()
    output.ShallowCopy(extracted)
    output.GetCellData().RemoveArray(ghost_name)
    return output


def _filter_air_cells_for_visualization(dataset):
    if dataset is None:
        return dataset
    if not dataset.IsA("vtkRectilinearGrid"):
        return _filter_resistivity_ceiling_for_visualization(
            dataset,
            AIR_RESISTIVITY_MIN,
        )

    dims = dataset.GetDimensions()
    nx = max(int(dims[0] - 1), 0)
    ny = max(int(dims[1] - 1), 0)
    nz = max(int(dims[2] - 1), 0)
    if nx == 0 or ny == 0 or nz == 0:
        return dataset

    cell_data = dataset.GetCellData()
    resistivity_array = (
        cell_data.GetScalars("resistivity")
        if cell_data is not None
        else None
    )
    if resistivity_array is None and cell_data is not None:
        resistivity_array = cell_data.GetScalars()
    if resistivity_array is None or not hasattr(resistivity_array, "GetNumberOfTuples"):
        return dataset

    tuple_count = int(resistivity_array.GetNumberOfTuples())
    if tuple_count != nx * ny * nz:
        return dataset

    from vtk.util.numpy_support import vtk_to_numpy

    resistivity_values = vtk_to_numpy(resistivity_array).astype(float, copy=False)
    resistivity_model = resistivity_values.reshape((nz, ny, nx))
    air_mask = _build_top_connected_air_mask_from_model(resistivity_model)
    if air_mask is None:
        return dataset

    hide = np.asarray(air_mask, dtype=bool).ravel()
    if hide.all():
        logger.warning(
            "Hide-air mode would remove all visible cells; keeping the original dataset"
        )
        return dataset

    filtered = _apply_cell_blanking(dataset, hide)
    logger.info(
        "Hide-air mode (blanking): hidden %d of %d cells",
        int(hide.sum()),
        tuple_count,
    )
    return filtered


def _filter_resistivity_ceiling_for_visualization(dataset, max_resistivity: float | None):
    if dataset is None or max_resistivity is None:
        return dataset
    try:
        threshold_value = float(max_resistivity)
    except (TypeError, ValueError):
        return dataset
    if not np.isfinite(threshold_value) or threshold_value <= 0.0:
        return dataset

    filtered = _filter_resistivity_intervals_for_visualization(
        dataset, [(0.0, threshold_value)]
    )
    if filtered is None:
        logger.warning(
            "Resistivity ceiling would remove all visible cells; keeping the original dataset"
        )
        return dataset
    return filtered


def _coerce_resistivity_intervals(intervals) -> list[tuple[float, float]]:
    """Valid [low, high) pairs in Ohm*m; an empty bound is open.

    The open top stops below the air resistivity, so «ρ ≥ x» never shows air.
    """
    coerced = []
    for interval in intervals or []:
        try:
            low, high = interval
            low = 0.0 if low in (None, "") else float(low)
            high = AIR_RESISTIVITY_MIN if high in (None, "") else float(high)
        except (TypeError, ValueError):
            continue
        if np.isfinite(low) and np.isfinite(high) and low < high:
            coerced.append((low, high))
    return coerced


def _filter_resistivity_intervals_for_visualization(dataset, intervals):
    """Blank cells whose resistivity lies outside every [low, high) interval.

    Returns None when no cell would stay visible.
    """
    if dataset is None or not intervals:
        return dataset

    cell_data = dataset.GetCellData() if hasattr(dataset, "GetCellData") else None
    resistivity_array = (
        cell_data.GetScalars("resistivity")
        if cell_data is not None
        else None
    )
    if resistivity_array is None and cell_data is not None:
        resistivity_array = cell_data.GetScalars()
    if resistivity_array is None or not hasattr(resistivity_array, "GetNumberOfTuples"):
        return dataset

    tuple_count = int(resistivity_array.GetNumberOfTuples())
    if tuple_count != int(dataset.GetNumberOfCells()):
        return dataset

    from vtk.util.numpy_support import vtk_to_numpy

    values = vtk_to_numpy(resistivity_array).astype(float, copy=False)
    keep = np.zeros(values.shape, dtype=bool)
    for low, high in intervals:
        keep |= (values >= low) & (values < high)
    hide = ~(keep & np.isfinite(values) & (values > 0.0))
    if not hide.any():
        return dataset
    if hide.all():
        return None

    filtered = _apply_cell_blanking(dataset, hide)
    logger.info(
        "Resistivity intervals %s Ohm*m (blanking): hidden %d of %d cells",
        intervals,
        int(hide.sum()),
        tuple_count,
    )
    return filtered


def _mirror_east_coordinates_for_visualization(coords, *, center_x: float):
    arr = np.asarray(coords, dtype=float)
    if arr.size == 0 or arr.ndim < 2 or arr.shape[-1] < 1:
        return arr
    mirrored = np.array(arr, dtype=float, copy=True)
    mirrored[..., 0] = 2.0 * float(center_x) - mirrored[..., 0]
    return mirrored


def _swap_east_north_for_visualization(coords):
    arr = np.asarray(coords, dtype=float)
    if arr.size == 0 or arr.ndim < 2 or arr.shape[-1] < 2:
        return arr
    swapped = np.array(arr, dtype=float, copy=True)
    swapped[..., [0, 1]] = arr[..., [1, 0]]
    return swapped

import logging
import dash_vtk
import vtk
from dash import html

cache_dataset = None
_station_projection_surface_cache = (None, None)
logger = logging.getLogger(__name__)
clip_by_profile_pyvista = None
clip_dataset_by_cells = None
clip_unstructured_by_box = None
create_matplotlib_colorbar = None
create_station_markers = None
_DHEXA_VERTICAL_EDGES_ARRAY_NAME = "_mtvis_dhexa_vertical_edges"
_DHEXA_LOGICAL_X_EDGES_ARRAY_NAME = "_mtvis_dhexa_logical_x_edges"
_DHEXA_LOGICAL_Y_EDGES_ARRAY_NAME = "_mtvis_dhexa_logical_y_edges"
_DHEXA_VISIBLE_Z_BOUNDS_ARRAY_NAME = "_mtvis_dhexa_visible_z_bounds"


def get_unstructured_horizontal_edges(dataset) -> tuple[np.ndarray, np.ndarray]:
    if dataset is None or not dataset.IsA("vtkUnstructuredGrid"):
        return np.array([], dtype=float), np.array([], dtype=float)

    from vtk.util.numpy_support import vtk_to_numpy

    field_data = dataset.GetFieldData()
    x_array = field_data.GetArray(_DHEXA_LOGICAL_X_EDGES_ARRAY_NAME)
    y_array = field_data.GetArray(_DHEXA_LOGICAL_Y_EDGES_ARRAY_NAME)
    if x_array is None or y_array is None:
        return np.array([], dtype=float), np.array([], dtype=float)
    return (
        vtk_to_numpy(x_array).astype(float, copy=True),
        vtk_to_numpy(y_array).astype(float, copy=True),
    )


def get_unstructured_horizontal_clip_bounds(
    dataset,
    clip_cells_x=(0, 0),
    clip_cells_y=(0, 0),
) -> tuple[float, float, float, float] | None:
    x_edges, y_edges = get_unstructured_horizontal_edges(dataset)
    if x_edges.size < 2 or y_edges.size < 2:
        return None

    x_low, x_high = _axis_extent(x_edges.size, clip_cells_x)
    y_low, y_high = _axis_extent(y_edges.size, clip_cells_y)
    return (
        float(x_edges[x_low]),
        float(x_edges[x_high]),
        float(y_edges[y_low]),
        float(y_edges[y_high]),
    )


def get_unstructured_vertical_edges(dataset) -> np.ndarray:
    if dataset is None or not dataset.IsA("vtkUnstructuredGrid"):
        return np.array([], dtype=float)

    from vtk.util.numpy_support import numpy_to_vtk, vtk_to_numpy

    cached = dataset.GetFieldData().GetArray(_DHEXA_VERTICAL_EDGES_ARRAY_NAME)
    if cached is not None:
        return vtk_to_numpy(cached).astype(float, copy=True)

    level_array = dataset.GetCellData().GetArray("Level")
    cell_count = int(dataset.GetNumberOfCells())
    cells_array = dataset.GetCells().GetData()
    points_array = dataset.GetPoints().GetData()
    if cells_array is None or points_array is None:
        return np.array([], dtype=float)

    cells = vtk_to_numpy(cells_array)
    if cells.size != cell_count * 9:
        return np.array([], dtype=float)
    cells = cells.reshape((cell_count, 9))
    if not np.all(cells[:, 0] == 8):
        return np.array([], dtype=float)

    if level_array is None:
        base_indices = np.arange(cell_count)
    else:
        levels = vtk_to_numpy(level_array)
        base_indices = np.flatnonzero(levels == np.nanmin(levels))
    if base_indices.size == 0:
        return np.array([], dtype=float)

    points = vtk_to_numpy(points_array)
    base_cells = points[cells[base_indices, 1:]]
    footprints = np.column_stack(
        (
            base_cells[:, :, 0].min(axis=1),
            base_cells[:, :, 0].max(axis=1),
            base_cells[:, :, 1].min(axis=1),
            base_cells[:, :, 1].max(axis=1),
        )
    )
    _, inverse, counts = np.unique(
        footprints,
        axis=0,
        return_inverse=True,
        return_counts=True,
    )
    complete_columns = np.flatnonzero(counts == counts.max())
    edge_stacks = []
    for column_index in complete_columns:
        column_cells = base_cells[inverse == column_index]
        order = np.argsort(column_cells[:, :, 2].mean(axis=1))
        z_min = column_cells[:, :, 2].min(axis=1)[order]
        z_max = column_cells[:, :, 2].max(axis=1)[order]
        column_edges = np.concatenate(([z_min[0]], z_max))
        if np.all(np.diff(column_edges) > 0.0):
            edge_stacks.append(column_edges)

    if not edge_stacks:
        return np.array([], dtype=float)
    vertical_edges = np.median(np.asarray(edge_stacks), axis=0)
    if vertical_edges.size < 2 or not np.all(np.diff(vertical_edges) > 0.0):
        return np.array([], dtype=float)

    cached = numpy_to_vtk(vertical_edges, deep=True)
    cached.SetName(_DHEXA_VERTICAL_EDGES_ARRAY_NAME)
    dataset.GetFieldData().AddArray(cached)
    return vertical_edges


def get_unstructured_air_visible_z_bounds(dataset) -> tuple[float, float] | None:
    if dataset is None or not dataset.IsA("vtkUnstructuredGrid"):
        return None

    from vtk.util.numpy_support import numpy_to_vtk, vtk_to_numpy

    cached = dataset.GetFieldData().GetArray(_DHEXA_VISIBLE_Z_BOUNDS_ARRAY_NAME)
    if cached is not None and cached.GetNumberOfTuples() == 2:
        values = vtk_to_numpy(cached)
        return float(values[0]), float(values[1])

    resistivity = dataset.GetCellData().GetArray("resistivity")
    cell_count = int(dataset.GetNumberOfCells())
    cells_array = dataset.GetCells().GetData()
    points_array = dataset.GetPoints().GetData()
    if resistivity is None or cells_array is None or points_array is None:
        return None

    values = vtk_to_numpy(resistivity).astype(float, copy=False)
    cells = vtk_to_numpy(cells_array)
    if values.size != cell_count or cells.size != cell_count * 9:
        return None
    cells = cells.reshape((cell_count, 9))
    if not np.all(cells[:, 0] == 8):
        return None

    visible = np.isfinite(values) & (values > 0.0) & (values < AIR_RESISTIVITY_MIN)
    if not np.any(visible):
        return None
    points = vtk_to_numpy(points_array)
    visible_z = points[:, 2][cells[visible, 1:].ravel()]
    bounds = np.asarray([visible_z.min(), visible_z.max()], dtype=float)
    cached = numpy_to_vtk(bounds, deep=True)
    cached.SetName(_DHEXA_VISIBLE_Z_BOUNDS_ARRAY_NAME)
    dataset.GetFieldData().AddArray(cached)
    return float(bounds[0]), float(bounds[1])


def _clip_unstructured_by_vertical_centers(
    dataset,
    z_min: float,
    z_max: float,
):
    grid = pv.wrap(dataset)
    cell_centers = np.asarray(grid.cell_centers().points, dtype=float)
    keep_indices = np.flatnonzero(
        (cell_centers[:, 2] >= float(z_min))
        & (cell_centers[:, 2] <= float(z_max))
    )
    if keep_indices.size == 0 or keep_indices.size == grid.n_cells:
        return dataset

    clipped = grid.extract_cells(keep_indices)
    result = vtk.vtkUnstructuredGrid()
    result.ShallowCopy(clipped)
    return result


# Box faces come from km fields rounded to 3 decimals; a cell only touching a face
# within this distance does not count as reaching into the box.
_CLIP_BOX_TOLERANCE = 1e-3


def clip_unstructured_by_box_overlap(dataset, bounds):
    """Keep whole cells inside (xmin, xmax, ymin, ymax, zmin, zmax).

    X/Y: a cell is kept when it reaches into the box, so nothing inside is lost and
    coarse cells crossing a side face stick out of it. Z: the cell centre must be
    inside, because relief deforms the layers and a Z face snapped to the median
    layer edge would otherwise keep random deep cells that reach in by a few metres.
    """
    grid = pv.wrap(dataset)
    offsets = np.asarray(grid.offset)
    cell_points = np.asarray(grid.points, dtype=float)[np.asarray(grid.cell_connectivity)]
    cell_min = np.minimum.reduceat(cell_points, offsets[:-1], axis=0)
    cell_max = np.maximum.reduceat(cell_points, offsets[:-1], axis=0)
    overlaps = np.ones(grid.n_cells, dtype=bool)
    for axis in range(2):
        overlaps &= (cell_max[:, axis] > float(bounds[2 * axis]) + _CLIP_BOX_TOLERANCE) & (
            cell_min[:, axis] < float(bounds[2 * axis + 1]) - _CLIP_BOX_TOLERANCE
        )
    z_centers = np.add.reduceat(cell_points[:, 2], offsets[:-1]) / np.diff(offsets)
    overlaps &= (z_centers >= float(bounds[4])) & (z_centers <= float(bounds[5]))
    keep_indices = np.flatnonzero(overlaps)
    if keep_indices.size == grid.n_cells:
        return dataset
    if keep_indices.size == 0:
        logger.warning("Clip box %s contains no cells; clipping skipped", bounds)
        return dataset

    clipped = grid.extract_cells(keep_indices)
    result = vtk.vtkUnstructuredGrid()
    result.ShallowCopy(clipped)
    return result


def configure_visualization_runtime(
    *,
    cache_dataset_value=None,
    logger_obj=None,
    clip_by_profile_pyvista_fn=None,
    clip_dataset_by_cells_fn=None,
    clip_unstructured_by_box_fn=None,
    create_matplotlib_colorbar_fn=None,
    create_station_markers_fn=None,
):
    global cache_dataset
    global _station_projection_surface_cache
    global logger
    global clip_by_profile_pyvista
    global clip_dataset_by_cells
    global clip_unstructured_by_box
    global create_matplotlib_colorbar
    global create_station_markers

    if cache_dataset is not cache_dataset_value:
        _station_projection_surface_cache = (None, None)
    cache_dataset = cache_dataset_value
    if logger_obj is not None:
        logger = logger_obj
    if clip_by_profile_pyvista_fn is not None:
        clip_by_profile_pyvista = clip_by_profile_pyvista_fn
    if clip_dataset_by_cells_fn is not None:
        clip_dataset_by_cells = clip_dataset_by_cells_fn
    if clip_unstructured_by_box_fn is not None:
        clip_unstructured_by_box = clip_unstructured_by_box_fn
    if create_matplotlib_colorbar_fn is not None:
        create_matplotlib_colorbar = create_matplotlib_colorbar_fn
    if create_station_markers_fn is not None:
        create_station_markers = create_station_markers_fn


def _vtk_visualization_payload(
    *,
    scene_children=None,
    colorbar_children=None,
    status_children=None,
    bounds=None,
    north_east_down=False,
):
    return {
        "scene_children": scene_children or [],
        "colorbar_children": colorbar_children or [],
        "status_children": status_children or [],
        "bounds": bounds,
        "north_east_down": bool(north_east_down),
    }


def create_custom_axes(bounds, color=[0, 0, 0], line_width=3):
    """
    Создать кастомные оси координат как линии

    Parameters:
    -----------
    bounds : list
        [xmin, xmax, ymin, ymax, zmin, zmax]
    color : list
        RGB   [0-1, 0-1, 0-1]
    line_width : int


    Returns:
    --------
    dash_vtk.GeometryRepresentation
        Representation с линияи осей
    """
    xmin, xmax, ymin, ymax, zmin, zmax = bounds

    points = []
    lines = []

    corners_bottom = [
        [xmin, ymin, zmax],
        [xmax, ymin, zmax],
        [xmax, ymax, zmax],
        [xmin, ymax, zmax],
    ]

    corners_top = [
        [xmin, ymin, zmin],
        [xmax, ymin, zmin],
        [xmax, ymax, zmin],
        [xmin, ymax, zmin],
    ]

    all_corners = corners_bottom + corners_top
    points = []
    for corner in all_corners:
        points.extend(corner)

    lines.extend([2, 0, 1, 2, 1, 2, 2, 2, 3, 2, 3, 0])

    lines.extend([2, 4, 5, 2, 5, 6, 2, 6, 7, 2, 7, 4])

    lines.extend([2, 0, 4, 2, 1, 5, 2, 2, 6, 2, 3, 7])

    return dash_vtk.GeometryRepresentation(
        [dash_vtk.PolyData(points=points, lines=lines)],
        property={
            "color": color,
            "lineWidth": line_width,
            "opacity": 1.0,
            "representation": 1,
        },
    )


def create_axis_ticks(
    bounds, axis="x", num_ticks=5, tick_length=1, tick_thickness=0.3, color=[0, 0, 0]
):
    """
    Создать метки (тики) вдоль оси

    Parameters:
    -----------
    bounds : list
        [xmin, xmax, ymin, ymax, zmin, zmax]
    axis : str
        'x', 'y',  'z'
    num_ticks : int
        Количество меток
    tick_length : float
        Длина метки
    tick_thickness : float
        Толщина метки
    color : list
        RGB

    Returns:
    --------
    list
        Список GeometryRepresentation для каждой метки
    """
    xmin, xmax, ymin, ymax, zmin, zmax = bounds

    representations = []

    if axis == "x":
        positions = np.linspace(xmin, xmax, num_ticks)
        for x in positions:

            points = [x, ymin, zmax, x, ymin - tick_length, zmax]
            lines = [2, 0, 1]

            representations.append(
                dash_vtk.GeometryRepresentation(
                    [dash_vtk.PolyData(points=points, lines=lines)],
                    property={"color": color, "lineWidth": 3, "opacity": 1.0},
                )
            )

    elif axis == "y":
        positions = np.linspace(ymin, ymax, num_ticks)
        for y in positions:
            points = [xmin, y, zmax, xmin - tick_length, y, zmax]
            lines = [2, 0, 1]

            representations.append(
                dash_vtk.GeometryRepresentation(
                    [dash_vtk.PolyData(points=points, lines=lines)],
                    property={"color": color, "lineWidth": 3},
                )
            )

    elif axis == "z":
        positions = np.linspace(zmin, zmax, num_ticks)
        for z in positions:
            points = [xmin, ymin, z, xmin - tick_length, ymin, z]
            lines = [2, 0, 1]

            representations.append(
                dash_vtk.GeometryRepresentation(
                    [dash_vtk.PolyData(points=points, lines=lines)],
                    property={"color": color, "lineWidth": 3},
                )
            )

    return representations


def create_publication_axes_system(
    bounds,
    major_tick_spacing=10,
    major_tick_spacing_x=10,
    major_tick_spacing_y=10,
    major_tick_spacing_z=10,
    minor_grid_divisions=1,
    show_frame=True,
    show_grid=True,
    show_ticks=True,
    show_labels=True,
    show_numbers=False,
    visible_edges="front",
    grid_walls=["bottom", "front", "left"],
    frame_color=[0, 0, 0],
    grid_color=[0.6, 0.6, 0.6],
    tick_color=[0, 0, 0],
    label_color="black",
    number_color="black",
    frame_width=3,
    grid_width=1,
    tick_width=2,
    tick_length=2,
    grid_opacity=0.9,
    axis_labels=["East (km)", "North (km)", "Depth (km)"],
    label_font_size=16,
    number_font_size=12,
    label_scale=2.0,
    number_scale=1.5,
    label_offset=5.0,
    number_offset=3.0,
    text_decimation=0.7,
    tick_number_reduction=2,
    custom_ticks=None,
    mirror_east_axis=False,
    verbose=True,
):
    """
    ПОЛНАЯ КАСТОМЗРУЕМАЯ ССТЕМА ОСЕЙ ДЛЯ НАУЧНОЙ ВЗУАЛЗАЦ

    Parameters:
    -----------
    bounds : list
        [xmin, xmax, ymin, ymax, zmin, zmax]

    visible_edges : str or dict
        'front' -  3
        'front_extended' - 6 ребер (для лучшей читаемости)
        'all' - все 12 ребер
        dict - кастомный выбор: {'x_edges': [...], 'y_edges': [...], 'z_edges': [...]}

        Доступные рбра:
        x_edges: 'front_bottom', 'back_bottom', 'front_top', 'back_top'
        y_edges: 'left_bottom', 'right_bottom', 'left_top', 'right_top'
        z_edges: 'front_left', 'front_right', 'back_left', 'back_right'

    grid_walls : list
            :
        'bottom', 'top', 'front', 'back', 'left', 'right'

    custom_ticks : dict or None
        Явное задание позиций меток: {'x': np.array([...]), 'y': [...], 'z': [...]}

    Returns:
    --------
    tuple : (representations, html_overlays)
        representations:  GeometryRepresentation    View
        html_overlays: HTML Div с подписями для наложения поверх View

    Example:
    --------
    >>> reps, overlays = create_publication_axes_system(
    ...     bounds=[-20, 25, -5, 20, 0, 50],
    ...     major_tick_spacing=10,
    ...     visible_edges='front',
    ...     grid_walls=['bottom', 'front', 'left']
    ... )
    >>> representations.extend(reps)
    """

    xmin, xmax, ymin, ymax, zmin, zmax = bounds
    representations = []
    mirror_center_x = 0.5 * (float(xmin) + float(xmax))

    def _mirror_flat_points_x(points):
        if not mirror_east_axis:
            return points
        mirrored = list(points)
        for index in range(0, len(mirrored), 3):
            mirrored[index] = 2.0 * mirror_center_x - float(mirrored[index])
        return mirrored

    def generate_nice_ticks(vmin, vmax, spacing):
        "Генерирует метки с заданным шагом"
        start = np.ceil(vmin / spacing) * spacing
        ticks = []
        current = start
        while current <= vmax:
            ticks.append(current)
            current += spacing
        return np.array(ticks)

    if custom_ticks is None:
        x_major = generate_nice_ticks(xmin, xmax, major_tick_spacing_x)
        y_major = generate_nice_ticks(ymin, ymax, major_tick_spacing_y)
        z_major = generate_nice_ticks(zmin, zmax, major_tick_spacing_z)
    else:
        x_major = custom_ticks.get(
            "x", generate_nice_ticks(xmin, xmax, major_tick_spacing_x)
        )
        y_major = custom_ticks.get(
            "y", generate_nice_ticks(ymin, ymax, major_tick_spacing_y)
        )
        z_major = custom_ticks.get(
            "z", generate_nice_ticks(zmin, zmax, major_tick_spacing_z)
        )

    if minor_grid_divisions > 1:
        minor_spacing = major_tick_spacing / minor_grid_divisions
        x_grid = generate_nice_ticks(xmin, xmax, minor_spacing)
        y_grid = generate_nice_ticks(ymin, ymax, minor_spacing)
        z_grid = generate_nice_ticks(zmin, zmax, minor_spacing)
    else:
        x_grid = x_major
        y_grid = y_major
        z_grid = z_major

    if verbose:
        logger.info("=" * 70)
        logger.info("🔧 СОЗДАНЕ ССТЕМЫ ОСЕЙ")
        logger.info(
            f"📏 Границы: X[{xmin:.1f}, {xmax:.1f}], Y[{ymin:.1f}, {ymax:.1f}], Z[{zmin:.1f}, {zmax:.1f}]"
        )
        logger.info(f"📊 X метки: {x_major}")
        logger.info(f"📊 Y метки: {y_major}")
        logger.info(f"📊 Z метки: {z_major}")
        logger.info(f"⚙️  Режи рбер: {visible_edges}")
        logger.info(f"⚙️  Стенки сетки: {grid_walls}")

    if show_frame:
        frame_points = [
            xmin,
            ymin,
            zmax,
            xmax,
            ymin,
            zmax,
            xmax,
            ymax,
            zmax,
            xmin,
            ymax,
            zmax,
            xmin,
            ymin,
            zmin,
            xmax,
            ymin,
            zmin,
            xmax,
            ymax,
            zmin,
            xmin,
            ymax,
            zmin,
        ]

        frame_lines = [
            2,
            0,
            1,
            2,
            1,
            2,
            2,
            2,
            3,
            2,
            3,
            0,
            2,
            4,
            5,
            2,
            5,
            6,
            2,
            6,
            7,
            2,
            7,
            4,
            2,
            0,
            4,
            2,
            1,
            5,
            2,
            2,
            6,
            2,
            3,
            7,
        ]

        frame_rep = dash_vtk.GeometryRepresentation(
            [dash_vtk.PolyData(points=_mirror_flat_points_x(frame_points), lines=frame_lines)],
            property={"color": frame_color, "lineWidth": frame_width, "opacity": 1.0},
        )

        representations.append(frame_rep)

    if show_grid:
        grid_points = []
        grid_lines = []
        pid = 0

        wall_configs = {
            "bottom": {
                "z": zmax,
                "loops": [
                    (
                        "y",
                        y_grid,
                        lambda y: [xmin, y, zmax, xmax, y, zmax],
                        lambda y: ymin < y < ymax,
                    ),
                    (
                        "x",
                        x_grid,
                        lambda x: [x, ymin, zmax, x, ymax, zmax],
                        lambda x: xmin < x < xmax,
                    ),
                ],
            },
            "top": {
                "z": zmin,
                "loops": [
                    (
                        "y",
                        y_grid,
                        lambda y: [xmin, y, zmin, xmax, y, zmin],
                        lambda y: ymin < y < ymax,
                    ),
                    (
                        "x",
                        x_grid,
                        lambda x: [x, ymin, zmin, x, ymax, zmin],
                        lambda x: xmin < x < xmax,
                    ),
                ],
            },
            "front": {
                "y": ymin,
                "loops": [
                    (
                        "x",
                        x_grid,
                        lambda x: [x, ymin, zmin, x, ymin, zmax],
                        lambda x: xmin < x < xmax,
                    ),
                    (
                        "z",
                        z_grid,
                        lambda z: [xmin, ymin, z, xmax, ymin, z],
                        lambda z: zmin < z < zmax,
                    ),
                ],
            },
            "back": {
                "y": ymax,
                "loops": [
                    (
                        "x",
                        x_grid,
                        lambda x: [x, ymax, zmin, x, ymax, zmax],
                        lambda x: xmin < x < xmax,
                    ),
                    (
                        "z",
                        z_grid,
                        lambda z: [xmin, ymax, z, xmax, ymax, z],
                        lambda z: zmin < z < zmax,
                    ),
                ],
            },
            "left": {
                "x": xmin,
                "loops": [
                    (
                        "y",
                        y_grid,
                        lambda y: [xmin, y, zmin, xmin, y, zmax],
                        lambda y: ymin < y < ymax,
                    ),
                    (
                        "z",
                        z_grid,
                        lambda z: [xmin, ymin, z, xmin, ymax, z],
                        lambda z: zmin < z < zmax,
                    ),
                ],
            },
            "right": {
                "x": xmax,
                "loops": [
                    (
                        "y",
                        y_grid,
                        lambda y: [xmax, y, zmin, xmax, y, zmax],
                        lambda y: ymin < y < ymax,
                    ),
                    (
                        "z",
                        z_grid,
                        lambda z: [xmax, ymin, z, xmax, ymax, z],
                        lambda z: zmin < z < zmax,
                    ),
                ],
            },
        }

        # Move each wall's lines outward so they do not z-fight with model faces.
        wall_offset = _GRID_WALL_OFFSET_PER_DIAGONAL * math.dist(
            (xmin, ymin, zmin), (xmax, ymax, zmax)
        )
        wall_shifts = {
            "bottom": (2, wall_offset),
            "top": (2, -wall_offset),
            "front": (1, -wall_offset),
            "back": (1, wall_offset),
            "left": (0, -wall_offset),
            "right": (0, wall_offset),
        }
        for wall in grid_walls:
            if wall in wall_configs:
                shift_axis, shift = wall_shifts[wall]
                for axis_name, values, point_gen, condition in wall_configs[wall][
                    "loops"
                ]:
                    for val in values:
                        if condition(val):
                            line_points = point_gen(val)
                            line_points[shift_axis] += shift
                            line_points[shift_axis + 3] += shift
                            grid_points.extend(line_points)
                            grid_lines.extend([2, pid, pid + 1])
                            pid += 2

        if len(grid_points) > 0:
            grid_rep = dash_vtk.GeometryRepresentation(
                [dash_vtk.PolyData(points=_mirror_flat_points_x(grid_points), lines=grid_lines)],
                property={
                    "color": grid_color,
                    "lineWidth": grid_width,
                    "opacity": grid_opacity,
                },
            )

            representations.append(grid_rep)

            if verbose:
                logger.info(
                    f"✓ Сетка: {len(grid_lines)//3} линий на стенках {grid_walls}"
                )

    if show_ticks:

        if visible_edges == "front":
            edges_config = {
                "x_edges": ["front_bottom"],
                "y_edges": ["left_bottom"],
                "z_edges": ["front_left"],
            }
        elif visible_edges == "back":
            edges_config = {
                "x_edges": ["back_bottom"],
                "y_edges": ["right_bottom"],
                "z_edges": ["back_left"],
            }
        elif visible_edges == "front_extended":
            edges_config = {
                "x_edges": ["front_bottom", "back_bottom"],
                "y_edges": ["left_bottom", "right_bottom"],
                "z_edges": ["front_left", "back_left"],
            }
        elif visible_edges == "all":
            edges_config = {
                "x_edges": ["front_bottom", "back_bottom", "front_top", "back_top"],
                "y_edges": ["left_bottom", "right_bottom", "left_top", "right_top"],
                "z_edges": ["front_left", "front_right", "back_left", "back_right"],
            }
        elif isinstance(visible_edges, dict):
            edges_config = visible_edges
        else:
            edges_config = {"x_edges": [], "y_edges": [], "z_edges": []}

        tick_points = []
        tick_lines = []
        pid = 0

        tick_configs = {
            "front_bottom": (
                x_major,
                lambda x: [x, ymin, zmax, x, ymin - tick_length, zmax],
            ),
            "back_bottom": (
                x_major,
                lambda x: [x, ymax, zmax, x, ymax + tick_length, zmax],
            ),
            "front_top": (
                x_major,
                lambda x: [x, ymin, zmin, x, ymin - tick_length, zmin],
            ),
            "back_top": (
                x_major,
                lambda x: [x, ymax, zmin, x, ymax + tick_length, zmin],
            ),
            "left_bottom": (
                y_major,
                lambda y: [xmin, y, zmax, xmin - tick_length, y, zmax],
            ),
            "right_bottom": (
                y_major,
                lambda y: [xmax, y, zmax, xmax + tick_length, y, zmax],
            ),
            "left_top": (
                y_major,
                lambda y: [xmin, y, zmin, xmin - tick_length, y, zmin],
            ),
            "right_top": (
                y_major,
                lambda y: [xmax, y, zmin, xmax + tick_length, y, zmin],
            ),
            "front_left": (
                z_major,
                lambda z: [xmin, ymin, z, xmin - tick_length, ymin, z],
            ),
            "front_right": (
                z_major,
                lambda z: [xmax, ymin, z, xmax + tick_length, ymin, z],
            ),
            "back_left": (
                z_major,
                lambda z: [xmin, ymax, z, xmin - tick_length, ymax, z],
            ),
            "back_right": (
                z_major,
                lambda z: [xmax, ymax, z, xmax + tick_length, ymax, z],
            ),
        }

        for axis in ["x_edges", "y_edges", "z_edges"]:
            for edge in edges_config.get(axis, []):
                if edge in tick_configs:
                    ticks, point_gen = tick_configs[edge]
                    for val in ticks:
                        tick_points.extend(point_gen(val))
                        tick_lines.extend([2, pid, pid + 1])
                        pid += 2

        if len(tick_points) > 0:
            ticks_rep = dash_vtk.GeometryRepresentation(
                [dash_vtk.PolyData(points=_mirror_flat_points_x(tick_points), lines=tick_lines)],
                property={"color": tick_color, "lineWidth": tick_width, "opacity": 1.0},
            )

            representations.append(ticks_rep)

            if verbose:
                logger.info(f"✓ Тики: {len(tick_lines)//3} меток")

    if show_labels or show_numbers:
        text_reps = create_axis_labels_3d(
            bounds=bounds,
            x_ticks=x_major,
            y_ticks=y_major,
            z_ticks=z_major,
            axis_labels=axis_labels,
            show_axis_labels=show_labels,
            show_tick_numbers=show_numbers,
            edges_config=edges_config,
            label_scale=label_scale,
            number_scale=number_scale,
            label_offset=label_offset,
            number_offset=number_offset,
            decimation_factor=text_decimation,
            tick_reduction=tick_number_reduction,
            mirror_east_axis=mirror_east_axis,
        )
        representations.extend(text_reps)

    return representations


def create_3d_text_label(
    text,
    position,
    scale=1.0,
    color=[0, 0, 0],
    orientation=[0, 0, 0],
    text_direction="horizontal",
    decimation_factor=0.7,
):
    """
    Создать правильно ориентированный 3D текст

    text_direction: 'horizontal', 'vertical_y', 'vertical_z'
    """
    decimate = vtk.vtkDecimatePro()
    decimate.SetInputData(_text_polydata(text))
    decimate.SetTargetReduction(decimation_factor)
    decimate.PreserveTopologyOn()
    decimate.Update()

    transform = vtk.vtkTransform()
    transform.Translate(position[0], position[1], position[2])
    transform.Scale(scale, scale, scale)

    if text_direction == "horizontal":

        transform.RotateZ(orientation[2])
        transform.RotateX(180)
    elif text_direction == "vertical_y":

        transform.RotateZ(90)
        transform.RotateY(180)
    elif text_direction == "vertical_z":

        transform.RotateY(90)
        transform.RotateZ(-90)

    if orientation[0] != 0:
        transform.RotateX(orientation[0])
    if orientation[1] != 0:
        transform.RotateY(orientation[1])

    transform_filter = vtk.vtkTransformPolyDataFilter()
    transform_filter.SetInputConnection(decimate.GetOutputPort())
    transform_filter.SetTransform(transform)
    transform_filter.Update()

    output = transform_filter.GetOutput()

    points = []
    for i in range(output.GetNumberOfPoints()):
        pt = output.GetPoint(i)
        points.extend(pt)

    polys = []
    for i in range(output.GetNumberOfCells()):
        cell = output.GetCell(i)
        num_pts = cell.GetNumberOfPoints()
        poly = [num_pts]
        for j in range(num_pts):
            poly.append(cell.GetPointId(j))
        polys.extend(poly)

    return {"points": points, "polys": polys, "color": color}


def create_axis_labels_3d(
    bounds,
    x_ticks,
    y_ticks,
    z_ticks,
    axis_labels=["East (km)", "North (km)", "Depth (km)"],
    show_axis_labels=True,
    show_tick_numbers=True,
    edges_config=None,
    label_scale=2.0,
    number_scale=1.5,
    label_offset=5.0,
    number_offset=3.0,
    decimation_factor=0.7,
    tick_reduction=2,
    mirror_east_axis=False,
):
    """
    Создать 3D текстовые метки на тех же ребрах, что и тики

    Parameters:
    -----------
    edges_config : dict
        Конфигурация видимых ребер (та же что для тиков)
        {'x_edges': [...], 'y_edges': [...], 'z_edges': [...]}
    """
    xmin, xmax, ymin, ymax, zmin, zmax = bounds
    span_x = max(abs(xmax - xmin), 1e-9)
    span_y = max(abs(ymax - ymin), 1e-9)
    mirror_center_x = 0.5 * (float(xmin) + float(xmax))

    def _display_x(value: float) -> float:
        return 2.0 * mirror_center_x - float(value) if mirror_east_axis else float(value)

    def _display_pos(pos):
        displayed = list(pos)
        displayed[0] = _display_x(displayed[0])
        return displayed

    label_offset_value = _positive_override(label_offset, 5.0)
    number_offset_value = _positive_override(number_offset, max(label_offset_value * 0.55, 1.0))
    x_label_offset = label_offset_value
    y_label_offset = label_offset_value
    z_label_offset = label_offset_value
    x_number_offset = number_offset_value
    y_number_offset = number_offset_value
    z_number_offset = number_offset_value
    z_label_y_offset = max(label_offset_value * 0.35, 0.8)
    z_number_y_offset = max(number_offset_value * 0.35, 0.5)

    all_points = []
    all_polys = []
    point_offset = 0

    if edges_config is None:
        edges_config = {
            "x_edges": ["front_bottom"],
            "y_edges": ["left_bottom"],
            "z_edges": ["front_left"],
        }

    def _center_label_data_on_axis(label_data: dict, axis_index: int, target_value: float) -> dict:
        points = label_data.get("points") or []
        if not points:
            return label_data
        points_array = np.asarray(points, dtype=float).reshape((-1, 3))
        axis_values = points_array[:, axis_index]
        if axis_values.size == 0 or not np.all(np.isfinite(axis_values)):
            return label_data
        current_center = 0.5 * (float(np.min(axis_values)) + float(np.max(axis_values)))
        points_array[:, axis_index] += float(target_value) - current_center
        label_data["points"] = points_array.ravel().tolist()
        return label_data

    def _append_text_label(
        text: str,
        pos,
        scale: float,
        orientation,
        text_direction: str,
        *,
        anchor_axis: int | None = None,
        anchor_value: float | None = None,
    ) -> None:
        nonlocal point_offset
        label_data = create_3d_text_label(
            text,
            _display_pos(pos),
            scale,
            [0, 0, 0],
            orientation,
            text_direction=text_direction,
            decimation_factor=decimation_factor,
        )
        if anchor_axis is not None and anchor_value is not None:
            label_data = _center_label_data_on_axis(label_data, anchor_axis, anchor_value)

        all_points.extend(label_data["points"])
        for i in range(0, len(label_data["polys"]), label_data["polys"][0] + 1):
            num_pts = label_data["polys"][i]
            poly = [num_pts]
            for j in range(1, num_pts + 1):
                poly.append(label_data["polys"][i + j] + point_offset)
            all_polys.extend(poly)
        point_offset += len(label_data["points"]) // 3

    if show_axis_labels:

        if "x_edges" in edges_config and len(edges_config["x_edges"]) > 0:
            first_x_edge = edges_config["x_edges"][0]

            if "front" in first_x_edge and "bottom" in first_x_edge:
                x_label_pos = [
                    (xmin + xmax) / 2,
                    ymin - x_label_offset,
                    zmax,
                ]
            elif "back" in first_x_edge and "bottom" in first_x_edge:
                x_label_pos = [
                    (xmin + xmax) / 2,
                    ymax + x_label_offset - label_scale,
                    zmax,
                ]
            elif "front" in first_x_edge and "top" in first_x_edge:
                x_label_pos = [
                    (xmin + xmax) / 2,
                    ymin - x_label_offset,
                    zmin,
                ]
            else:
                x_label_pos = [
                    (xmin + xmax) / 2,
                    ymax + x_label_offset - label_scale,
                    zmin,
                ]

            _append_text_label(
                axis_labels[0],
                x_label_pos,
                label_scale,
                [0, 0, 180] if mirror_east_axis else [0, 0, 0],
                text_direction="horizontal",
                anchor_axis=0,
                anchor_value=_display_x((xmin + xmax) / 2),
            )

        if "y_edges" in edges_config and len(edges_config["y_edges"]) > 0:
            first_y_edge = edges_config["y_edges"][0]

            if "left" in first_y_edge and "bottom" in first_y_edge:
                y_label_pos = [
                    xmin - y_label_offset,
                    (ymin + ymax) / 2,
                    zmax,
                ]
            elif "right" in first_y_edge and "bottom" in first_y_edge:
                y_label_pos = [
                    xmax + y_label_offset - label_scale,
                    (ymin + ymax) / 2,
                    zmax,
                ]
            elif "left" in first_y_edge and "top" in first_y_edge:
                y_label_pos = [
                    xmin - y_label_offset,
                    (ymin + ymax) / 2,
                    zmin,
                ]
            else:
                y_label_pos = [
                    xmax + y_label_offset - label_scale,
                    (ymin + ymax) / 2,
                    zmin,
                ]

            _append_text_label(
                axis_labels[1],
                y_label_pos,
                label_scale,
                [0, 0, 0],
                text_direction="vertical_y",
                anchor_axis=1,
                anchor_value=(ymin + ymax) / 2,
            )

        if "z_edges" in edges_config and len(edges_config["z_edges"]) > 0:
            first_z_edge = edges_config["z_edges"][0]

            if "front" in first_z_edge and "left" in first_z_edge:
                z_label_pos = [
                    xmin - z_label_offset,
                    ymin - z_label_y_offset,
                    (zmin + zmax) / 2,
                ]
            elif "front" in first_z_edge and "right" in first_z_edge:
                z_label_pos = [
                    xmax + z_label_offset - label_scale,
                    ymin - z_label_y_offset,
                    (zmin + zmax) / 2,
                ]
            elif "back" in first_z_edge and "left" in first_z_edge:
                z_label_pos = [
                    xmin - z_label_offset * 0.8,
                    ymax,
                    (zmin + zmax) / 2,
                ]
            else:
                z_label_pos = [
                    xmax + z_label_offset - label_scale,
                    ymax + z_label_y_offset,
                    (zmin + zmax) / 2,
                ]

            _append_text_label(
                axis_labels[2],
                z_label_pos,
                label_scale,
                [90, 90, 0],
                text_direction="vertical_z",
                anchor_axis=2,
                anchor_value=(zmin + zmax) / 2,
            )

    if show_tick_numbers:

        x_reduced = x_ticks[::tick_reduction] if len(x_ticks) > 3 else x_ticks
        y_reduced = y_ticks[::tick_reduction] if len(y_ticks) > 3 else y_ticks
        z_reduced = z_ticks[::tick_reduction] if len(z_ticks) > 3 else z_ticks

        numbers_config = []

        for x_edge in edges_config.get("x_edges", []):
            if "front" in x_edge and "bottom" in x_edge:
                for x_val in x_reduced:
                    tick_text = _format_axis_tick_label(x_val)
                    numbers_config.append(
                        (
                            tick_text,
                            [x_val, ymin - x_number_offset, zmax],
                            number_scale,
                            "horizontal",
                            [0, 0, 180] if mirror_east_axis else [0, 0, 0],
                            0,
                            _display_x(x_val),
                        )
                    )
            elif "back" in x_edge and "bottom" in x_edge:
                for x_val in x_reduced:
                    tick_text = _format_axis_tick_label(x_val)
                    numbers_config.append(
                        (
                            tick_text,
                            [x_val, ymax + x_number_offset, zmax],
                            number_scale,
                            "horizontal",
                            [0, 0, 180] if mirror_east_axis else [0, 0, 0],
                            0,
                            _display_x(x_val),
                        )
                    )
            elif "front" in x_edge and "top" in x_edge:
                for x_val in x_reduced:
                    tick_text = _format_axis_tick_label(x_val)
                    numbers_config.append(
                        (
                            tick_text,
                            [x_val, ymin - x_number_offset, zmin],
                            number_scale,
                            "horizontal",
                            [0, 0, 180] if mirror_east_axis else [0, 0, 0],
                            0,
                            _display_x(x_val),
                        )
                    )
            elif "back" in x_edge and "top" in x_edge:
                for x_val in x_reduced:
                    tick_text = _format_axis_tick_label(x_val)
                    numbers_config.append(
                        (
                            tick_text,
                            [x_val, ymax + x_number_offset, zmin],
                            number_scale,
                            "horizontal",
                            [0, 0, 180] if mirror_east_axis else [0, 0, 0],
                            0,
                            _display_x(x_val),
                        )
                    )

        for y_edge in edges_config.get("y_edges", []):
            if "left" in y_edge and "bottom" in y_edge:
                for y_val in y_reduced:
                    tick_text = _format_axis_tick_label(y_val)
                    numbers_config.append(
                        (
                            tick_text,
                            [xmin - y_number_offset, y_val, zmax],
                            number_scale,
                            "vertical_y",
                            [0, 0, 0],
                            1,
                            y_val,
                        )
                    )
            elif "right" in y_edge and "bottom" in y_edge:
                for y_val in y_reduced:
                    tick_text = _format_axis_tick_label(y_val)
                    numbers_config.append(
                        (
                            tick_text,
                            [xmax + y_number_offset, y_val, zmax],
                            number_scale,
                            "vertical_y",
                            [0, 0, 0],
                            1,
                            y_val,
                        )
                    )
            elif "left" in y_edge and "top" in y_edge:
                for y_val in y_reduced:
                    tick_text = _format_axis_tick_label(y_val)
                    numbers_config.append(
                        (
                            tick_text,
                            [xmin - y_number_offset, y_val, zmin],
                            number_scale,
                            "vertical_y",
                            [0, 0, 0],
                            1,
                            y_val,
                        )
                    )
            elif "right" in y_edge and "top" in y_edge:
                for y_val in y_reduced:
                    tick_text = _format_axis_tick_label(y_val)
                    numbers_config.append(
                        (
                            tick_text,
                            [xmax + y_number_offset, y_val, zmin],
                            number_scale,
                            "vertical_y",
                            [0, 0, 0],
                            1,
                            y_val,
                        )
                    )

        for z_edge in edges_config.get("z_edges", []):
            if "front" in z_edge and "left" in z_edge:
                for z_val in z_reduced:
                    tick_text = _format_axis_tick_label(z_val)
                    numbers_config.append(
                        (
                            tick_text,
                            [
                                xmin - z_number_offset,
                                ymin - z_number_y_offset,
                                z_val,
                            ],
                            number_scale,
                            "vertical_z",
                            [0, 0, 0],
                            2,
                            z_val,
                        )
                    )
            elif "front" in z_edge and "right" in z_edge:
                for z_val in z_reduced:
                    tick_text = _format_axis_tick_label(z_val)
                    numbers_config.append(
                        (
                            tick_text,
                            [
                                xmax + z_number_offset,
                                ymin - z_number_y_offset,
                                z_val,
                            ],
                            number_scale,
                            "vertical_z",
                            [0, 0, 0],
                            2,
                            z_val,
                        )
                    )
            elif "back" in z_edge and "left" in z_edge:
                for z_val in z_reduced:
                    tick_text = _format_axis_tick_label(z_val)
                    numbers_config.append(
                        (
                            tick_text,
                            [
                                xmin - z_number_offset,
                                ymax,
                                z_val,
                            ],
                            number_scale,
                            "vertical_z",
                            [0, 90, 0],
                            2,
                            z_val,
                        )
                    )
            elif "back" in z_edge and "right" in z_edge:
                for z_val in z_reduced:
                    tick_text = _format_axis_tick_label(z_val)
                    numbers_config.append(
                        (
                            tick_text,
                            [
                                xmax + z_number_offset,
                                ymax + z_number_y_offset,
                                z_val,
                            ],
                            number_scale,
                            "vertical_z",
                            [0, 0, 0],
                            2,
                            z_val,
                        )
                    )

        for text, pos, scale, direction, orientation, anchor_axis, anchor_value in numbers_config:
            _append_text_label(
                text,
                pos,
                scale,
                orientation,
                direction,
                anchor_axis=anchor_axis,
                anchor_value=anchor_value,
            )

    if len(all_points) > 0:
        logger.info(f"✓ 3D текст: {len(all_points)//3} точек (оптимизировано)")

        text_rep = dash_vtk.GeometryRepresentation(
            [dash_vtk.PolyData(points=all_points, polys=all_polys)],
            property={"color": [0, 0, 0], "opacity": 1.0, "representation": 2},
        )

        return [text_rep]
    else:
        return []


# Sizes are percents of the box diagonal. The camera is reset to fit the box,
# so a percent gives the same on-screen size for any model, unit scale or cut.
FACING_AXES_DEFAULT_PERCENTS = {
    "label_size_pct": 1.6,
    "number_size_pct": 1.6,
    "tick_length_pct": 1.0,
    "gap_pct": 0.8,
}
_FACING_AXES_TARGET_TICKS = 5
_FACING_AXES_MAX_TICKS = 200
# vtk.js resetCamera: distance = (diagonal / 2) / sin(view angle / 2), angle 30 deg.
_RESET_CAMERA_DISTANCE_PER_DIAGONAL = 0.5 / math.sin(math.radians(15.0))


def _unit_vector(vector) -> np.ndarray:
    vector = np.asarray(vector, dtype=float)
    norm = float(np.linalg.norm(vector))
    return vector / norm if norm > 1e-12 else np.zeros_like(vector)


_SANS_FONT_FAMILIES = ("Arial", "Helvetica", "Liberation Sans", "DejaVu Sans")
# Height of a vtkVectorText digit; sans glyphs are scaled to it so text sizes
# and the layout tuned for vtkVectorText stay the same.
_VECTOR_TEXT_DIGIT_HEIGHT = 1.12


@functools.lru_cache(maxsize=1)
def _sans_font():
    """(FontProperties, scale) of the first installed Helvetica-like font, or None."""
    from matplotlib.font_manager import FontProperties, findfont
    from matplotlib.textpath import TextPath

    for family in _SANS_FONT_FAMILIES:
        try:
            font = FontProperties(fname=findfont(FontProperties(family=family), fallback_to_default=False))
        except ValueError:
            continue
        digit = TextPath((0, 0), "0", size=1.0, prop=font).get_extents()
        return font, _VECTOR_TEXT_DIGIT_HEIGHT / digit.height
    return None


def _sans_text_polydata(text: str):
    """Triangulated sans-serif text in the vtkVectorText frame (baseline at y=0), or None."""
    from matplotlib.textpath import TextPath

    sans_font = _sans_font()
    if sans_font is None:
        return None
    font, scale = sans_font
    points = vtk.vtkPoints()
    contours = vtk.vtkCellArray()
    for polygon in TextPath((0, 0), text, size=scale, prop=font).to_polygons(closed_only=True):
        polygon = np.asarray(polygon, dtype=float)[:-1]
        first = points.GetNumberOfPoints()
        for x, y in polygon:
            points.InsertNextPoint(x, y, 0.0)
        contours.InsertNextCell(len(polygon) + 1)
        for index in range(len(polygon)):
            contours.InsertCellPoint(first + index)
        contours.InsertCellPoint(first)
    outlines = vtk.vtkPolyData()
    outlines.SetPoints(points)
    outlines.SetLines(contours)
    triangulator = vtk.vtkContourTriangulator()
    triangulator.SetInputData(outlines)
    triangulator.Update()
    if triangulator.GetTriangulationError():
        return None
    return triangulator.GetOutput()


def _text_polydata(text: str):
    """Triangulated label text: a Helvetica-like font, vtkVectorText as the fallback."""
    output = _sans_text_polydata(text)
    if output is not None and output.GetNumberOfPolys() > 0:
        return output
    source = vtk.vtkVectorText()
    source.SetText(text)
    triangles = vtk.vtkTriangleFilter()
    triangles.SetInputConnection(source.GetOutputPort())
    triangles.Update()
    return triangles.GetOutput()


@functools.lru_cache(maxsize=512)
def _vector_text_glyphs(text: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Triangulated label text as 2D points centred on their box, polys and box size.

    Digits are about one unit high, so callers scale them by the target height.
    """
    from vtk.util.numpy_support import vtk_to_numpy

    output = _text_polydata(text)
    if output.GetNumberOfPoints() == 0 or output.GetNumberOfPolys() == 0:
        return np.zeros((0, 2)), np.zeros(0, dtype=np.int64), np.zeros(2)

    points = vtk_to_numpy(output.GetPoints().GetData())[:, :2].astype(float)
    polys = vtk_to_numpy(output.GetPolys().GetData()).astype(np.int64)
    low, high = points.min(axis=0), points.max(axis=0)
    points = points - 0.5 * (low + high)
    size = high - low
    for array in (points, polys, size):
        array.setflags(write=False)
    return points, polys, size


def _nice_step_at_least(value: float) -> float:
    """Smallest 1/2/5 x 10^n step that is not below `value`."""
    exponent = math.floor(math.log10(value))
    for fraction in (1.0, 2.0, 5.0, 10.0):
        step = fraction * 10**exponent
        if step >= value * (1.0 - 1e-9):
            return step
    return 10.0 ** (exponent + 1)


def _facing_axis_ticks(vmin: float, vmax: float, step=None) -> tuple[np.ndarray, float]:
    """Tick values at multiples of the step; blank or unusable steps use a nice step."""
    span = float(vmax) - float(vmin)
    auto_step = _nice_step(span / _FACING_AXES_TARGET_TICKS)
    step = _positive_override(step, auto_step)
    if span / step > _FACING_AXES_MAX_TICKS:
        step = auto_step
    first = math.ceil(float(vmin) / step - 1e-9)
    last = math.floor(float(vmax) / step + 1e-9)
    return np.arange(first, last + 1) * step, step


def _tick_label_stride(step_on_screen: np.ndarray, label_size: np.ndarray, gap: float, count: int) -> int:
    """Smallest stride so that labels that many ticks apart do not overlap on screen."""
    spacing = np.abs(np.asarray(step_on_screen, dtype=float))
    for stride in range(1, max(count, 1) + 1):
        if (
            spacing[0] * stride >= label_size[0] + gap
            or spacing[1] * stride >= label_size[1] + gap
        ):
            return stride
    return max(count, 1)


def _line_segments_representation(segments, color) -> "dash_vtk.GeometryRepresentation":
    points = np.asarray(segments, dtype=float).reshape((-1, 3))
    count = len(segments)
    lines = np.column_stack(
        [np.full(count, 2), np.arange(0, 2 * count, 2), np.arange(1, 2 * count, 2)]
    )
    return dash_vtk.GeometryRepresentation(
        [dash_vtk.PolyData(points=points.ravel().tolist(), lines=lines.ravel().tolist())],
        property={"color": color, "lineWidth": 1, "opacity": 1.0},
    )


def _box_edge_segments(box: np.ndarray) -> list:
    """All 12 edges of an axis-aligned box given as a (3, 2) array."""
    segments = []
    for axis in range(3):
        p_axis, q_axis = (axis + 1) % 3, (axis + 2) % 3
        for p_side in (0, 1):
            for q_side in (0, 1):
                start = np.empty(3)
                start[axis] = box[axis, 0]
                start[p_axis] = box[p_axis, p_side]
                start[q_axis] = box[q_axis, q_side]
                end = start.copy()
                end[axis] = box[axis, 1]
                segments.append((start, end))
    return segments


def _box_wall_grid_segments(box: np.ndarray, ticks_per_axis) -> list:
    """Grid lines at tick values on every box wall except the top (Z minimum).

    Same walls as the fixed-mode grid; the top stays open for the relief.
    Each wall's lines are moved slightly outward so they do not z-fight with
    the model faces lying on the wall.
    """
    wall_offset = _GRID_WALL_OFFSET_PER_DIAGONAL * float(np.linalg.norm(box[:, 1] - box[:, 0]))
    segments = []
    for axis in range(3):
        for side in (0, 1):
            if axis == 2 and side == 0:
                continue
            wall = box[axis, side] + (wall_offset if side else -wall_offset)
            for in_plane, across in (
                ((axis + 1) % 3, (axis + 2) % 3),
                ((axis + 2) % 3, (axis + 1) % 3),
            ):
                for value in ticks_per_axis[in_plane]:
                    if not box[in_plane, 0] < value < box[in_plane, 1]:
                        continue
                    start = np.empty(3)
                    start[axis] = wall
                    start[in_plane] = value
                    start[across] = box[across, 0]
                    end = start.copy()
                    end[across] = box[across, 1]
                    segments.append((start, end))
    return segments


def _vtk_js_axis_ticks(vmin: float, vmax: float, count: int = 5) -> np.ndarray:
    """Tick values of d3 `scaleLinear().ticks(count)`, which vtk.js cube axes use."""
    span = float(vmax) - float(vmin)
    if not math.isfinite(span) or span <= 0.0:
        return np.zeros(0)
    raw_step = span / count
    power = math.floor(math.log10(raw_step))
    error = raw_step / 10**power
    if error >= math.sqrt(50):
        factor = 10
    elif error >= math.sqrt(10):
        factor = 5
    elif error >= math.sqrt(2):
        factor = 2
    else:
        factor = 1
    step = factor * 10.0**power
    first = math.ceil(float(vmin) / step - 1e-9)
    last = math.floor(float(vmax) / step + 1e-9)
    return np.arange(first, last + 1) * step


def create_native_axes_frame(
    bounds,
    *,
    show_grid: bool = True,
    frame_color=(0.0, 0.0, 0.0),
    grid_color=(0.6, 0.6, 0.6),
) -> list:
    """Full box frame and wall grid drawn together with the vtk.js cube axes.

    vtk.js draws its box lines and grid only on the faces turned away from
    the camera; this frame keeps the whole box visible from any side.
    """
    box = np.asarray(bounds, dtype=float).reshape((3, 2))
    if not np.all(np.isfinite(box)) or np.any(box[:, 1] <= box[:, 0]):
        return []
    representations = []
    if show_grid:
        ticks = [_vtk_js_axis_ticks(box[axis, 0], box[axis, 1]) for axis in range(3)]
        grid_segments = _box_wall_grid_segments(box, ticks)
        if grid_segments:
            representations.append(_line_segments_representation(grid_segments, list(grid_color)))
    representations.append(_line_segments_representation(_box_edge_segments(box), list(frame_color)))
    return representations


def create_camera_facing_axes(
    bounds,
    camera_position,
    *,
    focal_point=(0.0, 0.0, 0.0),
    view_up=(0.0, 0.0, -1.0),
    axis_titles=_NORTH_EAST_DOWN_AXIS_TITLES,
    style: dict | None = None,
    frame_color=(0.0, 0.0, 0.0),
    grid_color=(0.6, 0.6, 0.6),
) -> list:
    """Box axes whose text faces the start camera.

    `bounds` and the camera are scene coordinates as sent to dash_vtk before
    its camera reset. Axes go on outline edges of the box (one adjacent face
    turned towards the camera, one away), so the model never covers them. Frame
    edges over the model's front are optional; grid lines sit just outside the walls.

    Style keys: label_size_pct, number_size_pct, tick_length_pct, gap_pct
    (percents of the box diagonal), x/y/z_tick_step (blank = automatic) and grid.
    """
    style = style or {}
    box = np.asarray(bounds, dtype=float).reshape((3, 2))
    spans = box[:, 1] - box[:, 0]
    if not np.all(np.isfinite(box)) or np.any(spans <= 0.0):
        return []
    diagonal = float(np.linalg.norm(spans))
    center = box.mean(axis=1)
    axis_units = np.eye(3)

    direction = _unit_vector(np.asarray(focal_point, dtype=float) - np.asarray(camera_position, dtype=float))
    if not direction.any():
        direction = np.array([1.0, 0.0, 0.0])
    right = _unit_vector(np.cross(direction, view_up))
    if not right.any():
        right = _unit_vector(np.cross(direction, (1.0, 0.0, 0.0)))
    up = np.cross(right, direction)
    eye = center - direction * diagonal * _RESET_CAMERA_DISTANCE_PER_DIAGONAL

    def size_setting(key: str) -> float:
        percent = _coerce_float_setting(
            style.get(key), FACING_AXES_DEFAULT_PERCENTS[key], 0.05, 20.0
        )
        return percent / 100.0 * diagonal

    title_height = size_setting("label_size_pct")
    number_height = size_setting("number_size_pct")
    tick_length = size_setting("tick_length_pct")
    gap = size_setting("gap_pct")

    def to_screen(vector) -> np.ndarray:
        return np.array([np.dot(vector, right), np.dot(vector, up)])

    def screen_half_extent(box_size, normal) -> float:
        return 0.5 * (box_size[0] * abs(normal[0]) + box_size[1] * abs(normal[1]))

    def label_sizes(values) -> list:
        return [
            _vector_text_glyphs(_format_axis_tick_label(value))[2] * number_height
            for value in values
        ]

    def label_stride(axis: int, values, step: float) -> int:
        sizes = label_sizes(values)
        largest = np.max(np.asarray(sizes), axis=0) if sizes else np.zeros(2)
        return _tick_label_stride(to_screen(axis_units[axis]) * step, largest, gap, len(values))

    ticks_and_steps = []
    for axis, name in enumerate("xyz"):
        manual_step = style.get(f"{name}_tick_step")
        values, step = _facing_axis_ticks(box[axis, 0], box[axis, 1], manual_step)
        if _positive_override(manual_step, 0.0) <= 0.0:
            # An automatic step grows until its labels fit on screen; a manual
            # step keeps every tick and only thins the labels below.
            for _attempt in range(10):
                stride = label_stride(axis, values, step)
                if stride == 1:
                    break
                wider_values, wider_step = _facing_axis_ticks(
                    box[axis, 0], box[axis, 1], _nice_step_at_least(step * stride)
                )
                if len(wider_values) < 2:
                    # No nice step leaves two ticks: keep only the labelled ones.
                    values = values[np.round(values / step).astype(int) % stride == 0]
                    step *= stride
                    break
                values, step = wider_values, wider_step
        ticks_and_steps.append((values, step))

    # front[axis, side]: the face at box[axis, side] is turned towards the camera.
    front = np.stack([eye < box[:, 0], eye > box[:, 1]], axis=1)
    edges = []
    for axis in range(3):
        p_axis, q_axis = (axis + 1) % 3, (axis + 2) % 3
        for p_side in (0, 1):
            for q_side in (0, 1):
                start = np.empty(3)
                start[axis] = box[axis, 0]
                start[p_axis] = box[p_axis, p_side]
                start[q_axis] = box[q_axis, q_side]
                end = start.copy()
                end[axis] = box[axis, 1]
                mid = 0.5 * (start + end)

                along = to_screen(axis_units[axis])
                radial = to_screen(mid - center)
                if np.linalg.norm(along) < 1e-6:
                    normal = _unit_vector(radial)
                else:
                    normal = _unit_vector(np.array([-along[1], along[0]]))
                    if np.dot(normal, radial) < 0.0:
                        normal = -normal
                edges.append(
                    {
                        "axis": axis,
                        "start": start,
                        "end": end,
                        "mid": mid,
                        "front_faces": int(front[p_axis, p_side]) + int(front[q_axis, q_side]),
                        "normal": normal,
                        "offset": normal[0] * right + normal[1] * up,
                    }
                )

    def axis_edge_candidates(axis: int) -> list:
        same_axis = [edge for edge in edges if edge["axis"] == axis]
        return (
            [edge for edge in same_axis if edge["front_faces"] == 1]
            or [edge for edge in same_axis if edge["front_faces"] == 0]
            or same_axis
        )

    # Z goes on the leftmost outline edge, X and Y on the lowest ones.
    axis_edges = {
        axis: min(
            axis_edge_candidates(axis),
            key=lambda edge, axis=axis: to_screen(edge["mid"] - center)[0 if axis == 2 else 1],
        )
        for axis in (2, 0, 1)
    }

    # Edges between two camera-facing faces lie over the model front; they are
    # drawn only with the full frame. Ticks and labels stay on outline edges.
    frame_segments = [
        (edge["start"], edge["end"])
        for edge in edges
        if edge["front_faces"] < 2 or style.get("front_edges", True)
    ]
    grid_segments = (
        _box_wall_grid_segments(box, [values for values, _step in ticks_and_steps])
        if style.get("grid", True)
        else []
    )

    text_points = []
    text_polys = []
    text_point_count = 0
    # Screen rectangles (centre, half size) of placed text; tick labels that
    # would overlap one, e.g. at a corner shared by two axes, are skipped.
    occupied = []

    def claim_screen_area(anchor, box_size, required: bool) -> bool:
        center_on_screen = to_screen(anchor - center)
        half_size = 0.5 * np.asarray(box_size, dtype=float) + 0.25 * gap
        overlaps = any(
            np.all(np.abs(center_on_screen - other_center) < half_size + other_half)
            for other_center, other_half in occupied
        )
        if overlaps and not required:
            return False
        occupied.append((center_on_screen, half_size))
        return True

    def add_text(text: str, anchor, height: float, text_right, text_up) -> None:
        nonlocal text_point_count
        glyph_points, glyph_polys, _size = _vector_text_glyphs(text)
        if glyph_points.size == 0:
            return
        world = anchor + height * (
            glyph_points[:, [0]] * np.asarray(text_right)
            + glyph_points[:, [1]] * np.asarray(text_up)
        )
        # vtkTriangleFilter output: [3, i, j, k] per triangle.
        cells = glyph_polys.reshape((-1, 4)).copy()
        cells[:, 1:] += text_point_count
        text_points.append(world)
        text_polys.append(cells.ravel())
        text_point_count += len(world)

    for axis, edge in axis_edges.items():
        values, step = ticks_and_steps[axis]
        normal, offset = edge["normal"], edge["offset"]
        labels = [_format_axis_tick_label(value) for value in values]
        stride = label_stride(axis, values, step)

        number_depth = 0.0
        for value, label, label_size in zip(values, labels, label_sizes(values)):
            point = edge["start"].copy()
            point[axis] = value
            frame_segments.append((point, point + offset * tick_length))
            if round(value / step) % stride:
                continue
            half_extent = screen_half_extent(label_size, normal)
            anchor = point + offset * (tick_length + gap + half_extent)
            if not claim_screen_area(anchor, label_size, required=False):
                continue
            number_depth = max(number_depth, 2.0 * half_extent)
            add_text(label, anchor, number_height, right, up)

        title = axis_titles[axis]
        title_size = _vector_text_glyphs(title)[2] * title_height
        if axis == 2:
            # Vertical axis: the title reads bottom-to-top along the edge.
            title_right, title_up = up, -right
            title_size = title_size[::-1]
        else:
            title_right, title_up = right, up
        title_extent = screen_half_extent(title_size, normal)
        anchor = edge["mid"] + offset * (tick_length + gap + number_depth + gap + title_extent)
        claim_screen_area(anchor, title_size, required=True)
        add_text(title, anchor, title_height, title_right, title_up)

    representations = []
    if grid_segments:
        representations.append(_line_segments_representation(grid_segments, list(grid_color)))
    representations.append(_line_segments_representation(frame_segments, list(frame_color)))
    if text_points:
        representations.append(
            dash_vtk.GeometryRepresentation(
                [
                    dash_vtk.PolyData(
                        points=np.concatenate(text_points).ravel().tolist(),
                        polys=np.concatenate(text_polys).tolist(),
                    )
                ],
                property={"color": [0, 0, 0], "opacity": 1.0, "representation": 2},
            )
        )
    return representations


SCENE_AXES_SLOT_COUNT = 4
STATION_MARKERS_REPRESENTATION_ID = "vtk-station-markers"
_POLYDATA_CELL_PROPS = ("verts", "lines", "polys", "strips")


def _placeholder_representation(anchor_point) -> "dash_vtk.GeometryRepresentation":
    """A representation that draws nothing: one point, no cells."""
    return dash_vtk.GeometryRepresentation(
        [dash_vtk.PolyData(points=[float(value) for value in anchor_point])],
        showCubeAxes=False,
    )


def _scene_slots(surface_representation, axes_representations, marker_representation, anchor_point) -> list:
    """Scene representations in fixed slots with stable ids for every render.

    dash_vtk 0.0.9 leaves the vtkCubeAxesActor of a removed representation
    subscribed to the camera; the next camera change throws in
    `getViewMatrix`, and Dash then reverts the last UI change. With the same
    slots in every axes mode React only updates representations and never
    removes one. A reused PolyData keeps cell arrays that its new props omit,
    so every slot sends all of them.
    """
    if len(axes_representations) > SCENE_AXES_SLOT_COUNT:
        raise ValueError(f"At most {SCENE_AXES_SLOT_COUNT} axes representations fit the scene slots")

    slots = [(MODEL_SURFACE_REPRESENTATION_ID, surface_representation)]
    for index in range(SCENE_AXES_SLOT_COUNT):
        representation = (
            axes_representations[index] if index < len(axes_representations) else None
        )
        slots.append((f"vtk-axes-slot-{index}", representation))
    slots.append((STATION_MARKERS_REPRESENTATION_ID, marker_representation))

    scene_children = []
    for slot_id, representation in slots:
        if representation is None:
            representation = _placeholder_representation(anchor_point)
        representation.id = slot_id
        for poly_data in representation.children:
            if isinstance(poly_data, dash_vtk.PolyData):
                for prop_name in _POLYDATA_CELL_PROPS:
                    if getattr(poly_data, prop_name, None) is None:
                        setattr(poly_data, prop_name, [])
        scene_children.append(representation)
    return scene_children


def _build_axes_representations(
    *,
    show_axes: bool,
    axes_mode: str,
    bounds,
    mirror_east_axis: bool,
    legacy_overrides: dict,
    facing_style: dict | None = None,
    native_style: dict | None = None,
    line_tone: str = DEFAULT_AXES_LINE_TONE,
) -> list:
    """Scene representations for the selected axes mode.

    Native axes labels are props of the model surface representation (see
    `_native_cube_axes_props`); here the native mode adds frame and grid.
    """
    if not show_axes or axes_mode == AXES_MODE_OFF:
        return []

    frame_color, grid_color = axes_line_colors(line_tone)
    if axes_mode == AXES_MODE_NATIVE:
        xmin, xmax, ymin, ymax, zmin, zmax = bounds
        return create_native_axes_frame(
            (ymin, ymax, xmin, xmax, zmin, zmax),
            show_grid=bool((native_style or {}).get("grid", True)),
            frame_color=frame_color,
            grid_color=grid_color,
        )

    if axes_mode == AXES_MODE_FACING:
        camera_position, view_up = compute_start_camera(
            bounds,
            north_east_down=True,
            view_corner=(facing_style or {}).get("view_corner", DEFAULT_VIEW_CORNER),
        )
        xmin, xmax, ymin, ymax, zmin, zmax = bounds
        return create_camera_facing_axes(
            (ymin, ymax, xmin, xmax, zmin, zmax),
            camera_position,
            view_up=view_up,
            style=facing_style,
            frame_color=frame_color,
            grid_color=grid_color,
        )

    axes_style = _apply_axes_style_overrides(
        compute_auto_axes_style(bounds),
        **legacy_overrides,
    )
    return create_publication_axes_system(
        bounds=bounds,
        major_tick_spacing_x=axes_style["major_tick_spacing_x"],
        major_tick_spacing_y=axes_style["major_tick_spacing_y"],
        major_tick_spacing_z=axes_style["major_tick_spacing_z"],
        minor_grid_divisions=1,
        show_frame=True,
        show_grid=True,
        show_ticks=True,
        show_labels=True,
        show_numbers=True,
        visible_edges=_DEFAULT_PUBLICATION_AXIS_EDGES,
        grid_walls=["bottom", "front", "left", "right", "back"],
        frame_color=frame_color,
        grid_color=grid_color,
        tick_color=frame_color,
        tick_length=axes_style["tick_length"],
        label_scale=axes_style["label_scale"],
        number_scale=axes_style["number_scale"],
        label_offset=axes_style["label_offset"],
        number_offset=axes_style["number_offset"],
        text_decimation=0.1,
        tick_number_reduction=axes_style["tick_number_reduction"],
        axis_labels=_DEFAULT_PUBLICATION_AXIS_LABELS,
        mirror_east_axis=mirror_east_axis,
        verbose=False,
    )


def create_vtk_visualization(
    dataset,
    field_name=None,
    data_type="Point",
    show_edges=True,
    edge_color="#111827",
    lighting_enabled=False,
    lighting_ambient=0.35,
    lighting_diffuse=0.75,
    show_axes=True,
    hide_air_cells=False,
    colormap="jet",
    invert_colors=True,
    colormap_nodes=None,
    clip_x_start=0,
    clip_x_end=0,
    clip_y_start=0,
    clip_y_end=0,
    clip_z_start=0,
    clip_z_end=0,
    clip_bounds=None,
    use_profile=False,
    extend_direction="x",
    invert_cut=True,
    cut_stations_by_profile=True,
    station_cut_tolerance_km=None,
    show_stations=False,
    station_coords=None,
    profile_points=None,
    color_range=None,
    station_marker_shape="pyramid",
    station_marker_size_percent=DEFAULT_STATION_MARKER_SIZE_PERCENT,
    station_marker_color="#4b5563",
    mirror_east_axis=True,
    resistivity_intervals=None,
    axis_label_scale=None,
    axis_number_scale=None,
    axis_tick_length=None,
    axis_label_offset=None,
    axis_x_tick_spacing=None,
    axis_y_tick_spacing=None,
    axis_z_tick_spacing=None,
    axes_mode=AXES_MODE_LEGACY,
    native_axes_style=None,
    facing_axes_style=None,
    axes_line_tone=DEFAULT_AXES_LINE_TONE,
):
    """Визуализация как в OilCaseX - через PolyData напрямую"""

    try:
        if dataset is None:
            return _vtk_visualization_payload(
                status_children=[
                    html.P(
                        bound_text(message("vis.status.no_model"), "vtk-no-model"),
                        style={"color": "#92400e", "fontWeight": 500},
                    )
                ]
            )

        if dataset.IsA("vtkRectilinearGrid"):
            clipped_dataset = clip_dataset_by_cells(
                dataset,
                clip_cells_x=(clip_x_start, clip_x_end),
                clip_cells_y=(clip_y_start, clip_y_end),
                clip_cells_z=(clip_z_start, clip_z_end),
            )
        elif clip_bounds is not None and len(clip_bounds) == 6:
            clipped_dataset = clip_unstructured_by_box_overlap(dataset, clip_bounds)
        else:
            bounds = (
                list(clip_bounds)
                if clip_bounds is not None and len(clip_bounds) == 6
                else list(dataset.GetBounds())
            )
            vertical_clip = bool((clip_z_start or 0) > 0 or (clip_z_end or 0) > 0)
            vertical_bounds = None
            if vertical_clip:
                vertical_edges = get_unstructured_vertical_edges(dataset)
                if vertical_edges.size >= 2:
                    z_low, z_high = _axis_extent(
                        vertical_edges.size,
                        (clip_z_start, clip_z_end),
                    )
                    vertical_bounds = (
                        max(bounds[4], float(vertical_edges[z_low]))
                        if (clip_z_start or 0) > 0
                        else float(bounds[4]),
                        min(bounds[5], float(vertical_edges[z_high]))
                        if (clip_z_end or 0) > 0
                        else float(bounds[5]),
                    )
                else:
                    vertical_clip = False
                    logger.warning(
                        "DHEXA vertical layers could not be determined; "
                        "Z clipping was skipped"
                    )

            horizontal_clip = any(
                (value or 0) > 0
                for value in (
                    clip_x_start,
                    clip_x_end,
                    clip_y_start,
                    clip_y_end,
                )
            )
            horizontal_bounds = get_unstructured_horizontal_clip_bounds(
                dataset,
                clip_cells_x=(clip_x_start, clip_x_end),
                clip_cells_y=(clip_y_start, clip_y_end),
            )
            box_bounds = list(bounds)
            if clip_bounds is None and horizontal_clip and horizontal_bounds is not None:
                box_bounds[:4] = horizontal_bounds

            if clip_bounds is not None or (horizontal_clip and horizontal_bounds is not None):
                if vertical_bounds is not None:
                    full_bounds = dataset.GetBounds()
                    box_bounds[4] = float(full_bounds[4])
                    box_bounds[5] = float(full_bounds[5])
                clipped_dataset = clip_unstructured_by_box(
                    dataset,
                    (box_bounds[0], box_bounds[2], box_bounds[4]),
                    (box_bounds[1], box_bounds[3], box_bounds[5]),
                )
            else:
                clipped_dataset = dataset

            if vertical_bounds is not None:
                clipped_dataset = _clip_unstructured_by_vertical_centers(
                    clipped_dataset,
                    vertical_bounds[0],
                    vertical_bounds[1],
                )

            if horizontal_clip and horizontal_bounds is None:
                logger.warning(
                    "Horizontal cell-count clipping is not applicable to "
                    "this unstructured grid"
                )

        if hide_air_cells and use_profile:
            clipped_dataset = _filter_air_cells_for_visualization(clipped_dataset)

        marker_station_coords = station_coords
        if use_profile:
            try:
                logger.info("🔄 Приеняе профильную обрезку...")
                clipping_profile_points = profile_points
                preserve_profile_order = clipping_profile_points is not None
                if clipping_profile_points is None:
                    clipping_profile_points = station_coords
                cut_polyline = _profile_cut_polyline(
                    clipping_profile_points,
                    pv.wrap(clipped_dataset).bounds,
                    extend_direction,
                    preserve_profile_order,
                )
                clipped_dataset = clip_by_profile_pyvista(
                    clipped_dataset,
                    clipping_profile_points,
                    extend_direction,
                    invert_cut,
                    preserve_profile_order=preserve_profile_order,
                )
                logger.info("✓ Профильная обрезка успешно применена")
                if cut_stations_by_profile and station_coords is not None and len(station_coords):
                    station_array = np.asarray(station_coords, dtype=float)
                    tolerance = _coerce_float_setting(
                        station_cut_tolerance_km, DEFAULT_STATION_CUT_TOLERANCE_KM, 0.0
                    )
                    keep = profile_cut_keep_mask(
                        station_array[:, :2], cut_polyline, invert_cut, tolerance
                    )
                    marker_station_coords = station_array[keep]
                    logger.info(
                        "Stations kept by the profile cut: %d of %d (tolerance %.3f km)",
                        int(keep.sum()),
                        len(station_array),
                        tolerance,
                    )
            except Exception as e:
                logger.exception(f"❌ Ошибка профильной обрезки: {e}")

        display_dataset = (
            _filter_air_cells_for_visualization(clipped_dataset)
            if hide_air_cells and not use_profile
            else clipped_dataset
        )
        visible_intervals = _coerce_resistivity_intervals(resistivity_intervals)
        interval_status_children = []
        if visible_intervals:
            interval_dataset = _filter_resistivity_intervals_for_visualization(
                display_dataset,
                visible_intervals,
            )
            if interval_dataset is None:
                # An empty scene would drop the fixed representation slots.
                visible_intervals = []
                interval_status_children = [
                    html.P(
                        bound_text(message("vis.status.empty_intervals"), "vtk-empty-intervals"),
                        style={"color": "#92400e", "fontWeight": 500},
                    )
                ]
            else:
                display_dataset = interval_dataset

        display_dataset = _materialize_blanking(display_dataset)

        geometry_filter = vtk.vtkGeometryFilter()
        geometry_filter.SetInputData(display_dataset)
        geometry_filter.Update()
        surface_data = geometry_filter.GetOutput()
        bounds = (
            surface_data.GetBounds()
            if surface_data is not None and surface_data.GetNumberOfPoints() > 0
            else display_dataset.GetBounds()
        )
        mirror_center_x = 0.5 * (float(bounds[0]) + float(bounds[1]))
        axes_mode = normalize_axes_mode(axes_mode)
        north_east_down = axes_mode in _NORTH_EAST_DOWN_AXES_MODES
        mirror_east_axis = bool(mirror_east_axis) and not north_east_down
        surface_axes_props = _native_cube_axes_props(
            show_axes and axes_mode == AXES_MODE_NATIVE,
            native_axes_style,
        )
        legacy_axes_overrides = {
            "label_scale": axis_label_scale,
            "number_scale": axis_number_scale,
            "tick_length": axis_tick_length,
            "label_offset": axis_label_offset,
            "x_tick_spacing": axis_x_tick_spacing,
            "y_tick_spacing": axis_y_tick_spacing,
            "z_tick_spacing": axis_z_tick_spacing,
        }

        from vtk.util.numpy_support import vtk_to_numpy

        # Same flat lists as a per-point/per-cell Python loop, built with numpy
        # (the loop took ~0.9 s per render on 230k surface cells).
        vtk_points = surface_data.GetPoints()
        point_array = (
            vtk_to_numpy(vtk_points.GetData()).astype(float).reshape((-1, 3))
            if vtk_points is not None
            else np.empty((0, 3), dtype=float)
        )
        if north_east_down:
            point_array = point_array[:, [1, 0, 2]]
        elif mirror_east_axis:
            point_array[:, 0] = 2.0 * mirror_center_x - point_array[:, 0]
        points = point_array.ravel().tolist()
        # Placeholder slots sit on a model point so they do not change the camera bounds.
        scene_anchor = points[:3] if len(points) >= 3 else [0.0, 0.0, 0.0]

        if (
            surface_data.GetNumberOfVerts() == 0
            and surface_data.GetNumberOfLines() == 0
            and surface_data.GetNumberOfStrips() == 0
        ):
            # Polygon-only surface: VTK stores exactly the [n, id0, ..., idn-1] list.
            polys = vtk_to_numpy(surface_data.GetPolys().GetData()).tolist()
        else:
            polys = []
            for i in range(surface_data.GetNumberOfCells()):
                cell = surface_data.GetCell(i)
                if cell.GetCellType() in [vtk.VTK_TRIANGLE, vtk.VTK_QUAD, vtk.VTK_POLYGON]:
                    cell_points = []
                    for j in range(cell.GetNumberOfPoints()):
                        cell_points.append(cell.GetPointId(j))
                    polys.extend([len(cell_points)] + cell_points)

        station_coords = marker_station_coords
        show_station_markers = bool(
            show_stations and station_coords is not None and len(station_coords) > 0
        )
        marker_shape_value = _normalize_station_marker_shape(station_marker_shape)
        marker_size_percent_value = _coerce_station_marker_size_percent(
            station_marker_size_percent
        )
        marker_color_value = station_marker_color or "#4b5563"

        station_marker_representation = None
        if show_station_markers:
            marker_size = _station_marker_radius(bounds, marker_size_percent_value)
            projection_surface = (
                _get_unstructured_station_projection_surface(dataset)
                if dataset.IsA("vtkUnstructuredGrid")
                else None
            )
            projected_station_coords = _project_station_coords_to_model_surface(
                dataset,
                projection_surface,
                station_coords,
            )
            marker_coords = (
                projected_station_coords
                if projected_station_coords is not None
                else np.asarray(station_coords, dtype=float)
            )
            if north_east_down:
                marker_coords = _swap_east_north_for_visualization(marker_coords)
            elif mirror_east_axis:
                marker_coords = _mirror_east_coordinates_for_visualization(
                    marker_coords,
                    center_x=mirror_center_x,
                )
            logger.info(
                "Station markers: shape=%s size=%.3f (%s%% of model diagonal) color=%s count=%d",
                marker_shape_value,
                marker_size,
                marker_size_percent_value,
                marker_color_value,
                len(marker_coords),
            )
            station_marker_representation = create_station_markers(
                marker_coords,
                z_position=float(bounds[5]) if bounds is not None else 0.0,
                marker_size=marker_size,
                marker_shape=marker_shape_value,
                marker_color=marker_color_value,
                materialize_geometry=True,
            )

        if field_name:

            if data_type == "Cell":
                field_array = surface_data.GetCellData().GetArray(field_name)
            else:
                field_array = surface_data.GetPointData().GetArray(field_name)

            if field_array:

                raw_values = []
                for i in range(field_array.GetNumberOfTuples()):
                    raw_values.append(field_array.GetValue(i))

                raw_values = np.array(raw_values)

                data_range = _coerce_resistivity_color_range(color_range, raw_values)
                data_range_log = [
                    float(np.log10(data_range[0])),
                    float(np.log10(data_range[1])),
                ]
                raw_values_clean = np.where(
                    (raw_values <= 0) | np.isnan(raw_values) | np.isinf(raw_values),
                    data_range[0],
                    raw_values,
                )
                normal_values = np.clip(
                    raw_values_clean, data_range[0], data_range[1]
                )
                normal_values_log = np.log10(normal_values)
                logger.info(f"Пределы цвета: {data_range}")

                if data_type == "Cell":
                    cell_scalars = list(normal_values_log)
                else:
                    cell_scalars = []
                    poly_idx = 0

                    while poly_idx < len(polys):
                        if poly_idx < len(polys):
                            num_points_in_cell = polys[poly_idx]

                            if poly_idx + num_points_in_cell < len(polys):

                                cell_point_indices = polys[
                                    poly_idx + 1 : poly_idx + 1 + num_points_in_cell
                                ]

                                valid_indices = [
                                    idx
                                    for idx in cell_point_indices
                                    if 0 <= idx < len(normal_values_log)
                                ]

                                if valid_indices:

                                    cell_values = [
                                        normal_values_log[idx] for idx in valid_indices
                                    ]
                                    avg_value = sum(cell_values) / len(cell_values)
                                    cell_scalars.append(avg_value)
                                else:

                                    avg_log = np.mean(normal_values_log)
                                    cell_scalars.append(avg_log)
                                    logger.info(
                                        f"Предупреждение: нет валидных индексов для ячейки {len(cell_scalars)}"
                                    )

                                poly_idx += num_points_in_cell + 1
                            else:
                                break
                        else:
                            break

                logger.info(
                    f"Создано скалярных значений для ячеек: {len(cell_scalars)}"
                )
                logger.info(f"Количество полигонов: {surface_data.GetNumberOfCells()}")

                expected_cells = surface_data.GetNumberOfCells()
                if len(cell_scalars) != expected_cells:
                    logger.info(
                        f"ВНМАНЕ: Несоответствие количества скаляров ({len(cell_scalars)}) и ячеек ({expected_cells})"
                    )

                    if len(cell_scalars) < expected_cells:

                        avg_scalar = np.mean(cell_scalars) if cell_scalars else 0
                        cell_scalars.extend(
                            [avg_scalar] * (expected_cells - len(cell_scalars))
                        )
                    else:

                        cell_scalars = cell_scalars[:expected_cells]

                representations = []

                # vtk.js knows only its built-in presets by name, so cells get
                # ready RGB colours (Uint8 scalars are drawn as-is).
                cell_rgb = rgb_bytes(
                    cell_scalars,
                    data_range_log,
                    _resolve_colormap(colormap, invert_colors, colormap_nodes),
                )

                representations.append(
                    dash_vtk.GeometryRepresentation(
                        [
                            dash_vtk.PolyData(
                                points=points,
                                polys=polys,
                                children=[
                                    dash_vtk.CellData(
                                        [
                                            dash_vtk.DataArray(
                                                registration="setScalars",
                                                name="resistivity_rgb",
                                                type="Uint8Array",
                                                numberOfComponents=3,
                                                values=cell_rgb,
                                            )
                                        ]
                                    )
                                ],
                            )
                        ],
                        mapper={"scalarVisibility": True},
                        property=_surface_material_property(
                            lighting_enabled=lighting_enabled,
                            ambient=lighting_ambient,
                            diffuse=lighting_diffuse,
                            show_edges=show_edges,
                            edge_color=edge_color,
                        ),
                        **surface_axes_props,
                    )
                )

                representations = _scene_slots(
                    representations[0],
                    _build_axes_representations(
                        show_axes=show_axes,
                        axes_mode=axes_mode,
                        bounds=bounds,
                        mirror_east_axis=mirror_east_axis,
                        legacy_overrides=legacy_axes_overrides,
                        facing_style=facing_axes_style,
                        native_style=native_axes_style,
                        line_tone=axes_line_tone,
                    ),
                    station_marker_representation,
                    scene_anchor,
                )
                if station_marker_representation is not None:
                    logger.info("Station markers added to colored view")

                colorbar_img_src = create_matplotlib_colorbar(
                    data_range=data_range,
                    colormap_name=colormap,
                    title=r"$\rho$, $\Omega\cdot$m",
                    invert_colors=invert_colors,
                    colormap_nodes=colormap_nodes,
                    visible_intervals=visible_intervals,
                )

                return _vtk_visualization_payload(
                    scene_children=representations,
                    colorbar_children=[
                        html.Img(
                            src=colorbar_img_src,
                            style={"display": "block", "maxHeight": "100%"},
                        )
                    ],
                    status_children=interval_status_children,
                    bounds=bounds,
                    north_east_down=north_east_down,
                )
            else:
                neutral_cell_scalars = [0.0] * surface_data.GetNumberOfCells()
                missing_field_representations = [
                    dash_vtk.GeometryRepresentation(
                        [
                            dash_vtk.PolyData(
                                points=points,
                                polys=polys,
                                children=[
                                    dash_vtk.CellData(
                                        [
                                            dash_vtk.DataArray(
                                                registration="setScalars",
                                                name="plain_cells",
                                                values=neutral_cell_scalars,
                                            )
                                        ]
                                    )
                                ],
                            )
                        ],
                        mapper={"scalarVisibility": False},
                        property=_surface_material_property(
                            lighting_enabled=lighting_enabled,
                            ambient=lighting_ambient,
                            diffuse=lighting_diffuse,
                            show_edges=show_edges,
                            edge_color=edge_color,
                            color=[0.7, 0.7, 0.7],
                        ),
                        **surface_axes_props,
                    )
                ]
                missing_field_representations = _scene_slots(
                    missing_field_representations[0],
                    _build_axes_representations(
                        show_axes=show_axes,
                        axes_mode=axes_mode,
                        bounds=bounds,
                        mirror_east_axis=mirror_east_axis,
                        legacy_overrides=legacy_axes_overrides,
                        facing_style=facing_axes_style,
                        native_style=native_axes_style,
                        line_tone=axes_line_tone,
                    ),
                    station_marker_representation,
                    scene_anchor,
                )

                return _vtk_visualization_payload(
                    scene_children=missing_field_representations,
                    status_children=[
                        html.P(
                            bound_text(message("vis.status.missing_field", field=field_name), "vtk-missing-field"),
                            style={"color": "orange"},
                        )
                    ],
                    bounds=bounds,
                    north_east_down=north_east_down,
                )
        else:

            logger.info(f"=== DEBUG БЕЗ ЦВЕТОВОГО КОДРОВАНЯ ===")
            logger.info(f"Points length: {len(points) if points else 'None'}")
            logger.info(f"Polys length: {len(polys) if polys else 'None'}")
            logger.info(f"Points sample: {points[:9] if points else 'Empty'}")
            logger.info(f"Polys sample: {polys[:10] if polys else 'Empty'}")
            neutral_cell_scalars = [0.0] * surface_data.GetNumberOfCells()
            plain_representations = [
                dash_vtk.GeometryRepresentation(
                    [
                        dash_vtk.PolyData(
                            points=points,
                            polys=polys,
                            children=[
                                dash_vtk.CellData(
                                    [
                                        dash_vtk.DataArray(
                                            registration="setScalars",
                                            name="plain_cells",
                                            values=neutral_cell_scalars,
                                        )
                                    ]
                                )
                            ],
                        )
                    ],
                    mapper={"scalarVisibility": False},
                    property=_surface_material_property(
                        lighting_enabled=lighting_enabled,
                        ambient=lighting_ambient,
                        diffuse=lighting_diffuse,
                        show_edges=show_edges,
                        edge_color=edge_color,
                        color=[0.6, 0.7, 0.9],
                    ),
                    **surface_axes_props,
                )
            ]
            plain_representations = _scene_slots(
                plain_representations[0],
                _build_axes_representations(
                    show_axes=show_axes,
                    axes_mode=axes_mode,
                    bounds=bounds,
                    mirror_east_axis=mirror_east_axis,
                    legacy_overrides=legacy_axes_overrides,
                    facing_style=facing_axes_style,
                    native_style=native_axes_style,
                    line_tone=axes_line_tone,
                ),
                station_marker_representation,
                scene_anchor,
            )

            return _vtk_visualization_payload(
                scene_children=plain_representations,
                bounds=bounds,
                north_east_down=north_east_down,
            )
    except Exception as e:
        import traceback

        return _vtk_visualization_payload(
            # Keep the slots mounted; see `_scene_slots`.
            scene_children=_scene_slots(None, [], None, [0.0, 0.0, 0.0]),
            status_children=[
                html.P(bound_text(message("vis.status.error", error=e), "vtk-error"), style={"color": "red"}),
                html.Pre(traceback.format_exc(), style={"fontSize": "10px"}),
            ]
        )


def create_points_from_array(points):
    """Создание точек из ассива координат для подписей"""
    point_cloud = vtk.vtkPolyData()
    vtk_points = vtk.vtkPoints()

    for point in points:
        vtk_points.InsertNextPoint(point)

    point_cloud.SetPoints(vtk_points)

    vertices = vtk.vtkCellArray()
    for i, _ in enumerate(points):
        vertex = vtk.vtkVertex()
        vertex.GetPointIds().SetId(0, i)
        vertices.InsertNextCell(vertex)

    point_cloud.SetVerts(vertices)
    return point_cloud


def create_line_from_points(points):
    """Создание линии из ассива точек"""
    line = vtk.vtkPolyData()
    vtk_points = vtk.vtkPoints()

    for point in points:
        vtk_points.InsertNextPoint(point)

    line.SetPoints(vtk_points)

    lines = vtk.vtkCellArray()
    for i, _ in enumerate(points[:-1]):
        line_cell = vtk.vtkLine()
        line_cell.GetPointIds().SetId(0, i)
        line_cell.GetPointIds().SetId(1, i + 1)
        lines.InsertNextCell(line_cell)

    line.SetLines(lines)
    return line




import base64
import io
import matplotlib.colors as clr
import matplotlib.pyplot as plt
import pyvista as pv
from matplotlib.colorbar import ColorbarBase
from matplotlib.ticker import LogLocator, NullFormatter

from mtvis.color_scales import make_matplotlib_cmap, rgb_bytes


def _axis_extent(axis_dim: int, clip_pair) -> tuple[int, int]:
    """Clamp cell trimming so at least one cell remains on an axis."""
    max_point = max(int(axis_dim) - 1, 0)
    start = max(int(clip_pair[0] or 0), 0)
    end = max(int(clip_pair[1] or 0), 0)
    start = min(start, max_point - 1) if max_point >= 1 else 0
    low = start
    high = max_point - end
    if high <= low:
        high = low + 1
    return low, min(high, max_point)


def clip_dataset_by_cells(
    dataset, clip_cells_x=(0, 0), clip_cells_y=(0, 0), clip_cells_z=(0, 0)
):
    """Исправленная версия для работы с vtkRectilinearGrid."""
    try:
        if dataset.GetNumberOfPoints() == 0:
            return dataset

        dims = dataset.GetDimensions()
        logger.info(f"Исходные размеры: {dims}")

        new_extent = [0, 0, 0, 0, 0, 0]
        new_extent[0], new_extent[1] = _axis_extent(dims[0], clip_cells_x)
        new_extent[2], new_extent[3] = _axis_extent(dims[1], clip_cells_y)
        new_extent[4], new_extent[5] = _axis_extent(dims[2], clip_cells_z)

        logger.info(f"Новые границы (extent): {new_extent}")

        if isinstance(dataset, vtk.vtkRectilinearGrid):
            extractor = vtk.vtkExtractRectilinearGrid()
            extractor.SetInputData(dataset)
            extractor.SetVOI(new_extent)
            extractor.Update()
            result = extractor.GetOutput()

        elif isinstance(dataset, vtk.vtkImageData):
            extractor = vtk.vtkExtractVOI()
            extractor.SetInputData(dataset)
            extractor.SetVOI(new_extent)
            extractor.Update()
            result = extractor.GetOutput()

        elif isinstance(dataset, vtk.vtkStructuredGrid):
            extractor = vtk.vtkExtractGrid()
            extractor.SetInputData(dataset)
            extractor.SetVOI(new_extent)
            extractor.Update()
            result = extractor.GetOutput()

        else:
            logger.warning(f"Неподдерживаеый тип данных для обрезки: {type(dataset)}")
            return dataset

        if result.GetNumberOfPoints() == 0:
            logger.warning("Обрезка удалила все данные!")
            return dataset

        new_dims = result.GetDimensions()
        logger.info(f"Результат обрезки: {dims} → {new_dims}")
        logger.info(
            f"Точек: {result.GetNumberOfPoints()}, ячеек: {result.GetNumberOfCells()}"
        )

        return result

    except Exception as e:
        logger.exception(f"Ошибка обрезки по ячейка: {e}")
        return dataset


def clip_unstructured_by_box(dataset, bounds_min, bounds_max):
    """
    Обрезка UnstructuredGrid по прямоугольной области.

    Parameters:
    -----------
    dataset : vtk.vtkUnstructuredGrid
        Исходная неструктурированная сетка.
    bounds_min : tuple
        (x_min, y_min, z_min) - минимальные координаты box.
    bounds_max : tuple
        (x_max, y_max, z_max) - максимальные координаты box.

    Returns:
    --------
    vtk.vtkUnstructuredGrid
        Обрезанный набор данных.
    """

    box = vtk.vtkBox()
    box.SetBounds(
        bounds_min[0],
        bounds_max[0],
        bounds_min[1],
        bounds_max[1],
        bounds_min[2],
        bounds_max[2],
    )

    extractor = vtk.vtkExtractGeometry()
    extractor.SetInputData(dataset)
    extractor.SetImplicitFunction(box)
    extractor.ExtractInsideOn()
    extractor.ExtractBoundaryCellsOn()
    extractor.Update()

    result = extractor.GetOutput()

    logger.info(
        f"ℹ Box обрезка UnstructuredGrid: {dataset.GetNumberOfCells()} → {result.GetNumberOfCells()} ячеек"
    )

    return result if result.GetNumberOfCells() > 0 else dataset


def _normalize_profile_points_3d(profile_points) -> np.ndarray:
    points = np.asarray(profile_points, dtype=float)
    if points.ndim != 2 or points.shape[0] < 2:
        raise ValueError("Profile requires at least two points")
    if points.shape[1] == 2:
        return np.hstack([points, np.zeros((len(points), 1), dtype=float)])
    if points.shape[1] == 3:
        return points
    raise ValueError("Profile points must have shape (N, 2) or (N, 3)")


def _normalized_tangent(vector: np.ndarray, fallback: np.ndarray) -> np.ndarray:
    tangent = np.asarray(vector, dtype=float)
    if tangent.shape[0] != 3:
        tangent = fallback
    tangent_norm = float(np.linalg.norm(tangent))
    if not np.isfinite(tangent_norm) or tangent_norm == 0.0:
        tangent = fallback
        tangent_norm = float(np.linalg.norm(tangent))
    return tangent / tangent_norm


def _normalize_profile_points_2d(profile_points_3d: np.ndarray) -> np.ndarray:
    return np.asarray(profile_points_3d[:, :2], dtype=float)


def _normalized_tangent_2d(vector: np.ndarray, fallback: np.ndarray) -> np.ndarray:
    tangent = np.asarray(vector, dtype=float)
    if tangent.shape[0] != 2:
        tangent = fallback
    tangent_norm = float(np.linalg.norm(tangent))
    if not np.isfinite(tangent_norm) or tangent_norm == 0.0:
        tangent = fallback
        tangent_norm = float(np.linalg.norm(tangent))
    return tangent / tangent_norm


def _polyline_vertex_normals_2d(points_2d: np.ndarray) -> np.ndarray:
    points = np.asarray(points_2d, dtype=float)
    normals = np.empty((points.shape[0], 2), dtype=float)
    for index in range(points.shape[0]):
        if points.shape[0] == 1:
            tangent = np.array([1.0, 0.0], dtype=float)
        elif index == 0:
            tangent = points[1] - points[0]
        elif index == points.shape[0] - 1:
            tangent = points[-1] - points[-2]
        else:
            tangent = points[index + 1] - points[index - 1]
        tangent = _normalized_tangent_2d(tangent, np.array([1.0, 0.0], dtype=float))
        normals[index] = np.array([-tangent[1], tangent[0]], dtype=float)
    return normals


def _build_profile_side_polygon_2d(
    profile_points_2d: np.ndarray,
    gridbounds: tuple[float, float, float, float, float, float],
    side_sign: float,
) -> np.ndarray:
    x_range = float(gridbounds[1] - gridbounds[0])
    y_range = float(gridbounds[3] - gridbounds[2])
    diag = float(np.hypot(x_range, y_range))
    extend_distance = max(diag * 2.0, 1.0)
    offset_distance = max(diag * 3.0, 1.0)

    tangent_start = _normalized_tangent_2d(
        profile_points_2d[1] - profile_points_2d[0],
        np.array([1.0, 0.0], dtype=float),
    )
    tangent_end = _normalized_tangent_2d(
        profile_points_2d[-1] - profile_points_2d[-2],
        tangent_start,
    )

    extended_points = np.vstack(
        [
            profile_points_2d[0] - tangent_start * extend_distance,
            profile_points_2d,
            profile_points_2d[-1] + tangent_end * extend_distance,
        ]
    )
    normals = _polyline_vertex_normals_2d(extended_points)
    offset_points = extended_points + side_sign * normals * offset_distance
    return np.vstack([extended_points, offset_points[::-1]])


def _extend_profile_points_2d(
    profile_points_2d: np.ndarray,
    gridbounds: tuple[float, float, float, float, float, float],
) -> np.ndarray:
    x_range = float(gridbounds[1] - gridbounds[0])
    y_range = float(gridbounds[3] - gridbounds[2])
    diag = float(np.hypot(x_range, y_range))
    extend_distance = max(diag * 2.0, 1.0)

    tangent_start = _normalized_tangent_2d(
        profile_points_2d[1] - profile_points_2d[0],
        np.array([1.0, 0.0], dtype=float),
    )
    tangent_end = _normalized_tangent_2d(
        profile_points_2d[-1] - profile_points_2d[-2],
        tangent_start,
    )

    return np.vstack(
        [
            profile_points_2d[0] - tangent_start * extend_distance,
            profile_points_2d,
            profile_points_2d[-1] + tangent_end * extend_distance,
        ]
    )


def _project_points_to_polyline_signed_offset(
    points_2d: np.ndarray,
    polyline_2d: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    points = np.asarray(points_2d, dtype=float)
    polyline = np.asarray(polyline_2d, dtype=float)
    best_dist2 = np.full(points.shape[0], np.inf, dtype=float)
    signed_offsets = np.zeros(points.shape[0], dtype=float)
    chainages = np.zeros(points.shape[0], dtype=float)

    segment_vectors = np.diff(polyline, axis=0)
    segment_lengths = np.linalg.norm(segment_vectors, axis=1)
    cumulative_lengths = np.concatenate([[0.0], np.cumsum(segment_lengths)])

    for segment_index, (segment_start, segment_vector, segment_length) in enumerate(
        zip(polyline[:-1], segment_vectors, segment_lengths)
    ):
        if not np.isfinite(segment_length) or segment_length == 0.0:
            continue

        relative_vectors = points - segment_start
        projection_factors = np.clip(
            (relative_vectors @ segment_vector) / float(segment_length**2),
            0.0,
            1.0,
        )
        projected_points = segment_start + np.outer(projection_factors, segment_vector)
        deltas = points - projected_points
        dist2 = np.einsum("ij,ij->i", deltas, deltas)
        improved = dist2 < best_dist2
        if not np.any(improved):
            continue

        segment_unit = segment_vector / segment_length
        signed_distance = segment_unit[0] * deltas[:, 1] - segment_unit[1] * deltas[:, 0]
        best_dist2[improved] = dist2[improved]
        signed_offsets[improved] = signed_distance[improved]
        chainages[improved] = (
            cumulative_lengths[segment_index] + projection_factors[improved] * segment_length
        )

    return signed_offsets, chainages


# Stations this close to the profile cut line stay visible on the cut-off side.
DEFAULT_STATION_CUT_TOLERANCE_KM = 2.5


def _profile_cut_polyline(
    profile_points,
    gridbounds,
    extend_direction="x",
    preserve_profile_order=False,
) -> np.ndarray:
    """Ordered 2D profile extended far past the model: the profile cut line."""
    sitecoords = _normalize_profile_points_3d(profile_points)
    if preserve_profile_order:
        ordered_points = sitecoords.copy()
    else:
        sort_axis = 0 if extend_direction == "x" else 1
        ordered_points = sitecoords[np.argsort(sitecoords[:, sort_axis], kind="stable")]
    return _extend_profile_points_2d(_normalize_profile_points_2d(ordered_points), gridbounds)


def profile_cut_keep_mask(
    points_xy,
    cut_polyline: np.ndarray,
    invert_cut: bool,
    tolerance: float = 0.0,
) -> np.ndarray:
    """Points on the kept side of the cut line or within `tolerance` of it."""
    signed_offsets, _chainages = _project_points_to_polyline_signed_offset(
        np.asarray(points_xy, dtype=float), cut_polyline
    )
    side_sign = -1.0 if invert_cut else 1.0
    return signed_offsets * side_sign >= -float(tolerance)


def clip_by_profile_pyvista(
    dataset,
    profile_points,
    extend_direction="x",
    invert_cut=True,
    preserve_profile_order=False,
):
    """Clip the model by profile using a prism on the selected side."""

    grid = pv.wrap(dataset)
    gridbounds = grid.bounds

    logger.info(
        f"Profile clip bounds: X=[{gridbounds[0]:.1f}, {gridbounds[1]:.1f}], "
        f"Y=[{gridbounds[2]:.1f}, {gridbounds[3]:.1f}], Z=[{gridbounds[4]:.1f}, {gridbounds[5]:.1f}]"
    )

    sitecoords = _normalize_profile_points_3d(profile_points)

    logger.info(f"Profile points: {len(sitecoords)}")
    logger.info(f"  X: [{np.min(sitecoords[:, 0]):.1f}, {np.max(sitecoords[:, 0]):.1f}]")
    logger.info(f"  Y: [{np.min(sitecoords[:, 1]):.1f}, {np.max(sitecoords[:, 1]):.1f}]")

    extended_profile = _profile_cut_polyline(
        sitecoords, gridbounds, extend_direction, preserve_profile_order
    )
    side_sign = -1.0 if invert_cut else 1.0

    logger.info(f"Extended profile points: {len(extended_profile)}")
    logger.info(f"  Start: ({extended_profile[0, 0]:.1f}, {extended_profile[0, 1]:.1f})")
    logger.info(f"  End: ({extended_profile[-1, 0]:.1f}, {extended_profile[-1, 1]:.1f})")
    logger.info(f"  invert_cut={invert_cut}, side_sign={side_sign:+.0f}")

    center_grid = grid.NewInstance()
    center_grid.ShallowCopy(grid)
    center_grid.GetCellData().RemoveArray(
        vtk.vtkDataSetAttributes.GhostArrayName()
    )
    cell_centers = np.asarray(pv.wrap(center_grid).cell_centers().points, dtype=float)
    if cell_centers.ndim != 2 or cell_centers.shape[0] == 0:
        raise ValueError(message_text("vis.clip_centres_missing", source_locale="en"))

    signed_offsets, chainages = _project_points_to_polyline_signed_offset(
        cell_centers[:, :2],
        extended_profile,
    )
    keep_mask = signed_offsets * side_sign >= 0.0
    kept_indices = np.flatnonzero(keep_mask)

    logger.info(
        "Cell-side clip stats: kept=%d removed=%d chainage=[%.1f, %.1f]",
        int(kept_indices.size),
        int(cell_centers.shape[0] - kept_indices.size),
        float(np.nanmin(chainages)),
        float(np.nanmax(chainages)),
    )

    if kept_indices.size == 0:
        raise ValueError(message_text("vis.clip_all_cells", source_locale="en"))

    grid_clipped = grid.extract_cells(kept_indices)

    logger.info(f"Profile clip cells: {grid.n_cells} -> {grid_clipped.n_cells}")

    result = vtk.vtkUnstructuredGrid()
    result.ShallowCopy(grid_clipped)

    return _materialize_blanking(result)


def _materialize_station_marker_geometry(
    marker_origins: np.ndarray,
    source_class: str,
    source_state: dict[str, object],
) -> tuple[list[float], list[int]]:
    from vtk.util.numpy_support import vtk_to_numpy

    source = getattr(vtk, source_class)()
    for name, value in source_state.items():
        setter = getattr(source, f"Set{name[0].upper()}{name[1:]}")
        if isinstance(value, list):
            setter(*value)
        else:
            setter(value)
    source.Update()

    source_output = source.GetOutput()
    source_points = vtk_to_numpy(source_output.GetPoints().GetData())
    source_polys = vtk_to_numpy(source_output.GetPolys().GetData()).astype(
        np.int64,
        copy=False,
    )
    point_count = int(source_points.shape[0])
    origins = np.asarray(marker_origins, dtype=float)

    marker_points = []
    polys: list[int] = []
    for marker_index, origin in enumerate(origins):
        marker_points.append(source_points + origin)

        point_offset = marker_index * point_count
        cursor = 0
        while cursor < source_polys.size:
            polygon_size = int(source_polys[cursor])
            polygon_end = cursor + polygon_size + 1
            polys.append(polygon_size)
            polys.extend(
                (source_polys[cursor + 1 : polygon_end] + point_offset).tolist()
            )
            cursor = polygon_end

    return np.asarray(marker_points).reshape((-1, 3)).ravel().tolist(), polys


def create_station_markers(
    profile_points,
    z_position=0,
    marker_size=2.0,
    marker_shape="pyramid",
    marker_color="#4b5563",
    materialize_geometry=False,
):
    """Create configurable station markers above the model using glyph sources."""

    points_array = np.asarray(profile_points, dtype=float)
    if points_array.ndim != 2 or points_array.shape[0] == 0 or points_array.shape[1] < 2:
        return None

    shape = _normalize_station_marker_shape(marker_shape)
    source_class, source_state = _build_station_marker_source(shape, marker_size)
    rgb_color = _parse_hex_color_to_rgb(marker_color)

    glyph_points = []
    glyph_verts = []
    for index, station in enumerate(points_array):
        station_z = _default_station_marker_z(station, z_position)
        glyph_points.extend([float(station[0]), float(station[1]), station_z])
        glyph_verts.extend([1, index])

    logger.info(
        "Creating %d station markers: shape=%s, size=%.3f, z-range=[%.3f, %.3f]",
        points_array.shape[0],
        shape,
        float(marker_size),
        float(np.nanmin([_default_station_marker_z(station, z_position) for station in points_array])),
        float(np.nanmax([_default_station_marker_z(station, z_position) for station in points_array])),
    )

    representation_property = {
        "color": rgb_color,
        "opacity": 1.0,
        "ambient": 0.45,
        "diffuse": 0.75,
        "specular": 0.15,
        "representation": 2,
        "edgeVisibility": True,
        "edgeColor": [0.0, 0.0, 0.0],
        "lineWidth": 1.0,
    }
    if materialize_geometry:
        points, polys = _materialize_station_marker_geometry(
            np.asarray(glyph_points, dtype=float).reshape((-1, 3)),
            source_class,
            source_state,
        )
        return dash_vtk.GeometryRepresentation(
            [dash_vtk.PolyData(points=points, polys=polys)],
            mapper={"scalarVisibility": False},
            property=representation_property,
        )

    return dash_vtk.GlyphRepresentation(
        [
            dash_vtk.PolyData(points=glyph_points, verts=glyph_verts),
            dash_vtk.Algorithm(port=1, vtkClass=source_class, state=source_state),
        ],
        mapper={"scalarVisibility": False},
        property=representation_property,
    )


def _resolve_colormap(colormap_name, invert_colors=False, nodes=None):
    cmap = make_matplotlib_cmap(colormap_name, reverse=invert_colors, nodes=nodes)
    if cmap is not None:
        return cmap
    try:
        cmap = plt.get_cmap(colormap_name)
    except (ValueError, TypeError):
        cmap = plt.get_cmap("jet")
        logger.warning(
            f"⚠ Colormap '{colormap_name}' не найден ни в mtvis.color_scales, "
            f"ни в matplotlib — используется 'jet'."
        )
    return cmap.reversed() if invert_colors else cmap


def _hidden_color_spans(vmin, vmax, intervals) -> list[tuple[float, float]]:
    """Parts of [vmin, vmax] outside the union of [low, high) intervals."""
    if not intervals:
        return []
    spans = []
    start = vmin
    for low, high in sorted(intervals):
        if low > start:
            spans.append((start, min(low, vmax)))
        start = max(start, high)
        if start >= vmax:
            break
    if start < vmax:
        spans.append((start, vmax))
    return [(low, high) for low, high in spans if high > low]


def create_matplotlib_colorbar(
    data_range,
    colormap_name,
    title=r"$\rho$, $\Omega\cdot$m",
    invert_colors=False,
    colormap_nodes=None,
    visible_intervals=None,
):
    # Drawn as SVG at its display size, so 10 pt text shows as ~13 px on screen
    # in the same sans-serif font as the 3D axes labels.
    fig = plt.figure(figsize=(1.0, 4.2), facecolor="white")
    ax = fig.add_axes([0.15, 0.05, 0.21, 0.9])

    cmap = _resolve_colormap(colormap_name, invert_colors, colormap_nodes)

    vmin, vmax = float(data_range[0]), float(data_range[1])
    if vmin <= 0 or not np.isfinite(vmin) or not np.isfinite(vmax) or vmin >= vmax:
        norm = clr.Normalize(vmin=vmin, vmax=max(vmax, vmin + 1.0))
        cb = ColorbarBase(ax, cmap=cmap, norm=norm, orientation="vertical")
    else:
        norm = clr.LogNorm(vmin=vmin, vmax=vmax)
        tick_values = _nice_resistivity_colorbar_ticks(vmin, vmax)
        cb = ColorbarBase(
            ax,
            cmap=cmap,
            norm=norm,
            orientation="vertical",
            ticks=tick_values,
        )
        cb.set_ticklabels([_format_resistivity_tick(value) for value in tick_values])
        ax.yaxis.set_minor_locator(
            LogLocator(base=10.0, subs=np.arange(2, 10) * 0.1, numticks=120)
        )
        ax.yaxis.set_minor_formatter(NullFormatter())

    # Ranges hidden by the resistivity intervals are faded, visible ones keep their colours.
    for low, high in _hidden_color_spans(vmin, vmax, visible_intervals or []):
        ax.axhspan(low, high, color="white", alpha=0.8, linewidth=0)

    sans_font = _sans_font()
    font_family = sans_font[0].get_name() if sans_font else "sans-serif"
    cb.set_label(title, color="black", fontsize=10.5, fontfamily=font_family)

    ax.tick_params(
        which="major", colors="black", labelsize=10, width=1, length=5, direction="out"
    )
    ax.tick_params(which="minor", colors="black", width=0.8, length=3, direction="out")

    for label in ax.get_yticklabels():
        label.set_fontfamily(font_family)

    for spine in ax.spines.values():
        spine.set_edgecolor("black")
        spine.set_linewidth(1)

    buf = io.BytesIO()
    plt.savefig(
        buf,
        format="svg",
        bbox_inches="tight",
        facecolor="white",
        edgecolor="none",
    )
    buf.seek(0)

    img_base64 = base64.b64encode(buf.read()).decode("utf-8")
    plt.close(fig)

    return f"data:image/svg+xml;base64,{img_base64}"


