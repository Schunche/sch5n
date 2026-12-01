# Copyright (c) 2026 Schunche
"""Lily pads are one way platforms: stood on from above, passed from below."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.physics import Body, move_and_collide
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

SIZE = 32
"""Tile size in pixels."""
PAD_ROW = 10
"""Row of the pad; water fills the rows below it."""
SETTLE_TICKS = 60
"""Enough ticks to fall, land and come to rest."""
RISE_TICKS = 120
"""Enough ticks to swim up from the pond floor."""


def pond(content: Content) -> TileMap:
    """Build a pond with a lily pad floating over the middle.

    Returns:
        TileMap: Water from the pad row down to a sand floor.

    """
    tilemap = TileMap(content.blocks)
    water = content.blocks.id_of("water")
    sand = content.blocks.id_of("sand")
    for x in range(-10, 10):
        tilemap.set(x, PAD_ROW + 6, sand)
        for y in range(PAD_ROW + 1, PAD_ROW + 6):
            tilemap.set(x, y, water)
    tilemap.set(0, PAD_ROW, content.blocks.id_of("lily_pad"))
    return tilemap


def test_a_body_falling_onto_a_pad_stands_on_it(content: Content) -> None:
    """Landing from above stops on the pad's top edge."""
    tilemap = pond(content)
    body = Body(0.0, (PAD_ROW - 3) * SIZE, 20.0, 40.0, vy=4.0)
    for _ in range(SETTLE_TICKS):
        move_and_collide(body, 0.0, 4.0, tilemap, SIZE)
    assert body.y + body.h == PAD_ROW * SIZE
    assert body.collisions.down


def test_a_body_rising_through_a_pad_is_not_stopped(content: Content) -> None:
    """From below the pad lets a body through."""
    tilemap = pond(content)
    body = Body(0.0, (PAD_ROW + 2) * SIZE, 20.0, 40.0)
    for _ in range(40):
        hits = move_and_collide(body, 0.0, -4.0, tilemap, SIZE)
        assert not hits.up
    assert body.y + body.h < PAD_ROW * SIZE


def test_a_pad_does_not_block_from_the_side(content: Content) -> None:
    """Walking into a pad from beside passes through it."""
    tilemap = pond(content)
    body = Body(-60.0, PAD_ROW * SIZE, 20.0, 20.0)
    hits = move_and_collide(body, 80.0, 0.0, tilemap, SIZE)
    assert not hits.horizontal
    assert body.x == 20.0


def test_a_player_swimming_up_ends_standing_on_the_pad(
    content: Content,
) -> None:
    """A swimmer rising through the pad settles on top of it."""
    tilemap = pond(content)
    game = Game(content, tilemap, GameSetup(seed=1, spawn=(0, 0)))
    player = game.player
    body = player.body
    body.x = 6.0
    body.y = (PAD_ROW + 4) * SIZE - body.h
    for _ in range(RISE_TICKS):
        game.tick(TickInput(jump=True, jump_held=True))
    for _ in range(SETTLE_TICKS):
        game.tick(TickInput())
    assert body.y + body.h <= PAD_ROW * SIZE + 1
    assert player.grounded(tilemap)


def test_a_pad_is_removable_and_washes_away(content: Content) -> None:
    """The pad keeps its plant rules; only the platform is new."""
    spec = content.blocks.by_name("lily_pad").spec
    assert spec.one_way
    assert not spec.solid
    assert spec.washes_away
