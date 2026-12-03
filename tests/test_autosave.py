# Copyright (c) 2026 Schunche
"""Hosted worlds are saved now and then, and a failed save is survived."""

from __future__ import annotations

import errno
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING

from sch5n.client.scenes.play import AUTOSAVE_SECONDS, PlayScene
from sch5n.world.save import describe_save_error
from sch5n.world.saver import BackgroundSaver

if TYPE_CHECKING:
    import pytest

DISK_FULL = (
    "Could not save Home: disk full. Check the free disk space and the "
    "worlds folder, then try again."
)


class _Server:
    """Remembers the saves asked of it."""

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.saved: list[Path] = []
        self.background: list[Path] = []
        self.saver = BackgroundSaver()

    def save_in_background(
        self,
        path: Path,
        owner: str | None = None,  # ruff: ignore[unused-method-argument]
    ) -> None:
        """Pretend to start a save that runs away from the game."""
        self.background.append(path)

        def job() -> None:
            if self.fail:
                msg = "disk full"
                raise OSError(msg)

        self.saver.submit(job)

    def save(self, path: Path, owner: str | None = None) -> None:  # ruff: ignore[unused-method-argument]
        """Pretend to save.

        Raises:
            OSError: When told to fail.

        """
        if self.fail:
            msg = "disk full"
            raise OSError(msg)
        self.saved.append(path)


def _scene(server: _Server | None) -> PlayScene:
    scene = object.__new__(PlayScene)
    scene.app = SimpleNamespace(  # type: ignore[assignment]
        audio=SimpleNamespace(play=lambda *_a, **_k: None), settings=None
    )
    scene._left = False
    scene._save_failed = False
    scene.notice_ticks = scene._error_hold = 0
    scene._deferred = None
    scene.world = SimpleNamespace(server_name="Home")  # type: ignore[assignment]
    scene.server = server  # type: ignore[assignment]
    scene.save_path = Path("world.json")
    scene.player_name = "alice"
    return scene


def test_autosave_writes_a_hosted_world_in_the_background() -> None:
    """A hosted world is saved where it was loaded from, without a wait."""
    server = _Server()
    _scene(server)._autosave()  # ruff: ignore[private-member-access]
    assert server.background == [Path("world.json")]
    assert not server.saved
    assert AUTOSAVE_SECONDS > 0


def test_a_save_when_the_app_pauses_is_not_left_for_later() -> None:
    """The system may stop the app at once, so that save is waited for."""
    server = _Server()
    scene = _scene(server)
    scene._run_touch = lambda _events: None  # type: ignore[method-assign]  # ruff: ignore[private-member-access]
    scene.touch = SimpleNamespace(release_all=list)  # type: ignore[assignment]
    scene._on_pause()  # ruff: ignore[private-member-access]
    assert server.saved == [Path("world.json")]
    assert not server.background


def test_autosave_skips_guests_and_survives_a_full_disk() -> None:
    """Guests host nothing, and a failing save does not end the game."""
    _scene(None)._autosave()  # ruff: ignore[private-member-access]
    bad = _Server(fail=True)
    failing = _scene(bad)
    failing._save_telling()  # ruff: ignore[private-member-access]
    assert failing.notice == DISK_FULL


def test_a_background_save_that_fails_is_told_once_it_is_known() -> None:
    """The notice comes from the game's thread, a little after the failure."""
    server = _Server(fail=True)
    scene = _scene(server)
    scene._autosave()  # ruff: ignore[private-member-access]
    server.saver.wait()
    scene._tell_background_failure()  # ruff: ignore[private-member-access]
    assert scene.notice == DISK_FULL
    scene.notice = ""
    # The next one fails too, which is not told again.
    scene._autosave()  # ruff: ignore[private-member-access]
    server.saver.wait()
    scene._tell_background_failure()  # ruff: ignore[private-member-access]
    assert not scene.notice
    # Once saving works again, a later failure is told once more.
    server.fail = False
    scene._autosave()  # ruff: ignore[private-member-access]
    server.saver.wait()
    scene._tell_background_failure()  # ruff: ignore[private-member-access]
    server.fail = True
    scene._autosave()  # ruff: ignore[private-member-access]
    server.saver.wait()
    scene._tell_background_failure()  # ruff: ignore[private-member-access]
    assert scene.notice == DISK_FULL


def test_the_ambient_beds_are_silent_while_a_single_player_game_waits() -> (
    None
):
    """Behind the settings the wind and the rain stop."""
    stopped: list[object] = []
    scene = _scene(None)
    scene.motion = SimpleNamespace(hold=lambda: None)  # type: ignore[assignment]
    scene.soundscape = SimpleNamespace(  # type: ignore[assignment]
        stop_ambience=stopped.append
    )
    scene.app = SimpleNamespace(settings="settings")  # type: ignore[assignment]
    scene.server = SimpleNamespace(port=None)  # type: ignore[assignment]
    scene.tick_backdrop()
    assert stopped == ["settings"]


def test_save_and_quit_stays_in_the_game_when_the_save_fails() -> None:
    """Leaving after a failed save would throw the world away unasked."""
    scene = _scene(_Server(fail=True))
    problem = scene.save_before_leaving()
    assert problem is not None
    assert problem.startswith("Could not save Home: disk full. ")
    assert problem.endswith("then try again.")
    assert not scene._left  # ruff: ignore[private-member-access]
    scene.server = _Server()  # type: ignore[assignment]
    assert scene.save_before_leaving() is None


def test_a_failed_save_is_logged_even_if_its_path_holds_a_percent_sign(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The path is a logging argument, not part of the format."""
    scene = _scene(_Server(fail=True))
    scene.save_path = Path("100%s of worlds") / "Home.sch5n"
    scene.save_before_leaving()
    (record,) = [r for r in caplog.records if "Saving the world" in r.msg]
    assert "100%s of worlds" in record.getMessage()


def test_a_guest_has_nothing_to_save_before_leaving() -> None:
    """Only the host's world is saved."""
    assert _scene(None).save_before_leaving() is None


def test_a_failed_write_is_worded_by_the_system_not_with_its_number() -> None:
    """The reason is the system's text, without the errno and file path."""
    error = OSError(errno.ENOSPC, "No space left on device", "/x/w.json.tmp")
    assert describe_save_error(error) == "No space left on device"
    assert describe_save_error(ValueError("odd")) == "odd"
    assert describe_save_error(KeyError()) == "KeyError"
