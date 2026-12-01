# Copyright (c) 2026 Schunche
"""Ores are veins drawn over the rock they sit in."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.client.render.veins import REACH, VeinTable, host_ids, vein_image
from sch5n.world import strata

if TYPE_CHECKING:
    from sch5n.game.content import Content

GREY = (100, 100, 110, 255)
GOLD = (220, 180, 40, 255)
SIDE = 9
ORES = 8


def table(content: Content) -> VeinTable:
    """Make the table of the real ores, without pictures.

    Returns:
        VeinTable: The table.

    """
    return VeinTable.build(
        content.blocks, np.zeros((len(content.blocks), 1, 4))
    )


def test_the_vein_is_what_the_host_does_not_have() -> None:
    """Pixels in a host colour turn see-through; the ore's own stay."""
    rock = np.zeros((2, 2, 4), dtype=np.uint8)
    rock[:] = GREY
    ore = rock.copy()
    ore[0, 1] = GOLD
    vein = vein_image(ore, [rock])
    assert vein[0, 1].tolist() == list(GOLD)
    assert (vein[0, 0] == 0).all()
    assert (vein[1] == 0).all()


def test_every_ore_may_sit_in_the_rocks_veins_are_made_in(
    content: Content,
) -> None:
    """The world and the renderer agree on which rocks hold ore."""
    ores = [b for b in content.blocks if b.spec.hosts]
    assert len(ores) == ORES
    for ore in ores:
        assert ore.spec.hosts == strata.HOSTS


def test_the_host_is_the_rock_with_most_tiles_around(content: Content) -> None:
    """Ties and empty surroundings go to the first rock of the list."""
    blocks = content.blocks
    sandstone, stone, gold = (
        blocks.id_of(n) for n in ("sandstone", "stone", "gold")
    )
    ids = np.zeros((SIDE, SIDE), dtype=np.uint16)
    middle = SIDE // 2
    ids[middle, middle] = gold
    veins = table(content)
    assert host_ids(veins, ids)[middle, middle] == stone
    ids[middle - 1 : middle + 2, middle - 1 : middle + 2] = sandstone
    ids[middle, middle] = gold
    assert host_ids(veins, ids)[middle, middle] == sandstone
    # Near rock counts more than a ring of the other kind further out.
    ids[:] = stone
    ids[middle - 1 : middle + 2, middle - 1 : middle + 2] = sandstone
    ids[middle, middle] = gold
    assert host_ids(veins, ids)[middle, middle] == sandstone


def test_a_vein_at_the_border_is_left_alone(content: Content) -> None:
    """Too little is known around it to choose."""
    gold = content.blocks.id_of("gold")
    ids = np.zeros((SIDE, SIDE), dtype=np.uint16)
    ids[REACH - 1, 4] = gold
    assert host_ids(table(content), ids)[REACH - 1, 4] == gold


def test_the_host_of_a_broken_ore_is_read_from_the_tiles_around_it(
    content: Content,
) -> None:
    """An ore tile gone from the map still has the rock it sat in."""
    from sch5n.game.ore_host import ore_host  # ruff: ignore[import-outside-top-level]
    from sch5n.world.tilemap import TileMap  # ruff: ignore[import-outside-top-level]

    tiles = TileMap(content.blocks)
    iron = content.blocks.id_of("iron")
    sandstone = content.blocks.id_of("sandstone")
    stone = content.blocks.id_of("stone")
    for x in range(-2, 3):
        for y in range(-2, 3):
            tiles.set(x, y, sandstone)
    tiles.set(2, 2, stone)
    tiles.set(0, 0, 0)
    assert ore_host(content.blocks, tiles, (0, 0), iron) == sandstone
    assert ore_host(content.blocks, tiles, (0, 0), stone) == 0
    assert (
        ore_host(content.blocks, TileMap(content.blocks), (9, 9), iron)
        == stone
    )
