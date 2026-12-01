# Copyright (c) 2026 Schunche
"""Plants, flowers and the like come in clusters, not an even sprinkle."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.world.terrain import CLUSTER_VERSION, Terrain
from sch5n.world.tilemap import CHUNK_SIZE

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEEDS = (1, 2, 3, 5)
COLUMNS = range(-12, 12)
"""Chunk columns of the strip of every world: some 760 columns."""
SURFACE_ROWS = range(2)
"""Chunk rows that hold the surface."""
WINDOW = 64
"""Columns per window the counts are taken over."""
PLANTS = ("tall_grass", "poppy", "dandelion", "bluebell", "daisy")
SAME_TOTAL = 0.25
"""How far the total of plants may stray from the even version's."""


def per_window(content: Content, version: int) -> np.ndarray:
    """Count plants in windows of columns over several worlds.

    Returns:
        np.ndarray: One count per window.

    """
    ids = [content.blocks.id_of(name) for name in PLANTS]
    counts: list[np.ndarray] = []
    for seed in SEEDS:
        terrain = Terrain(content.blocks, seed, version=version)
        per_column = np.zeros(len(COLUMNS) * CHUNK_SIZE)
        for index, cx in enumerate(COLUMNS):
            for cy in SURFACE_ROWS:
                chunk = terrain.chunk(cx, cy)
                if chunk is not None:
                    found = np.isin(chunk.blocks, ids).sum(axis=0)
                    per_column[index * CHUNK_SIZE :][:CHUNK_SIZE] += found
        counts.append(per_column.reshape(-1, WINDOW).sum(axis=1))
    return np.concatenate(counts)


def test_plants_clump_more_than_they_did(content: Content) -> None:
    """Counts of plants over a window vary more, with about as many plants."""
    even = per_window(content, CLUSTER_VERSION - 1)
    clumped = per_window(content, CLUSTER_VERSION)
    assert abs(clumped.sum() - even.sum()) < SAME_TOTAL * even.sum()
    assert clumped.std() / clumped.mean() > even.std() / even.mean()


def test_older_versions_sprinkle_the_same_way(content: Content) -> None:
    """The clustering is only there from its version on."""
    terrain = Terrain(content.blocks, 1, version=CLUSTER_VERSION - 1)
    assert terrain.lush("grass", 5) == pytest.approx(1.0)
    newer = Terrain(content.blocks, 1, version=CLUSTER_VERSION)
    spread = {newer.lush("grass", x) for x in range(0, 400, 7)}
    assert len(spread) > len(range(0, 400, 7)) // 2
    assert min(spread) < 1 < max(spread)
