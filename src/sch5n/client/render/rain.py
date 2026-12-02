# Copyright (c) 2026 Schunche
"""Rain on the screen: a gray veil and falling streaks."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, NamedTuple

import numpy as np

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


class _Table:
    """The fixed random values of the first streaks or flakes, made once."""

    def __init__(self, seeds: tuple[int, ...]) -> None:
        """Remember which seeds each streak takes a value from."""
        self.seeds = seeds
        self.lists: list[list[float]] = [[] for _ in seeds]
        self.arrays: list[np.ndarray] = [np.empty(0) for _ in seeds]

    def upto(self, count: int) -> list[list[float]]:
        """Make sure the first `count` streaks have their values.

        Returns:
            list[list[float]]: At least `count` values for each seed.

        """
        have = len(self.lists[0])
        if count > have:
            made = max(count, 2 * have)
            for values, seed in zip(self.lists, self.seeds, strict=True):
                values.extend(noise(i + seed) for i in range(have, made))
            self.arrays = [np.array(values) for values in self.lists]
        return self.lists


_STREAKS = _Table((0, SEED_Y, SEED_SPEED, SEED_LENGTH))


class Floor(NamedTuple):
    """Where the ground or a roof stops the rain, column by column."""

    left: float
    """Screen x of the left edge of the first column."""
    step: float
    """Screen width of a column."""
    y: np.ndarray
    """Screen y of the topmost solid tile of each column, `inf` if none."""

    def at(self, x: np.ndarray) -> np.ndarray:
        """Find where the rain stops at some screen x.

        Returns:
            np.ndarray: Screen y of the floor under each x.

        """
        index = np.floor((x - self.left) / self.step).astype(np.int64)
        return self.y[np.clip(index, 0, len(self.y) - 1)]

    def land(self, streaks: np.ndarray) -> np.ndarray:
        """Let streaks end on the ground.

        The head of a streak stops there, its tail follows, and it is gone
        once all of it is under.

        Args:
            streaks: Rows of `x, y, width, height`.

        Returns:
            np.ndarray: The streaks that are left, cut short at the floor.

        """
        cut = streaks.copy()
        foot = np.minimum(
            streaks[:, 1] + streaks[:, 3], self.at(streaks[:, 0])
        )
        cut[:, 3] = foot - streaks[:, 1]
        return cut[cut[:, 3] > 0.0]


def draw_rain(  # ruff: ignore[too-many-arguments, too-many-locals, too-many-positional-arguments]
    batch: SpriteBatch,
    screen: tuple[int, int],
    amount: float,
    time: int,
    wind: tuple[float, float] = (0.0, 1.0),
    floor: Floor | None = None,
) -> None:
    """Draw rain over the screen. Does nothing when it is dry.

    Args:
        batch: Where to queue the shapes.
        screen: Screen size in pixels.
        amount: How hard it rains, 0 to 1.
        time: Ticks, which move the streaks.
        wind: Wind strength, which bends the fall, and how dense the
            streaks are: 1 for a shower, more for a storm.
        floor: Where the ground is, so a streak ends on it instead of
            falling through the earth; `None` lets it fall everywhere.

    """
    bend, density = wind
    if amount <= 0.01:  # ruff: ignore[magic-value-comparison]
        return
    w, h = screen
    batch.shape((0, 0, w, h), rgba(VEIL_COLOR, VEIL_ALPHA * amount))
    color = rgba(STREAK_COLOR, STREAK_ALPHA * amount)
    slant = SLANT + bend * 0.1
    count = int(MAX_STREAKS * density * amount)
    if count <= 0:
        return
    _STREAKS.upto(count)
    across, down, pace, size = (values[:count] for values in _STREAKS.arrays)
    speed = FALL_SPEED[0] + pace * (FALL_SPEED[1] - FALL_SPEED[0])
    length = STREAK_LENGTH[0] + size * (STREAK_LENGTH[1] - STREAK_LENGTH[0])
    fall = (down * h + time * speed) % (h + length)
    x = (across * (w + h * slant) + fall * slant) % (w + 20) - 10
    streaks = np.stack((x, fall - length, np.full(count, 2.0), length), axis=1)
    if floor is not None:
        streaks = floor.land(streaks)
    batch.shapes(streaks, color)


FOG_COLOR = (200, 205, 212)
FOG_ALPHA = 0.5
FOG_BANDS = 6
"""Drifting patches of denser fog laid over the veil."""
FOG_LAYERS = 6
"""Pills a patch is built of, from its feathered edge to its core."""
FOG_FEATHER = 0.9
"""How far a patch's faintest layer reaches past its core, in patch heights."""
FOG_BAND_ALPHA = 0.30
"""Opacity of a patch's middle, all layers together, at full fog."""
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
_FLAKES = _Table((0, SEED_Y, SEED_SPEED, SEED_FLAKE_SIZE, SEED_FLAKE_PHASE))


def draw_snow(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
    batch: SpriteBatch,
    screen: tuple[int, int],
    amount: float,
    time: int,
    wind: float = 0.0,
    floor: Floor | None = None,
) -> None:
    """Draw drifting flakes over the screen. Does nothing when it is dry.

    With a `floor`, a flake is gone once it reaches the ground.
    """
    if amount <= 0.01:  # ruff: ignore[magic-value-comparison]
        return
    w, h = screen
    batch.shape((0, 0, w, h), rgba(VEIL_COLOR, VEIL_ALPHA * amount * 0.5))
    color = rgba(FLAKE_COLOR, 0.9 * amount)
    count = int(MAX_FLAKES * amount)
    _FLAKES.upto(count)
    across, down, pace, big, phases = (
        values[:count] for values in _FLAKES.arrays
    )
    size = FLAKE_SIZE[0] + big * (FLAKE_SIZE[1] - FLAKE_SIZE[0])
    speed = FLAKE_FALL[0] + pace * (FLAKE_FALL[1] - FLAKE_FALL[0])
    fall = (down * h + time * speed) % (h + size)
    sway = np.sin(time * 0.03 + phases * math.tau) * w * FLAKE_SWAY * 0.1
    x = (across * w + sway + time * wind * 0.8) % (w + 20) - 10
    # One lookup of the ground for all of the flakes, not one each.
    gone = np.zeros(count, dtype=bool) if floor is None else fall > floor.at(x)
    for index in np.flatnonzero(~gone):
        batch.shape(
            (x[index], fall[index] - size[index], size[index], size[index]),
            color,
            pixel=0,
        )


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
        height = h / FOG_BANDS * 1.6
        y = h * band / FOG_BANDS
        # Nested pills, each a little smaller than the last, so a patch
        # thickens towards its middle instead of ending on a hard edge.
        for layer in range(FOG_LAYERS):
            grow = (1 - layer / FOG_LAYERS) * FOG_FEATHER * height
            batch.shape(
                (x - grow, y - grow, width + 2 * grow, height + 2 * grow),
                rgba(FOG_COLOR, FOG_BAND_ALPHA * amount / FOG_LAYERS),
                radius=(height + 2 * grow) / 2,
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
