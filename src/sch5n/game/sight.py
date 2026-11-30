# Copyright (c) 2026 Schunche
"""Line of sight: what a player can touch without reaching through blocks.

Every interaction (mining, building, opening, hitting, picking) needs a
clear line from the player's eye to the target. The line is walked tile by
tile from the eye to the nearest point of the target tile, so the target
itself may be solid but nothing before it may be. Solid blocks block the
line, glass included; liquids, plants, torches and open doors do not. Where
the line crosses a corner it may pass if at least one of the two tiles that
meet there is open, so a block diagonal to you in the open can be worked on
but nobody reaches through a gap between two blocks that only touch at a
corner. The server, the predicting client and the smart cursor all use
these functions, so they always agree.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sch5n.game.physics import Body
    from sch5n.math.rect import Rect
    from sch5n.world.tilemap import TileMap

EYE_LEVEL = 0.25
"""How far down the body, from the top, the eye is."""
TIE = 1e-9
"""Crossing times closer than this count as passing through a corner."""


def eye_of(body: Body) -> tuple[float, float]:
    """Find where a body looks from.

    Returns:
        tuple[float, float]: World pixels, in the middle of the body's width.

    """
    return (body.x + body.w / 2, body.y + body.h * EYE_LEVEL)


def _crossing(start: float, goal: int, cell: int) -> tuple[int, float, float]:
    """Set up the walk along one axis, from `start` to the tile `goal`.

    The line ends at the point of the goal tile nearest to the start.

    Returns:
        tuple[int, float, float]: The direction of travel (-1, 0 or 1), the
        walk time of the first cell edge and the walk time between edges.

    """
    delta = min(max(start, goal), goal + 1) - start
    if delta > 0:
        return 1, (cell + 1 - start) / delta, 1 / delta
    if delta < 0:
        return -1, (start - cell) / -delta, 1 / -delta
    return 0, math.inf, math.inf


def line_of_sight(
    tilemap: TileMap,
    eye: tuple[float, float],
    tile: tuple[int, int],
    tile_size: int,
) -> bool:
    """Tell whether nothing solid lies between an eye and a tile.

    Args:
        tilemap: The world.
        eye: World pixels the line starts from.
        tile: The target tile; it may be solid.
        tile_size: Pixels per tile.

    Returns:
        bool: `True` if the line from the eye to the nearest point of the
        tile crosses only open tiles.

    """
    sx, sy = eye[0] / tile_size, eye[1] / tile_size
    x, y = math.floor(sx), math.floor(sy)
    if (x, y) == tile:
        return True
    step_x, next_x, every_x = _crossing(sx, tile[0], x)
    step_y, next_y, every_y = _crossing(sy, tile[1], y)
    for _ in range(abs(tile[0] - x) + abs(tile[1] - y) + 2):
        when = min(next_x, next_y)
        if when > 1 + TIE:
            return True  # the line ended on the tile's edge
        if abs(next_x - next_y) <= TIE:
            flanks = ((x + step_x, y), (x, y + step_y))
            if all(f != tile and tilemap.is_solid(*f) for f in flanks):
                return False
            x, y = x + step_x, y + step_y
            next_x += every_x
            next_y += every_y
        elif next_x < next_y:
            x += step_x
            next_x += every_x
        else:
            y += step_y
            next_y += every_y
        if (x, y) == tile or when >= 1 - TIE:
            return True  # at the end the line only touches what it enters
        if tilemap.is_solid(x, y):
            return False
    return False


def rect_in_sight(
    tilemap: TileMap,
    eye: tuple[float, float],
    rect: Rect,
    tile_size: int,
) -> bool:
    """Tell whether any tile a rectangle overlaps can be seen from an eye.

    Used for creatures: one behind blocks cannot be hit, one that peeks
    out from behind a corner can.

    Returns:
        bool: `True` if the line of sight reaches one of its tiles.

    """
    left, top = math.floor(rect.x / tile_size), math.floor(rect.y / tile_size)
    right = math.ceil((rect.x + rect.w) / tile_size)
    bottom = math.ceil((rect.y + rect.h) / tile_size)
    return any(
        line_of_sight(tilemap, eye, (x, y), tile_size)
        for y in range(top, bottom)
        for x in range(left, right)
    )
