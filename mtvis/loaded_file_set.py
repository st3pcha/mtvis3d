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


def file_set_warnings(state: dict[str, Any]) -> list[str]:
    grid = state.get("cache_dataset")
    obs = state.get("obs_data")
    mod = state.get("model_data")
    file_info = state.get("file_info") or {}
    warnings: list[str] = []

    stale = [slot for slot in DATA_SLOTS if slot in (state.get("data_from_other_grid") or ())]
    if stale:
        what = {
            ("obs",): "Наблюденные данные",
            ("mod",): "Модельные данные",
            ("obs", "mod"): "Наблюденные и модельные данные",
        }[tuple(stale)]
        warnings.append(f"{what} остались от модели другого размера")

    if grid is not None:
        for slot, dataset in (("obs", obs), ("mod", mod)):
            if dataset is None or not dataset.stations or (slot == "mod" and _is_femtic_csv(dataset)):
                continue
            outside, total = _stations_outside_grid(grid, dataset)
            if outside:
                warnings.append(
                    f"Вне модели (по горизонтали): {_number(outside)} из "
                    f"{_of_count(total, 'пункта', 'пунктов')} {_SLOT_NAMES_GENITIVE[slot]}"
                )

    if obs is not None and mod is not None and obs.stations and mod.stations:
        warnings.extend(_station_pair_warning(obs, mod))
        obs_periods = _unique_log_periods(obs)
        mod_periods = _unique_log_periods(mod)
        common = _common_period_count(obs_periods, mod_periods)
        if not (obs_periods.size == mod_periods.size == common):
            warnings.append(
                "Периоды наблюденных и модельных данных различаются: "
                f"{_number(obs_periods.size)} и {_number(mod_periods.size)}, общих {_number(common)}"
            )

    if mod is not None and mod.stations and _is_femtic_csv(mod):
        if obs is None or not obs.stations:
            warnings.append(
                "Модельные данные FEMTIC без координат: загрузите наблюденные данные (observe.dat)"
            )
        else:
            missing = int(np.count_nonzero(~np.isfinite(_station_xy(mod)).all(axis=1)))
            if missing:
                warnings.append(
                    f"Модельные данные FEMTIC: у {_number(missing)} из "
                    f"{_of_count(len(mod.stations), 'пункта', 'пунктов')} нет координат "
                    "(нет таких имен в наблюденных данных)"
                )

    axis_orders = {
        slot: info["axis_order"]
        for slot in ("grid", "obs", "mod")
        if (info := file_info.get(slot)) and info.get("axis_order")
    }
    if len(set(axis_orders.values())) > 1:
        warnings.append(
            "Направление оси X различается: "
            + ", ".join(
                f"{_SLOT_NAMES_LOWER[slot]} — {_AXIS_X_DIRECTION.get(order, order)}"
                for slot, order in axis_orders.items()
            )
        )

    iterations = {
        slot: tokens
        for slot in ("grid", "mod")
        if (info := file_info.get(slot)) and (tokens := _iteration_tokens(info.get("names") or []))
    }
    if len({number for tokens in iterations.values() for number, _token in tokens}) > 1:
        warnings.append(
            "Номера итераций в именах файлов различаются: "
            + ", ".join(
                f"{_SLOT_NAMES_LOWER[slot]} — " + ", ".join(token for _value, token in tokens)
                for slot, tokens in iterations.items()
            )
        )
    return warnings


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


def _station_pair_warning(obs, mod) -> list[str]:
    pairs = len(match_station_pairs_by_xy(mod.stations, obs.stations).pairs)
    n_obs, n_mod = len(obs.stations), len(mod.stations)
    if pairs >= max(n_obs, n_mod):
        return []
    verb = _plural(pairs, "совпадает", "совпадают", "совпадают")
    if n_obs == n_mod:
        return [f"По координатам {verb} {_number(pairs)} из {_of_count(n_obs, 'пункта', 'пунктов')}"]
    return [
        f"По координатам {verb} {_count(pairs, 'пункт', 'пункта', 'пунктов')} из "
        f"{_number(n_mod)} {_plural(n_mod, 'модельного', 'модельных', 'модельных')} и "
        f"{_number(n_obs)} {_plural(n_obs, 'наблюденного', 'наблюденных', 'наблюденных')}"
    ]


# --- Panel --------------------------------------------------------------------------


def _grid_details(grid) -> str:
    cells = _count(grid.GetNumberOfCells(), "ячейка", "ячейки", "ячеек")
    if grid.IsA("vtkRectilinearGrid"):
        nx, ny, nz = (max(n - 1, 0) for n in grid.GetDimensions())
        return f"{cells} · сетка {nx}×{ny}×{nz}"
    types = set(_distinct_cell_types(grid))
    if types == {_VTK_TETRA}:
        kind = "тетраэдры"
    elif types and types <= _VTK_HEXAHEDRON_TYPES:
        kind = "гексаэдры"
    else:
        kind = "смешанные ячейки"
    return f"{cells} · {kind}, {_count(grid.GetNumberOfPoints(), 'узел', 'узла', 'узлов')}"


def _data_details(dataset, n_files: int) -> str:
    parts = []
    if _is_femtic_csv(dataset):
        parts.append(f"FEMTIC CSV, {_count(n_files, 'файл', 'файла', 'файлов')}")
    parts.append(_count(len(dataset.stations), "пункт", "пункта", "пунктов"))
    parts.append(_count(_unique_log_periods(dataset).size, "период", "периода", "периодов"))
    return " · ".join(parts)


def _names_text(names: list[str]) -> str:
    shown = ", ".join(names[:_MAX_LISTED_NAMES])
    rest = len(names) - _MAX_LISTED_NAMES
    return f"{shown} и еще {rest}" if rest > 0 else shown


def _slot_row(slot: str, state: dict[str, Any]) -> list:
    data = state.get(_SLOT_DATA_KEYS[slot])
    info = (state.get("file_info") or {}).get(slot)
    title = html.Span(_SLOT_TITLES[slot], style={"fontWeight": 500})
    if data is None or info is None:
        return [html.Div([title, html.Span(f" — {_NOT_LOADED[slot]}", style={"color": "#6b7280"})])]

    names = list(info.get("names") or [])
    modified = info.get("modified")
    header = [title]
    if modified:
        header.append(
            html.Span(
                datetime.fromtimestamp(modified).strftime("%d.%m.%Y %H:%M"),
                title="Дата изменения файла",
                style=_MUTED_STYLE,
            )
        )
    details = _grid_details(data) if slot == "grid" else _data_details(data, len(names))
    size_line = [_file_size(int(info.get("size_bytes") or 0))]
    if info.get("axis_order"):
        size_line.append(f"оси: X — {_AXIS_X_DIRECTION.get(info['axis_order'], info['axis_order'])}")

    rows = [
        html.Div(header, style={"display": "flex", "justifyContent": "space-between", "gap": "8px"}),
        html.Div(_names_text(names), style=_WRAP_STYLE),
    ]
    if info.get("folder"):
        rows.append(html.Div(info["folder"], style={**_MUTED_STYLE, **_WRAP_STYLE}))
    rows.append(html.Div(details, style=_MUTED_STYLE))
    rows.append(html.Div(" · ".join(size_line), style=_MUTED_STYLE))
    return rows


def build_file_set_panel(state: dict[str, Any] | None) -> list:
    """Children of the file-set box: three rows, then the red warnings."""
    state = state or {}
    children: list = []
    for slot in ("grid", "obs", "mod"):
        if children:
            children.append(html.Div(style=_SEPARATOR_STYLE))
        children.extend(_slot_row(slot, state))
        if slot == "obs":
            metadata = state.get("station_metadata")
            count = len(metadata.records) if metadata else 0
            observed = state.get("obs_data")
            is_femtic = observed is not None and observed.metadata.get("source_format") == "FEMTIC_observe"
            if not is_femtic and not state.get("station_metadata_error"):
                continue
            named_points = len({row["station_index"] for row in metadata.records.values()
                                if row["site_name"]}) if metadata else 0
            summary = (
                f"{_count(named_points, 'пункт', 'пункта', 'пунктов')}, применены"
                if named_points else ("нет подтверждённых имён" if count else "не загружены")
            )
            if named_points and observed is not None and named_points < len(observed.stations):
                summary += f" (из {len(observed.stations)})"
            children.append(html.Div(f"Имена пунктов МТЗ — {summary}", style=_MUTED_STYLE))
            issues = list(metadata.issues) if metadata else []
            if state.get("station_metadata_error"):
                issues.insert(0, state["station_metadata_error"])
            if issues:
                children.append(html.Div(
                    "; ".join(issues[:3]) + (f"; ещё {len(issues) - 3}" if len(issues) > 3 else ""),
                    title="\n".join(issues), style={**_WARNING_STYLE, "overflowWrap": "anywhere"},
                ))
    warnings = file_set_warnings(state)
    if warnings:
        children.append(html.Div(style=_SEPARATOR_STYLE))
        children.extend(html.Div(text, style=_WARNING_STYLE) for text in warnings)
    return children
