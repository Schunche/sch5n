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


@pytest.mark.parametrize(
    "file", [pytest.param(f, id=relative(f)) for f in checked_files()]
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


LUMA = np.array([0.299, 0.587, 0.114])
"""Weights of red, green and blue in a pixel's brightness."""


@pytest.mark.parametrize(
    "file",
    [
        pytest.param(f, id=relative(f))
        for f in checked_files()
        if relative(f).startswith("mob/")
    ],
)
def test_creatures_are_not_cut_off_at_the_top(file: Path) -> None:
    """What touches a creature's top edge is outline or shade, not fill.

    A creature is drawn at the full size of its picture, so a part that runs
    off the top of the picture (as the rabbit's ears once did) shows cut flat.
    """
    a = pixels(file)
    opaque = a[..., 3] > 0
    brightness = a[..., :3] @ LUMA
    top = brightness[0][opaque[0]]
    if top.size:
        assert top.max() <= np.median(brightness[opaque])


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
    "acacia_planks",
    "fence",
    "ladder",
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


PLANTS_WITH_VARIANTS = [
    "poppy",
    "dandelion",
    "bluebell",
    "daisy",
    "dead_bush",
    "mushroom",
]
"""Single-block plants that come in a few pictures."""


def test_plants_have_variants(content: Content) -> None:
    """Flowers, dead bushes and mushrooms show at least three pictures."""
    for name in PLANTS_WITH_VARIANTS:
        textures = content.blocks.by_name(name).spec.textures
        assert len(textures) >= MIN_VARIANTS, name
        assert len(set(map(str, textures))) == len(textures), name
        for texture in textures:
            assert (TEXTURES / f"{texture}.png").exists(), texture


MANY_VARIANTS = {
    "stone_bricks": 6,
    "mud_bricks": 6,
    "bone_block": 6,
    "deep_basalt": 8,
    "tall_grass": 6,
    "cactus": 5,
    "fern": 6,
    "cattail": 6,
    "cobweb": 4,
    "lily_pad": 4,
    "dirt": 8,
    "stone": 8,
    "sand": 8,
    "red_sand": 8,
    "mud": 8,
    "snow": 8,
    "ice": 8,
    "terracotta": 8,
    "sandstone": 8,
    "red_sandstone": 8,
    "mossy_stone": 8,
    "obsidian": 8,
    "farmland": 8,
    "copper": 8,
    "tin": 8,
    "iron": 8,
    "lead": 8,
    "silver": 8,
    "tungsten": 8,
    "gold": 8,
    "platinum": 8,
    "oak_planks": 6,
    "birch_planks": 6,
    "pine_planks": 6,
    "jungle_planks": 6,
    "acacia_planks": 6,
    "cloth_block": 5,
    "red_cloth_block": 5,
    "yellow_cloth_block": 5,
    "blue_cloth_block": 5,
    "white_cloth_block": 5,
    "poppy": 6,
    "dandelion": 6,
    "bluebell": 6,
    "daisy": 6,
    "dead_bush": 6,
    "mushroom": 6,
}
"""Blocks drawn with more pictures than the minimum, and how many."""
WALL_VARIANTS = 8


def test_blocks_keep_their_extra_variants(content: Content) -> None:
    """The extra pictures are all in use, distinct, and on disk."""
    for name, count in MANY_VARIANTS.items():
        textures = [str(t) for t in content.blocks.by_name(name).spec.textures]
        assert len(textures) == count, name
        images = [pixels(TEXTURES / f"{t}.png").tobytes() for t in textures]
        assert len(set(images)) == count, name


def test_background_walls_have_many_variants(content: Content) -> None:
    """Dirt, stone, plank, brick and biome walls show eight pictures."""
    for name in (
        "dirt_backwall",
        "stone_backwall",
        "plank_backwall",
        "stone_brick_backwall",
        "sandstone_backwall",
        "terracotta_backwall",
        "ice_backwall",
        "mud_backwall",
    ):
        spec = next(w for w in content.blocks.walls if w.name == name).spec
        pictures = [spec.texture, *spec.variants]
        assert len(pictures) == WALL_VARIANTS, name
        images = [pixels(TEXTURES / f"{t}.png").tobytes() for t in pictures]
        assert len(set(images)) == WALL_VARIANTS, name


CROPS = ("wheat", "carrot", "potato")
CROP_STAGES = ("seedling", "sprout", "growing", "ripe")
CROP_VARIANTS = 4


def test_every_growth_stage_of_a_crop_has_variants(content: Content) -> None:
    """Each stage of each crop shows four distinct pictures."""
    for crop in CROPS:
        for stage in CROP_STAGES:
            name = f"{crop}_{stage}"
            textures = [
                str(t) for t in content.blocks.by_name(name).spec.textures
            ]
            assert len(textures) == CROP_VARIANTS, name
            images = [
                pixels(TEXTURES / f"{t}.png").tobytes() for t in textures
            ]
            assert len(set(images)) == CROP_VARIANTS, name


def test_background_walls_have_variants(content: Content) -> None:
    """Every kind of background wall has at least three pictures."""
    for wall in content.blocks.walls:
        assert len(wall.spec.variants) + 1 >= MIN_VARIANTS, wall.name
        for texture in (wall.spec.texture, *wall.spec.variants):
            assert (TEXTURES / f"{texture}.png").exists(), texture


def test_variants_differ() -> None:
    """The variants of a block are not copies of each other."""
    for folder in (
        "oakPlanks",
        "stone_bricks",
        "hay_bale",
        "glass",
        "acaciaPlanks",
        "fence",
        "poppy",
        "mushroom",
    ):
        images = [
            pixels(TEXTURES / f"tile/{folder}/{i}.png").tobytes()
            for i in range(MIN_VARIANTS)
        ]
        assert len(set(images)) == len(images), folder
