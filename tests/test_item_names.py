# Copyright (c) 2026 Schunche
"""Item names follow one scheme, so players can tell like from unlike."""

from __future__ import annotations

import json

from sch5n.utility import path

LOWER_WORDS = {"of"}
"""Words a title-case name keeps in lower case."""


def names() -> dict[str, str]:
    """Read the display name of every item.

    Returns:
        dict[str, str]: Name by item id.

    """
    data = json.loads((path.DATA_DIR / "items.json").read_text("utf-8"))
    return {item: spec["name"] for item, spec in data["items"].items()}


def test_blocks_are_called_blocks() -> None:
    """An item whose id ends in `_block` has a name ending in `Block`."""
    wrong = {
        item: name
        for item, name in names().items()
        if item.endswith("_block") and not name.endswith(" Block")
    }
    assert wrong == {}


def test_backwalls_are_called_backwalls() -> None:
    """The wall behind the blocks is never confused with a wall block."""
    wrong = {
        item: name
        for item, name in names().items()
        if item.endswith("_backwall") != name.endswith(" Backwall")
    }
    assert wrong == {}


def test_names_are_in_title_case() -> None:
    """Every word starts with a capital, except a few such as "of"."""
    wrong = [
        name
        for name in names().values()
        if any(
            word[0].islower() and word not in LOWER_WORDS
            for word in name.split()
        )
    ]
    assert wrong == []


def test_no_two_items_share_a_name() -> None:
    """Two items called the same cannot be told apart in a list."""
    found = list(names().values())
    assert sorted(found) == sorted(set(found))


def texts(field: str) -> dict[str, str]:
    """Read one line of text of every item.

    Returns:
        dict[str, str]: The text by item id.

    """
    data = json.loads((path.DATA_DIR / "items.json").read_text("utf-8"))
    return {item: spec.get(field, "") for item, spec in data["items"].items()}


def test_every_item_has_a_description_and_a_flavour() -> None:
    """Nothing the player hovers is left without a line of explanation."""
    for field in ("description", "flavour"):
        empty = [
            item for item, text in texts(field).items() if not text.strip()
        ]
        assert empty == [], field


def test_descriptions_and_flavours_are_sentences() -> None:
    """Each ends in a stop and starts in a capital, with no stray spaces."""
    wrong = [
        f"{item}: {text!r}"
        for field in ("description", "flavour")
        for item, text in texts(field).items()
        if text[-1:] not in ".!?"
        or text[:1].islower()
        or "  " in text
        or text != text.strip()
    ]
    assert wrong == []
