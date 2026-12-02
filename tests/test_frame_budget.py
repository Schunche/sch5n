# Copyright (c) 2026 Schunche
"""What a frame and a stretch of new land may cost, in counts and CPU time.

Counting draw calls and batch rows is exact on any computer, so those
budgets sit only a little over what a frame uses now. The time budgets are
CPU time of the process (not the clock, so a busy computer does not fail
them) and several times what a slow computer needs: they catch a step that
turns from milliseconds into seconds, not a slightly slower day.
"""

from __future__ import annotations

import statistics
import time
from typing import TYPE_CHECKING

import glfw
import moderngl
import numpy as np
import pytest

from sch5n.client.app import App, Options
from sch5n.client.render.batch import SpriteBatch
from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import WindowError
from sch5n.world.save import World
from sch5n.world.terrain import Terrain
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.game.content import Content

TILE = 32
ORE_SHARE = 0.04
SETTLE = 40
"""Ticks that let the player land and the scene settle."""
FRAMES = 40
MAX_FLUSHES = 30
"""Batches sent in a frame; a frame of these scenes sends about 11 to 17."""
MAX_GL_DRAWS = 45
"""Draw calls in a frame, of any kind; these scenes make about 13 to 20."""
MAX_ROWS = {"plains": 5000, "cave": 10000, "deep": 5000, "night": 5000}
"""Rows (sprites and shapes) in a frame's batches; about 2400 in each."""
DEEP = 520
"""Rows between the sky and the passage of the `deep` scene."""
FRAME_BUDGET = 0.06
"""CPU seconds a tick and a frame may take, at best of the median of the
frames: about 0.005 on a quiet computer."""
BLOCK_CHUNKS = 9
FIRST_BLOCK_BUDGET = 4.0
"""CPU seconds the first nine chunks of unseen land may take: about 0.6."""
LATER_BLOCK_BUDGET = 1.2
"""CPU seconds nine more chunks beside them may take, on average: about
0.13."""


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


def plains(app: App) -> tuple[TileMap, int]:
    """Make flat grass with a few trees, in the daylight.

    Returns:
        tuple[TileMap, int]: The land and the row the player starts on.

    """
    blocks = app.content.blocks
    tilemap = TileMap(blocks)
    grass, dirt, stone = (blocks.id_of(n) for n in ("grass", "dirt", "stone"))
    log, leaf = blocks.id_of("oak_log"), blocks.id_of("oak_log_leaf")
    for x in range(-80, 81):
        tilemap.set(x, 0, grass)
        for y in range(1, 6):
            tilemap.set(x, y, dirt)
        for y in range(6, 30):
            tilemap.set(x, y, stone)
    for x in range(-70, 70, 15):
        for y in range(1, 6):
            tilemap.set(x, -y, log)
        for dx in range(-2, 3):
            for dy in range(-2, 1):
                tilemap.set(x + dx, -6 + dy, leaf)
    return tilemap, -2


def cave(app: App, depth: int = 40) -> tuple[TileMap, int]:
    """Make a torch-lit passage in stone, with ore and a back wall.

    Args:
        app: The application.
        depth: Rows between the grass and the top of the passage.

    Returns:
        tuple[TileMap, int]: The land and the row the player starts on.

    """
    blocks = app.content.blocks
    tilemap = TileMap(blocks)
    rng = np.random.default_rng(5)
    stone, iron = blocks.id_of("stone"), blocks.id_of("iron")
    torch = blocks.id_of("torch")
    wall = blocks.wall_id_of("stone_backwall")
    for x in range(-60, 61):
        tilemap.set(x, 0, blocks.id_of("grass"))
        for y in range(1, depth + 40):
            tilemap.set(x, y, iron if rng.random() < ORE_SHARE else stone)
    for x in range(-55, 56):
        for y in range(depth, depth + 8):
            tilemap.set(x, y, 0)
            tilemap.set_wall(x, y, wall)
        if x % 9 == 0:
            tilemap.set(x, depth + 2, torch)
    return tilemap, depth + 4


def night_plains(app: App) -> tuple[TileMap, int]:
    """Make the plains with a row of torches along the ground.

    Returns:
        tuple[TileMap, int]: The land and the row the player starts on.

    """
    tilemap, row = plains(app)
    torch = app.content.blocks.id_of("torch")
    for x in range(-60, 60, 4):
        tilemap.set(x, -1, torch)
    return tilemap, row


class Counts:
    """Draw calls and batch rows noted while frames are drawn."""

    def __init__(self) -> None:
        """Start from nothing."""
        self.flushes = 0
        self.rows = 0
        self.draws = 0


@pytest.fixture
def counts(monkeypatch: pytest.MonkeyPatch) -> Counts:
    """Count what the batch and the vertex arrays draw.

    Returns:
        Counts: The totals, which only grow.

    """
    noted = Counts()
    flush = SpriteBatch.flush
    render = moderngl.VertexArray.render

    def counting_flush(self: SpriteBatch) -> None:
        if self._count:
            noted.flushes += 1
            noted.rows += self._count
        flush(self)

    def counting_render(
        self: moderngl.VertexArray, *args: int, **named: int
    ) -> None:
        noted.draws += 1
        render(self, *args, **named)

    monkeypatch.setattr(SpriteBatch, "flush", counting_flush)
    monkeypatch.setattr(moderngl.VertexArray, "render", counting_render)
    return noted


def measure(
    app: App,
    made: tuple[TileMap, int],
    noted: Counts,
    *,
    time_of_day: float = 0.5,
) -> tuple[float, int, int, int]:
    """Play a scene and draw frames of it.

    Returns:
        tuple[float, int, int, int]: The median CPU seconds of a tick plus a
        frame, and the flushes, rows and draw calls of one frame on average.

    """
    tilemap, row = made
    play = PlayScene.singleplayer(app, World("budget", tilemap, {}), None)
    assert play.server is not None
    for _ in range(3):
        play.tick()
    game = play.server.game
    game.set_time(time_of_day)
    body = game.player.body
    body.x, body.y, body.vy = 0.0, row * TILE, 0.0
    game.player.reset_fall()
    for _ in range(SETTLE):
        play.tick()
    spent: list[float] = []
    before = (noted.flushes, noted.rows, noted.draws)
    for i in range(FRAMES):
        started = time.thread_time()
        play.tick()
        app.tick_alpha = (i % 4) / 4
        play.update_layout()
        play.render()
        spent.append(time.thread_time() - started)
        app.batch.flush()
        app.window.swap()
    play.leave(save=False)
    play.on_exit()
    return (
        statistics.median(spent),
        (noted.flushes - before[0]) // FRAMES,
        (noted.rows - before[1]) // FRAMES,
        (noted.draws - before[2]) // FRAMES,
    )


@pytest.mark.parametrize("scene", ["plains", "cave", "deep", "night"])
def test_a_frame_sends_a_bounded_number_of_batches_and_rows(
    app: App, counts: Counts, scene: str
) -> None:
    """The drawing of a frame stays near what these scenes need now."""
    made = {
        "plains": plains,
        "cave": cave,
        "deep": lambda a: cave(a, DEEP),
        "night": night_plains,
    }[scene](app)
    cpu, flushes, rows, draws = measure(
        app, made, counts, time_of_day=0.0 if scene == "night" else 0.5
    )
    assert flushes <= MAX_FLUSHES
    assert draws <= MAX_GL_DRAWS
    assert rows <= MAX_ROWS[scene]
    assert cpu < FRAME_BUDGET


def test_new_land_is_made_within_budget(content: Content) -> None:
    """Nine chunks of unseen land, then more beside them, take bounded time."""
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, 21)
    costs: list[float] = []
    for step in range(4):
        # CPU time of this process, so other programs on a busy computer do
        # not count.
        started = time.process_time()
        for cx in range(50 + 3 * step, 53 + 3 * step):
            for cy in (-1, 0, 1):
                tilemap.ensure(cx, cy)
        costs.append(time.process_time() - started)
    assert len(tilemap.generated) == BLOCK_CHUNKS * 4
    assert costs[0] < FIRST_BLOCK_BUDGET
    assert sum(costs[1:]) / 3 < LATER_BLOCK_BUDGET
