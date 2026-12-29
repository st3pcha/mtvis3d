"""GRD format, shared NoData recovery and preservation of complete inputs."""
import copy
import json

import numpy as np
import pytest

from mtvis import io_parsers
from mtvis.callbacks.model_building_callbacks import _topography_fill_message
from mtvis.femtic_export import build_femtic_rectangular_meshgen


GRD = "DSAA\n3 2\n1000 1020\n2000 2005\n-2 50\n10 20 -2\n30 40 50"


def test_surfer_grid_axes_row_order_and_equivalent_xyz_hash():
    source = io_parsers.read_topography_xyz_content(GRD, "surface.grd", source_only=True)
    assert source["meta"]["source_kind"] == "surfer_ascii"
    assert source["x_values"] == [1000, 1010, 1020]
    assert source["y_values"] == [2000, 2005]
    assert source["z_grid"] == [[10, 20, -2], [30, 40, 50]]
    xyz = "1000 2000 10\n1010 2000 20\n1020 2000 -2\n1000 2005 30\n1010 2005 40\n1020 2005 50"
    reference = io_parsers.read_topography_xyz_content(xyz, source_only=True)
    assert source["meta"]["source_sha256"] == reference["meta"]["source_sha256"]
    actual = io_parsers.process_topography_source(source)
    assert actual["meta"]["content_sha256"] == io_parsers.process_topography_source(reference)["meta"]["content_sha256"]
    wrapped = "\ufeff\n" + GRD.replace("10 20 -2\n30 40 50", "10\n20 -2 30\n40 50")
    assert io_parsers.read_topography_xyz_content(wrapped, "surface.txt", source_only=True)["z_grid"] == source["z_grid"]


@pytest.mark.parametrize("content", [
    GRD.replace("3 2", "1 2"),
    GRD.replace("1000 1020", "1020 1000"),
    GRD.replace("2000 2005", "nan 2005"),
    GRD.replace("-2 50", "50 -2"),
    GRD.rsplit(" ", 1)[0],
    GRD + " 60",
    GRD + " garbage",
    GRD.replace("20 -2", "bad -2"),
    "DSAA\n3 2",
])
def test_surfer_rejects_invalid_dimensions_bounds_and_body(content):
    with pytest.raises(ValueError, match="Invalid Surfer ASCII GRD"):
        io_parsers.read_topography_xyz_content(content, "surface.grd")


@pytest.mark.parametrize("content", ["DSBBbinary", "DSRBbinary", "not a supported grid"])
def test_unsupported_grd_reports_supported_variant(content):
    with pytest.raises(ValueError, match="Only Surfer ASCII GRD"):
        io_parsers.read_topography_xyz_content(content, "surface.grd")


def test_complete_xyz_asc_and_grd_do_not_enter_reconstruction(monkeypatch):
    def unexpected(*args):
        pytest.fail("A complete grid must not enter IDW reconstruction")
    monkeypatch.setattr(io_parsers, "_fill_missing_topography_nodes", unexpected)
    asc = "ncols 2\nnrows 2\nxllcenter 1000\nyllcenter 2000\ncellsize 10\n3 4\n1 2"
    for content in (GRD, asc, "1000 2000 1\n1010 2000 2\n1000 2010 3\n1010 2010 4"):
        source = io_parsers.read_topography_xyz_content(content, source_only=True)
        assert "filled_z_grid" not in source
        assert "filled_nodes_count" not in source["meta"]
        assert _topography_fill_message(source["meta"]) == ""
    xyz = "1000 2000 1\n1010 2000 2\n1000 2010 3\n1010 2010 4"
    for source_name in (None, "legacy.grd"):
        assert io_parsers.read_topography_xyz_content(xyz, source_name)["z_grid"] == [[1, 2], [3, 4]]


def test_xyz_missing_node_idw_matches_independent_distance_oracle():
    x, y = np.arange(3.) * 10 + 1000, np.arange(3.) * 5 + 2000
    heights = np.array([[10., 21., 4.], [50., np.nan, 7.], [20., 80., 11.]])
    known = np.isfinite(heights)
    text = "\n".join(f"{x[col]} {y[row]} {heights[row, col]}"
                     for row, col in zip(*np.nonzero(known)))
    source = io_parsers.read_topography_xyz_content(text, source_only=True)
    original = copy.deepcopy(source)
    assert source["z_grid"][1][1] is None
    json.dumps(source, allow_nan=False)
    rows, cols = np.nonzero(known)
    squared_distance = (x[cols] - x[1]) ** 2 + (y[rows] - y[1]) ** 2
    weights = 1 / squared_distance
    expected = np.sum(weights * heights[known]) / weights.sum()
    effective = io_parsers.process_topography_source(source)
    filled = np.asarray(effective["z_grid"])
    np.testing.assert_array_equal(filled[known], heights[known])
    assert filled[1, 1] == pytest.approx(expected)
    assert effective["meta"]["fill_max_distance_m"] == 5
    assert effective["meta"]["filled_nodes_count"] == 1
    assert source == original
    message = _topography_fill_message(effective["meta"])
    assert "1" in message and "11.11%" in message
    # An originally complete surface with the same heights has a distinct source identity.
    complete = "\n".join(f"{x[col]} {y[row]} {filled[row, col]}"
                         for row in range(3) for col in range(3))
    complete_source = io_parsers.read_topography_xyz_content(complete, source_only=True)
    assert source["meta"]["source_sha256"] != complete_source["meta"]["source_sha256"]


def test_geographic_missing_node_uses_great_circle_distances():
    x, y = np.array([10., 20., 30.]), np.array([50., 60., 70.])
    z = np.arange(9.).reshape(3, 3) ** 2
    text = "\n".join(f"{x[col]} {y[row]} {z[row, col]}"
                     for row in range(3) for col in range(3) if (row, col) != (1, 1))
    topo = io_parsers.read_topography_xyz_content(text)
    lon, lat = np.deg2rad(x), np.deg2rad(y)
    distances, values = [], []
    for row in range(3):
        for col in range(3):
            if (row, col) == (1, 1):
                continue
            a = np.sin((lat[row] - lat[1]) / 2) ** 2 + np.cos(lat[row]) * np.cos(lat[1]) * np.sin((lon[col] - lon[1]) / 2) ** 2
            distances.append(2 * 6_371_000 * np.arcsin(np.sqrt(a)))
            values.append(z[row, col])
    weights = 1 / np.asarray(distances) ** 2
    assert topo["z_grid"][1][1] == pytest.approx(np.dot(weights, values) / weights.sum())
    assert topo["meta"]["fill_max_distance_m"] == pytest.approx(min(distances))


@pytest.mark.parametrize("format_name", ["grd", "asc", "xyz"])
def test_entire_missing_rows_and_edges_keep_native_extent(format_name):
    if format_name == "grd":
        text = "DSAA\n3 2\n1000 1020\n2000 2010\n7 7\n7 1.70141e38 1.70141e38\n1.70141e38 1.70141e38 1.70141e38"
    elif format_name == "asc":
        text = "ncols 3\nnrows 2\nxllcenter 1000\nyllcenter 2000\ncellsize 10\nNODATA_value -9999\n-9999 -9999 -9999\n7 -9999 -9999"
    else:
        text = "1000 2000 7\n1010 2000 nan\n1020 2000 nan\n1000 2010 nan\n1010 2010 nan\n1020 2010 nan"
    source = io_parsers.read_topography_xyz_content(text, "surface." + format_name, source_only=True)
    assert source["x_values"] == [1000, 1010, 1020]
    assert source["y_values"] == [2000, 2010]
    assert source["meta"]["filled_nodes_count"] == 5
    assert source["meta"]["fill_max_distance_m"] == pytest.approx(np.hypot(20, 10))
    assert io_parsers.process_topography_source(source)["z_grid"] == [[7, 7, 7], [7, 7, 7]]


def test_all_nodata_rejected_and_reconstruction_precedes_decimation():
    text = "DSAA\n4 4\n1000 1030\n2000 2030\n100 100\n" + " ".join(["100"] + ["1.70141e38"] * 15)
    source = io_parsers.read_topography_xyz_content(text, "surface.grd", source_only=True)
    original = copy.deepcopy(source)
    effective = io_parsers.process_topography_source(source, 2)
    assert effective["z_grid"] == [[100, 100], [100, 100]]
    assert effective["meta"]["filled_nodes_count"] == 15
    assert source == original
    empty = text.rsplit("\n", 1)[0] + "\n" + " ".join(["1.70141e38"] * 16)
    with pytest.raises(ValueError, match="no finite elevations"):
        io_parsers.read_topography_xyz_content(empty, "surface.grd")


def test_femtic_receives_complete_xyz_and_original_padding_parameters():
    text = "DSAA\n2 2\n499500 500500\n5999500 6000500\n100 250\n100 150\n200 1.70141e38"
    topo = io_parsers.read_topography_xyz_content(text, "surface.grd")
    result = build_femtic_rectangular_meshgen(
        model={"dx": [3600000, 1000, 3600000], "dy": [3600000, 1000, 3600000],
               "dz": [100, 300], "origin": (-3600500, -3600500, 0),
               "topography_center_east": 500000, "topography_center_north": 6000000},
        initial_resistivity=100, topography=topo,
    )
    rows = np.array([list(map(float, line.split())) for line in result["topography_text"].splitlines()])
    assert rows.shape == (4, 3) and np.all(np.isfinite(rows))
    np.testing.assert_array_equal(rows[:3, 2], [-.1, -.15, -.2])
    assert result["topography_point_count"] == 4
    assert result["text"].splitlines()[-6:] == ["TOPO", "topo.xyz", "3", "3", "0.001", "END"]
