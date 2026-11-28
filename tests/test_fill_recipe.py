# Copyright (c) 2026 Schunche
"""Laying recipes out in the crafting grid from the recipe book."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.crafting import crafted, fill_recipe
from sch5n.game.inventory import Inventory, ItemStack

if TYPE_CHECKING:
    from sch5n.game.content import Content

SLOTS = 40
FIVE = 5


def recipe_index(content: Content, item: str) -> int:
    """Find the recipe that makes an item.

    Returns:
        int: Its index.

    """
    return next(
        i for i, r in enumerate(content.recipes) if r.result.item == item
    )


def test_a_recipe_is_laid_out_and_craftable(content: Content) -> None:
    """One set goes into the grid; the rest stays in the inventory."""
    inventory = Inventory(SLOTS)
    inventory.add(ItemStack(content.items["oak_log"], FIVE))
    index = recipe_index(content, "oak_planks")
    assert fill_recipe(inventory, content, index)
    result = crafted(inventory, content)
    assert result is not None
    assert result.item.name == "oak_planks"
    held = sum(s.amount for s in inventory.slots if s)
    assert held == FIVE - 1


def test_maximum_fills_every_slot_with_the_most_sets(
    content: Content,
) -> None:
    """Shift fills the grid with all the sets the inventory can give."""
    inventory = Inventory(SLOTS)
    inventory.add(ItemStack(content.items["oak_log"], FIVE))
    assert fill_recipe(
        inventory, content, recipe_index(content, "oak_planks"), maximum=True
    )
    used = [s for s in inventory.crafting if s]
    assert [s.amount for s in used] == [FIVE]
    assert not any(inventory.slots)


def test_a_missing_ingredient_changes_nothing(content: Content) -> None:
    """Without the items, or with the grid too small, nothing moves."""
    inventory = Inventory(SLOTS)
    inventory.add(ItemStack(content.items["stick"], 1))
    inventory.crafting[0] = ItemStack(content.items["oak_log"])
    index = recipe_index(content, "iron_pickaxe")
    assert not fill_recipe(inventory, content, index)
    assert inventory.crafting[0] is not None
    assert not fill_recipe(inventory, content, -1)


def test_clicking_again_adds_another_set(content: Content) -> None:
    """Each click on the same recipe puts one more set in the grid, until
    the inventory runs out.
    """
    inventory = Inventory(SLOTS)
    inventory.add(ItemStack(content.items["oak_log"], 3))
    index = recipe_index(content, "oak_planks")
    seen = []
    for _ in range(5):
        assert fill_recipe(inventory, content, index)
        grid = [s for s in inventory.crafting if s]
        seen.append(grid[0].amount)
        held = sum(s.amount for s in inventory.slots if s)
        assert held + grid[0].amount == 3  # ruff: ignore[magic-value-comparison]
    assert seen == [1, 2, 3, 3, 3]


def test_another_recipe_replaces_the_grid(content: Content) -> None:
    """Clicking a different recipe starts over with one set."""
    inventory = Inventory(SLOTS)
    inventory.add(ItemStack(content.items["oak_log"], 4))
    inventory.add(ItemStack(content.items["oak_planks"], 8))
    planks = recipe_index(content, "oak_planks")
    sticks = recipe_index(content, "stick")
    fill_recipe(inventory, content, planks)
    fill_recipe(inventory, content, planks)
    assert fill_recipe(inventory, content, sticks)
    assert [s.item.name for s in inventory.crafting if s] == ["oak_planks"] * 2
    assert all(s.amount == 1 for s in inventory.crafting if s)
