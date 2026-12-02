# Copyright (c) 2026 Schunche
"""The shake setting also tones down the flashes over the whole screen."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client.camera import FLASH_SCALE, SHAKE_SCALE
from sch5n.client.scenes.play import HURT_FLASH_ALPHA, PlayScene
from sch5n.client.window import WindowError
from sch5n.game.config import ShakeLevel
from tests.ui_rig import open_app

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.app import App

FULL_FLASH = 1.0


def test_every_level_has_a_flash_scale_that_never_hides_the_flash() -> None:
    """A flash stays: it is part of how a hit is told; only weaker."""
    assert set(FLASH_SCALE) == set(ShakeLevel) == set(SHAKE_SCALE)
    assert 0 < FLASH_SCALE[ShakeLevel.OFF] < FLASH_SCALE[ShakeLevel.LOW]
    assert FLASH_SCALE[ShakeLevel.LOW] < FLASH_SCALE[ShakeLevel.NORMAL]
    assert max(FLASH_SCALE.values()) == FULL_FLASH


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window.

    Yields:
        App: The application.

    """
    try:
        application = open_app(tmp_path_factory.mktemp("flash"))
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


def _hurt_alpha(app: App, level: ShakeLevel) -> float:
    """Draw the red flash of a hit at a shake level.

    Returns:
        float: Opacity of the red layer over the screen.

    """
    app.update_settings(screen_shake=level)
    play = PlayScene.singleplayer(app)
    app.scene = play
    play.on_enter()
    try:
        play.hurt_ticks = 12
        play.death_ticks = 0
        seen: list[float] = []
        shape = app.batch.shape

        def spy(
            box: tuple[float, ...], color: tuple[float, ...], **kw: object
        ) -> None:
            if box[:2] == (0, 0) and color[:3] == (200 / 255, 0.0, 0.0):
                seen.append(color[3])
            shape(box, color, **kw)  # type: ignore[arg-type]

        app.batch.shape = spy  # type: ignore[method-assign]
        play._draw_hurt()  # ruff: ignore[private-member-access]
        del app.batch.shape
    finally:
        play.leave(save=False)
    assert len(seen) == 1
    return seen[0]


def test_the_red_flash_of_a_hit_follows_the_setting(app: App) -> None:
    """Off leaves a faint flash; normal is the full one."""
    off = _hurt_alpha(app, ShakeLevel.OFF)
    normal = _hurt_alpha(app, ShakeLevel.NORMAL)
    assert normal == pytest.approx(HURT_FLASH_ALPHA)
    assert 0 < off < normal
