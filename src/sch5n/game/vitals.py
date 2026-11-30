# Copyright (c) 2026 Schunche
"""Health, hunger and status effects of a player."""

from __future__ import annotations

from dataclasses import dataclass, field

from sch5n.game.effects import REGEN_EFFECT_SECONDS, EffectKind, StatusEffects

MAX_HEALTH = 20
MAX_HUNGER = 20
HUNGER_SECONDS = 72
"""Seconds until a well fed player loses one point of hunger."""
REGEN_SECONDS = 4
"""Seconds between points of health regained while well fed."""
STARVE_SECONDS = 6
"""Seconds between points of health lost while starving."""
WELL_FED = 14
"""Hunger from which health comes back."""


@dataclass(slots=True)
class Vitals:
    """What keeps a player going. Admins need no food and cannot be hurt."""

    health: int = MAX_HEALTH
    hunger: int = MAX_HUNGER
    _hunger_ticks: float = 0.0
    _health_ticks: int = 0
    effects: StatusEffects = field(default_factory=StatusEffects)
    """Potion effects and the like; they run down in `tick`."""
    _mend_ticks: int = 0

    def eat(self, food: int) -> bool:
        """Eat something worth `food` points.

        Returns:
            bool: Whether it was eaten; a full player does not eat.

        """
        if food <= 0 or self.hunger >= MAX_HUNGER:
            return False
        self.hunger = min(MAX_HUNGER, self.hunger + food)
        return True

    def exert(self, ticks: int) -> None:
        """Get hungrier sooner, as by running: count extra ticks."""
        self._hunger_ticks += ticks

    def restore(self) -> None:
        """Bring health and hunger back to the top, like after dying.

        Dying takes the effects away too.
        """
        self._refill()
        self.effects.clear()

    def _refill(self) -> None:
        self.health = MAX_HEALTH
        self.hunger = MAX_HUNGER
        self._hunger_ticks = self._health_ticks = 0

    def _regenerate(self, tick_rate: int) -> None:
        """Heal a point every so often while regeneration lasts."""
        strength = self.effects.strength(EffectKind.REGENERATION)
        if not strength:
            self._mend_ticks = 0
            return
        self._mend_ticks += 1
        every = max(1, round(REGEN_EFFECT_SECONDS * tick_rate / strength))
        if self._mend_ticks >= every:
            self._mend_ticks = 0
            self.health = min(MAX_HEALTH, self.health + 1)

    def tick(
        self,
        tick_rate: int,
        *,
        immune: bool = False,
        hunger_rate: float = 1.0,
        starves: bool = True,
    ) -> bool:
        """Advance one tick.

        `hunger_rate` is how fast hunger comes compared with the normal
        game; with `starves` false an empty stomach costs no health.

        Returns:
            bool: Whether the player died of hunger.

        """
        self._regenerate(tick_rate)
        self.effects.tick()
        if immune:
            self._refill()
            return False
        self._hunger_ticks += hunger_rate
        if self._hunger_ticks >= HUNGER_SECONDS * tick_rate:
            self._hunger_ticks = 0
            self.hunger = max(0, self.hunger - 1)
        self._health_ticks += 1
        if self.hunger == 0:
            if self._health_ticks >= STARVE_SECONDS * tick_rate:
                self._health_ticks = 0
                self.health -= 1 if starves else 0
        elif self.hunger >= WELL_FED and self.health < MAX_HEALTH:
            if self._health_ticks >= REGEN_SECONDS * tick_rate:
                self._health_ticks = 0
                self.health += 1
        else:
            self._health_ticks = 0
        return self.health <= 0
