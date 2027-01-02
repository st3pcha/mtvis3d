from pathlib import Path
import base64
import logging
import re
import threading
import time
from typing import List

import dash
import numpy as np
import plotly.graph_objects as go
import pyvista as pv
from dash import Input, Output, State, ctx, html, no_update

from mtvis import callbacks_utils
from mtvis.app_runtime import REMOVE_DATA_ALWAYS, REMOVE_DATA_IF_OTHER_SIZE
from mtvis.callbacks.settings_reset_callbacks import RESET_ALL, RESET_LIMITS, RESET_NOTHING
from mtvis.layout.main_layout import RHO_INTERVAL_COUNT, _rho_interval_row_style
from mtvis.loaded_file_set import build_file_set_panel
from mtvis.i18n import join_messages, message, message_source, message_text, render_message, translate
from mtvis.slice_i18n import bind_figure_text, slice_text_patch
from mtvis.visualization_i18n import (
    apply_text_patch, bound_text, combined_text_patch, station_status_message,
)
from mtvis.femtic_station_metadata import StationNames, read_femtic_stations_csv, station_label_patch
from mtvis.profile_direction import estimate_profile_direction
from mtvis.sections_plotting import count_stations_in_profile_corridor
from mtvis.vtk_render import (
    AIR_RESISTIVITY_MIN,
    AXES_MODE_FACING,
    AXES_MODE_LEGACY,
    AXES_MODE_NATIVE,
    AXES_MODE_OFF,
    DEFAULT_STATION_MARKER_SIZE_PERCENT,
    DEFAULT_VIEW_CORNER,
    MODEL_SURFACE_REPRESENTATION_ID,
    compute_auto_axes_style,
    compute_start_camera,
    get_unstructured_air_visible_z_bounds,
    get_unstructured_vertical_edges,
    normalize_axes_mode,
)


DEFAULT_PROFILE_CORRIDOR_KM = 5.0
DEFAULT_RESISTIVITY_COLOR_RANGE = (1.0, 10000.0)

logger = logging.getLogger(__name__)


def _default_active_profile(corridor_width_km: float | None = None) -> dict:
    width_value = (
        float(corridor_width_km)
        if corridor_width_km is not None and np.isfinite(float(corridor_width_km))
        else DEFAULT_PROFILE_CORRIDOR_KM
    )
    return {"points": [], "corridor_width_km": width_value}


def _coerce_active_profile(active_profile: dict | None) -> dict:
    if not isinstance(active_profile, dict):
        return _default_active_profile()

    normalized_points: list[dict] = []
    for raw_point in active_profile.get("points") or []:
        if isinstance(raw_point, dict):
            raw_x = raw_point.get("x")
            raw_y = raw_point.get("y")
            raw_name = raw_point.get("name")
        elif isinstance(raw_point, (list, tuple)) and len(raw_point) >= 2:
            raw_x, raw_y = raw_point[0], raw_point[1]
            raw_name = None
        else:
            continue

        try:
            x_value = float(raw_x)
            y_value = float(raw_y)
        except (TypeError, ValueError):
            continue
        if not (np.isfinite(x_value) and np.isfinite(y_value)):
            continue
        point_payload = {
            "x": x_value,
            "y": y_value,
            "name": str(raw_name) if raw_name else "",
        }
        if isinstance(raw_point, dict) and raw_point.get("station_key"):
            point_payload["station_key"] = str(raw_point["station_key"])
            point_payload["station_source"] = raw_point.get("station_source")
        if normalized_points:
            prev_point = normalized_points[-1]
            if np.isclose(point_payload["x"], prev_point["x"], rtol=0.0, atol=1e-9) and np.isclose(
                point_payload["y"],
                prev_point["y"],
                rtol=0.0,
                atol=1e-9,
            ):
                continue
        normalized_points.append(point_payload)

    try:
        corridor_width_km = float(active_profile.get("corridor_width_km"))
    except (TypeError, ValueError):
        corridor_width_km = DEFAULT_PROFILE_CORRIDOR_KM
    if not np.isfinite(corridor_width_km) or corridor_width_km < 0.0:
        corridor_width_km = DEFAULT_PROFILE_CORRIDOR_KM

    return {"points": normalized_points, "corridor_width_km": corridor_width_km}


def _pick_profile_dataset(model_data, obs_data):
    if obs_data is not None and getattr(obs_data, "stations", None):
        return obs_data
    if (
        model_data is not None
        and getattr(model_data, "stations", None)
        and model_data.metadata.get("source_format") != "FEMTIC_result_csv"
    ):
        return model_data
    return None


_STATE_DATA_KEYS = {"obs": "obs_data", "mod": "model_data"}
_RESET_STATUS = {
    RESET_LIMITS: message_text("p1.load.reset_limits"),
    RESET_ALL: message_text("p1.load.reset_all"),
}
_REMOVED_DATA_TEXT = {
    ("obs", "mod"): message_text("p1.load.removed_obs_mod"),
    ("obs",): message_text("p1.load.removed_obs"),
    ("mod",): message_text("p1.load.removed_mod"),
}


def _data_removal_status(removed, remove_data, log_removed, profile_removed) -> list[str]:
    """Status parts after the remove-data option emptied obs/mod slots."""
    reason = (
        message_text("p1.load.always" if remove_data == REMOVE_DATA_ALWAYS else "p1.load.other_size")
    )
    parts = [join_messages([_REMOVED_DATA_TEXT[tuple(slot for slot in ("obs", "mod") if slot in removed)], reason], "")]
    if log_removed:
        parts.append(message_text("p1.load.logs"))
    if profile_removed:
        parts.append(message_text("p1.load.profile"))
    return parts


def _profile_lost_by_new_data(active_profile, datasets) -> bool:
    """A drawn profile with fewer than 2 stations of any new dataset in its corridor."""
    if len(_coerce_active_profile(active_profile)["points"]) < 2:
        return False
    return any(
        dataset is None or count_stations_in_profile_corridor(dataset, active_profile) < 2
        for dataset in datasets
    )


def _upload_size_bytes(content: str) -> int:
    """Decoded size of a base64 data-URL upload, without decoding it."""
    encoded = content.partition(",")[2]
    return len(encoded) * 3 // 4 - (len(encoded) - len(encoded.rstrip("=")))


def _file_info(names, size_bytes, modified, folder=None, axis_order=None) -> dict:
    """File description for the file-set panel (see mtvis.loaded_file_set)."""
    return {
        "names": [str(name) for name in names],
        "folder": folder,
        "size_bytes": int(size_bytes),
        "modified": modified,
        "axis_order": axis_order,
    }


def _grid_upload_matches_filename(content: str, filename: str) -> bool:
    extension = Path(filename or "").suffix.lower()
    is_legacy_vtk = content.lstrip("\ufeff \t\r\n").lower().startswith("# vtk datafile")
    if extension == ".vtk":
        return is_legacy_vtk
    if extension in {".rho", ".ws"}:
        return not is_legacy_vtk
    return True


_VTK_STYLE_ONLY_TRIGGER_PROPS = {
    "edges-checkbox.value",
    "edge-color.value",
    "lighting-enabled-checkbox.value",
    "lighting-ambient.value",
    "lighting-diffuse.value",
}

CLIP_KM_INPUT_IDS = (
    "clip-km-x-min",
    "clip-km-x-max",
    "clip-km-y-min",
    "clip-km-y-max",
    "clip-km-z-min",
    "clip-km-z-max",
)


def _km_clip_bounds(values) -> tuple[float, ...] | None:
    """Validated (xmin, xmax, ymin, ymax, zmin, zmax) from the km fields, else None."""
    try:
        bounds = tuple(float(value) for value in values)
    except (TypeError, ValueError):
        return None
    if len(bounds) != 6 or not all(np.isfinite(bounds)):
        return None
    if any(bounds[2 * axis] >= bounds[2 * axis + 1] for axis in range(3)):
        return None
    return bounds


def _rounded_km_bounds(bounds) -> list[float]:
    return [round(float(value), 3) for value in bounds]


_VTK_CAMERA_REFIT_TRIGGER_PROPS = {
    *(f"{component_id}.value" for component_id in CLIP_KM_INPUT_IDS),
    "loaded-grid-size-version.data",
    "clip-x-start.value",
    "clip-x-end.value",
    "clip-y-start.value",
    "clip-y-end.value",
    "clip-z-start.value",
    "clip-z-end.value",
    "clip-to-core-trigger.data",
    "hide-air-cells-checkbox.value",
    "rho-intervals-store.data",
    "use-profile-cut.value",
    "profile-direction.value",
    "invert-profile-cut.value",
    "active-profile-store.data",
    # Legacy and north/east/down modes use different scene coordinates.
    "vtk-axes-mode.value",
    "vtk-facing-view-corner.value",
}

_AXES_SETTINGS_BLOCK_STYLE = {}
# Same look as the model summary box of the visualization sidebar.
_LOAD_STATUS_BOX_STYLE = {
    "padding": "7px 10px",
    "border": "1px solid #ced4da",
    "borderRadius": "4px",
    "background": "#f8f9fa",
    "fontSize": "13px",
    "lineHeight": "1.5",
    "color": "#374151",
}
_LOAD_ERROR_COLOR = "#b91c1c"


class LoadStatusBatch:
    """Status lines of overlapping loads (one batch while any load runs).

    Each slot has its own load callback, so the response of the last load of a
    batch replaces what earlier ones wrote: it shows the lines of the whole batch.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._active = 0
        self._lines: list[tuple[str, bool]] = []

    def start(self) -> None:
        with self._lock:
            if self._active == 0:
                self._lines = []
            self._active += 1

    def finish(self) -> None:
        with self._lock:
            self._active = max(0, self._active - 1)

    def add(self, text: str, is_error: bool = False) -> list[tuple[str, bool]]:
        """Add a line (empty = none) and return the lines of the batch."""
        with self._lock:
            if text:
                self._lines.append((text, is_error))
            return list(self._lines)

    def clear(self) -> None:
        with self._lock:
            self._lines = []


def _load_status_block(lines: list[tuple[str, bool]]):
    if not lines:
        return html.Div("", style={})
    if len(lines) == 1:
        text, is_error = lines[0]
        style = {**_LOAD_STATUS_BOX_STYLE, "color": _LOAD_ERROR_COLOR} if is_error else _LOAD_STATUS_BOX_STYLE
        return html.Div(bound_text(text, "load-status-0", defer=True), style=style)
    return html.Div(
        [
            html.Div(bound_text(text, f"load-status-{index}", defer=True),
                     style={"color": _LOAD_ERROR_COLOR} if is_error else None)
            for index, (text, is_error) in enumerate(lines)
        ],
        style=_LOAD_STATUS_BOX_STYLE,
    )
# Settings block ids in the order of `_axes_settings_block_styles` output.
_AXES_SETTINGS_BLOCKS = (
    (AXES_MODE_LEGACY, "vtk-legacy-axis-settings"),
    (AXES_MODE_NATIVE, "vtk-native-axis-settings"),
    (AXES_MODE_FACING, "vtk-facing-axis-settings"),
)


def _axes_settings_block_styles(axes_mode) -> tuple[dict, ...]:
    """Show only the settings block of the selected axes mode."""
    mode = normalize_axes_mode(axes_mode)
    return tuple(
        _AXES_SETTINGS_BLOCK_STYLE if mode == block_mode else {"display": "none"}
        for block_mode, _block_id in _AXES_SETTINGS_BLOCKS
    )


def _should_suppress_vtk_trigger_render(triggered_prop_ids) -> bool:
    triggered = set(triggered_prop_ids or [])
    return bool(triggered) and triggered.issubset(_VTK_STYLE_ONLY_TRIGGER_PROPS)


def _is_palette_switch_only(triggered_prop_ids) -> bool:
    # A new palette always resets the node store, which renders the scene with
    # the new nodes; rendering on the palette change alone would draw it twice.
    return set(triggered_prop_ids or []) == {"colormap-dropdown.value"}


def _resistivity_interval_rows(enabled_values, min_values, max_values):
    """Intervals of the ticked valid rows, visible row count and invalid row flags.

    Rows are shown up to the last ticked one plus one empty row; a row with
    «от» ≥ «до» is flagged and skipped.
    """
    intervals = []
    invalid = []
    last_enabled = -1
    for index, (enabled, low, high) in enumerate(zip(enabled_values, min_values, max_values)):
        # A cleared Mantine NumberInput sends "".
        low = None if low == "" else low
        high = None if high == "" else high
        bad = low is not None and high is not None and float(low) >= float(high)
        invalid.append(bad)
        if enabled:
            last_enabled = index
            if not bad:
                intervals.append([low, high])
    visible_rows = min(last_enabled + 2, len(invalid))
    return intervals, visible_rows, invalid


def _should_refit_vtk_camera(triggered_prop_ids) -> bool:
    return bool(set(triggered_prop_ids or []) & _VTK_CAMERA_REFIT_TRIGGER_PROPS)


def _build_empty_profile_selection_figure(message: str, key=None) -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(
        text=message,
        x=0.5,
        y=0.5,
        xref="paper",
        yref="paper",
        showarrow=False,
        font={"size": 14, "color": "#6b7280"},
    )
    fig.update_layout(
        height=420,
        margin=dict(l=40, r=20, t=20, b=40),
        plot_bgcolor="white",
        paper_bgcolor="white",
    )
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    if key:
        bind_figure_text(fig, [
            {"path": ["layout", "annotations", 0, "text"], "key": key},
        ])
    return fig


def _active_profile_length_km(points: list[dict]) -> float:
    if len(points) < 2:
        return 0.0
    total = 0.0
    for start_point, end_point in zip(points[:-1], points[1:]):
        total += float(
            np.hypot(
                float(end_point["x"]) - float(start_point["x"]),
                float(end_point["y"]) - float(start_point["y"]),
            )
        )
    return total


def _profile_direction_text(points: list[dict]) -> str:
    return render_message(_profile_direction_message(points), "ru")


def _profile_direction_message(points):
    direction = estimate_profile_direction(
        [(float(point["x"]), float(point["y"])) for point in points]
    )
    if direction is None:
        return ""
    if not direction.reliable:
        return message("vis.profile.direction_unreliable")
    compass = ("С", "СВ", "В", "ЮВ", "Ю", "ЮЗ", "З", "СЗ")
    return message("vis.profile.direction", start=message(f"vis.compass.{compass.index(direction.start_label)}"),
                   end=message(f"vis.compass.{compass.index(direction.end_label)}"), azimuth=direction.azimuth_deg)


def _polyline_vertex_normals(points_array: np.ndarray) -> np.ndarray:
    points = np.asarray(points_array, dtype=float)
    if points.ndim != 2 or points.shape[0] == 0:
        return np.empty((0, 2), dtype=float)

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

        if not np.all(np.isfinite(tangent)) or np.linalg.norm(tangent) == 0.0:
            tangent = np.array([1.0, 0.0], dtype=float)
        else:
            tangent = tangent / np.linalg.norm(tangent)

        normals[index] = np.array([-tangent[1], tangent[0]], dtype=float)

    return normals


def _build_corridor_polygon_xy(points_array: np.ndarray, corridor_width_km: float) -> tuple[np.ndarray, np.ndarray]:
    points = np.asarray(points_array, dtype=float)
    if points.ndim != 2 or points.shape[0] < 2:
        return np.array([], dtype=float), np.array([], dtype=float)

    half_width = 0.5 * float(corridor_width_km)
    if not np.isfinite(half_width) or half_width <= 0.0:
        return np.array([], dtype=float), np.array([], dtype=float)

    normals = _polyline_vertex_normals(points)
    left_side = points + normals * half_width
    right_side = points - normals * half_width
    polygon = np.vstack([left_side, right_side[::-1], left_side[:1]])
    return polygon[:, 0], polygon[:, 1]


def _extract_shape_points(shape_payload: dict) -> list[dict]:
    if not isinstance(shape_payload, dict):
        return []

    if "path" in shape_payload and shape_payload["path"]:
        path_text = str(shape_payload["path"])
        raw_numbers = re.findall(r"[-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?", path_text)
        if len(raw_numbers) < 4:
            return []
        values = [float(item) for item in raw_numbers]
        points: list[dict] = []
        for x_value, y_value in zip(values[0::2], values[1::2]):
            points.append({"x": float(x_value), "y": float(y_value), "name": ""})
        return points

    if all(key in shape_payload for key in ("x0", "y0", "x1", "y1")):
        try:
            return [
                {"x": float(shape_payload["x0"]), "y": float(shape_payload["y0"]), "name": ""},
                {"x": float(shape_payload["x1"]), "y": float(shape_payload["y1"]), "name": ""},
            ]
        except (TypeError, ValueError):
            return []

    return []


def _extract_profile_points_from_relayout(relayout_data: dict | None) -> list[dict] | None:
    if not isinstance(relayout_data, dict) or not relayout_data:
        return None

    if "shapes" in relayout_data:
        shapes = relayout_data.get("shapes") or []
        if not shapes:
            return []
        return _extract_shape_points(shapes[-1])

    indexed_shapes: dict[int, dict] = {}
    for key, value in relayout_data.items():
        match = re.match(r"shapes\[(\d+)\]\.(.+)", str(key))
        if not match:
            continue
        shape_index = int(match.group(1))
        shape_key = match.group(2)
        indexed_shapes.setdefault(shape_index, {})[shape_key] = value

    if not indexed_shapes:
        return None

    last_index = max(indexed_shapes)
    return _extract_shape_points(indexed_shapes[last_index])


def _build_profile_selection_figure(
    model_data, obs_data, active_profile: dict | None, station_names=None,
) -> go.Figure:
    station_names = station_names if station_names is not None else StationNames()
    dataset = _pick_profile_dataset(model_data, obs_data)
    if dataset is None or not getattr(dataset, "stations", None):
        return _build_empty_profile_selection_figure("Загрузите model.dat или obs.dat", "vis.map.load")

    coords = []
    names = []
    stations = []
    for station in dataset.stations:
        try:
            east_value = float(station.x)
            north_value = float(station.y)
        except (TypeError, ValueError):
            continue
        if not (np.isfinite(east_value) and np.isfinite(north_value)):
            continue
        coords.append((east_value, north_value))
        names.append(str(station.name))
        stations.append(station)

    if not coords:
        return _build_empty_profile_selection_figure("Нет корректных координат пунктов МТЗ", "vis.map.no_coordinates")

    coords_array = np.asarray(coords, dtype=float)
    coerced_profile = _coerce_active_profile(active_profile)
    profile_points = coerced_profile["points"]

    fig = go.Figure()
    bindings = [
        {"path": ["layout", "xaxis", "title", "text"], "key": "vis.map.east"},
        {"path": ["layout", "yaxis", "title", "text"], "key": "vis.map.north"},
        {"path": ["data", 0, "name"], "key": "vis.map.stations"},
        {"path": ["data", 0, "hovertemplate"], "key": "vis.map.station_hover"},
    ]
    fig.add_trace(
        go.Scatter(
            x=coords_array[:, 0],
            y=coords_array[:, 1],
            customdata=[
                [name, float(coord[0]), float(coord[1]), station_names.label(station),
                 station_names.key(station), station_names.source]
                for name, coord, station in zip(names, coords_array, stations)
            ],
            mode="markers",
            marker=dict(size=9, color="#1f2937", line=dict(width=1, color="white")),
            name="Пункты МТЗ",
            hovertemplate="<b>%{customdata[3]}</b><br>"
            + "<b>Восток:</b> %{x:.2f} км<br>"
            + "<b>Север:</b> %{y:.2f} км<extra></extra>",
        )
    )
    for index, station in enumerate(stations):
        station_names.bind_figure(fig, ["data", 0, "customdata", index, 3], [station], scalar=True)

    if len(profile_points) >= 1:
        profile_points_array = np.asarray(
            [[float(point["x"]), float(point["y"])] for point in profile_points],
            dtype=float,
        )
        corridor_x, corridor_y = _build_corridor_polygon_xy(
            profile_points_array,
            float(coerced_profile["corridor_width_km"]),
        )
        if corridor_x.size and corridor_y.size:
            bindings.append({"path": ["data", len(fig.data), "name"], "key": "vis.map.corridor"})
            fig.add_trace(
                go.Scatter(
                    x=corridor_x,
                    y=corridor_y,
                    mode="lines",
                    line=dict(color="rgba(234,88,12,0.45)", width=1, dash="dot"),
                    fill="toself",
                    fillcolor="rgba(234,88,12,0.10)",
                    name="Коридор",
                    hoverinfo="skip",
                )
            )

        profile_x = [float(point["x"]) for point in profile_points]
        profile_y = [float(point["y"]) for point in profile_points]
        profile_text = [
            str(index + 1)
            if not point.get("name")
            else f"{index + 1}: {point['name']}"
            for index, point in enumerate(profile_points)
        ]
        bindings.extend([
            {"path": ["data", len(fig.data), "name"], "key": "vis.map.profile"},
            {"path": ["data", len(fig.data), "hovertemplate"], "key": "vis.map.profile_hover"},
        ])
        fig.add_trace(
            go.Scatter(
                x=profile_x,
                y=profile_y,
                mode="lines+markers",
                marker=dict(size=11, color="#ea580c", line=dict(width=1, color="white")),
                line=dict(color="#ea580c", width=3),
                text=profile_text,
                textposition="top center",
                name="Активный профиль",
                hovertemplate="<b>%{text}</b><br>"
                + "<b>Восток:</b> %{x:.2f} км<br>"
                + "<b>Север:</b> %{y:.2f} км<extra></extra>",
            )
        )
        station_names.bind_keys(
            fig, ["data", len(fig.data) - 1, "text"],
            [point.get("station_key") if point.get("station_source") == station_names.source else None
             for point in profile_points],
            [point.get("name") or str(index + 1) for index, point in enumerate(profile_points)],
            prefixes=[f"{index + 1}: " if point.get("name") else ""
                      for index, point in enumerate(profile_points)],
        )

    fig.update_layout(
        height=420,
        margin=dict(l=40, r=20, t=20, b=40),
        plot_bgcolor="white",
        paper_bgcolor="white",
        clickmode="event",
        dragmode="pan",
        newshape=dict(line=dict(color="#ea580c", width=3)),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0.0),
    )
    fig.update_xaxes(title="Восток, км", showgrid=True, gridcolor="rgba(229,231,235,1)")
    fig.update_yaxes(
        title="Север, км",
        showgrid=True,
        gridcolor="rgba(229,231,235,1)",
        scaleanchor="x",
        scaleratio=1,
    )
    bind_figure_text(fig, bindings)
    return fig


def _vtk_array_to_numpy(vtk_array) -> np.ndarray:
    if vtk_array is None:
        return np.array([], dtype=float)
    return np.asarray(
        [vtk_array.GetValue(index) for index in range(vtk_array.GetNumberOfTuples())],
        dtype=float,
    )


def _detect_core_run_from_widths(widths: np.ndarray, rtol: float = 0.02) -> tuple[int, int] | None:
    cell_widths = np.asarray(widths, dtype=float)
    if cell_widths.ndim != 1 or cell_widths.size == 0:
        return None

    positive_widths = cell_widths[np.isfinite(cell_widths) & (cell_widths > 0.0)]
    if positive_widths.size == 0:
        return None

    center = 0.5 * (cell_widths.size - 1)
    center_index = int(round(center))
    window_half_width = 1
    ref_start = max(center_index - window_half_width, 0)
    ref_end = min(center_index + window_half_width + 1, cell_widths.size)
    center_window = cell_widths[ref_start:ref_end]
    center_positive_widths = center_window[np.isfinite(center_window) & (center_window > 0.0)]
    reference_width = (
        float(np.median(center_positive_widths))
        if center_positive_widths.size > 0
        else float(np.median(positive_widths))
    )
    atol = max(reference_width * rtol, 1e-9)
    core_threshold = reference_width * 1.35
    core_mask = (
        np.isfinite(cell_widths)
        & (cell_widths > 0.0)
        & (cell_widths <= (core_threshold + atol))
    )
    if not np.any(core_mask):
        return None

    runs: list[tuple[float, int, int]] = []
    start = None
    for index, is_core in enumerate(core_mask):
        if is_core and start is None:
            start = index
        elif not is_core and start is not None:
            end = index
            midpoint = 0.5 * (start + end - 1)
            score = abs(midpoint - center)
            runs.append((score, start, end))
            start = None
    if start is not None:
        end = cell_widths.size
        midpoint = 0.5 * (start + end - 1)
        score = abs(midpoint - center)
        runs.append((score, start, end))

    if not runs:
        return None

    runs.sort(key=lambda item: (item[0], -(item[2] - item[1])))
    _, core_start, core_end = runs[0]
    return int(core_start), int(core_end)


CORE_MAX_DEPTH_KM = 150.0
CORE_PADDING_LAYER_FRACTION = 0.15
CORE_STATION_MARGIN_FRACTION = 0.10


def _core_bottom_edge(earth_z_edges: np.ndarray, core_width: float) -> float | None:
    """Core bottom: min(width, 150 km, top of the lowest 15 % of layers), snapped to the nearest edge.

    ``earth_z_edges`` are ascending layer edges starting at z = 0 (Z positive down).
    """
    edges = np.asarray(earth_z_edges, dtype=float)
    if edges.ndim != 1 or edges.size < 2 or not np.isfinite(core_width) or core_width <= 0.0:
        return None

    padding_layers = int(np.floor(CORE_PADDING_LAYER_FRACTION * (edges.size - 1)))
    target = min(
        edges[0] + core_width,
        edges[0] + CORE_MAX_DEPTH_KM,
        edges[-1 - padding_layers],
    )
    # Nearest edge below the surface edge; a tie goes to the deeper edge.
    candidates = edges[1:][::-1]
    return float(candidates[int(np.argmin(np.abs(candidates - target)))])


def _station_core_xy_bounds(station_coords) -> tuple[float, float, float, float] | None:
    """Station bbox widened by 10 % of its longer side on every side."""
    if station_coords is None:
        return None
    coords = np.asarray(station_coords, dtype=float)
    if coords.ndim != 2 or coords.shape[0] == 0 or coords.shape[1] < 2:
        return None
    coords = coords[np.all(np.isfinite(coords[:, :2]), axis=1), :2]
    if coords.shape[0] == 0:
        return None
    low = coords.min(axis=0)
    high = coords.max(axis=0)
    margin = CORE_STATION_MARGIN_FRACTION * float(np.max(high - low))
    if margin <= 0.0:
        return None
    return (
        float(low[0] - margin),
        float(high[0] + margin),
        float(low[1] - margin),
        float(high[1] + margin),
    )


def _hexa_core_xy_bounds(dataset) -> tuple[float, float, float, float] | None:
    """XY extent of earth cells no larger than the most common horizontal cell size."""
    from vtk.util.numpy_support import vtk_to_numpy

    cell_count = int(dataset.GetNumberOfCells())
    cells = vtk_to_numpy(dataset.GetCells().GetData())
    if cell_count == 0 or cells.size != cell_count * 9:
        return None
    cells = cells.reshape((cell_count, 9))
    if not np.all(cells[:, 0] == 8):
        return None

    points = vtk_to_numpy(dataset.GetPoints().GetData())
    cell_xy = points[cells[:, 1:], :2]
    sizes = np.ptp(cell_xy, axis=1).max(axis=1)
    earth = sizes > 0.0
    resistivity = dataset.GetCellData().GetArray("resistivity")
    if resistivity is not None and resistivity.GetNumberOfTuples() == cell_count:
        values = vtk_to_numpy(resistivity)
        earth &= np.isfinite(values) & (values > 0.0) & (values < AIR_RESISTIVITY_MIN)
    if not np.any(earth):
        return None

    # DHEXA cell sizes are dyadic, so log2 classes group 3.999 and 4.0 together.
    size_classes = np.round(np.log2(sizes[earth])).astype(int)
    classes, counts = np.unique(size_classes, return_counts=True)
    core_xy = cell_xy[earth][size_classes <= classes[np.argmax(counts)]]
    return (
        float(core_xy[:, :, 0].min()),
        float(core_xy[:, :, 0].max()),
        float(core_xy[:, :, 1].min()),
        float(core_xy[:, :, 1].max()),
    )


def _detect_unstructured_core_bounds(dataset, station_coords=None) -> tuple[float, ...] | None:
    full_bounds = [float(value) for value in dataset.GetBounds()]
    xy_bounds = _station_core_xy_bounds(station_coords) or _hexa_core_xy_bounds(dataset)
    if xy_bounds is None:
        return None

    x_min = max(xy_bounds[0], full_bounds[0])
    x_max = min(xy_bounds[1], full_bounds[1])
    y_min = max(xy_bounds[2], full_bounds[2])
    y_max = min(xy_bounds[3], full_bounds[3])
    if x_max <= x_min or y_max <= y_min:
        return None

    core_width = max(x_max - x_min, y_max - y_min)
    vertical_edges = get_unstructured_vertical_edges(dataset)
    z_max = _core_bottom_edge(vertical_edges[vertical_edges >= 0.0], core_width)
    if z_max is None:
        z_max = min(core_width, CORE_MAX_DEPTH_KM)
    z_max = min(z_max, full_bounds[5])
    return x_min, x_max, y_min, y_max, _earth_top_z(dataset, full_bounds[4]), z_max


def _earth_top_z(dataset, default: float) -> float:
    """Highest ground point: top of the non-air cells (Z positive down)."""
    hexa_bounds = get_unstructured_air_visible_z_bounds(dataset)
    if hexa_bounds is not None:
        return hexa_bounds[0]
    grid = pv.wrap(dataset)
    if "resistivity" not in grid.cell_data:
        return default
    values = np.asarray(grid.cell_data["resistivity"], dtype=float)
    earth = np.flatnonzero(np.isfinite(values) & (values > 0.0) & (values < AIR_RESISTIVITY_MIN))
    if earth.size == 0:
        return default
    return float(grid.extract_cells(earth).bounds[4])


def _detect_visualization_core_clip(dataset, station_coords=None) -> dict[str, object] | None:
    if dataset is None:
        return None
    if dataset.IsA("vtkUnstructuredGrid"):
        bounds = _detect_unstructured_core_bounds(dataset, station_coords)
        return {"clip_bounds": bounds} if bounds is not None else None
    if not dataset.IsA("vtkRectilinearGrid"):
        return None

    x_coords = _vtk_array_to_numpy(dataset.GetXCoordinates())
    y_coords = _vtk_array_to_numpy(dataset.GetYCoordinates())
    z_coords = _vtk_array_to_numpy(dataset.GetZCoordinates())
    return _detect_logical_core_clip(x_coords, y_coords, z_coords)


def _detect_logical_core_clip(
    x_coords: np.ndarray,
    y_coords: np.ndarray,
    z_coords: np.ndarray,
) -> dict[str, int] | None:
    x_coords = np.asarray(x_coords, dtype=float)
    y_coords = np.asarray(y_coords, dtype=float)
    z_coords = np.asarray(z_coords, dtype=float)
    if x_coords.size < 2 or y_coords.size < 2:
        return None

    x_widths = np.diff(x_coords)
    y_widths = np.diff(y_coords)
    x_core = _detect_core_run_from_widths(x_widths)
    y_core = _detect_core_run_from_widths(y_widths)
    if x_core is None or y_core is None:
        return None

    x_start, x_end = x_core
    y_start, y_end = y_core
    x_left_padding = int(x_start)
    x_right_padding = int(x_widths.size - x_end)
    y_left_padding = int(y_start)
    y_right_padding = int(y_widths.size - y_end)
    clip_x_start = max(x_left_padding - 1, 0)
    clip_x_end = max(x_right_padding - 1, 0)
    clip_y_start = max(y_left_padding - 1, 0)
    clip_y_end = max(y_right_padding - 1, 0)
    kept_x_span = abs(
        float(x_coords[x_coords.size - 1 - clip_x_end] - x_coords[clip_x_start])
    )
    kept_y_span = abs(
        float(y_coords[y_coords.size - 1 - clip_y_end] - y_coords[clip_y_start])
    )
    surface_index = 0
    if np.any(z_coords >= -1e-6):
        surface_index = int(np.argmax(z_coords >= -1e-6))
    bottom = _core_bottom_edge(
        z_coords[surface_index:],
        max(kept_x_span, kept_y_span),
    )
    clip_z_end = (
        0
        if bottom is None
        else int(z_coords.size - 1 - np.searchsorted(z_coords, bottom))
    )
    return {
        "clip_x_start": clip_x_start,
        "clip_x_end": clip_x_end,
        "clip_y_start": clip_y_start,
        "clip_y_end": clip_y_end,
        "clip_z_start": surface_index,
        "clip_z_end": clip_z_end,
        "core_nx": int(x_end - x_start),
        "core_ny": int(y_end - y_start),
    }


def _bounds_for_cell_clip(
    dataset,
    clip_x_start=0,
    clip_x_end=0,
    clip_y_start=0,
    clip_y_end=0,
    clip_z_start=0,
    clip_z_end=0,
):
    if dataset is None:
        return None
    try:
        if not dataset.IsA("vtkRectilinearGrid"):
            return dataset.GetBounds()
        x_coords = _vtk_array_to_numpy(dataset.GetXCoordinates())
        y_coords = _vtk_array_to_numpy(dataset.GetYCoordinates())
        z_coords = _vtk_array_to_numpy(dataset.GetZCoordinates())
        if x_coords.size < 2 or y_coords.size < 2 or z_coords.size < 2:
            return dataset.GetBounds()

        def _axis_bounds(coords, clip_start, clip_end):
            cell_count = coords.size - 1
            start = min(max(int(clip_start or 0), 0), cell_count)
            end_clip = min(max(int(clip_end or 0), 0), cell_count - start)
            end = cell_count - end_clip
            if end <= start:
                return float(coords[0]), float(coords[-1])
            return float(coords[start]), float(coords[end])

        x_min, x_max = _axis_bounds(x_coords, clip_x_start, clip_x_end)
        y_min, y_max = _axis_bounds(y_coords, clip_y_start, clip_y_end)
        z_min, z_max = _axis_bounds(z_coords, clip_z_start, clip_z_end)
        return (x_min, x_max, y_min, y_max, z_min, z_max)
    except Exception:
        logger.exception("Failed to compute clipped visualization bounds")
        return dataset.GetBounds() if dataset is not None else None


def _vtk_binary_download_payload(dataset, filename: str) -> dict:
    """Serialize a VTK dataset as a compact binary legacy VTK download."""
    import vtk

    writer = vtk.vtkDataSetWriter()
    writer.SetInputData(dataset)
    writer.SetFileTypeToBinary()
    writer.WriteToOutputStringOn()
    writer.Write()
    raw = writer.GetOutputStdString()
    if isinstance(raw, str):
        raw = raw.encode("latin1")
    return {
        "content": base64.b64encode(raw).decode("ascii"),
        "filename": filename,
        "type": "application/octet-stream",
        "base64": True,
    }


def _sites_vtk_download_payload(coords, filename: str) -> dict:
    import vtk
    from vtk.util.numpy_support import numpy_to_vtk

    points_array = np.asarray(coords, dtype=float)
    if points_array.ndim != 2 or points_array.shape[0] == 0:
        raise ValueError("No station coordinates available")
    if points_array.shape[1] < 3:
        padded = np.zeros((points_array.shape[0], 3), dtype=float)
        padded[:, : points_array.shape[1]] = points_array
        points_array = padded

    points = vtk.vtkPoints()
    points.SetData(
        numpy_to_vtk(np.ascontiguousarray(points_array[:, :3]), deep=True)
    )
    polydata = vtk.vtkPolyData()
    polydata.SetPoints(points)
    vertices = vtk.vtkCellArray()
    for index in range(points_array.shape[0]):
        vertices.InsertNextCell(1)
        vertices.InsertCellPoint(index)
    polydata.SetVerts(vertices)
    return _vtk_binary_download_payload(polydata, filename)


def register_visualization_callbacks(
    app,
    logger,
    coord_units,
    get_runtime_state,
    clear_loaded_state,
    begin_load,
    commit_loaded_slots,
    commit_station_metadata,
    get_visualization_meta,
    get_profile_station_info_text,
    decode_uploaded_text,
    load_ws_content,
    load_rho_content,
    read_modem_content,
    create_vtk_visualization,
):
    load_status_batch = LoadStatusBatch()

    @app.callback(
        Output("vis-upload-block", "style"),
        Output("vis-path-block", "style"),
        Input("vis-load-method", "value"),
        prevent_initial_call=True,
    )
    def toggle_load_method_callback(use_path):
        if use_path:
            return {"display": "none"}, {"display": "block"}
        return {"display": "block"}, {"display": "none"}

    @app.callback(
        Output("vis-station-names-block", "style"),
        Input("loaded-data-version", "data"),
    )
    def toggle_station_names_upload(_data_version):
        observed = get_runtime_state()["obs_data"]
        femtic = observed is not None and observed.metadata.get("source_format") == "FEMTIC_observe"
        return {} if femtic else {"display": "none"}

    @app.callback(
        Output("loaded-data-version", "data", allow_duplicate=True),
        Output("vis-file-set-panel", "children", allow_duplicate=True),
        Output("vis-load-status", "children", allow_duplicate=True),
        Output("profile-stations-info", "children", allow_duplicate=True),
        Output("active-profile-store", "data", allow_duplicate=True),
        Output("nlcg-log-upload", "contents", allow_duplicate=True),
        Output("nlcg-log-upload", "filename", allow_duplicate=True),
        Output("misfit-history-upload", "contents", allow_duplicate=True),
        Output("misfit-history-upload", "filename", allow_duplicate=True),
        Output("color-auto-range", "data", allow_duplicate=True),
        *[
            Output(upload_id, "contents", allow_duplicate=True)
            for upload_id in ("vis-grid-upload", "vis-obs-dat-upload", "vis-model-dat-upload",
                              "vis-station-names-upload")
        ],
        Input("vis-clear-loaded-data", "n_clicks"),
        State("active-profile-store", "data"),
        State("ui-language", "value"),
        prevent_initial_call=True,
    )
    def clear_loaded_data(_n_clicks, active_profile, locale="ru"):
        # «Очистить данные»: data, profile, figures and log go; settings stay; no reload.
        # Empty upload contents let the same file be loaded again. Typed 3D colour
        # limits stay; empty ones lose the auto range of the removed model.
        clear_loaded_state()
        load_status_batch.clear()
        state = get_runtime_state()
        corridor_width = _coerce_active_profile(active_profile)["corridor_width_km"]
        return (
            state["data_version"],
            build_file_set_panel(state, locale),
            html.Div(),
            bound_text(station_status_message(state["obs_data"], state["model_data"]), "station-status", locale=locale),
            _default_active_profile(corridor_width),
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
        )

    @app.callback(
        Output("vis-file-set-panel", "children", allow_duplicate=True),
        Output("vis-station-names-upload", "contents", allow_duplicate=True),
        Output("station-labels-version", "data"),
        Input("vis-station-names-upload", "contents"),
        State("vis-station-names-upload", "filename"),
        State("ui-language", "value"),
        prevent_initial_call=True,
    )
    def load_station_names(contents, filename, locale="ru"):
        if not contents:
            raise dash.exceptions.PreventUpdate
        ticket = begin_load()
        observed = get_runtime_state()["obs_data"]
        metadata, error = None, None
        try:
            text = base64.b64decode(contents.split(",", 1)[1], validate=True).decode("utf-8-sig")
            metadata = read_femtic_stations_csv(text, observed, filename or "stations.csv")
        except (ValueError, IndexError, UnicodeError) as failure:
            error = message_text("p1.csv.error", error=message_source(failure))
        if not commit_station_metadata(ticket, observed, metadata, error):
            return no_update, None, no_update
        state = get_runtime_state()
        return build_file_set_panel(state, locale), None, state["station_labels_revision"]

    @app.callback(
        Output("vis-reset-location", "search"),
        Output("loaded-data-version", "data", allow_duplicate=True),
        Input("app-reset-button", "n_clicks"),
        prevent_initial_call=True,
    )
    def reset_application(_n_clicks):
        # «Сбросить данные и настройки»: server clear + page reload (all defaults).
        clear_loaded_state()
        return f"?reset={time.time_ns()}", get_runtime_state()["data_version"]

    @app.callback(
        Output("download-model-vtk-button", "disabled"),
        Output("download-sites-vtk-button", "disabled"),
        Input("loaded-data-version", "data"),
    )
    def toggle_vtk_download_buttons(_data_version):
        state = get_runtime_state()
        model_loaded = state.get("cache_dataset") is not None
        station_dataset = _pick_profile_dataset(
            state.get("model_data"),
            state.get("obs_data"),
        )
        coords = (
            getattr(station_dataset, "coordinates", None)
            if station_dataset is not None
            else None
        )
        coords_array = np.asarray(coords, dtype=float) if coords is not None else None
        sites_loaded = (
            coords_array is not None
            and coords_array.ndim == 2
            and coords_array.shape[0] > 0
        )
        return not model_loaded, not sites_loaded

    @app.callback(
        Output("download-model-vtk", "data"),
        Input("download-model-vtk-button", "n_clicks"),
        prevent_initial_call=True,
    )
    def download_model_vtk(_n_clicks):
        state = get_runtime_state()
        dataset = state.get("cache_dataset")
        if dataset is None:
            raise dash.exceptions.PreventUpdate
        base_name = Path(state.get("loaded_grid_name") or "model").stem or "model"
        return _vtk_binary_download_payload(dataset, f"{base_name}.vtk")

    @app.callback(
        Output("download-sites-vtk", "data"),
        Input("download-sites-vtk-button", "n_clicks"),
        prevent_initial_call=True,
    )
    def download_sites_vtk(_n_clicks):
        state = get_runtime_state()
        station_dataset = _pick_profile_dataset(
            state.get("model_data"),
            state.get("obs_data"),
        )
        coords = (
            getattr(station_dataset, "coordinates", None)
            if station_dataset is not None
            else None
        )
        if coords is None:
            raise dash.exceptions.PreventUpdate
        base_name = Path(state.get("loaded_obs_dat_name") or "sites").stem or "sites"
        try:
            return _sites_vtk_download_payload(coords, f"{base_name}_sites.vtk")
        except ValueError:
            raise dash.exceptions.PreventUpdate

    # One callback per slot (model / obs / mod) with the same body: the renderer drops
    # the response of an older request of the same callback, so a single callback lost
    # the model response when obs/mod were loaded while the model parsed (L1).
    # Within a slot the newer load wins, as in commit_loaded_slots.
    load_outputs = [
        Output(component_id, prop, allow_duplicate=True)
        for component_id, prop in (
            ("vis-load-status", "children"),
            ("clip-x-start", "max"),
            ("clip-x-end", "max"),
            ("clip-y-start", "max"),
            ("clip-y-end", "max"),
            ("clip-z-start", "max"),
            ("clip-z-end", "max"),
            ("clip-x-start", "value"),
            ("clip-x-end", "value"),
            ("clip-y-start", "value"),
            ("clip-y-end", "value"),
            ("clip-z-start", "value"),
            ("clip-z-end", "value"),
            ("vis-file-set-panel", "children"),
            ("profile-stations-info", "children"),
            ("color-auto-range", "data"),
            ("loaded-data-version", "data"),
            ("loaded-grid-size-version", "data"),
            ("active-profile-store", "data"),
            ("nlcg-log-upload", "contents"),
            ("nlcg-log-upload", "filename"),
            ("settings-reset-request", "data"),
            ("vis-grid-upload", "contents"),
            ("vis-obs-dat-upload", "contents"),
            ("vis-model-dat-upload", "contents"),
        )
    ]
    load_states = [
        State("vis-grid-upload", "filename"),
        State("vis-model-dat-upload", "filename"),
        State("vis-obs-dat-upload", "filename"),
        State("vis-grid-path", "value"),
        State("vis-model-dat-path", "value"),
        State("vis-obs-dat-path", "value"),
        State("vis-file-axis-order", "value"),
        State("vis-grid-upload", "last_modified"),
        State("vis-model-dat-upload", "last_modified"),
        State("vis-obs-dat-upload", "last_modified"),
        State("vis-load-remove-data", "value"),
        State("active-profile-store", "data"),
        State("nlcg-log-upload", "filename"),
        State("vis-load-reset-settings", "value"),
        State("ui-language", "value"),
    ]

    def load_visualization_inputs_callback(
        grid_contents,
        model_dat_contents,
        obs_dat_contents,
        grid_path_submit,
        grid_path_clicks,
        model_dat_path_submit,
        model_dat_path_clicks,
        obs_dat_path_submit,
        obs_dat_path_clicks,
        grid_filename,
        model_dat_filename,
        obs_dat_filename,
        grid_path,
        model_dat_path,
        obs_dat_path,
        file_axis_order,
        grid_last_modified,
        model_dat_last_modified,
        obs_dat_last_modified,
        remove_data,
        active_profile,
        nlcg_log_filename,
        reset_settings,
        locale="ru",
    ):
        _ = (
            grid_path_submit,
            grid_path_clicks,
            model_dat_path_submit,
            model_dat_path_clicks,
            obs_dat_path_submit,
            obs_dat_path_clicks,
        )
        swap_xy_to_internal = file_axis_order != "east_north"

        triggered_prop_ids = set((getattr(ctx, "triggered_prop_ids", {}) or {}).keys())
        triggered_id = ctx.triggered_id
        grid_upload_triggered = (
            "vis-grid-upload.contents" in triggered_prop_ids
            or triggered_id == "vis-grid-upload"
        )
        model_dat_upload_triggered = (
            "vis-model-dat-upload.contents" in triggered_prop_ids
            or triggered_id == "vis-model-dat-upload"
        )
        obs_dat_upload_triggered = (
            "vis-obs-dat-upload.contents" in triggered_prop_ids
            or triggered_id == "vis-obs-dat-upload"
        )
        grid_path_triggered = triggered_id in ("vis-grid-path", "vis-grid-path-btn")
        model_dat_path_triggered = triggered_id in (
            "vis-model-dat-path",
            "vis-model-dat-path-btn",
        )
        obs_dat_path_triggered = triggered_id in (
            "vis-obs-dat-path",
            "vis-obs-dat-path-btn",
        )
        def _read_path_text(raw_path: str, what: dict) -> tuple[str, Path]:
            cleaned = (raw_path or "").strip().strip('"').strip("'").strip()
            if not cleaned:
                raise ValueError(message_text("p1.load.path", what=what))
            file_path = Path(cleaned)
            if not file_path.is_file():
                raise ValueError(message_text("p1.load.not_found", path=cleaned))
            return file_path.read_text(encoding="utf-8"), file_path

        if not any(
            [
                grid_upload_triggered and grid_contents,
                model_dat_upload_triggered and model_dat_contents,
                obs_dat_upload_triggered and obs_dat_contents,
                grid_path_triggered and grid_path,
                model_dat_path_triggered and model_dat_path,
                obs_dat_path_triggered and obs_dat_path,
            ]
        ):
            raise dash.exceptions.PreventUpdate

        # The renderer calls back only when upload contents change: empty the used
        # upload so the same file can be loaded again (and is not resent with later loads).
        emptied_uploads = (
            None if grid_upload_triggered else no_update,
            None if obs_dat_upload_triggered else no_update,
            None if model_dat_upload_triggered else no_update,
        )

        # Taken before parsing: decides at commit whether this result is still wanted.
        load_ticket = begin_load()
        load_status_batch.start()
        try:
            status_messages: List[str] = []
            loaded_slots = {}
            file_infos = {}
            station_metadata = None
            station_metadata_error = None

            grid_text = None
            file_name = None
            if grid_upload_triggered and grid_contents:
                grid_text = decode_uploaded_text(grid_contents)
                file_name = grid_filename or "uploaded_model"
                if not _grid_upload_matches_filename(grid_text, file_name):
                    logger.info(
                        "Ignoring transient grid upload filename/content mismatch: %s",
                        file_name,
                    )
                    raise dash.exceptions.PreventUpdate
                grid_info = _file_info(
                    [file_name], _upload_size_bytes(grid_contents), grid_last_modified
                )
            elif grid_path_triggered and grid_path:
                grid_text, grid_file = _read_path_text(grid_path, message("vis.files.lower.grid"))
                file_name = grid_file.name
                grid_stat = grid_file.stat()
                grid_info = _file_info(
                    [file_name], grid_stat.st_size, grid_stat.st_mtime, str(grid_file.parent)
                )

            if grid_text is not None:
                ext = Path(file_name).suffix.lower()
                if ext == ".ws":
                    new_grid = load_ws_content(
                        grid_text,
                        source_name=file_name,
                        units=coord_units,
                        swap_xy_to_internal=swap_xy_to_internal,
                    )
                elif ext == ".vtk":
                    from mtvis.femtic_vtk_loader import load_femtic_vtk_content

                    new_grid = load_femtic_vtk_content(
                        grid_text,
                        source_name=file_name,
                        units=coord_units,
                        swap_xy_to_internal=swap_xy_to_internal,
                    )
                elif ext == ".rho" or not ext:
                    new_grid = load_rho_content(
                        grid_text,
                        source_name=file_name,
                        swap_xy_to_internal=swap_xy_to_internal,
                    )
                else:
                    raise ValueError(message_text("p1.load.model_type"))

                if new_grid is None:
                    raise ValueError(message_text("p1.load.model_error", name=file_name))

                loaded_slots["grid"] = (new_grid, file_name)
                file_infos["grid"] = {**grid_info, "axis_order": file_axis_order}

            model_texts = None
            names_list = None
            model_sizes = []
            model_modified = []
            model_folder = None
            if model_dat_upload_triggered and model_dat_contents:
                contents_list = (
                    model_dat_contents
                    if isinstance(model_dat_contents, list)
                    else [model_dat_contents]
                )
                names_list = (
                    model_dat_filename
                    if isinstance(model_dat_filename, list)
                    else [model_dat_filename]
                )
                model_texts = [decode_uploaded_text(content) for content in contents_list]
                if len(names_list) < len(model_texts):
                    names_list = names_list + [None] * (len(model_texts) - len(names_list))
                model_sizes = [_upload_size_bytes(content) for content in contents_list]
                model_modified = (
                    model_dat_last_modified
                    if isinstance(model_dat_last_modified, list)
                    else [model_dat_last_modified]
                )
                model_modified = model_modified + [None] * (
                    len(model_texts) - len(model_modified)
                )
            elif model_dat_path_triggered and model_dat_path:
                path_text, model_file = _read_path_text(model_dat_path, message("vis.files.lower.mod"))
                model_texts = [path_text]
                names_list = [model_file.name]
                model_stat = model_file.stat()
                model_sizes = [model_stat.st_size]
                model_modified = [model_stat.st_mtime]
                model_folder = str(model_file.parent)

            def _model_files_info(indices, axis_order=None):
                modified = [model_modified[i] for i in indices if model_modified[i]]
                return _file_info(
                    [names_list[i] or message_text("p1.load.unnamed") for i in indices],
                    sum(model_sizes[i] for i in indices),
                    max(modified) if modified else None,
                    model_folder,
                    axis_order,
                )

            if model_texts is not None:
                from mtvis.femtic_csv_loader import (
                    is_femtic_result_csv,
                    load_femtic_result_csvs,
                )

                model_items = list(zip(model_texts, names_list))
                femtic_flags = [is_femtic_result_csv(text) for text, _name in model_items]
                femtic_items = [
                    item for item, is_femtic in zip(model_items, femtic_flags) if is_femtic
                ]

                if femtic_items:
                    femtic_texts = [text for text, _name in femtic_items]
                    ignored_names = [
                        name or message_text("p1.load.unnamed")
                        for (_text, name), is_femtic in zip(model_items, femtic_flags)
                        if not is_femtic
                    ]
                    new_model_data = load_femtic_result_csvs(
                        femtic_texts,
                        which="cal",
                        source_name="FEMTIC result CSV",
                    )
                    if new_model_data is None or not new_model_data.stations:
                        raise ValueError(message_text("p1.load.result_error"))
                    loaded_model_dat_name = f"FEMTIC result CSV ({len(femtic_texts)} файл.)"
                    loaded_slots["mod"] = (new_model_data, loaded_model_dat_name)
                    file_infos["mod"] = _model_files_info(
                        [i for i, is_femtic in enumerate(femtic_flags) if is_femtic]
                    )
                    if ignored_names:
                        status_messages.append(
                            message_text("p1.load.ignored", names=join_messages(ignored_names[:5], ", "))
                        )
                else:
                    skipped_names = []
                    for model_index, (model_text, raw_name) in enumerate(model_items):
                        file_name = raw_name or "model.dat"
                        new_model_data = read_modem_content(
                            model_text,
                            source_name=file_name,
                            units=coord_units,
                            swap_xy_to_internal=swap_xy_to_internal,
                        )
                        if new_model_data is not None and new_model_data.stations:
                            loaded_slots["mod"] = (new_model_data, file_name)
                            file_infos["mod"] = _model_files_info(
                                [model_index], file_axis_order
                            )
                            break
                        skipped_names.append(str(file_name))
                    else:
                        status_messages.append(
                            message_text("p1.load.unrecognized", names=", ".join(skipped_names[:5]))
                        )

            obs_dat_text = None
            obs_file = None
            if obs_dat_upload_triggered and obs_dat_contents:
                obs_dat_text = decode_uploaded_text(obs_dat_contents)
                file_name = obs_dat_filename or "obs.dat"
                obs_info = _file_info(
                    [file_name], _upload_size_bytes(obs_dat_contents), obs_dat_last_modified
                )
            elif obs_dat_path_triggered and obs_dat_path:
                obs_dat_text, obs_file = _read_path_text(obs_dat_path, message("vis.files.lower.obs"))
                file_name = obs_file.name
                obs_stat = obs_file.stat()
                obs_info = _file_info(
                    [file_name], obs_stat.st_size, obs_stat.st_mtime, str(obs_file.parent)
                )

            if obs_dat_text is not None:
                from mtvis.femtic_obs_loader import (
                    is_femtic_obs_content,
                    load_femtic_obs_content,
                )

                if is_femtic_obs_content(obs_dat_text):
                    new_obs_data = load_femtic_obs_content(
                        obs_dat_text,
                        source_name=file_name,
                        units=coord_units,
                        swap_xy_to_internal=swap_xy_to_internal,
                    )
                else:
                    new_obs_data = read_modem_content(
                        obs_dat_text,
                        source_name=file_name,
                        units=coord_units,
                        swap_xy_to_internal=swap_xy_to_internal,
                    )
                if new_obs_data is None or not new_obs_data.stations:
                    raise ValueError(message_text("p1.load.obs_error", name=file_name))
                loaded_slots["obs"] = (new_obs_data, file_name)
                file_infos["obs"] = {**obs_info, "axis_order": file_axis_order}
                if obs_file is not None and new_obs_data.metadata.get("source_format") == "FEMTIC_observe":
                    sidecar = obs_file.with_name("stations.csv")
                    try:
                        if sidecar.is_file():
                            station_metadata = read_femtic_stations_csv(
                                sidecar.read_text(encoding="utf-8-sig"), new_obs_data, sidecar.name,
                            )
                    except (OSError, UnicodeError, ValueError) as error:
                        station_metadata_error = message_text("p1.csv.error", error=message_source(error))

            remove_data = remove_data or REMOVE_DATA_IF_OTHER_SIZE
            commit_result = commit_loaded_slots(
                load_ticket, loaded_slots, file_infos, remove_data=remove_data,
                station_metadata=station_metadata, station_metadata_error=station_metadata_error,
            )
            committed_slots = commit_result.committed
            if loaded_slots and not committed_slots:
                logger.info(
                    "Discarding outdated visualization load: %s",
                    ", ".join(sorted(loaded_slots)),
                )
                raise dash.exceptions.PreventUpdate
            state = get_runtime_state()

            _field_options, max_x, max_y, max_z, clean_values = get_visualization_meta()
            clip_x_max = max(0, max_x)
            clip_y_max = max(0, max_y)
            clip_z_max = max(0, max_z)
            clean_values_array = np.asarray(clean_values, dtype=float)
            clean_values_array = clean_values_array[
                np.isfinite(clean_values_array) & (clean_values_array > 0.0)
            ]
            if clean_values_array.size > 0:
                color_min = float(np.nanmin(clean_values_array))
                color_max = float(np.nanmax(clean_values_array))
            else:
                color_min, color_max = DEFAULT_RESISTIVITY_COLOR_RANGE
            if color_max <= color_min:
                color_max = color_min * 10.0
            color_min, color_max = callbacks_utils.pretty_resistivity_range(
                color_min,
                color_max,
            )

            # Profile rules: removed with the data it was drawn on, or when new data
            # have fewer than 2 stations in its corridor (another project).
            profile_value = no_update
            log_contents_value = no_update
            log_filename_value = no_update
            corridor_width = _coerce_active_profile(active_profile)["corridor_width_km"]
            if commit_result.removed:
                profile_removed = bool(_coerce_active_profile(active_profile)["points"])
                if profile_removed:
                    profile_value = _default_active_profile(corridor_width)
                if nlcg_log_filename:
                    log_contents_value = None
                    log_filename_value = None
                status_messages[:0] = _data_removal_status(
                    commit_result.removed,
                    remove_data,
                    log_removed=bool(nlcg_log_filename),
                    profile_removed=profile_removed,
                )
            elif _profile_lost_by_new_data(
                active_profile,
                [
                    state[_STATE_DATA_KEYS[slot]]
                    for slot in sorted(committed_slots & {"obs", "mod"})
                ],
            ):
                profile_value = _default_active_profile(corridor_width)
                status_messages.insert(
                    0, message_text("p1.load.profile_lost")
                )

            # «При загрузке модели сбрасывать»: groups B/C by the reset callback.
            reset_scope = (
                reset_settings
                if "grid" in committed_slots and reset_settings in _RESET_STATUS
                else RESET_NOTHING
            )
            reset_request = no_update
            if reset_scope != RESET_NOTHING:
                reset_request = {"scope": reset_scope, "token": time.time_ns()}
                status_messages.append(_RESET_STATUS[reset_scope])

            # The file-set panel shows what was loaded; the status keeps only notes.
            status_text = join_messages(status_messages, "; ")
            status_block = _load_status_block(load_status_batch.add(status_text))

            # Grid-dependent settings (group A) are kept for a model of the same size.
            grid_resized = commit_result.grid_resized
            clip_x_max_output = clip_x_max if grid_resized else no_update
            clip_y_max_output = clip_y_max if grid_resized else no_update
            clip_z_max_output = clip_z_max if grid_resized else no_update
            clip_zero_value = 0 if grid_resized else no_update
            # Empty 3D colour-range fields take the new model's range (typed ones stay).
            color_auto_range = (
                [color_min, color_max] if "grid" in committed_slots else no_update
            )

            return (
                status_block,
                clip_x_max_output,
                clip_x_max_output,
                clip_y_max_output,
                clip_y_max_output,
                clip_z_max_output,
                clip_z_max_output,
                clip_zero_value,
                clip_zero_value,
                clip_zero_value,
                clip_zero_value,
                clip_zero_value,
                clip_zero_value,
                build_file_set_panel(state, locale),
                bound_text(station_status_message(state["obs_data"], state["model_data"]), "station-status", locale=locale),
                color_auto_range,
                state["data_version"],
                state["grid_size_version"] if grid_resized else no_update,
                profile_value,
                log_contents_value,
                log_filename_value,
                reset_request,
                *emptied_uploads,
            )

        except dash.exceptions.PreventUpdate:
            raise
        except Exception as error:
            logger.exception("Ошибка загрузки файлов визуализации: %s", error)
            status_block = _load_status_block(
                load_status_batch.add(message_text("p1.load.error", error=message_source(error)), is_error=True)
            )
            no_change = [no_update] * 21
            return tuple([status_block] + no_change + list(emptied_uploads))
        finally:
            load_status_batch.finish()

    # Positions of each slot's inputs in load_visualization_inputs_callback's signature.
    slot_inputs = (
        (("vis-grid-upload", "vis-grid-path", "vis-grid-path-btn"), (0, 3, 4)),
        (("vis-obs-dat-upload", "vis-obs-dat-path", "vis-obs-dat-path-btn"), (2, 7, 8)),
        (("vis-model-dat-upload", "vis-model-dat-path", "vis-model-dat-path-btn"), (1, 5, 6)),
    )
    for (upload_id, path_id, button_id), positions in slot_inputs:

        def load_slot(contents, path_submit, path_clicks, *states, _positions=positions):
            inputs = [None] * 9
            for position, value in zip(_positions, (contents, path_submit, path_clicks)):
                inputs[position] = value
            return load_visualization_inputs_callback(*inputs, *states)

        app.callback(
            load_outputs,
            [
                Input(upload_id, "contents"),
                Input(path_id, "n_submit"),
                Input(button_id, "n_clicks"),
            ],
            load_states,
            prevent_initial_call=True,
        )(load_slot)

    # Station clicks append vertices in the browser: a server callback reads the
    # store as State, and the Dash renderer drops its pending request when the
    # next click comes, so fast clicks lost vertices. The store's width is kept
    # current by the corridor branch below.
    app.clientside_callback(
        """
        function(clickData, profile) {
            const noUpdate = window.dash_clientside.no_update;
            const point = clickData && clickData.points && clickData.points[0];
            const custom = point && point.customdata;
            if (!Array.isArray(custom) || custom.length < 3) {
                return noUpdate;
            }
            const x = Number(custom[1]);
            const y = Number(custom[2]);
            if (!Number.isFinite(x) || !Number.isFinite(y)) {
                return noUpdate;
            }
            const points = (profile && profile.points) || [];
            const last = points[points.length - 1];
            if (last && Math.abs(x - last.x) <= 1e-9 && Math.abs(y - last.y) <= 1e-9) {
                return noUpdate;
            }
            const width = profile && Number.isFinite(profile.corridor_width_km)
                ? profile.corridor_width_km
                : __DEFAULT_WIDTH__;
            // "edit": the 2D slice / pseudosections wait for the click pause.
            return {
                points: points.concat([{name: String(custom[0]), x: x, y: y,
                    station_key: custom[4] || null, station_source: custom[5] || null}]),
                corridor_width_km: width,
                edit: "click",
            };
        }
        """.replace("__DEFAULT_WIDTH__", repr(DEFAULT_PROFILE_CORRIDOR_KM)),
        Output("active-profile-store", "data", allow_duplicate=True),
        Input("profile-selection-graph", "clickData"),
        State("active-profile-store", "data"),
        prevent_initial_call=True,
    )

    @app.callback(
        Output("active-profile-store", "data"),
        [
            Input("profile-selection-graph", "relayoutData"),
            Input("profile-selection-undo-button", "n_clicks"),
            Input("profile-selection-clear-button", "n_clicks"),
            Input("profile-corridor-width", "value"),
        ],
        State("active-profile-store", "data"),
        prevent_initial_call=True,
    )
    def update_active_profile_store(
        relayout_data,
        undo_clicks,
        clear_clicks,
        corridor_width,
        active_profile,
    ):
        # Removal by data loads lives in the load callback (profile rules).
        del undo_clicks, clear_clicks

        profile_state = _coerce_active_profile(active_profile)
        trigger_prop = ctx.triggered[0]["prop_id"] if ctx.triggered else ""
        trigger_id = ctx.triggered_id

        try:
            width_value = float(corridor_width) if corridor_width is not None else profile_state["corridor_width_km"]
        except (TypeError, ValueError):
            width_value = profile_state["corridor_width_km"]
        if not np.isfinite(width_value) or width_value < 0.0:
            width_value = profile_state["corridor_width_km"]

        if trigger_id == "profile-selection-clear-button":
            return _default_active_profile(width_value)

        if trigger_id == "profile-selection-undo-button":
            updated_points = profile_state["points"][:-1]
            # "edit": the 2D slice / pseudosections wait for the click pause.
            return {"points": updated_points, "corridor_width_km": width_value, "edit": "click"}

        if trigger_id == "profile-corridor-width":
            return {"points": profile_state["points"], "corridor_width_km": width_value}

        if trigger_prop == "profile-selection-graph.relayoutData":
            drawn_points = _extract_profile_points_from_relayout(relayout_data)
            if drawn_points is None:
                # Zoom / pan: the answer would carry the points sent with the request
                # and drop station clicks made meanwhile (they are added in the browser).
                raise dash.exceptions.PreventUpdate
            return {"points": drawn_points, "corridor_width_km": width_value}

        raise dash.exceptions.PreventUpdate

    @app.callback(
        [Output("profile-selection-source", "data"), Output("profile-selection-status", "children")],
        [Input("loaded-data-version", "data"), Input("active-profile-store", "data")],
        State("ui-language", "value"),
    )
    def update_profile_selection_view(_data_version, active_profile, locale="ru"):
        del _data_version
        state = get_runtime_state()
        station_names = state.get("station_names", StationNames())
        model_data = state["model_data"]
        obs_data = state["obs_data"]
        profile_state = _coerce_active_profile(active_profile)
        figure = _build_profile_selection_figure(model_data, obs_data, profile_state, station_names)

        dataset = _pick_profile_dataset(model_data, obs_data)
        if dataset is None or not getattr(dataset, "stations", None):
            status_text = message("vis.profile.load")
        elif len(profile_state["points"]) < 2:
            status_text = message("vis.profile.selecting", stations=len(dataset.stations),
                                  vertices=len(profile_state["points"]), width=profile_state["corridor_width_km"])
        else:
            profile_length = _active_profile_length_km(profile_state["points"])
            status_text = message("vis.profile.active", vertices=len(profile_state["points"]),
                                  length=profile_length, width=profile_state["corridor_width_km"],
                                  direction=_profile_direction_message(profile_state["points"]))

        return figure, bound_text(status_text, "profile-status", locale=locale)

    @app.callback(
        Output("profile-selection-graph", "figure"),
        Input("profile-selection-source", "data"),
        Input("ui-language", "value"),
        Input("station-labels-version", "data"),
        State("profile-selection-graph", "figure"),
    )
    def present_profile_selection_view(source, locale, _labels_version, current_figure):
        import copy

        fresh = "profile-selection-source.data" in ctx.triggered_prop_ids
        figure = copy.deepcopy(source) if fresh else current_figure
        if not figure:
            return no_update
        names = get_runtime_state().get("station_names", StationNames())
        patch = combined_text_patch(slice_text_patch(figure, locale), station_label_patch(figure, names))
        return apply_text_patch(figure, patch) if fresh else patch

    @app.callback(
        [
            Output("clip-x-start", "value", allow_duplicate=True),
            Output("clip-x-end", "value", allow_duplicate=True),
            Output("clip-y-start", "value", allow_duplicate=True),
            Output("clip-y-end", "value", allow_duplicate=True),
            Output("clip-z-start", "value", allow_duplicate=True),
            Output("clip-z-end", "value", allow_duplicate=True),
            *[
                Output(component_id, "value", allow_duplicate=True)
                for component_id in CLIP_KM_INPUT_IDS
            ],
            Output("clip-to-core-status", "children"),
            Output("clip-to-core-trigger", "data"),
        ],
        [
            Input("clip-to-core-button", "n_clicks"),
            Input("clip-reset-button", "n_clicks"),
        ],
        State("ui-language", "value"),
        prevent_initial_call=True,
    )
    def clip_visualization_to_core(_core_clicks, _reset_clicks, locale="ru"):
        del _core_clicks, _reset_clicks
        state = get_runtime_state()
        cache_dataset = state["cache_dataset"]
        if cache_dataset is None:
            raise dash.exceptions.PreventUpdate
        unchanged_cells = [no_update] * 6
        unchanged_km = [no_update] * 6
        is_unstructured = cache_dataset.IsA("vtkUnstructuredGrid")

        if ctx.triggered_id == "clip-reset-button":
            if is_unstructured:
                return (
                    *unchanged_cells,
                    *_rounded_km_bounds(cache_dataset.GetBounds()),
                    "",
                    no_update,
                )
            return (0, 0, 0, 0, 0, 0, *unchanged_km, "", no_update)

        station_dataset = _pick_profile_dataset(state["model_data"], state["obs_data"])
        station_coords = (
            station_dataset.coordinates
            if station_dataset is not None and station_dataset.stations
            else None
        )
        core_clip = _detect_visualization_core_clip(cache_dataset, station_coords)
        if core_clip is None:
            status = message("vis.clip.undefined" if is_unstructured else "vis.clip.undetected")
            return (*unchanged_cells, *unchanged_km, bound_text(status, "clip-status", locale=locale), no_update)

        if "clip_bounds" in core_clip:
            bounds = core_clip["clip_bounds"]
            source = (
                "vis.clip.by_stations"
                if _station_core_xy_bounds(station_coords) is not None
                else "vis.clip.by_grid"
            )
            status_text = bound_text(message("vis.clip.bounds", source=message(source),
                x0=bounds[0], x1=bounds[1], y0=bounds[2], y1=bounds[3], z0=bounds[4], z1=bounds[5]), "clip-status", locale=locale)
            return (
                *unchanged_cells,
                *_rounded_km_bounds(bounds),
                status_text,
                no_update,
            )

        status_text = bound_text(message("vis.clip.cells", **core_clip), "clip-status", locale=locale)
        return (
            core_clip["clip_x_start"],
            core_clip["clip_x_end"],
            core_clip["clip_y_start"],
            core_clip["clip_y_end"],
            core_clip["clip_z_start"],
            core_clip["clip_z_end"],
            *unchanged_km,
            status_text,
            time.time_ns(),
        )

    @app.callback(
        [
            Output("clip-cells-block", "style"),
            Output("clip-km-block", "style"),
            # Plain outputs (clip_visualization_to_core has the duplicates): with
            # allow_duplicate the 3D view would not wait for them and render twice.
            *[Output(component_id, "value") for component_id in CLIP_KM_INPUT_IDS],
            Output("clip-km-dataset-id", "data"),
        ],
        Input("loaded-grid-size-version", "data"),
        State("clip-km-dataset-id", "data"),
        prevent_initial_call=True,
    )
    def sync_clip_km_block(_grid_size_version, known_dataset_id):
        del _grid_size_version
        state = get_runtime_state()
        cache_dataset = state["cache_dataset"]
        # Identifies the grid by its load, not by id() (reusable once the grid is freed).
        dataset_id = [state["data_version"]["generation"], state["data_version"]["grid"]]
        if cache_dataset is None or dataset_id == known_dataset_id:
            raise dash.exceptions.PreventUpdate
        if not cache_dataset.IsA("vtkUnstructuredGrid"):
            return ({}, {"display": "none"}, *[None] * 6, dataset_id)
        return (
            {"display": "none"},
            {},
            *_rounded_km_bounds(cache_dataset.GetBounds()),
            dataset_id,
        )

    @app.callback(
        [
            Output("vtk-axis-label-scale", "value"),
            Output("vtk-axis-number-scale", "value"),
            Output("vtk-axis-tick-length", "value"),
            Output("vtk-axis-label-offset", "value"),
            Output("vtk-axis-x-tick-step", "value"),
            Output("vtk-axis-y-tick-step", "value"),
            Output("vtk-axis-z-tick-step", "value"),
        ],
        [
            Input("loaded-grid-size-version", "data"),
            Input("clip-x-start", "value"),
            Input("clip-x-end", "value"),
            Input("clip-y-start", "value"),
            Input("clip-y-end", "value"),
            Input("clip-z-start", "value"),
            Input("clip-z-end", "value"),
            Input("clip-to-core-trigger", "data"),
            Input("hide-air-cells-checkbox", "value"),
            *[Input(component_id, "value") for component_id in CLIP_KM_INPUT_IDS],
        ],
    )
    def populate_axis_style_controls(
        _grid_size_version,
        clip_x_start,
        clip_x_end,
        clip_y_start,
        clip_y_end,
        clip_z_start,
        clip_z_end,
        _clip_to_core_trigger,
        hide_air_cells,
        *clip_km_values,
    ):
        del _grid_size_version, _clip_to_core_trigger
        cache_dataset = get_runtime_state()["cache_dataset"]
        if cache_dataset is None:
            return (no_update, no_update, no_update, no_update, no_update, no_update, no_update)
        try:
            if cache_dataset.IsA("vtkUnstructuredGrid"):
                bounds = _km_clip_bounds(clip_km_values) or cache_dataset.GetBounds()
            else:
                bounds = _bounds_for_cell_clip(
                    cache_dataset,
                    clip_x_start=clip_x_start,
                    clip_x_end=clip_x_end,
                    clip_y_start=clip_y_start,
                    clip_y_end=clip_y_end,
                    clip_z_start=clip_z_start,
                    clip_z_end=clip_z_end,
                )
            if (
                bounds is not None
                and cache_dataset.IsA("vtkUnstructuredGrid")
                and "hide" in (hide_air_cells or [])
            ):
                visible_z_bounds = get_unstructured_air_visible_z_bounds(cache_dataset)
                if visible_z_bounds is not None:
                    bounds = list(bounds)
                    bounds[4] = max(bounds[4], visible_z_bounds[0])
                    bounds[5] = min(bounds[5], visible_z_bounds[1])
            if bounds is None:
                return (no_update, no_update, no_update, no_update, no_update, no_update, no_update)
            axes_style = compute_auto_axes_style(bounds)
        except Exception:
            logger.exception("Failed to compute default custom-axis controls")
            return (no_update, no_update, no_update, no_update, no_update, no_update, no_update)

        return (
            float(axes_style["label_scale"]),
            float(axes_style["number_scale"]),
            float(axes_style["tick_length"]),
            float(axes_style["label_offset"]),
            float(axes_style["major_tick_spacing_y"]),
            float(axes_style["major_tick_spacing_x"]),
            float(axes_style["major_tick_spacing_z"]),
        )

    app.clientside_callback(
        """
        function(requestToken) {
            return new Promise((resolve) => {
                window.requestAnimationFrame(() => {
                    window.requestAnimationFrame(() => {
                        window.setTimeout(() => resolve(Date.now()), 750);
                    });
                });
            });
        }
        """,
        Output("vtk-viewer", "triggerResetCamera", allow_duplicate=True),
        Input("vtk-camera-refit-request", "data"),
        prevent_initial_call=True,
    )

    @app.callback(
        [Output(block_id, "style") for _mode, block_id in _AXES_SETTINGS_BLOCKS],
        Input("vtk-axes-mode", "value"),
    )
    def toggle_axes_settings_blocks(axes_mode):
        return list(_axes_settings_block_styles(axes_mode))

    # dash_vtk 0.0.9 exposes neither the cube-axes line color (vtk.js draws it
    # white, invisible on the white background) nor a tick count (d3 ticks(5)
    # overlap on axes that are short on screen). The vtk.js actor is reachable
    # only through the representation's React instance: the hook recolors it
    # and wraps its tick geometry/text builders to keep every k-th tick so
    # labels do not overlap in the current view.
    # The same hook handles "HiDPI" for every mode: the View sizes its canvas in
    # CSS pixels and the browser stretches it on scaled displays (blurry, bold
    # 1 px lines). The View's ResizeObserver calls `view.onResize()`, so an
    # instance override renders at devicePixelRatio; deleting it restores the
    # original. Picking and the interactor already scale by canvas/CSS size.
    # The vtk.js label sizes are canvas pixels, so they are scaled by the ratio.
    app.clientside_callback(
        """
        function(_children, hiDpi, axesMode, lineTone) {
            const noUpdate = window.dash_clientside.no_update;
            const hiDpiEnabled = (hiDpi || []).includes("enabled");
            const nativeMode = axesMode === __NATIVE_MODE__;
            const lineGrey = lineTone === "dark" ? 0.2 : 0.4;
            const setHiDpi = (view) => {
                if (Boolean(view.__mtvisHiDpi) === hiDpiEnabled) {
                    return;
                }
                view.__mtvisHiDpi = hiDpiEnabled;
                if (hiDpiEnabled) {
                    view.onResize = function () {
                        const container = this.containerRef.current;
                        if (!container) {
                            return;
                        }
                        const rect = container.getBoundingClientRect();
                        const ratio = window.devicePixelRatio || 1;
                        this.openglRenderWindow.setSize(
                            Math.max(Math.round(rect.width * ratio), 10),
                            Math.max(Math.round(rect.height * ratio), 10)
                        );
                        this.renderWindow.render();
                    };
                } else {
                    delete view.onResize;
                }
                view.onResize();
            };
            const scaleNativeText = (representation) => {
                const style = representation.props.cubeAxesStyle;
                if (!style || !style.axisTextStyle || !style.tickTextStyle) {
                    return;
                }
                const ratio = representation.view.__mtvisHiDpi ? (window.devicePixelRatio || 1) : 1;
                representation.cubeAxes.set({
                    axisTextStyle: {...style.axisTextStyle, fontSize: style.axisTextStyle.fontSize * ratio},
                    tickTextStyle: {...style.tickTextStyle, fontSize: style.tickTextStyle.fontSize * ratio},
                    tickLabelPixelOffset: style.tickLabelPixelOffset * ratio,
                    axisTitlePixelOffset: style.axisTitlePixelOffset * ratio,
                });
            };
            const findRepresentation = () => {
                const element = document.getElementById(__SURFACE_ID__);
                if (!element) {
                    return null;
                }
                const fiberKey = Object.keys(element).find(
                    (key) => key.startsWith("__reactFiber$")
                        || key.startsWith("__reactInternalInstance$")
                );
                let fiber = fiberKey ? element[fiberKey] : null;
                for (; fiber; fiber = fiber.return) {
                    if (fiber.stateNode && fiber.stateNode.cubeAxes && fiber.stateNode.view) {
                        return fiber.stateNode;
                    }
                }
                return null;
            };
            const thinTicks = (representation, ticks, labels) => {
                const cubeAxes = representation.cubeAxes;
                const view = representation.view;
                const bounds = cubeAxes.getDataBounds();
                const fontSize = (cubeAxes.getTickTextStyle() || {}).fontSize || 11;
                const center = [0, 1, 2].map((axis) => 0.5 * (bounds[2 * axis] + bounds[2 * axis + 1]));
                const toDisplay = (point) => view.openglRenderWindow.worldToDisplay(
                    point[0], point[1], point[2], view.renderer
                );
                const thinnedTicks = [];
                const thinnedLabels = [];
                for (let axis = 0; axis < 3; axis++) {
                    const values = ticks[axis] || [];
                    const texts = labels ? labels[axis] || [] : [];
                    if (values.length < 3) {
                        thinnedTicks.push(values);
                        thinnedLabels.push(texts);
                        continue;
                    }
                    const step = values[1] - values[0];
                    const start = center.slice();
                    const end = center.slice();
                    end[axis] += step;
                    const a = toDisplay(start);
                    const b = toDisplay(end);
                    const dx = Math.abs(b[0] - a[0]);
                    const dy = Math.abs(b[1] - a[1]);
                    const longest = Math.max(...values.map((value, i) => String(texts[i] ?? value).length));
                    const width = 0.65 * fontSize * longest + 6;
                    const height = 1.4 * fontSize;
                    let stride = 1;
                    while (stride < values.length && stride * dx < width && stride * dy < height) {
                        stride += 1;
                    }
                    const keptTicks = [];
                    const keptTexts = [];
                    values.forEach((value, i) => {
                        if (Math.round(value / step) % stride === 0) {
                            keptTicks.push(value);
                            keptTexts.push(texts[i]);
                        }
                    });
                    thinnedTicks.push(keptTicks);
                    thinnedLabels.push(keptTexts);
                }
                return [thinnedTicks, thinnedLabels];
            };
            const installHook = (representation) => {
                const cubeAxes = representation.cubeAxes;
                cubeAxes.getProperty().setColor(lineGrey, lineGrey, lineGrey);
                if (cubeAxes.__mtvisTickThinning) {
                    return;
                }
                cubeAxes.__mtvisTickThinning = true;
                const updatePolyData = cubeAxes.updatePolyData;
                const updateTextData = cubeAxes.updateTextData;
                cubeAxes.updatePolyData = (faces, edges, ticks) => updatePolyData(
                    faces, edges, thinTicks(representation, ticks, null)[0]
                );
                cubeAxes.updateTextData = (faces, edges, ticks, labels) => {
                    const [keptTicks, keptLabels] = thinTicks(representation, ticks, labels);
                    return updateTextData(faces, edges, keptTicks, keptLabels);
                };
                // Rebuild once with the wrapped builders.
                cubeAxes.modified();
            };
            // Without a model surface in the new scene there is nothing to
            // style; polling for it would keep Dash "Updating..." for 5 s.
            const hasSurface = (node) => {
                if (Array.isArray(node)) {
                    return node.some(hasSurface);
                }
                const props = node && node.props;
                return Boolean(props) && (props.id === __SURFACE_ID__ || hasSurface(props.children));
            };
            if (!hasSurface(_children)) {
                return noUpdate;
            }
            return new Promise((resolve) => {
                let attempts = 0;
                const apply = () => {
                    const representation = findRepresentation();
                    if (representation) {
                        setHiDpi(representation.view);
                        if (nativeMode) {
                            installHook(representation);
                            scaleNativeText(representation);
                        }
                        representation.view.renderView();
                        resolve(Date.now());
                    } else if (++attempts > 50) {
                        resolve(noUpdate);
                    } else {
                        window.setTimeout(apply, 100);
                    }
                };
                // Deferred so dash_vtk has applied the new props (it resets
                // the cube-axes text style from them) before they are scaled.
                window.setTimeout(apply, 0);
            });
        }
        """.replace("__NATIVE_MODE__", f'"{AXES_MODE_NATIVE}"').replace(
            "__SURFACE_ID__", f'"{MODEL_SURFACE_REPRESENTATION_ID}"'
        ),
        Output("vtk-native-axes-styled", "data"),
        Input("vtk-viewer", "children"),
        Input("vtk-hidpi-checkbox", "value"),
        State("vtk-axes-mode", "value"),
        State("vtk-axes-line-tone", "value"),
        prevent_initial_call=True,
    )

    # PNG export: the vtk.js render window renders once at `scale` times the
    # on-screen (CSS) size and captures that frame; the colour bar SVG is drawn
    # beside it at the same scale, so it stays sharp. Optional trimming removes
    # the white background around the model.
    app.clientside_callback(
        """
        function(nClicks, scaleValue, trimValue) {
            if (!nClicks) {
                return window.dash_clientside.no_update;
            }
            return (async () => {
            const findView = () => {
                const element = document.getElementById(__SURFACE_ID__);
                if (!element) {
                    return null;
                }
                const fiberKey = Object.keys(element).find(
                    (key) => key.startsWith("__reactFiber$")
                        || key.startsWith("__reactInternalInstance$")
                );
                let fiber = fiberKey ? element[fiberKey] : null;
                for (; fiber; fiber = fiber.return) {
                    if (fiber.stateNode && fiber.stateNode.view && fiber.stateNode.view.openglRenderWindow) {
                        return fiber.stateNode.view;
                    }
                }
                return null;
            };
            const loadImage = (src) => new Promise((resolve, reject) => {
                const image = new Image();
                image.onload = () => resolve(image);
                image.onerror = () => reject(new Error("image"));
                image.src = src;
            });
            const view = findView();
            const container = view && view.containerRef && view.containerRef.current;
            if (!container) {
                return {key: "vis.png_no_scene"};
            }
            const glWindow = view.openglRenderWindow;
            const gl = glWindow.get3DContext();
            const maxSide = gl ? Math.min(...gl.getParameter(gl.MAX_VIEWPORT_DIMS)) : 4096;
            const rect = container.getBoundingClientRect();
            const scale = Math.min(
                Math.max(Number(scaleValue) || 1, 1),
                maxSide / Math.max(rect.width, rect.height, 1)
            );
            const width = Math.round(rect.width * scale);
            const height = Math.round(rect.height * scale);

            const originalSize = glWindow.getSize().slice();
            let sceneUrl;
            try {
                glWindow.setSize(width, height);
                const capture = glWindow.captureNextImage("image/png");
                view.renderWindow.render();
                sceneUrl = await capture;
            } finally {
                glWindow.setSize(originalSize[0], originalSize[1]);
                view.renderWindow.render();
            }
            const scene = await loadImage(sceneUrl);

            let box = {x: 0, y: 0, w: width, h: height};
            let margin = 0;
            if ((trimValue || []).includes("trim")) {
                const probe = document.createElement("canvas");
                probe.width = width;
                probe.height = height;
                const probeContext = probe.getContext("2d", {willReadFrequently: true});
                probeContext.drawImage(scene, 0, 0);
                const pixels = new Uint32Array(probeContext.getImageData(0, 0, width, height).data.buffer);
                let left = width, right = -1, top = height, bottom = -1;
                for (let y = 0; y < height; y++) {
                    const row = y * width;
                    for (let x = 0; x < width; x++) {
                        const pixel = pixels[row + x];
                        // Background: opaque white or fully transparent.
                        if (pixel !== 0xffffffff && (pixel >>> 24) !== 0) {
                            if (x < left) left = x;
                            if (x > right) right = x;
                            if (y < top) top = y;
                            if (y > bottom) bottom = y;
                        }
                    }
                }
                if (right >= left && bottom >= top) {
                    box = {x: left, y: top, w: right - left + 1, h: bottom - top + 1};
                    margin = Math.round(12 * scale);
                }
            }

            const colorbarElement = document.querySelector("#vtk-colorbar-container img");
            let colorbar = null;
            let colorbarWidth = 0;
            let colorbarHeight = 0;
            let gap = 0;
            if (colorbarElement && colorbarElement.src) {
                const colorbarRect = colorbarElement.getBoundingClientRect();
                if (colorbarRect.width > 0 && colorbarRect.height > 0) {
                    colorbar = await loadImage(colorbarElement.src);
                    colorbarWidth = Math.round(colorbarRect.width * scale);
                    colorbarHeight = Math.round(colorbarRect.height * scale);
                    gap = Math.round(12 * scale);
                }
            }

            const output = document.createElement("canvas");
            output.width = box.w + (colorbar ? gap + colorbarWidth : 0) + 2 * margin;
            output.height = Math.max(box.h, colorbarHeight) + 2 * margin;
            const context = output.getContext("2d");
            context.fillStyle = "#ffffff";
            context.fillRect(0, 0, output.width, output.height);
            context.drawImage(
                scene, box.x, box.y, box.w, box.h,
                margin, Math.round((output.height - box.h) / 2), box.w, box.h
            );
            if (colorbar) {
                context.drawImage(
                    colorbar,
                    margin + box.w + gap,
                    Math.round((output.height - colorbarHeight) / 2),
                    colorbarWidth,
                    colorbarHeight
                );
            }
            const blob = await new Promise((resolve) => output.toBlob(resolve, "image/png"));
            if (!blob) {
                return {key: "vis.png_failure"};
            }
            const link = document.createElement("a");
            link.href = URL.createObjectURL(blob);
            link.download = "mtvis3d_view.png";
            document.body.appendChild(link);
            link.click();
            link.remove();
            window.setTimeout(() => URL.revokeObjectURL(link.href), 10000);
            return {key: "vis.png_saved", params: {width: output.width, height: output.height}};
            })().catch(error => {
                console.error("VTK PNG export failed", error);
                return {key: "vis.png_failure"};
            });
        }
        """.replace("__SURFACE_ID__", f'"{MODEL_SURFACE_REPRESENTATION_ID}"'),
        Output("vtk-png-source", "data"),
        Input("vtk-png-export-button", "n_clicks"),
        State("vtk-png-export-scale", "value"),
        State("vtk-png-export-trim", "value"),
        prevent_initial_call=True,
    )

    rho_interval_indices = range(RHO_INTERVAL_COUNT)

    @app.callback(
        [
            Output("rho-intervals-store", "data"),
            *[Output(f"rho-interval-{index}-row", "style") for index in rho_interval_indices],
            *[Output(f"rho-interval-{index}-max", "error") for index in rho_interval_indices],
        ],
        [
            *[Input(f"rho-interval-{index}-enabled", "value") for index in rho_interval_indices],
            *[Input(f"rho-interval-{index}-min", "value") for index in rho_interval_indices],
            *[Input(f"rho-interval-{index}-max", "value") for index in rho_interval_indices],
            Input("ui-language", "value"),
        ],
        State("rho-intervals-store", "data"),
    )
    def update_resistivity_intervals(*row_values):
        *row_values, locale, current_intervals = row_values
        language_only = set(ctx.triggered_prop_ids) == {"ui-language.value"}
        enabled_values = row_values[:RHO_INTERVAL_COUNT]
        min_values = row_values[RHO_INTERVAL_COUNT : 2 * RHO_INTERVAL_COUNT]
        max_values = row_values[2 * RHO_INTERVAL_COUNT :]
        intervals, visible_rows, invalid = _resistivity_interval_rows(
            ["show" in (value or []) for value in enabled_values],
            min_values,
            max_values,
        )
        styles = ([no_update] * RHO_INTERVAL_COUNT if language_only else
                  [_rho_interval_row_style(index < visible_rows) for index in rho_interval_indices])
        # Edits in unticked rows must not re-render the scene (and refit the camera).
        store = no_update if language_only or intervals == current_intervals else intervals
        error = f"{translate('sections.to', locale)} ≤ {translate('sections.from', locale)}"
        errors = [error if bad else None for bad in invalid]
        return [store, *styles, *errors]

    @app.callback(
        [
            Output("vtk-viewer", "children"),
            Output("vtk-viewer", "triggerRender"),
            Output("vtk-viewer", "triggerResetCamera"),
            Output("vtk-camera-refit-request", "data"),
            Output("vtk-viewer", "cameraPosition"),
            Output("vtk-viewer", "cameraViewUp"),
            Output("vtk-colorbar-container", "children"),
            Output("vtk-status-source", "data"),
        ],
        [
            Input("loaded-data-version", "data"),
            Input("loaded-grid-size-version", "data"),
            Input("field-dropdown", "value"),
            Input("edges-checkbox", "value"),
            Input("edge-color", "value"),
            Input("lighting-enabled-checkbox", "value"),
            Input("lighting-ambient", "value"),
            Input("lighting-diffuse", "value"),
            Input("hide-air-cells-checkbox", "value"),
            Input("rho-intervals-store", "data"),
            Input("colormap-dropdown", "value"),
            Input("invert-colormap-checkbox", "value"),
            Input("vis-colorscale-stops", "data"),
            Input("clip-x-start", "value"),
            Input("clip-x-end", "value"),
            Input("clip-y-start", "value"),
            Input("clip-y-end", "value"),
            Input("clip-z-start", "value"),
            Input("clip-z-end", "value"),
            Input("use-profile-cut", "value"),
            Input("profile-direction", "value"),
            Input("invert-profile-cut", "value"),
            Input("cut-profile-stations", "value"),
            Input("profile-station-cut-tolerance", "value"),
            Input("show-stations", "value"),
            Input("station-marker-shape", "value"),
            Input("station-marker-size-percent", "value"),
            Input("station-marker-color", "value"),
            Input("vtk-axis-label-scale", "value"),
            Input("vtk-axis-number-scale", "value"),
            Input("vtk-axis-tick-length", "value"),
            Input("vtk-axis-label-offset", "value"),
            Input("vtk-axis-x-tick-step", "value"),
            Input("vtk-axis-y-tick-step", "value"),
            Input("vtk-axis-z-tick-step", "value"),
            Input("vtk-axes-mode", "value"),
            Input("vtk-native-axis-title-size", "value"),
            Input("vtk-native-axis-tick-size", "value"),
            Input("vtk-native-axis-grid", "value"),
            Input("vtk-facing-axis-title-size", "value"),
            Input("vtk-facing-axis-number-size", "value"),
            Input("vtk-facing-axis-tick-length", "value"),
            Input("vtk-facing-axis-gap", "value"),
            Input("vtk-facing-axis-x-step", "value"),
            Input("vtk-facing-axis-y-step", "value"),
            Input("vtk-facing-axis-z-step", "value"),
            Input("vtk-facing-axis-grid", "value"),
            Input("vtk-facing-axis-front-edges", "value"),
            Input("vtk-facing-view-corner", "value"),
            Input("vtk-axes-line-tone", "value"),
            Input("color-range-slider", "value"),
            Input("active-profile-store", "data"),
            Input("clip-to-core-trigger", "data"),
            *[Input(component_id, "value") for component_id in CLIP_KM_INPUT_IDS],
        ],
    )
    def update_visualization(
        _data_version,
        _grid_size_version,
        selected_field,
        show_edges,
        edge_color,
        lighting_enabled,
        lighting_ambient,
        lighting_diffuse,
        hide_air_cells,
        resistivity_intervals,
        colormap,
        invert_colormap,
        colormap_nodes,
        clip_x_start,
        clip_x_end,
        clip_y_start,
        clip_y_end,
        clip_z_start,
        clip_z_end,
        use_profile,
        profile_direction,
        invert_profile,
        cut_profile_stations,
        profile_station_cut_tolerance,
        show_stations,
        station_marker_shape,
        station_marker_size_percent,
        station_marker_color,
        axis_label_scale,
        axis_number_scale,
        axis_tick_length,
        axis_label_offset,
        axis_x_tick_step,
        axis_y_tick_step,
        axis_z_tick_step,
        axes_mode,
        native_axis_title_size,
        native_axis_tick_size,
        native_axis_grid,
        facing_axis_title_size,
        facing_axis_number_size,
        facing_axis_tick_length,
        facing_axis_gap,
        facing_axis_x_step,
        facing_axis_y_step,
        facing_axis_z_step,
        facing_axis_grid,
        facing_axis_front_edges,
        facing_view_corner,
        axes_line_tone,
        selected_color_range,
        active_profile,
        _clip_to_core_trigger,
        *clip_km_values,
    ):
        del _data_version, _grid_size_version, _clip_to_core_trigger
        if _is_palette_switch_only(getattr(ctx, "triggered_prop_ids", None)):
            raise dash.exceptions.PreventUpdate
        field_name = None
        data_type = "Point"

        if isinstance(selected_field, list):
            selected_field = selected_field[0] if selected_field else ""
        if selected_field and ":" in selected_field:
            data_type, field_name = selected_field.split(":", 1)

        show_edges_bool = "show" in (show_edges or [])
        lighting_enabled_bool = "enabled" in (lighting_enabled or [])
        show_axes_bool = normalize_axes_mode(axes_mode) != AXES_MODE_OFF
        hide_air_cells_bool = "hide" in (hide_air_cells or [])
        invert_colormap_bool = "show" in (invert_colormap or [])

        state = get_runtime_state()
        cache_dataset = state["cache_dataset"]
        model_data = state["model_data"]
        obs_data = state["obs_data"]
        station_dataset = _pick_profile_dataset(model_data, obs_data)
        profile_state = _coerce_active_profile(active_profile)
        # «Обрезка вдоль профиля» is a preference: the cut needs a drawn profile
        # (no automatic cut through all stations).
        manual_profile_points = None
        if len(profile_state["points"]) >= 2:
            manual_profile_points = np.asarray(
                [
                    [float(point["x"]), float(point["y"])]
                    for point in profile_state["points"]
                ],
                dtype=float,
            )

        clip_bounds = (
            _km_clip_bounds(clip_km_values)
            if cache_dataset is not None and cache_dataset.IsA("vtkUnstructuredGrid")
            else None
        )
        payload = create_vtk_visualization(
            cache_dataset,
            field_name=field_name,
            data_type=data_type,
            show_edges=show_edges_bool,
            edge_color=edge_color,
            lighting_enabled=lighting_enabled_bool,
            lighting_ambient=lighting_ambient,
            lighting_diffuse=lighting_diffuse,
            show_axes=show_axes_bool,
            hide_air_cells=hide_air_cells_bool,
            colormap=colormap,
            invert_colors=invert_colormap_bool,
            colormap_nodes=colormap_nodes,
            clip_x_start=clip_x_start or 0,
            clip_x_end=clip_x_end or 0,
            clip_y_start=clip_y_start or 0,
            clip_y_end=clip_y_end or 0,
            clip_z_start=clip_z_start or 0,
            clip_z_end=clip_z_end or 0,
            clip_bounds=clip_bounds,
            use_profile=("enabled" in use_profile) and manual_profile_points is not None,
            extend_direction=profile_direction,
            invert_cut=("invert" in invert_profile),
            cut_stations_by_profile="cut" in (cut_profile_stations or []),
            station_cut_tolerance_km=(
                profile_station_cut_tolerance
                if profile_station_cut_tolerance not in (None, "")
                else 0.5 * profile_state["corridor_width_km"]
            ),
            show_stations=("show" in show_stations),
            station_coords=(
                station_dataset.coordinates
                if station_dataset is not None and station_dataset.stations
                else None
            ),
            profile_points=manual_profile_points,
            color_range=selected_color_range,
            station_marker_shape=station_marker_shape if station_marker_shape is not None else "pyramid",
            station_marker_size_percent=(
                station_marker_size_percent
                if station_marker_size_percent is not None
                else DEFAULT_STATION_MARKER_SIZE_PERCENT
            ),
            station_marker_color=station_marker_color if station_marker_color is not None else "#4b5563",
            resistivity_intervals=resistivity_intervals,
            axis_label_scale=axis_label_scale,
            axis_number_scale=axis_number_scale,
            axis_tick_length=axis_tick_length,
            axis_label_offset=axis_label_offset,
            axis_x_tick_spacing=axis_x_tick_step,
            axis_y_tick_spacing=axis_y_tick_step,
            axis_z_tick_spacing=axis_z_tick_step,
            axes_mode=axes_mode,
            native_axes_style={
                "title_font_size": native_axis_title_size,
                "tick_font_size": native_axis_tick_size,
                "grid": "show" in (native_axis_grid or []),
            },
            facing_axes_style={
                "label_size_pct": facing_axis_title_size,
                "number_size_pct": facing_axis_number_size,
                "tick_length_pct": facing_axis_tick_length,
                "gap_pct": facing_axis_gap,
                "x_tick_step": facing_axis_x_step,
                "y_tick_step": facing_axis_y_step,
                "z_tick_step": facing_axis_z_step,
                "grid": "show" in (facing_axis_grid or []),
                "front_edges": "show" in (facing_axis_front_edges or []),
                "view_corner": facing_view_corner,
            },
            axes_line_tone=axes_line_tone,
        )
        triggered_prop_ids = set((getattr(ctx, "triggered_prop_ids", {}) or {}).keys())
        render_token = (
            no_update
            if _should_suppress_vtk_trigger_render(triggered_prop_ids)
            else time.time_ns()
        )
        camera_refit = _should_refit_vtk_camera(triggered_prop_ids)
        reset_token = render_token if camera_refit else no_update
        scene_bounds = payload.get("bounds")
        if camera_refit and scene_bounds is not None:
            # The corner switch belongs to the adaptive axes: their text faces it.
            camera_position, camera_view_up = compute_start_camera(
                tuple(scene_bounds),
                north_east_down=payload.get("north_east_down", False),
                view_corner=(
                    facing_view_corner
                    if normalize_axes_mode(axes_mode) == AXES_MODE_FACING
                    else DEFAULT_VIEW_CORNER
                ),
            )
        else:
            camera_position = no_update
            camera_view_up = no_update
        return (
            payload.get("scene_children", []),
            render_token,
            reset_token,
            reset_token,
            camera_position,
            camera_view_up,
            payload.get("colorbar_children", []),
            payload.get("status_children", []),
        )
