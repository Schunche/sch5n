# Copyright (c) 2026 Schunche
"""The notice of a refused build, in the real client.

Skipped without a display.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.placement import placement_refusal
from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import WindowError
from sch5n.game.inventory import ItemStack
from tests.ui_rig import Rig, open_app

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.app import App

WARMUP = 40
FRAMES = 4
"""Frames a click is held: it is well past the tick that acts on it."""
AIR_ABOVE = 3
"""Tiles above the feet where nothing holds a block up."""


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window.

    Yields:
        App: The application.

    """
    try:
        application = open_app(tmp_path_factory.mktemp("placement"))
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


@pytest.fixture
def rig(app: App) -> Iterator[Rig]:
    """Start a game, put dirt blocks in hand and let it settle.

    Yields:
        Rig: The rig driving the game scene.

    """
    play = PlayScene.singleplayer(app)
    app.scene = play
    play.on_enter()
    rigging = Rig(app)
    server = play.server
    assert server is not None
    inventory = server.game.players[play.world.local_id].inventory
    inventory.slots[0] = ItemStack(app.content.items["dirt_block"], 20)
    inventory.select(0)
    rigging.frames(WARMUP)
    yield rigging
    app.scene = play
    play.leave(save=False)


def _on_screen(play: PlayScene, tile: tuple[int, int]) -> tuple[float, float]:
    """Find where the middle of a tile is on the screen.

    Returns:
        tuple[float, float]: Window position.

    """
    screen = play.app.screen
    size = play.tile_size
    origin = play.camera.screen_to_world((0.0, 0.0), screen)
    unit = play.camera.screen_to_world((100.0, 100.0), screen)
    scale = 100.0 / (unit[0] - origin[0])
    return (
        ((tile[0] + 0.5) * size - origin[0]) * scale,
        ((tile[1] + 0.5) * size - origin[1]) * scale,
    )


def _tiles(play: PlayScene) -> tuple[tuple[int, int], tuple[int, int]]:
    """Pick a tile a block may go on and one in thin air, both in reach.

    Returns:
        tuple[tuple[int, int], tuple[int, int]]: The good one, the bad one.

    """
    world, player = play.world, play.player
    assert player is not None
    held = world.inventory.held
    assert held is not None
    size = play.tile_size
    column = math.floor(player.body.center[0] / size)
    feet = math.floor(player.body.rect.bottom / size) - 1
    tilemap = world.tilemap
    bad = (column, feet - AIR_ABOVE)
    good = next(
        (x, feet)
        for x in (column + 1, column - 1, column + 2, column - 2)
        if tilemap.get(x, feet) == 0 and tilemap.is_solid(x, feet + 1)
    )
    assert placement_refusal(world, player, held.item, bad) is not None
    assert placement_refusal(world, player, held.item, good) is None
    return good, bad


def _click(rig: Rig, play: PlayScene, tile: tuple[int, int]) -> None:
    rig.move(_on_screen(play, tile))
    rig.frames(1)
    rig.button(keys.MOUSE_BUTTON_RIGHT, down=True)
    rig.frames(FRAMES)
    rig.button(keys.MOUSE_BUTTON_RIGHT, down=False)
    rig.frames(2)


def test_a_build_that_works_says_nothing(rig: Rig) -> None:
    """The block the server just placed is not "taken" for the click."""
    play = rig.scene
    assert isinstance(play, PlayScene)
    good, _ = _tiles(play)
    _click(rig, play, good)
    assert play.world.tilemap.get(*good) != 0
    assert play.notice_ticks == 0


def test_a_build_that_works_ends_the_notice_of_a_refused_one(rig: Rig) -> None:
    """Told "no" for one tile, a click on a good tile takes the notice down."""
    play = rig.scene
    assert isinstance(play, PlayScene)
    good, bad = _tiles(play)
    _click(rig, play, bad)
    assert play.notice_ticks > 0
    refusal = play.notice
    _click(rig, play, good)
    assert play.world.tilemap.get(*good) != 0
    assert play.notice_ticks == 0
    assert play.notice == refusal
