# Copyright (c) 2026 Schunche
"""How hard the ordinary creatures hit, by gear, biome and depth.

Like `test_boss_balance` the numbers are worked out, not played. A blow goes
through the armor as the game does it (`soften`), so one point is the least
any blow takes; run `uv run python -m tests.test_mob_balance` for the table.
"""

from __future__ import annotations

import sys

import pytest

from sch5n.game.mobs import CONTACT_COOLDOWN, KINDS, SHOOT_EVERY, MobKind
from sch5n.game.vitals import MAX_HEALTH
from tests.test_boss_balance import soften

# Total defense of a full suit of each material.
SUITS = {"none": 0, "leather": 5, "copper": 6, "iron": 9, "silver": 10}
HOSTILE = [k for k in KINDS.values() if k.damage > 0 and not k.boss]
BIOMES = (
    "plains",
    "forest",
    "desert",
    "tundra",
    "badlands",
    "swamp",
    "jungle",
)
SURFACE_ROW, CAVE_ROW, DEEP_ROW = 20, 100, 160
"""Rows where the creatures of the surface, the caves and the deepest rock
spawn (the ground lies near row 16)."""
BIG_BLOW = 3
"""Damage from which leather armor makes a difference."""
HIT_SHARE = 0.2
"""Most of a player's health a single blow of an ordinary creature may take
from one without armor."""
BIOME_SPREAD = 1.5
"""Most that a biome's mix of creatures may hit harder than the plains' mix
on a player in leather."""


def hit(kind: MobKind, suit: str) -> int:
    """Work out the health a blow of a creature takes from a suit's wearer.

    Returns:
        int: Health lost, at least one.

    """
    return soften(kind.damage, SUITS[suit])


def seconds_between(kind: MobKind) -> float:
    """Work out the seconds between the blows of a creature on one player.

    Returns:
        float: The wait, in seconds, of a touch or of an arrow.

    """
    ticks = SHOOT_EVERY if kind.ranged else CONTACT_COOLDOWN
    return ticks / 60


def spawning(biome: str, row: int) -> list[MobKind]:
    """List what may spawn at a row of a biome, as `Game._pick_kind` does.

    Returns:
        list[MobKind]: The kinds with a weight there.

    """
    return [
        kind
        for kind in KINDS.values()
        if kind.weight and (not kind.deep or row >= kind.deep)
        if kind.lives_in(biome)
    ]


def mean_hit(biome: str, row: int, suit: str) -> float:
    """Work out the average blow of what spawns at a row of a biome.

    Returns:
        float: Health lost, weighted by how often each kind spawns.

    """
    kinds = spawning(biome, row)
    total = sum(kind.weight for kind in kinds)
    return sum(kind.weight * hit(kind, suit) for kind in kinds) / total


@pytest.mark.parametrize("kind", HOSTILE, ids=lambda kind: kind.name)
def test_no_ordinary_blow_takes_a_fifth_of_a_players_health(
    kind: MobKind,
) -> None:
    """Even without armor, a creature needs five blows or more."""
    assert kind.damage <= HIT_SHARE * MAX_HEALTH


@pytest.mark.parametrize("kind", HOSTILE, ids=lambda kind: kind.name)
def test_armor_always_helps_against_ordinary_creatures_at_first(
    kind: MobKind,
) -> None:
    """Leather takes something off every blow of three points or more."""
    if kind.damage >= BIG_BLOW:
        assert hit(kind, "leather") < hit(kind, "none")


def test_the_deepest_rock_is_not_safer_than_the_caves_above() -> None:
    """In iron armor the deepest rock bites harder than the caves above."""
    for biome in BIOMES:
        assert mean_hit(biome, DEEP_ROW, "iron") > mean_hit(
            biome, CAVE_ROW, "iron"
        )


def test_the_deepest_creature_still_hurts_in_iron_armor() -> None:
    """Magma slimes come with the silver gear and hit through iron."""
    deepest = [k for k in HOSTILE if k.deep]
    assert deepest
    for kind in deepest:
        assert hit(kind, "iron") > 1
        assert hit(kind, "silver") > 1 or kind.damage > MAX_HEALTH


@pytest.mark.parametrize("biome", BIOMES)
def test_no_biome_has_a_much_meaner_crowd_than_the_plains(biome: str) -> None:
    """The mix of creatures at the surface hits about as hard everywhere."""
    base = mean_hit("plains", SURFACE_ROW, "leather")
    assert mean_hit(biome, SURFACE_ROW, "leather") <= base * BIOME_SPREAD


@pytest.mark.parametrize("biome", BIOMES)
def test_every_biome_has_something_to_fight(biome: str) -> None:
    """Each biome spawns hostile creatures at every depth."""
    for row in (SURFACE_ROW, CAVE_ROW, DEEP_ROW):
        assert any(kind.hostile for kind in spawning(biome, row))


def main() -> None:
    """Print the blows of every creature by suit, and each biome's mix."""
    sys.stdout.write(f"{"kind":14}{"dmg":>4}  " + "  ".join(SUITS) + "\n")
    for kind in HOSTILE:
        blows = "  ".join(f"{hit(kind, suit):>{len(suit)}}" for suit in SUITS)
        sys.stdout.write(f"{kind.name:14}{kind.damage:>4}  {blows}\n")
    for biome in BIOMES:
        means = "  ".join(
            f"{mean_hit(biome, row, "leather"):.2f}"
            for row in (SURFACE_ROW, CAVE_ROW, DEEP_ROW)
        )
        sys.stdout.write(f"{biome:10} leather blow by depth: {means}\n")


if __name__ == "__main__":
    main()
