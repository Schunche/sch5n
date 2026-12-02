# Copyright (c) 2026 Schunche
"""Uneven layers under the surface: no even stripes (terrain version 31)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.world.terrain import LAYERS_VERSION, TERRAIN_VERSION, Terrain
from sch5n.world.tilemap import CHUNK_SIZE
from tests.test_terrain_polish import fingerprint

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEEDS = (4242, 7)
LAND_V31 = ("e8e64de28d3d475a", "8ed6a7bbe9bfb7e5")
"""Fingerprint of the land of `SEEDS` in version 31, as `fingerprint` of
`test_terrain_polish.py` makes it."""
DESERT_SEED = 11
DESERT = (-490, -390)
PLAINS = (-35, 40)
"""Columns that lie in the desert of seed `DESERT_SEED` and in the plains of
seed 4242."""
ROWS = 40
"""Rows under the surface that are looked at."""
MANY_KINDS = 7
"""Fewest different thicknesses that an uneven layer shows over 100 columns."""


def under_surface(
    terrain: Terrain, span: tuple[int, int], order: int = 1
) -> np.ndarray:
    """Cut the blocks under the surface of each column out of the chunks.

    Returns:
        np.ndarray: Block ids, indexed `[depth, column]`, with the chunks
        made in the order of `order` (-1 to go from the last).

    """
    first, last = span
    columns = range(first, last)
    tops = [terrain.surface(x) for x in columns]
    low, high = min(tops) // CHUNK_SIZE, (max(tops) + ROWS) // CHUNK_SIZE
    chunks = {}
    for cx in list(range(first // CHUNK_SIZE, (last - 1) // CHUNK_SIZE + 1))[
        ::order
    ]:
        for cy in range(low, high + 1):
            chunks[cx, cy] = terrain.chunk(cx, cy)
    out = np.zeros((ROWS, last - first), dtype=np.int64)
    for index, (x, top) in enumerate(zip(columns, tops, strict=True)):
        for depth in range(ROWS):
            y = top + depth
            chunk = chunks[x // CHUNK_SIZE, y // CHUNK_SIZE]
            assert chunk is not None
            out[depth, index] = chunk.blocks[y % CHUNK_SIZE, x % CHUNK_SIZE]
    return out


def run_of(column: np.ndarray, block: int) -> int:
    """Count the rows of `block` from the top of a column of blocks.

    Returns:
        int: The thickness of the top layer, if it is made of `block`.

    """
    other = np.nonzero(column != block)[0]
    return int(other[0]) if len(other) else len(column)


def test_version_31_land_is_pinned(content: Content) -> None:
    """The land of version 31 stays as it is, so saved worlds keep theirs."""
    assert TERRAIN_VERSION >= LAYERS_VERSION
    found = tuple(fingerprint(content, seed, LAYERS_VERSION) for seed in SEEDS)
    assert found == LAND_V31


def test_the_sand_of_the_desert_is_not_an_even_stripe(
    content: Content,
) -> None:
    """The top layer of the desert swings in thickness along the land."""
    sand = content.blocks.id_of("sand")
    spread = {}
    kinds = {}
    for version in (LAYERS_VERSION - 1, LAYERS_VERSION):
        found = under_surface(
            Terrain(content.blocks, DESERT_SEED, version=version), DESERT
        )
        thick = np.array([run_of(column, sand) for column in found.T])
        spread[version] = float(thick.std())
        kinds[version] = len(set(thick.tolist()))
    assert spread[LAYERS_VERSION] > 2 * spread[LAYERS_VERSION - 1]
    assert kinds[LAYERS_VERSION] >= MANY_KINDS > kinds[LAYERS_VERSION - 1]


def test_the_dirt_of_the_plains_and_its_stone_interleave(
    content: Content,
) -> None:
    """Dirt swings in depth, with stone reaching up and dirt lying in stone."""
    dirt = content.blocks.id_of("dirt")
    stone = content.blocks.id_of("stone")
    kinds = {}
    pockets = {}
    for version in (LAYERS_VERSION - 1, LAYERS_VERSION):
        found = under_surface(
            Terrain(content.blocks, SEEDS[0], version=version), PLAINS
        )
        kinds[version] = len(set((found[1:9] == dirt).sum(0).tolist()))
        # Stone tiles with dirt both above and below: stone reaching up into
        # the dirt, or the dirt that lies in the stone.
        pockets[version] = int(
            (
                (found[1:-1] == stone)
                & (found[:-2] == dirt)
                & (found[2:] == dirt)
            ).sum()
        )
    assert kinds[LAYERS_VERSION] > kinds[LAYERS_VERSION - 1]
    assert pockets[LAYERS_VERSION] != pockets[LAYERS_VERSION - 1]


def test_layers_do_not_depend_on_the_order_chunks_are_made_in(
    content: Content,
) -> None:
    """Chunk edges show no seam: any order of making chunks gives the same."""
    span = (DESERT[0], DESERT[0] + 3 * CHUNK_SIZE)
    first = under_surface(
        Terrain(content.blocks, DESERT_SEED, version=LAYERS_VERSION), span
    )
    second = under_surface(
        Terrain(content.blocks, DESERT_SEED, version=LAYERS_VERSION), span, -1
    )
    assert (first == second).all()
