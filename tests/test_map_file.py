# Copyright (c) 2026 Schunche
"""The discovered map and its compressed save file."""

from __future__ import annotations

import json
import zlib
from typing import TYPE_CHECKING

import pytest

from sch5n.client import map as map_module
from sch5n.client.map import Map, get_current_unix_time

if TYPE_CHECKING:
    from pathlib import Path

SIZE = (10, 8)
NOW = 1234

pytestmark = pytest.mark.usefixtures("fixed_clock")


@pytest.fixture
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every tile get the same timestamp."""
    monkeypatch.setattr(map_module, "get_current_unix_time", lambda: NOW)


def test_the_clock_gives_whole_seconds() -> None:
    """The real timestamp is an int."""
    assert isinstance(get_current_unix_time(), int)


@pytest.mark.parametrize("size", [(0, 5), (5, 0), (-1, 3)])
def test_size_must_be_positive(size: tuple[int, int]) -> None:
    """A map without room is refused."""
    with pytest.raises(ValueError, match="positive"):
        Map(size)


def test_bounds_and_tiles() -> None:
    """Tiles are kept inside the bounds, and can be queried and cleared."""
    found = Map(SIZE)
    assert found.isinbound((0, 0))
    assert found.isinbound((9, 7))
    assert not found.isinbound((10, 0))
    assert not found.isinbound((0, -1))
    found.set((1, 2), (1, 2, 3), 5, check_bounds=True)
    assert found.get((1, 2)) == ((1, 2, 3), 5, NOW)
    assert found.get((3, 3)) is None
    found.set((99, 99), (0, 0, 0), 1, check_bounds=True)
    assert found.get((99, 99)) is None
    found.set((99, 99), (0, 0, 0), 1, check_bounds=False)
    assert found.get((99, 99)) is not None
    found.empty((1, 2))
    # Forgetting twice is fine.
    found.empty((1, 2))
    assert found.get((1, 2)) is None
    found.clear()
    assert found.get((99, 99)) is None


def test_revealed_needs_light() -> None:
    """A tile seen in the dark is not revealed."""
    found = Map(SIZE)
    found.set((0, 0), (1, 1, 1), 0, check_bounds=True)
    found.set((1, 0), (1, 1, 1), 3, check_bounds=True)
    assert not found.is_revealed((0, 0))
    assert found.is_revealed((1, 0))
    assert not found.is_revealed((2, 0))


def test_save_and_load_round_trip(tmp_path: Path) -> None:
    """A saved map comes back the same, even when made in missing folders."""
    found = Map(SIZE)
    found.set((1, 2), (10, 20, 30), 4, check_bounds=True)
    file = tmp_path / "deep" / "map.bin"
    found.save(file)
    other = Map((1, 1))
    other.load(file)
    assert other.get((1, 2)) == ((10, 20, 30), 4, NOW)
    assert other.isinbound((9, 7))


def test_loading_a_missing_file_uses_the_backup(tmp_path: Path) -> None:
    """With no file, the backup is read; without a backup nothing changes."""
    found = Map(SIZE)
    found.set((0, 0), (1, 1, 1), 1, check_bounds=True)
    backup = tmp_path / "backup.bin"
    found.save(backup)
    other = Map((2, 2))
    other.load(tmp_path / "missing.bin")
    assert other.get((0, 0)) is None
    other.load(tmp_path / "missing.bin", backup)
    assert other.get((0, 0)) is not None


@pytest.mark.parametrize(
    "content",
    [
        b"not zlib",
        zlib.compress(b"not json"),
        zlib.compress(b"[1, 2]"),
        zlib.compress(json.dumps({"size": [1, 1]}).encode()),
        zlib.compress(json.dumps({"size": [0, 1], "data": {}}).encode()),
        zlib.compress(
            json.dumps({"size": [2, 2], "data": {"1;1": 5}}).encode()
        ),
    ],
)
def test_a_corrupt_file_is_deleted(tmp_path: Path, content: bytes) -> None:
    """Bad files leave the map as it was and are removed."""
    file = tmp_path / "map.bin"
    file.write_bytes(content)
    found = Map(SIZE)
    found.set((0, 0), (1, 1, 1), 1, check_bounds=True)
    found.load(file)
    assert not file.exists()
    assert found.get((0, 0)) is not None
