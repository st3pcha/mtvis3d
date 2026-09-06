"""Convert a ModEM model and data periods to Mackie forward inputs."""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np

from tools.build_layered_rho import build_layered_model, read_modem_model


def _lines(values: np.ndarray, size: int = 10) -> list[str]:
    return [
        " ".join(f"{value:.12g}" for value in values[start : start + size])
        for start in range(0, values.size, size)
    ]


def _write_model(
    dx: np.ndarray,
    dy: np.ndarray,
    dz: np.ndarray,
    values: np.ndarray,
    output: Path,
) -> tuple[int, int, int]:
    # Existing Mackie projects use x=north and y=east.
    dx, dy = dy, dx
    values = values.transpose(0, 2, 1)
    nz, ny, nx = values.shape

    result = [f"{nx} {ny} {nz} VAL", *_lines(dx), *_lines(dy), *_lines(dz)]
    for layer, layer_values in enumerate(values, start=1):
        result.append(str(layer))
        result.extend(" ".join(f"{value:.6g}" for value in row) for row in layer_values)

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(result) + "\n", encoding="ascii")

    written = output.read_text(encoding="ascii").splitlines()
    first_layer_line = 1 + math.ceil(nx / 10) + math.ceil(ny / 10) + math.ceil(nz / 10)
    assert written[0] == f"{nx} {ny} {nz} VAL"
    for layer in range(nz):
        start = first_layer_line + layer * (ny + 1)
        assert written[start] == str(layer + 1)
        assert all(len(row.split()) == nx for row in written[start + 1 : start + 1 + ny])
    return nx, ny, nz


def write_model(source: Path, output: Path) -> tuple[int, int, int]:
    model = read_modem_model(source)
    return _write_model(
        np.asarray(model["dx"]),
        np.asarray(model["dy"]),
        np.asarray(model["dz"]),
        np.asarray(model["values"]),
        output,
    )


def read_mackie_geometry(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    lines = path.read_text(encoding="ascii").splitlines()
    nx, ny, nz = map(int, lines[0].split()[:3])
    tokens = np.fromstring("\n".join(lines[1:]), sep=" ")
    return tokens[:nx], tokens[nx : nx + ny], tokens[nx + ny : nx + ny + nz]


def _target_centers(source_edges: np.ndarray, widths: np.ndarray) -> np.ndarray:
    start = (source_edges[0] + source_edges[-1] - widths.sum()) / 2.0
    return start + np.cumsum(widths) - widths / 2.0


def _containing_cells(source_edges: np.ndarray, target_centers: np.ndarray) -> np.ndarray:
    if target_centers[0] < source_edges[0] or target_centers[-1] > source_edges[-1]:
        raise ValueError("template grid extends beyond the ModEM grid")
    return np.searchsorted(source_edges, target_centers, side="right") - 1


def write_template_model(
    source: Path, template: Path, output: Path
) -> tuple[int, int, int]:
    model = read_modem_model(source)
    mackie_dx, mackie_dy, dz = read_mackie_geometry(template)
    dx, dy = mackie_dy, mackie_dx
    source_dx = np.asarray(model["dx"])
    source_dy = np.asarray(model["dy"])
    source_dz = np.asarray(model["dz"])
    origin_x, origin_y, origin_z = model["origin"]
    source_x = origin_x + np.concatenate(([0.0], np.cumsum(source_dx)))
    source_y = origin_y + np.concatenate(([0.0], np.cumsum(source_dy)))
    source_z = origin_z + np.concatenate(([0.0], np.cumsum(source_dz)))

    ix = _containing_cells(source_x, _target_centers(source_x, dx))
    iy = _containing_cells(source_y, _target_centers(source_y, dy))
    target_z = origin_z + np.cumsum(dz) - dz / 2.0
    iz = _containing_cells(source_z, target_z)
    sampled = np.asarray(model["values"])[np.ix_(iz, iy, ix)]
    values = build_layered_model(sampled, dz)
    return _write_model(dx, dy, dz, values, output)


def _subdivisions(widths: np.ndarray, target_count: int, *, central: bool) -> np.ndarray:
    source_count = widths.size
    if target_count < source_count:
        raise ValueError("target dimensions cannot merge source cells")
    divisions = np.full(source_count, target_count // source_count, dtype=int)
    remainder = target_count % source_count
    if remainder:
        if central:
            centers = np.cumsum(widths) - widths / 2.0
            order = np.argsort(np.abs(centers - widths.sum() / 2.0), kind="stable")
        else:
            order = np.argsort(-widths, kind="stable")
        divisions[order[:remainder]] += 1
    return divisions


def write_subdivided_model(
    source: Path, dimensions: tuple[int, int, int], output: Path
) -> tuple[int, int, int]:
    model = read_modem_model(source)
    dx = np.asarray(model["dx"])
    dy = np.asarray(model["dy"])
    dz = np.asarray(model["dz"])
    values = np.asarray(model["values"])
    x_divisions = _subdivisions(dx, dimensions[1], central=True)
    y_divisions = _subdivisions(dy, dimensions[0], central=True)
    z_divisions = _subdivisions(dz, dimensions[2], central=False)

    refined = np.repeat(values, z_divisions, axis=0)
    refined = np.repeat(refined, y_divisions, axis=1)
    refined = np.repeat(refined, x_divisions, axis=2)
    return _write_model(
        np.repeat(dx / x_divisions, x_divisions),
        np.repeat(dy / y_divisions, y_divisions),
        np.repeat(dz / z_divisions, z_divisions),
        refined,
        output,
    )


def read_periods(data_path: Path) -> np.ndarray:
    periods = {
        float(fields[0])
        for line in data_path.read_text(encoding="utf-8").splitlines()
        if (fields := line.split())
        and not fields[0].startswith(("#", ">"))
        and len(fields) >= 11
    }
    if not periods:
        raise ValueError(f"{data_path}: no ModEM data rows found")
    return np.array(sorted(periods))


def write_periods(data_path: Path, output: Path) -> int:
    periods = read_periods(data_path)
    output.write_text(
        "\n".join([str(periods.size), *_lines(periods)]) + "\n",
        encoding="ascii",
    )
    written = output.read_text(encoding="ascii").split()
    assert int(written[0]) == periods.size == len(written) - 1
    assert np.allclose(np.array(written[1:], dtype=float), periods)
    return periods.size


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model", type=Path)
    parser.add_argument("data", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--template", type=Path)
    parser.add_argument("--dimensions", nargs=3, type=int, metavar=("NX", "NY", "NZ"))
    args = parser.parse_args()

    if args.template and args.dimensions:
        parser.error("--template and --dimensions are mutually exclusive")
    if args.dimensions:
        dimensions = write_subdivided_model(args.model, tuple(args.dimensions), args.output)
    elif args.template:
        dimensions = write_template_model(args.model, args.template, args.output)
    else:
        dimensions = write_model(args.model, args.output)
    period_count = write_periods(args.data, args.output.with_name(f"{args.output.name}.t"))
    print(f"wrote {args.output}: {dimensions[0]}x{dimensions[1]}x{dimensions[2]}")
    print(f"wrote {args.output}.t: {period_count} periods")


if __name__ == "__main__":
    main()
