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
LAKE_SEED = 7
LAKE_TRIALS = 2000
LAKELESS = 7
"""Random windows for the lake lookup test, and every how many have no lake."""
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


def masses_of(solid: np.ndarray) -> list[list[tuple[int, int]]]:
    """Find the masses of rock by flooding, tile by tile.

    Returns:
        list[list[tuple[int, int]]]: The tiles (row, column) of each mass,
        tiles that touch side to side or above and below being one mass.

    """
    seen = np.zeros(solid.shape, dtype=bool)
    found = []
    for start in zip(*np.nonzero(solid), strict=True):
        if seen[start]:
            continue
        seen[start] = True
        mass, todo = [], [(int(start[0]), int(start[1]))]
        while todo:
            row, col = todo.pop()
            mass.append((row, col))
            for r, c in (
                (row - 1, col),
                (row + 1, col),
                (row, col - 1),
                (row, col + 1),
            ):
                inside = 0 <= r < solid.shape[0] and 0 <= c < solid.shape[1]
                if inside and solid[r, c] and not seen[r, c]:
                    seen[r, c] = True
                    todo.append((r, c))
        found.append(mass)
    return found


def kept_by_lakes(solid: np.ndarray, wet: np.ndarray) -> np.ndarray:
    """Tiles of the masses of more than one tile a lake lies on or beside.

    The rule of terrain version 30 by brute force over the whole window.

    Returns:
        np.ndarray: The tiles of those masses.

    """
    kept = np.zeros(solid.shape, dtype=bool)
    for mass in masses_of(solid):
        if len(mass) > 1 and any(
            (row > 0 and wet[row - 1, col])
            or (col > 0 and wet[row, col - 1])
            or (col < solid.shape[1] - 1 and wet[row, col + 1])
            for row, col in mass
        ):
            for row, col in mass:
                kept[row, col] = True
    return kept


class Lakes:
    """The lookup of lake tiles of a window, noting every box asked for."""

    def __init__(self, wet: np.ndarray) -> None:
        """Hold the lake tiles of the whole window."""
        self.wet = wet
        self.asked: list[tuple[int, int, int, int]] = []

    def __call__(
        self, row: int, col: int, tall: int, across: int
    ) -> np.ndarray:
        """Give the lake tiles of a box.

        Returns:
            np.ndarray: The tiles of the box (a copy).

        """
        self.asked.append((row, col, tall, across))
        return self.wet[row : row + tall, col : col + across].copy()

    def inside(self) -> bool:
        """Tell whether every box asked for lies inside the window.

        Returns:
            bool: True if none reaches outside.

        """
        rows, columns = self.wet.shape
        return all(
            0 <= row < row + tall <= rows
            and 0 <= col < col + across <= columns
            for row, col, tall, across in self.asked
        )


def random_field(
    rng: np.random.Generator, trial: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Make a little window of rock specks, ground and lakes.

    Returns:
        tuple[np.ndarray, np.ndarray, np.ndarray]: The rock, the tiles that
        may be filled in and the tiles of lakes (none in every seventh).

    """
    rows, columns = int(rng.integers(8, 26)), int(rng.integers(20, 70))
    solid = rng.random((rows, columns)) < rng.uniform(0.03, 0.4)
    # Ground along the bottom, so that something is land.
    solid[-2:] = True
    open_ = ~solid
    open_[:2] = False
    # Lakes are liquid in open air.
    wet = (rng.random(solid.shape) < rng.uniform(0.0, 0.2)) & ~solid
    return solid, open_, wet & bool(trial % LAKELESS)


def test_the_lookup_of_a_lake_gives_what_the_whole_window_gave() -> None:
    """Asking for the box round each mass equals the whole-window rule."""
    rng = np.random.default_rng(LAKE_SEED)
    held = went = 0
    for trial in range(LAKE_TRIALS):
        solid, open_, wet = random_field(rng, trial)
        columns = solid.shape[1]
        zone = (0, columns) if trial % 3 else (columns // 4, columns)
        small = {"wide": columns // 3, "tiny": int(rng.integers(3, 30))}
        dry = plan(solid, open_, zone, **small)
        kept = kept_by_lakes(solid, wet)
        boxes = Lakes(wet)
        for way in (wet, boxes):
            plug, gone = plan(solid, open_, zone, wet=way, **small)
            assert (plug == dry[0]).all()
            assert (gone == (dry[1] & ~kept)).all()
            held += int((dry[1] & kept).any())
            went += int(gone.any())
        # Only boxes inside the window were asked for.
        assert boxes.inside()
    # The random windows do have masses a lake holds and masses that go.
    assert held > LAKE_TRIALS // 10
    assert went > LAKE_TRIALS // 10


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
