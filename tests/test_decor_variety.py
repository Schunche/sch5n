# Copyright (c) 2026 Schunche
"""Rocks, fallen logs and bushes differ in size, shape, wood and stone."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.content import AIR
from sch5n.world.terrain import VARIETY_VERSION, WHOLE_VERSION, Terrain
from sch5n.world.tilemap import CHUNK_SIZE

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEEDS = (1, 2, 3, 5, 6, 8)
COLUMNS = range(-14, 14)
"""Chunk columns of the strip of every world: some 900 columns."""
SURFACE_ROWS = range(-1, 3)
"""Chunk rows that hold the surface."""
ROCKS = ("stone", "mossy_stone", "cobblestone", "sandstone", "terracotta")
"""Stones heaps are made of (and nothing else lies on the surface)."""
WOODS = ("oak_log", "birch_log", "pine_log", "jungle_log")
LEAST_SHAPES = 8
"""Fewest different heap shapes six worlds hold."""
WIDE = 4
"""Columns of a heap that counts as wide."""
MORE_HEAPS = 2
"""How many times more heaps there are than before."""
LEAST_WOODS = 3
"""Fewest kinds of wood the fallen logs of six worlds are of."""
MORE_GROUPED = 4
"""How many times more of the bushes have a neighbour than before."""


def surface(
    content: Content, seed: int, version: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Lay out the tiles over the ground of a strip of a world.

    Returns:
        tuple[np.ndarray, np.ndarray, np.ndarray]: The block ids of the
        strip (top row first), the ground row of each column in it, and the
        columns.

    """
    terrain = Terrain(content.blocks, seed, version=version)
    width = len(COLUMNS) * CHUNK_SIZE
    rows = len(SURFACE_ROWS) * CHUNK_SIZE
    grid = np.zeros((rows, width), dtype=np.uint16)
    top = SURFACE_ROWS[0] * CHUNK_SIZE
    for ci, cx in enumerate(COLUMNS):
        for ri, cy in enumerate(SURFACE_ROWS):
            chunk = terrain.chunk(cx, cy)
            if chunk is not None:
                at = (
                    slice(ri * CHUNK_SIZE, (ri + 1) * CHUNK_SIZE),
                    slice(ci * CHUNK_SIZE, (ci + 1) * CHUNK_SIZE),
                )
                grid[at] = chunk.blocks
    ground = np.concatenate([terrain.heights(cx) for cx in COLUMNS]) - top
    return grid, ground, np.arange(width)


def heaps(content: Content, grid: np.ndarray, ground: np.ndarray) -> Counter:
    """Count the shapes of the rock heaps that lie on the ground.

    Returns:
        Counter: Heights of the columns of each heap, by tuple.

    """
    ids = np.array([content.blocks.id_of(name) for name in ROCKS])
    shapes: Counter = Counter()
    run: list[int] = []
    for x in range(grid.shape[1] + 1):
        lift = 0
        if x < grid.shape[1]:
            while (
                ground[x] - 1 - lift >= 0
                and grid[ground[x] - 1 - lift, x] in ids
            ):
                lift += 1
        if lift:
            run.append(lift)
        elif run:
            shapes[tuple(run)] += 1
            run = []
    return shapes


def test_rock_heaps_come_in_many_shapes(content: Content) -> None:
    """Heaps differ in width and in where their top is."""
    seen: Counter = Counter()
    for seed in SEEDS:
        grid, ground, _ = surface(content, seed, VARIETY_VERSION)
        seen += heaps(content, grid, ground)
    assert len(seen) >= LEAST_SHAPES
    assert any(len(shape) >= WIDE for shape in seen)
    before: Counter = Counter()
    for seed in SEEDS:
        grid, ground, _ = surface(content, seed, VARIETY_VERSION - 1)
        before += heaps(content, grid, ground)
    assert sum(seen.values()) > MORE_HEAPS * sum(before.values())


def test_every_rock_rests_on_the_ground(content: Content) -> None:
    """Nothing of a heap, a log or a bush hangs in the air or in water."""
    names = ("mossy_stone", "cobblestone", "dead_bush", "fern", *WOODS)
    ids = [content.blocks.id_of(name) for name in names]
    solid = content.blocks.solid
    for seed in SEEDS:
        grid, ground, _ = surface(content, seed, VARIETY_VERSION)
        for x in range(grid.shape[1]):
            for y in range(max(0, ground[x] - 3), ground[x]):
                if grid[y, x] in ids:
                    below = grid[y + 1, x]
                    # Another block of the same stack, or the ground.
                    assert below != AIR
                    assert below in ids or solid[below], (seed, x, y)


def test_fallen_logs_are_of_the_wood_of_their_biome(content: Content) -> None:
    """Pine lies in the tundra and jungle wood in the jungle, not oak."""
    found: Counter = Counter()
    ids = {content.blocks.id_of(name): name for name in WOODS}
    for seed in SEEDS:
        grid, ground, _ = surface(content, seed, VARIETY_VERSION)
        for x in range(grid.shape[1] - 1):
            y = ground[x] - 1
            if (
                y > 0
                and ground[x + 1] == ground[x]
                and grid[y, x] in ids
                and grid[y, x + 1] in ids
                and grid[y - 1, x] == AIR
            ):
                found[ids[int(grid[y, x])]] += 1
    assert {"jungle_log", "pine_log"} <= set(found)
    assert len(found) >= LEAST_WOODS


def test_bushes_stand_in_little_groups(content: Content) -> None:
    """A dead bush has a neighbour far more often than by chance."""
    bush = content.blocks.id_of("dead_bush")

    def pairs(version: int) -> tuple[int, int]:
        bushes = together = 0
        for seed in SEEDS:
            grid, ground, _ = surface(content, seed, version)
            row = np.array([
                grid[ground[x] - 1, x] == bush for x in range(grid.shape[1])
            ])
            bushes += int(row.sum())
            together += int((row[1:] & row[:-1]).sum())
        return bushes, together

    bushes, together = pairs(VARIETY_VERSION)
    old_bushes, old_together = pairs(VARIETY_VERSION - 1)
    assert bushes > 0
    assert together / bushes > MORE_GROUPED * old_together / max(1, old_bushes)


def lone_heaps(content: Content, seed: int, version: int) -> int:
    """Count the heaps of rock that are one column wide.

    Wells are left out: their rim is sandstone, which no heap but the
    desert's is made of.

    Returns:
        int: Single columns of stone with stone on neither side.

    """
    names = [name for name in (*ROCKS, "red_sandstone") if name != "sandstone"]
    ids = np.array([content.blocks.id_of(name) for name in names])
    grid, ground, _ = surface(content, seed, version)
    # A peak at the top of the strip has no row above it to look at.
    stacked = [
        ground[x] > 1 and grid[ground[x] - 1, x] in ids
        for x in range(grid.shape[1])
    ]
    return sum(
        stacked[x] and not stacked[x - 1] and not stacked[x + 1]
        for x in range(1, grid.shape[1] - 1)
    )


def test_a_heap_never_loses_a_column_to_a_crown_or_a_border(
    content: Content,
) -> None:
    """No rock stands alone: a heap whole, or none at all (version 21)."""
    seeds = (2, 8, 12, 16, 21)
    before = sum(lone_heaps(content, s, WHOLE_VERSION - 1) for s in seeds)
    after = sum(lone_heaps(content, s, WHOLE_VERSION) for s in seeds)
    assert before > 0
    assert after == 0
