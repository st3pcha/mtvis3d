"""Presentation of completed 3D-tab text results; no geometry or loaded-data work."""

import copy
import json

from dash import Patch, html, no_update

from mtvis.i18n import message, render_message


def bound_text(value, target, *, locale="ru", title=None, **props):
    return html.Span(
        render_message(value, locale),
        id={"type": "vis-dynamic-text", "target": target},
        title=render_message(title, locale) or "",
        **{"data-i18n": json.dumps({"text": value, "title": title}, ensure_ascii=False)},
        **props,
    )


def station_status_message(observed, modelled):
    dataset = observed if observed is not None and observed.stations else modelled
    if dataset is None or not dataset.stations:
        return message("vis.stations.empty")
    return message("vis.stations.loaded", count=len(dataset.stations))


def localize_bound_children(value, locale):
    """Render only explicit text bindings in a completed HTML status result."""
    value = copy.deepcopy(value)

    def visit(node):
        if isinstance(node, list):
            for child in node:
                visit(child)
        elif isinstance(node, dict):
            props = node.get("props", {})
            if "data-i18n" in props:
                binding = json.loads(props["data-i18n"])
                props["children"] = render_message(binding["text"], locale)
                props["title"] = render_message(binding.get("title"), locale) or ""
            else:
                visit(props.get("children"))

    visit(value)
    return value or []


def combined_text_patch(*patches):
    result = Patch()
    changed = False
    for patch in patches:
        if patch is no_update:
            continue
        for operation in patch.to_plotly_json()["operations"]:
            node = result
            for part in operation["location"][:-1]:
                node = node[part]
            node[operation["location"][-1]] = operation["params"]["value"]
            changed = True
    return result if changed else no_update


def apply_text_patch(value, patch):
    if patch is not no_update:
        for operation in patch.to_plotly_json()["operations"]:
            node = value
            for part in operation["location"][:-1]:
                node = node[part]
            node[operation["location"][-1]] = operation["params"]["value"]
    return value
