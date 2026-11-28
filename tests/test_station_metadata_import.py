import copy
import csv
import io
from pathlib import Path

import pytest

from mtvis.femtic_obs_loader import load_femtic_obs_content
from mtvis.femtic_station_metadata import REQUIRED_FIELDS, read_femtic_stations_csv
from mtvis.i18n import message_source, render_message
from test_visualization_loading import _LoadApp, _payload, _runtime


OBSERVE = """MT 2
7 42 0 2 1
1
1 1 2 3 4 5 6 7 8 .1 .1 .2 .2 .3 .3 .4 .4
19 8 0 -3 -4
1
1 8 7 6 5 4 3 2 1 .4 .4 .3 .3 .2 .2 .1 .1
VTF 2
42 42 1 2 1
1
1 .1 .2 .3 .4 .01 .01 .02 .02
8 8 1 -3 -4
0
END
"""


def _rows():
    return [dict(zip((*REQUIRED_FIELDS, "station_type"), values)) for values in (
        (7, "a.edi", "Same name", "", "", 25., 92., 2., 1., "MT"),
        (19, "b.edi", "Same name", "", "", "", "", -3., -4., "MT"),
        (42, "a.edi", "Same name", "", "", 25., 92., 2., 1., "VTF"),
        (8, "b.edi", "Same name", "", "", "", "", -3., -4., "VTF"),
    )]


def _csv(rows=None, typed=True):
    output = io.StringIO()
    fields = (*REQUIRED_FIELDS, "station_type") if typed else REQUIRED_FIELDS
    writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(_rows() if rows is None else rows)
    return output.getvalue()


@pytest.mark.parametrize("units,swap", [("km", True), ("m", True), ("km", False)])
def test_original_ids_types_file_axes_and_empty_vtf_are_preserved(units, swap):
    observed = load_femtic_obs_content(OBSERVE, units=units, swap_xy_to_internal=swap)
    before = copy.deepcopy(observed)
    result = read_femtic_stations_csv(_csv(), observed)
    assert set(result.records) == {("MT", 7), ("MT", 19), ("VTF", 42), ("VTF", 8)}
    assert result.point_count == 2 and result.issues == ()
    assert observed == before
    for header in observed.metadata["femtic_station_records"]:
        station = observed.stations[header["station_index"]]
        xy = (header["model_y_km"], header["model_x_km"]) if swap else (header["model_x_km"], header["model_y_km"])
        scale = 1000 if units == "m" else 1
        assert (station.x, station.y) == tuple(value * scale for value in xy)
    assert observed.metadata["femtic_station_records"][0]["ref_id"] == 42
    assert (result.records["MT", 7]["model_x_km"], result.records["MT", 7]["model_y_km"]) == (2., 1.)


def test_optional_type_is_inferred_only_for_unambiguous_ids():
    observed = load_femtic_obs_content(OBSERVE)
    assert len(read_femtic_stations_csv(_csv(typed=False), observed).records) == 4
    overlapping = OBSERVE.replace("7 42 0", "7 7 0").replace("42 42 1", "7 7 1")
    observed = load_femtic_obs_content(overlapping)
    rows = _rows()
    rows[2]["femtic_id"] = 7
    result = read_femtic_stations_csv(_csv(rows, typed=False), observed)
    assert len(result.records) == 2
    assert all("неоднозначен" in message for message in result.issues)
    assert len(read_femtic_stations_csv(_csv(rows), observed).records) == 4


def test_bad_ids_and_swapped_file_coordinates_are_not_applied():
    rows = _rows()
    rows[0]["femtic_id"] = 999
    rows[2]["model_x_km"], rows[2]["model_y_km"] = 1., 2.
    result = read_femtic_stations_csv(_csv(rows), load_femtic_obs_content(OBSERVE))
    assert set(result.records) == {("MT", 19), ("VTF", 8)}
    assert len(result.issues) == 2
    assert "999" in result.issues[0] and "координаты" in result.issues[1]


@pytest.mark.parametrize("field,value", [("model_x_km", "nan"), ("model_y_km", ""),
                                         ("latitude", 91), ("longitude", "inf")])
def test_bad_numeric_metadata_rejects_only_its_row(field, value):
    rows = _rows()
    rows[0][field] = value
    result = read_femtic_stations_csv(_csv(rows), load_femtic_obs_content(OBSERVE))
    assert ("MT", 7) not in result.records and len(result.records) == 3
    assert result.issues


def test_duplicate_keys_and_competing_metadata_do_not_choose_arbitrary_rows():
    rows = _rows()
    rows.append(dict(rows[0]))
    result = read_femtic_stations_csv(_csv(rows), load_femtic_obs_content(OBSERVE))
    assert ("MT", 7) not in result.records
    assert "повторная строка" in result.issues[0]
    rows = _rows()
    rows[2]["site_name"] = "Different point"
    result = read_femtic_stations_csv(_csv(rows), load_femtic_obs_content(OBSERVE))
    assert set(result.records) == {("MT", 19), ("VTF", 8)}
    assert "конфликт site_name" in result.issues[0]


@pytest.mark.parametrize("content", ["", '"unclosed header', "femtic_id,filename\n7,a.edi",
                                    "femtic_id,femtic_id\n7,7"])
def test_bad_schema_has_clear_error(content):
    with pytest.raises(ValueError, match="CSV"):
        read_femtic_stations_csv(content, load_femtic_obs_content(OBSERVE))


def _manual(app, content):
    return app.call("vis-station-names-upload.contents", {
        ("vis-station-names-upload", "contents"): _payload(content),
        ("vis-station-names-upload", "filename"): "stations.csv",
    }, "vis-station-names-upload.contents")


def _path(app, path):
    return app.call("loaded-grid-size-version.data", {
        ("vis-obs-dat-path", "value"): str(path),
        ("vis-obs-dat-path-btn", "n_clicks"): 1,
        ("vis-file-axis-order", "value"): "north_east",
    }, "vis-obs-dat-path-btn.n_clicks")


def test_manual_upload_repeats_without_touching_observations_or_plot_versions():
    app = _LoadApp()
    assert app.upload("vis-obs-dat-upload", OBSERVE, "observe.dat").status_code == 200
    original = app.runtime.obs_data
    before = copy.deepcopy(original)
    version = app.runtime.get_runtime_state()["data_version"]
    for _ in range(2):
        response = _manual(app, "\ufeff" + _csv()).get_json()["response"]
        assert set(response) == {"vis-file-set-panel", "vis-station-names-upload", "station-labels-version"}
        assert response["vis-station-names-upload"]["contents"] is None
        assert "Имена пунктов МТЗ — 2 пункта, применены" in str(response)
        assert app.runtime.obs_data is original and original == before
        assert app.runtime.get_runtime_state()["data_version"] == version
    assert not app.vtk_calls


def test_manual_before_observe_and_bad_csv_have_diagnostics():
    app = _LoadApp()
    response = _manual(app, _csv())
    assert response.status_code == 200
    assert "Сначала загрузите" in render_message(message_source(app.runtime.station_metadata_error), "ru")
    app.upload("vis-obs-dat-upload", OBSERVE, "observe.dat")
    response = _manual(app, "bad csv")
    assert response.status_code == 200
    assert "отсутствуют столбцы" in render_message(message_source(app.runtime.station_metadata_error), "ru")
    assert app.runtime.station_metadata is None


@pytest.mark.parametrize("sidecar", [None, "valid", "bad", "mismatch"])
def test_path_load_auto_discovers_csv_and_keeps_valid_observations(tmp_path, sidecar):
    path = tmp_path / "observe.dat"
    path.write_text(OBSERVE, encoding="utf-8")
    if sidecar is not None:
        rows = _rows()
        if sidecar == "mismatch":
            rows[0]["model_x_km"] = 100.
        (tmp_path / "stations.csv").write_text("bad" if sidecar == "bad" else _csv(rows), encoding="utf-8")
    app = _LoadApp()
    response = _path(app, path)
    assert response.status_code == 200
    assert app.runtime.obs_data == load_femtic_obs_content(OBSERVE, source_name="observe.dat")
    if sidecar == "valid":
        assert len(app.runtime.station_metadata.records) == 4
    elif sidecar == "mismatch":
        assert len(app.runtime.station_metadata.records) == 3 and app.runtime.station_metadata.issues
    else:
        assert app.runtime.station_metadata is None
        assert bool(app.runtime.station_metadata_error) == (sidecar == "bad")


def test_browser_upload_never_searches_neighbors_even_if_filename_is_a_path(tmp_path):
    path = tmp_path / "observe.dat"
    path.write_text(OBSERVE, encoding="utf-8")
    (tmp_path / "stations.csv").write_text(_csv(), encoding="utf-8")
    app = _LoadApp()
    assert app.upload("vis-obs-dat-upload", OBSERVE, str(path)).status_code == 200
    assert app.runtime.station_metadata is None


def test_replacing_obs_or_clearing_drops_previous_metadata_and_stale_loads():
    runtime = _runtime()
    observed = load_femtic_obs_content(OBSERVE)
    runtime.commit_loaded_slots(runtime.begin_load(), {"obs": (observed, "observe.dat")})
    metadata = read_femtic_stations_csv(_csv(), observed)
    old = runtime.begin_load()
    newer = runtime.begin_load()
    assert runtime.commit_station_metadata(newer, observed, metadata)
    assert not runtime.commit_station_metadata(old, observed, metadata)
    replacement = load_femtic_obs_content(OBSERVE)
    runtime.commit_loaded_slots(runtime.begin_load(), {"obs": (replacement, "another.dat")})
    assert runtime.station_metadata is None
    assert not runtime.commit_station_metadata(runtime.begin_load(), observed, metadata)
    stale = runtime.begin_load()
    runtime.clear_loaded_state()
    assert not runtime.commit_station_metadata(stale, replacement, metadata)
    assert runtime.station_metadata is None and runtime.station_metadata_error is None


def test_reloading_path_without_csv_does_not_reuse_previous_metadata(tmp_path):
    path = tmp_path / "observe.dat"
    path.write_text(OBSERVE, encoding="utf-8")
    sidecar = tmp_path / "stations.csv"
    sidecar.write_text(_csv(), encoding="utf-8")
    app = _LoadApp()
    _path(app, path)
    assert app.runtime.station_metadata
    sidecar.unlink()
    response = _path(app, path)
    assert "Имена пунктов МТЗ — не загружены" in str(response.get_json())
    assert app.runtime.station_metadata is None


def test_compact_upload_is_after_both_load_methods_and_uses_existing_style():
    from mtvis.app import app
    from test_main_layout import _find_component_by_id
    layout = app.layout
    wrapper = _find_component_by_id(layout, "vis-upload-block")
    assert wrapper.children.children[-1].id == "vis-model-dat-upload"
    names_block = _find_component_by_id(layout, "vis-station-names-block")
    assert names_block.children.id == "vis-station-names-upload"
    assert names_block.style == {"display": "none"}
    upload = _find_component_by_id(layout, "vis-station-names-upload")
    assert upload.multiple is False and upload.accept == ".csv,.CSV"
    assert upload.children.children == "Имена пунктов МТЗ"
    assert upload.children.leftSection.icon == "lucide:tags"
    assert "vis-load-btn--observed" in upload.children.className
    assert "vis-load-btn--compact" in upload.children.className
    style = Path("mtvis/assets/visualization_tab.css").read_text(encoding="utf-8")
    assert "height: 30px;" in style and "font-size: 9px;" in style
