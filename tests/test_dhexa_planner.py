import numpy as np
import pytest

from mtvis.dhexa_planner import (
    attainable_horizontal_edge_km,
    cuboid_plan_view_polygon,
    evaluate_dhexa_plan,
    plan_dhexa_mesh,
    plan_obs_site_template,
)


def _reference_model(core_nx=20, core_ny=12, depth_layers=45):
    padding = np.array([6400.0, 3200.0, 1600.0, 800.0])
    return {
        "dx": np.r_[padding, np.full(core_nx, 400.0), padding[::-1]],
        "dy": np.r_[padding, np.full(core_ny, 400.0), padding[::-1]],
        "dz": 50.0 * 1.2 ** np.arange(depth_layers),
        "origin": (-16000.0, -12000.0, 0.0),
        "rotation": 0.0,
        "core_cell_size_x_m": 400.0,
        "core_cell_size_y_m": 400.0,
    }


@pytest.mark.parametrize(
    ("core_nx", "core_ny"),
    [(12, 12), (24, 12), (60, 2), (1, 1)],
)
def test_plan_dhexa_preserves_domain_and_builds_nested_levels(core_nx, core_ny):
    reference = _reference_model(core_nx=core_nx, core_ny=core_ny)

    plan = plan_dhexa_mesh(reference)
    initial = plan["initial_model"]
    cuboids = plan["cuboids"]["items"]

    assert sum(initial["dx"]) == pytest.approx(sum(reference["dx"]))
    assert sum(initial["dy"]) == pytest.approx(sum(reference["dy"]))
    assert sum(initial["dz"]) == pytest.approx(sum(reference["dz"]))
    assert initial["origin"] == list(reference["origin"])
    assert cuboids[0]["lh_km"] <= 0.4
    assert all(
        outer[key] >= inner[key]
        for inner, outer in zip(cuboids, cuboids[1:])
        for key in ("a_km", "b_km", "c_km", "lh_km")
    )
    geometries = [(item["a_km"], item["b_km"]) for item in cuboids]
    assert len(geometries) == len(set(geometries))


def test_plan_dhexa_uses_reference_vertical_spacing_for_c():
    reference = _reference_model()

    plan = plan_dhexa_mesh(reference)
    depth_edges = np.r_[0.0, np.cumsum(reference["dz"])]

    for cuboid in plan["cuboids"]["items"]:
        limit_m = cuboid["lh_km"] * 1000.0
        indices = np.flatnonzero(reference["dz"] <= limit_m * (1.0 + 1.0e-12))
        expected_depth_m = depth_edges[int(indices[-1] + 1)] if indices.size else depth_edges[1]
        assert cuboid["c_km"] == pytest.approx(2.0 * expected_depth_m / 1000.0)


def test_plan_dhexa_is_deterministic_and_economical_for_deep_profile():
    reference = _reference_model(core_nx=50, core_ny=4)

    first = plan_dhexa_mesh(reference)
    second = plan_dhexa_mesh(reference)

    assert first == second
    assert first["metrics"]["estimated_final_cells"] < first["metrics"][
        "reference_regular_cells"
    ]
    assert first["cuboids"]["items"][0]["a_km"] != first["cuboids"]["items"][0][
        "b_km"
    ]


def test_plan_dhexa_rejects_invalid_reference_axis():
    reference = _reference_model()
    reference["dx"][0] = 0.0

    with pytest.raises(ValueError, match="dx values"):
        plan_dhexa_mesh(reference)


def test_manual_plan_reports_attainable_edge_and_keeps_custom_values():
    automatic = plan_dhexa_mesh(_reference_model())
    cuboids = automatic["cuboids"]
    custom = {
        **cuboids,
        "items": [
            {
                "a_km": item["a_km"],
                "b_km": item["b_km"],
                "c_km": item["c_km"],
                "lh_km": item["lh_km"] * 1.1,
            }
            for item in cuboids["items"]
        ],
    }

    manual = evaluate_dhexa_plan(automatic, custom)

    assert manual["mode"] == "manual"
    assert manual["cuboids"]["items"][0]["lh_km"] == pytest.approx(
        custom["items"][0]["lh_km"]
    )
    assert manual["cuboids"]["items"][0]["expected_edge_km"] <= custom["items"][0]["lh_km"]
    assert manual["metrics"]["estimated_final_cells"] > 0


def test_attainable_edge_and_rotated_plan_polygon_are_dyadic_and_correct():
    assert attainable_horizontal_edge_km(4.0, 1.2) == pytest.approx(1.0)
    cuboids = {
        "center_x_km": 2.0,
        "center_y_km": 3.0,
        "rotation_deg": 90.0,
    }
    east, north = cuboid_plan_view_polygon(
        cuboids, {"a_km": 2.0, "b_km": 4.0}
    )
    assert np.ptp(east) == pytest.approx(2.0)
    assert np.ptp(north) == pytest.approx(4.0)


def test_obs_site_automatic_template_is_local_nested_and_one_level_finer():
    plan = plan_dhexa_mesh(_reference_model())

    template = plan_obs_site_template(plan, station_spacing_km=3.0)
    inner, outer = template["items"]

    assert inner["lh_km"] == pytest.approx(plan["metrics"]["achieved_min_edge_km"] / 2.0)
    assert outer["length_km"] >= inner["length_km"]
    assert outer["lh_km"] >= inner["lh_km"]
    assert inner["oblateness"] == 0.0


def test_manual_plan_rejects_non_nested_levels():
    automatic = plan_dhexa_mesh(_reference_model())
    cuboids = automatic["cuboids"]
    invalid = {
        **cuboids,
        "items": [
            {"a_km": 2.0, "b_km": 2.0, "c_km": 2.0, "lh_km": 0.5},
            {"a_km": 1.0, "b_km": 3.0, "c_km": 3.0, "lh_km": 1.0},
        ],
    }

    with pytest.raises(ValueError, match="non-decreasing"):
        evaluate_dhexa_plan(automatic, invalid)
