# Copyright (c) 2026 Schunche
"""Weed and kelp swaying on the beds of lakes, rivers and seas.

Where weed grows is decided by `game.water_life.weed_height` from the
column and the depth of the water, so it is the same for everyone and
needs nothing saved. It is scenery: it is not a block, cannot be picked and
does not stop anything.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from sch5n.client.render.batch import Transform
from sch5n.game.water_life import DEEPEST, KELP_TALLEST, WEED_BEDS, weed_height

if TYPE_CHECKING:
    import moderngl

    from sch5n.client.render.atlas import Region
    from sch5n.client.render.batch import SpriteBatch
    from sch5n.math.rect import Rect
    from sch5n.world.tilemap import TileMap

SWAY_RATE = 0.025
"""How fast weed sways, in radians a tick."""
SWAY_SIZE = 1.6
"""Pixels each piece of a strand leans further than the one below it."""
SWAY_STEP = 0.7
"""Lag of the sway from one piece of a strand to the next, in radians."""
WEED_TINT = (0.78, 0.88, 1.0, 0.9)
"""Weed is seen through the water, a little blue and faint."""
NUDGE = 9
"""Pixels a strand may stand off the middle of its column, either way."""


@dataclass(frozen=True, slots=True)
class Strand:
    """One strand of weed: where it grows and how tall."""

    column: int
    bed: int
    """Row of the ground it grows from."""
    height: int
    """Tiles it reaches up."""
    kelp: bool


def strands(
    tilemap: TileMap, x0: int, y0: int, x1: int, y1: int
) -> list[Strand]:
    """Find the weed growing from the beds in an area of tiles.

    Returns:
        list[Strand]: Every strand whose bed lies in the area.

    """
    blocks = tilemap.blocks
    water = blocks.id_of("water")
    beds = [blocks.id_of(name) for name in WEED_BEDS]
    tiles = tilemap.region(x0, y0 - DEEPEST, x1, y1)
    wet = tiles == water
    ground = np.isin(tiles, beds)
    found = []
    for row, offset in zip(
        *np.nonzero(ground[DEEPEST:] & wet[DEEPEST - 1 : -1]), strict=True
    ):
        top = row + DEEPEST
        depth = 0
        while depth < DEEPEST and wet[top - depth - 1, offset]:
            depth += 1
        column = x0 + int(offset)
        height, kelp = weed_height(column, depth)
        if height:
            found.append(Strand(column, y0 + int(row), height, kelp))
    return found


def draw_weeds(  # ruff: ignore[too-many-arguments]
    batch: SpriteBatch,
    atlas: moderngl.Texture,
    pieces: dict[bool, tuple[Region, Region]],
    tilemap: TileMap,
    *,
    view: Rect,
    clock: int,
    size: int,
) -> None:
    """Queue the weed of the beds in view, swaying with the water.

    Args:
        batch: Where to queue it.
        atlas: Texture of the pieces.
        pieces: Stalk and tip of weed (`False`) and of kelp (`True`).
        tilemap: The world.
        view: What is seen, in world pixels.
        clock: Game ticks, for the sway.
        size: Pixels of a tile.

    """
    x0 = math.floor(view.x / size)
    x1 = math.ceil(view.right / size) + 1
    y0 = math.floor(view.y / size)
    y1 = math.ceil(view.bottom / size) + KELP_TALLEST + 1
    for strand in strands(tilemap, x0, y0, x1, y1):
        stalk, tip = pieces[strand.kelp]
        width = stalk.width * 2
        nudge = (strand.column * 7919) % (2 * NUDGE + 1) - NUDGE
        middle = strand.column * size + size / 2 + nudge
        phase = clock * SWAY_RATE + strand.column * 1.7
        for piece in range(strand.height):
            lean = (
                math.sin(phase - piece * SWAY_STEP) * SWAY_SIZE * (piece + 1)
            )
            left = round((middle - width / 2 + lean) / 2) * 2
            top = (strand.bed - piece - 1) * size
            region = tip if piece == strand.height - 1 else stalk
            batch.sprite(
                atlas,
                (left, top, width, size),
                region,
                WEED_TINT,
                Transform(flip_x=bool((strand.column + piece) % 2)),
            )
