import logging
from types import SimpleNamespace

import numpy as np

from mtvis.app_runtime import AppRuntime
from mtvis.femtic_station_metadata import StationNames


def test_clear_loaded_state_removes_all_dataset_references():
    synced = {}
    runtime = AppRuntime(
        logger=logging.getLogger("test-app-runtime-clear"),
        io_parsers_module=SimpleNamespace(),
        sections_plotting_module=SimpleNamespace(
            configure_runtime=lambda **values: synced.update(sections=values)
        ),
        vtk_render_module=SimpleNamespace(
            configure_visualization_runtime=lambda **values: synced.update(vtk=values)
        ),
        labels={},
        jet_colormap=None,
        rdbl_colormap=None,
    )
    runtime.cache_dataset = object()
    runtime.model_data = object()
    runtime.obs_data = object()
    runtime.file_loaded = True
    runtime.loaded_grid_name = "model.rho"
    runtime.loaded_model_dat_name = "model.dat"
    runtime.loaded_obs_dat_name = "obs.dat"

    generation_before = runtime.generation
    runtime.clear_loaded_state()

    assert runtime.generation == generation_before + 1
    assert runtime.get_runtime_state() == {
        "cache_dataset": None,
        "model_data": None,
        "obs_data": None,
        "station_metadata": None,
        "station_metadata_error": None,
        "station_names": StationNames(),
        "station_labels_revision": 1,
        "file_loaded": False,
        "error_message": None,
        "loaded_grid_name": None,
        "loaded_model_dat_name": None,
        "loaded_obs_dat_name": None,
        "data_version": {"generation": generation_before + 1, "grid": 0, "obs": 0, "mod": 0},
        "file_info": {"grid": None, "obs": None, "mod": None},
        "data_from_other_grid": [],
        # Monotonic: the first model after a clear counts as another size.
        "grid_size_version": 0,
    }
    assert runtime.field_options == []
    assert (runtime.max_x, runtime.max_y, runtime.max_z) == (0, 0, 0)
    np.testing.assert_array_equal(runtime.clean_values, [1.0, 10000.0])
    assert synced["vtk"]["cache_dataset_value"] is None
    assert synced["sections"]["cache_dataset_value"] is None
    assert synced["sections"]["model_data_value"] is None
    assert synced["sections"]["obs_data_value"] is None
