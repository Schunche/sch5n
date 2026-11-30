# Copyright (c) 2026 Schunche
"""Short tips for new players, each shown once while it is useful."""

from __future__ import annotations

from dataclasses import dataclass

SHOW_SECONDS = 8
"""How long a tip stays on screen."""
BASICS_SECONDS = 20
"""The controls tip is only useful in this first stretch of play."""
AIM_SECONDS = 20
"""The smart cursor tip follows the controls tip for this long."""


@dataclass(frozen=True, slots=True)
class Situation:
    """What the tips depend on."""

    seconds_played: float
    night: bool
    deaths: int
    armed: bool
    """Whether the player carries a sword."""
    empty: bool = False
    """Whether the inventory is empty, like at the start of a new world."""
    hungry: bool = False
    """Whether hunger is so low that sprinting no longer works."""
    walled: bool = False
    """Whether the player is pressed against a wall in the air with no way
    to grip it."""


@dataclass(frozen=True, slots=True)
class _Tip:
    key: str
    text: str


BASICS = _Tip(
    "basics",
    "A and D move, Space jumps. Left click mines, right click places.",
)
NIGHT = _Tip(
    "night",
    "Night: creatures come out. Craft a sword, or wall yourself in.",
)
HUNGRY = _Tip(
    "hungry",
    "You are hungry and cannot sprint. Eat bread, meat, fish or fruit.",
)
START = _Tip(
    "start",
    "Punch leaves for sticks. 4 sticks make planks; planks make a bench.",
)
CLAWS = _Tip(
    "claws",
    "Walls give no grip. Climbing claws let you slide down and jump off.",
)
AIM = _Tip(
    "aim",
    "Hold Ctrl to aim at the closest block towards the mouse.",
)
RESPAWN = _Tip(
    "respawn",
    "You came back at spawn. Sleep in a bed to set a new home.",
)


def pick(situation: Situation) -> _Tip | None:
    """Choose the tip that fits now, most urgent first.

    Returns:
        _Tip | None: A tip, or `None` if nothing is worth saying.

    """
    early = situation.seconds_played < BASICS_SECONDS
    aiming = situation.seconds_played < BASICS_SECONDS + AIM_SECONDS
    ordered = (
        (bool(situation.deaths), RESPAWN),
        (situation.night and not situation.armed, NIGHT),
        (situation.hungry, HUNGRY),
        (situation.walled, CLAWS),
        (
            situation.empty and situation.seconds_played >= BASICS_SECONDS / 2,
            START,
        ),
        (early, BASICS),
        (aiming, AIM),
    )
    return next((tip for when, tip in ordered if when), None)


class Hints:
    """Shows one tip at a time, each only once."""

    def __init__(self, tick_rate: int) -> None:
        """Start with nothing shown."""
        self.tick_rate = tick_rate
        self.shown: set[str] = set()
        self.text = ""
        self.left = 0
        """Ticks the current tip stays."""

    def tick(self, situation: Situation) -> None:
        """Advance one tick, starting a new tip when the last is done."""
        if self.left:
            self.left -= 1
            if not self.left:
                self.text = ""
            return
        tip = pick(situation)
        if tip is not None and tip.key not in self.shown:
            self.shown.add(tip.key)
            self.text = tip.text
            self.left = SHOW_SECONDS * self.tick_rate
