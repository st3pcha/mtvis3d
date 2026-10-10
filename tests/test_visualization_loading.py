import base64
import logging
import threading

import dash
import numpy as np
from dash import html

from mtvis import io_parsers, sections_plotting, vtk_render
from mtvis.app_runtime import AppRuntime
from mtvis.callbacks.visualization_callbacks import register_visualization_callbacks
from mtvis.mt_data_structures import MTDataset, StationData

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

    assert runtime.commit_loaded_slots(obs_ticket, {"obs": (obs, "obs.dat")}) == {"obs"}
    grid = io_parsers.load_rho_content(RHO_TEXT, source_name="model.rho")
    assert runtime.commit_loaded_slots(grid_ticket, {"grid": (grid, "model.rho")}) == {"grid"}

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
    assert runtime.commit_loaded_slots(ticket, {"grid": (grid, "model.rho")}) == set()
    assert runtime.get_runtime_state()["cache_dataset"] is None


def test_later_started_load_of_same_slot_wins():
    runtime = _runtime()
    older = runtime.begin_load()
    newer = runtime.begin_load()
    first = io_parsers.read_modem_content(OBS_TEXT, source_name="a.dat", units="km")
    second = io_parsers.read_modem_content(OBS_TEXT, source_name="b.dat", units="km")

    assert runtime.commit_loaded_slots(newer, {"obs": (second, "b.dat")}) == {"obs"}
    assert runtime.commit_loaded_slots(older, {"obs": (first, "a.dat")}) == set()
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
            get_visualization_meta=self.runtime.get_visualization_meta,
            get_profile_station_info_text=self.runtime.get_profile_station_info_text,
            decode_uploaded_text=self.runtime.decode_uploaded_text,
            load_ws_content=io_parsers.load_ws_content,
            load_rho_content=blocking_load_rho_content,
            read_modem_content=io_parsers.read_modem_content,
            create_vtk_visualization=self.runtime.create_vtk_visualization,
        )
        self.output_key, self.spec = next(
            (key, spec)
            for key, spec in self.app.callback_map.items()
            if "vis-load-status.children" in key
        )

    def upload(self, upload_id, text, filename):
        values = {
            (upload_id, "contents"): _payload(text),
            (upload_id, "filename"): filename,
            ("vis-file-axis-order", "value"): "north_east",
        }

        def with_values(items):
            return [
                {**item, "value": values.get((item["id"], item["property"]))}
                for item in items
            ]

        outputs = []
        for part in self.output_key.strip(".").split("..."):
            component_id, prop = part.split(".", 1)
            outputs.append({"id": component_id, "property": prop})
        body = {
            "output": self.output_key,
            "outputs": outputs,
            "inputs": with_values(self.spec["inputs"]),
            "state": with_values(self.spec["state"]),
            "changedPropIds": [f"{upload_id}.contents"],
        }
        return self.app.server.test_client().post("/_dash-update-component", json=body)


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
