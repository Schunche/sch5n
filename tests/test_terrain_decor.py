# Copyright (c) 2026 Schunche
"""Decorations of the generated land never float, stack or grow on nothing."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.world.terrain import BARE_GRASS_VERSION, MAX_CY, MIN_CY, Terrain
from sch5n.world.tilemap import CHUNK_SIZE

if TYPE_CHECKING:
    from sch5n.game.content import BlockDef, Content

SEEDS = (4242, 7, 123456, 2026)
"""Worlds to check; several, so that rare placements meet each other."""
VERSIONS = (1, 2, 3, 6, 7)
"""Terrain versions that saved worlds may still use."""
STRIPS = range(-24, 25)
"""Chunk columns checked: some fifteen hundred tiles of land per world."""
STRUCTURE = frozenset({
    "oak_planks",
    "stone_bricks",
    "sandstone",
    "terracotta",
    "ice",
    "snow",
})
"""Building materials: the plans of the buildings hold them up."""
FREE_PLANTS = {"lily_pad": {"water"}}
"""Where plants that the data gives no ground for grow."""
EVERY_VERSION = ("tall_grass", "poppy", "cactus", "dead_bush", "mushroom")
"""Decorations that every version has, and the test must have met."""
MODERN = 2
"""First terrain version with the rocks, logs and wetland plants."""
MODERN_ONLY = (
    "fern",
    "lily_pad",
    "cattail",
    "glow_crystal",
)
"""Decorations only the later versions have."""
LOOSE_COBBLE = ("cobblestone",)
"""Decorations of terrain versions 2 to 6 only: heaps of cobblestone on
woods and plains, which looked like stray pillars."""
LOWEST_ROW = 2
"""Rows kept clear of the top of a strip when looking one tile above."""


def strip(terrain: Terrain, cx: int) -> np.ndarray:
    """Make a whole column of chunks, top to bottom, as one block array.

    Returns:
        np.ndarray: The blocks of the 32 columns, rows from the sky down.

    """
    out = np.zeros(((MAX_CY - MIN_CY + 1) * CHUNK_SIZE, CHUNK_SIZE), np.uint16)
    for cy in range(MIN_CY, MAX_CY + 1):
        chunk = terrain.chunk(cx, cy)
        if chunk is not None:
            top = (cy - MIN_CY) * CHUNK_SIZE
            out[top : top + CHUNK_SIZE] = chunk.blocks
    return out


def solid(block: BlockDef | None) -> bool:
    """Tell whether a tile holds something to stand on.

    Returns:
        bool: True for a solid block.

    """
    return block is not None and block.spec.solid


def faults_of(
    block: BlockDef | None,
    below: BlockDef | None,
    above: BlockDef | None,
    *,
    aloft: bool,
) -> list[str]:
    """Find what is wrong with a tile, from the tiles around it.

    Returns:
        list[str]: A short description of each fault.

    """
    if block is None:
        return []
    name = block.name
    under = below.name if below else "air"
    found = []
    grows = set(block.spec.plant_on) | FREE_PLANTS.get(name, set())
    if grows:
        if under not in grows | {name}:
            found.append(f"plant {name} over {under}")
        if above is not None and above.name != name:
            found.append(f"{above.name} on top of {name}")
    if block.spec.stands and not solid(below) and under != name:
        found.append(f"{name} standing over {under}")
    if block.spec.clings and not (solid(below) or solid(above)):
        found.append(f"{name} clinging to nothing")
    if (
        aloft
        and solid(block)
        and not solid(below)
        and name not in STRUCTURE
        and not name.endswith("_log_leaf")
    ):
        found.append(f"solid {name} over {under}")
    return found


def look(
    content: Content, seed: int, version: int
) -> tuple[Counter[str], set[str]]:
    """Check every decoration of a world for support and for company.

    Returns:
        tuple[Counter[str], set[str]]: Each fault, and how often it
        happened; and the names of the blocks that were looked at.

    """
    terrain = Terrain(content.blocks, seed, version=version)
    by_id: dict[int, BlockDef] = {block.id: block for block in content.blocks}
    found: Counter[str] = Counter()
    seen: set[str] = set()
    for cx in STRIPS:
        blocks = strip(terrain, cx)
        for lx in range(CHUNK_SIZE):
            ground = terrain.surface(cx * CHUNK_SIZE + lx) - (
                MIN_CY * CHUNK_SIZE
            )
            column = [by_id.get(int(b)) for b in blocks[:, lx]]
            for y in range(len(column) - 1, LOWEST_ROW, -1):
                block = column[y - 1]
                if block is not None:
                    seen.add(block.name)
                found.update(
                    faults_of(
                        block, column[y], column[y - 2], aloft=y <= ground
                    )
                )
    return found, seen


@pytest.mark.parametrize("version", VERSIONS)
def test_decorations_rest_on_the_ground(
    content: Content, version: int
) -> None:
    """No rock, log or plant floats, grows on bare air or carries another."""
    total: Counter[str] = Counter()
    seen: set[str] = set()
    for seed in SEEDS:
        found, looked = look(content, seed, version)
        total += found
        seen |= looked
    assert not total, dict(total)
    wanted = {*EVERY_VERSION, *(MODERN_ONLY if version >= MODERN else ())}
    if MODERN <= version < BARE_GRASS_VERSION:
        wanted.update(LOOSE_COBBLE)
    assert wanted <= seen, wanted - seen
