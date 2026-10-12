import base64
import logging

import numpy as np
import pyvista as pv

from mtvis import io_parsers, sections_plotting, vtk_render
from mtvis.app_runtime import AppRuntime
from mtvis.callbacks.visualization_callbacks import _upload_size_bytes
from mtvis.loaded_file_set import (
    build_file_set_panel,
    file_set_warnings,
    grid_size_signature,
    same_grid_size,
)
from mtvis.mt_data_structures import FrequencyData, MTDataset, StationData


def _grid(x_edges=(0.0, 1.0, 2.0), y_edges=(0.0, 1.0), z_edges=(0.0, 1.0)):
    return pv.RectilinearGrid(
        np.asarray(x_edges, dtype=float),
        np.asarray(y_edges, dtype=float),
        np.asarray(z_edges, dtype=float),
    )


def _station(name, x, y, periods=(1.0, 10.0)):
    return StationData(
        name=name,
        lat=0.0,
        lon=0.0,
        x=x,
        y=y,
        z=0.0,
        frequencies=[FrequencyData(period=period) for period in periods],
    )


def _dataset(*stations, femtic_csv=False):
    metadata = {"source_format": "FEMTIC_result_csv"} if femtic_csv else {}
    return MTDataset(stations=list(stations), metadata=metadata)


def _info(*names, axis_order="north_east", folder=None):
    return {
        "names": list(names),
        "folder": folder,
        "size_bytes": 2_621_440,
        "modified": 1_759_660_920.0,
        "axis_order": axis_order,
    }


def _state(grid=None, obs=None, mod=None, file_info=None, data_from_other_grid=()):
    return {
        "cache_dataset": grid,
        "obs_data": obs,
        "model_data": mod,
        "file_info": file_info or {},
        "data_from_other_grid": list(data_from_other_grid),
    }


def _texts(component):
    if isinstance(component, str):
        return [component]
    if isinstance(component, (list, tuple)):
        return [text for child in component for text in _texts(child)]
    return _texts(getattr(component, "children", None) or [])


def test_same_grid_size_rectilinear_and_unstructured():
    base = grid_size_signature(_grid())
    assert same_grid_size(base, grid_size_signature(_grid(x_edges=(0.0, 1.0 + 1e-7, 2.0))))
    assert not same_grid_size(base, grid_size_signature(_grid(x_edges=(0.0, 1.5, 2.0))))
    assert not same_grid_size(base, grid_size_signature(_grid(x_edges=(0.0, 1.0, 2.0, 3.0))))

    cells = grid_size_signature(_grid().cast_to_unstructured_grid())
    assert cells["kind"] == "cells"
    assert not same_grid_size(base, cells)
    assert same_grid_size(cells, grid_size_signature(_grid().cast_to_unstructured_grid()))
    assert not same_grid_size(
        cells, grid_size_signature(_grid(x_edges=(0.0, 1.0, 3.0)).cast_to_unstructured_grid())
    )


def _runtime():
    return AppRuntime(
        logger=logging.getLogger("test-loaded-file-set"),
        io_parsers_module=io_parsers,
        sections_plotting_module=sections_plotting,
        vtk_render_module=vtk_render,
        labels={},
        jet_colormap=None,
        rdbl_colormap=None,
    )


def _commit(runtime, slot, data, ticket=None):
    return runtime.commit_loaded_slots(
        ticket or runtime.begin_load(), {slot: (data, f"{slot}.file")}, {slot: _info("x")}
    )


def test_data_kept_from_grid_of_other_size_is_reported():
    runtime = _runtime()
    _commit(runtime, "obs", _dataset(_station("A", 0.5, 0.5)))  # before any model
    _commit(runtime, "grid", _grid())
    assert runtime.get_runtime_state()["data_from_other_grid"] == []

    _commit(runtime, "mod", _dataset(_station("A", 0.5, 0.5)))
    _commit(runtime, "grid", _grid(x_edges=(0.0, 1.0, 2.0)))  # same size
    assert runtime.get_runtime_state()["data_from_other_grid"] == []

    _commit(runtime, "grid", _grid(x_edges=(0.0, 5.0, 9.0)))
    state = runtime.get_runtime_state()
    assert state["data_from_other_grid"] == ["obs", "mod"]
    assert state["file_info"]["grid"]["names"] == ["x"]
    assert "Наблюденные и модельные данные остались от модели другого размера" in (
        file_set_warnings(state)
    )

    _commit(runtime, "obs", _dataset(_station("A", 0.5, 0.5)))
    assert runtime.get_runtime_state()["data_from_other_grid"] == ["mod"]


def test_data_loaded_while_model_parses_belong_to_the_new_model():
    runtime = _runtime()
    _commit(runtime, "grid", _grid())
    _commit(runtime, "mod", _dataset(_station("A", 0.5, 0.5)))

    grid_ticket = runtime.begin_load()
    _commit(runtime, "obs", _dataset(_station("A", 0.5, 0.5)))
    _commit(runtime, "grid", _grid(x_edges=(0.0, 5.0, 9.0)), ticket=grid_ticket)
    assert runtime.get_runtime_state()["data_from_other_grid"] == ["mod"]

    runtime.clear_loaded_state()
    state = runtime.get_runtime_state()
    assert state["data_from_other_grid"] == []
    assert state["file_info"] == {"grid": None, "obs": None, "mod": None}


def test_warnings_for_mixed_files():
    obs = _dataset(
        _station("A", 0.5, 0.5, periods=(1.0, 10.0, 100.0)),
        _station("B", 1.5, 0.5, periods=(1.0, 10.0, 100.0)),
        _station("C", 7.0, 7.0, periods=(1.0, 10.0, 100.0)),
    )
    mod = _dataset(
        _station("A", 0.5, 0.5, periods=(1.0, 10.0)),
        _station("B", 1.5, 0.5, periods=(1.0, 10.0)),
    )
    state = _state(
        grid=_grid(),
        obs=obs,
        mod=mod,
        file_info={
            "grid": _info("result_0_iter11.vtk"),
            "obs": _info("observe.dat", axis_order="east_north"),
            "mod": _info("result_0_iter12.csv", "result_1_iter12.csv", axis_order=None),
        },
    )
    assert file_set_warnings(state) == [
        "Вне модели (по горизонтали): 1 из 3 пунктов наблюденных данных",
        "По координатам совпадают 2 пункта из 2 модельных и 3 наблюденных",
        "Периоды наблюденных и модельных данных различаются: 3 и 2, общих 2",
        "Направление оси X различается: модель — север, наблюденные данные — восток",
        "Номера итераций в именах файлов различаются: модель — iter11, модельные данные — iter12",
    ]


def test_matching_files_give_no_warnings():
    obs = _dataset(_station("A", 0.5, 0.5), _station("B", 1.5, 0.5))
    mod = _dataset(_station("A", 0.5, 0.5), _station("B", 1.5, 0.5, periods=(1.0005, 10.0)))
    state = _state(
        grid=_grid(),
        obs=obs,
        mod=mod,
        file_info={
            "grid": _info("Modular_NLCG_012.rho"),
            "obs": _info("data.dat"),
            "mod": _info("Modular_NLCG_012.dat"),
        },
    )
    assert file_set_warnings(state) == []


def test_modem_iteration_numbers_and_station_count_wording():
    obs = _dataset(*(_station(f"S{i}", 0.5, 0.1 * i) for i in range(21)))
    mod = _dataset(*(_station(f"S{i}", 0.5, 0.1 * i) for i in range(20)), _station("X", 1.9, 0.9))
    state = _state(
        obs=obs,
        mod=mod,
        file_info={"grid": _info("Modular_NLCG_012.rho"), "mod": _info("Modular_NLCG_020.dat")},
    )
    assert file_set_warnings(state) == [
        "По координатам совпадают 20 из 21 пункта",
        "Номера итераций в именах файлов различаются: "
        "модель — NLCG_012, модельные данные — NLCG_020",
    ]


def test_femtic_csv_sites_without_coordinates():
    csv = _dataset(_station("A", 0.5, 0.5), _station("Z", np.nan, np.nan), femtic_csv=True)
    assert file_set_warnings(_state(grid=_grid(), mod=csv)) == [
        "Модельные данные FEMTIC без координат: загрузите наблюденные данные (observe.dat)"
    ]
    obs = _dataset(_station("A", 0.5, 0.5))
    assert file_set_warnings(_state(grid=_grid(), obs=obs, mod=csv))[-1] == (
        "Модельные данные FEMTIC: у 1 из 2 пунктов нет координат "
        "(нет таких имен в наблюденных данных)"
    )


def test_panel_rows():
    empty = _texts(build_file_set_panel(None))
    assert " — не загружена" in empty and empty.count(" — не загружены") == 2

    state = _state(
        grid=_grid(),
        obs=_dataset(_station("A", 0.5, 0.5)),
        mod=_dataset(_station("A", 0.5, 0.5), femtic_csv=True),
        file_info={
            "grid": _info("model.rho", folder=r"E:\run\v2"),
            "obs": _info("observe.dat"),
            "mod": _info("a.csv", "b.csv", "c.csv", "d.csv", axis_order=None),
        },
    )
    texts = _texts(build_file_set_panel(state))
    assert "model.rho" in texts and r"E:\run\v2" in texts
    assert "2 ячейки · сетка 2×1×1" in texts
    assert "2,5\u00a0МБ · оси: X — север" in texts
    assert "1 пункт · 2 периода" in texts
    assert "a.csv, b.csv, c.csv и еще 1" in texts
    assert "FEMTIC CSV, 4 файла · 1 пункт · 2 периода" in texts
    assert texts.count("2,5\u00a0МБ") == 1


def test_unstructured_grid_details():
    texts = _texts(
        build_file_set_panel(
            _state(grid=_grid().cast_to_unstructured_grid(), file_info={"grid": _info("m.vtk")})
        )
    )
    assert "2 ячейки · гексаэдры, 12 узлов" in texts


def test_upload_size_bytes_matches_decoded_length():
    for size in range(6):
        payload = "data:text/plain;base64," + base64.b64encode(b"x" * size).decode("ascii")
        assert _upload_size_bytes(payload) == size
