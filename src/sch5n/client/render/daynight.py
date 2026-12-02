# Copyright (c) 2026 Schunche
"""Day and night: the sky's colors and the dark over the world."""

from __future__ import annotations

import math
import random
from typing import TYPE_CHECKING, NamedTuple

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


def _draw_stars(
    batch: SpriteBatch,
    sky: tuple[float, float, float],
    night: float,
    lift: float,
    clock: int,
) -> None:
    """Draw the stars of a sky `(width, horizon_y, span)` high."""
    width, horizon_y, span = sky
    scale = batch.ui_pixel / STAR_SIZE
    for star in STARS:
        y = horizon_y - 8 - star.up * span
        if y < 0 or y > horizon_y:
            continue
        light = star.brightness
        if star.rate:
            wave = 0.5 + 0.5 * math.sin(clock * star.rate + star.offset)
            light *= 1.0 - TWINKLE_DEPTH * wave
        # Whole screen pixels (`pixel=0`): in the interface's chunky pixels a
        # big star was one or two of them depending on where it stood.
        side = round(star.size * scale)
        batch.shape(
            (round(star.across * width), round(y), side, side),
            rgba(star.tint, min(1.0, night * light * lift)),
            pixel=0,
        )


def sun_bitmap() -> list[str]:
    """Draw the sun as blocks.

    Returns:
        list[str]: Rows of `SUN_SIZE` characters: `#` the core, `o` the
        rim and a space outside the sun.

    """
    radius = SUN_SIZE / 2
    rows: list[str] = []
    for row in range(SUN_SIZE):
        line = ""
        for column in range(SUN_SIZE):
            dist = math.hypot(column + 0.5 - radius, row + 0.5 - radius)
            if dist > radius - 0.1:
                line += " "
            elif dist > radius - 1.2:
                line += "o"
            else:
                line += "#"
        rows.append(line)
    return rows


def draw_sun(
    batch: SpriteBatch,
    screen: tuple[int, int],
    horizon_y: float,
    day_phase: float,
) -> None:
    """Draw the sun as a blocky disc where the glow of the sky centres.

    It reddens near the horizon and is drawn before the hills, so it rises
    and sets behind them. Draws in screen space.
    """
    across, up = sun_position(day_phase)
    if up <= SUN_HIDDEN_BELOW:
        return
    span = sky_span(horizon_y, screen[1])
    size = SUN_SIZE * SUN_CELL
    left = round(across * screen[0] - size / 2)
    top = round(horizon_y - up * span - size / 2)
    if top > screen[1] or top + size < 0:
        return
    red = min(max(1.0 - up / SUN_RED_BELOW, 0.0), 1.0)
    alpha = min(1.0, (up - SUN_HIDDEN_BELOW) / -SUN_HIDDEN_BELOW)
    colors = {
        "#": _mix(SUN_CORE, SUN_LOW_CORE, red),
        "o": _mix(SUN_RIM, SUN_LOW_RIM, red),
    }
    for row, line in enumerate(sun_bitmap()):
        for column, cell in enumerate(line):
            if cell == " ":
                continue
            batch.shape(
                (
                    left + column * SUN_CELL,
                    top + row * SUN_CELL,
                    SUN_CELL,
                    SUN_CELL,
                ),
                rgba(colors[cell], alpha),
                pixel=0,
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
    moon_across, moon_up = sun_position((day_phase + 0.5) % 1.0)
    if moon_up <= MOON_HIDDEN_BELOW:
        return
    moon_lift = min(lift, MOON_LIFT)
    y = horizon_y - moon_up * span
    size = MOON_SIZE * MOON_CELL
    left, top = round(moon_across * width - size / 2), round(y - size / 2)
    for row, line in enumerate(moon_bitmap(moon_phase)):
        for column, cell in enumerate(line):
            if cell == " ":
                continue
            color = tuple(
                min(255, round(c * moon_lift)) for c in MOON_COLORS[cell]
            )
            batch.shape(
                (
                    left + column * MOON_CELL,
                    top + row * MOON_CELL,
                    MOON_CELL,
                    MOON_CELL,
                ),
                rgba(color, night * (DARK_SIDE_ALPHA if cell == "." else 1.0)),
                pixel=0,
            )
