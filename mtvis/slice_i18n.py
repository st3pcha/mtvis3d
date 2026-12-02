"""Bound text for vertical sections and pseudosections; no geometry or data work."""

from dash import Patch, no_update

from mtvis.i18n import ACTIVE_LOCALES, render_message, resolve_locale, translate


def bind_slice_text(figure, end_labels, overrides, annotation_start) -> None:
    bindings = [
        {"path": ["layout", "xaxis", "title", "text"], "key": "distance"},
        {"path": ["layout", "yaxis", "title", "text"], "key": "slice.figure.depth"},
        {"path": ["data", 0, "colorbar", "title", "text"], "key": "rho"},
        {"path": ["data", 0, "hovertemplate"], "key": (
            "slice.figure.compact_hover" if "%{customdata:.3~r}" in (figure.data[0].hovertemplate or "")
            else "slice.figure.hover")},
    ]
    for index, trace in enumerate(figure.data):
        if trace.type == "scatter" and trace.name == "Пункты МТЗ":
            bindings.extend([
                {"path": ["data", index, "name"], "key": "points"},
                {"path": ["data", index, "hovertemplate"], "key": "slice.figure.station_hover"},
            ])
    compass = [point.strip() for point in translate("compass_points", "ru").split(",")]
    annotation_index = annotation_start
    for text, override in zip(end_labels or (), overrides):
        if text:
            if not (override or "").strip() and text in compass:
                bindings.append({"path": ["layout", "annotations", annotation_index, "text"],
                                 "key": "compass_points", "compass": compass.index(text)})
            annotation_index += 1
    bind_figure_text(figure, bindings)


def _binding_text(binding, locale):
    if "messages" in binding:
        return [render_message(source, locale) for source in binding["messages"]]
    text = render_message(binding, locale)
    if binding.get("wrap"):
        text = text.replace(" ", "<br>", 1)
    if "compass" in binding:
        text = f"<b>{text.split(',')[binding['compass']].strip()}</b>"
    return text


def bind_figure_text(figure, bindings) -> None:
    bindings = [
        {**binding, "presentation": {locale: _binding_text(binding, locale) for locale in ACTIVE_LOCALES}}
        for binding in bindings
    ]
    figure.update_layout(meta={**dict(figure.layout.meta or {}), "slice_text_bindings": bindings})


def _translations(bindings, locale):
    locale = resolve_locale(locale)
    for binding in bindings:
        text = (binding["presentation"][locale] if "presentation" in binding else _binding_text(binding, locale))
        yield binding["path"], text


def localize_slice_figure(figure, locale) -> None:
    """Apply text to a newly built figure before sending it to the client."""
    for path, text in _translations((figure.layout.meta or {}).get("slice_text_bindings", []), locale):
        node = figure
        for part in path[:-1]:
            node = node[part]
        node[path[-1]] = text


def slice_text_patch(figure, locale):
    """Patch only bound strings; leave live ranges, visibility and arrays alone."""
    if not figure:
        return no_update
    bindings = (figure.get("layout", {}).get("meta") or {}).get("slice_text_bindings", [])
    patch = Patch()
    changed = False
    for path, text in _translations(bindings, locale):
        current, target = figure, patch
        for part in path[:-1]:
            current, target = current[part], target[part]
        if current[path[-1]] != text:
            target[path[-1]] = text
            changed = True
    return patch if changed else no_update
