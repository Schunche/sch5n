# Copyright (c) 2026 Schunche
"""Rabbits get away from a running player."""

from __future__ import annotations

import random
from typing import TYPE_CHECKING

import pytest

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


STEP_X = 6
"""Column of the block in a hopper's way."""
CLIMB_TICKS = 600
WANDER_TICKS = 1200
SEEDS = range(8)


def _hopper_before_a_wall(
    content: Content, name: str, height: int
) -> tuple[TileMap, Mob]:
    """Flat dirt with a wall `height` blocks high, and a hopper facing it.

    Returns:
        tuple[TileMap, Mob]: The world and the creature.

    """
    tilemap = TileMap(content.blocks)
    dirt = content.blocks.id_of("dirt")
    for x in range(-WIDTH, WIDTH):
        tilemap.set(x, SURFACE, dirt)
    for x in range(STEP_X, WIDTH):
        for rise in range(1, height + 1):
            tilemap.set(x, SURFACE - rise, dirt)
    kind = KINDS[name]
    mob = Mob(kind, (2.0 * TILE, SURFACE * TILE - kind.size[1]))
    return tilemap, mob


@pytest.mark.parametrize("name", ["rabbit", "frog"])
@pytest.mark.parametrize("seed", SEEDS)
def test_small_hoppers_hop_up_a_one_block_step(
    content: Content, name: str, seed: int
) -> None:
    """Running from a player, a small hopper gets up a single block."""
    random.seed(seed)
    tilemap, mob = _hopper_before_a_wall(content, name, 1)
    physics = content.game.physics
    behind = (0.0, mob.body.y)
    on_top = (SURFACE - 1) * TILE
    for _ in range(CLIMB_TICKS):
        mob.tick(tilemap, physics, TILE, behind)
        if mob.body.y + mob.body.h <= on_top and mob.body.collisions.down:
            break
    assert mob.body.x + mob.body.w > STEP_X * TILE
    assert mob.body.y + mob.body.h == on_top


@pytest.mark.parametrize("seed", SEEDS)
def test_a_rabbit_cannot_hop_up_two_blocks(
    content: Content, seed: int
) -> None:
    """A wall two blocks high is too much for a rabbit."""
    random.seed(seed)
    tilemap, mob = _hopper_before_a_wall(content, "rabbit", 2)
    physics = content.game.physics
    for _ in range(CLIMB_TICKS):
        mob.tick(tilemap, physics, TILE, (0.0, mob.body.y))
    assert mob.body.x + mob.body.w <= STEP_X * TILE


@pytest.mark.parametrize("seed", SEEDS)
def test_a_wandering_rabbit_rests_between_low_hops(
    content: Content, seed: int
) -> None:
    """On flat ground a rabbit hops now and then, and never hops high."""
    random.seed(seed)
    tilemap = TileMap(content.blocks)
    dirt = content.blocks.id_of("dirt")
    for x in range(-WIDTH, WIDTH):
        tilemap.set(x, SURFACE, dirt)
    kind = KINDS["rabbit"]
    rabbit = Mob(kind, (0.0, SURFACE * TILE - kind.size[1]))
    physics = content.game.physics
    lowest = SURFACE * TILE - kind.size[1]
    grounded = 0
    highest = 0.0
    for _ in range(WANDER_TICKS):
        rabbit.tick(tilemap, physics, TILE, None)
        highest = max(highest, lowest - rabbit.body.y)
        grounded += rabbit.body.y == lowest
    assert grounded > WANDER_TICKS * 3 // 4
    assert 0 < highest < TILE
