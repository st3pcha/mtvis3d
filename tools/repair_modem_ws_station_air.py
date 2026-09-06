"""Repair station-column air cells after horizontal ModEM WS regridding."""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np


AIR_THRESHOLD = 1.0e11


@dataclass(frozen=True)
class StationMap:
    old_ix: int
    old_iy: int
    new_ix: int
    new_iy: int


def _read_header(path: Path):
    handle = path.open("r", encoding="utf-8")
    comment = handle.readline().rstrip("\n")
    dims_line = handle.readline().rstrip("\n")
    dims = dims_line.split()
    nx, ny, nz = map(int, dims[:3])
    dx = np.array([float(value) for value in handle.readline().split()], dtype=np.float64)
    dy = np.array([float(value) for value in handle.readline().split()], dtype=np.float64)
    dz = np.array([float(value) for value in handle.readline().split()], dtype=np.float64)
    blank = handle.readline()
    if blank.strip():
        raise ValueError(f"{path}: expected blank line after dz")
    return handle, comment, dims_line, nx, ny, nz, dx, dy, dz


def _read_tail_origin(path: Path) -> tuple[float, float, float]:
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    origin = [float(value) for value in lines[-2].split()[:3]]
    return origin[0], origin[1], origin[2]


def _edges(origin: float, widths: np.ndarray) -> np.ndarray:
    return origin + np.concatenate(([0.0], np.cumsum(widths, dtype=np.float64)))


def _indices(values: np.ndarray, edges: np.ndarray) -> np.ndarray:
    return np.clip(np.searchsorted(edges, values, side="right") - 1, 0, edges.size - 2)


def _read_station_xy(data_path: Path) -> tuple[np.ndarray, np.ndarray]:
    coords: dict[str, tuple[float, float]] = {}
    for line in data_path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#") or line.startswith(">"):
            continue
        parts = line.split()
        if len(parts) == 2 and all(part.lstrip("+-").isdigit() for part in parts):
            continue
        if len(parts) < 11:
            continue
        try:
            float(parts[0])
            coords.setdefault(parts[1], (float(parts[4]), float(parts[5])))
        except ValueError:
            continue
    if not coords:
        raise ValueError(f"No stations found in {data_path}")
    values = np.array(list(coords.values()), dtype=np.float64)
    return values[:, 0], values[:, 1]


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


def _format_widths(values: np.ndarray) -> str:
    return " ".join(f"{value:.12g}" for value in values)


def _format_rho_row(values: np.ndarray) -> str:
    return " ".join(f"{value:.6g}" for value in values)


def repair(old_model: Path, new_model: Path, data_path: Path, output_path: Path) -> None:
    old_handle, _, _, old_nx, old_ny, old_nz, old_dx, old_dy, old_dz = _read_header(old_model)
    new_handle, comment, dims_line, new_nx, new_ny, new_nz, new_dx, new_dy, new_dz = _read_header(new_model)
    try:
        if old_nz != new_nz or not np.allclose(old_dz, new_dz):
            raise ValueError("Vertical layers must match")

        old_ox, old_oy, _ = _read_tail_origin(old_model)
        new_ox, new_oy, _ = _read_tail_origin(new_model)
        station_x, station_y = _read_station_xy(data_path)

        old_ix = _indices(station_x, _edges(old_ox, old_dx))
        old_iy = _indices(station_y, _edges(old_oy, old_dy))
        new_ix = _indices(station_x, _edges(new_ox, new_dx))
        new_iy = _indices(station_y, _edges(new_oy, new_dy))
        station_maps = [
            StationMap(int(oxi), int(oyi), int(nxi), int(nyi))
            for oxi, oyi, nxi, nyi in zip(old_ix, old_iy, new_ix, new_iy)
        ]
        maps_by_new_column: dict[tuple[int, int], list[StationMap]] = defaultdict(list)
        for station in station_maps:
            maps_by_new_column[(station.new_iy, station.new_ix)].append(station)

        corrected_cells = 0
        corrected_layers = 0

        with output_path.open("w", encoding="utf-8", newline="\n") as out:
            out.write(comment + "\n")
            out.write(dims_line + "\n")
            out.write(_format_widths(new_dx) + "\n")
            out.write(_format_widths(new_dy) + "\n")
            out.write(_format_widths(new_dz) + "\n\n")

            for layer_index in range(new_nz):
                old_layer = _read_layer(old_handle, old_nx, old_ny)
                new_layer = _read_layer(new_handle, new_nx, new_ny)
                layer_corrections = 0
                for (row, col), column_maps in maps_by_new_column.items():
                    old_values = np.array(
                        [old_layer[item.old_iy, item.old_ix] for item in column_maps],
                        dtype=np.float64,
                    )
                    earth_values = old_values[old_values < AIR_THRESHOLD]
                    old_station_column_is_air = earth_values.size == 0
                    new_is_air = new_layer[row, col] >= AIR_THRESHOLD

                    if old_station_column_is_air and not new_is_air:
                        new_layer[row, col] = 1.0e12
                        layer_corrections += 1
                    elif (not old_station_column_is_air) and new_is_air:
                        new_layer[row, col] = float(np.median(earth_values))
                        layer_corrections += 1

                corrected_cells += layer_corrections
                corrected_layers += int(layer_corrections > 0)

                for row_index in range(new_ny):
                    out.write(_format_rho_row(new_layer[row_index, ::-1]) + "\n")
                out.write("\n")

                if (layer_index + 1) % 20 == 0 or layer_index + 1 == new_nz:
                    print(f"processed layer {layer_index + 1}/{new_nz}")

            rest = list(new_handle)
            while rest and not rest[0].strip():
                rest.pop(0)
            out.writelines(rest)

        print(f"corrected cells: {corrected_cells}")
        print(f"layers with corrections: {corrected_layers}")
    finally:
        old_handle.close()
        new_handle.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("old_model", type=Path)
    parser.add_argument("new_model", type=Path)
    parser.add_argument("data", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    repair(args.old_model, args.new_model, args.data, args.output)


if __name__ == "__main__":
    main()
