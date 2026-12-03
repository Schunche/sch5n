# Copyright (c) 2026 Schunche
"""How notices reach the player: wrapping, stacking, wording."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client.app import App, Options
from sch5n.client.scenes.menu import MainMenu, join_sentences
from sch5n.client.scenes.play import ERROR_HOLD_TICKS, NOTICE_LINES, PlayScene
from sch5n.client.window import WindowError
from sch5n.i18n import set_language, tr
from tests.ui_rig import EXTREME_SIZES, Rig, open_app

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

LONG = (
    "Could not open to LAN: Address already in use. A firewall or "
    "security program may be blocking the game."
)


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window with its own settings file.

    Yields:
        App: The application.

    """
    user = tmp_path_factory.mktemp("user")
    try:
        application = App(
            Options(
                hidden=True,
                seed=0,
                settings_file=user / "settings.json",
                worlds_dir=user / "worlds",
            )
        )
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


@pytest.mark.parametrize("language", ["en", "hu"])
def test_a_long_notice_wraps_instead_of_being_cut(
    app: App, language: str
) -> None:
    """The reason and what to do are all there, on up to three lines."""
    set_language(language)
    play = PlayScene.singleplayer(app)
    app.switch(play)
    play.show_notice(tr(LONG) if language == "hu" else LONG)
    play.tick()
    plan = play.hud_plan()
    area = plan.flow["notice"]
    rows = plan.flow_rows["notice"]
    assert 1 < rows <= NOTICE_LINES
    lines = play._notice_lines(area.w, rows)  # ruff: ignore[private-member-access]
    assert len(lines) == rows
    assert " ".join(lines) == play.notice
    size = play._notice_size  # ruff: ignore[private-member-access]
    assert all(app.text.measure(line, size)[0] <= area.w for line in lines)


def test_an_error_is_not_hidden_by_a_newer_notice(app: App) -> None:
    """A failed save stays up a while; a notice meanwhile follows it."""
    set_language("en")
    play = PlayScene.singleplayer(app)
    app.switch(play)
    app.audio.played.clear()
    play.show_notice("Could not save Home", error=True)
    assert list(app.audio.played) == ["deny"]
    play.show_notice("Your inventory is full")
    assert play.notice == "Could not save Home"
    for _ in range(ERROR_HOLD_TICKS):
        play.tick()
    assert play.notice == "Your inventory is full"
    play.show_notice("Out of reach")
    assert play.notice == "Out of reach"


def test_a_short_notice_stays_on_one_line(app: App) -> None:
    """Nothing changes for the usual few words."""
    play = PlayScene.singleplayer(app)
    app.switch(play)
    play.show_notice(tr("Out of reach"))
    play.tick()
    assert play.hud_plan().flow_rows["notice"] == 1


def test_sentences_in_a_row_are_each_ended() -> None:
    """A notice before a problem line does not run into it."""
    assert join_sentences("Saved Home", "Could not save the settings.") == (
        "Saved Home. Could not save the settings."
    )
    assert join_sentences("", "One.") == "One."
    assert join_sentences("Saved Home", "") == "Saved Home"


def test_the_menu_notice_is_gone_after_leaving_the_menu(app: App) -> None:
    """Back from another screen, last game's news is not shown again."""
    menu = MainMenu(app, notice="Saved Home")
    menu.problems = "Something."
    menu.on_button(None)
    assert menu.notice
    menu.on_button("settings")
    assert not menu.notice
    assert not menu.problems


def test_the_menu_notice_stays_on_the_screen_in_a_low_window(
    tmp_path: Path,
) -> None:
    """Lines that do not fit under the buttons are cut, not drawn off."""
    try:
        small = open_app(tmp_path)
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    try:
        menu = MainMenu(small, notice="Saved Home")
        menu.problems = (
            "Pack: stone.png and 12 more cannot be used (Unsupported image "
            "format); the game's own are used. Could not save the settings "
            "to settings.json: they are lost when the game closes."
        )
        small.scene = menu
        rig = Rig(small)
        for size in (*EXTREME_SIZES, (640, 360), (800, 480)):
            rig.resize(size)
            rig.frames(2)
            lines, top, step = menu.notice_lines()
            assert lines
            assert top + (len(lines) - 1) * step <= small.screen[1], size
    finally:
        small.release()
