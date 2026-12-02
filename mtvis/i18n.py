"""Explicit-locale translations; the application still uses its original RU labels."""

from collections import Counter
from collections.abc import Iterable, Mapping
import json
from pathlib import Path
from string import Formatter
from types import MappingProxyType
from typing import Any


ACTIVE_LOCALES = ("ru", "en")
SUPPORTED_LOCALES = (*ACTIVE_LOCALES, "zh-CN")
_PLURAL_FORMS = {
    "ru": {"one", "few", "many", "other"},
    "en": {"one", "other"},
    "zh-CN": {"other"},
}
_LOCALES_DIR = Path(__file__).with_name("locales")


def is_valid_locale(locale: str, *, include_inactive: bool = False) -> bool:
    """Accept exact locale identifiers; zh-CN is reserved but not active."""
    return locale in (SUPPORTED_LOCALES if include_inactive else ACTIVE_LOCALES)


def resolve_locale(locale: str) -> str:
    """Unknown and inactive locales fall back to the original application language."""
    return locale if is_valid_locale(locale) else "ru"


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate translation key: {key}")
        result[key] = value
    return result


def _placeholders(text: str) -> Counter:
    fields = Counter()
    for _literal, field, spec, conversion in Formatter().parse(text):
        if field is None:
            continue
        if not field.isidentifier() or conversion not in (None, "s", "r", "a"):
            raise ValueError(f"Invalid translation placeholder: {field!r}")
        if "{" in spec or "}" in spec:
            raise ValueError("Nested translation format specifications are not supported")
        fields[field, spec, conversion] += 1
    return fields


def _message_signature(value: Any, locale: str) -> tuple:
    if isinstance(value, str):
        if not value.strip():
            raise ValueError("Translation must not be empty")
        return "text", _placeholders(value)
    if isinstance(value, (list, tuple)) and value:
        return "list", tuple(_text_signature(item, locale) for item in value)
    if isinstance(value, Mapping) and value:
        if set(value) != _PLURAL_FORMS[locale]:
            raise ValueError(f"Expected plural forms {sorted(_PLURAL_FORMS[locale])}")
        signatures = [_text_signature(item, locale) for item in value.values()]
        if any(signature != signatures[0] for signature in signatures[1:]):
            raise ValueError("Plural forms must use compatible placeholders and formats")
        return "plural", signatures[0]
    raise ValueError("Translation must be text, a nonempty text list, or plural forms")


def _text_signature(value: Any, locale: str) -> tuple:
    if not isinstance(value, str):
        raise ValueError("List items and plural forms must be text")
    return _message_signature(value, locale)


def load_catalog(path: Path) -> dict[str, Any]:
    """Read UTF-8 JSON, rejecting duplicate keys and non-object roots."""
    catalog = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
    if not isinstance(catalog, dict):
        raise ValueError(f"{path}: translation catalog must be an object")
    return catalog


def validate_catalogs(catalogs: Mapping | None = None) -> None:
    """Strict release check: compare raw RU/EN catalogs, never fallback translations.

    zh-CN may omit keys while inactive, but any supplied translations are checked.
    Raises ValueError on missing/extra keys, invalid shapes or incompatible formats.
    """
    catalogs = _CATALOGS if catalogs is None else catalogs
    if any(locale not in catalogs for locale in SUPPORTED_LOCALES):
        raise ValueError("Expected ru, en and zh-CN catalogs")
    reference = catalogs["ru"]
    if not reference:
        raise ValueError("RU catalog must not be empty")
    for locale in SUPPORTED_LOCALES:
        catalog = catalogs[locale]
        missing = set(reference) - set(catalog) if locale in ACTIVE_LOCALES else set()
        extra = set(catalog) - set(reference)
        if missing or extra:
            raise ValueError(f"{locale}: missing keys {sorted(missing)}; extra keys {sorted(extra)}")
        for key, value in catalog.items():
            if not isinstance(key, str) or not key.strip():
                raise ValueError(f"{locale}: translation keys must be nonempty strings")
            try:
                signature = _message_signature(value, locale)
                if signature != _message_signature(reference[key], "ru"):
                    raise ValueError("Incompatible placeholders, formats or message shape")
            except ValueError as error:
                raise ValueError(f"{locale}:{key}: {error}") from error


def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(value)
    return value


_CATALOGS = _freeze({
    locale: load_catalog(_LOCALES_DIR / f"{locale}.json")
    for locale in SUPPORTED_LOCALES
})
validate_catalogs()


def plural_form(locale: str, count: int | float) -> str:
    """Cardinal forms for RU/EN; zh-CN's reserved rule is always 'other'."""
    if not is_valid_locale(locale, include_inactive=True):
        locale = "ru"
    number = abs(count)
    if locale == "zh-CN":
        return "other"
    if locale == "en":
        return "one" if number == 1 else "other"
    if number % 1:
        return "other"
    if number % 10 == 1 and number % 100 != 11:
        return "one"
    if 2 <= number % 10 <= 4 and not 12 <= number % 100 <= 14:
        return "few"
    return "many"


def translate(
    key: str, locale: str, *, count: int | float | None = None, **params: Any,
) -> str | list[str]:
    """Translate with RU fallback; a key absent in RU also raises KeyError.

    Named Python format fields are supported. Missing parameters raise KeyError;
    plural messages require count. Legacy text lists are returned as fresh lists.
    """
    locale = resolve_locale(locale)
    catalog = _CATALOGS[locale]
    value = catalog[key] if key in catalog else _CATALOGS["ru"][key]
    source_locale = locale if key in catalog else "ru"
    if count is not None:
        params["count"] = count
    if isinstance(value, Mapping):
        if count is None:
            raise ValueError(f"{key}: plural translation requires count")
        value = value[plural_form(source_locale, count)]
    if isinstance(value, tuple):
        return [item.format(**params) for item in value]
    return value.format(**params)


def message(key: str, **params: Any) -> dict[str, Any]:
    """A language-independent text result, with literal values or nested messages."""
    return {"key": key, "params": message_source(params)}


class MessageText(str):
    """Keep the existing string API of parsers/builders and an explicit UI binding."""

    def __new__(cls, source: Any, source_locale: str = "ru") -> "MessageText":
        value = super().__new__(cls, render_message(source, source_locale))
        value.source = source
        return value


def message_source(value: Any) -> Any:
    if isinstance(value, MessageText):
        return value.source
    if isinstance(value, Exception):
        return (message_source(value.args[0]) if len(value.args) == 1
                and isinstance(value.args[0], MessageText) else str(value))
    if isinstance(value, dict):
        return {key: message_source(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [message_source(item) for item in value]
    return value


def message_text(key: str, *, source_locale: str = "ru", **params: Any) -> MessageText:
    return MessageText(message(key, **params), source_locale)


def join_messages(values: Iterable[Any], separator: str = "\n") -> MessageText:
    parts = []
    for value in values:
        if parts:
            parts.append(separator)
        parts.append(message_source(value))
    return MessageText(parts)


def render_message(value: Any, locale: str) -> Any:
    """Render a completed text result without recalculating its literal values."""
    if isinstance(value, dict) and "key" in value:
        return translate(value["key"], locale, **{
            key: render_message(item, locale) for key, item in value.get("params", {}).items()
        })
    if isinstance(value, list):
        return "".join(str(render_message(item, locale)) for item in value)
    return value


def get_labels(locale: str) -> dict[str, Any]:
    """Detached compatibility dictionary, including the original list-valued keys."""
    labels = {**_CATALOGS["ru"], **_CATALOGS[resolve_locale(locale)]}
    for key, value in labels.items():
        if isinstance(value, tuple):
            labels[key] = list(value)
        elif isinstance(value, Mapping):
            labels[key] = dict(value)
    return labels
