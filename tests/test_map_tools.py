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
from sch5n.game.content import AIR
from sch5n.i18n import DEFAULT_LANGUAGE, set_language

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

SCREENS = [(400, 300), (360, 640), (640, 480), (800, 600), (1280, 720)]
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


def test_the_editor_says_what_changed_and_what_is_under_the_cursor(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Edits mark the title and status; saving clears them."""
    app.update_settings(language="en")
    editor = MapScene(app, tmp_path / "m.json", editing=True)
    editor.layout()
    monkeypatch.setattr(editor, "mouse_tile", lambda: (3, 4))
    monkeypatch.setattr(editor, "over_palette", lambda _pos: False)
    assert not editor.edited
    assert editor._hovered_name() is None  # ruff: ignore[private-member-access]
    block, variant = editor.palette[editor.selected]
    editor._edit(3, 4, AIR, 0)  # ruff: ignore[private-member-access]
    assert not editor.edited, "erasing air changes nothing"
    editor._edit(3, 4, block, variant)  # ruff: ignore[private-member-access]
    assert editor.edited
    assert editor._hovered_name() == editor._block_name(editor.selected)  # ruff: ignore[private-member-access]
    lines = " ".join(editor.status_lines())
    assert "Unsaved changes" in lines
    assert "Ctrl+S: save" in lines
    hovered = editor._hovered_name()  # ruff: ignore[private-member-access]
    assert hovered is not None
    assert hovered in lines
    editor.save()
    assert not editor.edited
    assert "Unsaved changes" not in " ".join(editor.status_lines())


def test_undo_takes_back_the_last_stroke(app: App, tmp_path: Path) -> None:
    """A stroke is undone whole, back to what was there."""
    app.update_settings(language="en")
    editor = MapScene(app, tmp_path / "m.json", editing=True)
    block, variant = editor.palette[editor.selected]
    editor._undo_stroke()  # ruff: ignore[private-member-access]
    assert editor.toast is not None
    assert editor.toast.text == "Nothing to undo"
    for x in range(3):
        editor._edit(x, 0, block, variant)  # ruff: ignore[private-member-access]
    editor._undo.append(editor._stroke)  # ruff: ignore[private-member-access]
    editor._stroke = []  # ruff: ignore[private-member-access]
    editor._edit(1, 0, AIR, 0)  # ruff: ignore[private-member-access]
    editor._undo_stroke()  # ruff: ignore[private-member-access]
    assert editor.tilemap.get(1, 0) == block
    editor._undo_stroke()  # ruff: ignore[private-member-access]
    assert len(editor.tilemap) == 0
    assert editor.toast.text == "Undone"


def test_undo_after_saving_marks_the_map_edited(
    app: App, tmp_path: Path
) -> None:
    """Undoing a saved stroke leaves the map unsaved, and says so."""
    app.update_settings(language="en")
    editor = MapScene(app, tmp_path / "m.json", editing=True)
    block, variant = editor.palette[editor.selected]
    editor._edit(0, 0, block, variant)  # ruff: ignore[private-member-access]
    editor.save()
    assert not editor.edited
    editor._undo_stroke()  # ruff: ignore[private-member-access]
    assert editor.unsaved
    assert editor.edited
    assert "Unsaved changes" in " ".join(editor.status_lines())


@pytest.mark.parametrize("language", ["en", "hu"])
def test_the_status_line_wraps_rather_than_cutting_the_position(
    app: App,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    language: str,
) -> None:
    """In a small window the position, zoom and tile count take lines."""
    app.update_settings(language=language)
    monkeypatch.setattr(app, "screen", (400, 300))
    editor = MapScene(app, tmp_path / "m.json", editing=True)
    editor.layout()
    lines = editor.status_lines()
    assert len(lines) > 1
    assert "..." not in lines[0], lines


def test_blocks_are_named_in_words(app: App, tmp_path: Path) -> None:
    """The palette shows `Oak Log`, not the block's id `oak_log`."""
    app.update_settings(language="en")
    editor = MapScene(app, tmp_path / "m.json", editing=True)
    names = {editor._block_name(i) for i in range(len(editor.palette))}  # ruff: ignore[private-member-access]
    assert "Dirt 1" in names
    assert not any("_" in name for name in names)


def test_the_status_counts_one_tile_in_the_singular(
    app: App, tmp_path: Path
) -> None:
    """`1 tile`, not `1 tiles`."""
    app.update_settings(language="en")
    editor = MapScene(app, tmp_path / "m.json", editing=True)
    assert "0 tiles" in " ".join(editor.status_lines())
    block, variant = editor.palette[editor.selected]
    editor._edit(0, 0, block, variant)  # ruff: ignore[private-member-access]
    assert "1 tile " in " ".join(editor.status_lines()) + " "
    assert "1 tiles" not in " ".join(editor.status_lines())
