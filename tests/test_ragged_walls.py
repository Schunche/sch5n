# Copyright (c) 2026 Schunche
"""Background walls end raggedly, not in a straight vertical edge."""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING

import numpy as np

from sch5n.world.terrain import RAGGED_VERSION, Terrain
from sch5n.world.tilemap import CHUNK_SIZE

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEEDS = (1, 8, 11)
COLUMNS = range(-14, 14)
ROWS = range(-4, 4)
"""Chunks of the strip of every world that is looked at."""
STRAIGHT = 6
"""Rows of air that a wall's side must run straight to count as an edge."""
FEWER = 3
"""How many times fewer straight edges there are than before."""


def strip(
    content: Content, seed: int, version: int
) -> tuple[np.ndarray, np.ndarray]:
    """Lay out the blocks and walls of a strip of a world.

    Returns:
        tuple[np.ndarray, np.ndarray]: Block ids and wall ids, top row first.

    """
    terrain = Terrain(content.blocks, seed, version=version)
    shape = (len(ROWS) * CHUNK_SIZE, len(COLUMNS) * CHUNK_SIZE)
    blocks = np.zeros(shape, dtype=np.uint16)
    walls = np.zeros(shape, dtype=np.uint8)
    for ci, cx in enumerate(COLUMNS):
        for ri, cy in enumerate(ROWS):
            chunk = terrain.chunk(cx, cy)
            if chunk is not None:
                at = (
                    slice(ri * CHUNK_SIZE, (ri + 1) * CHUNK_SIZE),
                    slice(ci * CHUNK_SIZE, (ci + 1) * CHUNK_SIZE),
                )
                blocks[at] = chunk.blocks
                walls[at] = chunk.walls
    return blocks, walls


def straight_edges(blocks: np.ndarray, walls: np.ndarray) -> int:
    """Count the vertical runs where a wall in the air meets bare air.

    Returns:
        int: Runs of at least `STRAIGHT` rows, either side.

    """
    air = blocks == 0
    seen = air & (walls > 0)
    count = 0
    for edge in (
        seen[:, :-1] & air[:, 1:] & (walls[:, 1:] == 0),
        seen[:, 1:] & air[:, :-1] & (walls[:, :-1] == 0),
    ):
        for column in edge.T:
            run = 0
            for tile in (*column, False):
                if tile:
                    run += 1
                    continue
                count += run >= STRAIGHT
                run = 0
    return count


def pockets(blocks: np.ndarray, walls: np.ndarray) -> int:
    """Count the patches of bare air that are shut in and away from the sky.

    Returns:
        int: Patches that touch neither the top, the sides nor the bottom.

    """
    bare = (blocks == 0) & (walls == 0)
    height, width = bare.shape
    seen = np.zeros_like(bare)
    shut = 0
    for y, x in zip(*np.nonzero(bare), strict=True):
        if seen[y, x]:
            continue
        seen[y, x] = True
        queue = deque([(int(y), int(x))])
        touches = False
        while queue:
            fy, fx = queue.popleft()
            touches |= fy in {0, height - 1} or fx in {0, width - 1}
            for ny, nx in (
                (fy - 1, fx),
                (fy + 1, fx),
                (fy, fx - 1),
                (fy, fx + 1),
            ):
                if (
                    0 <= ny < height
                    and 0 <= nx < width
                    and bare[ny, nx]
                    and not seen[ny, nx]
                ):
                    seen[ny, nx] = True
                    queue.append((ny, nx))
        shut += not touches
    return shut


def test_walls_no_longer_end_in_long_straight_edges(content: Content) -> None:
    """The top of a wall steps down towards an open column, unevenly."""
    before = after = 0
    for seed in SEEDS:
        before += straight_edges(*strip(content, seed, RAGGED_VERSION - 1))
        after += straight_edges(*strip(content, seed, RAGGED_VERSION))
    assert before >= FEWER
    assert after * FEWER <= before


def test_ragged_ends_leave_no_bare_pocket_behind_a_wall(
    content: Content,
) -> None:
    """No hole of bare air opens in a wall; the blocks stay as they were."""
    for seed in SEEDS:
        old_blocks, old_walls = strip(content, seed, RAGGED_VERSION - 1)
        blocks, walls = strip(content, seed, RAGGED_VERSION)
        assert (blocks == old_blocks).all()
        assert (walls > 0).sum() <= (old_walls > 0).sum()
        assert pockets(blocks, walls) <= pockets(old_blocks, old_walls)
