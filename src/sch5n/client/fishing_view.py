# Copyright (c) 2026 Schunche
"""The line and bobber of a player waiting for a bite.

The server only counts the wait; it does not send where the line hangs. A
client can tell for its own player, though: the rod is in hand, the place
button held and the tile aimed at is water within reach, the very test the
server makes before it counts. So the bobber is drawn from that, floating
on the water above the aimed tile. Other players' lines are not drawn:
nothing they send says where they aimed.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sch5n.client.render.batch import SpriteBatch
    from sch5n.game.player import Player
    from sch5n.world.tilemap import TileMap

LINE_COLOR = (0.9, 0.92, 0.95, 0.85)
LINE_STEP = 2.0
"""Pixels between two bits of line."""
LINE_SIZE = 2.0
SAG = 0.2
"""How far the line hangs below the straight way, per pixel of its length."""
MAX_SAG = 18.0
TIP_DROP = 0.55
"""How far down from the top of the body, in body heights, the line leaves
the rod: where the picture of the rod held out ends in its hanging hook."""
TIP_REACH = 27.0
"""Pixels in front of the middle of the body the line leaves the rod."""
FLOAT_RED = (0.86, 0.2, 0.18, 1.0)
FLOAT_WHITE = (0.96, 0.96, 0.94, 1.0)
RIPPLE = (0.85, 0.93, 1.0, 0.55)
BOB_PERIOD = 40
"""Ticks a bobber takes to rise and sink once."""
BOB_HEIGHT = 1.0
"""Pixels the bobber rises and sinks."""
BOBBER_WIDTH = 6.0
BOBBER_RED = 4.0
BOBBER_WHITE = 3.0
"""Heights of the two halves of a bobber."""
BOBBER_SUNK = 1.0
"""Pixels of the white half that float under the surface."""
RIPPLE_HEIGHT = 1.0
RIPPLE_WIDTHS = (10.0, 14.0)
"""Widths of the ripple ring, alternating, so it breathes."""


def surface_above(
    tilemap: TileMap, tile: tuple[int, int], water: int, tile_size: int
) -> float:
    """Find the world y of the water's surface over a water tile.

    Returns:
        float: The top of the highest water tile straight above `tile`.

    """
    x, y = tile
    while tilemap.get(x, y - 1) == water:
        y -= 1
    return float(y * tile_size)


def line_points(
    start: tuple[float, float], end: tuple[float, float]
) -> list[tuple[float, float]]:
    """Find the points of a line that hangs a little between two points.

    Returns:
        list[tuple[float, float]]: Points from `start` to `end`.

    """
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    sag = min(MAX_SAG, SAG * length)
    count = max(1, math.ceil(length / LINE_STEP))
    return [
        (
            start[0] + dx * i / count,
            start[1]
            + dy * i / count
            + sag * 4 * (i / count) * (1 - i / count),
        )
        for i in range(count + 1)
    ]


def draw_fishing(  # ruff: ignore[too-many-arguments]
    batch: SpriteBatch,
    tilemap: TileMap,
    player: Player,
    tile: tuple[int, int],
    *,
    water: int,
    ticks: int,
) -> None:
    """Queue the line from the rod to a bobber floating over `tile`."""
    size = player.config.tile_size
    surface = surface_above(tilemap, tile, water, size)
    bob = math.sin(2 * math.pi * ticks / BOB_PERIOD) * BOB_HEIGHT
    x = (tile[0] + 0.5) * size
    top = surface - BOBBER_RED - BOBBER_WHITE + BOBBER_SUNK + bob
    body = player.body
    side = -1.0 if player.facing_left else 1.0
    tip = (body.center[0] + side * TIP_REACH, body.y + body.h * TIP_DROP)
    for px, py in line_points(tip, (x, top)):
        # The line hangs over the water, it does not sink into it.
        high = min(py, surface - LINE_SIZE)
        batch.shape(
            (px - LINE_SIZE / 2, high - LINE_SIZE / 2, LINE_SIZE, LINE_SIZE),
            LINE_COLOR,
            pixel=0,
        )
    ripple = RIPPLE_WIDTHS[(ticks // (BOB_PERIOD // 4)) % len(RIPPLE_WIDTHS)]
    batch.shape(
        (x - ripple / 2, surface, ripple, RIPPLE_HEIGHT),
        RIPPLE,
        pixel=0,
    )
    batch.shape(
        (x - BOBBER_WIDTH / 2, top, BOBBER_WIDTH, BOBBER_RED),
        FLOAT_RED,
        radius=1.5,
        pixel=0,
    )
    batch.shape(
        (x - BOBBER_WIDTH / 2, top + BOBBER_RED, BOBBER_WIDTH, BOBBER_WHITE),
        FLOAT_WHITE,
        radius=1.5,
        pixel=0,
    )
