import numpy as np
import pytest

from mtvis.dhexa_planner import (
    _estimate_cells,
    _shift_automatic_cuboids_down,
    automatic_lh_interval_km,
    attainable_horizontal_edge_km,
    cuboid_plan_view_polygon,
    evaluate_dhexa_plan,
    plan_dhexa_mesh,
    plan_obs_site_template,
)
from mtvis.femtic_export import (
    build_femtic_obs_site,
    build_femtic_rectangular_meshgen,
)
from mtvis.mt_data_structures import StationData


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
    assert cuboids[0]["expected_edge_km"] <= 0.4
    assert cuboids[0]["lh_km"] > cuboids[0]["expected_edge_km"]
    assert all(
        outer[key] >= inner[key]
        for inner, outer in zip(cuboids, cuboids[1:])
        for key in ("a_km", "b_km", "c_km", "lh_km")
    )
    geometries = [(item["a_km"], item["b_km"]) for item in cuboids]
    assert len(geometries) == len(set(geometries))


def test_dhexa_plan_preserves_relief_origin_for_femtic_axis_and_z_conversion():
    reference = _reference_model()
    reference.update(
        {
            "topography_center_east": 500_000.0,
            "topography_center_north": 6_000_000.0,
        }
    )
    plan = plan_dhexa_mesh(reference)
    topography = {
        "x_values": [499_000.0, 501_000.0],
        "y_values": [5_998_000.0, 6_002_000.0],
        "z_grid": [[100.0, 200.0], [300.0, 400.0]],
    }

    result = build_femtic_rectangular_meshgen(
        model=plan["initial_model"],
        initial_resistivity=100.0,
        topography=topography,
    )

    assert plan["initial_model"]["topography_center_east"] == 500_000.0
    assert plan["initial_model"]["topography_center_north"] == 6_000_000.0
    assert result["topography_text"].splitlines() == [
        "-2\t-1\t-0.1",
        "-2\t1\t-0.2",
        "2\t-1\t-0.3",
        "2\t1\t-0.4",
    ]


def test_plan_dhexa_uses_reference_vertical_spacing_for_c():
    reference = _reference_model()

    plan = plan_dhexa_mesh(reference)
    depth_edges = np.r_[0.0, np.cumsum(reference["dz"])]
    center_z_km = plan["cuboids"]["center_z_km"]
    expected_bottoms_km = []

    for cuboid in plan["cuboids"]["items"]:
        limit_m = cuboid["expected_edge_km"] * 1000.0
        indices = np.flatnonzero(reference["dz"] <= limit_m * (1.0 + 1.0e-12))
        expected_depth_m = depth_edges[int(indices[-1] + 1)] if indices.size else depth_edges[1]
        expected_bottom_km = expected_depth_m / 1000.0
        expected_bottoms_km.append(expected_bottom_km)
        assert center_z_km + cuboid["c_km"] / 2.0 == pytest.approx(
            expected_bottom_km
        )
        assert center_z_km - cuboid["c_km"] / 2.0 <= 0.0
        assert cuboid["c_km"] > 0.0

    assert center_z_km == pytest.approx(min(expected_bottoms_km) / 2.0)


def test_automatic_vertical_shift_changes_only_center_and_c():
    cuboids = [
        {"a_km": 1.0, "b_km": 2.0, "c_km": 8.0, "lh_km": 0.5, "subdivision_level": 3},
        {"a_km": 3.0, "b_km": 4.0, "c_km": 20.0, "lh_km": 1.0, "subdivision_level": 2},
    ]
    horizontal = [
        {name: item[name] for name in ("a_km", "b_km", "lh_km", "subdivision_level")}
        for item in cuboids
    ]

    center_z_km = _shift_automatic_cuboids_down(cuboids)

    assert center_z_km == pytest.approx(2.0)
    assert [item["c_km"] for item in cuboids] == pytest.approx([4.0, 16.0])
    assert [
        {name: item[name] for name in ("a_km", "b_km", "lh_km", "subdivision_level")}
        for item in cuboids
    ] == horizontal


def test_plan_dhexa_is_deterministic_and_economical_for_deep_profile():
    reference = _reference_model(core_nx=50, core_ny=4)

    first = plan_dhexa_mesh(reference)
    second = plan_dhexa_mesh(reference)

    assert first == second
    assert first["metrics"]["estimated_global_total_cells"] > 0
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
        "center_z_km": 12.345,
        "items": [
            {
                "a_km": item["a_km"],
                "b_km": item["b_km"],
                "c_km": item["c_km"] + 0.125,
                "lh_km": item["lh_km"] * 1.1,
            }
            for item in cuboids["items"]
        ],
    }

    manual = evaluate_dhexa_plan(automatic, custom)

    assert manual["mode"] == "manual"
    assert manual["cuboids"]["center_z_km"] == pytest.approx(12.345)
    assert [item["c_km"] for item in manual["cuboids"]["items"]] == pytest.approx(
        [item["c_km"] for item in custom["items"]]
    )
    assert manual["cuboids"]["items"][0]["lh_km"] == pytest.approx(
        custom["items"][0]["lh_km"]
    )
    assert manual["cuboids"]["items"][0]["expected_edge_km"] <= custom["items"][0]["lh_km"]
    assert manual["metrics"]["estimated_global_total_cells"] > 0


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


@pytest.mark.parametrize(("level", "expected_edge"), [(1, 4.0), (2, 2.0), (3, 1.0)])
def test_automatic_lh_is_serialized_strictly_inside_dyadic_interval(
    level, expected_edge
):
    initial = {"dx": [8000.0], "dy": [8000.0], "dz": [1000.0]}

    lower, lh, upper = automatic_lh_interval_km(initial, level)
    serialized_lh = float(f"{lh:.12f}")

    assert lower == pytest.approx(expected_edge)
    assert lower < serialized_lh < upper
    assert attainable_horizontal_edge_km(8.0, serialized_lh) == pytest.approx(
        expected_edge
    )


def test_automatic_lh_uses_production_like_serialized_xy_widths():
    initial = {
        "dx": [29163.636363636] * 11,
        "dy": [29470.0] * 15,
        "dz": [1000.0],
        "origin": [-160400.0, -221025.0, 0.0],
    }

    lower, lh, upper = automatic_lh_interval_km(initial, 5)

    assert lower == pytest.approx(0.9209375)
    assert lh == pytest.approx(1.38140625)
    assert upper == pytest.approx(1.841875)


def test_automatic_global_and_obs_lh_remain_interior_after_export():
    plan = plan_dhexa_mesh(_reference_model())
    meshgen = build_femtic_rectangular_meshgen(
        model=plan["initial_model"],
        initial_resistivity=100.0,
        cuboids=plan["cuboids"],
    )
    lines = meshgen["text"].splitlines()
    start = lines.index("CUBOIDS") + 4
    serialized_global_lh = [
        float(lines[start + index].split()[3])
        for index in range(len(plan["cuboids"]["items"]))
    ]
    for item, serialized_lh in zip(
        plan["cuboids"]["items"], serialized_global_lh
    ):
        assert item["lh_lower_boundary_km"] < serialized_lh
        assert serialized_lh < item["lh_upper_boundary_km"]

    template = plan_obs_site_template(plan, station_spacing_km=3.0)
    obs_site = build_femtic_obs_site(
        stations=[StationData(name="A", lat=0.0, lon=0.0, x=0.0, y=0.0, z=0.0)],
        template=template,
    )
    serialized_obs_lh = [
        float(line.split()[1]) for line in obs_site["text"].splitlines()[3:5]
    ]
    for item, serialized_lh in zip(template["items"], serialized_obs_lh):
        assert item["lh_lower_boundary_km"] < serialized_lh
        assert serialized_lh < item["lh_upper_boundary_km"]


def test_rough_estimator_uses_the_safe_lh_desired_dyadic_level():
    automatic = plan_dhexa_mesh(_reference_model())
    cuboids = automatic["cuboids"]
    manual_input = {
        **cuboids,
        "items": [
            {
                name: item[name]
                for name in ("a_km", "b_km", "c_km", "lh_km")
            }
            for item in cuboids["items"]
        ],
    }

    manual = evaluate_dhexa_plan(automatic, manual_input)

    assert automatic["metrics"]["estimated_global_total_cells"] == _estimate_cells(
        automatic["initial_model"], automatic["cuboids"]
    )
    assert manual["metrics"]["estimated_global_total_cells"] == automatic["metrics"][
        "estimated_global_total_cells"
    ]
    assert manual["cuboids"]["items"][0]["expected_edge_km"] == pytest.approx(
        automatic["cuboids"]["items"][0]["expected_edge_km"]
    )
    relief_metadata = {**automatic["initial_model"], "topography_enabled": True}
    assert _estimate_cells(relief_metadata, automatic["cuboids"]) == automatic[
        "metrics"
    ]["estimated_global_total_cells"]


def test_obs_site_automatic_template_is_local_nested_and_one_level_finer():
    plan = plan_dhexa_mesh(_reference_model())

    template = plan_obs_site_template(plan, station_spacing_km=3.0)
    inner, outer = template["items"]

    assert inner["expected_edge_km"] == pytest.approx(
        plan["metrics"]["achieved_min_edge_km"] / 2.0
    )
    assert inner["expected_edge_km"] < inner["lh_km"]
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

    with pytest.raises(ValueError, match="must not decrease"):
        evaluate_dhexa_plan(automatic, invalid)
