# Copyright (c) 2026 Schunche
"""Cattails in swamp caves stand by their lake, not rows away from it."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.world.cavelife import WATER_REACH, WATER_ROWS
from sch5n.world.terrain import DAMP_VERSION, Terrain
from sch5n.world.tilemap import CHUNK_SIZE, TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEEDS = (3, 6)
"""Worlds with a swamp cave whose cattails stood far from their lake."""
COLUMNS = range(-14, 28)
"""Chunk columns of the strip looked at, which holds those caves."""
ROWS = range(3, 7)
"""Chunk rows of the strip: where the caves under the swamps are."""


def far_cattails(content: Content, seed: int, version: int) -> tuple[int, int]:
    """Count the cattails of a strip of a world, and those far from water.

    Returns:
        tuple[int, int]: All of them, and those with no water within
        `WATER_REACH` columns and `WATER_ROWS` rows.

    """
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, seed, version=version)
    for cx in COLUMNS:
        for cy in (ROWS.start - 1, *ROWS, ROWS.stop):
            tilemap.ensure(cx, cy)
    cattail = content.blocks.id_of("cattail")
    water = content.blocks.id_of("water")
    total = far = 0
    for cx in COLUMNS:
        for cy in ROWS:
            chunk = tilemap.chunks.get((cx, cy))
            if chunk is None:
                continue
            for ly, lx in zip(
                *np.nonzero(chunk.blocks == cattail), strict=True
            ):
                x, y = cx * CHUNK_SIZE + int(lx), cy * CHUNK_SIZE + int(ly)
                near = tilemap.region(
                    x - WATER_REACH,
                    y - WATER_ROWS,
                    x + WATER_REACH + 1,
                    y + WATER_ROWS + 1,
                )
                total += 1
                far += not (near == water).any()
    return total, far


def test_cave_cattails_stand_within_reach_of_water(content: Content) -> None:
    """Version 26 has none far from water, where version 25 had some."""
    old = [far_cattails(content, seed, DAMP_VERSION - 1) for seed in SEEDS]
    new = [far_cattails(content, seed, DAMP_VERSION) for seed in SEEDS]
    assert sum(far for _, far in old) > 0
    assert all(far == 0 for _, far in new)
    # Some stand by their lake still.
    assert sum(total for total, _ in new) > 0
