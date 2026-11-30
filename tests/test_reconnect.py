# Copyright (c) 2026 Schunche
"""Players who leave, vanish or come straight back."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.game.daylight import DAY_SECONDS, START
from sch5n.game.inventory import ItemStack
from sch5n.game.session import GameSetup, TickInput
from sch5n.net.client import ClientSession, SessionState
from sch5n.net.protocol import InventoryAction
from sch5n.server.server import IDLE_TIMEOUT_TICKS, Server
from sch5n.world.save import load_world
from tests.test_server import join, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content

SETUP = GameSetup(seed=1, spawn=(0, 0))
KEPT_SLOT = 6
KEPT_AMOUNT = 9
SURFACE = 10
NORMAL_TICKS = 10


@pytest.fixture
def server(content: Content) -> Server:
    """Run a server on a flat world.

    Returns:
        Server: The server.

    """
    return Server(content, flat_world(content), SETUP, name="test")


def mark(server: Server, session: ClientSession, content: Content) -> None:
    """Put a recognisable stack into a player's inventory."""
    assert session.world is not None
    player = server.game.players[session.world.local_id]
    player.inventory.slots[KEPT_SLOT] = ItemStack(
        content.items["dirt_block"], KEPT_AMOUNT
    )


def test_coming_straight_back_keeps_name_and_inventory(
    server: Server, content: Content
) -> None:
    """Leaving and joining again within one tick is the same player."""
    first = join(server, content, "alice")
    mark(server, first, content)
    first.close()
    second = ClientSession(server.connect_local(), content, "alice")
    step(server, [second], 2)
    assert second.world is not None
    player = server.game.players[second.world.local_id]
    assert player.name == "alice"
    stack = player.inventory[KEPT_SLOT]
    assert stack is not None
    assert stack.amount == KEPT_AMOUNT
    assert len(server.game.players) == 1
    assert second.state is SessionState.PLAYING
    assert len(server.game.inventories()) == 1


def test_silent_client_is_dropped(server: Server, content: Content) -> None:
    """A client that stops sending, without a goodbye, does not linger."""
    ghost = join(server, content, "ghost")
    mark(server, ghost, content)
    live = join(server, content, "live")
    for _ in range(IDLE_TIMEOUT_TICKS + 2):
        live.send_input(TickInput())
        step(server, [ghost, live])
    assert ghost.state is SessionState.CLOSED
    assert live.state is SessionState.PLAYING
    assert [p.name for p in server.game.players.values()] == ["live"]
    # The name is free again, and its inventory is waiting.
    back = join(server, content, "ghost")
    assert back.world is not None
    player = server.game.players[back.world.local_id]
    assert player.name == "ghost"
    assert player.inventory[KEPT_SLOT] is not None


def test_client_that_keeps_sending_stays(
    server: Server, content: Content
) -> None:
    """Input every tick, even idle, keeps a player in the game."""
    session = join(server, content, "alice")
    for _ in range(IDLE_TIMEOUT_TICKS + 2):
        session.send_input(TickInput())
        step(server, [session])
    assert session.state is SessionState.PLAYING


def count(server: Server, name: str) -> dict[str, int]:
    """Count every item a player has, with the cursor and the crafting grid.

    Returns:
        dict[str, int]: Amount by item name.

    """
    inventory = next(
        p for p in server.game.players.values() if p.name == name
    ).inventory
    totals: dict[str, int] = {}
    for stack in (*inventory.slots, inventory.cursor, *inventory.crafting):
        if stack is not None:
            totals[stack.item.name] = (
                totals.get(stack.item.name, 0) + stack.amount
            )
    return totals


def test_leaving_with_a_full_hand_loses_nothing(
    server: Server, content: Content
) -> None:
    """Items on the cursor and in the grid go back when the player goes."""
    session = join(server, content, "alice")
    mark(server, session, content)
    before = count(server, "alice")
    session.inventory(InventoryAction.LEFT_CLICK, KEPT_SLOT)
    session.inventory(InventoryAction.CRAFTING_LEFT_CLICK, 0)
    session.inventory(InventoryAction.LEFT_CLICK, 0)
    step(server, [session], 2)
    assert session.world is not None
    assert server.game.players[session.world.local_id].inventory.cursor
    session.connection.close("gone")  # no goodbye: the network dropped
    step(server, [], 2)
    back = join(server, content, "alice")
    assert back.world is not None
    assert count(server, "alice") == before
    inventory = server.game.players[back.world.local_id].inventory
    assert inventory.cursor is None


def test_leaving_with_a_chest_open(server: Server, content: Content) -> None:
    """A chest someone had open stays whole and can be opened again."""
    chest_tile = (2, SURFACE - 1)
    server.game.tilemap.set(*chest_tile, content.blocks.id_of("chest"))
    one = join(server, content, "one")
    two = join(server, content, "two")
    for session in (one, two):
        session.open_chest(*chest_tile)
    step(server, [one, two], 3)
    assert one.world is not None
    assert two.world is not None
    assert one.world.chest is not None
    assert two.world.chest is not None
    one.click_chest(0)
    one.close()
    step(server, [two], 3)
    assert two.world.chest is not None
    two.click_chest(0)
    step(server, [two], 3)
    assert len(server.game.players) == 1


def test_a_sleeper_leaving_does_not_stall_the_night(
    server: Server, content: Content
) -> None:
    """When the only sleeper leaves, time carries on at its normal pace."""
    sleeper = join(server, content, "sleeper")
    awake = join(server, content, "awake")
    game = server.game
    assert sleeper.world is not None
    player = game.players[sleeper.world.local_id]
    bed = (int(player.body.center[0] // 32) + 1, SURFACE - 1)
    game.tilemap.set(*bed, content.blocks.id_of("bed"))
    game.ticks = int(((0.0 - START) % 1) * DAY_SECONDS * game.config.tick_rate)
    assert game.sleep_in(player, bed)
    step(server, [sleeper, awake], 2)
    sleeper.close()
    step(server, [awake], 2)
    start = game.clock
    step(server, [awake], NORMAL_TICKS)
    assert game.clock - start == NORMAL_TICKS


def test_the_host_leaving_sends_guests_home_and_saves_everyone(
    server: Server, content: Content, tmp_path: Path
) -> None:
    """Closing a hosted game says why to guests and keeps every inventory."""
    server.host = "host"
    host = join(server, content, "host")
    guest = join(server, content, "guest")
    mark(server, guest, content)
    host.close()
    server.close("The host left the game")
    guest.poll()
    assert guest.state is SessionState.CLOSED
    assert guest.error == "The host left the game"
    path = tmp_path / "world.json"
    server.save(path, owner="host")
    names = set(load_world(path, content).inventories)
    assert names == {"host", "guest"}
