# Copyright (c) 2026 Schunche
"""What a new player meets in the first hour, played through the real client.

Skipped without a display.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.hints import RECIPES, tip_text
from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import WindowError
from tests.ui_rig import Rig, open_app

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.app import App

WARMUP = 20
SECONDS = 60


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window.

    Yields:
        App: The application.

    """
    try:
        application = open_app(tmp_path_factory.mktemp("first"))
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


@pytest.fixture
def rig(app: App) -> Iterator[Rig]:
    """Start a survival game and let it settle.

    Yields:
        Rig: The rig driving the game scene.

    """
    play = PlayScene.singleplayer(app)
    app.scene = play
    play.on_enter()
    rigging = Rig(app)
    rigging.frames(WARMUP)
    yield rigging
    app.scene = play
    play.leave(save=False)


def test_the_recipe_book_is_pointed_out_once_the_bag_was_opened(
    app: App, rig: Rig
) -> None:
    """The crafting arrow has no label, so the game tells what it opens."""
    play = rig.scene
    assert isinstance(play, PlayScene)
    rig.tap_key(keys.KEY_TAB)
    rig.frames(2)
    assert play.inventory_open
    shown: list[str] = []
    for _ in range(SECONDS * app.tick_rate):
        play.tick()
        shown = [e.message.text for e in play.chat.entries]
        if tip_text(RECIPES) in shown:
            break
    assert tip_text(RECIPES) in shown
    assert RECIPES.key in play.hints.shown
