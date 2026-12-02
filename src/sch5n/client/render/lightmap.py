# Copyright (c) 2026 Schunche
"""The light map: night darkness with the light of torches cut out of it."""

from __future__ import annotations

import functools
from dataclasses import dataclass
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
CAVE_SHADE = 0.95
"""How opaque the dark is where no sunlight reaches, day or night. A little
of the tile still shows through, so ore seams and edges beyond the torch
light can be made out."""
CAVE_TINT = (6, 8, 18)
"""Color of that dark: a cool near-black instead of dead black."""
SKY_SLANTS = ((1, 15), (2, 13), (4, 11))
"""Columns a slanting sunbeam moves sideways for every row it falls, and the
light (of `SKY_STEPS`) it brings: the sky seen from the side lights open air
under an overhang or a floating island, a little less than the sun overhead,
so only a short shade is left right under it."""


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


def _stamp(
    field: np.ndarray,
    row: int,
    column: int,
    radius: int,
    seen: np.ndarray | None = None,
) -> None:
    """Add the glow of one source; overlapping lights add up, capped at 1.

    `seen`, if given, is a boolean square like the glow: where it is False
    the source does not shine (it is walled off there).
    """
    glow = _glow(radius)
    if seen is not None:
        glow = np.where(seen, glow, np.float32(0.0))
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


def _box_max(level: np.ndarray) -> np.ndarray:
    """Find the highest value in the 3 by 3 block around every tile.

    `level` may be a stack of arrays: the last two axes are the tiles.

    Two passes of three, one along each axis, instead of eight shifted
    copies; the tile itself counts too, which callers allow for.

    Returns:
        np.ndarray: An array like `level`.

    """
    tall = level.copy()
    np.maximum(tall[..., 1:, :], level[..., :-1, :], out=tall[..., 1:, :])
    np.maximum(tall[..., :-1, :], level[..., 1:, :], out=tall[..., :-1, :])
    wide = tall.copy()
    np.maximum(wide[..., 1:], tall[..., :-1], out=wide[..., 1:])
    np.maximum(wide[..., :-1], tall[..., 1:], out=wide[..., :-1])
    return wide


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
        # The tile's own value is in the block, but it is never below
        # itself minus one, so counting it changes nothing.
        new = np.where(solid, 0, np.maximum(level, _box_max(level) - 1))
        if np.array_equal(new, level):
            break
        level = new
    open_lit = level > 0
    # A solid tile is never lit itself, so its own value adds nothing.
    return open_lit | (solid & (_box_max(open_lit.astype(np.int16)) > 0))


def _own_reach(solid: np.ndarray, radius: int) -> np.ndarray:
    """Find the tiles each of some lights of one radius can see, alone.

    Like `light_reach` for a single source, for all of them at once.

    Args:
        solid: Whether each tile blocks light around every source,
            `(sources, side, side)` with `side` of `2 * radius + 3` and the
            source in the middle.
        radius: Light radius of all of them.

    Returns:
        np.ndarray: Booleans like `solid`, True where the source shines.

    """
    reach = radius + 1
    level = np.zeros(solid.shape, dtype=np.int16)
    level[:, reach, reach] = radius
    for _ in range(radius):
        new = np.where(solid, 0, np.maximum(level, _box_max(level) - 1))
        if np.array_equal(new, level):
            break
        level = new
    open_lit = level > 0
    near = _box_max(open_lit.astype(np.int16)) > 0
    return open_lit | (solid & near)


_SHADES: dict[tuple[int, bytes], np.ndarray] = {}
"""What a light of a radius leaves of the dark, by the blocks around it."""
_SHADES_LIMIT = 4096
"""Looks kept in `_SHADES` before it is emptied: some megabytes."""


def _shades(
    padded: np.ndarray,
    margin: int,
    rows: np.ndarray,
    columns: np.ndarray,
    radius: int,
) -> list[np.ndarray]:
    """Find what each of some lights of one radius leaves of the dark.

    What a light sees depends only on the blocks around it, so it is kept
    by those: lights alike in a row (a lava lake) cost one search, and so do
    the same lights the next frame, however the view moved.

    Args:
        padded: Whether each tile blocks light, with `margin` open tiles
            added on every side.
        margin: Width of that padding, at least `radius + 1`.
        rows: Row of each source, in the unpadded tiles.
        columns: Column of each source.
        radius: Light radius of all of them.

    Returns:
        list[np.ndarray]: Per source a square `2 * radius + 3` wide, 1 where
        it leaves the dark and less where it shines. Do not change them.

    """
    reach = radius + 1
    steps = np.arange(-reach, reach + 1)
    around = padded[
        (rows + margin)[:, None, None] + steps[None, :, None],
        (columns + margin)[:, None, None] + steps[None, None, :],
    ]
    packed = np.packbits(around.reshape(len(rows), -1), axis=1)
    width = packed.shape[1]
    blob = packed.tobytes()
    keys = [
        (radius, blob[at : at + width]) for at in range(0, len(blob), width)
    ]
    # The first source of each look not seen before.
    new = {key: at for at, key in reversed(list(enumerate(keys)))}
    missing = [at for key, at in new.items() if key not in _SHADES]
    if missing:
        seen = _own_reach(around[missing], radius)
        glow = _glow(radius)
        for at, mask in zip(missing, seen, strict=True):
            shade = np.where(mask, np.float32(1.0) - glow, np.float32(1.0))
            _SHADES[keys[at]] = shade
    shades = [_SHADES[key] for key in keys]
    if len(_SHADES) > _SHADES_LIMIT:
        _SHADES.clear()
    return shades


def _sources(
    radii: np.ndarray, keep: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Pick the lights to count: no more than `MAX_SOURCES`, spread evenly.

    Args:
        radii: Light radius of every tile, 0 for tiles that give none.
        keep: Width of the border of tiles nobody looks at; lights that
            cannot reach the tiles inside it are left out.

    Returns:
        tuple[np.ndarray, np.ndarray, np.ndarray]: Row, column and radius
        of every light.

    """
    rows, columns = np.nonzero(radii)
    if len(rows) > MAX_SOURCES:
        picked = np.linspace(0, len(rows) - 1, MAX_SOURCES).astype(int)
        rows, columns = rows[picked], columns[picked]
    sizes = radii[rows, columns].astype(np.int64)
    if keep:
        # A light lights up to a tile past its radius.
        reach = sizes + 1
        height, width = radii.shape
        used = (
            (rows + reach >= keep)
            & (rows - reach < height - keep)
            & (columns + reach >= keep)
            & (columns - reach < width - keep)
        )
        rows, columns, sizes = rows[used], columns[used], sizes[used]
    return rows, columns, sizes


def torch_field(
    radii: np.ndarray, solid: np.ndarray, keep: int = 0
) -> np.ndarray:
    """Spread the light of the sources, each stopped by solid blocks.

    Every light shines only where it can itself be seen, so one behind a
    floor or a wall does not light what lies beyond it just because another
    light reaches there.

    Args:
        radii: Light radius of every tile, 0 for tiles that give none.
        solid: Whether each tile blocks light.
        keep: Width of the border of tiles the caller does not use. Lights
            that cannot reach the tiles inside it are left out, so the
            border itself is only partly lit.

    Returns:
        np.ndarray: Float array like `radii`, 0 (dark) to 1 (lit).

    """
    rows, columns, sizes = _sources(radii, keep)
    if not len(rows):
        return np.zeros(radii.shape, dtype=np.float32)
    margin = int(sizes.max()) + 1
    padded = np.pad(solid, margin)
    # What the lights leave of the dark multiplies: 1 - (1 - a)(1 - b).
    dark = np.ones(padded.shape, dtype=np.float32)
    for size in np.unique(sizes).tolist():
        picked = sizes == size
        near_rows, near_columns = rows[picked], columns[picked]
        shades = _shades(padded, margin, near_rows, near_columns, size)
        reach = size + 1
        for row, column, shade in zip(
            near_rows.tolist(), near_columns.tolist(), shades, strict=True
        ):
            top, left = row + margin - reach, column + margin - reach
            dark[top : top + shade.shape[0], left : left + shade.shape[1]] *= (
                shade
            )
    return np.float32(1.0) - dark[margin:-margin, margin:-margin]


def _near_max(level: np.ndarray) -> np.ndarray:
    """Find the highest value among the four neighbours of every tile.

    Returns:
        np.ndarray: An array like `level`, with zero past its edges.

    """
    near = np.zeros_like(level)
    np.maximum(near[1:], level[:-1], out=near[1:])
    np.maximum(near[:-1], level[1:], out=near[:-1])
    np.maximum(near[:, 1:], level[:, :-1], out=near[:, 1:])
    np.maximum(near[:, :-1], level[:, 1:], out=near[:, :-1])
    return near


SKY_PASSES = SKY_STEPS // SKY_FADE + 1
"""Times the sunlight spreads sideways and down."""
SKY_REACH_ROWS = SKY_PASSES + 2
"""Rows from which a tile's sunlight can still be changed."""


@dataclass(frozen=True, slots=True)
class Surroundings:
    """What lights a view: its tiles and `MAX_LIGHT` tiles around them."""

    lights: np.ndarray
    """Light radius of every tile of the region."""
    flames: np.ndarray
    """Which tiles of the region flicker."""
    solid: np.ndarray
    """Which tiles of the region block light."""
    origin: tuple[int, int]
    """Tile column and row of the region's top left corner."""
    clock: int
    """Ticks of the world, which make the flames flicker."""
    spot: tuple[int, int] | None
    """Row and column, in the region, of the player who glows a little."""


def torch_light(around: Surroundings, player_light: int) -> np.ndarray:
    """Spread the light of torches, and a little around the player.

    A light shines no further than its radius, so only that much around the
    view matters, unless a crowd of lights is thinned out (`MAX_SOURCES`),
    which picks among all of them.

    Args:
        around: The tiles of the view and the margin around it.
        player_light: Light radius of the player.

    Returns:
        np.ndarray: Light from 0 to 1, a value per tile of the view, which
        is what is left of the region without its `MAX_LIGHT` margin.

    """
    lights, spot = around.lights, around.spot
    rows, columns = lights.shape
    count = np.count_nonzero(lights)
    peak = int(lights.max(initial=0))
    if spot is not None:
        count += int(lights[spot] == 0)
        peak = max(peak, player_light)
    reach = min(MAX_LIGHT, peak) if count <= MAX_SOURCES else MAX_LIGHT
    if reach == 0:
        return np.zeros(
            (rows - 2 * MAX_LIGHT, columns - 2 * MAX_LIGHT), dtype=np.float32
        )
    edge = MAX_LIGHT - reach
    near = (slice(edge, rows - edge), slice(edge, columns - edge))
    radii = flicker(
        lights[near],
        around.flames[near],
        (around.origin[0] + edge, around.origin[1] + edge),
        around.clock,
    )
    if spot is not None:
        row, column = spot[0] - edge, spot[1] - edge
        if 0 <= row < radii.shape[0] and 0 <= column < radii.shape[1]:
            radii[row, column] = max(radii[row, column], player_light)
    field = torch_field(radii, around.solid[near], reach)
    shaped: np.ndarray = field[reach:-reach, reach:-reach]
    return shaped


def sky_light(
    solid: np.ndarray,
    walled: np.ndarray | None = None,
    rows: tuple[int, int] | None = None,
) -> np.ndarray:
    """Spread the sun's light down from the sky into open space.

    Row 0 of `solid` must be open sky. Air with no solid block above it is
    fully lit; the light seeps sideways and down into caves and fades by
    `SKY_FADE` a tile; solid blocks catch the light of the air beside them
    but pass none on, so buried blocks stay black.

    Open air the sky reaches on a slant (`SKY_SLANTS`), past the edge of an
    overhang or a floating island, is lit nearly as well.

    A background wall does not stop light seeping sideways, but the sun no
    longer falls straight down past it: a room with walls behind it, like
    a cave, only gets the light that seeps in from outside.

    Args:
        solid: Whether each tile blocks light, `(rows, columns)`.
        walled: Whether each tile has a background wall, if any.
        rows: First and last (exclusive) row wanted. Light travels only a
            few rows, so the rest is left out of the work, which saves a lot
            when the sky is far above. `None` for every row.

    Returns:
        np.ndarray: Float array of the same shape, 0 (dark) to 1 (lit); with
        `rows`, only those rows.

    """
    shaded = solid if walled is None else solid | walled
    covered = np.cumsum(shaded, axis=0) - shaded
    first, last = (0, len(solid)) if rows is None else rows
    # Rows further off than the light travels cannot matter, but their
    # shade above still counts, and that is in `covered` already.
    top = max(first - SKY_REACH_ROWS, 0)
    bottom = min(last + SKY_REACH_ROWS, len(solid))
    solid = solid[top:bottom]
    open_air = ~shaded[top:bottom] & (covered[top:bottom] == 0)
    level = np.where(open_air, SKY_STEPS, 0).astype(np.int16)
    if (covered[top:bottom] > 0).any():
        free = ~shaded[top:bottom]
        for slant, light in SKY_SLANTS:
            for flip in (slice(None), slice(None, None, -1)):
                beam = _beam_reaches(shaded[:bottom, flip], slant, top)[
                    :, flip
                ]
                np.maximum(level, np.where(beam & free, light, 0), out=level)
    for _ in range(SKY_PASSES):
        level = np.where(
            solid, 0, np.maximum(level, _near_max(level) - SKY_FADE)
        )
    level = np.where(solid, np.maximum(_near_max(level) - SKY_FADE, 0), level)
    return (level[first - top : last - top] / SKY_STEPS).astype(np.float32)


def _beam_reaches(shaded: np.ndarray, slant: int, top: int = 0) -> np.ndarray:
    """Tell which tiles a sunbeam slanting down and to the right reaches.

    The beam into a tile comes from `slant` columns further left for every
    row up; it reaches the tile if nothing on its way to row 0 shades it.
    Past the left edge the beam is taken to pass the edge column's tiles.

    The beams are followed down a row at a time, from the beams that got
    through the row above, and the work stops at the first row no beam
    reaches: under a roof that is a few rows, however deep the view is.

    Args:
        shaded: Whether each tile shades, `(rows, columns)`, row 0 at the
            top.
        slant: Columns the beam moves right for every row down.
        top: First row wanted.

    Returns:
        np.ndarray: True where the way up the beam is open (the tile itself
        is not looked at), for the rows from `top`.

    """
    rows, columns = shaded.shape
    reached = np.zeros((max(rows - top, 0), columns), dtype=np.bool_)
    # A beam into the tile below comes through the tile `slant` columns
    # left of it, the edge column's for those next to the edge.
    through = np.ones(columns, dtype=np.bool_)
    for row in range(rows):
        if row >= top:
            reached[row - top] = through
        free = through & ~shaded[row]
        if row == rows - 1 or not free.any():
            break
        through = np.empty(columns, dtype=np.bool_)
        through[:slant] = free[0]
        through[slant:] = free[: max(columns - slant, 0)]
    return reached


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
    rows, columns = level.shape
    out = np.empty((rows + 2 * reach, columns + 2 * reach), dtype=np.float32)
    out[reach:-reach, reach:-reach] = level
    out[:reach, reach:-reach] = level[:1]
    out[-reach:, reach:-reach] = level[-1:]
    out[:, :reach] = out[:, reach : reach + 1]
    out[:, -reach:] = out[:, -reach - 1 : -reach]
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
        cave = np.array(CAVE_TINT, dtype=np.float32)
        base = tint * sky[..., None] + cave * (1.0 - sky[..., None])
        tile_shade = shade * sky + CAVE_SHADE * (1.0 - sky)
    else:
        tile_shade = np.full(light.shape, shade, dtype=np.float32)
    rgb = base * (1.0 - mix) + glow * mix
    alpha = tile_shade * ((1.0 - light) + light * GLOW_ALPHA) * dim
    pixels = np.empty((*light.shape, 4), dtype=np.uint8)
    pixels[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    pixels[..., 3] = np.clip(alpha * 255, 0, 255).astype(np.uint8)
    return pixels


class Memo[T]:
    """Holds the last light that was worked out, for as long as it is right.

    The scene hardly changes from one frame to the next, so the light of
    the last frame is mostly still good. A result is kept with what it was
    made from (a key, and the tiles it looked at) and given back only when
    all of that is the same again.
    """

    def __init__(self) -> None:
        """Start with nothing remembered."""
        self._key: object = None
        self._tiles: tuple[np.ndarray, ...] = ()
        self._step: int | None = None
        self._value: T | None = None

    def recall(
        self, key: object, tiles: tuple[np.ndarray, ...], step: int = 0
    ) -> T | None:
        """Give back the last result if it was made from the same things.

        Args:
            key: What the result depends on besides the tiles.
            tiles: Arrays the result depends on.
            step: A counter, such as the flicker beat, that matters only if
                the remembered result said so in `keep`.

        Returns:
            T | None: The very same result as before, or `None`.

        """
        value = self._value
        if (
            value is None
            or key != self._key
            or (self._step is not None and step != self._step)
            or len(tiles) != len(self._tiles)
        ):
            return None
        for now, before in zip(tiles, self._tiles, strict=True):
            if now is not before and not np.array_equal(now, before):
                return None
        return value

    def keep(
        self,
        key: object,
        tiles: tuple[np.ndarray, ...],
        value: T,
        step: int | None = None,
    ) -> None:
        """Remember a result, and what it was made from.

        `step` is the counter it depends on, or `None` if it does not.
        """
        self._key, self._tiles, self._value = key, tiles, value
        self._step = step


class LightMap:
    """Draws the night as one texture, a pixel per tile, blended smoothly."""

    def __init__(self, ctx: moderngl.Context) -> None:
        """Remember the context; the texture is made on first use."""
        self.ctx = ctx
        self.texture: moderngl.Texture | None = None
        self._shown: np.ndarray | None = None
        """The pixels the texture holds, so they are not sent twice."""

    def draw(
        self,
        batch: SpriteBatch,
        pixels: np.ndarray,
        rect: tuple[float, float, float, float],
    ) -> None:
        """Draw night pixels stretched over a rectangle of the screen.

        Pixels given again as the very same array are not sent to the
        graphics card again, so do not change an array after drawing it.
        """
        height, width = pixels.shape[:2]
        texture = self.texture
        if texture is None or texture.size != (width, height):
            self.release()
            texture = create_texture(self.ctx, pixels)
            self.texture = texture
        elif pixels is not self._shown:
            texture.write(np.ascontiguousarray(pixels).tobytes())
        self._shown = pixels
        # Linear filtering blends neighbouring tiles, so light fades smoothly
        # instead of changing in one-tile steps.
        texture.filter = (self.ctx.LINEAR, self.ctx.LINEAR)
        batch.sprite(texture, rect)

    def release(self) -> None:
        """Free the texture."""
        if self.texture is not None:
            self.texture.release()
            self.texture = None
        self._shown = None
