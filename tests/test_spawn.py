# Copyright (c) 2026 Schunche
"""Where a new player starts in a generated world."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.world.terrain import (
    HILL_WOOD_VERSION,
    SPAWN_ROOM,
    SPAWN_SHORE,
    SPAWN_WOOD,
    WATER_LEVEL,
    WOOD_VERSION,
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


HOMES_BEFORE = [45, 0, 0, -65, 0, 0, 0, -100, 0, 111, -53, 17, -2, 0, 158, 0]
"""The spawn columns of seeds 1 to 16 in terrain version 22."""
CLEAR_SLACK = 10
"""Columns a spawn point may be moved off to keep clear of a tree or a hut."""


def test_old_worlds_keep_their_spawn_column(content: Content) -> None:
    """Worlds of version 22 and before start where they always did."""
    found = [
        Terrain(content.blocks, seed, version=WOOD_VERSION - 1).dry_column(0)
        for seed in range(1, len(HOMES_BEFORE) + 1)
    ]
    assert found == HOMES_BEFORE


@pytest.mark.parametrize("seed", SEEDS)
def test_a_new_player_starts_with_a_tree_in_reach(
    content: Content, seed: int
) -> None:
    """A tree stands within a short walk, for wood in the first minutes."""
    game = start(content, seed)
    terrain = game.tilemap.terrain
    assert terrain is not None
    column = int(game.player.body.center[0] // SIZE)
    reach = SPAWN_WOOD + CLEAR_SLACK
    trunks = [
        (x, y)
        for x in range(column - reach, column + reach + 1)
        for y in range(terrain.surface(x) - 12, terrain.surface(x))
        if (block := content.blocks.get(game.tilemap.get(x, y)))
        and block.spec.tree is not None
    ]
    assert trunks


TREELESS_SEEDS = (215, 260, 491, 2025, 2062, 2146, 2185, 2205, 2301)
"""Worlds found by scanning seeds 0 to 2499: version 26 starts them on level
ground with no tree within `SPAWN_WOOD` columns."""
HOMES_26 = [0, 161, 0, -71, -63, 0, 0, 0, 0]
"""Their spawn columns in terrain version 26."""
HOMES_27 = [-31, 97, 231, -71, -136, 0, -178, -138, 215]
"""Their spawn columns in terrain version 27."""
STILL_TREELESS = (2025, 2146)
"""Of them, the worlds with no land with a tree in reach at all."""


def test_old_worlds_keep_their_spawn_even_without_wood(
    content: Content,
) -> None:
    """Version 26 and before start where they always did."""
    found = [
        Terrain(
            content.blocks, seed, version=HILL_WOOD_VERSION - 1
        ).dry_column(0)
        for seed in TREELESS_SEEDS
    ]
    assert found == HOMES_26


def test_a_world_without_wood_on_level_ground_starts_on_uneven_ground(
    content: Content,
) -> None:
    """Better a slope with a tree in reach than level ground with none."""
    homes = []
    for seed in TREELESS_SEEDS:
        terrain = Terrain(content.blocks, seed)
        column = terrain.dry_column(0)
        homes.append(column)
        wooded = terrain._has_wood(column)  # ruff: ignore[private-member-access]
        assert wooded == (seed not in STILL_TREELESS)
    assert homes == HOMES_27
