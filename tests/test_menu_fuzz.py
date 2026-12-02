# Copyright (c) 2026 Schunche
"""Menus at phone and desktop sizes, and random input on them.

Through a hidden window, skipped without a display.
"""

# ruff: file-ignore[magic-value-comparison, suspicious-non-cryptographic-random-usage]

from __future__ import annotations

import random
from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.scenes.multiplayer import MultiplayerScene
from sch5n.client.scenes.newworld import NewWorldScene
from sch5n.client.scenes.worlds import WorldsScene
from sch5n.client.window import WindowError
from tests.ui_rig import SIZES, Rig, open_app

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from sch5n.client.app import App
    from sch5n.client.scenes.base import Scene
    from sch5n.client.ui import Button

SCALES = (0.5, 1.0, 2.0, 3.0, 0)
LANGUAGES = ("en", "hu")
STEPS = 120
SLACK = 0.5
"""Pixels of slack for sizes that are not whole."""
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


def shown_buttons(scene: Scene) -> list[Button]:
    """List the buttons a scene has laid out.

    Returns:
        list[Button]: Those with a size.

    """
    buttons: list[Button] = getattr(scene, "buttons", [])
    return [b for b in buttons if b.rect.w > 0]


def flaws(scene: Scene, screen: tuple[int, int]) -> list[str]:
    """Find buttons off the window or over each other.

    Returns:
        list[str]: What is wrong, if anything.

    """
    width, height = screen
    buttons = shown_buttons(scene)
    found = [
        f"{b.id} off the window: {b.rect}"
        for b in buttons
        if b.rect.x < -SLACK
        or b.rect.y < -SLACK
        or b.rect.right > width + SLACK
        or b.rect.bottom > height + SLACK
    ]
    found += [
        f"{a.id} over {b.id}"
        for i, a in enumerate(buttons)
        for b in buttons[i + 1 :]
        if a.rect.collides(b.rect)
    ]
    return found


@pytest.mark.parametrize("language", LANGUAGES)
def test_menu_buttons_stay_apart_in_every_window(
    app: App, language: str
) -> None:
    """New world, worlds and multiplayer, from a phone to a desktop."""
    app.update_settings(language=language)
    menu = MainMenu(app)
    app.scene = menu
    menu.on_enter()
    makers: dict[str, Callable[[], Scene]] = {
        "new world": lambda: NewWorldScene(app, menu, menu),
        "worlds": lambda: WorldsScene(app, menu),
        "multiplayer": lambda: MultiplayerScene(app, menu),
    }
    rig = Rig(app)
    wrong: list[str] = []
    try:
        for size in SIZES:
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
