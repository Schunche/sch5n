# Copyright (c) 2026 Schunche
"""Drawing the sign box, and its less common keys."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from sch5n.client import keys
from sch5n.client.signbox import TEXT_SIZE, SignBox
from sch5n.client.style import Style
from sch5n.client.window import CharEvent, KeyEvent, ScrollEvent
from sch5n.game.content import load_ui
from sch5n.utility import path

SCREEN = (800, 600)
CHAR_WIDTH = 10
LINE_HEIGHT = 20
SHAPES = 3
"""Frame, field and caret."""


@pytest.fixture(scope="module")
def ui() -> Style:
    """Load the real GUI style.

    Returns:
        Style: The default theme.

    """
    config = load_ui(path.DATA_DIR)
    return Style(config, config.default_theme)


def text_renderer() -> MagicMock:
    """Make a text renderer measuring fixed width characters.

    Returns:
        MagicMock: The stand-in.

    """
    text = MagicMock()
    text.measure.side_effect = lambda s, _size: (
        len(s) * CHAR_WIDTH,
        LINE_HEIGHT,
    )
    return text


def test_a_closed_box_draws_nothing(ui: Style) -> None:
    """Nothing is queued before `start`."""
    batch, text = MagicMock(), text_renderer()
    SignBox().draw(batch, text, ui, SCREEN, caret=True)
    batch.shape.assert_not_called()
    assert SignBox().field_rect is None


def test_an_open_box_draws_frame_field_and_caret(ui: Style) -> None:
    """The frame, field and caret are shapes; the title and text are text."""
    box = SignBox()
    box.start((1, 1), "hello")
    batch, text = MagicMock(), text_renderer()
    box.draw(batch, text, ui, SCREEN, caret=True)
    assert box.field_rect is not None
    # Frame, field and caret.
    assert batch.shape.call_count == SHAPES
    assert text.draw.call_count == 2  # ruff: ignore[magic-value-comparison]
    assert text.measure.call_args_list[0].args[1] == ui.font(TEXT_SIZE)


def test_selection_and_no_caret(ui: Style) -> None:
    """A selection adds a highlight, and a hidden caret one shape less."""
    box = SignBox()
    box.start((1, 1), "hello")
    box.edit.handle_key(keys.KEY_A, keys.MOD_CONTROL, lambda: "")
    batch, text = MagicMock(), text_renderer()
    box.draw(batch, text, ui, SCREEN, caret=False)
    assert batch.shape.call_count == SHAPES
    box.edit.caret, box.edit.anchor = 2, 0
    batch2 = MagicMock()
    box.draw(batch2, text, ui, SCREEN, caret=True)
    assert batch2.shape.call_count == 4  # ruff: ignore[magic-value-comparison]


def test_the_box_fits_a_narrow_screen(ui: Style) -> None:
    """The width never exceeds the screen."""
    box = SignBox()
    box.start((0, 0))
    box.draw(MagicMock(), text_renderer(), ui, (200, 300), caret=False)
    assert box.field_rect is not None
    assert box.field_rect.w < 200  # ruff: ignore[magic-value-comparison]


def test_a_long_title_wraps_inside_the_box(ui: Style) -> None:
    """The title takes more lines instead of running past the frame."""
    box = SignBox()
    box.start((0, 0))
    batch, text = MagicMock(), text_renderer()
    box.draw(batch, text, ui, (300, 300), caret=False)
    frame = batch.shape.call_args_list[0].args[0]
    titles = [
        call.args[1] for call in text.draw.call_args_list if call.args[1]
    ]
    assert len(titles) > 1
    for line, call in zip(titles, text.draw.call_args_list, strict=False):
        assert call.args[2][0] + len(line) * CHAR_WIDTH <= frame[0] + frame[2]
    assert box.field_rect is not None
    assert box.field_rect.bottom <= frame[1] + frame[3]


def test_other_events_and_releases_are_ignored() -> None:
    """Releases and unrelated events change nothing; keypad Enter saves."""
    box = SignBox(title="Name", max_length=3)
    box.start((2, 2), "ab")
    release = KeyEvent(key=keys.KEY_ENTER, action=keys.RELEASE, mods=0)
    assert box.handle(release, lambda: "") is None
    assert box.open
    other = ScrollEvent(dx=0.0, dy=1.0)
    assert box.handle(other, lambda: "") is None
    box.handle(CharEvent(char="cde"), lambda: "")
    assert len(box.edit.text) <= 3  # ruff: ignore[magic-value-comparison]
    kp = KeyEvent(key=keys.KEY_KP_ENTER, action=keys.PRESS, mods=0)
    done = box.handle(kp, lambda: "")
    assert done is not None
    assert done[0] == (2, 2)


def test_clipboard_keys_reach_the_field() -> None:
    """Ctrl+V pastes the clipboard through the box."""
    box = SignBox()
    box.start((0, 0))
    paste = KeyEvent(key=keys.KEY_V, action=keys.PRESS, mods=keys.MOD_CONTROL)
    box.handle(paste, lambda: "pasted")
    assert box.edit.text == "pasted"


def test_a_long_line_scrolls_to_keep_the_caret_in_the_field(ui: Style) -> None:
    """The text does not run out of the box; the part with the caret shows."""
    box = SignBox()
    box.start((0, 0), "x" * 50 + "END")
    batch, text = MagicMock(), text_renderer()
    box.draw(batch, text, ui, (300, 300), caret=True)
    field = box.field_rect
    assert field is not None
    line = text.draw.call_args_list[-1]
    assert line.args[1].endswith("END")
    assert line.args[2][0] + len(line.args[1]) * CHAR_WIDTH <= field.right
    caret = batch.shape.call_args_list[-1].args[0]
    assert field.x <= caret[0] <= field.right
