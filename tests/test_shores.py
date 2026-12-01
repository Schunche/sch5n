# Copyright (c) 2026 Schunche
"""Cattails stand beside water, not on any swamp mud near its level."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.world.terrain import (
    CATTAIL_REACH,
    SHORES_VERSION,
    Terrain,
)
from sch5n.world.tilemap import CHUNK_SIZE, TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEEDS = (4001, 4002, 4005)
"""Worlds with swamps that have cattails."""
SPAN = 400
"""Columns each side of the home column that are looked at."""
ROWS = range(-2, 2)
"""Chunk rows that hold the surface of the swamps."""


def cattails(
    content: Content, seed: int, version: int
) -> tuple[list[tuple[int, int]], np.ndarray, int]:
    """Find the cattails of a world and the columns that have water.

    Returns:
        tuple: The `(column, row)` of every cattail, a boolean per column
        from `-SPAN` that is true where water lies, and the first row.

    """
    tiles = TileMap(content.blocks)
    tiles.terrain = Terrain(content.blocks, seed, version=version)
    top = ROWS[0] * CHUNK_SIZE
    tiles.ensure_area(-SPAN, top, SPAN, (ROWS[-1] + 1) * CHUNK_SIZE)
    area = tiles.region(-SPAN, top, SPAN, (ROWS[-1] + 1) * CHUNK_SIZE)
    water = (area == content.blocks.id_of("water")).any(axis=0)
    rows, columns = np.nonzero(area == content.blocks.id_of("cattail"))
    found = [
        (int(c) - SPAN, int(r) + top)
        for r, c in zip(rows, columns, strict=True)
    ]
    return found, water, top


def test_every_cattail_has_water_within_reach(content: Content) -> None:
    """From version 17 a cattail is never further than a few columns."""
    seen = 0
    for seed in SEEDS:
        found, water, _ = cattails(content, seed, SHORES_VERSION)
        for column, row in found:
            seen += 1
            low = max(column + SPAN - CATTAIL_REACH, 0)
            assert water[low : column + SPAN + CATTAIL_REACH + 1].any(), (
                seed,
                column,
                row,
            )
    assert seen > 0


def test_older_terrain_scatters_cattails_away_from_water(
    content: Content,
) -> None:
    """The reason for the change: version 16 puts most of them far off."""
    far = 0
    for seed in SEEDS:
        found, water, _ = cattails(content, seed, SHORES_VERSION - 1)
        for column, _ in found:
            low = max(column + SPAN - CATTAIL_REACH, 0)
            far += not water[low : column + SPAN + CATTAIL_REACH + 1].any()
    assert far > 0
