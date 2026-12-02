# Copyright (c) 2026 Schunche
"""The lid of the chest the own player has open, lifted off its body.

A chest has one picture. The client knows which container the player has
open (the server tells it for the screen), so that one chest is drawn with
its lid raised a few art pixels and a dark hollow between lid and body, cut
from the chest's own picture: the rows of the lid move up, the rows of the
body stay. Other players' open chests are not told to us, so they stay shut.
The lid rises and falls over a few ticks.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from sch5n.client.render.batch import (
    INSTANCE_FLOATS,
    Kind,
    sprite_instances,
)
from sch5n.client.render.connect import ART

if TYPE_CHECKING:
    from sch5n.game.content import Content
    from sch5n.math.vector import IntTuple2
    from sch5n.world.tilemap import TileMap

LIDS = {
    "chest": (4, 9, 1),
    "large_chest": (1, 7, 0),
    "treasure_chest": (3, 8, 1),
}
"""Of the chests that open: the art row of the top of the lid, the first art
row of the body, and the art columns empty at each side of the chest."""
LIFT = 3
"""Art pixels the lid is raised when fully open."""
STEP_TICKS = 2
"""Ticks the lid takes for each art pixel."""
HOLLOW = (0.1, 0.06, 0.05, 1.0)
RIM = (0.2, 0.13, 0.09, 1.0)
"""Colour of the inside of the chest, and of its back edge below the lid."""
RIM_INSET = 1
"""Art columns the lighter back edge is shorter than the hollow."""


def lid_table(content: Content) -> np.ndarray:
    """Look up the chests that have a lid to raise.

    Returns:
        np.ndarray: `(blocks, 3)` ints, the `LIDS` numbers of each block id
        and zeros for the others.

    """
    table = np.zeros((len(content.blocks), 3), dtype=np.int64)
    for block_def in content.blocks:
        if block_def.name in LIDS:
            table[block_def.id] = LIDS[block_def.name]
    return table


@dataclass(slots=True)
class ChestLid:
    """Follows the open chest and how far its lid is raised."""

    lids: np.ndarray
    """Per block id: the `LIDS` numbers, zeros for blocks without a lid."""
    tile_size: int
    tile: IntTuple2 | None = None
    """The chest being opened or closed, `None` when none is."""
    steps: int = 0
    """Ticks the lid has been rising, up to `LIFT * STEP_TICKS`."""

    @property
    def lift(self) -> int:
        """Art pixels the lid is raised now."""
        return -(-self.steps // STEP_TICKS)

    def tick(self, tilemap: TileMap, opened: IntTuple2 | None) -> None:
        """Raise the lid of the `opened` chest, and lower any other one."""
        if opened is not None and self.lids[tilemap.get(*opened), 1] == 0:
            opened = None
        if (
            self.tile is not None
            and self.lids[tilemap.get(*self.tile), 1] == 0
        ):
            # The chest was broken: there is no lid left to lower.
            self.tile, self.steps = None, 0
        if opened is not None and opened != self.tile:
            # Another chest: the old lid snaps shut.
            self.tile, self.steps = opened, 0
        if opened is not None:
            self.steps = min(self.steps + 1, LIFT * STEP_TICKS)
        elif self.steps:
            self.steps -= 1
        if not self.steps:
            self.tile = None

    def hide(self, rows: np.ndarray) -> np.ndarray:
        """Make the row of the chest that is open see-through.

        Returns:
            np.ndarray: `rows`, changed in place.

        """
        if self.tile is None or not len(rows):
            return rows
        size = self.tile_size
        there = (rows[:, 0] == self.tile[0] * size) & (
            rows[:, 1] == self.tile[1] * size
        )
        rows[there, 11] = 0.0
        return rows

    def rows_for(
        self,
        tilemap: TileMap,
        block_uvs: np.ndarray,
        tint: tuple[float, float, float, float],
        origin: tuple[float, float] = (0.0, 0.0),
    ) -> np.ndarray:
        """Instance rows of the open chest: hollow, body and raised lid.

        `origin` is taken off the positions, in 64 bit.

        Returns:
            np.ndarray: `(n, INSTANCE_FLOATS)` rows, empty when none is open.

        """
        if self.tile is None or not self.lift:
            return np.zeros((0, INSTANCE_FLOATS), dtype=np.float32)
        x, y = self.tile
        block = tilemap.get(x, y)
        variant = min(tilemap.get_variant(x, y), block_uvs.shape[1] - 1)
        top, seam, margin = (int(v) for v in self.lids[block])
        art = self.tile_size / ART
        corner = (
            x * self.tile_size - origin[0],
            y * self.tile_size - origin[1],
        )
        lift = min(self.lift, LIFT)
        pictures = sprite_instances(
            np.array([
                (
                    corner[0],
                    corner[1] + seam * art,
                    self.tile_size,
                    (ART - seam) * art,
                ),
                (
                    corner[0],
                    corner[1] + (top - lift) * art,
                    self.tile_size,
                    (seam - top) * art,
                ),
            ]),
            np.array([
                band(block_uvs[block, variant], seam, ART),
                band(block_uvs[block, variant], top, seam),
            ]),
            tint,
        )
        hollow = _hollow(corner, art, (seam, lift, margin), tint)
        # The hollow first, then the body, and the lid last.
        return np.concatenate([hollow, pictures])


def band(uv: np.ndarray, first: int, last: int) -> tuple[float, ...]:
    """Texture coordinates of the art rows `first` up to `last` of a picture.

    Returns:
        tuple[float, ...]: `u0, v0, u1, v1`.

    """
    u0, v0, u1, v1 = (float(v) for v in uv)
    return (u0, v0 + (v1 - v0) * first / ART, u1, v0 + (v1 - v0) * last / ART)


def _hollow(
    corner: tuple[float, float],
    art: float,
    shape: tuple[int, int, int],
    tint: tuple[float, float, float, float],
) -> np.ndarray:
    """Make the dark inside of the chest between the body and the lid.

    Returns:
        np.ndarray: Two rows: the hollow and its lighter back edge.

    """
    seam, lift, margin = shape
    rows = np.zeros((2, INSTANCE_FLOATS), dtype=np.float32)
    rows[:, 0] = corner[0] + margin * art
    rows[1, 0] += RIM_INSET * art
    rows[0, 1] = corner[1] + (seam - lift) * art
    rows[0, 3] = lift * art
    rows[1, 1] = corner[1] + (seam - 1) * art
    rows[1, 3] = art
    rows[:, 2] = (ART - 2 * margin) * art
    rows[1, 2] -= 2 * RIM_INSET * art
    rows[0, 8:12] = HOLLOW
    rows[1, 8:12] = RIM
    rows[:, 8:11] *= tint[:3]
    rows[:, 11] *= tint[3]
    rows[:, 12] = Kind.SHAPE
    return rows
