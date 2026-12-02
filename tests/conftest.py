# Copyright (c) 2026 Schunche
"""Shared fixtures."""

from __future__ import annotations

import logging
import os
import random
import threading
from typing import TYPE_CHECKING, override

import pytest

from sch5n.game.content import (
    BlockRegistry,
    BlocksFile,
    Content,
    ItemRegistry,
    ItemsFile,
)
from sch5n.i18n import DEFAULT_LANGUAGE, set_language, set_touch
from sch5n.log import logger
from sch5n.server.server import GUARD_LOGGER
from sch5n.utility import path
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from collections.abc import Iterator


def pytest_configure(config: pytest.Config) -> None:
    """Keep temporary test files inside the game folder, under `dev`.

    This only moves pytest's own temporary root, so two runs at once (or
    `pytest-xdist` workers) each get a numbered folder of their own
    instead of clearing each other's.
    """
    del config
    root = path.GAME_DIR / "dev" / "tmp"
    root.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("PYTEST_DEBUG_TEMPROOT", str(root))


@pytest.fixture(autouse=True)  # ruff: ignore[pytest-fixture-autouse]
def _english() -> Iterator[None]:
    """Put the language back to English after every test."""
    yield
    set_language(DEFAULT_LANGUAGE)


@pytest.fixture(autouse=True, scope="module")  # ruff: ignore[pytest-fixture-autouse]
def _mouse_wording() -> Iterator[None]:
    """Word texts for the mouse again after a module whose app had touch."""
    yield
    set_touch(on=False)


@pytest.fixture(autouse=True)  # ruff: ignore[pytest-fixture-autouse]
def _no_logging_setup(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep the entry points from configuring logging for the whole run.

    `init` would hang a console handler on pytest's captured stderr of
    that one test, and its listener thread would keep writing to the
    closed stream afterwards ("I/O operation on closed file").  The
    handlers of the root logger must be the same after every test.
    """
    monkeypatch.setattr(logger._STATE, "initialized", False)  # ruff: ignore[private-member-access]
    monkeypatch.setattr(logger, "_configure", lambda *_a, **_k: None)
    root = logging.getLogger()
    before = list(root.handlers)
    yield
    leaked = [h for h in root.handlers if h not in before]
    for handler in leaked:
        root.removeHandler(handler)
    assert not leaked, f"a test left logging handlers behind: {leaked}"


class _Collect(logging.Handler):
    """Keeps the records it is given."""

    def __init__(self, level: int) -> None:
        super().__init__(level)
        self.records: list[logging.LogRecord] = []

    @override
    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


@pytest.fixture(autouse=True)  # ruff: ignore[pytest-fixture-autouse]
def _no_hidden_server_failures(
    request: pytest.FixtureRequest,
) -> Iterator[None]:
    """Fail a test during which the server dropped a client for a bug.

    The server keeps going when one client's message or input raises: it
    logs the error and kicks that client. A test that does not expect this
    (`pytest.mark.guard_errors`) would otherwise see only a client that
    left, and a real bug would pass as a quiet disconnect.
    """
    handler = _Collect(level=logging.ERROR)
    seen = handler.records
    guard = logging.getLogger(GUARD_LOGGER.name)
    guard.addHandler(handler)
    try:
        yield
    finally:
        guard.removeHandler(handler)
    if seen and request.node.get_closest_marker("guard_errors") is None:
        lines = [record.getMessage() for record in seen]
        pytest.fail(f"the server guard dropped a client: {lines}")


@pytest.fixture(autouse=True, scope="module")  # ruff: ignore[pytest-fixture-autouse]
def _no_stray_threads() -> Iterator[None]:
    """Fail a module that leaves a thread behind that keeps Python alive.

    Such a thread would keep the test run from exiting (and, say, log to a
    closed stream) after the last test. Threads get a moment to wind down.
    """
    before = set(threading.enumerate())
    yield
    strays = [
        t
        for t in threading.enumerate()
        if t not in before
        and not t.daemon
        and t is not threading.main_thread()
    ]
    for thread in strays:
        thread.join(timeout=5)
    alive = [t.name for t in strays if t.is_alive()]
    assert not alive, f"threads still running after the module: {alive}"


@pytest.fixture(autouse=True)  # ruff: ignore[pytest-fixture-autouse]
def _seeded_random() -> None:
    """Start every test with the same state of the `random` module.

    Creatures hop and rest by it, so without this a test would depend on
    how many tests ran before it.
    """
    random.seed(0)


@pytest.fixture(scope="session")
def content() -> Content:
    """Load the real game data.

    Returns:
        Content: Blocks, items and rules from `data`.

    """
    return Content.load(path.DATA_DIR)


@pytest.fixture
def blocks() -> BlockRegistry:
    """Register a tiny block set.

    Returns:
        BlockRegistry: Solid stone, a non solid log and a leaf turning
            into a log.

    """
    return BlockRegistry(
        BlocksFile.model_validate({
            "default_durability": 100,
            "blocks": {
                "stone": {
                    "textures": ["s"],
                    "solid": True,
                    "tool": "pickaxe",
                    "drop": "rock",
                },
                "log": {
                    "textures": ["l"],
                    "durability": 60,
                    "tool": "axe",
                    "aliases": ["oldLog"],
                },
                "leaf": {
                    "textures": ["f"],
                    "tool": "axe",
                    "transform_to": "log",
                    "particle": "leaf",
                },
            },
        })
    )


@pytest.fixture
def items(blocks: BlockRegistry) -> ItemRegistry:
    """Register items for the tiny block set.

    Returns:
        ItemRegistry: A pickaxe, an axe and two stackables.

    """
    return ItemRegistry(
        ItemsFile.model_validate({
            "items": {
                "pick": {
                    "name": "Pick",
                    "icon": "p",
                    "max_stack": 1,
                    "use_time": 2,
                    "tool_power": {"pickaxe": 40},
                },
                "axe": {
                    "name": "Axe",
                    "icon": "a",
                    "max_stack": 1,
                    "tool_power": {"axe": 30},
                },
                "rock": {
                    "name": "Rock",
                    "icon": "r",
                    "max_stack": 10,
                    "places": "stone",
                },
                "stick": {"name": "Stick", "icon": "s", "max_stack": 10},
            }
        }),
        blocks,
    )


@pytest.fixture
def tilemap(blocks: BlockRegistry) -> TileMap:
    """Create an empty map.

    Returns:
        TileMap: A map using the tiny block set.

    """
    return TileMap(blocks)


def floor(tilemap: TileMap, y: int, x0: int = -20, x1: int = 20) -> None:
    """Fill a row with stone."""
    stone = tilemap.blocks.id_of("stone")
    for x in range(x0, x1):
        tilemap.set(x, y, stone)
