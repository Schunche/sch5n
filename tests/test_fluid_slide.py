# Copyright (c) 2026 Schunche
"""Heaps of water slide down and spread; puddles on the ground stay."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.content import AIR
from sch5n.game.fluids import Fluids
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

WIDTH = 40
FLOOR = 24
"""Row of the stone under the pool."""
SURFACE = 19
"""Top row of the pool's water."""
STEPS = 3000


def pool(content: Content) -> tuple[TileMap, Fluids, int]:
    """Make a stone basin holding water up to `SURFACE`.

    Returns:
        tuple[TileMap, Fluids, int]: The map, its fluids and the water id.

    """
    tiles = TileMap(content.blocks)
    fluids = Fluids(tiles, np.random.default_rng(1))
    tiles.on_change = fluids.changed
    stone = content.blocks.id_of("stone")
    water = content.blocks.id_of("water")
    for x in range(-1, WIDTH + 1):
        tiles.set(x, FLOOR, stone)
    for y in range(FLOOR):
        tiles.set(-1, y, stone)
        tiles.set(WIDTH, y, stone)
    for x in range(WIDTH):
        for y in range(SURFACE, FLOOR):
            tiles.set(x, y, water)
    fluids.active.clear()
    return tiles, fluids, water


def run(fluids: Fluids) -> int:
    """Step until nothing moves.

    Returns:
        int: The steps it took.

    """
    for step in range(STEPS):
        if not fluids.active:
            return step
        fluids.step()
    return STEPS


def test_a_heap_on_a_pool_spreads_into_one_layer(content: Content) -> None:
    """Water poured in a column (a waterfall) does not stay a stepped mound."""
    tiles, fluids, water = pool(content)
    for y in range(2, SURFACE):
        tiles.set(20, y, water)
    steps = run(fluids)
    assert steps < STEPS
    assert fluids.active == set()
    for x in range(WIDTH):
        # Nothing stands two tiles above the pool.
        assert tiles.get(x, SURFACE - 2) == AIR
    layer = sum(tiles.get(x, SURFACE - 1) == water for x in range(WIDTH))
    assert layer == SURFACE - 2


def test_a_puddle_on_the_ground_stays(content: Content) -> None:
    """A tile of water poured on a floor is not walked off the floor."""
    tiles, fluids, water = pool(content)
    for x in range(WIDTH):
        for y in range(SURFACE, FLOOR):
            tiles.set(x, y, AIR)
    fluids.active.clear()
    tiles.set(5, FLOOR - 1, water)
    run(fluids)
    assert tiles.get(5, FLOOR - 1) == water


def test_water_is_never_lost_while_it_settles(content: Content) -> None:
    """A heap that slides keeps every tile of water."""
    tiles, fluids, water = pool(content)
    for y in range(2, SURFACE):
        tiles.set(8, y, water)
    before = int((tiles.region(-1, 0, WIDTH + 1, FLOOR + 1) == water).sum())
    run(fluids)
    after = int((tiles.region(-1, 0, WIDTH + 1, FLOOR + 1) == water).sum())
    assert after == before
