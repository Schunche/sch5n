# Copyright (c) 2026 Schunche
"""The trash slot and the trash can: what is put in is destroyed for good."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.config import GameMode
from sch5n.game.inventory import HOTBAR_SIZE, ItemStack
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.net.client import SessionState
from sch5n.net.protocol import InventoryAction
from sch5n.server.server import Server
from sch5n.world.save import load_world, save_world, world_path
from tests.test_server import join, step
from tests.test_session import flat_world
from tests.test_stations import Walk

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content

CAN = (1, 9)
"""Where the trash can stands, in reach of the players at the origin."""
TICKS = 3
IRON_INGOTS = 5
FAR = 60
"""Tiles away from the can that are out of reach."""
BACKPACK = HOTBAR_SIZE + 2
STACK = 12
MINE_TICKS = 600


def server_for(content: Content, mode: GameMode = GameMode.SURVIVAL) -> Server:
    """Start a server on flat ground with a trash can in reach.

    Returns:
        Server: The server, with nobody on it.

    """
    server = Server(
        content,
        flat_world(content),
        GameSetup(seed=1, spawn=(0, 0), mode=mode),
        name="test",
    )
    server.game.tilemap.set(*CAN, content.blocks.id_of("trash_can"))
    return server


def stack(
    content: Content, name: str = "stick", amount: int = STACK
) -> ItemStack:
    """Make a stack of an item.

    Returns:
        ItemStack: The stack.

    """
    return ItemStack(content.items[name], amount)


def test_the_trash_can_is_data(content: Content) -> None:
    """A placeable block with one slot that destroys what is put in."""
    spec = content.blocks.by_name("trash_can").spec
    assert spec.container == 1
    assert spec.voids
    assert spec.drop == "trash_can"
    assert content.items["trash_can"].spec.places == "trash_can"
    assert not any(
        block.spec.voids
        for block in content.blocks
        if block.name != "trash_can"
    )


def test_the_trash_can_is_forged_from_iron_at_the_smithy(
    content: Content,
) -> None:
    """Five iron ingots at the smithy make one; no other station does."""
    made = [r for r in content.recipes if r.result.item == "trash_can"]
    assert [r.station for r in made] == ["smithy"]
    walk = Walk(content)
    walk.give("iron_ingot", IRON_INGOTS)
    walk.stand_at(None)
    assert not walk.make("trash_can")
    walk.stand_at("smithy")
    assert walk.make("trash_can")
    assert walk.have("trash_can") == 1
    assert walk.have("iron_ingot") == 0


def test_the_trash_slot_destroys_the_cursor_stack(content: Content) -> None:
    """The server throws the held stack away, and nothing is dropped."""
    server = server_for(content, GameMode.CREATIVE)
    alice = join(server, content)
    player = next(iter(server.game.players.values()))
    player.inventory.cursor = stack(content)
    kept = len(server.game.floating_items)
    alice.inventory(InventoryAction.TRASH)
    step(server, [alice], TICKS)
    assert player.inventory.cursor is None
    assert len(server.game.floating_items) == kept
    assert not any(
        s is not None and s.item.name == "stick" for s in player.inventory
    )
    assert alice.world is not None
    assert alice.world.inventory.cursor is None


def test_survival_has_no_trash_slot(content: Content) -> None:
    """The server keeps the held stack: only the trash can destroys."""
    server = server_for(content)
    alice = join(server, content)
    player = next(iter(server.game.players.values()))
    player.inventory.cursor = stack(content)
    alice.inventory(InventoryAction.TRASH)
    step(server, [alice], TICKS)
    assert alice.state is SessionState.PLAYING
    held = player.inventory.cursor
    assert held is not None
    assert held.item.name == "stick"
    assert held.amount == STACK


def test_trashing_with_an_empty_cursor_does_nothing(content: Content) -> None:
    """Nothing is lost, and nobody is thrown out for asking."""
    server = server_for(content, GameMode.CREATIVE)
    alice = join(server, content)
    player = next(iter(server.game.players.values()))
    before = [s.amount if s else 0 for s in player.inventory]
    alice.inventory(InventoryAction.TRASH)
    step(server, [alice], TICKS)
    assert alice.state is SessionState.PLAYING
    assert before == [s.amount if s else 0 for s in player.inventory]


def test_a_stack_dragged_into_the_trash_slot_goes_alone(
    content: Content,
) -> None:
    """Only the cursor is destroyed; the slots it came from stay."""
    server = server_for(content, GameMode.CREATIVE)
    alice = join(server, content)
    player = next(iter(server.game.players.values()))
    player.inventory.slots[BACKPACK] = stack(content, "dirt_block")
    alice.inventory(InventoryAction.LEFT_CLICK, BACKPACK)
    step(server, [alice], TICKS)
    assert player.inventory.cursor is not None
    alice.inventory(InventoryAction.TRASH)
    step(server, [alice], TICKS)
    assert player.inventory.cursor is None
    assert player.inventory[BACKPACK] is None
    assert player.inventory[0] is not None  # the hotbar is as it was


def test_a_click_puts_the_stack_into_the_can_and_it_is_gone(
    content: Content,
) -> None:
    """The slot of the open can never keeps what was put in."""
    server = server_for(content)
    alice = join(server, content)
    player = next(iter(server.game.players.values()))
    player.inventory.cursor = stack(content)
    alice.open_chest(*CAN)
    step(server, [alice], TICKS)
    assert alice.world is not None
    assert alice.world.chest is not None
    assert len(alice.world.chest) == 1
    alice.click_chest(0)
    step(server, [alice], TICKS)
    can = server.game.chest_at(*CAN)
    assert can is not None
    assert can[0] is None
    assert player.inventory.cursor is None
    assert alice.world.chest[0] is None
    assert not server.game.floating_items


def test_a_right_click_destroys_one_item_at_a_time(content: Content) -> None:
    """Dropping a single item from the cursor works too."""
    server = server_for(content)
    alice = join(server, content)
    player = next(iter(server.game.players.values()))
    player.inventory.cursor = stack(content)
    alice.open_chest(*CAN)
    step(server, [alice], TICKS)
    alice.click_chest(0, right=True)
    step(server, [alice], TICKS)
    can = server.game.chest_at(*CAN)
    assert can is not None
    assert can[0] is None
    assert player.inventory.cursor is not None
    assert player.inventory.cursor.amount == STACK - 1


def test_shift_click_sends_a_stack_into_the_open_can(content: Content) -> None:
    """A quick move into the open can destroys the stack."""
    server = server_for(content)
    alice = join(server, content)
    player = next(iter(server.game.players.values()))
    player.inventory.slots[BACKPACK] = stack(content, "stick", STACK)
    alice.open_chest(*CAN)
    step(server, [alice], TICKS)
    alice.inventory(InventoryAction.QUICK_MOVE, BACKPACK)
    step(server, [alice], TICKS)
    can = server.game.chest_at(*CAN)
    assert can is not None
    assert can[0] is None
    assert player.inventory[BACKPACK] is None


def test_a_can_out_of_reach_takes_nothing(content: Content) -> None:
    """The server only lets a player in reach use a can."""
    server = server_for(content)
    alice = join(server, content)
    player = next(iter(server.game.players.values()))
    player.inventory.cursor = stack(content)
    alice.open_chest(*CAN)
    step(server, [alice], TICKS)
    player.body.x += FAR * 32
    step(server, [alice], TICKS)
    alice.click_chest(0)
    step(server, [alice], TICKS)
    assert player.inventory.cursor is not None
    assert player.inventory.cursor.amount == STACK


def test_two_players_share_one_can(content: Content) -> None:
    """In multiplayer every player's stacks are destroyed."""
    server = server_for(content)
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    one, two = server.game.players.values()
    one.inventory.cursor = stack(content)
    two.inventory.cursor = stack(content, "dirt_block")
    for session in (alice, bob):
        session.open_chest(*CAN)
    step(server, [alice, bob], TICKS)
    alice.click_chest(0)
    bob.click_chest(0)
    step(server, [alice, bob], TICKS)
    can = server.game.chest_at(*CAN)
    assert can is not None
    assert can[0] is None
    assert one.inventory.cursor is None
    assert two.inventory.cursor is None


def test_each_player_has_a_trash_slot_in_creative(content: Content) -> None:
    """In a creative multiplayer game each slot takes its own stack."""
    server = server_for(content, GameMode.CREATIVE)
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    one, two = server.game.players.values()
    one.inventory.cursor = stack(content, "stone_block")
    two.inventory.cursor = stack(content, "dirt_block")
    bob.inventory(InventoryAction.TRASH)
    step(server, [alice, bob], TICKS)
    assert one.inventory.cursor is not None
    assert two.inventory.cursor is None
    alice.inventory(InventoryAction.TRASH)
    step(server, [alice, bob], TICKS)
    assert one.inventory.cursor is None


def test_whatever_gets_into_a_can_is_swept_out(content: Content) -> None:
    """Even items that arrive some other way do not stay in a can."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    game.tilemap.set(*CAN, content.blocks.id_of("trash_can"))
    can = game.chest_at(*CAN)
    assert can is not None
    can.slots[0] = stack(content)
    game.tick(TickInput())
    assert can[0] is None


def test_other_storage_still_keeps_its_items(content: Content) -> None:
    """Only the trash can destroys: chests and furnaces hold on."""
    server = server_for(content)
    server.game.tilemap.set(CAN[0] + 1, CAN[1], content.blocks.id_of("chest"))
    alice = join(server, content)
    player = next(iter(server.game.players.values()))
    player.inventory.cursor = stack(content)
    alice.open_chest(CAN[0] + 1, CAN[1])
    step(server, [alice], TICKS)
    alice.click_chest(0)
    step(server, [alice], TICKS)
    chest = server.game.chest_at(CAN[0] + 1, CAN[1])
    assert chest is not None
    kept = chest[0]
    assert kept is not None
    assert kept.amount == STACK


def test_breaking_a_can_drops_only_the_can(
    content: Content, tmp_path: Path
) -> None:
    """The can comes back as an item, empty, and is empty when saved."""
    server = server_for(content)
    alice = join(server, content)
    player_id, player = next(iter(server.game.players.items()))
    player.inventory.cursor = stack(content)
    alice.open_chest(*CAN)
    step(server, [alice], TICKS)
    alice.click_chest(0)
    step(server, [alice], TICKS)
    contents = server.game.chest_contents()
    assert all(
        all(slot is None for slot in chest) for chest in contents.values()
    )
    file = world_path(tmp_path, "Bin")
    save_world(file, "Bin", server.game.tilemap, server.game.inventories())
    again = load_world(file, content)
    assert again.tilemap.get(*CAN) == content.blocks.id_of("trash_can")
    assert not any(
        slot is not None for chest in again.chests.values() for slot in chest
    )
    pick = next(
        item
        for item in content.items
        if item.is_tool and "pickaxe" in item.spec.tool_power
    )
    inventory = player.inventory
    inventory.slots[inventory.selected] = ItemStack(pick)
    for _ in range(MINE_TICKS):
        server.game.tick({player_id: TickInput(use=True, target=CAN)})
        if server.game.tilemap.get(*CAN) == 0:
            break
    assert server.game.tilemap.get(*CAN) == 0
    dropped = [f.stack.item.name for f in server.game.floating_items]
    assert dropped == ["trash_can"]
