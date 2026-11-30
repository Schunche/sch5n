# Copyright (c) 2026 Schunche
"""Weapons never break blocks; hands and plain items hit creatures."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.game.config import GameMode
from sch5n.game.content import AIR
from sch5n.game.inventory import ItemStack
from sch5n.game.session import SMASH_TICKS, Game, TickInput
from tests.test_mobs import GROUND, TILE, add_slime, make_game

if TYPE_CHECKING:
    from sch5n.game.content import Content

SLOT = 2
TOUGH = 100
"""Health of a creature that survives any number of punches."""
PUNCHES_PER_SECOND = 2
RESTED = 10**6
"""A use cooldown long over."""
EMPTY = 8
"""A hotbar slot with nothing in it."""
SWING_TICKS = 90
"""Long enough for several swings and every landing."""
ROCK = (1, GROUND // TILE - 1)
"""A tile just above the ground of the flat world, in reach."""
WEAPONS = ("iron_sword", "wooden_sword", "bow", "sling")
SOFT = ("stone", "dirt", "oak_leaf", "oak_log_leaf", "oak_sapling", "lantern")
"""Blocks a hand, a tool or a creative blow would break, trim or pick."""


def hold(game: Game, content: Content, item: str) -> None:
    """Put an item in a hotbar slot and select it."""
    game.inventory.slots[SLOT] = ItemStack(content.items[item])
    game.inventory.select(SLOT)


def hold_use(game: Game, ticks: int, target: tuple[int, int]) -> None:
    """Hold the use button on a tile."""
    for _ in range(ticks):
        game.tick(TickInput(use=True, target=target))


def test_the_weapons_are_the_pure_weapons(content: Content) -> None:
    """Swords, the bow and the sling are weapons; tools and hands are not."""
    for name in WEAPONS:
        assert content.items[name].is_weapon
    for name in ("iron_pickaxe", "iron_axe", "iron_hammer", "iron_lopper"):
        assert not content.items[name].is_weapon
    assert not content.items["dirt_block"].is_weapon
    for item in content.items:
        if item.spec.tool_power.keys() - {"sword"}:
            assert not item.is_weapon


@pytest.mark.parametrize("mode", [GameMode.SURVIVAL, GameMode.CREATIVE])
@pytest.mark.parametrize("weapon", WEAPONS)
@pytest.mark.parametrize("block", SOFT)
def test_a_weapon_breaks_no_block(
    content: Content, mode: GameMode, weapon: str, block: str
) -> None:
    """Swinging or firing a weapon at a block leaves it as it was."""
    game = make_game(content, mode)
    placed = content.blocks.id_of(block)
    game.tilemap.set(*ROCK, placed)
    hold(game, content, weapon)
    hold_use(game, SWING_TICKS, ROCK)
    assert game.tilemap.get(*ROCK) == placed
    assert not game.tilemap.damage
    assert not game.floating_items


def test_a_tool_still_breaks_the_block(content: Content) -> None:
    """Only weapons are held back: the same swing with a pickaxe works."""
    game = make_game(content, GameMode.CREATIVE)
    game.tilemap.set(*ROCK, content.blocks.id_of("stone"))
    hold(game, content, "iron_pickaxe")
    hold_use(game, SWING_TICKS, ROCK)
    assert game.tilemap.get(*ROCK) != content.blocks.id_of("stone")


def tile_of(game: Game) -> tuple[int, int]:
    """Find the tile a creature stands in.

    Returns:
        tuple[int, int]: Column and row of its middle.

    """
    mob = next(iter(game.mobs.values()))
    return (int(mob.body.center[0] // TILE), int(mob.body.center[1] // TILE))


@pytest.mark.parametrize("mode", [GameMode.SURVIVAL, GameMode.CREATIVE])
@pytest.mark.parametrize("item", [None, "dirt_block", "torch", "stick"])
def test_hands_and_plain_items_hit_creatures(
    content: Content, mode: GameMode, item: str | None
) -> None:
    """Bare hands and plain items punch a creature in every game mode.

    Hostile creatures ignore creative players but can be hit by them.
    """
    game = make_game(content, mode)
    slime = add_slime(game, game.player.body.x + TILE)
    assert slime.kind.damage > 0
    if item is None:
        game.inventory.select(EMPTY)
    else:
        hold(game, content, item)
    health = slime.health
    hold_use(game, SWING_TICKS, tile_of(game))
    assert slime.health < health


def test_a_punch_in_creative_still_smashes_blocks(content: Content) -> None:
    """The creature first rule leaves the instant block breaking alone."""
    game = make_game(content, GameMode.CREATIVE)
    game.tilemap.set(*ROCK, content.blocks.id_of("stone"))
    game.inventory.select(EMPTY)
    hold_use(game, SMASH_TICKS + 1, ROCK)
    assert game.tilemap.get(*ROCK) == AIR


def test_holding_use_on_a_creature_punches_twice_a_second(
    content: Content,
) -> None:
    """A second of held use lands about two punches, in any game mode."""
    for mode in (GameMode.SURVIVAL, GameMode.CREATIVE):
        game = make_game(content, mode)
        slime = add_slime(game, game.player.body.x + TILE)
        slime.health = TOUGH
        game.inventory.select(EMPTY)
        for _ in range(content.game.tick_rate):
            game.tick(TickInput())  # rested: the first blow is at once
        for _ in range(content.game.tick_rate):
            game.tick(TickInput(use=True, target=tile_of(game)))
        assert TOUGH - slime.health == PUNCHES_PER_SECOND


def test_a_punched_creature_shrugs_off_the_next_punch(
    content: Content,
) -> None:
    """Nobody can punch it again inside the grace time, even a second hand."""
    game = make_game(content)
    first = next(iter(game.players))
    second = game.add_player("other")
    for player in game.players.values():
        player.body.x = game.player.body.x
        player.body.y = game.player.body.y
        player.use_cooldown = RESTED
        player.inventory.select(EMPTY)
    slime = add_slime(game, game.player.body.x + TILE)
    slime.health = TOUGH
    inp = TickInput(use=True, target=tile_of(game))
    game.step_player(first, inp)
    game.step_player(second, inp)
    assert TOUGH - slime.health == 1
