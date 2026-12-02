# Copyright (c) 2026 Schunche
"""Graphics objects are freed: counted over scene switches and many frames.

moderngl never frees an object that was dropped without `release()`, so
each test watches two numbers: the live objects (not released yet), and
those that were dropped without being released (a leak for good).
"""

from __future__ import annotations

import gc
from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest
from moderngl import InvalidObject

from sch5n.client.app import App, Options
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import WindowError
from sch5n.world.save import World
from sch5n.world.terrain import Terrain
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.scenes.base import Scene

KINDS = (
    moderngl.Texture,
    moderngl.Buffer,
    moderngl.VertexArray,
    moderngl.Framebuffer,
    moderngl.Program,
    moderngl.Renderbuffer,
    moderngl.Sampler,
)
SWITCHES = 20
"""Times the game is entered and left."""
GAME_TICKS = 20
FRAMES = 500
JUMP_COLUMNS = 30
"""Columns the player is moved by every few frames, to stream new land."""
JUMP_EVERY = 10
SETTLE_FRAMES = 100
"""Frames after which the caches that fill by use are full."""
ROW_ABOVE_GROUND = 5
LATE_TEXTS = 4


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window with its own settings file.

    Yields:
        App: The application, whose context queues dropped objects.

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
    # Objects that are dropped are noted in `ctx.objects` instead of
    # being forgotten.
    application.ctx.gc_mode = "context_gc"
    yield application
    # The stubs only know the named modes, but `None` turns it off.
    application.ctx.gc_mode = None  # pyright: ignore[reportAttributeAccessIssue]
    application.release()


def live_objects() -> int:
    """Count the graphics objects that exist and are not released.

    Returns:
        int: How many.

    """
    gc.collect()
    return sum(
        1
        for o in gc.get_objects()
        if isinstance(o, KINDS) and not isinstance(o.mglo, InvalidObject)
    )


def dropped_objects(app: App) -> int:
    """Count the objects dropped without being released since the last call.

    Returns:
        int: How many.

    """
    gc.collect()
    count = sum(not isinstance(o, InvalidObject) for o in app.ctx.objects)
    app.ctx.objects.clear()
    return count


def frame(app: App, scene: Scene) -> None:
    """Draw one frame of a scene."""
    scene.update_layout()
    scene.render()
    app.batch.flush()
    app.window.swap()


def test_entering_and_leaving_the_game_frees_what_it_made(app: App) -> None:
    """Repeated trips between the menu and a game keep the same objects."""
    menu = MainMenu(app)
    frame(app, menu)
    dropped_objects(app)
    counts: list[int] = []
    for _ in range(SWITCHES):
        play = PlayScene.singleplayer(app)
        for _ in range(GAME_TICKS):
            play.tick()
        frame(app, play)
        play.leave(save=False)
        play.on_exit()
        del play
        menu = MainMenu(app)
        frame(app, menu)
        counts.append(live_objects())
    assert dropped_objects(app) == 0
    # The first trips fill the caches (text, icons); after that nothing grows.
    assert counts[-1] == counts[1]


def test_many_frames_over_new_land_keep_the_objects_steady(app: App) -> None:
    """Streaming land for 500 frames makes no new graphics objects."""
    tilemap = TileMap(app.content.blocks)
    tilemap.terrain = Terrain(app.content.blocks, 3)
    play = PlayScene.singleplayer(app, World("leaks", tilemap, {}))
    assert play.server is not None
    game = play.server.game
    player_id = next(iter(game.players))
    for _ in range(GAME_TICKS):
        play.tick()
    dropped_objects(app)
    settled = 0
    for i in range(FRAMES):
        if i % JUMP_EVERY == 0:
            body = game.players[player_id].body
            body.x += JUMP_COLUMNS * app.content.game.tile_size
            body.y = (game.surface - ROW_ABOVE_GROUND) * (
                app.content.game.tile_size
            )
        play.tick()
        frame(app, play)
        if i == SETTLE_FRAMES:
            settled = live_objects()
    # A few more texts may be drawn for the first time late; a leak per
    # chunk or per frame would be hundreds.
    assert live_objects() - settled <= LATE_TEXTS
    assert dropped_objects(app) == 0
    play.leave(save=False)
    play.on_exit()


def test_a_new_font_reaches_every_holder_of_the_text_renderer(
    app: App,
) -> None:
    """Replaced text renderers are not left behind making textures."""
    play = PlayScene.singleplayer(app)
    frame(app, play)
    renderer = app.text
    held = play.hud.text
    assert held is renderer
    dropped_objects(app)
    before = live_objects()
    for _ in range(3):
        app.reload_resources()
        frame(app, play)
    assert app.text is renderer
    assert play.hud.text is renderer
    play.leave(save=False)
    play.on_exit()
    del play, held
    assert dropped_objects(app) == 0
    assert live_objects() <= before
