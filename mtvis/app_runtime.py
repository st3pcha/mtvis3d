from __future__ import annotations

import base64
from typing import Any, Dict, List

import numpy as np

from mtvis.mt_data_structures import MTDataset


class AppRuntime:
    def __init__(
        self,
        *,
        logger,
        io_parsers_module,
        sections_plotting_module,
        vtk_render_module,
        labels,
        jet_colormap,
        rdbl_colormap,
    ) -> None:
        self.logger = logger
        self.io_parsers = io_parsers_module
        self.sections_plotting = sections_plotting_module
        self.vtk_render = vtk_render_module

        self.labels = labels
        self.jet_colormap = jet_colormap
        self.rdbl_colormap = rdbl_colormap

        self.cache_dataset = None
        self.model_data = None
        self.obs_data = None
        self.inversion_proc = None

        self.field_options: List[Dict[str, str]] = []
        self.clean_values = np.array([1.0, 10000.0], dtype=float)
        self.max_x = 0
        self.max_y = 0
        self.max_z = 0

        self.file_loaded = False
        self.error_message = "Загрузите модель ModEM (.rho, .ws) или FEMTIC (.vtk)."
        self.loaded_grid_name = None
        self.loaded_model_dat_name = None
        self.loaded_obs_dat_name = None

        self.refresh_visualization_cache_state()

    @staticmethod
    def ceil_to_one_significant_digit(x):
        if x == 0:
            return 0
        power = np.floor(np.log10(abs(x)))
        factor = 10**power
        shifted = x / factor
        if x > 0:
            return np.ceil(shifted) * factor
        return np.floor(shifted) * factor

    @staticmethod
    def generate_controlled_minor_ticks(periods):
        min_period = np.min(periods)
        max_period = np.max(periods)

        min_log = np.floor(np.log10(min_period))
        max_log = np.ceil(np.log10(max_period))

        minor_ticks = []
        for power in range(int(min_log), int(max_log) + 1):
            base = 10**power
            for mult in [2, 5]:
                tick_val = mult * base
                if min_period <= tick_val <= max_period:
                    minor_ticks.append(tick_val)
        return sorted(minor_ticks)

    def decode_uploaded_text(self, uploaded_content: str) -> str:
        if "," not in uploaded_content:
            raise ValueError("Invalid upload payload")
        _, encoded_payload = uploaded_content.split(",", 1)
        decoded_bytes = base64.b64decode(encoded_payload)
        return decoded_bytes.decode("utf-8", errors="ignore")

    def read_uploaded_edi_batch(
        self,
        uploaded_contents: Any,
        uploaded_filenames: Any,
    ) -> tuple[MTDataset, int, list[str]]:
        if not uploaded_contents:
            return MTDataset(), 0, ["нет payload"]

        if not isinstance(uploaded_contents, list):
            uploaded_contents = [uploaded_contents]
        if not isinstance(uploaded_filenames, list):
            uploaded_filenames = [uploaded_filenames]

        merged_dataset = MTDataset()
        imported_count = 0
        skipped: list[str] = []

        for idx, content_item in enumerate(uploaded_contents):
            file_name = (
                uploaded_filenames[idx]
                if idx < len(uploaded_filenames) and uploaded_filenames[idx]
                else f"uploaded_{idx + 1}.edi"
            )
            try:
                if not isinstance(content_item, str) or "," not in content_item:
                    skipped.append(f"{file_name}: некорректный payload")
                    continue

                text_content = self.decode_uploaded_text(content_item)
                single_dataset = self.io_parsers.read_edi_content(
                    text_content,
                    source_name=file_name,
                )
                if single_dataset.stations:
                    merged_dataset.stations.extend(single_dataset.stations)
                    imported_count += 1
                else:
                    skipped.append(f"{file_name}: нет читаемых станций")
            except Exception as error:
                self.logger.exception("Ошибка импорта EDI файла %s: %s", file_name, error)
                skipped.append(f"{file_name}: {error}")

        def _station_sort_key(station) -> float:
            try:
                return float(station.x)
            except (TypeError, ValueError):
                return 0.0

        merged_dataset.stations.sort(key=_station_sort_key)
        return merged_dataset, imported_count, skipped

    def read_uploaded_modem_batch(
        self,
        uploaded_contents: Any,
        uploaded_filenames: Any,
    ) -> tuple[MTDataset, int, list[str]]:
        if not uploaded_contents:
            return MTDataset(), 0, ["нет payload"]

        if not isinstance(uploaded_contents, list):
            uploaded_contents = [uploaded_contents]
        if not isinstance(uploaded_filenames, list):
            uploaded_filenames = [uploaded_filenames]

        merged_dataset = MTDataset()
        imported_count = 0
        skipped: list[str] = []

        for idx, content_item in enumerate(uploaded_contents):
            file_name = (
                uploaded_filenames[idx]
                if idx < len(uploaded_filenames) and uploaded_filenames[idx]
                else f"uploaded_{idx + 1}.dat"
            )
            try:
                if not isinstance(content_item, str) or "," not in content_item:
                    skipped.append(f"{file_name}: некорректный payload")
                    continue

                text_content = self.decode_uploaded_text(content_item)
                single_dataset = self.io_parsers.read_modem_content(
                    text_content,
                    source_name=file_name,
                    units="m",
                )
                if single_dataset.stations:
                    merged_dataset.stations.extend(single_dataset.stations)
                    if single_dataset.metadata:
                        if not merged_dataset.metadata:
                            merged_dataset.metadata.update(single_dataset.metadata)
                        else:
                            for key, value in single_dataset.metadata.items():
                                merged_dataset.metadata.setdefault(key, value)
                    imported_count += 1
                else:
                    skipped.append(f"{file_name}: нет читаемых станций")
            except Exception as error:
                self.logger.exception("Ошибка импорта ModEM .dat файла %s: %s", file_name, error)
                skipped.append(f"{file_name}: {error}")

        def _station_sort_key(station) -> float:
            try:
                return float(station.x)
            except (TypeError, ValueError):
                return 0.0

        merged_dataset.stations.sort(key=_station_sort_key)
        return merged_dataset, imported_count, skipped

    def _sync_vtk_render_runtime(self) -> None:
        self.vtk_render.configure_visualization_runtime(
            cache_dataset_value=self.cache_dataset,
            logger_obj=self.logger,
        )

    def create_vtk_visualization(
        self,
        dataset,
        field_name="resistivity",
        data_type="Point",
        show_edges=True,
        show_axes=True,
        hide_air_cells=False,
        colormap="jet",
        invert_colors=False,
        clip_x_start=0,
        clip_x_end=0,
        clip_y_start=0,
        clip_y_end=0,
        clip_z_start=0,
        clip_z_end=0,
        use_profile=False,
        extend_direction="y",
        invert_cut=False,
        show_stations=True,
        station_coords=None,
        profile_points=None,
        color_range=None,
        station_marker_shape="pyramid",
        station_marker_size_percent=0.6,
        station_marker_color="#4b5563",
        **kwargs,
    ):
        self._sync_vtk_render_runtime()
        return self.vtk_render.create_vtk_visualization(
            dataset=dataset,
            field_name=field_name,
            data_type=data_type,
            show_edges=show_edges,
            show_axes=show_axes,
            hide_air_cells=hide_air_cells,
            colormap=colormap,
            invert_colors=invert_colors,
            clip_x_start=clip_x_start,
            clip_x_end=clip_x_end,
            clip_y_start=clip_y_start,
            clip_y_end=clip_y_end,
            clip_z_start=clip_z_start,
            clip_z_end=clip_z_end,
            use_profile=use_profile,
            extend_direction=extend_direction,
            invert_cut=invert_cut,
            show_stations=show_stations,
            station_coords=station_coords,
            profile_points=profile_points,
            color_range=color_range,
            station_marker_shape=station_marker_shape,
            station_marker_size_percent=station_marker_size_percent,
            station_marker_color=station_marker_color,
            **kwargs,
        )

    def _sync_sections_plotting_runtime(self) -> None:
        self.sections_plotting.configure_runtime(
            cache_dataset_value=self.cache_dataset,
            model_data_value=self.model_data,
            obs_data_value=self.obs_data,
            labels=self.labels,
            jet_colormap=self.jet_colormap,
            rdbl_colormap=self.rdbl_colormap,
            logger_obj=self.logger,
            ceil_to_one_significant_digit_fn=self.ceil_to_one_significant_digit,
            generate_controlled_minor_ticks_fn=self.generate_controlled_minor_ticks,
        )

    def create_profile_heatmap_plotly(
        self,
        sample_distance=None,
        max_depth_auto=True,
        max_depth=None,
        color_range=None,
        colorscale=None,
        active_profile=None,
        hide_air_cells=False,
        equal_axis_scale=True,
        viewport=None,
        raster_size=None,
        font_size=None,
        font_family=None,
        legend_layout=None,
        station_size=None,
        show_direction=True,
        direction_left=None,
        direction_right=None,
        colorbar_length=None,
        vertical_exaggeration=1.0,
        section_height=None,
    ):
        self._sync_sections_plotting_runtime()
        return self.sections_plotting.create_profile_heatmap_plotly(
            sample_distance=sample_distance,
            max_depth_auto=max_depth_auto,
            max_depth=max_depth,
            color_range=color_range,
            colorscale=colorscale,
            active_profile=active_profile,
            hide_air_cells=hide_air_cells,
            equal_axis_scale=equal_axis_scale,
            viewport=viewport,
            raster_size=raster_size,
            font_size=font_size,
            font_family=font_family,
            legend_layout=legend_layout,
            station_size=station_size,
            show_direction=show_direction,
            direction_left=direction_left,
            direction_right=direction_right,
            colorbar_length=colorbar_length,
            vertical_exaggeration=vertical_exaggeration,
            section_height=section_height,
        )

    def estimate_profile_heatmap_max_depth(self):
        self._sync_sections_plotting_runtime()
        return self.sections_plotting.estimate_profile_heatmap_max_depth()

    def create_multiple_pseudo_sections_plotly(
        self,
        model_data,
        obs_data,
        params_list,
        color_ranges,
        rms_data=None,
        active_profile=None,
        **direction_options,
    ):
        self._sync_sections_plotting_runtime()
        return self.sections_plotting.create_multiple_pseudo_sections_plotly(
            model_data=model_data,
            obs_data=obs_data,
            params_list=params_list,
            color_ranges=color_ranges,
            rms_data=rms_data,
            active_profile=active_profile,
            **direction_options,
        )

    def create_obs_curves_sections_plotly(self, obs_data, n_columns: int = 1, **kwargs):
        self._sync_sections_plotting_runtime()
        return self.sections_plotting.create_obs_curves_sections_plotly(
            obs_data=obs_data,
            n_columns=n_columns,
            **kwargs,
        )

    def create_inversion_rms_plotly(self, obs_data, model_data, **kwargs):
        self._sync_sections_plotting_runtime()
        return self.sections_plotting.create_inversion_rms_plotly(
            obs_data=obs_data,
            model_data=model_data,
            **kwargs,
        )

    def create_nlcg_log_figure(self, iterations, **kwargs):
        self._sync_sections_plotting_runtime()
        return self.sections_plotting.create_nlcg_log_figure(iterations, **kwargs)

    def export_vertical_profile_at_station(self, station, step_format=True):
        self._sync_sections_plotting_runtime()
        return self.sections_plotting.export_vertical_profile_at_station(
            station=station,
            step_format=step_format,
        )

    def refresh_visualization_cache_state(self):
        if self.cache_dataset is None:
            self.field_options = []
            self.max_x = self.max_y = self.max_z = 0
            self.clean_values = np.array([1.0, 10000.0], dtype=float)
            return

        if self.cache_dataset.IsA("vtkRectilinearGrid"):
            dims = self.cache_dataset.GetDimensions()
            self.max_x, self.max_y, self.max_z = dims[0] - 1, dims[1] - 1, dims[2] - 1
        else:
            x_edges, y_edges = self.vtk_render.get_unstructured_horizontal_edges(
                self.cache_dataset
            )
            vertical_edges = self.vtk_render.get_unstructured_vertical_edges(
                self.cache_dataset
            )
            self.max_x = max(int(x_edges.size) - 1, 0)
            self.max_y = max(int(y_edges.size) - 1, 0)
            self.max_z = max(int(vertical_edges.size) - 1, 0)

        field_names = self.vtk_render.get_scalar_field_names(self.cache_dataset)
        self.field_options = [{"label": "Без цветового кодирования", "value": ""}]
        for data_type, field_name in field_names:
            self.field_options.append(
                {
                    "label": f"{field_name} ({data_type})",
                    "value": f"{data_type}:{field_name}",
                }
            )

        self.clean_values = self.vtk_render.extract_clean_resistivity_values(
            self.cache_dataset
        )

    def get_profile_station_info_text(self) -> str:
        station_data = (
            self.obs_data
            if self.obs_data is not None and self.obs_data.stations
            else self.model_data
        )
        if station_data is None or not station_data.stations:
            return "Пункты МТЗ не загружены"
        return f"Пунктов МТЗ: {len(station_data.stations)}"

    def get_runtime_state(self) -> Dict[str, Any]:
        return {
            "cache_dataset": self.cache_dataset,
            "model_data": self.model_data,
            "obs_data": self.obs_data,
            "inversion_proc": self.inversion_proc,
            "file_loaded": self.file_loaded,
            "error_message": self.error_message,
            "loaded_grid_name": self.loaded_grid_name,
            "loaded_model_dat_name": self.loaded_model_dat_name,
            "loaded_obs_dat_name": self.loaded_obs_dat_name,
        }

    def clear_loaded_state(self) -> None:
        self.cache_dataset = None
        self.model_data = None
        self.obs_data = None
        self.inversion_proc = None
        self.file_loaded = False
        self.error_message = None
        self.loaded_grid_name = None
        self.loaded_model_dat_name = None
        self.loaded_obs_dat_name = None
        self.refresh_visualization_cache_state()
        self._sync_vtk_render_runtime()
        self._sync_sections_plotting_runtime()

    def set_runtime_state(self, **updates) -> None:
        for key, value in updates.items():
            if key == "cache_dataset":
                self.cache_dataset = value
            elif key == "model_data":
                self.model_data = value
            elif key == "obs_data":
                self.obs_data = value
            elif key == "inversion_proc":
                self.inversion_proc = value
            elif key == "file_loaded":
                self.file_loaded = value
            elif key == "error_message":
                self.error_message = value
            elif key == "loaded_grid_name":
                self.loaded_grid_name = value
            elif key == "loaded_model_dat_name":
                self.loaded_model_dat_name = value
            elif key == "loaded_obs_dat_name":
                self.loaded_obs_dat_name = value

    def get_visualization_meta(
        self,
    ) -> tuple[list[dict[str, str]], int, int, int, np.ndarray]:
        return (
            self.field_options,
            self.max_x,
            self.max_y,
            self.max_z,
            self.clean_values,
        )
