# Copyright (c) 2026 Schunche
"""Work that runs next to the frame loop, so the window keeps answering.

A `LoadTask` runs one function on a worker thread and reports its stage and
progress. The loading screen (`scenes/loading.py`) shows them. Nothing the
function does may touch the GPU: the scene that follows is built on the
main thread from its result.
"""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor, wait
from typing import TYPE_CHECKING

from sch5n.error.exceptions import ParseError
from sch5n.i18n import tr, translate_line
lazy from sch5n.world.save import DamagedWorldError, NewerWorldError

if TYPE_CHECKING:
    from collections.abc import Callable


class LoadCancelledError(Exception):
    """Raised inside the worker once the player cancelled."""


class Progress:
    """Where a piece of loading work reports to.

    This one ignores it, for work that is run to the end on the spot.
    """

    def advance(self, stage: str, fraction: float) -> None:
        """Say what is going on, and how far along all of it is (0 to 1)."""

    def check(self) -> None:
        """Stop the work, by raising, if it was cancelled."""


class LoadTask[T](Progress):
    """Runs `work` on a worker thread, without blocking the caller.

    The work is given the task as its `Progress`. If it is cancelled, the
    work stops at its next `advance` or `check`, and whatever it returned
    anyway is given to `discard`, so a half started server can be closed.
    """

    def __init__(
        self,
        work: Callable[[LoadTask[T]], T],
        discard: Callable[[T], None] | None = None,
    ) -> None:
        """Start working."""
        self.stage = ""
        """What is going on, in words for the player."""
        self.fraction = 0.0
        """How much of the work is done, from 0 to 1."""
        self._discard = discard
        self._cancelled = False
        executor = ThreadPoolExecutor(1, thread_name_prefix="loading")
        self._future: Future[T] = executor.submit(work, self)
        executor.shutdown(wait=False)

    def advance(self, stage: str, fraction: float) -> None:
        """Report progress from the worker, and stop if cancelled."""
        self.check()
        self.stage = stage
        self.fraction = max(self.fraction, min(1.0, fraction))

    def check(self) -> None:
        """Stop the work, by raising, if it was cancelled.

        Raises:
            LoadCancelledError: The player cancelled.

        """
        if self._cancelled:
            raise LoadCancelledError

    @property
    def done(self) -> bool:
        """Whether the work ended, with a result or an error."""
        return self._future.done()

    @property
    def cancelled(self) -> bool:
        """Whether `cancel` was called."""
        return self._cancelled

    @property
    def error(self) -> BaseException | None:
        """What stopped the work, `None` while it runs or after success."""
        if not self._future.done():
            return None
        return self._future.exception()

    def result(self) -> T:
        """Take the result of finished work.

        Returns:
            T: What the work returned.

        """
        return self._future.result()

    def cancel(self) -> None:
        """Ask the work to stop, and clean up after it, without waiting."""
        if self._cancelled:
            return
        self._cancelled = True
        self._future.add_done_callback(self._clean_up)

    def _clean_up(self, future: Future[T]) -> None:
        """Hand a result nobody wants to `discard`. Runs on the worker."""
        if future.cancelled() or future.exception() is not None:
            return
        if self._discard is not None:
            self._discard(future.result())

    def wait(self, timeout: float | None = None) -> bool:
        """Wait for the work to end, for tests and for closing the game.

        Returns:
            bool: Whether it ended in time.

        """
        finished, _ = wait([self._future], timeout)
        return bool(finished)


def describe_load_error(error: BaseException, what: str) -> str:
    """Word a failure of the work for the player.

    Returns:
        str: A line saying `what` could not be done, and why.

    """
    if isinstance(error, DamagedWorldError):
        # The file's name and what the JSON parser said help nobody here.
        return tr(
            "Could not {what}: its file is damaged. Restore a backup of it, or"
            " delete the world.",
            what=translate_line(what),
        )
    if isinstance(error, NewerWorldError):
        return tr(
            "Could not {what}: it was saved by a newer version of the game."
            " Update the game to open it.",
            what=translate_line(what),
        )
    if isinstance(error, ParseError):
        return tr(
            "Could not {what}: {error}", what=translate_line(what), error=error
        )
    if isinstance(error, OSError) and error.strerror:
        # The system's words ("No space left on device"), not the path.
        return tr(
            "{problem}. Check the free disk space and the worlds folder, "
            "then try again.",
            problem=tr(
                "Could not {what}: {error}",
                what=translate_line(what),
                error=error.strerror,
            ),
        )
    return tr(
        "Could not {what}: {kind}: {error}",
        what=translate_line(what),
        kind=type(error).__name__,
        error=error,
    )
