# Copyright (c) 2026 Schunche
"""Eroded mesas, uneven layers underground and no loose cobblestone."""

from __future__ import annotations

from itertools import pairwise
from typing import TYPE_CHECKING

import numpy as np

from sch5n.world.terrain import (
    BARE_GRASS_VERSION,
    ERODE_VERSION,
    POLISH_VERSION,
    WATER_LEVEL,
    Terrain,
)
from sch5n.world.tilemap import CHUNK_SIZE

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEEDS = (3, 7)
"""Worlds whose badlands are measured."""
CHUNKS = range(-60, 60)
"""Chunk columns looked at: some four thousand columns of each world."""
TALL = 6
"""A drop, in tiles, between two columns that makes a sheer cliff."""
LAYER_SEARCH = 24
"""Rows under the surface searched for the first stone."""
LAYER_CHUNKS = 10
"""Badland chunk columns of each world whose layers are looked at."""
POOL_SEEDS = (1, 2, 3, 7, 4242)
POOL_CHUNKS = range(-125, 125)
"""Chunk columns whose lakes are measured: eight thousand columns."""
SHEER = 4
"""Rows of water against a lake's shore that make a sheer side: a pool
with such a side at both ends is a box cut into the ground."""
COBBLE_SEEDS = (1, 6, 4242)
COBBLE_CHUNKS = range(-40, 40)
LOOK_UP = 4
"""Rows above the ground searched for cobblestone."""


def badland_chunks(terrain: Terrain) -> list[int]:
    """Find the chunk columns that lie wholly in the badlands.

    Returns:
        list[int]: Their chunk columns.

    """
    found = []
    for cx in CHUNKS:
        columns = np.arange(cx * CHUNK_SIZE, (cx + 1) * CHUNK_SIZE)
        if all(n == "badlands" for n in terrain.biome_names(columns)):
            found.append(cx)
    return found


def sheer_cliffs(content: Content, version: int) -> int:
    """Count the sheer drops between neighbouring columns of badlands.

    Returns:
        int: How many drops are `TALL` tiles or more.

    """
    count = 0
    for seed in SEEDS:
        terrain = Terrain(
            content.blocks, seed, decorate=False, version=version
        )
        for cx in badland_chunks(terrain):
            drops = np.abs(np.diff(terrain.heights(cx)))
            count += int((drops >= TALL).sum())
    return count


def test_mesa_cliffs_are_worn_down(content: Content) -> None:
    """Scree slopes take the place of most tall, sheer mesa walls."""
    before = sheer_cliffs(content, POLISH_VERSION)
    after = sheer_cliffs(content, ERODE_VERSION)
    assert before > 0
    assert after < before * 0.6


def stone_line(terrain: Terrain, cx: int) -> list[int]:
    """Find the first row of stone under each column of a chunk column.

    Returns:
        list[int]: One row per column, or -1 where none was found.

    """
    stone = terrain.blocks.id_of("stone")
    heights = terrain.heights(cx)
    made = {}
    line = []
    for lx, ground in enumerate(heights):
        found = -1
        for row in range(int(ground), int(ground) + LAYER_SEARCH):
            cy = row // CHUNK_SIZE
            if cy not in made:
                made[cy] = terrain.chunk(cx, cy)
            chunk = made[cy]
            if chunk is not None and (
                chunk.blocks[row % CHUNK_SIZE, lx] == stone
            ):
                found = row
                break
        line.append(found)
    return line


def level_share(content: Content, version: int) -> float:
    """Measure how often the stone starts on the same row as next door.

    Returns:
        float: The share of neighbouring badland columns whose stone
        starts on one row.

    """
    level = pairs = 0
    for seed in SEEDS:
        terrain = Terrain(
            content.blocks, seed, decorate=False, version=version
        )
        for cx in badland_chunks(terrain)[:LAYER_CHUNKS]:
            line = stone_line(terrain, cx)
            for a, b in pairwise(line):
                pairs += 1
                level += a == b >= 0
    return level / max(pairs, 1)


def test_layers_meet_the_stone_along_a_ragged_line(content: Content) -> None:
    """Under flat mesa tops the stone no longer starts on a ruled line."""
    before = level_share(content, POLISH_VERSION)
    after = level_share(content, ERODE_VERSION)
    assert after < before * 0.75


def loose_cobblestone(terrain: Terrain, cx: int) -> list[tuple[int, int]]:
    """Find cobblestone on or just above the ground of a chunk column.

    Returns:
        list[tuple[int, int]]: The column and row of each such tile.

    """
    cobble = terrain.blocks.id_of("cobblestone")
    heights = terrain.heights(cx)
    top, bottom = int(heights.min()) - LOOK_UP, int(heights.max())
    chunks = {
        cy: terrain.chunk(cx, cy)
        for cy in range(top // CHUNK_SIZE, bottom // CHUNK_SIZE + 1)
    }
    found = []
    for lx, ground in enumerate(heights):
        for row in range(int(ground) - LOOK_UP, int(ground) + 1):
            chunk = chunks[row // CHUNK_SIZE]
            if chunk is not None and (
                chunk.blocks[row % CHUNK_SIZE, lx] == cobble
            ):
                found.append((cx * CHUNK_SIZE + lx, row))
    return found


def test_woods_and_plains_carry_no_loose_cobblestone(
    content: Content,
) -> None:
    """No cobblestone stands on the ground of a new world.

    Version 6 still piles its heaps on the grass, which shows the scan
    finds them.
    """
    for version, wanted in (
        (POLISH_VERSION, True),
        (BARE_GRASS_VERSION, False),
    ):
        found = []
        for seed in COBBLE_SEEDS:
            terrain = Terrain(content.blocks, seed, version=version)
            for cx in COBBLE_CHUNKS:
                found += loose_cobblestone(terrain, cx)
        assert bool(found) == wanted, (version, found[:5])


def box_pools(content: Content, version: int) -> list[tuple[int, int]]:
    """Find lakes whose water stands sheer against both of their shores.

    Returns:
        list[tuple[int, int]]: The seed and first column of each.

    """
    found = []
    for seed in POOL_SEEDS:
        terrain = Terrain(
            content.blocks, seed, decorate=False, version=version
        )
        ground = np.concatenate([terrain.heights(cx) for cx in POOL_CHUNKS])
        water = ground - WATER_LEVEL
        wet = np.flatnonzero(water > 0)
        if not len(wet):
            continue
        starts = np.flatnonzero(np.diff(wet) > 1) + 1
        found.extend(
            (seed, int(run[0]))
            for run in np.split(wet, starts)
            if min(water[run[0]], water[run[-1]]) >= SHEER
        )
    return found


def test_lakes_lie_in_basins_not_boxes(content: Content) -> None:
    """Lakes of the badlands shelve down from their shores.

    Version 6 cut some as boxes with sheer sides and a flat bed, which
    shows the measure finds them.
    """
    assert box_pools(content, POLISH_VERSION)
    assert not box_pools(content, ERODE_VERSION)
