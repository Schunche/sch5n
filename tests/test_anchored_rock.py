# Copyright (c) 2026 Schunche
"""No stretch of rock is left floating where caves cut it from the ground."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.world.anchors import TINY, WIDE, label, plan
from sch5n.world.terrain import (
    ANCHOR_VERSION,
    MAX_CY,
    MIN_CY,
    TIDIER_VERSION,
    Terrain,
)
from sch5n.world.tilemap import CHUNK_SIZE

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEEDS = (1, 2, 3, 5)
CHUNK_COLUMNS = range(-14, 14)
"""Chunk columns assembled into one strip, about nine hundred tiles."""
LABELS = 3
"""Masses in the little picture of the labelling test."""
MOST_FLOATING = 3
"""Most masses of moderate size left floating in a strip (the thin plank
floors of mineshafts and ice over water are not counted)."""


def world(rows: int = 40, columns: int = 300) -> np.ndarray:
    """Make solid ground along the bottom of a small window.

    Returns:
        np.ndarray: Rock, True from the lowest eight rows down.

    """
    solid = np.zeros((rows, columns), dtype=bool)
    solid[-8:] = True
    return solid


def test_labels_follow_tiles_that_touch_side_to_side() -> None:
    """A diagonal contact does not join two masses."""
    solid = np.zeros((6, 8), dtype=bool)
    solid[1, 1:4] = True
    solid[2, 3:5] = True
    solid[4, 6] = True
    solid[3, 5] = True
    labels, count = label(solid)
    assert count == LABELS
    assert labels[1, 1] == labels[2, 4] != 0
    assert labels[3, 5] not in {labels[2, 4], labels[4, 6]}


def test_a_floating_mass_is_joined_to_the_ground() -> None:
    """A plug bridges the narrowest gap between it and the land."""
    solid = world()
    island = (slice(10, 20), slice(100, 130))
    solid[island] = True
    open_ = ~solid
    open_[:5] = False
    plug, gone = plan(solid, open_, (0, 300))
    assert not gone.any()
    assert plug.any()
    joined = solid | plug
    labels, _ = label(joined)
    assert labels[15, 110] == labels[-1, 0]
    # The bridge is the short way down, not a long one.
    assert int(plug.sum()) < 4 * 12


def test_tiny_masses_are_cleared_and_wide_ones_are_land() -> None:
    """A speck goes; a wide slab stays as it is, and so does the bottom."""
    solid = world()
    solid[10, 20 : 20 + TINY // 4] = True
    solid[10:14, 40 : 40 + WIDE + 10] = True
    open_ = ~solid
    open_[:5] = False
    plug, gone = plan(solid, open_, (0, 300))
    assert gone[10, 20]
    assert not gone[10, 40]
    assert not plug[10:14, 40 : 40 + WIDE + 10].any()


def test_a_small_mass_under_a_lake_stays_unless_it_is_one_tile() -> None:
    """A lake's floor slab is not cleared; a lone speck beside it is."""
    solid = world()
    solid[10, 20 : 20 + TINY // 4] = True
    solid[10, 60] = True
    solid[10, 100 : 100 + TINY // 4] = True
    open_ = ~solid
    open_[:5] = False
    wet = np.zeros_like(solid)
    # Water on the first slab and on the lone tile; the third is dry.
    wet[9, 20 : 20 + TINY // 4] = True
    wet[9, 60] = True
    _, gone = plan(solid, open_, (0, 300), wet=wet)
    assert not gone[10, 20 : 20 + TINY // 4].any()
    assert gone[10, 60]
    assert gone[10, 100]
    # Water beside the slab holds it too.
    wet = np.zeros_like(solid)
    wet[10, 99] = True
    _, gone = plan(solid, open_, (0, 300), wet=wet)
    assert not gone[10, 100]
    # With no lake, as before version 30, it goes.
    _, gone = plan(solid, open_, (0, 300))
    assert gone[10, 20]


def test_only_the_zone_where_a_mass_starts_decides() -> None:
    """Masses starting outside the zone are left to their own zone."""
    solid = world()
    solid[10:20, 100:130] = True
    open_ = ~solid
    open_[:5] = False
    plug, gone = plan(solid, open_, (150, 300))
    assert not plug.any()
    assert not gone.any()


def strip(content: Content, seed: int, columns: range) -> np.ndarray:
    """Assemble the blocks of a run of chunk columns.

    Returns:
        np.ndarray: Block ids, indexed `[row, column]`.

    """
    terrain = Terrain(content.blocks, seed, version=ANCHOR_VERSION)
    rows = (MAX_CY - MIN_CY + 1) * CHUNK_SIZE
    out = np.zeros((rows, len(columns) * CHUNK_SIZE), dtype=np.uint16)
    for index, cx in enumerate(columns):
        for cy in range(MIN_CY, MAX_CY + 1):
            chunk = terrain.chunk(cx, cy)
            if chunk is not None:
                y = (cy - MIN_CY) * CHUNK_SIZE
                x = index * CHUNK_SIZE
                out[y : y + CHUNK_SIZE, x : x + CHUNK_SIZE] = chunk.blocks
    return out


def floating(content: Content, blocks: np.ndarray) -> list[int]:
    """Measure the masses of rock that the ground does not hold.

    Returns:
        list[int]: Sizes of masses of `TINY` tiles or more, narrower than
        `WIDE` columns, that touch neither the bottom nor the sides of
        the strip.

    """
    trees = np.zeros(len(content.blocks.solid), dtype=bool)
    for block in content.blocks:
        trees[block.id] = block.spec.tree is not None
    solid = content.blocks.solid[blocks] & ~trees[blocks]
    labels, count = label(solid)
    found = []
    sizes = np.bincount(labels.ravel(), minlength=count + 1)
    for mass in np.nonzero(sizes[1:] >= TINY)[0] + 1:
        ys, xs = np.nonzero(labels == mass)
        if (
            ys.max() < solid.shape[0] - 1
            and xs.min() > 0
            and xs.max() < solid.shape[1] - 1
            and xs.max() - xs.min() < WIDE
        ):
            found.append(len(xs))
    return found


@pytest.mark.parametrize("seed", SEEDS)
def test_caves_leave_no_floating_masses(content: Content, seed: int) -> None:
    """Hills and polygons of rock between tunnels are held to the land."""
    after = floating(content, strip(content, seed, CHUNK_COLUMNS))
    assert len(after) <= MOST_FLOATING


def test_version_12_still_floats(content: Content) -> None:
    """The check sees what it should: the old terrain leaves many."""
    terrain = Terrain(content.blocks, 2, version=TIDIER_VERSION)
    rows = (MAX_CY - MIN_CY + 1) * CHUNK_SIZE
    out = np.zeros((rows, len(CHUNK_COLUMNS) * CHUNK_SIZE), dtype=np.uint16)
    for index, cx in enumerate(CHUNK_COLUMNS):
        for cy in range(MIN_CY, MAX_CY + 1):
            chunk = terrain.chunk(cx, cy)
            if chunk is not None:
                y = (cy - MIN_CY) * CHUNK_SIZE
                x = index * CHUNK_SIZE
                out[y : y + CHUNK_SIZE, x : x + CHUNK_SIZE] = chunk.blocks
    assert len(floating(content, out)) > MOST_FLOATING


def test_chunks_agree_whatever_order_they_are_made_in(
    content: Content,
) -> None:
    """The plugs a chunk gets do not depend on what was made before it."""
    forward = Terrain(content.blocks, 3, version=ANCHOR_VERSION)
    backward = Terrain(content.blocks, 3, version=ANCHOR_VERSION)
    places = [(cx, cy) for cx in range(2, 12) for cy in range(1, MAX_CY + 1)]
    first = {place: forward.chunk(*place) for place in places}
    for place in reversed(places):
        a, b = first[place], backward.chunk(*place)
        assert (a is None) == (b is None)
        if a is not None and b is not None:
            assert np.array_equal(a.blocks, b.blocks)
