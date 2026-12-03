# Copyright (c) 2026 Schunche
"""The glfw backend's window and display, against a fake glfw."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import glfw
import numpy as np
import pytest

from sch5n.client import keys, window_glfw
from sch5n.client.window import (
    MIN_WINDOW,
    CharEvent,
    KeyEvent,
    MouseButtonEvent,
    MouseMoveEvent,
    ResizeEvent,
    ScrollEvent,
    VideoMode,
    WindowError,
    request_window,
)
from sch5n.client.window_glfw import GlfwWindow
from tests.test_window_backends import fake_monitors, glfw_display

HANDLE = object()
SIZE = (800, 600)


def bare_window() -> GlfwWindow:
    """Make a window object without a glfw window.

    Returns:
        GlfwWindow: A bare one.

    """
    opened = object.__new__(GlfwWindow)
    opened.handle = cast("Any", HANDLE)
    opened._events = []
    opened._mouse = (0.0, 0.0)
    return opened


def test_callbacks_become_events(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each glfw callback queues its event; `poll` hands them over."""
    monkeypatch.setattr(glfw, "get_cursor_pos", lambda _w: (5.0, 6.0))
    monkeypatch.setattr(glfw, "poll_events", lambda: None)
    opened = bare_window()
    monkeypatch.setattr(opened, "held_mods", lambda: 0)
    opened._on_key(None, keys.KEY_A, 0, keys.PRESS, 0)  # ruff: ignore[private-member-access]
    opened._on_mouse_button(None, keys.MOUSE_BUTTON_1, keys.PRESS, 0)  # ruff: ignore[private-member-access]
    opened._on_mouse_move(None, 1.0, 2.0)  # ruff: ignore[private-member-access]
    opened._on_scroll(None, 0.0, 1.0)  # ruff: ignore[private-member-access]
    opened._on_resize(None, 3, 4)  # ruff: ignore[private-member-access]
    opened._on_char(None, ord("x"))  # ruff: ignore[private-member-access]
    events = opened.poll()
    assert [type(e) for e in events] == [
        KeyEvent,
        MouseButtonEvent,
        MouseMoveEvent,
        ScrollEvent,
        ResizeEvent,
        CharEvent,
    ]
    assert opened.poll() == []


def test_a_new_scale_without_a_new_size_is_a_resize(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A window moved to a sharper monitor needs its viewport again."""
    monkeypatch.setattr(glfw, "get_window_size", lambda _w: (640, 480))
    opened = bare_window()
    opened._on_framebuffer(None, 1280, 960)  # ruff: ignore[private-member-access]
    assert opened._events == [ResizeEvent(640, 480)]  # ruff: ignore[private-member-access]
    # An ordinary resize says both; the app lays out once for it.
    opened._events = []  # ruff: ignore[private-member-access]
    opened._on_resize(None, 640, 480)  # ruff: ignore[private-member-access]
    opened._on_framebuffer(None, 640, 480)  # ruff: ignore[private-member-access]
    assert opened._events == [ResizeEvent(640, 480)]  # ruff: ignore[private-member-access]


def test_simple_window_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    """Properties and setters pass straight to glfw."""
    calls: list[tuple[str, Any]] = []

    def record(name: str, result: object = None) -> Any:  # ruff: ignore[any-type]
        def call(*args: object) -> object:
            calls.append((name, args))
            return result

        return call

    monkeypatch.setattr(glfw, "get_window_size", record("size", SIZE))
    monkeypatch.setattr(glfw, "get_framebuffer_size", record("fb", (1, 2)))
    monkeypatch.setattr(glfw, "window_should_close", record("close?", 1))
    monkeypatch.setattr(glfw, "get_key", record("key", glfw.PRESS))
    monkeypatch.setattr(glfw, "get_mouse_button", record("btn", glfw.RELEASE))
    monkeypatch.setattr(glfw, "set_window_title", record("title"))
    monkeypatch.setattr(glfw, "set_window_should_close", record("close"))
    monkeypatch.setattr(glfw, "swap_buffers", record("swap"))
    monkeypatch.setattr(glfw, "swap_interval", record("interval"))
    monkeypatch.setattr(glfw, "set_clipboard_string", record("clip"))
    opened = bare_window()
    assert opened.size == SIZE
    assert opened.framebuffer_size == (1, 2)
    assert opened.should_close
    assert opened.is_key_down(keys.KEY_A)
    assert not opened.is_mouse_down(keys.MOUSE_BUTTON_1)
    opened.set_title("t")
    opened.close()
    opened.close(requested=False)
    opened.swap()
    GlfwWindow.set_vsync(vsync=True)
    GlfwWindow.set_vsync(vsync=False)
    opened.clipboard = "text"
    assert [
        name for name, _ in calls if name in {"title", "swap", "clip"}
    ] == [
        "title",
        "swap",
        "clip",
    ]
    assert ("close", (HANDLE, glfw.TRUE)) in calls
    assert ("close", (HANDLE, glfw.FALSE)) in calls
    assert ("interval", (1,)) in calls
    assert ("interval", (0,)) in calls


@pytest.mark.parametrize(
    ("given", "expected"),
    [(b"h\xc3\xa9", "hé"), (None, ""), ("plain", "plain")],
)
def test_clipboard_reading(
    monkeypatch: pytest.MonkeyPatch, given: object, expected: str
) -> None:
    """Bytes are decoded, nothing is empty."""
    monkeypatch.setattr(glfw, "get_clipboard_string", lambda _w: given)
    assert bare_window().clipboard == expected


def test_an_empty_clipboard_is_not_logged_as_a_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Pasting with no text on the clipboard is no warning."""
    with caplog.at_level("WARNING"):
        window_glfw._remember_glfw_error(  # ruff: ignore[private-member-access]
            glfw.FORMAT_UNAVAILABLE, b"X11: Failed to convert selection"
        )
        assert caplog.records == []
        window_glfw._remember_glfw_error(  # ruff: ignore[private-member-access]
            glfw.PLATFORM_ERROR, b"something else"
        )
    assert len(caplog.records) == 1


def test_the_icon_is_set_where_it_can_be(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Not on macOS or Wayland."""
    set_icon: list[object] = []
    monkeypatch.setattr(
        window_glfw, "_set_window_icon", lambda *args: set_icon.append(args)
    )
    pixels = np.zeros((2, 3, 4), dtype=np.uint8)
    opened = bare_window()
    monkeypatch.setattr(window_glfw, "IS_MACOS", True)
    opened.set_icon(pixels)
    monkeypatch.setattr(window_glfw, "IS_MACOS", False)
    monkeypatch.setattr(window_glfw, "_on_wayland", lambda: True)
    opened.set_icon(pixels)
    assert not set_icon
    monkeypatch.setattr(window_glfw, "_on_wayland", lambda: False)
    opened.set_icon(pixels)
    assert len(set_icon) == 1


def test_opening_fails_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    """An ES request, a failed init and a failed window are all errors."""
    request_window("glfw", "es")
    try:
        with pytest.raises(WindowError, match="needs the SDL window"):
            GlfwWindow("t", SIZE)
    finally:
        request_window()
    monkeypatch.setattr(glfw, "init", lambda: False)
    with pytest.raises(WindowError, match=r"initialize glfw"):
        GlfwWindow("t", SIZE)
    terminated: list[bool] = []
    monkeypatch.setattr(glfw, "init", lambda: True)
    monkeypatch.setattr(glfw, "window_hint", lambda *_: None)
    monkeypatch.setattr(glfw, "window_hint_string", lambda *_: None)
    monkeypatch.setattr(glfw, "create_window", lambda *_: None)
    monkeypatch.setattr(glfw, "terminate", lambda: terminated.append(True))
    with pytest.raises(WindowError, match=r"OpenGL 3\.3"):
        GlfwWindow("t", SIZE)
    assert terminated


def test_the_window_cannot_be_dragged_below_the_least_size(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Menus and the HUD run off a too small window, so glfw is told."""
    limits: list[tuple[object, ...]] = []
    monkeypatch.setattr(glfw, "init", lambda: True)
    monkeypatch.setattr(glfw, "create_window", lambda *_: HANDLE)
    monkeypatch.setattr(glfw, "get_cursor_pos", lambda _w: (0.0, 0.0))
    monkeypatch.setattr(window_glfw, "_on_wayland", lambda: False)
    monkeypatch.setattr(
        glfw, "set_window_size_limits", lambda _w, *args: limits.append(args)
    )
    for name in (
        "set_error_callback",
        "window_hint",
        "window_hint_string",
        "make_context_current",
        "swap_interval",
        "set_key_callback",
        "set_mouse_button_callback",
        "set_cursor_pos_callback",
        "set_scroll_callback",
        "set_window_size_callback",
        "set_framebuffer_size_callback",
        "set_char_callback",
        "set_window_focus_callback",
        "set_window_iconify_callback",
    ):
        monkeypatch.setattr(glfw, name, lambda *_: None)
    GlfwWindow("t", SIZE)
    assert limits == [(*MIN_WINDOW, glfw.DONT_CARE, glfw.DONT_CARE)]


def test_display_windowed_resizing_and_modes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Resizing is immediate when windowed, deferred when fullscreen."""
    sizes: list[tuple[int, int]] = []
    monkeypatch.setattr(
        glfw, "set_window_size", lambda _w, *size: sizes.append(size)
    )
    monkeypatch.setattr(glfw, "get_window_monitor", lambda _w: None)
    # Not asked of glfw, which is not initialised here.
    monkeypatch.setattr(window_glfw, "_on_wayland", lambda: False)
    display = glfw_display()
    display.resize_windowed((10, 20))
    assert sizes == [(10, 20)]
    display._borderless = True  # ruff: ignore[private-member-access]
    display.resize_windowed((30, 40))
    assert sizes == [(10, 20)]
    display._windowed = (1, 2, 3, 4)  # ruff: ignore[private-member-access]
    display.resize_windowed((30, 40))
    assert display.windowed_position() == (1, 2)
    display._windowed = None  # ruff: ignore[private-member-access]
    assert display.windowed_position() is None
    monkeypatch.setattr(window_glfw, "_on_wayland", lambda: True)
    assert display.windowed_position() is None


def test_no_monitor_means_no_modes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without any monitor there is nothing to list or take over."""
    calls = fake_monitors(monkeypatch, {})
    monkeypatch.setattr(glfw, "get_primary_monitor", lambda: None)
    monkeypatch.setattr(glfw, "get_window_pos", lambda _w: (0, 0))
    monkeypatch.setattr(window_glfw, "_on_wayland", lambda: False)
    display = glfw_display()
    assert display.video_modes() == []
    display.enter_exclusive(VideoMode(1, 1, 1))
    display.enter_borderless()
    assert not calls
    display.leave_fullscreen(SIZE)
    assert not display.is_fullscreen


def test_modes_sorted_and_borderless_round_trip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Largest first; borderless remembers and restores the window."""
    calls = fake_monitors(monkeypatch, {"main": (10, 20, 1920, 1080)})
    monkeypatch.setattr(window_glfw, "_on_wayland", lambda: False)
    monkeypatch.setattr(
        glfw,
        "get_video_modes",
        lambda _m: [
            SimpleNamespace(
                size=SimpleNamespace(width=w, height=h), refresh_rate=r
            )
            for w, h, r in (
                (640, 480, 60),
                (1920, 1080, 144),
                (1920, 1080, 60),
            )
        ],
    )
    monkeypatch.setattr(glfw, "get_window_pos", lambda _w: (7, 8))
    placed: list[tuple[int, int]] = []
    sizes: list[tuple[int, int]] = []
    monkeypatch.setattr(
        glfw, "set_window_pos", lambda _w, x, y: placed.append((x, y))
    )
    monkeypatch.setattr(
        glfw, "set_window_size", lambda _w, *s: sizes.append(s)
    )
    display = glfw_display()
    assert display.video_modes()[0] == VideoMode(1920, 1080, 144)
    assert display.video_modes()[-1] == VideoMode(640, 480, 60)
    display.enter_borderless()
    assert display.is_fullscreen
    assert placed == [(10, 20)]
    assert sizes == [(1920, 1080)]
    display.leave_fullscreen(SIZE)
    assert not display.is_fullscreen
    assert placed[-1] == (7, 8)
    assert calls == []


def test_steam_overlay_gets_an_x11_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Steam's overlay hooks only X11, so a Steam run asks glfw for it."""
    overlay = "/steam/ubuntu12_64/gameoverlayrenderer.so"
    assert window_glfw._wants_x11({"LD_PRELOAD": overlay, "DISPLAY": ":0"})  # ruff: ignore[private-member-access]
    assert not window_glfw._wants_x11({"LD_PRELOAD": overlay})  # ruff: ignore[private-member-access]
    assert not window_glfw._wants_x11({"DISPLAY": ":0"})  # ruff: ignore[private-member-access]

    hints: list[tuple[int, int]] = []
    monkeypatch.setattr(glfw, "get_version", lambda: (3, 4, 0))
    monkeypatch.setattr(glfw, "platform_supported", lambda _p: True)
    monkeypatch.setattr(glfw, "init_hint", lambda *a: hints.append(a))
    monkeypatch.setenv("LD_PRELOAD", overlay)
    monkeypatch.setenv("DISPLAY", ":0")
    window_glfw._pick_platform()  # ruff: ignore[private-member-access]
    assert hints == [(glfw.PLATFORM, glfw.PLATFORM_X11)]

    hints.clear()
    monkeypatch.delenv("LD_PRELOAD")
    window_glfw._pick_platform()  # ruff: ignore[private-member-access]
    assert hints == []
