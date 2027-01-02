import logging
import re
import threading
import traceback
from typing import Any, NamedTuple

import numpy as np
import plotly.colors as plotly_colors
import plotly.graph_objects as go
import pyvista as pv
import vtk
from plotly.subplots import make_subplots
from vtk.util.numpy_support import vtk_to_numpy

from mtvis.misfit_history import DIMENSIONLESS_UNIT, IMPEDANCE_UNIT, component_label
from mtvis.i18n import ACTIVE_LOCALES, MessageText, join_messages, message, message_text, render_message, translate
from mtvis.mt_data_structures import (
    COMPONENT_DISPLAY_ORDER,
    Component,
    ComponentData,
    MTDataset,
    StationData,
    apparent_resistivity_from_component,
)
from mtvis.femtic_station_metadata import StationNames
from mtvis.profile_direction import COMPASS_POINTS_RU, profile_end_labels
from mtvis.profile_slice_geometry import (
    build_unstructured_canonical_profile_slice as _build_unstructured_canonical_profile_slice,
    clear_unstructured_canonical_profile_cache,
    clip_canonical_profile_slice_to_depth as _clip_unstructured_canonical_profile_slice_to_depth,
    get_unstructured_canonical_profile_slice as _get_unstructured_canonical_profile_slice,
    rasterize_canonical_profile_slice as _rasterize_canonical_profile_slice,
)
from mtvis.slice_i18n import bind_figure_text, localize_slice_figure
from mtvis.station_matching import (
    DEFAULT_XY_TOLERANCE_KM,
    StationMatchResult,
    match_station_pairs_by_xy,
)
from mtvis.vtk_render import (
    AIR_RESISTIVITY_MIN,
    _build_top_connected_air_mask_from_model,
    _format_resistivity_tick,
    _nice_resistivity_colorbar_ticks,
    get_unstructured_vertical_edges,
)

cache_dataset = None
model_data = None
obs_data = None
STATION_NAMES = StationNames()
LABELS = {}
JET_COLORMAP = None
RDBL_COLORMAP = None
logger = logging.getLogger(__name__)
ceil_to_one_significant_digit = lambda x: x
generate_controlled_minor_ticks = lambda periods: []
_PERIOD_LOG_TOL = 1.0e-3
_UNSTRUCTURED_HEATMAP_MAX_PIXELS = 100_000
_PROFILE_HEATMAP_RENDER_WIDTH_PX = 800
_PROFILE_HEATMAP_RENDER_HEIGHT_PX = 500
# User-set display raster of the FEMTIC section. Peak memory grows with the
# pixel count: about 450 MB at 2400x1500 (2x supersampling).
SLICE_RASTER_DEFAULT_SIZE = (_PROFILE_HEATMAP_RENDER_WIDTH_PX, _PROFILE_HEATMAP_RENDER_HEIGHT_PX)
SLICE_RASTER_MIN_SIZE = 100
SLICE_RASTER_MAX_SIZE = (2400, 1600)
# Section look: font size in px, family as a CSS font stack (rendered by the browser,
# so a missing font falls back to Arial).
SLICE_FONT_SIZE_DEFAULT = 18
SLICE_FONT_SIZE_RANGE = (8, 36)
SLICE_FONT_FAMILY_OPTIONS = (
    {"label": "Segoe UI", "value": "'Segoe UI', Arial, sans-serif"},
    {"label": "Arial", "value": "Arial, sans-serif"},
    {"label": "Helvetica", "value": "Helvetica, Arial, sans-serif"},
    {"label": "Open Sans", "value": "'Open Sans', Arial, sans-serif"},
    {"label": "Calibri", "value": "Calibri, Arial, sans-serif"},
    {"label": "Verdana", "value": "Verdana, Arial, sans-serif"},
    {"label": "Times New Roman", "value": "'Times New Roman', Arial, serif"},
    {"label": "Georgia", "value": "Georgia, Arial, serif"},
)
SLICE_FONT_FAMILY_DEFAULT = SLICE_FONT_FAMILY_OPTIONS[0]["value"]
# Colorbar and legend: "vertical" - right of the plot, "horizontal" - above it.
SLICE_LEGEND_LAYOUTS = ("vertical", "horizontal")
SLICE_LEGEND_LAYOUT_DEFAULT = "vertical"
SLICE_STATION_SIZE_DEFAULT = 11
SLICE_STATION_SIZE_RANGE = (4, 30)
# Colorbar length in % of the plot side it runs along (height or width).
SLICE_COLORBAR_LENGTH_DEFAULT = 60
SLICE_COLORBAR_LENGTH_RANGE = (10, 100)
# The bar length is set in pixels by assets/slice_figure_fit.js (the plot size is
# known only there), kept within 80-600 px. Pixels, not a fraction: Plotly 3.4.0
# draws the colorbar at the previous plot size, and a bar shorter than its pads
# and title throws and leaves the graph blank. This guess is for the first draw.
_SLICE_COLORBAR_FIRST_DRAW_SIDE_PX = 500
_SLICE_COLORBAR_LENGTH_PX_RANGE = (80, 600)
# Vertical exaggeration V:H; empty field = stretch the section over the panel.
SLICE_VERTICAL_EXAGGERATION_DEFAULT = 1.0
SLICE_VERTICAL_EXAGGERATION_RANGE = (0.1, 100.0)
# Fixed height of the section itself (plot area); empty field = fit into the panel.
# Same depth, V:H and height give the same km scale for profiles of any length.
# Minimum = the smallest section side kept by assets/slice_figure_fit.js.
SLICE_SECTION_HEIGHT_RANGE = (80, 4000)
_SLICE_TEXT_COLOR = "#1f2937"
_SLICE_COLORBAR_THICKNESS_PX = 14
# Gap between the section and the side legend ("vertical" layout).
_SLICE_SIDE_GAP_PX = 24
# Gap between the plot's top corners and the direction labels outside them.
_SLICE_END_LABEL_GAP_PX = 6
_USE_LEGACY_UNSTRUCTURED_PROFILE_FALLBACK = False
_unstructured_cache_lock = threading.RLock()
_unstructured_locator_cache = None
_unstructured_raster_cache = None
_canonical_display_raster_cache = None


def normalize_slice_raster_size(width: Any, height: Any) -> tuple[int, int]:
    """Display raster size from the UI fields: default for empty, clamped to limits."""
    size = []
    for value, default, maximum in zip(
        (width, height), SLICE_RASTER_DEFAULT_SIZE, SLICE_RASTER_MAX_SIZE
    ):
        try:
            number = float(value)
        except (TypeError, ValueError):
            number = float("nan")
        if not np.isfinite(number):
            number = default
        size.append(int(min(max(round(number), SLICE_RASTER_MIN_SIZE), maximum)))
    return size[0], size[1]


def _clamped_int(value: Any, default: int, value_range: tuple[int, int]) -> int:
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        number = default
    return min(max(number, value_range[0]), value_range[1])


def _optional_clamped_float(value: Any, value_range: tuple[float, float]) -> float | None:
    """None for an empty or invalid field, otherwise the value clamped to the range."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(number) or number <= 0.0:
        return None
    return min(max(number, value_range[0]), value_range[1])


def normalize_slice_style(
    font_size: Any = None,
    font_family: Any = None,
    legend_layout: Any = None,
    station_size: Any = None,
    colorbar_length: Any = None,
) -> dict[str, Any]:
    """Section look from the UI fields: defaults for empty values, sizes clamped."""
    return {
        "colorbar_length": _clamped_int(
            colorbar_length, SLICE_COLORBAR_LENGTH_DEFAULT, SLICE_COLORBAR_LENGTH_RANGE
        ),
        "font_size": _clamped_int(font_size, SLICE_FONT_SIZE_DEFAULT, SLICE_FONT_SIZE_RANGE),
        "font_family": font_family
        if isinstance(font_family, str) and font_family.strip()
        else SLICE_FONT_FAMILY_DEFAULT,
        "legend_layout": legend_layout
        if legend_layout in SLICE_LEGEND_LAYOUTS
        else SLICE_LEGEND_LAYOUT_DEFAULT,
        "station_size": _clamped_int(station_size, SLICE_STATION_SIZE_DEFAULT, SLICE_STATION_SIZE_RANGE),
    }


def _style_profile_heatmap_figure(
    fig: go.Figure,
    *,
    font_size: int = SLICE_FONT_SIZE_DEFAULT,
    font_family: str = SLICE_FONT_FAMILY_DEFAULT,
    legend_layout: str = SLICE_LEGEND_LAYOUT_DEFAULT,
    station_size: int = SLICE_STATION_SIZE_DEFAULT,
    colorbar_length: int = SLICE_COLORBAR_LENGTH_DEFAULT,
    end_labels: tuple[str, str] | None = None,
) -> go.Figure:
    """Shared look of the 2D section: fonts, colorbar ticks, colorbar/legend place.

    "horizontal" puts the colorbar and the legend in a header above the plot
    (pinned to the figure top in pixels), "vertical" right of the plot.
    assets/slice_figure_fit.js sizes the figure so that the plot area is the
    section itself and sets the colorbar length (``colorbar_length`` % of it).
    """
    tick_size = max(font_size - 2, 8)
    heatmap = fig.data[0]
    color_min, color_max = float(heatmap.zmin), float(heatmap.zmax)
    tick_values = _nice_resistivity_colorbar_ticks(10.0**color_min, 10.0**color_max)
    colorbar = {
        "title": {"text": LABELS.get("rho", "ρ, Ом·м"), "side": "top", "font": {"size": font_size}},
        "tickmode": "array",
        "tickvals": [float(np.log10(value)) for value in tick_values],
        "ticktext": [_format_resistivity_tick(value) for value in tick_values],
        "tickfont": {"size": tick_size},
        "ticks": "outside",
        "ticklen": 4,
        "thickness": _SLICE_COLORBAR_THICKNESS_PX,
        "outlinewidth": 0.75,
        "outlinecolor": "rgba(50,50,50,1)",
        "lenmode": "pixels",
        "len": min(
            max(
                round(colorbar_length / 100.0 * _SLICE_COLORBAR_FIRST_DRAW_SIDE_PX),
                _SLICE_COLORBAR_LENGTH_PX_RANGE[0],
            ),
            _SLICE_COLORBAR_LENGTH_PX_RANGE[1],
        ),
    }
    # Transparent: the legend box starts at the plot edge and, once the figure
    # is fitted to the section, its default white fill covered the last
    # station marker and the frame.
    legend = {"font_size": tick_size, "bgcolor": "rgba(0,0,0,0)"}
    if legend_layout == "horizontal":
        colorbar.update(
            orientation="h",
            x=0.0,
            xanchor="left",
            y=1.0,
            yref="container",
            yanchor="top",
            ypad=6,
        )
        legend.update(
            orientation="h", x=1.0, xanchor="right", y=1.0, yref="container", yanchor="top"
        )
        # Colorbar title + bar + tick labels, plus room for the station arrows.
        top_margin = int(round(2.6 * font_size + _SLICE_COLORBAR_THICKNESS_PX + 24))
    else:
        # Right of the plot, legend above the colorbar. Both start at the plot
        # edge and are shifted in pixels: the bar is centred under the legend
        # symbol (Plotly draws it 20 px right of the legend's left edge).
        colorbar.update(
            orientation="v",
            x=1.0,
            xanchor="left",
            xpad=_SLICE_SIDE_GAP_PX + 20 - _SLICE_COLORBAR_THICKNESS_PX // 2,
            y=0.5,
            yanchor="middle",
        )
        legend.update(
            orientation="v",
            x=1.0,
            xanchor="left",
            y=1.0,
            yanchor="top",
            indentation=_SLICE_SIDE_GAP_PX,
        )
        top_margin = 30
    heatmap.colorbar = colorbar
    right_margin = 20
    if end_labels:
        # "x/y domain" follow the plot area also when equal scale shrinks it.
        # The labels sit just outside the top corners, clear of the end stations.
        for text, x, anchor, shift in (
            (end_labels[0], 0.0, "right", -_SLICE_END_LABEL_GAP_PX),
            (end_labels[1], 1.0, "left", _SLICE_END_LABEL_GAP_PX),
        ):
            if text:
                fig.add_annotation(
                    text=f"<b>{text}</b>",
                    xref="x domain",
                    yref="y domain",
                    x=x,
                    y=1.0,
                    xanchor=anchor,
                    yanchor="bottom",
                    xshift=shift,
                    yshift=4,
                    showarrow=False,
                    font={"size": font_size},
                )
        top_margin += int(round(1.4 * font_size))
        # Annotations do not expand the margins; the left one has the y axis
        # labels' room, the right one needs its own when nothing else is there.
        right_margin = max(
            right_margin,
            int(round(0.8 * font_size * len(end_labels[1] or ""))) + _SLICE_END_LABEL_GAP_PX + 4,
        )
    axis_style = {
        "title_font_size": font_size,
        "tickfont_size": tick_size,
        "linecolor": "black",
        "ticks": "outside",
        "automargin": True,
    }
    fig.update_traces(
        selector={"type": "scatter", "name": "Пункты МТЗ"},
        marker={"size": station_size, "line": {"width": max(1.0, station_size / 8.0)}},
    )
    fig.update_layout(
        font={"family": font_family, "size": font_size, "color": _SLICE_TEXT_COLOR},
        xaxis=axis_style,
        yaxis=axis_style,
        legend=legend,
        hoverlabel={"font_family": font_family},
        margin={"l": 20, "r": right_margin, "t": top_margin, "b": 20, "autoexpand": True},
    )
    _add_profile_heatmap_frame(fig)
    return fig


def _add_section_frame(fig: go.Figure, xref: str, yref: str, bottom, left_top, right_top) -> None:
    """Section frame: bottom axis line and side lines up to the given tops.

    Full-height y axis lines would rise through the air and the station marker
    strip above the section and look like long ticks at the top corners.
    """
    axis_suffix = xref.split()[0][1:]
    fig.update_layout(
        {
            f"xaxis{axis_suffix}": {"showline": True, "mirror": False, "linecolor": "black"},
            f"yaxis{axis_suffix}": {"showline": False, "mirror": False},
        }
    )
    for x, top in ((0.0, left_top), (1.0, right_top)):
        fig.add_shape(
            type="line",
            xref=xref,
            yref=yref,
            x0=x,
            x1=x,
            y0=bottom,
            y1=top,
            line={"color": "black", "width": 1},
            layer="above",
        )


def _add_profile_heatmap_frame(fig: go.Figure) -> None:
    """Frame of the 2D section, its sides up to the ground at the section ends."""
    heatmap = fig.data[0]
    z = np.asarray(heatmap.z, dtype=float)
    x = np.asarray(heatmap.x, dtype=float)
    y = np.asarray(heatmap.y, dtype=float)
    y_range = fig.layout.yaxis.range
    if z.ndim != 2 or z.size == 0 or not y_range:
        return
    if x.size == z.shape[1] + 1:
        x = 0.5 * (x[:-1] + x[1:])
    x_range = fig.layout.xaxis.range or (float(x[0]), float(x[-1]))

    def ground(x_value: float) -> float:
        column = z[:, int(np.argmin(np.abs(x - x_value)))]
        finite_rows = np.flatnonzero(np.isfinite(column))
        return float(y[finite_rows[0]] if finite_rows.size else y[0])

    _add_section_frame(
        fig,
        "x domain",
        "y",
        float(max(y_range)),
        ground(float(min(x_range))),
        ground(float(max(x_range))),
    )


def _periods_match(left: float, right: float) -> bool:
    try:
        left_value = float(left)
        right_value = float(right)
    except (TypeError, ValueError):
        return False
    if (
        not np.isfinite(left_value)
        or not np.isfinite(right_value)
        or left_value <= 0.0
        or right_value <= 0.0
    ):
        return False
    return abs(np.log10(left_value) - np.log10(right_value)) <= _PERIOD_LOG_TOL


def _detect_core_run_from_widths(widths: np.ndarray, rtol: float = 0.02) -> tuple[int, int] | None:
    cell_widths = np.asarray(widths, dtype=float)
    if cell_widths.ndim != 1 or cell_widths.size == 0:
        return None
    positive_widths = cell_widths[np.isfinite(cell_widths) & (cell_widths > 0.0)]
    if positive_widths.size == 0:
        return None

    center = 0.5 * (cell_widths.size - 1)
    center_index = int(round(center))
    ref_start = max(center_index - 1, 0)
    ref_end = min(center_index + 2, cell_widths.size)
    center_window = cell_widths[ref_start:ref_end]
    center_positive_widths = center_window[np.isfinite(center_window) & (center_window > 0.0)]
    reference_width = (
        float(np.median(center_positive_widths))
        if center_positive_widths.size > 0
        else float(np.median(positive_widths))
    )
    atol = max(reference_width * rtol, 1e-9)
    core_mask = (
        np.isfinite(cell_widths)
        & (cell_widths > 0.0)
        & (cell_widths <= (reference_width * 1.35 + atol))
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
            runs.append((abs(midpoint - center), start, end))
            start = None
    if start is not None:
        end = cell_widths.size
        midpoint = 0.5 * (start + end - 1)
        runs.append((abs(midpoint - center), start, end))
    if not runs:
        return None
    runs.sort(key=lambda item: (item[0], -(item[2] - item[1])))
    _, core_start, core_end = runs[0]
    return int(core_start), int(core_end)


def _suggest_bottom_clip_for_target_depth(z_coords: np.ndarray, target_depth: float) -> int:
    coords = np.asarray(z_coords, dtype=float)
    if coords.ndim != 1 or coords.size < 2 or not np.isfinite(target_depth) or target_depth <= 0.0:
        return 0
    z_widths = np.abs(np.diff(coords))
    if not np.any(np.isfinite(z_widths) & (z_widths > 0.0)):
        return 0
    cumulative_depths = np.cumsum(z_widths)
    total_depth = float(cumulative_depths[-1])
    if target_depth >= total_depth:
        return 0
    keep_cells = int(np.argmin(np.abs(cumulative_depths - target_depth))) + 1
    return max(int(z_widths.size - keep_cells), 0)


def _profile_depth_axis_from_z_coords(z_coords: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    coords = np.asarray(z_coords, dtype=float)
    if coords.ndim != 1 or coords.size < 2 or not np.all(np.isfinite(coords)):
        return coords.copy(), np.arange(max(coords.size - 1, 0), dtype=int)

    surface_index = int(np.argmin(np.abs(coords)))
    if surface_index == 0:
        ordered_edges = coords
        z_cell_indices = np.arange(coords.size - 1, dtype=int)
    elif surface_index == coords.size - 1:
        ordered_edges = coords[::-1]
        z_cell_indices = np.arange(coords.size - 2, -1, -1, dtype=int)
    else:
        ordered_edges = coords[surface_index:]
        z_cell_indices = np.arange(surface_index, coords.size - 1, dtype=int)

    depth_edges = np.concatenate(([0.0], np.cumsum(np.abs(np.diff(ordered_edges)))))
    return depth_edges, z_cell_indices


def _default_core_max_depth(x_coords: np.ndarray, y_coords: np.ndarray, z_coords: np.ndarray) -> float | None:
    x_core = _detect_core_run_from_widths(np.diff(x_coords))
    y_core = _detect_core_run_from_widths(np.diff(y_coords))
    if x_core is None or y_core is None or z_coords.size < 2:
        return None
    x_start, x_end = x_core
    y_start, y_end = y_core
    x_widths = np.diff(x_coords)
    y_widths = np.diff(y_coords)
    clip_x_start = max(int(x_start) - 1, 0)
    clip_x_end = max(int(x_widths.size - x_end) - 1, 0)
    clip_y_start = max(int(y_start) - 1, 0)
    clip_y_end = max(int(y_widths.size - y_end) - 1, 0)
    kept_x_span = abs(float(x_coords[x_coords.size - 1 - clip_x_end] - x_coords[clip_x_start]))
    kept_y_span = abs(float(y_coords[y_coords.size - 1 - clip_y_end] - y_coords[clip_y_start]))
    target_depth = 0.5 * (kept_x_span + kept_y_span)
    surface_index = 0
    if np.any(z_coords >= -1e-6):
        surface_index = int(np.argmax(z_coords >= -1e-6))
    z_subset = z_coords[surface_index:]
    bottom_clip = _suggest_bottom_clip_for_target_depth(z_subset, target_depth)
    kept_cell_count = max((z_subset.size - 1) - bottom_clip, 1)
    depth_index = min(surface_index + kept_cell_count, z_coords.size - 1)
    return float(z_coords[depth_index])


def estimate_profile_heatmap_max_depth() -> float | None:
    """Return the profile heatmap max-depth default from the loaded grid core."""
    if cache_dataset is None:
        return None
    if cache_dataset.IsA("vtkUnstructuredGrid"):
        if _is_homogeneous_tetrahedral_grid(cache_dataset):
            station_dataset = (
                obs_data if obs_data is not None and obs_data.stations else model_data
            )
            if station_dataset is None or not station_dataset.stations:
                return None
            station_coords = np.asarray(station_dataset.coordinates, dtype=float)
            target_depth = 0.5 * (
                float(np.ptp(station_coords[:, 0]))
                + float(np.ptp(station_coords[:, 1]))
            )
            available_depth = max(float(cache_dataset.GetBounds()[5]), 0.0)
            if target_depth <= 0.0:
                return available_depth or None
            return min(target_depth, available_depth) if available_depth else target_depth
        vertical_edges = get_unstructured_vertical_edges(cache_dataset)
        depth_edges, _ = _profile_depth_axis_from_z_coords(vertical_edges)
        station_dataset = (
            obs_data if obs_data is not None and obs_data.stations else model_data
        )
        if depth_edges.size < 2 or station_dataset is None or not station_dataset.stations:
            return None
        station_coords = np.asarray(station_dataset.coordinates, dtype=float)
        target_depth = 0.5 * (
            float(np.ptp(station_coords[:, 0]))
            + float(np.ptp(station_coords[:, 1]))
        )
        depth_index = int(np.searchsorted(depth_edges, target_depth, side="left"))
        depth_index = max(1, min(depth_index, depth_edges.size - 1))
        return float(depth_edges[depth_index])
    if not cache_dataset.IsA("vtkRectilinearGrid"):
        return None
    dims = cache_dataset.GetDimensions()
    if len(dims) < 3 or dims[0] < 2 or dims[1] < 2 or dims[2] < 2:
        return None
    x_coords = np.array(
        [cache_dataset.GetXCoordinates().GetValue(i) for i in range(dims[0])],
        dtype=float,
    )
    y_coords = np.array(
        [cache_dataset.GetYCoordinates().GetValue(i) for i in range(dims[1])],
        dtype=float,
    )
    z_coords = np.array(
        [cache_dataset.GetZCoordinates().GetValue(i) for i in range(dims[2])],
        dtype=float,
    )
    z_coords, _ = _profile_depth_axis_from_z_coords(z_coords)
    return _default_core_max_depth(x_coords, y_coords, z_coords)


def _profile_order_indices(coords_2d: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    coords = np.asarray(coords_2d, dtype=float)
    if coords.ndim != 2 or coords.shape[0] == 0:
        return np.array([], dtype=int), np.array([1.0, 0.0], dtype=float)
    if coords.shape[0] == 1:
        return np.array([0], dtype=int), np.array([1.0, 0.0], dtype=float)

    centered = coords - np.nanmean(coords, axis=0)
    try:
        _, _, vh = np.linalg.svd(centered, full_matrices=False)
        axis = np.asarray(vh[0], dtype=float)
    except np.linalg.LinAlgError:
        axis = np.array([1.0, 0.0], dtype=float)

    if not np.all(np.isfinite(axis)) or np.linalg.norm(axis) == 0.0:
        axis = np.array([1.0, 0.0], dtype=float)
    else:
        axis = axis / np.linalg.norm(axis)

    # Keep a stable geographic orientation for labels and sorting direction.
    if abs(axis[1]) >= abs(axis[0]):
        if axis[1] < 0:
            axis = -axis
    else:
        if axis[0] < 0:
            axis = -axis

    projections = centered @ axis
    order = np.argsort(projections, kind="stable")
    return order.astype(int), axis


def _cumulative_profile_distances(coords_2d: np.ndarray) -> np.ndarray:
    coords = np.asarray(coords_2d, dtype=float)
    if coords.ndim != 2 or coords.shape[0] == 0:
        return np.array([], dtype=float)
    if coords.shape[0] == 1:
        return np.array([0.0], dtype=float)
    deltas = coords[1:] - coords[:-1]
    segment_lengths = np.linalg.norm(deltas, axis=1)
    return np.insert(np.cumsum(segment_lengths), 0, 0.0).astype(float)


def _compass_points() -> tuple[str, ...]:
    points = tuple(point.strip() for point in str(LABELS.get("compass_points", "")).split(","))
    return points if len(points) == 8 else COMPASS_POINTS_RU


def _section_end_labels(
    path: np.ndarray,
    is_manual_profile: bool,
    show: Any,
    left: Any,
    right: Any,
) -> tuple[str, str] | None:
    """Direction labels for the section ends; ``path`` is in chainage order."""
    return profile_end_labels(
        path,
        show=bool(show),
        left_override=left if isinstance(left, str) else None,
        right_override=right if isinstance(right, str) else None,
        compass_points=_compass_points(),
        is_path=is_manual_profile,
    )


def _heatmap_profile_end_labels(active_profile, show, left, right) -> tuple[str, str] | None:
    if not show:
        return None
    profile_points, _ = _normalize_active_profile(active_profile)
    if profile_points.shape[0] >= 2:
        return _section_end_labels(profile_points, True, show, left, right)
    # Automatic profile: the same station set and order as the section.
    station_dataset = (
        obs_data if obs_data is not None and len(obs_data.stations) > 0 else model_data
    )
    if station_dataset is None or not station_dataset.stations:
        return None
    _, ordered_coords, _, _ = _ordered_profile_stations(station_dataset)
    return _section_end_labels(ordered_coords, False, show, left, right)


def _ordered_profile_stations(dataset: MTDataset) -> tuple[list, np.ndarray, np.ndarray, np.ndarray]:
    coords = np.asarray(dataset.coordinates, dtype=float)
    coords_2d = coords[:, :2] if coords.ndim == 2 and coords.shape[1] >= 2 else np.empty((0, 2))
    order, axis = _profile_order_indices(coords_2d)
    ordered_stations = [dataset.stations[i] for i in order]
    ordered_coords = coords_2d[order] if order.size else np.empty((0, 2))
    ordered_distances = _cumulative_profile_distances(ordered_coords)
    return ordered_stations, ordered_coords, ordered_distances, axis


def _aligned_profile_station_lists(
    model_dataset: MTDataset,
    obs_dataset: MTDataset | None = None,
) -> tuple[list, list | None, np.ndarray, np.ndarray, StationMatchResult | None]:
    if obs_dataset is None:
        ordered_model_stations, ordered_coords, _, axis = _ordered_profile_stations(
            model_dataset
        )
        return ordered_model_stations, None, ordered_coords, axis, None

    ordered_obs_stations, ordered_coords, _, axis = _ordered_profile_stations(
        obs_dataset
    )
    match_result = match_station_pairs_by_xy(
        model_dataset.stations,
        ordered_obs_stations,
        xy_tolerance_km=DEFAULT_XY_TOLERANCE_KM,
    )
    model_by_obs_id = {id(pair.obs_station): pair.model_station for pair in match_result.pairs}
    model_common = [model_by_obs_id.get(id(station)) for station in ordered_obs_stations]

    return (
        model_common,
        ordered_obs_stations,
        ordered_coords,
        axis,
        match_result,
    )


def _profile_distance_edges(distance_centers: np.ndarray, fallback_step: float) -> np.ndarray:
    centers = np.asarray(distance_centers, dtype=float)
    if centers.size == 0:
        return np.array([], dtype=float)
    if centers.size == 1:
        half_step = max(float(fallback_step) * 0.5, 1e-6)
        return np.array([max(0.0, centers[0] - half_step), centers[0] + half_step], dtype=float)

    edges = np.empty(centers.size + 1, dtype=float)
    edges[1:-1] = 0.5 * (centers[:-1] + centers[1:])
    first_half = max(edges[1] - centers[0], float(fallback_step) * 0.5, 1e-6)
    last_half = max(centers[-1] - edges[-2], float(fallback_step) * 0.5, 1e-6)
    edges[0] = max(0.0, centers[0] - first_half)
    edges[-1] = centers[-1] + last_half
    return edges


def _profile_axis_range(distance_values: np.ndarray, fallback_step: float = 1.0) -> list[float]:
    values = np.asarray(distance_values, dtype=float)
    if values.size == 0:
        half_step = max(float(fallback_step) * 0.5, 1e-6)
        return [0.0, half_step * 2.0]
    if values.size == 1:
        half_step = max(float(fallback_step) * 0.5, 1e-6)
        return [max(0.0, float(values[0]) - half_step), float(values[0]) + half_step]

    left_half = max(
        (float(values[1]) - float(values[0])) * 0.5,
        float(fallback_step) * 0.5,
        1e-6,
    )
    right_half = max(
        (float(values[-1]) - float(values[-2])) * 0.5,
        float(fallback_step) * 0.5,
        1e-6,
    )
    return [
        max(0.0, float(values[0]) - left_half),
        float(values[-1]) + right_half,
    ]


def _period_axis_lower_bound(periods: np.ndarray) -> float:
    values = np.asarray(periods, dtype=float)
    values = np.sort(values[np.isfinite(values) & (values > 0.0)])
    if values.size == 0:
        return 1.0
    if values.size == 1:
        return float(values[0] / 10.0)

    linear_lower = float(values[0] - (values[1] - values[0]))
    if linear_lower > 0.0:
        return linear_lower

    ratio = float(values[1] / values[0]) if values[1] > values[0] else 10.0
    return float(values[0] / max(np.sqrt(ratio), 1.1))


def _period_decade_ticks(
    low: float, high: float, max_ticks: int = 5
) -> tuple[list[float], list[str]]:
    """Whole-decade period ticks in [low, high] as 10^k labels, at most max_ticks."""
    try:
        low_exp = int(np.ceil(np.log10(float(low)) - 1e-9))
        high_exp = int(np.floor(np.log10(float(high)) + 1e-9))
    except (TypeError, ValueError, OverflowError):
        return [], []
    if high_exp < low_exp:
        return [], []
    step = max(1, int(np.ceil((high_exp - low_exp + 1) / max_ticks)))
    exponents = range(low_exp, high_exp + 1, step)
    text = [f"10<sup>{k}</sup>".replace("-", "−") for k in exponents]
    return [10.0**k for k in exponents], text


def _station_marker_period(periods: np.ndarray) -> float:
    values = np.asarray(periods, dtype=float)
    values = np.sort(values[np.isfinite(values) & (values > 0.0)])
    if values.size == 0:
        return 1.0
    if values.size == 1:
        return float(values[0])

    marker_period = float(values[0] - (values[1] - values[0]) / 2.0)
    if marker_period <= 0.0:
        marker_period = _period_axis_lower_bound(values)
    return float(ceil_to_one_significant_digit(marker_period))


def _normalize_active_profile(
    active_profile: Any,
) -> tuple[np.ndarray, float | None]:
    if not isinstance(active_profile, dict):
        return np.empty((0, 2), dtype=float), None

    normalized_points: list[list[float]] = []
    for raw_point in active_profile.get("points") or []:
        if isinstance(raw_point, dict):
            raw_x = raw_point.get("x")
            raw_y = raw_point.get("y")
        elif isinstance(raw_point, (list, tuple)) and len(raw_point) >= 2:
            raw_x, raw_y = raw_point[0], raw_point[1]
        else:
            continue

        try:
            point = [float(raw_x), float(raw_y)]
        except (TypeError, ValueError):
            continue
        if not np.all(np.isfinite(point)):
            continue
        if normalized_points and np.allclose(
            point,
            normalized_points[-1],
            rtol=0.0,
            atol=1e-9,
        ):
            continue
        normalized_points.append(point)

    try:
        corridor_width = float(active_profile.get("corridor_width_km"))
    except (TypeError, ValueError):
        corridor_width = None
    if corridor_width is not None and (not np.isfinite(corridor_width) or corridor_width < 0.0):
        corridor_width = None

    return np.asarray(normalized_points, dtype=float), corridor_width


def _profile_axis_from_points(profile_points_2d: np.ndarray) -> np.ndarray:
    points = np.asarray(profile_points_2d, dtype=float)
    if points.ndim != 2 or points.shape[0] < 2:
        return np.array([1.0, 0.0], dtype=float)

    axis = points[-1] - points[0]
    if not np.all(np.isfinite(axis)) or np.linalg.norm(axis) == 0.0:
        for start_point, end_point in zip(points[:-1], points[1:]):
            axis = end_point - start_point
            if np.all(np.isfinite(axis)) and np.linalg.norm(axis) > 0.0:
                break
        else:
            axis = np.array([1.0, 0.0], dtype=float)

    if not np.all(np.isfinite(axis)) or np.linalg.norm(axis) == 0.0:
        axis = np.array([1.0, 0.0], dtype=float)
    else:
        axis = axis / np.linalg.norm(axis)

    if abs(axis[1]) >= abs(axis[0]):
        if axis[1] < 0:
            axis = -axis
    else:
        if axis[0] < 0:
            axis = -axis

    return axis.astype(float)


def _local_perpendicular_directions(
    polyline_points_2d: np.ndarray,
    fallback_axis: np.ndarray,
) -> np.ndarray:
    points = np.asarray(polyline_points_2d, dtype=float)
    if points.ndim != 2 or points.shape[0] == 0:
        return np.empty((0, 2), dtype=float)

    fallback = np.asarray(fallback_axis, dtype=float)
    if fallback.size < 2 or not np.all(np.isfinite(fallback)) or np.linalg.norm(fallback) == 0.0:
        fallback = np.array([1.0, 0.0], dtype=float)
    else:
        fallback = fallback / np.linalg.norm(fallback)

    segment_directions = []
    for start, end in zip(points[:-1], points[1:]):
        segment = end - start
        length = float(np.linalg.norm(segment))
        segment_directions.append(segment / length if length > 0.0 else None)

    normals = np.empty((points.shape[0], 2), dtype=float)
    for index in range(points.shape[0]):
        if points.shape[0] == 1:
            tangent = fallback
        elif index == 0:
            tangent = segment_directions[0]
        elif index == points.shape[0] - 1:
            tangent = segment_directions[-1]
        else:
            incoming = segment_directions[index - 1]
            outgoing = segment_directions[index]
            if incoming is None:
                tangent = outgoing
            elif outgoing is None:
                tangent = incoming
            else:
                bisector = incoming + outgoing
                tangent = incoming if np.linalg.norm(bisector) <= 1e-10 else bisector

        if tangent is None or not np.all(np.isfinite(tangent)) or np.linalg.norm(tangent) == 0.0:
            tangent = fallback
        else:
            tangent = tangent / np.linalg.norm(tangent)

        normals[index] = np.array([-tangent[1], tangent[0]], dtype=float)

    return normals


def _finalize_profile_log10(
    *,
    central: float | None = None,
    left: float | None = None,
    right: float | None = None,
) -> float:
    if central is not None:
        return float(np.log10(central))
    if left is not None and right is not None:
        return 0.5 * (float(np.log10(left)) + float(np.log10(right)))
    value = left if left is not None else right
    return float(np.log10(value)) if value is not None else np.nan


def _select_profile_cell_values(
    geometry: dict[str, Any],
    resistivity: np.ndarray,
    valid: np.ndarray,
    air: np.ndarray,
    *,
    hide_air_cells: bool = True,
) -> dict[str, Any]:
    central_candidates = sorted(
        geometry["central"],
        key=lambda item: (
            abs(float(item["projection"])),
            float(item["center_distance"]),
            int(item["cell_id"]),
        ),
    )
    for candidate in central_candidates:
        cell_id = int(candidate["cell_id"])
        if valid[cell_id] or (air[cell_id] and not hide_air_cells):
            rho = float(resistivity[cell_id])
            return {
                "central": cell_id,
                "left": None,
                "right": None,
                "log10_rho": _finalize_profile_log10(central=rho),
            }

    central_tolerance = float(geometry.get("central_tolerance", 0.0))

    def select_side(name: str, sign: int) -> int | None:
        seen: set[int] = set()
        for candidate in geometry[name]:
            cell_id = int(candidate["cell_id"])
            if cell_id in seen:
                continue
            seen.add(cell_id)
            if air[cell_id] and hide_air_cells:
                return None
            if not valid[cell_id] and not (air[cell_id] and not hide_air_cells):
                continue
            projection = float(candidate["projection"])
            if sign * projection > central_tolerance:
                return cell_id
        return None

    left_id = select_side("left", -1)
    right_id = select_side("right", 1)
    left_value = None if left_id is None else float(resistivity[left_id])
    right_value = None if right_id is None else float(resistivity[right_id])
    return {
        "central": None,
        "left": left_id,
        "right": right_id,
        "log10_rho": _finalize_profile_log10(left=left_value, right=right_value),
    }


def _coordinate_tolerances(
    coordinate_values: np.ndarray,
    coordinate_dtype: np.dtype | type,
) -> dict[str, float]:
    coordinates = np.asarray(coordinate_values, dtype=float)
    scale = max(
        float(np.ptp(coordinates)) if coordinates.size else 0.0,
        float(np.max(np.abs(coordinates))) if coordinates.size else 0.0,
        1.0,
    )
    dtype = np.dtype(coordinate_dtype)
    if not np.issubdtype(dtype, np.floating):
        dtype = np.dtype(np.float64)
    ulp = abs(float(np.spacing(np.asarray(scale, dtype=dtype))))
    return {
        # Numerical tie-breaks only; none of these values represents a sampling width.
        "boundary": max(2.0 * ulp, 1e-12 * scale),
        "central": max(ulp, 5e-13 * scale),
        "perturbation": max(ulp, 2.5e-13 * scale),
    }


def _deduplicate_events(values: list[float], tolerance: float) -> np.ndarray:
    if not values:
        return np.empty(0, dtype=float)
    ordered = np.sort(np.asarray(values, dtype=float))
    unique = [float(ordered[0])]
    for value in ordered[1:]:
        value = float(value)
        if value - unique[-1] > tolerance:
            unique.append(value)
        else:
            unique[-1] = 0.5 * (unique[-1] + value)
    return np.asarray(unique, dtype=float)


def _rectilinear_profile_columns(
    profile_points: np.ndarray,
    x_coords: np.ndarray,
    y_coords: np.ndarray,
) -> list[dict[str, Any]]:
    profile = np.asarray(profile_points, dtype=float)
    tolerances = _coordinate_tolerances(
        np.concatenate((np.asarray(x_coords), np.asarray(y_coords))),
        np.result_type(np.asarray(x_coords).dtype, np.asarray(y_coords).dtype),
    )
    columns: list[dict[str, Any]] = []
    chainage = 0.0
    for start, end in zip(profile[:-1], profile[1:]):
        segment = end - start
        length = float(np.linalg.norm(segment))
        if length <= tolerances["boundary"]:
            continue
        tangent = segment / length
        normal = np.array([-tangent[1], tangent[0]], dtype=float)
        event_tolerance = tolerances["boundary"] / length
        events = [0.0, 1.0]
        if abs(float(segment[0])) > tolerances["boundary"]:
            events.extend(((np.asarray(x_coords) - start[0]) / segment[0]).tolist())
        if abs(float(segment[1])) > tolerances["boundary"]:
            events.extend(((np.asarray(y_coords) - start[1]) / segment[1]).tolist())
        events = _deduplicate_events(
            [value for value in events if -event_tolerance <= value <= 1.0 + event_tolerance],
            event_tolerance,
        )
        for event_start, event_end in zip(events[:-1], events[1:]):
            width = float(event_end - event_start) * length
            if width <= tolerances["boundary"]:
                continue
            midpoint = 0.5 * (float(event_start) + float(event_end))
            point = start + midpoint * segment
            x_index = int(np.searchsorted(x_coords, point[0], side="right") - 1)
            y_index = int(np.searchsorted(y_coords, point[1], side="right") - 1)
            if not (0 <= x_index < len(x_coords) - 1 and 0 <= y_index < len(y_coords) - 1):
                continue
            columns.append(
                {
                    "x_idx": x_index,
                    "y_idx": y_index,
                    "point": point,
                    "normal": normal,
                    "distance_start": chainage + float(event_start) * length,
                    "distance_end": chainage + float(event_end) * length,
                    "distance_center": chainage + midpoint * length,
                    "segment_start": start,
                    "segment_chainage": chainage,
                    "segment_length": length,
                    "segment_tangent": tangent,
                }
            )
        chainage += length
    return columns


def _trim_rectilinear_profile_columns(
    columns: list[dict[str, Any]],
    station_distances: np.ndarray,
    sample_distance: float,
    is_manual_profile: bool,
) -> tuple[list[dict[str, Any]], float]:
    if not columns or not is_manual_profile:
        return columns, 0.0
    finite = np.asarray(station_distances, dtype=float)
    finite = finite[np.isfinite(finite)]
    if finite.size == 0:
        return columns, 0.0
    profile_start = float(columns[0]["distance_start"])
    profile_end = float(columns[-1]["distance_end"])
    padding = max(float(sample_distance) * 0.5, 1e-6)
    trim_start = max(profile_start, float(np.min(finite)) - padding)
    trim_end = min(profile_end, float(np.max(finite)) + padding)
    if trim_end <= trim_start:
        return columns, 0.0

    trimmed = []
    for source in columns:
        start = max(float(source["distance_start"]), trim_start)
        end = min(float(source["distance_end"]), trim_end)
        if end <= start:
            continue
        item = dict(source)
        center = 0.5 * (start + end)
        item["distance_start"] = start - trim_start
        item["distance_end"] = end - trim_start
        item["distance_center"] = center - trim_start
        item["point"] = source["segment_start"] + (
            center - float(source["segment_chainage"])
        ) * source["segment_tangent"]
        trimmed.append(item)
    return trimmed, trim_start


def _rectilinear_ray_geometry(
    point: np.ndarray,
    normal: np.ndarray,
    x_coords: np.ndarray,
    y_coords: np.ndarray,
) -> dict[str, Any]:
    point = np.asarray(point, dtype=float)
    normal = np.asarray(normal, dtype=float)
    normal /= np.linalg.norm(normal)
    tolerances = _coordinate_tolerances(
        np.concatenate((np.asarray(x_coords), np.asarray(y_coords))),
        np.result_type(np.asarray(x_coords).dtype, np.asarray(y_coords).dtype),
    )
    tangent = np.array([normal[1], -normal[0]], dtype=float)
    line_origin = point + tolerances["perturbation"] * tangent
    events = [0.0]
    if abs(float(normal[0])) > tolerances["boundary"]:
        events.extend(((np.asarray(x_coords) - line_origin[0]) / normal[0]).tolist())
    if abs(float(normal[1])) > tolerances["boundary"]:
        events.extend(((np.asarray(y_coords) - line_origin[1]) / normal[1]).tolist())
    events = _deduplicate_events(
        [value for value in events if np.isfinite(value)],
        tolerances["boundary"],
    )
    x_centers = 0.5 * (np.asarray(x_coords[:-1]) + np.asarray(x_coords[1:]))
    y_centers = 0.5 * (np.asarray(y_coords[:-1]) + np.asarray(y_coords[1:]))
    x_count = x_centers.size
    intervals = []
    for start, end in zip(events[:-1], events[1:]):
        if end - start <= tolerances["boundary"]:
            continue
        midpoint = line_origin + 0.5 * (float(start) + float(end)) * normal
        x_index = int(np.searchsorted(x_coords, midpoint[0], side="right") - 1)
        y_index = int(np.searchsorted(y_coords, midpoint[1], side="right") - 1)
        if not (0 <= x_index < x_count and 0 <= y_index < y_centers.size):
            continue
        center = np.array([x_centers[x_index], y_centers[y_index]], dtype=float)
        intervals.append(
            {
                "start": float(start),
                "end": float(end),
                "cell_id": y_index * x_count + x_index,
                "projection": float(np.dot(center - point, normal)),
                "center_distance": float(np.linalg.norm(center - point)),
            }
        )

    central = []
    seen_central: set[int] = set()
    for interval in intervals:
        if (
            float(interval["start"]) <= tolerances["central"]
            and float(interval["end"]) >= -tolerances["central"]
            and abs(float(interval["projection"])) <= tolerances["central"]
        ):
            cell_id = int(interval["cell_id"])
            if cell_id not in seen_central:
                central.append(interval)
                seen_central.add(cell_id)
    left = [
        interval
        for interval in reversed(intervals)
        if float(interval["start"]) < -tolerances["central"]
    ]
    right = [
        interval
        for interval in intervals
        if float(interval["end"]) > tolerances["central"]
    ]
    return {
        "central": central,
        "left": left,
        "right": right,
        "central_tolerance": tolerances["central"],
    }


def _trim_manual_profile_samples_to_station_span(
    profile_line_points: np.ndarray,
    profile_distances: np.ndarray,
    station_distances: np.ndarray,
    sample_distance: float,
    is_manual_profile: bool,
) -> tuple[np.ndarray, np.ndarray]:
    if not is_manual_profile or station_distances.size == 0 or profile_distances.size <= 1:
        return profile_line_points, profile_distances

    finite_station_distances = station_distances[np.isfinite(station_distances)]
    if finite_station_distances.size == 0:
        return profile_line_points, profile_distances

    station_min = float(np.min(finite_station_distances))
    station_max = float(np.max(finite_station_distances))
    profile_span = max(float(profile_distances[-1] - profile_distances[0]), 0.0)
    trim_padding = max(float(sample_distance) * 0.5, 1e-6)
    if finite_station_distances.size == 1:
        trim_padding = max(trim_padding, profile_span * 0.02)

    trim_start = max(float(profile_distances[0]), station_min - trim_padding)
    trim_end = min(float(profile_distances[-1]), station_max + trim_padding)
    if trim_end <= trim_start:
        return profile_line_points, profile_distances

    profile_mask = (profile_distances >= trim_start) & (profile_distances <= trim_end)
    if np.count_nonzero(profile_mask) >= 2:
        return profile_line_points[profile_mask], profile_distances[profile_mask]

    start_idx = int(np.argmin(np.abs(profile_distances - trim_start)))
    end_idx = int(np.argmin(np.abs(profile_distances - trim_end)))
    if end_idx < start_idx:
        start_idx, end_idx = end_idx, start_idx
    end_idx = min(end_idx + 1, profile_distances.size - 1)
    if end_idx > start_idx:
        return profile_line_points[start_idx : end_idx + 1], profile_distances[start_idx : end_idx + 1]
    return profile_line_points, profile_distances


def _plotly_heatmap_edges_from_centers(centers: np.ndarray, fallback_step: float) -> np.ndarray:
    values = np.asarray(centers, dtype=float)
    if values.ndim != 1 or values.size == 0:
        return np.array([0.0, float(fallback_step)], dtype=float)
    if values.size == 1:
        half_step = max(float(fallback_step) * 0.5, 1e-6)
        return np.array([float(values[0]) - half_step, float(values[0]) + half_step], dtype=float)

    edges = np.empty(values.size + 1, dtype=float)
    edges[1:-1] = 0.5 * (values[:-1] + values[1:])
    first_gap = max(float(values[1] - values[0]), 1e-6)
    last_gap = max(float(values[-1] - values[-2]), 1e-6)
    edges[0] = float(values[0]) - 0.5 * first_gap
    edges[-1] = float(values[-1]) + 0.5 * last_gap
    return edges


def _station_surface_depths_from_heatmap(
    heatmap_data: np.ndarray,
    x_cell_centers: np.ndarray,
    y_cell_edges: np.ndarray,
    station_distances: np.ndarray,
) -> np.ndarray:
    station_x = np.asarray(station_distances, dtype=float)
    y_edges = np.asarray(y_cell_edges, dtype=float)
    fallback_depth = float(y_edges[0]) if y_edges.size else 0.0
    station_depths = np.full(station_x.shape, fallback_depth, dtype=float)

    values = np.asarray(heatmap_data, dtype=float)
    x_centers = np.asarray(x_cell_centers, dtype=float)
    if (
        values.ndim != 2
        or values.shape[1] != x_centers.size
        or y_edges.size != values.shape[0] + 1
    ):
        return station_depths

    earth_mask = np.isfinite(values) & (
        values < np.log10(AIR_RESISTIVITY_MIN)
    )
    earth_columns = np.flatnonzero(np.any(earth_mask, axis=0))
    if earth_columns.size == 0:
        return station_depths

    surface_rows = np.argmax(earth_mask[:, earth_columns], axis=0)
    for station_index, station_x_value in enumerate(station_x):
        if not np.isfinite(station_x_value):
            continue
        nearest_index = int(
            np.argmin(np.abs(x_centers[earth_columns] - station_x_value))
        )
        station_depths[station_index] = y_edges[surface_rows[nearest_index]]
    return station_depths


def _profile_heatmap_x_axis_range(
    heatmap_data: np.ndarray,
    x_cell_edges: np.ndarray,
    station_distances: np.ndarray,
) -> list[float]:
    values = np.asarray(heatmap_data, dtype=float)
    x_edges = np.asarray(x_cell_edges, dtype=float)
    if values.ndim != 2 or x_edges.size != values.shape[1] + 1:
        return [0.0, 1.0]

    valid_columns = np.flatnonzero(np.any(np.isfinite(values), axis=0))
    if valid_columns.size:
        left = float(x_edges[valid_columns[0]])
        right = float(x_edges[valid_columns[-1] + 1])
    else:
        left = float(x_edges[0])
        right = float(x_edges[-1])

    finite_station_x = np.asarray(station_distances, dtype=float)
    finite_station_x = finite_station_x[np.isfinite(finite_station_x)]
    if finite_station_x.size:
        left = min(left, float(np.min(finite_station_x)))
        right = max(right, float(np.max(finite_station_x)))

    if right <= left:
        right = left + 1e-6
    return [left, right]


def _profile_heatmap_uirevision(
    x_cell_edges: np.ndarray,
    y_cell_edges: np.ndarray,
    equal_axis_scale: bool,
) -> str:
    x_key = hash(np.asarray(x_cell_edges, dtype=float).tobytes())
    y_key = hash(np.asarray(y_cell_edges, dtype=float).tobytes())
    return f"profile-{x_key}-{y_key}-{int(equal_axis_scale)}"


def _add_profile_station_markers(
    fig: go.Figure,
    *,
    heatmap_data: np.ndarray,
    x_cell_edges: np.ndarray,
    y_cell_edges: np.ndarray,
    station_distances: np.ndarray,
    ordered_profile_stations: list[StationData],
) -> None:
    station_x = np.asarray(station_distances, dtype=float)
    if not station_x.size:
        return

    x_edges = np.asarray(x_cell_edges, dtype=float)
    x_cell_centers = 0.5 * (x_edges[:-1] + x_edges[1:])
    station_y = _station_surface_depths_from_heatmap(
        heatmap_data,
        x_cell_centers,
        y_cell_edges,
        station_x,
    )
    fig.add_trace(
        go.Scatter(
            x=station_x,
            y=station_y,
            customdata=np.asarray(
                [str(station.name) for station in ordered_profile_stations],
                dtype=object,
            ),
            mode="markers",
            marker={
                "symbol": "arrow-down",
                "size": 15,
                "color": "black",
                "line": {"width": 2, "color": "white"},
                "standoff": 0,
            },
            name="Пункты МТЗ",
            hovertemplate=(
                "<b>%{customdata}</b><br>"
                "<b>\u0420\u0430\u0441\u0441\u0442\u043e\u044f\u043d\u0438\u0435:</b> %{x:.2f} \u043a\u043c<extra></extra>"
            ),
            cliponaxis=False,
            showlegend=True,
        )
    )
    STATION_NAMES.bind_figure(
        fig, ["data", len(fig.data) - 1, "customdata"], ordered_profile_stations,
    )


def _project_point_to_polyline(
    point_2d: np.ndarray,
    polyline_2d: np.ndarray,
) -> dict[str, float] | None:
    point = np.asarray(point_2d, dtype=float)
    polyline = np.asarray(polyline_2d, dtype=float)
    if point.size < 2 or polyline.ndim != 2 or polyline.shape[0] < 2:
        return None

    cumulative_length = 0.0
    best_projection: dict[str, float] | None = None
    for start_point, end_point in zip(polyline[:-1], polyline[1:]):
        segment = end_point - start_point
        segment_length = float(np.linalg.norm(segment))
        if not np.isfinite(segment_length) or segment_length <= 0.0:
            continue

        rel = point - start_point
        t = float(np.dot(rel, segment) / (segment_length**2))
        t = float(np.clip(t, 0.0, 1.0))
        projection = start_point + t * segment
        offset = float(np.linalg.norm(point - projection))
        chainage = float(cumulative_length + t * segment_length)

        candidate = {"chainage": chainage, "offset": offset}
        if best_projection is None:
            best_projection = candidate
        else:
            current_offset = float(best_projection["offset"])
            current_chainage = float(best_projection["chainage"])
            if offset < current_offset - 1e-12 or (
                np.isclose(offset, current_offset, rtol=0.0, atol=1e-12)
                and chainage < current_chainage
            ):
                best_projection = candidate

        cumulative_length += segment_length

    return best_projection


def _ordered_stations_along_polyline(
    dataset: MTDataset,
    profile_points_2d: np.ndarray,
    corridor_width_km: float | None = None,
) -> tuple[list, np.ndarray, np.ndarray, np.ndarray]:
    polyline = np.asarray(profile_points_2d, dtype=float)
    if polyline.ndim != 2 or polyline.shape[0] < 2:
        return [], np.empty((0, 2), dtype=float), np.array([], dtype=float), np.array([], dtype=float)

    half_width = (
        float(corridor_width_km) * 0.5
        if corridor_width_km is not None and np.isfinite(float(corridor_width_km))
        else None
    )

    ordered_items: list[tuple[float, str, Any, np.ndarray, float]] = []
    for station in dataset.stations:
        point = np.asarray([station.x, station.y], dtype=float)
        if point.size < 2 or not np.all(np.isfinite(point)):
            continue
        projection = _project_point_to_polyline(point, polyline)
        if projection is None:
            continue
        offset = float(projection["offset"])
        if half_width is not None and offset > half_width:
            continue
        ordered_items.append(
            (
                float(projection["chainage"]),
                str(station.name),
                station,
                point,
                offset,
            )
        )

    ordered_items.sort(key=lambda item: (item[0], item[1]))
    if not ordered_items:
        return [], np.empty((0, 2), dtype=float), np.array([], dtype=float), np.array([], dtype=float)

    ordered_stations = [item[2] for item in ordered_items]
    ordered_coords = np.asarray([item[3] for item in ordered_items], dtype=float)
    ordered_chainages = np.asarray([item[0] for item in ordered_items], dtype=float)
    ordered_offsets = np.asarray([item[4] for item in ordered_items], dtype=float)
    return ordered_stations, ordered_coords, ordered_chainages, ordered_offsets


def count_stations_in_profile_corridor(dataset: MTDataset, active_profile: Any) -> int:
    """Stations the 2D slice and pseudosections would take for this drawn profile."""
    profile_points_2d, corridor_width_km = _normalize_active_profile(active_profile)
    ordered_stations, *_ = _ordered_stations_along_polyline(
        dataset, profile_points_2d, corridor_width_km=corridor_width_km
    )
    return len(ordered_stations)


def _resolve_heatmap_profile_context(
    dataset: MTDataset,
    active_profile: Any = None,
) -> tuple[list, np.ndarray, np.ndarray, np.ndarray, bool]:
    profile_points_2d, corridor_width_km = _normalize_active_profile(active_profile)
    if profile_points_2d.shape[0] >= 2:
        ordered_stations, _, station_distances, _ = _ordered_stations_along_polyline(
            dataset,
            profile_points_2d,
            corridor_width_km=corridor_width_km,
        )
        profile_axis = _profile_axis_from_points(profile_points_2d)
        return ordered_stations, profile_points_2d, station_distances, profile_axis, True

    ordered_stations, ordered_coords, ordered_distances, profile_axis = _ordered_profile_stations(dataset)
    return ordered_stations, ordered_coords, ordered_distances, profile_axis, False


def _resolve_aligned_profile_context(
    model_dataset: MTDataset,
    obs_dataset: MTDataset | None = None,
    active_profile: Any = None,
) -> tuple[
    list,
    list | None,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    bool,
    StationMatchResult | None,
]:
    profile_points_2d, corridor_width_km = _normalize_active_profile(active_profile)
    if profile_points_2d.shape[0] >= 2:
        axis = _profile_axis_from_points(profile_points_2d)
        if obs_dataset is not None:
            ordered_obs_stations, ordered_coords, ordered_chainages, _ = (
                _ordered_stations_along_polyline(
                    obs_dataset,
                    profile_points_2d,
                    corridor_width_km=corridor_width_km,
                )
            )
            match_result = match_station_pairs_by_xy(
                model_dataset.stations,
                obs_dataset.stations,
                xy_tolerance_km=DEFAULT_XY_TOLERANCE_KM,
            )
            model_by_obs_id = {
                id(pair.obs_station): pair.model_station for pair in match_result.pairs
            }
            return (
                [model_by_obs_id.get(id(station)) for station in ordered_obs_stations],
                ordered_obs_stations,
                ordered_coords,
                ordered_chainages,
                axis,
                True,
                match_result,
            )

        ordered_model_stations, ordered_coords, ordered_chainages, _ = (
            _ordered_stations_along_polyline(
                model_dataset,
                profile_points_2d,
                corridor_width_km=corridor_width_km,
            )
        )
        return ordered_model_stations, None, ordered_coords, ordered_chainages, axis, True, None

    ordered_model_stations, ordered_obs_stations, coords, axis, match_result = _aligned_profile_station_lists(
        model_dataset,
        obs_dataset,
    )
    return (
        ordered_model_stations,
        ordered_obs_stations,
        coords,
        _cumulative_profile_distances(coords),
        axis,
        False,
        match_result,
    )


def _selected_periods_for_pseudo_sections(
    model_stations: list,
    obs_stations: list | None,
) -> np.ndarray:
    periods: list[float] = []
    for station in list(model_stations) + list(obs_stations or []):
        if station is None:
            continue
        for period in station.periods:
            try:
                period_value = float(period)
            except (TypeError, ValueError):
                continue
            if np.isfinite(period_value) and period_value > 0.0:
                periods.append(period_value)
    selected_periods: list[float] = []
    for period_value in sorted(periods):
        if not selected_periods:
            selected_periods.append(period_value)
            continue
        if abs(np.log10(period_value) - np.log10(selected_periods[-1])) > _PERIOD_LOG_TOL:
            selected_periods.append(period_value)
    return np.asarray(selected_periods, dtype=float)


def _collapse_period_values(periods: list[float]) -> list[float]:
    selected_periods: list[float] = []
    for period in sorted(periods):
        if not np.isfinite(float(period)) or float(period) <= 0.0:
            continue
        if not selected_periods or not _periods_match(period, selected_periods[-1]):
            selected_periods.append(float(period))
    return selected_periods


def _period_index(periods: np.ndarray, period: float) -> int | None:
    period_value = float(period)
    if not np.isfinite(period_value) or period_value <= 0.0 or periods.size == 0:
        return None
    log_distance = np.abs(np.log10(periods) - np.log10(period_value))
    period_index = int(np.argmin(log_distance))
    if float(log_distance[period_index]) > _PERIOD_LOG_TOL:
        return None
    return period_index


def _component_value_for_pseudo_section(
    component_data: ComponentData,
    value_kind: str,
) -> float:
    if value_kind == "rho_log":
        rho_value = apparent_resistivity_from_component(component_data)
        if rho_value is None or rho_value <= 0.0 or not np.isfinite(rho_value):
            return np.nan
        return float(np.log10(rho_value))

    if value_kind == "phase":
        phase_value = float(component_data.phase)
        if not np.isfinite(phase_value):
            return np.nan
        return phase_value if 0 <= phase_value <= 90 else phase_value + 180

    raise ValueError(message_text("pseudo.unknown_quantity", source_locale="en", value_kind=value_kind))


def _aligned_component_matrix(
    stations: list,
    component: Component,
    periods: np.ndarray,
    value_kind: str,
) -> np.ndarray:
    matrix = np.full((periods.size, len(stations)), np.nan, dtype=float)
    for station_index, station in enumerate(stations):
        if station is None:
            continue
        for component_data in station.get_component_data(component):
            period_idx = _period_index(periods, component_data.period)
            if period_idx is None:
                continue
            matrix[period_idx, station_index] = _component_value_for_pseudo_section(
                component_data,
                value_kind,
            )
    return matrix


def _finite_min_max(*arrays: np.ndarray) -> tuple[float, float]:
    values = [
        np.asarray(array, dtype=float).ravel()
        for array in arrays
        if np.asarray(array, dtype=float).size > 0
    ]
    if not values:
        raise ValueError(message_text("pseudo.values_missing", source_locale="en"))
    combined = np.concatenate(values)
    finite_values = combined[np.isfinite(combined)]
    if finite_values.size == 0:
        raise ValueError(message_text("pseudo.values_nonfinite", source_locale="en"))
    return float(np.min(finite_values)), float(np.max(finite_values))


def _component_data_by_period(station, component: Component) -> dict[float, ComponentData]:
    return {
        float(component_data.period): component_data
        for component_data in station.get_component_data(component)
        if np.isfinite(float(component_data.period))
    }


def _find_component_at_period(
    by_period: dict[float, ComponentData],
    period: float,
) -> ComponentData | None:
    for candidate_period, component_data in by_period.items():
        if _periods_match(candidate_period, period):
            return component_data
    return None


def _component_station_rms_values(
    model_stations: list,
    obs_stations: list,
    component: Component,
    is_mean: bool,
) -> np.ndarray:
    station_values: list[float] = []
    for model_station, obs_station in zip(model_stations, obs_stations):
        if model_station is None or obs_station is None:
            station_values.append(np.nan)
            continue
        model_by_period = _component_data_by_period(model_station, component)
        obs_values = obs_station.get_component_data(component)
        rms_values: list[float] = []
        for obs_value in obs_values:
            model_value = _find_component_at_period(model_by_period, float(obs_value.period))
            if model_value is None:
                continue
            err = max(abs(float(obs_value.error)), 1e-12)
            rms_values.append(
                float(
                    np.sqrt(
                        abs(obs_value.complex_value - model_value.complex_value) ** 2
                        / (2 * err**2)
                    )
                )
            )

        if not rms_values:
            station_values.append(np.nan)
            continue

        values = np.asarray(rms_values, dtype=float)
        if is_mean:
            station_values.append(float(np.nanmean(values)))
        else:
            station_values.append(float(np.sqrt(np.nanmean(values**2))))

    return np.asarray(station_values, dtype=float)


def _build_rms_data_for_station_pairs(
    model_stations: list,
    obs_stations: list,
    rms_data: dict | None,
) -> dict | None:
    if rms_data is None:
        return None

    is_mean = bool(rms_data.get("is_mean", False))
    # The arithmetic mean is not an nRMS: the row label and hover name it.
    prefix = "" if is_mean else "nRMS "
    return {
        "is_mean": is_mean,
        "rms_main": {
            "names": [f"{prefix}Zxy", f"{prefix}Zyx"],
            "components": ["Zxy", "Zyx"],
            "data": [
                _component_station_rms_values(model_stations, obs_stations, Component.ZXY, is_mean),
                _component_station_rms_values(model_stations, obs_stations, Component.ZYX, is_mean),
            ],
            "colors": ["#2E86AB", "#F24236"],
        },
        "rms_add": {
            "names": [f"{prefix}Zxx", f"{prefix}Zyy"],
            "components": ["Zxx", "Zyy"],
            "data": [
                _component_station_rms_values(model_stations, obs_stations, Component.ZXX, is_mean),
                _component_station_rms_values(model_stations, obs_stations, Component.ZYY, is_mean),
            ],
            "colors": ["#F18F01", "#06A77D"],
        },
        "rms_range": rms_data.get("rms_range", [0, 10]),
    }


def _format_sample_names(names: set[str], limit: int = 5) -> str:
    sorted_names = sorted(names)
    sample = ", ".join(sorted_names[:limit])
    if len(sorted_names) > limit:
        sample += f", ... (+{len(sorted_names) - limit})"
    return sample


def _station_match_status_messages(match_result: StationMatchResult | None) -> list[str]:
    if match_result is None:
        return []

    name_mismatches = [
        pair for pair in match_result.pairs if not pair.names_match
    ]
    if not name_mismatches:
        return []

    samples = [
        f"{pair.model_station.name} ↔ {pair.obs_station.name}"
        for pair in name_mismatches[:5]
    ]
    if len(name_mismatches) > 5:
        samples.append(f"... (+{len(name_mismatches) - 5})")
    return [
        message_text("p1.match.names", count=len(name_mismatches), names=", ".join(samples))
    ]


def _station_match_error_messages(match_result: StationMatchResult | None) -> list[str]:
    if match_result is None:
        return []

    errors: list[str] = []
    if match_result.unmatched_model:
        names = {str(station.name) for station in match_result.unmatched_model}
        errors.append(
            message_text("p1.match.missing", count=len(names), names=_format_sample_names(names))
        )
    if match_result.ambiguous_model:
        names = {str(item[0].name) for item in match_result.ambiguous_model}
        errors.append(
            message_text("p1.match.ambiguous", count=len(names), names=_format_sample_names(names))
        )
    return errors


def configure_runtime(
    *,
    cache_dataset_value=None,
    model_data_value=None,
    obs_data_value=None,
    station_names=None,
    labels=None,
    jet_colormap=None,
    rdbl_colormap=None,
    logger_obj=None,
    ceil_to_one_significant_digit_fn=None,
    generate_controlled_minor_ticks_fn=None,
):
    global cache_dataset
    global model_data
    global obs_data
    global STATION_NAMES
    global LABELS
    global JET_COLORMAP
    global RDBL_COLORMAP
    global logger
    global ceil_to_one_significant_digit
    global generate_controlled_minor_ticks
    global _unstructured_locator_cache
    global _unstructured_raster_cache
    global _canonical_display_raster_cache

    if cache_dataset_value is not cache_dataset:
        with _unstructured_cache_lock:
            _unstructured_locator_cache = None
            _unstructured_raster_cache = None
            _canonical_display_raster_cache = None
        clear_unstructured_canonical_profile_cache()
    cache_dataset = cache_dataset_value
    model_data = model_data_value
    obs_data = obs_data_value
    STATION_NAMES = station_names if station_names is not None else StationNames()
    if labels is not None:
        LABELS = labels
    if jet_colormap is not None:
        JET_COLORMAP = jet_colormap
    if rdbl_colormap is not None:
        RDBL_COLORMAP = rdbl_colormap
    if logger_obj is not None:
        logger = logger_obj
    if ceil_to_one_significant_digit_fn is not None:
        ceil_to_one_significant_digit = ceil_to_one_significant_digit_fn
    if generate_controlled_minor_ticks_fn is not None:
        generate_controlled_minor_ticks = generate_controlled_minor_ticks_fn

def _average_perpendicular_neighbors(
    valid_neighbors: list[dict[str, Any]],
    num_neighbors: int = 1,
) -> dict[str, Any]:
    if len(valid_neighbors) < 2:
        if valid_neighbors:
            only_cell = valid_neighbors[0]
            return {
                "avg_value": only_cell["value"],
                "cell1_value": only_cell["value"],
                "cell1_x": only_cell["center_x"],
                "cell1_y": only_cell["center_y"],
                "cell2_value": only_cell["value"],
                "cell2_x": only_cell["center_x"],
                "cell2_y": only_cell["center_y"],
                "success": True,
                "method": "single_neighbor",
            }
        return {
            "success": False,
            "avg_value": np.nan,
            "error": "No valid neighbors",
        }

    left_neighbors = [neighbor for neighbor in valid_neighbors if neighbor["projection"] < 0]
    right_neighbors = [neighbor for neighbor in valid_neighbors if neighbor["projection"] > 0]

    if left_neighbors and right_neighbors:
        left_cells = sorted(left_neighbors, key=lambda item: item["distance"])[
            :num_neighbors
        ]
        right_cells = sorted(right_neighbors, key=lambda item: item["distance"])[
            :num_neighbors
        ]
        selected_cells = left_cells + right_cells
        selected_ids = {
            neighbor.get("cell_id", (neighbor["x_idx"], neighbor["y_idx"]))
            for neighbor in selected_cells
        }
        if len(selected_ids) > 1:
            return {
                "avg_value": np.mean([neighbor["value"] for neighbor in selected_cells]),
                "cell1_value": left_cells[0]["value"],
                "cell1_x": left_cells[0]["center_x"],
                "cell1_y": left_cells[0]["center_y"],
                "cell2_value": right_cells[0]["value"],
                "cell2_x": right_cells[0]["center_x"],
                "cell2_y": right_cells[0]["center_y"],
                "success": True,
                "method": f"{len(left_cells)}_left_{len(right_cells)}_right",
            }

    nearest = sorted(valid_neighbors, key=lambda item: item["distance"])
    for cell1, cell2 in zip(nearest[:-1], nearest[1:]):
        cell1_id = cell1.get("cell_id", (cell1["x_idx"], cell1["y_idx"]))
        cell2_id = cell2.get("cell_id", (cell2["x_idx"], cell2["y_idx"]))
        if cell1_id != cell2_id:
            return {
                "avg_value": (cell1["value"] + cell2["value"]) / 2,
                "cell1_value": cell1["value"],
                "cell1_x": cell1["center_x"],
                "cell1_y": cell1["center_y"],
                "cell2_value": cell2["value"],
                "cell2_x": cell2["center_x"],
                "cell2_y": cell2["center_y"],
                "success": True,
                "method": "two_closest",
            }

    best_cell = nearest[0]
    return {
        "avg_value": best_cell["value"],
        "cell1_value": best_cell["value"],
        "cell1_x": best_cell["center_x"],
        "cell1_y": best_cell["center_y"],
        "cell2_value": best_cell["value"],
        "cell2_x": best_cell["center_x"],
        "cell2_y": best_cell["center_y"],
        "success": True,
        "method": "single_fallback",
    }


def find_n_perpendicular_cells(
    point_coords, perp_direction, x_coords, y_coords, resistivity_slice, num_neighbors=1
):
    """Находит две ближайшие ячейки строго по разные стороны от точки профиля"""
    x_prof, y_prof = point_coords[0], point_coords[1]

    x_centers = (x_coords[:-1] + x_coords[1:]) / 2
    y_centers = (y_coords[:-1] + y_coords[1:]) / 2

    def find_nearest_cell_index(coord, centers):
        """Правильный поиск ближайшей ячейки"""
        distances = np.abs(centers - coord)
        nearest_idx = np.argmin(distances)
        return nearest_idx

    try:

        center_x_idx = find_nearest_cell_index(x_prof, x_centers)
        center_y_idx = find_nearest_cell_index(y_prof, y_centers)

        neighbor_offsets = []
        for dx in range(-num_neighbors, num_neighbors + 1):
            for dy in range(-num_neighbors, num_neighbors + 1):
                neighbor_offsets.append((dx, dy))

        valid_neighbors = []

        for dx, dy in neighbor_offsets:
            new_x_idx = center_x_idx + dx
            new_y_idx = center_y_idx + dy

            if 0 <= new_x_idx < len(x_centers) and 0 <= new_y_idx < len(y_centers):

                cell_value = resistivity_slice[new_y_idx, new_x_idx]

                if not (
                    np.isnan(cell_value) or np.isinf(cell_value) or cell_value <= 0
                ):

                    cell_center_x = x_centers[new_x_idx]
                    cell_center_y = y_centers[new_y_idx]

                    to_cell_vector = np.array(
                        [cell_center_x - x_prof, cell_center_y - y_prof]
                    )

                    projection = np.dot(to_cell_vector, perp_direction)
                    distance_to_profile = np.linalg.norm(to_cell_vector)

                    neighbor_info = {
                        "x_idx": new_x_idx,
                        "y_idx": new_y_idx,
                        "center_x": cell_center_x,
                        "center_y": cell_center_y,
                        "value": cell_value,
                        "projection": projection,
                        "distance": distance_to_profile,
                        "offset": (dx, dy),
                    }

                    valid_neighbors.append(neighbor_info)

        return _average_perpendicular_neighbors(valid_neighbors, num_neighbors)

    except Exception as e:
        logger.exception(f"Ошибка в поиске ячеек: {e}")
        return {"success": False, "avg_value": np.nan, "error": str(e)}


def _sample_profile_polyline(
    profile_points: np.ndarray,
    sample_distance: float,
) -> tuple[np.ndarray, np.ndarray]:
    sampled_points = [np.asarray(profile_points[0], dtype=float)]
    sampled_distances = [0.0]
    for start_point, end_point in zip(profile_points[:-1], profile_points[1:]):
        segment = np.asarray(end_point, dtype=float) - np.asarray(start_point, dtype=float)
        segment_length = float(np.linalg.norm(segment))
        sample_count = max(1, int(segment_length / sample_distance))
        for sample_index in range(1, sample_count + 1):
            point = np.asarray(start_point, dtype=float) + (
                sample_index / sample_count
            ) * segment
            sampled_distances.append(
                sampled_distances[-1]
                + float(np.linalg.norm(point - sampled_points[-1]))
            )
            sampled_points.append(point)
    return np.asarray(sampled_points), np.asarray(sampled_distances)


def _is_homogeneous_tetrahedral_grid(dataset) -> bool:
    if dataset is None or not dataset.IsA("vtkUnstructuredGrid"):
        return False
    cell_types = dataset.GetCellTypesArray()
    if cell_types is None or cell_types.GetNumberOfTuples() == 0:
        return False
    return bool(np.all(vtk_to_numpy(cell_types) == vtk.VTK_TETRA))


def _tetrahedral_sample_distance(dataset) -> float:
    cell_count = int(dataset.GetNumberOfCells())
    cells = vtk_to_numpy(dataset.GetCells().GetData())
    if cells.size != cell_count * 5:
        raise ValueError(message_text("sections.tetra_cells", source_locale="en"))
    cells = cells.reshape((cell_count, 5))
    if not np.all(cells[:, 0] == 4):
        raise ValueError(message_text("sections.tetra_cells", source_locale="en"))

    sample_count = min(cell_count, 50_000)
    sample_indices = np.linspace(0, cell_count - 1, sample_count, dtype=np.int64)
    points = vtk_to_numpy(dataset.GetPoints().GetData())
    sampled_cells = points[cells[sample_indices, 1:]]
    horizontal_spans = np.ptp(sampled_cells[:, :, :2], axis=1).max(axis=1)
    positive_spans = horizontal_spans[
        np.isfinite(horizontal_spans) & (horizontal_spans > 0.0)
    ]
    if positive_spans.size == 0:
        raise ValueError(message_text("sections.tetra_cell_size", source_locale="en"))
    return max(float(np.quantile(positive_spans, 0.1)) * 0.5, 1e-6)


def _hexahedral_sample_distance(dataset) -> float:
    cell_count = int(dataset.GetNumberOfCells())
    cells = vtk_to_numpy(dataset.GetCells().GetData())
    if cells.size != cell_count * 9:
        raise ValueError(message_text("sections.hexa_cells", source_locale="en"))
    cells = cells.reshape((cell_count, 9))
    if not np.all(cells[:, 0] == 8):
        raise ValueError(message_text("sections.hexa_cells", source_locale="en"))

    points = vtk_to_numpy(dataset.GetPoints().GetData())
    cell_points = points[cells[:, 1:]]
    x_widths = np.ptp(cell_points[:, :, 0], axis=1)
    y_widths = np.ptp(cell_points[:, :, 1], axis=1)
    positive_widths = np.concatenate(
        (x_widths[x_widths > 0.0], y_widths[y_widths > 0.0])
    )
    if positive_widths.size == 0:
        raise ValueError(message_text("sections.hexa_cell_size", source_locale="en"))
    return max(float(np.min(positive_widths)) * 0.5, 1e-6)


def _limit_unstructured_raster_step(
    sample_distance: float,
    profile_length: float,
    max_depth: float,
) -> float:
    column_count = max(int(np.ceil(profile_length / sample_distance)) + 1, 2)
    depth_count = max(int(np.ceil(max_depth / sample_distance)), 1)
    pixel_count = column_count * depth_count
    if pixel_count <= _UNSTRUCTURED_HEATMAP_MAX_PIXELS:
        return sample_distance
    return sample_distance * np.sqrt(pixel_count / _UNSTRUCTURED_HEATMAP_MAX_PIXELS)


def _unstructured_dataset_cache_key(dataset) -> tuple[int, int, int, int]:
    resistivity_array = dataset.GetCellData().GetArray("resistivity")
    resistivity_mtime = (
        int(resistivity_array.GetMTime()) if resistivity_array is not None else -1
    )
    return (
        id(dataset),
        int(dataset.GetPoints().GetMTime()),
        int(dataset.GetCells().GetMTime()),
        resistivity_mtime,
    )


def _get_unstructured_sampling_cache(dataset) -> dict[str, Any]:
    global _unstructured_locator_cache

    dataset_key = _unstructured_dataset_cache_key(dataset)
    with _unstructured_cache_lock:
        if (
            _unstructured_locator_cache is not None
            and _unstructured_locator_cache[0] == dataset_key
        ):
            return _unstructured_locator_cache[1]

        locator = vtk.vtkCellTreeLocator()
        locator.SetDataSet(dataset)
        locator.BuildLocator()

        centers = np.asarray(pv.wrap(dataset).cell_centers().points, dtype=float)
        resistivity_array = dataset.GetCellData().GetArray("resistivity")
        if resistivity_array is None:
            raise ValueError(message_text("sections.cell_resistivity", source_locale="en"))
        resistivity = vtk_to_numpy(resistivity_array).astype(float, copy=False)
        air = np.isfinite(resistivity) & (resistivity >= AIR_RESISTIVITY_MIN)
        valid = np.isfinite(resistivity) & (resistivity > 0.0) & ~air
        bounds = np.asarray(dataset.GetBounds(), dtype=float)
        points_dtype = vtk_to_numpy(dataset.GetPoints().GetData()).dtype
        tolerances = _coordinate_tolerances(bounds[:4], points_dtype)
        cache = {
            "dataset": dataset,
            "locator": locator,
            "centers": centers,
            "resistivity": resistivity,
            "air": air,
            "valid": valid,
            "bounds": bounds,
            "tolerances": tolerances,
            "homogeneous_tetra": _is_homogeneous_tetrahedral_grid(dataset),
            "max_ray_distance": float(np.hypot(bounds[1] - bounds[0], bounds[3] - bounds[2])),
        }
        _unstructured_locator_cache = (dataset_key, cache)
        return cache


def _unstructured_earth_top_z(dataset) -> float:
    resistivity_array = dataset.GetCellData().GetArray("resistivity")
    if resistivity_array is None:
        return 0.0
    resistivity = vtk_to_numpy(resistivity_array).astype(float, copy=False)
    earth_cell_ids = np.flatnonzero(
        np.isfinite(resistivity)
        & (resistivity > 0.0)
        & (resistivity < AIR_RESISTIVITY_MIN)
    )
    if earth_cell_ids.size == 0:
        return 0.0
    earth_grid = pv.wrap(dataset).extract_cells(earth_cell_ids)
    return min(float(earth_grid.bounds[4]), 0.0)


def _unstructured_cell_exit(
    sampling_cache: dict[str, Any],
    cell_id: int,
    point_inside: np.ndarray,
    direction: np.ndarray,
) -> np.ndarray | None:
    tolerance = float(sampling_cache["tolerances"]["boundary"])
    far_point = point_inside + direction * (
        float(sampling_cache["max_ray_distance"]) + 32.0 * tolerance
    )
    cell = sampling_cache["dataset"].GetCell(int(cell_id))
    closest_distance = np.inf
    closest_exit = None
    for face_index in range(cell.GetNumberOfFaces()):
        face = cell.GetFace(face_index)
        line_t = vtk.mutable(0.0)
        intersection = [0.0, 0.0, 0.0]
        parametric = [0.0, 0.0, 0.0]
        sub_id = vtk.mutable(0)
        hit = face.IntersectWithLine(
            point_inside,
            far_point,
            tolerance,
            line_t,
            intersection,
            parametric,
            sub_id,
        )
        if not hit:
            continue
        exit_point = np.asarray(intersection, dtype=float)
        distance = float(np.dot(exit_point - point_inside, direction))
        if tolerance < distance < closest_distance:
            closest_distance = distance
            closest_exit = exit_point
    return closest_exit


def _unstructured_initial_step(
    sampling_cache: dict[str, Any],
    line_origin: np.ndarray,
    direction: np.ndarray,
) -> tuple[int, np.ndarray, np.ndarray] | None:
    locator = sampling_cache["locator"]
    boundary_tolerance = float(sampling_cache["tolerances"]["boundary"])
    base_id = int(locator.FindCell(line_origin))
    probe = line_origin + 0.5 * boundary_tolerance * direction
    probe_id = int(locator.FindCell(probe))
    if sampling_cache["homogeneous_tetra"]:
        candidates = [(probe_id, probe)]
        if base_id != probe_id:
            candidates.append((base_id, line_origin))
        for cell_id, point_inside in candidates:
            if cell_id < 0:
                continue
            exit_point = _unstructured_cell_exit(
                sampling_cache,
                cell_id,
                np.asarray(point_inside, dtype=float),
                direction,
            )
            if exit_point is not None:
                midpoint = 0.5 * (line_origin + exit_point)
                owner_id = int(locator.FindCell(midpoint))
                if owner_id >= 0:
                    return owner_id, midpoint, exit_point
    seed_id = probe_id if probe_id >= 0 else base_id
    return _unstructured_ray_step(
        sampling_cache,
        line_origin,
        direction,
        skip_cell_id=None,
        seed_cell_id=seed_id,
    )


def _unstructured_ray_step(
    sampling_cache: dict[str, Any],
    interval_start: np.ndarray,
    direction: np.ndarray,
    *,
    skip_cell_id: int | None,
    seed_cell_id: int,
) -> tuple[int, np.ndarray, np.ndarray] | None:
    locator = sampling_cache["locator"]
    tolerance = float(sampling_cache["tolerances"]["boundary"])
    seed_length = 0.0
    if seed_cell_id >= 0:
        seed_cell = sampling_cache["dataset"].GetCell(seed_cell_id)
        seed_points = vtk_to_numpy(seed_cell.GetPoints().GetData()).astype(
            float, copy=False
        )
        vertex_offsets = seed_points[:, None, :] - seed_points[None, :, :]
        seed_length = float(np.sqrt(np.max(np.sum(vertex_offsets**2, axis=2))))
    search_distance = max(seed_length, 16.0 * tolerance)
    maximum_distance = float(sampling_cache["max_ray_distance"])

    while search_distance <= 2.0 * maximum_distance:
        line_end = interval_start + search_distance * direction
        hit_points = vtk.vtkPoints()
        hit_cell_ids = vtk.vtkIdList()
        locator.IntersectWithLine(
            interval_start,
            line_end,
            0.25 * tolerance,
            hit_points,
            hit_cell_ids,
        )
        event_distances = [0.0, search_distance]
        for index in range(hit_points.GetNumberOfPoints()):
            hit_point = np.asarray(hit_points.GetPoint(index), dtype=float)
            distance = float(np.dot(hit_point - interval_start, direction))
            if 0.0 < distance < search_distance:
                event_distances.append(distance)
        events = _deduplicate_events(event_distances, tolerance)
        for start, end in zip(events[:-1], events[1:]):
            if end - start <= tolerance:
                continue
            midpoint_distance = 0.5 * (float(start) + float(end))
            midpoint = interval_start + midpoint_distance * direction
            owner_id = int(locator.FindCell(midpoint))
            if owner_id < 0:
                return None
            if owner_id == skip_cell_id:
                continue
            exit_point = interval_start + float(end) * direction
            return owner_id, midpoint, exit_point
        if search_distance >= maximum_distance:
            return None
        search_distance = min(2.0 * search_distance, maximum_distance)
    return None


def _unstructured_next_step(
    sampling_cache: dict[str, Any],
    current_id: int,
    exit_point: np.ndarray,
    direction: np.ndarray,
) -> tuple[int, np.ndarray, np.ndarray] | None:
    locator = sampling_cache["locator"]
    perturbation = float(sampling_cache["tolerances"]["perturbation"])
    if sampling_cache["homogeneous_tetra"]:
        for multiplier in (2.0, 4.0, 8.0, 16.0):
            point_inside = np.asarray(exit_point, dtype=float) + (
                multiplier * perturbation * direction
            )
            cell_id = int(locator.FindCell(point_inside))
            if cell_id < 0 or cell_id == current_id:
                continue
            next_exit = _unstructured_cell_exit(
                sampling_cache,
                cell_id,
                point_inside,
                direction,
            )
            if next_exit is not None:
                midpoint = 0.5 * (np.asarray(exit_point, dtype=float) + next_exit)
                owner_id = int(locator.FindCell(midpoint))
                if owner_id >= 0 and owner_id != current_id:
                    return owner_id, midpoint, next_exit
    probe = np.asarray(exit_point, dtype=float) + perturbation * direction
    seed_cell_id = int(locator.FindCell(probe))
    return _unstructured_ray_step(
        sampling_cache,
        probe,
        direction,
        skip_cell_id=current_id,
        seed_cell_id=seed_cell_id,
    )


def _sample_unstructured_profile_point(
    sampling_cache: dict[str, Any],
    point: np.ndarray,
    normal: np.ndarray,
    *,
    hide_air_cells: bool = True,
) -> dict[str, Any]:
    point = np.asarray(point, dtype=float)
    normal_xy = np.asarray(normal, dtype=float)
    normal_xy /= np.linalg.norm(normal_xy)
    direction = np.array([normal_xy[0], normal_xy[1], 0.0], dtype=float)
    tangent = np.array([normal_xy[1], -normal_xy[0], 0.0], dtype=float)
    tolerances = sampling_cache["tolerances"]
    line_origin = point + float(tolerances["perturbation"]) * tangent

    left_start = _unstructured_initial_step(sampling_cache, line_origin, -direction)
    right_start = _unstructured_initial_step(sampling_cache, line_origin, direction)
    initial_steps = [step for step in (left_start, right_start) if step is not None]
    central_candidates = []
    seen_initial: set[int] = set()
    for cell_id, _, _ in initial_steps:
        if cell_id in seen_initial:
            continue
        seen_initial.add(cell_id)
        center = sampling_cache["centers"][cell_id]
        projection = float(np.dot(center[:2] - point[:2], normal_xy))
        if abs(projection) <= float(tolerances["central"]):
            central_candidates.append(
                (abs(projection), float(np.linalg.norm(center - point)), cell_id)
            )
    valid = sampling_cache["valid"]
    resistivity = sampling_cache["resistivity"]
    for _, _, cell_id in sorted(central_candidates):
        if valid[cell_id] or (
            sampling_cache["air"][cell_id] and not hide_air_cells
        ):
            return {
                "central": cell_id,
                "left": None,
                "right": None,
                "log10_rho": _finalize_profile_log10(
                    central=float(resistivity[cell_id])
                ),
                "visited_left": 0,
                "visited_right": 0,
                "containing_noncentral": False,
            }

    def walk_side(
        start: tuple[int, np.ndarray, np.ndarray] | None,
        side_direction: np.ndarray,
        sign: int,
    ) -> tuple[int | None, int]:
        step = start
        visited: set[int] = set()
        while step is not None:
            cell_id, _, exit_point = step
            if cell_id in visited:
                break
            visited.add(cell_id)
            is_air = bool(sampling_cache["air"][cell_id])
            if is_air and hide_air_cells:
                break
            center = sampling_cache["centers"][cell_id]
            projection = float(np.dot(center[:2] - point[:2], normal_xy))
            if (
                (sampling_cache["valid"][cell_id] or (is_air and not hide_air_cells))
                and sign * projection > float(tolerances["central"])
            ):
                return cell_id, len(visited)
            step = _unstructured_next_step(
                sampling_cache,
                cell_id,
                exit_point,
                side_direction,
            )
        return None, len(visited)

    left_id, visited_left = walk_side(left_start, -direction, -1)
    right_id, visited_right = walk_side(right_start, direction, 1)
    left_value = None if left_id is None else float(resistivity[left_id])
    right_value = None if right_id is None else float(resistivity[right_id])
    containing_id = int(sampling_cache["locator"].FindCell(line_origin))
    return {
        "central": None,
        "left": left_id,
        "right": right_id,
        "log10_rho": _finalize_profile_log10(left=left_value, right=right_value),
        "visited_left": visited_left,
        "visited_right": visited_right,
        "containing_noncentral": containing_id >= 0
        and containing_id in (left_id, right_id),
    }


def _sample_unstructured_profile_values(
    dataset,
    profile_points: np.ndarray,
    perpendicular_directions: np.ndarray,
    depth_centers: np.ndarray,
    *,
    hide_air_cells: bool = True,
):
    sampling_cache = _get_unstructured_sampling_cache(dataset)
    profile_count = int(profile_points.shape[0])
    depth_count = int(depth_centers.size)
    heatmap = np.full((depth_count, profile_count), np.nan, dtype=float)
    for depth_index, z_value in enumerate(depth_centers):
        for profile_index, (profile_point, normal) in enumerate(
            zip(profile_points, perpendicular_directions)
        ):
            point = np.array([profile_point[0], profile_point[1], z_value], dtype=float)
            sample = _sample_unstructured_profile_point(
                sampling_cache,
                point,
                normal,
                hide_air_cells=hide_air_cells,
            )
            heatmap[depth_index, profile_index] = float(sample["log10_rho"])
    return heatmap


def _build_unstructured_profile_heatmap_figure(
    *,
    heatmap_data: np.ndarray,
    profile_distances: np.ndarray,
    sample_distance: float,
    depth_edges: np.ndarray,
    station_distances: np.ndarray,
    ordered_profile_stations: list[StationData],
    is_manual_profile: bool,
    color_range,
    colorscale,
    equal_axis_scale: bool,
    status_name: str,
    depth_count_label: str,
    x_render_edges: np.ndarray | None = None,
    x_axis_range_override: list[float] | None = None,
    y_axis_range_override: list[float] | None = None,
    uirevision: str | None = None,
    compact_transport: bool = False,
    status_text: str | None = None,
):
    if x_render_edges is None:
        x_cell_centers = np.asarray(profile_distances, dtype=float)
        x_render_edges = _plotly_heatmap_edges_from_centers(
            x_cell_centers,
            float(sample_distance),
        )
    else:
        x_render_edges = np.asarray(x_render_edges, dtype=float)
    x_axis_range = x_axis_range_override or _profile_heatmap_x_axis_range(
        heatmap_data, x_render_edges, station_distances
    )

    finite_values = heatmap_data[np.isfinite(heatmap_data)]
    if color_range is not None:
        color_min = np.log10(float(color_range[0]))
        color_max = np.log10(float(color_range[1]))
    elif finite_values.size:
        color_min = float(np.min(finite_values))
        color_max = float(np.max(finite_values))
    else:
        color_min, color_max = 0.0, 4.0
    if compact_transport:
        plot_data = np.asarray(heatmap_data, dtype=np.float32)
        linear_text = None
        # Linear rho for the hover as a compact float32 array (strings would be
        # several times larger); "~r" keeps decimal notation from 0.01 to 1e5.
        hover_rho = np.power(np.float32(10.0), plot_data)
        hovertemplate = (
            "<b>\u0420\u0430\u0441\u0441\u0442\u043e\u044f\u043d\u0438\u0435:</b> %{x:.2f} \u043a\u043c<br>"
            "<b>\u0413\u043b\u0443\u0431\u0438\u043d\u0430:</b> %{y:.2f} \u043a\u043c<br>"
            "<b>\u03c1:</b> %{customdata:.3~r} \u041e\u043c\u00b7\u043c<extra></extra>"
        )
    else:
        plot_data = heatmap_data
        hover_rho = None
        linear_text = np.where(
            np.isnan(heatmap_data),
            "",
            np.char.mod("%g", 10**heatmap_data),
        )
        hovertemplate = (
            "<b>\u0420\u0430\u0441\u0441\u0442\u043e\u044f\u043d\u0438\u0435:</b> %{x:.2f} \u043a\u043c<br>"
            "<b>\u0413\u043b\u0443\u0431\u0438\u043d\u0430:</b> %{y:.2f} \u043a\u043c<br>"
            "<b>log10(\u03c1):</b> %{z:.2f}<br>"
            "<b>\u03c1:</b> %{text} \u041e\u043c\u00b7\u043c<extra></extra>"
        )

    fig = go.Figure(
        data=go.Heatmap(
            z=plot_data,
            x=x_render_edges,
            y=depth_edges,
            text=linear_text,
            customdata=hover_rho,
            colorscale=colorscale,
            xgap=0,
            ygap=0,
            zmin=color_min,
            zmax=color_max,
            colorbar={
                "title": f"{LABELS['rho']}<br><sub>   </sub>",
                "tickmode": "array",
                "tickvals": np.linspace(color_min, color_max, 6),
                "ticktext": [
                    f"{10**value:.0f}" if 10**value >= 1 else f"{10**value:.2f}"
                    for value in np.linspace(color_min, color_max, 6)
                ],
                "len": 0.7,
                "thickness": 15,
                "x": 1.02,
                "xanchor": "left",
            },
            hoverongaps=False,
            hovertemplate=hovertemplate,
        )
    )

    surface_depth = float(depth_edges[0])
    bottom_depth = float(depth_edges[-1])
    depth_span = max(abs(bottom_depth - surface_depth), 1e-6)
    marker_offset = min(max(depth_span * 0.025, 0.04), 0.18)
    xaxis_config = {
        "title": LABELS["distance"],
        "range": x_axis_range,
        "ticks": "outside",
        "showgrid": False,
        "linecolor": "black",
    }
    yaxis_config = {
        "title": "\u0413\u043b\u0443\u0431\u0438\u043d\u0430, \u043a\u043c",
        "range": y_axis_range_override
        or [bottom_depth, surface_depth - marker_offset * 1.8],
        "ticks": "outside",
        "showgrid": False,
        "mirror": True,
        "linecolor": "black",
    }
    if equal_axis_scale:
        xaxis_config.update(
            scaleanchor="y",
            scaleratio=1,
            constrain="domain",
            constraintoward="left",
        )
        yaxis_config.update(constrain="domain", constraintoward="top")
    fig.update_layout(
        xaxis=xaxis_config,
        yaxis=yaxis_config,
        uirevision=uirevision
        or _profile_heatmap_uirevision(x_render_edges, depth_edges, equal_axis_scale),
        autosize=True,
        margin={"l": 55, "r": 95, "t": 45, "b": 72},
        plot_bgcolor="white",
        paper_bgcolor="white",
    )
    _add_profile_station_markers(
        fig,
        heatmap_data=heatmap_data,
        x_cell_edges=x_render_edges,
        y_cell_edges=depth_edges,
        station_distances=station_distances,
        ordered_profile_stations=ordered_profile_stations,
    )

    status = status_text or (
        f"\u2705 {status_name} heatmap: {profile_distances.size} "
        f"\u0442\u043e\u0447\u0435\u043a \u043f\u0440\u043e\u0444\u0438\u043b\u044f, "
        f"{depth_edges.size - 1} {depth_count_label}, "
        f"{len(ordered_profile_stations)} пунктов МТЗ"
    )
    return fig, status


def _unstructured_raster_cache_key(
    *,
    dataset,
    mesh_name: str,
    profile_points_2d: np.ndarray,
    station_distances: np.ndarray,
    profile_axis: np.ndarray,
    is_manual_profile: bool,
    sample_distance: float | None,
    hide_air_cells: bool,
):
    return (
        _unstructured_dataset_cache_key(dataset),
        mesh_name,
        np.asarray(profile_points_2d, dtype=float).tobytes(),
        np.asarray(station_distances, dtype=float).tobytes(),
        np.asarray(profile_axis, dtype=float).tobytes(),
        bool(is_manual_profile),
        repr(sample_distance),
        bool(hide_air_cells),
    )


def _get_unstructured_profile_raster(
    *,
    dataset,
    mesh_name: str,
    profile_points_2d: np.ndarray,
    station_distances: np.ndarray,
    profile_axis: np.ndarray,
    is_manual_profile: bool,
    sample_distance: float | None,
    max_depth_auto: bool,
    max_depth: float | None,
    hide_air_cells: bool,
):
    global _unstructured_raster_cache

    default_depth = estimate_profile_heatmap_max_depth()
    plot_depth = default_depth if max_depth_auto else max_depth
    if (
        plot_depth is None
        or not np.isfinite(float(plot_depth))
        or float(plot_depth) <= 0.0
    ):
        raise ValueError(message_text("sections.depth_unknown", source_locale="en", mesh_name=mesh_name))
    plot_depth = float(plot_depth)

    raster_key = _unstructured_raster_cache_key(
        dataset=dataset,
        mesh_name=mesh_name,
        profile_points_2d=profile_points_2d,
        station_distances=station_distances,
        profile_axis=profile_axis,
        is_manual_profile=is_manual_profile,
        sample_distance=sample_distance,
        hide_air_cells=hide_air_cells,
    )
    with _unstructured_cache_lock:
        cache_matches = (
            _unstructured_raster_cache is not None
            and _unstructured_raster_cache[0] == raster_key
        )
        if cache_matches:
            raster_cache = _unstructured_raster_cache[1]
        else:
            if sample_distance is None:
                sample_distance = (
                    _tetrahedral_sample_distance(dataset)
                    if mesh_name == "Tetra"
                    else _hexahedral_sample_distance(dataset)
                )
            sample_distance = float(sample_distance)
            profile_length = float(
                np.sum(np.linalg.norm(np.diff(profile_points_2d, axis=0), axis=1))
            )
            top_z = _unstructured_earth_top_z(dataset)
            stable_depth = (
                float(default_depth)
                if default_depth is not None
                and np.isfinite(float(default_depth))
                and float(default_depth) > top_z
                else max(float(dataset.GetBounds()[5]), plot_depth)
            )
            sample_distance = _limit_unstructured_raster_step(
                sample_distance,
                profile_length,
                stable_depth - top_z,
            )

            profile_line_points, profile_distances = _sample_profile_polyline(
                profile_points_2d,
                sample_distance,
            )
            station_distances_plot = np.asarray(station_distances, dtype=float)
            profile_line_points, profile_distances = (
                _trim_manual_profile_samples_to_station_span(
                    profile_line_points,
                    profile_distances,
                    station_distances,
                    sample_distance,
                    is_manual_profile,
                )
            )
            if is_manual_profile and profile_distances.size > 0:
                distance_offset = float(profile_distances[0])
                profile_distances = profile_distances - distance_offset
                station_distances_plot = station_distances_plot - distance_offset
            perpendicular_directions = _local_perpendicular_directions(
                profile_line_points,
                profile_axis,
            )
            raster_cache = {
                "heatmap_data": np.empty((0, profile_line_points.shape[0]), dtype=float),
                "profile_points": profile_line_points,
                "profile_distances": profile_distances,
                "perpendicular_directions": perpendicular_directions,
                "sample_distance": sample_distance,
                "top_z": top_z,
                "station_distances": station_distances_plot,
            }
            _unstructured_raster_cache = (raster_key, raster_cache)

        sample_distance = float(raster_cache["sample_distance"])
        top_z = float(raster_cache["top_z"])
        vertical_span = plot_depth - top_z
        if vertical_span <= 0.0:
            raise ValueError(message_text("sections.depth_empty", source_locale="en", mesh_name=mesh_name))
        required_rows = max(int(np.ceil(vertical_span / sample_distance)), 1)
        heatmap_data = raster_cache["heatmap_data"]
        calculated_rows = int(heatmap_data.shape[0])
        if required_rows > calculated_rows:
            new_depth_indices = np.arange(calculated_rows, required_rows, dtype=float)
            new_depth_centers = top_z + (new_depth_indices + 0.5) * sample_distance
            new_rows = _sample_unstructured_profile_values(
                dataset,
                raster_cache["profile_points"],
                raster_cache["perpendicular_directions"],
                new_depth_centers,
                hide_air_cells=hide_air_cells,
            )
            heatmap_data = np.vstack((heatmap_data, new_rows))
            raster_cache["heatmap_data"] = heatmap_data

        heatmap_data = heatmap_data[:required_rows]
        depth_edges = top_z + np.arange(required_rows + 1, dtype=float) * sample_distance
        depth_edges[-1] = plot_depth
        populated_rows = np.flatnonzero(np.any(np.isfinite(heatmap_data), axis=1))
        if populated_rows.size and populated_rows[0] > 0:
            first_row = int(populated_rows[0])
            heatmap_data = heatmap_data[first_row:]
            depth_edges = depth_edges[first_row:]

        return (
            heatmap_data,
            raster_cache["profile_distances"],
            sample_distance,
            depth_edges,
            raster_cache["station_distances"],
        )


def _create_legacy_unstructured_profile_heatmap_plotly(
    *,
    station_dataset: MTDataset,
    sample_distance: float | None,
    max_depth_auto: bool,
    max_depth: float | None,
    color_range,
    colorscale,
    active_profile,
    hide_air_cells: bool,
    equal_axis_scale: bool,
):
    is_tetrahedral = _is_homogeneous_tetrahedral_grid(cache_dataset)
    mesh_name = "Tetra" if is_tetrahedral else "DHexa"
    cell_count = int(cache_dataset.GetNumberOfCells())

    if not is_tetrahedral:
        cells = vtk_to_numpy(cache_dataset.GetCells().GetData())
        if cells.size != cell_count * 9:
            raise ValueError(message_text("sections.hexa_cells", source_locale="en"))
        cells = cells.reshape((cell_count, 9))
        if not np.all(cells[:, 0] == 8):
            raise ValueError(message_text("sections.hexa_cells", source_locale="en"))

    resistivity_array = cache_dataset.GetCellData().GetArray("resistivity")
    if (
        resistivity_array is None
        or resistivity_array.GetNumberOfTuples() != cell_count
    ):
        raise ValueError(message_text("sections.typed_resistivity", source_locale="en", mesh_name=mesh_name))

    (
        ordered_profile_stations,
        profile_points_2d,
        station_distances,
        profile_axis,
        is_manual_profile,
    ) = _resolve_heatmap_profile_context(station_dataset, active_profile)
    if profile_points_2d.size == 0:
        raise ValueError(message_text("sections.profile_order", source_locale="en"))

    (
        heatmap_data,
        profile_distances,
        effective_sample_distance,
        depth_edges,
        station_distances_plot,
    ) = _get_unstructured_profile_raster(
        dataset=cache_dataset,
        mesh_name=mesh_name,
        profile_points_2d=profile_points_2d,
        station_distances=station_distances,
        profile_axis=profile_axis,
        is_manual_profile=is_manual_profile,
        sample_distance=sample_distance,
        max_depth_auto=max_depth_auto,
        max_depth=max_depth,
        hide_air_cells=hide_air_cells,
    )

    return _build_unstructured_profile_heatmap_figure(
        heatmap_data=heatmap_data,
        profile_distances=profile_distances,
        sample_distance=effective_sample_distance,
        depth_edges=depth_edges,
        station_distances=station_distances_plot,
        ordered_profile_stations=ordered_profile_stations,
        is_manual_profile=is_manual_profile,
        color_range=color_range,
        colorscale=colorscale,
        equal_axis_scale=equal_axis_scale,
        status_name=mesh_name,
        depth_count_label="\u0443\u0440\u043e\u0432\u043d\u0435\u0439 \u0433\u043b\u0443\u0431\u0438\u043d\u044b",
    )




def _profile_heatmap_viewport_from_relayout(relayout_data: Any) -> dict[str, Any] | None:
    if not isinstance(relayout_data, dict):
        return None

    viewport: dict[str, Any] = {}
    for axis_name, viewport_name in (("xaxis", "x"), ("yaxis", "y")):
        if relayout_data.get(f"{axis_name}.autorange") is True:
            viewport[viewport_name] = None
            continue
        direct_range = relayout_data.get(f"{axis_name}.range")
        if isinstance(direct_range, (list, tuple)) and len(direct_range) == 2:
            values = direct_range
        else:
            range_start = relayout_data.get(f"{axis_name}.range[0]")
            range_end = relayout_data.get(f"{axis_name}.range[1]")
            if range_start is None or range_end is None:
                continue
            values = (range_start, range_end)
        try:
            lower, upper = sorted(float(value) for value in values)
        except (TypeError, ValueError):
            continue
        if np.isfinite(lower) and np.isfinite(upper) and lower < upper:
            viewport[viewport_name] = (lower, upper)
    return viewport or None


def _canonical_profile_display_viewport(
    canonical,
    station_distances: np.ndarray,
    is_manual_profile: bool,
    plot_depth: float,
    viewport: dict[str, Any] | None,
) -> dict[str, Any]:
    profile_segments = np.diff(canonical.profile_vertices, axis=0)
    profile_length = float(np.sum(np.linalg.norm(profile_segments, axis=1)))
    s_start, s_end = 0.0, profile_length
    finite_station_distances = np.asarray(station_distances, dtype=float)
    finite_station_distances = finite_station_distances[
        np.isfinite(finite_station_distances)
    ]
    if is_manual_profile and finite_station_distances.size >= 2:
        station_start = float(np.min(finite_station_distances))
        station_end = float(np.max(finite_station_distances))
        if station_end > station_start:
            s_start = max(s_start, station_start)
            s_end = min(s_end, station_end)

    z_start = float(canonical.diagnostics["z_range"][0])
    z_end = float(plot_depth)
    if s_end <= s_start or z_end <= z_start:
        raise ValueError(message_text("sections.raster_window", source_locale="en"))

    raster_s_start, raster_s_end = s_start, s_end
    raster_z_start, raster_z_end = z_start, z_end
    if viewport is not None:
        x_range = viewport.get("x")
        if x_range is not None:
            raster_s_start = max(s_start, float(x_range[0]) + s_start)
            raster_s_end = min(s_end, float(x_range[1]) + s_start)
        y_range = viewport.get("y")
        if y_range is not None:
            raster_z_start = max(z_start, float(y_range[0]))
            raster_z_end = min(z_end, float(y_range[1]))
    if raster_s_end <= raster_s_start:
        raster_s_start, raster_s_end = s_start, s_end
    if raster_z_end <= raster_z_start:
        raster_z_start, raster_z_end = z_start, z_end

    zoomed = not (
        np.isclose(raster_s_start, s_start)
        and np.isclose(raster_s_end, s_end)
        and np.isclose(raster_z_start, z_start)
        and np.isclose(raster_z_end, z_end)
    )
    return {
        "full": (s_start, s_end, z_start, z_end),
        "raster": (raster_s_start, raster_s_end, raster_z_start, raster_z_end),
        "chainage_offset": s_start,
        "zoomed": zoomed,
    }


def _get_canonical_profile_display_raster(
    canonical,
    *,
    s_min: float,
    s_max: float,
    z_min: float,
    z_max: float,
    width_px: int,
    height_px: int,
    hide_air_cells: bool,
):
    global _canonical_display_raster_cache

    key = (
        id(canonical),
        float(s_min),
        float(s_max),
        float(z_min),
        float(z_max),
        int(width_px),
        int(height_px),
        bool(hide_air_cells),
    )
    with _unstructured_cache_lock:
        if (
            _canonical_display_raster_cache is not None
            and _canonical_display_raster_cache[0] == key
            and _canonical_display_raster_cache[1] is canonical
        ):
            logger.info(
                "Canonical profile display raster cache hit: %dx%d",
                width_px,
                height_px,
            )
            return _canonical_display_raster_cache[2]
        raster = _rasterize_canonical_profile_slice(
            canonical,
            s_min=s_min,
            s_max=s_max,
            z_min=z_min,
            z_max=z_max,
            width_px=width_px,
            height_px=height_px,
            hide_air_cells=hide_air_cells,
        )
        _canonical_display_raster_cache = (key, canonical, raster)
        logger.info(
            "Canonical profile display raster: %dx%d",
            width_px,
            height_px,
        )
        return raster


def _create_unstructured_profile_heatmap_plotly(
    *,
    station_dataset: MTDataset,
    sample_distance: float | None,
    max_depth_auto: bool,
    max_depth: float | None,
    color_range,
    colorscale,
    active_profile,
    hide_air_cells: bool,
    equal_axis_scale: bool,
    viewport: dict[str, Any] | None,
    raster_size: tuple[int, int] = SLICE_RASTER_DEFAULT_SIZE,
):
    if _USE_LEGACY_UNSTRUCTURED_PROFILE_FALLBACK:
        logger.warning(
            "Using legacy unstructured profile sampler: explicit fallback flag enabled"
        )
        return _create_legacy_unstructured_profile_heatmap_plotly(
            station_dataset=station_dataset,
            sample_distance=sample_distance,
            max_depth_auto=max_depth_auto,
            max_depth=max_depth,
            color_range=color_range,
            colorscale=colorscale,
            active_profile=active_profile,
            hide_air_cells=hide_air_cells,
            equal_axis_scale=equal_axis_scale,
        )

    # Retained for the public callback and explicit legacy fallback only.
    del sample_distance
    mesh_name = (
        "Tetra" if _is_homogeneous_tetrahedral_grid(cache_dataset) else "DHexa"
    )
    (
        ordered_profile_stations,
        profile_points_2d,
        station_distances,
        _profile_axis,
        is_manual_profile,
    ) = _resolve_heatmap_profile_context(station_dataset, active_profile)
    if profile_points_2d.size == 0:
        raise ValueError(message_text("sections.profile_order", source_locale="en"))
    # Co-located stations of the automatic profile give zero-length segments.
    distinct_vertices = np.concatenate(
        ([True], np.any(np.diff(profile_points_2d, axis=0) != 0.0, axis=1))
    )
    profile_points_2d = profile_points_2d[distinct_vertices]

    default_depth = estimate_profile_heatmap_max_depth()
    plot_depth = default_depth if max_depth_auto else max_depth
    if (
        plot_depth is None
        or not np.isfinite(float(plot_depth))
        or float(plot_depth) <= 0.0
    ):
        raise ValueError(message_text("sections.depth_unknown", source_locale="en", mesh_name=mesh_name))

    canonical = _get_unstructured_canonical_profile_slice(
        cache_dataset, profile_points_2d
    )
    display_viewport = _canonical_profile_display_viewport(
        canonical,
        station_distances,
        is_manual_profile,
        float(plot_depth),
        viewport,
    )
    s_min, s_max, z_min, z_max = display_viewport["raster"]
    raster_width, raster_height = raster_size
    raster = _get_canonical_profile_display_raster(
        canonical,
        s_min=s_min,
        s_max=s_max,
        z_min=z_min,
        z_max=z_max,
        width_px=raster_width,
        height_px=raster_height,
        hide_air_cells=hide_air_cells,
    )
    chainage_offset = float(display_viewport["chainage_offset"])
    display_edges = raster.chainage_edges - chainage_offset
    display_stations = np.asarray(station_distances, dtype=float) - chainage_offset
    display_centers = 0.5 * (display_edges[:-1] + display_edges[1:])
    full_s_min, full_s_max, full_z_min, full_z_max = display_viewport["full"]
    stable_uirevision = _profile_heatmap_uirevision(
        np.asarray([0.0, full_s_max - full_s_min]),
        np.asarray([full_z_min, full_z_max]),
        equal_axis_scale,
    )
    x_axis_range = None
    y_axis_range = None
    if display_viewport["zoomed"]:
        x_axis_range = [float(display_edges[0]), float(display_edges[-1])]
        y_axis_range = [float(raster.depth_edges[-1]), float(raster.depth_edges[0])]

    logger.info(
        "Canonical profile cache: %d source cells / %d fragments",
        canonical.diagnostics["distinct_source_cells"],
        canonical.fragment_count,
    )
    status = (
        f"\u2705 canonical cell-driven slice: "
        f"{canonical.diagnostics['distinct_source_cells']} source cells / "
        f"{canonical.fragment_count} fragments, display "
        f"{raster_width}\u00d7{raster_height}"
    )
    return _build_unstructured_profile_heatmap_figure(
        heatmap_data=raster.log10_rho,
        profile_distances=display_centers,
        sample_distance=(s_max - s_min) / raster_width,
        depth_edges=raster.depth_edges,
        station_distances=display_stations,
        ordered_profile_stations=ordered_profile_stations,
        is_manual_profile=is_manual_profile,
        color_range=color_range,
        colorscale=colorscale,
        equal_axis_scale=equal_axis_scale,
        status_name=mesh_name,
        depth_count_label="\u043f\u0438\u043a\u0441\u0435\u043b\u0435\u0439",
        x_render_edges=display_edges,
        x_axis_range_override=x_axis_range,
        y_axis_range_override=y_axis_range,
        uirevision=stable_uirevision,
        compact_transport=True,
        status_text=status,
    )


def create_profile_heatmap_plotly(
    sample_distance=None,
    max_depth_auto=True,
    max_depth=None,
    color_range=None,
    colorscale=None,
    active_profile=None,
    hide_air_cells=False,
    equal_axis_scale=True,
    viewport=None,
    raster_size=None,
    font_size=None,
    font_family=None,
    legend_layout=None,
    station_size=None,
    show_direction=True,
    direction_left=None,
    direction_right=None,
    colorbar_length=None,
    vertical_exaggeration=SLICE_VERTICAL_EXAGGERATION_DEFAULT,
    section_height=None,
):
    """Section figure; ``equal_axis_scale`` keeps the V:H ratio ``vertical_exaggeration``.

    ``layout.meta["sliceFit"]`` drives assets/slice_figure_fit.js, which sizes
    the figure in the browser to the section's proportions. An empty (None)
    bound of ``color_range`` is taken from the section values, rounded outward;
    ``layout.meta["autoColorRange"]`` then holds that rounded data range.
    """
    color_min, color_max = color_range if color_range is not None else (None, None)
    auto_color = color_min is None or color_max is None
    fig, status = _create_profile_heatmap_figure(
        sample_distance=sample_distance,
        max_depth_auto=max_depth_auto,
        max_depth=max_depth,
        color_range=None if auto_color else [color_min, color_max],
        colorscale=colorscale,
        active_profile=active_profile,
        hide_air_cells=hide_air_cells,
        equal_axis_scale=equal_axis_scale,
        viewport=viewport,
        raster_size=raster_size,
    )
    auto_range = None
    if fig is not None and auto_color:
        auto_range = _rounded_section_color_range(fig.data[0].z)
        if auto_range is not None:
            low = auto_range[0] if color_min is None else float(color_min)
            high = auto_range[1] if color_max is None else float(color_max)
            if not 0.0 < low < high:
                low, high = auto_range
            # The colorbar ticks (styling below) follow zmin / zmax.
            fig.data[0].update(zmin=float(np.log10(low)), zmax=float(np.log10(high)))
    if fig is not None:
        style = normalize_slice_style(
            font_size, font_family, legend_layout, station_size, colorbar_length
        )
        end_labels = _heatmap_profile_end_labels(
            active_profile, show_direction, direction_left, direction_right
        )
        annotation_start = len(fig.layout.annotations)
        _style_profile_heatmap_figure(
            fig,
            **style,
            end_labels=end_labels,
        )
        from mtvis.slice_i18n import bind_slice_text

        bind_slice_text(fig, end_labels, (direction_left, direction_right), annotation_start)
        exaggeration = None
        if equal_axis_scale:
            exaggeration = (
                _optional_clamped_float(vertical_exaggeration, SLICE_VERTICAL_EXAGGERATION_RANGE)
                or SLICE_VERTICAL_EXAGGERATION_DEFAULT
            )
            # One km along x spans 1/exaggeration of the pixels of one km in depth.
            fig.update_xaxes(scaleratio=1.0 / exaggeration)
        height = _optional_clamped_float(section_height, SLICE_SECTION_HEIGHT_RANGE)
        fig.update_layout(
            meta={
                **dict(fig.layout.meta or {}),
                # stretch: requested V:H (None = fill the panel); the browser may
                # draw another one to keep the section >= 80 px on each side.
                "sliceFit": {
                    "plotHeight": None if height is None else int(round(height)),
                    "stretch": exaggeration,
                    "colorbarLength": style["colorbar_length"],
                },
                "autoColorRange": None if auto_range is None else list(auto_range),
            }
        )
    return fig, status


def _round_to_one_digit(value: float, up: bool) -> float:
    """``value`` rounded down (or up) to one significant digit: 3.7 -> 3, 2345 -> 3000."""
    exponent = 10.0 ** np.floor(np.log10(value))
    mantissa = value / exponent
    # The tolerance keeps exact values (3.0, 1000) from moving a step.
    digit = np.ceil(mantissa - 1e-9) if up else np.floor(mantissa + 1e-9)
    return float(f"{digit * exponent:.12g}")  # 0.30000000000000004 -> 0.3


def _rounded_section_color_range(log10_values) -> tuple[float, float] | None:
    """Resistivity range of a section (``log10_values`` = log10 rho), rounded outward."""
    values = np.asarray(log10_values, dtype=float)
    values = values[np.isfinite(values)]
    if values.size == 0:
        return None
    low = _round_to_one_digit(float(10.0 ** values.min()), up=False)
    high = _round_to_one_digit(float(10.0 ** values.max()), up=True)
    if not low < high:
        high = _round_to_one_digit(high * 1.5, up=True)
    return low, high


def _create_profile_heatmap_figure(
    sample_distance=None,
    max_depth_auto=True,
    max_depth=None,
    color_range=None,
    colorscale=None,
    active_profile=None,
    hide_air_cells=False,
    equal_axis_scale=True,
    viewport=None,
    raster_size=None,
):
    """
    Создает heatmap со среднии значенияи ячеек вдоль профиля
    X-ось = реальные X-координаты в км, Y-ось = глубина
    """

    if cache_dataset is None:
        return None, message_text("p1.slice.no_model")

    station_dataset = (
        obs_data if obs_data is not None and len(obs_data.stations) > 0 else model_data
    )
    if (
        station_dataset is not None
        and station_dataset.metadata.get("source_format") == "FEMTIC_result_csv"
    ):
        return None, message_text("p1.slice.observe")
    if station_dataset is None or len(station_dataset.stations) == 0:
        return None, message_text("p1.slice.profile")

    if colorscale is None:
        colorscale = JET_COLORMAP

    try:
        if cache_dataset.IsA("vtkUnstructuredGrid"):
            return _create_unstructured_profile_heatmap_plotly(
                station_dataset=station_dataset,
                sample_distance=sample_distance,
                max_depth_auto=max_depth_auto,
                max_depth=max_depth,
                color_range=color_range,
                colorscale=colorscale,
                active_profile=active_profile,
                hide_air_cells=hide_air_cells,
                equal_axis_scale=equal_axis_scale,
                viewport=_profile_heatmap_viewport_from_relayout(viewport),
                raster_size=normalize_slice_raster_size(*(raster_size or (None, None))),
            )

        dims = cache_dataset.GetDimensions()
        logger.info(f"Размеры модели: {dims}")

        x_coords = np.array(
            [cache_dataset.GetXCoordinates().GetValue(i) for i in range(dims[0])]
        )
        y_coords = np.array(
            [cache_dataset.GetYCoordinates().GetValue(i) for i in range(dims[1])]
        )
        z_coords = np.array(
            [cache_dataset.GetZCoordinates().GetValue(i) for i in range(dims[2])]
        )

        if sample_distance is None:
            cell_size_x = np.min(np.diff(x_coords))
            cell_size_y = np.min(np.diff(y_coords))
            sample_distance = min(cell_size_x, cell_size_y) * 0.5

        logger.info(f"Расстояние выборки: {sample_distance:.3f} км")

        resistivity_array = cache_dataset.GetCellData().GetScalars("resistivity")
        if resistivity_array is None:
            resistivity_array = cache_dataset.GetCellData().GetScalars()
            if resistivity_array is None:
                resistivity_array = cache_dataset.GetPointData().GetScalars()

        if resistivity_array is None:
            return None, message_text("p1.slice.resistivity")

        resistivity_data = np.array(
            [
                resistivity_array.GetValue(i)
                for i in range(resistivity_array.GetNumberOfTuples())
            ]
        )

        n_cells_x, n_cells_y, n_cells_z = dims[0] - 1, dims[1] - 1, dims[2] - 1
        resistivity_3d = resistivity_data.reshape(n_cells_z, n_cells_y, n_cells_x)
        z_coords, z_cell_indices = _profile_depth_axis_from_z_coords(z_coords)
        if z_cell_indices.size:
            resistivity_3d = resistivity_3d[z_cell_indices, :, :]
        air_mask = _build_top_connected_air_mask_from_model(resistivity_3d)
        if air_mask is None:
            air_mask = np.zeros(resistivity_3d.shape, dtype=bool)

        z_coords_work = z_coords.copy()
        if max_depth_auto or max_depth:
            plot_depth = (
                _default_core_max_depth(x_coords, y_coords, z_coords)
                if max_depth_auto
                else max_depth
            )
            if plot_depth is None:
                plot_depth = np.mean(z_coords)
            deeper_indices = np.where(z_coords > plot_depth)[0]
            if len(deeper_indices) > 0:
                max_depth_idx = deeper_indices[0]
                z_coords_work = z_coords[: max_depth_idx + 1]
                resistivity_3d = resistivity_3d[:max_depth_idx, :, :]
                air_mask = air_mask[:max_depth_idx, :, :]
                logger.info(f"Автоматическая глубина: до {z_coords_work[-1]:.1f} км")

        (
            ordered_profile_stations,
            profile_points_2d,
            station_distances,
            profile_axis,
            is_manual_profile,
        ) = _resolve_heatmap_profile_context(station_dataset, active_profile)
        if profile_points_2d.size == 0:
            return None, message_text("p1.slice.order")

        logger.info(
            f"Профиль: от ({profile_points_2d[0,0]:.1f}, {profile_points_2d[0,1]:.1f}) до ({profile_points_2d[-1,0]:.1f}, {profile_points_2d[-1,1]:.1f})"
        )
        station_distances_plot = np.asarray(station_distances, dtype=float)
        profile_cells = _rectilinear_profile_columns(
            profile_points_2d,
            x_coords,
            y_coords,
        )
        profile_cells, distance_offset = _trim_rectilinear_profile_columns(
            profile_cells,
            station_distances,
            sample_distance,
            is_manual_profile,
        )
        if is_manual_profile:
            station_distances_plot = station_distances_plot - distance_offset

        if not profile_cells:
            return None, message_text("p1.slice.cells")

        for cell in profile_cells:
            cell["sampling_geometry"] = _rectilinear_ray_geometry(
                cell["point"],
                cell["normal"],
                x_coords,
                y_coords,
            )

        num_depth_levels = min(len(z_coords_work) - 1, resistivity_3d.shape[0])

        heatmap_data = np.full((num_depth_levels, len(profile_cells)), np.nan)

        logger.info(
            f"Создание heatmap атрицы: {num_depth_levels} × {len(profile_cells)}"
        )

        for z_idx in range(num_depth_levels):
            z_depth = z_coords_work[z_idx]

            if z_idx % 10 == 0:
                logger.info(f"Слой {z_idx+1}: глубина {z_depth:.1f} км")

            resistivity_slice = resistivity_3d[z_idx, :, :]
            resistivity_flat = np.asarray(resistivity_slice, dtype=float).ravel()
            air_flat = np.asarray(air_mask[z_idx], dtype=bool).ravel()
            valid_flat = (
                np.isfinite(resistivity_flat)
                & (resistivity_flat > 0.0)
                & ~air_flat
            )

            for i, cell in enumerate(profile_cells):
                result = _select_profile_cell_values(
                    cell["sampling_geometry"],
                    resistivity_flat,
                    valid_flat,
                    air_flat,
                    hide_air_cells=hide_air_cells,
                )
                heatmap_data[z_idx, i] = float(result["log10_rho"])

        x_cell_edges = np.array(
            [float(profile_cells[0]["distance_start"])]
            + [float(cell["distance_end"]) for cell in profile_cells],
            dtype=float,
        )
        y_cell_edges = z_coords_work
        x_axis_range = _profile_heatmap_x_axis_range(
            heatmap_data,
            x_cell_edges,
            station_distances_plot,
        )

        logger.info(
            f"Ось расстояния: {len(x_cell_edges)} границ от {x_cell_edges[0]:.2f} до {x_cell_edges[-1]:.2f} км"
        )

        linear_data_text = np.where(
            np.isnan(heatmap_data), "", np.char.mod("%g", 10**heatmap_data)
        )

        valid_data = heatmap_data[~np.isnan(heatmap_data)]
        if len(valid_data) > 0:
            data_min = np.min(valid_data)
            data_max = np.max(valid_data)

            if color_range is not None:
                zmin = np.log10(color_range[0])
                zmax = np.log10(color_range[1])
            else:
                zmin = data_min
                zmax = data_max

        else:
            zmin = 0 if zmin is None else zmin
            zmax = 4 if zmax is None else zmax
            logger.info("⚠ Нет валидных данных, используются значения по уолчанию")

        logger.info(f"Шкала heatmap: {np.min(heatmap_data)} - {np.max(heatmap_data)}")

        fig = go.Figure(
            data=go.Heatmap(
                z=heatmap_data,
                x=x_cell_edges,
                y=y_cell_edges,
                text=linear_data_text,
                colorscale=colorscale,
                xgap=0,
                ygap=0,
                zmin=zmin,
                zmax=zmax,
                colorbar=dict(
                    title=f"{LABELS['rho']}<br><sub>   </sub>",
                    title_font_size=20,
                    orientation="v",
                    tickmode="array",
                    tickvals=np.linspace(zmin, zmax, 6),
                    ticktext=[
                        f"{10**val:.0f}" if 10**val >= 1 else f"{10**val:.2f}"
                        for val in np.linspace(zmin, zmax, 6)
                    ],
                    tickfont_size=20,
                    len=0.7,
                    thickness=15,
                    outlinewidth=0.75,
                    outlinecolor="rgba(50,50,50,1)",
                    x=1.02,
                    xanchor="left",
                ),
                hoverongaps=False,
                hovertemplate="<b>Расстояние:</b> %{x:.2f} км<br>"
                + "<b>Глубина:</b> %{y:.2f} км<br>"
                + "<b>log10(ρ):</b> %{z:.2f}<br>"
                + "<b>ρ:</b> %{text} Ом·м<extra></extra>",
            )
        )

        section_2d_font_size = 15
        surface_depth = float(y_cell_edges[0])
        bottom_depth = float(y_cell_edges[-1])
        depth_span = max(abs(bottom_depth - surface_depth), 1e-6)
        station_marker_offset = min(max(depth_span * 0.025, 0.04), 0.18)
        y_axis_top = surface_depth - station_marker_offset * 1.8
        station_x_coords = np.asarray(station_distances_plot, dtype=float)
        station_names = [str(station.name) for station in ordered_profile_stations]

        xaxis_config = dict(
            title=LABELS["distance"],
            title_font_size=section_2d_font_size,
            side="bottom",
            range=x_axis_range,
            tickmode="auto",
            ticks="outside",
            tickfont_size=section_2d_font_size,
            nticks=10,
            showgrid=False,
            gridcolor="rgba(255,255,255,0.3)",
            linecolor="rgba(0,0,0,1)",
        )
        yaxis_config = dict(
            title="Глубина, км",
            title_font_size=section_2d_font_size,
            side="left",
            range=[bottom_depth, y_axis_top],
            tickmode="auto",
            ticks="outside",
            tickfont_size=section_2d_font_size,
            nticks=10,
            showgrid=False,
            gridcolor="rgba(255,255,255,0.3)",
            mirror=True,
            linecolor="rgba(0,0,0,1)",
        )
        if equal_axis_scale:
            xaxis_config.update(
                scaleanchor="y",
                scaleratio=1,
                constrain="domain",
                constraintoward="left",
            )
            yaxis_config.update(
                constrain="domain",
                constraintoward="top",
            )

        fig.update_layout(
            xaxis=xaxis_config,
            yaxis=yaxis_config,
            uirevision=_profile_heatmap_uirevision(
                x_cell_edges,
                y_cell_edges,
                equal_axis_scale,
            ),
            autosize=True,
            margin=dict(l=55, r=95, t=45, b=72),
            plot_bgcolor="white",
            paper_bgcolor="white",
            legend=dict(
                x=1.01,
                y=0.95,
                xanchor="left",
                yanchor="top",
                font_size=section_2d_font_size,
            ),
        )

        if station_x_coords.size and station_names:
            logger.info("Station positions on profile axis:")
            for i, x_coord in enumerate(station_x_coords):
                logger.info("Station %s: distance = %.1f km", i, x_coord)

        _add_profile_station_markers(
            fig,
            heatmap_data=heatmap_data,
            x_cell_edges=x_cell_edges,
            y_cell_edges=y_cell_edges,
            station_distances=station_x_coords,
            ordered_profile_stations=ordered_profile_stations,
        )

        if is_manual_profile:
            status_msg = (
                f"✅ Создан heatmap из {len(profile_cells)} ячеек вдоль выбранного профиля; "
                f"пунктов МТЗ в коридоре: {len(ordered_profile_stations)}"
            )
        else:
            status_msg = f"✅ Создан heatmap из {len(profile_cells)} ячеек реального размера для {len(station_dataset.stations)} пунктов МТЗ"
        logger.info(status_msg)

        return fig, status_msg

    except Exception as e:
        import traceback

        error_msg = message_text("p1.slice.build_error", error=e)
        logger.error(error_msg)
        traceback.print_exc()
        return None, error_msg


def create_profile_pseudo_section_plotly(points_data: MTDataset, param: str):
    periods = points_data.stations[0].periods

    coords = points_data.coordinates[:, :2]
    delta_coords = coords[1:] - coords[:-1]
    distances = np.linalg.norm(delta_coords, axis=1)
    cumulative_distances = np.cumsum(distances)

    final_distances = np.insert(cumulative_distances, 0, 0.0)

    if param == "rhoxy":
        data = [station.get_rho_xy(True) for station in points_data.stations]
    elif param == "rhoyx":
        data = [station.get_rho_yx(True) for station in points_data.stations]
    elif param == "phxy":
        data = [station.get_phase_xy() for station in points_data.stations]
    elif param == "phyx":
        data = [station.get_phase_yx() for station in points_data.stations]
    else:
        data = MTDataset()
    pseudo_section_values = np.stack(data, axis=1)
    zmin = np.min(pseudo_section_values)
    zmax = np.max(pseudo_section_values)
    tick_len = (zmax - zmin) / 5

    linear_data_text = np.where(
        np.isnan(pseudo_section_values),
        "",
        np.char.mod("%g", 10**pseudo_section_values),
    )

    logger.info(final_distances)

    fig = go.Figure(
        data=go.Heatmap(
            z=pseudo_section_values,
            x=final_distances,
            y=periods,
            text=linear_data_text,
            colorscale="RdBu",
            xgap=0,
            ygap=0,
            colorbar=dict(
                title="log10(ρ) [Ω·m]",
                orientation="v",
                tickmode="linear",
                dtick=round(tick_len * 0.8, 1),
                tick0=round(zmin + tick_len * 0.2, 1),
                len=0.8,
                thickness=15,
                x=1.02,
                xanchor="left",
            ),
            hoverongaps=False,
            hovertemplate="<b>X-координата:</b> %{x:.2f} км<br>"
            + "<b>Период:</b> %{y:%g} c<br>"
            + "<b>log10(ρ):</b> %{z:.2f}<br>"
            + "<b>ρ:</b> %{text} Ом·м<extra></extra>",
        )
    )

    fig.add_trace(
        go.Scatter(
            x=final_distances,
            y=[min(periods)] * len(final_distances),
            mode="markers",
            marker=dict(
                symbol="arrow-down",
                size=12,
                color="black",
                line=dict(width=2, color="white"),
                standoff=0,
            ),
            name="Пункты МТЗ",
            hovertemplate="<b>Пункт МТЗ %{pointNumber}</b><br>"
            + "<b>Расстояние:</b> %{x:.2f} км<extra></extra>",
            showlegend=True,
        )
    )

    fig.update_layout(
        title=dict(text=f"RhoXY", x=0.5, font=dict(size=16)),
        xaxis=dict(
            title="X (км)",
            side="bottom",
            range=[final_distances[0], final_distances[-1]],
            tickmode="auto",
            nticks=10,
            showgrid=True,
            gridcolor="rgba(255,255,255,0.3)",
            automargin=False,
        ),
        yaxis=dict(
            title="Период, с",
            side="left",
            autorange="reversed",
            type="log",
            range=[periods[-1], periods[0]],
            tickmode="auto",
            nticks=8,
            showgrid=True,
            gridcolor="rgba(255,255,255,0.3)",
            automargin=False,
            rangemode="normal",
        ),
        height=700,
        margin=dict(l=80, r=100, t=80, b=80),
        plot_bgcolor="white",
        paper_bgcolor="white",
    )

    status_msg = f"✅ Создан heatmap"
    logger.info(status_msg)

    return fig, status_msg


# Pseudosections: the figure is laid out in px from the font size (gaps, label
# columns, colorbars), so its proportions do not depend on the panel size.
PSEUDO_FONT_SIZE_DEFAULT = 16
PSEUDO_TITLE_FONT_SIZE_DEFAULT = 20
PSEUDO_FONT_SIZE_RANGE = (8, 40)
# Figure size in px; empty = the figure fills the window. The panels (one
# pseudosection each) get what remains after labels, colorbars and gaps.
PSEUDO_FIGURE_WIDTH_RANGE = (300, 8000)
PSEUDO_FIGURE_HEIGHT_RANGE = (200, 8000)
PSEUDO_PANEL_MIN_SIZE = (80, 50)
PSEUDO_PANEL_FALLBACK_SIZE = (320, 150)
# Colour scales (names from color_scales.SCALES, invert flag) as in the
# previous fixed look; φ and Δφ run reversed to ρ and Δlg ρ.
PSEUDO_COLORSCALE_DEFAULTS = {
    "rho": ("Rainbow", True),
    "phase": ("Rainbow", False),
    "residual": ("Blue-White-Red", False),
}


def normalize_pseudo_section_style(
    font_family: Any = None,
    font_size: Any = None,
    title_font_size: Any = None,
    figure_width: Any = None,
    figure_height: Any = None,
) -> dict[str, Any]:
    """Pseudosection look from the UI fields: defaults for empty values, sizes clamped."""
    return {
        "font_family": font_family
        if isinstance(font_family, str) and font_family.strip()
        else SLICE_FONT_FAMILY_DEFAULT,
        "font_size": _clamped_int(font_size, PSEUDO_FONT_SIZE_DEFAULT, PSEUDO_FONT_SIZE_RANGE),
        "title_font_size": _clamped_int(
            title_font_size, PSEUDO_TITLE_FONT_SIZE_DEFAULT, PSEUDO_FONT_SIZE_RANGE
        ),
        "figure_width": _optional_clamped_float(figure_width, PSEUDO_FIGURE_WIDTH_RANGE),
        "figure_height": _optional_clamped_float(figure_height, PSEUDO_FIGURE_HEIGHT_RANGE),
    }


# Character widths in em of Segoe UI / Arial-like fonts.
_NARROW_CHARS = set(".,:;'|!iIlj1()[] ")


def _pseudo_text_width(text: str, size: float, bold: bool = False) -> float:
    """Rough width of a label in px from per-character widths; sub/sup at 0.7."""
    def _em(chars: str) -> float:
        return sum(
            0.3 if char in _NARROW_CHARS else 0.56 if char.isdigit() else 0.62
            for char in chars
        )

    small = "".join(re.findall(r"<su[bp]>(.*?)</su[bp]>", text))
    plain = re.sub(r"<[^>]+>", "", text)
    return (1.08 if bold else 1.0) * size * (_em(plain) - 0.3 * _em(small))


def _nice_linear_ticks(low: float, high: float, target: int = 5) -> tuple[list[float], list[str]]:
    """Round ticks (1, 2, 2.5, 5 x 10^k steps) in [low, high] and their labels."""
    low, high = float(low), float(high)
    if not (np.isfinite(low) and np.isfinite(high)) or high <= low:
        return [low], [f"{low:g}".replace("-", "−")]
    raw_step = (high - low) / target
    magnitude = 10.0 ** np.floor(np.log10(raw_step))
    step = next(m * magnitude for m in (1.0, 2.0, 2.5, 5.0, 10.0) if m * magnitude >= raw_step * 0.999)
    decimals = max(0, -int(np.floor(np.log10(step) + 1e-9)))
    if not np.isclose(round(step, decimals), step):
        decimals += 1
    values = np.arange(np.ceil(low / step - 1e-9), np.floor(high / step + 1e-9) + 1) * step
    values = [0.0 if abs(value) < step * 1e-9 else float(value) for value in values]
    return values, [f"{value:.{decimals}f}".replace("-", "−") for value in values]


def create_multiple_pseudo_sections_plotly(
    model_data: MTDataset,
    obs_data: MTDataset,
    params_list: list,
    color_ranges: dict,
    rms_data: dict = None,
    active_profile: Any = None,
    show_direction: bool = True,
    direction_left: str | None = None,
    direction_right: str | None = None,
    font_family: str | None = None,
    font_size: Any = None,
    title_font_size: Any = None,
    figure_width: Any = None,
    figure_height: Any = None,
    container_width: Any = None,
    container_height: Any = None,
    rho_colorscale: Any = None,
    phase_colorscale: Any = None,
    residual_colorscale: Any = None,
):
    """
    Создает несколько heatmap в одном графике с subplot.

    Figure size None = fill ``container_width`` / ``container_height`` (px).
    Colour scales None = the default look (Δφ always runs reversed to Δlg ρ).

    Args:
        points_data: MT-данные.
        params_list: список параметров ["rhoxy", "rhoyx", "phxy", "phyx"].

    Returns:
        fig: Plotly figure с множественными subplot.
        status_msg: статус операции.
    """

    if not params_list:
        return None, message_text("p1.pseudo.parameters")

    try:

        (
            ordered_model_stations,
            ordered_obs_stations,
            coords,
            final_distances,
            profile_axis,
            is_manual_profile,
            match_result,
        ) = _resolve_aligned_profile_context(model_data, obs_data, active_profile)
        match_errors = _station_match_error_messages(match_result)
        if match_errors:
            return None, join_messages(match_errors)
        diagnostic_messages = _station_match_status_messages(match_result)
        if (
            not ordered_model_stations
            or not ordered_obs_stations
            or coords.size == 0
            or final_distances.size == 0
        ):
            return None, message_text("p1.pseudo.align")

        periods = _selected_periods_for_pseudo_sections(
            ordered_model_stations,
            ordered_obs_stations,
        )
        if periods.size == 0:
            return None, message_text("p1.pseudo.periods")
        rms_data = _build_rms_data_for_station_pairs(
            ordered_model_stations,
            ordered_obs_stations,
            rms_data,
        )
        x_axis_range = _profile_axis_range(final_distances, fallback_step=1.0)
        end_labels = _section_end_labels(
            _normalize_active_profile(active_profile)[0] if is_manual_profile else coords,
            is_manual_profile,
            show_direction,
            direction_left,
            direction_right,
        )
        start_label, end_label = end_labels or ("", "")
        station_names = [
            str(station.name)
            for station in (ordered_obs_stations or ordered_model_stations)
            if station is not None
        ]

        rho_xy_model = _aligned_component_matrix(
            ordered_model_stations,
            Component.ZXY,
            periods,
            "rho_log",
        )
        rho_yx_model = _aligned_component_matrix(
            ordered_model_stations,
            Component.ZYX,
            periods,
            "rho_log",
        )
        ph_xy_model = _aligned_component_matrix(
            ordered_model_stations,
            Component.ZXY,
            periods,
            "phase",
        )
        ph_yx_model = _aligned_component_matrix(
            ordered_model_stations,
            Component.ZYX,
            periods,
            "phase",
        )
        rho_xy_obs = _aligned_component_matrix(
            ordered_obs_stations,
            Component.ZXY,
            periods,
            "rho_log",
        )
        rho_yx_obs = _aligned_component_matrix(
            ordered_obs_stations,
            Component.ZYX,
            periods,
            "rho_log",
        )
        ph_xy_obs = _aligned_component_matrix(
            ordered_obs_stations,
            Component.ZXY,
            periods,
            "phase",
        )
        ph_yx_obs = _aligned_component_matrix(
            ordered_obs_stations,
            Component.ZYX,
            periods,
            "phase",
        )
        rho_xy_diff = np.subtract(rho_xy_obs, rho_xy_model)
        rho_yx_diff = np.subtract(rho_yx_obs, rho_yx_model)
        ph_xy_diff = np.subtract(ph_xy_obs, ph_xy_model)
        ph_yx_diff = np.subtract(ph_yx_obs, ph_yx_model)

        style = normalize_pseudo_section_style(
            font_family, font_size, title_font_size, figure_width, figure_height
        )
        f = style["font_size"]
        h = style["title_font_size"]
        show_rms = rms_data is not None
        rows = 5 if show_rms else 4
        cols = 2 if show_rms else 3

        # All sizes in px and derived from the font size, so that the figure
        # keeps its proportions for any panel size and number of stations.
        line = 1.3 * f
        tick_len = max(3, round(0.3 * f))
        label_pad = 4
        gap = max(6, round(0.75 * f))
        pad = max(6, round(0.5 * f))
        text_gap = max(4, round(0.35 * f))
        cb_thick = max(8, round(0.7 * f))

        rho_cs = rho_colorscale or JET_COLORMAP
        phase_cs, phase_rev = (phase_colorscale, False) if phase_colorscale else (JET_COLORMAP, True)
        diff_cs, diff_rev = (
            (residual_colorscale, False) if residual_colorscale else (RDBL_COLORMAP, True)
        )
        quantities = {
            "rho": (_finite_min_max(rho_xy_model, rho_yx_model, rho_xy_obs, rho_yx_obs), rho_cs, False, LABELS["rho_app"]),
            "phase": (_finite_min_max(ph_xy_model, ph_yx_model, ph_xy_obs, ph_yx_obs), phase_cs, phase_rev, "φ, °"),
            "rho_diff": (_finite_min_max(rho_xy_diff, rho_yx_diff), diff_cs, diff_rev, LABELS.get("rho_diff", "Δlg ρ")),
            "phase_diff": (_finite_min_max(ph_xy_diff, ph_yx_diff), diff_cs, not diff_rev, LABELS.get("phase_diff", "Δφ, °")),
        }
        color_axes = {}
        for kind, ((zmin, zmax), colorscale, reverse, title) in quantities.items():
            user_range = color_ranges.get(kind)
            if user_range is not None:
                low, high = (float(value) for value in user_range)
                if kind != "rho":
                    zmin, zmax = low, high
                elif low > 0.0 and high > 0.0:
                    zmin, zmax = float(np.log10(low)), float(np.log10(high))
            elif kind == "rho":
                # As in the 2D section: 3.7..2345 -> 3..3000, round end labels.
                rounded = _rounded_section_color_range([zmin, zmax])
                if rounded is not None:
                    zmin, zmax = float(np.log10(rounded[0])), float(np.log10(rounded[1]))
            if kind == "rho":
                values = _nice_resistivity_colorbar_ticks(10.0**zmin, 10.0**zmax)
                tick_vals = [float(np.log10(value)) for value in values]
                tick_text = [_format_resistivity_tick(value) for value in values]
            else:
                tick_vals, tick_text = _nice_linear_ticks(zmin, zmax)
            color_axes[kind] = {
                "zmin": zmin,
                "zmax": zmax,
                "colorscale": colorscale,
                "reverse": reverse,
                "title": title,
                "tick_vals": tick_vals,
                "tick_text": tick_text,
            }

        matrices = {
            "rhoxy_o": rho_xy_obs,
            "rhoxy_m": rho_xy_model,
            "rhoxy_diff": rho_xy_diff,
            "rhoyx_o": rho_yx_obs,
            "rhoyx_m": rho_yx_model,
            "rhoyx_diff": rho_yx_diff,
            "phxy_o": ph_xy_obs,
            "phxy_m": ph_xy_model,
            "phxy_diff": ph_xy_diff,
            "phyx_o": ph_yx_obs,
            "phyx_m": ph_yx_model,
            "phyx_diff": ph_yx_diff,
        }
        # Colorbars: ρ for rows 1-2, φ for rows 3-4, right of the model column
        # (observed and model data share them) and right of the residual column.
        # Value: (first spanned row, column left of the colorbar).
        colorbar_owners = {
            "rhoxy_o": (1, 2),
            "phxy_o": (3, 2),
            "rhoxy_diff": (1, 3),
            "phxy_diff": (3, 3),
        }

        def _kind(param: str) -> str:
            quantity = "rho" if param.startswith("rho") else "phase"
            return f"{quantity}_diff" if param.endswith("_diff") else quantity

        def _colorbar_zone_width(kinds: list[str]) -> float:
            # Bar with tick labels, or its title above it if that is wider.
            tick_w = max(
                _pseudo_text_width(text, f)
                for kind in kinds
                for text in color_axes[kind]["tick_text"] or [""]
            )
            title_w = max(_pseudo_text_width(color_axes[kind]["title"], f) for kind in kinds)
            return gap + max(cb_thick + tick_len + label_pad + tick_w, title_w)

        zone_main = _colorbar_zone_width(["rho", "phase"])
        zone_diff = _colorbar_zone_width(["rho_diff", "phase_diff"])

        row_labels = ["ρ<sub>xy</sub>", "ρ<sub>yx</sub>", "φ<sub>xy</sub>", "φ<sub>yx</sub>", "nRMS"][:rows]
        # The margin fits both languages: a language switch replaces only the text.
        mean_labels = [
            translate("pseudo.figure.mean_misfit_row", locale) for locale in ACTIVE_LOCALES
        ] if show_rms and rms_data["is_mean"] else []
        row_label_w = max(
            _pseudo_text_width(part, h, bold=True)
            for text in row_labels + mean_labels for part in text.split("<br>")
        )
        period_tick_vals, period_tick_text = _period_decade_ticks(
            _period_axis_lower_bound(periods), periods[-1]
        )
        y_tick_text = list(period_tick_text) or ["10<sup>−1</sup>"]
        if show_rms:
            rms_range = [float(value) for value in rms_data["rms_range"]]
            rms_tick_vals, rms_tick_text = _nice_linear_ticks(*rms_range)
            # No labels above the station line, outside the frame.
            rms_marker = rms_range[1] - 0.1 * (rms_range[1] - rms_range[0])
            rms_ticks = [
                (value, text)
                for value, text in zip(rms_tick_vals, rms_tick_text)
                if value <= rms_marker
            ]
            rms_tick_vals = [value for value, _ in rms_ticks]
            rms_tick_text = [text for _, text in rms_ticks]
            y_tick_text += rms_tick_text
        y_tick_w = max(_pseudo_text_width(text, f) for text in y_tick_text)
        y_title_shift = tick_len + label_pad + y_tick_w + text_gap
        margin_l = round(pad + row_label_w + gap + line + y_title_shift)
        margin_r = round((zone_main if show_rms else zone_diff) + pad)
        # Between the columns: a gap, then the shared colorbar of ρ and φ and a
        # double gap that sets the residual column apart.
        inner_w = gap + (0 if show_rms else zone_main + 2 * gap)

        def _size(value: Any, container: Any) -> float | None:
            for candidate in (value, container):
                try:
                    number = float(candidate)
                except (TypeError, ValueError):
                    continue
                if np.isfinite(number) and number > 0.0:
                    return number
            return None

        # The panels take what is left of the figure size.
        width = _size(style["figure_width"], container_width)
        cell_w = (
            (width - margin_l - margin_r - inner_w) / cols
            if width is not None
            else PSEUDO_PANEL_FALLBACK_SIZE[0]
        )
        cell_w = float(max(cell_w, PSEUDO_PANEL_MIN_SIZE[0]))
        column_left = [0.0, cell_w + gap]
        if not show_rms:
            column_left.append(2 * cell_w + gap + zone_main + 2 * gap)
        plot_w = cols * cell_w + inner_w

        # Column titles wider than the panel go on two lines (all of them, alike).
        plain_titles = [re.sub(r"<[^>]+>", "", title) for title in LABELS["col_titles"][:cols]]
        if any(_pseudo_text_width(title, h, bold=True) > cell_w for title in plain_titles):
            plain_titles = [title.replace(" ", "<br>", 1) for title in plain_titles]
        col_titles = [f"<b>{title}</b>" for title in plain_titles]
        title_lines = max(title.count("<br>") + 1 for title in col_titles)
        end_label_h = line + round(0.2 * f) if end_labels else 0
        margin_t = round(pad + 1.3 * h * title_lines + end_label_h + 4)
        x_axis_h = tick_len + label_pad + line + round(0.3 * f) + line
        legend_h = round(0.5 * f) + line + 6
        margin_b = round(x_axis_h + legend_h + pad)
        height = _size(style["figure_height"], container_height)
        cell_h = (
            (height - margin_t - margin_b - (rows - 1) * gap) / rows
            if height is not None
            else PSEUDO_PANEL_FALLBACK_SIZE[1]
        )
        cell_h = float(max(cell_h, PSEUDO_PANEL_MIN_SIZE[1]))
        plot_h = rows * cell_h + (rows - 1) * gap

        def _row_domain(row: int) -> list[float]:
            top = plot_h - (row - 1) * (cell_h + gap)
            return [max(0.0, (top - cell_h) / plot_h), min(1.0, top / plot_h)]

        def _column_domain(col: int) -> list[float]:
            left = column_left[col - 1]
            return [max(0.0, left / plot_w), min(1.0, (left + cell_w) / plot_w)]

        fig = make_subplots(rows=rows, cols=cols)

        text_bindings = []
        compass = _compass_points()
        for row_idx, title in enumerate(row_labels, start=1):
            if row_idx == 5 and mean_labels:
                text_bindings.append({"path": ["layout", "annotations", len(fig.layout.annotations), "text"],
                                      "key": "pseudo.figure.mean_misfit_row"})
            fig.add_annotation(
                text=f"<b>{title}</b>",
                xref="paper",
                yref="paper",
                x=0.0,
                xshift=pad - margin_l,
                y=float(np.mean(_row_domain(row_idx))),
                xanchor="left",
                yanchor="middle",
                font={"size": h},
                showarrow=False,
            )
        # Axis titles as annotations: exact place next to the tick labels.
        period_rows = range(1, 5)
        if cell_h >= _pseudo_text_width(LABELS["period"], f) + 8:
            period_title_rows = [(row, float(np.mean(_row_domain(row)))) for row in period_rows]
        else:
            # Too low a panel for the title: one title for all period rows.
            period_title_rows = [(0, (_row_domain(4)[0] + _row_domain(1)[1]) / 2)]
        for _, y_position in period_title_rows:
            text_bindings.append({"path": ["layout", "annotations", len(fig.layout.annotations), "text"],
                                  "key": "period"})
            fig.add_annotation(
                text=LABELS["period"],
                xref="paper",
                yref="paper",
                x=0.0,
                # Rotated text: centre anchors do not depend on the rotation.
                xshift=-(y_title_shift + line / 2),
                y=y_position,
                xanchor="center",
                yanchor="middle",
                textangle=-90,
                showarrow=False,
            )

        for col_idx, title in enumerate(col_titles, start=1):
            left, right = _column_domain(col_idx)
            text_bindings.append({"path": ["layout", "annotations", len(fig.layout.annotations), "text"],
                                  "key": ("pseudo.figure.observed", "pseudo.figure.model",
                                          "pseudo.figure.residual")[col_idx - 1],
                                  "wrap": "<br>" in title})
            fig.add_annotation(
                text=title,
                xref="paper",
                yref="paper",
                x=(left + right) / 2,
                y=1.0,
                xanchor="center",
                yanchor="bottom",
                yshift=2 + end_label_h,
                font={"size": h},
                showarrow=False,
            )
            for text, x, anchor, override in ((start_label, left, "left", direction_left),
                                              (end_label, right, "right", direction_right)):
                if end_labels and text:
                    if not (override or "").strip() and text in compass:
                        text_bindings.append({
                            "path": ["layout", "annotations", len(fig.layout.annotations), "text"],
                            "key": "compass_points", "compass": compass.index(text),
                        })
                    fig.add_annotation(
                        text=f"<b>{text}</b>",
                        xref="paper",
                        yref="paper",
                        x=x,
                        y=1.0,
                        xanchor=anchor,
                        yanchor="bottom",
                        yshift=2,
                        showarrow=False,
                    )

        marker_size = max(6, round(0.55 * f))
        for idx, param in enumerate(params_list):
            row = idx // cols + 1
            col = idx % cols + 1

            if "rms" not in param:
                kind = _kind(param)
                axis = color_axes[kind]
                values = np.asarray(matrices[param], dtype=float)
                if kind.startswith("rho"):
                    # Resistivity in Ohm·m, or the observed/modeled ratio for residuals.
                    text = np.where(np.isnan(values), "", np.char.mod("%g", 10**values))
                else:
                    text = np.where(np.isnan(values), "", np.char.mod("%.1f", values))
                source = {"o": "observed", "m": "model", "diff": "residual"}[param.rsplit("_", 1)[1]]
                hover = message(f"pseudo.figure.{kind}_hover", source=message(f"pseudo.figure.{source}"))
                hover_template = render_message(hover, "ru")
                colorbar = {}
                text_bindings.append({"path": ["data", len(fig.data), "hovertemplate"], **hover})
                owner = colorbar_owners.get(param)
                if owner is not None:
                    owner_row, owner_col = owner
                    bar_left = column_left[owner_col - 1] + cell_w + gap
                    # Title above the bar; together they span the two rows:
                    # title top at the upper panel top, bar end at the lower bottom.
                    span_top = _row_domain(owner_row)[1]
                    span_bottom = _row_domain(owner_row + 1)[0]
                    # Title line plus the upper half of the top tick label.
                    title_h = line + round(0.6 * f) + 2
                    colorbar = {
                        "x": bar_left / plot_w,
                        "xanchor": "left",
                        "xpad": 0,
                        "y": span_bottom,
                        "yanchor": "bottom",
                        "ypad": 0,
                        "len": (span_top - span_bottom) * plot_h - title_h,
                        "lenmode": "pixels",
                        "thickness": cb_thick,
                        "tickmode": "array",
                        "tickvals": axis["tick_vals"],
                        "ticktext": axis["tick_text"],
                        "ticks": "outside",
                        "ticklen": tick_len,
                        "tickfont": {"size": f},
                        "outlinewidth": 0.75,
                        "outlinecolor": "rgba(50,50,50,1)",
                    }
                    if kind in ("rho", "rho_diff"):
                        text_bindings.append({
                            "path": ["layout", "annotations", len(fig.layout.annotations), "text"],
                            "key": "rho_app" if kind == "rho" else "pseudo.figure.rho_diff",
                        })
                    fig.add_annotation(
                        text=axis["title"],
                        xref="paper",
                        yref="paper",
                        x=bar_left / plot_w,
                        y=span_top,
                        xanchor="left",
                        yanchor="top",
                        showarrow=False,
                    )
                fig.add_trace(
                    go.Heatmap(
                        z=values,
                        x=final_distances,
                        y=periods,
                        text=text,
                        colorscale=axis["colorscale"],
                        reversescale=axis["reverse"],
                        showscale=owner is not None,
                        zmin=axis["zmin"],
                        zmax=axis["zmax"],
                        colorbar=colorbar,
                        hoverongaps=False,
                        hovertemplate=hover_template,
                    ),
                    row=row,
                    col=col,
                )
            else:
                quantity = message("pseudo.figure.mean_misfit") if rms_data["is_mean"] else "nRMS"
                for i, data_array in enumerate(rms_data[param]["data"]):
                    hover = message("pseudo.figure.misfit_hover", quantity=quantity,
                                    component=rms_data[param]["components"][i])
                    text_bindings.append({"path": ["data", len(fig.data), "hovertemplate"], **hover})
                    fig.add_trace(
                        go.Scatter(
                            x=final_distances,
                            y=data_array,
                            mode="lines+markers",
                            name=rms_data[param]["names"][i],
                            marker_size=marker_size,
                            line=dict(color=rms_data[param]["colors"][i], width=2),
                            hovertemplate=render_message(hover, "ru"),
                        ),
                        row=row,
                        col=col,
                    )

            markers_y = rms_marker if row == 5 else _station_marker_period(periods)
            text_bindings.append({"path": ["data", len(fig.data), "hovertemplate"],
                                  "key": "slice.figure.station_hover"})
            if idx == 0:
                text_bindings.append({"path": ["data", len(fig.data), "name"], "key": "points"})
            fig.add_trace(
                go.Scatter(
                    x=final_distances,
                    y=[markers_y] * len(final_distances),
                    customdata=np.asarray(station_names, dtype=object),
                    mode="markers",
                    marker=dict(
                        symbol="arrow-down",
                        size=marker_size,
                        color="black",
                        line=dict(width=1, color="white"),
                        standoff=0,
                    ),
                    name=LABELS["points"] if idx == 0 else None,
                    showlegend=(idx == 0),
                    # A station at the profile end is not cut in half.
                    cliponaxis=False,
                    hovertemplate="<b>%{customdata}</b><br><b>Расстояние:</b> %{x:.2f} км<extra></extra>",
                ),
                row=row,
                col=col,
            )
            STATION_NAMES.bind_figure(
                fig, ["data", len(fig.data) - 1, "customdata"],
                [station for station in (ordered_obs_stations or ordered_model_stations)
                 if station is not None],
            )

        legend_y = -(x_axis_h + round(0.5 * f)) / plot_h
        fig.update_layout(
            title="",
            width=round(margin_l + plot_w + margin_r),
            height=round(margin_t + plot_h + margin_b),
            autosize=False,
            margin=dict(l=margin_l, r=margin_r, t=margin_t, b=margin_b, autoexpand=False),
            font={"family": style["font_family"], "size": f, "color": "black"},
            hoverlabel={"font_family": style["font_family"]},
            plot_bgcolor="white",
            paper_bgcolor="white",
            showlegend=True,
            legend=dict(
                orientation="h",
                x=0.5,
                xanchor="center",
                y=legend_y,
                yanchor="top",
                font_size=f,
                bgcolor="rgba(0,0,0,0)",
            ),
        )

        minor_tick_vals = generate_controlled_minor_ticks(periods)
        x_nticks = max(3, int(cell_w // (3.5 * f)))
        for row in range(1, rows + 1):
            for col in range(1, cols + 1):
                is_bottom = row == rows
                if is_bottom:
                    axis_index = (row - 1) * cols + col
                    axis_name = "xaxis" if axis_index == 1 else f"xaxis{axis_index}"
                    text_bindings.append({"path": ["layout", axis_name, "title", "text"],
                                          "key": "distance"})
                fig.update_xaxes(
                    domain=_column_domain(col),
                    title=LABELS["distance"] if is_bottom else "",
                    title_standoff=round(0.3 * f),
                    showticklabels=is_bottom,
                    range=x_axis_range,
                    tickmode="auto",
                    nticks=x_nticks,
                    minor=dict(ticks="outside", tickwidth=0.5, ticklen=max(2, tick_len // 2)),
                    ticks="outside",
                    ticklen=tick_len,
                    showgrid=row == 5,
                    gridcolor="rgba(120,120,120,0.5)",
                    griddash="dash",
                    gridwidth=0.75,
                    linecolor="black",
                    zeroline=False,
                    row=row,
                    col=col,
                )
                y_common = dict(
                    domain=_row_domain(row),
                    title="",
                    showticklabels=col == 1,
                    ticks="outside",
                    ticklen=tick_len,
                    tickwidth=0.5,
                    tickmode="array",
                    linecolor="black",
                    zeroline=False,
                    row=row,
                    col=col,
                )
                if row != 5:
                    fig.update_yaxes(
                        type="log",
                        range=[
                            np.log10(periods[-1]),
                            np.log10(_period_axis_lower_bound(periods)),
                        ],
                        # Explicit decade labels: Plotly's auto labels on this axis
                        # share one exponent ("0.1k", "0.01×10⁴").
                        tickvals=period_tick_vals if len(period_tick_vals) >= 2 else None,
                        ticktext=period_tick_text if len(period_tick_vals) >= 2 else None,
                        minor=dict(
                            ticks="outside",
                            tickmode="array",
                            tickvals=minor_tick_vals,
                            tickwidth=0.5,
                            ticklen=max(2, tick_len // 2),
                        ),
                        showgrid=False,
                        **y_common,
                    )
                    if len(period_tick_vals) < 2:
                        fig.update_yaxes(tickmode="auto", row=row, col=col)
                else:
                    fig.update_yaxes(
                        type="linear",
                        range=rms_range,
                        tickvals=rms_tick_vals,
                        ticktext=rms_tick_text,
                        showgrid=True,
                        gridcolor="rgba(120,120,120,0.5)",
                        griddash="dash",
                        gridwidth=0.75,
                        **y_common,
                    )

                markers_y = rms_marker if row == 5 else _station_marker_period(periods)
                fig.add_hline(
                    y=markers_y,
                    line_dash="solid",
                    line_color="black",
                    line_width=0.75,
                    row=row,
                    col=col,
                )
                # Frame sides end at the station line, not at the top of the axis.
                x_domain_ref, y_domain_ref = _subplot_domain_refs(fig, row, col)
                y_axis = fig.get_subplot(row, col).yaxis
                low, high = (float(value) for value in y_axis.range)
                marker = np.log10(markers_y) if y_axis.type == "log" else markers_y
                top = float(np.clip((marker - low) / (high - low), 0.0, 1.0))
                _add_section_frame(fig, x_domain_ref, y_domain_ref, 0.0, top, top)

        bind_figure_text(fig, text_bindings)
        # Success needs no message; only station-matching warnings are returned.
        status_msg = join_messages(diagnostic_messages)
        if status_msg:
            logger.info(status_msg)

        return fig, status_msg

    except Exception as e:
        import traceback

        error_msg = message_text("p1.pseudo.build_error", error=e)
        logger.error(error_msg)
        traceback.print_exc()
        return None, error_msg


# Curve labels are (before, symbol, lower index, after): the legend stacks the
# source (obs/calc) as an upper index over the lower one.


class _CurveSpec(NamedTuple):
    component: Component
    value_kind: str
    label: tuple[str, str, str, str]  # hover name
    legend_label: tuple[str, str, str, str]  # one legend entry per distinct curve style
    color: str
    marker: str = "circle"


# A component has one colour in all panels.
_Z_CURVE_COMPONENTS = {
    "xy": (Component.ZXY, "#2563eb"),
    "yx": (Component.ZYX, "#dc2626"),
    "xx": (Component.ZXX, "#16a34a"),
    "yy": (Component.ZYY, "#d97706"),
}
_W_CURVE_COMPONENTS = {"zx": (Component.TX, "#2563eb"), "zy": (Component.TY, "#dc2626")}
_DIAGONAL_Z = {"xx", "yy"}
# Im curves sharing a panel with Re: a lighter tint and open markers.
_IMAG_CURVE_COLORS = {
    "#2563eb": "#60a5fa",
    "#dc2626": "#f87171",
    "#16a34a": "#4ade80",
    "#d97706": "#fbbf24",
}

DEFAULT_OBSERVED_PANEL_SELECTION = {
    "z_components": ["xy", "yx"],
    "z_quantity": "rho",  # rho | abs | reim
    "z_panels": "common",  # common | diag | each
    "induction_arrows": True,
    "tipper_curves": False,
    "w_components": ["zx", "zy"],
    "w_parts": ["real", "imag"],
    "w_one_panel": True,
    "reim_one_panel": False,
}


def _indices_title(symbol: str, keys: list[str], before: str = "", after: str = "") -> str:
    return " / ".join(f"{before}{symbol}<sub>{key}</sub>{after}" for key in keys)


def _z_panel_groups(keys: list[str], quantity: str, reim_one_panel: bool, own_scale: bool) -> list[dict]:
    suffix = "_diag" if own_scale else ""
    components = [(key, *_Z_CURVE_COMPONENTS[key]) for key in keys]

    def specs(value_kind, label_of, legend_of=None, imag=False):
        return [
            _CurveSpec(
                component,
                # Diagonal phases lie in any quadrant: they are not folded into 0-90°.
                "phase_signed" if value_kind == "phase" and key in _DIAGONAL_Z else value_kind,
                label_of(key),
                (legend_of or (lambda k: ("", "Z", k, "")))(key),
                _IMAG_CURVE_COLORS.get(color, color) if imag else color,
                "circle-open" if imag else "circle",
            )
            for key, component, color in components
        ]

    phase_group = {
        "title": _indices_title("φ", keys),
        "y_title": "φ, °",
        "y_type": "linear",
        "scale_key": "phase" + suffix,
        "traces": specs("phase", lambda k: ("", "φ", k, "")),
    }
    if quantity == "abs":
        return [
            {
                "title": _indices_title("Z", keys, "|", "|"),
                "y_title": message_text("curves.figure.z_magnitude"),
                "y_type": "log",
                "scale_key": "magnitude" + suffix,
                "traces": specs("magnitude", lambda k: ("|", "Z", k, "|")),
            },
            phase_group,
        ]
    if quantity == "reim":
        real_label = lambda k: ("Re ", "Z", k, "")
        imag_label = lambda k: ("Im ", "Z", k, "")
        if reim_one_panel:
            return [
                {
                    "title": "Re, Im " + _indices_title("Z", keys),
                    "y_title": "Re, Im Z",
                    "y_type": "linear",
                    "scale_key": "z_reim" + suffix,
                    "traces": specs("real", real_label, real_label)
                    + specs("imag", imag_label, imag_label, imag=True),
                }
            ]
        return [
            {
                "title": "Re " + _indices_title("Z", keys),
                "y_title": "Re Z",
                "y_type": "linear",
                "scale_key": "z_reim" + suffix,
                "traces": specs("real", real_label),
            },
            {
                "title": "Im " + _indices_title("Z", keys),
                "y_title": "Im Z",
                "y_type": "linear",
                "scale_key": "z_reim" + suffix,
                "traces": specs("imag", imag_label),
            },
        ]
    return [
        {
            "title": _indices_title("ρ", keys),
            "y_title": None,
            "y_type": "log",
            "scale_key": "rho" + suffix,
            "traces": specs("rho", lambda k: ("", "ρ", k, "")),
        },
        phase_group,
    ]


def _w_curve_groups(keys: list[str], parts: list[str], one_panel: bool) -> list[dict]:
    names = {"real": "Re", "imag": "Im"}

    def specs(part, imag_style):
        return [
            _CurveSpec(
                component,
                part,
                (f"{names[part]} ", "W", key, ""),
                (f"{names[part]} ", "W", key, "") if one_panel else ("", "W", key, ""),
                _IMAG_CURVE_COLORS.get(color, color) if imag_style else color,
                "circle-open" if imag_style else "circle",
            )
            for key, (component, color) in ((key, _W_CURVE_COMPONENTS[key]) for key in keys)
        ]

    title = _indices_title("W", keys)
    if one_panel and len(parts) == 2:
        return [
            {
                "title": "Re, Im " + title,
                "y_title": "Re, Im W",
                "y_type": "linear",
                "scale_key": "w_reim",
                "traces": specs("real", False) + specs("imag", True),
            }
        ]
    return [
        {
            "title": f"{names[part]} {title}",
            "y_title": f"{names[part]} W",
            "y_type": "linear",
            "scale_key": "w_reim",
            "traces": specs(part, False),
        }
        for part in parts
    ]


def observed_panel_groups(selection: dict[str, Any] | None = None) -> list[dict]:
    """Panels of one station, top to bottom, for the «Компоненты» choice.

    Z panels first (by «Панели»: all components on shared panels, diagonal
    ones apart, or each on its own), then induction arrows, then Wzx/Wzy
    curves. Diagonal panels apart get their own common-scale keys.
    """
    chosen = {**DEFAULT_OBSERVED_PANEL_SELECTION, **(selection or {})}
    reim_one_panel = bool(chosen["reim_one_panel"])
    z_keys = [key for key in _Z_CURVE_COMPONENTS if key in (chosen["z_components"] or [])]
    parts = [part for part in ("real", "imag") if part in (chosen["w_parts"] or [])]

    if chosen["z_panels"] == "each":
        z_sets = [[key] for key in z_keys]
    elif chosen["z_panels"] == "diag":
        z_sets = [
            subset
            for subset in (
                [key for key in z_keys if key not in _DIAGONAL_Z],
                [key for key in z_keys if key in _DIAGONAL_Z],
            )
            if subset
        ]
    else:
        z_sets = [z_keys] if z_keys else []

    groups: list[dict] = []
    for keys in z_sets:
        own_scale = chosen["z_panels"] != "common" and all(key in _DIAGONAL_Z for key in keys)
        groups.extend(_z_panel_groups(keys, chosen["z_quantity"], reim_one_panel, own_scale))
    if chosen["induction_arrows"]:
        for part in parts:
            name = "Re" if part == "real" else "Im"
            groups.append(
                {
                    "title": message_text("curves.figure.arrows", arrows=message("curves.arrows"), part=name),
                    "y_title": f"{name} W",
                    "y_type": "linear",
                    "scale_key": "arrow",
                    "arrow_part": part,
                    "traces": [],
                }
            )
    if chosen["tipper_curves"]:
        w_keys = [key for key in _W_CURVE_COMPONENTS if key in (chosen["w_components"] or [])]
        w_sets = [w_keys] if chosen["w_one_panel"] else [[key] for key in w_keys]
        for keys in w_sets:
            if keys:
                groups.extend(_w_curve_groups(keys, parts, reim_one_panel))
    return groups


def _groups_with_data(groups: list[dict], datasets: list[Any]) -> list[dict]:
    """Drop curves (and panels) of components no station has, e.g. a file without tipper."""
    present = {
        component
        for dataset in datasets
        if dataset is not None
        for station in getattr(dataset, "stations", None) or []
        for component in (*(c for c, _ in _Z_CURVE_COMPONENTS.values()), Component.TX, Component.TY)
        if station.get_component_data(component)
    }
    kept = []
    for group in groups:
        if "arrow_part" in group:
            if {Component.TX, Component.TY} <= present:
                kept.append(group)
            continue
        traces = [spec for spec in group["traces"] if spec.component in present]
        if traces:
            kept.append({**group, "traces": traces})
    return kept


_OBSERVED_STATION_COLORS = [
    "#2563eb",
    "#dc2626",
    "#16a34a",
    "#9333ea",
    "#ea580c",
    "#0891b2",
    "#be185d",
    "#4d7c0f",
    "#7c2d12",
    "#475569",
]

_COMPARE_COMPONENT_PALETTES = {
    "ZXY": ["#1d4ed8", "#2563eb", "#3b82f6", "#60a5fa", "#93c5fd"],
    "ZYX": ["#991b1b", "#dc2626", "#ef4444", "#f87171", "#fca5a5"],
    "ZXX": ["#0e7490", "#0891b2", "#06b6d4", "#22d3ee", "#67e8f9"],
    "ZYY": ["#5b21b6", "#7c3aed", "#8b5cf6", "#a78bfa", "#c4b5fd"],
    "TX": ["#854d0e", "#ca8a04", "#eab308", "#facc15", "#fde047"],
    "TY": ["#9a3412", "#ea580c", "#f97316", "#fb923c", "#fdba74"],
}


def _coerce_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return max(minimum, min(maximum, parsed))


def _coerce_float(value: Any, default: float, minimum: float, maximum: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        parsed = default
    if not np.isfinite(parsed):
        parsed = default
    return max(minimum, min(maximum, parsed))


def _observed_vertical_spacing(rows: int, figure_height: int) -> float:
    if rows <= 1:
        return 0.0
    plot_height = max(1, figure_height - 130)
    target_gap_px = 44 if rows <= 2 else 52
    spacing = target_gap_px / plot_height
    return max(0.008, min(0.16, spacing))


def _observed_station_gaps(font_size: float, tick_font_size: float) -> tuple[int, int]:
    """Pixel gaps (between panels of one station, between stations).

    Within a station only the upper panel's outside tick marks (5 px) must fit.
    Between stations: tick marks, period labels (10^n has a superscript) and
    the caption of the station below (font + 6 px shift), plus some air.
    """
    within = 14
    between = 5 + int(round(1.6 * tick_font_size)) + int(round(1.3 * font_size)) + 6 + 30
    return within, max(between, 3 * within)


def _observed_station_caption(station: Any, index: int) -> str:
    name = STATION_NAMES.label(station)
    return name if name.strip() else message_text("curves.station_fallback", site=message("site"), number=index + 1)


def _station_color(index: int) -> str:
    return _OBSERVED_STATION_COLORS[index % len(_OBSERVED_STATION_COLORS)]


def _compare_trace_color(component: Component, station_position: int, default_color: str) -> str:
    palette = _COMPARE_COMPONENT_PALETTES.get(component.value)
    if not palette:
        return default_color
    return palette[station_position % len(palette)]


def _format_plain_number(value: float) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not np.isfinite(number):
        return ""
    return f"{number:.6g}"


def _legend_annotation(items: list[tuple[str, str]], *, font_size: float = 12) -> str:
    parts = []
    for label, color in items:
        parts.append(
            "<span style='font-size:{size}px;color:{color}'>■</span> {label}".format(
                size=round(font_size * 4 / 3),
                color=color,
                label=label,
            )
        )
    return "  ".join(parts)


def _axis_domain_ref(plotly_axis_name: str) -> str:
    if plotly_axis_name.startswith("xaxis"):
        suffix = plotly_axis_name.removeprefix("xaxis")
        return f"x{suffix} domain" if suffix else "x domain"
    suffix = plotly_axis_name.removeprefix("yaxis")
    return f"y{suffix} domain" if suffix else "y domain"


def _subplot_domain_refs(fig: go.Figure, row: int, col: int) -> tuple[str, str]:
    subplot = fig.get_subplot(row, col)
    return _axis_domain_ref(subplot.xaxis.plotly_name), _axis_domain_ref(subplot.yaxis.plotly_name)


def _add_subplot_legend_annotation(
    fig: go.Figure,
    row: int,
    col: int,
    items: list[tuple[str, str]],
    *,
    font_size: float = 12,
):
    """Colour key above the subplot title."""
    if not items:
        return
    xref, yref = _subplot_domain_refs(fig, row, col)
    fig.add_annotation(
        text=_legend_annotation(items, font_size=font_size),
        x=0,
        y=1,
        xref=xref,
        yref=yref,
        yshift=round(1.6 * font_size + 6),
        showarrow=False,
        align="left",
        xanchor="left",
        yanchor="bottom",
        font=dict(size=font_size),
    )


def _selected_station_indices(
    stations: list,
    *,
    view_mode: str,
    selected_station: str | None,
    selected_stations: list[str] | None,
    stations_per_page: int,
    page: int,
) -> list[int]:
    station_count = len(stations)
    if station_count == 0:
        return []

    if view_mode == "grid":
        start = (page - 1) * stations_per_page
        start = max(0, min(start, station_count - 1))
        end = min(start + stations_per_page, station_count)
        return list(range(start, end))

    if view_mode == "compare":
        indices: list[int] = []
        for value in selected_stations or []:
            try:
                index = int(value)
            except (TypeError, ValueError):
                continue
            if 0 <= index < station_count and index not in indices:
                indices.append(index)
        indices = indices or list(range(min(3, station_count)))
        start = (page - 1) * stations_per_page
        start = max(0, min(start, max(len(indices) - 1, 0)))
        end = min(start + stations_per_page, len(indices))
        return indices[start:end]

    try:
        index = int(selected_station) if selected_station is not None else 0
    except (TypeError, ValueError):
        index = 0
    return [max(0, min(station_count - 1, index))]


def _matched_model_station_by_obs(obs_data: MTDataset, model_data: MTDataset | None) -> dict[int, Any]:
    if model_data is None or not getattr(model_data, "stations", None):
        return {}
    match_result = match_station_pairs_by_xy(model_data.stations, obs_data.stations)
    return {id(pair.obs_station): pair.model_station for pair in match_result.pairs}


def _selected_station_indices_for_range(
    stations: list,
    *,
    view_mode: str,
    selected_stations: list[str] | None,
) -> list[int]:
    station_count = len(stations)
    if station_count == 0:
        return []
    if view_mode == "grid":
        return list(range(station_count))
    if view_mode == "compare":
        indices: list[int] = []
        for value in selected_stations or []:
            try:
                index = int(value)
            except (TypeError, ValueError):
                continue
            if 0 <= index < station_count and index not in indices:
                indices.append(index)
        return indices or list(range(min(3, station_count)))
    return []


def _finite_positive(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(number) or number <= 0.0:
        return None
    return number


def _finite_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(number):
        return None
    return number


def _manual_range_pair(values: Any, *, positive: bool = False) -> tuple[float | None, float | None]:
    if not isinstance(values, (list, tuple)) or len(values) != 2:
        return None, None
    parser = _finite_positive if positive else _finite_number
    return parser(values[0]), parser(values[1])


def _period_axis_range(
    stations: list,
    indices: list[int],
    manual_min: Any,
    manual_max: Any,
) -> list[float] | None:
    values: list[float] = []
    for index in indices:
        if not 0 <= index < len(stations):
            continue
        for frequency in getattr(stations[index], "frequencies", []):
            period = _finite_positive(getattr(frequency, "period", None))
            if period is not None:
                values.append(period)
    min_value = min(values) if values else None
    max_value = max(values) if values else None
    manual_min_value = _finite_positive(manual_min)
    manual_max_value = _finite_positive(manual_max)
    if manual_min_value is not None:
        min_value = manual_min_value
    if manual_max_value is not None:
        max_value = manual_max_value
    if min_value is None or max_value is None or min_value >= max_value:
        return None
    log_min = float(np.log10(min_value))
    log_max = float(np.log10(max_value))
    padding = max((log_max - log_min) * 0.03, 0.02)
    return [log_min - padding, log_max + padding]


def _curve_bounds(
    station: Any,
    component: Component,
    value_kind: str,
    *,
    log_y: bool,
    include_error: bool,
) -> list[float]:
    _, values, errors = _station_curve_arrays(station, component, value_kind, log_y=log_y)
    if values.size == 0:
        return []
    if not include_error or errors.size != values.size:
        return [float(value) for value in values if np.isfinite(value)]

    bounds: list[float] = []
    finite_errors = np.where(np.isfinite(errors) & (errors > 0.0), errors, 0.0)
    for value, error in zip(values, finite_errors):
        if not np.isfinite(value):
            continue
        lower = value - error
        upper = value + error
        if log_y:
            lower = max(lower, value * 0.01)
        bounds.extend([float(lower), float(upper)])
    return bounds


def _value_range(
    values: list[float],
    manual_values: Any,
    *,
    log_y: bool,
) -> list[float] | None:
    finite_values = [float(value) for value in values if np.isfinite(value)]
    if log_y:
        finite_values = [value for value in finite_values if value > 0.0]
    if not finite_values:
        return None
    min_value = min(finite_values)
    max_value = max(finite_values)
    manual_min, manual_max = _manual_range_pair(manual_values, positive=log_y)
    if manual_min is not None:
        min_value = manual_min
    if manual_max is not None:
        max_value = manual_max
    if min_value >= max_value:
        return None
    if log_y:
        return [float(np.log10(min_value)), float(np.log10(max_value))]
    padding = (max_value - min_value) * 0.05
    if padding <= 0.0:
        padding = max(abs(max_value) * 0.05, 1.0)
    return [float(min_value - padding), float(max_value + padding)]


def _axis_format_kwargs(exponent_format: str, *, is_log: bool) -> dict[str, Any]:
    if not is_log:
        return {"tickformat": "~g", "exponentformat": "none", "showexponent": "none"}
    if exponent_format not in {"none", "E", "power", "SI", "B"}:
        exponent_format = "power"
    if exponent_format == "none":
        return {"tickformat": "~g", "exponentformat": "none", "showexponent": "none"}
    return {"exponentformat": exponent_format, "showexponent": "all"}


def _component_value(component_data: ComponentData, value_kind: str) -> float | None:
    if value_kind == "rho":
        value = apparent_resistivity_from_component(component_data)
    elif value_kind == "phase":
        phase = float(component_data.phase)
        value = phase if 0 <= phase <= 90 else phase + 180
    elif value_kind == "phase_signed":
        value = float(component_data.phase)
    elif value_kind == "magnitude":
        value = float(component_data.magnitude)
    elif value_kind == "real":
        value = float(component_data.real)
    elif value_kind == "imag":
        value = float(component_data.imag)
    else:
        value = None
    if value is None or not np.isfinite(float(value)):
        return None
    return float(value)


def _component_error_value(component_data: ComponentData, value_kind: str) -> float | None:
    try:
        error = abs(float(component_data.error))
    except (TypeError, ValueError):
        return None
    if not np.isfinite(error) or error <= 0.0:
        return None

    if value_kind in {"magnitude", "real", "imag"}:
        return float(error)

    magnitude = float(component_data.magnitude)
    if not np.isfinite(magnitude) or magnitude <= 0.0:
        return None

    if value_kind == "rho":
        rho = apparent_resistivity_from_component(component_data)
        if rho is None or not np.isfinite(float(rho)) or rho <= 0.0:
            return None
        return float(2.0 * float(rho) * error / magnitude)

    if value_kind in {"phase", "phase_signed"}:
        return float(np.degrees(np.arctan(error / magnitude)))

    return None


def _station_curve_arrays(
    station: Any,
    component: Component,
    value_kind: str,
    *,
    log_y: bool,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    periods: list[float] = []
    values: list[float] = []
    errors: list[float] = []
    for component_data in station.get_component_data(component):
        try:
            period = float(component_data.period)
        except (TypeError, ValueError):
            continue
        if not np.isfinite(period) or period <= 0.0:
            continue
        value = _component_value(component_data, value_kind)
        if value is None:
            continue
        if log_y and value <= 0.0:
            continue
        error = _component_error_value(component_data, value_kind)
        periods.append(period)
        values.append(value)
        errors.append(float(error) if error is not None else np.nan)
    return (
        np.asarray(periods, dtype=float),
        np.asarray(values, dtype=float),
        np.asarray(errors, dtype=float),
    )


# Short dashes: Plotly's "dash" (9px gaps) breaks thin curves up too much.
_MODEL_CURVE_DASH = "5px,3px"
# A component has one colour in all panels; its model curve is a darker shade.
_MODEL_CURVE_COLORS = {
    "#2563eb": "#1e40af",
    "#dc2626": "#991b1b",
    "#0891b2": "#155e75",
    "#16a34a": "#166534",
    "#d97706": "#92400e",
}


def _curve_label_text(label: tuple[str, str, str, str], source_label: str) -> MessageText:
    """Plotly text (hover) of a curve label: Plotly cannot stack indices."""
    before, symbol, lower, after = label
    lower = f"<sub>{lower}</sub>" if lower else ""
    return message_text("curves.figure.trace_name", before=before, symbol=symbol,
                        source=message(f"curves.source.{source_label}"), lower=lower, after=after)


def _add_observed_curve_trace(
    fig,
    text_bindings,
    *,
    station: Any,
    row: int,
    col: int,
    component: Component,
    value_kind: str,
    label: tuple[str, str, str, str],
    color: str,
    source_label: str,
    is_model: bool,
    log_y: bool,
    line_width: float,
    marker_size: float,
    showlegend: bool,
    show_confidence_interval: bool = False,
    line_dash: str | None = None,
    legend_label: tuple[str, str, str, str] | None = None,
    marker_symbol: str = "circle",
) -> bool:
    periods, values, errors = _station_curve_arrays(
        station,
        component,
        value_kind,
        log_y=log_y,
    )
    if periods.size == 0 or values.size == 0:
        return False

    name = _curve_label_text(label, source_label)
    trace_index = len(fig.data)
    trace_kwargs = dict(
        x=periods,
        y=values,
        mode="lines" if is_model else "lines+markers",
        name=name,
        meta={"legend_label": [*(legend_label or label), source_label], "open_marker": marker_symbol.endswith("-open")},
        showlegend=showlegend,
        marker=dict(size=marker_size, symbol="x" if is_model else marker_symbol),
        line=dict(color=color, width=line_width, dash=line_dash or (_MODEL_CURVE_DASH if is_model else "solid")),
    )
    if show_confidence_interval and not is_model and errors.size == values.size:
        finite_errors = np.where(np.isfinite(errors) & (errors > 0.0), errors, 0.0)
        if np.any(finite_errors > 0.0):
            lower_errors = finite_errors
            if log_y:
                lower_errors = np.minimum(finite_errors, np.maximum(values * 0.99, 0.0))
            trace_kwargs["error_y"] = dict(
                type="data",
                array=finite_errors,
                arrayminus=lower_errors,
                symmetric=False,
                visible=True,
                color=color,
                thickness=max(0.5, 0.7 * float(line_width)),
                width=2,
            )
            hover = message_text("curves.figure.ci_hover", ci=message("curves.ci"), name=name)
            trace_kwargs["hovertemplate"] = hover
            text_bindings.append({"path": ["data", trace_index, "hovertemplate"], **hover.source})
    fig.add_trace(go.Scatter(**trace_kwargs), row=row, col=col)
    text_bindings.append({"path": ["data", trace_index, "name"], **name.source})
    return True


# Phase ticks: «angle-friendly» steps (a copy is in assets/angle_ticks.js).
_ANGLE_TICK_STEPS = (5.0, 10.0, 15.0, 30.0, 45.0, 60.0, 90.0, 180.0)


def _angle_tick_step(span: float, axis_px: float) -> float | None:
    """The smallest angle step giving no more ticks than Plotly would draw.

    Plotly's budget for a y axis is clamp(px / 40, 4, 9) + 1 ticks. A range
    needing a step under 5° returns None (Plotly's own ticks).
    """
    if not np.isfinite(span) or span <= 0.0 or not np.isfinite(axis_px) or axis_px <= 0.0:
        return None
    rough = span / (min(max(axis_px / 40.0, 4.0), 9.0) + 1.0)
    if rough < _ANGLE_TICK_STEPS[0]:
        return None
    for step in _ANGLE_TICK_STEPS:
        if step >= rough:
            return step
    return 180.0 * float(np.ceil(rough / 180.0))


def _autorange_estimate(values: list[float]) -> list[float] | None:
    """Plotly's autorange of a linear axis, roughly: the data extent plus 5% a side."""
    finite = [value for value in values if np.isfinite(value)]
    if not finite:
        return None
    low, high = min(finite), max(finite)
    pad = 0.05 * (high - low)
    return [low - pad, high + pad]


def _angle_tick_kwargs(axis_range: Any, axis_px: float) -> dict[str, Any]:
    if not axis_range:
        return {}
    step = _angle_tick_step(abs(float(axis_range[1]) - float(axis_range[0])), axis_px)
    return {"tickmode": "linear", "tick0": 0, "dtick": step} if step else {}


_OBSERVED_MARGIN = dict(l=80, r=30, t=50, b=80)
# Thin closed frame around each panel, barely visible. Opaque, so an edge
# grid line under it doesn't make that side look thicker.
_OBSERVED_FRAME_COLOR = "#e2e2e2"


def _observed_frame_kwargs(frame_width: float) -> dict[str, Any]:
    if frame_width <= 0:
        return {"showline": False}
    return {"showline": True, "mirror": True, "linecolor": _OBSERVED_FRAME_COLOR, "linewidth": frame_width}
_ARROW_OBS_COLOR = "#1f2937"
_ARROW_MODEL_COLOR = "#dc2626"


def _tipper_arrows(
    station: Any,
    part: str,
    *,
    convention: str = "wiese",
    period_step: int = 1,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Periods and (north, east) arrow components of Re or Im tipper.

    Data are in the app's "+" wave-sign convention, X north, Y east.
    Wiese arrows are (Tx, Ty); Parkinson reverses the real arrow only.
    """
    by_period: dict[float, list[float]] = {}
    for component, index in ((Component.TX, 0), (Component.TY, 1)):
        for component_data in station.get_component_data(component):
            try:
                period = float(component_data.period)
                value = float(component_data.real if part == "real" else component_data.imag)
            except (TypeError, ValueError):
                continue
            if not np.isfinite(period) or period <= 0.0 or not np.isfinite(value):
                continue
            by_period.setdefault(period, [np.nan, np.nan])[index] = value

    periods = np.asarray(sorted(period for period, (tx, ty) in by_period.items() if np.isfinite(tx) and np.isfinite(ty)))
    if periods.size == 0:
        empty = np.asarray([], dtype=float)
        return empty, empty, empty
    periods = periods[:: max(1, int(period_step))]
    north = np.asarray([by_period[period][0] for period in periods], dtype=float)
    east = np.asarray([by_period[period][1] for period in periods], dtype=float)
    if part == "real" and convention == "parkinson":
        north, east = -north, -east
    return periods, north, east


def _tipper_arrow_max(stations: list, **arrow_kwargs) -> float:
    lengths = [0.0]
    for station in stations:
        if station is None:
            continue
        for part in ("real", "imag"):
            _, north, east = _tipper_arrows(station, part, **arrow_kwargs)
            lengths.extend(np.hypot(north, east).tolist())
    return float(max(lengths))


def _arrow_axis_range(max_length: float, manual_max: Any) -> list[float]:
    """Symmetric y range around the arrow baseline; arrow length is read on it."""
    limit = _finite_positive(manual_max) or 1.05 * max_length
    if not limit or not np.isfinite(limit):
        limit = 1.0
    return [-limit, limit]


def _add_tipper_arrow_panel(
    fig: go.Figure,
    annotations: list[dict],
    text_bindings: list[dict],
    *,
    row: int,
    col: int,
    part: str,
    sources: list[tuple[Any, str, bool]],
    axis_range: list[float],
    figure_height: int,
    line_width: float,
    marker_size: float,
    arrow_kwargs: dict[str, Any],
) -> bool:
    """Arrows from (T, 0) drawn as pixel-offset annotations.

    The x axis is log(T), so arrows can't be drawn in data units. The panel's
    pixel height is known here (fixed figure height), so the length is set in
    pixels from the y scale: it stays readable on the y axis and the screen
    angle stays true at any figure width or x zoom. The y axis must not zoom.
    """
    subplot = fig.get_subplot(row, col)
    y_domain = subplot.yaxis.domain or (0.0, 1.0)
    plot_height = figure_height - _OBSERVED_MARGIN["t"] - _OBSERVED_MARGIN["b"]
    px_per_unit = plot_height * (y_domain[1] - y_domain[0]) / (axis_range[1] - axis_range[0])
    xref = subplot.xaxis.plotly_name.replace("axis", "")
    yref = subplot.yaxis.plotly_name.replace("axis", "")

    hover_rows: dict[float, list[MessageText]] = {}
    added = False
    for station, source_label, is_model in sources:
        periods, north, east = _tipper_arrows(station, part, **arrow_kwargs)
        if periods.size == 0:
            continue
        added = True
        color = _ARROW_MODEL_COLOR if is_model else _ARROW_OBS_COLOR
        width = max(0.5, line_width * (0.8 if is_model else 1.0))
        lengths = np.hypot(north, east)
        azimuths = np.mod(np.degrees(np.arctan2(east, north)), 360.0)
        for period, dn, de, length, azimuth in zip(periods, north, east, lengths, azimuths):
            hover_rows.setdefault(float(period), []).append(
                message_text("curves.figure.arrow_value", source=message(f"curves.source.{source_label}"),
                             length=float(length), azimuth=float(azimuth))
            )
            if length * px_per_unit < 0.5:
                continue
            annotations.append(
                dict(
                    x=float(np.log10(period)),
                    y=0.0,
                    xref=xref,
                    yref=yref,
                    # Tail at (T, 0); the head is drawn at the pixel-offset end.
                    ax=float(de * px_per_unit),
                    ay=float(-dn * px_per_unit),
                    axref="pixel",
                    ayref="pixel",
                    text="",
                    showarrow=True,
                    arrowside="start",
                    startarrowhead=2,
                    startarrowsize=1.0,
                    arrowwidth=width,
                    arrowcolor=color,
                    opacity=0.75 if is_model else 1.0,
                )
            )

    if not added:
        return False

    # Base dots carry the hover: one point per period for all sources.
    hover_periods = sorted(hover_rows)
    hover = [
        join_messages([message_text("curves.figure.arrow_period", period=_format_plain_number(period)),
                       *hover_rows[period]], "<br>")
        for period in hover_periods
    ]
    text_bindings.append({"path": ["data", len(fig.data), "text"], "messages": [text.source for text in hover]})
    fig.add_trace(
        go.Scatter(
            x=hover_periods,
            y=[0.0] * len(hover_periods),
            mode="markers",
            marker=dict(size=max(3.0, marker_size * 0.6), color=_ARROW_OBS_COLOR),
            text=hover,
            hovertemplate="%{text}<extra></extra>",
            showlegend=False,
        ),
        row=row,
        col=col,
    )
    return True


def create_obs_curves_sections_plotly(
    obs_data: MTDataset | None,
    n_columns: int = 4,
    *,
    model_data: MTDataset | None = None,
    view_mode: str = "single",
    panel_selection: dict[str, Any] | None = None,
    selected_station: str | None = None,
    selected_stations: list[str] | None = None,
    subplot_height: int = 140,
    font_size: float = 14.5,
    line_width: float = 1.5,
    marker_size: float = 4.0,
    frame_width: float = 0.5,
    stations_per_page: int = 24,
    page: int = 1,
    show_observed: bool = True,
    show_modelled: bool = True,
    show_confidence_intervals: bool = True,
    exponent_format: str = "power",
    common_period_range: bool = True,
    period_min: Any = None,
    period_max: Any = None,
    common_y_range: bool = True,
    y_range_include_ci: bool = True,
    y_manual_ranges: dict[str, tuple[Any, Any]] | None = None,
    arrow_convention: str = "wiese",
    arrow_period_step: int = 1,
):
    """Build observed/modelled curve viewer figure."""
    try:
        has_obs = obs_data is not None and bool(getattr(obs_data, "stations", None))
        has_model = model_data is not None and bool(getattr(model_data, "stations", None))
        primary_data = obs_data if has_obs else model_data
        if primary_data is None or not getattr(primary_data, "stations", None):
            return None

        view_mode = view_mode if view_mode in {"single", "compare", "grid"} else "single"
        groups = _groups_with_data(observed_panel_groups(panel_selection), [obs_data, model_data])
        if not groups:
            return None
        subplot_height = _coerce_int(subplot_height, 140, 120, 700)
        font_size = _coerce_float(font_size, 14.5, 8, 32)
        line_width = _coerce_float(line_width, 1.5, 0.5, 8.0)
        marker_size = _coerce_float(marker_size, 4.0, 1.0, 18.0)
        frame_width = _coerce_float(frame_width, 0.5, 0.0, 4.0)
        frame_kwargs = _observed_frame_kwargs(frame_width)
        n_columns = _coerce_int(n_columns, 4, 1, 8)
        stations_per_page = _coerce_int(stations_per_page, 24, 1, 80)
        page = _coerce_int(page, 1, 1, 10000)
        show_observed = bool(show_observed)
        show_modelled = bool(show_modelled)
        if not show_observed and not show_modelled:
            show_observed = True
        show_confidence_intervals = bool(show_confidence_intervals)
        common_period_range = bool(common_period_range) and view_mode in {"compare", "grid"}
        common_y_range = bool(common_y_range) and view_mode in {"compare", "grid"}
        y_range_include_ci = bool(y_range_include_ci)
        y_manual_ranges = y_manual_ranges or {}
        arrow_kwargs = {
            "convention": "parkinson" if arrow_convention == "parkinson" else "wiese",
            "period_step": _coerce_int(arrow_period_step, 1, 1, 100),
        }
        # Plotly draws all labels of a log axis with 10^n format ~1.2x larger
        # than plain text of the same size (measured: digit height 0.89 vs
        # 0.74 of the font size); 0.82 makes their digits match the other text.
        is_power_format = exponent_format not in {"none", "E", "SI", "B"}
        log_tick_font_size = max(6.0, round(0.82 * font_size, 1)) if is_power_format else font_size
        if view_mode in {"compare", "grid"}:
            range_indices = _selected_station_indices_for_range(
                primary_data.stations,
                view_mode=view_mode,
                selected_stations=selected_stations,
            )
            max_page = max(1, int(np.ceil(max(len(range_indices), 1) / stations_per_page)))
            page = min(page, max_page)
        else:
            range_indices = []
            max_page = 1

        selected_indices = _selected_station_indices(
            primary_data.stations,
            view_mode=view_mode,
            selected_station=selected_station,
            selected_stations=selected_stations,
            stations_per_page=stations_per_page,
            page=page,
        )
        if not selected_indices:
            return None

        selected_stations_for_view = [primary_data.stations[index] for index in selected_indices]
        model_by_obs_id = _matched_model_station_by_obs(obs_data, model_data) if has_obs and has_model else {}
        group_count = len(groups)

        if view_mode in {"compare", "grid"}:
            cols = min(n_columns, len(selected_stations_for_view))
            station_rows = int(np.ceil(len(selected_stations_for_view) / cols))
            data_rows = max(1, station_rows * group_count)
            spacer_rows = max(0, station_rows - 1)
            rows = data_rows + spacer_rows
            # Panels of one station sit close (their gap only holds the upper
            # panel's tick marks); between stations there is room for the period
            # labels and the next station caption. Heights in pixels.
            within_gap_px, between_gap_px = _observed_station_gaps(font_size, log_tick_font_size)
            spacer_px = between_gap_px - 2 * within_gap_px
            specs = []
            row_heights = []
            data_row_groups: list[tuple[int, int]] = []
            for station_block in range(station_rows):
                for group_index in range(group_count):
                    row_number = len(specs) + 1
                    specs.append([{"type": "xy"} for _ in range(cols)])
                    row_heights.append(float(subplot_height))
                    data_row_groups.append((row_number, group_index))
                if station_block < station_rows - 1:
                    specs.append([None for _ in range(cols)])
                    row_heights.append(float(spacer_px))
            shared_xaxes = False
            plot_px = sum(row_heights) + within_gap_px * (rows - 1)
            figure_height = max(360, int(round(plot_px)) + _OBSERVED_MARGIN["t"] + _OBSERVED_MARGIN["b"])
        else:
            cols = 1
            station_rows = 1
            data_rows = group_count
            spacer_rows = 0
            rows = group_count
            specs = [[{"type": "xy"}] for _ in range(rows)]
            row_heights = None
            data_row_groups = [(row, row - 1) for row in range(1, rows + 1)]
            shared_xaxes = True
            figure_height = max(360, subplot_height * data_rows)
        if view_mode in {"compare", "grid"}:
            plot_height_px = figure_height - _OBSERVED_MARGIN["t"] - _OBSERVED_MARGIN["b"]
            vertical_spacing = within_gap_px / plot_height_px if rows > 1 else 0.0
        else:
            vertical_spacing = _observed_vertical_spacing(rows, figure_height)

        fig = make_subplots(
            rows=rows,
            cols=cols,
            specs=specs,
            shared_xaxes=shared_xaxes,
            vertical_spacing=vertical_spacing,
            horizontal_spacing=0.05,
            row_heights=row_heights,
            subplot_titles=[group["title"] for group in groups] if view_mode == "single" else None,
        )
        text_bindings = []
        if view_mode == "single":
            for index, group in enumerate(groups):
                if "arrow_part" in group:
                    text_bindings.append({"path": ["layout", "annotations", index, "text"],
                                          **group["title"].source})

        x_axis_range = (
            _period_axis_range(primary_data.stations, range_indices, period_min, period_max)
            if common_period_range
            else None
        )
        y_axis_ranges: dict[str, list[float]] = {}
        if common_y_range:
            y_values_by_key: dict[str, list[float]] = {}
            for range_index in range_indices:
                primary_station_for_range = primary_data.stations[range_index]
                obs_station_for_range = primary_station_for_range if has_obs else None
                model_station_for_range = (
                    model_by_obs_id.get(id(obs_station_for_range))
                    if obs_station_for_range is not None
                    else primary_station_for_range
                )
                for group in groups:
                    log_y = group["y_type"] == "log"
                    scale_key = group["scale_key"]
                    for component, value_kind, *_ in group["traces"]:
                        if obs_station_for_range is not None and show_observed:
                            y_values_by_key.setdefault(scale_key, []).extend(
                                _curve_bounds(
                                    obs_station_for_range,
                                    component,
                                    value_kind,
                                    log_y=log_y,
                                    include_error=show_confidence_intervals and y_range_include_ci,
                                )
                            )
                        if model_station_for_range is not None and show_modelled:
                            y_values_by_key.setdefault(scale_key, []).extend(
                                _curve_bounds(
                                    model_station_for_range,
                                    component,
                                    value_kind,
                                    log_y=log_y,
                                    include_error=False,
                                )
                            )
            for group in groups:
                scale_key = group["scale_key"]
                if "arrow_part" in group or scale_key in y_axis_ranges:
                    continue
                axis_range = _value_range(
                    y_values_by_key.get(scale_key, []),
                    y_manual_ranges.get(scale_key),
                    log_y=group["y_type"] == "log",
                )
                if axis_range is not None:
                    y_axis_ranges[scale_key] = axis_range
            if any("arrow_part" in group for group in groups):
                range_stations = []
                for range_index in range_indices:
                    primary_station_for_range = primary_data.stations[range_index]
                    if has_obs and show_observed:
                        range_stations.append(primary_station_for_range)
                    if show_modelled:
                        range_stations.append(
                            model_by_obs_id.get(id(primary_station_for_range))
                            if has_obs
                            else primary_station_for_range
                        )
                y_axis_ranges["arrow"] = _arrow_axis_range(
                    _tipper_arrow_max(range_stations, **arrow_kwargs),
                    (y_manual_ranges.get("arrow") or (None, None))[1],
                )

        shown_legend_keys: set[tuple[tuple[str, str, str, str], str, str]] = set()
        # Data extent of each phase panel, for its tick step when Plotly picks the range.
        phase_extents: dict[tuple[int, int], list[float]] = {}
        added_trace = False
        arrow_annotations: list[dict] = []
        arrow_ranges: dict[tuple[int, int], list[float]] = {}
        for station_position, primary_station in enumerate(selected_stations_for_view):
            obs_station = primary_station if has_obs else None
            model_station = model_by_obs_id.get(id(obs_station)) if obs_station is not None else primary_station
            if view_mode in {"compare", "grid"}:
                station_block = station_position // cols
                col = station_position % cols + 1
                row_base = station_block * (group_count + 1) + 1
            else:
                col = 1
                row_base = 1

            if view_mode in {"compare", "grid"}:
                station_caption = _observed_station_caption(primary_station, selected_indices[station_position])
                fig.add_annotation(
                    text=station_caption,
                    x=0.5,
                    y=1.0,
                    xref="x domain",
                    yref="y domain",
                    showarrow=False,
                    yanchor="bottom",
                    yshift=6,
                    font=dict(size=font_size),
                    bgcolor="rgba(255,255,255,0.72)",
                    row=row_base,
                    col=col,
                )

                path = ["layout", "annotations", len(fig.layout.annotations) - 1, "text"]
                if isinstance(station_caption, MessageText):
                    text_bindings.append({"path": path, **station_caption.source})
                else:
                    STATION_NAMES.bind_figure(fig, path, [primary_station], scalar=True)

            arrow_sources = []
            if obs_station is not None and show_observed:
                arrow_sources.append((obs_station, "obs", False))
            if model_station is not None and show_modelled:
                arrow_sources.append((model_station, "calc", obs_station is not None))
            for group_index, group in enumerate(groups):
                row = row_base + group_index
                # Plotly draws no subplot without traces; then the station caption
                # lands on the first panel. An empty trace keeps the panel drawn.
                fig.add_trace(
                    go.Scatter(x=[], y=[], mode="markers", showlegend=False, hoverinfo="skip"),
                    row=row,
                    col=col,
                )
                if "arrow_part" in group:
                    arrow_range = y_axis_ranges.get("arrow") or _arrow_axis_range(
                        _tipper_arrow_max([source for source, _, _ in arrow_sources], **arrow_kwargs),
                        None,
                    )
                    arrow_ranges[(row, col)] = arrow_range
                    if _add_tipper_arrow_panel(
                        fig,
                        arrow_annotations,
                        text_bindings,
                        row=row,
                        col=col,
                        part=group["arrow_part"],
                        sources=arrow_sources,
                        axis_range=arrow_range,
                        figure_height=figure_height,
                        line_width=line_width,
                        marker_size=marker_size,
                        arrow_kwargs=arrow_kwargs,
                    ):
                        added_trace = True
                    continue
                log_y = group["y_type"] == "log"
                for component, value_kind, label, legend_label, color, marker_symbol in group["traces"]:
                    if group["scale_key"].startswith("phase"):
                        extent = phase_extents.setdefault((row, col), [])
                        if obs_station is not None and show_observed:
                            extent.extend(
                                _curve_bounds(
                                    obs_station,
                                    component,
                                    value_kind,
                                    log_y=False,
                                    include_error=show_confidence_intervals,
                                )
                            )
                        if model_station is not None and show_modelled:
                            extent.extend(
                                _curve_bounds(model_station, component, value_kind, log_y=False, include_error=False)
                            )
                    trace_color = color
                    if obs_station is not None and show_observed:
                        obs_key = (legend_label, color, "obs")
                        show_obs_legend = obs_key not in shown_legend_keys
                        if _add_observed_curve_trace(
                            fig,
                            text_bindings,
                            station=obs_station,
                            row=row,
                            col=col,
                            component=component,
                            value_kind=value_kind,
                            label=label,
                            color=trace_color,
                            source_label="obs",
                            is_model=False,
                            log_y=log_y,
                            line_width=line_width,
                            marker_size=marker_size,
                            showlegend=show_obs_legend,
                            show_confidence_interval=show_confidence_intervals,
                            legend_label=legend_label,
                            marker_symbol=marker_symbol,
                        ):
                            shown_legend_keys.add(obs_key)
                            added_trace = True

                    if model_station is None or not show_modelled:
                        continue
                    model_key = (legend_label, color, "calc")
                    show_model_legend = model_key not in shown_legend_keys
                    if _add_observed_curve_trace(
                        fig,
                        text_bindings,
                        station=model_station,
                        row=row,
                        col=col,
                        component=component,
                        value_kind=value_kind,
                        label=label,
                        color=_MODEL_CURVE_COLORS.get(trace_color, trace_color) if obs_station is not None else trace_color,
                        source_label="calc",
                        is_model=obs_station is not None,
                        log_y=log_y,
                        line_width=line_width,
                        marker_size=marker_size,
                        showlegend=show_model_legend,
                        legend_label=legend_label,
                    ):
                        shown_legend_keys.add(model_key)
                        added_trace = True

        if not added_trace:
            return None

        plot_height_px = figure_height - _OBSERVED_MARGIN["t"] - _OBSERVED_MARGIN["b"]
        angle_axes: list[str] = []
        bottom_data_row = data_row_groups[-1][0]
        for row, group_index in data_row_groups:
            for col in range(1, cols + 1):
                group = groups[group_index]
                is_bottom_figure_row = row == bottom_data_row
                x_axis_kwargs = _axis_format_kwargs(exponent_format, is_log=True)
                if x_axis_range is not None:
                    x_axis_kwargs["range"] = x_axis_range
                fig.update_xaxes(
                    title=LABELS.get("period", translate("period", "ru")) if is_bottom_figure_row else "",
                    type="log",
                    showgrid=True,
                    gridcolor="rgba(120,120,120,0.35)",
                    griddash="dot",
                    ticks="outside",
                    # Period labels only under a station's bottom panel, so its
                    # panels (Re/Im, rho/phase) read as one block.
                    showticklabels=group_index == group_count - 1,
                    tickfont_size=log_tick_font_size,
                    title_font_size=font_size,
                    row=row,
                    col=col,
                    **frame_kwargs,
                    **x_axis_kwargs,
                )
                log_y = group["y_type"] == "log"
                y_axis_kwargs = _axis_format_kwargs(exponent_format, is_log=log_y)
                if "arrow_part" in group:
                    # Arrow lengths are set in pixels of this exact range.
                    if (row, col) in arrow_ranges:
                        y_axis_kwargs["range"] = arrow_ranges[(row, col)]
                    y_axis_kwargs["fixedrange"] = True
                else:
                    scale_key = group["scale_key"]
                    if scale_key in y_axis_ranges:
                        y_axis_kwargs["range"] = y_axis_ranges[scale_key]
                    if scale_key.startswith("phase"):
                        y_axis = fig.get_subplot(row, col).yaxis
                        angle_axes.append(y_axis.plotly_name)
                        domain = y_axis.domain or (0.0, 1.0)
                        y_axis_kwargs.update(
                            _angle_tick_kwargs(
                                y_axis_ranges.get(scale_key) or _autorange_estimate(phase_extents.get((row, col), [])),
                                plot_height_px * (domain[1] - domain[0]),
                            )
                        )
                y_title = group["y_title"] or message_text("rho_app")
                fig.update_yaxes(
                    title=(group["y_title"] or LABELS.get("rho_app", y_title)) if col == 1 else "",
                    type=group["y_type"],
                    showgrid=True,
                    gridcolor="rgba(120,120,120,0.35)",
                    griddash="dot",
                    # Linear ticks start at 0, so y = 0 is an ordinary dotted
                    # grid line; Plotly hides it under a zeroline.
                    zeroline=False,
                    ticks="outside",
                    tickfont_size=log_tick_font_size if log_y else font_size,
                    title_font_size=font_size,
                    row=row,
                    col=col,
                    **frame_kwargs,
                    **y_axis_kwargs,
                )
                subplot = fig.get_subplot(row, col)
                if is_bottom_figure_row:
                    text_bindings.append({"path": ["layout", subplot.xaxis.plotly_name, "title", "text"],
                                          **message("period")})
                if col == 1 and isinstance(y_title, MessageText):
                    text_bindings.append({"path": ["layout", subplot.yaxis.plotly_name, "title", "text"],
                                          **y_title.source})

        title = ""
        if view_mode == "single":
            title = _observed_station_caption(selected_stations_for_view[0], selected_indices[0])
        elif view_mode == "compare":
            title = message_text("curves.compare_title", count=len(range_indices), page=page, pages=max_page)
        elif view_mode == "grid":
            title = message_text("curves.grid_title", first=selected_indices[0] + 1, last=selected_indices[-1] + 1,
                                 count=len(primary_data.stations), page=page, pages=max_page)

        if arrow_annotations or arrow_ranges:
            # Entries for the header legend; annotations are not traces.
            for source_label, color, shown in (
                ("obs", _ARROW_OBS_COLOR, has_obs and show_observed),
                ("calc", _ARROW_MODEL_COLOR, has_model and show_modelled),
            ):
                if shown:
                    label = ("", "W", "", "")
                    name = _curve_label_text(label, source_label)
                    text_bindings.append({"path": ["data", len(fig.data), "name"], **name.source})
                    fig.add_trace(
                        go.Scatter(
                            x=[None],
                            y=[None],
                            mode="lines",
                            name=name,
                            meta={"legend_label": [*label, source_label]},
                            line=dict(color=color),
                            showlegend=True,
                        )
                    )
            fig.update_layout(annotations=[*fig.layout.annotations, *arrow_annotations])

        fig.update_layout(
            height=figure_height,
            margin=_OBSERVED_MARGIN,
            plot_bgcolor="white",
            paper_bgcolor="white",
            font=dict(size=font_size),
            title=dict(text=""),
            showlegend=False,
            # assets/angle_ticks.js refits the phase tick step on zoom.
            meta={**dict(fig.layout.meta or {}), "observed_curves_title": title, "angle_axes": angle_axes},
        )
        title_path = ["layout", "meta", "observed_curves_title"]
        if isinstance(title, MessageText):
            text_bindings.append({"path": title_path, **title.source})
        elif view_mode == "single":
            station = selected_stations_for_view[0]
            STATION_NAMES.bind_figure(fig, title_path, [station], scalar=True)
            fig.layout.meta["station_title_key"] = STATION_NAMES.key(station)
            fig.layout.meta["station_title_fallback"] = str(station.name)
        bind_figure_text(fig, text_bindings)
        return fig

    except Exception as e:
        import traceback

        error_msg = f"❌ Ошибка создания графиков наблюденных данных: {str(e)}"
        logger.error(error_msg)
        traceback.print_exc()
        return None


_RMS_COMPONENTS = [
    (Component.ZXX, "Zxx", "#2563eb"),
    (Component.ZXY, "Zxy", "#055468"),
    (Component.ZYX, "Zyx", "#7c3aed"),
    (Component.ZYY, "Zyy", "#db2777"),
    (Component.TX, "Wzx", "#f59e0b"),
    (Component.TY, "Wzy", "#10b981"),
]
_RMS_TF_SUMMARY_COLORS = {
    "Z": "#0f766e",
    "W": "#e11d48",
}
_RMS_MAP_RENDER_MODES = {"offset_symbols", "component_bubbles", "component_bubble_maps"}


def _component_rms_values_for_pair(model_station: Any, obs_station: Any, component: Component) -> list[tuple[float, float]]:
    if model_station is None or obs_station is None:
        return []
    model_by_period = _component_data_by_period(model_station, component)
    values: list[tuple[float, float]] = []
    for obs_value in obs_station.get_component_data(component):
        model_value = _find_component_at_period(model_by_period, float(obs_value.period))
        if model_value is None:
            continue
        err = max(abs(float(obs_value.error)), 1e-12)
        rms = float(
            np.sqrt(abs(obs_value.complex_value - model_value.complex_value) ** 2 / (2 * err**2))
        )
        if np.isfinite(rms):
            values.append((float(obs_value.period), rms))
    return values


def _aggregate_rms(values: list[float]) -> float:
    finite = np.asarray([value for value in values if np.isfinite(value)], dtype=float)
    if finite.size == 0:
        return np.nan
    return float(np.sqrt(np.nanmean(finite**2)))


def _has_finite_values(values: Any) -> bool:
    return bool(np.any(np.isfinite(np.asarray(values, dtype=float))))


def _rms_selected_panels(selected_panels: list[str] | None) -> list[str]:
    allowed = ["map", "period", "station"]
    if not selected_panels:
        return allowed
    panels = [panel for panel in allowed if panel in set(selected_panels)]
    return panels or allowed


# The component maps take the grid whose figure height / width is closest to this.
_RMS_MAP_TARGET_ASPECT = 0.55
# Gaps between the component maps, as fractions of the plot area.
_RMS_MAP_GRID_SPACING = (0.02, 0.045)


def _rms_map_grid(count: int, cell_aspect: float) -> tuple[int, int]:
    """Rows and columns of the component maps: a wide survey gets more rows, a tall one more columns."""
    count = max(int(count), 1)
    best, best_error = (1, count), np.inf
    for rows in range(1, count + 1):
        cols = int(np.ceil(count / rows))
        if (rows - 1) * cols >= count:
            continue
        error = abs(np.log(rows * cell_aspect / cols / _RMS_MAP_TARGET_ASPECT))
        if error < best_error:
            best, best_error = (rows, cols), error
    return best


def _rms_colorscale(name: str, opacity: float) -> Any:
    """The palette with the circle opacity built in, so the colour bar fades the same way."""
    if opacity >= 1.0:
        return name
    try:
        scale = plotly_colors.get_colorscale(name)
    except Exception:
        return name
    rgb_colors = plotly_colors.convert_colors_to_same_type([color for _position, color in scale], "rgb")[0]
    return [
        [position, "rgba({:.0f},{:.0f},{:.0f},{:.3g})".format(*plotly_colors.unlabel_rgb(color), opacity)]
        for (position, _color), color in zip(scale, rgb_colors)
    ]


def _rms_badge_text(label: str) -> str:
    return f"{label[0]}<sub>{label[1:].lower()}</sub>"


def _format_rms_title_period(period: float) -> str:
    text = f"{period:.3g}"
    return _format_plain_number(float(text)) if "e" in text else text


def _rms_map_period_title(
    period_mode: str,
    selected_period: float | None,
    decade_periods: list[float] | None,
) -> str:
    if period_mode == "period" and selected_period is not None:
        return message_text("nrms.map_period_title", period=_format_rms_title_period(selected_period))
    if period_mode == "decade" and decade_periods:
        low, high = min(decade_periods), max(decade_periods)
        if _periods_match(low, high):
            return message_text("nrms.map_period_title", period=_format_rms_title_period(low))
        return message_text("nrms.map_range_title", low=_format_rms_title_period(low), high=_format_rms_title_period(high))
    return ""


def _rms_period_groups(periods: list[float], aggregation: str) -> list[tuple[str, list[float]]]:
    if aggregation != "decade":
        return [(_format_plain_number(period), [period]) for period in periods]
    decades: dict[int, list[float]] = {}
    for period in periods:
        if period <= 0:
            continue
        decades.setdefault(int(np.floor(np.log10(period))), []).append(period)
    return [(f"10^{decade}", values) for decade, values in sorted(decades.items())]


def _period_decade_start(period: float | None) -> float | None:
    if period is None or not np.isfinite(period) or period <= 0.0:
        return None
    return float(10 ** int(np.floor(np.log10(period))))


def _rms_values_for_period_group(
    period_values: dict[float, list[float]],
    group_periods: list[float],
) -> list[float]:
    values: list[float] = []
    for period, rms_values in period_values.items():
        if any(_periods_match(period, group_period) for group_period in group_periods):
            values.extend(rms_values)
    return values


def _format_rms_period_label(period: float, exponent_format: str) -> str:
    if period is None or not np.isfinite(period) or period <= 0:
        return ""
    if exponent_format == "none":
        return _format_plain_number(period)
    exponent = int(np.floor(np.log10(period)))
    mantissa = period / (10 ** exponent)
    if np.isclose(mantissa, 1.0, rtol=1e-6, atol=1e-12):
        mantissa_text = "1"
    else:
        mantissa_text = f"{mantissa:.4g}"
    if exponent_format == "E":
        return f"{mantissa_text}E{exponent:+d}"
    if exponent_format == "power":
        power = f"10<sup>{exponent}</sup>"
        return power if mantissa_text == "1" else f"{mantissa_text}·{power}"
    if exponent_format == "SI":
        si_prefixes = {
            -12: "p",
            -9: "n",
            -6: "u",
            -3: "m",
            0: "",
            3: "k",
            6: "M",
            9: "G",
            12: "T",
        }
        engineering_exponent = int(np.floor(exponent / 3) * 3)
        if engineering_exponent in si_prefixes:
            value = period / (10 ** engineering_exponent)
            return f"{value:.4g}{si_prefixes[engineering_exponent]}"
    if exponent_format == "B" and period >= 1e9:
        return f"{period / 1e9:.4g}B"
    return _format_plain_number(period)


def _coerce_period(value: Any) -> float | None:
    try:
        period = float(value)
    except (TypeError, ValueError):
        return None
    return period if np.isfinite(period) else None


def create_inversion_rms_plotly(
    obs_data: MTDataset,
    model_data: MTDataset,
    *,
    rms_min: float = 0.0,
    rms_max: float = 5.0,
    show_station_labels: bool = True,
    figure_height: int | float = 400,
    map_symbol_size: int | float = 12,
    map_symbol_spacing: int | float = 1.0,
    colorscale: str = "Jet",
    selected_panels: list[str] | None = None,
    exponent_format: str = "power",
    station_summary_mode: str = "summary",
    map_period_mode: str = "all",
    map_period: Any = None,
    map_period_index: int | float | None = None,
    period_aggregation: str = "decade",
    map_render_mode: str = "component_bubble_maps",
    map_component: str = "Zxy",
    map_bubble_radius: int | float = 5,
    map_bubble_opacity: int | float = 0.8,
    map_bubble_line_width: int | float = 0.7,
    font_size: int | float = 14,
    font_family: str | None = None,
):
    """Build the nRMS map figure (panels ["map"]) or the bar charts figure ("period", "station").

    The map figure carries ``layout.meta["rmsMapSize"] = {"a", "b"}``: at a width of W px
    its height is a * W + b px, which keeps the x and y scales equal without empty space.
    """
    if obs_data is None or model_data is None:
        return None
    match_result = match_station_pairs_by_xy(model_data.stations, obs_data.stations)
    if not match_result.pairs:
        return None

    rms_min = _coerce_float(rms_min, 0.0, 0.0, 1000.0)
    rms_max = _coerce_float(rms_max, 5.0, rms_min + 0.1, 1000.0)
    figure_height = _coerce_int(figure_height, 400, 200, 4000)
    map_symbol_size = _coerce_float(map_symbol_size, 12.0, 2.0, 80.0)
    map_symbol_spacing = _coerce_float(map_symbol_spacing, 1.0, 0.0, 20.0)
    exponent_format = exponent_format if exponent_format in {"none", "E", "power", "SI", "B"} else "power"
    map_render_mode = map_render_mode if map_render_mode in _RMS_MAP_RENDER_MODES else "component_bubble_maps"
    component_labels = {label for _, label, _ in _RMS_COMPONENTS}
    map_component = map_component if map_component in component_labels else "Zxy"
    map_bubble_radius = _coerce_float(map_bubble_radius, 5.0, 2.0, 120.0)
    map_bubble_opacity = _coerce_float(map_bubble_opacity, 0.8, 0.05, 1.0)
    map_bubble_line_width = _coerce_float(map_bubble_line_width, 0.7, 0.0, 10.0)
    font_size = _coerce_float(font_size, 14.0, 6.0, 40.0)
    font_family = font_family if isinstance(font_family, str) and font_family.strip() else SLICE_FONT_FAMILY_DEFAULT
    colorscale = colorscale or "Jet"
    panels = _rms_selected_panels(selected_panels)
    if "map" in panels and len(panels) > 1:
        raise ValueError("The nRMS map and the bar charts are separate figures")
    ordered_obs_stations, _, _, _ = _ordered_profile_stations(obs_data)
    model_by_obs_id = {id(pair.obs_station): pair.model_station for pair in match_result.pairs}
    ordered_model_stations = [
        model_by_obs_id.get(id(obs_station)) for obs_station in ordered_obs_stations
    ]
    station_fallbacks = [
        str(station.name) if str(station.name).strip() else f"#{index + 1}"
        for index, station in enumerate(ordered_obs_stations)
    ]
    station_keys = [STATION_NAMES.key(station) for station in ordered_obs_stations]

    station_component_values: dict[str, list[float]] = {label: [] for _, label, _ in _RMS_COMPONENTS}
    station_period_component_values: dict[str, list[dict[float, float]]] = {
        label: [] for _, label, _ in _RMS_COMPONENTS
    }
    period_component_values: dict[str, dict[float, list[float]]] = {
        label: {} for _, label, _ in _RMS_COMPONENTS
    }
    station_z_values: list[float] = []
    station_t_values: list[float] = []

    for model_station, obs_station in zip(ordered_model_stations, ordered_obs_stations):
        z_station_values: list[float] = []
        t_station_values: list[float] = []
        for component, label, _ in _RMS_COMPONENTS:
            rms_pairs = _component_rms_values_for_pair(model_station, obs_station, component)
            station_period_component_values[label].append(dict(rms_pairs))
            component_station_value = _aggregate_rms([value for _, value in rms_pairs])
            station_component_values[label].append(component_station_value)
            if component in {Component.ZXX, Component.ZXY, Component.ZYX, Component.ZYY}:
                z_station_values.append(component_station_value)
            else:
                t_station_values.append(component_station_value)
            for period, rms in rms_pairs:
                period_component_values[label].setdefault(period, []).append(rms)
        station_z_values.append(_aggregate_rms(z_station_values))
        station_t_values.append(_aggregate_rms(t_station_values))

    all_periods = _collapse_period_values(
        [
            period
            for component_period_values in period_component_values.values()
            for period in component_period_values
        ]
    )
    axis_style = dict(showline=True, mirror=True, linecolor="#64748b")
    grid_style = dict(showgrid=True, gridcolor="rgba(120,120,120,0.30)", griddash="dot")
    figure_style = dict(
        autosize=True,
        font=dict(family=font_family, size=font_size, color=_SLICE_TEXT_COLOR),
        hoverlabel=dict(font_family=font_family),
        plot_bgcolor="white",
        paper_bgcolor="white",
        showlegend=False,
        uirevision=f"nrms:{rms_min:.12g}:{rms_max:.12g}:{colorscale}",
    )

    if panels != ["map"]:
        return _create_inversion_rms_charts(
            panels,
            all_periods=all_periods,
            period_component_values=period_component_values,
            station_fallbacks=station_fallbacks,
            station_keys=station_keys,
            stations=ordered_obs_stations,
            station_component_values=station_component_values,
            station_z_values=station_z_values,
            station_t_values=station_t_values,
            station_summary_mode=station_summary_mode,
            period_aggregation=period_aggregation,
            exponent_format=exponent_format,
            rms_min=rms_min,
            rms_max=rms_max,
            figure_height=figure_height,
            font_size=font_size,
            axis_style=axis_style,
            grid_style=grid_style,
            figure_style=figure_style,
        )

    coords = np.asarray(
        [
            [float(getattr(obs_station, "lon", np.nan)), float(getattr(obs_station, "lat", np.nan))]
            for obs_station in ordered_obs_stations
        ],
        dtype=float,
    )
    if not np.all(np.isfinite(coords)) or np.nanmax(np.ptp(coords, axis=0)) == 0.0:
        coords = np.asarray(
            [
                [float(getattr(obs_station, "x", np.nan)), float(getattr(obs_station, "y", np.nan))]
                for obs_station in ordered_obs_stations
            ],
            dtype=float,
        )
        x_key = y_key = "distance"
    else:
        x_key, y_key = "nrms.longitude", "nrms.latitude"
    x_title, y_title = translate(x_key, "ru"), translate(y_key, "ru")

    ranges = np.nanmax(coords, axis=0) - np.nanmin(coords, axis=0)
    base_offset = max(float(np.nanmax(ranges)) * 0.015, 0.001)
    offset = base_offset * map_symbol_spacing
    label_offset = max(offset, base_offset)
    offsets = [(-0.5, 1.0), (0.5, 1.0), (-0.5, 0.0), (0.5, 0.0), (-0.5, -1.0), (0.5, -1.0)]

    selected_period = _coerce_period(map_period)
    if selected_period is None and all_periods:
        try:
            selected_index = int(map_period_index or 1) - 1
        except (TypeError, ValueError):
            selected_index = 0
        selected_index = max(0, min(len(all_periods) - 1, selected_index))
        selected_period = all_periods[selected_index]

    selected_decade_periods: list[float] | None = None
    selected_decade_unavailable = False
    if map_period_mode == "decade" and all_periods:
        decade_groups = _rms_period_groups(all_periods, "decade")
        selected_decade_start = _period_decade_start(_coerce_period(map_period))
        if selected_decade_start is None:
            try:
                selected_index = int(map_period_index or 1) - 1
            except (TypeError, ValueError):
                selected_index = 0
            selected_index = max(0, min(len(decade_groups) - 1, selected_index))
            selected_decade_periods = decade_groups[selected_index][1]
        else:
            for _group_label, group_periods in decade_groups:
                group_start = _period_decade_start(group_periods[0] if group_periods else None)
                if group_start is not None and _periods_match(group_start, selected_decade_start):
                    selected_decade_periods = group_periods
                    break
            if selected_decade_periods is None:
                selected_decade_unavailable = True
                selected_decade_periods = decade_groups[0][1]

    def map_values_for(label: str) -> np.ndarray:
        if map_period_mode == "period" and selected_period is not None:
            return np.asarray(
                [
                    _aggregate_rms(
                        [
                            value
                            for period, value in per_station.items()
                            if _periods_match(period, selected_period)
                        ]
                    )
                    for per_station in station_period_component_values[label]
                ],
                dtype=float,
            )
        if map_period_mode == "decade" and selected_decade_periods:
            return np.asarray(
                [
                    _aggregate_rms(
                        [
                            value
                            for period, value in per_station.items()
                            if any(_periods_match(period, group_period) for group_period in selected_decade_periods)
                        ]
                    )
                    for per_station in station_period_component_values[label]
                ],
                dtype=float,
            )
        return np.asarray(station_component_values[label], dtype=float)

    x_min, y_min = np.nanmin(coords, axis=0)
    x_max, y_max = np.nanmax(coords, axis=0)
    map_pad = max(float(np.nanmax(ranges)) * 0.08, base_offset * 2.0, 1e-6)
    x_range = [float(x_min - map_pad), float(x_max + map_pad)]
    y_range = [float(y_min - map_pad), float(y_max + map_pad)]
    cell_aspect = (y_range[1] - y_range[0]) / (x_range[1] - x_range[0])

    is_grid = map_render_mode == "component_bubble_maps"
    if is_grid:
        map_labels = [label for _, label, _ in _RMS_COMPONENTS if _has_finite_values(map_values_for(label))]
        rows, cols = _rms_map_grid(len(map_labels), cell_aspect)
    elif map_render_mode == "component_bubbles":
        map_labels = [map_component]
        rows, cols = 1, 1
    else:
        map_labels = [label for _, label, _ in _RMS_COMPONENTS]
        rows, cols = 1, 1
    h_space = _RMS_MAP_GRID_SPACING[0] if cols > 1 else 0.0
    v_space = _RMS_MAP_GRID_SPACING[1] if rows > 1 else 0.0
    fig = make_subplots(rows=rows, cols=cols, horizontal_spacing=h_space, vertical_spacing=v_space)
    text_bindings = []

    def map_cell(index: int) -> tuple[int, int]:
        return (index // cols + 1, index % cols + 1) if is_grid else (1, 1)

    colorbar = dict(
        title=dict(text="nRMS", side="top"),
        thickness=14,
        len=0.8 if is_grid else 0.7,
        y=0.5,
        yanchor="middle",
        x=1.0,
        xanchor="left",
        xpad=22,
        outlinewidth=0.6,
        outlinecolor="#64748b",
    )
    bubble_colorscale = _rms_colorscale(colorscale, map_bubble_opacity)
    visible_station_mask = np.zeros(len(station_fallbacks), dtype=bool)
    colorbar_added = False
    for index, label in enumerate(map_labels):
        values = map_values_for(label)
        if not _has_finite_values(values):
            continue
        finite_mask = np.isfinite(values) if values.size == len(station_fallbacks) else np.zeros(len(station_fallbacks), dtype=bool)
        visible_station_mask |= finite_mask
        show_scale = not colorbar_added
        colorbar_added = True
        if map_render_mode == "offset_symbols":
            dx, dy = offsets[[item for _, item, _ in _RMS_COMPONENTS].index(label)]
            marker = dict(
                symbol="square",
                size=map_symbol_size,
                colorscale=colorscale,
                line=dict(color="black", width=0.7),
            )
            x_values = coords[finite_mask, 0] + dx * offset
            y_values = coords[finite_mask, 1] + dy * offset
        else:
            marker = dict(
                symbol="circle",
                size=map_bubble_radius * 2.0,
                colorscale=bubble_colorscale,
                line=dict(color="black", width=map_bubble_line_width),
            )
            x_values = coords[finite_mask, 0]
            y_values = coords[finite_mask, 1]
        row, col = map_cell(index)
        fig.add_trace(
            go.Scatter(
                x=x_values,
                y=y_values,
                mode="markers",
                name=f"nRMS {label}",
                showlegend=False,
                marker=dict(
                    **marker,
                    color=values[finite_mask],
                    cauto=False,
                    cmin=rms_min,
                    cmax=rms_max,
                    colorbar=colorbar if show_scale else None,
                    showscale=show_scale,
                ),
            ),
            row=row,
            col=col,
        )
        trace_index = len(fig.data) - 1
        text_bindings.append({
            "path": ["data", trace_index, "hovertemplate"],
            **message("nrms.map_hover", component=label, station=message("nrms.mt_station")),
        })
        STATION_NAMES.bind_keys(
            fig, ["data", trace_index, "text"],
            [key for key, keep in zip(station_keys, finite_mask) if keep],
            [name for name, keep in zip(station_fallbacks, finite_mask) if keep],
        )
        if map_render_mode != "offset_symbols":
            xref, yref = _subplot_domain_refs(fig, row, col)
            fig.add_annotation(
                text=_rms_badge_text(label),
                x=1,
                y=1,
                xref=xref,
                yref=yref,
                xanchor="right",
                yanchor="top",
                xshift=-5,
                yshift=-5,
                showarrow=False,
                font=dict(size=font_size + 1),
                bgcolor="rgba(255,255,255,0.75)",
                bordercolor="rgba(100,116,139,0.55)",
                borderwidth=0.6,
                borderpad=3,
            )

    if show_station_labels:
        for coord, fallback, key in zip(
            coords[visible_station_mask],
            [name for name, keep in zip(station_fallbacks, visible_station_mask) if keep],
            [key for key, keep in zip(station_keys, visible_station_mask) if keep],
        ):
            fig.add_annotation(
                x=float(coord[0]),
                y=float(coord[1]) + label_offset * 1.1,
                textangle=-35,
                showarrow=False,
                xanchor="center",
                yanchor="bottom",
                font=dict(size=max(font_size - 3, 6)),
                row=1,
                col=1,
            )
            STATION_NAMES.bind_keys(
                fig, ["layout", "annotations", len(fig.layout.annotations) - 1, "text"],
                [key], [fallback], scalar=True,
            )

    # One map: equal scale shrinks the box instead of widening the ranges,
    # which Plotly would keep after the window grows back. The component
    # grid keeps filling its slots, else its rows drift apart.
    constrain = "range" if is_grid else "domain"
    cell_count = max(len(map_labels), 1) if is_grid else 1
    for index in range(rows * cols):
        row, col = (index // cols + 1, index % cols + 1)
        is_bottom = index + cols >= cell_count
        is_left = col == 1
        subplot = fig.get_subplot(row, col)
        fig.update_xaxes(
            title=x_title if not is_grid else "",
            showticklabels=is_bottom,
            range=x_range,
            constrain=constrain,
            ticks="outside",
            **axis_style,
            **grid_style,
            row=row,
            col=col,
        )
        fig.update_yaxes(
            title=y_title if not is_grid else "",
            showticklabels=is_left,
            range=y_range,
            scaleanchor=subplot.xaxis.plotly_name.replace("axis", ""),
            scaleratio=1,
            constrain=constrain,
            constraintoward="middle",
            ticks="outside",
            **axis_style,
            **grid_style,
            row=row,
            col=col,
        )
        if index >= cell_count:
            fig.update_xaxes(visible=False, row=row, col=col)
            fig.update_yaxes(visible=False, row=row, col=col)
    fig.update_xaxes(tickformat="~g", exponentformat="none")
    fig.update_yaxes(tickformat="~g", exponentformat="none")

    title = _rms_map_period_title(map_period_mode, selected_period, selected_decade_periods)
    if isinstance(title, MessageText):
        text_bindings.append({"path": ["layout", "title", "text"], **title.source})
    margin = dict(
        l=round(4.6 * font_size + 22),
        r=round(3.4 * font_size + 56),
        t=round(2.4 * font_size + 16) if title else round(0.6 * font_size + 8),
        b=round(3.2 * font_size + 18),
    )
    if is_grid:
        # One axis title per side for the whole grid.
        axis_annotation = len(fig.layout.annotations)
        fig.add_annotation(
            text=x_title,
            x=0.5,
            y=0,
            xref="paper",
            yref="paper",
            xanchor="center",
            yanchor="top",
            yshift=-round(1.6 * font_size + 6),
            showarrow=False,
            font=dict(size=font_size + 1),
        )
        fig.add_annotation(
            text=y_title,
            x=0,
            y=0.5,
            xref="paper",
            yref="paper",
            xanchor="right",
            yanchor="middle",
            xshift=-round(3.4 * font_size + 8),
            textangle=-90,
            showarrow=False,
            font=dict(size=font_size + 1),
        )
        text_bindings.extend([
            {"path": ["layout", "annotations", axis_annotation, "text"], "key": x_key},
            {"path": ["layout", "annotations", axis_annotation + 1, "text"], "key": y_key},
        ])
    else:
        fig.update_xaxes(title_font_size=font_size + 1)
        fig.update_yaxes(title_font_size=font_size + 1)
        text_bindings.extend([
            {"path": ["layout", "xaxis", "title", "text"], "key": x_key},
            {"path": ["layout", "yaxis", "title", "text"], "key": y_key},
        ])

    width_fraction = (1.0 - (cols - 1) * h_space) / cols
    height_fraction = (1.0 - (rows - 1) * v_space) / rows
    size_slope = cell_aspect * width_fraction / height_fraction
    fig.update_layout(
        **figure_style,
        title=dict(
            text=title,
            x=0.5,
            xanchor="center",
            y=1,
            yref="container",
            yanchor="top",
            pad=dict(t=round(0.6 * font_size + 6)),
            font=dict(size=font_size + 2),
        ),
        margin=margin,
        meta={
            **dict(fig.layout.meta or {}),
            "rmsMapSize": {
                "a": float(size_slope),
                "b": float(margin["t"] + margin["b"] - size_slope * (margin["l"] + margin["r"])),
            }
        },
    )
    if not colorbar_added:
        if not all_periods:
            notice = message("nrms.no_valid_misfits")
        elif map_render_mode == "component_bubbles" and not _has_finite_values(station_component_values[map_component]):
            notice = message("nrms.no_component_data", component=map_component)
        else:
            notice = message("nrms.no_map_period_data")
        fig.layout.meta["nrms_notice"] = notice
    elif selected_decade_unavailable:
        fig.layout.meta["nrms_notice"] = message("nrms.map_decade_fallback")
    bind_figure_text(fig, text_bindings)
    localize_slice_figure(fig, "ru")
    return fig


def _create_inversion_rms_charts(
    panels: list[str],
    *,
    all_periods: list[float],
    period_component_values: dict[str, dict[float, list[float]]],
    station_fallbacks: list[str],
    station_keys: list[str | None],
    stations: list[StationData],
    station_component_values: dict[str, list[float]],
    station_z_values: list[float],
    station_t_values: list[float],
    station_summary_mode: str,
    period_aggregation: str,
    exponent_format: str,
    rms_min: float,
    rms_max: float,
    figure_height: int,
    font_size: float,
    axis_style: dict,
    grid_style: dict,
    figure_style: dict,
) -> go.Figure:
    """«По периодам» and «По станциям» side by side."""
    text_bindings = [
        {"path": ["layout", "annotations", index, "text"], "key": f"nrms.{panel}_title"}
        for index, panel in enumerate(panels)
    ]
    fig = make_subplots(
        rows=1,
        cols=len(panels),
        subplot_titles=[translate(binding["key"], "ru") for binding in text_bindings],
        horizontal_spacing=0.07,
        column_widths=[1, 2] if len(panels) == 2 else None,
    )
    for annotation in fig.layout.annotations:
        annotation.font.size = font_size + 1
    positions = {panel: (1, index + 1) for index, panel in enumerate(panels)}

    if "period" in positions:
        period_row, period_col = positions["period"]
        period_groups = _rms_period_groups(all_periods, period_aggregation)
        period_x_values = [
            _format_rms_period_label(
                group_periods[0] if period_aggregation != "decade" else float(10 ** np.floor(np.log10(group_periods[0]))),
                exponent_format,
            )
            for _label, group_periods in period_groups
        ]
        period_legend_items: list[tuple[str, str]] = []
        period_label = message("nrms.decade" if period_aggregation == "decade" else "nrms.period")
        for _, label, color in _RMS_COMPONENTS:
            period_values = period_component_values[label]
            if not period_values:
                continue
            values = np.asarray(
                [
                    _aggregate_rms(_rms_values_for_period_group(period_values, group_periods))
                    for _group_label, group_periods in period_groups
                ],
                dtype=float,
            )
            if np.all(~np.isfinite(values)):
                continue
            fig.add_trace(
                go.Bar(
                    x=period_x_values,
                    y=values,
                    name=f"nRMS {label}",
                    marker_color=color,
                    showlegend=False,
                    legendgroup=f"nRMS {label}",
                ),
                row=period_row,
                col=period_col,
            )
            text_bindings.append({
                "path": ["data", len(fig.data) - 1, "hovertemplate"],
                **message("nrms.period_hover", period=period_label),
            })
            period_legend_items.append((label, color))
        fig.update_xaxes(
            title=translate("period", "ru"),
            type="category",
            row=period_row,
            col=period_col,
        )
        period_axis = fig.get_subplot(period_row, period_col).xaxis.plotly_name
        text_bindings.append({"path": ["layout", period_axis, "title", "text"], "key": "period"})
        _add_subplot_legend_annotation(fig, period_row, period_col, period_legend_items, font_size=font_size)

    if "station" in positions:
        station_row, station_col = positions["station"]
        categories = [str(station.name) for station in stations]
        if len(set(categories)) != len(categories):
            categories = [f"station-{index}" for index in range(len(stations))]
        station_legend_items: list[tuple[str, str]] = []
        if station_summary_mode == "components":
            series = [(label, station_component_values[label], color) for _, label, color in _RMS_COMPONENTS]
        else:
            series = [
                (name, values, _RMS_TF_SUMMARY_COLORS[name])
                for name, values in (("Z", station_z_values), ("W", station_t_values))
            ]
        for name, values, color in series:
            fig.add_trace(
                go.Bar(
                    x=categories,
                    y=values,
                    name=f"nRMS {name}" if station_summary_mode == "components" else name,
                    marker_color=color,
                    showlegend=False,
                ),
                row=station_row,
                col=station_col,
            )
            trace_index = len(fig.data) - 1
            text_bindings.append({
                "path": ["data", trace_index, "hovertemplate"],
                **message("nrms.station_hover", station=message("nrms.mt_station")),
            })
            STATION_NAMES.bind_keys(
                fig, ["data", trace_index, "customdata"], station_keys, station_fallbacks,
            )
            station_legend_items.append((name, color))
        fig.update_xaxes(
            title=translate("nrms.mt_station", "ru"), tickangle=45, type="category",
            tickmode="array", tickvals=categories,
            row=station_row, col=station_col,
        )
        axis_key = fig.get_subplot(station_row, station_col).xaxis.plotly_name
        STATION_NAMES.bind_keys(fig, ["layout", axis_key, "ticktext"], station_keys, station_fallbacks)
        text_bindings.append({"path": ["layout", axis_key, "title", "text"], "key": "nrms.mt_station"})
        _add_subplot_legend_annotation(fig, station_row, station_col, station_legend_items, font_size=font_size)

    fig.update_xaxes(ticks="outside", automargin=True, title_font_size=font_size + 1, **axis_style)
    fig.update_yaxes(
        title="nRMS",
        title_font_size=font_size + 1,
        range=[rms_min, rms_max],
        autorange=False,
        tickformat="~g",
        exponentformat="none",
        ticks="outside",
        **axis_style,
        **grid_style,
    )
    fig.update_layout(
        **figure_style,
        height=figure_height,
        margin=dict(
            l=round(3.2 * font_size + 30),
            r=16,
            t=round(3.6 * font_size + 18),
            b=round(3.2 * font_size + 16),
        ),
        barmode="group",
    )
    if not all_periods:
        fig.update_layout(meta={**dict(fig.layout.meta or {}), "nrms_notice": message("nrms.no_valid_misfits")})
    bind_figure_text(fig, text_bindings)
    localize_slice_figure(fig, "ru")
    return fig


def _create_modem_convergence_figure(files, figure_height, show_only_nrms, style):
    iteration_title = message("convergence.iteration")
    penalty_title = message("convergence.model_norm")
    specs = [
        ("rms", "nRMS", iteration_title, "#2563eb", False, "solid"),
        ("rms", "nRMS", penalty_title, "#dc2626", False, "solid"),
        ("f", message("convergence.penalty"), iteration_title, "#16a34a", True, "solid"),
        ("m2", penalty_title, iteration_title, "#7c3aed", False, "solid"),
        ("rms_squared", message("convergence.rms_squared"), iteration_title, "#ea580c", False, "solid"),
        ("weighted_model_penalty", message("convergence.weighted_penalty"), iteration_title, "#ea580c", False, "dash"),
        ("lambda", message("convergence.regularization"), iteration_title, "#475569", True, "solid"),
    ]
    positions = [(1, 1), (1, 2), (2, 1), (2, 2), (3, 1), (3, 1), (3, 2)]
    if show_only_nrms:
        specs, positions = specs[:1], positions[:1]
    rows, cols = positions[-1]
    fig = make_subplots(rows=rows, cols=cols, vertical_spacing=0.12, horizontal_spacing=0.2)
    bindings = []
    states = [
        [point for point in file["iterations"] if point.get("event") != "trial"] for file in files
    ]
    steps = [point["iteration"] for points in states for point in points]
    if not steps:
        return None
    ticks = _iteration_tickvals(min(steps), max(steps))
    multi = len(files) > 1
    file_colors = ["#2563eb", "#dc2626", "#16a34a", "#7c3aed", "#ea580c", "#0891b2", "#be123c", "#4b5563"]

    def display(value):
        return f"{value:.9g}" if value is not None else "—"

    def hover_state(point):
        event = point.get("event", "accepted")
        if event == "lambda_change":
            return message("convergence.lambda_update", old=display(point.get("previous_lambda")),
                           f=display(point.get("f")), m2=display(point.get("m2")), rms=display(point.get("rms")))
        return message(f"convergence.event_{event}")

    state_symbols = {"lambda_change": "diamond", "start": "square-open"}
    shown_files = set()
    for (field, title, x_title, panel_color, prefer_log, dash), (row, col) in zip(specs, positions):
        trajectory = (row, col) == (1, 2)
        contribution = (row, col) == (3, 1)
        parameters = field in {"f", "weighted_model_penalty", "lambda"}
        values = []
        for file_index, (file, points) in enumerate(zip(files, states)):
            label = file.get("label_source") or file.get("label") or file.get("filename") or message(
                "convergence.file_number", number=file_index + 1
            )
            color = file_colors[file_index % len(file_colors)] if multi else panel_color
            group = str(file_index)
            x, y, symbols, details, events = [], [], [], [], []
            changes_x, changes_y = [], []
            previous = None
            for point in points:
                event = point.get("event", "accepted")
                iteration = point["iteration"]
                if event in {"restart", "restart_pending"}:
                    if field == "lambda" and x and x[-1] == iteration and y[-1] is not None:
                        if symbols[-1] != "diamond":
                            symbols[-1] = "x-open"
                        events[-1] = [events[-1], "<br>", hover_state(point)]
                    if parameters and event == "restart_pending":
                        previous = None
                        x.append(None)
                        y.append(None)
                        symbols.append("circle")
                        details.append(None)
                        events.append("")
                    continue
                changed = event == "lambda_change"
                if changed and not parameters:
                    continue
                value = point.get(field)
                if previous is not None:
                    gap = (point.get("session") != previous.get("session")
                           or iteration > previous["iteration"] + 1)
                    unmarked_update = (parameters and not changed and point.get("lambda") is not None
                                       and previous.get("lambda") is not None
                                       and point["lambda"] != previous["lambda"])
                    recalculated = changed and field != "lambda"
                    if recalculated and not gap and previous.get(field) is not None and value is not None:
                        changes_x.extend([iteration, iteration, None])
                        changes_y.extend([previous[field], value, None])
                    if gap or unmarked_update or recalculated:
                        x.append(None)
                        y.append(None)
                        symbols.append("circle")
                        details.append(None)
                        events.append("")
                f = point.get("f")
                share = value / f if contribution and value is not None and value >= 0 and f is not None and f > 0 else None
                x.append(point.get("m2") if trajectory else iteration)
                y.append(value)
                symbols.append(state_symbols.get(event, "circle"))
                details.append([iteration, point.get("session", 1), display(point.get("lambda")),
                                f"{share:.2%}" if share is not None and np.isfinite(share) else "—"])
                events.append(hover_state(point))
                previous = point

            if not any(a is not None and b is not None for a, b in zip(x, y)):
                continue
            values.extend(value for value in y if value is not None)
            if changes_x:
                fig.add_trace(go.Scatter(
                    x=changes_x, y=changes_y, mode="lines", legendgroup=group, showlegend=False,
                    line=dict(color=color, dash="dot"), hoverinfo="skip",
                ), row=row, col=col)

            index = len(fig.data)
            fig.add_trace(go.Scatter(
                x=x, y=y, customdata=details, mode="lines+markers", connectgaps=False,
                line=dict(color=color, dash=dash, shape="hv" if field == "lambda" else "linear"),
                marker=dict(color=color, symbol=symbols),
                name=render_message(label, "ru"), legendgroup=group,
                showlegend=multi and file_index not in shown_files,
            ), row=row, col=col)
            shown_files.add(file_index)
            if isinstance(label, dict):
                bindings.append({"path": ["data", index, "name"], **label})
            bindings.extend([
                {"path": ["data", index, "text"], "messages": events},
                {"path": ["data", index, "hovertemplate"], **message(
                    "convergence.contribution_hover" if contribution else
                    "convergence.trajectory_hover" if trajectory else "convergence.modem_hover",
                    value=title, name=label,
                )},
            ])

        if field == "rms_squared":
            continue  # Both contributions share the same axes.
        subplot = fig.get_subplot(row, col)
        y_title = message("convergence.contributions") if contribution else title
        for axis, label in ((subplot.xaxis, x_title if row == rows or trajectory else ""),
                            (subplot.yaxis, y_title)):
            axis.title.text = render_message(label, "ru")
            if isinstance(label, dict):
                bindings.append({"path": ["layout", axis.plotly_name, "title", "text"], **label})
        subplot.xaxis.update(type="linear", tickmode=None if trajectory else "array",
                             tickvals=None if trajectory else ticks)
        subplot.yaxis.update(type="log" if prefer_log and values and min(values) > 0 else "linear",
                             title_standoff=16, showexponent="all")

    if not show_only_nrms:
        for row, col, key in [(1, 2, "trajectory"), (3, 1, "contribution_styles")]:
            axis = fig.get_subplot(row, col).xaxis.plotly_name.replace("axis", "")
            fig.add_annotation(text="", x=0.5, y=1, xref=f"{axis} domain", yref=f"y{axis[1:]} domain",
                               yanchor="bottom", yshift=3, showarrow=False)
            bindings.append({"path": ["layout", "annotations", len(fig.layout.annotations) - 1, "text"],
                             "key": f"convergence.{key}"})
    axes = dict(tickformat="~g", showgrid=True, gridcolor="rgba(120,120,120,0.30)",
                griddash="dot", showline=True, mirror=True, linecolor="#64748b")
    fig.update_xaxes(**axes)
    fig.update_yaxes(**axes)
    fig.update_layout(
        height=_coerce_int(figure_height, 780, 280, 3000), autosize=True,
        margin=dict(l=110, r=70, t=40, b=70), plot_bgcolor="white", paper_bgcolor="white",
        showlegend=multi, legend=dict(orientation="h", yanchor="bottom", y=1.06, xanchor="left", x=0.0),
    )
    _style_convergence_figure(fig, **style)
    bind_figure_text(fig, bindings)
    localize_slice_figure(fig, "ru")
    return fig


def create_nlcg_log_figure(
    iterations: list[dict[str, Any]],
    *,
    figure_height: int | float = 780,
    show_only_nrms: bool = False,
    font_family: str | None = None,
    font_size: int | float = 14,
    line_width: int | float = 2,
    marker_size: int | float = 5,
    exponent_format: str = "power",
):
    if not iterations:
        return None
    style = dict(
        font_family=font_family,
        font_size=font_size,
        line_width=line_width,
        marker_size=marker_size,
        exponent_format=exponent_format,
    )
    bindings = []
    iteration_title = message("convergence.iteration")

    def bind_trace(index, x_title, y_title, name, *, legend_name=None):
        if isinstance(name, dict):
            bindings.append({"path": ["data", index, "name"], **name})
        bindings.append({
            "path": ["data", index, "hovertemplate"],
            **message("convergence.hover", x_label=x_title, y_label=y_title,
                      name=legend_name if legend_name is not None else name),
        })

    def bind_axes(index, x_title, y_title, show_x_title):
        suffix = str(index + 1) if index else ""
        if show_x_title:
            bindings.append({"path": ["layout", f"xaxis{suffix}", "title", "text"], **x_title})
        if isinstance(y_title, dict):
            bindings.append({"path": ["layout", f"yaxis{suffix}", "title", "text"], **y_title})

    def finish(fig):
        _style_convergence_figure(fig, **style)
        bind_figure_text(fig, bindings)
        localize_slice_figure(fig, "ru")
        return fig

    if "iterations" in iterations[0] and iterations[0].get("source_type") != "log":
        convergence_files = iterations
        misfit_title = message("convergence.data_misfit")
        roughness_title = message("convergence.roughness")
        objective_title = message("convergence.objective")
        damping_title = message("convergence.damping")
        figure_height = _coerce_int(figure_height, 780, 280, 3000)
        plot_specs = [
            ("rms_iteration", "RMS", iteration_title, "rms", "#2563eb", False, False),
            ("misfit_roughness", misfit_title, roughness_title, "data_misfit", "#dc2626", True, True),
            ("data_misfit", misfit_title, iteration_title, "data_misfit", "#16a34a", True, False),
            ("model_roughness", roughness_title, iteration_title, "model_roughness", "#7c3aed", True, False),
            ("obj_func", objective_title, iteration_title, "obj_func", "#ea580c", True, False),
            ("damp", damping_title, iteration_title, "damp", "#475569", True, False),
        ]
        if show_only_nrms:
            plot_specs = [plot_specs[0]]
        rows = max(1, int(np.ceil(len(plot_specs) / 2)))
        cols = 1 if len(plot_specs) == 1 else 2
        multi_file = len(convergence_files) > 1
        file_colors = [
            "#2563eb",
            "#dc2626",
            "#16a34a",
            "#7c3aed",
            "#ea580c",
            "#0891b2",
            "#be123c",
            "#4b5563",
        ]
        iteration_numbers = [
            int(row["iteration"])
            for file_info in convergence_files
            for row in file_info.get("iterations", [])
            if row.get("iteration") is not None
        ] or [1]
        x_tickvals = _iteration_tickvals(min(iteration_numbers), max(iteration_numbers))
        fig = make_subplots(
            rows=rows,
            cols=cols,
            vertical_spacing=0.12 if rows > 1 else 0.05,
            horizontal_spacing=0.12,
        )

        for spec_index, (key, y_title, x_title, y_key, series_color, log_y, pair_plot) in enumerate(plot_specs):
            row_index = spec_index // cols + 1
            col_index = spec_index % cols + 1
            for file_index, file_info in enumerate(convergence_files):
                file_iterations = file_info.get("iterations", [])
                label = file_info.get("label") or file_info.get("filename")
                label_source = file_info.get("label_source") or label or message(
                    "convergence.file_number", number=file_index + 1
                )
                color = file_colors[file_index % len(file_colors)] if multi_file else series_color
                if pair_plot:
                    x_values = [item.get("model_roughness") for item in file_iterations]
                    y_values = [item.get("data_misfit") for item in file_iterations]
                else:
                    x_values = [item.get("iteration") for item in file_iterations]
                    y_values = [item.get(y_key) for item in file_iterations]
                valid_pairs = [
                    (x_value, y_value)
                    for x_value, y_value in zip(x_values, y_values)
                    if x_value is not None
                    and y_value is not None
                    and np.isfinite(float(x_value))
                    and np.isfinite(float(y_value))
                    and (not log_y or float(y_value) > 0.0)
                    and (not pair_plot or float(x_value) > 0.0)
                ]
                if not valid_pairs:
                    continue
                x_plot, y_plot = zip(*valid_pairs)
                trace_name = label_source if multi_file else y_title
                bind_trace(len(fig.data), x_title, y_title, trace_name, legend_name=label_source)
                fig.add_trace(
                    go.Scatter(
                        x=list(x_plot),
                        y=list(y_plot),
                        mode="lines+markers",
                        name=render_message(trace_name, "ru"),
                        legendgroup=(label or f"file {file_index + 1}") if multi_file else key,
                        showlegend=bool(multi_file and spec_index == 0),
                        line=dict(color=color, width=2),
                        marker=dict(size=6),
                    ),
                    row=row_index,
                    col=col_index,
                )

            show_x_title = row_index == rows or pair_plot
            bind_axes(spec_index, x_title, y_title, show_x_title)
            fig.update_xaxes(
                title=render_message(x_title, "ru") if show_x_title else "",
                type="log" if pair_plot else "linear",
                tickmode=None if pair_plot else "array",
                tickvals=None if pair_plot else x_tickvals,
                tickformat="~g",
                showgrid=True,
                gridcolor="rgba(120,120,120,0.30)",
                griddash="dot",
                showline=True,
                mirror=True,
                linecolor="#64748b",
                row=row_index,
                col=col_index,
            )
            fig.update_yaxes(
                title=render_message(y_title, "ru"),
                title_standoff=16,
                type="log" if log_y else "linear",
                tickformat="~g",
                exponentformat="power",
                showexponent="all",
                showgrid=True,
                gridcolor="rgba(120,120,120,0.30)",
                griddash="dot",
                showline=True,
                mirror=True,
                linecolor="#64748b",
                row=row_index,
                col=col_index,
            )

        fig.update_layout(
            height=figure_height,
            autosize=True,
            margin=dict(l=110, r=70, t=40, b=70),
            plot_bgcolor="white",
            paper_bgcolor="white",
            showlegend=multi_file,
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0.0),
        )
        return finish(fig)

    if "iterations" not in iterations[0]:
        iterations = [{"iterations": iterations}]
    return _create_modem_convergence_figure(iterations, figure_height, show_only_nrms, style)


def _style_convergence_figure(fig, *, font_family, font_size, line_width, marker_size, exponent_format):
    """«Оформление» of the «Сходимость» tab: font, lines, markers, exponents on log axes."""
    font_size = _coerce_float(font_size, 14.0, 6.0, 40.0)
    font_family = font_family if isinstance(font_family, str) and font_family.strip() else SLICE_FONT_FAMILY_DEFAULT
    fig.update_traces(
        line_width=_coerce_float(line_width, 2.0, 0.5, 8.0),
        marker_size=_coerce_float(marker_size, 5.0, 1.0, 18.0),
    )
    fig.update_layout(
        font=dict(family=font_family, size=font_size, color=_SLICE_TEXT_COLOR),
        hoverlabel=dict(font_family=font_family),
    )

    # As on «Набл./мод. кривые»: 10^n labels are drawn ~1.2x larger than plain text.
    is_power_format = exponent_format not in {"none", "E", "SI", "B"}
    log_tick_font_size = max(6.0, round(0.82 * font_size, 1)) if is_power_format else font_size

    def format_axis(axis):
        # Iteration numbers stay horizontal.
        axis.update(tickangle=0)
        if axis.type == "log":
            axis.update({"tickformat": None, **_axis_format_kwargs(exponent_format, is_log=True)})
            axis.update(tickfont_size=log_tick_font_size)

    fig.for_each_xaxis(format_axis)
    fig.for_each_yaxis(format_axis)
    return fig


def _iteration_tickvals(first: int, last: int) -> list[int]:
    """Iteration ticks: the first and the last iteration, round steps (~8 labels) between."""
    step = next((step for step in (1, 2, 5, 10, 20, 50, 100, 200, 500) if (last - first) / step <= 8), 1000)
    # Round ticks closer than half a step to the ends would overlap their labels.
    middle = [value for value in range(0, last, step) if first + step / 2 < value < last - step / 2]
    return sorted({first, *middle, last})


_MISFIT_STAT_COLORS = {
    "Q10": "#a16207",
    "Q25": "#7c3aed",
    "Q33": "#0891b2",
    "MED": "#2563eb",
    "Q67": "#dc2626",
    "Q75": "#16a34a",
    "Q90": "#ea580c",
    "L2": "#111827",
}
# Nested bands, outermost first: fills add up, thin edges keep each band readable.
_MISFIT_BANDS = (
    ("Q10", "Q90", "rgba(37,99,235,0.10)", "dot"),
    ("Q25", "Q75", "rgba(37,99,235,0.20)", "solid"),
    ("Q33", "Q67", "rgba(37,99,235,0.32)", "solid"),
)
_MISFIT_BAND_EDGE = "rgba(37,99,235,0.55)"
_MISFIT_SERIES_COLORS = (
    "#2563eb",
    "#dc2626",
    "#16a34a",
    "#7c3aed",
    "#ea580c",
    "#0891b2",
    "#be123c",
    "#4b5563",
    "#ca8a04",
    "#0f766e",
)
_MISFIT_PART_COLORS = {"Re": "#2563eb", "Im": "#dc2626"}
_RESIDUAL_HTML = "|d<sub>obs</sub> − d<sub>mod</sub>|"


def create_misfit_history_figure(
    statistics: dict,
    *,
    mode: str = "norms",
    quantity: str = "RMS",
    selected_statistics: list[str] | None = None,
    norm: str = "L2",
    view: str = "lines",
    show_overall: bool = True,
    shared_y: bool = True,
    show_n: bool = False,
    show_error: bool = True,
    vertical_gap_px: int | float = 95,
    horizontal_gap_percent: int | float = 8,
    log_comparison: dict | None = None,
    final_iteration: int | float | None = None,
    columns: int = 4,
    row_height: int | float = 250,
    y_scale: str = "auto",
    font_family: str | None = None,
    font_size: int | float = 14,
    line_width: int | float = 2,
    marker_size: int | float = 0,
    exponent_format: str = "power",
):
    """Residual norms over iterations.

    ``mode="norms"``: one panel per component part, the selected norms as lines
    or as Q25–Q75 / Q33–Q67 bands. ``mode="groups"``: one norm, the series of
    each grouped panel as lines. MSF is drawn solid and ERR dashed in the same colour.
    """
    all_stats = ("Q10", "Q25", "Q33", "MED", "Q67", "Q75", "Q90", "L2")
    stats = [name for name in all_stats if name in (selected_statistics or [])] or ["L2"]
    norm = norm if norm in all_stats else "L2"
    panels = list(statistics["panels"])
    if quantity == "RMS" and show_overall:
        overall = statistics["overall"]
        panels.append(
            {
                "name": "OVERALL",
                "title": message_text("history.overall"),
                "unit": None,
                "N": overall["N"],
                "series": [{"name": "OVERALL", "label": "OVERALL", **overall}],
            }
        )
    if not panels:
        return None
    columns = min(_coerce_int(columns, 4, 1, 6), len(panels))
    rows = int(np.ceil(len(panels) / columns))
    row_height = _coerce_float(row_height, 250.0, 150.0, 1000.0)
    # Default 95 px between rows leaves room for an «Итерация» title above the next row's title.
    vertical_gap = _coerce_float(vertical_gap_px, 95.0, 20.0, 300.0)
    horizontal_gap = _coerce_float(horizontal_gap_percent, 8.0, 1.0, 30.0) / 100.0
    bindings = [
        {
            "path": ["layout", "annotations", index, "text"],
            **message("history.panel_title", title=panel["title"], sample=f" (N={panel['N']})" if show_n else ""),
        }
        for index, panel in enumerate(panels)
    ]
    fig = make_subplots(
        rows=rows,
        cols=columns,
        subplot_titles=[
            f"{panel['title']} (N={panel['N']})" if show_n else panel["title"] for panel in panels
        ],
        vertical_spacing=min(0.3, vertical_gap / (row_height * rows)) if rows > 1 else 0.05,
        horizontal_spacing=min(horizontal_gap, 0.9 / (columns - 1)) if columns > 1 else 0.05,
    )
    x = statistics["iterations"]
    x_tickvals = _iteration_tickvals(min(x), max(x)) if x else None
    marker_size = _coerce_float(marker_size, 0.0, 0.0, 18.0)
    point_mode = "lines+markers" if marker_size > 0 else "lines"
    legend_seen = set()
    plotted_by_axis: dict = {}
    log_by_cell: dict = {}

    def panel_is_log(panel):
        if y_scale in ("log", "linear"):
            return y_scale == "log"
        # «Авто»: |Δ|/σ and impedance residuals span decades -> log; tipper and
        # interstation TF residuals are small bounded numbers -> linear.
        return quantity == "RMS" or panel["unit"] == IMPEDANCE_UNIT

    log_y = True
    iteration_title = message("convergence.iteration")
    quantities = {
        "RMS": message("history.value_normalized"),
        "MSF": message("history.value_misfit"),
        "ERR": message("history.value_error"),
    }

    def shown(values):
        return [float(v) if np.isfinite(v) and (not log_y or v > 0) else None for v in values]

    def bind_hover(metric, series):
        bindings.append({
            "path": ["data", len(fig.data), "hovertemplate"],
            **message("history.hover", iteration=iteration_title, metric=metric, series=series),
        })

    def add(row, col, values, *, name, color, metric, display_name=None, hover_label=None,
            dash="solid", mode=point_mode, legend=True, **kwargs):
        y = shown(values)
        plotted_by_axis.setdefault((row, col), []).extend(v for v in y if v is not None)
        show = legend and name not in legend_seen
        if show:
            legend_seen.add(name)
        if display_name is not None:
            bindings.append({"path": ["data", len(fig.data), "name"], **display_name})
        bind_hover(metric, hover_label if hover_label is not None else (display_name or name))
        fig.add_trace(
            go.Scatter(
                x=x,
                y=y,
                mode=mode,
                name=name,
                legendgroup=name,
                showlegend=show,
                line=dict(color=color, dash=dash),
                **kwargs,
            ),
            row=row,
            col=col,
        )

    def norm_label(stat):
        return "L2 (nRMS)" if stat == "L2" and quantity == "RMS" else stat

    def stat_label(stat, prefix=""):
        if stat == "MED" or stat.startswith("Q"):
            label = message("history.median") if stat == "MED" else message("history.quantile", stat=stat)
            return message("history.stat_label", prefix=prefix, stat=label)
        return prefix + norm_label(stat)

    quantity_keys = [("RMS", "solid", "")] if quantity == "RMS" else [("MSF", "solid", "MSF "), ("ERR", "dash", "ERR ")]
    if quantity != "RMS" and not show_error:
        quantity_keys = quantity_keys[:1]
    for index, panel in enumerate(panels):
        row, col = index // columns + 1, index % columns + 1
        suffix = str(index + 1) if index else ""
        log_y = panel_is_log(panel)
        log_by_cell[row, col] = log_y
        if mode == "norms":
            item = panel["series"][0]
            for key, dash, prefix in quantity_keys:
                if key == "ERR" and len(stats) == 1:
                    # A single ERR curve per panel: black, apart from the coloured MSF.
                    add(row, col, item[key][stats[0]], name="ERR", color=_MISFIT_STAT_COLORS["L2"],
                        metric=quantities[key], hover_label=stat_label(stats[0]), dash=dash, mode="lines")
                    continue
                values = item[key]
                remaining = list(stats)
                if view == "bands" and key == "ERR":
                    # Bands view: ERR only for the norms drawn as lines (MED, L2).
                    remaining = [stat for stat in stats if stat in ("MED", "L2")] or remaining
                if view == "bands" and key != "ERR":
                    for low, high, fill, edge_dash in _MISFIT_BANDS:
                        if low in remaining and high in remaining:
                            remaining = [stat for stat in remaining if stat not in (low, high)]
                            band_name = f"{prefix}{low}–{high}"
                            band_label = message("history.quantile_band", band=band_name)
                            add(
                                row, col, values[low], name=band_name, color=_MISFIT_BAND_EDGE, dash=edge_dash,
                                metric=quantities[key], display_name=band_label, hover_label=stat_label(low, prefix),
                                mode="lines", legend=False, meta="band",
                            )
                            add(
                                row, col, values[high], name=band_name, color=_MISFIT_BAND_EDGE, dash=edge_dash,
                                metric=quantities[key], display_name=band_label, hover_label=stat_label(high, prefix),
                                mode="lines", fill="tonexty", fillcolor=fill, meta="band",
                            )
                for stat in remaining:
                    display_name = stat_label(stat, prefix)
                    add(
                        row, col, values[stat], name=f"{prefix}{norm_label(stat)}", color=_MISFIT_STAT_COLORS[stat],
                        metric=quantities[key], display_name=display_name if isinstance(display_name, dict) else None,
                        dash=dash, mode="lines" if key == "ERR" else point_mode,
                    )
            overall_has_l2 = "L2" in stats
        else:
            # Re and Im share the observed error: one ERR curve per component in a panel.
            error_components = set(item.get("component") for item in panel["series"])
            single_error = len(error_components) == 1
            drawn_errors = set()
            for item in panel["series"]:
                component, part = item.get("component"), item.get("part")
                if component is None:
                    # Pooled series: the panel title names it; one legend entry per quantity.
                    color, line_dash, label = _MISFIT_SERIES_COLORS[0], "solid", norm_label(norm)
                elif statistics.get("grouping") == "component":
                    color, line_dash, label = _MISFIT_PART_COLORS[part], "solid", part
                else:
                    color = _MISFIT_SERIES_COLORS[COMPONENT_DISPLAY_ORDER.index(component) % len(_MISFIT_SERIES_COLORS)]
                    line_dash, label = ("dot" if part == "Im" else "solid"), item["label"]
                for key, dash, prefix in quantity_keys:
                    if key not in item:
                        continue
                    if key == "ERR":
                        if component in drawn_errors:
                            continue
                        drawn_errors.add(component)
                        if single_error:
                            name, error_color = "ERR", _MISFIT_STAT_COLORS["L2"]
                        else:
                            name, error_color = f"ERR {component_label(component)}", color
                        add(row, col, item[key][norm], name=name, color=error_color, metric=quantities[key],
                            hover_label=message("history.series_stat", series=name, stat=stat_label(norm)),
                            dash="dash", mode="lines")
                        continue
                    name = f"{prefix}{label}"
                    display_name = stat_label(norm, prefix) if component is None else name
                    add(
                        row, col, item[key][norm], name=name, color=color, metric=quantities[key],
                        display_name=display_name if isinstance(display_name, dict) else None,
                        hover_label=message("history.series_stat", series=name, stat=stat_label(norm))
                        if component is not None else None,
                        dash=line_dash, mode=point_mode,
                    )
            overall_has_l2 = norm == "L2"
        if panel["name"] == "OVERALL" and overall_has_l2 and log_comparison and statistics.get("selection_is_full"):
            logged_rms = message("history.log_rms")
            bindings.append({"path": ["data", len(fig.data), "name"], **logged_rms})
            bind_hover(logged_rms, "")
            fig.add_trace(
                go.Scatter(
                    x=log_comparison["iterations"],
                    y=log_comparison["log_rms"],
                    mode="markers",
                    name=render_message(logged_rms, "ru"),
                    marker=dict(color="#94a3b8", symbol="circle-open"),
                ),
                row=row,
                col=col,
            )
        if quantity == "RMS":
            y_title = f"{_RESIDUAL_HTML} / σ" if col == 1 or not shared_y else ""
        else:
            y_source = message(
                "history.axis_with_unit",
                quantity=message("history.msf_axis", residual=_RESIDUAL_HTML) if show_error else _RESIDUAL_HTML,
                unit=message("history.dimensionless") if panel["unit"] == DIMENSIONLESS_UNIT else panel["unit"] or "",
            )
            bindings.append({"path": ["layout", f"yaxis{suffix}", "title", "text"], **y_source})
            y_title = render_message(y_source, "ru")
        fig.update_yaxes(
            title=y_title,
            type="log" if log_y else "linear",
            tickformat="~g",
            showgrid=True,
            gridcolor="rgba(120,120,120,0.30)",
            griddash="dot",
            showline=True,
            mirror=True,
            linecolor="#64748b",
            row=row,
            col=col,
        )
        show_iteration_title = index + columns >= len(panels)
        if show_iteration_title:
            bindings.append({"path": ["layout", f"xaxis{suffix}", "title", "text"], **iteration_title})
        fig.update_xaxes(
            title=render_message(iteration_title, "ru") if show_iteration_title else "",
            tickmode="array",
            tickvals=x_tickvals,
            tickformat="~g",
            showgrid=True,
            gridcolor="rgba(120,120,120,0.30)",
            griddash="dot",
            showline=True,
            mirror=True,
            linecolor="#64748b",
            row=row,
            col=col,
        )
        if final_iteration is not None:
            fig.add_vline(x=final_iteration, line=dict(color="#64748b", dash="dot", width=1), row=row, col=col)

    if shared_y:
        # One Y range per unit: RMS panels all share one, MSF panels share it by unit.
        scale_groups: dict = {}
        for index, panel in enumerate(panels):
            cell = (index // columns + 1, index % columns + 1)
            scale_key = panel["unit"] if quantity != "RMS" else "r"
            scale_groups.setdefault((scale_key, log_by_cell[cell]), []).append(cell)
        for cells in scale_groups.values():
            values = [value for cell in cells for value in plotted_by_axis.get(cell, [])]
            if not values:
                continue
            low, high = min(values), max(values)
            if log_by_cell[cells[0]]:
                low, high = np.log10(low), np.log10(high)
                pad = max(high - low, 0.1) * 0.05
                y_range = [low - pad, high + pad]
            else:
                y_range = [0.0, high * 1.05 if high > 0 else 1.0]
            for row, col in cells:
                fig.update_yaxes(range=y_range, row=row, col=col)

    fig.update_layout(
        height=int(_coerce_float(row_height, 250.0, 150.0, 1000.0) * rows) + 90,
        autosize=True,
        margin=dict(l=100, r=40, t=80, b=60),
        plot_bgcolor="white",
        paper_bgcolor="white",
        legend=dict(orientation="h", yanchor="bottom", y=1.0 + 60 / (_coerce_float(row_height, 250.0, 150.0, 1000.0) * rows), xanchor="left", x=0.0),
    )
    _style_convergence_figure(
        fig,
        font_family=font_family,
        font_size=font_size,
        line_width=line_width,
        marker_size=max(marker_size, 1.0),
        exponent_format=exponent_format,
    )
    fig.update_traces(line_width=0.8, selector=dict(meta="band"))
    bind_figure_text(fig, bindings)
    localize_slice_figure(fig, "ru")
    return fig


def export_profile_map_perpendicular(
    output_file=None, clip_bounds=None, max_depth_auto=True, sample_distance=None
):
    """
    Экспорт карты профиля с усреднением двух ячеек перпендикулярно направлению профиля.

    Parameters
    ----------
    sample_distance : float, optional
        Расстояние между точками выборки вдоль профиля в км.
        Если None, используется средний размер ячейки модели.
    """

    if cache_dataset is None:
        return None, "❌ Ошибка: Модель не загружена"

    if model_data is None or len(model_data.stations) == 0:
        return None, "❌ Ошибка: Профиль не загружен"

    try:

        dims = cache_dataset.GetDimensions()
        logger.info(f"Размеры модели: {dims}")

        x_coords = np.array(
            [cache_dataset.GetXCoordinates().GetValue(i) for i in range(dims[0])]
        )
        y_coords = np.array(
            [cache_dataset.GetYCoordinates().GetValue(i) for i in range(dims[1])]
        )
        z_coords = np.array(
            [cache_dataset.GetZCoordinates().GetValue(i) for i in range(dims[2])]
        )

        if sample_distance is None:
            cell_size_x = np.min(np.diff(x_coords))
            cell_size_y = np.min(np.diff(y_coords))
            sample_distance = min(cell_size_x, cell_size_y) * 0.5

        logger.info(f"Расстояние выборки: {sample_distance:.3f} км")

        resistivity_array = cache_dataset.GetCellData().GetScalars("resistivity")
        if resistivity_array is None:
            resistivity_array = cache_dataset.GetCellData().GetScalars()
            if resistivity_array is None:
                resistivity_array = cache_dataset.GetPointData().GetScalars()

        if resistivity_array is None:
            return None, "❌ Ошибка: Не найдены данные сопротивления"

        resistivity_data = np.array(
            [
                resistivity_array.GetValue(i)
                for i in range(resistivity_array.GetNumberOfTuples())
            ]
        )

        n_cells_x, n_cells_y, n_cells_z = dims[0] - 1, dims[1] - 1, dims[2] - 1
        resistivity_3d = resistivity_data.reshape(n_cells_z, n_cells_y, n_cells_x)

        z_coords_work = z_coords.copy()
        if max_depth_auto:
            mean_depth = np.mean(z_coords)
            deeper_indices = np.where(z_coords > mean_depth)[0]
            if len(deeper_indices) > 0:
                max_depth_idx = deeper_indices[0]
                z_coords_work = z_coords[: max_depth_idx + 1]
                resistivity_3d = resistivity_3d[:max_depth_idx, :, :]
                logger.info(f"Автоматическая глубина: до {z_coords_work[-1]:.1f} км")

        profile_points = np.array(model_data.coordinates)
        if profile_points.shape[1] == 3:
            profile_points_2d = profile_points[:, :2]
        else:
            profile_points_2d = profile_points.copy()

        start_point = profile_points_2d[0]
        end_point = profile_points_2d[-1]
        dx = end_point[0] - start_point[0]
        dy = end_point[1] - start_point[1]

        if dy < 0 or (abs(dy) < abs(dx) and dx < 0):
            profile_points_2d = profile_points_2d[::-1]
            logger.info("Профиль развернут для северного направления")

        logger.info(
            f"Профиль: от ({profile_points_2d[0,0]:.1f}, {profile_points_2d[0,1]:.1f}) до ({profile_points_2d[-1,0]:.1f}, {profile_points_2d[-1,1]:.1f})"
        )

        overall_direction = np.array(
            [
                profile_points_2d[-1, 0] - profile_points_2d[0, 0],
                profile_points_2d[-1, 1] - profile_points_2d[0, 1],
            ]
        )

        overall_length = np.linalg.norm(overall_direction)
        if overall_length > 0:
            overall_direction = overall_direction / overall_length

        perpendicular_direction = np.array(
            [-overall_direction[1], overall_direction[0]]
        )

        logger.info(
            f"Общее направление профиля: ({overall_direction[0]:.3f}, {overall_direction[1]:.3f})"
        )
        logger.info(
            f"Перпендикулярное направление: ({perpendicular_direction[0]:.3f}, {perpendicular_direction[1]:.3f})"
        )

        def generate_profile_line_points(stations, sample_distance):
            all_points = [stations[0]]
            all_distances = [0.0]

            for start_point, end_point in zip(stations[:-1], stations[1:]):

                segment_length = np.sqrt(
                    (end_point[0] - start_point[0]) ** 2
                    + (end_point[1] - start_point[1]) ** 2
                )

                num_points = max(1, int(segment_length / sample_distance))

                for j in range(1, num_points + 1):
                    t = j / num_points
                    interp_x = start_point[0] + t * (end_point[0] - start_point[0])
                    interp_y = start_point[1] + t * (end_point[1] - start_point[1])

                    if len(all_points) > 0:
                        dist_increment = np.sqrt(
                            (interp_x - all_points[-1][0]) ** 2
                            + (interp_y - all_points[-1][1]) ** 2
                        )
                        all_distances.append(all_distances[-1] + dist_increment)

                    all_points.append([interp_x, interp_y])

            return np.array(all_points), np.array(all_distances)

        profile_line_points, profile_distances = generate_profile_line_points(
            profile_points_2d, sample_distance
        )

        logger.info(f"Сгенерировано точек вдоль профиля: {len(profile_line_points)}")

        profile_data = []

        logger.info(
            f"Обработка {len(z_coords_work)-1} слоев глубины для {len(profile_line_points)} точек..."
        )

        for z_idx in range(min(len(z_coords_work) - 1, resistivity_3d.shape[0])):
            z_depth = z_coords_work[z_idx]

            if z_idx % 10 == 0:
                logger.info(f"Слой {z_idx+1}: глубина {z_depth:.1f} км")

            resistivity_slice = resistivity_3d[z_idx, :, :]

            for i, profile_point in enumerate(profile_line_points):

                result = find_n_perpendicular_cells(
                    profile_point,
                    perpendicular_direction,
                    x_coords,
                    y_coords,
                    resistivity_slice,
                )

                if (
                    result["success"]
                    and not np.isnan(result["avg_value"])
                    and result["avg_value"] > 0
                ):
                    cell1_value = result.get("cell1_value", result["avg_value"])
                    cell2_value = result.get("cell2_value", result["avg_value"])
                    cell1_x = result.get("cell1_x", profile_point[0])
                    cell1_y = result.get("cell1_y", profile_point[1])
                    cell2_x = result.get("cell2_x", profile_point[0])
                    cell2_y = result.get("cell2_y", profile_point[1])
                    profile_data.append(
                        [
                            profile_distances[i],
                            profile_point[0],
                            profile_point[1],
                            z_depth,
                            result["avg_value"],
                            np.log10(result["avg_value"]),
                            cell1_value,
                            np.log10(cell1_value),
                            cell1_x,
                            cell1_y,
                            cell2_value,
                            np.log10(cell2_value),
                            cell2_x,
                            cell2_y,
                        ]
                    )

        profile_data = np.array(profile_data)
        logger.info(f"Сформировано {len(profile_data)} точек данных")

        if len(profile_data) == 0:
            return None, "❌ Ошибка: Не удалось сформировать данные профиля"

        header = "X_Distance(km) X(km) Y(km) Z(km) ResMean(Ohm*m) Log10(ResMean) ResOne(Ohm*m) Log10(ResOne) XOne YOne ResTwo(Ohm*m) Log10(ResTwo) XTwo YTwo"

        np.savetxt(
            output_file,
            profile_data,
            fmt="%.3f %g %g %g %.1f %.1f %.1f %.1f %g %g %.1f %.1f %g %g",
            header=header,
            comments="",
        )

        status_msg = f"✅ Экспорт завершен: {len(profile_data)} точек → {output_file}"
        logger.info(status_msg)

        return profile_data, status_msg

    except Exception as e:
        import traceback

        error_msg = f"❌ Ошибка экспорта: {str(e)}"
        logger.error(error_msg)
        traceback.print_exc()
        return None, error_msg


def export_vertical_profile_at_station(station, step_format=True):
    """Текст файла Rho(Z) для колонки ячеек модели под пунктом МТЗ.

    Returns (text, message): text - содержимое файла (None при ошибке),
    message - сообщение для интерфейса.
    step_format=True - ступенчатый вид (кровля и подошва каждой ячейки).
    """
    if cache_dataset is None:
        return None, message_text("slice.rhoz_no_model")
    if not cache_dataset.IsA("vtkRectilinearGrid"):
        return None, message_text("slice.rhoz_rectilinear_only")

    dims = cache_dataset.GetDimensions()
    x_coords = vtk_to_numpy(cache_dataset.GetXCoordinates()).astype(float)
    y_coords = vtk_to_numpy(cache_dataset.GetYCoordinates()).astype(float)
    z_coords = vtk_to_numpy(cache_dataset.GetZCoordinates()).astype(float)

    resistivity_array = cache_dataset.GetCellData().GetScalars("resistivity")
    if resistivity_array is None:
        resistivity_array = cache_dataset.GetCellData().GetScalars()
    n_cells = (dims[0] - 1) * (dims[1] - 1) * (dims[2] - 1)
    if resistivity_array is None or resistivity_array.GetNumberOfTuples() != n_cells:
        return None, message_text("slice.rhoz_missing_resistivity")

    resistivity_3d = vtk_to_numpy(resistivity_array).astype(float).reshape(
        dims[2] - 1, dims[1] - 1, dims[0] - 1
    )
    x_centers = (x_coords[:-1] + x_coords[1:]) / 2
    y_centers = (y_coords[:-1] + y_coords[1:]) / 2
    x_idx = int(np.argmin(np.abs(x_centers - float(station.x))))
    y_idx = int(np.argmin(np.abs(y_centers - float(station.y))))
    rho_profile = resistivity_3d[:, y_idx, x_idx]

    lines = []
    if step_format:
        lines.append("Rho (Ohm·m)\tZ (km)")
        for i, rho in enumerate(rho_profile):
            lines.append(f"{rho:.6f}\t{z_coords[i]:.6f}")
            lines.append(f"{rho:.6f}\t{z_coords[i + 1]:.6f}")
    else:
        lines.append("# Rho (Ohm·m)\tZ_center (km)")
        z_centers = (z_coords[:-1] + z_coords[1:]) / 2
        for z, rho in zip(z_centers, rho_profile):
            lines.append(f"{rho:.6f}\t{z:.6f}")

    status = message_text(
        "slice.rhoz_exported", station=STATION_NAMES.label(station),
        x=float(x_centers[x_idx]), y=float(y_centers[y_idx]), count=len(rho_profile),
    )
    logger.info(status)
    return "\n".join(lines) + "\n", status
