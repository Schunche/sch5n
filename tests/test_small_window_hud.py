# Copyright (c) 2026 Schunche
"""The HUD at the smallest window and at awkward shapes of window.

The window is never smaller than 400x300 (`window.MIN_WINDOW`), and can be
dragged very wide or very tall. At each such size and in both languages the
HUD parts must lie on the window and not over each other or the player's
figure. Skipped without a display.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import WindowError
from sch5n.i18n import set_language
from tests.ui_rig import EXTREME_SIZES, Rig, hud_flaws, open_app

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.app import App

WARMUP = 20
SCALES = (0.67, 1.0, 2.0, None)
LANGUAGES = ("en", "hu")
NEAR_MINIMUM = ((440, 320), (480, 340), (520, 360))
"""Where the chat's reserved place used to reach the player's figure."""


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
    rigging.resize((1280, 720))
    app.update_settings(gui_scale=1.0, language="en")
    set_language("en")
    app.scene = play
    play.leave(save=False)


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_closed_hud_is_clear_of_the_figure_at_every_size(
    app: App, rig: Rig, language: str
) -> None:
    """The chat and notices stop short of the player, from 400x300 up."""
    app.update_settings(language=language)
    wrong: list[str] = []
    for size in (*EXTREME_SIZES, *NEAR_MINIMUM):
        for scale in SCALES:
            rig.resize(size)
            app.update_settings(gui_scale=scale)
            rig.frames(3)
            play = rig.scene
            assert isinstance(play, PlayScene)
            wrong += [
                f"{size} {scale} {language}: {flaw}"
                for flaw in hud_flaws(play, app.screen)
            ]
    assert wrong == []
