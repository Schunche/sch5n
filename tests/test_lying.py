# Copyright (c) 2026 Schunche
"""Logs lying on their side: turned bark and cut ends."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.client.render.lying import (
    ENDS,
    FACE_COLUMNS,
    cut,
    lying,
    lying_images,
    lying_name,
    turned,
)
from sch5n.game.content import AIR
from sch5n.game.mining import fell_tree
from tests.test_felling import stand, tree_blocks

if TYPE_CHECKING:
    from sch5n.game.content import Content

SIZE = 32
"""Tile size, two pixels an art pixel."""
LOG = 5
OTHER = 7
NOT_LYING = -1
DARK = 60
"""Colour of the grain of the test log."""
BARK = (120, 90, 60)
"""Colour of the rest of its bark."""


def striped() -> np.ndarray:
    """Make a log tile whose grain runs up and down.

    Returns:
        np.ndarray: RGBA pixels, dark and light columns.

    """
    tile = np.full((SIZE, SIZE, 4), 255, dtype=np.uint8)
    tile[..., :3] = BARK
    tile[:, 0::8, :3] = DARK
    tile[:, 1::8, :3] = DARK
    return tile


def neighbours(ids: np.ndarray) -> tuple[np.ndarray, tuple[np.ndarray, ...]]:
    """Cut ids with a one tile border into tiles and their neighbours.

    Returns:
        tuple: The tiles, and their north, east, south and west neighbours.

    """
    return ids[1:-1, 1:-1], (
        ids[:-2, 1:-1],
        ids[1:-1, 2:],
        ids[2:, 1:-1],
        ids[1:-1, :-2],
    )


def test_a_lying_log_has_its_grain_along_it() -> None:
    """Turned, the stripes run across instead of up and down."""
    flat = turned(striped())
    grain = flat[..., 0] == DARK
    assert grain.all(axis=1).any()
    assert not grain.all(axis=0).any()


def test_the_cut_end_shows_pale_wood_on_its_side() -> None:
    """The west cut changes the west columns only, and lightens them."""
    flat = turned(striped())
    west = cut(flat, "west")
    east = cut(flat, "east")
    face = 2 * FACE_COLUMNS
    assert np.array_equal(west[:, face:], flat[:, face:])
    assert np.array_equal(east[:, :-face], flat[:, :-face])
    middle = slice(2, -2)
    assert west[middle, 2:4, :3].mean() > flat[middle, 2:4, :3].mean()
    assert np.array_equal(west[:, ::-1], east)
    assert set(lying_images("tile/log/0", striped())) == {
        lying_name("tile/log/0"),
        *(lying_name("tile/log/0", end) for end in ENDS),
    }


def test_logs_in_a_row_lie_and_a_stack_stands() -> None:
    """A row of logs lies with cut ends; a stack and a lone log stand."""
    ids = np.zeros((6, 8), dtype=np.uint16)
    ids[2, 1:5] = LOG
    ids[1:5, 6] = LOG
    ids[4, 3] = OTHER
    centre, around = neighbours(ids)
    found = lying(centre, around)
    row = found[1, 0:4].tolist()
    assert row == [
        ENDS.index("west"),
        len(ENDS),
        len(ENDS),
        ENDS.index("east"),
    ]
    assert (found[:, 5] == NOT_LYING).all()
    lone = np.zeros((3, 3), dtype=np.uint16)
    lone[1, 1] = LOG
    assert lying(*neighbours(lone)).tolist() == [[NOT_LYING]]


def test_breaking_a_fallen_log_fells_nothing(content: Content) -> None:
    """A log lying by a tree is not its trunk: the tree stays."""
    tilemap, _ = stand(content, "birch")
    standing = set(tree_blocks(tilemap))
    log = content.blocks.id_of("birch_log")
    base_x, base_y = min(standing, key=lambda t: (-t[1], t[0]))
    row = [(base_x + dx, base_y) for dx in range(1, 5)]
    for x, y in row:
        tilemap.set(x, y, log)
    tilemap.set(*row[1], AIR)
    assert fell_tree(tilemap, *row[1]) == []
    assert set(tree_blocks(tilemap)) == standing | {row[0], *row[2:]}
