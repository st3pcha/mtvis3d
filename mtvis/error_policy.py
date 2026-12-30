"""Pure resolution of user-defined observation error parameters."""

from decimal import Decimal
from math import isfinite

from mtvis.i18n import message_text


ERROR_COMPONENTS = ("zxx", "zxy", "zyx", "zyy", "tx", "ty")


def component_error_input_ids(branch: str) -> tuple[str, ...]:
    return tuple(
        f"{branch}-{component}-error-{bound}-value"
        for component in ERROR_COMPONENTS
        for bound in ("floor", "ceil")
    )


def percent_to_fraction(value):
    """Convert a Z threshold from its UI percent; empty or invalid input passes to validation.

    Decimal keeps 0.07 -> 0.0007 identical to the fraction typed directly.
    """
    try:
        return float(Decimal(str(value)) / 100)
    except ArithmeticError:
        return value


def component_error_overrides(values: tuple) -> dict:
    """Decode controls in component/floor/ceil order, without mirrored state.

    Z controls hold percent and become fractions; T controls are absolute.
    """
    if not values:
        return {}
    if len(values) != 2 * len(ERROR_COMPONENTS):
        raise ValueError(message_text("regular.error_policy_count", source_locale="en"))
    return {
        component: {
            bound: percent_to_fraction(value) if component[0] == "z" else value
            for bound, value in zip(("floor", "ceil"), values[2 * i:2 * i + 2])
        }
        for i, component in enumerate(ERROR_COMPONENTS)
    }


def _positive_number(value, name: str, *, optional: bool = False) -> float | None:
    if value is None or value == "":
        if optional:
            return None
        raise ValueError(message_text("regular.error_policy_positive", source_locale="en", field=name))
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(message_text("regular.error_policy_positive", source_locale="en", field=name)) from error
    if not isfinite(number) or number <= 0:
        raise ValueError(message_text("regular.error_policy_positive", source_locale="en", field=name))
    return number


def resolve_error_policy(
    z_floor: float = 0.05,
    z_ceil: float = 1.0,
    t_floor: float = 0.02,
    t_ceil: float | None = None,
    overrides: dict | None = None,
) -> dict[str, dict[str, float | None]]:
    """Resolve empty overrides as inheritance; never clamp or mutate input."""
    globals_by_kind = {
        "z": {
            "floor": _positive_number(z_floor, "Z floor"),
            "ceil": _positive_number(z_ceil, "Z ceil"),
        },
        "t": {
            "floor": _positive_number(t_floor, "T floor"),
            "ceil": _positive_number(t_ceil, "T ceil", optional=True),
        },
    }
    result = {}
    for component in ERROR_COMPONENTS:
        component_overrides = (overrides or {}).get(component, {})
        result[component] = {}
        for bound, global_value in globals_by_kind[component[0]].items():
            value = _positive_number(
                component_overrides.get(bound), f"{component.upper()} {bound}",
                optional=True,
            )
            result[component][bound] = global_value if value is None else value
    return result
