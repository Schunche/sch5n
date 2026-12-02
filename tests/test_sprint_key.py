# Copyright (c) 2026 Schunche
"""Sprinting follows the key the player chose, not always Left Shift."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.keybinds import Action, Binding, Context
from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import WindowError
from tests.ui_rig import Rig, open_app

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.app import App


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window.

    Yields:
        App: The application.

    """
    try:
        application = open_app(tmp_path_factory.mktemp("sprint"))
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


def test_the_sprint_key_can_be_changed_and_the_tip_names_it(app: App) -> None:
    """Left Shift sprints at first; once rebound only the new key does."""
    play = PlayScene.singleplayer(app)
    app.scene = play
    play.on_enter()
    rig = Rig(app)
    try:
        rig.down_keys = {keys.KEY_LEFT_SHIFT}
        assert play._input().sprint  # ruff: ignore[private-member-access]
        assert play._controls().sprint == "Left Shift"  # ruff: ignore[private-member-access]
        app.keybinds[Context.GAME].bind(
            Action.SPRINT, 0, Binding.key(keys.KEY_Z)
        )
        assert not play._input().sprint  # ruff: ignore[private-member-access]
        rig.down_keys = {keys.KEY_Z}
        assert play._input().sprint  # ruff: ignore[private-member-access]
        assert play._controls().sprint == "Z"  # ruff: ignore[private-member-access]
        app.keybinds[Context.GAME].bind(Action.SPRINT, 0, None)
        assert play._controls().sprint is None  # ruff: ignore[private-member-access]
    finally:
        app.keybinds[Context.GAME].reset()
        play.leave(save=False)
