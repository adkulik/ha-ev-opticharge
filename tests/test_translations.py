"""The translation files match the strings of the integration."""

import json
from pathlib import Path
from string import Formatter

import pytest

INTEGRATION = Path(__file__).parent.parent / "custom_components" / "ev_opticharge"


def load(name: str) -> dict:
    return json.loads((INTEGRATION / name).read_text(encoding="utf-8"))


def texts(tree: dict, path: tuple[str, ...] = ()) -> dict[tuple[str, ...], str]:
    """Return every text of a translation tree by its key path."""
    found = {}
    for key, value in tree.items():
        if isinstance(value, dict):
            found.update(texts(value, (*path, key)))
        else:
            found[(*path, key)] = value
    return found


def placeholders(text: str) -> set[str]:
    return {name for _, name, _, _ in Formatter().parse(text) if name is not None}


def test_english_equals_the_strings():
    assert load("translations/en.json") == load("strings.json")


@pytest.mark.parametrize("language", ["hu"])
def test_translation_has_the_keys_and_placeholders_of_the_strings(language):
    strings = texts(load("strings.json"))
    translated = texts(load(f"translations/{language}.json"))

    assert translated.keys() == strings.keys()
    for path, text in strings.items():
        assert translated[path].strip(), path
        assert placeholders(translated[path]) == placeholders(text), path
