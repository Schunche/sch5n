# Copyright (c) 2026 Schunche
"""Huts, shrines, mines, puddles, ice and spawn, tidied in version 16."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.game.mining import mount_held, mount_variant
from sch5n.world.anchors import label
from sch5n.world.terrain import (
    MAX_CY,
    MIN_CY,
    SHRINES,
    SHRINES_TIDY,
    STRUCTURES_VERSION,
    VAULT_BOX,
    VAULT_CELL_V5,
    WATER_LEVEL,
    Terrain,
)
from sch5n.world.tilemap import CHUNK_SIZE, TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

NEW = STRUCTURES_VERSION
OLD = STRUCTURES_VERSION - 1
SEEDS = (3, 4, 9)
"""Worlds with huts, tundra shrines and mineshafts near the home column."""
CELLS = range(-8, 9)
"""Cells of the buildings looked at, a couple of thousand columns."""
SPAWN_SEEDS = (15, 19, 33, 45, 60)
"""Worlds whose lake at the home column sent the spawn up a cliff."""
PUDDLES = ((5, 1), (13, 7), (21, 3))
"""Worlds, and a chunk column of each, with one tile of water in a dip."""
FLOES = ((1, -13), (20, -7))
"""The same for a single tile of ice on a lake."""


def world(content: Content, seed: int, version: int) -> TileMap:
    """Make a tile map that generates the terrain of a seed.

    Returns:
        TileMap: The map, empty until chunks are asked for.

    """
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, seed, version=version)
    return tilemap


def torches(terrain: Terrain) -> list[tuple[int, int]]:
    """Find the tiles torches of huts, shrines and mines are put at.

    Returns:
        list[tuple[int, int]]: Column and row of each.

    """
    found = []
    for cell in CELLS:
        hut = terrain._hut_spot(cell)  # ruff: ignore[private-member-access]
        if hut is not None:
            found.append((hut[0] + 1, hut[1] - 3))
        shrine = terrain._shrine_at(cell)  # ruff: ignore[private-member-access]
        if shrine is not None:
            left, floor, kind = shrine
            rows, _ = terrain._shrine_design(kind)  # ruff: ignore[private-member-access]
            found.extend(
                (left + dx, floor - (len(rows) - 1 - dy))
                for dy, row in enumerate(rows)
                for dx, char in enumerate(row)
                if char == "T"
            )
        for cell_y in range(8):
            mine = terrain._mine_at(cell, cell_y)  # ruff: ignore[private-member-access]
            if mine is not None:
                left, row, length = mine
                found.extend(
                    (left + dx, row) for dx in range(6, length - 1, 12)
                )
    return found


@pytest.mark.parametrize("seed", SEEDS)
def test_every_torch_of_a_building_leans_on_what_holds_it(
    content: Content, seed: int
) -> None:
    """A torch has something to hang on, and is drawn leaning on it."""
    tilemap = world(content, seed, NEW)
    assert tilemap.terrain is not None
    spots = torches(tilemap.terrain)
    assert spots
    torch = content.blocks.id_of("torch")
    for x, y in spots:
        tilemap.ensure_area(x - 1, y - 1, x + 2, y + 2)
        assert tilemap.get(x, y) == torch
        assert mount_held(tilemap, x, y)
        assert tilemap.get_variant(x, y) == mount_variant(tilemap, x, y)


def test_a_hut_torch_used_to_hang_in_the_air(content: Content) -> None:
    """Beside the open door nothing held it; and it leaned at random."""
    tilemap = world(content, 3, OLD)
    assert tilemap.terrain is not None
    hut = next(
        spot
        for cell in CELLS
        if (spot := tilemap.terrain._hut_spot(cell))  # ruff: ignore[private-member-access]
    )
    x, y = hut[0] + 1, hut[1] - 2
    tilemap.ensure_area(x - 1, y - 1, x + 2, y + 2)
    assert tilemap.get(x, y) == content.blocks.id_of("torch")
    assert not mount_held(tilemap, x, y)


def solid_without_neighbours(content: Content, blocks: np.ndarray) -> int:
    """Count solid blocks that touch no solid block side to side.

    Returns:
        int: Such blocks, not at the edge.

    """
    solid = content.blocks.solid[blocks]
    padded = np.pad(solid, 1)
    near = (
        padded[:-2, 1:-1]
        | padded[2:, 1:-1]
        | padded[1:-1, :-2]
        | padded[1:-1, 2:]
    )
    lone = solid & ~near
    lone[:, :1] = lone[:, -1:] = False
    return int(lone.sum())


def column_strip(
    content: Content, seed: int, version: int, columns: range
) -> np.ndarray:
    """Assemble the blocks of chunk columns.

    Returns:
        np.ndarray: Block ids, `[row, column]`.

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


def pieces(rows: tuple[str, ...]) -> int:
    """Count the masses of wall of a shrine, tiles joined side to side.

    Returns:
        int: The masses.

    """
    solid = np.array([[char == "s" for char in row] for row in rows])
    return label(solid)[1]


def test_every_shrine_is_one_piece() -> None:
    """The domes of two touched the walls at corners only, and hung there."""
    for kind, (rows, _) in {**SHRINES, **SHRINES_TIDY}.items():
        assert pieces(rows) == 1, kind
    for kind, (rows, _) in SHRINES_TIDY.items():
        assert pieces(SHRINES[kind][0]) > 1
        assert len(rows[0]) == len(SHRINES[kind][0][0])
        assert len(rows) == len(SHRINES[kind][0])


def test_snow_is_not_piled_over_ground_a_cave_took(content: Content) -> None:
    """A drift over a hole left by the anchoring hung there alone."""
    old = column_strip(content, 4, OLD, range(6, 9))
    new = column_strip(content, 4, NEW, range(6, 9))
    assert solid_without_neighbours(content, old) > 0
    assert solid_without_neighbours(content, new) == 0


def test_no_mineshaft_runs_through_a_vault(content: Content) -> None:
    """The corridor ran through its rooms and its beams hung in them."""
    wide, high = VAULT_BOX
    cell = VAULT_CELL_V5
    for version, expected in ((OLD, True), (NEW, False)):
        found = False
        for seed in range(1, 7):
            terrain = Terrain(content.blocks, seed, version=version)
            vaults = [
                (v[0], v[1])
                for cx in range(-1500 // cell[0], 1500 // cell[0] + 1)
                for cy in range(-3, 12)
                if (v := terrain._vault_at(cx, cy))  # ruff: ignore[private-member-access]
            ]
            for cx in range(-20, 21):
                for cy in range(20):
                    mine = terrain._mine_at(cx, cy)  # ruff: ignore[private-member-access]
                    if mine is None:
                        continue
                    left, row, length = mine
                    found |= any(
                        vx < left + length
                        and left < vx + wide
                        and vy < row + 2
                        and row - 3 < vy + high
                        for vx, vy in vaults
                    )
        assert found is expected


def lone_water(content: Content, blocks: np.ndarray) -> int:
    """Count tiles of water at the water level with no water beside them.

    Returns:
        int: Such tiles.

    """
    row = blocks[WATER_LEVEL - MIN_CY * CHUNK_SIZE] == content.blocks.id_of(
        "water"
    )
    return int((row[1:-1] & ~row[:-2] & ~row[2:]).sum())


def test_no_tile_of_water_lies_alone_in_a_dip(content: Content) -> None:
    """A dip a single row under the water level held one tile of water."""
    old = sum(
        lone_water(
            content, column_strip(content, seed, OLD, range(cx, cx + 1))
        )
        for seed, cx in PUDDLES
    )
    new = sum(
        lone_water(
            content, column_strip(content, seed, NEW, range(cx, cx + 1))
        )
        for seed, cx in PUDDLES
    )
    assert old > 0
    assert new == 0


def test_no_single_tile_of_ice_floats_on_a_lake(content: Content) -> None:
    """A lone column of the tundra among other ground froze on its own."""
    old = new = 0
    for seed, cx in FLOES:
        old += solid_without_neighbours(
            content, column_strip(content, seed, OLD, range(cx, cx + 1))
        )
        new += solid_without_neighbours(
            content, column_strip(content, seed, NEW, range(cx, cx + 1))
        )
    assert old > 0
    assert new == 0


def test_the_spawn_point_is_on_level_ground(content: Content) -> None:
    """With a lake at the home column the spawn went up a cliff."""
    for seed in SPAWN_SEEDS:
        old = Terrain(content.blocks, seed, version=OLD)
        new = Terrain(content.blocks, seed, version=NEW)
        assert not old._is_level(old.dry_column(0))  # ruff: ignore[private-member-access]
        assert new._is_level(new.dry_column(0))  # ruff: ignore[private-member-access]
