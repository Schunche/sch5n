# Copyright (c) 2026 Schunche
"""The raised lid of the chest the player has open."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.client.chest_lid import LIDS, LIFT, STEP_TICKS, ChestLid, lid_table
from sch5n.client.render.connect import ART
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

SIZE = 32
"""Tile size of the tests."""


def test_only_chests_have_a_lid(content: Content) -> None:
    """The table names the chests and nothing else, rows inside the tile."""
    table = lid_table(content)
    named = {content.blocks.id_of(name) for name in LIDS}
    assert set(np.nonzero(table[:, 1])[0]) == named
    for block in named:
        top, seam, margin = table[block]
        assert 0 <= top < seam < ART
        assert 0 <= margin < ART // 2
        assert seam - top >= LIFT


@pytest.mark.parametrize("name", list(LIDS))
def test_the_lid_rises_while_open_and_falls_when_closed(
    content: Content, name: str
) -> None:
    """Over a few ticks, up to a most, and back down to nothing."""
    blocks = content.blocks
    tilemap = TileMap(blocks)
    tilemap.set(2, 3, blocks.id_of(name))
    lid = ChestLid(lid_table(content), SIZE)
    lid.tick(tilemap, None)
    assert lid.lift == 0
    lifts = []
    for _ in range(LIFT * STEP_TICKS + 3):
        lid.tick(tilemap, (2, 3))
        lifts.append(lid.lift)
    assert lifts == sorted(lifts)
    assert lifts[0] == 1
    assert lifts[-1] == LIFT
    uvs = np.tile(
        np.array([0.0, 0.0, 1.0, 1.0], dtype=np.float32), (len(blocks), 1, 1)
    )
    rows = lid.rows_for(tilemap, uvs, (1.0, 1.0, 1.0, 1.0))
    assert len(rows) == 4  # ruff: ignore[magic-value-comparison]
    # The lid is drawn last and higher than the tile's own top.
    assert (
        rows[-1, 1] < 3 * SIZE + lid.lids[blocks.id_of(name), 0] * SIZE / ART
    )
    for _ in range(LIFT * STEP_TICKS):
        lid.tick(tilemap, None)
    assert lid.lift == 0
    assert lid.tile is None
    assert len(lid.rows_for(tilemap, uvs, (1.0, 1.0, 1.0, 1.0))) == 0


def test_a_broken_chest_or_another_block_never_lifts(content: Content) -> None:
    """Opening something that is no chest (any more) shows nothing."""
    blocks = content.blocks
    tilemap = TileMap(blocks)
    tilemap.set(0, 0, blocks.id_of("furnace"))
    lid = ChestLid(lid_table(content), SIZE)
    lid.tick(tilemap, (0, 0))
    assert lid.lift == 0
    rows = np.ones((1, 20), dtype=np.float32)
    assert lid.hide(rows)[0, 11] == 1


def test_a_chest_broken_while_its_lid_falls_draws_nothing(
    content: Content,
) -> None:
    """The tile is air by then: no whole tile of nothing is drawn."""
    blocks = content.blocks
    tilemap = TileMap(blocks)
    tilemap.set(2, 3, blocks.id_of("chest"))
    lid = ChestLid(lid_table(content), SIZE)
    for _ in range(LIFT * STEP_TICKS):
        lid.tick(tilemap, (2, 3))
    tilemap.set(2, 3, 0)
    lid.tick(tilemap, None)
    uvs = np.zeros((len(blocks), 1, 4), dtype=np.float32)
    assert len(lid.rows_for(tilemap, uvs, (1.0, 1.0, 1.0, 1.0))) == 0
    lid.tick(tilemap, None)
    assert lid.tile is None
