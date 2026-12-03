# Copyright (c) 2026 Schunche
"""The furnace screen: a flame that burns down and an arrow that fills."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from sch5n.client.render.batch import rgba
from sch5n.i18n import tr
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from sch5n.client.render.batch import SpriteBatch
    from sch5n.game.content import SmeltSpec
    from sch5n.game.inventory import ItemStack

FLAME = (
    "...1...",
    "..111..",
    ".11211.",
    ".12221.",
    "1122211",
    "1223221",
    "1233321",
    ".12321.",
    "..111..",
)
"""The flame, one digit per pixel: 1 red, 2 orange, 3 yellow."""
FLAME_COLORS = {
    "1": (200, 60, 30),
    "2": (240, 140, 40),
    "3": (255, 225, 110),
}
ARROW = (
    "......#....",
    "......##...",
    "......###..",
    "###########",
    "###########",
    "###########",
    "......###..",
    "......##...",
    "......#....",
)
"""The arrow, drawn like the crafting one."""
COLD = (60, 52, 70)
"""What an empty flame or an unfilled arrow looks like."""
COLD_LIT = (105, 95, 120)
"""The unfilled part of the arrow while the mouse is on it."""
HOT = (255, 170, 50)
EMBERS = 4
EMBER_RISE = 3.0
"""Seconds an ember takes to float up and fade."""
FLICKER_RATE = 7.0


def _flame_rows(percent: int) -> int:
    """Count the rows of the flame, from the bottom, that are still lit.

    Returns:
        int: Zero when there is no fuel.

    """
    if percent <= 0:
        return 0
    return max(1, math.ceil(len(FLAME) * percent / 100))


def draw_flame(
    batch: SpriteBatch,
    center: tuple[float, float],
    cell: float,
    percent: int,
    now: float,
) -> None:
    """Draw the flame, lit from the bottom up as much as fuel is left.

    A lit flame sways at the tip and sends embers up.
    """
    width, height = len(FLAME[0]), len(FLAME)
    left = center[0] - width * cell / 2
    top = center[1] - height * cell / 2
    lit = _flame_rows(percent)
    sway = int(now * FLICKER_RATE) % 3 - 1 if lit else 0
    for row, line in enumerate(FLAME):
        glowing = row >= height - lit
        for column, digit in enumerate(line):
            if digit == ".":
                continue
            shift = sway if row == 0 and glowing else 0
            color = FLAME_COLORS[digit] if glowing else COLD
            batch.shape(
                (left + (column + shift) * cell, top + row * cell, cell, cell),
                rgba(color),
                pixel=0,
            )
    if lit:
        _embers(batch, (center[0], top), cell, now)


def _embers(
    batch: SpriteBatch, origin: tuple[float, float], cell: float, now: float
) -> None:
    """Draw sparks that float up from the flame and fade."""
    for index in range(EMBERS):
        phase = (now / EMBER_RISE + index / EMBERS) % 1.0
        drift = math.sin(now * 2.0 + index * 2.1) * cell * 1.5
        x = origin[0] + ((index * 5) % 7 - 3) * cell * 0.7 + drift
        y = origin[1] - phase * cell * 7
        batch.shape(
            (x, y, cell * 0.8, cell * 0.8),
            rgba(HOT, 1.0 - phase),
            pixel=0,
        )


def draw_arrow(
    batch: SpriteBatch,
    center: tuple[float, float],
    cell: float,
    percent: int,
    *,
    lit: bool = False,
) -> None:
    """Draw the arrow, filled from the left as much as is smelted.

    `lit` brightens the unfilled part, for the mouse being on it.
    """
    width, height = len(ARROW[0]), len(ARROW)
    left = center[0] - width * cell / 2
    top = center[1] - height * cell / 2
    filled = width * max(0, min(100, percent)) / 100
    for row, line in enumerate(ARROW):
        for column, mark in enumerate(line):
            if mark != "#":
                continue
            color = HOT if column < filled else COLD_LIT if lit else COLD
            batch.shape(
                (left + column * cell, top + row * cell, cell, cell),
                rgba(color),
                pixel=0,
            )


def arrow_rect(slots: tuple[Rect, Rect, Rect], cell: float) -> Rect:
    """Find the arrow between the ore and the result, for clicking.

    Returns:
        Rect: Its box on screen.

    """
    ore, _fuel, result = slots
    width, height = len(ARROW[0]) * cell, len(ARROW) * cell
    return Rect(
        (ore.right + result.x) / 2 - width / 2,
        result.y + result.h / 2 - height / 2,
        width,
        height,
    )


def draw_furnace(  # ruff: ignore[too-many-arguments]
    batch: SpriteBatch,
    slots: tuple[Rect, Rect, Rect],
    cell: float,
    state: tuple[int, int],
    now: float,
    *,
    arrow_lit: bool = False,
) -> None:
    """Draw the flame between ore and fuel and the arrow to the result."""
    ore, fuel, result = slots
    fuel_left, progress = state
    draw_flame(
        batch,
        (ore.x + ore.w / 2, (ore.bottom + fuel.y) / 2),
        cell,
        fuel_left,
        now,
    )
    draw_arrow(
        batch,
        ((ore.right + result.x) / 2, result.y + result.h / 2),
        cell,
        progress,
        lit=arrow_lit,
    )


def stall(
    slots: Sequence[ItemStack | None],
    smelting: Mapping[str, SmeltSpec],
    *,
    burning: bool,
) -> str | None:
    """Tell why a furnace with something in it is not getting on.

    The server says nothing: the arrow just stays empty. The rules are
    those of `game.smelting`: the input needs a recipe and room in the
    result slot for what it makes, and a cold furnace needs fuel to light.

    Returns:
        str | None: A short sentence, or `None` when the furnace is empty or
        working.

    """
    source, fuel, result = slots[0], slots[1], slots[2]
    if source is None:
        return None
    smelt = smelting.get(source.item.name)
    if smelt is None:
        return tr("This cannot be smelted")
    if result is not None and (
        result.item.name != smelt.result.item
        or result.room < smelt.result.amount
    ):
        return tr("Take the result out first")
    if not burning and (fuel is None or fuel.item.spec.fuel <= 0):
        return tr("Add fuel to start smelting")
    return None
