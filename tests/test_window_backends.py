# Copyright (c) 2026 Schunche
"""Choosing the window backend, and the SDL backend's input translation."""

from __future__ import annotations

import argparse
import subprocess  # ruff: ignore[suspicious-subprocess-import] - runs our own interpreter.
import sys
import warnings
from dataclasses import dataclass
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast, override

import glfw
import pygame
import pytest

from sch5n.client import keys, window, window_glfw, window_sdl
from sch5n.client.__main__ import add_common_arguments
from sch5n.client.window import (
    MIN_WINDOW,
    CharEvent,
    FocusEvent,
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
    backend_name,
    chosen_backend,
    gl_api,
    request_window,
)
from sch5n.client.window_sdl import (
    MOUSE_TOUCH_ID,
    SCANCODES,
    SdlDisplay,
    SdlWindow,
    translate_button,
    translate_key,
    translate_mods,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.window import Event

KEY_CODES = {
    value
    for name, value in vars(keys).items()
    if name.startswith("KEY_") and name not in {"KEY_UNKNOWN", "KEY_LAST"}
}

FAKE_TIME = 42.0
"""What the fake backend's clock says."""


@pytest.fixture
def no_request() -> Iterator[None]:
    """Leave the window choice to the environment again after each test.

    Yields:
        None: While the test runs.

    """
    yield
    request_window()


def test_the_platform_picks_the_backend_by_default() -> None:
    """SDL on Android, where glfw does not run; glfw elsewhere."""
    assert backend_name(environ={}, platform="android") == "sdl"
    assert backend_name(environ={}, platform="linux") == "glfw"
    assert backend_name(environ={}, platform="win32") == "glfw"
    assert gl_api(environ={}, platform="android") == "es"
    assert gl_api(environ={}, platform="darwin") == "desktop"


def test_the_command_line_goes_before_the_environment() -> None:
    """Flag, then environment variable, then platform."""
    env = {"SCH5N_WINDOW": " SDL ", "SCH5N_GL": "es"}
    assert backend_name(environ=env, platform="linux") == "sdl"
    assert backend_name("glfw", environ=env, platform="android") == "glfw"
    assert gl_api(environ=env, platform="linux") == "es"
    assert gl_api("desktop", environ=env, platform="android") == "desktop"


def test_unknown_choices_are_refused() -> None:
    """A typo is an error, not quietly the default."""
    with pytest.raises(WindowError, match="SCH5N_WINDOW"):
        backend_name(environ={"SCH5N_WINDOW": "sdl3"})
    with pytest.raises(WindowError, match="SCH5N_GL"):
        gl_api(environ={"SCH5N_GL": "vulkan"})
    with pytest.raises(WindowError, match="requested"):
        backend_name("x11", environ={})


@pytest.mark.usefixtures("no_request")
def test_window_options_parse_and_reach_the_choice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`--window` and `--gl` win over the environment variables."""
    parser = argparse.ArgumentParser()
    add_common_arguments(parser)
    args = parser.parse_args(["--window", "sdl", "--gl", "es"])
    assert (args.window, args.gl) == ("sdl", "es")
    assert parser.parse_args([]).window is None
    with pytest.raises(SystemExit):
        parser.parse_args(["--window", "wayland"])

    monkeypatch.setenv("SCH5N_WINDOW", "glfw")
    monkeypatch.setenv("SCH5N_GL", "desktop")
    request_window(args.window, args.gl)
    assert chosen_backend() is SdlWindow
    assert window.requested_gl_api() == "es"
    request_window()
    assert chosen_backend().__name__ == "GlfwWindow"
    assert window.requested_gl_api() == "desktop"


@pytest.mark.usefixtures("no_request")
def test_glfw_refuses_an_es_context() -> None:
    """Only the SDL backend makes OpenGL ES contexts."""
    request_window("glfw", "es")
    with pytest.raises(WindowError, match="--window sdl"):
        Window("es", (64, 64), visible=False)


def test_window_opens_the_chosen_backend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`Window(...)` and its static methods go to the chosen backend."""

    class Fake(Window):
        def __init__(
            self,
            title: str,
            size: tuple[int, int],
            *,
            vsync: bool = True,
            visible: bool = True,
        ) -> None:
            self.opened = (title, size, vsync, visible)

        @staticmethod
        @override
        def time() -> float:
            return FAKE_TIME

    monkeypatch.setattr(window, "chosen_backend", lambda: Fake)
    opened = Window("t", (3, 4), vsync=False)
    assert isinstance(opened, Fake)
    assert opened.opened == ("t", (3, 4), False, True)
    assert Window.time() is FAKE_TIME


def test_importing_the_window_module_does_not_load_glfw() -> None:
    """Android has no glfw; only opening a glfw window may import it."""
    code = (
        "import sys\n"
        "import sch5n.client.app, sch5n.client.window\n"
        "from sch5n.client.window import backend_class\n"
        "assert 'glfw' not in sys.modules, 'imported glfw'\n"
        "backend_class('sdl')\n"
        "assert 'glfw' not in sys.modules, 'the SDL backend imported glfw'\n"
        "backend_class('glfw')\n"
        "assert 'glfw' in sys.modules\n"
    )
    result = subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true] - our own code.
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_scancodes_become_glfw_key_codes() -> None:
    """Keys are named by place, like glfw's, so bindings keep working."""
    assert translate_key(pygame.KSCAN_A) == keys.KEY_A
    assert translate_key(pygame.KSCAN_Z) == keys.KEY_Z
    assert translate_key(pygame.KSCAN_0) == keys.KEY_0
    assert translate_key(pygame.KSCAN_9) == keys.KEY_9
    assert translate_key(pygame.KSCAN_F1) == keys.KEY_F1
    assert translate_key(pygame.KSCAN_F12) == keys.KEY_F12
    assert translate_key(pygame.KSCAN_F13) == keys.KEY_F13
    assert translate_key(pygame.KSCAN_KP_0) == keys.KEY_KP_0
    assert translate_key(pygame.KSCAN_KP_9) == keys.KEY_KP_9
    assert translate_key(pygame.KSCAN_RETURN) == keys.KEY_ENTER
    assert translate_key(pygame.KSCAN_KP_ENTER) == keys.KEY_KP_ENTER
    assert translate_key(pygame.KSCAN_GRAVE) == keys.KEY_GRAVE_ACCENT
    assert translate_key(pygame.KSCAN_RGUI) == keys.KEY_RIGHT_SUPER
    assert translate_key(pygame.KSCAN_AC_BACK) == keys.KEY_ESCAPE
    assert translate_key(pygame.KSCAN_UNKNOWN) == keys.KEY_UNKNOWN
    assert translate_key(pygame.KSCAN_LANG1) == keys.KEY_UNKNOWN


def test_every_translated_key_is_a_glfw_key() -> None:
    """The table only gives real codes, and almost every key has one."""
    assert set(SCANCODES.values()) <= KEY_CODES
    missing = KEY_CODES - set(SCANCODES.values())
    assert missing == {keys.KEY_WORLD_2, keys.KEY_F25}


def test_sdl_modifiers_and_buttons_translate() -> None:
    """Either side's modifier counts; lock keys are left out like glfw's."""
    assert translate_mods(pygame.KMOD_RSHIFT) == keys.MOD_SHIFT
    assert translate_mods(pygame.KMOD_LCTRL | pygame.KMOD_RALT) == (
        keys.MOD_CONTROL | keys.MOD_ALT
    )
    assert translate_mods(pygame.KMOD_LGUI) == keys.MOD_SUPER
    assert translate_mods(pygame.KMOD_CAPS | pygame.KMOD_NUM) == 0

    assert translate_button(pygame.BUTTON_LEFT) == keys.MOUSE_BUTTON_LEFT
    assert translate_button(pygame.BUTTON_MIDDLE) == keys.MOUSE_BUTTON_MIDDLE
    assert translate_button(pygame.BUTTON_RIGHT) == keys.MOUSE_BUTTON_RIGHT
    # pygame also sends the wheel as buttons 4 and 5.
    assert translate_button(pygame.BUTTON_WHEELUP) is None
    assert translate_button(pygame.BUTTON_WHEELDOWN) is None
    assert translate_button(pygame.BUTTON_X1) == keys.MOUSE_BUTTON_4
    assert translate_button(pygame.BUTTON_X2) == keys.MOUSE_BUTTON_5
    assert translate_button(99) is None


@pytest.fixture(scope="module")
def sdl_window() -> Iterator[Window]:
    """Open a hidden SDL window.

    Yields:
        Window: The window.

    """
    request_window("sdl", "desktop")
    try:
        opened = Window("test", (320, 200), visible=False)
    except WindowError as e:
        # No display (Linux without xvfb-run): SDL cannot be tested here.
        pytest.skip(f"No SDL window with OpenGL available: {e}")
    finally:
        request_window()
    yield opened
    opened.destroy()


def post_and_poll(opened: Window, *events: pygame.event.Event) -> list[Event]:
    """Put SDL events in the queue and poll the window.

    Returns:
        list[Event]: What the window made of them.

    """
    opened.poll()
    for event in events:
        pygame.event.post(event)
    return [e for e in opened.poll() if not isinstance(e, ResizeEvent)]


def sdl_key(kind: int, scancode: int, mod: int = 0) -> pygame.event.Event:
    """Make an SDL key event.

    Returns:
        pygame.event.Event: The event.

    """
    return pygame.event.Event(kind, scancode=scancode, mod=mod, key=0)


def test_sdl_events_become_window_events(sdl_window: Window) -> None:
    """Keys, repeats, text, buttons and the wheel arrive as with glfw."""
    assert isinstance(sdl_window, SdlWindow)
    w = pygame.KSCAN_W
    shift = pygame.KMOD_LSHIFT
    assert post_and_poll(
        sdl_window,
        sdl_key(pygame.KEYDOWN, w, shift),
        sdl_key(pygame.KEYDOWN, w, shift),
        pygame.event.Event(pygame.TEXTINPUT, text="Wü"),
    ) == [
        KeyEvent(keys.KEY_W, keys.PRESS, keys.MOD_SHIFT),
        KeyEvent(keys.KEY_W, keys.REPEAT, keys.MOD_SHIFT),
        CharEvent("W"),
        CharEvent("ü"),
    ]
    assert sdl_window.is_key_down(keys.KEY_W)
    post_and_poll(sdl_window, sdl_key(pygame.KEYDOWN, pygame.KSCAN_RCTRL))
    assert sdl_window.held_mods() == keys.MOD_CONTROL
    assert post_and_poll(
        sdl_window,
        sdl_key(pygame.KEYUP, w),
        sdl_key(pygame.KEYUP, pygame.KSCAN_RCTRL),
    ) == [
        KeyEvent(keys.KEY_W, keys.RELEASE, 0),
        KeyEvent(keys.KEY_RIGHT_CONTROL, keys.RELEASE, 0),
    ]
    assert not sdl_window.is_key_down(keys.KEY_W)

    down = pygame.event.Event(
        pygame.MOUSEBUTTONDOWN, button=pygame.BUTTON_RIGHT, pos=(5, 6)
    )
    wheel_button = pygame.event.Event(
        pygame.MOUSEBUTTONDOWN, button=pygame.BUTTON_WHEELUP, pos=(5, 6)
    )
    wheel = pygame.event.Event(
        pygame.MOUSEWHEEL, precise_x=0.0, precise_y=1.5, x=0, y=1
    )
    assert post_and_poll(sdl_window, down, wheel_button, wheel) == [
        MouseButtonEvent(keys.MOUSE_BUTTON_RIGHT, keys.PRESS, 0, (5.0, 6.0)),
        ScrollEvent(0.0, 1.5, 0),
    ]
    assert sdl_window.is_mouse_down(keys.MOUSE_BUTTON_RIGHT)

    assert not sdl_window.should_close
    post_and_poll(sdl_window, pygame.event.Event(pygame.QUIT))
    assert sdl_window.should_close
    sdl_window.close(requested=False)
    assert not sdl_window.should_close


def test_the_touch_option() -> None:
    """`--touch` asks for the touch controls; they are off without it."""
    parser = argparse.ArgumentParser()
    add_common_arguments(parser)
    assert parser.parse_args(["--touch"]).touch
    assert not parser.parse_args([]).touch


def finger(kind: int, touch_id: int, x: float, y: float) -> pygame.event.Event:
    """Make an SDL touch event, in coordinates from 0 to 1.

    Returns:
        pygame.event.Event: The event.

    """
    return pygame.event.Event(
        kind, touch_id=touch_id, finger_id=3, x=x, y=y, dx=0.0, dy=0.0
    )


def test_sdl_touches_become_touch_events(sdl_window: Window) -> None:
    """Fingers arrive in window coordinates; SDL's own mouse ones do not.

    Mouse events SDL makes up from touches are marked as such.
    """
    width, height = sdl_window.size
    assert post_and_poll(
        sdl_window,
        finger(pygame.FINGERDOWN, 1, 0.5, 0.25),
        finger(pygame.FINGERMOTION, 1, 0.75, 0.25),
        finger(pygame.FINGERUP, 1, 0.75, 0.5),
        finger(pygame.FINGERDOWN, MOUSE_TOUCH_ID, 0.1, 0.1),
    ) == [
        TouchEvent(3, TouchPhase.DOWN, (width * 0.5, height * 0.25)),
        TouchEvent(3, TouchPhase.MOVE, (width * 0.75, height * 0.25)),
        TouchEvent(3, TouchPhase.UP, (width * 0.75, height * 0.5)),
    ]
    made_up = pygame.event.Event(
        pygame.MOUSEBUTTONDOWN,
        button=pygame.BUTTON_LEFT,
        pos=(5, 6),
        touch=True,
    )
    moved = pygame.event.Event(
        pygame.MOUSEMOTION,
        pos=(7, 8),
        rel=(2, 2),
        buttons=(1, 0, 0),
        touch=True,
    )
    release = pygame.event.Event(
        pygame.MOUSEBUTTONUP, button=pygame.BUTTON_LEFT, pos=(7, 8), touch=True
    )
    assert post_and_poll(sdl_window, made_up, moved, release) == [
        MouseButtonEvent(
            keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, (5.0, 6.0), touch=True
        ),
        MouseMoveEvent((7.0, 8.0), touch=True),
        MouseButtonEvent(
            keys.MOUSE_BUTTON_LEFT, keys.RELEASE, 0, (7.0, 8.0), touch=True
        ),
    ]


def test_sdl_window_keeps_the_least_size_after_every_mode_change(
    sdl_window: Window,
) -> None:
    """SDL forgets the limit when the mode is set, so it is set again."""
    assert isinstance(sdl_window, SdlWindow)
    for size in ((320, 200), (640, 480), (320, 200)):
        sdl_window.set_size(size)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            limit = pygame.Window.from_display_module().minimum_size
        assert tuple(limit) == MIN_WINDOW


def test_sdl_focus_changes_become_focus_events(sdl_window: Window) -> None:
    """Losing the focus or minimizing tells once, and only after having it.

    A hidden window, as in the tests, never had it to lose.
    """
    # Buttons that earlier tests left held would be released on losing it.
    assert isinstance(sdl_window, SdlWindow)
    sdl_window._buttons.clear()  # ruff: ignore[private-member-access]
    gained = pygame.event.Event(pygame.WINDOWFOCUSGAINED)
    lost = pygame.event.Event(pygame.WINDOWFOCUSLOST)
    minimized = pygame.event.Event(pygame.WINDOWMINIMIZED)
    assert not post_and_poll(sdl_window, lost, minimized)
    assert post_and_poll(sdl_window, gained, gained, minimized, lost) == [
        FocusEvent(focused=True),
        FocusEvent(focused=False),
    ]
    assert post_and_poll(sdl_window, gained, lost) == [
        FocusEvent(focused=True),
        FocusEvent(focused=False),
    ]


def test_glfw_focus_changes_become_focus_events(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The focus and iconify callbacks of glfw reach `poll` the same way."""
    monkeypatch.setattr(glfw, "poll_events", lambda: None)
    monkeypatch.setattr(glfw, "get_cursor_pos", lambda _w: (0.0, 0.0))
    opened = object.__new__(window_glfw.GlfwWindow)
    opened.handle = cast("Any", None)
    opened._events = []
    opened._on_iconify(None, 1)
    assert not opened.poll()
    opened._on_focus(None, 1)
    opened._on_iconify(None, 0)
    opened._on_iconify(None, 1)
    opened._on_focus(None, 0)
    assert opened.poll() == [
        FocusEvent(focused=True),
        FocusEvent(focused=False),
    ]
    opened._on_focus(None, 1)
    opened._on_focus(None, 0)
    assert opened.poll() == [
        FocusEvent(focused=True),
        FocusEvent(focused=False),
    ]


def test_glfw_never_asks_wayland_where_the_window_is(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Wayland cannot tell or set a window's position; glfw warns if asked."""

    def refuse(*_: object) -> None:
        pytest.fail("asked Wayland for the window position")

    monkeypatch.setattr(window_glfw, "_on_wayland", lambda: True)
    monkeypatch.setattr(glfw, "get_window_pos", refuse)
    monkeypatch.setattr(glfw, "set_window_pos", refuse)
    display = object.__new__(window_glfw.GlfwDisplay)
    display._window = cast("Any", None)
    assert display.windowed_position() is None
    display.place((1, 2))
    display._move(1, 2)


@dataclass
class FakeMode:
    """glfw's video mode, as far as the display needs it."""

    size: SimpleNamespace
    refresh_rate: int = 60


def fake_monitors(
    monkeypatch: pytest.MonkeyPatch,
    monitors: dict[str, tuple[int, int, int, int]],
) -> list[tuple[object, ...]]:
    """Give glfw monitors at places and sizes, and a window on none.

    The first is the primary one.

    Returns:
        list[tuple[object, ...]]: Where `set_window_monitor` sent windows.

    """
    calls: list[tuple[object, ...]] = []
    names = list(monitors)
    outputs = {name: 0x1000 * (i + 1) for i, name in enumerate(names)}

    def mode(monitor: str) -> FakeMode:
        _, _, width, height = monitors[monitor]
        return FakeMode(SimpleNamespace(width=width, height=height))

    monkeypatch.setattr(glfw, "get_monitors", lambda: names)
    monkeypatch.setattr(glfw, "get_primary_monitor", lambda: names[0])
    monkeypatch.setattr(glfw, "get_monitor_pos", lambda m: monitors[m][:2])
    monkeypatch.setattr(glfw, "get_video_mode", mode)
    monkeypatch.setattr(
        glfw, "get_wayland_monitor", outputs.get, raising=False
    )
    monkeypatch.setattr(glfw, "get_window_monitor", lambda _w: None)
    monkeypatch.setattr(glfw, "get_window_size", lambda _w: (800, 600))
    monkeypatch.setattr(glfw, "set_window_attrib", lambda *_: None)
    monkeypatch.setattr(
        glfw, "set_window_monitor", lambda _w, *a: calls.append(a)
    )
    return calls


def glfw_display(outputs: list[int] | None = None) -> window_glfw.GlfwDisplay:
    """Make a glfw display without a window.

    Returns:
        window_glfw.GlfwDisplay: It, on the Wayland `outputs` if given.

    """
    display = object.__new__(window_glfw.GlfwDisplay)
    display._window = cast("Any", None)
    display._windowed = None
    display._borderless = False
    display._outputs = cast(
        "Any", None if outputs is None else SimpleNamespace(outputs=outputs)
    )
    return display


def test_glfw_fullscreen_covers_the_wayland_monitor_the_window_is_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Not the primary one; of two, the one the window came to first."""
    calls = fake_monitors(
        monkeypatch, {"main": (0, 0, 1920, 1080), "side": (0, 0, 2560, 1440)}
    )
    monkeypatch.setattr(window_glfw, "_on_wayland", lambda: True)
    side, main = 0x2000, 0x1000
    glfw_display([side]).enter_borderless()
    glfw_display([side, main]).enter_exclusive(VideoMode(1920, 1080, 60))
    assert calls == [
        ("side", 0, 0, 2560, 1440, 60),
        ("side", 0, 0, 1920, 1080, 60),
    ]
    assert glfw_display([side]).desktop_mode() == VideoMode(2560, 1440, 60)
    # Where it is not known, the primary one, as before.
    assert glfw_display([]).desktop_mode() == VideoMode(1920, 1080, 60)
    assert glfw_display().desktop_mode() == VideoMode(1920, 1080, 60)
    assert glfw_display([0x9000]).desktop_mode() == VideoMode(1920, 1080, 60)


def test_glfw_fullscreen_elsewhere_covers_the_monitor_mostly_covered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """X11, Windows and macOS tell where the window is; that decides."""
    fake_monitors(
        monkeypatch,
        {"main": (0, 0, 1920, 1080), "side": (1920, -200, 2560, 1440)},
    )
    monkeypatch.setattr(window_glfw, "_on_wayland", lambda: False)
    main, side = VideoMode(1920, 1080, 60), VideoMode(2560, 1440, 60)
    display = glfw_display()
    for pos, monitor in (
        ((100, 100), main),
        ((1700, 100), side),
        ((1300, 100), main),
        ((2500, 0), side),
        ((5000, 5000), main),  # On none: the primary one.
    ):
        monkeypatch.setattr(glfw, "get_window_pos", lambda _w, p=pos: p)
        assert display.desktop_mode() == monitor, pos


def test_sdl_fullscreen_uses_the_monitor_the_window_is_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Its desktop mode and its modes, not the first monitor's."""
    listed: list[int] = []

    def list_modes(display: int = 0) -> list[tuple[int, int]]:
        listed.append(display)
        return [(1280, 720)]

    monkeypatch.setattr(
        pygame.display,
        "get_desktop_sizes",
        lambda: [(1920, 1080), (2560, 1440)],
    )
    monkeypatch.setattr(
        pygame.display, "get_desktop_refresh_rates", lambda: [60, 144]
    )
    monkeypatch.setattr(pygame.display, "list_modes", list_modes)
    display = SdlDisplay(cast("Any", None))
    monkeypatch.setattr(window_sdl, "window_display", lambda: 1)
    assert display.desktop_mode() == VideoMode(2560, 1440, 144)
    assert display.video_modes() == [
        VideoMode(2560, 1440, 144),
        VideoMode(1280, 720, 144),
    ]
    assert listed == [1]
    # A display SDL does not list: the first.
    monkeypatch.setattr(window_sdl, "window_display", lambda: 5)
    assert display.desktop_mode() == VideoMode(1920, 1080, 60)


def test_sdl_tells_which_monitor_its_window_is_on(sdl_window: Window) -> None:
    """The only one there is, with xvfb."""
    assert isinstance(sdl_window, SdlWindow)
    assert window_sdl.window_display() == 0
