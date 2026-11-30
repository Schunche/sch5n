# Copyright (c) 2026 Schunche
"""One pixel density for what surrounds the blocks.

One art pixel is 2x2 world pixels. Particles, projectiles, clouds and
icons are shipped as exact 2x2 blocks (the icon as 8x8 blocks); the
scenery bands are shipped at their art resolution and drawn at
`SceneryConfig.scale`.
"""

from __future__ import annotations

import numpy as np
import pytest

from sch5n.client.render.image import load_rgba
from sch5n.client.render.scenery import BIOMES, LAYERS
from sch5n.client.world_view import CLOUD_SCALE
from sch5n.game.config import SceneryConfig
from sch5n.utility import path

BLOCKED = ("particle", "projectile", "cloud")
"""Folders whose pictures are drawn at 1:1 or at `CLOUD_SCALE` and so must be
made of whole 2x2 blocks."""
ART_PIXEL = 2
"""World pixels of one art pixel."""
MAX_BAND_COLORS = 32
"""Calm shading: a scenery band uses a handful of flat tones."""
ICON_BLOCK = 8
MAX_SHOT = 16
"""Largest side of a shot's picture, in world pixels."""


def blocks_are_whole(pixels: np.ndarray, size: int) -> bool:
    """Tell whether an image is made of equal `size` x `size` blocks.

    Returns:
        bool: True when every block is one color.

    """
    height, width = pixels.shape[:2]
    if height % size or width % size:
        return False
    first = pixels[0::size, 0::size]
    return all(
        np.array_equal(first, pixels[dy::size, dx::size])
        for dy in range(size)
        for dx in range(size)
    )


def textures(folder: str) -> list[str]:
    """List the picture files below a texture folder.

    Returns:
        list[str]: Paths relative to the textures folder.

    """
    root = path.TEXTURES_DIR
    return sorted(
        f.relative_to(root).as_posix() for f in (root / folder).rglob("*.png")
    )


@pytest.mark.parametrize("folder", BLOCKED)
def test_small_art_is_made_of_whole_art_pixels(folder: str) -> None:
    """No single-pixel detail in particles, projectiles or clouds."""
    files = textures(folder)
    assert files
    for name in files:
        pixels = load_rgba(path.TEXTURES_DIR / name)
        assert blocks_are_whole(pixels, ART_PIXEL), name


@pytest.mark.parametrize("name", ["icon/cursor.png", "icon/main.png"])
def test_icons_are_made_of_whole_art_pixels(name: str) -> None:
    """The cursor is 2x2 blocks and the window icon 8x8 blocks."""
    pixels = load_rgba(path.TEXTURES_DIR / name)
    size = ICON_BLOCK if name.endswith("main.png") else ART_PIXEL
    assert blocks_are_whole(pixels, size), name


def test_scenery_is_drawn_at_the_art_pixel_size() -> None:
    """A texel of the bands and of the clouds is 2x2 world pixels."""
    assert SceneryConfig().scale == ART_PIXEL
    assert CLOUD_SCALE == ART_PIXEL


@pytest.mark.parametrize("biome", BIOMES)
@pytest.mark.parametrize("layer", LAYERS)
def test_scenery_shading_is_calm(biome: str, layer: str) -> None:
    """A band is flat tones, not a gradient or dithering."""
    pixels = load_rgba(
        path.TEXTURES_DIR / "background" / f"{biome}_{layer}.png"
    )
    colors = np.unique(pixels.reshape(-1, 4), axis=0)
    assert len(colors) <= MAX_BAND_COLORS


def test_every_shot_has_its_own_picture() -> None:
    """Every shot flies as a small picture of its own, not as an item icon."""
    for shot in ("arrow", "grappling_hook", "slime_ball"):
        assert (path.TEXTURES_DIR / f"projectile/{shot}.png").exists()
    for shot in ("snowball", "egg", "gravel"):
        pixels = load_rgba(path.TEXTURES_DIR / f"projectile/{shot}.png")
        assert max(pixels.shape[:2]) <= MAX_SHOT
