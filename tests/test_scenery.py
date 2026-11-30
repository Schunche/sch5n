# Copyright (c) 2026 Schunche
"""The distant scenery: its art, its place on the screen and its fading."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.client.camera import Camera
from sch5n.client.render.biome_sky import FOREST, GROUND_BIOMES
from sch5n.client.render.image import load_rgba
from sch5n.client.render.scenery import (
    BIOMES,
    LAYERS,
    MAX_BIOMES,
    SceneryView,
    band_foot,
    pit_depth,
    surface_fade,
)
from sch5n.game.config import SceneryConfig
from sch5n.utility import path
from sch5n.world.biomes import BIOMES as WORLD_BIOMES

if TYPE_CHECKING:
    from sch5n.game.content import Content

SCREEN = (1280, 720)
OPAQUE = 255
TILE_SEAM_SLACK = 2
"""How much more a picture's height may jump at its edge than inside."""


def view_at(x: float, y: float) -> SceneryView:
    """Describe a camera over the ground at world y 512.

    Returns:
        SceneryView: The view, in daylight on the surface.

    """
    return SceneryView(
        camera=Camera((x, y)),
        screen=SCREEN,
        anchor=512.0,
        ground=512.0,
        weights={"plains": 1.0},
        haze=(184, 226, 246),
        light=1.0,
        visible=1.0,
        underground=(640.0, 2400.0),
    )


def test_every_biome_with_ground_has_scenery() -> None:
    """The biomes the client can tell apart are all drawn, in real biomes."""
    assert set(BIOMES) == {*GROUND_BIOMES.values(), FOREST}
    assert set(BIOMES) <= set(WORLD_BIOMES)
    assert len(BIOMES) <= MAX_BIOMES


def test_configured_scenery_matches_the_game_data(content: Content) -> None:
    """`game.json` sets the three bands, further ones moving less."""
    config = content.game.scenery
    assert config == SceneryConfig()
    parallax = [getattr(config, name).parallax for name in LAYERS]
    assert parallax == sorted(parallax)
    assert 0 < parallax[0] < parallax[-1] < 1
    haze = [getattr(config, name).haze for name in LAYERS]
    assert haze == sorted(haze, reverse=True)


@pytest.mark.parametrize("biome", BIOMES)
@pytest.mark.parametrize("layer", LAYERS)
def test_scenery_pictures_are_whole_and_repeat_without_a_seam(
    biome: str, layer: str
) -> None:
    """Right size, standing on solid ground, and the edges meet."""
    size = getattr(SceneryConfig(), layer).size
    file = path.TEXTURES_DIR / "background" / f"{biome}_{layer}.png"
    pixels = load_rgba(file)
    assert pixels.shape == (size[1], size[0], 4)
    alpha = pixels[..., 3]
    assert (alpha[-1] == OPAQUE).all()  # the fill goes on below the feet
    assert alpha.any()
    tops = np.array([np.nonzero(column)[0][0] for column in alpha.T])
    inside = np.abs(np.diff(tops)).max()
    seam = abs(int(tops[0]) - int(tops[-1]))
    assert seam <= inside + TILE_SEAM_SLACK


def test_far_bands_move_less_than_near_ones() -> None:
    """Walking sideways, the far hills slide slowly and the trees quickly."""
    config = SceneryConfig()
    here, there = view_at(0, 512), view_at(1000, 512)
    shifts = [
        band_foot(getattr(config, name), there)[1]
        - band_foot(getattr(config, name), here)[1]
        for name in LAYERS
    ]
    assert 0 < shifts[0] < shifts[1] < shifts[2]


def test_bands_sink_when_the_camera_climbs() -> None:
    """Going up, the scenery drops on the screen, less so when far."""
    config = SceneryConfig()
    low, high = view_at(0, 512), view_at(0, -512)
    drops = [
        band_foot(getattr(config, name), high)[0]
        - band_foot(getattr(config, name), low)[0]
        for name in LAYERS
    ]
    assert 0 < drops[0] < drops[1] < drops[2]


def test_scenery_fades_out_below_the_ground() -> None:
    """Full on and above the ground, gone deep down, smooth in between."""
    fade = SceneryConfig().fade
    assert surface_fade(-500.0, fade) == pytest.approx(1.0)
    assert surface_fade(fade[0], fade) == pytest.approx(1.0)
    assert surface_fade(fade[1], fade) == pytest.approx(0.0)
    middle = surface_fade((fade[0] + fade[1]) / 2, fade)
    assert 0.0 < middle < 1.0
    depths = np.linspace(fade[0], fade[1], 20)
    values = [surface_fade(float(d), fade) for d in depths]
    assert values == sorted(values, reverse=True)


def test_bodies_melt_away_as_the_camera_sinks_into_a_pit() -> None:
    """Whole on the surface, gone in a deep pit, smooth in between."""
    pit = SceneryConfig().pit
    assert pit_depth(-500.0, pit) == pytest.approx(0.0)
    assert pit_depth(pit[0], pit) == pytest.approx(0.0)
    assert pit_depth(pit[1], pit) == pytest.approx(1.0)
    assert pit_depth(pit[1] + 900.0, pit) == pytest.approx(1.0)
    depths = np.linspace(pit[0], pit[1], 20)
    values = [pit_depth(float(d), pit) for d in depths]
    assert values == sorted(values)
    # A pit melts the bodies before the scenery as a whole is gone.
    assert pit[1] < SceneryConfig().fade[1]
    assert view_at(0, 512).pit == pytest.approx(0.0)
