import base64
import logging
import json
import threading

import dash
import numpy as np
import pyvista as pv
from dash import html

from mtvis import io_parsers, sections_plotting, vtk_render
from mtvis.app_runtime import (
    REMOVE_DATA_ALWAYS,
    REMOVE_DATA_IF_OTHER_SIZE,
    REMOVE_DATA_NEVER,
    AppRuntime,
)
from mtvis.callbacks.analysis_callbacks import _values_kept_by_identity
from mtvis.callbacks.visualization_callbacks import (
    LoadStatusBatch,
    _data_removal_status,
    _profile_lost_by_new_data,
    _should_refit_vtk_camera,
    register_visualization_callbacks,
)
from mtvis.mt_data_structures import MTDataset, StationData
from mtvis.i18n import render_message


def _load_status_text(response):
    child = response["vis-load-status"]["children"]["props"]["children"]
    if child == "":
        return ""
    return render_message(json.loads(child["props"]["data-i18n"])["text"], "ru")

RHO_TEXT = "\n".join(
    [
        "# test rho",
        "2 1 1 0 LOGE",
        "1000 2000",
        "3000",
        "4000",
        "",
        f"{np.log(10.0):.12g} {np.log(100.0):.12g}",
        "",
        "-500 -600 0",
    ]
)

OBS_TEXT = "\n".join(
    [
        "# synthetic",
        "> Full_Impedance",
        "> exp(-i\\omega t)",
        "> [mV/km]/[nT]",
        "> 0.000000 0.000000 0.00",
        "> 1 2",
        "> 0",
        "> 0",
        "# Period(s) Code GG_Lat GG_Lon X(m) Y(m) Z(m) Component Real Imag Error",
        "1.0 ST01 0 0 100 200 0 ZXY 1.0 0.0 0.1",
        "1.0 ST02 0 0 300 400 0 ZXY 1.0 0.0 0.1",
    ]
)


def _runtime():
    return AppRuntime(
        logger=logging.getLogger("test-visualization-loading"),
        io_parsers_module=io_parsers,
        sections_plotting_module=sections_plotting,
        vtk_render_module=vtk_render,
        labels={},
        jet_colormap=None,
        rdbl_colormap=None,
    )


def test_commit_writes_only_loaded_slot_of_overlapping_loads():
    runtime = _runtime()
    grid_ticket = runtime.begin_load()
    obs_ticket = runtime.begin_load()
    obs = io_parsers.read_modem_content(OBS_TEXT, source_name="obs.dat", units="km")

    assert runtime.commit_loaded_slots(obs_ticket, {"obs": (obs, "obs.dat")}).committed == {"obs"}
    grid = io_parsers.load_rho_content(RHO_TEXT, source_name="model.rho")
    result = runtime.commit_loaded_slots(grid_ticket, {"grid": (grid, "model.rho")})
    assert result.committed == {"grid"}

    state = runtime.get_runtime_state()
    assert state["cache_dataset"] is grid
    assert state["obs_data"] is obs
    assert state["loaded_obs_dat_name"] == "obs.dat"
    assert (runtime.max_x, runtime.max_y, runtime.max_z) == (1, 2, 1)


def test_load_started_before_clear_is_discarded():
    runtime = _runtime()
    ticket = runtime.begin_load()
    runtime.clear_loaded_state()

    grid = io_parsers.load_rho_content(RHO_TEXT, source_name="model.rho")
    assert runtime.commit_loaded_slots(ticket, {"grid": (grid, "model.rho")}).committed == set()
    assert runtime.get_runtime_state()["cache_dataset"] is None


def test_later_started_load_of_same_slot_wins():
    runtime = _runtime()
    older = runtime.begin_load()
    newer = runtime.begin_load()
    first = io_parsers.read_modem_content(OBS_TEXT, source_name="a.dat", units="km")
    second = io_parsers.read_modem_content(OBS_TEXT, source_name="b.dat", units="km")

    assert runtime.commit_loaded_slots(newer, {"obs": (second, "b.dat")}).committed == {"obs"}
    assert runtime.commit_loaded_slots(older, {"obs": (first, "a.dat")}).committed == set()
    assert runtime.get_runtime_state()["obs_data"] is second


def test_data_version_counts_slot_commits_and_clears():
    runtime = _runtime()
    assert runtime.get_runtime_state()["data_version"] == {
        "generation": 0, "grid": 0, "obs": 0, "mod": 0,
    }
    grid_ticket = runtime.begin_load()
    obs_ticket = runtime.begin_load()
    obs = io_parsers.read_modem_content(OBS_TEXT, source_name="obs.dat", units="km")
    runtime.commit_loaded_slots(obs_ticket, {"obs": (obs, "obs.dat")})
    after_obs = runtime.get_runtime_state()["data_version"]
    assert after_obs["obs"] > 0 and after_obs["grid"] == 0

    grid = io_parsers.load_rho_content(RHO_TEXT, source_name="model.rho")
    runtime.commit_loaded_slots(grid_ticket, {"grid": (grid, "model.rho")})
    after_grid = runtime.get_runtime_state()["data_version"]
    assert after_grid["grid"] > 0 and after_grid["obs"] == after_obs["obs"]

    runtime.clear_loaded_state()
    assert runtime.get_runtime_state()["data_version"]["generation"] == 1


def _station(name, x, y):
    return StationData(name=name, lat=0.0, lon=0.0, x=x, y=y, z=0.0)


def test_femtic_csv_coordinates_follow_current_obs_without_stale_values():
    runtime = _runtime()
    csv_data = MTDataset(
        stations=[_station("FEM1", 0.0, 0.0), _station("FEM2", 0.0, 0.0)],
        metadata={"source_format": "FEMTIC_result_csv"},
    )
    obs_a = MTDataset(stations=[_station("FEM1", 1.0, 2.0), _station("FEM2", 3.0, 4.0)])
    obs_b = MTDataset(stations=[_station("FEM1", 5.0, 6.0)])

    runtime.commit_loaded_slots(runtime.begin_load(), {"mod": (csv_data, "result.csv")})
    unmatched = runtime.get_runtime_state()["model_data"]
    assert all(np.isnan(st.x) and np.isnan(st.y) for st in unmatched.stations)

    runtime.commit_loaded_slots(runtime.begin_load(), {"obs": (obs_a, "a.dat")})
    with_a = runtime.get_runtime_state()["model_data"]
    assert [(st.x, st.y) for st in with_a.stations] == [(1.0, 2.0), (3.0, 4.0)]

    runtime.commit_loaded_slots(runtime.begin_load(), {"obs": (obs_b, "b.dat")})
    with_b = runtime.get_runtime_state()["model_data"]
    assert [st.name for st in with_b.stations] == ["FEM1", "FEM2"]
    assert (with_b.stations[0].x, with_b.stations[0].y) == (5.0, 6.0)
    assert np.isnan(with_b.stations[1].x) and np.isnan(with_b.stations[1].y)
    # Readers holding the previous dataset keep its coordinates.
    assert [(st.x, st.y) for st in with_a.stations] == [(1.0, 2.0), (3.0, 4.0)]
    assert runtime.get_runtime_state()["loaded_model_dat_name"] == "result.csv"


def _payload(text):
    return "data:text/plain;base64," + base64.b64encode(text.encode("utf-8")).decode("ascii")


class _LoadApp:
    """Dash app with the real load callback; the grid parser blocks until released."""

    def __init__(self):
        self.runtime = _runtime()
        self.grid_started = threading.Event()
        self.release_grid = threading.Event()

        def blocking_load_rho_content(*args, **kwargs):
            self.grid_started.set()
            assert self.release_grid.wait(10)
            return io_parsers.load_rho_content(*args, **kwargs)

        self.app = dash.Dash(__name__)
        self.app.layout = html.Div()
        register_visualization_callbacks(
            app=self.app,
            logger=logging.getLogger("test-visualization-loading"),
            coord_units="km",
            get_runtime_state=self.runtime.get_runtime_state,
            clear_loaded_state=self.runtime.clear_loaded_state,
            begin_load=self.runtime.begin_load,
            commit_loaded_slots=self.runtime.commit_loaded_slots,
            commit_station_metadata=self.runtime.commit_station_metadata,
            get_visualization_meta=self.runtime.get_visualization_meta,
            get_profile_station_info_text=self.runtime.get_profile_station_info_text,
            decode_uploaded_text=self.runtime.decode_uploaded_text,
            load_ws_content=io_parsers.load_ws_content,
            load_rho_content=blocking_load_rho_content,
            read_modem_content=io_parsers.read_modem_content,
            create_vtk_visualization=self._record_vtk_call,
        )
        self.vtk_calls = []

    def _record_vtk_call(self, dataset, **kwargs):
        self.vtk_calls.append(kwargs)
        return self.runtime.create_vtk_visualization(dataset, **kwargs)

    def upload(self, upload_id, text, filename, extra_values=None):
        values = {
            (upload_id, "contents"): _payload(text),
            (upload_id, "filename"): filename,
            ("vis-file-axis-order", "value"): "north_east",
            **(extra_values or {}),
        }
        return self.call("loaded-grid-size-version.data", values, f"{upload_id}.contents")

    def call(self, output_marker, values, changed_prop):
        """POST one callback: output key contains ``output_marker``, input ``changed_prop``."""
        component_id, prop = changed_prop.split(".", 1)
        output_key, spec = next(
            (key, spec)
            for key, spec in self.app.callback_map.items()
            if output_marker in key
            and {"id": component_id, "property": prop} in spec["inputs"]
        )

        def with_values(items):
            return [
                {**item, "value": values.get((item["id"], item["property"]))}
                for item in items
            ]

        outputs = []
        for part in output_key.strip(".").split("..."):
            component_id, prop = part.split(".", 1)
            outputs.append({"id": component_id, "property": prop})
        body = {
            "output": output_key,
            "outputs": outputs if isinstance(spec["output"], list) else outputs[0],
            "inputs": with_values(spec["inputs"]),
            "state": with_values(spec["state"]),
            "changedPropIds": [changed_prop],
        }
        return self.app.server.test_client().post("/_dash-update-component", json=body)


def test_callback_dependencies_have_unique_outputs():
    load_app = _LoadApp()
    response = load_app.app.server.test_client().get("/_dash-dependencies")

    assert response.status_code == 200
    outputs = [spec["output"] for spec in response.get_json()]
    assert len(outputs) == len(set(outputs))
    assert sum("station-labels-version.data" in output for output in outputs) == 1


def _start_grid_upload(load_app):
    responses = []
    thread = threading.Thread(
        target=lambda: responses.append(
            load_app.upload("vis-grid-upload", RHO_TEXT, "model.rho")
        )
    )
    thread.start()
    assert load_app.grid_started.wait(10)
    return thread, responses


def test_obs_uploaded_while_grid_parses_survives_grid_commit():
    load_app = _LoadApp()
    thread, responses = _start_grid_upload(load_app)

    obs_response = load_app.upload("vis-obs-dat-upload", OBS_TEXT, "observe.dat")
    assert obs_response.status_code == 200
    load_app.release_grid.set()
    thread.join(10)

    assert responses[0].status_code == 200
    state = load_app.runtime.get_runtime_state()
    assert state["cache_dataset"] is not None
    assert state["loaded_grid_name"] == "model.rho"
    assert state["obs_data"] is not None
    assert state["loaded_obs_dat_name"] == "observe.dat"

    obs_version = obs_response.get_json()["response"]["loaded-data-version"]["data"]
    grid_version = responses[0].get_json()["response"]["loaded-data-version"]["data"]
    assert obs_version["grid"] == 0 and obs_version["obs"] > 0
    assert grid_version == state["data_version"]
    assert grid_version["grid"] > 0 and grid_version["obs"] == obs_version["obs"]

    # The grid response describes both files in the file-set panel; no "Обновлено" status.
    grid_response = responses[0].get_json()["response"]
    panel_text = str(grid_response["vis-file-set-panel"]["children"])
    assert "model.rho" in panel_text and "observe.dat" in panel_text
    assert grid_response["vis-load-status"]["children"]["props"]["children"] == ""


def test_grid_upload_started_before_clear_is_discarded():
    load_app = _LoadApp()
    thread, responses = _start_grid_upload(load_app)

    load_app.runtime.clear_loaded_state()
    load_app.release_grid.set()
    thread.join(10)

    assert responses[0].status_code == 204
    assert load_app.runtime.get_runtime_state()["cache_dataset"] is None


# --- Stage 4: «При загрузке модели удалять наблюденные и модельные данные» -------

def _grid(x_edges=(0.0, 1.0, 2.0)):
    return pv.RectilinearGrid(
        np.asarray(x_edges, dtype=float), np.array([0.0, 1.0]), np.array([0.0, 1.0])
    )


def _commit(runtime, slot, data, ticket=None, remove_data=REMOVE_DATA_IF_OTHER_SIZE):
    return runtime.commit_loaded_slots(
        ticket or runtime.begin_load(), {slot: (data, f"{slot}.file")}, remove_data=remove_data
    )


def _obs(*names_xy):
    return MTDataset(stations=[_station(name, x, y) for name, x, y in names_xy])


def test_remove_data_only_for_model_of_other_size():
    runtime = _runtime()
    _commit(runtime, "obs", _obs(("A", 0.5, 0.5)))
    first = _commit(runtime, "grid", _grid())
    assert first.removed == [] and first.grid_resized  # first model: nothing to compare

    _commit(runtime, "mod", _obs(("A", 0.5, 0.5)))
    same = _commit(runtime, "grid", _grid(x_edges=(0.0, 1.0, 2.0)))
    assert same.removed == [] and not same.grid_resized
    version_before = runtime.get_runtime_state()["data_version"]

    other = _commit(runtime, "grid", _grid(x_edges=(0.0, 5.0, 9.0)))
    assert other.removed == ["obs", "mod"] and other.grid_resized
    state = runtime.get_runtime_state()
    assert state["obs_data"] is None and state["model_data"] is None
    assert state["loaded_obs_dat_name"] is None
    assert state["file_info"]["obs"] is None and state["file_info"]["mod"] is None
    assert state["data_from_other_grid"] == []
    # Dependent views see the removal through the version counters.
    assert state["data_version"]["obs"] != version_before["obs"]
    assert state["data_version"]["mod"] != version_before["mod"]


def test_remove_data_never_and_always():
    runtime = _runtime()
    _commit(runtime, "grid", _grid())
    _commit(runtime, "obs", _obs(("A", 0.5, 0.5)))
    kept = _commit(runtime, "grid", _grid(x_edges=(0.0, 5.0, 9.0)), remove_data=REMOVE_DATA_NEVER)
    assert kept.removed == [] and kept.grid_resized
    assert runtime.get_runtime_state()["data_from_other_grid"] == ["obs"]

    removed = _commit(
        runtime, "grid", _grid(x_edges=(0.0, 5.0, 9.0)), remove_data=REMOVE_DATA_ALWAYS
    )
    assert removed.removed == ["obs"] and not removed.grid_resized
    assert runtime.get_runtime_state()["obs_data"] is None


def test_remove_data_keeps_data_loaded_while_model_parses():
    runtime = _runtime()
    _commit(runtime, "grid", _grid())
    _commit(runtime, "mod", _obs(("A", 0.5, 0.5)))

    grid_ticket = runtime.begin_load()
    fresh_mod = _obs(("B", 0.5, 0.5))
    _commit(runtime, "mod", fresh_mod)  # loaded while the model parses
    result = _commit(runtime, "grid", _grid(x_edges=(0.0, 5.0, 9.0)), ticket=grid_ticket)

    assert result.removed == []
    assert runtime.get_runtime_state()["model_data"] is fresh_mod

    # Data loaded before the model load are removed, and a load of that slot
    # started before the model is refused when it finishes later.
    runtime = _runtime()
    _commit(runtime, "grid", _grid())
    _commit(runtime, "obs", _obs(("A", 0.5, 0.5)))
    stale_obs_ticket = runtime.begin_load()
    result = _commit(runtime, "grid", _grid(x_edges=(0.0, 5.0, 9.0)))
    assert result.removed == ["obs"]
    late = _commit(runtime, "obs", _obs(("A", 0.5, 0.5)), ticket=stale_obs_ticket)
    assert late.committed == set()
    assert runtime.get_runtime_state()["obs_data"] is None


def test_data_removal_status_texts():
    assert _data_removal_status(["obs", "mod"], REMOVE_DATA_IF_OTHER_SIZE, False, False) == [
        "Наблюденные и модельные данные удалены: модель другого размера"
    ]
    assert _data_removal_status(["mod"], REMOVE_DATA_ALWAYS, True, True) == [
        "Модельные данные удалены при загрузке модели",
        "файлы сходимости удалены",
        "профиль удален",
    ]
    assert _data_removal_status(["obs"], REMOVE_DATA_IF_OTHER_SIZE, False, False) == [
        "Наблюденные данные удалены: модель другого размера"
    ]


def test_profile_lost_only_when_new_data_leave_its_corridor():
    profile = {
        "points": [{"x": 0.0, "y": 0.0}, {"x": 10.0, "y": 0.0}],
        "corridor_width_km": 2.0,
    }
    same_project = _obs(("A", 1.0, 0.5), ("B", 5.0, -0.5), ("C", 9.0, 30.0))
    other_project = _obs(("X", 1.0, 50.0), ("Y", 5.0, 0.2))
    assert not _profile_lost_by_new_data(profile, [same_project])
    assert _profile_lost_by_new_data(profile, [other_project])
    assert _profile_lost_by_new_data(profile, [same_project, other_project])
    assert not _profile_lost_by_new_data({"points": [], "corridor_width_km": 2.0}, [other_project])


RHO_OTHER_SIZE_TEXT = RHO_TEXT.replace("1000 2000", "1000 5000")
PROFILE_ON_OBS = {
    "points": [{"x": 0.0, "y": 0.0}, {"x": 1.0, "y": 1.0}],
    "corridor_width_km": 5.0,
}


def test_model_of_other_size_removes_data_profile_and_log_in_load_response():
    load_app = _LoadApp()
    load_app.release_grid.set()
    load_app.upload("vis-grid-upload", RHO_TEXT, "model.rho")
    load_app.upload("vis-obs-dat-upload", OBS_TEXT, "observe.dat")

    extra = {
        ("vis-load-remove-data", "value"): REMOVE_DATA_IF_OTHER_SIZE,
        ("active-profile-store", "data"): PROFILE_ON_OBS,
        ("nlcg-log-upload", "filename"): ["run.log"],
    }
    same = load_app.upload("vis-grid-upload", RHO_TEXT, "model_iter2.rho", extra)
    response = same.get_json()["response"]
    assert "active-profile-store" not in response and "nlcg-log-upload" not in response
    assert load_app.runtime.get_runtime_state()["obs_data"] is not None

    other = load_app.upload("vis-grid-upload", RHO_OTHER_SIZE_TEXT, "other.rho", extra)
    response = other.get_json()["response"]
    assert load_app.runtime.get_runtime_state()["obs_data"] is None
    assert response["active-profile-store"]["data"]["points"] == []
    assert response["nlcg-log-upload"] == {"contents": None, "filename": None}
    assert _load_status_text(response) == (
        "Наблюденные данные удалены: модель другого размера; "
        "файлы сходимости удалены; профиль удален"
    )


def test_obs_of_other_project_removes_profile():
    load_app = _LoadApp()
    extra = {("active-profile-store", "data"): PROFILE_ON_OBS}
    near = load_app.upload("vis-obs-dat-upload", OBS_TEXT, "observe.dat", extra)
    assert "active-profile-store" not in near.get_json()["response"]

    far_text = OBS_TEXT.replace(" 100 200 0 ", " 90000 90000 0 ").replace(
        " 300 400 0 ", " 95000 95000 0 "
    )
    far = load_app.upload("vis-obs-dat-upload", far_text, "observe.dat", extra)
    response = far.get_json()["response"]
    assert response["active-profile-store"]["data"]["points"] == []
    assert _load_status_text(response) == (
        "Профиль удален: в его коридоре меньше 2 пунктов новых данных"
    )


# --- Stage 4: grid-dependent settings (group A) -----------------------------------

def test_grid_dependent_settings_reset_only_for_model_of_other_size():
    load_app = _LoadApp()
    load_app.release_grid.set()
    first = load_app.upload("vis-grid-upload", RHO_TEXT, "model.rho").get_json()["response"]
    assert first["loaded-grid-size-version"]["data"] == 1
    assert first["clip-x-start"]["value"] == 0
    first_auto_range = first["color-auto-range"]["data"]
    assert first_auto_range[0] < first_auto_range[1]
    assert "color-range-slider" not in first

    keep = {("vis-load-remove-data", "value"): REMOVE_DATA_NEVER}
    obs = load_app.upload("vis-obs-dat-upload", OBS_TEXT, "observe.dat", keep)
    obs = obs.get_json()["response"]
    assert "loaded-grid-size-version" not in obs and "clip-x-start" not in obs
    assert "color-auto-range" not in obs

    same = load_app.upload("vis-grid-upload", RHO_TEXT, "model2.rho", keep).get_json()["response"]
    assert "loaded-grid-size-version" not in same
    assert "clip-x-start" not in same and "color-range-slider" not in same
    # Every model load sends its auto range; typed 3D limits are not outputs here.
    assert same["color-auto-range"]["data"] == first_auto_range
    assert "value-min" not in same
    # Display preferences are no longer outputs of the load callback.
    assert "edges-checkbox" not in same and "use-profile-cut" not in same

    other = load_app.upload("vis-grid-upload", RHO_OTHER_SIZE_TEXT, "other.rho", keep)
    other = other.get_json()["response"]
    assert other["loaded-grid-size-version"]["data"] == 2
    assert other["clip-x-start"]["value"] == 0


def test_camera_refits_only_for_grid_size_change():
    assert not _should_refit_vtk_camera({"loaded-data-version.data"})
    assert _should_refit_vtk_camera({"loaded-data-version.data", "loaded-grid-size-version.data"})


def test_curves_station_selection_kept_by_original_identity():
    old = {"0": "A", "1": "B"}
    new = {"0": "B", "1": "C"}
    assert _values_kept_by_identity(old, ["1"], new) == ["0"]
    assert _values_kept_by_identity(old, ["0"], new) == []
    assert _values_kept_by_identity(None, [None], new) == []


def test_model_load_requests_settings_reset_and_obs_load_does_not():
    load_app = _LoadApp()
    load_app.release_grid.set()
    reset_limits = {("vis-load-reset-settings", "value"): "limits"}
    obs = load_app.upload("vis-obs-dat-upload", OBS_TEXT, "observe.dat", reset_limits)
    assert "settings-reset-request" not in obs.get_json()["response"]

    grid = load_app.upload("vis-grid-upload", RHO_TEXT, "model.rho", reset_limits)
    response = grid.get_json()["response"]
    assert response["settings-reset-request"]["data"]["scope"] == "limits"
    assert _load_status_text(response) == "Пределы шкал сброшены"

    same = load_app.upload(
        "vis-grid-upload", RHO_TEXT, "model2.rho", {("vis-load-reset-settings", "value"): "all"}
    )
    response = same.get_json()["response"]
    assert response["settings-reset-request"]["data"]["scope"] == "all"
    # The 3D limits are emptied by the reset callback, not written here.
    assert "color-range-slider" not in response and "value-min" not in response
    assert "clip-x-start" not in response


# --- Stage 4: «Очистить данные», «Сбросить данные и настройки», profile cut -----

def test_clear_data_removes_data_profile_and_log_without_reload():
    load_app = _LoadApp()
    load_app.release_grid.set()
    load_app.upload("vis-grid-upload", RHO_TEXT, "model.rho")
    load_app.upload("vis-obs-dat-upload", OBS_TEXT, "observe.dat")

    response = load_app.call(
        "vis-file-set-panel.children@",  # only the clear callback outputs it as a duplicate
        {("active-profile-store", "data"): {**PROFILE_ON_OBS, "corridor_width_km": 3.0}},
        "vis-clear-loaded-data.n_clicks",
    ).get_json()["response"]
    state = load_app.runtime.get_runtime_state()
    assert state["cache_dataset"] is None and state["obs_data"] is None
    assert response["loaded-data-version"]["data"] == state["data_version"]
    assert response["active-profile-store"]["data"] == {"points": [], "corridor_width_km": 3.0}
    assert response["nlcg-log-upload"] == {"contents": None, "filename": None}
    assert response["vis-grid-upload"] == {"contents": None}
    assert response["color-auto-range"] == {"data": None}
    assert response["vis-load-status"]["children"]["props"]["children"] is None
    # No page reload: the location is not an output of the clear.
    assert "vis-reset-location" not in response


def test_reset_application_clears_and_reloads():
    load_app = _LoadApp()
    load_app.release_grid.set()
    load_app.upload("vis-grid-upload", RHO_TEXT, "model.rho")
    response = load_app.call(
        "vis-reset-location.search", {}, "app-reset-button.n_clicks"
    ).get_json()["response"]
    assert response["vis-reset-location"]["search"].startswith("?reset=")
    assert set(response) == {"vis-reset-location", "loaded-data-version"}
    assert load_app.runtime.get_runtime_state()["cache_dataset"] is None


def test_profile_cut_needs_drawn_profile():
    load_app = _LoadApp()
    load_app.release_grid.set()
    load_app.upload("vis-grid-upload", RHO_TEXT, "model.rho")
    load_app.upload("vis-obs-dat-upload", OBS_TEXT, "observe.dat")
    values = {
        ("use-profile-cut", "value"): ["enabled"],
        ("invert-profile-cut", "value"): [],
        ("show-stations", "value"): ["show"],
        ("active-profile-store", "data"): {"points": [], "corridor_width_km": 5.0},
    }
    load_app.call("vtk-viewer.children", values, "use-profile-cut.value")
    assert load_app.vtk_calls[-1]["use_profile"] is False

    values[("active-profile-store", "data")] = PROFILE_ON_OBS
    load_app.call("vtk-viewer.children", values, "active-profile-store.data")
    assert load_app.vtk_calls[-1]["use_profile"] is True
    assert load_app.vtk_calls[-1]["profile_points"] is not None


def test_upload_is_emptied_after_load_so_the_same_file_can_be_loaded_again():
    load_app = _LoadApp()
    load_app.release_grid.set()
    grid = load_app.upload("vis-grid-upload", RHO_TEXT, "model.rho").get_json()["response"]
    assert grid["vis-grid-upload"] == {"contents": None}
    assert "vis-obs-dat-upload" not in grid

    obs = load_app.upload("vis-obs-dat-upload", OBS_TEXT, "observe.dat").get_json()["response"]
    assert obs["vis-obs-dat-upload"] == {"contents": None}
    assert "vis-grid-upload" not in obs

    failed = load_app.upload("vis-obs-dat-upload", "not a data file", "bad.dat").get_json()
    assert failed["response"]["vis-obs-dat-upload"] == {"contents": None}
    assert "Ошибка загрузки" in _load_status_text(failed["response"])


def test_each_slot_has_its_own_load_callback():
    # The renderer drops an older response of the same callback: model, obs and mod
    # loads must not share one, or an overlapping obs load loses the model response.
    load_app = _LoadApp()
    load_specs = [
        spec for key, spec in load_app.app.callback_map.items()
        if "loaded-grid-size-version.data" in key
    ]
    upload_ids = {"vis-grid-upload", "vis-obs-dat-upload", "vis-model-dat-upload"}
    slots = []
    for spec in load_specs:
        uploads = {item["id"] for item in spec["inputs"] + spec["state"]} & upload_ids
        contents = {item["id"] for item in spec["inputs"] if item["property"] == "contents"}
        assert len(contents) == 1 and contents <= uploads
        slots.append(contents.pop())
    assert sorted(slots) == sorted(upload_ids)


# --- Stage 6 ----------------------------------------------------------------------

def test_overlapping_load_keeps_status_note_of_earlier_slot():
    load_app = _LoadApp()
    thread, responses = _start_grid_upload(load_app)

    mod = load_app.upload("vis-model-dat-upload", "not a data file", "bad.dat").get_json()
    note = "Файл модельных данных не распознан: bad.dat"
    assert _load_status_text(mod["response"]) == note
    load_app.release_grid.set()
    thread.join(10)

    # The grid response no longer wipes the note of the mod load that ran meanwhile.
    grid = responses[0].get_json()["response"]
    assert _load_status_text(grid) == note

    # A later load starts a new batch: its own notes only.
    obs = load_app.upload("vis-obs-dat-upload", OBS_TEXT, "observe.dat").get_json()
    assert obs["response"]["vis-load-status"]["children"]["props"]["children"] == ""


def test_load_status_batch_lists_lines_of_overlapping_loads():
    batch = LoadStatusBatch()
    batch.start()
    batch.start()
    assert batch.add("a") == [("a", False)]
    batch.finish()
    assert batch.add("", is_error=False) == [("a", False)]
    assert batch.add("b", is_error=True) == [("a", False), ("b", True)]
    batch.finish()
    batch.start()
    assert batch.add("") == []


def _update_profile_store(load_app, profile, changed_prop, value):
    """POST update_active_profile_store (single output: ``outputs`` is a dict)."""
    spec = load_app.app.callback_map["active-profile-store.data"]
    component_id, prop = changed_prop.split(".", 1)
    values = {
        (component_id, prop): value,
        ("profile-corridor-width", "value"): 5.0,
        ("active-profile-store", "data"): profile,
    }

    def with_values(items):
        return [{**item, "value": values.get((item["id"], item["property"]))} for item in items]

    body = {
        "output": "active-profile-store.data",
        "outputs": {"id": "active-profile-store", "property": "data"},
        "inputs": with_values(spec["inputs"]),
        "state": with_values(spec["state"]),
        "changedPropIds": [changed_prop],
    }
    response = load_app.app.server.test_client().post("/_dash-update-component", json=body)
    if response.status_code == 204:  # PreventUpdate
        return None
    return response.get_json()["response"]["active-profile-store"]["data"]


def test_station_clicks_append_in_browser():
    # A server request per click lost vertices on fast clicks (the renderer drops
    # the pending request of the same callback, each carrying the old store).
    specs = [
        spec
        for spec in _LoadApp().app.callback_map.values()
        if {"id": "profile-selection-graph", "property": "clickData"} in spec["inputs"]
    ]
    assert len(specs) == 1
    assert "callback" not in specs[0]  # clientside: no server round trip


def test_profile_undo_marks_click_pause_and_drawn_line_does_not():
    load_app = _LoadApp()
    profile = {"points": [{"name": "A", "x": 0, "y": 0}, {"name": "B", "x": 1, "y": 1}],
               "corridor_width_km": 5.0}
    # The browser waits 1 s after a click / undo before the 2D slice / pseudosections rebuild.
    undone = _update_profile_store(load_app, profile, "profile-selection-undo-button.n_clicks", 1)
    assert undone["edit"] == "click"
    assert [point["name"] for point in undone["points"]] == ["A"]

    drawn = _update_profile_store(
        load_app,
        profile,
        "profile-selection-graph.relayoutData",
        {"shapes": [{"type": "path", "path": "M0,0L1,1"}]},
    )
    assert "edit" not in drawn


def test_map_zoom_keeps_profile_store():
    # Rewriting the store with the points of the request dropped station clicks
    # made while the answer was on its way.
    zoom = {"xaxis.range[0]": -1, "xaxis.range[1]": 8}
    profile = {"points": [{"name": "A", "x": 0, "y": 0}], "corridor_width_km": 5.0}
    assert _update_profile_store(_LoadApp(), profile, "profile-selection-graph.relayoutData", zoom) is None
