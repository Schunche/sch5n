# Copyright (c) 2026 Schunche
"""Pausing the game when its window loses the focus."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client.app import App, Options
from sch5n.client.scenes.play import PlayScene
from sch5n.client.scenes.settings import (
    PAGE_OPTIONS,
    Option,
    Page,
    SettingsScene,
    change_option,
    option_value,
)
from sch5n.client.window import FocusEvent, WindowError
from sch5n.game.config import Settings, load_model

if TYPE_CHECKING:
    from collections.abc import Iterator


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


def test_a_hidden_window_never_reports_losing_the_focus(app: App) -> None:
    """Test windows are hidden; they must not pause anything at start."""
    for _ in range(3):
        assert not any(isinstance(e, FocusEvent) for e in app.window.poll())


def test_losing_the_focus_opens_the_pause_menu(app: App) -> None:
    """As Escape does: the single player world stops until Resume."""
    play = PlayScene.singleplayer(app)
    try:
        play.on_event(FocusEvent(focused=True))
        assert not isinstance(app.pending_scene, SettingsScene)
        play.inventory_open = True
        play.on_event(FocusEvent(focused=False))
        menu = app.pending_scene
        assert isinstance(menu, SettingsScene)
        assert menu.in_game
        assert menu.back is play
        # It says why it opened; a Resume only goes on from it.
        assert "lost focus" in menu.message
        # The inventory stays open behind the menu, for after Resume.
        assert play.inventory_open
        ticks = play.world.ticks
        menu.tick()
        assert play.world.ticks == ticks
        # Coming back to the window leaves the menu open.
        menu.on_event(FocusEvent(focused=True))
        assert app.pending_scene is menu
    finally:
        play.leave()


def test_the_setting_keeps_the_game_running(app: App) -> None:
    """With pausing turned off, losing the focus changes nothing."""
    play = PlayScene.singleplayer(app)
    before = app.pending_scene
    app.update_settings(pause_unfocused=False)
    try:
        play.on_event(FocusEvent(focused=False))
        assert app.pending_scene is before
    finally:
        app.update_settings(pause_unfocused=True)
        play.leave()


def test_the_pause_setting_toggles_and_saves(app: App) -> None:
    """The Interface page switches it; it is on by default."""
    assert Settings().pause_unfocused
    assert Option.PAUSE_UNFOCUSED in PAGE_OPTIONS[Page.INTERFACE]
    assert option_value(app, Option.PAUSE_UNFOCUSED) == "On"
    change_option(app, Option.PAUSE_UNFOCUSED, 1)
    try:
        assert option_value(app, Option.PAUSE_UNFOCUSED) == "Off"
        assert not load_model(Settings, app.settings_file).pause_unfocused
    finally:
        change_option(app, Option.PAUSE_UNFOCUSED, -1)
    assert load_model(Settings, app.settings_file).pause_unfocused
