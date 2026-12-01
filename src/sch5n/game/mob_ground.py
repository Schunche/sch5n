# Copyright (c) 2026 Schunche
"""What lies ahead of a walking creature: a step, a wall, a cliff, a hazard.

Creatures look one tile ahead of their leading edge before they walk, so
they hop up single blocks, turn back at walls and edges, and keep out of
lava and deep water, instead of finding out by bumping into them.
"""

from __future__ import annotations

import math
from enum import Enum, auto
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sch5n.game.physics import Body
    from sch5n.world.tilemap import TileMap


PROBE = 6.0
"""Pixels beyond its leading edge at which a walker looks."""
SCAN_ROWS = 12
"""Rows below its feet a walker looks down to find the ground."""
DEEP_WATER = 2
"""Tiles of water in a column that make it too deep to wade into."""
EXIT_REACH = 6
"""Columns along the floor of a pit in which a creature looks for a way out."""
GAP_RISE = 6.5
"""Upward speed of a leap over a gap."""
GAP_SPEED = 3.0
"""Fastest sideways speed of a leap over a gap."""


class Ahead(Enum):
    """What a walker finds in its way."""

    OPEN = auto()
    """Level ground, or a safe way down."""
    STEP = auto()
    """A block it can hop on."""
    WALL = auto()
    """Too high to climb."""
    CLIFF = auto()
    """A drop of more than it will take."""
    HAZARD = auto()
    """Lava, cactus or deep water below."""


def _hop_clear(
    tilemap: TileMap, body: Body, column: int, rows: tuple[int, int], size: int
) -> bool:
    """Tell whether there is room overhead to hop up a step.

    Returns:
        bool: True if the rows above the body, here and over the step, are
        free.

    """
    left = math.floor(body.x / size)
    right = math.floor((body.x + body.w - 1) / size)
    return not (
        tilemap.any_solid(left, rows[0], right + 1, rows[1])
        or tilemap.any_solid(column, rows[0], column + 1, rows[1])
    )


def _ground_below(
    tilemap: TileMap, column: int, feet: int, side_rows: int
) -> Ahead:
    """Judge the way down in a column, from the row of the feet.

    Returns:
        Ahead: `HAZARD` for lava or deep water on the way, `CLIFF` for a
        drop of more than `side_rows`, else `OPEN`.

    """
    blocks = tilemap.blocks
    tiles = tilemap.region(column, feet, column + 1, feet + SCAN_ROWS + 1)[
        :, 0
    ]
    solid = blocks.solid[tiles]
    ground = int(solid.argmax()) if solid.any() else None
    way = tiles if ground is None else tiles[: ground + 1]
    wet = blocks.liquid[way] & (blocks.hurts[way] == 0)
    if (blocks.hurts[way] > 0).any() or int(wet.sum()) >= DEEP_WATER:
        return Ahead.HAZARD
    if ground is None or ground - 1 > side_rows:
        return Ahead.CLIFF
    return Ahead.OPEN


def scout(  # ruff: ignore[too-many-arguments]
    tilemap: TileMap,
    body: Body,
    direction: float,
    size: int,
    *,
    drop: int,
    climb: int = 1,
) -> Ahead:
    """Look ahead of a creature standing on the ground.

    Args:
        tilemap: The world.
        body: The creature; its feet should be on the ground.
        direction: Positive to the right, negative to the left.
        size: Pixels per tile.
        drop: Tiles it will step down.
        climb: Blocks high a wall it can jump, so a drop of that many is
            one it gets back out of.

    Returns:
        Ahead: What it would meet. Only the single block it can hop onto
        counts as a `STEP`; in water nothing but walls count.

    """
    front = body.x + body.w if direction > 0 else body.x
    column = math.floor((front + math.copysign(PROBE, direction)) / size)
    top = math.floor(body.y / size)
    feet = math.floor((body.y + body.h - 1) / size)
    solid = [tilemap.is_solid(column, row) for row in range(top, feet + 1)]
    if any(solid):
        if solid[-1] and not any(solid[:-1]):
            clear = _hop_clear(tilemap, body, column, (top - 1, top), size)
            return Ahead.STEP if clear else Ahead.WALL
        return Ahead.WALL
    if tilemap.any_liquid(
        math.floor(body.x / size),
        feet,
        math.floor((body.x + body.w - 1) / size) + 1,
        feet + 1,
    ):
        return Ahead.OPEN
    verdict = _ground_below(tilemap, column, feet, drop)
    if verdict is Ahead.OPEN and _in_a_hole(
        tilemap, column, feet, drop, climb
    ):
        return Ahead.CLIFF
    return verdict


def _way_out(
    tilemap: TileMap, column: int, row: int, step: int, climb: int
) -> bool:
    """Look along the floor of a pit, one way, for a way out of it.

    Returns:
        bool: True if the floor ends in a further drop, runs on open for
        `EXIT_REACH` columns, or meets a wall of up to `climb` blocks.

    """
    for reach in range(1, EXIT_REACH + 1):
        side = column + step * reach
        if tilemap.is_solid(side, row):
            height = 0
            while height <= climb and tilemap.is_solid(side, row - height):
                height += 1
            return height <= climb
        if not tilemap.is_solid(side, row + 1):
            return True
    return True


def _in_a_hole(
    tilemap: TileMap, column: int, feet: int, drop: int, climb: int
) -> bool:
    """Tell whether a step down would land in a pit it could not climb out of.

    Only a drop of more than `climb` tiles counts: a creature can always
    jump back up that much. Deeper, it must find a way out along the floor.

    Returns:
        bool: True if it could not get out again.

    """
    tiles = tilemap.region(column, feet, column + 1, feet + drop + 2)[:, 0]
    solid = tilemap.blocks.solid[tiles]
    if not solid.any():
        return False
    landing = feet + int(solid.argmax()) - 1
    if landing - feet <= climb:
        return False
    return not any(
        _way_out(tilemap, column, landing, step, climb) for step in (-1, 1)
    )


def landing(  # ruff: ignore[too-many-arguments]
    tilemap: TileMap,
    body: Body,
    center_x: float,
    size: int,
    *,
    drop: int,
    climb: int = 1,
) -> Ahead:
    """Judge where a hop would land a creature, by the column of its middle.

    Args:
        tilemap: The world.
        body: The creature; its feet should be on the ground.
        center_x: Where the middle of the body would come down.
        size: Pixels per tile.
        drop: Tiles it will step down.
        climb: Blocks high a wall it can jump.

    Returns:
        Ahead: `HAZARD` for lava or deep water, `CLIFF` for a drop of more
        than `drop` or a hole it could not get out of, else `OPEN`.

    """
    column = math.floor(center_x / size)
    feet = math.floor((body.y + body.h - 1) / size)
    if tilemap.is_solid(column, feet):
        return Ahead.OPEN
    verdict = _ground_below(tilemap, column, feet, drop)
    if verdict is Ahead.OPEN and _in_a_hole(
        tilemap, column, feet, drop, climb
    ):
        return Ahead.CLIFF
    return verdict


def wall_rise(
    tilemap: TileMap, body: Body, direction: float, size: int, limit: int
) -> int:
    """Measure a wall of a few blocks in a creature's way.

    Args:
        tilemap: The world.
        body: The creature; its feet should be on the ground.
        direction: Positive to the right, negative to the left.
        size: Pixels per tile.
        limit: Most blocks high a wall may be.

    Returns:
        int: Blocks high, counted from the feet, if the wall is no higher
        than `limit` and there is room to jump up it; otherwise 0.

    """
    front = body.x + body.w if direction > 0 else body.x
    column = math.floor((front + math.copysign(PROBE, direction)) / size)
    feet = math.floor((body.y + body.h - 1) / size)
    height = 0
    while height <= limit and tilemap.is_solid(column, feet - height):
        height += 1
    if not 0 < height <= limit or tilemap.is_solid(column, feet - height):
        return 0
    top = math.floor(body.y / size)
    left = math.floor(body.x / size)
    right = math.floor((body.x + body.w - 1) / size)
    if tilemap.any_solid(left, top - height, right + 1, top):
        return 0
    return height


def gap_leap(  # ruff: ignore[too-many-arguments]
    tilemap: TileMap,
    body: Body,
    direction: float,
    size: int,
    *,
    width: int,
    gravity: float,
) -> float:
    """Work out the sideways speed of a leap over a gap in a creature's way.

    The far side must be ground level with, or one block below, the
    creature's feet, with nothing in the way across and room to rise.

    Args:
        tilemap: The world.
        body: The creature; its feet should be at the gap's edge.
        direction: Positive to the right, negative to the left.
        size: Pixels per tile.
        width: Widest gap, in tiles, it will leap.
        gravity: Pull on the creature each tick.

    Returns:
        float: Sideways speed, signed, that lands it on the far side with a
        leap of `GAP_RISE`; 0 if there is nothing to leap to.

    """
    step = 1 if direction > 0 else -1
    front = body.x + body.w if direction > 0 else body.x
    first = math.floor((front + math.copysign(PROBE, direction)) / size)
    top = math.floor(body.y / size)
    feet = math.floor((body.y + body.h - 1) / size)
    for tiles in range(width + 1):
        column = first + step * tiles
        if tilemap.any_solid(column, top - 2, column + 1, feet + 1):
            return 0.0
        if tilemap.any_solid(column, feet + 1, column + 1, feet + 3):
            break
    else:
        return 0.0
    if tiles == 0:
        return 0.0
    # The far lip: the near edge of the landing column.
    edge = column * size if step > 0 else (column + 1) * size
    flight = 2 * GAP_RISE / max(gravity, 0.01)
    speed = (abs(edge - front) + body.w / 2) / flight
    return math.copysign(min(speed, GAP_SPEED), direction)
