from __future__ import annotations

import math
from copy import deepcopy
from typing import Any

import numpy as np

from mtvis.femtic_export import (
    DEFAULT_FEMTIC_AIR_GROWTH_FACTOR,
    _make_air_edges_km,
)
from mtvis.i18n import message_text


DHEXA_WARNING_TEXT = {
    "coarse_edge": "Custom finest edge is coarser than the current core recommendation.",
    "small_cuboid": "Custom finest cuboid {axis} is smaller than the automatic recommendation.",
    "core_center_warning": "Custom finest cuboid does not cover the recommended core center.",
    "outer_warning": "Custom outer refinement does not cover the automatic reference envelope.",
}


def _positive_axis(model: dict[str, Any], name: str) -> np.ndarray:
    values = np.asarray(model.get(name, []), dtype=float)
    if values.ndim != 1 or values.size == 0:
        raise ValueError(message_text("dhexa.reference_axis_empty", source_locale="en", axis=name))
    if not np.all(np.isfinite(values)) or np.any(values <= 0.0):
        raise ValueError(message_text("dhexa.reference_axis_values", source_locale="en", axis=name))
    return values


def _model_origin(model: dict[str, Any]) -> tuple[float, float, float]:
    origin = model.get("origin", (0.0, 0.0, 0.0))
    values = tuple(float(origin[index]) if len(origin) > index else 0.0 for index in range(3))
    if not all(np.isfinite(values)):
        raise ValueError(message_text("dhexa.reference_origin", source_locale="en"))
    return values


def _required_interval(
    edges: np.ndarray,
    widths: np.ndarray,
    threshold: float,
) -> tuple[float, float] | None:
    mask = widths < threshold * (1.0 - 1.0e-12)
    indices = np.flatnonzero(mask)
    if indices.size == 0:
        return None
    return float(edges[indices[0]]), float(edges[indices[-1] + 1])


def attainable_horizontal_edge_km(initial_edge_km: float, requested_lh_km: float) -> float:
    """Return the dyadic horizontal edge attainable for an ``lh`` upper limit."""
    initial_edge = float(initial_edge_km)
    requested = float(requested_lh_km)
    if not np.isfinite(initial_edge) or initial_edge <= 0.0:
        raise ValueError(message_text("dhexa.initial_edge", source_locale="en"))
    if not np.isfinite(requested) or requested <= 0.0:
        raise ValueError(message_text("dhexa.requested_lh", source_locale="en"))
    if requested >= initial_edge:
        return initial_edge
    subdivisions = int(math.ceil(math.log2(initial_edge / requested)))
    return initial_edge / (2**subdivisions)


def automatic_lh_interval_km(
    initial_model: dict[str, Any], subdivision_level: int
) -> tuple[float, float, float]:
    """Return child boundary, serializer-safe ``lh``, and parent boundary."""
    if not isinstance(subdivision_level, (int, np.integer)) or subdivision_level < 1:
        raise ValueError(message_text("dhexa.subdivision", source_locale="en"))

    origin_x, origin_y, _ = _model_origin(initial_model)
    serialized_widths = []
    for name, origin in (("dx", origin_x), ("dy", origin_y)):
        widths = _positive_axis(initial_model, name)
        edges_km = (origin + np.concatenate(([0.0], np.cumsum(widths)))) / 1000.0
        serialized_edges = np.asarray(
            [float(f"{value:.12f}") for value in edges_km], dtype=float
        )
        actual_widths = np.diff(serialized_edges)
        if np.any(actual_widths <= 0.0):
            raise ValueError(message_text("dhexa.serialized_axis", source_locale="en", axis=name))
        serialized_widths.append(actual_widths)

    dx, dy = serialized_widths
    lower = max(float(np.max(dx)), float(np.max(dy))) / (2**subdivision_level)
    upper = max(float(np.min(dx)), float(np.min(dy))) / (
        2 ** (subdivision_level - 1)
    )
    if not lower < upper:
        raise ValueError(message_text("dhexa.lh_interval", source_locale="en"))

    interval = upper - lower
    minimum_margin = 0.25 * interval
    for fraction in (0.5, 0.375, 0.625):
        serialized_lh = float(f"{lower + fraction * interval:.12f}")
        if (
            serialized_lh - lower >= minimum_margin
            and upper - serialized_lh >= minimum_margin
        ):
            return lower, serialized_lh, upper
    raise ValueError(message_text("dhexa.lh_precision", source_locale="en"))


def cuboid_plan_view_polygon(
    cuboids: dict[str, Any], item: dict[str, Any]
) -> tuple[np.ndarray, np.ndarray]:
    """Return a closed cuboid footprint as local east/north coordinates in km."""
    center_north = float(cuboids["center_x_km"])
    center_east = float(cuboids["center_y_km"])
    angle = math.radians(float(cuboids.get("rotation_deg", 0.0)))
    half_north = 0.5 * float(item["a_km"])
    half_east = 0.5 * float(item["b_km"])
    local_north = np.array(
        [-half_north, half_north, half_north, -half_north, -half_north],
        dtype=float,
    )
    local_east = np.array(
        [-half_east, -half_east, half_east, half_east, -half_east],
        dtype=float,
    )
    north = center_north + local_north * math.cos(angle) - local_east * math.sin(angle)
    east = center_east + local_north * math.sin(angle) + local_east * math.cos(angle)
    return east, north


def _dyadic_edges(edges: np.ndarray, subdivision_level: int) -> np.ndarray:
    factor = 2 ** (subdivision_level - 1)
    fractions = np.arange(factor, dtype=float) / factor
    refined = edges[:-1, None] + np.diff(edges)[:, None] * fractions
    return np.concatenate((refined.ravel(), edges[-1:]))


def _horizontal_cells_touching_cuboid_nodes(
    east_edges: np.ndarray,
    north_edges: np.ndarray,
    cuboids: dict[str, Any],
    item: dict[str, Any],
) -> int:
    level = int(item["subdivision_level"])
    east_nodes = _dyadic_edges(east_edges, level)
    north_nodes = _dyadic_edges(north_edges, level)
    center_east = float(cuboids["center_y_km"])
    center_north = float(cuboids["center_x_km"])
    half_east = 0.5 * float(item["b_km"])
    half_north = 0.5 * float(item["a_km"])
    angle = math.radians(float(cuboids.get("rotation_deg", 0.0)))
    bbox_east = abs(math.cos(angle)) * half_east + abs(math.sin(angle)) * half_north
    bbox_north = abs(math.sin(angle)) * half_east + abs(math.cos(angle)) * half_north

    east_start = max(0, int(np.searchsorted(east_nodes, center_east - bbox_east)) - 1)
    east_stop = min(
        east_nodes.size,
        int(np.searchsorted(east_nodes, center_east + bbox_east, side="right")) + 1,
    )
    north_start = max(0, int(np.searchsorted(north_nodes, center_north - bbox_north)) - 1)
    north_stop = min(
        north_nodes.size,
        int(np.searchsorted(north_nodes, center_north + bbox_north, side="right")) + 1,
    )
    east_grid, north_grid = np.meshgrid(
        east_nodes[east_start:east_stop],
        north_nodes[north_start:north_stop],
    )
    delta_east = east_grid - center_east
    delta_north = north_grid - center_north
    local_north = delta_north * math.cos(angle) + delta_east * math.sin(angle)
    local_east = -delta_north * math.sin(angle) + delta_east * math.cos(angle)
    inside = (np.abs(local_north) <= half_north * (1.0 + 1.0e-12)) & (
        np.abs(local_east) <= half_east * (1.0 + 1.0e-12)
    )
    touching = inside[:-1, :-1] | inside[1:, :-1] | inside[:-1, 1:] | inside[1:, 1:]
    return int(np.count_nonzero(touching))


def _estimate_cells(initial_model: dict[str, Any], cuboids: dict[str, Any]) -> int:
    """Estimate active global elements, including air but excluding obs-site."""
    dx = _positive_axis(initial_model, "dx")
    dy = _positive_axis(initial_model, "dy")
    dz = _positive_axis(initial_model, "dz")
    origin_x, origin_y, _ = _model_origin(initial_model)
    east_edges = (origin_x + np.concatenate(([0.0], np.cumsum(dx)))) / 1000.0
    north_edges = (origin_y + np.concatenate(([0.0], np.cumsum(dy)))) / 1000.0
    earth_depth_edges = np.concatenate(([0.0], np.cumsum(dz))) / 1000.0
    air_edges = _make_air_edges_km(
        min_earth_thickness_km=float(np.min(dz)) / 1000.0,
        target_air_thickness_km=float(np.sum(dz)) / 1000.0,
        air_growth_factor=DEFAULT_FEMTIC_AIR_GROWTH_FACTOR,
    )
    depth_edges = np.concatenate((air_edges[:-1], earth_depth_edges))
    center_z = float(cuboids["center_z_km"])
    items = list(cuboids["items"])
    max_level = max(int(item["subdivision_level"]) for item in items)
    partitions = 0
    for level in range(1, max_level + 1):
        item = next(
            item
            for item in reversed(items)
            if int(item["subdivision_level"]) >= level
        )
        level_item = {**item, "subdivision_level": level}
        lower_z = center_z - 0.5 * float(item["c_km"])
        upper_z = center_z + 0.5 * float(item["c_km"])
        inside_z = (depth_edges >= lower_z) & (depth_edges <= upper_z)
        vertical_cells = int(np.count_nonzero(inside_z[:-1] | inside_z[1:]))
        horizontal_cells = _horizontal_cells_touching_cuboid_nodes(
            east_edges, north_edges, cuboids, level_item
        )
        partitions += horizontal_cells * vertical_cells

    initial_cells = (east_edges.size - 1) * (north_edges.size - 1) * (
        depth_edges.size - 1
    )
    # Each direct quadtree partition replaces one active parent with four children.
    return int(initial_cells + 3 * partitions)


def evaluate_dhexa_plan(
    automatic_plan: dict[str, Any], cuboids: dict[str, Any]
) -> dict[str, Any]:
    """Validate manual cuboids and recalculate their estimate and diagnostics."""
    plan = deepcopy(automatic_plan)
    if not isinstance(cuboids, dict):
        raise ValueError(message_text("dhexa.cuboids_mapping", source_locale="en"))
    center_values = [
        float(cuboids.get(name, np.nan))
        for name in ("center_x_km", "center_y_km", "center_z_km", "rotation_deg")
    ]
    if not all(np.isfinite(center_values)):
        raise ValueError(message_text("dhexa.cuboids_center", source_locale="en"))

    initial = plan["initial_model"]
    initial_edge = max(max(initial["dx"]), max(initial["dy"])) / 1000.0
    items: list[dict[str, Any]] = []
    for index, raw_item in enumerate(cuboids.get("items") or []):
        item = {
            name: float(raw_item.get(name, np.nan))
            for name in ("a_km", "b_km", "c_km", "lh_km")
        }
        if not all(np.isfinite(value) and value > 0.0 for value in item.values()):
            raise ValueError(message_text("dhexa.cuboids_level", source_locale="en", level=index))
        if items and any(item[name] < items[-1][name] for name in item):
            raise ValueError(message_text("dhexa.cuboids_order", source_locale="en"))
        item["expected_edge_km"] = attainable_horizontal_edge_km(
            initial_edge, item["lh_km"]
        )
        item["subdivision_level"] = int(
            round(math.log2(initial_edge / item["expected_edge_km"]))
        )
        item["reason"] = "custom"
        items.append(item)
    if not items:
        raise ValueError(message_text("dhexa.cuboids_empty", source_locale="en"))

    evaluated_cuboids = {
        "center_x_km": center_values[0],
        "center_y_km": center_values[1],
        "center_z_km": center_values[2],
        "rotation_deg": center_values[3],
        "items": items,
    }
    estimated = _estimate_cells(initial, evaluated_cuboids)
    metrics = plan["metrics"]
    metrics.update(
        {
            "achieved_min_edge_km": items[0]["expected_edge_km"],
            "estimated_global_total_cells": estimated,
        }
    )
    automatic_items = automatic_plan["cuboids"]["items"]
    warnings: list[str] = []
    if items[0]["expected_edge_km"] > metrics["core_resolution_km"] * (1.0 + 1.0e-12):
        warnings.append(DHEXA_WARNING_TEXT["coarse_edge"])
    for name, label in (("a_km", "a"), ("b_km", "b"), ("c_km", "c")):
        if items[0][name] < automatic_items[0][name]:
            warnings.append(DHEXA_WARNING_TEXT["small_cuboid"].format(axis=label))
    automatic_center = automatic_plan["cuboids"]
    delta_north = float(automatic_center["center_x_km"]) - center_values[0]
    delta_east = float(automatic_center["center_y_km"]) - center_values[1]
    angle = math.radians(-center_values[3])
    local_north = delta_north * math.cos(angle) - delta_east * math.sin(angle)
    local_east = delta_north * math.sin(angle) + delta_east * math.cos(angle)
    if abs(local_north) > 0.5 * items[0]["a_km"] or abs(local_east) > 0.5 * items[0]["b_km"]:
        warnings.append(DHEXA_WARNING_TEXT["core_center_warning"])
    if items[-1]["a_km"] < automatic_items[-1]["a_km"] or items[-1]["b_km"] < automatic_items[-1]["b_km"]:
        warnings.append(DHEXA_WARNING_TEXT["outer_warning"])
    plan["cuboids"] = evaluated_cuboids
    plan["warnings"] = warnings
    plan["mode"] = "manual"
    return plan


def plan_obs_site_template(
    dhexa_plan: dict[str, Any], station_spacing_km: float
) -> dict[str, Any]:
    """Build one small recommendation-derived point-refinement template."""
    metrics = dhexa_plan["metrics"]
    global_edge = float(metrics["achieved_min_edge_km"])
    initial_edge = max(
        float(metrics["initial_horizontal_edge_x_km"]),
        float(metrics["initial_horizontal_edge_y_km"]),
    )
    global_level = int(dhexa_plan["cuboids"]["items"][0]["subdivision_level"])
    local_edge = global_edge / 2.0
    spacing = float(station_spacing_km)
    if not np.isfinite(spacing) or spacing <= 0.0:
        spacing = 4.0 * global_edge
    inner_length = min(max(3.0 * local_edge, spacing), 6.0 * local_edge)
    outer_length = max(2.0 * inner_length, 3.0 * global_edge)
    local_lower, local_lh, local_upper = automatic_lh_interval_km(
        dhexa_plan["initial_model"], global_level + 1
    )
    global_lower, global_lh, global_upper = automatic_lh_interval_km(
        dhexa_plan["initial_model"], global_level
    )
    return {
        "items": [
            {
                "length_km": inner_length,
                "lh_km": local_lh,
                "oblateness": 0.0,
                "expected_edge_km": attainable_horizontal_edge_km(initial_edge, local_lh),
                "lh_lower_boundary_km": local_lower,
                "lh_upper_boundary_km": local_upper,
            },
            {
                "length_km": outer_length,
                "lh_km": global_lh,
                "oblateness": 0.0,
                "expected_edge_km": attainable_horizontal_edge_km(initial_edge, global_lh),
                "lh_lower_boundary_km": global_lower,
                "lh_upper_boundary_km": global_upper,
            },
        ],
        "station_spacing_km": spacing,
        "note": "one attainable level finer than the global core; shared by all observation sites",
    }


def _shift_automatic_cuboids_down(cuboids: list[dict[str, Any]]) -> float:
    intended_bottoms_km = [0.5 * float(item["c_km"]) for item in cuboids]
    center_z_km = 0.5 * min(intended_bottoms_km)
    for item, bottom_km in zip(cuboids, intended_bottoms_km):
        item["c_km"] = 2.0 * (bottom_km - center_z_km)
    return center_z_km


def plan_dhexa_mesh(reference_model: dict[str, Any]) -> dict[str, Any]:
    """Convert an internal reference envelope into a coarse D-Hexa plan.

    The reference envelope carries the shared physical limits into the planner.
    The initial horizontal mesh is uniform and coarse; nested CUBOIDS recover
    only the dyadic horizontal levels required by that envelope. Vertical
    spacing and total depth are preserved unchanged.
    """
    dx = _positive_axis(reference_model, "dx")
    dy = _positive_axis(reference_model, "dy")
    dz = _positive_axis(reference_model, "dz")
    origin_x, origin_y, origin_z = _model_origin(reference_model)

    core_x = float(reference_model.get("core_cell_size_x_m", np.min(dx)))
    core_y = float(reference_model.get("core_cell_size_y_m", np.min(dy)))
    if not np.isfinite(core_x) or core_x <= 0.0:
        core_x = float(np.min(dx))
    if not np.isfinite(core_y) or core_y <= 0.0:
        core_y = float(np.min(dy))
    core_resolution_m = min(core_x, core_y)

    max_reference_edge_m = float(max(np.max(dx), np.max(dy)))
    reference_level_count = max(
        1,
        int(math.ceil(math.log2(max_reference_edge_m / core_resolution_m))),
    )
    # Leave the outermost coarse reference level in the initial mesh.  This is
    # the transition guard required by makeDHexaMesh's 2:1 neighbor balancing.
    initial_level_count = max(1, reference_level_count - 1)
    initial_target_m = core_resolution_m * (2**initial_level_count)

    extent_east_m = float(np.sum(dx))
    extent_north_m = float(np.sum(dy))
    initial_nx = max(1, int(math.ceil(extent_east_m / initial_target_m)))
    initial_ny = max(1, int(math.ceil(extent_north_m / initial_target_m)))
    initial_dx_m = extent_east_m / initial_nx
    initial_dy_m = extent_north_m / initial_ny
    initial_edge_m = max(initial_dx_m, initial_dy_m)
    subdivision_count = max(
        1,
        int(math.ceil(math.log2(initial_edge_m / core_resolution_m))),
    )

    east_edges = origin_x + np.concatenate(([0.0], np.cumsum(dx)))
    north_edges = origin_y + np.concatenate(([0.0], np.cumsum(dy)))
    initial_east_edges = np.linspace(east_edges[0], east_edges[-1], initial_nx + 1)
    initial_north_edges = np.linspace(north_edges[0], north_edges[-1], initial_ny + 1)

    finest_threshold_m = initial_edge_m / (2 ** (subdivision_count - 1))
    finest_east = _required_interval(east_edges, dx, finest_threshold_m)
    finest_north = _required_interval(north_edges, dy, finest_threshold_m)
    center_east_m = (
        0.5 * (finest_east[0] + finest_east[1])
        if finest_east is not None
        else 0.5 * (east_edges[0] + east_edges[-1])
    )
    center_north_m = (
        0.5 * (finest_north[0] + finest_north[1])
        if finest_north is not None
        else 0.5 * (north_edges[0] + north_edges[-1])
    )

    depth_edges_m = np.concatenate(([0.0], np.cumsum(dz)))
    cuboids: list[dict[str, Any]] = []
    previous_geometry: tuple[float, float] | None = None
    for subdivision_level in range(subdivision_count, 0, -1):
        next_coarser_m = initial_edge_m / (2 ** (subdivision_level - 1))
        east_interval = _required_interval(east_edges, dx, next_coarser_m)
        north_interval = _required_interval(north_edges, dy, next_coarser_m)
        if east_interval is None or north_interval is None:
            continue

        east_length_m = 2.0 * max(
            center_east_m - east_interval[0],
            east_interval[1] - center_east_m,
        )
        north_length_m = 2.0 * max(
            center_north_m - north_interval[0],
            north_interval[1] - center_north_m,
        )
        geometry = (north_length_m, east_length_m)
        if previous_geometry is not None and np.allclose(
            geometry, previous_geometry, rtol=0.0, atol=1.0e-9
        ):
            continue

        horizontal_limit_m = initial_edge_m / (2**subdivision_level)
        depth_indices = np.flatnonzero(dz <= horizontal_limit_m * (1.0 + 1.0e-12))
        deepest_edge_index = int(depth_indices[-1] + 1) if depth_indices.size else 1
        refinement_depth_m = float(depth_edges_m[deepest_edge_index])

        cuboids.append(
            {
                "a_km": north_length_m / 1000.0,
                "b_km": east_length_m / 1000.0,
                # c/2 is the intended refinement depth below ground.  The
                # common automatic center is shifted after the earth estimate.
                "c_km": 2.0 * refinement_depth_m / 1000.0,
                "expected_edge_km": horizontal_limit_m / 1000.0,
                "subdivision_level": subdivision_level,
                "reason": "survey core" if not cuboids else "reference spacing transition",
            }
        )
        previous_geometry = geometry

    if not cuboids:
        raise ValueError(message_text("dhexa.refinement_unneeded", source_locale="en"))

    rotation_deg = float(reference_model.get("rotation", 0.0) or 0.0)
    if not np.isfinite(rotation_deg):
        rotation_deg = 0.0

    center_z_km = _shift_automatic_cuboids_down(cuboids)

    reference_cells = int(dx.size * dy.size * dz.size)
    initial_cells = int(initial_nx * initial_ny * dz.size)
    metadata_names = (
        "projection_epsg",
        "center_east",
        "center_north",
        "center_lat",
        "center_lon",
        "topography_center_east",
        "topography_center_north",
    )
    initial_model = {
        "dx": np.diff(initial_east_edges).tolist(),
        "dy": np.diff(initial_north_edges).tolist(),
        "dz": dz.tolist(),
        "origin": [float(initial_east_edges[0]), float(initial_north_edges[0]), origin_z],
        "rotation": rotation_deg,
        **{
            name: reference_model.get(name)
            for name in metadata_names
            if reference_model.get(name) is not None
        },
    }
    for cuboid in cuboids:
        lower, safe_lh, upper = automatic_lh_interval_km(
            initial_model, int(cuboid["subdivision_level"])
        )
        cuboid.update(
            {
                "lh_km": safe_lh,
                "lh_lower_boundary_km": lower,
                "lh_upper_boundary_km": upper,
            }
        )

    cuboid_plan = {
        # FEMTIC axes: X=north, Y=east.
        "center_x_km": center_north_m / 1000.0,
        "center_y_km": center_east_m / 1000.0,
        "center_z_km": center_z_km,
        "rotation_deg": rotation_deg,
        "items": cuboids,
    }
    estimated_cells = _estimate_cells(initial_model, cuboid_plan)

    return {
        "initial_model": initial_model,
        "cuboids": cuboid_plan,
        "metrics": {
            "core_resolution_km": core_resolution_m / 1000.0,
            "achieved_min_edge_km": cuboids[0]["expected_edge_km"],
            "initial_horizontal_edge_x_km": initial_dx_m / 1000.0,
            "initial_horizontal_edge_y_km": initial_dy_m / 1000.0,
            "initial_nx": initial_nx,
            "initial_ny": initial_ny,
            "initial_nz": int(dz.size),
            "initial_cells": initial_cells,
            "reference_regular_cells": reference_cells,
            "reference_regular_nx": int(dx.size),
            "reference_regular_ny": int(dy.size),
            "estimated_global_total_cells": estimated_cells,
            "depth_km": float(np.sum(dz)) / 1000.0,
            "padding_preserved": True,
            "vertical_policy": "refine while regular dz <= horizontal lh",
            "estimate_note": "rough global total including air; obs-site and residual balancing excluded",
        },
        "warnings": [],
    }
