# Copyright (c) 2026 Schunche
"""Dropped items that end up inside rock."""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest

from sch5n.client.world_view import draw_floating_items
from sch5n.game.config import FloatingItemConfig
from sch5n.game.floating_item import (
    FREE_EVERY,
    FREE_RADIUS,
    FREE_REACH,
    FloatingItem,
)
from sch5n.game.inventory import ItemStack
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

TILE = 32
ROCK_TOP = 10
"""First row of rock; the air is above it."""


def buried(
    content: Content, depth: int, thick: int = 80
) -> tuple[FloatingItem, TileMap]:
    """Drop an item `depth` tiles into rock that is far thicker than that.

    Returns:
        tuple[FloatingItem, TileMap]: The item and the world.

    """
    tilemap = TileMap(content.blocks)
    stone = content.blocks.id_of("stone")
    for x in range(-40, 40):
        for y in range(ROCK_TOP, ROCK_TOP + thick):
            tilemap.set(x, y, stone)
    stack = ItemStack(content.items["stick"], 1)
    size = stack.item.spec.drop_size
    item = FloatingItem(stack, (0.0, (ROCK_TOP + depth) * TILE - size / 2))
    item.age = 100
    return item, tilemap


def settle(item: FloatingItem, tilemap: TileMap) -> None:
    """Run the item's physics for a few seconds."""
    config = FloatingItemConfig()
    for _ in range(FREE_EVERY * 12):
        item.tick(tilemap, TILE, config, None)
        item.age += 1


def is_free(item: FloatingItem, tilemap: TileMap) -> bool:
    """Tell whether the item's box touches no solid block.

    Returns:
        bool: True if it is out of the rock.

    """
    body = item.body
    return not tilemap.any_solid(
        math.floor(body.x / TILE),
        math.floor(body.y / TILE),
        math.ceil((body.x + body.w) / TILE),
        math.ceil((body.y + body.h) / TILE),
    )


@pytest.mark.parametrize("depth", [3, FREE_REACH, FREE_REACH + 4, 22])
def test_an_item_lost_in_thick_rock_comes_out(
    content: Content, depth: int
) -> None:
    """Even deep in rock, an item ends up in the open, not inside it."""
    item, tilemap = buried(content, depth)
    assert not is_free(item, tilemap)
    settle(item, tilemap)
    assert is_free(item, tilemap)
    # It rests on the rock's surface, not somewhere far off.
    assert item.body.y <= ROCK_TOP * TILE
    assert item.body.y + item.body.h >= (ROCK_TOP - 1) * TILE


def test_an_item_in_a_pocket_snaps_to_the_pocket(content: Content) -> None:
    """With room close by, the item goes there, not up to the surface."""
    item, tilemap = buried(content, 20)
    # A one-tile hole four columns away, at the item's depth.
    tilemap.set(4, ROCK_TOP + 20, 0)
    settle(item, tilemap)
    assert is_free(item, tilemap)
    assert item.body.y > (ROCK_TOP + 15) * TILE
    assert abs(item.body.center[0] - 4.5 * TILE) <= TILE


def test_an_item_out_of_reach_of_any_room_is_left_be(
    content: Content,
) -> None:
    """Rock too thick to search leaves the item where it is, and cheaply."""
    item, tilemap = buried(content, 60, thick=200)
    before = (item.body.x, item.body.y)
    settle(item, tilemap)
    assert not is_free(item, tilemap)
    assert math.dist((item.body.x, item.body.y), before) < TILE


def test_a_failed_search_for_room_is_not_repeated_until_tiles_change(
    content: Content,
) -> None:
    """Stuck in thick rock the item searches once, and again after a change."""
    item, tilemap = buried(content, 60, thick=200)
    looks = 0
    plain = item._clear  # ruff: ignore[private-member-access]

    def counted(*args: float) -> bool:
        nonlocal looks
        looks += 1
        return plain(*args)  # type: ignore[arg-type]

    item._clear = counted  # type: ignore[method-assign] # ruff: ignore[private-member-access]
    settle(item, tilemap)
    first = looks
    # The whole search looked at a great many tiles.
    assert first > FREE_RADIUS**2
    settle(item, tilemap)
    # Only the cheap look at its own place, now and then.
    assert looks - first < FREE_RADIUS * 12
    # A pocket opens up two tiles away: now the item finds it.
    col = math.floor(item.body.center[0] / TILE)
    row = math.floor(item.body.center[1] / TILE)
    tilemap.set(col + 2, row, 0)
    settle(item, tilemap)
    assert is_free(item, tilemap)


class _Batch:
    """Remember the rectangles of the sprites queued."""

    def __init__(self) -> None:
        self.rects: list[tuple[float, float, float, float]] = []

    def sprite(
        self,
        atlas: object,
        rect: tuple[float, float, float, float],
        region: object,
    ) -> None:
        """Take a sprite."""
        del atlas, region
        self.rects.append(rect)


@pytest.mark.parametrize("name", ["torch", "stick", "iron_pickaxe"])
def test_a_dropped_item_is_drawn_resting_on_what_it_lies_on(
    content: Content, name: str
) -> None:
    """The picture's bottom is on the ground, not a quarter in the block."""
    item = FloatingItem(ItemStack(content.items[name], 1), (0.0, 0.0))
    # Smaller than the drop size, as pictures of small items are.
    region = SimpleNamespace(width=10, height=12)
    assets = SimpleNamespace(atlas=None, ground_items={name: region})
    batch = _Batch()
    draw_floating_items(batch, assets, [item])  # type: ignore[arg-type]
    (x, y, w, h) = batch.rects[0]
    assert y + h == item.body.y + item.body.h
    assert x + w / 2 == item.body.center[0]
