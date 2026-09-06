"""Strictly repair a regridded ModEM WS model against source cell-center values."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np


AIR_THRESHOLD = 1.0e11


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


def _edges(widths: np.ndarray) -> np.ndarray:
    return np.concatenate(([0.0], np.cumsum(widths, dtype=np.float64)))


def _centers(widths: np.ndarray) -> np.ndarray:
    edges = _edges(widths)
    return 0.5 * (edges[:-1] + edges[1:])


def _center_indices(old_widths: np.ndarray, new_widths: np.ndarray) -> np.ndarray:
    old_edges = _edges(old_widths)
    indices = np.searchsorted(old_edges, _centers(new_widths), side="right") - 1
    return np.clip(indices, 0, old_widths.size - 1)


def _next_nonempty_line(handle) -> str:
    for line in handle:
        if line.strip():
            return line
    raise EOFError("Unexpected end of file while reading model values")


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


def repair(source_path: Path, target_path: Path, output_path: Path, threshold: float) -> None:
    src, _, _, old_nx, old_ny, old_nz, old_dx, old_dy, old_dz = _read_header(source_path)
    tgt, comment, dims_line, new_nx, new_ny, new_nz, new_dx, new_dy, new_dz = _read_header(target_path)
    try:
        if old_nz != new_nz or not np.allclose(old_dz, new_dz):
            raise ValueError("Vertical layers must match")
        if not np.isclose(old_dx.sum(), new_dx.sum()) or not np.isclose(old_dy.sum(), new_dy.sum()):
            raise ValueError("Horizontal extents must match")

        ix = _center_indices(old_dx, new_dx)
        iy = _center_indices(old_dy, new_dy)
        padding = 35

        total_replaced = 0
        air_replaced = 0
        log_replaced = 0
        padding_replaced = 0
        core_replaced = 0

        with output_path.open("w", encoding="utf-8", newline="\n") as out:
            out.write(comment + "\n")
            out.write(dims_line + "\n")
            out.write(_format_widths(new_dx) + "\n")
            out.write(_format_widths(new_dy) + "\n")
            out.write(_format_widths(new_dz) + "\n\n")

            padding_mask = np.zeros((new_ny, new_nx), dtype=bool)
            padding_mask[:padding, :] = True
            padding_mask[-padding:, :] = True
            padding_mask[:, :padding] = True
            padding_mask[:, -padding:] = True

            for layer_index in range(new_nz):
                old_layer = _read_layer(src, old_nx, old_ny)
                new_layer = _read_layer(tgt, new_nx, new_ny)
                sampled_old = old_layer[np.ix_(iy, ix)]

                old_air = sampled_old >= AIR_THRESHOLD
                new_air = new_layer >= AIR_THRESHOLD
                air_mismatch = old_air != new_air

                valid = (~old_air) & (~new_air) & (sampled_old > 0.0) & (new_layer > 0.0)
                log_mismatch = np.zeros_like(air_mismatch)
                log_mismatch[valid] = np.abs(np.log10(new_layer[valid]) - np.log10(sampled_old[valid])) > threshold

                replace = air_mismatch | log_mismatch
                layer_replaced = int(replace.sum())
                total_replaced += layer_replaced
                air_replaced += int(air_mismatch.sum())
                log_replaced += int(log_mismatch.sum())
                padding_replaced += int((replace & padding_mask).sum())
                core_replaced += int((replace & ~padding_mask).sum())

                new_layer[replace] = sampled_old[replace]

                for row_index in range(new_ny):
                    out.write(_format_rho_row(new_layer[row_index, ::-1]) + "\n")
                out.write("\n")

                if (layer_index + 1) % 20 == 0 or layer_index + 1 == new_nz:
                    print(f"processed layer {layer_index + 1}/{new_nz}")

            rest = list(tgt)
            while rest and not rest[0].strip():
                rest.pop(0)
            out.writelines(rest)

        print(f"threshold log10: {threshold}")
        print(f"total replaced cells: {total_replaced}")
        print(f"air mismatch replacements: {air_replaced}")
        print(f"log mismatch replacements: {log_replaced}")
        print(f"padding replacements: {padding_replaced}")
        print(f"core replacements: {core_replaced}")
    finally:
        src.close()
        tgt.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--threshold", type=float, default=0.01)
    args = parser.parse_args()
    repair(args.source, args.target, args.output, args.threshold)


if __name__ == "__main__":
    main()
