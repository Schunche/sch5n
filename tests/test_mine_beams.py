# Copyright (c) 2026 Schunche
"""Mineshaft beams hang from solid ground, never in the air of a cave."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.world.terrain import MINE_BEAM_EVERY, Terrain
from sch5n.world.tilemap import CHUNK_SIZE

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEEDS = range(1, 7)
"""Worlds searched for mineshafts."""


def test_no_beam_floats_in_a_cave(content: Content) -> None:
    """Under every beam of every mineshaft found there is no air above."""
    planks = content.blocks.id_of("oak_planks")
    found = 0
    for seed in SEEDS:
        terrain = Terrain(content.blocks, seed)
        for cell_x in range(-6, 6):
            for cell_y in range(6):
                spot = terrain._mine_at(cell_x, cell_y)  # ruff: ignore[private-member-access]
                if spot is None:
                    continue
                left, row, length = spot
                found += 1
                for dx in range(0, length, MINE_BEAM_EVERY):
                    x = left + dx
                    here = terrain.chunk(
                        x // CHUNK_SIZE, (row - 2) // CHUNK_SIZE
                    )
                    above = terrain.chunk(
                        x // CHUNK_SIZE, (row - 3) // CHUNK_SIZE
                    )
                    if here is None or above is None:
                        continue
                    beam = here.blocks[(row - 2) % CHUNK_SIZE, x % CHUNK_SIZE]
                    over = above.blocks[(row - 3) % CHUNK_SIZE, x % CHUNK_SIZE]
                    if beam == planks:
                        assert over != 0
    assert found
