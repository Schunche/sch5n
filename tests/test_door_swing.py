# Copyright (c) 2026 Schunche
"""The short swing drawn when a door changes between closed and open."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import patch

import numpy as np
import pytest

from sch5n.client.door_swing import FRAME_TICKS, FRAMES, DoorSwings, door_pairs
from sch5n.client.render.batch import INSTANCE_FLOATS
from sch5n.net.protocol import decode_chunks, encode_chunks
from sch5n.world.tilemap import CHUNK_SIZE, TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

SIZE = 32
"""Tile size of the tests."""
PAIRS = ("wooden_door", "trapdoor", "fence_gate")
"""One door of each kind."""


@pytest.fixture
def swings(content: Content) -> DoorSwings:
    """Make a watcher for the real doors.

    Returns:
        DoorSwings: Watching tiles `SIZE` pixels across.

    """
    partner, opened = door_pairs(content)
    return DoorSwings(partner, opened, SIZE)


def test_every_door_block_has_its_other_state(content: Content) -> None:
    """Doors, trapdoors and gates pair up, one open and one closed."""
    partner, opened = door_pairs(content)
    ids = np.nonzero(partner)[0]
    assert len(ids) >= len(PAIRS) * 2
    for block in ids:
        assert partner[partner[block]] == block
        assert opened[block] != opened[partner[block]]
    assert not opened[content.blocks.id_of("wooden_door")]
    assert opened[content.blocks.id_of("wooden_door_open")]


@pytest.mark.parametrize("name", PAIRS)
def test_a_door_that_changes_swings_a_few_ticks_and_stops(
    content: Content, swings: DoorSwings, name: str
) -> None:
    """Opening starts wide and narrows; closing starts narrow and widens."""
    blocks = content.blocks
    closed, opened = blocks.id_of(name), blocks.id_of(f"{name}_open")
    tilemap = TileMap(blocks)
    tilemap.set(4, 4, closed)
    swings.tick(tilemap)
    assert not swings.swings
    tilemap.set(4, 4, opened)
    swings.tick(tilemap)
    first = swings.swings[4, 4]
    assert first.opening
    assert first.closed == closed
    widths = [first.shut]
    for _ in range(FRAMES * FRAME_TICKS - 1):
        swings.tick(tilemap)
        widths.append(swings.swings[4, 4].shut)
    assert widths == sorted(widths, reverse=True)
    assert 0 < min(widths) < max(widths) < 1
    swings.tick(tilemap)
    swings.tick(tilemap)
    assert not swings.swings
    tilemap.set(4, 4, closed)
    swings.tick(tilemap)
    assert not swings.swings[4, 4].opening
    assert 0 < swings.swings[4, 4].shut < 1


def test_new_doors_and_other_blocks_do_not_swing(
    content: Content, swings: DoorSwings
) -> None:
    """Placing, breaking or loading a door shows no swing."""
    blocks = content.blocks
    tilemap = TileMap(blocks)
    swings.tick(tilemap)
    tilemap.set(1, 1, blocks.id_of("wooden_door"))
    tilemap.set(2, 2, blocks.id_of("dirt"))
    swings.tick(tilemap)
    tilemap.set(1, 1, 0)
    tilemap.set(2, 2, blocks.id_of("stone"))
    swings.tick(tilemap)
    # A door swapped for a different kind of door is not a swing either.
    tilemap.set(3, 3, blocks.id_of("wooden_door"))
    swings.tick(tilemap)
    tilemap.set(3, 3, blocks.id_of("trapdoor_open"))
    swings.tick(tilemap)
    assert not swings.swings


def test_a_door_replaced_by_the_other_state_within_a_tick_does_not_swing(
    content: Content, swings: DoorSwings
) -> None:
    """Broken and put back as the opposite state: a new door, not a swing."""
    blocks = content.blocks
    tilemap = TileMap(blocks)
    tilemap.set(5, 5, blocks.id_of("wooden_door"))
    swings.tick(tilemap)
    tilemap.set(5, 5, 0)
    tilemap.set(5, 5, blocks.id_of("wooden_door_open"))
    swings.tick(tilemap)
    assert not swings.swings
    # The next change is looked at as usual.
    tilemap.set(5, 5, blocks.id_of("wooden_door"))
    swings.tick(tilemap)
    assert swings.swings[5, 5].opening is False


def test_a_closing_door_hides_its_tile_and_draws_both_pictures(
    content: Content, swings: DoorSwings
) -> None:
    """The closed tile is made see-through; the open picture is drawn too."""
    blocks = content.blocks
    tilemap = TileMap(blocks)
    tilemap.set(0, 0, blocks.id_of("trapdoor_open"))
    swings.tick(tilemap)
    tilemap.set(0, 0, blocks.id_of("trapdoor"))
    swings.tick(tilemap)
    uvs = np.arange(len(blocks) * 4 * 4, dtype=np.float32).reshape(
        len(blocks), 4, 4
    )
    rows = np.zeros((2, INSTANCE_FLOATS), dtype=np.float32)
    rows[:, 11] = 1.0
    rows[1, 0] = SIZE
    swings.hide(rows)
    assert rows[0, 11] == 0
    assert rows[1, 11] == 1
    drawn = swings.rows_for(uvs, (1.0, 1.0, 1.0, 1.0))
    assert len(drawn) == 2  # ruff: ignore[magic-value-comparison]
    assert drawn[0, 2] == SIZE
    assert 0 < drawn[1, 2] < SIZE
    assert (drawn[:, 0] == 0).all()


def test_a_tick_looks_at_what_changed_not_at_every_chunk(
    content: Content, swings: DoorSwings
) -> None:
    """Chunks nobody touched are not read again, however many there are."""
    blocks = content.blocks
    tilemap = TileMap(blocks)
    stone = blocks.id_of("stone")
    for column in range(40):
        tilemap.set(column * CHUNK_SIZE, 0, stone)
    tilemap.set(3, 3, blocks.id_of("wooden_door"))
    swings.tick(tilemap)
    with patch.object(
        DoorSwings,
        "_find",
        autospec=True,
        side_effect=DoorSwings._find,  # ruff: ignore[private-member-access]
    ) as find:
        for _ in range(5):
            swings.tick(tilemap)
        assert not find.call_args_list
        tilemap.set(3, 3, blocks.id_of("wooden_door_open"))
        swings.tick(tilemap)
        assert (3, 3) in swings.swings
        # A chunk that arrives with a door in the other state swings it too.
        other = TileMap(blocks)
        other.set(3, 3, blocks.id_of("wooden_door"))
        decode_chunks(encode_chunks(other), tilemap)
        swings.tick(tilemap)
        assert [call.args[1] for call in find.call_args_list] == [(0, 0)]
    assert not swings.swings[3, 3].opening


def test_a_door_swing_keeps_other_listeners_of_the_map(
    content: Content, swings: DoorSwings
) -> None:
    """The map's own hooks still run once the swings listen too."""
    tilemap = TileMap(content.blocks)
    heard: list[tuple[int, int]] = []
    tilemap.on_change = lambda x, y: heard.append((x, y))
    swings.tick(tilemap)
    tilemap.set(1, 1, content.blocks.id_of("stone"))
    assert heard == [(1, 1)]
