# Copyright (c) 2026 Schunche
"""Keyboard control of the main menu and other lists of buttons."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.app import App, Options
from sch5n.client.button_focus import ButtonFocus
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.scenes.multiplayer import MultiplayerScene
from sch5n.client.ui import Button
from sch5n.client.window import KeyEvent, MouseMoveEvent, WindowError
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from collections.abc import Iterator

THREE = 3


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
