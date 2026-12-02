# Copyright (c) 2026 Schunche
"""Where the small, harmless creatures live, and when they come out.

Rabbits, birds and the farm animals come out on grass by day (see
`Game._spawn_animal`). The critters here fill in the rest of the world:
each kind has a few haunts, a ground block in some biomes at some time of
day, and at most a few of a kind live near each player.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class When(StrEnum):
    """Time of day a critter is about."""

    DAY = "day"
    NIGHT = "night"
    ANY = "any"


@dataclass(frozen=True, slots=True)
class Haunt:
    """A place and time where a kind of critter comes out."""

    kind: str
    """Name of the creature, as in `mobs.KINDS`."""
    floors: frozenset[str]
    """Blocks it comes out on."""
    biomes: frozenset[str] | None = None
    """Biomes it lives in; `None` means any."""
    when: When = When.DAY
    rain: bool = False
    """It only comes out while it rains."""
    shore: bool = False
    """It only comes out near water."""
    lift: tuple[int, int] = (0, 0)
    """Fewest and most tiles above the ground a flier comes out at."""
    weight: int = 1
    """How often it is picked, next to the other haunts of a place."""

    def fits(
        self,
        floor: str | None,
        biome: str | None,
        *,
        day: bool,
        rain: bool,
        shore: bool,
    ) -> bool:
        """Tell whether the critter comes out on this ground now.

        Returns:
            bool: True if the floor, biome, time and weather all suit it.

        """
        if floor not in self.floors:
            return False
        if self.biomes is not None and biome not in self.biomes:
            return False
        if self.when is When.DAY and not day:
            return False
        if self.when is When.NIGHT and day:
            return False
        if self.rain and not rain:
            return False
        return shore or not self.shore


GRASS = frozenset({"grass"})
HAUNTS = (
    Haunt("squirrel", GRASS, frozenset({"forest"}), weight=3),
    Haunt(
        "butterfly",
        frozenset({"grass", "jungle_grass"}),
        frozenset({"plains", "forest", "jungle"}),
        lift=(1, 3),
        weight=2,
    ),
    Haunt(
        "firefly",
        frozenset({"grass", "jungle_grass", "mud"}),
        frozenset({"plains", "forest", "jungle", "swamp"}),
        When.NIGHT,
        lift=(1, 3),
        weight=4,
    ),
    Haunt(
        "lizard",
        frozenset({"sand", "red_sand"}),
        frozenset({"desert", "badlands"}),
        weight=3,
    ),
    Haunt(
        "arctic_hare",
        frozenset({"snowy_grass", "snow"}),
        frozenset({"tundra", "mountains"}),
        weight=3,
    ),
    Haunt("crab", frozenset({"sand"}), when=When.ANY, shore=True, weight=6),
    Haunt("snail", frozenset({"mud"}), frozenset({"swamp"}), When.ANY),
    Haunt(
        "snail",
        GRASS,
        frozenset({"forest", "plains", "swamp"}),
        When.ANY,
        rain=True,
        weight=2,
    ),
)
"""Every haunt of every critter."""
CRITTERS = frozenset(haunt.kind for haunt in HAUNTS)
"""Names of the critters."""
NIGHT_ONLY = frozenset(
    haunt.kind
    for haunt in HAUNTS
    if all(h.when is When.NIGHT for h in HAUNTS if h.kind == haunt.kind)
)
"""Critters that only come out at night, and go away by day."""
DAY_ONLY = frozenset({"butterfly"})
"""Fliers of the day, which go away again at dusk; the walkers that live in
daylight are left where they are."""
SHORE_REACH = 4
"""Tiles to either side, and one up or down, in which water makes a shore."""
CRITTER_CHANCE = 0.5
"""Chance, each time, that a critter tries to come out near a player."""
CRITTERS_PER_KIND = 2
"""Most critters of one kind near a player; fireflies come in more."""
SWARM = {"firefly": 5, "crab": 3}
"""Kinds that live in bigger groups, with their most near a player."""
CRITTERS_PER_PLAYER = 7
"""Most critters of all kinds near a player."""
DAWN_LEAVE = 0.3
"""Chance, each time, that a night critter goes away by day (or a day
flier, once it is dark)."""


def choose(  # ruff: ignore[too-many-arguments]
    floor: str | None,
    biome: str | None,
    roll: float,
    *,
    day: bool,
    rain: bool = False,
    shore: bool = False,
) -> Haunt | None:
    """Pick the haunt of the critter that comes out on a tile, if any.

    Args:
        floor: Block the critter would stand on.
        biome: Biome of the column.
        roll: A random number from 0 to 1.
        day: Whether it is daytime.
        rain: Whether it rains.
        shore: Whether there is water close by.

    Returns:
        Haunt | None: The haunt chosen, by weight; `None` if none fits.

    """
    fitting = [
        haunt
        for haunt in HAUNTS
        if haunt.fits(floor, biome, day=day, rain=rain, shore=shore)
    ]
    total = sum(haunt.weight for haunt in fitting)
    point = roll * total
    for haunt in fitting:
        point -= haunt.weight
        if point < 0:
            return haunt
    return fitting[-1] if fitting else None


def most_near(kind: str) -> int:
    """Tell how many of a critter may live near one player.

    Returns:
        int: The cap for that kind.

    """
    return SWARM.get(kind, CRITTERS_PER_KIND)
