# Copyright (c) 2026 Schunche
"""Mouse and keyboard gestures on the real play scene, through a hidden window.

Found by fuzzing the client with `tests/ui_rig.py`; skipped without a
display.
"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.keybinds import Action
from sch5n.client.scenes.play import CHEST_COLUMNS, PlayScene
from sch5n.client.scenes.settings import BindRow, Page, SettingsScene
from sch5n.client.window import TouchEvent, TouchPhase, WindowError
from sch5n.game.config import GameMode
from sch5n.game.inventory import ItemStack
from tests.ui_rig import Rig, open_app, snap_inventory, snap_stack

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.app import App
    from sch5n.game.player import Player

WARMUP = 20
SETTLE = 4
BAG = 12
BENCH_SIDE = 3
LEFT, RIGHT = keys.MOUSE_BUTTON_LEFT, keys.MOUSE_BUTTON_RIGHT


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window.

    Yields:
        App: The application.

    """
    try:
        application = open_app(tmp_path_factory.mktemp("user"))
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


@pytest.fixture
def rig(app: App) -> Iterator[Rig]:
    """Start a game and let it settle.

    Yields:
        Rig: The rig driving the game scene.

    """
    play = PlayScene.singleplayer(app)
    app.scene = play
    play.on_enter()
    rigging = Rig(app)
    play.mouse.clock = lambda: rigging.now
    rigging.frames(WARMUP)
    yield rigging
    rigging.hold_modifiers(0)
    app.scene = play
    play.leave(save=False)


def play_of(rig: Rig) -> PlayScene:
    """Find the game scene, whatever is in front of it.

    Returns:
        PlayScene: The scene.

    """
    scene = rig.scene
    if isinstance(scene, SettingsScene):
        back = scene.back
        assert isinstance(back, PlayScene)
        return back
    assert isinstance(scene, PlayScene)
    return scene


def me(play: PlayScene) -> Player:
    """Find the player on the server.

    Returns:
        Player: The host's own player.

    """
    assert play.server is not None
    return play.server.game.players[play.world.local_id]


def open_inventory(rig: Rig) -> PlayScene:
    """Open the inventory with the key and let the game settle.

    Returns:
        PlayScene: The game.

    """
    rig.tap_key(keys.KEY_TAB)
    rig.frames(SETTLE)
    play = play_of(rig)
    assert play.inventory_open
    return play


def test_a_drag_cut_short_by_the_menu_is_not_finished_by_a_later_click(
    app: App, rig: Rig
) -> None:
    """Letting go while the pause menu is open must not leave the drag on."""
    play = play_of(rig)
    player = me(play)
    items = app.content.items
    player.inventory.slots[BAG : BAG + 3] = [
        ItemStack(items["dirt_block"], 30),
        None,
        None,
    ]
    play = open_inventory(rig)
    layout = play.inventory_layout
    spot = [layout.slot_rect(BAG + i).center for i in range(4)]
    rig.click(spot[0])
    rig.frames(SETTLE)
    assert snap_stack(player.inventory.cursor) == ("dirt_block", 30, 0)
    # Spread over two slots, and the focus goes before the button is let go.
    rig.move(spot[1])
    rig.button(LEFT, down=True, pos=spot[1])
    rig.move(spot[2])
    rig.frames(2)
    assert play.mouse.dragging
    rig.focus(focused=False)
    rig.frames(2)
    assert isinstance(rig.scene, SettingsScene)
    assert not play.mouse.dragging
    rig.focus(focused=True)
    rig.down_buttons.clear()
    rig.tap_key(keys.KEY_ESCAPE)
    rig.frames(SETTLE)
    assert rig.scene is play
    # A plain click on another slot only puts the stack down there.
    rig.click(spot[3])
    rig.frames(SETTLE)
    held = [snap_stack(s) for s in player.inventory.slots[BAG : BAG + 4]]
    assert held == [None, None, None, ("dirt_block", 30, 0)]
    assert player.inventory.cursor is None


def test_a_door_used_with_the_inventory_open_leaves_nothing_stuck(
    app: App, rig: Rig
) -> None:
    """Using a door must not drop the panel while the cursor holds a stack."""
    play = play_of(rig)
    player = me(play)
    size = play.tile_size
    column = math.floor(player.body.center[0] / size)
    row = math.floor((player.body.y + player.body.h + 1) / size) - 1
    blocks = app.content.blocks
    tiles = play.server.game.tilemap if play.server else None
    assert tiles is not None
    tiles.set(column + 2, row, blocks.id_of("wooden_door"))
    tiles.set(column + 2, row - 1, blocks.id_of("wooden_door"))
    player.inventory.slots[BAG] = ItemStack(app.content.items["oak_log"], 5)
    play = open_inventory(rig)
    rig.click(play.inventory_layout.slot_rect(BAG).center)
    rig.frames(SETTLE)
    assert player.inventory.cursor is not None
    left, top = play.camera.top_left(app.screen)
    zoom = play.camera.zoom
    door = (
        ((column + 2.5) * size - left) * zoom,
        ((row + 0.5) * size - top) * zoom,
    )
    assert not play._over_gui(door)  # ruff: ignore[private-member-access]
    rig.click(door, RIGHT)
    rig.frames(SETTLE)
    inv = play.world.inventory
    # Either the panel is still open with its stack, or it closed properly.
    if play.inventory_open:
        assert inv.cursor is not None
    else:
        assert inv.cursor is None
        assert play.world.chest is None
    assert snap_inventory(inv) == snap_inventory(player.inventory)


@pytest.mark.parametrize(
    ("size", "scale"), [((1024, 768), 1.5), ((1024, 768), 3.0)]
)
def test_a_big_chest_keeps_clear_of_the_settings_button(
    app: App, rig: Rig, size: tuple[int, int], scale: float
) -> None:
    """The rows that do not fit scroll instead of running under the button."""
    play = play_of(rig)
    player = me(play)
    tile_size = play.tile_size
    column = math.floor(player.body.center[0] / tile_size)
    row = math.floor((player.body.y + player.body.h + 1) / tile_size) - 1
    assert play.server is not None
    play.server.game.tilemap.set(
        column + 2, row, app.content.blocks.id_of("large_chest")
    )
    before = (app.window.size, app.settings.gui_scale)
    try:
        rig.resize(size)
        app.update_settings(gui_scale=scale)
        rig.frames(SETTLE)
        play = open_inventory(rig)
        rig.queue.clear()
        play._use_block((column + 2, row), smart=False)  # ruff: ignore[private-member-access]
        rig.frames(SETTLE)
        assert play.world.chest is not None
        button = play.buttons[0].rect
        assert not play._chest_area().collides(button)  # ruff: ignore[private-member-access]
    finally:
        rig.resize(before[0])
        app.update_settings(gui_scale=before[1])
        rig.frames(2)


def test_a_chest_beside_a_bench_on_a_phone_keeps_clear_of_the_settings_button(
    app: App, rig: Rig
) -> None:
    """With no room for a row beside the corner button, the chest narrows."""
    play = play_of(rig)
    player = me(play)
    tile_size = play.tile_size
    column = math.floor(player.body.center[0] / tile_size)
    row = math.floor((player.body.y + player.body.h + 1) / tile_size) - 1
    assert play.server is not None
    tiles = play.server.game.tilemap
    tiles.set(column + 2, row, app.content.blocks.id_of("chest"))
    tiles.set(column + 4, row, app.content.blocks.id_of("crafting_bench"))
    before = (app.window.size, app.settings.gui_scale)
    try:
        rig.resize((640, 360))
        app.update_settings(gui_scale=1.0)
        rig.frames(SETTLE)
        play = open_inventory(rig)
        rig.queue.clear()
        play._use_block((column + 2, row), smart=False)  # ruff: ignore[private-member-access]
        rig.frames(SETTLE)
        assert play.world.chest is not None
        assert play.world.inventory.crafting_side == BENCH_SIDE
        area = play._chest_area()  # ruff: ignore[private-member-access]
        assert not area.collides(play.buttons[0].rect)
        # The slots are still all there to reach, by scrolling.
        layout = play.chest_layout
        assert layout.columns < CHEST_COLUMNS
        assert layout.rows_shown >= 1
    finally:
        rig.resize(before[0])
        app.update_settings(gui_scale=before[1])
        rig.frames(2)


def test_an_unnamed_key_is_not_bound_in_the_settings(
    app: App, rig: Rig
) -> None:
    """Pressing a key with no code says so and binds nothing."""
    rig.tap_key(keys.KEY_ESCAPE)
    rig.frames(SETTLE)
    settings = rig.scene
    assert isinstance(settings, SettingsScene)
    settings.show_page(Page.CONTROLS)
    row = next(r for r in settings.rows if isinstance(r, BindRow))
    before = app.keybinds.to_config()
    settings.capturing, settings.capture_slot = row, 0
    rig.tap_key(keys.KEY_UNKNOWN)
    rig.frames(2)
    assert settings.capturing is row
    assert (
        settings.message
        == "That key cannot be used. Press another, or Esc to cancel."
    )
    assert app.keybinds.to_config() == before
    rig.tap_key(keys.KEY_ESCAPE)
    rig.frames(2)
    assert settings.capturing is None
    rig.tap_key(keys.KEY_ESCAPE)
    rig.frames(SETTLE)


@pytest.fixture(scope="module")
def touch_app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window with the touch controls on, phone sized.

    Yields:
        App: The application.

    """
    try:
        application = open_app(
            tmp_path_factory.mktemp("touch"), touch=True, size=(640, 360)
        )
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


def test_two_fingers_on_the_stick_and_a_button_let_go_independently(
    touch_app: App,
) -> None:
    """Lifting one finger leaves the other control held; none stick."""
    app = touch_app
    play = PlayScene.singleplayer(app)
    app.scene = play
    play.on_enter()
    rig = Rig(app)
    try:
        rig.frames(WARMUP)
        touch = play.touch
        stick = touch.layout.stick
        jump = next(b for b in touch.layout.buttons if b.action is Action.JUMP)
        x, y = stick.center

        def finger(
            number: int, phase: TouchPhase, pos: tuple[float, float]
        ) -> None:
            rig.queue.append(TouchEvent(number, phase, pos))
            rig.frame()

        finger(1, TouchPhase.DOWN, (x, y))
        finger(1, TouchPhase.MOVE, (x + stick.radius, y))
        finger(2, TouchPhase.DOWN, jump.rect.center)
        assert touch.held(Action.MOVE_RIGHT)
        assert touch.held(Action.JUMP)
        finger(1, TouchPhase.UP, (x, y))
        assert not touch.held(Action.MOVE_RIGHT)
        assert touch.held(Action.JUMP)
        finger(2, TouchPhase.UP, jump.rect.center)
        assert not any(touch.held(action) for action in Action)
        # Turning the phone with fingers down: lifting them lets go of all.
        finger(1, TouchPhase.DOWN, (x, y))
        finger(1, TouchPhase.MOVE, (x + stick.radius, y))
        finger(2, TouchPhase.DOWN, jump.rect.center)
        rig.resize((360, 640))
        rig.frames(SETTLE)
        finger(1, TouchPhase.UP, (x, y))
        finger(2, TouchPhase.UP, jump.rect.center)
        assert touch.fingers == 0
        assert not any(touch.held(action) for action in Action)
    finally:
        rig.resize((640, 360))
        rig.frames(2)
        play.leave(save=False)


def test_typing_in_the_palette_search_does_not_walk_the_player(
    app: App,
) -> None:
    """A, D and Space typed into the search box are letters, not moves."""
    app.options = replace(app.options, game_mode=GameMode.CREATIVE)
    try:
        play = PlayScene.singleplayer(app)
    finally:
        app.options = replace(app.options, game_mode=GameMode.SURVIVAL)
    app.scene = play
    play.on_enter()
    rig = Rig(app)
    try:
        rig.frames(WARMUP)
        open_inventory(rig)
        assert play.palette.usable
        rig.click(play.palette.search.rect.center)
        rig.frames(SETTLE)
        assert play.palette.focused
        start = me(play).body.x
        rig.press(keys.KEY_D)
        rig.type_text("d")
        rig.frames(WARMUP)
        rig.press(keys.KEY_D, keys.RELEASE)
        assert me(play).body.x == start
        assert play.palette.search.text == "d"
    finally:
        rig.hold_modifiers(0)
        app.scene = play
        play.leave(save=False)
