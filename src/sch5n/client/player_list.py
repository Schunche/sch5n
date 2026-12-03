# Copyright (c) 2026 Schunche
"""What the player list (hold P) says about each player."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sch5n.i18n import tr

if TYPE_CHECKING:
    from collections.abc import Callable

    from sch5n.net.client import ClientWorld

HOST_MARK = "host"
"""Shown next to the name of the player who hosts the game."""
YOU_MARK = "you"
"""Shown next to the name of the player who is looking at the list."""
NO_PING = "..."
"""Shown until a player's round trip is known."""


@dataclass(frozen=True, slots=True)
class PlayerRow:
    """One line of the player list."""

    name: str
    """The name shown: the viewer's Steam nickname for the player, if any."""
    host: bool
    """Whether this player hosts the game."""
    place: str
    """The biome and whether the player is in a cave or on the surface."""
    ping: str
    """Round trip, as text."""
    real_name: str = ""
    """The player's own name, which gives their colour; empty when it is
    `name`."""
    you: bool = False
    """Whether this player is the one looking at the list."""

    @property
    def color_name(self) -> str:
        """The name the player's colour comes from."""
        return self.real_name or self.name


def place_text(biome: str, *, cave: bool) -> str:
    """Say where a player is.

    Returns:
        str: For example "Forest, surface" or "Cave" in a world without
        biomes.

    """
    depth = tr("cave") if cave else tr("surface")
    if not biome:
        return depth.capitalize()
    name = tr(biome.replace("_", " ").title())
    return tr("{biome}, {depth}", biome=name, depth=depth)


def player_rows(
    world: ClientWorld, shown: Callable[[str], str] = str
) -> list[PlayerRow]:
    """Describe who is playing.

    `shown` gives the name shown for a player (a nickname).

    Returns:
        list[PlayerRow]: This player first, then the others by name.

    """
    ordered = sorted(
        world.players.items(),
        key=lambda entry: (entry[0] != world.local_id, entry[1].name),
    )
    rows: list[PlayerRow] = []
    for player_id, player in ordered:
        ping = world.roster.pings.get(player_id)
        biome, cave = world.roster.places.get(player_id, ("", False))
        rows.append(
            PlayerRow(
                shown(player.name),
                player_id in world.roster.hosts,
                place_text(biome, cave=cave),
                NO_PING if ping is None else tr("{ping} ms", ping=ping),
                player.name,
                player_id == world.local_id,
            )
        )
    return rows
