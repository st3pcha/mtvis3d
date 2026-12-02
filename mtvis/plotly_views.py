import time
from typing import Any, Dict, List
from pathlib import Path

import numpy as np
import plotly.graph_objects as go

from mtvis import color_scales
from mtvis.mt_data_structures import ordered_component_names
from mtvis.dhexa_planner import cuboid_plan_view_polygon
from mtvis.i18n import MessageText, get_labels, message, message_text, translate
from mtvis.slice_i18n import bind_figure_text, localize_slice_figure


DEFAULT_COLORSCALE = color_scales.DEFAULT_SCALE
PLOTLY_RU_DICTIONARY = {
    text: translate(key, "ru")
    for key, text in get_labels("en").items()
    if key.startswith("curves.modebar.") or key in ("vis.tool.draw_open_path", "builder.modebar_reset_view")
}


def get_custom_color_map(
    name: str | None, nodes: list[float] | None = None, invert: bool = False
):
    """Plotly-шкала [(узел, цвет), ...]; см. color_scales.scale_stops."""
    if name not in color_scales.SCALES:
        name = DEFAULT_COLORSCALE
    return color_scales.scale_stops(name, nodes=nodes, invert=invert)


# Only the node lines of the colour-bar editor can be dragged.
COLORBAR_EDITOR_CONFIG = {
    "editable": True,
    "edits": {
        "shapePosition": True,
        "titleText": False,
        "axisTitleText": False,
        "annotationText": False,
        "annotationPosition": False,
    },
    "displayModeBar": False,
    "scrollZoom": False,
}


def make_colorbar_editor_figure(colors: List[str], nodes: list[float]):
    x = np.linspace(0, 1, 256)
    z = x[np.newaxis, :]
    colorscale = list(map(list, zip(nodes, colors)))

    fig = go.Figure(
        data=go.Heatmap(
            z=z,
            x=x,
            y=[0, 1],
            colorscale=colorscale,
            showscale=False,
            hoverinfo="skip",
        )
    )

    shapes = [
        dict(
            type="line",
            x0=p,
            x1=p,
            y0=0,
            y1=1,
            xref="x",
            yref="paper",
            line=dict(color="rgba(0,0,0,0.9)", width=2),
            layer="above",
        )
        for p in nodes[1:-1]
    ]

    fig.update_layout(
        shapes=shapes,
        dragmode=False,
        margin=dict(l=4, r=4, t=4, b=4),
        height=60,
        xaxis=dict(
            range=[0, 1],
            fixedrange=True,
            showticklabels=False,
            showgrid=False,
            zeroline=False,
        ),
        yaxis=dict(
            range=[0, 1],
            fixedrange=True,
            showticklabels=False,
            showgrid=False,
            zeroline=False,
        ),
        title=None,
        annotations=[],
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )

    return fig


CMAP_DEFAULT_NODES = {name: color_scales.default_nodes(name) for name in color_scales.SCALES}


def move_colorscale_nodes(
    stops: list[float] | None,
    name: str | None,
    moved: dict[int, float],
    invert: bool = False,
) -> list[float] | None:
    """Узлы шкалы после перетаскивания линий редактора (или None).

    moved - {индекс линии: новая позиция}; линия i редактора - это
    внутренний узел i + 1 отображаемой (возможно, инвертированной) шкалы.
    Индексы вне шкалы (устаревшие после смены шкалы) пропускаются.
    """
    stored = [node for node, _ in get_custom_color_map(name, nodes=stops)]
    shown = [node for node, _ in get_custom_color_map(name, nodes=stops, invert=invert)]
    last = len(shown) - 1
    eps = max(1e-6, 1.0 / (5000 * max(1, last - 1)))
    changed = False
    for index in sorted(moved):
        if not 0 <= index < last - 1 or not np.isfinite(moved[index]):
            continue
        j = index + 1
        shown[j] = min(max(float(moved[index]), shown[j - 1] + eps), shown[j + 1] - eps)
        # Only the moved node changes, so untouched nodes keep exact values.
        stored[last - j if invert else j] = 1.0 - shown[j] if invert else shown[j]
        changed = True
    return stored if changed else None


import logging
import time
from mtvis import io_parsers
from mtvis.mt_data_structures import MTDataset, StationData

logger = logging.getLogger(__name__)
project_stations_to_model_xy_m = None
DEFAULT_BASEMAP_STYLE = "carto-voyager"
SUPPORTED_BASEMAP_STYLES = {
    "basic",
    "carto-darkmatter",
    "carto-darkmatter-nolabels",
    "carto-positron",
    "carto-positron-nolabels",
    "carto-voyager",
    "carto-voyager-nolabels",
    "dark",
    "light",
    "open-street-map",
    "outdoors",
    "satellite",
    "satellite-streets",
    "streets",
    "white-bg",
}

def configure_map_runtime(*, project_stations_to_model_xy_m_fn=None, logger_obj=None):
    global project_stations_to_model_xy_m
    global logger
    if project_stations_to_model_xy_m_fn is not None:
        project_stations_to_model_xy_m = project_stations_to_model_xy_m_fn
    if logger_obj is not None:
        logger = logger_obj


def normalize_basemap_style(style: str | None) -> str:
    if style in SUPPORTED_BASEMAP_STYLES:
        return str(style)
    return DEFAULT_BASEMAP_STYLE


def _valid_station_mask(
    lats: np.ndarray,
    lons: np.ndarray,
) -> np.ndarray:
    mask = np.isfinite(lats) & np.isfinite(lons)
    mask &= (lats >= -90.0) & (lats <= 90.0)
    mask &= (lons >= -180.0) & (lons <= 180.0)
    # Treat (0,0) as likely missing fallback for EDI metadata.
    mask &= ~((np.abs(lats) < 1e-12) & (np.abs(lons) < 1e-12))
    return mask


def _estimate_map_zoom_from_extent(
    min_lat: float,
    max_lat: float,
    min_lon: float,
    max_lon: float,
) -> float:
    lat_span = max(0.0, max_lat - min_lat)
    lon_span = max(0.0, max_lon - min_lon)

    # Convert longitude span to equivalent latitude span near current latitude.
    mid_lat = 0.5 * (min_lat + max_lat)
    lon_span_equiv = lon_span * max(np.cos(np.deg2rad(mid_lat)), 0.2)
    span = max(lat_span, lon_span_equiv)

    if span <= 0.01:
        return 13
    if span <= 0.03:
        return 12
    if span <= 0.08:
        return 11
    if span <= 0.2:
        return 10
    if span <= 0.5:
        return 9
    if span <= 1.0:
        return 8
    if span <= 2.0:
        return 7
    if span <= 4.0:
        return 6
    if span <= 8.0:
        return 5
    return 4


def _core_bounds_xy_from_model(model: Dict[str, Any] | None) -> tuple[float, float, float, float] | None:
    if not isinstance(model, dict):
        return None

    dx = np.asarray(model.get("dx", np.array([])), dtype=float)
    dy = np.asarray(model.get("dy", np.array([])), dtype=float)
    core_nx = int(model.get("core_nx", 0) or 0)
    core_ny = int(model.get("core_ny", 0) or 0)
    origin = model.get("origin", (0.0, 0.0, 0.0))
    if dx.size == 0 or dy.size == 0 or core_nx <= 0 or core_ny <= 0:
        return None

    pad_x = max(0, (int(dx.size) - core_nx) // 2)
    pad_y = max(0, (int(dy.size) - core_ny) // 2)
    ox = float(origin[0]) if len(origin) > 0 else 0.0
    oy = float(origin[1]) if len(origin) > 1 else 0.0

    core_x_min = ox + float(np.sum(dx[:pad_x]))
    core_x_max = core_x_min + float(np.sum(dx[pad_x : pad_x + core_nx]))
    core_y_min = oy + float(np.sum(dy[:pad_y]))
    core_y_max = core_y_min + float(np.sum(dy[pad_y : pad_y + core_ny]))
    return core_x_min, core_x_max, core_y_min, core_y_max


def _model_bounds_xy_from_model(model: Dict[str, Any] | None) -> tuple[float, float, float, float] | None:
    if not isinstance(model, dict):
        return None

    dx = np.asarray(model.get("dx", np.array([])), dtype=float)
    dy = np.asarray(model.get("dy", np.array([])), dtype=float)
    origin = model.get("origin", (0.0, 0.0, 0.0))
    if dx.size == 0 or dy.size == 0:
        return None

    ox = float(origin[0]) if len(origin) > 0 else 0.0
    oy = float(origin[1]) if len(origin) > 1 else 0.0
    return (
        ox,
        ox + float(np.sum(dx)),
        oy,
        oy + float(np.sum(dy)),
    )


_OUTLINE_DENSIFY_PER_EDGE = 48
MAX_OUTLINE_LAT_SPAN_DEG = 60.0
MAX_OUTLINE_LON_SPAN_DEG = 90.0
MAX_OUTLINE_ABS_LAT_DEG = 85.0


def _densify_rect_perimeter(
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    n_per_edge: int = _OUTLINE_DENSIFY_PER_EDGE,
) -> tuple[np.ndarray, np.ndarray]:
    """Return a closed, densified rectangle perimeter."""
    t = np.linspace(0.0, 1.0, int(max(1, n_per_edge)) + 1)
    bottom_x = x_min + (x_max - x_min) * t
    bottom_y = np.full_like(t, y_min)
    right_x = np.full_like(t, x_max)
    right_y = y_min + (y_max - y_min) * t
    top_x = x_max + (x_min - x_max) * t
    top_y = np.full_like(t, y_max)
    left_x = np.full_like(t, x_min)
    left_y = y_max + (y_min - y_max) * t
    x_values = np.concatenate(
        (bottom_x, right_x[1:], top_x[1:], left_x[1:])
    )
    y_values = np.concatenate(
        (bottom_y, right_y[1:], top_y[1:], left_y[1:])
    )
    return x_values.astype(float), y_values.astype(float)


def _outline_geographically_drawable(
    lat: np.ndarray,
    lon: np.ndarray,
) -> bool:
    if lat.size == 0 or lon.size == 0:
        return False
    if not (np.all(np.isfinite(lat)) and np.all(np.isfinite(lon))):
        return False
    if float(np.max(np.abs(lat))) >= MAX_OUTLINE_ABS_LAT_DEG:
        return False
    if float(np.ptp(lat)) > MAX_OUTLINE_LAT_SPAN_DEG:
        return False
    if float(np.ptp(lon)) > MAX_OUTLINE_LON_SPAN_DEG:
        return False
    return True


def _project_rect_bounds_to_latlon(
    *,
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    center_east: Any,
    center_north: Any,
    epsg: Any,
    what: str,
) -> tuple[np.ndarray, np.ndarray]:
    local_east, local_north = _densify_rect_perimeter(
        x_min,
        x_max,
        y_min,
        y_max,
    )
    projected = io_parsers.model_local_bounds_to_latlon(
        local_east,
        local_north,
        center_east,
        center_north,
        epsg,
    )
    if projected is None:
        logger.warning(
            "Карта: не удалось спроецировать %s в lat/lon; контур не отображён.",
            what,
        )
        return np.array([], dtype=float), np.array([], dtype=float)
    lat, lon = projected
    if not _outline_geographically_drawable(lat, lon):
        logger.warning(
            "Карта: %s слишком велик(а) для корректного отображения; "
            "контур не отображён.",
            what,
        )
        return np.array([], dtype=float), np.array([], dtype=float)
    return lat, lon


def _outline_latlon_from_local_bounds(
    *,
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    core_model: Dict[str, Any] | None,
    what: str,
) -> tuple[np.ndarray, np.ndarray]:
    if not isinstance(core_model, dict):
        logger.warning("Карта: нет модели; %s не отображён.", what)
        return np.array([], dtype=float), np.array([], dtype=float)
    return _project_rect_bounds_to_latlon(
        x_min=x_min,
        x_max=x_max,
        y_min=y_min,
        y_max=y_max,
        center_east=core_model.get("center_east"),
        center_north=core_model.get("center_north"),
        epsg=core_model.get("projection_epsg"),
        what=what,
    )


def _core_outline_latlon_from_model(
    core_model: Dict[str, Any] | None,
) -> tuple[np.ndarray, np.ndarray]:
    bounds = _core_bounds_xy_from_model(core_model)
    if bounds is None:
        logger.warning("Карта: нет данных ядра сетки; контур не отображён.")
        return np.array([], dtype=float), np.array([], dtype=float)
    core_x_min, core_x_max, core_y_min, core_y_max = bounds
    return _outline_latlon_from_local_bounds(
        x_min=core_x_min,
        x_max=core_x_max,
        y_min=core_y_min,
        y_max=core_y_max,
        core_model=core_model,
        what="ядро сетки модели",
    )


def _model_outline_latlon_from_model(
    core_model: Dict[str, Any] | None,
) -> tuple[np.ndarray, np.ndarray]:
    bounds = _model_bounds_xy_from_model(core_model)
    if bounds is None:
        return np.array([], dtype=float), np.array([], dtype=float)
    model_x_min, model_x_max, model_y_min, model_y_max = bounds
    return _outline_latlon_from_local_bounds(
        x_min=model_x_min,
        x_max=model_x_max,
        y_min=model_y_min,
        y_max=model_y_max,
        core_model=core_model,
        what="вся сетка модели",
    )


def _project_local_polygon_to_latlon(
    east_km: np.ndarray,
    north_km: np.ndarray,
    core_model: Dict[str, Any],
) -> tuple[np.ndarray, np.ndarray]:
    projected = io_parsers.model_local_bounds_to_latlon(
        np.asarray(east_km, dtype=float) * 1000.0,
        np.asarray(north_km, dtype=float) * 1000.0,
        core_model.get("center_east"),
        core_model.get("center_north"),
        core_model.get("projection_epsg"),
    )
    if projected is None:
        return np.array([], dtype=float), np.array([], dtype=float)
    return projected


def _add_dhexa_map_layers(
    fig: go.Figure,
    bindings: list[dict],
    *,
    core_model: Dict[str, Any],
    stations: list,
    dhexa_plan: Dict[str, Any] | None,
    obs_site_template: Dict[str, Any] | None,
    show_cuboids: bool,
    show_obs_site: bool,
) -> None:
    if not isinstance(dhexa_plan, dict):
        return
    if show_cuboids:
        palette = ["#dc2626", "#ea580c", "#d97706", "#7c3aed", "#2563eb"]
        cuboids = dhexa_plan["cuboids"]
        for index, item in enumerate(cuboids["items"]):
            east_km, north_km = cuboid_plan_view_polygon(cuboids, item)
            lat, lon = _project_local_polygon_to_latlon(east_km, north_km, core_model)
            if not lat.size:
                continue
            trace_index = len(fig.data)
            bindings.extend((
                {"path": ["data", trace_index, "name"], **message("dhexa.map_global", level=index)},
                {"path": ["data", trace_index, "hovertemplate"], **message(
                    "dhexa.map_cuboid_hover", level=index,
                    purpose=message("dhexa.core" if index == 0 else "dhexa.transition"),
                    lh=item["lh_km"], a=item["a_km"], b=item["b_km"], c=item["c_km"],
                    x=cuboids["center_x_km"], y=cuboids["center_y_km"], z=cuboids["center_z_km"],
                    rotation=cuboids["rotation_deg"],
                )},
            ))
            fig.add_trace(
                go.Scattermap(
                    lat=lat,
                    lon=lon,
                    mode="lines",
                    line={"color": palette[index % len(palette)], "width": 3 if index == 0 else 2},
                )
            )
    if not (show_obs_site and isinstance(obs_site_template, dict)):
        return
    center_east = float(core_model.get("center_east", 0.0) or 0.0)
    center_north = float(core_model.get("center_north", 0.0) or 0.0)
    for level, item in enumerate(obs_site_template.get("items") or []):
        half = 0.5 * float(item["length_km"])
        all_lat: list[float | None] = []
        all_lon: list[float | None] = []
        for station in stations:
            try:
                east = (float(station.x) - center_east) / 1000.0
                north = (float(station.y) - center_north) / 1000.0
            except (TypeError, ValueError):
                continue
            if not np.isfinite(east) or not np.isfinite(north):
                continue
            east_values = np.array([east - half, east + half, east + half, east - half, east - half])
            north_values = np.array([north - half, north - half, north + half, north + half, north - half])
            lat, lon = _project_local_polygon_to_latlon(east_values, north_values, core_model)
            if lat.size:
                all_lat.extend([*lat, None])
                all_lon.extend([*lon, None])
        if all_lat:
            trace_index = len(fig.data)
            bindings.extend((
                {"path": ["data", trace_index, "name"], **message("dhexa.map_obs", level=level)},
                {"path": ["data", trace_index, "hovertemplate"], **message(
                    "dhexa.map_obs_hover", level=level, length=item["length_km"],
                    lh=item["lh_km"], oblateness=item["oblateness"],
                )},
            ))
            fig.add_trace(
                go.Scattermap(
                    lat=all_lat,
                    lon=all_lon,
                    mode="lines",
                    line={"color": "rgba(13,148,136,0.8)", "width": 1 + (level == 0)},
                )
            )


def _topography_outline_latlon(
    topography_meta: Dict[str, Any] | None,
    core_model: Dict[str, Any] | None,
) -> tuple[np.ndarray, np.ndarray]:
    if not isinstance(topography_meta, dict):
        return np.array([], dtype=float), np.array([], dtype=float)

    if str(topography_meta.get("coordinate_system", "")).lower() == "geographic":
        try:
            lon_min = float(topography_meta["input_x_min"])
            lon_max = float(topography_meta["input_x_max"])
            lat_min = float(topography_meta["input_y_min"])
            lat_max = float(topography_meta["input_y_max"])
        except (KeyError, TypeError, ValueError):
            logger.warning("Карта: нет исходных границ geographic-рельефа.")
            return np.array([], dtype=float), np.array([], dtype=float)
        lat = np.array([lat_min, lat_max, lat_max, lat_min, lat_min], dtype=float)
        lon = np.array([lon_min, lon_min, lon_max, lon_max, lon_min], dtype=float)
        if not _outline_geographically_drawable(lat, lon):
            logger.warning("Карта: контур geographic-рельефа слишком велик.")
            return np.array([], dtype=float), np.array([], dtype=float)
        return lat, lon

    try:
        x_min = float(topography_meta.get("x_min", np.nan))
        x_max = float(topography_meta.get("x_max", np.nan))
        y_min = float(topography_meta.get("y_min", np.nan))
        y_max = float(topography_meta.get("y_max", np.nan))
    except (TypeError, ValueError):
        return np.array([], dtype=float), np.array([], dtype=float)

    if not (
        np.isfinite(x_min)
        and np.isfinite(x_max)
        and np.isfinite(y_min)
        and np.isfinite(y_max)
        and x_max > x_min
        and y_max > y_min
    ):
        return np.array([], dtype=float), np.array([], dtype=float)

    epsg = core_model.get("projection_epsg") if isinstance(core_model, dict) else None
    return _project_rect_bounds_to_latlon(
        x_min=x_min,
        x_max=x_max,
        y_min=y_min,
        y_max=y_max,
        center_east=0.0,
        center_north=0.0,
        epsg=epsg,
        what="контур файла рельефа",
    )


RELIEF_CMIN_M = -4000.0
RELIEF_CMAX_M = 4500.0
TOPOGRAPHY_DISPLAY_MAX_POINTS = 16000
RELIEF_COLORSCALE: list[list[Any]] = [
    [0.0000000000, "rgb(102,0,204)"],
    [0.1764705882, "rgb(11,19,137)"],
    [0.4697142857, "rgb(153,255,255)"],
    [0.4705882353, "rgb(125,162,64)"],
    [0.4822857143, "rgb(145,176,108)"],
    [0.5017142857, "rgb(246,205,149)"],
    [0.5268571429, "rgb(228,180,118)"],
    [0.5945634260, "rgb(197,164,132)"],
    [0.6948571429, "rgb(187,164,150)"],
    [1.0000000000, "rgb(255,255,255)"],
]


def _topography_downsample_indices(count: int, stride: int) -> np.ndarray:
    if count <= 0:
        return np.array([], dtype=int)
    if stride <= 1:
        return np.arange(count, dtype=int)
    return np.unique(np.concatenate((np.arange(0, count, stride, dtype=int), np.array([count - 1], dtype=int))))


def _topography_marker_size(stride: int) -> int:
    if stride <= 1:
        return 12
    if stride <= 2:
        return 10
    if stride <= 4:
        return 8
    return 6


def _topography_raster_trace(
    stations: list[StationData],
    topography_grid: Dict[str, Any] | None,
    core_model: Dict[str, Any] | None,
) -> go.Scattermap | None:
    _ = stations
    if not isinstance(topography_grid, dict):
        return None

    try:
        x_values = np.asarray(topography_grid.get("x_values", []), dtype=float)
        y_values = np.asarray(topography_grid.get("y_values", []), dtype=float)
        z_grid = np.asarray(topography_grid.get("z_grid", []), dtype=float)
    except (TypeError, ValueError):
        return None

    if x_values.size == 0 or y_values.size == 0 or z_grid.size == 0:
        return None
    if z_grid.shape != (y_values.size, x_values.size):
        return None

    total_points = int(x_values.size * y_values.size)
    stride = (
        max(
            1,
            int(
                np.ceil(
                    np.sqrt(total_points / TOPOGRAPHY_DISPLAY_MAX_POINTS)
                )
            ),
        )
        if total_points > TOPOGRAPHY_DISPLAY_MAX_POINTS
        else 1
    )
    x_idx = _topography_downsample_indices(int(x_values.size), stride)
    y_idx = _topography_downsample_indices(int(y_values.size), stride)
    if x_idx.size == 0 or y_idx.size == 0:
        return None

    z_view = z_grid[np.ix_(y_idx, x_idx)]
    station_epsg = (
        core_model.get("projection_epsg")
        if isinstance(core_model, dict)
        else None
    )
    display_latlon = io_parsers._topography_display_latlon(
        meta=topography_grid.get("meta", {}),
        x_values=x_values,
        y_values=y_values,
        x_idx=x_idx,
        y_idx=y_idx,
        station_epsg=station_epsg,
    )
    if display_latlon is None:
        return None
    lat_grid, lon_grid = display_latlon
    flat_lat = np.asarray(lat_grid, dtype=float).ravel()
    flat_lon = np.asarray(lon_grid, dtype=float).ravel()
    flat_z = z_view.ravel()
    valid = np.isfinite(flat_lat) & np.isfinite(flat_lon) & np.isfinite(flat_z)
    if np.count_nonzero(valid) == 0:
        return None

    z_valid = flat_z[valid]
    marker_size = _topography_marker_size(stride)

    return go.Scattermap(
        lat=flat_lat[valid],
        lon=flat_lon[valid],
        mode="markers",
        marker={
            "size": marker_size,
            "allowoverlap": True,
            "color": z_valid,
            "colorscale": RELIEF_COLORSCALE,
            "cmin": RELIEF_CMIN_M,
            "cmax": RELIEF_CMAX_M,
            "opacity": 0.78,
            "showscale": True,
            "colorbar": {
                "title": {"text": translate("builder.relief_colorbar", "ru")},
                "thickness": 12,
                "len": 0.5,
                "y": 0.5,
            },
        },
        customdata=np.column_stack((z_valid,)),
        hovertemplate=translate("builder.relief_hover", "ru"),
        name=translate("builder.relief_trace", "ru"),
        showlegend=False,
    )



def _coord_label_decimals(span_deg: float) -> int:
    if span_deg <= 0.02:
        return 6
    if span_deg <= 0.08:
        return 5
    if span_deg <= 0.4:
        return 4
    if span_deg <= 2.0:
        return 3
    if span_deg <= 8.0:
        return 2
    if span_deg <= 30.0:
        return 1
    return 0


def _build_corner_label_traces(
    contour_lat: np.ndarray,
    contour_lon: np.ndarray,
) -> list[go.Scattermap]:
    if contour_lat.size < 5 or contour_lon.size < 5:
        return []

    corners_lat = np.asarray(contour_lat, dtype=float)
    corners_lon = np.asarray(contour_lon, dtype=float)

    # Drop closing point if polygon is explicitly closed.
    if (
        corners_lat.size >= 2
        and np.isclose(corners_lat[0], corners_lat[-1])
        and np.isclose(corners_lon[0], corners_lon[-1])
    ):
        corners_lat = corners_lat[:-1]
        corners_lon = corners_lon[:-1]

    if corners_lat.size < 4 or corners_lon.size < 4:
        return []

    point_count = corners_lat.size
    corner_indices = [
        0,
        point_count // 4,
        point_count // 2,
        (3 * point_count) // 4,
    ]
    corners_lat = corners_lat[corner_indices]
    corners_lon = corners_lon[corner_indices]

    center_lat = float(np.mean(corners_lat))
    center_lon = float(np.mean(corners_lon))
    span = float(max(np.ptp(corners_lat), np.ptp(corners_lon)))
    decimals = _coord_label_decimals(span)
    lat_span = max(float(np.ptp(corners_lat)), 1e-9)
    lon_span = max(float(np.ptp(corners_lon)), 1e-9)
    halo_lat_offset = max(lat_span * 0.0012, 2e-5)
    halo_lon_offset = max(lon_span * 0.0012, 2e-5)
    halo_offsets = (
        (-halo_lat_offset, 0.0),
        (halo_lat_offset, 0.0),
        (0.0, -halo_lon_offset),
        (0.0, halo_lon_offset),
    )

    traces: list[go.Scattermap] = []
    for lat, lon in zip(corners_lat, corners_lon):
        label_lat = float(lat + 0.12 * (float(lat) - center_lat))
        label_lon = float(lon + 0.12 * (float(lon) - center_lon))
        label = f"{float(lon):.{decimals}f}, {float(lat):.{decimals}f}"
        for dlat, dlon in halo_offsets:
            traces.append(
                go.Scattermap(
                    lat=[float(label_lat + dlat)],
                    lon=[float(label_lon + dlon)],
                    mode="markers+text",
                    marker={"size": 1, "color": "rgba(0,0,0,0)", "opacity": 0.0, "allowoverlap": True},
                    text=[label],
                    textposition="middle center",
                    textfont={"size": 12, "color": "rgba(255,255,255,0.5)"},
                    showlegend=False,
                    hoverinfo="skip",
                )
            )
        traces.append(
            go.Scattermap(
                lat=[label_lat],
                lon=[label_lon],
                mode="markers+text",
                marker={"size": 1, "color": "rgba(0,0,0,0)", "opacity": 0.0, "allowoverlap": True},
                text=[label],
                textposition="middle center",
                textfont={"size": 11, "color": "#1e40af"},
                legendgroup="stations",
                showlegend=False,
                hoverinfo="skip",
            )
        )

    return traces
def _station_map_labels(stations: list[StationData], label_mode: str) -> list[str] | None:
    mode_value: Any = label_mode
    if isinstance(mode_value, dict):
        mode_value = mode_value.get("value")
    if isinstance(mode_value, (list, tuple)) and mode_value:
        mode_value = mode_value[0]
    mode = str(mode_value or "no_labels")
    if mode == "no_labels":
        return None

    if mode == "from_filenames":
        labels: list[str] = []
        for station in stations:
            source_name = str(getattr(station, "source_name", "") or "")
            if source_name:
                labels.append(Path(source_name).stem)
            else:
                labels.append(Path(str(station.name)).stem)
        return labels

    # Default to parsed site names.
    return [str(station.name) for station in stations]

def create_empty_edi_map_figure(
    message: str = message_text("builder.import_edi_hint"),
    map_style: str = DEFAULT_BASEMAP_STYLE,
) -> go.Figure:
    basemap_style = normalize_basemap_style(map_style)
    revision = f"empty-map-{time.time_ns()}"
    fig = go.Figure()
    # Keep map traces initialized before import with stable trace order.
    fig.add_trace(
        go.Scattermap(
            lat=[],
            lon=[],
            mode="lines",
            fill="toself",
            fillcolor="rgba(60, 120, 216, 0.12)",
            line={"color": "rgba(60, 120, 216, 0.5)", "width": 1},
            name=translate("builder.map_outline", "ru"),
            legendgroup="stations",
            showlegend=False,
            hoverinfo="skip",
        )
    )
    fig.add_trace(
        go.Scattermap(
            lat=[],
            lon=[],
            mode="markers",
                showlegend=False,
            hoverinfo="skip",
        )
    )
    fig.update_layout(
        template="plotly_white",
        map={"style": basemap_style, "center": {"lat": 0, "lon": 0}, "zoom": 1, "uirevision": revision},
        uirevision=revision,
        margin={"l": 0, "r": 0, "t": 0, "b": 0},
        annotations=[
            {
                "text": message,
                "xref": "paper",
                "yref": "paper",
                "x": 0.5,
                "y": 0.5,
                "showarrow": False,
                "font": {"size": 16, "color": "#666"},
                "bgcolor": "rgba(255,255,255,0.5)",
                "borderpad": 4,
            }
        ],
    )
    bindings = [{"path": ["data", 0, "name"], "key": "builder.map_outline"}]
    if isinstance(message, MessageText):
        bindings.append({"path": ["layout", "annotations", 0, "text"], **message.source})
    bind_figure_text(fig, bindings)
    return fig


def create_empty_mesh_slice_figure(
    title: str, message: str = message_text("builder.no_data"),
) -> go.Figure:
    fig = go.Figure()
    fig.update_layout(
        template="plotly_white",
        title={"text": title, "x": 0.01, "xanchor": "left"},
        margin={"l": 40, "r": 20, "t": 35, "b": 35},
        xaxis={"visible": False},
        yaxis={"visible": False},
        annotations=[
            {
                "text": message,
                "xref": "paper",
                "yref": "paper",
                "x": 0.5,
                "y": 0.5,
                "showarrow": False,
                "font": {"size": 12, "color": "#6b7280"},
            }
        ],
    )
    if isinstance(message, MessageText):
        bind_figure_text(fig, [{"path": ["layout", "annotations", 0, "text"], **message.source}])
    return fig


def _draw_grid_slice(
    x_edges: np.ndarray,
    y_edges: np.ndarray,
    x_range: tuple[float, float],
    y_range: tuple[float, float],
    title: str,
    x_label: str,
    y_label: str,
    core_rect: tuple[float, float, float, float] | None = None,
    markers_xy: tuple[np.ndarray, np.ndarray] | None = None,
    reverse_y: bool = False,
    equal_aspect: bool = False,
) -> go.Figure:
    fig = go.Figure()
    shapes: list[dict] = []
    x_hover_label = x_label.split(",", 1)[0].strip() or "X"
    y_hover_label = y_label.split(",", 1)[0].strip() or "Y"

    if core_rect is not None:
        cx0, cx1, cy0, cy1 = core_rect
        shapes.append(
            {
                "type": "rect",
                "xref": "x",
                "yref": "y",
                "x0": float(cx0),
                "x1": float(cx1),
                "y0": float(cy0),
                "y1": float(cy1),
                "fillcolor": "rgba(60, 120, 216, 0.10)",
                "line": {"color": "rgba(60, 120, 216, 0.55)", "width": 1.2},
                "layer": "below",
            }
        )

    grid_line_color = "rgba(71, 85, 105, 0.45)"
    grid_x_min = float(np.nanmin(x_edges)) if x_edges.size else float(x_range[0])
    grid_x_max = float(np.nanmax(x_edges)) if x_edges.size else float(x_range[1])
    grid_y_min = float(np.nanmin(y_edges)) if y_edges.size else float(y_range[0])
    grid_y_max = float(np.nanmax(y_edges)) if y_edges.size else float(y_range[1])

    # Invisible anchor trace keeps full data bounds for Plotly autoscale/reset.
    fig.add_trace(
        go.Scatter(
            x=[grid_x_min, grid_x_max],
            y=[grid_y_min, grid_y_max],
            mode="markers",
            marker={"size": 1, "opacity": 0},
            showlegend=False,
            hoverinfo="skip",
        )
    )

    for x_value in np.asarray(x_edges, dtype=float):
        if not np.isfinite(x_value):
            continue
        shapes.append(
            {
                "type": "line",
                "xref": "x",
                "yref": "y",
                "x0": float(x_value),
                "x1": float(x_value),
                "y0": grid_y_min,
                "y1": grid_y_max,
                "line": {"color": grid_line_color, "width": 1},
                "layer": "below",
            }
        )

    for y_value in np.asarray(y_edges, dtype=float):
        if not np.isfinite(y_value):
            continue
        shapes.append(
            {
                "type": "line",
                "xref": "x",
                "yref": "y",
                "x0": grid_x_min,
                "x1": grid_x_max,
                "y0": float(y_value),
                "y1": float(y_value),
                "line": {"color": grid_line_color, "width": 1},
                "layer": "below",
            }
        )

    if markers_xy is not None:
        mx, my = markers_xy
        if mx.size and my.size:
            fig.add_trace(
                go.Scatter(
                    x=mx,
                    y=my,
                    mode="markers",
                    marker={"size": 7, "color": "#111827", "opacity": 0.9},
                    showlegend=False,
                    hovertemplate=(
                        f"{x_hover_label}: %{{x:.2f}}<br>"
                        f"{y_hover_label}: %{{y:.2f}}<extra></extra>"
                    ),
                )
            )

    yaxis_config = {
        "title": y_label,
        "range": [float(y_range[0]), float(y_range[1])],
        "showgrid": False,
        "zeroline": False,
    }
    if reverse_y:
        yaxis_config["autorange"] = "reversed"

    fig.update_layout(
        template="plotly_white",
        title={"text": title, "x": 0.01, "xanchor": "left"},
        margin={"l": 52, "r": 16, "t": 34, "b": 44},
        shapes=shapes,
        xaxis={
            "title": x_label,
            "range": [float(x_range[0]), float(x_range[1])],
            "showgrid": False,
            "zeroline": False,
        },
        yaxis=yaxis_config,
        paper_bgcolor="white",
        plot_bgcolor="white",
    )

    if equal_aspect:
        fig.update_yaxes(scaleanchor="x", scaleratio=1)

    return fig


def create_edi_map_figure(
    dataset: MTDataset,
    core_model: Dict[str, Any] | None = None,
    topography_grid: Dict[str, Any] | None = None,
    topography_meta: Dict[str, Any] | None = None,
    show_topography_raster: bool = False,
    show_outer_model_outline: bool = True,
    revision_token: str | None = None,
    map_style: str = DEFAULT_BASEMAP_STYLE,
    station_label_mode: str = "no_labels",
    dhexa_plan: Dict[str, Any] | None = None,
    obs_site_template: Dict[str, Any] | None = None,
    show_dhexa_cuboids: bool = False,
    show_obs_site: bool = False,
) -> go.Figure:
    basemap_style = normalize_basemap_style(map_style)
    if dataset is None or not dataset.stations:
        return create_empty_edi_map_figure(message_text("builder.map_no_stations"), map_style=basemap_style)

    all_stations = dataset.stations
    raw_lats = np.array([s.lat for s in all_stations], dtype=float)
    raw_lons = np.array([s.lon for s in all_stations], dtype=float)
    valid_mask = _valid_station_mask(raw_lats, raw_lons)
    stations = [station for station, keep in zip(all_stations, valid_mask) if keep]
    if not stations:
        return create_empty_edi_map_figure(message_text("builder.map_no_coordinates"), map_style=basemap_style)

    lats = np.array([s.lat for s in stations], dtype=float)
    lons = np.array([s.lon for s in stations], dtype=float)
    names = [s.name for s in stations]
    station_labels = _station_map_labels(stations, station_label_mode)

    x_proj = np.asarray([station.x for station in stations], dtype=float)
    y_proj = np.asarray([station.y for station in stations], dtype=float)
    if x_proj.size != len(stations) or y_proj.size != len(stations):
        x_proj = np.full(len(stations), np.nan, dtype=float)
        y_proj = np.full(len(stations), np.nan, dtype=float)

    center_east_display = np.nan
    center_north_display = np.nan
    if isinstance(core_model, dict):
        try:
            center_east_display = float(core_model.get("center_east"))
        except (TypeError, ValueError):
            pass
        try:
            center_north_display = float(core_model.get("center_north"))
        except (TypeError, ValueError):
            pass
    x_local_display = x_proj - center_east_display
    y_local_display = y_proj - center_north_display

    if np.any(~np.isfinite(x_proj)) or np.any(~np.isfinite(y_proj)):
        projection = project_stations_to_model_xy_m(stations=stations, model_epsg=None)
        x_proj = np.asarray(projection.get("east", np.array([])), dtype=float)
        y_proj = np.asarray(projection.get("north", np.array([])), dtype=float)

    if x_proj.size != len(stations) or y_proj.size != len(stations):
        x_proj = np.full(len(stations), np.nan, dtype=float)
        y_proj = np.full(len(stations), np.nan, dtype=float)

    n_freq = []
    n_components = []
    component_labels = []
    for station in stations:
        if station.frequencies:
            present = set()
            for freq in station.frequencies:
                if freq.zxx is not None:
                    present.add("ZXX")
                if freq.zxy is not None:
                    present.add("ZXY")
                if freq.zyx is not None:
                    present.add("ZYX")
                if freq.zyy is not None:
                    present.add("ZYY")
                if freq.tx is not None:
                    present.add("TX")
                if freq.ty is not None:
                    present.add("TY")
                if freq.mxx is not None:
                    present.add("MXX")
                if freq.mxy is not None:
                    present.add("MXY")
                if freq.myx is not None:
                    present.add("MYX")
                if freq.myy is not None:
                    present.add("MYY")
            n_freq.append(float(len(station.frequencies)))
            n_components.append(float(len(present)))
            component_labels.append(
                ", ".join(ordered_component_names(present)) if present else "\u043d\u0435\u0442"
            )
            continue

        fallback_n_freq = getattr(station, "stored_n_freq", 0.0)
        fallback_n_components = getattr(station, "stored_n_components", 0.0)
        fallback_component_labels = str(getattr(station, "stored_component_labels", "\u043d\u0435\u0442"))
        try:
            fallback_n_freq = float(fallback_n_freq)
        except (TypeError, ValueError):
            fallback_n_freq = 0.0
        try:
            fallback_n_components = float(fallback_n_components)
        except (TypeError, ValueError):
            fallback_n_components = 0.0
        if not fallback_component_labels.strip():
            fallback_component_labels = "\u043d\u0435\u0442"

        n_freq.append(fallback_n_freq)
        n_components.append(fallback_n_components)
        component_labels.append(fallback_component_labels)

    n_freq = np.asarray(n_freq, dtype=float)


    min_lat = float(np.nanmin(lats))
    max_lat = float(np.nanmax(lats))
    min_lon = float(np.nanmin(lons))
    max_lon = float(np.nanmax(lons))

    core_lat, core_lon = _core_outline_latlon_from_model(core_model)
    model_lat, model_lon = _model_outline_latlon_from_model(core_model)
    topo_lat, topo_lon = _topography_outline_latlon(topography_meta, core_model)

    def _valid_outline(lat_values: np.ndarray, lon_values: np.ndarray) -> bool:
        return bool(
            lat_values.size >= 5
            and lon_values.size >= 5
            and np.all(np.isfinite(lat_values))
            and np.all(np.isfinite(lon_values))
        )

    core_valid = _valid_outline(core_lat, core_lon)
    model_valid = _valid_outline(model_lat, model_lon)
    topo_valid = _valid_outline(topo_lat, topo_lon)

    if core_valid:
        focus_lat = core_lat
        focus_lon = core_lon
    elif model_valid:
        focus_lat = model_lat
        focus_lon = model_lon
    else:
        focus_lat = lats
        focus_lon = lons

    map_min_lat = float(np.nanmin(focus_lat))
    map_max_lat = float(np.nanmax(focus_lat))
    map_min_lon = float(np.nanmin(focus_lon))
    map_max_lon = float(np.nanmax(focus_lon))
    center_lat = 0.5 * (map_min_lat + map_max_lat)
    center_lon = 0.5 * (map_min_lon + map_max_lon)

    zoom = _estimate_map_zoom_from_extent(map_min_lat, map_max_lat, map_min_lon, map_max_lon)
    map_uirevision = revision_token or (
        f"{map_min_lat:.6f}|{map_max_lat:.6f}|{map_min_lon:.6f}|{map_max_lon:.6f}|{len(stations)}"
    )

    fig = go.Figure()
    bindings = []
    if show_topography_raster:
        topography_trace = _topography_raster_trace(stations, topography_grid, core_model)
        if topography_trace is not None:
            fig.add_trace(topography_trace)
            bindings.extend((
                {"path": ["data", 0, "name"], "key": "builder.relief_trace"},
                {"path": ["data", 0, "hovertemplate"], "key": "builder.relief_hover"},
                {"path": ["data", 0, "marker", "colorbar", "title", "text"], "key": "builder.relief_colorbar"},
            ))

    if topo_valid:
        fig.add_trace(
            go.Scattermap(
                lat=topo_lat,
                lon=topo_lon,
                mode="lines",
                fill="toself",
                fillcolor="rgba(80, 120, 96, 0.05)",
                line={"color": "rgba(80, 120, 96, 0.6)", "width": 1},
                name=translate("builder.relief_extent", "ru"),
                showlegend=True,
                hoverinfo="skip",
            )
        )
        bindings.append({"path": ["data", len(fig.data) - 1, "name"], "key": "builder.relief_extent"})

    if show_outer_model_outline and model_valid:
        fig.add_trace(
            go.Scattermap(
                lat=model_lat,
                lon=model_lon,
                mode="lines",
                line={"color": "rgba(180, 83, 9, 0.85)", "width": 2},
                name=translate("builder.map_model_extent", "ru"),
                showlegend=True,
                hoverinfo="skip",
            )
        )
        bindings.append({"path": ["data", len(fig.data) - 1, "name"], "key": "builder.map_model_extent"})

    if core_valid:
        fig.add_trace(
            go.Scattermap(
                lat=core_lat,
                lon=core_lon,
                mode="lines",
                fill="toself",
                fillcolor="rgba(60, 120, 216, 0.10)",
                line={"color": "rgba(60, 120, 216, 0.8)", "width": 2.5},
                name=translate("builder.map_core", "ru"),
                showlegend=True,
                hoverinfo="skip",
            )
        )
        bindings.append({"path": ["data", len(fig.data) - 1, "name"], "key": "builder.map_core"})

    if isinstance(core_model, dict):
        _add_dhexa_map_layers(
            fig,
            bindings,
            core_model=core_model,
            stations=stations,
            dhexa_plan=dhexa_plan,
            obs_site_template=obs_site_template,
            show_cuboids=show_dhexa_cuboids,
            show_obs_site=show_obs_site,
        )

    center_marker_lat = np.nan
    center_marker_lon = np.nan
    if isinstance(core_model, dict):
        center_marker_lat = float(core_model.get("center_lat", np.nan))
        center_marker_lon = float(core_model.get("center_lon", np.nan))

    # White underlay (+1 px) for site markers.
    fig.add_trace(
        go.Scattermap(
            lat=lats,
            lon=lons,
            mode="markers",
            marker={
                "size": 12,
                "color": "#ffffff",
                "opacity": 0.95,
                "symbol": "circle",
            },
            legendgroup="stations",
            showlegend=False,
            hoverinfo="skip",
        )
    )

    if station_labels:
        fig.add_trace(
            go.Scattermap(
                lat=lats,
                lon=lons,
                mode="markers+text",
                marker={"size": 1, "color": "rgba(0,0,0,0)", "opacity": 0.0},
                text=station_labels,
                textposition="top center",
                textfont={"size": 13, "color": "rgba(255,255,255,0.5)"},
                legendgroup="stations",
                showlegend=False,
                hoverinfo="skip",
            )
        )
        fig.add_trace(
            go.Scattermap(
                lat=lats,
                lon=lons,
                mode="markers+text",
                marker={"size": 1, "color": "rgba(0,0,0,0)", "opacity": 0.0},
                text=station_labels,
                textposition="top center",
                textfont={"size": 10, "color": "#111111"},
                legendgroup="stations",
                showlegend=False,
                hoverinfo="skip",
            )
        )

    hover = message("builder.map_station_hover", components="%{customdata[3]}")
    hover_binding = hover
    if all(label == "нет" for label in component_labels):
        hover_binding = message("builder.map_station_hover", components=message("builder.no_components"))
    elif "нет" in component_labels:
        hover_binding = {"messages": [
            message("builder.map_station_hover", components=message("builder.no_components"))
            if label == "нет" else hover for label in component_labels
        ]}
    bindings.extend((
        {"path": ["data", len(fig.data), "hovertemplate"], **hover_binding},
        {"path": ["data", len(fig.data), "name"], "key": "builder.map_stations"},
    ))
    fig.add_trace(
        go.Scattermap(
            lat=lats,
            lon=lons,
            mode="markers",
            marker={
                "size": 10,
                "color": "#1f2937",
                "opacity": 0.9,
            },
            customdata=np.column_stack(
                (
                    np.array(names),
                    n_freq,
                    np.array(n_components),
                    np.array(component_labels),
                    x_proj,
                    y_proj,
                    x_local_display,
                    y_local_display,
                )
            ),
            name=translate("builder.map_stations", "ru"),
            legendgroup="stations",
        )
    )

    if np.isfinite(center_marker_lat) and np.isfinite(center_marker_lon):
        fig.add_trace(
            go.Scattermap(
                lat=[center_marker_lat],
                lon=[center_marker_lon],
                mode="markers",
                marker={"size": 9, "color": "#0f766e", "symbol": "circle", "opacity": 0.95},
                name=translate("builder.map_origin", "ru"),
                legendgroup="center",
                showlegend=True,
                hovertemplate=translate("builder.map_origin_hover", "ru"),
            )
        )
        bindings.extend((
            {"path": ["data", len(fig.data) - 1, "name"], "key": "builder.map_origin"},
            {"path": ["data", len(fig.data) - 1, "hovertemplate"], "key": "builder.map_origin_hover"},
        ))

    if core_valid:
        for corner_label_trace in _build_corner_label_traces(core_lat, core_lon):
            fig.add_trace(corner_label_trace)


    fig.update_layout(
        template="plotly_white",
        margin={"l": 0, "r": 0, "t": 0, "b": 0},
        map={
            "style": basemap_style,
            "center": {"lat": center_lat, "lon": center_lon},
            "zoom": zoom,
            "uirevision": map_uirevision,
        },
        uirevision=map_uirevision,
        legend={"x": 0.01, "y": 0.99, "bgcolor": "rgba(255,255,255,0.85)", "groupclick": "togglegroup"},
    )
    bind_figure_text(fig, bindings)
    localize_slice_figure(fig, "ru")
    return fig

