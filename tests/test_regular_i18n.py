import base64
import copy
import io
from pathlib import Path
from types import SimpleNamespace
import zipfile

import pytest

from mtvis.app import app
from mtvis.callbacks import model_building_callbacks as builder
from test_model_builder_i18n import _call, _edi, _props, _upload
from test_startup_localization import _run_js
from test_visualization_dynamic_i18n import _bound_nodes, _post_text


@pytest.mark.parametrize("axis", ["x", "y", "z", "air"])
def test_regular_editor_add_remove_and_late_labels(axis):
    group = {"x": "pad-blocks-x", "y": "pad-blocks-y", "z": "vertical-blocks", "air": "air-blocks"}[axis]
    store = f"ws-{group}-store"
    container = f"ws-{group}-container"
    initial = [{"count": 8, "factor": 1.18}]
    added = _call(f"{store}.data", f"ws-{group}-add.n_clicks", {(store, "data"): initial})[store]["data"]
    assert len(added) == 2
    assert sum(row["count"] for row in added) == (18 if axis == "air" else 8)
    added[1]["factor"] = 1.25
    after_add = _call(f"{container}.children", f"{store}.data", {(store, "data"): added})
    removed = _call(f"{store}.data", f"ws-{group}-remove.n_clicks", {(store, "data"): added})[store]["data"]
    assert len(removed) == 1
    after_remove = _call(f"{container}.children", f"{store}.data", {(store, "data"): removed})
    assert len(after_remove[container]["children"]) == 1
    nodes = _bound_nodes(after_add[container]["children"])
    snapshot = copy.deepcopy(after_add)
    for locale in ("ru", "en", "ru"):
        expected = {node["id"]["target"]: node["data-i18n-presentation"][locale][0] for node in nodes}
        assert {k: v["children"] for k, v in _post_text(app, nodes, locale).items()} == expected
    assert after_add == snapshot

    _run_js("""
prepareLayout(input.layout);
index(input.layout);
assert.equal(propsById.get("ws-east-grid-title").children, "Y axis (east): core region and padding");
assert.equal(propsById.get("regular-include-magnetic").label, "Include magnetic transfer tensor M");
assert.equal(propsById.get("ws-femtic-export-title").children, "FEMTIC mesh export");
assert.equal(propsById.get("dhexa-vertical-title").children, "Vertical discretization");
assert.deepEqual(propsById.get("topography-ocean-mode").data, [
    {label:"No seawater", value:"none"}, {label:"Seawater", value:"sea"},
]);
const language = {value: "en"};
propsById.set("ui-language", language);
for (const [response, expected] of [[input.added, input.storeAdded], [input.removed, input.storeRemoved]]) {
    prepareResponse({}, response);
    const rows = response[input.container].children;
    for (const [i, row] of rows.entries()) {
        const [title, count, factor, range] = row.props.children.map(col => col.props.children.props);
        assert.equal(title.children.props.children, "Block " + (i + 1));
        assert.equal(count.label.props.children, "Cells");
        assert.equal(factor.label.props.children, "Growth factor");
        assert.deepEqual(count.id, {axis: input.axis, index: i, type: "ws-pad-block-count"});
        assert.equal(count.value, expected[i].count);
        assert.equal(factor.value, expected[i].factor);
        if (range) assert.match(range.children.props.children, /^cell size .* m · height .* m$/);
    }
}
""", layout=app.server.test_client().get("/_dash-layout").get_json(), saved='["en","ru"]',
        axis=axis, container=container, added=after_add, removed=after_remove, storeAdded=added, storeRemoved=removed)


def _regular_values(*, marine=False):
    edi = []
    for name, lat, lon in (("Пикет_A", 51.02, 5.83), ("SiteB", 51.06, 5.85)):
        text = base64.b64decode(_edi(name, lat, lon).split(",", 1)[1]).decode()
        if name == "Пикет_A":
            text = ('{\n"RH": {\n"FileName": "BASE01",\n"Latitude": 51.04,\n'
                    '"Longitude": 5.84,\n"Elevation": 0\n}\n}\n'
                    + text)
        edi.append(_upload(text.replace(
            ">END", ">TXR // 2\n0.1 0.1\n>TXI // 2\n0.03 0.03\n"
            ">MXXR // 2\n1 1\n>MXXI // 2\n0.1 0.2\n>END\n",
        )))
    raw_source = {("edi-upload", "contents"): edi, ("edi-upload", "filename"): ["данные_A.edi", "B.edi"]}
    source = _call("edi-import-status.children", "edi-upload.contents", raw_source)
    raw_relief = "\n".join(
        f"{lon} {lat} {160 + 15 * i + 20 * j if not marine else -80 + 40 * i + 25 * j}"
        for i, lon in enumerate((5.80, 5.84, 5.88))
        for j, lat in enumerate((51.00, 51.04, 51.08))
    )
    topo = _call("source-topography-store.data", "topography-upload.contents", {
        **_props(source),
        ("topography-upload", "contents"): _upload(raw_relief),
        ("topography-upload", "filename"): "рельеф.xyz",
    })
    values = {**raw_source, **_props(source), **_props(topo)}
    values.update(_props(_call("topography-grid-store.data", "source-topography-store.data", values)))
    values.update({
        ("regular-use-topography-checkbox", "checked"): True,
        ("ws-core-cell-size-x", "value"): 4500.0,
        ("ws-core-cell-size-y", "value"): 4500.0,
        ("ws-core-count-x", "value"): 2,
        ("ws-core-count-y", "value"): 2,
        **{(f"ws-margin-{side}-{axis}", "value"): 0 for side, axis in
           (("n", "x"), ("s", "x"), ("e", "y"), ("w", "y"))},
        ("ws-pad-first-x", "value"): 5000.0,
        ("ws-pad-first-y", "value"): 5000.0,
        ("ws-pad-blocks-x-store", "data"): [{"count": 2, "factor": 1.25}],
        ("ws-pad-blocks-y-store", "data"): [{"count": 2, "factor": 1.25}],
        ("ws-vertical-first", "value"): 200.0,
        ("ws-vertical-blocks-store", "data"): [{"count": 3, "factor": 1.2}],
        ("ws-air-blocks-store", "data"): [{"count": 2, "factor": 1.2}],
        ("ws-air-first-cell", "value"): 10.0,
        ("regular-period-min", "value"): 0.1,
        ("regular-period-max", "value"): 1.0,
        ("regular-include-tipper", "checked"): True,
        ("regular-include-magnetic", "checked"): True,
        ("regular-zxy-error-floor-value", "value"): 0.04,
        ("cov-create-enabled", "checked"): True,
        ("model-export-basename", "value"): "Старт.ws",
        ("ws-generate-button", "n_clicks"): 1,
        ("femtic-generate-button", "n_clicks"): 1,
    })
    return values


def test_regular_preview_diagnostics_and_recommendations_are_text_only(monkeypatch):
    values = _regular_values()
    recommendation = _call("regular-recommendations-store.data", "edi-stations-store.data", values)
    assert recommendation["regular-recommendations-store"]["data"]["vertical_first"] > 0
    preview = _call("ws-preview-model-store.data", "edi-stations-store.data", values)
    values.update(_props(preview))
    coverage = _call("topography-import-stats.children", "ws-preview-model-store.data", values)
    grid_info = _call("ws-total-cells-info.children", "ws-preview-model-store.data", values)
    assert coverage["topography-meta-store"]["data"]["clipped_model_cells_estimate"] > 0
    assert grid_info["ws-core-width-x-info"]["children"] == "9000.0"

    def forbidden(*args, **kwargs):
        pytest.fail("Language switch invoked topography or package generation")

    monkeypatch.setattr(builder, "_effective_topography", forbidden)
    monkeypatch.setattr(builder, "_run_make_dhexa_mesh_package", forbidden)
    before = copy.deepcopy(values)
    responses = {**coverage, **grid_info}
    nodes = _bound_nodes([props.get("children") for props in responses.values()])
    expected = [n["data-i18n-presentation"]["en"][0] for n in nodes]
    assert any("Coverage is missing" in text for text in expected)
    assert any("Maximum elevation difference" in text for text in expected)
    rendered = _post_text(app, nodes, "en")
    assert {v["children"] for v in rendered.values()} == set(expected)
    assert values == before
    _run_js("""
propsById.set("ui-language", {value:"en"});
prepareResponse({}, input.responses);
for (const props of Object.values(input.responses)) index(props.children);
assert.equal(propsById.get("regular-femtic-mesh-title").children, "Current Regular FEMTIC mesh");
const visible = [...propsById.values()].map(props => props.children).filter(text => typeof text === "string");
assert.ok(visible.some(text => text.includes("file edge values")));
assert.ok(visible.some(text => text.startsWith("Air layers: ")));
""", responses=responses)


def _archive_members(result):
    archive = io.BytesIO(base64.b64decode(result["femtic-package-download"]["data"]["content"]))
    with zipfile.ZipFile(archive) as package:
        return {name: package.read(name) for name in package.namelist()}


@pytest.mark.parametrize("with_relief", [False, True])
def test_regular_exports_use_identical_file_bytes_in_ru_and_en(monkeypatch, with_relief):
    def synthetic_generator(command, *, cwd, **kwargs):
        assert Path(command[0]).name == "makeDHexaMesh.exe"
        for name in ("mesh.dat", "resistivity_block_iter0.dat", "MeshData.vtk", "depth.vtk"):
            (cwd / name).write_bytes(b"CELLS 6 54\n" if name.endswith(".vtk") else name.encode("ascii"))
        return SimpleNamespace(returncode=0, stdout="synthetic generator output", stderr="")

    monkeypatch.setattr(builder, "subprocess", SimpleNamespace(run=synthetic_generator))
    land = _regular_values()
    sea = _regular_values(marine=True) if with_relief else land.copy()
    land[("regular-use-topography-checkbox", "checked")] = with_relief
    sea[("regular-use-topography-checkbox", "checked")] = with_relief
    replies = []
    for language in ("ru", "en"):
        locale = {("ui-language", "value"): language}
        _call("tab-model-building-label.children", "ui-language.value", locale)
        modem = _call("ws-generation-status.children", "ws-generate-button.n_clicks", {**sea, **locale})
        femtic = _call("femtic-generation-status.children", "femtic-generate-button.n_clicks", {**land, **locale})
        replies.append({**modem, **femtic})
    ru, en = replies
    for name in ("ws", "dat", "cov"):
        download = f"{name}-download"
        assert ru[download]["data"] == en[download]["data"]
        assert en[download]["data"]["filename"] == f"Старт.{name}"
    assert "Full_Interstation_TF" in en["dat-download"]["data"]["content"]
    members = _archive_members(en)
    assert _archive_members(ru) == members
    names = {"meshgen.inp", "observe.dat", "control.dat", "stations.csv", "obs_site.dat",
             "mesh.dat", "resistivity_block_iter0.dat", "MeshData.vtk", "makeDHexaMesh.log"}
    if with_relief:
        names.update(("topo.xyz", "depth.vtk"))
    assert names == members.keys()

    _run_js(r"""
for (const [i, locale] of ["ru", "en"].entries()) {
    propsById.set("ui-language", {value:locale});
    const response = input.replies[i];
    for (const id of ["ws-download", "dat-download", "cov-download", "femtic-package-download"]) {
        response[id].original = structuredClone(response[id].data);
    }
    prepareResponse({}, response);
    for (const props of Object.values(response)) index(props.children);
    assert.equal(propsById.get("regular-modem-export-0").children,
        (locale === "en" ? "Files: " : "Файлы: ") + "Старт.ws, Старт.dat, Старт.cov");
    const femtic = [...propsById.entries()].filter(([id]) => id.startsWith("regular-femtic-export-"));
    const text = femtic.map(([, props]) => props.children).join("\n");
    assert.match(text, locale === "en" ? /FEMTIC convention Z exp\(-iωt\)/ : /Конвенция FEMTIC Z exp\(-iωt\)/);
    if (locale === "en") {
        const modem = [...propsById.entries()].filter(([id]) => id.startsWith("regular-modem-export-"));
        assert.ok(modem.some(([, props]) => props.children.includes("fallback reference station BASE01")));
    }
    for (const props of Object.values(response)) if (props.original) assert.deepEqual(props.data, props.original);
}
""", replies=replies)


def test_regular_export_validation_and_partial_success_use_current_locale(monkeypatch):
    values = _regular_values()
    invalid = {
        **values, ("regular-impedance-mode", "value"): "none", ("regular-include-tipper", "checked"): False,
        ("regular-include-magnetic", "checked"): False,
    }

    def forbidden(*args, **kwargs):
        pytest.fail("Validation errors must prevent FEMTIC package generation")

    monkeypatch.setattr(builder, "_run_make_dhexa_mesh_package", forbidden)
    modem = _call("ws-generation-status.children", "ws-generate-button.n_clicks", invalid)
    femtic = _call("femtic-generation-status.children", "femtic-generate-button.n_clicks", invalid)
    assert {"ws-download", "cov-download"} <= modem.keys()
    assert "dat-download" not in modem and "femtic-package-download" not in femtic
    blocked = _call("ws-generation-status.children", "ws-generate-button.n_clicks", {
        **values, ("topography-meta-store", "data"): {"covers_station_extent": False},
    })
    bathymetry = _call("femtic-generation-status.children", "femtic-generate-button.n_clicks", _regular_values(marine=True))
    assert "femtic-package-download" not in bathymetry
    assert "не поддерживает батиметрию" in _bound_nodes(bathymetry)[0]["children"]
    _run_js("""
propsById.set("ui-language", {value:"en"});
for (const response of [input.partial, input.blocked]) {
    prepareResponse({}, response);
    for (const props of Object.values(response)) index(props.children);
}
assert.match(propsById.get("regular-femtic-error-0").children, /No FEMTIC observe.dat sections selected/);
assert.match(propsById.get("regular-modem-error").children, /does not cover all stations/);
assert.ok([...propsById.values()].some(props => typeof props.children === "string" &&
    props.children.includes(".dat was not generated: No ModEM data blocks selected")));
prepareResponse({}, input.bathymetry);
index(input.bathymetry["femtic-generation-status"].children);
assert.match(propsById.get("regular-femtic-error-0").children, /does not support bathymetry/);
""", partial={**modem, **femtic}, blocked=blocked, bathymetry=bathymetry)
