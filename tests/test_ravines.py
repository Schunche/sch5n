# Copyright (c) 2026 Schunche
"""Tests for ravines, the cracks that cut down from the surface."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.world.terrain import RAVINE_SPAWN, Terrain
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content


def test_ravines_cut_open_the_ground_but_not_near_spawn(
    content: Content,
) -> None:
    """Some columns are open from the surface down; home stays whole."""
    tiles = TileMap(content.blocks)
    terrain = Terrain(content.blocks, 6)
    tiles.terrain = terrain
    columns = [x for x in range(-3000, 3000) if terrain.ravine_at(x)]
    assert len(columns) > 20  # ruff: ignore[magic-value-comparison]
    assert not any(abs(x) <= RAVINE_SPAWN for x in columns)
    x = columns[min(8, len(columns) - 1)]
    top = terrain.surface(x)
    tiles.ensure_area(x, top - 2, x + 1, top + 12)
    below = tiles.region(x, top, x + 1, top + 10)[:, 0]
    assert (below[:4] == 0).all()
    # The ground beside it, a few columns away, is solid.
    side = next(d for d in range(2, 30) if not terrain.ravine_at(x + d))
    tiles.ensure_area(x + side, top, x + side + 1, top + 3)
    assert tiles.get(x + side, top + 1) != 0
