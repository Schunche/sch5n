# Copyright (c) 2026 Schunche
"""Tests for the minimap."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import numpy as np

from sch5n.client.render.minimap import (
    MAP_TILES,
    SKY,
    UNSEEN,
    MiniMap,
    block_colors,
    minimap_pixels,
)
from sch5n.utility import path
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content

COLORKEY = (255, 0, 254)
DEPTH = 400
SHAFT = 5
ORE_CONTRAST = 60
"""Least distance, over red, green and blue, between an ore and stone."""


def test_every_block_has_a_color(content: Content) -> None:
    """Colors come from the textures; none is the missing-texture magenta."""
    colors = block_colors(content.blocks, path.TEXTURES_DIR, COLORKEY)
    assert colors.shape[1] == 4  # ruff: ignore[magic-value-comparison]
    assert tuple(colors[0]) == SKY
    for block in content.blocks:
        assert tuple(colors[block.id][:3]) != (255, 0, 255), block.name
    dirt, stone = content.blocks.id_of("dirt"), content.blocks.id_of("stone")
    assert tuple(colors[dirt]) != tuple(colors[stone])


def test_minimap_shows_sky_above_and_ground_below(content: Content) -> None:
    """Around the surface, the top rows are sky and the bottom is ground."""
    world = flat_world(content)
    colors = block_colors(content.blocks, path.TEXTURES_DIR, COLORKEY)
    surface = 10
    pixels = minimap_pixels(world, colors, (0, surface))
    width, height = MAP_TILES
    assert pixels.shape == (height, width, 4)
    assert tuple(pixels[0, width // 2]) == SKY
    row = height // 2
    assert tuple(pixels[row - 1, width // 2]) == SKY
    assert tuple(pixels[row, width // 2]) != SKY
    assert tuple(pixels[row + 1, width // 2]) != SKY
    assert pixels.dtype == np.uint8


def test_minimap_hides_caves_the_sun_does_not_reach(content: Content) -> None:
    """A buried pocket and the stone around it are not shown."""
    world = flat_world(content)
    for x in range(-30, 30):
        for y in range(14, 40):
            world.set(x, y, content.blocks.id_of("stone"))
    world.set(0, 30, 0)
    colors = block_colors(content.blocks, path.TEXTURES_DIR, COLORKEY)
    height = MAP_TILES[1]
    center = (0, 30)
    shown = minimap_pixels(world, colors, center)
    hidden = minimap_pixels(world, colors, center, sky_top=0)
    row, column = height // 2, MAP_TILES[0] // 2
    assert tuple(shown[row, column]) == SKY
    assert tuple(hidden[row, column]) == UNSEEN
    top = 10 - (30 - height // 2)
    assert tuple(hidden[top, column]) != UNSEEN


def test_minimap_knows_which_tiles_are_hidden(content: Content) -> None:
    """Creature dots use this to stay out of the dark."""
    world = flat_world(content)
    for x in range(-30, 30):
        for y in range(14, 40):
            world.set(x, y, content.blocks.id_of("stone"))
    colors = block_colors(content.blocks, path.TEXTURES_DIR, COLORKEY)
    ctx = MagicMock()
    ctx.texture.return_value = MagicMock()
    mini = MiniMap(ctx, colors)
    assert not mini.hidden((0, 0))
    mini.pixels = minimap_pixels(world, colors, (0, 30), sky_top=0)
    assert mini.hidden((MAP_TILES[0] // 2, MAP_TILES[1] // 2))
    assert not mini.hidden((MAP_TILES[0] // 2, 0))


def test_ores_stand_out_from_the_rock_on_a_map(content: Content) -> None:
    """An ore's picture is mostly rock; its map color is that of its vein."""
    colors = block_colors(content.blocks, path.TEXTURES_DIR, COLORKEY)
    stone = colors[content.blocks.id_of("stone")][:3].astype(int)
    ores = [b for b in content.blocks if b.spec.hosts]
    assert ores
    for ore in ores:
        gap = np.abs(colors[ore.id][:3].astype(int) - stone).sum()
        assert gap >= ORE_CONTRAST, ore.name


def test_a_map_far_below_the_sky_still_sees_a_shaft_to_it(
    content: Content,
) -> None:
    """The rows far above the map are summarised: a shaft stays lit."""
    world = flat_world(content)
    stone = content.blocks.id_of("stone")
    for x in range(-90, 90):
        for y in range(14, DEPTH + 60):
            world.set(x, y, stone)
    for y in range(DEPTH + 60):
        world.set(SHAFT, y, 0)
    colors = block_colors(content.blocks, path.TEXTURES_DIR, COLORKEY)
    pixels = minimap_pixels(world, colors, (0, DEPTH), sky_top=0)
    row, column = MAP_TILES[1] // 2, MAP_TILES[0] // 2
    assert tuple(pixels[row, column + SHAFT]) != UNSEEN
    assert tuple(pixels[row, column + SHAFT + 2]) == UNSEEN
