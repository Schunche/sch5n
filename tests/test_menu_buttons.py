# Copyright (c) 2026 Schunche
"""Buttons sized to their labels: the shared layout helpers, no window."""

from __future__ import annotations

import pytest

from sch5n.client.style import BUTTON_LABEL_PADDING, Style
from sch5n.client.ui import (
    GAP,
    ButtonSpec,
    Justify,
    RowArea,
    StackArea,
    block_height,
    button_row,
    button_stack,
    fitted_width,
    footer_buttons,
    group_width,
    specs,
)
from sch5n.game.content import load_ui
from sch5n.utility import path

GLYPH = 8
"""Width of a character of the stand-in font."""
SCREEN = 800
LEFT = 10
"""Where rooms start in the tests."""
FIRST_ROW = 3
"""Buttons of the first of two rows that hold five."""
ROOM = 100
SPACING = 48
FOOTER_TOP = 400
STACK_LEFT = 20


class FakeText:
    """Measures text as a monospaced font would."""

    @staticmethod
    def measure(text: str, size: int) -> tuple[int, int]:
        """Measure a string.

        Returns:
            tuple[int, int]: Width and height.

        """
        return (len(text) * GLYPH, size)


@pytest.fixture(scope="module")
def ui() -> Style:
    """Load the real GUI style.

    Returns:
        Style: The style from `ui.json`.

    """
    config = load_ui(path.DATA_DIR)
    return Style(config, config.default_theme)


def need(label: str) -> int:
    """Width a label asks for.

    Returns:
        int: Text and padding.

    """
    return len(label) * GLYPH + 2 * BUTTON_LABEL_PADDING


def test_a_button_is_as_wide_as_its_label_needs(ui: Style) -> None:
    """Long labels get room; short ones get the standard width."""
    text = FakeText()
    long = "Quit Without Saving"
    assert need(long) > ui.button.width
    assert fitted_width(text, [long], ui) == need(long)
    assert fitted_width(text, ["OK"], ui) == ui.button.width
    assert fitted_width(text, ["OK"], ui, 40) == need("OK")


def test_a_group_is_as_wide_as_its_widest_button_or_other_label(
    ui: Style,
) -> None:
    """Toggles are wide enough for every value, so they never resize."""
    group = [
        ButtonSpec("a", "Mode: Survival", ("Mode: Creative",)),
        ButtonSpec("b", "Terrain"),
    ]
    assert group_width(FakeText(), group, ui) == need("Mode: Creative")


def test_a_row_has_equal_buttons_and_is_centered(ui: Style) -> None:
    """Buttons of a row line up; the row sits in the middle of its room."""
    row = button_row(
        specs([("a", "Create"), ("b", "A longer label")]),
        FakeText(),
        ui,
        RowArea(0, 50, SCREEN),
    )
    assert {b.rect.w for b in row} == {need("A longer label")}
    assert row[0].rect.x == pytest.approx(SCREEN - row[-1].rect.right)
    assert {b.rect.y for b in row} == {50}
    assert all(b.rect.h == ui.button.height for b in row)


def test_a_row_can_start_at_either_end(ui: Style) -> None:
    """Rows are left aligned, or right aligned, on request."""
    group = specs([("a", "One"), ("b", "Two")])
    left = button_row(
        group, FakeText(), ui, RowArea(LEFT, 0, SCREEN, Justify.START)
    )
    right = button_row(
        group, FakeText(), ui, RowArea(LEFT, 0, SCREEN, Justify.END)
    )
    assert left[0].rect.x == LEFT
    assert right[-1].rect.right == pytest.approx(LEFT + SCREEN)


def test_a_row_that_does_not_fit_wraps_evenly(ui: Style) -> None:
    """Five buttons in room for four make rows of three and two."""
    group = specs([(str(i), "Quit Without Saving") for i in range(5)])
    each = need("Quit Without Saving")
    room = 4 * each + 3 * GAP
    row = button_row(group, FakeText(), ui, RowArea(0, 0, room))
    assert [b.rect.y for b in row].count(0) == FIRST_ROW
    assert block_height(row) == 2 * ui.button.height + GAP
    assert all(b.rect.right <= room for b in row)
    assert {b.rect.w for b in row} == {each}


def test_a_stretched_row_fills_its_room(ui: Style) -> None:
    """Stretching is only for layouts that ask for it."""
    group = specs([("a", "A"), ("b", "B")])
    row = button_row(
        group, FakeText(), ui, RowArea(ROOM, 0, 3 * ROOM, stretch=True)
    )
    assert row[0].rect.x == ROOM
    assert row[-1].rect.right == pytest.approx(4 * ROOM)
    assert row[0].rect.w == row[1].rect.w


def test_buttons_never_outgrow_a_narrow_room(ui: Style) -> None:
    """A room narrower than a label squeezes the buttons (labels shorten)."""
    row = button_row(
        specs([("a", "Quit Without Saving")]),
        FakeText(),
        ui,
        RowArea(0, 0, ROOM),
    )
    assert row[0].rect.w == ROOM


def test_a_stack_has_equal_buttons_one_below_the_other(ui: Style) -> None:
    """Menu buttons line up, as wide as the longest label asks for."""
    stack = button_stack(
        specs([("a", "Singleplayer"), ("b", "Exit")]),
        FakeText(),
        ui,
        StackArea(STACK_LEFT, 30, minimum=160),
    )
    assert {b.rect.w for b in stack} == {max(160, need("Singleplayer"))}
    assert stack[1].rect.y - stack[0].rect.y == ui.button.height + GAP
    assert stack[0].rect.x == STACK_LEFT
    spaced = button_stack(
        specs([("a", "A"), ("b", "B")]),
        FakeText(),
        ui,
        StackArea(0, 0, width=90, spacing=SPACING, height=40),
    )
    assert spaced[1].rect.y == SPACING
    assert {(b.rect.w, b.rect.h) for b in spaced} == {(90, 40)}


def test_the_footer_is_a_row_in_the_middle_of_the_screen(ui: Style) -> None:
    """Back, and the like, sit centered under the panel."""
    (back,) = footer_buttons(
        [ButtonSpec("back", "Back")], FakeText(), ui, SCREEN, FOOTER_TOP
    )
    assert back.rect.center[0] == pytest.approx(SCREEN / 2)
    assert back.rect.y == FOOTER_TOP
    assert back.rect.w == ui.button.width


def test_a_pixel_font_never_touches_the_button_it_is_in(ui: Style) -> None:
    """At the smallest scale the font cannot shrink, so the buttons grow."""
    scale, step = ui.scale, ui.font_step
    ui.scale, ui.font_step = 2 / 3, 20.0
    try:
        font = ui.font(ui.button.font_size)
        assert font > ui.px(ui.button.font_size)
        pad = ui.button_padding()
        assert ui.button_height() >= font + 2 * pad
        assert ui.field_height() >= ui.button_height()
        assert ui.fit_height(40) >= font + 2 * pad
        ui.scale, ui.font_step = 1.0, 0.0
        assert ui.button_height() == ui.button.height
    finally:
        ui.scale, ui.font_step = scale, step
