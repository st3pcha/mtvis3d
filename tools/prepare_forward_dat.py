"""Prepare a ModEM data file for forward modelling."""

from __future__ import annotations

import argparse
from pathlib import Path


HEADER = "# Period(s) Code GG_Lat GG_Lon X(m) Y(m) Z(m) Component Real Imag Error"


def convert(source: Path, output: Path) -> int:
    result: list[str] = []
    row_count = 0

    for line_number, line in enumerate(
        source.read_text(encoding="utf-8").splitlines(), start=1
    ):
        stripped = line.strip()
        if stripped.startswith("#"):
            result.append(HEADER if "Period(s)" in stripped else line)
            continue
        if not stripped or stripped.startswith(">"):
            result.append(line)
            continue

        fields = stripped.split()
        if len(fields) != 15:
            raise ValueError(f"{source}:{line_number}: expected 15 columns, got {len(fields)}")
        fields[8:11] = ["0", "0", "1"]
        result.append(" ".join(fields[:-4]))
        row_count += 1

    output.write_text("\n".join(result) + "\n", encoding="utf-8")

    data_rows = [
        line.split()
        for line in output.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith(("#", ">"))
    ]
    assert len(data_rows) == row_count
    assert all(len(row) == 11 and row[8:11] == ["0", "0", "1"] for row in data_rows)
    return row_count


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    output = args.output or args.source.with_name(f"{args.source.stem}_forward_zeroed.dat")
    print(f"wrote {output}: {convert(args.source, output)} data rows")


if __name__ == "__main__":
    main()
