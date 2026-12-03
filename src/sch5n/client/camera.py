# Copyright (c) 2026 Schunche
"""The 2D camera: what part of the world is on screen."""

from __future__ import annotations

import math
from typing import NamedTuple

from sch5n.game.config import ShakeLevel
from sch5n.math.rect import Rect
from sch5n.math.scalar import clamp

MIN_ZOOM = 0.25
MAX_ZOOM = 4.0
LOOK_AHEAD_TICKS = 20.0
"""Ticks of travel the camera looks ahead of a moving body."""
MAX_LEAD = 56.0
"""Furthest, in world pixels, the camera moves ahead of the body."""
LEAD_EASE = 0.04
"""Share of the way to the wanted lead the camera covers each tick."""
DEAD_ZONE_Y = 20.0
"""Pixels the body may rise or sink before the camera follows vertically, so
one block steps and small hops leave the view still."""
KEEP_IN_VIEW = 0.3
"""How far from the middle, as a share of the screen, a body may be before
the camera pulls it back harder (0.3 leaves a fifth of the screen at each
edge): a body falling at full speed outran the slow follow and left the
screen."""
PULL_BACK = 0.35
"""Share of the way past that limit the camera covers each tick."""
SHAKE_TICKS = 12
"""Ticks a shake lasts."""
SHAKE_SCALE = {
    ShakeLevel.OFF: 0.0,
    ShakeLevel.LOW: 0.5,
    ShakeLevel.NORMAL: 1.0,
    ShakeLevel.HIGH: 1.5,
}
"""How much of a shake the player's setting lets through."""
FLASH_SCALE = {
    ShakeLevel.OFF: 0.25,
    ShakeLevel.LOW: 0.6,
    ShakeLevel.NORMAL: 1.0,
    ShakeLevel.HIGH: 1.0,
}
"""How much of a flash over the whole screen (lightning, a hit) the same
setting lets through: never none for a hit, as the flash also says "you are
hurt". Lightning, which says nothing, is left out when off."""
ZOOM_EASE = 0.3
"""Share of the way, in the ratio of the zooms, a zoom covers each tick
towards the step it was sent to."""
ZOOM_SETTLED = 0.01
"""How close, as a ratio, a zoom is when it lands on its step."""
QUAKE_REACH = 14.0
"""Tiles from a boss move within which the ground is felt."""
QUAKE_STRENGTH = 2.5
"""World pixels of a shake right at a boss's feet, before the setting."""


class Pose(NamedTuple):
    """Where a camera was at the end of a tick, for drawing between ticks."""

    center_x: float
    center_y: float
    point_x: float
    """Sideways position of the body the camera followed."""
    anchor_x: float
    zoom: float


def _lerp(a: float, b: float, alpha: float) -> float:
    return a + (b - a) * alpha


def blend(before: Pose, after: Pose, alpha: float, snap: float) -> Pose:
    """Find the pose `alpha` of the way from one tick's to the next.

    The body's own sideways fraction is worked out again for the point
    between, so the sprite, drawn on a whole pixel, and the picture are
    still moved together (`track`). A jump of more than `snap` pixels,
    a respawn or a teleport, is not smeared out.

    Returns:
        Pose: The pose to draw from.

    """
    if (
        abs(after.center_x - before.center_x) > snap
        or abs(after.center_y - before.center_y) > snap
        or abs(after.point_x - before.point_x) > snap
    ):
        return after
    point = before.point_x + (after.point_x - before.point_x) * alpha
    return Pose(
        before.center_x + (after.center_x - before.center_x) * alpha,
        before.center_y + (after.center_y - before.center_y) * alpha,
        point,
        round(point) - point,
        _lerp(before.zoom, after.zoom, alpha),
    )


def quake(weight: float, distance: float, tile_size: int) -> float:
    """Tell how hard a far off boss move shakes the picture.

    Fades to nothing over `QUAKE_REACH` tiles.

    Returns:
        float: World pixels of shake, before the player's setting.

    """
    reach = QUAKE_REACH * tile_size
    return QUAKE_STRENGTH * weight * max(0.0, 1.0 - distance / reach)


def _pulled(distance: float, reach: float) -> float:
    """Tell how far to pull in a body `distance` from the middle.

    Returns:
        float: Nothing within `reach`, else a share of the part beyond it.

    """
    beyond = abs(distance) - reach
    return math.copysign(beyond * PULL_BACK, distance) if beyond > 0 else 0.0


class Camera:
    """Maps world pixels to screen pixels.

    The camera remembers the world point in the middle of the screen, so
    resizing the window keeps that point in the middle. Everything that
    depends on the window size takes the screen size.
    """

    __slots__ = (
        "_anchor_x",
        "_goal",
        "_point_x",
        "_shake",
        "_zoom",
        "bottom",
        "center_x",
        "center_y",
        "lead_x",
    )

    def __init__(
        self, center: tuple[float, float] = (0.0, 0.0), zoom: float = 1.0
    ) -> None:
        """Create a camera looking at `center`."""
        self.center_x, self.center_y = center
        self._zoom = clamp(zoom, MIN_ZOOM, MAX_ZOOM)
        self._goal = self._zoom
        """The zoom being eased towards."""
        self.lead_x = 0.0
        """How far ahead of the followed body the camera looks."""
        self._shake = (0.0, 0)
        """Strength and ticks left of a shake."""
        self._anchor_x = 0.0
        """Fraction of a world pixel the picture is moved sideways so the
        followed body, whose sprite is drawn on a whole world pixel, stays
        on whole screen pixels as the camera follows."""
        self._point_x = self.center_x
        """Sideways position of the body followed last."""
        self.bottom: float | None = None
        """World y where the world ends: the picture never shows below it
        (a hard floor has no land under it, only the dark)."""

    @classmethod
    def showing_top_left(
        cls, point: tuple[float, float], screen: tuple[float, float]
    ) -> Camera:
        """Create a camera with `point` at the top left of the screen.

        Returns:
            Camera: The camera, at zoom 1.

        """
        return cls((point[0] + screen[0] / 2, point[1] + screen[1] / 2))

    @property
    def center(self) -> tuple[float, float]:
        """World position in the middle of the screen."""
        return (self.center_x, self.center_y)

    @property
    def zoom(self) -> float:
        """Scale factor, clamped to [MIN_ZOOM, MAX_ZOOM]."""
        return self._zoom

    @zoom.setter
    def zoom(self, value: float) -> None:
        self._zoom = self._goal = clamp(value, MIN_ZOOM, MAX_ZOOM)

    @property
    def zoom_goal(self) -> float:
        """The zoom the camera is on its way to, which is `zoom` at rest."""
        return self._goal

    def zoom_to(self, value: float) -> None:
        """Glide to a zoom over the next ticks (`ease_zoom`)."""
        self._goal = clamp(value, MIN_ZOOM, MAX_ZOOM)

    def ease_zoom(self) -> None:
        """Move one tick of the way to the zoom set by `zoom_to`.

        Evenly in the ratio, so zooming in and out feel the same, and the
        last step lands exactly on the goal: at rest every pixel of the art
        is a whole number of screen pixels again.
        """
        if self._zoom == self._goal:
            return
        ratio = self._goal / self._zoom
        if abs(ratio - 1.0) < ZOOM_SETTLED:
            self._zoom = self._goal
        else:
            self._zoom *= ratio**ZOOM_EASE

    def top_left(self, screen: tuple[float, float]) -> tuple[float, float]:
        """World position at the top left corner of the screen.

        Moved sideways by the fraction `track` keeps the followed body on
        whole pixels with.

        Returns:
            tuple[float, float]: World position.

        """
        top = self.center_y - screen[1] / self._zoom / 2
        if self.bottom is not None:
            top = min(top, self.bottom - screen[1] / self._zoom)
        return (
            self.center_x + self._anchor_x - screen[0] / self._zoom / 2,
            top,
        )

    def offset(
        self, screen: tuple[float, float], *, shaken: bool = True
    ) -> tuple[float, float]:
        """Top left world position snapped to whole screen pixels.

        Args:
            screen: Window size in pixels.
            shaken: Whether the shake going on moves the picture; without,
                this is where the picture rests, which is what the HUD
                keeps clear of the figure by.

        Returns:
            tuple[float, float]: Offset for rendering.

        """
        x, y = self.top_left(screen)
        if shaken:
            shake_x, shake_y = self.shake
            x, y = x + shake_x, y + shake_y
        shown = round(y * self._zoom)
        if self.bottom is not None:
            # Neither a shake nor the rounding shows a sliver of the dark.
            shown = min(
                shown, math.floor(self.bottom * self._zoom - screen[1])
            )
        return (round(x * self._zoom) / self._zoom, shown / self._zoom)

    def view(self, screen: tuple[float, float]) -> Rect:
        """Visible world area.

        Returns:
            Rect: In world pixels.

        """
        x, y = self.top_left(screen)
        return Rect(x, y, screen[0] / self._zoom, screen[1] / self._zoom)

    def screen_to_world(
        self, pos: tuple[float, float], screen: tuple[float, float]
    ) -> tuple[float, float]:
        """Convert a screen position to world pixels.

        Returns:
            tuple[float, float]: World position.

        """
        x, y = self.top_left(screen)
        return (x + pos[0] / self._zoom, y + pos[1] / self._zoom)

    def center_on(self, point: tuple[float, float]) -> None:
        """Put a world point in the middle of the screen immediately."""
        self.center_x, self.center_y = point
        self._point_x = point[0]
        self._anchor_x = round(point[0]) - point[0]

    @property
    def pose(self) -> Pose:
        """The place and sideways fraction the camera draws from."""
        return Pose(
            self.center_x,
            self.center_y,
            self._point_x,
            self._anchor_x,
            self._zoom,
        )

    @pose.setter
    def pose(self, pose: Pose) -> None:
        self.center_x, self.center_y = pose.center_x, pose.center_y
        self._point_x, self._anchor_x = pose.point_x, pose.anchor_x
        self._zoom = pose.zoom

    def follow(self, point: tuple[float, float], factor: float) -> None:
        """Move a `factor` fraction of the way towards centering `point`."""
        self.center_x += (point[0] - self.center_x) * factor
        self.center_y += (point[1] - self.center_y) * factor

    def track(
        self,
        point: tuple[float, float],
        speed_x: float,
        factor: float,
        screen: tuple[float, float] | None = None,
    ) -> None:
        """Follow a moving body, looking ahead of where it runs.

        The look-ahead eases in and out as the body speeds up and stops.
        Vertically the camera ignores small movements (`DEAD_ZONE_Y`).

        Sideways the picture is also moved by the fraction the body's middle
        is off a whole pixel (the sprite is drawn on one, see
        `PlayerRenderer.frame_corner`): body and camera both snap to the
        pixel grid, and apart they snapped on different ticks, so a runner
        shook a pixel to and fro against the background.

        With the `screen` size given, a body further from the middle than
        `KEEP_IN_VIEW` of it is pulled back in harder, smoothly: the slow
        follow alone leaves a body at terminal speed off the screen, most of
        all when zoomed in.
        """
        wanted = clamp(speed_x * LOOK_AHEAD_TICKS, -MAX_LEAD, MAX_LEAD)
        self.lead_x += (wanted - self.lead_x) * LEAD_EASE
        reach = (
            (math.inf, math.inf)
            if screen is None
            else (
                screen[0] / self._zoom * KEEP_IN_VIEW,
                screen[1] / self._zoom * KEEP_IN_VIEW,
            )
        )
        behind = point[0] + self.lead_x - self.center_x
        self.center_x += behind * factor + _pulled(behind, reach[0])
        off = point[1] - self.center_y
        over = off - clamp(off, -DEAD_ZONE_Y, DEAD_ZONE_Y)
        self.center_y += over * factor + _pulled(off, reach[1])
        self._point_x = point[0]
        self._anchor_x = round(point[0]) - point[0]

    @property
    def shake(self) -> tuple[float, float]:
        """Offset of the picture from the shake going on, in world pixels."""
        strength, left = self._shake
        if left <= 0:
            return (0.0, 0.0)
        fade = strength * left / SHAKE_TICKS
        sign = 1.0 if left % 2 else -1.0
        return (sign * fade, -sign * fade * 0.5)

    def kick(self, strength: float) -> None:
        """Start a short shake, `strength` world pixels at first.

        One that is going on and stronger than this is not cut short.
        """
        strength_now, left = self._shake
        if strength > 0 and (
            left <= 0 or strength >= strength_now * left / SHAKE_TICKS
        ):
            self._shake = (strength, SHAKE_TICKS)

    def settle(self) -> None:
        """Let a shake die down by one tick."""
        strength, left = self._shake
        if left > 0:
            self._shake = (strength, left - 1)

    def pan(self, dx: float, dy: float) -> None:
        """Move by world pixels."""
        self.center_x += dx
        self.center_y += dy

    def zoom_at(
        self,
        factor: float,
        pivot: tuple[float, float],
        screen: tuple[float, float],
    ) -> None:
        """Zoom while keeping the world point under screen `pivot` fixed."""
        before = self.screen_to_world(pivot, screen)
        self.zoom = self._zoom * factor
        after = self.screen_to_world(pivot, screen)
        self.pan(before[0] - after[0], before[1] - after[1])
