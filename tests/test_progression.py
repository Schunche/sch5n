# Copyright (c) 2026 Schunche
"""Whatever ores a world holds, the whole game stays within reach.

A world has only one ore of each pair (`ORE_PAIRS`), so a recipe that needs
one particular ingot would be impossible in half of all worlds.
"""

from __future__ import annotations

from itertools import product
from typing import TYPE_CHECKING

import pytest

from sch5n.game.mining import tool_power
from sch5n.world.generator import ORE_PAIRS

if TYPE_CHECKING:
    from sch5n.game.content import Content, RecipeSpec

METALS = frozenset(metal for pair in ORE_PAIRS for metal in pair)
WORLDS = list(product(*ORE_PAIRS))
"""Every combination of ores a world can hold."""


def slots_of(recipe: RecipeSpec) -> list[tuple[str, ...]]:
    """List what each slot of a recipe may hold.

    Returns:
        list[tuple[str, ...]]: The items that fit each distinct ingredient.

    """
    if recipe.pattern:
        symbols = set("".join(recipe.pattern)) - {" "}
        return [recipe.choices(symbol) for symbol in sorted(symbols)]
    return [(name,) for name in recipe.ingredients]


def possible(recipe: RecipeSpec, ores: tuple[str, ...]) -> bool:
    """Whether a world with `ores` can fill every slot of a recipe.

    Returns:
        bool: True if no slot needs an ingot the world lacks.

    """
    absent = {f"{metal}_ingot" for metal in METALS - set(ores)}
    return all(
        any(name not in absent for name in slot) for slot in slots_of(recipe)
    )


@pytest.mark.parametrize("ores", WORLDS, ids="-".join)
def test_every_item_but_other_metals_gear_can_be_made(
    content: Content, ores: tuple[str, ...]
) -> None:
    """Summoning items, buckets, shears and the like need no absent ingot."""
    gear = {item.name for item in content.items if item.spec.tier in METALS}
    made = {recipe.result.item for recipe in content.recipes}
    for name in sorted(made - gear):
        recipes = [r for r in content.recipes if r.result.item == name]
        assert any(possible(r, ores) for r in recipes), (name, ores)


@pytest.mark.parametrize("ores", WORLDS, ids="-".join)
def test_every_ore_of_a_world_can_be_mined(
    content: Content, ores: tuple[str, ...]
) -> None:
    """The best pickaxe a world offers breaks each of its ores."""
    picks = [
        content.items[f"{metal}_pickaxe"]
        for metal in ("wooden", "stone", *ores)
    ]
    for ore in ores:
        block = content.blocks.by_name(ore)
        assert any(tool_power(pick, block) > 0 for pick in picks), ore
