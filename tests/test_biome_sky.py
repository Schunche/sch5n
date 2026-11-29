# Copyright (c) 2026 Schunche
"""The sky takes on the colors of the biome the camera looks at."""

from __future__ import annotations

from sch5n.client.render.biome_sky import (
    TINTS,
    BiomeSky,
    biome_weights,
    tint_sky,
)
from sch5n.game.config import SkyConfig
from sch5n.world.biomes import BIOMES


def test_ground_names_the_biome() -> None:
    """Surface blocks give shares per biome; unknown ones are ignored."""
    weights = biome_weights(["sand", "sand", "snow", "air_pocket"])
    assert weights == {"desert": 2 / 3, "tundra": 1 / 3}
    assert biome_weights(["nothing"]) == {}


def test_every_tinted_biome_exists() -> None:
    """Each tint belongs to a real biome."""
    assert set(TINTS) <= set(BIOMES)


def test_plains_keep_the_worlds_sky_and_others_change_it() -> None:
    """Plains do not tint; a desert does, and a mix lies between."""
    sky = SkyConfig()
    assert tint_sky(sky, {"plains": 1.0}) is sky
    desert = tint_sky(sky, {"desert": 1.0})
    half = tint_sky(sky, {"desert": 0.5})
    assert desert.horizon == TINTS["desert"].horizon
    assert half.zenith != sky.zenith
    assert half.zenith != desert.zenith


def test_the_sky_fades_between_biomes() -> None:
    """Crossing a border takes a moment, and an empty view changes nothing."""
    sky = BiomeSky()
    sky.update({"desert": 1.0}, 0.1)
    first = dict(sky.weights)
    assert 0.0 < first["desert"] < 1.0
    sky.update({}, 5.0)
    assert sky.weights == first
    for _ in range(100):
        sky.update({"tundra": 1.0}, 0.1)
    assert sky.weights.get("desert", 0.0) < 0.01  # ruff: ignore[magic-value-comparison]
    assert sky.weights["tundra"] > 0.99  # ruff: ignore[magic-value-comparison]
