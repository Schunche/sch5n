# Copyright (c) 2026 Schunche
"""Biomes keep their own rock far below the surface (terrain version 11)."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.content import AIR
from sch5n.world import strata
from sch5n.world.terrain import (
    ANCHOR_VERSION,
    DEEP_VERSION,
    MAX_CY,
    WALLS_VERSION,
    Terrain,
)
from sch5n.world.tilemap import CHUNK_SIZE

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEEDS = (1, 2, 3)
"""Worlds searched."""
SPAN = range(-45, 45, 2)
"""Chunk columns searched, a little over two thousand tiles."""
DEEP = 12
"""Rows under the surface from which the deep rock is looked at."""
SHALLOW = 2
"""Rows under the surface that deep rock never reaches."""
MIN_TILES = 20
"""Tiles of a kind of rock that a biome must show."""
MIN_SHIFTS = 8
"""Different shifts a border must show."""
MAX_STEP = 4
"""Most columns two neighbouring tiles' lookups may differ by."""
ROWS = range(8)
"""Chunk rows searched."""


def deep_blocks(content: Content, seed: int) -> dict[str, Counter[str]]:
    """Count the blocks deep under every biome of a world.

    Returns:
        dict[str, Counter[str]]: Block names by biome of the column.

    """
    terrain = Terrain(content.blocks, seed)
    names = {block.id: block.name for block in content.blocks}
    names[AIR] = "air"
    found: dict[str, Counter[str]] = {}
    for cx in SPAN:
        columns = np.arange(cx * CHUNK_SIZE, (cx + 1) * CHUNK_SIZE)
        biomes = terrain.biome_names(columns)
        heights = terrain.heights(cx)
        for cy in ROWS:
            chunk = terrain.chunk(cx, cy)
            if chunk is None:
                continue
            rows = np.arange(cy * CHUNK_SIZE, (cy + 1) * CHUNK_SIZE)
            deep = rows[:, None] - heights[None, :] >= DEEP
            for index, biome in enumerate(biomes):
                tiles = chunk.blocks[deep[:, index], index]
                found.setdefault(biome, Counter()).update(
                    names[int(tile)] for tile in tiles
                )
    return found


def test_each_biome_has_its_own_rock_deep_down(content: Content) -> None:
    """Under every kind of land the rock named for it turns up deep down."""
    total: dict[str, Counter[str]] = {}
    for seed in SEEDS:
        for biome, counts in deep_blocks(content, seed).items():
            total.setdefault(biome, Counter()).update(counts)
    expected = {
        "desert": {"sandstone", "sand"},
        "badlands": {"terracotta", "red_sandstone"},
        "tundra": {"ice", "snow"},
        "jungle": {"mud", "mossy_stone"},
        "swamp": {"mud"},
        "forest": {"mossy_stone", "gravel"},
        "plains": {"gravel"},
    }
    for biome, blocks in expected.items():
        assert biome in total, biome
        for block in blocks:
            assert total[biome][block] > MIN_TILES, (biome, block)


def test_the_surface_does_not_change(content: Content) -> None:
    """The ground near the surface is the same as in version 10."""
    before = Terrain(content.blocks, 2, version=DEEP_VERSION - 1)
    after = Terrain(content.blocks, 2, version=DEEP_VERSION)
    differs = False
    for cx in range(-20, 20):
        heights = after.heights(cx)
        old, new = before.chunk(cx, 0), after.chunk(cx, 0)
        assert old is not None
        assert new is not None
        rows = np.arange(CHUNK_SIZE)
        near = rows[:, None] - heights[None, :] < SHALLOW
        assert np.array_equal(old.blocks[near], new.blocks[near])
        differs |= not np.array_equal(old.blocks, new.blocks)
    assert differs


def test_layers_cross_biome_borders_raggedly(content: Content) -> None:
    """Near a border the lookup of a tile's biome is shifted by noise."""
    terrain = Terrain(content.blocks, 3)
    columns = np.arange(-400, 400)
    rows = np.arange(40, 72)
    grid_x = np.broadcast_to(columns[None, :], (len(rows), len(columns)))
    grid_y = np.broadcast_to(rows[:, None], grid_x.shape)
    first = int(columns[0]) - strata.REACH
    shifted = strata.kinds(first, grid_x, grid_y, terrain._deep_salts)  # ruff: ignore[private-member-access]
    moved = shifted - (grid_x - first)
    assert abs(int(moved.min())) <= strata.REACH
    assert int(moved.max()) <= strata.REACH
    assert len(np.unique(moved)) > MIN_SHIFTS
    # Two tiles side by side shift by almost the same amount: no cliffs.
    assert int(np.abs(np.diff(moved, axis=1)).max()) <= MAX_STEP


def test_cave_floors_are_covered_and_nothing_loose_hangs(
    content: Content,
) -> None:
    """Desert caves have sand floors, and no sand hangs over open air."""
    ids = content.blocks
    sand = ids.id_of("sand")
    falls = np.array([block.id for block in ids if block.spec.falls])
    floors = 0
    for seed in SEEDS:
        terrain = Terrain(ids, seed)
        for cx in SPAN:
            for cy in range(2, 7):
                chunk = terrain.chunk(cx, cy)
                if chunk is None:
                    continue
                blocks = chunk.blocks
                loose = np.isin(blocks[:-1], falls) & (blocks[1:] == AIR)
                assert not loose.any(), (seed, cx, cy)
                floors += int(
                    ((blocks[1:] == sand) & (blocks[:-1] == AIR)).sum()
                )
    assert floors


def test_biomes_have_their_own_background_walls(content: Content) -> None:
    """Behind the deep rock of each biome hangs a wall to match."""
    found: Counter[str] = Counter()
    wall_names = {wall.id: wall.name for wall in content.blocks.walls}
    for seed in SEEDS:
        terrain = Terrain(content.blocks, seed)
        for cx in SPAN:
            for cy in range(1, 5):
                chunk = terrain.chunk(cx, cy)
                if chunk is not None:
                    found.update(
                        wall_names[int(wall)]
                        for wall in np.unique(chunk.walls)
                        if wall
                    )
    for name in strata_walls():
        assert found[name] > 0, name
    old = Terrain(content.blocks, 1, version=DEEP_VERSION - 1)
    for cx in range(-30, 30, 3):
        chunk = old.chunk(cx, 2)
        assert chunk is not None
        assert {wall_names[int(w)] for w in np.unique(chunk.walls) if w} <= {
            "dirt_backwall",
            "stone_backwall",
        }


def strata_walls() -> set[str]:
    """Name every wall the deep layers use.

    Returns:
        set[str]: Wall names.

    """
    return {step.block for steps in strata.WALLS.values() for step in steps}


WALL_ROWS = 60
"""Rows under the surface from which a backdrop counts as deep."""
OWN_WALLS = {
    "desert": "sandstone_backwall",
    "badlands": "terracotta_backwall",
    "tundra": "ice_backwall",
    "jungle": "mud_backwall",
    "swamp": "mud_backwall",
    "forest": "dirt_backwall",
    "plains": "dirt_backwall",
}
"""The wall each biome shows deep down from terrain version 14."""
MIN_SHARE = 0.05
"""Share of a biome's deep backdrop its own wall must make up."""


def deep_walls(
    content: Content, seed: int, version: int
) -> dict[str, Counter[str]]:
    """Count the walls far under every biome of a world.

    Returns:
        dict[str, Counter[str]]: Wall names by biome of the column.

    """
    terrain = Terrain(content.blocks, seed, version=version)
    names = {wall.id: wall.name for wall in content.blocks.walls}
    found: dict[str, Counter[str]] = {}
    for cx in SPAN:
        columns = np.arange(cx * CHUNK_SIZE, (cx + 1) * CHUNK_SIZE)
        biomes = terrain.biome_names(columns)
        heights = terrain.heights(cx)
        for cy in range(MAX_CY + 1):
            chunk = terrain.chunk(cx, cy)
            if chunk is None:
                continue
            rows = np.arange(cy * CHUNK_SIZE, (cy + 1) * CHUNK_SIZE)
            deep = rows[:, None] - heights[None, :] >= WALL_ROWS
            for index, biome in enumerate(biomes):
                walls = chunk.walls[deep[:, index], index]
                found.setdefault(biome, Counter()).update(
                    names[int(w)] for w in walls if w
                )
    return found


def test_the_backdrop_of_the_deep_caves_follows_the_biome(
    content: Content,
) -> None:
    """Far down each land shows patches of its own wall in the stone wall."""
    before = deep_walls(content, 3, ANCHOR_VERSION)
    after = deep_walls(content, 3, WALLS_VERSION)
    for biome, wall in OWN_WALLS.items():
        total = sum(after[biome].values())
        assert after[biome][wall] > MIN_SHARE * total, biome
        assert after[biome][wall] > 2 * before[biome][wall], biome
        assert after[biome]["stone_backwall"] > MIN_SHARE * total, biome
