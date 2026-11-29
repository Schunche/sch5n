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


def test_caves_grow_edible_mushrooms_on_their_floors(content: Content) -> None:
    """Mushrooms sit on stone, deep down, glow dimly and can be eaten."""
    mushroom = content.blocks.id_of("mushroom")
    stone = content.blocks.id_of("stone")
    assert content.blocks.light[mushroom] > 0
    assert content.items["mushroom"].spec.food > 0
    terrain = Terrain(content.blocks, 5)
    found = 0
    first = (BASE + CAVE_FROM) // CHUNK_SIZE
    for cx in range(-6, 6):
        for cy in range(first - 1, first + 8):
            chunk = terrain.chunk(cx, cy)
            if chunk is None:
                continue
            for row, column in np.argwhere(chunk.blocks == mushroom).tolist():
                assert cy * CHUNK_SIZE + row >= BASE + CAVE_FROM + 2
                if row < CHUNK_SIZE - 1:
                    assert chunk.blocks[row + 1, column] == stone
                found += 1
    assert found > 0


def test_a_lantern_outshines_a_torch_and_is_crafted(content: Content) -> None:
    """Iron and a crystal make a lantern that lights further than a torch."""
    lantern = content.blocks.id_of("lantern")
    torch = content.blocks.id_of("torch")
    assert content.blocks.light[lantern] > content.blocks.light[torch]
    assert any(
        set(r.ingredients) == {"iron_ingot", "glow_crystal"}
        and r.result.item == "lantern"
        for r in content.recipes
    )
