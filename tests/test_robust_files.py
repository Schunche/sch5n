# Copyright (c) 2026 Schunche
"""Files the game keeps: writes that survive crashes, and bad files."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from sch5n.client.trophies import Trophies
from sch5n.error.exceptions import ParseError
from sch5n.game.config import (
    MAX_ADDRESS_LENGTH,
    MAX_FPS_LIMIT,
    MAX_NAME_LENGTH,
    MAX_RECENT_SERVERS,
    MAX_SERVER_NAME,
    MAX_WINDOW_SIZE,
    MIN_WINDOW_SIZE,
    Settings,
)
from sch5n.game.content import load_settings, save_settings
from sch5n.i18n import load_catalog, set_language, translate_line
from sch5n.server.config import load_server_config
from sch5n.utility import files
from sch5n.utility.files import (
    BACKUP_SUFFIX,
    MAX_DAMAGED_COPIES,
    set_aside,
    temporary_files,
    temporary_name,
    write_atomic,
)
from sch5n.utility.path import DATA_DIR
from sch5n.world.bans import BanList

if TYPE_CHECKING:
    from collections.abc import Iterator

LONG = 10**6
DEEP = 200_000
WRITES = 50
WIDE = 1600
TINT = "half"
"""Brackets deep enough to defeat the JSON reader."""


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


def test_writes_of_one_file_never_share_a_temporary_name(
    tmp_path: Path,
) -> None:
    """Two instances saving one world do not write to the same file."""
    file = tmp_path / "world.sch5n"
    names = {temporary_name(file) for _ in range(WRITES)}
    assert len(names) == WRITES
    assert all(name.parent == tmp_path for name in names)
    assert all(str(os.getpid()) in name.name for name in names)


def test_a_save_while_another_is_writing_does_not_touch_its_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A second write inside the first one saves, and the first finishes.

    Each has its own temporary file.
    """
    file = tmp_path / "world.sch5n"
    real = files._replace
    inner: list[str] = []

    def nested(source: Path, target: Path) -> None:
        if not inner:
            inner.append(source.name)
            write_atomic(file, "second")
        real(source, target)

    monkeypatch.setattr(files, "_replace", nested)
    write_atomic(file, "first")
    assert inner
    assert file.read_text() == "first"
    assert [p.name for p in tmp_path.iterdir()] == ["world.sch5n"]


def test_a_failed_write_cleans_up_its_own_temporary_file_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What another writer is in the middle of stays where it is."""
    file = tmp_path / "a.json"
    other = tmp_path / "a.json.99999.1.tmp"
    other.write_text("half")

    def full(_source: Path, _target: Path) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(files, "_replace", full)
    with pytest.raises(OSError, match="No space"):
        write_atomic(file, "new")
    assert [p.name for p in tmp_path.iterdir()] == [other.name]
    assert other in temporary_files(file)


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


def test_a_backup_is_copied_where_files_cannot_be_linked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without hard links (FAT, shares) the backup is a copy, never lost."""
    file = tmp_path / "w.json"

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise OSError(1, "Operation not permitted")

    monkeypatch.setattr("os.link", refuse)
    for text in ("first", "second", "third"):
        write_atomic(file, text, backup=True)
    assert (tmp_path / f"w.json{BACKUP_SUFFIX}").read_text() == "second"
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "w.json",
        f"w.json{BACKUP_SUFFIX}",
    ]


def test_a_failed_backup_keeps_the_earlier_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If no backup can be made, the one from before stays."""
    file = tmp_path / "w.json"
    write_atomic(file, "first", backup=True)
    write_atomic(file, "second", backup=True)

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise OSError(1, "no")

    monkeypatch.setattr("os.link", refuse)
    monkeypatch.setattr("shutil.copyfile", refuse)
    write_atomic(file, "third", backup=True)
    assert file.read_text() == "third"
    assert (tmp_path / f"w.json{BACKUP_SUFFIX}").read_text() == "first"
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "w.json",
        f"w.json{BACKUP_SUFFIX}",
    ]


def test_a_file_system_that_cannot_sync_still_saves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """EINVAL from fsync (some shares) is not a failed save; EIO is."""
    file = tmp_path / "a.json"

    def cannot(_fd: int) -> None:
        raise OSError(22, "Invalid argument")

    monkeypatch.setattr("os.fsync", cannot)
    write_atomic(file, "ok")
    assert file.read_text() == "ok"

    def failing(_fd: int) -> None:
        raise OSError(5, "Input/output error")

    monkeypatch.setattr("os.fsync", failing)
    with pytest.raises(OSError, match="Input/output"):
        write_atomic(file, "lost")
    assert file.read_text() == "ok"


def test_the_newest_set_aside_copy_is_never_the_one_dropped(
    tmp_path: Path,
) -> None:
    """A file older than the copies set aside before still survives."""
    file = tmp_path / "s.json"
    for number in range(MAX_DAMAGED_COPIES):
        file.write_text(str(number))
        set_aside(file)
    file.write_text("newest")
    os.utime(file, (1, 1))
    target = set_aside(file)
    assert target is not None
    assert target.read_text() == "newest"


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


def test_set_aside_copies_of_a_name_with_brackets_are_still_limited(
    tmp_path: Path,
) -> None:
    """A world called `a[1]` must not collect copies without end."""
    file = tmp_path / "a[1]*.world.json"
    for number in range(MAX_DAMAGED_COPIES + 3):
        file.write_text(str(number))
        assert set_aside(file) is not None
    assert len(list(tmp_path.iterdir())) == MAX_DAMAGED_COPIES


def test_copies_with_the_same_time_never_cost_the_newest(
    tmp_path: Path,
) -> None:
    """A coarse clock (FAT keeps two seconds) gives every copy one time."""
    file = tmp_path / "s.json"
    for number in range(MAX_DAMAGED_COPIES + 3):
        file.write_text(f"copy {number}")
        target = set_aside(file)
        assert target is not None
        for copy in tmp_path.iterdir():
            os.utime(copy, (1, 1))
        assert target.read_text() == f"copy {number}"
    assert len(list(tmp_path.iterdir())) == MAX_DAMAGED_COPIES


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


def test_remembered_servers_are_few_and_short() -> None:
    """A long list, address or name (a server picks its own) is cut."""
    settings = Settings.model_validate({
        "recent_servers": [
            {"address": "h" * LONG, "name": "n\x00 " * LONG} for _ in range(50)
        ]
    })
    assert len(settings.recent_servers) == MAX_RECENT_SERVERS
    entry = settings.recent_servers[0]
    assert len(entry.address) == MAX_ADDRESS_LENGTH
    assert len(entry.name) <= MAX_SERVER_NAME
    assert "\x00" not in entry.name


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


@pytest.mark.usefixtures("english")
def test_a_file_nested_too_deep_is_a_broken_file(tmp_path: Path) -> None:
    """The JSON reader gives up on a million brackets; the game does not."""
    file = tmp_path / "settings.json"
    file.write_text("[" * DEEP)
    problems: list[str] = []
    settings = load_settings(DATA_DIR, file, problems)
    assert settings.window_width == Settings().window_width
    assert (tmp_path / "settings.json.bad").exists()
    assert len(problems) == 1


@pytest.mark.parametrize("scale", ["Infinity", "-Infinity", "NaN"])
def test_a_gui_scale_that_is_no_number_costs_only_itself(
    tmp_path: Path, scale: str
) -> None:
    """Infinity and NaN are valid JSON to Python, and overflowed the scale."""
    file = tmp_path / "settings.json"
    file.write_text(f'{{"vsync": false, "gui_scale": {scale}}}')
    problems: list[str] = []
    settings = load_settings(DATA_DIR, file, problems)
    assert settings.vsync is False
    assert settings.gui_scale == Settings().gui_scale
    assert file.exists()
    assert problems


@pytest.mark.parametrize(
    ("text", "scale"),
    [
        ('{"gui_scale": 1e308}', 4.0),
        ('{"gui_scale": -1e308}', 0.67),
        ('{"gui_size": 100000000000000000000000000000}', 4.0),
        ('{"gui_size": -100000000000000000000000000000}', 0.67),
        ('{"gui_size": 1' + "0" * 400 + "}", 4.0),
    ],
)
def test_a_gui_scale_or_size_too_big_to_round_is_the_nearest_one(
    tmp_path: Path, text: str, scale: float
) -> None:
    """Three times 1e308 is infinity, and a long integer is no float."""
    file = tmp_path / "settings.json"
    file.write_text(text)
    settings = load_settings(DATA_DIR, file, [])
    assert settings.gui_scale == scale
    assert file.exists()


def test_ban_and_achievement_files_nested_too_deep_are_ignored(
    tmp_path: Path,
) -> None:
    """Lists the game keeps beside its worlds start empty when unreadable."""
    bans = tmp_path / "w.bans.json"
    bans.write_text("[" * DEEP)
    assert BanList(bans).bans == []
    trophies = tmp_path / "achievements.json"
    trophies.write_text("[" * DEEP)
    assert not Trophies(trophies).earned


@pytest.mark.parametrize(
    "content",
    [b"", b"{", b"[]", b"\xff\xfe", b'{"max_players": 1e400}', b"[" * DEEP],
)
def test_a_broken_server_options_file_is_a_parse_error(
    tmp_path: Path, content: bytes
) -> None:
    """The server says what is wrong and stops; it does not crash."""
    file = tmp_path / "server.json"
    file.write_bytes(content)
    with pytest.raises(ParseError):
        load_server_config(file)


def test_a_broken_language_file_costs_only_its_texts(tmp_path: Path) -> None:
    """A catalog edited badly does not stop the game from starting."""
    folder = tmp_path / "lang" / "hu"
    folder.mkdir(parents=True)
    (folder / "a.json").write_text('{"Yes": "Igen", "No": 5}')
    (folder / "b.json").write_text('{"Maybe": ')
    (folder / "c.json").write_text("[" * DEEP)
    (folder / "d.json").write_text('["Yes"]')
    (folder / "e.json").write_bytes(b"\xff\xfe")
    (folder / "f.json").write_text('{"Later": "Később"}')
    assert load_catalog("hu", tmp_path) == {"Yes": "Igen", "Later": "Később"}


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
            "their defaults: master_volume."
        ),
        "The file as it was is kept as settings.json.bad.",
    ]
    assert json.loads(file.with_name("settings.json.bad").read_text()) == {
        "vsync": False,
        "master_volume": "loud",
        "zzz": 1,
    }
    # A second start does not pile up copies of the same file.
    load_settings(DATA_DIR, file, [])
    assert not file.with_name("settings.json.bad2").exists()


def test_a_key_of_a_newer_version_is_not_told(tmp_path: Path) -> None:
    """Unknown keys are kept when saving, so they are no problem."""
    file = tmp_path / "settings.json"
    file.write_text(json.dumps({"vsync": False, "from_the_future": 1}))
    problems: list[str] = []
    settings = load_settings(DATA_DIR, file, problems)
    assert settings.vsync is False
    assert not problems
    assert not file.with_name("settings.json.bad").exists()


def test_a_byte_order_mark_does_not_lose_the_settings(tmp_path: Path) -> None:
    """Windows editors add one when the file is saved by hand."""
    file = tmp_path / "settings.json"
    file.write_bytes(b"\xef\xbb\xbf" + json.dumps({"vsync": False}).encode())
    problems: list[str] = []
    assert load_settings(DATA_DIR, file, problems).vsync is False
    assert not problems


def test_a_bad_server_or_pack_entry_costs_only_itself(tmp_path: Path) -> None:
    """The rest of a hand edited list is kept."""
    file = tmp_path / "settings.json"
    file.write_text(
        json.dumps({
            "recent_servers": [
                {"address": "a:1"},
                "x",
                {"address": 5},
                {"address": "b:2", "name": "B"},
            ],
            "resource_packs": ["one.zip", 3, None, "two"],
        })
    )
    problems: list[str] = []
    settings = load_settings(DATA_DIR, file, problems)
    assert not problems
    assert [s.address for s in settings.recent_servers] == ["a:1", "b:2"]
    assert settings.resource_packs == ["one.zip", "two"]


def test_one_bad_keybind_costs_only_itself(tmp_path: Path) -> None:
    """A wrong shape in one action keeps the other binds."""
    file = tmp_path / "settings.json"
    file.write_text(
        json.dumps({
            "keybinds": {
                "game": {"jump": "key:SPACE", "left": 5, "right": ["key:D"]},
                "viewer": 3,
            }
        })
    )
    problems: list[str] = []
    binds = load_settings(DATA_DIR, file, problems).keybinds
    assert not problems
    assert binds == {"game": {"jump": ("key:SPACE",), "right": ("key:D",)}}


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


def _locked_settings(monkeypatch: pytest.MonkeyPatch, file: Path) -> None:
    """Make reading `file` fail like a file another program holds."""
    real = Path.read_text

    def locked(self: Path, encoding: str | None = None) -> str:
        if self == file:
            raise PermissionError(13, "The file is in use")
        return real(self, encoding=encoding)

    monkeypatch.setattr(Path, "read_text", locked)


@pytest.mark.usefixtures("english")
def test_a_read_error_keeps_the_settings_file_where_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A locked file is no broken one: no `.bad`, defaults for this run.

    The file is not written over with them.
    """
    file = tmp_path / "settings.json"
    save_settings(Settings(window_width=WIDE), file)
    before = file.read_bytes()
    _locked_settings(monkeypatch, file)
    problems: list[str] = []
    settings = load_settings(DATA_DIR, file, problems)
    assert settings.window_width == Settings().window_width
    assert file.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["settings.json"]
    assert len(problems) == 1
    assert "left as it is" in problems[0]
    # Even once it can be read again, the defaults do not replace it.
    monkeypatch.undo()
    assert save_settings(Settings(vsync=False), file) is False
    assert file.read_bytes() == before
    assert load_settings(DATA_DIR, file).window_width == WIDE


def test_a_settings_file_that_cannot_be_read_at_save_is_not_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The unknown keys cannot be kept then, so nothing is written."""
    file = tmp_path / "settings.json"
    file.write_text('{"vsync": false, "future": 1}')
    _locked_settings(monkeypatch, file)
    assert save_settings(Settings(), file) is False
    monkeypatch.undo()
    assert json.loads(file.read_text()) == {"vsync": False, "future": 1}


def test_keys_of_a_newer_settings_file_survive_a_save(tmp_path: Path) -> None:
    """Settings this version does not know are written back as they were.

    The ones it has take the new values.
    """
    file = tmp_path / "settings.json"
    future = {"sparkle": {"depth": [1, 2], "name": "\u00e9"}, "tint": TINT}
    file.write_text(json.dumps({"vsync": False, **future}))
    settings = load_settings(DATA_DIR, file)
    assert settings.vsync is False
    assert save_settings(settings.model_copy(update={"vsync": True}), file)
    saved = json.loads(file.read_text())
    assert saved["vsync"] is True
    assert {key: saved[key] for key in future} == future
    assert load_settings(DATA_DIR, file).vsync is True
    # And again: they stay.
    assert save_settings(Settings(), file)
    assert json.loads(file.read_text())["tint"] == TINT


def test_old_settings_that_were_turned_into_new_ones_are_not_kept(
    tmp_path: Path,
) -> None:
    """`gui_size` and `fullscreen` became other settings.

    They do not stay behind to override them.
    """
    file = tmp_path / "settings.json"
    file.write_text('{"gui_size": 400, "fullscreen": true, "typo": 1}')
    assert save_settings(load_settings(DATA_DIR, file), file)
    saved = json.loads(file.read_text())
    assert "gui_size" not in saved
    assert "fullscreen" not in saved
    assert saved["typo"] == 1


def test_a_save_over_a_broken_or_missing_file_just_writes(
    tmp_path: Path,
) -> None:
    """There is nothing to keep in a file that is no settings object."""
    file = tmp_path / "settings.json"
    assert save_settings(Settings(), file)
    for text in ("{", "[1]", "null"):
        file.write_text(text)
        assert save_settings(Settings(vsync=False), file)
        assert json.loads(file.read_text())["vsync"] is False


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
                "Could not read settings.json just now, so the defaults are "
                "used for this run. The file was left as it is, and changes "
                "to the settings are not saved."
            ),
            (
                "These settings in settings.json were not valid and went back "
                "to their defaults: vsync."
            ),
            "The file as it was is kept as settings.json.bad.",
            (
                "Could not save the settings to settings.json: they are lost "
                "when the game closes. Check the free disk space and that its "
                "folder can be written to."
            ),
        ]
        for line in lines:
            assert translate_line(line) != line
            assert "{" not in translate_line(line)
    finally:
        set_language("en")


def test_a_file_that_is_busy_a_moment_is_replaced_after_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows refuses to replace a file a scanner holds; it frees again."""
    file = tmp_path / "a.json"
    write_atomic(file, "old")
    real = Path.replace
    refusals = [2]

    def busy(self: Path, target: Path) -> Path:
        if refusals[0]:
            refusals[0] -= 1
            raise PermissionError(13, "In use")
        return real(self, target)

    monkeypatch.setattr(files, "REPLACE_TRIES", 3)
    monkeypatch.setattr(files, "REPLACE_WAIT", 0)
    monkeypatch.setattr(Path, "replace", busy)
    write_atomic(file, "new")
    monkeypatch.undo()
    assert file.read_text() == "new"
    assert [p.name for p in tmp_path.iterdir()] == ["a.json"]


def test_a_file_that_stays_busy_keeps_the_old_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After the last try the error is raised and nothing is left over."""
    file = tmp_path / "a.json"
    write_atomic(file, "old")

    def busy(_self: Path, _target: Path) -> Path:
        raise PermissionError(13, "In use")

    monkeypatch.setattr(files, "REPLACE_TRIES", 2)
    monkeypatch.setattr(files, "REPLACE_WAIT", 0)
    monkeypatch.setattr(Path, "replace", busy)
    with pytest.raises(PermissionError):
        write_atomic(file, "new")
    monkeypatch.undo()
    assert file.read_text() == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["a.json"]
