# Copyright (c) 2026 Schunche
"""Biomes: stretches of the world with their own ground and trees."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np


@dataclass(frozen=True, slots=True)
class Biome:
    """What a stretch of world is like."""

    name: str
    top: str
    """Block on the surface."""
    body: str
    """Block under the surface, as deep as `depth`."""
    depth: int
    """Rows of `body` under the surface, before the dirt."""
    trees: tuple[str, ...]
    """Woods that grow here, as in `plants.TREES`; none means bare."""
    tree_chance: float
    """Chance per column, spaced out by `TREE_GAP`, that a tree stands."""
    base: str | None = None
    """Block in the `BASE_ROWS` rows under the `body`, instead of dirt or
    stone."""


BIOMES = {
    "plains": Biome("plains", "grass", "dirt", 0, ("oak", "birch"), 0.35),
    "desert": Biome("desert", "sand", "sand", 6, (), 0.0, "sandstone"),
    "tundra": Biome("tundra", "snowy_grass", "dirt", 0, ("pine",), 0.3),
    "forest": Biome("forest", "grass", "dirt", 0, ("oak", "birch"), 0.95),
    "jungle": Biome("jungle", "jungle_grass", "dirt", 0, ("jungle",), 0.7),
    "swamp": Biome("swamp", "mud", "mud", 4, ("oak",), 0.3),
    "mountains": Biome("mountains", "stone", "stone", 8, ("pine",), 0.08),
    "badlands": Biome(
        "badlands", "red_sand", "red_sand", 3, (), 0.0, "terracotta"
    ),
}
"""Every biome by name."""
LEGACY_BIOMES = ("plains", "desert", "tundra")
"""The biomes worlds had before terrain version 2, in their old order."""
CLIMATE = {
    "tundra": 0,
    "mountains": 1,
    "forest": 2,
    "plains": 3,
    "swamp": 4,
    "jungle": 5,
    "badlands": 6,
    "desert": 7,
}
"""Cold to hot. Neighbors are never more than `CLIMATE_STEP` apart."""
CLIMATE_STEP = 4
SNOW_LINE = 22
"""Rows above the base level where mountains turn to snow."""
BASE_ROWS = 5
"""Rows of a biome's `base` block under its `body`."""
MIN_WIDTH, MAX_WIDTH = 50, 110
"""Narrowest and widest stretch of one biome, in tiles."""
TREE_GAP = 7
"""Fewest columns between two trees."""


def biome_bands(
    left: int,
    right: int,
    rng: np.random.Generator,
    home: int | None = None,
) -> list[tuple[int, int, Biome]]:
    """Cut a width of world into stretches of biomes.

    Neighbors differ, and the stretch with column `home` (the first one by
    default) is plains, where players start. A stretch next to plains that
    holds `home` joins them, so it may be wider than usual.

    Returns:
        list[tuple[int, int, Biome]]: Half-open `[start, end)` columns and
        the biome of each, left to right, without gaps.

    """
    names = list(LEGACY_BIOMES)
    home = left if home is None else min(max(home, left), right - 1)
    bands: list[tuple[int, int, Biome]] = []
    start, previous = left, None
    while start < right:
        width = int(rng.integers(MIN_WIDTH, MAX_WIDTH + 1))
        end = right if right - (start + width) < MIN_WIDTH else start + width
        if start <= home < end and previous == "plains":
            first, _, plains = bands.pop()
            bands.append((first, end, plains))
            start = end
            continue
        choices = [n for n in names if n != previous]
        if start <= home < end:
            choices = ["plains"]
        name = choices[int(rng.integers(len(choices)))]
        bands.append((start, end, BIOMES[name]))
        start, previous = end, name
    return bands
