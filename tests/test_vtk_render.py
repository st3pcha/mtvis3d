import numpy as np
import pyvista as pv
import pytest
import vtk

import mtvis.vtk_render as vtk_render
from mtvis.color_scales import make_matplotlib_cmap
from mtvis.vtk_render import (
    _apply_cell_blanking,
    _axis_extent,
    _build_top_connected_air_mask_from_model,
    _build_station_marker_source,
    _coerce_station_marker_size_percent,
    _filter_air_cells_for_visualization,
    _coerce_resistivity_intervals,
    _filter_resistivity_ceiling_for_visualization,
    _filter_resistivity_intervals_for_visualization,
    _hidden_color_spans,
    _format_resistivity_tick,
    _nice_resistivity_colorbar_ticks,
    _normalize_station_marker_shape,
    _parse_hex_color_to_rgb,
    _project_station_coords_to_model_surface,
    _station_marker_radius,
    _materialize_blanking,
    clip_dataset_by_cells,
    compute_auto_axes_style,
    extract_clean_resistivity_values,
)


class _FakeArray:
    def __init__(self, values):
        self._values = values

    def GetNumberOfTuples(self):
        return len(self._values)

    def GetValue(self, i):
        return self._values[i]


class _FakeData:
    def __init__(self, arr=None):
        self._arr = arr

    def GetScalars(self, *_args):
        return self._arr


class _FakeDataset:
    def __init__(self, arr=None):
        self._data = _FakeData(arr)

    def GetCellData(self):
        return self._data

    def GetPointData(self):
        return self._data


def test_extract_clean_resistivity_values_defaults_for_missing():
    ds = _FakeDataset(arr=None)
    values = extract_clean_resistivity_values(ds)
    assert np.allclose(values, np.array([1.0, 10000.0]))


def test_extract_clean_resistivity_values_filters_invalid():
    ds = _FakeDataset(arr=_FakeArray([10.0, -1.0, float("nan"), float("inf"), 100.0]))
    values = extract_clean_resistivity_values(ds)
    assert np.allclose(values, np.array([10.0, 100.0]))


def test_extract_clean_resistivity_values_excludes_fixed_air():
    ds = _FakeDataset(arr=_FakeArray([10.0, 1.0e12, 100.0]))
    values = extract_clean_resistivity_values(ds)
    assert np.allclose(values, np.array([10.0, 100.0]))


def test_extract_clean_resistivity_values_defaults_when_only_air():
    ds = _FakeDataset(arr=_FakeArray([1.0e12]))
    values = extract_clean_resistivity_values(ds)
    assert np.allclose(values, np.array([1.0, 10000.0]))


def test_nice_resistivity_colorbar_ticks_use_decades_for_wide_ranges():
    assert _nice_resistivity_colorbar_ticks(0.079, 7740.0) == [
        0.079,
        1.0,
        10.0,
        100.0,
        1000.0,
        7740.0,
    ]


def test_nice_resistivity_colorbar_ticks_use_two_five_for_narrow_ranges():
    assert _nice_resistivity_colorbar_ticks(30.0, 700.0) == [
        30.0,
        50.0,
        100.0,
        200.0,
        500.0,
        700.0,
    ]


def test_nice_resistivity_colorbar_ticks_keep_endpoints_for_medium_ranges():
    assert _nice_resistivity_colorbar_ticks(400.0, 4000.0) == [
        400.0,
        1000.0,
        2000.0,
        4000.0,
    ]


def test_nice_resistivity_colorbar_ticks_thin_by_log_spacing():
    assert _nice_resistivity_colorbar_ticks(3.0, 300.0) == [
        3.0,
        10.0,
        20.0,
        50.0,
        100.0,
        300.0,
    ]


def test_format_resistivity_tick_avoids_unnecessary_decimals():
    assert _format_resistivity_tick(1000.0) == "1000"
    assert _format_resistivity_tick(10.0) == "10"
    assert _format_resistivity_tick(0.1) == "0.1"
    assert _format_resistivity_tick(0.025) == "0.025"


def test_compute_auto_axes_style_scales_with_model_size():
    small_style = compute_auto_axes_style((0.0, 20.0, 0.0, 10.0, 0.0, 5.0))
    large_style = compute_auto_axes_style((0.0, 2000.0, 0.0, 1000.0, 0.0, 500.0))

    assert large_style["tick_length"] > small_style["tick_length"]
    assert large_style["label_scale"] > small_style["label_scale"]
    assert large_style["label_offset"] > small_style["label_offset"]


def test_compute_auto_axes_style_returns_nice_steps():
    style = compute_auto_axes_style((-12.0, 523.0, -37.0, 211.0, 0.0, 987.0))

    for key in ("major_tick_spacing_x", "major_tick_spacing_y", "major_tick_spacing_z"):
        step = float(style[key])
        exponent = np.floor(np.log10(step))
        mantissa = step / (10 ** exponent)
        assert mantissa in {1.0, 2.0, 5.0, 10.0}

    assert int(style["tick_number_reduction"]) >= 1


def test_normalize_station_marker_shape_falls_back_to_sphere():
    assert _normalize_station_marker_shape("pyramid") == "pyramid"
    assert _normalize_station_marker_shape("weird-shape") == "sphere"
    assert _normalize_station_marker_shape(None) == "sphere"


def test_parse_hex_color_to_rgb_accepts_valid_hex():
    assert np.allclose(_parse_hex_color_to_rgb("#ef4444"), [239 / 255.0, 68 / 255.0, 68 / 255.0])
    assert np.allclose(_parse_hex_color_to_rgb("00ff80"), [0.0, 1.0, 128 / 255.0])


def test_build_station_marker_source_for_pyramid_uses_cone_source_with_four_sides():
    source_class, source_state = _build_station_marker_source("pyramid", 3.0)

    assert source_class == "vtkConeSource"
    assert source_state["resolution"] == 4
    assert source_state["direction"] == [0.0, 0.0, 1.0]
    assert source_state["center"] == [0.0, 0.0, -3.0]


def test_station_marker_size_percent_is_clamped_to_new_range():
    assert _coerce_station_marker_size_percent(None) == 0.6
    assert _coerce_station_marker_size_percent(0.001) == 0.05
    assert _coerce_station_marker_size_percent(8.0) == 5.0


def test_station_marker_radius_is_percent_of_displayed_model_diagonal():
    # A 3-4-12 box has diagonal 13; the station layout plays no role.
    assert np.isclose(_station_marker_radius((0.0, 3.0, 0.0, 4.0, 0.0, 12.0), 1.0), 0.13)


def test_create_vtk_visualization_keeps_cell_scalars_flat_for_cell_data():
    grid = vtk.vtkRectilinearGrid()
    grid.SetDimensions(3, 2, 2)

    x_coords = vtk.vtkFloatArray()
    y_coords = vtk.vtkFloatArray()
    z_coords = vtk.vtkFloatArray()
    for value in (0.0, 1.0, 2.0):
        x_coords.InsertNextValue(float(value))
    for value in (0.0, 1.0):
        y_coords.InsertNextValue(float(value))
    for value in (0.0, 1.0):
        z_coords.InsertNextValue(float(value))
    grid.SetXCoordinates(x_coords)
    grid.SetYCoordinates(y_coords)
    grid.SetZCoordinates(z_coords)

    resistivity_array = vtk.vtkFloatArray()
    resistivity_array.SetName("resistivity")
    for value in (10.0, 1000.0):
        resistivity_array.InsertNextValue(float(value))
    grid.GetCellData().AddArray(resistivity_array)
    grid.GetCellData().SetActiveScalars("resistivity")

    payload = vtk_render.create_vtk_visualization(
        grid,
        field_name="resistivity",
        data_type="Cell",
        show_axes=False,
        show_stations=False,
        invert_colors=False,
    )
    data_array = payload["scene_children"][0].children[0].children[0].children[0]
    cmap = make_matplotlib_cmap("jet")
    expected = {
        tuple(int(round(channel * 255)) for channel in cmap(fraction)[:3])
        for fraction in (0.0, 1.0)
    }

    assert data_array.type == "Uint8Array"
    assert data_array.numberOfComponents == 3
    assert len(data_array.values) == 10 * 3
    rgb = np.asarray(data_array.values).reshape(-1, 3)
    assert {tuple(int(v) for v in row) for row in rgb} == expected


def test_create_vtk_visualization_uses_surface_edges_and_lighting_material():
    grid = vtk.vtkRectilinearGrid()
    grid.SetDimensions(2, 2, 2)

    x_coords = vtk.vtkFloatArray()
    y_coords = vtk.vtkFloatArray()
    z_coords = vtk.vtkFloatArray()
    for value in (0.0, 1.0):
        x_coords.InsertNextValue(float(value))
        y_coords.InsertNextValue(float(value))
        z_coords.InsertNextValue(float(value))
    grid.SetXCoordinates(x_coords)
    grid.SetYCoordinates(y_coords)
    grid.SetZCoordinates(z_coords)

    resistivity_array = vtk.vtkFloatArray()
    resistivity_array.SetName("resistivity")
    resistivity_array.InsertNextValue(100.0)
    grid.GetCellData().AddArray(resistivity_array)
    grid.GetCellData().SetActiveScalars("resistivity")

    payload = vtk_render.create_vtk_visualization(
        grid,
        field_name="resistivity",
        data_type="Cell",
        show_edges=True,
        edge_color="#ff0000",
        lighting_enabled=True,
        lighting_ambient=0.25,
        lighting_diffuse=0.7,
        show_axes=False,
        show_stations=False,
        invert_colors=False,
    )

    surface_rep = payload["scene_children"][0]

    assert all(_draws_nothing(rep) for rep in payload["scene_children"][1:])
    assert surface_rep.property["edgeVisibility"] is True
    assert surface_rep.property["edgeColor"] == pytest.approx([1.0, 0.0, 0.0])
    assert surface_rep.property["lighting"] is True
    assert surface_rep.property["ambient"] == pytest.approx(0.25)
    assert surface_rep.property["diffuse"] == pytest.approx(0.7)
    assert surface_rep.property["specular"] == pytest.approx(0.0)


def _draws_nothing(representation):
    poly_data = representation.children[0]
    return not any(
        getattr(poly_data, name) for name in ("verts", "lines", "polys", "strips")
    )


def _box_grid(x_values, y_values, z_values):
    grid = pv.RectilinearGrid(
        np.asarray(x_values, dtype=float),
        np.asarray(y_values, dtype=float),
        np.asarray(z_values, dtype=float),
    )
    grid.cell_data["resistivity"] = np.full(grid.n_cells, 100.0)
    return grid


def test_legacy_axes_mode_keeps_mirrored_scene_and_custom_axes():
    payload = vtk_render.create_vtk_visualization(
        _box_grid((0.0, 4.0), (0.0, 2.0), (0.0, 1.0)),
        field_name="resistivity",
        data_type="Cell",
        show_axes=True,
        show_stations=False,
    )

    surface_rep = payload["scene_children"][0]
    points = np.asarray(surface_rep.children[0].points).reshape((-1, 3))

    assert surface_rep.showCubeAxes is False
    assert not _draws_nothing(payload["scene_children"][1])
    assert payload["north_east_down"] is False
    assert points[:, 0].min() == pytest.approx(0.0)
    assert points[:, 0].max() == pytest.approx(4.0)
    assert points[:, 1].max() == pytest.approx(2.0)


def test_native_axes_mode_renders_north_east_down_with_cube_axes():
    payload = vtk_render.create_vtk_visualization(
        _box_grid((10.0, 14.0), (0.0, 2.0), (0.0, 1.0)),
        field_name="resistivity",
        data_type="Cell",
        show_axes=True,
        show_stations=True,
        station_coords=np.asarray([[11.0, 0.5, 0.0]], dtype=float),
        axes_mode="native",
        native_axes_style={"title_font_size": 20, "tick_font_size": 11, "grid": False},
    )

    surface_rep = payload["scene_children"][0]
    points = np.asarray(surface_rep.children[0].points).reshape((-1, 3))
    marker_points = np.asarray(payload["scene_children"][-1].children[0].points).reshape((-1, 3))

    frame_rep = payload["scene_children"][1]
    frame_points = np.asarray(frame_rep.children[0].points).reshape((-1, 2, 3))

    assert payload["north_east_down"] is True
    # grid off: only the full 12-edge frame is added under the vtk.js labels
    assert len(frame_points) == 12
    assert all(_draws_nothing(rep) for rep in payload["scene_children"][2:-1])
    assert points[:, 0].min() == pytest.approx(0.0)
    assert points[:, 0].max() == pytest.approx(2.0)
    assert points[:, 1].min() == pytest.approx(10.0)
    assert points[:, 1].max() == pytest.approx(14.0)
    assert marker_points[:, 0].mean() == pytest.approx(0.5)
    assert marker_points[:, 1].mean() == pytest.approx(11.0)
    assert surface_rep.id == vtk_render.MODEL_SURFACE_REPRESENTATION_ID
    assert surface_rep.showCubeAxes is True
    assert surface_rep.cubeAxesStyle["axisLabels"] == ["X, km", "Y, km", "Z, km"]
    assert surface_rep.cubeAxesStyle["gridLines"] is False
    assert surface_rep.cubeAxesStyle["axisTextStyle"]["fontSize"] == pytest.approx(20.0)
    assert surface_rep.cubeAxesStyle["tickTextStyle"]["fontSize"] == pytest.approx(11.0)


def test_native_axes_mode_hidden_axes_keep_north_east_down_scene():
    payload = vtk_render.create_vtk_visualization(
        _box_grid((0.0, 4.0), (0.0, 2.0), (0.0, 1.0)),
        field_name="resistivity",
        data_type="Cell",
        show_axes=False,
        show_stations=False,
        axes_mode="native",
    )

    assert payload["north_east_down"] is True
    assert payload["scene_children"][0].showCubeAxes is False


def test_facing_axes_mode_adds_grid_frame_and_text_in_north_east_down_scene():
    payload = vtk_render.create_vtk_visualization(
        _box_grid((0.0, 40.0), (0.0, 20.0), (0.0, 10.0)),
        field_name="resistivity",
        data_type="Cell",
        show_axes=True,
        show_stations=False,
        axes_mode="facing",
    )

    surface_rep, grid_rep, frame_rep, text_rep, unused_rep, _markers = payload["scene_children"]

    assert payload["north_east_down"] is True
    assert surface_rep.showCubeAxes is False
    assert grid_rep.property["color"] == vtk_render.AXES_LINE_TONES[vtk_render.DEFAULT_AXES_LINE_TONE][1]
    assert frame_rep.children[0].lines
    assert text_rep.children[0].polys
    assert _draws_nothing(unused_rep)


def _facing_axes_geometry(bounds, style=None):
    internal_bounds = (bounds[2], bounds[3], bounds[0], bounds[1], bounds[4], bounds[5])
    camera, view_up = vtk_render.compute_start_camera(internal_bounds, north_east_down=True)
    reps = vtk_render.create_camera_facing_axes(bounds, camera, view_up=view_up, style=style)
    return {
        "grid": np.asarray(reps[0].children[0].points).reshape((-1, 2, 3)),
        "frame": np.asarray(reps[1].children[0].points).reshape((-1, 2, 3)),
        "text": np.asarray(reps[2].children[0].points).reshape((-1, 3)),
    }


def test_facing_axes_text_stays_off_the_model_from_every_corner():
    from matplotlib.path import Path as PlotPath

    bounds = (-60.0, 80.0, -40.0, 50.0, 0.0, 70.0)
    box = np.asarray(bounds).reshape((3, 2))
    # Faces as corner loops; the box silhouette is the union of their projections.
    faces = []
    for axis in range(3):
        p_axis, q_axis = (axis + 1) % 3, (axis + 2) % 3
        for side in (0, 1):
            loop = []
            for p_side, q_side in ((0, 0), (1, 0), (1, 1), (0, 1)):
                point = np.empty(3)
                point[axis] = box[axis, side]
                point[p_axis] = box[p_axis, p_side]
                point[q_axis] = box[q_axis, q_side]
                loop.append(point)
            faces.append(np.array(loop))
    internal_bounds = (bounds[2], bounds[3], bounds[0], bounds[1], bounds[4], bounds[5])
    for corner, (north_sign, east_sign) in vtk_render.VIEW_CORNERS.items():
        camera, view_up = vtk_render.compute_start_camera(
            internal_bounds, north_east_down=True, view_corner=corner
        )
        assert np.sign(camera[0] - box[0].mean()) == north_sign
        assert np.sign(camera[1] - box[1].mean()) == east_sign
        reps = vtk_render.create_camera_facing_axes(bounds, camera, view_up=view_up)
        text = np.asarray(reps[2].children[0].points).reshape((-1, 3))

        direction = -np.asarray(camera) / np.linalg.norm(camera)
        right = np.cross(direction, view_up)
        right /= np.linalg.norm(right)
        up = np.cross(right, direction)
        screen = lambda points: np.column_stack((points @ right, points @ up))
        text_on_screen = screen(text)
        for face in faces:
            assert not PlotPath(screen(face)).contains_points(text_on_screen).any(), corner


def test_legacy_start_camera_mirrors_east_for_every_corner():
    bounds = (-30.0, 50.0, 5.0, 45.0, -2.0, 60.0)
    for corner in vtk_render.VIEW_CORNERS:
        legacy, _up = vtk_render.compute_start_camera(bounds, view_corner=corner)
        ned, _up = vtk_render.compute_start_camera(bounds, north_east_down=True, view_corner=corner)
        assert legacy[0] == pytest.approx(2.0 * 10.0 - ned[1])
        assert legacy[1] == pytest.approx(ned[0])


def test_axes_line_tone_colors_frame_and_grid_in_every_mode():
    frame_color, grid_color = vtk_render.AXES_LINE_TONES["dark"]
    for mode in ("legacy", "facing", "native"):
        payload = vtk_render.create_vtk_visualization(
            _box_grid((0.0, 40.0), (0.0, 20.0), (0.0, 10.0)),
            field_name="resistivity",
            data_type="Cell",
            show_axes=True,
            show_stations=False,
            axes_mode=mode,
            axes_line_tone="dark",
        )
        colors = [list(rep.property["color"]) for rep in payload["scene_children"][1:-1] if getattr(rep, "property", None)]
        assert grid_color in colors, mode
        assert frame_color in colors, mode


def test_label_glyphs_are_triangles_with_vector_text_digit_height():
    _points, polys, size = vtk_render._vector_text_glyphs("-207.9")
    assert np.all(np.asarray(polys).reshape((-1, 4))[:, 0] == 3)
    assert size[1] == pytest.approx(vtk_render._VECTOR_TEXT_DIGIT_HEIGHT, rel=0.05)


def test_facing_axes_grid_covers_all_walls_except_top():
    bounds = (-10.0, 10.0, -20.0, 20.0, 0.0, 8.0)
    grid = _facing_axes_geometry(bounds)["grid"]
    # Grid lines sit slightly outside each wall so they do not z-fight with model faces.
    wall_offset = vtk_render._GRID_WALL_OFFSET_PER_DIAGONAL * np.linalg.norm([20.0, 40.0, 8.0])

    def lines_on_wall(axis, value, outward):
        return np.all(np.isclose(grid[:, :, axis], value + outward * wall_offset), axis=1).any()

    for axis in range(3):
        assert lines_on_wall(axis, bounds[2 * axis + 1], 1)
        assert not lines_on_wall(axis, bounds[2 * axis + 1], 0)
    assert lines_on_wall(0, bounds[0], -1) and lines_on_wall(1, bounds[2], -1)
    assert not lines_on_wall(2, bounds[4], -1)


def test_facing_axes_front_edges_option_draws_full_frame():
    bounds = (-10.0, 10.0, -20.0, 20.0, 0.0, 8.0)
    # The start camera is south (low X=north) of the box and above it (low Z),
    # so the south-top edge lies over the model front.
    def has_south_top_edge(frame):
        return np.all(
            np.isclose(frame[:, :, 0], bounds[0]) & np.isclose(frame[:, :, 2], bounds[4]),
            axis=1,
        ).any()

    assert has_south_top_edge(_facing_axes_geometry(bounds)["frame"])
    assert not has_south_top_edge(
        _facing_axes_geometry(bounds, {"front_edges": False})["frame"]
    )


def test_vtk_js_axis_ticks_match_d3_steps():
    assert vtk_render._vtk_js_axis_ticks(0.0, 127.157) == pytest.approx([0, 20, 40, 60, 80, 100, 120])
    assert vtk_render._vtk_js_axis_ticks(-121.7, 121.8) == pytest.approx([-100, -50, 0, 50, 100])


def test_facing_axes_text_size_follows_box_diagonal():
    small = _facing_axes_geometry((0.0, 4.0, 0.0, 6.0, 0.0, 2.0))["text"]
    large = _facing_axes_geometry((0.0, 400.0, 0.0, 600.0, 0.0, 200.0))["text"]
    small_extent = np.ptp(small, axis=0) / np.linalg.norm((4.0, 6.0, 2.0))
    large_extent = np.ptp(large, axis=0) / np.linalg.norm((400.0, 600.0, 200.0))

    assert large_extent == pytest.approx(small_extent, rel=0.05)


def test_facing_axes_larger_percent_gives_larger_text():
    bounds = (0.0, 40.0, 0.0, 60.0, 0.0, 20.0)
    default_text = _facing_axes_geometry(bounds)["text"]
    large_text = _facing_axes_geometry(
        bounds, {"label_size_pct": 5.0, "number_size_pct": 4.0}
    )["text"]

    assert np.ptp(large_text, axis=0).max() > np.ptp(default_text, axis=0).max()


def test_facing_axis_ticks_use_manual_or_nice_steps():
    values, step = vtk_render._facing_axis_ticks(0.0, 12.0)
    assert step == pytest.approx(2.0)
    assert values == pytest.approx([0, 2, 4, 6, 8, 10, 12])

    values, step = vtk_render._facing_axis_ticks(-7.0, 12.0, 5.0)
    assert values == pytest.approx([-5, 0, 5, 10])

    for unusable_step in (None, -1.0, 1.0e-6):
        assert vtk_render._facing_axis_ticks(0.0, 12.0, unusable_step)[1] == pytest.approx(2.0)


def test_nice_step_at_least_rounds_up_to_one_two_five():
    assert vtk_render._nice_step_at_least(3.0) == pytest.approx(5.0)
    assert vtk_render._nice_step_at_least(6.0) == pytest.approx(10.0)
    assert vtk_render._nice_step_at_least(0.2) == pytest.approx(0.2)


def test_scene_slots_stay_the_same_for_every_mode_and_toggle():
    grid = _box_grid((0.0, 4.0), (0.0, 2.0), (0.0, 1.0))
    slot_ids = []
    for axes_mode in ("legacy", "native", "facing"):
        for show_axes in (True, False):
            for show_stations in (True, False):
                payload = vtk_render.create_vtk_visualization(
                    grid,
                    field_name="resistivity",
                    data_type="Cell",
                    show_axes=show_axes,
                    show_stations=show_stations,
                    station_coords=np.asarray([[1.0, 1.0, 0.0]], dtype=float),
                    axes_mode=axes_mode,
                )
                children = payload["scene_children"]
                slot_ids.append([rep.id for rep in children])
                # A reused PolyData keeps omitted cell arrays, so all are sent.
                for rep in children:
                    poly_data = rep.children[0]
                    assert all(
                        getattr(poly_data, name) is not None
                        for name in ("verts", "lines", "polys", "strips")
                    )

    assert slot_ids[0][0] == vtk_render.MODEL_SURFACE_REPRESENTATION_ID
    assert slot_ids[0][-1] == vtk_render.STATION_MARKERS_REPRESENTATION_ID
    assert len(slot_ids[0]) == 2 + vtk_render.SCENE_AXES_SLOT_COUNT
    assert all(ids == slot_ids[0] for ids in slot_ids)


def test_render_error_keeps_scene_slots(monkeypatch):
    def fail(*_args, **_kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(vtk_render, "_materialize_blanking", fail)
    payload = vtk_render.create_vtk_visualization(
        _box_grid((0.0, 4.0), (0.0, 2.0), (0.0, 1.0)),
        field_name="resistivity",
        data_type="Cell",
    )

    assert payload["status_children"]
    assert len(payload["scene_children"]) == 2 + vtk_render.SCENE_AXES_SLOT_COUNT
    assert all(_draws_nothing(rep) for rep in payload["scene_children"])


def test_start_camera_views_model_from_same_world_point_in_both_frames():
    bounds = (-30.0, 50.0, 5.0, 45.0, -2.0, 60.0)
    center_east = 0.5 * (bounds[0] + bounds[1])

    legacy_position, legacy_up = vtk_render.compute_start_camera(bounds)
    ned_position, ned_up = vtk_render.compute_start_camera(bounds, north_east_down=True)

    legacy_world = (2.0 * center_east - legacy_position[0], legacy_position[1], legacy_position[2])
    ned_world = (ned_position[1], ned_position[0], ned_position[2])
    assert ned_world == pytest.approx(legacy_world)
    assert legacy_up == ned_up == [0.0, 0.0, -1.0]


def test_project_station_coords_to_model_surface_uses_first_non_air_cell_for_rectilinear_grid():
    grid = vtk.vtkRectilinearGrid()
    grid.SetDimensions(3, 2, 4)

    x_coords = vtk.vtkFloatArray()
    y_coords = vtk.vtkFloatArray()
    z_coords = vtk.vtkFloatArray()
    for value in (0.0, 1.0, 2.0):
        x_coords.InsertNextValue(float(value))
    for value in (0.0, 1.0):
        y_coords.InsertNextValue(float(value))
    for value in (0.0, 1.0, 2.0, 3.0):
        z_coords.InsertNextValue(float(value))
    grid.SetXCoordinates(x_coords)
    grid.SetYCoordinates(y_coords)
    grid.SetZCoordinates(z_coords)

    resistivity_array = vtk.vtkFloatArray()
    resistivity_array.SetName("resistivity")
    # Shape (nz=3, ny=1, nx=2), east is the fastest axis.
    for value in (
        1e12, 100.0,
        100.0, 100.0,
        100.0, 100.0,
    ):
        resistivity_array.InsertNextValue(float(value))
    grid.GetCellData().AddArray(resistivity_array)
    grid.GetCellData().SetActiveScalars("resistivity")

    stations = np.asarray(
        [
            [0.5, 0.5, 0.0],
            [1.5, 0.5, 0.0],
        ],
        dtype=float,
    )
    projected = _project_station_coords_to_model_surface(grid, None, stations)

    assert projected is not None
    assert projected.shape == (2, 3)
    assert projected[0, 2] == pytest.approx(1.0)
    assert projected[1, 2] == pytest.approx(0.0)


def test_filter_air_cells_for_visualization_removes_high_resistivity_air_cells():
    grid = vtk.vtkRectilinearGrid()
    grid.SetDimensions(2, 2, 3)

    x_coords = vtk.vtkFloatArray()
    y_coords = vtk.vtkFloatArray()
    z_coords = vtk.vtkFloatArray()
    for value in (0.0, 1.0):
        x_coords.InsertNextValue(float(value))
    for value in (0.0, 1.0):
        y_coords.InsertNextValue(float(value))
    for value in (0.0, 1.0, 2.0):
        z_coords.InsertNextValue(float(value))
    grid.SetXCoordinates(x_coords)
    grid.SetYCoordinates(y_coords)
    grid.SetZCoordinates(z_coords)

    resistivity_array = vtk.vtkFloatArray()
    resistivity_array.SetName("resistivity")
    resistivity_array.InsertNextValue(1e12)
    resistivity_array.InsertNextValue(100.0)
    grid.GetCellData().AddArray(resistivity_array)
    grid.GetCellData().SetActiveScalars("resistivity")

    filtered = _filter_air_cells_for_visualization(grid)

    assert filtered is not None
    assert filtered.IsA("vtkRectilinearGrid")
    assert filtered.GetNumberOfCells() == 2
    ghost = filtered.GetCellData().GetArray(
        vtk.vtkDataSetAttributes.GhostArrayName()
    )
    assert ghost.GetValue(0) & vtk.vtkDataSetAttributes.HIDDENCELL
    assert not ghost.GetValue(1) & vtk.vtkDataSetAttributes.HIDDENCELL


def test_project_station_to_unstructured_surface_uses_top_intersection():
    cube = vtk.vtkCubeSource()
    cube.SetBounds(-1.0, 1.0, -1.0, 1.0, 0.0, 10.0)
    cube.Update()

    projected = vtk_render._project_station_coords_to_surface_polydata(
        cube.GetOutput(),
        np.asarray([[0.0, 0.0, 0.0]]),
    )

    assert projected[0, 2] == pytest.approx(0.0)


def test_project_station_to_sloped_unstructured_surface():
    plane = vtk.vtkPlaneSource()
    plane.SetOrigin(0.0, 0.0, 0.0)
    plane.SetPoint1(1.0, 0.0, 0.5)
    plane.SetPoint2(0.0, 1.0, 0.0)
    plane.Update()

    projected = vtk_render._project_station_coords_to_surface_polydata(
        plane.GetOutput(),
        np.asarray([[0.5, 0.5, 0.0]]),
    )

    assert projected[0, 2] == pytest.approx(0.25)


def test_unstructured_vertical_edges_are_detected_per_model():
    points = []
    cells = []
    for x0, x1, z_edges in (
        (0.0, 1.0, (0.0, 1.0, 3.0, 6.0)),
        (1.0, 2.0, (0.2, 1.2, 3.2, 6.2)),
    ):
        for z0, z1 in zip(z_edges[:-1], z_edges[1:]):
            offset = len(points)
            points.extend(
                [
                    (x0, 0.0, z0),
                    (x1, 0.0, z0),
                    (x1, 1.0, z0),
                    (x0, 1.0, z0),
                    (x0, 0.0, z1),
                    (x1, 0.0, z1),
                    (x1, 1.0, z1),
                    (x0, 1.0, z1),
                ]
            )
            cells.extend([8, *range(offset, offset + 8)])
    grid = pv.UnstructuredGrid(
        np.asarray(cells),
        np.full(6, pv.CellType.HEXAHEDRON, dtype=np.uint8),
        np.asarray(points),
    )
    grid_without_level = grid.copy()
    grid.cell_data["Level"] = np.zeros(6, dtype=int)

    edges = vtk_render.get_unstructured_vertical_edges(grid)
    edges_without_level = vtk_render.get_unstructured_vertical_edges(grid_without_level)

    assert edges == pytest.approx([0.1, 1.1, 3.1, 6.1])
    assert edges_without_level == pytest.approx([0.1, 1.1, 3.1, 6.1])
    assert grid.GetFieldData().GetArray("_mtvis_dhexa_vertical_edges") is not None


def test_unstructured_vertical_clip_selects_whole_cells_by_center():
    grid = pv.ImageData(dimensions=(2, 2, 4)).cast_to_unstructured_grid()
    grid.cell_data["resistivity"] = np.asarray([10.0, 20.0, 30.0])

    clipped = vtk_render._clip_unstructured_by_vertical_centers(
        grid,
        z_min=0.0,
        z_max=1.0,
    )

    assert clipped.GetNumberOfCells() == 1
    assert clipped.GetBounds()[5] == pytest.approx(1.0)
    assert clipped.GetCellData().GetArray("resistivity").GetValue(0) == pytest.approx(10.0)


def test_unstructured_air_visible_z_bounds_ignore_air_cells():
    grid = pv.ImageData(dimensions=(2, 2, 3)).cast_to_unstructured_grid()
    grid.cell_data["resistivity"] = np.asarray([1.0e12, 100.0])

    bounds = vtk_render.get_unstructured_air_visible_z_bounds(grid)

    assert bounds == pytest.approx((1.0, 2.0))
    assert grid.GetFieldData().GetArray("_mtvis_dhexa_visible_z_bounds") is not None


def test_station_markers_always_request_materialized_geometry(monkeypatch):
    rectilinear_grid = pv.ImageData(dimensions=(2, 2, 2))
    grids = (rectilinear_grid, rectilinear_grid.cast_to_unstructured_grid())
    seen = []

    monkeypatch.setattr(
        vtk_render,
        "_project_station_coords_to_surface_polydata",
        lambda _surface, station_coords: np.asarray(station_coords, dtype=float),
    )

    def capture_markers(profile_points, **kwargs):
        seen.append(
            (
                np.asarray(profile_points, dtype=float),
                kwargs["materialize_geometry"],
            )
        )
        return None

    monkeypatch.setattr(vtk_render, "create_station_markers", capture_markers)

    for grid in grids:
        grid.cell_data["resistivity"] = np.asarray([100.0])
        vtk_render.create_vtk_visualization(
            grid,
            field_name="resistivity",
            data_type="Cell",
            show_axes=False,
            show_stations=True,
            station_coords=np.asarray([[0.5, 0.5, 0.0]], dtype=float),
            mirror_east_axis=True,
        )

    assert [materialized for _coords, materialized in seen] == [True, True]
    assert all(coords[0, 2] == pytest.approx(0.0) for coords, _materialized in seen)


def test_profile_clip_projects_unstructured_stations_on_original_surface(monkeypatch):
    grid = pv.ImageData(dimensions=(2, 2, 3)).cast_to_unstructured_grid()
    grid.cell_data["resistivity"] = np.asarray([100.0, 100.0])
    original_surface = object()
    seen = {}

    monkeypatch.setattr(
        vtk_render,
        "clip_by_profile_pyvista",
        lambda dataset, *_args, **_kwargs: dataset.extract_cells([1]),
    )
    monkeypatch.setattr(
        vtk_render,
        "_get_unstructured_station_projection_surface",
        lambda dataset: original_surface if dataset is grid else None,
    )

    def capture_projection(dataset, surface, station_coords):
        seen["dataset"] = dataset
        seen["surface"] = surface
        return np.asarray(station_coords, dtype=float)

    monkeypatch.setattr(
        vtk_render,
        "_project_station_coords_to_model_surface",
        capture_projection,
    )
    monkeypatch.setattr(vtk_render, "create_station_markers", lambda *_args, **_kwargs: None)

    vtk_render.create_vtk_visualization(
        grid,
        use_profile=True,
        profile_points=np.asarray([[0.0, 0.5], [1.0, 0.5]], dtype=float),
        show_stations=True,
        station_coords=np.asarray([[0.5, 0.5, 0.0]], dtype=float),
        show_axes=False,
    )

    assert seen["dataset"] is grid
    assert seen["surface"] is original_surface


def test_profile_cut_hides_stations_beyond_tolerance(monkeypatch):
    grid = _box_grid(np.arange(0.0, 11.0), np.arange(0.0, 11.0), (0.0, 1.0, 2.0))
    # Profile along y = 5 heading east; the default cut keeps the south side.
    profile = np.asarray([[0.0, 5.0], [10.0, 5.0]], dtype=float)
    stations = np.asarray([[5.0, 2.0, 0.0], [5.0, 5.8, 0.0], [5.0, 8.0, 0.0]], dtype=float)
    seen = []
    monkeypatch.setattr(
        vtk_render,
        "create_station_markers",
        lambda coords, **_kwargs: seen.append(np.asarray(coords)[:, 1]),
    )

    for cut_stations in (True, False):
        vtk_render.create_vtk_visualization(
            grid,
            field_name="resistivity",
            data_type="Cell",
            use_profile=True,
            profile_points=profile,
            cut_stations_by_profile=cut_stations,
            station_cut_tolerance_km=1.0,
            show_stations=True,
            station_coords=stations,
            show_axes=False,
        )

    assert sorted(seen[0]) == pytest.approx([2.0, 5.8])
    assert sorted(seen[1]) == pytest.approx([2.0, 5.8, 8.0])


def test_profile_cut_keep_mask_follows_side_and_tolerance():
    line = np.asarray([[0.0, 0.0], [10.0, 0.0]])
    points = np.asarray([[5.0, -3.0], [5.0, 0.4], [5.0, 3.0]])
    assert vtk_render.profile_cut_keep_mask(points, line, True).tolist() == [True, False, False]
    assert vtk_render.profile_cut_keep_mask(points, line, True, 0.5).tolist() == [True, True, False]
    assert vtk_render.profile_cut_keep_mask(points, line, False, 0.5).tolist() == [False, True, True]


def test_materialized_station_marker_geometry_is_vertical():
    origin = np.asarray([1.0, 2.0, 3.0], dtype=float)
    representation = vtk_render.create_station_markers(
        np.asarray([origin], dtype=float),
        marker_size=0.5,
        marker_shape="pyramid",
        materialize_geometry=True,
    )

    points = np.asarray(representation.children[0].points, dtype=float).reshape((-1, 3))
    z_offsets = points[:, 2] - origin[2]

    assert z_offsets.min() == pytest.approx(-1.0)
    assert z_offsets.max() == pytest.approx(0.0)


def test_filter_resistivity_ceiling_for_visualization_removes_cells_at_or_above_threshold():
    grid = vtk.vtkRectilinearGrid()
    grid.SetDimensions(4, 2, 2)

    x_coords = vtk.vtkFloatArray()
    y_coords = vtk.vtkFloatArray()
    z_coords = vtk.vtkFloatArray()
    for value in (0.0, 1.0, 2.0, 3.0):
        x_coords.InsertNextValue(float(value))
    for value in (0.0, 1.0):
        y_coords.InsertNextValue(float(value))
    for value in (0.0, 1.0):
        z_coords.InsertNextValue(float(value))
    grid.SetXCoordinates(x_coords)
    grid.SetYCoordinates(y_coords)
    grid.SetZCoordinates(z_coords)

    resistivity_array = vtk.vtkFloatArray()
    resistivity_array.SetName("resistivity")
    for value in (100.0, 300.0, 500.0):
        resistivity_array.InsertNextValue(float(value))
    grid.GetCellData().AddArray(resistivity_array)
    grid.GetCellData().SetActiveScalars("resistivity")

    filtered = _filter_resistivity_ceiling_for_visualization(grid, 300.0)

    assert filtered is not None
    assert filtered.IsA("vtkRectilinearGrid")
    assert filtered.GetNumberOfCells() == 3
    ghost = filtered.GetCellData().GetArray(
        vtk.vtkDataSetAttributes.GhostArrayName()
    )
    assert not ghost.GetValue(0) & vtk.vtkDataSetAttributes.HIDDENCELL
    assert ghost.GetValue(1) & vtk.vtkDataSetAttributes.HIDDENCELL
    assert ghost.GetValue(2) & vtk.vtkDataSetAttributes.HIDDENCELL

    # Union of «< 200» and «≥ 400»; nothing in [1000, 2000) means no visible cell.
    intervals = _coerce_resistivity_intervals([[None, 200], [400, ""], [5, 5], ["x", 1]])
    assert intervals == [(0.0, 200.0), (400.0, 1.0e8)]
    filtered = _filter_resistivity_intervals_for_visualization(grid, intervals)
    ghost = filtered.GetCellData().GetArray(
        vtk.vtkDataSetAttributes.GhostArrayName()
    )
    hidden = [bool(ghost.GetValue(i) & vtk.vtkDataSetAttributes.HIDDENCELL) for i in range(3)]
    assert hidden == [False, True, False]
    assert _filter_resistivity_intervals_for_visualization(grid, [(1000.0, 2000.0)]) is None


def test_hidden_color_spans_complement_visible_intervals():
    assert _hidden_color_spans(1.0, 1.0e4, []) == []
    assert _hidden_color_spans(1.0, 1.0e4, [(1000.0, 1.0e8), (0.0, 10.0)]) == [(10.0, 1000.0)]
    assert _hidden_color_spans(1.0, 1.0e4, [(10.0, 100.0)]) == [(1.0, 10.0), (100.0, 1.0e4)]


def test_apply_cell_blanking_preserves_existing_hidden_cells():
    grid = vtk.vtkImageData()
    grid.SetDimensions(4, 2, 2)
    first = _apply_cell_blanking(grid, [True, False, False])
    second = _apply_cell_blanking(first, [False, False, True])
    ghost = second.GetCellData().GetArray(
        vtk.vtkDataSetAttributes.GhostArrayName()
    )

    assert second.IsA("vtkImageData")
    assert ghost.GetValue(0) & vtk.vtkDataSetAttributes.HIDDENCELL
    assert not ghost.GetValue(1) & vtk.vtkDataSetAttributes.HIDDENCELL
    assert ghost.GetValue(2) & vtk.vtkDataSetAttributes.HIDDENCELL


def test_materialize_blanking_removes_hidden_unstructured_cells():
    image = vtk.vtkImageData()
    image.SetDimensions(4, 2, 2)
    append = vtk.vtkAppendFilter()
    append.AddInputData(image)
    append.Update()
    unstructured = append.GetOutput()
    blanked = _apply_cell_blanking(unstructured, [True, False, True])

    materialized = _materialize_blanking(blanked)

    assert materialized.IsA("vtkUnstructuredGrid")
    assert materialized.GetNumberOfCells() == 1
    assert materialized.GetCellData().GetArray(
        vtk.vtkDataSetAttributes.GhostArrayName()
    ) is None


def test_profile_clip_keeps_cell_ids_aligned_after_blanking():
    grid = vtk.vtkImageData()
    grid.SetDimensions(3, 3, 3)
    blanked = _apply_cell_blanking(
        grid,
        [True, True, True, True, False, False, False, False],
    )

    clipped = vtk_render.clip_by_profile_pyvista(
        blanked,
        np.asarray([[0.0, 1.0, 0.0], [2.0, 1.0, 0.0]]),
        invert_cut=False,
        preserve_profile_order=True,
    )

    assert clipped.GetNumberOfCells() == 2
    assert clipped.GetBounds()[4:] == pytest.approx((1.0, 2.0))


def test_axis_extent_clamps_each_axis_independently():
    assert _axis_extent(6, (0, 0)) == (0, 5)
    assert _axis_extent(6, (100, 100)) == (4, 5)
    assert _axis_extent(1, (100, 100)) == (0, 0)


def test_clip_dataset_by_cells_keeps_valid_other_axis_trim():
    grid = vtk.vtkImageData()
    grid.SetDimensions(6, 6, 3)

    clipped = clip_dataset_by_cells(
        grid,
        clip_cells_x=(100, 100),
        clip_cells_y=(1, 2),
        clip_cells_z=(0, 0),
    )

    assert clipped.GetDimensions() == (2, 3, 3)


def test_create_vtk_visualization_hides_air_before_profile_clip(monkeypatch):
    grid = vtk.vtkRectilinearGrid()
    grid.SetDimensions(2, 2, 3)

    x_coords = vtk.vtkFloatArray()
    y_coords = vtk.vtkFloatArray()
    z_coords = vtk.vtkFloatArray()
    for value in (0.0, 1.0):
        x_coords.InsertNextValue(float(value))
    for value in (0.0, 1.0):
        y_coords.InsertNextValue(float(value))
    for value in (0.0, 1.0, 2.0):
        z_coords.InsertNextValue(float(value))
    grid.SetXCoordinates(x_coords)
    grid.SetYCoordinates(y_coords)
    grid.SetZCoordinates(z_coords)

    resistivity_array = vtk.vtkFloatArray()
    resistivity_array.SetName("resistivity")
    resistivity_array.InsertNextValue(1e12)
    resistivity_array.InsertNextValue(100.0)
    grid.GetCellData().AddArray(resistivity_array)
    grid.GetCellData().SetActiveScalars("resistivity")

    seen = {}

    def fake_profile_clip(dataset, *_args, **_kwargs):
        seen["profile_input_cells"] = dataset.GetNumberOfCells()
        ghost = dataset.GetCellData().GetArray(
            vtk.vtkDataSetAttributes.GhostArrayName()
        )
        seen["profile_hidden_cells"] = sum(
            bool(ghost.GetValue(index) & vtk.vtkDataSetAttributes.HIDDENCELL)
            for index in range(ghost.GetNumberOfTuples())
        )
        return dataset

    def fake_station_projection(dataset, _surface_data, station_coords):
        seen["station_projection_dataset"] = dataset
        return station_coords

    monkeypatch.setattr(vtk_render, "clip_by_profile_pyvista", fake_profile_clip)
    monkeypatch.setattr(
        vtk_render,
        "_project_station_coords_to_model_surface",
        fake_station_projection,
    )

    vtk_render.create_vtk_visualization(
        grid,
        hide_air_cells=True,
        use_profile=True,
        show_stations=True,
        station_coords=np.asarray([[0.5, 0.5, 0.0]], dtype=float),
        profile_points=np.asarray(
            [
                [0.0, 0.0, 0.0],
                [1.0, 0.0, 0.0],
            ],
            dtype=float,
        ),
        show_axes=False,
    )

    assert seen["profile_input_cells"] == 2
    assert seen["profile_hidden_cells"] == 1
    assert seen["station_projection_dataset"] is grid


def test_top_connected_air_mask_uses_air_threshold():
    resistivity_model = np.asarray(
        [
            [[1.0e12]],
            [[1.0e8]],
            [[200.0]],
            [[1.0e12]],
        ],
        dtype=float,
    )

    air_mask = _build_top_connected_air_mask_from_model(resistivity_model)

    assert air_mask is not None
    assert air_mask.shape == resistivity_model.shape
    assert air_mask[:, 0, 0].tolist() == [True, True, False, False]
