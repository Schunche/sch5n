# Copyright (c) 2026 Schunche
"""Polish of the sky, the backdrops and the weather over them."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client.app import App, Options
from sch5n.client.render.daynight import (
    DARK_SIDE_ALPHA,
    MOON_CELL,
    draw_stars_and_moon,
)
from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import WindowError
from sch5n.world.save import World
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from collections.abc import Iterator

TILE = 32
MOSTLY_RAIN = 0.2
MOSTLY_SNOW = 0.95


class Recorder:
    """A batch that remembers the shapes drawn on it."""

    ui_pixel = 3

    def __init__(self) -> None:
        """Start with nothing drawn."""
        self.shapes: list[tuple[tuple[float, ...], tuple[float, ...]]] = []

    def shape(
        self,
        rect: tuple[float, ...],
        color: tuple[float, ...],
        *_args: float,
        **_options: float,
    ) -> None:
        """Remember a shape."""
        self.shapes.append((rect, color))


def test_the_dark_side_of_the_moon_lets_the_sky_shine_through() -> None:
    """A new moon is a faint ghost, not a dark hole in the sky."""
    batch = Recorder()
    # Midnight: the moon stands high, the sky is all night.
    draw_stars_and_moon(batch, (1280, 720), 400.0, 0.0, 0.0)  # type: ignore[arg-type]
    cells = [c for r, c in batch.shapes if r[2] == MOON_CELL]
    assert cells
    assert {round(c[3], 3) for c in cells} == {round(DARK_SIDE_ALPHA, 3)}
    batch = Recorder()
    draw_stars_and_moon(batch, (1280, 720), 400.0, 0.0, 0.5)  # type: ignore[arg-type]
    alphas = {round(c[3], 3) for r, c in batch.shapes if r[2] == MOON_CELL}
    # A full moon has lit cells at full strength.
    assert 1.0 in alphas


def test_rain_ends_on_the_ground_instead_of_falling_through_it() -> None:
    """No streak reaches under the floor, and a floor of 0 leaves none."""
    from unittest.mock import MagicMock  # ruff: ignore[import-outside-top-level]

    import numpy as np  # ruff: ignore[import-outside-top-level]

    from sch5n.client.render import rain  # ruff: ignore[import-outside-top-level]

    screen = (640, 360)
    ground = 200.0
    floor = rain.Floor(0.0, 32.0, np.full(20, ground))
    batch = MagicMock()
    rain.draw_rain(batch, screen, 1.0, 40, floor=floor)
    (streaks, _color), _ = batch.shapes.call_args
    assert len(streaks) > 0
    # Rows are x, y, width, height: the foot of every streak is above it.
    assert (streaks[:, 1] + streaks[:, 3] <= ground + 1e-6).all()
    assert (streaks[:, 3] > 0).all()
    covered = rain.Floor(0.0, 32.0, np.full(20, -5.0))
    batch = MagicMock()
    rain.draw_rain(batch, screen, 1.0, 40, floor=covered)
    # Under a roof nothing is left on screen (above the top edge, at most).
    for call in batch.shapes.call_args_list:
        (streaks, _color), _ = call
        assert (streaks[:, 1] + streaks[:, 3] <= 0.0).all()


def test_snow_stops_at_the_floor_too() -> None:
    """Flakes that would be under the ground are not drawn."""
    from unittest.mock import MagicMock  # ruff: ignore[import-outside-top-level]

    import numpy as np  # ruff: ignore[import-outside-top-level]

    from sch5n.client.render import rain  # ruff: ignore[import-outside-top-level]

    batch = MagicMock()
    rain.draw_snow(batch, (640, 360), 1.0, 9, floor=None)
    free = batch.shape.call_count
    batch = MagicMock()
    rain.draw_snow(
        batch,
        (640, 360),
        1.0,
        9,
        floor=rain.Floor(0.0, 32.0, np.full(20, 180.0)),
    )
    assert batch.shape.call_count < free
    flakes = [call.args[0] for call in batch.shape.call_args_list[1:]]
    assert all(rect[1] + rect[3] <= 180.0 + 4.0 for rect in flakes)


def test_the_floor_follows_the_columns() -> None:
    """A floor looks up the column under a screen x, clamped to the view."""
    import numpy as np  # ruff: ignore[import-outside-top-level]

    from sch5n.client.render import rain  # ruff: ignore[import-outside-top-level]

    floor = rain.Floor(-10.0, 32.0, np.array([1.0, 2.0, 3.0]))
    found = floor.at(np.array([-50.0, -10.0, 21.9, 22.0, 54.0, 500.0]))
    assert found.tolist() == [1.0, 1.0, 1.0, 2.0, 3.0, 3.0]


def test_clouds_do_not_outrun_the_scenery_in_front_of_them() -> None:
    """Clouds are drawn behind the hills, so they never move faster."""
    from sch5n.game.config import (  # ruff: ignore[import-outside-top-level]
        CloudConfig,
        SceneryConfig,
        SkyConfig,
    )

    follow = CloudConfig().follow
    assert 0 < follow[0] <= follow[1]
    # The nearest cloud moves no faster than the sky's horizon or any band.
    assert follow[1] <= SkyConfig().parallax
    bands = SceneryConfig()
    assert follow[1] <= min(
        getattr(bands, name).parallax for name in ("mid", "hill", "near")
    )


def test_the_sun_is_a_round_disc_that_sets_at_night() -> None:
    """The sun is symmetrical, drawn by day and gone at midnight."""
    from sch5n.client.render.daynight import (  # ruff: ignore[import-outside-top-level]
        SUN_CELL,
        SUN_SIZE,
        draw_sun,
        sun_bitmap,
    )

    rows = sun_bitmap()
    assert len(rows) == SUN_SIZE
    assert all(row == row[::-1] for row in rows)
    assert rows == rows[::-1]
    assert rows[SUN_SIZE // 2][SUN_SIZE // 2] == "#"
    assert rows[0][0] == " "
    noon, midnight = Recorder(), Recorder()
    draw_sun(noon, (1280, 720), 400.0, 0.5)  # type: ignore[arg-type]
    draw_sun(midnight, (1280, 720), 400.0, 0.0)  # type: ignore[arg-type]
    cells = sum(row.count("#") + row.count("o") for row in rows)
    assert len(noon.shapes) == cells
    assert all(r[2] == SUN_CELL for r, _ in noon.shapes)
    assert midnight.shapes == []


def test_the_sky_glow_sits_where_the_sun_disc_is_drawn() -> None:
    """Glow and disc climb the same part of the sky, as the moon does."""
    from sch5n.client.render.daynight import (  # ruff: ignore[import-outside-top-level]
        SUN_CELL,
        SUN_SIZE,
        draw_sun,
        sky_span,
    )
    from sch5n.game.daylight import (  # ruff: ignore[import-outside-top-level]
        sun_position,
    )

    horizon, screen = 400.0, (1280, 720)
    for phase in (0.3, 0.5, 0.7):
        batch = Recorder()
        draw_sun(batch, screen, horizon, phase)  # type: ignore[arg-type]
        top = min(r[1] for r, _ in batch.shapes)
        centre = top + SUN_SIZE * SUN_CELL / 2
        across, up = sun_position(phase)
        assert centre == pytest.approx(
            horizon - up * sky_span(horizon, screen[1]), abs=1
        )
        left = min(r[0] for r, _ in batch.shapes)
        assert left + SUN_SIZE * SUN_CELL / 2 == pytest.approx(
            across * screen[0], abs=1
        )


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


def test_rain_turns_to_snow_over_a_moment_at_a_border(app: App) -> None:
    """Crossing from grass to snow does not switch the weather in a frame."""
    blocks = app.content.blocks
    grass, snow = blocks.id_of("grass"), blocks.id_of("snow")
    tilemap = TileMap(blocks)
    for x in range(-60, 61):
        for y in range(12):
            tilemap.set(x, y, grass if x < 0 else snow)
    play = PlayScene.singleplayer(app, World("w", tilemap, {}), None)
    for _ in range(3):
        play.tick()
    assert play.server is not None
    game = play.server.game
    body = game.player.body
    body.x, body.y, body.vy = -20 * TILE, -6 * TILE, 0.0
    game.sky.set("rain", game.clock, app.tick_rate)
    for _ in range(30):
        play.tick()
    renderer = play.renderer
    app.tick_alpha = 1.0

    def look(column: int) -> None:
        play.camera.center_x = column * TILE + 10
        play.camera.center_y = -2 * TILE
        # Only the weather matters here, not the rest of the picture.
        renderer.draw_rain(play.world, play.camera)
        app.batch.flush()

    for _ in range(60):
        look(-20)
    assert renderer.snow_mix == pytest.approx(0.0)
    look(20)
    first = renderer.snow_mix
    # A frame after crossing, it is mostly still rain.
    assert 0.0 < first < MOSTLY_RAIN
    for _ in range(80):
        look(20)
    assert renderer.snow_mix > MOSTLY_SNOW
    play.leave(save=False)
