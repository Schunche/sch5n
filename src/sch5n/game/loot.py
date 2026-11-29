# Copyright (c) 2026 Schunche
"""What buried treasure chests hold."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.inventory import Inventory, ItemStack

if TYPE_CHECKING:
    from sch5n.game.content import ItemRegistry

LOOT = (
    ("torch", 0.8, 2, 8),
    ("arrow", 0.6, 4, 14),
    ("copper_ingot", 0.6, 2, 6),
    ("iron_ingot", 0.55, 1, 5),
    ("silver_ingot", 0.3, 1, 3),
    ("gold_ingot", 0.35, 1, 3),
    ("cooked_fish", 0.4, 1, 3),
    ("baked_apple", 0.3, 1, 3),
    ("glow_crystal", 0.4, 1, 4),
    ("bucket", 0.15, 1, 1),
)
"""Item, chance it is in a chest, and the fewest and most of it."""
MASK = 0xFFFFFFFF


def fill_loot(
    chest: Inventory, items: ItemRegistry, seed: int, tile: tuple[int, int]
) -> None:
    """Put treasure into a chest; the same tile and seed give the same loot."""
    rng = np.random.default_rng([seed & MASK, tile[0] & MASK, tile[1] & MASK])
    for name, chance, low, high in LOOT:
        if rng.random() < chance:
            amount = int(rng.integers(low, high + 1))
            chest.add(ItemStack(items[name], amount))


def treasure(
    slots: int, items: ItemRegistry, seed: int, tile: tuple[int, int]
) -> Inventory:
    """Make a chest with its treasure.

    Returns:
        Inventory: A new chest of `slots` slots, filled.

    """
    chest = Inventory(slots)
    fill_loot(chest, items, seed, tile)
    return chest
