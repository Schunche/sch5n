# Copyright (c) 2026 Schunche
"""Caves grow what suits their biome, on what holds it (terrain version 24)."""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

import numpy as np
import pytest

from sch5n.world.cavelife import ROOM
from sch5n.world.terrain import MAX_CY, MIN_CY, Terrain
from sch5n.world.tilemap import CHUNK_SIZE

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEEDS = (1, 2)
CHUNK_COLUMNS = range(-8, 14)
FIRST_ROW = 1
"""Chunk row from which the strips are stacked (the surface is above it)."""
DRY = ("desert", "badlands")
MINIMUM = 3
"""Fewest of a kind that a strip of caves must hold for the check to count."""


class Strip(NamedTuple):
    """The caves of a strip of chunks, stacked from top to bottom."""

    blocks: np.ndarray
    """Rows from `FIRST_ROW` down, columns from the first chunk column."""
    lands: list[str]
    first_column: int
    top: int


@pytest.fixture(scope="module")
def strips(content: Content) -> list[Strip]:
    """Make the strips of land of a few seeds.

    Returns:
        list[Strip]: One per seed.

    """
    found = []
    for seed in SEEDS:
        land = Terrain(content.blocks, seed)
        parts = []
        lands: list[str] = []
        for cx in CHUNK_COLUMNS:
            tall = []
            for cy in range(FIRST_ROW, MAX_CY + 1):
                chunk = land.chunk(cx, cy)
                tall.append(
                    np.zeros(
                        (CHUNK_SIZE, CHUNK_SIZE), dtype=np.uint16
                    )
                    if chunk is None
                    else chunk.blocks
                )
            parts.append(np.vstack(tall))
            lands += land.biome_names(
                np.arange(cx * CHUNK_SIZE, (cx + 1) * CHUNK_SIZE)
            )
        found.append(
            Strip(
                np.hstack(parts),
                lands,
                CHUNK_COLUMNS[0] * CHUNK_SIZE,
                FIRST_ROW * CHUNK_SIZE,
            )
        )
    return found


def tiles_of(content: Content, strip: Strip, name: str) -> np.ndarray:
    """Find the tiles of a block in a strip.

    Returns:
        np.ndarray: Row and column of each, shape (n, 2).

    """
    return np.argwhere(strip.blocks == content.blocks.id_of(name))


def count(content: Content, strips: list[Strip], name: str) -> int:
    """Count a block over every strip.

    Returns:
        int: How many tiles hold it.

    """
    return sum(len(tiles_of(content, strip, name)) for strip in strips)


def test_every_plant_of_a_cave_stands_on_what_it_grows_on(
    content: Content, strips: list[Strip]
) -> None:
    """A fern, dead bush, cattail or tall grass never floats or sits wrong."""
    blocks = content.blocks
    for name in ("fern", "dead_bush", "cattail", "tall_grass"):
        grows = {blocks.id_of(n) for n in blocks.by_name(name).spec.plant_on}
        for strip in strips:
            for row, column in tiles_of(content, strip, name):
                if row + 1 < len(strip.blocks):
                    assert int(strip.blocks[row + 1, column]) in grows, name


def test_cobwebs_sit_in_a_corner_under_rock(
    content: Content, strips: list[Strip]
) -> None:
    """A cobweb has rock over it and beside it and free air under it."""
    solid = content.blocks.solid
    for strip in strips:
        for row, column in tiles_of(content, strip, "cobweb"):
            if not 0 < row < len(strip.blocks) - 4:
                continue
            if not 0 < column < strip.blocks.shape[1] - 1:
                continue
            assert solid[strip.blocks[row - 1, column]]
            sides = (
                solid[strip.blocks[row, column - 1]],
                solid[strip.blocks[row, column + 1]],
            )
            assert any(sides)
            assert not solid[strip.blocks[row + 1 : row + 4, column]].any()


def test_bones_leave_room_to_pass(
    content: Content, strips: list[Strip]
) -> None:
    """A bone on a floor has free tiles over it, so no passage is shut."""
    solid = content.blocks.solid
    bone = content.blocks.id_of("bone_block")
    for strip in strips:
        for row, column in tiles_of(content, strip, "bone_block"):
            if row < ROOM:
                continue
            assert solid[strip.blocks[row + 1, column]]
            assert not solid[strip.blocks[row - ROOM : row, column]].any()
            assert bone not in strip.blocks[row - ROOM : row, column]


def test_vines_hang_and_pads_float(
    content: Content, strips: list[Strip]
) -> None:
    """Vines hang from rock (or another vine); pads lie on water."""
    solid = content.blocks.solid
    vine = content.blocks.id_of("glow_vine")
    water = content.blocks.id_of("water")
    for strip in strips:
        for row, column in tiles_of(content, strip, "glow_vine"):
            if row:
                above = int(strip.blocks[row - 1, column])
                assert solid[above] or above == vine
        for row, column in tiles_of(content, strip, "lily_pad"):
            if row + 1 < len(strip.blocks):
                assert int(strip.blocks[row + 1, column]) == water


def test_dry_and_frozen_caves_grow_no_vines_or_mushrooms(
    content: Content, strips: list[Strip]
) -> None:
    """Deserts, badlands and the tundra have no glow vines or mushrooms."""
    for name in ("glow_vine", "mushroom"):
        for strip in strips:
            for _, column in tiles_of(content, strip, name):
                assert strip.lands[column] not in {*DRY, "tundra"}


def test_the_undergrowth_was_met(
    content: Content, strips: list[Strip]
) -> None:
    """The strips hold the kinds of undergrowth, or the checks prove little."""
    for name in ("cobweb", "dead_bush", "fern", "glow_vine", "lily_pad"):
        assert count(content, strips, name) >= MINIMUM, name


def test_the_pool_skin_of_the_tundra_is_ice(
    content: Content, strips: list[Strip]
) -> None:
    """Water in a tundra cave has ice over it, never open cave air."""
    water = content.blocks.id_of("water")
    ice = content.blocks.id_of("ice")
    air = 0
    seen = 0
    for strip in strips:
        for row, column in tiles_of(content, strip, "water"):
            if strip.lands[column] != "tundra" or row == 0:
                continue
            seen += 1
            above = int(strip.blocks[row - 1, column])
            if above == air:
                pytest.fail(f"open water at {row}, {column}")
            assert above in {water, ice} or content.blocks.solid[above]
    assert seen


def test_old_versions_grow_none_of_it(content: Content) -> None:
    """Terrain version 23 has no cobwebs or bones underground."""
    land = Terrain(content.blocks, 1, version=23)
    web = content.blocks.id_of("cobweb")
    bone = content.blocks.id_of("bone_block")
    for cx in range(-8, 14, 3):
        for cy in range(3, MIN_CY + MAX_CY):
            chunk = land.chunk(cx, cy)
            if chunk is not None:
                assert not (chunk.blocks == web).any()
                assert not (chunk.blocks == bone).any()
