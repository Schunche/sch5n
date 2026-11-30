# Copyright (c) 2026 Schunche
"""The smart cursor: aim at the closest block in the direction of the mouse."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sch5n.game.player import Player
    from sch5n.world.tilemap import TileMap

STEPS_PER_TILE = 4
"""Samples along the aiming ray for every tile."""


def smart_target(
    tilemap: TileMap,
    player: Player,
    mouse: tuple[float, float],
    tile_size: int,
) -> tuple[int, int] | None:
    """Find the first solid block on the way from the player to the mouse.

    The ray starts at the player's eye, runs through `mouse` and ends at the
    player's reach; the first solid tile it enters is the target, so nothing
    can be aimed at behind another block. A block the player could not touch
    from here anyway (`Player.can_reach`, the rule the server applies)
    is not picked either.

    Args:
        tilemap: The world.
        player: Who aims.
        mouse: World position under the mouse.
        tile_size: Pixels per tile.

    Returns:
        tuple[int, int] | None: The tile, `None` if the ray hits nothing
        that can be touched.

    """
    origin = player.eye
    dx, dy = mouse[0] - origin[0], mouse[1] - origin[1]
    length = math.hypot(dx, dy)
    if length == 0:
        return None
    dx, dy = dx / length, dy / length
    steps = math.ceil(player.tuning.reach * STEPS_PER_TILE)
    for step in range(steps + 1):
        distance = step / STEPS_PER_TILE * tile_size
        x = math.floor((origin[0] + dx * distance) / tile_size)
        y = math.floor((origin[1] + dy * distance) / tile_size)
        if tilemap.is_solid(x, y):
            return (x, y) if player.can_reach((x, y), tilemap) else None
    return None
