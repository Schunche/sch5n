# Copyright (c) 2026 Schunche
"""The tile outline lies exactly over the tile it marks."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import numpy as np
import pytest

from sch5n.client.app import App, Options
from sch5n.client.render.batch import rgba
from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import WindowError
from sch5n.world.save import World
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from collections.abc import Iterator

TILE = (2, -20)
"""The tile the block and the outline are at."""
CHANGE = 70
"""Colour difference from which a pixel counts as drawn."""


def bounds(drawn: np.ndarray) -> tuple[int, int, int, int]:
    """Find the box of the pixels that differ.

    Returns:
        tuple[int, int, int, int]: Left, top, right and bottom.

    """
    ys, xs = np.nonzero(drawn.max(axis=2) > CHANGE)
    return (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)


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


def read_pixels(app: App) -> np.ndarray:
    """Read back the screen.

    Returns:
        np.ndarray: RGB pixels, top row first.

    """
    _, _, w, h = app.ctx.viewport
    data = app.ctx.screen.read(viewport=(0, 0, w, h), components=4)
    return np.frombuffer(data, np.uint8).reshape(h, w, 4)[::-1, :, :3]


@pytest.mark.parametrize("zoom", [0.67, 1.0, 1.5, 2.3])
@pytest.mark.parametrize("fraction", [0.0, 0.37, 0.9])
def test_the_outline_covers_the_tile_at_any_zoom_and_camera_position(
    app: App,
    zoom: float,
    fraction: float,
) -> None:
    """The camera is not on whole pixels, the world is drawn on them."""
    blocks = app.content.blocks
    play = PlayScene.singleplayer(app, World("w", TileMap(blocks), {}), None)
    for _ in range(3):
        play.tick()
    assert play.server is not None
    body = play.server.game.player.body
    body.x, body.y, body.vy = 0, -30 * play.tile_size, 0
    play.tick()
    size = play.tile_size
    play.camera.zoom = zoom
    tiles = play.world.tilemap

    def frame(*, block: bool, outline: bool) -> np.ndarray:
        tiles.set(*TILE, blocks.id_of("stone") if block else 0)
        play.camera.center_x = 2 * size + size / 2 + fraction
        play.camera.center_y = TILE[1] * size + size / 2 + fraction
        play.render()
        if outline:
            play._outline(TILE, rgba((255, 0, 0), 1.0))  # ruff: ignore[private-member-access]
        app.batch.flush()
        return read_pixels(app).astype(int)

    empty = frame(block=False, outline=False)
    stone = frame(block=True, outline=False)
    marked = frame(block=False, outline=True)
    assert bounds(abs(stone - empty)) == bounds(abs(marked - empty))
    play.leave()


def test_a_frame_between_ticks_shows_the_world_between_and_leaves_it_alone(
    app: App,
) -> None:
    """Half a tick on, the picture is half a step back and nothing is moved."""
    blocks = app.content.blocks
    play = PlayScene.singleplayer(app, World("w", TileMap(blocks), {}), None)
    for _ in range(3):
        play.tick()
    assert play.server is not None
    body = play.server.game.player.body
    body.x, body.y, body.vy = 0, -30 * play.tile_size, 0
    play.tick()
    player = play.player
    assert player is not None
    for _ in range(4):
        player.body.x += 6
        play.camera.track(player.body.center, 6.0, 0.5)
        play.motion.record(play.world, play.camera)
    place, pose = player.body.x, play.camera.pose
    app.tick_alpha = 1.0
    play.render()
    app.batch.flush()
    whole = read_pixels(app).astype(int)
    app.tick_alpha = 0.5
    play.render()
    app.batch.flush()
    half = read_pixels(app).astype(int)
    app.tick_alpha = 1.0
    assert (player.body.x, play.camera.pose) == (place, pose)
    assert abs(half - whole).max() > CHANGE
    play.leave()


def test_a_camera_far_above_the_world_still_draws(app: App) -> None:
    """Flying out of the top of the world once crashed the biome sky look."""
    blocks = app.content.blocks
    play = PlayScene.singleplayer(app, World("w", TileMap(blocks), {}), None)
    play.tick()
    play.camera.center_y = -100000.0
    play.render()
    app.batch.flush()
    play.leave()
