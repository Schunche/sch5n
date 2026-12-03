# Copyright (c) 2026 Schunche
"""Menus and settings follow the language, at once."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.app import App, Options
from sch5n.client.keybinds import Action, Binding, Context
from sch5n.client.scenes.achievements import AchievementsScene
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.scenes.settings import (
    Option,
    OptionRow,
    Page,
    SettingsScene,
    option_value,
)
from sch5n.client.scenes.worlds import WorldsScene, last_played
from sch5n.client.window import WindowError
from sch5n.i18n import DEFAULT_LANGUAGE, load_catalog, set_language, tr
from sch5n.utility import path
from tests.test_render import click, show_row

if TYPE_CHECKING:
    from collections.abc import Iterator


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
    set_language(DEFAULT_LANGUAGE)


def test_catalog_has_the_text_of_the_screens() -> None:
    """The Hungarian catalog holds the main menu and the settings pages."""
    catalog = load_catalog("hu", path.DATA_DIR)
    for page in Page:
        assert page in catalog
    for option in Option:
        assert option in catalog
    for word in ("Singleplayer", "Multiplayer", "Settings", "Exit", "Back"):
        assert catalog[word] != word
    assert all(json.dumps(v) for v in catalog.values())


def test_main_menu_buttons_change_language(app: App) -> None:
    """The buttons are drawn in the language chosen, after a relayout."""
    app.update_settings(language="en")
    menu = MainMenu(app)
    assert [b.label for b in menu.buttons] == [
        "Singleplayer",
        "Multiplayer",
        "Settings",
        "Exit",
    ]
    app.update_settings(language="hu")
    menu.layout()
    assert [b.label for b in menu.buttons] == [
        "Egyjátékos",
        "Többjátékos",
        "Beállítások",
        "Kilépés",
    ]
    app.update_settings(language="en")


def test_settings_language_row_cycles_and_applies(app: App) -> None:
    """Clicking the Language row switches the whole screen at once."""
    app.update_settings(language="en")
    settings = SettingsScene(app, MainMenu(app), page=Page.INTERFACE)
    row = OptionRow(Option.LANGUAGE)
    assert row in settings.rows
    assert option_value(app, Option.LANGUAGE) == "English"
    index = show_row(settings, row)
    settings.on_event(click(settings.value_rect(index).center))
    assert app.settings.language == "hu"
    assert option_value(app, Option.LANGUAGE) == "Magyar"
    assert tr("Settings") == "Beállítások"
    assert settings.sidebar[0].label == "Videó"
    assert settings.message == "Nyelv: Magyar"
    index = show_row(settings, row)
    settings.on_event(click(settings.value_rect(index).center))
    assert app.settings.language == "en"
    assert settings.sidebar[0].label == "Video"


def test_other_screens_follow_the_language(app: App) -> None:
    """Worlds, achievements and key labels are translated when built."""
    app.update_settings(language="hu")
    worlds = WorldsScene(app, MainMenu(app))
    assert worlds.buttons[-1].label == "Vissza"
    achievements = AchievementsScene(app, MainMenu(app))
    assert achievements.buttons[-1].label == "Vissza"
    assert Action.JUMP.label == "Ugrás"
    assert Context.GAME.label == "Játék"
    assert Binding.key(32).label == "Szóköz"
    assert Binding.key(keys.KEY_LEFT).label == "Bal nyíl"
    assert last_played(0, 90) == "1 perce"
    assert last_played(0, 5) == "épp most"
    app.update_settings(language="en")
    assert Action.JUMP.label == "Jump"
    assert last_played(0, 90) == "1 minute ago"


def test_favorite_buttons_say_what_they_do_in_hungarian() -> None:
    """The button that takes a world out of the favorites is not "Levesz"."""
    set_language("hu")
    assert (tr("Fav"), tr("Unfav")) == ("Kedv.", "Kivesz")
