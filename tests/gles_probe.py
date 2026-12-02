# Copyright (c) 2026 Schunche
"""Draws a few scenes in one kind of OpenGL and saves what it drew.

Run as `python -m tests.gles_probe KIND FOLDER` with `SCH5N_GL` and
`SCH5N_WINDOW` set; `tests/test_gles_render.py` runs it once for desktop
OpenGL and once for OpenGL ES, in their own processes because a process
has one OpenGL context at a time, and compares the pictures. It writes
`FOLDER/KIND-SCENE.npy` for every scene and prints one line of JSON with
the OpenGL version, the atlas size and the OpenGL errors met.

Exit code 3 means no window of that kind could be opened.
"""

from __future__ import annotations

import itertools
import json
import random
import sys
import tempfile
import unittest.mock
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from sch5n.client import world_view
from sch5n.client.app import App, Options
from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import WindowError
from sch5n.world.save import World
from sch5n.world.terrain import Terrain
from sch5n.world.tilemap import CHUNK_SIZE, TileMap

if TYPE_CHECKING:
    from collections.abc import Callable

NO_WINDOW = 3
FIRST = "day"
"""The first scene, whose frame still has the start's errors."""
CLOCK_STEP = 0.05
"""Seconds the made up clock moves on at every look at it."""
TERRAIN_SEED = 21
VALLEY = 9
"""Half the width of the valley, in tiles."""
VALLEY_DEPTH = 26
TILE = 32
SEED = 7
"""Seeds the random numbers of creatures and clouds."""
SKY_DAY = 0.5
SKY_NIGHT = 0.0
"""Moments of the day, see `Game.set_time`."""
MENU_SECONDS = 12.5
"""A moment of the menu background's animation."""
DEEP = 600
"""Row of the cave: far under the sky."""


def _seeded(
    make: Callable[..., np.random.Generator],
) -> Callable[..., np.random.Generator]:
    """Wrap `default_rng` so that a call without a seed uses `SEED`.

    Returns:
        Callable[..., np.random.Generator]: The wrapper.

    """

    def wrapper(seed: int | None = None) -> np.random.Generator:
        return make(SEED if seed is None else seed)

    return wrapper


class Probe:
    """An app drawing scenes and keeping their pictures."""

    def __init__(self, app: App, kind: str, folder: Path) -> None:
        """Remember where the pictures go."""
        self.app = app
        self.kind = kind
        self.folder = folder
        self.errors: list[str] = []
        """OpenGL errors met while drawing, with the scene."""
        self.blocks = app.content.blocks

    def shot(
        self, play: PlayScene, name: str, y: float, zoom: float = 1.0
    ) -> None:
        """Draw a frame and keep its pixels."""
        app = self.app
        play.camera.zoom = zoom
        play.camera.center_x = 0.0
        play.camera.center_y = y
        app.tick_alpha = 1.0
        play.update_layout()
        play.render()
        app.batch.flush()
        # The window's start leaves an error on ES (moderngl asks for
        # desktop only values); the first frame clears it.
        error = app.ctx.error
        if error != "GL_NO_ERROR" and name != FIRST:
            self.errors.append(f"{name}: {error}")
        _, _, w, h = app.ctx.viewport
        data = app.ctx.screen.read(viewport=(0, 0, w, h), components=4)
        pixels = np.frombuffer(data, np.uint8).reshape(h, w, 4)[::-1, :, :3]
        # Reading the screen back sets an error of its own, even on desktop.
        _ = app.ctx.error
        np.save(self.folder / f"{self.kind}-{name}.npy", pixels)

    def start(
        self, tilemap: TileMap, moment: float, x: float, y: float
    ) -> PlayScene:
        """Begin a game on a map, with the player standing at a place.

        Returns:
            PlayScene: The scene, a little after the start.

        """
        random.seed(SEED)
        np.random.seed(SEED)  # ruff: ignore[numpy-legacy-random]
        # The client rolls its clouds and wind with an unseeded generator, so
        # two runs put the clouds in different places; a fixed one makes the
        # pictures of desktop and ES comparable.
        with unittest.mock.patch.object(
            np.random, "default_rng", _seeded(np.random.default_rng)
        ):
            play = PlayScene.singleplayer(
                self.app, World("w", tilemap, {}), None
            )
            for _ in range(3):
                play.tick()
        assert play.server is not None
        play.server.game.set_time(moment)
        body = play.server.game.player.body
        body.x, body.y, body.vy = x, y, 0.0
        play.server.game.player.reset_fall()
        for _ in range(30):
            play.tick()
        return play

    def land(self) -> tuple[TileMap, int]:
        """Make generated land.

        Returns:
            tuple[TileMap, int]: The land and the row of its ground.

        """
        tilemap = TileMap(self.blocks)
        tilemap.terrain = Terrain(self.blocks, TERRAIN_SEED)
        return tilemap, tilemap.terrain.surface(0)

    def surface(self) -> None:
        """Daylight, then night with its stars, on the ground."""
        tilemap, ground = self.land()
        y = (ground - 3) * TILE
        play = self.start(tilemap, SKY_DAY, 0.0, y)
        self.shot(play, FIRST, y)
        assert play.server is not None
        play.server.game.set_time(SKY_NIGHT)
        for _ in range(5):
            play.tick()
        self.shot(play, "night", y)
        self.shot(play, "night-zoom", y, 2.0)
        play.leave(save=False)

    def valley(self) -> None:
        """Dig a narrow valley open to the sky and look at it from inside."""
        tilemap, ground = self.land()
        for x in range(-VALLEY, VALLEY + 1):
            for y in range(ground - 6, ground + VALLEY_DEPTH):
                tilemap.ensure(x // CHUNK_SIZE, y // CHUNK_SIZE)
                tilemap.set(x, y, 0)
                tilemap.set_wall(x, y, 0)
        floor = (ground + VALLEY_DEPTH - 2) * TILE
        play = self.start(tilemap, SKY_DAY, 0.0, floor)
        self.shot(play, "valley-mid", (ground + 10) * TILE, 0.5)
        self.shot(play, "valley-deep", (ground + 17) * TILE, 0.5)
        self.shot(play, "valley-rim", (ground + 6) * TILE, 0.6)
        play.leave(save=False)

    def cave(self) -> None:
        """Light a passage in ore bearing rock, with veins."""
        blocks = self.blocks
        tilemap = TileMap(blocks)
        stone, iron = blocks.id_of("stone"), blocks.id_of("iron")
        wall = blocks.wall_id_of("stone_backwall")
        for x in range(-30, 31):
            for y in range(DEEP - 14, DEEP + 14):
                tilemap.set(x, y, iron if not (x * 7 + y * 3) % 11 else stone)
        for x in range(-20, 21):
            for y in range(DEEP - 3, DEEP + 4):
                tilemap.set(x, y, 0)
                tilemap.set_wall(x, y, wall)
        tilemap.set(-15, DEEP, blocks.id_of("torch"))
        tilemap.set(8, DEEP - 4, blocks.id_of("gold"))
        play = self.start(tilemap, SKY_DAY, -10.0 * TILE, (DEEP + 2) * TILE)
        self.shot(play, "cave", DEEP * TILE)
        play.leave(save=False)

    def menu(self) -> None:
        """Draw the animated background of the menus, at a set time."""
        app = self.app
        app.clear((0, 0, 0, 255))
        app.background.draw(app.ui.theme.background, MENU_SECONDS)
        _, _, w, h = app.ctx.viewport
        data = app.ctx.screen.read(viewport=(0, 0, w, h), components=4)
        pixels = np.frombuffer(data, np.uint8).reshape(h, w, 4)[::-1, :, :3]
        _ = app.ctx.error
        np.save(self.folder / f"{self.kind}-menu.npy", pixels)


def main(kind: str, folder: Path) -> int:
    """Draw every scene.

    Returns:
        int: The exit code.

    """
    # The clouds, the sky's easing between biomes and the swaying of plants
    # follow the clock: a made up one that ticks the same on every run.
    ticks = itertools.count()
    world_view.time.monotonic = lambda: next(ticks) * CLOCK_STEP  # ruff: ignore[shared-clock-mock]
    user = Path(tempfile.mkdtemp())
    try:
        app = App(
            Options(
                hidden=True,
                seed=0,
                settings_file=user / "settings.json",
                worlds_dir=user / "worlds",
            )
        )
    except WindowError as error:
        sys.stderr.write(f"{error}\n")
        return NO_WINDOW
    probe = Probe(app, kind, folder)
    scenes: list[Callable[[], None]] = [
        probe.surface,
        probe.valley,
        probe.cave,
        probe.menu,
    ]
    for scene in scenes:
        scene()
    report = {
        "version": str(app.ctx.info["GL_VERSION"]),
        "atlas": list(app.assets.atlas.size),
        "errors": probe.errors,
    }
    sys.stdout.write(json.dumps(report) + "\n")
    app.release()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], Path(sys.argv[2])))
