# Copyright (c) 2026 Schunche
"""Draw placeholder art for bottles, potions and the effect icons.

Run from the repository root: `uv run python dev/make_potions.py`.
"""

from __future__ import annotations

from pathlib import Path

import pygame

ROOT = Path(__file__).resolve().parent.parent / "assets/textures"
ITEM_SIZE = 16
EFFECT_SIZE = 10
BOTTLE_TOP = 2
"""Rows of empty space above the bottle."""

type Colour = tuple[int, int, int, int]

GLASS: Colour = (190, 220, 235, 255)
GLASS_EDGE: Colour = (110, 140, 160, 255)
CORK: Colour = (150, 100, 60, 255)
LIQUIDS: dict[str, Colour] = {
    "water_bottle": (70, 130, 220, 255),
    "regeneration_potion": (226, 72, 96, 255),
    "swiftness_potion": (90, 200, 230, 255),
    "leaping_potion": (110, 210, 90, 255),
    "featherfall_potion": (236, 236, 244, 255),
    "night_vision_potion": (120, 80, 200, 255),
}
"""Colour of the liquid in each filled bottle."""

OUTLINE = [
    "      ccc       ",
    "      ccc       ",
    "      geg       ",
    "      geg       ",
    "      geg       ",
    "     gggge      ",
    "    ggggggg     ",
    "   ggggggggg    ",
    "   gggggggge    ",
    "   gggggggge    ",
    "   gggggggge    ",
    "    ggggggge    ",
    "     ggggee     ",
]
"""The bottle: `c` cork, `g` glass or liquid, `e` edge."""
LIQUID_FROM = 7
"""First row of the bottle that holds liquid."""

EFFECT_COLOURS: dict[str, Colour] = {
    "regeneration": (226, 72, 96, 255),
    "swiftness": (90, 200, 230, 255),
    "leaping": (110, 210, 90, 255),
    "featherfall": (236, 236, 244, 255),
    "night_vision": (140, 100, 220, 255),
}
EFFECT_EDGE: Colour = (30, 24, 40, 255)
EFFECT_BACK: Colour = (50, 44, 66, 255)
EFFECT_SHAPES: dict[str, list[tuple[int, int, int, int]]] = {
    "regeneration": [(4, 2, 2, 6), (2, 4, 6, 2)],
    "swiftness": [(2, 2, 4, 1), (3, 4, 5, 1), (2, 6, 4, 1)],
    "leaping": [(4, 5, 2, 3), (3, 3, 4, 2), (4, 2, 2, 1)],
    "featherfall": [(5, 2, 1, 5), (4, 3, 1, 3), (6, 3, 1, 2), (4, 7, 2, 1)],
    "night_vision": [(2, 4, 6, 2), (3, 3, 4, 4)],
}
"""Rectangles that draw each icon, `(x, y, width, height)`."""


def bottle(liquid: Colour | None) -> pygame.Surface:
    """Draw a bottle, empty or holding a liquid.

    Returns:
        pygame.Surface: A 16x16 image.

    """
    image = pygame.Surface((ITEM_SIZE, ITEM_SIZE), pygame.SRCALPHA)
    for y, row in enumerate(OUTLINE):
        for x, char in enumerate(row):
            colour = {"c": CORK, "e": GLASS_EDGE, "g": GLASS}.get(char)
            if colour is None:
                continue
            if char == "g" and liquid is not None and y >= LIQUID_FROM:
                colour = liquid
            image.set_at((x, y + BOTTLE_TOP), colour)
    return image


def icon(kind: str) -> pygame.Surface:
    """Draw the small HUD icon of an effect.

    Returns:
        pygame.Surface: A 10x10 image.

    """
    image = pygame.Surface((EFFECT_SIZE, EFFECT_SIZE), pygame.SRCALPHA)
    image.fill(EFFECT_EDGE)
    image.fill(EFFECT_BACK, (1, 1, EFFECT_SIZE - 2, EFFECT_SIZE - 2))
    for rect in EFFECT_SHAPES[kind]:
        image.fill(EFFECT_COLOURS[kind], rect)
    if kind == "night_vision":
        image.fill(EFFECT_EDGE, (4, 4, 2, 2))  # the pupil
    return image


def main() -> None:
    """Write every picture."""
    items = ROOT / "item"
    pygame.image.save(bottle(None), str(items / "glass_bottle.png"))
    for name, liquid in LIQUIDS.items():
        pygame.image.save(bottle(liquid), str(items / f"{name}.png"))
    effects = ROOT / "effect"
    effects.mkdir(exist_ok=True)
    for kind in EFFECT_COLOURS:
        pygame.image.save(icon(kind), str(effects / f"{kind}.png"))


if __name__ == "__main__":
    main()
