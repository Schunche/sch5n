# Copyright (c) 2026 Schunche
"""Video options offered in the settings screen."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from sch5n.client.window import VideoMode
from sch5n.game.config import DisplayMode
from sch5n.i18n import tr

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sch5n.game.config import Settings

WINDOW_SIZES: tuple[tuple[int, int], ...] = (
    (1024, 576),
    (1280, 720),
    (1600, 900),
    (1920, 1080),
    (2560, 1440),
    (3840, 2160),
)
FPS_LIMITS: tuple[int, ...] = (30, 60, 75, 120, 144, 165, 240, 0)
"""Frame caps used when vsync is off. 0 means unlimited."""


def cycle[T](options: Sequence[T], current: T, step: int) -> T:
    """Option `step` places after `current`, wrapping around.

    A value that is not an option counts as sitting before the first
    larger option, so stepping from it moves to a neighbour.

    Returns:
        T: The chosen option.

    """
    if current in options:
        index = options.index(current)
        return options[(index + step) % len(options)]
    # Insert the custom value in order, then step from it.
    ordered = sorted({*options, current}, key=_sort_key)
    index = ordered.index(current)
    return (
        ordered[(index + step) % len(ordered)] if len(ordered) > 1 else current
    )


def _sort_key(value: object) -> tuple[float, ...]:
    if isinstance(value, tuple):
        return tuple(float(v) for v in value)
    if value == 0:  # Unlimited sorts last.
        return (float("inf"),)
    return (float(value),)  # type: ignore[arg-type]


def fps_label(limit: int) -> str:
    """Text for a frame cap.

    Returns:
        str: E.g. `60 FPS` or `Unlimited`.

    """
    return tr("Unlimited") if limit <= 0 else f"{limit} FPS"


DESKTOP: tuple[int, int, int] = (0, 0, 0)
"""The resolution setting that follows the monitor's desktop mode."""


class DisplayWindow(Protocol):
    """What the display modes need of a window; tests can fake it."""

    def desktop_mode(self) -> VideoMode | None:
        """Get the mode the monitor runs at now."""
        ...

    def video_modes(self) -> list[VideoMode]:
        """List the modes the monitor offers."""
        ...

    def enter_borderless(self) -> None:
        """Cover the monitor with an undecorated window."""
        ...

    def enter_exclusive(self, mode: VideoMode) -> None:
        """Take the monitor over at `mode`."""
        ...

    def leave_fullscreen(self, size: tuple[int, int]) -> None:
        """Go back to the window, where it was."""
        ...


def resolution_choices(window: DisplayWindow) -> list[tuple[int, int, int]]:
    """Resolutions to pick for exclusive fullscreen.

    Returns:
        list[tuple[int, int, int]]: The desktop mode first, then every mode
        of the monitor as width, height and refresh rate.

    """
    return [
        DESKTOP,
        *((m.width, m.height, m.refresh) for m in window.video_modes()),
    ]


def chosen_mode(window: DisplayWindow, settings: Settings) -> VideoMode | None:
    """Pick the video mode exclusive fullscreen should use.

    The desktop mode if none was chosen, or if the monitor lacks the one
    chosen (another monitor, say): the same size at its best refresh rate
    is tried first.

    Returns:
        VideoMode | None: The mode, `None` if the monitor is unknown.

    """
    wanted = VideoMode(
        settings.fullscreen_width,
        settings.fullscreen_height,
        settings.fullscreen_refresh,
    )
    modes = window.video_modes()
    if wanted in modes:
        return wanted
    same_size = [m for m in modes if m.size == wanted.size]
    if wanted.width and same_size:
        return max(same_size, key=lambda m: m.refresh)
    return window.desktop_mode()


def resolution_text(
    window: DisplayWindow, width: int, height: int, refresh: int
) -> str:
    """Describe a resolution setting.

    Returns:
        str: E.g. `1920 x 1080 @ 60 Hz`, or the desktop mode as such.

    """
    if (width, height, refresh) != DESKTOP:
        return VideoMode(width, height, refresh).label
    desktop = window.desktop_mode()
    if desktop is None:
        return tr("Desktop mode")
    return tr("Desktop ({mode})", mode=desktop.label)


def apply_display(window: DisplayWindow, settings: Settings) -> None:
    """Put the window in the display mode of the settings.

    Leaving fullscreen restores the windowed size and position.
    """
    match settings.display_mode:
        case DisplayMode.WINDOWED:
            window.leave_fullscreen((
                settings.window_width,
                settings.window_height,
            ))
        case DisplayMode.BORDERLESS:
            window.enter_borderless()
        case DisplayMode.EXCLUSIVE:
            mode = chosen_mode(window, settings)
            if mode is None:
                window.enter_borderless()
            else:
                window.enter_exclusive(mode)
