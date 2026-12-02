from __future__ import annotations
import csv
import io
import os
from pathlib import Path
import subprocess
from typing import Any, Dict

import numpy as np
from mtvis.i18n import message_text
from mtvis.mt_data_structures import ComponentData, FrequencyData, StationData

DEFAULT_FEMTIC_AIR_LAYER_COUNT = 7
DEFAULT_FEMTIC_AIR_GROWTH_FACTOR = 2.0
DEFAULT_FEMTIC_AIR_RESISTIVITY = 1.0e10
DEFAULT_FEMTIC_TOPOGRAPHY_MAX_POINTS = 3
DEFAULT_FEMTIC_TOPOGRAPHY_SEARCH_RADIUS_KM = 3.0
DEFAULT_FEMTIC_TOPOGRAPHY_EPSILON_KM = 0.001
DEFAULT_FEMTIC_IMPEDANCE_DIAG_ERROR_FRACTION = 0.2
DEFAULT_FEMTIC_IMPEDANCE_OFFDIAG_ERROR_FRACTION = 0.05
DEFAULT_FEMTIC_TIPPER_ABS_ERROR = 0.1
DEFAULT_FEMTIC_TARGET_WAVE_SIGN = "-"
DEFAULT_FEMTIC_IMPEDANCE_UNITS_INTERNAL = "[mV/km]/[nT]"
DEFAULT_FEMTIC_CONTROL_MESH_TYPE = 2
DEFAULT_FEMTIC_CONTROL_INV_METHOD = 1
DEFAULT_FEMTIC_CONTROL_DATA_SPACE_METHOD = 1
DEFAULT_FEMTIC_CONTROL_FWD_SOLVER = 0
DEFAULT_FEMTIC_CONTROL_DIV_NUM_RHS_FWD = 1
DEFAULT_FEMTIC_CONTROL_DIV_NUM_RHS_INV = 1
DEFAULT_FEMTIC_CONTROL_ELEC_FIELD = 0
DEFAULT_FEMTIC_CONTROL_OWNER_ELEMENT = -1
DEFAULT_FEMTIC_CONTROL_SMALL_VALUE = 1.0e-4
DEFAULT_FEMTIC_CONTROL_OUTPUT_PARAMS = (0, 4)
DEFAULT_FEMTIC_CONTROL_OFILE_TYPE = 0
DEFAULT_FEMTIC_CONTROL_DISTORTION = 0
DEFAULT_FEMTIC_CONTROL_TRADE_OFF_PARAM = 0.1
DEFAULT_FEMTIC_CONTROL_ITERATION_START = 0
DEFAULT_FEMTIC_CONTROL_ITERATION_END = 10
DEFAULT_FEMTIC_CONTROL_CONVERGE = 1.0
DEFAULT_FEMTIC_CONTROL_STEP_LENGTH = (1.0, 0.01, 4.0)
DEFAULT_FEMTIC_CONTROL_NUM_TO_INCREASE = 2
DEFAULT_FEMTIC_CONTROL_STEP_FACTORS = (0.5, 2.0)
DEFAULT_FEMTIC_CONTROL_RETRIAL = 5


def _finite_float_or(value: Any, default: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return float(default)
    if not np.isfinite(parsed):
        return float(default)
    return float(parsed)


def _positive_float(value: Any, name: str) -> float:
    parsed = _finite_float_or(value, np.nan)
    if not np.isfinite(parsed) or parsed <= 0.0:
        raise ValueError(message_text("regular.positive", source_locale="en", field=name))
    return float(parsed)


def _format_decimal(value: Any, decimals: int = 12) -> str:
    text = f"{float(value):.{int(decimals)}f}".rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text


def _format_scientific(value: Any, decimals: int = 2) -> str:
    return f"{float(value):.{int(decimals)}E}"


def _normalize_wave_sign(value: Any, default: str = "+") -> str:
    sign = str(value or "").strip()
    return sign if sign in {"+", "-"} else default


def _normalize_units_text(value: Any) -> str:
    return str(value or "").strip().lower().replace(" ", "")


def _default_femtic_num_threads() -> int:
    try:
        import psutil  # type: ignore

        physical = psutil.cpu_count(logical=False)
        if physical and physical > 0:
            return int(physical)
    except (ImportError, AttributeError, TypeError, ValueError):
        pass

    if os.name == "nt":
        try:
            completed = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "(Get-CimInstance Win32_Processor | Measure-Object -Property NumberOfCores -Sum).Sum",
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=5,
            )
            physical = int(str(completed.stdout).strip())
            if physical > 0:
                return physical
        except (
            OSError,
            subprocess.SubprocessError,
            ValueError,
        ):
            pass

    logical = os.cpu_count() or 1
    return max(1, int(logical))


def _femtic_impedance_scale_from_internal_units(units_text: Any) -> float:
    normalized = _normalize_units_text(units_text)
    if not normalized or normalized == "[mv/km]/[nt]":
        return float(np.pi / 2500.0)
    if normalized == "[v/m]/[t]":
        return float(4.0 * np.pi * 1.0e-7)
    raise ValueError(message_text("regular.femtic_z_units", source_locale="en", units=units_text))


def _component_is_finite(component: ComponentData | None) -> bool:
    if component is None:
        return False
    return (
        np.isfinite(float(component.period))
        and float(component.period) > 0.0
        and np.isfinite(float(component.real))
        and np.isfinite(float(component.imag))
    )


def _frequency_hz_from_period(period: Any) -> float:
    period_value = _positive_float(period, "period")
    return 1.0 / period_value


def _convert_complex_for_femtic(
    *,
    real: float,
    imag: float,
    source_wave_sign: str,
    scale: float = 1.0,
) -> tuple[float, float]:
    real_value = float(real) * float(scale)
    imag_value = float(imag) * float(scale)
    if _normalize_wave_sign(source_wave_sign) != DEFAULT_FEMTIC_TARGET_WAVE_SIGN:
        imag_value *= -1.0
    return real_value, imag_value


def _station_xy_km(station: StationData) -> tuple[float, float] | None:
    try:
        # Internal station coordinates follow the usual MTvis/ModEM convention:
        # station.x = east, station.y = north. FEMTIC files must use the same
        # horizontal axis order as ModEM: X = south-north, Y = west-east.
        femtic_x_km = float(station.y) / 1000.0
        femtic_y_km = float(station.x) / 1000.0
    except (TypeError, ValueError):
        return None
    if not np.isfinite(femtic_x_km) or not np.isfinite(femtic_y_km):
        return None
    return femtic_x_km, femtic_y_km


def _impedance_default_error(
    *,
    real: float,
    imag: float,
    is_diagonal: bool,
) -> float:
    fraction = (
        DEFAULT_FEMTIC_IMPEDANCE_DIAG_ERROR_FRACTION
        if is_diagonal
        else DEFAULT_FEMTIC_IMPEDANCE_OFFDIAG_ERROR_FRACTION
    )
    return float(max(abs(real), abs(imag)) * fraction)


def _component_error_or_default(
    *,
    component: ComponentData,
    default_value: float,
    scale: float = 1.0,
) -> float:
    error_value = _finite_float_or(component.error, np.nan)
    if np.isfinite(error_value) and error_value > 0.0:
        return float(error_value) * float(scale)
    return float(default_value)


def _model_edges_km(model: Dict[str, Any]) -> tuple[np.ndarray, np.ndarray, np.ndarray, str]:
    dx = np.asarray(model.get("dx", np.array([])), dtype=float)
    dy = np.asarray(model.get("dy", np.array([])), dtype=float)
    dz = np.asarray(model.get("dz", np.array([])), dtype=float)
    if dx.size == 0 or dy.size == 0 or dz.size == 0:
        raise ValueError(message_text("regular.femtic_mesh_dimensions", source_locale="en"))

    origin = model.get("origin", (0.0, 0.0, 0.0))
    origin_x = _finite_float_or(origin[0] if len(origin) > 0 else 0.0, 0.0)
    origin_y = _finite_float_or(origin[1] if len(origin) > 1 else 0.0, 0.0)
    origin_z = _finite_float_or(origin[2] if len(origin) > 2 else 0.0, 0.0)

    east_edges_local_m = origin_x + np.concatenate(([0.0], np.cumsum(dx)))
    north_edges_local_m = origin_y + np.concatenate(([0.0], np.cumsum(dy)))
    depth_edges_m = origin_z + np.concatenate(([0.0], np.cumsum(dz)))

    # FEMTIC observe.dat station coordinates are written in the local model
    # system, so meshgen.inp must use the same local origin even when the model
    # also carries absolute projected metadata for topography/alignment.
    east_edges_km = east_edges_local_m / 1000.0
    north_edges_km = north_edges_local_m / 1000.0
    depth_edges_km = (depth_edges_m - depth_edges_m[0]) / 1000.0
    return east_edges_km, north_edges_km, depth_edges_km, "local_km"


def _default_air_growth_factor(model: Dict[str, Any]) -> float:
    return DEFAULT_FEMTIC_AIR_GROWTH_FACTOR


def _make_air_edges_km(
    *,
    min_earth_thickness_km: float,
    target_air_thickness_km: float,
    air_growth_factor: float,
) -> np.ndarray:
    first_air = _positive_float(min_earth_thickness_km, "min_earth_thickness_km")
    target_total_air = _positive_float(target_air_thickness_km, "target_air_thickness_km")
    growth = _finite_float_or(air_growth_factor, DEFAULT_FEMTIC_AIR_GROWTH_FACTOR)
    if growth <= 1.0:
        growth = DEFAULT_FEMTIC_AIR_GROWTH_FACTOR

    air_surface_up = [first_air]
    current_total = float(first_air)
    while True:
        current = float(air_surface_up[-1])
        next_value = current * growth
        next_total = current_total + float(next_value)
        # Keep extending the geometric sequence only while the total air thickness
        # moves closer to the target depth of the earth model.
        if abs(next_total - target_total_air) < abs(current_total - target_total_air):
            air_surface_up.append(float(next_value))
            current_total = next_total
            continue
        break

    air_surface_up_arr = np.asarray(air_surface_up, dtype=float)
    air_top_down = air_surface_up_arr[::-1]
    edges = [-float(np.sum(air_top_down))]
    running = edges[0]
    for thickness in air_top_down:
        running += float(thickness)
        edges.append(running)
    edges[-1] = 0.0
    return np.asarray(edges, dtype=float)


def build_femtic_rectangular_meshgen(
    *,
    model: Dict[str, Any],
    initial_resistivity: Any,
    air_resistivity: Any = DEFAULT_FEMTIC_AIR_RESISTIVITY,
    air_layer_count: int = DEFAULT_FEMTIC_AIR_LAYER_COUNT,
    air_growth_factor: Any = None,
    topography: Dict[str, Any] | None = None,
    topography_max_points: Any = DEFAULT_FEMTIC_TOPOGRAPHY_MAX_POINTS,
    topography_search_radius_km: Any = DEFAULT_FEMTIC_TOPOGRAPHY_SEARCH_RADIUS_KM,
    topography_epsilon_km: Any = DEFAULT_FEMTIC_TOPOGRAPHY_EPSILON_KM,
    topography_filename: str = "topo.xyz",
    cuboids: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    east_edges_km, north_edges_km, earth_depth_edges_km, coordinate_mode = _model_edges_km(model)
    initial_resistivity_value = _positive_float(initial_resistivity, "initial_resistivity")
    air_resistivity_value = _positive_float(air_resistivity, "air_resistivity")
    if earth_depth_edges_km.size < 2:
        raise ValueError(message_text("regular.femtic_earth_layers", source_locale="en"))

    earth_layer_thicknesses_km = np.diff(earth_depth_edges_km)
    if earth_layer_thicknesses_km.size == 0:
        raise ValueError(message_text("regular.femtic_earth_layers", source_locale="en"))
    air_edges_km = _make_air_edges_km(
        min_earth_thickness_km=float(np.nanmin(earth_layer_thicknesses_km)),
        target_air_thickness_km=float(np.nanmax(earth_depth_edges_km)),
        air_growth_factor=(
            _default_air_growth_factor(model)
            if air_growth_factor is None
            else air_growth_factor
        ),
    )
    depth_edges_km = np.concatenate((air_edges_km[:-1], earth_depth_edges_km))
    air_count = max(0, int(air_edges_km.size - 1))
    # FEMTIC mesh axes follow the ModEM file convention:
    # X = south-north, Y = west-east. Internally the model keeps dx=east and
    # dy=north, so serialization swaps horizontal axes here.
    x_edges_km = north_edges_km
    y_edges_km = east_edges_km

    topography_result = None
    if topography is not None:
        surface_east_m = np.asarray(topography.get("x_values", []), dtype=float)
        surface_north_m = np.asarray(topography.get("y_values", []), dtype=float)
        elevation_m = np.asarray(topography.get("z_grid", []), dtype=float)
        if (
            surface_east_m.ndim != 1
            or surface_north_m.ndim != 1
            or elevation_m.shape != (surface_north_m.size, surface_east_m.size)
            or surface_east_m.size == 0
            or surface_north_m.size == 0
        ):
            raise ValueError(message_text("regular.femtic_topo_shape", source_locale="en"))
        east_grid_m = np.asarray(topography.get("east_grid", []), dtype=float)
        north_grid_m = np.asarray(topography.get("north_grid", []), dtype=float)
        if east_grid_m.size or north_grid_m.size:
            if (
                east_grid_m.shape != elevation_m.shape
                or north_grid_m.shape != elevation_m.shape
            ):
                raise ValueError(message_text("regular.femtic_topo_points_shape", source_locale="en"))
        else:
            east_grid_m, north_grid_m = np.meshgrid(surface_east_m, surface_north_m)
        if not (
            np.all(np.isfinite(east_grid_m))
            and np.all(np.isfinite(north_grid_m))
            and np.all(np.isfinite(elevation_m))
        ):
            raise ValueError(message_text("regular.femtic_invalid_topo_coords", source_locale="en"))
        if float(np.min(elevation_m)) < 0.0:
            raise ValueError(message_text("regular.femtic_bathymetry", source_locale="en"))

        center_east_m = _finite_float_or(model.get("topography_center_east"), np.nan)
        center_north_m = _finite_float_or(model.get("topography_center_north"), np.nan)
        if not (np.isfinite(center_east_m) and np.isfinite(center_north_m)):
            raise ValueError(message_text("regular.femtic_topo_align", source_locale="en"))

        max_points_value = _positive_float(topography_max_points, "topography_max_points")
        max_points = int(max_points_value)
        if max_points != max_points_value:
            raise ValueError(message_text("regular.femtic_topo_max_points", source_locale="en"))
        search_radius_km = _positive_float(
            topography_search_radius_km, "topography_search_radius_km"
        )
        epsilon_km = _positive_float(topography_epsilon_km, "topography_epsilon_km")
        surface_east_km = (east_grid_m - center_east_m) / 1000.0
        surface_north_km = (north_grid_m - center_north_m) / 1000.0
        surface_z_km = -elevation_m / 1000.0

        if float(np.min(surface_z_km)) < float(np.min(depth_edges_km)) - 1.0e-12:
            raise ValueError(message_text("regular.femtic_topo_air_limit", source_locale="en"))

        topography_lines = [
            "\t".join(
                (
                    _format_decimal(north_km),
                    _format_decimal(east_km),
                    _format_decimal(z_km),
                )
            )
            for north_km, east_km, z_km in zip(
                surface_north_km.ravel(),
                surface_east_km.ravel(),
                surface_z_km.ravel(),
            )
        ]
        topography_result = {
            "text": "\n".join(topography_lines) + "\n",
            "point_count": int(elevation_m.size),
            "max_points": max_points,
            "search_radius_km": search_radius_km,
            "epsilon_km": epsilon_km,
            "z_min_km": float(np.min(surface_z_km)),
            "z_max_km": float(np.max(surface_z_km)),
        }
        if cuboids is not None:
            topography_result["covers_base_bounds"] = bool(
                np.min(surface_east_km) <= np.min(east_edges_km)
                and np.max(surface_east_km) >= np.max(east_edges_km)
                and np.min(surface_north_km) <= np.min(north_edges_km)
                and np.max(surface_north_km) >= np.max(north_edges_km)
            )

    lines = [
        "DIVISION_NUMBERS",
        f"{x_edges_km.size - 1} {y_edges_km.size - 1} {depth_edges_km.size - 1}",
        "X_COORDINATES",
    ]
    lines.extend(_format_decimal(value) for value in x_edges_km)
    lines.append("Y_COORDINATES")
    lines.extend(_format_decimal(value) for value in y_edges_km)
    lines.append("Z_COORDINATES")
    lines.extend(_format_decimal(value) for value in depth_edges_km)
    lines.extend(
        [
            "INITIAL_RESISTIVITY",
            _format_decimal(initial_resistivity_value, decimals=6),
            "AIR_RESISTIVITY",
            _format_scientific(air_resistivity_value),
        ]
    )
    cuboid_items: list[dict[str, Any]] = []
    if cuboids is not None:
        if not isinstance(cuboids, dict):
            raise ValueError(message_text("dhexa.export_cuboids_mapping", source_locale="en"))
        cuboid_items = list(cuboids.get("items") or [])
        if not cuboid_items:
            raise ValueError(message_text("dhexa.export_cuboids_empty", source_locale="en"))
        center = [
            _finite_float_or(cuboids.get(name), np.nan)
            for name in ("center_x_km", "center_y_km", "center_z_km")
        ]
        rotation_deg = _finite_float_or(cuboids.get("rotation_deg"), np.nan)
        if not all(np.isfinite(center)) or not np.isfinite(rotation_deg):
            raise ValueError(message_text("dhexa.cuboids_center", source_locale="en"))

        rows: list[tuple[float, float, float, float]] = []
        for item in cuboid_items:
            if not isinstance(item, dict):
                raise ValueError(message_text("dhexa.export_cuboid_mapping", source_locale="en"))
            row = tuple(
                _positive_float(item.get(name), f"cuboid {name}")
                for name in ("a_km", "b_km", "c_km", "lh_km")
            )
            if rows and any(row[index] < rows[-1][index] for index in range(4)):
                raise ValueError(message_text("dhexa.cuboids_order", source_locale="en"))
            rows.append(row)

        lines.extend(
            [
                "CUBOIDS",
                " ".join(_format_decimal(value) for value in center),
                _format_decimal(rotation_deg),
                str(len(rows)),
            ]
        )
        lines.extend(" ".join(_format_decimal(value) for value in row) for row in rows)
    if topography_result is not None:
        lines.extend(
            [
                "TOPO",
                str(topography_filename or "topo.xyz"),
                str(topography_result["max_points"]),
                _format_decimal(topography_result["search_radius_km"]),
                _format_decimal(topography_result["epsilon_km"]),
            ]
        )
    lines.append("END")

    return {
        "text": "\n".join(lines) + "\n",
        "nx": int(x_edges_km.size - 1),
        "ny": int(y_edges_km.size - 1),
        "nz": int(depth_edges_km.size - 1),
        "air_layer_count": int(air_count),
        "coordinate_mode": coordinate_mode,
        "projection_epsg": model.get("projection_epsg"),
        "x_min_km": float(np.nanmin(x_edges_km)),
        "x_max_km": float(np.nanmax(x_edges_km)),
        "y_min_km": float(np.nanmin(y_edges_km)),
        "y_max_km": float(np.nanmax(y_edges_km)),
        "x_axis": "south_north",
        "y_axis": "west_east",
        "east_min_km": float(np.nanmin(east_edges_km)),
        "east_max_km": float(np.nanmax(east_edges_km)),
        "north_min_km": float(np.nanmin(north_edges_km)),
        "north_max_km": float(np.nanmax(north_edges_km)),
        "air_top_km": float(np.nanmin(depth_edges_km)),
        "depth_max_km": float(np.nanmax(depth_edges_km)),
        "topography_text": None if topography_result is None else topography_result["text"],
        "topography_point_count": 0 if topography_result is None else topography_result["point_count"],
        "topography_max_points": None if topography_result is None else topography_result["max_points"],
        "topography_search_radius_km": None if topography_result is None else topography_result["search_radius_km"],
        "topography_epsilon_km": None if topography_result is None else topography_result["epsilon_km"],
        "topography_z_min_km": None if topography_result is None else topography_result["z_min_km"],
        "topography_z_max_km": None if topography_result is None else topography_result["z_max_km"],
        **(
            {"topography_covers_base_bounds": topography_result["covers_base_bounds"]}
            if topography_result is not None and "covers_base_bounds" in topography_result else {}
        ),
        "cuboid_count": len(cuboid_items),
    }


def build_femtic_observe_data_from_stations(
    *,
    stations: list[StationData],
    include_impedance: bool = True,
    include_tipper: bool = True,
    owner_element_mode: Any = None,
    source_wave_sign_impedance: str = "+",
    source_wave_sign_tipper: str = "+",
    impedance_units_internal: str = DEFAULT_FEMTIC_IMPEDANCE_UNITS_INTERNAL,
    station_provenance: dict[str, list[StationData]] | None = None,
) -> Dict[str, Any]:
    if not stations:
        raise ValueError(message_text("regular.femtic_observe_stations", source_locale="en"))

    sections: list[tuple[str, list[dict[str, Any]]]] = []
    masked_impedance_components = 0
    masked_tipper_components = 0
    impedance_scale = _femtic_impedance_scale_from_internal_units(impedance_units_internal)
    if owner_element_mode is None:
        owner_element_mode = DEFAULT_FEMTIC_CONTROL_OWNER_ELEMENT if include_tipper else 0
    owner_element_mode = int(_finite_float_or(owner_element_mode, DEFAULT_FEMTIC_CONTROL_OWNER_ELEMENT))
    owner_type_for_mt = 0
    owner_type_for_vtf = 1
    write_owner_per_station = owner_element_mode == -1

    station_payloads: list[dict[str, Any]] = []
    for station_index, station in enumerate(stations):
        xy_km = _station_xy_km(station)
        if xy_km is None:
            continue
        station_payloads.append(
            {
                "key": station_index,
                "station": station,
                "x_km": xy_km[0],
                "y_km": xy_km[1],
                "impedance_rows": [],
                "tipper_rows": [],
            }
        )

    if include_impedance:
        for payload in station_payloads:
            station = payload["station"]
            rows: list[str] = []
            for freq in sorted(station.frequencies, key=lambda item: item.period, reverse=True):
                components = [freq.zxx, freq.zxy, freq.zyx, freq.zyy]
                valid_components = [_component_is_finite(component) for component in components]
                if not any(valid_components):
                    continue
                has_main_impedance = valid_components[1] or valid_components[2]

                values: list[str] = [_format_decimal(_frequency_hz_from_period(freq.period))]
                errors: list[str] = []
                for component, is_diagonal, is_valid in zip(
                    components,
                    [True, False, False, True],
                    valid_components,
                ):
                    if not is_valid:
                        values.extend(["0", "0"])
                        errors.extend(["-1", "-1"])
                        masked_impedance_components += 1
                        continue
                    real_value, imag_value = _convert_complex_for_femtic(
                        real=float(component.real),
                        imag=float(component.imag),
                        source_wave_sign=source_wave_sign_impedance,
                        scale=impedance_scale,
                    )
                    values.append(_format_decimal(real_value))
                    values.append(_format_decimal(imag_value))
                    if is_diagonal and not has_main_impedance:
                        errors.extend(["-1", "-1"])
                        masked_impedance_components += 1
                        continue
                    default_error = _impedance_default_error(
                        real=real_value,
                        imag=imag_value,
                        is_diagonal=is_diagonal,
                    )
                    errors.append(
                        _format_decimal(
                            _component_error_or_default(
                                component=component,
                                default_value=default_error,
                                scale=impedance_scale,
                            )
                        )
                    )
                    errors.append(
                        _format_decimal(
                            _component_error_or_default(
                                component=component,
                                default_value=default_error,
                                scale=impedance_scale,
                            )
                        )
                    )
                rows.append("\t".join(values + errors))
            payload["impedance_rows"] = rows

    if include_tipper:
        for payload in station_payloads:
            station = payload["station"]
            rows: list[str] = []
            for freq in sorted(station.frequencies, key=lambda item: item.period, reverse=True):
                components = [freq.tx, freq.ty]
                valid_components = [_component_is_finite(component) for component in components]
                if not any(valid_components):
                    continue

                values: list[str] = [_format_decimal(_frequency_hz_from_period(freq.period))]
                errors: list[str] = []
                for component, is_valid in zip(components, valid_components):
                    if not is_valid:
                        values.extend(["0", "0"])
                        errors.extend(["-1", "-1"])
                        masked_tipper_components += 1
                        continue
                    real_value, imag_value = _convert_complex_for_femtic(
                        real=float(component.real),
                        imag=float(component.imag),
                        source_wave_sign=source_wave_sign_tipper,
                        scale=1.0,
                    )
                    values.append(_format_decimal(real_value))
                    values.append(_format_decimal(imag_value))
                    default_error = float(DEFAULT_FEMTIC_TIPPER_ABS_ERROR)
                    errors.append(
                        _format_decimal(
                            _component_error_or_default(
                                component=component,
                                default_value=default_error,
                                scale=1.0,
                            )
                        )
                    )
                    errors.append(
                        _format_decimal(
                            _component_error_or_default(
                                component=component,
                                default_value=default_error,
                                scale=1.0,
                            )
                        )
                    )
                rows.append("\t".join(values + errors))
            payload["tipper_rows"] = rows

    impedance_payloads = [payload for payload in station_payloads if payload["impedance_rows"]]
    tipper_payloads = [
        payload
        for payload in station_payloads
        if payload["tipper_rows"] or (write_owner_per_station and include_impedance and payload["impedance_rows"])
    ] if include_tipper else []

    impedance_id_map = {
        payload["key"]: station_id
        for station_id, payload in enumerate(impedance_payloads, start=1)
    }
    tipper_id_map = {
        payload["key"]: station_id
        for station_id, payload in enumerate(tipper_payloads, start=len(impedance_payloads) + 1)
    }

    if impedance_payloads:
        impedance_entries: list[dict[str, Any]] = []
        for payload in impedance_payloads:
            station_id = impedance_id_map[payload["key"]]
            ref_id = tipper_id_map.get(payload["key"], station_id)
            impedance_entries.append(
                {
                    "station_id": station_id,
                    "ref_id": ref_id,
                    "station": payload["station"],
                    "owner_type": owner_type_for_mt if write_owner_per_station else None,
                    "x_km": payload["x_km"],
                    "y_km": payload["y_km"],
                    "rows": payload["impedance_rows"],
                }
            )
        sections.append(("MT", impedance_entries))

    if tipper_payloads:
        tipper_entries: list[dict[str, Any]] = []
        for payload in tipper_payloads:
            station_id = tipper_id_map[payload["key"]]
            tipper_entries.append(
                {
                    "station_id": station_id,
                    "ref_id": station_id,
                    "station": payload["station"],
                    "owner_type": owner_type_for_vtf if write_owner_per_station else None,
                    "x_km": payload["x_km"],
                    "y_km": payload["y_km"],
                    "rows": payload["tipper_rows"],
                }
            )
        sections.append(("VTF", tipper_entries))

    if not sections:
        raise ValueError(message_text("regular.femtic_observe_no_valid_tf", source_locale="en"))

    lines: list[str] = []
    station_registry: list[dict[str, Any]] = []
    section_station_counts: Dict[str, int] = {}
    for header, entries in sections:
        section_station_counts[header] = len(entries)
        lines.append(f"{header}\t{len(entries)}")
        for entry in entries:
            station = entry["station"]
            sources = [station] if station_provenance is None else station_provenance[station.name]
            station_registry.append({
                "femtic_id": entry["station_id"],
                "station_type": header,
                "model_x_km": _format_decimal(entry["x_km"], decimals=6),
                "model_y_km": _format_decimal(entry["y_km"], decimals=6),
                "modem_key": station.name,
                "station": station,
                "source_stations": sources,
            })
            lines.append(
                "\t".join(
                    [
                        str(entry["station_id"]),
                        str(entry["ref_id"]),
                        *(
                            [str(int(entry["owner_type"]))]
                            if entry.get("owner_type") is not None
                            else []
                        ),
                        _format_decimal(entry["x_km"], decimals=6),
                        _format_decimal(entry["y_km"], decimals=6),
                    ]
                )
            )
            lines.append(str(len(entry["rows"])))
            lines.extend(entry["rows"])
    lines.append("END")

    return {
        "text": "\n".join(lines) + "\n",
        "section_station_counts": section_station_counts,
        "station_registry": station_registry,
        "station_indices": [
            payload["key"]
            for payload in station_payloads
            if payload["impedance_rows"] or payload["tipper_rows"]
        ],
        "has_impedance": "MT" in section_station_counts,
        "has_tipper": "VTF" in section_station_counts,
        "masked_impedance_components": masked_impedance_components,
        "masked_tipper_components": masked_tipper_components,
    }


def build_femtic_stations_csv(
    station_registry: list[dict[str, Any]],
    *,
    source_coordinates_projected: bool = False,
) -> str:
    """Write metadata only for IDs and rounded coordinates actually emitted."""
    fields = (
        "femtic_id", "filename", "site_name", "easting", "northing",
        "latitude", "longitude", "model_x_km", "model_y_km", "station_type",
    )
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for entry in station_registry:
        sources = entry["source_stations"]
        source = sources[0]
        filenames = {
            (s.source_name or "") if Path(s.source_name or "").suffix.lower() == ".edi" else ""
            for s in sources
        }
        latitude = _finite_float_or(source.lat, np.nan)
        longitude = _finite_float_or(source.lon, np.nan)
        # A zero may be a loader default for a missing individual EDI coordinate.
        has_latitude = -90 <= latitude <= 90 and latitude != 0
        has_longitude = -180 <= longitude <= 180 and longitude != 0
        has_projected = source_coordinates_projected and has_latitude and has_longitude
        easting = _finite_float_or(source.x, np.nan)
        northing = _finite_float_or(source.y, np.nan)
        writer.writerow({
            "femtic_id": entry["femtic_id"],
            "station_type": entry["station_type"],
            "filename": next(iter(filenames)) if len(filenames) == 1 else "",
            "site_name": entry["modem_key"],
            "easting": easting if has_projected and np.isfinite(easting) else "",
            "northing": northing if has_projected and np.isfinite(northing) else "",
            "latitude": latitude if has_latitude else "",
            "longitude": longitude if has_longitude else "",
            "model_x_km": entry["model_x_km"],
            "model_y_km": entry["model_y_km"],
        })
    return output.getvalue()


def build_femtic_minimal_obs_site() -> Dict[str, Any]:
    return {
        "text": "0\n0\n",
        "site_count": 0,
    }


def build_femtic_obs_site(
    *,
    stations: list[StationData],
    template: Dict[str, Any],
    enabled: bool = True,
) -> Dict[str, Any]:
    """Serialize one shared point-cuboid template for FEMTIC observation sites."""
    if not enabled:
        return build_femtic_minimal_obs_site()
    if not isinstance(template, dict):
        raise ValueError(message_text("dhexa.obs_mapping", source_locale="en"))

    rows: list[tuple[float, float, float]] = []
    for item in template.get("items") or []:
        if not isinstance(item, dict):
            raise ValueError(message_text("dhexa.obs_level", source_locale="en"))
        length = _positive_float(item.get("length_km"), "obs_site length_km")
        lh = _positive_float(item.get("lh_km"), "obs_site lh_km")
        oblateness = _finite_float_or(item.get("oblateness"), np.nan)
        if not np.isfinite(oblateness) or oblateness >= 1.0:
            raise ValueError(message_text("dhexa.obs_oblateness", source_locale="en"))
        if rows and (length < rows[-1][0] or lh < rows[-1][1]):
            raise ValueError(message_text("dhexa.obs_order", source_locale="en"))
        rows.append((length, lh, oblateness))
    if not rows:
        raise ValueError(message_text("dhexa.obs_empty", source_locale="en"))

    sites = [xy for station in stations if (xy := _station_xy_km(station)) is not None]
    if not sites:
        raise ValueError(message_text("dhexa.obs_no_stations", source_locale="en"))

    lines = [str(len(sites))]
    for femtic_x_km, femtic_y_km in sites:
        lines.extend(
            [
                f"{_format_decimal(femtic_x_km)} {_format_decimal(femtic_y_km)} 0",
                str(len(rows)),
                *(" ".join(_format_decimal(value) for value in row) for row in rows),
            ]
        )
    lines.append("0")
    return {
        "text": "\n".join(lines) + "\n",
        "site_count": len(sites),
        "line_count": 0,
        "levels": [
            {"length_km": row[0], "lh_km": row[1], "oblateness": row[2]}
            for row in rows
        ],
    }


def build_femtic_basic_control(
    *,
    num_threads: Any = None,
    owner_element_mode: Any = None,
) -> Dict[str, Any]:
    threads_default = _default_femtic_num_threads()
    threads_value = max(1, int(_finite_float_or(num_threads, threads_default)))
    if owner_element_mode is None:
        owner_element_mode = DEFAULT_FEMTIC_CONTROL_OWNER_ELEMENT
    owner_element_value = int(_finite_float_or(owner_element_mode, DEFAULT_FEMTIC_CONTROL_OWNER_ELEMENT))

    lines = [
        "NUM_THREADS",
        str(threads_value),
        "MESH_TYPE",
        str(DEFAULT_FEMTIC_CONTROL_MESH_TYPE),
        "INV_METHOD",
        str(DEFAULT_FEMTIC_CONTROL_INV_METHOD),
        "DATA_SPACE_METHOD",
        str(DEFAULT_FEMTIC_CONTROL_DATA_SPACE_METHOD),
        "FWD_SOLVER",
        str(DEFAULT_FEMTIC_CONTROL_FWD_SOLVER),
        "DIV_NUM_RHS_FWD",
        str(DEFAULT_FEMTIC_CONTROL_DIV_NUM_RHS_FWD),
        "DIV_NUM_RHS_INV",
        str(DEFAULT_FEMTIC_CONTROL_DIV_NUM_RHS_INV),
        "ELEC_FIELD",
        str(DEFAULT_FEMTIC_CONTROL_ELEC_FIELD),
        "OWNER_ELEMENT",
        str(owner_element_value),
        "SMALL_VALUE",
        _format_decimal(DEFAULT_FEMTIC_CONTROL_SMALL_VALUE, decimals=6),
        "OUTPUT_PARAM",
        str(len(DEFAULT_FEMTIC_CONTROL_OUTPUT_PARAMS)),
        "\t".join(str(value) for value in DEFAULT_FEMTIC_CONTROL_OUTPUT_PARAMS),
        "OFILE_TYPE",
        str(DEFAULT_FEMTIC_CONTROL_OFILE_TYPE),
        "DISTORTION",
        str(DEFAULT_FEMTIC_CONTROL_DISTORTION),
        "TRADE_OFF_PARAM",
        _format_decimal(DEFAULT_FEMTIC_CONTROL_TRADE_OFF_PARAM, decimals=6),
        "ITERATION",
        f"{DEFAULT_FEMTIC_CONTROL_ITERATION_START} {DEFAULT_FEMTIC_CONTROL_ITERATION_END}",
        "CONVERGE",
        _format_decimal(DEFAULT_FEMTIC_CONTROL_CONVERGE, decimals=6),
        "STEP_LENGTH",
        "\t".join(_format_decimal(value, decimals=6) for value in DEFAULT_FEMTIC_CONTROL_STEP_LENGTH),
        str(DEFAULT_FEMTIC_CONTROL_NUM_TO_INCREASE),
        "\t".join(_format_decimal(value, decimals=6) for value in DEFAULT_FEMTIC_CONTROL_STEP_FACTORS),
        "RETRIAL",
        str(DEFAULT_FEMTIC_CONTROL_RETRIAL),
        "END",
    ]

    return {
        "text": "\n".join(lines) + "\n",
        "num_threads": threads_value,
        "owner_element_mode": owner_element_value,
        "mesh_type": DEFAULT_FEMTIC_CONTROL_MESH_TYPE,
        "inv_method": DEFAULT_FEMTIC_CONTROL_INV_METHOD,
        "data_space_method": DEFAULT_FEMTIC_CONTROL_DATA_SPACE_METHOD,
    }
