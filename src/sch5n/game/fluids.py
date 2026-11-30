# Copyright (c) 2026 Schunche
"""Water and lava that run downhill into holes dug next to them.

Liquid is conserved: a tile of it moves, it never multiplies. Where lava
meets water, the lava cools into cobblestone. Only tiles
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
    """Moves the water and lava that have been disturbed."""

    def __init__(self, tilemap: TileMap, rng: np.random.Generator) -> None:
        """Remember the world; its blocks may have no liquid at all."""
        self.tilemap = tilemap
        self.rng = rng
        ids: dict[str, int | None] = {}
        for name in ("water", "lava", "cobblestone"):
            try:
                ids[name] = tilemap.blocks.id_of(name)
            except KeyError:
                ids[name] = None
        self.water = ids["water"]
        self.lava = ids["lava"]
        self.rock = ids["cobblestone"]
        self.liquids = {i for i in (self.water, self.lava) if i is not None}
        self.soft = {b.id for b in tilemap.blocks if b.spec.washes_away}
        """Blocks, like torches and flowers, that liquid washes away."""
        self.active: set[IntTuple2] = set()
        """Liquid tiles that may be able to move."""

    def wake(self, x: int, y: int) -> None:
        """Look at the liquid around a tile that changed."""
        if not self.liquids:
            return
        for dx, dy in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)):
            if self.tilemap.get(x + dx, y + dy) in self.liquids:
                self.active.add((x + dx, y + dy))

    def step(self) -> None:
        """Move each disturbed liquid tile once, if it can go anywhere."""
        if not self.liquids or not self.active:
            return
        batch = sorted(self.active, key=lambda tile: -tile[1])[:MAX_PER_STEP]
        self.active.difference_update(batch)
        for x, y in batch:
            block = self.tilemap.get(x, y)
            if block not in self.liquids:
                continue
            target = self._target(x, y, block)
            if target is None:
                self._cool(x, y)
                continue
            self.tilemap.set(x, y, AIR)
            self.tilemap.set(*target, block, 0)
            self._cool(*target)
            for tile in ((x, y), target):
                self.wake(*tile)
            self.wake(x, y - 1)

    def _cool(self, x: int, y: int) -> None:
        """Turn lava that touches water, and the water's lava, to rock."""
        if self.lava is None or self.water is None or self.rock is None:
            return
        tiles = self.tilemap
        here = tiles.get(x, y)
        if here not in {self.water, self.lava}:
            return
        other = self.water if here == self.lava else self.lava
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            if tiles.get(x + dx, y + dy) == other:
                lava_at = (x, y) if here == self.lava else (x + dx, y + dy)
                tiles.set(*lava_at, self.rock, 0)
                self.wake(*lava_at)
                return

    def _target(self, x: int, y: int, block: int) -> IntTuple2 | None:
        """Find where the liquid of a tile runs to.

        Returns:
            IntTuple2 | None: Straight down, else sideways into a hole or
            under pressure; `None` if it stays.

        """
        tiles = self.tilemap
        if self._open(x, y + 1):
            return (x, y + 1)
        pressed = tiles.get(x, y - 1) == block
        order = list(SIDES)
        if self.rng.integers(2):
            order.reverse()
        for side in order:
            if not self._open(x + side, y):
                continue
            if pressed or self._open(x + side, y + 1):
                return (x + side, y)
        return None

    def _open(self, x: int, y: int) -> bool:
        """Whether liquid can flow into a tile: air or something soft.

        Returns:
            bool: `True` if so.

        """
        tile = self.tilemap.get(x, y)
        return tile == AIR or tile in self.soft
