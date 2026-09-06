"""Period clustering for pseudo-sections (obs/model precision-twin fusion)."""
import pytest

pytest.importorskip("plotly")  # sections_plotting imports plotly

from mtvis.mt_data_structures import (
    Component,
    ComponentData,
    FrequencyData,
    StationData,
)
from mtvis.sections_plotting import (
    _selected_periods_for_pseudo_sections,
    _period_index,
)


def _station(name, periods):
    freqs = []
    for p in periods:
        fd = FrequencyData(period=p)
        fd.zxy = ComponentData(p, Component.ZXY, 1.0, 1.0, 0.1)
        freqs.append(fd)
    return StationData(name=name, lat=0.0, lon=0.0, x=0.0, y=0.0, z=0.0, frequencies=freqs)


def test_obs_model_precision_twins_collapse_to_one_row():
    # Same three physical periods, but obs has full precision and model is
    # rounded to ~7 figures (as observe.dat vs FEMTIC result CSV).
    obs_p = [1.0 / 0.158489405776, 1.0 / 0.251188643151, 1.0 / 0.398107170553]
    mod_p = [1.0 / 0.1584894, 1.0 / 0.2511886, 1.0 / 0.3981072]
    obs = [_station("FEM1", obs_p)]
    mod = [_station("FEM1", mod_p)]

    grid = _selected_periods_for_pseudo_sections(mod, obs)
    # Must be 3 rows, not 6.
    assert grid.size == 3

    # Both obs and model periods map onto the same 3 rows.
    obs_rows = {_period_index(grid, p) for p in obs_p}
    mod_rows = {_period_index(grid, p) for p in mod_p}
    assert obs_rows == mod_rows == {0, 1, 2}


def test_distinct_periods_are_not_merged():
    # Half-decade spacing (~0.15 in log10) must stay separate.
    periods = [1.0, 10 ** 0.15, 10 ** 0.3]
    grid = _selected_periods_for_pseudo_sections([_station("A", periods)], None)
    assert grid.size == 3
    assert _period_index(grid, 123.0) is None  # far away -> no match
