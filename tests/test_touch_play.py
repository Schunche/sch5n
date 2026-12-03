# Copyright (c) 2026 Schunche
"""Playing with fingers: touches on the screen move, jump, mine and build.

Through a real (hidden) window, skipped without a display.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.app import App, Options
from sch5n.client.keybinds import Action
from sch5n.client.scenes.play import PlayScene
from sch5n.client.scenes.settings import (
    TOUCH_CONTROLS_NOTE,
    Page,
    SettingsScene,
)
from sch5n.client.window import (
    AppPauseEvent,
    AppResumeEvent,
    MouseButtonEvent,
    TouchEvent,
    TouchPhase,
    WindowError,
)
from sch5n.game.chat import ChatKind
from sch5n.game.content import AIR
from sch5n.game.inventory import ItemStack
from sch5n.i18n import tr
from sch5n.net.protocol import ChatMessage

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from sch5n.game.player import Player

WARMUP_TICKS = 30
WALK_TICKS = 30
MINE_TICKS = 600
"""Most ticks the pickaxe may take to dig a block of the surface."""
SETTLE_TICKS = 5
TWO_ROWS = 2
DIRT_SLOT = 4
OTHER_SLOT = 2
EMPTY_SLOT = 25
STACK = 9
HALF = 4


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window with the touch controls on.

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
                touch=True,
            )
        )
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


@pytest.fixture
def play(app: App) -> Iterator[PlayScene]:
    """Start a game and let it settle.

    Yields:
        PlayScene: The game.

    """
    scene = PlayScene.singleplayer(app)
    scene.update_layout()
    for _ in range(WARMUP_TICKS):
        scene.tick()
    yield scene
    scene.leave(save=False)


def touch(
    play: PlayScene, finger: int, phase: TouchPhase, pos: tuple[float, float]
) -> None:
    """Put a finger on the screen, move it or lift it."""
    play.on_event(TouchEvent(finger, phase, pos))


def tap(play: PlayScene, pos: tuple[float, float]) -> None:
    """Tap the screen quickly and let the game act."""
    touch(play, 9, TouchPhase.DOWN, pos)
    touch(play, 9, TouchPhase.UP, pos)
    for _ in range(SETTLE_TICKS):
        play.tick()


def me(play: PlayScene) -> Player:
    """Find the player on the server.

    Returns:
        Player: The host's own player.

    """
    assert play.server is not None
    return play.server.game.players[play.world.local_id]


def screen_of(play: PlayScene, tile: tuple[int, int]) -> tuple[float, float]:
    """Find where the middle of a tile is on the screen.

    Returns:
        tuple[float, float]: Window coordinates.

    """
    size = play.tile_size
    left, top = play.camera.top_left(play.app.screen)
    zoom = play.camera.zoom
    return (
        ((tile[0] + 0.5) * size - left) * zoom,
        ((tile[1] + 0.5) * size - top) * zoom,
    )


def ground_under(play: PlayScene) -> tuple[int, int]:
    """Find the tile the player stands on.

    Returns:
        tuple[int, int]: Its column and row.

    """
    body = me(play).body
    size = play.tile_size
    return (
        math.floor(body.center[0] / size),
        math.floor((body.y + body.h + 1) / size),
    )


def test_the_stick_walks_and_the_button_jumps(play: PlayScene) -> None:
    """Pushing the stick right walks right; the jump button lifts off."""
    stick = play.touch.layout.stick
    x, y = stick.center
    start = me(play).body.x
    touch(play, 1, TouchPhase.DOWN, (x, y))
    touch(play, 1, TouchPhase.MOVE, (x + stick.radius, y))
    for _ in range(WALK_TICKS):
        play.tick()
    assert me(play).body.x > start + play.tile_size
    touch(play, 1, TouchPhase.UP, (x, y))
    for _ in range(WALK_TICKS):
        play.tick()
    stopped = me(play).body.x
    play.tick()
    assert me(play).body.x == pytest.approx(stopped, abs=0.5)

    ground = me(play).body.y
    jump = next(
        b for b in play.touch.layout.buttons if b.action is Action.JUMP
    )
    touch(play, 2, TouchPhase.DOWN, jump.rect.center)
    for _ in range(SETTLE_TICKS * 2):
        play.tick()
    assert me(play).body.y < ground - 1
    touch(play, 2, TouchPhase.UP, jump.rect.center)


def test_holding_a_finger_on_a_block_mines_it(play: PlayScene) -> None:
    """A finger resting on the ground digs it with the held pickaxe."""
    held = play.world.inventory.held
    assert held is not None
    assert held.item.is_tool
    tile = ground_under(play)
    tiles = play.server.game.tilemap if play.server else None
    assert tiles is not None
    assert tiles.get(*tile) != AIR
    pos = screen_of(play, tile)
    touch(play, 1, TouchPhase.DOWN, pos)
    for _ in range(MINE_TICKS):
        play.tick()
        if tiles.get(*tile) == AIR:
            break
    touch(play, 1, TouchPhase.UP, pos)
    assert tiles.get(*tile) == AIR


def test_a_tap_places_the_held_block(play: PlayScene) -> None:
    """Tapping a hotbar slot picks it; tapping the world builds there."""
    me(play).inventory.slots[DIRT_SLOT] = ItemStack(
        play.app.content.items["dirt_block"], 5
    )
    for _ in range(SETTLE_TICKS):
        play.tick()
    tap(play, play.inventory_layout.slot_rect(DIRT_SLOT).center)
    assert play.world.inventory.selected == DIRT_SLOT
    column, row = ground_under(play)
    spot = (column + 2, row - 1)
    tiles = play.server.game.tilemap if play.server else None
    assert tiles is not None
    assert tiles.get(*spot) == AIR
    assert tiles.get(spot[0], spot[1] + 1) != AIR
    tap(play, screen_of(play, spot))
    assert tiles.get(*spot) == tiles.blocks.id_of("dirt")


def test_the_inventory_button_and_made_up_clicks(play: PlayScene) -> None:
    """The button opens the inventory; made up clicks do not count.

    The system's clicks of a touch do not reach the game, as the controls
    make their own.
    """
    items = next(
        b for b in play.touch.layout.buttons if b.action is Action.INVENTORY
    )
    tap(play, items.rect.center)
    assert play.inventory_open
    tap(play, items.rect.center)
    assert not play.inventory_open

    slot = play.inventory_layout.slot_rect(OTHER_SLOT).center
    play.on_event(
        MouseButtonEvent(
            keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, slot, touch=True
        )
    )
    play.tick()
    assert play.world.inventory.selected != OTHER_SLOT


def test_touch_has_the_menu_button_but_not_a_second_settings_one(
    play: PlayScene,
) -> None:
    """The Menu control opens the settings, so the mouse button is gone."""
    assert any(b.action is Action.SETTINGS for b in play.touch.layout.buttons)
    play.layout()
    assert play.buttons == []


def test_the_controls_are_drawn_and_kept_clear_of(play: PlayScene) -> None:
    """The HUD keeps clear of the controls, which are drawn on top."""
    plan = play.hud_plan()
    for rect in plan.rects().values():
        assert not any(rect.collides(c) for c in play.touch.shown_rects())
    app = play.app
    app.batch.draw_calls = 0
    play.render()
    app.batch.flush()
    assert app.batch.draw_calls > 0


def test_the_background_lets_go_of_the_fingers_and_saves(
    play: PlayScene, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A finger left on the stick does not walk on after coming back."""
    server = play.server
    assert server is not None
    saved: list[Path] = []
    monkeypatch.setattr(
        server,
        "save",
        lambda path, owner=None: saved.append(path),  # ruff: ignore[unused-lambda-argument]
    )
    monkeypatch.setattr(play, "save_path", tmp_path / "world.json")
    stick = play.touch.layout.stick
    x, y = stick.center
    touch(play, 1, TouchPhase.DOWN, (x, y))
    touch(play, 1, TouchPhase.MOVE, (x + stick.radius, y))
    play.tick()
    assert play.touch.fingers == 1

    app = play.app
    app._on_app_event(AppPauseEvent())  # ruff: ignore[private-member-access]
    assert saved == [tmp_path / "world.json"]
    assert play.touch.fingers == 0
    assert app.paused
    assert app.audio.paused
    app._on_app_event(AppResumeEvent())  # ruff: ignore[private-member-access]
    assert not app.paused
    assert not app.audio.paused
    for _ in range(WALK_TICKS):
        play.tick()
    stopped = me(play).body.x
    play.tick()
    assert me(play).body.x == pytest.approx(stopped, abs=0.5)


def test_the_controls_give_way_to_the_keyboard(play: PlayScene) -> None:
    """While a box is typed in, fingers act as the mouse, not the controls."""
    play.chat.start()
    play.tick()
    app = play.app
    play.render()
    app.batch.flush()
    assert play.text_field is not None
    assert play.touch.shown_rects() == []
    play.chat.close()
    play.tick()
    assert play.text_field is None
    assert play.touch.shown_rects()


def test_the_chat_hangs_under_the_hotbar(play: PlayScene) -> None:
    """The chat lines up under the hotbar, the field under its lines.

    The suggestions go under the field, and the on-screen keyboard is
    told where the field is.
    """
    for number in range(4):
        play.chat.add(
            ChatMessage(kind=ChatKind.CHAT, sender="Ann", text=f"hi {number}"),
            play.ticks,
        )
    play.tick()
    hotbar = play.inventory_layout.bounds(hotbar_only=True)
    shut = play.hud_plan().chat
    assert shut is not None
    assert shut.x == hotbar.x
    assert hotbar.bottom < shut.y < play.app.screen[1] / 2
    play.chat.start("/")
    play.tick()
    app = play.app
    play.render()
    app.batch.flush()
    typing = play.hud_plan().chat
    field = play.text_field
    assert typing is not None
    assert field is not None
    assert field == play.chat.field_rect
    assert typing.y == shut.y
    assert typing.x <= field.x
    assert field.right <= typing.right
    assert typing.y < field.y
    # The list of commands takes the room under the field.
    assert typing.bottom - field.bottom > field.h
    play.chat.close()


def test_dragging_a_finger_scrolls_the_item_list(
    play: PlayScene, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A finger does the wheel's job on a list, without taking an item."""
    monkeypatch.setattr(PlayScene, "_palette_shown", property(lambda _: True))
    play._toggle_inventory()  # ruff: ignore[private-member-access]
    play.tick()
    play.render()
    play.app.batch.flush()
    palette = play.palette
    assert palette.grid is not None
    assert palette.grid.max_scroll > 0
    middle = palette.frame.center
    assert play._scrolls_at(middle)  # ruff: ignore[private-member-access]
    row = play.app.ui.config.touch.scroll_drag
    start = middle
    touch(play, 1, TouchPhase.DOWN, start)
    assert palette.scroll == 0
    # The content follows the finger: up shows what is further down.
    up = (start[0], start[1] - 2 * row)
    touch(play, 1, TouchPhase.MOVE, up)
    assert palette.scroll == TWO_ROWS
    touch(play, 1, TouchPhase.MOVE, start)
    assert palette.scroll == 0
    touch(play, 1, TouchPhase.UP, start)
    assert play.world.inventory.cursor is None
    # Not on the list: no scroll.
    assert not play._scrolls_at((5.0, 700.0))  # ruff: ignore[private-member-access]


def test_a_tooltip_is_drawn_above_the_buttons(
    play: PlayScene, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What a finger last touched stays described, not covered by a button."""
    me(play).inventory.slots[DIRT_SLOT] = ItemStack(
        play.app.content.items["dirt_block"], 5
    )
    for _ in range(SETTLE_TICKS):
        play.tick()
    drawn: list[str] = []
    monkeypatch.setattr(
        play.touch, "draw", lambda *_args: drawn.append("buttons")
    )
    monkeypatch.setattr(
        play.hud, "draw_tooltip", lambda *_args: drawn.append("tooltip")
    )
    play._toggle_inventory()  # ruff: ignore[private-member-access]
    play.touch.pointer = play.inventory_layout.slot_rect(DIRT_SLOT).center
    play.render()
    assert drawn == ["buttons", "tooltip"]


def hold_finger(play: PlayScene, pos: tuple[float, float]) -> None:
    """Rest a finger on the screen for a while, then lift it."""
    touch(play, 1, TouchPhase.DOWN, pos)
    for _ in range(play.touch.long_ticks + SETTLE_TICKS):
        play.tick()
    touch(play, 1, TouchPhase.UP, pos)
    for _ in range(SETTLE_TICKS):
        play.tick()


def test_holding_a_finger_on_a_stack_lifts_half(play: PlayScene) -> None:
    """The long press is the right click: half the stack comes to the hand.

    A tap still lifts all of it.
    """
    log = play.app.content.items["dirt_block"]
    me(play).inventory.slots[DIRT_SLOT] = ItemStack(log, STACK)
    play._toggle_inventory()  # ruff: ignore[private-member-access]
    for _ in range(SETTLE_TICKS):
        play.tick()
    spot = play.inventory_layout.slot_rect(DIRT_SLOT).center
    tap(play, spot)
    cursor = play.world.inventory.cursor
    assert cursor is not None
    assert cursor.amount == STACK
    tap(play, spot)
    assert play.world.inventory.cursor is None
    hold_finger(play, spot)
    inventory = play.world.inventory
    assert inventory.cursor is not None
    assert inventory.cursor.amount == HALF
    stack = inventory[DIRT_SLOT]
    assert stack is not None
    assert stack.amount == STACK - HALF


def test_holding_a_finger_with_a_stack_in_hand_puts_one_down(
    play: PlayScene,
) -> None:
    """With a stack on the cursor, the long press drops a single item."""
    dirt = play.app.content.items["dirt_block"]
    me(play).inventory.slots[DIRT_SLOT] = ItemStack(dirt, STACK)
    play._toggle_inventory()  # ruff: ignore[private-member-access]
    for _ in range(SETTLE_TICKS):
        play.tick()
    spot = play.inventory_layout.slot_rect(DIRT_SLOT).center
    other = play.inventory_layout.slot_rect(EMPTY_SLOT).center
    tap(play, spot)
    hold_finger(play, other)
    inventory = play.world.inventory
    assert inventory.cursor is not None
    assert inventory.cursor.amount == STACK - 1
    stack = inventory[EMPTY_SLOT]
    assert stack is not None
    assert stack.amount == 1


def test_the_menu_button_opens_the_pause_menu(play: PlayScene) -> None:
    """Touch screens have no Escape key: a button opens the menu."""
    rect = next(
        b.rect
        for b in play.touch.layout.buttons
        if b.action is Action.SETTINGS
    )
    tap(play, rect.center)
    assert isinstance(play.app.pending_scene, SettingsScene)


def test_dragging_a_finger_along_the_chat_scrolls_it(play: PlayScene) -> None:
    """A finger pulled down the open chat log looks further back.

    One on the typing field does not scroll anything.
    """
    for number in range(40):
        play.chat.add(
            ChatMessage(
                kind=ChatKind.CHAT, sender="Ann", text=f"line {number}"
            ),
            play.ticks,
        )
    play.chat.start()
    play.tick()
    play.render()
    play.app.batch.flush()
    log = play.chat.log_rect
    field = play.chat.field_rect
    assert log is not None
    assert field is not None
    assert not play.chat.scroll
    start = (log.x + log.w / 2, log.y + 4.0)
    assert play._scrolls_at(start)  # ruff: ignore[private-member-access]
    assert not play._scrolls_at(field.center)  # ruff: ignore[private-member-access]
    row = play.app.ui.config.touch.scroll_drag
    touch(play, 1, TouchPhase.DOWN, start)
    touch(play, 1, TouchPhase.MOVE, (start[0], start[1] + 3 * row))
    touch(play, 1, TouchPhase.UP, (start[0], start[1] + 3 * row))
    assert play.chat.scroll > 0
    back = play.chat.scroll
    touch(play, 1, TouchPhase.DOWN, start)
    touch(play, 1, TouchPhase.MOVE, (start[0], start[1] - 2 * row))
    touch(play, 1, TouchPhase.UP, (start[0], start[1] - 2 * row))
    assert 0 <= play.chat.scroll < back
    play.chat.close()


def test_the_sign_box_has_buttons_for_enter_and_escape(
    play: PlayScene, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without those keys a touch screen saves or cancels with a button."""
    tile = (0, 0)
    written: list[tuple[int, int, str]] = []
    monkeypatch.setattr(
        play.session, "write_sign", lambda *args: written.append(args)
    )
    play.sign_box.start(tile, "hi")
    play.render()
    play.app.batch.flush()
    names = {label: rect for rect, label, _key in play.sign_box.buttons}
    assert set(names) == {tr("Cancel"), tr("Save")}
    tap(play, names[tr("Cancel")].center)
    assert not play.sign_box.open
    play.sign_box.start(tile, "hi")
    play.render()
    play.app.batch.flush()
    names = {label: rect for rect, label, _key in play.sign_box.buttons}
    tap(play, names[tr("Save")].center)
    assert not play.sign_box.open
    assert written == [(0, 0, "hi")]


def test_the_chat_has_a_button_that_sends_or_closes(play: PlayScene) -> None:
    """It closes an empty box, as Enter does, and sends what is typed."""
    play.chat.start()
    play.render()
    play.app.batch.flush()
    rect = play.chat.button_rect
    assert rect is not None
    field = play.chat.field_rect
    assert field is not None
    assert field.right <= rect.x
    tap(play, rect.center)
    assert not play.chat.open
    play.chat.start()
    play.chat.type("hello there")
    play.render()
    play.app.batch.flush()
    rect = play.chat.button_rect
    assert rect is not None
    tap(play, rect.center)
    assert not play.chat.open
    assert play.chat.sent[-1] == "hello there"


def test_the_controls_page_says_keys_are_not_set_on_a_touch_screen(
    play: PlayScene,
) -> None:
    """With no key to press there is a note, and nothing to reset."""
    scene = SettingsScene(
        play.app, back=play, in_game=True, page=Page.CONTROLS
    )
    assert not scene.rows
    assert scene.message == tr(TOUCH_CONTROLS_NOTE)
    ids = [button.id for button in scene.buttons]
    assert "reset" not in ids
    assert "back" in ids


def test_going_to_bed_does_not_bring_up_the_keyboard(play: PlayScene) -> None:
    """The chat that opens in bed on a desktop stays shut on a touch screen."""
    play.world.players[play.world.local_id].sleeping = True
    play._watch_sleep()  # ruff: ignore[private-member-access]
    assert play.sleeping
    assert not play.chat.open
