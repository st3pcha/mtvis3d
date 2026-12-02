"""Validate optional station labels against original FEMTIC observe.dat headers."""
from __future__ import annotations

import csv
import io
import json
import math
from collections import Counter
from dataclasses import dataclass, field, replace
from typing import Any

from mtvis.mt_data_structures import MTDataset, StationData
from mtvis.station_matching import match_station_pairs_by_xy
from mtvis.i18n import message_source, message_text

REQUIRED_FIELDS = (
    "femtic_id", "filename", "site_name", "easting", "northing",
    "latitude", "longitude", "model_x_km", "model_y_km",
)
# Compare file coordinates in km, without scaling tolerance by distance from origin.
COORDINATE_TOLERANCE_KM = 1e-6


@dataclass(frozen=True)
class StationMetadata:
    records: dict[tuple[str, int], dict[str, Any]]
    issues: tuple[str, ...]
    source_name: str

    @property
    def point_count(self) -> int:
        return len({row["station_index"] for row in self.records.values()})


@dataclass(frozen=True)
class StationNames:
    """Display-only snapshot; station objects and original identities never change."""

    source: str = ""
    keys: dict[int, str] = field(default_factory=dict)
    points: dict[int, str] = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_datasets(
        cls, observed: MTDataset | None, calculated: MTDataset | None, source: str,
    ) -> StationNames:
        keys, points = {}, {}
        femtic = observed is not None and observed.metadata.get("source_format") == "FEMTIC_observe"
        headers = {}
        if femtic:
            for row in observed.metadata.get("femtic_station_records", []):
                headers.setdefault(row["station_index"], []).append(
                    (row["station_type"], row["femtic_id"])
                )
        for dataset in (observed, calculated):
            if dataset is None:
                continue
            identities = []
            for index, station in enumerate(dataset.stations):
                records = sorted(headers.get(index, [])) if dataset is observed else []
                identity = ["FEMTIC", records] if records else ["name", str(station.name)]
                identities.append(json.dumps(identity, ensure_ascii=False))
            counts = Counter(identities)
            for index, (station, key) in enumerate(zip(dataset.stations, identities)):
                if counts[key] > 1:
                    key = json.dumps(["load", source, id(dataset), index])
                keys[id(station)] = key
                if femtic and dataset is observed:
                    points[index] = key
        if femtic and calculated is not None:
            # Use the same checked XY pairing as the plots, once per data load.
            matched = match_station_pairs_by_xy(calculated.stations, observed.stations)
            for pair in matched.pairs:
                keys[id(pair.model_station)] = keys[id(pair.obs_station)]
        return cls(source, keys, points)

    def with_metadata(self, metadata: StationMetadata | None) -> StationNames:
        labels = {}
        if metadata is not None:
            for row in metadata.records.values():
                key = self.points.get(row["station_index"])
                if key is not None and row["site_name"]:
                    labels[key] = row["site_name"]
        return replace(self, labels=labels)

    def key(self, station: StationData) -> str | None:
        return self.keys.get(id(station))

    def label(self, station: StationData) -> str:
        return self.labels.get(self.key(station), str(station.name))

    def option_labels(self, stations: list[StationData]) -> list[str]:
        labels = [self.label(station) for station in stations]
        counts = Counter(labels)
        used = set()
        for index, (station, label) in enumerate(zip(stations, labels)):
            if counts[label] > 1:
                label = f"{label} [{station.name}]"
            candidate = label
            suffix = 2
            while candidate in used:
                candidate = f"{label} [{suffix}]"
                suffix += 1
            labels[index] = candidate
            used.add(candidate)
        return labels

    def bind_figure(self, figure, path: list, stations, *, scalar=False) -> None:
        current = figure
        for part in path:
            current = current[part]
        fallbacks = [current] if scalar else list(current)
        for index, station in enumerate(stations):
            if self.key(station) in self.labels:
                fallbacks[index] = str(station.name)
        self.bind_keys(figure, path, [self.key(station) for station in stations], fallbacks, scalar=scalar)

    def bind_keys(self, figure, path, keys, fallbacks, *, prefixes=None, scalar=False) -> None:
        """Remember only text destinations, so a CSV refresh needs no plot calculation."""
        prefixes = prefixes or [""] * len(keys)
        values = [prefix + (self.labels.get(key) or fallback)
                  for key, fallback, prefix in zip(keys, fallbacks, prefixes)]
        node = figure
        for part in path[:-1]:
            node = node[part]
        node[path[-1]] = values[0] if scalar else values
        meta = dict(figure.layout.meta or {})
        bindings = list(meta.get("station_label_bindings", []))
        bindings.append({"path": path, "keys": keys, "fallbacks": fallbacks,
                         "prefixes": prefixes, "scalar": scalar})
        meta.update(station_label_source=self.source, station_label_bindings=bindings)
        figure.update_layout(meta=meta)


def station_label_patch(value: Any, names: StationNames) -> Any:
    """Patch existing figures/HTML captions without replacing graph components."""
    from dash import Patch, no_update

    patch = Patch()
    changed = False

    def assign(path, replacement):
        nonlocal changed
        node = patch
        for part in path[:-1]:
            node = node[part]
        node[path[-1]] = replacement
        changed = True

    def visit(node, path):
        if isinstance(node, list):
            for index, child in enumerate(node):
                visit(child, [*path, index])
        elif isinstance(node, dict):
            meta = (node.get("layout") or {}).get("meta") or {}
            if meta.get("station_label_source") == names.source:
                for binding in meta.get("station_label_bindings", []):
                    values = [prefix + (names.labels.get(key) or fallback)
                              for key, fallback, prefix in zip(
                                  binding["keys"], binding["fallbacks"], binding["prefixes"])]
                    replacement = values[0] if binding["scalar"] else values
                    target = node
                    for part in binding["path"]:
                        target = target[part]
                    if target != replacement:
                        assign([*path, *binding["path"]], replacement)
            props = node.get("props")
            if isinstance(props, dict):
                key = props.get("data-station-key")
                if key and props.get("data-station-source") == names.source:
                    label = names.labels.get(key, props["data-station-fallback"])
                    if label != props.get("children"):
                        assign([*path, "props", "children"], label)
                if "figure" in props:
                    visit(props["figure"], [*path, "props", "figure"])
                if "children" in props:
                    visit(props["children"], [*path, "props", "children"])

    visit(value, [])
    return patch if changed else no_update


def read_femtic_stations_csv(
    content: str, observed: MTDataset | None, source_name: str = "stations.csv",
) -> StationMetadata:
    headers = (observed.metadata.get("femtic_station_records") if observed is not None else None)
    if not headers:
        raise ValueError(message_text("p1.csv.observe"))
    by_key = {}
    for header in headers:
        by_key.setdefault((header["station_type"], header["femtic_id"]), []).append(header)
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff"), newline=""), strict=True)
    try:
        fields = reader.fieldnames
    except csv.Error as error:
        raise ValueError(f"CSV: {error}") from error
    if not fields:
        raise ValueError(message_text("p1.csv.header"))
    fields = [name.strip() for name in fields]
    if len(set(fields)) != len(fields):
        raise ValueError(message_text("p1.csv.duplicate_columns"))
    missing = set(REQUIRED_FIELDS) - set(fields)
    if missing:
        raise ValueError(message_text("p1.csv.columns", fields=", ".join(sorted(missing))))
    reader.fieldnames = fields
    records, issues, seen = {}, [], set()
    try:
        for row in reader:
            line = reader.line_num
            key = None
            try:
                if None in row or any(value is None for value in row.values()):
                    raise ValueError(message_text("p1.csv.fields"))
                row = {field: value.strip() for field, value in row.items()}
                site_id = int(row["femtic_id"])
                kind = row.get("station_type", "").upper()
                if kind and kind not in {"MT", "VTF"}:
                    raise ValueError(message_text("p1.csv.type", kind=repr(kind)))
                candidates = [k for k in by_key if k[1] == site_id and (not kind or k[0] == kind)]
                if not candidates:
                    raise ValueError(message_text("p1.csv.missing_id", id=site_id, kind=kind or "MT/VTF"))
                if len(candidates) != 1:
                    raise ValueError(message_text("p1.csv.ambiguous", id=site_id))
                key = candidates[0]
                if key in seen:
                    records.pop(key, None)
                    raise ValueError(message_text("p1.csv.duplicate_row", kind=key[0], id=site_id))
                seen.add(key)
                if len(by_key[key]) != 1:
                    raise ValueError(message_text("p1.csv.duplicate_id", kind=key[0], id=site_id))
                header = by_key[key][0]
                for field in ("easting", "northing", "latitude", "longitude", "model_x_km", "model_y_km"):
                    value = row[field]
                    if value == "" and field not in {"model_x_km", "model_y_km"}:
                        row[field] = None
                        continue
                    number = float(value)
                    if not math.isfinite(number):
                        raise ValueError(message_text("p1.csv.finite", field=field))
                    row[field] = number
                if row["latitude"] is not None and not -90 <= row["latitude"] <= 90:
                    raise ValueError(message_text("p1.csv.latitude"))
                if row["longitude"] is not None and not -180 <= row["longitude"] <= 180:
                    raise ValueError(message_text("p1.csv.longitude"))
                if not all(math.isclose(row[field], header[field], rel_tol=0., abs_tol=COORDINATE_TOLERANCE_KM)
                           for field in ("model_x_km", "model_y_km")):
                    raise ValueError(
                        message_text("p1.csv.coordinates", kind=key[0], id=site_id,
                                     x=header["model_x_km"], y=header["model_y_km"])
                    )
                records[key] = {**row, "femtic_id": site_id, "station_type": key[0],
                                "station_index": header["station_index"]}
            except (ValueError, TypeError) as error:
                issues.append(message_text("p1.csv.line", line=line, error=message_source(error)))
    except csv.Error as error:
        raise ValueError(message_text("p1.csv.line", line=reader.line_num, error=str(error))) from error

    # Related MT/VTF rows may leave fields blank, but must not give competing labels.
    grouped = {}
    for key, row in records.items():
        grouped.setdefault(row["station_index"], []).append(key)
    for keys in grouped.values():
        for field in ("filename", "site_name", "easting", "northing", "latitude", "longitude"):
            values = {records[key][field] for key in keys if records[key][field] not in ("", None)}
            if len(values) > 1:
                issues.append(message_text("p1.csv.conflict", field=field, keys=str(keys)))
                for key in keys:
                    records.pop(key)
                break
    if not records and not issues:
        issues.append(message_text("p1.csv.empty"))
    return StationMetadata(records, tuple(issues), source_name)
