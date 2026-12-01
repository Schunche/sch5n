# Copyright (c) 2026 Schunche
"""Where the line and bobber of a fisher are drawn."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.client.fishing_view import MAX_SAG, line_points, surface_above
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

SIZE = 32
"""Tile size of the tests."""


def test_the_bobber_floats_on_the_top_of_the_water(content: Content) -> None:
    """Aiming deep in a lake, the bobber still sits at the surface."""
    tilemap = TileMap(content.blocks)
    water = content.blocks.id_of("water")
    for y in range(5, 9):
        tilemap.set(3, y, water)
    assert surface_above(tilemap, (3, 8), water, SIZE) == 5 * SIZE
    assert surface_above(tilemap, (3, 5), water, SIZE) == 5 * SIZE


def test_the_line_runs_from_the_rod_to_the_bobber_and_hangs_between() -> None:
    """Both ends are on it; the middle is lower than the straight way."""
    points = line_points((0.0, 0.0), (100.0, 0.0))
    assert points[0] == (0.0, 0.0)
    assert points[-1] == pytest.approx((100.0, 0.0))
    middle = points[len(points) // 2]
    assert 0 < middle[1] <= MAX_SAG
    short = line_points((0.0, 0.0), (1.0, 0.0))
    assert len(short) == 2  # ruff: ignore[magic-value-comparison]
