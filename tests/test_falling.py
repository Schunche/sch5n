# Copyright (c) 2026 Schunche
"""Falling blocks: they sink through liquid and fall through bodies."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.game.config import GameMode
from sch5n.game.content import AIR
from sch5n.game.mobs import KINDS, Mob
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

SIZE = 32
FLOOR = 10
"""Row of the first floor block."""
COLUMN = 4
"""The column the blocks fall in."""
FALL_TICKS = 160
MOB_ID = 700
LIQUID_TILES = 4
"""Tiles of liquid in the shaft tests."""
TEXTURE = 3
"""A texture variant to carry down."""
LOOSE = ("sand", "red_sand", "gravel")


def shaft(content: Content, mode: GameMode = GameMode.SURVIVAL) -> Game:
    """Make a game with a stone floor and a walled shaft to fall down in.

    Returns:
        Game: The game; the player stands on the floor, far from the shaft.

    """
    tiles = TileMap(content.blocks)
    stone = content.blocks.id_of("stone")
    for x in range(-12, 14):
        tiles.set(x, FLOOR, stone)
    for y in range(FLOOR):
        tiles.set(COLUMN - 1, y, stone)
        tiles.set(COLUMN + 1, y, stone)
    game = Game(
        content,
        tiles,
        GameSetup(seed=1, spawn=(-6 * SIZE, 0), mode=mode),
    )
    game.tick(TickInput())
    return game


def fall(game: Game, ticks: int = FALL_TICKS) -> None:
    """Let the game run."""
    for _ in range(ticks):
        game.tick(TickInput())


def column(game: Game) -> list[int]:
    """Block ids of the shaft from the top down.

    Returns:
        list[int]: The ids, row 0 first, up to the floor.

    """
    return [game.tilemap.get(COLUMN, y) for y in range(FLOOR)]


@pytest.mark.parametrize("name", LOOSE)
@pytest.mark.parametrize("liquid", ["water", "lava"])
def test_loose_blocks_sink_through_liquid(
    content: Content, name: str, liquid: str
) -> None:
    """They trade places with each tile of liquid and land on the floor."""
    game = shaft(content)
    wet = content.blocks.id_of(liquid)
    loose = content.blocks.id_of(name)
    for y in (6, 7, 8, 9):
        game.tilemap.set(COLUMN, y, wet)
    game.tilemap.set(COLUMN, 2, loose)
    fall(game)
    ids = column(game)
    assert ids[9] == loose
    assert ids[2] == AIR
    assert ids.count(wet) == LIQUID_TILES  # none made, none lost
    assert ids[5:9] == [wet] * LIQUID_TILES  # the liquid rose by one tile
    assert ids.count(loose) == 1


def test_the_water_over_the_sunk_block_shows_its_surface(
    content: Content,
) -> None:
    """After the swap the top of the water has the top texture."""
    game = shaft(content)
    water = content.blocks.id_of("water")
    top = 7
    for y in (top, top + 1, top + 2):
        game.tilemap.set(COLUMN, y, water, int(y == top))
    game.tilemap.set(COLUMN, 3, content.blocks.id_of("sand"))
    fall(game)
    tops = [y for y in range(FLOOR) if game.tilemap.get(COLUMN, y) == water]
    assert game.tilemap.get(COLUMN, 9) == content.blocks.id_of("sand")
    for y in tops:
        above = game.tilemap.get(COLUMN, y - 1)
        assert game.tilemap.get_variant(COLUMN, y) == int(above == AIR)


def test_a_sunk_block_keeps_its_texture(content: Content) -> None:
    """The variant of a falling block does not change on the way down."""
    game = shaft(content)
    game.tilemap.set(COLUMN, 2, content.blocks.id_of("gravel"), TEXTURE)
    fall(game)
    assert game.tilemap.get(COLUMN, 9) == content.blocks.id_of("gravel")
    assert game.tilemap.get_variant(COLUMN, 9) == TEXTURE


def stand_in_shaft(game: Game, row: int = 9) -> None:
    """Put the player in the shaft, feet on `row`, and let go of him."""
    body = game.player.body
    body.x = COLUMN * SIZE + (SIZE - body.w) / 2
    body.y = (row + 1) * SIZE - body.h
    body.vx = body.vy = 0.0


def test_a_falling_block_hurts_a_player_once_and_falls_through(
    content: Content,
) -> None:
    """The damage is the block's own, taken once, not once per tile."""
    game = shaft(content)
    stand_in_shaft(game)
    health = game.player.vitals.health
    game.tilemap.set(COLUMN, 2, content.blocks.id_of("sand"))
    fall(game)
    sand = content.blocks.by_name("sand")
    assert sand.spec.crush > 0
    assert game.player.vitals.health == health - sand.spec.crush
    assert game.tilemap.get(COLUMN, 9) == sand.id  # rests on the floor
    body = game.player.body
    assert body.y + body.h <= 9 * SIZE + 1  # standing on it, not inside it


def test_damage_follows_the_block(content: Content) -> None:
    """Gravel hits harder than sand, as the data says."""
    damage = {}
    for name in ("sand", "gravel"):
        game = shaft(content)
        stand_in_shaft(game)
        health = game.player.vitals.health
        game.tilemap.set(COLUMN, 2, content.blocks.id_of(name))
        fall(game)
        damage[name] = health - game.player.vitals.health
        assert damage[name] == content.blocks.by_name(name).spec.crush
    assert damage["gravel"] > damage["sand"]


def test_a_second_block_hurts_again(content: Content) -> None:
    """Each block that falls on someone hurts: once per fall."""
    game = shaft(content)
    stand_in_shaft(game)
    health = game.player.vitals.health
    sand = content.blocks.by_name("sand")
    game.tilemap.set(COLUMN, 1, sand.id)
    game.tilemap.set(COLUMN, 2, sand.id)
    fall(game)
    assert game.player.vitals.health == health - 2 * sand.spec.crush


def test_creative_players_are_not_hurt(content: Content) -> None:
    """Falling blocks pass through a creative player, who is unharmed."""
    game = shaft(content, GameMode.CREATIVE)
    stand_in_shaft(game)
    health = game.player.vitals.health
    game.tilemap.set(COLUMN, 2, content.blocks.id_of("sand"))
    fall(game)
    assert game.player.vitals.health == health
    assert game.tilemap.get(COLUMN, 9) == content.blocks.id_of("sand")


def test_being_crushed_is_announced(content: Content) -> None:
    """A player who dies of it is said to have been crushed by the block."""
    game = shaft(content)
    stand_in_shaft(game)
    game.player.name = "Ada"
    game.player.vitals.health = 1
    game.tilemap.set(COLUMN, 2, content.blocks.id_of("red_sand"))
    fall(game)
    assert "Ada was crushed by falling red sand" in game.announcements
    assert game.player.deaths == 1


def test_a_falling_block_hurts_creatures_and_may_kill_them(
    content: Content,
) -> None:
    """A creature takes the damage too, once, and is lifted onto the block."""
    game = shaft(content)
    cow = Mob(KINDS["cow"], (COLUMN * SIZE + 4, FLOOR * SIZE - 40))
    cow.health = 50
    game.mobs[MOB_ID] = cow
    game.tilemap.set(COLUMN, 2, content.blocks.id_of("sand"))
    for _ in range(FALL_TICKS):
        game.tick(TickInput())
        cow.body.x = COLUMN * SIZE + 4
        cow.knock = 0.0
    sand = content.blocks.by_name("sand")
    assert cow.health == 50 - sand.spec.crush
    assert game.tilemap.get(COLUMN, 9) == sand.id
    assert cow.body.y + cow.body.h <= 9 * SIZE + 1


def test_a_creature_can_be_crushed_to_death(content: Content) -> None:
    """Enough damage and the creature is gone."""
    game = shaft(content)
    cow = Mob(KINDS["cow"], (COLUMN * SIZE + 4, FLOOR * SIZE - 40))
    cow.health = 1
    game.mobs[MOB_ID] = cow
    game.tilemap.set(COLUMN, 2, content.blocks.id_of("gravel"))
    fall(game)
    assert MOB_ID not in game.mobs
    assert game.tilemap.get(COLUMN, 9) == content.blocks.id_of("gravel")


def test_a_block_falls_through_everyone_in_its_way(content: Content) -> None:
    """Players and creatures at different heights are all hurt."""
    game = shaft(content)
    stand_in_shaft(game)
    health = game.player.vitals.health
    cow = Mob(KINDS["cow"], (COLUMN * SIZE + 4, 4 * SIZE))
    cow.health = 50
    game.mobs[MOB_ID] = cow
    game.tilemap.set(COLUMN, 0, content.blocks.id_of("sand"))
    for _ in range(FALL_TICKS):
        game.tick(TickInput())
        if MOB_ID in game.mobs:
            cow.knock = 0.0
    crush = content.blocks.by_name("sand").spec.crush
    assert game.player.vitals.health == health - crush
    assert game.tilemap.get(COLUMN, 9) == content.blocks.id_of("sand")
    assert MOB_ID not in game.mobs or cow.health == 50 - crush


def test_the_damage_is_data(content: Content) -> None:
    """The loose blocks all carry a damage and a cause in `blocks.json`."""
    loose = [block for block in content.blocks if block.spec.falls]
    assert {block.name for block in loose} == set(LOOSE)
    for block in loose:
        assert block.spec.crush > 0
        assert block.spec.crush_cause.startswith("was crushed by")
