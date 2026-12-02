# Copyright (c) 2026 Schunche
"""The caches of the land stay small, and emptying them changes nothing."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

import numpy as np

from sch5n.world import anchors, caves, terrain
from sch5n.world.terrain import MAX_CY, MIN_CY, REGION, Terrain

if TYPE_CHECKING:
    from sch5n.game.content import Content


SEED = 2718
WALK = list(range(-2, 3))
"""Chunk columns walked."""
SMALL = 3
"""Entries the small caches of the land may keep in the tight run."""
FAR = 1_000_000
"""A column far enough that a recursion of one region at a time fails."""


def walk(land: Terrain) -> str:
    """Make a strip of chunks from top to bottom and hash them.

    Returns:
        str: A hex digest of every block, wall and variant.

    """
    digest = hashlib.sha256()
    for cx in WALK:
        for cy in range(MIN_CY, MAX_CY + 1):
            chunk = land.chunk(cx, cy)
            if chunk is None:
                digest.update(b"-")
                continue
            digest.update(chunk.blocks.tobytes())
            digest.update(chunk.walls.tobytes())
            digest.update(chunk.variants.tobytes())
    return digest.hexdigest()


def shrink(monkeypatch: object) -> None:
    """Make every cache hold as little as one chunk column can work with."""
    patch = monkeypatch.setattr  # type: ignore[attr-defined]
    patch(terrain, "CACHE_KEPT", SMALL)
    patch(terrain, "_LUSH_CACHE", SMALL)
    # A chunk needs about a hundred blocks of caves and a few regions at
    # once; below that the same work is done again for every chunk (13
    # times slower than with the real limits, the land the same).
    patch(caves, "KEEP", 64)
    patch(caves, "BLOCKS_KEPT", 160)
    patch(anchors, "KEPT", 3)


def test_emptying_the_caches_changes_nothing(
    content: Content, monkeypatch: object
) -> None:
    """Land made with caches that keep little is the same land."""
    plain = walk(Terrain(content.blocks, SEED))
    shrink(monkeypatch)
    small = Terrain(content.blocks, SEED)
    assert walk(small) == plain
    # Making the strip again, after everything was evicted, agrees too.
    assert walk(small) == plain


def test_asking_about_many_columns_fills_no_cache_past_its_limit(
    content: Content, monkeypatch: object
) -> None:
    """The small caches are emptied when they fill, and answer the same."""
    shrink(monkeypatch)
    land = Terrain(content.blocks, SEED)
    plain = Terrain(content.blocks, SEED)
    for column in range(0, 60_000, 400):
        assert land.is_land(column, 3, 2) == plain.is_land(column, 3, 2)
        land.lush("grass", column)
        land._hut_spot(column // 240)  # ruff: ignore[private-member-access]
        land._well_spot(column // 180)  # ruff: ignore[private-member-access]
    kept = (
        land._land,  # ruff: ignore[private-member-access]
        land._huts_made,  # ruff: ignore[private-member-access]
        land._wells_made,  # ruff: ignore[private-member-access]
        land._bounds,  # ruff: ignore[private-member-access]
    )
    assert all(len(cache) <= SMALL for cache in kept)
    assert len(land._lushness) <= SMALL + 1  # ruff: ignore[private-member-access]
    # What was forgotten is worked out again, the same.
    for column in range(0, 2000, 400):
        assert land.is_land(column, 3, 2) == plain.is_land(column, 3, 2)


def test_the_biome_of_a_far_column_is_found_without_recursion(
    content: Content,
) -> None:
    """A region a million columns out costs a loop, not a stack."""
    land = Terrain(content.blocks, SEED)
    far = land.biome_names(np.array([FAR, -FAR]))
    assert len(far) == 2  # ruff: ignore[magic-value-comparison]
    # The regions between are the ones a walk there would have found.
    walked = Terrain(content.blocks, SEED)
    for column in range(0, 20 * REGION, REGION):
        walked.biome_names(np.array([column]))
    assert walked.biome_names(np.array([20 * REGION - 1])) == land.biome_names(
        np.array([20 * REGION - 1])
    )
