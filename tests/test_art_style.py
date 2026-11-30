# Copyright (c) 2026 Schunche
"""One art pixel is 2x2 world pixels, in every texture of the world."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pygame
import pytest

if TYPE_CHECKING:
    from sch5n.game.content import Content

TEXTURES = Path(__file__).resolve().parent.parent / "assets/textures"

BUILT_TILES = [
    "bed",
    "bed_right",
    "birchPlanks",
    "blue_cloth_block",
    "bone_block",
    "campfire",
    "chest",
    "cloth_block",
    "cobweb",
    "craftingBench",
    "door",
    "fence",
    "fence_gate",
    "furnace",
    "glass",
    "hay_bale",
    "junglePlanks",
    "ladder",
    "lantern",
    "large_chest",
    "mud_bricks",
    "oakPlanks",
    "pinePlanks",
    "red_cloth_block",
    "sign",
    "stone_bricks",
    "stone_wall",
    "torch",
    "trapdoor",
    "treasure_chest",
    "white_cloth_block",
    "yellow_cloth_block",
]
"""Crafted and built tiles; other textures join as their art is redrawn."""
CHECKED = (
    *(f"tile/{name}/*.png" for name in BUILT_TILES),
    "wall/*/*.png",
    "tileBreakage/*.png",
)
"""Textures that must follow the density rule."""
GUI_ALLOWED: tuple[str, ...] = ()
"""Images not drawn in the world, which may carry single-pixel detail."""
ART_PIXEL = 2
"""Size of one art pixel in world pixels."""
TILE_ART_GRID = 16
"""Art pixels across a 32 pixel tile."""


def checked_files() -> list[Path]:
    """Find every texture file under the density rule.

    Returns:
        list[Path]: The files, sorted.

    """
    files = {
        file
        for pattern in CHECKED
        for file in TEXTURES.glob(pattern)
        if file.relative_to(TEXTURES).as_posix() not in GUI_ALLOWED
    }
    return sorted(files)


def pixels(file: Path) -> np.ndarray:
    """Read a texture.

    Returns:
        np.ndarray: RGBA pixels, rows first.

    """
    image = pygame.image.load(file)
    width, height = image.get_size()
    data = pygame.image.tobytes(image, "RGBA")
    return np.frombuffer(data, np.uint8).reshape(height, width, 4)


def test_the_rule_covers_files() -> None:
    """The patterns match something, so a typo cannot hide every file."""
    assert len(checked_files()) > len(BUILT_TILES)


@pytest.mark.parametrize(
    "file", checked_files(), ids=lambda f: f.relative_to(TEXTURES).as_posix()
)
def test_one_art_pixel_is_two_by_two_world_pixels(file: Path) -> None:
    """A 32 pixel texture is made of exact 2x2 blocks, or is a 16 pixel grid.

    A 16x16 file is drawn at twice its size, so it follows the rule already.
    """
    a = pixels(file)
    height, width = a.shape[:2]
    if width <= TILE_ART_GRID and height <= TILE_ART_GRID:
        return
    assert width % ART_PIXEL == 0
    assert height % ART_PIXEL == 0
    top_left = a[0::ART_PIXEL, 0::ART_PIXEL]
    for dy in range(ART_PIXEL):
        for dx in range(ART_PIXEL):
            assert (a[dy::ART_PIXEL, dx::ART_PIXEL] == top_left).all(), (
                dx,
                dy,
            )


VARIED_BLOCKS = [
    "oak_planks",
    "birch_planks",
    "pine_planks",
    "jungle_planks",
    "stone_bricks",
    "mud_bricks",
    "stone_wall",
    "bone_block",
    "hay_bale",
    "cloth_block",
    "white_cloth_block",
    "red_cloth_block",
    "yellow_cloth_block",
    "blue_cloth_block",
    "glass",
]
"""Building blocks that come in a few subtle variants."""
MIN_VARIANTS = 3


def test_building_blocks_have_variants(content: Content) -> None:
    """Planks, bricks, cloth and the like show at least three pictures."""
    for name in VARIED_BLOCKS:
        textures = content.blocks.by_name(name).spec.textures
        assert len(textures) >= MIN_VARIANTS, name
        assert len(set(map(str, textures))) == len(textures), name
        for texture in textures:
            assert (TEXTURES / f"{texture}.png").exists(), texture


def test_background_walls_have_variants(content: Content) -> None:
    """Every kind of background wall has at least three pictures."""
    for wall in content.blocks.walls:
        assert len(wall.spec.variants) + 1 >= MIN_VARIANTS, wall.name
        for texture in (wall.spec.texture, *wall.spec.variants):
            assert (TEXTURES / f"{texture}.png").exists(), texture


def test_variants_differ() -> None:
    """The variants of a block are not copies of each other."""
    for folder in ("oakPlanks", "stone_bricks", "hay_bale", "glass"):
        images = [
            pixels(TEXTURES / f"tile/{folder}/{i}.png").tobytes()
            for i in range(MIN_VARIANTS)
        ]
        assert len(set(images)) == len(images), folder
