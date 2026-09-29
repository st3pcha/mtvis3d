import logging

import dash
import numpy as np
import plotly.graph_objects as go
import pytest
import vtk
from matplotlib.colors import to_rgb

import mtvis.vtk_render as vtk_render
from mtvis import color_scales, plotly_views
from mtvis.callbacks.colorbar_callbacks import register_colorbar_callbacks
from mtvis.layout.main_layout import build_app_layout
from mtvis.layout.slice_tab_layout import build_slice_tab_layout

NEW_SCALES = ["haxby", "BgR", "logS", "Sediments", "Sediments_2", "Sediments_3", "Sediments_4"]
ALL_SCALES = list(color_scales.SCALES)


def _find(component, target_id):
    if getattr(component, "id", None) == target_id:
        return component
    for prop_name in getattr(component, "_prop_names", []) or []:
        value = getattr(component, prop_name, None)
        children = value if isinstance(value, (list, tuple)) else [value]
        for child in children:
            if hasattr(child, "_prop_names"):
                found = _find(child, target_id)
                if found is not None:
                    return found
    return None


def _colorbar_callbacks(tab="2d"):
    """Node-editor callbacks of one tab: «2D срезы» ("2d") or «Визуализация» ("3d")."""
    app = dash.Dash(__name__)
    register_colorbar_callbacks(app, logging.getLogger(__name__))
    return {
        entry["callback"].__wrapped__.__name__: entry["callback"].__wrapped__
        for output, entry in app.callback_map.items()
        if ("vis-" in output) == (tab == "3d")
    }


def _nodes(name, stops=None, invert=False):
    return [node for node, _ in plotly_views.get_custom_color_map(name, nodes=stops, invert=invert)]


def test_both_tabs_offer_the_same_scale_list():
    layout = build_app_layout(
        field_options=[{"label": "resistivity", "value": "Cell:resistivity"}],
        max_x=0,
        max_y=0,
        max_z=0,
        clean_values=[1.0, 10.0],
        slice_tab_layout=[],
        profile_station_info_text="",
        loaded_grid_name=None,
        cache_dataset=None,
        error_message=None,
        create_empty_edi_map_figure=lambda *_args, **_kwargs: go.Figure(),
        make_padding_block_editor_rows=lambda *_args, **_kwargs: [],
        create_empty_mesh_slice_figure=lambda *_args, **_kwargs: go.Figure(),
    )
    vis_select = _find(layout, "colormap-dropdown")
    for component_id in ("vis-colorbar-editor", "vis-reset-nodes", "vis-colorscale-stops"):
        assert _find(layout, component_id) is not None
    assert _find(layout, "vis-colorscale-stops").data == color_scales.default_nodes(vis_select.value)
    slice_select = _find(build_slice_tab_layout([1.0, 100.0]), "colorscale-name")

    assert vis_select.data == slice_select.data
    assert [option["value"] for option in vis_select.data] == ALL_SCALES
    assert ALL_SCALES[-len(NEW_SCALES):] == NEW_SCALES
    assert vis_select.value in ALL_SCALES
    assert slice_select.value in ALL_SCALES


@pytest.mark.parametrize("name", ALL_SCALES)
def test_scale_nodes_are_strictly_increasing_from_0_to_1(name):
    positions = color_scales.default_nodes(name)
    assert positions[0] == 0.0
    assert positions[-1] == 1.0
    assert np.all(np.diff(positions) > 0)


def test_new_scales_keep_given_node_counts():
    assert len(color_scales.SCALES["haxby"]) == 32
    assert len(color_scales.SCALES["BgR"]) == 7
    assert color_scales.SCALES["Sediments_2"][1] == [0.06, "#d5c5e1"]


@pytest.mark.parametrize("name", ALL_SCALES)
@pytest.mark.parametrize("invert", [False, True])
def test_matplotlib_scale_matches_nodes(name, invert):
    stops = color_scales.SCALES[name]
    cmap = color_scales.make_matplotlib_cmap(name, reverse=invert, n_samples=8192)
    for position, color in stops:
        sample = position if not invert else 1.0 - position
        assert cmap(sample)[:3] == pytest.approx(to_rgb(color), abs=2e-2)


@pytest.mark.parametrize("name", ALL_SCALES)
def test_plotly_scale_invert_is_mirror_of_normal(name):
    normal = plotly_views.get_custom_color_map(name)
    inverted = plotly_views.get_custom_color_map(name, invert=True)
    assert [node for node, _ in normal] == color_scales.default_nodes(name)
    assert inverted == [(1.0 - node, color) for node, color in reversed(normal)]
    assert inverted[0][0] == 0.0 and inverted[-1][0] == 1.0


def test_plotly_scale_ignores_stops_of_another_scale():
    haxby_stops = color_scales.default_nodes("haxby")
    assert _nodes("BgR", haxby_stops) == color_scales.default_nodes("BgR")
    assert _nodes("BgR", None) == color_scales.default_nodes("BgR")
    assert _nodes("BgR", "garbage") == color_scales.default_nodes("BgR")


@pytest.mark.parametrize("name", ["BgR", "haxby", "Sediments_2"])
def test_drag_moves_one_node_and_keeps_order(name):
    stops = color_scales.default_nodes(name)
    last_line = len(stops) - 3

    moved = plotly_views.move_colorscale_nodes(stops, name, {last_line: 0.999})
    assert moved[:-2] == stops[:-2]
    assert stops[-3] < moved[-2] < 1.0

    past_left = plotly_views.move_colorscale_nodes(stops, name, {0: -5.0})
    assert 0.0 < past_left[1] < 1e-3


@pytest.mark.parametrize("name", ["BgR", "haxby"])
def test_drag_on_inverted_scale_updates_mirrored_node(name):
    stops = color_scales.default_nodes(name)
    shown = _nodes(name, stops, invert=True)
    target = (shown[1] + shown[2]) / 2

    moved = plotly_views.move_colorscale_nodes(stops, name, {1: target}, invert=True)

    assert moved[-3] == pytest.approx(1.0 - target)
    assert _nodes(name, moved, invert=True)[2] == pytest.approx(target)
    assert moved[:-3] == stops[:-3] and moved[-2:] == stops[-2:]


def test_drag_with_stale_line_index_after_switching_scale_is_ignored():
    haxby_stops = color_scales.default_nodes("haxby")
    assert plotly_views.move_colorscale_nodes(haxby_stops, "BgR", {25: 0.5}) is None
    moved = plotly_views.move_colorscale_nodes(haxby_stops, "BgR", {25: 0.5, 2: 0.45})
    assert len(moved) == 7


def test_colorbar_callbacks_reset_switch_drag_and_invert():
    callbacks = _colorbar_callbacks()
    sync = callbacks["sync_stops_on_cmap_or_reset"]
    drag = callbacks["on_colorbar_drag"]
    refresh = callbacks["refresh_editor"]

    stops = sync("haxby", None, color_scales.default_nodes("Rainbow"))
    assert stops == color_scales.default_nodes("haxby")

    stops = drag({"shapes[29].x0": 0.99, "shapes[29].x1": 0.99}, stops, "haxby", True)
    assert stops[1] == pytest.approx(0.01)

    figure = refresh(stops, "haxby", True)
    assert len(figure.layout.shapes) == 30
    assert figure.layout.shapes[29].x0 == pytest.approx(0.99)

    switched = sync("BgR", None, stops)
    assert switched == color_scales.default_nodes("BgR")
    assert len(refresh(switched, "BgR", False).layout.shapes) == 5

    with pytest.raises(dash.exceptions.PreventUpdate):
        drag({"shapes[29].x0": 0.5}, switched, "BgR", False)
    assert sync("BgR", 3, _nodes("BgR", [0, 0.5, 0.6, 0.7, 0.8, 0.9, 1])) == switched


def _one_cell_row_grid(values):
    grid = vtk.vtkRectilinearGrid()
    grid.SetDimensions(len(values) + 1, 2, 2)
    for setter, coords in (
        (grid.SetXCoordinates, range(len(values) + 1)),
        (grid.SetYCoordinates, (0, 1)),
        (grid.SetZCoordinates, (0, 1)),
    ):
        array = vtk.vtkFloatArray()
        for value in coords:
            array.InsertNextValue(float(value))
        setter(array)
    resistivity = vtk.vtkFloatArray()
    resistivity.SetName("resistivity")
    for value in values:
        resistivity.InsertNextValue(float(value))
    grid.GetCellData().AddArray(resistivity)
    grid.GetCellData().SetActiveScalars("resistivity")
    return grid


@pytest.mark.parametrize("name", NEW_SCALES)
@pytest.mark.parametrize("invert", [False, True])
def test_3d_view_colours_cells_with_selected_scale(name, invert):
    payload = vtk_render.create_vtk_visualization(
        _one_cell_row_grid([10.0, 1000.0]),
        field_name="resistivity",
        data_type="Cell",
        colormap=name,
        invert_colors=invert,
        color_range=[10.0, 1000.0],
        show_axes=False,
        show_stations=False,
    )
    surface = payload["scene_children"][0]
    data_array = surface.children[0].children[0].children[0]
    rgb = {tuple(int(v) for v in row) for row in np.asarray(data_array.values).reshape(-1, 3)}

    low, high = color_scales.SCALES[name][0][1], color_scales.SCALES[name][-1][1]
    if invert:
        low, high = high, low
    expected = {tuple(int(round(c * 255)) for c in to_rgb(color)) for color in (low, high)}

    assert data_array.type == "Uint8Array"
    assert "colorMapPreset" not in surface.to_plotly_json()["props"]
    assert rgb == expected
    assert payload["colorbar_children"]


def test_renamed_scales_are_reversed_and_pseudo_sections_keep_old_order():
    assert [color for _, color in color_scales.SCALES["Rainbow"]][0] == "#69228d"
    assert [color for _, color in color_scales.SCALES["Blue-White-Red"]][0] == "#1d0361"

    old_rainbow = plotly_views.get_custom_color_map("Rainbow", invert=True)
    assert [color for _, color in old_rainbow][:2] == ["#ab1212", "#ff7d56"]
    assert [node for node, _ in old_rainbow] == pytest.approx(
        [0.0, 0.11, 0.22, 0.33, 0.44, 0.55, 0.66, 0.77, 0.88, 1.0]
    )
    old_rdbl = plotly_views.get_custom_color_map("Blue-White-Red", invert=True)
    assert [color for _, color in old_rdbl][0] == "#621603"
    assert [node for node, _ in old_rdbl] == pytest.approx([0.0, 0.17, 0.34, 0.5, 0.67, 0.84, 1.0])


def test_invert_is_on_by_default_in_2d_tab():
    assert _find(build_slice_tab_layout([1.0, 100.0]), "invert-colors").checked is True


def test_3d_tab_has_the_same_node_editor():
    callbacks = _colorbar_callbacks("3d")
    sync = callbacks["sync_stops_on_cmap_or_reset"]
    drag = callbacks["on_colorbar_drag"]
    refresh = callbacks["refresh_editor"]

    stops = sync("haxby", None, None)
    assert stops == color_scales.default_nodes("haxby")
    # «Инвертировать» in 3D is a checkbox group value, not a bool.
    stops = drag({"shapes[29].x0": 0.99}, stops, "haxby", ["show"])
    assert stops[1] == pytest.approx(0.01)
    assert refresh(stops, "haxby", ["show"]).layout.shapes[29].x0 == pytest.approx(0.99)
    assert refresh(stops, "haxby", []).layout.shapes[0].x0 == pytest.approx(0.01)


def test_3d_view_and_colorbar_follow_edited_nodes():
    # BgR: the second colour (#152aea) moves from 1/6 to the middle of the scale.
    name, nodes = "BgR", [0.0, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
    cmap = color_scales.make_matplotlib_cmap(name, nodes=nodes, n_samples=4096)
    assert cmap(0.5)[:3] == pytest.approx(to_rgb("#152aea"), abs=2e-2)

    # 100 Ом·м is the middle of the log range 10..1000.
    payload = vtk_render.create_vtk_visualization(
        _one_cell_row_grid([10.0, 100.0]),
        field_name="resistivity",
        data_type="Cell",
        colormap=name,
        invert_colors=False,
        colormap_nodes=nodes,
        color_range=[10.0, 1000.0],
        show_axes=False,
        show_stations=False,
    )
    data_array = payload["scene_children"][0].children[0].children[0].children[0]
    rgb = {tuple(int(v) for v in row) for row in np.asarray(data_array.values).reshape(-1, 3)}
    second = tuple(int(round(c * 255)) for c in to_rgb(color_scales.SCALES[name][1][1]))
    assert any(max(abs(a - b) for a, b in zip(row, second)) <= 3 for row in rgb)


def test_3d_render_skips_palette_change_that_resets_nodes():
    from mtvis.callbacks.visualization_callbacks import _is_palette_switch_only

    assert _is_palette_switch_only({"colormap-dropdown.value": "haxby"})
    assert not _is_palette_switch_only({"vis-colorscale-stops.data": [0, 1]})
    assert not _is_palette_switch_only({"colormap-dropdown.value": "x", "vis-colorscale-stops.data": []})


def test_logs_is_the_default_scale_in_both_tabs():
    assert color_scales.DEFAULT_SCALE == "logS"
    slice_layout = build_slice_tab_layout([1.0, 100.0])
    assert _find(slice_layout, "colorscale-name").value == "logS"
    assert _find(slice_layout, "colorscale-stops").data == color_scales.default_nodes("logS")
    assert plotly_views.get_custom_color_map(None) == plotly_views.get_custom_color_map("logS")
