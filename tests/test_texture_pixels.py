# Copyright (c) 2026 Schunche
"""No stray pixels: odd alpha, lone specks, frames of different sizes."""

from __future__ import annotations

import re
from collections import defaultdict

import numpy as np

from tests.test_art_style import (
    ART_GRID_LIMIT,
    ART_PIXEL,
    TEXTURES,
    checked_files,
    pixels,
    relative,
)

SEE_THROUGH = (
    "particle/bubble/",
    "particle/dust/",
    "particle/splash/",
    "particle/torch_smoke/",
    "tile/glass/",
    "tile/water/",
    "wall/glass_backwall/",
)
"""Pictures that are meant to be half see-through: glass, water, spray. Every
other pixel is either there or not, so no picture has a pale fringe."""
LEGS = {
    "mob/crab/walk/0.png",
    "mob/crab_blue/walk/0.png",
    "mob/crab_sand/walk/0.png",
}
"""A crab's walk frame lifts one foot clear of the body: the one lone pixel
that is meant."""
OPAQUE = 255
"""Alpha of a pixel that is fully there."""
FRAME = re.compile(r"^\d+\.png$")


def art(file_pixels: np.ndarray) -> np.ndarray:
    """Cut a picture down to its art grid.

    Returns:
        np.ndarray: The pixels, one per art pixel.

    """
    height, width = file_pixels.shape[:2]
    if width <= ART_GRID_LIMIT and height <= ART_GRID_LIMIT:
        return file_pixels
    return file_pixels[::ART_PIXEL, ::ART_PIXEL]


def lonely(file_pixels: np.ndarray) -> int:
    """Count the art pixels that have nothing at all around them.

    Returns:
        int: Pixels that are there while their eight neighbours are not.

    """
    there = np.pad(art(file_pixels)[..., 3] > 0, 1)
    height, width = there.shape[0] - 2, there.shape[1] - 2
    around = sum(
        there[1 + dy : 1 + dy + height, 1 + dx : 1 + dx + width]
        for dy in (-1, 0, 1)
        for dx in (-1, 0, 1)
        if (dy, dx) != (0, 0)
    )
    return int((there[1:-1, 1:-1] & (around == 0)).sum())


def test_only_water_glass_and_spray_are_half_see_through() -> None:
    """A pixel is opaque or gone, so nothing has a ghostly fringe."""
    odd = []
    for file in checked_files():
        name = relative(file)
        alpha = pixels(file)[..., 3]
        if ((alpha > 0) & (alpha < OPAQUE)).any() and not name.startswith(
            SEE_THROUGH
        ):
            odd.append(name)
    assert not odd


def test_no_picture_has_a_lone_pixel() -> None:
    """A speck with nothing next to it reads as a stray pixel in the world."""
    lone = {}
    for file in checked_files():
        name = relative(file)
        count = lonely(pixels(file))
        if count and name not in LEGS:
            lone[name] = count
    assert not lone


def test_the_frames_of_an_animation_are_one_size() -> None:
    """Numbered frames in a folder (walk 0, 1, ...) share their size."""
    sizes: dict[str, set[tuple[int, ...]]] = defaultdict(set)
    for file in TEXTURES.rglob("*.png"):
        if FRAME.match(file.name) and relative(file).split("/")[0] == "mob":
            sizes[relative(file.parent)].add(pixels(file).shape)
    assert sizes
    assert {
        folder for folder, found in sizes.items() if len(found) > 1
    } == set()
