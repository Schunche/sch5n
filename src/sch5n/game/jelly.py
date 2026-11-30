# Copyright (c) 2026 Schunche
"""Sticky jelly the Slime Baron leaves behind: puddles that slow players."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sch5n.game.physics import Body

PUDDLE_WIDTH = 48
"""Pixels across a puddle; matches its picture."""
PUDDLE_REACH = 12
"""Pixels above a puddle's top at which feet are still stuck in it."""
PUDDLE_TICKS = 600
"""How long a puddle lasts."""
PUDDLE_FADE = 120
"""Ticks at the end of its life over which a puddle dries up."""
PUDDLE_LIMIT = 16
"""Most puddles in a world; the oldest dry up first."""
STICKY_TICKS = 120
"""How long the sticky effect lingers once a player leaves a puddle."""


@dataclass(slots=True)
class Puddle:
    """A puddle of jelly lying on the ground."""

    x: float
    """Middle of the puddle."""
    y: float
    """Height of the ground it lies on."""
    ticks: int = PUDDLE_TICKS
    """Ticks until it has dried up."""

    def sticks(self, body: Body) -> bool:
        """Tell whether a body stands in the puddle.

        Returns:
            bool: Whether the feet are over it, near enough to the ground.

        """
        feet = body.y + body.h
        return (
            abs(body.center[0] - self.x) < (PUDDLE_WIDTH + body.w) / 2
            and self.y - PUDDLE_REACH <= feet <= self.y + 1
        )
