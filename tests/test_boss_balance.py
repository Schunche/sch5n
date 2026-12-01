# Copyright (c) 2026 Schunche
"""How hard each boss is for the gear a player is meant to bring.

The fights are worked out, not played: the time to kill a boss with a sword,
and the health a player in armor loses meanwhile from touches and missiles.
The shares below guess at an attentive player, so the numbers matter next to
each other. Run `uv run python -m tests.test_boss_balance` to see them.
"""

from __future__ import annotations

import sys
from itertools import pairwise
from typing import TYPE_CHECKING

import pytest

from sch5n.game.inventory import DEFENSE_PERCENT, MAX_DEFENSE_PERCENT
from sch5n.game.mobs import CAST_TICKS, CONTACT_COOLDOWN, KINDS
from sch5n.game.vitals import MAX_HEALTH

if TYPE_CHECKING:
    from sch5n.game.content import Content

TICKS = 60
"""Ticks in a second."""
LAND = 0.6
"""Share of the swings that land: the boss moves, and the player does too."""
TOUCH = 0.3
"""Share of the time the boss touches the player."""
HIT = 0.3
"""Share of a volley's missiles that hit an attentive player."""
INTENDED = {
    "slime_baron": ("copper_sword", "copper"),
    "frost_warden": ("iron_sword", "iron"),
    "dune_pharaoh": ("frost_blade", "silver"),
    "bog_hag": ("sun_blade", "tungsten"),
    "abyss_wyrm": ("bog_blade", "platinum"),
}
"""The gear a player is meant to bring to each boss: the blade from the
boss before it, and the armor of the ingot the summoning item asks for."""
WEAK_GEAR = ("stone_sword", "leather")
"""Gear of the early game, which must not win the later fights."""
PIECES = ("helmet", "chestplate", "leggings", "boots")
"""Names of the pieces of a suit of armor, beyond the material."""
LEATHER = {"helmet": "cap", "chestplate": "tunic", "leggings": "pants"}
"""Leather pieces that are not named like the rest."""
COST = (0.3, 1.6)
"""Share of a player's health the intended fight may cost, at the least and
at the most."""
RISE = 0.9
"""Each boss costs at least this much of what the one before it did."""


def soften(damage: int, defense: int) -> int:
    """Take the armor into account for a blow, as the game does.

    Returns:
        int: The damage that gets through, at least 1.

    """
    percent = min(defense * DEFENSE_PERCENT, MAX_DEFENSE_PERCENT)
    return max(1, round(damage * (100 - percent) / 100))


def armor_piece(material: str, part: str) -> str:
    """Name a piece of armor.

    Returns:
        str: The item name; leather is called differently.

    """
    if material == "leather":
        return f"leather_{LEATHER.get(part, part)}"
    return f"{material}_{part}"


def fight(
    kind_name: str, sword_name: str, armor: str, content: Content
) -> tuple[float, float]:
    """Work out a fight with a boss.

    Returns:
        tuple[float, float]: Seconds to kill it, and health the player loses.

    """
    kind = KINDS[kind_name]
    sword = content.items[sword_name].spec
    defense = sum(
        content.items[armor_piece(armor, part)].spec.defense for part in PIECES
    )
    hit = sword.damage
    trait = content.items.traits.get(sword.tier or "")
    if kind.undead and trait is not None:
        hit = round(hit * trait.undead_damage)
    seconds = kind.health / (hit * TICKS / sword.use_time * LAND)
    touch = soften(kind.damage, defense) * TICKS / CONTACT_COOLDOWN * TOUCH
    shots = 0.0
    if kind.shots:
        shots = (
            soften(kind.shot_damage, defense)
            * kind.shots
            * HIT
            * TICKS
            / (kind.shot_wait + CAST_TICKS)
        )
    return seconds, (touch + shots) * seconds


def cost(name: str, content: Content) -> float:
    """Work out the share of health the intended fight with a boss costs.

    Returns:
        float: Health lost over the player's health.

    """
    sword, armor = INTENDED[name]
    return fight(name, sword, armor, content)[1] / MAX_HEALTH


@pytest.mark.parametrize("name", INTENDED)
def test_the_intended_fight_is_hard_but_fair(
    content: Content, name: str
) -> None:
    """With the right gear a boss costs a good share of health, not all."""
    low, high = COST
    assert low <= cost(name, content) <= high


def test_later_bosses_are_not_easier_than_earlier_ones(
    content: Content,
) -> None:
    """The cost of the intended fights keeps rising along the ladder."""
    costs = [cost(name, content) for name in INTENDED]
    for before, after in pairwise(costs):
        assert after >= before * RISE


@pytest.mark.parametrize("name", list(INTENDED)[1:])
def test_early_gear_does_not_win_the_later_fights(
    content: Content, name: str
) -> None:
    """Stone and leather lose far more health than the player has."""
    sword, armor = WEAK_GEAR
    assert fight(name, sword, armor, content)[1] > 2 * MAX_HEALTH


def damage_rate(name: str, content: Content) -> float:
    """Work out the health a tool takes off a creature in a second.

    Returns:
        float: Damage over the use time, in a second of ticks.

    """
    spec = content.items[name].spec
    return spec.damage * TICKS / spec.use_time


SWORDS = ("wooden", "stone", "copper", "iron", "silver", "gold", "platinum")
"""Sword materials in the order of their damage rate. Lead (heavy), tin
(quick) and tungsten (lasting) trade rate for something else and sit between
their neighbours."""


def test_sword_tiers_rise_in_damage_rate(content: Content) -> None:
    """Each sword hurts more a second; gold stays below platinum."""
    rates = [damage_rate(f"{tier}_sword", content) for tier in SWORDS]
    for before, after in pairwise(rates):
        assert after > before
    for name in ("lead", "tin", "tungsten"):
        assert rates[1] < damage_rate(f"{name}_sword", content) < rates[-1]
    assert damage_rate("frost_blade", content) > rates[-1]


@pytest.mark.parametrize("kind", ["pickaxe", "axe", "shovel", "lopper"])
def test_a_gold_tool_is_no_weapon_next_to_its_sword(
    content: Content, kind: str
) -> None:
    """A fast gold pick or axe strikes less than the iron sword does."""
    assert damage_rate(f"gold_{kind}", content) < damage_rate(
        "iron_sword", content
    )


def main() -> None:
    """Print each boss's intended fight."""
    from sch5n.game.content import Content  # ruff: ignore[import-outside-top-level]
    from sch5n.utility import path  # ruff: ignore[import-outside-top-level]

    content = Content.load(path.DATA_DIR)
    for name, (sword, armor) in INTENDED.items():
        seconds, lost = fight(name, sword, armor, content)
        line = (
            f"{name:13} {sword:13} {armor:9} kill {seconds:5.1f}s  "
            f"lost {lost:5.1f} hp ({lost / MAX_HEALTH:4.0%} of health)\n"
        )
        sys.stdout.write(line)


if __name__ == "__main__":
    main()
