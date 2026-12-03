# Copyright (c) 2026 Schunche
"""How notices reach the player: wrapping, stacking, wording."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client.app import App, Options
from sch5n.client.scenes.menu import MainMenu, join_sentences
from sch5n.client.scenes.play import NOTICE_LINES, PlayScene
from sch5n.client.window import WindowError
from sch5n.i18n import set_language, tr

if TYPE_CHECKING:
    from collections.abc import Iterator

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
