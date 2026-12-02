# Copyright (c) 2026 Schunche
"""The player's achievements across worlds, and Steam's copy of them."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from sch5n.client.steam import Steam, SteamBackend
from sch5n.client.trophies import Trophies

if TYPE_CHECKING:
    from pathlib import Path


class FakeStats:
    """Stands in for Steam, noting achievement calls."""

    def __init__(self) -> None:
        """Start with no calls."""
        self.calls: list[tuple[tuple[str, ...], bool]] = []

    def initialize(self) -> bool:  # ruff: ignore[no-self-use]
        """Connect.

        Returns:
            bool: Always connected.

        """
        return True

    def set_achievements(self, names: list[str], *, unlocked: bool) -> None:
        """Note the call."""
        self.calls.append((tuple(names), unlocked))

    def shutdown(self) -> None:
        """Nothing to close."""


def test_earned_achievements_are_kept_between_starts(tmp_path: Path) -> None:
    """New ones are saved and come back; ones already earned are not new."""
    file = tmp_path / "achievements.json"
    trophies = Trophies(file)
    assert not trophies.started
    assert trophies.add(["first_log", "first_log"]) == ["first_log"]
    assert trophies.add(["first_log"]) == []
    again = Trophies(file)
    assert again.started
    assert again.earned == {"first_log"}


def test_clearing_empties_the_list_for_good(tmp_path: Path) -> None:
    """Cleared, the list stays empty after a restart.

    It still counts as started, so old worlds do not fill it again.
    """
    file = tmp_path / "achievements.json"
    trophies = Trophies(file)
    trophies.add(["first_log", "workbench"])
    assert trophies.clear() == ["first_log", "workbench"]
    again = Trophies(file)
    assert again.started
    assert not again.earned


def test_a_broken_file_starts_an_empty_list(tmp_path: Path) -> None:
    """A damaged file does not stop the game."""
    file = tmp_path / "achievements.json"
    file.write_text("{not json", encoding="utf-8")
    trophies = Trophies(file)
    assert not trophies.earned
    # It is kept, not written over, and worlds are counted again.
    assert (tmp_path / "achievements.json.bad").read_text() == "{not json"
    assert not trophies.started
    trophies.add(["first_log"])
    assert (tmp_path / "achievements.json.bad").read_text() == "{not json"


def test_a_file_of_another_shape_is_kept_too(tmp_path: Path) -> None:
    """Valid JSON that is not a list is set aside, not written over."""
    file = tmp_path / "achievements.json"
    file.write_text('{"a": 1}', encoding="utf-8")
    trophies = Trophies(file)
    assert not trophies.started
    trophies.add(["first_log"])
    assert (tmp_path / "achievements.json.bad").read_text() == '{"a": 1}'
    assert Trophies(file).earned == {"first_log"}


def test_steam_unlocks_and_clears_by_id() -> None:
    """Unlocks and clears reach Steam; nothing is sent for nothing."""
    fake = FakeStats()
    steam = Steam(cast("SteamBackend", fake))
    steam.unlock_achievements(["first_log"])
    steam.clear_achievements(["first_log", "workbench"])
    steam.unlock_achievements([])
    assert fake.calls == [
        (("first_log",), True),
        (("first_log", "workbench"), False),
    ]


def test_without_steam_nothing_happens() -> None:
    """The calls are safe when Steam is off."""
    steam = Steam(None)
    steam.unlock_achievements(["first_log"])
    steam.clear_achievements(["first_log"])
