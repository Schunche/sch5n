# Copyright (c) 2026 Schunche
"""Signs of a refused block, a full inventory and a broken tool."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.client.feedback import FULL_TICKS, REFUSED_TICKS, Feedback
from sch5n.client.placement import door_blocked
from sch5n.game.inventory import ItemStack
from sch5n.game.session import GameSetup, TickInput
from sch5n.server.server import Server
from tests.test_server import join, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content
    from sch5n.game.player import Player
    from sch5n.net.client import ClientSession, ClientWorld

SETUP = GameSetup(seed=1, spawn=(0, 0))
SIZE = 32
FLOOR = 10
"""Row of the first block of the flat world."""
WARMUP = 30
HIGH = 4
"""Tiles above the floor, out of the reach of everything but air."""


@pytest.fixture
def server(content: Content) -> Server:
    """Run a server on a flat world.

    Returns:
        Server: The server.

    """
    return Server(content, flat_world(content), SETUP, name="test")


def me(session: ClientSession) -> tuple[ClientWorld, Player]:
    """Get the world a session mirrors and its own player.

    Returns:
        tuple[ClientWorld, Player]: Both.

    """
    world = session.world
    assert world is not None
    player = world.player
    assert player is not None
    return world, player


def hold(
    server: Server, session: ClientSession, content: Content, name: str
) -> None:
    """Put an item in the first hotbar slot of the player and select it."""
    inventory = server.game.players[session.world.local_id].inventory  # type: ignore[union-attr]
    inventory.slots[0] = ItemStack(content.items[name])
    inventory.select(0)
    step(server, [session], 2)


def press(target: tuple[int, int]) -> TickInput:
    """Make the input of a right click on a tile.

    Returns:
        TickInput: The click.

    """
    return TickInput(place=True, target=target)


def test_a_block_with_nothing_to_rest_on_is_refused_and_glows(
    server: Server, content: Content
) -> None:
    """Building in thin air, in reach, is refused; the tile glows, then not."""
    alice = join(server, content)
    step(server, [alice], WARMUP)
    hold(server, alice, content, "dirt_block")
    world, player = me(alice)
    column = int(player.body.center[0] // SIZE)
    air = (column, FLOOR - HIGH + 1)
    assert player.can_reach(air, world.tilemap)
    feedback = Feedback()
    assert feedback.placement(world, player, press(air))
    assert feedback.refused == (air, REFUSED_TICKS)
    assert feedback.glow() == pytest.approx(1.0)
    for _ in range(REFUSED_TICKS):
        feedback.tick()
    assert feedback.refused is None


def test_a_block_next_to_the_ground_is_not_refused(
    server: Server, content: Content
) -> None:
    """The tile above the floor has support, so nothing is said."""
    alice = join(server, content)
    step(server, [alice], WARMUP)
    hold(server, alice, content, "dirt_block")
    world, player = me(alice)
    column = int(player.body.center[0] // SIZE)
    feedback = Feedback()
    assert not feedback.placement(
        world, player, press((column + 1, FLOOR - 1))
    )
    assert feedback.refused is None


def test_holding_the_button_refuses_once_and_a_far_tile_not_at_all(
    server: Server, content: Content
) -> None:
    """Only the press counts; out of reach is not worth a sign."""
    alice = join(server, content)
    step(server, [alice], WARMUP)
    hold(server, alice, content, "dirt_block")
    world, player = me(alice)
    column = int(player.body.center[0] // SIZE)
    air = (column, FLOOR - HIGH + 1)
    feedback = Feedback()
    assert feedback.placement(world, player, press(air))
    assert not feedback.placement(world, player, press(air))
    assert not feedback.placement(world, player, TickInput())
    assert not feedback.placement(
        world, player, press((column + 40, FLOOR - 9))
    )


def test_a_solid_block_is_refused_where_a_creature_stands(
    server: Server, content: Content
) -> None:
    """The server will not wall a creature in, so the client says so."""
    from sch5n.game.mobs import KINDS, Mob  # ruff: ignore[import-outside-top-level]

    alice = join(server, content)
    step(server, [alice], WARMUP)
    hold(server, alice, content, "dirt_block")
    world, player = me(alice)
    column = int(player.body.center[0] // SIZE) + 2
    kind = KINDS["zombie"]
    server.game.mobs[99] = Mob(
        kind, (column * SIZE, FLOOR * SIZE - kind.size[1])
    )
    step(server, [alice], 2)
    feedback = Feedback()
    assert feedback.placement(world, player, press((column, FLOOR - 1)))


def test_items_at_the_feet_of_a_full_inventory_are_told_once(
    server: Server, content: Content
) -> None:
    """After a while a notice is due, once, and again after leaving."""
    alice = join(server, content)
    step(server, [alice], WARMUP)
    world, player = me(alice)
    inventory = server.game.players[world.local_id].inventory
    singles = [i for i in content.items if i.spec.max_stack == 1]
    for index in range(len(inventory.slots)):
        inventory.slots[index] = ItemStack(singles[index])
    server.game.drop(
        ItemStack(content.items["dirt_block"]),
        (int(player.body.center[0] // SIZE), FLOOR - 1),
    )
    feedback = Feedback()
    told = []
    for _ in range(FULL_TICKS * 3):
        step(server, [alice], 1)
        told.append(feedback.full(world, player, SIZE))
    assert told.count(True) == 1
    # With room again nothing is said, and the warning is armed anew.
    inventory.slots[0] = None
    step(server, [alice], 2)
    assert not feedback.full(world, player, SIZE)


def test_a_tool_that_wears_out_is_noticed_but_a_dropped_one_is_not(
    server: Server, content: Content
) -> None:
    """The held tool vanishing at the end of its life counts as broken."""
    alice = join(server, content)
    step(server, [alice], WARMUP)
    hold(server, alice, content, "iron_pickaxe")
    world, _ = me(alice)
    inventory = server.game.players[world.local_id].inventory
    stack = inventory.slots[0]
    assert stack is not None
    assert stack.item.spec.uses is not None
    feedback = Feedback()
    assert not feedback.tool_broke(world, moving=False)
    # Thrown away new: not broken.
    inventory.slots[0] = None
    server.game.drop(stack, (0, FLOOR - 1))
    step(server, [alice], 2)
    assert not feedback.tool_broke(world, moving=False)
    # Worn through: gone with nothing on the ground.
    inventory.slots[0] = ItemStack(
        content.items["iron_pickaxe"], 1, stack.item.spec.uses - 1
    )
    server.game.floating_items.clear()
    step(server, [alice], 2)
    assert not feedback.tool_broke(world, moving=False)
    inventory.slots[0] = None
    step(server, [alice], 2)
    assert feedback.tool_broke(world, moving=False)
    assert not feedback.tool_broke(world, moving=False)


def test_a_tool_down_to_its_last_tenth_warns_once_and_names_what_broke(
    server: Server, content: Content
) -> None:
    """The warning comes as the tool crosses the line, not each time."""
    alice = join(server, content)
    step(server, [alice], WARMUP)
    hold(server, alice, content, "iron_pickaxe")
    world, _ = me(alice)
    inventory = server.game.players[world.local_id].inventory
    uses = content.items["iron_pickaxe"].spec.uses
    assert uses is not None
    feedback = Feedback()
    assert not feedback.tool_broke(world, moving=False)
    assert not feedback.tool_worn
    worn = ItemStack(content.items["iron_pickaxe"], 1, uses - uses // 10 - 1)
    inventory.slots[0] = worn
    step(server, [alice], 2)
    assert not feedback.tool_broke(world, moving=False)
    assert not feedback.tool_worn
    worn.wear += 1
    step(server, [alice], 2)
    assert not feedback.tool_broke(world, moving=False)
    assert feedback.tool_worn
    assert feedback.tool_name == "iron_pickaxe"
    # Next tick it stays quiet, and so does picking the worn tool up anew.
    assert not feedback.tool_broke(world, moving=False)
    assert not feedback.tool_worn
    worn.wear = uses - 1
    step(server, [alice], 2)
    assert not feedback.tool_broke(world, moving=False)
    assert not feedback.tool_worn
    inventory.slots[0] = None
    step(server, [alice], 2)
    assert feedback.tool_broke(world, moving=False)
    assert feedback.tool_name == "iron_pickaxe"


def test_a_refused_block_says_why(server: Server, content: Content) -> None:
    """Thin air is told so, and a taken tile is told it is taken."""
    alice = join(server, content)
    step(server, [alice], WARMUP)
    hold(server, alice, content, "dirt_block")
    world, player = me(alice)
    column = int(player.body.center[0] // SIZE)
    feedback = Feedback()
    air = (column, FLOOR - HIGH + 1)
    assert feedback.placement(world, player, press(air)) == (
        "It needs a block or a wall next to it"
    )
    feedback.placement(world, player, TickInput())
    assert feedback.placement(world, player, press((column, FLOOR))) == (
        "That spot is taken"
    )


def test_a_plant_in_the_way_is_told_to_be_broken(
    server: Server, content: Content
) -> None:
    """A block is not built over a flower; the sign says to break it first."""
    alice = join(server, content)
    step(server, [alice], WARMUP)
    hold(server, alice, content, "dirt_block")
    world, player = me(alice)
    column = int(player.body.center[0] // SIZE)
    tile = (column + 1, FLOOR - 1)
    world.tilemap.set(*tile, content.blocks.id_of("torch"))
    assert Feedback().placement(world, player, press(tile)) == (
        "Break what is there first"
    )


def test_a_bed_without_room_or_ground_says_what_it_needs(
    server: Server, content: Content
) -> None:
    """A bed is two tiles on solid ground, and the sign says so."""
    alice = join(server, content)
    step(server, [alice], WARMUP)
    hold(server, alice, content, "bed")
    world, player = me(alice)
    column = int(player.body.center[0] // SIZE)
    need = "A bed needs two free tiles with solid ground below"
    player.facing_left = False
    assert (
        Feedback().placement(
            world, player, press((column + 1, FLOOR - HIGH + 1))
        )
        == need
    )
    assert not Feedback().placement(
        world, player, press((column + 2, FLOOR - 1))
    )
    world.tilemap.set(column + 3, FLOOR - 1, content.blocks.id_of("torch"))
    assert (
        Feedback().placement(world, player, press((column + 2, FLOOR - 1)))
        == need
    )


def test_using_a_door_or_bed_with_a_block_in_hand_is_not_a_refusal(
    server: Server, content: Content
) -> None:
    """A right click on a door opens it; the held block is not "refused"."""
    alice = join(server, content)
    step(server, [alice], WARMUP)
    hold(server, alice, content, "dirt_block")
    world, player = me(alice)
    column = int(player.body.center[0] // SIZE)
    tile = (column + 1, FLOOR - 1)
    world.tilemap.set(*tile, content.blocks.id_of("wooden_door"))
    assert not Feedback().placement(world, player, press(tile))
    world.tilemap.set(*tile, content.blocks.id_of("torch"))
    assert Feedback().placement(world, player, press(tile))


def test_a_door_cannot_shut_on_someone_standing_in_it(
    server: Server, content: Content
) -> None:
    """The click on an open door is told why nothing happens."""
    alice = join(server, content)
    step(server, [alice], WARMUP)
    world, player = me(alice)
    column = int(player.body.center[0] // SIZE)
    row = int(player.body.center[1] // SIZE)
    open_door = content.blocks.id_of("wooden_door_open")
    world.tilemap.set(column, row, open_door)
    assert door_blocked(world, (column, row))
    world.tilemap.set(column + 3, row, open_door)
    assert not door_blocked(world, (column + 3, row))
    world.tilemap.set(column, row, content.blocks.id_of("wooden_door"))
    assert not door_blocked(world, (column, row))


def test_a_chest_that_closes_because_the_player_left_is_told(
    server: Server, content: Content
) -> None:
    """Walking away shuts the chest; closing it or breaking it says nothing."""
    alice = join(server, content)
    step(server, [alice], WARMUP)
    world, player = me(alice)
    column = int(player.body.center[0] // SIZE)
    chest = (column + 1, FLOOR - 1)
    server.game.tilemap.set(*chest, content.blocks.id_of("chest"))
    feedback = Feedback()
    assert not feedback.chest_left(world, player)
    alice.open_chest(*chest)
    step(server, [alice], 3)
    assert world.chest_tile == chest
    assert not feedback.chest_left(world, player)
    # Closed by the player: nothing to say.
    alice.close_chest()
    step(server, [alice], 3)
    assert feedback.chest_left(world, player) is False
    # Opened again, then left behind.
    alice.open_chest(*chest)
    step(server, [alice], 3)
    assert not feedback.chest_left(world, player)
    body = server.game.players[world.local_id].body  # type: ignore[index]
    body.x += 20 * SIZE
    step(server, [alice], 3)
    assert world.chest_tile is None
    assert feedback.chest_left(world, player)
    assert not feedback.chest_left(world, player)
    # Back at the chest and opened, then lost by dying and respawning
    # elsewhere: no word.
    body.x -= 20 * SIZE
    step(server, [alice], 3)
    alice.open_chest(*chest)
    step(server, [alice], 3)
    assert world.chest_tile == chest
    assert not feedback.chest_left(world, player)
    server.game.players[world.local_id].deaths += 1  # type: ignore[index]
    body.x += 20 * SIZE
    step(server, [alice], 3)
    assert world.chest_tile is None
    assert not feedback.chest_left(world, player)


def test_a_build_that_works_after_a_refusal_ends_its_sign(
    server: Server, content: Content
) -> None:
    """Told "no" once, the next press that may build says so; before not."""
    alice = join(server, content)
    step(server, [alice], WARMUP)
    hold(server, alice, content, "dirt_block")
    world, player = me(alice)
    column = int(player.body.center[0] // SIZE)
    air = (column, FLOOR - HIGH + 1)
    ground = (column + 1, FLOOR - 1)
    feedback = Feedback()
    feedback.placement(world, player, press(ground))
    assert not feedback.accepted
    feedback.placement(world, player, TickInput())
    assert feedback.placement(world, player, press(air))
    assert not feedback.accepted
    feedback.placement(world, player, TickInput())
    assert not feedback.placement(world, player, press(ground))
    assert feedback.accepted
    feedback.placement(world, player, TickInput())
    feedback.placement(world, player, press(ground))
    assert not feedback.accepted


def test_sliding_the_held_button_to_a_good_tile_ends_the_sign(
    server: Server, content: Content
) -> None:
    """The button held from a refused tile onto one that works counts."""
    alice = join(server, content)
    step(server, [alice], WARMUP)
    hold(server, alice, content, "dirt_block")
    world, player = me(alice)
    column = int(player.body.center[0] // SIZE)
    air = (column, FLOOR - HIGH + 1)
    feedback = Feedback()
    assert feedback.placement(world, player, press(air))
    assert not feedback.placement(world, player, press(air))
    assert not feedback.accepted
    far = (column + 40, FLOOR - 9)
    feedback.placement(world, player, press(far))
    assert not feedback.accepted
    feedback.placement(world, player, press((column + 1, FLOOR - 1)))
    assert feedback.accepted
