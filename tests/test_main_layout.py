import plotly.graph_objects as go
import dash_mantine_components as dmc

from mtvis.layout.main_layout import build_app_layout
from mtvis.layout.slice_tab_layout import build_slice_tab_layout


def _collect_component_ids(component):
    found = set()
    component_id = getattr(component, "id", None)
    if isinstance(component_id, str):
        found.add(component_id)

    for prop_name in getattr(component, "_prop_names", []) or []:
        value = getattr(component, prop_name, None)
        if isinstance(value, (list, tuple)):
            for child in value:
                found.update(_collect_component_ids(child))
        elif hasattr(value, "_prop_names"):
            found.update(_collect_component_ids(value))
    return found


def _find_component_by_id(component, target_id):
    component_id = getattr(component, "id", None)
    if component_id == target_id:
        return component

    for prop_name in getattr(component, "_prop_names", []) or []:
        value = getattr(component, prop_name, None)
        if isinstance(value, (list, tuple)):
            for child in value:
                found = _find_component_by_id(child, target_id)
                if found is not None:
                    return found
        elif hasattr(value, "_prop_names"):
            found = _find_component_by_id(value, target_id)
            if found is not None:
                return found
    return None


def _collect_components_by_type(component, component_type):
    found = []
    if isinstance(component, component_type):
        found.append(component)
    for prop_name in getattr(component, "_prop_names", []) or []:
        value = getattr(component, prop_name, None)
        if isinstance(value, (list, tuple)):
            for child in value:
                found.extend(_collect_components_by_type(child, component_type))
        elif hasattr(value, "_prop_names"):
            found.extend(_collect_components_by_type(value, component_type))
    return found


def test_visualization_path_load_controls_exist_in_layout():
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

    component_ids = _collect_component_ids(layout)

    assert {
        "vis-load-method",
        "vis-file-axis-order",
        "vis-upload-block",
        "vis-path-block",
        "vis-grid-path",
        "vis-grid-path-btn",
        "vis-model-dat-path",
        "vis-model-dat-path-btn",
        "vis-obs-dat-path",
        "vis-obs-dat-path-btn",
        "download-model-vtk-button",
        "download-sites-vtk-button",
        "download-model-vtk",
        "download-sites-vtk",
    }.issubset(component_ids)
    assert _find_component_by_id(layout, "vis-file-axis-order").value == "north_east"


def test_axes_mode_switch_defaults_to_vtk_axes():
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

    axes_mode = _find_component_by_id(layout, "vtk-axes-mode")

    assert axes_mode.value == "native"
    assert [option["value"] for option in axes_mode.data] == ["legacy", "facing", "native", "off"]
    assert "show-cube-axes-checkbox" not in _collect_component_ids(layout)
    assert {
        "vtk-legacy-axis-settings",
        "vtk-native-axis-settings",
        "vtk-native-axis-title-size",
        "vtk-native-axis-tick-size",
        "vtk-native-axis-grid",
        "vtk-native-axes-styled",
        "vtk-facing-axis-settings",
        "vtk-facing-axis-title-size",
        "vtk-facing-axis-number-size",
        "vtk-facing-axis-tick-length",
        "vtk-facing-axis-gap",
        "vtk-facing-axis-x-step",
        "vtk-facing-axis-y-step",
        "vtk-facing-axis-z-step",
        "vtk-facing-axis-grid",
        "vtk-facing-axis-front-edges",
    }.issubset(_collect_component_ids(layout))
    assert _find_component_by_id(layout, "vtk-facing-axis-settings").style == {"display": "none"}
    assert _find_component_by_id(layout, "vtk-legacy-axis-settings").style == {"display": "none"}
    native_settings = _find_component_by_id(layout, "vtk-native-axis-settings")
    assert native_settings.style != {"display": "none"}
    assert _find_component_by_id(layout, "vtk-facing-axis-title-size").value == 1.6
    assert _find_component_by_id(layout, "vtk-native-axis-tick-size").value == 11


def test_relief_path_and_air_controls_exist_with_opt_in_default():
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

    component_ids = _collect_component_ids(layout)

    assert ".grd" in _find_component_by_id(layout, "topography-upload").accept.split(",")

    assert {
        "topography-big-file-checkbox",
        "topography-upload-block",
        "topography-path-block",
        "topography-path",
        "topography-path-btn",
        "regular-topography-decimation",
        "dhexa-topography-decimation",
        "ws-air-blocks-store",
        "ws-air-mode",
        "ws-air-first-cell",
        "ws-air-blocks-container",
        "ws-air-info",
        "ws-topography-alignment-info",
        "topography-sampling-mode",
        "topography-land-taper-north-cells",
        "topography-land-taper-south-cells",
        "topography-land-taper-east-cells",
        "topography-land-taper-west-cells",
        "topography-ocean-mode",
        "topography-ocean-fix-threshold",
        "topography-ocean-station-position",
        "topography-ocean-resistivity",
        "topography-air-resistivity",
    }.issubset(component_ids)
    for branch in ("regular", "dhexa"):
        use_topography = _find_component_by_id(layout, f"{branch}-use-topography-checkbox")
        assert use_topography is not None
        assert use_topography.checked is False
        assert _find_component_by_id(layout, f"{branch}-topography-decimation").value == 1
    sampling_mode = _find_component_by_id(layout, "topography-sampling-mode")
    ocean_resistivity = _find_component_by_id(layout, "topography-ocean-resistivity")
    air_resistivity = _find_component_by_id(layout, "topography-air-resistivity")
    assert sampling_mode.value == "adaptive"
    assert sampling_mode.label == "Расчёт высоты рельефа"
    for side in ("north", "south", "east", "west"):
        assert _find_component_by_id(
            layout, f"topography-land-taper-{side}-cells"
        ).value == 0
    assert _find_component_by_id(layout, "topography-ocean-mode").value == "sea"
    assert _find_component_by_id(layout, "topography-ocean-fix-threshold").value == 1.0
    assert _find_component_by_id(layout, "topography-ocean-station-position").value == "surface"
    assert ocean_resistivity.value == 0.3
    assert ocean_resistivity.label == "УЭС моря, Ом·м"
    assert air_resistivity.value == "1e12"
    assert air_resistivity.label == "УЭС воздуха"


def test_model_builder_separates_shared_regular_and_dhexa_controls():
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
    accordions = _collect_components_by_type(layout, dmc.Accordion)
    accordion_values = {frozenset(component.value or []) for component in accordions}
    assert frozenset({"origin", "local", "east", "north", "z", "total", "start", "dat"}) in accordion_values
    assert frozenset({"relief"}) in accordion_values
    assert frozenset({"cov", "export", "femtic"}) in accordion_values
    regular_accordion = next(
        component
        for component in accordions
        if frozenset(component.value or [])
        == frozenset({"origin", "local", "east", "north", "z", "total", "start", "dat"})
    )
    shared_accordion = next(
        component
        for component in accordions
        if frozenset(component.value or []) == frozenset({"relief"})
    )
    assert "regular-depth-factor" in _collect_component_ids(regular_accordion)
    assert "regular-depth-factor" not in _collect_component_ids(shared_accordion)
    assert (
        _find_component_by_id(layout, "regular-depth-factor").label
        == "Множитель рекомендуемой максимальной глубины"
    )
    mesh_tabs = next(
        component
        for component in _collect_components_by_type(layout, dmc.Tabs)
        if {
            tab.value
            for tab in _collect_components_by_type(component, dmc.TabsTab)
        }
        == {"regular", "dhexa"}
    )
    assert mesh_tabs.value == "regular"
    branches = {
        panel.value: panel for panel in mesh_tabs.children
        if isinstance(panel, dmc.TabsPanel)
    }
    physical_fields = {"initial-resistivity", "depth-factor"}
    data_fields = {
        "period-min", "period-max", "periods-per-decade", "impedance-mode",
        "include-tipper", "impedance-error-value", "tipper-error-value",
        "use-error-floor", "use-error-ceil", "period-total",
    }
    for branch, panel in branches.items():
        private_ids = {f"{branch}-{field}" for field in physical_fields | data_fields}
        if branch == "regular":
            private_ids.add("regular-include-magnetic")
        sibling = "dhexa" if branch == "regular" else "regular"
        assert private_ids <= _collect_component_ids(panel)
        assert not any(
            isinstance(component_id, str) and component_id.startswith(f"{sibling}-")
            for component_id in _collect_component_ids(panel)
        )
        items = _collect_components_by_type(panel, dmc.AccordionItem)
        start = next(item for item in items if item.value == "start")
        data = next(item for item in items if item.value == "dat")
        assert {f"{branch}-{field}" for field in physical_fields} <= _collect_component_ids(start)
        assert {f"{branch}-{field}" for field in data_fields} <= _collect_component_ids(data)
        assert "Стартовая/априорная модель" in str(start.children)
        expected_data_title = (
            "Параметры файла данных ModEM (.dat)" if branch == "regular"
            else "Параметры данных FEMTIC (observe.dat)"
        )
        assert expected_data_title in str(data.children)
        for component_id in private_ids:
            assert sum(
                component.id == component_id
                for component in _collect_components_by_type(layout, (
                    dmc.NumberInput, dmc.Select, dmc.Checkbox,
                )) if hasattr(component, "id")
            ) == (0 if component_id.endswith("period-total") else 1)
    assert "D-Hexa использует собственный initial grid" not in str(branches["dhexa"])
    from mtvis.app import app
    layout_ids = _collect_component_ids(layout)
    for callback in app.callback_map.values():
        for dependency in callback["inputs"] + callback["state"]:
            if isinstance(dependency["id"], str) and dependency["id"].startswith(("regular-", "dhexa-")):
                assert dependency["id"] in layout_ids
    assert _find_component_by_id(layout, "dhexa-plan-summary") is not None
    assert _find_component_by_id(layout, "regular-recommendations-store") is not None
    assert _find_component_by_id(layout, "dhexa-recommendations-store") is not None
    assert _find_component_by_id(layout, "shared-physical-recommendations-store") is None
    assert _find_component_by_id(layout, "dhexa-preview-source") is None
    assert _find_component_by_id(layout, "dhexa-show-initial") is None
    assert _find_component_by_id(layout, "dhexa-mode").value == "automatic"
    assert _find_component_by_id(layout, "dhexa-manual-cuboids-table").row_deletable is True
    assert _find_component_by_id(layout, "obs-site-enabled").checked is False
    assert _find_component_by_id(layout, "obs-site-custom-table").row_deletable is True
    assert _find_component_by_id(layout, "ws-cells-between-points").value == 5
    assert _find_component_by_id(layout, "femtic-topography-max-points").value == 3
    assert _find_component_by_id(layout, "dhexa-topography-max-points").value == 3
    assert _find_component_by_id(layout, "femtic-generate-button") is not None
    assert _find_component_by_id(layout, "dhexa-generate-button") is not None
    assert _find_component_by_id(layout, "ws-air-mode").size == "sm"
    assert _find_component_by_id(layout, "cov-create-enabled").checked is True


def test_slice_depth_scale_and_figure_size_controls():
    layout = build_slice_tab_layout(
        [1.0, 10.0],
        labels={"slice_vertical_exaggeration": "Vertical exaggeration"},
    )

    hide_air = _find_component_by_id(layout, "slice-hide-air-cells")
    exaggeration = _find_component_by_id(layout, "slice-vertical-exaggeration")
    section_height = _find_component_by_id(layout, "slice-section-height")
    colorbar_length = _find_component_by_id(layout, "slice-colorbar-length")
    control_grid = next(
        grid
        for grid in _collect_components_by_type(layout, dmc.Grid)
        if "slice-hide-air-cells" in _collect_component_ids(grid)
    )

    assert hide_air.checked is True
    assert hide_air.mt == 28
    # Default 1:1; an empty field stretches the section over the panel.
    assert exaggeration.value == 1.0
    assert section_height.value is None
    assert colorbar_length.value == 60
    assert _find_component_by_id(layout, "slice-equal-axis-scale") is None
    assert [
        _collect_component_ids(column) for column in control_grid.children
    ] == [
        {"slice-max-depth"},
        {"slice-vertical-exaggeration"},
        {"slice-section-height"},
        {"slice-hide-air-cells"},
    ]
