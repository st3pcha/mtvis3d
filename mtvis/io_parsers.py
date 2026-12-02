from collections import Counter
import hashlib
from pathlib import Path
import re
import warnings
from typing import Any, Dict, List, Optional, Tuple

import matplotlib.tri as mtri
import numpy as np
try:
    from pyproj import CRS, Transformer
except ImportError:
    CRS = None
    Transformer = None

from mtvis.mt_data_structures import (
    EB_MV_KM_PER_NT_TO_EB_V_M_PER_T,
    Component,
    ComponentData,
    FrequencyData,
    MTDataset,
    StationData,
    ordered_component_names,
)
from mtvis.app_logging import get_logger
from mtvis.error_policy import resolve_error_policy
from mtvis.i18n import MessageText, join_messages, message, message_text, render_message

logger = get_logger(__name__)


_EDI_COMPONENT_KEYS = {
    "zxx": {"real": ["zxxr"], "imag": ["zxxi"], "var": ["zxx.var"]},
    "zxy": {"real": ["zxyr"], "imag": ["zxyi"], "var": ["zxy.var"]},
    "zyx": {"real": ["zyxr"], "imag": ["zyxi"], "var": ["zyx.var"]},
    "zyy": {"real": ["zyyr"], "imag": ["zyyi"], "var": ["zyy.var"]},
    # Some exporters use TXR/TXI/TXVAR without .EXP suffix.
    "tx": {"real": ["txr.exp", "txr"], "imag": ["txi.exp", "txi"], "var": ["txvar.exp", "txvar"]},
    "ty": {"real": ["tyr.exp", "tyr"], "imag": ["tyi.exp", "tyi"], "var": ["tyvar.exp", "tyvar"]},
    "mxx": {"real": ["mxxr"], "imag": ["mxxi"], "var": ["mxx.var"]},
    "mxy": {"real": ["mxyr"], "imag": ["mxyi"], "var": ["mxy.var"]},
    "myx": {"real": ["myxr"], "imag": ["myxi"], "var": ["myx.var"]},
    "myy": {"real": ["myyr"], "imag": ["myyi"], "var": ["myy.var"]},
}

_MODEM_Z_COMPONENTS = [
    ("zxx", "ZXX", Component.ZXX),
    ("zxy", "ZXY", Component.ZXY),
    ("zyx", "ZYX", Component.ZYX),
    ("zyy", "ZYY", Component.ZYY),
]

_MODEM_OFF_DIAGONAL_COMPONENTS = [
    ("zxy", "ZXY", Component.ZXY),
    ("zyx", "ZYX", Component.ZYX),
]

_MODEM_T_COMPONENTS = [
    ("tx", "TX", Component.TX),
    ("ty", "TY", Component.TY),
]

_MODEM_M_COMPONENTS = [
    ("mxx", "MXX", Component.MXX),
    ("mxy", "MXY", Component.MXY),
    ("myx", "MYX", Component.MYX),
    ("myy", "MYY", Component.MYY),
]

_MODEM_IMPEDANCE_UNITS_MVKM_NT = "[mv/km]/[nt]"
_MODEM_IMPEDANCE_UNITS_VMT = "[v/m]/[t]"
_MODEM_COMPONENT_NAMES = {
    component_name
    for _, component_name, _ in (
        _MODEM_Z_COMPONENTS
        + _MODEM_OFF_DIAGONAL_COMPONENTS
        + _MODEM_T_COMPONENTS
        + _MODEM_M_COMPONENTS
    )
}
_MODEM_FLOAT_PREFIX_RE = re.compile(
    r"^([+-]?(?:(?:\d+(?:\.\d*)?)|(?:\.\d+))(?:[Ee][+-]?\d+)?)([A-Za-z_]\S*)$"
)


_ASC_HEADER_KEYS = {
    "ncols",
    "nrows",
    "xllcorner",
    "yllcorner",
    "xllcenter",
    "yllcenter",
    "cellsize",
    "nodata_value",
}


def make_log_period_grid(
    period_min: float,
    period_max: float,
    periods_per_decade: float,
) -> np.ndarray:
    """
    Build period grid with constant density in log10-space.

    Step is fixed as 1 / periods_per_decade in log10(period).
    The last segment can be shorter; period_max is always included.
    """
    p_min = float(period_min)
    p_max = float(period_max)
    ppd = float(periods_per_decade)

    if not (np.isfinite(p_min) and p_min > 0.0):
        raise ValueError(message_text("regular.positive", source_locale="en", field="period_min"))
    if not (np.isfinite(p_max) and p_max > 0.0):
        raise ValueError(message_text("regular.positive", source_locale="en", field="period_max"))
    if p_max < p_min:
        raise ValueError(message_text("regular.period_order", source_locale="en"))
    if not (np.isfinite(ppd) and ppd > 0.0):
        raise ValueError(message_text("regular.positive", source_locale="en", field="periods_per_decade"))

    if np.isclose(p_min, p_max, rtol=1e-12, atol=1e-12):
        return np.array([p_min], dtype=float)

    step_log = 1.0 / ppd
    log_min = float(np.log10(p_min))
    log_max = float(np.log10(p_max))
    # Build regular grid and keep everything not above log_max.
    log_values = np.arange(log_min, log_max + 0.5 * step_log, step_log, dtype=float)
    log_values = log_values[log_values <= (log_max + 1e-12)]

    periods = np.power(10.0, log_values)
    periods = periods[np.isfinite(periods) & (periods > 0.0)]
    periods = np.unique(np.asarray(periods, dtype=float))
    if periods.size == 0:
        periods = np.array([p_min], dtype=float)

    # Ensure exact bounds.
    periods[0] = p_min
    if periods[-1] < p_max * (1.0 - 1e-12):
        periods = np.append(periods, p_max)
    else:
        periods[-1] = p_max

    return np.asarray(periods, dtype=float)


def _convert_asc_grid_to_xyz_content(content: str) -> str:
    """
    Convert an Esri ASCII grid (.asc) into plain ``x y z`` text (cell centers).

    Returns the original content unchanged if it does not look like an ASC grid.
    """
    lines = str(content).splitlines()
    header: Dict[str, float] = {}
    data_start = 0
    for index, raw_line in enumerate(lines):
        parts = raw_line.split()
        if len(parts) >= 2 and parts[0].lower() in _ASC_HEADER_KEYS:
            key = parts[0].lower()
            header[key] = int(parts[1]) if key in {"ncols", "nrows"} else float(parts[1])
            data_start = index + 1
        else:
            break

    if not {"ncols", "nrows", "cellsize"}.issubset(header):
        return content
    if not ("xllcorner" in header or "xllcenter" in header):
        return content
    if not ("yllcorner" in header or "yllcenter" in header):
        return content

    ncols = int(header["ncols"])
    nrows = int(header["nrows"])
    cellsize = float(header["cellsize"])
    nodata = header.get("nodata_value")
    x0 = float(header["xllcenter"]) if "xllcenter" in header else float(header["xllcorner"]) + cellsize / 2
    y0 = float(header["yllcenter"]) if "yllcenter" in header else float(header["yllcorner"]) + cellsize / 2

    out_lines: List[str] = []
    data_lines = [line for line in lines[data_start:] if line.strip()]
    for row_index, raw_line in enumerate(data_lines[:nrows]):
        values = raw_line.split()
        # ASC rows are stored north-to-south; y0 is the southern cell center.
        y = y0 + (nrows - 1 - row_index) * cellsize
        for col_index, value in enumerate(values[:ncols]):
            if nodata is not None and float(value) == float(nodata):
                value = "nan"
            x = x0 + col_index * cellsize
            out_lines.append(f"{x:.12f} {y:.12f} {value}")

    return "\n".join(out_lines)


def _read_surfer_ascii_grid(content: str) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Read DSAA node coordinates and south-to-north rows without XYZ expansion."""
    lines = content.lstrip("\ufeff \t\r\n").splitlines()
    try:
        if len(lines) < 6 or lines[0].strip() != "DSAA":
            raise ValueError(message_text("relief.dsaa_header", source_locale="en"))
        nx, ny = map(int, lines[1].split())
        xmin, xmax = map(float, lines[2].split())
        ymin, ymax = map(float, lines[3].split())
        zmin, zmax = map(float, lines[4].split())
        if nx < 2 or ny < 2:
            raise ValueError(message_text("relief.dsaa_nodes", source_locale="en"))
        if not np.all(np.isfinite([xmin, xmax, ymin, ymax, zmin, zmax])):
            raise ValueError(message_text("relief.dsaa_finite_bounds", source_locale="en"))
        if xmin >= xmax or ymin >= ymax or zmin > zmax:
            raise ValueError(message_text("relief.dsaa_bounds", source_locale="en"))
        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            values = np.fromstring("\n".join(lines[5:]), sep=" ")
        if values.size != nx * ny:
            raise ValueError(message_text("relief.dsaa_height_count", source_locale="en", expected=nx * ny, actual=int(values.size)))
    except (ValueError, DeprecationWarning) as error:
        raise ValueError(message_text("relief.dsaa_invalid", source_locale="en", error=error)) from error
    values[~np.isfinite(values) | (values >= 1.70141e38)] = np.nan
    return np.linspace(xmin, xmax, nx), np.linspace(ymin, ymax, ny), values.reshape(ny, nx)


def _fill_missing_topography_nodes(
    x_values: np.ndarray,
    y_values: np.ndarray,
    z_grid: np.ndarray,
    geographic: bool,
) -> Tuple[np.ndarray, float]:
    """Fill only unknown native nodes using eight original neighbours, IDW power 2."""
    import vtk
    from vtk.util.numpy_support import numpy_to_vtk

    valid = np.isfinite(z_grid)
    if not np.any(valid):
        raise ValueError(message_text("relief.missing_heights", source_locale="en"))
    earth_radius = 6_371_000.0

    def metric_points(rows, cols):
        x, y = x_values[cols], y_values[rows]
        if geographic:
            lon, lat = np.deg2rad(x), np.deg2rad(y)
            # Spherical coordinates preserve nearest-neighbour order across the date line.
            return earth_radius * np.column_stack((
                np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat),
            ))
        return np.column_stack((x - x_values[0], y - y_values[0], np.zeros(x.size)))

    rows, cols = np.nonzero(valid)
    points = metric_points(rows, cols)
    heights = z_grid[rows, cols]
    vtk_points = vtk.vtkPoints()
    vtk_points.SetData(numpy_to_vtk(np.ascontiguousarray(points), deep=True))
    dataset = vtk.vtkPolyData()
    dataset.SetPoints(vtk_points)
    locator = vtk.vtkKdTreePointLocator()
    locator.SetDataSet(dataset)
    locator.BuildLocator()
    neighbour_ids = vtk.vtkIdList()
    count = min(8, heights.size)
    filled = z_grid.copy()
    max_distance = 0.0
    rows, cols = np.nonzero(~valid)
    for row, col, query in zip(rows, cols, metric_points(rows, cols)):
        locator.FindClosestNPoints(count, query, neighbour_ids)
        indices = np.array([neighbour_ids.GetId(i) for i in range(count)])
        distances = np.linalg.norm(points[indices] - query, axis=1)
        if geographic:
            distances = 2 * earth_radius * np.arcsin(np.clip(distances / (2 * earth_radius), 0, 1))
        nearest = float(distances.min())
        max_distance = max(max_distance, nearest)
        if nearest == 0.0:
            filled[row, col] = heights[indices[np.argmin(distances)]]
        else:
            weights = (nearest / distances) ** 2
            filled[row, col] = np.dot(weights / weights.sum(), heights[indices])
    if not np.all(np.isfinite(filled)):
        raise ValueError(message_text("relief.restore_failed", source_locale="en"))
    return filled, max_distance


def _decimate_regular_grid(
    x_values: np.ndarray,
    y_values: np.ndarray,
    z_grid: np.ndarray,
    factor: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Block-average a regular grid by an integer node-block factor."""
    factor = int(factor)
    if factor <= 1:
        return x_values, y_values, z_grid

    ny, nx = z_grid.shape
    ny_trim = (ny // factor) * factor
    nx_trim = (nx // factor) * factor
    if ny_trim // factor < 2 or nx_trim // factor < 2:
        return x_values, y_values, z_grid

    z_decimated = (
        z_grid[:ny_trim, :nx_trim]
        .reshape(ny_trim // factor, factor, nx_trim // factor, factor)
        .mean(axis=(1, 3))
    )
    x_decimated = x_values[:nx_trim].reshape(nx_trim // factor, factor).mean(axis=1)
    y_decimated = y_values[:ny_trim].reshape(ny_trim // factor, factor).mean(axis=1)
    return x_decimated, y_decimated, z_decimated


def read_topography_xyz_content(
    content: str,
    source_name: str = "uploaded_topography.xyz",
    decimation: int = 1,
    *,
    source_only: bool = False,
) -> Dict[str, Any]:
    """
    Parse regular XYZ, Esri ASCII or Surfer ASCII (DSAA) surface grids.

    Expected format is one node per line with at least three numeric columns:
    x y z

    The first two columns may be either projected metric coordinates or
    geographic longitude/latitude. Geographic grids are projected to a single
    UTM CRS inferred from the grid center before they are returned.

    Blank lines and comment lines are ignored. The resulting grid is returned
    in ascending y/x order as plain Python lists so it can be stored in Dash.
    ``source_only=True`` returns full native coordinates without decimation or
    projection; consumers then call ``process_topography_source``. Missing heights
    are retained as nulls, with a cached IDW reconstruction for both mesh branches.
    """
    if content is None:
        raise ValueError(message_text("relief.empty", source_locale="en"))

    converted_content = _convert_asc_grid_to_xyz_content(content)
    source_kind = "esri_ascii" if converted_content != content else "regular_xyz"
    content = converted_content
    surfer_grid = None
    signature = str(content).lstrip("\ufeff \t\r\n")[:4]
    if signature == "DSAA":
        surfer_grid = _read_surfer_ascii_grid(content)
        source_kind = "surfer_ascii"
    elif signature in {"DSBB", "DSRB"}:
        raise ValueError(message_text("relief.unsupported_grd", source_locale="en"))

    rows: List[Tuple[float, float, float]] = []
    skipped_lines = 0
    comment_prefixes = ("#", "!", ";", "//")
    header_text_parts: List[str] = []

    for raw_line in (() if surfer_grid is not None else str(content).splitlines()):
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(comment_prefixes):
            header_text_parts.append(line.lower())
            continue

        parts = line.split()
        if len(parts) < 3 and "," in line:
            parts = [part.strip() for part in line.split(",") if part.strip()]
        if len(parts) < 3:
            skipped_lines += 1
            continue

        try:
            x_value = float(parts[0])
            y_value = float(parts[1])
            z_value = float(parts[2])
        except ValueError:
            skipped_lines += 1
            continue

        if not (np.isfinite(x_value) and np.isfinite(y_value)):
            skipped_lines += 1
            continue
        if not np.isfinite(z_value):
            z_value = np.nan

        rows.append((x_value, y_value, z_value))

    if surfer_grid is not None:
        xs, ys, zs = surfer_grid
        x_array = np.tile(xs, ys.size)
        y_array = np.repeat(ys, xs.size)
        z_array = zs.ravel()
    else:
        if not rows:
            if Path(source_name or "").suffix.lower() == ".grd":
                raise ValueError(message_text("relief.unsupported_grd", source_locale="en"))
            raise ValueError(message_text("relief.xyz_rows", source_locale="en"))
        rows_array = np.asarray(rows, dtype=float)
        x_array = rows_array[:, 0]
        y_array = rows_array[:, 1]
        z_array = rows_array[:, 2]

    x_values = np.unique(x_array)
    y_values = np.unique(y_array)
    if x_values.size < 2 or y_values.size < 2:
        raise ValueError(message_text("relief.xyz_grid", source_locale="en"))

    header_text = " ".join(header_text_parts)
    header_requests_geographic = any(
        token in header_text
        for token in (
            "epsg:4326",
            "epsg 4326",
            "wgs84",
            "wgs 84",
            "lon lat",
            "longitude latitude",
            "lat lon",
            "latitude longitude",
        )
    )
    lonlat_ranges = (
        np.all((x_values >= -180.0) & (x_values <= 180.0))
        and np.all((y_values >= -90.0) & (y_values <= 90.0))
    )
    center_lon_candidate = float(0.5 * (x_values[0] + x_values[-1]))
    center_lat_candidate = float(0.5 * (y_values[0] + y_values[-1]))
    looks_like_geographic = bool(
        lonlat_ranges
        and (
            header_requests_geographic
            or abs(center_lat_candidate) >= 10.0
            or abs(center_lon_candidate) >= 30.0
        )
    )

    def _validate_regular_spacing(values: np.ndarray, axis_name: str) -> float:
        deltas = np.diff(values)
        if deltas.size == 0:
            raise ValueError(message_text("relief.axis_points", source_locale="en", axis=axis_name))
        spacing = float(deltas[0])
        tolerance = max(1e-6, abs(spacing) * 1e-4)
        if np.any(deltas <= 0.0) or not np.allclose(deltas, spacing, rtol=0.0, atol=tolerance):
            raise ValueError(message_text("relief.axis_regular", source_locale="en", axis=axis_name))
        return spacing

    spacing_x = _validate_regular_spacing(x_values, "X")
    spacing_y = _validate_regular_spacing(y_values, "Y")

    nx_nodes = int(x_values.size)
    ny_nodes = int(y_values.size)
    ix = np.searchsorted(x_values, x_array)
    iy = np.searchsorted(y_values, y_array)
    flat_index = iy * nx_nodes + ix
    if np.unique(flat_index).size != flat_index.size:
        raise ValueError(message_text("relief.duplicate_nodes", source_locale="en"))

    z_grid = np.full((ny_nodes, nx_nodes), np.nan, dtype=float)
    z_grid[iy, ix] = z_array

    finite_heights = z_array[np.isfinite(z_array)]
    if finite_heights.size == 0:
        raise ValueError(message_text("relief.missing_heights", source_locale="en"))

    digest = hashlib.sha256()
    digest.update(b"geographic:EPSG:4326" if looks_like_geographic else b"projected:unspecified")
    digest.update(np.asarray([nx_nodes, ny_nodes], dtype="<i8").tobytes())
    for values in (x_values, y_values, z_grid):
        digest.update(np.ascontiguousarray(values, dtype="<f8").tobytes())
    source_meta = {
        "source_name": str(source_name or "uploaded_topography.xyz"),
        "format": "regular_xyz",
        "parser": "read_topography_xyz_content",
        "source_kind": source_kind,
        "coordinate_system": "geographic" if looks_like_geographic else "projected",
        "source_crs": "EPSG:4326" if looks_like_geographic else None,
        "center_lon": center_lon_candidate if looks_like_geographic else None,
        "center_lat": center_lat_candidate if looks_like_geographic else None,
        "rows_count": int(finite_heights.size),
        "skipped_lines_count": int(skipped_lines),
        "nx": nx_nodes,
        "ny": ny_nodes,
        "x_min": float(x_values[0]),
        "x_max": float(x_values[-1]),
        "y_min": float(y_values[0]),
        "y_max": float(y_values[-1]),
        "spacing_x": float(spacing_x),
        "spacing_y": float(spacing_y),
        "z_min": float(np.min(finite_heights)),
        "z_max": float(np.max(finite_heights)),
        "has_bathymetry": bool(np.min(finite_heights) < 0.0),
        "has_relief": bool(np.max(finite_heights) > 0.0),
        "is_regular_grid": True,
        "source_sha256": digest.hexdigest(),
    }
    source = {
        "source_name": source_meta["source_name"],
        "x_values": x_values.tolist(),
        "y_values": y_values.tolist(),
        "z_grid": z_grid.tolist(),
        "meta": source_meta,
    }
    missing_mask = np.isnan(z_grid)
    missing_count = int(missing_mask.sum())
    if missing_count:
        filled, max_distance = _fill_missing_topography_nodes(
            x_values, y_values, z_grid, looks_like_geographic,
        )
        native_grid = z_grid.astype(object)
        native_grid[missing_mask] = None
        source["z_grid"] = native_grid.tolist()
        source["filled_z_grid"] = filled.tolist()
        source_meta.update({
            "filled_nodes_count": missing_count,
            "filled_nodes_fraction": missing_count / z_grid.size,
            "fill_method": "idw_8_p2",
            "fill_max_distance_m": max_distance,
        })
    if source_only:
        return source
    return process_topography_source(source, decimation)


def process_topography_source(source: Dict[str, Any], decimation: int = 1) -> Dict[str, Any]:
    """Derive the legacy effective grid, averaging native nodes before projection.

    The source contains full native axes/Z and is never modified. ``content_sha256``
    remains the legacy effective-grid hash; ``source_sha256`` identifies the source.
    """
    source_meta = source["meta"]
    source_name = source["source_name"]
    x_values = np.array(source["x_values"], dtype=float, copy=True)
    y_values = np.array(source["y_values"], dtype=float, copy=True)
    z_grid = np.array(source.get("filled_z_grid", source["z_grid"]), dtype=float, copy=True)
    spacing_x = source_meta["spacing_x"]
    spacing_y = source_meta["spacing_y"]
    looks_like_geographic = source_meta["coordinate_system"] == "geographic"
    center_lon_candidate = source_meta["center_lon"]
    center_lat_candidate = source_meta["center_lat"]
    decimation_factor = max(1, int(decimation)) if decimation else 1
    if decimation_factor > 1:
        x_values, y_values, z_grid = _decimate_regular_grid(
            x_values, y_values, z_grid, decimation_factor
        )
        spacing_x = float(np.median(np.diff(x_values)))
        spacing_y = float(np.median(np.diff(y_values)))

    original_x_values = x_values
    original_y_values = y_values
    coordinate_system = "projected"
    projection_method = "input_projected"
    model_epsg = None
    center_lon = None
    center_lat = None
    center_east = None
    center_north = None

    if looks_like_geographic:
        coordinate_system = "geographic"
        center_lon = center_lon_candidate
        center_lat = center_lat_candidate
        model_epsg = _epsg_from_latlon(center_lat, center_lon)
        if CRS is not None and Transformer is not None:
            try:
                transformer = Transformer.from_crs(
                    CRS.from_epsg(4326),
                    CRS.from_user_input(int(model_epsg)),
                    always_xy=True,
                )
                projected_x, _ = transformer.transform(
                    x_values,
                    np.full(x_values.shape, center_lat, dtype=float),
                )
                _, projected_y = transformer.transform(
                    np.full(y_values.shape, center_lon, dtype=float),
                    y_values,
                )
                center_east, center_north = transformer.transform(center_lon, center_lat)
                x_values = np.asarray(projected_x, dtype=float)
                y_values = np.asarray(projected_y, dtype=float)
                projection_method = "utm"
            except (ValueError, RuntimeError) as error:
                logger.warning("Topography geographic projection failed, using local approximation: %s", error)
                projection_method = "approx"
        else:
            projection_method = "approx"

        if projection_method == "approx":
            earth_radius = 6_371_000.0
            x_values = (
                earth_radius
                * np.deg2rad(original_x_values - center_lon)
                * np.cos(np.deg2rad(center_lat))
            )
            y_values = earth_radius * np.deg2rad(original_y_values - center_lat)
            center_east = 0.0
            center_north = 0.0

        if not np.all(np.diff(x_values) > 0.0) or not np.all(np.diff(y_values) > 0.0):
            raise ValueError(message_text("relief.projected_axes", source_locale="en"))
        spacing_x = float(np.median(np.diff(x_values)))
        spacing_y = float(np.median(np.diff(y_values)))

    meta = {
        "source_name": str(source_name or "uploaded_topography.xyz"),
        "format": "regular_xyz",
        "coordinate_system": coordinate_system,
        "projection_method": projection_method,
        "model_epsg": model_epsg,
        "center_lon": center_lon,
        "center_lat": center_lat,
        "center_east": None if center_east is None else float(center_east),
        "center_north": None if center_north is None else float(center_north),
        "rows_count": source_meta["rows_count"],
        "skipped_lines_count": source_meta["skipped_lines_count"],
        "nx": int(x_values.size),
        "ny": int(y_values.size),
        "x_min": float(x_values[0]),
        "x_max": float(x_values[-1]),
        "y_min": float(y_values[0]),
        "y_max": float(y_values[-1]),
        "z_min": source_meta["z_min"],
        "z_max": source_meta["z_max"],
        "spacing_x": float(spacing_x),
        "spacing_y": float(spacing_y),
        "input_x_min": float(original_x_values[0]),
        "input_x_max": float(original_x_values[-1]),
        "input_y_min": float(original_y_values[0]),
        "input_y_max": float(original_y_values[-1]),
        "input_spacing_x": float(np.median(np.diff(original_x_values))),
        "input_spacing_y": float(np.median(np.diff(original_y_values))),
        "has_bathymetry": source_meta["has_bathymetry"],
        "has_relief": source_meta["has_relief"],
        "is_regular_grid": True,
        "decimation_factor": int(decimation_factor),
    }
    if source_meta.get("filled_nodes_count"):
        for key in ("filled_nodes_count", "filled_nodes_fraction", "fill_method", "fill_max_distance_m"):
            meta[key] = source_meta[key]
    if source_meta.get("source_kind") == "surfer_ascii":
        meta["source_kind"] = "surfer_ascii"
    digest = hashlib.sha256()
    for values in (original_x_values, original_y_values, z_grid):
        digest.update(np.ascontiguousarray(values, dtype="<f8").tobytes())
    meta["content_sha256"] = digest.hexdigest()
    meta["source_sha256"] = source_meta["source_sha256"]

    return {
        "source_name": meta["source_name"],
        "x_values": x_values.tolist(),
        "y_values": y_values.tolist(),
        "z_grid": z_grid.tolist(),
        "meta": meta,
    }


def _parse_edi_angle(value: Optional[str]) -> Optional[float]:
    if value is None:
        return None

    text = str(value).strip().replace('"', "")
    if not text:
        return None

    direction_sign = 1.0
    upper = text.upper()
    if upper.endswith("N") or upper.endswith("E"):
        text = text[:-1].strip()
    elif upper.endswith("S") or upper.endswith("W"):
        direction_sign = -1.0
        text = text[:-1].strip()

    if ":" in text:
        parts = [part for part in text.split(":") if part]
        if not parts:
            return None
        sign = -1.0 if parts[0].strip().startswith("-") else 1.0
        try:
            deg = abs(float(parts[0]))
            minutes = float(parts[1]) if len(parts) > 1 else 0.0
            seconds = float(parts[2]) if len(parts) > 2 else 0.0
            return direction_sign * sign * (deg + minutes / 60.0 + seconds / 3600.0)
        except ValueError:
            return None

    try:
        return direction_sign * float(text)
    except ValueError:
        return None


def _parse_edi_float(value: Optional[str]) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip().replace('"', "")
    if not text:
        return None
    try:
        return float(text.replace("D", "E").replace("d", "e"))
    except ValueError:
        return None


def _normalize_wave_sign(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip().replace('"', "").replace(" ", "").lower()
    if not text:
        return None
    if text in {"+", "exp(+i\\omegat)", "exp(+i\\omegat)", "exp(+iωt)"}:
        return "+"
    if text in {"-", "exp(-i\\omegat)", "exp(-i\\omegat)", "exp(-iωt)"}:
        return "-"
    if "exp(" in text and ")" in text:
        inner = text[text.find("(") + 1 : text.find(")")]
        if inner.startswith("+"):
            return "+"
        if inner.startswith("-"):
            return "-"
    if "+" in text and "omega" in text.lower():
        return "+"
    if "-" in text and "omega" in text.lower():
        return "-"
    if text.startswith("+"):
        return "+"
    if text.startswith("-"):
        return "-"
    return None


def _extract_edi_sign_convention(lines: List[str]) -> Optional[str]:
    patterns = (
        re.compile(r"^\s*SIGNCONVENTION\s*=\s*(?P<value>.+?)\s*$", re.IGNORECASE),
        re.compile(
            r"^\s*transfer_function\.sign_convention\s*=\s*(?P<value>.+?)\s*$",
            re.IGNORECASE,
        ),
    )
    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        for pattern in patterns:
            match = pattern.match(line)
            if match:
                normalized = _normalize_wave_sign(match.group("value"))
                if normalized is not None:
                    return normalized
    return None


def _phase_angle_360_deg(real: float, imag: float) -> float:
    return float(np.degrees(np.arctan2(float(imag), float(real))) % 360.0)


def _angular_distance_deg(first: float, second: float) -> float:
    diff = abs(float(first) - float(second)) % 360.0
    return float(min(diff, 360.0 - diff))


def _distance_to_phase_arc_deg(angle: float, start: float, end: float) -> float:
    normalized_angle = float(angle) % 360.0
    normalized_start = float(start) % 360.0
    normalized_end = float(end) % 360.0

    if normalized_start <= normalized_end:
        if normalized_start <= normalized_angle <= normalized_end:
            return 0.0
    else:
        if normalized_angle >= normalized_start or normalized_angle <= normalized_end:
            return 0.0

    return min(
        _angular_distance_deg(normalized_angle, normalized_start),
        _angular_distance_deg(normalized_angle, normalized_end),
    )


def _infer_wave_sign_from_impedance_stations(stations: List[StationData]) -> Optional[str]:
    minus_score = 0.0
    plus_score = 0.0
    sample_count = 0

    component_intervals = (
        ("zxy", (270.0, 360.0), (0.0, 90.0)),
        ("zyx", (90.0, 180.0), (180.0, 270.0)),
    )

    for station in stations:
        for freq_data in station.frequencies:
            for component_name, minus_interval, plus_interval in component_intervals:
                component = getattr(freq_data, component_name, None)
                if component is None:
                    continue
                try:
                    real_value = float(component.real)
                    imag_value = float(component.imag)
                except (TypeError, ValueError):
                    continue
                if not np.isfinite(real_value) or not np.isfinite(imag_value):
                    continue
                if np.hypot(real_value, imag_value) <= 0.0:
                    continue

                phase = _phase_angle_360_deg(real_value, imag_value)
                minus_score += _distance_to_phase_arc_deg(
                    phase, minus_interval[0], minus_interval[1]
                )
                plus_score += _distance_to_phase_arc_deg(
                    phase, plus_interval[0], plus_interval[1]
                )
                sample_count += 1

    if sample_count == 0:
        return None

    mean_minus = minus_score / sample_count
    mean_plus = plus_score / sample_count
    if min(mean_minus, mean_plus) > 45.0:
        return None
    if abs(mean_minus - mean_plus) < 5.0:
        return None
    return "-" if mean_minus < mean_plus else "+"


def _collect_key_values_from_section(lines: List[str], section: str) -> Dict[str, str]:
    section_tag = f">{section}".upper()
    in_section = False
    result: Dict[str, str] = {}

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue

        if not in_section:
            if line.upper().startswith(section_tag):
                in_section = True
            continue

        if line.startswith(">"):
            break

        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip().lower()
        value = value.strip().strip('"')
        result[key] = value

    return result


def _collect_json_style_block(lines: List[str], block_name: str) -> Dict[str, str]:
    block_start = re.compile(rf'^"{re.escape(block_name)}"\s*:\s*\{{\s*$', re.IGNORECASE)
    key_value = re.compile(r'^"(?P<key>[^"]+)"\s*:\s*(?P<value>.+?)\s*,?\s*$')

    result: Dict[str, str] = {}
    in_block = False
    brace_level = 0

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue

        if not in_block:
            if block_start.match(line):
                in_block = True
                brace_level = 1
            continue

        brace_level += line.count("{")
        brace_level -= line.count("}")
        if brace_level <= 0:
            break

        match = key_value.match(line)
        if not match:
            continue

        key = match.group("key").strip().lower()
        value = match.group("value").strip().rstrip(",")
        if value.startswith('"') and value.endswith('"'):
            value = value[1:-1]
        result[key] = value

    return result


def _extract_edi_data_blocks(lines: List[str]) -> Dict[str, np.ndarray]:
    data_blocks: Dict[str, List[float]] = {}
    current_key: Optional[str] = None

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue

        if line.startswith(">"):
            if line.startswith(">!"):
                current_key = None
                continue
            header = line[1:].strip()
            if not header:
                current_key = None
                continue
            current_key = header.split()[0].lower()
            data_blocks.setdefault(current_key, [])
            continue

        if current_key is None:
            continue

        line_no_comment = line.split("//", 1)[0].strip()
        if not line_no_comment:
            continue

        for token in re.split(r"\s+", line_no_comment):
            if not token:
                continue
            try:
                value = float(token.replace("D", "E").replace("d", "e"))
            except ValueError:
                continue
            data_blocks[current_key].append(value)

    return {key: np.asarray(values, dtype=float) for key, values in data_blocks.items()}


def _clean_edi_values(values: np.ndarray, empty_value: Optional[float]) -> np.ndarray:
    out = np.asarray(values, dtype=float).copy()
    mask = ~np.isfinite(out)
    if empty_value is not None:
        mask |= np.isclose(out, empty_value, rtol=1e-12, atol=1e-12)
    out[mask] = np.nan
    return out


def _first_existing_block(
    data_blocks: Dict[str, np.ndarray], keys: List[str]
) -> Optional[np.ndarray]:
    for key in keys:
        if key in data_blocks:
            return data_blocks[key]
    return None


def _attach_component(
    station: StationData,
    periods: np.ndarray,
    real: np.ndarray,
    imag: np.ndarray,
    var: Optional[np.ndarray],
    component_attr: str,
    component_enum: Component,
):
    freq_map: Dict[float, FrequencyData] = {
        freq_data.period: freq_data for freq_data in station.frequencies
    }

    n_values = min(periods.size, real.size, imag.size)
    if var is not None:
        n_values = min(n_values, var.size)

    for idx in range(n_values):
        period = float(periods[idx])
        real_value = float(real[idx])
        imag_value = float(imag[idx])

        if not (np.isfinite(period) and period > 0.0):
            continue
        if not (np.isfinite(real_value) and np.isfinite(imag_value)):
            continue

        if var is not None and idx < var.size and np.isfinite(var[idx]):
            error_value = float(np.sqrt(abs(var[idx])))
        else:
            error_value = 0.0

        freq_data = freq_map.get(period)
        if freq_data is None:
            freq_data = FrequencyData(period=period)
            station.frequencies.append(freq_data)
            freq_map[period] = freq_data

        setattr(
            freq_data,
            component_attr,
            ComponentData(
                period=period,
                component=component_enum,
                real=real_value,
                imag=imag_value,
                error=error_value,
            ),
        )


def _read_edi_lines(lines: List[str], source_name: str) -> MTDataset:
    header = _collect_key_values_from_section(lines, "head")
    define_meas = _collect_key_values_from_section(lines, "=definemeas")
    remote_header = _collect_json_style_block(lines, "RH")
    data_blocks = _extract_edi_data_blocks(lines)

    empty_value = _parse_edi_float(header.get("empty"))

    freq_block = _first_existing_block(data_blocks, ["freq"])
    frequencies = _clean_edi_values(
        freq_block if freq_block is not None else np.array([]),
        empty_value,
    )
    if frequencies.size == 0:
        periods_block = _first_existing_block(data_blocks, ["period", "per"])
        if periods_block is not None:
            periods_from_file = _clean_edi_values(periods_block, empty_value)
            periods_from_file = periods_from_file[
                np.isfinite(periods_from_file) & (periods_from_file > 0.0)
            ]
            if periods_from_file.size > 0:
                frequencies = 1.0 / periods_from_file

    frequencies = frequencies[np.isfinite(frequencies) & (frequencies > 0.0)]
    periods = 1.0 / frequencies

    station_name = (
        header.get("dataid")
        or define_meas.get("refloc")
        or Path(source_name).stem
    ).strip()

    lat = _parse_edi_angle(header.get("lat"))
    if lat is None:
        lat = _parse_edi_angle(define_meas.get("reflat"))
    lon = _parse_edi_angle(header.get("long") or header.get("lon"))
    if lon is None:
        lon = _parse_edi_angle(define_meas.get("reflong"))
    elev = _parse_edi_float(header.get("elev"))
    if elev is None:
        elev = _parse_edi_float(define_meas.get("refelev"))

    station = StationData(
        name=station_name,
        lat=float(lat) if lat is not None else 0.0,
        lon=float(lon) if lon is not None else 0.0,
        x=float(lon) if lon is not None else 0.0,
        y=float(lat) if lat is not None else 0.0,
        z=float(elev) if elev is not None else 0.0,
        source_name=str(source_name),
        remote_name=str(remote_header.get("filename", "")).strip(),
        remote_lat=_parse_edi_angle(remote_header.get("latitude")),
        remote_lon=_parse_edi_angle(remote_header.get("longitude")),
        remote_elevation=_parse_edi_float(remote_header.get("elevation")),
    )

    if periods.size == 0:
        logger.warning("No frequencies found in EDI: %s", source_name)
    else:
        component_map = {
            "zxx": ("zxx", Component.ZXX),
            "zxy": ("zxy", Component.ZXY),
            "zyx": ("zyx", Component.ZYX),
            "zyy": ("zyy", Component.ZYY),
            "tx": ("tx", Component.TX),
            "ty": ("ty", Component.TY),
            "mxx": ("mxx", Component.MXX),
            "mxy": ("mxy", Component.MXY),
            "myx": ("myx", Component.MYX),
            "myy": ("myy", Component.MYY),
        }

        for key, key_def in _EDI_COMPONENT_KEYS.items():
            real_values = _first_existing_block(data_blocks, key_def["real"])
            imag_values = _first_existing_block(data_blocks, key_def["imag"])
            if real_values is None or imag_values is None:
                continue

            real_values = _clean_edi_values(real_values, empty_value)
            imag_values = _clean_edi_values(imag_values, empty_value)
            var_values = _first_existing_block(data_blocks, key_def["var"])
            if var_values is not None:
                var_values = _clean_edi_values(var_values, empty_value)

            attr_name, component_enum = component_map[key]
            _attach_component(
                station=station,
                periods=periods,
                real=real_values,
                imag=imag_values,
                var=var_values,
                component_attr=attr_name,
                component_enum=component_enum,
            )

    station.frequencies.sort(key=lambda item: item.period)

    dataset = MTDataset(stations=[station])
    dataset.metadata["source_file"] = str(source_name)
    dataset.metadata["format"] = "edi"
    sign_convention = _extract_edi_sign_convention(lines)
    sign_source = "header"
    if sign_convention is None:
        sign_convention = _infer_wave_sign_from_impedance_stations(dataset.stations)
        sign_source = "inferred_from_impedance"
    if sign_convention is None:
        sign_convention = "+"
        sign_source = "default"
    dataset.metadata["wave_sign_impedance"] = sign_convention
    dataset.metadata["wave_sign_tipper"] = sign_convention
    dataset.metadata["wave_sign_magnetic"] = sign_convention
    dataset.metadata["wave_sign_impedance_source"] = sign_source
    dataset.metadata["wave_sign_tipper_source"] = sign_source
    dataset.metadata["wave_sign_magnetic_source"] = sign_source
    return dataset


def read_edi_content(content: str, source_name: str = "uploaded.edi") -> MTDataset:
    lines = content.splitlines()
    return _read_edi_lines(lines, source_name=source_name)


def read_edi_file(filepath: str) -> MTDataset:
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(f"EDI file not found: {filepath}")

    with path.open("r", encoding="utf-8", errors="ignore") as file:
        lines = file.readlines()

    return _read_edi_lines(lines, source_name=str(path))


def read_edi_folder(folder_path: str) -> MTDataset:
    folder = Path(folder_path)
    if not folder.exists():
        raise FileNotFoundError(f"EDI folder not found: {folder_path}")
    if not folder.is_dir():
        raise NotADirectoryError(f"Not a directory: {folder_path}")

    file_list = sorted(
        [item for item in folder.iterdir() if item.is_file() and item.suffix.lower() == ".edi"]
    )
    dataset = MTDataset()

    for edi_file in file_list:
        try:
            single_dataset = read_edi_file(str(edi_file))
        except (OSError, ValueError):
            logger.exception("Failed to read EDI: %s", edi_file)
            continue
        dataset.stations.extend(single_dataset.stations)

    dataset.stations.sort(key=lambda station: station.x)
    dataset.metadata["source_dir"] = str(folder)
    dataset.metadata["format"] = "edi"
    return dataset


def _project_latlon_to_local_xy_m(
    stations: List[StationData],
) -> Tuple[np.ndarray, np.ndarray, float, float]:
    """
    Project station latitude/longitude to local metric XY.

    Uses an equirectangular approximation around the centroid, which is
    sufficient for local/regional MT arrays.
    """
    projected = project_stations_to_model_xy_m(stations=stations)
    return (
        projected["x"],
        projected["y"],
        projected["center_lat"],
        projected["center_lon"],
    )


def _valid_latlon_mask(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    mask = np.isfinite(lat) & np.isfinite(lon)
    mask &= (lat >= -90.0) & (lat <= 90.0)
    mask &= (lon >= -180.0) & (lon <= 180.0)
    return mask


def _meaningful_latlon_mask(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    mask = _valid_latlon_mask(lat, lon)
    mask &= ~((np.abs(lat) < 1e-12) & (np.abs(lon) < 1e-12))
    return mask


def _utm_zone_from_lon(lon: float) -> int:
    zone = int(np.floor((float(lon) + 180.0) / 6.0) + 1)
    return int(np.clip(zone, 1, 60))


def _epsg_from_latlon(lat: float, lon: float) -> int:
    zone = _utm_zone_from_lon(lon)
    if float(lat) >= 0:
        return 32600 + zone
    return 32700 + zone


def project_stations_to_model_xy_m(
    stations: List[StationData],
    model_epsg: Optional[int] = None,
    local_origin_east: Optional[float] = None,
    local_origin_north: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Project station coordinates into a single projected CRS for metric modeling.

    Strategy:
    - Infer one UTM EPSG from the median station location if `model_epsg` is not provided.
    - If stations span multiple UTM zones, keep one EPSG for all points (center zone)
      and report a warning in metadata.
    - Return relative model coordinates centered to the median projected coordinates
      unless an explicit local origin is provided.
    """
    if not stations:
        return {
            "x": np.array([], dtype=float),
            "y": np.array([], dtype=float),
            "east": np.array([], dtype=float),
            "north": np.array([], dtype=float),
            "valid_mask": np.array([], dtype=bool),
            "center_lat": 0.0,
            "center_lon": 0.0,
            "center_east": 0.0,
            "center_north": 0.0,
            "model_epsg": model_epsg,
            "mixed_zones": False,
            "zone_counts": {},
            "warning": "",
            "method": "none",
            "valid_count": 0,
            "total_count": 0,
        }

    lat_all = np.array([station.lat for station in stations], dtype=float)
    lon_all = np.array([station.lon for station in stations], dtype=float)
    valid_mask = _valid_latlon_mask(lat_all, lon_all)
    lat = lat_all[valid_mask]
    lon = lon_all[valid_mask]

    if lat.size == 0:
        raise ValueError("No valid latitude/longitude values for projection")

    center_lat = float(0.5 * (np.nanmin(lat) + np.nanmax(lat)))
    center_lon = float(0.5 * (np.nanmin(lon) + np.nanmax(lon)))

    per_station_epsg = np.array(
        [_epsg_from_latlon(lat_val, lon_val) for lat_val, lon_val in zip(lat, lon)],
        dtype=int,
    )
    unique_epsg, counts = np.unique(per_station_epsg, return_counts=True)
    zone_counts = {int(epsg): int(count) for epsg, count in zip(unique_epsg, counts)}
    mixed_zones = unique_epsg.size > 1

    if model_epsg is None:
        model_epsg = _epsg_from_latlon(center_lat, center_lon)

    warning_parts = []
    if mixed_zones:
        warning_parts.append(
            message("builder.projection_mixed_zones", zones=str(sorted(zone_counts)),
                    epsg=int(model_epsg))
        )

    method = "utm"
    x_rel: np.ndarray
    y_rel: np.ndarray
    east: np.ndarray
    north: np.ndarray
    center_east: float
    center_north: float

    def _optional_finite_float(value: Optional[float]) -> Optional[float]:
        if value is None:
            return None
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return None
        if not np.isfinite(parsed):
            return None
        return parsed

    requested_origin_east = _optional_finite_float(local_origin_east)
    requested_origin_north = _optional_finite_float(local_origin_north)

    if CRS is not None and Transformer is not None:
        try:
            src_crs = CRS.from_epsg(4326)
            dst_crs = CRS.from_user_input(int(model_epsg))
            transformer = Transformer.from_crs(src_crs, dst_crs, always_xy=True)
            east, north = transformer.transform(lon, lat)
            east = np.asarray(east, dtype=float)
            north = np.asarray(north, dtype=float)

            default_center_east = float(
                np.round(0.5 * (np.nanmin(east) + np.nanmax(east)))
            )
            default_center_north = float(
                np.round(0.5 * (np.nanmin(north) + np.nanmax(north)))
            )
            center_east = (
                requested_origin_east if requested_origin_east is not None else default_center_east
            )
            center_north = (
                requested_origin_north
                if requested_origin_north is not None
                else default_center_north
            )
            x_rel = east - center_east
            y_rel = north - center_north

            # Keep geographic center synchronized with selected projected origin.
            try:
                inverse_transformer = Transformer.from_crs(dst_crs, src_crs, always_xy=True)
                center_lon_calc, center_lat_calc = inverse_transformer.transform(
                    center_east, center_north
                )
                if np.isfinite(center_lon_calc) and np.isfinite(center_lat_calc):
                    center_lon = float(center_lon_calc)
                    center_lat = float(center_lat_calc)
            except (ValueError, RuntimeError) as error:
                warning_parts.append(message("builder.projection_inverse_error", error=error))
        except (ValueError, RuntimeError) as error:
            method = "approx"
            warning_parts.append(message("builder.projection_utm_error", error=error))
            earth_radius = 6_371_000.0
            east = earth_radius * np.deg2rad(lon - center_lon) * np.cos(np.deg2rad(center_lat))
            north = earth_radius * np.deg2rad(lat - center_lat)
            east = np.asarray(east, dtype=float)
            north = np.asarray(north, dtype=float)
            default_center_east = float(
                np.round(0.5 * (np.nanmin(east) + np.nanmax(east)))
            )
            default_center_north = float(
                np.round(0.5 * (np.nanmin(north) + np.nanmax(north)))
            )
            center_east = (
                requested_origin_east if requested_origin_east is not None else default_center_east
            )
            center_north = (
                requested_origin_north
                if requested_origin_north is not None
                else default_center_north
            )
            x_rel = east - center_east
            y_rel = north - center_north
            if requested_origin_east is not None or requested_origin_north is not None:
                warning_parts.append(
                    message("builder.projection_origin_approx")
                )
    else:
        method = "approx"
        warning_parts.append(message("builder.projection_pyproj_missing"))
        earth_radius = 6_371_000.0
        east = earth_radius * np.deg2rad(lon - center_lon) * np.cos(np.deg2rad(center_lat))
        north = earth_radius * np.deg2rad(lat - center_lat)
        east = np.asarray(east, dtype=float)
        north = np.asarray(north, dtype=float)
        default_center_east = float(
            np.round(0.5 * (np.nanmin(east) + np.nanmax(east)))
        )
        default_center_north = float(
            np.round(0.5 * (np.nanmin(north) + np.nanmax(north)))
        )
        center_east = (
            requested_origin_east if requested_origin_east is not None else default_center_east
        )
        center_north = (
            requested_origin_north if requested_origin_north is not None else default_center_north
        )
        x_rel = east - center_east
        y_rel = north - center_north
        if requested_origin_east is not None or requested_origin_north is not None:
            warning_parts.append(
                message("builder.projection_origin_approx")
            )

    warning_source = join_messages(warning_parts, " | ").source
    warning_text = render_message(warning_source, "en")
    if warning_text:
        logger.warning(warning_text)

    return {
        "x": x_rel,
        "y": y_rel,
        "east": east,
        "north": north,
        "valid_mask": valid_mask,
        "center_lat": center_lat,
        "center_lon": center_lon,
        "center_east": center_east,
        "center_north": center_north,
        "model_epsg": int(model_epsg) if model_epsg is not None else None,
        "mixed_zones": bool(mixed_zones),
        "zone_counts": zone_counts,
        "warning": warning_text,
        "warning_source": warning_source,
        "method": method,
        "valid_count": int(lat.size),
        "total_count": int(len(stations)),
    }


def _project_latlon_points_to_model_xy_m(
    lat_values: np.ndarray,
    lon_values: np.ndarray,
    projection: Dict[str, Any],
) -> Dict[str, np.ndarray]:
    lat_arr = np.asarray(lat_values, dtype=float)
    lon_arr = np.asarray(lon_values, dtype=float)
    valid_mask = _valid_latlon_mask(lat_arr, lon_arr)

    x_out = np.full(lat_arr.shape, np.nan, dtype=float)
    y_out = np.full(lat_arr.shape, np.nan, dtype=float)
    if not np.any(valid_mask):
        return {"x": x_out, "y": y_out, "valid_mask": valid_mask}

    center_east = float(projection.get("center_east", 0.0))
    center_north = float(projection.get("center_north", 0.0))
    center_lat = float(projection.get("center_lat", 0.0))
    center_lon = float(projection.get("center_lon", 0.0))
    model_epsg = projection.get("model_epsg")
    method = str(projection.get("method", "utm")).lower()

    lat_valid = lat_arr[valid_mask]
    lon_valid = lon_arr[valid_mask]

    if method == "utm" and model_epsg is not None and CRS is not None and Transformer is not None:
        src_crs = CRS.from_epsg(4326)
        dst_crs = CRS.from_user_input(int(model_epsg))
        transformer = Transformer.from_crs(src_crs, dst_crs, always_xy=True)
        east, north = transformer.transform(lon_valid, lat_valid)
        east = np.asarray(east, dtype=float)
        north = np.asarray(north, dtype=float)
    else:
        earth_radius = 6_371_000.0
        east = earth_radius * np.deg2rad(lon_valid - center_lon) * np.cos(np.deg2rad(center_lat))
        north = earth_radius * np.deg2rad(lat_valid - center_lat)
        east = np.asarray(east, dtype=float)
        north = np.asarray(north, dtype=float)

    x_out[valid_mask] = east - center_east
    y_out[valid_mask] = north - center_north
    return {"x": x_out, "y": y_out, "valid_mask": valid_mask}


def _make_geometric_series(
    count: int,
    first: float,
    factor: float,
) -> np.ndarray:
    if count <= 0:
        return np.array([], dtype=float)
    if first <= 0:
        raise ValueError("first cell size must be > 0")
    if factor <= 0:
        raise ValueError("growth factor must be > 0")

    if abs(factor - 1.0) < 1e-12:
        return np.full(count, first, dtype=float)

    values = [first]
    for _ in range(1, count):
        values.append(values[-1] * factor)
    return np.asarray(values, dtype=float)


def _coerce_geometric_blocks(
    raw_blocks: Any,
    default_count: int,
    default_factor: float,
    min_total_count: int = 0,
) -> List[Dict[str, float]]:
    blocks: List[Dict[str, float]] = []
    if isinstance(raw_blocks, list):
        for item in raw_blocks:
            if not isinstance(item, dict):
                continue
            try:
                count_val = int(item.get("count", 0))
            except (TypeError, ValueError):
                count_val = 0
            try:
                factor_val = float(item.get("factor", default_factor))
            except (TypeError, ValueError):
                factor_val = float(default_factor)
            if not np.isfinite(factor_val) or factor_val <= 0.0:
                factor_val = float(default_factor)
            blocks.append({"count": float(max(0, count_val)), "factor": float(factor_val)})

    if not blocks:
        safe_count = max(0, int(default_count))
        safe_factor = float(default_factor) if np.isfinite(default_factor) and default_factor > 0.0 else 1.1
        blocks = [{"count": float(safe_count), "factor": safe_factor}]

    min_total = max(0, int(min_total_count))
    counts = [max(0, int(block.get("count", 0))) for block in blocks]
    total = sum(counts)
    if total < min_total:
        deficit = min_total - total
        counts[0] += deficit

    normalized: List[Dict[str, float]] = []
    for idx, block in enumerate(blocks):
        try:
            factor_val = float(block.get("factor", default_factor))
        except (TypeError, ValueError):
            factor_val = float(default_factor)
        if not np.isfinite(factor_val) or factor_val <= 0.0:
            factor_val = float(default_factor) if np.isfinite(default_factor) and default_factor > 0.0 else 1.1
        normalized.append({"count": float(max(0, counts[idx])), "factor": float(factor_val)})
    return normalized


def _make_geometric_series_blocks(
    blocks: List[Dict[str, float]],
    first: float,
) -> np.ndarray:
    if first <= 0.0:
        raise ValueError("first cell size must be > 0")

    normalized = _coerce_geometric_blocks(
        raw_blocks=blocks,
        default_count=0,
        default_factor=1.1,
        min_total_count=0,
    )
    series_chunks: List[np.ndarray] = []
    prev_last: Optional[float] = None
    prev_factor: Optional[float] = None

    for block in normalized:
        count = max(0, int(block.get("count", 0)))
        factor = float(block.get("factor", 1.1))
        if not np.isfinite(factor) or factor <= 0.0:
            raise ValueError("growth factor must be > 0")
        if count <= 0:
            continue
        block_first = float(first) if prev_last is None else float(prev_last * prev_factor)  # confirmed rule
        chunk = _make_geometric_series(count=count, first=block_first, factor=factor)
        if chunk.size:
            series_chunks.append(chunk)
            prev_last = float(chunk[-1])
            prev_factor = factor

    if not series_chunks:
        return np.array([], dtype=float)
    return np.concatenate(series_chunks).astype(float)


def _round_positive_monotonic(
    values: np.ndarray,
    decimals: Optional[int] = None,
    sig_figs: Optional[int] = None,
) -> np.ndarray:
    """
    Round values and keep them positive, non-decreasing.

    Pass ``sig_figs`` to round each value to N significant figures (rounding
    granularity scales with the value's magnitude), or ``decimals`` for fixed
    decimal places. Exactly one should be given.
    """
    if values.size == 0:
        return values.astype(float)

    arr = values.astype(float)
    if sig_figs is not None:
        rounded = arr.copy()
        positive = arr > 0
        exponents = np.floor(np.log10(arr[positive]))
        scale = 10.0 ** ((sig_figs - 1) - exponents)
        rounded[positive] = np.round(arr[positive] * scale) / scale
    else:
        rounded = np.around(arr, decimals=int(decimals or 0))

    rounded = np.maximum(rounded, 1.0)

    for index in range(1, rounded.size):
        if rounded[index] < rounded[index - 1]:
            rounded[index] = rounded[index - 1]
    return rounded


def _pick_node_safe_origin_shift(
    station_coords: np.ndarray,
    cell_widths: np.ndarray,
    origin: float,
    reference_cell: float,
) -> Tuple[float, bool]:
    """
    Pick a small origin shift to avoid station-on-node placement.

    Only the mesh origin is moved; station coordinates are untouched.
    """
    coords = np.asarray(station_coords, dtype=float)
    coords = coords[np.isfinite(coords)]
    widths = np.asarray(cell_widths, dtype=float)
    if coords.size == 0 or widths.size == 0:
        return 0.0, False

    ref = float(reference_cell)
    if not np.isfinite(ref) or ref <= 0.0:
        return 0.0, False

    node_offsets = np.concatenate(([0.0], np.cumsum(widths)))
    base_nodes = float(origin) + node_offsets

    def _min_station_node_distance(shift: float) -> float:
        nodes = base_nodes + float(shift)
        dist = np.min(np.abs(coords[:, None] - nodes[None, :]), axis=1)
        return float(np.nanmin(dist))

    initial_score = _min_station_node_distance(0.0)
    best_shift = 0.0
    best_score = initial_score

    # Scan one cell shift cycle and choose the safest node offset.
    for fraction in np.linspace(0.05, 0.95, 19):
        shift = float(fraction * ref)
        score = _min_station_node_distance(shift)
        if score > best_score:
            best_shift = shift
            best_score = score

    tolerance = max(1.0, 0.02 * ref)
    should_shift = initial_score < tolerance and best_score > initial_score + 1e-9
    if should_shift:
        return best_shift, True
    return 0.0, False


def _cell_centers_from_origin(origin: float, cell_widths: np.ndarray) -> np.ndarray:
    widths = np.asarray(cell_widths, dtype=float)
    if widths.ndim != 1 or widths.size == 0:
        return np.array([], dtype=float)
    edges = float(origin) + np.concatenate(([0.0], np.cumsum(widths)))
    return 0.5 * (edges[:-1] + edges[1:])


def _cell_edges_from_origin(origin: float, cell_widths: np.ndarray) -> np.ndarray:
    widths = np.asarray(cell_widths, dtype=float)
    if widths.ndim != 1 or widths.size == 0:
        return np.array([float(origin)], dtype=float)
    return float(origin) + np.concatenate(([0.0], np.cumsum(widths)))


def _cell_index_from_edges(edges: np.ndarray, value: float) -> int:
    edge_arr = np.asarray(edges, dtype=float)
    if edge_arr.ndim != 1 or edge_arr.size < 2:
        raise ValueError("Mesh edges must contain at least two values")
    idx = int(np.searchsorted(edge_arr, float(value), side="right") - 1)
    return int(np.clip(idx, 0, edge_arr.size - 2))


def _center_point_to_mesh_cell(
    east_local: float,
    north_local: float,
    x_edges: np.ndarray,
    y_edges: np.ndarray,
) -> Tuple[float, float, int, int]:
    x_index = _cell_index_from_edges(x_edges, east_local)
    y_index = _cell_index_from_edges(y_edges, north_local)
    east_center = float(0.5 * (x_edges[x_index] + x_edges[x_index + 1]))
    north_center = float(0.5 * (y_edges[y_index] + y_edges[y_index + 1]))
    return east_center, north_center, x_index, y_index


def _topography_station_elevation_from_mesh_column(
    res_column: np.ndarray,
    z_edges: np.ndarray,
    *,
    air_resistivity: float,
    ocean_resistivity: float,
    covariance_mask_column: Optional[np.ndarray] = None,
    water_depth_m: float = 0.0,
    sea_level_depth_m: float = 0.0,
    ocean_bottom: bool = False,
) -> float:
    column = np.asarray(res_column, dtype=float)
    edges = np.asarray(z_edges, dtype=float)
    if column.ndim != 1 or edges.ndim != 1 or edges.size != column.size + 1:
        raise ValueError("Mesh column/elevation shapes are inconsistent")

    mask_column = (
        np.asarray(covariance_mask_column, dtype=int)
        if covariance_mask_column is not None
        else None
    )
    if mask_column is not None and mask_column.shape != column.shape:
        raise ValueError("Mesh covariance-mask/elevation shapes are inconsistent")
    air_mask = (
        mask_column == 0
        if mask_column is not None
        else column >= (0.95 * float(air_resistivity))
    )
    ground_indices = np.where(~air_mask)[0]
    if ground_indices.size:
        z_index = int(np.min(ground_indices))
    else:
        z_index = 0

    if ocean_bottom and float(water_depth_m) > 0.0:
        bottom_depth = float(sea_level_depth_m) + float(water_depth_m)
        edge_index = int(np.searchsorted(edges, bottom_depth, side="left"))
        edge_index = int(np.clip(edge_index, 0, edges.size - 1))
        return float(edges[edge_index] + 0.001)
    if ocean_bottom:
        ocean_mask = (
            mask_column == 9
            if mask_column is not None
            else (column >= 0.9 * float(ocean_resistivity))
            & (column <= 1.1 * float(ocean_resistivity))
        )
        if np.any(ocean_mask):
            return float(edges[int(np.max(np.where(ocean_mask)[0])) + 1] + 0.001)

    return float(edges[z_index] + 0.001)


def _covariance_mask_from_res_model(
    res_model: np.ndarray,
    *,
    air_resistivity: float = 1e12,
    ocean_resistivity: float = 0.3,
) -> np.ndarray:
    res_arr = np.asarray(res_model, dtype=float)
    if res_arr.ndim != 3:
        raise ValueError("res_model must have shape (nz, ny, nx)")

    mask_model = np.ones(res_arr.shape, dtype=int)
    mask_model[res_arr >= 1e8] = 0
    ocean_mask = (res_arr >= 0.9 * float(ocean_resistivity)) & (res_arr <= 1.1 * float(ocean_resistivity))
    mask_model[ocean_mask] = 9
    return mask_model


def _estimate_projected_origin_from_local_station_xy(
    stations: List[StationData],
    projection: Dict[str, Any],
    *,
    station_origin_east: Optional[float] = None,
    station_origin_north: Optional[float] = None,
) -> Optional[Dict[str, float]]:
    x_station = np.asarray([station.x for station in stations], dtype=float)
    y_station = np.asarray([station.y for station in stations], dtype=float)
    local_mask = np.isfinite(x_station) & np.isfinite(y_station)
    if np.count_nonzero(local_mask) < 2:
        return None

    lat_values = np.asarray([station.lat for station in stations], dtype=float)
    lon_values = np.asarray([station.lon for station in stations], dtype=float)
    projected = _project_latlon_points_to_model_xy_m(
        lat_values=lat_values,
        lon_values=lon_values,
        projection=projection,
    )
    projected_x = np.asarray(projected["x"], dtype=float)
    projected_y = np.asarray(projected["y"], dtype=float)
    projected_mask = np.asarray(projected["valid_mask"], dtype=bool)
    combined_mask = (
        local_mask
        & projected_mask
        & np.isfinite(projected_x)
        & np.isfinite(projected_y)
    )
    if np.count_nonzero(combined_mask) < 2:
        return None

    center_east = float(projection.get("center_east", np.nan))
    center_north = float(projection.get("center_north", np.nan))
    if not (np.isfinite(center_east) and np.isfinite(center_north)):
        return None
    origin_east = (
        float(station_origin_east)
        if station_origin_east is not None and np.isfinite(float(station_origin_east))
        else 0.0
    )
    origin_north = (
        float(station_origin_north)
        if station_origin_north is not None and np.isfinite(float(station_origin_north))
        else 0.0
    )

    offset_x = float(np.nanmedian(x_station[combined_mask] - projected_x[combined_mask]))
    offset_y = float(np.nanmedian(y_station[combined_mask] - projected_y[combined_mask]))
    residual_x = (x_station[combined_mask] - projected_x[combined_mask]) - offset_x
    residual_y = (y_station[combined_mask] - projected_y[combined_mask]) - offset_y

    residual_max = 0.0
    if residual_x.size > 0:
        residual_max = max(
            residual_max,
            float(np.nanmax(np.abs(residual_x))),
            float(np.nanmax(np.abs(residual_y))),
        )

    return {
        "center_east": center_east - offset_x + origin_east,
        "center_north": center_north - offset_y + origin_north,
        "offset_x_m": offset_x,
        "offset_y_m": offset_y,
        "residual_max_m": residual_max,
        "matched_station_count": int(np.count_nonzero(combined_mask)),
    }


def _station_xy_reference_frame(
    x_station: np.ndarray,
    y_station: np.ndarray,
    station_xy_mask: np.ndarray,
    projection: Dict[str, Any],
) -> Optional[str]:
    input_x: List[float] = []
    input_y: List[float] = []
    projected_x: List[float] = []
    projected_y: List[float] = []
    absolute_east: List[float] = []
    absolute_north: List[float] = []

    projection_mask = np.asarray(projection.get("valid_mask", np.array([])), dtype=bool)
    projection_x = np.asarray(projection.get("x", np.array([])), dtype=float)
    projection_y = np.asarray(projection.get("y", np.array([])), dtype=float)
    projection_east = np.asarray(projection.get("east", np.array([])), dtype=float)
    projection_north = np.asarray(projection.get("north", np.array([])), dtype=float)

    projection_index = 0
    for station_index in range(int(x_station.size)):
        has_xy = station_index < station_xy_mask.size and bool(station_xy_mask[station_index])
        has_projection = station_index < projection_mask.size and bool(projection_mask[station_index])
        if not has_projection:
            continue
        if projection_index >= projection_x.size or projection_index >= projection_y.size:
            break
        if projection_index >= projection_east.size or projection_index >= projection_north.size:
            break
        if has_xy:
            input_x.append(float(x_station[station_index]))
            input_y.append(float(y_station[station_index]))
            projected_x.append(float(projection_x[projection_index]))
            projected_y.append(float(projection_y[projection_index]))
            absolute_east.append(float(projection_east[projection_index]))
            absolute_north.append(float(projection_north[projection_index]))
        projection_index += 1

    if len(input_x) < 2:
        return None

    input_x_arr = np.asarray(input_x, dtype=float)
    input_y_arr = np.asarray(input_y, dtype=float)
    projected_x_arr = np.asarray(projected_x, dtype=float)
    projected_y_arr = np.asarray(projected_y, dtype=float)
    absolute_east_arr = np.asarray(absolute_east, dtype=float)
    absolute_north_arr = np.asarray(absolute_north, dtype=float)

    local_offset_x = float(np.nanmedian(input_x_arr - projected_x_arr))
    local_offset_y = float(np.nanmedian(input_y_arr - projected_y_arr))
    absolute_offset_x = float(np.nanmedian(input_x_arr - absolute_east_arr))
    absolute_offset_y = float(np.nanmedian(input_y_arr - absolute_north_arr))

    local_score = max(abs(local_offset_x), abs(local_offset_y))
    absolute_score = max(abs(absolute_offset_x), abs(absolute_offset_y))

    if absolute_score + 1e-6 < local_score:
        return "absolute_projected"
    return "local_xy"


def _interpolate_regular_surface_to_grid(
    x_values: np.ndarray,
    y_values: np.ndarray,
    z_grid: np.ndarray,
    query_x: np.ndarray,
    query_y: np.ndarray,
) -> Tuple[np.ndarray, int]:
    x_arr = np.asarray(x_values, dtype=float)
    y_arr = np.asarray(y_values, dtype=float)
    z_arr = np.asarray(z_grid, dtype=float)
    qx = np.asarray(query_x, dtype=float)
    qy = np.asarray(query_y, dtype=float)

    if x_arr.ndim != 1 or y_arr.ndim != 1:
        raise ValueError(message_text("regular.topo_axes_1d", source_locale="en"))
    if x_arr.size < 2 or y_arr.size < 2:
        raise ValueError(message_text("regular.topo_axes_nodes", source_locale="en"))
    if z_arr.shape != (y_arr.size, x_arr.size):
        raise ValueError(message_text("regular.topo_grid_shape", source_locale="en"))
    if not np.all(np.diff(x_arr) > 0.0) or not np.all(np.diff(y_arr) > 0.0):
        raise ValueError(message_text("regular.topo_axes_increasing", source_locale="en"))

    clipped_qx = np.clip(qx, x_arr[0], x_arr[-1])
    clipped_qy = np.clip(qy, y_arr[0], y_arr[-1])
    clipped_cells = int(
        np.count_nonzero(
            (qy[:, None] != clipped_qy[:, None]) | (qx[None, :] != clipped_qx[None, :])
        )
    )

    ix = np.searchsorted(x_arr, clipped_qx, side="right") - 1
    iy = np.searchsorted(y_arr, clipped_qy, side="right") - 1
    ix = np.clip(ix, 0, x_arr.size - 2)
    iy = np.clip(iy, 0, y_arr.size - 2)

    x0 = x_arr[ix]
    x1 = x_arr[ix + 1]
    y0 = y_arr[iy]
    y1 = y_arr[iy + 1]

    wx = np.divide(
        clipped_qx - x0,
        x1 - x0,
        out=np.zeros_like(clipped_qx, dtype=float),
        where=np.abs(x1 - x0) > 0.0,
    )
    wy = np.divide(
        clipped_qy - y0,
        y1 - y0,
        out=np.zeros_like(clipped_qy, dtype=float),
        where=np.abs(y1 - y0) > 0.0,
    )

    ix_grid = np.broadcast_to(ix[None, :], (qy.size, qx.size))
    iy_grid = np.broadcast_to(iy[:, None], (qy.size, qx.size))
    wx_grid = np.broadcast_to(wx[None, :], (qy.size, qx.size))
    wy_grid = np.broadcast_to(wy[:, None], (qy.size, qx.size))

    z00 = z_arr[iy_grid, ix_grid]
    z10 = z_arr[iy_grid, ix_grid + 1]
    z01 = z_arr[iy_grid + 1, ix_grid]
    z11 = z_arr[iy_grid + 1, ix_grid + 1]

    z0 = (1.0 - wx_grid) * z00 + wx_grid * z10
    z1 = (1.0 - wx_grid) * z01 + wx_grid * z11
    return (1.0 - wy_grid) * z0 + wy_grid * z1, clipped_cells


def _prefix_rect(prefix: np.ndarray, y0: int, y1: int, x0: int, x1: int) -> float:
    return float(prefix[y1, x1] - prefix[y0, x1] - prefix[y1, x0] + prefix[y0, x0])


def _aggregate_regular_surface_to_grid(
    x_values: np.ndarray,
    y_values: np.ndarray,
    z_grid: np.ndarray,
    x_edges: np.ndarray,
    y_edges: np.ndarray,
) -> Tuple[np.ndarray, int]:
    x_arr = np.asarray(x_values, dtype=float)
    y_arr = np.asarray(y_values, dtype=float)
    z_arr = np.asarray(z_grid, dtype=float)
    x_edge_arr = np.asarray(x_edges, dtype=float)
    y_edge_arr = np.asarray(y_edges, dtype=float)
    query_x = 0.5 * (x_edge_arr[:-1] + x_edge_arr[1:])
    query_y = 0.5 * (y_edge_arr[:-1] + y_edge_arr[1:])
    sampled, clipped_cells = _interpolate_regular_surface_to_grid(
        x_arr,
        y_arr,
        z_arr,
        query_x,
        query_y,
    )

    finite = np.isfinite(z_arr)
    sums = np.pad(np.where(finite, z_arr, 0.0).cumsum(axis=0).cumsum(axis=1), ((1, 0), (1, 0)))
    counts = np.pad(finite.astype(float).cumsum(axis=0).cumsum(axis=1), ((1, 0), (1, 0)))

    for iy, (y0, y1) in enumerate(zip(y_edge_arr[:-1], y_edge_arr[1:])):
        row0 = int(np.searchsorted(y_arr, max(min(y0, y1), y_arr[0]), side="left"))
        row1 = int(np.searchsorted(y_arr, min(max(y0, y1), y_arr[-1]), side="right"))
        if row1 - row0 < 2:
            continue
        for ix, (x0, x1) in enumerate(zip(x_edge_arr[:-1], x_edge_arr[1:])):
            col0 = int(np.searchsorted(x_arr, max(min(x0, x1), x_arr[0]), side="left"))
            col1 = int(np.searchsorted(x_arr, min(max(x0, x1), x_arr[-1]), side="right"))
            if col1 - col0 < 2:
                continue
            count = _prefix_rect(counts, row0, row1, col0, col1)
            if count >= 4.0:
                sampled[iy, ix] = _prefix_rect(sums, row0, row1, col0, col1) / count

    return sampled, clipped_cells


def _sample_scattered_surfaces_to_grid(
    x_grid: np.ndarray,
    y_grid: np.ndarray,
    value_grids: np.ndarray,
    query_x: np.ndarray,
    query_y: np.ndarray,
    *,
    x_edges: Optional[np.ndarray] = None,
    y_edges: Optional[np.ndarray] = None,
) -> Tuple[np.ndarray, int]:
    """Sample projected surfaces at Regular cell centers with edge continuation."""
    x_points = np.asarray(x_grid, dtype=float).ravel()
    y_points = np.asarray(y_grid, dtype=float).ravel()
    values = np.asarray(value_grids, dtype=float)
    qx = np.asarray(query_x, dtype=float)
    qy = np.asarray(query_y, dtype=float)
    if values.ndim == 2:
        values = values[None, ...]
    if values.ndim != 3 or values.shape[1:] != np.asarray(x_grid).shape:
        raise ValueError("Scattered topography value grids have inconsistent shapes")

    triangulation = mtri.Triangulation(x_points, y_points)
    query_x_grid, query_y_grid = np.meshgrid(qx, qy)
    sampled = np.empty((values.shape[0], qy.size, qx.size), dtype=float)
    outside = None
    for index, value_grid in enumerate(values):
        interpolated = mtri.LinearTriInterpolator(
            triangulation, value_grid.ravel()
        )(query_x_grid, query_y_grid)
        sampled[index] = np.ma.filled(interpolated, np.nan)
        if outside is None:
            outside = np.ma.getmaskarray(interpolated) | ~np.isfinite(sampled[index])

    outside = np.asarray(outside, dtype=bool)
    clipped_cells = int(np.count_nonzero(outside))
    if clipped_cells:
        triangles = np.asarray(triangulation.triangles, dtype=int)
        edges = np.sort(
            np.vstack((triangles[:, :2], triangles[:, 1:], triangles[:, ::2])),
            axis=1,
        )
        unique_edges, counts = np.unique(edges, axis=0, return_counts=True)
        boundary_edges = unique_edges[counts == 1]
        points = np.column_stack((x_points, y_points))
        edge_start = points[boundary_edges[:, 0]]
        edge_delta = points[boundary_edges[:, 1]] - edge_start
        edge_length_squared = np.sum(edge_delta * edge_delta, axis=1)
        outside_points = np.column_stack(
            (query_x_grid[outside], query_y_grid[outside])
        )
        outside_flat = np.flatnonzero(outside)
        flat_sampled = sampled.reshape(values.shape[0], -1)
        flat_values = values.reshape(values.shape[0], -1)

        for start in range(0, outside_points.shape[0], 512):
            query = outside_points[start : start + 512]
            relative = query[:, None, :] - edge_start[None, :, :]
            weight = np.clip(
                np.einsum("qei,ei->qe", relative, edge_delta)
                / edge_length_squared[None, :],
                0.0,
                1.0,
            )
            closest = edge_start[None, :, :] + weight[:, :, None] * edge_delta[None, :, :]
            nearest = np.argmin(
                np.sum((query[:, None, :] - closest) ** 2, axis=2), axis=1
            )
            selected_weight = weight[np.arange(query.shape[0]), nearest]
            selected_edges = boundary_edges[nearest]
            targets = outside_flat[start : start + query.shape[0]]
            flat_sampled[:, targets] = (
                (1.0 - selected_weight)[None, :] * flat_values[:, selected_edges[:, 0]]
                + selected_weight[None, :] * flat_values[:, selected_edges[:, 1]]
            )

    if x_edges is not None and y_edges is not None:
        x_edge_arr = np.asarray(x_edges, dtype=float)
        y_edge_arr = np.asarray(y_edges, dtype=float)
        nx = x_edge_arr.size - 1
        ny = y_edge_arr.size - 1
        inside = (
            (x_points >= x_edge_arr[0])
            & (x_points <= x_edge_arr[-1])
            & (y_points >= y_edge_arr[0])
            & (y_points <= y_edge_arr[-1])
        )
        cell_x = np.searchsorted(x_edge_arr, x_points[inside], side="right") - 1
        cell_y = np.searchsorted(y_edge_arr, y_points[inside], side="right") - 1
        cell_x = np.clip(cell_x, 0, nx - 1)
        cell_y = np.clip(cell_y, 0, ny - 1)
        flat_cells = cell_y * nx + cell_x
        point_counts = np.bincount(flat_cells, minlength=nx * ny)
        aggregate_cells = point_counts >= 4
        for index, value_grid in enumerate(values):
            sums = np.bincount(
                flat_cells,
                weights=value_grid.ravel()[inside],
                minlength=nx * ny,
            )
            sampled_flat = sampled[index].ravel()
            sampled_flat[aggregate_cells] = (
                sums[aggregate_cells] / point_counts[aggregate_cells]
            )

    return sampled, clipped_cells


def _apply_positive_edge_taper(
    surface_grid: np.ndarray,
    taper_cells: Any,
    *,
    pad_count_x: Optional[int] = None,
    pad_count_y: Optional[int] = None,
    sea_level: float = 0.0,
) -> np.ndarray:
    if isinstance(taper_cells, dict):
        counts = {
            side: max(0, int(taper_cells.get(side, 0) or 0))
            for side in ("north", "south", "east", "west")
        }
    else:
        count = max(0, int(taper_cells or 0))
        counts = {side: count for side in ("north", "south", "east", "west")}
    if not any(counts.values()):
        return surface_grid

    grid = np.asarray(surface_grid, dtype=float).copy()
    ny, nx = grid.shape
    max_x = min(nx // 2, int(pad_count_x)) if pad_count_x is not None else nx // 2
    max_y = min(ny // 2, int(pad_count_y)) if pad_count_y is not None else ny // 2
    counts["west"] = min(counts["west"], max_x)
    counts["east"] = min(counts["east"], max_x)
    counts["south"] = min(counts["south"], max_y)
    counts["north"] = min(counts["north"], max_y)

    def _land_mean(values: np.ndarray) -> Optional[float]:
        land = values[values >= sea_level]
        return float(np.mean(land)) if land.size else None

    south = counts["south"]
    if south and south < ny:
        target = _land_mean(grid[south, :])
        if target is not None:
            for index in range(south):
                weight = (south - index) / south
                land = grid[index, :] >= sea_level
                grid[index, land] = (1.0 - weight) * grid[index, land] + weight * target

    north = counts["north"]
    if north and north < ny:
        target = _land_mean(grid[ny - north - 1, :])
        if target is not None:
            for offset in range(north):
                index = ny - north + offset
                weight = (offset + 1) / north
                land = grid[index, :] >= sea_level
                grid[index, land] = (1.0 - weight) * grid[index, land] + weight * target

    west = counts["west"]
    if west and west < nx:
        target = _land_mean(grid[:, west])
        if target is not None:
            for index in range(west):
                weight = (west - index) / west
                land = grid[:, index] >= sea_level
                grid[land, index] = (1.0 - weight) * grid[land, index] + weight * target

    east = counts["east"]
    if east and east < nx:
        target = _land_mean(grid[:, nx - east - 1])
        if target is not None:
            for offset in range(east):
                index = nx - east + offset
                weight = (offset + 1) / east
                land = grid[:, index] >= sea_level
                grid[land, index] = (1.0 - weight) * grid[land, index] + weight * target

    return grid


def _reproject_geographic_surface_axes(
    meta: Dict[str, Any],
    nx: int,
    ny: int,
    target_epsg: Optional[int],
) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """Project a geographic relief grid into the station CRS."""
    if str(meta.get("coordinate_system", "")).lower() != "geographic":
        return None
    if target_epsg is None or CRS is None or Transformer is None:
        return None
    if nx < 2 or ny < 2:
        return None

    try:
        lon_min = float(meta["input_x_min"])
        lon_max = float(meta["input_x_max"])
        lat_min = float(meta["input_y_min"])
        lat_max = float(meta["input_y_max"])
        center_lon = float(meta["center_lon"])
        center_lat = float(meta["center_lat"])
    except (KeyError, TypeError, ValueError):
        return None

    bounds = (lon_min, lon_max, lat_min, lat_max, center_lon, center_lat)
    if not all(np.isfinite(value) for value in bounds):
        return None

    lon_axis = np.linspace(lon_min, lon_max, int(nx))
    lat_axis = np.linspace(lat_min, lat_max, int(ny))
    try:
        transformer = Transformer.from_crs(
            CRS.from_epsg(4326),
            CRS.from_user_input(int(target_epsg)),
            always_xy=True,
        )
        easting_axis, _ = transformer.transform(
            lon_axis, np.full(lon_axis.shape, center_lat, dtype=float)
        )
        _, northing_axis = transformer.transform(
            np.full(lat_axis.shape, center_lon, dtype=float), lat_axis
        )
    except (ValueError, RuntimeError):
        return None

    easting_axis = np.asarray(easting_axis, dtype=float)
    northing_axis = np.asarray(northing_axis, dtype=float)
    if not (
        np.all(np.diff(easting_axis) > 0.0)
        and np.all(np.diff(northing_axis) > 0.0)
    ):
        return None
    return easting_axis, northing_axis


def _reproject_geographic_surface_points(
    meta: Dict[str, Any],
    nx: int,
    ny: int,
    target_epsg: Optional[int],
) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """Project every geographic relief point into the station CRS."""
    if str(meta.get("coordinate_system", "")).lower() != "geographic":
        return None
    if target_epsg is None or CRS is None or Transformer is None:
        return None
    if nx < 2 or ny < 2:
        return None

    try:
        lon_axis = np.linspace(
            float(meta["input_x_min"]), float(meta["input_x_max"]), int(nx)
        )
        lat_axis = np.linspace(
            float(meta["input_y_min"]), float(meta["input_y_max"]), int(ny)
        )
        lon_grid, lat_grid = np.meshgrid(lon_axis, lat_axis)
        transformer = Transformer.from_crs(
            CRS.from_epsg(4326),
            CRS.from_user_input(int(target_epsg)),
            always_xy=True,
        )
        east_grid, north_grid = transformer.transform(lon_grid, lat_grid)
    except (KeyError, TypeError, ValueError, RuntimeError):
        return None

    east_grid = np.asarray(east_grid, dtype=float)
    north_grid = np.asarray(north_grid, dtype=float)
    if not (np.all(np.isfinite(east_grid)) and np.all(np.isfinite(north_grid))):
        return None
    return east_grid, north_grid


def model_local_bounds_to_latlon(
    local_east: np.ndarray,
    local_north: np.ndarray,
    center_east: Any,
    center_north: Any,
    model_epsg: Optional[int],
) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """Inverse-project model-local east/north metres to latitude/longitude."""
    if model_epsg is None or CRS is None or Transformer is None:
        return None
    try:
        center_east_value = float(center_east)
        center_north_value = float(center_north)
    except (TypeError, ValueError):
        return None
    if not (
        np.isfinite(center_east_value) and np.isfinite(center_north_value)
    ):
        return None

    try:
        transformer = Transformer.from_crs(
            CRS.from_user_input(int(model_epsg)),
            CRS.from_epsg(4326),
            always_xy=True,
        )
        absolute_east = np.asarray(local_east, dtype=float) + center_east_value
        absolute_north = np.asarray(local_north, dtype=float) + center_north_value
        lon, lat = transformer.transform(absolute_east, absolute_north)
        lat = np.asarray(lat, dtype=float)
        lon = np.asarray(lon, dtype=float)
    except (TypeError, ValueError, RuntimeError):
        return None
    if not (np.all(np.isfinite(lat)) and np.all(np.isfinite(lon))):
        return None
    return lat, lon


def _topography_display_latlon(
    meta: Dict[str, Any],
    x_values: np.ndarray,
    y_values: np.ndarray,
    x_idx: np.ndarray,
    y_idx: np.ndarray,
    station_epsg: Optional[int],
) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """Return relief-node lat/lon in the CRS the input is believed to use."""
    meta = meta if isinstance(meta, dict) else {}
    x_idx = np.asarray(x_idx, dtype=int)
    y_idx = np.asarray(y_idx, dtype=int)
    if x_idx.size == 0 or y_idx.size == 0:
        return None

    if str(meta.get("coordinate_system", "")).lower() == "geographic":
        try:
            lon_axis = np.linspace(
                float(meta["input_x_min"]),
                float(meta["input_x_max"]),
                int(x_values.size),
            )
            lat_axis = np.linspace(
                float(meta["input_y_min"]),
                float(meta["input_y_max"]),
                int(y_values.size),
            )
        except (KeyError, TypeError, ValueError):
            return None
        lon_grid, lat_grid = np.meshgrid(lon_axis[x_idx], lat_axis[y_idx])
        return lat_grid, lon_grid

    if station_epsg is None or CRS is None or Transformer is None:
        return None
    try:
        transformer = Transformer.from_crs(
            CRS.from_user_input(int(station_epsg)),
            CRS.from_epsg(4326),
            always_xy=True,
        )
        mesh_x, mesh_y = np.meshgrid(
            np.asarray(x_values, dtype=float)[x_idx],
            np.asarray(y_values, dtype=float)[y_idx],
        )
        lon_grid, lat_grid = transformer.transform(mesh_x, mesh_y)
    except (ValueError, RuntimeError):
        return None
    return np.asarray(lat_grid, dtype=float), np.asarray(lon_grid, dtype=float)


def _fit_air_to_relief(
    cells: np.ndarray,
    target: float,
) -> Tuple[np.ndarray, Dict[str, float]]:
    """Trim or extend bottom-up air cells to exactly cover the relief height."""
    arr = np.asarray(cells, dtype=float)
    target = float(target)
    if target <= 0.0:
        return np.array([], dtype=float), {
            "excess_cells_dropped": int(arr.size),
            "autofill_height_m": 0.0,
        }

    out: List[float] = []
    cumulative = 0.0
    dropped = 0
    full = False
    for value in arr.tolist():
        if full:
            dropped += 1
            continue
        remaining = target - cumulative
        if value <= remaining + 1e-9:
            out.append(float(value))
            cumulative += float(value)
            if cumulative >= target - 1e-9:
                full = True
        else:
            out.append(float(remaining))
            cumulative = target
            full = True

    autofill = 0.0
    if cumulative < target - 1e-9:
        autofill = target - cumulative
        out.append(float(autofill))

    return np.asarray(out, dtype=float), {
        "excess_cells_dropped": int(dropped),
        "autofill_height_m": float(autofill),
    }


def _localize_relief_extremes(
    surface_grid: np.ndarray,
    station_iy: np.ndarray,
    station_ix: np.ndarray,
    core_bounds: Tuple[int, int, int, int],
) -> Dict[str, Optional[float]]:
    """Return relief min/max values for station, core, padding and full grid."""
    grid = np.asarray(surface_grid, dtype=float)
    if grid.ndim != 2:
        raise ValueError("surface_grid must be 2D")
    ny, nx = grid.shape
    y0, y1, x0, x1 = core_bounds

    def _min_max(values: np.ndarray) -> Tuple[Optional[float], Optional[float]]:
        finite = np.asarray(values, dtype=float)
        finite = finite[np.isfinite(finite)]
        if finite.size == 0:
            return None, None
        return float(np.min(finite)), float(np.max(finite))

    iy = np.asarray(station_iy, dtype=int)
    ix = np.asarray(station_ix, dtype=int)
    site_values = grid[iy, ix] if iy.size and ix.size else np.array([], dtype=float)
    site_min, site_max = _min_max(site_values)

    core_mask = np.zeros((ny, nx), dtype=bool)
    y_start, y_stop = max(0, int(y0)), min(ny, int(y1))
    x_start, x_stop = max(0, int(x0)), min(nx, int(x1))
    if y_stop > y_start and x_stop > x_start:
        core_mask[y_start:y_stop, x_start:x_stop] = True

    core_min, core_max = _min_max(grid[core_mask])
    pad_min, pad_max = _min_max(grid[~core_mask])
    grid_min, grid_max = _min_max(grid)
    return {
        "site_min": site_min,
        "site_max": site_max,
        "core_min": core_min,
        "core_max": core_max,
        "pad_min": pad_min,
        "pad_max": pad_max,
        "grid_min": grid_min,
        "grid_max": grid_max,
    }


def build_modem_ws_model_from_stations(
    stations: List[StationData],
    core_cell_size_x: float,
    core_cell_size_y: float,
    horizontal_pad_count_x: int,
    horizontal_pad_first_x: float,
    horizontal_pad_factor_x: float,
    horizontal_pad_count_y: int,
    horizontal_pad_first_y: float,
    horizontal_pad_factor_y: float,
    vertical_count: int,
    vertical_first: float,
    vertical_factor: float,
    initial_resistivity: float,
    core_margin_cells: int = 5,
    core_count_x: Optional[int] = None,
    core_count_y: Optional[int] = None,
    core_margin_negative_x: Optional[int] = None,
    core_margin_positive_x: Optional[int] = None,
    core_margin_negative_y: Optional[int] = None,
    core_margin_positive_y: Optional[int] = None,
    local_origin_east: Optional[float] = None,
    local_origin_north: Optional[float] = None,
    horizontal_pad_blocks_x: Optional[List[Dict[str, float]]] = None,
    horizontal_pad_blocks_y: Optional[List[Dict[str, float]]] = None,
    vertical_blocks: Optional[List[Dict[str, float]]] = None,
    topography: Optional[Dict[str, Any]] = None,
    air_resistivity: float = 1e12,
    ocean_resistivity: float = 0.3,
    air_blocks: Optional[List[Dict[str, float]]] = None,
    air_first_cell: Optional[float] = None,
    allocate_res_model: bool = True,
    topography_sampling_mode: str = "adaptive",
    topography_land_taper_cells: Any = 0,
    ocean_mode: str = "sea",
    ocean_fix_threshold: float = 1.0,
) -> Dict[str, Any]:
    """
    Build a regular 3D start model grid for ModEM/WS-like .ws format.

    Horizontal core cells are constant per axis (X/Y can differ), inferred from
    station envelope in local XY meters unless explicit core_count_x/core_count_y
    are provided. Padding cells are geometric and configured independently for
    X and Y axes. Vertical cells are a geometric sequence from top to bottom.

    If ``topography`` is provided it is expected to be a regular XYZ surface
    payload produced by ``read_topography_xyz_content``. The surface is sampled
    onto model cell centers, air layers are added above positive relief, and
    air/ocean resistivities are written into ``res_model``.
    """
    if not stations:
        raise ValueError(message_text("regular.mesh_no_stations", source_locale="en"))
    if core_cell_size_x <= 0:
        raise ValueError(message_text("regular.positive", source_locale="en", field="core_cell_size_x"))
    if core_cell_size_y <= 0:
        raise ValueError(message_text("regular.positive", source_locale="en", field="core_cell_size_y"))
    if initial_resistivity <= 0:
        raise ValueError(message_text("regular.positive", source_locale="en", field="initial_resistivity"))
    if core_margin_cells < 0:
        raise ValueError(message_text("regular.nonnegative", source_locale="en", field="core_margin_cells"))
    if air_resistivity <= 0:
        raise ValueError(message_text("regular.positive", source_locale="en", field="air_resistivity"))
    air_resistivity = max(float(air_resistivity), 1e8)
    if ocean_resistivity <= 0:
        raise ValueError(message_text("regular.positive", source_locale="en", field="ocean_resistivity"))
    ocean_mode_normalized = str(ocean_mode or "sea").strip().lower()
    if ocean_mode_normalized not in {"none", "sea"}:
        raise ValueError(message_text("regular.invalid_ocean_mode", source_locale="en"))
    ocean_fix_threshold = float(ocean_fix_threshold)
    if not 0.0 <= ocean_fix_threshold <= 1.0:
        raise ValueError(message_text("regular.ocean_threshold_range", source_locale="en"))

    # Keep core cell sizes integer-like (meters), matching common ModEM meshes.
    core_cell_size_x = max(1.0, float(np.around(float(core_cell_size_x), decimals=0)))
    core_cell_size_y = max(1.0, float(np.around(float(core_cell_size_y), decimals=0)))

    x_station = np.asarray([station.x for station in stations], dtype=float)
    y_station = np.asarray([station.y for station in stations], dtype=float)
    use_station_xy = (
        np.isfinite(x_station).all()
        and np.isfinite(y_station).all()
        and x_station.size >= 2
        and (
            float(np.ptp(x_station)) > 0.0
            or float(np.ptp(y_station)) > 0.0
        )
    )
    origin_east_override = None
    origin_north_override = None
    if local_origin_east is not None:
        try:
            parsed = float(local_origin_east)
            if np.isfinite(parsed):
                origin_east_override = parsed
        except (TypeError, ValueError):
            origin_east_override = None
    if local_origin_north is not None:
        try:
            parsed = float(local_origin_north)
            if np.isfinite(parsed):
                origin_north_override = parsed
        except (TypeError, ValueError):
            origin_north_override = None

    projection: Dict[str, Any]
    topography_projection = None
    station_origin_east = 0.0
    station_origin_north = 0.0
    if use_station_xy:
        x_center = (
            origin_east_override
            if origin_east_override is not None
            else float(np.round(0.5 * (np.nanmin(x_station) + np.nanmax(x_station))))
        )
        y_center = (
            origin_north_override
            if origin_north_override is not None
            else float(np.round(0.5 * (np.nanmin(y_station) + np.nanmax(y_station))))
        )
        x_local = x_station - x_center
        y_local = y_station - y_center
        station_origin_east = float(x_center)
        station_origin_north = float(y_center)
        projection = {
            "center_east": float(x_center),
            "center_north": float(y_center),
            "center_lat": np.nan,
            "center_lon": np.nan,
            "model_epsg": None,
            "warning": "Using local east/north coordinates without geographic projection",
        }
        lat_values = np.asarray([station.lat for station in stations], dtype=float)
        lon_values = np.asarray([station.lon for station in stations], dtype=float)
        if np.any(_meaningful_latlon_mask(lat_values, lon_values)):
            try:
                geo_projection = project_stations_to_model_xy_m(
                    stations=stations,
                )
                topography_projection = geo_projection
                geo_epsg = geo_projection.get("model_epsg")
                center_lat_value = float(
                    geo_projection.get("center_lat", np.nan)
                )
                center_lon_value = float(
                    geo_projection.get("center_lon", np.nan)
                )
                if geo_epsg is not None and CRS is not None and Transformer is not None:
                    try:
                        inverse_transformer = Transformer.from_crs(
                            CRS.from_user_input(int(geo_epsg)),
                            CRS.from_epsg(4326),
                            always_xy=True,
                        )
                        center_lon_calc, center_lat_calc = inverse_transformer.transform(
                            x_center,
                            y_center,
                        )
                        if np.isfinite(center_lon_calc) and np.isfinite(center_lat_calc):
                            center_lat_value = float(center_lat_calc)
                            center_lon_value = float(center_lon_calc)
                    except (TypeError, ValueError, RuntimeError):
                        pass
                projection.update(
                    {
                        "center_lat": center_lat_value,
                        "center_lon": center_lon_value,
                        "model_epsg": geo_epsg,
                        "warning": geo_projection.get("warning", ""),
                        "warning_source": geo_projection.get("warning_source"),
                    }
                )
            except (TypeError, ValueError, RuntimeError):
                pass
    else:
        projection = project_stations_to_model_xy_m(
            stations=stations,
            local_origin_east=local_origin_east,
            local_origin_north=local_origin_north,
        )
        topography_projection = projection
        x_local = np.asarray(projection["x"], dtype=float)
        y_local = np.asarray(projection["y"], dtype=float)
        station_origin_east = float(projection.get("center_east", 0.0))
        station_origin_north = float(projection.get("center_north", 0.0))

    lat0 = float(projection.get("center_lat", np.nan))
    lon0 = float(projection.get("center_lon", np.nan))
    if x_local.size == 0 or y_local.size == 0:
        raise ValueError(message_text("regular.invalid_projected_stations", source_locale="en"))
    x_min, x_max = float(np.nanmin(x_local)), float(np.nanmax(x_local))
    y_min, y_max = float(np.nanmin(y_local)), float(np.nanmax(y_local))

    core_x_extent = max(x_max - x_min, core_cell_size_x)
    core_y_extent = max(y_max - y_min, core_cell_size_y)
    raw_core_nx = max(1, int(np.ceil(core_x_extent / core_cell_size_x)))
    raw_core_ny = max(1, int(np.ceil(core_y_extent / core_cell_size_y)))

    def _nonnegative_or_default(value: Optional[int], default: int) -> int:
        if value is None:
            return int(default)
        try:
            return max(0, int(value))
        except (TypeError, ValueError):
            return int(default)

    default_margin = int(core_margin_cells)
    margin_x_neg = _nonnegative_or_default(core_margin_negative_x, default_margin)
    margin_x_pos = _nonnegative_or_default(core_margin_positive_x, default_margin)
    margin_y_neg = _nonnegative_or_default(core_margin_negative_y, default_margin)
    margin_y_pos = _nonnegative_or_default(core_margin_positive_y, default_margin)

    auto_core_nx = raw_core_nx + margin_x_neg + margin_x_pos
    auto_core_ny = raw_core_ny + margin_y_neg + margin_y_pos
    if core_count_x is None:
        core_nx = auto_core_nx
    else:
        core_nx = max(1, int(core_count_x))
    if core_count_y is None:
        core_ny = auto_core_ny
    else:
        core_ny = max(1, int(core_count_y))

    # "Base" core is the user-visible core without directional margins.
    base_core_nx = max(1, core_nx - margin_x_neg - margin_x_pos)
    base_core_ny = max(1, core_ny - margin_y_neg - margin_y_pos)

    core_dx = np.full(core_nx, float(core_cell_size_x), dtype=float)
    core_dy = np.full(core_ny, float(core_cell_size_y), dtype=float)

    pad_blocks_x = _coerce_geometric_blocks(
        raw_blocks=horizontal_pad_blocks_x,
        default_count=max(0, int(horizontal_pad_count_x)),
        default_factor=float(horizontal_pad_factor_x),
        min_total_count=0,
    )
    pad_x = _make_geometric_series_blocks(
        blocks=pad_blocks_x,
        first=float(horizontal_pad_first_x),
    )
    pad_x = _round_positive_monotonic(pad_x, sig_figs=3)
    pad_blocks_y = _coerce_geometric_blocks(
        raw_blocks=horizontal_pad_blocks_y,
        default_count=max(0, int(horizontal_pad_count_y)),
        default_factor=float(horizontal_pad_factor_y),
        min_total_count=0,
    )
    pad_y = _make_geometric_series_blocks(
        blocks=pad_blocks_y,
        first=float(horizontal_pad_first_y),
    )
    pad_y = _round_positive_monotonic(pad_y, sig_figs=3)

    dx = np.concatenate([pad_x[::-1], core_dx, pad_x])
    dy = np.concatenate([pad_y[::-1], core_dy, pad_y])
    vertical_blocks_norm = _coerce_geometric_blocks(
        raw_blocks=vertical_blocks,
        default_count=max(1, int(vertical_count)),
        default_factor=float(vertical_factor),
        min_total_count=1,
    )
    vertical_count_effective = int(sum(int(block["count"]) for block in vertical_blocks_norm))
    if vertical_count_effective <= 0:
        raise ValueError(message_text("regular.positive", source_locale="en", field="vertical_count"))
    dz = _make_geometric_series_blocks(
        blocks=vertical_blocks_norm,
        first=float(vertical_first),
    )
    dz = _round_positive_monotonic(dz, decimals=0)

    # Build mesh from local origin (0,0), not from station min/max.
    # This makes model center controllable by median/custom origin.
    x_core_min = -0.5 * (base_core_nx * core_cell_size_x) - margin_x_neg * core_cell_size_x
    y_core_min = -0.5 * (base_core_ny * core_cell_size_y) - margin_y_neg * core_cell_size_y
    origin_x = float(x_core_min - np.sum(pad_x))
    origin_y = float(y_core_min - np.sum(pad_y))
    shift_x, shifted_x = _pick_node_safe_origin_shift(
        station_coords=x_local,
        cell_widths=dx,
        origin=origin_x,
        reference_cell=core_cell_size_x,
    )
    shift_y, shifted_y = _pick_node_safe_origin_shift(
        station_coords=y_local,
        cell_widths=dy,
        origin=origin_y,
        reference_cell=core_cell_size_y,
    )
    origin_x += shift_x
    origin_y += shift_y
    origin_z = 0.0

    topography_active = False
    topography_source_name = ""
    topography_surface_min = None
    topography_surface_max = None
    topography_clipped_cells = 0
    topography_air_layers = 0
    topography_air_layer_thickness = 0.0
    topography_reference_elevation = 0.0
    topography_reference_depth = 0.0
    model_top_elevation = 0.0
    sea_level_depth = 0.0
    topography_surface_grid = None
    topography_water_depth_grid = None
    topography_negative_node_count = 0
    ocean_extrapolated_model_cells = 0
    wet_station_names: List[str] = []
    topography_center_east = float(projection.get("center_east", 0.0))
    topography_center_north = float(projection.get("center_north", 0.0))
    topography_alignment_residual = 0.0
    topography_coordinate_system = ""
    topography_input_epsg = None
    topography_projected_with_epsg = None
    relief_extremes: Dict[str, Optional[float]] = {}
    topography_air_budget = {
        "excess_cells_dropped": 0,
        "autofill_height_m": 0.0,
        "overshoot_height_m": 0.0,
    }
    max_adjacent_relief_step = 0.0
    max_core_adjacent_relief_step = 0.0
    topography_air_top_cell = 0.0

    if topography is not None:
        topography_source_name = str(topography.get("source_name", "topography.xyz"))
        surface_x = np.asarray(topography.get("x_values", []), dtype=float)
        surface_y = np.asarray(topography.get("y_values", []), dtype=float)
        surface_z = np.asarray(topography.get("z_grid", []), dtype=float)
        if surface_x.size < 2 or surface_y.size < 2:
            raise ValueError(message_text("regular.topo_too_small", source_locale="en"))
        if surface_z.shape != (surface_y.size, surface_x.size):
            raise ValueError(message_text("regular.topo_grid_shape", source_locale="en"))

        topography_meta = topography.get("meta", {})
        if not isinstance(topography_meta, dict):
            topography_meta = {}
        topography_coordinate_system = str(
            topography_meta.get("coordinate_system", "")
        )
        topography_input_epsg = topography_meta.get("model_epsg")
        station_epsg = (
            topography_projection.get("model_epsg")
            if topography_projection is not None
            else None
        )
        reprojected_points = _reproject_geographic_surface_points(
            meta=topography_meta,
            nx=int(surface_x.size),
            ny=int(surface_y.size),
            target_epsg=station_epsg,
        )
        if reprojected_points is not None:
            topography_projected_with_epsg = station_epsg
        else:
            reprojected_axes = _reproject_geographic_surface_axes(
                meta=topography_meta,
                nx=int(surface_x.size),
                ny=int(surface_y.size),
                target_epsg=station_epsg,
            )
            if reprojected_axes is not None:
                surface_x, surface_y = reprojected_axes
                topography_projected_with_epsg = station_epsg

        if topography_projection is not None:
            topography_alignment = _estimate_projected_origin_from_local_station_xy(
                stations=stations,
                projection=topography_projection,
                station_origin_east=station_origin_east,
                station_origin_north=station_origin_north,
            )
            if topography_alignment is not None:
                topography_center_east = float(topography_alignment["center_east"])
                topography_center_north = float(topography_alignment["center_north"])
                topography_alignment_residual = float(
                    topography_alignment.get("residual_max_m", 0.0)
                )
            else:
                topography_center_east = float(topography_projection.get("center_east", 0.0))
                topography_center_north = float(topography_projection.get("center_north", 0.0))

        if not np.isfinite(topography_center_east):
            topography_center_east = 0.0
        if not np.isfinite(topography_center_north):
            topography_center_north = 0.0

        surface_x_local = surface_x - topography_center_east
        surface_y_local = surface_y - topography_center_north
        model_x_centers = _cell_centers_from_origin(origin_x, dx)
        model_y_centers = _cell_centers_from_origin(origin_y, dy)
        sampling_mode = str(topography_sampling_mode or "adaptive").strip().lower()
        source_water_depth = np.maximum(0.0, -surface_z)
        topography_negative_node_count = int(np.count_nonzero(surface_z < 0.0))
        if reprojected_points is not None:
            surface_east, surface_north = reprojected_points
            sample_kwargs = {}
            if sampling_mode in {"adaptive", "footprint", "mean", "average"}:
                sample_kwargs = {
                    "x_edges": _cell_edges_from_origin(origin_x, dx),
                    "y_edges": _cell_edges_from_origin(origin_y, dy),
                }
            elif sampling_mode != "bilinear":
                raise ValueError(message_text("regular.invalid_sampling_mode", source_locale="en"))
            sampled_surfaces, topography_clipped_cells = _sample_scattered_surfaces_to_grid(
                surface_east - topography_center_east,
                surface_north - topography_center_north,
                np.stack((surface_z, source_water_depth)),
                model_x_centers,
                model_y_centers,
                **sample_kwargs,
            )
            topography_surface_grid, topography_water_depth_grid = sampled_surfaces
        elif sampling_mode in {"adaptive", "footprint", "mean", "average"}:
            topography_surface_grid, topography_clipped_cells = _aggregate_regular_surface_to_grid(
                surface_x_local,
                surface_y_local,
                surface_z,
                _cell_edges_from_origin(origin_x, dx),
                _cell_edges_from_origin(origin_y, dy),
            )
            topography_water_depth_grid, _ = _aggregate_regular_surface_to_grid(
                surface_x_local,
                surface_y_local,
                source_water_depth,
                _cell_edges_from_origin(origin_x, dx),
                _cell_edges_from_origin(origin_y, dy),
            )
        elif sampling_mode == "bilinear":
            topography_surface_grid, topography_clipped_cells = _interpolate_regular_surface_to_grid(
                surface_x_local,
                surface_y_local,
                surface_z,
                model_x_centers,
                model_y_centers,
            )
            topography_water_depth_grid, _ = _interpolate_regular_surface_to_grid(
                surface_x_local,
                surface_y_local,
                source_water_depth,
                model_x_centers,
                model_y_centers,
            )
        else:
            raise ValueError(message_text("regular.invalid_sampling_mode", source_locale="en"))
        core_x_start = int(pad_x.size)
        core_x_stop = int(pad_x.size + core_nx)
        core_y_start = int(pad_y.size)
        core_y_stop = int(pad_y.size + core_ny)
        topography_surface_grid = _apply_positive_edge_taper(
            topography_surface_grid,
            topography_land_taper_cells,
            pad_count_x=int(pad_x.size),
            pad_count_y=int(pad_y.size),
        )
        topography_surface_min = float(np.nanmin(topography_surface_grid))
        topography_surface_max = float(np.nanmax(topography_surface_grid))
        topography_reference_elevation = float(
            topography_surface_min
            if ocean_mode_normalized == "none"
            else max(0.0, topography_surface_min)
        )
        topography_relative_surface_grid = topography_surface_grid - topography_reference_elevation
        topography_relative_surface_max = float(np.nanmax(topography_relative_surface_grid))

        nx_horizontal, ny_horizontal = int(dx.size), int(dy.size)
        x_edges_horizontal = _cell_edges_from_origin(origin_x, dx)
        y_edges_horizontal = _cell_edges_from_origin(origin_y, dy)
        station_finite = np.isfinite(x_local) & np.isfinite(y_local)
        station_ix = np.clip(
            np.searchsorted(
                x_edges_horizontal,
                x_local[station_finite],
                side="right",
            )
            - 1,
            0,
            nx_horizontal - 1,
        )
        station_iy = np.clip(
            np.searchsorted(
                y_edges_horizontal,
                y_local[station_finite],
                side="right",
            )
            - 1,
            0,
            ny_horizontal - 1,
        )
        if topography_water_depth_grid is not None:
            finite_stations = [station for station, keep in zip(stations, station_finite) if bool(keep)]
            wet_station_names = [
                station.name
                for station, iy, ix in zip(finite_stations, station_iy, station_ix)
                if topography_water_depth_grid[int(iy), int(ix)] > 0.0
            ]
            outside_surface = (
                (model_x_centers[None, :] < float(np.min(surface_x_local)))
                | (model_x_centers[None, :] > float(np.max(surface_x_local)))
                | (model_y_centers[:, None] < float(np.min(surface_y_local)))
                | (model_y_centers[:, None] > float(np.max(surface_y_local)))
            )
            ocean_extrapolated_model_cells = int(
                np.count_nonzero(outside_surface & (topography_water_depth_grid > 0.0))
            )
        relief_extremes = _localize_relief_extremes(
            topography_surface_grid,
            station_iy,
            station_ix,
            (core_y_start, core_y_stop, core_x_start, core_x_stop),
        )

        def _max_adjacent_step(grid: np.ndarray) -> float:
            if grid.size < 2:
                return 0.0
            step_x = (
                np.abs(np.diff(grid, axis=1)).max(initial=0.0)
                if grid.shape[1] > 1
                else 0.0
            )
            step_y = (
                np.abs(np.diff(grid, axis=0)).max(initial=0.0)
                if grid.shape[0] > 1
                else 0.0
            )
            return float(max(step_x, step_y))

        max_adjacent_relief_step = _max_adjacent_step(topography_surface_grid)
        max_core_adjacent_relief_step = _max_adjacent_step(
            topography_surface_grid[
                core_y_start:core_y_stop,
                core_x_start:core_x_stop,
            ]
        )

        topography_air_layer_thickness = float(max(1.0, dz[0]))
        air_first_cell_size = (
            float(air_first_cell)
            if air_first_cell
            and np.isfinite(float(air_first_cell))
            and float(air_first_cell) > 0.0
            else topography_air_layer_thickness
        )
        if topography_relative_surface_max > 0.0:
            if air_blocks:
                normalized_air_blocks = _coerce_geometric_blocks(
                    raw_blocks=air_blocks,
                    default_count=0,
                    default_factor=1.0,
                    min_total_count=0,
                )
                candidate_air = _make_geometric_series_blocks(
                    normalized_air_blocks,
                    first=air_first_cell_size,
                )
            else:
                uniform_count = int(
                    np.ceil(
                        topography_relative_surface_max / air_first_cell_size
                        - 1e-12
                    )
                )
                candidate_air = np.full(
                    max(1, uniform_count),
                    air_first_cell_size,
                    dtype=float,
                )

            air_dz_bottom_up, topography_air_budget = _fit_air_to_relief(
                candidate_air,
                topography_relative_surface_max,
            )
            topography_air_budget["overshoot_height_m"] = float(
                max(
                    0.0,
                    float(np.sum(candidate_air))
                    - topography_relative_surface_max,
                )
            )
            air_dz_bottom_up = np.maximum(air_dz_bottom_up, 1e-9)
            topography_air_layers = int(air_dz_bottom_up.size)
            if topography_air_layers > 0:
                topography_air_top_cell = float(air_dz_bottom_up[-1])
                dz = np.concatenate([air_dz_bottom_up[::-1], dz])
        topography_reference_depth = float(np.sum(dz[:topography_air_layers]))
        model_top_elevation = float(
            topography_reference_elevation + topography_reference_depth
        )
        sea_level_depth = model_top_elevation
        topography_active = True

    nx, ny, nz = int(dx.size), int(dy.size), int(dz.size)
    res_model = None
    covariance_mask = None
    ocean_mixed_cell_count = 0
    ocean_mixed_core_cell_count = 0
    ocean_conductance_dem = 0.0
    ocean_conductance_model = 0.0
    ocean_conductance_core_dem = 0.0
    ocean_conductance_core_model = 0.0
    ocean_conductance_error_percent = 0.0
    ocean_conductance_core_error_percent = 0.0
    ocean_recommended_first_cell = 0.0
    ocean_max_rock_above_water = 0.0

    if (
        topography_active
        and ocean_mode_normalized == "sea"
        and topography_water_depth_grid is not None
    ):
        cell_area = dy[:, None] * dx[None, :]
        core_slice = (
            slice(core_y_start, core_y_stop),
            slice(core_x_start, core_x_stop),
        )
        desired_water_volume = float(np.sum(topography_water_depth_grid * cell_area))
        desired_core_water_volume = float(
            np.sum(topography_water_depth_grid[core_slice] * cell_area[core_slice])
        )
        ocean_conductance_dem = desired_water_volume / float(ocean_resistivity)
        ocean_conductance_core_dem = desired_core_water_volume / float(ocean_resistivity)
        positive_core_depths = topography_water_depth_grid[core_slice]
        positive_core_depths = positive_core_depths[positive_core_depths > 0.0]
        if positive_core_depths.size:
            ocean_recommended_first_cell = float(np.min(positive_core_depths))
        core_water_depths = topography_water_depth_grid[core_slice]
        wet_core_columns = core_water_depths > 0.0
        if np.any(wet_core_columns):
            core_surface = topography_surface_grid[core_slice]
            ocean_max_rock_above_water = float(
                np.max(np.maximum(core_surface[wet_core_columns], 0.0))
            )

    if allocate_res_model:
        res_model = np.full((nz, ny, nx), float(initial_resistivity), dtype=float)
        covariance_mask = np.ones((nz, ny, nx), dtype=int)
        if topography_active and topography_surface_grid is not None:
            depth_edges = np.concatenate(([0.0], np.cumsum(dz)))
            depth_centers = 0.5 * (depth_edges[:-1] + depth_edges[1:])
            topography_relative_surface_grid = topography_surface_grid - topography_reference_elevation
            surface_depth = topography_reference_depth - topography_relative_surface_grid
            air_cutoff = (
                surface_depth
                if ocean_mode_normalized == "none"
                else np.minimum(surface_depth, sea_level_depth)
            )

            air_mask = depth_centers[:, None, None] < air_cutoff[None, :, :]
            res_model[air_mask] = float(air_resistivity)
            covariance_mask[air_mask] = 0

            if (
                ocean_mode_normalized == "sea"
                and topography_water_depth_grid is not None
                and np.any(topography_water_depth_grid > 0.0)
            ):
                water_bottom = sea_level_depth + topography_water_depth_grid
                first_layer = int(np.searchsorted(depth_edges, sea_level_depth, side="right") - 1)
                last_layer = int(np.searchsorted(depth_edges, float(np.nanmax(water_bottom)), side="left"))
                first_layer = max(0, min(first_layer, nz - 1))
                last_layer = max(first_layer + 1, min(last_layer + 1, nz))
                cell_area = dy[:, None] * dx[None, :]
                core_slice = (
                    slice(core_y_start, core_y_stop),
                    slice(core_x_start, core_x_stop),
                )
                model_water_volume = 0.0
                model_core_water_volume = 0.0
                for z_index in range(first_layer, last_layer):
                    cell_top = float(depth_edges[z_index])
                    cell_bottom = float(depth_edges[z_index + 1])
                    overlap = np.maximum(
                        0.0,
                        np.minimum(cell_bottom, water_bottom) - max(cell_top, sea_level_depth),
                    )
                    fraction = np.clip(overlap / float(dz[z_index]), 0.0, 1.0)
                    water = fraction > 1e-12
                    if not np.any(water):
                        continue
                    rock_sigma = 1.0 / res_model[z_index, water]
                    blended_sigma = (
                        fraction[water] / float(ocean_resistivity)
                        + (1.0 - fraction[water]) * rock_sigma
                    )
                    res_model[z_index, water] = 1.0 / blended_sigma
                    frozen = water & (
                        fraction >= ocean_fix_threshold - 1e-6
                    )
                    covariance_mask[z_index, frozen] = 9
                    mixed = water & (fraction < 1.0 - 1e-6)
                    ocean_mixed_cell_count += int(np.count_nonzero(mixed))
                    ocean_mixed_core_cell_count += int(
                        np.count_nonzero(mixed[core_slice])
                    )
                    model_water_volume += float(
                        np.sum(fraction * float(dz[z_index]) * cell_area)
                    )
                    model_core_water_volume += float(
                        np.sum(
                            fraction[core_slice]
                            * float(dz[z_index])
                            * cell_area[core_slice]
                        )
                    )
                ocean_conductance_model = model_water_volume / float(ocean_resistivity)
                ocean_conductance_core_model = model_core_water_volume / float(ocean_resistivity)
                if ocean_conductance_dem > 0.0:
                    ocean_conductance_error_percent = 100.0 * (
                        ocean_conductance_model - ocean_conductance_dem
                    ) / ocean_conductance_dem
                if ocean_conductance_core_dem > 0.0:
                    ocean_conductance_core_error_percent = 100.0 * (
                        ocean_conductance_core_model - ocean_conductance_core_dem
                    ) / ocean_conductance_core_dem

    return {
        "dx": dx,
        "dy": dy,
        "dz": dz,
        "res_model": res_model,
        "covariance_mask": covariance_mask,
        "origin": (origin_x, origin_y, origin_z),
        "rotation": 0.0,
        "center_lat": lat0,
        "center_lon": lon0,
        "center_east": float(projection.get("center_east", np.nan)),
        "center_north": float(projection.get("center_north", np.nan)),
        "projection_epsg": projection.get("model_epsg"),
        "projection_method": projection.get("method", "utm"),
        "projection_warning": MessageText(
            projection.get("warning_source") or projection.get("warning", ""), source_locale="en",
        ),
        "projection_zone_counts": projection.get("zone_counts", {}),
        "projection_mixed_zones": projection.get("mixed_zones", False),
        "core_nx": core_nx,
        "core_ny": core_ny,
        "auto_core_nx": auto_core_nx,
        "auto_core_ny": auto_core_ny,
        "raw_core_nx": raw_core_nx,
        "raw_core_ny": raw_core_ny,
        "base_core_nx": int(base_core_nx),
        "base_core_ny": int(base_core_ny),
        "margin_x_negative_cells": int(margin_x_neg),
        "margin_x_positive_cells": int(margin_x_pos),
        "margin_y_negative_cells": int(margin_y_neg),
        "margin_y_positive_cells": int(margin_y_pos),
        "raw_extent_x_m": float(core_x_extent),
        "raw_extent_y_m": float(core_y_extent),
        "extent_x_m": float(np.sum(core_dx)),
        "extent_y_m": float(np.sum(core_dy)),
        "pad_count_x": int(sum(int(block["count"]) for block in pad_blocks_x)),
        "pad_count_y": int(sum(int(block["count"]) for block in pad_blocks_y)),
        "pad_blocks_x": pad_blocks_x,
        "pad_blocks_y": pad_blocks_y,
        "vertical_blocks": vertical_blocks_norm,
        "pad_extent_x_m": float(2.0 * np.sum(pad_x)),
        "pad_extent_y_m": float(2.0 * np.sum(pad_y)),
        "core_cell_size_x_m": float(core_cell_size_x),
        "core_cell_size_y_m": float(core_cell_size_y),
        "core_margin_cells": int(core_margin_cells),
        "origin_shift_x_m": float(shift_x),
        "origin_shift_y_m": float(shift_y),
        "node_safe_shift_applied_x": bool(shifted_x),
        "node_safe_shift_applied_y": bool(shifted_y),
        "topography_active": bool(topography_active),
        "topography_source_name": topography_source_name,
        "topography_surface_min_m": topography_surface_min,
        "topography_surface_max_m": topography_surface_max,
        "topography_clipped_model_cells": int(topography_clipped_cells),
        "topography_air_layers": int(topography_air_layers),
        "topography_air_layer_thickness_m": float(topography_air_layer_thickness),
        "topography_reference_elevation_m": float(topography_reference_elevation),
        "topography_reference_depth_m": float(topography_reference_depth),
        "model_top_elevation_m": float(model_top_elevation),
        "sea_level_depth_m": float(sea_level_depth),
        "ocean_mode": ocean_mode_normalized,
        "ocean_fix_threshold": float(ocean_fix_threshold),
        "air_resistivity_ohm_m": float(air_resistivity),
        "ocean_resistivity_ohm_m": float(ocean_resistivity),
        "topography_water_depth_grid": topography_water_depth_grid,
        "topography_negative_node_count": int(topography_negative_node_count),
        "ocean_extrapolated_model_cells": int(ocean_extrapolated_model_cells),
        "ocean_wet_station_names": wet_station_names,
        "ocean_mixed_cell_count": int(ocean_mixed_cell_count),
        "ocean_mixed_core_cell_count": int(ocean_mixed_core_cell_count),
        "ocean_max_rock_above_water_m": float(ocean_max_rock_above_water),
        "ocean_recommended_first_cell_m": float(ocean_recommended_first_cell),
        "ocean_conductance_dem": float(ocean_conductance_dem),
        "ocean_conductance_model": float(ocean_conductance_model),
        "ocean_conductance_core_dem": float(ocean_conductance_core_dem),
        "ocean_conductance_core_model": float(ocean_conductance_core_model),
        "ocean_conductance_error_percent": float(ocean_conductance_error_percent),
        "ocean_conductance_core_error_percent": float(
            ocean_conductance_core_error_percent
        ),
        "topography_center_east": float(topography_center_east),
        "topography_center_north": float(topography_center_north),
        "topography_alignment_residual_m": float(topography_alignment_residual),
        "topography_coordinate_system": topography_coordinate_system,
        "topography_input_epsg": topography_input_epsg,
        "topography_projected_with_epsg": topography_projected_with_epsg,
        "relief_extremes_m": relief_extremes,
        "air_excess_cells_dropped": int(
            topography_air_budget.get("excess_cells_dropped", 0) or 0
        ),
        "air_autofill_height_m": float(
            topography_air_budget.get("autofill_height_m", 0.0) or 0.0
        ),
        "air_overshoot_height_m": float(
            topography_air_budget.get("overshoot_height_m", 0.0) or 0.0
        ),
        "air_top_cell_m": float(topography_air_top_cell),
        "max_adjacent_relief_step_m": float(max_adjacent_relief_step),
        "max_core_adjacent_relief_step_m": float(
            max_core_adjacent_relief_step
        ),
        "topography_requires_station_centering": bool(topography_active),
    }


def _format_modem_model_metadata_comment(metadata: Optional[Dict[str, Any]]) -> str:
    if not metadata:
        return ""
    fields = (
        ("model_top_elevation_m", metadata.get("model_top_elevation_m")),
        ("sea_level_depth_m", metadata.get("sea_level_depth_m")),
        (
            "air_layers",
            metadata.get("air_layers", metadata.get("topography_air_layers")),
        ),
        (
            "relief_min_m",
            metadata.get("relief_min_m", metadata.get("topography_surface_min_m")),
        ),
        (
            "relief_max_m",
            metadata.get("relief_max_m", metadata.get("topography_surface_max_m")),
        ),
    )
    values = []
    for key, value in fields:
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            continue
        if np.isfinite(parsed):
            values.append(f"{key}={parsed:.12g}")
    return "# mtvis " + " ".join(values) if values else ""


def _parse_modem_model_metadata(lines: List[str]) -> Dict[str, float]:
    metadata: Dict[str, float] = {}
    valid_keys = {
        "model_top_elevation_m",
        "sea_level_depth_m",
        "air_layers",
        "relief_min_m",
        "relief_max_m",
    }
    for raw_line in lines:
        line = raw_line.strip()
        if not line.startswith("#") or "mtvis" not in line.lower():
            continue
        for key, value in re.findall(r"([A-Za-z_]+)=([-+0-9.eE]+)", line):
            if key in valid_keys:
                try:
                    metadata[key] = float(value)
                except ValueError:
                    continue
    return metadata


def modem_ws_model_to_string(
    dx: np.ndarray,
    dy: np.ndarray,
    dz: np.ndarray,
    res_model: np.ndarray,
    origin: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation: float = 0.0,
    comment: str = "#",
    metadata: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Serialize internal east/north grid into ModEM .ws order.

    Internal convention:
    - dx -> easting cell widths
    - dy -> northing cell widths, stored south-to-north
    - res_model shape -> (nz, northing, easting)

    ModEM file convention:
    - first horizontal axis (X) -> north
    - second horizontal axis (Y) -> east
    """
    dx = np.asarray(dx, dtype=float)
    dy = np.asarray(dy, dtype=float)
    dz = np.asarray(dz, dtype=float)
    res_model = np.asarray(res_model, dtype=float)

    if res_model.ndim != 3:
        raise ValueError(message_text("regular.model_res_shape", source_locale="en"))

    nz, ny, nx = res_model.shape
    if dx.size != nx or dy.size != ny or dz.size != nz:
        raise ValueError(message_text("regular.model_res_dimensions", source_locale="en"))

    lines: List[str] = []
    lines.append(_format_modem_model_metadata_comment(metadata) or comment)
    lines.append(f"{ny} {nx} {nz} 0 LINEAR")
    lines.append(" ".join(f"{value:.6g}" for value in dy))
    lines.append(" ".join(f"{value:.6g}" for value in dx))
    lines.append(" ".join(f"{value:.6g}" for value in dz))

    for k in range(nz):
        lines.append("")
        for east_index in range(nx):
            row_values = [res_model[k, north_index, east_index] for north_index in range(ny - 1, -1, -1)]
            lines.append(" ".join(f"{value:.6g}" for value in row_values))

    lines.append("")
    lines.append(f"{origin[1]:15.6f} {origin[0]:15.6f} {origin[2]:15.6f}")
    lines.append(f"{rotation:.3f}")
    lines.append("")
    return "\n".join(lines)


def modem_covariance_to_string(
    *,
    nx: int,
    ny: int,
    nz: int,
    smoothing_horizontal: float = 0.3,
    smoothing_vertical: float = 0.3,
    smoothing_iterations: int = 2,
    mask_model: Optional[np.ndarray] = None,
) -> str:
    """
    Serialize covariance dimensions from the internal grid convention to ModEM order.

    Internal convention in this project:
    - nx -> easting cells
    - ny -> northing cells

    ModEM convention in .cov, matching .ws:
    - first horizontal axis (X) -> north
    - second horizontal axis (Y) -> east
    """
    if nx <= 0 or ny <= 0 or nz <= 0:
        raise ValueError(message_text("regular.cov_positive_dimensions", source_locale="en"))

    smoothing_xy = float(smoothing_horizontal)
    smoothing_z = float(smoothing_vertical)
    n_smooth = int(smoothing_iterations)
    if not np.isfinite(smoothing_xy) or smoothing_xy < 0.0:
        raise ValueError(message_text("regular.nonnegative", source_locale="en", field="smoothing_horizontal"))
    if not np.isfinite(smoothing_z) or smoothing_z < 0.0:
        raise ValueError(message_text("regular.nonnegative", source_locale="en", field="smoothing_vertical"))
    if n_smooth < 0:
        raise ValueError(message_text("regular.nonnegative", source_locale="en", field="smoothing_iterations"))

    def _format_repeated_values(value: float, count: int) -> list[str]:
        values = [f"{value:.6g}" for _ in range(count)]
        return [" ".join(values[idx : idx + 10]) for idx in range(0, count, 10)]

    header_lines = [
        "+-----------------------------------------------------------------------------+",
        "| This file defines model covariance for a recursive autoregression scheme.   |",
        "| The model space may be divided into distinct areas using integer masks.     |",
        "| Mask 0 is reserved for air; mask 9 is reserved for ocean. Smoothing between |",
        "| air, ocean and the rest of the model is turned off automatically. You can   |",
        "| also define exceptions to override smoothing between any two model areas.   |",
        "| To turn off smoothing set it to zero. This header is 16 lines long.         |",
        "| 1. Grid dimensions (Nx, Ny, Nz)                                             |",
        "| 2. Smoothing in the X direction (NzEarth real values)                       |",
        "| 3. Smoothing in the Y direction (NzEarth real values)                       |",
        "| 4. Vertical smoothing (1 real value)                                        |",
        "| 5. Number of times the smoothing should be applied (1 integer >= 0)         |",
        "| 6. Number of exceptions (1 integer >= 0)                                    |",
        "| 7. Exceptions in the form e.g. 2 3 0. (to turn off smoothing between 2 & 3) |",
        "| 8. Two integer layer indices and Nx x Ny block of masks, repeated as needed.|",
        "+-----------------------------------------------------------------------------+",
        "",
        f"{ny} {nx} {nz}",
        "",
    ]

    lines = list(header_lines)
    lines.extend(_format_repeated_values(smoothing_xy, nz))
    lines.append("")
    lines.extend(_format_repeated_values(smoothing_xy, nz))
    lines.append("")
    lines.append(f"{smoothing_z:.6g}")
    lines.append("")
    lines.append(str(n_smooth))
    lines.append("")
    lines.append("0")
    lines.append("")

    if mask_model is not None:
        mask_arr = np.asarray(mask_model, dtype=int)
        if mask_arr.shape != (nz, ny, nx):
            raise ValueError(message_text("regular.cov_mask_shape", source_locale="en"))
        for layer_index in range(nz):
            lines.append(f"{layer_index + 1} {layer_index + 1}")
            # COV blocks are transposed relative to WS layer rows:
            # rows are north-to-south, values within a row are west-to-east.
            # Internally northing is stored south-to-north, so mirror rows here.
            layer_mask = mask_arr[layer_index, ::-1, :]
            for north_index in range(ny):
                lines.append(
                    " ".join(str(int(layer_mask[north_index, east_index])) for east_index in range(nx))
                )

    return "\n".join(lines)


def _unique_period_series(
    periods: np.ndarray,
    values: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    if periods.size == 0 or values.size == 0:
        return np.array([], dtype=float), values[:0]

    order = np.argsort(periods.astype(float))
    p_sorted = periods[order].astype(float)
    v_sorted = values[order]

    unique_p, inverse = np.unique(p_sorted, return_inverse=True)
    if np.iscomplexobj(v_sorted):
        v_unique = np.full(unique_p.size, np.nan + 1j * np.nan, dtype=complex)
    else:
        v_unique = np.full(unique_p.size, np.nan, dtype=float)

    for idx in range(unique_p.size):
        mask = inverse == idx
        if not np.any(mask):
            continue
        chunk = v_sorted[mask]
        if np.iscomplexobj(v_unique):
            v_unique[idx] = np.nanmean(chunk.real) + 1j * np.nanmean(chunk.imag)
        else:
            v_unique[idx] = float(np.nanmean(chunk.astype(float)))

    valid = np.isfinite(unique_p)
    if np.iscomplexobj(v_unique):
        valid &= np.isfinite(v_unique.real) & np.isfinite(v_unique.imag)
    else:
        valid &= np.isfinite(v_unique)

    return unique_p[valid], v_unique[valid]


def _extract_component_series(
    station: StationData,
    component_attr: str,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    periods: List[float] = []
    values: List[complex] = []
    errors: List[float] = []

    for freq in station.frequencies:
        component_data = getattr(freq, component_attr, None)
        if component_data is None:
            continue

        period = float(freq.period) if freq.period is not None else np.nan
        real = float(component_data.real) if component_data.real is not None else np.nan
        imag = float(component_data.imag) if component_data.imag is not None else np.nan
        err = float(component_data.error) if component_data.error is not None else np.nan
        if not (np.isfinite(period) and period > 0.0):
            continue
        if not (np.isfinite(real) and np.isfinite(imag)):
            continue

        periods.append(period)
        values.append(complex(real, imag))
        errors.append(err if np.isfinite(err) and err >= 0.0 else np.nan)

    if not periods:
        return (
            np.array([], dtype=float),
            np.array([], dtype=complex),
            np.array([], dtype=float),
        )

    p_arr = np.asarray(periods, dtype=float)
    v_arr = np.asarray(values, dtype=complex)
    e_arr = np.asarray(errors, dtype=float)
    p_arr, v_arr = _unique_period_series(p_arr, v_arr)
    if p_arr.size == 0:
        return (
            np.array([], dtype=float),
            np.array([], dtype=complex),
            np.array([], dtype=float),
        )

    # Re-align errors to unique periods using nearest unique mapping.
    e_unique = np.full(p_arr.size, np.nan, dtype=float)
    for idx, period in enumerate(p_arr):
        period_mask = np.isclose(p_arr[idx], np.asarray(periods, dtype=float), rtol=1e-10, atol=1e-10)
        if np.any(period_mask):
            e_unique[idx] = float(np.nanmean(np.asarray(errors, dtype=float)[period_mask]))
    return p_arr, v_arr, e_unique


def _interpolate_series_log_period(
    source_periods: np.ndarray,
    source_values: np.ndarray,
    target_periods: np.ndarray,
    extrapolate: bool = False,
) -> np.ndarray:
    out_size = int(target_periods.size)
    if np.iscomplexobj(source_values):
        out = np.full(out_size, np.nan + 1j * np.nan, dtype=complex)
    else:
        out = np.full(out_size, np.nan, dtype=float)

    if source_periods.size == 0 or out_size == 0:
        return out

    source_periods = np.asarray(source_periods, dtype=float)
    target_periods = np.asarray(target_periods, dtype=float)
    valid_target = np.isfinite(target_periods) & (target_periods > 0.0)
    if not np.any(valid_target):
        return out

    if np.iscomplexobj(source_values):
        valid_source = (
            np.isfinite(source_periods)
            & (source_periods > 0.0)
            & np.isfinite(source_values.real)
            & np.isfinite(source_values.imag)
        )
    else:
        valid_source = np.isfinite(source_periods) & (source_periods > 0.0) & np.isfinite(source_values)

    p_src = source_periods[valid_source]
    if p_src.size == 0:
        return out

    v_src = source_values[valid_source]
    p_src, v_src = _unique_period_series(p_src, v_src)
    if p_src.size == 0:
        return out

    if p_src.size == 1:
        match = np.isclose(
            np.log10(target_periods[valid_target]),
            np.log10(p_src[0]),
            atol=1e-12,
        )
        idx = np.where(valid_target)[0][match]
        if idx.size > 0:
            out[idx] = v_src[0]
        return out

    x_src = np.log10(p_src)
    x_tgt = np.log10(target_periods[valid_target])
    idx_tgt = np.where(valid_target)[0]

    if np.iscomplexobj(v_src):
        real_interp = np.interp(x_tgt, x_src, v_src.real)
        imag_interp = np.interp(x_tgt, x_src, v_src.imag)
        interp_values = real_interp + 1j * imag_interp
    else:
        interp_values = np.interp(x_tgt, x_src, v_src.astype(float))

    if not extrapolate:
        p_min = float(np.nanmin(p_src))
        p_max = float(np.nanmax(p_src))
        outside = (target_periods[valid_target] < p_min) | (target_periods[valid_target] > p_max)
        if np.any(outside):
            if np.iscomplexobj(v_src):
                interp_values[outside] = np.nan + 1j * np.nan
            else:
                interp_values[outside] = np.nan

    out[idx_tgt] = interp_values
    return out


def _normalize_impedance_export_mode(mode: Optional[str]) -> str:
    normalized = str(mode or "full").strip().lower()
    alias_map = {
        "full": "full",
        "full_impedance": "full",
        "off_diagonal": "off_diagonal",
        "off_diagonal_impedance": "off_diagonal",
        "none": "none",
    }
    if normalized not in alias_map:
        raise ValueError(message_text("regular.invalid_impedance_mode", source_locale="en", mode=mode))
    return alias_map[normalized]


def _selected_modem_dat_blocks(
    *,
    impedance_mode: str,
    include_tipper: bool,
    include_magnetic: bool,
) -> List[Dict[str, Any]]:
    blocks: List[Dict[str, Any]] = []
    if impedance_mode == "full":
        blocks.append(
            {
                "name": "Full_Impedance",
                "components": _MODEM_Z_COMPONENTS,
                "units": "[mV/km]/[nT]",
                "kind": "standard",
            }
        )
    elif impedance_mode == "off_diagonal":
        blocks.append(
            {
                "name": "Off_Diagonal_Impedance",
                "components": _MODEM_OFF_DIAGONAL_COMPONENTS,
                "units": "[mV/km]/[nT]",
                "kind": "standard",
            }
        )

    if include_tipper:
        blocks.append(
            {
                "name": "Full_Vertical_Components",
                "components": _MODEM_T_COMPONENTS,
                "units": "[]",
                "kind": "standard",
            }
        )

    if include_magnetic:
        blocks.append(
            {
                "name": "Full_Interstation_TF",
                "components": _MODEM_M_COMPONENTS,
                "units": "[]",
                "kind": "magnetic",
            }
        )

    return blocks


def _validate_modem_station_groups(
    provenance: Dict[str, List[StationData]],
    block_rows: Dict[str, List[Dict[str, Any]]],
) -> None:
    """Prove that name-based reader grouping cannot mix physical sites or data."""
    for key, sources in provenance.items():
        if len(sources) < 2:
            continue

        def conflict(reason: str) -> None:
            details = "; ".join(
                f"{s.source_name or '<unknown source>'!r} (site={s.name!r}, "
                f"x={s.x!r}, y={s.y!r}, z={s.z!r}, lat={s.lat!r}, lon={s.lon!r})"
                for s in sources
            )
            raise ValueError(message_text(
                "regular.dat_ambiguous_station", source_locale="en", key_name=key, reason=reason, details=details,
            ))

        coordinates = [(s.x, s.y, s.z, s.lat, s.lon) for s in sources]
        if not all(np.all(np.isfinite(c)) for c in coordinates):
            conflict(message_text("regular.dat_merge_unverified_coords", source_locale="en"))
        if any(c != coordinates[0] for c in coordinates[1:]):
            conflict(message_text("regular.dat_merge_source_coords", source_locale="en"))
        if any(Path(s.source_name or "").suffix.lower() == ".edi" for s in sources):
            # The EDI loader also uses zero for a missing individual lat/lon.
            if not all(-90 <= s.lat <= 90 and -180 <= s.lon <= 180
                       and s.lat != 0 and s.lon != 0 for s in sources):
                conflict(message_text("regular.dat_merge_edi_geography", source_locale="en"))

        original_observations = {}
        for source in sources:
            for frequency in source.frequencies:
                for component in Component:
                    data = frequency.get_component(component)
                    if data is None or not np.isfinite(data.real) or not np.isfinite(data.imag):
                        continue
                    observation = (data.real, data.imag, data.error if np.isfinite(data.error) else None)
                    observation_key = (frequency.period, component.value)
                    if (observation_key in original_observations
                            and original_observations[observation_key] != observation):
                        conflict(message_text("regular.dat_merge_source_observations", source_locale="en",
                                              observation=repr(observation_key)))
                    original_observations[observation_key] = observation

        # Follow the reader's period grouping and actual serialized values/errors.
        periods: List[Tuple[float, Dict[str, tuple]]] = []
        serialized_coordinates = None
        for rows in block_rows.values():
            for row in rows:
                if row["modem_key"] != key:
                    continue
                parsed = _parse_modem_transfer_function_parts(
                    row["serialized_text"].split(), units="m",
                )
                coords = tuple(parsed[name] for name in ("x", "y", "z", "lat", "lon"))
                if serialized_coordinates is not None and coords != serialized_coordinates:
                    conflict(message_text("regular.dat_merge_serialized_coords", source_locale="en"))
                serialized_coordinates = coords
                period = parsed["period"]
                observations = next((items for p, items in periods if abs(p - period) < 1e-10), None)
                if observations is None:
                    observations = {}
                    periods.append((period, observations))
                component = parsed["component_str"]
                observation = tuple(parsed[name] for name in ("real_val", "imag_val", "error_val"))
                if component in observations and observations[component] != observation:
                    conflict(message_text("regular.dat_merge_serialized_observations", source_locale="en",
                                          component=component, period=period))
                observations[component] = observation


def build_modem_data_from_stations(
    stations: List[StationData],
    use_edi_periods: bool = True,
    period_min: Optional[float] = None,
    period_max: Optional[float] = None,
    period_count: Optional[int] = None,
    periods_per_decade: Optional[float] = None,
    target_periods: Optional[np.ndarray] = None,
    interpolate_extrapolate: bool = False,
    model_epsg: Optional[int] = None,
    local_origin_east: Optional[float] = None,
    local_origin_north: Optional[float] = None,
    mesh_dx: Optional[np.ndarray] = None,
    mesh_dy: Optional[np.ndarray] = None,
    mesh_dz: Optional[np.ndarray] = None,
    mesh_origin: Optional[Tuple[float, float, float]] = None,
    mesh_res_model: Optional[np.ndarray] = None,
    mesh_covariance_mask: Optional[np.ndarray] = None,
    mesh_water_depth_grid: Optional[np.ndarray] = None,
    mesh_sea_level_depth_m: float = 0.0,
    center_stations_to_mesh_cells: bool = False,
    project_stations_on_topography: bool = False,
    flatten_station_elevation: bool = False,
    air_resistivity: float = 1e12,
    ocean_resistivity: float = 0.3,
    ocean_bottom: bool = False,
    impedance_error_value: float = 0.05,
    impedance_error_floor: bool = True,
    impedance_error_ceil: bool = True,
    impedance_mode: str = "full",
    include_tipper: bool = False,
    include_magnetic: bool = False,
    tipper_default_error: float = 0.02,
    magnetic_default_error: float = 0.05,
    ignore_input_impedance_errors: bool = False,
    ignore_input_tipper_errors: bool = False,
    ignore_input_magnetic_errors: bool = False,
    wave_sign_impedance: str = "+",
    wave_sign_tipper: str = "+",
    wave_sign_magnetic: str = "+",
    model_metadata: Optional[Dict[str, Any]] = None,
    impedance_error_ceil_value: float = 1.0,
    tipper_error_ceil_value: Optional[float] = None,
    component_error_overrides: Optional[Dict[str, Dict[str, Optional[float]]]] = None,
) -> Dict[str, Any]:
    if not stations:
        raise ValueError(message_text("regular.dat_stations_empty", source_locale="en"))

    error_policy = resolve_error_policy(
        impedance_error_value, impedance_error_ceil_value,
        tipper_default_error, tipper_error_ceil_value, component_error_overrides,
    )
    error_value = float(impedance_error_value)
    use_error_floor = bool(impedance_error_floor)
    tipper_error_default = float(tipper_default_error)
    magnetic_error_default = float(magnetic_default_error)
    if tipper_error_default <= 0:
        raise ValueError(message_text("regular.positive", source_locale="en", field="tipper_default_error"))
    if magnetic_error_default <= 0:
        raise ValueError(message_text("regular.positive", source_locale="en", field="magnetic_default_error"))
    normalized_wave_sign_impedance = _normalize_wave_sign(wave_sign_impedance) or "+"
    normalized_wave_sign_tipper = _normalize_wave_sign(wave_sign_tipper) or "+"
    normalized_wave_sign_magnetic = _normalize_wave_sign(wave_sign_magnetic) or "+"

    mesh_x_edges = None
    mesh_y_edges = None
    mesh_z_edges = None
    mesh_res_arr = None
    mesh_covariance_arr = None
    mesh_water_depth_arr = None
    if bool(center_stations_to_mesh_cells) or bool(project_stations_on_topography):
        if mesh_dx is None or mesh_dy is None or mesh_dz is None or mesh_origin is None:
            raise ValueError(message_text("regular.dat_mesh_required", source_locale="en"))
        if mesh_res_model is None:
            raise ValueError(message_text("regular.dat_model_required", source_locale="en"))

        mesh_dx_arr = np.asarray(mesh_dx, dtype=float)
        mesh_dy_arr = np.asarray(mesh_dy, dtype=float)
        mesh_dz_arr = np.asarray(mesh_dz, dtype=float)
        mesh_res_arr = np.asarray(mesh_res_model, dtype=float)
        if mesh_res_arr.shape != (mesh_dz_arr.size, mesh_dy_arr.size, mesh_dx_arr.size):
            raise ValueError(message_text("regular.dat_mesh_shape", source_locale="en"))
        if mesh_covariance_mask is not None:
            mesh_covariance_arr = np.asarray(mesh_covariance_mask, dtype=int)
            if mesh_covariance_arr.shape != mesh_res_arr.shape:
                raise ValueError(message_text("regular.dat_cov_shape", source_locale="en"))
        if mesh_water_depth_grid is not None:
            mesh_water_depth_arr = np.asarray(mesh_water_depth_grid, dtype=float)
            if mesh_water_depth_arr.shape != (mesh_dy_arr.size, mesh_dx_arr.size):
                raise ValueError(message_text("regular.dat_water_shape", source_locale="en"))

        mesh_x_edges = _cell_edges_from_origin(float(mesh_origin[0]), mesh_dx_arr)
        mesh_y_edges = _cell_edges_from_origin(float(mesh_origin[1]), mesh_dy_arr)
        mesh_z_edges = _cell_edges_from_origin(float(mesh_origin[2]), mesh_dz_arr)

    normalized_impedance_mode = _normalize_impedance_export_mode(impedance_mode)
    block_configs = _selected_modem_dat_blocks(
        impedance_mode=normalized_impedance_mode,
        include_tipper=bool(include_tipper),
        include_magnetic=bool(include_magnetic),
    )
    if not block_configs:
        raise ValueError(message_text("regular.dat_blocks_empty", source_locale="en"))

    selected_component_defs: Dict[str, Tuple[str, str, Component]] = {}
    for block in block_configs:
        for attr_name, comp_name, component_enum in block["components"]:
            selected_component_defs[comp_name] = (attr_name, comp_name, component_enum)

    all_periods: List[float] = []
    max_station_periods = 0
    selected_attrs = [item[0] for item in selected_component_defs.values()]
    for station in stations:
        station_periods = set()
        for freq in station.frequencies:
            period = float(freq.period) if freq.period is not None else np.nan
            if not (np.isfinite(period) and period > 0.0):
                continue
            has_selected_component = any(
                getattr(freq, attr_name, None) is not None for attr_name in selected_attrs
            )
            if has_selected_component:
                all_periods.append(period)
                station_periods.add(period)
        max_station_periods = max(max_station_periods, len(station_periods))

    if not all_periods:
        raise ValueError(message_text("regular.dat_periods_empty", source_locale="en"))

    all_periods_arr = np.asarray(sorted(set(all_periods)), dtype=float)
    if use_edi_periods:
        target_periods = all_periods_arr
    else:
        if target_periods is not None:
            target_periods = np.asarray(target_periods, dtype=float)
            target_periods = np.asarray(
                sorted(set(target_periods[np.isfinite(target_periods) & (target_periods > 0.0)])),
                dtype=float,
            )
            if target_periods.size == 0:
                raise ValueError(message_text("regular.dat_target_empty", source_locale="en"))
        else:
            p_min = float(period_min) if period_min is not None else float(np.nanmin(all_periods_arr))
            p_max = float(period_max) if period_max is not None else float(np.nanmax(all_periods_arr))
            if periods_per_decade is not None:
                target_periods = make_log_period_grid(
                    period_min=p_min,
                    period_max=p_max,
                    periods_per_decade=float(periods_per_decade),
                )
            else:
                p_count = int(period_count) if period_count is not None else int(max_station_periods)
                if p_count <= 0:
                    raise ValueError(message_text("regular.positive", source_locale="en", field="period_count"))
                if not (np.isfinite(p_min) and p_min > 0.0):
                    raise ValueError(message_text("regular.positive", source_locale="en", field="period_min"))
                if not (np.isfinite(p_max) and p_max > 0.0):
                    raise ValueError(message_text("regular.positive", source_locale="en", field="period_max"))
                if p_max < p_min:
                    raise ValueError(message_text("regular.period_order", source_locale="en"))

                if p_count == 1 or np.isclose(p_min, p_max):
                    target_periods = np.array([p_min], dtype=float)
                else:
                    target_periods = np.logspace(np.log10(p_min), np.log10(p_max), p_count)

    x_station = np.asarray([station.x for station in stations], dtype=float)
    y_station = np.asarray([station.y for station in stations], dtype=float)
    station_xy_mask = np.isfinite(x_station) & np.isfinite(y_station)
    use_station_xy = (
        np.count_nonzero(station_xy_mask) >= 2
        and (
            float(np.ptp(x_station[station_xy_mask])) > 0.0
            or float(np.ptp(y_station[station_xy_mask])) > 0.0
        )
    )

    projection: Dict[str, Any]
    if use_station_xy:
        center_east = (
            float(local_origin_east)
            if local_origin_east is not None and np.isfinite(float(local_origin_east))
            else float(np.round(0.5 * (np.nanmin(x_station[station_xy_mask]) + np.nanmax(x_station[station_xy_mask]))))
        )
        center_north = (
            float(local_origin_north)
            if local_origin_north is not None and np.isfinite(float(local_origin_north))
            else float(np.round(0.5 * (np.nanmin(y_station[station_xy_mask]) + np.nanmax(y_station[station_xy_mask]))))
        )
        east_local_valid = x_station[station_xy_mask] - center_east
        north_local_valid = y_station[station_xy_mask] - center_north
        valid_mask = station_xy_mask
        projection = {
            "center_east": center_east,
            "center_north": center_north,
            "center_lat": np.nan,
            "center_lon": np.nan,
            "model_epsg": model_epsg,
            "warning": "Using existing local east/north coordinates from stations",
        }
        lat_values = np.asarray([station.lat for station in stations], dtype=float)
        lon_values = np.asarray([station.lon for station in stations], dtype=float)
        if np.any(_meaningful_latlon_mask(lat_values, lon_values)):
            try:
                geo_projection = project_stations_to_model_xy_m(
                    stations=stations,
                    model_epsg=model_epsg,
                    local_origin_east=local_origin_east,
                    local_origin_north=local_origin_north,
                )
                projection.update(
                    {
                        "center_lat": float(geo_projection.get("center_lat", np.nan)),
                        "center_lon": float(geo_projection.get("center_lon", np.nan)),
                        "model_epsg": geo_projection.get("model_epsg"),
                        "warning": geo_projection.get("warning", projection["warning"]),
                        "warning_source": geo_projection.get("warning_source"),
                    }
                )
                xy_reference_frame = _station_xy_reference_frame(
                    x_station=x_station,
                    y_station=y_station,
                    station_xy_mask=station_xy_mask,
                    projection=geo_projection,
                )
                if xy_reference_frame == "absolute_projected":
                    center_east = float(geo_projection.get("center_east", center_east))
                    center_north = float(geo_projection.get("center_north", center_north))
                    east_local_valid = x_station[station_xy_mask] - center_east
                    north_local_valid = y_station[station_xy_mask] - center_north
                    projection["center_east"] = center_east
                    projection["center_north"] = center_north
                else:
                    east_local_valid = x_station[station_xy_mask]
                    north_local_valid = y_station[station_xy_mask]
            except (TypeError, ValueError, RuntimeError):
                pass
    else:
        projection = project_stations_to_model_xy_m(
            stations=stations,
            model_epsg=model_epsg,
            local_origin_east=local_origin_east,
            local_origin_north=local_origin_north,
        )
        valid_mask = np.asarray(projection.get("valid_mask", np.array([])), dtype=bool)
        east_local_valid = np.asarray(projection.get("x", np.array([])), dtype=float)
        north_local_valid = np.asarray(projection.get("y", np.array([])), dtype=float)

    block_rows: Dict[str, List[Dict[str, Any]]] = {block["name"]: [] for block in block_configs}
    valid_counter = 0
    skipped_invalid_coords = 0
    missing_remote_reference = 0
    fallback_remote_reference_used = 0
    fallback_remote_reference_name = ""
    centered_station_count = 0
    projected_station_count = 0
    water_station_names: set[str] = set()

    most_common_remote_reference: Optional[Dict[str, Any]] = None
    if any(block["kind"] == "magnetic" for block in block_configs):
        remote_lat_all = np.array(
            [
                float(station.remote_lat)
                if station.remote_lat is not None
                else np.nan
                for station in stations
            ],
            dtype=float,
        )
        remote_lon_all = np.array(
            [
                float(station.remote_lon)
                if station.remote_lon is not None
                else np.nan
                for station in stations
            ],
            dtype=float,
        )
        remote_projection_all = _project_latlon_points_to_model_xy_m(
            lat_values=remote_lat_all,
            lon_values=remote_lon_all,
            projection=projection,
        )
        remote_valid_mask = np.asarray(remote_projection_all["valid_mask"], dtype=bool)
        remote_candidates: List[Dict[str, Any]] = []
        remote_counter: Counter[Tuple[str, float, float, float]] = Counter()
        for station_idx, station in enumerate(stations):
            if station_idx >= remote_valid_mask.size or not bool(remote_valid_mask[station_idx]):
                continue
            remote_candidate = {
                "name": str(station.remote_name).strip() or "REMOTE",
                "lat": float(remote_lat_all[station_idx]),
                "lon": float(remote_lon_all[station_idx]),
                "east": float(remote_projection_all["x"][station_idx]),
                "north": float(remote_projection_all["y"][station_idx]),
                "z": float(
                    station.remote_elevation
                    if station.remote_elevation is not None and np.isfinite(station.remote_elevation)
                    else 0.0
                ),
            }
            remote_candidates.append(remote_candidate)
            remote_counter[
                (
                    remote_candidate["name"],
                    round(remote_candidate["lat"], 8),
                    round(remote_candidate["lon"], 8),
                    round(remote_candidate["z"], 3),
                )
            ] += 1

        if remote_counter:
            most_common_key = remote_counter.most_common(1)[0][0]
            for candidate in remote_candidates:
                candidate_key = (
                    candidate["name"],
                    round(candidate["lat"], 8),
                    round(candidate["lon"], 8),
                    round(candidate["z"], 3),
                )
                if candidate_key == most_common_key:
                    most_common_remote_reference = candidate
                    break

    def _compute_impedance_error(
        *,
        measured_error: float,
        gm_error: float,
        gm_error_ceil: float,
    ) -> float:
        if not np.isfinite(gm_error) or gm_error <= 0.0:
            if (
                not ignore_input_impedance_errors
                and np.isfinite(measured_error)
                and measured_error > 0.0
            ):
                return float(measured_error)
            return np.nan

        model_error = float(gm_error)

        if (
            not ignore_input_impedance_errors
            and use_error_floor
            and np.isfinite(measured_error)
            and measured_error > 0.0
        ):
            model_error = max(model_error, measured_error)

        error_ceil = float(gm_error_ceil) if np.isfinite(gm_error_ceil) and gm_error_ceil > 0.0 else np.nan
        if impedance_error_ceil and np.isfinite(error_ceil) and error_ceil > 0.0:
            model_error = min(model_error, error_ceil)

        return float(model_error) if np.isfinite(model_error) and model_error > 0.0 else np.nan

    def _component_error(
        measured_error: float,
        default_error: float,
        *,
        ignore_input_error: bool = False,
        use_floor: bool = False,
    ) -> float:
        if ignore_input_error:
            return float(default_error)
        model_error = float(default_error)
        if np.isfinite(measured_error) and measured_error > 0.0:
            if use_floor:
                model_error = max(model_error, float(measured_error))
            else:
                model_error = float(measured_error)
        return model_error

    for station_index, station in enumerate(stations):
        station_valid = station_index < valid_mask.size and bool(valid_mask[station_index])
        if not station_valid:
            skipped_invalid_coords += 1
            continue
        if valid_counter >= east_local_valid.size or valid_counter >= north_local_valid.size:
            skipped_invalid_coords += 1
            continue
        east_local = float(east_local_valid[valid_counter])
        north_local = float(north_local_valid[valid_counter])
        valid_counter += 1
        station_z_value = (
            0.0
            if bool(flatten_station_elevation)
            else float(station.z if np.isfinite(station.z) else 0.0)
        )
        mesh_x_index = None
        mesh_y_index = None

        if bool(center_stations_to_mesh_cells):
            east_local, north_local, mesh_x_index, mesh_y_index = _center_point_to_mesh_cell(
                east_local=east_local,
                north_local=north_local,
                x_edges=mesh_x_edges,
                y_edges=mesh_y_edges,
            )
            centered_station_count += 1

        if bool(project_stations_on_topography):
            if mesh_x_index is None or mesh_y_index is None:
                _, _, mesh_x_index, mesh_y_index = _center_point_to_mesh_cell(
                    east_local=east_local,
                    north_local=north_local,
                    x_edges=mesh_x_edges,
                    y_edges=mesh_y_edges,
                )
            station_z_value = _topography_station_elevation_from_mesh_column(
                mesh_res_arr[:, mesh_y_index, mesh_x_index],
                mesh_z_edges,
                air_resistivity=air_resistivity,
                ocean_resistivity=ocean_resistivity,
                covariance_mask_column=(
                    mesh_covariance_arr[:, mesh_y_index, mesh_x_index]
                    if mesh_covariance_arr is not None
                    else None
                ),
                water_depth_m=(
                    float(mesh_water_depth_arr[mesh_y_index, mesh_x_index])
                    if mesh_water_depth_arr is not None
                    else 0.0
                ),
                sea_level_depth_m=float(mesh_sea_level_depth_m),
                ocean_bottom=bool(ocean_bottom),
            )
            if (
                mesh_water_depth_arr is not None
                and mesh_water_depth_arr[mesh_y_index, mesh_x_index] > 0.0
            ):
                water_station_names.add(str(station.name))
            projected_station_count += 1

        component_series: Dict[str, Dict[str, np.ndarray]] = {}
        station_period_set = set()
        for attr_name, comp_name, _ in selected_component_defs.values():
            p_arr, v_arr, e_arr = _extract_component_series(station, attr_name)
            component_series[comp_name] = {
                "periods": p_arr,
                "values": v_arr,
                "errors": e_arr,
            }
            station_period_set.update([float(value) for value in p_arr.tolist()])

        if use_edi_periods:
            station_periods = np.asarray(sorted(station_period_set), dtype=float)
        else:
            station_periods = np.asarray(target_periods, dtype=float)

        if station_periods.size == 0:
            continue

        per_period_values: Dict[str, np.ndarray] = {}
        per_period_errors: Dict[str, np.ndarray] = {}
        for comp_name in selected_component_defs.keys():
            src = component_series[comp_name]
            src_periods = src["periods"]
            src_values = src["values"]
            src_errors = src["errors"]
            if use_edi_periods:
                value_arr = np.full(station_periods.size, np.nan + 1j * np.nan, dtype=complex)
                error_arr = np.full(station_periods.size, np.nan, dtype=float)
                if src_periods.size > 0:
                    idx_map = {float(period): i for i, period in enumerate(station_periods)}
                    for src_idx, src_period in enumerate(src_periods):
                        match_idx = idx_map.get(float(src_period))
                        if match_idx is None:
                            continue
                        value_arr[match_idx] = src_values[src_idx]
                        if src_idx < src_errors.size:
                            error_arr[match_idx] = src_errors[src_idx]
            else:
                value_arr = _interpolate_series_log_period(
                    source_periods=src_periods,
                    source_values=src_values,
                    target_periods=station_periods,
                    extrapolate=bool(interpolate_extrapolate),
                )
                error_arr = _interpolate_series_log_period(
                    source_periods=src_periods,
                    source_values=src_errors,
                    target_periods=station_periods,
                    extrapolate=bool(interpolate_extrapolate),
                )
            per_period_values[comp_name] = value_arr
            per_period_errors[comp_name] = np.asarray(error_arr, dtype=float)

        remote_reference: Optional[Dict[str, Any]] = None
        if any(block["kind"] == "magnetic" for block in block_configs):
            remote_name = str(station.remote_name).strip() or "REMOTE"
            remote_lat = float(station.remote_lat) if station.remote_lat is not None else np.nan
            remote_lon = float(station.remote_lon) if station.remote_lon is not None else np.nan
            remote_projection = _project_latlon_points_to_model_xy_m(
                lat_values=np.array([remote_lat], dtype=float),
                lon_values=np.array([remote_lon], dtype=float),
                projection=projection,
            )
            if bool(remote_projection["valid_mask"][0]):
                remote_reference = {
                    "name": remote_name,
                    "lat": remote_lat,
                    "lon": remote_lon,
                    "east": float(remote_projection["x"][0]),
                    "north": float(remote_projection["y"][0]),
                    "z": float(
                        station.remote_elevation
                        if station.remote_elevation is not None and np.isfinite(station.remote_elevation)
                        else 0.0
                    ),
                }
            else:
                if most_common_remote_reference is not None:
                    remote_reference = dict(most_common_remote_reference)
                    fallback_remote_reference_used += 1
                    fallback_remote_reference_name = str(
                        most_common_remote_reference.get("name", "")
                    ).strip()
                else:
                    missing_remote_reference += 1

        for period_idx, period_value in enumerate(station_periods):
            zxy_series = per_period_values.get("ZXY")
            zyx_series = per_period_values.get("ZYX")
            zxy_value = (
                zxy_series[period_idx]
                if zxy_series is not None and period_idx < zxy_series.size
                else np.nan + 1j * np.nan
            )
            zyx_value = (
                zyx_series[period_idx]
                if zyx_series is not None and period_idx < zyx_series.size
                else np.nan + 1j * np.nan
            )
            amp_xy = abs(zxy_value) if np.isfinite(zxy_value.real) and np.isfinite(zxy_value.imag) else np.nan
            amp_yx = abs(zyx_value) if np.isfinite(zyx_value.real) and np.isfinite(zyx_value.imag) else np.nan
            if not np.isfinite(amp_xy) and np.isfinite(amp_yx):
                amp_xy = amp_yx
            if not np.isfinite(amp_yx) and np.isfinite(amp_xy):
                amp_yx = amp_xy
            z_reference = (
                np.sqrt(abs(amp_xy * amp_yx))
                if np.isfinite(amp_xy) and np.isfinite(amp_yx)
                else np.nan
            )

            for block in block_configs:
                if block["kind"] == "magnetic" and remote_reference is None:
                    continue

                for _, comp_name, _ in block["components"]:
                    comp_value = per_period_values[comp_name][period_idx]
                    real = float(comp_value.real) if np.isfinite(comp_value.real) else np.nan
                    imag = float(comp_value.imag) if np.isfinite(comp_value.imag) else np.nan
                    if not (np.isfinite(real) and np.isfinite(imag)):
                        continue

                    measured_error = float(per_period_errors[comp_name][period_idx])
                    if comp_name in {"ZXX", "ZXY", "ZYX", "ZYY"}:
                        policy = error_policy[comp_name.lower()]
                        model_error = _compute_impedance_error(
                            measured_error=measured_error,
                            gm_error=policy["floor"] * z_reference,
                            gm_error_ceil=policy["ceil"] * z_reference,
                        )
                    elif comp_name in {"TX", "TY"}:
                        policy = error_policy[comp_name.lower()]
                        model_error = _component_error(
                            measured_error,
                            policy["floor"],
                            ignore_input_error=ignore_input_tipper_errors,
                            use_floor=use_error_floor,
                        )
                        if impedance_error_ceil and policy["ceil"] is not None:
                            model_error = min(model_error, policy["ceil"])
                    else:
                        model_error = _component_error(
                            measured_error,
                            magnetic_error_default,
                            ignore_input_error=ignore_input_magnetic_errors,
                            use_floor=use_error_floor,
                        )

                    if not np.isfinite(model_error) or model_error <= 0.0:
                        continue

                    row = {
                        "source_station": station,
                        "period": float(period_value),
                        "station": station.name,
                        "lat": float(station.lat),
                        "lon": float(station.lon),
                        "east": east_local,
                        "north": north_local,
                        "z": station_z_value,
                        "component": comp_name,
                        "real": real,
                        "imag": imag,
                        "error": float(model_error),
                    }
                    if block["kind"] == "magnetic" and remote_reference is not None:
                        row.update(
                            {
                                "ref_station": remote_reference["name"],
                                "ref_lat": remote_reference["lat"],
                                "ref_lon": remote_reference["lon"],
                                "ref_east": remote_reference["east"],
                                "ref_north": remote_reference["north"],
                                "ref_z": remote_reference["z"],
                            }
                        )

                    block_rows[block["name"]].append(row)

    non_empty_blocks = [block for block in block_configs if block_rows[block["name"]]]
    if not non_empty_blocks:
        raise ValueError(message_text("regular.dat_rows_empty", source_locale="en"))

    for block in non_empty_blocks:
        block_rows[block["name"]].sort(
            key=lambda item: (str(item["station"]), float(item["period"]), str(item["component"]))
        )

    model_epsg_value = projection.get("model_epsg")
    model_epsg_repr = model_epsg_value if model_epsg_value is not None else "unknown"
    center_lat_header = float(projection.get("center_lat", 0.0))
    center_lon_header = float(projection.get("center_lon", 0.0))
    if not np.isfinite(center_lat_header):
        center_lat_header = 0.0
    if not np.isfinite(center_lon_header):
        center_lon_header = 0.0
    block_header_line = (
        "# Software: mtvis, "
        "impedance_error: geometric_mean, "
        f"impedance_error_value: {error_value:.2f}, "
        f"error_floor: {use_error_floor}, "
        f"impedance_error_ceil: {bool(impedance_error_ceil)}, "
        f"tipper_default_error: {tipper_error_default:.3f}, "
        f"magnetic_default_error: {magnetic_error_default:.3f}, "
        "data_rotation: 0.0 deg clockwise, "
        f"model_EPSG:{model_epsg_repr}"
    )
    metadata_comment = _format_modem_model_metadata_comment(model_metadata)
    text_lines: List[str] = [metadata_comment] if metadata_comment else []

    station_provenance: Dict[str, List[StationData]] = {}
    for block in non_empty_blocks:
        rows = block_rows[block["name"]]
        periods_used = sorted({float(row["period"]) for row in rows})
        stations_used = sorted({str(row["station"]) for row in rows})

        text_lines.append(block_header_line)
        if block["kind"] == "magnetic":
            text_lines.append(
                "# Period(s) Code GG_Lat GG_Lon X(m) Y(m) Z(m) "
                "Ref_Code Ref_Lat Ref_Lon Ref_X(m) Ref_Y(m) Ref_Z(m) Component Real Imag Error"
            )
        else:
            text_lines.append("# Period(s) Code GG_Lat GG_Lon X(m) Y(m) Z(m) Component Real Imag Error")
        text_lines.append(f"> {block['name']}")
        if block["name"] == "Full_Vertical_Components":
            block_wave_sign = normalized_wave_sign_tipper
        elif block["kind"] == "magnetic":
            block_wave_sign = normalized_wave_sign_magnetic
        else:
            block_wave_sign = normalized_wave_sign_impedance
        text_lines.append(f"> exp({block_wave_sign}i\\omega t)")
        text_lines.append(f"> {block['units']}")
        text_lines.append("> 0")
        text_lines.append(
            f"> {center_lat_header:10.6f} "
            f"{center_lon_header:10.6f} "
            f"{0.0:10.2f}"
        )
        text_lines.append(f"> {len(periods_used)} {len(stations_used)}")

        for row in rows:
            name = str(row["station"])
            if len(name.split()) != 1 or name.splitlines() != [name]:
                source = row["source_station"]
                raise ValueError(message_text(
                    "regular.dat_invalid_station_key", source_locale="en", name=name, source=source.source_name,
                    x=source.x, y=source.y, lat=source.lat, lon=source.lon,
                ))
            if block["kind"] == "magnetic":
                text_lines.append(
                    f"{row['period']:<12.5e} "
                    f"{str(row['station'])} "
                    f"{float(row['lat']):> 10.6f} "
                    f"{float(row['lon']):> 10.6f} "
                    f"{float(row['north']):> 12.3f} "
                    f"{float(row['east']):> 12.3f} "
                    f"{float(row['z']):> 12.3f} "
                    f"{str(row['ref_station'])} "
                    f"{float(row['ref_lat']):> 10.6f} "
                    f"{float(row['ref_lon']):> 10.6f} "
                    f"{float(row['ref_north']):> 12.3f} "
                    f"{float(row['ref_east']):> 12.3f} "
                    f"{float(row['ref_z']):> 12.3f} "
                    f"{str(row['component']):>8} "
                    f"{float(row['real']):> 14.6e} "
                    f"{float(row['imag']):> 14.6e} "
                    f"{float(row['error']):> 14.6e}"
                )
            else:
                text_lines.append(
                    f"{row['period']:<12.5e} "
                    f"{str(row['station'])} "
                    f"{float(row['lat']):> 10.6f} "
                    f"{float(row['lon']):> 10.6f} "
                    f"{float(row['north']):> 12.3f} "
                    f"{float(row['east']):> 12.3f} "
                    f"{float(row['z']):> 12.3f} "
                    f"{str(row['component']):>8} "
                    f"{float(row['real']):> 14.6e} "
                    f"{float(row['imag']):> 14.6e} "
                    f"{float(row['error']):> 14.6e}"
                )

            row["serialized_text"] = text_lines[-1]
            row["modem_key"] = text_lines[-1].split()[1]
            sources = station_provenance.setdefault(row["modem_key"], [])
            if not any(source is row["source_station"] for source in sources):
                sources.append(row["source_station"])

    _validate_modem_station_groups(station_provenance, block_rows)
    text = "\n".join(text_lines) + "\n"
    warning_parts: List[str] = []
    if projection.get("warning"):
        warning_parts.append(MessageText(projection.get("warning_source") or projection["warning"], source_locale="en"))
    if skipped_invalid_coords > 0:
        warning_parts.append(
            message_text("regular.dat_skipped_coordinates", count=skipped_invalid_coords)
        )
    if fallback_remote_reference_used > 0:
        warning_parts.append(
            message_text("regular.dat_fallback_reference", name=fallback_remote_reference_name or "REMOTE",
                         count=fallback_remote_reference_used)
        )
    if missing_remote_reference > 0 and any(block["kind"] == "magnetic" for block in block_configs):
        warning_parts.append(
            message_text("regular.dat_missing_reference", count=missing_remote_reference)
        )
    if centered_station_count > 0:
        warning_parts.append(
            message_text("regular.dat_centered_stations", source_locale="en", count=centered_station_count)
        )
    if projected_station_count > 0:
        warning_parts.append(
            message_text("regular.dat_projected_stations", source_locale="en", count=projected_station_count)
        )
    if water_station_names:
        warning_parts.append(
            message_text("regular.dat_water_stations", names=", ".join(sorted(water_station_names)))
        )

    for block in block_configs:
        if not block_rows[block["name"]]:
            warning_parts.append(message_text("regular.dat_block_empty", source_locale="en", block=block["name"]))

    return {
        "text": text,
        "rows_count": int(sum(len(block_rows[block["name"]]) for block in non_empty_blocks)),
        "periods_count": len(sorted({float(row["period"]) for rows in block_rows.values() for row in rows})),
        "stations_count": len(sorted({str(row["station"]) for rows in block_rows.values() for row in rows})),
        "periods": np.asarray(sorted({float(row["period"]) for rows in block_rows.values() for row in rows}), dtype=float),
        "projection_epsg": projection.get("model_epsg"),
        "projection_method": projection.get("method", "utm"),
        "warning": " | ".join(warning_parts),
        "warning_source": join_messages(warning_parts, " | ").source,
        "used_edi_periods": bool(use_edi_periods),
        "target_periods": np.asarray(target_periods, dtype=float),
        "blocks": [block["name"] for block in non_empty_blocks],
        "centered_station_count": int(centered_station_count),
        "projected_station_count": int(projected_station_count),
        "water_station_names": sorted(water_station_names),
        "station_provenance": station_provenance,
    }


def _parse_modem_model_grid_content(
    content: str,
    source_name: str,
    units: str = "km",
    format_name: str = ".ws",
    swap_xy_to_internal: bool = True,
):
    try:
        lines = content.splitlines()
        model_metadata = _parse_modem_model_metadata(lines)
        header_index = -1
        header_parts: List[str] = []
        for index, raw_line in enumerate(lines):
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) >= 5:
                header_index = index
                header_parts = parts
                break

        if header_index < 0:
            raise ValueError(f"Could not find {format_name} header line")

        first_count = int(float(header_parts[0]))
        second_count = int(float(header_parts[1]))
        nz = int(float(header_parts[2]))
        if min(first_count, second_count, nz) <= 0:
            raise ValueError(
                f"Invalid {format_name} dimensions: "
                f"{first_count} x {second_count} x {nz}"
            )
        scale = header_parts[4].strip().lower()

        index = header_index + 1
        first_widths, index = _take_float_tokens(lines, index, first_count)
        second_widths, index = _take_float_tokens(lines, index, second_count)
        dz, index = _take_float_tokens(lines, index, nz)
        file_order_values, index = _take_float_tokens(
            lines, index, first_count * second_count * nz
        )

        if swap_xy_to_internal:
            # File X=northing, Y=easting; northing runs north-to-south.
            rho_values = (
                file_order_values.reshape((nz, second_count, first_count))
                [:, :, ::-1]
                .transpose((0, 2, 1))
                .reshape(-1)
            )
            east_widths = second_widths
            north_widths = first_widths
        else:
            # File X=easting, Y=northing; northing rows run north-to-south.
            rho_values = (
                file_order_values.reshape((nz, second_count, first_count))
                [:, ::-1, :]
                .reshape(-1)
            )
            east_widths = first_widths
            north_widths = second_widths

        if scale in ("log", "log10"):
            rho_values = np.power(10.0, rho_values)
        elif scale in ("loge", "ln"):
            rho_values = np.exp(rho_values)

        remaining_tokens: List[float] = []
        for line in lines[index:]:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            for token in stripped.split():
                try:
                    remaining_tokens.append(float(token))
                except ValueError:
                    continue

        first_origin = remaining_tokens[0] if len(remaining_tokens) >= 1 else 0.0
        second_origin = remaining_tokens[1] if len(remaining_tokens) >= 2 else 0.0
        origin_z = remaining_tokens[2] if len(remaining_tokens) >= 3 else 0.0
        if swap_xy_to_internal:
            origin_north, origin_east = first_origin, second_origin
        else:
            origin_east, origin_north = first_origin, second_origin

        x_edges = np.concatenate(([0.0], np.cumsum(east_widths))) + origin_east
        y_edges = np.concatenate(([0.0], np.cumsum(north_widths))) + origin_north
        z_edges = np.concatenate(([0.0], np.cumsum(dz))) + origin_z

        if units.lower() == "km":
            x_edges = x_edges / 1000.0
            y_edges = y_edges / 1000.0
            z_edges = z_edges / 1000.0

        grid = _build_rectilinear_grid(
            x_edges=x_edges,
            y_edges=y_edges,
            z_edges=z_edges,
            rho_values=rho_values,
            model_metadata=model_metadata,
        )
        logger.info(
            "Created VTK RectilinearGrid from %s %s: %s",
            format_name,
            source_name,
            grid.GetDimensions(),
        )
        return grid
    except (ValueError, IndexError, TypeError):
        logger.exception("Failed loading %s content: %s", format_name, source_name)
        return None


def load_rho_file(rho_path: str):
    try:
        with open(rho_path, "r", encoding="utf-8") as file:
            content = file.read()
        return load_rho_content(content=content, source_name=rho_path)
    except OSError:
        logger.exception("Failed to load .rho file: %s", rho_path)
        return None


def _build_rectilinear_grid(
    x_edges: np.ndarray,
    y_edges: np.ndarray,
    z_edges: np.ndarray,
    rho_values: np.ndarray,
    model_metadata: Optional[Dict[str, float]] = None,
):
    import vtk
    from vtk.util.numpy_support import numpy_to_vtk

    grid = vtk.vtkRectilinearGrid()
    grid.SetDimensions(len(x_edges), len(y_edges), len(z_edges))

    x_coords = vtk.vtkFloatArray()
    x_coords.SetNumberOfTuples(len(x_edges))
    for index, value in enumerate(x_edges):
        x_coords.SetValue(index, float(value))

    y_coords = vtk.vtkFloatArray()
    y_coords.SetNumberOfTuples(len(y_edges))
    for index, value in enumerate(y_edges):
        y_coords.SetValue(index, float(value))

    z_coords = vtk.vtkFloatArray()
    z_coords.SetNumberOfTuples(len(z_edges))
    for index, value in enumerate(z_edges):
        z_coords.SetValue(index, float(value))

    grid.SetXCoordinates(x_coords)
    grid.SetYCoordinates(y_coords)
    grid.SetZCoordinates(z_coords)

    # Avoid a per-cell Python SetValue loop for large ModEM/WS models.
    rho_f32 = np.ascontiguousarray(rho_values, dtype=np.float32)
    resistivity_array = numpy_to_vtk(rho_f32, deep=True, array_type=vtk.VTK_FLOAT)
    resistivity_array.SetName("resistivity")

    grid.GetCellData().AddArray(resistivity_array)
    grid.GetCellData().SetActiveScalars("resistivity")
    for name, value in (model_metadata or {}).items():
        metadata_array = vtk.vtkDoubleArray()
        metadata_array.SetName(str(name))
        metadata_array.InsertNextValue(float(value))
        grid.GetFieldData().AddArray(metadata_array)
    return grid


def load_rho_content(
    content: str,
    source_name: str = "uploaded.rho",
    swap_xy_to_internal: bool = True,
):
    """
    Parse .rho text payload into vtkRectilinearGrid.
    Mirrors load_rho_file behavior.
    """
    return _parse_modem_model_grid_content(
        content=content,
        source_name=source_name,
        units="km",
        format_name=".rho",
        swap_xy_to_internal=swap_xy_to_internal,
    )


def _take_float_tokens(lines: List[str], start_idx: int, count: int) -> Tuple[np.ndarray, int]:
    out = np.empty(count, dtype=float)
    filled = 0
    index = start_idx
    n = len(lines)

    chunk_parts: List[str] = []
    chunk_token_limit = 2_000_000

    def _flush_chunk() -> None:
        nonlocal filled, chunk_parts
        if not chunk_parts:
            return
        take = min(len(chunk_parts), count - filled)
        values = chunk_parts if take == len(chunk_parts) else chunk_parts[:take]
        out[filled:filled + take] = np.array(values, dtype=float)
        filled += take
        chunk_parts = []

    while index < n and filled + len(chunk_parts) < count:
        line = lines[index].strip()
        index += 1
        if not line or line.startswith("#"):
            continue
        chunk_parts.extend(line.split())
        if len(chunk_parts) >= chunk_token_limit:
            _flush_chunk()

    _flush_chunk()

    if filled < count:
        raise ValueError(f"Not enough numeric values, expected {count}, got {filled}")

    return out, index


def load_ws_content(
    content: str,
    source_name: str = "uploaded.ws",
    units: str = "km",
    swap_xy_to_internal: bool = True,
):
    """
    Parse ModEM/WS .ws payload into vtkRectilinearGrid.
    """
    return _parse_modem_model_grid_content(
        content=content,
        source_name=source_name,
        units=units,
        format_name=".ws",
        swap_xy_to_internal=swap_xy_to_internal,
    )


def load_ws_file(ws_path: str, units: str = "km"):
    try:
        with open(ws_path, "r", encoding="utf-8") as file:
            content = file.read()
        return load_ws_content(content=content, source_name=ws_path, units=units)
    except OSError:
        logger.exception("Failed loading .ws file: %s", ws_path)
        return None


def load_site_coords_from_dat(tf_path: str, units: str = "km"):
    try:
        with open(tf_path, "r", encoding="utf-8") as file:
            lines = [
                line.split()
                for line in file.readlines()
                if line.strip() and line.strip()[0] not in (">", "#")
            ]

        if not lines:
            raise ValueError(f"No data in file {tf_path}")

        unique_rows: list[tuple[str, str, str, str, str, str]] = []
        seen_rows: set[tuple[str, str, str, str, str, str]] = set()
        for row in lines:
            reduced_row = (row[1], row[2], row[3], row[4], row[5], row[6])
            if reduced_row in seen_rows:
                continue
            seen_rows.add(reduced_row)
            unique_rows.append(reduced_row)

        model_x_north = np.asarray([float(row[3]) for row in unique_rows], dtype=float)
        model_y_east = np.asarray([float(row[4]) for row in unique_rows], dtype=float)
        z = np.asarray([float(row[5]) for row in unique_rows], dtype=float)

        x = model_y_east
        y = model_x_north

        if units.lower() == "km":
            x = x / 1000.0
            y = y / 1000.0
            z = z / 1000.0

        return np.column_stack((x, y, z))
    except FileNotFoundError:
        logger.error("File not found: %s", tf_path)
        return None
    except (ValueError, TypeError, KeyError, IndexError):
        logger.exception("Failed to load station coordinates: %s", tf_path)
        return None


def _assign_component_to_frequency_data(
    freq_data: FrequencyData,
    component_data: ComponentData,
) -> None:
    component_str = component_data.component.value
    if component_str == "ZXX":
        freq_data.zxx = component_data
    elif component_str == "ZXY":
        freq_data.zxy = component_data
    elif component_str == "ZYX":
        freq_data.zyx = component_data
    elif component_str == "ZYY":
        freq_data.zyy = component_data
    elif component_str == "TX":
        freq_data.tx = component_data
    elif component_str == "TY":
        freq_data.ty = component_data
    elif component_str == "MXX":
        freq_data.mxx = component_data
    elif component_str == "MXY":
        freq_data.mxy = component_data
    elif component_str == "MYX":
        freq_data.myx = component_data
    elif component_str == "MYY":
        freq_data.myy = component_data


def _parse_modem_transfer_function_parts(
    parts: List[str],
    units: str,
    swap_xy_to_internal: bool = True,
) -> Optional[Dict[str, Any]]:
    parts = _normalize_modem_transfer_function_parts(parts)
    if len(parts) >= 17:
        model_x = float(parts[4])
        model_y = float(parts[5])
        remote_model_x = float(parts[10])
        remote_model_y = float(parts[11])
        row = {
            "period": float(parts[0]),
            "station_name": parts[1],
            "lat": float(parts[2]),
            "lon": float(parts[3]),
            "model_x": model_x,
            "model_y": model_y,
            "z": float(parts[6]),
            "remote_name": parts[7],
            "remote_lat": float(parts[8]),
            "remote_lon": float(parts[9]),
            "remote_model_x": remote_model_x,
            "remote_model_y": remote_model_y,
            "remote_z": float(parts[12]),
            "component_str": parts[13],
            "real_val": float(parts[14]),
            "imag_val": float(parts[15]),
            "error_val": float(parts[16]),
        }
    elif len(parts) >= 11:
        model_x = float(parts[4])
        model_y = float(parts[5])
        row = {
            "period": float(parts[0]),
            "station_name": parts[1],
            "lat": float(parts[2]),
            "lon": float(parts[3]),
            "model_x": model_x,
            "model_y": model_y,
            "z": float(parts[6]),
            "remote_name": "",
            "remote_lat": None,
            "remote_lon": None,
            "remote_model_x": None,
            "remote_model_y": None,
            "remote_z": None,
            "component_str": parts[7],
            "real_val": float(parts[8]),
            "imag_val": float(parts[9]),
            "error_val": float(parts[10]),
        }
    else:
        return None

    if units.lower() == "km":
        row["model_x"] = row["model_x"] / 1000.0
        row["model_y"] = row["model_y"] / 1000.0
        row["z"] = row["z"] / 1000.0
        if row["remote_model_x"] is not None:
            row["remote_model_x"] = row["remote_model_x"] / 1000.0
        if row["remote_model_y"] is not None:
            row["remote_model_y"] = row["remote_model_y"] / 1000.0
        if row["remote_z"] is not None:
            row["remote_z"] = row["remote_z"] / 1000.0

    if swap_xy_to_internal:
        row["x"] = row["model_y"]
        row["y"] = row["model_x"]
        row["remote_x"] = row["remote_model_y"]
        row["remote_y"] = row["remote_model_x"]
    else:
        row["x"] = row["model_x"]
        row["y"] = row["model_y"]
        row["remote_x"] = row["remote_model_x"]
        row["remote_y"] = row["remote_model_y"]

    return row


def _split_modem_float_prefix(token: str) -> Optional[Tuple[str, str]]:
    match = _MODEM_FLOAT_PREFIX_RE.match(token)
    if match is None:
        return None
    number, suffix = match.groups()
    try:
        float(number)
    except ValueError:
        return None
    return number, suffix


def _normalize_modem_transfer_function_parts(parts: List[str]) -> List[str]:
    normalized = list(parts)

    if len(normalized) > 6:
        split_z = _split_modem_float_prefix(normalized[6])
        if split_z is not None:
            z_value, suffix = split_z
            if len(normalized) >= 16 or suffix.upper() in _MODEM_COMPONENT_NAMES:
                normalized[6:7] = [z_value, suffix]

    if len(normalized) > 12:
        split_remote_z = _split_modem_float_prefix(normalized[12])
        if split_remote_z is not None:
            remote_z_value, suffix = split_remote_z
            if suffix.upper() in _MODEM_COMPONENT_NAMES:
                normalized[12:13] = [remote_z_value, suffix]

    return normalized


def _normalize_modem_units_text(units_text: str) -> str:
    return re.sub(r"\s+", "", str(units_text).strip().lower())


def _modem_impedance_scale_from_units(units_text: str) -> float:
    normalized = _normalize_modem_units_text(units_text)
    if normalized == _MODEM_IMPEDANCE_UNITS_VMT:
        return 1.0 / float(EB_MV_KM_PER_NT_TO_EB_V_M_PER_T)
    return 1.0


def _read_modem_lines(
    lines: List[str],
    source_name: str,
    units: str = "km",
    swap_xy_to_internal: bool = True,
) -> MTDataset:
    dataset = MTDataset()
    stations_dict: Dict[str, StationData] = {}
    current_units_text = _MODEM_IMPEDANCE_UNITS_MVKM_NT
    current_impedance_scale = 1.0
    encountered_impedance_units: set[str] = set()
    current_block_name = ""
    wave_sign_impedance = "+"
    wave_sign_tipper = "+"
    wave_sign_magnetic = "+"

    logger.info("Reading ModEM content: %s (lines: %s)", source_name, len(lines))

    for i, raw_line in enumerate(lines):
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#"):
            dataset.metadata[f"header_{i}"] = line
            dataset.metadata.update(_parse_modem_model_metadata([line]))
            continue
        if line.startswith(">"):
            header_value = line[1:].strip()
            normalized_wave_sign = _normalize_wave_sign(header_value)
            if normalized_wave_sign is not None:
                if current_block_name == "Full_Vertical_Components":
                    wave_sign_tipper = normalized_wave_sign
                elif current_block_name == "Full_Interstation_TF":
                    wave_sign_magnetic = normalized_wave_sign
                else:
                    wave_sign_impedance = normalized_wave_sign
                continue
            if header_value.startswith("Full_"):
                current_block_name = header_value
            normalized_units = _normalize_modem_units_text(header_value)
            if normalized_units.startswith("[") and normalized_units.endswith("]"):
                current_units_text = header_value
                current_impedance_scale = _modem_impedance_scale_from_units(header_value)
                if normalized_units in {
                    _MODEM_IMPEDANCE_UNITS_MVKM_NT,
                    _MODEM_IMPEDANCE_UNITS_VMT,
                }:
                    encountered_impedance_units.add(normalized_units)
            continue

        try:
            parts = line.split()
            row = _parse_modem_transfer_function_parts(
                parts,
                units=units,
                swap_xy_to_internal=swap_xy_to_internal,
            )
            if row is None:
                continue

            period = float(row["period"])
            station_name = str(row["station_name"])
            lat = float(row["lat"])
            lon = float(row["lon"])
            x = float(row["x"])
            y = float(row["y"])
            z = float(row["z"])
            component_str = str(row["component_str"])
            real_val = float(row["real_val"])
            imag_val = float(row["imag_val"])
            error_val = float(row["error_val"])

            if component_str in {"ZXX", "ZXY", "ZYX", "ZYY"}:
                real_val *= current_impedance_scale
                imag_val *= current_impedance_scale
                error_val *= current_impedance_scale

            if station_name not in stations_dict:
                stations_dict[station_name] = StationData(
                    name=station_name,
                    lat=lat,
                    lon=lon,
                    x=x,
                    y=y,
                    z=z,
                    remote_name=str(row["remote_name"] or ""),
                    remote_lat=row["remote_lat"],
                    remote_lon=row["remote_lon"],
                    remote_elevation=row["remote_z"],
                )

            station = stations_dict[station_name]
            if row["remote_name"]:
                station.remote_name = str(row["remote_name"])
                station.remote_lat = row["remote_lat"]
                station.remote_lon = row["remote_lon"]
                station.remote_elevation = row["remote_z"]
            freq_data = next(
                (fd for fd in station.frequencies if abs(fd.period - period) < 1e-10),
                None,
            )
            if freq_data is None:
                freq_data = FrequencyData(period=period)
                station.frequencies.append(freq_data)

            component_data = ComponentData(
                period=period,
                component=Component(component_str),
                real=real_val,
                imag=imag_val,
                error=error_val,
            )
            _assign_component_to_frequency_data(freq_data, component_data)

        except (ValueError, IndexError):
            logger.exception("Error parsing line %s in %s", i + 1, source_name)
            continue

    dataset.stations = sorted(list(stations_dict.values()), key=lambda item: item.x)
    if encountered_impedance_units:
        dataset.metadata["impedance_units_encountered"] = ",".join(
            sorted(encountered_impedance_units)
        )
    dataset.metadata["impedance_units_internal"] = "[mV/km]/[nT]"
    dataset.metadata["wave_sign_impedance"] = wave_sign_impedance
    dataset.metadata["wave_sign_tipper"] = wave_sign_tipper
    dataset.metadata["wave_sign_magnetic"] = wave_sign_magnetic
    logger.info("Stations loaded from content: %s", len(dataset.stations))
    return dataset


def read_modem_file(
    filepath: str,
    units: str = "km",
    swap_xy_to_internal: bool = True,
) -> MTDataset:
    with open(filepath, "r", encoding="utf-8") as file:
        lines = file.readlines()
    return _read_modem_lines(
        lines,
        source_name=filepath,
        units=units,
        swap_xy_to_internal=swap_xy_to_internal,
    )


def read_modem_content(
    content: str,
    source_name: str = "uploaded.dat",
    units: str = "km",
    swap_xy_to_internal: bool = True,
) -> MTDataset:
    return _read_modem_lines(
        content.splitlines(),
        source_name=source_name,
        units=units,
        swap_xy_to_internal=swap_xy_to_internal,
    )


def get_dataset_summary(dataset: MTDataset) -> Dict[str, Any]:
    if not dataset.stations:
        return {"error": "No data"}

    all_periods = set()
    all_components = set()
    for station in dataset.stations:
        for freq in station.frequencies:
            all_periods.add(freq.period)
            if freq.zxx:
                all_components.add("ZXX")
            if freq.zxy:
                all_components.add("ZXY")
            if freq.zyx:
                all_components.add("ZYX")
            if freq.zyy:
                all_components.add("ZYY")
            if freq.tx:
                all_components.add("TX")
            if freq.ty:
                all_components.add("TY")
            if freq.mxx:
                all_components.add("MXX")
            if freq.mxy:
                all_components.add("MXY")
            if freq.myx:
                all_components.add("MYX")
            if freq.myy:
                all_components.add("MYY")

    coords = dataset.coordinates
    return {
        "stations_count": len(dataset.stations),
        "periods_count": len(all_periods),
        "period_range": (min(all_periods), max(all_periods)),
        "frequency_range": (1 / max(all_periods), 1 / min(all_periods)),
        "components": ordered_component_names(all_components),
        "x_range": (
            (coords[:, 0].min(), coords[:, 0].max()) if len(coords) > 0 else None
        ),
        "y_range": (
            (coords[:, 1].min(), coords[:, 1].max()) if len(coords) > 0 else None
        ),
        "z_range": (
            (coords[:, 2].min(), coords[:, 2].max()) if len(coords) > 0 else None
        ),
    }

