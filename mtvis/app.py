from mtvis import io_parsers, model_building_helpers, plotly_views, sections_plotting, vtk_render
from mtvis.app_logging import get_logger, setup_logging
from mtvis.app_runtime import AppRuntime
from mtvis.callbacks.analysis_callbacks import register_analysis_callbacks
from mtvis.callbacks.colorbar_callbacks import register_colorbar_callbacks
from mtvis.callbacks.model_building_callbacks import register_model_building_callbacks
from mtvis.callbacks.settings_reset_callbacks import register_settings_reset_callbacks
from mtvis.callbacks.visualization_callbacks import register_visualization_callbacks
from mtvis.layout.main_layout import build_app_layout
from mtvis.layout.nrms_tab_layout import build_convergence_tab_layout, build_nrms_tab_layout
from mtvis.layout.observed_curves_tab_layout import build_observed_curves_tab_layout
from mtvis.layout.pseudo_section_tab_layout import build_pseudo_section_tab_layout
from mtvis.layout.slice_tab_layout import build_slice_tab_layout
from mtvis.mt_data_analysis import parse_femtic_cnv, parse_modular_nlcg_log
from mtvis.mt_data_structures import MTDataset
from mtvis import (
    femtic_export,
    io_parsers,
    model_building_helpers,
    plotly_views,
    sections_plotting,
    vtk_render,
)
import dash
import flask
import matplotlib

matplotlib.use("Agg")

setup_logging()
logger = get_logger(__name__)

app = dash.Dash(__name__, title="MTvis3D")
app.scripts.config.serve_locally = True
app.css.config.serve_locally = True

COORD_UNITS = "km"

STRINGS = {
    "ru": {
        "north": "<b>С</b>",
        "south": "<b>Ю</b>",
        "compass_points": "С, СВ, В, ЮВ, Ю, ЮЗ, З, СЗ",
        "points": "Пункты МТЗ",
        "distance": "Расстояние, км",
        "period": "Период, с",
        "col_titles": [
            "<b>Наблюденные данные</b>",
            "<b>Модельные данные</b>",
            "<b>Невязка</b>",
        ],
        "site": "Пикет",
        "rho_app": "ρ<sub>к</sub>, Ом·м",
        "rho_diff": "Δlg ρ<sub>к</sub>",
        "phase_diff": "Δφ, °",
        "rho": "ρ, Ом·м",
        "resistivity_intervals": "Показывать только ячейки с ρ, Ом·м",
        "axis_settings": "Настройки осей",
        "axis_label_size": "Размер подписей осей, км",
        "tick_label_size": "Размер подписей делений, км",
        "tick_length": "Длина делений, км",
        "axis_label_offset": "Отступ подписей осей",
        "x_tick_step": "Шаг по X, км",
        "y_tick_step": "Шаг по Y, км",
        "z_tick_step": "Шаг по Z, км",
        "axes_mode": "Режим отображения осей",
        "axes_mode_legacy": "Фиксированные",
        "axes_mode_facing": "Адаптивные",
        "axes_mode_native": "VTK",
        "axes_mode_off": "Не показывать",
        "axes_line_tone": "Цвет линий осей и сетки",
        "axes_line_tone_light": "Светлые",
        "axes_line_tone_dark": "Темные",
        "vtk_hidpi": "Высокое разрешение (HiDPI)",
        "native_axis_title_size": "Подписи осей, px",
        "native_axis_tick_size": "Подписи делений, px",
        "axis_grid": "Координатная сетка",
        "axis_front_edges": "Передние ребра рамки",
        "facing_axis_sizes_hint": "Размеры — в % от диагонали модели",
        "facing_axis_title_size": "Подписи осей, %",
        "facing_axis_number_size": "Подписи делений, %",
        "facing_axis_tick_length": "Длина делений, %",
        "facing_axis_gap": "Отступ подписей, %",
        "facing_view_corner": "Начальный вид сверху, с угла",
        "view_corner_south_west": "ЮЗ",
        "view_corner_south_east": "ЮВ",
        "view_corner_north_east": "СВ",
        "view_corner_north_west": "СЗ",
        "auto_value": "авто",
        "slice_max_depth": "Глубина разреза, км",
        "slice_hide_air_cells": "Скрыть ячейки воздуха",
        "slice_vertical_exaggeration": "Растяжение по вертикали",
    },
    "en": {
        "north": "<b>N</b>",
        "south": "<b>S</b>",
        "compass_points": "N, NE, E, SE, S, SW, W, NW",
        "points": "MT sites",
        "distance": "Distance, km",
        "period": "Period, s",
        "col_titles": [
            "<b>Observed responses</b>",
            "<b>Model responses</b>",
            "<b>Residual</b>",
        ],
        "site": "Site",
        "rho_app": "ρ<sub>a</sub>, Ω·m",
        "rho_diff": "Δlog ρ<sub>a</sub>",
        "phase_diff": "Δφ, °",
        "rho": "ρ, Ω·m",
        "resistivity_intervals": "Show only cells with ρ, Ω·m",
        "axis_settings": "Axis settings",
        "axis_label_size": "Axis labels, km",
        "tick_label_size": "Tick labels, km",
        "tick_length": "Tick length, km",
        "axis_label_offset": "Axis label offset",
        "x_tick_step": "X step, km",
        "y_tick_step": "Y step, km",
        "z_tick_step": "Z step, km",
        "axes_mode": "Axes display mode",
        "axes_mode_legacy": "Fixed",
        "axes_mode_facing": "Flexible",
        "axes_mode_native": "VTK",
        "axes_mode_off": "Hide axes",
        "axes_line_tone": "Axes and grid lines",
        "axes_line_tone_light": "Light",
        "axes_line_tone_dark": "Dark",
        "vtk_hidpi": "Sharp rendering (HiDPI)",
        "native_axis_title_size": "Axis labels, px",
        "native_axis_tick_size": "Tick labels, px",
        "axis_grid": "Grid lines",
        "axis_front_edges": "Front frame edges",
        "facing_axis_sizes_hint": "Sizes are % of the model box diagonal",
        "facing_axis_title_size": "Axis labels, %",
        "facing_axis_number_size": "Tick labels, %",
        "facing_axis_tick_length": "Tick length, %",
        "facing_axis_gap": "Label gap, %",
        "facing_view_corner": "Start view from above, corner",
        "view_corner_south_west": "SW",
        "view_corner_south_east": "SE",
        "view_corner_north_east": "NE",
        "view_corner_north_west": "NW",
        "auto_value": "auto",
        "slice_max_depth": "Max depth, km",
        "slice_hide_air_cells": "Hide air cells",
        "slice_vertical_exaggeration": "Vertical exaggeration",
    },
}

LABELS = STRINGS["ru"]
# Pseudo-sections keep the original red-to-violet / red-to-blue order.
JET_COLORMAP = plotly_views.get_custom_color_map("Rainbow", invert=True)
RDBL_COLORMAP = plotly_views.get_custom_color_map("Blue-White-Red", invert=True)

load_rho_content = io_parsers.load_rho_content
load_ws_content = io_parsers.load_ws_content
read_modem_content = io_parsers.read_modem_content
project_stations_to_model_xy_m = io_parsers.project_stations_to_model_xy_m
build_modem_ws_model_from_stations = io_parsers.build_modem_ws_model_from_stations
modem_ws_model_to_string = io_parsers.modem_ws_model_to_string
modem_covariance_to_string = io_parsers.modem_covariance_to_string
build_modem_data_from_stations = io_parsers.build_modem_data_from_stations
read_topography_xyz_content = io_parsers.read_topography_xyz_content
make_log_period_grid = io_parsers.make_log_period_grid

plotly_views.configure_map_runtime(
    project_stations_to_model_xy_m_fn=project_stations_to_model_xy_m,
    logger_obj=logger,
)

model_building_helpers.configure_runtime(
    project_stations_to_model_xy_m_fn=project_stations_to_model_xy_m,
    build_modem_ws_model_from_stations_fn=build_modem_ws_model_from_stations,
    logger_obj=logger,
)

runtime = AppRuntime(
    logger=logger,
    io_parsers_module=io_parsers,
    sections_plotting_module=sections_plotting,
    vtk_render_module=vtk_render,
    labels=LABELS,
    jet_colormap=JET_COLORMAP,
    rdbl_colormap=RDBL_COLORMAP,
)



@app.server.before_request
def clear_loaded_state_on_page_load():
    # The layout is static: a new page shows nothing loaded, so the server must not
    # keep the previous page's data (the 3D view drew it with the start camera).
    if flask.request.path.endswith("/_dash-layout"):
        runtime.clear_loaded_state()


slice_tab_layout = build_slice_tab_layout(runtime.clean_values, labels=LABELS)

app.layout = build_app_layout(
    field_options=runtime.field_options,
    max_x=runtime.max_x,
    max_y=runtime.max_y,
    max_z=runtime.max_z,
    clean_values=runtime.clean_values,
    slice_tab_layout=slice_tab_layout,
    profile_station_info_text=runtime.get_profile_station_info_text(),
    create_empty_edi_map_figure=plotly_views.create_empty_edi_map_figure,
    make_padding_block_editor_rows=model_building_helpers._make_padding_block_editor_rows,
    create_empty_mesh_slice_figure=plotly_views.create_empty_mesh_slice_figure,
    labels=LABELS,
    pseudo_section_tab_layout=build_pseudo_section_tab_layout(),
    nrms_tab_layout=build_nrms_tab_layout(),
    convergence_tab_layout=build_convergence_tab_layout(),
    observed_curves_tab_layout=build_observed_curves_tab_layout(),
)

register_colorbar_callbacks(app=app, logger=logger)
register_settings_reset_callbacks(app)

register_visualization_callbacks(
    app=app,
    logger=logger,
    coord_units=COORD_UNITS,
    get_runtime_state=runtime.get_runtime_state,
    clear_loaded_state=runtime.clear_loaded_state,
    begin_load=runtime.begin_load,
    commit_loaded_slots=runtime.commit_loaded_slots,
    commit_station_metadata=runtime.commit_station_metadata,
    get_visualization_meta=runtime.get_visualization_meta,
    get_profile_station_info_text=runtime.get_profile_station_info_text,
    decode_uploaded_text=runtime.decode_uploaded_text,
    load_ws_content=load_ws_content,
    load_rho_content=load_rho_content,
    read_modem_content=read_modem_content,
    create_vtk_visualization=runtime.create_vtk_visualization,
)

register_model_building_callbacks(
    app=app,
    logger=logger,
    MTDataset=MTDataset,
    read_uploaded_edi_batch=runtime.read_uploaded_edi_batch,
    read_uploaded_modem_batch=runtime.read_uploaded_modem_batch,
    create_empty_edi_map_figure=plotly_views.create_empty_edi_map_figure,
    project_stations_to_model_xy_m=project_stations_to_model_xy_m,
    recommend_ws_parameters=model_building_helpers._recommend_ws_parameters,
    recommend_dat_period_grid=model_building_helpers._recommend_dat_period_grid,
    build_modem_ws_model_from_stations=build_modem_ws_model_from_stations,
    create_edi_map_figure=plotly_views.create_edi_map_figure,
    stations_to_store_payload=model_building_helpers.stations_to_store_payload,
    valid_station_mask=plotly_views._valid_station_mask,
    stations_from_store_payload=model_building_helpers.stations_from_store_payload,
    make_log_period_grid=make_log_period_grid,
    coerce_padding_blocks=model_building_helpers._coerce_padding_blocks,
    split_counts_even=model_building_helpers._split_counts_even,
    redistribute_padding_blocks=model_building_helpers._redistribute_padding_blocks,
    make_padding_block_editor_rows=model_building_helpers._make_padding_block_editor_rows,
    make_air_block_editor_rows=model_building_helpers._make_air_block_editor_rows,
    default_air_blocks=model_building_helpers._default_air_blocks,
    deserialize_preview_model=model_building_helpers._deserialize_preview_model,
    build_preview_model_from_controls=model_building_helpers._build_preview_model_from_controls,
    serialize_preview_model=model_building_helpers._serialize_preview_model,
    model_east_north_edges=model_building_helpers._model_east_north_edges,
    core_bounds_east_north=model_building_helpers._core_bounds_east_north,
    draw_grid_slice=plotly_views._draw_grid_slice,
    create_empty_mesh_slice_figure=plotly_views.create_empty_mesh_slice_figure,
    modem_ws_model_to_string=modem_ws_model_to_string,
    modem_covariance_to_string=modem_covariance_to_string,
    build_modem_data_from_stations=build_modem_data_from_stations,
    read_modem_content=read_modem_content,
    read_topography_xyz_content=read_topography_xyz_content,
    build_femtic_rectangular_meshgen=femtic_export.build_femtic_rectangular_meshgen,
    build_femtic_observe_data_from_stations=femtic_export.build_femtic_observe_data_from_stations,
    build_femtic_minimal_obs_site=femtic_export.build_femtic_minimal_obs_site,
    build_femtic_basic_control=femtic_export.build_femtic_basic_control,
)

register_analysis_callbacks(
    app=app,
    logger=logger,
    get_runtime_state=runtime.get_runtime_state,
    get_custom_color_map=plotly_views.get_custom_color_map,
    create_profile_heatmap_plotly=runtime.create_profile_heatmap_plotly,
    estimate_profile_heatmap_max_depth=runtime.estimate_profile_heatmap_max_depth,
    create_multiple_pseudo_sections_plotly=runtime.create_multiple_pseudo_sections_plotly,
    create_obs_curves_sections_plotly=runtime.create_obs_curves_sections_plotly,
    create_inversion_rms_plotly=runtime.create_inversion_rms_plotly,
    parse_modular_nlcg_log=parse_modular_nlcg_log,
    parse_femtic_cnv=parse_femtic_cnv,
    create_nlcg_log_figure=runtime.create_nlcg_log_figure,
    decode_uploaded_text=runtime.decode_uploaded_text,
    export_vertical_profile_at_station=runtime.export_vertical_profile_at_station,
)

if __name__ == "__main__":
    app.run(debug=True, dev_tools_hot_reload=True)
