# Copyright (c) 2026 Schunche
"""Item names counted in the plural, and found again in the singular."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.plural import counted, plural_name, singular_names

if TYPE_CHECKING:
    from sch5n.game.content import Content


@pytest.mark.parametrize(
    ("name", "plural"),
    [
        ("Iron Ingot", "Iron Ingots"),
        ("Torch", "Torches"),
        ("Leaf", "Leaves"),
        ("Poppy", "Poppies"),
        ("Potato", "Potatoes"),
        ("Cactus", "Cacti"),
        ("Oak Planks", "Oak Planks"),
        ("Leather Pants", "Leather Pants"),
        ("Glass", "Glass"),
        ("Mossy Stone", "Mossy Stone"),
        ("Raw Fish", "Raw Fish"),
        ("Potion of Regeneration", "Potions of Regeneration"),
        ("Bird's Nest", "Bird's Nests"),
        ("Mason's Table", "Mason's Tables"),
    ],
)
def test_names_in_the_plural(name: str, plural: str) -> None:
    """A name takes the plural a person would write."""
    assert plural_name(name) == plural


def test_one_is_not_plural() -> None:
    """An amount of one keeps the name as it is."""
    assert counted(1, "Iron Ingot") == "1 Iron Ingot"
    assert counted(5, "Iron Ingot") == "5 Iron Ingots"
    assert counted(2, "Glass") == "2 Glass"


def test_plurals_find_their_singular() -> None:
    """The map back skips names that do not change, and sentences."""
    found = singular_names(["Torch", "Glass", "Settings", "Play the game"])
    assert found["Torches"] == "Torch"
    assert "Glass" not in found
    assert "Play the game" not in found.values()


def test_every_item_has_a_distinct_plural(content: Content) -> None:
    """No two items share a plural, or the translation could not tell."""
    names = [item.spec.name for item in content.items]
    plurals = [plural_name(name) for name in names]
    assert len(set(plurals)) == len(set(names))
