# Copyright (c) 2026 Schunche
"""Chunked tile storage backed by numpy arrays."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.content import AIR

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterator

    from sch5n.game.content import BlockRegistry
    from sch5n.math.vector import IntTuple2
    from sch5n.vendor.json import Json
    from sch5n.world.terrain import Terrain

CHUNK_SHIFT = 5
CHUNK_SIZE = 1 << CHUNK_SHIFT
"""Width and height of a chunk in tiles."""
_CHUNK_MASK = CHUNK_SIZE - 1
_FEW_TILES = 6
MAX_DAMAGED = 512
"""Most partly broken tiles a map remembers; the one hurt longest ago
heals first."""
"""Most tiles of a rectangle that is looked at one by one."""
FLOOR_BLOCK = "deep_basalt"
"""The block the world's floor is made of, below its last row."""


_NEW_REVISIONS = itertools.count(0, 1 << 40)
"""Where the `revision` of each new chunk starts, far from every other's."""


@dataclass(slots=True)
class Chunk:
    """A `CHUNK_SIZE`² block of tiles. Arrays are indexed `[y, x]`."""

    blocks: np.ndarray = field(
        default_factory=lambda: np.zeros(
            (CHUNK_SIZE, CHUNK_SIZE), dtype=np.uint16
        )
    )
    variants: np.ndarray = field(
        default_factory=lambda: np.zeros(
            (CHUNK_SIZE, CHUNK_SIZE), dtype=np.uint8
        )
    )
    filled: int = 0
    """Number of non-air tiles."""
    revision: int = field(default_factory=lambda: next(_NEW_REVISIONS))
    """Incremented on every change. Lets renderers cache chunk meshes. A new
    chunk starts at a number no other chunk reaches, so one that was emptied
    (and so forgotten) and built again at the same place never looks like the
    chunk a renderer kept rows of."""
    walls: np.ndarray = field(
        default_factory=lambda: np.zeros(
            (CHUNK_SIZE, CHUNK_SIZE), dtype=np.uint8
        )
    )
    """Background wall ids, 0 for none."""
    walled: int = 0
    """Number of tiles with a wall."""
    packed: tuple[int, object] | None = None
    """What the network layer last made of the chunk, and the `revision` it
    was at then; theirs to use, so that a chunk nobody changed is packed
    once."""
    written: tuple[int, int, dict[str, Json]] | None = None
    """What saving last made of the chunk, with the `revision` and the
    palette it was made for; `world.io`'s to use, so that a save only
    compresses the chunks changed since the one before."""

    def count_walls(self) -> None:
        """Count the walls again after `walls` was replaced."""
        self.walled = int(np.count_nonzero(self.walls))


class TileMap:  # ruff: ignore[too-many-public-methods]
    """An unbounded grid of tiles.

    Tile coordinates are integers; x grows right, y grows down.
    Breaking progress is kept sparsely in `damage`.
    """

    def __init__(self, blocks: BlockRegistry) -> None:
        """Create an empty map."""
        self.blocks = blocks
        self.chunks: dict[IntTuple2, Chunk] = {}
        self.damage: dict[IntTuple2, float] = {}
        """Remaining durability of partially broken tiles. `hurt` writes it
        and `heal_damage` lets old damage go."""
        self.damage_clock = 0
        """Times `heal_damage` has run: the map's own tick count."""
        self.damage_at: dict[IntTuple2, int] = {}
        """The `damage_clock` of the last blow on each tile of `damage`,
        the one hurt longest ago first."""
        self.changes: list[tuple[int, int, int, int]] | None = None
        """When a list, `set` records every change in it as
        `(x, y, block, variant)`. Servers use it to tell clients."""
        self.wall_changes: list[tuple[int, int, int]] | None = None
        """Like `changes` for walls: `set_wall` records `(x, y, wall)`."""
        self.terrain: Terrain | None = None
        """Makes chunks nobody has visited yet. `None` for a fixed map."""
        self.generated: set[IntTuple2] = set()
        """Chunk coordinates the terrain has been asked for. Needed because
        emptied chunks are deleted, and must not grow back."""
        self.fresh: list[IntTuple2] | None = None
        """When a list, `ensure` records every chunk it makes in it.
        Servers use it to send those chunks to clients."""
        self.on_generate: Callable[[], None] | None = None
        """Called after `ensure` asked the terrain for a chunk. A loading
        screen counts them for its progress bar, and may raise to stop."""
        self.on_change: Callable[[int, int], None] | None = None
        """Called with the tile after `set` turned it into another block, by
        whatever did it. The game uses it to wake water and loose blocks."""
        self.on_chunk: Callable[[int, int], None] | None = None
        """Called with the chunk coordinate after `ensure` made a chunk, or
        `decode_chunks` put one that was sent in its place."""
        self.floor: int | None = None
        """First row of the hard floor, `None` for a map without one. Every
        tile from this row down reads as the unbreakable floor block and
        nothing can be set there, whatever the chunks hold: nothing can sink
        below the world, not even where the layer of rock at its bottom is
        missing (old worlds, edited maps)."""
        self._floor_id: int | None = None

    def __len__(self) -> int:
        """Count non-air tiles.

        Returns:
            int: Number of tiles.

        """
        return sum(chunk.filled for chunk in self.chunks.values())

    def get(self, x: int, y: int) -> int:
        """Block id at a tile. Air outside of existing chunks.

        Returns:
            int: Block id.

        """
        if self.floor is not None and y >= self.floor:
            return self._floor_tile()
        chunk = self.chunks.get((x >> CHUNK_SHIFT, y >> CHUNK_SHIFT))
        if chunk is None:
            return AIR
        return int(chunk.blocks[y & _CHUNK_MASK, x & _CHUNK_MASK])

    def _floor_tile(self) -> int:
        """Find the block the hard floor is made of.

        Returns:
            int: The id of the unbreakable `FLOOR_BLOCK`.

        """
        if self._floor_id is None:
            self._floor_id = self.blocks.id_of(FLOOR_BLOCK)
        return self._floor_id

    def get_variant(self, x: int, y: int) -> int:
        """Texture variant at a tile.

        Returns:
            int: Variant index.

        """
        if self.floor is not None and y >= self.floor:
            return 0
        chunk = self.chunks.get((x >> CHUNK_SHIFT, y >> CHUNK_SHIFT))
        if chunk is None:
            return 0
        return int(chunk.variants[y & _CHUNK_MASK, x & _CHUNK_MASK])

    def get_wall(self, x: int, y: int) -> int:
        """Background wall id at a tile. No wall (0) outside of chunks.

        Returns:
            int: Wall id.

        """
        if self.floor is not None and y >= self.floor:
            return 0
        chunk = self.chunks.get((x >> CHUNK_SHIFT, y >> CHUNK_SHIFT))
        if chunk is None:
            return 0
        return int(chunk.walls[y & _CHUNK_MASK, x & _CHUNK_MASK])

    def ensure(self, cx: int, cy: int) -> None:
        """Make a chunk from the terrain if it never existed."""
        key = (cx, cy)
        if self.terrain is None or key in self.generated:
            return
        self.generated.add(key)
        chunk = self.terrain.chunk(cx, cy)
        if chunk is not None:
            self.chunks[key] = chunk
            if self.fresh is not None:
                self.fresh.append(key)
            if self.on_chunk is not None:
                self.on_chunk(cx, cy)
        if self.on_generate is not None:
            self.on_generate()

    def ensure_area(self, x0: int, y0: int, x1: int, y1: int) -> None:
        """Make every chunk touching the tile rectangle."""
        if self.terrain is None:
            return
        for cy in range(y0 >> CHUNK_SHIFT, ((y1 - 1) >> CHUNK_SHIFT) + 1):
            for cx in range(x0 >> CHUNK_SHIFT, ((x1 - 1) >> CHUNK_SHIFT) + 1):
                self.ensure(cx, cy)

    def set(self, x: int, y: int, block: int, variant: int = 0) -> None:
        """Place a block (or `AIR`) at a tile. Clears breaking progress.

        Tiles of the hard floor and below it take nothing.
        """
        if self.floor is not None and y >= self.floor:
            return
        key = (x >> CHUNK_SHIFT, y >> CHUNK_SHIFT)
        self.ensure(*key)
        chunk = self.chunks.get(key)
        if chunk is None:
            if block == AIR:
                return
            chunk = self.chunks[key] = Chunk()

        if self.changes is not None:
            self.changes.append((x, y, block, variant if block != AIR else 0))
        ly, lx = y & _CHUNK_MASK, x & _CHUNK_MASK
        previous = int(chunk.blocks[ly, lx])
        chunk.blocks[ly, lx] = block
        chunk.variants[ly, lx] = variant if block != AIR else 0
        chunk.filled += (block != AIR) - (previous != AIR)
        chunk.revision += 1
        if self.damage:
            self.damage.pop((x, y), None)
            self.damage_at.pop((x, y), None)

        if chunk.filled == 0 and chunk.walled == 0:
            del self.chunks[key]
        if previous != block and self.on_change is not None:
            self.on_change(x, y)

    def hurt(self, x: int, y: int, left: float) -> None:
        """Note that a tile took a blow and has `left` durability.

        The map forgets the oldest damage beyond `MAX_DAMAGED` tiles.
        """
        tile = (x, y)
        self.damage[tile] = left
        # Pop first so the dict keeps the tile hurt longest ago first.
        self.damage_at.pop(tile, None)
        self.damage_at[tile] = self.damage_clock
        while len(self.damage_at) > MAX_DAMAGED:
            self._heal(next(iter(self.damage_at)))

    def heal_damage(self, idle: int) -> None:
        """Advance the damage clock a tick and heal the tiles left alone.

        Args:
            idle: Ticks after its last blow that a tile takes to heal.

        """
        self.damage_clock += 1
        if len(self.damage) != len(self.damage_at):
            self._adopt_damage()
        limit = self.damage_clock - idle
        while self.damage_at:
            tile = next(iter(self.damage_at))
            if self.damage_at[tile] > limit:
                break
            self._heal(tile)

    def _adopt_damage(self) -> None:
        """Make `damage_at` match `damage` after someone wrote it directly.

        Tiles first seen now count as hurt now.
        """
        for tile in self.damage_at.keys() - self.damage.keys():
            del self.damage_at[tile]
        for tile in self.damage.keys() - self.damage_at.keys():
            self.damage_at[tile] = self.damage_clock

    def _heal(self, tile: IntTuple2) -> None:
        self.damage.pop(tile, None)
        del self.damage_at[tile]

    def set_wall(self, x: int, y: int, wall: int) -> None:
        """Put a background wall (or 0, for none) behind a tile."""
        if self.floor is not None and y >= self.floor:
            return
        key = (x >> CHUNK_SHIFT, y >> CHUNK_SHIFT)
        self.ensure(*key)
        chunk = self.chunks.get(key)
        if chunk is None:
            if wall == 0:
                return
            chunk = self.chunks[key] = Chunk()

        ly, lx = y & _CHUNK_MASK, x & _CHUNK_MASK
        previous = int(chunk.walls[ly, lx])
        if previous == wall:
            return
        if self.wall_changes is not None:
            self.wall_changes.append((x, y, wall))
        chunk.walls[ly, lx] = wall
        chunk.walled += (wall != 0) - (previous != 0)
        chunk.revision += 1

        if chunk.filled == 0 and chunk.walled == 0:
            del self.chunks[key]

    def is_solid(self, x: int, y: int) -> bool:
        """Whether the tile blocks movement.

        Returns:
            bool: True for solid blocks.

        """
        return bool(self.blocks.solid[self.get(x, y)])

    def region(self, x0: int, y0: int, x1: int, y1: int) -> np.ndarray:
        """Block ids of the half-open tile rectangle `[x0, x1) x [y0, y1)`.

        Returns:
            np.ndarray: uint16 array with shape `(y1 - y0, x1 - x0)`.

        """
        return self._layer((x0, y0, x1, y1), walls=False)

    def wall_region(self, x0: int, y0: int, x1: int, y1: int) -> np.ndarray:
        """Wall ids of the half-open tile rectangle `[x0, x1) x [y0, y1)`.

        Returns:
            np.ndarray: uint8 array with shape `(y1 - y0, x1 - x0)`.

        """
        return self._layer((x0, y0, x1, y1), walls=True)

    def _layer(
        self, rect: tuple[int, int, int, int], *, walls: bool
    ) -> np.ndarray:
        x0, y0, x1, y1 = rect
        width, height = max(x1 - x0, 0), max(y1 - y0, 0)
        out = np.zeros((height, width), dtype=np.uint8 if walls else np.uint16)
        if width == 0 or height == 0:
            return out
        if self.floor is not None and y0 >= self.floor:
            out[:] = 0 if walls else self._floor_tile()
            return out

        for cy in range(y0 >> CHUNK_SHIFT, ((y1 - 1) >> CHUNK_SHIFT) + 1):
            for cx in range(x0 >> CHUNK_SHIFT, ((x1 - 1) >> CHUNK_SHIFT) + 1):
                chunk = self.chunks.get((cx, cy))
                if chunk is None:
                    continue
                ox, oy = cx << CHUNK_SHIFT, cy << CHUNK_SHIFT
                sx0, sy0 = max(x0, ox), max(y0, oy)
                sx1 = min(x1, ox + CHUNK_SIZE)
                sy1 = min(y1, oy + CHUNK_SIZE)
                source = chunk.walls if walls else chunk.blocks
                out[sy0 - y0 : sy1 - y0, sx0 - x0 : sx1 - x0] = source[
                    sy0 - oy : sy1 - oy, sx0 - ox : sx1 - ox
                ]
        if self.floor is not None and y1 > self.floor:
            out[max(self.floor - y0, 0) :] = 0 if walls else self._floor_tile()
        return out

    def _any(
        self, table: np.ndarray, x0: int, y0: int, x1: int, y1: int
    ) -> bool:
        """Whether a block property holds anywhere in a tile rectangle.

        Bodies are small, so nearly every rectangle lies in one chunk: it is
        looked up in place, with no copy of the tiles as `region` makes.

        Returns:
            bool: True if `table` is set for any block in the rectangle.

        """
        if x1 <= x0 or y1 <= y0:
            return False
        cx, cy = x0 >> CHUNK_SHIFT, y0 >> CHUNK_SHIFT
        if (
            (x1 - 1) >> CHUNK_SHIFT == cx
            and (y1 - 1) >> CHUNK_SHIFT == cy
            and (self.floor is None or y1 <= self.floor)
        ):
            chunk = self.chunks.get((cx, cy))
            if chunk is None:
                return bool(table[AIR])
            left, top = x0 & _CHUNK_MASK, y0 & _CHUNK_MASK
            right, bottom = (
                ((x1 - 1) & _CHUNK_MASK) + 1,
                ((y1 - 1) & _CHUNK_MASK) + 1,
            )
            blocks = chunk.blocks
            if (right - left) * (bottom - top) <= _FEW_TILES:
                # A creature's body: a few lookups cost less than the
                # slice, the fancy index and the reduction of numpy.
                for row in range(top, bottom):
                    line = blocks[row]
                    for column in range(left, right):
                        if table[line[column]]:
                            return True
                return False
            return bool(table[blocks[top:bottom, left:right]].any())
        return bool(table[self.region(x0, y0, x1, y1)].any())

    def revisions(
        self, x0: int, y0: int, x1: int, y1: int
    ) -> tuple[int | None, ...]:
        """Tell the state of the chunks that touch a tile rectangle.

        Two calls for the same rectangle give the same answer exactly when
        no tile of it changed in between (other tiles of those chunks may
        have), a cheap way to tell whether something looked up there is
        still true.

        Returns:
            tuple[int | None, ...]: The `revision` of every chunk touching
            `[x0, x1) x [y0, y1)`, `None` for one that is not there.

        """
        found = []
        for cy in range(y0 >> CHUNK_SHIFT, ((y1 - 1) >> CHUNK_SHIFT) + 1):
            for cx in range(x0 >> CHUNK_SHIFT, ((x1 - 1) >> CHUNK_SHIFT) + 1):
                chunk = self.chunks.get((cx, cy))
                found.append(None if chunk is None else chunk.revision)
        return tuple(found)

    def any_solid(self, x0: int, y0: int, x1: int, y1: int) -> bool:
        """Whether any tile in `[x0, x1) x [y0, y1)` is solid.

        Returns:
            bool: True if a solid tile is present.

        """
        return self._any(self.blocks.solid, x0, y0, x1, y1)

    def any_climbable(self, x0: int, y0: int, x1: int, y1: int) -> bool:
        """Whether any tile in `[x0, x1) x [y0, y1)` can be climbed.

        Returns:
            bool: True if a ladder or the like is present.

        """
        return self._any(self.blocks.climbable, x0, y0, x1, y1)

    def any_sticky(self, x0: int, y0: int, x1: int, y1: int) -> bool:
        """Whether any tile in `[x0, x1) x [y0, y1)` is a cobweb or the like.

        Returns:
            bool: True if something sticky is present.

        """
        return self._any(self.blocks.sticky, x0, y0, x1, y1)

    def any_liquid(self, x0: int, y0: int, x1: int, y1: int) -> bool:
        """Whether any tile in `[x0, x1) x [y0, y1)` is water or the like.

        Returns:
            bool: True if a liquid is present.

        """
        return self._any(self.blocks.liquid, x0, y0, x1, y1)

    def any_water(self, x0: int, y0: int, x1: int, y1: int) -> bool:
        """Whether any tile in `[x0, x1) x [y0, y1)` is a liquid that is safe.

        Water and the like, but not lava.

        Returns:
            bool: True if water is present.

        """
        return self._any(self.blocks.water, x0, y0, x1, y1)

    def iter_tiles(
        self, only: Collection[int] | None = None
    ) -> Iterator[tuple[int, int, int, int]]:
        """Iterate over non-air tiles as `(x, y, block, variant)`.

        `only` limits it to tiles of those blocks, which is much quicker
        than going through every tile and skipping most.

        Yields:
            tuple[int, int, int, int]: A tile.

        """
        wanted = None if only is None else np.fromiter(only, dtype=np.uint16)
        for (cx, cy), chunk in self.chunks.items():
            if chunk.filled == 0:
                continue
            found = (
                chunk.blocks
                if wanted is None
                else np.isin(chunk.blocks, wanted)
            )
            ys, xs = np.nonzero(found)
            for ly, lx in zip(ys.tolist(), xs.tolist(), strict=True):
                yield (
                    (cx << CHUNK_SHIFT) + lx,
                    (cy << CHUNK_SHIFT) + ly,
                    int(chunk.blocks[ly, lx]),
                    int(chunk.variants[ly, lx]),
                )

    def iter_walls(self) -> Iterator[tuple[int, int, int]]:
        """Iterate over tiles with a wall as `(x, y, wall)`.

        Yields:
            tuple[int, int, int]: A wall.

        """
        for (cx, cy), chunk in self.chunks.items():
            if chunk.walled == 0:
                continue
            ys, xs = np.nonzero(chunk.walls)
            for ly, lx in zip(ys.tolist(), xs.tolist(), strict=True):
                yield (
                    (cx << CHUNK_SHIFT) + lx,
                    (cy << CHUNK_SHIFT) + ly,
                    int(chunk.walls[ly, lx]),
                )

    def bounds(self) -> tuple[int, int, int, int] | None:
        """Bounding box of all tiles as half-open `(x0, y0, x1, y1)`.

        Returns:
            tuple[int, int, int, int] | None: `None` for an empty map.

        """
        boxes: list[tuple[int, int, int, int]] = []
        for (cx, cy), chunk in self.chunks.items():
            if chunk.filled == 0:
                continue  # only walls
            ys, xs = np.nonzero(chunk.blocks)
            ox, oy = cx << CHUNK_SHIFT, cy << CHUNK_SHIFT
            boxes.append((
                ox + int(xs.min()),
                oy + int(ys.min()),
                ox + int(xs.max()) + 1,
                oy + int(ys.max()) + 1,
            ))
        if not boxes:
            return None
        return (
            min(b[0] for b in boxes),
            min(b[1] for b in boxes),
            max(b[2] for b in boxes),
            max(b[3] for b in boxes),
        )

    def surface_y(self, x: int, y_from: int, y_to: int) -> int | None:
        """Topmost solid tile of a column between `y_from` and `y_to`.

        Returns:
            int | None: The y coordinate, `None` if the column is empty.

        """
        column = self.blocks.solid[self.region(x, y_from, x + 1, y_to)[:, 0]]
        hits = np.flatnonzero(column)
        return y_from + int(hits[0]) if hits.size else None
