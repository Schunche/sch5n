# Copyright (c) 2026 Schunche
"""Where a swung blade is, so a hit needs the blade to touch the target.

A sword swing has three styles that follow each other in a combo: an
overhead chop, an underhand rising cut and a stab. Each has an arc; the
blade is the line from the shoulder along the arc, and it damages what it
touches while the swing is in its active part. Server and clients use the
same functions, so the swing drawn is the swing that hits.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sch5n.math.rect import Rect

STYLES = ("overhead", "underhand", "stab")
"""Swing styles in combo order."""
STAB = 2
COMBO_SLACK = 14
"""Ticks after a swing ends in which the next one continues the combo."""
ACTIVE_FROM, ACTIVE_TO = 0.25, 0.9
"""Part of a swing, by progress, in which the blade hurts."""
REACH = 1.7
"""Blade length from the shoulder, in tiles."""
STAB_REACH = 2.1
"""How far a stab reaches at its longest, in tiles."""
WIDTH = 6.0
"""Blade thickness each side of its line, in pixels."""
SHOULDER = 0.3
"""Height of the shoulder as a share of the body."""
STAB_DAMAGE = 1.5
"""A stab hits this much harder than a slash."""
OVERHEAD_ARC = (-100.0, 55.0)
OVERHEAD_WRIST = (-90.0, -15.0)
UNDERHAND_ARC = (85.0, -80.0)
PARALLEL = 1e-9
"""Below this a segment counts as parallel to an edge."""
SAMPLES = 4
"""Blade positions tested between two ticks, so fast swings cannot skip."""


def _eased(progress: float) -> float:
    return 1 - (1 - min(max(progress, 0.0), 1.0)) ** 2


def next_style(previous: int, ticks_since: int, window: int) -> int:
    """Choose the style of a swing from the one before.

    Returns:
        int: Index into `STYLES`; the combo goes on if the last swing was
        recent (within `window` ticks), else it starts again.

    """
    if ticks_since > window:
        return 0
    return (previous + 1) % len(STYLES)


def blade_angle(style: int, progress: float) -> float:
    """Direction of the blade.

    Returns:
        float: Degrees clockwise from straight forward.

    """
    if style == STAB:
        return 0.0
    eased = _eased(progress)
    if style == 1:
        start, end = UNDERHAND_ARC
        return start + (end - start) * eased
    start, end = OVERHEAD_ARC
    wrist_start, wrist_end = OVERHEAD_WRIST
    return (
        start
        + (end - start) * eased
        + wrist_start
        + (wrist_end - wrist_start) * eased
    )


def blade_length(style: int, progress: float, tile_size: int) -> float:
    """Length of the blade, which a stab thrusts out and pulls back.

    Returns:
        float: Pixels from the shoulder.

    """
    if style == STAB:
        thrust = math.sin(math.pi * min(max(progress, 0.0), 1.0))
        return tile_size * (0.7 + (STAB_REACH - 0.7) * thrust)
    return tile_size * REACH


def damage_for(style: int, damage: int) -> int:
    """Scale an item's damage for the style.

    Returns:
        int: The damage, at least 1.

    """
    if style == STAB:
        return max(1, round(damage * STAB_DAMAGE))
    return max(1, damage)


def _segment_hits_rect(
    start: tuple[float, float],
    end: tuple[float, float],
    rect: Rect,
    pad: float,
) -> bool:
    """Test a line segment against a rectangle grown by `pad`.

    Returns:
        bool: True if the segment passes through it.

    """
    left, top = rect.x - pad, rect.y - pad
    right, bottom = rect.x + rect.w + pad, rect.y + rect.h + pad
    t0, t1 = 0.0, 1.0
    delta = (end[0] - start[0], end[1] - start[1])
    for d, low, high, origin in (
        (delta[0], left, right, start[0]),
        (delta[1], top, bottom, start[1]),
    ):
        if abs(d) < PARALLEL:
            if origin < low or origin > high:
                return False
            continue
        a, b = (low - origin) / d, (high - origin) / d
        if a > b:
            a, b = b, a
        t0, t1 = max(t0, a), min(t1, b)
        if t0 > t1:
            return False
    return True


def blade_touches(  # ruff: ignore[too-many-arguments]
    body: Rect,
    *,
    facing_left: bool,
    style: int,
    progress: tuple[float, float],
    tile_size: int,
    target: Rect,
) -> bool:
    """Whether the blade touched a target while the swing moved on.

    Args:
        body: The swinger's body.
        facing_left: Which way it swings.
        style: The swing style.
        progress: Where the swing was and is, 0 to 1.
        tile_size: Pixels per tile.
        target: The rectangle to touch.

    Returns:
        bool: True if any blade position in between touched it.

    """
    before, now = progress
    sign = -1.0 if facing_left else 1.0
    shoulder = (body.x + body.w / 2, body.y + body.h * SHOULDER)
    for step in range(SAMPLES + 1):
        at = before + (now - before) * step / SAMPLES
        if not ACTIVE_FROM <= at <= ACTIVE_TO:
            continue
        angle = math.radians(blade_angle(style, at))
        length = blade_length(style, at, tile_size)
        tip = (
            shoulder[0] + sign * math.cos(angle) * length,
            shoulder[1] + math.sin(angle) * length,
        )
        if _segment_hits_rect(shoulder, tip, target, WIDTH):
            return True
    return False
