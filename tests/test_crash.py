# Copyright (c) 2026 Schunche
"""A game that cannot start, or stops on an error, says so."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import pytest

from sch5n.client import __main__ as client_entry
from sch5n.client import crash
from sch5n.client.window import WindowError
from sch5n.i18n import set_language
from sch5n.log import logger

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def dialogs(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Catch the dialogs instead of showing them.

    Returns:
        list[tuple[str, str]]: Title and text of each one shown.

    """
    shown: list[tuple[str, str]] = []
    monkeypatch.setattr(crash, "show_dialog", lambda *a: shown.append(a))
    return shown


@pytest.fixture
def english() -> Iterator[None]:
    """Use English text, and leave it so.

    Yields:
        None: Once the language is set.

    """
    set_language("en")
    yield
    set_language("en")


@pytest.mark.usefixtures("english")
def test_a_window_that_cannot_open_points_at_the_graphics_driver() -> None:
    """Window and context errors get the OpenGL advice, others do not."""
    text = crash.describe_startup_failure(WindowError("no context"))
    assert "OpenGL 3.3" in text
    assert "WindowError: no context" in text
    assert "The log is in" in text
    assert "attach latest.log.jsonl" in text
    other = crash.describe_startup_failure(ValueError("bad"))
    assert "OpenGL" not in other
    assert "ValueError: bad" in other


@pytest.mark.usefixtures("english")
def test_a_long_error_is_cut() -> None:
    """The dialog stays a size a screen can show."""
    text = crash.describe_crash(RuntimeError("x" * 10**5))
    assert len(text) < crash.DETAIL_LIMIT + 400


@pytest.mark.usefixtures("english")
def test_failing_to_start_is_shown_logged_and_ends_the_game(
    dialogs: list[tuple[str, str]],
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A dialog, a line on stderr and a log entry; exit code 1."""
    with pytest.raises(SystemExit) as ended, caplog.at_level(logging.ERROR):
        crash.startup_failed(WindowError("no context"))
    assert ended.value.code == 1
    assert dialogs[0][0] == "sch5n could not start"
    assert "OpenGL 3.3" in dialogs[0][1]
    assert "OpenGL 3.3" in capsys.readouterr().err
    assert any("could not start" in r.message for r in caplog.records)


@pytest.mark.usefixtures("english")
def test_a_run_nobody_watches_shows_no_dialog(
    dialogs: list[tuple[str, str]], capsys: pytest.CaptureFixture[str]
) -> None:
    """With `dialog` off (`--hidden`) a failure only ends the run, as text."""
    with pytest.raises(SystemExit) as ended:
        crash.startup_failed(WindowError("no context"), dialog=False)
    assert ended.value.code == 1
    with pytest.raises(SystemExit):
        crash.crashed(RuntimeError("boom"), dialog=False)
    assert not dialogs
    assert "boom" in capsys.readouterr().err


@pytest.mark.usefixtures("english")
def test_a_launch_without_a_console_still_ends_cleanly(
    dialogs: list[tuple[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A windowed Windows launch has no stderr: the dialog still shows."""
    monkeypatch.setattr("sys.stderr", None)
    with pytest.raises(SystemExit):
        crash.crashed(RuntimeError("boom"))
    assert dialogs


class FailingApp:
    """An application that fails in the way set in `fail`."""

    fail: dict[str, BaseException] = {}  # ruff: ignore[mutable-class-default]

    def __init__(self, options: Any) -> None:  # ruff: ignore[any-type]
        """Fail to start, if told to."""
        self.options = options
        if "start" in self.fail:
            raise self.fail["start"]

    def run(self, first: Any) -> None:  # ruff: ignore[any-type]
        """Fail while running, if told to."""
        del first
        if "run" in self.fail:
            raise self.fail["run"]


@pytest.mark.usefixtures("english")
@pytest.mark.parametrize(
    ("where", "error", "title"),
    [
        ("start", WindowError("no window"), "sch5n could not start"),
        ("start", ImportError("missing library"), "sch5n could not start"),
        ("run", RuntimeError("boom"), "sch5n stopped"),
    ],
)
def test_the_entry_point_reports_instead_of_a_traceback(
    monkeypatch: pytest.MonkeyPatch,
    dialogs: list[tuple[str, str]],
    where: str,
    error: Exception,
    title: str,
) -> None:
    """Both starting and running end in a dialog and exit code 1."""
    FailingApp.fail = {where: error}
    monkeypatch.setattr(client_entry, "App", FailingApp)
    monkeypatch.setattr(client_entry, "init_logging", lambda: None)
    monkeypatch.setattr(client_entry, "request_window", lambda *_: None)
    with pytest.raises(SystemExit) as ended:
        client_entry.main([])
    assert ended.value.code == 1
    assert dialogs[0][0] == title
    assert str(error) in dialogs[0][1]
    FailingApp.fail = {}


@pytest.mark.usefixtures("english")
def test_a_hidden_run_that_fails_does_not_wait_for_a_click(
    monkeypatch: pytest.MonkeyPatch, dialogs: list[tuple[str, str]]
) -> None:
    """`--hidden` is for scripts: the failure ends the run without a dialog."""
    FailingApp.fail = {"start": WindowError("no window")}
    monkeypatch.setattr(client_entry, "App", FailingApp)
    monkeypatch.setattr(client_entry, "init_logging", lambda: None)
    monkeypatch.setattr(client_entry, "request_window", lambda *_: None)
    with pytest.raises(SystemExit) as ended:
        client_entry.main(["--hidden"])
    assert ended.value.code == 1
    assert not dialogs
    FailingApp.fail = {}


def test_no_screen_means_no_dialog_and_no_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Showing the dialog never raises, headless or not."""

    def broken(*_args: object, **_kwargs: object) -> None:
        raise crash.pygame.error

    monkeypatch.setattr(crash.pygame.display, "init", broken)
    crash.show_dialog("title", "text")


def test_a_log_that_cannot_be_written_does_not_stop_the_game(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Without a place for the log, logging goes to the console."""

    def read_only(*_args: object, **_kwargs: object) -> None:
        raise PermissionError(13, "Read-only file system")

    seen: list[object] = []
    monkeypatch.setattr(logger._STATE, "initialized", False)  # ruff: ignore[private-member-access]
    monkeypatch.setattr(logger, "_configure", read_only)
    monkeypatch.setattr(logging, "basicConfig", lambda **kw: seen.append(kw))
    with caplog.at_level(logging.WARNING):
        logger.init()
    assert seen
    assert any("Not writing a log file" in r.message for r in caplog.records)
    monkeypatch.setattr(logger._STATE, "initialized", False)  # ruff: ignore[private-member-access]


@pytest.mark.usefixtures("english")
def test_the_failure_texts_are_in_hungarian() -> None:
    """Every sentence of the dialogs is translated."""
    set_language("hu")
    try:
        text = crash.describe_startup_failure(WindowError("x"))
        assert "OpenGL 3.3" in text
        assert "The game needs" not in text
        assert "The game ran into" not in crash.describe_crash(
            RuntimeError("x")
        )
        assert "Something went wrong" not in crash.describe_startup_failure(
            ValueError("x")
        )
    finally:
        set_language("en")


@pytest.mark.usefixtures("english")
def test_ctrl_c_in_the_console_quits_without_a_traceback_or_dialog(
    monkeypatch: pytest.MonkeyPatch,
    dialogs: list[tuple[str, str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Ctrl+C is a way to stop the game, not a crash to explain."""
    FailingApp.fail = {"run": KeyboardInterrupt()}
    monkeypatch.setattr(client_entry, "App", FailingApp)
    monkeypatch.setattr(client_entry, "init_logging", lambda: None)
    monkeypatch.setattr(client_entry, "request_window", lambda *_: None)
    with pytest.raises(SystemExit) as ended:
        client_entry.main([])
    FailingApp.fail = {}
    assert ended.value.code == client_entry.INTERRUPTED
    assert not dialogs
    assert not capsys.readouterr().err
