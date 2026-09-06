import base64
import logging
from types import SimpleNamespace

import numpy as np

from mtvis import io_parsers
from mtvis.app_runtime import AppRuntime
from mtvis.mt_data_structures import MTDataset, StationData


def _payload_from_text(text: str) -> str:
    encoded = base64.b64encode(text.encode("utf-8")).decode("ascii")
    return f"data:text/plain;base64,{encoded}"


def test_read_uploaded_modem_batch_preserves_wave_sign_metadata():
    runtime = AppRuntime(
        logger=logging.getLogger("test-app-runtime"),
        io_parsers_module=io_parsers,
        sections_plotting_module=SimpleNamespace(),
        vtk_render_module=SimpleNamespace(),
        labels={},
        jet_colormap=None,
        rdbl_colormap=None,
    )

    content = "\n".join(
        [
            "# synthetic",
            "> Full_Impedance",
            "> exp(-i\\omega t)",
            "> [mV/km]/[nT]",
            "> 0.000000 0.000000 0.00",
            "> 1 1",
            "> 0",
            "> 0",
            "# Period(s) Code GG_Lat GG_Lon X(m) Y(m) Z(m) Component Real Imag Error",
            "1.0 ST01 0 0 100 200 0 ZXY 1.0 0.0 0.1",
        ]
    )

    dataset, imported_count, skipped = runtime.read_uploaded_modem_batch(
        _payload_from_text(content),
        "inline.dat",
    )

    assert imported_count == 1
    assert skipped == []
    assert len(dataset.stations) == 1
    assert dataset.metadata["wave_sign_impedance"] == "-"


def test_profile_station_info_prefers_observed_station_count():
    runtime = AppRuntime(
        logger=logging.getLogger("test-app-runtime"),
        io_parsers_module=io_parsers,
        sections_plotting_module=SimpleNamespace(),
        vtk_render_module=SimpleNamespace(),
        labels={},
        jet_colormap=None,
        rdbl_colormap=None,
    )
    runtime.model_data = MTDataset(
        stations=[
            StationData(name=f"FEM{i}", lat=0.0, lon=0.0, x=float(i), y=0.0, z=0.0)
            for i in range(1, 7)
        ]
    )
    runtime.obs_data = MTDataset(
        stations=[
            StationData(name=f"FEM{i}", lat=0.0, lon=0.0, x=float(i), y=0.0, z=0.0)
            for i in range(1, 19)
        ]
    )

    assert runtime.get_profile_station_info_text() == "ℹ Профиль: 18 станций"


def test_refresh_visualization_cache_state_accepts_unstructured_grid():
    dataset = SimpleNamespace(IsA=lambda _name: False)
    runtime = AppRuntime(
        logger=logging.getLogger("test-app-runtime"),
        io_parsers_module=io_parsers,
        sections_plotting_module=SimpleNamespace(),
        vtk_render_module=SimpleNamespace(
            get_scalar_field_names=lambda _dataset: [("Cell", "resistivity")],
            extract_clean_resistivity_values=lambda _dataset: [100.0],
            get_unstructured_horizontal_edges=lambda _dataset: (
                np.array([0.0, 1.0, 2.0, 3.0]),
                np.array([0.0, 1.0, 2.0]),
            ),
            get_unstructured_vertical_edges=lambda _dataset: np.array([0.0, 1.0, 2.0]),
        ),
        labels={},
        jet_colormap=None,
        rdbl_colormap=None,
    )
    runtime.cache_dataset = dataset

    runtime.refresh_visualization_cache_state()

    assert (runtime.max_x, runtime.max_y, runtime.max_z) == (3, 2, 2)
    assert runtime.field_options[-1]["value"] == "Cell:resistivity"


def test_profile_heatmap_wrapper_forwards_display_options():
    captured = {}
    sections = SimpleNamespace(
        configure_runtime=lambda **_kwargs: None,
        create_profile_heatmap_plotly=lambda **kwargs: captured.update(kwargs),
    )
    runtime = AppRuntime(
        logger=logging.getLogger("test-app-runtime"),
        io_parsers_module=io_parsers,
        sections_plotting_module=sections,
        vtk_render_module=SimpleNamespace(),
        labels={},
        jet_colormap=None,
        rdbl_colormap=None,
    )

    viewport = {"xaxis.range[0]": 1.0}
    runtime.create_profile_heatmap_plotly(hide_air_cells=True, viewport=viewport)

    assert captured["hide_air_cells"] is True
    assert captured["viewport"] is viewport
