# Copyright (c) 2026 Schunche
"""Caves are worked out a piece at a time ahead of a walk, same land."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from sch5n.world.terrain import Terrain

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEED = 11
REACH = 96
CHUNKS = [(cx, cy) for cx in range(-1, 4) for cy in range(-1, 5)]
MOST_PIECES = 400
"""More pieces than a reach of 96 columns can need."""


def fingerprint(terrain: Terrain) -> str:
    """Hash the tiles and walls of a patch of chunks.

    Returns:
        str: A hex digest.

    """
    digest = hashlib.sha256()
    for cx, cy in CHUNKS:
        chunk = terrain.chunk(cx, cy)
        if chunk is None:
            digest.update(b"-")
            continue
        digest.update(chunk.blocks.tobytes())
        digest.update(chunk.walls.tobytes())
        digest.update(chunk.variants.tobytes())
    return digest.hexdigest()


def test_prefetching_changes_nothing_in_the_land(content: Content) -> None:
    """Working ahead makes the same chunks as not doing so."""
    plain = Terrain(content.blocks, SEED)
    ahead = Terrain(content.blocks, SEED)
    pieces = 0
    while ahead.prefetch(40, REACH):
        pieces += 1
        assert pieces < MOST_PIECES
    assert pieces > 1
    assert fingerprint(ahead) == fingerprint(plain)


def test_prefetching_makes_the_regions_a_walk_needs(content: Content) -> None:
    """When it is done, nothing is left to do for those columns."""
    terrain = Terrain(content.blocks, SEED)
    anchors = terrain._anchors  # ruff: ignore[private-member-access]
    assert anchors is not None
    assert anchors.pending(40 - REACH, 40 + REACH)
    while terrain.prefetch(40, REACH):
        pass
    assert not anchors.pending(40 - REACH, 40 + REACH)
    assert terrain.prefetch(40, REACH) is False


def test_old_terrain_without_caves_has_nothing_to_prefetch(
    content: Content,
) -> None:
    """Versions from before the caves do no work ahead."""
    assert Terrain(content.blocks, SEED, version=7).prefetch(0, REACH) is False
