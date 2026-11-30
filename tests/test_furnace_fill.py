# Copyright (c) 2026 Schunche
"""Laying smelting recipes out in a furnace from its own recipe book."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.client.recipe_book import RecipeBook
from sch5n.game.inventory import Inventory, ItemStack
from sch5n.game.smelting import INPUT, fill_furnace

if TYPE_CHECKING:
    from sch5n.game.content import Content

SLOTS = 40
THREE = 3
FOUR = 4
STACK = 64


def test_each_click_adds_one_ore_and_shift_fills_the_slot(
    content: Content,
) -> None:
    """Clicks add one at a time, as far as the inventory has ore."""
    items = content.items
    inventory = Inventory(SLOTS)
    inventory.slots[0] = ItemStack(items["iron_ore"], 100)
    furnace = Inventory(THREE)
    assert fill_furnace(furnace, inventory, content, "iron_ore")
    assert fill_furnace(furnace, inventory, content, "iron_ore")
    stack = furnace.slots[INPUT]
    assert stack is not None
    assert stack.amount == 2  # ruff: ignore[magic-value-comparison]
    assert fill_furnace(furnace, inventory, content, "iron_ore", maximum=True)
    stack = furnace.slots[INPUT]
    assert stack is not None
    assert stack.amount == STACK
    left = inventory.slots[0]
    assert left is not None
    assert left.amount == 100 - STACK
    assert not fill_furnace(
        furnace, inventory, content, "iron_ore", maximum=True
    )


def test_other_ore_goes_back_and_non_recipes_are_refused(
    content: Content,
) -> None:
    """A different ore swaps the slot; things that do not smelt are refused."""
    items = content.items
    inventory = Inventory(SLOTS)
    inventory.slots[0] = ItemStack(items["tin_ore"], 4)
    inventory.slots[1] = ItemStack(items["iron_ore"], 4)
    furnace = Inventory(THREE)
    assert fill_furnace(furnace, inventory, content, "iron_ore")
    assert fill_furnace(furnace, inventory, content, "tin_ore")
    stack = furnace.slots[INPUT]
    assert stack is not None
    assert stack.item.name == "tin_ore"
    iron = sum(s.amount for s in inventory if s and s.item.name == "iron_ore")
    assert iron == FOUR
    assert not fill_furnace(furnace, inventory, content, "oak_log")
    assert not fill_furnace(furnace, inventory, content, "no_such_item")


def test_smelting_book_lists_only_furnace_recipes(content: Content) -> None:
    """The furnace book holds smelting recipes; the crafting book none."""
    crafting = RecipeBook(content)
    smelting = RecipeBook(content, smelting=True)
    assert len(smelting.entries) == len(content.smelting)
    assert len(crafting.entries) == len(content.recipes)
    assert smelting.title == "Smelting"
    assert all(e.station == "furnace" for e in smelting.entries)


def test_charcoal_comes_from_logs_and_burns_long(content: Content) -> None:
    """Every log smelts to charcoal, a better fuel; torches use it."""
    for log in ("oak_log", "birch_log", "pine_log"):
        assert content.smelting[log].result.item == "charcoal"
    charcoal = content.items["charcoal"].spec
    assert charcoal.fuel > 2 * content.items["oak_log"].spec.fuel
    assert any(
        set(r.ingredients) == {"stick", "charcoal"}
        and r.result.item == "torch"
        for r in content.recipes
    )


def test_every_wood_log_and_plank_burns_and_a_log_outlasts_a_plank(
    content: Content,
) -> None:
    """Logs of every tree fuel a furnace, longer than planks or sticks."""
    items = content.items
    for tree in ("oak", "birch", "pine", "jungle"):
        assert (
            items[f"{tree}_log"].spec.fuel > items[f"{tree}_planks"].spec.fuel
        )
    assert items["stick"].spec.fuel < items["oak_planks"].spec.fuel
    assert items["chest"].spec.fuel > 0
    assert items["charcoal"].spec.fuel > items["oak_log"].spec.fuel
