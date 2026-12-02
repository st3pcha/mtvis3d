"""File-set panel of «Загрузка данных»: what is loaded and red warnings about mixed files.

Read-only: nothing here changes the loaded data. File names are used for orientation
only (the iteration-number warning); every other check compares data and geometry.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

import numpy as np
from dash import html

from mtvis.station_matching import match_station_pairs_by_xy
from mtvis.i18n import MessageText, join_messages, message, render_message
from mtvis.visualization_i18n import bound_text

DATA_SLOTS = ("obs", "mod")
_SLOT_TITLES = {"grid": "Модель", "obs": "Наблюденные данные", "mod": "Модельные данные"}
_SLOT_NAMES_LOWER = {"grid": "модель", "obs": "наблюденные данные", "mod": "модельные данные"}
_NOT_LOADED = {"grid": "не загружена", "obs": "не загружены", "mod": "не загружены"}
_SLOT_NAMES_GENITIVE = {"obs": "наблюденных данных", "mod": "модельных данных"}
_AXIS_X_DIRECTION = {"north_east": "север", "east_north": "восток"}
_SLOT_DATA_KEYS = {"grid": "cache_dataset", "obs": "obs_data", "mod": "model_data"}

# Grids of "the same size" may differ by output precision of the writing program.
_GRID_SIZE_RELATIVE_TOLERANCE = 1e-5
# Periods closer than this in log10 (about 0.2 %) are the same period.
_PERIOD_LOG10_TOLERANCE = 1e-3
_ITERATION_PATTERN = re.compile(r"(?:iter|NLCG_)(\d+)", re.IGNORECASE)
_MAX_LISTED_NAMES = 3
_VTK_TETRA = 10
_VTK_HEXAHEDRON_TYPES = {11, 12}  # voxel, hexahedron

_MUTED_STYLE = {"color": "#6b7280", "fontSize": "12px"}
_WRAP_STYLE = {"wordBreak": "break-all"}
_SEPARATOR_STYLE = {"borderTop": "1px solid #e5e7eb", "margin": "6px 0"}
_WARNING_STYLE = {"color": "#b91c1c", "fontSize": "12px", "marginTop": "3px"}


# --- Grid size --------------------------------------------------------------------


def grid_size_signature(dataset) -> dict[str, Any] | None:
    """What decides "same size": rectilinear edges, or cell types + count + bounds."""
    if dataset is None:
        return None
    from vtk.util.numpy_support import vtk_to_numpy

    bounds = np.asarray(dataset.GetBounds(), dtype=float)
    if dataset.IsA("vtkRectilinearGrid"):
        edges = tuple(
            vtk_to_numpy(coords).astype(float, copy=True)
            for coords in (
                dataset.GetXCoordinates(),
                dataset.GetYCoordinates(),
                dataset.GetZCoordinates(),
            )
        )
        return {"kind": "rectilinear", "edges": edges, "bounds": bounds}
    return {
        "kind": "cells",
        "cell_types": _distinct_cell_types(dataset),
        "n_cells": int(dataset.GetNumberOfCells()),
        "bounds": bounds,
    }


def same_grid_size(first: dict[str, Any], second: dict[str, Any]) -> bool:
    if first["kind"] != second["kind"]:
        return False
    extent = float(np.max(first["bounds"][1::2] - first["bounds"][0::2]))
    atol = _GRID_SIZE_RELATIVE_TOLERANCE * max(extent, 1e-12)

    def close(a: np.ndarray, b: np.ndarray) -> bool:
        return a.shape == b.shape and bool(np.allclose(a, b, rtol=0.0, atol=atol))

    if first["kind"] == "rectilinear":
        return all(close(a, b) for a, b in zip(first["edges"], second["edges"]))
    return (
        first["cell_types"] == second["cell_types"]
        and first["n_cells"] == second["n_cells"]
        and close(first["bounds"], second["bounds"])
    )


def _distinct_cell_types(dataset) -> tuple[int, ...]:
    types = dataset.GetDistinctCellTypesArray()
    return tuple(sorted(int(types.GetValue(i)) for i in range(types.GetNumberOfTuples())))


# --- Russian wording ----------------------------------------------------------------


def _plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(int(n)) % 100
    if 11 <= n <= 14:
        return many
    n %= 10
    if n == 1:
        return one
    if 2 <= n <= 4:
        return few
    return many


def _count(n: int, one: str, few: str, many: str) -> str:
    return f"{_number(n)} {_plural(n, one, few, many)}"


def _of_count(n: int, singular: str, plural: str) -> str:
    """Genitive after «из»: «из 21 пункта», «из 119 пунктов»."""
    return f"{_number(n)} {_plural(n, singular, plural, plural)}"


def _number(n: int) -> str:
    return f"{int(n):,}".replace(",", " ")


def _file_size(size_bytes: int) -> str:
    if size_bytes >= 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f}".replace(".", ",") + " МБ"
    return f"{max(1, round(size_bytes / 1024))} КБ"


# --- Data summaries -----------------------------------------------------------------


def _unique_log_periods(dataset) -> np.ndarray:
    periods = np.asarray(
        [freq.period for station in dataset.stations for freq in station.frequencies],
        dtype=float,
    )
    logs = np.sort(np.log10(periods[np.isfinite(periods) & (periods > 0.0)]))
    if logs.size == 0:
        return logs
    keep = np.concatenate([[True], np.diff(logs) > _PERIOD_LOG10_TOLERANCE])
    return logs[keep]


def _common_period_count(first: np.ndarray, second: np.ndarray) -> int:
    if first.size == 0 or second.size == 0:
        return 0
    index = np.searchsorted(second, first)
    above = second[np.clip(index, 0, second.size - 1)]
    below = second[np.clip(index - 1, 0, second.size - 1)]
    nearest = np.minimum(np.abs(first - above), np.abs(first - below))
    return int(np.count_nonzero(nearest <= _PERIOD_LOG10_TOLERANCE))


def _station_xy(dataset) -> np.ndarray:
    return np.asarray([(station.x, station.y) for station in dataset.stations], dtype=float).reshape(-1, 2)


def _is_femtic_csv(dataset) -> bool:
    return dataset.metadata.get("source_format") == "FEMTIC_result_csv"


def _iteration_tokens(names: list[str]) -> list[tuple[int, str]]:
    found = {}
    for name in names:
        for match in _ITERATION_PATTERN.finditer(name or ""):
            found.setdefault(int(match.group(1)), match.group(0))
    return sorted(found.items())


# --- Warnings -----------------------------------------------------------------------


def file_set_warnings(
    state: dict[str, Any], *, as_messages: bool = False,
) -> list[str] | list[dict[str, Any]]:
    grid = state.get("cache_dataset")
    obs = state.get("obs_data")
    mod = state.get("model_data")
    file_info = state.get("file_info") or {}
    warnings: list[dict] = []

    stale = [slot for slot in DATA_SLOTS if slot in (state.get("data_from_other_grid") or ())]
    if stale:
        warnings.append(message("vis.files.stale", what=message("vis.files.stale." + "_".join(stale))))

    if grid is not None:
        for slot, dataset in (("obs", obs), ("mod", mod)):
            if dataset is None or not dataset.stations or (slot == "mod" and _is_femtic_csv(dataset)):
                continue
            outside, total = _stations_outside_grid(grid, dataset)
            if outside:
                warnings.append(
                    message("vis.files.outside", outside=_number(outside),
                            total=_count_message(total, "of_stations"),
                            source=message(f"vis.files.source.{slot}"))
                )

    if obs is not None and mod is not None and obs.stations and mod.stations:
        warnings.extend(_station_pair_warning(obs, mod))
        obs_periods = _unique_log_periods(obs)
        mod_periods = _unique_log_periods(mod)
        common = _common_period_count(obs_periods, mod_periods)
        if not (obs_periods.size == mod_periods.size == common):
            warnings.append(
                message("vis.files.period_mismatch", observed=_number(obs_periods.size),
                        modelled=_number(mod_periods.size), common=_number(common))
            )

    if mod is not None and mod.stations and _is_femtic_csv(mod):
        if obs is None or not obs.stations:
            warnings.append(
                message("vis.files.femtic_without_obs")
            )
        else:
            missing = int(np.count_nonzero(~np.isfinite(_station_xy(mod)).all(axis=1)))
            if missing:
                warnings.append(
                    message("vis.files.missing_coordinates", missing=_number(missing),
                            total=_count_message(len(mod.stations), "of_stations"))
                )

    axis_orders = {
        slot: info["axis_order"]
        for slot in ("grid", "obs", "mod")
        if (info := file_info.get(slot)) and info.get("axis_order")
    }
    if len(set(axis_orders.values())) > 1:
        details = []
        for slot, order in axis_orders.items():
            if details:
                details.append(", ")
            details.extend([message(f"vis.files.lower.{slot}"), " — ",
                            message(f"vis.files.axis.{order}") if order in _AXIS_X_DIRECTION else order])
        warnings.append(message("vis.files.axis_mismatch", details=details))

    iterations = {
        slot: tokens
        for slot in ("grid", "mod")
        if (info := file_info.get(slot)) and (tokens := _iteration_tokens(info.get("names") or []))
    }
    if len({number for tokens in iterations.values() for number, _token in tokens}) > 1:
        details = []
        for slot, tokens in iterations.items():
            if details:
                details.append(", ")
            details.extend([message(f"vis.files.lower.{slot}"), " — ",
                            ", ".join(token for _value, token in tokens)])
        warnings.append(message("vis.files.iteration_mismatch", details=details))
    return warnings if as_messages else [render_message(value, "ru") for value in warnings]


def _stations_outside_grid(grid, dataset) -> tuple[int, int]:
    xy = _station_xy(dataset)
    xy = xy[np.isfinite(xy).all(axis=1)]
    x_min, x_max, y_min, y_max = np.asarray(grid.GetBounds(), dtype=float)[:4]
    tolerance = 1e-6 * max(x_max - x_min, y_max - y_min, 1e-12)
    inside = (
        (xy[:, 0] >= x_min - tolerance)
        & (xy[:, 0] <= x_max + tolerance)
        & (xy[:, 1] >= y_min - tolerance)
        & (xy[:, 1] <= y_max + tolerance)
    )
    return int(np.count_nonzero(~inside)), int(xy.shape[0])


def _station_pair_warning(obs, mod) -> list[dict]:
    pairs = len(match_station_pairs_by_xy(mod.stations, obs.stations).pairs)
    n_obs, n_mod = len(obs.stations), len(mod.stations)
    if pairs >= max(n_obs, n_mod):
        return []
    verb = message("vis.files.match_verb", count=pairs)
    if n_obs == n_mod:
        return [message("vis.files.pairs_equal", verb=verb, pairs=_number(pairs),
                        total=_count_message(n_obs, "of_stations"))]
    return [
        message("vis.files.pairs_different", verb=verb, pairs=_count_message(pairs, "stations"),
                modelled=_count_message(n_mod, "modelled"), observed=_count_message(n_obs, "observed"))
    ]


# --- Panel --------------------------------------------------------------------------


def _count_message(count, noun):
    return message(f"vis.files.count.{noun}", count=int(count), number=_number(count))


def _grid_details(grid):
    cells = _count_message(grid.GetNumberOfCells(), "cells")
    if grid.IsA("vtkRectilinearGrid"):
        nx, ny, nz = (max(n - 1, 0) for n in grid.GetDimensions())
        return message("vis.files.grid", cells=cells, nx=nx, ny=ny, nz=nz)
    types = set(_distinct_cell_types(grid))
    if types == {_VTK_TETRA}:
        kind = "tetra"
    elif types and types <= _VTK_HEXAHEDRON_TYPES:
        kind = "hexa"
    else:
        kind = "mixed"
    return message("vis.files.unstructured", cells=cells, kind=message(f"vis.files.{kind}"),
                   nodes=_count_message(grid.GetNumberOfPoints(), "nodes"))


def _data_details(dataset, n_files: int):
    parts = []
    if _is_femtic_csv(dataset):
        parts.extend(["FEMTIC CSV, ", _count_message(n_files, "files"), " · "])
    parts.extend([_count_message(len(dataset.stations), "stations"), " · ",
                  _count_message(_unique_log_periods(dataset).size, "periods")])
    return parts


def _names_text(names: list[str]):
    shown = join_messages(names[:_MAX_LISTED_NAMES], ", ")
    rest = len(names) - _MAX_LISTED_NAMES
    return message("vis.files.more_names", shown=shown, rest=rest) if rest > 0 else shown


def _slot_row(slot: str, state: dict[str, Any], locale: str) -> list:
    data = state.get(_SLOT_DATA_KEYS[slot])
    info = (state.get("file_info") or {}).get(slot)
    title = bound_text(message({"grid": "vis.model", "obs": "vis.observed", "mod": "vis.modelled"}[slot]),
                       f"files-{slot}-title", locale=locale, style={"fontWeight": 500})
    if data is None or info is None:
        return [html.Div([title, bound_text(message(f"vis.files.not_loaded.{slot}"),
                                           f"files-{slot}-empty", locale=locale, style={"color": "#6b7280"})])]

    names = list(info.get("names") or [])
    modified = info.get("modified")
    header = [title]
    if modified:
        header.append(
            bound_text(
                datetime.fromtimestamp(modified).strftime("%d.%m.%Y %H:%M"),
                f"files-{slot}-modified",
                locale=locale,
                title=message("vis.files.modified"),
                style=_MUTED_STYLE,
            )
        )
    details = _grid_details(data) if slot == "grid" else _data_details(data, len(names))
    size = int(info.get("size_bytes") or 0)
    size_line = [message("vis.files.size_mb", value=f"{size / (1024 * 1024):.1f}".replace(".", ","))
                 if size >= 1024 * 1024 else message("vis.files.size_kb", value=max(1, round(size / 1024)))]
    if info.get("axis_order"):
        order = info["axis_order"]
        size_line.extend([" · ", message("vis.files.file_axis", direction=message(f"vis.files.axis.{order}")
                                        if order in _AXIS_X_DIRECTION else order)])

    rows = [
        html.Div(header, style={"display": "flex", "justifyContent": "space-between", "gap": "8px"}),
        html.Div(bound_text(_names_text(names), f"files-{slot}-names", locale=locale,
                            defer=any(isinstance(name, MessageText) for name in names)),
                 style=_WRAP_STYLE),
    ]
    if info.get("folder"):
        rows.append(html.Div(info["folder"], style={**_MUTED_STYLE, **_WRAP_STYLE}))
    rows.append(html.Div(bound_text(details, f"files-{slot}-details", locale=locale), style=_MUTED_STYLE))
    rows.append(html.Div(bound_text(size_line, f"files-{slot}-size", locale=locale), style=_MUTED_STYLE))
    return rows


def build_file_set_panel(state: dict[str, Any] | None, locale: str = "ru") -> list:
    """Children of the file-set box: three rows, then the red warnings."""
    state = state or {}
    children: list = []
    for slot in ("grid", "obs", "mod"):
        if children:
            children.append(html.Div(style=_SEPARATOR_STYLE))
        children.extend(_slot_row(slot, state, locale))
        if slot == "obs":
            metadata = state.get("station_metadata")
            count = len(metadata.records) if metadata else 0
            observed = state.get("obs_data")
            is_femtic = observed is not None and observed.metadata.get("source_format") == "FEMTIC_observe"
            if not is_femtic and not state.get("station_metadata_error"):
                continue
            named_points = len({row["station_index"] for row in metadata.records.values()
                                if row["site_name"]}) if metadata else 0
            summary = (message("vis.files.names_applied", points=_count_message(named_points, "stations"))
                       if named_points else message("vis.files.names_unconfirmed" if count else "vis.files.names_empty"))
            if named_points and observed is not None and named_points < len(observed.stations):
                summary = [summary, message("vis.files.names_total", total=len(observed.stations))]
            children.append(html.Div(bound_text(message("vis.files.names_summary", summary=summary),
                                                "files-station-names", locale=locale), style=_MUTED_STYLE))
            issues = list(metadata.issues) if metadata else []
            if state.get("station_metadata_error"):
                issues.insert(0, state["station_metadata_error"])
            if issues:
                children.append(html.Div(
                    bound_text([join_messages(issues[:3], "; "), message("vis.files.more_issues", rest=len(issues) - 3)
                                if len(issues) > 3 else ""], "files-name-issues", defer=True,
                               title=join_messages(issues)),
                    style={**_WARNING_STYLE, "overflowWrap": "anywhere"},
                ))
    warnings = file_set_warnings(state, as_messages=True)
    if warnings:
        children.append(html.Div(style=_SEPARATOR_STYLE))
        children.extend(html.Div(bound_text(text, f"files-warning-{index}", locale=locale), style=_WARNING_STYLE)
                        for index, text in enumerate(warnings))
    return children
