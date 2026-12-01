# Copyright (c) 2026 Schunche
"""Hosted worlds are saved now and then, and a failed save is survived."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from sch5n.client.scenes.play import AUTOSAVE_SECONDS, PlayScene


class _Server:
    """Remembers the saves asked of it."""

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.saved: list[Path] = []

    def save(self, path: Path, owner: str | None = None) -> None:  # ruff: ignore[unused-method-argument]
        """Pretend to save.

        Raises:
            OSError: When told to fail.

        """
        if self.fail:
            msg = "disk full"
            raise OSError(msg)
        self.saved.append(path)


def _scene(server: _Server | None) -> PlayScene:
    scene = object.__new__(PlayScene)
    scene._left = False
    scene._save_failed = False
    scene.world = SimpleNamespace(server_name="Home")  # type: ignore[assignment]
    scene.server = server  # type: ignore[assignment]
    scene.save_path = Path("world.json")
    scene.player_name = "alice"
    return scene


def test_autosave_writes_a_hosted_world() -> None:
    """A hosted world is saved where it was loaded from."""
    server = _Server()
    _scene(server)._autosave()  # ruff: ignore[private-member-access]
    assert server.saved == [Path("world.json")]
    assert AUTOSAVE_SECONDS > 0


def test_autosave_skips_guests_and_survives_a_full_disk() -> None:
    """Guests host nothing, and a failing save does not end the game."""
    _scene(None)._autosave()  # ruff: ignore[private-member-access]
    failing = _scene(_Server(fail=True))
    failing._autosave()  # ruff: ignore[private-member-access]
    assert failing.notice == "Could not save Home: disk full"
