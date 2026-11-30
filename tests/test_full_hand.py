# Copyright (c) 2026 Schunche
"""Holding something never makes the hand worse."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.game.inventory import ItemStack
from sch5n.game.mobs import KINDS, Mob
from sch5n.game.session import HAND_DAMAGE, Game, GameSetup, TickInput
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content

TICKS = 600
SIZE = 32
MOB_ID = 700
QUICK_TICKS = 600
"""Ten seconds: far too short to chop a log by hand."""
LOG_TICKS = 3000


def game_holding(content: Content, item: str | None) -> Game:
    """Start a game whose player holds only `item`.

    Returns:
        Game: The game.

    """
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    game.tick(TickInput())
    inventory = game.player.inventory
    for index in range(len(inventory)):
        inventory.slots[index] = None
    if item is not None:
        inventory.slots[inventory.selected] = ItemStack(content.items[item])
    return game


def beside(game: Game) -> tuple[int, int]:
    """Find the tile right of the player's feet.

    Returns:
        tuple[int, int]: The tile.

    """
    body = game.player.body
    return int(body.center[0] // SIZE) + 1, int((body.y + body.h - 1) // SIZE)


def use_until_gone(game: Game, tile: tuple[int, int], block: int) -> bool:
    """Use the held item on a tile until its block is gone.

    Returns:
        bool: Whether it went.

    """
    for _ in range(TICKS):
        game.tick(TickInput(use=True, target=tile))
        if game.tilemap.get(*tile) != block:
            return True
    return False


@pytest.mark.parametrize(
    "held", [None, "dirt_block", "poppy", "apple", "wooden_pickaxe"]
)
def test_flowers_are_picked_whatever_is_held(
    content: Content, held: str | None
) -> None:
    """A flower comes off with an empty hand, a block, food or a pickaxe."""
    game = game_holding(content, held)
    tile = beside(game)
    poppy = content.blocks.id_of("poppy")
    game.tilemap.set(*tile, poppy)
    assert use_until_gone(game, tile, poppy)


@pytest.mark.parametrize("held", ["wooden_pickaxe", "wooden_shovel"])
def test_a_tool_that_does_not_suit_leaves_still_breaks_them(
    content: Content, held: str
) -> None:
    """Leaves give way to a pickaxe like to a bare hand."""
    game = game_holding(content, held)
    tile = beside(game)
    leaf = content.blocks.id_of("oak_leaf")
    game.tilemap.set(*tile, leaf)
    assert use_until_gone(game, tile, leaf)


@pytest.mark.parametrize("held", [None, "dirt_block", "poppy"])
def test_a_creature_can_be_punched(content: Content, held: str | None) -> None:
    """Clicking a creature in reach with no weapon punches it."""
    game = game_holding(content, held)
    tile = beside(game)
    mob = Mob(KINDS["slime"], (tile[0] * SIZE, tile[1] * SIZE))
    game.mobs[MOB_ID] = mob
    health = mob.health
    for _ in range(TICKS):
        game.tick(
            TickInput(
                use=True,
                target=(
                    int(mob.body.center[0] // SIZE),
                    int(mob.body.center[1] // SIZE),
                ),
            )
        )
        if mob.health < health:
            break
    assert mob.health == health - HAND_DAMAGE


def test_bare_hands_chop_a_log_very_slowly(content: Content) -> None:
    """A log gives way to bare hands, but only after many blows."""
    game = game_holding(content, None)
    tile = beside(game)
    log = content.blocks.id_of("oak_log")
    game.tilemap.set(*tile, log)
    for _ in range(QUICK_TICKS):
        game.tick(TickInput(use=True, target=tile))
    assert game.tilemap.get(*tile) == log
    for _ in range(LOG_TICKS):
        game.tick(TickInput(use=True, target=tile))
        if game.tilemap.get(*tile) != log:
            break
    assert game.tilemap.get(*tile) != log


def test_every_shovel_block_gives_way_to_hands(content: Content) -> None:
    """Soft ground, whatever biome it is from, breaks by hand too."""
    soft = [
        block.name
        for block in content.blocks
        if block.spec.tool == "shovel" and block.spec.hand_power <= 0
    ]
    assert soft == []
