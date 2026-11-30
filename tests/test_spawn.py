# Copyright (c) 2026 Schunche
"""Where a new player starts in a generated world."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.world.terrain import (
    SPAWN_ROOM,
    SPAWN_SHORE,
    WATER_LEVEL,
    Terrain,
)
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEEDS = range(1, 41)
"""Enough seeds to meet lakes, beaches, forests and mountains at the start."""
SETTLE_TICKS = 5
SIZE = 32


def start(content: Content, seed: int) -> Game:
    """Start a new player in a generated world.

    Returns:
        Game: The game after a few ticks.

    """
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, seed)
    game = Game(content, tilemap, GameSetup(seed=seed, spawn=(0.0, 0.0)))
    for _ in range(SETTLE_TICKS):
        game.tick(TickInput())
    return game


@pytest.mark.parametrize("seed", SEEDS)
def test_a_new_player_starts_on_dry_land_with_room(
    content: Content, seed: int
) -> None:
    """No spawn in water, on a shoal or a narrow beach of a lake."""
    game = start(content, seed)
    terrain = game.tilemap.terrain
    assert terrain is not None
    column = int(game.player.body.center[0] // SIZE)
    for near in range(column - SPAWN_ROOM, column + SPAWN_ROOM + 1):
        assert terrain.surface(near) <= WATER_LEVEL - SPAWN_SHORE


@pytest.mark.parametrize("seed", SEEDS)
def test_a_new_player_does_not_start_inside_a_tree(
    content: Content, seed: int
) -> None:
    """Logs and leaves are not solid, so the spawn must keep clear of them."""
    game = start(content, seed)
    body = game.player.body
    for x in range(
        int(body.x // SIZE), int((body.x + body.w - 1) // SIZE) + 1
    ):
        for y in range(
            int(body.y // SIZE), int((body.y + body.h - 1) // SIZE) + 1
        ):
            block = content.blocks.get(game.tilemap.get(x, y))
            assert block is None or block.spec.tree is None


ANIMAL_TICKS = 4000
"""Long enough for a good many animals to try to come."""


def test_animals_never_come_out_inside_the_ground(content: Content) -> None:
    """Wide animals only come where their whole body is in the open.

    The ground here is full of steps one block high.
    """
    tilemap = TileMap(content.blocks)
    grass = content.blocks.id_of("grass")
    for x in range(-60, 60):
        for y in range(10, 14):
            tilemap.set(x, y, grass)
        if x % 2:
            tilemap.set(x, 9, grass)
    game = Game(content, tilemap, GameSetup(seed=3, spawn=(0, 0)))
    came = 0
    for _ in range(ANIMAL_TICKS):
        game.tick(TickInput())
        for mob in game.mobs.values():
            came += 1
            body = mob.body.rect
            assert not tilemap.any_solid(
                int(body.x // SIZE),
                int(body.y // SIZE),
                int((body.x + body.w - 1) // SIZE) + 1,
                int((body.y + body.h - 1) // SIZE) + 1,
            ), mob.kind.name
    assert came
