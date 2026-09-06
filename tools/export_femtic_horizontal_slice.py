from __future__ import annotations

import argparse
import csv
import re
from pathlib import Path
from typing import Iterable, List

import numpy as np
from vtk import vtkUnstructuredGridReader
from vtkmodules.util.numpy_support import vtk_to_numpy


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Export a horizontal resistivity slice from FEMTIC results. "
            "The script uses resistivity_block_iterN.dat and one matching "
            "result_*_iterN.vtk file."
        )
    )
    parser.add_argument(
        "--block",
        required=True,
        help="Path to resistivity_block_iterN.dat.",
    )
    parser.add_argument(
        "--vtk",
        help=(
            "Path to any matching result_*_iterN.vtk file. "
            "If omitted, the script will try to find one automatically."
        ),
    )
    parser.add_argument(
        "--depth-km",
        required=True,
        type=float,
        help="Depth below the surface in km.",
    )
    parser.add_argument(
        "--output",
        required=True,
        help="Output CSV path.",
    )
    parser.add_argument(
        "--exclude-air-threshold",
        type=float,
        default=1.0e9,
        help="Ignore cells with resistivity >= this threshold. Default: 1e9.",
    )
    return parser.parse_args()


def _load_block_resistivities(block_path: Path) -> np.ndarray:
    with block_path.open("r", encoding="utf-8", errors="replace") as handle:
        header = handle.readline().split()
        if len(header) < 2:
            raise ValueError(f"Unexpected FEMTIC block header in {block_path}")
        n_elements = int(header[0])
        n_blocks = int(header[1])
        for _ in range(n_elements):
            handle.readline()
        resistivities = np.empty(n_blocks, dtype=float)
        for index in range(n_blocks):
            parts = handle.readline().split()
            if len(parts) < 2:
                raise ValueError(
                    f"Unexpected block entry #{index} while reading {block_path}"
                )
            resistivities[index] = float(parts[1])
    return resistivities


def _infer_iteration(block_path: Path) -> str:
    match = re.search(r"iter(\d+)", block_path.name)
    if match is None:
        raise ValueError(
            f"Cannot infer iteration number from block file name: {block_path.name}"
        )
    return match.group(1)


def _find_matching_vtk(block_path: Path) -> Path:
    iteration = _infer_iteration(block_path)
    vtk_candidates = sorted(block_path.parent.glob(f"result_*_iter{iteration}.vtk"))
    if not vtk_candidates:
        raise FileNotFoundError(
            f"No result_*_iter{iteration}.vtk files found next to {block_path}"
        )
    return vtk_candidates[0]


def _load_grid_block_ids(vtk_path: Path) -> tuple[object, np.ndarray]:
    reader = vtkUnstructuredGridReader()
    reader.SetFileName(str(vtk_path))
    reader.Update()
    grid = reader.GetOutput()
    block_array = grid.GetCellData().GetArray("blockIDs")
    if block_array is None:
        raise ValueError(f"VTK file has no blockIDs array: {vtk_path}")
    block_ids = vtk_to_numpy(block_array).astype(np.int64)
    return grid, block_ids


def _iter_slice_rows(
    grid: object,
    block_ids: np.ndarray,
    block_resistivities: np.ndarray,
    depth_m: float,
    exclude_air_threshold: float,
) -> Iterable[dict[str, float | int]]:
    bounds = [0.0] * 6
    for cell_index in range(grid.GetNumberOfCells()):
        grid.GetCell(cell_index).GetBounds(bounds)
        z_min = float(bounds[4])
        z_max = float(bounds[5])
        if not (z_min < depth_m <= z_max):
            continue

        block_id = int(block_ids[cell_index])
        resistivity = float(block_resistivities[block_id])
        if resistivity >= exclude_air_threshold:
            continue

        yield {
            "cell_index": cell_index,
            "block_id": block_id,
            "x_center_km": (float(bounds[0]) + float(bounds[1])) / 2000.0,
            "y_center_km": (float(bounds[2]) + float(bounds[3])) / 2000.0,
            "z_top_km": z_min / 1000.0,
            "z_bottom_km": z_max / 1000.0,
            "resistivity_ohm_m": resistivity,
        }


def _write_rows(output_path: Path, rows: List[dict[str, float | int]]) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "cell_index",
                "block_id",
                "x_center_km",
                "y_center_km",
                "z_top_km",
                "z_bottom_km",
                "resistivity_ohm_m",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    args = _parse_args()
    block_path = Path(args.block)
    vtk_path = Path(args.vtk) if args.vtk else _find_matching_vtk(block_path)
    output_path = Path(args.output)

    block_resistivities = _load_block_resistivities(block_path)
    grid, block_ids = _load_grid_block_ids(vtk_path)
    depth_m = float(args.depth_km) * 1000.0

    rows = list(
        _iter_slice_rows(
            grid=grid,
            block_ids=block_ids,
            block_resistivities=block_resistivities,
            depth_m=depth_m,
            exclude_air_threshold=float(args.exclude_air_threshold),
        )
    )
    rows.sort(key=lambda row: (row["y_center_km"], row["x_center_km"]))
    _write_rows(output_path, rows)

    if not rows:
        print(f"No cells intersect depth {args.depth_km:g} km")
        return

    resistivities = np.array([float(row["resistivity_ohm_m"]) for row in rows], dtype=float)
    print(f"VTK source: {vtk_path}")
    print(f"Rows written: {len(rows)}")
    print(f"Depth: {args.depth_km:g} km")
    print(
        "Resistivity range: "
        f"{resistivities.min():.6g} .. {resistivities.max():.6g} ohm m"
    )
    print(f"Median resistivity: {np.median(resistivities):.6g} ohm m")
    print(f"Output: {output_path}")


if __name__ == "__main__":
    main()
