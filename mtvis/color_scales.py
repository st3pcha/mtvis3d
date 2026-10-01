"""Единый список цветовых шкал для вкладок «Визуализация» и «2D срезы».

Каждая шкала - список узлов [позиция 0..1, "#rrggbb"]. Из этого списка
строятся plotly-шкала 2D срезов (узлы редактора шкалы), matplotlib-шкала
цветовой шкалы 3D-вида и цвета ячеек 3D-вида (vtk.js получает готовые RGB).
"""

import numpy as np
from matplotlib.colors import LinearSegmentedColormap, to_hex

from mtvis.vtk_color_maps import _PRESETS as _VTK_PRESETS


def _stops_from_vtk_rgbpoints(rgb_points):
    points = [rgb_points[i : i + 4] for i in range(0, len(rgb_points), 4)]
    x0, x1 = float(points[0][0]), float(points[-1][0])
    stops = []
    for x, r, g, b in points:
        position = (float(x) - x0) / (x1 - x0)
        if stops and position <= stops[-1][0]:
            # Узлы редактора должны строго возрастать (в vtk.js бывают
            # совпадающие позиции - резкий переход между близкими цветами).
            position = stops[-1][0] + 1e-3
        stops.append([round(position, 6), to_hex((r, g, b))])
    return stops


SCALES = {name: _stops_from_vtk_rgbpoints(points) for name, points in _VTK_PRESETS.items()}
SCALES.update(
    {
        # Former 2D-slice «Радуга» / «Сине-бело-красная», in reversed order.
        "Rainbow": [
            [0.0, "#69228d"], [0.12, "#0d1465"], [0.23, "#2b4891"], [0.34, "#69afcf"],
            [0.45, "#99ffff"], [0.56, "#bcdd7a"], [0.67, "#feff6e"], [0.78, "#ffb730"],
            [0.89, "#ff7d56"], [1.0, "#ab1212"],
        ],
        "Blue-White-Red": [
            [0.0, "#1d0361"], [0.16, "#2e5aa2"], [0.33, "#aad9e5"], [0.5, "#ffffff"],
            [0.66, "#f9c4d3"], [0.83, "#c01046"], [1.0, "#621603"],
        ],
        "haxby": [
            [0.0, "#0a0079"], [0.032258, "#280096"], [0.064516, "#1405af"], [0.096774, "#000ac8"],
            [0.129032, "#0019d4"], [0.16129, "#0028e0"], [0.193548, "#1a66f0"], [0.225806, "#0d81f8"],
            [0.258065, "#19afff"], [0.290323, "#32beff"], [0.322581, "#44caff"], [0.354839, "#61e1f0"],
            [0.387097, "#6aebe1"], [0.419355, "#7cebc8"], [0.451613, "#8aecae"], [0.483871, "#acf5a8"],
            [0.516129, "#cdffa2"], [0.548387, "#dff58d"], [0.580645, "#f0ec79"], [0.612903, "#f7d768"],
            [0.645161, "#ffbd57"], [0.677419, "#ffa045"], [0.709677, "#f4754b"], [0.741935, "#ee504e"],
            [0.774194, "#ff5a5a"], [0.806452, "#ff7c7c"], [0.83871, "#ff9e9e"], [0.870968, "#f5b3ae"],
            [0.903226, "#ffc4c4"], [0.935484, "#ffd7d7"], [0.967742, "#ffebeb"], [1.0, "#fffefd"],
        ],
        "BgR": [
            [0.0, "#00009f"], [0.16666667, "#152aea"], [0.33333333, "#5aa4ff"], [0.5, "#dfdfdf"],
            [0.66666667, "#ff8f9c"], [0.83333333, "#da0000"], [1.0, "#9f0000"],
        ],
        "logS": [
            [0.0, "#00002b"], [0.14285714, "#001472"], [0.28571429, "#00ffff"], [0.42857143, "#99cc33"],
            [0.57142857, "#ffff00"], [0.71428571, "#ff6600"], [0.85714286, "#a40b00"], [1.0, "#2b0000"],
        ],
        "Sediments": [
            [0.0, "#e6e6e6"], [0.07692308, "#d7b0ff"], [0.15384615, "#99e8a4"], [0.23076923, "#99cc33"],
            [0.30769231, "#fefe67"], [0.38461538, "#fedf4f"], [0.46153846, "#ffb730"], [0.53846154, "#ffa23e"],
            [0.61538462, "#ff6666"], [0.69230769, "#e04747"], [0.76923077, "#ab1212"], [0.84615385, "#981b0d"],
            [0.92307692, "#46250d"], [1.0, "#191919"],
        ],
        "Sediments_2": [
            [0.0, "#f0f0ee"], [0.06, "#d5c5e1"], [0.13, "#a9d7be"], [0.2, "#87b56a"],
            [0.28, "#e2d67c"], [0.36, "#f2bf6f"], [0.44, "#f4a57e"], [0.52, "#ed8572"],
            [0.6, "#d86066"], [0.68, "#be3e54"], [0.76, "#972d43"], [0.84, "#78342f"],
            [0.92, "#50362b"], [1.0, "#252526"],
        ],
        "Sediments_3": [
            [0.0, "#eeefed"], [0.06, "#d4c5e0"], [0.13, "#a8d5ba"], [0.2, "#84b568"],
            [0.28, "#dcd773"], [0.36, "#ebc060"], [0.44, "#ef9e5c"], [0.52, "#e77e5c"],
            [0.6, "#d35b5b"], [0.68, "#b7424c"], [0.76, "#8f3039"], [0.84, "#74372a"],
            [0.92, "#4c3627"], [1.0, "#262626"],
        ],
        "Sediments_4": [
            [0.0, "#f4f4f1"], [0.06, "#cdbee0"], [0.13, "#97d2b5"], [0.2, "#69a867"],
            [0.28, "#d2cc5c"], [0.36, "#ebb549"], [0.44, "#f28f49"], [0.52, "#e5694c"],
            [0.6, "#ca464c"], [0.68, "#aa3145"], [0.76, "#852938"], [0.84, "#683127"],
            [0.92, "#443126"], [1.0, "#1f2122"],
        ],
    }
)

# Один и тот же список (имена и порядок) в обеих вкладках.
# Шкала по умолчанию в обеих вкладках.
DEFAULT_SCALE = "logS"
SCALE_OPTIONS = [{"value": name, "label": name} for name in SCALES]


def default_nodes(name: str) -> list[float]:
    return [float(position) for position, _ in SCALES[name]]


def scale_colors(name: str) -> list[str]:
    return [color for _, color in SCALES[name]]


def _sanitize_nodes(nodes, count: int) -> list[float] | None:
    """Возрастающие узлы 0..1 длины count или None, если узлы не подходят."""
    try:
        values = np.clip(np.asarray(nodes, dtype=float), 0.0, 1.0)
    except (TypeError, ValueError):
        return None
    if values.ndim != 1 or values.size != count or not np.all(np.isfinite(values)):
        return None
    values = np.sort(values)
    values[0], values[-1] = 0.0, 1.0
    return values.tolist()


def scale_stops(name: str, nodes=None, invert: bool = False) -> list[tuple[float, str]]:
    """[(узел, цвет), ...] шкалы name с узлами редактора nodes.

    Узлы хранятся для неинвертированной шкалы. Узлы другой длины (например,
    от прежней шкалы) заменяются узлами шкалы по умолчанию. Инверсия зеркалит
    шкалу целиком.
    """
    colors = scale_colors(name)
    checked_nodes = _sanitize_nodes(nodes, len(colors)) if nodes is not None else None
    if checked_nodes is None:
        checked_nodes = default_nodes(name)
    if invert:
        checked_nodes = [1.0 - node for node in reversed(checked_nodes)]
        colors = list(reversed(colors))
    return list(zip(checked_nodes, colors))


def make_matplotlib_cmap(
    name: str, reverse: bool = False, n_samples: int = 256, nodes=None
):
    """matplotlib-шкала по узлам SCALES (или узлам редактора); None, если шкалы нет."""
    if name not in SCALES:
        return None
    stops = scale_stops(name, nodes=nodes, invert=reverse)
    return LinearSegmentedColormap.from_list(
        name + ("_r" if reverse else ""), stops, N=n_samples
    )


def rgb_bytes(values, value_range, cmap) -> list[int]:
    """Плоский список RGB (0..255) для значений, линейно отнесенных к value_range."""
    low, high = float(value_range[0]), float(value_range[1])
    span = high - low if high > low else 1.0
    fractions = np.clip((np.asarray(values, dtype=float) - low) / span, 0.0, 1.0)
    rgb = np.rint(cmap(fractions)[:, :3] * 255.0).astype(np.uint8)
    return rgb.ravel().tolist()
