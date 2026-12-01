# Copyright (c) 2026 Schunche
"""Natural blocks that meet in generated worlds blend into each other."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.client.render.veins import VeinTable, host_ids
from sch5n.world.terrain import MAX_CY, MIN_CY, Terrain
from sch5n.world.tilemap import CHUNK_SIZE
from tests.test_connect import build

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEEDS = (1, 2, 3)
COLUMNS = range(-8, 8)
"""Chunk columns of the strip of every world."""
BUILT = frozenset({"oak_planks", "stone_bricks"})
"""Blocks people build with: they keep a crisp edge against the land."""


def strip(content: Content, seed: int) -> np.ndarray:
    """Assemble the blocks of a run of chunk columns.

    Returns:
        np.ndarray: Block ids with ores turned into their host rock.

    """
    terrain = Terrain(content.blocks, seed)
    rows = (MAX_CY - MIN_CY + 1) * CHUNK_SIZE
    out = np.zeros((rows, len(COLUMNS) * CHUNK_SIZE), dtype=np.uint16)
    for index, cx in enumerate(COLUMNS):
        for cy in range(MIN_CY, MAX_CY + 1):
            chunk = terrain.chunk(cx, cy)
            if chunk is not None:
                y = (cy - MIN_CY) * CHUNK_SIZE
                x = index * CHUNK_SIZE
                out[y : y + CHUNK_SIZE, x : x + CHUNK_SIZE] = chunk.blocks
    veins = VeinTable.build(
        content.blocks, np.zeros((len(content.blocks), 1, 4))
    )
    return host_ids(veins, out)


def test_no_two_natural_blocks_meet_in_a_hard_seam(content: Content) -> None:
    """Every pair of natural blocks that touch fades one into the other."""
    table = build(content)
    named = {block.id: block.name for block in content.blocks}
    unblended: dict[tuple[str, str], int] = {}
    for seed in SEEDS:
        ids = strip(content, seed).astype(np.int64)
        for first, second in (
            (ids[:-1], ids[1:]),
            (ids[:, :-1], ids[:, 1:]),
        ):
            touching = (first != second) & (first > 0) & (second > 0)
            codes, counts = np.unique(
                (first * 1000 + second)[touching], return_counts=True
            )
            for code, count in zip(codes, counts, strict=True):
                a, b = int(code // 1000), int(code % 1000)
                if (
                    table.outlined[a]
                    and table.outlined[b]
                    and table.group[a] != table.group[b]
                    and not table.blends[a, b]
                    and not table.blends[b, a]
                ):
                    names = sorted((named[a], named[b]))
                    if not BUILT & set(names):
                        key = (names[0], names[1])
                        unblended[key] = unblended.get(key, 0) + int(count)
    assert not unblended
