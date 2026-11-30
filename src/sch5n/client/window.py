# Copyright (c) 2026 Schunche
"""A glfw window with an OpenGL 3.3 core context and an event queue."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import glfw

from sch5n.about import NAME

if TYPE_CHECKING:
    from collections.abc import Callable

    import numpy as np


@dataclass(frozen=True, slots=True)
class KeyEvent:
    """A keyboard key changed state. Values are glfw constants."""

    key: int
    action: int
    mods: int

    @property
    def pressed(self) -> bool:
        """Key went down (repeats excluded)."""
        return self.action == glfw.PRESS


@dataclass(frozen=True, slots=True)
class MouseButtonEvent:
    """A mouse button changed state at `pos` (window coordinates)."""

    button: int
    action: int
    mods: int
    pos: tuple[float, float]

    @property
    def pressed(self) -> bool:
        """Button went down."""
        return self.action == glfw.PRESS


@dataclass(frozen=True, slots=True)
class MouseMoveEvent:
    """The mouse moved to `pos` (window coordinates)."""

    pos: tuple[float, float]


@dataclass(frozen=True, slots=True)
class ScrollEvent:
    """Mouse wheel moved. Positive `dy` is away from the user."""

    dx: float
    dy: float
    mods: int = 0
    """glfw `MOD_*` flags held while scrolling."""


@dataclass(frozen=True, slots=True)
class ResizeEvent:
    """The window changed size (window coordinates)."""

    width: int
    height: int


@dataclass(frozen=True, slots=True)
class CharEvent:
    """A character was typed, for text fields."""

    char: str


_MODIFIERS = (
    (glfw.KEY_LEFT_SHIFT, glfw.KEY_RIGHT_SHIFT, glfw.MOD_SHIFT),
    (glfw.KEY_LEFT_CONTROL, glfw.KEY_RIGHT_CONTROL, glfw.MOD_CONTROL),
    (glfw.KEY_LEFT_ALT, glfw.KEY_RIGHT_ALT, glfw.MOD_ALT),
    (glfw.KEY_LEFT_SUPER, glfw.KEY_RIGHT_SUPER, glfw.MOD_SUPER),
)

IS_MACOS = sys.platform == "darwin"


def fold_mods(mods: int, *, macos: bool = IS_MACOS) -> int:
    """Make Cmd act as Ctrl on macOS, where Cmd is the shortcut key.

    Returns:
        int: glfw `MOD_*` flags; on macOS Cmd (super) becomes Ctrl.

    """
    if macos and mods & glfw.MOD_SUPER:
        return (mods & ~glfw.MOD_SUPER) | glfw.MOD_CONTROL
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


type Event = (
    KeyEvent
    | MouseButtonEvent
    | MouseMoveEvent
    | ScrollEvent
    | ResizeEvent
    | CharEvent
)


# The glfw type stubs are stricter than glfw: it takes images as plain
# `(width, height, pixels)` tuples, and `None` as "no monitor" or "default
# cursor". The stubs' own types are private, so these calls are typed
# loosely instead.
_create_cursor: Callable[..., Any] = glfw.create_cursor
_set_window_icon: Callable[..., None] = glfw.set_window_icon
_set_window_monitor: Callable[..., None] = glfw.set_window_monitor
_set_cursor: Callable[..., None] = glfw.set_cursor


WINDOWED_ORIGIN = (100, 100)
"""Where a window that never was windowed first appears."""


def _on_wayland() -> bool:
    """Check whether glfw runs on Wayland, where windows cannot be placed.

    Returns:
        bool: True on Wayland.

    """
    return (
        glfw.get_version() >= (3, 4)
        and glfw.get_platform() == glfw.PLATFORM_WAYLAND
    )


@dataclass(frozen=True, slots=True)
class _Monitor:
    """A monitor, as far as the display modes need it."""

    handle: Any
    """glfw's monitor pointer, whose type its stubs only name privately."""

    def desktop(self) -> VideoMode:
        """Read the mode the monitor runs at now.

        Returns:
            VideoMode: Its size and refresh rate.

        """
        mode = glfw.get_video_mode(self.handle)
        return VideoMode(mode.size.width, mode.size.height, mode.refresh_rate)

    def modes(self) -> set[VideoMode]:
        """Read every mode the monitor offers, with duplicates merged.

        Returns:
            set[VideoMode]: The modes; glfw lists one for each color depth.

        """
        return {
            VideoMode(m.size.width, m.size.height, m.refresh_rate)
            for m in glfw.get_video_modes(self.handle)
        }

    def origin(self) -> tuple[int, int]:
        """Read where the monitor's top left corner is on the desktop.

        Returns:
            tuple[int, int]: Desktop coordinates.

        """
        return glfw.get_monitor_pos(self.handle)


class Cursor:
    """The OS mouse cursor over a window."""

    def __init__(self, window: Window) -> None:
        """Control the cursor of a window."""
        self._window = window.handle
        # glfw only names its cursor pointer type privately.
        self._image: Any = None
        """glfw cursor handle made by `set_image`."""

    def hide(self) -> None:
        """Hide the OS cursor while it is over the window."""
        glfw.set_input_mode(self._window, glfw.CURSOR, glfw.CURSOR_HIDDEN)

    def set_image(
        self, pixels: np.ndarray, hotspot: tuple[int, int] = (0, 0)
    ) -> None:
        """Show the OS cursor, looking like an RGBA image.

        The operating system draws it, so it never lags behind the mouse.
        """
        height, width = pixels.shape[:2]
        image = _create_cursor((width, height, pixels), *hotspot)
        glfw.set_cursor(self._window, image)
        self.release()
        self._image = image
        glfw.set_input_mode(self._window, glfw.CURSOR, glfw.CURSOR_NORMAL)

    def use_system(self) -> None:
        """Show the operating system's normal pointer."""
        _set_cursor(self._window, None)
        self.release()
        glfw.set_input_mode(self._window, glfw.CURSOR, glfw.CURSOR_NORMAL)

    @property
    def visible(self) -> bool:
        """Whether the OS cursor is shown over the window."""
        mode = glfw.get_input_mode(self._window, glfw.CURSOR)
        return mode == glfw.CURSOR_NORMAL

    def release(self) -> None:
        """Free the cursor image."""
        if self._image is not None:
            glfw.destroy_cursor(self._image)
            self._image = None


class WindowError(RuntimeError):
    """The window or its OpenGL context could not be created."""


class Display:
    """How a window covers the screen: windowed, borderless or exclusive.

    The window comes back where it was, at the size it had, when it goes
    back to windowed.
    """

    def __init__(self, window: Window) -> None:
        """Control the display mode of a window."""
        self._window = window.handle
        self._windowed: tuple[int, int, int, int] | None = None
        """Position and size to come back to, while covering a monitor."""
        self._borderless = False

    @property
    def is_fullscreen(self) -> bool:
        """Whether the window covers a monitor, borderless or exclusive."""
        return self._borderless or bool(glfw.get_window_monitor(self._window))

    def resize_windowed(self, size: tuple[int, int]) -> None:
        """Give the window `size`, now, or when it goes back to windowed."""
        if not self.is_fullscreen:
            glfw.set_window_size(self._window, *size)
        elif self._windowed is not None:
            self._windowed = (*self._windowed[:2], *size)

    def _monitor(self) -> _Monitor | None:
        """Find the monitor the window is mostly on.

        Returns:
            _Monitor | None: The monitor; `None` if glfw knows none.

        """
        covered = glfw.get_window_monitor(self._window)
        if covered:
            return _Monitor(covered)
        x, y = glfw.get_window_pos(self._window)
        width, height = glfw.get_window_size(self._window)
        best, most = glfw.get_primary_monitor(), 0
        for handle in glfw.get_monitors():
            monitor = _Monitor(handle)
            mode = monitor.desktop()
            left, top = monitor.origin()
            across = min(x + width, left + mode.width) - max(x, left)
            down = min(y + height, top + mode.height) - max(y, top)
            if across > 0 and down > 0 and across * down > most:
                best, most = handle, across * down
        return _Monitor(best) if best else None

    def desktop_mode(self) -> VideoMode | None:
        """Get the mode the monitor the window is on runs at now.

        Returns:
            VideoMode | None: The mode, `None` without a monitor.

        """
        monitor = self._monitor()
        return monitor.desktop() if monitor else None

    def video_modes(self) -> list[VideoMode]:
        """List the modes the monitor the window is on offers.

        Returns:
            list[VideoMode]: Each once, the largest and fastest first.

        """
        monitor = self._monitor()
        if monitor is None:
            return []
        return sorted(
            monitor.modes(),
            key=lambda m: (m.width * m.height, m.width, m.refresh),
            reverse=True,
        )

    def _remember_windowed(self) -> None:
        """Note where the window is, so that leaving fullscreen puts it back.

        Only the first change from the window counts; going from one
        fullscreen mode to another keeps it.
        """
        if self.is_fullscreen or self._windowed is not None:
            return
        x, y = glfw.get_window_pos(self._window)
        width, height = glfw.get_window_size(self._window)
        self._windowed = (x, y, width, height)

    def _windowed_rect(
        self, size: tuple[int, int]
    ) -> tuple[int, int, int, int]:
        """Find where the window goes when it is not fullscreen.

        Returns:
            tuple[int, int, int, int]: Position and size; at the usual
            place, `size` big, if the window never was windowed.

        """
        return self._windowed or (*WINDOWED_ORIGIN, *size)

    def _release_monitor(self, size: tuple[int, int]) -> None:
        """Stop owning the monitor; the window stays where it was."""
        if glfw.get_window_monitor(self._window):
            x, y, width, height = self._windowed_rect(size)
            _set_window_monitor(self._window, None, x, y, width, height, 0)

    def leave_fullscreen(self, size: tuple[int, int]) -> None:
        """Go back to a decorated window where it was; `size` if unknown."""
        if not self.is_fullscreen:
            return
        self._release_monitor(size)
        glfw.set_window_attrib(self._window, glfw.DECORATED, glfw.TRUE)
        if self._borderless:
            x, y, width, height = self._windowed_rect(size)
            glfw.set_window_size(self._window, width, height)
            glfw.set_window_pos(self._window, x, y)
        self._borderless = False
        self._windowed = None

    def enter_exclusive(self, mode: VideoMode) -> None:
        """Take the monitor over, set to `mode`."""
        monitor = self._monitor()
        if monitor is None:
            return
        self._remember_windowed()
        glfw.set_window_attrib(self._window, glfw.DECORATED, glfw.TRUE)
        self._borderless = False
        glfw.set_window_monitor(
            self._window,
            monitor.handle,
            0,
            0,
            mode.width,
            mode.height,
            mode.refresh,
        )

    def enter_borderless(self) -> None:
        """Cover the monitor with an undecorated window at its desktop mode.

        Wayland cannot place windows, so there it is fullscreen at the
        desktop mode, which that system does without taking the monitor.
        """
        monitor = self._monitor()
        if monitor is None:
            return
        self._remember_windowed()
        mode = monitor.desktop()
        if _on_wayland():
            self.enter_exclusive(mode)
            return
        self._release_monitor(mode.size)
        left, top = monitor.origin()
        glfw.set_window_attrib(self._window, glfw.DECORATED, glfw.FALSE)
        glfw.set_window_pos(self._window, left, top)
        glfw.set_window_size(self._window, mode.width, mode.height)
        self._borderless = True


class Window:
    """Owns the glfw window. Input arrives as `Event`s via `poll`."""

    def __init__(
        self,
        title: str,
        size: tuple[int, int],
        *,
        vsync: bool = True,
        visible: bool = True,
    ) -> None:
        """Open a window and make its context current.

        Raises:
            WindowError: glfw failed.

        """
        if not glfw.init():
            msg = "Could not initialize glfw"
            raise WindowError(msg)

        glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
        glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
        glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
        glfw.window_hint(glfw.OPENGL_FORWARD_COMPAT, glfw.TRUE)
        glfw.window_hint(glfw.VISIBLE, glfw.TRUE if visible else glfw.FALSE)
        glfw.window_hint(glfw.RESIZABLE, glfw.TRUE)
        # Desktops match the window to `<NAME>.desktop` by these, which
        # gives it its taskbar icon.
        glfw.window_hint_string(glfw.X11_CLASS_NAME, NAME)
        glfw.window_hint_string(glfw.X11_INSTANCE_NAME, NAME)
        if glfw.get_version() >= (3, 4):
            glfw.window_hint_string(glfw.WAYLAND_APP_ID, NAME)

        self.handle = glfw.create_window(size[0], size[1], title, None, None)
        if not self.handle:
            glfw.terminate()
            msg = "Could not create a window with OpenGL 3.3"
            raise WindowError(msg)

        glfw.make_context_current(self.handle)
        glfw.swap_interval(1 if vsync else 0)

        self._events: list[Event] = []
        self._mouse: tuple[float, float] = glfw.get_cursor_pos(self.handle)
        """Where the cursor was when the events were last polled."""
        self.cursor = Cursor(self)
        self.display = Display(self)
        glfw.set_key_callback(self.handle, self._on_key)
        glfw.set_mouse_button_callback(self.handle, self._on_mouse_button)
        glfw.set_cursor_pos_callback(self.handle, self._on_mouse_move)
        glfw.set_scroll_callback(self.handle, self._on_scroll)
        glfw.set_window_size_callback(self.handle, self._on_resize)
        glfw.set_char_callback(self.handle, self._on_char)

    def _on_key(
        self, _w: object, key: int, _sc: int, action: int, mods: int
    ) -> None:
        self._events.append(KeyEvent(key, action, fold_mods(mods)))

    def _on_mouse_button(
        self, _w: object, button: int, action: int, mods: int
    ) -> None:
        self._events.append(
            MouseButtonEvent(
                button,
                action,
                fold_mods(mods),
                glfw.get_cursor_pos(self.handle),
            )
        )

    def _on_mouse_move(self, _w: object, x: float, y: float) -> None:
        self._mouse = (x, y)
        self._events.append(MouseMoveEvent((x, y)))

    def _on_scroll(self, _w: object, dx: float, dy: float) -> None:
        self._events.append(ScrollEvent(dx, dy, self.held_mods()))

    def _on_resize(self, _w: object, width: int, height: int) -> None:
        self._events.append(ResizeEvent(width, height))

    def _on_char(self, _w: object, codepoint: int) -> None:
        self._events.append(CharEvent(chr(codepoint)))

    @property
    def clipboard(self) -> str:
        """Text on the clipboard, empty if there is none."""
        # The stubs say `str`, but glfw gives bytes, or None when empty.
        data: str | bytes | None = glfw.get_clipboard_string(self.handle)
        if isinstance(data, bytes):
            return data.decode("utf-8", "replace")
        return data or ""

    @clipboard.setter
    def clipboard(self, text: str) -> None:
        glfw.set_clipboard_string(self.handle, text)

    def poll(self) -> list[Event]:
        """Process OS events.

        Returns:
            list[Event]: Events since the last call.

        """
        glfw.poll_events()
        # One question to the window system a frame, not one for every
        # place that wants to know where the cursor is.
        self._mouse = glfw.get_cursor_pos(self.handle)
        events, self._events = self._events, []
        return events

    @property
    def size(self) -> tuple[int, int]:
        """Window size in screen coordinates."""
        return glfw.get_window_size(self.handle)

    @property
    def framebuffer_size(self) -> tuple[int, int]:
        """Size in pixels (differs from `size` on high DPI screens)."""
        return glfw.get_framebuffer_size(self.handle)

    @property
    def mouse_pos(self) -> tuple[float, float]:
        """Cursor position in window coordinates, as of the last `poll`."""
        return self._mouse

    @property
    def should_close(self) -> bool:
        """The user asked to close the window."""
        return bool(glfw.window_should_close(self.handle))

    def is_key_down(self, key: int) -> bool:
        """Whether a key is held.

        Returns:
            bool: True while held.

        """
        return glfw.get_key(self.handle, key) == glfw.PRESS

    def held_mods(self) -> int:
        """Read the modifier keys currently held.

        Returns:
            int: glfw `MOD_*` flags.

        """
        mods = 0
        for left, right, flag in _MODIFIERS:
            if self.is_key_down(left) or self.is_key_down(right):
                mods |= flag
        return fold_mods(mods)

    def is_mouse_down(self, button: int) -> bool:
        """Whether a mouse button is held.

        Returns:
            bool: True while held.

        """
        return glfw.get_mouse_button(self.handle, button) == glfw.PRESS

    def set_title(self, title: str) -> None:
        """Change the title bar text."""
        glfw.set_window_title(self.handle, title)

    def set_icon(self, pixels: np.ndarray) -> None:
        """Set the window icon from an RGBA array `(height, width, 4)`.

        Does nothing on macOS, where the Dock icon belongs to the app, and
        on Wayland, where windows cannot set their icon; it comes from the
        desktop entry instead (`install-desktop.sh`).
        """
        if IS_MACOS or _on_wayland():
            return
        height, width = pixels.shape[:2]
        _set_window_icon(self.handle, 1, [(width, height, pixels)])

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
        glfw.swap_interval(1 if vsync else 0)

    def close(self, *, requested: bool = True) -> None:
        """Request the window to close, or withdraw the request."""
        glfw.set_window_should_close(
            self.handle, glfw.TRUE if requested else glfw.FALSE
        )

    def swap(self) -> None:
        """Present the frame."""
        glfw.swap_buffers(self.handle)

    def destroy(self) -> None:
        """Destroy the window and shut glfw down."""
        self.cursor.release()
        glfw.destroy_window(self.handle)
        glfw.terminate()

    @staticmethod
    def time() -> float:
        """Seconds since glfw initialized.

        Returns:
            float: Time in seconds.

        """
        return glfw.get_time()
