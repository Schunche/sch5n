# Copyright (c) 2026 Schunche
"""Menus grow with the GUI scale, not only their borders."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client.app import App, Options
from sch5n.client.hud_layout import factor
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.scenes.settings import SettingsScene
from sch5n.client.style import Style
from sch5n.client.ui import (
    GAP,
    StackArea,
    TableLayout,
    button_stack,
    fitted_width,
    specs,
)
from sch5n.client.window import WindowError
from sch5n.game.content import load_ui
from sch5n.utility import path

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.scenes.base import Scene
    from sch5n.math.rect import Rect

SCREEN = (1920, 1080)
"""A window with room for every scale checked."""
SCALES = (4 / 3, 2.0)
SLACK = 2
"""Pixels a scaled size may be off by, from rounding its parts."""


class Glyphs:
    """Measures text as 8 by 16 pixels a character at size 16."""

    def measure(  # ruff: ignore[no-self-use]
        self, text: str, size: int
    ) -> tuple[int, int]:
        """Measure text.

        Returns:
            tuple[int, int]: Width and height.

        """
        return (len(text) * size // 2, size)


@pytest.fixture
def ui() -> Style:
    """Load the real GUI style.

    Returns:
        Style: The style from `ui.json`.

    """
    config = load_ui(path.DATA_DIR)
    return Style(config, config.default_theme)


def test_px_scales_sizes_meant_for_100_percent(ui: Style) -> None:
    """Sizes grow with the scale and never vanish."""
    size = 16
    assert ui.px(size) == size
    ui.scale = 2.0
    assert ui.px(size) == 2 * size
    assert ui.px(7) == 2 * 7
    ui.scale = 0.67
    assert ui.px(1) == 1
    assert ui.px(0) == 0


@pytest.mark.parametrize("scale", SCALES)
def test_buttons_grow_with_the_scale(ui: Style, scale: float) -> None:
    """Width, height, gaps and the label room all scale together."""
    group = specs([("a", "Singleplayer"), ("b", "Exit")])

    def column() -> list[Rect]:
        width = fitted_width(Glyphs(), [s.label for s in group], ui)
        area = StackArea(0, 0, width=width)
        return [b.rect for b in button_stack(group, Glyphs(), ui, area)]

    small = column()
    ui.scale = scale
    big = column()
    for before, after in zip(small, big, strict=True):
        assert after.w == pytest.approx(before.w * scale, abs=SLACK)
        assert after.h == pytest.approx(before.h * scale, abs=SLACK)
        assert after.y == pytest.approx(before.y * scale, abs=SLACK)
    assert big[1].y - big[0].bottom == ui.px(GAP)


@pytest.mark.parametrize("scale", SCALES)
def test_tables_grow_with_the_scale(scale: float) -> None:
    """Settings tables get wider columns at a bigger scale."""
    small = TableLayout.centered(3, SCREEN, 0, 500)
    big = TableLayout.centered(3, SCREEN, 0, 500, scale=scale)
    assert big.cell_width == pytest.approx(small.cell_width * scale, abs=1)
    assert big.label_width == pytest.approx(small.label_width * scale, abs=4)
    assert big.area.w == pytest.approx(small.area.w * scale, abs=1)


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


def test_the_app_hands_the_scale_to_the_style(app: App) -> None:
    """Whatever scale is in use, menus are told about it."""
    for scale in (None, 1.0, 1.33):
        app.update_settings(gui_scale=scale)
        assert app.ui.scale == factor(app.batch.ui_pixel)
    app.update_settings(gui_scale=None)


def buttons_at(app: App, scene: Scene, scale: float) -> list[Rect]:
    """Lay a scene out at a scale.

    Returns:
        list[Rect]: Where its buttons are.

    """
    app.ui.scale = scale
    scene.update_layout()
    return [b.rect for b in scene.buttons]


@pytest.mark.parametrize("scene_type", [MainMenu, SettingsScene])
def test_menu_screens_grow_with_the_scale(
    app: App, scene_type: type[Scene]
) -> None:
    """Buttons are bigger at 200% than at 100%: not only their borders."""
    real, kept = app.screen, app.ui.scale
    app.screen = SCREEN
    try:
        scene = (
            MainMenu(app)
            if scene_type is MainMenu
            else SettingsScene(app, back=MainMenu(app))
        )
        small = buttons_at(app, scene, 1.0)
        big = buttons_at(app, scene, 2.0)
    finally:
        app.screen, app.ui.scale = real, kept
    for before, after in zip(small, big, strict=True):
        assert after.h == pytest.approx(before.h * 2, abs=SLACK)
        assert after.w >= before.w * 2 - SLACK
