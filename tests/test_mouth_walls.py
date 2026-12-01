# Copyright (c) 2026 Schunche
"""No background wall stands in the open air of a cave mouth or a ravine."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.world.terrain import MOUTHS_VERSION, Terrain
from sch5n.world.tilemap import CHUNK_SIZE

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEEDS = (1, 3, 4, 8)
COLUMNS = range(-10, 10)
ROWS = range(-4, 8)
"""Chunks of the strip of every world that is looked at."""
STRAY_LIMIT = 3
"""Most wall tiles under open sky that a world may keep: a structure's
non solid block can still be what a column's first solid tile is below."""


def stray_walls(content: Content, seed: int, version: int) -> int:
    """Count wall tiles that have no solid tile over them in their column.

    Returns:
        int: Wall tiles open to the sky.

    """
    terrain = Terrain(content.blocks, seed, version=version)
    solid_of = content.blocks.solid
    rows, columns = len(ROWS) * CHUNK_SIZE, len(COLUMNS) * CHUNK_SIZE
    solid = np.zeros((rows, columns), dtype=bool)
    walled = np.zeros((rows, columns), dtype=bool)
    for ci, cx in enumerate(COLUMNS):
        for ri, cy in enumerate(ROWS):
            chunk = terrain.chunk(cx, cy)
            if chunk is None:
                continue
            at = (
                slice(ri * CHUNK_SIZE, (ri + 1) * CHUNK_SIZE),
                slice(ci * CHUNK_SIZE, (ci + 1) * CHUNK_SIZE),
            )
            solid[at] = solid_of[chunk.blocks]
            walled[at] = chunk.walls > 0
    roofed = np.cumsum(solid, axis=0) > 0
    return int((walled & ~roofed).sum())


def test_a_wall_needs_ground_over_it(content: Content) -> None:
    """Walls stay behind the ground, not in a notch against the sky."""
    before = [stray_walls(content, s, MOUTHS_VERSION - 1) for s in SEEDS]
    after = [stray_walls(content, s, MOUTHS_VERSION) for s in SEEDS]
    assert min(before) > STRAY_LIMIT
    assert max(after) <= STRAY_LIMIT


def test_a_mouth_still_shows_its_wall_under_a_roof(content: Content) -> None:
    """The change takes walls from the open air only, not from caves."""
    terrain = Terrain(content.blocks, 3, version=MOUTHS_VERSION)
    walls = sum(
        int((chunk.walls > 0).sum())
        for cx in COLUMNS
        for cy in ROWS
        if (chunk := terrain.chunk(cx, cy)) is not None
    )
    assert walls > len(COLUMNS) * len(ROWS) * CHUNK_SIZE**2 // 4
