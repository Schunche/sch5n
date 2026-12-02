# Copyright (c) 2026 Schunche
"""A window with an OpenGL context, and the input events it delivers.

There are two backends: glfw (`window_glfw`) on desktops and SDL through
pygame-ce (`window_sdl`), which also runs on Android. `Window(...)` opens
the one `backend_name` picks. Events carry the codes of `keys` on either.

This module imports neither backend until a window is opened, so that
glfw, which does not run on Android, is never loaded there.
"""

from __future__ import annotations

import functools
import importlib
import os
import sys
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol, Self, cast

from sch5n.client import keys

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    import numpy as np


@dataclass(frozen=True, slots=True)
class KeyEvent:
    """A keyboard key changed state. Values are `keys` constants."""

    key: int
    action: int
    mods: int

    @property
    def pressed(self) -> bool:
        """Key went down (repeats excluded)."""
        return self.action == keys.PRESS


@dataclass(frozen=True, slots=True)
class MouseButtonEvent:
    """A mouse button changed state at `pos` (window coordinates)."""

    button: int
    action: int
    mods: int
    pos: tuple[float, float]
    touch: bool = False
    """The system made it up from a touch on the screen (`TouchEvent`)."""

    @property
    def pressed(self) -> bool:
        """Button went down."""
        return self.action == keys.PRESS


@dataclass(frozen=True, slots=True)
class MouseMoveEvent:
    """The mouse moved to `pos` (window coordinates)."""

    pos: tuple[float, float]
    touch: bool = False
    """The system made it up from a touch on the screen (`TouchEvent`)."""


@dataclass(frozen=True, slots=True)
class ScrollEvent:
    """Mouse wheel moved. Positive `dy` is away from the user."""

    dx: float
    dy: float
    mods: int = 0
    """`keys.MOD_*` flags held while scrolling."""


@dataclass(frozen=True, slots=True)
class ResizeEvent:
    """The window changed size (window coordinates)."""

    width: int
    height: int


@dataclass(frozen=True, slots=True)
class FocusEvent:
    """The window got or lost the keyboard focus.

    Minimizing the window counts as losing it. A window only reports losing
    the focus after it had it, so a hidden one never does.
    """

    focused: bool


@dataclass(frozen=True, slots=True)
class CharEvent:
    """A character was typed, for text fields."""

    char: str


class TouchPhase(StrEnum):
    """What a finger did."""

    DOWN = "down"
    MOVE = "move"
    UP = "up"


@dataclass(frozen=True, slots=True)
class TouchEvent:
    """A finger touched the screen, moved on it or left it.

    The system also makes up mouse events of the first finger, marked
    `touch`, for screens that know nothing of fingers.
    """

    finger: int
    """Tells the fingers on the screen apart; reused once one leaves."""
    phase: TouchPhase
    pos: tuple[float, float]
    """Window coordinates."""


_MODIFIERS = (
    (keys.KEY_LEFT_SHIFT, keys.KEY_RIGHT_SHIFT, keys.MOD_SHIFT),
    (keys.KEY_LEFT_CONTROL, keys.KEY_RIGHT_CONTROL, keys.MOD_CONTROL),
    (keys.KEY_LEFT_ALT, keys.KEY_RIGHT_ALT, keys.MOD_ALT),
    (keys.KEY_LEFT_SUPER, keys.KEY_RIGHT_SUPER, keys.MOD_SUPER),
)
"""The left key, the right key and the `MOD_*` flag of each modifier."""

IS_MACOS = sys.platform == "darwin"


def fold_mods(mods: int, *, macos: bool = IS_MACOS) -> int:
    """Make Cmd act as Ctrl on macOS, where Cmd is the shortcut key.

    Returns:
        int: `keys.MOD_*` flags; on macOS Cmd (super) becomes Ctrl.

    """
    if macos and mods & keys.MOD_SUPER:
        return (mods & ~keys.MOD_SUPER) | keys.MOD_CONTROL
    return mods


@dataclass(frozen=True, slots=True)
class VideoMode:
    """A resolution and refresh rate a monitor can be set to."""

    width: int
    height: int
    refresh: int
    """Hertz."""

    @property
    def size(self) -> tuple[int, int]:
        """Width and height in pixels."""
        return (self.width, self.height)

    @property
    def label(self) -> str:
        """Text for lists, like `1920 x 1080 @ 60 Hz`."""
        return f"{self.width} x {self.height} @ {self.refresh} Hz"


@dataclass(frozen=True, slots=True)
class AppPauseEvent:
    """The app went to the background (Android).

    Nothing may be drawn until `AppResumeEvent`: the surface is gone. The
    system may end a backgrounded app without warning.
    """


@dataclass(frozen=True, slots=True)
class AppResumeEvent:
    """The app is in the foreground again and may draw."""


@dataclass(frozen=True, slots=True)
class AppLowMemoryEvent:
    """The system runs low on memory and may end apps to get some back."""


@dataclass(frozen=True, slots=True)
class AppTerminateEvent:
    """The system ends the app now; `should_close` is set as well."""


type Event = (
    KeyEvent
    | MouseButtonEvent
    | MouseMoveEvent
    | ScrollEvent
    | ResizeEvent
    | FocusEvent
    | CharEvent
    | TouchEvent
    | AppPauseEvent
    | AppResumeEvent
    | AppLowMemoryEvent
    | AppTerminateEvent
)


MIN_WINDOW = (400, 300)
"""Least size the window can be dragged to. The menus and the HUD with the
inventory open fit from here up; below it buttons and panels run off the
edges (a window manager may still go lower, and then the layout does what
it can)."""


class WindowError(RuntimeError):
    """The window or its OpenGL context could not be created."""


BACKEND_VARIABLE = "SCH5N_WINDOW"
"""Environment variable that picks the window backend: `glfw` or `sdl`."""

BACKENDS = {
    "glfw": "sch5n.client.window_glfw",
    "sdl": "sch5n.client.window_sdl",
}
"""Module of each window backend, which names its `Window` `BACKEND`."""

GL_VARIABLE = "SCH5N_GL"
"""Environment variable that picks the kind of OpenGL: `desktop` or `es`."""

GL_APIS = ("desktop", "es")
"""Kinds of OpenGL a window can ask for; only SDL windows do ES."""


@dataclass(slots=True)
class WindowRequest:
    """What the command line asked for; `None` leaves it to the rest."""

    backend: str | None = None
    """A key of `BACKENDS`."""
    gl: str | None = None
    """One of `GL_APIS`."""


_request = WindowRequest()
"""Set by `request_window`; it goes before the environment variables."""


def request_window(backend: str | None = None, gl: str | None = None) -> None:
    """Ask for a window backend and kind of OpenGL, before a window opens.

    `None` leaves the choice to `SCH5N_WINDOW` / `SCH5N_GL`, and then to
    the platform.
    """
    _request.backend = backend
    _request.gl = gl
    chosen_backend.cache_clear()


def _pick(
    requested: str | None,
    variable: str,
    environ: Mapping[str, str] | None,
    choices: Iterable[str],
) -> str | None:
    """Take the requested choice, else the environment variable's.

    Returns:
        str | None: The choice, `None` if neither makes one.

    Raises:
        WindowError: It is not one of `choices`.

    """
    environ = os.environ if environ is None else environ
    chosen = requested or environ.get(variable, "").strip().lower()
    if not chosen:
        return None
    if chosen not in choices:
        source = "requested" if requested else f"{variable}={chosen!r}"
        msg = f"{source}: {chosen!r} is not one of {", ".join(choices)}"
        raise WindowError(msg)
    return chosen


def backend_name(
    requested: str | None = None,
    environ: Mapping[str, str] | None = None,
    platform: str = sys.platform,
) -> str:
    """Pick the window backend.

    `requested` (the command line) decides if given, then `SCH5N_WINDOW`;
    otherwise SDL on Android, where glfw does not run, and glfw everywhere
    else.

    Returns:
        str: A key of `BACKENDS`.

    """
    chosen = _pick(requested, BACKEND_VARIABLE, environ, BACKENDS)
    return chosen or ("sdl" if platform == "android" else "glfw")


def gl_api(
    requested: str | None = None,
    environ: Mapping[str, str] | None = None,
    platform: str = sys.platform,
) -> str:
    """Pick the kind of OpenGL to ask the window for.

    `requested` (the command line) decides if given, then `SCH5N_GL`;
    otherwise OpenGL ES on Android and desktop OpenGL everywhere else.

    Returns:
        str: One of `GL_APIS`.

    """
    chosen = _pick(requested, GL_VARIABLE, environ, GL_APIS)
    return chosen or ("es" if platform == "android" else "desktop")


def requested_gl_api() -> str:
    """Pick the kind of OpenGL with what the command line asked for.

    Returns:
        str: One of `GL_APIS`.

    """
    return gl_api(_request.gl)


def backend_class(name: str) -> type[Window]:
    """Import a window backend.

    Returns:
        type[Window]: Its `Window` subclass.

    """
    module = importlib.import_module(BACKENDS[name])
    return cast("type[Window]", module.BACKEND)


@functools.cache
def chosen_backend() -> type[Window]:
    """Import the window backend `backend_name` picks, once.

    Returns:
        type[Window]: Its `Window` subclass.

    """
    return backend_class(backend_name(_request.backend))


class Cursor(Protocol):
    """The OS mouse cursor over a window."""

    def hide(self) -> None:
        """Hide the OS cursor while it is over the window."""
        ...

    def set_image(
        self, pixels: np.ndarray, hotspot: tuple[int, int] = (0, 0)
    ) -> None:
        """Show the OS cursor, looking like an RGBA image.

        The operating system draws it, so it never lags behind the mouse.
        """
        ...

    def use_system(self) -> None:
        """Show the operating system's normal pointer."""
        ...

    @property
    def visible(self) -> bool:
        """Whether the OS cursor is shown over the window."""
        ...

    def release(self) -> None:
        """Free the cursor image."""
        ...


class Display(Protocol):
    """How a window covers the screen: windowed, borderless or exclusive.

    The window comes back where it was, at the size it had, when it goes
    back to windowed.
    """

    @property
    def is_fullscreen(self) -> bool:
        """Whether the window covers a monitor, borderless or exclusive."""
        ...

    def resize_windowed(self, size: tuple[int, int]) -> None:
        """Give the window `size`, now, or when it goes back to windowed."""
        ...

    def desktop_mode(self) -> VideoMode | None:
        """Get the mode the monitor the window is on runs at now."""
        ...

    def video_modes(self) -> list[VideoMode]:
        """List the modes the monitor offers, the largest and fastest first."""
        ...

    def leave_fullscreen(self, size: tuple[int, int]) -> None:
        """Go back to a decorated window where it was; `size` if unknown."""
        ...

    def enter_exclusive(self, mode: VideoMode) -> None:
        """Take the monitor over, set to `mode`."""
        ...

    def enter_borderless(self) -> None:
        """Cover the monitor with an undecorated window at its desktop mode."""
        ...

    def windowed_position(self) -> tuple[int, int] | None:
        """Tell where the window is, or comes back to from fullscreen.

        `None` where that is not known, like on Wayland, which never tells.
        """
        ...

    def place(self, pos: tuple[int, int]) -> None:
        """Move the window to `pos`, if it is then on a monitor."""
        ...


class Window:  # ruff: ignore[too-many-public-methods]
    """A window whose OpenGL context is current. Input arrives via `poll`.

    `Window(...)` opens a window of the backend `backend_name` picks: an
    instance of that backend's subclass, which implements every method.
    """

    cursor: Cursor
    display: Display
    _events: list[Event]
    """Events since the last `poll`."""
    _mouse: tuple[float, float]
    """Where the cursor was when the events were last polled."""
    _focused: bool = False
    """Whether the window has the focus, as its events last said."""
    minimized: bool = False
    """Whether the window is minimized to the taskbar or dock, where nothing
    that is drawn can be seen."""

    def __new__(
        cls,
        title: str,
        size: tuple[int, int],
        *,
        vsync: bool = True,
        visible: bool = True,
    ) -> Self:
        """Make a window of the chosen backend unless one is named.

        Returns:
            Self: The window, still to be initialized.

        """
        del title, size, vsync, visible  # The backend's __init__ takes them.
        target: type[Window] = chosen_backend() if cls is Window else cls
        return cast("Self", object.__new__(target))

    def _note_focus(self, *, focused: bool) -> None:
        """Queue a `FocusEvent` when the focus changes.

        Losing it counts only after having it: a hidden window, or one
        that never had it, has nothing to lose.
        """
        if focused != self._focused:
            self._focused = focused
            self._events.append(FocusEvent(focused))

    @property
    def is_gles(self) -> bool:
        """Whether the window's context is OpenGL ES rather than desktop GL.

        moderngl needs `render.gles.create_gles_context` for ES.
        """
        return False

    @property
    def clipboard(self) -> str:
        """Text on the clipboard, empty if there is none."""
        raise NotImplementedError

    @clipboard.setter
    def clipboard(self, text: str) -> None:
        raise NotImplementedError

    def poll(self) -> list[Event]:
        """Process OS events.

        Returns:
            list[Event]: Events since the last call.

        """
        raise NotImplementedError

    @property
    def size(self) -> tuple[int, int]:
        """Window size in screen coordinates."""
        raise NotImplementedError

    @property
    def framebuffer_size(self) -> tuple[int, int]:
        """Size in pixels (differs from `size` on high DPI screens)."""
        raise NotImplementedError

    @property
    def mouse_pos(self) -> tuple[float, float]:
        """Cursor position in window coordinates, as of the last `poll`."""
        return self._mouse

    @property
    def should_close(self) -> bool:
        """The user asked to close the window."""
        raise NotImplementedError

    def is_key_down(self, key: int) -> bool:
        """Whether a key (`keys.KEY_*`) is held.

        Returns:
            bool: True while held.

        """
        raise NotImplementedError

    def held_mods(self) -> int:
        """Read the modifier keys currently held.

        Returns:
            int: `keys.MOD_*` flags.

        """
        mods = 0
        for left, right, flag in _MODIFIERS:
            if self.is_key_down(left) or self.is_key_down(right):
                mods |= flag
        return fold_mods(mods)

    def is_mouse_down(self, button: int) -> bool:
        """Whether a mouse button (`keys.MOUSE_BUTTON_*`) is held.

        Returns:
            bool: True while held.

        """
        raise NotImplementedError

    def set_title(self, title: str) -> None:
        """Change the title bar text."""
        raise NotImplementedError

    def set_icon(self, pixels: np.ndarray) -> None:
        """Set the window icon from an RGBA array `(height, width, 4)`."""
        raise NotImplementedError

    @property
    def text_input_active(self) -> bool:
        """Whether typed characters arrive as `CharEvent`s now.

        Always on desktops. Where text input shows an on-screen keyboard
        (Android), only between `start_text_input` and `stop_text_input`.
        """
        return True

    def start_text_input(self) -> None:
        """Deliver typed characters: a text field took the focus.

        On Android this shows the on-screen keyboard, or shows it again
        after the player hid it. Desktops always deliver them.
        """

    def stop_text_input(self) -> None:
        """No text field has the focus: the on-screen keyboard can go."""

    def set_text_input_rect(self, rect: tuple[int, int, int, int]) -> None:
        """Tell where the focused field is: `(x, y, width, height)`.

        In window coordinates. The on-screen keyboard keeps clear of it
        and input methods show their candidates by it.
        """

    @property
    def is_fullscreen(self) -> bool:
        """Whether the window covers a monitor."""
        return self.display.is_fullscreen

    def set_size(self, size: tuple[int, int]) -> None:
        """Resize the window; a fullscreen one gets it on return."""
        self.display.resize_windowed(size)

    @staticmethod
    def set_vsync(*, vsync: bool) -> None:
        """Wait for the display refresh when presenting frames."""
        chosen_backend().set_vsync(vsync=vsync)

    def close(self, *, requested: bool = True) -> None:
        """Request the window to close, or withdraw the request."""
        raise NotImplementedError

    def swap(self) -> None:
        """Present the frame."""
        raise NotImplementedError

    def destroy(self) -> None:
        """Destroy the window and shut its backend down."""
        raise NotImplementedError

    @staticmethod
    def time() -> float:
        """Seconds since the window backend initialized.

        Returns:
            float: Time in seconds.

        """
        return chosen_backend().time()
