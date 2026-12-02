# Copyright (c) 2026 Schunche
"""The SDL window backend, through pygame-ce. It also runs on Android.

On desktops it asks for OpenGL 3.3 core, like the glfw backend; on
Android for OpenGL ES 3.0. `--gl es` or `SCH5N_GL=es` asks for ES on a
desktop too, to try the Android path without a device.

SDL's key, button and modifier codes are translated to those of `keys`.
Keys are translated by scancode, the key's place on the keyboard, which
is what glfw's key codes mean too, so bindings stay the same keys.
"""

from __future__ import annotations

import contextlib
import ctypes
import functools
import os
import sys
import time
import warnings
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, override

import numpy as np
import pygame

from sch5n.about import NAME
from sch5n.client import keys
from sch5n.client.window import (
    IS_MACOS,
    MIN_WINDOW,
    AppLowMemoryEvent,
    AppPauseEvent,
    AppResumeEvent,
    AppTerminateEvent,
    CharEvent,
    KeyEvent,
    MouseButtonEvent,
    MouseMoveEvent,
    ResizeEvent,
    ScrollEvent,
    TouchEvent,
    TouchPhase,
    VideoMode,
    Window,
    WindowError,
    fold_mods,
    requested_gl_api,
)
from sch5n.log.logger import LOGGER
from sch5n.utility.libraries import find_library

if TYPE_CHECKING:
    from sch5n.client.window import Event

IS_ANDROID = sys.platform == "android"

ES_VERSION = 300
"""The OpenGL ES version asked for, as moderngl writes versions."""

REPEAT_DELAY_MS = 500
"""How long a key is held before it repeats."""
REPEAT_INTERVAL_MS = 33
"""Time between repeats of a held key."""

WINDOWED_ORIGIN = (100, 100)
MIN_VISIBLE = (64, 32)
"""Least part of a window, across and down, that must be on a monitor for
it to be put back where it was."""
"""Where a window that never was windowed appears when leaving fullscreen."""

_SCANCODE_APPLICATION = 101
"""SDL's scancode of the context menu key, which pygame does not name."""

_APP_EVENTS = frozenset({
    pygame.APP_WILLENTERBACKGROUND,
    pygame.APP_DIDENTERBACKGROUND,
    pygame.APP_WILLENTERFOREGROUND,
    pygame.APP_DIDENTERFOREGROUND,
    pygame.APP_LOWMEMORY,
    pygame.APP_TERMINATING,
})
"""What Android does with the app: pause, resume, end it."""

MOUSE_TOUCH_ID = -1
"""SDL's touch device of the touches it makes up from the mouse."""

_PHASES = {
    pygame.FINGERDOWN: TouchPhase.DOWN,
    pygame.FINGERMOTION: TouchPhase.MOVE,
    pygame.FINGERUP: TouchPhase.UP,
}


def _scancode_table() -> dict[int, int]:
    """Map SDL scancodes to `keys.KEY_*` codes.

    Returns:
        dict[int, int]: Every key both know.

    """
    table = {
        pygame.KSCAN_0: keys.KEY_0,
        pygame.KSCAN_KP_0: keys.KEY_KP_0,
        pygame.KSCAN_SPACE: keys.KEY_SPACE,
        pygame.KSCAN_APOSTROPHE: keys.KEY_APOSTROPHE,
        pygame.KSCAN_COMMA: keys.KEY_COMMA,
        pygame.KSCAN_MINUS: keys.KEY_MINUS,
        pygame.KSCAN_PERIOD: keys.KEY_PERIOD,
        pygame.KSCAN_SLASH: keys.KEY_SLASH,
        pygame.KSCAN_SEMICOLON: keys.KEY_SEMICOLON,
        pygame.KSCAN_EQUALS: keys.KEY_EQUAL,
        pygame.KSCAN_LEFTBRACKET: keys.KEY_LEFT_BRACKET,
        pygame.KSCAN_BACKSLASH: keys.KEY_BACKSLASH,
        # ISO keyboards report the key left of Enter as this; glfw calls
        # it backslash too.
        pygame.KSCAN_NONUSHASH: keys.KEY_BACKSLASH,
        pygame.KSCAN_RIGHTBRACKET: keys.KEY_RIGHT_BRACKET,
        pygame.KSCAN_GRAVE: keys.KEY_GRAVE_ACCENT,
        pygame.KSCAN_NONUSBACKSLASH: keys.KEY_WORLD_1,
        pygame.KSCAN_ESCAPE: keys.KEY_ESCAPE,
        # Android's back button: it leaves menus, like Escape.
        pygame.KSCAN_AC_BACK: keys.KEY_ESCAPE,
        pygame.KSCAN_RETURN: keys.KEY_ENTER,
        pygame.KSCAN_TAB: keys.KEY_TAB,
        pygame.KSCAN_BACKSPACE: keys.KEY_BACKSPACE,
        pygame.KSCAN_INSERT: keys.KEY_INSERT,
        pygame.KSCAN_DELETE: keys.KEY_DELETE,
        pygame.KSCAN_RIGHT: keys.KEY_RIGHT,
        pygame.KSCAN_LEFT: keys.KEY_LEFT,
        pygame.KSCAN_DOWN: keys.KEY_DOWN,
        pygame.KSCAN_UP: keys.KEY_UP,
        pygame.KSCAN_PAGEUP: keys.KEY_PAGE_UP,
        pygame.KSCAN_PAGEDOWN: keys.KEY_PAGE_DOWN,
        pygame.KSCAN_HOME: keys.KEY_HOME,
        pygame.KSCAN_END: keys.KEY_END,
        pygame.KSCAN_CAPSLOCK: keys.KEY_CAPS_LOCK,
        pygame.KSCAN_SCROLLLOCK: keys.KEY_SCROLL_LOCK,
        pygame.KSCAN_NUMLOCKCLEAR: keys.KEY_NUM_LOCK,
        pygame.KSCAN_PRINTSCREEN: keys.KEY_PRINT_SCREEN,
        pygame.KSCAN_PAUSE: keys.KEY_PAUSE,
        pygame.KSCAN_KP_PERIOD: keys.KEY_KP_DECIMAL,
        pygame.KSCAN_KP_DIVIDE: keys.KEY_KP_DIVIDE,
        pygame.KSCAN_KP_MULTIPLY: keys.KEY_KP_MULTIPLY,
        pygame.KSCAN_KP_MINUS: keys.KEY_KP_SUBTRACT,
        pygame.KSCAN_KP_PLUS: keys.KEY_KP_ADD,
        pygame.KSCAN_KP_ENTER: keys.KEY_KP_ENTER,
        pygame.KSCAN_KP_EQUALS: keys.KEY_KP_EQUAL,
        pygame.KSCAN_LSHIFT: keys.KEY_LEFT_SHIFT,
        pygame.KSCAN_LCTRL: keys.KEY_LEFT_CONTROL,
        pygame.KSCAN_LALT: keys.KEY_LEFT_ALT,
        pygame.KSCAN_LGUI: keys.KEY_LEFT_SUPER,
        pygame.KSCAN_RSHIFT: keys.KEY_RIGHT_SHIFT,
        pygame.KSCAN_RCTRL: keys.KEY_RIGHT_CONTROL,
        pygame.KSCAN_RALT: keys.KEY_RIGHT_ALT,
        pygame.KSCAN_RGUI: keys.KEY_RIGHT_SUPER,
        _SCANCODE_APPLICATION: keys.KEY_MENU,
        pygame.KSCAN_MENU: keys.KEY_MENU,
    }
    # Runs that are in the same order in both.
    for sdl_first, first, count in (
        (pygame.KSCAN_A, keys.KEY_A, 26),
        (pygame.KSCAN_1, keys.KEY_1, 9),
        (pygame.KSCAN_KP_1, keys.KEY_KP_1, 9),
        (pygame.KSCAN_F1, keys.KEY_F1, 12),
        (pygame.KSCAN_F13, keys.KEY_F13, 12),
    ):
        table.update({sdl_first + i: first + i for i in range(count)})
    return table


SCANCODES = _scancode_table()
"""SDL scancode to `keys.KEY_*` code."""

_MOD_FLAGS = (
    (pygame.KMOD_SHIFT, keys.MOD_SHIFT),
    (pygame.KMOD_CTRL, keys.MOD_CONTROL),
    (pygame.KMOD_ALT, keys.MOD_ALT),
    (pygame.KMOD_GUI, keys.MOD_SUPER),
)

_BUTTONS = {
    pygame.BUTTON_LEFT: keys.MOUSE_BUTTON_LEFT,
    pygame.BUTTON_MIDDLE: keys.MOUSE_BUTTON_MIDDLE,
    pygame.BUTTON_RIGHT: keys.MOUSE_BUTTON_RIGHT,
}
"""pygame's first mouse buttons; it numbers them like SDL."""

_FIRST_EXTRA_BUTTON = pygame.BUTTON_X1
"""pygame's number of the first side button, `keys.MOUSE_BUTTON_4`.

pygame reports the wheel as buttons 4 and 5 (besides wheel events) and
moves SDL's further buttons up by two to make room.
"""


def translate_key(scancode: int) -> int:
    """Give the `keys.KEY_*` code of an SDL scancode.

    Returns:
        int: The code, `KEY_UNKNOWN` for keys glfw has no code for.

    """
    return SCANCODES.get(scancode, keys.KEY_UNKNOWN)


def translate_mods(kmod: int) -> int:
    """Give the `keys.MOD_*` flags of SDL's modifier flags.

    Caps and num lock are left out, as the glfw backend does.

    Returns:
        int: The flags.

    """
    mods = 0
    for sdl_flags, flag in _MOD_FLAGS:
        if kmod & sdl_flags:
            mods |= flag
    return mods


def translate_button(button: int) -> int | None:
    """Give the `keys.MOUSE_BUTTON_*` code of a pygame mouse button.

    Returns:
        int | None: The code; `None` for the wheel, which pygame also
        reports as buttons, and for buttons glfw has no code for.

    """
    if button in _BUTTONS:
        return _BUTTONS[button]
    code = keys.MOUSE_BUTTON_4 + button - _FIRST_EXTRA_BUTTON
    return (
        code if keys.MOUSE_BUTTON_4 <= code <= keys.MOUSE_BUTTON_LAST else None
    )


def _from_touch(event: pygame.event.Event) -> bool:
    """Tell whether SDL made a mouse event up from a touch.

    Returns:
        bool: pygame's `touch` flag, False where it is not set.

    """
    return bool(getattr(event, "touch", False))


def _hints(*, es: bool) -> dict[str, str]:
    """SDL settings to make before its video starts.

    Returns:
        dict[str, str]: Environment variables SDL reads as hints.

    """
    hints = {
        # Desktops match the window to `<NAME>.desktop` by these, which
        # gives it its taskbar icon.
        "SDL_VIDEO_X11_WMCLASS": NAME,
        "SDL_VIDEO_WAYLAND_WMCLASS": NAME,
        # Deliver Android's back button as a key instead of leaving.
        "SDL_ANDROID_TRAP_BACK_BUTTON": "1",
        # SDL's defaults, which the app relies on, made explicit. When
        # Android pauses the app, SDL sends the background events, and
        # once the app has read them it blocks in the event pump until the
        # app comes back, with its audio paused. It keeps the EGL context
        # (only the surface goes) and makes it current again before it
        # sends the foreground events. So the app saves when it hears it
        # goes to the background, and draws nothing until it is back.
        "SDL_ANDROID_BLOCK_ON_PAUSE": "1",
        "SDL_ANDROID_BLOCK_ON_PAUSE_PAUSEAUDIO": "1",
    }
    if es and not IS_ANDROID:
        # On X11, SDL makes ES contexts through GLX unless told otherwise;
        # the ES loader of `render.gles` finds functions through EGL, as
        # on Android.
        hints["SDL_VIDEO_X11_FORCE_EGL"] = "1"
    return hints


def _request_context(*, es: bool) -> None:
    """Tell SDL which OpenGL to make the context for the next window."""
    attributes: tuple[tuple[int, int], ...]
    if es:
        attributes = (
            (pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_ES),
            (pygame.GL_CONTEXT_MAJOR_VERSION, ES_VERSION // 100),
            (pygame.GL_CONTEXT_MINOR_VERSION, ES_VERSION % 100 // 10),
        )
    else:
        attributes = (
            (pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE),
            (pygame.GL_CONTEXT_MAJOR_VERSION, 3),
            (pygame.GL_CONTEXT_MINOR_VERSION, 3),
            (
                pygame.GL_CONTEXT_FLAGS,
                pygame.GL_CONTEXT_FORWARD_COMPATIBLE_FLAG,
            ),
        )
    for attribute, value in attributes:
        pygame.display.gl_set_attribute(attribute, value)


@functools.cache
def _sdl_library() -> ctypes.CDLL | None:
    """Find the SDL library pygame runs on, for what pygame cannot do.

    Returns:
        ctypes.CDLL | None: The library, `None` if it is not found.

    """
    candidates: list[str] = []
    # Linux and Android list the libraries the process has loaded; that
    # is the one pygame uses even if there are other copies around.
    with contextlib.suppress(OSError):
        maps = Path("/proc/self/maps").read_text(encoding="utf-8")
        candidates.extend(
            line.split(maxsplit=5)[-1]
            for line in maps.splitlines()
            if "/libSDL2-" in line or "/libSDL2." in line
        )
    # The wheels bring theirs beside pygame (Windows, macOS).
    packages = Path(pygame.__file__).parent.parent
    for pattern in ("pygame/**/*SDL2*", "pygame_ce.libs/*SDL2*"):
        candidates.extend(str(path) for path in sorted(packages.glob(pattern)))
    if found := find_library("SDL2"):
        candidates.append(found)
    for candidate in dict.fromkeys(candidates):
        try:
            library = ctypes.CDLL(candidate)
        except OSError:
            continue
        if hasattr(library, "SDL_GL_SetSwapInterval"):
            return library
    return None


def set_swap_interval(interval: int) -> bool:
    """Set how many display refreshes a buffer swap waits for.

    pygame only sets it with the window's mode, and destroys the window
    when the driver cannot; this asks SDL directly.

    Returns:
        bool: Whether it was set.

    """
    library = _sdl_library()
    if library is None:
        return interval == 0
    function = library.SDL_GL_SetSwapInterval
    function.argtypes = [ctypes.c_int]
    function.restype = ctypes.c_int
    result: int = function(interval)
    return result == 0


def window_display() -> int:
    """Find the display the window is on, which pygame does not tell.

    SDL knows even on Wayland, which never says where windows are: there
    it follows the displays the window enters.

    Returns:
        int: The display's index; 0 where SDL cannot tell.

    """
    library = _sdl_library()
    if library is None:
        return 0
    current = library.SDL_GL_GetCurrentWindow
    current.argtypes = []
    current.restype = ctypes.c_void_p
    display_index = library.SDL_GetWindowDisplayIndex
    display_index.argtypes = [ctypes.c_void_p]
    display_index.restype = ctypes.c_int
    window = current()
    found: int = display_index(window) if window else -1
    return max(found, 0)


def _surface(pixels: np.ndarray) -> pygame.Surface:
    """Make a pygame surface of an RGBA array `(height, width, 4)`.

    Returns:
        pygame.Surface: A copy of the pixels.

    """
    height, width = pixels.shape[:2]
    data = np.ascontiguousarray(pixels, dtype=np.uint8).tobytes()
    return pygame.image.frombytes(data, (width, height), "RGBA")


class SdlCursor:
    """The OS mouse cursor over the SDL window."""

    @staticmethod
    def hide() -> None:
        """Hide the OS cursor while it is over the window."""
        pygame.mouse.set_visible(False)

    def set_image(
        self, pixels: np.ndarray, hotspot: tuple[int, int] = (0, 0)
    ) -> None:
        """Show the OS cursor, looking like an RGBA image.

        Where SDL cannot make cursors of images, the system's shows.
        """
        try:
            pygame.mouse.set_cursor(
                pygame.cursors.Cursor(hotspot, _surface(pixels))
            )
        except pygame.error:
            self.use_system()
            return
        pygame.mouse.set_visible(True)

    @staticmethod
    def use_system() -> None:
        """Show the operating system's normal pointer."""
        with contextlib.suppress(pygame.error):
            pygame.mouse.set_cursor(pygame.SYSTEM_CURSOR_ARROW)
        pygame.mouse.set_visible(True)

    @property
    def visible(self) -> bool:
        """Whether the OS cursor is shown over the window."""
        return pygame.mouse.get_visible()

    def release(self) -> None:
        """Nothing to free: pygame frees a cursor when another replaces it."""


class SdlDisplay:
    """How the SDL window covers the screen.

    Borderless is SDL's desktop fullscreen; exclusive fullscreen sets the
    size of the mode but not its refresh rate. Both cover the monitor the
    window is on. On Android the window always covers the screen.
    """

    def __init__(self, window: SdlWindow) -> None:
        """Control the display mode of a window."""
        self._window = window
        self._fullscreen = False
        self._windowed: tuple[int, int, int, int] | None = None
        """Position and size to come back to, while covering a monitor."""

    @property
    def is_fullscreen(self) -> bool:
        """Whether the window covers a monitor, borderless or exclusive."""
        return IS_ANDROID or self._fullscreen

    def resize_windowed(self, size: tuple[int, int]) -> None:
        """Give the window `size`, now, or when it goes back to windowed."""
        if not self.is_fullscreen:
            self._window.set_mode(size, 0)
        elif self._windowed is not None:
            self._windowed = (*self._windowed[:2], *size)

    @staticmethod
    def _display() -> int:
        """Find the monitor the window is on.

        Returns:
            int: SDL's index of it; 0, the first, if SDL lists no such.

        """
        index = window_display()
        known = min(
            len(pygame.display.get_desktop_sizes()),
            len(pygame.display.get_desktop_refresh_rates()),
        )
        return index if index < known else 0

    def desktop_mode(self) -> VideoMode | None:
        """Get the mode the monitor the window is on runs at now.

        Returns:
            VideoMode | None: The mode, `None` without a monitor.

        """
        sizes = pygame.display.get_desktop_sizes()
        rates = pygame.display.get_desktop_refresh_rates()
        if not sizes or not rates:
            return None
        index = self._display()
        return VideoMode(*sizes[index], rates[index])

    def video_modes(self) -> list[VideoMode]:
        """List the sizes the monitor offers, at its desktop rate.

        Returns:
            list[VideoMode]: Each once, the largest first.

        """
        desktop = self.desktop_mode()
        if desktop is None:
            return []
        modes = {desktop}
        listed = (
            []
            if IS_ANDROID
            else pygame.display.list_modes(display=self._display())
        )
        if isinstance(listed, list):
            modes.update(VideoMode(w, h, desktop.refresh) for w, h in listed)
        return sorted(
            modes,
            key=lambda m: (m.width * m.height, m.width, m.refresh),
            reverse=True,
        )

    def _remember_windowed(self) -> None:
        """Note where the window is, for leaving fullscreen to put it back."""
        if self.is_fullscreen or self._windowed is not None:
            return
        self._windowed = (
            *pygame.display.get_window_position(),
            *pygame.display.get_window_size(),
        )

    def leave_fullscreen(self, size: tuple[int, int]) -> None:
        """Go back to a decorated window where it was; `size` if unknown."""
        if not self.is_fullscreen or IS_ANDROID:
            return
        x, y, width, height = self._windowed or (*WINDOWED_ORIGIN, *size)
        # pygame sizes the window before it leaves fullscreen, which SDL
        # ignores; the second time it is a window and takes the size.
        self._window.set_mode((width, height), 0)
        self._window.set_mode((width, height), 0)
        pygame.display.set_window_position((x, y))
        self._fullscreen = False
        self._windowed = None

    def enter_exclusive(self, mode: VideoMode) -> None:
        """Take the monitor over, at the size of `mode`."""
        if IS_ANDROID:
            return
        self._remember_windowed()
        self._window.set_mode(mode.size, pygame.FULLSCREEN)
        self._fullscreen = True

    def enter_borderless(self) -> None:
        """Cover the monitor at its desktop mode, without taking it over."""
        if IS_ANDROID:
            return
        self._remember_windowed()
        # pygame makes a fullscreen window of the desktop's size SDL's
        # desktop fullscreen.
        self._window.set_mode((0, 0), pygame.FULLSCREEN)
        self._fullscreen = True

    @staticmethod
    def _knows_position() -> bool:
        """Check whether SDL can tell and set where the window is.

        Returns:
            bool: False on Android, where it covers the screen, and on
            Wayland, which never tells.

        """
        return not IS_ANDROID and pygame.display.get_driver() != "wayland"

    def windowed_position(self) -> tuple[int, int] | None:
        """Tell where the window is, or comes back to from fullscreen.

        Returns:
            tuple[int, int] | None: Its top left; `None` where SDL cannot
            tell, or fullscreen without a windowed place to return to.

        """
        if not self._knows_position():
            return None
        if self.is_fullscreen:
            return None if self._windowed is None else self._windowed[:2]
        x, y = pygame.display.get_window_position()
        return x, y

    def place(self, pos: tuple[int, int]) -> None:
        """Move the window to `pos`, if enough of it is then on a monitor.

        SDL does not tell where monitors are, so they count as side by
        side, left to right.
        """
        if not self._knows_position():
            return
        sizes = pygame.display.get_desktop_sizes()
        right = sum(w for w, _ in sizes)
        bottom = max((h for _, h in sizes), default=0)
        width, _ = pygame.display.get_window_size()
        x, y = pos
        if (
            x + width >= MIN_VISIBLE[0]
            and x <= right - MIN_VISIBLE[0]
            and 0 <= y <= bottom - MIN_VISIBLE[1]
        ):
            pygame.display.set_window_position(pos)


class SdlWindow(Window):  # ruff: ignore[too-many-public-methods]
    """Owns the SDL window. Input arrives as `Event`s via `poll`."""

    _current: ClassVar[SdlWindow | None] = None
    """The open window, for `set_vsync`."""
    _epoch: ClassVar[float] = time.perf_counter()
    """When `time` counts from: when the last window opened."""
    soft_keyboard: ClassVar[bool] = IS_ANDROID
    """Whether text input shows an on-screen keyboard, so it is on only
    while a field has the focus. SDL has it on from the start on desktops,
    which this leaves alone: typed characters always arrive there, as with
    glfw, which shortcuts like `/` for commands rely on."""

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
            WindowError: SDL failed.

        """
        self._es = requested_gl_api() == "es"
        for name, value in _hints(es=self._es).items():
            os.environ.setdefault(name, value)
        try:
            pygame.display.init()
        except pygame.error as error:
            msg = f"Could not initialize SDL video: {error}"
            raise WindowError(msg) from error
        _request_context(es=self._es)
        self._vsync = vsync
        self._hidden = 0 if visible else pygame.HIDDEN
        try:
            if IS_ANDROID:
                self.set_mode((0, 0), pygame.FULLSCREEN)
            else:
                self.set_mode(size, 0)
        except pygame.error as error:
            pygame.display.quit()
            wanted = "OpenGL ES 3.0" if self._es else "OpenGL 3.3"
            msg = f"Could not create a window with {wanted}: {error}"
            raise WindowError(msg) from error
        pygame.display.set_caption(title)
        pygame.key.set_repeat(REPEAT_DELAY_MS, REPEAT_INTERVAL_MS)
        SdlWindow._epoch = time.perf_counter()
        SdlWindow._current = self

        self._events = []
        self._held: dict[int, int] = {}
        """`keys.KEY_*` code of each held key, by scancode."""
        self._buttons: set[int] = set()
        """`keys.MOUSE_BUTTON_*` codes of the held buttons."""
        self._should_close = False
        self._typing = False
        """Whether a text field has the focus, after `start_text_input`."""
        self._background = False
        """Whether the app is in the background, where it may not draw."""
        self._mouse = self._read_mouse()
        self.cursor = SdlCursor()
        self.display = SdlDisplay(self)

    def set_mode(self, size: tuple[int, int], extra: int) -> None:
        """Set the window's size and flags, keeping its OpenGL context.

        `extra` is 0 for a window, or `pygame.FULLSCREEN`. Raises
        `pygame.error` if SDL cannot.
        """
        flags = (
            pygame.OPENGL
            | pygame.DOUBLEBUF
            | pygame.RESIZABLE
            | self._hidden
            | extra
        )
        # Not pygame's `vsync`: where the driver cannot wait for the
        # refresh, it fails after destroying the window and its context.
        pygame.display.set_mode(size, flags)
        self._limit_size()
        self._apply_vsync()

    @staticmethod
    def _limit_size() -> None:
        """Keep the window from being dragged smaller than `MIN_WINDOW`.

        SDL forgets the limit whenever the mode is set, so it is given
        again each time.
        """
        if IS_ANDROID:
            return
        # Reaching the window through the display module is what pygame
        # warns about, as a hint towards its own window class.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            pygame.Window.from_display_module().minimum_size = MIN_WINDOW

    def _apply_vsync(self) -> None:
        """Set the swap interval of the context to the vsync wanted."""
        if not set_swap_interval(1 if self._vsync else 0) and self._vsync:
            # Some drivers cannot (like a virtual X server); glfw goes on
            # without, and so does this.
            LOGGER.info("No vsync: %s", pygame.get_error())

    @staticmethod
    def _read_mouse() -> tuple[float, float]:
        x, y = pygame.mouse.get_pos()
        return (float(x), float(y))

    def _handle(self, event: pygame.event.Event) -> None:
        """Turn an SDL event into ours, or note what it says."""
        match event.type:
            case pygame.KEYDOWN | pygame.KEYUP:
                self._on_key(event)
            case pygame.TEXTINPUT:
                self._events.extend(CharEvent(char) for char in event.text)
            case pygame.MOUSEBUTTONDOWN | pygame.MOUSEBUTTONUP:
                self._on_mouse_button(event)
            case pygame.MOUSEMOTION:
                self._mouse = (float(event.pos[0]), float(event.pos[1]))
                self._events.append(
                    MouseMoveEvent(self._mouse, _from_touch(event))
                )
            case pygame.FINGERDOWN | pygame.FINGERMOTION | pygame.FINGERUP:
                self._on_finger(event)
            case pygame.MOUSEWHEEL:
                # SDL counts sideways scrolling to the right, glfw to the
                # left.
                dx = -event.precise_x if event.precise_x else 0.0
                self._events.append(
                    ScrollEvent(dx, event.precise_y, self.held_mods())
                )
            case (
                pygame.WINDOWSIZECHANGED
                | pygame.WINDOWFOCUSGAINED
                | pygame.WINDOWFOCUSLOST
                | pygame.WINDOWMINIMIZED
                | pygame.WINDOWRESTORED
            ):
                self._on_window_event(event)
            case pygame.QUIT | pygame.WINDOWCLOSE:
                self._should_close = True
            case event_type if event_type in _APP_EVENTS:
                self._on_app_event(event_type)
            case _:
                pass

    def _on_window_event(self, event: pygame.event.Event) -> None:
        """Note a new size, or the focus coming or going."""
        match event.type:
            case pygame.WINDOWSIZECHANGED:
                self._events.append(ResizeEvent(event.x, event.y))
            case pygame.WINDOWRESTORED:
                self.minimized = False
            case _ if IS_ANDROID:
                pass  # The app events tell of going to the background.
            case pygame.WINDOWFOCUSGAINED:
                self.minimized = False
                self._note_focus(focused=True)
            case pygame.WINDOWMINIMIZED:
                self.minimized = True
                # Restoring gives the focus back.
                self._let_go()
                self._note_focus(focused=False)
            case _:
                self._let_go()
                self._note_focus(focused=False)

    def _let_go(self) -> None:
        """Release every held key and mouse button: the focus is going.

        Their releases go to another window, so without this a key held
        while switching away would still count as held on returning (the
        player walking on by itself), and a button would leave a drag
        going. glfw does the same on its own.
        """
        if not self._focused:
            return
        mods = self.held_mods()
        for key in list(self._held.values()):
            self._events.append(KeyEvent(key, keys.RELEASE, mods))
        self._held.clear()
        for button in sorted(self._buttons):
            self._events.append(
                MouseButtonEvent(button, keys.RELEASE, mods, self._mouse)
            )
        self._buttons.clear()

    def _on_app_event(self, event_type: int) -> None:
        """Note what Android does with the app, once for each change."""
        match event_type:
            case (
                pygame.APP_WILLENTERBACKGROUND | pygame.APP_DIDENTERBACKGROUND
            ):
                if not self._background:
                    self._background = True
                    self._events.append(AppPauseEvent())
            case pygame.APP_DIDENTERFOREGROUND:
                # SDL made the context current again before sending it.
                if self._background:
                    self._background = False
                    self._events.append(AppResumeEvent())
            case pygame.APP_LOWMEMORY:
                self._events.append(AppLowMemoryEvent())
            case pygame.APP_TERMINATING:
                self._should_close = True
                self._events.append(AppTerminateEvent())
            case _:
                pass

    def _on_key(self, event: pygame.event.Event) -> None:
        key = translate_key(event.scancode)
        if event.type == pygame.KEYUP:
            self._held.pop(event.scancode, None)
            action = keys.RELEASE
        else:
            # pygame repeats held keys itself, as more key downs.
            repeat = event.scancode in self._held
            action = keys.REPEAT if repeat else keys.PRESS
            self._held[event.scancode] = key
        mods = fold_mods(translate_mods(event.mod))
        self._events.append(KeyEvent(key, action, mods))

    def _on_mouse_button(self, event: pygame.event.Event) -> None:
        button = translate_button(event.button)
        if button is None:
            return
        if event.type == pygame.MOUSEBUTTONDOWN:
            self._buttons.add(button)
            action = keys.PRESS
        else:
            self._buttons.discard(button)
            action = keys.RELEASE
        pos = (float(event.pos[0]), float(event.pos[1]))
        self._events.append(
            MouseButtonEvent(
                button, action, self.held_mods(), pos, _from_touch(event)
            )
        )

    def _on_finger(self, event: pygame.event.Event) -> None:
        """Pass a touch on, in window coordinates, unless the mouse made it."""
        if event.touch_id == MOUSE_TOUCH_ID:
            return
        width, height = pygame.display.get_window_size()
        pos = (float(event.x) * width, float(event.y) * height)
        self._events.append(
            TouchEvent(int(event.finger_id), _PHASES[event.type], pos)
        )

    @property
    @override
    def is_gles(self) -> bool:
        return self._es

    @property
    @override
    def clipboard(self) -> str:
        return pygame.scrap.get_text()

    @clipboard.setter
    @override
    def clipboard(self, text: str) -> None:
        pygame.scrap.put_text(text)

    @override
    def poll(self) -> list[Event]:
        for event in pygame.event.get():
            self._handle(event)
        self._mouse = self._read_mouse()
        events, self._events = self._events, []
        return events

    @property
    @override
    def size(self) -> tuple[int, int]:
        return pygame.display.get_window_size()

    @property
    @override
    def framebuffer_size(self) -> tuple[int, int]:
        # Without SDL's high DPI flag, the drawable is as big as the
        # window; on Android both are in pixels.
        return pygame.display.get_window_size()

    @property
    @override
    def should_close(self) -> bool:
        return self._should_close

    @override
    def is_key_down(self, key: int) -> bool:
        return key in self._held.values()

    @override
    def is_mouse_down(self, button: int) -> bool:
        return button in self._buttons

    @override
    def set_title(self, title: str) -> None:
        pygame.display.set_caption(title)

    @override
    def set_icon(self, pixels: np.ndarray) -> None:
        """Set the window icon from an RGBA array `(height, width, 4)`.

        Does nothing on macOS, where the Dock icon belongs to the app, and
        on Android, where the launcher's icon is the app's.
        """
        if IS_MACOS or IS_ANDROID:
            return
        pygame.display.set_icon(_surface(pixels))

    @staticmethod
    @override
    def set_vsync(*, vsync: bool) -> None:
        if SdlWindow._current is not None:
            SdlWindow._current.use_vsync(vsync=vsync)

    def use_vsync(self, *, vsync: bool) -> None:
        """Wait for the display refresh when presenting frames."""
        self._vsync = vsync
        self._apply_vsync()

    @override
    def close(self, *, requested: bool = True) -> None:
        self._should_close = requested

    @property
    @override
    def text_input_active(self) -> bool:
        return self._typing or not self.soft_keyboard

    @override
    def start_text_input(self) -> None:
        self._typing = True
        if self.soft_keyboard:
            pygame.key.start_text_input()

    @override
    def stop_text_input(self) -> None:
        self._typing = False
        if self.soft_keyboard:
            pygame.key.stop_text_input()

    @override
    def set_text_input_rect(self, rect: tuple[int, int, int, int]) -> None:
        pygame.key.set_text_input_rect(rect)

    @override
    def swap(self) -> None:
        if self._background:
            # The surface is gone; SDL may not have blocked yet.
            return
        pygame.display.flip()

    @override
    def destroy(self) -> None:
        self.cursor.release()
        if SdlWindow._current is self:
            SdlWindow._current = None
        # Only the display: pygame's mixer and fonts stay.
        pygame.display.quit()

    @staticmethod
    @override
    def time() -> float:
        return time.perf_counter() - SdlWindow._epoch


BACKEND = SdlWindow
"""The `Window` of this backend, for `window.backend_class`."""
