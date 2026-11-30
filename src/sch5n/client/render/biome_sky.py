# Copyright (c) 2026 Schunche
"""Biome skies: the backdrop takes on the colors of the land beneath it.

The biome is read off the ground the camera looks at (the topmost solid
block of a few columns), so it works the same in single player and on a
server, and a stretch of land at a border tints the sky only in part. The
mix is eased over time, so the sky fades from one biome to the next.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sch5n.game.config import Color, SkyConfig

GROUND_BIOMES: dict[str, str] = {
    "grass": "plains",
    "jungle_grass": "jungle",
    "mud": "swamp",
    "sand": "desert",
    "red_sand": "badlands",
    "snow": "tundra",
    "snowy_grass": "tundra",
    "ice": "tundra",
    "stone": "mountains",
}
"""The biome that a surface block gives away."""


@dataclass(frozen=True, slots=True)
class SkyTint:
    """Daytime sky colors of a biome, from the horizon up."""

    horizon: Color
    middle: Color
    zenith: Color


PLAINS = "plains"
FOREST = "forest"
"""Grass thick with trees: there is no block for it, so the client reads it
off the trunks in view; it has its own scenery but no sky tint."""
FOREST_TRUNKS = (2.0, 5.0)
"""Trunks in view, standing on the ground, where woods start to show and
where the view is all forest."""
TINTS: dict[str, SkyTint] = {
    "jungle": SkyTint((176, 236, 200), (70, 176, 168), (26, 104, 120)),
    "swamp": SkyTint((190, 224, 200), (110, 176, 176), (60, 112, 140)),
    "desert": SkyTint((255, 192, 110), (140, 190, 238), (40, 100, 204)),
    "badlands": SkyTint((255, 150, 96), (150, 182, 232), (60, 100, 192)),
    "tundra": SkyTint((226, 238, 250), (170, 200, 232), (110, 140, 196)),
    "mountains": SkyTint((206, 220, 236), (132, 160, 200), (70, 98, 156)),
}
"""Daytime skies. Plains (and anything unknown) keep the world's own sky."""
PLANT_TINTS: dict[str, tuple[float, float, float]] = {
    "jungle": (0.78, 1.0, 0.72),
    "swamp": (0.72, 0.82, 0.6),
    "desert": (1.0, 0.92, 0.6),
    "badlands": (1.0, 0.86, 0.62),
    "tundra": (0.78, 0.92, 0.98),
    "mountains": (0.86, 0.96, 0.88),
}
"""What grass and leaves are multiplied by in each biome."""
TINT_STRENGTH = 0.4
"""Most a biome pulls the sky towards its own colors."""
MIN_SHARE = 0.3
"""Smallest share of the view a biome needs to tint the sky."""
FADE_SECONDS = 1.5
"""Time a sky takes to mostly settle on a new biome."""


def wood_share(trunks: int) -> float:
    """Tell how much of the grass in view is forest.

    Args:
        trunks: Tree trunks standing on the ground in view.

    Returns:
        float: 0 for a few trees, 1 for many, smooth in between.

    """
    low, high = FOREST_TRUNKS
    return min(max((trunks - low) / (high - low), 0.0), 1.0)


def biome_weights(ground: list[str], woods: float = 0.0) -> dict[str, float]:
    """Turn the surface blocks of some columns into a share per biome.

    Args:
        ground: Names of the surface blocks.
        woods: How much of the plains in view are forest, from `wood_share`.

    Returns:
        dict[str, float]: Biome name to its share; the shares sum to 1,
        or the result is empty for no known ground.

    """
    counts: dict[str, float] = {}
    for block in ground:
        biome = GROUND_BIOMES.get(block)
        if biome is not None:
            counts[biome] = counts.get(biome, 0.0) + 1.0
    total = sum(counts.values())
    if not total:
        return {}
    # A stray patch (a beach, a rock) does not make a biome.
    kept = {n: c for n, c in counts.items() if c / total >= MIN_SHARE}
    if not kept:
        kept = counts
    whole = sum(kept.values())
    shares = {name: count / whole for name, count in kept.items()}
    if PLAINS in shares and woods > 0.0:
        shares[FOREST] = shares[PLAINS] * woods
        shares[PLAINS] *= 1.0 - woods
    return shares


DRY_BIOMES = frozenset({"desert", "badlands"})
"""Biomes where rain does not fall."""


def dryness(weights: Mapping[str, float]) -> float:
    """Tell how dry the land in view is.

    Returns:
        float: 0 in wet land, 1 when only desert or badlands are in view.

    """
    return min(1.0, sum(weights.get(name, 0.0) for name in DRY_BIOMES))


def plant_tint(weights: Mapping[str, float]) -> tuple[float, float, float]:
    """Blend the grass and leaf colours of the biomes in view.

    Returns:
        tuple[float, float, float]: A red, green and blue multiplier;
        white in plains.

    """
    red = green = blue = 1.0
    for name, weight in weights.items():
        tint = PLANT_TINTS.get(name)
        if tint is None or weight <= 0.0:
            continue
        red += weight * (tint[0] - 1.0)
        green += weight * (tint[1] - 1.0)
        blue += weight * (tint[2] - 1.0)
    return (red, green, blue)


def _mix(a: Color, b: Color, t: float) -> Color:
    r, g, b_ = (
        round(x + (y - x) * t) for x, y in zip(a[:3], b[:3], strict=True)
    )
    return (r, g, b_)


def tint_sky(sky: SkyConfig, weights: Mapping[str, float]) -> SkyConfig:
    """Colour a daytime sky for a mix of biomes.

    Returns:
        SkyConfig: `sky` with its three colors pulled towards each
        biome's by its weight; unchanged for plains.

    """
    horizon, middle, zenith = sky.horizon, sky.middle, sky.zenith
    for name, weight in weights.items():
        tint = TINTS.get(name)
        if tint is None or weight <= 0.0:
            continue
        pull = weight * TINT_STRENGTH
        horizon = _mix(horizon, tint.horizon, pull)
        middle = _mix(middle, tint.middle, pull)
        zenith = _mix(zenith, tint.zenith, pull)
    if (horizon, middle, zenith) == (sky.horizon, sky.middle, sky.zenith):
        return sky
    return sky.model_copy(
        update={"horizon": horizon, "middle": middle, "zenith": zenith}
    )


class BiomeSky:
    """The eased mix of biomes the sky is tinted with.

    Both the mix and whether there is land to read it from (not floating
    islands, as behind the menus) change gradually, so moving the camera
    never makes the sky jump.
    """

    def __init__(self) -> None:
        """Start on plains, with no tint."""
        self.weights: dict[str, float] = {}
        self.land = 0.0
        """How much the sky is tinted at all, 0 to 1."""

    def update(
        self, target: Mapping[str, float], seconds: float, *, land: bool = True
    ) -> None:
        """Ease the mix towards `target`.

        Args:
            target: Share per biome the camera looks at now; empty keeps
                the current mix.
            seconds: Time since the last update.
            land: Whether the camera looks at land; if not, the tint fades.

        """
        speed = min(1.0, seconds / FADE_SECONDS)
        self.land += ((1.0 if land else 0.0) - self.land) * speed
        if not target:
            return
        merged = {}
        for name in self.weights.keys() | target.keys():
            now = self.weights.get(name, 0.0)
            goal = target.get(name, 0.0)
            value = now + (goal - now) * speed
            if value > 0.001:  # ruff: ignore[magic-value-comparison]
                merged[name] = value
        self.weights = merged

    def tint(self) -> dict[str, float]:
        """Return the mix to tint the sky with: the weights, faded by the land.

        Returns:
            dict[str, float]: Share per biome, smaller where land is thin.

        """
        return {
            name: share * self.land for name, share in self.weights.items()
        }
