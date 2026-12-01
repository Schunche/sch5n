# Copyright (c) 2026 Schunche
"""Material traits of tools."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sch5n.game.content import Content

KINDS = ("pickaxe", "axe", "shovel", "lopper", "sword")


def test_every_ore_tier_has_a_trait_except_iron(content: Content) -> None:
    traits = content.items.traits
    assert set(traits) == {
        "copper", "tin", "lead", "silver", "tungsten", "gold", "platinum",
    }  # fmt: skip
    assert traits["silver"].undead_damage > 1
    assert traits["tungsten"].spare_chance > 0


def test_traits_shape_the_tool_numbers(content: Content) -> None:
    for kind in KINDS:
        spec = {t: content.items[f"{t}_{kind}"].spec for t in (
            "tin", "iron", "tungsten", "gold",
        )}  # fmt: skip
        assert spec["tin"].use_time < spec["iron"].use_time
        assert spec["gold"].uses < spec["iron"].uses < spec["tungsten"].uses
        assert spec["gold"].use_time < spec["iron"].use_time
    assert content.items["lead_sword"].spec.use_time > (
        content.items["iron_sword"].spec.use_time
    )
