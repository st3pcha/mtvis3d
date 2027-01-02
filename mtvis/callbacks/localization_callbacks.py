"""Text-only outputs. No model state or numerical functions are dependencies."""

import json

from dash import ALL, Input, Output, State, ctx, no_update, set_props

from mtvis.i18n import ACTIVE_LOCALES, get_labels, render_message, resolve_locale, translate
from mtvis.callbacks.colorbar_callbacks import auto_placeholders
from mtvis.error_policy import ERROR_COMPONENTS
from mtvis.layout.main_layout import (
    BUILDER_GRAPH_IDS, DHEXA_TABLE_COLUMNS, VIS_PALETTE_LABELS, dhexa_table_columns,
)
from mtvis.layout.nrms_tab_layout import (
    CONVERGENCE_CHOICE_LABELS, CONVERGENCE_GRAPH_IDS, CONVERGENCE_TEXT_LABELS,
    NRMS_CHOICE_LABELS, NRMS_GRAPH_IDS, NRMS_TEXT_LABELS,
)
from mtvis.layout.observed_curves_tab_layout import CURVE_CHOICE_LABELS, CURVE_TEXT_LABELS
from mtvis.sections_plotting import SLICE_RASTER_DEFAULT_SIZE
from mtvis.slice_i18n import slice_text_patch
from mtvis.visualization_i18n import localize_bound_children


PILOT_LABELS = (
    ("tab-model-building-label", "children", "tabs.model_building"),
    ("tab-visualization-label", "children", "tabs.visualization"),
    ("tab-slices-label", "children", "tabs.slices"),
    ("tab-curves-label", "children", "tabs.curves"),
    ("tab-pseudo-label", "children", "tabs.pseudo"),
    ("tab-nrms-label", "children", "tabs.nrms"),
    ("tab-convergence-label", "children", "tabs.convergence"),
    ("app-reset-button", "children", "actions.reset"),
    ("vis-clear-loaded-data", "children", "actions.clear_data"),
    ("slice-max-depth", "label", "slice_max_depth"),
    ("slice-hide-air-cells", "label", "slice_hide_air_cells"),
)


SECTION_LABELS = (
    ("slice-auto-build-label", "children", "slice.auto_build"),
    ("pseudo-auto-build-label", "children", "pseudo.auto_build"),
    ("create-profile-heatmap-button", "children", "slice.build"),
    ("slice-colors-title", "children", "slice.colors"),
    ("colorscale-name", "label", "slice.palette"),
    ("invert-colors", "label", "sections.invert"),
    ("slice-palette-nodes-caption", "children", "slice.palette_nodes"),
    ("reset-nodes", "children", "slice.reset_nodes"),
    ("slice-value-min", "label", "slice.value_min"),
    ("slice-value-max", "label", "slice.value_max"),
    ("slice-scale-title", "children", "slice.scale"),
    ("slice-vertical-exaggeration-label", "children", "slice_vertical_exaggeration"),
    ("slice-vertical-exaggeration-help", "children", "slice.exaggeration_help"),
    ("slice-section-height-label", "children", "slice.section_height"),
    ("slice-section-height-help", "children", "slice.height_help"),
    ("slice-font-size", "label", "slice.font_size"),
    ("slice-station-size", "label", "slice.station_size"),
    ("slice-colorbar-length-label", "children", "slice.colorbar_length"),
    ("slice-colorbar-length-help", "children", "slice.colorbar_help"),
    ("slice-legend-caption", "children", "slice.legend"),
    ("slice-advanced-title", "children", "slice.advanced"),
    ("slice-raster-caption", "children", "slice.raster"),
    ("slice-raster-width", "label", "slice.raster_width"),
    ("slice-raster-height", "label", "slice.raster_height"),
    ("slice-raster-help", "children", "slice.raster_help"),
    ("slice-depth-curve-caption", "children", "slice.depth_curve"),
    ("export-depth-station", "placeholder", "slice.load_stations"),
    ("export-depth-res", "children", "slice.export"),
    ("create-pseudo-section-button", "children", "pseudo.build"),
    ("pseudo-misfit-title", "children", "pseudo.misfit"),
    ("pseudo-misfit-help", "children", "pseudo.misfit_help"),
    ("pseudo-mode-rms", "label", "pseudo.mode_rms"),
    ("pseudo-mode-residual", "label", "pseudo.mode_residual"),
    ("pseudo-rms-range-caption", "children", "pseudo.axis_limits"),
    ("pseudo-averaging-caption", "children", "pseudo.averaging"),
    ("pseudo-averaging-help", "children", "pseudo.averaging_help"),
    ("pseudo-colors-title", "children", "pseudo.colors"),
    ("pseudo-data-caption", "children", "pseudo.data"),
    ("pseudo-rho-range-units", "children", "sections.rho_units_suffix"),
    ("pseudo-residual-caption", "children", "pseudo.residuals"),
    ("pseudo-residual-help", "children", "pseudo.residual_help"),
    ("pseudo-font-size", "label", "pseudo.font_size"),
    ("pseudo-title-font-size", "label", "pseudo.title_size"),
    ("pseudo-figure-width-label", "children", "pseudo.figure_width"),
    ("pseudo-figure-size-help", "children", "pseudo.figure_size_help"),
    ("pseudo-figure-height", "label", "pseudo.figure_height"),
    *((f"{prefix}-appearance-title", "children", "sections.appearance")
      for prefix in ("slice", "pseudo")),
    *((f"{prefix}-font-family", "label", "sections.font") for prefix in ("slice", "pseudo")),
    *((f"{prefix}-direction-show", "label", "sections.directions") for prefix in ("slice", "pseudo")),
    *((f"{prefix}-direction-{side}", "label", f"sections.{side}_end")
      for prefix in ("slice", "pseudo") for side in ("left", "right")),
    *((component_id, "placeholder", "auto_value") for component_id in (
        "slice-max-depth", "slice-direction-left", "slice-direction-right",
        "pseudo-direction-left", "pseudo-direction-right", "rms-min", "rms-max",
        "rho-pseudo-min", "rho-pseudo-max", "phase-pseudo-min", "phase-pseudo-max",
        "rho-diff-pseudo-min", "rho-diff-pseudo-max", "phase-diff-pseudo-min", "phase-diff-pseudo-max",
    )),
    *((component_id, "placeholder", "sections.fit_window") for component_id in (
        "slice-vertical-exaggeration", "slice-section-height", "pseudo-figure-width", "pseudo-figure-height",
    )),
    *((f"pseudo-{quantity}-invert", "label", "pseudo.invert") for quantity in ("rho", "phase", "residual")),
    *((f"pseudo-{block}-{bound}", "children", f"sections.{bound}")
      for block in ("rms-range", "data-ranges", "residual-range-grid") for bound in ("from", "to")),
    *((f"pseudo-{block}-caption", "children", "pseudo.scale_limits")
      for block in ("data-ranges", "residual-range-grid")),
    *((component_id, "children", "sections.apparent_subscript") for component_id in (
        "pseudo-rho-subscript", "pseudo-rho-range-subscript", "pseudo-rho-diff-subscript",
        "pseudo-residual-palette-subscript",
    )),
    *((component_id, "children", "pseudo.residual_rho") for component_id in (
        "pseudo-rho-diff-label", "pseudo-residual-palette-label",
    )),
)

VISUALIZATION_LABELS = (
    *((f"vis-section-{section}-title", "children", f"vis.section.{section}")
      for section in ("load", "clip", "color", "scene", "stations", "export", "extra")),
    *((f"{cid}-button", "children", key) for cid, key in (
        ("vis-grid-upload", "vis.model"), ("vis-obs-dat-upload", "vis.observed"),
        ("vis-model-dat-upload", "vis.modelled"), ("vis-station-names-upload", "vis.station_names"),
    )),
    *((cid, "label", key) for cid, key in (
        ("vis-grid-path", "vis.model"), ("vis-obs-dat-path", "vis.observed"),
        ("vis-model-dat-path", "vis.modelled"),
        ("profile-station-cut-tolerance", "vis.station_cut_tolerance"),
        ("value-min", "vis.value_min"), ("value-max", "vis.value_max"),
        ("colormap-dropdown", "slice.palette"),
        ("lighting-ambient", "vis.lighting_ambient"), ("lighting-diffuse", "vis.lighting_diffuse"),
        ("vtk-axes-mode", "axes_mode"),
        ("vtk-axis-label-scale", "axis_label_size"), ("vtk-axis-number-scale", "tick_label_size"),
        ("vtk-axis-tick-length", "tick_length"), ("vtk-axis-label-offset", "axis_label_offset"),
        ("vtk-native-axis-title-size", "native_axis_title_size"),
        ("vtk-native-axis-tick-size", "native_axis_tick_size"),
        ("vtk-facing-axis-title-size", "facing_axis_title_size"),
        ("vtk-facing-axis-number-size", "facing_axis_number_size"),
        ("vtk-facing-axis-tick-length", "facing_axis_tick_length"),
        ("vtk-facing-axis-gap", "facing_axis_gap"),
        ("station-marker-shape", "vis.marker_shape"), ("station-marker-color", "vis.marker_color"),
        ("station-marker-size-percent", "vis.marker_size"),
        ("profile-corridor-width", "vis.corridor_width"),
    )),
    *((f"{cid}-label", "label", key) for cid, key in (
        ("vis-load-method", "vis.load_by_path"),
        ("use-profile-cut", "vis.profile_cut"), ("invert-profile-cut", "vis.profile_cut_invert"),
        ("cut-profile-stations", "vis.profile_cut_stations"), ("field-dropdown", "vis.color_by_rho"),
        ("invert-colormap-checkbox", "sections.invert"), ("edges-checkbox", "vis.cell_edges"),
        ("lighting-enabled-checkbox", "vis.lighting"), ("vtk-hidpi-checkbox", "vtk_hidpi"),
        ("vtk-native-axis-grid", "axis_grid"), ("vtk-facing-axis-grid", "axis_grid"),
        ("vtk-facing-axis-front-edges", "axis_front_edges"), ("show-stations", "vis.show_stations"),
        ("hide-air-cells-checkbox", "slice_hide_air_cells"), ("vtk-png-export-trim", "vis.png_trim"),
    )),
    *((f"vis-load-remove-data-{value}-label", "label", f"vis.remove_data.{value}")
      for value in ("never", "other_size", "always")),
    *((cid, "children", key) for cid, key in (
        ("clip-to-core-button", "vis.clip_to_core"), ("clip-reset-button", "vis.clip_reset"),
        ("clip-cells-block-caption", "vis.clip_cells"), ("clip-km-block-caption", "vis.clip_km"),
        ("vis-profile-cut-help", "vis.profile_cut_help"),
        ("vis-palette-nodes-caption", "slice.palette_nodes"), ("vis-reset-nodes", "slice.reset_nodes"),
        ("vis-resistivity-intervals-caption", "resistivity_intervals"),
        ("vis-facing-view-corner-caption", "facing_view_corner"),
        ("vis-facing-axis-sizes-hint", "facing_axis_sizes_hint"),
        ("vis-axes-line-tone-caption", "axes_line_tone"),
        ("download-model-vtk-button", "vis.export_model"), ("download-sites-vtk-button", "vis.export_sites"),
        ("vis-load-remove-data-caption", "vis.remove_data"),
        ("vis-load-reset-settings-caption", "vis.reset_settings"),
        ("vis-file-axis-order-caption", "vis.file_axis_order"),
        ("vis-file-axis-order-help", "vis.file_axis_order_help"),
        ("vis-profile-selection-title", "vis.profile_selection"),
        ("vis-profile-selection-help", "vis.profile_selection_help"),
        ("profile-selection-undo-button", "vis.profile_undo"),
        ("profile-selection-clear-button", "vis.profile_clear"),
        ("vtk-png-export-button", "vis.png_save"), ("vis-png-resolution-caption", "vis.png_resolution"),
    )),
    ("vis-profile-cut-title", "label", "vis.along_profile"),
    ("vis-axes-title", "label", "vis.axes"),
    ("vis-load-method-help", "label", "vis.load_by_path_help"),
    ("profile-station-cut-tolerance", "description", "vis.station_cut_tolerance_help"),
    ("profile-station-cut-tolerance", "placeholder", "vis.station_cut_tolerance_auto"),
    ("station-marker-size-percent", "description", "vis.marker_size_help"),
    *((cid, "placeholder", f"vis.path.{kind}") for cid, kind in (
        ("vis-grid-path", "model"), ("vis-obs-dat-path", "observed"), ("vis-model-dat-path", "modelled"),
    )),
    *((f"clip-{kind}-block-{bound}", "children", f"sections.{bound}")
      for kind in ("cells", "km") for bound in ("from", "to")),
    *((f"clip-{kind}-block-axis-{index}", "children", f"vis.clip_axis.{axis}")
      for kind in ("cells", "km") for index, axis in enumerate(("x", "y", "z"))),
    *((f"vtk-{mode}-axis-settings-caption", "children", "axis_settings")
      for mode in ("legacy", "native", "facing")),
    *((cid, "label", f"{axis}_tick_step") for axis in ("x", "y", "z")
      for cid in (f"vtk-axis-{axis}-tick-step", f"vtk-facing-axis-{axis}-step")),
    *((f"vtk-facing-axis-{axis}-step", "placeholder", "auto_value") for axis in ("x", "y", "z")),
    *((f"rho-interval-{index}-{bound}", "placeholder", f"vis.interval.{bound}")
      for index in range(5) for bound in ("min", "max")),
)

BUILDER_LABELS = (
    ("builder-map-style", "children", "builder.map_style"),
    ("builder-station-labels", "children", "builder.station_labels"),
    ("builder-upload-edi", "children", "builder.upload_edi"),
    ("builder-upload-dat", "children", "builder.upload_dat"),
    ("builder-data-info", "children", "builder.data_info"),
    ("builder-topography-source", "children", "builder.topography_source"),
    ("builder-topography-path-help", "label", "builder.topography_path_help"),
    ("builder-upload-topography", "children", "builder.upload_topography"),
    ("builder-topography-disk-help", "children", "builder.topography_disk_help"),
    ("topography-path-btn", "children", "builder.read_topography"),
    ("builder-slice-settings", "children", "builder.slice_settings"),
    ("slice-zoom-core-chip", "children", "builder.zoom_core"),
    ("builder-apparent-rho", "children", "builder.apparent_rho"),
    ("show-topography-raster-checkbox", "label", "builder.show_topography"),
    ("topography-big-file-checkbox", "label", "builder.topography_path"),
    *((f"{branch}-observations-title", "children", f"builder.{branch}_observations")
      for branch in ("regular", "dhexa")),
    *((f"{branch}-{stem}", prop, f"builder.{key}")
      for branch in ("regular", "dhexa") for stem, prop, key in (
        ("initial-resistivity", "label", "halfspace_rho"),
        ("depth-factor", "label", "depth_factor"),
        ("use-topography-checkbox", "label", "use_topography"),
        ("topography-decimation", "label", "decimation"),
        ("topography-decimation-help", "label", "decimation_help"),
        ("origin-title", "children", "origin"),
        ("origin-easting", "label", "origin_easting"),
        ("origin-northing", "label", "origin_northing"),
        ("origin-lat-caption", "children", "origin_lat"),
        ("origin-lon-caption", "children", "origin_lon"),
        ("impedance-mode", "label", "impedance_block"),
        ("include-tipper", "label", "include_tipper"),
        ("impedance-error-value", "label", "impedance_floor"),
        ("tipper-error-value", "label", "tipper_floor"),
        ("use-error-floor", "label", "use_error_floor"),
        ("use-error-ceil", "label", "use_error_ceil"),
        ("period-min", "label", "period_min"),
        ("period-max", "label", "period_max"),
        ("periods-per-decade", "label", "periods_per_decade"),
        ("error-by-component-title", "children", "error_by_component"),
        ("period-total-caption", "children", "period_total"),
        ("impedance-error-ceil-value", "label", "impedance_error_ceil"),
        ("tipper-error-ceil-value", "label", "tipper_error_ceil"),
        ("error-column-component", "children", "error_col_component"),
        ("error-column-floor", "children", "error_col_floor"),
        ("error-column-ceil", "children", "error_col_ceil"),
        ("impedance-error-value", "description", "impedance_error_unit"),
        ("impedance-error-ceil-value", "description", "impedance_error_unit"),
        ("dat-errors-note", "children", "dat_errors_note"),
    )),
    *((f"{branch}-{component}-error-{bound}-value", "placeholder", "builder.general_error")
      for branch in ("regular", "dhexa") for component in ERROR_COMPONENTS for bound in ("floor", "ceil")),
)

BUILDER_CHOICES = (
    ("edi-basemap-style", "data", (
        ("carto-voyager", "builder.basemap_default"),
        ("satellite-streets", "builder.basemap_satellite_labels"),
        ("satellite", "builder.basemap_satellite"),
        ("open-street-map", "builder.open_street_map"),
        ("carto-positron", "builder.carto_positron"),
        ("carto-positron-nolabels", "builder.basemap_positron_no_labels"),
        ("carto-darkmatter", "builder.carto_darkmatter"),
        ("carto-darkmatter-nolabels", "builder.basemap_darkmatter_no_labels"),
        ("carto-voyager-nolabels", "builder.basemap_voyager_no_labels"),
        ("white-bg", "builder.basemap_empty"),
    )),
    ("edi-station-label-mode", "data", (
        ("from_filenames", "builder.label_filenames"),
        ("from_sitenames", "builder.label_stations"),
        ("no_labels", "builder.label_none"),
    )),
    ("ws-rho-mode-select", "data", (
        ("both", "builder.rho_both"),
        ("rho_xy", "builder.rho_xy"),
        ("rho_yx", "builder.rho_yx"),
        ("rho_eff", "builder.rho_eff"),
    )),
    *((f"{branch}-impedance-mode", "data", tuple((mode, f"builder.impedance_{mode}")
                                                for mode in ("full", "off_diagonal", "none")))
      for branch in ("regular", "dhexa")),
)


REGULAR_LABELS = (
    ("regular-starting-model-title", "children", "builder.starting_model"),
    ("regular-include-magnetic", "label", "regular.include_magnetic"),
    ("ws-vertical-title", "children", "regular.vertical"),
    ("ws-vertical-total-caption", "children", "regular.vertical_total"),
    ("ws-vertical-first", "label", "regular.vertical_first"),
    ("ws-vertical-factor", "label", "regular.vertical_factor"),
    ("ws-vertical-blocks-add", "children", "regular.add_block"),
    ("ws-vertical-blocks-remove", "children", "regular.remove_block"),
    ("ws-vertical-blocks-note", "children", "regular.blocks_reset_warning"),
    ("ws-vertical-depth-caption", "children", "regular.mesh_depth"),
    ("ws-cells-between-title", "children", "regular.cells_between"),
    ("ws-cells-between-points", "label", "regular.cells_between"),
    ("ws-east-grid-title", "children", "regular.east_grid"),
    ("ws-core-cell-size-x", "label", "regular.east_cell"),
    ("ws-core-count-x", "label", "regular.core_cell_count"),
    ("ws-east-core-width-caption", "children", "regular.east_core_width"),
    ("ws-east-margins-title", "children", "regular.east_core_margins"),
    ("ws-margin-n-x", "label", "regular.west_margin"),
    ("ws-margin-s-x", "label", "regular.east_margin"),
    ("ws-east-core-count-caption", "children", "regular.east_core_total"),
    ("ws-east-padding-title", "children", "regular.east_padding"),
    ("ws-east-padding-count-caption", "children", "regular.east_padding_total"),
    ("ws-pad-first-x", "label", "regular.east_padding_first"),
    ("ws-pad-factor-x", "label", "regular.east_padding_factor"),
    ("ws-pad-blocks-x-add", "children", "regular.add_block"),
    ("ws-pad-blocks-x-remove", "children", "regular.remove_block"),
    ("ws-pad-blocks-x-note", "children", "regular.blocks_reset_warning"),
    ("ws-east-padding-width-caption", "children", "regular.east_padding_width"),
    ("ws-north-grid-title", "children", "regular.north_grid"),
    ("ws-core-cell-size-y", "label", "regular.north_cell"),
    ("ws-core-count-y", "label", "regular.core_cell_count"),
    ("ws-north-core-width-caption", "children", "regular.north_core_width"),
    ("ws-north-margins-title", "children", "regular.north_core_margins"),
    ("ws-margin-e-y", "label", "regular.north_margin"),
    ("ws-margin-w-y", "label", "regular.south_margin"),
    ("ws-north-core-count-caption", "children", "regular.north_core_total"),
    ("ws-north-padding-title", "children", "regular.north_padding"),
    ("ws-north-padding-count-caption", "children", "regular.north_padding_total"),
    ("ws-pad-first-y", "label", "regular.north_padding_first"),
    ("ws-pad-factor-y", "label", "regular.north_padding_factor"),
    ("ws-pad-blocks-y-add", "children", "regular.add_block"),
    ("ws-pad-blocks-y-remove", "children", "regular.remove_block"),
    ("ws-pad-blocks-y-note", "children", "regular.blocks_reset_warning"),
    ("ws-north-padding-width-caption", "children", "regular.north_padding_width"),
    ("ws-total-cells-title", "children", "regular.total_cells"),
    ("ws-relief-title", "children", "builder.relief_trace"),
    ("ws-relief-help", "label", "regular.relief_help"),
    ("topography-sampling-mode", "label", "regular.relief_sampling"),
    ("topography-ocean-mode", "label", "regular.ocean_mode"),
    ("topography-ocean-resistivity", "label", "regular.ocean_resistivity"),
    ("ws-ocean-advanced-title", "children", "regular.ocean_advanced"),
    ("topography-ocean-fix-threshold", "label", "regular.ocean_fixed_threshold"),
    ("topography-ocean-station-position", "label", "regular.ocean_station_position"),
    ("topography-air-resistivity", "label", "regular.air_resistivity"),
    ("ws-air-editor-title", "children", "regular.air_editor"),
    ("ws-air-first-cell", "label", "regular.air_first"),
    ("ws-air-first-cell", "description", "regular.air_first_help"),
    ("ws-air-auto-note", "children", "regular.air_auto_note"),
    ("ws-air-blocks-add", "children", "regular.add_block"),
    ("ws-air-blocks-remove", "children", "regular.remove_block"),
    ("ws-cov-title", "children", "regular.cov_settings"),
    ("cov-create-enabled", "label", "regular.cov_enable"),
    ("cov-smoothing-horizontal", "label", "regular.cov_horizontal"),
    ("cov-smoothing-vertical", "label", "regular.cov_vertical"),
    ("cov-smoothing-iterations", "label", "regular.cov_iterations"),
    ("ws-model-export-title", "children", "regular.model_export"),
    ("ws-basename-caption", "children", "regular.export_basename"),
    ("ws-generate-button", "children", "regular.generate_modem"),
    ("ws-femtic-export-title", "children", "regular.femtic_export"),
    ("ws-femtic-export-help", "children", "regular.femtic_export_help"),
    ("femtic-topography-max-points", "label", "regular.femtic_idw_points"),
    ("femtic-topography-max-points", "description", "regular.femtic_idw_points_help"),
    ("femtic-topography-search-radius", "label", "regular.femtic_idw_radius"),
    ("femtic-topography-search-radius", "description", "regular.femtic_idw_radius_help"),
    ("femtic-topography-epsilon", "label", "regular.femtic_idw_epsilon"),
    ("femtic-topography-epsilon", "description", "regular.femtic_idw_epsilon_help"),
    ("femtic-generate-button", "children", "regular.generate_femtic"),
    ("topography-land-taper-north-cells", "label", "regular.taper_north"),
    ("topography-land-taper-south-cells", "label", "regular.taper_south"),
    ("topography-land-taper-east-cells", "label", "regular.taper_east"),
    ("topography-land-taper-west-cells", "label", "regular.taper_west"),
)

REGULAR_CHOICES = (
    ("topography-sampling-mode", "data", (
        ("adaptive", "regular.sampling_adaptive"),
        ("bilinear", "regular.sampling_bilinear"),
    )),
    ("topography-ocean-mode", "data", (
        ("none", "regular.ocean_none"),
        ("sea", "regular.ocean_sea"),
    )),
    ("topography-ocean-station-position", "data", (
        ("surface", "regular.ocean_station_surface"),
        ("seafloor", "regular.ocean_station_bottom"),
    )),
    ("topography-air-resistivity", "data", (
        ("1e8", "regular.air_rho_8"),
        ("1e10", "regular.air_rho_10"),
        ("1e12", "regular.air_rho_12"),
    )),
    ("ws-air-mode", "data", (
        ("fixed", "regular.air_fixed"),
        ("blocks", "regular.air_blocks"),
    )),
)


DHEXA_LABELS = (
    ("dhexa-starting-model-title", "children", "dhexa.starting_model"),
    *((f"dhexa-{stem}", prop, f"regular.{key}") for stem, prop, key in (
        ("vertical-title", "children", "vertical"),
        ("vertical-total-caption", "children", "vertical_total"),
        ("vertical-first", "label", "vertical_first"),
        ("vertical-factor", "label", "vertical_factor"),
        ("vertical-blocks-add", "children", "add_block"),
        ("vertical-blocks-remove", "children", "remove_block"),
        ("vertical-blocks-note", "children", "blocks_reset_warning"),
        ("vertical-depth-caption", "children", "mesh_depth"),
        ("topography-max-points", "label", "femtic_idw_points"),
        ("topography-search-radius", "label", "femtic_idw_radius"),
        ("topography-epsilon", "label", "femtic_idw_epsilon"),
    )),
    *((f"dhexa-{stem}", prop, f"dhexa.{key}") for stem, prop, key in (
        ("show-cuboids", "label", "show_cuboids"),
        ("show-obs-site", "label", "show_obs_plan"),
        ("cuboids-title", "children", "cuboids_title"),
        ("center-x", "label", "center_x"),
        ("center-y", "label", "center_y"),
        ("center-z", "label", "center_z"),
        ("rotation", "label", "rotation"),
        ("add-level", "children", "add_level"),
        ("copy-auto", "children", "copy_plan"),
        ("topography-title", "children", "topography"),
        ("generate-button", "children", "generate"),
    )),
    ("obs-site-heading", "label", "dhexa.show_obs"),
    ("obs-site-enabled", "label", "dhexa.show_obs"),
    ("obs-site-count-caption", "children", "dhexa.stations"),
    ("obs-site-add-level", "children", "dhexa.add_level"),
    ("obs-site-copy-auto", "children", "dhexa.copy_template"),
)

DHEXA_CHOICES = (
    ("dhexa-mode", "data", (("automatic", "dhexa.plan_automatic"), ("manual", "dhexa.plan_manual"))),
    ("obs-site-mode", "data", (("automatic", "dhexa.automatic"), ("custom", "dhexa.custom"))),
)

TEXT_LABELS = (
    PILOT_LABELS + SECTION_LABELS + VISUALIZATION_LABELS + CURVE_TEXT_LABELS
    + NRMS_TEXT_LABELS + CONVERGENCE_TEXT_LABELS + BUILDER_LABELS + REGULAR_LABELS + DHEXA_LABELS
)
CHOICE_LABELS = (
    ("slice-legend-layout", "data", (("vertical", "slice.legend_right"), ("horizontal", "slice.legend_top"))),
    ("pseudo-rms-averaging", "data", (("rms", "pseudo.average_rms"), ("mean", "pseudo.average_mean"))),
    ("profile-direction", "options", (("x", "vis.profile_direction_x"), ("y", "vis.profile_direction_y"))),
    ("vtk-axes-mode", "data", tuple((mode, f"axes_mode_{mode}") for mode in ("legacy", "facing", "native", "off"))),
    ("vtk-facing-view-corner", "data", tuple((corner, f"view_corner_{corner}")
                                           for corner in ("south_west", "south_east", "north_east", "north_west"))),
    ("vtk-axes-line-tone", "data", (("light", "axes_line_tone_light"), ("dark", "axes_line_tone_dark"))),
    ("station-marker-shape", "data", tuple((shape, f"vis.marker.{shape}") for shape in ("sphere", "cube", "cone", "pyramid"))),
    ("vis-load-reset-settings", "data", tuple((scope, f"vis.reset.{scope}") for scope in ("nothing", "limits", "all"))),
    ("vis-file-axis-order", "data", (("north_east", "vis.file_x_north"), ("east_north", "vis.file_x_east"))),
    ("colormap-dropdown", "data", VIS_PALETTE_LABELS),
) + CURVE_CHOICE_LABELS + NRMS_CHOICE_LABELS + CONVERGENCE_CHOICE_LABELS + BUILDER_CHOICES + REGULAR_CHOICES + DHEXA_CHOICES

LABEL_PROPS = (
    tuple((component_id, prop) for component_id, prop, _ in TEXT_LABELS + CHOICE_LABELS)
    + tuple((table_id, "columns") for table_id in DHEXA_TABLE_COLUMNS)
)


def _label_values(locale):
    locale = resolve_locale(locale)
    params = dict(
        width=SLICE_RASTER_DEFAULT_SIZE[0],
        height=SLICE_RASTER_DEFAULT_SIZE[1],
        profile_selection=translate("vis.profile_selection", locale),
        draw_open_path=translate("vis.tool.draw_open_path", locale),
        draw_line=translate("curves.modebar.draw_line", locale),
        slices=translate("tabs.slices", locale),
        pseudo=translate("tabs.pseudo", locale),
    )
    return [translate(key, locale, **params) for _cid, _prop, key in TEXT_LABELS] + [
        [{"label": translate(key, locale), "value": value} for value, key in choices]
        for _cid, _prop, choices in CHOICE_LABELS
    ] + [dhexa_table_columns(table_id, locale) for table_id in DHEXA_TABLE_COLUMNS]


DYNAMIC_TEXT_CONTAINERS = (
    "vis-file-set-panel", "profile-stations-info", "clip-to-core-status",
    "profile-selection-status", "vis-load-status", "profile-heatmap-container",
    "slice-build-note", "export-depth-status", "pseudo-section-container", "pseudo-build-note",
    "observed-curves-section",
    "rms-analysis-message",
    "nlcg-log-section", "misfit-history-section",
    "edi-import-status", "topography-import-status", "dhexa-preview-label",
    "regular-period-total", "dhexa-period-total",
    "ws-slice-xy-title", "ws-slice-xz-title", "ws-slice-yz-title",
    "ws-pad-blocks-x-container", "ws-pad-blocks-y-container", "ws-vertical-blocks-container",
    "ws-air-blocks-container", "ws-total-cells-info", "femtic-total-cells-info",
    "ws-topography-alignment-info", "ws-air-info", "topography-import-stats",
    "ws-generation-status", "femtic-generation-status",
    "dhexa-vertical-blocks-container", "dhexa-plan-validation", "dhexa-plan-summary",
    "obs-site-template-validation", "obs-site-summary", "dhexa-topography-status",
    "dhexa-actual-metrics", "dhexa-generation-status",
)

CLIENT_MESSAGE_KEYS = (
    "vis.png_no_scene", "vis.png_no_plot", "vis.png_failure", "vis.png_saved",
    "slice.fit_flat", "slice.fit_narrow",
)


def localization_hooks() -> dict[str, str]:
    # Lazy descendants must get the translated props in the initial layout.
    startup_labels = {}
    for (component_id, prop), value in zip(LABEL_PROPS, _label_values("en"), strict=True):
        startup_labels.setdefault(component_id, {})[prop] = value
    for prefix in ("", "slice-"):
        for bound, text in zip(("min", "max"), auto_placeholders(None, "en")):
            startup_labels.setdefault(f"{prefix}value-{bound}", {})["placeholder"] = text
    startup_labels["inversion-rms-map-period"] = {"label": translate("period", "en")}
    labels_json = json.dumps(startup_labels).replace("<", "\\u003c")
    containers_json = json.dumps([*DYNAMIC_TEXT_CONTAINERS, "vtk-status-message"])
    direct_graphs = json.dumps(
        NRMS_GRAPH_IDS + CONVERGENCE_GRAPH_IDS + BUILDER_GRAPH_IDS + ("profile-selection-graph",)
    )
    messages = json.dumps({
        locale: {key: labels[key] for key in CLIENT_MESSAGE_KEYS}
        for locale in ACTIVE_LOCALES for labels in (get_labels(locale),)
    }).replace("<", "\\u003c")
    return {
        "layout_post": f"layout => window.mtvisLocalization.prepareLayout(layout, {labels_json}, {direct_graphs}, {messages})",
        "request_post": (
            f"(_payload, response) => window.mtvisLocalization.prepareResponse(response, {containers_json}, {direct_graphs})"
        ),
    }


def register_localization_callbacks(app) -> None:
    app.clientside_callback(
        "() => { window.mtvisLocalization.updateObservedCurves(); "
        "window.mtvisLocalization.updateSectionChrome(); "
        f"window.mtvisLocalization.updateNrmsFigures({json.dumps(NRMS_GRAPH_IDS)}); "
        f"window.mtvisLocalization.updateDirectFigures({json.dumps(CONVERGENCE_GRAPH_IDS + BUILDER_GRAPH_IDS)}); }}",
        Input("ui-language", "value"),
    )
    for prefix in ("vtk", "inversion-rms-map", "inversion-rms-side",
                   "nlcg-log", "misfit-history", "observed-curves"):
        status_id = "vtk-png-export-status" if prefix == "vtk" else f"{prefix}-png-status"
        app.clientside_callback(
            "(source, locale) => window.mtvisLocalization.formatClientMessage(source, locale)",
            Output(status_id, "children"),
            Input(f"{prefix}-png-source", "data"),
            Input("ui-language", "value"),
        )
    period_labels = {
        locale: {kind: translate(key, locale) for kind, key in (("period", "period"), ("decade", "nrms.decade_seconds"))}
        for locale in ("ru", "en")
    }
    app.clientside_callback(
        "(locale, mode) => "
        f"({json.dumps(period_labels)})[locale === 'en' ? 'en' : 'ru'][mode === 'decade' ? 'decade' : 'period']",
        Output("inversion-rms-map-period", "label"),
        Input("ui-language", "value"),
        Input("inversion-rms-map-period-mode", "value"),
    )

    @app.callback(
        Output("vtk-status-message", "children"),
        Input("vtk-status-source", "data"),
        Input("ui-language", "value"),
    )
    def present_vtk_status(source, locale):
        # Untranslated results stay in the Store until presentation in the current locale.
        return localize_bound_children(source, locale)

    @app.callback(
        Output({"type": "vis-dynamic-text", "target": ALL}, "children"),
        Output({"type": "vis-dynamic-text", "target": ALL}, "title"),
        Input("ui-language", "value"),
        Input({"type": "vis-dynamic-text", "target": ALL}, "data-i18n"),
        *[Input(component_id, "children") for component_id in DYNAMIC_TEXT_CONTAINERS],
    )
    def update_visualization_dynamic_text(locale, bindings, *_arrivals):
        # Missing bindings keep their ALL slot.
        texts, titles = [], []
        for binding in bindings or []:
            value = None
            if isinstance(binding, str):
                try:
                    value = json.loads(binding)
                except json.JSONDecodeError:
                    pass
            if not isinstance(value, dict) or value.get("text") is None:
                texts.append(no_update)
                titles.append(no_update)
                continue
            texts.append(render_message(value["text"], locale))
            titles.append(render_message(value.get("title"), locale) or "")
        return texts, titles

    # Graphs are absent until built: update them only when a figure is available.
    @app.callback(
        Input("ui-language", "value"),
        Input("pseudo-section-container", "children"),
        State("pseudo-section-graph", "figure", allow_optional=True),
    )
    def update_pseudo_figure_text(locale, children, current_figure):
        # Container arrivals include late builds and station-only text patches.
        if "pseudo-section-container.children" in ctx.triggered_prop_ids:
            props = children.get("props", {}) if isinstance(children, dict) else {}
            if props.get("id") == "pseudo-section-graph":
                current_figure = props.get("figure")
            else:
                current_figure = next((item.get("props", {}).get("figure")
                                       for item in props.get("children", [])
                                       if isinstance(item, dict)
                                       and item.get("props", {}).get("id") == "pseudo-section-graph"), None)
        patch = slice_text_patch(current_figure, locale)
        if patch is not no_update:
            set_props("pseudo-section-graph", {"figure": patch})

    @app.callback(
        Input("ui-language", "value"),
        Input("profile-heatmap-container", "children"),
        State("profile-heatmap-graph", "figure", allow_optional=True),
    )
    def update_slice_figure_text(locale, children, current_figure):
        # A late build result must use the current language, not its request's.
        if "profile-heatmap-container.children" in ctx.triggered_prop_ids:
            graph = ((children or {}).get("props", {}).get("children") or []) if isinstance(children, dict) else []
            current_figure = next((item.get("props", {}).get("figure") for item in graph
                                   if isinstance(item, dict) and item.get("props", {}).get("id") == "profile-heatmap-graph"), None)
        patch = slice_text_patch(current_figure, locale)
        if patch is not no_update:
            set_props("profile-heatmap-graph", {"figure": patch})

    @app.callback(
        [Output(component_id, prop) for component_id, prop in LABEL_PROPS],
        Input("ui-language", "value"),
    )
    def update_labels(locale):
        return _label_values(locale)
