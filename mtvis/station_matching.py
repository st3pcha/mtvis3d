from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np


DEFAULT_XY_TOLERANCE_KM = 1e-3


@dataclass
class StationPair:
    model_station: Any
    obs_station: Any
    distance_km: float

    @property
    def names_match(self) -> bool:
        return str(self.model_station.name) == str(self.obs_station.name)


@dataclass
class StationMatchResult:
    pairs: list[StationPair] = field(default_factory=list)
    unmatched_model: list[Any] = field(default_factory=list)
    unmatched_obs: list[Any] = field(default_factory=list)
    ambiguous_model: list[tuple[Any, list[Any]]] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return bool(self.unmatched_model or self.ambiguous_model)


def _station_xy(station: Any) -> np.ndarray | None:
    try:
        point = np.asarray([float(station.x), float(station.y)], dtype=float)
    except (TypeError, ValueError):
        return None
    if point.size != 2 or not np.all(np.isfinite(point)):
        return None
    return point


def _distance_km(model_station: Any, obs_station: Any) -> float | None:
    model_xy = _station_xy(model_station)
    obs_xy = _station_xy(obs_station)
    if model_xy is None or obs_xy is None:
        return None
    return float(np.linalg.norm(model_xy - obs_xy))


def _nearest_unused_obs(
    model_station: Any,
    obs_stations: list[Any],
    used_obs_ids: set[int],
    xy_tolerance_km: float,
) -> tuple[Any | None, float | None, list[Any]]:
    candidates: list[tuple[float, Any]] = []
    for obs_station in obs_stations:
        if id(obs_station) in used_obs_ids:
            continue
        distance = _distance_km(model_station, obs_station)
        if distance is None or distance > xy_tolerance_km:
            continue
        candidates.append((distance, obs_station))

    if not candidates:
        return None, None, []

    candidates.sort(key=lambda item: item[0])
    if len(candidates) > 1 and np.isclose(candidates[0][0], candidates[1][0], rtol=0.0, atol=1e-9):
        return None, None, [item[1] for item in candidates]

    return candidates[0][1], float(candidates[0][0]), []


def match_station_pairs_by_xy(
    model_stations: list[Any],
    obs_stations: list[Any],
    xy_tolerance_km: float = DEFAULT_XY_TOLERANCE_KM,
) -> StationMatchResult:
    result = StationMatchResult()
    used_obs_ids: set[int] = set()
    remaining_model: list[Any] = []

    obs_by_name = {str(station.name): station for station in obs_stations}
    for model_station in model_stations:
        obs_station = obs_by_name.get(str(model_station.name))
        distance = (
            _distance_km(model_station, obs_station)
            if obs_station is not None and id(obs_station) not in used_obs_ids
            else None
        )
        if distance is not None and distance <= xy_tolerance_km:
            result.pairs.append(StationPair(model_station, obs_station, float(distance)))
            used_obs_ids.add(id(obs_station))
        else:
            remaining_model.append(model_station)

    for model_station in remaining_model:
        obs_station, distance, ambiguous = _nearest_unused_obs(
            model_station,
            obs_stations,
            used_obs_ids,
            xy_tolerance_km,
        )
        if ambiguous:
            result.ambiguous_model.append((model_station, ambiguous))
            continue
        if obs_station is None or distance is None:
            result.unmatched_model.append(model_station)
            continue
        result.pairs.append(StationPair(model_station, obs_station, distance))
        used_obs_ids.add(id(obs_station))

    result.unmatched_obs = [
        obs_station for obs_station in obs_stations if id(obs_station) not in used_obs_ids
    ]
    model_order = {id(station): index for index, station in enumerate(model_stations)}
    result.pairs.sort(key=lambda pair: model_order.get(id(pair.model_station), 0))
    return result
