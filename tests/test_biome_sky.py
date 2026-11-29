# Copyright (c) 2026 Schunche
"""The sky takes on the colors of the biome the camera looks at."""

from __future__ import annotations

import pytest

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
    assert desert.horizon != sky.horizon
    assert half.horizon != desert.horizon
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


def test_every_biome_has_a_ridge_that_changes_with_the_biome() -> None:
    """Each biome has distant hills; mountains tower over swamps."""
    from sch5n.client.render.biome_sky import (  # ruff: ignore[import-outside-top-level]
        SKYLINES,
        mixed_ridge,
        ridge_color,
        ridge_height,
    )

    assert set(SKYLINES) == set(BIOMES)
    xs = range(0, 4000, 25)
    peak = {
        n: max(ridge_height(s, x) for x in xs) for n, s in SKYLINES.items()
    }
    assert peak["mountains"] > 2 * peak["swamp"]
    assert all(ridge_height(s, x) >= 0 for s in SKYLINES.values() for x in xs)
    half = mixed_ridge({"mountains": 0.5, "swamp": 0.5}, 300.0)
    assert half > 0
    day = ridge_color({"desert": 1.0}, (184, 226, 246), 1.0, 1)
    night = ridge_color({"desert": 1.0}, (30, 36, 78), 0.0, 1)
    assert sum(night) < sum(day)


def test_a_stray_patch_does_not_tint_the_sky() -> None:
    """One sandy tile among grass is a beach, not a desert."""
    weights = biome_weights(["grass"] * 5 + ["sand"])
    assert weights == {"plains": 1.0}


def test_deserts_and_badlands_are_dry() -> None:
    """Rain fades out over dry land and stays over wet land."""
    from sch5n.client.render.biome_sky import (  # ruff: ignore[import-outside-top-level]
        dryness,
    )

    assert dryness({"plains": 1.0}) == pytest.approx(0.0)
    assert dryness({"desert": 1.0}) == pytest.approx(1.0)
    assert dryness({
        "desert": 0.5,
        "badlands": 0.5,
        "plains": 0.2,
    }) == pytest.approx(1.0)
    assert 0.0 < dryness({"desert": 0.4, "plains": 0.6}) < 1.0


def test_plants_take_the_colour_of_the_biome() -> None:
    """Grass and leaves stay plain in plains and shift in other biomes."""
    from sch5n.client.render.biome_sky import (  # ruff: ignore[import-outside-top-level]
        plant_tint,
    )

    assert plant_tint({"plains": 1.0}) == (1.0, 1.0, 1.0)
    jungle = plant_tint({"jungle": 1.0})
    half = plant_tint({"jungle": 0.5})
    assert jungle[0] < half[0] < 1.0
