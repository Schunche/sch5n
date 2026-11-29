# Copyright (c) 2026 Schunche
"""Water that runs downhill into holes dug next to it.

Water is conserved: a tile of water moves, it never multiplies. Only tiles
near a change are looked at (`wake`), so a quiet lake costs nothing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.content import AIR

if TYPE_CHECKING:
    import numpy as np

    from sch5n.math.vector import IntTuple2
    from sch5n.world.tilemap import TileMap

MAX_PER_STEP = 48
"""Most water tiles moved in one step, so a flood cannot stall the game."""
SIDES = (-1, 1)


class Fluids:
    """Moves the water that has been disturbed."""

    def __init__(self, tilemap: TileMap, rng: np.random.Generator) -> None:
        """Remember the world; its blocks may have no water at all."""
        self.tilemap = tilemap
        self.rng = rng
        try:
            self.water: int | None = tilemap.blocks.id_of("water")
        except KeyError:
            self.water = None
        self.active: set[IntTuple2] = set()
        """Water tiles that may be able to move."""

    def wake(self, x: int, y: int) -> None:
        """Look at the water around a tile that changed."""
        if self.water is None:
            return
        for dx, dy in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)):
            if self.tilemap.get(x + dx, y + dy) == self.water:
                self.active.add((x + dx, y + dy))

    def step(self) -> None:
        """Move each disturbed water tile once, if it can go anywhere."""
        if self.water is None or not self.active:
            return
        batch = sorted(self.active, key=lambda tile: -tile[1])[:MAX_PER_STEP]
        self.active.difference_update(batch)
        for x, y in batch:
            if self.tilemap.get(x, y) != self.water:
                continue
            target = self._target(x, y)
            if target is None:
                continue
            self.tilemap.set(x, y, AIR)
            self.tilemap.set(*target, self.water, 0)
            for tile in ((x, y), target):
                self.wake(*tile)
            self.wake(x, y - 1)

    def _target(self, x: int, y: int) -> IntTuple2 | None:
        """Find where the water of a tile runs to.

        Returns:
            IntTuple2 | None: Straight down, else sideways into a hole or
            under pressure; `None` if it stays.

        """
        tiles = self.tilemap
        if tiles.get(x, y + 1) == AIR:
            return (x, y + 1)
        pressed = tiles.get(x, y - 1) == self.water
        order = list(SIDES)
        if self.rng.integers(2):
            order.reverse()
        for side in order:
            if tiles.get(x + side, y) != AIR:
                continue
            if pressed or tiles.get(x + side, y + 1) == AIR:
                return (x + side, y)
        return None
