# Copyright (c) 2026 Schunche
"""Random mouse and keyboard input on the real play scene.

The server runs inside the game, or apart over a loopback connection. See
`tests/ui_fuzz.py` for what is checked after every step. Skipped without a
display.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import WindowError
from sch5n.game.session import GameSetup
from sch5n.server.server import Server
from tests.test_server import connect_tcp
from tests.test_session import flat_world
from tests.ui_fuzz import run
from tests.ui_rig import Rig, open_app

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.app import App

WARMUP = 20
STEPS = 150
SEEDS = (1, 2, 3)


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


@pytest.mark.parametrize("seed", SEEDS)
def test_random_input_on_a_local_game_breaks_nothing(
    app: App, seed: int
) -> None:
    """Inventory, chests, crafting and windows survive a random player."""
    play = PlayScene.singleplayer(app)
    app.scene = play
    play.on_enter()
    rig = Rig(app)
    play.mouse.clock = lambda: rig.now
    rig.frames(WARMUP)
    server = play.server
    assert server is not None
    try:
        assert run(rig, play, server, seed=seed, steps=STEPS) == []
    finally:
        rig.hold_modifiers(0)
        app.scene = play
        play.leave(save=False)


def test_random_input_over_a_connection_breaks_nothing(app: App) -> None:
    """The same, with the server on the other end of a socket."""
    server = Server(
        app.content,
        flat_world(app.content),
        GameSetup(seed=1, spawn=(0, 0)),
        name="fuzz",
    )
    server.listen("127.0.0.1", 0, announce=False)
    session = connect_tcp(server, app.content, "fuzzer")
    play = PlayScene(app, session)
    app.scene = play
    play.on_enter()
    rig = Rig(app, server)
    play.mouse.clock = lambda: rig.now
    rig.frames(WARMUP)
    try:
        assert run(rig, play, server, seed=SEEDS[0], steps=STEPS) == []
    finally:
        rig.hold_modifiers(0)
        app.scene = play
        play.leave(save=False)
        server.close()
