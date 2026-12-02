# Copyright (c) 2026 Schunche
"""Memory that must not grow with the distance walked in one session."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import glfw
import moderngl
import pytest

from sch5n.client.app import App, Options
from sch5n.client.window import WindowError
from sch5n.client.world_view import CACHED_CHUNKS, TileRenderer
from sch5n.math.rect import Rect
from sch5n.world.io import terrain_to_json
from sch5n.world.terrain import Terrain
from sch5n.world.tilemap import CHUNK_SIZE, TileMap

if TYPE_CHECKING:
    from collections.abc import Iterator

    import numpy as np

    from sch5n.client.render.batch import SpriteBatch
    from sch5n.game.content import Content
    from sch5n.vendor.json import Json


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


class Recorder:
    """Stands in for a sprite batch and keeps what is queued."""

    def __init__(self) -> None:
        """Start with nothing queued."""
        self.queued: list[np.ndarray] = []
        self.origin = (0.0, 0.0)

    def extend(
        self,
        _texture: object,
        instances: np.ndarray,
        *,
        relative: bool = False,
    ) -> None:
        """Remember a block of instances."""
        del relative
        self.queued.append(instances)


def rows_of(renderer: TileRenderer, tilemap: TileMap, column: int) -> bytes:
    """Draw the chunk column of the world and keep what was queued.

    Returns:
        bytes: Every queued row, one after the other.

    """
    size = renderer.tile_size
    recorder = Recorder()
    span = size * CHUNK_SIZE
    renderer.draw(
        cast("SpriteBatch", recorder),
        tilemap,
        Rect(column * span, 0, span, span),
        breakage=False,
    )
    return b"".join(rows.tobytes() for rows in recorder.queued)


def test_a_long_walk_keeps_only_the_chunks_near_the_player(app: App) -> None:
    """The rows of chunks far behind are dropped, and made again if needed."""
    blocks = app.content.blocks
    stone = blocks.id_of("stone")
    tilemap = TileMap(blocks)
    columns = CACHED_CHUNKS * 2
    for column in range(columns):
        tilemap.set(column * CHUNK_SIZE + 1, 1, stone)
    renderer = TileRenderer(app.assets, app.content.game.tile_size)
    first = rows_of(renderer, tilemap, 0)
    assert first
    for column in range(columns):
        rows_of(renderer, tilemap, column)
        assert len(renderer._cache) <= CACHED_CHUNKS  # ruff: ignore[private-member-access]
    assert (0, 0) not in renderer._cache  # ruff: ignore[private-member-access]
    # Coming back gives the same picture as the first time.
    assert rows_of(renderer, tilemap, 0) == first


def test_the_chunks_on_screen_are_never_dropped(app: App) -> None:
    """A view wider than the cache still keeps all it shows."""
    blocks = app.content.blocks
    tilemap = TileMap(blocks)
    for column in range(CACHED_CHUNKS * 2):
        tilemap.set(column * CHUNK_SIZE, 1, blocks.id_of("stone"))
    renderer = TileRenderer(app.assets, app.content.game.tile_size)
    span = renderer.tile_size * CHUNK_SIZE
    recorder = Recorder()
    view = Rect(0, 0, span * CACHED_CHUNKS * 2, span)
    renderer.draw(cast("SpriteBatch", recorder), tilemap, view, breakage=False)
    assert len(renderer._cache) == CACHED_CHUNKS * 2  # ruff: ignore[private-member-access]


def streamed_world(content: Content) -> TileMap:
    """Make a world of generated land with a few chunks made.

    Returns:
        TileMap: The map, with the chunks beside the spawn.

    """
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, 1)
    for cx in range(2):
        for cy in range(3):
            tilemap.ensure(cx, cy)
    return tilemap


def chunks_of(tilemap: TileMap) -> dict[str, Json]:
    """Encode a world as a save does.

    Returns:
        dict[str, Json]: What is saved for every chunk.

    """
    saved = terrain_to_json(tilemap)
    assert saved is not None
    chunks = saved["chunks"]
    assert isinstance(chunks, dict)
    return chunks


def forget_saves(tilemap: TileMap) -> None:
    """Make every chunk be written again by the next save."""
    for chunk in tilemap.chunks.values():
        chunk.written = None


def test_a_save_only_writes_the_chunks_changed_since_the_last(
    content: Content,
) -> None:
    """Compressing every chunk each time made saving a big world slow."""
    tilemap = streamed_world(content)
    key = next(iter(tilemap.chunks))
    first = chunks_of(tilemap)
    assert len(first) == len(tilemap.chunks)
    again = chunks_of(tilemap)
    assert all(again[name] is first[name] for name in first)
    stone = content.blocks.id_of("stone")
    x, y = key[0] * CHUNK_SIZE + 3, key[1] * CHUNK_SIZE + 5
    tilemap.set(x, y, stone)
    tilemap.set_wall(x + 1, y, content.blocks.wall_id_of("dirt_backwall"))
    after = chunks_of(tilemap)
    name = f"{key[0]};{key[1]}"
    assert after[name] != first[name]
    assert all(after[n] is first[n] for n in first if n != name)
    # What the cache gives is what writing everything again gives.
    forget_saves(tilemap)
    assert chunks_of(tilemap) == after


def test_a_chunk_emptied_and_built_again_is_not_drawn_from_the_old_rows(
    app: App,
) -> None:
    """Placing, breaking and placing elsewhere in a sky chunk shows the new."""
    blocks = app.content.blocks
    stone = blocks.id_of("stone")
    tilemap = TileMap(blocks)
    renderer = TileRenderer(app.assets, app.content.game.tile_size)
    tilemap.set(1, 1, stone)
    first = rows_of(renderer, tilemap, 0)
    assert first
    # The chunk is deleted when it empties; its replacement counts again.
    tilemap.set(1, 1, 0)
    assert not tilemap.chunks
    tilemap.set(5, 7, stone)
    second = rows_of(renderer, tilemap, 0)
    assert second != first
    fresh = rows_of(
        TileRenderer(app.assets, app.content.game.tile_size), tilemap, 0
    )
    assert second == fresh
