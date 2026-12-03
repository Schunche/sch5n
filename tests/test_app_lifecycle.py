# Copyright (c) 2026 Schunche
"""Android's app life and text input, through a real (hidden) SDL window.

SDL sends the app events only on phones; these tests post them. Skipped
without a display.
"""

from __future__ import annotations

import os
import signal
import sys
from typing import TYPE_CHECKING, override

import moderngl
import pygame
import pytest

from sch5n.client.app import App, Options
from sch5n.client.scenes.base import Scene
from sch5n.client.window import (
    AppLowMemoryEvent,
    AppPauseEvent,
    AppResumeEvent,
    AppTerminateEvent,
    CharEvent,
    ResizeEvent,
    Window,
    WindowError,
    request_window,
)
from sch5n.client.window_sdl import SdlWindow, _sdl_library  # ruff: ignore[import-private-name]
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from sch5n.client.window import Event

TO_BACKGROUND = (pygame.APP_WILLENTERBACKGROUND, pygame.APP_DIDENTERBACKGROUND)
TO_FOREGROUND = (pygame.APP_WILLENTERFOREGROUND, pygame.APP_DIDENTERFOREGROUND)
BACKGROUND_TICKS = 3
"""Ticks the app spends in the background in the main loop test."""
MAX_FRAMES = 100
"""Ends the main loop test should it not end itself."""
FIELD = Rect(10, 20, 100, 30)
SIGNAL_AT_RENDER = 2
"""Render of the terminate signal test at which the signal comes."""


def post(*kinds: int) -> None:
    """Put SDL events of these types in the queue."""
    for kind in kinds:
        pygame.event.post(pygame.event.Event(kind))


def text_input_on() -> bool:
    """Ask SDL itself whether it delivers typed text.

    Returns:
        bool: SDL's own state.

    """
    library = _sdl_library()
    if library is None:
        pytest.skip("SDL library not found")
    return bool(library.SDL_IsTextInputActive())


@pytest.fixture
def sdl_window() -> Iterator[SdlWindow]:
    """Open a hidden SDL window.

    Yields:
        SdlWindow: The window.

    """
    request_window("sdl", "desktop")
    try:
        opened = Window("test", (320, 200), visible=False)
    except WindowError as e:
        pytest.skip(f"No SDL window with OpenGL available: {e}")
    finally:
        request_window()
    assert isinstance(opened, SdlWindow)
    yield opened
    opened.destroy()


def poll(window: Window, *kinds: int) -> list[Event]:
    """Post SDL events and poll the window.

    Returns:
        list[Event]: What the window made of them, without resizes.

    """
    window.poll()
    post(*kinds)
    return [e for e in window.poll() if not isinstance(e, ResizeEvent)]


def test_app_events_come_once_per_change(
    sdl_window: SdlWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SDL's pairs of background and foreground events make one each."""
    flips: list[int] = []
    monkeypatch.setattr(pygame.display, "flip", lambda: flips.append(1))
    assert poll(sdl_window, *TO_BACKGROUND) == [AppPauseEvent()]
    assert poll(sdl_window, *TO_BACKGROUND) == []
    sdl_window.swap()
    assert flips == [], "nothing is presented in the background"
    assert poll(sdl_window, *TO_FOREGROUND) == [AppResumeEvent()]
    assert poll(sdl_window, pygame.APP_DIDENTERFOREGROUND) == []
    sdl_window.swap()
    assert flips == [1]

    assert poll(sdl_window, pygame.APP_LOWMEMORY) == [AppLowMemoryEvent()]
    assert not sdl_window.should_close
    assert poll(sdl_window, pygame.APP_TERMINATING) == [AppTerminateEvent()]
    assert sdl_window.should_close
    sdl_window.close(requested=False)


def test_desktops_keep_text_input_on(sdl_window: SdlWindow) -> None:
    """As with glfw, typed characters arrive whether a field is focused."""
    assert not sdl_window.soft_keyboard
    assert text_input_on()
    sdl_window.set_text_input_rect((1, 2, 3, 4))
    sdl_window.start_text_input()
    sdl_window.stop_text_input()
    assert text_input_on()
    assert sdl_window.text_input_active
    text = pygame.event.Event(pygame.TEXTINPUT, text="w")
    sdl_window.poll()
    pygame.event.post(text)
    assert CharEvent("w") in sdl_window.poll()


def test_text_input_follows_the_field_with_a_soft_keyboard(
    sdl_window: SdlWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Where text input shows a keyboard, it is on only for a field."""
    monkeypatch.setattr(SdlWindow, "soft_keyboard", True)
    try:
        sdl_window.stop_text_input()
        assert not text_input_on()
        assert not sdl_window.text_input_active
        sdl_window.start_text_input()
        assert text_input_on()
        assert sdl_window.text_input_active
    finally:
        sdl_window.stop_text_input()
        # Last, as desktops have it, for the tests that run after this one.
        pygame.key.start_text_input()


class Script(Scene):
    """Plays the app's life on a phone and notes what the app does."""

    def __init__(self, app: App) -> None:
        """Note into `log`; the app saves through `at_pause`."""
        super().__init__(app)
        self.log: list[tuple[str, bool]] = []
        """What happened, and whether the app was paused then."""
        self.renders = 0
        self.typing = False
        app.at_pause(lambda: self._note(f"save {app.audio.paused}"))
        app.at_exit(lambda: self._note("exit"))
        app.close_guard = lambda: False  # Only the system may end it.

    def _note(self, what: str) -> None:
        self.log.append((what, self.app.paused))

    @property
    @override
    def text_field(self) -> Rect | None:
        return FIELD if self.typing else None

    @override
    def tick(self) -> None:
        self._note("tick")

    @override
    def tick_backdrop(self) -> None:
        self._note("backdrop")
        if self.log.count(("backdrop", True)) == BACKGROUND_TICKS:
            post(*TO_FOREGROUND)

    @override
    def render(self) -> None:
        self.renders += 1
        self._note(f"render {self.app.window.text_input_active}")
        match self.renders:
            case 2:
                self.typing = True
            case 4:
                self.typing = False
                post(*TO_BACKGROUND)
            case 6:
                # Android sends both when it ends the app.
                post(pygame.APP_TERMINATING, pygame.QUIT)
            case _:
                pass


@pytest.fixture
def phone_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[App]:
    """Open a hidden app on SDL whose text input shows a keyboard.

    Yields:
        App: The app; running it closes it.

    """
    monkeypatch.setattr(SdlWindow, "soft_keyboard", True)
    request_window("sdl", "desktop")
    try:
        app = App(
            Options(
                hidden=True,
                max_frames=MAX_FRAMES,
                settings_file=tmp_path / "settings.json",
                worlds_dir=tmp_path / "worlds",
                resource_packs_dir=tmp_path / "packs",
            )
        )
    except (WindowError, moderngl.Error) as e:
        request_window()
        pytest.skip(f"No SDL window with OpenGL available: {e}")
    # Kept while it runs: `Window.time` asks the chosen backend.
    yield app
    request_window()


def test_the_app_pauses_in_the_background_and_ends_when_told(
    phone_app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In the background nothing is drawn, the sound holds, it saves.

    A single player game would wait (`tick_backdrop`). Back in the
    foreground it goes on; when the system ends it, it closes whatever
    the close guard says, saving on the way out.
    """
    swaps: list[bool] = []
    window = phone_app.window
    monkeypatch.setattr(window, "swap", lambda: swaps.append(phone_app.paused))
    scenes: list[Script] = []

    def first(app: App) -> Script:
        scenes.append(Script(app))
        return scenes[0]

    phone_app.run(first)
    log = scenes[0].log
    names = [what for what, _ in log]
    assert names[-1] == "exit"
    assert phone_app.frame == len(swaps) < MAX_FRAMES
    assert not any(swaps), "presented while in the background"

    paused = [what for what, was_paused in log if was_paused]
    assert paused[0] == "save True"
    assert paused[1:] == ["backdrop"] * (len(paused) - 1)
    assert len(paused) > BACKGROUND_TICKS
    start = names.index("save True")
    back = start + len(paused)
    assert names[back:].count("render False") >= 1, "drew again"
    assert not phone_app.audio.paused

    # Text input was on while the field had the focus, and only then.
    renders = [what for what in names if what.startswith("render")]
    assert renders[:5] == [
        "render False",
        "render False",
        "render True",
        "render True",
        "render False",
    ]


@pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX signals")
def test_a_terminate_signal_closes_the_game_past_the_close_guard(
    phone_app: App,
) -> None:
    """Logging out must save and close, not cut the process short."""
    before = signal.getsignal(signal.SIGTERM)
    scenes: list[Script] = []

    class Killed(Script):
        @override
        def render(self) -> None:
            self.renders += 1
            if self.renders == SIGNAL_AT_RENDER:
                os.kill(os.getpid(), signal.SIGTERM)

    def first(app: App) -> Script:
        scenes.append(Killed(app))
        return scenes[0]

    phone_app.run(first)
    assert scenes[0].log[-1][0] == "exit"
    assert phone_app.frame < MAX_FRAMES
    assert signal.getsignal(signal.SIGTERM) == before
