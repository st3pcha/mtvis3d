"""Residual statistics over saved inversion iterations (legacy MSF2GMT norms).

Observations are aligned once with every saved response (ModEM ``*_NNN.dat``,
FEMTIC ``result_*_iterN.csv``). Statistics are taken in the inverted data space
only: Re and Im of each component present in the observations, each part
normalized by the observed error (response errors are ignored).

For a vector v of length N (ranks counted from 1 on v sorted descending):
``L2 = sqrt(sum(v^2)/N)``, ``Q67 = w[clamp(int(0.33 N + 0.5), 1, N)]``,
``Q75 = w[clamp(int(0.25 N + 0.5), 1, N)]``, MED is the ordinary median.
Q33 and Q25 are the symmetric lower percentiles: ranks ``int(0.67 N + 0.5)``
and ``int(0.75 N + 0.5)``; Q90 and Q10 use ranks ``int(0.10 N + 0.5)`` and
``int(0.90 N + 0.5)``.
MSF = stat(|obs - mod|), ERR = stat(error), RMS = stat(|obs - mod| / error).
A grouped panel either shows its members separately or pools their individual
values (like OVERALL, which pools the r of all selected components).
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Optional

import numpy as np

from mtvis.i18n import join_messages, message, message_text
from mtvis.mt_data_structures import COMPONENT_DISPLAY_ORDER, Component, MTDataset

STATISTICS = ("Q10", "Q25", "Q33", "MED", "Q67", "Q75", "Q90", "L2")
# Only complex Re/Im data are supported. When inverted rho/phase are added,
# follow legacy MSF2GMT.FOR (DT_MSFE): compare log10(rho) with the error
# sigma/(ln10 * rho); wrap the phase difference (period 360°, 180° for EF)
# and cap the phase error at 90°.
PARTS = ("Re", "Im")
DEFAULT_Q67_FRACTION = 0.33
DEFAULT_Q75_FRACTION = 0.25
Q90_FRACTION = 0.10
DEFAULT_PERIOD_RTOL = 5.5e-6
IMPEDANCE_UNIT = "[mV/km]/[nT]"
DIMENSIONLESS_UNIT = "безразм."  # Legacy CSV unit, independent of the UI language.

# Panel groupings; "component_part" is one panel per component part.
GROUPINGS = ("component_part", "component", "main_additional", "type", "part", "single", "decade")
# Main components: off-diagonal impedance, diagonal interstation transfer function.
_MAIN_COMPONENTS = {"ZXY", "ZYX", "MXX", "MYY"}
_GROUP_TITLES = {
    "Z_main": message_text("history.panel_main", family="Z"),
    "Z_additional": message_text("history.panel_additional", family="Z"),
    "W": "W",
    "M_main": message_text("history.panel_main", family="M"),
    "M_additional": message_text("history.panel_additional", family="M"),
    "Z": "Z",
    "M": "M",
    "Re": "Re",
    "Im": "Im",
    "all": message_text("history.panel_all"),
}

_TRAILING_NUMBER = re.compile(r"_(\d+)(?=\.[^.]*$)")
_FEMTIC_ITERATION = re.compile(r"iter(\d+)", re.IGNORECASE)


@dataclass
class MisfitHistory:
    """Observations aligned with the saved responses of every iteration."""

    iterations: list[int]
    keys: list[tuple[str, float, str]]  # station, period, component
    observed: np.ndarray  # complex, (n_keys,)
    error: np.ndarray  # (n_keys,)
    modelled: np.ndarray  # complex, (n_iterations, n_keys)
    notes: list[str] = field(default_factory=list)
    source_type: str = "modem"

    @property
    def components(self) -> list[str]:
        present = {key[2] for key in self.keys}
        return [name for name in COMPONENT_DISPLAY_ORDER if name in present]

    @property
    def stations(self) -> list[str]:
        return sorted({key[0] for key in self.keys})

    @property
    def periods(self) -> list[float]:
        return sorted({key[1] for key in self.keys})


def iteration_from_filename(filename: str, source_type: str) -> Optional[int]:
    """ModEM: ``_NNN`` before the extension; FEMTIC: the number after ``iter``."""
    pattern = _FEMTIC_ITERATION if source_type == "femtic" else _TRAILING_NUMBER
    match = pattern.search(filename or "")
    return int(match.group(1)) if match else None


def _records(dataset: MTDataset) -> Iterable[tuple[str, float, str, complex, float]]:
    for station in dataset.stations:
        for frequency in station.frequencies:
            for component in Component:
                data = frequency.get_component(component)
                if data is not None:
                    yield station.name, float(frequency.period), component.value, data.complex_value, float(data.error)


def build_history(
    observed: MTDataset,
    responses: dict[int, MTDataset],
    period_rtol: float = DEFAULT_PERIOD_RTOL,
) -> MisfitHistory:
    """Align observations with each response by station name, component and period.

    A key is kept only if every iteration has exactly one response within
    ``period_rtol``; the rest are dropped with a note, so the selection is the
    same on all iterations.
    """
    if not responses:
        raise ValueError(message_text("history.no_responses"))
    notes = []
    obs_rows = []
    invalid_errors = 0
    for station, period, component, value, error in _records(observed):
        if not np.isfinite(error) or error <= 0 or not np.isfinite(value):
            invalid_errors += 1
            continue
        obs_rows.append((station, period, component, value, error))
    if invalid_errors:
        notes.append(message_text("history.invalid_observations", observations=invalid_errors))
    if not obs_rows:
        raise ValueError(message_text("history.no_observations"))

    iterations = sorted(responses)
    modelled = np.full((len(iterations), len(obs_rows)), np.nan, dtype=complex)
    for row_index, iteration in enumerate(iterations):
        grouped = defaultdict(list)
        for station, period, component, value, _error in _records(responses[iteration]):
            grouped[station, component].append((period, value))
        for key_index, (station, period, component, _value, _error) in enumerate(obs_rows):
            candidates = [
                value
                for model_period, value in grouped.get((station, component), ())
                if abs(model_period - period) <= period_rtol * max(model_period, period)
            ]
            if len(candidates) == 1:
                modelled[row_index, key_index] = candidates[0]

    kept = np.isfinite(modelled).all(axis=0)
    dropped = int((~kept).sum())
    if not kept.any():
        raise ValueError(message_text("history.no_matches"))
    if dropped:
        notes.append(message_text("history.dropped_observations", observations=dropped))
    obs_rows = [row for row, keep in zip(obs_rows, kept) if keep]
    return MisfitHistory(
        iterations=iterations,
        keys=[row[:3] for row in obs_rows],
        observed=np.array([row[3] for row in obs_rows], dtype=complex),
        error=np.array([row[4] for row in obs_rows], dtype=float),
        modelled=modelled[:, kept],
        notes=notes,
    )


def history_from_files(
    named_texts: list[tuple[str, str]],
    observed: Optional[MTDataset],
    period_rtol: float = DEFAULT_PERIOD_RTOL,
) -> MisfitHistory:
    """ModEM ``*_NNN.dat`` against ``observed``, or FEMTIC result CSVs (own Obs/SD columns)."""
    from mtvis.femtic_csv_loader import is_femtic_result_csv, load_femtic_result_csvs
    from mtvis.io_parsers import read_modem_content

    femtic_flags = {is_femtic_result_csv(text) for _name, text in named_texts}
    if len(femtic_flags) > 1:
        raise ValueError(message_text("history.mixed"))
    source_type = "femtic" if femtic_flags == {True} else "modem"

    by_iteration: dict[int, list[tuple[str, str]]] = defaultdict(list)
    ignored = []
    for name, text in named_texts:
        iteration = iteration_from_filename(name, source_type)
        if iteration is None:
            ignored.append(name)
        else:
            by_iteration[iteration].append((name, text))
    if not by_iteration:
        raise ValueError(message_text("history.no_iteration_names"))

    if source_type == "femtic":
        responses = {
            iteration: load_femtic_result_csvs([text for _name, text in files], which="cal")
            for iteration, files in by_iteration.items()
        }
        # Observed values and SD are the same in every iteration's files; take the first.
        first_files = by_iteration[min(by_iteration)]
        observed = load_femtic_result_csvs([text for _name, text in first_files], which="obs")
    else:
        if observed is None or not getattr(observed, "stations", None):
            raise ValueError(message_text("history.load_obs", tab=message("tabs.visualization")))
        duplicates = [iteration for iteration, files in by_iteration.items() if len(files) > 1]
        if duplicates:
            names = ", ".join(name for name, _text in by_iteration[duplicates[0]])
            raise ValueError(message_text("history.duplicate_responses", iteration=duplicates[0], files=names))
        responses = {
            iteration: read_modem_content(files[0][1], source_name=files[0][0])
            for iteration, files in by_iteration.items()
        }
    if observed is None or any(dataset is None for dataset in responses.values()):
        raise ValueError(message_text("history.unreadable_responses"))
    history = build_history(observed, responses, period_rtol=period_rtol)
    history.source_type = source_type
    if ignored:
        history.notes.append(message_text("history.ignored_files", files=join_messages(ignored[:5], ", ")))
    return history


def legacy_norms(
    values: np.ndarray,
    q67_fraction: float = DEFAULT_Q67_FRACTION,
    q75_fraction: float = DEFAULT_Q75_FRACTION,
) -> dict[str, np.ndarray]:
    """Q10, Q25, Q33, MED, Q67, Q75, Q90, L2 of each row of a nonnegative (n_rows, N) array."""
    v = np.atleast_2d(np.asarray(values, dtype=float))
    n = v.shape[1]
    if n == 0:
        raise ValueError(message_text("history.empty_norm"))
    descending = -np.sort(-v, axis=1)

    def rank_value(fraction):
        return descending[:, max(1, min(n, int(fraction * n + 0.5))) - 1]

    # Scaling by the row maximum keeps sqrt(mean(v^2)) free of overflow/underflow.
    scale = descending[:, 0]
    safe_scale = np.where(scale > 0, scale, 1.0)
    l2 = np.where(scale > 0, safe_scale * np.sqrt(np.mean((v / safe_scale[:, None]) ** 2, axis=1)), 0.0)
    return {
        "Q10": rank_value(1 - Q90_FRACTION),
        "Q25": rank_value(1 - q75_fraction),
        "Q33": rank_value(1 - q67_fraction),
        "MED": np.median(v, axis=1),
        "Q67": rank_value(q67_fraction),
        "Q75": rank_value(q75_fraction),
        "Q90": rank_value(Q90_FRACTION),
        "L2": l2,
    }


def component_unit(component: str) -> str:
    return IMPEDANCE_UNIT if component.startswith("Z") else DIMENSIONLESS_UNIT


def data_type(component: str) -> str:
    """Z, W (tipper TX/TY) or M."""
    return "W" if component.startswith("T") else component[0]


def component_label(component: str) -> str:
    """Z<sub>xy</sub>, W<sub>zx</sub>, M<sub>xx</sub> for Plotly text."""
    if component.startswith("T"):
        return f"W<sub>z{component[1:].lower()}</sub>"
    return f"{component[0]}<sub>{component[1:].lower()}</sub>"


def part_label(component: str, part: str) -> str:
    """Re(Z<sub>xy</sub>): the operator first."""
    return f"{part}({component_label(component)})"


def _panel_key(grouping: str, component: str, part: str, decade: int):
    kind = data_type(component)
    if grouping == "component_part":
        return f"{component}_{part}"
    if grouping == "component":
        return component
    if grouping == "main_additional":
        return kind if kind == "W" else f"{kind}_{'main' if component in _MAIN_COMPONENTS else 'additional'}"
    if grouping == "type":
        return kind
    if grouping == "part":
        return part
    if grouping == "single":
        return "all"
    if grouping == "decade":
        return decade
    raise ValueError(message_text("history.unknown_grouping", grouping=repr(grouping)))


def _panel_title(grouping: str, key, component: str, part: str) -> str:
    if grouping == "component_part":
        return part_label(component, part)
    if grouping == "component":
        return component_label(component)
    if grouping == "decade":
        return message_text("history.panel_decade", low=int(key), high=int(key + 1))
    return _GROUP_TITLES[key]


def history_statistics(
    history: MisfitHistory,
    *,
    components: Optional[Iterable[str]] = None,
    stations: Optional[Iterable[str]] = None,
    period_range: tuple[Optional[float], Optional[float]] = (None, None),
    iteration_range: tuple[Optional[float], Optional[float]] = (None, None),
    grouping: str = "component_part",
    combine: bool = False,
    split_units: bool = False,
    q67_fraction: float = DEFAULT_Q67_FRACTION,
    q75_fraction: float = DEFAULT_Q75_FRACTION,
) -> dict:
    """MSF/ERR/RMS norms per panel and RMS norms of OVERALL.

    Members are ``<component>_<part>`` selections. A panel gathers the members
    of one group of ``grouping``; with ``combine`` its single series pools the
    members' individual values, otherwise each member is its own series.
    ``split_units`` keeps impedance and dimensionless members in separate
    panels (MSF/ERR are in data units). ``full_rms`` is the L2 of all r of the
    whole aligned set (no filters, all iterations): the native log RMS.
    """
    residual = history.observed[None, :] - history.modelled
    parts = {"Re": np.abs(residual.real), "Im": np.abs(residual.imag)}
    error = history.error

    full_r = np.concatenate([parts["Re"] / error, parts["Im"] / error], axis=1)
    full_rms = legacy_norms(full_r)["L2"]

    iterations = np.asarray(history.iterations)
    low, high = iteration_range
    iteration_mask = np.ones(len(iterations), dtype=bool)
    if low is not None:
        iteration_mask &= iterations >= low
    if high is not None:
        iteration_mask &= iterations <= high
    if not iteration_mask.any():
        raise ValueError(message_text("history.empty_iterations"))

    wanted_components = set(components) if components else None
    wanted_stations = set(stations) if stations else None
    period_low, period_high = period_range
    key_mask = np.array(
        [
            (wanted_components is None or component in wanted_components)
            and (wanted_stations is None or station in wanted_stations)
            and (period_low is None or period >= period_low)
            and (period_high is None or period <= period_high)
            for station, period, component in history.keys
        ],
        dtype=bool,
    )
    if not key_mask.any():
        raise ValueError(message_text("history.empty_selection"))

    norm_kwargs = dict(q67_fraction=q67_fraction, q75_fraction=q75_fraction)
    key_components = np.array([key[2] for key in history.keys])
    key_decades = np.floor(np.log10([key[1] for key in history.keys]) + 1e-9).astype(int)
    iteration_count = int(iteration_mask.sum())
    by_decade = grouping == "decade"

    panels: dict = {}
    pooled = []
    for component in history.components:
        component_mask = key_mask & (key_components == component)
        decades = sorted(set(key_decades[component_mask])) if by_decade else [None]
        for decade in decades:
            mask = component_mask & (key_decades == decade) if by_decade else component_mask
            if not mask.any():
                continue
            unit = component_unit(component)
            e = np.broadcast_to(error[mask], (iteration_count, int(mask.sum())))
            for part in PARTS:
                d = parts[part][iteration_mask][:, mask]
                pooled.append(d / e)
                key = _panel_key(grouping, component, part, decade)
                panel_id = (key, unit) if split_units else key
                panel = panels.setdefault(
                    panel_id,
                    {
                        "name": f"{key}",
                        "title": _panel_title(grouping, key, component, part),
                        "units": set(),
                        "kinds": [],
                        "members": [],
                    },
                )
                panel["units"].add(unit)
                if data_type(component) not in panel["kinds"]:
                    panel["kinds"].append(data_type(component))
                label = part if grouping == "component" else part_label(component, part)
                panel["members"].append((f"{component}_{part}", label, d, e, component, part))
    if by_decade:
        panels = dict(sorted(panels.items(), key=lambda item: item[0] if not split_units else (item[0][1], item[0][0])))
    if grouping == "main_additional":
        order = list(_GROUP_TITLES)
        panels = dict(sorted(panels.items(), key=lambda item: order.index(item[1]["name"])))

    def series(name, label, d, e, component=None, part=None):
        return {
            "name": name,
            "label": label,
            "component": component,
            "part": part,
            "N": int(d.shape[1]),
            "MSF": legacy_norms(d, **norm_kwargs),
            "ERR": legacy_norms(e, **norm_kwargs),
            "RMS": legacy_norms(d / e, **norm_kwargs),
        }

    result_panels = []
    for panel_id, panel in panels.items():
        units = sorted(panel["units"])
        title = panel["title"]
        if split_units and grouping in ("part", "single", "decade"):
            title = join_messages((title, ", ".join(panel["kinds"])), " · ")
        members = panel["members"]
        if combine and len(members) > 1:
            d = np.concatenate([member[2] for member in members], axis=1)
            e = np.concatenate([np.asarray(member[3]) for member in members], axis=1)
            panel_series = [series(panel["name"], title, d, e)]
        else:
            panel_series = [series(*member) for member in members]
        result_panels.append(
            {
                "name": panel["name"],
                "title": title,
                "unit": units[0] if len(units) == 1 else None,
                "N": sum(item["N"] for item in panel_series),
                "series": panel_series,
            }
        )
    overall = np.concatenate(pooled, axis=1)
    return {
        "iterations": iterations[iteration_mask].tolist(),
        "grouping": grouping,
        "panels": result_panels,
        "overall": {"N": int(overall.shape[1]), "RMS": legacy_norms(overall, **norm_kwargs)},
        "all_iterations": iterations.tolist(),
        "full_rms": full_rms,
        "full_N": int(full_r.shape[1]),
        "selection_is_full": bool(key_mask.all()),
    }


def statistics_table_rows(statistics: dict) -> list[dict]:
    """Flat rows (iteration × panel × series) for CSV export."""
    rows = []
    entries = [
        (panel["name"], item, panel["unit"] or "") for panel in statistics["panels"] for item in panel["series"]
    ]
    entries.append(("OVERALL", {"name": "OVERALL", **statistics["overall"]}, DIMENSIONLESS_UNIT))
    for panel_name, item, unit in entries:
        for index, iteration in enumerate(statistics["iterations"]):
            row = {"iteration": iteration, "panel": panel_name, "series": item["name"], "unit": unit, "N": item["N"]}
            for quantity in ("MSF", "ERR", "RMS"):
                if quantity in item:
                    for stat in STATISTICS:
                        row[f"{quantity}_{stat}"] = float(item[quantity][stat][index])
            rows.append(row)
    return rows


def compare_with_log(statistics: dict, log_rows: list[dict]) -> Optional[dict]:
    """Recalculated native RMS against the RMS printed in .log / .cnv."""
    sessions = defaultdict(set)
    log_rms = {}
    for row in log_rows:
        if row.get("event") not in {None, "accepted"}:
            continue
        iteration = int(row["iteration"])
        if "session" in row:
            sessions[iteration].add(row["session"])
        if row.get("rms") is not None:
            log_rms[iteration] = row["rms"]
    pairs = [
        (iteration, float(rms), log_rms[iteration])
        for iteration, rms in zip(statistics["all_iterations"], statistics["full_rms"])
        if iteration in log_rms and len(sessions[iteration]) <= 1
    ]
    if not pairs:
        return None
    differences = [abs(rms - logged) for _iteration, rms, logged in pairs]
    return {
        "iterations": [pair[0] for pair in pairs],
        "log_rms": [pair[2] for pair in pairs],
        "count": len(pairs),
        "max_difference": max(differences),
    }
