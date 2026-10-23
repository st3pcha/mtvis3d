"""D1 native source ownership, legacy numerical parity and consumer provenance."""
import base64
import copy
import hashlib
import json

import numpy as np
import pytest
from pyproj import Transformer

from mtvis import io_parsers
from mtvis.callbacks import model_building_callbacks as callbacks
from test_branch_data_ownership import (
    _export, _install_source, _invoke, _named, _prepare_values,
    _recommend_and_plan, _replace_cell, app,
)
from test_branch_physics_ownership import _preview


def _text(geographic=False):
    xs = [92.0 + i * .2 for i in range(7)] if geographic else [500000 + i * 1000 for i in range(7)]
    ys = [24.0 + i * .2 for i in range(5)] if geographic else [2700000 + i * 1000 for i in range(5)]
    return '\n'.join(f'{x} {y} {100 + 20 * i + 10 * j}'
                     for i, y in enumerate(ys) for j, x in enumerate(xs))


def _load(values, text, factor=2):
    source = io_parsers.read_topography_xyz_content(text, 'parity.xyz', source_only=True)
    values.update({'source-topography-store': source,
                   'source-topography-meta-store': source['meta'],
                   'regular-topography-decimation': factor, 'dhexa-topography-decimation': factor,
                   'regular-use-topography-checkbox': True, 'dhexa-use-topography-checkbox': True})
    original = copy.deepcopy(source)
    _regular(values)
    assert source == original
    return source


def _regular(values):
    topo, meta, *_ = _invoke('process_regular_topography', values)
    values.update({'topography-grid-store': topo, 'topography-meta-store': meta})
    return topo


@pytest.mark.parametrize('factor,shape', [(1, (5, 7)), (2, (2, 3)), (3, (5, 7)), (99, (5, 7))])
def test_decimator_exact_blocks_trimming_and_small_axis_fallback(factor, shape):
    x, y = np.arange(7., dtype=float), np.arange(5., dtype=float) * 10
    z = np.arange(35., dtype=float).reshape(5, 7)
    original = [a.copy() for a in (x, y, z)]
    xd, yd, zd = io_parsers._decimate_regular_grid(x, y, z, factor)
    assert zd.shape == shape
    if factor == 2:
        np.testing.assert_array_equal(xd, [.5, 2.5, 4.5])
        np.testing.assert_array_equal(yd, [5, 25])
        np.testing.assert_array_equal(zd, [[4, 6, 8], [18, 20, 22]])
    else:
        for actual, expected in zip((xd, yd, zd), original):
            np.testing.assert_array_equal(actual, expected)
    for actual, expected in zip((x, y, z), original):
        np.testing.assert_array_equal(actual, expected)


def test_decimator_special_values_and_parser_missing_node_policy():
    z = np.arange(16., dtype=float).reshape(4, 4)
    z[0, 0], z[0, 2] = np.nan, np.inf
    with np.errstate(invalid='ignore'):
        _, _, result = io_parsers._decimate_regular_grid(np.arange(4.), np.arange(4.), z, 2)
    assert np.isnan(result[0, 0]) and np.isposinf(result[0, 1])
    np.testing.assert_array_equal(result[1], [10.5, 12.5])
    source = io_parsers.read_topography_xyz_content(
        _text().replace('500000 2700000 100', '500000 2700000 nan'), source_only=True,
    )
    assert source['z_grid'][0][0] is None
    assert source['meta']['filled_nodes_count'] == 1
    assert np.all(np.isfinite(io_parsers.process_topography_source(source)['z_grid']))


@pytest.mark.parametrize('geographic,expected', [
    (False, '48c51a66ffcf568c3a698940b91fb302c8bb486a5f08b38276a4d4bcf284989b'),
    (True, '7e6f2ee08628ce4f27d51285951a699bab89620aba63e11c9599cc9e19459054'),
])
def test_effective_grid_exact_pre_d1_capture_including_metadata(geographic, expected):
    # Captured from unmodified pre-D1 io_parsers.py, not regenerated expectations.
    source = io_parsers.read_topography_xyz_content(_text(geographic), 'parity.xyz', source_only=True)
    original = copy.deepcopy(source)
    topo = io_parsers.process_topography_source(source, 2)
    legacy = copy.deepcopy(topo)
    assert legacy['meta'].pop('source_sha256') == source['meta']['source_sha256']
    assert hashlib.sha256(json.dumps(legacy, sort_keys=True).encode()).hexdigest() == expected
    same = io_parsers.process_topography_source(source, 1)
    np.testing.assert_array_equal(same['z_grid'], source['z_grid'])
    assert same['meta']['source_sha256'] == source['meta']['source_sha256']
    assert same['meta']['content_sha256'] != topo['meta']['content_sha256']
    assert source == original


def test_source_signature_includes_coordinate_interpretation():
    text = '\n'.join(f'{x} {y} {100 + x + y}' for y in range(2) for x in range(2))
    projected = io_parsers.read_topography_xyz_content(text, source_only=True)
    geographic = io_parsers.read_topography_xyz_content('# EPSG:4326\n' + text, source_only=True)
    for field in ('x_values', 'y_values', 'z_grid'):
        assert projected[field] == geographic[field]
    assert projected['meta']['source_sha256'] != geographic['meta']['source_sha256']
    outputs = [io_parsers.process_topography_source(source, 1) for source in (projected, geographic)]
    assert outputs[0]['meta']['content_sha256'] == outputs[1]['meta']['content_sha256']
    assert callbacks._dhexa_topography_provenance(True, outputs[0], None, 3, 3, .001) != callbacks._dhexa_topography_provenance(True, outputs[1], None, 3, 3, .001)


@pytest.mark.parametrize('method', ['upload', 'path', 'asc', 'grd'])
def test_import_parses_native_source_once_and_decimation_edits_do_not_reimport(monkeypatch, tmp_path, method):
    text = _text()
    if method == 'asc':
        text = '\n'.join(['ncols 7', 'nrows 5', 'xllcenter 500000', 'yllcenter 2700000',
                          'cellsize 1000', 'NODATA_value -9999'] +
                         [' '.join(str(100 + 20 * i + 10 * j) for j in range(7)) for i in range(4, -1, -1)])
    elif method == 'grd':
        text = '\n'.join(['DSAA', '7 5', '500000 506000', '2700000 2704000', '100 240'] +
                         [' '.join(str(100 + 20 * i + 10 * j) for j in range(7)) for i in range(5)])
    path = tmp_path / 'topography.xyz'
    path.write_text(text, encoding='utf-8')
    values = {'topography-upload': 'data:text/plain;base64,' + base64.b64encode(text.encode()).decode(),
              ('topography-upload', 'filename'): path.name, 'topography-path': str(path),
              'topography-big-file-checkbox': method == 'path', 'regular-topography-decimation': 2}
    calls, decimations = [], []
    parser, decimator = io_parsers.read_topography_xyz_content, io_parsers._decimate_regular_grid
    def parse(*args, **kwargs):
        calls.append(kwargs)
        return parser(*args, **kwargs)
    def decimate(*args):
        decimations.append(args[-1])
        return decimator(*args)
    _replace_cell(monkeypatch, _named('import_topography_xyz_callback')['callback'].__wrapped__,
                  'read_topography_xyz_content', parse)
    monkeypatch.setattr(io_parsers, '_decimate_regular_grid', decimate)
    source, meta, _, enabled = _invoke('import_topography_xyz_callback', values)
    assert enabled is True and len(calls) == 1 and calls[0]['source_only'] is True
    assert not decimations
    assert (meta['ny'], meta['nx']) == (5, 7)
    assert meta['source_kind'] == {'asc': 'esri_ascii', 'grd': 'surfer_ascii'}.get(method, 'regular_xyz')
    if method == 'path':
        assert meta['source_path'] == str(path)
    values.update({'source-topography-store': source, 'source-topography-meta-store': meta})
    before = copy.deepcopy(source)
    assert np.shape(_regular(values)['z_grid']) == (2, 3)
    values['regular-topography-decimation'] = 1
    assert np.shape(_regular(values)['z_grid']) == (5, 7)
    assert calls == [{'source_name': path.name, 'source_only': True}]
    assert decimations == [2] and source == before
    if method == 'path':
        path.write_text(text.replace('500000 2700000 100', '500000 2700000 101'), encoding='utf-8')
        replacement = _invoke('import_topography_xyz_callback', values)[0]
        assert replacement['meta']['source_sha256'] != meta['source_sha256']


def test_geographic_decimation_precedes_rectified_and_exact_point_projection():
    xs, ys = np.linspace(87, 93, 6), np.linspace(20, 28, 6)
    text = '\n'.join(f'{x} {y} {100 + i * 20 + j * 10}'
                     for i, y in enumerate(ys) for j, x in enumerate(xs))
    source = io_parsers.read_topography_xyz_content(text, source_only=True)
    topo = callbacks._effective_topography(source, 2)
    prepared, _ = callbacks._prepare_dhexa_topography(
        topo, {'projection_epsg': 32646}, [], lambda **kwargs: {},
    )
    xd, yd, zd = io_parsers._decimate_regular_grid(xs, ys, np.array(source['z_grid']), 2)
    transformer = Transformer.from_crs(4326, 32646, always_xy=True)
    expected_east, expected_north = transformer.transform(*np.meshgrid(xd, yd))
    np.testing.assert_array_equal(prepared['east_grid'], expected_east)
    np.testing.assert_array_equal(prepared['north_grid'], expected_north)
    np.testing.assert_array_equal(prepared['z_grid'], zd)
    east_first, north_first = transformer.transform(*np.meshgrid(xs, ys))
    average_after = lambda a: a.reshape(3, 2, 3, 2).mean(axis=(1, 3))
    assert np.max(np.abs(expected_east - average_after(east_first))) > 10
    assert np.max(np.abs(expected_north - average_after(north_first))) > 10
    rectified_east, _ = transformer.transform(xd, np.full(3, source['meta']['center_lat']))
    _, rectified_north = transformer.transform(np.full(3, source['meta']['center_lon']), yd)
    np.testing.assert_array_equal(topo['x_values'], rectified_east)
    np.testing.assert_array_equal(topo['y_values'], rectified_north)


@pytest.mark.parametrize('geographic', [False, True])
def test_full_consumers_order_independence_and_source_immutability(monkeypatch, geographic):
    _install_source(monkeypatch)
    values = _prepare_values()
    east, north = values['regular-origin-easting'], values['regular-origin-northing']
    xs = np.linspace(92.2, 93.4, 7) if geographic else np.linspace(east - 30000, east + 30000, 7)
    ys = np.linspace(24.2, 25.4, 5) if geographic else np.linspace(north - 30000, north + 30000, 5)
    text = '\n'.join(f'{x} {y} {100 + i * 20 + j * 10}'
                     for i, y in enumerate(ys) for j, x in enumerate(xs))
    source = _load(values, text)
    original, original_meta = copy.deepcopy(source), copy.deepcopy(values['source-topography-meta-store'])
    _recommend_and_plan(values)
    def regular():
        topo = _regular(values)
        preview = _preview(values)
        return topo, preview, _export('modem', values, monkeypatch)[0], _export('regular', values, monkeypatch)[0]
    def dhexa():
        return _export('dhexa', values, monkeypatch)[0]
    r1 = regular()
    assert source == original
    d1 = dhexa()
    assert source == original
    d2, r2 = dhexa(), regular()
    assert r1 == r2 and d1 == d2
    assert source == original and values['source-topography-meta-store'] == original_meta
    # Even fallback/factor=1 processing returns independent nested objects.
    fresh = callbacks._effective_topography(source, 1)
    fresh['x_values'][0] += 1
    fresh['z_grid'][0][0] += 1
    fresh['meta']['nx'] = 0
    assert source == original


def test_source_processed_hashes_coverage_origin_and_dhexa_freshness(monkeypatch, tmp_path):
    _install_source(monkeypatch)
    values = _prepare_values()
    source = _load(values, _text(True))
    original = copy.deepcopy(source)
    _recommend_and_plan(values)
    files, result = _export('dhexa', values, monkeypatch)
    values['dhexa-generated-metrics-store'] = result[2]
    assert 'stale' not in _invoke('update_dhexa_actual_metrics', values)
    provenance = result[2]['topography_provenance']
    assert provenance['source_sha256'] == source['meta']['source_sha256']
    preview = _preview(values)
    values['ws-preview-model-store'] = preview
    coverage, _ = _invoke('update_topography_coverage_for_current_model', values)
    assert 'model_x_min' in coverage and 'covers_model_extent' in coverage
    values['topography-meta-store'] = coverage
    assert source == original and 'stale' not in _invoke('update_dhexa_actual_metrics', values)
    values['dhexa-origin-easting'] += 1000
    assert 'stale' in _invoke('update_dhexa_actual_metrics', values)
    _recommend_and_plan(values)
    moved, result = _export('dhexa', values, monkeypatch)
    assert moved['topo.xyz'] != files['topo.xyz']
    assert result[2]['topography_provenance'] == provenance and source == original
    values['dhexa-generated-metrics-store'] = result[2]
    values['dhexa-topography-decimation'] = 1
    assert 'stale' in _invoke('update_dhexa_actual_metrics', values)
    _regular(values)
    changed, result = _export('dhexa', values, monkeypatch)
    assert result[2]['topography_provenance']['content_sha256'] != provenance['content_sha256']
    assert result[2]['topography_provenance']['source_sha256'] == provenance['source_sha256']
    executable = tmp_path / 'fingerprint.exe'
    executable.write_bytes(b'fingerprint only')
    assert callbacks._dhexa_geometry_fingerprint(moved, executable) != callbacks._dhexa_geometry_fingerprint(changed, executable)
    values['dhexa-generated-metrics-store'] = result[2]
    assert 'stale' not in _invoke('update_dhexa_actual_metrics', values)
    _load(values, _text(True).replace('92.0 24.0 100', '92.0 24.0 101'), factor=1)
    assert values['source-topography-meta-store']['source_sha256'] != provenance['source_sha256']
    assert 'stale' in _invoke('update_dhexa_actual_metrics', values)
    values['dhexa-use-topography-checkbox'] = False
    _, off = _export('dhexa', values, monkeypatch)
    values['dhexa-generated-metrics-store'] = off[2]
    values['dhexa-topography-decimation'] = 99
    assert off[2]['topography_provenance'] == {'enabled': False}
    assert 'stale' not in _invoke('update_dhexa_actual_metrics', values)


def test_callback_source_authority_and_derived_metadata_ownership():
    source_ids = {'source-topography-store', 'source-topography-meta-store'}
    writers = {key: [] for key in source_ids}
    for callback in app.callback_map.values():
        outputs = callback.get('output', [])
        for output in outputs if isinstance(outputs, list) else [outputs]:
            if output.component_id in writers:
                writers[output.component_id].append(callback['callback'].__wrapped__.__name__)
    assert writers == {key: ['import_topography_xyz_callback'] for key in source_ids}
    importer = _named('import_topography_xyz_callback')
    assert {d['id'] for d in importer['inputs']} == {'topography-upload', 'topography-path-btn', 'topography-path'}
    source = io_parsers.read_topography_xyz_content(_text(True), source_only=True)
    assert not any(k.startswith(('model_', 'station_', 'input_', 'topography_')) for k in source['meta'])
    assert not {'decimation_factor', 'content_sha256', 'center_east', 'center_north',
                'covers_station_extent', 'covers_model_extent', 'clipped_model_cells_estimate'} & source['meta'].keys()
    coverage = _named('update_topography_coverage_for_current_model')
    assert coverage['output'][0].component_id == 'topography-meta-store'
    d_inputs = {d['id'] for d in _named('update_dhexa_actual_metrics')['inputs']}
    d_states = {d['id'] for d in _named('generate_dhexa_femtic_mesh_callback')['state']}
    assert source_ids | {'dhexa-topography-decimation'} <= d_inputs & d_states
    assert not {'topography-grid-store', 'topography-meta-store'} & (d_inputs | d_states)
    for name in ('build_preview_model_store', 'generate_ws_model_callback', 'generate_regular_femtic_mesh_callback',
                 'update_model_building_map_from_preview'):
        consumer = _named(name)
        assert 'topography-grid-store' in {d['id'] for d in consumer['inputs'] + consumer['state']}
    slices = _named('update_ws_slice_figures')
    assert 'ws-preview-model-store' in {d['id'] for d in slices['inputs']}
