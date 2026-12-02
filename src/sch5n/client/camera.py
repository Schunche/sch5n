# Copyright (c) 2026 Schunche
"""The 2D camera: what part of the world is on screen."""

from __future__ import annotations

import math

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
        "_shake",
        "_zoom",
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
        self.lead_x = 0.0
        """How far ahead of the followed body the camera looks."""
        self._shake = (0.0, 0)
        """Strength and ticks left of a shake."""
        self._anchor_x = 0.0
        """Fraction of a world pixel the picture is moved sideways so the
        followed body, whose sprite is drawn on a whole world pixel, stays
        on whole screen pixels as the camera follows."""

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
        self._zoom = clamp(value, MIN_ZOOM, MAX_ZOOM)

    def top_left(self, screen: tuple[float, float]) -> tuple[float, float]:
        """World position at the top left corner of the screen.

        Moved sideways by the fraction `track` keeps the followed body on
        whole pixels with.

        Returns:
            tuple[float, float]: World position.

        """
        return (
            self.center_x + self._anchor_x - screen[0] / self._zoom / 2,
            self.center_y - screen[1] / self._zoom / 2,
        )

    def offset(self, screen: tuple[float, float]) -> tuple[float, float]:
        """Top left world position snapped to whole screen pixels.

        Returns:
            tuple[float, float]: Offset for rendering.

        """
        x, y = self.top_left(screen)
        shake_x, shake_y = self.shake
        x, y = x + shake_x, y + shake_y
        return (
            round(x * self._zoom) / self._zoom,
            round(y * self._zoom) / self._zoom,
        )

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
        self._anchor_x = round(point[0]) - point[0]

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
        """Start a short shake, `strength` world pixels at first."""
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
