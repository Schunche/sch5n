# Copyright (c) 2026 Schunche
"""Resource packs: finding them, layering them, and reading textures."""

from __future__ import annotations

import io
import json
import os
import shutil
import struct
import wave
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING

import glfw
import moderngl
import numpy as np
import pygame
import pytest

from sch5n.client.app import App, Options
from sch5n.client.audio import Audio, find_audio
from sch5n.client.render.image import check_size
from sch5n.client.resourcepacks import (
    ResourceStack,
    clean,
    discover,
    open_pack,
    open_stack,
)
from sch5n.client.scenes.settings import (
    PackRow,
    move_pack,
    pack_rows,
    toggle_pack,
)
from sch5n.client.textures import TextureSource
from sch5n.client.window import WindowError
from sch5n.game.config import Settings
from sch5n.i18n import set_language, translate_line
from sch5n.utility import path

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.resourcepacks import PackInfo, Source

RED = (255, 0, 0, 255)
BLUE = (0, 0, 255, 255)


def png(size: tuple[int, int], color: tuple[int, int, int, int]) -> bytes:
    """Make a picture of one color.

    Returns:
        bytes: PNG data.

    """
    surface = pygame.Surface(size, pygame.SRCALPHA)
    surface.fill(color)
    out = io.BytesIO()
    pygame.image.save(surface, out, "x.png")
    return out.getvalue()


def make_folder(root: Path, files: dict[str, bytes]) -> Path:
    """Write files below a folder.

    Returns:
        Path: The folder.

    """
    for name, data in files.items():
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
    return root


def make_zip(file: Path, files: dict[str, bytes]) -> Path:
    """Write a zip archive.

    Returns:
        Path: The archive.

    """
    with zipfile.ZipFile(file, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return file


@pytest.fixture
def base(tmp_path: Path) -> Path:
    """Make a game assets folder with a few textures.

    Returns:
        Path: The folder.

    """
    return make_folder(
        tmp_path / "assets",
        {
            "textures/tile/stone.png": png((2, 2), RED),
            "textures/tile/sand.png": png((2, 2), RED),
            "textures/clip/0.png": png((2, 2), RED),
            "textures/clip/1.png": png((2, 2), RED),
        },
    )


@pytest.mark.skipif(
    not hasattr(os, "mkfifo") or not Path("/dev/zero").exists(),
    reason="needs a system with pipes and devices",
)
def test_a_link_to_a_device_or_pipe_is_not_read_as_a_file(
    tmp_path: Path,
) -> None:
    """A link to `/dev/zero`, which never ends, or to a pipe is skipped."""
    pack = make_folder(
        tmp_path / "pack", {"textures/tile/stone.png": png((2, 2), RED)}
    )
    (pack / "pack.json").symlink_to("/dev/zero")
    (pack / "textures/tile/sand.png").symlink_to("/dev/zero")
    os.mkfifo(pack / "textures/tile/dirt.png")
    source, info = open_pack(pack)
    assert info.usable
    assert source.read("textures/tile/sand.png") is None
    assert source.read("textures/tile/dirt.png") is None
    assert source.read("textures/tile/stone.png") is not None


def test_clean_refuses_paths_leaving_the_pack() -> None:
    """Only relative paths inside the pack are understood."""
    assert clean("textures\\tile/./stone.png") == "textures/tile/stone.png"
    for bad in ("../x.png", "textures/../../x", "/etc/passwd", "C:/x.png"):
        assert clean(bad) is None


def test_first_pack_wins_and_the_game_fills_the_gaps(
    tmp_path: Path, base: Path
) -> None:
    """Priority is the order given; missing files fall back down."""
    packs = tmp_path / "packs"
    make_folder(packs / "a", {"textures/tile/stone.png": b"A"})
    make_folder(
        packs / "b",
        {"textures/tile/stone.png": b"B", "textures/tile/sand.png": b"B"},
    )
    stack = open_stack(base, packs, ["a", "b"])
    assert stack.read("textures/tile/stone.png") == b"A"
    assert stack.read("textures/tile/sand.png") == b"B"
    assert stack.origin("textures/tile/stone.png") == "a"
    assert (
        stack.read("textures/clip/0.png")
        == (base / "textures/clip/0.png").read_bytes()
    )
    # "" is the game itself; `None` would mean no file at all.
    assert stack.origin("textures/clip/0.png") == ""  # ruff: ignore[compare-to-empty-string]
    assert stack.read("textures/nothing.png") is None
    reordered = open_stack(base, packs, ["b", "a"])
    assert reordered.read("textures/tile/stone.png") == b"B"


def test_zip_packs_and_wrapping_folders(tmp_path: Path) -> None:
    """A zip works, also with one folder around everything."""
    plain = make_zip(
        tmp_path / "plain.zip",
        {"pack.json": b'{"name": "Plain"}', "textures/a.png": b"1"},
    )
    wrapped = make_zip(
        tmp_path / "wrapped.zip",
        {"Pack-main/textures/a.png": b"2", "Pack-main/pack.json": b"{}"},
    )
    unpacked = make_folder(
        tmp_path / "unpacked", {"Pack-main/textures/a.png": b"3"}
    )
    for file, data in ((plain, b"1"), (wrapped, b"2"), (unpacked, b"3")):
        source, info = open_pack(file)
        assert info.usable
        assert source.read("textures/a.png") == data
        assert source.listdir("textures") == ["a.png"]
    assert open_pack(plain)[1].name == "Plain"


def test_broken_packs_are_reported_not_raised(tmp_path: Path) -> None:
    """Garbage and empty packs cannot be turned on."""
    junk = tmp_path / "junk.zip"
    junk.write_bytes(b"not a zip")
    empty = make_folder(tmp_path / "empty", {"readme.txt": b"hi"})
    assert not open_pack(junk)[1].usable
    assert not open_pack(empty)[1].usable
    stack = open_stack(tmp_path, tmp_path, ["junk.zip", "empty", "gone"])
    assert stack.pack_ids == ()


def corrupt_zip(file: Path, method: int) -> Path:
    """Write a zip whose one picture is stored with a damaged stream.

    Returns:
        Path: The archive.

    """
    with zipfile.ZipFile(file, "w", method) as archive:
        archive.writestr("textures/tile/stone.png", b"x" * 500)
        archive.writestr("pack.json", b"{}")
    data = bytearray(file.read_bytes())
    # Spoil the packed bytes of the first entry, not the directory.
    for index in range(40, 70):
        data[index] ^= 0xA5
    file.write_bytes(bytes(data))
    return file


@pytest.mark.parametrize(
    "method", [zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA]
)
def test_a_damaged_archive_stream_is_a_broken_pack_not_a_crash(
    tmp_path: Path, method: int
) -> None:
    """Listing, opening and reading survive bad compressed data."""
    file = corrupt_zip(tmp_path / "bad.zip", method)
    assert [info.id for info in discover(tmp_path)] == ["bad.zip"]
    source, _ = open_pack(file)
    assert source.read("textures/tile/stone.png") is None
    open_stack(tmp_path, tmp_path, ["bad.zip"]).close()


def test_an_archive_from_a_newer_zip_version_is_a_broken_pack(
    tmp_path: Path,
) -> None:
    """The reader refuses versions it does not know; the pack list copes."""
    file = make_zip(tmp_path / "new.zip", {"textures/a.png": b"x"})
    data = bytearray(file.read_bytes())
    # The central directory entry says which version is needed to extract.
    data[data.rindex(b"PK\x01\x02") + 6] = 99
    file.write_bytes(bytes(data))
    info = open_pack(file)[1]
    assert not info.usable
    assert [found.id for found in discover(tmp_path)] == ["new.zip"]


@pytest.mark.parametrize(
    "meta",
    [
        b'{"format": 1e400}',
        b'{"format": NaN}',
        b'{"format": [1]}',
        b'{"name": [1], "description": {"a": 1}}',
        b"[" * 200_000,
        b"\xff\xfe",
    ],
)
def test_a_pack_json_that_cannot_be_read_keeps_the_pack_usable(
    tmp_path: Path, meta: bytes
) -> None:
    """A pack with odd metadata is still listed, under its file name."""
    folder = make_folder(
        tmp_path / "p", {"pack.json": meta, "textures/a.png": b"x"}
    )
    info = open_pack(folder)[1]
    assert info.usable
    assert info.name


def test_metadata_of_the_wrong_kind_costs_only_that_key(
    tmp_path: Path,
) -> None:
    """A bad `format` or `description` leaves the name; a bad file warns."""
    meta = b'{"name": "  Fancy\\n pack ", "format": "x", "description": ["a"]}'
    folder = make_folder(
        tmp_path / "p", {"pack.json": meta, "textures/a.png": b"x"}
    )
    info = open_pack(folder)[1]
    assert (info.name, info.description, info.warning) == (
        "Fancy pack",
        "",
        "",
    )
    folder = make_folder(
        tmp_path / "q", {"pack.json": b"{nope", "textures/a.png": b"x"}
    )
    info = open_pack(folder)[1]
    assert info.usable
    assert info.warning.startswith("Cannot read pack.json: ")
    folder = make_folder(
        tmp_path / "r",
        {"pack.json": b'{"format": 99}', "textures/a.png": b"x"},
    )
    assert "newer version" in open_pack(folder)[1].warning


def test_a_name_with_a_null_character_is_not_a_file(tmp_path: Path) -> None:
    """The file system would refuse it with an error; it is just missing."""
    folder = make_folder(tmp_path / "p", {"textures/a.png": b"x"})
    source, _ = open_pack(folder)
    assert clean("textures/a\0.png") is None
    assert source.read("textures/a\0.png") is None
    assert not source.exists("textures/a\0.png")


def test_pack_ids_cannot_escape_the_packs_folder(tmp_path: Path) -> None:
    """A setting naming a path is ignored."""
    make_folder(tmp_path / "outside", {"textures/a.png": b"x"})
    packs = tmp_path / "packs"
    packs.mkdir()
    assert open_stack(tmp_path, packs, ["../outside"]).pack_ids == ()


def test_zip_entries_cannot_escape(tmp_path: Path) -> None:
    """Names with `..` are never found."""
    file = make_zip(
        tmp_path / "evil.zip",
        {"textures/ok.png": b"1", "../textures/bad.png": b"2"},
    )
    source, _ = open_pack(file)
    assert source.read("textures/ok.png") == b"1"
    assert source.read("../textures/bad.png") is None


def test_discover_lists_folders_and_zips(tmp_path: Path) -> None:
    """Packs show with the name from `pack.json`."""
    make_folder(
        tmp_path / "Folder",
        {
            "pack.json": json.dumps({
                "name": "Nice",
                "description": "d",
            }).encode()
        },
    )
    make_zip(tmp_path / "z.zip", {"textures/a.png": b"1"})
    (tmp_path / "notes.txt").write_text("x")
    found = discover(tmp_path)
    assert [(i.id, i.name) for i in found] == [
        ("Folder", "Nice"),
        ("z.zip", "z"),
    ]
    assert discover(tmp_path / "missing") == []


def test_a_folder_with_a_dot_keeps_its_whole_name(tmp_path: Path) -> None:
    """A folder called "Faithful 1.5" is not "Faithful 1" plus an extension."""
    make_folder(tmp_path / "Faithful 1.5", {"textures/a.png": b"1"})
    make_zip(tmp_path / "Pack v2.1.zip", {"textures/a.png": b"1"})
    (tmp_path / "Bare.v2").mkdir()
    assert {i.id: i.name for i in discover(tmp_path)} == {
        "Faithful 1.5": "Faithful 1.5",
        "Pack v2.1.zip": "Pack v2.1",
        "Bare.v2": "Bare.v2",
    }


def test_textures_of_any_size_load_unblurred(
    tmp_path: Path, base: Path
) -> None:
    """A pack's picture keeps its size and its hard pixels."""
    pack = make_folder(
        tmp_path / "p", {"textures/tile/stone.png": png((3, 5), BLUE)}
    )
    stack = ResourceStack(base, [open_stack_entry(pack)])
    textures = TextureSource(stack)
    pixels = textures.load("tile/stone")
    assert pixels.shape == (5, 3, 4)
    assert tuple(pixels[0, 0]) == BLUE
    scaled = textures.load("tile/stone", size=(6, 10))
    assert {tuple(p) for p in scaled.reshape(-1, 4)} == {BLUE}
    assert textures.load("tile/sand").shape == (2, 2, 4)


def open_stack_entry(folder: Path) -> tuple[PackInfo, Source]:
    """Open one pack the way the settings do.

    Returns:
        tuple[PackInfo, Source]: Info and source.

    """
    source, info = open_pack(folder)
    return info, source


def test_a_broken_picture_in_a_pack_uses_the_games(
    tmp_path: Path, base: Path
) -> None:
    """Undecodable pictures fall back to the default."""
    pack = make_folder(tmp_path / "p", {"textures/tile/stone.png": b"junk"})
    textures = TextureSource(ResourceStack(base, [open_stack_entry(pack)]))
    assert tuple(textures.load("tile/stone")[0, 0]) == RED


def test_a_broken_picture_is_reported_with_its_pack_and_file(
    tmp_path: Path, base: Path
) -> None:
    """The stack remembers which file of which pack was not used."""
    pack = make_folder(tmp_path / "p", {"textures/tile/stone.png": b"junk"})
    stack = ResourceStack(base, [open_stack_entry(pack)])
    textures = TextureSource(stack)
    textures.load("tile/stone")
    textures.load("tile/stone")
    assert list(stack.faults) == [("p", "textures/tile/stone.png")]
    assert stack.faults["p", "textures/tile/stone.png"]


def png_claiming(width: int, height: int) -> bytes:
    """Make the start of a PNG that says it is `width` by `height`.

    Returns:
        bytes: A header with nothing behind it, as a small file that would
        take gigabytes to unpack.

    """
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", len(header))
        + b"IHDR"
        + header
        + b"\0\0\0\0"
    )


def test_a_picture_claiming_to_be_huge_is_not_unpacked(
    tmp_path: Path, base: Path
) -> None:
    """The header is read first; the game's own picture is used instead."""
    for size in ((30000, 30000), (1, 5000), (4096, 4096)):
        pack = make_folder(
            tmp_path / f"p{size[0]}x{size[1]}",
            {"textures/tile/stone.png": png_claiming(*size)},
        )
        textures = TextureSource(ResourceStack(base, [open_stack_entry(pack)]))
        assert tuple(textures.load("tile/stone")[0, 0]) == RED
    with pytest.raises(ValueError, match="too big"):
        check_size(png_claiming(30000, 30000))
    # A normal HD picture is fine.
    check_size(png_claiming(512, 512))
    check_size(b"not a png at all, but long enough to be looked at")


def test_a_garbage_picture_is_not_called_too_big() -> None:
    """A header that only starts like a PNG's is "not valid", with no size."""
    garbage = b"\x89PNG\r\n\x1a\n" + b"PK\x03\x04 garbage that is no chunk"
    with pytest.raises(ValueError, match="not a valid picture"):
        check_size(garbage)
    with pytest.raises(ValueError, match="not a valid picture"):
        check_size(png_claiming(0, 16))
    set_language("hu")
    assert (
        translate_line("This is not a valid picture") == "Ez nem érvényes kép"
    )


def test_a_bitmap_or_gif_claiming_to_be_huge_is_not_unpacked(
    tmp_path: Path, base: Path
) -> None:
    """A few bytes of BMP or GIF header cost gigabytes just the same."""
    bmp = (
        b"BM"
        + struct.pack("<IHHI", 54, 0, 0, 54)
        + struct.pack(
            "<IiiHHIIiiII", 40, 30000, -30000, 1, 24, 0, 0, 0, 0, 0, 0
        )
    )
    gif = (
        b"GIF89a" + struct.pack("<HHBBB", 30000, 30000, 0x80, 0, 0) + bytes(20)
    )
    for name, data in (("bmp", bmp), ("gif", gif)):
        with pytest.raises(ValueError, match="too big"):
            check_size(data)
        pack = make_folder(tmp_path / name, {"textures/tile/stone.png": data})
        textures = TextureSource(ResourceStack(base, [open_stack_entry(pack)]))
        assert tuple(textures.load("tile/stone")[0, 0]) == RED
    small = bmp.replace(
        struct.pack("<ii", 30000, -30000), struct.pack("<ii", 16, -16)
    )
    check_size(small)


def test_animations_come_whole_from_one_pack(
    tmp_path: Path, base: Path
) -> None:
    """A pack with another frame count is ignored; frames never mix."""
    short = make_folder(
        tmp_path / "short", {"textures/clip/0.png": png((2, 2), BLUE)}
    )
    full = make_folder(
        tmp_path / "full",
        {
            "textures/clip/0.png": png((2, 2), BLUE),
            "textures/clip/1.png": png((2, 2), BLUE),
        },
    )
    stack = ResourceStack(
        base, [open_stack_entry(short), open_stack_entry(full)]
    )
    textures = TextureSource(stack)
    keys = textures.frames("clip")
    assert keys == ["clip/0", "clip/1"]
    assert stack.faults == {
        ("short", "textures/clip"): "it has 1 of the 2 frames"
    }
    assert all(tuple(textures.load(k)[0, 0]) == BLUE for k in keys)
    only_short = TextureSource(ResourceStack(base, [open_stack_entry(short)]))
    assert all(
        tuple(only_short.load(k)[0, 0]) == RED
        for k in only_short.frames("clip")
    )


def test_audio_is_found_in_any_supported_format(
    tmp_path: Path, base: Path
) -> None:
    """Packs replace sounds and music; the game has no files to find."""
    pack = make_folder(
        tmp_path / "p",
        {"sounds/hit.wav": b"w", "music/day.ogg": b"o"},
    )
    stack = ResourceStack(base, [open_stack_entry(pack)])
    assert find_audio(stack, "sounds", "hit") == b"w"
    assert find_audio(stack, "music", "day") == b"o"
    assert find_audio(stack, "sounds", "break") is None
    assert find_audio(None, "sounds", "hit") is None


@pytest.fixture
def app(tmp_path: Path) -> Iterator[App]:
    """Open a hidden window that reads packs from a temporary folder.

    Yields:
        App: The application.

    """
    packs = tmp_path / "packs"
    tiles = path.TEXTURES_DIR / "tile"
    first = min(p.name for p in tiles.rglob("*.png"))
    make_folder(packs / "red", {f"textures/tile/{first}": png((16, 16), RED)})
    make_folder(packs / "blue", {f"textures/tile/{first}": png((7, 9), BLUE)})
    make_folder(packs / "bad", {"textures/mob/player/rig.json": b"{}"})
    try:
        application = App(
            Options(
                hidden=True,
                settings_file=tmp_path / "settings.json",
                worlds_dir=tmp_path / "worlds",
                resource_packs_dir=packs,
            )
        )
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


def test_packs_can_be_switched_while_running(app: App) -> None:
    """Turning packs on reloads the atlas; a broken pack is dropped."""
    assert [r.pack.id for r in pack_rows(app)] == ["bad", "blue", "red"]
    generation = app.assets.generation
    toggle_pack(app, "red")
    toggle_pack(app, "blue")
    assert app.settings.resource_packs == ["blue", "red"]
    assert app.assets.generation > generation
    move_pack(app, "blue", 1)
    assert app.settings.resource_packs == ["red", "blue"]
    assert [r.position for r in pack_rows(app)][:2] == [0, 1]
    toggle_pack(app, "bad")
    assert "bad" not in app.settings.resource_packs
    assert "bad" in app.resource_notice
    assert app.settings.resource_packs == ["red", "blue"]
    toggle_pack(app, "red")
    toggle_pack(app, "blue")
    assert app.settings.resource_packs == []
    assert np.all(app.assets.atlas.size)


def test_a_pack_can_replace_the_font(app: App) -> None:
    """Fonts come from the packs, by the file name the game uses."""
    font = app.ui.config.fonts[app.ui.font_name(app.settings.font)]
    assert font.file is not None
    data = (path.FONTS_DIR / font.file).read_bytes()
    make_folder(app.packs_dir / "font", {f"fonts/{font.file}": data})
    before = app.text
    size = before.measure("Hi", 16)
    assert isinstance(before.font_path, str)
    toggle_pack(app, "font")
    # Whatever holds the renderer sees the new font: it is the same object.
    assert app.text is before
    assert isinstance(app.text.font_path, bytes)
    assert app.text.measure("Hi", 16) == size
    toggle_pack(app, "font")
    assert isinstance(app.text.font_path, str)


def wav(seconds: float = 0.05) -> bytes:
    """Make a short silent sound file.

    Returns:
        bytes: WAV data, 22050 Hz mono.

    """
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(22050)
        file.writeframes(bytes(int(22050 * seconds) * 2))
    return out.getvalue()


def test_packs_replace_sounds_music_and_variants(
    tmp_path: Path, base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sound files of a pack are played in place of the made ones."""
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    pack = make_folder(
        tmp_path / "p",
        {
            "sounds/hit.wav": wav(),
            "sounds/hit2.wav": wav(0.1),
            "sounds/break.wav": b"not audio",
            "music/day.wav": wav(1),
        },
    )
    stack = ResourceStack(base, [open_stack_entry(pack)])
    audio = Audio(resources=stack)
    if not audio.sounds:
        pytest.skip("No audio device, not even a dummy one")
    assert len(audio.sounds["hit"]) == 2  # ruff: ignore[magic-value-comparison]
    # The made takes stay, the file is junk.
    assert audio.sounds["break"]
    assert "sounds/hit" in audio.replaced
    assert "sounds/break" not in audio.replaced
    # The plain `hit` of a pack also stands for the hit of every ground.
    assert len(audio.sounds["hit_wood"]) == len(audio.sounds["hit"])
    assert "sounds/hit_wood" in audio.replaced
    assert "sounds/break_wood" not in audio.replaced
    settings = Settings()
    audio.music("day", settings)
    assert "music/day" in audio.replaced
    audio.use_resources(None)
    assert not audio.replaced
    assert audio.sounds["hit"]  # the made takes are back
    assert audio.track is None


def test_reloading_shows_a_frame_before_it_holds_the_window_up(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The window says what it waits for, not stuck on the last frame."""
    events: list[str] = []
    monkeypatch.setattr(app.window, "swap", lambda: events.append("frame"))
    reload = app.assets.reload
    monkeypatch.setattr(
        app.assets,
        "reload",
        lambda tex: (events.append("reload"), reload(tex)),
    )
    app.reload_resources()
    assert events == ["frame", "reload"]


def test_reloading_sees_edited_files_and_icons_show(app: App) -> None:
    """Editing a pack and reloading changes the textures; icons load."""
    from sch5n.client.scenes.base import Scene  # ruff: ignore[import-outside-top-level]
    from sch5n.client.scenes.settings import Page, SettingsScene  # ruff: ignore[import-outside-top-level]

    key = next(
        p.relative_to(path.TEXTURES_DIR).with_suffix("").as_posix()
        for p in sorted((path.TEXTURES_DIR / "tile").rglob("*.png"))
    )
    pack = app.packs_dir / "red"
    (pack / "pack.png").write_bytes(png((4, 4), RED))
    file = pack / "textures" / f"{key}.png"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(png((16, 16), RED))
    toggle_pack(app, "red")
    assert tuple(app.assets.textures.load(key)[0, 0]) == RED
    file.write_bytes(png((16, 16), BLUE))
    app.reload_resources()
    assert tuple(app.assets.textures.load(key)[0, 0]) == BLUE
    scene = SettingsScene(app, Scene(app), page=Page.RESOURCES)
    assert "red" in scene.icons
    scene.reload_packs()
    assert "red" in scene.icons
    scene.on_exit()
    assert not scene.icons
    toggle_pack(app, "red")


def test_reloading_packs_keeps_the_keyboard_focus(app: App) -> None:
    """F5 and the Reload button leave the focus on the button it was on."""
    from sch5n.client.scenes.base import Scene  # ruff: ignore[import-outside-top-level]
    from sch5n.client.scenes.settings import Page, SettingsScene  # ruff: ignore[import-outside-top-level]

    scene = SettingsScene(app, Scene(app), page=Page.RESOURCES)
    stops = scene._stops()  # ruff: ignore[private-member-access]
    ids = [stop.id for stop in stops]
    assert {"reload", "row:0"} <= set(ids)
    for focused in ("reload", "row:0"):
        scene.focus.index = ids.index(focused)
        scene.reload_packs()
        stops = scene._stops()  # ruff: ignore[private-member-access]
        assert scene.focus.focused(stops) == focused
    scene.on_exit()


def test_a_garbage_pack_icon_is_left_out(
    app: App,
) -> None:
    """A `pack.png` that is no picture costs its icon, not the page."""
    from sch5n.client.scenes.base import Scene  # ruff: ignore[import-outside-top-level]
    from sch5n.client.scenes.settings import Page, SettingsScene  # ruff: ignore[import-outside-top-level]

    (app.packs_dir / "red" / "pack.png").write_bytes(png((4, 4), RED))
    other = app.packs_dir / "plain"
    (other / "textures").mkdir(parents=True, exist_ok=True)
    (other / "textures" / "a.png").write_bytes(png((2, 2), RED))
    junk = app.packs_dir / "junk"
    (junk / "textures").mkdir(parents=True, exist_ok=True)
    (junk / "textures" / "a.png").write_bytes(png((2, 2), RED))
    (junk / "pack.png").write_bytes(
        b"\x89PNG\r\n\x1a\n" + b"PK\x03\x04 garbage that is no chunk"
    )
    scene = SettingsScene(app, Scene(app), page=Page.RESOURCES)
    assert "junk" not in scene.icons
    assert "plain" not in scene.icons
    assert "red" in scene.icons
    scene.on_exit()


def test_a_pack_zipped_by_a_file_manager_is_found(tmp_path: Path) -> None:
    """The `__MACOSX` folder and `.DS_Store` beside the pack are ignored."""
    zipped = tmp_path / "mac.zip"
    with zipfile.ZipFile(zipped, "w") as archive:
        archive.writestr("mypack/textures/a.png", b"x")
        archive.writestr("__MACOSX/mypack/textures/._a.png", b"x")
        archive.writestr(".DS_Store", b"x")
    folder = tmp_path / "wrapped"
    (folder / "inner" / "textures").mkdir(parents=True)
    (folder / "inner" / "textures" / "a.png").write_bytes(b"x")
    (folder / ".DS_Store").write_bytes(b"x")
    for pack in (zipped, folder):
        source, info = open_pack(pack)
        assert info.usable, info.problem
        assert source.read("textures/a.png") == b"x"


def test_the_settings_say_which_file_of_which_pack_is_no_good(
    app: App,
) -> None:
    """Reloading names the pack and file; a failed pack is named, with why."""
    key = next(
        p.relative_to(path.TEXTURES_DIR).with_suffix("").as_posix()
        for p in sorted((path.TEXTURES_DIR / "tile").rglob("*.png"))
    )
    (app.packs_dir / "red" / "pack.json").write_text('{"name": "Reddish"}')
    file = app.packs_dir / "red" / "textures" / f"{key}.png"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(b"junk")
    toggle_pack(app, "red")
    assert app.resource_notice.startswith("Reddish: ")
    assert f"{key}.png" in app.resource_notice
    assert app.pack_faults()
    toggle_pack(app, "bad")
    assert app.resource_notice.startswith("Could not use bad: Rig: ")
    assert app.settings.resource_packs == ["red"]
    toggle_pack(app, "red")
    assert not app.resource_notice


def test_a_pack_deleted_while_on_does_not_block_moving_the_others(
    app: App,
) -> None:
    """The list the player sees is the one `move_pack` changes."""
    make_folder(app.packs_dir / "green", {"textures/tile/a.png": b"x"})
    app.update_settings(resource_packs=["red", "blue", "green"])
    shutil.rmtree(app.packs_dir / "blue")
    move_pack(app, "green", -1)
    assert app.settings.resource_packs == ["green", "red"]
    assert [r.pack.id for r in pack_rows(app)][:2] == ["green", "red"]


def test_a_long_pack_name_is_cut_in_the_list_and_whole_in_the_hint(
    app: App,
) -> None:
    """The settings page fits the name in its column, with the hint whole."""
    from sch5n.client.scenes.base import Scene  # ruff: ignore[import-outside-top-level]
    from sch5n.client.scenes.settings import Page, SettingsScene  # ruff: ignore[import-outside-top-level]

    name = "A very long pack name " * 4
    (app.packs_dir / "red" / "pack.json").write_text(
        json.dumps({"name": name, "description": "Mine"})
    )
    scene = SettingsScene(app, Scene(app), page=Page.RESOURCES)
    packs = {
        row.pack.id: (i, row.pack)
        for i, row in enumerate(scene.rows)
        if isinstance(row, PackRow)
    }
    index, red = packs["red"]
    shown = scene._pack_label(red)  # ruff: ignore[private-member-access]
    assert shown.endswith(("\u2026", "..."))
    whole = red.name
    assert len(shown) < len(whole)
    assert scene._row_hint(index) == f"{whole}: Mine"  # ruff: ignore[private-member-access]
    index, _blue = packs["blue"]
    assert not scene._row_hint(index)  # ruff: ignore[private-member-access]
    scene.on_exit()
