# Copyright (c) 2026 Schunche
"""Tests for glowing cave crystals."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.world.terrain import BASE, CAVE_FROM, Terrain
from sch5n.world.tilemap import CHUNK_SIZE

if TYPE_CHECKING:
    from sch5n.game.content import Content


def test_caves_hold_crystals_that_light_up(content: Content) -> None:
    """Crystals grow only deep down, touch stone, and give light."""
    crystal = content.blocks.id_of("glow_crystal")
    stone = content.blocks.id_of("stone")
    assert content.blocks.light[crystal] > 0
    terrain = Terrain(content.blocks, 5)
    found = 0
    first = (BASE + CAVE_FROM) // CHUNK_SIZE
    for cx in range(-6, 6):
        for cy in range(first - 1, first + 8):
            chunk = terrain.chunk(cx, cy)
            if chunk is None:
                continue
            spots = np.argwhere(chunk.blocks == crystal)
            found += len(spots)
            for row, column in spots.tolist():
                y = cy * CHUNK_SIZE + row
                assert y >= BASE + CAVE_FROM + 2
                near = []
                if row > 0:
                    near.append(chunk.blocks[row - 1, column])
                if row < CHUNK_SIZE - 1:
                    near.append(chunk.blocks[row + 1, column])
                assert stone in near or len(near) < 2  # ruff: ignore[magic-value-comparison]
    assert found > 5  # ruff: ignore[magic-value-comparison]
