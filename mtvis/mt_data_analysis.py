import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from mtvis.mt_data_structures import MTDataset, Component, StationData
from mtvis.station_matching import match_station_pairs_by_xy
import numpy as np


_NLCG_VALUE_PATTERN = re.compile(
    r"f=\s*(?P<f>[-+]?\d+(?:\.\d*)?(?:[Ee][-+]?\d+)?)"
    r"\s+m2=\s*(?P<m2>[-+]?\d+(?:\.\d*)?(?:[Ee][-+]?\d+)?)"
    r"\s+rms=\s*(?P<rms>[-+]?\d+(?:\.\d*)?(?:[Ee][-+]?\d+)?)"
    r"\s+lambda=\s*(?P<lambda_value>[-+]?\d+(?:\.\d*)?(?:[Ee][-+]?\d+)?)"
    r"\s+alpha=\s*(?P<alpha>[-+]?\d+(?:\.\d*)?(?:[Ee][-+]?\d+)?)"
)
_NLCG_COMPLETED_PATTERN = re.compile(r"Completed\s+NLCG\s+iteration\s+(?P<iteration>\d+)")
_NLCG_TIMER_PATTERN = re.compile(
    r"Elapsed\s+Time:\s*(?P<hours>\d+):(?P<minutes>\d+):(?P<seconds>\d+):(?P<fraction>\d+)"
)


def _finite_float(text: str) -> float | None:
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(value):
        return None
    return value


def _parse_elapsed_seconds(line: str) -> float | None:
    match = _NLCG_TIMER_PATTERN.search(line)
    if match is None:
        return None
    hours = int(match.group("hours"))
    minutes = int(match.group("minutes"))
    seconds = int(match.group("seconds"))
    fraction_text = match.group("fraction")
    fraction = int(fraction_text) / float(10 ** len(fraction_text))
    return float(hours * 3600 + minutes * 60 + seconds + fraction)


def parse_modular_nlcg_log(text: str) -> list[dict[str, Any]]:
    """Parse final per-iteration values from a ModEM Modular_NLCG.log file."""
    rows: list[dict[str, Any]] = []
    pending_iteration: int | None = None
    pending_elapsed_seconds: float | None = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        completed_match = _NLCG_COMPLETED_PATTERN.search(line)
        if completed_match is not None:
            pending_iteration = int(completed_match.group("iteration"))
            pending_elapsed_seconds = None
            continue

        if pending_iteration is None:
            continue

        elapsed_seconds = _parse_elapsed_seconds(line)
        if elapsed_seconds is not None:
            pending_elapsed_seconds = elapsed_seconds
            continue

        if not line.startswith("with:"):
            continue

        value_match = _NLCG_VALUE_PATTERN.search(line)
        if value_match is None:
            continue

        row = {
            "iteration": pending_iteration,
            "f": float(value_match.group("f")),
            "m2": float(value_match.group("m2")),
            "rms": float(value_match.group("rms")),
            "lambda": float(value_match.group("lambda_value")),
            "alpha": float(value_match.group("alpha")),
            "elapsed_seconds": pending_elapsed_seconds,
        }
        row["obj_func"] = row["f"]
        row["model_roughness"] = row["m2"]
        row["data_misfit"] = row["f"]
        row["damp"] = row["lambda"]
        rows.append(row)
        pending_iteration = None
        pending_elapsed_seconds = None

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
