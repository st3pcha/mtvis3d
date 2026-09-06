"""Build a layered ModEM model with a preserved shallow cover."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from mtvis.io_parsers import modem_ws_model_to_string


COVER_DEPTH_M = 3_000.0
LAYER_RESISTIVITIES = np.array([19.5, 1790.0, 825.0, 47.0])
LAYER_THICKNESSES_M = np.array([800.0, 30_600.0, 80_300.0])


def read_modem_model(path: Path) -> dict[str, object]:
    lines = path.read_text(encoding="utf-8").splitlines()
    header_index = next(
        index
        for index, line in enumerate(lines)
        if not line.lstrip().startswith("#") and len(line.split()) >= 5
    )
    header = lines[header_index].split()
    north_count, east_count, nz = map(int, header[:3])
    scale = header[4].lower()

    tokens = np.fromstring("\n".join(lines[header_index + 1 :]), sep=" ")
    geometry_count = north_count + east_count + nz
    model_count = north_count * east_count * nz
    if tokens.size < geometry_count + model_count:
        raise ValueError(f"{path}: incomplete ModEM model")

    north_widths = tokens[:north_count]
    east_start = north_count
    east_widths = tokens[east_start : east_start + east_count]
    dz_start = east_start + east_count
    dz = tokens[dz_start : dz_start + nz]
    values_start = dz_start + nz
    file_values = tokens[values_start : values_start + model_count]
    trailing = tokens[values_start + model_count :]

    values = (
        file_values.reshape(nz, east_count, north_count)[:, :, ::-1]
        .transpose(0, 2, 1)
        .copy()
    )
    if scale in {"log", "log10"}:
        values = np.power(10.0, values)
    elif scale in {"loge", "ln"}:
        values = np.exp(values)
    elif scale != "linear":
        raise ValueError(f"{path}: unsupported resistivity scale {scale!r}")

    origin_north, origin_east, origin_z = (
        trailing[:3] if trailing.size >= 3 else np.zeros(3)
    )
    rotation = float(trailing[3]) if trailing.size >= 4 else 0.0
    return {
        "dx": east_widths,
        "dy": north_widths,
        "dz": dz,
        "values": values,
        "origin": (float(origin_east), float(origin_north), float(origin_z)),
        "rotation": rotation,
    }


def build_layered_model(source_values: np.ndarray, dz: np.ndarray) -> np.ndarray:
    centers = np.cumsum(dz) - dz / 2.0
    boundaries = np.cumsum(LAYER_THICKNESSES_M)
    layer_indices = np.searchsorted(boundaries, centers, side="right")
    result = np.broadcast_to(
        LAYER_RESISTIVITIES[layer_indices, None, None], source_values.shape
    ).copy()
    result[centers < COVER_DEPTH_M] = source_values[centers < COVER_DEPTH_M]
    return result


def refine_twice(values: np.ndarray) -> np.ndarray:
    return np.repeat(np.repeat(np.repeat(values, 2, axis=0), 2, axis=1), 2, axis=2)


def write_model(path: Path, model: dict[str, object], values: np.ndarray) -> None:
    path.write_text(
        modem_ws_model_to_string(
            dx=np.asarray(model["dx"]),
            dy=np.asarray(model["dy"]),
            dz=np.asarray(model["dz"]),
            res_model=values,
            origin=model["origin"],
            rotation=float(model["rotation"]),
            comment="# Layered model with preserved upper 3 km",
        ),
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--refined-output", type=Path)
    args = parser.parse_args()

    output = args.output or args.source.with_name(f"{args.source.stem}_layered.rho")
    refined_output = args.refined_output or args.source.with_name(
        f"{args.source.stem}_layered_refined2x.rho"
    )

    model = read_modem_model(args.source)
    dz = np.asarray(model["dz"])
    values = build_layered_model(np.asarray(model["values"]), dz)
    write_model(output, model, values)

    refined = refine_twice(values)
    refined_model = {
        **model,
        "dx": np.repeat(np.asarray(model["dx"]) / 2.0, 2),
        "dy": np.repeat(np.asarray(model["dy"]) / 2.0, 2),
        "dz": np.repeat(dz / 2.0, 2),
    }
    write_model(refined_output, refined_model, refined)

    for z_offset in range(2):
        for y_offset in range(2):
            for x_offset in range(2):
                assert np.array_equal(
                    refined[z_offset::2, y_offset::2, x_offset::2], values
                )

    centers = np.cumsum(dz) - dz / 2.0
    edges = np.concatenate(([0.0], np.cumsum(dz)))
    labels = ["cover", "19.5", "1790", "825", "47"]
    groups = np.where(
        centers < COVER_DEPTH_M,
        0,
        np.searchsorted(np.cumsum(LAYER_THICKNESSES_M), centers) + 1,
    )
    for group, label in enumerate(labels):
        indices = np.flatnonzero(groups == group)
        if indices.size:
            print(f"{label:>5}: cells {indices[0] + 1}-{indices[-1] + 1}, "
                  f"edges {edges[indices[0]]:.0f}-{edges[indices[-1] + 1]:.0f} m")
    print(f"wrote {output} {values.shape[::-1]}")
    print(f"wrote {refined_output} {refined.shape[::-1]}")


if __name__ == "__main__":
    main()
