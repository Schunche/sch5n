# Copyright (c) 2026 Schunche
"""The drop key over a slot of the open inventory throws from that slot."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.app import App, Options
from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import KeyEvent, MouseButtonEvent, WindowError
from sch5n.game.config import GameMode
from sch5n.game.inventory import HOTBAR_SIZE, ItemStack
from sch5n.game.session import GameSetup
from sch5n.net.protocol import InventoryAction
from sch5n.server.server import Server
from tests.test_server import join, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.window import Window
    from sch5n.game.content import Content
    from sch5n.game.player import Player
    from sch5n.math.rect import Rect

CHEST = (1, 9)
"""Where the chest stands, in reach of the players at the origin."""
FAR = (60, 9)
"""A chest out of reach."""
TICKS = 3
BACKPACK = HOTBAR_SIZE + 2
EMPTY = HOTBAR_SIZE + 5
STACK = 12
CARRIED = 7


def server_for(content: Content) -> Server:
    """Start a server on flat ground with a chest in reach and one far off.

    Returns:
        Server: The server, with nobody on it.

    """
    server = Server(
        content,
        flat_world(content),
        GameSetup(seed=1, spawn=(0, 0), mode=GameMode.SURVIVAL),
        name="test",
    )
    chest = content.blocks.id_of("chest")
    server.game.tilemap.set(*CHEST, chest)
    server.game.tilemap.set(*FAR, chest)
    return server


def logs(content: Content, amount: int = STACK) -> ItemStack:
    """Make a stack of logs.

    Returns:
        ItemStack: The stack.

    """
    return ItemStack(content.items["oak_log"], amount)


def amount(slot: ItemStack | None) -> int:
    """Count the items in a slot.

    Returns:
        int: 0 for an empty slot.

    """
    return 0 if slot is None else slot.amount


def thrown(server: Server) -> int:
    """Count the items thrown into the world.

    Returns:
        int: Items in every floating stack.

    """
    return sum(f.stack.amount for f in server.game.floating_items)


def test_a_hovered_inventory_slot_throws_one_or_all(content: Content) -> None:
    """One item, then the rest; the selected hotbar slot is left alone."""
    server = server_for(content)
    alice = join(server, content)
    player = next(iter(server.game.players.values()))
    player.inventory.slots[BACKPACK] = logs(content)
    held = amount(player.inventory.slots[player.inventory.selected])
    alice.inventory(InventoryAction.DROP_SLOT, BACKPACK)
    step(server, [alice], TICKS)
    assert amount(player.inventory.slots[BACKPACK]) == STACK - 1
    assert thrown(server) == 1
    alice.inventory(InventoryAction.DROP_SLOT_ALL, BACKPACK)
    step(server, [alice], TICKS)
    assert player.inventory.slots[BACKPACK] is None
    assert thrown(server) == STACK
    assert amount(player.inventory.slots[player.inventory.selected]) == held


@pytest.mark.parametrize(("whole", "left"), [(False, STACK - 1), (True, 0)])
def test_the_cursor_stack_can_be_thrown(
    content: Content, *, whole: bool, left: int
) -> None:
    """One item, or the whole stack, flies off the cursor."""
    server = server_for(content)
    alice = join(server, content)
    player = next(iter(server.game.players.values()))
    player.inventory.cursor = logs(content)
    alice.inventory(
        InventoryAction.DROP_CURSOR_ALL
        if whole
        else InventoryAction.DROP_CURSOR
    )
    step(server, [alice], TICKS)
    assert amount(player.inventory.cursor) == left
    assert thrown(server) == STACK - left
    # An empty cursor throws nothing.
    player.inventory.cursor = None
    alice.inventory(InventoryAction.DROP_CURSOR_ALL)
    step(server, [alice], TICKS)
    assert thrown(server) == STACK - left


def test_empty_or_missing_slots_throw_nothing(content: Content) -> None:
    """Nothing flies, and nobody is thrown out for asking."""
    server = server_for(content)
    alice = join(server, content)
    player = next(iter(server.game.players.values()))
    player.inventory.slots[EMPTY] = None
    for index in (EMPTY, len(player.inventory) + 5, -1):
        alice.inventory(InventoryAction.DROP_SLOT_ALL, index)
        alice.inventory(InventoryAction.DROP_CHEST, index)
    step(server, [alice], TICKS)
    assert thrown(server) == 0
    assert alice.world is not None


@pytest.mark.parametrize(("whole", "left"), [(False, STACK - 1), (True, 0)])
def test_a_hovered_chest_slot_throws(
    content: Content, *, whole: bool, left: int
) -> None:
    """The open chest in reach gives up one item, or the whole stack."""
    server = server_for(content)
    alice = join(server, content)
    chest = server.game.chest_at(*CHEST)
    assert chest is not None
    chest.slots[3] = logs(content)
    alice.open_chest(*CHEST)
    step(server, [alice], TICKS)
    alice.inventory(
        InventoryAction.DROP_CHEST_ALL
        if whole
        else InventoryAction.DROP_CHEST,
        3,
    )
    step(server, [alice], TICKS)
    assert amount(chest.slots[3]) == left
    assert thrown(server) == STACK - left
    assert alice.world is not None
    assert alice.world.chest is not None
    assert amount(alice.world.chest[3]) == left


def test_a_chest_out_of_reach_throws_nothing(content: Content) -> None:
    """Only the chest the player has open, while in reach."""
    server = server_for(content)
    alice = join(server, content)
    chest = server.game.chest_at(*FAR)
    assert chest is not None
    chest.slots[0] = logs(content)
    alice.inventory(InventoryAction.DROP_CHEST_ALL, 0)
    alice.open_chest(*FAR)
    step(server, [alice], TICKS)
    alice.inventory(InventoryAction.DROP_CHEST_ALL, 0)
    step(server, [alice], TICKS)
    assert amount(chest.slots[0]) == STACK
    assert thrown(server) == 0


# --- In the game: the key over a slot ---------------------------------------


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window with its own settings file.

    Yields:
        App: The application.

    """
    user = tmp_path_factory.mktemp("user")
    try:
        application = App(
            Options(
                hidden=True,
                seed=0,
                settings_file=user / "settings.json",
                worlds_dir=user / "worlds",
            )
        )
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


def press_drop(
    play: PlayScene,
    monkeypatch: pytest.MonkeyPatch,
    rect: Rect,
    *,
    ctrl: bool = False,
) -> None:
    """Press the drop key with the mouse over a rectangle, and wait."""
    window: type[Window] = type(play.app.window)
    pos = rect.center
    mods = keys.MOD_CONTROL if ctrl else 0
    monkeypatch.setattr(window, "mouse_pos", property(lambda _: pos))
    monkeypatch.setattr(window, "held_mods", lambda _self: mods)
    play.on_event(KeyEvent(keys.KEY_Q, keys.PRESS, mods))
    play.on_event(KeyEvent(keys.KEY_Q, keys.RELEASE, mods))
    for _ in range(TICKS + 1):
        play.tick()


def started(app: App) -> tuple[PlayScene, Player]:
    """Start a game and let the world arrive.

    Returns:
        tuple[PlayScene, Player]: The scene, and its player on the server.

    """
    play = PlayScene.singleplayer(app)
    for _ in range(TICKS):
        play.tick()
    server = play.server
    assert server is not None
    return play, server.game.players[play.world.local_id]


def test_the_drop_key_throws_from_the_hovered_slot(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Q throws one from the slot under the mouse, Ctrl+Q all of it."""
    play, player = started(app)
    inventory = player.inventory
    inventory.slots[BACKPACK] = logs(app.content)
    inventory.slots[EMPTY] = None
    selected = inventory.selected
    held = amount(inventory.slots[selected])
    assert held > 0
    play.inventory_open = True
    play.tick()
    layout = play.inventory_layout
    press_drop(play, monkeypatch, layout.slot_rect(BACKPACK))
    assert amount(inventory.slots[BACKPACK]) == STACK - 1
    press_drop(play, monkeypatch, layout.slot_rect(BACKPACK), ctrl=True)
    assert inventory.slots[BACKPACK] is None
    # Over an empty slot, or away from the slots, nothing is thrown.
    press_drop(play, monkeypatch, layout.slot_rect(EMPTY))
    assert inventory.slots[EMPTY] is None
    assert amount(inventory.slots[selected]) == held
    # Closed, the key throws from the selected slot as before.
    play.inventory_open = False
    press_drop(play, monkeypatch, layout.slot_rect(BACKPACK))
    assert amount(inventory.slots[selected]) == held - 1
    play.leave()


def test_the_drop_key_throws_from_the_hovered_chest_slot(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With a chest open, a slot of the chest under the mouse throws."""
    play, player = started(app)
    server = play.server
    assert server is not None
    size = play.tile_size
    tile = (
        int(player.body.center[0] // size) + 1,
        int((player.body.y + player.body.h) // size) - 1,
    )
    server.game.tilemap.set(*tile, app.content.blocks.id_of("chest"))
    chest = server.game.chest_at(*tile)
    assert chest is not None
    chest.slots[0] = logs(app.content)
    play.inventory_open = True
    play.session.open_chest(*tile)
    for _ in range(TICKS + 1):
        play.tick()
    assert play.world.chest is not None
    press_drop(play, monkeypatch, play.chest_layout.slot_rect(0))
    assert amount(chest.slots[0]) == STACK - 1
    press_drop(play, monkeypatch, play.chest_layout.slot_rect(0), ctrl=True)
    assert chest.slots[0] is None
    play.leave()


def test_the_cursor_stack_is_thrown_by_key_or_click_outside(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Q throws from the cursor first; a click beside the panels throws too."""
    play, player = started(app)
    inventory = player.inventory
    inventory.slots[BACKPACK] = logs(app.content)
    inventory.cursor = logs(app.content, CARRIED)
    play.inventory_open = True
    for _ in range(TICKS):
        play.tick()
    layout = play.inventory_layout
    # The slot under the mouse keeps its stack: the cursor goes first.
    press_drop(play, monkeypatch, layout.slot_rect(BACKPACK))
    assert amount(inventory.cursor) == CARRIED - 1
    assert amount(inventory.slots[BACKPACK]) == STACK
    press_drop(play, monkeypatch, layout.slot_rect(BACKPACK), ctrl=True)
    assert inventory.cursor is None
    # A click on the open world throws as well: all with the left button,
    # one with the right, and its button then does nothing else.
    outside = (2.0, play.app.screen[1] / 2)
    assert not play._over_gui(outside)  # ruff: ignore[private-member-access]
    inventory.cursor = logs(app.content, CARRIED)
    for _ in range(TICKS):
        play.tick()
    window: type[Window] = type(play.app.window)
    monkeypatch.setattr(window, "mouse_pos", property(lambda _: outside))
    monkeypatch.setattr(window, "is_mouse_down", lambda _self, _button: True)
    right = MouseButtonEvent(keys.MOUSE_BUTTON_RIGHT, keys.PRESS, 0, outside)
    play.on_event(right)
    assert play._input().place is False  # ruff: ignore[private-member-access]
    for _ in range(TICKS + 1):
        play.tick()
    assert amount(inventory.cursor) == CARRIED - 1
    left = MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, outside)
    play.on_event(left)
    for _ in range(TICKS + 1):
        play.tick()
    assert inventory.cursor is None
    play.leave()
