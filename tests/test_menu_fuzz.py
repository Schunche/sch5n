# Copyright (c) 2026 Schunche
"""Menus at phone and desktop sizes, and random input on them.

Through a hidden window, skipped without a display.
"""

# ruff: file-ignore[magic-value-comparison, suspicious-non-cryptographic-random-usage]

from __future__ import annotations

import random
from typing import TYPE_CHECKING
from unittest import mock

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.scenes.achievements import AchievementsScene
from sch5n.client.scenes.language import LanguageScene
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.scenes.multiplayer import MultiplayerScene
from sch5n.client.scenes.newworld import NewWorldScene
from sch5n.client.scenes.settings import Page, SettingsScene
from sch5n.client.scenes.worlds import WorldsScene
from sch5n.client.window import WindowError
from tests.ui_rig import (
    EXTREME_SIZES,
    SIZES,
    Rig,
    flaws,
    open_app,
    shown_buttons,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from sch5n.client.app import App
    from sch5n.client.scenes.base import Scene

SMALL = (480, 320)
"""The smallest window the menus are meant to fit in, below any phone."""
SCALES = (0.5, 1.0, 2.0, 3.0, 0)
LANGUAGES = ("en", "hu")
STEPS = 120
MENU_KEYS = (
    keys.KEY_TAB,
    keys.KEY_ENTER,
    keys.KEY_ESCAPE,
    keys.KEY_UP,
    keys.KEY_DOWN,
    keys.KEY_LEFT,
    keys.KEY_RIGHT,
    keys.KEY_SPACE,
    keys.KEY_BACKSPACE,
    keys.KEY_DELETE,
    keys.KEY_HOME,
    keys.KEY_END,
    keys.KEY_PAGE_DOWN,
)


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window.

    Yields:
        App: The application.

    """
    try:
        application = open_app(tmp_path_factory.mktemp("user"))
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


@pytest.mark.parametrize("language", LANGUAGES)
def test_menu_buttons_stay_apart_in_every_window(
    app: App, language: str
) -> None:
    """Every menu and settings page, from the minimum to a huge window."""
    app.update_settings(language=language)
    menu = MainMenu(app)
    app.scene = menu
    menu.on_enter()
    makers: dict[str, Callable[[], Scene]] = {
        "new world": lambda: NewWorldScene(app, menu, menu),
        "worlds": lambda: WorldsScene(app, menu),
        "multiplayer": lambda: MultiplayerScene(app, menu),
        "main menu": lambda: MainMenu(app),
        "achievements": lambda: AchievementsScene(app, menu),
        "language": lambda: LanguageScene(app, lambda: menu),
        **{
            f"settings {page.name.lower()}": lambda page=page: SettingsScene(
                app, back=menu, page=page
            )
            for page in Page
        },
    }
    rig = Rig(app)
    wrong: list[str] = []
    try:
        for size in dict.fromkeys((*SIZES, *EXTREME_SIZES, SMALL)):
            for scale in SCALES:
                rig.resize(size)
                app.update_settings(gui_scale=scale)
                for name, make in makers.items():
                    scene = make()
                    app.scene = scene
                    scene.on_enter()
                    scene.update_layout()
                    wrong += [
                        f"{name} {language} {size} {scale}: {flaw}"
                        for flaw in flaws(scene, app.screen)
                    ]
    finally:
        app.update_settings(gui_scale=1.0, language="en")
        rig.resize(SIZES[0])
    assert wrong == []


def test_random_input_on_the_menus_breaks_nothing(app: App) -> None:
    """Clicks, keys, typing, wheel, resizes and language changes."""
    rng = random.Random(1)
    app.quit = lambda: None  # ty: ignore[invalid-assignment]
    menu = MainMenu(app)
    app.scene = menu
    menu.on_enter()
    rig = Rig(app)
    wrong: list[str] = []

    def spot() -> tuple[float, float]:
        buttons = shown_buttons(rig.scene)
        if buttons and rng.random() < 0.5:
            x, y = rng.choice(buttons).rect.center
            return (x + rng.uniform(-3, 3), y + rng.uniform(-3, 3))
        width, height = app.screen
        return (rng.uniform(-10, width + 10), rng.uniform(-10, height + 10))

    try:
        for _ in range(STEPS):
            roll = rng.random()
            if roll < 0.4:
                rig.click(spot(), rng.choice([0, 0, 0, 1, 2]))
            elif roll < 0.6:
                rig.tap_key(rng.choice(MENU_KEYS), rng.choice([0, 0, 2]))
            elif roll < 0.7:
                rig.type_text("".join(rng.choices("abc éő/.1-", k=3)))
            elif roll < 0.8:
                rig.scroll(rng.choice([-3, -1, 1, 3]), spot())
            elif roll < 0.88:
                rig.resize(rng.choice(SIZES))
            elif roll < 0.94:
                app.update_settings(gui_scale=rng.choice(SCALES))
            else:
                app.update_settings(language=rng.choice(LANGUAGES))
            scene = rig.frame(rng.choice([1, 3]))
            wrong += [
                f"{type(scene).__name__} {app.screen}: {flaw}"
                for flaw in flaws(scene, app.screen)
            ]
    finally:
        app.update_settings(gui_scale=1.0, language="en")
        rig.resize(SIZES[0])
        scene = rig.scene
        scene.leave(save=False)
    assert wrong == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_field_label_stays_over_its_field(app: App, language: str) -> None:
    """A label longer than a phone's field is cut, not drawn off the window."""
    app.update_settings(language=language, gui_scale=1.0)
    rig = Rig(app)
    rig.resize((360, 640))
    scene = MultiplayerScene(app, MainMenu(app))
    app.scene = scene
    scene.on_enter()
    scene.update_layout()
    try:
        with mock.patch.object(app.text, "draw", wraps=app.text.draw) as draw:
            scene.render()
    finally:
        app.update_settings(language="en")
        rig.resize(SIZES[0])
    field = scene.address
    widths = [
        app.text.measure(call.args[1], call.args[3].size)[0]
        for call in draw.call_args_list
        if call.args[1].startswith(field.label[:8])
    ]
    assert widths
    assert max(widths) <= field.rect.w
