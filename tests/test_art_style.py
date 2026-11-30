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

WORLD_FOLDERS = (
    "tile",
    "wall",
    "tileBreakage",
    "mob",
    "particle",
    "projectile",
    "cloud",
)
"""Folders of pictures drawn in the world, each of which follows the rule."""
HELD_TOOL_PARTS = ("tool/*_front.png", "tool/*_back.png")
"""Halves of a tool drawn in the player's hand (the world, too)."""
NOT_IN_THE_WORLD = {
    "gui": "interface pictures, drawn by the interface",
    "icon": "window and cursor pictures, not drawn in the world",
    "effect": "status effect icons in the interface",
    "item": "inventory icons, 16x16 grids the interface scales",
    "tool": "inventory icons of tools (the _front and _back halves are held)",
    "background": "scenery bands drawn at twice their size (SceneryConfig."
    "scale), so each texel is already 2x2; tests/test_surroundings_art.py "
    "checks them",
}
"""Folders that are not world art, with the reason. Every top-level folder of
the textures must be here or in `WORLD_FOLDERS`, so a new one is a decision."""
GUI_ALLOWED: tuple[str, ...] = ()
"""Single files that are not drawn in the world but live in a world folder."""
BEING_REDRAWN = ("mob/slime_baron",)
"""Pictures that do not follow the rule yet and are marked as expected
failures: the Slime Baron frames are still to be redrawn at one pixel
density."""
MIN_FILES = 500
"""Far fewer than the world pictures there are."""
ART_PIXEL = 2
"""Size of one art pixel in world pixels."""
ART_GRID_LIMIT = 16
"""A picture of this size or less is a 16 pixel art grid, drawn at twice its
size; anything larger is drawn as it is and must be made of 2x2 blocks."""


def relative(file: Path) -> str:
    """Name a texture the way the rules do.

    Returns:
        str: The path below the textures folder, with slashes.

    """
    return file.relative_to(TEXTURES).as_posix()


def is_world_art(file: Path) -> bool:
    """Decide whether a texture is drawn in the world.

    Returns:
        bool: Whether the density rule applies.

    """
    name = relative(file)
    if name in GUI_ALLOWED:
        return False
    if name.split("/")[0] in WORLD_FOLDERS:
        return True
    return any(file.match(pattern) for pattern in HELD_TOOL_PARTS)


def checked_files() -> list[Path]:
    """Find every texture file under the density rule.

    Returns:
        list[Path]: The files, sorted.

    """
    return sorted(f for f in TEXTURES.rglob("*.png") if is_world_art(f))


def pixels(file: Path) -> np.ndarray:
    """Read a texture.

    Returns:
        np.ndarray: RGBA pixels, rows first.

    """
    image = pygame.image.load(file)
    width, height = image.get_size()
    data = pygame.image.tobytes(image, "RGBA")
    return np.frombuffer(data, np.uint8).reshape(height, width, 4)


def test_every_folder_is_world_art_or_explained() -> None:
    """A new top-level folder must be listed, so nothing escapes the rule."""
    folders = {p.name for p in TEXTURES.iterdir() if p.is_dir()}
    assert folders == set(WORLD_FOLDERS) | set(NOT_IN_THE_WORLD)


def test_the_rule_covers_files() -> None:
    """The rule matches many files, held tool halves included."""
    names = {relative(f) for f in checked_files()}
    assert len(names) > MIN_FILES
    assert "tool/copper_lopper_front.png" in names
    assert "mob/skeleton/walk/0.png" in names
    assert "cloud/6.png" in names


def pending(file: Path) -> bool:
    """Tell whether a picture is still to be redrawn.

    Returns:
        bool: Whether it is on the expected-failure list.

    """
    return relative(file).startswith(BEING_REDRAWN)


@pytest.mark.parametrize(
    "file",
    [
        pytest.param(
            f,
            marks=(
                pytest.mark.xfail(strict=False, reason="being redrawn")
                if pending(f)
                else ()
            ),
            id=relative(f),
        )
        for f in checked_files()
    ],
)
def test_one_art_pixel_is_two_by_two_world_pixels(file: Path) -> None:
    """A big picture is made of exact 2x2 blocks; a 16 pixel one is a grid.

    A 16x16 file is drawn at twice its size, so it follows the rule already.
    """
    a = pixels(file)
    height, width = a.shape[:2]
    if width <= ART_GRID_LIMIT and height <= ART_GRID_LIMIT:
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
