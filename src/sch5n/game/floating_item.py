# Copyright (c) 2026 Schunche
"""Items lying in the world, attracted by the player."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from sch5n.game.physics import Body, approach, move_and_collide
from sch5n.math.rect import Rect
from sch5n.math.scalar import clamp

if TYPE_CHECKING:
    from sch5n.game.config import FloatingItemConfig
    from sch5n.game.inventory import ItemStack
    from sch5n.game.player import Player
    from sch5n.world.tilemap import TileMap

WATER_SINK = 0.7
"""Items sink no faster than this in water."""
FREE_EVERY = 10
"""Ticks between two looks at whether an item lies inside a block."""
FREE_REACH = 6
"""Tiles above it an item inside a block may be lifted to."""
FREE_RADIUS = 24
"""Tiles around it that are searched for room once lifting does not help."""
WATER_DRAG = 0.85
"""Share of the sideways speed an item keeps each tick in water."""


def homing_step(
    offset: tuple[float, float], speed: float
) -> tuple[float, float]:
    """Move straight at a point, never past it.

    Args:
        offset: The point minus the item's position, in pixels.
        speed: How far the item may go this tick.

    Returns:
        tuple[float, float]: The step, along `offset` and at most as long.

    """
    gap = math.hypot(*offset)
    if gap <= speed:
        return offset
    return (offset[0] / gap * speed, offset[1] / gap * speed)


class FloatingItem:
    """A dropped item stack.

    The collision box is the middle half of the drawn sprite.
    """

    def __init__(
        self,
        stack: ItemStack,
        pos: tuple[float, float],
        owner: Player | None = None,
    ) -> None:
        """Drop `stack` with its sprite's top left corner at `pos`.

        `owner` is the player who dropped or threw it, if one did.
        """
        self.stack = stack
        self.owner = owner
        """The player who dropped it; the item leaves them alone at first."""
        size = stack.item.spec.drop_size
        self.size = size
        self.age = 0
        """Ticks since it dropped. It cannot be picked up at first."""
        self.pulled = False
        """Whether a player's magnet held it last tick."""
        self._no_room: tuple[object, ...] | None = None
        """Where a search for room found none, and the state of the tiles
        around then; it is not repeated until either changes."""
        self.body = Body(
            pos[0] + size / 4, pos[1] + size / 4, size / 2, size / 2
        )

    def ignores(self, player: Player, delay: int) -> bool:
        """Whether the item still keeps clear of a player.

        Returns:
            bool: True for the player who dropped it, until it is `delay`
            ticks old.

        """
        return player is self.owner and self.age < delay

    @property
    def sprite_rect(self) -> Rect:
        """Where the item is drawn."""
        return Rect(
            self.body.x - self.size / 4,
            self.body.y - self.size / 4,
            self.size,
            self.size,
        )

    def _in_water(self, tilemap: TileMap, tile_size: int) -> bool:
        cx, cy = self.body.center
        x, y = math.floor(cx / tile_size), math.floor(cy / tile_size)
        return tilemap.any_liquid(x, y, x + 1, y + 1)

    def in_reach(
        self, target: tuple[float, float], tile_size: int, magnet_range: float
    ) -> bool:
        """Tell whether a magnet at `target` is close enough to pull.

        Returns:
            bool: True within `magnet_range` tiles of the item's middle.

        """
        return math.dist(self.body.center, target) <= magnet_range * tile_size

    def tick(
        self,
        tilemap: TileMap,
        tile_size: int,
        config: FloatingItemConfig,
        target: tuple[float, float] | None,
        carry: tuple[float, float] = (0.0, 0.0),
    ) -> None:
        """Advance one tick, pulled towards `target` when it is in range.

        A pulled item flies straight at the magnet, through whatever lies in
        the way, speeding up smoothly; the caller makes sure the magnet can
        see it. `carry` is how far the magnet moves each tick, so the item
        keeps up with a player on the run.
        """
        if target is not None and self.in_reach(
            target, tile_size, config.magnet_range
        ):
            self._home(target, carry, config)
            return
        self.pulled = False
        body = self.body
        if self.age % FREE_EVERY == 0:
            self._get_out(tilemap, tile_size)
        hits = move_and_collide(body, body.vx, body.vy, tilemap, tile_size)
        if hits.horizontal:
            body.vx = 0.0

        resist = config.air_resistance
        body.vx = (
            approach(body.vx, 0.0, resist) if abs(body.vx) > resist else 0.0
        )
        limit = config.terminal_velocity
        body.vx = clamp(body.vx, -limit, limit)
        body.vy = clamp(body.vy + config.gravity, -limit, limit)
        if self._in_water(tilemap, tile_size):
            body.vx *= WATER_DRAG
            body.vy = min(body.vy, WATER_SINK)
        if hits.vertical:
            body.vy = 0.0

    def _get_out(self, tilemap: TileMap, tile_size: int) -> None:
        """Rise out of the ground an item was left in.

        A magnet flies an item through rock and may let go of it in there;
        collision only keeps a body out of a block, it cannot lift one that
        is already inside. The item is set on top of the nearest block
        boundary above it with room, within `FREE_REACH` tiles; deeper in
        rock it snaps to the nearest free tile (see `_nearest_room`).
        """
        body = self.body
        if self._clear(tilemap, tile_size, body.x, body.y):
            return
        row = math.floor((body.y + body.h) / tile_size)
        for lift in range(FREE_REACH + 1):
            top = (row - lift) * tile_size - body.h
            if self._clear(tilemap, tile_size, body.x, top):
                body.y = top
                body.vy = 0.0
                return
        spot = self._nearest_room(tilemap, tile_size)
        if spot is not None:
            body.x, body.y = spot
            body.vx = body.vy = 0.0

    def _clear(
        self, tilemap: TileMap, tile_size: int, left: float, top: float
    ) -> bool:
        """Tell whether the item would touch no block with its corner here.

        Returns:
            bool: True if its box at (`left`, `top`) is free of solid blocks.

        """
        body = self.body
        return not tilemap.any_solid(
            math.floor(left / tile_size),
            math.floor(top / tile_size),
            math.ceil((left + body.w) / tile_size),
            math.ceil((top + body.h) / tile_size),
        )

    def _nearest_room(
        self, tilemap: TileMap, tile_size: int
    ) -> tuple[float, float] | None:
        """Find about the closest tile the item has room to rest in.

        Rings of tiles are searched outwards from the item's own tile, up to
        `FREE_RADIUS`; the item rests on the floor of the tile it fits in,
        in the tile's middle.

        Returns:
            tuple[float, float] | None: The item's new corner, or None if
            there is no room in reach.

        """
        body = self.body
        mid_x, mid_y = body.center
        col, row = math.floor(mid_x / tile_size), math.floor(mid_y / tile_size)
        # A search that found nothing costs milliseconds; it comes out the
        # same until the item or a tile around it changes.
        state = (
            col,
            row,
            tilemap.revisions(
                col - FREE_RADIUS,
                row - FREE_RADIUS,
                col + FREE_RADIUS + 1,
                row + FREE_RADIUS + 1,
            ),
        )
        if state == self._no_room:
            return None
        gap = (tile_size - body.w) / 2
        for radius in range(1, FREE_RADIUS + 1):
            best: tuple[float, float] | None = None
            best_dist = math.inf
            for dx in range(-radius, radius + 1):
                # Only the rim of the square: whole columns at its two sides.
                rim = abs(dx) == radius
                for dy in range(-radius, radius + 1):
                    dist = math.hypot(dx, dy)
                    if (not rim and abs(dy) != radius) or dist >= best_dist:
                        continue
                    left = (col + dx) * tile_size + gap
                    top = (row + dy + 1) * tile_size - body.h
                    if self._clear(tilemap, tile_size, left, top):
                        best, best_dist = (left, top), dist
            if best is not None:
                return best
        self._no_room = state
        return None

    def _home(
        self,
        target: tuple[float, float],
        carry: tuple[float, float],
        config: FloatingItemConfig,
    ) -> None:
        """Fly one tick straight at the magnet, moving along with it.

        Only the part of its old speed that already went towards the magnet
        is kept, so the item never swings round it, and the speed eases up
        to `magnet_speed`.
        """
        body = self.body
        cx, cy = body.center
        aim = (target[0] - cx, target[1] - cy)
        gap = math.hypot(*aim)
        if gap > 0:
            if self.pulled:
                own = (body.vx - carry[0], body.vy - carry[1])
                towards = (own[0] * aim[0] + own[1] * aim[1]) / gap
            else:
                towards = 0.0
            towards = clamp(towards, 0.0, config.magnet_speed)
            speed = (
                towards + (config.magnet_speed - towards) * config.magnet_ease
            )
            step = homing_step(aim, speed)
        else:
            step = (0.0, 0.0)
        body.vx = step[0] + carry[0]
        body.vy = step[1] + carry[1]
        body.x += body.vx
        body.y += body.vy
        self.pulled = True
