# Copyright (c) 2026 Schunche
"""Rendering through a real (hidden) window. Skipped without a display."""

from __future__ import annotations

import errno
import json
import math
import socket
import time
from dataclasses import replace
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import patch

import glfw
import moderngl
import numpy as np
import pytest

from sch5n.client import keys, world_map, world_view
from sch5n.client.app import App, Options
from sch5n.client.chat import ChatLink, LinkKind
from sch5n.client.keybinds import Action, Binding, Context, Mod
from sch5n.client.mob_look import Look
from sch5n.client.pickups import Popup
from sch5n.client.player_list import PlayerRow
from sch5n.client.render import rain
from sch5n.client.render.atlas import Region
from sch5n.client.render.batch import WHITE, Transform
from sch5n.client.render.program import is_gles
from sch5n.client.render.text import MAX_MEASURED, anchored
from sch5n.client.scenes import map_tools
from sch5n.client.scenes.achievements import AchievementsScene
from sch5n.client.scenes.loading import LoadingScene
from sch5n.client.scenes.map_tools import MapScene
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.scenes.multiplayer import MultiplayerScene
from sch5n.client.scenes.newworld import NewWorldScene
from sch5n.client.scenes.play import (
    DEATH_TICKS,
    DEBUG_PLATE,
    FURNACE_LABEL_MARGIN,
    FURNACE_LABEL_SIZE,
    SPLASH_GAIN,
    SPLASH_GAP,
    SPLASH_OUT_GAIN,
    PlayScene,
)
from sch5n.client.scenes.settings import (
    CAPTURE_SCROLL_GRACE,
    CONTROLS_NOTE,
    MESSAGE_LINES,
    BindRow,
    HeaderRow,
    Option,
    OptionRow,
    Page,
    SettingsScene,
    option_value,
)
from sch5n.client.scenes.worlds import WorldsScene
from sch5n.client.soundscape import tile_sound
from sch5n.client.style import BUTTON_PADDING
from sch5n.client.ui import (
    FIELD_LABEL_SIZE,
    FOOTER_MARGIN,
    GAP,
    PLATE_PAD,
    SLOT_PIXELS,
    STEAM_NAME_NOTE,
    Button,
    TextField,
)
from sch5n.client.window import (
    CharEvent,
    KeyEvent,
    MouseButtonEvent,
    MouseMoveEvent,
    ScrollEvent,
    WindowError,
)
from sch5n.client.world_view import (
    SWIM_DROP,
    WALL_SHADE,
    PlayerRenderer,
    TileRenderer,
    fall_of,
    load_start_map,
)
from sch5n.game.chat import ChatKind
from sch5n.game.config import (
    DEFAULT_PORT,
    GUI_PIXELS_AT_ONE,
    MIN_PLAYERS,
    CursorStyle,
    Difficulty,
    GameMode,
    Settings,
    gui_scale_of,
)
from sch5n.game.daylight import DAY_SECONDS, START
from sch5n.game.death import Death
from sch5n.game.effects import EffectKind
from sch5n.game.inventory import (
    ARMOR_PARTS,
    HOTBAR_SIZE,
    MAX_CRAFTING_SIDE,
    ItemStack,
)
from sch5n.game.jelly import Puddle
from sch5n.game.mobs import KINDS, Mob
from sch5n.game.player import Action as PlayerAction
from sch5n.game.player import Swing
from sch5n.game.session import ACHIEVEMENT_EVERY
from sch5n.game.weather import noise
from sch5n.i18n import set_language, tr
from sch5n.math.rect import Rect
from sch5n.net.client import ClientSession
from sch5n.net.protocol import ChatMessage, ChatSend
from sch5n.server.server import Server
from sch5n.world.chatlog import chat_log_path, read_recent
from sch5n.world.io import DEFAULT_MAP, BackupError, map_file
from sch5n.world.save import World, WorldInfo, list_worlds, load_world
from sch5n.world.terrain import SHAPED_TREES_VERSION, Terrain
from sch5n.world.tilemap import CHUNK_SIZE, TileMap

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from contextlib import AbstractContextManager
    from pathlib import Path

    from sch5n.client.camera import Camera
    from sch5n.client.hints import Situation
    from sch5n.client.render.batch import SpriteBatch
    from sch5n.client.render.scenery import SceneryView
    from sch5n.client.render.text import TextStyle
    from sch5n.client.scenes.base import Scene
    from sch5n.client.scenes.settings import Row
    from sch5n.game.config import SceneryConfig, SkyConfig
    from sch5n.net.protocol import ClientMessage

RED = (255, 0, 0)
MIN_BACKGROUND_STD = 10
"""A drawn background image is far from a flat color."""
MIN_SKY_SHARE = 0.3
"""At least this much of the game screen is open sky."""
HURT_HEALTH = 8
"""Health of a player whose tag shows a bar."""
MAX_GAME_DRAW_CALLS = 12
"""Includes the coloured name in the chat's line about the player joining."""
EDGE_DRAW_CALLS = 2
"""Walls, blocks and edges share the atlas, so they draw in one call."""
JOINED_RIMS = 2
MIN_GRADIENT = 20
MIN_LAND = 0.5
"""Share of land in view above which the scenery is drawn."""
MIN_SCENERY_SHARE = 0.02
"""Share of the screen the distant hills change at least."""
SETTLE_SECONDS = 10.0
DEEP_ROWS = 60
"""Rows below the surface where no scenery shows."""
PIT_HALF_WIDTH = 8
"""Columns either side of the middle that a test pit is dug."""
PIT_DEPTH = 18
"""Rows deep a test pit is dug."""
VISIBLE_CHANGE = 24
"""Brightness difference from which the hills count as drawn there."""
MIN_WALL_SHARE = 0.5
"""Share of the opening of a pit the hills fill when seen from above."""
MAX_OPEN_SHARE = 0.05
"""Most the hills may cover of the lower opening from inside the pit."""
HILLS_BAND = 150
"""Rows of pixels above the middle of the screen, where hills stand."""
"""Brightness difference between the sky's horizon and zenith."""
WARMUP_TICKS = 30
MAP_MOSTLY_DARK = 0.5
"""Share of the world map screen that is still unexplored at the start."""
PINGS_BY_KEY = 2
PLATE_DARKENS = 0.7
"""Largest share of its brightness the F3 plate leaves under the text."""
SPLASH_BUDGET = 2
"""Splash sounds that bobbing in and out of water may make: one in, one out."""
JOIN_TIMEOUT = 10.0
"""Seconds a join over the network may take."""

SLOT = 36
WALL_TILES = 2

POTION_TICKS = 9000
"""Ticks of an effect: long enough to last the test."""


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
        # No display, or no OpenGL 3.3 (e.g. a server, or Linux without
        # xvfb-run): rendering cannot be tested here.
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


@pytest.fixture(autouse=True)  # ruff: ignore[pytest-fixture-autouse]
def _empty_batch(app: App) -> None:
    """Start every test with nothing queued.

    A test that queued shapes and never flushed them would otherwise have
    them drawn into the first frame of the next one (`begin` flushes), which
    made the tests that compare two pictures fail only in some orders.
    """
    app.batch.flush()


def read_pixels(app: App) -> np.ndarray:
    """Read back the screen.

    Returns:
        np.ndarray: RGB pixels, top row first.

    """
    # The viewport, not the window: the OS may resize the window (e.g. to
    # fit a small screen) before the app has handled that event.
    _, _, w, h = app.ctx.viewport
    # RGBA, then drop alpha: OpenGL ES cannot read the screen back as RGB.
    data = app.ctx.screen.read(viewport=(0, 0, w, h), components=4)
    return np.frombuffer(data, np.uint8).reshape(h, w, 4)[::-1, :, :3]


def draw(app: App, scene: Scene) -> np.ndarray:
    """Render one frame of a scene.

    Returns:
        np.ndarray: The rendered pixels.

    """
    app.batch.draw_calls = 0
    scene.render()
    app.batch.flush()
    return read_pixels(app)


def draw_backdrop(app: App, scene: Scene) -> np.ndarray:
    """Render only what a scene shows behind menus.

    Returns:
        np.ndarray: The rendered pixels.

    """
    scene.draw_backdrop()
    app.batch.flush()
    return read_pixels(app)


def press(key: int, mods: int = 0) -> KeyEvent:
    """Create a key press event.

    Returns:
        KeyEvent: The event.

    """
    return KeyEvent(key, keys.PRESS, mods)


def click(
    pos: tuple[float, float], *, right: bool = False
) -> MouseButtonEvent:
    """Create a mouse click event.

    Returns:
        MouseButtonEvent: The event.

    """
    button = keys.MOUSE_BUTTON_RIGHT if right else keys.MOUSE_BUTTON_LEFT
    return MouseButtonEvent(button, keys.PRESS, 0, pos)


def show_row(settings: SettingsScene, row: Row) -> int:
    """Scroll the settings so that `row` is visible.

    Returns:
        int: The row's index.

    """
    index = settings.row_index(row)
    settings.scroll = settings.table.clamp_scroll(
        index * settings.table.row_height - settings.table.area.h / 2
    )
    assert settings.table.is_visible(index, settings.scroll)
    return index


def test_shapes_and_sprites(app: App) -> None:
    """Shapes and sprites land on the expected pixels."""
    app.clear((0, 0, 0))
    app.batch.begin(app.screen)
    app.batch.shape((10, 10, 20, 20), (1.0, 0.0, 0.0, 1.0))
    app.batch.sprite(
        app.assets.atlas, (40, 10, 32, 32), app.assets.blocks[1][0]
    )
    app.batch.flush()
    pixels = read_pixels(app)
    # Interface shapes are slightly uneven on purpose.
    red, green, blue = (int(v) for v in pixels[20, 20])
    assert red >= RED[0] * 0.9
    assert green == blue == 0
    assert pixels[20, 56].any()
    assert not pixels[100, 100].any()


def test_scenes_render(app: App) -> None:
    """The menu and the game draw, the game in a few draw calls."""
    menu_pixels = draw(app, MainMenu(app))
    assert menu_pixels.std() > MIN_BACKGROUND_STD

    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    pixels = draw(app, play)
    # Plenty of open sky, which is blue.
    rgb = pixels.reshape(-1, 3).astype(int)
    sky_share = (rgb[:, 2] > rgb[:, 0] + 40).mean()
    assert sky_share > MIN_SKY_SHARE
    # The whole world is a handful of batched draw calls.
    assert app.batch.draw_calls <= MAX_GAME_DRAW_CALLS
    play.leave()


def test_sky_is_a_gradient_that_darkens_underground(app: App) -> None:
    """The sky is no flat color: lighter at the horizon, dark deep down."""
    play = PlayScene.singleplayer(app)
    center = play.camera.center
    width = app.screen[0]

    def mean_rows(camera_y: float) -> tuple[float, float]:
        """Brightness of the top and bottom quarter of the backdrop.

        Returns:
            tuple[float, float]: Mean brightness of both.

        """
        play.camera.center_on((center[0] + 10 * width, camera_y))
        pixels = draw_backdrop(app, play).astype(float).mean(axis=2)
        quarter = len(pixels) // 4
        return pixels[:quarter].mean(), pixels[-quarter:].mean()

    # Up high, away from the world: the zenith is darker than the horizon.
    zenith, horizon = mean_rows(center[1] - 600)
    assert horizon > zenith + MIN_GRADIENT
    # Deep below the surface it is dark.
    deep, _ = mean_rows(center[1] + 3000)
    assert deep < zenith
    play.leave()


def test_item_images_grow_by_whole_factors(app: App) -> None:
    """Small images are enlarged evenly, so pixel art stays sharp."""
    tile = app.content.game.tile_size
    for block in app.content.blocks:
        for region in app.assets.blocks[block.id]:
            assert region.size == (tile, tile)
    for item in app.content.items:
        source = app.assets.icons[item.name]
        slot = app.assets.slot_icon(item, SLOT)
        assert max(slot.size) <= SLOT
        visible = app.assets.icon_content[item.name]
        assert slot.width % min(visible.width, SLOT) == 0
        if item.spec.icon not in app.assets.tiles:
            drawn = app.assets.items[item.name].width
            assert drawn % source.width == 0 or source.width % drawn == 0
    assert app.assets.items["iron_axe"].size == (32, 32)
    assert app.assets.items["leaf"].size == (16, 16)
    assert app.assets.items["cobblestone"].size == (16, 16)
    leaf = app.assets.icon_content["leaf"]
    assert app.assets.slot_icon(app.content.items["leaf"], SLOT).size == (
        leaf.width * 2,
        leaf.height * 2,
    )
    assert app.assets.atlas.filter == (moderngl.NEAREST, moderngl.NEAREST)


def test_measured_text_sizes_are_remembered_and_unchanged(app: App) -> None:
    """Measuring is the same the second time, and the answers stay bounded."""
    text = app.text
    first = [
        text.measure(word, size) for word in ("Hello", "") for size in (12, 16)
    ]
    assert [
        text.measure(word, size) for word in ("Hello", "") for size in (12, 16)
    ] == first
    if text.pixelated:
        for index in range(MAX_MEASURED + 2):
            text.measure(f"line {index}", 16)
        assert len(text._native_sizes) <= MAX_MEASURED  # ruff: ignore[private-member-access]
        assert text.measure("Hello", 16) == first[1]


def test_text_cache_reuses_textures(app: App) -> None:
    """Drawing the same text again reuses its texture."""
    app.batch.begin(app.screen)
    app.text.draw(app.batch, "hello", (0, 0))
    cached = app.text.cached_count
    app.text.draw(app.batch, "hello", (0, 20))
    assert app.text.cached_count == cached
    app.batch.flush()


def test_play_scene_input(app: App) -> None:
    """Hotbar and inventory react to input in the game."""
    play = PlayScene.singleplayer(app)
    inventory = play.world.inventory
    assert play.server is not None
    server_inventory = play.server.game.players[play.world.local_id].inventory

    # Changes go to the server and come back with the next tick.
    play.on_event(ScrollEvent(0, -1))
    play.tick()
    assert inventory.selected == server_inventory.selected == 1
    play.on_event(press(keys.KEY_3))
    play.tick()
    assert inventory.selected == Action.HOTBAR_3.hotbar_slot

    play.on_event(press(keys.KEY_TAB))
    assert play.inventory_open
    play.on_event(click(play.inventory_layout.slot_rect(0).center))
    play.tick()
    assert inventory.cursor is not None
    assert inventory[0] is None

    # Closing the inventory puts the held stack back.
    play.on_event(press(keys.KEY_TAB))
    play.tick()
    assert not play.inventory_open
    assert inventory.cursor is None
    assert inventory[0] is not None
    play.leave()


def test_rebind_in_settings_and_play(app: App) -> None:
    """Rebinding in the settings changes the game's controls and is saved."""
    play = PlayScene.singleplayer(app)
    settings = SettingsScene(app, back=play, in_game=True, page=Page.CONTROLS)
    jump = BindRow(Context.GAME, Action.JUMP)
    index = show_row(settings, jump)
    cell = settings.table.cell_rect(index, 0, settings.scroll).center
    binds = app.keybinds[Context.GAME]

    # Escape cancels without changing anything.
    settings.on_event(click(cell))
    assert settings.capturing == jump
    settings.on_event(press(keys.KEY_ESCAPE))
    assert settings.capturing is None
    assert binds.slots(Action.JUMP)[0] == Binding.key(keys.KEY_SPACE)

    # Rebind jump to K.
    settings.on_event(click(cell))
    settings.on_event(press(keys.KEY_K))
    assert binds.action_for(Binding.key(keys.KEY_K)) is Action.JUMP
    saved = json.loads(app.settings_file.read_text(encoding="utf-8"))
    assert saved["keybinds"]["game"]["jump"] == ["key:K"]
    assert draw(app, settings).any()

    # The game uses the new binding right away.
    play.on_event(press(keys.KEY_SPACE))
    assert not play.jump_requested
    play.on_event(press(keys.KEY_K))
    assert play.jump_requested

    # Right click clears a slot.
    settings.on_event(click(cell, right=True))
    assert binds.slots(Action.JUMP)[0] is None

    # Reset asks first (it would wipe the player's keys), then restores
    # the defaults; Escape takes the question back.
    reset = footer_button(settings, "reset")
    settings.on_event(click(reset.rect.center))
    assert footer_button(settings, "reset").label == "Sure?"
    assert binds.slots(Action.JUMP)[0] is None
    settings.on_event(press(keys.KEY_ESCAPE))
    assert footer_button(settings, "reset").label == "Reset Page"
    assert binds.slots(Action.JUMP)[0] is None
    settings.on_event(click(footer_button(settings, "reset").rect.center))
    settings.on_event(click(footer_button(settings, "reset").rect.center))
    assert binds.action_for(Binding.key(keys.KEY_SPACE)) is Action.JUMP


def test_capture_modifier_combinations(
    app: App, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Modifier combinations, lone modifiers and the wheel can be bound."""
    editor = MapScene(
        app, tmp_path_factory.mktemp("maps") / "m.json", editing=True
    )
    settings = SettingsScene(app, back=editor, page=Page.CONTROLS)
    binds = app.keybinds[Context.VIEWER]
    reset = BindRow(Context.VIEWER, Action.RESET_CAMERA)
    index = show_row(settings, reset)

    def capture(slot: int) -> None:
        """Start capturing a binding for a slot of the row."""
        cell = settings.table.cell_rect(index, slot, settings.scroll).center
        settings.on_event(click(cell))

    # Ctrl, then Shift+R: modifiers held during the press become part of it.
    capture(0)
    settings.on_event(press(keys.KEY_LEFT_CONTROL, keys.MOD_CONTROL))
    assert settings.capturing == reset
    settings.on_event(press(keys.KEY_R, keys.MOD_CONTROL | keys.MOD_SHIFT))
    assert binds.slots(Action.RESET_CAMERA)[0] == Binding.key(
        keys.KEY_R, Mod.CTRL | Mod.SHIFT
    )

    # A modifier pressed and released alone binds the modifier key.
    capture(1)
    settings.on_event(press(keys.KEY_LEFT_ALT, keys.MOD_ALT))
    settings.on_event(KeyEvent(keys.KEY_LEFT_ALT, keys.RELEASE, 0))
    assert binds.slots(Action.RESET_CAMERA)[1] == Binding.key(
        keys.KEY_LEFT_ALT
    )

    # Wheel directions can be bound too.
    capture(1)
    # Past the tail of the scroll that brought the row into view.
    settings._capture_began -= CAPTURE_SCROLL_GRACE  # ruff: ignore[private-member-access]
    settings.on_event(ScrollEvent(0, 1, keys.MOD_SHIFT))
    assert binds.slots(Action.RESET_CAMERA)[1] == Binding.wheel(1, Mod.SHIFT)
    app.keybinds.reset()
    app.update_settings()


def test_screen_title_has_a_shadow_and_no_plate(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A screen title is shadowed text, not text on a dark plate."""
    shadowed: list[str] = []
    shapes: list[tuple[float, ...]] = []
    real_shadowed = app.text.draw_shadowed
    real_shape = app.batch.shape

    def spy_text(batch: object, text: str, *args: object) -> tuple[int, int]:
        """Record shadowed text, then draw it.

        Returns:
            tuple[int, int]: Size of the drawn text.

        """
        shadowed.append(text)
        return real_shadowed(batch, text, *args)  # pyright: ignore[reportArgumentType]

    def spy_shape(
        rect: tuple[float, ...], *args: object, **kw: object
    ) -> None:
        """Record a shape, then draw it."""
        shapes.append(rect)
        real_shape(rect, *args, **kw)  # pyright: ignore[reportArgumentType]

    monkeypatch.setattr(app.text, "draw_shadowed", spy_text)
    monkeypatch.setattr(app.batch, "shape", spy_shape)
    settings = SettingsScene(app, back=MainMenu(app))
    draw(app, settings)
    assert tr("Settings") in shadowed
    title = app.text.measure(tr("Settings"), app.ui.font(32))
    pad = app.ui.px(PLATE_PAD)
    # A plate is the text size plus its padding; no shape matches that.
    assert not any(
        abs(r[2] - (title[0] + 2 * pad)) < 1
        and abs(r[3] - (title[1] + pad)) < 1
        for r in shapes
    )


def test_video_options_apply_and_save(app: App) -> None:
    """Video options change the window and are saved."""
    settings = SettingsScene(app, back=MainMenu(app))

    def click_option(option: Option, *, right: bool = False) -> None:
        """Click the value of a video option."""
        index = show_row(settings, OptionRow(option))
        value = settings.value_rect(index)
        settings.on_event(click(value.center, right=right))

    before = (app.settings.window_width, app.settings.window_height)
    # Step down, to a size that fits even small (CI) screens.
    click_option(Option.WINDOW_SIZE, right=True)
    after = (app.settings.window_width, app.settings.window_height)
    assert after < before
    app.window.poll()
    assert tuple(app.window.size) == after

    vsync = app.settings.vsync
    click_option(Option.VSYNC)
    assert app.settings.vsync is not vsync

    click_option(Option.FPS_LIMIT)
    limit = app.settings.fps_limit
    click_option(Option.FPS_LIMIT, right=True)
    click_option(Option.FPS_LIMIT)
    assert app.settings.fps_limit == limit

    saved = json.loads(app.settings_file.read_text(encoding="utf-8"))
    assert (saved["window_width"], saved["window_height"]) == after
    assert saved["vsync"] is not vsync
    assert saved["fps_limit"] == limit

    click_option(Option.WINDOW_SIZE)
    app.window.poll()
    assert (app.settings.window_width, app.settings.window_height) == before


def test_viewer_controls_when_editing(
    app: App, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Viewing and editing share controls; editing ones need --edit."""
    target = tmp_path_factory.mktemp("maps") / "new.json"
    editor = MapScene(app, target, editing=True)
    editor.on_event(ScrollEvent(0, 1))
    assert editor.camera.zoom > 1
    assert editor.selected == 0
    editor.on_event(press(keys.KEY_E))
    assert editor.selected == 1
    editor.on_event(press(keys.KEY_Q))
    assert editor.selected == 0
    editor.on_event(press(keys.KEY_S, keys.MOD_CONTROL))
    assert target.exists()

    viewer = MapScene(app, target)
    viewer.on_event(ScrollEvent(0, 1))
    assert viewer.camera.zoom > 1
    viewer.on_event(press(keys.KEY_E))
    assert viewer.selected == 0

    viewer.on_event(press(keys.KEY_F1))
    assert isinstance(app.pending_scene, SettingsScene)


def test_editor_asks_before_dropping_changes(
    app: App, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Unsaved changes need an answer before the editor quits."""
    target = tmp_path_factory.mktemp("maps") / "m.json"

    def closes(editor: MapScene) -> bool:
        """Try to close the window, leaving it open either way.

        Returns:
            bool: Whether closing was allowed.

        """
        app.window.close()
        closing = app.close_confirmed()
        app.window.close(requested=False)
        assert app.close_guard == editor.may_close
        return closing

    def answer(editor: MapScene, button_id: str) -> None:
        """Click a button of the question."""
        editor.update_layout()
        button = next(b for b in editor.buttons if b.id == button_id)
        editor.on_event(click(button.rect.center))

    editor = MapScene(app, target, editing=True)
    assert closes(editor)
    editor.tilemap.set(1, 2, 1)
    assert not closes(editor)
    assert editor.prompting
    assert app.pending_scene is editor
    editor.update_layout()
    assert draw(app, editor).any()

    # Escape and "Keep Editing" both go back.
    editor.on_event(press(keys.KEY_ESCAPE))
    assert not editor.prompting
    editor.on_event(press(keys.KEY_ESCAPE))
    assert editor.prompting
    answer(editor, "cancel")
    assert not editor.prompting
    assert not app.window.should_close

    # The keyboard walks the buttons: Tab to "Keep Editing", Enter picks it.
    editor.on_event(press(keys.KEY_ESCAPE))
    for _ in range(3):
        editor.on_event(press(keys.KEY_TAB))
    assert editor.focus.focused(editor.buttons) == "cancel"
    assert draw(app, editor).any()
    editor.on_event(press(keys.KEY_ENTER))
    assert not editor.prompting
    assert not app.window.should_close

    editor.on_event(press(keys.KEY_ESCAPE))
    answer(editor, "discard")
    assert app.close_confirmed()
    assert not target.exists()
    app.window.close(requested=False)

    editor = MapScene(app, target, editing=True)
    editor.tilemap.set(1, 2, 1)
    editor.on_event(press(keys.KEY_ESCAPE))
    answer(editor, "save")
    assert app.close_confirmed()
    assert target.exists()
    app.window.close(requested=False)
    app.close_guard = None


def point_at(
    monkeypatch: pytest.MonkeyPatch, app: App, pos: tuple[float, float]
) -> None:
    """Pretend the mouse is at a screen position."""
    monkeypatch.setattr(type(app.window), "mouse_pos", property(lambda _: pos))


def test_editor_says_how_saving_went(
    app: App,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Saving, a refusal and a failed backup each show a passing message."""
    target = tmp_path_factory.mktemp("maps") / "m.json"
    editor = MapScene(app, target, editing=True)
    editor.update_layout()
    plain = draw(app, editor)
    editor.on_event(press(keys.KEY_S, keys.MOD_CONTROL))
    assert editor.toast is not None
    assert editor.toast.text == "Saved m.json"
    assert not editor.toast.error
    assert (draw(app, editor) != plain).any()
    for _ in range(editor.toast.ticks):
        editor.tick()
    assert editor.toast is None

    for error, text in (
        (
            PermissionError(errno.EACCES, "the default map is read-only"),
            "Could not save m.json: the default map is read-only",
        ),
        (
            BackupError(errno.ENOSPC, "No space left on device"),
            "Could not save m.json: backup failed: No space left on device",
        ),
        (OSError("disk gone"), "Could not save m.json: disk gone"),
    ):

        def fail(*_: object, error: OSError = error) -> None:
            raise error

        monkeypatch.setattr(map_tools, "save_tilemap", fail)
        assert not editor.save()
        assert editor.toast is not None
        assert editor.toast.text == text
        assert editor.toast.error

    # A failed "Save & Quit" stays open and says why.
    editor.tilemap.set(1, 2, 1)
    editor.on_event(press(keys.KEY_ESCAPE))
    editor.update_layout()
    button = next(b for b in editor.buttons if b.id == "save")
    editor.on_event(click(button.rect.center))
    assert not editor.prompting
    assert not app.window.should_close
    assert editor.toast is not None
    assert editor.toast.error
    app.close_guard = None


def test_not_saved_keeps_the_system_text_after_a_lead_in_in_hungarian(
    app: App,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The operating system's English words follow a Hungarian lead-in."""
    editor = MapScene(
        app, tmp_path_factory.mktemp("maps") / "m.json", editing=True
    )

    def fail(*_: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(map_tools, "save_tilemap", fail)
    set_language("hu")
    try:
        assert not editor.save()
        assert editor.toast is not None
        assert editor.toast.text == (
            "m.json mentése nem sikerült. A rendszer üzenete: "
            "No space left on device"
        )
    finally:
        set_language("en")


def test_editor_palette(
    app: App,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Clicking picks a block, without editing the map under the palette."""
    target = tmp_path_factory.mktemp("maps") / "m.json"
    editor = MapScene(app, target, editing=True)
    editor.update_layout()
    grid = editor.palette_grid()
    picked = grid.columns + 1
    cell = grid.cell_rect(picked, 0).center
    point_at(monkeypatch, app, cell)
    monkeypatch.setattr(
        app.window,
        "is_mouse_down",
        lambda button: button == keys.MOUSE_BUTTON_LEFT,
    )
    editor.on_event(click(cell))
    assert editor.selected == picked
    editor.tick()
    editor.tick()
    assert not len(editor.tilemap)
    assert draw(app, editor).any()

    # A drag that leaves the palette does not paint either.
    outside = (app.screen[0] / 4, app.screen[1] / 2)
    point_at(monkeypatch, app, outside)
    editor.tick()
    assert not len(editor.tilemap)
    monkeypatch.setattr(app.window, "is_mouse_down", lambda _: False)
    editor.tick()
    monkeypatch.setattr(
        app.window,
        "is_mouse_down",
        lambda button: button == keys.MOUSE_BUTTON_LEFT,
    )
    editor.tick()
    assert len(editor.tilemap) == 1
    block, variant = editor.palette[picked]
    assert [tile[2:] for tile in editor.tilemap.iter_tiles()] == [
        (block, variant)
    ]
    app.close_guard = None


def test_editor_palette_scrolls(
    app: App,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In a low window the wheel and Q/E move through the whole palette."""
    monkeypatch.setattr(app, "screen", (640, 220))
    target = tmp_path_factory.mktemp("maps") / "m.json"
    editor = MapScene(app, target, editing=True)
    editor.update_layout()
    grid = editor.palette_grid()
    assert grid.max_scroll > 0
    point_at(monkeypatch, app, grid.area.center)
    zoom = editor.camera.zoom
    for mods in (0, keys.MOD_SHIFT):
        editor.on_event(ScrollEvent(0, -1, mods))
    assert editor.palette_scroll == min(2, grid.max_scroll)
    editor.on_event(ScrollEvent(0, 100))
    assert editor.palette_scroll == 0
    assert editor.camera.zoom == zoom
    assert editor.selected == 0

    editor.on_event(press(keys.KEY_Q))
    assert editor.selected == len(editor.palette) - 1
    assert editor.palette_scroll == grid.max_scroll
    editor.on_event(press(keys.KEY_E))
    assert editor.palette_scroll == 0

    # Away from the palette the wheel zooms, and viewing has no palette.
    point_at(monkeypatch, app, (10, 110))
    editor.on_event(ScrollEvent(0, 1))
    assert editor.camera.zoom > zoom
    viewer = MapScene(app, target)
    assert not viewer.over_palette(grid.area.center)
    app.close_guard = None


def test_editor_protects_the_default_map(app: App) -> None:
    """Editing the default map must be asked for; viewing it is free."""
    default = map_file(DEFAULT_MAP)
    with pytest.raises(ValueError, match="protected"):
        MapScene(app, default, editing=True)
    assert not MapScene(app, default).editing
    assert MapScene(app, default, editing=True, edit_default=True).editing
    app.close_guard = None


def click_value(
    settings: SettingsScene, option: Option, fraction: float = 0.5
) -> None:
    """Click an option's value, `fraction` of the way along it."""
    index = show_row(settings, OptionRow(option))
    value = settings.value_rect(index)
    settings.on_event(click((value.x + value.w * fraction, value.center[1])))


def test_sidebar_switches_pages(app: App) -> None:
    """Each sidebar button shows its own page."""
    settings = SettingsScene(app, back=MainMenu(app))
    for page, button in zip(Page, list(settings.sidebar), strict=True):
        settings.on_event(click(button.rect.center))
        assert settings.page is page
        if page is Page.CONTROLS:
            assert all(
                isinstance(row, BindRow | HeaderRow) for row in settings.rows
            )
        else:
            assert all(isinstance(row, OptionRow) for row in settings.rows)
        assert draw(app, settings).any()


def test_theme_switch_applies_and_saves(app: App) -> None:
    """Changing the theme recolors the GUI at once and is saved."""
    settings = SettingsScene(app, back=MainMenu(app), page=Page.INTERFACE)
    before = app.ui.theme_name
    accent = app.ui.color("accent")
    click_value(settings, Option.THEME)
    assert app.ui.theme_name != before
    assert app.ui.color("accent") != accent
    saved = json.loads(app.settings_file.read_text(encoding="utf-8"))
    assert saved["theme"] == app.ui.theme_name
    click_value(settings, Option.THEME, fraction=0.5)
    reset = next(b for b in settings.buttons if b.id == "reset")
    settings.on_event(click(reset.rect.center))
    assert app.ui.theme_name == Settings().theme


def test_volume_sliders(app: App) -> None:
    """A click on a slider sets the volume; reset restores defaults."""
    settings = SettingsScene(app, back=MainMenu(app), page=Page.AUDIO)
    index = show_row(settings, OptionRow(Option.MUSIC_VOLUME))
    track = settings.slider_rect(index)
    settings.on_event(click((track.x + track.w * 0.25, track.center[1])))
    quarter = 25
    assert app.settings.music_volume == quarter
    settings.on_event(click((track.right + 1000, track.center[1])))
    assert app.settings.music_volume == quarter
    reset = next(b for b in settings.buttons if b.id == "reset")
    settings.on_event(click(reset.rect.center))
    assert app.settings.music_volume == Settings().music_volume


def move(pos: tuple[float, float]) -> MouseMoveEvent:
    """Create a mouse movement event.

    Returns:
        MouseMoveEvent: The event.

    """
    return MouseMoveEvent(pos)


def release(pos: tuple[float, float]) -> MouseButtonEvent:
    """Create a left button release event.

    Returns:
        MouseButtonEvent: The event.

    """
    return MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.RELEASE, 0, pos)


def test_volume_sliders_drag(app: App) -> None:
    """A held slider follows the mouse, wherever it goes, until let go."""
    settings = SettingsScene(app, back=MainMenu(app), page=Page.AUDIO)
    index = show_row(settings, OptionRow(Option.MUSIC_VOLUME))
    track = settings.slider_rect(index)
    y = track.center[1]

    settings.on_event(click((track.x + track.w * 0.5, y)))
    half, full = 50, 100
    assert app.settings.music_volume == half
    settings.on_event(move((track.right + 500, y + 300)))
    assert app.settings.music_volume == full
    settings.on_event(move((track.x - 500, y - 300)))
    assert app.settings.music_volume == 0

    # The file is written once, when the slider is let go.
    settings.on_event(release((track.x, y)))
    saved = json.loads(app.settings_file.read_text(encoding="utf-8"))
    assert saved["music_volume"] == 0
    settings.on_event(move((track.right, y)))
    assert app.settings.music_volume == 0

    # The knob reaches past the end of the track and can be grabbed there.
    settings.on_event(click((track.x - 4, y)))
    settings.on_event(move((track.x + track.w * 0.25, y)))
    quarter = 25
    assert app.settings.music_volume == quarter
    settings.on_event(release((track.x, y)))

    # Moving without having pressed on a slider changes nothing.
    settings.on_event(click((settings.table.area.x + 5, y)))
    settings.on_event(move((track.right, y)))
    assert app.settings.music_volume == quarter
    reset = next(b for b in settings.buttons if b.id == "reset")
    settings.on_event(click(reset.rect.center))


def test_multiplayer_settings(app: App) -> None:
    """Name and port are typed in; everything is saved and can be reset."""
    settings = SettingsScene(app, back=MainMenu(app), page=Page.MULTIPLAYER)

    def retype(option: Option, text: str) -> None:
        click_value(settings, option)
        assert settings.editing is option
        for _ in range(len(settings.field.text)):
            settings.on_event(press(keys.KEY_BACKSPACE))
        for char in text:
            settings.on_event(CharEvent(char))

    retype(Option.PLAYER_NAME, "  Ann   Lee ")
    assert draw(app, settings).any()
    settings.on_event(press(keys.KEY_ENTER))
    assert app.settings.player_name == "Ann Lee"

    # Only digits are typed into the port, and it must be in range.
    retype(Option.PORT, "7x0000")
    assert settings.field.text == "70000"
    settings.on_event(press(keys.KEY_ENTER))
    assert settings.editing is Option.PORT
    assert "from 1 to 65535" in settings.message
    settings.on_event(press(keys.KEY_ESCAPE))
    assert settings.editing is None
    assert app.settings.multiplayer_port == DEFAULT_PORT
    assert app.pending_scene is not settings.back

    # Clicking elsewhere saves too, and still does what was clicked.
    retype(Option.PORT, "5000")
    click_value(settings, Option.LAN_ANNOUNCE)
    port = 5000
    assert app.settings.multiplayer_port == port
    assert not app.settings.lan_announce
    click_value(settings, Option.MAX_PLAYERS)
    assert app.settings.max_players == MIN_PLAYERS

    saved = json.loads(app.settings_file.read_text(encoding="utf-8"))
    assert saved["player_name"] == "Ann Lee"
    assert saved["multiplayer_port"] == port
    assert saved["lan_announce"] is False
    assert saved["max_players"] == MIN_PLAYERS

    reset = next(b for b in settings.buttons if b.id == "reset")
    # The name and port were typed: Reset Page asks before wiping them.
    settings.on_event(click(reset.rect.center))
    assert app.settings.player_name == "Ann Lee"
    assert footer_button(settings, "reset").label == "Sure?"
    settings.on_event(click(reset.rect.center))
    defaults = Settings()
    assert app.settings.player_name == defaults.player_name
    assert app.settings.multiplayer_port == defaults.multiplayer_port
    assert app.settings.lan_announce
    assert app.settings.max_players == defaults.max_players


def test_hosting_uses_the_multiplayer_settings(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Open to LAN listens as set; saves keep the name joined with."""
    with socket.socket() as probe:
        probe.bind(("", 0))
        port = probe.getsockname()[1]
    announced: list[int] = []
    monkeypatch.setattr(
        "sch5n.server.server.Announcer",
        lambda _name, number: announced.append(number),
    )
    limit = 3
    app.update_settings(
        multiplayer_port=port, lan_announce=False, max_players=limit
    )
    play = PlayScene.singleplayer(app)
    try:
        assert play.open_to_lan() is not None
        assert play.server is not None
        assert play.server.port == port
        assert play.server.max_players == limit
        assert not announced
        joined = play.player_name
        app.update_settings(player_name="Renamed")
        assert play.player_name == joined
    finally:
        play.leave()
        defaults = Settings()
        app.update_settings(
            player_name=defaults.player_name,
            multiplayer_port=defaults.multiplayer_port,
            lan_announce=defaults.lan_announce,
            max_players=defaults.max_players,
        )


def test_background_shader_animates(app: App) -> None:
    """The menu background moves over time and is not a flat color."""
    background = app.ui.config.themes["dusk"].background
    app.background.draw(background, 0.0)
    first = read_pixels(app)
    app.background.draw(background, 120.0)
    later = read_pixels(app)
    assert first.std() > MIN_BACKGROUND_STD
    assert (first != later).any()


def test_gui_scale_applies_when_returning_to_game(app: App) -> None:
    """The game picks up a new GUI scale when the settings close."""
    play = PlayScene.singleplayer(app)
    before = play.inventory_layout.slot_size
    settings = SettingsScene(app, back=play, in_game=True, page=Page.INTERFACE)
    assert option_value(app, Option.GUI_SCALE).startswith("Auto")
    click_value(settings, Option.GUI_SCALE)
    assert app.settings.gui_scale == gui_scale_of(app.gui_pixels()[0])
    settings.on_event(press(keys.KEY_ESCAPE))
    assert app.pending_scene is play
    play.on_enter()
    assert play.inventory_layout.slot_size == SLOT_PIXELS * app.batch.ui_pixel
    assert play.inventory_layout.slot_size != before
    app.update_settings(gui_scale=Settings().gui_scale)


def test_gui_scale_previews_in_the_settings(app: App) -> None:
    """The interface page shows a hotbar that follows the scale at once."""
    menu = MainMenu(app)
    settings = SettingsScene(app, back=menu, page=Page.INTERFACE)
    settings.layout()
    shots = []
    try:
        for scale in (gui_scale_of(app.gui_pixels()[0]), None):
            app.update_settings(gui_scale=scale)
            shots.append(draw(app, settings))
    finally:
        app.update_settings(gui_scale=Settings().gui_scale)
    assert (shots[0] != shots[1]).any()


def test_main_menu_runs_the_world(app: App) -> None:
    """The main menu shows a live world that keeps running."""
    menu = MainMenu(app)
    start = menu.world.camera.center
    for _ in range(WARMUP_TICKS):
        menu.tick()
    assert menu.world.game.ticks == WARMUP_TICKS
    assert menu.world.camera.center != start
    assert draw(app, menu).std() > MIN_BACKGROUND_STD

    # It keeps running behind the settings.
    settings = SettingsScene(app, back=menu)
    settings.tick()
    assert menu.world.game.ticks == WARMUP_TICKS + 1


def test_menu_background_setting(app: App) -> None:
    """Menus show the world behind them, or the theme if chosen."""
    menu = MainMenu(app)
    settings = SettingsScene(app, back=menu, page=Page.INTERFACE)
    with_world = draw(app, settings)
    click_value(settings, Option.MENU_BACKGROUND)
    assert app.settings.menu_background is not Settings().menu_background
    with_theme = draw(app, settings)
    assert (with_world != with_theme).any()
    click_value(settings, Option.MENU_BACKGROUND)
    assert app.settings.menu_background is Settings().menu_background


def cursor_pixels(app: App) -> np.ndarray:
    """Draw only the game's own cursor, at a known place.

    Returns:
        np.ndarray: The pixels around the cursor.

    """
    app.clear((0, 0, 0))
    app.batch.begin(app.screen)
    app.draw_cursor((40, 40))
    app.batch.flush()
    return read_pixels(app)[40:72, 40:72]


def test_uncolored_cursor_is_the_system_cursor(app: App) -> None:
    """Without a color the OS draws the cursor; with one the game does."""
    assert app.settings.cursor_color is None
    assert app.window.cursor.visible
    assert not cursor_pixels(app).any()

    app.update_settings(cursor_color=(255, 0, 0))
    assert not app.window.cursor.visible
    drawn = cursor_pixels(app)
    assert drawn.any()
    assert not drawn[..., 1:].any()  # Tinted red: no green or blue left.

    app.update_settings(cursor_color=None)
    assert app.window.cursor.visible


def test_each_program_edits_only_its_own_controls(
    app: App, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """The game, the editor and the viewer each reach only their bindings."""
    target = tmp_path_factory.mktemp("maps") / "m.json"
    origins: dict[Context, list[Scene]] = {
        Context.GAME: [MainMenu(app), PlayScene.singleplayer(app)],
        Context.VIEWER: [
            MapScene(app, target),
            MapScene(app, target, editing=True),
        ],
    }
    for context, scenes in origins.items():
        for scene in scenes:
            settings = SettingsScene(app, back=scene, page=Page.CONTROLS)
            contexts = {
                row.context
                for row in settings.rows
                if isinstance(row, BindRow)
            }
            assert contexts == {context}, type(scene).__name__


def test_reset_controls_keeps_other_programs(
    app: App, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Resetting the controls page leaves other programs' bindings alone."""
    viewer = MapScene(app, tmp_path_factory.mktemp("maps") / "m.json")
    app.keybinds[Context.GAME].bind(Action.JUMP, 0, Binding.key(keys.KEY_K))
    app.keybinds[Context.VIEWER].bind(
        Action.RESET_CAMERA, 0, Binding.key(keys.KEY_K)
    )
    settings = SettingsScene(app, back=viewer, page=Page.CONTROLS)
    for _ in range(2):  # the first click only asks
        reset = next(b for b in settings.buttons if b.id == "reset")
        settings.on_event(click(reset.rect.center))
    assert (
        app.keybinds[Context.VIEWER].action_for(Binding.key(keys.KEY_R))
        is Action.RESET_CAMERA
    )
    assert (
        app.keybinds[Context.GAME].action_for(Binding.key(keys.KEY_K))
        is Action.JUMP
    )
    app.keybinds.reset()
    app.update_settings()


def test_rotated_sprite(app: App) -> None:
    """A wide sprite rotated by 90 degrees around its center stands up."""
    app.clear((0, 0, 0))
    app.batch.begin(app.screen)
    app.batch.sprite(
        app.assets.atlas,
        (100, 145, 100, 10),
        app.assets.blocks[1][0],  # An opaque tile texture.
        transform=Transform(rotation=math.pi / 2),
    )
    app.batch.flush()
    pixels = read_pixels(app).any(axis=2)
    ys, xs = pixels.nonzero()
    width, height = 100, 10
    slack = 5
    assert xs.max() - xs.min() < height + slack  # Narrow,
    assert ys.max() - ys.min() > width - 2 * slack  # and tall.


def joined(app: App, host: PlayScene) -> bool:
    """Whether a game other than the host's is about to start.

    Returns:
        bool: True once the guest's game is the next scene.

    """
    scene = app.pending_scene
    return (
        isinstance(scene, PlayScene)
        and scene is not host
        and scene.server is None
    )


def test_open_to_lan_and_join(app: App) -> None:
    """A single player game opens to the network; another client joins."""
    host = PlayScene.singleplayer(app)
    assert host.server is not None
    settings = SettingsScene(app, back=host, in_game=True)
    lan = next(b for b in settings.buttons if b.id == "lan")
    settings.on_event(click(lan.rect.center))
    port = host.server.port
    assert port is not None
    assert str(port) in settings.message
    assert all(b.id != "lan" for b in settings.buttons)

    # Join through the multiplayer screen, typing the address.
    joining = MultiplayerScene(app, back=MainMenu(app))
    joining.on_enter()
    joining.address.text = ""
    for char in f"127.0.0.1:{port}":
        joining.on_event(CharEvent(char))
    joining.on_event(press(keys.KEY_ENTER))
    assert joining.joining
    deadline = time.monotonic() + JOIN_TIMEOUT
    while not joined(app, host):
        assert time.monotonic() < deadline, joining.message
        host.tick()
        joining.tick()
        time.sleep(0.002)
    guest = app.pending_scene
    assert isinstance(guest, PlayScene)
    joining.on_exit()

    deadline = time.monotonic() + JOIN_TIMEOUT
    while len(host.world.players) < len(("host", "guest")):
        assert time.monotonic() < deadline
        host.tick()
        guest.tick()
        time.sleep(0.002)
    assert draw(app, guest).any()

    # The guest goes back to the main menu, told why, when the host quits.
    host.leave()
    deadline = time.monotonic() + JOIN_TIMEOUT
    while not isinstance(menu := app.pending_scene, MainMenu) or not (
        menu.notice
    ):
        assert time.monotonic() < deadline
        guest.tick()
        time.sleep(0.002)
    assert menu.notice == "The host left the game."
    assert draw(app, menu).any()
    app.switch(menu)


def test_resizing_keeps_the_view_and_the_layout(app: App) -> None:
    """A resized window keeps the view and lays out every screen again.

    Like maximizing: the player stays in the middle, and screens hidden
    behind a menu are laid out again when they return.
    """
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    settings = SettingsScene(app, back=play, in_game=True)
    center = play.camera.center
    original = app.screen
    try:
        # The window is maximized while the settings are open.
        app.screen = (original[0] + 320, original[1] + 180)
        settings.update_layout()
        footer = settings.buttons
        middle = (footer[0].rect.x + footer[-1].rect.right) / 2
        assert middle == pytest.approx(app.screen[0] / 2)

        # Back in the game: same view center, HUD in the new corner.
        play.update_layout()
        assert play.camera.view(app.screen).center == pytest.approx(center)
        pad = app.ui.outer_padding
        assert play.buttons[0].rect.right == app.screen[0] - pad
        assert play.buttons[0].rect.bottom == app.screen[1] - pad
        play.tick()
        moved = math.dist(play.camera.center, center)
        assert moved < 1
    finally:
        app.screen = original
        play.update_layout()
        play.leave()


def started(app: App) -> Scene | None:
    """Wait for the world a loading screen starts, and take the game.

    Returns:
        Scene | None: The scene the app will show next.

    """
    screen = app.pending_scene
    assert isinstance(screen, LoadingScene)
    assert screen.job.task.wait(60)
    screen.tick()
    return app.pending_scene


def footer_button(settings: SettingsScene, button_id: str) -> Button:
    """Find a button in the settings footer.

    Returns:
        Button: The button.

    """
    return next(b for b in settings.buttons if b.id == button_id)


def test_worlds_are_saved_unless_asked_not_to(app: App) -> None:
    """Save & Quit keeps changes; Quit Without Saving throws them away."""
    stone = app.content.blocks.id_of("stone")
    menu = MainMenu(app)
    new_world = NewWorldScene(app, WorldsScene(app, back=menu), menu)
    new_world.world_name.text = ""
    for char in "Test world":
        new_world.on_event(CharEvent(char))
    new_world.on_event(press(keys.KEY_ENTER))
    play = started(app)
    assert isinstance(play, PlayScene)
    assert play.server is not None

    # Build something, then save and quit from the in-game settings.
    play.server.game.tilemap.set(0, -40, stone)
    settings = SettingsScene(app, back=play, in_game=True)
    settings.on_event(click(footer_button(settings, "menu").rect.center))
    assert isinstance(app.pending_scene, MainMenu)

    # The world is listed, and has the block.
    worlds = WorldsScene(app, back=MainMenu(app))
    assert [w.name for w in worlds.worlds][:1] == ["Test world"]
    worlds.on_event(click(worlds.world_buttons[0].rect.center))
    again = started(app)
    assert isinstance(again, PlayScene)
    assert again.server is not None
    assert again.server.game.tilemap.get(0, -40) == stone

    # This time, quit without saving: the change is gone next time.
    again.server.game.tilemap.set(1, -40, stone)
    settings = SettingsScene(app, back=again, in_game=True)
    # The first click only asks; Escape takes the question back.
    settings.on_event(click(footer_button(settings, "discard").rect.center))
    assert footer_button(settings, "discard").label == "Sure?"
    settings.on_event(press(keys.KEY_ESCAPE))
    assert footer_button(settings, "discard").label == "Quit Without Saving"
    settings.on_event(click(footer_button(settings, "discard").rect.center))
    assert footer_button(settings, "discard").label == "Sure?"
    assert not isinstance(app.pending_scene, MainMenu)
    settings.on_event(click(footer_button(settings, "discard").rect.center))
    world = load_world(worlds.worlds[0].path, app.content)
    assert world.tilemap.get(0, -40) == stone
    assert world.tilemap.get(1, -40) != stone

    # A name in use is refused.
    menu = MainMenu(app)
    new_world = NewWorldScene(app, WorldsScene(app, back=menu), menu)
    new_world.world_name.text = "Test world"
    new_world.create()
    assert "already exists" in new_world.message


def test_guests_save_a_copy(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """Players in someone else's game can keep the world on their computer."""
    host = Server(app.content, load_start_map(app), name="Host's world")
    guest_session = ClientSession(host.connect_local(), app.content, "Guest")
    host.step()
    guest_session.poll()
    guest = PlayScene(app, guest_session)
    settings = SettingsScene(app, back=guest, in_game=True)
    ids = [b.id for b in settings.buttons]
    assert "copy" in ids
    assert "discard" not in ids
    # Leaving does not save anything for a guest, and says so.
    leave = footer_button(settings, "menu")
    assert leave.label == "Leave Server"
    settings.focus.index = None
    center = leave.rect.center
    monkeypatch.setattr(
        type(app.window), "mouse_pos", property(lambda _: center)
    )
    assert settings._hint() == "Leaves the server and goes to the main menu."  # ruff: ignore[private-member-access]
    # The game goes on behind the menu, which the Resume hint says.
    back = footer_button(settings, "back")
    center = back.rect.center
    assert "does not pause" in settings._hint()  # ruff: ignore[private-member-access]
    settings.on_event(click(footer_button(settings, "copy").rect.center))
    assert "Host's world" in settings.message

    saved = next(w for w in list_worlds(app.worlds_dir) if "Host" in w.name)
    world = load_world(saved.path, app.content)
    assert len(world.tilemap) == len(host.game.tilemap)
    # Kept under the name the player plays single player games with.
    assert app.settings.player_name in world.inventories
    guest.leave()
    host.close()


MIN_HINT_CONTRAST = 16
PANELS_WITH_CHEST = 4
"""Inventory, crafting, armor and an open chest; survival has no trash
slot."""
"""Colour spread above which a slot shows more than its flat fill."""


def slot_contrast(pixels: np.ndarray, rect: Rect) -> int:
    """How much the middle of a slot varies; little for an empty, plain one.

    Returns:
        int: Greatest spread of any colour channel.

    """
    inset = rect.w / 4
    middle = pixels[
        int(rect.y + inset) : int(rect.bottom - inset),
        int(rect.x + inset) : int(rect.right - inset),
    ]
    return int(np.ptp(middle.reshape(-1, 3).astype(int), axis=0).max())


def test_empty_special_slots_show_a_silhouette(app: App) -> None:
    """Empty armor slots and the crafting result hint at what goes there."""
    play = PlayScene.singleplayer(app)
    play.inventory_open = True
    pixels = draw(app, play)
    plain = slot_contrast(pixels, play.inventory_layout.slot_rect(20))
    assert plain < MIN_HINT_CONTRAST
    for index in range(len(ARMOR_PARTS)):
        rect = play.armor_layout.slot_rect(index)
        assert slot_contrast(pixels, rect) > MIN_HINT_CONTRAST, ARMOR_PARTS[
            index
        ]
    result = play.crafting_layout.result_rect
    assert slot_contrast(pixels, result) > MIN_HINT_CONTRAST
    play.leave()


def test_hovered_items_show_a_tooltip(app: App) -> None:
    """In the open inventory, hovering an item describes it."""
    play = PlayScene.singleplayer(app)
    play.inventory_open = True
    slot = play.inventory_layout.slot_rect(0).center
    empty = play.inventory_layout.slot_rect(20).center
    assert play.hovered_stack(slot) is not None
    assert play.hovered_stack(empty) is None
    play.inventory_open = False
    assert play.hovered_stack(slot) is None
    play.leave()


def test_crafting_in_the_open_inventory(app: App) -> None:
    """Clicking a log into the grid and taking the result gives planks."""
    play = PlayScene.singleplayer(app)
    play.inventory_open = True
    server = play.server
    assert server is not None
    inventory = server.game.players[play.world.local_id].inventory
    inventory.cursor = ItemStack(app.content.items["oak_log"], 1)
    layout = play.crafting_layout
    for rect in (layout.slot_rect(3), layout.result_rect):
        for action in (keys.PRESS, keys.RELEASE):
            play.on_event(
                MouseButtonEvent(
                    keys.MOUSE_BUTTON_LEFT, action, 0, rect.center
                )
            )
        play.tick()
        play.render()
    cursor = play.world.inventory.cursor
    assert cursor is not None
    assert (cursor.item.name, cursor.amount) == ("oak_planks", 4)
    play.leave()


def creative_play(app: App) -> PlayScene:
    """Start a creative game on the default map.

    Returns:
        PlayScene: The scene, its trash slots laid out.

    """
    app.options = replace(app.options, game_mode=GameMode.CREATIVE)
    try:
        play = PlayScene.singleplayer(app)
    finally:
        app.options = replace(app.options, game_mode=GameMode.SURVIVAL)
    for _ in range(WARMUP_TICKS):
        play.tick()
    assert play.world.mode is GameMode.CREATIVE
    return play


def trash_click(play: PlayScene, rect: Rect) -> None:
    """Click the middle of a rectangle the way a player does, and wait."""
    for action in (keys.PRESS, keys.RELEASE):
        play.on_event(
            MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, action, 0, rect.center)
        )
    for _ in range(4):
        play.tick()
    play.render()


def test_the_trash_slot_shows_a_bin_and_destroys_what_is_dropped(
    app: App,
) -> None:
    """The slot next to the inventory hints at a bin; a click destroys."""
    play = creative_play(app)
    play.inventory_open = True
    pixels = draw(app, play)
    main = play.trash.main
    assert main is not None
    rect = main.slot_rect(0)
    assert slot_contrast(pixels, rect) > MIN_HINT_CONTRAST
    others = [
        play.inventory_layout.bounds(hotbar_only=False),
        play.crafting_layout.bounds(),
        play.armor_layout.bounds(hotbar_only=False),
        *(b.rect for b in play.buttons),
    ]
    assert not any(rect.collides(other) for other in others)
    assert play.trash.at(rect.center)
    server = play.server
    assert server is not None
    inventory = server.game.players[play.world.local_id].inventory
    inventory.cursor = ItemStack(app.content.items["oak_log"], 5)
    play.tick()
    assert play.world.inventory.cursor is not None
    app.audio.played.clear()
    trash_click(play, rect)
    assert "crumple" in app.audio.played
    assert play.world.inventory.cursor is None
    assert inventory.cursor is None
    assert not any(
        s is not None and s.item.name == "oak_log" for s in inventory
    )
    play.leave()


def test_the_trash_slot_is_not_in_the_closed_inventory(app: App) -> None:
    """With the inventory shut, a click there is not a click on the slot."""
    play = creative_play(app)
    play.inventory_open = False
    main = play.trash.main
    assert main is not None
    server = play.server
    assert server is not None
    inventory = server.game.players[play.world.local_id].inventory
    inventory.cursor = ItemStack(app.content.items["oak_log"], 5)
    play.tick()
    trash_click(play, main.slot_rect(0))
    assert inventory.cursor is not None
    play.leave()


def test_survival_has_no_trash_slot(app: App) -> None:
    """Not drawn, not clicked: the stack stays where the slot would be."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    play.inventory_open = True
    assert play.world.mode is GameMode.SURVIVAL
    assert play.trash.main is None
    assert play.trash.layouts == []
    armor = play.armor_layout
    last = armor.slot_rect(armor.slot_count - 1)
    step = armor.slot_size + armor.padding + play.inventory_layout.padding
    below = Rect(last.x, last.y + step, last.w, last.h)
    assert not play.trash.at(below.center)
    server = play.server
    assert server is not None
    inventory = server.game.players[play.world.local_id].inventory
    inventory.cursor = ItemStack(app.content.items["oak_log"], 5)
    play.tick()
    app.audio.played.clear()
    trash_click(play, below)
    # Outside every panel a click throws the stack out; it is never trashed
    assert "crumple" not in app.audio.played
    assert inventory.cursor is None or inventory.cursor.item.name == "oak_log"
    assert draw(app, play).any()
    play.leave()


def test_an_open_trash_can_has_one_slot_that_empties_itself(app: App) -> None:
    """Right clicking a can shows one slot; whatever goes in is gone."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    server = play.server
    assert server is not None
    player = play.player
    assert player is not None
    size = play.tile_size
    tile = (
        int(player.body.center[0] // size) + 1,
        int((player.body.y + player.body.h) // size) - 1,
    )
    server.game.tilemap.set(*tile, app.content.blocks.id_of("trash_can"))
    play.inventory_open = True
    play.session.open_chest(*tile)
    for _ in range(4):
        play.tick()
    play.render()
    chest = play.world.chest
    assert chest is not None
    assert len(chest) == 1
    inventory = server.game.players[play.world.local_id].inventory
    inventory.cursor = ItemStack(app.content.items["oak_log"], 5)
    play.tick()
    app.audio.played.clear()
    trash_click(play, play.chest_layout.slot_rect(0))
    assert "crumple" in app.audio.played
    assert play.world.inventory.cursor is None
    assert play.world.chest is not None
    assert play.world.chest[0] is None
    play.leave()


@pytest.mark.parametrize(
    ("button", "placed", "kept"),
    [(keys.MOUSE_BUTTON_LEFT, 3, 1), (keys.MOUSE_BUTTON_RIGHT, 1, 7)],
)
def test_dragging_spreads_the_cursor_stack(
    app: App, button: int, placed: int, kept: int
) -> None:
    """Dragging shares a stack evenly, or places one each with the right."""
    play = PlayScene.singleplayer(app)
    play.inventory_open = True
    server = play.server
    assert server is not None
    inventory = server.game.players[play.world.local_id].inventory
    inventory.cursor = ItemStack(app.content.items["dirt_block"], 10)
    play.tick()
    layout = play.inventory_layout
    spots = [
        layout.slot_rect(20).center,
        play.crafting_layout.slot_rect(0).center,
        layout.slot_rect(21).center,
    ]
    play.on_event(MouseButtonEvent(button, keys.PRESS, 0, spots[0]))
    for spot in spots[1:]:
        play.on_event(MouseMoveEvent(spot))
    play.render()  # Previews the result before it happens.
    assert inventory[20] is None
    play.on_event(MouseButtonEvent(button, keys.RELEASE, 0, spots[-1]))
    play.tick()
    world = play.world.inventory
    filled = [world[20], world.crafting[0], world[21]]
    assert [s and s.amount for s in filled] == [placed] * 3
    assert world.cursor is not None
    assert world.cursor.amount == kept
    play.leave()


def test_double_click_gathers_and_shift_click_stows(app: App) -> None:
    """Two quick clicks collect an item; shift empties grid and result."""
    play = PlayScene.singleplayer(app)
    play.inventory_open = True
    server = play.server
    assert server is not None
    inventory = server.game.players[play.world.local_id].inventory
    log = app.content.items["oak_log"]
    for slot, amount in ((20, 2), (30, 3)):
        inventory.slots[slot] = ItemStack(log, amount)
    inventory.crafting[1] = ItemStack(app.content.items["stick"], 2)
    play.tick()

    def click(pos: tuple[float, float], mods: int = 0) -> None:
        for action in (keys.PRESS, keys.RELEASE):
            play.on_event(
                MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, action, mods, pos)
            )
        play.tick()

    spot = play.inventory_layout.slot_rect(20).center
    click(spot)
    click(spot)
    world = play.world.inventory
    assert world.cursor is None
    assert [s and s.amount for s in (world[20], world[30])] == [5, None]

    click(play.crafting_layout.slot_rect(1).center, keys.MOD_SHIFT)
    assert play.world.inventory.crafting[1] is None
    inventory.crafting[0] = ItemStack(log, 3)
    play.tick()
    click(play.crafting_layout.result_rect.center, keys.MOD_SHIFT)
    world = play.world.inventory
    assert world.crafting[0] is None
    assert world.cursor is None
    planks = [s.amount for s in world if s and s.item.name == "oak_planks"]
    assert planks == [12]
    play.leave()


def test_the_grid_grows_beside_a_bench(app: App) -> None:
    """Near a bench the open inventory shows a 3x3 grid, but no note."""
    play = PlayScene.singleplayer(app)
    play.inventory_open = True
    play.tick()
    play.render()
    small = read_pixels(app)
    server = play.server
    assert server is not None
    body = server.game.players[play.world.local_id].body
    size = app.content.game.tile_size
    tile = (int(body.center[0] // size) + 1, int(body.center[1] // size))
    bench = app.content.blocks.id_of("crafting_bench")
    server.game.tilemap.set(*tile, bench)
    play.tick()
    name = app.content.items["crafting_bench"].spec.name
    with patch.object(app.text, "draw", wraps=app.text.draw) as text:
        play.render()
    assert all(name not in str(call.args) for call in text.call_args_list)
    assert play.world.inventory.crafting_side == MAX_CRAFTING_SIDE
    layout = play.crafting_layout
    x, y = (round(v) for v in layout.slot_rect(8).center)
    assert not np.array_equal(read_pixels(app)[y, x], small[y, x])
    play.leave()


def test_hosts_name_themselves(app: App) -> None:
    """The singleplayer screen asks for a name; the world follows it."""
    default = Settings().player_name
    app.update_settings(player_name=default)
    worlds = WorldsScene(app, back=MainMenu(app))
    # While the name is the default, typing goes to the name first.
    assert worlds.focused is worlds.player_name
    for _ in default:
        worlds.on_event(press(keys.KEY_BACKSPACE))
    worlds.new_world()
    assert worlds.message == "Type your name first"
    for char in "Ann":
        worlds.on_event(CharEvent(char))
    worlds.on_event(press(keys.KEY_ENTER))
    new_world = app.pending_scene
    assert isinstance(new_world, NewWorldScene)
    assert new_world.world_name.text.startswith("Ann's world")
    new_world.on_event(press(keys.KEY_ENTER))
    play = started(app)
    assert isinstance(play, PlayScene)
    assert app.settings.player_name == "Ann"
    assert play.player is not None
    assert play.player.name == "Ann"

    # Ann keeps her inventory after renaming herself.
    assert play.server is not None
    ann = play.server.game.players[play.world.local_id]
    ann.inventory.slots[9] = ItemStack(app.content.items["oak_log"], 5)
    play.leave()
    app.update_settings(player_name="Anna")
    saved = next(
        w for w in list_worlds(app.worlds_dir) if w.name.startswith("Ann's")
    )
    again = WorldsScene(app, back=MainMenu(app))
    again.play(saved)
    renamed = started(app)
    assert isinstance(renamed, PlayScene)
    renamed.tick()
    stack = renamed.world.inventory[9]
    assert stack is not None
    assert stack.item.name == "oak_log"
    renamed.leave()
    app.update_settings(player_name=default)


def test_steam_name_is_the_player_name(app: App) -> None:
    """With Steam the name fields are locked and settings keep its name."""
    default = Settings().player_name
    app.steam_name = "Gabe"
    try:
        app.update_settings(player_name="Someone")
        assert app.settings.player_name == "Gabe"
        worlds = WorldsScene(app, back=MainMenu(app))
        joining = MultiplayerScene(app, back=MainMenu(app))
        for field in (worlds.player_name, joining.name):
            assert field.locked
            assert field.text == "Gabe"
            assert STEAM_NAME_NOTE in field.label
        worlds.on_event(press(keys.KEY_BACKSPACE))
        worlds.on_event(CharEvent("x"))
        assert worlds.player_name.text == "Gabe"
        settings = SettingsScene(
            app, back=MainMenu(app), page=Page.MULTIPLAYER
        )
        click_value(settings, Option.PLAYER_NAME)
        assert STEAM_NAME_NOTE in settings.message
        assert settings.editing is None
    finally:
        app.steam_name = None
        app.update_settings(player_name=default)
    assert not WorldsScene(app, back=MainMenu(app)).player_name.locked


def test_cursor_can_be_the_system_pointer(app: App) -> None:
    """The Cursor option switches to the OS pointer, even when colored."""
    settings = SettingsScene(app, back=MainMenu(app), page=Page.INTERFACE)
    click_value(settings, Option.CURSOR)
    assert app.settings.cursor is CursorStyle.SYSTEM
    assert app.window.cursor.visible
    app.update_settings(cursor_color=(255, 0, 0))
    assert app.window.cursor.visible
    assert not cursor_pixels(app).any()

    click_value(settings, Option.CURSOR)
    assert app.settings.cursor is CursorStyle.GAME
    assert not app.window.cursor.visible  # Colored: the game draws it.
    app.update_settings(cursor_color=None)
    assert app.window.cursor.visible


def test_font_can_be_chosen(app: App) -> None:
    """The Font option switches every text to another font right away."""
    settings = SettingsScene(app, back=MainMenu(app), page=Page.INTERFACE)
    first = app.settings.font
    pixel_width = app.text.measure("Settings", 16)[0]
    click_value(settings, Option.FONT)
    assert app.settings.font != first
    assert app.text.measure("Settings", 16)[0] != pixel_width
    assert draw(app, settings).any()
    saved = json.loads(app.settings_file.read_text(encoding="utf-8"))
    assert saved["font"] == app.settings.font
    for _ in app.ui.font_names[1:]:
        click_value(settings, Option.FONT)
    assert app.settings.font == first


def test_chat_in_the_game(app: App) -> None:
    """Chat opens with its key, goes through the server and is drawn."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    play.on_event(KeyEvent(keys.KEY_T, keys.PRESS, 0))
    assert play.chat.open
    # The "t" typed by the opening key is not part of the message.
    play.on_event(CharEvent("t"))
    for char in "hello":
        play.on_event(CharEvent(char))
    play.on_event(KeyEvent(keys.KEY_ENTER, keys.PRESS, 0))
    assert not play.chat.open
    for _ in range(3):
        play.tick()
    texts = [e.message.text for e in play.chat.entries]
    assert "hello" in texts
    assert draw(app, play).std() > 0
    play.on_event(KeyEvent(keys.KEY_T, keys.PRESS, 0))
    assert draw(app, play).std() > 0
    play.on_event(KeyEvent(keys.KEY_ESCAPE, keys.PRESS, 0))
    assert not play.chat.open
    play.leave()


def test_the_chat_log_from_before_joining_does_not_pop_up(app: App) -> None:
    """Old lines stay in the history but are neither shown nor beeped at."""
    play = PlayScene.singleplayer(app)
    play.session.chat.clear()
    play.chat.entries.clear()
    play._catching_up = True  # ruff: ignore[private-member-access]
    play._chat_seen = play.session.chat_count  # ruff: ignore[private-member-access]
    me = play.player_name
    old = [
        ChatMessage(kind=ChatKind.JOIN, sender=me),
        ChatMessage(kind=ChatKind.JOIN, sender="Bo"),
        ChatMessage(sender="Bo", text="hi"),
        ChatMessage(kind=ChatKind.JOIN, sender=me),
        ChatMessage(kind=ChatKind.SYSTEM, text="Welcome"),
    ]
    play.session.chat.extend(old)
    play.session.chat_count += len(old)
    play._take_chat()  # ruff: ignore[private-member-access]
    assert not play._catching_up  # ruff: ignore[private-member-access]
    assert play._chat_sounded == play.session.chat_count  # ruff: ignore[private-member-access]
    assert len(play.chat.entries) == len(old)
    assert [e.message.text for e in play.chat.entries][-1] == "Welcome"
    ticks = [e.tick for e in play.chat.entries]
    assert all(t < play.ticks - 1000 for t in ticks[:3])
    assert all(t == play.ticks for t in ticks[3:])
    play.leave()


def test_slash_opens_chat_with_a_suggestion_popup(app: App) -> None:
    """Typing / opens the chat prefilled, listing the commands to pick."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    before = draw(app, play)
    play.on_event(CharEvent("/"))
    assert play.chat.open
    assert play.chat.text == "/"
    assert "help" in play.chat.suggest.options()
    assert (draw(app, play) != before).any()
    play.on_event(KeyEvent(keys.KEY_DOWN, keys.PRESS, 0))
    assert play.chat.suggest.choice == 1
    assert (draw(app, play) != before).any()
    play.leave()


def test_chat_opens_over_the_open_inventory(app: App) -> None:
    """T and / open chat with the inventory open; it stays open."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    for key, char, text in ((keys.KEY_T, "t", ""), (keys.KEY_SLASH, "/", "/")):
        play.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
        assert play.inventory_open
        play.on_event(KeyEvent(key, keys.PRESS, 0))
        play.on_event(CharEvent(char))
        assert play.chat.open
        assert play.chat.text == text
        assert play.inventory_open
        # A letter no command starts with, so Esc closes the chat at once
        # instead of first closing a list of suggestions.
        play.on_event(KeyEvent(keys.KEY_Z, keys.PRESS, 0))
        play.on_event(CharEvent("z"))
        assert play.inventory_open
        assert play.chat.text == text + "z"
        play.on_event(KeyEvent(keys.KEY_ESCAPE, keys.PRESS, 0))
        assert not play.chat.open
        assert play.inventory_open
        play.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
        assert not play.inventory_open
    play.leave()


def test_arrow_in_flight_has_its_own_horizontal_sprite(app: App) -> None:
    """The diagonal inventory icon is not what flies: a shot uses its own."""
    shot = app.assets.shots["arrow"]
    icon = app.assets.items["arrow"]
    assert shot.uv != icon.uv


def test_crafting_arrow_is_whole_ui_pixels(app: App) -> None:
    """The arrow is the art scaled by an integer UI pixel, never smoothed."""
    play = PlayScene.singleplayer(app)
    play.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
    arrow = app.assets.arrow
    rect = play._arrow_rect().inflated(-4)  # ruff: ignore[private-member-access]
    cell = max(1, round(app.batch.ui_pixel))
    assert rect.w == arrow.width * cell
    assert rect.h == arrow.height * cell
    assert rect.x == round(rect.x)
    assert rect.y == round(rect.y)
    play.leave()


def test_recipe_book_opens_from_the_crafting_arrow(app: App) -> None:
    """Clicking the arrow shows the book, clear of everything else."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    play.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
    assert play.inventory_open
    assert not any(b.id == "recipes" for b in play.buttons)
    closed = draw(app, play)
    pos = play._arrow_rect().center  # ruff: ignore[private-member-access]
    play.on_event(MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, pos))
    assert play.book.open
    assert play.book.usable
    book = play.book.rect
    for other in play._occupied() + [  # ruff: ignore[private-member-access]
        button.rect for button in play.buttons
    ]:
        assert not book.collides(other)
    opened = draw(app, play)
    assert (opened != closed).any()
    play.on_event(MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, pos))
    assert not play.book.open
    play.leave()


def test_an_ingredient_in_the_details_is_described(app: App) -> None:
    """The icon names its item, and says what else would do."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    play.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
    book = play.book
    book.open = True
    assert book.usable
    book.know({item.name for item in app.content.items})
    index = next(
        i
        for i in book.shown
        if any(len(n.choices) > 1 for n in book.entries[i].needs)
    )
    book.pointed = index
    entry = book.entries[index]
    rects = book._need_rects(entry)  # ruff: ignore[private-member-access]
    assert rects
    for need, rect in zip(entry.needs, rects, strict=False):
        mouse = rect.center
        stack = play.hovered_stack(mouse)
        assert stack is not None
        assert stack.item is need.choices[0]
        assert play.hovered_slot_rect(mouse) == rect
        said = play._alternatives(mouse)  # ruff: ignore[private-member-access]
        assert bool(said) is (len(need.choices) > 1)
        for line, other in zip(said, need.choices[1:], strict=False):
            assert tr(other.spec.name) in line.text
    assert not play._alternatives(  # ruff: ignore[private-member-access]
        play.inventory_layout.slot_rect(0).center
    )
    play.leave()


def test_recipe_book_title_lights_up_under_the_mouse(app: App) -> None:
    """The title that filters by station is underlined when pointed at."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    play.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
    play.book.open = True
    book = play.book
    assert book.usable
    on_title = (book.rect.x + 8.0, book.rect.y + 8.0)
    assert book.on_title(on_title)
    assert not book.on_title((0.0, 0.0))

    def frame(mouse: tuple[float, float]) -> np.ndarray:
        """Draw the book with the mouse at a place.

        Returns:
            np.ndarray: The rendered pixels.

        """
        app.clear((0, 0, 0))
        app.batch.begin(app.screen)
        book.draw(app.batch, play.hud, play.world.inventory, mouse)
        app.batch.flush()
        return read_pixels(app)

    assert (frame(on_title) != frame((0.0, 0.0))).any()
    play.leave()


@pytest.mark.parametrize("scale", ["100%", "largest"])
@pytest.mark.parametrize("window", [(1280, 720), (1920, 1080)])
def test_recipe_book_fits_beside_the_inventory(
    app: App, window: tuple[int, int], scale: str
) -> None:
    """The book is a grid beside the slots, as tall as they are.

    It covers none of the inventory, crafting, armor, trash, button or
    right column, and a click on a recipe lays it out in the grid.
    """
    full, pixel = app.screen, app.batch.ui_pixel
    try:
        app.screen = window
        app.batch.ui_pixel = (
            GUI_PIXELS_AT_ONE if scale == "100%" else max(app.gui_pixels())
        )
        play = PlayScene.singleplayer(app)
        for _ in range(WARMUP_TICKS):
            play.tick()
        server = play.server
        assert server is not None
        me = server.game.players[next(iter(server.game.players))]
        me.inventory.slots[5] = ItemStack(app.content.items["oak_log"], 4)
        play.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
        pos = play._arrow_rect().center  # ruff: ignore[private-member-access]
        play.on_event(
            MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, pos)
        )
        play.tick()
        book = play.book
        assert book.open
        assert book.usable
        rect = book.rect
        assert rect.x >= 0
        assert rect.y >= 0
        assert rect.right <= window[0]
        assert rect.bottom <= window[1]
        taken = play._occupied()  # ruff: ignore[private-member-access]
        others = [
            *taken,
            *(button.rect for button in play.buttons),
            play._defense_rect(),  # ruff: ignore[private-member-access]
            play._column_reserve(),  # ruff: ignore[private-member-access]
        ]
        for other in others:
            assert not rect.collides(other), (rect, other)
        inventory = play.inventory_layout.bounds(hotbar_only=False)
        assert rect.x > inventory.right
        assert rect.y == inventory.y
        assert rect.bottom <= max(other.bottom for other in taken)
        planks = book.order.index(0)
        grid = book.grid
        assert grid is not None
        book.scroll_by(planks // grid.columns - book.scroll)
        cell = book.entry_rect(0)
        assert cell is not None
        assert book.entry_at(cell.center) == 0
        play.on_event(
            MouseButtonEvent(
                keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, cell.center
            )
        )
        for _ in range(4):
            play.tick()
        crafting = play.world.inventory.crafting
        assert any(
            stack is not None and stack.item.name == "oak_log"
            for stack in crafting
        )
        assert draw(app, play).any()
        play.leave(save=False)
    finally:
        app.screen, app.batch.ui_pixel = full, pixel


@pytest.mark.parametrize("chest_block", ["chest", "large_chest"])
def test_recipe_book_moves_aside_for_a_chest(
    app: App, chest_block: str
) -> None:
    """Opening a chest with the book open leaves no panels overlapping."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    server = play.server
    assert server is not None
    player = play.player
    assert player is not None
    play.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
    pos = play._arrow_rect().center  # ruff: ignore[private-member-access]
    play.on_event(MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, pos))
    play.tick()
    assert play.book.open
    size = play.tile_size
    tile = (
        int(player.body.center[0] // size) + 1,
        int((player.body.y + player.body.h) // size) - 1,
    )
    server.game.tilemap.set(*tile, app.content.blocks.id_of(chest_block))
    play.session.open_chest(*tile)
    for _ in range(4):
        play.tick()
    play.render()
    assert play.world.chest is not None
    taken = play._occupied()  # ruff: ignore[private-member-access]
    assert len(taken) == PANELS_WITH_CHEST
    panels = [*taken, play.book.rect, *(b.rect for b in play.buttons)]
    for i, first in enumerate(panels):
        for second in panels[i + 1 :]:
            assert not first.collides(second), (first, second)
    play.leave()


def test_open_inventory_only_uses_the_held_item_on_the_world(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Clicks on the inventory panel do not use the held item.

    They must not eat food or place blocks, but clicks on the world outside
    it still do.
    """
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    binds = app.keybinds[Context.GAME]
    monkeypatch.setattr(type(binds), "is_held", lambda *_a, **_k: True)
    assert play._input().use  # ruff: ignore[private-member-access]
    play.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
    assert play.inventory_open
    monkeypatch.setattr(play, "_over_gui", lambda _pos: True)
    on_panel = play._input()  # ruff: ignore[private-member-access]
    assert not on_panel.use
    assert not on_panel.place
    monkeypatch.setattr(play, "_over_gui", lambda _pos: False)
    on_world = play._input()  # ruff: ignore[private-member-access]
    assert on_world.use
    assert on_world.place
    play.leave()


def test_furnace_screen_shows_fuel_and_progress(app: App) -> None:
    """An open furnace is framed, laid out as a flame and arrow, and live."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    server = play.server
    assert server is not None
    player = play.player
    assert player is not None
    play.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
    size = play.tile_size
    tile = (
        int(player.body.center[0] // size) + 1,
        int((player.body.y + player.body.h) // size) - 1,
    )
    server.game.tilemap.set(*tile, app.content.blocks.id_of("furnace"))
    play.session.open_chest(*tile)
    for _ in range(4):
        play.tick()
    assert play.world.chest is not None
    items = app.content.items
    slots = server.game.chests[tile]
    slots.slots[0] = ItemStack(items["iron_ore"], 5)
    slots.slots[1] = ItemStack(items["oak_planks"], 3)
    idle = draw(app, play)
    for _ in range(40):
        play.tick()
    fuel, progress = play.world.furnace
    assert fuel > 0
    assert progress > 0
    assert (draw(app, play) != idle).any()
    layout = play.chest_layout
    ore, burn, out = (layout.slot_rect(i) for i in range(3))
    assert burn.y > ore.bottom  # fuel sits below the ore
    assert out.x > ore.right  # and the result is at the far end
    area = play._chest_area()  # ruff: ignore[private-member-access]
    assert area.contains_point(*out.center)
    assert not area.collides(play.inventory_layout.bounds(hotbar_only=False))
    play.leave()


@pytest.mark.parametrize("language", ["en", "hu"])
def test_furnace_labels_keep_apart_in_every_language(
    app: App, language: str
) -> None:
    """The result's name never runs into the fuel's, or out of the frame."""
    app.update_settings(language=language)
    try:
        play = PlayScene.singleplayer(app)
        for _ in range(WARMUP_TICKS):
            play.tick()
        server = play.server
        player = play.player
        assert server is not None
        assert player is not None
        play.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
        size = play.tile_size
        tile = (
            int(player.body.center[0] // size) + 1,
            int((player.body.y + player.body.h) // size) - 1,
        )
        server.game.tilemap.set(*tile, app.content.blocks.id_of("furnace"))
        play.session.open_chest(*tile)
        for _ in range(4):
            play.tick()
        layout = play.chest_layout
        area = play._chest_area()  # ruff: ignore[private-member-access]
        fuel_end = play._fuel_label_end(layout)  # ruff: ignore[private-member-access]
        font = app.ui.font(FURNACE_LABEL_SIZE)
        result = app.text.measure(tr("Result"), font)[0]
        margin = app.ui.px(FURNACE_LABEL_MARGIN)
        # The result's name starts after the fuel's and ends inside the frame.
        assert fuel_end + 2 * margin + result <= area.right - margin
        draw(app, play)
        play.leave()
    finally:
        app.update_settings(language="en")


@pytest.mark.parametrize("language", ["en", "hu"])
def test_the_corner_settings_button_shows_its_whole_name(
    app: App, language: str
) -> None:
    """The in-game settings button is as wide as its label needs."""
    app.update_settings(language=language)
    try:
        play = PlayScene.singleplayer(app)
        play.layout()
        (button,) = play.buttons
        assert button.shown_label(app.text, app.ui) == button.label
        assert button.rect.right <= app.screen[0]
        play.leave()
    finally:
        app.update_settings(language="en")


def test_furnace_arrow_opens_its_own_recipes(app: App) -> None:
    """Clicking the furnace arrow lists smelting recipes; a click fills ore."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    server = play.server
    assert server is not None
    player = play.player
    assert player is not None
    play.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
    size = play.tile_size
    tile = (
        int(player.body.center[0] // size) + 1,
        int((player.body.y + player.body.h) // size) - 1,
    )
    server.game.tilemap.set(*tile, app.content.blocks.id_of("furnace"))
    play.session.open_chest(*tile)
    for _ in range(4):
        play.tick()
    items = app.content.items
    me = server.game.players[next(iter(server.game.players))]
    me.inventory.slots[5] = ItemStack(items["tin_ore"], 9)
    # The server looks over what a player carries now and then.
    for _ in range(ACHIEVEMENT_EVERY + 1):
        play.tick()
    play.render()
    area = play._furnace_arrow_rect()  # ruff: ignore[private-member-access]
    assert area is not None
    # The unlabeled arrow says what it opens when the mouse rests on it.
    assert (play.arrow_tooltip(area.center) or ([], area))[0][
        0
    ].text == "Smelting recipes"
    assert play.arrow_tooltip((0.0, 0.0)) is None
    click = MouseButtonEvent(
        keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, area.center
    )
    play.on_event(click)
    play.render()
    assert play.furnace_book.open
    assert not play.book.open
    assert play.furnace_book.usable
    taken = [*play._occupied(), *(b.rect for b in play.buttons)]  # ruff: ignore[private-member-access]
    assert not any(play.furnace_book.rect.collides(r) for r in taken)
    book = play.furnace_book
    # Only recipes of items the player has held are listed.
    row = next(
        i
        for i, n in enumerate(book.shown)
        if book.entries[n].needs[0].choices[0].name == "tin_ore"
    )
    assert book.grid is not None
    book.scroll_by(row // book.grid.columns - book.scroll)
    rect = book.entry_rect(book.shown[row])
    assert rect is not None
    pos = rect.center
    play.on_event(MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, pos))
    for _ in range(4):
        play.tick()
    ore = server.game.chests[tile].slots[0]
    assert ore is not None
    assert ore.item.name == "tin_ore"
    play.on_event(click)
    assert not play.furnace_book.open
    play.leave()


def test_chest_opens_from_a_click_and_stores_items(app: App) -> None:
    """Right clicking a chest opens it beside the inventory; slots work."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    server = play.server
    assert server is not None
    player = play.player
    assert player is not None
    size = play.tile_size
    tile = (
        int(player.body.center[0] // size) + 1,
        int((player.body.y + player.body.h) // size) - 1,
    )
    server.game.tilemap.set(*tile, app.content.blocks.id_of("chest"))
    for _ in range(3):
        play.tick()
    center = (
        (tile[0] + 0.5) * size,
        (tile[1] + 0.5) * size,
    )
    left, top = play.camera.top_left(app.screen)
    pos = (
        (center[0] - left) * play.camera.zoom,
        (center[1] - top) * play.camera.zoom,
    )
    play.on_event(
        MouseButtonEvent(keys.MOUSE_BUTTON_RIGHT, keys.PRESS, 0, pos)
    )
    for _ in range(3):
        play.tick()
    assert play.inventory_open
    assert play.world.chest is not None
    slot_pos = play.chest_layout.slot_rect(0).center
    # Pick up the first hotbar item, then put it into the chest.
    first = play.inventory_layout.slot_rect(0).center
    held = play.world.inventory[0]
    assert held is not None
    play.on_event(
        MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, first)
    )
    play.on_event(
        MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.RELEASE, 0, first)
    )
    for _ in range(3):
        play.tick()
    play.on_event(
        MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, slot_pos)
    )
    for _ in range(3):
        play.tick()
    stored = play.world.chest[0]
    assert stored is not None
    assert stored.item.name == held.item.name
    assert draw(app, play).std() > 0
    play.on_event(KeyEvent(keys.KEY_ESCAPE, keys.PRESS, 0))
    for _ in range(3):
        play.tick()
    assert play.world.chest is None
    play.leave()


def test_creatures_and_the_death_screen_draw(app: App) -> None:
    """A creature is drawn; dying shows the death screen, which fades."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    server = play.server
    assert server is not None
    player = play.player
    assert player is not None
    before = draw(app, play)
    kind = KINDS["slime"]
    mob = Mob(kind, (player.body.x + 80, player.body.y + player.body.h - 24))
    server.game.mobs[1] = mob
    play.tick()
    with_slime = draw(app, play)
    assert (with_slime != before).any()
    server.game.hurt_player(
        next(iter(server.game.players.values())), 99, "died"
    )
    for _ in range(3):
        play.tick()
    assert play.death_ticks > 0
    dimmed = draw(app, play)
    assert dimmed.astype(int).sum() < with_slime.astype(int).sum()
    for _ in range(play.death_ticks):
        play.tick()
    assert play.death_ticks == 0
    play.leave()


def test_dying_closes_the_open_inventory(app: App) -> None:
    """The death text is not drawn over the bag and its panels."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    play.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
    assert play.inventory_open
    server = play.server
    assert server is not None
    server.game.hurt_player(
        next(iter(server.game.players.values())), 99, "died"
    )
    for _ in range(3):
        play.tick()
    assert play.death_ticks > 0
    assert not play.inventory_open
    play.leave()


def test_a_variant_bursts_into_its_own_colours(app: App) -> None:
    """A black cow dies into black motes, a plain one into the plain ones."""
    plain = Death("cow", 0, 0, 32, 32)
    assert app.assets.palettes["cow_black"] != app.assets.palettes["cow"]
    assert fall_of(app.assets, plain).colors == app.assets.palettes["cow"]
    look = Look("cow", "cow_black", 0)
    black = fall_of(app.assets, plain, look)
    assert black.colors == app.assets.palettes["cow_black"]


@pytest.mark.parametrize("language", ["en", "hu"])
def test_the_death_message_fits_a_phone_sized_window(
    app: App, language: str
) -> None:
    """The line under "You died" wraps instead of running off the screen."""
    full = app.screen
    play = PlayScene.singleplayer(app)
    try:
        app.screen = (360, 640)
        set_language(language)
        width, _ = play._death_size()  # ruff: ignore[private-member-access]
        assert width <= app.screen[0]
    finally:
        app.screen = full
        set_language("en")
        play.leave()


def test_the_death_screen_comes_in_and_fades_out(app: App) -> None:
    """The red is faint on the first tick, full in between, gone at the end."""
    play = PlayScene.singleplayer(app)
    try:
        for _ in range(WARMUP_TICKS):
            play.tick()
        redness = []
        for ticks in (DEATH_TICKS, DEATH_TICKS // 2, 1):
            play.death_ticks = ticks
            pixels = draw(app, play).astype(float)
            redness.append(pixels[..., 0].mean() - pixels[..., 1].mean())
        first, middle, last = redness
        assert first < middle
        assert last < middle
    finally:
        play.leave()


def test_the_baron_and_its_puddles_draw(app: App) -> None:
    """The baron has a picture for every warning, and puddles are drawn."""
    for kind in ("slime_baron", "slime_baronet"):
        for action in ("idle", "jump", "fall", "wobble"):
            assert (kind, action) in app.assets.mobs
    assert ("slime_baron", "puff") in app.assets.mobs
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    server = play.server
    assert server is not None
    player = play.player
    assert player is not None
    before = draw(app, play)
    ground = player.body.y + player.body.h
    server.game.puddles.append(Puddle(player.body.center[0] + 60, ground))
    play.tick()
    with_puddle = draw(app, play)
    assert (with_puddle != before).any()
    boss = Mob(KINDS["slime_baron"], (player.body.x + 140, ground - 96))
    boss.act, boss.act_ticks = "puff", 100
    server.game.mobs[1] = boss
    play.tick()
    with_boss = draw(app, play)
    assert (with_boss != with_puddle).any()
    assert play.world.mobs[1].act == "puff"
    play.leave()


def test_night_sky_has_stars(app: App) -> None:
    """At midnight the sky is darker than at noon and holds bright dots."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    rate = app.content.game.tick_rate

    def at(day_phase: float) -> np.ndarray:
        play.world.clock = int(((day_phase - START) % 1) * DAY_SECONDS * rate)
        return draw(app, play)

    noon, midnight = at(0.5), at(0.0)
    assert midnight.astype(int).sum() < noon.astype(int).sum() / 2
    top = midnight[: app.screen[1] // 4].astype(int).sum(axis=2)
    assert (top > 400).any()  # ruff: ignore[magic-value-comparison]
    play.leave()


def test_torch_lifts_the_night(app: App) -> None:
    """At midnight the screen is brighter around a torch than far from it."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    rate = app.content.game.tick_rate
    play.world.clock = int(((0.0 - START) % 1) * DAY_SECONDS * rate)
    before = draw(app, play).astype(int).sum(axis=2)
    size = app.content.game.tile_size
    cx, cy = (int(v // size) for v in play.camera.center)
    tilemap = play.world.tilemap
    tilemap.set(cx + 2, cy + 2, tilemap.blocks.id_of("torch"))
    after = draw(app, play).astype(int).sum(axis=2)
    assert after.sum() > before.sum()
    play.leave()


def test_shift_click_moves_a_stack_and_armor_slots_click(app: App) -> None:
    """Shift click sends a hotbar stack down; a click wears armor."""
    play = PlayScene.singleplayer(app)
    play.inventory_open = True
    server = play.server
    assert server is not None
    inventory = server.game.players[play.world.local_id].inventory
    inventory.slots[0] = None
    inventory.slots[1] = ItemStack(app.content.items["stick"], 3)
    inventory.cursor = ItemStack(app.content.items["iron_helmet"])
    play.tick()

    def click(pos: tuple[float, float], mods: int = 0) -> None:
        for action in (keys.PRESS, keys.RELEASE):
            play.on_event(
                MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, action, mods, pos)
            )
        play.tick()

    click(play.armor_layout.slot_rect(0).center)
    assert play.world.inventory.armor[0] is not None
    assert play.world.inventory.cursor is None
    click(play.inventory_layout.slot_rect(1).center, keys.MOD_SHIFT)
    world = play.world.inventory
    assert world[1] is None
    assert any(s and s.item.name == "stick" for s in world.slots[10:])
    play.leave()


def test_taking_damage_flashes_the_screen(app: App) -> None:
    """Losing health starts a red flash that fades; joining hurt does not."""
    play = PlayScene.singleplayer(app)
    server = play.server
    assert server is not None
    inventory = server.game.players[play.world.local_id].inventory
    for _ in range(3):
        play.tick()
    assert play.hurt_ticks == 0
    inventory.vitals.health -= 3
    play.tick()
    play.tick()
    assert play.hurt_ticks > 0
    play.render()
    for _ in range(30):
        play.tick()
    assert play.hurt_ticks == 0
    play.leave()


def test_debug_lines_count_the_draw_calls_of_a_whole_frame(app: App) -> None:
    """F3 shows the last finished frame, not the part drawn so far."""
    play = PlayScene.singleplayer(app)
    before = app.frame_draw_calls
    try:
        app.frame_draw_calls = 7
        app.batch.draw_calls = 2
        assert play.debug_lines()[0].endswith("7 draw calls")
    finally:
        app.frame_draw_calls = before
        play.leave()


def test_debug_lines_show_the_time_of_day(app: App) -> None:
    """The F3 lines tell the time and day, and the creature count."""
    play = PlayScene.singleplayer(app)
    for _ in range(3):
        play.tick()
    lines = play.debug_lines()
    clock = next(line for line in lines if line.startswith("time "))
    assert ", day 1" in clock
    assert any(
        line.startswith("tile ") and ", chunk " in line for line in lines
    )
    assert any(line.endswith(("creature", "creatures")) for line in lines)
    assert any(line.startswith("ping ") for line in lines)
    # The test map is drawn by hand, not generated: it has no biomes.
    assert "biome unknown" in lines
    play.debug = True
    play.render()
    play.leave()


def test_debug_lines_count_one_player_in_the_singular(app: App) -> None:
    """F3 says `1 player`, not `1 players`."""
    play = PlayScene.singleplayer(app)
    for _ in range(3):
        play.tick()
    assert len(play.world.players) == 1
    assert any(line.endswith(": 1 player") for line in play.debug_lines())
    play.leave()


def test_debug_lines_sit_on_a_dark_plate(app: App) -> None:
    """F3 text sits on a dim plate, so a bright sky cannot wash it out."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    play.world.clock = 0  # morning of the first day: a bright sky
    before = draw(app, play).astype(int)
    play.debug = True
    after = draw(app, play).astype(int)
    plate = play.hud_plan().debug
    assert plate is not None
    # The strip between the text and the plate's edge holds no text.
    strip = (
        slice(int(plate.y) + DEBUG_PLATE, int(plate.y) + 2 * DEBUG_PLATE),
        slice(int(plate.right) - DEBUG_PLATE + 1, int(plate.right) - 1),
    )
    assert after[strip].mean() < before[strip].mean() * PLATE_DARKENS
    play.leave()


def test_the_player_list_names_the_host(app: App) -> None:
    """Holding the player list key shows who plays; the host is marked."""
    play = PlayScene.singleplayer(app)
    for _ in range(3):
        play.tick()
    player = play.player
    assert player is not None
    (row,) = play.player_list_lines()
    assert row.name == player.name
    assert row.host
    before = draw(app, play)
    play.draw_player_list(Rect(100, 200, 240, 120), 1)
    app.batch.flush()
    assert (read_pixels(app) != before).any()
    play.leave()


def test_the_player_list_counts_players_that_do_not_fit(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With room for three rows of five players, the last says `+3 more`."""
    play = PlayScene.singleplayer(app)
    for _ in range(3):
        play.tick()
    monkeypatch.setattr(
        play,
        "player_list_lines",
        lambda: [
            PlayerRow(f"P{n}", n == 0, "Forest", "1 ms") for n in range(5)
        ],
    )
    shown: list[str] = []
    draw_text = app.text.draw

    def spy(
        batch: object, text: str, *args: object, **kwargs: object
    ) -> object:
        shown.append(text)
        return draw_text(batch, text, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(app.text, "draw", spy)
    draw(app, play)
    shown.clear()
    play.draw_player_list(Rect(100, 200, 300, 200), 3)
    app.batch.flush()
    assert "+3 more" in shown
    assert "P2" not in shown
    shown.clear()
    play.draw_player_list(Rect(100, 200, 300, 200), 5)
    app.batch.flush()
    assert not any(text.startswith("+") for text in shown)
    play.leave()


def test_other_players_get_name_tags_with_typing_bubbles(app: App) -> None:
    """A friend's name floats over their head, with a bubble while typing."""
    host = Server(app.content, load_start_map(app), name="Tags")
    ann = ClientSession(host.connect_local(), app.content, "Ann")
    bob = ClientSession(host.connect_local(), app.content, "Bob")
    for _ in range(3):
        host.step()
        ann.poll()
        bob.poll()
    play = PlayScene(app, ann)
    friend = next(i for i, p in host.game.players.items() if p.name == "Bob")
    host.game.players[friend].vitals.health = HURT_HEALTH
    center = play.player.body.center if play.player else (0.0, 0.0)
    play.camera.center_x, play.camera.center_y = center
    plain = draw(app, play)
    bob.set_typing(typing=True)
    for _ in range(3):
        host.step()
        ann.poll()
    typing = draw(app, play)
    assert (plain != typing).any()
    play.leave()
    host.close()


def test_long_names_get_short_tags_and_close_players_stack(app: App) -> None:
    """A 24 letter name is cut to the tag width, tags are lifted apart."""
    from sch5n.client.name_tags import (  # ruff: ignore[import-outside-top-level]
        NAME_MAX_WIDTH,
        Look,
        Tag,
        layout_tag,
    )

    look = Look(1.0, 0)
    tag = Tag(
        "W" * 24, (255, 255, 255), 1.0, (100.0, 200.0), None, typing=True
    )
    plain = layout_tag(app.text, tag, look)
    assert plain.name.endswith("...")
    assert plain.width <= NAME_MAX_WIDTH + 2 * look.px(5)
    # The typing bubble rises over the tag.
    assert plain.reach_top < plain.top
    short = layout_tag(
        app.text,
        Tag("Bob", (1, 1, 1), 1.0, (0.0, 0.0), None, typing=False),
        look,
    )
    assert short.name == "Bob"
    assert short.reach_top == short.top


def test_a_tip_is_written_only_in_the_players_own_chat(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A tip lands in this player's chat box and goes nowhere else.

    Nothing about it is sent, the other player never gets it, and the
    world's chat log does not keep it.
    """
    world = tmp_path / "tips.world.json"
    host = Server(app.content, load_start_map(app), name="Tips")
    host.attach_chat_log(chat_log_path(world), world)
    ann = ClientSession(host.connect_local(), app.content, "Ann")
    bob = ClientSession(host.connect_local(), app.content, "Bob")
    sent: list[ClientMessage] = []
    send = ann.connection.send

    def spy(message: ClientMessage) -> None:
        sent.append(message)
        send(message)

    monkeypatch.setattr(ann.connection, "send", spy)
    for _ in range(3):
        host.step()
        ann.poll()
        bob.poll()
    before = app.settings
    app.update_settings(seen_hints=[], show_hints=True)
    try:
        play = PlayScene(app, ann)
        for _ in range(5):
            play.tick()
            host.step()
            bob.poll()
        tip = play.hints.text
        assert tip
        assert [
            e.message.text
            for e in play.chat.entries
            if e.message.kind is ChatKind.TIP
        ] == [tip]
        assert sent
        assert not any(isinstance(m, ChatSend) for m in sent)
        assert all(tip not in m.model_dump_json() for m in sent)
        for session in (ann, bob):
            assert all(m.kind is not ChatKind.TIP for m in session.chat)
            assert all(tip not in m.text for m in session.chat)
        assert all(m.kind is not ChatKind.TIP for m in host.chat_log)
        host.save(world)
        rows = read_recent(chat_log_path(world), 100)
        assert rows
        assert all(
            kind != ChatKind.TIP and tip not in text
            for _stamp, kind, _sender, text in rows
        )
        assert draw(app, play).any()
        play.leave()
    finally:
        app.update_settings(
            seen_hints=before.seen_hints, show_hints=before.show_hints
        )
        host.close()


def test_rain_veils_the_screen_but_not_under_a_roof(app: App) -> None:
    """In a shower the world is grayer; under a roof the rain stays out."""
    from sch5n.game.weather import rain_amount  # ruff: ignore[import-outside-top-level]

    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    rate = app.content.game.tick_rate
    day_ticks = DAY_SECONDS * rate
    wet = next(
        day * day_ticks + day_ticks // 3
        for day in range(1, 400)
        if rain_amount(day * day_ticks + day_ticks // 3, rate) > 0.99  # ruff: ignore[magic-value-comparison]
    )
    play.world.clock = wet - wet % 1  # noon-ish of a rainy day
    play.renderer.rain_cover = 1.0
    rainy = draw(app, play).astype(int).sum()
    play.world.clock = day_ticks // 3  # first day: dry
    dry = draw(app, play).astype(int).sum()
    assert rainy < dry
    play.leave()


@pytest.mark.parametrize("kind", ["cloudy", "rain", "storm", "fog", "snow"])
def test_every_weather_changes_the_picture(app: App, kind: str) -> None:
    """Each kind of weather draws something over a clear sky."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    play.world.weather = ""
    play.renderer.rain_cover = 1.0
    clear = draw(app, play).astype(int).sum()
    play.world.weather = kind
    play.renderer.rain_cover = 1.0
    other = draw(app, play).astype(int).sum()
    assert other != clear
    play.leave()


def test_alt_click_links_an_item_in_chat(app: App) -> None:
    """Alt+click links an item in chat, but only with the inventory open."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    server = play.server
    assert server is not None
    inventory = server.game.players[play.world.local_id].inventory
    inventory.slots[20] = ItemStack(app.content.items["oak_log"], 3)
    inventory.slots[21] = ItemStack(app.content.items["dirt_block"], 3)
    play.tick()
    play.render()
    alt = MouseButtonEvent(
        keys.MOUSE_BUTTON_LEFT,
        keys.PRESS,
        keys.MOD_ALT,
        play.inventory_layout.slot_rect(20).center,
    )
    play.on_event(alt)
    assert not play.chat.open  # the inventory is closed
    play.inventory_open = True
    play.render()
    play.on_event(alt)
    assert play.chat.open
    assert "{item:oak_log}" in play.chat.text
    play.on_event(
        MouseButtonEvent(
            keys.MOUSE_BUTTON_LEFT,
            keys.PRESS,
            0,
            play.inventory_layout.slot_rect(21).center,
        )
    )
    assert "{item:dirt_block}" in play.chat.text
    play.render()
    play.leave()


def test_the_favorite_heart_is_drawn_sharp(app: App) -> None:
    """A favorite world shows a heart of whole, square pixels."""
    import shutil  # ruff: ignore[import-outside-top-level]

    from sch5n.world.save import WorldInfo  # ruff: ignore[import-outside-top-level]

    worlds = WorldsScene(app, back=MainMenu(app))
    worlds.worlds = [
        WorldInfo("Heart", app.worlds_dir / "heart", 0.0, favorite=True)
    ]
    worlds.layout()
    button = worlds.world_buttons[0]
    shot = draw(app, worlds)
    x, y = (int(v) for v in button.rect.center)
    area = shot[y - 20 : y + 20, int(button.rect.x) : x]
    heart = (area[..., 0] > 200) & (area[..., 1] < 120)  # ruff: ignore[magic-value-comparison]
    assert heart.any()
    cell = max(2, round(app.batch.ui_pixel))
    xs = heart.nonzero()[1]
    assert (xs.max() - xs.min() + 1) % cell == 0
    shutil.rmtree(app.worlds_dir / "heart", ignore_errors=True)


def test_stripping_leaves_sounds_like_breaking_them(app: App) -> None:
    """A leafy log losing its leaves makes the break sound, like a leaf."""
    play = PlayScene.singleplayer(app)
    ids = app.content.blocks.id_of
    blocks = app.content.blocks
    assert tile_sound(blocks, ids("oak_leaf"), 0) == "break_grass"
    log_leaf = tile_sound(blocks, ids("oak_log_leaf"), ids("oak_log"))
    assert log_leaf == "break_grass"
    assert tile_sound(blocks, 0, ids("oak_log")) == "place_wood"
    assert tile_sound(blocks, ids("oak_log"), ids("oak_planks")) == "hit_wood"
    play.leave()


def test_slots_have_no_see_through_rows(app: App) -> None:
    """Slot fills, the crafting result included, are solid, with no gaps."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    play.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
    shot = draw(app, play)
    layout = play.crafting_layout
    for rect in (layout.result_rect, layout.slot_rect(0)):
        x0, y0 = int(rect.x) + 1, int(rect.y) + 1
        x1, y1 = int(rect.right) - 1, int(rect.bottom) - 1
        area = shot[y0:y1, x0:x1, :3].astype(int)
        # The slot is dark; the sky behind the world is light blue.
        assert (area.sum(axis=2) < 3 * 140).all(), rect
    play.leave()


def test_the_minimap_toggles_and_draws(app: App) -> None:
    """The N key shows the map in the corner; it changes the picture."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    without = draw(app, play).astype(int)
    play.on_event(KeyEvent(keys.KEY_N, keys.PRESS, 0))
    assert play.minimap_open
    with_map = draw(app, play).astype(int)
    assert play.minimap is not None
    corner = with_map[: app.screen[1] // 3, -app.screen[0] // 3 :]
    before = without[: app.screen[1] // 3, -app.screen[0] // 3 :]
    assert (corner != before).any()
    play.on_event(KeyEvent(keys.KEY_N, keys.PRESS, 0))
    assert not play.minimap_open
    play.leave()


def open_world_map(app: App) -> PlayScene:
    """Start a game, let it settle and open the world map with its key.

    Returns:
        PlayScene: The scene, with its world map open.

    """
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    app.audio.played.clear()
    play.on_event(KeyEvent(keys.KEY_M, keys.PRESS, 0))
    assert play.world_map.open
    assert "map_open" in app.audio.played
    return play


def click_pair(
    button: int, pos: tuple[float, float]
) -> list[MouseButtonEvent]:
    """Press and release a mouse button at one place.

    Returns:
        list[MouseButtonEvent]: The two events.

    """
    return [
        MouseButtonEvent(button, keys.PRESS, 0, pos),
        MouseButtonEvent(button, keys.RELEASE, 0, pos),
    ]


def test_the_world_map_opens_closes_and_never_pauses(app: App) -> None:
    """M and Esc close it, and the game runs behind it."""
    pending = app.pending_scene
    play = open_world_map(app)
    ticks = play.world.ticks
    for _ in range(5):
        play.tick()
    assert play.world.ticks > ticks
    play.on_event(KeyEvent(keys.KEY_N, keys.PRESS, 0))
    assert not play.minimap_open
    app.audio.played.clear()
    play.on_event(KeyEvent(keys.KEY_ESCAPE, keys.PRESS, 0))
    assert not play.world_map.open
    assert "map_close" in app.audio.played
    assert app.pending_scene is pending
    play.on_event(KeyEvent(keys.KEY_M, keys.PRESS, 0))
    play.on_event(KeyEvent(keys.KEY_M, keys.PRESS, 0))
    assert not play.world_map.open
    play.on_event(KeyEvent(keys.KEY_N, keys.PRESS, 0))
    assert play.minimap_open
    play.leave()


def test_the_world_gets_no_input_while_the_map_is_open(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Held keys and buttons do nothing behind the map, and work again."""
    play = open_world_map(app)
    player = play.player
    assert player is not None
    monkeypatch.setattr(
        app.window, "is_key_down", lambda key: key == keys.KEY_D
    )
    monkeypatch.setattr(
        app.window,
        "is_mouse_down",
        lambda button: button == keys.MOUSE_BUTTON_LEFT,
    )
    start = player.body.x
    for _ in range(10):
        play.tick()
    assert play.player is not None
    assert play.player.body.x == pytest.approx(start, abs=0.5)
    play.on_event(KeyEvent(keys.KEY_M, keys.PRESS, 0))
    for _ in range(10):
        play.tick()
    assert play.player is not None
    assert play.player.body.x > start + 1
    play.leave()


def test_the_world_map_shows_only_what_was_explored(app: App) -> None:
    """Land in view is drawn, the rest of the world stays dark."""
    play = open_world_map(app)
    pixels = draw(app, play)
    unseen = np.array(world_map.UNSEEN[:3])
    sky = np.array(world_map.SKY[:3])
    dark = (pixels == unseen).all(axis=2).mean()
    lit = (pixels == sky).all(axis=2).mean()
    assert dark > MAP_MOSTLY_DARK
    assert lit > 0
    assert play.world.inventory.explored.chunks
    play.leave()


def test_the_world_map_pans_zooms_in_whole_steps_and_recenters(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Drag moves it, the wheel zooms by whole numbers, C comes back."""
    play = open_world_map(app)
    view = play.world_map.view
    middle = (app.screen[0] / 2, app.screen[1] / 2)
    point_at(monkeypatch, app, middle)
    home = (view.center_x, view.center_y)
    scale = view.scale
    play.on_event(
        MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, middle)
    )
    drag_to = (middle[0] - 80, middle[1] - 40)
    play.on_event(MouseMoveEvent(drag_to))
    play.on_event(
        MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.RELEASE, 0, drag_to)
    )
    assert view.center_x == pytest.approx(home[0] + 80 / scale)
    assert view.center_y == pytest.approx(home[1] + 40 / scale)
    assert not play.session.map_pings
    play.on_event(ScrollEvent(0, 1))
    assert view.scale == scale + 1
    play.on_event(ScrollEvent(0, -1))
    play.on_event(ScrollEvent(0, -1))
    assert view.scale == scale - 1
    assert isinstance(view.scale, int)
    draw(app, play)
    texture = play.world_map.layer.texture if play.world_map.layer else None
    assert texture is not None
    play.on_event(KeyEvent(keys.KEY_C, keys.PRESS, 0))
    assert (view.center_x, view.center_y) == pytest.approx(home, abs=0.5)
    play.leave()


def test_a_click_pings_and_everyone_sees_it(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A left click that does not drag pings; it shows on the map."""
    play = open_world_map(app)
    middle = (app.screen[0] / 2, app.screen[1] / 2)
    point_at(monkeypatch, app, middle)
    before = draw(app, play).astype(int)
    for event in click_pair(keys.MOUSE_BUTTON_LEFT, middle):
        play.on_event(event)
    for _ in range(3):
        play.tick()
    assert [p.sender for p in play.session.map_pings] == [
        app.settings.player_name
    ]
    after = draw(app, play).astype(int)
    assert (after != before).any()
    play.on_event(KeyEvent(keys.KEY_G, keys.PRESS, 0))
    for _ in range(3):
        play.tick()
    assert len(play.session.map_pings) == PINGS_BY_KEY
    play.leave()


def test_a_ping_shows_in_the_world_view_too(app: App) -> None:
    """Players with the map closed see the ping on their screen."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    without = draw(app, play).astype(int)
    player = play.player
    assert player is not None
    column, row = (int(v // play.tile_size) for v in player.body.center)
    play.session.ping_map(column + 2, row)
    for _ in range(3):
        play.tick()
    assert play.world_map.live_pings()
    with_ping = draw(app, play).astype(int)
    assert (with_ping != without).any()
    play.leave()


def test_waypoints_are_named_listed_and_removed_on_the_map(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Right click asks for a name; right click on the marker removes it."""
    play = open_world_map(app)
    middle = (app.screen[0] / 2, app.screen[1] / 2)
    point_at(monkeypatch, app, middle)
    play.on_event(
        MouseButtonEvent(keys.MOUSE_BUTTON_RIGHT, keys.PRESS, 0, middle)
    )
    assert play.world_map.box.open
    for char in "Camp":
        play.on_event(CharEvent(char))
    app.audio.played.clear()
    play.on_event(KeyEvent(keys.KEY_ENTER, keys.PRESS, 0))
    assert not play.world_map.box.open
    assert "waypoint" in app.audio.played
    for _ in range(3):
        play.tick()
    waypoints = play.world.inventory.waypoints
    assert [w.name for w in waypoints] == ["Camp"]
    labeled = draw(app, play).astype(int)
    play.on_event(
        MouseButtonEvent(keys.MOUSE_BUTTON_RIGHT, keys.PRESS, 0, middle)
    )
    assert not play.world_map.box.open
    for _ in range(3):
        play.tick()
    assert not play.world.inventory.waypoints
    assert (draw(app, play).astype(int) != labeled).any()
    play.leave()


def test_the_name_box_can_be_cancelled_and_chat_still_opens(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Esc drops a half named waypoint; T opens the chat over the map."""
    play = open_world_map(app)
    middle = (app.screen[0] / 2, app.screen[1] / 2)
    point_at(monkeypatch, app, middle)
    play.on_event(
        MouseButtonEvent(keys.MOUSE_BUTTON_RIGHT, keys.PRESS, 0, middle)
    )
    play.on_event(KeyEvent(keys.KEY_ESCAPE, keys.PRESS, 0))
    assert not play.world_map.box.open
    assert play.world_map.open
    assert not play.world.inventory.waypoints
    play.on_event(KeyEvent(keys.KEY_T, keys.PRESS, 0))
    assert play.chat.open
    play.leave()


def test_the_world_map_hides_the_inventory(app: App) -> None:
    """Opening the map puts the inventory away; its key does nothing then."""
    play = PlayScene.singleplayer(app)
    play.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
    assert play.inventory_open
    play.on_event(KeyEvent(keys.KEY_M, keys.PRESS, 0))
    assert not play.inventory_open
    play.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
    assert not play.inventory_open
    play.leave()


def test_the_worlds_screen_can_generate_terrain(app: App) -> None:
    """New worlds are generated by default and start with nothing."""
    menu = MainMenu(app)
    worlds = NewWorldScene(app, WorldsScene(app, back=menu), menu)
    terrain = next(b for b in worlds.buttons if b.id == "terrain")
    assert "Generated" in terrain.label
    assert worlds.generated
    worlds.on_event(press(keys.KEY_ENTER))
    play = started(app)
    assert isinstance(play, PlayScene)
    assert play.server is not None
    tiles = play.server.game.tilemap
    assert tiles.chunks
    assert tiles.get(0, -60) == 0
    assert not any(play.server.game.player.inventory)
    play.leave()


def test_the_start_map_keeps_the_starting_items(app: App) -> None:
    """Choosing the start map spawns with the old tools."""
    menu = MainMenu(app)
    worlds = NewWorldScene(app, WorldsScene(app, back=menu), menu)
    terrain = next(b for b in worlds.buttons if b.id == "terrain")
    worlds.on_event(click(terrain.rect.center))
    assert (
        "Start map"
        in next(b for b in worlds.buttons if b.id == "terrain").label
    )
    worlds.on_event(press(keys.KEY_ENTER))
    play = started(app)
    assert isinstance(play, PlayScene)
    assert play.server is not None
    names = {s.item.name for s in play.server.game.player.inventory if s}
    assert "iron_pickaxe" in names
    play.leave()


def test_zoom_keys_step_through_whole_levels(app: App) -> None:
    """Plus and minus zoom the world, within a sensible range."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    assert play.camera.zoom == pytest.approx(1.0)
    play.on_event(KeyEvent(keys.KEY_EQUAL, keys.PRESS, 0))
    # A step glides there over a few ticks and lands on it exactly.
    assert play.camera.zoom_goal == pytest.approx(2.0)
    assert play.camera.zoom == pytest.approx(1.0)
    for _ in range(WARMUP_TICKS):
        play.tick()
    assert play.camera.zoom == pytest.approx(2.0)
    for _ in range(5):
        play.on_event(KeyEvent(keys.KEY_EQUAL, keys.PRESS, 0))
    top = play.camera.zoom_goal
    play.on_event(KeyEvent(keys.KEY_EQUAL, keys.PRESS, 0))
    assert play.camera.zoom_goal == pytest.approx(top)
    for _ in range(8):
        play.on_event(KeyEvent(keys.KEY_MINUS, keys.PRESS, 0))
    for _ in range(WARMUP_TICKS):
        play.tick()
    assert 0 < play.camera.zoom < 1
    # Ctrl and the wheel zoom too, and leave the hotbar where it was.
    selected = play.world.inventory.selected
    ctrl, lowest = keys.MOD_CONTROL, play.camera.zoom_goal
    play.on_event(ScrollEvent(0.0, 1.0, ctrl))
    assert play.camera.zoom_goal > lowest
    goal = play.camera.zoom_goal
    play.on_event(ScrollEvent(0.0, -1.0, ctrl))
    assert play.camera.zoom_goal < goal
    assert play.world.inventory.selected == selected
    draw(app, play)
    play.leave()


def test_picking_up_items_makes_a_sound(app: App) -> None:
    """More items in the inventory than a tick ago play the pickup sound."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    assert play.server is not None
    app.audio.played.clear()
    stack = ItemStack(app.content.items["apple"], 2)
    play.server.game.player.inventory.add(stack)
    for _ in range(3):
        play.tick()
    assert "pickup" in app.audio.played
    play.leave()


def flood_around_player(play: PlayScene, *, water: bool) -> None:
    """Fill the tiles around the own player with water, or empty them."""
    assert play.server is not None
    game = play.server.game
    size = play.app.content.game.tile_size
    block = play.app.content.blocks.id_of("water") if water else 0
    cx, cy = (int(n // size) for n in game.player.body.center)
    for x in range(cx - 3, cx + 4):
        for y in range(cy - 3, cy + 4):
            game.tilemap.set(x, y, block)


def tick_until(play: PlayScene, done: Callable[[], bool], limit: int) -> bool:
    """Tick a scene until `done`, at most `limit` times.

    Returns:
        bool: Whether it was done in time.

    """
    for _ in range(limit):
        if done():
            return True
        play.tick()
    return done()


def test_water_splashes_are_soft_and_not_repeated(app: App) -> None:
    """Diving in splashes; climbing out only drips, quieter.

    Bobbing at the surface does not splash over and over.
    """
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    assert SPLASH_OUT_GAIN < SPLASH_GAIN < 1.0
    app.audio.played.clear()
    flood_around_player(play, water=True)
    assert tick_until(play, lambda: "splash" in app.audio.played, 20)
    assert "splash_out" not in app.audio.played
    for _ in range(SPLASH_GAP):
        play.tick()
    flood_around_player(play, water=False)
    assert tick_until(play, lambda: "splash_out" in app.audio.played, 20)
    app.audio.played.clear()
    for tick in range(10):
        flood_around_player(play, water=tick % 2 == 0)
        play.tick()
    assert len(app.audio.played) <= SPLASH_BUDGET
    play.leave()


def test_a_swimming_player_is_drawn_in_the_swim_pose(app: App) -> None:
    """The swim frames are in the atlas, drawn around the hitbox's middle."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    player = play.player
    assert player is not None
    frames = app.assets.mobs["player", "swim"].frames
    assert len(frames) == len(app.assets.rigs["player"].shoulders["swim"])
    assert ("player", "swim") in app.assets.armless
    assert ("player", "swim") in app.assets.bare
    flood_around_player(play, water=True)
    assert tick_until(play, lambda: player.action is PlayerAction.SWIM, 20)
    play.tick()
    animator = play.renderer.animators[play.world.local_id]
    assert animator.action == "swim"
    assert animator.frame in frames
    corner = play.renderer.player_renderer.frame_corner(player, animator.frame)
    assert corner[1] + animator.frame.height / 2 == pytest.approx(
        player.body.center[1] + SWIM_DROP, abs=1
    )
    draw(app, play)
    play.leave()


def test_item_icons_are_centred_on_their_artwork(app: App) -> None:
    """Icons are cut to the visible part, so off centre art is centred."""
    from sch5n.client.assets import content_region  # ruff: ignore[import-outside-top-level]

    pixels = np.zeros((8, 8, 4), dtype=np.uint8)
    pixels[1:3, 5:7, 3] = 255
    whole = Region(0.0, 0.0, 1.0, 1.0, 8, 8)
    tight = content_region(whole, pixels)
    assert tight.size == (2, 2)
    assert tight.u0 == pytest.approx(5 / 8)
    assert tight.v0 == pytest.approx(1 / 8)
    assert content_region(whole, np.zeros((8, 8, 4), dtype=np.uint8)) == whole
    for item in app.content.items:
        icon = app.assets.slot_icon(item, SLOT)
        assert 0 < max(icon.size) <= SLOT


def test_the_moon_is_blocky_and_has_phases() -> None:
    """The moon is a bitmap: full, half, crescent and new differ."""
    from sch5n.client.render.daynight import (  # ruff: ignore[import-outside-top-level]
        MOON_SIZE,
        moon_bitmap,
    )

    full = moon_bitmap(0.5)
    assert len(full) == MOON_SIZE
    assert all(len(row) == MOON_SIZE for row in full)
    assert sum(row.count(".") for row in full) == 0
    new = moon_bitmap(0.0)
    assert sum(row.count("#") for row in new) == 0
    half = "".join(moon_bitmap(0.25))
    assert 0 < half.count("#") < "".join(full).count("#")
    assert moon_bitmap(0.25) != moon_bitmap(0.75)


def test_stars_differ_in_colour_size_and_twinkle() -> None:
    """The night sky is not 90 identical white dots."""
    from sch5n.client.render.daynight import STARS  # ruff: ignore[import-outside-top-level]

    assert len({star.tint for star in STARS}) > 1
    assert len({star.size for star in STARS}) > 1
    twinkling = [star for star in STARS if star.rate]
    assert 0 < len(twinkling) < len(STARS)
    # The places did not change with the new looks.
    assert all(0 <= star.across <= 1 and 0 <= star.up <= 1 for star in STARS)


def test_creatures_animate_from_how_they_move(app: App) -> None:
    """Walkers walk, slimes hop and bats flap; each clip has frames."""
    from sch5n.client.world_view import mob_action, mob_frame  # ruff: ignore[import-outside-top-level]

    zombie = Mob(KINDS["zombie"], (0, 0))
    assert mob_action(zombie) == "idle"
    zombie.body.vx = 1.0
    assert mob_action(zombie) == "walk"
    slime = Mob(KINDS["slime"], (0, 0))
    slime.body.vy = -3.0
    assert mob_action(slime) == "jump"
    slime.body.vy = 3.0
    assert mob_action(slime) == "fall"
    assert mob_action(Mob(KINDS["bat"], (0, 0))) == "fly"
    walk = [mob_frame(app.assets, zombie) for _ in range(1)]
    assert walk[0].size == app.assets.mob_sprites["zombie"].size
    bat = Mob(KINDS["bat"], (0, 0))
    frames = set()
    for age in range(0, 40, 4):
        bat.age = age
        frames.add(mob_frame(app.assets, bat).uv)
    assert len(frames) > 1


def test_hostile_creatures_flinch_reach_and_idle_in_their_own_way(
    app: App,
) -> None:
    """A hit one flinches, one by a player reaches, and idlers differ."""
    from sch5n.client.mob_look import MobLooks  # ruff: ignore[import-outside-top-level]
    from sch5n.client.world_view import mob_clip_name, mob_frame  # ruff: ignore[import-outside-top-level]

    looks = MobLooks(app.animations.variants, 32)
    for kind in ("zombie", "skeleton", "spider", "slime"):
        mob = Mob(KINDS[kind], (0.0, 0.0))
        look = looks.of(1, mob)
        assert mob_clip_name(app.assets, mob, look) == (kind, "idle")
        mob.hurt = 1
        assert mob_clip_name(app.assets, mob, look) == (kind, "hurt")
        mob.hurt = 0
        looks.tick({1: mob}, None, [(40.0, 20.0)])
        assert mob_clip_name(app.assets, mob, looks.of(1, mob))[1] == "reach"
        looks.tick({1: mob}, None, [(900.0, 20.0)])
        assert mob_clip_name(app.assets, mob, looks.of(1, mob))[1] == "idle"
    # Individuals differ in manner, and a manner is a clip of its own.
    zombie = Mob(KINDS["zombie"], (0.0, 0.0))
    manners = {
        mob_clip_name(app.assets, zombie, looks.of(i, zombie))[1]
        for i in range(40)
    }
    assert manners == {"idle", "idle_1", "idle_2", "idle_3"}
    seen = set()
    for age in range(0, 600, 4):
        zombie.age = age
        seen.add(mob_frame(app.assets, zombie, looks.of(2, zombie)).uv)
    assert len(seen) > 1


STEPS_RUN = 100
"""Ticks the creatures of the stride test walk."""


def test_a_walk_cycle_follows_the_ground_covered(app: App) -> None:
    """A creature that moves at twice the pace steps twice as often."""
    from sch5n.client.mob_look import MobLooks  # ruff: ignore[import-outside-top-level]

    looks = MobLooks(app.animations.variants, 32)
    zombie = Mob(KINDS["zombie"], (0.0, 0.0))
    speed = KINDS["zombie"].speed
    stride = {}
    for name, pace in (
        ("slow", speed / 2),
        ("usual", speed),
        ("fast", speed * 2),
    ):
        mob_id = len(stride) + 1
        zombie.body.vx = pace
        for _ in range(STEPS_RUN):
            looks.tick({mob_id: zombie}, None, [])
        stride[name] = looks.of(mob_id, zombie).gait
    assert stride["slow"] < stride["usual"] < stride["fast"]
    assert stride["usual"] == STEPS_RUN
    zombie.body.vx = 0.0
    looks.tick({3: zombie}, None, [])
    assert looks.of(3, zombie).gait == stride["fast"]


def test_every_sword_style_has_a_drawn_swing(app: App) -> None:
    """The combo's underhand and stab swings have keyframes, and draw."""
    from sch5n.game.player import Swing  # ruff: ignore[import-outside-top-level]
    from sch5n.game.swordplay import STYLES  # ruff: ignore[import-outside-top-level]

    styles = app.animations.tool_use["player"].styles
    for name in STYLES[1:]:
        assert f"sword_{name}" in styles
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    player = play.player
    assert player is not None
    sword = app.content.items["iron_sword"]
    for style in range(len(STYLES)):
        player.swing = Swing(sword, 20, 8, style)
        draw(app, play)
    play.leave()


MIN_JAB_LOOKS = 4
"""Different pictures a jab makes over its length, at least."""


def test_swimmers_swing_the_underwater_way(app: App) -> None:
    """A swimmer's punch and tool swing are the stroke and a jab."""
    tool_use = app.animations.tool_use["player"]
    renderer = PlayerRenderer(app.assets, tool_use)
    pickaxe = app.content.items["iron_pickaxe"]
    tool = Swing(pickaxe, 20)
    fist = Swing(None, 12, punch=True)
    held = Swing(app.content.items["apple"], 12, punch=True)
    for swing in (tool, fist, held):
        assert (
            renderer.swing_keys("pickaxe", swing, swimming=True)
            is (tool_use.styles["swim"])
        )
    assert (
        renderer.swing_keys("", fist, swimming=False)
        is (tool_use.styles["punch"])
    )
    assert (
        renderer.swing_keys("", held, swimming=False)
        is (tool_use.styles["punch"])
    )
    assert (
        renderer.swing_keys("pickaxe", tool, swimming=False)
        is not (tool_use.styles["swim"])
    )


def test_punches_and_swims_draw(app: App) -> None:
    """Every moment of a jab, walking or swimming, draws something new."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    player = play.player
    assert player is not None
    apple = app.content.items["apple"]
    for action in (PlayerAction.IDLE, PlayerAction.SWIM):
        player.action = action
        for animator in play.renderer.animators.values():
            animator.update(action.value)
        frames = set()
        for item in (None, apple):
            for age in range(0, 12, 3):
                player.swing = Swing(item, 12, age, punch=True)
                frames.add(draw(app, play).tobytes())
        assert len(frames) > MIN_JAB_LOOKS
    play.leave()


def test_a_swing_during_a_fidget_draws(app: App) -> None:
    """A fidget draws, and a tool swung in the middle of one still does."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    player = play.player
    assert player is not None
    player.action = PlayerAction.IDLE
    animators = list(play.renderer.animators.values())
    assert animators
    for animator in animators:
        animator.update("idle")
        while not animator.fidgeting:
            animator.update("idle")
    draw(app, play)
    player.swing = Swing(app.content.items["iron_pickaxe"], 20, 6)
    draw(app, play)
    play.leave()


HELD_FLAME_TICKS = 240
"""Ticks a torch is swung for, long enough for sparks and smoke to show."""
HAND_REACH = 48.0
"""Pixels from the middle of a body that a swung torch's flame stays within."""


def test_a_swung_torch_sparks_and_smokes_at_its_flame(app: App) -> None:
    """A torch in a swinging hand gives off sparks and smoke at its tip.

    A pickaxe gives off none.
    """
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    player = play.player
    assert player is not None
    ambience = play.world.ambience
    view = play.camera.view(app.screen)
    items = app.content.items
    ambience.particles.clear()
    for age in range(HELD_FLAME_TICKS):
        player.swing = Swing(items["iron_pickaxe"], 40, age % 40)
        play.renderer.tick(play.world, [], view)
    assert not ambience.particles
    kinds = set()
    for age in range(HELD_FLAME_TICKS):
        player.swing = Swing(items["torch"], 40, age % 40)
        play.renderer.tick(play.world, [], view)
        tip = play.renderer.player_renderer.held_point(
            player, play.renderer.animators[play.world.local_id]
        )
        assert tip is not None
        assert math.dist(tip, player.body.center) < HAND_REACH
        kinds |= {p.kind for p in ambience.particles}
    assert {"spark", "torch_smoke"} <= kinds
    play.leave()


def test_a_flame_in_a_hand_stays_inside_the_view(app: App) -> None:
    """Nothing is emitted for a swing far outside the view, or without one."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    player = play.player
    assert player is not None
    ambience = play.world.ambience
    player.swing = Swing(app.content.items["torch"], 40, 10)
    far = Rect(player.body.x + 5000, player.body.y, 100, 100)
    ambience.particles.clear()
    for _ in range(HELD_FLAME_TICKS):
        play.renderer.tick(play.world, [], far)
        play.renderer.tick(play.world, [], None)
    assert not ambience.particles
    play.leave()


def test_a_punch_is_heard_as_a_jab(app: App) -> None:
    """A new jab near the player whooshes once, not again as it goes on."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    server = play.server
    assert server is not None
    mine = next(iter(server.game.players.values()))
    with patch.object(app.audio, "play") as sound:
        mine.start_swing(None, mine.body.center[0] + 100, punch=True)
        for _ in range(8):
            play.tick()
    heard = [call.args[0] for call in sound.call_args_list]
    assert heard.count("jab") == 1
    play.leave()


SLEEP_TICKS = 170
SEED_TYPED = 42
DARK_ENOUGH = 0.9


def test_going_to_bed_fades_the_screen_and_opens_chat(app: App) -> None:
    """Lying in a bed darkens the screen, opens chat; leaving undoes it."""
    play = PlayScene.singleplayer(app)
    try:
        for _ in range(WARMUP_TICKS):
            play.tick()
        awake = draw(app, play).astype(float).mean()
        server = play.server
        assert server is not None
        game = server.game
        player = next(iter(game.players.values()))
        size = app.content.game.tile_size
        tile = (
            int(player.body.center[0] // size) + 1,
            int(player.body.y // size),
        )
        game.tilemap.set(*tile, app.content.blocks.id_of("bed"))
        game.ticks = int(((0.0 - START) % 1) * DAY_SECONDS * app.tick_rate)
        assert game.sleep_in(player, tile)
        for _ in range(SLEEP_TICKS):
            play.tick()
        assert play.chat.open
        assert play.sleep_fade > DARK_ENOUGH
        asleep = draw(app, play).astype(float).mean()
        assert asleep < awake
        play.session.leave_bed()
        for _ in range(SLEEP_TICKS):
            play.tick()
        assert not play.sleeping
        assert not play.sleep_fade
        assert not play.chat.open
    finally:
        play.leave()


def test_the_leave_bed_button_shows_its_whole_label(app: App) -> None:
    """A long label (Hungarian) widens the button instead of being cut."""
    play = PlayScene.singleplayer(app)
    try:
        for language in ("en", "hu"):
            set_language(language)
            button = play._leave_bed_button()  # ruff: ignore[private-member-access]
            assert button.shown_label(app.text, app.ui) == button.label
    finally:
        set_language("en")
        play.leave()


def test_typed_seed_makes_the_same_world(app: App) -> None:
    """The seed field turns text into a fixed seed; blank is random."""
    from sch5n.client.scenes.newworld import seed_from_text  # ruff: ignore[import-outside-top-level]

    assert seed_from_text("") is None
    assert seed_from_text(" 42 ") == SEED_TYPED
    assert seed_from_text("hello") == seed_from_text("hello")
    assert seed_from_text("hello") != seed_from_text("world")
    # A superscript digit is text, not a number: it must not raise.
    assert seed_from_text("\u00b2") == seed_from_text("\u00b2") is not None
    app.update_settings(player_name="Seedy")
    menu = MainMenu(app)
    worlds = NewWorldScene(app, WorldsScene(app, back=menu), menu)
    worlds.seed_field.text = str(SEED_TYPED)
    worlds.create()
    play = started(app)
    assert isinstance(play, PlayScene)
    assert play.server is not None
    terrain = play.server.game.tilemap.terrain
    assert terrain is not None
    assert terrain.seed == SEED_TYPED
    play.leave()
    app.update_settings(player_name=Settings().player_name)


def test_the_night_texture_is_blended_between_tiles(app: App) -> None:
    """Light fades smoothly: the night overlay is filtered, not blocky."""
    from sch5n.client.render.lightmap import LightMap  # ruff: ignore[import-outside-top-level]

    lightmap = LightMap(app.ctx)
    pixels = np.zeros((4, 4, 4), dtype=np.uint8)
    app.batch.begin(app.screen)
    lightmap.draw(app.batch, pixels, (0.0, 0.0, 16.0, 16.0))
    assert lightmap.texture is not None
    assert lightmap.texture.filter == (moderngl.LINEAR, moderngl.LINEAR)
    app.batch.flush()
    lightmap.release()


def test_new_worlds_have_their_own_screen(app: App) -> None:
    """The worlds list opens a separate screen with Create and Back."""
    app.update_settings(player_name="Own")
    menu = MainMenu(app)
    worlds = WorldsScene(app, back=menu)
    assert not hasattr(worlds, "world_name")
    new = next(b for b in worlds.buttons if b.id == "new")
    worlds.on_event(click(new.rect.center))
    screen = app.pending_scene
    assert isinstance(screen, NewWorldScene)
    draw(app, screen)
    back = next(b for b in screen.buttons if b.id == "back")
    screen.on_event(click(back.rect.center))
    assert app.pending_scene is worlds
    app.update_settings(player_name=Settings().player_name)


def test_smart_cursor_outline_is_drawn(app: App) -> None:
    """The block the smart cursor aims at gets an outline."""
    play = PlayScene.singleplayer(app)
    for _ in range(3):
        play.tick()
    before = draw(app, play)
    play.smart_tile = (0, 5)
    play.camera.center_on(((0 + 0.5) * play.tile_size, 5.5 * play.tile_size))
    after = draw(app, play)
    assert not np.array_equal(before, after)
    play.leave()


def test_the_screen_turns_blue_under_water(app: App) -> None:
    """With the head in water the whole view is tinted."""
    from sch5n.world.save import World  # ruff: ignore[import-outside-top-level]
    from sch5n.world.terrain import Terrain  # ruff: ignore[import-outside-top-level]
    from sch5n.world.tilemap import TileMap  # ruff: ignore[import-outside-top-level]

    tiles = TileMap(app.content.blocks)
    tiles.terrain = Terrain(app.content.blocks, 9)
    play = PlayScene.singleplayer(app, World("w", tiles, {}), None)
    for _ in range(3):
        play.tick()
    dry = draw(app, play)
    assert play.player is not None
    water = app.content.blocks.id_of("water")
    size = play.tile_size
    body = play.player.body
    column, row = int(body.center[0] // size), int((body.y + 8) // size)
    play.world.tilemap.set(column, row, water)
    wet = draw(app, play)
    assert wet[..., 2].mean() > dry[..., 2].mean() * 0.9
    assert not np.array_equal(dry, wet)
    play.leave()


def test_the_boss_name_has_a_dark_plate_over_a_bright_sky(app: App) -> None:
    """White text over a white sky cannot be read, so the name has a plate."""
    from sch5n.client.hud import (  # ruff: ignore[import-outside-top-level]
        BOSS_BAR,
        BOSS_FRAME,
        draw_boss,
    )

    app.clear((255, 255, 255))
    app.batch.begin(app.screen)
    area = Rect(100, 100, 300, 60)
    draw_boss(app.batch, app.text, (area, 1.0), ("Dune Pharaoh", 1.0), app.ui)
    app.batch.flush()
    pixels = read_pixels(app)
    # The rows just above the bar, where the name is.
    top = int(area.bottom - BOSS_BAR - 2 * BOSS_FRAME)
    name_rows = pixels[top - 14 : top - 6, 220:280].mean(axis=2)
    assert (name_rows < 200).mean() > 0.5  # ruff: ignore[magic-value-comparison]


MIN_LAVA_LOOKS = 2
"""Fewest textures that make lava look like more than a pattern."""


def test_lava_is_shown_in_textures_picked_by_position(app: App) -> None:
    """A pool of lava is not one picture repeated, whatever variant it has."""
    from sch5n.world.tilemap import TileMap  # ruff: ignore[import-outside-top-level]

    blocks = app.content.blocks
    lava = blocks.id_of("lava")
    block = blocks.get(lava)
    assert block is not None
    assert app.assets.scatter_counts[lava] == len(block.spec.textures)
    assert app.assets.scatter_counts[lava] > MIN_LAVA_LOOKS
    tiles = TileMap(blocks)
    for x in range(8):
        for y in range(8):
            tiles.set(x, y, lava, 0)
    renderer = world_view.TileRenderer(app.assets, app.content.game.tile_size)
    chunk = tiles.chunks[0, 0]
    rows = renderer._chunk_instances((0, 0), chunk).blocks  # ruff: ignore[private-member-access]
    looks = {tuple(row[4:8]) for row in rows}
    assert len(looks) == app.assets.scatter_counts[lava]
    # What the tile was stored with does not matter.
    chunk.variants[:] = 1
    chunk.revision += 1
    again = renderer._chunk_instances((0, 0), chunk).blocks  # ruff: ignore[private-member-access]
    assert (again[:, 4:8] == rows[:, 4:8]).all()


def test_water_beside_a_fish_looks_like_the_rest_of_the_pond(
    app: App,
) -> None:
    """Only the sprite is tinted: no denser box of water around the fish."""
    blocks = app.content.blocks
    tiles = TileMap(blocks)
    water = blocks.id_of("water")
    for x in range(-6, 7):
        for y in range(-3, 4):
            tiles.set(x, y, water)
    play = PlayScene.singleplayer(app, World("pond", tiles, {}))
    assert play.server is not None
    size = app.content.game.tile_size
    game = play.server.game
    fish = Mob(KINDS["carp"], (-size / 2, 0.0))
    game.mobs[1000] = fish
    for _ in range(3):
        play.tick()
    centre = fish.body.center
    play.camera.zoom = 1.0
    play.camera.center_x, play.camera.center_y = centre
    app.tick_alpha = 1.0
    play.render()
    app.batch.flush()
    with_fish = read_pixels(app).astype(int)
    # The same frame with the fish gone.
    del game.mobs[1000]
    for _ in range(3):
        play.tick()
    play.camera.center_x, play.camera.center_y = centre
    play.render()
    app.batch.flush()
    without = read_pixels(app).astype(int)
    play.leave()
    middle_y, middle_x = with_fish.shape[0] // 2, with_fish.shape[1] // 2
    # The water a tile and a bit from the fish's middle is the same.
    beside = (
        slice(middle_y - 8, middle_y + 8),
        slice(middle_x + size, middle_x + 2 * size),
    )
    assert abs(with_fish[beside] - without[beside]).max() <= 2  # ruff: ignore[magic-value-comparison]
    # While the fish's own pixels are tinted.
    own = (
        slice(middle_y - 6, middle_y + 6),
        slice(middle_x - 12, middle_x + 12),
    )
    assert abs(with_fish[own] - without[own]).max() > 0


POOL_HALF = 8
"""Columns either side of the middle that the test pond spans."""
POOL_FLOOR = 14
"""Row of the pond's bottom."""


def test_a_fisher_holds_the_rod_out_with_a_bobber_on_the_water(
    app: App,
) -> None:
    """Rod in hand and place held on water in reach: line and bobber show."""
    from dataclasses import replace  # ruff: ignore[import-outside-top-level]

    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]
    from sch5n.world.save import World  # ruff: ignore[import-outside-top-level]
    from sch5n.world.tilemap import TileMap  # ruff: ignore[import-outside-top-level]

    blocks = app.content.blocks
    tiles = TileMap(blocks)
    dirt, water = blocks.id_of("dirt"), blocks.id_of("water")
    for x in range(-30, 30):
        for y in range(10, 16):
            tiles.set(
                x, y, water if abs(x) <= POOL_HALF and y < POOL_FLOOR else dirt
            )
    play = PlayScene.singleplayer(app, World("w", tiles, {}), None)
    for _ in range(3):
        play.tick()
    assert play.server is not None
    player = play.server.game.player
    size = play.tile_size
    player.body.x, player.body.y = -9 * size, 8 * size
    player.inventory.slots[0] = ItemStack(app.content.items["fishing_rod"], 1)
    player.inventory.selected = 0
    for _ in range(10):
        play.tick()
    assert play.fishing_tile is None
    first = play._input  # ruff: ignore[private-member-access]
    play._input = lambda: replace(  # ruff: ignore[private-member-access]
        first(), place=True, target=(-5, 10)
    )
    for _ in range(12):
        play.tick()
    assert play.fishing_tile == (-5, 10)
    assert play.player is not None
    assert play.player.swing is not None
    assert play.player.swing.item is not None
    assert play.player.swing.item.name == "fishing_rod"
    play.camera.center_x, play.camera.center_y = play.player.body.center
    fishing = draw(app, play)
    # Out of reach, the line goes.
    play._input = lambda: replace(  # ruff: ignore[private-member-access]
        first(), place=True, target=(8, 10)
    )
    play.tick()
    assert play.fishing_tile is None
    idle = draw(app, play)
    assert not np.array_equal(fishing, idle)
    play.leave()


def test_bubbles_show_while_the_air_runs_out(app: App) -> None:
    """A row of bubbles appears once the breath is below full."""
    play = PlayScene.singleplayer(app)
    for _ in range(3):
        play.tick()
    assert play.player is not None
    full = draw(app, play)
    play.player.breath = play.player.tuning.breath_ticks // 2
    bubbles = draw(app, play)
    assert not np.array_equal(full, bubbles)
    play.leave()


def test_menu_backdrop_is_not_tinted_by_biomes(app: App) -> None:
    """Floating islands are not land: the menu's sky keeps its own colors."""
    menu = MainMenu(app)
    draw(app, menu)
    renderer = menu.world.renderer
    assert renderer._land_columns < 3  # ruff: ignore[private-member-access, magic-value-comparison]
    assert sum(renderer.biome_sky.tint().values()) < 0.2  # ruff: ignore[magic-value-comparison]


def scenery_scene(
    app: App, version: int | None = None
) -> tuple[PlayScene, Terrain]:
    """Start a game on generated land, settled on its home plains.

    Returns:
        tuple[PlayScene, Terrain]: The scene and its terrain.

    """
    tiles = TileMap(app.content.blocks)
    terrain = (
        Terrain(app.content.blocks, 6)
        if version is None
        else Terrain(app.content.blocks, 6, version=version)
    )
    tiles.terrain = terrain
    play = PlayScene.singleplayer(app, World("s", tiles, {}))
    for _ in range(WARMUP_TICKS):
        play.tick()
    return play, terrain


def hills_only(app: App) -> AbstractContextManager[object]:
    """Draw the scenery without the shade a pit gives the sky.

    Returns:
        AbstractContextManager[object]: Holds while it is entered.

    """
    real = app.scenery.draw

    def draw_hills(config: SceneryConfig, view: SceneryView) -> None:
        real(config.model_copy(update={"valley": 0.0}), view)

    return patch.object(app.scenery, "draw", draw_hills)


def place_on_land(play: PlayScene, terrain: Terrain, rows_down: int) -> None:
    """Put the player on the ground by home, or `rows_down` rows into it."""
    assert play.server is not None
    size = play.tile_size
    body = next(iter(play.server.game.players.values())).body
    for _ in range(WARMUP_TICKS):
        body.x = 0.0
        body.y = (terrain.surface(0) - 3 + rows_down) * size
        body.vy = 0
        play.tick()
    play.camera.center_on((body.x, body.y))
    # Skip the time the sky takes to settle on the land in view.
    play.renderer.biome_sky.update({"plains": 1.0}, SETTLE_SECONDS)


def test_scenery_shows_on_the_surface_and_not_underground(app: App) -> None:
    """Distant hills and trees are one draw call: on, then gone below."""
    play, terrain = scenery_scene(app)
    place_on_land(play, terrain, 0)
    with_hills = draw(app, play)
    assert app.scenery.draw_calls == 1
    assert play.renderer.biome_sky.land > MIN_LAND
    # The same view without them differs where the hills stand.
    with patch.object(app.scenery, "draw"):
        bare = draw(app, play)
    changed = (with_hills.astype(int) != bare.astype(int)).any(axis=2)
    assert changed.mean() > MIN_SCENERY_SHARE
    # Deep in the ground nothing of them is drawn (the shade of a pit, which
    # is, is left out here).
    place_on_land(play, terrain, DEEP_ROWS)
    with hills_only(app):
        draw(app, play)
    assert app.scenery.draw_calls == 0
    play.leave()


def test_a_dug_out_valley_keeps_the_sky_open(app: App) -> None:
    """Deep in a pit the hills melt into the haze instead of walling it off.

    Without the fix the body of the nearest band filled the whole opening.
    Measured on the land of terrain version 7, where the pit breaks into
    the cave under home.
    """
    play, terrain = scenery_scene(app, SHAPED_TREES_VERSION)
    place_on_land(play, terrain, 0)
    tiles = play.world.tilemap
    size = play.tile_size
    top = terrain.surface(0)
    for x in range(-PIT_HALF_WIDTH, PIT_HALF_WIDTH + 1):
        for y in range(top - 6, top + PIT_DEPTH + 4):
            tiles.set(x, y, 0)
            tiles.set_wall(x, y, 0)
    height = app.screen[1]
    lower = slice(height * 2 // 3, height)
    middle = slice(app.screen[0] // 4, app.screen[0] * 3 // 4)

    def covered_by_hills(rows_down: int) -> float:
        """Share of the lower middle of the screen the hills change.

        Returns:
            float: A share from 0 to 1.

        """
        play.camera.center_on((0.0, (top + rows_down) * size))
        # The shade the sky gets in a pit is not the hills'.
        with hills_only(app):
            with_hills = draw(app, play)
        with patch.object(app.scenery, "draw"):
            bare = draw(app, play)
        change = np.abs(with_hills.astype(int) - bare.astype(int)).max(axis=2)
        return float((change[lower, middle] > VISIBLE_CHANGE).mean())

    assert covered_by_hills(-2) > MIN_WALL_SHARE
    assert covered_by_hills(PIT_DEPTH // 2) < MAX_OPEN_SHARE
    play.leave()


def test_scenery_follows_the_time_of_day(app: App) -> None:
    """The hills are darker at midnight than at noon."""
    play, terrain = scenery_scene(app)
    place_on_land(play, terrain, 0)
    rate = app.content.game.tick_rate
    band = slice(app.screen[1] // 2 - HILLS_BAND, app.screen[1] // 2)

    def brightness(day_phase: float) -> float:
        """Mean brightness of the strip of screen where the hills are.

        Returns:
            float: The mean.

        """
        play.world.clock = int(((day_phase - START) % 1) * DAY_SECONDS * rate)
        return float(draw(app, play)[band].astype(int).mean())

    assert brightness(0.0) < brightness(0.5) / 2
    play.leave()


def test_sky_tint_never_jumps_while_scrolling(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sweeping across biomes changes the sky colors a little each frame."""
    import numpy as np  # ruff: ignore[import-outside-top-level]

    from sch5n.world.save import World  # ruff: ignore[import-outside-top-level]
    from sch5n.world.terrain import Terrain  # ruff: ignore[import-outside-top-level]
    from sch5n.world.tilemap import TileMap  # ruff: ignore[import-outside-top-level]

    tiles = TileMap(app.content.blocks)
    terrain = Terrain(app.content.blocks, 6)
    tiles.terrain = terrain
    play = PlayScene.singleplayer(app, World("t", tiles, {}))
    assert play.server is not None
    size = app.content.game.tile_size
    for _ in range(WARMUP_TICKS):
        play.tick()
    body = next(iter(play.server.game.players.values())).body
    seen: list[tuple[int, ...]] = []
    original = app.sky.draw

    def spy(
        config: SkyConfig,
        camera: Camera,
        screen: tuple[int, int],
        horizon: float,
        surface: float | None = None,
    ) -> None:
        seen.append((*config.horizon, *config.middle, *config.zenith))
        return original(config, camera, screen, horizon, surface)

    app.sky.draw = spy  # type: ignore[method-assign]
    # The sky eases by the time a frame took; a slow machine (or a busy one
    # running other tests) made the steps larger. Every frame takes 1/60 s.
    clock = [0.0]
    monkeypatch.setattr(
        world_view, "time", SimpleNamespace(monotonic=lambda: clock[0])
    )
    play.renderer._sky_time = 0.0  # ruff: ignore[private-member-access]
    try:
        for frame in range(240):
            column = frame * 6 - 300
            body.x = column * size
            body.y = (terrain.surface(column) - 3) * size
            body.vy = 0
            play.tick()
            clock[0] += 1 / 60
            draw(app, play)
    finally:
        app.sky.draw = original  # type: ignore[method-assign]
    steps = np.abs(np.diff(np.array(seen, dtype=float), axis=0))
    assert steps.max() <= 6  # ruff: ignore[magic-value-comparison]


def test_sign_text_box_opens_and_the_text_shows_in_the_world(app: App) -> None:
    """The box opens for a new sign, saves its text, and it gets drawn."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    server = play.server
    assert server is not None
    player = next(iter(server.game.players.values()))
    size = app.content.game.tile_size
    tile = (
        int(player.body.center[0] // size) + 1,
        int(player.body.center[1] // size),
    )
    server.game.tilemap.set(*tile, app.content.blocks.id_of("sign"))
    server.game.new_signs.append((next(iter(server.game.players)), tile))
    for _ in range(3):
        play.tick()
    assert play.sign_box.open
    for char in "Hi":
        play.on_event(CharEvent(char))
    play.on_event(KeyEvent(keys.KEY_ENTER, keys.PRESS, 0))
    assert not play.sign_box.open
    for _ in range(4):
        play.tick()
    assert play.world.signs[tile] == "Hi"
    play.render()
    play.leave()


def test_effect_icons_and_night_vision_draw(app: App) -> None:
    """The HUD shows the effects of the player, and night vision draws."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    before = draw(app, play)
    player = play.player
    assert player is not None
    player.vitals.effects.apply(EffectKind.NIGHT_VISION, POTION_TICKS)
    player.vitals.effects.apply(EffectKind.SWIFTNESS, POTION_TICKS)
    assert (draw(app, play) != before).any()


class Recorder:
    """Stands in for a sprite batch and keeps what is queued."""

    def __init__(self) -> None:
        """Start with nothing queued."""
        self.queued: list[np.ndarray] = []
        self.origin = (0.0, 0.0)

    def extend(
        self,
        _texture: object,
        instances: np.ndarray,
        *,
        relative: bool = False,
    ) -> None:
        """Remember a block of instances."""
        del relative
        self.queued.append(instances)


def test_walls_are_drawn_first_and_dimmed(app: App) -> None:
    """Background walls go in before the blocks, darker than them."""
    content = app.content
    tilemap = TileMap(content.blocks)
    tilemap.set(1, 1, content.blocks.id_of("stone"))
    wall = content.blocks.wall_id_of("dirt_backwall")
    tilemap.set_wall(1, 1, wall)
    tilemap.set_wall(2, 1, wall)
    assert app.assets.wall_uvs[wall].any()
    size = content.game.tile_size
    recorder = Recorder()
    TileRenderer(app.assets, size).draw(
        cast("SpriteBatch", recorder),
        tilemap,
        Rect(0, 0, 4 * size, 4 * size),
        breakage=False,
    )
    walls, blocks, _edges = recorder.queued
    assert len(blocks) == 1
    # The walls come first, then the rims along them, dimmed the same way.
    assert (walls[:WALL_TILES, 8:11] == WALL_SHADE).all()
    assert len(walls) > WALL_TILES
    assert (walls[WALL_TILES:, 8:11] <= WALL_SHADE).all()
    assert (blocks[:, 8:12] == WHITE).all()


def queued_rows(
    app: App, tilemap: TileMap, renderer: TileRenderer | None = None
) -> list[np.ndarray]:
    """Draw some tiles into a recorder.

    Returns:
        list[np.ndarray]: Walls, blocks and edge overlays, as queued.

    """
    size = app.content.game.tile_size
    recorder = Recorder()
    (renderer or TileRenderer(app.assets, size)).draw(
        cast("SpriteBatch", recorder),
        tilemap,
        Rect(-size, -size, 70 * size, 8 * size),
        breakage=False,
    )
    return recorder.queued


def test_edges_follow_neighbours_even_across_chunks(app: App) -> None:
    """Joining two stones takes their rims away, also over a chunk border."""
    blocks = app.content.blocks
    stone = blocks.id_of("stone")
    renderer = TileRenderer(app.assets, app.content.game.tile_size)
    tilemap = TileMap(blocks)
    last = CHUNK_SIZE - 1
    tilemap.set(last, 1, stone)
    (_, _, alone) = queued_rows(app, tilemap, renderer)
    assert len(alone) == 1
    tilemap.set(CHUNK_SIZE, 1, stone)
    (_, _, joined) = queued_rows(app, tilemap, renderer)
    assert len(joined) == JOINED_RIMS
    # The first stone's rim lost its east side though its chunk is unchanged.
    first = joined[joined[:, 0] == last * app.content.game.tile_size]
    assert first[0, 4:8].tolist() != alone[0, 4:8].tolist()
    tilemap.set(CHUNK_SIZE, 1, 0)
    (_, _, apart) = queued_rows(app, tilemap, renderer)
    assert np.array_equal(apart, alone)


def test_trunks_show_roots_and_a_top(app: App) -> None:
    """The lowest log of a stack has the root texture, the highest the top."""
    blocks = app.content.blocks
    log = blocks.id_of("oak_log")
    tilemap = TileMap(blocks)
    for y in range(1, 5):
        tilemap.set(2, y, log, 3)
    (_, rows, _) = queued_rows(app, tilemap)
    size = app.content.game.tile_size
    uvs = {int(row[1] // size): row[4:8].tolist() for row in rows}
    root, top = app.assets.end_uvs[log]
    assert uvs[4] == root.tolist()
    assert uvs[1] == top.tolist()
    assert uvs[2] == uvs[3] == app.assets.block_uvs[log, 3].tolist()
    tilemap.set(2, 5, log, 3)
    (_, rows, _) = queued_rows(app, tilemap)
    uvs = {int(row[1] // size): row[4:8].tolist() for row in rows}
    assert uvs[4] == app.assets.block_uvs[log, 3].tolist()
    assert uvs[5] == root.tolist()


def test_an_ore_is_drawn_over_the_rock_it_sits_in(app: App) -> None:
    """A vein in sandstone shows sandstone, not the grey of stone."""
    blocks = app.content.blocks
    sandstone, stone, gold = (
        blocks.id_of(n) for n in ("sandstone", "stone", "gold")
    )
    size = app.content.game.tile_size
    tilemap = TileMap(blocks)
    for x in range(1, 4):
        for y in range(1, 4):
            tilemap.set(x, y, sandstone, 2)
    tilemap.set(2, 2, gold, 2)
    (_, rows, veins, _) = queued_rows(app, tilemap)
    base = {(int(r[0] // size), int(r[1] // size)): r for r in rows}
    assert (
        base[2, 2][4:8].tolist() == app.assets.block_uvs[sandstone, 2].tolist()
    )
    assert len(veins) == 1
    assert veins[0, 4:8].tolist() == app.assets.veins.uvs[gold, 2].tolist()
    # With stone around it, it is the picture it was drawn on.
    tilemap.set(1, 1, stone)
    for x in range(1, 4):
        for y in range(1, 4):
            tilemap.set(x, y, stone, 2)
    tilemap.set(2, 2, gold, 2)
    (_, rows, _, _) = queued_rows(app, tilemap)
    base = {(int(r[0] // size), int(r[1] // size)): r for r in rows}
    assert base[2, 2][4:8].tolist() == app.assets.block_uvs[stone, 2].tolist()


VEIN_SHARE = (0.03, 0.6)
"""Least and most of a vein picture that is ore."""


def test_a_vein_is_only_the_ore_and_covers_no_rock(app: App) -> None:
    """The vein of every ore is see-through where its host shows."""
    if is_gles(app.ctx):
        # moderngl reads textures with glGetTexImage, which ES lacks; the
        # loader has no stand-in, so the call would crash.
        pytest.skip("Texture.read does not work on OpenGL ES")
    blocks = app.content.blocks
    pixels = app.assets.atlas.read()
    side = app.content.game.tile_size
    width = app.assets.atlas.width
    stone_alpha = []
    for ore in ("copper", "iron", "platinum"):
        uv = app.assets.veins.uvs[blocks.id_of(ore), 0]
        x0, y0 = round(uv[0] * width), round(uv[1] * app.assets.atlas.height)
        tile = np.frombuffer(pixels, dtype=np.uint8).reshape(
            app.assets.atlas.height, width, 4
        )[y0 : y0 + side, x0 : x0 + side]
        stone_alpha.append((tile[..., 3] > 0).mean())
    assert all(VEIN_SHARE[0] < share < VEIN_SHARE[1] for share in stone_alpha)


def test_a_busy_landscape_stays_within_the_draw_budget(app: App) -> None:
    """Edges are part of the same batch: no extra draw calls."""
    blocks = app.content.blocks
    tilemap = TileMap(blocks)
    names = ("stone", "dirt", "sand", "grass", "snow", "copper")
    for x in range(-5, 40):
        for y in range(3, 12):
            tilemap.set(x, y, blocks.id_of(names[(x // 4 + y // 3) % 6]))
    size = app.content.game.tile_size
    app.batch.draw_calls = 0
    app.batch.begin(app.screen, (0.0, 0.0), 1.0)
    TileRenderer(app.assets, size).draw(
        app.batch, tilemap, Rect(0, 0, 40 * size, 12 * size), breakage=False
    )
    app.batch.flush()
    assert app.batch.draw_calls <= EDGE_DRAW_CALLS


def test_a_game_with_walls_renders(app: App) -> None:
    """The night, the sun and the tiles cope with walls on screen."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    server = play.server
    assert server is not None
    player = next(iter(server.game.players.values()))
    size = app.content.game.tile_size
    column = int(player.body.center[0] // size)
    row = int(player.body.center[1] // size)
    wall = app.content.blocks.wall_id_of("plank_backwall")
    for dx in range(-3, 4):
        for dy in range(-3, 2):
            server.game.tilemap.set_wall(column + dx, row + dy, wall)
    for _ in range(3):
        play.tick()
    assert play.world.tilemap.get_wall(column, row) == wall
    play.render()
    play.leave()


SMALL_SCREEN = (800, 600)
"""A small window; the menus and panels must still fit it."""
LONG_NAME = "A very long world name that cannot fit any button at all"
FIELD_ROOM = 100


@pytest.fixture
def small_screen(app: App) -> Iterator[None]:
    """Lay scenes out for a small window, without resizing the real one."""
    full = app.screen
    app.screen = SMALL_SCREEN
    yield
    app.screen = full


def assert_buttons_fit(app: App, buttons: list[Button]) -> None:
    """Check that buttons are on screen and show their whole labels."""
    width, height = app.screen
    font = app.ui.button.font_size
    for button in buttons:
        rect = button.rect
        assert rect.x >= 0
        assert rect.y >= 0
        assert rect.right <= width, button.id
        assert rect.bottom <= height, button.id
        shown = button.shown_label(app.text, app.ui)
        assert shown == button.label
        assert app.text.measure(shown, font)[0] <= rect.w - 2 * BUTTON_PADDING


def test_long_text_is_shortened_to_fit(app: App) -> None:
    """Text too wide ends in an ellipsis and fits; short text is kept."""
    fitted = app.text.fit("x" * 80, 16, FIELD_ROOM)
    assert fitted.endswith("...")
    assert app.text.measure(fitted, 16)[0] <= FIELD_ROOM
    assert app.text.fit("ok", 16, FIELD_ROOM) == "ok"


def test_text_field_keeps_the_caret_in_view(app: App) -> None:
    """A field longer than its box scrolls to the end of the text."""
    field = TextField("f", "", Rect(0, 0, 120, 36), "y" * 60)
    first, shown = field.visible(app.text, 16, FIELD_ROOM)
    assert first > 0
    assert app.text.measure(shown, 16)[0] <= FIELD_ROOM
    assert first + len(shown) == len(field.text)
    short = TextField("f", "", Rect(0, 0, 120, 36), "ab")
    assert short.visible(app.text, 16, FIELD_ROOM) == (0, "ab")


@pytest.mark.usefixtures("small_screen")
@pytest.mark.parametrize("in_game", [False, True])
def test_settings_fit_a_small_window(app: App, *, in_game: bool) -> None:
    """Panel, sidebar and every footer button stay on a small screen."""
    play = PlayScene.singleplayer(app) if in_game else None
    back = play or MainMenu(app)
    width, height = app.screen
    for page in Page:
        settings = SettingsScene(app, back=back, in_game=in_game, page=page)
        settings.layout()
        panel = settings.panel
        assert panel.x >= 0
        assert panel.right <= width
        assert panel.bottom <= height
        assert_buttons_fit(app, settings.sidebar + settings.buttons)
        assert settings.table.area.right <= panel.right
        for button in settings.buttons:
            assert button.rect.y >= panel.bottom
        for i, first in enumerate(settings.buttons):
            for second in settings.buttons[i + 1 :]:
                assert not first.rect.collides(second.rect)
    if play is not None:
        play.leave()


@pytest.mark.parametrize("language", ["en", "hu"])
def test_the_settings_hint_wraps_instead_of_being_cut(
    app: App, language: str
) -> None:
    """In a narrow window the note under the table takes a second line."""
    full = app.screen
    try:
        app.screen = (420, 480)
        set_language(language)
        settings = SettingsScene(app, back=MainMenu(app), page=Page.CONTROLS)
        settings.layout()
        settings.message = tr(CONTROLS_NOTE)
        drawn: list[str] = []
        with patch.object(
            settings, "_text", lambda line, *_: drawn.append(line)
        ):
            settings.render()
        shown = [line for line in drawn if line in settings.message]
        assert len(shown) > 1
        assert " ".join(shown) == settings.message
        assert len(shown) <= MESSAGE_LINES
        assert not any(line.endswith(("...", "\u2026")) for line in drawn)
    finally:
        app.screen = full
        set_language("en")


@pytest.mark.usefixtures("small_screen")
def test_long_world_names_stay_inside_their_buttons(
    app: App, tmp_path: Path
) -> None:
    """A world's name is shortened, and its last played time kept."""
    now = time.time()
    worlds = WorldsScene(app, back=MainMenu(app))
    worlds.worlds = [
        WorldInfo(LONG_NAME, tmp_path / "a.json", now, favorite=True),
        WorldInfo("Short", tmp_path / "b.json", now),
    ]
    worlds.layout()
    assert_buttons_fit(app, worlds.world_buttons + worlds.side_buttons)
    first, second = worlds.world_buttons
    assert first.label.startswith("A very long")
    assert "..." in first.label
    assert first.label.endswith(")")
    assert second.label.startswith("Short")
    assert "..." not in second.label


@pytest.mark.usefixtures("small_screen")
@pytest.mark.parametrize("block", ["chest", "large_chest", "furnace"])
def test_container_panels_fit_a_small_window(app: App, block: str) -> None:
    """An open chest or furnace is framed on screen, clear of the rest."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    server = play.server
    assert server is not None
    player = play.player
    assert player is not None
    play.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
    size = play.tile_size
    tile = (
        int(player.body.center[0] // size) + 1,
        int((player.body.y + player.body.h) // size) - 1,
    )
    server.game.tilemap.set(*tile, app.content.blocks.id_of(block))
    play.session.open_chest(*tile)
    for _ in range(4):
        play.tick()
    assert play.world.chest is not None
    play.update_layout()
    area = play._chest_area()  # ruff: ignore[private-member-access]
    width, height = app.screen
    assert area.x >= 0
    assert area.right <= width
    assert area.bottom <= height
    taken = play._occupied()[:-1]  # ruff: ignore[private-member-access]
    for rect in taken:
        assert not area.collides(rect)
    play.leave()


def open_container(app: App, play: PlayScene, block: str) -> None:
    """Put a chest or furnace by the player, open it and the inventory."""
    server = play.server
    assert server is not None
    player = play.player
    assert player is not None
    play.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
    size = play.tile_size
    tile = (
        int(player.body.center[0] // size) + 1,
        int((player.body.y + player.body.h) // size) - 1,
    )
    server.game.tilemap.set(*tile, app.content.blocks.id_of(block))
    play.session.open_chest(*tile)
    for _ in range(4):
        play.tick()
    assert play.world.chest is not None
    play.update_layout()


@pytest.mark.usefixtures("small_screen")
def test_large_chest_scrolls_in_a_small_window(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rows that do not fit under the inventory scroll with the wheel."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    open_container(app, play, "large_chest")
    layout = play.chest_layout
    assert layout.max_scroll > 0
    area = play._chest_area()  # ruff: ignore[private-member-access]
    assert area.bottom <= app.screen[1] - app.ui.outer_padding
    shown = layout.shown(hotbar_only=False)
    assert shown[0] == 0
    assert len(shown) == layout.rows_shown * layout.columns
    hidden = len(shown)
    assert layout.slot_at(layout.slot_rect(0).center, hotbar_only=False) == 0
    assert draw(app, play).any()

    monkeypatch.setattr(
        type(app.window), "mouse_pos", property(lambda _: area.center)
    )
    play.on_event(ScrollEvent(0, -1))
    scrolled = play.chest_layout
    assert scrolled.scroll == 1
    assert scrolled.shown(hotbar_only=False)[0] == layout.columns
    # The first slot of the new top row is where the first one was.
    assert scrolled.slot_rect(layout.columns) == layout.slot_rect(0)
    assert (
        scrolled.slot_at(scrolled.slot_rect(hidden).center, hotbar_only=False)
        == hidden
    )
    for _ in range(layout.rows):
        play.on_event(ScrollEvent(0, -1))
    assert play.chest_layout.scroll == layout.max_scroll
    play.on_event(ScrollEvent(0, 1))
    assert play.chest_layout.scroll == layout.max_scroll - 1
    assert draw(app, play).any()
    play.leave()


@pytest.mark.parametrize("block", ["chest", "large_chest"])
def test_big_windows_show_every_chest_row(app: App, block: str) -> None:
    """With room enough, nothing scrolls."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    open_container(app, play, block)
    assert play.chest_layout.max_scroll == 0
    play.leave()


UI_PIXELS = (2, 3, 4, 5, 6)
"""UI pixel sizes the GUI scales and the window heights give."""
BIG_SCREEN = (1920, 1080)


def slot_boxes(
    play: PlayScene, *, palette: bool
) -> list[tuple[str, Rect, Rect]]:
    """Gather the slots of the inventory and the container, or the palette.

    Returns:
        list[tuple[str, Rect, Rect]]: Grid name, inner and border rectangle.

    """
    inventory, crafting = play.inventory_layout, play.crafting_layout
    grids: dict[str, list[Rect]] = {}
    if palette:
        grid = play.palette.grid
        assert grid is not None
        grids["palette"] = [
            grid.slot_rect(i) for i in grid.shown(hotbar_only=False)
        ]
    else:
        grids["inventory"] = [
            inventory.slot_rect(i) for i in range(inventory.slot_count)
        ]
        grids["crafting"] = [
            crafting.slot_rect(i) for i in range(crafting.side**2)
        ] + [crafting.result_rect]
        grids["armor"] = [
            play.armor_layout.slot_rect(i)
            for i in range(play.armor_layout.slot_count)
        ]
        chest = play.chest_layout
        grids["chest"] = [
            chest.slot_rect(i) for i in chest.shown(hotbar_only=False)
        ]
    return [
        (name, rect, rect.inflated(inventory.border))
        for name, rects in grids.items()
        for rect in rects
    ]


def assert_slots_are_crisp(
    play: PlayScene, unit: int, *, palette: bool = False
) -> None:
    """Check slots sit on whole UI pixels and no two boxes touch."""
    boxes = slot_boxes(play, palette=palette)
    for name, inner, box in boxes:
        for value in (*inner.center, inner.x, inner.y, inner.w, inner.h):
            assert float(value * 2).is_integer(), name
        for value in (box.x, box.y, box.w, box.h):
            assert value % unit == 0, (name, box)
    for index, (name, _, a) in enumerate(boxes):
        for other, _, b in boxes[index + 1 :]:
            apart = (
                a.right + unit <= b.x
                or b.right + unit <= a.x
                or a.bottom + unit <= b.y
                or b.bottom + unit <= a.y
            )
            assert apart, (name, other, a, b)


@pytest.mark.parametrize("block", ["chest", "large_chest", "furnace"])
def test_slot_grids_are_whole_pixels_with_a_gap(app: App, block: str) -> None:
    """At every GUI size and UI pixel, no slot touches or overlaps another."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    open_container(app, play, block)
    full, pixel = app.screen, app.batch.ui_pixel
    try:
        app.screen = BIG_SCREEN
        for unit in UI_PIXELS:
            app.batch.ui_pixel = unit
            play.layout()
            play.palette.place(
                play.inventory_layout, (700.0, 16.0, 1900.0, 1060.0)
            )
            assert_slots_are_crisp(play, unit)
            assert_slots_are_crisp(play, unit, palette=True)
    finally:
        app.screen, app.batch.ui_pixel = full, pixel
        play.leave()


def test_empty_settings_pages_do_not_leave_an_empty_panel(app: App) -> None:
    """A short page's panel ends at its content, and the footer follows."""
    menu = MainMenu(app)
    audio = SettingsScene(app, back=menu, page=Page.AUDIO)
    controls = SettingsScene(app, back=menu, page=Page.CONTROLS)
    audio.layout()
    controls.layout()
    assert audio.panel.h < controls.panel.h
    # Every options page is as tall as the longest, Interface.
    assert audio.panel.h < app.screen[1] * 0.72
    for scene in (audio, controls):
        assert scene.panel.bottom <= app.screen[1]
        for button in scene.buttons:
            assert button.rect.y == pytest.approx(
                scene.panel.bottom + FOOTER_MARGIN
            )
    # Pages with a few options are as tall as each other.
    heights = {
        SettingsScene(app, back=menu, page=page).panel.h
        for page in (Page.VIDEO, Page.AUDIO, Page.INTERFACE, Page.MULTIPLAYER)
    }
    assert len(heights) == 1


def test_audio_note_does_not_deny_the_sound(app: App) -> None:
    """There is sound now, and the page note must not say otherwise."""
    note = SettingsScene(app, back=MainMenu(app), page=Page.AUDIO).message
    assert note
    assert "no sound" not in note.lower()


def test_settings_rows_are_spaced_like_the_sidebar(app: App) -> None:
    """Row buttons and sidebar buttons share their height and gaps."""
    settings = SettingsScene(app, back=MainMenu(app), page=Page.VIDEO)
    height = app.ui.button.height
    sidebar_gap = settings.sidebar[1].rect.y - settings.sidebar[0].rect.bottom
    assert sidebar_gap == GAP
    first = settings.table.cell_rect(0, 0, 0)
    second = settings.table.cell_rect(1, 0, 0)
    assert first.h == height
    assert second.y - first.bottom == GAP
    assert settings.table.cell_rect(0, 1, 0).x - first.right == GAP
    for button in settings.buttons[1:]:
        before = settings.buttons[settings.buttons.index(button) - 1]
        assert button.rect.x - before.rect.right == GAP


def test_text_fields_light_up_under_the_mouse(app: App) -> None:
    """A hovered field is drawn with the hover color, like buttons."""
    field = TextField("f", "Label", Rect(100, 100, 200, 36), "text")
    centre = field.rect.center
    probe = (int(field.rect.right - 6), int(centre[1]))

    def inside_color(mouse: tuple[float, float]) -> np.ndarray:
        """Draw the field and read a background pixel of it.

        Returns:
            np.ndarray: RGB of the pixel.

        """
        app.clear((0, 0, 0))
        app.batch.begin(app.screen)
        field.track_mouse(mouse)
        field.draw(app.batch, app.text, app.ui, focused=False, caret=False)
        app.batch.flush()
        return read_pixels(app)[probe[1], probe[0]].astype(int)

    away = inside_color((0, 0))
    over = inside_color(centre)
    assert not field.contains((0, 0))
    assert over.sum() > away.sum()


def test_a_full_field_keeps_its_count_clear_of_its_label(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A long label is cut short rather than run into the "64/64" count."""
    field = TextField(
        "f", "Server address (host or host:port)", Rect(100, 100, 200, 36)
    )
    field.text = "a" * 64
    drawn: list[str] = []
    real = app.text.draw

    def spy(batch: SpriteBatch, text: str, *args: object) -> None:
        drawn.append(text)
        real(batch, text, *args)  # pyright: ignore[reportArgumentType]

    monkeypatch.setattr(app.text, "draw", spy)
    app.batch.begin(app.screen)
    field.draw(app.batch, app.text, app.ui, focused=True, caret=False)
    app.batch.flush()
    label, count = drawn[0], drawn[1]
    assert count == "64/64"
    assert label != field.label
    assert label.endswith(("...", "\u2026"))
    size = app.ui.font(FIELD_LABEL_SIZE)
    used = app.text.measure(label, size)[0] + app.text.measure(count, size)[0]
    assert used < field.rect.w


def test_worlds_panel_fits_its_content(app: App, tmp_path: Path) -> None:
    """An empty list does not leave room for six worlds; Esc undoes Sure?."""
    worlds = WorldsScene(app, back=MainMenu(app))
    worlds.worlds = []
    worlds.layout()
    empty = worlds.panel.h
    now = time.time()
    worlds.worlds = [
        WorldInfo(f"w{i}", tmp_path / f"{i}.json", now) for i in range(3)
    ]
    worlds.layout()
    assert worlds.panel.h > empty
    assert empty < 300  # ruff: ignore[magic-value-comparison]
    worlds.on_event(click(worlds.side_buttons[1].rect.center))
    assert worlds.confirming == 0
    assert worlds.side_buttons[1].label == "Sure?"
    app.switch(worlds)
    worlds.on_event(press(keys.KEY_ESCAPE))
    assert worlds.confirming is None
    assert worlds.side_buttons[1].label == "Delete"
    assert app.pending_scene is worlds
    worlds.on_event(press(keys.KEY_ESCAPE))
    assert app.pending_scene is worlds.back


def test_achievements_list_ends_on_a_whole_row(app: App) -> None:
    """Rows are as tall as their own text; the footer follows the panel."""
    play = PlayScene.singleplayer(app)
    screen = AchievementsScene(app, back=play, game=play)
    rows = len(screen.listed)
    assert screen.area.h > 0
    assert screen.is_visible(0)
    assert screen.back_button.rect.y == pytest.approx(
        screen.panel.bottom + app.ui.px(FOOTER_MARGIN)
    )
    screen.scroll = screen.max_scroll
    assert screen.is_visible(rows - 1)
    play.leave()


@pytest.mark.parametrize("language", ["en", "hu"])
def test_achievement_text_stays_inside_its_row(
    app: App, language: str
) -> None:
    """A long description is cut with an ellipsis, not run out of the panel."""
    play = PlayScene.singleplayer(app)
    full = app.screen
    try:
        app.screen = (640, 480)
        set_language(language)
        screen = AchievementsScene(app, back=play, game=play)
        screen.layout()
        drawn: list[tuple[str, float, int]] = []
        real = app.text.draw

        def record(
            batch: SpriteBatch,
            text: str,
            pos: tuple[float, float],
            style: TextStyle,
        ) -> None:
            box = app.text.measure(text, style.size)
            left = anchored(pos, box, style.anchor)[0]
            drawn.append((text, left, style.size))
            real(batch, text, pos, style)

        with patch.object(app.text, "draw", record):
            screen.render()
        assert drawn
        for text, left, size in drawn:
            width = app.text.measure(text, size)[0]
            assert left + width <= screen.panel.right, text
    finally:
        app.screen = full
        set_language("en")
        play.leave()


def test_tab_moves_between_the_new_world_fields(app: App) -> None:
    """Tab goes on from field to field; Shift+Tab goes back."""
    menu = MainMenu(app)
    scene = NewWorldScene(app, menu, menu)
    assert scene.focused is scene.world_name
    scene.on_event(press(keys.KEY_TAB))
    assert scene.focused is scene.seed_field
    scene.on_event(press(keys.KEY_TAB, keys.MOD_SHIFT))
    assert scene.focused is scene.world_name
    app.switch(scene)
    scene.on_event(press(keys.KEY_ESCAPE))
    assert app.pending_scene is menu


def test_enter_answers_the_unsaved_changes_question(
    app: App, tmp_path: Path
) -> None:
    """Enter takes the first button of the question: save and quit."""
    target = tmp_path / "m.json"
    editor = MapScene(app, target, editing=True)
    editor.tilemap.set(1, 2, 1)
    editor.on_event(press(keys.KEY_ESCAPE))
    assert editor.prompting
    editor.layout()
    editor.on_event(press(keys.KEY_ENTER))
    assert target.exists()
    assert app.close_confirmed()
    app.window.close(requested=False)
    app.close_guard = None


def test_a_creative_world_shows_the_item_palette(app: App) -> None:
    """The Mode button picks creative; its inventory then lists all items."""
    menu = MainMenu(app)
    scene = NewWorldScene(app, WorldsScene(app, back=menu), menu)
    mode = next(b for b in scene.buttons if b.id == "mode")
    assert mode.label == "Mode: Survival"
    scene.on_event(click(mode.rect.center))
    mode = next(b for b in scene.buttons if b.id == "mode")
    assert mode.label == "Mode: Creative"
    scene.world_name.text = "Creative render"
    scene.on_event(press(keys.KEY_ENTER))
    play = started(app)
    assert isinstance(play, PlayScene)
    try:
        assert play.world.mode is GameMode.CREATIVE
        assert play.server is not None
        assert play.server.game.setup.mode is GameMode.CREATIVE
        for _ in range(WARMUP_TICKS):
            play.tick()
        play.inventory_open = True
        play.update_layout()
        draw(app, play)
        assert play.palette.usable
        pos = (
            play.palette.grid.slot_rect(0).center
            if play.palette.grid
            else (
                0.0,
                0.0,
            )
        )
        play.on_event(click(pos))
        for _ in range(WARMUP_TICKS):
            play.tick()
        assert play.world.inventory.cursor is not None
        assert play.world.inventory.cursor.item is play.palette.shown[0]
        beside = play.trash.beside
        assert beside is not None
        rect = beside.slot_rect(0)
        assert not rect.collides(play.palette.frame)
        assert rect.x > play.palette.frame.right
        assert rect.right < app.screen[0]
        pixels = draw(app, play)
        assert slot_contrast(pixels, rect) > MIN_HINT_CONTRAST
        trash_click(play, rect)
        assert play.world.inventory.cursor is None
    finally:
        play.leave()


def test_middle_click_sorts_the_chest_and_the_backpack(app: App) -> None:
    """Middle click sorts the open chest, or the backpack without hotbar."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    server = play.server
    assert server is not None
    player = play.player
    assert player is not None
    size = play.tile_size
    tile = (
        int(player.body.center[0] // size) + 1,
        int((player.body.y + player.body.h) // size) - 1,
    )
    server.game.tilemap.set(*tile, app.content.blocks.id_of("chest"))
    for _ in range(3):
        play.tick()
    play.session.open_chest(*tile)
    play.inventory_open = True
    for _ in range(3):
        play.tick()
    play.update_layout()
    stick = app.content.items["stick"]
    chest = server.game.chest_at(*tile)
    assert chest is not None
    chest.slots[5] = ItemStack(stick, 3)
    chest.slots[9] = ItemStack(stick, 4)
    mine = next(iter(server.game.players.values())).inventory
    mine.slots[0] = ItemStack(stick, 1)
    mine.slots[HOTBAR_SIZE + 3] = ItemStack(stick, 2)
    mine.slots[HOTBAR_SIZE + 6] = ItemStack(stick, 5)
    for _ in range(3):
        play.tick()
    assert play.world.chest is not None

    def middle(pos: tuple[float, float]) -> None:
        play.on_event(
            MouseButtonEvent(keys.MOUSE_BUTTON_MIDDLE, keys.PRESS, 0, pos)
        )
        for _ in range(3):
            play.tick()

    middle(play.chest_layout.slot_rect(20).center)
    assert [s.amount if s else 0 for s in chest.slots[:2]] == [7, 0]
    middle(play.inventory_layout.slot_rect(HOTBAR_SIZE + 12).center)
    assert [s.amount if s else 0 for s in mine.slots[HOTBAR_SIZE:][:2]] == [
        7,
        0,
    ]
    assert mine.slots[0] is not None
    assert mine.slots[0].amount == 1
    play.on_event(KeyEvent(keys.KEY_ESCAPE, keys.PRESS, 0))


def test_an_achievement_in_chat_shows_its_description_on_hover(
    app: App,
) -> None:
    """The title in an unlock line is a link with the achievement's tooltip."""
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    achievement = app.content.achievements[0]
    play.chat.add(
        ChatMessage(
            kind=ChatKind.SYSTEM,
            text=f"ann unlocked {{achievement:{achievement.id}}}",
        ),
        play.ticks,
    )
    play.chat.open = True
    assert draw(app, play).any()
    (rect, link), *_ = play.chat.link_rects
    assert link == ChatLink(LinkKind.ACHIEVEMENT, achievement.id)
    middle = (rect[0] + rect[2] / 2, rect[1] + rect[3] / 2)
    assert play.chat.link_at(middle) == link
    lines = play.link_tooltip(link)
    assert lines is not None
    assert [line.text for line in lines] == [
        achievement.title,
        achievement.description,
    ]
    assert play.link_tooltip(ChatLink(LinkKind.ACHIEVEMENT, "nope")) is None
    play.leave()


def test_no_dropped_item_is_drawn_bigger_than_its_drop_size(app: App) -> None:
    """Walls and the like are not left twice the size of other drops."""
    for item in app.content.items:
        shown = app.assets.ground_items[item.name]
        assert max(shown.width, shown.height) <= item.spec.drop_size, item.name


LAYOUT_WINDOWS = (
    (800, 600),
    (1024, 768),
    (1280, 720),
    (1920, 1080),
    (2560, 1440),
)
"""Window sizes the HUD must lay out in without overlaps."""
PHONE_WINDOWS = ((2400, 1080), (1200, 540))
"""Wide phone screens, tried too with the touch controls."""
LAYOUT_STATES = (
    "plain",
    "busy",
    "chat",
    "players",
    "death",
    "inventory",
    "book",
    "chest",
    "large_chest",
    "furnace",
    "creative",
)
"""What is on screen in each layout check."""
PANEL_STATES = {
    "inventory",
    "book",
    "chest",
    "large_chest",
    "furnace",
    "creative",
}


def open_panels(app: App, play: PlayScene, state: str) -> None:
    """Open the inventory, with a container or the recipe book, for a state."""
    if state in {"chest", "large_chest", "furnace"}:
        open_container(app, play, state)
        play.book.open = True
    elif state in PANEL_STATES:
        play.inventory_open = True
    play.book.open = play.book.open or state == "book"


def fill_hud(
    app: App, play: PlayScene, state: str, patch: pytest.MonkeyPatch
) -> None:
    """Switch on everything the HUD can show in a state."""
    player = play.player
    server = play.server
    assert player is not None
    assert server is not None
    if state == "plain":
        return
    open_panels(app, play, state)
    ground = player.body.y + player.body.h
    server.game.mobs[1] = Mob(
        KINDS["slime_baron"], (player.body.x + 140, ground - 96)
    )
    play.tick()
    for kind in EffectKind:
        player.vitals.effects.apply(kind, POTION_TICKS)
    player.breath = player.tuning.breath_ticks // 2
    play.show_notice("Saved the world, and a very long note about it besides")
    play.chat.add(
        ChatMessage(
            kind=ChatKind.TIP,
            text="Walls give no grip. Climbing claws let you slide down and"
            " jump off.",
        ),
        play.ticks,
    )
    for name in ("cobblestone", "stick", "leaf", "iron_axe", "apple"):
        play.pickups.popups.append(Popup(name, 3))
    play.toasts.push(app.content.achievements[0].id)
    for _ in range(20):
        play.toasts.tick()
    play.minimap_open = True
    play.debug = True
    for number in range(8):
        play.chat.add(
            ChatMessage(
                kind=ChatKind.CHAT, sender="Ann", text=f"line {number}"
            ),
            play.ticks,
        )
    if state == "chat":
        play.chat.start("/")
    if state == "players":
        patch.setattr(
            play,
            "player_list_lines",
            lambda: [
                PlayerRow(f"Player {n}", n == 0, "Forest, cave", "12 ms")
                for n in range(6)
            ],
        )
        patch.setattr(play, "_player_list_shown", lambda: True)
    if state == "death":
        play.death_ticks = DEATH_TICKS


def hud_rects(play: PlayScene) -> dict[str, Rect]:
    """Gather the rectangles of everything the HUD draws.

    Returns:
        dict[str, Rect]: Plan, hotbar, panels and the shown touch controls,
        by name.

    """
    plan = play.hud_plan()
    rects = dict(plan.rects())
    if not play.inventory_open:
        rects["hotbar"] = play.inventory_layout.bounds(hotbar_only=True)
    for index, rect in enumerate(play.panels()):
        rects[f"panel {index}"] = rect
    if play.app.touch.enabled:
        for index, rect in enumerate(play.touch.shown_rects()):
            rects[f"control {index}"] = rect
    return rects


def assert_chat_hangs(play: PlayScene, state: str) -> None:
    """Check the chat hangs under the hotbar, with the touch controls."""
    chat = play.hud_plan().chat
    hotbar = play.inventory_layout.bounds(hotbar_only=True)
    if state in {"plain", "death"} | PANEL_STATES:
        return
    assert chat is not None
    assert chat.x == hotbar.x
    assert hotbar.bottom < chat.y < play.app.screen[1] / 2


def assert_no_overlaps(
    rects: dict[str, Rect], screen: tuple[int, int]
) -> None:
    """Check every rectangle is on screen and none covers another."""
    for name, rect in rects.items():
        assert rect.x >= 0, name
        assert rect.y >= 0, name
        assert rect.right <= screen[0], (name, rect)
        assert rect.bottom <= screen[1], (name, rect)
    names = list(rects)
    for index, first in enumerate(names):
        for second in names[index + 1 :]:
            assert not rects[first].collides(rects[second]), (
                first,
                second,
                rects[first],
                rects[second],
            )


@pytest.mark.parametrize("touch", [False, True], ids=["mouse", "touch"])
@pytest.mark.parametrize("state", LAYOUT_STATES)
def test_the_hud_never_overlaps_itself(
    app: App, state: str, monkeypatch: pytest.MonkeyPatch, *, touch: bool
) -> None:
    """Nothing covers anything else, from 800x600 to 2560x1440.

    Every scale that fits is tried, with the hotbar, bars, effects, map,
    toast, boss, tips, pickups, chat, player list, F3, death message and
    every open panel; with the touch controls also their stick and
    buttons, and the chat hangs under the hotbar.
    """
    monkeypatch.setattr(app.touch, "enabled", touch)
    full, pixel = app.screen, app.batch.ui_pixel
    mode = GameMode.CREATIVE if state == "creative" else GameMode.SURVIVAL
    app.options = replace(app.options, game_mode=mode)
    try:
        for window in LAYOUT_WINDOWS + (PHONE_WINDOWS if touch else ()):
            app.screen = window
            for unit in [None, *app.gui_pixels()]:
                app.batch.ui_pixel = app.gui_pixel() if unit is None else unit
                play = PlayScene.singleplayer(app)
                for _ in range(WARMUP_TICKS):
                    play.tick()
                play.layout()
                fill_hud(app, play, state, monkeypatch)
                play.layout()
                assert_no_overlaps(hud_rects(play), window)
                if touch:
                    assert_chat_hangs(play, state)
                play.leave(save=False)
    finally:
        app.screen, app.batch.ui_pixel = full, pixel
        app.options = replace(app.options, game_mode=GameMode.SURVIVAL)


@pytest.mark.parametrize("creative", [False, True])
def test_creative_hides_the_survival_meters(
    app: App, monkeypatch: pytest.MonkeyPatch, *, creative: bool
) -> None:
    """Bars, breath and the survival tips are for survival worlds only."""
    mode = GameMode.CREATIVE if creative else GameMode.SURVIVAL
    app.options = replace(app.options, game_mode=mode)
    try:
        play = PlayScene.singleplayer(app)
        for _ in range(WARMUP_TICKS):
            play.tick()
        player = play.player
        assert player is not None
        player.breath = player.tuning.breath_ticks // 2
        player.vitals.effects.apply(EffectKind.SWIFTNESS, POTION_TICKS)
        plan = play.hud_plan()
        assert (plan.vitals is None) is creative
        assert (plan.breath is None) is creative
        assert len(plan.effects) == 1
        seen: list[Situation] = []
        monkeypatch.setattr(play.hints, "tick", seen.append)
        play.tick()
        assert seen[-1].survival is not creative
        assert draw(app, play).any()
        play.leave(save=False)
    finally:
        app.options = replace(app.options, game_mode=GameMode.SURVIVAL)


WORLD_ROW = 400.0
"""A fair width for a row of the worlds list, in pixels."""


def option_button(scene: NewWorldScene, button_id: str) -> Button:
    """Find one of the option buttons of the new world screen.

    Returns:
        Button: The button.

    """
    return next(b for b in scene.buttons if b.id == button_id)


def test_the_new_world_options_sit_in_a_tidy_grid(app: App) -> None:
    """Four options in two columns of two rows, inside the panel."""
    menu = MainMenu(app)
    scene = NewWorldScene(app, menu, menu)
    grid = [
        option_button(scene, name)
        for name in ("terrain", "mode", "difficulty", "cheats")
    ]
    left, right, below_left, below_right = (b.rect for b in grid)
    assert left.y == right.y < below_left.y == below_right.y
    assert left.x == below_left.x
    assert right.x == below_right.x > left.right
    assert left.w == right.w == below_left.w == below_right.w
    for button in scene.buttons:
        assert scene.panel.x <= button.rect.x
        assert button.rect.right <= scene.panel.right
        assert button.rect.bottom <= app.screen[1]
    assert below_right.bottom < scene.panel.bottom
    draw(app, scene)


def test_the_new_world_screen_starts_normal_with_cheats_off(app: App) -> None:
    """Both new options have a safe default, shown on their buttons."""
    menu = MainMenu(app)
    scene = NewWorldScene(app, menu, menu)
    assert scene.difficulty is Difficulty.NORMAL
    assert not scene.cheats
    assert option_button(scene, "difficulty").label == "Difficulty: Normal"
    assert option_button(scene, "cheats").label == "Cheats: Off"


def test_the_new_world_buttons_change_difficulty_and_cheats(app: App) -> None:
    """Clicks step the difficulty round and flip cheats."""
    menu = MainMenu(app)
    scene = NewWorldScene(app, menu, menu)
    seen = []
    for _ in range(len(Difficulty)):
        scene.on_event(click(option_button(scene, "difficulty").rect.center))
        seen.append(option_button(scene, "difficulty").label)
    assert seen == [
        "Difficulty: Hard",
        "Difficulty: Peaceful",
        "Difficulty: Easy",
        "Difficulty: Normal",
    ]
    scene.on_event(click(option_button(scene, "cheats").rect.center))
    assert scene.cheats
    assert option_button(scene, "cheats").label == "Cheats: On"
    scene.on_event(click(option_button(scene, "cheats").rect.center))
    assert option_button(scene, "cheats").label == "Cheats: Off"
    draw(app, scene)


@pytest.mark.parametrize("terrain", ["generated", "start map"])
def test_a_new_world_is_made_with_the_chosen_options(
    app: App, terrain: str
) -> None:
    """Difficulty and cheats reach the game, and the saved world."""
    app.update_settings(player_name="Chooser")
    menu = MainMenu(app)
    scene = NewWorldScene(app, menu, menu)
    scene.world_name.text = f"Options {terrain}"
    scene.generated = terrain == "generated"
    scene.difficulty = Difficulty.HARD
    scene.cheats = True
    scene.create()
    play = started(app)
    assert isinstance(play, PlayScene)
    assert play.server is not None
    assert play.server.game.difficulty is Difficulty.HARD
    assert play.server.game.setup.cheats
    assert play.world.difficulty is Difficulty.HARD
    assert play.world.cheats
    play.leave()
    saved = next(w for w in list_worlds(app.worlds_dir) if "Options" in w.name)
    assert saved.difficulty is Difficulty.HARD
    assert saved.cheats
    assert load_world(saved.path, app.content).cheats
    app.update_settings(player_name=Settings().player_name)


def test_the_worlds_list_shows_difficulty_and_cheats(
    app: App, tmp_path: Path
) -> None:
    """Each row tells its difficulty, and cheats if they are on."""
    worlds = WorldsScene(app, back=MainMenu(app))
    now = time.time()
    plain = WorldInfo("plain", tmp_path / "a.json", now)
    hard = WorldInfo(
        "hard",
        tmp_path / "b.json",
        now,
        difficulty=Difficulty.HARD,
        cheats=True,
    )
    creative = WorldInfo(
        "art", tmp_path / "c.json", now, mode=GameMode.CREATIVE
    )
    row = WORLD_ROW
    assert "(Normal, " in worlds.world_label(plain, now, row)
    assert "Cheats" not in worlds.world_label(plain, now, row)
    assert "(Hard, Cheats, " in worlds.world_label(hard, now, row)
    assert "(Creative, Normal, " in worlds.world_label(creative, now, row)


def test_the_pause_menu_lets_the_host_change_the_difficulty(app: App) -> None:
    """The button shows it and steps it for everybody in the world."""
    play = PlayScene.singleplayer(app)
    assert play.server is not None
    settings = SettingsScene(app, back=play, in_game=True)
    button = footer_button(settings, "difficulty")
    assert button.label == "Difficulty: Normal"
    settings.on_event(click(button.rect.center))
    assert play.server.game.difficulty is Difficulty.HARD
    assert footer_button(settings, "difficulty").label == "Difficulty: Hard"
    play.leave(save=False)


def test_a_joined_game_has_no_difficulty_button(app: App) -> None:
    """Only a host changes the difficulty."""
    play = PlayScene.singleplayer(app)
    assert play.server is not None
    server = play.server
    play.server = None
    settings = SettingsScene(app, back=play, in_game=True)
    assert not any(b.id == "difficulty" for b in settings.buttons)
    play.server = server
    play.leave(save=False)


STREAK_SHOWER = (0.0, 1.0)
"""Wind that bends no streak, at the density of a shower."""
PLAIN_RAIN_AMOUNT = 0.8
PLAIN_RAIN_TIME = 12345
SOME_SHAPES = 300


def plain_rain(
    batch: SpriteBatch,
    screen: tuple[int, int],
    amount: float,
    time: int,
    wind: tuple[float, float],
) -> None:
    """Queue rain a streak at a time, as it was first written."""
    bend, density = wind
    w, h = screen
    batch.shape((0, 0, w, h), rain.rgba(rain.VEIL_COLOR, 0.22 * amount))
    color = rain.rgba(rain.STREAK_COLOR, rain.STREAK_ALPHA * amount)
    slant = rain.SLANT + bend * 0.1
    fall_range = rain.FALL_SPEED[1] - rain.FALL_SPEED[0]
    length_range = rain.STREAK_LENGTH[1] - rain.STREAK_LENGTH[0]
    for index in range(int(rain.MAX_STREAKS * density * amount)):
        speed = (
            rain.FALL_SPEED[0] + noise(index + rain.SEED_SPEED) * fall_range
        )
        length = (
            rain.STREAK_LENGTH[0]
            + noise(index + rain.SEED_LENGTH) * length_range
        )
        fall = (noise(index + rain.SEED_Y) * h + time * speed) % (h + length)
        x = (noise(index) * (w + h * slant) + fall * slant) % (w + 20) - 10
        batch.shape((x, fall - length, 2, length), color)


def test_rain_is_drawn_as_it_always_was(app: App) -> None:
    """Making the streaks all at once gives the very same picture."""
    screen = app.screen
    app.clear(RED)
    app.batch.begin(screen)
    plain_rain(
        app.batch, screen, PLAIN_RAIN_AMOUNT, PLAIN_RAIN_TIME, STREAK_SHOWER
    )
    app.batch.flush()
    plain = read_pixels(app).copy()
    app.clear(RED)
    app.batch.begin(screen)
    rain.draw_rain(
        app.batch, screen, PLAIN_RAIN_AMOUNT, PLAIN_RAIN_TIME, STREAK_SHOWER
    )
    app.batch.flush()
    assert (read_pixels(app) == plain).all()


def test_many_shapes_at_once_look_like_one_at_a_time(app: App) -> None:
    """`shapes` draws what a `shape` call for each of them would."""
    rng = np.random.default_rng(4)
    width, height = app.screen
    rects = np.stack(
        (
            rng.random(SOME_SHAPES) * width,
            rng.random(SOME_SHAPES) * height,
            rng.random(SOME_SHAPES) * 40,
            rng.random(SOME_SHAPES) * 40,
        ),
        axis=1,
    )
    for pixel in (None, 0):
        app.clear(RED)
        app.batch.begin(app.screen)
        for rect in rects.tolist():
            app.batch.shape(tuple(rect), (0.2, 0.4, 0.9, 0.7), pixel=pixel)
        app.batch.flush()
        singly = read_pixels(app).copy()
        app.clear(RED)
        app.batch.begin(app.screen)
        app.batch.shapes(rects, (0.2, 0.4, 0.9, 0.7), pixel=pixel)
        app.batch.flush()
        assert (read_pixels(app) == singly).all()
    # Each with a colour of its own.
    colors = rng.random((SOME_SHAPES, 4))
    for pixel in (None, 0):
        app.clear(RED)
        app.batch.begin(app.screen)
        for rect, color in zip(rects.tolist(), colors.tolist(), strict=True):
            app.batch.shape(tuple(rect), tuple(color), pixel=pixel)
        app.batch.flush()
        singly = read_pixels(app).copy()
        app.clear(RED)
        app.batch.begin(app.screen)
        app.batch.shapes(rects, colors, pixel=pixel)
        app.batch.flush()
        assert (read_pixels(app) == singly).all()


def test_stars_keep_their_size_wherever_they_stand() -> None:
    """A star is drawn in whole screen pixels, not snapped to the UI grid."""
    from sch5n.client.render.daynight import (  # ruff: ignore[import-outside-top-level]
        STARS,
        draw_stars_and_moon,
    )

    class Recorder:
        ui_pixel = 3

        def __init__(self) -> None:
            self.drawn: list[
                tuple[tuple[float, ...], tuple[float, ...], object]
            ] = []

        def shape(
            self,
            rect: tuple[float, ...],
            color: tuple[float, ...],
            *_args: float,
            pixel: float | None = None,
        ) -> None:
            self.drawn.append((rect, color, pixel))

        def shapes(
            self,
            rects: np.ndarray,
            colors: np.ndarray,
            *,
            pixel: float | None = None,
        ) -> None:
            for rect, color in zip(rects, colors, strict=True):
                self.shape(tuple(rect), tuple(color), pixel=pixel)

    sizes = set()
    for horizon in (400.0, 401.0, 402.0, 403.0):
        batch = Recorder()
        draw_stars_and_moon(batch, (1280, 720), horizon, 0.0)  # type: ignore[arg-type]
        stars = [s for s in batch.drawn if s[0][2] in {3, 6}]
        sizes.add(len(stars))
        assert all(pixel == 0 for _, _, pixel in batch.drawn)
        assert {rect[2] for rect, _, _ in stars} == {3, 6}
        assert all(rect[2] == rect[3] for rect, _, _ in stars)
    assert len(STARS) > 0
    assert len(sizes) == 1
