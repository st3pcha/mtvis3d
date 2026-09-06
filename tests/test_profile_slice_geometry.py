import numpy as np
import pyvista as pv
import pytest

from mtvis import profile_slice_geometry, sections_plotting


def _tetra_grid() -> pv.UnstructuredGrid:
    points = np.asarray(
        [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    )
    grid = pv.UnstructuredGrid(
        np.asarray([4, 0, 1, 2, 3]),
        np.asarray([pv.CellType.TETRA], dtype=np.uint8),
        points,
    )
    grid.cell_data["resistivity"] = np.asarray([10.0])
    return grid


def _single_hexa(*, warped: bool = False) -> pv.UnstructuredGrid:
    points = np.asarray(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [1.0, 1.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.1 if warped else 0.0, 0.0, 1.0],
            [1.2 if warped else 1.0, 0.0, 1.1 if warped else 1.0],
            [1.0, 1.0, 0.8 if warped else 1.0],
            [-0.1 if warped else 0.0, 1.0, 1.2 if warped else 1.0],
        ]
    )
    grid = pv.UnstructuredGrid(
        np.asarray([8, 0, 1, 2, 3, 4, 5, 6, 7]),
        np.asarray([pv.CellType.HEXAHEDRON], dtype=np.uint8),
        points,
    )
    grid.cell_data["resistivity"] = np.asarray([20.0])
    return grid


def _shared_face_hexa_pair() -> pv.UnstructuredGrid:
    points = np.asarray(
        [
            [0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
            [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1],
            [1, 0, 0], [2, 0, 0], [2, 1, 0], [1, 1, 0],
            [1, 0, 1], [2, 0, 1], [2, 1, 1], [1, 1, 1],
        ],
        dtype=float,
    )
    cells = np.asarray(
        [8, 0, 1, 2, 3, 4, 5, 6, 7, 8, 8, 9, 10, 11, 12, 13, 14, 15]
    )
    grid = pv.UnstructuredGrid(
        cells,
        np.asarray([pv.CellType.HEXAHEDRON, pv.CellType.HEXAHEDRON], dtype=np.uint8),
        points,
    )
    grid.cell_data["resistivity"] = np.asarray([10.0, 1.0e12])
    return grid


def _fragment_owners(canonical, fragment_index: int) -> np.ndarray:
    start = canonical.ownership_offsets[fragment_index]
    end = canonical.ownership_offsets[fragment_index + 1]
    return canonical.source_cell_ids[start:end]


@pytest.mark.parametrize(
    ("profile", "expected_fragments", "expected_area"),
    [
        ([[0.25, -1.0], [0.25, 2.0]], 1, 0.28125),
        ([[1.0, -1.0], [1.0, 1.0]], 0, None),
        ([[-1.0, 1.0], [1.0, -1.0]], 0, None),
        ([[0.0, 0.0], [1.0, 0.0]], 1, 0.5),
    ],
)
def test_tetra_generic_and_degenerate_cuts(profile, expected_fragments, expected_area):
    canonical = sections_plotting._build_unstructured_canonical_profile_slice(
        _tetra_grid(), profile
    )

    assert canonical.fragment_count == expected_fragments
    if expected_area is not None:
        assert canonical.areas == pytest.approx([expected_area])
        assert canonical.source_cell_ids.tolist() == [0]


def test_tetra_adjacent_segments_keep_continuous_chainage_and_segment_ids():
    canonical = sections_plotting._build_unstructured_canonical_profile_slice(
        _tetra_grid(), [[-0.2, 0.2], [0.2, 0.2], [0.2, 0.7]]
    )

    assert canonical.profile_segment_indices.tolist() == [0, 1]
    assert canonical.bounds[0, 1] == pytest.approx(0.4)
    assert canonical.bounds[1, 0] == pytest.approx(0.4)
    assert canonical.source_cell_ids.tolist() == [0, 0]


def test_tetra_nonadjacent_reentry_is_not_globally_merged():
    canonical = sections_plotting._build_unstructured_canonical_profile_slice(
        _tetra_grid(), [[-1.0, 0.2], [2.0, 0.2], [2.0, 0.4], [-1.0, 0.4]]
    )

    assert canonical.profile_segment_indices.tolist() == [0, 2]
    assert canonical.source_cell_ids.tolist() == [0, 0]


@pytest.mark.parametrize("warped", [False, True])
def test_dhexa_cutter_keeps_normal_and_warped_hexa_geometry(warped):
    canonical = sections_plotting._build_unstructured_canonical_profile_slice(
        _single_hexa(warped=warped), [[0.5, 0.0], [0.5, 1.0]]
    )

    assert canonical.fragment_count == 1
    assert canonical.source_cell_ids.tolist() == [0]
    assert canonical.areas[0] > 0.0
    assert canonical.diagnostics["cell_type"] == "hexa"


def test_dhexa_shared_face_is_single_geometry_with_air_and_earth_owners():
    grid = _shared_face_hexa_pair()
    canonical = sections_plotting._build_unstructured_canonical_profile_slice(
        grid, [[1.0, 0.0], [1.0, 1.0]]
    )

    assert grid.cell_data.get("source_cell_id") is None
    assert canonical.fragment_count == 1
    assert canonical.ownership_count == 2
    assert _fragment_owners(canonical, 0).tolist() == [0, 1]
    assert canonical.rho.tolist() == [10.0, 1.0e12]
    assert canonical.is_air.tolist() == [False, True]
    assert canonical.areas == pytest.approx([1.0])
    assert canonical.diagnostics["segments"][0]["direct_boundary_supplements"] == 1


@pytest.mark.parametrize(
    ("profile", "expected_segments"),
    [
        ([[-0.2, 0.25], [0.5, 0.25], [0.5, 0.75]], [0, 1]),
        ([[-1.0, 0.25], [2.0, 0.25], [2.0, 0.75], [-1.0, 0.75]], [0, 2]),
    ],
)
def test_dhexa_adjacent_segments_and_reentry_remain_separate(profile, expected_segments):
    canonical = sections_plotting._build_unstructured_canonical_profile_slice(
        _single_hexa(), profile
    )

    assert canonical.profile_segment_indices.tolist() == expected_segments
    assert canonical.source_cell_ids.tolist() == [0] * len(expected_segments)


def test_canonical_cache_reuses_mesh_traversal_and_tracks_data_identity(monkeypatch):
    grid = _tetra_grid()
    profile = np.asarray([[0.25, -1.0], [0.25, 2.0]])
    profile_slice_geometry.clear_unstructured_canonical_profile_cache()
    original_build = profile_slice_geometry._build_canonical_profile_slice
    build_calls = []

    def record_build(*args, **kwargs):
        build_calls.append(1)
        return original_build(*args, **kwargs)

    monkeypatch.setattr(profile_slice_geometry, "_build_canonical_profile_slice", record_build)
    first = sections_plotting._get_unstructured_canonical_profile_slice(grid, profile)
    second = sections_plotting._get_unstructured_canonical_profile_slice(grid, profile.copy())
    clipped = sections_plotting._clip_unstructured_canonical_profile_slice_to_depth(
        first, 0.5
    )
    third = sections_plotting._get_unstructured_canonical_profile_slice(grid, profile)

    assert first is second is third
    assert build_calls == [1]
    assert np.all(clipped.bounds[:, 3] <= 0.5 + 1.0e-12)
    assert first.bounds[0, 3] == pytest.approx(0.75)
    assert not first.vertices.flags.writeable

    grid.cell_data["resistivity"] = np.asarray([100.0])
    changed = sections_plotting._get_unstructured_canonical_profile_slice(grid, profile)
    assert changed is not first
    assert changed.rho.tolist() == [100.0]
    assert build_calls == [1, 1]


def test_depth_clipping_preserves_multi_ownership_without_mesh_access():
    canonical = sections_plotting._build_unstructured_canonical_profile_slice(
        _shared_face_hexa_pair(), [[1.0, 0.0], [1.0, 1.0]]
    )

    clipped = sections_plotting._clip_unstructured_canonical_profile_slice_to_depth(
        canonical, 0.4
    )

    assert clipped.fragment_count == 1
    assert clipped.ownership_count == 2
    assert clipped.bounds[0].tolist() == pytest.approx([0.0, 1.0, 0.0, 0.4])
    assert clipped.areas == pytest.approx([0.4])
    assert _fragment_owners(clipped, 0).tolist() == [0, 1]
    assert clipped.diagnostics["clipped_max_depth"] == pytest.approx(0.4)
    assert clipped.diagnostics["distinct_source_cells"] == 2
    assert clipped.diagnostics["cell_segment_visits"] == 2


def _packed_slice(fragment_specs):
    raw_fragments = []
    for fragment_index, (vertices, owners) in enumerate(fragment_specs):
        for source_cell_id, rho, is_air in owners:
            raw_fragments.append(
                (
                    fragment_index,
                    np.asarray(vertices, dtype=float),
                    (source_cell_id, rho, is_air),
                )
            )
    return profile_slice_geometry._pack_fragments(
        np.asarray([[0.0, 0.0], [1.0, 0.0]]),
        raw_fragments,
        1.0e-10,
        {"z_range": (0.0, 1.0)},
    )


def _raster(canonical, **overrides):
    options = {
        "s_min": 0.0,
        "s_max": 1.0,
        "z_min": 0.0,
        "z_max": 1.0,
        "width_px": 4,
        "height_px": 4,
        "hide_air_cells": False,
    }
    options.update(overrides)
    return profile_slice_geometry.rasterize_canonical_profile_slice(
        canonical, **options
    )


def _exact_area_reference(canonical, **overrides):
    options = {
        "s_min": 0.0,
        "s_max": 1.0,
        "z_min": 0.0,
        "z_max": 1.0,
        "width_px": 4,
        "height_px": 4,
        "hide_air_cells": False,
    }
    options.update(overrides)
    width = options["width_px"]
    height = options["height_px"]
    x_edges = np.linspace(options["s_min"], options["s_max"], width + 1)
    z_edges = np.linspace(options["z_min"], options["z_max"], height + 1)
    values = profile_slice_geometry._display_values(
        canonical, options["hide_air_cells"]
    )
    numerator = np.zeros((height, width), dtype=float)
    denominator = np.zeros((height, width), dtype=float)
    for fragment_index, value in enumerate(values):
        if not np.isfinite(value):
            continue
        start = canonical.vertex_offsets[fragment_index]
        end = canonical.vertex_offsets[fragment_index + 1]
        vertices = canonical.vertices[start:end]
        for z_index in range(height):
            for x_index in range(width):
                clipped = profile_slice_geometry._clip_rectangle(
                    vertices,
                    x_edges[x_index],
                    x_edges[x_index + 1],
                    z_edges[z_index],
                    z_edges[z_index + 1],
                    1.0e-12,
                )
                area = profile_slice_geometry._polygon_area(clipped)
                numerator[z_index, x_index] += area * value
                denominator[z_index, x_index] += area
    result = np.full((height, width), np.nan)
    np.divide(numerator, denominator, out=result, where=denominator > 1.0e-14)
    return result


def test_canonical_rasterizes_single_rectangle():
    canonical = _packed_slice(
        [([[0, 0], [1, 0], [1, 1], [0, 1]], [(0, 100.0, False)])]
    )

    raster = _raster(canonical)

    assert raster.log10_rho == pytest.approx(np.full((4, 4), 2.0))
    assert raster.chainage_edges == pytest.approx(np.linspace(0.0, 1.0, 5))
    assert raster.depth_edges == pytest.approx(np.linspace(0.0, 1.0, 5))
    assert raster.diagnostics["visible_fragments"] == 1
    assert raster.diagnostics["contributing_fragments"] == 1


def test_canonical_triangle_matches_exact_area_reference():
    canonical = _packed_slice(
        [([[0.05, 0.05], [0.95, 0.15], [0.2, 0.95]], [(0, 30.0, False)])]
    )
    options = {"width_px": 24, "height_px": 20}

    raster = _raster(canonical, **options).log10_rho
    reference = _exact_area_reference(canonical, **options)
    common = np.isfinite(raster) & np.isfinite(reference)

    assert np.max(np.abs(raster[common] - reference[common])) < 1.0e-12
    assert np.count_nonzero(common) > 200


def test_canonical_rasterizes_adjacent_polygons_without_blending():
    canonical = _packed_slice(
        [
            ([[0, 0], [0.5, 0], [0.5, 1], [0, 1]], [(0, 10.0, False)]),
            ([[0.5, 0], [1, 0], [1, 1], [0.5, 1]], [(1, 1000.0, False)]),
        ]
    )

    raster = _raster(canonical, width_px=4, height_px=1)

    assert raster.log10_rho[0] == pytest.approx([1.0, 1.0, 3.0, 3.0])


def test_shared_earth_owners_use_logarithmic_display_average():
    canonical = _packed_slice(
        [
            (
                [[0, 0], [1, 0], [1, 1], [0, 1]],
                [(0, 10.0, False), (1, 1000.0, False)],
            )
        ]
    )

    raster = _raster(canonical)

    assert canonical.fragment_count == 1
    assert canonical.ownership_count == 2
    assert raster.log10_rho == pytest.approx(np.full((4, 4), 2.0))


def test_shared_earth_and_air_average_when_air_is_visible():
    canonical = _packed_slice(
        [
            (
                [[0, 0], [1, 0], [1, 1], [0, 1]],
                [(0, 10.0, False), (1, 1.0e12, True)],
            )
        ]
    )

    raster = _raster(canonical, hide_air_cells=False)

    assert raster.log10_rho == pytest.approx(np.full((4, 4), 6.5))


def test_shared_earth_and_air_keeps_earth_when_air_is_hidden():
    canonical = _packed_slice(
        [
            (
                [[0, 0], [1, 0], [1, 1], [0, 1]],
                [(0, 10.0, False), (1, 1.0e12, True)],
            )
        ]
    )

    raster = _raster(canonical, hide_air_cells=True)

    assert raster.log10_rho == pytest.approx(np.full((4, 4), 1.0))


def test_all_air_fragment_is_display_filtered_only():
    canonical = _packed_slice(
        [([[0, 0], [1, 0], [1, 1], [0, 1]], [(0, 1.0e12, True)])]
    )

    hidden = _raster(canonical, hide_air_cells=True)
    visible = _raster(canonical, hide_air_cells=False)

    assert np.all(np.isnan(hidden.log10_rho))
    assert visible.log10_rho == pytest.approx(np.full((4, 4), 12.0))
    assert canonical.is_air.tolist() == [True]


def test_viewport_filter_excludes_fragments_outside_zoom():
    canonical = _packed_slice(
        [
            ([[0, 0], [0.4, 0], [0.4, 1], [0, 1]], [(0, 10.0, False)]),
            ([[0.6, 0], [1, 0], [1, 1], [0.6, 1]], [(1, 1000.0, False)]),
        ]
    )

    raster = _raster(canonical, s_min=0.0, s_max=0.5)

    assert raster.diagnostics["visible_fragments"] == 1
    assert np.nanmax(raster.log10_rho) == pytest.approx(1.0)


def test_polygon_partially_outside_viewport_is_clipped():
    canonical = _packed_slice(
        [([[-1, -1], [0.5, -1], [0.5, 2], [-1, 2]], [(0, 100.0, False)])]
    )

    raster = _raster(canonical, width_px=4, height_px=2)

    assert raster.log10_rho[:, :2] == pytest.approx(np.full((2, 2), 2.0))
    assert np.all(np.isnan(raster.log10_rho[:, 2:]))
    assert raster.diagnostics["clipped_fragments"] == 1


def test_tiny_polygon_survives_and_gains_detail_after_zoom():
    canonical = _packed_slice(
        [
            (
                [[0.499, 0.499], [0.501, 0.499], [0.499, 0.501]],
                [(0, 1000.0, False)],
            )
        ]
    )

    full = _raster(canonical, width_px=8, height_px=8)
    zoom = _raster(
        canonical,
        s_min=0.498,
        s_max=0.502,
        z_min=0.498,
        z_max=0.502,
        width_px=32,
        height_px=32,
    )

    full_pixels = np.count_nonzero(np.isfinite(full.log10_rho))
    zoom_pixels = np.count_nonzero(np.isfinite(zoom.log10_rho))
    assert full_pixels >= 1
    assert zoom_pixels > max(full_pixels, 50)
    assert full.diagnostics["contributing_fragments"] == 1
    assert zoom.diagnostics["contributing_fragments"] == 1


def test_overlapping_fragments_are_area_weighted_and_deterministic():
    canonical = _packed_slice(
        [
            ([[0, 0], [0.75, 0], [0.75, 1], [0, 1]], [(0, 10.0, False)]),
            ([[0.25, 0], [1, 0], [1, 1], [0.25, 1]], [(1, 1000.0, False)]),
        ]
    )

    first = _raster(canonical, width_px=4, height_px=1)
    second = _raster(canonical, width_px=4, height_px=1)

    assert first.log10_rho[0] == pytest.approx([1.0, 2.0, 2.0, 3.0])
    np.testing.assert_equal(first.log10_rho, second.log10_rho)


def test_zoom_and_depth_changes_do_not_rebuild_canonical(monkeypatch):
    canonical = _packed_slice(
        [([[0, 0], [1, 0], [1, 1], [0, 1]], [(0, 100.0, False)])]
    )
    monkeypatch.setattr(
        profile_slice_geometry,
        "_build_canonical_profile_slice",
        lambda *_args, **_kwargs: pytest.fail("canonical geometry was rebuilt"),
    )

    shallow = _raster(canonical, z_max=0.5)
    deep = _raster(canonical, z_max=1.0)
    zoom = _raster(canonical, s_min=0.25, s_max=0.75, z_max=0.5)

    assert shallow.log10_rho.shape == deep.log10_rho.shape == zoom.log10_rho.shape
    assert shallow.diagnostics["visible_fragments"] == 1
    assert deep.diagnostics["visible_fragments"] == 1
    assert zoom.diagnostics["visible_fragments"] == 1


def test_render_resolution_does_not_mutate_canonical_source_data():
    canonical = _packed_slice(
        [([[0, 0], [1, 0], [1, 1], [0, 1]], [(7, 100.0, False)])]
    )
    source_ids = canonical.source_cell_ids.copy()

    low = _raster(canonical, width_px=8, height_px=5)
    high = _raster(canonical, width_px=32, height_px=20)

    assert low.log10_rho.shape == (5, 8)
    assert high.log10_rho.shape == (20, 32)
    assert canonical.source_cell_ids.tolist() == source_ids.tolist() == [7]


@pytest.mark.parametrize(
    "overrides",
    [
        {"s_min": 1.0, "s_max": 1.0},
        {"z_min": np.nan},
        {"width_px": 0},
        {"height_px": 1.5},
    ],
)
def test_canonical_raster_rejects_invalid_display_request(overrides):
    canonical = _packed_slice(
        [([[0, 0], [1, 0], [1, 1], [0, 1]], [(0, 100.0, False)])]
    )

    with pytest.raises(ValueError):
        _raster(canonical, **overrides)
