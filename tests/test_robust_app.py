# Copyright (c) 2026 Schunche
"""The app starts and stops with bad files, and tells the player."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import app as app_module
from sch5n.client.app import App, Options
from sch5n.client.render.text import TextStyle
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.window import WindowError

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

TWO = 2
ROOM = 150


def make_app(user: Path) -> App:
    """Open a hidden app with its settings and worlds under `user`.

    Returns:
        App: The application.

    """
    try:
        return App(
            Options(
                hidden=True,
                seed=0,
                settings_file=user / "settings.json",
                worlds_dir=user / "worlds",
            )
        )
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")


@pytest.fixture
def broken(tmp_path: Path) -> Iterator[App]:
    """Start the app on a settings file that is cut off.

    Yields:
        App: The application.

    """
    (tmp_path / "settings.json").write_text('{"window_width": 8')
    application = make_app(tmp_path)
    yield application
    application.release()


def test_a_cut_off_settings_file_shows_on_the_main_menu(
    broken: App, tmp_path: Path
) -> None:
    """The game starts on the defaults, keeps the file, and says so."""
    assert broken.settings.window_width == app_module.Settings().window_width
    assert (tmp_path / "settings.json.bad").read_text() == '{"window_width": 8'
    menu = MainMenu(broken)
    assert "settings.json.bad" in menu.problems
    assert not broken.notices
    broken.switch(menu)
    menu.update_layout()
    menu.render()
    broken.batch.flush()
    # Told once: the next menu has nothing to add.
    assert not MainMenu(broken).problems


@pytest.mark.parametrize("text", ["", "{", "[" * 200_000, "[]", '{"a;b": 1}'])
def test_a_start_map_that_cannot_be_read_still_gives_a_menu(
    tmp_path: Path, text: str
) -> None:
    """`--map` names a bad file: the backdrop is empty, the menu opens."""
    bad = tmp_path / "bad.json"
    bad.write_text(text)
    application = make_app(tmp_path)
    try:
        application.options = replace(application.options, map_path=bad)
        menu = MainMenu(application)
        application.switch(menu)
        menu.update_layout()
        menu.render()
        application.batch.flush()
        assert not menu.world.game.tilemap.bounds()
    finally:
        application.release()


def test_settings_that_cannot_be_saved_are_told_once(
    broken: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A full disk shows one notice, not one per change."""
    broken.notices.clear()
    monkeypatch.setattr(app_module, "save_settings", lambda *_: False)
    broken.update_settings(vsync=False)
    broken.update_settings(vsync=True)
    assert len(broken.notices) == 1
    assert "could not save" in broken.notices[0].lower()
    assert broken.settings.vsync is True
    monkeypatch.setattr(app_module, "save_settings", lambda *_: True)
    broken.update_settings(vsync=False)
    monkeypatch.setattr(app_module, "save_settings", lambda *_: False)
    broken.update_settings(vsync=True)
    assert len(broken.notices) == TWO


def test_closing_goes_on_after_a_step_fails(tmp_path: Path) -> None:
    """A failing exit callback does not keep the others from running."""
    application = make_app(tmp_path)
    ran: list[str] = []

    def fail() -> None:
        msg = "disk gone"
        raise OSError(msg)

    application.at_exit(lambda: ran.append("first"))
    application.at_exit(fail)
    application.release()
    assert ran == ["first"]


ODD_TEXTS = (
    "😀🎉 hello 👨‍👩‍👧‍👦 🇭🇺",
    "日本語のテキスト 한국어 中文",
    "مرحبا بالعالم שלום",
    "e" + chr(0x301) * 300,
    "a\u200bb‍c﻿d",
    "a\x00b\x07c\x1b[31md\x7f",
    "\ud800 lone \udfff",
    "".join(map(chr, (0x202E, 101, 118, 0x202C))),
    "w" * 3000,
    "",
    " " * 50,
)


def test_any_text_can_be_measured_fitted_and_drawn(tmp_path: Path) -> None:
    """Emoji, other scripts, controls, lone surrogates and huge texts."""
    application = make_app(tmp_path)
    try:
        text = application.text
        for odd in ODD_TEXTS:
            for size in (8, 16, 64):
                text.measure(odd, size)
                fitted = text.fit(odd, size, ROOM)
                assert text.measure(fitted, size)[0] <= ROOM or fitted == "..."
                text.draw(application.batch, odd, (5, 5), TextStyle(size))
        application.batch.flush()
    finally:
        application.release()


def test_fit_finds_what_trying_every_length_found(tmp_path: Path) -> None:
    """Halving gives the same text as cutting one character at a time."""
    application = make_app(tmp_path)
    try:
        text, size = application.text, 16

        def slowly(line: str, room: int) -> str:
            if text.measure(line, size)[0] <= room:
                return line
            for end in range(len(line), 0, -1):
                shown = f"{line[:end].rstrip()}..."
                if text.measure(shown, size)[0] <= room:
                    return shown
            return "..."

        for line in (
            "the quick brown fox jumps over the lazy dog",
            "iiii WWWW",
        ):
            for room in range(0, 400, 7):
                assert text.fit(line, size, room) == slowly(line, room)
    finally:
        application.release()
