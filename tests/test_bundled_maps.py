# Copyright (c) 2026 Schunche
"""The maps shipped with the game have no stray or floating tiles."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.utility import path
from sch5n.world.io import load_tilemap

if TYPE_CHECKING:
    from sch5n.game.content import Content

NAMES = ["map1", "procedural"]
SMALLEST_ISLAND = 20
"""Fewest tiles of a piece of land: anything smaller is a stray lump."""
LEAF_REACH = 3
"""Tiles a leaf may be from the log of its tree."""
AROUND = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]


def tiles(content: Content, name: str) -> dict[tuple[int, int], str]:
    """Read a bundled map.

    Returns:
        dict[tuple[int, int], str]: Block name of every tile.

    """
    tilemap = load_tilemap(path.MAPS_DIR / f"{name}.json", content.blocks)
    named: dict[tuple[int, int], str] = {}
    for x, y, block, _ in tilemap.iter_tiles():
        found = content.blocks.get(block)
        if found is not None:
            named[x, y] = found.name
    return named


def islands(found: dict[tuple[int, int], str]) -> list[set[tuple[int, int]]]:
    """Split the tiles into pieces that touch, corners included.

    Returns:
        list[set[tuple[int, int]]]: The pieces.

    """
    left = set(found)
    pieces = []
    while left:
        stack = [left.pop()]
        piece = set(stack)
        while stack:
            x, y = stack.pop()
            for dx, dy in AROUND:
                near = (x + dx, y + dy)
                if near in left:
                    left.remove(near)
                    piece.add(near)
                    stack.append(near)
        pieces.append(piece)
    return pieces


@pytest.mark.parametrize("name", NAMES)
def test_no_tile_floats_alone(content: Content, name: str) -> None:
    """Every tile belongs to a piece of land of some size."""
    found = tiles(content, name)
    assert all(len(p) >= SMALLEST_ISLAND for p in islands(found))


@pytest.mark.parametrize("name", NAMES)
def test_grass_and_trunks_stand_on_ground(content: Content, name: str) -> None:
    """Turf has ground under it, a trunk has turf or dirt, a leaf a log."""
    found = tiles(content, name)
    solid = {"dirt", "stone", "grass"}
    for (x, y), block in found.items():
        below = found.get((x, y + 1))
        if block == "grass":
            assert below in solid, (x, y)
        elif block == "oak_log":
            assert below in {*solid, "oak_log"}, (x, y)
        elif block.endswith("_leaf"):
            assert any(
                found.get((x + dx, y + dy), "").startswith("oak_log")
                for dx in range(-LEAF_REACH, LEAF_REACH + 1)
                for dy in range(-LEAF_REACH, LEAF_REACH + 1)
            ), (x, y)
