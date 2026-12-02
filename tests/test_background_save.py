# Copyright (c) 2026 Schunche
"""Autosaves are written away from the game's thread, and lose nothing."""

from __future__ import annotations

import errno
import logging
import threading
import time
from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.game.content import AIR
from sch5n.game.inventory import Inventory, ItemStack
from sch5n.game.mobs import PetState
from sch5n.game.session import GameSetup
from sch5n.game.smelting import Furnace
from sch5n.server.server import Server
from sch5n.utility import files
from sch5n.utility.files import temporary_files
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
    assert not temporary_files(path)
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


def furnished_server(content: Content) -> Server:
    """Start a server with a chest, a sign, a furnace, a pet and a player.

    Returns:
        Server: The server; its blocks are placed on the first chunk.

    """
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, 3)
    tilemap.ensure_area(-CHUNK_SIZE, -CHUNK_SIZE, CHUNK_SIZE, CHUNK_SIZE)
    tilemap.set(1, 1, content.blocks.id_of("chest"))
    tilemap.set(2, 1, content.blocks.id_of("sign"))
    tilemap.set(3, 1, content.blocks.id_of("furnace"))
    tilemap.set_wall(4, 1, 1)
    chest = Inventory(27)
    chest.add(ItemStack(content.items["dirt_block"], 5))
    player = Inventory(content.game.inventory.size)
    player.add(ItemStack(content.items["dirt_block"], 7))
    return Server(
        content,
        tilemap,
        SETUP,
        name="Furnished",
        inventories={"Ann": player},
        chests={(1, 1): chest},
        clock=100,
        boss_counts={"worm": 2},
        pets=[PetState(5.0, 5.0, 8)],
        signs={(2, 1): "hello"},
        furnaces={(3, 1): Furnace(burning=50, progress=5, total=10)},
    )


def test_a_snapshot_shares_nothing_with_the_game_that_goes_on(
    tmp_path: Path, content: Content
) -> None:
    """Whatever the game changes after the snapshot stays out of the file."""
    server = furnished_server(content)
    game = server.game
    # Two looks at the world before any chunk was packed: both hold copies
    # of the arrays, and the second one stands for the world as it is.
    snapshot = server._snapshot_world(None)  # ruff: ignore[private-member-access]
    before = world_path(tmp_path, "Before")
    server._snapshot_world(None).write(before)  # ruff: ignore[private-member-access]
    # Everything the file holds is changed, in place where the game does.
    tilemap = game.tilemap
    tilemap.set(1, 3, content.blocks.id_of("stone"), 3)
    tilemap.set(-40, -40, content.blocks.id_of("stone"))
    tilemap.set_wall(4, 2, 1)
    tilemap.chunks[0, 0].variants[:] += 1
    tilemap.chunks[0, 0].blocks[0, 0] = content.blocks.id_of("stone")
    tilemap.chunks[0, 0].revision += 1
    game.chests[1, 1].add(ItemStack(content.items["dirt_block"], 9))
    game.signs[2, 1] = "changed"
    game.time_offset += 500
    game.boss_counts["worm"] += 3
    game.furnaces[3, 1].burning = 1
    game.rally = (9, 9)
    for mob in game.mobs.values():
        mob.health = 1
    for inventory in game.inventories().values():
        inventory.add(ItemStack(content.items["dirt_block"], 11))
        inventory.selected = 2
        inventory.vitals.health = 1
    after = world_path(tmp_path, "After")
    snapshot.write(after)
    # Byte for byte the world as it was, with its name aside.
    assert after.read_bytes() == before.read_bytes()
    server.close()


def test_the_last_state_is_always_the_one_that_ends_up_written(
    tmp_path: Path, content: Content
) -> None:
    """However saves overlap, the file ends as the newest state asked for."""
    server = terrain_server(content)
    path = world_path(tmp_path, "Slow")
    stone = content.blocks.id_of("stone")
    tilemap = server.game.tilemap
    for round_ in range(60):
        tilemap.set(round_ % 20, 5, stone, round_ % 4)
        tilemap.set(round_ % 20, 6, AIR)
        server.save_in_background(path)
        if round_ % 7 == 0:
            time.sleep(0.003)
    server.saver.wait()
    assert not server.saver.busy
    assert same_chunks(load_world(path, content).tilemap, tilemap)
    server.close()


def test_two_servers_in_one_process_save_their_own_worlds(
    tmp_path: Path, content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each server has a saver of its own, so one slow disk holds up none."""
    disk = SlowDisk(monkeypatch)
    first = terrain_server(content)
    second = terrain_server(content)
    one, two = world_path(tmp_path, "One"), world_path(tmp_path, "Two")
    stone = content.blocks.id_of("stone")
    first.save_in_background(one)
    assert disk.started.wait(WAIT)
    second.game.tilemap.set(1, 1, stone)
    second.save_in_background(two)
    assert first.saver is not second.saver
    disk.gate.set()
    first.saver.wait()
    second.saver.wait()
    assert load_world(one, content).tilemap.get(1, 1) != stone
    assert load_world(two, content).tilemap.get(1, 1) == stone
    first.close()
    second.close()


def test_a_save_refused_for_permission_keeps_both_old_files(
    tmp_path: Path, content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A refused replace is told, leaves the file and its backup whole."""
    server = terrain_server(content)
    path = world_path(tmp_path, "Slow")
    stone = content.blocks.id_of("stone")
    server.save(path)
    server.game.tilemap.set(1, 1, stone)
    server.save(path)
    backup = path.with_name(path.name + ".bak")
    old, older = path.read_bytes(), backup.read_bytes()
    server.game.tilemap.set(1, 2, stone)

    def refuse(*_: object) -> None:
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(files, "_replace", refuse)
    # A closing save raises to its caller, which tells the player.
    with pytest.raises(PermissionError):
        server.save(path)
    assert path.read_bytes() == old
    assert backup.read_bytes() in {old, older}
    assert not temporary_files(path)
    monkeypatch.undo()
    # Nothing marked the failed state as saved: the next save has it.
    server.save(path)
    assert load_world(path, content).tilemap.get(1, 2) == stone
    server.close()


def test_the_saver_is_not_stuck_by_a_job_that_raises_something_odd() -> None:
    """A job that dies of anything at all still lets `wait` return."""
    saver = BackgroundSaver()

    def odd() -> None:
        raise GeneratorExit

    saver.submit(odd)
    saver.wait()
    assert not saver.busy
    assert saver.failing
    ran: list[str] = []
    saver.submit(lambda: ran.append("next"))
    saver.wait()
    assert ran == ["next"]


def test_discarding_drops_the_queued_save_and_waits_for_the_running_one() -> (
    None
):
    """Leaving without saving leaves no writer behind on the file."""
    saver = BackgroundSaver()
    release = threading.Event()
    ran: list[str] = []

    def first() -> None:
        release.wait(WAIT)
        ran.append("first")

    saver.submit(first)
    saver.submit(lambda: ran.append("queued"))
    done = threading.Thread(target=saver.discard)
    done.start()
    done.join(0.2)
    assert done.is_alive()
    release.set()
    done.join(WAIT)
    assert not done.is_alive()
    assert ran == ["first"]
    assert not saver.busy


def test_a_full_disk_is_logged_in_a_line_not_a_traceback(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The player can fix a full disk; only a surprise gets a traceback."""
    saver = BackgroundSaver()

    def full() -> None:
        raise OSError(errno.ENOSPC, "No space left on device", "w.json")

    def bug() -> None:
        msg = "odd"
        raise KeyError(msg)

    with caplog.at_level(logging.ERROR, logger="sch5n"):
        saver.submit(full)
        saver.wait()
        assert "No space left on device" in caplog.text
        assert not any(record.exc_info for record in caplog.records)
        saver.submit(bug)
        saver.wait()
    assert any(record.exc_info for record in caplog.records)
