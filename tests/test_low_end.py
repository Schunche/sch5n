# Copyright (c) 2026 Schunche
"""A slow computer, a minimized window and one in the background."""

from __future__ import annotations

from typing import TYPE_CHECKING, override

import glfw
import moderngl
import pytest

from sch5n.client import app as app_module
from sch5n.client.app import MAX_TICKS_PER_FRAME, UNFOCUSED_FPS, App, Options
from sch5n.client.scenes.base import Scene
from sch5n.client.window import FocusEvent, ResizeEvent, WindowError

if TYPE_CHECKING:
    from collections.abc import Iterator

FRAMES = 12
"""Frames of the main loop each test lets go by."""
TICK = 1.0 / 60


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window with its own settings file.

    Yields:
        App: The application.

    """
    user = tmp_path_factory.mktemp("user")
    try:
        application = App(
            Options(
                hidden=True,
                seed=0,
                settings_file=user / "settings.json",
                worlds_dir=user / "worlds",
            )
        )
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


class Count(Scene):
    """Counts its ticks and frames, and closes the window after a few."""

    def __init__(
        self, app: App, *, frames: int = FRAMES, ticks: int | None = None
    ) -> None:
        """Count into `ticks` and `renders`.

        It stops after `frames` frames or `ticks` ticks.
        """
        super().__init__(app)
        self.ticks = 0
        self.renders = 0
        self.per_frame: list[int] = []
        """Ticks run before each frame was drawn."""
        self.frames = frames
        self.stop_ticks = ticks
        self._since = 0

    @override
    def tick(self) -> None:
        self.ticks += 1
        self._since += 1
        if self.stop_ticks is not None and self.ticks >= self.stop_ticks:
            self.app.quit()

    @override
    def render(self) -> None:
        self.renders += 1
        self.per_frame.append(self._since)
        self._since = 0
        if self.renders >= self.frames:
            self.app.quit()


@pytest.fixture(autouse=True)  # ruff: ignore[pytest-fixture-autouse]
def _fresh_loop(app: App) -> Iterator[None]:
    """Let every test start the main loop again."""
    app.window.close(requested=False)
    app.unfocused = False
    app.window.minimized = False
    app.close_guard = None
    yield
    app.window.minimized = False
    app.unfocused = False


def run(app: App, scene: Scene) -> None:
    """Run the main loop with `scene`, which ends it when it has had enough."""
    app.release = lambda: None  # type: ignore[method-assign]
    app.run(lambda _: scene)


class Sleeper:
    """Stands in for the `time` module of the app and remembers its naps."""

    def __init__(self) -> None:
        """Start with no nap."""
        self.naps: list[float] = []

    def sleep(self, seconds: float) -> None:
        """Note a nap without taking it."""
        self.naps.append(seconds)


@pytest.fixture
def sleeper(monkeypatch: pytest.MonkeyPatch) -> Sleeper:
    """Take the naps of the main loop away.

    Returns:
        Sleeper: What they were.

    """
    napped = Sleeper()
    monkeypatch.setattr(app_module, "time", napped)
    return napped


class Clock:
    """A clock that moves by a set step every time it is read."""

    def __init__(self, step: float) -> None:
        """Start at zero."""
        self.now = 0.0
        self.step = step

    def __call__(self) -> float:
        """Read it, and let time pass.

        Returns:
            float: Seconds.

        """
        self.now += self.step
        return self.now


def test_a_slow_computer_never_runs_more_than_a_few_ticks_a_frame(
    app: App, monkeypatch: pytest.MonkeyPatch, sleeper: Sleeper
) -> None:
    """Every frame takes half a second.

    The game slows down; it does not spiral into ever more ticks to catch
    up.
    """
    del sleeper
    monkeypatch.setattr(type(app.window), "time", Clock(0.5))
    scene = Count(app)
    run(app, scene)
    assert scene.renders == FRAMES
    assert max(scene.per_frame) <= MAX_TICKS_PER_FRAME
    # Not a tick fewer than allowed once the first frame is over.
    assert scene.per_frame[-1] == MAX_TICKS_PER_FRAME


def test_a_minimized_window_is_not_drawn_but_the_game_goes_on(
    app: App, monkeypatch: pytest.MonkeyPatch, sleeper: Sleeper
) -> None:
    """A hosted game must keep ticking; nobody can see a frame of it."""
    del sleeper
    swaps: list[None] = []
    monkeypatch.setattr(app.window, "swap", lambda: swaps.append(None))
    monkeypatch.setattr(type(app.window), "time", Clock(TICK))
    app.window.minimized = True
    scene = Count(app, ticks=30)
    run(app, scene)
    assert scene.stop_ticks is not None
    assert scene.ticks >= scene.stop_ticks
    assert scene.renders == 0
    assert not swaps


def test_a_window_without_the_focus_is_drawn_at_a_lower_rate(
    app: App, monkeypatch: pytest.MonkeyPatch, sleeper: Sleeper
) -> None:
    """Another window has the focus: frames are paced to `UNFOCUSED_FPS`."""
    # A frame takes no time at all, so what is slept is the whole pace.
    monkeypatch.setattr(type(app.window), "time", lambda: 0.0)
    events = [[FocusEvent(focused=False)]]
    monkeypatch.setattr(
        app.window, "poll", lambda: events.pop() if events else []
    )
    app.update_settings(vsync=False, fps_limit=0)
    try:
        run(app, Count(app, frames=4))
    finally:
        app.update_settings(vsync=True)
    assert app.unfocused
    assert sleeper.naps
    assert all(n == pytest.approx(1 / UNFOCUSED_FPS) for n in sleeper.naps)


def test_the_focus_coming_back_lifts_the_limit(
    app: App, monkeypatch: pytest.MonkeyPatch, sleeper: Sleeper
) -> None:
    """With the focus again, no cap but the one of the settings."""
    monkeypatch.setattr(type(app.window), "time", lambda: 0.0)
    events = [[FocusEvent(focused=True)], [FocusEvent(focused=False)]]
    monkeypatch.setattr(
        app.window, "poll", lambda: events.pop() if events else []
    )
    app.update_settings(vsync=False, fps_limit=0)
    try:
        run(app, Count(app, frames=4))
    finally:
        app.update_settings(vsync=True)
    assert not app.unfocused
    # Only the frame between losing it and getting it back was paced.
    assert len(sleeper.naps) <= 1


def test_a_window_with_no_area_keeps_the_last_layout(
    app: App, monkeypatch: pytest.MonkeyPatch, sleeper: Sleeper
) -> None:
    """Minimizing on Windows reports a size of 0 by 0; nothing is laid out."""
    del sleeper
    before = app.screen
    monkeypatch.setattr(type(app.window), "size", property(lambda _: (0, 0)))
    events = [[ResizeEvent(0, 0)]]
    monkeypatch.setattr(
        app.window, "poll", lambda: events.pop() if events else []
    )
    run(app, Count(app, frames=2))
    assert app.screen == before


def test_the_window_closes_when_the_scene_cannot_leave(
    app: App, sleeper: Sleeper
) -> None:
    """A scene that fails on its way out must not keep the app from closing."""
    del sleeper
    closed: list[bool] = []

    class Stuck(Count):
        @override
        def on_exit(self) -> None:
            msg = "cannot save"
            raise OSError(msg)

    scene = Stuck(app, frames=2)
    app.release = lambda: closed.append(True)  # type: ignore[method-assign]
    with pytest.raises(OSError, match="cannot save"):
        app.run(lambda _: scene)
    assert closed
