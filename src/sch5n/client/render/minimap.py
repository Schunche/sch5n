# Copyright (c) 2026 Schunche
"""A small map of the world around the player, one pixel per tile."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.client.render.atlas import create_texture
from sch5n.client.render.batch import rgba
from sch5n.client.render.lightmap import sky_light
from sch5n.client.textures import TextureSource

if TYPE_CHECKING:
    from pathlib import Path

    import moderngl

    from sch5n.client.render.batch import SpriteBatch
    from sch5n.game.content import BlockRegistry
    from sch5n.world.tilemap import TileMap

MAP_TILES = (128, 96)
"""Width and height in tiles of the part of the world shown."""
SCALE = 2
"""Screen pixels per tile."""
SKY = (120, 170, 230, 90)
"""Color of empty tiles: see-through sky."""
BACKDROP = (10, 14, 24, 150)
"""Dark behind the whole map."""
UNSEEN = (6, 8, 14, 255)
"""Color of tiles the sun does not reach: the underground stays hidden."""
FADE_RATE = 3.0
"""How fast the map fades to dark: sunlight levels above 1/3 show fully."""
VEIN_DISTANCE = 80
"""How far, summed over red, green and blue, a pixel of an ore's picture is
from the rock's middle colour to count as the vein."""
VEIN_SHARE = 0.75
"""Share of an ore's map colour taken from its vein; the rest is the
average of the whole picture."""
MIN_VEIN = 8
"""Fewest vein pixels worth taking a colour from."""
NEAR_SKY_ROWS = 48
"""Rows above the map that are looked at one by one; those further up only
tell which columns are roofed."""
SKY_REACH = 16
"""Tiles beside the map whose blocks still shade it."""


def average_color(
    textures_dir: Path | TextureSource,
    name: str,
    colorkey: tuple[int, int, int],
) -> tuple[int, int, int, int]:
    """Find the mean color of a texture, without its see-through pixels.

    Returns:
        tuple[int, int, int, int]: Opaque RGBA, magenta if there is no
        texture to look at.

    """
    textures = TextureSource.of(textures_dir)
    if not textures.exists(name):
        return (255, 0, 255, 255)
    pixels = textures.load(name, colorkey)
    solid = pixels[pixels[..., 3] > 0]
    if len(solid) == 0:
        return (255, 0, 255, 255)
    red, green, blue = (int(v) for v in solid[:, :3].mean(axis=0))
    return (red, green, blue, 255)


def ore_color(
    textures_dir: Path | TextureSource,
    name: str,
    colorkey: tuple[int, int, int],
) -> tuple[int, int, int, int]:
    """Find the color of an ore on a map.

    An ore's picture is mostly rock, so its plain average is the rock's
    colour and the ore would not show on a map. Mostly the color of the
    vein is taken instead.

    Returns:
        tuple[int, int, int, int]: Opaque RGBA; the plain average if the
        picture has no clear vein.

    """
    plain = average_color(textures_dir, name, colorkey)
    textures = TextureSource.of(textures_dir)
    if not textures.exists(name):
        return plain
    pixels = textures.load(name, colorkey)
    rgb = pixels[pixels[..., 3] > 0][:, :3].astype(int)
    if len(rgb) == 0:
        return plain
    away = np.abs(rgb - np.median(rgb, axis=0)).sum(axis=1)
    vein = rgb[away > VEIN_DISTANCE]
    if len(vein) < MIN_VEIN:
        return plain
    mixed = vein.mean(axis=0) * VEIN_SHARE + np.array(plain[:3]) * (
        1.0 - VEIN_SHARE
    )
    red, green, blue = (int(v) for v in mixed.round())
    return (red, green, blue, 255)


def block_colors(
    blocks: BlockRegistry,
    textures_dir: Path | TextureSource,
    colorkey: tuple[int, int, int],
) -> np.ndarray:
    """Make a color for every block id.

    Returns:
        np.ndarray: `(blocks, 4)` uint8 array; id 0, the empty tile, is
        the sky. Ores take the color of their vein.

    """
    table = np.zeros((max(b.id for b in blocks) + 1, 4), dtype=np.uint8)
    table[0] = SKY
    for block in blocks:
        first = block.spec.textures[0]
        name = first if isinstance(first, str) else first[-1]
        make = ore_color if block.spec.hosts else average_color
        table[block.id] = make(textures_dir, name, colorkey)
    return table


def _sky_level(
    tilemap: TileMap,
    corner: tuple[int, int],
    size: tuple[int, int],
    sky_top: int,
) -> np.ndarray:
    # How much sunlight reaches each tile of the map. Far below the sky the
    # rows above the map are only worked out as a whole: a column is either
    # open to the sky all the way down or roofed, which is all that matters
    # that deep, and the map then costs the same at any depth.
    width, height = size
    x0, y0 = corner
    left, right = x0 - SKY_REACH, x0 + width + SKY_REACH
    top = min(sky_top, y0)
    solid_of = tilemap.blocks.solid
    near = max(top + 1, y0 - NEAR_SKY_ROWS)
    if near <= top + 1:
        rows = solid_of[tilemap.region(left, top, right, y0 + height)]
        first = y0 - top
    else:
        roof = solid_of[tilemap.region(left, top + 1, right, near)].any(axis=0)
        sky = np.zeros((1, right - left), dtype=bool)
        rows = np.vstack((
            sky,
            roof[None, :],
            solid_of[tilemap.region(left, near, right, y0 + height)],
        ))
        first = 2 + y0 - near
    level = sky_light(rows, rows=(first, first + height))
    return level[:, SKY_REACH : SKY_REACH + width]


def minimap_pixels(
    tilemap: TileMap,
    colors: np.ndarray,
    center: tuple[int, int],
    size: tuple[int, int] = MAP_TILES,
    sky_top: int | None = None,
) -> np.ndarray:
    """Color the tiles around a point.

    Tiles the sun does not reach are drawn as `UNSEEN`, so the map shows no
    caves or ores below the ground. `sky_top` is a row of open sky above the
    map; without it everything is shown.

    Returns:
        np.ndarray: `(height, width, 4)` uint8 RGBA, the top row first.

    """
    width, height = size
    x0, y0 = center[0] - width // 2, center[1] - height // 2
    ids = tilemap.region(x0, y0, x0 + width, y0 + height)
    pixels: np.ndarray = colors[np.minimum(ids, len(colors) - 1)]
    pixels[ids == 0] = SKY
    if sky_top is not None:
        level = _sky_level(tilemap, (x0, y0), size, sky_top)
        share = np.clip(level * FADE_RATE, 0.0, 1.0)[..., None]
        mixed = pixels * share + np.array(UNSEEN) * (1.0 - share)
        pixels = mixed.round().astype(np.uint8)
    return pixels


class MiniMap:
    """Draws the minimap as one texture."""

    def __init__(self, ctx: moderngl.Context, colors: np.ndarray) -> None:
        """Keep the context and the block colors."""
        self.ctx = ctx
        self.colors = colors
        self.texture: moderngl.Texture | None = None
        self.pixels: np.ndarray | None = None
        """The colors drawn last, to tell what is hidden."""
        self.scale = SCALE
        """Screen pixels per tile."""

    def draw(
        self,
        batch: SpriteBatch,
        tilemap: TileMap,
        center: tuple[int, int],
        corner: tuple[float, float],
        sky_top: int | None = None,
    ) -> tuple[float, float, float, float]:
        """Draw the map with its top right at `corner`.

        Returns:
            tuple[float, float, float, float]: The screen rectangle it
            covers, as x, y, width and height.

        """
        pixels = minimap_pixels(tilemap, self.colors, center, sky_top=sky_top)
        self.pixels = pixels
        height, width = pixels.shape[:2]
        if self.texture is None:
            self.texture = create_texture(self.ctx, pixels)
        else:
            self.texture.write(np.ascontiguousarray(pixels).tobytes())
        w, h = width * self.scale, height * self.scale
        rect = (corner[0] - w, corner[1], float(w), float(h))
        batch.shape(rect, rgba(BACKDROP))
        batch.sprite(self.texture, rect)
        return rect

    def hidden(self, tile: tuple[int, int]) -> bool:
        """Tell whether a map position, in map tiles, shows nothing.

        Returns:
            bool: `True` for tiles the sun does not reach.

        """
        if self.pixels is None:
            return False
        column, row = tile
        return tuple(self.pixels[row, column]) == UNSEEN

    def release(self) -> None:
        """Free the texture."""
        if self.texture is not None:
            self.texture.release()
            self.texture = None
