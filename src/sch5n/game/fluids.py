# Copyright (c) 2026 Schunche
"""Water and lava that run downhill into holes dug next to them.

Liquid is conserved: a tile of it moves, it never multiplies. Where lava
meets water, the lava cools: lava that sits still turns to obsidian, lava
that is flowing (it ran into the water) to cobblestone. Only tiles near a
change are looked at (`wake`), so a quiet lake costs nothing. The game calls
`wake` for every tile that changes, whoever changed it, and `settle` for
chunks that were just loaded, so no liquid is left hanging in the air.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.content import AIR
from sch5n.world.tilemap import CHUNK_SHIFT, CHUNK_SIZE

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sch5n.math.vector import IntTuple2
    from sch5n.world.tilemap import TileMap

MAX_PER_STEP = 48
"""Most water tiles moved in one step, so a flood cannot stall the game."""
SIDES = (-1, 1)
SLIDE_REACH = 12
"""Tiles liquid looks along a level surface for an edge to run to, so a heap
of water (a waterfall landing in a pool) slides down and spreads instead of
standing as a stepped mound."""


class Fluids:
    """Moves the water and lava that have been disturbed."""

    def __init__(self, tilemap: TileMap, rng: np.random.Generator) -> None:
        """Remember the world; its blocks may have no liquid at all."""
        self.tilemap = tilemap
        self.rng = rng
        ids: dict[str, int | None] = {}
        for name in ("water", "lava", "cobblestone", "obsidian"):
            try:
                ids[name] = tilemap.blocks.id_of(name)
            except KeyError:
                ids[name] = None
        self.water = ids["water"]
        self.lava = ids["lava"]
        self.rock = ids["cobblestone"]
        self.glass = (
            ids["obsidian"] if ids["obsidian"] is not None else self.rock
        )
        """What still lava cools into; plain rock if there is no obsidian."""
        self.liquids = {i for i in (self.water, self.lava) if i is not None}
        self.surfaced = {
            b.id
            for b in tilemap.blocks
            if b.id in self.liquids and len(b.spec.textures) > 1
        }
        """Liquids with a second texture for the tile at the top."""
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

    def changed(self, x: int, y: int) -> None:
        """Take in that a tile became another block: wake liquid, fix tops."""
        self.wake(x, y)
        for row in (y, y + 1):
            block = self.tilemap.get(x, row)
            if block not in self.surfaced:
                continue
            top = int(self.tilemap.get(x, row - 1) == AIR)
            if self.tilemap.get_variant(x, row) != top:
                self.tilemap.set(x, row, block, top)

    def settle(self, cx: int, cy: int) -> None:
        """Wake the liquid of a new chunk that could run somewhere.

        Water over a hole in a saved world, or in freshly made land, has to
        start running by itself, as nothing will ever touch it.
        """
        if not self.liquids:
            return
        size = CHUNK_SIZE
        x0, y0 = cx * size, cy * size
        area = self.tilemap.region(
            x0 - 1, y0 - 1, x0 + size + 1, y0 + size + 1
        )
        liquid = np.isin(area, list(self.liquids))
        inner = liquid[1:-1, 1:-1]
        if not inner.any():
            return
        free = np.isin(area, [AIR, *self.soft])
        below = free[2:, 1:-1] | free[1:-1, :-2] | free[1:-1, 2:]
        for row, column in zip(*np.nonzero(inner & below), strict=True):
            x, y = x0 + int(column), y0 + int(row)
            block = self.tilemap.get(x, y)
            if self._target(x, y, block) is not None:
                self.active.add((x, y))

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
                self._cool(x, y, moving=False)
                continue
            self.tilemap.set(x, y, AIR)
            self.tilemap.set(*target, block, 0)
            self._cool(*target, moving=True)
            for tile in ((x, y), target):
                self.wake(*tile)
            self.wake(x, y - 1)
            self._wake_surface(x, y)

    def _wake_surface(self, x: int, y: int) -> None:
        """Wake the liquid on top of the heaps within sliding reach of a move.

        A heap spreads one tile at a time, and only tiles that were woken
        look for an edge, so the tops of the heap beside the tile that just
        moved are woken too.
        """
        reach = SLIDE_REACH
        top = y - 1
        area = self.tilemap.region(x - reach, top, x + reach + 1, y + 3)
        liquid = np.isin(area, list(self.liquids))
        # A tile is on top if there is no liquid above it.
        on_top = liquid[1:] & ~liquid[:-1]
        for row, column in zip(*np.nonzero(on_top), strict=True):
            self.active.add((x - reach + int(column), top + 1 + int(row)))

    def _cool(self, x: int, y: int, *, moving: bool) -> None:
        """Turn lava that touches water to rock, and the water's lava too.

        Lava that sits still becomes obsidian. Lava that is running (it is
        the tile that just moved) makes cobblestone instead, a thin trickle
        not being worth the glass.
        """
        if (
            self.lava is None
            or self.water is None
            or self.rock is None
            or self.glass is None
        ):
            return
        tiles = self.tilemap
        here = tiles.get(x, y)
        if here not in {self.water, self.lava}:
            return
        other = self.water if here == self.lava else self.lava
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            if tiles.get(x + dx, y + dy) == other:
                running = moving and here == self.lava
                lava_at = (x, y) if here == self.lava else (x + dx, y + dy)
                tiles.set(*lava_at, self.rock if running else self.glass, 0)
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
        return self._slide(x, y, block, order)

    def _slide(
        self, x: int, y: int, block: int, order: Sequence[int]
    ) -> IntTuple2 | None:
        """Find a step along a level surface towards a lower edge.

        A tile at the top of a heap has air beside it but liquid under that
        air, so it would stay; it walks to the nearer edge it can see over
        open tiles, which fall away there, and so the heap flattens. It only
        goes where it will end up lower, so a flat surface is quiet. Water and
        lava that touch stay put, to cool.

        Returns:
            IntTuple2 | None: The next tile on the way to the nearer edge,
            or `None` if there is no edge within `SLIDE_REACH`.

        """
        tiles = self.tilemap
        # Only a heap that rests on liquid slides; a puddle on the ground
        # stays where it was poured.
        if tiles.get(x, y + 1) != block:
            return None
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            near = tiles.get(x + dx, y + dy)
            if near in self.liquids and near != block:
                return None
        best: tuple[int, int] | None = None
        for side in order:
            for reach in range(1, SLIDE_REACH + 1):
                column = x + side * reach
                if not self._open(column, y):
                    break
                if self._open(column, y + 1):
                    if best is None or reach < best[0]:
                        best = (reach, side)
                    break
        if best is None:
            return None
        return (x + best[1], y)

    def _open(self, x: int, y: int) -> bool:
        """Whether liquid can flow into a tile: air or something soft.

        Returns:
            bool: `True` if so.

        """
        tile = self.tilemap.get(x, y)
        return (tile == AIR or tile in self.soft) and self._loaded(x, y)

    def _loaded(self, x: int, y: int) -> bool:
        """Whether the chunk of a tile is made.

        Liquid never runs out of the land into chunks the terrain has yet to
        make.

        Returns:
            bool: `True` if so, always for a map without terrain.

        """
        tiles = self.tilemap
        return (
            tiles.terrain is None
            or (x >> CHUNK_SHIFT, y >> CHUNK_SHIFT) in tiles.generated
        )
