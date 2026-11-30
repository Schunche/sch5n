# Copyright (c) 2026 Schunche
"""Short tips for new players, each shown once while it is useful."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

SHOW_SECONDS = 8
"""How long a tip stays on screen."""
BASICS_SECONDS = 20
"""The controls tip is only useful in this first stretch of play."""
AIM_SECONDS = 20
"""The smart cursor tip follows the controls tip for this long."""


@dataclass(frozen=True, slots=True)
class Controls:
    """What the keys and buttons the tips talk about are called now."""

    left: str = "A"
    right: str = "D"
    jump: str = "Space"
    use: str = "Left click"
    place: str = "Right click"


def readable(label: str) -> str:
    """Write a binding's label the way a person would say it.

    Returns:
        str: `Left click` for `Mouse Left`; other labels stay as they are.

    """
    button = label.removeprefix("Mouse ")
    return f"{button} click" if button != label else label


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
    controls: Controls = Controls()
    """Names of the keys, for tips that mention them."""
    survival: bool = True
    """Whether the player can be hurt and goes hungry. Tips about night
    creatures and hunger do not apply when nothing can."""


@dataclass(frozen=True, slots=True)
class _Tip:
    key: str
    text: str


BASICS = _Tip(
    "basics",
    "{left} and {right} move, {jump} jumps. {use} mines, {place} places.",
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
    "Punch leaves for sticks, or chop a log. Planks make a bench, which makes"
    " workstations.",
)
CLAWS = _Tip(
    "claws",
    "Walls give no grip. Climbing claws let you slide down and jump off.",
)
AIM = _Tip(
    "aim",
    "Hold Ctrl for the smart cursor: it picks what your item works on.",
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
        (
            situation.survival and situation.night and not situation.armed,
            NIGHT,
        ),
        (situation.survival and situation.hungry, HUNGRY),
        (situation.walled, CLAWS),
        (
            situation.empty and situation.seconds_played >= BASICS_SECONDS / 2,
            START,
        ),
        (early, BASICS),
        (aiming, AIM),
    )
    return next((tip for when, tip in ordered if when), None)


def tip_text(tip: _Tip, controls: Controls = Controls()) -> str:
    """Write a tip with the names of the keys filled in.

    Returns:
        str: The tip as shown.

    """
    return tip.text.format_map(asdict(controls))


class Hints:
    """Shows one tip at a time, each only once.

    Tips that were shown before, in any game, are passed in and stay quiet.
    """

    def __init__(self, tick_rate: int, seen: Iterable[str] = ()) -> None:
        """Start with nothing shown, besides what `seen` names."""
        self.tick_rate = tick_rate
        self.shown: set[str] = set(seen)
        self.text = ""
        self.left = 0
        """Ticks the current tip stays."""

    def tick(self, situation: Situation) -> str | None:
        """Advance one tick, starting a new tip when the last is done.

        Returns:
            str | None: The key of a tip that starts now, if one does.

        """
        if self.left:
            self.left -= 1
            if not self.left:
                self.text = ""
            return None
        tip = pick(situation)
        if tip is None or tip.key in self.shown:
            return None
        self.shown.add(tip.key)
        self.text = tip_text(tip, situation.controls)
        self.left = SHOW_SECONDS * self.tick_rate
        return tip.key
