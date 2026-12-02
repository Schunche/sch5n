# Copyright (c) 2026 Schunche
"""The sky seen down a pit deepens into shadow instead of staying flat."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import numpy as np
import pytest

from sch5n.client.app import App, Options
from sch5n.client.camera import Camera
from sch5n.client.render.scenery import SceneryView
from sch5n.client.window import WindowError

if TYPE_CHECKING:
    from collections.abc import Iterator

HORIZON = (184, 226, 246)
GROUND = 512.0
"""World y of the rim the pit is dug in."""
DEEP = 400.0
"""World pixels the camera is under the rim."""
SKY = (0.5, 0.7, 0.9)
ROUNDING = 3
MIST_TOP = 20
"""Screen rows under the middle where the body of a band is still flat."""
"""Steps of brightness the three channels may gain by rounding."""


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


def column(app: App, pit: float, valley: float) -> np.ndarray:
    """Draw the scenery over a plain sky and read the middle column of it.

    Args:
        app: The application.
        pit: How deep in a pit the camera is, 0 to 1.
        valley: The most the sky is shaded, as in the game data.

    Returns:
        np.ndarray: The red, green and blue of every row, top first.

    """
    config = app.content.game.scenery.model_copy(update={"valley": valley})
    app.scenery.load(app.assets.textures, config, app.assets.generation)
    app.ctx.screen.clear(*SKY, 1.0)
    app.scenery.draw(
        config,
        SceneryView(
            camera=Camera((0.0, GROUND + DEEP)),
            screen=app.screen,
            anchor=GROUND,
            ground=GROUND,
            weights={},
            haze=HORIZON,
            light=1.0,
            visible=0.0,
            underground=(640.0, 2400.0),
            pit=pit,
        ),
    )
    _, _, w, h = app.ctx.viewport
    data = app.ctx.screen.read(viewport=(0, 0, w, h), components=4)
    pixels = np.frombuffer(data, np.uint8).reshape(h, w, 4)[::-1, :, :3]
    return pixels[:, w // 2].astype(int)


def test_the_sky_in_a_pit_gets_darker_with_depth(app: App) -> None:
    """Over the rim it is as it was; further down it deepens, smoothly."""
    flat = column(app, 1.0, 0.0)
    shaded = column(app, 1.0, app.content.game.scenery.valley)
    assert (flat == flat[0]).all()
    brightness = shaded.sum(axis=1)
    # The top rows are over the rim (the camera is 400 px under it).
    assert brightness[0] < flat[0].sum()
    assert brightness[-1] < brightness[0] * 0.8
    # Rounding of the three channels may add a step or two.
    assert (np.diff(brightness) <= ROUNDING).all()


def test_the_sky_is_left_alone_on_the_surface(app: App) -> None:
    """Out of a pit, nothing is shaded."""
    flat = column(app, 0.0, 0.0)
    assert (column(app, 0.0, app.content.game.scenery.valley) == flat).all()


def test_the_flat_body_of_a_band_clears_into_mist_below_its_foot(
    app: App,
) -> None:
    """Where no ground covers it (down a ravine) it is not one flat color."""
    config = app.content.game.scenery
    app.scenery.load(app.assets.textures, config, app.assets.generation)
    app.ctx.screen.clear(*SKY, 1.0)
    # A camera on the rim, so the bands stand where they do on the surface.
    app.scenery.draw(
        config,
        SceneryView(
            camera=Camera((0.0, GROUND)),
            screen=app.screen,
            anchor=GROUND,
            ground=GROUND,
            weights={"plains": 1.0},
            haze=HORIZON,
            light=1.0,
            visible=1.0,
            underground=(640.0, 2400.0),
        ),
    )
    _, _, w, h = app.ctx.viewport
    data = app.ctx.screen.read(viewport=(0, 0, w, h), components=4)
    pixels = np.frombuffer(data, np.uint8).reshape(h, w, 4)[::-1, :, :3]
    body = pixels[:, w // 2].astype(int)
    # The nearest band's foot is a little under the middle of the screen;
    # well under it the body is lighter, towards the haze, than at the foot.
    foot = h // 2 + MIST_TOP
    assert body[-1].sum() > body[foot].sum()
    haze = np.array(HORIZON)
    assert abs(body[-1] - haze).sum() < abs(body[foot] - haze).sum()
