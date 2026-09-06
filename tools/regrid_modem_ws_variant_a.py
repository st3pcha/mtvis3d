r"""Create the NE India 30M-cell ModEM WS model variant.

This is a targeted one-off helper for:
  B:\Work\GEMRC\Projects\NE_India_sim_ver3_1km_BAD\model.ws

It preserves total horizontal extent, origin, rotation, vertical layers, and
model format. Only horizontal cell widths and cell-centered resistivity values
are resampled.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np


AIR_THRESHOLD = 1.0e11
AIR_RHO = 1.0e12
PAD_INNER_TO_OUTER = np.array(
    [
        1100,
        1210,
        1330,
        1460,
        1610,
        1770,
        1950,
        2140,
        2360,
        2590,
        2850,
        3140,
        3450,
        3800,
        4180,
        4590,
        5050,
        5560,
        6120,
        6730,
        7400,
        8140,
        8950,
        9850,
        10800,
        11900,
        13100,
        14400,
        15900,
        17400,
        26100,
        88550,
        300422,
        1019243,
        3457985,
    ],
    dtype=np.float64,
)


def _parse_values(line: str) -> list[float]:
    return [float(value) for value in line.split()]


def _edges(widths: np.ndarray) -> np.ndarray:
    return np.concatenate(([0.0], np.cumsum(widths, dtype=np.float64)))


def _overlap_weights(old_widths: np.ndarray, new_widths: np.ndarray) -> list[tuple[np.ndarray, np.ndarray]]:
    old_edges = _edges(old_widths)
    new_edges = _edges(new_widths)
    weights: list[tuple[np.ndarray, np.ndarray]] = []
    old_index = 0
    for left, right in zip(new_edges[:-1], new_edges[1:]):
        while old_index < old_widths.size - 1 and old_edges[old_index + 1] <= left:
            old_index += 1
        indices: list[int] = []
        overlaps: list[float] = []
        i = old_index
        while i < old_widths.size and old_edges[i] < right:
            overlap = min(right, old_edges[i + 1]) - max(left, old_edges[i])
            if overlap > 0.0:
                indices.append(i)
                overlaps.append(overlap / (right - left))
            i += 1
        weights.append((np.array(indices, dtype=np.int64), np.array(overlaps, dtype=np.float64)))
    return weights


def _weighted_axis(values: np.ndarray, weights: list[tuple[np.ndarray, np.ndarray]], axis: int) -> np.ndarray:
    out_shape = list(values.shape)
    out_shape[axis] = len(weights)
    out = np.empty(out_shape, dtype=np.float64)
    for new_index, (indices, w) in enumerate(weights):
        selected = np.take(values, indices, axis=axis)
        out_slice = np.tensordot(selected, w, axes=([axis], [0]))
        out_slice = np.moveaxis(out_slice, -1, axis) if out_slice.ndim == values.ndim else out_slice
        if axis == 1:
            out[:, new_index] = out_slice
        else:
            out[new_index, :] = out_slice
    return out


def _resample_layer_log_air(
    layer: np.ndarray,
    x_weights: list[tuple[np.ndarray, np.ndarray]],
    y_weights: list[tuple[np.ndarray, np.ndarray]],
) -> np.ndarray:
    air = layer >= AIR_THRESHOLD
    finite_positive = np.where(np.isfinite(layer) & (layer > 0.0), layer, np.nan)
    log_rho = np.log10(np.where(air, np.nan, finite_positive))

    air_x = _weighted_axis(air.astype(np.float64), x_weights, axis=1)
    air_xy = _weighted_axis(air_x, y_weights, axis=0)

    valid = np.isfinite(log_rho)
    log_x_num = _weighted_axis(np.where(valid, log_rho, 0.0), x_weights, axis=1)
    log_x_den = _weighted_axis(valid.astype(np.float64), x_weights, axis=1)
    log_x = np.divide(log_x_num, log_x_den, out=np.full_like(log_x_num, np.nan), where=log_x_den > 0.0)

    valid_x = np.isfinite(log_x)
    log_xy_num = _weighted_axis(np.where(valid_x, log_x, 0.0), y_weights, axis=0)
    log_xy_den = _weighted_axis(valid_x.astype(np.float64), y_weights, axis=0)
    log_xy = np.divide(log_xy_num, log_xy_den, out=np.full_like(log_xy_num, np.nan), where=log_xy_den > 0.0)

    result = np.power(10.0, log_xy)
    result[air_xy >= 0.5] = AIR_RHO
    result[~np.isfinite(result)] = AIR_RHO
    return result


def _next_nonempty_line(handle) -> str:
    for line in handle:
        if line.strip():
            return line
    raise EOFError("Unexpected end of file while reading model values")


def _format_widths(values: np.ndarray) -> str:
    return " ".join(f"{value:.12g}" for value in values)


def _format_rho_row(values: np.ndarray) -> str:
    return " ".join(f"{value:.6g}" for value in values)


def build_variant(input_path: Path, output_path: Path | None, dry_run: bool, core_x_count: int, core_y_count: int) -> None:
    with input_path.open("r", encoding="utf-8") as handle:
        comment = handle.readline().rstrip("\n")
        dims_line = handle.readline().rstrip("\n")
        dims = dims_line.split()
        nx, ny, nz_earth = map(int, dims[:3])
        tail = dims[3:]
        dx = np.array(_parse_values(handle.readline()), dtype=np.float64)
        dy = np.array(_parse_values(handle.readline()), dtype=np.float64)
        dz = np.array(_parse_values(handle.readline()), dtype=np.float64)

        if (nx, ny, nz_earth) != (476, 648, 142):
            raise ValueError(f"Unexpected source dimensions: {(nx, ny, nz_earth)}")
        if dx.size != nx or dy.size != ny or dz.size != nz_earth:
            raise ValueError("Header dimensions do not match dx/dy/dz counts")

        pad_sum = float(PAD_INNER_TO_OUTER.sum())
        if not np.isclose(pad_sum, float(dx[:45].sum())):
            raise ValueError("New padding sum does not match the old X padding extent")
        if not np.isclose(pad_sum, float(dy[:45].sum())):
            raise ValueError("New padding sum does not match the old Y padding extent")

        core_x = np.full(core_x_count, float(dx[45:431].sum()) / core_x_count, dtype=np.float64)
        core_y = np.full(core_y_count, float(dy[45:603].sum()) / core_y_count, dtype=np.float64)
        new_dx = np.concatenate((PAD_INNER_TO_OUTER[::-1], core_x, PAD_INNER_TO_OUTER))
        new_dy = np.concatenate((PAD_INNER_TO_OUTER[::-1], core_y, PAD_INNER_TO_OUTER))
        new_nx = new_dx.size
        new_ny = new_dy.size
        new_cells = new_nx * new_ny * nz_earth

        print(f"source dims: {nx} {ny} {nz_earth} cells={nx * ny * nz_earth:,}")
        print(f"target dims: {new_nx} {new_ny} {nz_earth} cells={new_cells:,}")
        print(f"x extent: old={dx.sum():.3f} new={new_dx.sum():.3f}")
        print(f"y extent: old={dy.sum():.3f} new={new_dy.sum():.3f}")
        print(f"core dx={core_x[0]:.6f} core dy={core_y[0]:.6f}")
        print(f"padding extent per side={pad_sum:.3f}")

        if dry_run:
            return
        if output_path is None:
            raise ValueError("--output is required unless --dry-run is used")

        x_weights = _overlap_weights(dx, new_dx)
        y_weights = _overlap_weights(dy, new_dy)

        with output_path.open("w", encoding="utf-8", newline="\n") as out:
            out.write(comment + "\n")
            out.write(f"{new_nx} {new_ny} {nz_earth} {' '.join(tail)}\n")
            out.write(_format_widths(new_dx) + "\n")
            out.write(_format_widths(new_dy) + "\n")
            out.write(_format_widths(dz) + "\n\n")

            for layer_index in range(nz_earth):
                rows = np.empty((ny, nx), dtype=np.float64)
                for row_index in range(ny):
                    line = _next_nonempty_line(handle)
                    values = np.array(_parse_values(line), dtype=np.float64)
                    if values.size != nx:
                        raise ValueError(
                            f"Layer {layer_index + 1}, row {row_index + 1}: "
                            f"expected {nx} values, got {values.size}"
                        )
                    rows[row_index, :] = values[::-1]

                new_layer = _resample_layer_log_air(rows, x_weights, y_weights)
                for row_index in range(new_ny):
                    out.write(_format_rho_row(new_layer[row_index, ::-1]) + "\n")
                out.write("\n")

                if (layer_index + 1) % 10 == 0 or layer_index + 1 == nz_earth:
                    print(f"wrote layer {layer_index + 1}/{nz_earth}")

            rest = list(handle)
            while rest and not rest[0].strip():
                rest.pop(0)
            out.writelines(rest)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--core-x-count", type=int, default=322)
    parser.add_argument("--core-y-count", type=int, default=465)
    args = parser.parse_args()
    build_variant(args.input, args.output, args.dry_run, args.core_x_count, args.core_y_count)


if __name__ == "__main__":
    main()
