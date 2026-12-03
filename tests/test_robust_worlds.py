# Copyright (c) 2026 Schunche
# ruff: file-ignore[private-member-access]
"""Damaged world files, and worlds that cannot be saved."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client.app import App, Options
from sch5n.client.scenes.play import PlayScene
from sch5n.client.scenes.worlds import WorldsScene
from sch5n.client.window import WindowError
from sch5n.error.exceptions import ParseError
from sch5n.game.config import GameMode
from sch5n.i18n import set_language
from sch5n.utility.files import BACKUP_SUFFIX
from sch5n.world import save as save_module
from sch5n.world.save import (
    SUFFIX,
    DamagedWorldError,
    NewerWorldError,
    World,
    delete_world,
    list_worlds,
    load_world,
    save_world,
    world_path,
)
from tests.test_session import flat_world

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.game.content import Content


DEEP = 200_000
"""Brackets deep enough to defeat the JSON reader."""


def save_twice(tmp_path: Path, content: Content) -> Path:
    """Save a world named "First", then "Second" into the same file.

    Returns:
        Path: The world file.

    """
    path = world_path(tmp_path, "w")
    save_world(path, "First", flat_world(content), {})
    save_world(path, "Second", flat_world(content), {})
    return path


def test_the_save_before_stays_beside_the_latest(
    tmp_path: Path, content: Content
) -> None:
    """Each save keeps the one it replaces, and a delete takes both."""
    path = save_twice(tmp_path, content)
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    assert json.loads(backup.read_text())["name"] == "First"
    assert load_world(path, content).name == "Second"
    delete_world(path)
    assert not path.exists()
    assert not backup.exists()


def test_deleting_a_world_takes_the_files_left_beside_it(
    tmp_path: Path, content: Content
) -> None:
    """Half written files and set aside copies go with the world."""
    path = save_twice(tmp_path, content)
    other = save_twice(tmp_path / "other", content)
    strays = [
        path.with_name(path.name + suffix)
        for suffix in (
            ".tmp",
            ".4242.7.tmp",
            ".bak.new",
            ".bad",
            ".bad2",
            ".bad3",
        )
    ]
    for stray in strays:
        stray.write_text("x")
    delete_world(path)
    assert not [file for file in tmp_path.iterdir() if file.is_file()]
    # Another world's files are not touched.
    assert other.exists()


def test_a_cut_off_world_comes_back_from_the_save_before(
    tmp_path: Path, content: Content
) -> None:
    """Cut off in the middle, it reads the last whole save, and mends."""
    path = save_twice(tmp_path, content)
    text = path.read_text()
    path.write_text(text[: len(text) // 2])
    world = load_world(path, content)
    assert world.name == "First"
    assert world.recovered
    assert (tmp_path / f"{path.name}.bad").read_text() == text[
        : len(text) // 2
    ]
    # The file is whole again, and loads without a fall back.
    assert not load_world(path, content).recovered


def test_nothing_to_fall_back_on_is_a_clear_error(
    tmp_path: Path, content: Content
) -> None:
    """A damaged first save raises one error, and the file stays put."""
    path = world_path(tmp_path, "w")
    save_world(path, "Only", flat_world(content), {})
    path.write_text('{"format": ')
    with pytest.raises(DamagedWorldError, match="damaged"):
        load_world(path, content)
    assert path.read_text() == '{"format": '


@pytest.mark.parametrize(
    "change",
    [
        {"map": 5},
        {"terrain": {"seed": "x"}},
        {"terrain": []},
        {"inventories": {"Ann": 7}},
        {"inventories": {"Ann": {"slots": 3}}},
    ],
)
def test_garbled_content_is_damage_not_a_crash(
    tmp_path: Path, content: Content, change: dict[str, object]
) -> None:
    """Valid JSON with the wrong shape is a world error, and falls back."""
    path = save_twice(tmp_path, content)
    data = json.loads(path.read_text())
    data.pop("terrain", None)
    data.update(change)
    path.write_text(json.dumps(data))
    # The earlier save stands in, and the damaged file is set aside.
    assert load_world(path, content).recovered
    assert list(tmp_path.glob("w*.bad*"))


def test_a_world_nested_too_deep_is_damage_not_a_crash(
    tmp_path: Path, content: Content
) -> None:
    """A file of a million brackets falls back and is listed as damaged."""
    path = save_twice(tmp_path, content)
    path.write_text("[" * DEEP)
    assert [(w.name, w.damaged) for w in list_worlds(tmp_path)] == [
        ("w", True)
    ]
    assert load_world(path, content).recovered
    (tmp_path / "favorites.json").write_text("[" * DEEP)
    assert not list_worlds(tmp_path)[0].favorite


def test_another_version_is_not_damage(
    tmp_path: Path, content: Content
) -> None:
    """A world of another format is refused, without using the backup."""
    path = save_twice(tmp_path, content)
    data = json.loads(path.read_text())
    data["format"] = 999
    path.write_text(json.dumps(data))
    with pytest.raises(ParseError) as caught:
        load_world(path, content)
    assert not isinstance(caught.value, DamagedWorldError)
    assert isinstance(caught.value, NewerWorldError)
    assert "newer version of the game; update the game" in str(caught.value)
    assert path.exists()


def test_a_file_that_is_no_world_is_damage_not_a_version(
    tmp_path: Path, content: Content
) -> None:
    """Other JSON, or a format this game never wrote, says it is no world."""
    path = world_path(tmp_path, "w")
    for text in ('{"hello": 1}', "[1, 2]", '{"format": 0}'):
        path.write_text(text)
        with pytest.raises(DamagedWorldError, match="not a world file"):
            load_world(path, content)


def test_a_world_that_cannot_be_read_is_still_listed(
    tmp_path: Path, content: Content
) -> None:
    """Damaged worlds show under their file name, so none seems to vanish."""
    path = world_path(tmp_path, "Lost")
    save_world(path, "Lost", flat_world(content), {})
    path.write_text("")
    listed = list_worlds(tmp_path)
    assert [(w.name, w.damaged) for w in listed] == [("Lost", True)]


def test_saving_into_a_full_folder_leaves_the_old_world(
    tmp_path: Path, content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A write that fails raises and the world file stays as it was."""
    path = world_path(tmp_path, "w")
    save_world(path, "Old", flat_world(content), {})
    before = path.read_bytes()

    def full(*_args: object, **_kwargs: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("sch5n.utility.files.os.fsync", full)
    with pytest.raises(OSError, match="No space"):
        save_world(path, "New", flat_world(content), {})
    monkeypatch.undo()
    assert path.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == [f"w{SUFFIX}"]


def world_of(content: Content) -> World:
    """Make a small world to play.

    Returns:
        World: A flat world.

    """
    return World("Flat", flat_world(content), {})


@pytest.fixture
def app(tmp_path: Path) -> Iterator[App]:
    """Open a hidden window with its worlds in `tmp_path`.

    Yields:
        App: The application.

    """
    try:
        application = App(
            Options(
                hidden=True,
                seed=0,
                settings_file=tmp_path / "settings.json",
                worlds_dir=tmp_path / "worlds",
            )
        )
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    set_language("en")
    yield application
    application.release()


def test_a_world_that_cannot_be_saved_is_told_not_raised(
    app: App, content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Autosave and leaving survive a full disk and say what happened."""
    path = world_path(app.worlds_dir, "w")
    play = PlayScene.singleplayer(app, world_of(content), path)

    def full(*_args: object, **_kwargs: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("sch5n.utility.files.os.fsync", full)
    assert play.server is not None
    play._autosave()
    # The file is written in the background; the failure is told when known.
    play.server.saver.wait()
    play._tell_background_failure()
    assert "No space left" in play.notice
    assert not path.exists()
    # Told once per streak of failures.
    play.notice = ""
    play._autosave()
    play.server.saver.wait()
    play._tell_background_failure()
    assert not play.notice
    app.notices.clear()
    play.leave()
    assert any("Could not save" in line for line in app.notices)
    monkeypatch.undo()


def test_a_recovered_world_says_so_and_a_damaged_one_is_marked(
    app: App, content: Content
) -> None:
    """The list marks damaged worlds; opening a mended one shows a notice."""
    directory = app.worlds_dir
    path = save_twice(directory, content)
    path.write_text("{")
    worlds = WorldsScene(app, back=app.scene or WorldsScene)  # type: ignore[arg-type]
    info = worlds.worlds[0]
    assert info.damaged
    label = worlds.world_label(info, 0.0, 600.0)
    assert "Damaged" in label


def test_the_list_reads_a_world_file_only_when_it_changed(
    tmp_path: Path,
    content: Content,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Opening the menu again does not parse every big world again."""
    path = save_twice(tmp_path, content)
    reads: list[Path] = []
    real = save_module._read_header
    monkeypatch.setattr(
        save_module,
        "_read_header",
        lambda file: reads.append(file) or real(file),
    )
    assert [w.name for w in list_worlds(tmp_path)] == ["Second"]
    assert reads == [path]
    for _ in range(3):
        assert [w.name for w in list_worlds(tmp_path)] == ["Second"]
    assert reads == [path]
    # A favorite is not in the world file, so marking one reads nothing.
    save_module.set_favorite(path, favorite=True)
    assert list_worlds(tmp_path)[0].favorite
    assert reads == [path]
    # A save, a break and a repair each show at once.
    save_world(path, "Third", flat_world(content), {}, mode=GameMode.CREATIVE)
    (listed,) = list_worlds(tmp_path)
    assert (listed.name, listed.mode) == ("Third", GameMode.CREATIVE)
    path.write_text("{cut", encoding="utf-8")
    assert [w.damaged for w in list_worlds(tmp_path)] == [True]
    save_world(path, "Fourth", flat_world(content), {})
    assert [(w.name, w.damaged) for w in list_worlds(tmp_path)] == [
        ("Fourth", False)
    ]
    assert len(reads) == 4  # ruff: ignore[magic-value-comparison]
    path.unlink()
    assert not list_worlds(tmp_path)


def test_a_file_that_cannot_be_opened_now_is_read_again_later(
    tmp_path: Path,
    content: Content,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A passing failure is not remembered as damage."""
    path = save_twice(tmp_path, content)
    real = Path.read_text

    def busy(self: Path, encoding: str) -> str:
        if self == path:
            raise PermissionError
        return real(self, encoding=encoding)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_text", busy)
        assert [w.damaged for w in list_worlds(tmp_path)] == [True]
    assert [(w.name, w.damaged) for w in list_worlds(tmp_path)] == [
        ("Second", False)
    ]


def test_a_hand_edited_world_name_is_cleaned_in_the_list(
    tmp_path: Path,
) -> None:
    """An empty, control-laden or huge name still makes a readable row."""
    (tmp_path / "a.world.json").write_text(json.dumps({"name": ""}))
    (tmp_path / "b.world.json").write_text(
        json.dumps({"name": "x\x00y\n" + "z" * 500})
    )
    names = {w.path.name: w.name for w in list_worlds(tmp_path)}
    assert names["a.world.json"] == "World"
    assert names["b.world.json"].startswith("xy z")
    assert len(names["b.world.json"]) <= save_module.MAX_NAME_LENGTH


def test_worlds_saved_together_are_listed_in_a_fixed_order(
    tmp_path: Path,
) -> None:
    """Equal times are told apart by name, whatever order the folder lists."""
    for name in ("b", "C", "a"):
        file = tmp_path / f"{name}.world.json"
        file.write_text(json.dumps({"name": name}))
        os.utime(file, (1_000_000, 1_000_000))
    assert [w.name for w in list_worlds(tmp_path)] == ["a", "b", "C"]
