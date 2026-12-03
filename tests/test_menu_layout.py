# Copyright (c) 2026 Schunche
"""Menu buttons sized to their labels, and the display mode options."""

from __future__ import annotations

import itertools
import time
from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.app import App, Options, handle_function_key
from sch5n.client.hud_layout import factor
from sch5n.client.scenes.achievements import AchievementsScene
from sch5n.client.scenes.map_tools import MapScene
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.scenes.multiplayer import MultiplayerScene
from sch5n.client.scenes.newworld import NewWorldScene
from sch5n.client.scenes.play import PlayScene
from sch5n.client.scenes.settings import (
    Option,
    OptionRow,
    Page,
    SettingsScene,
)
from sch5n.client.scenes.worlds import (
    EMPTY_SIZE,
    MAX_LISTED_WORLDS,
    MESSAGE_LINES,
    TEXT_SIZE,
    WorldsScene,
)
from sch5n.client.style import BUTTON_LABEL_PADDING
from sch5n.client.ui import (
    FIELD_LABEL_OFFSET,
    FIELD_LABEL_SIZE,
    MENU_BUTTON_MINIMUM,
    PANEL_PADDING,
    SIDE_BUTTON_WIDTH,
    Button,
    wrap_to_width,
)
from sch5n.client.window import KeyEvent, MouseButtonEvent, WindowError
from sch5n.game.config import Difficulty, DisplayMode, Settings, ShakeLevel
from sch5n.i18n import tr
from sch5n.world.save import WorldInfo
from tests.test_display import DESKTOP_MODE, MODES, FakeDisplay

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


SCREENS = [(800, 600), (1280, 720)]
"""The window sizes the menus are checked at."""
ROUNDING = 1
"""Pixels of slack for sizes that are not whole."""
RESTORED_SIZE = (640, 480)
FULLSCREEN = (1920, 1080)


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


@pytest.fixture(params=SCREENS, ids=lambda s: f"{s[0]}x{s[1]}")
def screen(
    app: App, request: pytest.FixtureRequest
) -> Iterator[tuple[int, int]]:
    """Lay scenes out for a window size, without resizing the real one.

    Yields:
        tuple[int, int]: The size.

    """
    real = app.screen
    app.screen = request.param
    yield request.param
    app.screen = real


def press(key: int) -> KeyEvent:
    """Create a key press event.

    Returns:
        KeyEvent: The event.

    """
    return KeyEvent(key, keys.PRESS, 0)


def click(pos: tuple[float, float]) -> MouseButtonEvent:
    """Create a left click event.

    Returns:
        MouseButtonEvent: The event.

    """
    return MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, pos)


def assert_sized_to_labels(
    app: App,
    buttons: list[Button],
    *,
    labels: list[str] | None = None,
    minimum: float | None = None,
) -> None:
    """Check that a group of buttons are alike and fit their labels closely.

    `labels` are every label the group can show, if more than it shows now;
    `minimum` the least width the group is meant to have.
    """
    font = app.ui.button.font_size
    shown = labels or [b.label for b in buttons]
    needed = max(app.text.measure(label, font)[0] for label in shown)
    needed += 2 * BUTTON_LABEL_PADDING
    floor = app.ui.button.width if minimum is None else minimum
    widest = max(floor, needed)
    for button in buttons:
        assert button.rect.w <= widest + ROUNDING, button.id
        assert button.rect.w >= needed - ROUNDING, button.id
    assert len({round(b.rect.w) for b in buttons}) == 1, [
        b.id for b in buttons
    ]


def by_id(buttons: list[Button], *ids: str) -> list[Button]:
    """Pick buttons by their ids.

    Returns:
        list[Button]: The buttons, in the order of `buttons`.

    """
    return [b for b in buttons if b.id in ids]


def test_main_menu_buttons_fit_their_labels(
    app: App, screen: tuple[int, int]
) -> None:
    """The title screen's buttons are no wider than its longest label."""
    assert screen == app.screen
    menu = MainMenu(app)
    assert_sized_to_labels(app, menu.buttons, minimum=MENU_BUTTON_MINIMUM)


def test_world_screens_fit_their_labels(
    app: App, screen: tuple[int, int], tmp_path: Path
) -> None:
    """Worlds, new world and multiplayer: small buttons, equal in a group."""
    assert screen == app.screen
    menu = MainMenu(app)
    now = time.time()
    worlds = WorldsScene(app, back=menu)
    worlds.worlds = [
        WorldInfo("One", tmp_path / "a.json", now, favorite=True),
        WorldInfo("Two", tmp_path / "b.json", now),
    ]
    worlds.layout()
    assert_sized_to_labels(app, by_id(worlds.buttons, "back"))
    assert_sized_to_labels(app, by_id(worlds.buttons, "new"))
    assert_sized_to_labels(
        app,
        worlds.side_buttons,
        labels=["Fav", "Unfav", "Delete", "Sure?"],
        minimum=SIDE_BUTTON_WIDTH,
    )

    new = NewWorldScene(app, worlds, menu)
    both = [
        "Terrain: Generated",
        "Terrain: Start map",
        "Mode: Survival",
        "Mode: Creative",
        *(f"Difficulty: {d.label}" for d in Difficulty),
        "Cheats: On",
        "Cheats: Off",
    ]
    names = ("terrain", "mode", "difficulty", "cheats")
    assert_sized_to_labels(app, by_id(new.buttons, *names), labels=both)
    assert_sized_to_labels(app, by_id(new.buttons, "create", "back"))
    toggles = by_id(new.buttons, *names)
    assert len({b.rect.y for b in toggles}) <= len(names) // 2

    online = MultiplayerScene(app, back=menu)
    online.layout()
    assert_sized_to_labels(app, by_id(online.buttons, "join"))
    assert_sized_to_labels(app, by_id(online.buttons, "back"))


def test_the_toggles_keep_their_size_when_they_change(
    app: App, screen: tuple[int, int]
) -> None:
    """Clicking a toggle changes its label, not the layout."""
    assert screen == app.screen
    menu = MainMenu(app)
    new = NewWorldScene(app, WorldsScene(app, back=menu), menu)
    before = [b.rect for b in new.buttons]
    for button_id in ("terrain", "mode", "difficulty", "cheats"):
        button = by_id(new.buttons, button_id)[0]
        new.on_event(click(button.rect.center))
    assert [b.rect for b in new.buttons] == before
    assert by_id(new.buttons, "terrain")[0].label == "Terrain: Start map"


def test_settings_buttons_fit_their_labels(
    app: App, screen: tuple[int, int]
) -> None:
    """Pages, footer and every option's value button are alike."""
    assert screen == app.screen
    play = PlayScene.singleplayer(app)
    for in_game in (False, True):
        for page in Page:
            settings = SettingsScene(
                app,
                back=play if in_game else MainMenu(app),
                in_game=in_game,
                page=page,
            )
            assert_sized_to_labels(app, settings.sidebar)
            # A button that changes its label is sized for all of them.
            changing = {
                "reset": [tr("Sure?")],
                "discard": [tr("Sure?")],
                "lan": [tr("Copy LAN Address")],
                "friends": [tr("Close to Friends")],
                "difficulty": [
                    tr("Difficulty: {value}", value=tr(d.label))
                    for d in Difficulty
                ],
            }
            extra = [
                label
                for b in settings.buttons
                for label in changing.get(b.id, [])
            ]
            assert_sized_to_labels(
                app,
                settings.buttons,
                labels=[*(b.label for b in settings.buttons), *extra],
            )
            values = [
                settings.value_rect(i)
                for i, row in enumerate(settings.rows)
                if isinstance(row, OptionRow) and page is not Page.AUDIO
            ]
            assert len({round(r.w) for r in values}) <= 1
    play.leave()


def test_other_screens_fit_their_labels(
    app: App, screen: tuple[int, int], tmp_path: Path
) -> None:
    """Achievements Back, and the map editor's question."""
    assert screen == app.screen
    play = PlayScene.singleplayer(app)
    achievements = AchievementsScene(app, back=play, game=play)
    assert_sized_to_labels(app, [achievements.back_button])
    editor = MapScene(app, tmp_path / "m.json", editing=True)
    editor.layout()
    assert_sized_to_labels(app, editor.buttons)
    play.leave()


# Display modes in the settings


@pytest.fixture
def display(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> Iterator[FakeDisplay]:
    """Give the window a stand-in display, and restore the settings after.

    Yields:
        FakeDisplay: Records what the app asks of the window.

    """
    fake = FakeDisplay()
    monkeypatch.setattr(app.window, "display", fake)
    yield fake
    defaults = Settings()
    app.update_settings(
        display_mode=DisplayMode.WINDOWED,
        fullscreen_kind=defaults.fullscreen_kind,
        fullscreen_width=0,
        fullscreen_height=0,
        fullscreen_refresh=0,
    )


def click_option(settings: SettingsScene, option: Option) -> None:
    """Click the value of an option."""
    index = settings.row_index(OptionRow(option))
    settings.on_event(click(settings.value_rect(index).center))


def test_the_video_page_has_the_display_mode_and_what_goes_with_it(
    app: App, display: FakeDisplay
) -> None:
    """Window size for the window, resolution for exclusive fullscreen."""
    settings = SettingsScene(app, back=MainMenu(app))

    def options() -> list[Option]:
        return [r.option for r in settings.rows if isinstance(r, OptionRow)]

    assert options()[0] is Option.DISPLAY_MODE
    assert Option.WINDOW_SIZE in options()
    assert Option.RESOLUTION not in options()
    click_option(settings, Option.DISPLAY_MODE)
    assert app.settings.display_mode is DisplayMode.BORDERLESS
    assert display.calls[-1] == ("borderless",)
    assert Option.WINDOW_SIZE not in options()
    assert Option.RESOLUTION not in options()
    click_option(settings, Option.DISPLAY_MODE)
    assert app.settings.display_mode is DisplayMode.EXCLUSIVE
    assert display.calls[-1] == ("exclusive", DESKTOP_MODE)
    assert Option.RESOLUTION in options()
    assert Option.WINDOW_SIZE not in options()
    click_option(settings, Option.DISPLAY_MODE)
    assert app.settings.display_mode is DisplayMode.WINDOWED
    assert display.calls[-1] == (
        "windowed",
        (app.settings.window_width, app.settings.window_height),
    )
    assert Option.WINDOW_SIZE in options()


def test_the_resolution_steps_through_the_monitors_modes(
    app: App, display: FakeDisplay
) -> None:
    """Starting at the desktop mode, each click sets the next mode."""
    app.update_settings(display_mode=DisplayMode.EXCLUSIVE)
    settings = SettingsScene(app, back=MainMenu(app))
    assert settings.rows[1] == OptionRow(Option.RESOLUTION)
    start = len(display.calls)
    for mode in MODES:
        click_option(settings, Option.RESOLUTION)
        assert display.calls[-1] == ("exclusive", mode)
    assert len(display.calls) == start + len(MODES)
    saved = app.settings
    assert (saved.fullscreen_width, saved.fullscreen_height) == MODES[-1].size
    assert saved.fullscreen_refresh == MODES[-1].refresh
    click_option(settings, Option.RESOLUTION)
    assert app.settings.fullscreen_width == 0, "back to the desktop mode"


def test_f5_reloads_the_packs_and_tells_the_scene(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A screen that cannot reload packs itself is told it was done."""
    told: list[str] = []
    scene = MainMenu(app)
    monkeypatch.setattr(scene, "notify", told.append)
    assert handle_function_key(app, press(keys.KEY_F5), scene)
    assert told == [app.resource_notice or "Reloaded the resource packs"]


def test_f11_switches_between_the_window_and_the_last_fullscreen_kind(
    app: App, display: FakeDisplay
) -> None:
    """F11 remembers borderless or exclusive, whichever was chosen last."""
    scene = MainMenu(app)
    assert app.settings.display_mode is DisplayMode.WINDOWED
    assert handle_function_key(app, press(keys.KEY_F11), scene)
    assert app.settings.display_mode is DisplayMode.BORDERLESS
    assert handle_function_key(app, press(keys.KEY_F11), scene)
    assert app.settings.display_mode is DisplayMode.WINDOWED
    app.update_settings(display_mode=DisplayMode.EXCLUSIVE)
    handle_function_key(app, press(keys.KEY_F11), scene)
    assert app.settings.display_mode is DisplayMode.WINDOWED
    assert app.settings.fullscreen_kind is DisplayMode.EXCLUSIVE
    handle_function_key(app, press(keys.KEY_F11), scene)
    assert app.settings.display_mode is DisplayMode.EXCLUSIVE
    assert [c[0] for c in display.calls[-3:]] == [
        "exclusive",
        "windowed",
        "exclusive",
    ]


@pytest.mark.usefixtures("display")
def test_the_video_page_follows_f11(app: App) -> None:
    """Opened settings drop the window size when F11 goes fullscreen."""
    settings = SettingsScene(app, back=MainMenu(app))
    assert OptionRow(Option.WINDOW_SIZE) in settings.rows
    app.toggle_fullscreen()
    settings.tick()
    assert OptionRow(Option.WINDOW_SIZE) not in settings.rows
    app.toggle_fullscreen()
    settings.tick()
    assert OptionRow(Option.WINDOW_SIZE) in settings.rows


def test_the_menu_backdrop_stands_still_with_shake_and_flashes_off(
    app: App,
) -> None:
    """The drifting camera of the menu world stops with the motion off."""
    world = MainMenu(app).world
    before = app.settings.screen_shake
    try:
        app.update_settings(screen_shake=ShakeLevel.OFF)
        start = world.camera.center
        for _ in range(600):
            world.tick()
        assert world.camera.center == pytest.approx(start)
        app.update_settings(screen_shake=ShakeLevel.NORMAL)
        for _ in range(600):
            world.tick()
        assert world.camera.center != pytest.approx(start)
    finally:
        app.update_settings(screen_shake=before)


def test_the_settings_panel_keeps_its_width_between_pages(app: App) -> None:
    """The page buttons do not jump sideways when the page changes."""
    before = app.settings.gui_scale
    try:
        app.update_settings(gui_scale=0.75, save=False)
        settings = SettingsScene(app, back=MainMenu(app))
        spots = set()
        for page in Page:
            settings.show_page(page)
            spots.add((settings.panel.w, settings.sidebar[0].rect.x))
        assert len(spots) == 1
    finally:
        app.update_settings(gui_scale=before, save=False)


def test_reset_page_restores_the_window(
    app: App, display: FakeDisplay
) -> None:
    """The reset button of the video page goes back to windowed."""
    app.update_settings(display_mode=DisplayMode.EXCLUSIVE)
    settings = SettingsScene(app, back=MainMenu(app))
    reset = next(b for b in settings.buttons if b.id == "reset")
    settings.on_event(click(reset.rect.center))
    assert app.settings.display_mode is DisplayMode.WINDOWED
    assert display.calls[-1][0] == "windowed"
    assert OptionRow(Option.WINDOW_SIZE) in settings.rows


@pytest.mark.usefixtures("display")
def test_the_layout_follows_the_new_window_size(app: App) -> None:
    """A scene is laid out again when going fullscreen resizes the window."""
    menu = MainMenu(app)
    menu.update_layout()
    before = menu.buttons[0].rect.center
    real = app.screen
    try:
        app.screen = (FULLSCREEN[0], FULLSCREEN[1])
        menu.update_layout()
        after = menu.buttons[0].rect.center
    finally:
        app.screen = real
        menu.update_layout()
    assert after != before


def test_the_real_window_goes_borderless_and_back(app: App) -> None:
    """Borderless covers the monitor; leaving puts the window back."""
    window = app.window
    window.set_size(RESTORED_SIZE)
    window.poll()
    size = window.size
    window.display.enter_borderless()
    window.poll()
    assert window.is_fullscreen
    assert window.size != size
    window.display.leave_fullscreen(size)
    window.poll()
    assert not window.is_fullscreen
    assert window.size == size


def test_a_long_worlds_message_wraps_instead_of_being_cut(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A long failure line is wrapped to two lines, not cut with dots."""
    worlds = WorldsScene(app, back=MainMenu(app))
    worlds.layout()
    drawn: list[str] = []
    monkeypatch.setattr(
        worlds, "_text", lambda text, _pos, _style: drawn.append(text)
    )
    message = (
        "Could not open Short: Short.world.json is not a world, or from "
        "another game version"
    )
    worlds.message = message
    size = app.ui.font(TEXT_SIZE)
    worlds._draw_message(size, app.ui.px(PANEL_PADDING))  # ruff: ignore[private-member-access]
    assert 1 < len(drawn) <= MESSAGE_LINES
    assert " ".join(drawn[::-1]) == message
    worlds.message = ""
    drawn.clear()
    worlds._draw_message(size, 0)  # ruff: ignore[private-member-access]
    assert not drawn


def test_the_join_message_lines_do_not_overlap(
    app: App, screen: tuple[int, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A small GUI scale shrinks the line spacing, never below the font."""
    assert screen == app.screen
    online = MultiplayerScene(app, back=MainMenu(app))
    online.message = "Could not join: " + "a long reason " * 12
    online.layout()
    rows: list[float] = []
    monkeypatch.setattr(
        online, "_text", lambda _text, pos, _style: rows.append(pos[1])
    )
    online._draw_message(0, 200)  # ruff: ignore[private-member-access]
    font = app.text.measure("Mg", app.ui.font(14))[1]
    assert len(rows) > 1
    assert all(b - a >= font for a, b in itertools.pairwise(rows))


@pytest.mark.parametrize("size", [(400, 300), (640, 360), (1280, 720)])
def test_the_world_list_stays_in_a_short_window(
    app: App, size: tuple[int, int], tmp_path: Path
) -> None:
    """Fewer worlds are listed where the rest would run under Back."""
    real = app.screen
    app.screen = size
    app.batch.ui_pixel = app.gui_pixel()
    app.ui.scale = factor(app.batch.ui_pixel)
    try:
        worlds = WorldsScene(app, back=MainMenu(app))
        now = time.time()
        worlds.worlds = [
            WorldInfo(f"W{n}", tmp_path / f"{n}.json", now) for n in range(9)
        ]
        worlds.layout()
        back = by_id(worlds.buttons, "back")[0]
        assert worlds.world_buttons
        assert worlds.panel.bottom <= back.rect.y
        assert back.rect.bottom <= size[1]
        if size[1] >= 720:  # ruff: ignore[magic-value-comparison]
            assert len(worlds.world_buttons) == MAX_LISTED_WORLDS
        else:
            assert len(worlds.world_buttons) < MAX_LISTED_WORLDS
        shown = len(worlds.world_buttons)
        worlds._scroll(100)  # ruff: ignore[private-member-access]
        assert worlds.first == 9 - shown
        assert worlds.world_buttons[-1].id == "world:8"
    finally:
        app.screen = real
        app.batch.ui_pixel = app.gui_pixel()
        app.ui.scale = factor(app.batch.ui_pixel)


@pytest.mark.parametrize("language", ["en", "hu"])
@pytest.mark.parametrize("size", [(640, 480), (800, 600), (1280, 720)])
def test_field_labels_have_room_and_the_empty_list_text_stays_inside(
    app: App, size: tuple[int, int], language: str
) -> None:
    """A field's label never rests on the field above; texts fit the panel."""
    real = app.screen
    app.update_settings(language=language)
    app.screen = size
    app.batch.ui_pixel = app.gui_pixel()
    app.ui.scale = factor(app.batch.ui_pixel)
    try:
        menu = MainMenu(app)
        new = NewWorldScene(app, WorldsScene(app, back=menu), menu)
        new.layout()
        label = app.text.measure("Mg", app.ui.font(FIELD_LABEL_SIZE))[1]
        room = new.seed_field.rect.y - new.world_name.rect.bottom
        assert room >= label + app.ui.px(FIELD_LABEL_OFFSET)
        worlds = WorldsScene(app, back=menu)
        worlds.worlds = []
        worlds.layout()
        inner = worlds.panel.w - 2 * app.ui.px(PANEL_PADDING)
        for line in worlds._empty_lines():  # ruff: ignore[private-member-access]
            assert app.text.measure(line, app.ui.font(EMPTY_SIZE))[0] <= inner
    finally:
        app.screen = real
        app.update_settings(language="en")
        app.batch.ui_pixel = app.gui_pixel()
        app.ui.scale = factor(app.batch.ui_pixel)


@pytest.mark.parametrize("language", ["en", "hu"])
@pytest.mark.parametrize("screen", [(640, 360), (640, 480), (800, 600)])
def test_every_new_world_hint_fits_the_lines_it_may_take(
    app: App, language: str, screen: tuple[int, int]
) -> None:
    """The hint under the choices, cheats note included, is never cut."""
    real = app.screen
    app.update_settings(language=language)
    app.screen = screen
    app.batch.ui_pixel = app.gui_pixel()
    app.ui.scale = factor(app.batch.ui_pixel)
    try:
        menu = MainMenu(app)
        new = NewWorldScene(app, WorldsScene(app, back=menu), menu)
        new.layout()
        inner = new.panel.w - 2 * app.ui.px(PANEL_PADDING)
        size = app.ui.font(TEXT_SIZE)
        cut = []
        for choice in ("terrain", "mode", "difficulty", "cheats"):
            for _ in range(len(Difficulty) * 2):
                hint = new._hint(choice)  # ruff: ignore[private-member-access]
                lines = wrap_to_width(app.text, hint, size, inner)
                if len(lines) > new._message_lines:  # ruff: ignore[private-member-access]
                    cut.append(hint)
                new._act(choice)  # ruff: ignore[private-member-access]
        assert not cut
    finally:
        app.screen = real
        app.update_settings(language="en")
        app.batch.ui_pixel = app.gui_pixel()
        app.ui.scale = factor(app.batch.ui_pixel)


@pytest.mark.parametrize("language", ["en", "hu"])
@pytest.mark.parametrize("size", [(640, 360), (800, 360), (1280, 720)])
def test_the_server_address_label_is_not_cut_short(
    app: App, size: tuple[int, int], language: str
) -> None:
    """The multiplayer panel widens for the label above the address."""
    real = app.screen
    app.update_settings(language=language)
    app.screen = size
    app.batch.ui_pixel = app.gui_pixel()
    app.ui.scale = factor(app.batch.ui_pixel)
    try:
        online = MultiplayerScene(app, back=MainMenu(app))
        online.layout()
        field = online.address
        label = app.text.measure(field.label, app.ui.font(FIELD_LABEL_SIZE))[0]
        assert label <= field.rect.w or online.panel.w >= size[0] - 2 * (
            app.ui.px(app.ui.outer_padding)
        )
        assert online.panel.x >= 0
    finally:
        app.screen = real
        app.update_settings(language="en")
        app.batch.ui_pixel = app.gui_pixel()
        app.ui.scale = factor(app.batch.ui_pixel)


@pytest.mark.parametrize("language", ["en", "hu"])
def test_every_new_world_hint_fits_the_one_line_of_a_low_window(
    app: App, language: str
) -> None:
    """At 800x360 the hint under the choices is not cut with dots."""
    real = app.screen
    app.update_settings(language=language)
    app.screen = (800, 360)
    app.batch.ui_pixel = app.gui_pixel()
    app.ui.scale = factor(app.batch.ui_pixel)
    try:
        menu = MainMenu(app)
        new = NewWorldScene(app, WorldsScene(app, back=menu), menu)
        new.layout()
        inner = new.panel.w - 2 * app.ui.px(PANEL_PADDING)
        size = app.ui.font(TEXT_SIZE)
        too_long = []
        for choice in ("terrain", "mode", "difficulty", "cheats"):
            for _ in range(len(Difficulty) * 2):
                hint = new._hint(choice)  # ruff: ignore[private-member-access]
                if app.text.measure(hint, size)[0] > inner:
                    too_long.append(hint)
                new._act(choice)  # ruff: ignore[private-member-access]
        assert not too_long
    finally:
        app.screen = real
        app.update_settings(language="en")
        app.batch.ui_pixel = app.gui_pixel()
        app.ui.scale = factor(app.batch.ui_pixel)
