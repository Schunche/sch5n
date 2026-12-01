# Copyright (c) 2026 Schunche
"""Files the game keeps: writes that survive crashes, and bad files."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from sch5n.game.config import (
    MAX_FPS_LIMIT,
    MAX_NAME_LENGTH,
    MAX_WINDOW_SIZE,
    MIN_WINDOW_SIZE,
    Settings,
)
from sch5n.game.content import load_settings, save_settings
from sch5n.i18n import load_catalog, set_language, translate_line
from sch5n.utility.files import (
    BACKUP_SUFFIX,
    MAX_DAMAGED_COPIES,
    set_aside,
    write_atomic,
)
from sch5n.utility.path import DATA_DIR

if TYPE_CHECKING:
    from collections.abc import Iterator

LONG = 10**6


@pytest.fixture
def english() -> Iterator[None]:
    """Use English text, and leave it so.

    Yields:
        None: Once the language is set.

    """
    set_language("en")
    yield
    set_language("en")


def test_a_write_replaces_the_file_whole(tmp_path: Path) -> None:
    """The new content arrives complete and no temporary file stays."""
    file = tmp_path / "deep" / "a.json"
    write_atomic(file, "one")
    write_atomic(file, b"two")
    assert file.read_text() == "two"
    assert [p.name for p in file.parent.iterdir()] == ["a.json"]


def test_a_failed_write_keeps_the_old_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A write that dies at the last step leaves the old file, no litter."""
    file = tmp_path / "a.json"
    write_atomic(file, "old")

    def full(_self: Path, _target: Path) -> Path:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "replace", full)
    with pytest.raises(OSError, match="No space"):
        write_atomic(file, "new")
    monkeypatch.undo()
    assert file.read_text() == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["a.json"]


def test_a_backup_holds_what_the_last_save_replaced(tmp_path: Path) -> None:
    """With `backup`, the file before the latest write stays beside it."""
    file = tmp_path / "w.json"
    write_atomic(file, "first", backup=True)
    assert not (tmp_path / f"w.json{BACKUP_SUFFIX}").exists()
    write_atomic(file, "second", backup=True)
    write_atomic(file, "third", backup=True)
    assert (tmp_path / f"w.json{BACKUP_SUFFIX}").read_text() == "second"
    assert file.read_text() == "third"


def test_unreadable_files_are_set_aside_a_few_at_a_time(
    tmp_path: Path,
) -> None:
    """The file is moved, never lost; only the newest copies are kept."""
    file = tmp_path / "s.json"
    for number in range(MAX_DAMAGED_COPIES + 3):
        file.write_text(str(number))
        assert set_aside(file) is not None
        assert not file.exists()
    kept = sorted(tmp_path.glob("s.json.bad*"))
    assert len(kept) == MAX_DAMAGED_COPIES
    assert set_aside(file) is None


def test_settings_that_are_out_of_range_go_to_the_nearest(
    tmp_path: Path,
) -> None:
    """Hand edited sizes and limits are clamped, names are cleaned."""
    file = tmp_path / "settings.json"
    file.write_text(
        json.dumps({
            "window_width": -5,
            "window_height": LONG * LONG,
            "fps_limit": -1,
            "fullscreen_width": LONG,
            "player_name": "  a\n\x00b‍  " + "c" * 100,
            "last_server": "h" * LONG,
        })
    )
    problems: list[str] = []
    settings = load_settings(DATA_DIR, file, problems)
    assert settings.window_width == MIN_WINDOW_SIZE
    assert settings.window_height == MAX_WINDOW_SIZE
    assert settings.fps_limit == 0
    assert settings.fullscreen_width == MAX_WINDOW_SIZE
    assert settings.player_name.startswith("a b")
    assert len(settings.player_name) <= MAX_NAME_LENGTH
    assert len(settings.last_server) < LONG
    assert not problems
    assert Settings(fps_limit=LONG).fps_limit == MAX_FPS_LIMIT


def test_a_blank_name_becomes_the_default() -> None:
    """A name of spaces and invisible characters is no name."""
    assert Settings(player_name=" \u200b ").player_name == "Player"
    assert Settings(player_name="😀 Ann").player_name == "😀 Ann"


@pytest.mark.parametrize(
    "text", ["", "{", '{"vsync": tru', "\x00\x00", "[]", "null", "5"]
)
@pytest.mark.usefixtures("english")
def test_a_broken_settings_file_is_kept_and_reported(
    tmp_path: Path, text: str
) -> None:
    """Defaults are used, the file is set aside, the problem is told."""
    file = tmp_path / "settings.json"
    file.write_text(text)
    problems: list[str] = []
    settings = load_settings(DATA_DIR, file, problems)
    assert settings.window_width == Settings().window_width
    assert not file.exists()
    assert (tmp_path / "settings.json.bad").read_text() == text
    assert len(problems) == 1
    assert "settings.json.bad" in problems[0]


@pytest.mark.usefixtures("english")
def test_bytes_that_are_not_text_are_a_broken_file_too(tmp_path: Path) -> None:
    """Binary junk does not stop the game from starting."""
    file = tmp_path / "settings.json"
    file.write_bytes(b"\xff\xfe\x00bad")
    problems: list[str] = []
    load_settings(DATA_DIR, file, problems)
    assert problems


def test_dropped_entries_are_told_and_the_rest_is_kept(tmp_path: Path) -> None:
    """Wrong types cost only their own entry, and the player hears which."""
    file = tmp_path / "settings.json"
    file.write_text(
        json.dumps({"vsync": False, "master_volume": "loud", "zzz": 1})
    )
    problems: list[str] = []
    settings = load_settings(DATA_DIR, file, problems)
    assert settings.vsync is False
    assert settings.master_volume == Settings().master_volume
    assert file.exists()
    assert problems == [
        (
            "These settings in settings.json were not valid and went back to "
            "their defaults: master_volume, zzz"
        )
    ]


def test_a_missing_settings_file_is_not_a_problem(tmp_path: Path) -> None:
    """The first start has no file."""
    problems: list[str] = []
    load_settings(DATA_DIR, tmp_path / "none.json", problems)
    assert not problems


def test_settings_that_cannot_be_saved_say_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A folder that cannot be written to is no crash."""
    file = tmp_path / "settings.json"
    assert save_settings(Settings(), file)
    monkeypatch.setattr(
        Path,
        "open",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            PermissionError(13, "Read-only file system")
        ),
    )
    assert save_settings(Settings(), file) is False


def test_the_notices_have_hungarian_texts() -> None:
    """The lines the player is told are translated, filled in."""
    assert load_catalog("hu")
    set_language("hu")
    try:
        lines = [
            (
                "Could not read settings.json, so the defaults are used. The "
                "old file was kept as settings.json.bad."
            ),
            "Could not read settings.json, so the defaults are used.",
            (
                "These settings in settings.json were not valid and went back "
                "to their defaults: vsync"
            ),
            (
                "Could not save the settings to settings.json: they are lost "
                "when the game closes."
            ),
        ]
        for line in lines:
            assert translate_line(line) != line
            assert "{" not in translate_line(line)
    finally:
        set_language("en")
