# Copyright (c) 2026 Schunche
"""The boss bar names the boss that is there, and measures its own health."""

from __future__ import annotations

import pytest

from sch5n.client.boss_bar import boss_bar, family_of
from sch5n.game.mobs import KINDS, Mob


def boss(name: str, x: float = 0.0) -> Mob:
    """Make a boss with full health at a place.

    Returns:
        Mob: The boss.

    """
    return Mob(KINDS[name], (x, 0))


def test_heirs_count_as_their_boss() -> None:
    """A baronet is part of the Slime Baron, any other boss is its own."""
    assert family_of("slime_baronet") == "slime_baron"
    assert family_of("slime_baron") == "slime_baron"
    assert family_of("frost_warden") == "frost_warden"


def test_no_boss_no_bar() -> None:
    """Nothing is shown without a boss."""
    assert boss_bar([], (0, 0), 1.0) is None


@pytest.mark.parametrize(
    "name",
    [n for n, kind in KINDS.items() if kind.boss and n != "slime_baronet"],
)
def test_every_boss_has_a_full_bar_at_full_health(name: str) -> None:
    """The bar is about that boss, measured against its own health."""
    assert boss_bar([boss(name)], (0, 0), 1.0) == (name, 1.0)
    hurt = boss(name)
    hurt.health = hurt.kind.health // 2
    kind, share = boss_bar([hurt], (0, 0), 1.0) or ("", 0.0)
    assert kind == name
    assert share == pytest.approx(0.5, abs=0.01)


def test_heirs_share_the_bar_of_the_baron() -> None:
    """The baronets' health adds up against the baron's whole health."""
    heirs = [boss("slime_baronet"), boss("slime_baronet")]
    kind, share = boss_bar(heirs, (0, 0), 1.0) or ("", 0.0)
    assert kind == "slime_baron"
    whole = KINDS["slime_baron"].health
    assert share == pytest.approx(2 * KINDS["slime_baronet"].health / whole)


def test_the_closest_of_several_bosses_gets_the_bar() -> None:
    """With two bosses about, the bar is of the one nearer the player."""
    far, near = boss("slime_baron", 900), boss("frost_warden", 100)
    assert (boss_bar([far, near], (0, 0), 1.0) or ("",))[0] == "frost_warden"
    assert (boss_bar([far, near], (1000, 0), 1.0) or ("",))[0] == "slime_baron"


def test_the_difficulty_scales_the_whole_bar() -> None:
    """A boss with more health under a harder difficulty is full at that."""
    tough = boss("frost_warden")
    tough.health = tough.kind.health * 2
    assert boss_bar([tough], (0, 0), 2.0) == ("frost_warden", 1.0)
