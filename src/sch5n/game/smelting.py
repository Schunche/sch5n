# Copyright (c) 2026 Schunche
"""Furnaces: an input, a fuel and an output slot, worked on over time."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sch5n.game.inventory import ItemStack

if TYPE_CHECKING:
    from sch5n.game.content import Content, SmeltSpec
    from sch5n.game.inventory import Inventory

INPUT, FUEL, OUTPUT = 0, 1, 2
"""Slots of a furnace."""
FURNACE, LIT_FURNACE = "furnace", "furnace_lit"
"""The blocks of a furnace with its fire out and burning: the game swaps
them, so every client sees (and is lit by) the flame."""


@dataclass(slots=True)
class Furnace:
    """What a furnace is doing. It is saved with the world."""

    burning: int = 0
    """Ticks of fuel left."""
    progress: int = 0
    """Ticks spent on the current item."""
    burn_total: int = 0
    """Ticks the current fuel lasts in all."""
    total: int = 0
    """Ticks the current item needs in all."""

    @property
    def lit(self) -> bool:
        """Whether the fire is going."""
        return self.burning > 0

    @property
    def fuel_percent(self) -> int:
        """How much of the current fuel is left, 0 to 100."""
        if not self.burn_total:
            return 0
        return round(100 * max(0, self.burning) / self.burn_total)

    @property
    def progress_percent(self) -> int:
        """How far the current item is done, 0 to 100."""
        if not self.total:
            return 0
        return min(100, round(100 * self.progress / self.total))


def _recipe(slots: Inventory, content: Content) -> SmeltSpec | None:
    stack = slots.slots[INPUT]
    if stack is None:
        return None
    smelt = content.smelting.get(stack.item.name)
    if smelt is None:
        return None
    out = slots.slots[OUTPUT]
    made = content.items[smelt.result.item]
    if out is not None and (
        out.item is not made or out.room < smelt.result.amount
    ):
        return None
    return smelt


def will_light(slots: Inventory, content: Content) -> bool:
    """Tell whether a furnace that is out lights again on the next tick.

    Returns:
        bool: True with something to smelt, room for it and fuel to burn.

    """
    fuel = slots.slots[FUEL]
    return (
        _recipe(slots, content) is not None
        and fuel is not None
        and fuel.item.spec.fuel > 0
    )


def tick_furnace(
    furnace: Furnace, slots: Inventory, content: Content, tick_rate: int
) -> None:
    """Burn fuel, and finish an item when its time has come.

    Fuel is only lit when there is something to smelt and room for it.
    """
    smelt = _recipe(slots, content)
    fuel = slots.slots[FUEL]
    if not furnace.lit and fuel is not None and will_light(slots, content):
        furnace.burning = furnace.burn_total = round(
            fuel.item.spec.fuel * tick_rate
        )
        fuel.amount -= 1
        if fuel.amount <= 0:
            empty = fuel.item.spec.becomes
            slots.slots[FUEL] = (
                ItemStack(content.items[empty]) if empty else None
            )
    if furnace.lit:
        furnace.burning -= 1
        if smelt is None:
            furnace.progress = 0
            return
        furnace.progress += 1
        furnace.total = round(smelt.seconds * tick_rate)
        if furnace.progress >= furnace.total:
            furnace.progress = 0
            _finish(slots, smelt, content)
    else:
        furnace.progress = 0


def _finish(slots: Inventory, smelt: SmeltSpec, content: Content) -> None:
    source = slots.slots[INPUT]
    if source is None:
        return
    source.amount -= 1
    if source.amount <= 0:
        slots.slots[INPUT] = None
    made = ItemStack(content.items[smelt.result.item], smelt.result.amount)
    out = slots.slots[OUTPUT]
    if out is None:
        slots.slots[OUTPUT] = made
    else:
        out.amount += made.amount


def fill_furnace(
    slots: Inventory,
    inventory: Inventory,
    content: Content,
    name: str,
    *,
    maximum: bool = False,
) -> bool:
    """Move ore of a smelting recipe from the inventory into the ore slot.

    One more item per call, or a whole stack with `maximum`. Something
    else in the slot goes back to the inventory first.

    Returns:
        bool: Whether the ore slot holds more than before.

    """
    if name not in content.smelting or name not in content.items:
        return False
    item = content.items[name]
    held = slots.slots[INPUT]
    if held is not None and held.item is not item:
        left = inventory.add(held)
        if left is not None:
            held.amount = left.amount
            return False
        slots.slots[INPUT] = held = None
    have = sum(
        stack.amount
        for stack in inventory.slots
        if stack is not None and stack.item is item
    )
    room = item.spec.max_stack - (held.amount if held else 0)
    count = min(have, room) if maximum else min(have, room, 1)
    if count <= 0:
        return False
    left_to_take = count
    for index, stack in enumerate(inventory.slots):
        if left_to_take <= 0:
            break
        if stack is None or stack.item is not item:
            continue
        taken = min(stack.amount, left_to_take)
        stack.amount -= taken
        left_to_take -= taken
        if stack.amount <= 0:
            inventory.slots[index] = None
    if held is None:
        slots.slots[INPUT] = ItemStack(item, count)
    else:
        held.amount += count
    return True


def click_slot(slots: Inventory, index: int, *, right: bool) -> None:
    """Click a slot of a furnace with the cursor, as the furnace allows.

    The output only gives: whatever is on the cursor is never put in it, a
    click with an empty cursor takes the whole stack and one with the same
    item on the cursor tops that up. The fuel slot takes only fuel. The ore
    slot, like any other storage, takes anything.
    """
    stack, cursor = slots.slots[index], slots.cursor
    if index == OUTPUT:
        if stack is None:
            return
        if cursor is None:
            slots.cursor, slots.slots[index] = stack, None
        elif cursor.can_merge(stack):
            moved = min(cursor.room, stack.amount)
            cursor.amount += moved
            stack.amount -= moved
            if stack.amount == 0:
                slots.slots[index] = None
        return
    if index == FUEL and cursor is not None and cursor.item.spec.fuel <= 0:
        return
    if right:
        slots.right_click(index)
    else:
        slots.left_click(index)
