# Copyright (c) 2026 Schunche
"""Uneven mesas, blended biome borders and rarer, darker buried vaults."""

from __future__ import annotations

import hashlib
import zlib
from collections import Counter
from itertools import pairwise
from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.game.content import AIR
from sch5n.world.terrain import (
    FLOOR_VERSION,
    MAX_CY,
    MIN_CY,
    POLISH_VERSION,
    SEALED_VERSION,
    Terrain,
)
from sch5n.world.tilemap import CHUNK_SIZE
from sch5n.world.vaults import (
    KINDS,
    LIGHT_GAP,
    Dice,
    design_vault,
    walls_around,
)

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEEDS = (4242, 7)
OLD_LAND = {
    1: ("ab0a85c5e558d46c", "84ee9f04974637a7"),
    2: ("f07252990171df05", "5a6561e53357c19b"),
    3: ("e5595edbb5c62607", "ecd27259640ffa0f"),
    4: ("fb2cc38f624055e9", "8b76110bc951508b"),
    5: ("01440f2052abd933", "208bba7772de91e9"),
    6: ("bb8b8c765f861a59", "3e86f8b304265adb"),
    7: ("52e180c1048d3b84", "ce077dbe2e3a560e"),
    8: ("95911015735f8783", "8b7a7d28d4e13350"),
    9: ("648328451931b44b", "000b0a4cddd0b45b"),
    10: ("b133ef60e4e702c5", "6d46179d2a617959"),
    11: ("1568e2320fd5a15e", "a789285d6f457a23"),
    12: ("26a8afdcca793272", "b7933f6e58c0de3f"),
    13: ("48b2beb695bc4d12", "985e74c402d2f45d"),
    14: ("13fe121a9c3abdab", "40981a76aec26f6b"),
    15: ("1dd0832c6b6290c7", "a834c9f98ea7c482"),
    16: ("3673f171c2449d33", "da36c9d660945f50"),
    17: ("9fceccd891f5c511", "da36c9d660945f50"),
    18: ("29991887f9a36ce1", "4a017210e2090ad6"),
    19: ("f2de07b470e647e5", "6b4b169430eab2a4"),
    20: ("9d9315c13ac9e7b0", "1d18fdb9c75af01d"),
    21: ("c30f1d1311218da9", "2a585e716d69e5e2"),
    22: ("02e8b8df0e6c6c37", "3a7efae2ee67838f"),
    23: ("02e8b8df0e6c6c37", "3a7efae2ee67838f"),
    24: ("c32dd352edf95cb0", "d3fab697150c9b34"),
    25: ("f5aa70d939c21aba", "b17cb088b2abcb0e"),
    26: ("f5aa70d939c21aba", "15e017f696fc0324"),
    27: ("f5aa70d939c21aba", "15e017f696fc0324"),
    28: ("66c00faedca9a57f", "b86bcfc699e76aa3"),
    29: ("66c00faedca9a57f", "b86bcfc699e76aa3"),
    30: ("66c00faedca9a57f", "b86bcfc699e76aa3"),
}
"""Fingerprints of the land (names of the blocks and walls of some chunks) of
seeds 4242 and 7 in each terrain version before the current one, each made
before the next version existed. Versions 2 and 3 were taken again once
their snowy peaks and acacia crowns were made to match the commits that
were current when those versions were.
Versions 1 and 2 still differ from those commits by the floating plants and
mushrooms that a later commit cleared on purpose (`test_terrain_decor.py`)."""
FIRST_CHUNK, LAST_CHUNK, CHUNK_STEP = -60, 60, 3
"""Columns of chunks fingerprinted."""
TERRACE_SEEDS = range(1, 13)
"""Worlds whose badlands are measured."""
TERRACE_SPAN = 2000
"""Columns on each side of the home column that are measured."""
MIN_STEP = 2
"""Smallest drop, in tiles, that counts as a step."""
KINDS_OF_STEP = 6
"""Fewest different step heights that version 5 shows."""
TALL_STEP = 8
"""A step that version 5 has, and that version 4 never made."""
HOLLOW_SEEDS = (3, 7)
"""Worlds checked for hollows under rims, which are slow to look at."""
HOLLOW_DEPTHS = (4, 5)
"""Rows under the surface where a hollow under a rim lies."""
VAULT_SEEDS = (11, 12)
VAULT_CHUNKS = range(64)
CHEST_ROWS = range(1, 6)
"""Chunk columns and rows in which vaults are counted: some two thousand
columns of each world."""
DICE_LIMIT = 300
"""Vault designs made when looking at their shapes."""
VAULT_RATE_DIVISOR = 2
"""Version 6 buries at most this many times fewer vaults than version 4."""


def fingerprint(content: Content, seed: int, version: int) -> str:
    """Boil the land of a world down to a few characters.

    Returns:
        str: Part of a hash of the blocks and walls of some chunks.

    """
    terrain = Terrain(content.blocks, seed, version=version)
    block_codes = np.zeros(len(content.blocks.solid) + 1, dtype=np.uint32)
    for block in content.blocks:
        block_codes[block.id] = zlib.crc32(block.name.encode())
    wall_codes = np.zeros(
        max(wall.id for wall in content.blocks.walls) + 1, np.uint32
    )
    for wall in content.blocks.walls:
        wall_codes[wall.id] = zlib.crc32(wall.name.encode())
    digest = hashlib.sha256()
    for cx in range(FIRST_CHUNK, LAST_CHUNK, CHUNK_STEP):
        for cy in range(MIN_CY, MAX_CY + 1):
            chunk = terrain.chunk(cx, cy)
            if chunk is not None:
                digest.update(block_codes[chunk.blocks].tobytes())
                digest.update(wall_codes[chunk.walls].tobytes())
    return digest.hexdigest()[:16]


@pytest.mark.parametrize("version", sorted(OLD_LAND))
def test_old_terrain_versions_keep_their_land(
    content: Content, version: int
) -> None:
    """Worlds of older terrain versions come out exactly as they always did."""
    found = tuple(fingerprint(content, seed, version) for seed in SEEDS)
    assert found == OLD_LAND[version]


SEALED_WORLD = 103
SEALED_TILE = (-153, 10)
"""A tile of cave air under a roof two rows thick, at the lip of a cave mouth
on a swamp hill, with a wall behind all its neighbours."""


def bare_pockets(
    content: Content, version: int, seed: int
) -> list[tuple[int, int]]:
    """Find tiles of air with no wall whose four neighbours are all shut.

    Returns:
        list[tuple[int, int]]: Their columns and rows, in the chunks near the
        surface of the middle of a world; a tile on a chunk's border is not
        looked at.

    """
    terrain = Terrain(content.blocks, seed, version=version)
    found: list[tuple[int, int]] = []
    for cx in range(-12, 12):
        for cy in range(3):
            chunk = terrain.chunk(cx, cy)
            if chunk is None:
                continue
            bare = (chunk.blocks == AIR) & (chunk.walls == 0)
            shut = ~bare
            lone = (
                bare[1:-1, 1:-1]
                & shut[:-2, 1:-1]
                & shut[2:, 1:-1]
                & shut[1:-1, :-2]
                & shut[1:-1, 2:]
            )
            found.extend(
                (cx * CHUNK_SIZE + int(x) + 1, cy * CHUNK_SIZE + int(y) + 1)
                for y, x in zip(*np.nonzero(lone), strict=True)
            )
    return found


def test_a_cave_under_a_thin_roof_has_its_wall_from_version_28(
    content: Content,
) -> None:
    """The first row of a cave mouth no longer shows the backdrop in a hole.

    Earlier versions keep the hole, so their worlds are unchanged.
    """
    column, row = SEALED_TILE
    spots = {
        version: Terrain(content.blocks, SEALED_WORLD, version=version).chunk(
            column // CHUNK_SIZE, row // CHUNK_SIZE
        )
        for version in (27, 28)
    }
    for version, chunk in spots.items():
        assert chunk is not None
        x, y = column % CHUNK_SIZE, row % CHUNK_SIZE
        assert chunk.blocks[y, x] == AIR
        assert (chunk.walls[y, x] != 0) == (version >= SEALED_VERSION)
    assert SEALED_TILE in bare_pockets(content, 27, SEALED_WORLD)
    assert not bare_pockets(content, SEALED_VERSION, SEALED_WORLD)


def test_terrain_is_the_same_for_a_seed_in_any_order(content: Content) -> None:
    """Chunks depend on the seed and their place alone."""
    forward = Terrain(content.blocks, 4242)
    backward = Terrain(content.blocks, 4242)
    other = Terrain(content.blocks, 4243)
    places = [
        (cx, cy)
        for cx in range(-50, 50, 7)
        for cy in range(MIN_CY, MAX_CY + 1)
    ]
    first = {place: forward.chunk(*place) for place in places}
    differs = False
    for place in reversed(places):
        a, b, c = first[place], backward.chunk(*place), other.chunk(*place)
        assert (a is None) == (b is None)
        if a is not None and b is not None:
            assert np.array_equal(a.blocks, b.blocks)
            assert np.array_equal(a.walls, b.walls)
            if c is not None:
                differs |= not np.array_equal(a.blocks, c.blocks)
    assert differs


def badland_steps(content: Content, version: int) -> list[int]:
    """Measure the height of every step inside the badlands of some worlds.

    Returns:
        list[int]: The drop, in tiles, of each step of two tiles or more.

    """
    steps = []
    columns = np.arange(-TERRACE_SPAN, TERRACE_SPAN)
    for seed in TERRACE_SEEDS:
        terrain = Terrain(content.blocks, seed, version=version)
        inside = np.array(terrain.biome_names(columns)) == "badlands"
        ground = np.array([terrain.surface(int(x)) for x in columns])
        drops = np.abs(np.diff(ground))
        both = inside[1:] & inside[:-1]
        steps += [int(d) for d in drops[both] if d >= MIN_STEP]
    return steps


def test_mesa_steps_differ_in_height(content: Content) -> None:
    """Steps of the badlands are no longer almost all three tiles high."""
    before = Counter(badland_steps(content, FLOOR_VERSION))
    after = Counter(badland_steps(content, POLISH_VERSION))
    assert before[3] > sum(before.values()) * 0.7
    assert len(after) >= KINDS_OF_STEP
    assert max(after.values()) < sum(after.values()) * 0.4
    assert max(after) >= TALL_STEP


def test_borders_have_no_walls(content: Content) -> None:
    """Between biomes the ground never jumps by more than a few tiles."""
    jump = 4
    columns = np.arange(-TERRACE_SPAN, TERRACE_SPAN)
    for seed in (*SEEDS, *TERRACE_SEEDS):
        terrain = Terrain(content.blocks, seed)
        names = terrain.biome_names(columns)
        ground = np.array([terrain.surface(int(x)) for x in columns])
        for i in range(len(columns) - 1):
            if names[i] != names[i + 1]:
                assert abs(ground[i + 1] - ground[i]) <= jump, (seed, i)


def test_borders_mix_the_ground_of_both_biomes(content: Content) -> None:
    """Near a border the biomes alternate for a few columns."""
    columns = np.arange(-TERRACE_SPAN, TERRACE_SPAN)

    def runs(version: int) -> int:
        total = 0
        for seed in TERRACE_SEEDS:
            names = Terrain(content.blocks, seed, version=version).biome_names(
                columns
            )
            total += sum(a != b for a, b in pairwise(names))
        return total

    assert runs(POLISH_VERSION) > runs(FLOOR_VERSION) * 1.3


def hollow_tiles(terrain: Terrain, cx: int) -> int:
    """Count free tiles a few rows under the surface of badland columns.

    Returns:
        int: How many tiles of the chunk column are free there.

    """
    columns = np.arange(cx * CHUNK_SIZE, (cx + 1) * CHUNK_SIZE)
    names = terrain.biome_names(columns)
    heights = terrain.heights(cx)
    found = 0
    made = {}
    for lx, name in enumerate(names):
        if name != "badlands" or terrain.ravine_at(int(columns[lx])):
            continue
        for depth in HOLLOW_DEPTHS:
            row = int(heights[lx]) + depth
            cy = row // CHUNK_SIZE
            if cy not in made:
                made[cy] = terrain.chunk(cx, cy)
            chunk = made[cy]
            if chunk is not None:
                found += int(chunk.blocks[row % CHUNK_SIZE, lx] == AIR)
    return found


def test_cliffs_have_hollows_under_their_rims(content: Content) -> None:
    """Some badland cliffs of version 6 open into a shallow hollow."""

    def hollows(version: int) -> int:
        found = 0
        for seed in HOLLOW_SEEDS:
            terrain = Terrain(content.blocks, seed, version=version)
            span = TERRACE_SPAN // CHUNK_SIZE
            found += sum(
                hollow_tiles(terrain, cx) for cx in range(-span, span)
            )
        return found

    assert hollows(FLOOR_VERSION) == 0
    assert hollows(POLISH_VERSION) > 0


def count_vaults(content: Content, version: int) -> int:
    """Count the vault chests of some worlds: those standing on a wall.

    Returns:
        int: Treasure chests that rest on a vault's wall, not on planks.

    """
    chest = content.blocks.id_of("treasure_chest")
    walls = [
        content.blocks.id_of(name)
        for name in ("stone_bricks", "sandstone", "ice", "terracotta")
    ]
    found = 0
    for seed in VAULT_SEEDS:
        terrain = Terrain(
            content.blocks, seed, decorate=False, version=version
        )
        for cx in VAULT_CHUNKS:
            for cy in CHEST_ROWS:
                chunk = terrain.chunk(cx, cy)
                if chunk is None:
                    continue
                for ly, lx in np.argwhere(chunk.blocks == chest).tolist():
                    if ly + 1 < chunk.blocks.shape[0]:
                        found += int(chunk.blocks[ly + 1, lx] in walls)
    return found


def test_vaults_are_much_rarer(content: Content) -> None:
    """Version 6 buries roughly a third of the vaults version 4 does."""
    before = count_vaults(content, FLOOR_VERSION)
    after = count_vaults(content, POLISH_VERSION)
    assert before > 0
    assert 0 < after <= before / VAULT_RATE_DIVISOR


def dice(seed: int) -> Dice:
    """Make dice that roll the same numbers for a seed.

    Returns:
        Dice: A stream of numbers.

    """
    return Dice(
        lambda draw: (
            (seed * 2654435761 + draw * 40503 + draw * draw * 97) % 2**32
        )
    )


def test_vault_shapes_vary_and_hold_their_chest() -> None:
    """Every design is closed, its chest has room above and a wall below."""
    sizes = set()
    lit = 0
    for seed in range(DICE_LIMIT):
        design = design_vault(dice(seed), lit=seed % 4 == 0)
        walls = walls_around(design)
        x, y = design.chest
        assert design.chest in design.air
        assert (x, y - 1) in design.air
        assert (x, y + 1) in walls
        assert not design.air & walls
        xs = [tile[0] for tile in design.air]
        ys = [tile[1] for tile in design.air]
        sizes.add((max(xs) - min(xs), max(ys) - min(ys), len(design.air)))
        if design.light is not None:
            lit += 1
            assert design.light in design.air
            assert abs(design.light[0] - x) >= LIGHT_GAP
        else:
            assert seed % 4 != 0 or len(design.air) > 0
    assert len(sizes) > KINDS * 3
    assert 0 < lit < DICE_LIMIT // 4 + 1
