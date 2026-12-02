# Copyright (c) 2026 Schunche
"""Whatever ores a world holds, the whole game stays within reach.

A world has only one ore of each pair (`ORE_PAIRS`), so a recipe that needs
one particular ingot would be impossible in half of all worlds.
"""

from __future__ import annotations

from itertools import product
from typing import TYPE_CHECKING

import pytest

from sch5n.game.achievements import TriggerKind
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


PIECES = ("helmet", "chestplate", "leggings", "boots")


def defense_of(content: Content, metal: str) -> int:
    """Add up the defense of a whole suit of one metal.

    Returns:
        int: Defense points of the four pieces.

    """
    return sum(
        content.items[f"{metal}_{piece}"].spec.defense for piece in PIECES
    )


@pytest.mark.parametrize("pair", ORE_PAIRS, ids="-".join)
def test_armor_of_a_pair_of_ores_is_about_as_good(
    content: Content, pair: tuple[str, str]
) -> None:
    """A world only has one metal of a pair, so neither suit may lag."""
    first, second = (defense_of(content, metal) for metal in pair)
    assert abs(first - second) <= 1


def test_armor_improves_with_each_pair_of_ores(content: Content) -> None:
    """Every pair's suits beat those of the pair before, and leather."""
    suits = [
        min(defense_of(content, metal) for metal in pair) for pair in ORE_PAIRS
    ]
    leather = sum(
        content.items[name].spec.defense
        for name in (
            "leather_cap",
            "leather_tunic",
            "leather_pants",
            "leather_boots",
        )
    )
    assert leather < suits[0]
    assert suits == sorted(set(suits))


def test_stew_is_worth_more_than_the_meat_in_it(content: Content) -> None:
    """A meal made of cooked meat and more must feed more than the meat."""
    stew = content.items["stew"].spec.food
    assert stew > content.items["cooked_meat"].spec.food
    assert stew > content.items["carrot_cake"].spec.food


@pytest.mark.parametrize("ores", WORLDS, ids="-".join)
def test_every_achievement_for_a_metal_can_be_had_in_every_world(
    content: Content, ores: tuple[str, ...]
) -> None:
    """Asking for one particular ore or ingot would lock half the worlds."""
    absent = {
        f"{metal}_{form}"
        for metal in METALS - set(ores)
        for form in ("ore", "ingot")
    }
    for achievement in content.achievements:
        trigger = achievement.trigger
        if trigger.kind is not TriggerKind.OBTAIN:
            continue
        assert set(trigger.target) - absent, (achievement.id, ores)
