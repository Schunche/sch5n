# Copyright (c) 2026 Schunche
"""Writing the world file away from the game's thread.

Saving a big world takes a while (compressing, writing, waiting for the
disk to confirm), and a game that stands still that long looks frozen to
its player and silent to its clients. The game thread only takes a
`WorldSnapshot` (quick); a `BackgroundSaver` does the rest on a thread of
its own.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from sch5n.log.logger import LOGGER

if TYPE_CHECKING:
    from collections.abc import Callable


def log_failed_save(what: str, error: BaseException, *where: object) -> None:
    """Log that a world was not saved, with a trace only for a surprise.

    A disk that is full or a folder that cannot be written to is something
    the player can fix: one line says it, with the file and the system's
    words. Any other error is a bug and keeps its traceback. `what` is a
    logging format for `where`.
    """
    if isinstance(error, OSError):
        LOGGER.error(what + ": %s", *where, error)
    else:
        LOGGER.error(what, *where, exc_info=error)


class BackgroundSaver:
    """Runs saves one at a time on a worker thread.

    At most one save runs. A save asked for while another runs waits and
    takes the place of any save that was waiting, since it is newer: the
    saves in between would only have been overwritten at once.
    """

    def __init__(self) -> None:
        """Start with nothing to do."""
        self._changed = threading.Condition()
        self._pending: Callable[[], None] | None = None
        self._running = False
        self._error: Exception | None = None
        self._failing = False

    @property
    def busy(self) -> bool:
        """Whether a save is running or waiting."""
        with self._changed:
            return self._running or self._pending is not None

    @property
    def failing(self) -> bool:
        """Whether the last save that finished failed."""
        with self._changed:
            return self._failing

    def submit(self, job: Callable[[], None]) -> None:
        """Have `job` run on the worker thread, after the one running.

        A failure of `job` is logged and kept for `take_error`; it never
        reaches the caller.
        """
        with self._changed:
            self._pending = job
            if self._running:
                return
            self._running = True
        self._start()

    def run_now(self, job: Callable[[], None]) -> None:
        """Run `job` here, once the running save is done, instead of waiting.

        The job is newer than any save waiting, which is dropped. What it
        raises is raised here.
        """
        with self._changed:
            self._pending = None
            self._changed.wait_for(lambda: not self._running)
            self._running = True
        try:
            job()
        except BaseException:
            self._finish()
            raise
        with self._changed:
            self._error = None
            self._failing = False
        self._finish()

    def discard(self) -> None:
        """Drop the save that waits, and wait for the one that runs.

        For a game that is left without saving: nothing may still write
        its file once the player is on, say, loading that world again.
        """
        with self._changed:
            self._pending = None
            self._changed.wait_for(lambda: not self._running)

    def wait(self) -> None:
        """Wait for the running save and the one waiting to be done."""
        with self._changed:
            self._changed.wait_for(
                lambda: not self._running and self._pending is None
            )

    def take_error(self) -> Exception | None:
        """Tell what made the last background save fail, once.

        Returns:
            Exception | None: The failure, `None` when the last one worked
            or it was told already.

        """
        with self._changed:
            error, self._error = self._error, None
        return error

    def _finish(self) -> None:
        """Let go after a save that ran here, and go on with one waiting."""
        with self._changed:
            if self._pending is None:
                self._running = False
                self._changed.notify_all()
                return
        self._start()

    def _start(self) -> None:
        # A daemon thread, so that a disk that never answers cannot keep the
        # game from closing; the closing save waits for it anyway.
        threading.Thread(
            target=self._work, name="world-saver", daemon=True
        ).start()

    def _work(self) -> None:
        while True:
            with self._changed:
                job, self._pending = self._pending, None
                if job is None:
                    self._running = False
                    self._changed.notify_all()
                    return
            try:
                job()
            except BaseException as error:  # ruff: ignore[blind-except]
                # Nothing above this thread could do more than be told. Not
                # even an exit may end the loop with `_running` still set,
                # which would hold every `wait` and the closing save for ever.
                log_failed_save("Saving the world failed", error)
                with self._changed:
                    self._error = (
                        error
                        if isinstance(error, Exception)
                        else OSError(f"saving stopped by {error!r}")
                    )
                    self._failing = True
            else:
                with self._changed:
                    self._error = None
                    self._failing = False
