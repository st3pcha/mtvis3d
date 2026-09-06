"""Convert FEMTIC geometry from X=east/Y=north to X=north/Y=east.

Only station coordinates are swapped in observe.dat; measured values and errors
remain in their original component columns.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import tempfile
from pathlib import Path
from typing import TextIO


_NODE_ORDER = (0, 3, 2, 1, 4, 7, 6, 5)
_FACE_ORDER = (2, 3, 0, 1, 4, 5)
_OBSERVE_ROW_TOKENS = {"MT": 17, "VTF": 9}


def _tokens(line: str) -> list[str]:
    return re.findall(r"\S+", line)


def _replace_tokens(line: str, values: list[str]) -> str:
    matches = list(re.finditer(r"\S+", line))
    if len(matches) != len(values):
        raise ValueError("token count changed while rewriting a line")
    pieces: list[str] = []
    position = 0
    for match, value in zip(matches, values):
        pieces.append(line[position : match.start()])
        pieces.append(value)
        position = match.end()
    pieces.append(line[position:])
    return "".join(pieces)


def _readline(stream: TextIO, context: str) -> str:
    line = stream.readline()
    if line == "":
        raise ValueError(f"unexpected end of file while reading {context}")
    return line


def _single_count(line: str, context: str) -> int:
    values = _tokens(line)
    if len(values) != 1:
        raise ValueError(f"{context}: expected one integer")
    try:
        value = int(values[0])
    except ValueError as error:
        raise ValueError(f"{context}: invalid integer {values[0]!r}") from error
    if value < 0:
        raise ValueError(f"{context}: negative count")
    return value


def transform_mesh(source: Path, destination: Path) -> dict[str, int]:
    with source.open("r", encoding="ascii", newline="") as reader, destination.open(
        "w", encoding="ascii", newline=""
    ) as writer:
        header = _readline(reader, "mesh type")
        if _tokens(header) != ["DHEXA"]:
            raise ValueError(f"{source}: expected DHEXA mesh")
        writer.write(header)

        node_count_line = _readline(reader, "node count")
        node_count = _single_count(node_count_line, "node count")
        writer.write(node_count_line)
        for expected_id in range(node_count):
            line = _readline(reader, f"node {expected_id}")
            values = _tokens(line)
            if len(values) != 4 or int(values[0]) != expected_id:
                raise ValueError(f"node {expected_id}: invalid record")
            writer.write(_replace_tokens(line, [values[0], values[2], values[1], values[3]]))

        element_count_line = _readline(reader, "element count")
        element_count = _single_count(element_count_line, "element count")
        writer.write(element_count_line)
        for expected_id in range(element_count):
            element_line = _readline(reader, f"element {expected_id}")
            values = _tokens(element_line)
            if len(values) != 9 or int(values[0]) != expected_id:
                raise ValueError(f"element {expected_id}: invalid connectivity record")
            nodes = values[1:]
            writer.write(
                _replace_tokens(
                    element_line,
                    [values[0], *(nodes[index] for index in _NODE_ORDER)],
                )
            )

            neighbours = [
                _readline(reader, f"element {expected_id}, neighbour face {face}")
                for face in range(6)
            ]
            for face, line in enumerate(neighbours):
                neighbour_values = _tokens(line)
                if not neighbour_values:
                    raise ValueError(f"element {expected_id}, face {face}: empty record")
                count = int(neighbour_values[0])
                if count == -1:
                    valid = len(neighbour_values) == 1
                else:
                    valid = count >= 1 and len(neighbour_values) == count + 1
                if not valid:
                    raise ValueError(f"element {expected_id}, face {face}: invalid neighbours")
            for source_face in _FACE_ORDER:
                writer.write(neighbours[source_face])

        boundaries: list[tuple[str, list[str]]] = []
        for face in range(6):
            count_line = _readline(reader, f"boundary face {face} count")
            count = _single_count(count_line, f"boundary face {face} count")
            records = []
            for record_index in range(count):
                line = _readline(reader, f"boundary face {face}, record {record_index}")
                values = _tokens(line)
                if len(values) != 2 or int(values[1]) != face:
                    raise ValueError(f"boundary face {face}: invalid element record")
                records.append(line)
            boundaries.append((count_line, records))

        for target_face, source_face in enumerate(_FACE_ORDER):
            count_line, records = boundaries[source_face]
            writer.write(count_line)
            for line in records:
                values = _tokens(line)
                writer.write(_replace_tokens(line, [values[0], str(target_face)]))

        surface_count_line = _readline(reader, "earth-surface count")
        surface_count = _single_count(surface_count_line, "earth-surface count")
        writer.write(surface_count_line)
        for record_index in range(surface_count):
            line = _readline(reader, f"earth-surface record {record_index}")
            values = _tokens(line)
            if len(values) != 2 or int(values[1]) != 4:
                raise ValueError("earth-surface record must reference face 4")
            writer.write(line)

        if any(line.strip() for line in reader):
            raise ValueError("unexpected data after the earth-surface section")

    return {
        "nodes": node_count,
        "elements": element_count,
        "surface_elements": surface_count,
    }


def transform_vtk(source: Path, destination: Path) -> dict[str, int]:
    """Swap DHEXA X/Y geometry in a legacy ASCII VTK, preserving all data arrays."""
    with source.open("r", encoding="ascii", newline="") as reader, destination.open(
        "w", encoding="ascii", newline=""
    ) as writer:
        while True:
            points_header = _readline(reader, "VTK POINTS header")
            writer.write(points_header)
            values = _tokens(points_header)
            if values and values[0] == "POINTS":
                break
        if len(values) != 3:
            raise ValueError("invalid VTK POINTS header")
        point_count = int(values[1])

        for point_index in range(point_count):
            line = _readline(reader, f"VTK point {point_index}")
            values = _tokens(line)
            if len(values) != 3:
                raise ValueError("only one-point-per-line legacy ASCII VTK is supported")
            writer.write(_replace_tokens(line, [values[1], values[0], values[2]]))

        cells_header = _readline(reader, "VTK CELLS header")
        values = _tokens(cells_header)
        if len(values) != 3 or values[0] != "CELLS":
            raise ValueError("invalid VTK CELLS header")
        cell_count = int(values[1])
        if int(values[2]) != 9 * cell_count:
            raise ValueError("VTK must contain only eight-node cells")
        writer.write(cells_header)

        for cell_index in range(cell_count):
            line = _readline(reader, f"VTK cell {cell_index}")
            values = _tokens(line)
            if len(values) != 9 or values[0] != "8":
                raise ValueError("VTK must contain only eight-node cells")
            nodes = values[1:]
            writer.write(
                _replace_tokens(line, [values[0], *(nodes[index] for index in _NODE_ORDER)])
            )

        cell_types_header = _readline(reader, "VTK CELL_TYPES header")
        values = _tokens(cell_types_header)
        if values != ["CELL_TYPES", str(cell_count)]:
            raise ValueError("invalid VTK CELL_TYPES header")
        writer.write(cell_types_header)
        for cell_index in range(cell_count):
            line = _readline(reader, f"VTK cell type {cell_index}")
            if _tokens(line) != ["12"]:
                raise ValueError("VTK must contain only linear hexahedra")
            writer.write(line)

        for line in reader:
            writer.write(line)

    return {"points": point_count, "cells": cell_count}


def transform_observe(source: Path, destination: Path) -> dict[str, int]:
    with source.open("r", encoding="ascii", newline="") as stream:
        lines = stream.readlines()
    output: list[str] = []
    index = 0
    block_counts: dict[str, int] = {}

    while index < len(lines):
        if not lines[index].strip():
            output.append(lines[index])
            index += 1
            continue

        header = lines[index]
        header_values = _tokens(header)
        if header_values == ["END"]:
            output.extend(lines[index:])
            if any(line.strip() for line in lines[index + 1 :]):
                raise ValueError("unexpected data after observe END marker")
            break
        if len(header_values) != 2 or header_values[0] not in _OBSERVE_ROW_TOKENS:
            raise ValueError(f"observe line {index + 1}: unsupported block header")
        block = header_values[0]
        site_count = int(header_values[1])
        block_counts[block] = block_counts.get(block, 0) + site_count
        output.append(header)
        index += 1

        expected_row_tokens = _OBSERVE_ROW_TOKENS[block]
        for site_index in range(site_count):
            site_line = lines[index]
            site_values = _tokens(site_line)
            if len(site_values) < 4:
                raise ValueError(f"{block} site {site_index}: invalid header")
            output.append(
                _replace_tokens(
                    site_line,
                    [*site_values[:-2], site_values[-1], site_values[-2]],
                )
            )
            index += 1

            frequency_line = lines[index]
            frequency_count = _single_count(frequency_line, f"{block} site {site_index} frequencies")
            output.append(frequency_line)
            index += 1

            for frequency_index in range(frequency_count):
                row = lines[index]
                values = _tokens(row)
                if len(values) != expected_row_tokens:
                    raise ValueError(
                        f"{block} site {site_index}, row {frequency_index}: "
                        f"expected {expected_row_tokens} values, got {len(values)}"
                    )
                output.append(row)
                index += 1

    with destination.open("w", encoding="ascii", newline="") as stream:
        stream.writelines(output)
    return block_counts


def validate_resistivity(path: Path, expected_elements: int) -> dict[str, int]:
    with path.open("r", encoding="ascii", newline="") as reader:
        header = _tokens(_readline(reader, "resistivity header"))
        if len(header) != 2:
            raise ValueError("invalid resistivity header")
        element_count, block_count = map(int, header)
        if element_count != expected_elements:
            raise ValueError(
                f"resistivity has {element_count} elements, mesh has {expected_elements}"
            )

        for expected_id in range(element_count):
            values = _tokens(_readline(reader, f"resistivity element {expected_id}"))
            if len(values) != 2 or int(values[0]) != expected_id:
                raise ValueError(f"resistivity element {expected_id}: invalid block mapping")
            block_id = int(values[1])
            if not 0 <= block_id < block_count:
                raise ValueError(f"resistivity element {expected_id}: invalid block id {block_id}")

        for expected_id in range(block_count):
            values = _tokens(_readline(reader, f"resistivity block {expected_id}"))
            if len(values) != 6 or int(values[0]) != expected_id:
                raise ValueError(
                    "only the verified isotropic resistivity-block format is supported"
                )

        if any(line.strip() for line in reader):
            raise ValueError("unexpected data after resistivity blocks")

    return {"elements": element_count, "blocks": block_count}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def convert_directory(source_dir: Path, destination_dir: Path) -> None:
    source_dir = source_dir.resolve()
    destination_dir = destination_dir.resolve()
    if destination_dir.exists():
        raise FileExistsError(f"destination already exists: {destination_dir}")

    mesh_source = source_dir / "mesh.dat"
    observe_source = source_dir / "observe.dat"
    resistivity_source = source_dir / "resistivity_block_iter0.dat"
    for path in (mesh_source, observe_source, resistivity_source):
        if not path.is_file():
            raise FileNotFoundError(path)

    staging = Path(tempfile.mkdtemp(prefix=f".{destination_dir.name}.", dir=destination_dir.parent))
    try:
        mesh_destination = staging / mesh_source.name
        observe_destination = staging / observe_source.name
        resistivity_destination = staging / resistivity_source.name

        mesh_stats = transform_mesh(mesh_source, mesh_destination)
        observe_stats = transform_observe(observe_source, observe_destination)
        resistivity_stats = validate_resistivity(
            resistivity_source, expected_elements=mesh_stats["elements"]
        )
        shutil.copy2(resistivity_source, resistivity_destination)

        roundtrip_mesh = staging / ".mesh.roundtrip"
        roundtrip_observe = staging / ".observe.roundtrip"
        transform_mesh(mesh_destination, roundtrip_mesh)
        transform_observe(observe_destination, roundtrip_observe)
        if _sha256(roundtrip_mesh) != _sha256(mesh_source):
            raise ValueError("mesh round-trip verification failed")
        if _sha256(roundtrip_observe) != _sha256(observe_source):
            raise ValueError("observe round-trip verification failed")
        roundtrip_mesh.unlink()
        roundtrip_observe.unlink()

        if _sha256(resistivity_destination) != _sha256(resistivity_source):
            raise ValueError("resistivity copy verification failed")

        staging.rename(destination_dir)
        print(f"Created: {destination_dir}")
        print(
            f"Mesh: {mesh_stats['nodes']} nodes, {mesh_stats['elements']} elements, "
            f"{mesh_stats['surface_elements']} surface elements"
        )
        print(f"Observe: {observe_stats}")
        print(f"Resistivity: {resistivity_stats['blocks']} isotropic blocks (copied unchanged)")
        print("Exact inverse round-trip: OK")
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_dir", type=Path)
    parser.add_argument("destination_dir", type=Path)
    args = parser.parse_args()
    convert_directory(args.source_dir, args.destination_dir)


if __name__ == "__main__":
    main()
