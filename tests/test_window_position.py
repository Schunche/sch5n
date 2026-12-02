# Copyright (c) 2026 Schunche
"""The window opens where it was when the game last closed."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client.app import App, Options
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.window import ResizeEvent, WindowError
from sch5n.game.config import DisplayMode
from sch5n.game.content import load_settings
from sch5n.utility import path

if TYPE_CHECKING:
    from pathlib import Path

SPOT = (240, 160)
"""A place on any screen the tests run on."""
FAR_AWAY = (-90_000, -90_000)
"""A place on no monitor, like one unplugged since."""


def open_app(user: Path) -> App:
    """Open a hidden window with settings in `user`.

    Returns:
        App: The application.

    """
    try:
        return App(
            Options(
                hidden=True,
                seed=0,
                settings_file=user / "settings.json",
                worlds_dir=user / "worlds",
            )
        )
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")


def saved(user: Path) -> tuple[int | None, int | None]:
    """Read the saved window position.

    Returns:
        tuple[int | None, int | None]: Left and top.

    """
    s = load_settings(path.DATA_DIR, user / "settings.json")
    return s.window_x, s.window_y


def test_the_window_comes_back_where_it_was(tmp_path: Path) -> None:
    """Closing saves the position, and the next start puts it there."""
    app = open_app(tmp_path)
    if app.window.display.windowed_position() is None:
        app.release()
        pytest.skip("This window system does not tell where windows are")
    assert app.settings.window_x is None
    app.window.display.place(SPOT)
    app.release()
    assert saved(tmp_path) == SPOT

    app = open_app(tmp_path)
    try:
        assert app.window.display.windowed_position() == SPOT
    finally:
        app.release()


def test_a_place_on_no_monitor_is_ignored(tmp_path: Path) -> None:
    """A position from a monitor that is gone does not lose the window."""
    app = open_app(tmp_path)
    try:
        before = app.window.display.windowed_position()
        app.window.display.place(FAR_AWAY)
        assert app.window.display.windowed_position() == before
    finally:
        app.release()


def drag_to(app: App, size: tuple[int, int]) -> None:
    """Resize the window as a player dragging its edge does."""
    app.window.set_size(size)
    app.window._events.append(ResizeEvent(*app.window.size))  # ruff: ignore[private-member-access]
    scene = MainMenu(app)
    app.scene = scene
    app._dispatch(scene)  # ruff: ignore[private-member-access]


def test_a_dragged_size_comes_back_too(tmp_path: Path) -> None:
    """Closing saves the size the window was dragged to, not only its place."""
    app = open_app(tmp_path)
    drag_to(app, (900, 500))
    assert app.window.size == (900, 500)
    # The settings page shows the size the window has.
    assert (app.settings.window_width, app.settings.window_height) == (
        900,
        500,
    )
    app.release()
    s = load_settings(path.DATA_DIR, tmp_path / "settings.json")
    assert (s.window_width, s.window_height) == (900, 500)

    app = open_app(tmp_path)
    try:
        assert app.window.size == (900, 500)
    finally:
        app.release()


def test_the_size_of_a_fullscreen_window_is_not_kept(tmp_path: Path) -> None:
    """Closing in fullscreen saves the window's own size, not the screen's."""
    app = open_app(tmp_path)
    drag_to(app, (900, 500))
    app.update_settings(display_mode=DisplayMode.BORDERLESS)
    app.window.display.resize_windowed(app.window.size)
    drag_to(app, app.window.size)
    app.release()
    s = load_settings(path.DATA_DIR, tmp_path / "settings.json")
    assert (s.window_width, s.window_height) == (900, 500)


def test_a_window_too_big_for_the_screen_opens_smaller(tmp_path: Path) -> None:
    """A size saved on a bigger monitor does not open beyond this one."""
    (tmp_path / "settings.json").write_text(
        '{"window_width": 16000, "window_height": 9000}'
    )
    app = open_app(tmp_path)
    try:
        desktop = app.window.display.desktop_mode()
        if desktop is None:
            pytest.skip("No monitor to measure")
        width, height = app.window.size
        assert width <= desktop.width
        assert height <= desktop.height
    finally:
        app.release()
