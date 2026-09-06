"""Convert a ModEM response file to the legacy MTDA/Mackie text tables."""

from __future__ import annotations

import argparse
import cmath
import math
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mtvis.io_parsers import _interpolate_series_log_period, read_modem_file
from mtvis.mt_data_structures import Component, ComponentData, FrequencyData, StationData


MU0 = 4.0 * math.pi * 1e-7
MODEM_TO_OHM = 1_000.0 * MU0
GRID_INDICES = tuple(range(15, 86, 5))
TARGET_PERIODS = (0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 50.0, 100.0, 200.0, 500.0, 1_000.0, 2_000.0, 5_000.0)
STATION_NAME = re.compile(r"^nx=(\d+)_ny=(\d+)$", re.IGNORECASE)
OUTPUT_NAME = re.compile(r"^(?:x\d{2}y\d{2}|pr\d{2}|T\d{2})\.txt$")

HEADER_BODY = (
    "re(Ex1)      im(Ex1)      re(Ey1)      im(Ey1)      re(Hx1)      im(Hx1)      re(Hy1)      im(Hy1)      "
    "re(Ex2)      im(Ex2)      re(Ey2)      im(Ey2)      re(Hx2)      im(Hx2)      re(Hy2)      im(Hy2)      "
    "re(Zxx)      im(Zxx)      re(Zxy)      im(Zxy)      re(Zyx)      im(Zyx)      re(Zyy)      im(Zyy)      "
    "|Zxx|        arg(Zxx)       |Zxy|      arg(Zxy)       RhoXY        |Zyx|      arg(Zyx)       RhoYX      "
    "|Zyy|        arg(Zyy)     re(Wzx)      im(Wzx)      re(Wzy)      im(Wzy)      "
    "re(Mxx)      im(Mxx)      re(Mxy)      im(Mxy)      re(Myx)      im(Myx)      re(Myy)      im(Myy)      "
    "re(Txx)      im(Txx)      re(Txy)      im(Txy)      re(Tyx)      im(Tyx)      re(Tyy)      im(Tyy)      "
    "re(Zeff)     im(Zeff)     |Zef|          Ref          Fef          N            SkewS        SkewB        "
    "||W||        SkewMV       ||M||        SkewM        ||T||        SkewT        "
    "Acbb         Bcbb         A1cbb"
)


def _component(freq: FrequencyData | None, component: Component) -> complex:
    if freq is None:
        return 0j
    value = freq.get_component(component)
    return value.complex_value if value is not None else 0j


def _phase(value: complex, off_diagonal: bool = False) -> float:
    phase = math.degrees(cmath.phase(value))
    return phase - 180.0 if off_diagonal and phase > 0.0 else phase


def _ratio(numerator: float, denominator: float) -> float:
    if denominator != 0.0:
        return numerator / denominator
    if numerator == 0.0:
        return 0.0
    return math.copysign(math.inf, numerator)


def _phase_tensor(zxx: complex, zxy: complex, zyx: complex, zyy: complex) -> tuple[float, float, float]:
    # Preserve the original MTDA compute_PT.m formulas, including its denominator.
    denominator = zxx.real * zyy.real - zxy.real * zyx.imag
    fxx = _ratio(zyy.real * zxx.imag - zxy.real * zyx.imag, denominator)
    fxy = _ratio(zyy.real * zxy.imag - zxy.real * zyy.imag, denominator)
    fyx = _ratio(zxx.real * zyx.imag - zyx.real * zxx.imag, denominator)
    fyy = _ratio(zxx.real * zyy.imag - zyx.real * zxy.imag, denominator)
    acbb = math.degrees(math.atan(_ratio(fxy + fyx, fxx - fyy)) / 2.0)
    bcbb = math.degrees(math.atan(_ratio(fxy - fyx, fxx + fyy)) / 2.0)
    return acbb, bcbb, acbb - bcbb


def _mt_values(freq: FrequencyData | None, period: float, conjugate: bool) -> list[float]:
    values = [_component(freq, component) * MODEM_TO_OHM for component in (
        Component.ZXX,
        Component.ZXY,
        Component.ZYX,
        Component.ZYY,
    )]
    if conjugate:
        values = [value.conjugate() for value in values]
    zxx, zxy, zyx, zyy = values

    omega = 2.0 * math.pi / period
    det_z = zxx * zyy - zxy * zyx
    zeff = cmath.sqrt(det_z)
    z1 = zxy - zyx
    z2 = zxx + zyy
    rho_xy = abs(zxy) ** 2 / (omega * MU0)
    rho_yx = abs(zyx) ** 2 / (omega * MU0)
    rho_eff = abs(zeff) ** 2 / (omega * MU0)
    n_value = abs(cmath.sqrt(1.0 - 4.0 * det_z / (z1 * z1))) if z1 else 0.0
    skew_s = abs(z2 / z1) if z1 else 0.0
    c_value = (zxy * zyy.conjugate() + zxx * zyx.conjugate()).imag
    skew_b = math.sqrt(abs(c_value)) / (2.0 * abs(z1)) if z1 else 0.0
    acbb, bcbb, a1cbb = _phase_tensor(zxx, zxy, zyx, zyy)

    zeros = [0.0]
    return (
        zeros * 16
        + [part for value in values for part in (value.real, value.imag)]
        + [
            abs(zxx),
            _phase(zxx),
            abs(zxy),
            _phase(zxy, off_diagonal=True),
            rho_xy,
            abs(zyx),
            _phase(zyx, off_diagonal=True),
            rho_yx,
            abs(zyy),
            _phase(zyy),
        ]
        + zeros * 20
        + [zeff.real, zeff.imag, abs(zeff), rho_eff, _phase(zeff), n_value, skew_s, skew_b]
        + zeros * 6
        + [acbb, bcbb, a1cbb]
    )


def _format_line(prefix: list[float], values: list[float]) -> str:
    return " ".join(f"{value:12.6g}" for value in prefix + values) + "\n"


def _selected_stations(stations: list[StationData]) -> dict[tuple[int, int], StationData]:
    selected: dict[tuple[int, int], StationData] = {}
    for station in stations:
        match = STATION_NAME.fullmatch(station.name.strip())
        if match:
            key = int(match.group(1)), int(match.group(2))
            if key[0] in GRID_INDICES and key[1] in GRID_INDICES:
                selected[key] = station

    expected = {(x_index, y_index) for x_index in GRID_INDICES for y_index in GRID_INDICES}
    missing = sorted(expected - selected.keys())
    if missing:
        raise ValueError(f"Missing required stations: {missing[:8]}")
    return selected


def _frequency_map(station: StationData) -> dict[float, FrequencyData]:
    target = np.asarray(TARGET_PERIODS, dtype=float)
    result = {period: FrequencyData(period=period) for period in TARGET_PERIODS}
    for component in (Component.ZXX, Component.ZXY, Component.ZYX, Component.ZYY):
        source = [value for freq in station.frequencies if (value := freq.get_component(component)) is not None]
        source_periods = np.asarray([value.period for value in source], dtype=float)
        source_values = np.asarray([value.complex_value for value in source], dtype=complex)
        interpolated = _interpolate_series_log_period(
            source_periods=source_periods,
            source_values=source_values,
            target_periods=target,
            extrapolate=False,
        )
        if source_periods.size >= 2:
            order = np.argsort(source_periods)
            source_periods = source_periods[order]
            source_values = source_values[order]
            upper = target > source_periods[-1]
            log_step = math.log10(source_periods[-1]) - math.log10(source_periods[-2])
            slope = (source_values[-1] - source_values[-2]) / log_step
            interpolated[upper] = source_values[-1] + slope * (
                np.log10(target[upper]) - math.log10(source_periods[-1])
            )
        for period, value in zip(TARGET_PERIODS, interpolated):
            if np.isfinite(value.real) and np.isfinite(value.imag):
                setattr(
                    result[period],
                    component.value.lower(),
                    ComponentData(period, component, float(value.real), float(value.imag), 0.0),
                )
    return result


def convert(input_path: Path, output_dir: Path, replace: bool = False) -> tuple[int, int]:
    dataset = read_modem_file(str(input_path), units="km")
    stations = _selected_stations(dataset.stations)
    ordered_keys = [(x_index, y_index) for y_index in GRID_INDICES for x_index in GRID_INDICES]
    periods = list(TARGET_PERIODS)

    output_dir.mkdir(parents=True, exist_ok=True)
    existing = list(output_dir.iterdir())
    if existing and not replace:
        raise FileExistsError(f"Output directory is not empty: {output_dir}")
    unexpected = [path for path in existing if not path.is_file() or not OUTPUT_NAME.fullmatch(path.name)]
    if unexpected:
        raise FileExistsError(f"Output directory contains unexpected files: {unexpected[:3]}")
    for path in existing:
        path.unlink()

    conjugate = dataset.metadata.get("wave_sign_impedance", "+") == "+"
    frequency_maps = {key: _frequency_map(station) for key, station in stations.items()}

    for key in ordered_keys:
        with (output_dir / f"x{key[0]:02d}y{key[1]:02d}.txt").open("w", encoding="ascii") as file:
            file.write(f"T            ST           {HEADER_BODY}\n")
            for period in periods:
                file.write(_format_line([period, math.sqrt(period)], _mt_values(frequency_maps[key].get(period), period, conjugate)))

    for profile_number, y_index in enumerate(GRID_INDICES, start=1):
        with (output_dir / f"pr{profile_number:02d}.txt").open("w", encoding="ascii") as file:
            file.write(f"distance     T            ST           {HEADER_BODY}\n")
            first_x = stations[(GRID_INDICES[0], y_index)].x
            first_y = stations[(GRID_INDICES[0], y_index)].y
            for x_index in GRID_INDICES:
                key = x_index, y_index
                station = stations[key]
                distance = math.hypot(station.x - first_x, station.y - first_y)
                for period in periods:
                    file.write(_format_line([distance, period, math.sqrt(period)], _mt_values(frequency_maps[key].get(period), period, conjugate)))

    for period_number, period in enumerate(periods, start=1):
        with (output_dir / f"T{period_number:02d}.txt").open("w", encoding="ascii") as file:
            file.write(f"x            y            T            ST           {HEADER_BODY}\n")
            for key in ordered_keys:
                station = stations[key]
                file.write(_format_line([station.x, station.y, period, math.sqrt(period)], _mt_values(frequency_maps[key].get(period), period, conjugate)))

    return len(stations), len(periods)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="ModEM .dat response file")
    parser.add_argument("output", type=Path, help="New empty output directory")
    parser.add_argument("--replace", action="store_true", help="Replace only existing generated TXT files")
    args = parser.parse_args()
    station_count, period_count = convert(args.input, args.output, replace=args.replace)
    print(f"Wrote {station_count} stations and {period_count} periods to {args.output}")


if __name__ == "__main__":
    main()
