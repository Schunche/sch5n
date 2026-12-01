# Copyright (c) 2026 Schunche
"""No block floats alone and no tree crown hangs without its trunk."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.content import AIR
from sch5n.world.terrain import (
    MAX_CY,
    MIN_CY,
    SETTLED_VERSION,
    TIDIER_VERSION,
    Terrain,
)
from sch5n.world.tilemap import CHUNK_SIZE

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEEDS = (1, 2, 3, 4)
"""Worlds searched."""
CHUNK_COLUMNS = range(-14, 14)
"""Chunk columns assembled into one strip, about nine hundred tiles."""
LEAFY_SEED = 3
LEAFY_COLUMNS = range(5, 13)
"""A world and a stretch of it where a shrine used to take a tree's trunk."""


def strip(
    content: Content, seed: int, version: int, columns: range
) -> np.ndarray:
    """Assemble the blocks of a run of chunk columns.

    Returns:
        np.ndarray: Block ids, indexed `[row, column]`.

    """
    terrain = Terrain(content.blocks, seed, version=version)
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


def lone_blocks(content: Content, blocks: np.ndarray) -> int:
    """Count the solid blocks with nothing at all around them.

    Returns:
        int: Blocks whose eight neighbours are all air.

    """
    solid = content.blocks.solid[blocks]
    padded = np.pad(blocks != AIR, 1)
    near = np.zeros(blocks.shape, dtype=bool)
    height, width = blocks.shape
    for dy in range(3):
        for dx in range(3):
            if dy != 1 or dx != 1:
                near |= padded[dy : dy + height, dx : dx + width]
    return int(np.count_nonzero(solid & ~near))


def orphans(content: Content, blocks: np.ndarray) -> int:
    """Count the tree blocks in a strip that no trunk on the ground holds.

    Returns:
        int: Tiles in groups of tree blocks, not at the strip's edge, with
        no trunk standing on something solid.

    """
    ids = {block.id: block for block in content.blocks}
    grown = np.zeros(len(content.blocks.solid), dtype=bool)
    stem = np.zeros(len(content.blocks.solid), dtype=bool)
    for block_id, block in ids.items():
        grown[block_id] = block.spec.tree is not None
        stem[block_id] = block.spec.tree == "trunk"
    solid = content.blocks.solid
    height, width = blocks.shape
    seen = np.zeros(blocks.shape, dtype=bool)
    lost = 0
    for y, x in zip(*np.nonzero(grown[blocks]), strict=True):
        if seen[y, x]:
            continue
        todo = [(int(y), int(x))]
        group: list[tuple[int, int]] = []
        seen[y, x] = True
        held = False
        while todo:
            gy, gx = todo.pop()
            group.append((gy, gx))
            held |= bool(
                stem[blocks[gy, gx]]
                and gy + 1 < height
                and solid[blocks[gy + 1, gx]]
            )
            for ny, nx in (
                (gy - 1, gx),
                (gy + 1, gx),
                (gy, gx - 1),
                (gy, gx + 1),
            ):
                if (
                    0 <= ny < height
                    and 0 <= nx < width
                    and not seen[ny, nx]
                    and grown[blocks[ny, nx]]
                ):
                    seen[ny, nx] = True
                    todo.append((ny, nx))
        touches_edge = any(gx in {0, width - 1} for _, gx in group)
        if not held and not touches_edge:
            lost += len(group)
    return lost


def test_no_block_floats_alone(content: Content) -> None:
    """Nothing solid has only air around it, though older worlds had some."""
    old = new = 0
    for seed in SEEDS:
        old += lone_blocks(
            content,
            strip(content, seed, TIDIER_VERSION - 1, CHUNK_COLUMNS),
        )
        new += lone_blocks(
            content, strip(content, seed, TIDIER_VERSION, CHUNK_COLUMNS)
        )
    assert old > 0
    assert new == 0


def test_no_tree_crown_hangs_without_its_trunk(content: Content) -> None:
    """A shrine beside a tree no longer takes the trunk and leaves leaves."""
    old = strip(content, LEAFY_SEED, TIDIER_VERSION - 1, LEAFY_COLUMNS)
    new = strip(content, LEAFY_SEED, TIDIER_VERSION, LEAFY_COLUMNS)
    assert orphans(content, old) > 0
    assert orphans(content, new) == 0


def hanging_loose(content: Content, blocks: np.ndarray) -> int:
    """Count sand, gravel and the like with open air right under them.

    Returns:
        int: Loose blocks with air below.

    """
    loose = np.zeros(len(content.blocks.solid), dtype=bool)
    for block in content.blocks:
        loose[block.id] = block.spec.falls
    air = blocks == AIR
    return int(np.count_nonzero(loose[blocks][:-1] & air[1:]))


def test_no_sand_or_gravel_hangs_over_a_cave(content: Content) -> None:
    """Cave mouths in the desert and the badlands have no loose roof."""
    before = after = 0
    for seed in SEEDS:
        before += hanging_loose(
            content, strip(content, seed, SETTLED_VERSION - 1, CHUNK_COLUMNS)
        )
        after += hanging_loose(
            content, strip(content, seed, SETTLED_VERSION, CHUNK_COLUMNS)
        )
    assert before > len(SEEDS)
    assert after == 0
