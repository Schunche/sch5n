# Copyright (c) 2026 Schunche
"""Status effects: timed boosts a player carries, like those of potions."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

POTION_SECONDS = 150
"""How long a potion's effect lasts."""
MAX_EFFECT_SECONDS = 3600
"""Longest `/effect` gives."""
MIN_POTION_GAIN = 5 * 60
"""Ticks (five seconds) a potion must add to the effect running to be
drunk: otherwise a second sip right after the first would waste it."""
MAX_STRENGTH = 4
"""Highest strength an effect can have."""
SECONDS_PER_MINUTE = 60
REGEN_EFFECT_SECONDS = 2.0
"""Seconds between points of health regeneration heals, at strength 1."""
SWIFT_BONUS = 0.4
"""Share of walking speed swiftness adds per point of strength."""
LEAP_BONUS = 0.25
"""Share of jump speed leaping adds per point of strength."""
FEATHER_FALL_SPEED = 2.0
"""Fastest a player falls with featherfall, in pixels per tick."""
STICKY_SLOW = 0.5
"""Share of walking speed sticky jelly leaves a player."""
STICKY_JUMP = 0.8
"""Share of jump speed sticky jelly leaves a player."""
NIGHT_VISION_DIM = 0.3
"""Share of the darkness left on a client's screen with night vision."""


class EffectKind(StrEnum):
    """What an effect does. The values are the names players type."""

    REGENERATION = "regeneration"
    """Heals over time."""
    SWIFTNESS = "swiftness"
    """Walks faster."""
    LEAPING = "leaping"
    """Jumps higher."""
    FEATHERFALL = "featherfall"
    """Falls slowly and without harm."""
    NIGHT_VISION = "night_vision"
    """Sees in the dark."""
    STICKY = "sticky"
    """Stuck in jelly: walks slowly and jumps low."""

    @property
    def label(self) -> str:
        """The name shown to players.

        Returns:
            str: Like `Night Vision`.

        """
        return self.value.replace("_", " ").title()


@dataclass(slots=True)
class Effect:
    """One effect on a player."""

    kind: EffectKind
    ticks: int
    """Ticks left."""
    strength: int = 1


def format_duration(seconds: int) -> str:
    """Write a time for the screen: `45s` below a minute, else `m:ss`.

    Returns:
        str: The text.

    """
    if seconds < SECONDS_PER_MINUTE:
        return f"{seconds}s"
    minutes, rest = divmod(seconds, SECONDS_PER_MINUTE)
    return f"{minutes}:{rest:02d}"


class StatusEffects:
    """The effects on one player, at most one of each kind."""

    def __init__(self) -> None:
        """Start with none."""
        self._active: dict[EffectKind, Effect] = {}

    def __iter__(self) -> Iterator[Effect]:
        """Go through the effects, the oldest first.

        Yields:
            Effect: Each active effect.

        """
        yield from self._active.values()

    def __len__(self) -> int:
        """Count the effects.

        Returns:
            int: How many are active.

        """
        return len(self._active)

    def has(self, kind: EffectKind) -> bool:
        """Tell whether an effect is on.

        Returns:
            bool: Whether `kind` is active.

        """
        return kind in self._active

    def strength(self, kind: EffectKind) -> int:
        """Find how strong an effect is.

        Returns:
            int: The strength, or zero when it is off.

        """
        effect = self._active.get(kind)
        return 0 if effect is None else effect.strength

    def ticks_left(self, kind: EffectKind) -> int:
        """Find how long an effect still lasts.

        Returns:
            int: Ticks left, zero when it is off.

        """
        effect = self._active.get(kind)
        return 0 if effect is None else effect.ticks

    def renews(
        self, kind: EffectKind, ticks: int, strength: int = 1, gain: int = 1
    ) -> bool:
        """Tell whether applying an effect would change anything.

        Returns:
            bool: True if `kind` is off, or the new one is stronger, or as
            strong and at least `gain` ticks longer than what is left of
            the old one.

        """
        strength = max(1, min(strength, MAX_STRENGTH))
        old = self._active.get(kind)
        return (
            old is None
            or strength > old.strength
            or (strength == old.strength and ticks >= old.ticks + gain)
        )

    def apply(
        self, kind: EffectKind, ticks: int, strength: int = 1, gain: int = 1
    ) -> bool:
        """Start an effect, or renew one.

        A stronger one replaces a weaker one. At equal strength the longer
        time stays, so drinking again refreshes it; a weaker one never
        replaces a stronger one that is still running.

        With a `gain`, an effect of equal strength that adds less time than
        that is left out too.

        Returns:
            bool: Whether it changed anything (`renews`).

        """
        if not self.renews(kind, ticks, strength, gain):
            return False
        strength = max(1, min(strength, MAX_STRENGTH))
        old = self._active.get(kind)
        if old is None or strength > old.strength:
            self._active[kind] = Effect(kind, ticks, strength)
        else:
            old.ticks = ticks
        return True

    def clear(self, kind: EffectKind | None = None) -> None:
        """Take off an effect, or all of them."""
        if kind is None:
            self._active.clear()
        else:
            self._active.pop(kind, None)

    def tick(self) -> None:
        """Run one tick down; effects that ran out are gone."""
        for kind, effect in list(self._active.items()):
            effect.ticks -= 1
            if effect.ticks <= 0:
                del self._active[kind]

    def replace(self, effects: Iterable[Effect]) -> None:
        """Take over exactly these effects, as a client does."""
        self._active = {
            effect.kind: Effect(effect.kind, effect.ticks, effect.strength)
            for effect in effects
        }

    def speed_factor(self) -> float:
        """How much faster than usual the player walks.

        Returns:
            float: One without swiftness or sticky jelly.

        """
        swift = 1.0 + SWIFT_BONUS * self.strength(EffectKind.SWIFTNESS)
        return swift * (STICKY_SLOW if self.has(EffectKind.STICKY) else 1.0)

    def jump_factor(self) -> float:
        """How much stronger than usual a jump is.

        Returns:
            float: One without leaping or sticky jelly.

        """
        leap = 1.0 + LEAP_BONUS * self.strength(EffectKind.LEAPING)
        return leap * (STICKY_JUMP if self.has(EffectKind.STICKY) else 1.0)
