# Copyright (c) 2026 Schunche
"""A creature that was just hit shows a health bar for a few seconds."""

from __future__ import annotations

from types import SimpleNamespace

from sch5n.client.mob_bar import (
    BAR_HEIGHT,
    SHOW_SECONDS,
    MobBars,
    draw_mob_bars,
    draw_pet_marks,
)
from sch5n.game.mobs import KINDS, Mob

RATE = 20
DOT_SHAPES = 2
"""A dot is a ring and its middle."""


def make(name: str = "zombie") -> Mob:
    """Make a creature with full health.

    Returns:
        Mob: The creature.

    """
    return Mob(KINDS[name], (0, 0))


def test_no_bar_for_an_untouched_creature() -> None:
    """Nothing is shown until a creature is hit."""
    bars = MobBars()
    mobs = {1: make()}
    bars.tick(mobs, RATE)
    assert bars.bars(mobs) == []


def test_a_hit_shows_what_is_left_then_it_goes() -> None:
    """The share is measured against the most health seen."""
    bars = MobBars()
    mob = make()
    mobs = {1: mob}
    bars.tick(mobs, RATE)
    full = mob.health
    mob.health = full // 2
    mob.hurt = 1
    bars.tick(mobs, RATE)
    mob.hurt = 0
    (shown,) = bars.bars(mobs)
    assert shown[0] is mob
    assert shown[1] == mob.health / full
    for _ in range(SHOW_SECONDS * RATE):
        bars.tick(mobs, RATE)
    assert bars.bars(mobs) == []


def test_a_creature_that_left_loses_its_bar() -> None:
    """A bar does not outlive its creature."""
    bars = MobBars()
    mob = make()
    mob.hurt = 1
    bars.tick({1: mob}, RATE)
    bars.tick({}, RATE)
    assert bars.bars({}) == []


def test_bosses_use_the_boss_bar() -> None:
    """A boss gets none of its own."""
    bars = MobBars()
    boss = make("frost_warden")
    boss.hurt = 1
    mobs = {1: boss}
    bars.tick(mobs, RATE)
    assert bars.bars(mobs) == []


def test_a_pet_gets_a_dot_unless_it_has_a_bar() -> None:
    """A tamed adult is marked; a pup, a wild one, one with a bar is not."""
    drawn: list[object] = []
    batch = SimpleNamespace(shape=lambda *args, **_: drawn.append(args))
    pet, wild, pup, barred = (
        make("wolf"),
        make("wolf"),
        make("wolf"),
        make("wolf"),
    )
    pet.tamed = barred.tamed = pup.tamed = True
    pup.baby = 1
    mobs = {1: pet, 2: wild, 3: pup, 4: barred}
    draw_pet_marks(batch, mobs, [barred])  # type: ignore[arg-type]
    assert len(drawn) == DOT_SHAPES


def test_bars_grow_when_zoomed_out_to_stay_readable() -> None:
    """At half zoom a bar is twice as tall in the world: as big on screen."""
    heights: list[float] = []
    batch = SimpleNamespace(
        shape=lambda rect, *_args, **_: heights.append(rect[3])
    )
    zombie = make("zombie")
    draw_mob_bars(batch, [(zombie, 1.0, 1.0)], 1.0)  # type: ignore[arg-type]
    draw_mob_bars(batch, [(zombie, 1.0, 1.0)], 2.0)  # type: ignore[arg-type]
    draw_mob_bars(batch, [(zombie, 1.0, 1.0)], 0.5)  # type: ignore[arg-type]
    assert heights == [BAR_HEIGHT] * 4 + [BAR_HEIGHT * 2] * 2
