# Copyright (c) 2026 Schunche
"""Drawing far from the world's origin looks like drawing next to it.

A 32 bit float holds whole pixels only up to 16.7 million, and no longer
tells fractions of one long before that. The batch takes the camera off
every position in 64 bit, so what the graphics card gets is small.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import glfw
import moderngl
import numpy as np
import pytest

from sch5n.client.app import App, Options
from sch5n.client.breaking import Breaking, chip_rows
from sch5n.client.camera import Camera
from sch5n.client.render.connect import ART
from sch5n.client.render.program import uniform
from sch5n.client.render.scenery import LAYERS, SceneryView
from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import WindowError
from sch5n.game.ambient import Ambience
from sch5n.game.worldmap import Explored
from sch5n.net.protocol import decode_client_message
from sch5n.world.save import World
from sch5n.world.tilemap import CHUNK_SIZE, TileMap

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.game.content import Content

TILE = 32
FAR_COLUMN = 10_000_000
"""Ten million tiles from the origin: 320 million pixels."""
STRONG = 40
"""Colour difference from which a pixel counts as changed."""
BAND = slice(440, 610)
"""Screen rows that show only the ground: no sky, clouds or hills."""
ZOOMS = (1.0, 1.5, 2.3)
MAX_PERIOD = 4096
"""More than the screen pixels of any band's picture (texels times scale)."""
FLOATING = 0.15
"""Share of the air above the ground that holds a block."""
MOST_CHANGED = 300
"""Pixels that may differ; the same noise shows between two near frames."""
MARGIN = 100.0
"""Pixels the view starts left of the tile in the tests of small pieces."""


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


def frame(app: App, column: int, zoom: float) -> np.ndarray:
    """Draw a fixed piece of ground `column` tiles from the origin.

    Returns:
        np.ndarray: RGB pixels, top row first.

    """
    blocks = app.content.blocks
    names = ("stone", "oak_planks", "stone_bricks", "cobblestone", "obsidian")
    rng = np.random.default_rng(1)
    tilemap = TileMap(blocks)
    for x in range(-40, 41):
        for y in range(-4, 12):
            if y >= 0 or rng.random() < FLOATING:
                tilemap.set(
                    x + column, y, blocks.id_of(names[int(rng.integers(0, 5))])
                )
    play = PlayScene.singleplayer(app, World("w", tilemap, {}), None)
    for _ in range(3):
        play.tick()
    assert play.server is not None
    body = play.server.game.player.body
    body.x, body.y, body.vy = column * TILE, -6 * TILE, 0
    for _ in range(40):
        play.tick()
    play.camera.zoom = zoom
    play.camera.center_x = column * TILE + 10
    play.camera.center_y = -2 * TILE
    app.tick_alpha = 1.0
    play.render()
    app.batch.flush()
    _, _, w, h = app.ctx.viewport
    data = app.ctx.screen.read(viewport=(0, 0, w, h), components=4)
    play.leave()
    return np.frombuffer(data, np.uint8).reshape(h, w, 4)[::-1, :, :3]


@pytest.mark.parametrize("zoom", ZOOMS)
@pytest.mark.parametrize("column", [FAR_COLUMN, -FAR_COLUMN])
def test_the_ground_looks_the_same_far_from_the_origin(
    app: App, column: int, zoom: float
) -> None:
    """The same blocks, ten million tiles away, are the same picture."""
    near = frame(app, 100, zoom).astype(int)
    far = frame(app, column, zoom).astype(int)
    changed = np.abs(far - near).max(axis=2)[BAND] > STRONG
    # Before the batch took the camera off in 64 bit, tens of thousands.
    assert changed.sum() < MOST_CHANGED


def test_queued_rects_are_taken_off_in_64_bit(app: App) -> None:
    """A rect at 320 million pixels keeps its fraction relative to the view."""
    batch = app.batch
    offset = (FAR_COLUMN * TILE + 0.3, 17.0)
    batch.begin(app.screen, offset, 1.0)
    batch.shape((offset[0] + 10.25, offset[1] + 3.0, 4.0, 5.0), (1, 1, 1, 1))
    batch.shapes(
        np.array([[offset[0] + 20.5, offset[1] + 1.0, 2.0, 2.0]]),
        (1, 1, 1, 1),
    )
    rows = batch._instances[:2]  # ruff: ignore[private-member-access]
    assert rows[0, 0] == pytest.approx(10.25)
    assert rows[0, 1] == pytest.approx(3.0)
    assert rows[1, 0] == pytest.approx(20.5)
    batch.begin(app.screen)
    assert batch.origin == (0.0, 0.0)


def test_cracks_far_away_sit_on_their_art_pixels(tilemap: TileMap) -> None:
    """The positions of small pieces are exact whatever the distance."""
    spot = (FAR_COLUMN, 2)
    stone = tilemap.blocks.id_of("stone")
    tilemap.set(*spot, stone)
    tilemap.damage[spot] = tilemap.blocks.by_name("stone").durability * 0.05
    breaking = Breaking(TILE)
    for _ in range(20):
        breaking.tick(
            tilemap, [(spot[0] * TILE - 5.0, (spot[1] + 0.5) * TILE)]
        )
    origin = (spot[0] * TILE - MARGIN, 0.0)
    alpha = np.ones((stone + 1, 1, ART, ART), dtype=np.bool_)
    rows = breaking.crack_rows(tilemap, alpha, origin)
    assert len(rows) > 0
    pixel = TILE // ART
    assert (rows[:, 0] >= MARGIN).all()
    assert (rows[:, 0] + rows[:, 2] <= MARGIN + TILE).all()
    assert ((rows[:, 0] % pixel) == 0).all()


def test_chips_far_away_sit_on_their_art_pixels(content: Content) -> None:
    """A crumb ten million tiles out is still whole art pixels."""
    ambience = Ambience(content.game, np.random.default_rng(1))
    stone = content.blocks.id_of("stone")
    spot = (FAR_COLUMN, 2)
    ambience.crumble(spot, stone, 1, TILE, 30)
    uvs = np.zeros((stone + 1, 2, 4), dtype=np.float32)
    uvs[stone, 1] = (0.25, 0.5, 0.375, 0.625)
    origin = (spot[0] * TILE - MARGIN, 0.0)
    rows = chip_rows(ambience.chips, uvs, TILE, origin=origin)
    assert len(rows) > 0
    pixel = TILE // ART
    assert (rows[:, 0] >= MARGIN - 4 * TILE).all()
    assert (rows[:, 0] <= MARGIN + 5 * TILE).all()
    assert ((rows[:, 0] % pixel) == 0).all()


def test_scenery_scroll_is_kept_small_far_from_the_origin(app: App) -> None:
    """A band repeats, so what is sent to the card is one repeat at most."""
    config = app.content.game.scenery
    app.scenery.load(app.assets.textures, config, app.assets.generation)
    view = SceneryView(
        camera=Camera((FAR_COLUMN * TILE + 0.5, 0.0)),
        screen=(1280, 720),
        anchor=0.0,
        ground=0.0,
        weights={"plains": 1.0},
        haze=(184, 226, 246),
        light=1.0,
        visible=1.0,
        underground=(640.0, 2400.0),
    )
    app.scenery.draw(config, view)
    shifts = uniform(app.scenery.program, "u_shift").value
    assert len(shifts) == len(LAYERS)
    for shift in shifts:
        assert 0 <= shift < MAX_PERIOD


def test_maps_and_pings_work_at_the_far_end_of_the_world() -> None:
    """Explored chunks 10 million tiles out survive packing; pings parse."""
    explored = Explored()
    keys = [(FAR_COLUMN // 16, 3), (-FAR_COLUMN // 16, -2)]
    for key in keys:
        explored.chunks[key] = np.ones(
            (CHUNK_SIZE, CHUNK_SIZE), dtype=np.bool_
        )
    again = Explored.unpack(explored.pack())
    assert set(again.chunks) == set(keys)
    for tile in (FAR_COLUMN, -FAR_COLUMN, 1 << 28):
        message = decode_client_message(
            json.dumps({"type": "map_ping", "x": tile, "y": 5}).encode()
        )
        assert message.x == tile  # type: ignore[union-attr]
