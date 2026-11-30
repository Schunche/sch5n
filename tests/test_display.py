# Copyright (c) 2026 Schunche
"""Display modes: windowed, borderless and exclusive fullscreen, no window."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import pytest

from sch5n.client.video import (
    DESKTOP,
    apply_display,
    chosen_mode,
    resolution_choices,
    resolution_text,
)
from sch5n.client.window import VideoMode
from sch5n.game.config import DisplayMode, Settings

WINDOW = (1000, 700)
DESKTOP_MODE = VideoMode(1920, 1080, 60)
MODES = [
    DESKTOP_MODE,
    VideoMode(1920, 1080, 144),
    VideoMode(1280, 720, 60),
    VideoMode(1280, 720, 120),
]


@dataclass
class FakeDisplay:
    """Stands in for a window's `Display`; xvfb cannot go fullscreen."""

    modes: list[VideoMode] = field(default_factory=lambda: list(MODES))
    desktop: VideoMode | None = DESKTOP_MODE
    calls: list[tuple[object, ...]] = field(default_factory=list)

    def desktop_mode(self) -> VideoMode | None:
        """Report the monitor's mode.

        Returns:
            VideoMode | None: The desktop mode, if the monitor has one.

        """
        return self.desktop

    def video_modes(self) -> list[VideoMode]:
        """List the monitor's modes.

        Returns:
            list[VideoMode]: The modes.

        """
        return self.modes

    def enter_borderless(self) -> None:
        """Note the call."""
        self.calls.append(("borderless",))

    def enter_exclusive(self, mode: VideoMode) -> None:
        """Note the call."""
        self.calls.append(("exclusive", mode))

    def leave_fullscreen(self, size: tuple[int, int]) -> None:
        """Note the call."""
        self.calls.append(("windowed", size))


def test_the_old_fullscreen_flag_becomes_exclusive_fullscreen() -> None:
    """Old settings files keep their fullscreen, which was exclusive."""
    old = Settings.model_validate({
        "fullscreen": True,
        "window_width": WINDOW[0],
    })
    assert old.display_mode is DisplayMode.EXCLUSIVE
    assert old.fullscreen_kind is DisplayMode.EXCLUSIVE
    assert old.window_width == WINDOW[0]
    windowed = Settings.model_validate({"fullscreen": False})
    assert windowed.display_mode is DisplayMode.WINDOWED
    assert windowed.fullscreen_kind is DisplayMode.BORDERLESS
    saved = json.loads(old.model_dump_json())
    assert "fullscreen" not in saved
    assert Settings.model_validate(saved) == old


def test_a_new_display_mode_wins_over_the_old_flag() -> None:
    """A file with both takes the newer setting."""
    both = Settings.model_validate({
        "fullscreen": True,
        "display_mode": "borderless",
    })
    assert both.display_mode is DisplayMode.BORDERLESS


def test_the_remembered_fullscreen_kind_is_a_fullscreen_mode() -> None:
    """F11 never switches to windowed by way of the remembered kind."""
    settings = Settings.model_validate({"fullscreen_kind": "windowed"})
    assert settings.fullscreen_kind is DisplayMode.BORDERLESS


def test_every_mode_is_applied_to_the_window() -> None:
    """Each display mode asks the window for the matching thing."""
    display = FakeDisplay()
    size = (1000, 700)
    base = Settings(window_width=size[0], window_height=size[1])
    apply_display(display, base)
    apply_display(
        display,
        base.model_copy(update={"display_mode": DisplayMode.BORDERLESS}),
    )
    apply_display(
        display,
        base.model_copy(update={"display_mode": DisplayMode.EXCLUSIVE}),
    )
    assert display.calls == [
        ("windowed", size),
        ("borderless",),
        ("exclusive", DESKTOP_MODE),
    ]


def test_exclusive_fullscreen_uses_the_chosen_resolution() -> None:
    """The mode the player picked is the one set on the monitor."""
    settings = Settings(
        display_mode=DisplayMode.EXCLUSIVE,
        fullscreen_width=1280,
        fullscreen_height=720,
        fullscreen_refresh=120,
    )
    display = FakeDisplay()
    apply_display(display, settings)
    assert display.calls == [("exclusive", VideoMode(1280, 720, 120))]


def test_a_missing_mode_falls_back_to_its_size_or_the_desktop() -> None:
    """Another monitor may not offer what was chosen."""
    display = FakeDisplay()
    same_size = Settings(
        fullscreen_width=1280, fullscreen_height=720, fullscreen_refresh=75
    )
    assert chosen_mode(display, same_size) == VideoMode(1280, 720, 120)
    unknown = Settings(
        fullscreen_width=800, fullscreen_height=600, fullscreen_refresh=60
    )
    assert chosen_mode(display, unknown) == DESKTOP_MODE
    assert chosen_mode(display, Settings()) == DESKTOP_MODE


def test_exclusive_without_a_monitor_is_borderless() -> None:
    """With no video modes known the window still goes fullscreen."""
    display = FakeDisplay(modes=[], desktop=None)
    apply_display(display, Settings(display_mode=DisplayMode.EXCLUSIVE))
    assert display.calls == [("borderless",)]


def test_the_resolutions_offered_start_with_the_desktop_mode() -> None:
    """The default is the desktop mode, then every mode of the monitor."""
    display = FakeDisplay()
    choices = resolution_choices(display)
    assert choices[0] == DESKTOP
    assert choices[1:] == [(m.width, m.height, m.refresh) for m in MODES]
    assert resolution_text(display, *DESKTOP) == (
        "Desktop (1920 x 1080 @ 60 Hz)"
    )
    assert resolution_text(display, 1280, 720, 120) == "1280 x 720 @ 120 Hz"


@pytest.mark.parametrize("mode", list(DisplayMode))
def test_display_modes_have_labels(mode: DisplayMode) -> None:
    """Every mode reads as plain text, and only windowed is not fullscreen."""
    assert mode.label
    assert mode.fullscreen is (mode is not DisplayMode.WINDOWED)
