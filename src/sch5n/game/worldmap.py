# Copyright (c) 2026 Schunche
"""What a player knows of the world map: explored land, waypoints, limits.

Every player has their own `Explored` mask and list of `Waypoint`s; they
travel with the player's inventory, so saved worlds keep them by name.
The world has no edge, so the mask is sparse: one flag per tile, kept only
for the chunks the player has seen.
"""

from __future__ import annotations

import base64
import binascii
import math
import zlib
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.chat import sanitize
from sch5n.log.logger import LOGGER
from sch5n.world.tilemap import CHUNK_SHIFT, CHUNK_SIZE

if TYPE_CHECKING:
    from collections.abc import Iterable

    from sch5n.math.vector import IntTuple2
    from sch5n.vendor.json import Json

MAX_WAYPOINTS = 64
"""Most personal waypoints a player may keep."""
MAX_WAYPOINT_NAME = 24
"""Longest waypoint name, in characters."""
PING_SECONDS = 10.0
"""How long a ping shows on every player's map."""
PING_BURST = 3
"""Pings a player may place in quick succession."""
PING_REFILL_TICKS = 60
"""Ticks until a player may place one more ping after a burst."""
WAYPOINT_BURST = 4
"""Waypoint changes a player may make in quick succession."""
WAYPOINT_REFILL_TICKS = 30
"""Ticks until a player may change one more waypoint after a burst."""
MAX_COORDINATE = 1 << 30
"""Largest tile coordinate a client may name: far beyond anywhere a player
can walk, and the chunks of it still fit the 32 bit keys of a saved map."""
MAX_EXPLORED_CHUNKS = 1 << 20
"""Most chunks of explored land a saved or sent mask may hold."""
MAX_VIEW_TILES = 256
"""Widest and tallest area, in tiles, a player is taken to see at once."""
_CHUNK_TILES = CHUNK_SIZE * CHUNK_SIZE
_KEY_BYTES = 8
"""Bytes of the two int32 chunk coordinates in a packed mask."""
_BIT_BYTES = _CHUNK_TILES // 8


@dataclass(slots=True)
class Bucket:
    """A rate limit: `burst` uses at once, then one per `refill` ticks."""

    burst: int
    refill: int
    tokens: float = -1.0
    last_tick: int = 0

    def allow(self, tick: int) -> bool:
        """Spend a token at server tick `tick`.

        Returns:
            bool: Whether the action may go ahead.

        """
        if self.tokens < 0:
            self.tokens = float(self.burst)
        gained = max(0, tick - self.last_tick) / self.refill
        self.tokens = min(float(self.burst), self.tokens + gained)
        self.last_tick = tick
        if self.tokens < 1:
            return False
        self.tokens -= 1
        return True


@dataclass(frozen=True, slots=True)
class Waypoint:
    """A named spot of a player's own map."""

    x: int
    y: int
    name: str

    @property
    def tile(self) -> IntTuple2:
        """The tile it marks."""
        return (self.x, self.y)


def view_area(
    center: tuple[float, float], size: tuple[float, float], tile_size: int
) -> tuple[int, int, int, int]:
    """Find the tiles a player sees, with one tile to spare.

    Args:
        center: World pixels in the middle of the view.
        size: Width and height of the view in world pixels.
        tile_size: Pixels per tile.

    Returns:
        tuple[int, int, int, int]: Left, top, right and bottom (exclusive)
        tile, at most `MAX_VIEW_TILES` across.

    """
    left, right = _span(center[0], size[0], tile_size)
    top, bottom = _span(center[1], size[1], tile_size)
    return (left, top, right, bottom)


def _span(middle: float, extent: float, tile_size: int) -> tuple[int, int]:
    """Find the tiles along one axis a view covers, one more on each side.

    Returns:
        tuple[int, int]: First tile and last tile plus one.

    """
    half = min(extent, MAX_VIEW_TILES * tile_size) / 2
    return (
        math.floor((middle - half) / tile_size) - 1,
        math.ceil((middle + half) / tile_size) + 1,
    )


def clean_waypoint_name(text: str) -> str:
    """Make a waypoint name presentable.

    Returns:
        str: The name, "Waypoint" if nothing printable was left.

    """
    return sanitize(text, MAX_WAYPOINT_NAME) or "Waypoint"


def with_waypoint(
    waypoints: Iterable[Waypoint], new: Waypoint
) -> list[Waypoint] | None:
    """Add a waypoint. One on the same tile is renamed instead.

    Returns:
        list[Waypoint] | None: The new list, `None` if it would be too
        long.

    """
    kept = [w for w in waypoints if w.tile != new.tile]
    if len(kept) >= MAX_WAYPOINTS:
        return None
    return [*kept, new]


def waypoints_to_json(waypoints: Iterable[Waypoint]) -> list[Json]:
    """Encode waypoints for a world file.

    Returns:
        list[Json]: `[x, y, name]` for each.

    """
    return [[w.x, w.y, w.name] for w in waypoints]


def waypoints_from_json(data: Json) -> list[Waypoint]:
    """Decode saved waypoints. Entries that cannot be read are skipped.

    Returns:
        list[Waypoint]: The waypoints, at most `MAX_WAYPOINTS`.

    """
    found: list[Waypoint] = []
    if not isinstance(data, list):
        return found
    for entry in data:
        match entry:
            case [int(x), int(y), str(name)] if (
                abs(x) <= MAX_COORDINATE and abs(y) <= MAX_COORDINATE
            ):
                added = Waypoint(x, y, clean_waypoint_name(name))
                found = with_waypoint(found, added) or found
            case _:
                LOGGER.warning("Skipping unreadable waypoint %r", entry)
    return found


class Explored:
    """The tiles a player has seen, by chunk, one flag per tile."""

    __slots__ = ("chunks",)

    def __init__(self) -> None:
        """Start with nothing seen."""
        self.chunks: dict[IntTuple2, np.ndarray] = {}
        """Boolean `[y, x]` flags of every chunk with something seen."""

    def __len__(self) -> int:
        """Count the chunks with something seen.

        Returns:
            int: Number of chunks.

        """
        return len(self.chunks)

    def __contains__(self, tile: object) -> bool:
        """Tell whether a tile was seen.

        Returns:
            bool: `True` if it was.

        """
        match tile:
            case (int(x), int(y)):
                pass
            case _:
                return False
        chunk = self.chunks.get((x >> CHUNK_SHIFT, y >> CHUNK_SHIFT))
        if chunk is None:
            return False
        return bool(chunk[y & (CHUNK_SIZE - 1), x & (CHUNK_SIZE - 1)])

    def mark(self, x0: int, y0: int, x1: int, y1: int) -> bool:
        """Mark the tiles of a rectangle as seen.

        `x1` and `y1` are exclusive. Only the chunks the rectangle touches
        are looked at, and one that is already seen there is left alone, so
        calling this every frame is cheap.

        Returns:
            bool: Whether anything was newly seen.

        """
        if x1 <= x0 or y1 <= y0:
            return False
        changed = False
        for cy in range(y0 >> CHUNK_SHIFT, ((y1 - 1) >> CHUNK_SHIFT) + 1):
            top = cy << CHUNK_SHIFT
            sy0, sy1 = max(y0, top) - top, min(y1, top + CHUNK_SIZE) - top
            for cx in range(x0 >> CHUNK_SHIFT, ((x1 - 1) >> CHUNK_SHIFT) + 1):
                left = cx << CHUNK_SHIFT
                sx0 = max(x0, left) - left
                sx1 = min(x1, left + CHUNK_SIZE) - left
                chunk = self.chunks.get((cx, cy))
                if chunk is None:
                    chunk = np.zeros((CHUNK_SIZE, CHUNK_SIZE), dtype=np.bool_)
                    self.chunks[cx, cy] = chunk
                part = chunk[sy0:sy1, sx0:sx1]
                if not part.all():
                    part[:] = True
                    changed = True
        return changed

    def region(self, x0: int, y0: int, x1: int, y1: int) -> np.ndarray:
        """Read the flags of a rectangle of tiles.

        Returns:
            np.ndarray: `(y1 - y0, x1 - x0)` booleans, `True` where seen.

        """
        out = np.zeros((max(0, y1 - y0), max(0, x1 - x0)), dtype=np.bool_)
        if out.size == 0:
            return out
        for cy in range(y0 >> CHUNK_SHIFT, ((y1 - 1) >> CHUNK_SHIFT) + 1):
            top = cy << CHUNK_SHIFT
            sy0, sy1 = max(y0, top), min(y1, top + CHUNK_SIZE)
            for cx in range(x0 >> CHUNK_SHIFT, ((x1 - 1) >> CHUNK_SHIFT) + 1):
                chunk = self.chunks.get((cx, cy))
                if chunk is None:
                    continue
                left = cx << CHUNK_SHIFT
                sx0, sx1 = max(x0, left), min(x1, left + CHUNK_SIZE)
                out[sy0 - y0 : sy1 - y0, sx0 - x0 : sx1 - x0] = chunk[
                    sy0 - top : sy1 - top, sx0 - left : sx1 - left
                ]
        return out

    def merge(self, other: Explored) -> None:
        """Mark everything `other` has seen as seen here too."""
        for key, flags in other.chunks.items():
            mine = self.chunks.get(key)
            if mine is None:
                self.chunks[key] = flags.copy()
            else:
                mine |= flags

    def copy(self) -> Explored:
        """Make an independent copy.

        Returns:
            Explored: The copy.

        """
        copied = Explored()
        copied.merge(self)
        return copied

    def bounds(self) -> tuple[int, int, int, int] | None:
        """Find the chunks seen, as tile bounds.

        Returns:
            tuple[int, int, int, int] | None: Left, top, right and bottom
            (exclusive) of the chunks with something seen, `None` for
            nothing.

        """
        if not self.chunks:
            return None
        xs = [cx for cx, _ in self.chunks]
        ys = [cy for _, cy in self.chunks]
        return (
            min(xs) << CHUNK_SHIFT,
            min(ys) << CHUNK_SHIFT,
            (max(xs) + 1) << CHUNK_SHIFT,
            (max(ys) + 1) << CHUNK_SHIFT,
        )

    def pack(self) -> str:
        """Encode the mask as text, compressed.

        Returns:
            str: Base64 of the zlib compressed chunk coordinates and bits;
            empty when nothing was seen.

        """
        if not self.chunks:
            return ""
        keys = np.array(list(self.chunks), dtype="<i4")
        bits = np.packbits(
            np.stack(list(self.chunks.values())).reshape(len(keys), -1),
            axis=1,
        )
        raw = keys.tobytes() + bits.tobytes()
        return base64.b64encode(zlib.compress(raw, level=6)).decode("ascii")

    @classmethod
    def unpack(cls, text: str) -> Explored:
        """Decode `pack`.

        Returns:
            Explored: The mask.

        Raises:
            ValueError: The text is not a packed mask.

        """
        explored = cls()
        if not text:
            return explored
        limit = MAX_EXPLORED_CHUNKS * (_KEY_BYTES + _BIT_BYTES)
        try:
            # Bounded, so a hostile peer cannot inflate a zip bomb.
            raw = zlib.decompressobj().decompress(
                base64.b64decode(text, validate=True), limit + 1
            )
        except (binascii.Error, zlib.error) as error:
            msg = "Corrupt explored map"
            raise ValueError(msg) from error
        count, rest = divmod(len(raw), _KEY_BYTES + _BIT_BYTES)
        if rest or count > MAX_EXPLORED_CHUNKS:
            msg = "Explored map has the wrong size"
            raise ValueError(msg)
        keys = np.frombuffer(raw, dtype="<i4", count=count * 2).reshape(
            count, 2
        )
        bits = np.frombuffer(
            raw, dtype=np.uint8, offset=count * _KEY_BYTES
        ).reshape(count, _BIT_BYTES)
        flags = np.unpackbits(bits, axis=1).astype(np.bool_)
        for (cx, cy), row in zip(keys.tolist(), flags, strict=True):
            explored.chunks[cx, cy] = row.reshape(CHUNK_SIZE, CHUNK_SIZE)
        return explored
