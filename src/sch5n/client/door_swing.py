# Copyright (c) 2026 Schunche
"""A short swing when a door, trapdoor or gate is opened or closed.

The game swaps a door's block for its other state in a single step and the
protocol says nothing more, so the swing is made up here: the client notices
a tile turn into the other state of its pair and, for a few ticks, draws the
closed picture squeezed in whole art pixels towards the hinge, next to the
open one. Opening starts with the closed door wide and ends with it gone;
closing grows it back. Nothing but the pictures of the two blocks is used.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from sch5n.client.render.batch import INSTANCE_FLOATS, sprite_instances
from sch5n.client.render.connect import ART
from sch5n.world.tilemap import CHUNK_SHIFT

if TYPE_CHECKING:
    from sch5n.game.content import Content
    from sch5n.math.vector import IntTuple2
    from sch5n.world.tilemap import TileMap

FRAMES = 3
"""Pictures shown between closed and open."""
FRAME_TICKS = 2
"""Ticks each of them stays."""
DIM = 0.18
"""How much darker the swinging door is at the middle of its swing."""


def door_pairs(content: Content) -> tuple[np.ndarray, np.ndarray]:
    """Work out which blocks are the two states of a door.

    Returns:
        tuple[np.ndarray, np.ndarray]: For every block id, the id of its
        other state (0 for blocks that are no door), and whether it is the
        open one (the state that can be walked through).

    """
    partner = np.zeros(len(content.blocks), dtype=np.int64)
    opened = np.zeros(len(content.blocks), dtype=bool)
    for block_def in content.blocks:
        other = block_def.spec.door
        if other is None:
            continue
        partner[block_def.id] = content.blocks.id_of(other)
        opened[block_def.id] = not block_def.spec.solid
    return partner, opened


@dataclass(slots=True)
class Swing:
    """One door in the middle of a swing."""

    tile: IntTuple2
    closed: int
    """Block id of the closed state."""
    opening: bool
    variant: int
    age: int = 0

    @property
    def frame(self) -> int:
        """Which of the in between pictures shows now, from 1 to `FRAMES`."""
        return self.age // FRAME_TICKS + 1

    @property
    def done(self) -> bool:
        """Whether the swing has run its course."""
        return self.frame > FRAMES

    @property
    def shut(self) -> float:
        """How far shut the door is now, from 1 (closed) down to 0 (open)."""
        left = 1 - self.frame / (FRAMES + 1)
        return left if self.opening else 1 - left


@dataclass(slots=True)
class DoorSwings:
    """Notices doors changing state and draws them in between.

    The tile map tells it which tiles changed and which chunks came in, so a
    tick costs what changed, not how much of the world has been seen.
    """

    partner: np.ndarray
    opened: np.ndarray
    tile_size: int
    swings: dict[IntTuple2, Swing] = field(default_factory=dict)
    _doors: dict[IntTuple2, dict[IntTuple2, tuple[int, int]]] = field(
        default_factory=dict
    )
    """Per chunk, the doors in it as `tile: (block, variant)` when they were
    last looked at."""
    _tilemap: TileMap | None = None
    """The map whose changes are watched."""
    _tiles: set[IntTuple2] = field(default_factory=set)
    """Tiles that changed since the last tick."""
    _chunks: set[IntTuple2] = field(default_factory=set)
    """Chunks that came in since the last tick."""
    _again: set[IntTuple2] = field(default_factory=set)
    """Tiles that changed more than once since the last tick: a door broken
    and another put there is a new door, not one that swung."""

    def _find(
        self, key: IntTuple2, tilemap: TileMap
    ) -> dict[IntTuple2, tuple[int, int]]:
        """Find the doors of a chunk.

        Returns:
            dict: `tile: (block, variant)`.

        """
        chunk = tilemap.chunks.get(key)
        if chunk is None:
            return {}
        rows, cols = np.nonzero(self.partner[chunk.blocks])
        x0, y0 = key[0] << CHUNK_SHIFT, key[1] << CHUNK_SHIFT
        return {
            (x0 + int(c), y0 + int(r)): (
                int(chunk.blocks[r, c]),
                int(chunk.variants[r, c]),
            )
            for r, c in zip(rows, cols, strict=True)
        }

    def _watch(self, tilemap: TileMap) -> None:
        """Start listening to a map, and take stock of the doors it has."""
        self._tilemap = tilemap
        self._tiles.clear()
        self._chunks.clear()
        self._again.clear()
        self._doors = {key: self._find(key, tilemap) for key in tilemap.chunks}
        changed, arrived = tilemap.on_change, tilemap.on_chunk

        def tile_changed(x: int, y: int) -> None:
            if (x, y) in self._tiles:
                self._again.add((x, y))
            self._tiles.add((x, y))
            if changed is not None:
                changed(x, y)

        def chunk_arrived(cx: int, cy: int) -> None:
            self._chunks.add((cx, cy))
            if arrived is not None:
                arrived(cx, cy)

        tilemap.on_change = tile_changed
        tilemap.on_chunk = chunk_arrived

    def _swing(
        self,
        tile: IntTuple2,
        before: tuple[int, int] | None,
        now: tuple[int, int],
    ) -> None:
        """Start a swing when a door became the other state of its pair."""
        if before is None or before[0] == now[0]:
            return
        if self.partner[now[0]] != before[0]:
            return
        opening = bool(self.opened[now[0]])
        closed = before[0] if opening else now[0]
        self.swings[tile] = Swing(tile, closed, opening, now[1])

    def tick(self, tilemap: TileMap) -> None:
        """Start a swing for every door that changed state, and move on."""
        for tile in [t for t, s in self.swings.items() if s.done]:
            del self.swings[tile]
        for swing in self.swings.values():
            swing.age += 1
        if tilemap is not self._tilemap:
            self._watch(tilemap)
            return
        self._rescan(tilemap)
        self._recheck(tilemap)

    def _rescan(self, tilemap: TileMap) -> None:
        """Read the chunks that came in again."""
        for key in self._chunks:
            known = self._doors.get(key)
            doors = self._doors[key] = self._find(key, tilemap)
            if known is not None:
                for tile, now in doors.items():
                    self._swing(tile, known.get(tile), now)
        self._chunks.clear()

    def _recheck(self, tilemap: TileMap) -> None:
        """Look at the tiles that changed."""
        for tile in self._tiles:
            key = (tile[0] >> CHUNK_SHIFT, tile[1] >> CHUNK_SHIFT)
            doors = self._doors.get(key)
            block = tilemap.get(*tile)
            if not self.partner[block]:
                if doors is not None:
                    doors.pop(tile, None)
                continue
            if doors is None:
                doors = self._doors[key] = {}
            now = (block, tilemap.get_variant(*tile))
            before = doors.get(tile)
            doors[tile] = now
            if tile not in self._again:
                self._swing(tile, before, now)
        self._tiles.clear()
        self._again.clear()

    def hide(self, rows: np.ndarray) -> np.ndarray:
        """Make the rows of the doors that are closing see-through.

        The closed door is drawn by `rows_for` while it swings shut.

        Returns:
            np.ndarray: `rows`, changed in place.

        """
        size = self.tile_size
        for tile, swing in self.swings.items():
            if swing.opening or not len(rows):
                continue
            there = (rows[:, 0] == tile[0] * size) & (
                rows[:, 1] == tile[1] * size
            )
            rows[there, 11] = 0.0
        return rows

    def rows_for(
        self,
        block_uvs: np.ndarray,
        tint: tuple[float, float, float, float],
        origin: tuple[float, float] = (0.0, 0.0),
    ) -> np.ndarray:
        """Instance rows of every door in between, to draw over the tiles.

        The open picture is drawn too for a closing door (its own tile is
        hidden then); the closed one is squeezed towards the left edge.

        Returns:
            np.ndarray: `(n, INSTANCE_FLOATS)` rows.

        """
        if not self.swings:
            return np.zeros((0, INSTANCE_FLOATS), dtype=np.float32)
        size, last = self.tile_size, block_uvs.shape[1] - 1
        art = size / ART
        rects: list[tuple[float, float, float, float]] = []
        uvs: list[np.ndarray] = []
        shades: list[float] = []
        for tile, swing in self.swings.items():
            if swing.done:
                continue
            variant = min(swing.variant, last)
            x, y = tile[0] * size - origin[0], tile[1] * size - origin[1]
            if not swing.opening:
                rects.append((x, y, size, size))
                uvs.append(block_uvs[self.partner[swing.closed], variant])
                shades.append(1.0)
            width = max(round(swing.shut * ART), 1) * art
            rects.append((x, y, width, size))
            uvs.append(block_uvs[swing.closed, variant])
            shades.append(1.0 - DIM * math.sin(math.pi * (1 - swing.shut)))
        if not rects:
            return np.zeros((0, INSTANCE_FLOATS), dtype=np.float32)
        out = sprite_instances(np.array(rects), np.array(uvs))
        out[:, 8:12] = tint
        out[:, 8:11] *= np.array(shades)[:, None]
        return out
