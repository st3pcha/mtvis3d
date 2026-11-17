import hashlib
import json
from pathlib import Path

import pytest

from mtvis import i18n


LOCALES_DIR = Path(i18n.__file__).with_name("locales")
# Canonical JSON hashes of STRINGS before extraction from app.py at a92c92b.
LEGACY_HASHES = {
    "ru": "1a7aea8746e4df88d7c18724bc0a7008b63ef189df626c07ee1aebc281fc6170",
    "en": "4ae8658adc37004132a83c55a47cff67822172c3c24f2e1529c3066dca6b1752",
}


def _catalogs(message="{count}: {length:.2f}"):
    return {"ru": {"profile.summary": message},
            "en": {"profile.summary": message}, "zh-CN": {}}


def _use_catalogs(monkeypatch, catalogs):
    i18n.validate_catalogs(catalogs)
    monkeypatch.setattr(i18n, "_CATALOGS", i18n._freeze(catalogs))


@pytest.mark.parametrize("locale", i18n.SUPPORTED_LOCALES)
def test_all_json_catalogs_load_as_utf8(locale):
    catalog = i18n.load_catalog(LOCALES_DIR / f"{locale}.json")
    assert isinstance(catalog, dict)
    assert i18n._freeze(catalog) == i18n._CATALOGS[locale]


@pytest.mark.parametrize("locale", i18n.ACTIVE_LOCALES)
def test_all_48_legacy_translations_are_exact(locale):
    labels = i18n.get_labels(locale)
    legacy = {key: value for key, value in labels.items() if "." not in key}
    assert len(legacy) == 48
    assert isinstance(labels["col_titles"], list)
    canonical = json.dumps(legacy, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":")).encode("utf-8")
    assert hashlib.sha256(canonical).hexdigest() == LEGACY_HASHES[locale]
    assert labels == i18n.load_catalog(LOCALES_DIR / f"{locale}.json")


def test_active_catalogs_have_identical_keys_and_inactive_catalog_may_be_empty():
    assert i18n.get_labels("ru").keys() == i18n.get_labels("en").keys()
    assert not i18n._CATALOGS["zh-CN"]
    i18n.validate_catalogs()


@pytest.mark.parametrize("content", [
    '{"key": "first", "key": "second"}',
    '{"key": {"other": "first", "other": "second"}}',
])
def test_duplicate_json_keys_are_rejected(tmp_path, content):
    path = tmp_path / "duplicate.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate translation key"):
        i18n.load_catalog(path)


def test_json_root_must_be_an_object(tmp_path):
    path = tmp_path / "invalid.json"
    path.write_text('[]', encoding="utf-8")
    with pytest.raises(ValueError, match="must be an object"):
        i18n.load_catalog(path)


@pytest.mark.parametrize("locale", ["de", "", "RU", "zh-CN"])
def test_unknown_and_inactive_languages_fall_back_to_ru(locale):
    assert not i18n.is_valid_locale(locale)
    assert i18n.resolve_locale(locale) == "ru"
    assert i18n.translate("distance", locale) == i18n.translate("distance", "ru")


def test_chinese_is_known_but_inactive():
    assert i18n.is_valid_locale("zh-CN", include_inactive=True)
    assert not i18n.is_valid_locale("unknown", include_inactive=True)


def test_missing_key_in_all_catalogs_is_explicit():
    with pytest.raises(KeyError, match="missing.key"):
        i18n.translate("missing.key", "en")


def test_runtime_fallback_does_not_hide_release_completeness_errors(monkeypatch):
    catalogs = _catalogs("Source")
    catalogs["en"] = {}
    monkeypatch.setattr(i18n, "_CATALOGS", i18n._freeze(catalogs))
    assert i18n.translate("profile.summary", "en") == "Source"
    with pytest.raises(ValueError, match="en: missing keys"):
        i18n.validate_catalogs()


def test_translator_calls_and_returned_lists_are_independent():
    before = i18n.get_labels("ru")
    assert i18n.translate("distance", "en") == "Distance, km"
    assert i18n.translate("distance", "ru") == "Расстояние, км"
    titles = i18n.translate("col_titles", "en")
    titles[0] = "changed"
    labels = i18n.get_labels("ru")
    labels["col_titles"][0] = "changed"
    assert i18n.get_labels("ru") == before
    assert i18n.translate("col_titles", "en")[0] == "<b>Observed responses</b>"
    with pytest.raises(TypeError):
        i18n._CATALOGS["ru"]["distance"] = "changed"


def test_dynamic_formatting_and_reordered_placeholders(monkeypatch):
    catalogs = _catalogs()
    catalogs["en"]["profile.summary"] = "{length:.2f} / {count}"
    _use_catalogs(monkeypatch, catalogs)
    assert i18n.translate("profile.summary", "en", count=3, length=1.234) == "1.23 / 3"
    assert i18n.translate("profile.summary", "ru", count=3, length=1.234) == "3: 1.23"
    assert i18n.get_labels("en")["profile.summary"] == "{length:.2f} / {count}"
    with pytest.raises(KeyError, match="length"):
        i18n.translate("profile.summary", "en", count=3)


@pytest.mark.parametrize("message", [
    "{count}: {distance:.2f}", "{count}: {length:.3f}",
    "{count}: {length!r:.2f}", "{count}: {length}", "{count}",
    "{count}: {length:.2f} {length:.2f}",
])
def test_incompatible_placeholders_and_formats_are_rejected(message):
    catalogs = _catalogs()
    catalogs["en"]["profile.summary"] = message
    with pytest.raises(ValueError, match="Incompatible"):
        i18n.validate_catalogs(catalogs)


@pytest.mark.parametrize("message", [
    "{", "{}", "{0}", "{user.name}", "{user[key]}", "{value:{width}}", "{value!x}",
    "", [], [42], {"other": "Only one form"},
])
def test_invalid_messages_are_rejected(message):
    with pytest.raises(ValueError):
        i18n.validate_catalogs(_catalogs(message))


def test_lists_keep_structure_and_validate_each_template(monkeypatch):
    catalogs = _catalogs(["First {count}", "Second {length:.2f}"])
    _use_catalogs(monkeypatch, catalogs)
    assert i18n.translate("profile.summary", "en", count=2, length=3) == ["First 2", "Second 3.00"]
    catalogs["en"]["profile.summary"] = ["First {count}"]
    with pytest.raises(ValueError, match="Incompatible"):
        i18n.validate_catalogs(catalogs)


@pytest.mark.parametrize("locale,count,expected", [
    ("ru", 1, "one"), ("ru", 2, "few"), ("ru", 5, "many"),
    ("ru", 11, "many"), ("ru", 12, "many"), ("ru", 14, "many"),
    ("ru", 21, "one"), ("ru", 24, "few"), ("ru", 0, "many"),
    ("ru", -22, "few"), ("ru", 1.5, "other"),
    ("en", 1, "one"), ("en", 2, "other"), ("en", 0, "other"),
    ("zh-CN", 1, "other"), ("unknown", 2, "few"),
])
def test_plural_rules(locale, count, expected):
    assert i18n.plural_form(locale, count) == expected


def test_plural_messages_and_inactive_chinese_validation(monkeypatch):
    catalogs = {
        "ru": {"sites.count": {"one": "{count} пункт", "few": "{count} пункта",
                               "many": "{count} пунктов", "other": "{count} пункта"}},
        "en": {"sites.count": {"one": "{count} site", "other": "{count} sites"}},
        "zh-CN": {"sites.count": {"other": "{count} 个站点"}},
    }
    _use_catalogs(monkeypatch, catalogs)
    assert i18n.translate("sites.count", "ru", count=22) == "22 пункта"
    assert i18n.translate("sites.count", "en", count=2) == "2 sites"
    assert i18n.translate("sites.count", "zh-CN", count=5) == "5 пунктов"
    with pytest.raises(ValueError, match="requires count"):
        i18n.translate("sites.count", "en")
    catalogs["en"]["sites.count"]["other"] = "{number} sites"
    with pytest.raises(ValueError, match="Plural forms"):
        i18n.validate_catalogs(catalogs)


def test_utf8_cyrillic_symbols_and_html_are_preserved():
    assert i18n.translate("rho_app", "ru") == "ρ<sub>к</sub>, Ом·м"
    assert i18n.translate("rho_app", "en") == "ρ<sub>a</sub>, Ω·m"
    assert i18n.translate("compass_points", "ru") == "С, СВ, В, ЮВ, Ю, ЮЗ, З, СЗ"
    assert b"\xd0" in (LOCALES_DIR / "ru.json").read_bytes()


def test_current_app_labels_and_runtime_chain_stay_russian(monkeypatch):
    from mtvis import app as app_module

    before = i18n.get_labels("ru")
    assert app_module.STRINGS == {locale: i18n.get_labels(locale) for locale in i18n.ACTIVE_LOCALES}
    assert app_module.LABELS == before
    assert app_module.runtime.labels is app_module.LABELS
    captured = {}
    monkeypatch.setattr(app_module.sections_plotting, "configure_runtime",
                        lambda **kwargs: captured.update(kwargs))
    app_module.runtime._sync_sections_plotting_runtime()
    assert captured["labels"] is app_module.LABELS
    i18n.translate("distance", "en")
    i18n.translate("axis_settings", "ru")
    assert app_module.LABELS == before

    from test_main_layout import _find_component_by_id

    depth_input = _find_component_by_id(app_module.app.layout, "slice-max-depth")
    assert depth_input.label == before["slice_max_depth"]
