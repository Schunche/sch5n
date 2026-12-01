# Copyright (c) 2026 Schunche
"""Material traits of tools."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sch5n.game.content import Content

KINDS = ("pickaxe", "axe", "shovel", "lopper", "sword")
TIERS = ("tin", "iron", "tungsten", "gold")


def _use_time(content: Content, name: str) -> int:
    """Read how long a tool takes to swing.

    Returns:
        int: The ticks between uses.

    """
    use_time = content.items[name].spec.use_time
    assert use_time is not None
    return use_time


def _uses(content: Content, name: str) -> int:
    """Read how many uses a tool has.

    Returns:
        int: Its durability.

    """
    uses = content.items[name].spec.uses
    assert uses is not None
    return uses


def test_every_ore_tier_has_a_trait_except_iron(content: Content) -> None:
    """Every ore tier but iron gives its tools a trait."""
    traits = content.items.traits
    assert set(traits) == {
        "copper", "tin", "lead", "silver", "tungsten", "gold", "platinum",
    }  # fmt: skip
    assert traits["silver"].undead_damage > 1
    assert traits["tungsten"].spare_chance > 0


def test_traits_shape_the_tool_numbers(content: Content) -> None:
    """A trait changes a tool's numbers in the direction it names."""
    for kind in KINDS:
        times = {t: _use_time(content, f"{t}_{kind}") for t in TIERS}
        uses = {t: _uses(content, f"{t}_{kind}") for t in TIERS}
        assert times["tin"] < times["iron"]
        assert uses["gold"] < uses["iron"] < uses["tungsten"]
        assert times["gold"] < times["iron"]
    assert _use_time(content, "lead_sword") > _use_time(content, "iron_sword")
