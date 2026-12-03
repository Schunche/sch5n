# Copyright (c) 2026 Schunche
"""Saying that a tamed wolf was told to stay, or to follow again.

The click that does it comes with no word of its own: the wolf just sits
down (or gets up), a little smaller on the screen.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from sch5n.i18n import tr

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sch5n.game.mobs import Mob

NEAR_TILES = 6
"""Tiles within which a pet changing its mind is the player's doing."""


class PetNotes:
    """Watches tamed wolves for a change between staying and following."""

    def __init__(self) -> None:
        """Start with no pet seen."""
        self._sitting: dict[int, bool] = {}

    def tick(
        self,
        mobs: Mapping[int, Mob],
        player_at: tuple[float, float],
        tile_size: int,
    ) -> str | None:
        """Look at the pets once a tick.

        Returns:
            str | None: A sentence when a pet near the player has just sat
            down or got up.

        """
        before, self._sitting = (
            self._sitting,
            {mob_id: mob.sitting for mob_id, mob in mobs.items() if mob.tamed},
        )
        for mob_id, sitting in self._sitting.items():
            if mob_id not in before or before[mob_id] == sitting:
                continue
            mob = mobs[mob_id]
            if math.dist(mob.body.center, player_at) > NEAR_TILES * tile_size:
                continue
            return (
                tr("The wolf stays here")
                if sitting
                else tr("The wolf follows you again")
            )
        return None
