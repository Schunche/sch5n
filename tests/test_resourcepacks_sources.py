# Copyright (c) 2026 Schunche
"""Pack sources, discovery and stacks, without a window."""

from __future__ import annotations

import json
import zipfile
from typing import TYPE_CHECKING

import pytest

from sch5n.client import resourcepacks
from sch5n.client.resourcepacks import (
    FolderSource,
    ResourceStack,
    ZipSource,
    clean,
    discover,
    open_folder,
    open_pack,
    open_stack,
    pack_icon,
)

if TYPE_CHECKING:
    from pathlib import Path

NEWER = 99
"""A pack format newer than the game's."""


def make_zip(file: Path, files: dict[str, bytes]) -> Path:
    """Write a zip archive.

    Returns:
        Path: The archive.

    """
    with zipfile.ZipFile(file, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return file


def test_clean_refuses_escapes() -> None:
    """Absolute and parent paths are not allowed."""
    assert clean("../x") is None
    assert clean("a/../b") is None
    assert clean("") in {"", None}
    assert clean("a/b.png") == "a/b.png"


def test_folder_source(tmp_path: Path) -> None:
    """Reads, lists and refuses what is outside or too large."""
    (tmp_path / "textures").mkdir()
    (tmp_path / "textures" / "a.png").write_bytes(b"x")
    (tmp_path / "textures" / "sub").mkdir()
    source = FolderSource(tmp_path)
    assert source.read("textures/a.png") == b"x"
    assert source.read("textures/none.png") is None
    assert source.read("") is None
    assert source.read("../x") is None
    assert source.exists("textures/a.png")
    assert source.listdir("textures") == ["a.png"]
    assert source.listdir("../textures") == []
    assert source.listdir("missing") == []


def test_folder_source_ignores_large_and_unreadable_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file over the limit, or one that cannot be read, gives nothing."""
    (tmp_path / "a.bin").write_bytes(b"12345")
    source = FolderSource(tmp_path)
    monkeypatch.setattr(resourcepacks, "MAX_FILE_BYTES", 2)
    assert source.read("a.bin") is None
    monkeypatch.setattr(resourcepacks, "MAX_FILE_BYTES", 100)
    assert source.read("a.bin") == b"12345"
    file = tmp_path / "a.bin"
    file.chmod(0)
    try:
        if source.read("a.bin") is not None:
            pytest.skip("permissions are not enforced here (root)")
    finally:
        file.chmod(0o644)


def test_zip_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Reads below a prefix, lists, closes and reopens, refuses big ones."""
    archive = make_zip(
        tmp_path / "p.zip",
        {
            "top/textures/a.png": b"a",
            "top/textures/b.png": b"b",
            "top/textures/deep/c.png": b"c",
            "other/x.png": b"x",
            "top/": b"",
        },
    )
    source = ZipSource(archive, "top/")
    assert source.read("textures/a.png") == b"a"
    assert source.exists("textures/b.png")
    assert not source.exists("x.png")
    assert source.read("nothing") is None
    assert source.listdir("textures") == ["a.png", "b.png"]
    assert source.listdir("../textures") == []
    source.close()
    source.close()
    assert source.read("textures/b.png") == b"b"
    monkeypatch.setattr(resourcepacks, "MAX_FILE_BYTES", 0)
    assert source.read("textures/a.png") is None
    source.close()


def test_zip_source_survives_a_broken_archive(tmp_path: Path) -> None:
    """If the archive goes bad after opening, reading gives nothing."""
    archive = make_zip(tmp_path / "p.zip", {"a.txt": b"hello"})
    source = ZipSource(archive)
    archive.write_bytes(b"not a zip any more")
    assert source.read("a.txt") is None


def test_discover_and_icons(tmp_path: Path) -> None:
    """Folders and zips are listed; hidden entries and files are not."""
    assert discover(tmp_path / "nowhere") == []
    folder = tmp_path / "Alpha"
    (folder / "textures").mkdir(parents=True)
    (folder / "textures" / "a.png").write_bytes(b"x")
    (folder / "pack.png").write_bytes(b"icon")
    (tmp_path / ".hidden").mkdir()
    (tmp_path / "notes.txt").write_text("no")
    make_zip(
        tmp_path / "beta.ZIP",
        {"pack.json": json.dumps({"name": "Beta", "format": NEWER}).encode()},
    )
    (tmp_path / "empty").mkdir()
    found = {info.id: info for info in discover(tmp_path)}
    assert set(found) == {"Alpha", "beta.ZIP", "empty"}
    assert found["Alpha"].usable
    assert found["beta.ZIP"].name == "Beta"
    assert found["beta.ZIP"].format == NEWER
    assert not found["empty"].usable
    assert pack_icon(found["Alpha"]) == b"icon"
    assert pack_icon(found["beta.ZIP"]) is None


@pytest.mark.parametrize("meta", [b"not json", b"[1]", b'{"format": "x"}'])
def test_bad_metadata_keeps_the_pack_usable(
    tmp_path: Path, meta: bytes
) -> None:
    """A bad pack.json falls back to the file name."""
    folder = tmp_path / "pack"
    (folder / "textures").mkdir(parents=True)
    (folder / "textures" / "a.png").write_bytes(b"x")
    (folder / "pack.json").write_bytes(meta)
    _, info = open_pack(folder)
    assert info.name == "pack"
    assert info.usable


def test_a_wrapped_pack_is_found(tmp_path: Path) -> None:
    """A pack inside one extra folder works, as folder and as zip."""
    folder = tmp_path / "wrapped"
    (folder / "inner" / "textures").mkdir(parents=True)
    (folder / "inner" / "textures" / "a.png").write_bytes(b"x")
    source, info = open_pack(folder)
    assert info.usable
    assert source.exists("textures/a.png")
    archive = make_zip(tmp_path / "w.zip", {"inner/textures/a.png": b"x"})
    source, info = open_pack(archive)
    assert info.usable
    assert source.read("textures/a.png") == b"x"
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"nope")
    _, info = open_pack(bad)
    assert info.problem.startswith("Cannot open")


def test_content_found_only_in_deep_folders(tmp_path: Path) -> None:
    """Nested files count as content for a folder and a zip."""
    folder = tmp_path / "deep"
    (folder / "textures" / "a" / "b").mkdir(parents=True)
    (folder / "textures" / "a" / "b" / "c.png").write_bytes(b"x")
    assert open_pack(folder)[1].usable
    archive = make_zip(tmp_path / "d.zip", {"textures/a/b/c.png": b"x"})
    assert open_pack(archive)[1].usable


def test_stack_layers(tmp_path: Path) -> None:
    """The first layer with a file wins; names merge over layers."""
    base = tmp_path / "base"
    (base / "textures").mkdir(parents=True)
    (base / "textures" / "a.png").write_bytes(b"base")
    (base / "textures" / "z.png").write_bytes(b"z")
    packs = tmp_path / "packs"
    (packs / "one" / "textures").mkdir(parents=True)
    (packs / "one" / "textures" / "a.png").write_bytes(b"one")
    (packs / "one" / "textures" / "b.txt").write_bytes(b"t")
    stack = open_stack(base, packs, ["one", "one", "ghost", "../x", "empty"])
    (packs / "empty").mkdir()
    assert stack.pack_ids == ("one",)
    assert stack.read("textures/a.png") == b"one"
    assert stack.read("textures/z.png") == b"z"
    assert stack.read("textures/none") is None
    assert stack.exists("textures/z.png")
    assert not stack.exists("textures/none")
    assert stack.origin("textures/a.png") == "one"
    assert stack.origin("textures/z.png") == ""  # ruff: ignore[compare-to-empty-string]
    assert stack.origin("textures/none") is None
    assert stack.names("textures") == ["a.png", "b.txt", "z.png"]
    assert stack.names("textures", ".png") == ["a.png", "z.png"]
    assert stack.layer_with("textures", ".txt") is stack.packs[0][1]
    assert stack.layer_with("textures", ".ogg") is None
    stack.close()
    assert ResourceStack.plain(base).pack_ids == ()


def test_unusable_packs_are_closed_and_skipped(tmp_path: Path) -> None:
    """A zip with nothing inside is left out."""
    packs = tmp_path / "packs"
    packs.mkdir()
    make_zip(packs / "none.zip", {"readme.txt": b"hi"})
    stack = open_stack(tmp_path, packs, ["none.zip"])
    assert stack.pack_ids == ()


def test_open_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The folder is made and shown; failure says so."""
    shown: list[Path] = []
    monkeypatch.setattr(resourcepacks, "_show_in_file_manager", shown.append)
    target = tmp_path / "new" / "packs"
    assert open_folder(target)
    assert target.is_dir()
    assert shown == [target]

    def refuse(_folder: Path) -> None:
        raise OSError

    monkeypatch.setattr(resourcepacks, "_show_in_file_manager", refuse)
    assert not open_folder(target)


@pytest.mark.parametrize(
    ("platform", "opener"),
    [("linux", "xdg-open"), ("darwin", "open")],
)
def test_the_file_manager_command(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, platform: str, opener: str
) -> None:
    """The right opener is started for the platform."""
    started: list[list[str]] = []
    monkeypatch.setattr(resourcepacks.sys, "platform", platform)
    monkeypatch.setattr(resourcepacks.subprocess, "Popen", started.append)
    resourcepacks._show_in_file_manager(tmp_path)  # ruff: ignore[private-member-access]
    assert started == [[opener, str(tmp_path)]]
    monkeypatch.setattr(resourcepacks.sys, "platform", "win32")
    opened: list[Path] = []
    monkeypatch.setattr(
        resourcepacks.os, "startfile", opened.append, raising=False
    )
    resourcepacks._show_in_file_manager(tmp_path)  # ruff: ignore[private-member-access]
    assert opened == [tmp_path]
