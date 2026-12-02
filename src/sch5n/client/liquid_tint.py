# Copyright (c) 2026 Schunche
"""Tinting what is sunk in water or lava, sprite by sprite.

A swimmer used to be covered by the liquid's tiles drawn again, but a tile
is a whole square: the water around a fish came out denser than the rest of
the pond, a box that followed it about. Now the sprites of the creatures,
items and arrows that sit in a liquid are queued a second time with the
liquid's colour multiplied in, faded by how much of them is under the
surface. They cover only their own pixels, so the water beside them is
untouched.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import numpy as np

from sch5n.client.render.batch import INSTANCE_FLOATS, Kind

if TYPE_CHECKING:
    from sch5n.game.content import Content
    from sch5n.world.tilemap import TileMap

LIQUID_TINTS = {
    "water": (0.66, 0.82, 1.0),
    "lava": (1.0, 0.7, 0.45),
}
"""Colour multiplied into what is fully sunk in a liquid."""
LIQUID_TINT_DEFAULT = (0.8, 0.8, 0.8)
"""The same for any other liquid."""
_KIND = 12
"""Column of an instance row that says if it is a sprite or a shape."""
_ALPHA = 11
_NONE = np.zeros((0, INSTANCE_FLOATS), dtype=np.float32)


def liquid_tints(content: Content) -> np.ndarray:
    """Work out the colour each liquid gives to what is sunk in it.

    Returns:
        np.ndarray: `(blocks, 3)` factors; white for blocks that are no
        liquid.

    """
    tints = np.ones((len(content.blocks), 3), dtype=np.float32)
    for block_def in content.blocks:
        if block_def.spec.liquid:
            tints[block_def.id] = LIQUID_TINTS.get(
                block_def.name, LIQUID_TINT_DEFAULT
            )
    return tints


def sunk_share(
    tilemap: TileMap,
    box: tuple[float, float, float, float],
    tile_size: int,
) -> tuple[float, int]:
    """Tell how much of a box is under the surface of a liquid.

    Looked up in the column of the box's middle.

    Args:
        tilemap: The world.
        box: Left, top, width and height in world pixels.
        tile_size: Pixels of a tile.

    Returns:
        tuple[float, int]: The share of the height inside liquid, 0 to 1,
        and the block id of the first liquid tile found (0 for none).

    """
    left, top, width, height = box
    if height <= 0:
        return 0.0, 0
    bottom = top + height
    first = math.floor(top / tile_size)
    last = math.ceil(bottom / tile_size)
    column = math.floor((left + width / 2) / tile_size)
    liquid = tilemap.blocks.liquid
    covered, found = 0.0, 0
    for row in range(first, last):
        block = tilemap.get(column, row)
        if liquid[block]:
            covered += min(bottom, (row + 1) * tile_size) - max(
                top, row * tile_size
            )
            found = found or block
    return min(covered / height, 1.0), found


def sunk_rows(
    rows: np.ndarray,
    origin: tuple[float, float],
    tilemap: TileMap,
    tile_size: int,
    tints: np.ndarray,
) -> np.ndarray:
    """Make the copies of sprite rows that tint what is in a liquid.

    Args:
        rows: Instance rows as queued, positions relative to `origin`.
        origin: World pixel the rows' positions are relative to.
        tilemap: The world.
        tile_size: Pixels of a tile.
        tints: `liquid_tints` of the content.

    Returns:
        np.ndarray: Rows to queue after the originals, drawn over them with
        the liquid's colour multiplied in and an opacity of the share that
        is sunk; none if nothing is.

    """
    sprites = rows[rows[:, _KIND] == Kind.SPRITE]
    if not len(sprites):
        return _NONE
    left = sprites[:, 0].astype(np.float64) + origin[0]
    top = sprites[:, 1].astype(np.float64) + origin[1]
    width, height = sprites[:, 2], sprites[:, 3]
    out = []
    for i in range(len(sprites)):
        x0 = math.floor(left[i] / tile_size)
        x1 = math.floor((left[i] + width[i] - 1e-6) / tile_size) + 1
        y0 = math.floor(top[i] / tile_size)
        y1 = math.floor((top[i] + height[i] - 1e-6) / tile_size) + 1
        # Most things are nowhere near a liquid: one cheap look says so.
        if not tilemap.any_liquid(x0, y0, x1, y1):
            continue
        share, block = sunk_share(
            tilemap,
            (float(left[i]), float(top[i]), float(width[i]), float(height[i])),
            tile_size,
        )
        if share <= 0.0:
            continue
        row = sprites[i].copy()
        row[8:11] *= tints[block]
        row[_ALPHA] *= share
        out.append(row)
    return np.array(out, dtype=np.float32) if out else _NONE
