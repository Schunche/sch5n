# Copyright (c) 2026 Schunche
"""The line that says what a right click does to a block."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.client.aim import is_interactive
from sch5n.client.block_hint import block_hint
from sch5n.client.hints import Controls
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
        ("ladder", "Hold Space: climb"),
        ("crafting_bench", "Tab: craft here"),
        ("smithy", "Tab: craft here"),
        ("campfire", "Right click with raw food: cook it"),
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

    Crafting stations are used with the smart cursor, or by opening the
    inventory: their hint names the inventory key.
    """
    lonely = [
        block.name
        for block in content.blocks
        if is_interactive(block.spec) and block_hint(block, KEY) is None
    ]
    assert lonely == []


def test_the_hint_is_translated(content: Content) -> None:
    """The key is passed in the language in use already."""
    set_language("hu")
    assert (
        block_hint(content.blocks.by_name("wooden_door"), "Jobb kattintás")
        == "Jobb kattintás: nyitás"
    )


def test_a_ladder_and_a_station_name_the_key_the_player_has_set(
    content: Content,
) -> None:
    """The jump and inventory keys come from the player's own bindings."""
    set_language("hu")
    keys = Controls(jump="W", inventory="E")
    assert (
        block_hint(content.blocks.by_name("ladder"), KEY, keys)
        == "W nyomva tartva: mászás"
    )
    assert (
        block_hint(content.blocks.by_name("loom"), KEY, keys)
        == "E: barkácsolás itt"
    )


def test_a_button_or_key_with_no_binding_is_not_named(
    content: Content,
) -> None:
    """Nothing is said of a use that has no key to do it with."""
    set_language("en")
    assert block_hint(content.blocks.by_name("wooden_door"), "") is None
    bare = Controls(jump="", inventory="")
    assert block_hint(content.blocks.by_name("ladder"), KEY, bare) is None
    assert block_hint(content.blocks.by_name("loom"), KEY, bare) is None
    assert block_hint(content.blocks.by_name("loom"), "", Controls())


def test_every_climbable_block_has_a_hint(content: Content) -> None:
    """A block that is climbed says which key climbs it."""
    set_language("en")
    lonely = [
        block.name
        for block in content.blocks
        if block.spec.climbable and block_hint(block, KEY) is None
    ]
    assert lonely == []
