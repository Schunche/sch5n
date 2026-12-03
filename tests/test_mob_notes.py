# Copyright (c) 2026 Schunche
"""A pet told to stay or follow is said so, near the player only."""

from __future__ import annotations

from sch5n.client.mob_notes import PetNotes
from sch5n.game.mobs import KINDS, Mob

TILE = 32


def wolf(x: float = 0.0, *, tamed: bool = True, sitting: bool = False) -> Mob:
    """Make a wolf.

    Returns:
        Mob: The wolf.

    """
    mob = Mob(KINDS["wolf"], (x, 0))
    mob.tamed, mob.sitting = tamed, sitting
    return mob


def test_sitting_down_and_getting_up_are_told() -> None:
    """Each change of mind gets a sentence, a steady pet none."""
    notes = PetNotes()
    at = (0.0, 0.0)
    assert notes.tick({1: wolf()}, at, TILE) is None
    assert notes.tick({1: wolf()}, at, TILE) is None
    assert (
        notes.tick({1: wolf(sitting=True)}, at, TILE) == "The wolf stays here"
    )
    assert notes.tick({1: wolf(sitting=True)}, at, TILE) is None
    assert notes.tick({1: wolf()}, at, TILE) == "The wolf follows you again"


def test_a_far_pet_or_a_wild_wolf_is_not_told() -> None:
    """Only a tamed wolf within a few tiles counts."""
    notes = PetNotes()
    at = (0.0, 0.0)
    notes.tick({1: wolf(500 * TILE), 2: wolf(tamed=False)}, at, TILE)
    mobs = {
        1: wolf(500 * TILE, sitting=True),
        2: wolf(tamed=False, sitting=True),
    }
    assert notes.tick(mobs, at, TILE) is None
