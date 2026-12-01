# Copyright (c) 2026 Schunche
"""The rock an ore sits in, read from the tiles around it."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from sch5n.game.content import BlockRegistry
    from sch5n.world.tilemap import TileMap

REACH = 2
"""Tiles around an ore its host is looked for in."""
STEP = np.arange(-REACH, REACH + 1)
WEIGHTS = np.where(
    (np.abs(STEP)[:, None] <= 1) & (np.abs(STEP)[None, :] <= 1), 3, 1
)
"""Rock next to the ore counts three times as much as rock a tile further."""
WEIGHTS[REACH, REACH] = 0


def ore_host(
    blocks: BlockRegistry, tilemap: TileMap, tile: tuple[int, int], ore: int
) -> int:
    """Find the rock an ore tile sits in.

    It is the one of the ore's host rocks with most tiles around the ore,
    nearer ones counting more, the first on a tie.

    Args:
        blocks: Every block.
        tilemap: The world.
        tile: Column and row of the ore, which may be gone by now.
        ore: Block id of the ore.

    Returns:
        int: Block id of the host rock; the first of the ore's rocks when
        none is around, `0` for a block that is no ore.

    """
    block = blocks.get(ore)
    names = block.spec.hosts if block is not None else ()
    if not names:
        return 0
    x, y = tile
    around = tilemap.region(x - REACH, y - REACH, x + REACH + 1, y + REACH + 1)
    options = [blocks.id_of(name) for name in names]
    best, best_count = options[0], 0
    for option in options:
        count = int(((around == option) * WEIGHTS).sum())
        if count > best_count:
            best, best_count = option, count
    return best
