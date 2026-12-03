# Copyright (c) 2026 Schunche
"""Shift and drag: a shift click on every slot the mouse passes."""

from __future__ import annotations

from itertools import pairwise
from typing import TYPE_CHECKING
from unittest.mock import patch

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.app import App, Options
from sch5n.client.inventory_mouse import QuickSweep, Spot, SpotKind
from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import MouseButtonEvent, MouseMoveEvent, WindowError
from sch5n.game.config import GameMode
from sch5n.game.inventory import ARMOR_PARTS, HOTBAR_SIZE, ItemStack
from sch5n.game.session import GameSetup
from sch5n.net.client import SessionState
from sch5n.net.protocol import InventoryAction
from sch5n.server.server import Server
from tests.test_server import join, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.game.content import Content
    from sch5n.game.inventory import Inventory

WARMUP = 4
"""Ticks that let the server answer."""
FIRST = HOTBAR_SIZE
"""The first backpack slot."""
HEAD = 0
SWEPT = 3
"""Stacks swept in the chest test."""
MAX_GAP = 10.0
"""Largest step, in pixels, between two points of a mouse trail."""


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


def stack(content: Content, name: str, amount: int = 1) -> ItemStack:
    """Make a stack of an item.

    Returns:
        ItemStack: The stack.

    """
    return ItemStack(content.items[name], amount)


def press(
    pos: tuple[float, float], mods: int = keys.MOD_SHIFT
) -> MouseButtonEvent:
    """Make a left button press.

    Returns:
        MouseButtonEvent: The event.

    """
    return MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, mods, pos)


def release(pos: tuple[float, float]) -> MouseButtonEvent:
    """Make a left button release.

    Returns:
        MouseButtonEvent: The event.

    """
    return MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.RELEASE, 0, pos)


def settle(play: PlayScene) -> None:
    """Let the server answer what the scene asked."""
    for _ in range(WARMUP):
        play.tick()


def open_play(app: App) -> tuple[PlayScene, Inventory]:
    """Start a game with the inventory open and an empty backpack and hotbar.

    Returns:
        tuple[PlayScene, Inventory]: The scene and the server's inventory.

    """
    play = PlayScene.singleplayer(app)
    settle(play)
    assert play.server is not None
    inventory = play.server.game.players[play.world.local_id].inventory
    for index in range(len(inventory)):
        inventory.slots[index] = None
    play.inventory_open = True
    play.update_layout()
    return play, inventory


def sweep(
    play: PlayScene, spots: list[tuple[float, float]], *, shift: bool = True
) -> None:
    """Press on the first position, drag over the others and let go."""
    mods = keys.MOD_SHIFT if shift else 0
    held = keys.MOD_SHIFT if shift else 0
    with patch.object(play.app.window, "held_mods", return_value=held):
        play.on_event(press(spots[0], mods))
        for spot in spots[1:]:
            play.on_event(MouseMoveEvent(spot))
        play.on_event(release(spots[-1]))
    settle(play)


def test_a_sweep_acts_once_per_slot() -> None:
    """Crossing a slot again does nothing more."""
    done: list[Spot] = []
    sweeping = QuickSweep(done.append)
    a, b = Spot(SpotKind.BAG, 1), Spot(SpotKind.BAG, 2)
    assert not sweeping.active
    sweeping.start(a, (0.0, 0.0))
    for spot in (a, b, None, b, a):
        sweeping.visit(spot)
    assert done == [a, b]
    sweeping.stop()
    sweeping.visit(Spot(SpotKind.BAG, 3))
    assert done == [a, b]
    assert not sweeping.active


def test_a_fast_move_skips_no_slot() -> None:
    """The line between two mouse events is sampled."""
    sweeping = QuickSweep(lambda _spot: None)
    sweeping.start(Spot(SpotKind.BAG, 0), (0.0, 0.0))
    points = sweeping.trail((100.0, 0.0))
    assert points[-1] == (100.0, 0.0)
    gaps = [b[0] - a[0] for a, b in pairwise(points)]
    assert max(gaps) <= MAX_GAP
    assert sweeping.trail((100.0, 0.0)) == [(100.0, 0.0)]


def test_shift_drag_moves_every_backpack_slot_passed(app: App) -> None:
    """Sweeping the backpack sends each stack to the hotbar, once."""
    play, inventory = open_play(app)
    content = app.content
    for offset, name in enumerate(("stick", "dirt_block", "oak_log")):
        inventory.slots[FIRST + offset] = stack(content, name, 3)
    play.tick()
    layout = play.inventory_layout
    path = [layout.slot_rect(FIRST + i).center for i in range(3)]
    sent: list[int] = []
    original = play.session.inventory

    def record(
        action: InventoryAction,
        index: int = 0,
        slots: tuple[int, ...] = (),
        item: str = "",
    ) -> None:
        if action is InventoryAction.QUICK_MOVE:
            sent.append(index)
        original(action, index, slots, item)

    with patch.object(play.session, "inventory", side_effect=record):
        sweep(play, [*path, *reversed(path)])
    assert sent == [FIRST, FIRST + 1, FIRST + 2]
    assert not any(inventory.slots[FIRST : FIRST + 3])
    names = {s.item.name for s in inventory.slots[:HOTBAR_SIZE] if s}
    assert names == {"stick", "dirt_block", "oak_log"}
    play.leave()


def test_without_shift_the_drag_moves_nothing(app: App) -> None:
    """Letting go of Shift in the middle ends the sweep."""
    play, inventory = open_play(app)
    inventory.slots[FIRST] = stack(app.content, "stick", 2)
    inventory.slots[FIRST + 1] = stack(app.content, "dirt_block", 2)
    play.tick()
    layout = play.inventory_layout
    path = [layout.slot_rect(FIRST + i).center for i in range(2)]
    with patch.object(play.app.window, "held_mods", return_value=0):
        play.on_event(press(path[0]))
        play.on_event(MouseMoveEvent(path[1]))
        play.on_event(release(path[1]))
    settle(play)
    assert inventory.slots[FIRST] is None
    assert inventory.slots[FIRST + 1] is not None
    play.leave()


def test_shift_drag_goes_both_ways_through_a_chest(app: App) -> None:
    """With a chest open the sweep fills it, and sweeping it empties it."""
    play, inventory = open_play(app)
    server = play.server
    player = play.player
    assert server is not None
    assert player is not None
    size = play.tile_size
    tile = (
        int(player.body.center[0] // size) + 1,
        int((player.body.y + player.body.h) // size) - 1,
    )
    server.game.tilemap.set(*tile, app.content.blocks.id_of("chest"))
    play.session.open_chest(*tile)
    settle(play)
    assert play.world.chest is not None
    play.update_layout()
    for offset, name in enumerate(("stick", "dirt_block", "oak_log")):
        inventory.slots[FIRST + offset] = stack(app.content, name, 3)
    play.tick()
    layout = play.inventory_layout
    sweep(play, [layout.slot_rect(FIRST + i).center for i in range(3)])
    chest = server.game.chest_at(*tile)
    assert chest is not None
    assert [s and s.item.name for s in chest.slots[:3]] == [
        "stick",
        "dirt_block",
        "oak_log",
    ]
    assert not any(inventory.slots[FIRST : FIRST + 3])
    play.update_layout()
    chest_layout = play.chest_layout
    sweep(play, [chest_layout.slot_rect(i).center for i in range(3)])
    assert not any(chest.slots[:3])
    assert sum(1 for s in inventory.slots if s) == SWEPT
    play.leave()


def test_shift_drag_takes_armor_off(app: App) -> None:
    """Sweeping the armor slots puts the pieces into the backpack."""
    play, inventory = open_play(app)
    content = app.content
    inventory.armor[0] = stack(content, "iron_helmet")
    inventory.armor[1] = stack(content, "iron_chestplate")
    play.tick()
    layout = play.armor_layout
    sweep(play, [layout.slot_rect(i).center for i in range(len(ARMOR_PARTS))])
    assert not any(inventory.armor)
    held = {s.item.name for s in inventory.slots if s}
    assert held == {"iron_helmet", "iron_chestplate"}
    play.leave()


def test_the_palette_is_swept_with_a_quick_take(app: App) -> None:
    """Shift over palette items asks to take each into the inventory."""
    play, _ = open_play(app)
    asked: list[tuple[InventoryAction, str]] = []

    def record(
        action: InventoryAction,
        _index: int = 0,
        _slots: tuple[int, ...] = (),
        item: str = "",
    ) -> None:
        asked.append((action, item))

    with patch.object(play.session, "inventory", side_effect=record):
        play.mouse.begin_sweep(Spot(SpotKind.PALETTE, "stick"), (0.0, 0.0))
        play.mouse.sweep.visit(Spot(SpotKind.PALETTE, "dirt_block"))
    assert asked == [
        (InventoryAction.TAKE_ITEM_QUICK, "stick"),
        (InventoryAction.TAKE_ITEM_QUICK, "dirt_block"),
    ]
    play.leave()


def test_a_sweep_does_not_hit_the_world(app: App) -> None:
    """While sweeping, the held button is no use of the held item."""
    play, _ = open_play(app)
    assert not play.mouse.dragging
    play.mouse.begin_sweep(Spot(SpotKind.BAG, 0), (0.0, 0.0))
    assert play.mouse.dragging
    play.mouse.cancel()
    assert not play.mouse.dragging
    play.leave()


def creative_server(content: Content) -> Server:
    """Start a server for a creative world.

    Returns:
        Server: The server, with nobody on it.

    """
    return Server(
        content,
        flat_world(content),
        GameSetup(seed=1, spawn=(0, 0), mode=GameMode.CREATIVE),
        name="test",
    )


def test_a_quick_take_fills_the_inventory_in_creative(
    content: Content,
) -> None:
    """The stack goes straight into the inventory, not onto the cursor."""
    server = creative_server(content)
    session = join(server, content)
    session.inventory(InventoryAction.TAKE_ITEM_QUICK, item="dirt_block")
    step(server, [session], 2)
    assert session.world is not None
    inventory = session.world.inventory
    assert inventory.cursor is None
    total = sum(
        s.amount for s in inventory if s and s.item.name == "dirt_block"
    )
    assert total == content.items["dirt_block"].spec.max_stack


def test_a_quick_take_is_refused_in_survival(content: Content) -> None:
    """Outside creative the server ignores it, and keeps the client."""
    server = Server(content, flat_world(content), GameSetup(seed=1), name="t")
    session = join(server, content)
    session.inventory(InventoryAction.TAKE_ITEM_QUICK, item="dirt_block")
    step(server, [session], 2)
    assert session.world is not None
    assert not any(
        s and s.item.name == "dirt_block" for s in session.world.inventory
    )
    assert session.state is SessionState.PLAYING


def test_an_unknown_quick_take_sends_the_client_away(content: Content) -> None:
    """Only real items may be asked for."""
    server = creative_server(content)
    session = join(server, content)
    session.inventory(InventoryAction.TAKE_ITEM_QUICK, item="laser")
    step(server, [session], 2)
    assert session.state is SessionState.CLOSED


def test_a_full_inventory_keeps_what_does_not_fit(content: Content) -> None:
    """A quick take into a full inventory loses the rest and breaks nothing."""
    server = creative_server(content)
    session = join(server, content)
    player = next(iter(server.game.players.values()))
    for index in range(len(player.inventory)):
        player.inventory.slots[index] = stack(content, "stick", 64)
    session.inventory(InventoryAction.TAKE_ITEM_QUICK, item="dirt_block")
    step(server, [session], 2)
    assert not any(
        s and s.item.name == "dirt_block" for s in player.inventory.slots
    )
    assert session.state is SessionState.PLAYING


def test_armor_quick_takes_a_piece_off_through_the_server(
    content: Content,
) -> None:
    """The piece goes to the inventory; with no room it stays on."""
    server = Server(content, flat_world(content), GameSetup(seed=1), name="t")
    session = join(server, content)
    player = next(iter(server.game.players.values()))
    inventory = player.inventory
    inventory.armor[HEAD] = stack(content, "copper_helmet")
    session.inventory(InventoryAction.ARMOR_QUICK, HEAD)
    step(server, [session], 2)
    assert inventory.armor[HEAD] is None
    assert any(s and s.item.name == "copper_helmet" for s in inventory.slots)
    inventory.armor[HEAD] = stack(content, "copper_helmet")
    for index in range(len(inventory)):
        inventory.slots[index] = stack(content, "stick", 64)
    session.inventory(InventoryAction.ARMOR_QUICK, HEAD)
    session.inventory(InventoryAction.ARMOR_QUICK, 99)
    step(server, [session], 2)
    assert inventory.armor[HEAD] is not None
    assert session.state is SessionState.PLAYING


def fill_with_stone(app: App, inventory: Inventory, start: int) -> None:
    """Fill the slots from `start` on with full stacks of cobblestone."""
    stone = app.content.items["cobblestone"]
    for index in range(start, len(inventory)):
        inventory.slots[index] = ItemStack(stone, stone.spec.max_stack)


def test_a_sweep_over_refused_slots_says_so_once(app: App) -> None:
    """Three stacks that cannot move give one notice and one deny sound."""
    play, inventory = open_play(app)
    fill_with_stone(app, inventory, FIRST)
    for index, name in enumerate(("stick", "dirt_block", "oak_log")):
        inventory.slots[index] = stack(app.content, name, 3)
    play.tick()
    layout = play.inventory_layout
    notices: list[str] = []
    sounds: list[str] = []
    with (
        patch.object(
            play,
            "show_notice",
            side_effect=lambda text, _t=0: notices.append(text),
        ),
        patch.object(
            play.app.audio,
            "play",
            side_effect=lambda name, _s=None: sounds.append(name),
        ),
    ):
        sweep(play, [layout.slot_rect(i).center for i in range(3)])
    assert notices == ["The backpack is full"]
    assert sounds.count("deny") == 1
    play.leave()


def test_a_sweep_does_not_refuse_what_an_earlier_move_made_room_for(
    app: App,
) -> None:
    """The client has not heard of the first move yet; it says nothing then."""
    play, inventory = open_play(app)
    fill_with_stone(app, inventory, 0)
    inventory.slots[FIRST] = None
    inventory.slots[0] = stack(app.content, "oak_log", 3)
    inventory.slots[FIRST + 1] = stack(app.content, "stick", 3)
    play.tick()
    notices: list[str] = []
    with patch.object(
        play,
        "show_notice",
        side_effect=lambda text, _t=0: notices.append(text),
    ):
        play.mouse.begin_sweep(Spot(SpotKind.BAG, 0), (0.0, 0.0))
        play.mouse.sweep.visit(Spot(SpotKind.BAG, FIRST + 1))
        play.mouse.sweep.stop()
    settle(play)
    assert notices == []
    log, sticks = inventory.slots[FIRST], inventory.slots[0]
    assert log is not None
    assert log.item.name == "oak_log"
    assert sticks is not None
    assert sticks.item.name == "stick"
    assert inventory.slots[FIRST + 1] is None
    play.leave()
