# Copyright (c) 2026 Schunche
"""Small inventory conveniences: number keys over a slot, refusal notices."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.app import App, Options
from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import KeyEvent, WindowError
from sch5n.game.inventory import HOTBAR_SIZE, ItemStack

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.window import Window
    from sch5n.game.player import Player
    from sch5n.math.rect import Rect

TICKS = 4
BACKPACK = HOTBAR_SIZE + 2
THIRD = 2
"""Hotbar index of the number key 3."""
LOGS, STONES = 5, 9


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


def wait(play: PlayScene) -> None:
    """Let the server answer."""
    for _ in range(TICKS):
        play.tick()


def press(
    play: PlayScene,
    monkeypatch: pytest.MonkeyPatch,
    key: int,
    rect: Rect | None,
) -> None:
    """Press a key with the mouse over a rectangle, or away, and wait."""
    window: type[Window] = type(play.app.window)
    pos = (1.0, 1.0) if rect is None else rect.center
    monkeypatch.setattr(window, "mouse_pos", property(lambda _: pos))
    monkeypatch.setattr(window, "held_mods", lambda _self: 0)
    play.on_event(KeyEvent(key, keys.PRESS, 0))
    play.on_event(KeyEvent(key, keys.RELEASE, 0))
    wait(play)


def test_a_number_key_over_a_slot_swaps_it_into_the_hotbar(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The slot and the hotbar slot trade places; the selection stays."""
    play, player = started(app)
    inventory = player.inventory
    inventory.slots[BACKPACK] = ItemStack(app.content.items["oak_log"], LOGS)
    inventory.slots[THIRD] = ItemStack(
        app.content.items["cobblestone"], STONES
    )
    selected = inventory.selected
    assert selected != THIRD
    play.inventory_open = True
    wait(play)
    slot = play.inventory_layout.slot_rect(BACKPACK)
    press(play, monkeypatch, keys.KEY_3, slot)
    assert inventory.cursor is None
    log, stone = inventory.slots[THIRD], inventory.slots[BACKPACK]
    assert log is not None
    assert log.item.name == "oak_log"
    assert log.amount == LOGS
    assert stone is not None
    assert stone.item.name == "cobblestone"
    assert inventory.selected == selected
    # Away from the slots the key selects, as before.
    press(play, monkeypatch, keys.KEY_3, None)
    assert inventory.selected == THIRD
    # Two empty slots have nothing to swap: the key selects.
    inventory.slots[BACKPACK] = inventory.slots[THIRD] = None
    inventory.selected = 0
    wait(play)
    press(play, monkeypatch, keys.KEY_3, slot)
    assert inventory.selected == THIRD
    play.leave()
