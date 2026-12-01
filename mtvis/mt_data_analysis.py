import math
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from mtvis.mt_data_structures import MTDataset, Component, StationData
from mtvis.station_matching import match_station_pairs_by_xy
import numpy as np


_NLCG_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[EeDd][+-]?[0-9]+)?")
_NLCG_FIELD = re.compile(r"(?<!\S)([a-z][a-z0-9_]*)\s*=", re.IGNORECASE)
_NLCG_TAG = re.compile(r"^(start|with|to|startls|quadls|cubicls|relax)\s*:", re.IGNORECASE)
_NLCG_COMPLETED_PATTERN = re.compile(r"^Completed\s+NLCG\s+iteration\s+([0-9]+)$", re.IGNORECASE)
_NLCG_END = re.compile(r"^(?:[0-9]+\s+)?NLCG iterations\b", re.IGNORECASE)
_MODEM_OPTIMIZER = re.compile(r"(?:^|\s)-I\s+(NLCG|DCG|L-?BFGS)\b", re.IGNORECASE)
_OTHER_COMPLETED = re.compile(r"^Completed\s+(?:DCG|L-?BFGS)\s+iteration\b", re.IGNORECASE)
_NLCG_TIMER_PATTERN = re.compile(
    r"^Timer:\s*'\s*NLCG Iteration\s*'\s+Elapsed Time:\s*"
    r"([0-9]+):([0-5][0-9]):([0-5][0-9]):([0-9]{1,9})$"
)


def _finite_float(text: str) -> float | None:
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(value):
        return None
    return value


def _nlcg_state(fields: str, *, next_search: bool) -> dict[str, Any]:
    assignments = list(_NLCG_FIELD.finditer(fields))
    printed = {}
    for index, field in enumerate(assignments):
        stop = assignments[index + 1].start() if index + 1 < len(assignments) else len(fields)
        tokens = fields[field.end():stop].split()
        if tokens:
            printed[field[1].lower()] = tokens[0]
    values = {}
    for key in ("f", "m2", "rms", "lambda", "alpha"):
        token = printed.get(key, "")
        target = "alpha_next" if key == "alpha" and next_search else key
        values[target] = _finite_float(token.lower().replace("d", "e")) if _NLCG_NUMBER.fullmatch(token) else None
    rms, lambda_value, m2 = (values[key] for key in ("rms", "lambda", "m2"))
    rms_squared = rms * rms if rms is not None else None
    weighted_penalty = lambda_value * m2 if lambda_value is not None and m2 is not None else None
    return {
        **values,
        "printed": printed,
        "rms_squared": rms_squared if rms_squared is not None and math.isfinite(rms_squared) else None,
        "weighted_model_penalty": (
            weighted_penalty if weighted_penalty is not None and math.isfinite(weighted_penalty) else None
        ),
    }


def parse_modular_nlcg_log(text: str, *, include_events: bool = False) -> list[dict[str, Any]]:
    """Read accepted ModEM NLCG iterations and optionally the surrounding events."""
    rows: list[dict[str, Any]] = []
    session = 0
    new_session = True
    last_completed = None
    pending = None
    elapsed = None
    accepted = None
    restart = None
    unsupported = False
    optimizer_hint = None
    session_start = 0

    for raw_line in text.splitlines():
        line = raw_line.strip()
        lower = line.lower()
        tag_match = _NLCG_TAG.match(line)
        tag = tag_match[1].lower() if tag_match else None
        optimizer = _MODEM_OPTIMIZER.search(line) if "-i" in lower else None
        if optimizer or _OTHER_COMPLETED.match(line):
            if optimizer is None and last_completed is None:
                # START is shared by the writers until the optimizer is identified.
                del rows[session_start:]
            optimizer_hint = optimizer[1].lower() if optimizer else None
            unsupported = optimizer_hint != "nlcg"
            new_session = True
            session_start = len(rows)
            last_completed = pending = accepted = restart = None
            continue
        if lower.startswith("the initial damping parameter lambda is") or _NLCG_END.match(line):
            new_session = True
            session_start = len(rows)
            last_completed = pending = accepted = restart = None
            continue

        if tag == "start":
            session += 1
            session_start = len(rows)
            new_session = False
            last_completed = pending = accepted = restart = None
            unsupported = optimizer_hint not in {None, "nlcg"}
            optimizer_hint = None
            if include_events and not unsupported:
                rows.append({"event": "start", "iteration": 0, "session": session,
                             **_nlcg_state(line[tag_match.end():], next_search=False)})
            continue

        completed_match = _NLCG_COMPLETED_PATTERN.fullmatch(line)
        if completed_match:
            iteration = int(completed_match[1])
            if new_session or unsupported or (last_completed is not None and iteration <= last_completed):
                session += 1
                new_session = False
            unsupported = False
            optimizer_hint = None
            last_completed = pending = iteration
            elapsed = accepted = restart = None
            continue

        if tag == "with":
            if pending is not None:
                accepted = {"event": "accepted", "iteration": pending, "session": session,
                            "elapsed_seconds": elapsed,
                            **_nlcg_state(line[tag_match.end():], next_search=True)}
                rows.append(accepted)
            pending = restart = None
            continue

        if lower.startswith("restarting nlcg"):
            pending = restart = None
            if include_events and accepted is not None:
                restart = {"event": "restart_pending" if "damping parameter updated" in lower else "restart",
                           "iteration": accepted["iteration"], "session": session,
                           "previous_lambda": accepted["lambda"]}
                rows.append(restart)
            continue

        if tag == "to":
            pending = None
            if restart is not None:
                state = _nlcg_state(line[tag_match.end():], next_search=True)
                restart.update(state, event="lambda_change")
                accepted = restart
            restart = None
            continue

        if tag in {"startls", "quadls", "cubicls", "relax"} or lower.startswith("starting line search"):
            pending = accepted = restart = None
            if tag and include_events and not unsupported:
                rows.append({"event": "trial", "tag": tag, "session": session + int(new_session), "iteration": None,
                             **_nlcg_state(line[tag_match.end():], next_search=False)})
            continue

        if pending is not None and (timer := _NLCG_TIMER_PATTERN.fullmatch(line)):
            hours, minutes, seconds, nanoseconds = map(int, timer.groups())
            elapsed = hours * 3600 + minutes * 60 + seconds + nanoseconds / 1e9

    return rows


def parse_femtic_cnv(text: str) -> list[dict[str, Any]]:
    """Parse FEMTIC convergence table rows from a .cnv file."""
    rows: list[dict[str, Any]] = []
    header_columns: list[str] | None = None

    def _header_key(name: str) -> str:
        return name.strip().lower().replace("#", "")

    def _column_value(values: list[str], column_index: dict[str, int], *names: str) -> float | None:
        for name in names:
            index = column_index.get(_header_key(name))
            if index is not None and index < len(values):
                return _finite_float(values[index])
        return None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.lower().startswith("iter#"):
            header_columns = [_header_key(part) for part in line.split()]
            continue
        parts = line.split()
        if header_columns is None or len(parts) < min(len(header_columns), 2):
            continue

        column_index = {name: index for index, name in enumerate(header_columns)}
        iteration_value = _column_value(parts, column_index, "iter")
        retrial_value = _column_value(parts, column_index, "retrial")
        alpha = _column_value(parts, column_index, "alpha")
        damp = _column_value(parts, column_index, "damp")
        roughness = _column_value(parts, column_index, "roughness")
        misfit = _column_value(parts, column_index, "misfit")
        rms = _column_value(parts, column_index, "rms")
        obj_func = _column_value(parts, column_index, "objfunc")
        if iteration_value is None:
            continue

        row = {
            "iteration": int(iteration_value),
            "retrial": int(retrial_value) if retrial_value is not None else None,
            "alpha": alpha,
            "damp": damp,
            "model_roughness": roughness,
            "data_misfit": misfit,
            "rms": rms,
            "obj_func": obj_func,
        }
        for optional_name in ("beta", "beta1", "beta2", "distortion", "gain", "rotation"):
            optional_value = _column_value(parts, column_index, optional_name)
            if optional_value is not None:
                row[optional_name] = optional_value
        rows.append(row)
    return rows


@dataclass
class InversionAnalysis:
    """Класс для анализа результатов инверсии"""

    obs_data: MTDataset
    model_data: MTDataset

    @staticmethod
    def _aggregate_station_rms(values: np.ndarray, is_mean: bool) -> float:
        finite_values = values[np.isfinite(values)]
        if finite_values.size == 0:
            return np.nan
        if is_mean:
            return float(np.mean(finite_values))
        return float(np.sqrt(np.mean(finite_values**2)))

    def get_component_rms(self, component: Component):
        rms = []
        match_result = match_station_pairs_by_xy(
            self.model_data.stations,
            self.obs_data.stations,
        )

        for pair in match_result.pairs:
            z_obs = pair.obs_station.get_component_data(component)
            z_model = pair.model_station.get_component_data(component)
            model_by_period = {float(item.period): item for item in z_model}
            rms_values = []
            for obs_value in z_obs:
                model_value = next(
                    (
                        item
                        for period, item in model_by_period.items()
                        if np.isclose(period, float(obs_value.period), rtol=1e-10, atol=1e-12)
                    ),
                    None,
                )
                if model_value is None:
                    continue
                err = max(abs(obs_value.error), 1e-12)
                rms_values.append(
                    np.sqrt(abs(obs_value.complex_value - model_value.complex_value) ** 2 / (2 * err**2))
                )
            if not rms_values:
                rms_values.append(np.nan)
            rms.append(rms_values)
        return [np.asarray(values, dtype=float) for values in rms]

    def main_comp_station_rms(self, is_mean: bool) -> np.ndarray:
        zxy = self.get_component_rms(Component.ZXY)
        zyx = self.get_component_rms(Component.ZYX)
        return [
            np.asarray([self._aggregate_station_rms(values, is_mean) for values in zxy], dtype=float),
            np.asarray([self._aggregate_station_rms(values, is_mean) for values in zyx], dtype=float),
        ]

    def additional_comp_station_rms(self, is_mean) -> np.ndarray:
        zxx = self.get_component_rms(Component.ZXX)
        zyy = self.get_component_rms(Component.ZYY)
        return [
            np.asarray([self._aggregate_station_rms(values, is_mean) for values in zxx], dtype=float),
            np.asarray([self._aggregate_station_rms(values, is_mean) for values in zyy], dtype=float),
        ]
