# Copyright (c) 2026 Schunche
"""The shapes of buried vaults: small sealed rooms around a treasure chest.

A design is a handful of tile offsets from the outer top left corner of the
vault, so it can be drawn with any wall material. Everything is worked out
from a stream of dice, which the terrain feeds with hashes, so a vault comes
out the same whenever and wherever it is made.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

Tile = tuple[int, int]
"""An offset (column, row) from the outer top left corner of a vault."""

PLAIN, PEDESTAL, TWIN, HOLLOW, CRYPT = range(5)
"""The kinds of vault."""
KINDS = 5
RIBBED_HEIGHT = 3
"""Rows of a vault room tall enough for ribs under its roof."""
"""How many kinds of vault there are."""
DOOR_SIDES = (0, 2)
"""Fewest and most rows the second room of a twin vault sits lower."""
LIGHT_GAP = 3
"""Columns between a vault's crystal and its chest, at least."""


class Dice:
    """A stream of whole numbers made from hashes."""

    def __init__(self, bits_for: Callable[[int], int]) -> None:
        """Draw from `bits_for`, which turns a count of draws into bits."""
        self._bits_for = bits_for
        self._draws = 0

    def between(self, low: int, high: int) -> int:
        """Draw a number.

        Returns:
            int: A whole number from `low` to `high`, both included.

        """
        bits = self._bits_for(self._draws)
        self._draws += 1
        return low + bits % (high - low + 1)


@dataclass(frozen=True, slots=True)
class VaultDesign:
    """What a vault looks like, from the inside."""

    air: frozenset[Tile]
    """Free tiles inside the walls."""
    solid: frozenset[Tile]
    """Wall tiles standing inside, like a pedestal under the chest."""
    chest: Tile
    light: Tile | None
    """A dim crystal under the ceiling, far from the chest; most vaults
    have none, so that nothing gives them away."""


def _rows(
    spans: dict[int, tuple[int, int]],
) -> frozenset[Tile]:
    """Turn spans of columns per row into tiles.

    Returns:
        frozenset[Tile]: Every tile in a span.

    """
    return frozenset(
        (x, y)
        for y, (left, right) in spans.items()
        for x in range(left, right + 1)
    )


def _plain(dice: Dice) -> VaultDesign:
    """One plain room, wide or tall.

    Returns:
        VaultDesign: Its tiles, from the dice.

    """
    wide, high = dice.between(5, 11), dice.between(3, 5)
    air = _rows(dict.fromkeys(range(1, high + 1), (1, wide)))
    return VaultDesign(air, frozenset(), (dice.between(1, wide), high), None)


def _pedestal(dice: Dice) -> VaultDesign:
    """Make a room with its chest on a pedestal of wall.

    Returns:
        VaultDesign: Its tiles, from the dice.

    """
    wide, high = dice.between(5, 9), dice.between(4, 6)
    stand = dice.between(2, wide - 1)
    tall = dice.between(1, 2)
    broad = dice.between(0, 1)
    air = _rows(dict.fromkeys(range(1, high + 1), (1, wide)))
    solid = frozenset(
        (stand + dx, high - dy)
        for dy in range(tall)
        for dx in range(-broad, broad + 1)
    )
    return VaultDesign(air - solid, solid, (stand, high - tall), None)


def _twin(dice: Dice) -> VaultDesign:
    """Two rooms side by side, one a little lower, joined by a doorway.

    Returns:
        VaultDesign: Its tiles, from the dice.

    """
    first_wide, first_high = dice.between(3, 6), dice.between(3, 4)
    second_wide, second_high = dice.between(3, 6), dice.between(3, 5)
    drop = dice.between(*DOOR_SIDES)
    first = _rows(dict.fromkeys(range(1, first_high + 1), (1, first_wide)))
    start = first_wide + 2
    second = _rows(
        dict.fromkeys(
            range(1 + drop, second_high + drop + 1),
            (start, start + second_wide - 1),
        )
    )
    door = (first_wide + 1, min(first_high, second_high + drop))
    in_first = dice.between(0, 1) == 0
    if in_first:
        chest = (dice.between(1, first_wide), first_high)
    else:
        chest = (
            dice.between(start, start + second_wide - 1),
            second_high + drop,
        )
    return VaultDesign(first | second | {door}, frozenset(), chest, None)


def _hollow(dice: Dice) -> VaultDesign:
    """Make a ragged hollow, like a pocket of the rock that was cleared.

    Returns:
        VaultDesign: Its tiles, from the dice.

    """
    wide, high = dice.between(7, 11), dice.between(3, 5)
    spans: dict[int, tuple[int, int]] = {}
    for y in range(1, high + 1):
        spans[y] = (1 + dice.between(0, 2), wide - dice.between(0, 2))
    left = max(spans[high][0], spans[high - 1][0])
    right = min(spans[high][1], spans[high - 1][1])
    chest = (dice.between(left, right), high)
    return VaultDesign(_rows(spans), frozenset(), chest, None)


def _crypt(dice: Dice) -> VaultDesign:
    """Make a long, low passage with its chest at one end and ribs.

    Returns:
        VaultDesign: Its tiles, from the dice.

    """
    wide, high = dice.between(9, 15), dice.between(2, 3)
    ribs = (
        frozenset(
            (x, 1) for x in range(3, wide - 1, 3) if dice.between(0, 1) == 0
        )
        if high == RIBBED_HEIGHT
        else frozenset()
    )
    end = 1 if dice.between(0, 1) == 0 else wide
    air = _rows(dict.fromkeys(range(1, high + 1), (1, wide))) - ribs
    return VaultDesign(air, ribs, (end, high), None)


def _lit(design: VaultDesign, dice: Dice) -> VaultDesign:
    """Hang a crystal under the ceiling, far from the chest, if there is one.

    Returns:
        VaultDesign: The design, with its light, or without if the room has
        no spot for one.

    """
    chest_x = design.chest[0]
    top = min(y for _, y in design.air)
    spots = sorted(
        tile
        for tile in design.air
        if tile[1] == top and abs(tile[0] - chest_x) >= LIGHT_GAP
    )
    if not spots:
        return design
    spot = spots[dice.between(0, len(spots) - 1)]
    return VaultDesign(design.air, design.solid, design.chest, spot)


def design_vault(dice: Dice, *, lit: bool) -> VaultDesign:
    """Come up with a vault of one of the `KINDS`.

    Returns:
        VaultDesign: Its tiles; `lit` decides whether it gets a dim crystal.

    """
    kind = dice.between(0, KINDS - 1)
    design = (_plain, _pedestal, _twin, _hollow, _crypt)[kind](dice)
    return _lit(design, dice) if lit else design


def walls_around(design: VaultDesign) -> frozenset[Tile]:
    """Find the wall tiles that close a design in, diagonals included.

    Returns:
        frozenset[Tile]: Every tile next to the room that is not free.

    """
    around = {
        (x + dx, y + dy)
        for x, y in design.air
        for dx in (-1, 0, 1)
        for dy in (-1, 0, 1)
    }
    return frozenset(around - design.air) | design.solid
