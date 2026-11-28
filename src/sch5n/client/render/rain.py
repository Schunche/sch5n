# Copyright (c) 2026 Schunche
"""Rain on the screen: a gray veil and falling streaks."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from sch5n.client.render.batch import rgba
from sch5n.game.weather import noise

if TYPE_CHECKING:
    from sch5n.client.render.batch import SpriteBatch

MAX_STREAKS = 220
STREAK_COLOR = (170, 190, 230)
VEIL_COLOR = (36, 44, 64)
VEIL_ALPHA = 0.22
"""Opacity of the veil at full rain."""
STREAK_ALPHA = 0.75
FALL_SPEED = (14.0, 24.0)
STREAK_LENGTH = (9.0, 20.0)
SLANT = 0.18
"""Pixels a streak drifts sideways for each pixel it falls."""
SEED_Y, SEED_SPEED, SEED_LENGTH = 7919, 104729, 1299709


def draw_rain(
    batch: SpriteBatch,
    screen: tuple[int, int],
    amount: float,
    time: int,
    wind: tuple[float, float] = (0.0, 1.0),
) -> None:
    """Draw rain over the screen. Does nothing when it is dry.

    Args:
        batch: Where to queue the shapes.
        screen: Screen size in pixels.
        amount: How hard it rains, 0 to 1.
        time: Ticks, which move the streaks.
        wind: Wind strength, which bends the fall, and how dense the
            streaks are: 1 for a shower, more for a storm.

    """
    bend, density = wind
    if amount <= 0.01:  # ruff: ignore[magic-value-comparison]
        return
    w, h = screen
    batch.shape((0, 0, w, h), rgba(VEIL_COLOR, VEIL_ALPHA * amount))
    color = rgba(STREAK_COLOR, STREAK_ALPHA * amount)
    slant = SLANT + bend * 0.1
    for index in range(int(MAX_STREAKS * density * amount)):
        speed = FALL_SPEED[0] + noise(index + SEED_SPEED) * (
            FALL_SPEED[1] - FALL_SPEED[0]
        )
        length = STREAK_LENGTH[0] + noise(index + SEED_LENGTH) * (
            STREAK_LENGTH[1] - STREAK_LENGTH[0]
        )
        fall = (noise(index + SEED_Y) * h + time * speed) % (h + length)
        x = (noise(index) * (w + h * slant) + fall * slant) % (w + 20) - 10
        batch.shape((x, fall - length, 2, length), color)


FOG_COLOR = (200, 205, 212)
FOG_ALPHA = 0.5
FOG_BANDS = 6
"""Drifting patches of denser fog laid over the veil."""
CLOUD_COLOR = (50, 56, 70)
CLOUD_ALPHA = 0.14
"""Opacity of the gloom of an overcast sky at full cloud."""
FLASH_COLOR = (235, 240, 255)
FLASH_ALPHA = 0.7
MAX_FLAKES = 160
FLAKE_COLOR = (245, 248, 255)
FLAKE_SIZE = (2.0, 4.0)
FLAKE_FALL = (1.5, 3.5)
FLAKE_SWAY = 0.12
SEED_FLAKE_SIZE, SEED_FLAKE_PHASE = 15485863, 32452843
FOG_DRIFT = 0.15


def draw_snow(
    batch: SpriteBatch,
    screen: tuple[int, int],
    amount: float,
    time: int,
    wind: float = 0.0,
) -> None:
    """Draw drifting flakes over the screen. Does nothing when it is dry."""
    if amount <= 0.01:  # ruff: ignore[magic-value-comparison]
        return
    w, h = screen
    batch.shape((0, 0, w, h), rgba(VEIL_COLOR, VEIL_ALPHA * amount * 0.5))
    color = rgba(FLAKE_COLOR, 0.9 * amount)
    for index in range(int(MAX_FLAKES * amount)):
        size = FLAKE_SIZE[0] + noise(index + SEED_FLAKE_SIZE) * (
            FLAKE_SIZE[1] - FLAKE_SIZE[0]
        )
        speed = FLAKE_FALL[0] + noise(index + SEED_SPEED) * (
            FLAKE_FALL[1] - FLAKE_FALL[0]
        )
        phase = noise(index + SEED_FLAKE_PHASE) * math.tau
        fall = (noise(index + SEED_Y) * h + time * speed) % (h + size)
        sway = math.sin(time * 0.03 + phase) * w * FLAKE_SWAY * 0.1
        x = (noise(index) * w + sway + time * wind * 0.8) % (w + 20) - 10
        batch.shape((x, fall - size, size, size), color, pixel=0)


def draw_fog(
    batch: SpriteBatch,
    screen: tuple[int, int],
    amount: float,
    time: int,
) -> None:
    """Draw a pale haze with slow, denser patches. Nothing without fog."""
    if amount <= 0.01:  # ruff: ignore[magic-value-comparison]
        return
    w, h = screen
    batch.shape((0, 0, w, h), rgba(FOG_COLOR, FOG_ALPHA * amount))
    for band in range(FOG_BANDS):
        width = w * (0.5 + noise(band + SEED_FLAKE_SIZE) * 0.6)
        x = (noise(band) * (w + width) + time * FOG_DRIFT * (1 + band % 3)) % (
            w + width
        ) - width
        y = h * band / FOG_BANDS
        batch.shape(
            (x, y, width, h / FOG_BANDS * 1.6),
            rgba(FOG_COLOR, 0.18 * amount),
            pixel=0,
        )


def draw_cloud_gloom(
    batch: SpriteBatch, screen: tuple[int, int], amount: float
) -> None:
    """Darken the screen a little under an overcast sky."""
    if amount > 0.01:  # ruff: ignore[magic-value-comparison]
        w, h = screen
        batch.shape((0, 0, w, h), rgba(CLOUD_COLOR, CLOUD_ALPHA * amount))


def draw_flash(
    batch: SpriteBatch, screen: tuple[int, int], brightness: float
) -> None:
    """Flash the screen white for a lightning strike."""
    if brightness > 0.0:
        w, h = screen
        batch.shape((0, 0, w, h), rgba(FLASH_COLOR, FLASH_ALPHA * brightness))
