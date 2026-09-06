import math
from typing import Optional


def safe_slider_range(val_min: Optional[float], val_max: Optional[float]):
    if val_min is None or val_max is None:
        return None
    if val_min < val_max:
        return [val_min, val_max]
    return None


def _resistivity_pretty_step(value: float) -> float:
    magnitude = abs(float(value))
    if not math.isfinite(magnitude) or magnitude == 0.0:
        return 1.0
    if magnitude >= 1000.0:
        return 10.0
    if magnitude >= 1.0:
        return 1.0
    return 10.0 ** (math.floor(math.log10(magnitude)) - 1)


def pretty_resistivity_value(value: float, *, mode: str = "nearest") -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("resistivity value must be finite")

    step = _resistivity_pretty_step(number)
    scaled = number / step
    if mode == "floor":
        rounded = math.floor(scaled) * step
    elif mode == "ceil":
        rounded = math.ceil(scaled) * step
    elif mode == "nearest":
        rounded = round(scaled) * step
    else:
        raise ValueError(f"Unsupported rounding mode: {mode}")

    if abs(rounded) < step * 1.0e-9:
        rounded = 0.0
    return float(rounded)


def pretty_resistivity_range(val_min: float, val_max: float) -> list[float]:
    pretty_min = pretty_resistivity_value(val_min, mode="floor")
    pretty_max = pretty_resistivity_value(val_max, mode="ceil")
    if pretty_max <= pretty_min:
        pretty_max = pretty_min + _resistivity_pretty_step(pretty_min or val_max)
    return [pretty_min, pretty_max]
