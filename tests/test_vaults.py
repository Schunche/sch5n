# Copyright (c) 2026 Schunche
"""Tests for buried vaults and their treasure."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.world.terrain import HUT_WIDTH, Terrain
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content


def find_chest(content: Content, tiles: TileMap) -> tuple[int, int]:
    """Find a treasure chest in a streamed world.

    Returns:
        tuple[int, int]: Its tile.

    Raises:
        AssertionError: There is none.

    """
    chest = content.blocks.id_of("treasure_chest")
    for x in range(-400, 400, 16):
        tiles.ensure_area(x, 40, x + 16, 160)
        found = np.argwhere(tiles.region(x, 40, x + 16, 160) == chest)
        if len(found):
            row, column = found[0].tolist()
            return x + column, 40 + row
    msg = "no vault"
    raise AssertionError(msg)


def test_vaults_are_buried_with_a_chest_and_walls(content: Content) -> None:
    """A vault is a room with a chest and light inside.

    Its walls are stone brick, sandstone in deserts and ice in tundra.
    """
    tiles = TileMap(content.blocks)
    tiles.terrain = Terrain(content.blocks, 4)
    x, y = find_chest(content, tiles)
    walls = {
        content.blocks.id_of(name)
        for name in ("stone_bricks", "sandstone", "ice", "terracotta")
    }
    assert tiles.get(x, y + 1) in walls
    assert tiles.get(x, y - 1) == 0
    torch = content.blocks.id_of("torch")
    assert any(tiles.get(x + d, y) == torch for d in range(-4, 5))


def test_treasure_chests_hold_loot_that_stays_put(content: Content) -> None:
    """Opening fills the chest the same way every time; breaking spills it."""
    tiles = TileMap(content.blocks)
    tiles.terrain = Terrain(content.blocks, 4)
    x, y = find_chest(content, tiles)
    game = Game(content, tiles, GameSetup(seed=4, spawn=(0.0, 0.0)))
    chest = game.chest_at(x, y)
    assert chest is not None
    first = [(s.item.name, s.amount) for s in chest if s is not None]
    assert first
    assert game.chest_at(x, y) is chest
    other = Game(content, tiles, GameSetup(seed=4, spawn=(0.0, 0.0)))
    again = other.chest_at(x, y)
    assert again is not None
    assert first == [(s.item.name, s.amount) for s in again if s is not None]
    plain = content.blocks.id_of("chest")
    tiles.set(0, 0, plain)
    empty = game.chest_at(0, 0)
    assert empty is not None
    assert not any(empty)
    game.tick(TickInput())


def test_deserts_grow_cacti_that_prick(content: Content) -> None:
    """Cacti stand on sand and hurt a player who touches them."""
    cactus = content.blocks.id_of("cactus")
    sand = content.blocks.id_of("sand")
    tiles = TileMap(content.blocks)
    tiles.terrain = Terrain(content.blocks, 4)
    spot = None
    for x in range(-600, 600, 16):
        tiles.ensure_area(x, -10, x + 16, 40)
        found = np.argwhere(tiles.region(x, -10, x + 16, 40) == cactus)
        if len(found):
            row, column = found[0].tolist()
            spot = (x + column, -10 + row)
            break
    assert spot is not None
    x, y = spot
    while tiles.get(x, y + 1) == cactus:
        y += 1
    assert tiles.get(x, y + 1) == sand
    game = Game(content, tiles, GameSetup(seed=4, spawn=(0.0, 0.0)))
    size = content.game.tile_size
    body = game.player.body
    body.x, body.y = x * size + 4, y * size - 4
    health = game.player.vitals.health
    for _ in range(30):
        body.vy = 0.0
        game.tick(TickInput())
    assert game.player.vitals.health < health


def test_deserts_have_dead_bushes_on_sand(content: Content) -> None:
    """Dead bushes dot the dry sand."""
    bush = content.blocks.id_of("dead_bush")
    sand = content.blocks.id_of("sand")
    red_sand = content.blocks.id_of("red_sand")
    tiles = TileMap(content.blocks)
    tiles.terrain = Terrain(content.blocks, 4)
    found = 0
    for x in range(-600, 600, 16):
        tiles.ensure_area(x, -10, x + 16, 40)
        region = tiles.region(x, -10, x + 16, 40)
        for row, column in np.argwhere(region == bush).tolist():
            found += 1
            assert region[row + 1, column] in {sand, red_sand}
    assert found > 3  # ruff: ignore[magic-value-comparison]


def test_plains_have_huts_with_treasure(content: Content) -> None:
    """A hut is a planks room standing on the plains with a chest in it."""
    chest = content.blocks.id_of("treasure_chest")
    planks = content.blocks.id_of("oak_planks")
    tiles = TileMap(content.blocks)
    terrain = Terrain(content.blocks, 4)
    tiles.terrain = terrain
    spot = None
    for x in range(-1500, 1500, 16):
        tiles.ensure_area(x, -10, x + 16, 40)
        found = np.argwhere(tiles.region(x, -10, x + 16, 40) == chest)
        for row, column in found.tolist():
            biome = terrain.biome_names(np.array([x + column]))[0]
            if -10 + row < 20 and biome == "plains":  # ruff: ignore[magic-value-comparison]
                spot = (x + column, -10 + row)
        if spot is not None:
            break
    assert spot is not None
    x, y = spot
    assert tiles.get(x, y + 1) == planks
    assert tiles.get(x, y - 1) == 0
    assert tiles.get(x, y - 3) == planks
    doorway = x - HUT_WIDTH // 2
    assert tiles.get(doorway, y) == content.blocks.id_of("wooden_door_open")
    assert tiles.get(doorway, y - 1) == content.blocks.id_of(
        "wooden_door_open"
    )
    assert terrain.biome_names(np.array([x]))[0] == "plains"


def test_mineshafts_are_timbered_corridors_ending_in_a_chest(
    content: Content,
) -> None:
    """A mineshaft is a lit, plank-floored tunnel with a chest at its end."""
    chest = content.blocks.id_of("treasure_chest")
    planks = content.blocks.id_of("oak_planks")
    torch = content.blocks.id_of("torch")
    tiles = TileMap(content.blocks)
    terrain = Terrain(content.blocks, 4)
    tiles.terrain = terrain
    x, y = terrain.nearest_mine(0, 100)
    tiles.ensure_area(x - 40, y - 4, x + 4, y + 4)
    assert tiles.get(x, y) == chest
    assert tiles.get(x, y + 1) == planks
    assert tiles.get(x - 1, y - 1) in {0, planks}
    row = tiles.region(x - 30, y, x, y + 1)[0]
    assert (row == torch).any()
    assert tiles.get(x - 1, y) in {0, torch}


def test_deserts_have_sandstone_wells_with_water(content: Content) -> None:
    """A well is a sandstone basin holding water in the desert."""
    water = content.blocks.id_of("water")
    sandstone = content.blocks.id_of("sandstone")
    tiles = TileMap(content.blocks)
    terrain = Terrain(content.blocks, 4)
    tiles.terrain = terrain
    x, y = terrain.nearest_well(0)
    tiles.ensure_area(x - 4, y - 4, x + 4, y + 6)
    assert tiles.get(x, y) == water
    assert tiles.get(x, y + 1) == water
    assert tiles.get(x, y + 2) == sandstone
    assert tiles.get(x - 2, y - 1) == sandstone  # the rim stands higher
    assert tiles.get(x, y - 1) == 0
    assert terrain.biome_names(np.array([x]))[0] == "desert"


def test_gravel_pockets_hide_in_the_stone(content: Content) -> None:
    """Underground gravel turns up somewhere in the first stretch of world."""
    gravel = content.blocks.id_of("gravel")
    tiles = TileMap(content.blocks)
    tiles.terrain = Terrain(content.blocks, 4)
    tiles.ensure_area(-200, 0, 200, 150)
    found = sum(
        tiles.get(x, y) == gravel for x in range(-200, 200) for y in range(150)
    )
    assert found > 0
