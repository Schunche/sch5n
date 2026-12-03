# Copyright (c) 2026 Schunche
"""The item magnet: how dropped items fly to a player and are picked up."""

from __future__ import annotations

import math
from itertools import pairwise
from typing import TYPE_CHECKING

import pytest

from sch5n.game.content import AIR
from sch5n.game.floating_item import FloatingItem
from sch5n.game.inventory import ItemStack
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.server.server import Server
from tests.test_server import SETUP, join, own_player, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content
    from sch5n.game.player import Player

TILE = 32
GROUND = 10 * TILE
"""Top of `flat_world`'s ground, in pixels."""
SETTLE = 5
"""Ticks for the player to stand still on the ground."""
PICKUP_TICKS = {0.5: 8, 1: 12, 1.5: 20}
"""Most ticks an item lying so many tiles away takes to be picked up.

The magnet reaches two tiles from the player's middle, a little less
measured along the ground, since the item's middle sits above it.
"""
FAR = 1.5
"""Tiles out where an item is still safely in the magnet's range."""
WAIT = 180
"""Ticks an item that is left alone is watched for."""
SWARM = 40
SWARM_COLUMNS = 5
"""The swarm lies in rows this wide around the player."""
SWARM_GAP = 0.6
"""Tiles between the swarm's items, sideways."""
SWARM_RISE = 0.15
"""Tiles between the swarm's rows."""
SWARM_TICKS = 30
TOSS = (4.0, -5.0)
"""A drop's speed, away from the player and up."""
SLACK = 1e-6
WALL_COLUMN = 1
THROW_WALL = 2
BEHIND_WALL = 2.3
"""Tiles out, just past the wall and still in the magnet's range."""
"""A wall a thrown item bounces off, to land at the thrower's feet."""
ROOM = 3
OFFERED = 10
RUN_TICKS = 60


def new_game(content: Content) -> Game:
    """Start a game on flat ground with the player settled.

    Returns:
        Game: The game.

    """
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    for _ in range(SETTLE):
        game.tick(TickInput())
    return game


def lay(
    game: Game,
    x: float,
    bottom: float = GROUND,
    *,
    item: str = "dirt_block",
    amount: int = 1,
) -> FloatingItem:
    """Put an item, ready to be picked up, with its middle at `x`.

    Returns:
        FloatingItem: The item, its sprite's bottom at `bottom`.

    """
    stack = ItemStack(game.content.items[item], amount)
    size = stack.item.spec.drop_size
    floating = FloatingItem(stack, (x - size / 2, bottom - size * 3 / 4))
    floating.age = game.config.floating_item.pickup_delay
    game.floating_items.append(floating)
    return floating


def ticks_to_pick_up(
    game: Game, floating: FloatingItem, limit: int = WAIT, move_x: int = 0
) -> list[float]:
    """Run until the item is gone, noting its distance to the player.

    Returns:
        list[float]: The distance after each tick it was still there.

    """
    gaps: list[float] = []
    for _ in range(limit):
        game.tick(TickInput(move_x=move_x))
        if floating not in game.floating_items:
            return gaps
        gaps.append(math.dist(floating.body.center, game.player.body.center))
    pytest.fail(f"not picked up within {limit} ticks")


def count(player: Player, name: str) -> int:
    """Count an item in a player's inventory.

    Returns:
        int: The amount.

    """
    return sum(
        slot.amount
        for slot in player.inventory.slots
        if slot is not None and slot.item.name == name
    )


def held(game: Game, name: str) -> int:
    """Count an item in the first player's inventory.

    Returns:
        int: The amount.

    """
    return count(game.player, name)


@pytest.mark.parametrize("side", [-1, 1])
@pytest.mark.parametrize("tiles", sorted(PICKUP_TICKS))
def test_items_in_range_are_picked_up_quickly(
    content: Content, tiles: int, side: int
) -> None:
    """An item lying a few tiles away arrives in a fraction of a second."""
    game = new_game(content)
    floating = lay(game, game.player.body.center[0] + side * tiles * TILE)
    gaps = ticks_to_pick_up(game, floating)
    assert len(gaps) < PICKUP_TICKS[tiles]
    assert held(game, "dirt_block") == 1


def test_items_above_and_below_come_too(content: Content) -> None:
    """Items in the air over the head and down a pit are pulled in."""
    game = new_game(content)
    above = lay(
        game,
        game.player.body.center[0],
        game.player.body.y - TILE,
    )
    ticks_to_pick_up(game, above, PICKUP_TICKS[FAR])
    game.tilemap.set(1, 10, AIR)
    below = lay(game, 1.5 * TILE, 11 * TILE)
    ticks_to_pick_up(game, below, PICKUP_TICKS[FAR])


@pytest.mark.parametrize("angle", [0, 45, 135, 180, 225, 315])
def test_pulled_items_never_orbit(content: Content, angle: int) -> None:
    """Whichever way it was tossed, a pulled item only ever gets closer."""
    game = new_game(content)
    cx, cy = game.player.body.center
    rad = math.radians(angle)
    floating = lay(
        game,
        cx + FAR * TILE * math.cos(rad),
        cy - FAR * TILE * math.sin(rad),
    )
    away = math.copysign(1, math.cos(rad) or 1)
    floating.body.vx, floating.body.vy = away * TOSS[0], TOSS[1]
    gaps = ticks_to_pick_up(game, floating, PICKUP_TICKS[FAR])
    assert all(b < a + SLACK for a, b in pairwise(gaps))


def test_items_slide_past_a_step(content: Content) -> None:
    """A block in the way does not snag an item on its way in."""
    game = new_game(content)
    game.tilemap.set(1, 9, game.content.blocks.id_of("dirt"))
    floating = lay(game, game.player.body.center[0] + FAR * TILE)
    ticks_to_pick_up(game, floating, PICKUP_TICKS[FAR])


def test_a_running_player_catches_items_behind(content: Content) -> None:
    """Items keep up with a player who runs away from them."""
    game = new_game(content)
    floating = lay(game, game.player.body.center[0] - FAR * TILE)
    ticks_to_pick_up(game, floating, RUN_TICKS, move_x=1)


def test_items_are_not_pulled_through_walls(content: Content) -> None:
    """An item on the other side of a wall stays there until it opens."""
    game = new_game(content)
    dirt = game.content.blocks.id_of("dirt")
    for y in range(-5, 10):
        game.tilemap.set(WALL_COLUMN, y, dirt)
    floating = lay(game, BEHIND_WALL * TILE)
    start = floating.body.center
    for _ in range(WAIT):
        game.tick(TickInput())
    assert floating in game.floating_items
    assert floating.body.center == pytest.approx(start)
    game.tilemap.set(WALL_COLUMN, 9, AIR)
    game.tilemap.set(WALL_COLUMN, 8, AIR)
    ticks_to_pick_up(game, floating, PICKUP_TICKS[FAR])


def fill(game: Game, content: Content) -> None:
    """Fill every slot of the first player's pack with full torch stacks."""
    torch = content.items["torch"]
    slots = game.inventory.slots
    for index in range(len(slots)):
        slots[index] = ItemStack(torch, torch.spec.max_stack)


def test_a_full_inventory_leaves_items_be(content: Content) -> None:
    """Items the player has no room for are not pulled or taken."""
    game = new_game(content)
    fill(game, content)
    floating = lay(game, game.player.body.center[0] + 1.5 * TILE)
    start = floating.body.center
    for _ in range(WAIT):
        game.tick(TickInput())
    assert floating in game.floating_items
    assert floating.body.center == pytest.approx(start)
    game.inventory.slots[-1] = None
    ticks_to_pick_up(game, floating, PICKUP_TICKS[FAR])


def test_what_does_not_fit_stays_behind(content: Content) -> None:
    """With room for part of a stack the rest is left lying."""
    game = new_game(content)
    fill(game, content)
    dirt = content.items["dirt_block"]
    game.inventory.slots[-1] = ItemStack(dirt, dirt.spec.max_stack - ROOM)
    floating = lay(
        game, game.player.body.center[0] + FAR * TILE, amount=OFFERED
    )
    for _ in range(WAIT):
        game.tick(TickInput())
    assert held(game, "dirt_block") == dirt.spec.max_stack
    assert floating in game.floating_items
    assert floating.stack.amount == OFFERED - ROOM
    assert not floating.pulled


def test_thrown_items_do_not_snap_straight_back(content: Content) -> None:
    """A thrown item that drops at the feet waits out the thrower's delay."""
    game = new_game(content)
    dirt = game.content.blocks.id_of("dirt")
    for y in range(-5, 10):
        game.tilemap.set(THROW_WALL, y, dirt)
    game.inventory.slots[2] = ItemStack(content.items["torch"], 2)
    game.inventory.select(2)
    game.throw_held(game.player)
    floating = game.floating_items[0]
    delay = content.game.floating_item.owner_delay
    for _ in range(delay - 1):
        game.tick(TickInput())
        assert floating in game.floating_items
        assert not floating.pulled
    assert math.dist(floating.body.center, game.player.body.center) < 2 * TILE
    assert held(game, "torch") == 1
    ticks_to_pick_up(game, floating, PICKUP_TICKS[FAR])
    assert held(game, "torch") == 2  # ruff: ignore[magic-value-comparison]


def test_a_swarm_of_drops_is_gathered_fast(content: Content) -> None:
    """Many items around the player are all taken in half a second."""
    game = new_game(content)
    names = ("dirt_block", "torch", "stick", "leaf")
    cx = game.player.body.center[0]
    for index in range(SWARM):
        column, row = index % SWARM_COLUMNS, index // SWARM_COLUMNS
        lay(
            game,
            cx + (column - SWARM_COLUMNS // 2) * TILE * SWARM_GAP,
            GROUND - row * TILE * SWARM_RISE,
            item=names[index % len(names)],
        )
    for _ in range(SWARM_TICKS):
        game.tick(TickInput())
    assert not game.floating_items
    assert sum(held(game, name) for name in names) == SWARM


def test_the_server_pulls_items_for_the_nearest_player(
    content: Content,
) -> None:
    """In multiplayer the server moves the item and hands it out."""
    server = Server(content, flat_world(content), SETUP, name="test")
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob], SETTLE)
    assert alice.world is not None
    assert bob.world is not None
    game = server.game
    near = game.players[alice.world.local_id]
    game.players[bob.world.local_id].body.x += 20 * TILE
    floating = lay(game, near.body.center[0] + FAR * TILE)
    step(server, [alice, bob])
    seen = alice.world.floating_items
    assert len(seen) == 1
    assert seen[0].body.center[0] < floating.body.center[0] + TILE
    step(server, [alice, bob], PICKUP_TICKS[FAR])
    assert not game.floating_items
    assert not alice.world.floating_items
    assert count(own_player(alice), "dirt_block") == 1
    assert count(game.players[bob.world.local_id], "dirt_block") == 0
