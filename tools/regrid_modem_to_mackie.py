"""Regrid a ModEM model onto a Mackie mesh by volume-averaged conductivity."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import numpy as np

from tools.build_layered_rho import read_modem_model
from tools.convert_modem_to_mackie import _write_model, read_mackie_geometry, write_periods


def _edges(widths: np.ndarray, origin: float) -> np.ndarray:
    return origin + np.concatenate(([0.0], np.cumsum(widths)))


def _overlaps(target_edges: np.ndarray, source_edges: np.ndarray) -> np.ndarray:
    left = np.maximum(target_edges[:-1, None], source_edges[None, :-1])
    right = np.minimum(target_edges[1:, None], source_edges[None, 1:])
    return np.maximum(0.0, right - left)


def _station_bounds(data_path: Path, margin_m: float) -> tuple[float, float, float, float]:
    coordinates = []
    for line in data_path.read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if fields and not fields[0].startswith(("#", ">")) and len(fields) >= 11:
            coordinates.append((float(fields[4]), float(fields[5])))
    if not coordinates:
        raise ValueError(f"{data_path}: no station coordinates found")
    points = np.asarray(coordinates)
    return (
        float(points[:, 0].min() - margin_m),
        float(points[:, 0].max() + margin_m),
        float(points[:, 1].min() - margin_m),
        float(points[:, 1].max() + margin_m),
    )


def _union_edges(
    source: np.ndarray, target: np.ndarray, lower: float, upper: float, extra: tuple[float, ...] = ()
) -> np.ndarray:
    values = np.concatenate(
        ([lower, upper], source[(source > lower) & (source < upper)],
         target[(target > lower) & (target < upper)], np.asarray(extra))
    )
    return np.unique(np.round(values[(values >= lower) & (values <= upper)], 6))


def _weighted_percentile(values: np.ndarray, weights: np.ndarray, quantile: float) -> float:
    values = np.asarray(values).ravel()
    weights = np.asarray(weights).ravel()
    order = np.argsort(values)
    cumulative = np.cumsum(weights[order])
    return float(values[order][np.searchsorted(cumulative, quantile * cumulative[-1])])


def _log_metrics(source: np.ndarray, target: np.ndarray, weights: np.ndarray) -> dict[str, float]:
    difference = np.log10(target / source)
    absolute = np.abs(difference)
    total = weights.sum()
    return {
        "mean_signed_log10": float(np.sum(weights * difference) / total),
        "mae_log10": float(np.sum(weights * absolute) / total),
        "rmse_log10": float(np.sqrt(np.sum(weights * difference**2) / total)),
        "p95_factor": float(10.0 ** _weighted_percentile(absolute, weights, 0.95)),
        "volume_factor_gt_2_pct": float(100.0 * weights[absolute > np.log10(2.0)].sum() / total),
    }


def _comparison_metrics(
    source_values: np.ndarray,
    target_values: np.ndarray,
    source_edges: tuple[np.ndarray, np.ndarray, np.ndarray],
    target_edges: tuple[np.ndarray, np.ndarray, np.ndarray],
    bounds: tuple[float, float, float, float],
) -> dict[str, object]:
    sx, sy, sz = source_edges
    tx, ty, tz = target_edges
    xmin, xmax, ymin, ymax = bounds
    zmax = min(float(sz[-1]), float(tz[-1]), 200_000.0)
    ux = _union_edges(sx, tx, xmin, xmax)
    uy = _union_edges(sy, ty, ymin, ymax)
    uz = _union_edges(sz, tz, 0.0, zmax, (2_851.0, 31_400.0))
    cx = (ux[:-1] + ux[1:]) / 2.0
    cy = (uy[:-1] + uy[1:]) / 2.0
    cz = (uz[:-1] + uz[1:]) / 2.0
    source_indices = (
        np.searchsorted(sz, cz, side="right") - 1,
        np.searchsorted(sy, cy, side="right") - 1,
        np.searchsorted(sx, cx, side="right") - 1,
    )
    target_indices = (
        np.searchsorted(tz, cz, side="right") - 1,
        np.searchsorted(ty, cy, side="right") - 1,
        np.searchsorted(tx, cx, side="right") - 1,
    )
    source = source_values[np.ix_(*source_indices)]
    target = target_values[np.ix_(*target_indices)]
    dz = np.diff(uz)
    dy = np.diff(uy)
    dx = np.diff(ux)
    volumes = dz[:, None, None] * dy[None, :, None] * dx[None, None, :]

    zones = {}
    for name, bottom in (("cover_0_2851m", 2_851.0), ("upper_0_31400m", 31_400.0),
                         ("full_0_200000m", zmax)):
        mask = uz[1:] <= bottom + 1e-6
        zone_weights = np.broadcast_to(volumes, source.shape)[mask]
        zones[name] = _log_metrics(source[mask], target[mask], zone_weights)

    cover = uz[1:] <= 2_851.0 + 1e-6
    source_s = np.sum(dz[cover, None, None] / source[cover], axis=0)
    target_s = np.sum(dz[cover, None, None] / target[cover], axis=0)
    areas = dy[:, None] * dx[None, :]
    relative_s = np.abs(target_s - source_s) / source_s
    conductance = {
        "area_weighted_mean_relative_pct": float(100.0 * np.sum(areas * relative_s) / areas.sum()),
        "area_weighted_p95_relative_pct": float(
            100.0 * _weighted_percentile(relative_s.ravel(), areas.ravel(), 0.95)
        ),
        "source_min_S": float(source_s.min()),
        "source_max_S": float(source_s.max()),
        "target_min_S": float(target_s.min()),
        "target_max_S": float(target_s.max()),
    }
    return {"bounds_m": [xmin, xmax, ymin, ymax], "zones": zones, "conductance": conductance}


def regrid(
    source_path: Path,
    template_path: Path,
    data_path: Path,
    output_path: Path,
    metrics_path: Path,
    margin_m: float,
) -> tuple[int, int, int]:
    model = read_modem_model(source_path)
    source_dx = np.asarray(model["dx"])
    source_dy = np.asarray(model["dy"])
    source_dz = np.asarray(model["dz"])
    source_values = np.asarray(model["values"])
    origin_x, origin_y, origin_z = model["origin"]
    source_x = _edges(source_dx, origin_x)
    source_y = _edges(source_dy, origin_y)
    source_z = _edges(source_dz, origin_z)

    mackie_dx, mackie_dy, target_dz = read_mackie_geometry(template_path)
    target_dx, target_dy = mackie_dy, mackie_dx
    center_x = (source_x[0] + source_x[-1]) / 2.0
    center_y = (source_y[0] + source_y[-1]) / 2.0
    target_x = _edges(target_dx, center_x - target_dx.sum() / 2.0)
    target_y = _edges(target_dy, center_y - target_dy.sum() / 2.0)
    target_z = _edges(target_dz, origin_z)
    wx = _overlaps(target_x, source_x)
    wy = _overlaps(target_y, source_y)
    wz = _overlaps(target_z, source_z)
    if not (
        np.allclose(wx.sum(axis=1), target_dx)
        and np.allclose(wy.sum(axis=1), target_dy)
        and np.allclose(wz.sum(axis=1), target_dz)
    ):
        raise ValueError("template grid extends beyond the source model")

    conductivity = 1.0 / source_values
    averaged_x = np.einsum("zyx,cx->zyc", conductivity, wx, optimize=True)
    averaged_y = np.einsum("zyc,by->zbc", averaged_x, wy, optimize=True)
    numerator = np.einsum("zbc,az->abc", averaged_y, wz, optimize=True)
    volumes = target_dz[:, None, None] * target_dy[None, :, None] * target_dx[None, None, :]
    target_values = volumes / numerator
    dimensions = _write_model(target_dx, target_dy, target_dz, target_values, output_path)

    bounds = _station_bounds(data_path, margin_m)
    metrics = _comparison_metrics(
        source_values,
        target_values,
        (source_x, source_y, source_z),
        (target_x, target_y, target_z),
        bounds,
    )
    metrics.update(
        {
            "method": "volume-weighted arithmetic mean of conductivity",
            "margin_m": margin_m,
            "source_model": str(source_path),
            "template_model": str(template_path),
            "output_model": str(output_path),
        }
    )
    metrics_path.write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    return dimensions


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("template", type=Path)
    parser.add_argument("data", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--margin-km", type=float, default=20.0)
    parser.add_argument("--stations", type=Path)
    args = parser.parse_args()
    metrics_path = args.output.with_name(f"{args.output.name}_metrics.json")
    dimensions = regrid(
        args.source,
        args.template,
        args.data,
        args.output,
        metrics_path,
        args.margin_km * 1_000.0,
    )
    write_periods(args.data, args.output.with_name(f"{args.output.name}.t"))
    if args.stations:
        shutil.copyfile(args.stations, args.output.with_name(f"{args.output.name}.sts"))
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    print(f"wrote {args.output}: {dimensions[0]}x{dimensions[1]}x{dimensions[2]}")
    print(f"wrote {metrics_path}")
    for name, values in metrics["zones"].items():
        print(f"{name}: MAElog={values['mae_log10']:.5f}, p95 factor={values['p95_factor']:.3f}")
    print(
        "S mean/p95 error: "
        f"{metrics['conductance']['area_weighted_mean_relative_pct']:.2f}% / "
        f"{metrics['conductance']['area_weighted_p95_relative_pct']:.2f}%"
    )


if __name__ == "__main__":
    main()
