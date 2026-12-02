# Copyright (c) 2026 Schunche
"""Scan generated land for things that float, hang or have no way in."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, Any

import numpy as np
import pytest

from sch5n.game.content import AIR, TreePart
from sch5n.world.anchors import label
from sch5n.world.terrain import (
    DOORSTEP_VERSION,
    HUT_WIDTH,
    LAKEBED_VERSION,
    LONE_ROCK_VERSION,
    MAX_CY,
    MIN_CY,
    TERRAIN_VERSION,
    Terrain,
)
from sch5n.world.tilemap import CHUNK_SIZE

if TYPE_CHECKING:
    from collections.abc import Callable

    from sch5n.game.content import BlockDef, Content

SCAN_SEEDS = range(1, 9)
"""Worlds scanned for faults."""
SCAN_CHUNKS = range(-8, 8)
"""Chunk columns of each world that are scanned, a little over 500 tiles."""
EDGE = 12
"""Columns at either side of a scan left out, where a tree or a cave may
continue into chunks that were not made."""
TOP_ROW = MIN_CY * CHUNK_SIZE
"""The row of the first row of a scan."""
VINE_WORLD = 10
VINE_CHUNKS = range(32, 35)
"""A world, and the chunk columns of it, where a glow vine hung from a tile
of rock that the ground clears (version 28), by the wall of a vault."""
LAKE_WORLD = 35
LAKE_CHUNKS = range(-18, -12)
"""A world, and chunk columns of it, where a cave lake lay over a hole of
three tiles (at column -506, row 57) in version 29: a passage cut the floor of
the lake down to a slab of rock that the anchoring then cleared."""
HUT_WORLDS = range(1, 41)
HUT_CELLS = range(-8, 9)
"""Worlds, and cells of a world, whose huts are looked at."""
BLOCKED_HUTS = ((3, -79), (11, 647), (25, -23))
"""Worlds, and left columns of a hut in them, whose door opened into the
ground in version 28."""


def scan_blocks(
    content: Content, seed: int, chunks: range, version: int
) -> np.ndarray:
    """Assemble the blocks of some chunk columns, from the sky to the floor.

    Returns:
        np.ndarray: Block ids, `[row, column]`.

    """
    terrain = Terrain(content.blocks, seed, version=version)
    rows = (MAX_CY - MIN_CY + 1) * CHUNK_SIZE
    out = np.zeros((rows, len(chunks) * CHUNK_SIZE), dtype=np.uint16)
    for index, cx in enumerate(chunks):
        for cy in range(MIN_CY, MAX_CY + 1):
            chunk = terrain.chunk(cx, cy)
            if chunk is not None:
                y = (cy - MIN_CY) * CHUNK_SIZE
                x = index * CHUNK_SIZE
                out[y : y + CHUNK_SIZE, x : x + CHUNK_SIZE] = chunk.blocks
    return out


def flag(content: Content, wanted: set[str] | None = None) -> dict[str, int]:
    """Map block names to ids.

    Returns:
        dict[str, int]: The ids of the blocks of `wanted`, all if `None`.

    """
    return {
        block.name: block.id
        for block in content.blocks
        if wanted is None or block.name in wanted
    }


def which(content: Content, test: Callable[[Any], object]) -> np.ndarray:
    """Make a table that tells, for each block id, whether `test` holds.

    Returns:
        np.ndarray: One flag per id, with room for ids that are not blocks.

    """
    table = np.zeros(len(content.blocks.solid) + 8, dtype=bool)
    for block in content.blocks:
        table[block.id] = bool(test(block.spec))
    return table


def shifted(grid: np.ndarray, dy: int, dx: int) -> np.ndarray:
    """Look at the neighbour of every tile: `out[y, x] = grid[y+dy, x+dx]`.

    Returns:
        np.ndarray: The same shape; false past the edge.

    """
    out = np.zeros_like(grid)
    height, width = grid.shape
    out[
        max(-dy, 0) : height - max(dy, 0), max(-dx, 0) : width - max(dx, 0)
    ] = grid[
        max(dy, 0) : height - max(-dy, 0), max(dx, 0) : width - max(-dx, 0)
    ]
    return out


def faults(content: Content, blocks: np.ndarray) -> Counter[str]:  # ruff: ignore[too-many-locals]
    """Find what floats, hangs from nothing or grows on the wrong ground.

    Only the middle of the scan is judged, so what the edge cuts off is not
    counted.

    Returns:
        Counter[str]: How many tiles have each fault.

    """
    solid = which(content, lambda _: False)
    solid[: len(content.blocks.solid)] = content.blocks.solid
    trunk = which(content, lambda s: s.tree is TreePart.TRUNK)
    crown = which(content, lambda s: s.tree is TreePart.CROWN)
    holds = (
        solid
        | trunk
        | which(content, lambda s: s.crafting_side is not None or s.climbable)
    )
    stands = which(content, lambda s: s.stands or s.door is not None)
    found: Counter[str] = Counter()
    middle = np.zeros(blocks.shape, dtype=bool)
    middle[:, EDGE:-EDGE] = True
    held = holds[blocks]
    near = [
        shifted(held, dy, dx) for dy, dx in ((1, 0), (-1, 0), (0, -1), (0, 1))
    ]
    below, above = near[0], near[1]
    below_stands = shifted(stands[blocks], 1, 0)
    mounts = which(content, lambda s: s.mounts)[blocks]
    found["torch"] = int(
        (mounts & ~(below | above | near[2] | near[3]) & middle).sum()
    )
    found["standing"] = int(
        (stands[blocks] & ~below & ~below_stands & middle).sum()
    )
    clings = which(content, lambda s: s.clings)[blocks]
    found["clinging"] = int((clings & ~(below | above) & middle).sum())
    ladders = which(content, lambda s: s.climbable)[blocks]
    found["ladder"] = int(
        (ladders & ~(below | above | near[2] | near[3]) & middle).sum()
    )
    by_name = flag(content)
    ground = shifted(blocks, 1, 0)
    for block in content.blocks:
        grows: BlockDef = block
        if not grows.spec.plant_on:
            continue
        allowed = [by_name[n] for n in grows.spec.plant_on if n in by_name]
        wrong = (blocks == block.id) & ~np.isin(ground, allowed) & middle
        found[f"on wrong ground: {block.name}"] = int(wrong.sum())
    liquid = np.zeros(len(solid), dtype=bool)
    liquid[: len(content.blocks.liquid)] = content.blocks.liquid
    found["liquid over air"] = int(
        (liquid[blocks] & (shifted(blocks, 1, 0) == AIR) & middle).sum()
    )
    trees = trunk[blocks] | crown[blocks]
    names, _ = label(trees)
    rooted = np.unique(names[trunk[blocks] & below])
    found["tree in the air"] = int(
        (trees & ~np.isin(names, rooted) & middle).sum()
    )
    return +found


@pytest.mark.parametrize("seed", SCAN_SEEDS)
def test_nothing_floats_hangs_from_nothing_or_grows_on_wrong_ground(
    content: Content, seed: int
) -> None:
    """Torches, signs, doors, vines, plants and trees have what holds them."""
    blocks = scan_blocks(content, seed, SCAN_CHUNKS, TERRAIN_VERSION)
    assert not faults(content, blocks)


def test_a_cave_vine_hung_from_rock_the_ground_clears_before_version_29(
    content: Content,
) -> None:
    """A glow vine at a vault's corner hung from a lone tile cleared away."""
    old = scan_blocks(content, VINE_WORLD, VINE_CHUNKS, LONE_ROCK_VERSION - 1)
    new = scan_blocks(content, VINE_WORLD, VINE_CHUNKS, LONE_ROCK_VERSION)
    assert faults(content, old)["clinging"] == 1
    assert not faults(content, new)


def test_a_cave_lake_hung_over_a_hole_before_version_30(
    content: Content,
) -> None:
    """The slab that a lake lay on was cleared as a floating mass of rock."""
    old = scan_blocks(content, LAKE_WORLD, LAKE_CHUNKS, LAKEBED_VERSION - 1)
    new = scan_blocks(content, LAKE_WORLD, LAKE_CHUNKS, LAKEBED_VERSION)
    assert faults(content, old) == {"liquid over air": 3}
    assert not faults(content, new)


def door_tiles(terrain: Terrain) -> list[tuple[int, int, int, int]]:
    """List what stands outside the door of each hut of a world.

    Returns:
        list[tuple[int, int, int, int]]: Left column and floor row of each
        hut, and the blocks one and two tiles above the floor outside the
        door.

    """
    out = []
    for cell in HUT_CELLS:
        hut = terrain._hut_spot(cell)  # ruff: ignore[private-member-access]
        if hut is None:
            continue
        left, floor = hut
        tiles = []
        for lift in (1, 2):
            x, y = left - 1, floor - lift
            chunk = terrain.chunk(x // CHUNK_SIZE, y // CHUNK_SIZE)
            tiles.append(
                0
                if chunk is None
                else int(chunk.blocks[y % CHUNK_SIZE, x % CHUNK_SIZE])
            )
        out.append((left, floor, tiles[0], tiles[1]))
    return out


def blocked_doors(content: Content, seed: int, version: int) -> list[int]:
    """Find the huts of a world whose door has solid ground in front of it.

    Returns:
        list[int]: The left column of each.

    """
    terrain = Terrain(content.blocks, seed, version=version)
    return [
        left
        for left, _, low, high in door_tiles(terrain)
        if content.blocks.solid[low] or content.blocks.solid[high]
    ]


def test_a_hut_door_opened_into_the_ground_before_version_29(
    content: Content,
) -> None:
    """A hut floor took its own columns, not the ground at the door."""
    for seed, left in BLOCKED_HUTS:
        assert left in blocked_doors(content, seed, DOORSTEP_VERSION - 1)
        assert left not in blocked_doors(content, seed, DOORSTEP_VERSION)


def test_no_hut_door_opens_into_the_ground(content: Content) -> None:
    """In front of every door there is room to walk in from the ground."""
    total = 0
    for seed in HUT_WORLDS:
        assert not blocked_doors(content, seed, TERRAIN_VERSION), seed
        total += len(door_tiles(Terrain(content.blocks, seed)))
    assert total >= HUT_WIDTH
