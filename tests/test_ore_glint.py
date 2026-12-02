# Copyright (c) 2026 Schunche
"""Ore veins show a little through the dark of a cave."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import numpy as np
import pytest

from sch5n.client import world_view
from sch5n.client.app import App, Options
from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import WindowError
from sch5n.world.save import World
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from collections.abc import Iterator

TILE = 32
DEEP = 600
"""Row of the ore: far under any sky, where nothing lights the rock."""
FAINT = 128
"""Brightness the ore stays under, far from what a torch would show."""
FAR = 16
"""Tiles between the player and the ore, past the player's own light."""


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


def ore_patch(app: App) -> np.ndarray:
    """Draw a dark cave with an ore in its rock and read the ore's tile.

    Returns:
        np.ndarray: RGB pixels of the tile, top row first.

    """
    blocks = app.content.blocks
    tilemap = TileMap(blocks)
    stone = blocks.id_of("stone")
    for x in range(-24, 25):
        for y in range(DEEP - 12, DEEP + 12):
            tilemap.set(x, y, stone)
    tilemap.set(FAR, DEEP, blocks.id_of("gold"))
    play = PlayScene.singleplayer(app, World("w", tilemap, {}), None)
    assert play.server is not None
    body = play.server.game.player.body
    body.x, body.y = -FAR * TILE, (DEEP - 1) * TILE
    for _ in range(3):
        play.tick()
    play.camera.zoom = 1.0
    play.camera.center_x = 0.0
    play.camera.center_y = DEEP * TILE
    app.tick_alpha = 1.0
    play.render()
    app.batch.flush()
    _, _, w, h = app.ctx.viewport
    data = app.ctx.screen.read(viewport=(0, 0, w, h), components=4)
    pixels = np.frombuffer(data, np.uint8).reshape(h, w, 4)[::-1, :, :3]
    left = w // 2 + FAR * TILE
    top = h // 2 - TILE // 2
    play.leave()
    return pixels[top : top + TILE, left : left + TILE].astype(int)


def test_a_vein_far_from_any_light_shows_a_little(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ore's pixels are brighter than the dark alone leaves them."""
    with_glint = ore_patch(app)
    monkeypatch.setattr(world_view, "GLINT", 0.0)
    without = ore_patch(app)
    assert with_glint.sum() > without.sum()
    assert with_glint.max() < FAINT
