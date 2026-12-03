# Copyright (c) 2026 Schunche
"""The glfw window backend: an OpenGL 3.3 core context, for desktops."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, override

import glfw

from sch5n.about import NAME
from sch5n.client import wayland_outputs
from sch5n.client.window import (
    IS_MACOS,
    MIN_WINDOW,
    CharEvent,
    KeyEvent,
    MouseButtonEvent,
    MouseMoveEvent,
    ResizeEvent,
    ScrollEvent,
    VideoMode,
    Window,
    WindowError,
    fold_mods,
    requested_gl_api,
)
from sch5n.log.logger import LOGGER

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    import numpy as np

    from sch5n.client.window import Event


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
MIN_VISIBLE = (64, 32)
"""Least part of a window, across and down, that must be on a monitor for
it to be put back where it was."""


STEAM_OVERLAY_LIBRARY = "gameoverlayrenderer"
"""Steam puts this library in `LD_PRELOAD` to draw its overlay."""


def _wants_x11(env: Mapping[str, str] = os.environ) -> bool:
    """Check whether the window should go through X11 even on Wayland.

    Steam's overlay on Linux hooks only X11 windows. A native Wayland one
    never gets it, and Shift+Tab reaches the game instead, so a game
    Steam started runs through XWayland where there is one.

    Returns:
        bool: True when Steam's overlay is loaded and X11 is there.

    """
    return STEAM_OVERLAY_LIBRARY in env.get("LD_PRELOAD", "") and bool(
        env.get("DISPLAY")
    )


def _pick_platform() -> None:
    """Ask glfw for X11 when Steam's overlay needs it; see `_wants_x11`."""
    if (
        _wants_x11()
        and glfw.get_version() >= (3, 4)
        and glfw.platform_supported(glfw.PLATFORM_X11)
    ):
        glfw.init_hint(glfw.PLATFORM, glfw.PLATFORM_X11)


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


class GlfwCursor:
    """The OS mouse cursor over a glfw window."""

    def __init__(self, window: GlfwWindow) -> None:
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


class GlfwDisplay:
    """How a glfw window covers the screen: windowed, borderless, exclusive.

    The window comes back where it was, at the size it had, when it goes
    back to windowed.
    """

    def __init__(self, window: GlfwWindow) -> None:
        """Control the display mode of a window."""
        self._window = window.handle
        self._windowed: tuple[int, int, int, int] | None = None
        """Position and size to come back to, while covering a monitor."""
        self._borderless = False
        self._outputs = (
            wayland_outputs.watch(glfw.get_wayland_window(self._window))
            if _on_wayland()
            else None
        )
        """The monitors the window is on, where Wayland tells only that."""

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

    def _position(self) -> tuple[int, int] | None:
        """Ask where the window is, where the platform can tell.

        Wayland never tells, and glfw warns on every try, so it is not
        asked there.

        Returns:
            tuple[int, int] | None: The window's top left; `None` on
            Wayland.

        """
        if _on_wayland():
            return None
        x, y = glfw.get_window_pos(self._window)
        return x, y

    def _move(self, x: int, y: int) -> None:
        """Move the window, except on Wayland, which cannot place windows."""
        if not _on_wayland():
            glfw.set_window_pos(self._window, x, y)

    def _monitor(self) -> _Monitor | None:
        """Find the monitor the window is mostly on.

        Wayland does not say where the window is, only which monitors it
        is on; of those, the one it came to first counts.

        Returns:
            _Monitor | None: The monitor; the primary one if the window
            is on none that is known; `None` if glfw knows none.

        """
        covered = glfw.get_window_monitor(self._window)
        if covered:
            return _Monitor(covered)
        if _on_wayland():
            best = self._wayland_monitor()
        else:
            pos = self._position()
            found = None if pos is None else self._most_covered(pos)
            best = found[0] if found else None
        best = best or glfw.get_primary_monitor()
        return _Monitor(best) if best else None

    def _wayland_monitor(self) -> object:
        """Find the first monitor the window entered that it is still on.

        Returns:
            object: glfw's monitor; `None` if that is not known.

        """
        if self._outputs is None:
            return None
        monitors = {
            glfw.get_wayland_monitor(m): m for m in glfw.get_monitors()
        }
        for output in self._outputs.outputs:
            if output in monitors:
                return monitors[output]
        return None

    def _most_covered(
        self, pos: tuple[int, int]
    ) -> tuple[Any, tuple[int, int]] | None:
        """Find the monitor the window would mostly be on at `pos`.

        Returns:
            tuple[Any, tuple[int, int]] | None: The monitor, and how much
            of the window is on it across and down; `None` if the window
            would be on none.

        """
        x, y = pos
        width, height = glfw.get_window_size(self._window)
        best, most = None, (0, 0)
        for handle in glfw.get_monitors():
            monitor = _Monitor(handle)
            mode = monitor.desktop()
            left, top = monitor.origin()
            across = min(x + width, left + mode.width) - max(x, left)
            down = min(y + height, top + mode.height) - max(y, top)
            if across > 0 and down > 0 and across * down > most[0] * most[1]:
                best, most = handle, (across, down)
        return None if best is None else (best, most)

    def windowed_position(self) -> tuple[int, int] | None:
        """Tell where the window is, or comes back to from fullscreen.

        Returns:
            tuple[int, int] | None: Its top left; `None` on Wayland, or
            fullscreen without a windowed place to return to.

        """
        if _on_wayland():
            return None
        if self.is_fullscreen:
            return None if self._windowed is None else self._windowed[:2]
        return self._position()

    def place(self, pos: tuple[int, int]) -> None:
        """Move the window to `pos`, if enough of it is then on a monitor.

        A monitor that was unplugged since does not take the window away.
        """
        if _on_wayland():
            return
        found = self._most_covered(pos)
        if found is None:
            return
        across, down = found[1]
        if across >= MIN_VISIBLE[0] and down >= MIN_VISIBLE[1]:
            self._move(*pos)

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
        x, y = self._position() or WINDOWED_ORIGIN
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
            self._move(x, y)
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


class _GlfwErrors:
    """The last thing glfw complained about, to tell why a window failed."""

    last = ""


def _remember_glfw_error(code: int, description: str | bytes) -> None:
    """Note an error glfw reports and log it.

    Pasting with nothing, or no text, on the clipboard is no fault.
    """
    if isinstance(description, bytes):
        description = description.decode("utf-8", "replace")
    if code == glfw.FORMAT_UNAVAILABLE:
        LOGGER.debug("glfw: %s (glfw error %#x)", description, code)
        return
    _GlfwErrors.last = f"{description} (glfw error {code:#x})"
    LOGGER.warning("glfw: %s", _GlfwErrors.last)


class GlfwWindow(Window):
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
        if requested_gl_api() != "desktop":
            msg = "OpenGL ES needs the SDL window (--window sdl)"
            raise WindowError(msg)
        _GlfwErrors.last = ""
        glfw.set_error_callback(_remember_glfw_error)
        _pick_platform()
        if not glfw.init():
            msg = f"Could not initialize glfw: {_GlfwErrors.last}".rstrip(": ")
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
            if _GlfwErrors.last:
                msg += f": {_GlfwErrors.last}"
            raise WindowError(msg)

        glfw.set_window_size_limits(
            self.handle, *MIN_WINDOW, glfw.DONT_CARE, glfw.DONT_CARE
        )
        glfw.make_context_current(self.handle)
        glfw.swap_interval(1 if vsync else 0)

        self._events = []
        self._mouse = glfw.get_cursor_pos(self.handle)
        self.cursor = GlfwCursor(self)
        self.display = GlfwDisplay(self)
        glfw.set_key_callback(self.handle, self._on_key)
        glfw.set_mouse_button_callback(self.handle, self._on_mouse_button)
        glfw.set_cursor_pos_callback(self.handle, self._on_mouse_move)
        glfw.set_scroll_callback(self.handle, self._on_scroll)
        glfw.set_window_size_callback(self.handle, self._on_resize)
        glfw.set_framebuffer_size_callback(self.handle, self._on_framebuffer)
        glfw.set_char_callback(self.handle, self._on_char)
        glfw.set_window_focus_callback(self.handle, self._on_focus)
        glfw.set_window_iconify_callback(self.handle, self._on_iconify)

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

    def _on_framebuffer(self, _w: object, _width: int, _height: int) -> None:
        """Tell of a new frame buffer size the window size does not say.

        Moving the window to a monitor with another scale (or changing the
        scale) changes the pixels the window is drawn on and not its size,
        and the viewport has to follow. A resize says it too, after the
        size callback has already queued it.
        """
        event = ResizeEvent(*glfw.get_window_size(self.handle))
        if event not in self._events:
            self._events.append(event)

    def _on_char(self, _w: object, codepoint: int) -> None:
        self._events.append(CharEvent(chr(codepoint)))

    def _on_focus(self, _w: object, focused: int) -> None:
        self._note_focus(focused=bool(focused))

    def _on_iconify(self, _w: object, iconified: int) -> None:
        self.minimized = bool(iconified)
        # Restoring it gives the focus back, which says so itself.
        if iconified:
            self._note_focus(focused=False)

    @property
    @override
    def clipboard(self) -> str:
        # The stubs say `str`, but glfw gives bytes, or None when empty.
        data: str | bytes | None = glfw.get_clipboard_string(self.handle)
        if isinstance(data, bytes):
            return data.decode("utf-8", "replace")
        return data or ""

    @clipboard.setter
    @override
    def clipboard(self, text: str) -> None:
        glfw.set_clipboard_string(self.handle, text)

    @override
    def poll(self) -> list[Event]:
        glfw.poll_events()
        # One question to the window system a frame, not one for every
        # place that wants to know where the cursor is.
        self._mouse = glfw.get_cursor_pos(self.handle)
        events, self._events = self._events, []
        return events

    @property
    @override
    def size(self) -> tuple[int, int]:
        return glfw.get_window_size(self.handle)

    @property
    @override
    def framebuffer_size(self) -> tuple[int, int]:
        return glfw.get_framebuffer_size(self.handle)

    @property
    @override
    def should_close(self) -> bool:
        return bool(glfw.window_should_close(self.handle))

    @override
    def is_key_down(self, key: int) -> bool:
        return glfw.get_key(self.handle, key) == glfw.PRESS

    @override
    def is_mouse_down(self, button: int) -> bool:
        return glfw.get_mouse_button(self.handle, button) == glfw.PRESS

    @override
    def set_title(self, title: str) -> None:
        glfw.set_window_title(self.handle, title)

    @override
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

    @staticmethod
    @override
    def set_vsync(*, vsync: bool) -> None:
        glfw.swap_interval(1 if vsync else 0)

    @override
    def close(self, *, requested: bool = True) -> None:
        glfw.set_window_should_close(
            self.handle, glfw.TRUE if requested else glfw.FALSE
        )

    @override
    def swap(self) -> None:
        glfw.swap_buffers(self.handle)

    @override
    def destroy(self) -> None:
        self.cursor.release()
        glfw.destroy_window(self.handle)
        glfw.terminate()

    @staticmethod
    @override
    def time() -> float:
        return glfw.get_time()


BACKEND = GlfwWindow
"""The `Window` of this backend, for `window.backend_class`."""
