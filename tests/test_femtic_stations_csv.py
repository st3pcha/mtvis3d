import base64
import copy
import csv
import io
import zipfile

import numpy as np
import pytest

from mtvis.femtic_export import (
    build_femtic_observe_data_from_stations,
    build_femtic_stations_csv,
)
from mtvis.io_parsers import build_modem_data_from_stations, read_modem_content
from mtvis.mt_data_structures import Component, ComponentData, FrequencyData, StationData
import test_branch_data_ownership as ownership
from test_dhexa_export_freshness import environment


def _station(name="SITE", filename="site.edi", x=1000., y=2000., mt=True, vtf=True):
    return StationData(
        name=name, source_name=filename, x=x, y=y, z=0., lat=0., lon=0.,
        frequencies=[FrequencyData(
            period=10.,
            zxy=ComponentData(10., Component.ZXY, 3., 4., .1) if mt else None,
            tx=ComponentData(10., Component.TX, .7, .2, .03) if vtf else None,
        )],
    )


def _prepare(stations, **options):
    return build_modem_data_from_stations(
        stations=stations, use_edi_periods=False, target_periods=np.array([10.]),
        interpolate_extrapolate=False, local_origin_east=0., local_origin_north=0.,
        include_tipper=True, **options,
    )


def _observe(stations, *, include_impedance=True, include_tipper=True):
    modem = _prepare(stations)
    prepared = read_modem_content(modem["text"], source_name="prepared_modem_for_femtic.dat", units="m")
    observed = build_femtic_observe_data_from_stations(
        stations=prepared.stations, station_provenance=modem["station_provenance"],
        include_impedance=include_impedance, include_tipper=include_tipper,
        owner_element_mode=-1,
    )
    return prepared, observed


def _headers(text):
    lines = iter(text.splitlines())
    result = []
    for section in lines:
        if section == "END":
            break
        kind, count = section.split()
        for _ in range(int(count)):
            header = next(lines).split()
            result.append((header[0], kind, header[-2], header[-1]))
            for _ in range(int(next(lines))):
                next(lines)
    return result


@pytest.mark.parametrize("mt,vtf,counts", [
    (True, False, {"MT": 1}),
    (False, True, {"VTF": 1}),
    (True, True, {"MT": 1, "VTF": 1}),
])
def test_registry_matches_real_headers_and_source(mt, vtf, counts):
    station = _station(mt=mt, vtf=vtf, x=1234.56789, y=9876.54321)
    prepared, result = _observe([station], include_impedance=mt, include_tipper=vtf)
    assert prepared.stations[0].source_name == ""
    assert result["section_station_counts"] == counts
    rows = list(csv.DictReader(io.StringIO(build_femtic_stations_csv(result["station_registry"]))))
    assert [(r["femtic_id"], r["station_type"], r["model_x_km"], r["model_y_km"]) for r in rows] == _headers(result["text"])
    assert all(r["filename"] == "site.edi" and r["site_name"] == "SITE" for r in rows)
    assert all(r["latitude"] == r["longitude"] == r["easting"] == r["northing"] == "" for r in rows)
    assert all(e["source_stations"][0] is station for e in result["station_registry"])
    assert all(e["station"] is prepared.stations[0] for e in result["station_registry"])


def test_empty_geometric_vtf_gets_own_csv_row():
    _, result = _observe([_station(vtf=False)])
    assert result["section_station_counts"] == {"MT": 1, "VTF": 1}
    lines = result["text"].splitlines()
    assert lines[lines.index("VTF\t1") + 2] == "0"
    rows = list(csv.DictReader(io.StringIO(build_femtic_stations_csv(result["station_registry"]))))
    assert len(rows) == 2
    assert rows[0]["femtic_id"] == "1" and rows[1]["femtic_id"] == "2"
    assert {k: v for k, v in rows[0].items() if k not in ("femtic_id", "station_type")} == {
        k: v for k, v in rows[1].items() if k not in ("femtic_id", "station_type")}


@pytest.mark.parametrize("name", ["DUP", "  DUP\t"])
def test_writer_blocks_a_b_mix_before_reader_without_csv(name):
    a = _station("DUP", "A.edi", mt=True, vtf=False)
    b = _station(name, "B.edi", x=9000., y=8000., mt=False, vtf=True)
    with pytest.raises(ValueError) as error:
        _prepare([a, b])
    message = str(error.value)
    for detail in ("'DUP'", "A.edi", "B.edi", "1000.0", "9000.0", "2000.0", "8000.0"):
        assert detail in message


@pytest.mark.parametrize("coordinate", ["x", "y", "z", "lat", "lon"])
def test_equal_keys_require_exact_source_coordinates(coordinate):
    a = _station("DUP", "A.edi")
    b = _station(" DUP ", "B.edi")
    setattr(b, coordinate, getattr(b, coordinate) + .00000001)
    with pytest.raises(ValueError, match="different source coordinates"):
        _prepare([a, b])


@pytest.mark.parametrize("split", [True, False])
def test_same_site_accepts_complementary_or_identical_observations(split):
    a = _station("DUP", "A.edi", vtf=not split)
    b = _station(" DUP ", "B.edi", mt=not split)
    a.lat = b.lat = 24.
    a.lon = b.lon = 92.
    prepared, result = _observe([a, b])
    assert len(prepared.stations) == 1
    assert prepared.stations[0].frequencies[0].zxy.real == 3.
    assert prepared.stations[0].frequencies[0].tx.real == .7
    assert all({id(s) for s in e["source_stations"]} == {id(a), id(b)}
               for e in result["station_registry"])
    rows = list(csv.DictReader(io.StringIO(build_femtic_stations_csv(result["station_registry"]))))
    assert len(rows) == 2
    # Both EDI sources are known, but there is no single filename for this site.
    assert all(r["filename"] == "" and r["site_name"] == "DUP" for r in rows)


@pytest.mark.parametrize("field", ["real", "imag", "error"])
def test_same_site_rejects_conflicting_source_observations(field):
    a = _station("DUP", "A.edi")
    a.lat, a.lon = 24., 92.
    b = copy.deepcopy(a)
    b.source_name = "B.edi"
    setattr(b.frequencies[0].zxy, field, getattr(b.frequencies[0].zxy, field) + .01)
    with pytest.raises(ValueError, match="conflicting source observations"):
        _prepare([a, b])


def test_same_site_rejects_conflicts_created_by_serialized_period_rounding():
    a = _station("DUP", "A.edi")
    b = _station("DUP", "B.edi")
    a.lat = b.lat = 24.
    a.lon = b.lon = 92.
    b.frequencies[0].period = 10.00000001
    b.frequencies[0].zxy.period = 10.00000001
    b.frequencies[0].tx.period = 10.00000001
    b.frequencies[0].zxy.real = 33.
    with pytest.raises(ValueError, match="conflicting serialized"):
        build_modem_data_from_stations(stations=[a, b], use_edi_periods=True, include_tipper=True)


@pytest.mark.parametrize("lat,lon", [(0., 0.), (0., 92.), (24., 0.), (np.nan, 92.)])
def test_missing_edi_coordinates_cannot_confirm_merging(lat, lon):
    a = _station("DUP", "A.edi", vtf=False)
    b = _station("DUP", "B.edi", mt=False)
    a.lat = b.lat = lat
    a.lon = b.lon = lon
    with pytest.raises(ValueError, match="cannot confirm"):
        _prepare([a, b, _station("OTHER", x=9000., y=8000.)])


def test_partial_geography_does_not_export_a_loader_default_as_known():
    station = _station()
    station.lon = 92.
    _, result = _observe([station])
    rows = list(csv.DictReader(io.StringIO(build_femtic_stations_csv(
        result["station_registry"], source_coordinates_projected=True,
    ))))
    assert all(r["latitude"] == r["easting"] == r["northing"] == "" for r in rows)
    assert all(float(r["longitude"]) == 92. for r in rows)


@pytest.mark.parametrize("name", ["", "DUP OTHER", "DUP\n", "DUP\v", "DUP\u2028"])
def test_invalid_modem_name_cannot_shift_reader_columns(name):
    with pytest.raises(ValueError, match="Invalid ModEM station key"):
        _prepare([_station(name=name)])


def test_metadata_tracks_key_after_sorting_and_preserves_names():
    stations = [_station("Z", "z.edi", x=9000.), _station("A", "a.edi", x=1000.)]
    original_names = [s.name for s in stations]
    prepared, result = _observe(stations)
    assert [s.name for s in prepared.stations] == ["A", "Z"]
    rows = list(csv.DictReader(io.StringIO(build_femtic_stations_csv(result["station_registry"]))))
    assert [(r["femtic_id"], r["filename"]) for r in rows] == [("1", "a.edi"), ("2", "z.edi"), ("3", "a.edi"), ("4", "z.edi")]
    assert [s.name for s in stations] == original_names


@pytest.mark.parametrize("filename", [None, "", "source.dat", "prepared_modem_for_femtic.dat"])
def test_missing_edi_filename_is_blank(filename):
    _, result = _observe([_station(filename=filename)])
    rows = list(csv.DictReader(io.StringIO(build_femtic_stations_csv(result["station_registry"]))))
    assert all(r["filename"] == "" for r in rows)


@pytest.mark.parametrize("branch", ["regular", "dhexa"])
def test_both_zip_exports_include_csv_with_original_edi_metadata(environment, monkeypatch, branch):
    values, _, calls = environment
    source = ownership._source()
    for station in source.stations:
        station.source_name = f"{station.name},original.edi"
    monkeypatch.setattr(ownership, "_source", lambda: copy.deepcopy(source))
    result = ownership._invoke(f"generate_{branch}_femtic_mesh_callback", values)
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(result[0]["content"]))) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    rows = list(csv.DictReader(io.StringIO(files["stations.csv"].decode("utf-8"))))
    assert [(r["femtic_id"], r["station_type"], r["model_x_km"], r["model_y_km"]) for r in rows] == _headers(files["observe.dat"].decode("utf-8"))
    by_name = {s.name: s for s in source.stations}
    for row in rows:
        original = by_name[row["site_name"]]
        assert row["filename"] == original.source_name
        assert float(row["latitude"]) == original.lat
        assert float(row["longitude"]) == original.lon
        assert float(row["easting"]) > 100000.
        assert float(row["northing"]) > 100000.
    if branch == "dhexa":
        # Metadata changes rebuild the ZIP, reusing the generated geometry.
        for station in source.stations:
            station.source_name = station.source_name.replace("original", "renamed")
        changed = ownership._invoke("generate_dhexa_femtic_mesh_callback", values)
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(changed[0]["content"]))) as archive:
            assert archive.read("observe.dat") == files["observe.dat"]
            assert archive.read("stations.csv") != files["stations.csv"]
    assert len(calls) == 1
