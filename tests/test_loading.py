# Copyright (c) 2026 Schunche
"""Loading a world on a worker thread, behind a loading screen."""

from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING, override

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.app import App, Options
from sch5n.client.loading import (
    LoadCancelledError,
    LoadTask,
    Progress,
    describe_load_error,
)
from sch5n.client.scenes.loading import (
    HEADING_SIZE,
    HINT_SIZE,
    SHOW_AFTER,
    STAGE_GAP,
    STAGE_SIZE,
    Job,
    LoadingScene,
)
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.scenes.newworld import NewWorldScene
from sch5n.client.scenes.play import PlayScene
from sch5n.client.scenes.worlds import WorldsScene
from sch5n.client.ui import PANEL_PADDING
from sch5n.client.ui_sound import note_hover, take_hovered
from sch5n.client.window import KeyEvent, WindowError
from sch5n.client.world_start import (
    NewWorld,
    WorldOptions,
    WorldPlan,
    generated_source,
    launch,
)
from sch5n.error.exceptions import ParseError
from sch5n.game.config import GameMode
from sch5n.world.save import (
    DamagedWorldError,
    NewerWorldError,
    list_worlds,
    world_path,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.game.content import Content

WAIT = 30.0
"""Seconds a test waits for a worker."""
FRAME_BUDGET = 0.1
"""Longest a frame may take while a worker is busy, in seconds."""
SLOW_JOB = 0.6
"""How long the fake generator takes, in seconds."""
STAGES = 4
WARM_UP_FRAMES = 3
"""Frames drawn before timing, for the one-time costs of the first ones."""
ANSWER = 7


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


def slow_job(release: threading.Event, then: MainMenu) -> Job[str]:
    """Make a job that only ends once `release` is set.

    Returns:
        Job[str]: A job leading to `then`.

    """

    def work(task: LoadTask[str]) -> str:
        task.advance("Shaping the terrain", 0.4)
        release.wait(WAIT)
        task.advance("Starting the game", 0.9)
        return "done"

    return Job(LoadTask(work), lambda _result: then, "Generating world", "x")


def frame(app: App, scene: LoadingScene[str]) -> float:
    """Run one frame of a scene.

    Returns:
        float: How long it took, in seconds.

    """
    start = time.perf_counter()
    scene.update_layout()
    scene.tick()
    scene.render()
    app.batch.flush()
    return time.perf_counter() - start


# The worker.


def test_a_task_does_not_block_its_caller() -> None:
    """Starting slow work returns at once and reports what it does."""
    release = threading.Event()

    def work(task: LoadTask[int]) -> int:
        task.advance("Digging", 0.25)
        release.wait(WAIT)
        return ANSWER

    start = time.perf_counter()
    task = LoadTask(work)
    assert time.perf_counter() - start < FRAME_BUDGET
    assert not task.done
    deadline = time.perf_counter() + WAIT
    while task.stage != "Digging" and time.perf_counter() < deadline:
        time.sleep(0.01)
    assert (task.stage, task.fraction) == ("Digging", 0.25)
    release.set()
    assert task.wait(WAIT)
    assert task.error is None
    assert task.result() == ANSWER


def test_cancelling_stops_the_worker() -> None:
    """The work ends at its next report, and what it made is thrown away."""
    started = threading.Event()

    def work(task: LoadTask[int]) -> int:
        started.set()
        while True:
            task.advance("Digging", 0.5)
            time.sleep(0.005)

    task = LoadTask(work)
    assert started.wait(WAIT)
    task.cancel()
    assert task.wait(WAIT)
    assert isinstance(task.error, LoadCancelledError)


def test_a_result_nobody_wants_is_discarded() -> None:
    """Work that finishes after being cancelled hands its result back."""
    release = threading.Event()
    discarded: list[int] = []

    def work(_task: LoadTask[int]) -> int:
        release.wait(WAIT)
        return 3

    task = LoadTask(work, discard=discarded.append)
    task.cancel()
    release.set()
    assert task.wait(WAIT)
    deadline = time.perf_counter() + WAIT
    while not discarded and time.perf_counter() < deadline:
        time.sleep(0.01)
    assert discarded == [3]


def test_errors_are_worded_for_the_player() -> None:
    """A broken file says why, other errors say what they were."""
    assert (
        describe_load_error(ParseError("not a world"), "open Home")
        == "Could not open Home: not a world"
    )
    damaged = DamagedWorldError("Home.world.json is damaged: Expecting value")
    assert (
        describe_load_error(damaged, "open Home")
        == "Could not open Home: its file is damaged. Restore a backup of it,"
        " or delete the world."
    )
    assert describe_load_error(
        NewerWorldError("Home.world.json was saved by a newer version"),
        "open Home",
    ) == (
        "Could not open Home: it was saved by a newer version of the game."
        " Update the game to open it."
    )
    assert describe_load_error(
        OSError(28, "No space left on device", "/some/long/path"), "open Home"
    ) == (
        "Could not open Home: No space left on device. Check the free disk"
        " space and the worlds folder, then try again."
    )
    assert (
        describe_load_error(MemoryError("no room"), "open Home")
        == "Could not open Home: MemoryError: no room"
    )


# The screen.


def warm_up(app: App) -> None:
    """Draw the loading screen once, so first-use costs are not timed.

    The first frames of the screen build its text and shaders; a test of
    how long a frame takes should not count them.
    """
    release = threading.Event()
    menu = MainMenu(app)
    scene = LoadingScene(app, slow_job(release, menu), menu, menu)
    deadline = time.perf_counter() + SHOW_AFTER * 3
    while not scene.shown and time.perf_counter() < deadline:
        time.sleep(0.01)
    for _ in range(WARM_UP_FRAMES):
        frame(app, scene)
    release.set()
    assert scene.job.task.wait(WAIT)


def test_the_scene_switch_does_not_block(app: App) -> None:
    """Frames keep coming while the generator is slow, and the game follows."""
    warm_up(app)
    release = threading.Event()
    menu = MainMenu(app)
    scene = LoadingScene(app, slow_job(release, menu), menu, menu)
    times = []
    deadline = time.perf_counter() + SHOW_AFTER * 3
    while time.perf_counter() < deadline:
        times.append(frame(app, scene))
        time.sleep(0.01)
    assert max(times) < FRAME_BUDGET
    assert len(times) > STAGES
    assert scene.shown
    assert not scene.job.task.done
    assert app.pending_scene is not menu
    # The bar fills towards what the worker reported.
    assert 0.0 < scene.bar <= scene.job.task.fraction
    release.set()
    assert scene.job.task.wait(WAIT)
    frame(app, scene)
    assert app.pending_scene is menu


def test_a_quick_job_never_shows_the_screen(app: App) -> None:
    """Work done within the first moments goes straight to its result."""
    release = threading.Event()
    release.set()
    menu = MainMenu(app)
    scene = LoadingScene(app, slow_job(release, menu), menu, menu)
    assert scene.job.task.wait(WAIT)
    scene.tick()
    assert app.pending_scene is menu
    assert not scene.shown


def test_escape_cancels_and_goes_back(app: App) -> None:
    """Esc stops the worker and returns to the screen it was started from."""
    release = threading.Event()
    menu = MainMenu(app)
    worlds = WorldsScene(app, back=menu)
    scene = LoadingScene(app, slow_job(release, menu), worlds, menu)
    frame(app, scene)
    scene.on_event(KeyEvent(keys.KEY_ESCAPE, keys.PRESS, 0))
    assert app.pending_scene is worlds
    assert scene.job.task.cancelled
    release.set()
    assert scene.job.task.wait(WAIT)
    # A cancelled job does not switch again once it ends.
    frame(app, scene)
    assert app.pending_scene is worlds


def test_a_failure_comes_back_as_a_notice(app: App) -> None:
    """An error in the worker is shown on the screen the player came from."""

    def work(_task: LoadTask[str]) -> str:
        msg = "the file is broken"
        raise ParseError(msg)

    menu = MainMenu(app)
    job = Job(LoadTask(work), lambda _result: menu, "Loading world", "open it")
    scene = LoadingScene(app, job, menu, menu)
    assert job.task.wait(WAIT)
    scene.tick()
    assert app.pending_scene is menu
    assert menu.notice == "Could not open it: the file is broken"


def test_a_broken_world_file_is_reported(app: App) -> None:
    """Playing a world that cannot be read leaves the list, with the reason."""
    app.update_settings(player_name="Loader")
    directory = app.worlds_dir
    directory.mkdir(parents=True, exist_ok=True)
    world_path(directory, "Broken").write_text(
        '{"name": "Broken", "format": 99}', encoding="utf-8"
    )
    worlds = WorldsScene(app, back=MainMenu(app))
    info = next(w for w in list_worlds(directory) if w.name == "Broken")
    worlds.play(info)
    screen = app.pending_scene
    assert isinstance(screen, LoadingScene)
    assert screen.job.task.wait(WAIT)
    screen.tick()
    assert app.pending_scene is worlds
    assert worlds.message.startswith("Could not open Broken")


# The world itself.


class Recorder(Progress):
    """Notes what a launch reports."""

    def __init__(self, stop_at: str = "") -> None:
        """Stop with a cancel when the stage `stop_at` begins."""
        self.stages: list[str] = []
        self.fractions: list[float] = []
        self.stop_at = stop_at

    @override
    def advance(self, stage: str, fraction: float) -> None:
        if stage == self.stop_at:
            raise LoadCancelledError
        self.stages.append(stage)
        self.fractions.append(fraction)


def plan(content: Content) -> WorldPlan:
    """Describe starting a generated world.

    Returns:
        WorldPlan: The plan.

    """
    spec = NewWorld("Test", 99, WorldOptions(), "Sam")
    return WorldPlan(
        content=content,
        name="Test",
        player_name="Sam",
        steam_id=None,
        game_mode=GameMode.SURVIVAL,
        seed=None,
        source=generated_source(spec, content),
        save_path=None,
    )


def test_a_launch_reports_its_stages(content: Content) -> None:
    """Terrain, spawn and start are told in order, and the bar only grows."""
    recorder = Recorder()
    started = launch(plan(content), recorder)
    try:
        assert started.session.world is not None
        assert started.session.world.player is not None
        for stage in (
            "Preparing the world",
            "Shaping the terrain",
            "Finding a spawn point",
            "Starting the game",
        ):
            assert stage in recorder.stages
        assert recorder.fractions == sorted(recorder.fractions)
        assert max(recorder.fractions) < 1.0
        assert started.world.tilemap.on_generate is None
    finally:
        started.discard()


def test_a_launch_can_be_stopped_mid_terrain(content: Content) -> None:
    """Cancelling while the terrain is made ends the launch at once."""
    recorder = Recorder(stop_at="Finding a spawn point")
    with pytest.raises(LoadCancelledError):
        launch(plan(content), recorder)


def test_creating_a_world_starts_loading(app: App) -> None:
    """Create shows no freeze: the loading screen leads to the game."""
    app.update_settings(player_name="Maker")
    menu = MainMenu(app)
    form = NewWorldScene(app, WorldsScene(app, back=menu), menu)
    form.world_name.text = "Made in the background"
    start = time.perf_counter()
    form.create()
    assert time.perf_counter() - start < FRAME_BUDGET
    screen = app.pending_scene
    assert isinstance(screen, LoadingScene)
    assert screen.behind is form
    assert screen.job.heading == "Generating world"
    assert screen.job.task.wait(WAIT)
    screen.tick()
    game = app.pending_scene
    assert isinstance(game, PlayScene)
    assert game.player is not None
    game.leave(save=False)


def test_the_escape_hint_is_for_keyboards_only(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the touch controls on, the Cancel button is the way, not Esc."""
    release = threading.Event()
    menu = MainMenu(app)
    scene = LoadingScene(app, slow_job(release, menu), menu, menu)
    try:
        assert "Esc" in scene.key_hint()
        monkeypatch.setattr(app.touch, "enabled", True)
        assert not scene.key_hint()
    finally:
        scene.job.task.cancel()
        release.set()


def test_the_panel_fits_its_lines_with_or_without_the_hint(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No spare room under the last line: the hint's line only when shown."""
    release = threading.Event()
    menu = MainMenu(app)
    scene = LoadingScene(app, slow_job(release, menu), menu, menu)
    try:
        monkeypatch.setattr(app.touch, "enabled", False)
        scene.layout()
        with_hint = scene.panel.h
        monkeypatch.setattr(app.touch, "enabled", True)
        scene.layout()
        without = scene.panel.h
        style = app.ui
        assert with_hint - without == pytest.approx(
            style.px(STAGE_GAP) + style.font(HINT_SIZE)
        )
        pad = style.px(PANEL_PADDING)
        lines = style.font(HEADING_SIZE) + style.font(STAGE_SIZE)
        assert without > 2 * pad + lines
        buttons_top = min(b.rect.y for b in scene.buttons)
        assert buttons_top >= scene.panel.bottom
    finally:
        scene.job.task.cancel()
        release.set()


def test_the_panel_and_cancel_button_are_centered_in_the_window(
    app: App,
) -> None:
    """Not left up at the top: the block of both sits in the middle."""
    release = threading.Event()
    menu = MainMenu(app)
    scene = LoadingScene(app, slow_job(release, menu), menu, menu)
    try:
        scene.layout()
        _, h = app.screen
        top = scene.panel.y
        bottom = max(b.rect.bottom for b in scene.buttons)
        assert top > 0
        assert top == pytest.approx(h - bottom, abs=2)
    finally:
        scene.job.task.cancel()
        release.set()


def test_the_screen_behind_a_quick_job_makes_no_button_sounds(
    app: App,
) -> None:
    """Until the progress shows, the old screen is drawn but is no menu."""
    release = threading.Event()
    menu = MainMenu(app)
    scene = LoadingScene(app, slow_job(release, menu), menu, menu)
    take_hovered()
    # The old screen draws a button under the mouse as it is rendered.
    menu.render = lambda: note_hover("play")  # type: ignore[method-assign]
    assert not scene.shown
    scene.render()
    assert take_hovered() == frozenset()
    scene.job.task.cancel()
    release.set()


def test_the_screen_behind_a_quick_job_follows_a_resized_window(
    app: App,
) -> None:
    """The old screen is laid out for the window as it is when it is drawn."""
    release = threading.Event()
    menu = MainMenu(app)
    scene = LoadingScene(app, slow_job(release, menu), menu, menu)
    menu.update_layout()
    laid_for = app.screen
    app.window.set_size((laid_for[0] + 40, laid_for[1] + 40))
    app._update_viewport()  # ruff: ignore[private-member-access]
    assert not scene.shown
    scene.render()
    assert menu.buttons[0].rect.right <= app.screen[0]
    assert menu._layout_size is not None  # ruff: ignore[private-member-access]
    assert menu._layout_size[0] == app.screen  # ruff: ignore[private-member-access]
    scene.job.task.cancel()
    release.set()
    app.window.set_size(laid_for)
    app._update_viewport()  # ruff: ignore[private-member-access]
