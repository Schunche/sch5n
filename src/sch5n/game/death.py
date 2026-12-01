# Copyright (c) 2026 Schunche
"""Word of what died, for clients to show it going.

The game takes a creature out, or sends a player back to spawn, the very
tick it dies: collisions, loot and the creatures' minds never wait for a
show. Each death is noted here as well, so the server can tell the clients
near it, and they play a short animation there on their own.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sch5n.game.mobs import Mob
    from sch5n.game.player import Player

PLAYER = "player"
"""`Death.kind` of a player."""
MAX_DEATHS = 64
"""Most deaths kept for the server to send; older ones are let go."""


@dataclass(frozen=True, slots=True)
class Death:
    """Something that died, and where. World pixels."""

    kind: str
    """Kind of creature, or `PLAYER`."""
    x: float
    """Left of its body."""
    y: float
    """Top of its body."""
    w: float
    h: float
    facing_left: bool = False
    baby: bool = False
    mob: int | None = None
    """Id of the creature that died."""
    player: int | None = None
    """Id of the player that died."""
    seen: Mob | None = field(default=None, compare=False, repr=False)
    """The creature as a client last saw it, for the frame it fell in."""

    @property
    def center(self) -> tuple[float, float]:
        """Middle of the body."""
        return (self.x + self.w / 2, self.y + self.h / 2)

    @classmethod
    def of_mob(cls, mob_id: int, mob: Mob) -> Death:
        """Note the death of a creature.

        Returns:
            Death: Where its body was.

        """
        body = mob.body
        return cls(
            mob.kind.name,
            body.x,
            body.y,
            body.w,
            body.h,
            facing_left=mob.facing_left,
            baby=mob.baby > 0,
            mob=mob_id,
        )

    @classmethod
    def of_player(cls, player_id: int, player: Player) -> Death:
        """Note the death of a player, before it is sent back to spawn.

        Returns:
            Death: Where its body was.

        """
        body = player.body
        return cls(
            PLAYER,
            body.x,
            body.y,
            body.w,
            body.h,
            facing_left=player.facing_left,
            player=player_id,
        )


def note(deaths: list[Death], death: Death) -> None:
    """Add a death to those not sent yet, letting the oldest go if many."""
    deaths.append(death)
    del deaths[:-MAX_DEATHS]
