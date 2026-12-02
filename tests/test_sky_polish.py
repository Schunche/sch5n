# Copyright (c) 2026 Schunche
"""Polish of the sky, the backdrops and the weather over them."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import glfw
import moderngl
import numpy as np
import pytest

from sch5n.client.app import App, Options
from sch5n.client.render.batch import rgba
from sch5n.client.render.daynight import (
    DARK_SIDE_ALPHA,
    MAX_DARKNESS,
    MOON_CELL,
    MOON_COLORS,
    MOON_LIFT,
    MOON_SIZE,
    STAR_SIZE,
    STARS,
    TWINKLE_DEPTH,
    draw_stars_and_moon,
    moon_bitmap,
    moon_spot,
    moonlit,
    sky_span,
    sun_position,
)
from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import WindowError
from sch5n.game.daylight import daylight
from sch5n.world.save import World
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from collections.abc import Iterator

TILE = 32
SUN_TOLERANCE = 6
MIN_CORE_PIXELS = 300
MOSTLY_RAIN = 0.2
MOSTLY_SNOW = 0.95


class Recorder:
    """A batch that remembers the shapes drawn on it."""

    ui_pixel = 3

    def __init__(self) -> None:
        """Start with nothing drawn."""
        self.drawn: list[tuple[tuple[float, ...], tuple[float, ...]]] = []

    def shape(
        self,
        rect: tuple[float, ...],
        color: tuple[float, ...],
        *_args: float,
        **_options: float,
    ) -> None:
        """Remember a shape."""
        self.drawn.append((rect, color))

    def shapes(
        self,
        rects: np.ndarray,
        colors: np.ndarray,
        **_options: float,
    ) -> None:
        """Remember each row as a shape."""
        for rect, color in zip(rects, colors, strict=True):
            self.shape(tuple(rect), tuple(color))


def test_the_dark_side_of_the_moon_lets_the_sky_shine_through() -> None:
    """A new moon is a faint ghost, not a dark hole in the sky."""
    batch = Recorder()
    # Midnight: the moon stands high, the sky is all night.
    draw_stars_and_moon(batch, (1280, 720), 400.0, 0.0, 0.0)  # type: ignore[arg-type]
    cells = [c for r, c in batch.drawn if r[2] == MOON_CELL]
    assert cells
    assert {round(c[3], 3) for c in cells} == {round(DARK_SIDE_ALPHA, 3)}
    batch = Recorder()
    draw_stars_and_moon(batch, (1280, 720), 400.0, 0.0, 0.5)  # type: ignore[arg-type]
    alphas = {round(c[3], 3) for r, c in batch.drawn if r[2] == MOON_CELL}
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
    free = len(batch.shapes.call_args.args[0])
    batch = MagicMock()
    rain.draw_snow(
        batch,
        (640, 360),
        1.0,
        9,
        floor=rain.Floor(0.0, 32.0, np.full(20, 180.0)),
    )
    flakes = batch.shapes.call_args.args[0]
    assert 0 < len(flakes) < free
    assert all(rect[1] + rect[3] <= 180.0 + 4.0 for rect in flakes)


def test_snow_looks_the_ground_up_once_for_all_its_flakes() -> None:
    """The floor is searched for every flake at once, not one by one."""
    from unittest.mock import MagicMock  # ruff: ignore[import-outside-top-level]

    import numpy as np  # ruff: ignore[import-outside-top-level]

    from sch5n.client.render import rain  # ruff: ignore[import-outside-top-level]

    floor = rain.Floor(0.0, 32.0, np.full(20, 180.0))
    looked = MagicMock(wraps=floor.at)
    floor_at = MagicMock()
    floor_at.at = looked
    rain.draw_snow(MagicMock(), (640, 360), 1.0, 9, floor=floor_at)
    assert looked.call_count == 1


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


def test_the_sun_disc_is_there_by_day_and_gone_at_night() -> None:
    """The sky draws the disc high up in the day, not at midnight."""
    from sch5n.client.render.daynight import (  # ruff: ignore[import-outside-top-level]
        SUN_CELL,
        SUN_SIZE,
        sun_disc,
    )
    from sch5n.game.daylight import (  # ruff: ignore[import-outside-top-level]
        sun_position,
    )

    screen = (1280, 720)
    noon = sun_disc(*sun_position(0.5), screen, 400.0)
    assert noon is not None
    assert noon.alpha == pytest.approx(1.0)
    # The disc is whole on screen.
    assert 0 <= noon.left <= screen[0] - SUN_SIZE * SUN_CELL
    assert 0 <= noon.top <= screen[1]
    assert sun_disc(*sun_position(0.0), screen, 400.0) is None
    # Near the horizon it is redder, and it fades as it sets.
    low = sun_disc(*sun_position(0.27), screen, 400.0)
    assert low is not None
    assert low.core[2] < noon.core[2]
    assert low.alpha <= 1.0


def test_the_sky_glow_sits_where_the_sun_disc_is_drawn() -> None:
    """Glow and disc climb the same part of the sky, as the moon does."""
    from sch5n.client.render.daynight import (  # ruff: ignore[import-outside-top-level]
        SUN_CELL,
        SUN_SIZE,
        sky_span,
        sun_disc,
    )
    from sch5n.game.daylight import (  # ruff: ignore[import-outside-top-level]
        sun_position,
    )

    horizon, screen = 400.0, (1280, 720)
    for phase in (0.3, 0.5, 0.7):
        across, up = sun_position(phase)
        disc = sun_disc(across, up, screen, horizon)
        assert disc is not None
        centre = disc.top + SUN_SIZE * SUN_CELL / 2
        assert centre == pytest.approx(
            horizon - up * sky_span(horizon, screen[1]), abs=1
        )
        assert disc.left + SUN_SIZE * SUN_CELL / 2 == pytest.approx(
            across * screen[0], abs=1
        )


def test_the_sky_shader_draws_the_sun_disc(app: App) -> None:
    """A frame of the sky holds the disc's core, and none at night."""
    import numpy as np  # ruff: ignore[import-outside-top-level]

    from sch5n.client.camera import Camera  # ruff: ignore[import-outside-top-level]
    from sch5n.client.render.daynight import (  # ruff: ignore[import-outside-top-level]
        SUN_CORE,
        sky_at,
    )

    config = app.content.game.sky

    def frame(phase: float) -> np.ndarray:
        sky = sky_at(config, phase)
        app.ctx.screen.clear(0.0, 0.0, 0.0, 1.0)
        app.sky.draw(sky, Camera((0.0, 0.0)), app.screen, 0.0, 0.0)
        _, _, w, h = app.ctx.viewport
        data = app.ctx.screen.read(viewport=(0, 0, w, h), components=4)
        return np.frombuffer(data, np.uint8).reshape(h, w, 4)[::-1, :, :3]

    core = np.array(SUN_CORE)
    near_core = (
        np.abs(frame(0.5).astype(int) - core).max(axis=2) < SUN_TOLERANCE
    )
    # A disc of 9 blocks of 4 pixels: well over a hundred core pixels.
    assert near_core.sum() > MIN_CORE_PIXELS
    assert not (
        np.abs(frame(0.0).astype(int) - core).max(axis=2) < SUN_TOLERANCE
    ).any()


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


def plain_stars_and_moon(  # ruff: ignore[too-many-locals]
    batch: Recorder,
    horizon_y: float,
    day_phase: float,
    moon_phase: float,
    clock: int,
) -> None:
    """Queue the stars and the moon a shape at a time, as first written."""
    screen = (1280, 720)
    width, _ = screen
    night = 1.0 - daylight(day_phase)
    lift = 1.0 / (1.0 - MAX_DARKNESS * night)
    span = sky_span(horizon_y, screen[1])
    scale = batch.ui_pixel / STAR_SIZE
    for star in STARS:
        y = horizon_y - 8 - star.up * span
        if y < 0 or y > horizon_y:
            continue
        light = star.brightness
        if star.rate:
            wave = 0.5 + 0.5 * math.sin(clock * star.rate + star.offset)
            light *= 1.0 - TWINKLE_DEPTH * wave
        side = round(star.size * scale)
        batch.shape(
            (round(star.across * width), round(y), side, side),
            rgba(star.tint, min(1.0, night * light * lift)),
        )
    moon_across, moon_up = sun_position((day_phase + 0.5) % 1.0)
    moon_lift = min(lift, MOON_LIFT)
    y = horizon_y - moon_up * span
    size = MOON_SIZE * MOON_CELL
    left, top = round(moon_across * width - size / 2), round(y - size / 2)
    for row, line in enumerate(moon_bitmap(moon_phase)):
        for column, cell in enumerate(line):
            if cell == " ":
                continue
            color = tuple(
                min(255, round(c * moon_lift)) for c in MOON_COLORS[cell]
            )
            batch.shape(
                (
                    left + column * MOON_CELL,
                    top + row * MOON_CELL,
                    MOON_CELL,
                    MOON_CELL,
                ),
                rgba(color, night * (DARK_SIDE_ALPHA if cell == "." else 1.0)),
            )


def test_stars_and_moon_are_queued_as_they_were_one_shape_at_a_time() -> None:
    """Working them out for all at once queues the same rectangles, colours."""
    screen = (1280, 720)
    for horizon in (300.0, 400.5, 720.0):
        for day_phase in (0.0, 0.1, 0.8, 0.95):
            if daylight(day_phase) >= 1.0:
                continue
            for moon in (0.0, 0.125, 0.5, 0.75):
                for clock in (0, 77, 12345):
                    new, old = Recorder(), Recorder()
                    draw_stars_and_moon(
                        new,  # type: ignore[arg-type]
                        screen,
                        horizon,
                        day_phase,
                        moon,
                        clock,
                    )
                    plain_stars_and_moon(old, horizon, day_phase, moon, clock)
                    assert new.drawn, (horizon, day_phase)
                    assert len(new.drawn) == len(old.drawn)
                    for (r1, c1), (r2, c2) in zip(
                        new.drawn, old.drawn, strict=True
                    ):
                        assert r1 == pytest.approx(r2, abs=0)
                        assert c1 == pytest.approx(c2, abs=1e-12)


def test_the_night_tint_is_thinned_around_the_moon_only() -> None:
    """A full moon clears most of the tint at its middle and none far off."""
    strength = 140
    tint = np.zeros((9, 9, 4), np.uint8)
    tint[..., 3] = strength
    full = moonlit(tint, (4.0, 4.0, 1.0), 0.5)
    assert full[4, 4, 3] < strength // 4
    assert full[0, 0, 3] == strength
    assert tint[4, 4, 3] == strength
    new = moonlit(tint, (4.0, 4.0, 1.0), 0.0)
    assert full[4, 4, 3] < new[4, 4, 3] < strength


def test_the_moon_has_a_place_at_night_and_none_by_day() -> None:
    """It stands high at midnight and is missing at noon."""
    horizon = 400.0
    assert moon_spot((1280, 720), horizon, 0.5) is None
    spot = moon_spot((1280, 720), horizon, 0.0)
    assert spot is not None
    assert 0 < spot[1] < horizon
