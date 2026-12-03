# Copyright (c) 2026 Schunche
# ruff: file-ignore[private-member-access]
"""Keyboard control of the main menu and other lists of buttons."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.app import App, Options
from sch5n.client.button_focus import ButtonFocus
from sch5n.client.scenes.achievements import AchievementsScene
from sch5n.client.scenes.loading import LoadingScene
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.scenes.multiplayer import (
    MAX_LISTED_GAMES,
    MAX_LISTED_RECENT,
    MultiplayerScene,
)
from sch5n.client.scenes.newworld import NewWorldScene
from sch5n.client.scenes.settings import (
    BindRow,
    Option,
    Page,
    SettingsScene,
)
from sch5n.client.scenes.worlds import MAX_LISTED_WORLDS, WorldsScene
from sch5n.client.style import Style
from sch5n.client.ui import Button, set_press
from sch5n.client.window import (
    CharEvent,
    KeyEvent,
    MouseButtonEvent,
    MouseMoveEvent,
    ScrollEvent,
    WindowError,
)
from sch5n.game.config import GameMode, RecentServer
from sch5n.game.content import load_ui
from sch5n.math.rect import Rect
from sch5n.net.discovery import LanGame
from sch5n.utility import path
from sch5n.world.save import SUFFIX

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

THREE = 3
TALL_ENOUGH = 480
"""Window height from which the multiplayer panel fits above Back."""
START = 50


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


def column() -> list[Button]:
    """Make three buttons.

    Returns:
        list[Button]: "a", "b" and "c", one under the other.

    """
    return [
        Button(name, name, Rect(0, i * 10, 5, 5))
        for i, name in enumerate("abc")
    ]


def press(key: int, mods: int = 0) -> KeyEvent:
    """Make a key press.

    Returns:
        KeyEvent: The press.

    """
    return KeyEvent(key, keys.PRESS, mods)


def test_down_walks_the_buttons_and_wraps() -> None:
    """The first press lands on the first button, the last wraps round."""
    focus, buttons = ButtonFocus(), column()
    assert focus.focused(buttons) is None
    seen = []
    for _ in range(THREE + 1):
        assert focus.handle(press(keys.KEY_DOWN), buttons) is None
        seen.append(focus.focused(buttons))
    assert seen == ["a", "b", "c", "a"]


def test_up_and_shift_tab_go_backwards_from_the_last() -> None:
    """From nowhere, up lands on the last button; tab is down, shift up."""
    focus, buttons = ButtonFocus(), column()
    focus.handle(press(keys.KEY_UP), buttons)
    assert focus.focused(buttons) == "c"
    focus.handle(press(keys.KEY_UP), buttons)
    assert focus.focused(buttons) == "b"
    focus.handle(press(keys.KEY_TAB), buttons)
    assert focus.focused(buttons) == "c"
    focus.handle(press(keys.KEY_TAB, keys.MOD_SHIFT), buttons)
    assert focus.focused(buttons) == "b"


@pytest.mark.parametrize(
    "key", [keys.KEY_ENTER, keys.KEY_KP_ENTER, keys.KEY_SPACE]
)
def test_enter_picks_the_focused_button_or_else_the_first(key: int) -> None:
    """Enter and space pick; nothing focused means the first."""
    focus, buttons = ButtonFocus(), column()
    assert focus.handle(press(key), buttons) == "a"
    focus.handle(press(keys.KEY_DOWN), buttons)
    focus.handle(press(keys.KEY_DOWN), buttons)
    assert focus.handle(press(key), buttons) == "b"


def test_the_mouse_takes_the_focus_back_and_other_keys_do_nothing() -> None:
    """A mouse move clears the focus; letters and releases are ignored."""
    focus, buttons = ButtonFocus(), column()
    focus.handle(press(keys.KEY_DOWN), buttons)
    assert focus.handle(press(keys.KEY_A), buttons) is None
    assert (
        focus.handle(KeyEvent(keys.KEY_DOWN, keys.RELEASE, 0), buttons) is None
    )
    assert focus.focused(buttons) == "a"
    focus.handle(MouseMoveEvent((1.0, 1.0)), buttons)
    assert focus.focused(buttons) is None
    assert focus.handle(press(keys.KEY_ENTER), []) is None


def test_the_main_menu_is_run_from_the_keyboard(app: App) -> None:
    """Down, down, enter opens the second entry; the focus is drawn."""
    menu = MainMenu(app)
    menu.on_event(press(keys.KEY_DOWN))
    menu.on_event(press(keys.KEY_DOWN))
    assert menu.focus.focused([*menu.buttons, menu.trophy]) == "multiplayer"
    app.switch(menu)
    menu.update_layout()
    menu.render()
    app.batch.flush()
    menu.on_event(press(keys.KEY_ENTER))
    assert isinstance(app.pending_scene, MultiplayerScene)


def grid() -> list[Button]:
    """Make four buttons, two by two.

    Returns:
        list[Button]: "a" and "b" on the top row, "c" and "d" under them.

    """
    return [
        Button(name, name, Rect(x * 20, y * 10, 15, 5))
        for (x, y), name in zip(
            [(0, 0), (1, 0), (0, 1), (1, 1)], "abcd", strict=True
        )
    ]


def test_arrow_keys_go_to_the_nearest_button_that_way() -> None:
    """Right and left stay in the row, up and down in the column."""
    focus, buttons = ButtonFocus(), grid()
    focus.handle(press(keys.KEY_DOWN), buttons)
    seen = []
    for key in (keys.KEY_RIGHT, keys.KEY_DOWN, keys.KEY_LEFT, keys.KEY_UP):
        focus.handle(press(key), buttons)
        seen.append(focus.focused(buttons))
    assert seen == ["b", "d", "c", "a"]
    # Nothing lies left of the first column: the focus stays.
    focus.handle(press(keys.KEY_LEFT), buttons)
    assert focus.focused(buttons) == "a"
    # Up from the top row wraps to the last, down from the bottom to the first.
    focus.handle(press(keys.KEY_UP), buttons)
    assert focus.focused(buttons) == "d"
    focus.handle(press(keys.KEY_DOWN), buttons)
    assert focus.focused(buttons) == "a"


def test_a_held_arrow_repeats_but_a_held_enter_picks_once() -> None:
    """Auto repeat keeps moving the focus; only the press picks."""
    focus, buttons = ButtonFocus(), column()
    held = KeyEvent(keys.KEY_DOWN, keys.REPEAT, 0)
    focus.handle(held, buttons)
    focus.handle(held, buttons)
    assert focus.focused(buttons) == "b"
    assert (
        focus.handle(KeyEvent(keys.KEY_ENTER, keys.REPEAT, 0), buttons) is None
    )


def test_a_form_starts_from_its_field_and_leaves_typing_alone() -> None:
    """Tab goes on from the field; Space and Left belong to the field."""
    focus = ButtonFocus()
    stops = [Button("name", "", Rect(0, 0, 50, 5)), *column()]
    stops[1:] = [
        Button(b.id, b.label, Rect(b.rect.x, b.rect.y + 10, 5, 5))
        for b in stops[1:]
    ]
    kwargs = {"typing": {"name"}, "current": "name"}
    # Enter with nothing focused is the form's, not the first button's.
    assert focus.handle(press(keys.KEY_ENTER), stops, **kwargs) is None
    assert focus.focused(stops) is None
    assert focus.handle(press(keys.KEY_LEFT), stops, **kwargs) is None
    assert focus.focused(stops) == "name"
    assert focus.handle(press(keys.KEY_SPACE), stops, **kwargs) is None
    assert focus.handle(press(keys.KEY_ENTER), stops, **kwargs) is None
    focus.handle(press(keys.KEY_TAB), stops, **kwargs)
    assert focus.focused(stops) == "a"
    assert focus.handle(press(keys.KEY_SPACE), stops, **kwargs) == "a"
    # The mouse moving hands the focus back to the field.
    focus.handle(MouseMoveEvent((0.0, 0.0)), stops, **kwargs)
    focus.handle(press(keys.KEY_TAB), stops, **kwargs)
    assert focus.focused(stops) == "a"


def test_the_focus_follows_a_button_that_moved() -> None:
    """After a new layout the focus stays on the same id, or goes."""
    focus, buttons = ButtonFocus(), column()
    focus.handle(press(keys.KEY_UP), buttons)
    assert focus.focused(buttons) == "c"
    focus.follow("c", buttons[::-1])
    assert focus.focused(buttons[::-1]) == "c"
    assert focus.index == 0
    focus.follow("x", buttons)
    assert focus.index is None


@pytest.fixture
def worlds(app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the app at a folder of two worlds.

    Returns:
        Path: The folder.

    """
    monkeypatch.setattr(app, "worlds_dir", tmp_path)
    app.update_settings(player_name="Guest")
    for name in ("Alpha", "Beta"):
        (tmp_path / f"{name}{SUFFIX}").write_text(
            f'{{"name": "{name}"}}', encoding="utf-8"
        )
    return tmp_path


@pytest.mark.usefixtures("worlds")
def test_the_world_list_is_run_from_the_keyboard(app: App) -> None:
    """Down from the name reaches a world, Right its buttons, Esc goes back."""
    scene = WorldsScene(app, back=MainMenu(app))
    app.switch(scene)
    stops = scene._stops()
    assert [b.id for b in stops][:4] == ["player", "world:0", "fav:0", "del:0"]
    assert stops[-1].id == "back"
    scene.on_event(press(keys.KEY_DOWN))
    assert scene.focus.focused(scene._stops()) == "world:0"
    scene.on_event(press(keys.KEY_RIGHT))
    assert scene.focus.focused(scene._stops()) == "fav:0"
    scene.render()
    app.batch.flush()
    # Space picks, and is not typed into the name as well.
    scene.on_event(press(keys.KEY_SPACE))
    scene.on_event(CharEvent(" "))
    assert scene.player_name.text == "Guest"
    assert [w.favorite for w in scene.worlds] == [True, False]
    scene.on_event(press(keys.KEY_ESCAPE))
    assert app.pending_scene is scene.back


@pytest.mark.usefixtures("worlds")
def test_a_world_is_played_and_deleted_from_the_keyboard(app: App) -> None:
    """Enter on a world loads it; Enter twice on Delete deletes it."""
    scene = WorldsScene(app, back=MainMenu(app))
    app.switch(scene)
    scene.on_event(press(keys.KEY_DOWN))
    scene.on_event(press(keys.KEY_ENTER))
    assert isinstance(app.pending_scene, LoadingScene)
    app.pending_scene.cancel()
    app.switch(scene)
    for key in (keys.KEY_RIGHT, keys.KEY_RIGHT):
        scene.on_event(press(key))
    assert scene.focus.focused(scene._stops()) == "del:0"
    scene.on_event(press(keys.KEY_ENTER))
    assert scene.confirming == 0
    scene.on_event(press(keys.KEY_ENTER))
    assert len(scene.worlds) == 1


@pytest.mark.usefixtures("worlds")
def test_typing_and_the_mouse_still_work_in_the_world_list(
    app: App,
) -> None:
    """Letters go to the name; a click or a mouse move clears the focus."""
    scene = WorldsScene(app, back=MainMenu(app))
    scene.player_name.text = ""
    scene.on_event(CharEvent("x"))
    scene.on_event(CharEvent(" "))
    assert scene.player_name.text == "x "
    scene.on_event(press(keys.KEY_DOWN))
    scene.on_event(MouseMoveEvent((1.0, 1.0)))
    assert scene.focus.index is None
    scene.on_event(press(keys.KEY_DOWN))
    scene.on_event(
        MouseButtonEvent(
            keys.MOUSE_BUTTON_LEFT,
            keys.PRESS,
            0,
            scene.player_name.rect.center,
        )
    )
    assert scene.focus.index is None
    scene.on_event(CharEvent("y"))
    assert scene.player_name.text == "x y"


def test_the_new_world_form_is_run_from_the_keyboard(app: App) -> None:
    """Tab visits fields then choices; Space flips one."""
    menu = MainMenu(app)
    scene = NewWorldScene(app, menu, menu)
    app.switch(scene)
    name = scene.world_name.text
    for _ in range(2):
        scene.on_event(press(keys.KEY_TAB))
    assert scene.focus.focused(scene._stops()) == "terrain"
    scene.on_event(press(keys.KEY_SPACE))
    scene.on_event(CharEvent(" "))
    assert not scene.generated
    assert scene.world_name.text == name
    scene.on_event(press(keys.KEY_TAB))
    scene.on_event(press(keys.KEY_ENTER))
    assert scene.mode is GameMode.CREATIVE
    scene.on_event(MouseMoveEvent((1.0, 1.0)))
    # The mouse hands the focus back to the field typing goes to.
    assert scene.focused is scene.seed_field
    scene.on_event(press(keys.KEY_TAB, keys.MOD_SHIFT))
    assert scene.focused is scene.world_name
    scene.render()
    app.batch.flush()
    scene.on_event(press(keys.KEY_ESCAPE))
    assert app.pending_scene is menu


def test_enter_in_the_new_world_name_creates_the_world(app: App) -> None:
    """Enter with the cursor in a field is still Create."""
    menu = MainMenu(app)
    scene = NewWorldScene(app, menu, menu)
    app.switch(scene)
    scene.on_event(press(keys.KEY_ENTER))
    assert isinstance(app.pending_scene, LoadingScene)
    app.pending_scene.cancel()


def test_multiplayer_is_run_from_the_keyboard(app: App) -> None:
    """Tab goes from the address to Join, Shift+Tab back, Esc leaves."""
    app.update_settings(recent_servers=[], player_name="Guest")
    scene = MultiplayerScene(app, back=MainMenu(app))
    app.switch(scene)
    try:
        assert scene.focused is scene.address
        scene.on_event(press(keys.KEY_TAB))
        assert scene.focus.focused(scene._stops()) == "join"
        scene.render()
        app.batch.flush()
        scene.on_event(CharEvent("z"))
        assert not scene.address.text.endswith("z")
        scene.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, keys.MOD_SHIFT))
        assert scene.focused is scene.address
        scene.on_event(press(keys.KEY_UP))
        assert scene.focused is scene.name
        scene.on_event(press(keys.KEY_DOWN))
        scene.on_event(press(keys.KEY_DOWN))
        assert scene.focus.focused(scene._stops()) == "back"
        scene.on_event(press(keys.KEY_ENTER))
        assert app.pending_scene is scene.back
    finally:
        scene.on_exit()


def test_achievements_scroll_and_pick_from_the_keyboard(app: App) -> None:
    """Arrows, paging and Home/End scroll; Tab and Enter press Back."""
    scene = AchievementsScene(app, back=MainMenu(app))
    app.switch(scene)
    if scene.max_scroll <= 0:
        pytest.skip("the list fits the window")
    scene.on_event(press(keys.KEY_DOWN))
    assert scene.scroll == scene.row_pitch(0)
    scene.on_event(press(keys.KEY_END))
    assert scene.scroll == scene.max_scroll
    scene.on_event(press(keys.KEY_PAGE_UP))
    assert 0 < scene.scroll < scene.max_scroll
    scene.on_event(press(keys.KEY_HOME))
    assert scene.scroll == 0
    scene.on_event(press(keys.KEY_ENTER))
    assert app.pending_scene is not scene.back
    # A dim Clear button is no stop: Tab reaches Back at once then.
    for _ in range(3):
        scene.on_event(press(keys.KEY_TAB))
        if scene.focus.focused(scene.stops) == "back":
            break
    assert scene.focus.focused(scene.stops) == "back"
    scene.render()
    app.batch.flush()
    scene.on_event(press(keys.KEY_ENTER))
    assert app.pending_scene is scene.back


def test_settings_are_run_from_the_keyboard(app: App) -> None:
    """Pages, rows and the footer are stops; Esc leaves."""
    scene = SettingsScene(app, back=MainMenu(app), page=Page.INTERFACE)
    app.switch(scene)
    scene.on_event(press(keys.KEY_ENTER))
    assert scene.page is Page.INTERFACE
    scene.on_event(press(keys.KEY_TAB))
    assert scene.focus.focused(scene._stops()) == "page:Video"
    scene.on_event(press(keys.KEY_ENTER))
    assert scene.page is Page.VIDEO
    scene.on_event(press(keys.KEY_DOWN))
    scene.on_event(press(keys.KEY_DOWN))
    assert scene.focus.focused(scene._stops()) == "page:Interface"
    scene.on_event(press(keys.KEY_ENTER))
    scene.on_event(press(keys.KEY_RIGHT))
    focused = scene.focus.focused(scene._stops())
    assert focused is not None
    assert focused.startswith("row:") or focused == "page:Interface"
    scene.on_event(MouseMoveEvent((1.0, 1.0)))
    assert scene.focus.index is None
    scene.on_event(press(keys.KEY_ESCAPE))
    assert app.pending_scene is scene.back


def test_a_settings_row_is_changed_from_the_keyboard(app: App) -> None:
    """Right and Left move a slider by a step; Enter on a slider is idle."""
    app.update_settings(master_volume=START)
    scene = SettingsScene(app, back=MainMenu(app), page=Page.AUDIO)
    app.switch(scene)
    scene.focus.follow("row:0", scene._stops())
    assert scene.focus.focused(scene._stops()) == "row:0"
    scene.on_event(press(keys.KEY_LEFT))
    assert app.settings.master_volume == START - 5
    scene.on_event(press(keys.KEY_RIGHT))
    scene.on_event(press(keys.KEY_RIGHT))
    assert app.settings.master_volume == START + 5
    scene.on_event(press(keys.KEY_ENTER))
    assert app.settings.master_volume == START + 5
    scene.render()
    app.batch.flush()


def test_enter_changes_a_toggle_row_and_edits_a_typed_one(app: App) -> None:
    """Enter flips a toggle and opens a text row for typing."""
    scene = SettingsScene(app, back=MainMenu(app), page=Page.MULTIPLAYER)
    app.switch(scene)
    rows = scene.rows
    toggle = next(
        i
        for i, row in enumerate(rows)
        if getattr(row, "option", None) is Option.LAN_ANNOUNCE
    )
    before = app.settings.lan_announce
    scene.focus.follow(f"row:{toggle}", scene._stops())
    scene.on_event(press(keys.KEY_ENTER))
    assert app.settings.lan_announce is not before
    port = next(
        i
        for i, row in enumerate(rows)
        if getattr(row, "option", None) is Option.PORT
    )
    scene.focus.follow(f"row:{port}", scene._stops())
    scene.on_event(press(keys.KEY_ENTER))
    assert scene.editing is Option.PORT
    scene.on_event(press(keys.KEY_ESCAPE))
    assert scene.editing is None
    assert app.pending_scene is not scene.back
    scene.on_event(press(keys.KEY_ESCAPE))
    assert app.pending_scene is scene.back


def test_both_bindings_of_an_action_are_set_from_the_keyboard(
    app: App,
) -> None:
    """Enter or Left capture the first slot, Right the second."""
    scene = SettingsScene(app, back=MainMenu(app), page=Page.CONTROLS)
    app.switch(scene)
    index = next(
        i for i, row in enumerate(scene.rows) if isinstance(row, BindRow)
    )
    scene.focus.follow(f"row:{index}", scene._stops())
    scene.on_event(press(keys.KEY_ENTER))
    assert scene.capturing is scene.rows[index]
    assert scene.capture_slot == 0
    scene.on_event(press(keys.KEY_ESCAPE))
    assert scene.capturing is None
    scene.on_event(press(keys.KEY_RIGHT))
    assert scene.capturing is scene.rows[index]
    assert scene.capture_slot == 1
    # The repeat of the key that started it is not what gets bound.
    scene.on_event(repeat(keys.KEY_RIGHT))
    assert scene.capturing is not None
    scene.on_event(press(keys.KEY_ESCAPE))
    scene.on_event(press(keys.KEY_LEFT))
    assert scene.capture_slot == 0
    scene.on_event(press(keys.KEY_ESCAPE))
    assert app.pending_scene is not scene.back


def repeat(key: int) -> KeyEvent:
    """Make the repeat a held key sends.

    Returns:
        KeyEvent: The repeat.

    """
    return KeyEvent(key, keys.REPEAT, 0)


@pytest.mark.usefixtures("worlds")
def test_a_held_enter_or_escape_acts_once_in_the_forms(app: App) -> None:
    """Repeats of Enter and Escape do not go on to the form's default."""
    menu = MainMenu(app)
    worlds = WorldsScene(app, back=menu)
    app.switch(worlds)
    # `switch` leaves the scene itself pending: another one would be a move.
    # Enter on the Fav button, held: it must not open the new world form.
    for key in (keys.KEY_DOWN, keys.KEY_RIGHT, keys.KEY_ENTER):
        worlds.on_event(press(key))
    worlds.on_event(repeat(keys.KEY_ENTER))
    assert app.pending_scene is worlds
    # Enter in the name field, held, goes only once to New World.
    worlds.on_event(MouseMoveEvent((1.0, 1.0)))
    worlds.on_event(repeat(keys.KEY_ENTER))
    assert app.pending_scene is worlds
    # Escape held does not go back a level more.
    worlds.on_event(press(keys.KEY_ESCAPE))
    assert app.pending_scene is menu
    app.switch(worlds)
    worlds.on_event(repeat(keys.KEY_ESCAPE))
    assert app.pending_scene is worlds
    form = NewWorldScene(app, worlds, menu)
    app.switch(form)
    form.on_event(repeat(keys.KEY_ENTER))
    form.on_event(repeat(keys.KEY_ESCAPE))
    assert app.pending_scene is form
    multi = MultiplayerScene(app, back=menu)
    app.switch(multi)
    try:
        multi.on_event(repeat(keys.KEY_ESCAPE))
        multi.on_event(repeat(keys.KEY_ENTER))
        assert app.pending_scene is multi
    finally:
        multi.on_exit()


def test_a_long_list_of_worlds_scrolls_with_the_keys_and_the_wheel(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Down past the last listed world, Up and the wheel reach the rest."""
    monkeypatch.setattr(app, "worlds_dir", tmp_path)
    app.update_settings(player_name="Guest")
    total = MAX_LISTED_WORLDS + 4
    for number in range(total):
        (tmp_path / f"W{number:02}{SUFFIX}").write_text(
            f'{{"name": "W{number:02}"}}', encoding="utf-8"
        )
    scene = WorldsScene(app, back=MainMenu(app))
    app.switch(scene)
    assert len(scene.world_buttons) == MAX_LISTED_WORLDS
    seen = set()
    scene.on_event(press(keys.KEY_DOWN))
    for _ in range(total):
        active = scene.focus.focused(scene._stops())
        assert active is not None
        seen.add(active)
        assert any(b.id == active for b in scene._stops())
        scene.on_event(press(keys.KEY_DOWN))
    assert {f"world:{n}" for n in range(total)} <= seen
    assert scene.first == total - MAX_LISTED_WORLDS
    # Up comes back to the top; a held key repeats.
    scene.focus.follow(f"world:{total - 1}", scene._stops())
    for _ in range(total - 1):
        scene.on_event(repeat(keys.KEY_UP))
    assert scene.first == 0
    assert scene.focus.focused(scene._stops()) == "world:0"
    scene.on_event(ScrollEvent(0.0, -1.0, 0))
    assert scene.first == 1
    assert scene.world_buttons[0].id == "world:1"
    scene.on_event(ScrollEvent(0.0, 5.0, 0))
    assert scene.first == 0
    scene.render()
    app.batch.flush()
    # The last world can be played.
    scene.on_event(ScrollEvent(0.0, -9.0, 0))
    scene.on_event(press(keys.KEY_DOWN))
    scene.on_event(press(keys.KEY_ENTER))
    assert isinstance(app.pending_scene, LoadingScene)
    assert app.pending_scene is not scene


@pytest.mark.usefixtures("worlds")
def test_the_focus_stays_on_a_world_that_moves_up_as_a_favorite(
    app: App,
) -> None:
    """Fav on the second world takes it to the top, and the focus with it."""
    scene = WorldsScene(app, back=MainMenu(app))
    app.switch(scene)
    for key in (keys.KEY_DOWN, keys.KEY_DOWN, keys.KEY_RIGHT):
        scene.on_event(press(key))
    assert scene.focus.focused(scene._stops()) == "fav:1"
    name = scene.worlds[1].name
    scene.on_event(press(keys.KEY_ENTER))
    assert scene.worlds[0].name == name
    assert scene.worlds[0].favorite
    assert scene.focus.focused(scene._stops()) == "fav:0"


@pytest.mark.parametrize("size", [(1280, 720), (800, 480), (640, 360)])
def test_the_lists_of_the_multiplayer_screen_scroll_and_fit_the_window(
    app: App, monkeypatch: pytest.MonkeyPatch, size: tuple[int, int]
) -> None:
    """Every game and remembered server can be reached, at any window size."""
    monkeypatch.setattr(app, "screen", size)
    recent = [
        RecentServer(address=f"10.0.0.{n}:1", name=f"R{n}") for n in range(5)
    ]
    app.update_settings(recent_servers=recent, player_name="Guest")
    scene = MultiplayerScene(app, back=MainMenu(app))
    scene.games = [LanGame(f"G{n}", "10.0.1.1", 1000 + n) for n in range(7)]
    scene.layout()
    assert 1 <= len(scene.game_rows) <= MAX_LISTED_GAMES
    assert 1 <= len(scene.recent_rows) <= MAX_LISTED_RECENT
    # Everything shown is inside the window, with the Back button below.
    shown = [r.button for r in scene.game_rows + scene.recent_rows]
    assert max(b.rect.bottom for b in shown) <= scene.panel.bottom
    back = next(b for b in scene.buttons if b.id == "back")
    # (Under 480 pixels, at the full GUI scale, the fields alone fill the
    # panel: the lists keep one row each and the Back button overlaps.)
    assert size[1] < TALL_ENOUGH or back.rect.y >= scene.panel.bottom
    assert back.rect.bottom <= app.screen[1]
    # Down walks the keyboard through every game and recent server.
    seen: set[str] = set()
    scene.on_event(press(keys.KEY_DOWN))
    for _ in range(30):
        active = scene.focus.focused(scene._stops())
        assert active is not None
        seen.add(active)
        scene.on_event(press(keys.KEY_DOWN))
    assert {f"game:{n}" for n in range(7)} | {
        f"recent:{n}" for n in range(5)
    } <= seen
    # Up scrolls back, and a game or server scrolled to can be joined.
    scene.render()
    app.batch.flush()
    scene.on_event(press(keys.KEY_UP))
    assert scene.focus.focused(scene._stops()) is not None
    mouse = scene.games_top + 1
    monkeypatch.setattr(
        type(app.window), "mouse_pos", property(lambda _: (size[0] / 2, mouse))
    )
    for _ in range(7):
        scene.on_event(ScrollEvent(0.0, 1.0, 0))
    assert scene.games_first == 0
    for _ in range(7):
        scene.on_event(ScrollEvent(0.0, -1.0, 0))
    assert scene.games_first == 7 - scene.games_listed
    assert scene.game_rows[-1].button.id == "game:6"
    scene.on_event(
        MouseButtonEvent(
            keys.MOUSE_BUTTON_LEFT,
            keys.PRESS,
            0,
            scene.game_rows[-1].button.rect.center,
        )
    )
    assert scene.target == "G6 (10.0.1.1:1006)"
    scene.cancel()
    # The wheel over the remembered servers moves those.
    monkeypatch.setattr(
        type(app.window),
        "mouse_pos",
        property(lambda _: (size[0] / 2, scene.recent_top + 1)),
    )
    for _ in range(5):
        scene.on_event(ScrollEvent(0.0, -1.0, 0))
    assert scene.recent_rows[-1].button.id == "recent:4"
    assert scene.games_first == 7 - scene.games_listed
    scene.on_exit()


def test_a_finger_drag_moves_the_list_in_proportion(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Small drag steps add up to rows; each one is not a row."""
    monkeypatch.setattr(app, "worlds_dir", tmp_path)
    app.update_settings(player_name="Guest")
    for number in range(MAX_LISTED_WORLDS + 6):
        (tmp_path / f"W{number:02}{SUFFIX}").write_text(
            f'{{"name": "W{number:02}"}}', encoding="utf-8"
        )
    scene = WorldsScene(app, back=MainMenu(app))
    app.switch(scene)
    # A finger dragging up sends steps of a quarter of a wheel notch.
    for _ in range(3):
        scene.on_event(ScrollEvent(0.0, -0.25, 0))
    assert scene.first == 0
    scene.on_event(ScrollEvent(0.0, -0.25, 0))
    assert scene.first == 1
    for _ in range(8):
        scene.on_event(ScrollEvent(0.0, -0.25, 0))
    assert scene.first == THREE
    # And back down by the same.
    for _ in range(8):
        scene.on_event(ScrollEvent(0.0, 0.25, 0))
    assert scene.first == 1


def test_a_held_escape_does_not_quit_from_the_main_menu(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Escape held down while coming back to the menu leaves the game be."""
    quits: list[bool] = []
    monkeypatch.setattr(app, "quit", lambda: quits.append(True))
    menu = MainMenu(app)
    menu.on_event(repeat(keys.KEY_ESCAPE))
    menu.on_event(KeyEvent(keys.KEY_ESCAPE, keys.RELEASE, 0))
    assert not quits
    menu.on_event(press(keys.KEY_ESCAPE))
    assert not quits
    assert menu.notice
    menu.on_event(press(keys.KEY_ESCAPE))
    assert quits == [True]


def test_a_button_cancels_the_ask_to_quit_on_escape(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Escape asks first; using another button forgets it."""
    quits: list[bool] = []
    monkeypatch.setattr(app, "quit", lambda: quits.append(True))
    menu = MainMenu(app)
    menu.on_event(press(keys.KEY_ESCAPE))
    menu.on_button("nothing")
    assert not menu.notice
    menu.on_event(press(keys.KEY_ESCAPE))
    assert not quits


def finger(pos: tuple[float, float], *, down: bool) -> MouseButtonEvent:
    """Make the mouse button event a finger makes.

    Returns:
        MouseButtonEvent: The press or the lift, marked as a touch.

    """
    action = keys.PRESS if down else keys.RELEASE
    return MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, action, 0, pos, touch=True)


def test_a_finger_drags_the_world_list_and_taps_a_world(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A drag that starts on a world scrolls instead of playing it."""
    monkeypatch.setattr(app, "worlds_dir", tmp_path)
    app.update_settings(player_name="Guest")
    total = MAX_LISTED_WORLDS + 4
    for number in range(total):
        (tmp_path / f"W{number:02}{SUFFIX}").write_text(
            f'{{"name": "W{number:02}"}}', encoding="utf-8"
        )
    scene = WorldsScene(app, back=MainMenu(app))
    app.switch(scene)
    assert scene.drag_scrolls
    spot = scene.world_buttons[1].rect.center
    # Down, a drag (the app turns it into scrolls), up: nothing is played.
    scene.on_event(finger(spot, down=True))
    scene.on_event(ScrollEvent(0.0, -1.0, 0))
    scene.on_event(finger(spot, down=False))
    assert scene.first == 1
    assert app.pending_scene is scene
    # A tap plays the world it is on, once the finger lifts.
    scene.on_event(finger(spot, down=True))
    assert app.pending_scene is scene
    scene.on_event(finger(spot, down=False))
    assert isinstance(app.pending_scene, LoadingScene)


class _Shapes:
    """Stands in for the batch and the text: keeps the shapes drawn."""

    def __init__(self) -> None:
        self.calls: list[
            tuple[tuple[float, ...], tuple[float, ...], float]
        ] = []

    def shape(
        self,
        rect: tuple[float, ...],
        color: tuple[float, ...],
        *,
        radius: float = 0,
        border: float = 0,
    ) -> None:
        del radius
        self.calls.append((rect, color, border))

    @staticmethod
    def fit(label: str, size: int, room: float) -> str:
        del size, room
        return label

    @staticmethod
    def draw(*args: object, **kwargs: object) -> None:
        del args, kwargs


def test_a_held_mouse_button_pushes_the_button_under_it_in() -> None:
    """Pressed looks like neither resting nor hovered: dark, accent border."""
    config = load_ui(path.DATA_DIR)
    style = Style(config, config.default_theme)
    button = Button("b", "B", Rect(10, 10, 80, 30))

    def look(
        mouse: tuple[float, float], origin: tuple[float, float] | None
    ) -> list[object]:
        shapes = _Shapes()
        set_press(origin)
        try:
            button.draw(shapes, shapes, style, mouse)  # type: ignore[arg-type]
        finally:
            set_press(None)
        return list(shapes.calls)

    on, off = (20.0, 20.0), (200.0, 200.0)
    rest = look(off, on)
    hover = look(on, None)
    pressed = look(on, on)
    assert look(off, None) == rest
    # A drag that began elsewhere and crosses the button does not push it.
    assert look(on, off) == hover
    assert len({str(rest), str(hover), str(pressed)}) == 3  # ruff: ignore[magic-value-comparison]
    assert pressed[0][1] == rest[0][1]
    assert pressed[1][1] != rest[1][1]
