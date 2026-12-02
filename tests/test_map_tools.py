# Copyright (c) 2026 Schunche
"""The map viewer and editor fit their windows, in both languages."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client.app import App, Options
from sch5n.client.scenes.map_tools import MapScene
from sch5n.client.window import WindowError
from sch5n.i18n import DEFAULT_LANGUAGE, set_language

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

SCREENS = [(360, 640), (640, 480), (800, 600), (1280, 720)]
"""Window sizes the editor is laid out for."""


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


@pytest.mark.parametrize("language", ["en", "hu"])
@pytest.mark.parametrize("screen", SCREENS, ids=lambda s: f"{s[0]}x{s[1]}")
def test_the_editor_fits_its_window(
    app: App,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    screen: tuple[int, int],
    language: str,
) -> None:
    """Palette, question, message and status line stay on screen."""
    app.update_settings(language=language)
    monkeypatch.setattr(app, "screen", screen)
    editor = MapScene(app, tmp_path / "m.json", editing=True)
    editor.layout()
    width, height = screen
    panel = editor.palette_panel()
    assert panel.x >= 0
    assert panel.y >= 0
    assert panel.right <= width
    assert panel.bottom <= height
    assert editor.panel.x >= 0
    assert editor.panel.right <= width
    assert editor.panel.bottom <= height
    for button in editor.buttons:
        shown = button.shown_label(app.text, app.ui)
        assert shown == button.label, button.id
    size = app.ui.font(14)
    for line in editor.status_lines():
        assert app.text.measure(line, size)[0] <= panel.x, line
    editor.save()
    assert editor.toast is not None
    size = app.ui.font(18)
    pad = 2 * app.ui.px(12)
    assert app.text.measure(editor.toast.text, size)[0] + pad <= width
    app.close_guard = None
