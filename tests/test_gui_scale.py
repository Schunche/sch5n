# Copyright (c) 2026 Schunche
"""The GUI scale: settings migration, whole UI pixels, what fits a window."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from sch5n.client.hints import HUNGRY, NIGHT, Situation, pick
from sch5n.client.hud_layout import (
    auto_pixel,
    effective_pixel,
    fits,
    fitting_pixels,
)
from sch5n.client.style import Style
from sch5n.client.ui import SLOT_PIXELS, InventoryLayout
from sch5n.game.config import (
    MAX_GUI_PIXEL,
    MIN_GUI_PIXEL,
    Settings,
    gui_pixel,
    gui_scale_of,
)
from sch5n.game.content import load_ui
from sch5n.utility import path

if TYPE_CHECKING:
    from pathlib import Path

BIG_SCALE = 2.0
NEAR_SCALE = 1.33
WIDTH = 1000

COLUMNS, SLOTS = 10, 50
"""Shape of the player's inventory."""
WINDOWS = ((800, 600), (1024, 768), (1280, 720), (1920, 1080), (2560, 1440))


@pytest.fixture(scope="module")
def ui() -> Style:
    """Load the real GUI style.

    Returns:
        Style: The style from `ui.json` with its default theme.

    """
    config = load_ui(path.DATA_DIR)
    return Style(config, config.default_theme)


def test_the_old_default_size_becomes_automatic() -> None:
    """Players who never touched the size stay on the automatic scale."""
    assert Settings.model_validate({"gui_size": 24}).gui_scale is None
    assert Settings().gui_scale is None


@pytest.mark.parametrize(
    ("size", "scale"), [(16, 0.67), (20, 1.0), (28, 1.33), (32, 1.33)]
)
def test_old_sizes_become_the_nearest_scale(size: int, scale: float) -> None:
    """Old pixel sizes move to the scale with the closest slot size."""
    settings = Settings.model_validate({"gui_size": size})
    assert settings.gui_scale == scale
    assert "gui_size" not in settings.model_dump()


def test_a_new_scale_wins_over_an_old_size() -> None:
    """A file with both, like one edited by hand, keeps the scale."""
    settings = Settings.model_validate({
        "gui_size": 16,
        "gui_scale": BIG_SCALE,
    })
    assert settings.gui_scale == pytest.approx(BIG_SCALE)


def test_old_settings_files_load_and_save_without_the_size(
    tmp_path: Path,
) -> None:
    """A settings file with `gui_size` loads, and saves with `gui_scale`."""
    old = tmp_path / "settings.json"
    old.write_text(json.dumps({"window_width": WIDTH, "gui_size": 32}))
    settings = Settings.model_validate_json(old.read_text())
    assert settings.window_width == WIDTH
    saved = json.loads(settings.model_dump_json())
    assert saved["gui_scale"] == pytest.approx(NEAR_SCALE)
    assert "gui_size" not in saved


@pytest.mark.parametrize(
    ("asked", "kept"), [(0.1, 0.67), (1.4, 1.33), (1.0, 1.0), (50.0, 4.0)]
)
def test_scales_snap_to_whole_ui_pixels(asked: float, kept: float) -> None:
    """Only scales that make a UI pixel whole screen pixels exist."""
    assert Settings(gui_scale=asked).gui_scale == kept


def test_every_scale_is_a_whole_pixel_and_back() -> None:
    """A scale and the pixel it gives name each other."""
    for pixel in range(MIN_GUI_PIXEL, MAX_GUI_PIXEL + 1):
        assert gui_pixel(gui_scale_of(pixel)) == pixel


def test_automatic_scale_follows_the_height() -> None:
    """The automatic pixel grows with the window, and is never below 3."""
    assert [auto_pixel(h) for h in (480, 600, 720, 1080, 1440)] == [
        3,
        3,
        3,
        4,
        6,
    ]


@pytest.mark.parametrize("window", WINDOWS)
def test_what_is_chosen_fits_the_window(
    window: tuple[int, int], ui: Style
) -> None:
    """Every size offered, and the automatic one, fits; bigger ones clamp."""
    room = fitting_pixels(window, (COLUMNS, SLOTS), ui)
    assert room == sorted(room)
    for pixel in room:
        layout = InventoryLayout.create(COLUMNS, SLOTS, ui, pixel)
        assert layout.slot_size == SLOT_PIXELS * pixel
        assert fits(window, layout, pixel, ui.outer_padding)
    auto = effective_pixel(None, window, (COLUMNS, SLOTS), ui)
    assert auto in room
    huge = effective_pixel(MAX_GUI_PIXEL, window, (COLUMNS, SLOTS), ui)
    assert huge == room[-1]


def test_a_bigger_window_offers_more_scales(ui: Style) -> None:
    """The big scales need a big window; the smallest always exists."""
    small = fitting_pixels((800, 600), (COLUMNS, SLOTS), ui)
    large = fitting_pixels((2560, 1440), (COLUMNS, SLOTS), ui)
    assert small[0] == MIN_GUI_PIXEL
    assert len(large) > len(small)
    assert fitting_pixels((200, 100), (COLUMNS, SLOTS), ui) == [MIN_GUI_PIXEL]


def test_survival_tips_stay_quiet_where_nothing_can_hurt() -> None:
    """Hunger and night tips are for survival games only."""
    hungry = Situation(
        seconds_played=100.0,
        night=True,
        deaths=0,
        armed=False,
        hungry=True,
    )
    assert pick(hungry) in {HUNGRY, NIGHT}
    creative = Situation(
        seconds_played=100.0,
        night=True,
        deaths=0,
        armed=False,
        hungry=True,
        survival=False,
    )
    assert pick(creative) not in {HUNGRY, NIGHT}


def test_ten_hotbar_slots_fit_a_phone_sized_window(ui: Style) -> None:
    """In a 360 px wide window the gaps shrink, so the last slot shows."""
    width = 360
    roomy = InventoryLayout.create(COLUMNS, SLOTS, ui, MIN_GUI_PIXEL)
    assert roomy.bounds(hotbar_only=True).right > width
    tight = InventoryLayout.create(
        COLUMNS, SLOTS, ui, MIN_GUI_PIXEL, room=width
    )
    assert tight.bounds(hotbar_only=True).right <= width
    assert tight.padding > 2 * tight.border
    # A window with room keeps the usual gaps.
    wide = InventoryLayout.create(COLUMNS, SLOTS, ui, MIN_GUI_PIXEL, room=800)
    assert wide.padding == roomy.padding
