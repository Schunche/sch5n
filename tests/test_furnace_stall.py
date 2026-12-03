# Copyright (c) 2026 Schunche
"""The furnace screen says why nothing is being smelted."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

from sch5n.client.furnace_view import draw_arrow, stall
from sch5n.game.inventory import Inventory, ItemStack
from sch5n.game.smelting import FUEL, INPUT, OUTPUT

if TYPE_CHECKING:
    from sch5n.game.content import Content

SLOTS = 3


def furnace(
    content: Content, ore: str | None, fuel: str | None, out: str | None
) -> Inventory:
    """Fill the three slots of a furnace.

    Returns:
        Inventory: The slots.

    """
    slots = Inventory(SLOTS)
    for index, name in ((INPUT, ore), (FUEL, fuel), (OUTPUT, out)):
        if name is not None:
            slots.slots[index] = ItemStack(content.items[name])
    return slots


@pytest.mark.parametrize(
    ("stuff", "burning", "said"),
    [
        ((None, None, None), False, None),
        (("iron_ore", None, None), False, "Add fuel to start smelting"),
        (("iron_ore", "charcoal", None), False, None),
        (("iron_ore", None, None), True, None),
        (("stick", "charcoal", None), False, "This cannot be smelted"),
        (
            ("iron_ore", "charcoal", "stick"),
            True,
            "Take the result out first",
        ),
    ],
)
def test_a_stuck_furnace_names_what_it_waits_for(
    content: Content,
    stuff: tuple[str | None, str | None, str | None],
    said: str | None,
    *,
    burning: bool,
) -> None:
    """Missing fuel, an ore that does not smelt, an output in the way."""
    slots = furnace(content, *stuff)
    assert stall(slots.slots, content.smelting, burning=burning) == said


def test_a_full_result_slot_blocks_the_furnace(content: Content) -> None:
    """The same item at its stack limit leaves no room for one more."""
    slots = furnace(content, "iron_ore", "charcoal", None)
    made = content.items[content.smelting["iron_ore"].result.item]
    slots.slots[OUTPUT] = ItemStack(made, made.spec.max_stack)
    assert (
        stall(slots.slots, content.smelting, burning=True)
        == "Take the result out first"
    )


def test_the_arrow_brightens_under_the_mouse() -> None:
    """Only the unfilled part of the arrow changes when it is lit."""

    def colours(*, lit: bool) -> list[object]:
        batch = MagicMock()
        draw_arrow(batch, (0.0, 0.0), 2.0, 50, lit=lit)
        return [call.args[1] for call in batch.shape.call_args_list]

    plain, lit = colours(lit=False), colours(lit=True)
    assert len(plain) == len(lit)
    assert plain != lit
    assert set(plain) - set(lit)
    assert any(a == b for a, b in zip(plain, lit, strict=True))
