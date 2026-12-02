"""Review raw Cyrillic message literals; this is a source guard, not a UI crawler.

Default scope complements the existing static layout and Plotly binding tests.
--all lists production candidates for manual classification; it does not declare
every Cyrillic string to be user-facing. English-only gaps need manual review.
"""

import argparse
import ast
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / "docs/ai/localization_message_inventory.json"
GUARDED_FILES = (
    "mtvis/callbacks/visualization_callbacks.py",
    "mtvis/callbacks/analysis_callbacks.py",
    "mtvis/sections_plotting.py",
    "mtvis/misfit_history.py",
    "mtvis/vtk_render.py",
    "mtvis/femtic_station_metadata.py",
    "mtvis/layout/nrms_tab_layout.py",
    "mtvis/layout/observed_curves_tab_layout.py",
    "mtvis/assets/localization.js",
    "mtvis/assets/slice_figure_fit.js",
    "mtvis/app_runtime.py",
    "mtvis/callbacks/model_building_callbacks.py",
    "mtvis/error_policy.py",
    "mtvis/dhexa_planner.py",
    "mtvis/femtic_export.py",
    "mtvis/io_parsers.py",
    "mtvis/layout/main_layout.py",
    "mtvis/model_building_helpers.py",
    "mtvis/plotly_views.py",
)
SCOPED_FUNCTIONS = {
    "mtvis/app_runtime.py": {"read_uploaded_edi_batch", "read_uploaded_modem_batch"},
    "mtvis/callbacks/model_building_callbacks.py": {
        "_topography_fill_message", "_topography_loaded_text", "_read_topography_disk_path",
        "_import_wave_sign_text", "_decode_uploaded_text_payload", "import_model_building_data_callback",
        "import_topography_xyz_callback", "process_regular_topography", "update_model_origin_geo_info",
        "update_dat_total_periods_label", "update_dhexa_preview_label", "update_model_building_map_from_preview",
        "update_ws_slice_figures", "empty_slices", "update_apparent_rho_figure", "empty_annotation",
        "_run_make_dhexa_mesh_package", "_run_make_dhexa_mesh_package_once",
        "topography_alignment_warning_text", "_air_overshoot_text", "topography_air_budget_text",
        "ocean_diagnostic_messages", "_topography_relief_extremes_text", "_topography_air_info_children",
        "_augment_topography_meta_with_model_coverage", "_topography_stats_children",
        "update_ws_grid_info", "generate_ws_model_callback", "_prepare_femtic_package_inputs",
        "generate_femtic_mesh_callback", "build_preview_model_store",
        "_dhexa_plan_summary", "_prepare_dhexa_topography", "update_dhexa_plan",
        "update_active_dhexa_plan", "update_obs_site_automatic_template", "update_active_obs_site_template",
        "update_dhexa_actual_metrics",
    },
    "mtvis/femtic_export.py": {
        "_positive_float", "build_femtic_rectangular_meshgen", "build_femtic_observe_data_from_stations",
        "build_femtic_obs_site",
    },
    "mtvis/io_parsers.py": {
        "project_stations_to_model_xy_m", "make_log_period_grid", "build_modem_ws_model_from_stations",
        "modem_ws_model_to_string", "modem_covariance_to_string", "build_modem_data_from_stations",
        "_normalize_impedance_export_mode", "_validate_modem_station_groups", "conflict",
    },
    "mtvis/layout/main_layout.py": {
        "_origin_controls", "_dhexa_physical_controls", "_data_configuration_panel", "_builder_graph_config",
        "_vertical_grid_panel", "build_app_layout [Regular]", "build_app_layout [D-Hexa]",
    },
    "mtvis/model_building_helpers.py": {
        "_make_air_block_editor_rows", "_make_padding_block_editor_rows",
        "_require_positive_float", "_require_positive_int", "_require_nonnegative_int",
    },
    "mtvis/plotly_views.py": {
        "_topography_raster_trace", "create_empty_edi_map_figure", "create_empty_mesh_slice_figure",
        "_draw_grid_slice", "create_edi_map_figure", "_add_dhexa_map_layers",
    },
    "mtvis/layout/nrms_tab_layout.py": {
        "_rms_settings", "_rms_label", "_rms_caption", "_rms_choices", "build_nrms_tab_layout",
        "_convergence_settings", "_misfit_history_settings", "_convergence_label", "_convergence_caption",
        "_convergence_text", "_convergence_options", "_optional_bounds", "_png_export_row",
        "build_convergence_tab_layout", "convergence_hint",
    },
}
LOCALIZED = {
    "localized_p1", "localized_curves", "localized_nrms", "localized_convergence",
    "localized_builder", "localized_regular", "localized_dhexa", "localized_final",
}
CYRILLIC = re.compile("[А-Яа-яЁё]")


def source_messages(path: Path) -> list[dict]:
    source = path.read_text(encoding="utf-8-sig")
    rows = []
    if path.suffix == ".js":
        values = [(i, "JavaScript", line.strip()) for i, line in enumerate(source.splitlines(), 1)
                  if not line.lstrip().startswith("//")]
    else:
        tree = ast.parse(source)
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        docstrings = {id(node.body[0].value) for node in ast.walk(tree)
                      if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                      and node.body and isinstance(node.body[0], ast.Expr)
                      and isinstance(node.body[0].value, ast.Constant)}
        values = []
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Constant, ast.JoinedStr)) or id(node) in docstrings:
                continue
            if isinstance(node, ast.Constant) and not isinstance(node.value, str):
                continue
            chain, parent = [], parents.get(node)
            while parent is not None:
                chain.append(parent)
                parent = parents.get(parent)
            if any(isinstance(parent, ast.JoinedStr) for parent in chain):
                continue
            calls = [parent.func for parent in chain if isinstance(parent, ast.Call)]
            if any(isinstance(call, ast.Name) and call.id == "print" or
                   isinstance(call, ast.Attribute) and isinstance(call.value, ast.Name)
                   and call.value.id in ("logger", "logging", "warnings")
                   for call in calls):
                continue
            scope = next((parent.name for parent in chain
                          if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef))), "module")
            if scope == "build_app_layout" and path.name == "main_layout.py":
                branch_scopes = {
                    ("dmc.TabsPanel", "value", "regular"): "Regular",
                    ("html.Div", "id", "regular-export-controls"): "Regular",
                    ("dmc.TabsPanel", "value", "dhexa"): "D-Hexa",
                }
                for parent in chain:
                    if not isinstance(parent, ast.Call):
                        continue
                    for keyword in parent.keywords:
                        if isinstance(keyword.value, ast.Constant):
                            marker = (ast.unparse(parent.func), keyword.arg, keyword.value.value)
                            if marker in branch_scopes:
                                scope = f"build_app_layout [{branch_scopes[marker]}]"
            text = ast.unparse(node) if isinstance(node, ast.JoinedStr) else node.value
            if "\n" in text and "function" in text:
                values.extend((node.lineno + i, scope + " [JavaScript]", line.strip())
                              for i, line in enumerate(text.splitlines()) if not line.lstrip().startswith("//"))
            else:
                values.append((node.lineno, scope, text))
    for line, scope, text in values:
        if CYRILLIC.search(text):
            rows.append({"file": path.relative_to(ROOT).as_posix(), "function": scope,
                         "text": text, "line": line})
    return rows


def signature(row: dict) -> tuple[str, str, str]:
    return row["file"], row["function"], row["text"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="List all production candidates for manual review")
    args = parser.parse_args()
    paths = sorted((ROOT / "mtvis").rglob("*.py")) + sorted((ROOT / "mtvis/assets").glob("*.js")) if args.all else [ROOT / name for name in GUARDED_FILES]
    rows = {
        signature(row): row for path in paths for row in source_messages(path)
        if args.all or row["file"] not in SCOPED_FUNCTIONS or row["function"] in SCOPED_FUNCTIONS[row["file"]]
    }
    if args.all:
        print(json.dumps(list(rows.values()), ensure_ascii=False, indent=2))
        return 0
    reviewed = json.loads(REVIEW.read_text(encoding="utf-8"))
    expected = {signature(row) for row in reviewed if row["classification"] not in LOCALIZED}
    for locale in ("ru", "en"):
        catalog = json.loads((ROOT / f"mtvis/locales/{locale}.json").read_text(encoding="utf-8"))
        for row in reviewed:
            if row["classification"] in LOCALIZED:
                for key in row["translation_keys"]:
                    if key not in catalog:
                        print(f"MISSING {locale} KEY: {key}")
                        return 1
    changes = set(rows) ^ expected
    for key in sorted(changes):
        print(("UNREVIEWED: " if key in rows else "STALE REVIEW: ") + " | ".join(key))
    if not changes:
        print(f"Reviewed {len(rows)} source fragments; no unreviewed localization changes.")
    return int(bool(changes))


if __name__ == "__main__":
    raise SystemExit(main())
