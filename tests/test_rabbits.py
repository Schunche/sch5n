# Copyright (c) 2026 Schunche
"""Rabbits get away from a running player."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.mobs import KINDS, Mob
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

TILE = 32
SPRINT = 0.8 * 2 * 1.5
"""Pixels a tick: the player's top speed, sprinting."""
START_GAP = 4 * TILE
TICKS = 240
SURFACE = 10
WIDTH = 200


def test_a_fleeing_rabbit_outpaces_a_sprinting_player(
    content: Content,
) -> None:
    """Chased at full sprint, a rabbit still gets further away."""
    tilemap = TileMap(content.blocks)
    dirt = content.blocks.id_of("dirt")
    for x in range(-WIDTH, WIDTH):
        tilemap.set(x, SURFACE, dirt)
    rabbit = Mob(KINDS["rabbit"], (0.0, SURFACE * TILE - 18.0))
    physics = content.game.physics
    chaser = rabbit.body.center[0] - START_GAP
    for _ in range(TICKS):
        chaser += SPRINT
        rabbit.tick(tilemap, physics, TILE, (chaser, rabbit.body.y))
    assert rabbit.body.center[0] - chaser > START_GAP
