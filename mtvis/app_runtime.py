from __future__ import annotations

import base64
import threading
from typing import Any, Dict, List, NamedTuple

import numpy as np

from mtvis.femtic_csv_loader import with_coordinates_by_name
from mtvis.femtic_station_metadata import StationMetadata, StationNames
from mtvis.i18n import message_text
from mtvis.loaded_file_set import DATA_SLOTS, grid_size_signature, same_grid_size
from mtvis.mt_data_structures import MTDataset

# Loaded-data slots: attribute holding the data and attribute holding its file name.
LOAD_SLOT_ATTRS = {
    "grid": ("cache_dataset", "loaded_grid_name"),
    "obs": ("obs_data", "loaded_obs_dat_name"),
    "mod": ("model_data", "loaded_model_dat_name"),
}


class LoadTicket(NamedTuple):
    """Taken when a load starts; decides at commit whether its result is still wanted."""

    generation: int
    seq: int


# «При загрузке модели удалять наблюденные и модельные данные».
REMOVE_DATA_NEVER = "never"
REMOVE_DATA_IF_OTHER_SIZE = "other_size"
REMOVE_DATA_ALWAYS = "always"


class CommitResult(NamedTuple):
    committed: set[str]
    # Data slots emptied by the model load (remove_data option).
    removed: list[str]
    # A model was committed and has another size than the previous one (or is the first).
    grid_resized: bool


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
        self.station_metadata = None
        self.station_metadata_error = None
        self._station_metadata_seq = 0
        self.station_names = StationNames()
        self.station_labels_revision = 0

        # Loads parse in parallel; commits and state reads go through this lock.
        self._state_lock = threading.Lock()
        # Incremented by a clear: loads started before it are discarded.
        self.generation = 0
        self._load_seq = 0
        # Start sequence number of the load that produced each slot's current data.
        self.slot_load_seq = {slot: 0 for slot in LOAD_SLOT_ATTRS}
        # File-set panel: per-slot file description, grid size signatures.
        self.slot_file_info = {slot: None for slot in LOAD_SLOT_ATTRS}
        self._grid_signature = None
        # Signature of the grid each data slot belongs to (see commit_loaded_slots).
        self._data_grid_signature = {slot: None for slot in DATA_SLOTS}
        self.data_from_other_grid: list[str] = []
        # Counts models of another size than the previous one: grid-dependent
        # settings (clipping, camera, axis ticks, 2D max depth) follow it.
        self.grid_size_version = 0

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
            raise ValueError(message_text("builder.upload_payload", source_locale="en"))
        _, encoded_payload = uploaded_content.split(",", 1)
        decoded_bytes = base64.b64decode(encoded_payload)
        return decoded_bytes.decode("utf-8", errors="ignore")

    def read_uploaded_edi_batch(
        self,
        uploaded_contents: Any,
        uploaded_filenames: Any,
    ) -> tuple[MTDataset, int, list[str]]:
        if not uploaded_contents:
            return MTDataset(), 0, [message_text("builder.upload_no_payload")]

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
                    skipped.append(message_text("builder.file_invalid_payload", filename=file_name))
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
                    skipped.append(message_text("builder.file_no_stations", filename=file_name))
            except Exception as error:
                self.logger.exception("Ошибка импорта EDI файла %s: %s", file_name, error)
                skipped.append(message_text("builder.file_error", filename=file_name, error=error))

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
            return MTDataset(), 0, [message_text("builder.upload_no_payload")]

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
                    skipped.append(message_text("builder.file_invalid_payload", filename=file_name))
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
                    skipped.append(message_text("builder.file_no_stations", filename=file_name))
            except Exception as error:
                self.logger.exception("Ошибка импорта ModEM .dat файла %s: %s", file_name, error)
                skipped.append(message_text("builder.file_error", filename=file_name, error=error))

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
            station_names=self.station_names,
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
        with self._state_lock:
            return {
                "cache_dataset": self.cache_dataset,
                "model_data": self.model_data,
                "obs_data": self.obs_data,
                "station_metadata": self.station_metadata,
                "station_metadata_error": self.station_metadata_error,
                "station_names": self.station_names,
                "station_labels_revision": self.station_labels_revision,
                "file_loaded": self.file_loaded,
                "error_message": self.error_message,
                "loaded_grid_name": self.loaded_grid_name,
                "loaded_model_dat_name": self.loaded_model_dat_name,
                "loaded_obs_dat_name": self.loaded_obs_dat_name,
                "data_version": self._data_version(),
                "file_info": dict(self.slot_file_info),
                "data_from_other_grid": list(self.data_from_other_grid),
                "grid_size_version": self.grid_size_version,
            }

    def _data_version(self) -> Dict[str, int]:
        # Slot stamps change exactly when a slot is committed, so they serve as counters.
        return {"generation": self.generation, **self.slot_load_seq}

    def clear_loaded_state(self) -> None:
        with self._state_lock:
            self.generation += 1
            self.cache_dataset = None
            self.model_data = None
            self.obs_data = None
            self.station_metadata = None
            self.station_metadata_error = None
            self.station_names = StationNames()
            self.station_labels_revision += 1
            self.file_loaded = False
            self.error_message = None
            self.loaded_grid_name = None
            self.loaded_model_dat_name = None
            self.loaded_obs_dat_name = None
            self.slot_file_info = {slot: None for slot in LOAD_SLOT_ATTRS}
            self._grid_signature = None
            self._data_grid_signature = {slot: None for slot in DATA_SLOTS}
            self.data_from_other_grid = []
            self.refresh_visualization_cache_state()
            self._sync_vtk_render_runtime()
            self._sync_sections_plotting_runtime()

    def begin_load(self) -> LoadTicket:
        with self._state_lock:
            self._load_seq += 1
            return LoadTicket(self.generation, self._load_seq)

    def commit_loaded_slots(
        self,
        ticket: LoadTicket,
        loaded: Dict[str, tuple[Any, str]],
        file_info: Dict[str, dict] | None = None,
        remove_data: str = REMOVE_DATA_NEVER,
        station_metadata: StationMetadata | None = None,
        station_metadata_error: str | None = None,
    ) -> CommitResult:
        """Write only the loaded slots (``{slot: (data, file_name)}``) into the current state.

        A slot is skipped when a clear happened after ``ticket`` was taken or when a
        later-started load already filled it. ``file_info`` (``{slot: dict}``) describes
        the files for the file-set panel. ``remove_data`` applies to a committed model:
        obs/mod loaded before this load started are removed (timing rule), data loaded
        while it was parsing belong to the new model.
        """
        with self._state_lock:
            if ticket.generation != self.generation:
                return CommitResult(set(), [], False)
            committed = {
                slot for slot in loaded if ticket.seq > self.slot_load_seq[slot]
            }
            grid_resized = False
            removed: list[str] = []
            if "grid" in committed:
                previous = self._grid_signature
                new_signature = grid_size_signature(loaded["grid"][0])
                grid_resized = previous is None or not same_grid_size(previous, new_signature)
                if grid_resized:
                    self.grid_size_version += 1
                # First model of a session: nothing to compare, nothing removed.
                if previous is not None and (
                    remove_data == REMOVE_DATA_ALWAYS
                    or (remove_data == REMOVE_DATA_IF_OTHER_SIZE and grid_resized)
                ):
                    removed = self._remove_data_loaded_before(ticket, committed)
            for slot in committed:
                data_attr, name_attr = LOAD_SLOT_ATTRS[slot]
                data, file_name = loaded[slot]
                setattr(self, data_attr, data)
                setattr(self, name_attr, file_name)
                self.slot_load_seq[slot] = ticket.seq
                self.slot_file_info[slot] = (file_info or {}).get(slot)
            if "obs" in committed or "obs" in removed:
                self.station_metadata = station_metadata if "obs" in committed else None
                self.station_metadata_error = station_metadata_error if "obs" in committed else None
                self._station_metadata_seq = ticket.seq
            self._update_data_grid_signatures(ticket, committed)

            # FEMTIC CSV sites have no coordinates of their own: re-derive them from
            # the current obs into a new dataset (readers keep a consistent old one).
            if (
                (committed | set(removed)) & {"obs", "mod"}
                and self.model_data is not None
                and self.model_data.metadata.get("source_format") == "FEMTIC_result_csv"
            ):
                self.model_data = with_coordinates_by_name(self.model_data, self.obs_data)
            if (committed | set(removed)) & {"obs", "mod"}:
                self.station_names = StationNames.from_datasets(
                    self.obs_data, self.model_data,
                    f"{self.generation}:{self.slot_load_seq['obs']}",
                ).with_metadata(self.station_metadata)
                self.station_labels_revision += 1
            if "grid" in committed:
                self.file_loaded = self.cache_dataset is not None
                self.error_message = None
                self.refresh_visualization_cache_state()
            return CommitResult(committed, removed, grid_resized)

    def commit_station_metadata(
        self, ticket: LoadTicket, observed: MTDataset | None,
        metadata: StationMetadata | None, error: str | None = None,
    ) -> bool:
        """Bind a CSV result to the exact observation load it was validated against."""
        with self._state_lock:
            if (ticket.generation != self.generation or observed is not self.obs_data
                    or ticket.seq <= self._station_metadata_seq
                    or ticket.seq < self.slot_load_seq["obs"]):
                return False
            self.station_metadata = metadata
            self.station_metadata_error = error
            self._station_metadata_seq = ticket.seq
            self.station_names = self.station_names.with_metadata(metadata)
            self.station_labels_revision += 1
            return True

    def _remove_data_loaded_before(self, ticket: LoadTicket, committed: set[str]) -> list[str]:
        """Empty obs/mod slots filled before ``ticket``; call under ``_state_lock``."""
        removed = []
        for slot in DATA_SLOTS:
            data_attr, name_attr = LOAD_SLOT_ATTRS[slot]
            if (
                slot in committed
                or getattr(self, data_attr) is None
                or self.slot_load_seq[slot] > ticket.seq
            ):
                continue
            setattr(self, data_attr, None)
            setattr(self, name_attr, None)
            self.slot_file_info[slot] = None
            self._data_grid_signature[slot] = None
            # Changes the slot counter and refuses loads of this slot started earlier.
            self.slot_load_seq[slot] = ticket.seq
            removed.append(slot)
        return removed

    def _update_data_grid_signatures(self, ticket: LoadTicket, committed: set[str]) -> None:
        """Track which grid obs/mod belong to; call under ``_state_lock``.

        Data belong to the grid that was current when they were committed. A new grid
        also takes over data loaded while it was parsing (timing rule) and data loaded
        before any grid (first model of a session).
        """
        if "grid" in committed:
            self._grid_signature = grid_size_signature(self.cache_dataset)
            for slot in DATA_SLOTS:
                if slot not in committed and (
                    self._data_grid_signature[slot] is None
                    or self.slot_load_seq[slot] > ticket.seq
                ):
                    self._data_grid_signature[slot] = self._grid_signature
        for slot in committed & set(DATA_SLOTS):
            self._data_grid_signature[slot] = self._grid_signature

        current = self._grid_signature
        self.data_from_other_grid = [
            slot
            for slot in DATA_SLOTS
            if getattr(self, LOAD_SLOT_ATTRS[slot][0]) is not None
            and current is not None
            and self._data_grid_signature[slot] is not None
            and not same_grid_size(self._data_grid_signature[slot], current)
        ]

    def get_visualization_meta(
        self,
    ) -> tuple[list[dict[str, str]], int, int, int, np.ndarray]:
        with self._state_lock:
            return (
                self.field_options,
                self.max_x,
                self.max_y,
                self.max_z,
                self.clean_values,
            )
