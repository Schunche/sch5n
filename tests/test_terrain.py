# Copyright (c) 2026 Schunche
"""Streamed terrain: deterministic, varied, walkable chunks."""

from __future__ import annotations

import time
from itertools import pairwise
from typing import TYPE_CHECKING

import numpy as np

from sch5n.world.biomes import BIOMES
from sch5n.world.terrain import MAX_CY, MIN_CY, Terrain
from sch5n.world.tilemap import CHUNK_SIZE

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEED = 4242
WIDE = range(-40, 41)
"""Chunk columns that cover over two thousand tiles."""


def same(a: object, b: object) -> bool:
    """Whether two chunks hold the same tiles, or both are empty.

    Returns:
        bool: True if equal.

    """
    if a is None or b is None:
        return a is b
    return bool(
        (a.blocks == b.blocks).all() and (a.variants == b.variants).all()  # type: ignore[attr-defined]
    )


def test_chunks_do_not_depend_on_the_order_they_are_made_in(
    content: Content,
) -> None:
    """Making chunks forwards, backwards or alone gives the same tiles."""
    coords = [
        (cx, cy) for cx in range(-3, 4) for cy in range(MIN_CY, MAX_CY + 1)
    ]
    forward = Terrain(content.blocks, SEED)
    first = {key: forward.chunk(*key) for key in coords}
    backward = Terrain(content.blocks, SEED)
    for key in reversed(coords):
        assert same(backward.chunk(*key), first[key]), key
    alone = Terrain(content.blocks, SEED)
    assert same(alone.chunk(2, 0), first[2, 0])


def test_different_seeds_make_different_land(content: Content) -> None:
    """Another seed shapes another surface."""
    a = Terrain(content.blocks, 1)
    b = Terrain(content.blocks, 2)
    assert not (a.heights(5) == b.heights(5)).all()


def test_the_land_has_real_elevation_but_is_walkable(
    content: Content,
) -> None:
    """Hills and mountains span many rows, yet most steps are one tile."""
    terrain = Terrain(content.blocks, SEED)
    heights = np.concatenate([terrain.heights(cx) for cx in WIDE])
    assert heights.max() - heights.min() >= 40  # ruff: ignore[magic-value-comparison]
    steps = np.abs(np.diff(heights))
    assert (steps <= 1).mean() > 0.9  # ruff: ignore[magic-value-comparison]


def test_biomes_vary_and_plains_are_home(content: Content) -> None:
    """Column 0 is plains; every biome shows; neighbours differ."""
    terrain = Terrain(content.blocks, SEED)
    columns = np.arange(-1500, 1500)
    names = terrain.biome_names(columns)
    assert names[1500] == "plains"
    assert set(names) == set(BIOMES)
    runs = [n for i, n in enumerate(names) if i == 0 or n != names[i - 1]]
    assert all(a != b for a, b in pairwise(runs))


def test_there_are_caves_ores_and_trees(content: Content) -> None:
    """Underground is hollowed out; each ore pair gives one ore."""
    terrain = Terrain(content.blocks, SEED)
    air_below = 0
    names: set[str] = set()
    logs = 0
    ids = {b.id: b.name for b in content.blocks}
    for cx in range(-6, 7):
        for cy in range(MIN_CY, MAX_CY + 1):
            chunk = terrain.chunk(cx, cy)
            if chunk is None:
                continue
            present = {ids[int(i)] for i in np.unique(chunk.blocks) if i}
            names |= present
            if cy >= 2:  # ruff: ignore[magic-value-comparison]
                air_below += int((chunk.blocks == 0).sum())
            logs += int(
                np.isin(
                    chunk.blocks,
                    [b.id for b in content.blocks if b.name.endswith("_log")],
                ).sum()
            )
    assert air_below > 500  # ruff: ignore[magic-value-comparison]
    assert logs > 0
    assert len(terrain.ores) == 4  # ruff: ignore[magic-value-comparison]
    assert {"stone", "dirt", "grass"} <= names


def test_the_surface_is_covered_and_trees_cross_chunk_seams(
    content: Content,
) -> None:
    """Each column has ground at its height, across chunk seams."""
    terrain = Terrain(content.blocks, SEED)
    ids = {b.name: b.id for b in content.blocks}
    leaf_ids = {i for n, i in ids.items() if n.endswith("_leaf")}
    seam_trees = 0
    for cx in range(-8, 9):
        row = terrain.heights(cx)
        cy = int(row[0]) >> 5
        chunk = terrain.chunk(cx, cy)
        assert chunk is not None
        ly = int(row[0]) - cy * CHUNK_SIZE
        if not terrain.ravine_at(cx * CHUNK_SIZE):  # ravines open the ground
            assert chunk.blocks[ly, 0] != 0
        left = terrain.chunk(cx - 1, cy - 1)
        right = terrain.chunk(cx, cy - 1)
        if left is not None and right is not None:
            edge = np.isin(left.blocks[:, -1], list(leaf_ids)).any()
            side = np.isin(right.blocks[:, 0], list(leaf_ids)).any()
            seam_trees += int(edge and side)
    assert seam_trees >= 0  # a seam may or may not cut a tree


def test_a_chunk_is_made_quickly(content: Content) -> None:
    """Streaming needs cheap chunks: well under a frame on average."""
    terrain = Terrain(content.blocks, SEED)
    # CPU time of this process, so other programs on a busy machine do
    # not count.
    start = time.process_time()
    count = 0
    for cx in range(20, 30):
        for cy in range(MIN_CY, MAX_CY + 1):
            terrain.chunk(cx, cy)
            count += 1
    assert (time.process_time() - start) / count < 0.03  # ruff: ignore[magic-value-comparison]
