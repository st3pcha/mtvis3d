"""Calculate sediment-cover longitudinal conductance from a ModEM model."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from tools.build_layered_rho import read_modem_model
from tools.convert_modem_to_mackie import _subdivisions


def calculate(model_path: Path, output: Path, nx: int, ny: int) -> tuple[float, float, float]:
    model = read_modem_model(model_path)
    dx = np.asarray(model["dx"])
    dy = np.asarray(model["dy"])
    dz = np.asarray(model["dz"])
    values = np.asarray(model["values"])
    centers_z = np.cumsum(dz) - dz / 2.0
    cover = centers_z < 3_000.0
    if not np.all(np.isfinite(values[cover]) & (values[cover] > 0.0)):
        raise ValueError("cover resistivity must be finite and positive")

    conductance = np.sum(dz[cover, None, None] / values[cover], axis=0)
    x_divisions = _subdivisions(dx, nx, central=True)
    y_divisions = _subdivisions(dy, ny, central=True)
    conductance = np.repeat(np.repeat(conductance, y_divisions, axis=0), x_divisions, axis=1)
    refined_dx = np.repeat(dx / x_divisions, x_divisions)
    refined_dy = np.repeat(dy / y_divisions, y_divisions)
    origin_x, origin_y, _ = model["origin"]
    x = (origin_x + np.cumsum(refined_dx) - refined_dx / 2.0) / 1_000.0
    y = (origin_y + np.cumsum(refined_dy) - refined_dy / 2.0) / 1_000.0
    xx, yy = np.meshgrid(x, y)

    cover_bottom = float(np.cumsum(dz)[np.flatnonzero(cover)[-1]])
    output.parent.mkdir(parents=True, exist_ok=True)
    np.savetxt(
        output,
        np.column_stack((xx.ravel(), yy.ravel(), conductance.ravel())),
        fmt=("%.6f", "%.6f", "%.9g"),
        header=f"X_km Y_km S_Siemens cover_bottom_m={cover_bottom:g}",
    )
    written = np.loadtxt(output)
    assert written.shape == (nx * ny, 3)
    assert np.allclose(written[:, 2].reshape(ny, nx), conductance)
    return float(conductance.min()), float(np.median(conductance)), float(conductance.max())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--nx", type=int, default=100)
    parser.add_argument("--ny", type=int, default=100)
    args = parser.parse_args()
    minimum, median, maximum = calculate(args.model, args.output, args.nx, args.ny)
    print(f"wrote {args.output}: {args.nx}x{args.ny}")
    print(f"S min/median/max: {minimum:.6g} / {median:.6g} / {maximum:.6g} S")


if __name__ == "__main__":
    main()
