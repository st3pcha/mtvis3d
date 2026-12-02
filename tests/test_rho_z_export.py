import base64
import logging

import dash
import numpy as np
import pytest
import vtk
from vtk.util.numpy_support import numpy_to_vtk

from mtvis import sections_plotting
from mtvis.callbacks.analysis_callbacks import register_analysis_callbacks
from mtvis.layout.slice_tab_layout import build_slice_tab_layout
from mtvis.mt_data_structures import MTDataset, StationData


def _grid():
    grid = vtk.vtkRectilinearGrid()
    grid.SetDimensions(3, 3, 4)
    grid.SetXCoordinates(numpy_to_vtk(np.array([0.0, 1.0, 2.0])))
    grid.SetYCoordinates(numpy_to_vtk(np.array([0.0, 1.0, 2.0])))
    grid.SetZCoordinates(numpy_to_vtk(np.array([0.0, 1.0, 3.0, 6.0])))
    values = numpy_to_vtk(np.arange(1.0, 13.0), deep=True)
    values.SetName("resistivity")
    grid.GetCellData().SetScalars(values)
    return grid


def _station(name, x, y):
    return StationData(name=name, lat=0.0, lon=0.0, x=x, y=y, z=0.0)


def test_export_returns_column_under_station(monkeypatch):
    monkeypatch.setattr(sections_plotting, "cache_dataset", _grid())

    text, message = sections_plotting.export_vertical_profile_at_station(_station("A", 1.5, 0.5))

    rows = [line.split("\t") for line in text.strip().splitlines()[1:]]
    # Cell (x=1, y=0) of every layer: values 2, 6, 10 (x fastest, then y, then z).
    assert [float(rho) for rho, _ in rows] == [2.0, 2.0, 6.0, 6.0, 10.0, 10.0]
    assert [float(z) for _, z in rows] == [0.0, 1.0, 1.0, 3.0, 3.0, 6.0]
    assert "A" in message


def test_export_reports_unsupported_grid(monkeypatch):
    monkeypatch.setattr(sections_plotting, "cache_dataset", vtk.vtkUnstructuredGrid())
    text, message = sections_plotting.export_vertical_profile_at_station(_station("A", 0, 0))
    assert text is None
    assert "прямоугольной сетки" in message


def _callbacks(state):
    app = dash.Dash(__name__)
    register_analysis_callbacks(
        app=app,
        logger=logging.getLogger(__name__),
        get_runtime_state=lambda: state,
        get_custom_color_map=None,
        create_profile_heatmap_plotly=None,
        estimate_profile_heatmap_max_depth=None,
        create_multiple_pseudo_sections_plotly=None,
        create_obs_curves_sections_plotly=None,
        create_inversion_rms_plotly=None,
        parse_modular_nlcg_log=None,
        parse_femtic_cnv=None,
        create_nlcg_log_figure=None,
        decode_uploaded_text=None,
        export_vertical_profile_at_station=sections_plotting.export_vertical_profile_at_station,
    )
    return {
        entry["callback"].__wrapped__.__name__: entry["callback"].__wrapped__
        for entry in app.callback_map.values()
        if "callback" in entry  # clientside callbacks have no Python function
    }


def test_rho_z_callbacks_list_stations_and_download_selected_one(monkeypatch):
    monkeypatch.setattr(sections_plotting, "cache_dataset", _grid())
    obs = MTDataset(stations=[_station("A", 0.5, 0.5), _station("B 2", 1.5, 1.5)])
    callbacks = _callbacks({"model_data": None, "obs_data": obs})

    options, value = callbacks["populate_export_depth_stations"](None, None, None)
    assert [option["value"] for option in options] == ["A", "B 2"]
    assert value == "A"
    assert callbacks["populate_export_depth_stations"](None, None, "B 2")[1] == "B 2"

    download, status = callbacks["export_depth_profile_callback"](1, "B 2")
    assert download["filename"] == "Rho(Z)_B_2.txt"
    content = download["content"]
    if download.get("base64"):
        content = base64.b64decode(content).decode("utf-8")
    # Cell (x=1, y=1) of the top layer is value 4.
    assert content.splitlines()[1].startswith("4.000000\t")
    labels = status.to_plotly_json()["props"]["data-i18n-presentation"]
    assert labels["ru"][0] == "Rho(Z) под пунктом МТЗ B 2: ячейка (1.500, 1.500) км, 3 слоя"
    assert labels["en"][0] == "Rho(Z) beneath MT site B 2: cell (1.500, 1.500) km, 3 layers"


def test_rho_z_callback_explains_missing_stations():
    callbacks = _callbacks({"model_data": None, "obs_data": None})
    assert callbacks["populate_export_depth_stations"](None, None, None) == ([], None)
    download, status = callbacks["export_depth_profile_callback"](1, None)
    assert download is dash.no_update
    labels = status.to_plotly_json()["props"]["data-i18n-presentation"]
    assert "пункт МТЗ" in labels["ru"][0]
    assert "MT site" in labels["en"][0]


def test_slice_tab_has_station_select_and_download():
    layout = build_slice_tab_layout([1.0, 100.0])
    text = str(layout)
    for component_id in ("export-depth-station", "export-depth-res", "export-depth-download"):
        assert component_id in text
    assert "станицей" not in text


def test_2d_slice_station_markers_are_named_mt_sites():
    import plotly.graph_objects as go

    fig = go.Figure()
    sections_plotting._add_profile_station_markers(
        fig,
        heatmap_data=np.ones((2, 2)),
        x_cell_edges=np.array([0.0, 1.0, 2.0]),
        y_cell_edges=np.array([0.0, 1.0, 2.0]),
        station_distances=np.array([0.5]),
        ordered_profile_stations=[_station("A", 0.5, 0.0)],
    )
    assert fig.data[0].name == "Пункты МТЗ"
