# Copyright (c) 2026 Schunche
"""Sorting storage and the backpack with a click, on the server."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.client import keys
from sch5n.client.keybinds import DEFAULTS, Action, Binding, Context
from sch5n.game.inventory import HOTBAR_SIZE, Inventory, ItemStack
from sch5n.net.client import SessionState
from sch5n.net.protocol import InventoryAction
from tests.test_server import SURFACE, join, server, step

if TYPE_CHECKING:
    from sch5n.game.content import Content
    from sch5n.net.client import ClientSession
    from sch5n.server.server import Server

__all__ = ["server"]

FAR = 500
STICKS = 5
LEAVES = 2


def put_chest(
    server: Server, content: Content, name: str = "chest", dx: int = 1
) -> tuple[int, int]:
    """Place a storage block beside the first player.

    Returns:
        tuple[int, int]: Its tile.

    """
    player = next(iter(server.game.players.values()))
    x = int(player.body.center[0] // content.game.tile_size) + dx
    tile = (x, SURFACE - 1)
    server.game.tilemap.set(*tile, content.blocks.id_of(name))
    return tile


def scramble(inventory: Inventory, content: Content, start: int) -> None:
    """Spread sticks and leaves over slots from `start` on."""
    inventory.slots[start + 4] = ItemStack(content.items["stick"], 3)
    inventory.slots[start + 1] = ItemStack(content.items["leaf"], LEAVES)
    inventory.slots[start + 3] = ItemStack(content.items["stick"], 2)


def sorted_names(inventory: Inventory, start: int) -> list[tuple[str, int]]:
    """List what is in the slots from `start` on, in order.

    Returns:
        list[tuple[str, int]]: Item names and amounts.

    """
    return [(s.item.name, s.amount) for s in inventory.slots[start:] if s]


def test_sorting_the_backpack_leaves_the_hotbar(
    server: Server, content: Content
) -> None:
    """The server merges and orders the backpack, never the hotbar."""
    alice = join(server, content)
    player = next(iter(server.game.players.values()))
    hotbar = [
        ItemStack(content.items["stick"], 1),
        None,
        ItemStack(content.items["leaf"], 1),
        ItemStack(content.items["stick"], 4),
    ]
    for index, stack in enumerate(hotbar):
        player.inventory.slots[index] = stack
    scramble(player.inventory, content, HOTBAR_SIZE)
    before = [
        None if s is None else (s.item.name, s.amount)
        for s in player.inventory.slots[:HOTBAR_SIZE]
    ]
    alice.inventory(InventoryAction.SORT)
    step(server, [alice], 2)
    assert sorted_names(player.inventory, HOTBAR_SIZE) == [
        ("leaf", LEAVES),
        ("stick", STICKS),
    ]
    after = [
        None if s is None else (s.item.name, s.amount)
        for s in player.inventory.slots[:HOTBAR_SIZE]
    ]
    assert after == before


def test_sorting_the_open_chest_for_every_viewer(
    server: Server, content: Content
) -> None:
    """A chest is sorted whole, and a second viewer sees the result."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    tile = put_chest(server, content)
    step(server, [alice, bob])
    chest = server.game.chest_at(*tile)
    assert chest is not None
    scramble(chest, content, 0)
    alice.open_chest(*tile)
    bob.open_chest(*tile)
    step(server, [alice, bob], 2)
    alice.sort_chest()
    step(server, [alice, bob], 2)
    assert sorted_names(chest, 0) == [("leaf", LEAVES), ("stick", STICKS)]
    assert bob.world is not None
    assert bob.world.chest is not None
    assert sorted_names(bob.world.chest, 0) == sorted_names(chest, 0)


def test_a_large_chest_sorts_all_its_rows(
    server: Server, content: Content
) -> None:
    """Rows scrolled out of view are sorted too."""
    alice = join(server, content)
    tile = put_chest(server, content, "large_chest")
    step(server, [alice])
    chest = server.game.chest_at(*tile)
    assert chest is not None
    last = len(chest) - 1
    chest.slots[last] = ItemStack(content.items["stick"], 4)
    chest.slots[last - 9] = ItemStack(content.items["stick"], 1)
    alice.open_chest(*tile)
    step(server, [alice], 2)
    alice.sort_chest()
    step(server, [alice], 2)
    assert sorted_names(chest, 0) == [("stick", STICKS)]
    assert chest.slots[0] is not None


def test_sorting_needs_the_chest_to_be_open_and_in_reach(
    server: Server, content: Content
) -> None:
    """Nothing is sorted for a chest that is closed, far off or not theirs."""
    alice = join(server, content)
    bob = join(server, content, "bob")
    tile = put_chest(server, content)
    far = (FAR, SURFACE - 1)
    server.game.tilemap.set(*far, content.blocks.id_of("chest"))
    step(server, [alice, bob])
    near = server.game.chest_at(*tile)
    distant = server.game.chest_at(*far)
    assert near is not None
    assert distant is not None
    for chest in (near, distant):
        scramble(chest, content, 0)
    messy = sorted_names(near, 0)
    messy_far = sorted_names(distant, 0)
    # Not opened: ignored.
    alice.sort_chest()
    step(server, [alice, bob], 2)
    assert sorted_names(near, 0) == messy
    # Bob opened it, not alice: alice still cannot sort it, bob can.
    bob.open_chest(*tile)
    alice.open_chest(*far)
    step(server, [alice, bob], 2)
    alice.sort_chest()
    step(server, [alice, bob], 2)
    assert sorted_names(near, 0) == messy
    assert sorted_names(distant, 0) == messy_far
    # Walking out of reach cancels it, too.
    player = server.game.players[
        next(i for i, p in server.game.players.items() if p.name == "bob")
    ]
    player.body.x += FAR * content.game.tile_size
    bob.sort_chest()
    step(server, [alice, bob], 2)
    assert near.slots[0] is None
    assert alice.state is SessionState.PLAYING
    assert bob.state is SessionState.PLAYING


def test_a_furnace_is_not_sorted(server: Server, content: Content) -> None:
    """Furnace slots have a meaning, so a sort request changes nothing."""
    alice = join(server, content)
    tile = put_chest(server, content, "furnace")
    step(server, [alice])
    furnace = server.game.chest_at(*tile)
    assert furnace is not None
    furnace.slots[2] = ItemStack(content.items["stick"], 1)
    alice.open_chest(*tile)
    step(server, [alice], 2)
    alice.sort_chest()
    step(server, [alice], 2)
    assert furnace.slots[2] is not None
    assert furnace.slots[0] is None


def test_storage_sorts_from_its_first_slot(content: Content) -> None:
    """`tidy` takes the first slot to sort from."""
    inventory = Inventory(6)
    scramble(inventory, content, 0)
    inventory.tidy(0)
    assert sorted_names(inventory, 0) == [("leaf", LEAVES), ("stick", STICKS)]
    assert inventory.slots[0] is not None
    assert inventory.slots[2] is None


def test_middle_click_sorts_by_default() -> None:
    """The action is bound to the middle mouse button and can be rebound."""
    assert DEFAULTS[Context.GAME][Action.SORT] == ("mouse:MIDDLE",)
    binding = Binding.parse("mouse:MIDDLE")
    assert binding.input == Binding.mouse(keys.MOUSE_BUTTON_MIDDLE).input


def test_sort_requests_are_just_inventory_actions(
    server: Server, content: Content
) -> None:
    """Without a session, a stray sort request does no harm."""
    alice: ClientSession = join(server, content)
    alice.inventory(InventoryAction.SORT_CHEST)
    step(server, [alice], 2)
    assert alice.state is SessionState.PLAYING
