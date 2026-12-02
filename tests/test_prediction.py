# Copyright (c) 2026 Schunche
"""A client's guess of where its own player goes must match the server."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.game.inventory import ItemStack
from sch5n.game.session import MIN_SPRINT_HUNGER, GameSetup, TickInput
from sch5n.net.protocol import InventoryAction
from sch5n.server.server import Server
from tests.test_server import LAG_TICKS, lagged, own_player, play, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content

SETUP = GameSetup(seed=1, spawn=(0, 0))
WALK_TICKS = 120
HOOK_TICKS = 40
HOOK_SLOT = 5
SURFACE = 10


@pytest.fixture
def server(content: Content) -> Server:
    """Run a server on a flat world.

    Returns:
        Server: The server.

    """
    return Server(content, flat_world(content), SETUP, name="test")


def test_sprinting_while_hungry_is_not_predicted(
    server: Server, content: Content
) -> None:
    """Too hungry to run, the client walks like the server instead."""
    session = lagged(server, content)
    world = session.world
    assert world is not None
    player = own_player(session)
    on_server = server.game.players[world.local_id]
    on_server.vitals.hunger = MIN_SPRINT_HUNGER
    step(server, [session], 3 * LAG_TICKS)
    assert player.vitals.hunger == MIN_SPRINT_HUNGER
    before = world.corrections
    play(server, session, WALK_TICKS, TickInput(move_x=1, sprint=True))
    step(server, [session], 3 * LAG_TICKS)
    assert world.corrections == before
    assert (player.body.x, player.body.y) == (
        on_server.body.x,
        on_server.body.y,
    )


def test_grappling_hook_is_predicted(server: Server, content: Content) -> None:
    """The hook flies and pulls on the client as it does on the server."""
    server.game.tilemap.set(2, 4, content.blocks.id_of("stone"))
    session = lagged(server, content)
    world = session.world
    assert world is not None
    player = own_player(session)
    on_server = server.game.players[world.local_id]
    on_server.inventory.slots[HOOK_SLOT] = ItemStack(
        content.items["grappling_hook"], 1
    )
    session.inventory(InventoryAction.SELECT, HOOK_SLOT)
    step(server, [session], 3 * LAG_TICKS)
    assert world.inventory.selected == HOOK_SLOT
    play(server, session, HOOK_TICKS, TickInput())  # the hook gets ready
    before = world.corrections
    aim = (2, 4)
    play(server, session, 1, TickInput(use=True, target=aim))
    play(server, session, HOOK_TICKS, TickInput(target=aim))
    assert player.hook is not None  # shown at once, not a round trip later
    play(server, session, 1, TickInput(jump=True, target=aim))
    play(server, session, HOOK_TICKS, TickInput(move_x=-1))
    step(server, [session], 3 * LAG_TICKS)
    assert on_server.body.y < SURFACE * 32  # it pulled the player up
    assert world.corrections == before
    assert (player.body.x, player.body.y) == (
        on_server.body.x,
        on_server.body.y,
    )


def test_hook_flies_with_the_players_inputs(
    server: Server, content: Content
) -> None:
    """A hook moves once per input, not once per server tick.

    The client moves the hook with each input it sends; a server that also
    flew it in ticks without an input (a late or lost packet) would have it
    somewhere else, and the player is corrected over and over.
    """
    server.game.tilemap.set(2, 4, content.blocks.id_of("stone"))
    session = lagged(server, content)
    world = session.world
    assert world is not None
    player = own_player(session)
    on_server = server.game.players[world.local_id]
    on_server.inventory.slots[HOOK_SLOT] = ItemStack(
        content.items["grappling_hook"], 1
    )
    session.inventory(InventoryAction.SELECT, HOOK_SLOT)
    step(server, [session], 3 * LAG_TICKS)
    play(server, session, HOOK_TICKS, TickInput())
    before = world.corrections
    aim = (2, 4)
    play(server, session, 1, TickInput(use=True, target=aim))
    step(server, [session], LAG_TICKS)  # the player's inputs stop
    play(server, session, HOOK_TICKS, TickInput(target=aim))
    step(server, [session], 3 * LAG_TICKS)
    assert player.hook is not None
    assert on_server.hook is not None
    assert (player.hook.x, player.hook.y) == (
        on_server.hook.x,
        on_server.hook.y,
    )
    assert world.corrections == before


def test_a_correction_tells_how_far_the_player_was_moved(
    server: Server, content: Content
) -> None:
    """A wall that went up on the server is walked into on the client.

    The player is put back when the wall arrives, and the world tells how
    far, once, for the screen to slide the player there.
    """
    session = lagged(server, content)
    world = session.world
    assert world is not None
    player = own_player(session)
    assert world.take_correction() == (0.0, 0.0)
    on_server = server.game.players[world.local_id]
    stone = content.blocks.id_of("stone")
    # A wall just ahead of the walker, which the client hears of a round
    # trip late.
    wall = int(on_server.body.x // 32) + 1
    for row in range(SURFACE - 3, SURFACE):
        server.game.tilemap.set(wall, row, stone)
    shown = []
    for _ in range(WALK_TICKS):
        play(server, session, 1, TickInput(move_x=1))
        shown.append(world.take_correction())
    moved = [slip for slip in shown if slip != (0.0, 0.0)]
    assert moved
    assert world.corrections >= 1
    # Walking right into a wall, it was drawn ahead of where it is.
    assert all(dx > 0 for dx, _ in moved)
    assert world.take_correction() == (0.0, 0.0)
    step(server, [session], 3 * LAG_TICKS)
    assert player.body.x == on_server.body.x
