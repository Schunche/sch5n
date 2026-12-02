# Copyright (c) 2026 Schunche
"""Autosaves are written away from the game's thread, and lose nothing."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.game.content import AIR
from sch5n.game.session import GameSetup
from sch5n.server.server import Server
from sch5n.utility import files
from sch5n.world.save import load_world, world_path
from sch5n.world.saver import BackgroundSaver
from sch5n.world.terrain import Terrain
from sch5n.world.tilemap import CHUNK_SIZE, TileMap

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content

SETUP = GameSetup(seed=3, spawn=(0.0, 0.0))
WAIT = 20.0
"""Seconds before a test gives up waiting for a thread that should finish."""
TICKS = 40
"""Ticks the game runs while a save is held up."""
WRITES = 2
"""Files written when a save runs and the one after it."""
"""Ticks the game runs while a save is held up."""


class SlowDisk:
    """A disk that takes as long as the test says to write a file."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Hold every write until `gate` opens."""
        self.gate = threading.Event()
        self.started = threading.Event()
        self.writes = 0
        original = files.write_atomic

        def slow(*args: object, **kwargs: object) -> None:
            self.started.set()
            assert self.gate.wait(WAIT)
            self.writes += 1
            original(*args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr("sch5n.world.save.write_atomic", slow)


def terrain_server(content: Content) -> Server:
    """Start a server on a few chunks of generated terrain.

    Returns:
        Server: The server.

    """
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, 3)
    tilemap.ensure_area(-CHUNK_SIZE, -CHUNK_SIZE, CHUNK_SIZE, CHUNK_SIZE)
    return Server(content, tilemap, SETUP, name="Slow")


def same_chunks(first: TileMap, second: TileMap) -> bool:
    """Tell whether two maps hold the same blocks, variants and walls.

    Returns:
        bool: True when they match.

    """
    if first.chunks.keys() != second.chunks.keys():
        return False
    return all(
        np.array_equal(chunk.blocks, second.chunks[key].blocks)
        and np.array_equal(chunk.variants, second.chunks[key].variants)
        and np.array_equal(chunk.walls, second.chunks[key].walls)
        for key, chunk in first.chunks.items()
    )


def test_a_slow_disk_does_not_hold_up_the_ticks(
    tmp_path: Path, content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The game goes on while the world file is still being written."""
    disk = SlowDisk(monkeypatch)
    server = terrain_server(content)
    path = world_path(tmp_path, "Slow")
    server.save_in_background(path)
    assert disk.started.wait(WAIT)
    for _ in range(TICKS):
        server.step()
    # The write has not finished, yet the game ran on.
    assert server.saver.busy
    assert not path.exists()
    disk.gate.set()
    server.saver.wait()
    assert path.exists()
    server.close()


def test_the_closing_save_waits_and_writes_the_latest_state(
    tmp_path: Path, content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A save in flight is finished first, then the world as it is is saved."""
    disk = SlowDisk(monkeypatch)
    server = terrain_server(content)
    path = world_path(tmp_path, "Slow")
    stone = content.blocks.id_of("stone")
    server.save_in_background(path)
    assert disk.started.wait(WAIT)
    # Changed after the snapshot: only the next save can have it.
    server.game.tilemap.set(1, 1, stone)
    closing = threading.Thread(target=server.save, args=(path,))
    closing.start()
    closing.join(0.2)
    assert closing.is_alive()
    disk.gate.set()
    closing.join(WAIT)
    assert not closing.is_alive()
    assert disk.writes == WRITES
    assert load_world(path, content).tilemap.get(1, 1) == stone
    server.close()


def test_what_changed_during_a_save_is_not_lost_to_the_cache(
    tmp_path: Path, content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A chunk edited while its older state is packed is packed again."""
    disk = SlowDisk(monkeypatch)
    server = terrain_server(content)
    tilemap = server.game.tilemap
    path = world_path(tmp_path, "Slow")
    stone = content.blocks.id_of("stone")
    before = tilemap.get(2, 2)
    server.save_in_background(path)
    assert disk.started.wait(WAIT)
    tilemap.set(2, 2, stone if before != stone else AIR)
    disk.gate.set()
    server.saver.wait()
    assert load_world(path, content).tilemap.get(2, 2) == before
    server.save(path)
    saved = load_world(path, content).tilemap
    assert saved.get(2, 2) == tilemap.get(2, 2) != before
    assert same_chunks(saved, tilemap)
    server.close()


def test_saves_asked_for_during_a_save_become_one(
    tmp_path: Path, content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the newest of the saves that wait is written."""
    disk = SlowDisk(monkeypatch)
    server = terrain_server(content)
    path = world_path(tmp_path, "Slow")
    stone = content.blocks.id_of("stone")
    server.save_in_background(path)
    assert disk.started.wait(WAIT)
    for x in range(3):
        server.game.tilemap.set(x, 1, stone)
        server.save_in_background(path)
    disk.gate.set()
    server.saver.wait()
    assert disk.writes == WRITES
    assert all(
        load_world(path, content).tilemap.get(x, 1) == stone for x in range(3)
    )
    server.close()


def test_a_crash_while_saving_leaves_the_old_file(
    tmp_path: Path, content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A save that dies before the file is replaced changes nothing."""
    server = terrain_server(content)
    path = world_path(tmp_path, "Slow")
    server.save(path)
    before = path.read_bytes()
    stone = content.blocks.id_of("stone")
    server.game.tilemap.set(1, 1, stone)

    def die(*_: object) -> None:
        msg = "power cut"
        raise OSError(msg)

    monkeypatch.setattr(files, "_replace", die)
    server.save_in_background(path)
    server.saver.wait()
    assert path.read_bytes() == before
    assert not path.with_name(path.name + ".tmp").exists()
    error = server.saver.take_error()
    assert error is not None
    assert "power cut" in str(error)
    assert server.saver.take_error() is None
    monkeypatch.undo()
    # The world is still in memory, and the next save works.
    server.save(path)
    assert load_world(path, content).tilemap.get(1, 1) == stone
    server.close()


def test_a_world_saved_in_the_background_loads_as_it_was(
    tmp_path: Path, content: Content
) -> None:
    """The file of a background save holds the same world as a plain one."""
    server = terrain_server(content)
    stone = content.blocks.id_of("stone")
    for x in range(-40, 40, 7):
        server.game.tilemap.set(x, 3, stone, 2)
    background = world_path(tmp_path, "Background")
    plain = world_path(tmp_path, "Plain")
    server.save_in_background(background)
    server.saver.wait()
    server.save(plain)
    # The very file a save that waited for the disk makes.
    assert background.read_bytes() == plain.read_bytes()
    loaded = load_world(background, content)
    assert same_chunks(loaded.tilemap, server.game.tilemap)
    assert loaded.tilemap.generated == server.game.tilemap.generated
    server.close()


def test_the_saver_keeps_one_failure_for_the_game_to_tell() -> None:
    """A failing job is logged and kept once; a working one clears it."""
    saver = BackgroundSaver()
    ran: list[str] = []

    def bad() -> None:
        msg = "no"
        raise OSError(msg)

    def good() -> None:
        ran.append("good")

    saver.submit(bad)
    saver.wait()
    assert saver.failing
    assert isinstance(saver.take_error(), OSError)
    saver.submit(good)
    saver.wait()
    assert not saver.failing
    assert saver.take_error() is None
    assert ran == ["good"]
    assert not saver.busy


def test_running_here_raises_and_drops_the_save_that_waits() -> None:
    """`run_now` is the newest, and its failure is the caller's."""
    saver = BackgroundSaver()
    release = threading.Event()
    ran: list[str] = []

    def first() -> None:
        release.wait(WAIT)
        ran.append("first")

    saver.submit(first)
    saver.submit(lambda: ran.append("waiting"))

    def now() -> None:
        ran.append("now")

    done = threading.Thread(target=saver.run_now, args=(now,))
    done.start()
    release.set()
    done.join(WAIT)
    saver.wait()
    assert ran == ["first", "now"]

    def bad() -> None:
        msg = "no"
        raise OSError(msg)

    with pytest.raises(OSError, match="no"):
        saver.run_now(bad)
    assert not saver.busy

    def later() -> None:
        ran.append("after")

    saver.submit(later)
    saver.wait()
    assert ran[-1] == "after"
