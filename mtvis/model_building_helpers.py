from __future__ import annotations

import logging
from typing import Any, Dict, List

import dash_mantine_components as dmc
import math
import numpy as np
from dash import html

from mtvis.i18n import message, message_text
from mtvis.mt_data_structures import (
    StationData,
    apparent_resistivity_from_component,
    effective_apparent_resistivity,
    ordered_component_names,
)
from mtvis.visualization_i18n import bound_text

project_stations_to_model_xy_m = None
build_modem_ws_model_from_stations = None
logger = logging.getLogger(__name__)


def configure_runtime(
    *,
    project_stations_to_model_xy_m_fn=None,
    build_modem_ws_model_from_stations_fn=None,
    logger_obj=None,
) -> None:
    global project_stations_to_model_xy_m
    global build_modem_ws_model_from_stations
    global logger

    if project_stations_to_model_xy_m_fn is not None:
        project_stations_to_model_xy_m = project_stations_to_model_xy_m_fn
    if build_modem_ws_model_from_stations_fn is not None:
        build_modem_ws_model_from_stations = build_modem_ws_model_from_stations_fn
    if logger_obj is not None:
        logger = logger_obj


def _round_to_step(value: float, step: float) -> float:
    if step <= 0:
        return float(value)
    return float(np.round(value / step) * step)


def _penetration_depth_m(period: Any, resistivity: Any) -> float | None:
    try:
        period_value = float(period)
        resistivity_value = float(resistivity)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(period_value) or period_value <= 0.0:
        return None
    if not np.isfinite(resistivity_value) or resistivity_value <= 0.0:
        return None
    omega = 2.0 * math.pi / period_value
    mu0 = 4.0e-7 * math.pi
    return float(math.sqrt(resistivity_value / (omega * mu0)))


def _positive_quantile(values: List[float], quantile: float) -> float | None:
    if not values:
        return None
    arr = np.asarray(values, dtype=float)
    arr = arr[np.isfinite(arr) & (arr > 0.0)]
    if not arr.size:
        return None
    return float(np.quantile(arr, quantile))


def _short_period_station_penetration_depths(stations: List[StationData]) -> List[float]:
    station_depths: List[float] = []

    for station in stations:
        shortest_period = None
        depths_at_shortest_period: List[float] = []

        for freq in station.frequencies:
            try:
                period = float(freq.period)
            except (TypeError, ValueError):
                continue
            if not np.isfinite(period) or period <= 0.0:
                continue

            component_depths = [
                _penetration_depth_m(period, apparent_resistivity_from_component(freq.zxy)),
                _penetration_depth_m(period, apparent_resistivity_from_component(freq.zyx)),
            ]
            component_depths = [
                depth for depth in component_depths if depth is not None and depth > 0.0
            ]
            if not component_depths:
                continue

            if shortest_period is None or period < shortest_period:
                shortest_period = period
                depths_at_shortest_period = component_depths
            elif np.isclose(
                period,
                shortest_period,
                rtol=0.0,
                atol=max(1e-12, abs(shortest_period) * 1e-9),
            ):
                depths_at_shortest_period.extend(component_depths)

        if depths_at_shortest_period:
            station_depths.append(float(min(depths_at_shortest_period)))

    return station_depths


def _recommended_vertical_first_m(
    stations: List[StationData],
    *,
    rho_ref: float,
    period_min: float,
    data_q10_penetration_depth: float | None = None,
) -> float:
    halfspace_penetration_depth = _penetration_depth_m(period_min, rho_ref)
    if halfspace_penetration_depth is None:
        halfspace_penetration_depth = 180.0

    if data_q10_penetration_depth is None:
        data_q10_penetration_depth = _positive_quantile(
            _short_period_station_penetration_depths(stations), 0.10
        )
    controlling_penetration_depth = (
        min(halfspace_penetration_depth, data_q10_penetration_depth)
        if data_q10_penetration_depth is not None
        else halfspace_penetration_depth
    )
    return float(max(round(controlling_penetration_depth / 5.0), 1.0))


def _recommended_target_depth_m(
    *,
    rho_ref: float,
    period_max: float,
    depth_factor: Any,
) -> float:
    try:
        depth_factor_value = float(depth_factor)
    except (TypeError, ValueError):
        depth_factor_value = 4.0
    if not np.isfinite(depth_factor_value) or depth_factor_value <= 0.0:
        depth_factor_value = 4.0

    halfspace_penetration_depth = _penetration_depth_m(period_max, rho_ref)
    if halfspace_penetration_depth is None:
        halfspace_penetration_depth = 3500.0
    return float(depth_factor_value * halfspace_penetration_depth)


def _recommend_ws_parameters(
    stations: List[StationData],
    default_rho: float = 100.0,
    cells_between_points: float = 5.0,
    local_origin_east: float | None = None,
    local_origin_north: float | None = None,
    period_min: float | None = None,
    period_max: float | None = None,
    depth_factor: float = 4.0,
    short_period_pd_q10: float | None = None,
    physical_recommendations: Dict[str, Any] | None = None,
) -> Dict[str, float]:
    defaults = {
        "cells_between_points": 5.0,
        "local_origin_east": 0.0,
        "local_origin_north": 0.0,
        "center_lat": 0.0,
        "center_lon": 0.0,
        "core_cell_size_x": 1000.0,
        "core_cell_size_y": 1000.0,
        "core_count_base_x": 20,
        "core_count_base_y": 20,
        "margin_n_x": 5,
        "margin_s_x": 5,
        "margin_e_y": 5,
        "margin_w_y": 5,
        "core_count_x": 30,
        "core_count_y": 30,
        "horizontal_pad_count_x": 6,
        "horizontal_pad_first_x": 1000.0,
        "horizontal_pad_factor_x": 1.4,
        "horizontal_pad_blocks_x": [{"count": 6, "factor": 1.4}],
        "horizontal_pad_count_y": 6,
        "horizontal_pad_first_y": 1000.0,
        "horizontal_pad_factor_y": 1.4,
        "horizontal_pad_blocks_y": [{"count": 6, "factor": 1.4}],
        "vertical_count": 45,
        "vertical_first": 50.0,
        "vertical_factor": 1.2,
        "vertical_blocks": [{"count": 45, "factor": 1.2}],
        "initial_resistivity": float(default_rho),
    }
    if not stations:
        return defaults

    def _optional_finite_float(value: float | None) -> float | None:
        if value is None:
            return None
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return None
        if not np.isfinite(parsed):
            return None
        return parsed

    def _optional_positive_float(value: float | None) -> float | None:
        parsed = _optional_finite_float(value)
        if parsed is None or parsed <= 0.0:
            return None
        return parsed

    shared = physical_recommendations if isinstance(physical_recommendations, dict) else None
    projection = None
    center_lat = 0.0
    center_lon = 0.0
    station_east = np.asarray([station.x for station in stations], dtype=float)
    station_north = np.asarray([station.y for station in stations], dtype=float)
    station_en_mask = np.isfinite(station_east) & np.isfinite(station_north)
    use_station_en = (
        np.count_nonzero(station_en_mask) >= 2
        and (
            float(np.ptp(station_east[station_en_mask])) > 0.0
            or float(np.ptp(station_north[station_en_mask])) > 0.0
        )
    )
    if use_station_en:
        east_abs = station_east[station_en_mask]
        north_abs = station_north[station_en_mask]
        center_east = _optional_finite_float(local_origin_east)
        center_north = _optional_finite_float(local_origin_north)
        if center_east is None:
            center_east = float(
                np.round(0.5 * (np.nanmin(east_abs) + np.nanmax(east_abs)))
            )
        if center_north is None:
            center_north = float(
                np.round(0.5 * (np.nanmin(north_abs) + np.nanmax(north_abs)))
            )
        east_m = east_abs - center_east
        north_m = north_abs - center_north
        defaults["local_origin_east"] = float(center_east)
        defaults["local_origin_north"] = float(center_north)
        try:
            projection = project_stations_to_model_xy_m(
                stations=stations,
                model_epsg=None,
                local_origin_east=center_east,
                local_origin_north=center_north,
            )
            center_lat = float(projection.get("center_lat", 0.0))
            center_lon = float(projection.get("center_lon", 0.0))
        except (TypeError, ValueError, RuntimeError):
            projection = None
    else:
        projection = project_stations_to_model_xy_m(
            stations=stations,
            model_epsg=None,
            local_origin_east=local_origin_east,
            local_origin_north=local_origin_north,
        )
        east_m = np.asarray(projection.get("x", np.array([])), dtype=float)
        north_m = np.asarray(projection.get("y", np.array([])), dtype=float)
        if east_m.size < 2 or north_m.size < 2:
            defaults["local_origin_east"] = float(projection.get("center_east", 0.0))
            defaults["local_origin_north"] = float(projection.get("center_north", 0.0))
            defaults["center_lat"] = float(projection.get("center_lat", 0.0))
            defaults["center_lon"] = float(projection.get("center_lon", 0.0))
            return defaults
        defaults["local_origin_east"] = float(projection.get("center_east", 0.0))
        defaults["local_origin_north"] = float(projection.get("center_north", 0.0))
        center_lat = float(projection.get("center_lat", 0.0))
        center_lon = float(projection.get("center_lon", 0.0))

    points = np.column_stack((east_m, north_m))

    nn_dist = np.array([], dtype=float)
    if points.shape[0] >= 2:
        d2 = np.sum((points[:, None, :] - points[None, :, :]) ** 2, axis=2)
        np.fill_diagonal(d2, np.inf)
        nn_dist = np.sqrt(np.min(d2, axis=1))
        nn_dist = nn_dist[np.isfinite(nn_dist) & (nn_dist > 0.0)]

    if nn_dist.size:
        nn_based = float(np.nanmedian(nn_dist))
    else:
        nn_based = 5000.0
    shared_spacing_m = _optional_positive_float(
        shared.get("station_spacing_m") if shared is not None else None
    )
    if shared_spacing_m is not None:
        nn_based = float(shared_spacing_m)

    cells_between = float(cells_between_points) if cells_between_points is not None else 5.0
    if not np.isfinite(cells_between) or cells_between <= 0.0:
        cells_between = 5.0
    core_cell_size_common = _round_to_step(nn_based / cells_between, 10)
    core_cell_size_common = float(max(10.0, core_cell_size_common))
    core_cell_size_x = core_cell_size_common
    core_cell_size_y = core_cell_size_common

    east_min, east_max = float(np.nanmin(east_m)), float(np.nanmax(east_m))
    north_min, north_max = float(np.nanmin(north_m)), float(np.nanmax(north_m))
    core_east_extent = max(east_max - east_min, core_cell_size_x)
    core_north_extent = max(north_max - north_min, core_cell_size_y)
    core_count_base_x = max(1, int(np.ceil(core_east_extent / core_cell_size_x)))
    core_count_base_y = max(1, int(np.ceil(core_north_extent / core_cell_size_y)))

    margin_n_x = 5
    margin_s_x = 5
    margin_e_y = 5
    margin_w_y = 5
    core_count_x = core_count_base_x + margin_n_x + margin_s_x
    core_count_y = core_count_base_y + margin_e_y + margin_w_y

    valid_period_min = _optional_positive_float(
        shared.get("period_min") if shared is not None else period_min
    )
    valid_period_max = _optional_positive_float(
        shared.get("period_max") if shared is not None else period_max
    )

    if valid_period_min is None or valid_period_max is None:
        periods: List[float] = []
        for station in stations:
            for freq_data in station.frequencies:
                period = float(freq_data.period) if freq_data.period is not None else np.nan
                if np.isfinite(period) and period > 0.0:
                    periods.append(period)

        if periods:
            period_arr = np.asarray(periods, dtype=float)
            valid_period_min = float(np.nanmin(period_arr))
            valid_period_max = float(np.nanmax(period_arr))

    if valid_period_min is None or valid_period_max is None:
        valid_period_min = 0.01
        valid_period_max = 100.0

    shared_rho = _optional_positive_float(
        shared.get("rho_ref") if shared is not None else default_rho
    )
    rho_ref = max(float(shared_rho if shared_rho is not None else default_rho), 1.0)
    shared_initial_resistivity = _optional_positive_float(
        shared.get("initial_resistivity") if shared is not None else default_rho
    )

    penetration_depth_max_m = float(_penetration_depth_m(valid_period_max, rho_ref) or 3500.0)

    # Horizontal padding target (per side): keep a conservative half-space-based bound.
    shared_padding_target = _optional_positive_float(
        shared.get("target_padding_each_side_m") if shared is not None else None
    )
    target_pad_each_side_m = (
        float(shared_padding_target)
        if shared_padding_target is not None
        else 3 * penetration_depth_max_m
    )
    horizontal_pad_factor_x = 1.35
    horizontal_pad_factor_y = 1.35
    horizontal_pad_first_x = float(core_cell_size_x)
    horizontal_pad_first_y = float(core_cell_size_y)

    if horizontal_pad_factor_x <= 1.0:
        horizontal_pad_count_x = int(
            np.ceil(target_pad_each_side_m / max(horizontal_pad_first_x, 1.0))
        )
    else:
        ratio_x = 1.0 + target_pad_each_side_m * (horizontal_pad_factor_x - 1.0) / max(
            horizontal_pad_first_x, 1.0
        )
        horizontal_pad_count_x = int(
            np.ceil(np.log(max(ratio_x, 1.0)) / np.log(horizontal_pad_factor_x))
        )

    if horizontal_pad_factor_y <= 1.0:
        horizontal_pad_count_y = int(
            np.ceil(target_pad_each_side_m / max(horizontal_pad_first_y, 1.0))
        )
    else:
        ratio_y = 1.0 + target_pad_each_side_m * (horizontal_pad_factor_y - 1.0) / max(
            horizontal_pad_first_y, 1.0
        )
        horizontal_pad_count_y = int(
            np.ceil(np.log(max(ratio_y, 1.0)) / np.log(horizontal_pad_factor_y))
        )

    data_q10_penetration_depth = (
        shared.get("short_period_pd_q10")
        if shared is not None
        else short_period_pd_q10
    )
    if data_q10_penetration_depth is None:
        data_q10_penetration_depth = _positive_quantile(
            _short_period_station_penetration_depths(stations), 0.10
        )

    shared_first_dz = _optional_positive_float(
        shared.get("recommended_first_dz_m") if shared is not None else None
    )
    vertical_first = (
        float(shared_first_dz)
        if shared_first_dz is not None
        else _recommended_vertical_first_m(
            stations,
            rho_ref=rho_ref,
            period_min=valid_period_min,
            data_q10_penetration_depth=data_q10_penetration_depth,
        )
    )
    vertical_factor = 1.2
    shared_target_depth = _optional_positive_float(
        shared.get("target_depth_m") if shared is not None else None
    )
    z_target_depth = (
        float(shared_target_depth)
        if shared_target_depth is not None
        else _recommended_target_depth_m(
            rho_ref=rho_ref,
            period_max=valid_period_max,
            depth_factor=depth_factor,
        )
    )
    if vertical_factor <= 1.0:
        vertical_count = int(np.ceil(z_target_depth / max(vertical_first, 1.0)))
    else:
        ratio = 1.0 + z_target_depth * (vertical_factor - 1.0) / max(vertical_first, 1.0)
        vertical_count = int(np.ceil(np.log(max(ratio, 1.0)) / np.log(vertical_factor)))

    return {
        "cells_between_points": float(cells_between),
        "local_origin_east": float(defaults["local_origin_east"]),
        "local_origin_north": float(defaults["local_origin_north"]),
        "center_lat": float(center_lat),
        "center_lon": float(center_lon),
        "core_cell_size_x": float(core_cell_size_x),
        "core_cell_size_y": float(core_cell_size_y),
        "core_count_base_x": int(core_count_base_x),
        "core_count_base_y": int(core_count_base_y),
        "margin_n_x": int(margin_n_x),
        "margin_s_x": int(margin_s_x),
        "margin_e_y": int(margin_e_y),
        "margin_w_y": int(margin_w_y),
        "core_count_x": int(core_count_x),
        "core_count_y": int(core_count_y),
        "horizontal_pad_count_x": int(horizontal_pad_count_x),
        "horizontal_pad_first_x": float(horizontal_pad_first_x),
        "horizontal_pad_factor_x": float(horizontal_pad_factor_x),
        "horizontal_pad_blocks_x": [
            {"count": int(horizontal_pad_count_x), "factor": float(horizontal_pad_factor_x)}
        ],
        "horizontal_pad_count_y": int(horizontal_pad_count_y),
        "horizontal_pad_first_y": float(horizontal_pad_first_y),
        "horizontal_pad_factor_y": float(horizontal_pad_factor_y),
        "horizontal_pad_blocks_y": [
            {"count": int(horizontal_pad_count_y), "factor": float(horizontal_pad_factor_y)}
        ],
        "vertical_count": int(vertical_count),
        "vertical_first": float(vertical_first),
        "vertical_factor": float(vertical_factor),
        "vertical_blocks": [
            {"count": int(vertical_count), "factor": float(vertical_factor)}
        ],
        "short_period_pd_q10": (
            float(data_q10_penetration_depth) if data_q10_penetration_depth is not None else None
        ),
        "period_min": float(valid_period_min),
        "period_max": float(valid_period_max),
        "rho_ref": float(rho_ref),
        "depth_factor": float(z_target_depth / penetration_depth_max_m),
        "station_spacing_m": float(nn_based),
        "recommended_first_dz_m": float(vertical_first),
        "target_depth_m": float(z_target_depth),
        "target_padding_each_side_m": float(target_pad_each_side_m),
        "initial_resistivity": float(
            shared_initial_resistivity
            if shared_initial_resistivity is not None
            else default_rho
        ),
    }

def _recommend_dat_period_grid(stations: List[StationData]) -> Dict[str, float]:
    defaults = {"period_min": 0.01, "period_max": 1000.0, "periods_per_decade": 5}
    if not stations:
        return defaults

    all_periods: list[float] = []
    for station in stations:
        for freq in station.frequencies:
            period = float(freq.period) if freq.period is not None else np.nan
            if not (np.isfinite(period) and period > 0.0):
                continue
            has_impedance = (
                freq.zxx is not None
                or freq.zxy is not None
                or freq.zyx is not None
                or freq.zyy is not None
            )
            if has_impedance:
                all_periods.append(period)

    if not all_periods:
        return defaults

    period_arr = np.asarray(all_periods, dtype=float)
    periods_per_decade = 5.0

    return {
        "period_min": float(np.nanmin(period_arr)),
        "period_max": float(np.nanmax(period_arr)),
        "periods_per_decade": periods_per_decade,
    }

def _safe_number(value: Any, default: float, cast=float):
    if value is None:
        return cast(default)
    try:
        return cast(value)
    except (TypeError, ValueError):
        return cast(default)


def _require_positive_float(value: Any, field_name: str) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(message_text("regular.invalid_field", source_locale="en", field=field_name)) from exc
    if not np.isfinite(parsed) or parsed <= 0.0:
        raise ValueError(message_text("regular.invalid_field", source_locale="en", field=field_name))
    return float(parsed)


def _require_positive_int(value: Any, field_name: str) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(message_text("regular.invalid_field", source_locale="en", field=field_name)) from exc
    if parsed <= 0:
        raise ValueError(message_text("regular.invalid_field", source_locale="en", field=field_name))
    return int(parsed)


def _require_nonnegative_int(value: Any, field_name: str) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(message_text("regular.invalid_field", source_locale="en", field=field_name)) from exc
    if parsed < 0:
        raise ValueError(message_text("regular.invalid_field", source_locale="en", field=field_name))
    return int(parsed)


def _split_counts_even(total_count: int, block_count: int) -> list[int]:
    total = max(0, int(total_count))
    n_blocks = max(1, int(block_count))
    base = total // n_blocks
    remainder = total % n_blocks
    return [base + (1 if idx < remainder else 0) for idx in range(n_blocks)]

def _coerce_padding_blocks(
    raw_blocks: Any,
    default_count: int,
    default_factor: float,
    min_total_count: int = 0,
) -> list[dict[str, float]]:
    blocks: list[dict[str, float]] = []
    if isinstance(raw_blocks, list):
        for item in raw_blocks:
            if not isinstance(item, dict):
                continue
            try:
                count = int(item.get("count", 0))
            except (TypeError, ValueError):
                count = 0
            try:
                factor = float(item.get("factor", default_factor))
            except (TypeError, ValueError):
                factor = float(default_factor)
            if not np.isfinite(factor) or factor <= 0.0:
                factor = float(default_factor)
            blocks.append({"count": float(max(0, count)), "factor": float(factor)})

    if not blocks:
        safe_count = max(0, int(default_count))
        safe_factor = float(default_factor) if np.isfinite(default_factor) and default_factor > 0.0 else 1.1
        blocks = [{"count": float(safe_count), "factor": safe_factor}]

    counts = [max(0, int(block.get("count", 0))) for block in blocks]
    total_count = sum(counts)
    min_total = max(0, int(min_total_count))
    if total_count < min_total:
        counts = _split_counts_even(min_total, len(blocks))

    normalized: list[dict[str, float]] = []
    for idx, block in enumerate(blocks):
        try:
            factor = float(block.get("factor", default_factor))
        except (TypeError, ValueError):
            factor = float(default_factor)
        if not np.isfinite(factor) or factor <= 0.0:
            factor = float(default_factor) if np.isfinite(default_factor) and default_factor > 0.0 else 1.1
        normalized.append(
            {
                "count": float(max(0, int(counts[idx]))),
                "factor": float(factor),
            }
        )
    return normalized


def _padding_total_count(raw_blocks: Any, min_total_count: int = 0) -> int:
    blocks = _coerce_padding_blocks(
        raw_blocks=raw_blocks,
        default_count=max(0, int(min_total_count)),
        default_factor=1.1,
        min_total_count=min_total_count,
    )
    return int(sum(int(block.get("count", 0)) for block in blocks))


def _redistribute_padding_blocks(
    raw_blocks: Any,
    target_total_count: int,
    default_count: int,
    default_factor: float,
    min_total_count: int = 0,
) -> list[dict[str, float]]:
    target_total = max(int(min_total_count), int(target_total_count))
    blocks = _coerce_padding_blocks(
        raw_blocks=raw_blocks,
        default_count=max(int(default_count), target_total),
        default_factor=default_factor,
        min_total_count=min_total_count,
    )
    counts = _split_counts_even(target_total, len(blocks))

    redistributed: list[dict[str, float]] = []
    for idx, block in enumerate(blocks):
        try:
            factor = float(block.get("factor", default_factor))
        except (TypeError, ValueError):
            factor = float(default_factor)
        if not np.isfinite(factor) or factor <= 0.0:
            factor = float(default_factor)
        redistributed.append(
            {
                "count": float(max(0, int(counts[idx]))),
                "factor": float(factor),
            }
        )

    return _coerce_padding_blocks(
        raw_blocks=redistributed,
        default_count=max(int(default_count), target_total),
        default_factor=default_factor,
        min_total_count=min_total_count,
    )


def _default_air_blocks(
    relief_extremes: Any,
    first_cell: Any,
) -> List[Dict[str, float]]:
    """Build uniform-equivalent air blocks from localized relief breakpoints."""
    fallback = [{"count": 1.0, "factor": 1.0}]
    if not isinstance(relief_extremes, dict) or not relief_extremes:
        return fallback
    try:
        first = float(first_cell)
    except (TypeError, ValueError):
        first = 0.0
    if not np.isfinite(first) or first <= 0.0:
        return fallback

    grid_min = relief_extremes.get("grid_min")
    grid_max = relief_extremes.get("grid_max")
    if grid_min is None or grid_max is None:
        return fallback
    reference = max(0.0, float(grid_min))
    relative_max = float(grid_max) - reference
    if relative_max <= 0.0:
        return fallback

    def _relative(value: Any) -> Optional[float]:
        if value is None:
            return None
        return float(min(relative_max, max(0.0, float(value) - reference)))

    breakpoints = {0.0, relative_max}
    for key in ("site_min", "site_max", "core_max", "pad_max"):
        value = _relative(relief_extremes.get(key))
        if value is not None:
            breakpoints.add(value)

    blocks: List[Dict[str, float]] = []
    ordered = sorted(breakpoints)
    for lower, upper in zip(ordered[:-1], ordered[1:]):
        height = upper - lower
        if height > 0.0:
            blocks.append(
                {
                    "count": float(max(1, int(round(height / first)))),
                    "factor": 1.0,
                }
            )
    if not blocks:
        blocks = [
            {
                "count": float(max(1, int(np.ceil(relative_max / first)))),
                "factor": 1.0,
            }
        ]
    return blocks


def _make_air_block_editor_rows(raw_blocks: Any, first_cell: Any) -> list:
    """Build editable air-block rows with nominal size and height readouts."""
    blocks = _coerce_padding_blocks(
        raw_blocks,
        default_count=10,
        default_factor=1.0,
        min_total_count=0,
    )
    try:
        first = float(first_cell)
    except (TypeError, ValueError):
        first = 50.0
    if not np.isfinite(first) or first <= 0.0:
        first = 50.0

    rows = []
    cumulative = 0.0
    previous_last: float | None = None
    previous_factor: float | None = None
    for index, block in enumerate(blocks):
        count = max(0, int(block.get("count", 0)))
        factor = float(block.get("factor", 1.0))
        block_first = (
            first
            if previous_last is None
            else float(previous_last * previous_factor)
        )
        if count > 0 and block_first > 0.0:
            if abs(factor - 1.0) < 1e-12:
                cells = np.full(count, block_first, dtype=float)
            else:
                cells = block_first * factor ** np.arange(count, dtype=float)
            cell_min = float(np.min(cells))
            cell_max = float(np.max(cells))
            height = float(np.sum(cells))
            previous_last = float(cells[-1])
            previous_factor = factor
        else:
            cell_min = cell_max = height = 0.0
        lower, upper = cumulative, cumulative + height
        cumulative = upper
        target = f"regular-block-air-{index}"
        readout = bound_text(
            message("regular.air_block_range", cell_min=cell_min, cell_max=cell_max, lower=lower, upper=upper),
            f"{target}-range",
        )
        rows.append(
            dmc.Grid(
                [
                    dmc.GridCol(
                        html.Div(
                            bound_text(message("regular.block", number=index + 1), f"{target}-title"),
                            style={
                                "fontSize": "0.85rem",
                                "paddingTop": "7px",
                                "color": "#374151",
                            },
                        ),
                        span={"base": 12, "md": 2},
                    ),
                    dmc.GridCol(
                        dmc.NumberInput(
                            id={
                                "type": "ws-pad-block-count",
                                "axis": "air",
                                "index": index,
                            },
                            label=bound_text(message("regular.block_cells"), f"{target}-count"),
                            value=count,
                            min=0,
                            step=1,
                            allowDecimal=False,
                            w="100%",
                        ),
                        span={"base": 12, "md": 3},
                    ),
                    dmc.GridCol(
                        dmc.NumberInput(
                            id={
                                "type": "ws-pad-block-factor",
                                "axis": "air",
                                "index": index,
                            },
                            label=bound_text(message("regular.block_factor"), f"{target}-factor"),
                            value=factor,
                            min=0.001,
                            step=0.05,
                            allowDecimal=True,
                            decimalScale=3,
                            w="100%",
                        ),
                        span={"base": 12, "md": 3},
                    ),
                    dmc.GridCol(
                        html.Div(
                            readout,
                            style={
                                "fontSize": "0.8rem",
                                "paddingTop": "9px",
                                "color": "#6b7280",
                            },
                        ),
                        span={"base": 12, "md": 4},
                    ),
                ],
                gutter="xs",
                align="flex-end",
                style={
                    "borderTop": "1px dashed #e5e7eb",
                    "paddingTop": "6px",
                    "marginTop": "6px",
                },
            )
        )
    return rows


def _make_padding_block_editor_rows(axis: str, raw_blocks: Any, id_prefix: str = "ws") -> list:
    defaults = {
        "x": (6, 1.35, 0),
        "y": (6, 1.35, 0),
        "z": (45, 1.2, 1),
        "air": (10, 1.0, 0),
    }
    default_count, default_factor, min_total = defaults.get(axis, (0, 1.2, 0))
    blocks = _coerce_padding_blocks(
        raw_blocks=raw_blocks,
        default_count=default_count,
        default_factor=default_factor,
        min_total_count=min_total,
    )
    rows = []
    for idx, block in enumerate(blocks):
        target = f"regular-block-{axis}-{idx}"
        block_title = f"Блок {idx + 1}"
        cells_label = "Ячеек"
        factor_label = "Коэф."
        if id_prefix == "ws":
            block_title = bound_text(message("regular.block", number=idx + 1), f"{target}-title")
            cells_label = bound_text(message("regular.block_cells"), f"{target}-count")
            factor_label = bound_text(message("regular.block_factor"), f"{target}-factor")
        rows.append(
            dmc.Grid(
                [
                    dmc.GridCol(
                        html.Div(
                            block_title,
                            style={"fontSize": "0.85rem", "paddingTop": "7px", "color": "#374151"},
                        ),
                        span={"base": 12, "md": 2},
                    ),
                    dmc.GridCol(
                        dmc.NumberInput(
                            id={"type": f"{id_prefix}-pad-block-count", "axis": axis, "index": idx},
                            label=cells_label,
                            value=int(block.get("count", 0)),
                            min=0,
                            step=1,
                            allowDecimal=False,
                            w="100%",
                        ),
                        span={"base": 12, "md": 5},
                    ),
                    dmc.GridCol(
                        dmc.NumberInput(
                            id={"type": f"{id_prefix}-pad-block-factor", "axis": axis, "index": idx},
                            label=factor_label,
                            value=float(block.get("factor", default_factor)),
                            min=0.001,
                            step=0.05,
                            allowDecimal=True,
                            decimalScale=3,
                            w="100%",
                        ),
                        span={"base": 12, "md": 5},
                    ),
                ],
                gutter="xs",
                align="flex-end",
                style={"borderTop": "1px dashed #e5e7eb", "paddingTop": "6px", "marginTop": "6px"},
            )
        )
    return rows


def _build_preview_model_from_controls(
    stations: List[StationData],
    cells_between_points: Any,
    local_origin_east: Any,
    local_origin_north: Any,
    core_cell_size_x: Any,
    core_cell_size_y: Any,
    core_count_x_base: Any,
    core_count_y_base: Any,
    margin_n_x: Any,
    margin_s_x: Any,
    margin_e_y: Any,
    margin_w_y: Any,
    horizontal_pad_first_x: Any,
    horizontal_pad_blocks_x: Any,
    horizontal_pad_first_y: Any,
    horizontal_pad_blocks_y: Any,
    vertical_first: Any,
    vertical_blocks: Any,
    initial_resistivity: Any,
    topography: Dict[str, Any] | None = None,
    air_blocks: Any = None,
    air_first_cell: Any = None,
    topography_sampling_mode: Any = "adaptive",
    topography_land_taper_cells: Any = 0,
    ocean_mode: Any = "sea",
    ocean_fix_threshold: Any = 1.0,
    ocean_resistivity: Any = 0.3,
    air_resistivity: Any = 1e12,
) -> Dict[str, Any]:
    _ = cells_between_points

    def _optional_finite_float(value: Any) -> float | None:
        if value is None:
            return None
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return None
        if not np.isfinite(parsed):
            return None
        return parsed

    base_count_x = _require_positive_int(core_count_x_base, "core_count_x_base")
    base_count_y = _require_positive_int(core_count_y_base, "core_count_y_base")

    margin_n = _require_nonnegative_int(margin_n_x, "margin_n_x")
    margin_s = _require_nonnegative_int(margin_s_x, "margin_s_x")
    margin_e = _require_nonnegative_int(margin_e_y, "margin_e_y")
    margin_w = _require_nonnegative_int(margin_w_y, "margin_w_y")

    total_core_x = base_count_x + margin_n + margin_s
    total_core_y = base_count_y + margin_e + margin_w

    pad_blocks_x = _coerce_padding_blocks(
        raw_blocks=horizontal_pad_blocks_x,
        default_count=6,
        default_factor=1.35,
        min_total_count=0,
    )
    pad_blocks_y = _coerce_padding_blocks(
        raw_blocks=horizontal_pad_blocks_y,
        default_count=6,
        default_factor=1.35,
        min_total_count=0,
    )
    vertical_blocks_norm = _coerce_padding_blocks(
        raw_blocks=vertical_blocks,
        default_count=45,
        default_factor=1.2,
        min_total_count=1,
    )

    pad_count_x_total = int(sum(int(block["count"]) for block in pad_blocks_x))
    pad_count_y_total = int(sum(int(block["count"]) for block in pad_blocks_y))
    vertical_count_total = int(sum(int(block["count"]) for block in vertical_blocks_norm))
    first_factor_x = float(pad_blocks_x[0]["factor"]) if pad_blocks_x else 1.35
    first_factor_y = float(pad_blocks_y[0]["factor"]) if pad_blocks_y else 1.35
    first_factor_z = float(vertical_blocks_norm[0]["factor"]) if vertical_blocks_norm else 1.2
    core_size_x = _require_positive_float(core_cell_size_x, "core_cell_size_x")
    core_size_y = _require_positive_float(core_cell_size_y, "core_cell_size_y")
    pad_first_x = _require_positive_float(horizontal_pad_first_x, "horizontal_pad_first_x")
    pad_first_y = _require_positive_float(horizontal_pad_first_y, "horizontal_pad_first_y")
    vertical_first_value = _require_positive_float(vertical_first, "vertical_first")
    initial_resistivity_value = _require_positive_float(
        initial_resistivity, "initial_resistivity"
    )

    return build_modem_ws_model_from_stations(
        stations=stations,
        core_cell_size_x=core_size_x,
        core_cell_size_y=core_size_y,
        core_count_x=int(total_core_x),
        core_count_y=int(total_core_y),
        core_margin_cells=0,
        core_margin_negative_x=int(margin_n),
        core_margin_positive_x=int(margin_s),
        core_margin_negative_y=int(margin_w),
        core_margin_positive_y=int(margin_e),
        local_origin_east=_optional_finite_float(local_origin_east),
        local_origin_north=_optional_finite_float(local_origin_north),
        horizontal_pad_count_x=pad_count_x_total,
        horizontal_pad_first_x=pad_first_x,
        horizontal_pad_factor_x=first_factor_x,
        horizontal_pad_count_y=pad_count_y_total,
        horizontal_pad_first_y=pad_first_y,
        horizontal_pad_factor_y=first_factor_y,
        vertical_count=vertical_count_total,
        vertical_first=vertical_first_value,
        vertical_factor=first_factor_z,
        horizontal_pad_blocks_x=pad_blocks_x,
        horizontal_pad_blocks_y=pad_blocks_y,
        vertical_blocks=vertical_blocks_norm,
        initial_resistivity=initial_resistivity_value,
        topography=topography,
        air_resistivity=_require_positive_float(air_resistivity, "air_resistivity"),
        ocean_resistivity=_require_positive_float(ocean_resistivity, "ocean_resistivity"),
        air_blocks=(
            _coerce_padding_blocks(
                air_blocks,
                default_count=0,
                default_factor=1.0,
                min_total_count=0,
            )
            if air_blocks
            else None
        ),
        air_first_cell=_optional_finite_float(air_first_cell),
        topography_sampling_mode=str(topography_sampling_mode or "adaptive"),
        topography_land_taper_cells=topography_land_taper_cells,
        ocean_mode=str(ocean_mode or "sea"),
        ocean_fix_threshold=float(ocean_fix_threshold),
        allocate_res_model=False,
    )


def _serialize_preview_model(model: Dict[str, Any] | None) -> Dict[str, Any] | None:
    if model is None:
        return None
    try:
        def _json_safe_optional_float(value: Any) -> float | None:
            try:
                parsed = float(value)
            except (TypeError, ValueError):
                return None
            if not np.isfinite(parsed):
                return None
            return parsed

        origin = model.get("origin", (0.0, 0.0, 0.0))
        return {
            "dx": np.asarray(model.get("dx", np.array([])), dtype=float).tolist(),
            "dy": np.asarray(model.get("dy", np.array([])), dtype=float).tolist(),
            "dz": np.asarray(model.get("dz", np.array([])), dtype=float).tolist(),
            "east_widths": np.asarray(model.get("dx", np.array([])), dtype=float).tolist(),
            "north_widths": np.asarray(model.get("dy", np.array([])), dtype=float).tolist(),
            "origin": [float(origin[0]), float(origin[1]), float(origin[2])],
            "origin_east": float(origin[0]),
            "origin_north": float(origin[1]),
            "origin_depth": float(origin[2]),
            "core_nx": int(model.get("core_nx", 0)),
            "core_ny": int(model.get("core_ny", 0)),
            "core_cell_size_x_m": _json_safe_optional_float(
                model.get("core_cell_size_x_m")
            ),
            "core_cell_size_y_m": _json_safe_optional_float(
                model.get("core_cell_size_y_m")
            ),
            "topography_air_layers": int(model.get("topography_air_layers", 0) or 0),
            "model_top_elevation_m": _json_safe_optional_float(
                model.get("model_top_elevation_m", 0.0)
            ),
            "sea_level_depth_m": _json_safe_optional_float(
                model.get("sea_level_depth_m", 0.0)
            ),
            "ocean_mode": model.get("ocean_mode", "sea"),
            "ocean_fix_threshold": _json_safe_optional_float(
                model.get("ocean_fix_threshold", 1.0)
            ),
            "ocean_mixed_cell_count": int(model.get("ocean_mixed_cell_count", 0) or 0),
            "ocean_mixed_core_cell_count": int(
                model.get("ocean_mixed_core_cell_count", 0) or 0
            ),
            "ocean_conductance_error_percent": _json_safe_optional_float(
                model.get("ocean_conductance_error_percent", 0.0)
            ),
            "ocean_conductance_core_error_percent": _json_safe_optional_float(
                model.get("ocean_conductance_core_error_percent", 0.0)
            ),
            "topography_active": bool(model.get("topography_active", False)),
            "topography_alignment_residual_m": _json_safe_optional_float(
                model.get("topography_alignment_residual_m", np.nan)
            ),
            "topography_coordinate_system": model.get(
                "topography_coordinate_system", ""
            ),
            "topography_projected_with_epsg": model.get(
                "topography_projected_with_epsg"
            ),
            "air_autofill_height_m": _json_safe_optional_float(
                model.get("air_autofill_height_m", 0.0)
            ),
            "air_excess_cells_dropped": int(
                model.get("air_excess_cells_dropped", 0) or 0
            ),
            "air_overshoot_height_m": _json_safe_optional_float(
                model.get("air_overshoot_height_m", 0.0)
            ),
            "air_top_cell_m": _json_safe_optional_float(
                model.get("air_top_cell_m", 0.0)
            ),
            "max_adjacent_relief_step_m": _json_safe_optional_float(
                model.get("max_adjacent_relief_step_m", 0.0)
            ),
            "max_core_adjacent_relief_step_m": _json_safe_optional_float(
                model.get("max_core_adjacent_relief_step_m", 0.0)
            ),
            "relief_extremes_m": (
                model.get("relief_extremes_m")
                if isinstance(model.get("relief_extremes_m"), dict)
                else {}
            ),
            "projection_epsg": model.get("projection_epsg"),
            "center_east": _json_safe_optional_float(model.get("center_east", np.nan)),
            "center_north": _json_safe_optional_float(model.get("center_north", np.nan)),
            "center_lat": _json_safe_optional_float(model.get("center_lat", np.nan)),
            "center_lon": _json_safe_optional_float(model.get("center_lon", np.nan)),
        }
    except (TypeError, ValueError, IndexError, KeyError):
        logger.exception("Failed to serialize preview model")
        return None


def _deserialize_preview_model(data: Any) -> Dict[str, Any] | None:
    if not isinstance(data, dict):
        return None
    try:
        def _nan_if_missing(value: Any) -> float:
            if value is None:
                return float(np.nan)
            try:
                parsed = float(value)
            except (TypeError, ValueError):
                return float(np.nan)
            if not np.isfinite(parsed):
                return float(np.nan)
            return parsed

        origin = data.get(
            "origin",
            [
                data.get("origin_east", 0.0),
                data.get("origin_north", 0.0),
                data.get("origin_depth", 0.0),
            ],
        )
        east_widths = np.asarray(data.get("dx", data.get("east_widths", [])), dtype=float)
        north_widths = np.asarray(data.get("dy", data.get("north_widths", [])), dtype=float)
        return {
            "dx": east_widths,
            "dy": north_widths,
            "dz": np.asarray(data.get("dz", []), dtype=float),
            "origin": (
                float(origin[0]) if len(origin) > 0 else 0.0,
                float(origin[1]) if len(origin) > 1 else 0.0,
                float(origin[2]) if len(origin) > 2 else 0.0,
            ),
            "core_nx": int(data.get("core_nx", 0)),
            "core_ny": int(data.get("core_ny", 0)),
            "core_cell_size_x_m": _nan_if_missing(
                data.get("core_cell_size_x_m")
            ),
            "core_cell_size_y_m": _nan_if_missing(
                data.get("core_cell_size_y_m")
            ),
            "topography_air_layers": int(data.get("topography_air_layers", 0) or 0),
            "model_top_elevation_m": _nan_if_missing(
                data.get("model_top_elevation_m", 0.0)
            ),
            "sea_level_depth_m": _nan_if_missing(
                data.get("sea_level_depth_m", 0.0)
            ),
            "ocean_mode": data.get("ocean_mode", "sea"),
            "ocean_fix_threshold": _nan_if_missing(
                data.get("ocean_fix_threshold", 1.0)
            ),
            "ocean_mixed_cell_count": int(data.get("ocean_mixed_cell_count", 0) or 0),
            "ocean_mixed_core_cell_count": int(
                data.get("ocean_mixed_core_cell_count", 0) or 0
            ),
            "ocean_conductance_error_percent": _nan_if_missing(
                data.get("ocean_conductance_error_percent", 0.0)
            ),
            "ocean_conductance_core_error_percent": _nan_if_missing(
                data.get("ocean_conductance_core_error_percent", 0.0)
            ),
            "topography_active": bool(data.get("topography_active", False)),
            "topography_alignment_residual_m": _nan_if_missing(
                data.get("topography_alignment_residual_m", np.nan)
            ),
            "topography_coordinate_system": data.get(
                "topography_coordinate_system", ""
            ),
            "topography_projected_with_epsg": data.get(
                "topography_projected_with_epsg"
            ),
            "air_autofill_height_m": _nan_if_missing(
                data.get("air_autofill_height_m", 0.0)
            ),
            "air_excess_cells_dropped": int(
                data.get("air_excess_cells_dropped", 0) or 0
            ),
            "air_overshoot_height_m": _nan_if_missing(
                data.get("air_overshoot_height_m", 0.0)
            ),
            "air_top_cell_m": _nan_if_missing(
                data.get("air_top_cell_m", 0.0)
            ),
            "max_adjacent_relief_step_m": _nan_if_missing(
                data.get("max_adjacent_relief_step_m", 0.0)
            ),
            "max_core_adjacent_relief_step_m": _nan_if_missing(
                data.get("max_core_adjacent_relief_step_m", 0.0)
            ),
            "relief_extremes_m": (
                data.get("relief_extremes_m")
                if isinstance(data.get("relief_extremes_m"), dict)
                else {}
            ),
            "projection_epsg": data.get("projection_epsg"),
            "center_east": _nan_if_missing(data.get("center_east", np.nan)),
            "center_north": _nan_if_missing(data.get("center_north", np.nan)),
            "center_lat": _nan_if_missing(data.get("center_lat", np.nan)),
            "center_lon": _nan_if_missing(data.get("center_lon", np.nan)),
            "east_widths": east_widths,
            "north_widths": north_widths,
            "origin_east": float(origin[0]) if len(origin) > 0 else 0.0,
            "origin_north": float(origin[1]) if len(origin) > 1 else 0.0,
            "origin_depth": float(origin[2]) if len(origin) > 2 else 0.0,
        }
    except (TypeError, ValueError, IndexError, KeyError):
        logger.exception("Failed to restore preview model from Store")
        return None


def _model_east_north_edges(model: Dict[str, Any]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    dx = np.asarray(model.get("dx", np.array([])), dtype=float)
    dy = np.asarray(model.get("dy", np.array([])), dtype=float)
    dz = np.asarray(model.get("dz", np.array([])), dtype=float)
    origin = model.get("origin", (0.0, 0.0, 0.0))

    ox = float(origin[0]) if len(origin) > 0 else 0.0
    oy = float(origin[1]) if len(origin) > 1 else 0.0
    oz = float(origin[2]) if len(origin) > 2 else 0.0

    east_edges = ox + np.concatenate(([0.0], np.cumsum(dx)))
    north_edges = oy + np.concatenate(([0.0], np.cumsum(dy)))
    depth_edges = oz + np.concatenate(([0.0], np.cumsum(dz)))
    return east_edges, north_edges, depth_edges


def _model_edges(model: Dict[str, Any]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    return _model_east_north_edges(model)


def _core_bounds_east_north(model: Dict[str, Any]) -> tuple[float, float, float, float]:
    dx = np.asarray(model.get("dx", np.array([])), dtype=float)
    dy = np.asarray(model.get("dy", np.array([])), dtype=float)
    core_nx = int(model.get("core_nx", 0))
    core_ny = int(model.get("core_ny", 0))
    origin = model.get("origin", (0.0, 0.0, 0.0))
    if dx.size == 0 or dy.size == 0 or core_nx <= 0 or core_ny <= 0:
        return 0.0, 1.0, 0.0, 1.0

    pad_x = max(0, (int(dx.size) - core_nx) // 2)
    pad_y = max(0, (int(dy.size) - core_ny) // 2)
    ox = float(origin[0]) if len(origin) > 0 else 0.0
    oy = float(origin[1]) if len(origin) > 1 else 0.0

    core_east_min = ox + float(np.sum(dx[:pad_x]))
    core_east_max = core_east_min + float(np.sum(dx[pad_x : pad_x + core_nx]))
    core_north_min = oy + float(np.sum(dy[:pad_y]))
    core_north_max = core_north_min + float(np.sum(dy[pad_y : pad_y + core_ny]))
    return core_east_min, core_east_max, core_north_min, core_north_max


def _core_bounds_xy(model: Dict[str, Any]) -> tuple[float, float, float, float]:
    return _core_bounds_east_north(model)

def _station_frequency_summary(station: StationData) -> tuple[int, int, str]:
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
    return (
        len(station.frequencies),
        len(present),
        ", ".join(ordered_component_names(present)) if present else "\u043d\u0435\u0442",
    )

def _station_apparent_resistivity_series(station: StationData, component_key: str) -> tuple[list[float], list[float]]:
    periods: list[float] = []
    values: list[float] = []

    for freq in station.frequencies:
        try:
            period_val = float(freq.period)
        except (TypeError, ValueError):
            continue
        if not np.isfinite(period_val) or period_val <= 0.0:
            continue

        rho_val = None
        if component_key == "rho_xy":
            component = freq.zxy
            if component is not None:
                rho_val = apparent_resistivity_from_component(component)
        elif component_key == "rho_yx":
            component = freq.zyx
            if component is not None:
                rho_val = apparent_resistivity_from_component(component)
        elif component_key == "rho_eff":
            rho_val = effective_apparent_resistivity(freq)

        if rho_val is None:
            continue
        if np.isfinite(rho_val) and rho_val > 0.0:
            periods.append(period_val)
            values.append(rho_val)

    return periods, values


def stations_to_store_payload(stations: List[StationData]) -> List[Dict[str, Any]]:
    payload: List[Dict[str, Any]] = []
    for station in stations:
        n_freq, n_components, component_labels = _station_frequency_summary(station)
        rho_xy_periods, rho_xy_values = _station_apparent_resistivity_series(station, "rho_xy")
        rho_yx_periods, rho_yx_values = _station_apparent_resistivity_series(station, "rho_yx")
        rho_eff_periods, rho_eff_values = _station_apparent_resistivity_series(station, "rho_eff")
        payload.append(
            {
                "name": station.name,
                "lat": float(station.lat),
                "lon": float(station.lon),
                "x": float(station.x),
                "y": float(station.y),
                "east": float(station.x),
                "north": float(station.y),
                "z": float(station.z),
                "source_name": str(station.source_name),
                "remote_name": str(station.remote_name),
                "remote_lat": float(station.remote_lat) if station.remote_lat is not None else None,
                "remote_lon": float(station.remote_lon) if station.remote_lon is not None else None,
                "remote_elevation": (
                    float(station.remote_elevation)
                    if station.remote_elevation is not None
                    else None
                ),
                # Preserve map hover summary for callbacks that rebuild stations from store.
                "n_freq": float(n_freq),
                "n_components": float(n_components),
                "component_labels": component_labels,
                # Preserve apparent resistivity curves for slice-side plotting.
                "rho_xy_periods": rho_xy_periods,
                "rho_xy_values": rho_xy_values,
                "rho_yx_periods": rho_yx_periods,
                "rho_yx_values": rho_yx_values,
                "rho_eff_periods": rho_eff_periods,
                "rho_eff_values": rho_eff_values,
            }
        )
    return payload


def stations_from_store_payload(payload: Any) -> List[StationData]:
    if not payload or not isinstance(payload, list):
        return []

    stations: List[StationData] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        try:
            station = StationData(
                name=str(item.get("name", "station")),
                lat=float(item.get("lat", 0.0)),
                lon=float(item.get("lon", 0.0)),
                x=float(item.get("east", item.get("x", item.get("lon", 0.0)))),
                y=float(item.get("north", item.get("y", item.get("lat", 0.0)))),
                z=float(item.get("z", 0.0)),
                source_name=str(item.get("source_name", "")),
                remote_name=str(item.get("remote_name", "")),
                remote_lat=(
                    float(item["remote_lat"])
                    if item.get("remote_lat") is not None
                    else None
                ),
                remote_lon=(
                    float(item["remote_lon"])
                    if item.get("remote_lon") is not None
                    else None
                ),
                remote_elevation=(
                    float(item["remote_elevation"])
                    if item.get("remote_elevation") is not None
                    else None
                ),
                frequencies=[],
            )
            try:
                stored_n_freq = float(item.get("n_freq", 0.0))
            except (TypeError, ValueError):
                stored_n_freq = 0.0
            try:
                stored_n_components = float(item.get("n_components", 0.0))
            except (TypeError, ValueError):
                stored_n_components = 0.0
            stored_component_labels = str(item.get("component_labels", "none"))
            if not stored_component_labels.strip():
                stored_component_labels = "none"

            def _coerce_float_list(values_raw: Any) -> list[float]:
                if not isinstance(values_raw, list):
                    return []
                out: list[float] = []
                for value_raw in values_raw:
                    try:
                        parsed = float(value_raw)
                    except (TypeError, ValueError):
                        continue
                    if np.isfinite(parsed):
                        out.append(parsed)
                return out

            station.stored_n_freq = stored_n_freq
            station.stored_n_components = stored_n_components
            station.stored_component_labels = stored_component_labels
            station.stored_rho_xy_periods = _coerce_float_list(item.get("rho_xy_periods", []))
            station.stored_rho_xy_values = _coerce_float_list(item.get("rho_xy_values", []))
            station.stored_rho_yx_periods = _coerce_float_list(item.get("rho_yx_periods", []))
            station.stored_rho_yx_values = _coerce_float_list(item.get("rho_yx_values", []))
            station.stored_rho_eff_periods = _coerce_float_list(item.get("rho_eff_periods", []))
            station.stored_rho_eff_values = _coerce_float_list(item.get("rho_eff_values", []))
            stations.append(station)
        except (TypeError, ValueError):
            continue
    return stations
