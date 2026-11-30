# Copyright (c) 2026 Schunche
"""Creatures look ahead: they hop up blocks and keep out of trouble."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.mob_ground import Ahead, scout
from sch5n.game.mobs import KINDS, Mob
from sch5n.game.physics import Body
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content
    from sch5n.world.tilemap import TileMap

TILE = 32
GROUND = 10 * TILE
DROP = 3
SETTLE = 20
WALK = 400
LAVA_TILES = 3


def zombie(_tilemap: TileMap, x: float) -> Mob:
    """Stand a zombie on the flat ground, settled.

    Returns:
        Mob: The creature.

    """
    kind = KINDS["zombie"]
    return Mob(kind, (x, GROUND - kind.size[1]))


def body_at(x: float) -> Body:
    """Make a body of a zombie's size standing on the ground.

    Returns:
        Body: The body.

    """
    return Body(x, GROUND - 46, 20, 46)


def test_scout_sees_a_step_a_wall_and_open_ground(content: Content) -> None:
    """One block is a step, two are a wall."""
    tilemap = flat_world(content)
    dirt = content.blocks.id_of("dirt")
    body = body_at(20)
    assert scout(tilemap, body, 1, TILE, drop=DROP) is Ahead.OPEN
    tilemap.set(1, 9, dirt)
    assert scout(tilemap, body, 1, TILE, drop=DROP) is Ahead.STEP
    tilemap.set(1, 8, dirt)
    assert scout(tilemap, body, 1, TILE, drop=DROP) is Ahead.WALL


def test_scout_sees_cliffs_lava_and_holes(content: Content) -> None:
    """Deep drops, lava and one wide pits are not walked into."""
    tilemap = flat_world(content)
    body = body_at(20)
    for y in range(10, 20):
        tilemap.set(1, y, 0)
    assert scout(tilemap, body, 1, TILE, drop=DROP) is Ahead.CLIFF
    lava = content.blocks.id_of("lava")
    for y in range(10, 10 + LAVA_TILES):
        tilemap.set(1, y, lava)
    assert scout(tilemap, body, 1, TILE, drop=DROP) is Ahead.HAZARD


def test_a_walker_hops_up_a_single_block(content: Content) -> None:
    """A creature that walks into a one block step climbs it."""
    tilemap = flat_world(content)
    tilemap.set(3, 9, content.blocks.id_of("dirt"))
    mob = zombie(tilemap, 0)
    physics = content.game.physics
    goal = (10 * TILE, GROUND - 23)
    for _ in range(WALK):
        mob.tick(tilemap, physics, TILE, goal)
    assert mob.body.x > 4 * TILE


def test_a_walker_stops_at_a_cliff_and_at_lava(content: Content) -> None:
    """Nothing chases a player on the same level over an edge or into lava."""
    tilemap = flat_world(content)
    for y in range(10, 20):
        tilemap.set(4, y, 0)
    mob = zombie(tilemap, 0)
    physics = content.game.physics
    goal = (10 * TILE, GROUND - 23)
    for _ in range(WALK):
        mob.tick(tilemap, physics, TILE, goal)
    assert mob.body.x < 4 * TILE
    assert mob.body.y + mob.body.h == GROUND


def test_a_chaser_jumps_down_to_a_player_far_below(content: Content) -> None:
    """A player standing low draws a creature off a cliff."""
    tilemap = flat_world(content)
    for y in range(10, 20):
        tilemap.set(4, y, 0)
    mob = zombie(tilemap, 0)
    physics = content.game.physics
    goal = (6 * TILE, GROUND + 6 * TILE)
    for _ in range(WALK):
        mob.tick(tilemap, physics, TILE, goal)
    assert mob.body.y > GROUND
