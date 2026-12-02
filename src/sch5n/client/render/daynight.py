# Copyright (c) 2026 Schunche
"""Day and night: the sky's colors and the dark over the world."""

from __future__ import annotations

import functools
import math
import random
from typing import TYPE_CHECKING, NamedTuple

import numpy as np

from sch5n.client.render.batch import rgba
from sch5n.game.daylight import (
    DAY_SECONDS,
    daylight,
    sun_height,
    sun_position,
)

if TYPE_CHECKING:
    from sch5n.client.render.batch import SpriteBatch
    from sch5n.game.config import Color, SkyConfig

NIGHT_HORIZON: Color = (30, 36, 78)
NIGHT_MIDDLE: Color = (14, 20, 54)
NIGHT_ZENITH: Color = (6, 8, 28)
NIGHT_GLOW: Color = (150, 170, 220)
TWILIGHT: Color = (244, 140, 92)
TWILIGHT_WIDTH = 0.22
"""Sun heights around the horizon that get the dawn and dusk glow."""
NIGHT_TINT: Color = (6, 10, 36)
MAX_DARKNESS = 0.55
"""Opacity of the night tint at midnight."""


def _mix(a: Color, b: Color, t: float) -> Color:
    r, g, b_ = (round(x + (y - x) * t) for x, y in zip(a, b, strict=True))
    return (r, g, b_)


def sky_at(sky: SkyConfig, day_phase: float) -> SkyConfig:
    """Make the sky of a moment of the day from the daytime sky.

    Returns:
        SkyConfig: Night colors at night, warm ones near the horizon at
        dawn and dusk, and the sun moved across the sky.

    """
    light = daylight(day_phase)
    height = sun_height(day_phase)
    twilight = math.exp(-((height / TWILIGHT_WIDTH) ** 2)) * 0.6
    horizon = _mix(NIGHT_HORIZON, sky.horizon, light)
    horizon = _mix(horizon, TWILIGHT, twilight)
    return sky.model_copy(
        update={
            "horizon": horizon,
            "middle": _mix(NIGHT_MIDDLE, sky.middle, light),
            "zenith": _mix(NIGHT_ZENITH, sky.zenith, light),
            "sun": _mix(NIGHT_GLOW, sky.sun, light),
            "sun_position": sun_position(day_phase),
        }
    )


def darkness(day_phase: float) -> float:
    """How opaque the night tint over the world is.

    Returns:
        float: 0 in the day, `MAX_DARKNESS` at night.

    """
    return MAX_DARKNESS * (1.0 - daylight(day_phase))


STAR_COUNT = 90
STAR_SIZE = 2
MOON_SIZE = 11
"""Width of the moon, in blocks."""
MOON_CELL = 4
"""Size of one block of the moon, in pixels."""
MOON_COLORS: dict[str, Color] = {
    "#": (226, 232, 246),
    "o": (176, 186, 214),
    ".": (52, 60, 100),
}
"""Lit moon, its craters, and the dark side."""
DARK_SIDE_ALPHA = 0.5
"""How much of the dark side shows: the sky is left to shine through, so a
new moon is a faint ghost instead of a dark hole in a dusk or dawn sky."""
MOON_PHASES = 8
MOON_LIFT = 1.25
"""Most the moon is made brighter, to stand against the night tint."""
FULL_MOON = 0.5
CRATERS = ((3, 3), (6, 5), (4, 7), (7, 3), (5, 8))
MOON_HIDDEN_BELOW = -0.1
MOON_COLOR: Color = (226, 232, 246)
SKY_SHARE = 0.75
"""Share of the screen height, from the horizon up, that has stars."""
SUN_SIZE = 9
"""Width of the sun, in blocks."""
SUN_CELL = 4
"""Size of one block of the sun, in pixels."""
SUN_CORE: Color = (255, 248, 214)
SUN_RIM: Color = (255, 224, 150)
SUN_LOW_CORE: Color = (255, 190, 110)
SUN_LOW_RIM: Color = (255, 150, 80)
"""The sun's colours high in the sky, and as it reddens near the horizon."""
SUN_RED_BELOW = 0.35
"""Height of the sun (0 horizon, 1 top of the sky) under which it reddens."""
SUN_HIDDEN_BELOW = -0.12
"""Height under which the sun is out of sight, and fully so at this far."""


def sky_span(horizon_y: float, screen_height: float) -> float:
    """Tell how high above the horizon the sun and the moon travel.

    Returns:
        float: Pixels from the horizon to the top of their path: the part
        of the sky that is on screen, never negative.

    """
    return max(min(horizon_y, screen_height) * SKY_SHARE, 0.0)


class Star(NamedTuple):
    """One star of the night sky."""

    across: float
    """Place across the sky, 0 to 1."""
    up: float
    """Place up the sky, 0 to 1."""
    brightness: float
    tint: Color
    size: int
    """Side in pixels: most are small, a few are big."""
    rate: float
    """Radians a tick that it twinkles at; 0 for a steady one."""
    offset: float
    """Where in its twinkle it starts."""


STAR_TINTS: tuple[Color, ...] = (
    (255, 255, 255),
    (255, 255, 255),
    (255, 255, 255),
    (255, 236, 200),
    (200, 220, 255),
)
"""Colours of stars, white most often."""
BIG_STAR = 4
"""Side of the few big stars, in pixels."""
BIG_SHARE = 0.06
TWINKLE_SHARE = 0.45
"""Share of the stars that twinkle."""
TWINKLE_RATES = (0.03, 0.12)
TWINKLE_DEPTH = 0.4
"""Share of its light a twinkling star loses at its dimmest."""


def _stars() -> list[Star]:
    """Make a fixed scatter of stars.

    Returns:
        list[Star]: The stars, with places, light, colours and twinkles.

    """
    rng = random.Random(7)  # ruff: ignore[suspicious-non-cryptographic-random-usage]
    # The look of each star is drawn apart, so the places stay as they were.
    looks = random.Random(11)  # ruff: ignore[suspicious-non-cryptographic-random-usage]
    stars = []
    for _ in range(STAR_COUNT):
        across, up = rng.random(), rng.random()
        brightness = 0.4 + 0.6 * rng.random()
        big = looks.random() < BIG_SHARE
        twinkles = looks.random() < TWINKLE_SHARE
        stars.append(
            Star(
                across,
                up,
                brightness * (0.6 if big else 1.0),
                looks.choice(STAR_TINTS),
                BIG_STAR if big else STAR_SIZE,
                looks.uniform(*TWINKLE_RATES) if twinkles else 0.0,
                looks.uniform(0.0, 2 * math.pi),
            )
        )
    return stars


STARS = _stars()


def moon_phase_of(clock: int, tick_rate: int) -> float:
    """Tell the moon's phase on the day of a clock reading.

    Returns:
        float: 0 for a new moon, 0.5 for a full one, in eighths.

    """
    day = clock // (DAY_SECONDS * tick_rate)
    return (day % MOON_PHASES) / MOON_PHASES


def moon_bitmap(moon_phase: float) -> list[str]:
    """Draw the moon as blocks, lit and shadowed for its phase.

    Returns:
        list[str]: Rows of `MOON_SIZE` characters: `#` lit, `o` a crater,
        `.` the dark side and a space outside the moon.

    """
    radius = MOON_SIZE / 2
    angle = math.cos(2 * math.pi * moon_phase)
    rows: list[str] = []
    for row in range(MOON_SIZE):
        dy = row + 0.5 - radius
        reach = math.sqrt(max(0.0, radius * radius - dy * dy))
        line = ""
        for column in range(MOON_SIZE):
            dx = column + 0.5 - radius
            if dx * dx + dy * dy > (radius - 0.2) ** 2:
                line += " "
                continue
            edge = reach * angle
            lit = dx >= edge if moon_phase < FULL_MOON else dx <= -edge
            if not lit:
                line += "."
            elif (column, row) in CRATERS:
                line += "o"
            else:
                line += "#"
        rows.append(line)
    return rows


MOON_KINDS = ("#", "o", ".")
"""The kinds of cell of the moon: lit, a crater, the dark side."""


@functools.lru_cache(maxsize=16)
def _moon_cells(
    moon_phase: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """List the cells of the moon at a phase, row by row.

    Returns:
        tuple[np.ndarray, np.ndarray, np.ndarray]: The column, the row and
        the kind (an index of `MOON_KINDS`) of every cell that is drawn.

    """
    found = [
        (column, row, MOON_KINDS.index(cell))
        for row, line in enumerate(moon_bitmap(moon_phase))
        for column, cell in enumerate(line)
        if cell != " "
    ]
    columns, rows, kinds = (
        np.array(values, dtype=np.int64) for values in zip(*found, strict=True)
    )
    return columns, rows, kinds


def _star_table() -> np.ndarray:
    """Lay the stars out in columns, so a frame works them all out at once.

    Returns:
        np.ndarray: One row per star: across, up, brightness, size, twinkle
        rate, twinkle offset, and red, green and blue as shares of 1.

    """
    return np.array(
        [
            (
                star.across,
                star.up,
                star.brightness,
                star.size,
                star.rate,
                star.offset,
                *(c / 255 for c in star.tint),
            )
            for star in STARS
        ],
        dtype=np.float64,
    )


_STAR_COLUMNS = _star_table()


def _star_light(night: float, lift: float, clock: int) -> np.ndarray:
    """Tell how brightly each star shines.

    Returns:
        np.ndarray: The opacity of every star, from 0 to 1.

    """
    brightness, rate, offset = (
        _STAR_COLUMNS[:, 2],
        _STAR_COLUMNS[:, 4],
        _STAR_COLUMNS[:, 5],
    )
    wave = 0.5 + 0.5 * np.sin(clock * rate + offset)
    # A steady star (rate 0) keeps all its light, a twinkling one loses
    # some of it.
    light = brightness * np.where(rate != 0, 1.0 - TWINKLE_DEPTH * wave, 1.0)
    shining: np.ndarray = np.minimum(1.0, night * light * lift)
    return shining


def _draw_stars(
    batch: SpriteBatch,
    sky: tuple[float, float, float],
    night: float,
    lift: float,
    clock: int,
) -> None:
    """Draw the stars of a sky `(width, horizon_y, span)` high."""
    width, horizon_y, span = sky
    across, up, size = (_STAR_COLUMNS[:, i] for i in (0, 1, 3))
    y = horizon_y - 8 - up * span
    shown = (y >= 0) & (y <= horizon_y)
    # Whole screen pixels (`pixel=0`): in the interface's chunky pixels a
    # big star was one or two of them depending on where it stood.
    side = np.rint(size * (batch.ui_pixel / STAR_SIZE))
    colors = np.empty((len(STARS), 4), dtype=np.float64)
    colors[:, :3] = _STAR_COLUMNS[:, 6:]
    colors[:, 3] = _star_light(night, lift, clock)
    rects = np.stack((np.rint(across * width), np.rint(y), side, side), axis=1)
    batch.shapes(rects[shown], colors[shown], pixel=0)


def _draw_moon(
    batch: SpriteBatch,
    corner: tuple[int, int],
    moon_phase: float,
    brightness: tuple[float, float],
) -> None:
    """Draw the moon, a block at a time, with its top left at `corner`.

    `brightness` is how much brighter than the sky's colours it is made, and
    how opaque it is.
    """
    lift, night = brightness
    columns, rows, kinds = _moon_cells(moon_phase)
    # The colour and the strength of each of the kinds of cell.
    palette = np.empty((len(MOON_KINDS), 4), dtype=np.float64)
    for index, cell in enumerate(MOON_KINDS):
        color = tuple(min(255, round(c * lift)) for c in MOON_COLORS[cell])
        palette[index] = rgba(
            color, night * (DARK_SIDE_ALPHA if cell == "." else 1.0)
        )
    rects = np.empty((len(columns), 4), dtype=np.float64)
    rects[:, 0] = corner[0] + columns * MOON_CELL
    rects[:, 1] = corner[1] + rows * MOON_CELL
    rects[:, 2:] = MOON_CELL
    batch.shapes(rects, palette[kinds], pixel=0)


class SunDisc(NamedTuple):
    """Where the sky shader draws the sun's disc, and in what colours."""

    left: float
    """Screen x of the disc's left edge."""
    top: float
    """Screen y of the disc's top edge."""
    alpha: float
    """How much of the disc shows: it fades out as the sun sets."""
    core: Color
    rim: Color


def sun_disc(
    across: float, up: float, screen: tuple[int, int], horizon_y: float
) -> SunDisc | None:
    """Place the sun's disc where the glow of the sky centres.

    The sky shader draws it in blocks of `SUN_CELL` pixels, `SUN_SIZE` to a
    side, round, reddening near the horizon. It is part of the sky, so it
    rises and sets behind the hills and costs no draw call of its own.

    Args:
        across: Place across the screen, 0 to 1 (`sun_position`).
        up: Height of the sun, 1 at the top of the sky's path.
        screen: Screen size in pixels.
        horizon_y: Screen y of the sky's horizon.

    Returns:
        SunDisc | None: The disc, or `None` when the sun is out of sight.

    """
    if up <= SUN_HIDDEN_BELOW:
        return None
    span = sky_span(horizon_y, screen[1])
    size = SUN_SIZE * SUN_CELL
    left = round(across * screen[0] - size / 2)
    top = round(horizon_y - up * span - size / 2)
    if top > screen[1] or top + size < 0:
        return None
    red = min(max(1.0 - up / SUN_RED_BELOW, 0.0), 1.0)
    return SunDisc(
        left,
        top,
        min(1.0, (up - SUN_HIDDEN_BELOW) / -SUN_HIDDEN_BELOW),
        _mix(SUN_CORE, SUN_LOW_CORE, red),
        _mix(SUN_RIM, SUN_LOW_RIM, red),
    )


def draw_stars_and_moon(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
    batch: SpriteBatch,
    screen: tuple[int, int],
    horizon_y: float,
    day_phase: float,
    moon_phase: float = 0.5,
    clock: int = 0,
) -> None:
    """Draw stars and the moon over the sky, fading in with the night.

    Some stars twinkle with the `clock` (in ticks).

    `moon_phase` runs from 0 (new) through 0.5 (full) back to 1.

    Draws in screen space. `horizon_y` is the screen y of the horizon.
    """
    night = 1.0 - daylight(day_phase)
    if night <= 0.0:
        return
    width, _ = screen
    span = sky_span(horizon_y, screen[1])
    if span <= 0:
        return
    # The night tint darkens the sky too, so stars and the moon are drawn
    # brighter by what it takes away, and keep their colours.
    lift = 1.0 / (1.0 - MAX_DARKNESS * night)
    _draw_stars(batch, (width, horizon_y, span), night, lift, clock)
    spot = moon_spot(screen, horizon_y, day_phase)
    if spot is None:
        return
    size = MOON_SIZE * MOON_CELL
    corner = round(spot[0] - size / 2), round(spot[1] - size / 2)
    _draw_moon(batch, corner, moon_phase, (min(lift, MOON_LIFT), night))


def moon_spot(
    screen: tuple[int, int], horizon_y: float, day_phase: float
) -> tuple[float, float] | None:
    """Tell where the middle of the moon is on the screen.

    Returns:
        tuple[float, float] | None: Screen x and y, or `None` when the moon
        is below the horizon, off the sky or it is day.

    """
    if daylight(day_phase) >= 1.0:
        return None
    span = sky_span(horizon_y, screen[1])
    if span <= 0:
        return None
    across, up = sun_position((day_phase + 0.5) % 1.0)
    if up <= MOON_HIDDEN_BELOW:
        return None
    return across * screen[0], horizon_y - up * span


MOONLIGHT_CLEAR = 0.9
"""Share of the night tint taken away under a full moon, so it shines."""


def moonlit(
    pixels: np.ndarray,
    patch: tuple[float, float, float],
    moon_phase: float,
) -> np.ndarray:
    """Thin the night tint around the moon, so it is not dimmed to grey.

    The tint lies over the whole picture, the moon too, and would turn the
    brightest pixel a dull blue-grey. The tint is a pixel a tile, blended
    smoothly, so a patch of tiles around the moon is cleared of it.

    Args:
        pixels: `(h, w, 4)` night pixels, one a tile; left as they are.
        patch: Column and row of the moon in tiles (fractions allowed,
            counted from the middle of the first tile) and the radius in
            tiles that is cleared whole; it fades over one tile more.
        moon_phase: 0 for a new moon, 0.5 for a full one.

    Returns:
        np.ndarray: The pixels, as a copy with the patch cleared.

    """
    column, row, reach = patch
    lit = 0.5 - 0.5 * math.cos(2 * math.pi * moon_phase)
    height, width = pixels.shape[:2]
    rows = np.arange(height, dtype=np.float32)[:, None] - row
    columns = np.arange(width, dtype=np.float32)[None, :] - column
    weight = np.clip(reach + 1.0 - np.hypot(rows, columns), 0.0, 1.0)
    clear = MOONLIGHT_CLEAR * (0.3 + 0.7 * lit) * weight
    out = pixels.copy()
    out[..., 3] = (pixels[..., 3] * (1.0 - clear)).astype(np.uint8)
    return out
