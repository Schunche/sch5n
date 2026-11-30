# Copyright (c) 2026 Schunche
"""The sky takes on the colors of the biome the camera looks at."""

from __future__ import annotations

import pytest

from sch5n.client.render.biome_sky import (
    FOREST,
    FOREST_TRUNKS,
    TINTS,
    BiomeSky,
    biome_weights,
    tint_sky,
    wood_share,
)
from sch5n.game.config import SkyConfig
from sch5n.world.biomes import BIOMES


def test_ground_names_the_biome() -> None:
    """Surface blocks give shares per biome; unknown ones are ignored."""
    weights = biome_weights(["sand", "sand", "snow", "air_pocket"])
    assert weights == {"desert": 2 / 3, "tundra": 1 / 3}
    assert biome_weights(["nothing"]) == {}


def test_woods_turn_plains_into_forest() -> None:
    """Many trees on grass make forest scenery, a few leave it plains."""
    low, high = FOREST_TRUNKS
    assert wood_share(0) == pytest.approx(0.0)
    assert wood_share(int(high) + 3) == pytest.approx(1.0)
    assert 0.0 < wood_share(int(low) + 1) < 1.0
    ground = ["grass"] * 3 + ["sand"] * 2
    assert FOREST not in biome_weights(ground)
    mixed = biome_weights(ground, 0.5)
    assert mixed[FOREST] == pytest.approx(0.3)
    assert mixed["plains"] == pytest.approx(0.3)
    assert sum(mixed.values()) == pytest.approx(1.0)
    assert biome_weights(["sand"], 1.0) == {"desert": 1.0}
    assert biome_weights(["grass"], 1.0) == {FOREST: 1.0, "plains": 0.0}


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
