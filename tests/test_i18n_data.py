# Copyright (c) 2026 Schunche
"""Every player-facing string in the data files has a Hungarian translation."""

from __future__ import annotations

import json
import re
import string
from typing import Any

from sch5n import i18n
from sch5n.utility import path

TEXT_KEYS = {"name", "description", "flavour", "title", "label"}
SKIPPED_KEYS = {"fonts", "variants", "fidgets"}  # names; creature ids
SKIPPED_FILES = {"game"}  # holds only the game's own name
PLACEHOLDER = re.compile(r"\{\w+\}")


def _collect(node: Any, found: set[str]) -> None:  # ruff: ignore[any-type]
    if isinstance(node, dict):
        for key, value in node.items():
            if key in SKIPPED_KEYS:
                continue
            if key in TEXT_KEYS and isinstance(value, str):
                found.add(value)
            else:
                _collect(value, found)
    elif isinstance(node, list):
        for value in node:
            _collect(value, found)


def _english_strings() -> set[str]:
    found: set[str] = set()
    for file in sorted(path.DATA_DIR.glob("*.json")):
        if file.stem not in SKIPPED_FILES:
            _collect(json.loads(file.read_text(encoding="utf-8")), found)
    return found


def test_every_data_string_is_translated() -> None:
    """Each name, description and label in the data is translated."""
    catalog = i18n.load_catalog("hu")
    strings = _english_strings()
    assert strings
    missing = sorted(
        text for text in strings if not catalog.get(text, "").strip()
    )
    assert not missing, missing


def test_placeholders_match() -> None:
    """A translation keeps the placeholders of its English text."""
    catalog = i18n.load_catalog("hu")
    bad = [
        english
        for english, hungarian in catalog.items()
        if sorted(PLACEHOLDER.findall(english))
        != sorted(PLACEHOLDER.findall(hungarian))
    ]
    assert not bad, bad


SENTENCE_BREAK = re.compile(r"[a-záéíóöőúüű]{4}[.!?] [a-záéíóöőúüű]")
"""A word, then the end of a sentence, then a lowercase word."""


def test_a_sentence_starts_with_a_capital() -> None:
    """A translation made of several sentences begins each with a capital."""
    catalog = i18n.load_catalog("hu")
    bad = [
        hungarian
        for hungarian in catalog.values()
        if SENTENCE_BREAK.search(hungarian)
    ]
    assert not bad, bad


ABBREVIATED = {"Fav"}
"""Short button words whose translation is an abbreviation ("Kedv.")."""


def test_a_translation_ends_like_its_text() -> None:
    """A translation ends in a stop, question mark or colon like its text."""
    catalog = i18n.load_catalog("hu")
    bad = [
        english
        for english, hungarian in catalog.items()
        if english not in ABBREVIATED
        and english.rstrip()[-1:] != hungarian.rstrip()[-1:]
        and (
            english.rstrip()[-1:] in ".!?:"
            or hungarian.rstrip()[-1:] in ".!?:"
        )
    ]
    assert not bad, bad


def test_a_translation_formats_like_its_text() -> None:
    """A translation keeps format specs and conversions, like `{value:.2f}`."""
    formatter = string.Formatter()
    catalog = i18n.load_catalog("hu")

    def fields(text: str) -> list[tuple[str, str | None, str | None]]:
        return sorted(
            (name, spec, conversion)
            for _, name, spec, conversion in formatter.parse(text)
            if name is not None
        )

    bad = [
        english
        for english, hungarian in catalog.items()
        if fields(english) != fields(hungarian)
    ]
    assert not bad, bad


def test_an_item_description_has_as_many_sentences_as_its_text() -> None:
    """A Hungarian description does not drop or add a sentence."""
    catalog = i18n.load_catalog("hu")
    data = json.loads((path.DATA_DIR / "items.json").read_text("utf-8"))
    bad = []
    for item, spec in data["items"].items():
        for field in ("description", "flavour"):
            english = spec.get(field, "")
            hungarian = catalog.get(english, "")
            if len(re.findall(r"[.!?](?: |$)", english)) != len(
                re.findall(r"[.!?](?: |$)", hungarian)
            ):
                bad.append(f"{item}.{field}")
    assert not bad, bad
