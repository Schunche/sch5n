# Copyright (c) 2026 Schunche
"""Draw placeholder art for the grappling hook.

Writes `item/grappling_hook.png` (the item, a hook on a coil of string) and
`projectile/grappling_hook.png` (the hook head in flight, pointing right).
Run from the repo root: `uv run python dev/make_grappling_hook.py`.
"""

import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame

TEXTURES = Path(__file__).resolve().parent.parent / "assets" / "textures"
SIZE = 16
IRON = (176, 180, 190, 255)
DARK = (96, 100, 112, 255)
ROPE = (200, 168, 112, 255)
ROPE_DARK = (148, 118, 72, 255)


def put(
    image: pygame.Surface,
    points: list[tuple[int, int]],
    color: tuple[int, int, int, int],
) -> None:
    """Colour pixels."""
    for point in points:
        image.set_at(point, color)


def item() -> pygame.Surface:
    """Draw the item: an iron claw on top and string coiled below.

    Returns:
        pygame.Surface: A 16x16 picture.

    """
    image = pygame.Surface((SIZE, SIZE), pygame.SRCALPHA)
    # The claw: a shaft with two curved tines.
    put(image, [(8, y) for y in range(2, 9)], IRON)
    put(image, [(4, 3), (4, 4), (5, 5), (6, 6), (7, 7)], IRON)
    put(image, [(12, 3), (12, 4), (11, 5), (10, 6), (9, 7)], IRON)
    put(image, [(3, 2), (13, 2), (8, 1)], DARK)
    put(image, [(7, 8), (9, 8)], DARK)
    # The string, coiled.
    for x in range(5, 12):
        put(image, [(x, 10), (x, 14)], ROPE if x % 2 else ROPE_DARK)
    for y in range(10, 15):
        put(image, [(5, y), (11, y)], ROPE if y % 2 else ROPE_DARK)
    put(image, [(8, 9), (8, 12)], ROPE_DARK)
    return image


def head() -> pygame.Surface:
    """Draw the hook head in flight, pointing right.

    Returns:
        pygame.Surface: A 16x16 picture.

    """
    image = pygame.Surface((SIZE, SIZE), pygame.SRCALPHA)
    # A shank along the middle, with two barbs that sweep back.
    put(image, [(x, 8) for x in range(3, 14)], IRON)
    put(image, [(x, 7) for x in range(3, 6)], DARK)
    put(image, [(14, 8), (15, 8)], DARK)
    put(image, [(11, 7), (10, 6), (9, 5), (8, 4)], IRON)
    put(image, [(11, 9), (10, 10), (9, 11), (8, 12)], IRON)
    put(image, [(8, 3), (8, 13)], DARK)
    put(image, [(2, 8), (1, 8)], ROPE)
    return image


def main() -> None:
    """Write both pictures."""
    pygame.image.save(item(), str(TEXTURES / "item" / "grappling_hook.png"))
    pygame.image.save(
        head(), str(TEXTURES / "projectile" / "grappling_hook.png")
    )


if __name__ == "__main__":
    main()
