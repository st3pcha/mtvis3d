import math

import pytest

from mtvis.mt_data_structures import Component, ComponentData, FrequencyData, StationData
from tools.modem_to_mackie import (
    HEADER_BODY,
    MODEM_TO_OHM,
    TARGET_PERIODS,
    _format_line,
    _frequency_map,
    _mt_values,
)


def test_mackie_row_shape_phase_and_missing_values() -> None:
    period = 1.0
    freq = FrequencyData(
        period=period,
        zxx=ComponentData(period, Component.ZXX, 1.0, 2.0, 0.0),
        zxy=ComponentData(period, Component.ZXY, 3.0, 4.0, 0.0),
        zyx=ComponentData(period, Component.ZYX, -3.0, -4.0, 0.0),
        zyy=ComponentData(period, Component.ZYY, 2.0, 1.0, 0.0),
    )

    values = _mt_values(freq, period, conjugate=True)

    assert len(values) == 71
    assert values[:16] == [0.0] * 16
    assert values[16] == pytest.approx(MODEM_TO_OHM)
    assert values[17] == pytest.approx(-2.0 * MODEM_TO_OHM)
    assert values[27] == pytest.approx(-math.degrees(math.atan2(4.0, 3.0)))
    assert values[34:54] == [0.0] * 20
    assert values[62:68] == [0.0] * 6
    assert len((f"T            ST           {HEADER_BODY}").split()) == 73
    assert len(_format_line([period, math.sqrt(period)], values).split()) == 73

    last_period = 3_981.07
    last_zxy = ComponentData(last_period, Component.ZXY, 5.0, 6.0, 0.0)
    station = StationData(
        "nx=15_ny=15",
        0.0,
        0.0,
        0.0,
        0.0,
        0.0,
        frequencies=[freq, FrequencyData(period=last_period, zxy=last_zxy)],
    )
    interpolated = _frequency_map(station)
    assert tuple(interpolated) == TARGET_PERIODS
    weight = (math.log10(5_000.0) - math.log10(last_period)) / math.log10(last_period)
    expected = last_zxy.complex_value + weight * (last_zxy.complex_value - freq.zxy.complex_value)
    assert interpolated[5_000.0].zxy.complex_value == pytest.approx(expected)
