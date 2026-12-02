# Copyright (c) 2026 Schunche
"""What is sunk in a liquid is tinted sprite by sprite."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.client.liquid_tint import liquid_tints, sunk_rows, sunk_share
from sch5n.client.render.batch import INSTANCE_FLOATS, WHITE, sprite_instances
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

TILE = 32


def rows_at(*boxes: tuple[float, float, float, float]) -> np.ndarray:
    """Make sprite rows for boxes of left, top, width and height.

    Returns:
        np.ndarray: One row each, whole opacity.

    """
    rects = np.array(boxes, dtype=np.float32)
    uvs = np.tile(np.array([0, 0, 1, 1], dtype=np.float32), (len(boxes), 1))
    return sprite_instances(rects, uvs, WHITE)


def pond(content: Content) -> TileMap:
    """Make a pond of water in tiles 0 to 3 across, rows 0 to 2.

    Returns:
        TileMap: The world.

    """
    tiles = TileMap(content.blocks)
    for x in range(4):
        for y in range(3):
            tiles.set(x, y, content.blocks.id_of("water"))
    return tiles


def test_each_liquid_has_its_own_colour_and_others_stay_white(
    content: Content,
) -> None:
    """Water leans blue, lava orange, and no other block tints anything."""
    tints = liquid_tints(content)
    blocks = content.blocks
    water, lava, dirt = (blocks.id_of(n) for n in ("water", "lava", "dirt"))
    assert tints[water][2] > tints[water][0]
    assert tints[lava][0] > tints[lava][2]
    assert tints[dirt] == pytest.approx(1.0)


def test_the_share_sunk_counts_the_height_under_the_surface(
    content: Content,
) -> None:
    """A box half in the water is half sunk; one beside it is not."""
    tiles = pond(content)
    water = content.blocks.id_of("water")
    assert sunk_share(tiles, (40, 8, 16, 16), TILE) == (1.0, water)
    # Its top half is above the pond (rows above 0 are air).
    share, block = sunk_share(tiles, (40, -16, 16, 32), TILE)
    assert share == pytest.approx(0.5)
    assert block == water
    assert sunk_share(tiles, (200, 8, 16, 16), TILE) == (0.0, 0)


def test_only_sprites_in_a_liquid_are_queued_again_and_faded_by_depth(
    content: Content,
) -> None:
    """Dry sprites and shapes get no copy; a half sunk one a half opaque."""
    tiles = pond(content)
    tints = liquid_tints(content)
    rows = rows_at((40, 8, 16, 16), (300, 8, 16, 16), (40, -16, 16, 32))
    rows[1, 12] = 1  # a shape, not a sprite
    copies = sunk_rows(rows, (0.0, 0.0), tiles, TILE, tints)
    # The first, whole and sunk, and the third, half out of the water.
    assert len(copies) == 2  # ruff: ignore[magic-value-comparison]
    assert copies[0, 11] == pytest.approx(1.0)
    assert copies[1, 11] == pytest.approx(0.5)
    water = content.blocks.id_of("water")
    assert (copies[0, 8:11] == tints[water]).all()
    assert rows[:, 8:12] == pytest.approx(1.0)


def test_rows_relative_to_the_camera_are_read_in_world_pixels(
    content: Content,
) -> None:
    """A sprite drawn with the camera taken off is found where it is."""
    tiles = pond(content)
    tints = liquid_tints(content)
    # Queued 1000 pixels to the left: the world position is 1000 further.
    rows = rows_at((40 - 1000, 8, 16, 16))
    assert len(sunk_rows(rows, (0.0, 0.0), tiles, TILE, tints)) == 0
    assert len(sunk_rows(rows, (1000.0, 0.0), tiles, TILE, tints)) == 1


def test_nothing_is_queued_when_nothing_was(content: Content) -> None:
    """No rows, no copies."""
    tiles = pond(content)
    empty = np.zeros((0, INSTANCE_FLOATS), dtype=np.float32)
    assert (
        len(sunk_rows(empty, (0.0, 0.0), tiles, TILE, liquid_tints(content)))
        == 0
    )
