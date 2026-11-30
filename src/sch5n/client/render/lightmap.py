# Copyright (c) 2026 Schunche
"""The light map: night darkness with the light of torches cut out of it."""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING

import numpy as np

from sch5n.client.render.atlas import create_texture
from sch5n.client.render.daynight import NIGHT_TINT

if TYPE_CHECKING:
    import moderngl

    from sch5n.client.render.batch import SpriteBatch

MAX_LIGHT = 32
"""Largest light radius, in tiles, so far away lights still show."""
MAX_SOURCES = 400
"""Most lights counted per frame, which keeps a crowd of torches cheap."""
FALLOFF = 1.2
"""Power of the fade from a light outwards; lower reaches further."""
GLOW_COLOR = (255, 170, 80)
GLOW_TINT = 0.7
"""How far the color of the dark moves towards the glow, at full light."""
GLOW_ALPHA = 0.10
"""Warm haze left at full light, as a share of the night's darkness."""


SKY_STEPS = 16
"""Brightness levels of the sun's light."""
SKY_FADE = 2
"""Levels the sun's light loses with every tile it seeps into a cave."""
SKY_BLUR = 4
"""Tiles over which the edge of the sunlight is softened."""
CAVE_SHADE = 0.97
"""How opaque the dark is where no sunlight reaches, day or night."""


@functools.cache
def _glow(radius: int) -> np.ndarray:
    """Make the light of one source, a square around its middle.

    Returns:
        np.ndarray: Light from 0 to 1, `2 * radius + 3` tiles wide.

    """
    reach = radius + 1
    axis = np.arange(-reach, reach + 1)
    dist = np.hypot(axis[:, None], axis[None, :])
    glow = np.clip(1.0 - dist / (radius + 0.5), 0.0, 1.0) ** FALLOFF
    return glow.astype(np.float32)


def _stamp(field: np.ndarray, row: int, column: int, radius: int) -> None:
    """Add the glow of one source; overlapping lights add up, capped at 1."""
    glow = _glow(radius)
    reach = radius + 1
    top, left = max(row - reach, 0), max(column - reach, 0)
    bottom = min(row + reach + 1, field.shape[0])
    right = min(column + reach + 1, field.shape[1])
    window = field[top:bottom, left:right]
    added = glow[
        top - row + reach : bottom - row + reach,
        left - column + reach : right - column + reach,
    ]
    # Lights add up, but never past full light: 1 - (1 - a)(1 - b).
    window[:] = 1.0 - (1.0 - window) * (1.0 - added)


FLICKER_STEP = 5
"""Ticks a flame holds its size before it may change."""
FLICKER_ODDS = 3
"""A flame is one tile smaller on one step in this many."""


def flicker(
    radii: np.ndarray,
    flames: np.ndarray,
    origin: tuple[int, int],
    clock: int,
) -> np.ndarray:
    """Make flames burn a little smaller now and then, each on its own beat.

    Args:
        radii: Light radius of every tile of a region.
        flames: Which tiles of the region flicker.
        origin: Tile column and row of the region's top left corner.
        clock: Ticks of the world.

    Returns:
        np.ndarray: The radii, with some flames one tile smaller.

    """
    if not flames.any():
        return radii
    rows, columns = np.indices(radii.shape)
    mixed = (
        (columns + origin[0]) * 73856093
        ^ (rows + origin[1]) * 19349663
        ^ (clock // FLICKER_STEP) * 83492791
    )
    dim = flames & (mixed % FLICKER_ODDS == 0) & (radii > 1)
    return np.where(dim, radii - 1, radii).astype(radii.dtype)


def light_field(radii: np.ndarray) -> np.ndarray:
    """Spread the light of the sources over their surroundings.

    Args:
        radii: Light radius of every tile, 0 for tiles that give none.

    Returns:
        np.ndarray: Float array of the same shape, 0 (dark) to 1 (lit).

    """
    field = np.zeros(radii.shape, dtype=np.float32)
    rows, columns = np.nonzero(radii)
    if len(rows) > MAX_SOURCES:
        keep = np.linspace(0, len(rows) - 1, MAX_SOURCES).astype(int)
        rows, columns = rows[keep], columns[keep]
    for row, column in zip(rows.tolist(), columns.tolist(), strict=True):
        _stamp(field, row, column, int(radii[row, column]))
    return field


def _spread(level: np.ndarray) -> np.ndarray:
    """Find the highest value among the eight neighbours of every tile.

    Returns:
        np.ndarray: An array like `level`.

    """
    padded = np.pad(level, 1)
    rows, columns = level.shape
    near = np.zeros_like(level)
    for dy in range(3):
        for dx in range(3):
            if (dy, dx) != (1, 1):
                near = np.maximum(
                    near, padded[dy : dy + rows, dx : dx + columns]
                )
    return near


def light_reach(radii: np.ndarray, solid: np.ndarray) -> np.ndarray:
    """Find the tiles a light can see: it does not pass through solid blocks.

    Light walks from every source through open tiles, a radius step per
    tile; solid blocks that touch it are lit too but stop it.

    Args:
        radii: Light radius of every tile, 0 for tiles that give none.
        solid: Whether each tile blocks light.

    Returns:
        np.ndarray: Boolean array, True where a light may shine.

    """
    level = radii.astype(np.int16)
    for _ in range(int(radii.max(initial=0))):
        new = np.where(solid, 0, np.maximum(level, _spread(level) - 1))
        if np.array_equal(new, level):
            break
        level = new
    open_lit = level > 0
    return open_lit | (solid & (_spread(open_lit.astype(np.int16)) > 0))


def sky_light(
    solid: np.ndarray, walled: np.ndarray | None = None
) -> np.ndarray:
    """Spread the sun's light down from the sky into open space.

    Row 0 of `solid` must be open sky. Air with no solid block above it is
    fully lit; the light seeps sideways and down into caves and fades by
    `SKY_FADE` a tile; solid blocks catch the light of the air beside them
    but pass none on, so buried blocks stay black.

    A background wall does not stop light seeping sideways, but the sun no
    longer falls straight down past it: a room with walls behind it, like
    a cave, only gets the light that seeps in from outside.

    Args:
        solid: Whether each tile blocks light, `(rows, columns)`.
        walled: Whether each tile has a background wall, if any.

    Returns:
        np.ndarray: Float array of the same shape, 0 (dark) to 1 (lit).

    """
    shaded = solid if walled is None else solid | walled
    covered = np.cumsum(shaded, axis=0) - shaded
    level = np.where(~shaded & (covered == 0), SKY_STEPS, 0).astype(np.int16)
    for _ in range(SKY_STEPS // SKY_FADE + 1):
        padded = np.pad(level, 1)
        near = np.maximum(
            np.maximum(padded[:-2, 1:-1], padded[2:, 1:-1]),
            np.maximum(padded[1:-1, :-2], padded[1:-1, 2:]),
        )
        level = np.where(solid, 0, np.maximum(level, near - SKY_FADE))
    padded = np.pad(level, 1)
    near = np.maximum(
        np.maximum(padded[:-2, 1:-1], padded[2:, 1:-1]),
        np.maximum(padded[1:-1, :-2], padded[1:-1, 2:]),
    )
    level = np.where(solid, np.maximum(near - SKY_FADE, 0), level)
    return (level / SKY_STEPS).astype(np.float32)


def soften(level: np.ndarray, reach: int = SKY_BLUR) -> np.ndarray:
    """Blur a light field so its edges fade over several tiles.

    Args:
        level: Light from 0 to 1, a value per tile.
        reach: Tiles on each side that still count.

    Returns:
        np.ndarray: Float array like `level`, smoothed.

    """
    if reach <= 0:
        return level
    weights = np.concatenate((
        np.arange(1, reach + 2),
        np.arange(reach, 0, -1),
    )).astype(np.float32)
    weights /= weights.sum()
    out = np.pad(level.astype(np.float32), reach, mode="edge")
    rows, columns = level.shape
    across = np.zeros((rows + 2 * reach, columns), dtype=np.float32)
    for i, weight in enumerate(weights.tolist()):
        across += weight * out[:, i : i + columns]
    down = np.zeros((rows, columns), dtype=np.float32)
    for i, weight in enumerate(weights.tolist()):
        down += weight * across[i : i + rows]
    return down


def night_pixels(
    light: np.ndarray,
    shade: float,
    sky: np.ndarray | None = None,
    dim: float = 1.0,
) -> np.ndarray:
    """Color the night over every tile of a light field.

    Args:
        light: Output of `light_field`.
        shade: How opaque the dark is where there is no light.
        sky: Output of `sky_light`; tiles the sun does not reach turn
            nearly black, by day too. `None` for open sky everywhere.
        dim: Share of the darkness that stays; night vision lowers it.

    Returns:
        np.ndarray: `(h, w, 4)` uint8 RGBA, ready to draw over the world.

    """
    tint = np.array(NIGHT_TINT, dtype=np.float32)
    glow = np.array(GLOW_COLOR, dtype=np.float32)
    mix = (light * GLOW_TINT)[..., None]
    base = tint
    if sky is not None:
        # Light bleeds into the dark, but open sky never dims.
        sky = np.maximum(soften(sky), sky)
        base = tint * sky[..., None]
        tile_shade = shade * sky + CAVE_SHADE * (1.0 - sky)
    else:
        tile_shade = np.full(light.shape, shade, dtype=np.float32)
    rgb = base * (1.0 - mix) + glow * mix
    alpha = tile_shade * ((1.0 - light) + light * GLOW_ALPHA) * dim
    pixels = np.empty((*light.shape, 4), dtype=np.uint8)
    pixels[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    pixels[..., 3] = np.clip(alpha * 255, 0, 255).astype(np.uint8)
    return pixels


class LightMap:
    """Draws the night as one texture, a pixel per tile, blended smoothly."""

    def __init__(self, ctx: moderngl.Context) -> None:
        """Remember the context; the texture is made on first use."""
        self.ctx = ctx
        self.texture: moderngl.Texture | None = None

    def draw(
        self,
        batch: SpriteBatch,
        pixels: np.ndarray,
        rect: tuple[float, float, float, float],
    ) -> None:
        """Draw night pixels stretched over a rectangle of the screen."""
        height, width = pixels.shape[:2]
        texture = self.texture
        if texture is None or texture.size != (width, height):
            self.release()
            texture = create_texture(self.ctx, pixels)
            self.texture = texture
        else:
            texture.write(np.ascontiguousarray(pixels).tobytes())
        # Linear filtering blends neighbouring tiles, so light fades smoothly
        # instead of changing in one-tile steps.
        texture.filter = (self.ctx.LINEAR, self.ctx.LINEAR)
        batch.sprite(texture, rect)

    def release(self) -> None:
        """Free the texture."""
        if self.texture is not None:
            self.texture.release()
            self.texture = None
