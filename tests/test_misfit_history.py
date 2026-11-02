from pathlib import Path

import numpy as np
import pytest

from mtvis.misfit_history import (
    build_history,
    compare_with_log,
    history_from_files,
    history_statistics,
    iteration_from_filename,
    legacy_norms,
    statistics_table_rows,
)
from mtvis.mt_data_structures import Component, ComponentData, FrequencyData, MTDataset, StationData
from mtvis.sections_plotting import create_misfit_history_figure

EXAMPLE_1 = Path(r"E:\Varentsov\Codes\_INTERFACE\58-3Dinv-error-plot\Example 1_MFT ver13 step100 ZW-v3 lmd10 cov0.4-0.4-0.2")


def _dataset(values: dict[tuple[str, float, str], tuple[complex, float]]) -> MTDataset:
    stations = {}
    for (name, period, component), (value, error) in values.items():
        station = stations.setdefault(name, StationData(name=name, lat=0.0, lon=0.0, x=0.0, y=0.0, z=0.0))
        frequency = next((item for item in station.frequencies if item.period == period), None)
        if frequency is None:
            frequency = FrequencyData(period=period)
            station.frequencies.append(frequency)
        setattr(
            frequency,
            component.lower(),
            ComponentData(period=period, component=Component(component), real=value.real, imag=value.imag, error=error),
        )
    return MTDataset(stations=list(stations.values()))


def _series(statistics: dict, name: str) -> dict:
    return next(item for panel in statistics["panels"] for item in panel["series"] if item["name"] == name)


def test_legacy_norms_ranks_median_and_single_value():
    values = np.arange(1.0, 11.0)  # descending 10..1
    norms = legacy_norms(values)
    assert norms["MED"][0] == 5.5
    assert norms["Q67"][0] == 8.0  # rank int(3.3 + 0.5) = 3
    assert norms["Q75"][0] == 8.0  # rank int(2.5 + 0.5) = 3
    assert norms["Q33"][0] == 4.0  # rank int(6.7 + 0.5) = 7
    assert norms["Q25"][0] == 3.0  # rank int(7.5 + 0.5) = 8
    assert norms["Q90"][0] == 10.0  # rank int(1.0 + 0.5) = 1
    assert norms["Q10"][0] == 2.0  # rank int(9.0 + 0.5) = 9
    assert np.isclose(norms["L2"][0], np.sqrt(np.mean(values**2)))
    single = legacy_norms([2.5])
    assert all(single[name][0] == 2.5 for name in ("Q25", "Q33", "MED", "Q67", "Q75", "L2"))


def test_rms_uses_two_scalars_per_complex_value_and_observed_error():
    observed = _dataset({("S1", 1.0, "ZXY"): (3 + 4j, 1.0)})
    response = _dataset({("S1", 1.0, "ZXY"): (0j, 1e13)})
    statistics = history_statistics(build_history(observed, {0: response}))
    assert np.isclose(statistics["full_rms"][0], np.sqrt((9 + 16) / 2))
    assert _series(statistics, "ZXY_Re")["MSF"]["L2"][0] == 3.0
    assert _series(statistics, "ZXY_Im")["ERR"]["MED"][0] == 1.0


def test_groupings_separate_and_pooled_series():
    keys = {("S1", 1.0, name): (2 + 2j, 1.0) for name in ("ZXX", "ZXY", "ZYX", "ZYY", "TX", "TY")}
    keys[("S1", 100.0, "ZXY")] = (4 + 4j, 1.0)
    observed = _dataset(keys)
    history = build_history(observed, {0: _dataset({key: (0j, 1.0) for key in keys})})

    main = history_statistics(history, grouping="main_additional")
    assert [panel["title"] for panel in main["panels"]] == ["Z главные", "Z дополнительные", "W"]
    assert [item["name"] for item in main["panels"][0]["series"]] == ["ZXY_Re", "ZXY_Im", "ZYX_Re", "ZYX_Im"]

    pooled = history_statistics(history, grouping="main_additional", combine=True)
    main_pooled = pooled["panels"][0]["series"]
    assert len(main_pooled) == 1 and main_pooled[0]["N"] == 6
    r = np.array([2, 4, 2, 2, 4, 2], dtype=float)  # ZXY Re (2 periods), ZYX Re, ZXY Im (2), ZYX Im
    assert np.isclose(main_pooled[0]["RMS"]["L2"][0], np.sqrt(np.mean(r**2)))

    norms_figure = create_misfit_history_figure(pooled, selected_statistics=["Q25", "MED", "Q75"], view="bands")
    assert len(norms_figure.layout.annotations) == 4  # Z main, Z additional, W, OVERALL

    decades = history_statistics(history, grouping="decade", combine=True)
    assert [panel["N"] for panel in decades["panels"]] == [12, 2]
    assert decades["panels"][1]["title"].startswith("T = 10<sup>2</sup>")

    split = history_statistics(history, grouping="part", split_units=True)
    assert [panel["unit"] for panel in split["panels"]] == ["[mV/km]/[nT]", "[mV/km]/[nT]", "безразм.", "безразм."]


def test_overall_pools_individual_residuals_of_unequal_components():
    observed = _dataset(
        {
            ("S1", 1.0, "ZXY"): (1 + 1j, 1.0),
            ("S2", 1.0, "ZXY"): (2 + 2j, 1.0),
            ("S1", 1.0, "TX"): (0.5 + 0.5j, 0.5),
        }
    )
    response = _dataset({key: (0j, 1.0) for key in (("S1", 1.0, "ZXY"), ("S2", 1.0, "ZXY"), ("S1", 1.0, "TX"))})
    statistics = history_statistics(build_history(observed, {0: response}))
    r = np.array([1, 2, 1, 2, 1, 1], dtype=float)
    assert statistics["overall"]["N"] == 6
    assert np.isclose(statistics["overall"]["RMS"]["L2"][0], np.sqrt(np.mean(r**2)))
    tipper_only = history_statistics(build_history(observed, {0: response}), components=["TX"])
    assert tipper_only["overall"]["N"] == 2
    assert not tipper_only["selection_is_full"]


def test_build_history_keeps_only_keys_matched_on_every_iteration():
    observed = _dataset({("S1", 1.0, "ZXY"): (1j, 1.0), ("S1", 10.0, "ZXY"): (1j, 1.0)})
    complete = _dataset({("S1", 1.000001, "ZXY"): (0j, 1.0), ("S1", 10.0, "ZXY"): (0j, 1.0)})
    partial = _dataset({("S1", 1.0, "ZXY"): (0j, 1.0)})
    history = build_history(observed, {0: complete, 1: partial})
    assert history.keys == [("S1", 1.0, "ZXY")]
    assert history.notes and "1" in history.notes[0]


def test_iteration_numbers_from_filenames():
    assert iteration_from_filename("MFT_v13_NLCG_084.dat", "modem") == 84
    assert iteration_from_filename("modem_data_ZW_ver3.dat", "modem") is None
    assert iteration_from_filename("result_12_iter7.csv", "femtic") == 7


def test_compare_with_log_and_table_rows():
    observed = _dataset({("S1", 1.0, "ZXY"): (3 + 4j, 1.0)})
    statistics = history_statistics(build_history(observed, {1: _dataset({("S1", 1.0, "ZXY"): (0j, 1.0)})}))
    comparison = compare_with_log(statistics, [{"iteration": 1, "rms": 3.535534}])
    assert comparison["count"] == 1 and comparison["max_difference"] < 1e-6
    rows = statistics_table_rows(statistics)
    assert {row["series"] for row in rows} == {"ZXY_Re", "ZXY_Im", "OVERALL"}
    figure = create_misfit_history_figure(statistics, selected_statistics=["MED", "L2"], log_comparison=comparison)
    assert len(figure.data) == 3 * 2 + 1
    assert figure.layout.yaxis.range == figure.layout.yaxis3.range  # shared Y by default
    bands = create_misfit_history_figure(statistics, selected_statistics=["Q25", "Q75", "L2"], view="bands")
    assert sum(trace.meta == "band" for trace in bands.data) == 2 * 3
    groups = create_misfit_history_figure(
        history_statistics(build_history(observed, {1: _dataset({("S1", 1.0, "ZXY"): (0j, 1.0)})}), grouping="component"),
        mode="groups",
        norm="Q67",
        show_overall=False,
    )
    assert [trace.name for trace in groups.data] == ["Re", "Im"]
    msf_parts = create_misfit_history_figure(
        history_statistics(
            build_history(observed, {1: _dataset({("S1", 1.0, "ZXY"): (0j, 1.0)})}), split_units=True
        ),
        mode="groups",
        quantity="MSF",
    )
    error_axes = [trace.yaxis for trace in msf_parts.data if trace.name == "ERR"]
    assert error_axes == ["y", "y2"]  # the Im panel gets its ERR too
    assert msf_parts.layout.yaxis.type == "log"
    w_only = history_statistics(
        build_history(
            _dataset({("S1", 1.0, "TX"): (0.1 + 0.1j, 0.05)}), {1: _dataset({("S1", 1.0, "TX"): (0j, 1.0)})}
        ),
        split_units=True,
    )
    assert create_misfit_history_figure(w_only, quantity="MSF").layout.yaxis.type == "linear"
    assert create_misfit_history_figure(w_only).layout.yaxis.type == "log"


@pytest.mark.skipif(not EXAMPLE_1.is_dir(), reason="Example 1 reference data not available")
def test_example_1_matches_modem_log_and_prototype():
    from mtvis.io_parsers import read_modem_content
    from mtvis.mt_data_analysis import parse_modular_nlcg_log

    observed = read_modem_content((EXAMPLE_1 / "modem_data_ZW_ver3.dat").read_text(encoding="utf-8"))
    files = [(path.name, path.read_text(encoding="utf-8")) for path in sorted(EXAMPLE_1.glob("MFT_v13_NLCG_*.dat"))]
    history = history_from_files(files, observed)
    statistics = history_statistics(history)
    assert statistics["full_N"] == 2200 and history.iterations == list(range(85))
    # Reference values recalculated by the 58-3Dinv-error-plot prototype.
    assert np.isclose(statistics["full_rms"][0], 7.092286786986791, rtol=1e-12)
    assert np.isclose(statistics["full_rms"][84], 1.270917064932762, rtol=1e-12)
    assert np.isclose(statistics["overall"]["RMS"]["Q67"][0], 5.315475731931, rtol=1e-11)
    assert np.isclose(statistics["overall"]["RMS"]["Q67"][84], 0.973736876734, rtol=1e-11)
    log_rows = parse_modular_nlcg_log((EXAMPLE_1 / "MFT_v13_NLCG.log").read_text(encoding="utf-8"))
    assert compare_with_log(statistics, log_rows)["max_difference"] < 1e-6
