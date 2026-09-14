"""D2 private relief configuration through the registered production consumers."""
import base64
import copy
from types import SimpleNamespace

import numpy as np
import pytest
from dash import no_update
from pyproj import Transformer

from mtvis import io_parsers
from mtvis.callbacks import model_building_callbacks as callbacks
from test_branch_data_ownership import (
    _export, _install_source, _invoke, _named, _prepare_values,
    _recommend_and_plan, _replace_cell, app,
)
from test_branch_physics_ownership import _preview
from test_main_layout import _collect_component_ids, _find_component_by_id
from test_topography_source_ownership import _regular


def _setup(monkeypatch, geographic=False, factors=(1, 4), marine=False):
    _install_source(monkeypatch)
    values = _prepare_values()
    east, north = values['regular-origin-easting'], values['regular-origin-northing']
    xs = np.linspace(92.2, 93.4, 9) if geographic else np.linspace(east - 30000, east + 30000, 9)
    ys = np.linspace(24.2, 25.4, 9) if geographic else np.linspace(north - 30000, north + 30000, 9)
    text = '\n'.join(f'{x} {y} {(-100 if marine else 100) + i * 3 + j * 2}'
                     for i, y in enumerate(ys) for j, x in enumerate(xs))
    source = io_parsers.read_topography_xyz_content(text, 'd2.xyz', source_only=True)
    values.update({'source-topography-store': source, 'source-topography-meta-store': source['meta'],
                   'regular-use-topography-checkbox': True, 'dhexa-use-topography-checkbox': True,
                   'regular-topography-decimation': factors[0], 'dhexa-topography-decimation': factors[1],
                   'topography-ocean-mode': 'sea', 'topography-ocean-resistivity': .3,
                   'topography-ocean-fix-threshold': 1.})
    values['dhexa-origin-easting'] += 3500
    values['dhexa-origin-northing'] -= 2500
    _recommend_and_plan(values)
    return values


def _regular_outputs(values, monkeypatch):
    topo = _regular(values)
    preview = _preview(values)
    values['ws-preview-model-store'] = preview
    coverage = _invoke('update_topography_coverage_for_current_model', values)[0]
    values['topography-meta-store'] = coverage
    return copy.deepcopy((topo, preview, coverage, _export('modem', values, monkeypatch)[0],
                          _export('regular', values, monkeypatch)[0]))


def _dhexa_outputs(values, monkeypatch):
    files, result = _export('dhexa', values, monkeypatch)
    return files, result[2]['topography_provenance'], result[2]


@pytest.mark.parametrize('geographic', [False, True])
@pytest.mark.parametrize('factors', [(1, 4), (4, 1)])
def test_distinct_factors_orders_native_projection_and_origins(monkeypatch, geographic, factors):
    values = _setup(monkeypatch, geographic, factors)
    source = copy.deepcopy(values['source-topography-store'])
    source_meta = copy.deepcopy(values['source-topography-meta-store'])
    regular = _regular_outputs(values, monkeypatch)
    dhexa = _dhexa_outputs(values, monkeypatch)
    assert source == values['source-topography-store']
    assert dhexa[:2] == _dhexa_outputs(values, monkeypatch)[:2]
    assert regular == _regular_outputs(values, monkeypatch)
    assert source == values['source-topography-store'] and source_meta == values['source-topography-meta-store']
    assert regular[0]['meta']['content_sha256'] != dhexa[1]['content_sha256']
    assert regular[0]['meta']['source_sha256'] == dhexa[1]['source_sha256'] == source_meta['source_sha256']
    native_x = np.array(source['x_values'])
    native_y = np.array(source['y_values'])
    native_z = np.array(source['z_grid'])
    for branch, factor in zip(('regular', 'dhexa'), factors):
        xd, yd, zd = io_parsers._decimate_regular_grid(native_x, native_y, native_z, factor)
        effective = callbacks._effective_topography(values['source-topography-store'], values[f'{branch}-topography-decimation'])
        np.testing.assert_array_equal(effective['z_grid'], zd)
        if branch == 'regular':
            assert effective['meta']['content_sha256'] == regular[0]['meta']['content_sha256']
            assert regular[1]['center_east'] == values['regular-origin-easting']
            assert regular[1]['center_north'] == values['regular-origin-northing']
        else:
            assert effective['meta']['content_sha256'] == dhexa[1]['content_sha256']
            model = values['dhexa-active-plan-store']['initial_model']
            if geographic:
                east, north = Transformer.from_crs(4326, model['projection_epsg'], always_xy=True).transform(*np.meshgrid(xd, yd))
            else:
                east, north = np.meshgrid(xd, yd)
                np.testing.assert_array_equal(effective['x_values'], xd)
                np.testing.assert_array_equal(effective['y_values'], yd)
            rows = np.array([list(map(float, line.split())) for line in dhexa[0]['topo.xyz'].splitlines()])
            np.testing.assert_allclose(rows[:, 0], (north.ravel() - values['dhexa-origin-northing']) / 1000, atol=1e-8)
            np.testing.assert_allclose(rows[:, 1], (east.ravel() - values['dhexa-origin-easting']) / 1000, atol=1e-8)
            np.testing.assert_allclose(rows[:, 2], -zd.ravel() / 1000, atol=1e-8)


@pytest.mark.parametrize('geographic', [False, True])
@pytest.mark.parametrize('branch', ['regular', 'dhexa'])
def test_enable_independence_restore_and_disabled_factor_edit(monkeypatch, geographic, branch):
    values = _setup(monkeypatch, geographic)
    original = copy.deepcopy(values['source-topography-store'])
    regular = _regular_outputs(values, monkeypatch)
    dhexa = _dhexa_outputs(values, monkeypatch)
    values['dhexa-generated-metrics-store'] = dhexa[2]
    assert 'stale' not in _invoke('update_dhexa_actual_metrics', values)
    values[f'{branch}-use-topography-checkbox'] = False
    if branch == 'regular':
        off = _regular_outputs(values, monkeypatch)
        assert off[1] != regular[1] and off[3] != regular[3]
        assert _dhexa_outputs(values, monkeypatch)[:2] == dhexa[:2]
        assert values['dhexa-use-topography-checkbox'] is True
        assert 'stale' not in _invoke('update_dhexa_actual_metrics', values)
    else:
        assert 'stale' in _invoke('update_dhexa_actual_metrics', values)
        off = _dhexa_outputs(values, monkeypatch)
        assert off[1] == {'enabled': False} and 'topo.xyz' not in off[0]
        assert _regular_outputs(values, monkeypatch) == regular
        assert values['regular-use-topography-checkbox'] is True
        values['dhexa-generated-metrics-store'] = off[2]
        values['dhexa-topography-decimation'] = 2
        assert _dhexa_outputs(values, monkeypatch)[:2] == off[:2]
        assert 'stale' not in _invoke('update_dhexa_actual_metrics', values)
    values[f'{branch}-use-topography-checkbox'] = True
    if branch == 'regular':
        assert _regular_outputs(values, monkeypatch) == regular
        values['regular-use-topography-checkbox'] = False
        values['regular-topography-decimation'] = 2
        _regular(values)
        assert _preview(values) == off[1]
        assert _export('modem', values, monkeypatch)[0] == off[3]
        assert _export('regular', values, monkeypatch)[0] == off[4]
        values['regular-use-topography-checkbox'] = True
        assert _regular_outputs(values, monkeypatch)[0]['meta']['decimation_factor'] == 2
    else:
        assert _dhexa_outputs(values, monkeypatch)[1]['decimation_factor'] == 2
        values['dhexa-topography-decimation'] = 4
        assert _dhexa_outputs(values, monkeypatch)[:2] == dhexa[:2]
    assert values['source-topography-store'] == original


@pytest.mark.parametrize('geographic', [False, True])
@pytest.mark.parametrize('branch', ['regular', 'dhexa'])
def test_decimation_bidirectional_outputs_provenance_and_fingerprint(monkeypatch, tmp_path, geographic, branch):
    values = _setup(monkeypatch, geographic)
    source = copy.deepcopy(values['source-topography-store'])
    regular = _regular_outputs(values, monkeypatch)
    dhexa = _dhexa_outputs(values, monkeypatch)
    values['dhexa-generated-metrics-store'] = dhexa[2]
    executable = tmp_path / 'fingerprint.exe'
    executable.write_bytes(b'fingerprint only')
    fingerprint = callbacks._dhexa_geometry_fingerprint(dhexa[0], executable)
    values[f'{branch}-topography-decimation'] = 2
    after_regular = _regular_outputs(values, monkeypatch)
    after_dhexa = _dhexa_outputs(values, monkeypatch)
    if branch == 'regular':
        assert after_regular[0]['meta']['content_sha256'] != regular[0]['meta']['content_sha256']
        assert after_regular[1] != regular[1] and after_regular[3] != regular[3]
        assert after_dhexa[:2] == dhexa[:2]
        assert callbacks._dhexa_geometry_fingerprint(after_dhexa[0], executable) == fingerprint
        assert 'stale' not in _invoke('update_dhexa_actual_metrics', values)
    else:
        assert after_regular == regular
        assert after_dhexa[0]['topo.xyz'] != dhexa[0]['topo.xyz']
        assert after_dhexa[1]['content_sha256'] != dhexa[1]['content_sha256']
        assert callbacks._dhexa_geometry_fingerprint(after_dhexa[0], executable) != fingerprint
        assert 'stale' in _invoke('update_dhexa_actual_metrics', values)
        values['dhexa-generated-metrics-store'] = after_dhexa[2]
        assert 'stale' not in _invoke('update_dhexa_actual_metrics', values)
    assert source == values['source-topography-store']


@pytest.mark.parametrize('enabled', [(True, True), (True, False), (False, True), (False, False)])
def test_source_replacement_preserves_private_preferences(monkeypatch, enabled):
    values = _setup(monkeypatch)
    for branch, flag in zip(('regular', 'dhexa'), enabled):
        values[f'{branch}-use-topography-checkbox'] = flag
    regular = _regular_outputs(values, monkeypatch)
    dhexa = _dhexa_outputs(values, monkeypatch)
    values['dhexa-generated-metrics-store'] = dhexa[2]
    preferences = {k: v for k, v in values.items() if isinstance(k, str) and k.startswith(('regular-', 'dhexa-')) and 'topography' in k}
    source = copy.deepcopy(values['source-topography-store'])
    xs, ys, zs = source['x_values'], source['y_values'], source['z_grid']
    text = '\n'.join(f'{x} {y} {zs[i][j] + 30}' for i, y in enumerate(ys) for j, x in enumerate(xs))
    values['topography-upload'] = 'data:text/plain;base64,' + base64.b64encode(text.encode()).decode()
    values[('topography-upload', 'filename')] = 'replacement.xyz'
    replacement, meta, *_ = _invoke('import_topography_xyz_callback', values)
    values.update({'source-topography-store': replacement, 'source-topography-meta-store': meta})
    assert preferences == {k: values[k] for k in preferences}
    assert meta['source_sha256'] != source['meta']['source_sha256']
    after_regular = _regular_outputs(values, monkeypatch)
    assert after_regular[0]['meta']['content_sha256'] != regular[0]['meta']['content_sha256']
    assert (after_regular[1] != regular[1]) == enabled[0]
    after_dhexa = _dhexa_outputs(values, monkeypatch)
    assert ('stale' in _invoke('update_dhexa_actual_metrics', values)) == enabled[1]
    if enabled[1]:
        assert after_dhexa[0]['topo.xyz'] != dhexa[0]['topo.xyz']
        assert after_dhexa[1]['source_sha256'] == meta['source_sha256']
    else:
        assert after_dhexa[1] == {'enabled': False}


def test_advanced_relief_configuration_independence(monkeypatch):
    values = _setup(monkeypatch)
    _regular_outputs(values, monkeypatch)
    dhexa = _dhexa_outputs(values, monkeypatch)
    values['dhexa-generated-metrics-store'] = dhexa[2]
    values.update({'topography-sampling-mode': 'bilinear', 'topography-land-taper-north-cells': 1,
                   'topography-land-taper-south-cells': 2, 'topography-land-taper-east-cells': 1,
                   'topography-land-taper-west-cells': 2, 'topography-ocean-mode': 'none',
                   'topography-ocean-resistivity': .5, 'topography-ocean-fix-threshold': .8,
                   'topography-ocean-station-position': 'seafloor', 'topography-air-resistivity': '1e10',
                   'ws-air-first-cell': 50.})
    regular = _regular_outputs(values, monkeypatch)
    assert _dhexa_outputs(values, monkeypatch)[:2] == dhexa[:2]
    assert 'stale' not in _invoke('update_dhexa_actual_metrics', values)
    for field, value, provenance_field in [('max-points', 5, 'max_points'),
                                            ('search-radius', 4., 'search_radius_km'),
                                            ('epsilon', .002, 'epsilon_km')]:
        values[f'dhexa-topography-{field}'] = value
        assert 'stale' in _invoke('update_dhexa_actual_metrics', values)
        changed = _dhexa_outputs(values, monkeypatch)
        assert changed[1][provenance_field] == value
        assert changed[1]['decimation_factor'] == 4
        assert changed[0]['topo.xyz'] == dhexa[0]['topo.xyz']
        assert changed[0]['meshgen.inp'] != dhexa[0]['meshgen.inp']
        assert _regular_outputs(values, monkeypatch) == regular
        values['dhexa-generated-metrics-store'] = changed[2]
        assert 'stale' not in _invoke('update_dhexa_actual_metrics', values)


def test_regular_marine_materials_do_not_enable_dhexa_bathymetry(monkeypatch):
    values = _setup(monkeypatch, marine=True)
    _regular(values)
    preview = _preview(values)
    assert preview is not None
    assert _export('modem', values, monkeypatch)[0]['model.ws']
    captured = []
    monkeypatch.setattr(callbacks, '_run_make_dhexa_mesh_package', lambda *args, **kwargs: captured.append(args))
    result = _invoke('generate_dhexa_femtic_mesh_callback', values)
    assert result[0] is no_update and 'bathymetry' in str(result[1]) and not captured


def test_recursive_callback_ownership_source_and_display_boundaries():
    source_ids = {'edi-stations-store', 'model-building-meta-store', 'model-building-source-kind',
                  'source-topography-store', 'source-topography-meta-store'}
    producers = {}
    for callback in app.callback_map.values():
        output = callback.get('output', [])
        for item in output if isinstance(output, list) else [output]:
            producers.setdefault(item.component_id, []).append(callback)
    def ancestors(name):
        result, seen = set(), set()
        def visit(callback):
            callback_name = callback['callback'].__wrapped__.__name__
            if callback_name in seen:
                return
            seen.add(callback_name)
            for dep in callback['inputs'] + callback['state']:
                key = dep['id']
                if not isinstance(key, str):
                    continue
                if callback_name == 'update_dhexa_actual_metrics' and key == 'ws-preview-model-store':
                    continue  # Comparison text only, excluded from the freshness predicate.
                result.add(key)
                if key not in source_ids:
                    for producer in producers.get(key, []):
                        visit(producer)
        visit(_named(name))
        return result
    regular_controls = {'regular-use-topography-checkbox', 'regular-topography-decimation',
                        'topography-sampling-mode', 'topography-ocean-mode', 'topography-ocean-resistivity',
                        'topography-ocean-fix-threshold', 'topography-ocean-station-position', 'topography-air-resistivity',
                        'ws-air-mode', 'ws-air-first-cell', 'ws-air-blocks-store'}
    regular_controls |= {f'topography-land-taper-{side}-cells' for side in ('north', 'south', 'east', 'west')}
    d_controls = {'dhexa-use-topography-checkbox', 'dhexa-topography-decimation', 'dhexa-topography-max-points',
                  'dhexa-topography-search-radius', 'dhexa-topography-epsilon'}
    for name in ('generate_dhexa_femtic_mesh_callback', 'update_dhexa_actual_metrics'):
        deps = ancestors(name)
        assert not deps & (regular_controls | {'topography-grid-store', 'topography-meta-store'}), (name, deps)
        assert d_controls <= deps
    for name in ('process_regular_topography', 'build_preview_model_store', 'update_topography_coverage_for_current_model',
                 'generate_ws_model_callback', 'generate_regular_femtic_mesh_callback'):
        assert not ancestors(name) & d_controls, name
    for key in d_controls | {'regular-use-topography-checkbox', 'regular-topography-decimation'}:
        assert key not in producers  # No source replacement or sibling callback resets preferences.
    for key in ('source-topography-store', 'source-topography-meta-store'):
        assert [c['callback'].__wrapped__.__name__ for c in producers[key]] == ['import_topography_xyz_callback']
    for name in ('update_model_building_map_from_preview', 'update_ws_slice_figures'):
        outputs = _named(name)['output']
        outputs = outputs if isinstance(outputs, list) else [outputs]
        assert not {o.component_id for o in outputs} & (source_ids | regular_controls | d_controls)


def test_ui_private_controls_and_single_shared_source():
    tabs = _find_component_by_id(app.layout, 'mesh-strategy-tabs')
    panels = {p.value: p for p in tabs.children if p.__class__.__name__ == 'TabsPanel'}
    all_ids = _collect_component_ids(app.layout)
    assert not {'use-topography-checkbox', 'topography-decimation'} & all_ids
    for branch, panel in panels.items():
        sibling = 'dhexa' if branch == 'regular' else 'regular'
        ids = _collect_component_ids(panel)
        assert {f'{branch}-use-topography-checkbox', f'{branch}-topography-decimation'} <= ids
        assert not {f'{sibling}-use-topography-checkbox', f'{sibling}-topography-decimation'} & ids
        assert not {'topography-upload', 'topography-path', 'topography-big-file-checkbox'} & ids
        assert _find_component_by_id(panel, f'{branch}-use-topography-checkbox').checked is False
        assert _find_component_by_id(panel, f'{branch}-topography-decimation').value == 1
    regular_only = {'topography-sampling-mode', 'topography-ocean-mode', 'topography-ocean-resistivity',
                    'topography-ocean-fix-threshold', 'topography-ocean-station-position',
                    'topography-air-resistivity', 'ws-air-mode', 'ws-air-first-cell'}
    regular_only |= {f'topography-land-taper-{side}-cells' for side in ('north', 'south', 'east', 'west')}
    assert regular_only <= _collect_component_ids(panels['regular'])
    assert not regular_only & _collect_component_ids(panels['dhexa'])
    def count(component, key):
        children = getattr(component, 'children', [])
        children = children if isinstance(children, (list, tuple)) else [children]
        return int(getattr(component, 'id', None) == key) + sum(count(c, key) for c in children)
    for key in ('topography-upload', 'topography-path', 'source-topography-store', 'source-topography-meta-store',
                'regular-use-topography-checkbox', 'regular-topography-decimation',
                'dhexa-use-topography-checkbox', 'dhexa-topography-decimation'):
        assert count(app.layout, key) == 1


def test_routed_map_uses_d_effective_source_and_ignores_sibling_display_events(monkeypatch):
    values = _setup(monkeypatch)
    _regular_outputs(values, monkeypatch)
    values.update({'mesh-strategy-tabs': 'dhexa', 'show-topography-raster-checkbox': True})
    fn = _named('update_model_building_map_from_preview')['callback'].__wrapped__
    captured = []
    _replace_cell(monkeypatch, fn, 'create_edi_map_figure', lambda *args, **kwargs: captured.append(kwargs) or {})
    monkeypatch.setattr(callbacks, 'callback_context', SimpleNamespace(triggered_id='mesh-strategy-tabs'))
    _invoke('update_model_building_map_from_preview', values)
    assert captured[-1]['topography_grid']['meta']['decimation_factor'] == 4
    for tab, trigger in [('dhexa', 'topography-grid-store'), ('regular', 'dhexa-topography-decimation')]:
        values['mesh-strategy-tabs'] = tab
        monkeypatch.setattr(callbacks, 'callback_context', SimpleNamespace(triggered_id=trigger))
        with pytest.raises(callbacks.dash.exceptions.PreventUpdate):
            _invoke('update_model_building_map_from_preview', values)
