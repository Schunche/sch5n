# Copyright (c) 2026 Schunche
"""What lives in the water, and the weed that grows on its bed.

Lakes, rivers and seas get a few kinds of swimmer each, by how deep the
water is, the biome around it and whether it lies in the caves: shoals of
minnows, slow carp, crayfish on the bed, tadpoles in the shallows,
jellyfish in deep water and glowing fish in cave lakes, besides the plain
fish. At most a few live near each player.

Weed is scenery only: where it grows is worked out from the column and the
depth of the water, the same on every machine, so it needs no saving and
no world generation (see `weed_height`).
"""

from __future__ import annotations

from dataclasses import dataclass

FRESH = frozenset({"plains", "forest", "jungle", "swamp"})
"""Biomes with weedy, muddy lakes and ponds."""


@dataclass(frozen=True, slots=True)
class Pool:
    """Water where a kind of swimmer lives."""

    kind: str
    """Name of the creature, as in `mobs.KINDS`."""
    weight: int
    least: int = 1
    """Fewest rows of water over the bed it needs."""
    most: int = 99
    """Most rows of water over the bed it likes."""
    biomes: frozenset[str] | None = None
    """Biomes it lives in; `None` means any."""
    caves: bool = False
    """It lives in the water of the caves, and only there."""
    group: tuple[int, int] = (1, 1)
    """Fewest and most that come out together."""

    def fits(self, biome: str | None, depth: int, *, caves: bool) -> bool:
        """Tell whether it lives in this water.

        Returns:
            bool: True if the depth, biome and place suit it.

        """
        if caves != self.caves or not self.least <= depth <= self.most:
            return False
        return self.biomes is None or biome in self.biomes


POOLS = (
    Pool("fish", 4),
    Pool("minnow", 3, least=2, group=(3, 5)),
    Pool("carp", 2, least=3, biomes=FRESH),
    Pool("crayfish", 2, most=4, biomes=FRESH),
    Pool("tadpole", 3, most=2, biomes=FRESH, group=(2, 4)),
    Pool("jellyfish", 3, least=6, group=(1, 2)),
    Pool("glowfish", 4, caves=True, group=(1, 3)),
    Pool("fish", 1, caves=True),
)
"""Every kind of water and who lives there."""
SWIMMERS = frozenset(pool.kind for pool in POOLS)
"""Names of the creatures that live in the water."""
WATER_LIFE_PER_PLAYER = 9
"""Most swimmers near a player."""
SWIMMERS_PER_KIND = 5
"""Most swimmers of one kind near a player."""
DEEPEST = 12
"""Rows of water counted over the bed; deeper counts as this deep."""


def choose_swimmer(
    biome: str | None, depth: int, roll: float, *, caves: bool
) -> Pool | None:
    """Pick who comes out in water of a depth, by weight.

    Returns:
        Pool | None: The kind's pool, `None` if nothing lives there.

    """
    fitting = [pool for pool in POOLS if pool.fits(biome, depth, caves=caves)]
    point = roll * sum(pool.weight for pool in fitting)
    for pool in fitting:
        point -= pool.weight
        if point < 0:
            return pool
    return fitting[-1] if fitting else None


WEED_BEDS = frozenset({
    "sand",
    "red_sand",
    "dirt",
    "grass",
    "mud",
    "gravel",
    "stone",
})
"""Ground that weed grows on, under water."""
WEED_CHANCE = 0.4
"""Share of the columns of a water bed that carry weed."""
WEED_ROOM = 2
"""Rows of water a strand leaves free over its top."""
KELP_DEPTH = 6
"""Rows of water from which the weed is tall kelp."""
WEED_TALLEST = 3
KELP_TALLEST = 7
"""Most tiles a strand of weed and of kelp reaches up."""


def _mix(column: int) -> int:
    """Scramble a column number into 32 well spread bits.

    Returns:
        int: The bits.

    """
    bits = (column * 0x9E3779B1) & 0xFFFFFFFF
    bits ^= bits >> 15
    bits = (bits * 0x85EBCA77) & 0xFFFFFFFF
    return bits ^ (bits >> 13)


def weed_height(column: int, depth: int) -> tuple[int, bool]:
    """Tell how tall the weed on a water bed is, if any.

    Args:
        column: Column of the bed.
        depth: Rows of water over the bed.

    Returns:
        tuple[int, bool]: Tiles it reaches up (0 for none), and whether it
        is kelp rather than weed.

    """
    bits = _mix(column)
    if (bits & 0xFFFF) >= WEED_CHANCE * 0x10000 or depth <= WEED_ROOM:
        return 0, False
    kelp = depth >= KELP_DEPTH
    tallest = KELP_TALLEST if kelp else WEED_TALLEST
    room = min(tallest, depth - WEED_ROOM)
    return 1 + (bits >> 16) % room, kelp
