# Copyright (c) 2026 Schunche
"""The line that says what a right click does to a block."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.client.aim import is_interactive
from sch5n.client.block_hint import block_hint
from sch5n.i18n import set_language

if TYPE_CHECKING:
    from sch5n.game.content import Content

KEY = "Right click"


@pytest.mark.parametrize(
    ("name", "said"),
    [
        ("wooden_door", "Right click: open"),
        ("wooden_door_open", "Right click: close"),
        ("trapdoor", "Right click: open"),
        ("fence_gate_open", "Right click: close"),
        ("chest", "Right click: open"),
        ("furnace", "Right click: open"),
        ("bed", "Right click: set home, sleep at night"),
        ("sign", "Right click: read or write"),
        ("stone", None),
        ("ladder", None),
        ("dirt", None),
    ],
)
def test_each_usable_block_says_what_a_click_does(
    content: Content, name: str, said: str | None
) -> None:
    """Doors open or close, chests open, beds set home, plain blocks: none."""
    assert block_hint(content.blocks.by_name(name), KEY) == said


def test_every_block_a_click_uses_has_a_hint(content: Content) -> None:
    """No chest, door, bed, sign or banner is left without a line.

    Crafting stations are used only with the smart cursor, or by opening
    the inventory, so they have none.
    """
    lonely = [
        block.name
        for block in content.blocks
        if is_interactive(block.spec)
        and block.spec.station is None
        and block_hint(block, KEY) is None
    ]
    assert lonely == []


def test_the_hint_is_translated(content: Content) -> None:
    """The key is passed in the language in use already."""
    set_language("hu")
    assert (
        block_hint(content.blocks.by_name("wooden_door"), "Jobb kattintás")
        == "Jobb kattintás: nyitás"
    )
