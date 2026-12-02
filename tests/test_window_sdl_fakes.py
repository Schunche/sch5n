# Copyright (c) 2026 Schunche
"""The SDL backend's display, cursor and events, against a fake pygame."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import numpy as np
import pygame
import pytest

from sch5n.client import keys, window_sdl
from sch5n.client.window import (
    AppLowMemoryEvent,
    AppPauseEvent,
    AppResumeEvent,
    AppTerminateEvent,
    FocusEvent,
    KeyEvent,
    MouseButtonEvent,
    ResizeEvent,
    VideoMode,
    WindowError,
)
from sch5n.client.window_sdl import SdlCursor, SdlDisplay, SdlWindow

PIXELS = np.zeros((2, 2, 4), dtype=np.uint8)


class FakeWindow:
    """Records the modes a display asks for."""

    def __init__(self) -> None:
        """Start without calls."""
        self.modes: list[tuple[tuple[int, int], int]] = []

    def set_mode(self, size: tuple[int, int], extra: int) -> None:
        """Remember a request."""
        self.modes.append((size, extra))


def fake_display(
    monkeypatch: pytest.MonkeyPatch,
    *,
    driver: str = "x11",
    sizes: tuple[tuple[int, int], ...] = ((1920, 1080), (1280, 720)),
    position: tuple[int, int] = (30, 40),
) -> list[tuple[int, int]]:
    """Fake pygame's display functions.

    Returns:
        list[tuple[int, int]]: Where windows were moved to.

    """
    moved: list[tuple[int, int]] = []
    monkeypatch.setattr(pygame.display, "get_driver", lambda: driver)
    monkeypatch.setattr(pygame.display, "get_desktop_sizes", lambda: sizes)
    monkeypatch.setattr(
        pygame.display, "get_desktop_refresh_rates", lambda: (60, 144)
    )
    monkeypatch.setattr(
        pygame.display, "get_window_position", lambda: position
    )
    monkeypatch.setattr(pygame.display, "get_window_size", lambda: (800, 600))
    monkeypatch.setattr(pygame.display, "set_window_position", moved.append)
    monkeypatch.setattr(window_sdl, "window_display", lambda: 0)
    monkeypatch.setattr(
        pygame.display,
        "list_modes",
        lambda display=0: [(800, 600)],  # ruff: ignore[unused-lambda-argument]
    )
    return moved


def make_display() -> tuple[SdlDisplay, FakeWindow]:
    """Make a display over a fake window.

    Returns:
        tuple[SdlDisplay, FakeWindow]: Both.

    """
    fake = FakeWindow()
    return SdlDisplay(cast("Any", fake)), fake


def test_fullscreen_round_trip(monkeypatch: pytest.MonkeyPatch) -> None:
    """Entering remembers the window, leaving puts it back."""
    fake_display(monkeypatch)
    display, fake = make_display()
    assert not display.is_fullscreen
    display.enter_borderless()
    assert display.is_fullscreen
    assert display.windowed_position() == (30, 40)
    display.resize_windowed((500, 400))
    assert display._windowed == (30, 40, 500, 400)  # ruff: ignore[private-member-access]
    display.enter_exclusive(VideoMode(640, 480, 60))
    assert fake.modes[-1] == ((640, 480), pygame.FULLSCREEN)
    moved = fake_display(monkeypatch)
    display.leave_fullscreen((10, 10))
    assert not display.is_fullscreen
    assert moved == [(30, 40)]
    assert fake.modes[-1] == ((500, 400), 0)
    # Already windowed: nothing happens.
    display.leave_fullscreen((10, 10))
    display.resize_windowed((700, 500))
    assert fake.modes[-1] == ((700, 500), 0)


def test_leaving_without_a_remembered_place(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The origin and the given size are used."""
    moved = fake_display(monkeypatch)
    display, fake = make_display()
    display._fullscreen = True  # ruff: ignore[private-member-access]
    assert display.windowed_position() is None
    display.leave_fullscreen((320, 200))
    assert fake.modes[-1] == ((320, 200), 0)
    assert moved == [window_sdl.WINDOWED_ORIGIN]


def test_modes_listing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Modes come largest first at the desktop rate; none without monitors."""
    fake_display(monkeypatch)
    display, _ = make_display()
    assert display.video_modes() == [
        VideoMode(1920, 1080, 60),
        VideoMode(800, 600, 60),
    ]
    monkeypatch.setattr(pygame.display, "list_modes", lambda display=0: -1)  # ruff: ignore[unused-lambda-argument]
    assert display.video_modes() == [VideoMode(1920, 1080, 60)]
    monkeypatch.setattr(pygame.display, "get_desktop_sizes", lambda: ())
    assert display.desktop_mode() is None
    assert display.video_modes() == []


def test_wayland_never_tells_or_places(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On Wayland the position is unknown and not set."""
    moved = fake_display(monkeypatch, driver="wayland")
    display, _ = make_display()
    assert display.windowed_position() is None
    display.place((10, 10))
    assert not moved


def test_place_needs_enough_on_a_monitor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Positions off the monitors are ignored."""
    moved = fake_display(monkeypatch)
    display, _ = make_display()
    assert display.windowed_position() == (30, 40)
    display.place((100, 100))
    display.place((5000, 100))
    display.place((100, 5000))
    display.place((100, -10))
    assert moved == [(100, 100)]


def test_cursor_images_and_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """An image becomes a cursor; a failure shows the system pointer."""
    visible: list[bool] = []
    cursors: list[object] = []
    monkeypatch.setattr(pygame.mouse, "set_visible", visible.append)
    monkeypatch.setattr(pygame.mouse, "set_cursor", cursors.append)
    monkeypatch.setattr(pygame.mouse, "get_visible", lambda: True)
    cursor = SdlCursor()
    cursor.hide()
    assert visible == [False]
    cursor.set_image(PIXELS, (1, 1))
    assert visible == [False, True]
    assert len(cursors) == 1
    assert cursor.visible
    cursor.release()

    def refuse(_cursor: object) -> None:
        msg = "no cursors"
        raise pygame.error(msg)

    monkeypatch.setattr(pygame.mouse, "set_cursor", refuse)
    cursor.set_image(PIXELS)
    assert visible[-1]
    cursor.use_system()


def window_without_sdl() -> SdlWindow:
    """Make a window object that never opened anything.

    Returns:
        SdlWindow: A bare one.

    """
    opened = object.__new__(SdlWindow)
    opened._events = []
    opened._background = False
    opened._should_close = False
    opened._typing = False
    opened._es = False
    opened._focused = True
    opened._held = {}
    opened._buttons = set()
    return opened


def app_event(opened: SdlWindow, kind: int) -> None:
    """Send an app event to a window."""
    opened._handle(pygame.event.Event(kind))  # ruff: ignore[private-member-access]


def test_app_events() -> None:
    """Background and foreground are reported once each."""
    opened = window_without_sdl()
    app_event(opened, pygame.APP_WILLENTERBACKGROUND)
    app_event(opened, pygame.APP_DIDENTERBACKGROUND)
    app_event(opened, pygame.APP_DIDENTERFOREGROUND)
    app_event(opened, pygame.APP_DIDENTERFOREGROUND)
    app_event(opened, pygame.APP_LOWMEMORY)
    app_event(opened, pygame.APP_WILLENTERFOREGROUND)
    app_event(opened, pygame.APP_TERMINATING)
    assert opened._events == [  # ruff: ignore[private-member-access]
        AppPauseEvent(),
        AppResumeEvent(),
        AppLowMemoryEvent(),
        AppTerminateEvent(),
    ]
    assert opened.should_close
    assert not opened.is_gles


def test_close_events_and_simple_properties(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Quit closes; text input, clipboard, title and sizes pass through."""
    opened = window_without_sdl()
    app_event(opened, pygame.WINDOWCLOSE)
    assert opened.should_close
    opened.close(requested=False)
    assert not opened.should_close
    app_event(opened, pygame.QUIT)
    assert opened.should_close
    assert opened.text_input_active
    monkeypatch.setattr(SdlWindow, "soft_keyboard", True)
    assert not opened.text_input_active
    calls = MagicMock()
    monkeypatch.setattr(pygame.key, "start_text_input", calls.start)
    monkeypatch.setattr(pygame.key, "stop_text_input", calls.stop)
    monkeypatch.setattr(pygame.key, "set_text_input_rect", calls.rect)
    opened.start_text_input()
    assert opened.text_input_active
    opened.set_text_input_rect((1, 2, 3, 4))
    opened.stop_text_input()
    calls.start.assert_called_once()
    calls.stop.assert_called_once()
    calls.rect.assert_called_once_with((1, 2, 3, 4))
    monkeypatch.setattr(pygame.display, "get_window_size", lambda: (7, 8))
    assert opened.size == opened.framebuffer_size == (7, 8)
    monkeypatch.setattr(pygame.display, "set_caption", calls.caption)
    opened.set_title("t")
    calls.caption.assert_called_once_with("t")
    monkeypatch.setattr(pygame.scrap, "get_text", lambda: "clip")
    monkeypatch.setattr(pygame.scrap, "put_text", calls.put)
    assert opened.clipboard == "clip"
    opened.clipboard = "new"
    calls.put.assert_called_once_with("new")
    assert opened.is_key_down(1) is False
    assert opened.is_mouse_down(1) is False


def test_swap_icon_and_vsync(monkeypatch: pytest.MonkeyPatch) -> None:
    """Swapping is skipped in the background; the icon is set on desktops."""
    opened = window_without_sdl()
    calls = MagicMock()
    monkeypatch.setattr(pygame.display, "flip", calls.flip)
    monkeypatch.setattr(pygame.display, "set_icon", calls.icon)
    opened.swap()
    calls.flip.assert_called_once()
    opened._background = True  # ruff: ignore[private-member-access]
    opened.swap()
    calls.flip.assert_called_once()
    monkeypatch.setattr(window_sdl, "IS_MACOS", False)
    monkeypatch.setattr(window_sdl, "IS_ANDROID", False)
    opened.set_icon(PIXELS)
    calls.icon.assert_called_once()
    monkeypatch.setattr(window_sdl, "IS_MACOS", True)
    opened.set_icon(PIXELS)
    calls.icon.assert_called_once()
    monkeypatch.setattr(SdlWindow, "_current", None)
    SdlWindow.set_vsync(vsync=True)
    monkeypatch.setattr(SdlWindow, "_current", opened)
    use = MagicMock()
    monkeypatch.setattr(opened, "use_vsync", use, raising=False)
    SdlWindow.set_vsync(vsync=False)
    use.assert_called_once_with(vsync=False)


def test_focus_and_resize_events() -> None:
    """Window events give resizes and, off Android, focus changes."""
    opened = window_without_sdl()
    opened._note_focus = lambda *, focused: opened._events.append(  # ruff: ignore[private-member-access]
        FocusEvent(focused=focused)
    )
    opened._handle(pygame.event.Event(pygame.WINDOWSIZECHANGED, x=3, y=4))  # ruff: ignore[private-member-access]
    opened._handle(pygame.event.Event(pygame.WINDOWFOCUSGAINED))  # ruff: ignore[private-member-access]
    opened._handle(pygame.event.Event(pygame.WINDOWMINIMIZED))  # ruff: ignore[private-member-access]
    assert opened._events == [  # ruff: ignore[private-member-access]
        ResizeEvent(3, 4),
        FocusEvent(focused=True),
        FocusEvent(focused=False),
    ]


def test_losing_the_focus_releases_held_keys_and_buttons() -> None:
    """Their releases go to another window, so the window sends them."""
    opened = window_without_sdl()
    opened._mouse = (5.0, 6.0)  # ruff: ignore[private-member-access]
    opened._held = {1: keys.KEY_D, 2: keys.KEY_LEFT_SHIFT}  # ruff: ignore[private-member-access]
    opened._buttons = {keys.MOUSE_BUTTON_LEFT}  # ruff: ignore[private-member-access]
    opened._handle(pygame.event.Event(pygame.WINDOWFOCUSLOST))  # ruff: ignore[private-member-access]
    events = opened._events  # ruff: ignore[private-member-access]
    assert [(e.key, e.action) for e in events if isinstance(e, KeyEvent)] == [
        (keys.KEY_D, keys.RELEASE),
        (keys.KEY_LEFT_SHIFT, keys.RELEASE),
    ]
    released = [e for e in events if isinstance(e, MouseButtonEvent)]
    assert [(e.button, e.action, e.pos) for e in released] == [
        (keys.MOUSE_BUTTON_LEFT, keys.RELEASE, (5.0, 6.0))
    ]
    assert not opened.is_key_down(keys.KEY_D)
    assert not opened.is_mouse_down(keys.MOUSE_BUTTON_LEFT)


def test_hints_and_contexts(monkeypatch: pytest.MonkeyPatch) -> None:
    """ES forces EGL off Android; contexts are requested per API."""
    monkeypatch.setattr(window_sdl, "IS_ANDROID", False)
    assert window_sdl._hints(es=True)["SDL_VIDEO_X11_FORCE_EGL"] == "1"  # ruff: ignore[private-member-access]
    assert "SDL_VIDEO_X11_FORCE_EGL" not in window_sdl._hints(es=False)  # ruff: ignore[private-member-access]
    attributes: list[tuple[int, int]] = []
    monkeypatch.setattr(
        pygame.display,
        "gl_set_attribute",
        lambda a, v: attributes.append((a, v)),
    )
    window_sdl._request_context(es=True)  # ruff: ignore[private-member-access]
    assert (pygame.GL_CONTEXT_MAJOR_VERSION, 3) in attributes
    assert (pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_ES) in (
        attributes
    )
    attributes.clear()
    window_sdl._request_context(es=False)  # ruff: ignore[private-member-access]
    assert len(attributes) == 4  # ruff: ignore[magic-value-comparison]


def test_swap_interval_without_and_with_a_library(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without SDL's library only interval 0 counts as set."""
    monkeypatch.setattr(window_sdl, "_sdl_library", lambda: None)
    assert window_sdl.set_swap_interval(0)
    assert not window_sdl.set_swap_interval(1)
    results = iter((0, -1))
    library = SimpleNamespace(SDL_GL_SetSwapInterval=lambda _i: next(results))
    monkeypatch.setattr(window_sdl, "_sdl_library", lambda: library)
    assert window_sdl.set_swap_interval(1)
    assert not window_sdl.set_swap_interval(1)


def test_failing_init_is_a_window_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SDL failing to start video, or to make a window, is explained."""

    def refuse(*_args: object) -> None:
        msg = "boom"
        raise pygame.error(msg)

    monkeypatch.setattr(pygame.display, "init", refuse)
    with pytest.raises(WindowError, match="initialize SDL video: boom"):
        SdlWindow("t", (10, 10))
    monkeypatch.setattr(pygame.display, "init", lambda: None)
    monkeypatch.setattr(pygame.display, "gl_set_attribute", lambda *_: None)
    monkeypatch.setattr(pygame.display, "set_mode", refuse)
    quit_calls = MagicMock()
    monkeypatch.setattr(pygame.display, "quit", quit_calls)
    with pytest.raises(WindowError, match="create a window with OpenGL"):
        SdlWindow("t", (10, 10))
    quit_calls.assert_called_once()
