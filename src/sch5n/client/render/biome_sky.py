# Copyright (c) 2026 Schunche
"""Biome skies: the backdrop takes on the colors of the land beneath it.

The biome is read off the ground the camera looks at (the topmost solid
block of a few columns), so it works the same in single player and on a
server, and a stretch of land at a border tints the sky only in part. The
mix is eased over time, so the sky fades from one biome to the next.
"""

from __future__ import annotations

import math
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
TINTS: dict[str, SkyTint] = {
    "jungle": SkyTint((176, 236, 200), (70, 176, 168), (26, 104, 120)),
    "swamp": SkyTint((196, 214, 168), (128, 166, 132), (70, 102, 100)),
    "desert": SkyTint((252, 228, 176), (240, 190, 120), (150, 150, 190)),
    "badlands": SkyTint((255, 206, 160), (236, 140, 100), (140, 84, 120)),
    "tundra": SkyTint((226, 238, 250), (170, 200, 232), (110, 140, 196)),
    "mountains": SkyTint((206, 220, 236), (132, 160, 200), (70, 98, 156)),
}
"""Daytime skies. Plains (and anything unknown) keep the world's own sky."""
FADE_SECONDS = 1.5
"""Time a sky takes to mostly settle on a new biome."""


def biome_weights(ground: list[str]) -> dict[str, float]:
    """Turn the surface blocks of some columns into a share per biome.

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
    return {name: count / total for name, count in counts.items()}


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
        horizon = _mix(horizon, tint.horizon, weight)
        middle = _mix(middle, tint.middle, weight)
        zenith = _mix(zenith, tint.zenith, weight)
    if (horizon, middle, zenith) == (sky.horizon, sky.middle, sky.zenith):
        return sky
    return sky.model_copy(
        update={"horizon": horizon, "middle": middle, "zenith": zenith}
    )


class BiomeSky:
    """The eased mix of biomes the sky is tinted with."""

    def __init__(self) -> None:
        """Start on plains."""
        self.weights: dict[str, float] = {}

    def update(self, target: Mapping[str, float], seconds: float) -> None:
        """Ease the mix towards `target`.

        Args:
            target: Share per biome the camera looks at now; empty keeps
                the current mix.
            seconds: Time since the last update.

        """
        if not target:
            return
        speed = min(1.0, seconds / FADE_SECONDS * 2.0)
        merged = {}
        for name in self.weights.keys() | target.keys():
            now = self.weights.get(name, 0.0)
            goal = target.get(name, 0.0)
            value = now + (goal - now) * speed
            if value > 0.001:  # ruff: ignore[magic-value-comparison]
                merged[name] = value
        self.weights = merged


@dataclass(frozen=True, slots=True)
class Skyline:
    """The distant ridge of a biome, as a few stacked waves."""

    color: Color
    """Color of the ridge in daylight, before haze."""
    base: float
    """Height in pixels of its lowest parts."""
    waves: tuple[tuple[float, float], ...]
    """Wavelength in pixels and height of each wave."""
    cap: float | None = None
    """Flat top height for mesas, if any."""
    jagged: bool = False
    """Peaks come to a point."""


SKYLINES: dict[str, Skyline] = {
    "plains": Skyline((92, 142, 96), 30.0, ((520.0, 46.0), (190.0, 16.0))),
    "forest": Skyline(
        (52, 110, 70), 46.0, ((430.0, 40.0), (70.0, 14.0), (31.0, 8.0))
    ),
    "jungle": Skyline(
        (30, 100, 76), 70.0, ((380.0, 50.0), (60.0, 22.0), (23.0, 12.0))
    ),
    "swamp": Skyline((96, 124, 92), 14.0, ((640.0, 16.0), (90.0, 7.0))),
    "desert": Skyline((214, 176, 112), 22.0, ((700.0, 40.0), (260.0, 14.0))),
    "badlands": Skyline(
        (182, 98, 70), 40.0, ((560.0, 110.0), (210.0, 40.0)), cap=96.0
    ),
    "tundra": Skyline(
        (170, 190, 214), 34.0, ((600.0, 70.0), (240.0, 26.0)), jagged=True
    ),
    "mountains": Skyline(
        (112, 124, 150),
        90.0,
        ((760.0, 190.0), (310.0, 90.0), (120.0, 30.0)),
        jagged=True,
    ),
}
"""A ridge for each biome, seen far behind the land."""
HAZE = 0.45
"""How far the far ridge is pulled towards the sky's own color."""
RIDGE_PARALLAX = (0.12, 0.26)
"""How much the far and near ridges move with the camera."""
NIGHT_RIDGE: Color = (16, 22, 44)


def ridge_height(skyline: Skyline, x: float, phase: float = 0.0) -> float:
    """Height of a ridge at a horizontal position.

    Returns:
        float: Pixels above the ridge's foot, at least zero.

    """
    total = 0.0
    for index, (wavelength, amount) in enumerate(skyline.waves):
        wave = math.sin((x / wavelength + phase + index * 0.37) * math.tau)
        wave = 1.0 - abs(wave) if skyline.jagged else 0.5 + 0.5 * wave
        total += amount * wave
    height = skyline.base * 0.4 + total
    if skyline.cap is not None:
        height = min(height, skyline.base + skyline.cap)
    return max(0.0, height)


def mixed_ridge(
    weights: Mapping[str, float], x: float, phase: float = 0.0
) -> float:
    """Height of the ridge for a mix of biomes at a position.

    Returns:
        float: The weighted height; plains if the mix is empty.

    """
    if not weights:
        weights = {PLAINS: 1.0}
    return sum(
        share * ridge_height(SKYLINES[name], x, phase)
        for name, share in weights.items()
        if name in SKYLINES
    )


def ridge_color(
    weights: Mapping[str, float], sky_horizon: Color, light: float, layer: int
) -> Color:
    """Color of a ridge layer for a mix of biomes, hazed and darkened.

    Args:
        weights: Share of each biome.
        sky_horizon: The sky's color at the horizon right now.
        light: 1 in full daylight, 0 at night.
        layer: 0 for the far ridge, 1 for the near one.

    Returns:
        Color: The RGB color to draw the ridge in.

    """
    r = g = b = 0.0
    shares = {n: s for n, s in weights.items() if n in SKYLINES} or {
        PLAINS: 1.0
    }
    total = sum(shares.values())
    for name, share in shares.items():
        cr, cg, cb = SKYLINES[name].color
        r, g, b = (
            r + cr * share / total,
            g + cg * share / total,
            b + cb * share / total,
        )
    day: Color = (round(r), round(g), round(b))
    day = _mix(day, sky_horizon, HAZE if layer == 0 else HAZE * 0.35)
    return _mix(NIGHT_RIDGE, day, max(0.0, min(1.0, light)))
