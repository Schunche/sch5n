# Copyright (c) 2026 Schunche
"""Pickup popups: the "+3 Dirt" lines that show what the player just got."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

POPUP_SECONDS = 2.2
"""How long a popup stays after the last of its items came in."""
FADE_SECONDS = 0.5
"""How long a popup takes to fade out at the end."""
MAX_POPUPS = 5
"""Most popups shown at once; the oldest make way."""


@dataclass(slots=True)
class Popup:
    """One line: an item and how many came in lately."""

    item: str
    amount: int
    age: int = 0
    """Ticks since the last of them came in."""


class PickupFeed:
    """Watches what the player holds and notes what was gained.

    Items of one kind that come in one after the other add up in one line.
    """

    def __init__(self, tick_rate: int) -> None:
        """Make an empty feed for a game running at `tick_rate`."""
        self._lifetime = round(POPUP_SECONDS * tick_rate)
        self._fade = max(1, round(FADE_SECONDS * tick_rate))
        self._seen: dict[str, int] | None = None
        self.popups: list[Popup] = []
        """Lines on show, oldest first."""

    def update(self, held: Mapping[str, int], *, moving: bool = False) -> None:
        """Compare what is held now with a tick ago.

        Args:
            held: Items by name and how many are carried in all.
            moving: Whether the player is shuffling items around (an open
                inventory), when more of one kind does not mean a pickup.

        """
        seen = self._seen
        self._seen = dict(held)
        if seen is None or moving:
            return
        for item, amount in held.items():
            gained = amount - seen.get(item, 0)
            if gained > 0:
                self._add(item, gained)

    def _add(self, item: str, amount: int) -> None:
        for popup in self.popups:
            if popup.item == item:
                popup.amount += amount
                popup.age = 0
                return
        self.popups.append(Popup(item, amount))
        del self.popups[:-MAX_POPUPS]

    def tick(self) -> None:
        """Let time pass; old popups go away."""
        for popup in self.popups:
            popup.age += 1
        self.popups = [p for p in self.popups if p.age < self._lifetime]

    def opacity(self, popup: Popup) -> float:
        """How visible a popup is, from 0 to 1.

        Returns:
            float: Full for most of its life, then fading out.

        """
        return max(0.0, min(1.0, (self._lifetime - popup.age) / self._fade))
