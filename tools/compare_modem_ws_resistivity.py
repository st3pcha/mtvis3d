"""Compare two ModEM WS resistivity models on the new model cell centers."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np


AIR_THRESHOLD = 1.0e11


def _read_header(path: Path):
    handle = path.open("r", encoding="utf-8")
    comment = handle.readline()
    dims = handle.readline().split()
    nx, ny, nz = map(int, dims[:3])
    dx = np.array([float(value) for value in handle.readline().split()], dtype=np.float64)
    dy = np.array([float(value) for value in handle.readline().split()], dtype=np.float64)
    dz = np.array([float(value) for value in handle.readline().split()], dtype=np.float64)
    blank = handle.readline()
    if blank.strip():
        raise ValueError(f"{path}: expected blank line after dz")
    if dx.size != nx or dy.size != ny or dz.size != nz:
        raise ValueError(f"{path}: header dimensions do not match spacing counts")
    return handle, nx, ny, nz, dx, dy, dz


def _centers(widths: np.ndarray) -> np.ndarray:
    edges = np.concatenate(([0.0], np.cumsum(widths, dtype=np.float64)))
    return 0.5 * (edges[:-1] + edges[1:])


def _center_indices(old_widths: np.ndarray, new_widths: np.ndarray) -> np.ndarray:
    old_edges = np.concatenate(([0.0], np.cumsum(old_widths, dtype=np.float64)))
    new_centers = _centers(new_widths)
    indices = np.searchsorted(old_edges, new_centers, side="right") - 1
    return np.clip(indices, 0, old_widths.size - 1)


def _next_nonempty_line(handle) -> str:
    for line in handle:
        if line.strip():
            return line
    raise EOFError("Unexpected end of file while reading model values")


def _read_layer(handle, nx: int, ny: int) -> np.ndarray:
    rows = np.empty((ny, nx), dtype=np.float64)
    for row_index in range(ny):
        values = np.array([float(value) for value in _next_nonempty_line(handle).split()], dtype=np.float64)
        if values.size != nx:
            raise ValueError(f"Expected {nx} values, got {values.size}")
        rows[row_index, :] = values[::-1]
    return rows


def compare(old_path: Path, new_path: Path) -> None:
    old_handle, old_nx, old_ny, old_nz, old_dx, old_dy, old_dz = _read_header(old_path)
    new_handle, new_nx, new_ny, new_nz, new_dx, new_dy, new_dz = _read_header(new_path)
    try:
        if old_nz != new_nz or not np.allclose(old_dz, new_dz):
            raise ValueError("This comparison expects unchanged vertical layers")
        if not np.isclose(old_dx.sum(), new_dx.sum()) or not np.isclose(old_dy.sum(), new_dy.sum()):
            raise ValueError("Horizontal extents differ")

        ix = _center_indices(old_dx, new_dx)
        iy = _center_indices(old_dy, new_dy)

        total = 0
        non_air = 0
        both_air = 0
        air_mismatch = 0
        abs_sum = 0.0
        abs_max = 0.0
        sq_sum = 0.0
        threshold_counts = {0.01: 0, 0.05: 0, 0.1: 0, 0.3: 0, 1.0: 0}
        q_values: list[np.ndarray] = []
        worst_layers: list[tuple[float, int, float, float]] = []

        for layer_index in range(old_nz):
            old_layer = _read_layer(old_handle, old_nx, old_ny)
            new_layer = _read_layer(new_handle, new_nx, new_ny)
            sampled_old = old_layer[np.ix_(iy, ix)]

            old_air = sampled_old >= AIR_THRESHOLD
            new_air = new_layer >= AIR_THRESHOLD
            both_air_mask = old_air & new_air
            mismatch = old_air != new_air
            valid = (~old_air) & (~new_air) & (sampled_old > 0.0) & (new_layer > 0.0)

            total += new_layer.size
            both_air += int(both_air_mask.sum())
            air_mismatch += int(mismatch.sum())
            non_air += int(valid.sum())

            if np.any(valid):
                diff = np.abs(np.log10(new_layer[valid]) - np.log10(sampled_old[valid]))
                abs_sum += float(diff.sum())
                sq_sum += float(np.square(diff).sum())
                layer_max = float(diff.max())
                abs_max = max(abs_max, layer_max)
                for threshold in threshold_counts:
                    threshold_counts[threshold] += int((diff > threshold).sum())
                q_values.append(diff)
                worst_layers.append((layer_max, layer_index + 1, float(diff.mean()), float(np.percentile(diff, 95))))

            if (layer_index + 1) % 20 == 0 or layer_index + 1 == old_nz:
                print(f"processed layer {layer_index + 1}/{old_nz}")

        quantiles = np.percentile(np.concatenate(q_values), [50, 90, 95, 99]) if q_values else np.full(4, np.nan)
        worst_layers.sort(reverse=True)

        print(f"old dims: {old_nx} {old_ny} {old_nz}")
        print(f"new dims: {new_nx} {new_ny} {new_nz}")
        print(f"cells compared: {total:,}")
        print(f"both air cells: {both_air:,} ({both_air / total:.2%})")
        print(f"air/non-air mismatches: {air_mismatch:,} ({air_mismatch / total:.2%})")
        print(f"non-air compared cells: {non_air:,}")
        print(f"log10 rho abs mean: {abs_sum / non_air:.6f}")
        print(f"log10 rho rms: {(sq_sum / non_air) ** 0.5:.6f}")
        print(f"log10 rho abs max: {abs_max:.6f}")
        print(
            "log10 rho abs quantiles p50/p90/p95/p99: "
            + " ".join(f"{value:.6f}" for value in quantiles)
        )
        print("non-air cells above log10-difference thresholds:")
        for threshold, count in threshold_counts.items():
            print(f"  > {threshold:g}: {count:,} ({count / non_air:.4%})")
        print("worst layers by max log10 difference:")
        for layer_max, layer, mean, p95 in worst_layers[:10]:
            print(f"  layer {layer}: max={layer_max:.6f} mean={mean:.6f} p95={p95:.6f}")
    finally:
        old_handle.close()
        new_handle.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    args = parser.parse_args()
    compare(args.old, args.new)


if __name__ == "__main__":
    main()
