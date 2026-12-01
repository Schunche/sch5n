# Copyright (c) 2026 Schunche
"""Caves of terrain version 8: caverns, mouths, lakes, decoration, ore."""

from __future__ import annotations

import itertools
from collections import deque
from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.world.terrain import (
    CAVES_VERSION,
    ERODE_VERSION,
    MAX_CY,
    Terrain,
)
from sch5n.world.tilemap import CHUNK_SIZE

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEED = 4242
CHUNKS = range(-14, 14)
"""Chunk columns scanned: some nine hundred columns."""
ROOM = (16, 8)
"""Columns and rows of open space a cavern holds at least."""
CAVERN_ROW = 50
"""Row below which the caverns are looked for."""
CAVE_WATER_ROW = 40
"""Row below which water is in caves, not in surface lakes."""
MOUTH_DEPTH = 30
"""Rows under its surface that a cave mouth leads down to, at least."""
HOME = 60
"""Columns either side of the home column without a cave mouth."""
EDGE = 64
"""Columns at either side of the scan whose mouths are not followed down:
their way may leave the scan."""
WALL_RICHER = 1.5
"""How many times denser ore is on cave walls than inside the rock."""
ORE_KEPT = (0.75, 1.3)
"""Share of version 7's ore that version 8 keeps, least and most."""


def scan(content: Content, version: int) -> tuple[Terrain, np.ndarray]:
    """Make the chunks of a stretch of a world and put them together.

    Returns:
        tuple[Terrain, np.ndarray]: The terrain and its block ids, from row
        0 down and from the first column scanned.

    """
    terrain = Terrain(content.blocks, SEED, version=version)
    rows = (MAX_CY + 1) * CHUNK_SIZE
    grid = np.zeros((rows, len(CHUNKS) * CHUNK_SIZE), dtype=np.int64)
    for index, cx in enumerate(CHUNKS):
        for cy in range(MAX_CY + 1):
            chunk = terrain.chunk(cx, cy)
            if chunk is not None:
                grid[
                    cy * CHUNK_SIZE : (cy + 1) * CHUNK_SIZE,
                    index * CHUNK_SIZE : (index + 1) * CHUNK_SIZE,
                ] = chunk.blocks
    return terrain, grid


@pytest.fixture(scope="module")
def caves(content: Content) -> tuple[Terrain, np.ndarray]:
    """Scan a stretch of a version 8 world.

    Returns:
        tuple[Terrain, np.ndarray]: As `scan`.

    """
    return scan(content, CAVES_VERSION)


def solid(content: Content, grid: np.ndarray) -> np.ndarray:
    """Tell which tiles are solid.

    Returns:
        np.ndarray: Shaped like the grid.

    """
    return np.asarray(content.blocks.solid, dtype=bool)[grid]


def test_big_caverns_open_deep_down(
    caves: tuple[Terrain, np.ndarray],
) -> None:
    """Deep under the ground lie rooms far bigger than a tunnel."""
    _, grid = caves
    wide, tall = ROOM
    open_ = (grid[CAVERN_ROW:] == 0).astype(np.int64)
    sums = np.pad(open_.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    rooms = (
        sums[tall:, wide:]
        - sums[:-tall, wide:]
        - sums[tall:, :-wide]
        + sums[:-tall, :-wide]
    )
    assert int((rooms == wide * tall).sum()) > 0


def test_mouths_lead_from_the_surface_into_the_caves(
    content: Content, caves: tuple[Terrain, np.ndarray]
) -> None:
    """Cave mouths open the ground away from home and lead far down."""
    terrain, grid = caves
    left = CHUNKS[0] * CHUNK_SIZE
    columns = range(left + EDGE, left + grid.shape[1] - EDGE)
    mouths = [
        x
        for x in columns
        if terrain.opening_at(x) and not terrain.ravine_at(x)
    ]
    assert mouths
    assert not [x for x in mouths if abs(x) < HOME]
    walls = solid(content, grid)
    starts = {mouths[0]}
    starts |= {b for a, b in itertools.pairwise(mouths) if b > a + 1}
    for x in starts:
        top = terrain.surface(x)
        seen = {(top, x - left)}
        todo = deque(seen)
        deepest = top
        while todo and deepest < top + MOUTH_DEPTH:
            y, lx = todo.popleft()
            deepest = max(deepest, y)
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                near = (y + dy, lx + dx)
                if (
                    0 <= near[0] < grid.shape[0]
                    and 0 <= near[1] < grid.shape[1]
                    and near[0] >= top - 2
                    and near not in seen
                    and not walls[near]
                ):
                    seen.add(near)
                    todo.append(near)
        assert deepest >= top + MOUTH_DEPTH, x


def leaks(content: Content, grid: np.ndarray) -> int:
    """Count cave liquid tiles with open air beside or below them.

    Returns:
        int: How many there are.

    """
    liquid = np.isin(
        grid, [content.blocks.id_of("water"), content.blocks.id_of("lava")]
    )
    liquid[:CAVE_WATER_ROW] = False
    air = grid == 0
    below = np.zeros_like(air)
    below[:-1] = air[1:]
    side = np.zeros_like(air)
    side[:, 1:] |= air[:, :-1]
    side[:, :-1] |= air[:, 1:]
    inside = liquid[:, 1:-1] & (below | side)[:, 1:-1]
    return int(inside.sum())


def test_cave_lakes_lie_in_basins(
    content: Content, caves: tuple[Terrain, np.ndarray]
) -> None:
    """Lakes fill hollows: no water or lava stands beside or over air.

    Version 7 flooded every cave under a wavy level, so its water often
    stood against open air, which shows the measure finds it.
    """
    _, grid = caves
    water = content.blocks.id_of("water")
    assert int((grid[CAVE_WATER_ROW:] == water).sum()) > 0
    assert leaks(content, grid) == 0
    _, old = scan(content, ERODE_VERSION)
    assert leaks(content, old) > 0


def test_cave_decorations_hold_on_to_rock(
    content: Content, caves: tuple[Terrain, np.ndarray]
) -> None:
    """Points, vines and mushrooms grow on rock; moss lines open walls."""
    _, grid = caves
    walls = solid(content, grid)
    ids = content.blocks.id_of
    above = np.zeros_like(walls)
    above[1:] = walls[:-1]
    below = np.zeros_like(walls)
    below[:-1] = walls[1:]
    for name in ("dripstone", "glow_vine"):
        placed = grid == ids(name)
        assert placed.any(), name
        assert not (placed & ~(above | below)).any(), name
    shrooms = grid == ids("mushroom")
    assert shrooms.any()
    assert not (shrooms & ~below).any()
    moss = grid == ids("mossy_stone")
    assert moss.any()
    open_ = ~walls
    near = np.zeros_like(open_)
    near[1:] |= open_[:-1]
    near[:-1] |= open_[1:]
    near[:, 1:] |= open_[:, :-1]
    near[:, :-1] |= open_[:, 1:]
    assert not (moss & ~near)[1:-1, 1:-1].any()


def ore_counts(content: Content, grid: np.ndarray) -> tuple[int, float]:
    """Count the ore, and compare how dense it is on and off cave walls.

    Returns:
        tuple[int, float]: Ore tiles, and the share of wall tiles that are
        ore over the share of buried tiles that are.

    """
    ores = np.isin(
        grid,
        [
            block.id
            for block in content.blocks
            if block.name
            in {"copper", "tin", "iron", "lead", "silver", "tungsten", "gold"}
            | {"platinum"}
        ],
    )
    rock = ores | np.isin(
        grid,
        [content.blocks.id_of("stone"), content.blocks.id_of("mossy_stone")],
    )
    air = grid == 0
    near = np.zeros_like(air)
    near[1:] |= air[:-1]
    near[:-1] |= air[1:]
    near[:, 1:] |= air[:, :-1]
    near[:, :-1] |= air[:, 1:]
    deep = np.zeros_like(air)
    deep[CAVERN_ROW:] = True
    wall = rock & near & deep
    buried = rock & ~near & deep
    ratio = (ores[wall].mean()) / max(float(ores[buried].mean()), 1e-9)
    return int(ores.sum()), float(ratio)


def test_ore_lines_the_cave_walls(
    content: Content, caves: tuple[Terrain, np.ndarray]
) -> None:
    """Ore is denser on cave walls, and there is about as much as before."""
    _, grid = caves
    count, ratio = ore_counts(content, grid)
    assert ratio > WALL_RICHER
    before, _ = ore_counts(content, scan(content, ERODE_VERSION)[1])
    low, high = ORE_KEPT
    assert low * before <= count <= high * before
