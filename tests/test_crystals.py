# Copyright (c) 2026 Schunche
"""Crystals stand on floors or hang from ceilings, never in the air."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.mining import (
    CLING_HANGING,
    CLING_STANDING,
    can_place,
    cling_variant,
)
from sch5n.world.terrain import Terrain
from sch5n.world.tilemap import TileMap
from tests.test_full_hand import beside, game_holding, use_until_gone

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEED = 7
CHUNKS = 12


def test_a_crystal_needs_a_floor_or_a_ceiling(content: Content) -> None:
    """It stands on stone, hangs under it, and cannot float."""
    tilemap = TileMap(content.blocks)
    stone = content.blocks.id_of("stone")
    crystal = content.blocks.by_name("glow_crystal")
    tilemap.set(0, 1, stone)
    assert cling_variant(tilemap, 0, 0) == CLING_STANDING
    assert cling_variant(tilemap, 0, 2) == CLING_HANGING
    assert cling_variant(tilemap, 5, 5) is None
    tilemap.set(1, 0, stone)  # A wall beside is not enough.
    assert not can_place(tilemap, 2, 0, crystal)


def test_a_crystal_drops_when_its_floor_goes(content: Content) -> None:
    """Digging out the block under a standing crystal knocks it off."""
    game = game_holding(content, "wooden_shovel")
    x, y = beside(game)
    crystal = content.blocks.id_of("glow_crystal")
    game.tilemap.set(x, y, crystal, CLING_STANDING)
    floor = game.tilemap.get(x, y + 1)
    assert use_until_gone(game, (x, y + 1), floor)
    assert game.tilemap.get(x, y) != crystal


def test_generated_crystals_hang_where_there_is_no_floor(
    content: Content,
) -> None:
    """In new worlds a crystal without a floor is drawn hanging."""
    terrain = Terrain(content.blocks, SEED)
    crystal = content.blocks.id_of("glow_crystal")
    solid = content.blocks.solid
    seen = 0
    for cx in range(-CHUNKS, CHUNKS):
        for cy in range(1, 6):
            chunk = terrain.chunk(cx, cy)
            if chunk is None:
                continue
            ys, xs = np.nonzero(chunk.blocks[:-1] == crystal)
            for y, x in zip(ys, xs, strict=True):
                standing = solid[chunk.blocks[y + 1, x]]
                expected = CLING_STANDING if standing else CLING_HANGING
                assert chunk.variants[y, x] == expected
                seen += 1
    assert seen > 0
