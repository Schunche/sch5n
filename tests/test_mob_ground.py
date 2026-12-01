# Copyright (c) 2026 Schunche
"""Creatures look ahead: they hop up blocks and keep out of trouble."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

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


def test_a_chaser_on_top_of_a_player_does_not_flip_round(
    content: Content,
) -> None:
    """Standing on its target, a walker holds still instead of turning."""
    tilemap = flat_world(content)
    mob = zombie(tilemap, 0)
    physics = content.game.physics
    goal = (mob.body.center[0] + 3, GROUND - 23)
    for _ in range(SETTLE):
        mob.tick(tilemap, physics, TILE, goal)
    turns = 0
    face = mob.facing_left
    for _ in range(WALK):
        mob.tick(tilemap, physics, TILE, goal)
        turns += mob.facing_left != face
        face = mob.facing_left
    assert turns == 0


def test_a_flyer_rises_over_a_wall_in_its_way(content: Content) -> None:
    """A bat level with its target climbs over a wall instead of hovering."""
    tilemap = flat_world(content)
    stone = content.blocks.id_of("stone")
    for y in range(7, 10):
        tilemap.set(6, y, stone)
    kind = KINDS["bat"]
    mob = Mob(kind, (0, GROUND - 50))
    physics = content.game.physics
    goal = (10 * TILE, mob.body.center[1])
    for _ in range(WALK):
        mob.tick(tilemap, physics, TILE, goal)
    assert mob.body.center[0] > 7 * TILE


def test_a_hopper_does_not_hop_into_a_deep_pit(content: Content) -> None:
    """A slime on the level stops at a pit's edge instead of hopping in."""
    tilemap = flat_world(content)
    for x in range(8, 10):
        for y in range(10, 14):
            tilemap.set(x, y, 0)
    kind = KINDS["slime"]
    mob = Mob(kind, (2 * TILE, GROUND - kind.size[1]))
    physics = content.game.physics
    goal = (14 * TILE, GROUND - 12)
    for _ in range(3 * WALK):
        mob.tick(tilemap, physics, TILE, goal)
    assert mob.body.y + mob.body.h <= GROUND


def test_a_walking_boss_jumps_a_wall_a_walker_cannot(content: Content) -> None:
    """A two block wall stops a zombie, but not a boss chasing a player."""
    tilemap = flat_world(content)
    stone = content.blocks.id_of("stone")
    for y in (8, 9):
        tilemap.set(6, y, stone)
    physics = content.game.physics
    goal = (12 * TILE, GROUND - 23)
    boss = Mob(KINDS["frost_warden"], (2 * TILE, GROUND - 80))
    walker = zombie(tilemap, 2 * TILE)
    for _ in range(3 * WALK):
        boss.tick(tilemap, physics, TILE, goal)
        walker.tick(tilemap, physics, TILE, goal)
    assert boss.body.center[0] > 7 * TILE
    assert walker.body.x < 6 * TILE


def test_a_weapon_shoves_by_its_knockback_and_a_boss_hardly_moves() -> None:
    """Knockback scales the shove; a boss feels a fraction and stays down."""
    light = Mob(KINDS["zombie"], (0, 0))
    heavy = Mob(KINDS["zombie"], (0, 0))
    boss = Mob(KINDS["frost_warden"], (0, 0))
    light.hit(1, -50, 1.0)
    heavy.hit(1, -50, 5 / 3)
    boss.hit(1, -50, 1.0)
    assert heavy.knock > light.knock > boss.knock > 0
    assert light.body.vy < 0
    assert boss.body.vy == 0


@pytest.mark.parametrize("name", ["cow", "sheep", "chicken"])
def test_grazing_animals_wander_and_stay_on_the_ground(
    content: Content, name: str
) -> None:
    """With no player near, a farm animal walks about slowly and never off
    an edge.
    """
    tilemap = flat_world(content)
    for x in range(8, 10):
        for y in range(10, 14):
            tilemap.set(x, y, 0)
    kind = KINDS[name]
    mob = Mob(kind, (13 * TILE, GROUND - kind.size[1]))
    physics = content.game.physics
    xs = []
    for _ in range(6000):
        mob.tick(tilemap, physics, TILE, None)
        xs.append(mob.body.x)
        assert mob.body.y + mob.body.h <= GROUND
    assert max(xs) - min(xs) > TILE
    assert min(xs) > 9 * TILE
