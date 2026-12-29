import base64
import hashlib
import io
import subprocess
import tempfile
import threading
import time
import zipfile
from pathlib import Path

import dash
import dash_mantine_components as dmc
import numpy as np
import plotly.graph_objects as go
from dash import Input, Output, State, ALL, callback_context, html, no_update

from mtvis.mt_data_structures import (
    apparent_resistivity_from_component,
    effective_apparent_resistivity,
)
from mtvis.io_parsers import (
    _estimate_projected_origin_from_local_station_xy,
    _reproject_geographic_surface_axes,
    _reproject_geographic_surface_points,
    process_topography_source,
)
from mtvis.dhexa_planner import (
    DHEXA_WARNING_TEXT,
    attainable_horizontal_edge_km,
    cuboid_plan_view_polygon,
    evaluate_dhexa_plan,
    plan_dhexa_mesh,
    plan_obs_site_template,
)
from mtvis.femtic_export import (
    DEFAULT_FEMTIC_TARGET_WAVE_SIGN,
    build_femtic_obs_site,
    build_femtic_stations_csv,
)
from mtvis.error_policy import component_error_input_ids, component_error_overrides, percent_to_fraction
from mtvis.i18n import MessageText, join_messages, message, message_text, translate
from mtvis.slice_i18n import bind_figure_text, localize_slice_figure
from mtvis.visualization_i18n import bound_text


TOPOGRAPHY_ALIGNMENT_RESIDUAL_THRESHOLD_M = 100.0
MAKE_DHEXA_MESH_EXE = (
    Path(__file__).resolve().parents[1] / "bin" / "makeDHexaMesh.exe"
)
DHEXA_BACKGROUND_RESOLUTION_SPACING_DIVISOR = 3.0
_DHEXA_GEOMETRY_INPUT_NAMES = ("meshgen.inp", "obs_site.dat", "topo.xyz")
_DHEXA_GEOMETRY_CACHE_LOCK = threading.Lock()
_DHEXA_GEOMETRY_CACHE = {}


def _effective_topography(source, decimation):
    if not source:
        return None
    try:
        factor = max(1, int(decimation)) if decimation else 1
    except (TypeError, ValueError):
        factor = 1
    return process_topography_source(source, factor)


def _topography_fill_message(meta):
    count = int(meta.get("filled_nodes_count", 0) or 0)
    if not count:
        return ""
    percent = 100 * float(meta["filled_nodes_fraction"])
    distance_km = float(meta["fill_max_distance_m"]) / 1000
    return message_text("builder.relief_fill", count=count, percent=percent, distance=distance_km)


def _bind_status_lines(rows, target):
    for index, row in enumerate(rows):
        if isinstance(row.children, MessageText):
            row.children = bound_text(row.children, f"{target}-{index}")
    return rows


def _observation_configuration(
    period_min, period_max, periods_per_decade, impedance_error, tipper_error,
    use_floor, use_ceil, impedance_mode, include_tipper,
    impedance_ceil=1.0, tipper_ceil=None, overrides=None,
):
    return {
        "period_min": period_min,
        "period_max": period_max,
        "periods_per_decade": periods_per_decade,
        "impedance_error": impedance_error,
        "tipper_error": tipper_error,
        "use_floor": use_floor,
        "use_ceil": use_ceil,
        "impedance_mode": impedance_mode,
        "include_tipper": include_tipper,
        "impedance_ceil": impedance_ceil,
        "tipper_ceil": tipper_ceil,
        "component_overrides": overrides or {},
    }


def _legacy_vtk_cell_count(path: Path) -> int | None:
    with path.open("rb") as stream:
        for line in stream:
            if line.startswith(b"CELLS "):
                try:
                    return int(line.split()[1])
                except (IndexError, ValueError):
                    return None
    return None


def _dhexa_geometry_fingerprint(
    input_files: dict[str, str], executable_path: Path
) -> str:
    digest = hashlib.sha256()
    for file_name in _DHEXA_GEOMETRY_INPUT_NAMES:
        if file_name not in input_files:
            continue
        content = input_files[file_name].encode("utf-8")
        digest.update(file_name.encode("utf-8"))
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    with executable_path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _clear_dhexa_geometry_cache() -> None:
    cached_directory = _DHEXA_GEOMETRY_CACHE.pop("temporary_directory", None)
    _DHEXA_GEOMETRY_CACHE.clear()
    if cached_directory is not None:
        cached_directory.cleanup()


def _observation_source_content_signature(
    source_kind: str, contents, filenames,
) -> str:
    """Identify the active ordered upload bytes and names, excluding event time."""
    contents = [contents] if isinstance(contents, str) else list(contents or [])
    filenames = [filenames] if isinstance(filenames, str) else list(filenames or [])
    if not contents:
        raise ValueError("Active observation source is unavailable")
    digest = hashlib.sha256(source_kind.encode("utf-8"))
    for index, payload in enumerate(contents):
        name = str(filenames[index] if index < len(filenames) else "").encode("utf-8")
        raw = base64.b64decode(str(payload).split(",", 1)[1], validate=True)
        for value in (name, raw):
            digest.update(len(value).to_bytes(8, "big"))
            digest.update(value)
    return digest.hexdigest()


def _dhexa_export_signatures(
    input_files: dict[str, str], source_content_signature: str,
    executable_path: Path = MAKE_DHEXA_MESH_EXE,
    *, geometry_fingerprint: str | None = None,
) -> dict[str, str]:
    """Bind exact package inputs; source provenance is compared independently."""
    geometry = geometry_fingerprint or _dhexa_geometry_fingerprint(input_files, executable_path)
    digest = hashlib.sha256(geometry.encode("ascii"))
    for name, text in sorted(input_files.items()):
        for value in (name.encode("utf-8"), text.encode("utf-8")):
            digest.update(len(value).to_bytes(8, "big"))
            digest.update(value)
    return {
        "geometry_fingerprint": geometry,
        **{
            field: hashlib.sha256(input_files[name].encode("utf-8")).hexdigest()
            for field, name in (
                ("obs_site_sha256", "obs_site.dat"),
                ("observe_sha256", "observe.dat"),
                ("control_sha256", "control.dat"),
            )
        },
        "archive_signature": digest.hexdigest(),
        "source_content_signature": source_content_signature,
    }


def _dhexa_freshness(generated: dict, current: dict | None) -> tuple[bool, bool]:
    required = (
        "geometry_fingerprint", "obs_site_sha256", "observe_sha256",
        "control_sha256", "archive_signature", "source_content_signature",
    )
    if not current or not all(generated.get(key) and current.get(key) for key in required):
        return False, False
    geometry_current = generated["geometry_fingerprint"] == current["geometry_fingerprint"]
    archive_current = geometry_current and all(
        generated[key] == current[key]
        for key in ("archive_signature", "source_content_signature")
    )
    return geometry_current, archive_current


# Planner diagnostics travel through Dash stores as their original English strings.
_DHEXA_WARNING_MESSAGES = {
    text.format(**params): message(f"dhexa.{key}", **params)
    for key, text in DHEXA_WARNING_TEXT.items()
    for params in ([{"axis": axis} for axis in ("a", "b", "c")] if key == "small_cuboid" else [{}])
}


def _dhexa_plan_summary(
    plan: dict,
    actual_final_elements: int | None = None,
    internal_reference_total_elements: int | None = None,
    *,
    target: str = "dhexa-plan",
):
    metrics = plan["metrics"]
    cuboids = plan["cuboids"]
    items = cuboids["items"]
    manual = plan.get("mode") == "manual"
    nan = float("nan")
    rows = [
        html.Tr([
            html.Td(index),
            html.Td(f"{item['lh_km']:.4g}"),
            html.Td(f"{item['a_km']:.4g}"),
            html.Td(f"{item['b_km']:.4g}"),
            html.Td(f"{item['c_km']:.4g}"),
            html.Td(f"{item.get('expected_edge_km', item['lh_km']):.4g}"),
            html.Td(bound_text(
                message("dhexa.core" if index == 0 else "dhexa.transition"),
                f"{target}-purpose-{index}",
            )),
        ])
        for index, item in enumerate(items)
    ]
    metric_lines = [
        message("dhexa.summary_mode", mode=message("dhexa.plan_manual" if manual else "dhexa.automatic"),
                stations=metrics.get("station_count", message("dhexa.unknown")),
                spacing=metrics.get("station_spacing_km", nan)),
        message("dhexa.summary_target", target=metrics["core_resolution_km"],
                edge=metrics["achieved_min_edge_km"], lh=items[0]["lh_km"]),
        message("dhexa.physical", period_min=metrics.get("period_min_s", nan),
                period_max=metrics.get("period_max_s", nan), rho=metrics.get("rho_ref_ohm_m", nan),
                depth=metrics.get("target_depth_km", nan),
                padding=metrics.get("target_padding_each_side_km", nan)),
        message("dhexa.summary_grid", nx=metrics["initial_nx"], ny=metrics["initial_ny"],
                nz=metrics["initial_nz"], cells=metrics["initial_cells"]),
        message("dhexa.summary_domain", east=metrics.get("domain_east_km", nan),
                north=metrics.get("domain_north_km", nan), depth=metrics["depth_km"],
                first=metrics.get("first_vertical_cell_km", nan)),
        message("dhexa.summary_center", x=cuboids["center_x_km"], y=cuboids["center_y_km"],
                z=cuboids["center_z_km"], rotation=cuboids["rotation_deg"]),
        message("dhexa.reference_earth", cells=metrics["reference_regular_cells"]),
        message("dhexa.estimate", cells=metrics["estimated_global_total_cells"]),
    ]
    if actual_final_elements is not None:
        metric_lines.append(message("dhexa.actual_balanced", cells=actual_final_elements))
        if internal_reference_total_elements:
            metric_lines.append(message("dhexa.reference_total", cells=internal_reference_total_elements))
    threshold_note = join_messages((
        message("dhexa.threshold_manual" if manual else "dhexa.threshold_auto"),
        message("dhexa.threshold_note"),
    ), separator=" ")
    return dmc.Stack(
        gap="xs",
        children=[
            *[html.Div(bound_text(line, f"{target}-metric-{i}")) for i, line in enumerate(metric_lines)],
            html.Div(
                bound_text(threshold_note, f"{target}-threshold"),
                style={"color": "#6b7280", "fontSize": "0.85rem"},
            ),
            html.Table(
                [
                    html.Thead(html.Tr([
                        html.Th(bound_text(message(f"dhexa.{key}"), f"{target}-column-{key}"))
                        for key in ("level", "lh", "x", "y", "z", "expected", "purpose")
                    ])),
                    html.Tbody(rows),
                ],
                style={"width": "100%", "fontSize": "0.85rem"},
            ),
            *[
                dmc.Alert(
                    bound_text(_DHEXA_WARNING_MESSAGES.get(warning, warning), f"{target}-warning-{i}"),
                    color="yellow", variant="light",
                )
                for i, warning in enumerate(plan.get("warnings", []))
            ],
        ],
    )


def _dhexa_reference_model(model: dict) -> dict:
    reference = dict(model)
    dz = np.asarray(reference.get("dz", []), dtype=float)
    air_layers = max(
        0,
        min(int(reference.get("topography_air_layers", 0) or 0), int(dz.size)),
    )
    reference["dz"] = dz[air_layers:]
    origin = reference.get("origin", (0.0, 0.0, 0.0))
    reference["origin"] = (
        float(origin[0]) if len(origin) > 0 else 0.0,
        float(origin[1]) if len(origin) > 1 else 0.0,
        0.0,
    )
    return reference


def _median_station_spacing_km(stations) -> float:
    points = []
    for station in stations:
        try:
            point = [float(station.x), float(station.y)]
        except (TypeError, ValueError):
            continue
        if np.all(np.isfinite(point)):
            points.append(point)
    points = np.asarray(points, dtype=float)
    if points.size == 0:
        return np.nan
    points = points.reshape((-1, 2))
    points = points[np.all(np.isfinite(points), axis=1)]
    if points.shape[0] < 2:
        return np.nan
    squared = np.sum((points[:, None, :] - points[None, :, :]) ** 2, axis=2)
    np.fill_diagonal(squared, np.inf)
    distances = np.sqrt(np.min(squared, axis=1))
    return float(np.median(distances)) / 1000.0


def _manual_cuboids_from_controls(
    rows, center_x, center_y, center_z, rotation
) -> dict:
    return {
        "center_x_km": center_x,
        "center_y_km": center_y,
        "center_z_km": center_z,
        "rotation_deg": rotation,
        "items": list(rows or []),
    }


def _run_make_dhexa_mesh_package(
    input_files: dict[str, str],
    executable_path: Path = MAKE_DHEXA_MESH_EXE,
    timeout_seconds: int = 1800,
    reuse_geometry: bool = False,
    compression_level: int | None = None,
) -> dict:
    """Run makeDHexaMesh in an isolated directory and return one ZIP download."""
    executable_path = Path(executable_path)
    if not executable_path.is_file():
        raise RuntimeError(message_text("regular.generator_not_found", path=str(executable_path)))

    if reuse_geometry:
        with _DHEXA_GEOMETRY_CACHE_LOCK:
            fingerprint_started_at = time.perf_counter()
            geometry_fingerprint = _dhexa_geometry_fingerprint(
                input_files, executable_path
            )
            fingerprint_seconds = time.perf_counter() - fingerprint_started_at
            result = _run_make_dhexa_mesh_package_once(
                input_files,
                executable_path,
                timeout_seconds,
                geometry_fingerprint=geometry_fingerprint,
                compression_level=compression_level,
            )
            result["fingerprint_seconds"] = fingerprint_seconds
            return result
    return _run_make_dhexa_mesh_package_once(
        input_files,
        executable_path,
        timeout_seconds,
        geometry_fingerprint=None,
        compression_level=compression_level,
    )


def _run_make_dhexa_mesh_package_once(
    input_files: dict[str, str],
    executable_path: Path,
    timeout_seconds: int,
    *,
    geometry_fingerprint: str | None,
    compression_level: int | None,
) -> dict:
    """Run or reuse geometry, then rebuild the current export archive."""

    started_at = time.perf_counter()
    expected_output_names = [
        "mesh.dat",
        "resistivity_block_iter0.dat",
        "MeshData.vtk",
    ]
    if "topo.xyz" in input_files:
        expected_output_names.append("depth.vtk")
    cached_directory = _DHEXA_GEOMETRY_CACHE.get("temporary_directory")
    work_directory = (
        Path(cached_directory.name) if cached_directory is not None else None
    )
    geometry_reused = bool(
        geometry_fingerprint
        and _DHEXA_GEOMETRY_CACHE.get("fingerprint") == geometry_fingerprint
        and work_directory is not None
        and all((work_directory / name).is_file() for name in expected_output_names)
        and (work_directory / "makeDHexaMesh.log").is_file()
    )
    candidate_directory = None
    if not geometry_reused:
        candidate_directory = tempfile.TemporaryDirectory(prefix="mtvis_femtic_")
        work_directory = Path(candidate_directory.name)

    try:
        input_write_started_at = time.perf_counter()
        for file_name, content in input_files.items():
            (work_directory / file_name).write_text(
                content,
                encoding="utf-8",
                newline="\n",
            )
        input_write_seconds = time.perf_counter() - input_write_started_at

        executable_seconds = 0.0
        log_name = "makeDHexaMesh.log"
        if not geometry_reused:
            executable_started_at = time.perf_counter()
            try:
                completed = subprocess.run(
                    [str(executable_path)],
                    cwd=work_directory,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout_seconds,
                    check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except subprocess.TimeoutExpired as error:
                raise RuntimeError(
                    message_text("regular.generator_timeout", seconds=timeout_seconds)
                ) from error
            executable_seconds = time.perf_counter() - executable_started_at

            log_text = "\n".join(
                part.strip()
                for part in (completed.stdout, completed.stderr)
                if part.strip()
            )
            if completed.returncode != 0:
                log_tail = log_text[-2000:] or message_text("regular.generator_no_output")
                raise RuntimeError(
                    message_text("regular.generator_exit", code=completed.returncode, log=log_tail)
                )
            (work_directory / log_name).write_text(
                log_text + ("\n" if log_text else ""),
                encoding="utf-8",
                newline="\n",
            )

        postprocessing_started_at = time.perf_counter()
        missing = [
            file_name
            for file_name in expected_output_names
            if not (work_directory / file_name).is_file()
        ]
        if missing:
            raise RuntimeError(
                message_text("regular.generator_missing", files=", ".join(missing))
            )
        actual_final_elements = (
            _DHEXA_GEOMETRY_CACHE.get("actual_final_elements")
            if geometry_reused
            else _legacy_vtk_cell_count(work_directory / "MeshData.vtk")
        )
        postprocessing_seconds = time.perf_counter() - postprocessing_started_at
        archive_names = [*input_files, *expected_output_names, log_name]
        archive_buffer = io.BytesIO()
        archive_started_at = time.perf_counter()
        with zipfile.ZipFile(
            archive_buffer,
            mode="w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=compression_level,
        ) as archive:
            for file_name in archive_names:
                archive.write(work_directory / file_name, arcname=file_name)
        archive_seconds = time.perf_counter() - archive_started_at
        response_started_at = time.perf_counter()
        archive_bytes = archive_buffer.getvalue()
        download = {
            "content": base64.b64encode(archive_bytes).decode("ascii"),
            "filename": "femtic_model.zip",
            "type": "application/zip",
            "base64": True,
        }
        response_preparation_seconds = time.perf_counter() - response_started_at

        if geometry_fingerprint and not geometry_reused:
            previous_directory = _DHEXA_GEOMETRY_CACHE.get("temporary_directory")
            _DHEXA_GEOMETRY_CACHE.clear()
            _DHEXA_GEOMETRY_CACHE.update(
                fingerprint=geometry_fingerprint,
                temporary_directory=candidate_directory,
                actual_final_elements=actual_final_elements,
            )
            candidate_directory = None
            if previous_directory is not None:
                previous_directory.cleanup()

        return {
            "download": download,
            "file_names": archive_names,
            "elapsed_seconds": time.perf_counter() - started_at,
            "input_write_seconds": input_write_seconds,
            "executable_seconds": executable_seconds,
            "postprocessing_seconds": postprocessing_seconds,
            "archive_seconds": archive_seconds,
            "response_preparation_seconds": response_preparation_seconds,
            "geometry_reused": geometry_reused,
            "geometry_fingerprint": geometry_fingerprint,
            "input_sizes": {
                name: len(content.encode("utf-8"))
                for name, content in input_files.items()
            },
            "output_sizes": {
                name: (work_directory / name).stat().st_size
                for name in expected_output_names
            },
            "archive_size": len(archive_bytes),
            "actual_final_elements": actual_final_elements,
        }
    finally:
        if candidate_directory is not None:
            candidate_directory.cleanup()


def _read_topography_disk_path(raw_path) -> tuple:
    """Read a relief file directly from a server-side path."""
    cleaned = (raw_path or "").strip().strip('"').strip("'").strip()
    if not cleaned:
        raise ValueError(message_text("builder.relief_path_missing"))
    file_path = Path(cleaned)
    if not file_path.is_file():
        raise ValueError(message_text("builder.relief_path_not_found", path=cleaned))
    return (
        file_path.read_text(encoding="utf-8", errors="ignore"),
        file_path.name,
    )


def _relief_bounds_in_station_frame(meta, station_epsg):
    """Return relief bounds expressed in the station projection frame."""
    meta = meta if isinstance(meta, dict) else {}
    x_min = float(meta.get("x_min", np.nan))
    x_max = float(meta.get("x_max", np.nan))
    y_min = float(meta.get("y_min", np.nan))
    y_max = float(meta.get("y_max", np.nan))
    if str(meta.get("coordinate_system", "")).lower() == "geographic":
        reprojected = _reproject_geographic_surface_axes(
            meta,
            int(meta.get("nx", 0) or 0),
            int(meta.get("ny", 0) or 0),
            station_epsg,
        )
        if reprojected is not None:
            east_axis, north_axis = reprojected
            x_min = float(np.min(east_axis))
            x_max = float(np.max(east_axis))
            y_min = float(np.min(north_axis))
            y_max = float(np.max(north_axis))
    return x_min, x_max, y_min, y_max


def _prepare_dhexa_topography(
    topography, model, stations, project_stations_to_model_xy_m
):
    """Express shared geographic relief in the D-Hexa model projection once."""
    if not isinstance(topography, dict):
        raise ValueError(message_text("regular.femtic_needs_relief"))
    prepared_model = dict(model)
    try:
        projection = project_stations_to_model_xy_m(
            stations=stations,
            model_epsg=model.get("projection_epsg"),
        )
        alignment = _estimate_projected_origin_from_local_station_xy(
            stations,
            projection,
            station_origin_east=model.get("center_east"),
            station_origin_north=model.get("center_north"),
        )
    except (TypeError, ValueError, RuntimeError):
        alignment = None
    if alignment is not None:
        prepared_model["topography_center_east"] = alignment["center_east"]
        prepared_model["topography_center_north"] = alignment["center_north"]

    meta = topography.get("meta") if isinstance(topography.get("meta"), dict) else {}
    if str(meta.get("coordinate_system", "")).lower() != "geographic":
        return topography, prepared_model
    reprojected = _reproject_geographic_surface_points(
        meta,
        len(topography.get("x_values") or []),
        len(topography.get("y_values") or []),
        model.get("projection_epsg"),
    )
    if reprojected is None:
        return topography, prepared_model
    east_grid, north_grid = reprojected
    prepared = dict(topography)
    prepared["east_grid"] = east_grid.tolist()
    prepared["north_grid"] = north_grid.tolist()
    return prepared, prepared_model


def _dhexa_topography_provenance(
    enabled, topography, meta, max_points, search_radius_km, epsilon_km
):
    if not bool(enabled):
        return {"enabled": False}
    grid_meta = (
        topography.get("meta")
        if isinstance(topography, dict) and isinstance(topography.get("meta"), dict)
        else {}
    )
    current_meta = meta if isinstance(meta, dict) else grid_meta

    def _number(value, cast):
        try:
            parsed = cast(value)
        except (TypeError, ValueError):
            return None
        return parsed if np.isfinite(parsed) else None

    return {
        "enabled": True,
        "source_name": current_meta.get("source_name", grid_meta.get("source_name")),
        "content_sha256": current_meta.get(
            "content_sha256", grid_meta.get("content_sha256")
        ),
        "source_sha256": current_meta.get(
            "source_sha256", grid_meta.get("source_sha256")
        ),
        "decimation_factor": _number(
            current_meta.get("decimation_factor", grid_meta.get("decimation_factor")),
            int,
        ),
        "max_points": _number(max_points, int),
        "search_radius_km": _number(search_radius_km, float),
        "epsilon_km": _number(epsilon_km, float),
    }


def topography_alignment_warning_text(model) -> str:
    """Return a shared preview/export warning for relief misalignment."""
    if not isinstance(model, dict) or not model.get("topography_active"):
        return ""
    try:
        residual = float(model.get("topography_alignment_residual_m", 0.0) or 0.0)
    except (TypeError, ValueError):
        return ""
    if (
        not np.isfinite(residual)
        or residual <= TOPOGRAPHY_ALIGNMENT_RESIDUAL_THRESHOLD_M
    ):
        return ""

    used_epsg = model.get("topography_projected_with_epsg")
    if str(model.get("topography_coordinate_system", "")).lower() == "geographic":
        relief_crs_text = (
            message("regular.alignment_epsg", epsg=used_epsg)
            if used_epsg
            else message("regular.alignment_geographic")
        )
    else:
        relief_crs_text = message("regular.alignment_projected")
    return message_text(
        "regular.alignment_warning", residual=residual,
        threshold=int(TOPOGRAPHY_ALIGNMENT_RESIDUAL_THRESHOLD_M), crs=relief_crs_text,
    )


def _air_overshoot_text(model) -> str:
    try:
        overshoot = float(model.get("air_overshoot_height_m", 0.0) or 0.0)
        actual = float(model.get("air_top_cell_m", 0.0) or 0.0)
    except (AttributeError, TypeError, ValueError):
        return ""
    if (
        not np.isfinite(overshoot)
        or not np.isfinite(actual)
        or overshoot <= 1.0
        or actual <= 0.0
    ):
        return ""
    nominal = actual + overshoot
    return message_text(
        "regular.air_overshoot", overshoot=overshoot, nominal=nominal, actual=actual,
    )


def topography_air_budget_text(model) -> str:
    """Return a shared warning when configured air blocks do not fit cleanly."""
    if not isinstance(model, dict) or not model.get("topography_active"):
        return ""
    try:
        autofill = float(model.get("air_autofill_height_m", 0.0) or 0.0)
    except (TypeError, ValueError):
        autofill = 0.0
    try:
        excess = int(model.get("air_excess_cells_dropped", 0) or 0)
    except (TypeError, ValueError):
        excess = 0
    try:
        overshoot = float(model.get("air_overshoot_height_m", 0.0) or 0.0)
    except (TypeError, ValueError):
        overshoot = 0.0

    parts = []
    if np.isfinite(autofill) and autofill > 1e-6:
        parts.append(message("regular.air_autofill", height=autofill))
    if excess > 0:
        parts.append(message("regular.air_excess", layers=excess))
    if np.isfinite(overshoot) and overshoot > 1.0 and excess == 0:
        parts.append(_air_overshoot_text(model))
    return join_messages(filter(None, parts), " ") if parts else ""


def ocean_diagnostic_messages(model, dat_result=None):
    """Return concise sea diagnostics as ``(text, warning)`` pairs."""
    if not isinstance(model, dict) or not model.get("topography_active"):
        return []

    mode = str(model.get("ocean_mode", "none") or "none")
    negative_nodes = int(model.get("topography_negative_node_count", 0) or 0)
    if mode == "none":
        if negative_nodes <= 0:
            return []
        return [(
            message_text("regular.ocean_disabled", count=negative_nodes),
            False,
        )]

    whole_error = float(model.get("ocean_conductance_error_percent", 0.0) or 0.0)
    core_error = float(
        model.get("ocean_conductance_core_error_percent", 0.0) or 0.0
    )
    mixed = int(model.get("ocean_mixed_cell_count", 0) or 0)
    mixed_core = int(model.get("ocean_mixed_core_cell_count", 0) or 0)
    messages = [(
        message_text("regular.ocean_conductance", whole=whole_error, core=core_error,
                     mixed=mixed, mixed_core=mixed_core),
        abs(whole_error) > 10.0 or abs(core_error) > 5.0,
    )]

    extrapolated = int(model.get("ocean_extrapolated_model_cells", 0) or 0)
    if extrapolated > 0:
        messages.append((
            message_text("regular.ocean_clipped", count=extrapolated),
            True,
        ))

    wet_names = []
    if isinstance(dat_result, dict):
        wet_names = list(dat_result.get("water_station_names") or [])
    if not wet_names:
        wet_names = list(model.get("ocean_wet_station_names") or [])
    if wet_names:
        shown = ", ".join(str(name) for name in wet_names[:8])
        suffix = "…" if len(wet_names) > 8 else ""
        messages.append((
            message_text("regular.ocean_wet_stations", count=len(wet_names), names=shown + suffix),
            True,
        ))

    rock_cap = float(model.get("ocean_max_rock_above_water_m", 0.0) or 0.0)
    if rock_cap > 0.0:
        messages.append((
            message_text("regular.ocean_rock_cap", height=rock_cap),
            True,
        ))

    recommended = float(model.get("ocean_recommended_first_cell_m", 0.0) or 0.0)
    if recommended > 0.0:
        messages.append((
            message_text("regular.ocean_first_cell", size=recommended),
            False,
        ))
    return messages


def _topography_relief_extremes_text(model) -> str:
    if not isinstance(model, dict) or not model.get("topography_active"):
        return ""
    extremes = model.get("relief_extremes_m")
    if not isinstance(extremes, dict) or not extremes:
        return ""

    def _range_text(lower_key, upper_key):
        lower = extremes.get(lower_key)
        upper = extremes.get(upper_key)
        if lower is None or upper is None:
            return None
        return float(lower), float(upper)

    pieces = []
    for label, lower_key, upper_key in (
        ("stations", "site_min", "site_max"),
        ("core", "core_min", "core_max"),
        ("padding", "pad_min", "pad_max"),
    ):
        value = _range_text(lower_key, upper_key)
        if value:
            pieces.append(message("regular.relief_range", area=message(f"regular.area_{label}"),
                                  low=value[0], high=value[1]))
    return message_text("regular.relief_extremes", ranges=join_messages(pieces, ", ")) if pieces else ""


def _topography_air_info_children(model):
    if not isinstance(model, dict) or not model.get("topography_active"):
        return []

    info_lines = []
    relief = _topography_relief_extremes_text(model)
    if relief:
        info_lines.append(relief)
    info_lines.append(message_text("regular.air_layer_count", count=int(model.get("topography_air_layers", 0) or 0)))
    step_all = float(model.get("max_adjacent_relief_step_m", 0.0) or 0.0)
    step_core = float(model.get("max_core_adjacent_relief_step_m", 0.0) or 0.0)
    if step_all > 0.0:
        info_lines.append(message_text("regular.relief_max_step", core=step_core, whole=step_all))

    children = [
        dmc.Alert(
            html.Div(_bind_status_lines([html.Div(line) for line in info_lines], "regular-air-preview")),
            color="gray",
            variant="light",
            style={"marginTop": "6px"},
        )
    ]
    warning = topography_air_budget_text(model)
    excess = int(model.get("air_excess_cells_dropped", 0) or 0)
    autofill = float(model.get("air_autofill_height_m", 0.0) or 0.0)
    if warning and (excess > 0 or autofill > 1e-6):
        children.append(
            dmc.Alert(
                bound_text(warning, "regular-air-warning"),
                color="red",
                variant="light",
                style={"marginTop": "6px"},
            )
        )
    elif warning:
        children.append(
            dmc.Alert(
                bound_text(warning, "regular-air-warning"),
                color="yellow",
                variant="light",
                style={"marginTop": "6px"},
            )
        )
    return children


def register_model_building_callbacks(
    app,
    logger,
    MTDataset,
    read_uploaded_edi_batch,
    read_uploaded_modem_batch,
    create_empty_edi_map_figure,
    project_stations_to_model_xy_m,
    recommend_ws_parameters,
    recommend_dat_period_grid,
    build_modem_ws_model_from_stations,
    create_edi_map_figure,
    stations_to_store_payload,
    valid_station_mask,
    stations_from_store_payload,
    make_log_period_grid,
    coerce_padding_blocks,
    split_counts_even,
    redistribute_padding_blocks,
    make_padding_block_editor_rows,
    make_air_block_editor_rows,
    default_air_blocks,
    deserialize_preview_model,
    build_preview_model_from_controls,
    serialize_preview_model,
    model_east_north_edges,
    core_bounds_east_north,
    draw_grid_slice,
    create_empty_mesh_slice_figure,
    modem_ws_model_to_string,
    modem_covariance_to_string,
    build_modem_data_from_stations,
    read_modem_content,
    read_topography_xyz_content,
    build_femtic_rectangular_meshgen,
    build_femtic_observe_data_from_stations,
    build_femtic_minimal_obs_site,
    build_femtic_basic_control,
):
    def _regular_femtic_cell_counts(model: dict) -> dict | None:
        dx = np.asarray(model.get("dx", []), dtype=float)
        dy = np.asarray(model.get("dy", []), dtype=float)
        dz = np.asarray(model.get("dz", []), dtype=float)
        topography_layers = max(
            0,
            min(int(model.get("topography_air_layers", 0) or 0), int(dz.size)),
        )
        earth_nz = int(dz.size) - topography_layers
        if dx.size == 0 or dy.size == 0 or earth_nz <= 0:
            return None

        femtic_model = dict(model)
        femtic_model["dz"] = dz[topography_layers:]
        femtic_shape = build_femtic_rectangular_meshgen(
            model=femtic_model,
            initial_resistivity=1.0,
        )
        horizontal_cells = int(dx.size * dy.size)
        air_nz = int(femtic_shape["air_layer_count"])
        earth_cells = horizontal_cells * earth_nz
        air_cells = horizontal_cells * air_nz
        return {
            "earth_nz": earth_nz,
            "air_nz": air_nz,
            "earth_cells": earth_cells,
            "air_cells": air_cells,
            "total_cells": earth_cells + air_cells,
        }

    def _normalize_model_building_source_kind(source_kind):
        if isinstance(source_kind, dict):
            source_kind = source_kind.get("kind")
        return "modem_dat" if str(source_kind or "").strip().lower() == "modem_dat" else "edi"

    def _default_wave_sign_for_source(source_kind):
        return "+"

    def _normalize_wave_sign_text(value, default="+"):
        sign = str(value or "").strip()
        return sign if sign in {"+", "-"} else default

    def _wave_sign_label(sign):
        normalized = _normalize_wave_sign_text(sign)
        return f"exp({normalized}iωt)"

    def _import_wave_sign_text(meta):
        labels = ", ".join(
            f"{kind} {_wave_sign_label(meta[f'wave_sign_{component}'])}"
            for kind, component in (("Z", "impedance"), ("T", "tipper"), ("M", "magnetic"))
        )
        source = {
            "header": "builder.tf_header",
            "inferred_from_impedance": "builder.tf_inferred",
            "default": "builder.tf_default",
            "edi_default": "builder.tf_default",
        }.get(str(meta.get("wave_sign_impedance_source") or "").strip().lower())
        summary = message("builder.tf_convention", signs=labels)
        if source:
            summary = message("builder.tf_with_source", summary=summary, source=message(source))
        return bound_text(summary, "builder-source-tf-convention")

    def _format_wave_sign_summary(
        *,
        impedance_sign,
        tipper_sign=None,
        magnetic_sign=None,
        prefix="TF convention",
        source_label="",
    ):
        parts = [f"Z {_wave_sign_label(impedance_sign)}"] if impedance_sign is not None else []
        if tipper_sign is not None:
            parts.append(f"T {_wave_sign_label(tipper_sign)}")
        if magnetic_sign is not None:
            parts.append(f"M {_wave_sign_label(magnetic_sign)}")
        text = (f"{prefix}: " if prefix else "") + ", ".join(parts)
        if source_label:
            text += f" ({source_label})"
        return text

    def _normalized_export_basename(value):
        raw = str(value or "").strip()
        if not raw:
            return "start_model"
        suffix_lower = raw.lower()
        for ext in (".ws", ".dat", ".cov", ".inp", ".txt"):
            if suffix_lower.endswith(ext):
                raw = raw[: -len(ext)]
                break
        raw = raw.strip().rstrip(".")
        return raw or "start_model"

    def _decode_uploaded_text_payload(uploaded_content):
        if not uploaded_content:
            raise ValueError(message_text("builder.upload_empty"))
        try:
            _, encoded_payload = str(uploaded_content).split(",", 1)
        except ValueError as error:
            raise ValueError(message_text("builder.upload_invalid")) from error

        try:
            raw_bytes = base64.b64decode(encoded_payload)
        except (ValueError, TypeError) as error:
            raise ValueError(message_text("builder.upload_decode")) from error

        for encoding in ("utf-8-sig", "utf-8", "cp1251", "latin-1"):
            try:
                return raw_bytes.decode(encoding)
            except UnicodeDecodeError:
                continue
        raise ValueError(message_text("builder.upload_text_decode"))

    def _augment_topography_meta_with_station_coverage(meta, stations_payload):
        meta_copy = dict(meta or {})
        stations = stations_from_store_payload(stations_payload)
        if not stations:
            meta_copy["covers_station_extent"] = None
            return meta_copy

        x_values = []
        y_values = []
        model_epsg = meta_copy.get("model_epsg")
        use_projected_station_coordinates = (
            str(meta_copy.get("coordinate_system", "")).lower() == "geographic"
            and model_epsg is not None
        )
        if use_projected_station_coordinates:
            try:
                projection = project_stations_to_model_xy_m(
                    stations=stations,
                    model_epsg=int(model_epsg),
                )
                east_values = np.asarray(projection.get("east", []), dtype=float)
                north_values = np.asarray(projection.get("north", []), dtype=float)
                valid_mask = np.isfinite(east_values) & np.isfinite(north_values)
                x_values = east_values[valid_mask].tolist()
                y_values = north_values[valid_mask].tolist()
            except (TypeError, ValueError, RuntimeError):
                x_values = []
                y_values = []

        if not x_values or not y_values:
            for station in stations:
                try:
                    x_value = float(station.x)
                    y_value = float(station.y)
                except (TypeError, ValueError):
                    continue
                if np.isfinite(x_value) and np.isfinite(y_value):
                    x_values.append(x_value)
                    y_values.append(y_value)

        if not x_values or not y_values:
            meta_copy["covers_station_extent"] = None
            return meta_copy

        station_x_min = float(np.min(x_values))
        station_x_max = float(np.max(x_values))
        station_y_min = float(np.min(y_values))
        station_y_max = float(np.max(y_values))
        meta_copy.update(
            {
                "station_x_min": station_x_min,
                "station_x_max": station_x_max,
                "station_y_min": station_y_min,
                "station_y_max": station_y_max,
                "covers_station_extent": bool(
                    station_x_min >= float(meta_copy.get("x_min", station_x_min))
                    and station_x_max <= float(meta_copy.get("x_max", station_x_max))
                    and station_y_min >= float(meta_copy.get("y_min", station_y_min))
                    and station_y_max <= float(meta_copy.get("y_max", station_y_max))
                ),
            }
        )
        return meta_copy

    def _augment_topography_meta_with_model_coverage(meta, preview_model_data):
        meta_copy = dict(meta or {})
        preview_model = deserialize_preview_model(preview_model_data)
        if not preview_model:
            meta_copy["covers_model_extent"] = None
            meta_copy["clipped_model_cells_estimate"] = None
            meta_copy["uncovered_model_sides"] = []
            return meta_copy

        dx = np.asarray(preview_model.get("dx", []), dtype=float)
        dy = np.asarray(preview_model.get("dy", []), dtype=float)
        if dx.size == 0 or dy.size == 0:
            meta_copy["covers_model_extent"] = None
            meta_copy["clipped_model_cells_estimate"] = None
            meta_copy["uncovered_model_sides"] = []
            return meta_copy

        origin = preview_model.get("origin", (0.0, 0.0, 0.0))
        try:
            origin_x = float(origin[0])
            origin_y = float(origin[1])
        except (TypeError, ValueError, IndexError):
            meta_copy["covers_model_extent"] = None
            meta_copy["clipped_model_cells_estimate"] = None
            meta_copy["uncovered_model_sides"] = []
            return meta_copy

        try:
            center_east = float(preview_model.get("center_east", np.nan))
        except (TypeError, ValueError):
            center_east = float(np.nan)
        try:
            center_north = float(preview_model.get("center_north", np.nan))
        except (TypeError, ValueError):
            center_north = float(np.nan)

        if not np.isfinite(center_east):
            center_east = 0.0
        if not np.isfinite(center_north):
            center_north = 0.0

        topo_x_min, topo_x_max, topo_y_min, topo_y_max = (
            _relief_bounds_in_station_frame(
                meta_copy, preview_model.get("projection_epsg")
            )
        )
        if not (
            np.isfinite(topo_x_min)
            and np.isfinite(topo_x_max)
            and np.isfinite(topo_y_min)
            and np.isfinite(topo_y_max)
        ):
            meta_copy["covers_model_extent"] = None
            meta_copy["clipped_model_cells_estimate"] = None
            meta_copy["uncovered_model_sides"] = []
            return meta_copy

        x_edges = center_east + origin_x + np.concatenate(([0.0], np.cumsum(dx)))
        y_edges = center_north + origin_y + np.concatenate(([0.0], np.cumsum(dy)))
        x_centers = 0.5 * (x_edges[:-1] + x_edges[1:])
        y_centers = 0.5 * (y_edges[:-1] + y_edges[1:])

        covers_model_extent = bool(
            float(x_edges[0]) >= topo_x_min
            and float(x_edges[-1]) <= topo_x_max
            and float(y_edges[0]) >= topo_y_min
            and float(y_edges[-1]) <= topo_y_max
        )
        clipped_model_cells = int(
            np.count_nonzero(
                (x_centers[None, :] < topo_x_min)
                | (x_centers[None, :] > topo_x_max)
                | (y_centers[:, None] < topo_y_min)
                | (y_centers[:, None] > topo_y_max)
            )
        )

        uncovered_sides = []
        tolerance = 1e-9
        if float(x_edges[0]) < topo_x_min - tolerance:
            uncovered_sides.append("запад")
        if float(x_edges[-1]) > topo_x_max + tolerance:
            uncovered_sides.append("восток")
        if float(y_edges[0]) < topo_y_min - tolerance:
            uncovered_sides.append("юг")
        if float(y_edges[-1]) > topo_y_max + tolerance:
            uncovered_sides.append("север")

        meta_copy.update(
            {
                "model_x_min": float(x_edges[0]),
                "model_x_max": float(x_edges[-1]),
                "model_y_min": float(y_edges[0]),
                "model_y_max": float(y_edges[-1]),
                "covers_model_extent": covers_model_extent,
                "clipped_model_cells_estimate": clipped_model_cells,
                "uncovered_model_sides": uncovered_sides,
            }
        )
        return meta_copy

    def _topography_stats_children(meta):
        if not meta:
            return html.Div()

        def _fmt(value):
            if value is None:
                return message_text("regular.not_available")
            try:
                parsed = float(value)
            except (TypeError, ValueError):
                return str(value)
            return f"{parsed:.6g}"

        contents = []
        if bool(meta.get("has_relief")):
            contents.append(message("regular.topo_land"))
        if bool(meta.get("has_bathymetry")):
            contents.append(message("regular.topo_bathymetry"))
        if not contents:
            contents.append(message("regular.topo_zero"))

        station_coverage_state = meta.get("covers_station_extent")
        if station_coverage_state is True:
            station_coverage_text = message_text("regular.coverage_stations_yes")
            station_coverage_style = {"color": "#065f46", "fontSize": "0.9rem"}
        elif station_coverage_state is False:
            station_coverage_text = message_text("regular.coverage_stations_no")
            station_coverage_style = {"color": "#b91c1c", "fontSize": "0.9rem"}
        else:
            station_coverage_text = message_text("regular.coverage_stations_pending")
            station_coverage_style = {"color": "#6b7280", "fontSize": "0.9rem"}

        model_coverage_state = meta.get("covers_model_extent")
        uncovered_model_sides = [str(side) for side in (meta.get("uncovered_model_sides") or []) if side]
        clipped_model_cells = int(meta.get("clipped_model_cells_estimate", 0) or 0)
        if model_coverage_state is True:
            model_coverage_text = message_text("regular.coverage_mesh_yes")
            model_coverage_style = {"color": "#065f46", "fontSize": "0.9rem"}
        elif model_coverage_state is False:
            parts = [message("regular.coverage_mesh_no")]
            if uncovered_model_sides:
                side_keys = {"запад": "regular.west", "восток": "builder.east",
                             "юг": "regular.south", "север": "builder.north"}
                sides = [message(side_keys[side]) if side in side_keys else side
                         for side in uncovered_model_sides]
                parts.append(message("regular.coverage_sides", sides=join_messages(sides, ", ")))
            if clipped_model_cells > 0:
                parts.append(message("regular.coverage_clipped_estimate", count=clipped_model_cells))
            model_coverage_text = join_messages(parts, " ")
            model_coverage_style = {"color": "#92400e", "fontSize": "0.9rem"}
        else:
            model_coverage_text = message_text("regular.coverage_mesh_pending")
            model_coverage_style = {"color": "#6b7280", "fontSize": "0.9rem"}

        if station_coverage_state is False:
            readiness_text = message_text("regular.coverage_not_ready")
            readiness_style = {"color": "#b91c1c", "fontSize": "0.9rem"}
        elif station_coverage_state is None or model_coverage_state is None:
            readiness_text = message_text("regular.coverage_unchecked")
            readiness_style = {"color": "#6b7280", "fontSize": "0.9rem"}
        elif model_coverage_state is False:
            readiness_text = message_text("regular.coverage_ready_edges")
            readiness_style = {"color": "#92400e", "fontSize": "0.9rem"}
        else:
            readiness_text = message_text("regular.coverage_ready")
            readiness_style = {"color": "#065f46", "fontSize": "0.9rem"}

        if str(meta.get("coordinate_system", "")).lower() == "geographic":
            relief_epsg = meta.get("model_epsg")
            crs_text = (
                message_text("regular.topo_geographic_epsg", epsg=relief_epsg)
                if relief_epsg is not None
                else message_text("regular.topo_geographic")
            )
        else:
            crs_text = message_text("regular.topo_projected")

        children = [
            html.Div(
                message_text("regular.topo_grid", nx=int(meta.get("nx", 0)), ny=int(meta.get("ny", 0)),
                             rows=int(meta.get("rows_count", 0))),
                style={"fontWeight": 500},
            ),
            html.Div(crs_text, style={"color": "#6b7280", "fontSize": "0.9rem"}),
            html.Div(
                message_text("regular.topo_source_values"),
                style={
                    "color": "#6b7280",
                    "fontSize": "0.9rem",
                    "fontStyle": "italic",
                },
            ),
            *[
                html.Div(
                    message_text("regular.topo_axis", axis=axis.upper(), low=_fmt(meta.get(f"{axis}_min")),
                                 high=_fmt(meta.get(f"{axis}_max")), step=_fmt(meta.get(f"spacing_{axis}"))),
                    style={"color": "#6b7280", "fontSize": "0.9rem"},
                )
                for axis in ("x", "y")
            ],
            html.Div(
                message_text("regular.topo_elevation", low=_fmt(meta.get("z_min")), high=_fmt(meta.get("z_max"))),
                style={"color": "#6b7280", "fontSize": "0.9rem"},
            ),
            html.Div(
                message_text("regular.topo_contents", contents=join_messages(contents, ", ")),
                style={"color": "#6b7280", "fontSize": "0.9rem"},
            ),
            html.Div(station_coverage_text, style=station_coverage_style),
            html.Div(model_coverage_text, style=model_coverage_style),
            html.Div(readiness_text, style=readiness_style),
        ]
        skipped_lines = int(meta.get("skipped_lines_count", 0) or 0)
        if skipped_lines > 0:
            children.insert(
                5,
                html.Div(
                    message_text("regular.topo_skipped_lines", count=skipped_lines),
                    style={"color": "#92400e", "fontSize": "0.9rem"},
                ),
            )

        fill_message = _topography_fill_message(meta)
        if fill_message:
            children.insert(1, html.Div(
                fill_message, style={"color": "#92400e", "fontSize": "0.9rem"},
            ))

        if int(meta.get("nx", 0)) * int(meta.get("ny", 0)) > 16000:
            children.append(
                html.Div(
                    message_text("regular.topo_display_decimated"),
                    style={"color": "#6b7280", "fontSize": "0.9rem"},
                )
            )

        return dmc.Alert(
            html.Div(_bind_status_lines(children, "regular-topography"),
                     style={"display": "grid", "gap": "4px"}),
            color="gray",
            variant="light",
        )

    def _topography_loaded_text(meta, stations_payload, factor=1, *, target="builder-relief-loaded"):
        source = meta["source_name"]
        loaded = (
            message("builder.relief_loaded_decimated", factor=factor, source=source)
            if factor > 1 else message("builder.relief_loaded", source=source)
        )
        fill = _topography_fill_message(meta)
        map_status = message(
            "builder.relief_map_enabled" if stations_from_store_payload(stations_payload)
            else "builder.relief_map_waiting"
        )
        return bound_text(join_messages(filter(None, (loaded, fill, map_status)), " "), target)

    @app.callback(
        Output("regular-use-error-floor", "disabled"),
        Output("regular-use-error-ceil", "disabled"),
        Output("dhexa-use-error-floor", "disabled"),
        Output("dhexa-use-error-ceil", "disabled"),
        Input("model-building-source-kind", "data"),
    )
    def update_dat_error_checkbox_availability(source_kind_data):
        is_modem_dat = _normalize_model_building_source_kind(source_kind_data) == "modem_dat"
        return (is_modem_dat,) * 4

    @app.callback(
        Output("regular-dat-errors-note", "style"),
        Output("dhexa-dat-errors-note", "style"),
        Input("model-building-source-kind", "data"),
    )
    def update_dat_errors_note(source_kind_data):
        is_modem_dat = _normalize_model_building_source_kind(source_kind_data) == "modem_dat"
        return ({"display": "block" if is_modem_dat else "none"},) * 2

    def _read_model_building_source_dataset(
        source_kind,
        edi_contents,
        edi_filenames,
        dat_contents,
        dat_filenames,
    ):
        normalized_kind = _normalize_model_building_source_kind(source_kind)
        if normalized_kind == "modem_dat":
            dataset, imported_count, skipped = read_uploaded_modem_batch(
                uploaded_contents=dat_contents,
                uploaded_filenames=dat_filenames,
            )
            return dataset, imported_count, skipped, normalized_kind, "ModEM .dat"

        dataset, imported_count, skipped = read_uploaded_edi_batch(
            uploaded_contents=edi_contents,
            uploaded_filenames=edi_filenames,
        )
        return dataset, imported_count, skipped, normalized_kind, "EDI"

    def _populate_projected_station_xy(dataset):
        if not dataset.stations:
            return None

        raw_latitudes = np.array([station.lat for station in dataset.stations], dtype=float)
        raw_longitudes = np.array([station.lon for station in dataset.stations], dtype=float)
        coord_mask = valid_station_mask(raw_latitudes, raw_longitudes)
        if not coord_mask.size or not np.any(coord_mask):
            return None

        projection = project_stations_to_model_xy_m(
            stations=dataset.stations,
            model_epsg=None,
        )
        projection_mask = np.asarray(projection.get("valid_mask", np.array([])), dtype=bool)
        projection_east = np.asarray(projection.get("east", np.array([])), dtype=float)
        projection_north = np.asarray(projection.get("north", np.array([])), dtype=float)
        valid_index = 0
        for station_index, station in enumerate(dataset.stations):
            if station_index < projection_mask.size and projection_mask[station_index]:
                if valid_index < projection_east.size and valid_index < projection_north.size:
                    station.x = float(projection_east[valid_index])
                    station.y = float(projection_north[valid_index])
                valid_index += 1
        return projection

    def _build_recommended_reference_model(stations, parameters, origin_east, origin_north):
        core_count_x = (
            int(parameters["core_count_base_x"])
            + int(parameters["margin_n_x"])
            + int(parameters["margin_s_x"])
        )
        core_count_y = (
            int(parameters["core_count_base_y"])
            + int(parameters["margin_e_y"])
            + int(parameters["margin_w_y"])
        )
        return build_modem_ws_model_from_stations(
            stations=stations,
            core_cell_size_x=float(parameters["core_cell_size_x"]),
            core_cell_size_y=float(parameters["core_cell_size_y"]),
            core_count_x=core_count_x,
            core_count_y=core_count_y,
            core_margin_cells=0,
            core_margin_negative_x=int(parameters["margin_n_x"]),
            core_margin_positive_x=int(parameters["margin_s_x"]),
            core_margin_negative_y=int(parameters["margin_w_y"]),
            core_margin_positive_y=int(parameters["margin_e_y"]),
            local_origin_east=float(origin_east),
            local_origin_north=float(origin_north),
            horizontal_pad_count_x=int(parameters["horizontal_pad_count_x"]),
            horizontal_pad_first_x=float(parameters["horizontal_pad_first_x"]),
            horizontal_pad_factor_x=float(parameters["horizontal_pad_factor_x"]),
            horizontal_pad_blocks_x=parameters["horizontal_pad_blocks_x"],
            horizontal_pad_count_y=int(parameters["horizontal_pad_count_y"]),
            horizontal_pad_first_y=float(parameters["horizontal_pad_first_y"]),
            horizontal_pad_factor_y=float(parameters["horizontal_pad_factor_y"]),
            horizontal_pad_blocks_y=parameters["horizontal_pad_blocks_y"],
            vertical_count=int(parameters["vertical_count"]),
            vertical_first=float(parameters["vertical_first"]),
            vertical_factor=float(parameters["vertical_factor"]),
            vertical_blocks=parameters["vertical_blocks"],
            initial_resistivity=float(parameters["initial_resistivity"]),
            allocate_res_model=False,
        )

    @app.callback(
        [
            Output("model-building-graph", "figure"),
            Output("edi-import-status", "children"),
            Output("edi-stations-store", "data"),
            Output("model-building-source-kind", "data"),
            Output("model-building-meta-store", "data"),
            Output("edi-recenter-target", "data"),
            Output("edi-recenter-timer", "disabled"),
            Output("edi-recenter-timer", "n_intervals"),
            Output("ws-cells-between-points", "value"),
            Output("regular-origin-easting", "value"),
            Output("regular-origin-northing", "value"),
            Output("ws-core-cell-size-x", "value"),
            Output("ws-core-count-x", "value"),
            Output("ws-margin-n-x", "value"),
            Output("ws-margin-s-x", "value"),
            Output("ws-pad-count-x", "children"),
            Output("ws-pad-first-x", "value"),
            Output("ws-pad-factor-x", "value"),
            Output("ws-pad-blocks-x-store", "data"),
            Output("ws-core-cell-size-y", "value"),
            Output("ws-core-count-y", "value"),
            Output("ws-margin-e-y", "value"),
            Output("ws-margin-w-y", "value"),
            Output("ws-pad-count-y", "children"),
            Output("ws-pad-first-y", "value"),
            Output("ws-pad-factor-y", "value"),
            Output("ws-pad-blocks-y-store", "data"),
            Output("ws-vertical-count", "children"),
            Output("ws-vertical-first", "value"),
            Output("ws-vertical-factor", "value"),
            Output("ws-vertical-blocks-store", "data"),
            Output("regular-initial-resistivity", "value"),
            Output("regular-period-min", "value"),
            Output("regular-period-max", "value"),
            Output("regular-periods-per-decade", "value"),
            Output("dhexa-vertical-first", "value"),
            Output("dhexa-vertical-factor", "value"),
            Output("dhexa-vertical-blocks-store", "data"),
            Output("dhexa-period-min", "value"),
            Output("dhexa-period-max", "value"),
            Output("dhexa-periods-per-decade", "value"),
            Output("dhexa-initial-resistivity", "value"),
            Output("dhexa-origin-easting", "value"),
            Output("dhexa-origin-northing", "value"),
        ],
        [
            Input("edi-upload", "contents"),
            Input("model-building-dat-upload", "contents"),
        ],
        [
            State("edi-upload", "filename"),
            State("model-building-dat-upload", "filename"),
            State("edi-basemap-style", "value"),
            State("edi-station-label-mode", "value"),
            State("regular-depth-factor", "value"),
            State("dhexa-depth-factor", "value"),
        ],
        prevent_initial_call=True,
    )
    def import_model_building_data_callback(
        edi_uploaded_contents,
        dat_uploaded_contents,
        edi_uploaded_filenames,
        dat_uploaded_filenames,
        basemap_style,
        station_label_mode,
        depth_factor_value,
        dhexa_depth_factor_value,
    ):
        triggered = callback_context.triggered_id
        source_kind = "modem_dat" if triggered == "model-building-dat-upload" else "edi"
        if source_kind == "modem_dat" and not dat_uploaded_contents:
            raise dash.exceptions.PreventUpdate
        if source_kind == "edi" and not edi_uploaded_contents:
            raise dash.exceptions.PreventUpdate

        merged_dataset, imported_count, skipped, source_kind, source_label = _read_model_building_source_dataset(
            source_kind=source_kind,
            edi_contents=edi_uploaded_contents,
            edi_filenames=edi_uploaded_filenames,
            dat_contents=dat_uploaded_contents,
            dat_filenames=dat_uploaded_filenames,
        )

        if not merged_dataset.stations:
            err_text = (
                join_messages(skipped[:4], "; ") if skipped
                else message("builder.import_no_files", source=source_label)
            )
            return (
                create_empty_edi_map_figure(message_text("builder.import_failed_map"), map_style=basemap_style),
                html.Div(
                    bound_text(message("builder.import_failed", error=err_text), "builder-import-error"),
                    style={"color": "#b91c1c", "fontWeight": 500},
                ),
                [],
                {"kind": source_kind},
                {},
                None,
                True,
                0,
                *([no_update] * 36),
            )

        raw_latitudes = np.array([station.lat for station in merged_dataset.stations], dtype=float)
        raw_longitudes = np.array([station.lon for station in merged_dataset.stations], dtype=float)
        coord_mask = valid_station_mask(raw_latitudes, raw_longitudes)
        valid_lats = raw_latitudes[coord_mask]
        valid_lons = raw_longitudes[coord_mask]

        projection = None
        if valid_lats.size:
            projection = _populate_projected_station_xy(merged_dataset)

        merged_dataset.stations.sort(key=lambda station: station.x)
        default_origin_east = None
        default_origin_north = None
        if source_kind == "modem_dat" and not valid_lats.size:
            default_origin_east = 0.0
            default_origin_north = 0.0

        recommended_ws = recommend_ws_parameters(
            merged_dataset.stations,
            default_rho=100.0,
            cells_between_points=5.0,
            local_origin_east=default_origin_east,
            local_origin_north=default_origin_north,
            depth_factor=depth_factor_value,
        )
        recommended_dat = recommend_dat_period_grid(merged_dataset.stations)
        # Source-load defaults, never either branch's current editable origin.
        source_origin_east = recommended_ws["local_origin_east"]
        source_origin_north = recommended_ws["local_origin_north"]
        recommended_dhexa = recommend_ws_parameters(
            merged_dataset.stations,
            default_rho=100.0,
            cells_between_points=DHEXA_BACKGROUND_RESOLUTION_SPACING_DIVISOR,
            local_origin_east=source_origin_east,
            local_origin_north=source_origin_north,
            depth_factor=dhexa_depth_factor_value,
            short_period_pd_q10=recommended_ws.get("short_period_pd_q10"),
        )
        period_values = np.array(
            [
                float(freq_data.period)
                for station in merged_dataset.stations
                for freq_data in station.frequencies
                if freq_data.period is not None
                and np.isfinite(float(freq_data.period))
                and float(freq_data.period) > 0.0
            ],
            dtype=float,
        )
        model_building_meta = {
            "source_revision": str(time.time_ns()),
            "source_content_signature": _observation_source_content_signature(
                source_kind,
                dat_uploaded_contents if source_kind == "modem_dat" else edi_uploaded_contents,
                dat_uploaded_filenames if source_kind == "modem_dat" else edi_uploaded_filenames,
            ),
            "period_min": float(np.nanmin(period_values)) if period_values.size else None,
            "period_max": float(np.nanmax(period_values)) if period_values.size else None,
            "period_count": int(period_values.size),
            "short_period_pd_q10": recommended_ws.get("short_period_pd_q10"),
            "source_kind": source_kind,
            "source_coordinate_frame": {
                "kind": "projected" if projection is not None else "local",
                "epsg": projection.get("model_epsg") if projection is not None else None,
                "method": projection.get("method") if projection is not None else "local",
                "default_origin_east": source_origin_east,
                "default_origin_north": source_origin_north,
            },
            "impedance_units_internal": str(
                merged_dataset.metadata.get("impedance_units_internal", "[mV/km]/[nT]")
            ),
            "wave_sign_impedance": str(merged_dataset.metadata.get("wave_sign_impedance", "+")),
            "wave_sign_tipper": str(merged_dataset.metadata.get("wave_sign_tipper", "+")),
            "wave_sign_magnetic": str(merged_dataset.metadata.get("wave_sign_magnetic", "+")),
            "wave_sign_impedance_source": str(
                merged_dataset.metadata.get("wave_sign_impedance_source", "")
            ),
            "wave_sign_tipper_source": str(
                merged_dataset.metadata.get("wave_sign_tipper_source", "")
            ),
            "wave_sign_magnetic_source": str(
                merged_dataset.metadata.get("wave_sign_magnetic_source", "")
            ),
        }

        preview_model = None
        try:
            preview_model = _build_recommended_reference_model(
                merged_dataset.stations,
                recommended_ws,
                recommended_ws["local_origin_east"],
                recommended_ws["local_origin_north"],
            )
        except (TypeError, ValueError, KeyError, IndexError, RuntimeError):
            logger.exception("Failed to build preview core model for map")
            preview_model = None

        if valid_lats.size:
            fig = create_edi_map_figure(
                merged_dataset,
                core_model=preview_model,
                show_outer_model_outline=False,
                revision_token=str(time.time_ns()),
                map_style=basemap_style,
                station_label_mode=station_label_mode,
            )
        else:
            fig = create_empty_edi_map_figure(
                message_text("builder.map_local_coordinates"),
                map_style=basemap_style,
            )

        stations_payload = stations_to_store_payload(merged_dataset.stations)
        east_values = np.array([station.x for station in merged_dataset.stations], dtype=float)
        north_values = np.array([station.y for station in merged_dataset.stations], dtype=float)
        status_children = [
            dmc.Paper(
                withBorder=True,
                radius="sm",
                p="sm",
                children=[
                    html.Div(bound_text(message("builder.source", source=source_label), "builder-data-source")),
                    html.Div(bound_text(message("builder.station_count", count=len(merged_dataset.stations)),
                                        "builder-data-station-count")),
                    html.Div(bound_text(message("builder.file_count", count=imported_count), "builder-data-file-count")),
                    html.Div(_import_wave_sign_text(model_building_meta)),
                    *[
                        html.Div(bound_text(
                            message("builder.coordinate_range", axis=message(f"builder.{axis}"),
                                    values=f"{float(np.nanmin(values)):.{precision}f} .. {float(np.nanmax(values)):.{precision}f}",
                                    units=message("builder.metres") if precision == 1 else "")
                            if values.size and np.all(np.isfinite(values))
                            else message("builder.coordinate_empty", axis=message(f"builder.{axis}")),
                            f"builder-data-{axis}",
                        ))
                        for axis, values, precision in (
                            ("latitude", valid_lats, 6), ("longitude", valid_lons, 6),
                            ("east", east_values, 1), ("north", north_values, 1),
                        )
                    ],
                    html.Div(bound_text(
                        message("builder.projection_epsg", epsg=projection["model_epsg"])
                        if projection is not None and projection.get("model_epsg") is not None
                        else message("builder.projection_unknown" if projection is not None else "builder.projection_local"),
                        "builder-data-projection",
                    )),
                ],
            )
        ]
        if projection is not None and projection.get("warning"):
            status_children.append(
                html.Div(
                    bound_text(projection.get("warning_source", projection["warning"]), "builder-projection-warning"),
                    style={"color": "#92400e", "marginTop": "8px"},
                )
            )
        if skipped:
            status_children.append(
                html.Div(
                    bound_text(message("builder.import_skipped", files=join_messages(skipped[:6], "; ")),
                               "builder-import-skipped"),
                    style={"color": "#92400e", "marginTop": "8px"},
                )
            )

        recenter_target = None
        if valid_lats.size and valid_lons.size:
            recenter_target = {
                "lat": float(fig.layout.map.center.lat) if fig.layout.map.center is not None else (
                    float(0.5 * (np.nanmin(valid_lats) + np.nanmax(valid_lats)))
                ),
                "lon": float(fig.layout.map.center.lon) if fig.layout.map.center is not None else (
                    float(0.5 * (np.nanmin(valid_lons) + np.nanmax(valid_lons)))
                ),
                "zoom": float(fig.layout.map.zoom) if fig.layout.map.zoom is not None else 8.0,
                "revision": f"edi-recenter-{time.time_ns()}",
            }

        return (
            fig,
            html.Div(status_children),
            stations_payload,
            {"kind": source_kind},
            model_building_meta,
            recenter_target,
            not bool(recenter_target),
            0,
            recommended_ws["cells_between_points"],
            source_origin_east,
            source_origin_north,
            recommended_ws["core_cell_size_x"],
            recommended_ws["core_count_base_x"],
            recommended_ws["margin_n_x"],
            recommended_ws["margin_s_x"],
            recommended_ws["horizontal_pad_count_x"],
            recommended_ws["horizontal_pad_first_x"],
            recommended_ws["horizontal_pad_factor_x"],
            recommended_ws["horizontal_pad_blocks_x"],
            recommended_ws["core_cell_size_y"],
            recommended_ws["core_count_base_y"],
            recommended_ws["margin_e_y"],
            recommended_ws["margin_w_y"],
            recommended_ws["horizontal_pad_count_y"],
            recommended_ws["horizontal_pad_first_y"],
            recommended_ws["horizontal_pad_factor_y"],
            recommended_ws["horizontal_pad_blocks_y"],
            recommended_ws["vertical_count"],
            recommended_ws["vertical_first"],
            recommended_ws["vertical_factor"],
            recommended_ws["vertical_blocks"],
            recommended_ws["initial_resistivity"],
            recommended_dat["period_min"],
            recommended_dat["period_max"],
            recommended_dat["periods_per_decade"],
            recommended_dhexa["vertical_first"],
            recommended_dhexa["vertical_factor"],
            recommended_dhexa["vertical_blocks"],
            recommended_dat["period_min"],
            recommended_dat["period_max"],
            recommended_dat["periods_per_decade"],
            recommended_ws["initial_resistivity"],
            source_origin_east,
            source_origin_north,
        )

    def _branch_recommendations(
        stations_payload,
        model_building_meta,
        period_min,
        period_max,
        initial_resistivity,
        depth_factor,
        origin_east,
        origin_north,
        *,
        cells_between_points,
    ):
        stations = stations_from_store_payload(stations_payload)
        if not stations:
            return None
        try:
            rho_value = float(initial_resistivity)
        except (TypeError, ValueError):
            return None
        if not np.isfinite(rho_value) or rho_value <= 0.0:
            return None

        meta = model_building_meta if isinstance(model_building_meta, dict) else {}
        return recommend_ws_parameters(
            stations,
            default_rho=rho_value,
            cells_between_points=cells_between_points,
            local_origin_east=origin_east,
            local_origin_north=origin_north,
            period_min=period_min,
            period_max=period_max,
            depth_factor=depth_factor,
            short_period_pd_q10=meta.get("short_period_pd_q10"),
        )

    def _register_branch_recommendations(branch):
        def update_recommendations(*args):
            return _branch_recommendations(
                *args,
                cells_between_points=(
                    DHEXA_BACKGROUND_RESOLUTION_SPACING_DIVISOR
                    if branch == "dhexa" else 5.0
                ),
            )

        update_recommendations.__name__ = f"update_{branch}_recommendations"
        app.callback(
            Output(f"{branch}-recommendations-store", "data"),
            [
                Input("edi-stations-store", "data"),
                Input("model-building-meta-store", "data"),
                Input(f"{branch}-period-min", "value"),
                Input(f"{branch}-period-max", "value"),
                Input(f"{branch}-initial-resistivity", "value"),
                Input(f"{branch}-depth-factor", "value"),
                Input(f"{branch}-origin-easting", "value"),
                Input(f"{branch}-origin-northing", "value"),
            ],
        )(update_recommendations)

    _register_branch_recommendations("regular")
    _register_branch_recommendations("dhexa")

    @app.callback(
        [
            Output("source-topography-store", "data"),
            Output("source-topography-meta-store", "data"),
            Output("topography-import-status", "children"),
            Output("show-topography-raster-checkbox", "checked"),
            Output("dhexa-topography-status", "children"),
        ],
        [
            Input("topography-upload", "contents"),
            Input("topography-path-btn", "n_clicks"),
            Input("topography-path", "n_submit"),
        ],
        [
            State("edi-stations-store", "data"),
            State("topography-upload", "filename"),
            State("topography-path", "value"),
            State("topography-big-file-checkbox", "checked"),
        ],
        prevent_initial_call=True,
    )
    def import_topography_xyz_callback(
        topography_uploaded_contents,
        path_btn_clicks,
        path_submit,
        stations_payload,
        topography_uploaded_filename,
        topography_path,
        big_file_mode,
    ):
        _ = path_btn_clicks, path_submit

        def error_result(key, error):
            notes = [
                html.Div(
                    bound_text(message(key, error=error), target),
                    style={"color": "#b91c1c", "fontWeight": 500},
                )
                for target in ("builder-relief-error", "dhexa-relief-error")
            ]
            return None, None, notes[0], no_update, notes[1]

        try:
            if big_file_mode:
                text_content, source_name = _read_topography_disk_path(
                    topography_path
                )
            else:
                if not topography_uploaded_contents:
                    raise dash.exceptions.PreventUpdate
                text_content = _decode_uploaded_text_payload(
                    topography_uploaded_contents
                )
                source_name = str(
                    topography_uploaded_filename or "topography.xyz"
                )
        except dash.exceptions.PreventUpdate:
            raise
        except (TypeError, ValueError, RuntimeError) as error:
            return error_result("builder.relief_import_error", error)

        try:
            topography_payload = read_topography_xyz_content(
                text_content,
                source_name=source_name,
                source_only=True,
            )
            topography_meta = topography_payload["meta"]
            if big_file_mode:
                topography_meta["source_path"] = str(topography_path)
            return (
                topography_payload,
                topography_meta,
                html.Div(
                    _topography_loaded_text(topography_meta, stations_payload),
                    style={"color": "#065f46", "fontWeight": 500},
                ),
                True,
                html.Div(
                    _topography_loaded_text(topography_meta, stations_payload, target="dhexa-relief-loaded"),
                    style={"color": "#065f46", "fontWeight": 500},
                ),
            )
        except (TypeError, ValueError, RuntimeError) as error:
            logger.exception("Failed to import topography XYZ: %s", error)
            return error_result("builder.relief_parse_error", error)

    @app.callback(
        [Output("topography-grid-store", "data"),
         Output("topography-meta-store", "data"),
         Output("topography-import-stats", "children"),
         Output("topography-import-status", "children", allow_duplicate=True)],
        [Input("source-topography-store", "data"),
         Input("regular-topography-decimation", "value"),
         Input("edi-stations-store", "data")],
        prevent_initial_call=True,
    )
    def process_regular_topography(source, decimation, stations_payload):
        """Write Regular-only derived grid, hashes and coverage metadata."""
        topography = _effective_topography(source, decimation)
        if topography is None:
            return None, None, html.Div(), no_update
        meta = _augment_topography_meta_with_station_coverage(
            topography["meta"], stations_payload,
        )
        topography["meta"] = meta
        return topography, meta, _topography_stats_children(meta), html.Div(
            _topography_loaded_text(meta, stations_payload, meta["decimation_factor"]),
            style={"color": "#065f46", "fontWeight": 500},
        )

    @app.callback(
        [
            Output("topography-upload-block", "style"),
            Output("topography-path-block", "style"),
        ],
        Input("topography-big-file-checkbox", "checked"),
    )
    def toggle_topography_source(big_file_mode):
        if big_file_mode:
            return {"display": "none"}, {"display": "block"}
        return {"display": "block"}, {"display": "none"}

    @app.callback(
        [
            Output("topography-meta-store", "data", allow_duplicate=True),
            Output("topography-import-stats", "children", allow_duplicate=True),
        ],
        [
            Input("topography-grid-store", "data"),
            Input("edi-stations-store", "data"),
            Input("ws-preview-model-store", "data"),
        ],
        prevent_initial_call=True,
    )
    def update_topography_coverage_for_current_model(
        topography_payload,
        stations_payload,
        preview_model_data,
    ):
        if not topography_payload:
            raise dash.exceptions.PreventUpdate

        topography_meta = _augment_topography_meta_with_station_coverage(
            topography_payload.get("meta", {}),
            stations_payload,
        )
        topography_meta = _augment_topography_meta_with_model_coverage(
            topography_meta,
            preview_model_data,
        )
        return topography_meta, _topography_stats_children(topography_meta)

    def update_model_origin_geo_info(stations_payload, origin_easting, origin_northing):
        stations = stations_from_store_payload(stations_payload)
        if not stations:
            return "-", "-"

        raw_latitudes = np.array([station.lat for station in stations], dtype=float)
        raw_longitudes = np.array([station.lon for station in stations], dtype=float)
        if not np.any(valid_station_mask(raw_latitudes, raw_longitudes)):
            return "-", "-"

        try:
            projection = project_stations_to_model_xy_m(
                stations=stations,
                model_epsg=None,
                local_origin_east=float(origin_easting) if origin_easting is not None else None,
                local_origin_north=float(origin_northing) if origin_northing is not None else None,
            )
            lat = float(projection.get("center_lat", np.nan))
            lon = float(projection.get("center_lon", np.nan))
            lat_text = f"{lat:.6f}" if np.isfinite(lat) else "-"
            lon_text = f"{lon:.6f}" if np.isfinite(lon) else "-"
            return lat_text, lon_text
        except (TypeError, ValueError, RuntimeError):
            logger.exception("Не удалось пересчитать географический центр сетки")
            return "-", "-"

    for branch in ("regular", "dhexa"):
        app.callback(
            [Output(f"{branch}-origin-lat-info", "children"),
             Output(f"{branch}-origin-lon-info", "children")],
            [Input("edi-stations-store", "data"),
             Input(f"{branch}-origin-easting", "value"),
             Input(f"{branch}-origin-northing", "value")],
        )(update_model_origin_geo_info)
    
    
    @app.callback(
        [
            Output("ws-core-cell-size-x", "value", allow_duplicate=True),
            Output("ws-core-count-x", "value", allow_duplicate=True),
            Output("ws-pad-first-x", "value", allow_duplicate=True),
            Output("ws-core-cell-size-y", "value", allow_duplicate=True),
            Output("ws-core-count-y", "value", allow_duplicate=True),
            Output("ws-pad-first-y", "value", allow_duplicate=True),
        ],
        Input("ws-cells-between-points", "value"),
        [
            State("edi-stations-store", "data"),
            State("regular-origin-easting", "value"),
            State("regular-origin-northing", "value"),
        ],
        prevent_initial_call=True,
    )
    def recalc_core_grid_from_cells_between_points(
        cells_between_points,
        stations_payload,
        origin_easting,
        origin_northing,
    ):
        stations = stations_from_store_payload(stations_payload)
        if not stations:
            raise dash.exceptions.PreventUpdate
        if cells_between_points is None:
            raise dash.exceptions.PreventUpdate
        try:
            cells_between_value = float(cells_between_points)
        except (TypeError, ValueError):
            raise dash.exceptions.PreventUpdate
        if not np.isfinite(cells_between_value) or cells_between_value <= 0.0:
            raise dash.exceptions.PreventUpdate

        def _optional_finite_float(value):
            if value is None:
                return None
            try:
                parsed = float(value)
            except (TypeError, ValueError):
                return None
            if not np.isfinite(parsed):
                return None
            return parsed
    
        recommended = recommend_ws_parameters(
            stations=stations,
            default_rho=100.0,
            cells_between_points=cells_between_value,
            local_origin_east=_optional_finite_float(origin_easting),
            local_origin_north=_optional_finite_float(origin_northing),
        )
    
        core_cell_x = float(recommended["core_cell_size_x"])
        core_cell_y = float(recommended["core_cell_size_y"])
        return (
            core_cell_x,
            int(recommended["core_count_base_x"]),
            core_cell_x,
            core_cell_y,
            int(recommended["core_count_base_y"]),
            core_cell_y,
        )


    @app.callback(
        [
            Output("ws-pad-blocks-x-store", "data", allow_duplicate=True),
            Output("ws-pad-blocks-y-store", "data", allow_duplicate=True),
            Output("ws-vertical-first", "value", allow_duplicate=True),
            Output("ws-vertical-blocks-store", "data", allow_duplicate=True),
        ],
        [
            Input("ws-cells-between-points", "value"),
            Input("regular-recommendations-store", "data"),
        ],
        [
            State("edi-stations-store", "data"),
            State("ws-pad-blocks-x-store", "data"),
            State("ws-pad-blocks-y-store", "data"),
            State("ws-vertical-first", "value"),
            State("ws-vertical-blocks-store", "data"),
        ],
        prevent_initial_call=True,
    )
    def recalc_rho_dependent_recommendations(
        cells_between_points,
        physical_recommendations,
        stations_payload,
        pad_blocks_x_store,
        pad_blocks_y_store,
        current_vertical_first,
        vertical_blocks_store,
    ):
        stations = stations_from_store_payload(stations_payload)
        if not stations:
            raise dash.exceptions.PreventUpdate
        if not physical_recommendations or cells_between_points is None:
            raise dash.exceptions.PreventUpdate
        try:
            cells_between = float(cells_between_points)
        except (TypeError, ValueError):
            raise dash.exceptions.PreventUpdate
        if not np.isfinite(cells_between) or cells_between <= 0.0:
            raise dash.exceptions.PreventUpdate

        recommended = recommend_ws_parameters(
            stations=stations,
            default_rho=physical_recommendations["initial_resistivity"],
            cells_between_points=cells_between,
            local_origin_east=physical_recommendations.get("local_origin_east"),
            local_origin_north=physical_recommendations.get("local_origin_north"),
            physical_recommendations=physical_recommendations,
        )

        current_x_blocks = coerce_padding_blocks(
            raw_blocks=pad_blocks_x_store,
            default_count=int(recommended["horizontal_pad_count_x"]),
            default_factor=float(recommended["horizontal_pad_factor_x"]),
            min_total_count=0,
        )
        current_y_blocks = coerce_padding_blocks(
            raw_blocks=pad_blocks_y_store,
            default_count=int(recommended["horizontal_pad_count_y"]),
            default_factor=float(recommended["horizontal_pad_factor_y"]),
            min_total_count=0,
        )
        current_z_blocks = coerce_padding_blocks(
            raw_blocks=vertical_blocks_store,
            default_count=int(recommended["vertical_count"]),
            default_factor=float(recommended["vertical_factor"]),
            min_total_count=1,
        )

        next_x_blocks = redistribute_padding_blocks(
            raw_blocks=pad_blocks_x_store,
            target_total_count=int(recommended["horizontal_pad_count_x"]),
            default_count=int(recommended["horizontal_pad_count_x"]),
            default_factor=float(recommended["horizontal_pad_factor_x"]),
            min_total_count=0,
        )
        next_y_blocks = redistribute_padding_blocks(
            raw_blocks=pad_blocks_y_store,
            target_total_count=int(recommended["horizontal_pad_count_y"]),
            default_count=int(recommended["horizontal_pad_count_y"]),
            default_factor=float(recommended["horizontal_pad_factor_y"]),
            min_total_count=0,
        )
        next_z_blocks = redistribute_padding_blocks(
            raw_blocks=vertical_blocks_store,
            target_total_count=int(recommended["vertical_count"]),
            default_count=int(recommended["vertical_count"]),
            default_factor=float(recommended["vertical_factor"]),
            min_total_count=1,
        )

        next_vertical_first = float(recommended["vertical_first"])
        current_vertical_first_value = (
            float(current_vertical_first) if current_vertical_first is not None else np.nan
        )

        if (
            _same_padding_blocks(current_x_blocks, next_x_blocks)
            and _same_padding_blocks(current_y_blocks, next_y_blocks)
            and _same_padding_blocks(current_z_blocks, next_z_blocks)
            and np.isfinite(current_vertical_first_value)
            and np.isclose(current_vertical_first_value, next_vertical_first, rtol=0.0, atol=1e-9)
        ):
            raise dash.exceptions.PreventUpdate

        return next_x_blocks, next_y_blocks, next_vertical_first, next_z_blocks


    def _same_padding_blocks(left: list[dict[str, float]], right: list[dict[str, float]]) -> bool:
        if len(left) != len(right):
            return False
        for l_item, r_item in zip(left, right):
            if int(l_item.get("count", 0)) != int(r_item.get("count", 0)):
                return False
            if not np.isclose(
                float(l_item.get("factor", 0.0)),
                float(r_item.get("factor", 0.0)),
                rtol=0.0,
                atol=1e-9,
            ):
                return False
        return True
    
    
    @app.callback(
        Output("ws-pad-blocks-x-store", "data", allow_duplicate=True),
        [
            Input("ws-pad-blocks-x-add", "n_clicks"),
            Input("ws-pad-blocks-x-remove", "n_clicks"),
            Input({"type": "ws-pad-block-count", "axis": "x", "index": ALL}, "value"),
            Input({"type": "ws-pad-block-factor", "axis": "x", "index": ALL}, "value"),
        ],
        [
            State("ws-pad-blocks-x-store", "data"),
            State("ws-pad-factor-x", "value"),
        ],
        prevent_initial_call=True,
    )
    def update_padding_blocks_x_store(
        add_clicks,
        remove_clicks,
        block_counts,
        block_factors,
        current_store,
        default_factor,
    ):
        _ = add_clicks, remove_clicks
        base_factor = float(default_factor) if default_factor is not None else 1.35
        if not np.isfinite(base_factor) or base_factor <= 0.0:
            base_factor = 1.35
        current = coerce_padding_blocks(current_store, 6, base_factor, min_total_count=0)
        triggered = callback_context.triggered_id
    
        if triggered == "ws-pad-blocks-x-add" or triggered == "ws-pad-blocks-x-remove":
            target_blocks = len(current) + (1 if triggered == "ws-pad-blocks-x-add" else -1)
            if target_blocks < 1:
                raise dash.exceptions.PreventUpdate
            total_count = int(sum(int(block["count"]) for block in current))
            counts = split_counts_even(total_count, target_blocks)
            updated: list[dict[str, float]] = []
            for idx in range(target_blocks):
                _ = idx
                updated.append({"count": float(counts[idx]), "factor": float(base_factor)})
            updated = coerce_padding_blocks(updated, 6, base_factor, min_total_count=0)
            if _same_padding_blocks(updated, current):
                raise dash.exceptions.PreventUpdate
            return updated
    
        if isinstance(block_counts, list) and isinstance(block_factors, list):
            item_count = max(len(block_counts), len(block_factors), 1)
            edited: list[dict[str, float]] = []
            for idx in range(item_count):
                raw_count = block_counts[idx] if idx < len(block_counts) else 0
                raw_factor = block_factors[idx] if idx < len(block_factors) else base_factor
                if raw_count is None or raw_factor is None:
                    raise dash.exceptions.PreventUpdate
                try:
                    count_val = int(raw_count)
                except (TypeError, ValueError):
                    raise dash.exceptions.PreventUpdate
                if count_val < 0:
                    raise dash.exceptions.PreventUpdate
                try:
                    factor_val = float(raw_factor)
                except (TypeError, ValueError):
                    raise dash.exceptions.PreventUpdate
                if not np.isfinite(factor_val) or factor_val <= 0.0:
                    raise dash.exceptions.PreventUpdate
                edited.append({"count": float(count_val), "factor": float(factor_val)})
            edited = coerce_padding_blocks(edited, 6, base_factor, min_total_count=0)
            if _same_padding_blocks(edited, current):
                raise dash.exceptions.PreventUpdate
            return edited
    
        raise dash.exceptions.PreventUpdate
    
    
    @app.callback(
        Output("ws-pad-blocks-y-store", "data", allow_duplicate=True),
        [
            Input("ws-pad-blocks-y-add", "n_clicks"),
            Input("ws-pad-blocks-y-remove", "n_clicks"),
            Input({"type": "ws-pad-block-count", "axis": "y", "index": ALL}, "value"),
            Input({"type": "ws-pad-block-factor", "axis": "y", "index": ALL}, "value"),
        ],
        [
            State("ws-pad-blocks-y-store", "data"),
            State("ws-pad-factor-y", "value"),
        ],
        prevent_initial_call=True,
    )
    def update_padding_blocks_y_store(
        add_clicks,
        remove_clicks,
        block_counts,
        block_factors,
        current_store,
        default_factor,
    ):
        _ = add_clicks, remove_clicks
        base_factor = float(default_factor) if default_factor is not None else 1.35
        if not np.isfinite(base_factor) or base_factor <= 0.0:
            base_factor = 1.35
        current = coerce_padding_blocks(current_store, 6, base_factor, min_total_count=0)
        triggered = callback_context.triggered_id
    
        if triggered == "ws-pad-blocks-y-add" or triggered == "ws-pad-blocks-y-remove":
            target_blocks = len(current) + (1 if triggered == "ws-pad-blocks-y-add" else -1)
            if target_blocks < 1:
                raise dash.exceptions.PreventUpdate
            total_count = int(sum(int(block["count"]) for block in current))
            counts = split_counts_even(total_count, target_blocks)
            updated: list[dict[str, float]] = []
            for idx in range(target_blocks):
                _ = idx
                updated.append({"count": float(counts[idx]), "factor": float(base_factor)})
            updated = coerce_padding_blocks(updated, 6, base_factor, min_total_count=0)
            if _same_padding_blocks(updated, current):
                raise dash.exceptions.PreventUpdate
            return updated
    
        if isinstance(block_counts, list) and isinstance(block_factors, list):
            item_count = max(len(block_counts), len(block_factors), 1)
            edited: list[dict[str, float]] = []
            for idx in range(item_count):
                raw_count = block_counts[idx] if idx < len(block_counts) else 0
                raw_factor = block_factors[idx] if idx < len(block_factors) else base_factor
                if raw_count is None or raw_factor is None:
                    raise dash.exceptions.PreventUpdate
                try:
                    count_val = int(raw_count)
                except (TypeError, ValueError):
                    raise dash.exceptions.PreventUpdate
                if count_val < 0:
                    raise dash.exceptions.PreventUpdate
                try:
                    factor_val = float(raw_factor)
                except (TypeError, ValueError):
                    raise dash.exceptions.PreventUpdate
                if not np.isfinite(factor_val) or factor_val <= 0.0:
                    raise dash.exceptions.PreventUpdate
                edited.append({"count": float(count_val), "factor": float(factor_val)})
            edited = coerce_padding_blocks(edited, 6, base_factor, min_total_count=0)
            if _same_padding_blocks(edited, current):
                raise dash.exceptions.PreventUpdate
            return edited
    
        raise dash.exceptions.PreventUpdate
    
    
    @app.callback(
        Output("ws-vertical-blocks-store", "data", allow_duplicate=True),
        [
            Input("ws-vertical-blocks-add", "n_clicks"),
            Input("ws-vertical-blocks-remove", "n_clicks"),
            Input({"type": "ws-pad-block-count", "axis": "z", "index": ALL}, "value"),
            Input({"type": "ws-pad-block-factor", "axis": "z", "index": ALL}, "value"),
        ],
        [
            State("ws-vertical-blocks-store", "data"),
            State("ws-vertical-factor", "value"),
        ],
        prevent_initial_call=True,
    )
    def update_vertical_blocks_store(
        add_clicks,
        remove_clicks,
        block_counts,
        block_factors,
        current_store,
        default_factor,
        id_prefix="ws",
    ):
        _ = add_clicks, remove_clicks
        base_factor = float(default_factor) if default_factor is not None else 1.2
        if not np.isfinite(base_factor) or base_factor <= 0.0:
            base_factor = 1.2
        current = coerce_padding_blocks(current_store, 45, base_factor, min_total_count=1)
        triggered = callback_context.triggered_id
    
        if id_prefix != "ws":
            triggered_ids = list(callback_context.triggered_prop_ids.values())
            for button in (f"{id_prefix}-vertical-blocks-add", f"{id_prefix}-vertical-blocks-remove"):
                if button in triggered_ids:
                    triggered = button
                    break

        if triggered in (f"{id_prefix}-vertical-blocks-add", f"{id_prefix}-vertical-blocks-remove"):
            target_blocks = len(current) + (1 if triggered == f"{id_prefix}-vertical-blocks-add" else -1)
            if target_blocks < 1:
                raise dash.exceptions.PreventUpdate
            total_count = int(sum(int(block["count"]) for block in current))
            total_count = max(1, total_count)
            counts = split_counts_even(total_count, target_blocks)
            updated: list[dict[str, float]] = []
            for idx in range(target_blocks):
                _ = idx
                updated.append({"count": float(counts[idx]), "factor": float(base_factor)})
            updated = coerce_padding_blocks(updated, 45, base_factor, min_total_count=1)
            if _same_padding_blocks(updated, current):
                raise dash.exceptions.PreventUpdate
            return updated
    
        if isinstance(block_counts, list) and isinstance(block_factors, list):
            item_count = max(len(block_counts), len(block_factors), 1)
            edited: list[dict[str, float]] = []
            for idx in range(item_count):
                raw_count = block_counts[idx] if idx < len(block_counts) else 0
                raw_factor = block_factors[idx] if idx < len(block_factors) else base_factor
                if raw_count is None or raw_factor is None:
                    raise dash.exceptions.PreventUpdate
                try:
                    count_val = int(raw_count)
                except (TypeError, ValueError):
                    raise dash.exceptions.PreventUpdate
                if count_val < 0:
                    raise dash.exceptions.PreventUpdate
                try:
                    factor_val = float(raw_factor)
                except (TypeError, ValueError):
                    raise dash.exceptions.PreventUpdate
                if not np.isfinite(factor_val) or factor_val <= 0.0:
                    raise dash.exceptions.PreventUpdate
                edited.append({"count": float(count_val), "factor": float(factor_val)})
            edited = coerce_padding_blocks(edited, 45, base_factor, min_total_count=1)
            if _same_padding_blocks(edited, current):
                raise dash.exceptions.PreventUpdate
            return edited
    
        raise dash.exceptions.PreventUpdate
    
    
    @app.callback(
        [
            Output("ws-pad-blocks-x-container", "children"),
            Output("ws-pad-blocks-x-remove", "disabled"),
            Output("ws-pad-count-x", "children", allow_duplicate=True),
        ],
        Input("ws-pad-blocks-x-store", "data"),
        prevent_initial_call=True,
    )
    def render_padding_blocks_x(store_data):
        blocks = coerce_padding_blocks(store_data, 6, 1.35, min_total_count=0)
        return (
            make_padding_block_editor_rows("x", blocks),
            len(blocks) <= 1,
            int(sum(int(block["count"]) for block in blocks)),
        )
    
    
    @app.callback(
        [
            Output("ws-pad-blocks-y-container", "children"),
            Output("ws-pad-blocks-y-remove", "disabled"),
            Output("ws-pad-count-y", "children", allow_duplicate=True),
        ],
        Input("ws-pad-blocks-y-store", "data"),
        prevent_initial_call=True,
    )
    def render_padding_blocks_y(store_data):
        blocks = coerce_padding_blocks(store_data, 6, 1.35, min_total_count=0)
        return (
            make_padding_block_editor_rows("y", blocks),
            len(blocks) <= 1,
            int(sum(int(block["count"]) for block in blocks)),
        )
    
    
    @app.callback(
        [
            Output("ws-vertical-blocks-container", "children"),
            Output("ws-vertical-blocks-remove", "disabled"),
            Output("ws-vertical-count", "children", allow_duplicate=True),
        ],
        Input("ws-vertical-blocks-store", "data"),
        prevent_initial_call=True,
    )
    def render_vertical_blocks(store_data):
        blocks = coerce_padding_blocks(store_data, 45, 1.2, min_total_count=1)
        return (
            make_padding_block_editor_rows("z", blocks),
            len(blocks) <= 1,
            int(sum(int(block["count"]) for block in blocks)),
        )
    
    
    @app.callback(
        Output("ws-air-editor-block", "style"),
        Input("regular-use-topography-checkbox", "checked"),
    )
    def toggle_air_editor(use_topography):
        return {"marginTop": "12px"} if use_topography else {"display": "none"}

    @app.callback(
        Output("ws-air-mode", "value"),
        Input("regular-use-topography-checkbox", "checked"),
        State("ws-air-blocks-store", "data"),
    )
    def sync_air_mode_from_store(_use_topography, store_data):
        return "blocks" if store_data else "fixed"

    @app.callback(
        [
            Output("ws-air-auto-note", "style"),
            Output("ws-air-blocks-buttons", "style"),
        ],
        Input("ws-air-mode", "value"),
    )
    def toggle_air_mode_ui(mode):
        if mode == "blocks":
            return {"display": "none"}, {"display": "block"}
        return (
            {
                "color": "#6b7280",
                "fontSize": "0.85rem",
                "margin": "8px 0",
            },
            {"display": "none"},
        )

    @app.callback(
        Output("ws-air-blocks-store", "data", allow_duplicate=True),
        Input("ws-air-mode", "value"),
        [
            State("ws-air-blocks-store", "data"),
            State("ws-preview-model-store", "data"),
            State("ws-air-first-cell", "value"),
        ],
        prevent_initial_call=True,
    )
    def set_air_mode(mode, current_store, preview_model_data, first_cell):
        if mode == "fixed":
            if current_store:
                return None
            raise dash.exceptions.PreventUpdate
        if current_store:
            raise dash.exceptions.PreventUpdate
        model = deserialize_preview_model(preview_model_data)
        extremes = (
            model.get("relief_extremes_m")
            if isinstance(model, dict)
            else None
        )
        if not extremes:
            return [{"count": 10.0, "factor": 1.0}]
        return default_air_blocks(extremes, first_cell)

    @app.callback(
        [
            Output("ws-air-blocks-container", "children"),
            Output("ws-air-blocks-remove", "disabled"),
        ],
        [
            Input("ws-air-blocks-store", "data"),
            Input("ws-air-first-cell", "value"),
        ],
    )
    def render_air_blocks(store_data, first_cell):
        if not store_data:
            return [], True
        blocks = coerce_padding_blocks(
            store_data,
            10,
            1.0,
            min_total_count=0,
        )
        return make_air_block_editor_rows(store_data, first_cell), len(blocks) <= 1

    @app.callback(
        Output("ws-air-blocks-store", "data", allow_duplicate=True),
        [
            Input("ws-air-blocks-add", "n_clicks"),
            Input("ws-air-blocks-remove", "n_clicks"),
            Input(
                {
                    "type": "ws-pad-block-count",
                    "axis": "air",
                    "index": ALL,
                },
                "value",
            ),
            Input(
                {
                    "type": "ws-pad-block-factor",
                    "axis": "air",
                    "index": ALL,
                },
                "value",
            ),
        ],
        State("ws-air-blocks-store", "data"),
        prevent_initial_call=True,
    )
    def update_air_blocks_store(
        add_clicks,
        remove_clicks,
        counts,
        factors,
        current_store,
    ):
        _ = add_clicks, remove_clicks
        triggered = callback_context.triggered_id
        current = (
            coerce_padding_blocks(current_store, 0, 1.0, 0)
            if current_store
            else []
        )
        if triggered == "ws-air-blocks-add":
            return current + [{"count": 10.0, "factor": 1.0}]
        if triggered == "ws-air-blocks-remove":
            if len(current) <= 1:
                raise dash.exceptions.PreventUpdate
            return current[:-1]

        if isinstance(counts, list) and counts:
            edited = []
            for index, raw_count in enumerate(counts):
                raw_factor = factors[index] if index < len(factors) else 1.0
                if raw_count is None or raw_factor is None:
                    raise dash.exceptions.PreventUpdate
                try:
                    count_value = int(raw_count)
                    factor_value = float(raw_factor)
                except (TypeError, ValueError):
                    raise dash.exceptions.PreventUpdate
                if (
                    count_value < 0
                    or not np.isfinite(factor_value)
                    or factor_value <= 0.0
                ):
                    raise dash.exceptions.PreventUpdate
                edited.append(
                    {
                        "count": float(count_value),
                        "factor": float(factor_value),
                    }
                )
            edited = coerce_padding_blocks(edited, 0, 1.0, 0)
            if _same_padding_blocks(edited, current):
                raise dash.exceptions.PreventUpdate
            return edited
        raise dash.exceptions.PreventUpdate

    def _register_period_total(branch):
        @app.callback(
            Output(f"{branch}-period-total", "children"),
            [
                Input(f"{branch}-period-min", "value"),
                Input(f"{branch}-period-max", "value"),
                Input(f"{branch}-periods-per-decade", "value"),
            ],
        )
        def update_dat_total_periods_label(period_min, period_max, periods_per_decade):
            try:
                p_min = float(period_min) if period_min is not None else 0.01
                p_max = float(period_max) if period_max is not None else 1000.0
                ppd = float(periods_per_decade) if periods_per_decade is not None else 5.0
                grid = make_log_period_grid(
                    period_min=p_min,
                    period_max=p_max,
                    periods_per_decade=ppd,
                )
                return str(int(grid.size))
            except (TypeError, ValueError):
                return bound_text(message("builder.period_error"), f"{branch}-period-total-error")

    for branch in ("regular", "dhexa"):
        _register_period_total(branch)


    @app.callback(
        [
            Output("ws-core-width-x-info", "children"),
            Output("ws-core-total-count-x-info", "children"),
            Output("ws-pad-width-x-info", "children"),
            Output("ws-core-width-y-info", "children"),
            Output("ws-core-total-count-y-info", "children"),
            Output("ws-pad-width-y-info", "children"),
            Output("ws-depth-z-info", "children"),
            Output("ws-total-cells-info", "children"),
            Output("femtic-total-cells-info", "children"),
            Output("ws-topography-alignment-info", "children"),
            Output("ws-air-info", "children"),
        ],
        Input("ws-preview-model-store", "data"),
    )
    def update_ws_grid_info(preview_model_data):
        model = deserialize_preview_model(preview_model_data)
        if model is None:
            empty_cells_info = html.Div([html.Strong("ModEM"), html.Div("-")])
            empty_femtic_info = html.Div(
                [html.Strong(bound_text(message("regular.current_femtic_mesh"), "regular-femtic-mesh-title")),
                 html.Div("-")]
            )
            return (
                "-", "-", "-", "-", "-", "-", "-",
                empty_cells_info, empty_femtic_info, "", [],
            )
    
        dx = np.asarray(model.get("dx", np.array([])), dtype=float)
        dy = np.asarray(model.get("dy", np.array([])), dtype=float)
        dz = np.asarray(model.get("dz", np.array([])), dtype=float)
        core_nx = int(model.get("core_nx", 0))
        core_ny = int(model.get("core_ny", 0))
    
        def _fmt(value: float) -> str:
            if not np.isfinite(value):
                return "-"
            return f"{value:.1f}"
    
        nx = int(dx.size)
        ny = int(dy.size)
        nz = int(dz.size)
    
        if nx > 0 and core_nx > 0 and core_nx <= nx:
            pad_x = max(0, (nx - core_nx) // 2)
            core_wx = float(np.sum(dx[pad_x : pad_x + core_nx]))
        else:
            core_wx = np.nan
        pad_wx = float(np.sum(dx)) - core_wx if np.isfinite(core_wx) else np.nan
    
        if ny > 0 and core_ny > 0 and core_ny <= ny:
            pad_y = max(0, (ny - core_ny) // 2)
            core_wy = float(np.sum(dy[pad_y : pad_y + core_ny]))
        else:
            core_wy = np.nan
        pad_wy = float(np.sum(dy)) - core_wy if np.isfinite(core_wy) else np.nan
    
        topography_layers = max(0, min(int(model.get("topography_air_layers", 0) or 0), nz))
        depth_dz = dz[topography_layers:] if topography_layers > 0 else dz
        depth = float(np.sum(depth_dz)) if depth_dz.size > 0 else np.nan
        total_cells = int(nx * ny * nz) if nx > 0 and ny > 0 and nz > 0 else 0
        base_nz = max(0, nz - topography_layers)
        base_cells = int(nx * ny * base_nz) if nx > 0 and ny > 0 and base_nz > 0 else 0
        topography_cells = (
            int(nx * ny * topography_layers)
            if nx > 0 and ny > 0 and topography_layers > 0
            else 0
        )

        def _fmt_int(value: int) -> str:
            return f"{int(value):,}".replace(",", " ")

        depth_info = _fmt(depth)

        total_cells_info = html.Div(
            _bind_status_lines([
                html.Strong("ModEM"),
                html.Div(
                    message_text("regular.base_mesh_cells", nx=nx, ny=ny, nz=base_nz, cells=_fmt_int(base_cells))
                ),
                html.Div(
                    message_text("regular.relief_cells", layers=topography_layers, cells=_fmt_int(topography_cells))
                ),
                html.Div(
                    message_text("regular.mesh_cells_total", nx=nx, ny=ny, nz=nz, cells=_fmt_int(total_cells))
                ),
            ], "regular-modem-counts"),
            style={"lineHeight": "1.35"},
        )

        femtic_cells_info = "-"
        femtic_counts = _regular_femtic_cell_counts(model)
        if femtic_counts is not None:
            femtic_cells_info = html.Div(
                _bind_status_lines([
                    html.Strong(bound_text(message("regular.current_femtic_mesh"), "regular-femtic-mesh-title")),
                    html.Div(
                        message_text("regular.base_mesh_cells", nx=nx, ny=ny, nz=base_nz, cells=_fmt_int(base_cells))
                    ),
                    html.Div(
                        message_text("regular.air_cells", layers=femtic_counts["air_nz"],
                                     cells=_fmt_int(femtic_counts["air_cells"]))
                    ),
                    html.Div(
                        message_text("regular.mesh_cells_total", nx=nx, ny=ny,
                                     nz=femtic_counts["earth_nz"] + femtic_counts["air_nz"],
                                     cells=_fmt_int(femtic_counts["total_cells"]))
                    ),
                ], "regular-femtic-counts"),
                style={"lineHeight": "1.35"},
            )
    
        alignment = topography_alignment_warning_text(model)
        return (
            _fmt(core_wx),
            str(core_nx),
            _fmt(pad_wx),
            _fmt(core_wy),
            str(core_ny),
            _fmt(pad_wy),
            depth_info,
            total_cells_info,
            femtic_cells_info,
            bound_text(alignment, "regular-preview-alignment") if alignment else "",
            _topography_air_info_children(model),
        )
    
    
    @app.callback(
        [
            Output("model-building-graph", "figure", allow_duplicate=True),
            Output("edi-recenter-target", "data", allow_duplicate=True),
            Output("edi-recenter-timer", "disabled", allow_duplicate=True),
        ],
        Input("edi-recenter-timer", "n_intervals"),
        State("edi-recenter-target", "data"),
        State("model-building-graph", "figure"),
        prevent_initial_call=True,
    )
    def apply_deferred_map_recenter(_n_intervals, recenter_target, current_figure):
        if not recenter_target or not current_figure:
            raise dash.exceptions.PreventUpdate
    
        lat = float(recenter_target.get("lat", 0.0))
        lon = float(recenter_target.get("lon", 0.0))
        zoom = float(recenter_target.get("zoom", 8.0))
        revision = str(recenter_target.get("revision", f"edi-recenter-{time.time_ns()}"))
    
        fig = go.Figure(current_figure)
        fig.update_layout(
            map={
                "center": {"lat": lat, "lon": lon},
                "zoom": zoom,
                "uirevision": revision,
            },
            uirevision=revision,
        )
    
        return fig, None, True
    
    
    @app.callback(
        Output("ws-preview-model-store", "data"),
        [
            Input("edi-stations-store", "data"),
            Input("regular-origin-easting", "value"),
            Input("regular-origin-northing", "value"),
            Input("ws-core-cell-size-x", "value"),
            Input("ws-core-count-x", "value"),
            Input("ws-margin-n-x", "value"),
            Input("ws-margin-s-x", "value"),
            Input("ws-pad-first-x", "value"),
            Input("ws-pad-blocks-x-store", "data"),
            Input("ws-core-cell-size-y", "value"),
            Input("ws-core-count-y", "value"),
            Input("ws-margin-e-y", "value"),
            Input("ws-margin-w-y", "value"),
            Input("ws-pad-first-y", "value"),
            Input("ws-pad-blocks-y-store", "data"),
            Input("ws-vertical-first", "value"),
            Input("ws-vertical-blocks-store", "data"),
            Input("regular-initial-resistivity", "value"),
            Input("regular-use-topography-checkbox", "checked"),
            Input("topography-grid-store", "data"),
            Input("ws-air-blocks-store", "data"),
            Input("ws-air-first-cell", "value"),
            Input("topography-sampling-mode", "value"),
            Input("topography-land-taper-north-cells", "value"),
            Input("topography-land-taper-south-cells", "value"),
            Input("topography-land-taper-east-cells", "value"),
            Input("topography-land-taper-west-cells", "value"),
            Input("topography-ocean-mode", "value"),
            Input("topography-ocean-resistivity", "value"),
            Input("topography-ocean-fix-threshold", "value"),
            Input("topography-air-resistivity", "value"),
        ],
        [
            State("ws-cells-between-points", "value"),
        ],
        prevent_initial_call=True,
    )
    def build_preview_model_store(
        stations_payload,
        local_origin_east,
        local_origin_north,
        core_cell_size_x,
        core_count_x,
        margin_n_x,
        margin_s_x,
        pad_first_x,
        pad_blocks_x_store,
        core_cell_size_y,
        core_count_y,
        margin_e_y,
        margin_w_y,
        pad_first_y,
        pad_blocks_y_store,
        vertical_first,
        vertical_blocks_store,
        initial_resistivity,
        use_topography,
        topography_grid_data,
        air_blocks_store,
        air_first_cell,
        topography_sampling_mode,
        topography_land_taper_north_cells,
        topography_land_taper_south_cells,
        topography_land_taper_east_cells,
        topography_land_taper_west_cells,
        topography_ocean_mode,
        topography_ocean_resistivity,
        topography_ocean_fix_threshold,
        topography_air_resistivity,
        cells_between_points,
    ):
        stations = stations_from_store_payload(stations_payload)
        if not stations:
            logger.warning(
                "build_preview_model_store: список станций пуст; "
                "карта и срезы не обновлены"
            )
            return None
        try:
            model = build_preview_model_from_controls(
                stations=stations,
                cells_between_points=cells_between_points,
                local_origin_east=local_origin_east,
                local_origin_north=local_origin_north,
                core_cell_size_x=core_cell_size_x,
                core_count_x_base=core_count_x,
                margin_n_x=margin_n_x,
                margin_s_x=margin_s_x,
                horizontal_pad_first_x=pad_first_x,
                horizontal_pad_blocks_x=pad_blocks_x_store,
                core_cell_size_y=core_cell_size_y,
                core_count_y_base=core_count_y,
                margin_e_y=margin_e_y,
                margin_w_y=margin_w_y,
                horizontal_pad_first_y=pad_first_y,
                horizontal_pad_blocks_y=pad_blocks_y_store,
                vertical_first=vertical_first,
                vertical_blocks=vertical_blocks_store,
                initial_resistivity=initial_resistivity,
                topography=topography_grid_data if bool(use_topography) else None,
                air_blocks=air_blocks_store if bool(use_topography) else None,
                air_first_cell=air_first_cell,
                topography_sampling_mode=topography_sampling_mode,
                topography_land_taper_cells={
                    "north": topography_land_taper_north_cells,
                    "south": topography_land_taper_south_cells,
                    "east": topography_land_taper_east_cells,
                    "west": topography_land_taper_west_cells,
                },
                ocean_mode=topography_ocean_mode,
                ocean_fix_threshold=topography_ocean_fix_threshold,
                ocean_resistivity=topography_ocean_resistivity,
                air_resistivity=topography_air_resistivity,
            )
            return serialize_preview_model(model)
        except (TypeError, ValueError, KeyError):
            logger.exception(
                "build_preview_model_store: не удалось пересобрать превью-модель"
            )
            raise dash.exceptions.PreventUpdate


    @app.callback(
        [
            Output("dhexa-vertical-first", "value", allow_duplicate=True),
            Output("dhexa-vertical-blocks-store", "data", allow_duplicate=True),
        ],
        Input("dhexa-recommendations-store", "data"),
        [
            State("dhexa-vertical-first", "value"),
            State("dhexa-vertical-blocks-store", "data"),
        ],
        prevent_initial_call=True,
    )
    def recalc_dhexa_vertical_recommendations(parameters, current_first, current_blocks):
        if not parameters:
            raise dash.exceptions.PreventUpdate
        blocks = redistribute_padding_blocks(
            raw_blocks=current_blocks,
            target_total_count=int(parameters["vertical_count"]),
            default_count=int(parameters["vertical_count"]),
            default_factor=float(parameters["vertical_factor"]),
            min_total_count=1,
        )
        first = float(parameters["vertical_first"])
        if current_first is not None and np.isclose(
            float(current_first), first, rtol=0.0, atol=1e-9
        ) and _same_padding_blocks(blocks, current_blocks or []):
            raise dash.exceptions.PreventUpdate
        return first, blocks

    @app.callback(
        Output("dhexa-vertical-blocks-store", "data", allow_duplicate=True),
        [
            Input("dhexa-vertical-blocks-add", "n_clicks"),
            Input("dhexa-vertical-blocks-remove", "n_clicks"),
            Input({"type": "dhexa-pad-block-count", "axis": "z", "index": ALL}, "value"),
            Input({"type": "dhexa-pad-block-factor", "axis": "z", "index": ALL}, "value"),
        ],
        [
            State("dhexa-vertical-blocks-store", "data"),
            State("dhexa-vertical-factor", "value"),
        ],
        prevent_initial_call=True,
    )
    def update_dhexa_vertical_blocks_store(
        add_clicks, remove_clicks, block_counts, block_factors, current_store, default_factor
    ):
        return update_vertical_blocks_store(
            add_clicks, remove_clicks, block_counts, block_factors,
            current_store, default_factor, id_prefix="dhexa",
        )

    @app.callback(
        [
            Output("dhexa-vertical-blocks-container", "children"),
            Output("dhexa-vertical-blocks-remove", "disabled"),
            Output("dhexa-vertical-count", "children"),
        ],
        Input("dhexa-vertical-blocks-store", "data"),
    )
    def render_dhexa_vertical_blocks(store_data):
        blocks = coerce_padding_blocks(store_data, 45, 1.2, min_total_count=1)
        return (
            make_padding_block_editor_rows("z", blocks, id_prefix="dhexa"),
            len(blocks) <= 1,
            sum(int(block["count"]) for block in blocks),
        )

    @app.callback(
        Output("dhexa-depth-z-info", "children"),
        Input("dhexa-plan-store", "data"),
    )
    def update_dhexa_vertical_depth(plan):
        if not plan:
            return "-"
        depth = float(sum(plan["initial_model"]["dz"]))
        return f"{depth:.1f}" if np.isfinite(depth) else "-"

    @app.callback(
        Output("dhexa-plan-store", "data"),
        Output("dhexa-plan-validation", "children"),
        [
            Input("dhexa-recommendations-store", "data"),
            Input("edi-stations-store", "data"),
            Input("dhexa-vertical-first", "value"),
            Input("dhexa-vertical-blocks-store", "data"),
        ],
    )
    def update_dhexa_plan(parameters, stations_payload, vertical_first, vertical_blocks):
        stations = stations_from_store_payload(stations_payload)
        if not parameters or not stations:
            return None, bound_text(message("dhexa.import"), "dhexa-plan-input")
        try:
            if vertical_first is None:
                raise ValueError(message_text("dhexa.invalid_first"))
            first = float(vertical_first)
            if not np.isfinite(first) or first <= 0.0:
                raise ValueError(message_text("dhexa.invalid_first"))
            blocks = coerce_padding_blocks(vertical_blocks, 45, 1.2, min_total_count=1)
            parameters = dict(parameters)
            parameters.update(
                vertical_first=first,
                vertical_blocks=blocks,
                vertical_count=sum(int(block["count"]) for block in blocks),
                vertical_factor=float(blocks[0]["factor"]),
            )
            model = _build_recommended_reference_model(
                stations,
                parameters,
                parameters["local_origin_east"],
                parameters["local_origin_north"],
            )
            plan = plan_dhexa_mesh(_dhexa_reference_model(model))
        except (TypeError, ValueError, KeyError) as error:
            logger.warning("Не удалось рассчитать D-Hexa: %s", error)
            return None, dmc.Alert(
                bound_text(message("dhexa.plan_failed", error=error), "dhexa-plan-input"),
                color="red", variant="light",
            )
        spacing_km = _median_station_spacing_km(stations)
        plan["metrics"].update(
            {
                "station_spacing_km": spacing_km,
                "period_min_s": float(parameters["period_min"]),
                "period_max_s": float(parameters["period_max"]),
                "rho_ref_ohm_m": float(parameters["rho_ref"]),
                "depth_factor": float(parameters["depth_factor"]),
                "station_count": len(stations),
                "target_depth_km": float(parameters["target_depth_m"]) / 1000.0,
                "target_padding_each_side_km": (
                    float(parameters["target_padding_each_side_m"]) / 1000.0
                ),
                "first_vertical_cell_km": float(plan["initial_model"]["dz"][0]) / 1000.0,
                "domain_east_km": float(sum(plan["initial_model"]["dx"])) / 1000.0,
                "domain_north_km": float(sum(plan["initial_model"]["dy"])) / 1000.0,
            }
        )
        return plan, None

    @app.callback(
        [
            Output("dhexa-manual-cuboids-table", "data"),
            Output("dhexa-center-x", "value"),
            Output("dhexa-center-y", "value"),
            Output("dhexa-center-z", "value"),
            Output("dhexa-rotation", "value"),
        ],
        [
            Input("dhexa-mode", "value"),
            Input("dhexa-copy-auto", "n_clicks"),
            Input("dhexa-add-level", "n_clicks"),
        ],
        [
            State("dhexa-plan-store", "data"),
            State("dhexa-manual-cuboids-table", "data"),
            State("dhexa-center-x", "value"),
            State("dhexa-center-y", "value"),
            State("dhexa-center-z", "value"),
            State("dhexa-rotation", "value"),
        ],
        prevent_initial_call=True,
    )
    def update_manual_dhexa_editor(
        mode,
        _copy_clicks,
        _add_clicks,
        automatic_plan,
        current_rows,
        center_x,
        center_y,
        center_z,
        rotation,
    ):
        if mode != "manual" or not automatic_plan:
            return (no_update,) * 5
        triggered = callback_context.triggered_id
        if triggered == "dhexa-add-level" and current_rows:
            last = current_rows[-1]
            added = {
                name: 2.0 * float(last[name])
                for name in ("a_km", "b_km", "c_km", "lh_km")
            }
            return [*current_rows, added], center_x, center_y, center_z, rotation
        if current_rows and triggered != "dhexa-copy-auto":
            return (no_update,) * 5
        cuboids = automatic_plan["cuboids"]
        rows = [
            {name: item[name] for name in ("a_km", "b_km", "c_km", "lh_km")}
            for item in cuboids["items"]
        ]
        return (
            rows,
            cuboids["center_x_km"],
            cuboids["center_y_km"],
            cuboids["center_z_km"],
            cuboids["rotation_deg"],
        )

    @app.callback(
        [
            Output("dhexa-active-plan-store", "data"),
            Output("dhexa-plan-summary", "children"),
            Output("dhexa-manual-editor", "style"),
        ],
        [
            Input("dhexa-mode", "value"),
            Input("dhexa-plan-store", "data"),
            Input("dhexa-manual-cuboids-table", "data"),
            Input("dhexa-center-x", "value"),
            Input("dhexa-center-y", "value"),
            Input("dhexa-center-z", "value"),
            Input("dhexa-rotation", "value"),
        ],
    )
    def update_active_dhexa_plan(
        mode, automatic_plan, rows, center_x, center_y, center_z, rotation
    ):
        editor_style = {} if mode == "manual" else {"display": "none"}
        if not automatic_plan:
            return None, None, editor_style
        if mode != "manual":
            plan = {**automatic_plan, "mode": "automatic"}
            return plan, _dhexa_plan_summary(plan), editor_style
        try:
            plan = evaluate_dhexa_plan(
                automatic_plan,
                _manual_cuboids_from_controls(
                    rows, center_x, center_y, center_z, rotation
                ),
            )
        except (TypeError, ValueError, KeyError) as error:
            return None, dmc.Alert(
                bound_text(message("dhexa.invalid_cuboids", error=error), "dhexa-cuboids-error"),
                color="red", variant="light",
            ), editor_style
        return plan, _dhexa_plan_summary(plan), editor_style

    @app.callback(
        [
            Output("obs-site-auto-template-store", "data"),
            Output("obs-site-count", "children"),
            Output("obs-site-template-validation", "children"),
        ],
        [
            Input("dhexa-active-plan-store", "data"),
            Input("edi-stations-store", "data"),
        ],
    )
    def update_obs_site_automatic_template(plan, stations_payload):
        stations = stations_from_store_payload(stations_payload)
        if not plan or not stations:
            return None, "0", None
        spacing_km = _median_station_spacing_km(stations)
        try:
            template = plan_obs_site_template(plan, spacing_km)
        except (TypeError, ValueError, KeyError) as error:
            return no_update, no_update, dmc.Alert(
                bound_text(message("dhexa.obs_automatic_error", error=error), "dhexa-obs-automatic-error"),
                color="red", variant="light",
            )
        return template, str(len(stations)), None

    @app.callback(
        Output("obs-site-custom-table", "data"),
        [
            Input("obs-site-mode", "value"),
            Input("obs-site-copy-auto", "n_clicks"),
            Input("obs-site-add-level", "n_clicks"),
        ],
        [
            State("obs-site-auto-template-store", "data"),
            State("obs-site-custom-table", "data"),
        ],
        prevent_initial_call=True,
    )
    def update_obs_site_custom_editor(
        mode, _copy_clicks, _add_clicks, automatic_template, current_rows
    ):
        if mode != "custom" or not automatic_template:
            return no_update
        triggered = callback_context.triggered_id
        if triggered == "obs-site-add-level" and current_rows:
            last = current_rows[-1]
            return [
                *current_rows,
                {
                    "length_km": 2.0 * float(last["length_km"]),
                    "lh_km": 2.0 * float(last["lh_km"]),
                    "oblateness": float(last["oblateness"]),
                },
            ]
        if current_rows and triggered != "obs-site-copy-auto":
            return no_update
        return [
            {
                name: item[name]
                for name in ("length_km", "lh_km", "oblateness")
            }
            for item in automatic_template["items"]
        ]

    @app.callback(
        [
            Output("obs-site-active-template-store", "data"),
            Output("obs-site-summary", "children"),
            Output("obs-site-custom-editor", "style"),
        ],
        [
            Input("obs-site-enabled", "checked"),
            Input("obs-site-mode", "value"),
            Input("obs-site-auto-template-store", "data"),
            Input("obs-site-custom-table", "data"),
            Input("edi-stations-store", "data"),
            Input("dhexa-active-plan-store", "data"),
        ],
    )
    def update_active_obs_site_template(
        enabled, mode, automatic_template, custom_rows, stations_payload, dhexa_plan
    ):
        custom_style = {} if mode == "custom" and enabled else {"display": "none"}
        if not enabled:
            return None, bound_text(message("dhexa.obs_disabled"), "dhexa-obs-disabled"), custom_style
        if mode == "custom" and not dhexa_plan:
            return None, bound_text(message("dhexa.missing_obs_plan"), "dhexa-obs-needs-plan"), custom_style
        stations = stations_from_store_payload(stations_payload)
        try:
            template = automatic_template
            if mode == "custom":
                initial_edge = max(
                    max(dhexa_plan["initial_model"]["dx"]),
                    max(dhexa_plan["initial_model"]["dy"]),
                ) / 1000.0
                template = {
                    "items": [
                        {
                            **item,
                            "expected_edge_km": attainable_horizontal_edge_km(
                                initial_edge, float(item["lh_km"])
                            ),
                        }
                        for item in custom_rows or []
                    ]
                }
            result = build_femtic_obs_site(stations=stations, template=template)
        except (TypeError, ValueError, KeyError) as error:
            return None, dmc.Alert(
                bound_text(message("dhexa.invalid_obs", error=error), "dhexa-obs-error"),
                color="red", variant="light",
            ), custom_style
        rows = [
            html.Tr(
                [
                    html.Td(index),
                    html.Td(f"{item['length_km']:.4g}"),
                    html.Td(f"{item['lh_km']:.4g}"),
                    html.Td(f"{item['oblateness']:.4g}"),
                    html.Td(f"{item.get('expected_edge_km', item['lh_km']):.4g}"),
                ]
            )
            for index, item in enumerate(template["items"])
        ]
        summary = dmc.Stack(
            gap="xs",
            children=[
                html.Div(
                    bound_text(message("dhexa.obs_custom" if mode == "custom" else "dhexa.obs_automatic",
                                       count=result["site_count"]), "dhexa-obs-count")
                ),
                html.Table(
                    [
                        html.Thead(
                            html.Tr(
                                [
                                    html.Th(bound_text(message(f"dhexa.{key}"), f"dhexa-obs-column-{key}"))
                                    for key in ("level", "length", "lh", "oblateness", "expected")
                                ]
                            )
                        ),
                        html.Tbody(rows),
                    ],
                    style={"width": "100%", "fontSize": "0.85rem"},
                ),
            ],
        )
        return template, summary, custom_style

    @app.callback(
        Output("dhexa-generate-button", "disabled"),
        [
            Input("dhexa-active-plan-store", "data"),
            Input("obs-site-enabled", "checked"),
            Input("obs-site-active-template-store", "data"),
        ],
    )
    def validate_dhexa_generation(plan, obs_enabled, obs_template):
        return not bool(plan) or (bool(obs_enabled) and not bool(obs_template))

    @app.callback(
        Output("dhexa-preview-label", "children"),
        Input("mesh-strategy-tabs", "value"),
    )
    def update_dhexa_preview_label(active_tab):
        return bound_text(
            message("builder.preview_dhexa" if active_tab == "dhexa" else "builder.preview_regular"),
            "dhexa-preview-label",
        )

    @app.callback(
        Output("regular-export-controls", "style"),
        Input("mesh-strategy-tabs", "value"),
    )
    def show_regular_export_controls(active_tab):
        return {"display": "none"} if active_tab == "dhexa" else {}

    @app.callback(
        Output("dhexa-actual-metrics", "children"),
        [
            Input("dhexa-generated-metrics-store", "data"),
            Input("ws-preview-model-store", "data"),
            Input("dhexa-active-plan-store", "data"),
            Input("obs-site-enabled", "checked"),
            Input("obs-site-active-template-store", "data"),
            Input("dhexa-use-topography-checkbox", "checked"),
            Input("source-topography-meta-store", "data"),
            Input("dhexa-topography-max-points", "value"),
            Input("dhexa-topography-search-radius", "value"),
            Input("dhexa-topography-epsilon", "value"),
            Input("dhexa-period-min", "value"),
            Input("dhexa-period-max", "value"),
            Input("dhexa-periods-per-decade", "value"),
            Input("dhexa-impedance-error-value", "value"),
            Input("dhexa-tipper-error-value", "value"),
            Input("dhexa-use-error-floor", "checked"),
            Input("dhexa-use-error-ceil", "checked"),
            Input("dhexa-impedance-mode", "value"),
            Input("dhexa-include-tipper", "checked"),
            Input("model-building-meta-store", "data"),
            Input("dhexa-initial-resistivity", "value"),
            Input("dhexa-origin-easting", "value"),
            Input("dhexa-origin-northing", "value"),
            Input("source-topography-store", "data"),
            Input("dhexa-topography-decimation", "value"),
            Input("model-building-source-kind", "data"),
            Input("edi-upload", "contents"),
            Input("edi-upload", "filename"),
            Input("model-building-dat-upload", "contents"),
            Input("model-building-dat-upload", "filename"),
            Input("dhexa-impedance-error-ceil-value", "value"),
            Input("dhexa-tipper-error-ceil-value", "value"),
            *[Input(control_id, "value") for control_id in component_error_input_ids("dhexa")],
        ],
    )
    def update_dhexa_actual_metrics(
        generated,
        regular_preview_model_data,
        active_plan,
        obs_enabled,
        obs_template,
        topography_enabled,
        topography_meta,
        topography_max_points,
        topography_search_radius,
        topography_epsilon,
        period_min=0.01,
        period_max=1000.0,
        periods_per_decade=5,
        impedance_error=5.0,
        tipper_error=0.02,
        use_floor=True,
        use_ceil=False,
        impedance_mode="full",
        include_tipper=False,
        source_metadata=None,
        initial_resistivity=100.0,
        origin_easting=None,
        origin_northing=None,
        topography_source=None,
        topography_decimation=1,
        source_kind_data=None,
        edi_uploaded_contents=None,
        edi_uploaded_filenames=None,
        dat_uploaded_contents=None,
        dat_uploaded_filenames=None,
        impedance_ceil=100.0,
        tipper_ceil=None,
        *component_error_values,
    ):
        if not generated:
            return bound_text(message("dhexa.no_result"), "dhexa-actual-result")
        current_signatures = None
        try:
            source_kind = _normalize_model_building_source_kind(source_kind_data)
            source_content_signature = _observation_source_content_signature(
                source_kind,
                dat_uploaded_contents if source_kind == "modem_dat" else edi_uploaded_contents,
                dat_uploaded_filenames if source_kind == "modem_dat" else edi_uploaded_filenames,
            )
            source_dataset, *_ = _read_model_building_source_dataset(
                source_kind=source_kind,
                edi_contents=edi_uploaded_contents,
                edi_filenames=edi_uploaded_filenames,
                dat_contents=dat_uploaded_contents,
                dat_filenames=dat_uploaded_filenames,
            )
            preparation = _prepare_femtic_package_inputs(
                source_dataset, source_kind, is_dhexa=True,
                dat_period_min=period_min, dat_period_max=period_max,
                dat_periods_per_decade=periods_per_decade,
                dat_impedance_error_value=percent_to_fraction(impedance_error),
                dat_tipper_error_value=tipper_error,
                dat_impedance_error_ceil_value=percent_to_fraction(impedance_ceil),
                dat_tipper_error_ceil_value=tipper_ceil,
                dat_component_error_overrides=component_error_overrides(component_error_values),
                dat_use_error_floor=use_floor, dat_use_error_ceil=use_ceil,
                dat_impedance_mode=impedance_mode, dat_include_tipper=include_tipper,
                local_origin_east=origin_easting, local_origin_north=origin_northing,
                initial_resistivity=initial_resistivity,
                use_topography=topography_enabled,
                topography_grid_data=topography_source, topography_meta=topography_meta,
                dhexa_topography_max_points=topography_max_points,
                dhexa_topography_search_radius=topography_search_radius,
                dhexa_topography_epsilon=topography_epsilon,
                active_dhexa_plan=active_plan, obs_site_enabled=obs_enabled,
                obs_site_template=obs_template, topography_decimation=topography_decimation,
            )
            current_signatures = _dhexa_export_signatures(
                preparation["input_files"], source_content_signature,
                executable_path=MAKE_DHEXA_MESH_EXE,
            )
        except (TypeError, ValueError, KeyError, IndexError, RuntimeError, OSError):
            pass  # Invalid or incomplete current inputs cannot prove freshness.
        geometry_current, archive_current = _dhexa_freshness(generated, current_signatures)
        lines = [message(
            "dhexa.freshness",
            geometry=message("dhexa.current" if geometry_current else "dhexa.stale"),
            package=message("dhexa.package_current" if archive_current else "dhexa.package_stale"),
        )]
        actual = generated.get("actual_final_elements")
        value = f"{int(actual):,}" if actual is not None else message("dhexa.unknown")
        scope = message(
            "dhexa.global_obs"
            if int(generated.get("obs_site_count", 0) or 0) > 0
            else "dhexa.global_only"
        )
        lines.append(message("dhexa.actual" if geometry_current else "dhexa.previous", value=value, scope=scope))
        if not geometry_current:
            return bound_text(join_messages(lines, separator=" "), "dhexa-actual-result")
        if not archive_current:
            lines.append(message("dhexa.reexport"))
        regular_model = deserialize_preview_model(regular_preview_model_data)
        if actual is None or regular_model is None:
            return bound_text(join_messages(lines, separator=" "), "dhexa-actual-result")
        regular_counts = _regular_femtic_cell_counts(regular_model)
        if regular_counts is not None:
            regular_total = regular_counts["total_cells"]
            reduction = 100.0 * (1.0 - int(actual) / int(regular_total))
            lines.append(message(
                "dhexa.compare_smaller" if reduction >= 0.0 else "dhexa.compare_larger",
                total=regular_total, earth=regular_counts["earth_cells"], air=regular_counts["air_cells"],
                delta=abs(reduction),
            ))
        return bound_text(join_messages(lines, separator=" "), "dhexa-actual-result")
    
    
    @app.callback(
        Output("model-building-graph", "figure", allow_duplicate=True),
        [
            Input("edi-stations-store", "data"),
            Input("ws-preview-model-store", "data"),
            Input("topography-grid-store", "data"),
            Input("topography-meta-store", "data"),
            Input("show-topography-raster-checkbox", "checked"),
            Input("edi-station-label-mode", "value"),
            Input("dhexa-active-plan-store", "data"),
            Input("obs-site-active-template-store", "data"),
            Input("dhexa-show-cuboids", "checked"),
            Input("dhexa-show-obs-site", "checked"),
            Input("mesh-strategy-tabs", "value"),
            Input("source-topography-store", "data"),
            Input("dhexa-topography-decimation", "value"),
        ],
        State("edi-basemap-style", "value"),
        prevent_initial_call=True,
    )
    def update_model_building_map_from_preview(
        stations_payload,
        preview_model_data,
        topography_grid,
        topography_meta,
        show_topography_raster,
        station_label_mode,
        dhexa_plan,
        obs_site_template,
        show_dhexa_cuboids,
        show_obs_site,
        active_mesh_tab,
        topography_source,
        dhexa_topography_decimation,
        basemap_style,
    ):
        triggered = callback_context.triggered_id
        dhexa_inputs = {
            "dhexa-active-plan-store",
            "obs-site-active-template-store",
            "dhexa-show-cuboids",
            "dhexa-show-obs-site",
            "dhexa-topography-decimation",
        }
        if active_mesh_tab == "dhexa" and triggered in {
            "ws-preview-model-store", "topography-grid-store", "topography-meta-store",
        }:
            raise dash.exceptions.PreventUpdate
        if active_mesh_tab != "dhexa" and triggered in dhexa_inputs:
            raise dash.exceptions.PreventUpdate

        stations = stations_from_store_payload(stations_payload)
        if not stations:
            raise dash.exceptions.PreventUpdate
    
        dataset = MTDataset(stations=stations)
        regular_model = deserialize_preview_model(preview_model_data)
        show_plan = active_mesh_tab == "dhexa"
        if show_plan:
            topography_grid = _effective_topography(topography_source, dhexa_topography_decimation)
            topography_meta = topography_grid["meta"] if topography_grid else None
        model = (
            dhexa_plan.get("initial_model")
            if show_plan and isinstance(dhexa_plan, dict)
            else None if show_plan else regular_model
        )
        try:
            figure = create_edi_map_figure(
                dataset,
                core_model=model,
                topography_grid=topography_grid,
                topography_meta=topography_meta,
                show_topography_raster=bool(show_topography_raster),
                revision_token=f"map-preview-{time.time_ns()}",
                map_style=basemap_style,
                station_label_mode=station_label_mode,
                dhexa_plan=dhexa_plan if show_plan else None,
                obs_site_template=obs_site_template if show_plan else None,
                show_dhexa_cuboids=bool(show_plan and show_dhexa_cuboids),
                show_obs_site=bool(show_plan and show_obs_site),
            )
        except Exception:
            logger.exception("update_model_building_map: ошибка построения карты")
            raise
        return figure


    @app.callback(
        Output("model-building-graph", "figure", allow_duplicate=True),
        Input("edi-basemap-style", "value"),
        State("model-building-graph", "figure"),
        prevent_initial_call=True,
    )
    def update_map_style_only(basemap_style, current_figure):
        if not current_figure:
            raise dash.exceptions.PreventUpdate

        style_value = basemap_style
        if isinstance(style_value, dict):
            style_value = style_value.get("value")
        if isinstance(style_value, (list, tuple)):
            style_value = style_value[0] if style_value else None
        if not isinstance(style_value, str) or not style_value:
            raise dash.exceptions.PreventUpdate

        fig = go.Figure(current_figure)
        fig.update_layout(map={"style": style_value})
        return fig


    @app.callback(
        [
            Output("ws-slice-xy-graph", "figure"),
            Output("ws-slice-xz-graph", "figure"),
            Output("ws-slice-yz-graph", "figure"),
            Output("ws-slice-xy-title", "children"),
            Output("ws-slice-xz-title", "children"),
            Output("ws-slice-yz-title", "children"),
        ],
        [
            Input("edi-stations-store", "data"),
            Input("ws-preview-model-store", "data"),
            Input("slice-zoom-core-chip", "checked"),
            Input("edi-station-label-mode", "value"),
            Input("dhexa-active-plan-store", "data"),
            Input("mesh-strategy-tabs", "value"),
        ],
    )
    def update_ws_slice_figures(
        stations_payload,
        preview_model_data,
        zoom_core_checked,
        station_label_mode,
        dhexa_plan,
        active_mesh_tab,
    ):
        axes = ("xy", "xz", "yz")

        def empty_slices(key):
            return (
                *(create_empty_mesh_slice_figure("", message_text(key)) for _axis in axes),
                *(bound_text(message(f"builder.slice_{axis}"), f"ws-slice-{axis}-title") for axis in axes),
            )

        triggered_ids = {
            item["prop_id"].rsplit(".", 1)[0]
            for item in callback_context.triggered
            if item.get("prop_id")
        }
        if active_mesh_tab == "dhexa" and triggered_ids == {"ws-preview-model-store"}:
            raise dash.exceptions.PreventUpdate
        if active_mesh_tab != "dhexa" and triggered_ids == {"dhexa-active-plan-store"}:
            raise dash.exceptions.PreventUpdate

        stations = stations_from_store_payload(stations_payload)
        if not stations:
            return empty_slices("builder.import_edi_hint")

        show_plan = active_mesh_tab == "dhexa"
        model = (
            dhexa_plan.get("initial_model")
            if show_plan and isinstance(dhexa_plan, dict)
            else None if show_plan else deserialize_preview_model(preview_model_data)
        )
        if model is None:
            return empty_slices("builder.slice_waiting")

        try:
            east_edges, north_edges, depth_edges = model_east_north_edges(model)
            if show_plan:
                core_east_min, core_east_max = east_edges[0], east_edges[-1]
                core_north_min, core_north_max = north_edges[0], north_edges[-1]
            else:
                core_east_min, core_east_max, core_north_min, core_north_max = (
                    core_bounds_east_north(model)
                )
        except (TypeError, ValueError, KeyError):
            logger.exception("Ошибка построения срезов сетки")
            return empty_slices("builder.slice_error")

        selected_east = (
            float(0.5 * (east_edges[0] + east_edges[-1])) if east_edges.size else 0.0
        )
        selected_north = (
            float(0.5 * (north_edges[0] + north_edges[-1])) if north_edges.size else 0.0
        )
        selected_depth = float(depth_edges[0]) if depth_edges.size else 0.0

        east_range_full = (float(east_edges[0]), float(east_edges[-1]))
        north_range_full = (float(north_edges[0]), float(north_edges[-1]))
        depth_range_full = (float(depth_edges[0]), float(depth_edges[-1]))
        surface_depth = float(depth_range_full[0])
        bottom_depth = float(depth_range_full[1])
        depth_span = max(1.0, bottom_depth - surface_depth)
        top_buffer_depth = max(5.0, 0.05 * depth_span)
        depth_display_range = (surface_depth - top_buffer_depth, bottom_depth)
        marker_depth_level = surface_depth - 0.5 * top_buffer_depth

        use_full = not bool(zoom_core_checked)
        east_range = (
            east_range_full if use_full else (float(core_east_min), float(core_east_max))
        )
        north_range = (
            north_range_full
            if use_full
            else (float(core_north_min), float(core_north_max))
        )

        proj = project_stations_to_model_xy_m(
            stations=stations,
            model_epsg=model.get("projection_epsg"),
            local_origin_east=model.get("center_east"),
            local_origin_north=model.get("center_north"),
        )
        east_proj_all = np.asarray(proj.get("x", np.array([])), dtype=float)
        north_proj_all = np.asarray(proj.get("y", np.array([])), dtype=float)
        proj_mask = np.isfinite(east_proj_all) & np.isfinite(north_proj_all)

        center_east = model.get("center_east")
        center_north = model.get("center_north")
        try:
            center_east = float(center_east)
        except (TypeError, ValueError):
            center_east = 0.0
        try:
            center_north = float(center_north)
        except (TypeError, ValueError):
            center_north = 0.0

        station_east_all = np.asarray([station.x for station in stations], dtype=float)
        station_north_all = np.asarray([station.y for station in stations], dtype=float)
        east_local_all = station_east_all - center_east
        north_local_all = station_north_all - center_north
        local_mask = np.isfinite(east_local_all) & np.isfinite(north_local_all)

        def _has_en_spread(east_values: np.ndarray, north_values: np.ndarray) -> bool:
            if east_values.size < 2 or north_values.size < 2:
                return False
            return bool(
                float(np.ptp(east_values)) > 0.0 or float(np.ptp(north_values)) > 0.0
            )

        east_proj = east_proj_all[proj_mask]
        north_proj = north_proj_all[proj_mask]
        east_local = east_local_all[local_mask]
        north_local = north_local_all[local_mask]

        use_local_en = _has_en_spread(east_local, north_local) and not _has_en_spread(
            east_proj, north_proj
        )
        valid_station_mask = local_mask if use_local_en else proj_mask
        station_east = (
            east_local_all[valid_station_mask]
            if use_local_en
            else east_proj_all[valid_station_mask]
        )
        station_north = (
            north_local_all[valid_station_mask]
            if use_local_en
            else north_proj_all[valid_station_mask]
        )

        site_names_all = [str(station.name) for station in stations]
        file_names_all = []
        for station in stations:
            source_name = str(getattr(station, "source_name", "") or "")
            file_names_all.append(Path(source_name).stem if source_name else Path(str(station.name)).stem)

        site_names_en = [
            label for label, keep in zip(site_names_all, valid_station_mask) if bool(keep)
        ]
        file_names_en = [
            label for label, keep in zip(file_names_all, valid_station_mask) if bool(keep)
        ]

        station_labels_en = None
        label_mode = str(station_label_mode or "no_labels")
        if label_mode == "from_filenames":
            station_labels_en = list(file_names_en)
        elif label_mode == "from_sitenames":
            station_labels_en = list(site_names_en)

        station_east_abs = np.asarray(station_east, dtype=float) + center_east
        station_north_abs = np.asarray(station_north, dtype=float) + center_north
        station_lat_all = np.asarray(
            [float(getattr(station, "lat", np.nan)) for station in stations],
            dtype=float,
        )
        station_lon_all = np.asarray(
            [float(getattr(station, "lon", np.nan)) for station in stations],
            dtype=float,
        )
        station_lat_en = station_lat_all[valid_station_mask]
        station_lon_en = station_lon_all[valid_station_mask]

        def _apply_annotations_batch(figure: go.Figure, annotations: list[dict]) -> None:
            if not annotations:
                return
            existing_annotations = (
                list(figure.layout.annotations) if figure.layout.annotations else []
            )
            figure.update_layout(annotations=tuple(existing_annotations + annotations))

        scale_to_km = 1.0 / 1000.0
        east_edges_km = east_edges * scale_to_km
        north_edges_km = north_edges * scale_to_km
        depth_edges_km = depth_edges * scale_to_km
        east_range_km = (east_range[0] * scale_to_km, east_range[1] * scale_to_km)
        north_range_km = (north_range[0] * scale_to_km, north_range[1] * scale_to_km)
        depth_display_range_km = (
            depth_display_range[0] * scale_to_km,
            depth_display_range[1] * scale_to_km,
        )
        depth_range_full_km = (
            depth_range_full[0] * scale_to_km,
            depth_range_full[1] * scale_to_km,
        )
        core_east_min_km = core_east_min * scale_to_km
        core_east_max_km = core_east_max * scale_to_km
        core_north_min_km = core_north_min * scale_to_km
        core_north_max_km = core_north_max * scale_to_km
        station_east_km = station_east * scale_to_km
        station_north_km = station_north * scale_to_km
        marker_depth_level_km = marker_depth_level * scale_to_km
        selected_east_km = selected_east * scale_to_km
        selected_north_km = selected_north * scale_to_km
        selected_depth_km = selected_depth * scale_to_km

        east_label = message("builder.east")
        north_label = message("builder.north")
        depth_label = message("builder.depth")
        east_km = message_text("builder.axis_km", axis=east_label)
        north_km = message_text("builder.axis_km", axis=north_label)
        depth_km = message_text("builder.axis_km", axis=depth_label)
        xy_trace_bindings = []
        xz_trace_bindings = []
        yz_trace_bindings = []

        xy_fig = draw_grid_slice(
            x_edges=east_edges_km,
            y_edges=north_edges_km,
            x_range=east_range_km,
            y_range=north_range_km,
            title="",
            x_label=east_km,
            y_label=north_km,
            core_rect=(
                core_east_min_km,
                core_east_max_km,
                core_north_min_km,
                core_north_max_km,
            ),
            markers_xy=(station_east_km, station_north_km),
            reverse_y=False,
            equal_aspect=True,
        )
        xy_fig.update_xaxes(zeroline=False)
        xy_fig.update_yaxes(zeroline=False)
        xy_fig.add_vline(x=0.0, line_width=1, line_dash="4px,3px", line_color="rgba(15,23,42,0.55)")
        xy_fig.add_hline(y=0.0, line_width=1, line_dash="4px,3px", line_color="rgba(15,23,42,0.55)")

        if station_east_km.size:
            xy_trace_bindings.extend((
                {"path": ["data", 1, "hovertemplate"], **message(
                    "builder.slice_xy_hover", east=east_label, north=north_label)},
                {"path": ["data", len(xy_fig.data), "hovertemplate"],
                 **message("builder.slice_station_hover", depth="")},
            ))
            xy_custom = np.column_stack(
                (
                    np.array(site_names_en, dtype=object),
                    np.array(file_names_en, dtype=object),
                    np.asarray(station_east, dtype=float),
                    np.asarray(station_north, dtype=float),
                    station_east_abs,
                    station_north_abs,
                    station_lat_en,
                    station_lon_en,
                    np.asarray(station_north, dtype=float),
                    station_east_abs,
                    station_north_abs,
                    station_lat_en,
                    station_lon_en,
                )
            )
            xy_fig.add_trace(
                go.Scatter(
                    x=station_east_km,
                    y=station_north_km,
                    mode="markers",
                    marker={"size": 14, "color": "rgba(0,0,0,0)", "opacity": 0.0},
                    customdata=xy_custom,
                    showlegend=False,
                )
            )
        if station_labels_en:
            xy_annotations = [
                {
                    "x": float(x_val),
                    "y": float(y_val),
                    "xref": "x",
                    "yref": "y",
                    "text": str(label),
                    "showarrow": False,
                    "xanchor": "center",
                    "yanchor": "bottom",
                    "yshift": 4,
                    "font": {"size": 9, "color": "#111111"},
                    "bgcolor": "rgba(255,255,255,0.5)",
                    "borderpad": 1,
                }
                for x_val, y_val, label in zip(
                    station_east_km,
                    station_north_km,
                    station_labels_en,
                )
                if label
            ]
            _apply_annotations_batch(xy_fig, xy_annotations)

        xz_fig = draw_grid_slice(
            x_edges=east_edges_km,
            y_edges=depth_edges_km,
            x_range=east_range_km,
            y_range=depth_display_range_km,
            title="",
            x_label=east_km,
            y_label=depth_km,
            core_rect=(
                core_east_min_km,
                core_east_max_km,
                depth_range_full_km[0],
                depth_range_full_km[1],
            ),
            markers_xy=None,
            reverse_y=True,
            equal_aspect=False,
        )
        if station_east_km.size:
            xz_trace_bindings.append(
                {"path": ["data", len(xz_fig.data), "hovertemplate"], **message(
                    "builder.slice_station_hover", depth=message("builder.slice_surface_depth"))}
            )
            xz_depth = np.full(
                station_east_km.shape,
                float(marker_depth_level_km),
                dtype=float,
            )
            xz_custom = np.column_stack(
                (
                    np.array(site_names_en, dtype=object),
                    np.array(file_names_en, dtype=object),
                    np.asarray(station_east, dtype=float),
                )
            )
            xz_fig.add_trace(
                go.Scatter(
                    x=station_east_km,
                    y=xz_depth,
                    mode="markers",
                    marker={"size": 6, "color": "#111827", "opacity": 0.9, "symbol": "triangle-down"},
                    customdata=xz_custom,
                    showlegend=False,
                )
            )
            if station_labels_en:
                xz_annotations = [
                    {
                        "x": float(x_val),
                        "y": float(y_val),
                        "xref": "x",
                        "yref": "y",
                        "text": str(label),
                        "showarrow": False,
                        "textangle": -90,
                        "xanchor": "center",
                        "yanchor": "bottom",
                        "xshift": 0,
                        "yshift": 4,
                        "font": {"size": 8, "color": "#111111"},
                        "bgcolor": "rgba(255,255,255,0.5)",
                        "borderpad": 1,
                    }
                    for x_val, y_val, label in zip(
                        station_east_km,
                        xz_depth,
                        station_labels_en,
                    )
                    if label
                ]
                _apply_annotations_batch(xz_fig, xz_annotations)
        yz_fig = draw_grid_slice(
            x_edges=north_edges_km,
            y_edges=depth_edges_km,
            x_range=north_range_km,
            y_range=depth_display_range_km,
            title="",
            x_label=north_km,
            y_label=depth_km,
            core_rect=(
                core_north_min_km,
                core_north_max_km,
                depth_range_full_km[0],
                depth_range_full_km[1],
            ),
            markers_xy=None,
            reverse_y=True,
            equal_aspect=False,
        )
        if station_north_km.size:
            yz_trace_bindings.append(
                {"path": ["data", len(yz_fig.data), "hovertemplate"], **message(
                    "builder.slice_station_hover", depth=message("builder.slice_surface_depth"))}
            )
            yz_depth = np.full(
                station_north_km.shape,
                float(marker_depth_level_km),
                dtype=float,
            )
            yz_custom = np.column_stack(
                (
                    np.array(site_names_en, dtype=object),
                    np.array(file_names_en, dtype=object),
                    np.asarray(station_east, dtype=float),
                    np.asarray(station_north, dtype=float),
                    station_east_abs,
                    station_north_abs,
                    station_lat_en,
                    station_lon_en,
                )
            )
            yz_fig.add_trace(
                go.Scatter(
                    x=station_north_km,
                    y=yz_depth,
                    mode="markers",
                    marker={"size": 6, "color": "#111827", "opacity": 0.9, "symbol": "triangle-down"},
                    customdata=yz_custom,
                    showlegend=False,
                )
            )
            if station_labels_en:
                yz_annotations = [
                    {
                        "x": float(x_val),
                        "y": float(y_val),
                        "xref": "x",
                        "yref": "y",
                        "text": str(label),
                        "showarrow": False,
                        "textangle": -90,
                        "xanchor": "center",
                        "yanchor": "bottom",
                        "xshift": 0,
                        "yshift": 4,
                        "font": {"size": 8, "color": "#111111"},
                        "bgcolor": "rgba(255,255,255,0.5)",
                        "borderpad": 1,
                    }
                    for x_val, y_val, label in zip(
                        station_north_km,
                        yz_depth,
                        station_labels_en,
                    )
                    if label
                ]
                _apply_annotations_batch(yz_fig, yz_annotations)
        if show_plan and isinstance(dhexa_plan, dict):
            colors = ["#dc2626", "#ea580c", "#d97706", "#7c3aed", "#2563eb"]
            cuboids = dhexa_plan["cuboids"]
            for index, item in enumerate(cuboids["items"]):
                east_outline, north_outline = cuboid_plan_view_polygon(cuboids, item)
                color = colors[index % len(colors)]
                trace_index = len(xy_fig.data)
                xy_trace_bindings.extend((
                    {"path": ["data", trace_index, "name"], **message("dhexa.slice_level", level=index)},
                    {"path": ["data", trace_index, "hovertemplate"], **message(
                        "dhexa.slice_hover", level=index, lh=item["lh_km"], c=item["c_km"],
                    )},
                ))
                xy_fig.add_trace(
                    go.Scatter(
                        x=east_outline,
                        y=north_outline,
                        mode="lines",
                        line={"color": color, "width": 3 if index == 0 else 2},
                    )
                )
                depth_min = float(cuboids["center_z_km"]) - 0.5 * float(item["c_km"])
                depth_max = float(cuboids["center_z_km"]) + 0.5 * float(item["c_km"])
                line = {"color": color, "width": 2, "dash": "dash"}
                xz_fig.add_shape(
                    type="rect",
                    x0=float(np.min(east_outline)),
                    x1=float(np.max(east_outline)),
                    y0=depth_min,
                    y1=depth_max,
                    line=line,
                    fillcolor="rgba(0,0,0,0)",
                )
                yz_fig.add_shape(
                    type="rect",
                    x0=float(np.min(north_outline)),
                    x1=float(np.max(north_outline)),
                    y0=depth_min,
                    y1=depth_max,
                    line=line,
                    fillcolor="rgba(0,0,0,0)",
                )
        revision = f"mesh-slices-{time.time_ns()}"
        for figure, x, y, bindings in (
            (xy_fig, east_km, north_km, xy_trace_bindings),
            (xz_fig, east_km, depth_km, xz_trace_bindings),
            (yz_fig, north_km, depth_km, yz_trace_bindings),
        ):
            figure.update_layout(uirevision=revision)
            bind_figure_text(figure, [
                {"path": ["layout", "xaxis", "title", "text"], **x.source},
                {"path": ["layout", "yaxis", "title", "text"], **y.source},
                *bindings,
            ])
            localize_slice_figure(figure, "ru")
        preview = message("builder.preview_name_dhexa") if show_plan else "Regular"
        return (
            xy_fig,
            xz_fig,
            yz_fig,
            *(bound_text(message(f"builder.slice_{axis}_at", preview=preview, value=value),
                         f"ws-slice-{axis}-title")
              for axis, value in zip(axes, (selected_depth_km, selected_north_km, selected_east_km))),
        )


    @app.callback(
        [
            Output("ws-slice-xy-graph", "figure", allow_duplicate=True),
            Output("ws-slice-xz-graph", "figure", allow_duplicate=True),
            Output("ws-slice-yz-graph", "figure", allow_duplicate=True),
        ],
        [
            Input("ws-slice-xy-graph", "relayoutData"),
            Input("ws-slice-xz-graph", "relayoutData"),
            Input("ws-slice-yz-graph", "relayoutData"),
        ],
        [
            State("ws-slice-xy-graph", "figure"),
            State("ws-slice-xz-graph", "figure"),
            State("ws-slice-yz-graph", "figure"),
            State("ws-preview-model-store", "data"),
            State("slice-zoom-core-chip", "checked"),
        ],
        prevent_initial_call=True,
    )
    def override_slice_doubleclick_reset(
        xy_relayout,
        xz_relayout,
        yz_relayout,
        xy_figure,
        xz_figure,
        yz_figure,
        preview_model_data,
        zoom_core_checked,
    ):
        triggered = callback_context.triggered_id
        if triggered not in {
            "ws-slice-xy-graph",
            "ws-slice-xz-graph",
            "ws-slice-yz-graph",
        }:
            raise dash.exceptions.PreventUpdate

        relayout_map = {
            "ws-slice-xy-graph": xy_relayout,
            "ws-slice-xz-graph": xz_relayout,
            "ws-slice-yz-graph": yz_relayout,
        }
        relayout = relayout_map.get(triggered)
        if not isinstance(relayout, dict) or not relayout:
            raise dash.exceptions.PreventUpdate

        # Double-click reset/autoscale typically sends autorange/autosize flags.
        if not any(
            key == "autosize" or str(key).endswith(".autorange")
            for key in relayout.keys()
        ):
            raise dash.exceptions.PreventUpdate

        model = deserialize_preview_model(preview_model_data)
        if model is None:
            raise dash.exceptions.PreventUpdate

        try:
            east_edges, north_edges, depth_edges = model_east_north_edges(model)
            core_east_min, core_east_max, core_north_min, core_north_max = (
                core_bounds_east_north(model)
            )
        except (TypeError, ValueError, KeyError):
            raise dash.exceptions.PreventUpdate

        if east_edges.size == 0 or north_edges.size == 0 or depth_edges.size == 0:
            raise dash.exceptions.PreventUpdate

        scale_to_km = 1.0 / 1000.0
        east_range_full = (
            float(east_edges[0]) * scale_to_km,
            float(east_edges[-1]) * scale_to_km,
        )
        north_range_full = (
            float(north_edges[0]) * scale_to_km,
            float(north_edges[-1]) * scale_to_km,
        )
        east_range_core = (
            float(core_east_min) * scale_to_km,
            float(core_east_max) * scale_to_km,
        )
        north_range_core = (
            float(core_north_min) * scale_to_km,
            float(core_north_max) * scale_to_km,
        )

        surface_depth = float(depth_edges[0])
        bottom_depth = float(depth_edges[-1])
        depth_span = max(1.0, bottom_depth - surface_depth)
        top_buffer_depth = max(5.0, 0.05 * depth_span)
        depth_display_range_km = (
            (surface_depth - top_buffer_depth) * scale_to_km,
            bottom_depth * scale_to_km,
        )
        # Keep depth downward (inverted Y on vertical slices).
        depth_display_reversed = [
            depth_display_range_km[1],
            depth_display_range_km[0],
        ]

        use_full = not bool(zoom_core_checked)
        east_target = east_range_full if use_full else east_range_core
        north_target = north_range_full if use_full else north_range_core
        reset_revision = f"mesh-reset-{time.time_ns()}"

        if triggered == "ws-slice-xy-graph":
            if not xy_figure:
                raise dash.exceptions.PreventUpdate
            fig = go.Figure(xy_figure)
            fig.update_layout(uirevision=reset_revision)
            fig.update_xaxes(range=[east_target[0], east_target[1]], autorange=False)
            fig.update_yaxes(range=[north_target[0], north_target[1]], autorange=False)
            return fig, no_update, no_update

        if triggered == "ws-slice-xz-graph":
            if not xz_figure:
                raise dash.exceptions.PreventUpdate
            fig = go.Figure(xz_figure)
            fig.update_layout(uirevision=reset_revision)
            fig.update_xaxes(range=[east_target[0], east_target[1]], autorange=False)
            fig.update_yaxes(range=depth_display_reversed, autorange=False)
            return no_update, fig, no_update

        if not yz_figure:
            raise dash.exceptions.PreventUpdate
        fig = go.Figure(yz_figure)
        fig.update_layout(uirevision=reset_revision)
        fig.update_xaxes(range=[north_target[0], north_target[1]], autorange=False)
        fig.update_yaxes(range=depth_display_reversed, autorange=False)
        return no_update, no_update, fig


    @app.callback(
        [
            Output("ws-apparent-rho-graph", "figure"),
            Output("regular-initial-resistivity", "value", allow_duplicate=True),
            Output("dhexa-initial-resistivity", "value", allow_duplicate=True),
        ],
        [
            Input("edi-stations-store", "data"),
            Input("ws-rho-mode-select", "value"),
        ],
        prevent_initial_call=True,
    )
    def update_apparent_rho_figure(stations_payload, rho_mode):
        stations = stations_from_store_payload(stations_payload)
        rho_mode_value = str(rho_mode or "both")
        if rho_mode_value not in {"both", "rho_xy", "rho_yx", "rho_eff"}:
            rho_mode_value = "both"

        fig = go.Figure()
        fig.update_layout(
            template="plotly_white",
            margin={"l": 56, "r": 16, "t": 8, "b": 48},
            legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0.0},
            uirevision=f"apparent-rho-{time.time_ns()}",
        )
        fig.update_xaxes(type="log", showgrid=True, gridcolor="rgba(148,163,184,0.22)")
        fig.update_yaxes(type="log", showgrid=True, gridcolor="rgba(148,163,184,0.22)")
        bindings = [
            {"path": ["layout", "xaxis", "title", "text"], "key": "period"},
            {"path": ["layout", "yaxis", "title", "text"], "key": "builder.rho_axis"},
        ]

        def finish():
            bind_figure_text(fig, bindings)
            localize_slice_figure(fig, "ru")
            return fig, default_rho_value, default_rho_value

        def empty_annotation(key):
            bindings.append({"path": ["layout", "annotations", 0, "text"], "key": key})
            fig.add_annotation(
                xref="paper", yref="paper", x=0.5, y=0.5, showarrow=False,
                font={"size": 14, "color": "#64748b"},
            )

        default_rho_value = no_update
        rho_max = 1e20
        period_min = 1e-9
        period_max = 1e9

        if not stations:
            empty_annotation("builder.import_edi_hint")
            return finish()

        def _extract_apparent_series(station_obj, component_key: str):
            periods_vals: list[float] = []
            rho_vals: list[float] = []

            if getattr(station_obj, "frequencies", None):
                for freq in station_obj.frequencies:
                    try:
                        period_val = float(freq.period)
                    except (TypeError, ValueError):
                        continue
                    if not np.isfinite(period_val) or period_val <= 0.0:
                        continue
                    if period_val < period_min or period_val > period_max:
                        continue

                    rho_val = None
                    if component_key == "rho_xy":
                        comp_data = freq.zxy
                        if comp_data is not None:
                            rho_val = apparent_resistivity_from_component(comp_data)
                    elif component_key == "rho_yx":
                        comp_data = freq.zyx
                        if comp_data is not None:
                            rho_val = apparent_resistivity_from_component(comp_data)
                    elif component_key == "rho_eff":
                        rho_val = effective_apparent_resistivity(freq)

                    if rho_val is None:
                        continue
                    if np.isfinite(rho_val) and rho_val > 0.0:
                        periods_vals.append(period_val)
                        rho_vals.append(rho_val)
                return periods_vals, rho_vals

            periods_attr = {
                "rho_xy": "stored_rho_xy_periods",
                "rho_yx": "stored_rho_yx_periods",
                "rho_eff": "stored_rho_eff_periods",
            }[component_key]
            values_attr = {
                "rho_xy": "stored_rho_xy_values",
                "rho_yx": "stored_rho_yx_values",
                "rho_eff": "stored_rho_eff_values",
            }[component_key]
            return list(getattr(station_obj, periods_attr, []) or []), list(getattr(station_obj, values_attr, []) or [])

        # Soft, readable palette.
        cloud_colors = {
            "rho_xy": "rgba(109, 176, 255, 0.25)",
            "rho_yx": "rgba(255, 173, 133, 0.25)",
            "rho_eff": "rgba(182, 156, 255, 0.25)",
        }
        mean_color = "#ff6fae"
        median_color = "#22b8b0"

        selected_components = []
        if rho_mode_value == "both":
            selected_components = ["rho_xy", "rho_yx"]
        elif rho_mode_value in {"rho_xy", "rho_yx", "rho_eff"}:
            selected_components = [rho_mode_value]

        points_by_component = {
            "rho_xy": {"x": [], "y": [], "site": []},
            "rho_yx": {"x": [], "y": [], "site": []},
            "rho_eff": {"x": [], "y": [], "site": []},
        }
        summary_by_period: dict[float, list[float]] = {}
        x_values_plot: list[float] = []
        y_values_plot: list[float] = []

        for station in stations:
            site_name = str(station.name)
            for component_key in selected_components:
                px, py = _extract_apparent_series(station, component_key)
                for p_val, rho_val in zip(px, py):
                    try:
                        p_float = float(p_val)
                        rho_float = float(rho_val)
                    except (TypeError, ValueError):
                        continue
                    if not (np.isfinite(p_float) and np.isfinite(rho_float)):
                        continue
                    if p_float <= 0.0 or rho_float <= 0.0:
                        continue
                    if p_float < period_min or p_float > period_max:
                        continue
                    if rho_float > rho_max:
                        continue

                    points_by_component[component_key]["x"].append(p_float)
                    points_by_component[component_key]["y"].append(rho_float)
                    points_by_component[component_key]["site"].append(site_name)

                    period_key = float(round(p_float, 12))
                    summary_by_period.setdefault(period_key, []).append(rho_float)

        # Clouds as Scattergl for speed.
        legend_names = {
            "rho_xy": "ρ<sub>xy</sub>",
            "rho_yx": "ρ<sub>yx</sub>",
            "rho_eff": "ρ<sub>eff</sub>",
        }
        for component_key in selected_components:
            xs = points_by_component[component_key]["x"]
            ys = points_by_component[component_key]["y"]
            if not xs:
                continue
            bindings.append({"path": ["data", len(fig.data), "hovertemplate"],
                             **message("builder.rho_cloud_hover", component=legend_names[component_key])})
            fig.add_trace(
                go.Scattergl(
                    x=xs,
                    y=ys,
                    mode="markers",
                    name=legend_names[component_key],
                    marker={"color": cloud_colors[component_key], "size": 3, "symbol": "circle"},
                    customdata=points_by_component[component_key]["site"],
                )
            )

        for component_key in selected_components:
            x_values_plot.extend(points_by_component[component_key]["x"])
            y_values_plot.extend(points_by_component[component_key]["y"])

        if summary_by_period:
            periods_sorted = sorted(summary_by_period.keys())
            means_log = []
            medians_log = []
            for p in periods_sorted:
                vals = [float(v) for v in summary_by_period[p] if np.isfinite(v) and float(v) > 0.0 and float(v) <= rho_max]
                if not vals:
                    means_log.append(np.nan)
                    medians_log.append(np.nan)
                    continue
                vals_log = np.log10(np.asarray(vals, dtype=float))
                vals_log = vals_log[np.isfinite(vals_log)]
                if vals_log.size == 0:
                    means_log.append(np.nan)
                    medians_log.append(np.nan)
                    continue
                means_log.append(float(np.mean(vals_log)))
                medians_log.append(float(np.median(vals_log)))

            valid_triplets = [
                (pp, mm_log, md_log)
                for pp, mm_log, md_log in zip(periods_sorted, means_log, medians_log)
                if np.isfinite(mm_log) and np.isfinite(md_log)
            ]
            if not valid_triplets:
                empty_annotation("builder.rho_no_data")
                return finish()

            periods_sorted = [t[0] for t in valid_triplets]
            means_log = [t[1] for t in valid_triplets]
            medians_log = [t[2] for t in valid_triplets]
            means = [float(10.0 ** v) for v in means_log]
            medians = [float(10.0 ** v) for v in medians_log]
            for index, stat in enumerate(("mean", "median"), start=len(fig.data)):
                bindings.extend((
                    {"path": ["data", index, "name"], "key": f"builder.rho_{stat}_by_period"},
                    {"path": ["data", index, "hovertemplate"], **message(
                        "builder.rho_stat_hover", stat=message(f"builder.rho_{stat}"))},
                ))

            fig.add_trace(
                go.Scatter(
                    x=periods_sorted,
                    y=means,
                    mode="lines+markers",
                    line={"color": mean_color, "width": 2.0},
                    marker={"color": mean_color, "size": 3, "symbol": "square"},
                )
            )

            fig.add_trace(
                go.Scatter(
                    x=periods_sorted,
                    y=medians,
                    mode="lines+markers",
                    line={"color": median_color, "width": 2.0},
                    marker={"color": median_color, "size": 3, "symbol": "diamond"},
                )
            )

            mean_of_means_log = float(np.mean(means_log))
            median_of_medians_log = float(np.median(medians_log))
            mean_of_means = float(10.0 ** mean_of_means_log)
            median_of_medians = float(10.0 ** median_of_medians_log)
            mean_of_means_label = f"{int(round(mean_of_means))}"
            median_of_medians_label = f"{int(round(median_of_medians))}"
            default_rho_value = int(round(mean_of_means))

            y_values_plot.extend(means)
            y_values_plot.extend(medians)
            y_values_plot.append(mean_of_means)
            y_values_plot.append(median_of_medians)
            x_values_plot.extend(periods_sorted)

            p_min = float(periods_sorted[0])
            p_max = float(periods_sorted[-1])

            for index, (stat, label) in enumerate((
                ("mean", mean_of_means_label), ("median", median_of_medians_label),
            ), start=len(fig.data)):
                summary = message(f"builder.rho_{stat}_summary")
                bindings.extend((
                    {"path": ["data", index, "name"],
                     **message("builder.rho_summary_legend", stat=summary, value=label)},
                    {"path": ["data", index, "hovertemplate"],
                     **message("builder.rho_summary_hover", stat=summary)},
                ))
            fig.add_trace(
                go.Scatter(
                    x=[p_min, p_max],
                    y=[mean_of_means, mean_of_means],
                    mode="lines",
                    line={"color": mean_color, "width": 2.6, "dash": "5px, 3px"},
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=[p_min, p_max],
                    y=[median_of_medians, median_of_medians],
                    mode="lines",
                    line={"color": median_color, "width": 2.6, "dash": "5px, 3px"},
                )
            )

            fig.add_annotation(
                x=p_max,
                y=mean_of_means,
                xref="x",
                yref="y",
                text=f"μ = {mean_of_means:.3g}",
                showarrow=False,
                xanchor="left",
                yanchor="bottom",
                font={"size": 11, "color": mean_color},
                bgcolor="rgba(255,255,255,0.7)",
            )
            fig.add_annotation(
                x=p_max,
                y=median_of_medians,
                xref="x",
                yref="y",
                text=f"med = {median_of_medians:.3g}",
                showarrow=False,
                xanchor="left",
                yanchor="top",
                font={"size": 11, "color": median_color},
                bgcolor="rgba(255,255,255,0.7)",
            )

        x_arr = np.asarray(
            [v for v in x_values_plot if np.isfinite(v) and float(v) > 0.0 and float(v) >= period_min and float(v) <= period_max],
            dtype=float,
        )
        if x_arr.size:
            x_min = float(np.min(x_arr))
            x_max = float(np.max(x_arr))
            if not np.isfinite(x_min) or not np.isfinite(x_max) or x_min <= 0.0:
                fig.update_xaxes(autorange=True)
            else:
                if x_max <= x_min:
                    x_max = x_min * 1.25
                lx_min = float(np.log10(x_min))
                lx_max = float(np.log10(x_max))
                xpad = max(0.08, 0.05 * (lx_max - lx_min))
                fig.update_xaxes(range=[lx_min - xpad, lx_max + xpad], autorange=False)
        else:
            fig.update_xaxes(range=[float(np.log10(period_min)), float(np.log10(period_max))], autorange=False)

        y_arr = np.asarray(
            [v for v in y_values_plot if np.isfinite(v) and float(v) > 0.0 and float(v) <= rho_max],
            dtype=float,
        )
        if y_arr.size:
            y_min = float(np.min(y_arr))
            y_max = float(np.max(y_arr))
            if not np.isfinite(y_min) or not np.isfinite(y_max) or y_min <= 0.0:
                fig.update_yaxes(autorange=True)
            else:
                if y_max <= y_min:
                    y_max = y_min * 1.25
                log_min = float(np.log10(y_min))
                log_max = float(np.log10(y_max))
                pad = max(0.08, 0.05 * (log_max - log_min))
                fig.update_yaxes(range=[log_min - pad, log_max + pad], autorange=False)
        else:
            fig.update_yaxes(autorange=True)

        if not fig.data:
            empty_annotation("builder.rho_no_data")

        return finish()


    @app.callback(
        [
            Output("ws-download", "data"),
            Output("dat-download", "data"),
            Output("cov-download", "data"),
            Output("ws-generation-status", "children"),
        ],
        Input("ws-generate-button", "n_clicks"),
        [
            State("edi-stations-store", "data"),
            State("ws-cells-between-points", "value"),
            State("regular-origin-easting", "value"),
            State("regular-origin-northing", "value"),
            State("ws-core-cell-size-x", "value"),
            State("ws-core-count-x", "value"),
            State("ws-margin-n-x", "value"),
            State("ws-margin-s-x", "value"),
            State("ws-pad-first-x", "value"),
            State("ws-pad-blocks-x-store", "data"),
            State("ws-core-cell-size-y", "value"),
            State("ws-core-count-y", "value"),
            State("ws-margin-e-y", "value"),
            State("ws-margin-w-y", "value"),
            State("ws-pad-first-y", "value"),
            State("ws-pad-blocks-y-store", "data"),
            State("ws-vertical-first", "value"),
            State("ws-vertical-blocks-store", "data"),
            State("regular-initial-resistivity", "value"),
            State("model-export-basename", "value"),
            State("regular-period-min", "value"),
            State("regular-period-max", "value"),
            State("regular-periods-per-decade", "value"),
            State("regular-impedance-error-value", "value"),
            State("regular-tipper-error-value", "value"),
            State("regular-use-error-floor", "checked"),
            State("regular-use-error-ceil", "checked"),
            State("regular-impedance-mode", "value"),
            State("regular-include-tipper", "checked"),
            State("regular-include-magnetic", "checked"),
            State("cov-create-enabled", "checked"),
            State("cov-smoothing-horizontal", "value"),
            State("cov-smoothing-vertical", "value"),
            State("cov-smoothing-iterations", "value"),
            State("model-building-source-kind", "data"),
            State("edi-upload", "contents"),
            State("edi-upload", "filename"),
            State("model-building-dat-upload", "contents"),
            State("model-building-dat-upload", "filename"),
            State("regular-use-topography-checkbox", "checked"),
            State("topography-grid-store", "data"),
            State("topography-meta-store", "data"),
            State("ws-air-blocks-store", "data"),
            State("ws-air-first-cell", "value"),
            State("topography-sampling-mode", "value"),
            State("topography-land-taper-north-cells", "value"),
            State("topography-land-taper-south-cells", "value"),
            State("topography-land-taper-east-cells", "value"),
            State("topography-land-taper-west-cells", "value"),
            State("topography-ocean-mode", "value"),
            State("topography-ocean-resistivity", "value"),
            State("topography-ocean-fix-threshold", "value"),
            State("topography-ocean-station-position", "value"),
            State("topography-air-resistivity", "value"),
            State("regular-impedance-error-ceil-value", "value"),
            State("regular-tipper-error-ceil-value", "value"),
            *[State(control_id, "value") for control_id in component_error_input_ids("regular")],
        ],
        prevent_initial_call=True,
    )
    def generate_ws_model_callback(
        n_clicks,
        stations_payload,
        _cells_between_points,
        local_origin_east,
        local_origin_north,
        core_cell_size_x,
        core_count_x,
        margin_n_x,
        margin_s_x,
        pad_first_x,
        pad_blocks_x_store,
        core_cell_size_y,
        core_count_y,
        margin_e_y,
        margin_w_y,
        pad_first_y,
        pad_blocks_y_store,
        vertical_first,
        vertical_blocks_store,
        initial_resistivity,
        export_basename,
        dat_period_min,
        dat_period_max,
        dat_periods_per_decade,
        dat_impedance_error_value,
        dat_tipper_error_value,
        dat_use_error_floor,
        dat_use_error_ceil,
        dat_impedance_mode,
        dat_include_tipper,
        dat_include_magnetic,
        cov_create_enabled,
        cov_smoothing_horizontal,
        cov_smoothing_vertical,
        cov_smoothing_iterations,
        source_kind_data,
        edi_uploaded_contents,
        edi_uploaded_filenames,
        dat_uploaded_contents,
        dat_uploaded_filenames,
        use_topography,
        topography_grid_data,
        topography_meta,
        air_blocks_store,
        air_first_cell,
        topography_sampling_mode,
        topography_land_taper_north_cells,
        topography_land_taper_south_cells,
        topography_land_taper_east_cells,
        topography_land_taper_west_cells,
        topography_ocean_mode,
        topography_ocean_resistivity,
        topography_ocean_fix_threshold,
        topography_ocean_station_position,
        topography_air_resistivity,
        dat_impedance_error_ceil_value=100.0,
        dat_tipper_error_ceil_value=None,
        *component_error_values,
    ):
        if not n_clicks:
            raise dash.exceptions.PreventUpdate
    
        stations = stations_from_store_payload(stations_payload)
        if not stations:
            return no_update, no_update, no_update, html.Div(
                bound_text(message("regular.modem_needs_stations"), "regular-modem-error"),
                style={"color": "#92400e", "fontWeight": 500},
            )
    
        if bool(use_topography) and (not topography_grid_data or not topography_meta):
            return (
                no_update,
                no_update,
                no_update,
                html.Div(
                    bound_text(message("regular.modem_needs_relief"), "regular-modem-error"),
                    style={"color": "#b91c1c", "fontWeight": 500},
                ),
            )

        if bool(use_topography) and topography_meta.get("covers_station_extent") is False:
            return (
                no_update,
                no_update,
                no_update,
                html.Div(
                    bound_text(message("regular.modem_uncovered_stations"), "regular-modem-error"),
                    style={"color": "#b91c1c", "fontWeight": 500},
                ),
            )

        def _num(value, default, cast):
            if value is None:
                return cast(default)
            return cast(value)
    
        def _optional_finite_float(value):
            if value is None:
                return None
            try:
                parsed = float(value)
            except (TypeError, ValueError):
                return None
            if not np.isfinite(parsed):
                return None
            return parsed

        def _normalized_export_basename(value):
            raw = str(value or "").strip()
            if not raw:
                return "start_model"
            suffix_lower = raw.lower()
            for ext in (".ws", ".dat", ".cov"):
                if suffix_lower.endswith(ext):
                    raw = raw[: -len(ext)]
                    break
            raw = raw.strip().rstrip(".")
            return raw or "start_model"
    
        try:
            base_core_x = _num(core_count_x, 20, int)
            base_core_y = _num(core_count_y, 20, int)
            margin_n = max(0, _num(margin_n_x, 5, int))
            margin_s = max(0, _num(margin_s_x, 5, int))
            margin_e = max(0, _num(margin_e_y, 5, int))
            margin_w = max(0, _num(margin_w_y, 5, int))
            core_count_total_x = max(1, base_core_x + margin_n + margin_s)
            core_count_total_y = max(1, base_core_y + margin_e + margin_w)
            pad_blocks_x = coerce_padding_blocks(
                raw_blocks=pad_blocks_x_store,
                default_count=6,
                default_factor=1.35,
                min_total_count=0,
            )
            pad_blocks_y = coerce_padding_blocks(
                raw_blocks=pad_blocks_y_store,
                default_count=6,
                default_factor=1.35,
                min_total_count=0,
            )
            vertical_blocks = coerce_padding_blocks(
                raw_blocks=vertical_blocks_store,
                default_count=45,
                default_factor=1.2,
                min_total_count=1,
            )
            pad_count_x_total = int(sum(int(block["count"]) for block in pad_blocks_x))
            pad_count_y_total = int(sum(int(block["count"]) for block in pad_blocks_y))
            vertical_count_total = int(sum(int(block["count"]) for block in vertical_blocks))
            first_factor_x = float(pad_blocks_x[0]["factor"]) if pad_blocks_x else 1.35
            first_factor_y = float(pad_blocks_y[0]["factor"]) if pad_blocks_y else 1.35
            first_factor_z = float(vertical_blocks[0]["factor"]) if vertical_blocks else 1.2
            topography_enabled = bool(use_topography)
    
            model = build_modem_ws_model_from_stations(
                stations=stations,
                core_cell_size_x=_num(core_cell_size_x, 1000.0, float),
                core_count_x=core_count_total_x,
                horizontal_pad_count_x=pad_count_x_total,
                horizontal_pad_first_x=_num(pad_first_x, 1000.0, float),
                horizontal_pad_factor_x=first_factor_x,
                core_cell_size_y=_num(core_cell_size_y, 1000.0, float),
                core_count_y=core_count_total_y,
                horizontal_pad_count_y=pad_count_y_total,
                horizontal_pad_first_y=_num(pad_first_y, 1000.0, float),
                horizontal_pad_factor_y=first_factor_y,
                vertical_count=vertical_count_total,
                vertical_first=_num(vertical_first, 50.0, float),
                vertical_factor=first_factor_z,
                horizontal_pad_blocks_x=pad_blocks_x,
                horizontal_pad_blocks_y=pad_blocks_y,
                vertical_blocks=vertical_blocks,
                initial_resistivity=_num(initial_resistivity, 100.0, float),
                core_margin_cells=0,
                core_margin_negative_x=margin_n,
                core_margin_positive_x=margin_s,
                core_margin_negative_y=margin_w,
                core_margin_positive_y=margin_e,
                local_origin_east=_optional_finite_float(local_origin_east),
                local_origin_north=_optional_finite_float(local_origin_north),
                topography=topography_grid_data if topography_enabled else None,
                air_resistivity=_num(topography_air_resistivity, 1e12, float),
                ocean_resistivity=_num(topography_ocean_resistivity, 0.3, float),
                air_blocks=air_blocks_store if topography_enabled else None,
                air_first_cell=_optional_finite_float(air_first_cell),
                topography_sampling_mode=topography_sampling_mode,
                topography_land_taper_cells={
                    "north": max(0, _num(topography_land_taper_north_cells, 0, int)),
                    "south": max(0, _num(topography_land_taper_south_cells, 0, int)),
                    "east": max(0, _num(topography_land_taper_east_cells, 0, int)),
                    "west": max(0, _num(topography_land_taper_west_cells, 0, int)),
                },
                ocean_mode=topography_ocean_mode,
                ocean_fix_threshold=_num(topography_ocean_fix_threshold, 1.0, float),
            )
            ws_text = modem_ws_model_to_string(
                dx=model["dx"],
                dy=model["dy"],
                dz=model["dz"],
                res_model=model["res_model"],
                origin=model["origin"],
                rotation=model["rotation"],
                metadata=model,
            )
            cov_text = None
            if bool(cov_create_enabled) and not topography_enabled:
                cov_text = modem_covariance_to_string(
                    nx=int(model["dx"].size),
                    ny=int(model["dy"].size),
                    nz=int(model["dz"].size),
                    smoothing_horizontal=_num(cov_smoothing_horizontal, 0.3, float),
                    smoothing_vertical=_num(cov_smoothing_vertical, 0.3, float),
                    smoothing_iterations=_num(cov_smoothing_iterations, 2, int),
                )
            elif bool(cov_create_enabled) and topography_enabled:
                mask_model = model.get("covariance_mask")
                if mask_model is None:
                    res_arr = np.asarray(model["res_model"], dtype=float)
                    mask_model = np.ones_like(res_arr, dtype=int)
                    mask_model[res_arr >= 1e8] = 0
                cov_text = modem_covariance_to_string(
                    nx=int(model["dx"].size),
                    ny=int(model["dy"].size),
                    nz=int(model["dz"].size),
                    smoothing_horizontal=_num(cov_smoothing_horizontal, 0.3, float),
                    smoothing_vertical=_num(cov_smoothing_vertical, 0.3, float),
                    smoothing_iterations=_num(cov_smoothing_iterations, 2, int),
                    mask_model=mask_model,
                )

            dat_result = None
            dat_warning = ""
            export_warning = ""
            active_source_kind = _normalize_model_building_source_kind(source_kind_data)
            source_wave_sign_default = _default_wave_sign_for_source(active_source_kind)
            dat_wave_sign_impedance = source_wave_sign_default
            dat_wave_sign_tipper = source_wave_sign_default
            dat_wave_sign_magnetic = source_wave_sign_default
            try:
                source_dataset, _, parse_skipped, _, source_label = _read_model_building_source_dataset(
                    source_kind=active_source_kind,
                    edi_contents=edi_uploaded_contents,
                    edi_filenames=edi_uploaded_filenames,
                    dat_contents=dat_uploaded_contents,
                    dat_filenames=dat_uploaded_filenames,
                )
                if not source_dataset.stations:
                    details = (join_messages(parse_skipped[:4], "; ") if parse_skipped
                               else message("regular.dat_no_stations", source=source_label))
                    raise ValueError(message_text("regular.dat_source_error", details=details))

                if active_source_kind == "edi" or (
                    active_source_kind == "modem_dat" and topography_enabled
                ):
                    _populate_projected_station_xy(source_dataset)

                dat_wave_sign_impedance = str(
                    source_dataset.metadata.get("wave_sign_impedance", source_wave_sign_default)
                )
                dat_wave_sign_tipper = str(
                    source_dataset.metadata.get("wave_sign_tipper", source_wave_sign_default)
                )
                dat_wave_sign_magnetic = str(
                    source_dataset.metadata.get("wave_sign_magnetic", source_wave_sign_default)
                )

                dat_result = build_modem_data_from_stations(
                    stations=source_dataset.stations,
                    use_edi_periods=False,
                    period_min=_num(dat_period_min, 0.01, float),
                    period_max=_num(dat_period_max, 1000.0, float),
                    periods_per_decade=_num(dat_periods_per_decade, 5.0, float),
                    interpolate_extrapolate=False,
                    model_epsg=model.get("projection_epsg"),
                    local_origin_east=_optional_finite_float(local_origin_east),
                    local_origin_north=_optional_finite_float(local_origin_north),
                    mesh_dx=(model["dx"] if topography_enabled else None),
                    mesh_dy=(model["dy"] if topography_enabled else None),
                    mesh_dz=(model["dz"] if topography_enabled else None),
                    mesh_origin=(model["origin"] if topography_enabled else None),
                    mesh_res_model=(model["res_model"] if topography_enabled else None),
                    mesh_covariance_mask=(model["covariance_mask"] if topography_enabled else None),
                    mesh_water_depth_grid=(
                        model["topography_water_depth_grid"] if topography_enabled else None
                    ),
                    mesh_sea_level_depth_m=(
                        model["sea_level_depth_m"] if topography_enabled else 0.0
                    ),
                    center_stations_to_mesh_cells=topography_enabled,
                    project_stations_on_topography=topography_enabled,
                    ocean_bottom=(topography_ocean_station_position == "seafloor"),
                    flatten_station_elevation=not topography_enabled,
                    model_metadata=(model if topography_enabled else None),
                    impedance_error_value=_num(percent_to_fraction(dat_impedance_error_value), 0.05, float),
                    impedance_error_ceil_value=_num(
                        percent_to_fraction(dat_impedance_error_ceil_value), 1.0, float
                    ),
                    tipper_error_ceil_value=dat_tipper_error_ceil_value,
                    component_error_overrides=component_error_overrides(component_error_values),
                    impedance_error_floor=bool(dat_use_error_floor),
                    impedance_error_ceil=bool(dat_use_error_ceil),
                    impedance_mode=dat_impedance_mode,
                    include_tipper=bool(dat_include_tipper),
                    include_magnetic=bool(dat_include_magnetic),
                    tipper_default_error=_num(dat_tipper_error_value, 0.02, float),
                    ignore_input_impedance_errors=(active_source_kind == "modem_dat"),
                    ignore_input_tipper_errors=(active_source_kind == "modem_dat"),
                    ignore_input_magnetic_errors=(active_source_kind == "modem_dat"),
                    wave_sign_impedance=dat_wave_sign_impedance,
                    wave_sign_tipper=dat_wave_sign_tipper,
                    wave_sign_magnetic=dat_wave_sign_magnetic,
                )
            except (TypeError, ValueError, KeyError, IndexError, RuntimeError, OSError) as error:
                logger.exception("Failed to generate .dat from active source: %s", error)
                dat_warning = message_text("regular.dat_failed", error=error)
        except (TypeError, ValueError, KeyError, IndexError, RuntimeError, OSError) as error:
            logger.exception("Failed to generate .ws/.dat: %s", error)
            return (
                no_update,
                no_update,
                no_update,
                html.Div(
                    bound_text(message("regular.modem_failed", error=error), "regular-modem-error"),
                    style={"color": "#b91c1c", "fontWeight": 500},
                ),
            )

        base_name = _normalized_export_basename(export_basename)
        ws_file_name = f"{base_name}.ws"
        dat_file_name = f"{base_name}.dat"
        cov_file_name = f"{base_name}.cov"

        if dat_result is None:
            dat_summary_text = message_text("regular.dat_missing")
            dat_periods_text = dat_warning or message_text("regular.dat_unavailable")
            dat_periods_style = {"color": "#92400e", "fontSize": "0.9rem"}
        else:
            dat_summary_text = message_text(
                "regular.dat_summary", rows=dat_result.get("rows_count", 0),
                periods=dat_result.get("periods_count", 0), stations=dat_result.get("stations_count", 0),
            )
            dat_periods_text = message_text(
                "regular.dat_period_grid", low=_num(dat_period_min, 0.01, float),
                high=_num(dat_period_max, 1000.0, float),
                density=_num(dat_periods_per_decade, 5.0, float),
                count=int(np.asarray(dat_result.get("target_periods", np.array([]))).size),
            )
            dat_periods_style = {"color": "#6b7280", "fontSize": "0.9rem"}
    
        latitudes = np.array([station.lat for station in stations], dtype=float)
        longitudes = np.array([station.lon for station in stations], dtype=float)
        generated_files = [ws_file_name]
        if dat_result is not None:
            generated_files.append(dat_file_name)
        if cov_text is not None:
            generated_files.append(cov_file_name)
        status_children = [
            html.Div(message_text("regular.export_files", files=", ".join(generated_files))),
            html.Div(
                message_text("regular.export_mesh", nx=model["dx"].size, ny=model["dy"].size, nz=model["dz"].size)
            ),
            html.Div(message_text("regular.export_core", nx=model["core_nx"], ny=model["core_ny"])),
            html.Div(
                message_text("regular.export_latitude", low=float(np.nanmin(latitudes)), high=float(np.nanmax(latitudes)))
            ),
            html.Div(
                message_text("regular.export_longitude", low=float(np.nanmin(longitudes)), high=float(np.nanmax(longitudes)))
            ),
            html.Div(
                message_text("regular.export_station_extent", east=model["raw_extent_x_m"], north=model["raw_extent_y_m"]),
                style={"color": "#6b7280", "fontSize": "0.9rem"},
            ),
            html.Div(
                message_text("regular.export_core_extent", east=model["extent_x_m"], north=model["extent_y_m"]),
                style={"color": "#6b7280", "fontSize": "0.9rem"},
            ),
            html.Div(
                message_text("regular.export_cell_margins", east=model.get("core_cell_size_x_m", np.nan),
                             north=model.get("core_cell_size_y_m", np.nan),
                             margins=f"{margin_n}/{margin_s}/{margin_e}/{margin_w}"),
                style={"color": "#6b7280", "fontSize": "0.9rem"},
            ),
            html.Div(
                message_text("regular.export_origin_shift", east=model.get("origin_shift_x_m", 0.0),
                             north=model.get("origin_shift_y_m", 0.0)),
                style={"color": "#6b7280", "fontSize": "0.9rem"},
            ),
            html.Div(
                dat_summary_text,
                style={"color": "#6b7280", "fontSize": "0.9rem"},
            ),
            html.Div(
                message_text(
                    "regular.dat_convention", signs=_format_wave_sign_summary(
                        impedance_sign=dat_wave_sign_impedance,
                        tipper_sign=dat_wave_sign_tipper if dat_result is not None and dat_include_tipper else None,
                        magnetic_sign=dat_wave_sign_magnetic if dat_result is not None and dat_include_magnetic else None,
                        prefix="",
                    ),
                ),
                style={"color": "#6b7280", "fontSize": "0.9rem"},
            ),
            html.Div(
                dat_periods_text,
                style=dat_periods_style,
            ),
        ]
    
        if model.get("topography_active"):
            status_children.append(
                html.Div(
                    message_text("regular.export_surface", source=model.get("topography_source_name", "XYZ"),
                                 low=float(model.get("topography_surface_min_m", np.nan)),
                                 high=float(model.get("topography_surface_max_m", np.nan)),
                                 layers=int(model.get("topography_air_layers", 0)),
                                 depth=float(model.get("sea_level_depth_m", 0.0))),
                    style={"color": "#6b7280", "fontSize": "0.9rem"},
                )
            )
            status_children.append(
                html.Div(
                    message_text("regular.export_relocated_stations",
                                 centered=int(dat_result.get("centered_station_count", 0)) if dat_result else 0,
                                 projected=int(dat_result.get("projected_station_count", 0)) if dat_result else 0),
                    style={"color": "#92400e", "fontSize": "0.9rem"},
                )
            )
            for diagnostic_text, is_warning in ocean_diagnostic_messages(
                model, dat_result
            ):
                status_children.append(
                    html.Div(
                        diagnostic_text,
                        style={
                            "color": "#92400e" if is_warning else "#6b7280",
                            "fontSize": "0.9rem",
                        },
                    )
                )
        if int(model.get("topography_clipped_model_cells", 0) or 0) > 0:
            status_children.append(
                html.Div(
                    message_text("regular.export_clipped",
                                 count=int(model.get("topography_clipped_model_cells", 0) or 0)),
                    style={"color": "#92400e", "fontSize": "0.9rem"},
                )
            )
        topography_warning = topography_alignment_warning_text(model)
        if topography_warning:
            status_children.append(
                html.Div(
                    topography_warning,
                    style={"color": "#92400e", "fontSize": "0.9rem"},
                )
            )
        relief_extremes_info = _topography_relief_extremes_text(model)
        if relief_extremes_info:
            status_children.append(
                html.Div(
                    relief_extremes_info,
                    style={"color": "#6b7280", "fontSize": "0.9rem"},
                )
            )
        air_budget_warning = topography_air_budget_text(model)
        if air_budget_warning:
            status_children.append(
                html.Div(
                    air_budget_warning,
                    style={"color": "#92400e", "fontSize": "0.9rem"},
                )
            )
        if export_warning:
            status_children.append(
                html.Div(
                    export_warning,
                    style={"color": "#92400e", "fontSize": "0.9rem"},
                )
            )
    
        projection_epsg = model.get("projection_epsg")
        if projection_epsg:
            status_children.append(
                html.Div(
                    message_text("regular.export_projection", epsg=projection_epsg,
                                 method=model.get("projection_method", "utm")),
                    style={"color": "#6b7280", "fontSize": "0.9rem"},
                )
            )
        projection_warning = model.get("projection_warning")
        if projection_warning:
            status_children.append(
                html.Div(
                    projection_warning,
                    style={"color": "#92400e", "fontSize": "0.9rem"},
                )
            )
        if dat_result is not None and dat_result.get("warning"):
            status_children.append(
                html.Div(
                    MessageText(dat_result.get("warning_source") or dat_result["warning"]),
                    style={"color": "#92400e", "fontSize": "0.9rem"},
                )
            )
    
        status = dmc.Paper(withBorder=True, radius="sm", p="sm",
                           children=_bind_status_lines(status_children, "regular-modem-export"))
    
        return (
            {"content": ws_text, "filename": ws_file_name, "type": "text/plain"},
            no_update if dat_result is None else {"content": dat_result["text"], "filename": dat_file_name, "type": "text/plain"},
            no_update if cov_text is None else {"content": cov_text, "filename": cov_file_name, "type": "text/plain"},
            status,
        )

    def _prepare_femtic_package_inputs(
        source_dataset, active_source_kind, *,
        is_dhexa=None,
        dat_period_min=None,
        dat_period_max=None,
        dat_periods_per_decade=None,
        dat_impedance_error_value=None,
        dat_tipper_error_value=None,
        dat_use_error_floor=None,
        dat_use_error_ceil=None,
        dat_impedance_mode=None,
        dat_include_tipper=None,
        cells_between_points=None,
        local_origin_east=None,
        local_origin_north=None,
        core_cell_size_x=None,
        core_count_x=None,
        margin_n_x=None,
        margin_s_x=None,
        pad_first_x=None,
        pad_blocks_x_store=None,
        core_cell_size_y=None,
        core_count_y=None,
        margin_e_y=None,
        margin_w_y=None,
        pad_first_y=None,
        pad_blocks_y_store=None,
        vertical_first=None,
        vertical_blocks_store=None,
        initial_resistivity=None,
        use_topography=None,
        topography_grid_data=None,
        topography_meta=None,
        regular_topography_max_points=None,
        regular_topography_search_radius=None,
        regular_topography_epsilon=None,
        dhexa_topography_max_points=None,
        dhexa_topography_search_radius=None,
        dhexa_topography_epsilon=None,
        active_dhexa_plan=None,
        obs_site_enabled=None,
        obs_site_template=None,
        topography_decimation=None,
        generation_started_at=None,
        dat_impedance_error_ceil_value=1.0,
        dat_tipper_error_ceil_value=None,
        dat_component_error_overrides=None,
    ):
        """Serialize package inputs without running makeDHexaMesh."""
        if generation_started_at is None:
            generation_started_at = time.perf_counter()
        stations = source_dataset.stations
        if is_dhexa and use_topography:
            topography_grid_data = _effective_topography(topography_grid_data, topography_decimation)
            topography_meta = topography_grid_data["meta"] if topography_grid_data else None

        def _num(value, default, cast):
            if value is None:
                return cast(default)
            return cast(value)

        def _optional_finite_float(value):
            if value is None:
                return None
            try:
                parsed = float(value)
            except (TypeError, ValueError):
                return None
            if not np.isfinite(parsed):
                return None
            return parsed

        if not stations:
            raise ValueError(message_text("regular.femtic_no_stations", source_locale="en"))

        source_projection = None
        if active_source_kind == "edi":
            source_projection = _populate_projected_station_xy(source_dataset)

        source_wave_sign_default = _default_wave_sign_for_source(active_source_kind)
        meta = source_dataset.metadata if isinstance(source_dataset.metadata, dict) else {}
        normalized_impedance_mode = str(dat_impedance_mode or "full").strip().lower()
        if normalized_impedance_mode == "full_impedance":
            normalized_impedance_mode = "full"
        elif normalized_impedance_mode == "off_diagonal_impedance":
            normalized_impedance_mode = "off_diagonal"
        elif normalized_impedance_mode not in {"full", "off_diagonal", "none"}:
            raise ValueError(message_text("regular.femtic_impedance_mode", source_locale="en", mode=dat_impedance_mode))
        include_impedance = normalized_impedance_mode != "none"
        include_tipper = bool(dat_include_tipper)
        if not include_impedance and not include_tipper:
            raise ValueError(
                message_text("regular.femtic_no_sections", source_locale="en")
            )
        topography_enabled = bool(use_topography)
        if topography_enabled and not isinstance(topography_grid_data, dict):
            raise ValueError(message_text("regular.femtic_needs_relief"))
        if is_dhexa:
            if not active_dhexa_plan:
                raise ValueError(message_text("dhexa.plan_unavailable", source_locale="en"))
            dhexa_plan = active_dhexa_plan
            model = dhexa_plan["initial_model"]
            for requested, center in (
                (local_origin_east, model.get("center_east")),
                (local_origin_north, model.get("center_north")),
            ):
                requested = _optional_finite_float(requested)
                if requested is not None and requested != center:
                    raise ValueError(message_text("dhexa.plan_origin", source_locale="en"))
            mesh_model = model
            cuboids = dhexa_plan["cuboids"]
            topography_max_points = dhexa_topography_max_points
            topography_search_radius = dhexa_topography_search_radius
            topography_epsilon = dhexa_topography_epsilon
        else:
            model = build_preview_model_from_controls(
                stations=stations,
                cells_between_points=cells_between_points,
                local_origin_east=local_origin_east,
                local_origin_north=local_origin_north,
                core_cell_size_x=core_cell_size_x,
                core_cell_size_y=core_cell_size_y,
                core_count_x_base=core_count_x,
                core_count_y_base=core_count_y,
                margin_n_x=margin_n_x,
                margin_s_x=margin_s_x,
                margin_e_y=margin_e_y,
                margin_w_y=margin_w_y,
                horizontal_pad_first_x=pad_first_x,
                horizontal_pad_blocks_x=pad_blocks_x_store,
                horizontal_pad_first_y=pad_first_y,
                horizontal_pad_blocks_y=pad_blocks_y_store,
                vertical_first=vertical_first,
                vertical_blocks=vertical_blocks_store,
                initial_resistivity=initial_resistivity,
                topography=topography_grid_data if topography_enabled else None,
            )
            model_dz = np.asarray(model.get("dz", np.array([])), dtype=float)
            topography_layers = max(
                0,
                min(int(model.get("topography_air_layers", 0) or 0), int(model_dz.size)),
            )
            mesh_model = dict(model)
            mesh_model["dz"] = model_dz[topography_layers:]
            dhexa_plan = None
            cuboids = None
            topography_max_points = regular_topography_max_points
            topography_search_radius = regular_topography_search_radius
            topography_epsilon = regular_topography_epsilon
        validation_preparation_seconds = (
            time.perf_counter() - generation_started_at
        )
        femtic_topography = topography_grid_data if topography_enabled else None
        topography_started_at = time.perf_counter()
        if is_dhexa and topography_enabled:
            femtic_topography, mesh_model = _prepare_dhexa_topography(
                topography_grid_data,
                mesh_model,
                stations,
                project_stations_to_model_xy_m,
            )
        topography_preparation_seconds = (
            time.perf_counter() - topography_started_at
        )
        meshgen_started_at = time.perf_counter()
        meshgen_result = build_femtic_rectangular_meshgen(
            model=mesh_model,
            initial_resistivity=initial_resistivity,
            topography=femtic_topography,
            topography_max_points=topography_max_points,
            topography_search_radius_km=topography_search_radius,
            topography_epsilon_km=topography_epsilon,
            cuboids=cuboids,
        )
        meshgen_serialization_seconds = time.perf_counter() - meshgen_started_at
        provenance_started_at = time.perf_counter()
        topography_provenance = (
            _dhexa_topography_provenance(
                topography_enabled,
                topography_grid_data,
                topography_meta,
                topography_max_points,
                topography_search_radius,
                topography_epsilon,
            )
            if is_dhexa
            else None
        )
        provenance_preparation_seconds = (
            time.perf_counter() - provenance_started_at
        )
        internal_reference_total_elements = None
        if is_dhexa:
            metrics = dhexa_plan["metrics"]
            internal_reference_total_elements = int(
                metrics["reference_regular_nx"]
                * metrics["reference_regular_ny"]
                * meshgen_result["nz"]
            )
        observe_started_at = time.perf_counter()
        prepared_modem_result = build_modem_data_from_stations(
            stations=source_dataset.stations,
            use_edi_periods=False,
            period_min=_num(dat_period_min, 0.01, float),
            period_max=_num(dat_period_max, 1000.0, float),
            periods_per_decade=_num(dat_periods_per_decade, 5.0, float),
            interpolate_extrapolate=False,
            model_epsg=model.get("projection_epsg"),
            local_origin_east=_optional_finite_float(model.get("center_east")),
            local_origin_north=_optional_finite_float(model.get("center_north")),
            impedance_error_value=_num(dat_impedance_error_value, 0.05, float),
            impedance_error_ceil_value=_num(dat_impedance_error_ceil_value, 1.0, float),
            tipper_error_ceil_value=dat_tipper_error_ceil_value,
            component_error_overrides=dat_component_error_overrides,
            impedance_error_floor=bool(dat_use_error_floor),
            impedance_error_ceil=bool(dat_use_error_ceil),
            impedance_mode=normalized_impedance_mode,
            include_tipper=include_tipper,
            include_magnetic=False,
            tipper_default_error=_num(dat_tipper_error_value, 0.02, float),
            ignore_input_impedance_errors=(active_source_kind == "modem_dat"),
            ignore_input_tipper_errors=(active_source_kind == "modem_dat"),
            ignore_input_magnetic_errors=(active_source_kind == "modem_dat"),
            wave_sign_impedance=str(meta.get("wave_sign_impedance", source_wave_sign_default)),
            wave_sign_tipper=str(meta.get("wave_sign_tipper", source_wave_sign_default)),
            wave_sign_magnetic=str(meta.get("wave_sign_magnetic", source_wave_sign_default)),
        )
        prepared_dataset = read_modem_content(
            prepared_modem_result["text"],
            source_name="prepared_modem_for_femtic.dat",
            units="m",
        )
        prepared_meta = prepared_dataset.metadata if isinstance(prepared_dataset.metadata, dict) else {}
        owner_element_mode = -1
        observe_result = build_femtic_observe_data_from_stations(
            stations=prepared_dataset.stations,
            station_provenance=prepared_modem_result["station_provenance"],
            include_impedance=include_impedance,
            include_tipper=(include_tipper or include_impedance),
            owner_element_mode=owner_element_mode,
            source_wave_sign_impedance=str(
                prepared_meta.get("wave_sign_impedance", source_wave_sign_default)
            ),
            source_wave_sign_tipper=str(
                prepared_meta.get("wave_sign_tipper", source_wave_sign_default)
            ),
            impedance_units_internal=str(
                prepared_meta.get("impedance_units_internal", "[mV/km]/[nT]")
            ),
        )
        observe_serialization_seconds = time.perf_counter() - observe_started_at
        control_started_at = time.perf_counter()
        control_result = build_femtic_basic_control(
            owner_element_mode=owner_element_mode,
        )
        control_serialization_seconds = time.perf_counter() - control_started_at
        obs_site_started_at = time.perf_counter()
        if is_dhexa:
            observe_station_indices = set(observe_result.get("station_indices", []))
            observe_stations = [
                station
                for index, station in enumerate(prepared_dataset.stations)
                if index in observe_station_indices
            ]
            obs_site_result = build_femtic_obs_site(
                stations=observe_stations,
                template=obs_site_template or {},
                enabled=bool(obs_site_enabled),
            )
        else:
            obs_site_result = build_femtic_minimal_obs_site()
        obs_site_serialization_seconds = time.perf_counter() - obs_site_started_at
        input_files = {
            "meshgen.inp": meshgen_result["text"],
            "obs_site.dat": obs_site_result["text"],
            "observe.dat": observe_result["text"],
            "control.dat": control_result["text"],
            "stations.csv": build_femtic_stations_csv(
                observe_result["station_registry"],
                source_coordinates_projected=(source_projection or {}).get("method") == "utm",
            ),
        }
        if meshgen_result.get("topography_text") is not None:
            input_files["topo.xyz"] = meshgen_result["topography_text"]
        return {
            "input_files": input_files,
            "meshgen_result": meshgen_result,
            "observe_result": observe_result,
            "obs_site_result": obs_site_result,
            "prepared_meta": prepared_meta,
            "source_wave_sign_default": source_wave_sign_default,
            "normalized_impedance_mode": normalized_impedance_mode,
            "include_tipper": include_tipper,
            "dhexa_plan": dhexa_plan,
            "topography_provenance": topography_provenance,
            "internal_reference_total_elements": internal_reference_total_elements,
            "validation_preparation_seconds": validation_preparation_seconds,
            "provenance_preparation_seconds": provenance_preparation_seconds,
            "meshgen_serialization_seconds": meshgen_serialization_seconds,
            "obs_site_serialization_seconds": obs_site_serialization_seconds,
            "observe_serialization_seconds": observe_serialization_seconds,
            "control_serialization_seconds": control_serialization_seconds,
            "topography_preparation_seconds": topography_preparation_seconds,
        }

    def _register_femtic_generation(branch):
        def generate_femtic(n_clicks, *args):
            values = {
                (state.component_id, state.component_property): value
                for state, value in zip(branch_states, args, strict=True)
            }
            result = generate_femtic_mesh_callback(
                branch == "dhexa", n_clicks,
                *(values.get((state.component_id, state.component_property)) for state in all_states),
            )
            return result[2:] if branch == "dhexa" else result[:2]

        generate_femtic.__name__ = f"generate_{branch}_femtic_mesh_callback"
        all_states = [
            State("model-building-source-kind", "data"),
            State("edi-upload", "contents"),
            State("edi-upload", "filename"),
            State("model-building-dat-upload", "contents"),
            State("model-building-dat-upload", "filename"),
            State(f"{branch}-period-min", "value"),
            State(f"{branch}-period-max", "value"),
            State(f"{branch}-periods-per-decade", "value"),
            State(f"{branch}-impedance-error-value", "value"),
            State(f"{branch}-tipper-error-value", "value"),
            State(f"{branch}-use-error-floor", "checked"),
            State(f"{branch}-use-error-ceil", "checked"),
            State(f"{branch}-impedance-mode", "value"),
            State(f"{branch}-include-tipper", "checked"),
            State("ws-cells-between-points", "value"),
            State(f"{branch}-origin-easting", "value"),
            State(f"{branch}-origin-northing", "value"),
            State("ws-core-cell-size-x", "value"),
            State("ws-core-count-x", "value"),
            State("ws-margin-n-x", "value"),
            State("ws-margin-s-x", "value"),
            State("ws-pad-first-x", "value"),
            State("ws-pad-blocks-x-store", "data"),
            State("ws-core-cell-size-y", "value"),
            State("ws-core-count-y", "value"),
            State("ws-margin-e-y", "value"),
            State("ws-margin-w-y", "value"),
            State("ws-pad-first-y", "value"),
            State("ws-pad-blocks-y-store", "data"),
            State("ws-vertical-first", "value"),
            State("ws-vertical-blocks-store", "data"),
            State(f"{branch}-initial-resistivity", "value"),
            State(f"{branch}-use-topography-checkbox", "checked"),
            State("source-topography-store" if branch == "dhexa" else "topography-grid-store", "data"),
            State("source-topography-meta-store" if branch == "dhexa" else "topography-meta-store", "data"),
            State("femtic-topography-max-points", "value"),
            State("femtic-topography-search-radius", "value"),
            State("femtic-topography-epsilon", "value"),
            State("dhexa-topography-max-points", "value"),
            State("dhexa-topography-search-radius", "value"),
            State("dhexa-topography-epsilon", "value"),
            State("dhexa-active-plan-store", "data"),
            State("obs-site-enabled", "checked"),
            State("obs-site-active-template-store", "data"),
            State("model-building-meta-store", "data"),
            State(f"{branch}-topography-decimation", "value"),
            State(f"{branch}-impedance-error-ceil-value", "value"),
            State(f"{branch}-tipper-error-ceil-value", "value"),
            *[State(control_id, "value") for control_id in component_error_input_ids(branch)],
        ]
        if branch == "dhexa":
            branch_states = [
                state for state in all_states
                if not state.component_id.startswith("femtic-")
                and not state.component_id.startswith("ws-")
            ]
            outputs = [
                Output("dhexa-package-download", "data"),
                Output("dhexa-generation-status", "children"),
                Output("dhexa-generated-metrics-store", "data"),
            ]
            button = "dhexa-generate-button"
        else:
            branch_states = [
                state for state in all_states
                if not state.component_id.startswith(("dhexa-", "obs-site-"))
            ]
            outputs = [
                Output("femtic-package-download", "data"),
                Output("femtic-generation-status", "children"),
            ]
            button = "femtic-generate-button"
        app.callback(
            outputs,
            Input(button, "n_clicks"),
            branch_states,
            prevent_initial_call=True,
        )(generate_femtic)

    def generate_femtic_mesh_callback(
        is_dhexa,
        n_clicks,
        source_kind_data,
        edi_uploaded_contents,
        edi_uploaded_filenames,
        dat_uploaded_contents,
        dat_uploaded_filenames,
        dat_period_min,
        dat_period_max,
        dat_periods_per_decade,
        dat_impedance_error_value,
        dat_tipper_error_value,
        dat_use_error_floor,
        dat_use_error_ceil,
        dat_impedance_mode,
        dat_include_tipper,
        cells_between_points,
        local_origin_east,
        local_origin_north,
        core_cell_size_x,
        core_count_x,
        margin_n_x,
        margin_s_x,
        pad_first_x,
        pad_blocks_x_store,
        core_cell_size_y,
        core_count_y,
        margin_e_y,
        margin_w_y,
        pad_first_y,
        pad_blocks_y_store,
        vertical_first,
        vertical_blocks_store,
        initial_resistivity,
        use_topography,
        topography_grid_data,
        topography_meta,
        regular_topography_max_points,
        regular_topography_search_radius,
        regular_topography_epsilon,
        dhexa_topography_max_points,
        dhexa_topography_search_radius,
        dhexa_topography_epsilon,
        active_dhexa_plan,
        obs_site_enabled,
        obs_site_template,
        source_metadata,
        topography_decimation,
        dat_impedance_error_ceil_value=100.0,
        dat_tipper_error_ceil_value=None,
        *component_error_values,
    ):
        if not n_clicks:
            raise dash.exceptions.PreventUpdate

        dat_impedance_error_value = percent_to_fraction(dat_impedance_error_value)
        dat_impedance_error_ceil_value = percent_to_fraction(dat_impedance_error_ceil_value)
        generation_started_at = time.perf_counter()

        def _route_result(download=no_update, status=no_update, metrics=no_update):
            if status is not no_update:
                target = "dhexa-femtic" if is_dhexa else "regular-femtic"
                if isinstance(status.children, list):
                    _bind_status_lines(status.children, f"{target}-export")
                else:
                    _bind_status_lines([status], f"{target}-error")
            if is_dhexa:
                return no_update, no_update, download, status, metrics
            return download, status, no_update, no_update, no_update

        active_source_kind = _normalize_model_building_source_kind(source_kind_data)
        source_dataset, _, parse_skipped, _, source_label = _read_model_building_source_dataset(
            source_kind=active_source_kind,
            edi_contents=edi_uploaded_contents,
            edi_filenames=edi_uploaded_filenames,
            dat_contents=dat_uploaded_contents,
            dat_filenames=dat_uploaded_filenames,
        )
        stations = source_dataset.stations
        if not stations:
            return _route_result(
                status=html.Div(
                    message_text("regular.femtic_needs_stations"),
                    style={"color": "#92400e", "fontWeight": 500},
                )
            )

        try:
            source_content_signature = (
                _observation_source_content_signature(
                    active_source_kind,
                    dat_uploaded_contents if active_source_kind == "modem_dat" else edi_uploaded_contents,
                    dat_uploaded_filenames if active_source_kind == "modem_dat" else edi_uploaded_filenames,
                )
                if is_dhexa else None
            )
            preparation = _prepare_femtic_package_inputs(
                source_dataset, active_source_kind,
                is_dhexa=is_dhexa,
                dat_period_min=dat_period_min,
                dat_period_max=dat_period_max,
                dat_periods_per_decade=dat_periods_per_decade,
                dat_impedance_error_value=dat_impedance_error_value,
                dat_tipper_error_value=dat_tipper_error_value,
                dat_impedance_error_ceil_value=dat_impedance_error_ceil_value,
                dat_tipper_error_ceil_value=dat_tipper_error_ceil_value,
                dat_component_error_overrides=component_error_overrides(component_error_values),
                dat_use_error_floor=dat_use_error_floor,
                dat_use_error_ceil=dat_use_error_ceil,
                dat_impedance_mode=dat_impedance_mode,
                dat_include_tipper=dat_include_tipper,
                cells_between_points=cells_between_points,
                local_origin_east=local_origin_east,
                local_origin_north=local_origin_north,
                core_cell_size_x=core_cell_size_x,
                core_count_x=core_count_x,
                margin_n_x=margin_n_x,
                margin_s_x=margin_s_x,
                pad_first_x=pad_first_x,
                pad_blocks_x_store=pad_blocks_x_store,
                core_cell_size_y=core_cell_size_y,
                core_count_y=core_count_y,
                margin_e_y=margin_e_y,
                margin_w_y=margin_w_y,
                pad_first_y=pad_first_y,
                pad_blocks_y_store=pad_blocks_y_store,
                vertical_first=vertical_first,
                vertical_blocks_store=vertical_blocks_store,
                initial_resistivity=initial_resistivity,
                use_topography=use_topography,
                topography_grid_data=topography_grid_data,
                topography_meta=topography_meta,
                regular_topography_max_points=regular_topography_max_points,
                regular_topography_search_radius=regular_topography_search_radius,
                regular_topography_epsilon=regular_topography_epsilon,
                dhexa_topography_max_points=dhexa_topography_max_points,
                dhexa_topography_search_radius=dhexa_topography_search_radius,
                dhexa_topography_epsilon=dhexa_topography_epsilon,
                active_dhexa_plan=active_dhexa_plan,
                obs_site_enabled=obs_site_enabled,
                obs_site_template=obs_site_template,
                topography_decimation=topography_decimation,
                generation_started_at=generation_started_at,
            )
            input_files = preparation["input_files"]
            meshgen_result = preparation["meshgen_result"]
            observe_result = preparation["observe_result"]
            obs_site_result = preparation["obs_site_result"]
            prepared_meta = preparation["prepared_meta"]
            source_wave_sign_default = preparation["source_wave_sign_default"]
            normalized_impedance_mode = preparation["normalized_impedance_mode"]
            include_tipper = preparation["include_tipper"]
            dhexa_plan = preparation["dhexa_plan"]
            topography_provenance = preparation["topography_provenance"]
            internal_reference_total_elements = preparation["internal_reference_total_elements"]
            validation_preparation_seconds = preparation["validation_preparation_seconds"]
            provenance_preparation_seconds = preparation["provenance_preparation_seconds"]
            meshgen_serialization_seconds = preparation["meshgen_serialization_seconds"]
            obs_site_serialization_seconds = preparation["obs_site_serialization_seconds"]
            observe_serialization_seconds = preparation["observe_serialization_seconds"]
            control_serialization_seconds = preparation["control_serialization_seconds"]
            topography_preparation_seconds = preparation["topography_preparation_seconds"]
            package_result = _run_make_dhexa_mesh_package(
                input_files,
                reuse_geometry=is_dhexa,
                compression_level=3 if is_dhexa else None,
            )
        except (TypeError, ValueError, KeyError, IndexError, RuntimeError, OSError) as error:
            logger.exception("Failed to generate FEMTIC mesh files: %s", error)
            return _route_result(
                status=html.Div(
                    message_text("regular.femtic_failed", error=error),
                    style={"color": "#b91c1c", "fontWeight": 500},
                )
            )

        server_total_seconds = time.perf_counter() - generation_started_at
        python_preparation_seconds = sum(
            (
                validation_preparation_seconds,
                provenance_preparation_seconds,
                meshgen_serialization_seconds,
                obs_site_serialization_seconds,
                observe_serialization_seconds,
                control_serialization_seconds,
                topography_preparation_seconds,
            )
        )
        detailed_timings = {
            "python_preparation_seconds": python_preparation_seconds,
            "validation_preparation_seconds": validation_preparation_seconds,
            "provenance_preparation_seconds": provenance_preparation_seconds,
            "meshgen_serialization_seconds": meshgen_serialization_seconds,
            "obs_site_serialization_seconds": obs_site_serialization_seconds,
            "observe_serialization_seconds": observe_serialization_seconds,
            "control_serialization_seconds": control_serialization_seconds,
            "topography_preparation_seconds": topography_preparation_seconds,
            "fingerprint_seconds": package_result.get("fingerprint_seconds", 0.0),
            "input_write_seconds": package_result["input_write_seconds"],
            "make_dhexa_mesh_seconds": package_result["executable_seconds"],
            "postprocessing_seconds": package_result["postprocessing_seconds"],
            "archive_seconds": package_result["archive_seconds"],
            "response_preparation_seconds": package_result[
                "response_preparation_seconds"
            ],
            "server_total_seconds": server_total_seconds,
        }
        if is_dhexa:
            logger.info(
                "D-Hexa generation performance: reused=%s timings=%s input_sizes=%s "
                "output_sizes=%s archive_size=%s fingerprint=%s",
                package_result["geometry_reused"],
                detailed_timings,
                package_result["input_sizes"],
                package_result["output_sizes"],
                package_result["archive_size"],
                package_result["geometry_fingerprint"],
            )

        generated_files = package_result["file_names"]
        observe_sections = ", ".join(
            name
            for name in [
                "MT" if observe_result.get("has_impedance") else "",
                "VTF" if observe_result.get("has_tipper") else "",
            ]
            if name
        ) or "none"
        epsg = meshgen_result.get("projection_epsg")
        selection_text = message_text(
            "regular.femtic_selection", mode=normalized_impedance_mode,
            tipper=message("regular.enabled" if include_tipper else "regular.disabled"),
        )
        coordinate_text = (message_text("regular.femtic_coords_epsg", epsg=epsg)
                           if epsg else message_text("regular.femtic_coords"))
        show_impedance_sign = observe_result.get("has_impedance")
        show_tipper_sign = observe_result.get("has_tipper")
        femtic_sign = DEFAULT_FEMTIC_TARGET_WAVE_SIGN
        source_signs = _format_wave_sign_summary(
            impedance_sign=(prepared_meta.get("wave_sign_impedance", source_wave_sign_default)
                            if show_impedance_sign else None),
            tipper_sign=(prepared_meta.get("wave_sign_tipper", source_wave_sign_default)
                         if show_tipper_sign else None),
            prefix="",
        )
        target_signs = _format_wave_sign_summary(
            impedance_sign=femtic_sign if show_impedance_sign else None,
            tipper_sign=femtic_sign if show_tipper_sign else None, prefix="",
        )
        sign_text = message_text("regular.femtic_signs", source=source_signs, target=target_signs)
        completion_text = (
            message_text(
                "dhexa.done_reused" if package_result["geometry_reused"] else "dhexa.done_new",
                seconds=server_total_seconds,
            )
            if is_dhexa
            else message_text("regular.femtic_done", seconds=package_result["elapsed_seconds"])
        )
        status = dmc.Paper(
            withBorder=True,
            radius="sm",
            p="sm",
            children=[
                html.Div(message_text("regular.femtic_archive", archive="femtic_model.zip")),
                html.Div(message_text("regular.export_files", files=", ".join(generated_files))),
                html.Div(
                    completion_text,
                    style={"color": "#166534", "fontSize": "0.9rem"},
                ),
                *(
                    [
                        html.Div(
                            message_text(
                                "dhexa.timing", preparation=python_preparation_seconds,
                                generator=package_result["executable_seconds"],
                                processing=package_result["postprocessing_seconds"],
                                archive=package_result["archive_seconds"],
                                response=package_result["response_preparation_seconds"],
                            ),
                            style={"color": "#6b7280", "fontSize": "0.9rem"},
                        )
                    ]
                    if is_dhexa
                    else []
                ),
                html.Div(
                    message_text("dhexa.export_base" if is_dhexa else "regular.export_mesh",
                                 nx=meshgen_result["nx"], ny=meshgen_result["ny"], nz=meshgen_result["nz"])
                ),
                html.Div(
                    message_text("regular.femtic_axis_extent", axis="X",
                                 low=meshgen_result["x_min_km"], high=meshgen_result["x_max_km"])
                ),
                html.Div(
                    message_text("regular.femtic_axis_extent", axis="Y",
                                 low=meshgen_result["y_min_km"], high=meshgen_result["y_max_km"])
                ),
                html.Div(
                    message_text("regular.femtic_depth_extent", depth=meshgen_result["depth_max_km"])
                ),
                html.Div(
                    coordinate_text,
                    style={"color": "#6b7280", "fontSize": "0.9rem"},
                ),
                html.Div(
                    message_text("regular.femtic_observations", sections=observe_sections),
                    style={"color": "#6b7280", "fontSize": "0.9rem"},
                ),
                html.Div(
                    message_text("regular.femtic_masked", z=observe_result.get("masked_impedance_components", 0),
                                 t=observe_result.get("masked_tipper_components", 0)),
                    style={"color": "#6b7280", "fontSize": "0.9rem"},
                ),
                html.Div(
                    sign_text,
                    style={"color": "#6b7280", "fontSize": "0.9rem"},
                ),
                html.Div(
                    selection_text,
                    style={"color": "#6b7280", "fontSize": "0.9rem"},
                ),
                html.Div(
                    (
                        message_text("regular.femtic_topo_off")
                        if meshgen_result.get("topography_text") is None
                        else message_text(
                            "regular.femtic_topo_info", count=meshgen_result["topography_point_count"],
                            points=meshgen_result["topography_max_points"],
                            radius=meshgen_result["topography_search_radius_km"],
                            epsilon=meshgen_result["topography_epsilon_km"], low=meshgen_result["topography_z_min_km"],
                            high=meshgen_result["topography_z_max_km"],
                        )
                    ),
                    style={"color": "#6b7280", "fontSize": "0.9rem"},
                ),
                *(
                    [html.Div(
                        message_text("dhexa.topography_bounds_covered" if meshgen_result["topography_covers_base_bounds"]
                                     else "dhexa.topography_bounds_partial"),
                        style={"color": "#6b7280", "fontSize": "0.9rem"},
                    )]
                    if is_dhexa and "topography_covers_base_bounds" in meshgen_result
                    else []
                ),
                *(
                    [
                        _dhexa_plan_summary(
                            dhexa_plan,
                            package_result.get("actual_final_elements"),
                            internal_reference_total_elements,
                            target="dhexa-export-plan",
                        ),
                        html.Div(
                            message_text("dhexa.export_refinement", count=obs_site_result["site_count"]),
                            style={"color": "#6b7280", "fontSize": "0.9rem"},
                        ),
                    ]
                    if is_dhexa
                    else []
                ),
            ],
        )

        generated_metrics = no_update
        if is_dhexa:
            generated_metrics = {
                **_dhexa_export_signatures(
                    input_files,
                    source_content_signature,
                    geometry_fingerprint=package_result["geometry_fingerprint"],
                ),
                "actual_final_elements": package_result.get("actual_final_elements"),
                "elapsed_seconds": package_result["elapsed_seconds"],
                "plan": dhexa_plan,
                "obs_site_count": obs_site_result["site_count"],
                "obs_site_template": obs_site_template if obs_site_enabled else None,
                "data_configuration": _observation_configuration(
                    dat_period_min, dat_period_max, dat_periods_per_decade,
                    dat_impedance_error_value, dat_tipper_error_value,
                    dat_use_error_floor, dat_use_error_ceil, dat_impedance_mode,
                    dat_include_tipper,
                    dat_impedance_error_ceil_value, dat_tipper_error_ceil_value,
                    component_error_overrides(component_error_values),
                ),
                "source_revision": (source_metadata or {}).get("source_revision"),
                "initial_resistivity": initial_resistivity,
                "local_origin": [local_origin_east, local_origin_north],
                "topography_provenance": topography_provenance,
                "geometry_reused": package_result["geometry_reused"],
                "timings": detailed_timings,
                "input_sizes": package_result["input_sizes"],
                "output_sizes": package_result["output_sizes"],
                "archive_size": package_result["archive_size"],
                "internal_reference_total_elements": internal_reference_total_elements,
            }
        return _route_result(package_result["download"], status, generated_metrics)

    _register_femtic_generation("regular")
    _register_femtic_generation("dhexa")
