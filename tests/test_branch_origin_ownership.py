import base64
import copy
import inspect
from types import SimpleNamespace

import numpy as np
import pytest
from dash import no_update
from dash._utils import stringify_id

from mtvis.callbacks import model_building_callbacks as callbacks
from mtvis.femtic_obs_loader import load_femtic_obs_content
from mtvis.femtic_station_metadata import read_femtic_stations_csv
from mtvis.io_parsers import (
    _pick_node_safe_origin_shift, build_modem_data_from_stations,
    project_stations_to_model_xy_m, read_modem_content, read_topography_xyz_content,
)
from mtvis.model_building_helpers import stations_from_store_payload
from test_branch_data_ownership import (
    _capture_observe_selection, _export, _hash, _install_source, _dhexa_status, _invoke,
    _named, _prepare_values, _recommend_and_plan, _source, _use_pre_skin_depth_formula, app,
)
from test_branch_physics_ownership import _preview
from test_main_layout import _find_component_by_id


def _relief(values, kind):
    east, north = values['regular-origin-easting'], values['regular-origin-northing']
    xs, ys = (
        ([east - 20000, east, east + 20000], [north - 20000, north, north + 20000])
        if kind == 'projected' else ([92.6, 92.8, 93.0], [24.6, 24.8, 25.0])
    )
    text = '\n'.join(
        f'{x} {y} {100 + i * 20 + j * 10}'
        for i, y in enumerate(ys) for j, x in enumerate(xs)
    )
    source = read_topography_xyz_content(text, source_name=f'phase-c-{kind}.xyz', source_only=True)
    values.update({'source-topography-store': source, 'source-topography-meta-store': source['meta'],
                   'regular-topography-decimation': 1, 'dhexa-topography-decimation': 1})
    topo = _invoke('process_regular_topography', values)[0]
    payload = {k: v.tolist() if hasattr(v, 'tolist') else v for k, v in topo.items()}
    values.update({'topography-grid-store': payload, 'topography-meta-store': payload['meta'],
                   'regular-use-topography-checkbox': True, 'dhexa-use-topography-checkbox': True})


# Production captures made before Phase C, including relief and predating stations.csv.
@pytest.mark.parametrize('kind,preview,modem,regular,dhexa', [
    ('projected', 'b7bb57f6b4a303b4627abd2fbb7071739bd53d5a523f10f1fdfcefec50977ad4',
     '149f46195813415a135f9468a90d51176423df516aee576d9b21bd885c3b7305',
     'df910712017d54113c46a46f86098ed367146b56703db507aacd6025f291c4d6',
     'd1c5e9c0eb585aae35f52d7d705b4a9856a031e4dbaa4389432911bafd2bb067'),
    ('geographic', 'a8c3725fa7989a59f804559dd298ccc0b14059765024168538f5330cd69d3de0',
     '4e17c438084e9c1044e8d89b808b55e2c3b99019f72729e59a5a573156df3613',
     '9fdb35df5c3d36b725e7ddfcbb4527604559fd5b7b4d994bc27918e63db88209',
     '7f907cfe5395675ac5b05014d66d2a7e190a1329bf8f5b0fa86c52ae1fd10ae0'),
])
def test_enabled_relief_exact_pre_phase_c_parity(monkeypatch, kind, preview, modem, regular, dhexa):
    _use_pre_skin_depth_formula(monkeypatch)
    _install_source(monkeypatch)
    values = _prepare_values()
    _relief(values, kind)
    assert _hash(_recommend_and_plan(values)) == '06cb7138eb40d9d52f9c31994190cf7839a9223c12dc6d314a336a5ed16c6a1b'
    assert _hash(_preview(values)) == preview
    for branch, expected in (('modem', modem), ('regular', regular), ('dhexa', dhexa)):
        files, _ = _export(branch, values, monkeypatch)
        if branch != 'modem':
            csv_text = files.pop('stations.csv')
            observed = load_femtic_obs_content(files['observe.dat'])
            metadata = read_femtic_stations_csv(csv_text, observed)
            assert not metadata.issues
            assert metadata.records.keys() == {
                (record['station_type'], record['femtic_id'])
                for record in observed.metadata['femtic_station_records']
            }
        assert _hash(files) == expected, branch


def _station_rows(text):
    # Production observe station headers: id, reference id, owner, X, Y.
    return np.array([list(map(float, row.split())) for row in text.splitlines()
                     if len(row.split()) == 5])


def _site_rows(text):
    lines = text.splitlines()
    rows, cursor = [], 1
    for _ in range(int(lines[0])):
        rows.append(list(map(float, lines[cursor].split())))
        cursor += 2 + int(lines[cursor + 1])
    assert lines[cursor:] == ['0']
    return np.array(rows)


@pytest.mark.parametrize('branch', ['regular', 'dhexa'])
@pytest.mark.parametrize('relief', [None, 'projected', 'geographic'])
def test_bidirectional_origin_isolation_translation_and_source_immutability(monkeypatch, tmp_path, branch, relief):
    _install_source(monkeypatch)
    selection = _capture_observe_selection(monkeypatch)
    values = _prepare_values()
    if relief:
        _relief(values, relief)
    source = copy.deepcopy(values['edi-stations-store'])
    source_meta = copy.deepcopy(values['model-building-meta-store'])
    topo = copy.deepcopy(values.get('topography-grid-store'))
    sibling = 'dhexa' if branch == 'regular' else 'regular'
    sibling_origin = [values[f'{sibling}-origin-{axis}'] for axis in ('easting', 'northing')]
    before = copy.deepcopy(_recommend_and_plan(values))
    old_preview = _preview(values)
    old_files = {b: _export(b, values, monkeypatch)[0] for b in ('modem', 'regular', 'dhexa')}
    _, generated = _export('dhexa', values, monkeypatch)
    values['dhexa-generated-metrics-store'] = generated[2]
    freshness = _dhexa_status(values)
    assert 'stale' not in freshness
    old_selection = copy.deepcopy(selection[-1])
    delta_east, delta_north = 1200., -2300.
    values[f'{branch}-origin-easting'] += delta_east
    values[f'{branch}-origin-northing'] += delta_north
    if branch == 'dhexa':
        # Immediate invalidation even before the plan callback has recomputed.
        assert 'stale' in _dhexa_status(values)
    after = _recommend_and_plan(values)
    new_preview = _preview(values)
    new_files = {b: _export(b, values, monkeypatch)[0] for b in ('modem', 'regular', 'dhexa')}
    assert source == values['edi-stations-store']
    assert source_meta == values['model-building-meta-store']
    assert topo == values.get('topography-grid-store')
    assert sibling_origin == [values[f'{sibling}-origin-{axis}'] for axis in ('easting', 'northing')]
    assert old_selection == selection[-1]
    owner = 0 if branch == 'regular' else 1
    assert before[1 - owner] == after[1 - owner]
    for key in ('station_spacing_m', 'vertical_first', 'vertical_count', 'target_depth_m',
                'target_padding_each_side_m', 'core_cell_size_x', 'core_cell_size_y'):
        assert before[owner][key] == after[owner][key]
    executable = tmp_path / 'fingerprint.exe'
    executable.write_bytes(b'fingerprint-only')
    fingerprint = lambda files: callbacks._dhexa_geometry_fingerprint(files, executable)
    if branch == 'regular':
        assert before[1:] == after[1:]
        assert old_files['dhexa'] == new_files['dhexa']
        assert fingerprint(old_files['dhexa']) == fingerprint(new_files['dhexa'])
        assert freshness == _dhexa_status(values)
        assert old_preview != new_preview
        assert old_files['modem'] != new_files['modem']
    else:
        assert old_preview == new_preview
        assert old_files['modem'] == new_files['modem']
        assert old_files['regular'] == new_files['regular']
        assert before[2] != after[2]
        assert fingerprint(old_files['dhexa']) != fingerprint(new_files['dhexa'])
        assert 'stale' in _dhexa_status(values)
        values['dhexa-generated-metrics-store'] = _export('dhexa', values, monkeypatch)[1][2]
        assert 'stale' not in _dhexa_status(values)
    old_rows = _station_rows(old_files[branch]['observe.dat'])
    new_rows = _station_rows(new_files[branch]['observe.dat'])
    np.testing.assert_array_equal(old_rows[:, :3], new_rows[:, :3])
    np.testing.assert_allclose(new_rows[:, 3:] - old_rows[:, 3:],
                               np.tile([-delta_north / 1000, -delta_east / 1000], (len(old_rows), 1)), atol=1e-6)
    old_dat = read_modem_content(old_files['modem']['data.dat'], units='m').stations
    new_dat = read_modem_content(new_files['modem']['data.dat'], units='m').stations
    if branch == 'regular' and not relief:
        assert [s.name for s in old_dat] == [s.name for s in new_dat]
        np.testing.assert_allclose([[s.x, s.y] for s in new_dat],
                                   np.array([[s.x, s.y] for s in old_dat]) - [delta_east, delta_north], atol=0.001)
    stations = stations_from_store_payload(source)
    old_center = np.array([before[owner]['local_origin_east'], before[owner]['local_origin_north']])
    new_center = np.array([after[owner]['local_origin_east'], after[owner]['local_origin_north']])
    absolute = np.array([[s.x, s.y] for s in stations])
    old_local, new_local = absolute - old_center, absolute - new_center
    np.testing.assert_allclose(new_local, old_local - [delta_east, delta_north])
    np.testing.assert_allclose(old_local + old_center, absolute)
    np.testing.assert_allclose(new_local + new_center, absolute)
    if branch == 'dhexa':
        sites_before, sites_after = _site_rows(old_files[branch]['obs_site.dat']), _site_rows(new_files[branch]['obs_site.dat'])
        np.testing.assert_allclose(sites_after - sites_before,
                                   np.tile([-delta_north / 1000, -delta_east / 1000, 0], (len(sites_before), 1)))
        assert len(sites_after) == len(old_selection['indices'])
        np.testing.assert_array_equal(sites_after[:, 2], 0)
    if relief:
        old_topo = np.loadtxt(old_files[branch]['topo.xyz'].splitlines())
        new_topo = np.loadtxt(new_files[branch]['topo.xyz'].splitlines())
        np.testing.assert_allclose(new_topo - old_topo,
                                   np.tile([-delta_north / 1000, -delta_east / 1000, 0], (len(old_topo), 1)), atol=1e-9)
        if branch == 'regular':
            # Regular coverage metadata is shared for now, but ignored by D provenance.
            coverage_values = dict(values, **{'ws-preview-model-store': new_preview})
            values['topography-meta-store'] = _invoke('update_topography_coverage_for_current_model', coverage_values)[0]
            assert freshness == _dhexa_status(values)


def _source_load(values, monkeypatch, kind):
    values.update({'edi-basemap-style': 'open-street-map', 'edi-station-label-mode': 'no_labels'})
    if kind == 'edi':
        texts = [
            '\n'.join([f'>HEAD\nDATAID="{s.name}"\nLAT={s.lat}\nLONG={s.lon}\nELEV=0',
                        '>FREQ // 4\n10 1 0.1 0.01', '>ZXYR // 4\n4 4 4 4',
                        '>ZXYI // 4\n2 2 2 2', '>ZYXR // 4\n-4 -4 -4 -4',
                        '>ZYXI // 4\n-2 -2 -2 -2', '>END'])
            for s in _source().stations
        ]
        upload = 'edi-upload'
        filenames = [f'{s.name}.edi' for s in _source().stations]
    else:
        dataset = _source()
        for s in dataset.stations:
            s.lat = s.lon = 0.
        texts = [build_modem_data_from_stations(stations=dataset.stations,
                 local_origin_east=0., local_origin_north=0., include_tipper=True)['text']]
        upload, filenames = 'model-building-dat-upload', ['local.dat']
    values[(upload, 'contents')] = ['data:text/plain;base64,' + base64.b64encode(t.encode()).decode() for t in texts]
    values[(upload, 'filename')] = filenames
    monkeypatch.setattr(callbacks, 'callback_context', SimpleNamespace(
        triggered_id=upload, triggered_prop_ids={f'{upload}.contents': upload}))
    c = _named('import_model_building_data_callback')
    result = _invoke('import_model_building_data_callback', values)
    assert len(result) == len(c['output'])
    values.update({o.component_id: v for o, v in zip(c['output'], result, strict=True)})


@pytest.mark.parametrize('kind,relief', [('edi', None), ('edi', 'geographic'),
                                        ('modem_dat', None), ('modem_dat', 'projected')])
def test_real_source_initialization_replacement_and_independent_local_frames(monkeypatch, kind, relief):
    values = _prepare_values()
    values.update({'regular-origin-easting': 900., 'regular-origin-northing': -800.,
                   'dhexa-origin-easting': 400., 'dhexa-origin-northing': -300.})
    _source_load(values, monkeypatch, kind)
    selection = _capture_observe_selection(monkeypatch)
    if relief:
        _relief(values, relief)
    frame = copy.deepcopy(values['model-building-meta-store']['source_coordinate_frame'])
    source = copy.deepcopy(values['edi-stations-store'])
    origins = [values[f'{b}-origin-{axis}'] for b in ('regular', 'dhexa') for axis in ('easting', 'northing')]
    assert origins[:2] == origins[2:] == [frame['default_origin_east'], frame['default_origin_north']]
    stations = stations_from_store_payload(source)
    if kind == 'modem_dat':
        assert origins == [0., 0., 0., 0.]
        assert frame['epsg'] is None and frame['kind'] == frame['method'] == 'local'
        assert sorted((s.x, s.y) for s in stations) == [(0., 0.), (0., 5000.), (5000., 0.), (5000., 5000.)]
    else:
        assert frame['epsg'] == 32646
        projected = project_stations_to_model_xy_m(stations, model_epsg=frame['epsg'])
        np.testing.assert_allclose([s.x for s in stations], projected['east'])
        np.testing.assert_allclose([s.y for s in stations], projected['north'])
    before = copy.deepcopy(_recommend_and_plan(values))
    old_files = {b: _export(b, values, monkeypatch)[0] for b in ('modem', 'regular', 'dhexa')}
    values['regular-origin-easting'] += 1200.
    values['regular-origin-northing'] -= 2300.
    after_regular = copy.deepcopy(_recommend_and_plan(values))
    assert source == values['edi-stations-store']
    assert before[1:] == after_regular[1:]
    assert old_files['dhexa'] == _export('dhexa', values, monkeypatch)[0]
    regular_files = {b: _export(b, values, monkeypatch)[0] for b in ('modem', 'regular')}
    values['dhexa-origin-easting'] -= 3400.
    values['dhexa-origin-northing'] += 4500.
    after_dhexa = _recommend_and_plan(values)
    assert after_regular[0] == after_dhexa[0]
    assert regular_files == {b: _export(b, values, monkeypatch)[0] for b in ('modem', 'regular')}
    for branch in ('regular', 'dhexa'):
        changed = _export(branch, values, monkeypatch)[0]
        delta = [-2.3, 1.2] if branch == 'regular' else [4.5, -3.4]
        old_rows, new_rows = _station_rows(old_files[branch]['observe.dat']), _station_rows(changed['observe.dat'])
        np.testing.assert_allclose(new_rows[:, 3:] - old_rows[:, 3:], -np.tile(delta, (len(old_rows), 1)), atol=1e-6)
        if branch == 'regular' and not relief:
            exported = read_modem_content(_export('modem', values, monkeypatch)[0]['data.dat'], units='m').stations
            local = np.array([[s.x, s.y] for s in exported])
            names = [s.name for s in exported]
        elif branch == 'dhexa':
            local = _site_rows(changed['obs_site.dat'])[:, [1, 0]] * 1000
            names = [selection[-1]['prepared_names'][i] for i in selection[-1]['indices']]
        else:
            # Regular topo-aware ModEM snaps to mesh cells; FEMTIC preparation
            # retains the direct branch localization before that transform.
            local = np.unique(new_rows[:, [4, 3]] * 1000, axis=0)
            selected = {selection[-1]['prepared_names'][i] for i in selection[-1]['indices']}
            names = [s.name for s in sorted(stations, key=lambda s: (s.x, s.y)) if s.name in selected]
        center = [values[f'{branch}-origin-easting'], values[f'{branch}-origin-northing']]
        by_name = {s.name: [s.x, s.y] for s in stations}
        np.testing.assert_allclose(local + center, [by_name[name] for name in names], atol=0.002, rtol=0)
    assert source == values['edi-stations-store']
    assert frame == values['model-building-meta-store']['source_coordinate_frame']
    assert after_dhexa[2]['initial_model'].get('projection_epsg') == frame['epsg']
    for c in app.callback_map.values():
        outputs = c.get('output', [])
        outputs = outputs if isinstance(outputs, list) else [outputs]
        for output in outputs:
            if output.component_id not in ('regular-origin-lat-info', 'dhexa-origin-lat-info'):
                continue
            args = [values[d['id']] for d in c['inputs']]
            actual = c['callback'].__wrapped__(*args)
            if kind == 'modem_dat':
                assert actual == ('-', '-')
            else:
                from pyproj import Transformer
                lon, lat = Transformer.from_crs(frame['epsg'], 4326, always_xy=True).transform(args[1], args[2])
                assert actual == (f'{lat:.6f}', f'{lon:.6f}')
    _source_load(values, monkeypatch, kind)
    assert [values[f'{b}-origin-{axis}'] for b in ('regular', 'dhexa') for axis in ('easting', 'northing')] == origins


def test_outdated_plan_cannot_generate_package_for_new_origin(monkeypatch):
    _install_source(monkeypatch)
    values = _prepare_values()
    _recommend_and_plan(values)
    values['dhexa-origin-easting'] += 1200.
    def forbidden(*args, **kwargs):
        pytest.fail('An outdated coordinate frame reached the package cache')
    monkeypatch.setattr(callbacks, '_run_make_dhexa_mesh_package', forbidden)
    result = _invoke('generate_dhexa_femtic_mesh_callback', values)
    assert result[0] is result[2] is no_update
    assert 'plan origin is outdated' in str(result[1])


def test_coalesced_origin_events_use_both_private_frames_without_writes(monkeypatch):
    values = _prepare_values()
    source = copy.deepcopy(values['edi-stations-store'])
    before = _recommend_and_plan(values)
    values.update({'regular-origin-easting': values['regular-origin-easting'] + 1200.,
                   'dhexa-origin-northing': values['dhexa-origin-northing'] - 2300.})
    controls = {key: value for key, value in values.items() if '-origin-' in key}
    monkeypatch.setattr(callbacks, 'callback_context', SimpleNamespace(
        triggered_id='regular-origin-easting', triggered_prop_ids={
            'regular-origin-easting.value': 'regular-origin-easting',
            'dhexa-origin-northing.value': 'dhexa-origin-northing',
        }))
    after = _recommend_and_plan(values)
    assert after[0]['local_origin_east'] == before[0]['local_origin_east'] + 1200.
    assert after[0]['local_origin_north'] == before[0]['local_origin_north']
    assert after[1]['local_origin_east'] == before[1]['local_origin_east']
    assert after[1]['local_origin_north'] == before[1]['local_origin_north'] - 2300.
    assert controls == {key: value for key, value in values.items() if '-origin-' in key}
    assert source == values['edi-stations-store']


def test_origin_callback_graph_writers_and_branch_panels():
    writers = {}
    legacy = {'ws-origin-easting', 'ws-origin-northing'}
    for c in app.callback_map.values():
        outputs = c.get('output', [])
        for output in outputs if isinstance(outputs, list) else [outputs]:
            writers.setdefault((stringify_id(output.component_id), output.component_property), []).append(c)
        assert not any(stringify_id(d['id']) in legacy for d in c['inputs'] + c['state'])
    assert [c['callback'].__wrapped__.__name__ for c in writers['edi-stations-store', 'data']] == ['import_model_building_data_callback']
    targets = {
        'regular': ['update_regular_recommendations', 'recalc_core_grid_from_cells_between_points',
                    'recalc_rho_dependent_recommendations', 'build_preview_model_store',
                    'generate_ws_model_callback', 'generate_regular_femtic_mesh_callback'],
        'dhexa': ['update_dhexa_recommendations', 'recalc_dhexa_vertical_recommendations',
                  'update_dhexa_plan', 'update_active_dhexa_plan', 'update_obs_site_automatic_template',
                  'update_active_obs_site_template', 'generate_dhexa_femtic_mesh_callback', 'update_dhexa_actual_metrics'],
    }
    tabs = _find_component_by_id(app.layout, 'mesh-strategy-tabs')
    panels = {c.value: c for c in tabs.children if c.__class__.__name__ == 'TabsPanel'}
    for branch, names in targets.items():
        sibling = 'dhexa' if branch == 'regular' else 'regular'
        forbidden = {f'{sibling}-origin-{axis}' for axis in ('easting', 'northing')}
        for axis in ('easting', 'northing'):
            component_id = f'{branch}-origin-{axis}'
            assert _find_component_by_id(panels[branch], component_id) is not None
            assert _find_component_by_id(panels[sibling], component_id) is None
            assert [c['callback'].__wrapped__.__name__ for c in writers[component_id, 'value']] == ['import_model_building_data_callback']
        for name in names:
            pending, seen = [_named(name)], set()
            while pending:
                c = pending.pop()
                if id(c) in seen:
                    continue
                seen.add(id(c))
                for dep in c['inputs'] + c['state']:
                    key = stringify_id(dep['id'])
                    assert key not in forbidden, (name, dep)
                    if key in {'edi-stations-store', 'model-building-meta-store', 'source-topography-store', 'source-topography-meta-store', 'topography-grid-store', 'topography-meta-store'}:
                        continue
                    if name == 'update_dhexa_actual_metrics' and key == 'ws-preview-model-store':
                        continue  # Comparison text only; never a D freshness predicate.
                    for writer in writers.get((key, dep['property']), []):
                        writer_name = writer['callback'].__wrapped__.__name__ if writer.get('callback') else ''
                        if writer_name in {'import_model_building_data_callback', 'update_apparent_rho_figure'}:
                            continue
                        pending.append(writer)
    importer = _named('import_model_building_data_callback')
    assert not any('origin-' in stringify_id(d['id']) for d in importer['inputs'] + importer['state'])
    for component_id in legacy:
        assert _find_component_by_id(app.layout, component_id) is None
    for axis in ('easting', 'northing'):
        r = _find_component_by_id(app.layout, f'regular-origin-{axis}').to_plotly_json()['props'].copy()
        d = _find_component_by_id(app.layout, f'dhexa-origin-{axis}').to_plotly_json()['props'].copy()
        r.pop('id'); d.pop('id')
        assert r == d


def test_empty_and_failed_import_preserves_branch_origins(monkeypatch):
    values = _prepare_values()
    values.update({'edi-upload': ['invalid'], 'edi-basemap-style': 'open-street-map'})
    monkeypatch.setattr(callbacks, 'callback_context', SimpleNamespace(triggered_id='edi-upload'))
    c = _named('import_model_building_data_callback')
    from mtvis.mt_data_structures import MTDataset
    from test_branch_data_ownership import _replace_cell
    _replace_cell(monkeypatch, c['callback'].__wrapped__, '_read_model_building_source_dataset',
                  lambda **kwargs: (MTDataset(stations=[]), 0, ['invalid'], 'edi', 'EDI'))
    result = _invoke('import_model_building_data_callback', values)
    assert len(result) == len(c['output'])
    for output, value in zip(c['output'], result, strict=True):
        if output.component_id in {f'{b}-origin-{axis}' for b in ('regular', 'dhexa') for axis in ('easting', 'northing')}:
            assert value is no_update
    assert _invoke('update_regular_recommendations', {}) is None
    assert _invoke('update_dhexa_recommendations', {}) is None


def test_node_safe_shift_is_private_derived_geometry(monkeypatch):
    _install_source(monkeypatch)
    values = _prepare_values()
    source = copy.deepcopy(values['edi-stations-store'])
    _, _, plan = _recommend_and_plan(values)
    regular = _preview(values)
    model = plan['initial_model']
    # Construct the exact private reference used before planning its coarse grid.
    from test_branch_data_ownership import _replace_cell
    function = _named('update_dhexa_plan')['callback'].__wrapped__
    builder = inspect.getclosurevars(function).nonlocals['_build_recommended_reference_model']
    parameters = values['dhexa-recommendations-store']
    reference = builder(stations_from_store_payload(source), parameters,
                        parameters['local_origin_east'], parameters['local_origin_north'])
    for index, (axis, margin) in enumerate((('x', 'n'), ('y', 'w'))):
        widths = np.asarray(reference['dx' if axis == 'x' else 'dy'])
        pad_count = parameters[f'horizontal_pad_count_{axis}']
        base_origin = (-0.5 * parameters[f'core_count_base_{axis}'] * parameters[f'core_cell_size_{axis}']
                       - parameters[f'margin_{margin}_{axis}'] * parameters[f'core_cell_size_{axis}'] - sum(widths[:pad_count]))
        coords = np.array([s[axis] for s in source]) - parameters['local_origin_east' if axis == 'x' else 'local_origin_north']
        shift, _ = _pick_node_safe_origin_shift(coords, widths, base_origin, parameters[f'core_cell_size_{axis}'])
        assert reference['origin'][index] == pytest.approx(base_origin + shift)
    assert [model['center_east'], model['center_north']] == [parameters['local_origin_east'], parameters['local_origin_north']]
    assert list(model['origin'][:2]) != [model['center_east'], model['center_north']]
    captured = []
    def capture(*args):
        result = builder(*args)
        captured.append(result)
        return result
    _replace_cell(monkeypatch, function, '_build_recommended_reference_model', capture)
    values['dhexa-origin-easting'] += 1200
    _recommend_and_plan(values)
    assert captured[0]['center_east'] == values['dhexa-origin-easting']
    assert regular == _preview(values)
    assert source == values['edi-stations-store']
