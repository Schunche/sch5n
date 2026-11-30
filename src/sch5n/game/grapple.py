# Copyright (c) 2026 Schunche
"""The grappling hook: a hook that flies, latches and pulls its owner."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sch5n.game.physics import Body
    from sch5n.world.tilemap import TileMap

SUBSTEP = 4.0
"""Most pixels the hook travels between two checks, so it cannot skip a
thin wall."""
RETURN_SPEED = 1.5
"""How much faster the hook flies back to the hand than it flew out."""
CATCH_DISTANCE = 16.0
"""Pixels from the hand at which a returning hook is caught."""
PULL = 0.9
"""Pixels per tick squared a latched hook pulls its owner."""
PULL_SPEED = 7.0
"""Fastest a latched hook drags its owner, in pixels per tick."""
ARRIVE = 24.0
"""Pixels from the hook at which the owner stops being pulled and hangs."""
HANG_DAMPING = 0.6
"""Share of its speed an owner next to the hook keeps each tick."""
GRAVITY_SHARE = 0.35
"""Share of gravity that still acts on an owner hanging from a hook."""
RELEASE_KEEP = 0.85
"""Share of its speed an owner keeps when it lets go by jumping."""
HAND_FORWARD = 0.4
"""Share of the body's width the hand is in front of its middle."""
HAND_HEIGHT = 0.45
"""Share of the body's height from the top at which the hand is."""
SNAP_TILES = 20.0
"""Tiles from the hook beyond which the line snaps."""


class HookState(StrEnum):
    """What the hook is doing."""

    FLYING = "flying"
    """On its way out."""
    LATCHED = "latched"
    """Stuck in a solid tile, pulling."""
    RETURNING = "returning"
    """Coming back to the hand after missing."""


@dataclass(slots=True)
class Hook:
    """A hook a player shot. Units are pixels and ticks."""

    x: float
    y: float
    vx: float
    vy: float
    state: HookState = HookState.FLYING
    left: float = 0.0
    """Pixels the hook may still fly before it turns back."""
    tile: tuple[int, int] | None = None
    """The solid tile it is stuck in. Only the server knows it."""

    @property
    def angle(self) -> float:
        """Direction the tip points in, clockwise in radians."""
        return math.atan2(self.vy, self.vx)


def hand_of(body: Body, *, facing_left: bool) -> tuple[float, float]:
    """Find the point the line runs from: in front, at about hand height.

    Returns:
        tuple[float, float]: World pixels.

    """
    side = -1.0 if facing_left else 1.0
    return (
        body.x + body.w / 2 + side * body.w * HAND_FORWARD,
        body.y + body.h * HAND_HEIGHT,
    )


def launch(
    start: tuple[float, float],
    target: tuple[float, float],
    speed: float,
    reach: float,
) -> Hook:
    """Shoot a hook from a point straight at another.

    Returns:
        Hook: The new hook, flying.

    """
    dx, dy = target[0] - start[0], target[1] - start[1]
    dist = math.hypot(dx, dy) or 1.0
    return Hook(
        *start,
        dx / dist * speed,
        dy / dist * speed,
        left=reach,
    )


def advance(
    hook: Hook, hand: tuple[float, float], tilemap: TileMap, tile_size: int
) -> bool:
    """Move a hook a tick: it flies, sticks in a wall, or comes back.

    A latched hook does not move; it lets go when its tile is gone.

    Returns:
        bool: Whether the hook is still out; `False` once it was caught or
        its tile broke.

    """
    if hook.state is HookState.LATCHED:
        return hook.tile is not None and tilemap.is_solid(*hook.tile)
    if hook.state is HookState.RETURNING:
        dx, dy = hand[0] - hook.x, hand[1] - hook.y
        dist = math.hypot(dx, dy)
        if dist <= CATCH_DISTANCE:
            return False
        speed = math.hypot(hook.vx, hook.vy) * RETURN_SPEED
        step = min(speed, dist)
        hook.x += dx / dist * step
        hook.y += dy / dist * step
        return True
    speed = math.hypot(hook.vx, hook.vy)
    steps = max(1, math.ceil(speed / SUBSTEP))
    for _ in range(steps):
        before = (hook.x, hook.y)
        hook.x += hook.vx / steps
        hook.y += hook.vy / steps
        tile = (math.floor(hook.x / tile_size), math.floor(hook.y / tile_size))
        if tilemap.is_solid(*tile):
            # Stay at the surface, in the open tile the hook came through.
            hook.x, hook.y = before
            hook.state = HookState.LATCHED
            hook.tile = tile
            return True
    hook.left -= speed
    if hook.left <= 0:
        hook.state = HookState.RETURNING
    return True


def pull(body: Body, hook: Hook, tile_size: int) -> bool:
    """Drag a body towards a latched hook, and let it fall slowly.

    Shared by the server and by clients predicting their own player, so it
    only depends on the body and the hook's position.

    Returns:
        bool: Whether the line held; `False` when the body is so far from the
        hook that it snapped.

    """
    cx, cy = body.center
    dx, dy = hook.x - cx, hook.y - cy
    dist = math.hypot(dx, dy)
    if dist > SNAP_TILES * tile_size:
        return False
    if dist <= ARRIVE:
        body.vx *= HANG_DAMPING
        body.vy *= HANG_DAMPING
        return True
    body.vx += dx / dist * PULL
    body.vy += dy / dist * PULL
    speed = math.hypot(body.vx, body.vy)
    if speed > PULL_SPEED:
        body.vx *= PULL_SPEED / speed
        body.vy *= PULL_SPEED / speed
    return True
