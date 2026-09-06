"""Check station/topography consistency between two ModEM WS models."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

import numpy as np


AIR_THRESHOLD = 1.0e11


@dataclass(frozen=True)
class Station:
    code: str
    x: float
    y: float
    z: float


def _read_header(path: Path):
    handle = path.open("r", encoding="utf-8")
    handle.readline()
    dims = handle.readline().split()
    nx, ny, nz = map(int, dims[:3])
    dx = np.array([float(value) for value in handle.readline().split()], dtype=np.float64)
    dy = np.array([float(value) for value in handle.readline().split()], dtype=np.float64)
    dz = np.array([float(value) for value in handle.readline().split()], dtype=np.float64)
    handle.readline()
    return handle, nx, ny, nz, dx, dy, dz


def _next_nonempty_line(handle) -> str:
    for line in handle:
        if line.strip():
            return line
    raise EOFError("Unexpected end of file")


def _read_layer(handle, nx: int, ny: int) -> np.ndarray:
    layer = np.empty((ny, nx), dtype=np.float64)
    for row_index in range(ny):
        values = np.array([float(value) for value in _next_nonempty_line(handle).split()], dtype=np.float64)
        if values.size != nx:
            raise ValueError(f"Expected {nx} values, got {values.size}")
        layer[row_index, :] = values[::-1]
    return layer


def _read_tail_origin(path: Path) -> tuple[float, float, float]:
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    origin = [float(value) for value in lines[-2].split()[:3]]
    return origin[0], origin[1], origin[2]


def _edges(origin: float, widths: np.ndarray) -> np.ndarray:
    return origin + np.concatenate(([0.0], np.cumsum(widths, dtype=np.float64)))


def _indices(values: np.ndarray, edges: np.ndarray) -> np.ndarray:
    return np.clip(np.searchsorted(edges, values, side="right") - 1, 0, edges.size - 2)


def _read_stations(path: Path) -> list[Station]:
    stations: dict[str, Station] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#") or line.startswith(">"):
            continue
        parts = line.split()
        if len(parts) == 2 and all(part.lstrip("+-").isdigit() for part in parts):
            continue
        if len(parts) < 11:
            continue
        try:
            float(parts[0])
            station = Station(parts[1], float(parts[4]), float(parts[5]), float(parts[6]))
        except ValueError:
            continue
        stations.setdefault(station.code, station)
    return list(stations.values())


def _column_air_profiles(
    model_path: Path,
    stations: list[Station],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    handle, nx, ny, nz, dx, dy, dz = _read_header(model_path)
    try:
        ox, oy, oz = _read_tail_origin(model_path)
        xs = np.array([station.x for station in stations], dtype=np.float64)
        ys = np.array([station.y for station in stations], dtype=np.float64)
        ix = _indices(xs, _edges(ox, dx))
        iy = _indices(ys, _edges(oy, dy))
        air_profiles = np.empty((len(stations), nz), dtype=bool)
        station_rho = np.empty(len(stations), dtype=np.float64)
        z_edges = np.concatenate(([0.0], np.cumsum(dz, dtype=np.float64)))
        iz = _indices(np.array([station.z for station in stations], dtype=np.float64), z_edges)

        for layer_index in range(nz):
            layer = _read_layer(handle, nx, ny)
            values = layer[iy, ix]
            air_profiles[:, layer_index] = values >= AIR_THRESHOLD
            station_mask = iz == layer_index
            if np.any(station_mask):
                station_rho[station_mask] = values[station_mask]

        return air_profiles, station_rho, ix, iy
    finally:
        handle.close()


def _first_earth_depth(air_profiles: np.ndarray, dz: np.ndarray) -> np.ndarray:
    z_edges = np.concatenate(([0.0], np.cumsum(dz, dtype=np.float64)))
    depths = np.full(air_profiles.shape[0], np.nan, dtype=np.float64)
    for row_index, profile in enumerate(air_profiles):
        earth_indices = np.flatnonzero(~profile)
        if earth_indices.size:
            depths[row_index] = z_edges[earth_indices[0]]
    return depths


def check(old_model: Path, new_model: Path, data_path: Path) -> None:
    stations = _read_stations(data_path)
    _, _, _, _, _, _, dz = _read_header(old_model)
    old_air, old_station_rho, old_ix, old_iy = _column_air_profiles(old_model, stations)
    new_air, new_station_rho, new_ix, new_iy = _column_air_profiles(new_model, stations)

    old_surface = _first_earth_depth(old_air, dz)
    new_surface = _first_earth_depth(new_air, dz)
    surface_diff = new_surface - old_surface
    profile_mismatch = np.any(old_air != new_air, axis=1)
    station_air_old = old_station_rho >= AIR_THRESHOLD
    station_air_new = new_station_rho >= AIR_THRESHOLD
    station_air_changed = station_air_old != station_air_new
    grouped_old_surfaces: dict[tuple[int, int], set[float]] = {}
    grouped_station_indices: dict[tuple[int, int], list[int]] = {}
    for station_index, (nx_index, ny_index, surface) in enumerate(zip(new_ix, new_iy, old_surface)):
        key = (int(nx_index), int(ny_index))
        grouped_old_surfaces.setdefault(key, set()).add(float(surface))
        grouped_station_indices.setdefault(key, []).append(station_index)
    conflicting_columns = {
        key: values for key, values in grouped_old_surfaces.items() if len(values) > 1
    }

    print(f"stations: {len(stations)}")
    print(f"old station x-index range: {old_ix.min() + 1}..{old_ix.max() + 1}")
    print(f"old station y-index range: {old_iy.min() + 1}..{old_iy.max() + 1}")
    print(f"new station x-index range: {new_ix.min() + 1}..{new_ix.max() + 1}")
    print(f"new station y-index range: {new_iy.min() + 1}..{new_iy.max() + 1}")
    print(
        "new station columns with multiple old station surface depths: "
        f"{len(conflicting_columns)} / {len(grouped_old_surfaces)}"
    )
    if conflicting_columns:
        max_spread = max(max(values) - min(values) for values in conflicting_columns.values())
        print(f"max old surface-depth spread inside one new station column: {max_spread:.3f} m")
        print("conflicting station columns:")
        for key, values in sorted(conflicting_columns.items()):
            print(f"  new column x={key[0] + 1} y={key[1] + 1}: surfaces={sorted(values)}")
            for station_index in grouped_station_indices[key]:
                station = stations[station_index]
                print(
                    f"    {station.code}: x={station.x:.1f} y={station.y:.1f} "
                    f"z={station.z:.3f} oldSurface={old_surface[station_index]:.3f} "
                    f"newSurface={new_surface[station_index]:.3f}"
                )
    print(f"columns with any air/earth profile mismatch: {profile_mismatch.sum()} ({profile_mismatch.mean():.2%})")
    print(f"station-depth air/earth status changed: {station_air_changed.sum()} ({station_air_changed.mean():.2%})")
    finite_diff = surface_diff[np.isfinite(surface_diff)]
    print(
        "first-earth depth diff new-old, m: "
        f"min={np.nanmin(finite_diff):.3f} "
        f"max={np.nanmax(finite_diff):.3f} "
        f"mean={np.nanmean(finite_diff):.3f} "
        f"p95abs={np.nanpercentile(np.abs(finite_diff), 95):.3f}"
    )
    changed = np.flatnonzero((surface_diff != 0.0) | station_air_changed)
    if changed.size:
        print("sample changed stations:")
        for index in changed[:20]:
            station = stations[index]
            print(
                f"  {station.code}: x={station.x:.1f} y={station.y:.1f} z={station.z:.1f} "
                f"surface old/new={old_surface[index]:.3f}/{new_surface[index]:.3f} "
                f"stationAir old/new={station_air_old[index]}/{station_air_new[index]}"
            )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("old_model", type=Path)
    parser.add_argument("new_model", type=Path)
    parser.add_argument("data", type=Path)
    args = parser.parse_args()
    check(args.old_model, args.new_model, args.data)


if __name__ == "__main__":
    main()
