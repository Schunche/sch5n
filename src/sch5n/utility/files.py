# Copyright (c) 2026 Schunche
"""Writing and setting aside the files the game keeps."""

from __future__ import annotations

import contextlib
import errno
import glob
import itertools
import os
import shutil
import sys
import time
from typing import TYPE_CHECKING

from sch5n.log.logger import LOGGER

if TYPE_CHECKING:
    from pathlib import Path

BACKUP_SUFFIX = ".bak"
"""Added to a file's name for the copy of what it held before the last save."""
DAMAGED_SUFFIX = ".bad"
"""Added to the name of a file that could not be read, when it is set aside."""
MAX_DAMAGED_COPIES = 5
"""Most set aside copies of one file; older ones make way."""
TEMPORARY_SUFFIX = ".tmp"
"""Ends the name of a file that is being written, before it takes its place."""
_WRITE_NUMBERS = itertools.count(1)


def temporary_name(path: Path) -> Path:
    """Give a name for the file `path` is written to before it is replaced.

    The name holds the process and a number, so that two instances (or two
    threads) saving one file never write to the same temporary file.

    Returns:
        Path: A path beside `path` that no other write uses.

    """
    return path.with_name(
        f"{path.name}.{os.getpid()}.{next(_WRITE_NUMBERS)}{TEMPORARY_SUFFIX}"
    )


def temporary_files(path: Path) -> list[Path]:
    """List what writes of `path` left behind, like after a crash.

    Returns:
        list[Path]: The temporary files there are of `path`, those of the
        old single name too.

    """
    escaped = glob.escape(path.name)
    return [
        *path.parent.glob(f"{escaped}.*{TEMPORARY_SUFFIX}"),
        *path.parent.glob(f"{escaped}{TEMPORARY_SUFFIX}"),
    ]


def write_atomic(
    path: Path, data: bytes | str, *, backup: bool = False
) -> None:
    """Write a file so that a crash leaves the old one or the new one whole.

    The data goes to a file beside it, is flushed to the disk, and then
    takes the place of `path` in one step. With `backup`, the file it
    replaces stays as `path` plus `BACKUP_SUFFIX` (a second name for the
    same data where the system allows it, so it costs no copy).

    Raises:
        OSError: The folder cannot be written to, or the disk is full. The
            old file is left as it was.

    """
    if isinstance(data, str):
        data = data.encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = temporary_name(path)
    try:
        _write_to_disk(temporary, data)
        if backup and path.exists():
            _keep_previous(path)
        _replace(temporary, path)
    except OSError:
        with contextlib.suppress(OSError):
            temporary.unlink()
        raise


REPLACE_TRIES = 6 if sys.platform == "win32" else 1
"""Times a file is put in the place of another before giving up. Windows
refuses while a virus scanner or the indexer holds the old file for a
moment, which passes."""
REPLACE_WAIT = 0.05
"""Seconds before the second try, doubling for each one after."""


def _replace(source: Path, target: Path) -> None:
    """Move `source` over `target`, trying again where a busy file may free.

    Raises:
        PermissionError: The last try was refused too (other failures
            of the move are the caller's).

    """
    wait = REPLACE_WAIT
    for attempt in range(1, REPLACE_TRIES + 1):
        try:
            source.replace(target)
        except PermissionError:
            if attempt == REPLACE_TRIES:
                raise
            time.sleep(wait)
            wait *= 2
        else:
            return


_SYNC_UNSUPPORTED = frozenset({
    errno.EINVAL,
    errno.ENOTSUP,
    errno.ENOSYS,
    errno.EPERM,
})
"""Errors of a file system that cannot sync, as opposed to a failed disk."""


def _write_to_disk(path: Path, data: bytes) -> None:
    """Write a file and wait until the system has it on the disk.

    Raises:
        OSError: The file cannot be written, or the disk failed.

    """
    with path.open("wb") as file:
        file.write(data)
        file.flush()
        try:
            os.fsync(file.fileno())
        except OSError as error:
            # Some file systems (network shares, phone storage) cannot sync
            # a file; the write itself still went through.
            if error.errno not in _SYNC_UNSUPPORTED:
                raise


def _keep_previous(path: Path) -> None:
    """Make `path`'s present content the backup, if the system allows.

    The earlier backup stays until the new one is whole. Where a file
    cannot get a second name (FAT, some network shares and phone storage)
    the content is copied instead.
    """
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    fresh = path.with_name(path.name + BACKUP_SUFFIX + ".new")
    try:
        _link_or_copy(path, fresh)
        fresh.replace(backup)
    except OSError:
        LOGGER.debug("No backup of %s", path)
        with contextlib.suppress(OSError):
            fresh.unlink()


def _link_or_copy(source: Path, target: Path) -> None:
    """Make `target` another name for `source`, or a copy of it."""
    target.unlink(missing_ok=True)
    try:
        os.link(source, target)
    except OSError, NotImplementedError:
        shutil.copyfile(source, target)


def set_aside(path: Path) -> Path | None:
    """Move a file that could not be read out of the way, keeping it.

    The next save then does not write over it, so the player or a
    developer can still look at it. The newest `MAX_DAMAGED_COPIES` are
    kept.

    Returns:
        Path | None: Where it is now; `None` if it could not be moved.

    """
    target = path.with_name(path.name + DAMAGED_SUFFIX)
    number = 1
    while target.exists():
        number += 1
        target = path.with_name(f"{path.name}{DAMAGED_SUFFIX}{number}")
    try:
        path.replace(target)
    except OSError as error:
        LOGGER.warning("Could not set %s aside: %s", path, error)
        return None
    # The newest copies are kept, so this one counts as the newest even when
    # the file itself is older than the ones set aside before.
    with contextlib.suppress(OSError):
        os.utime(target)
    _forget_old_copies(path, target)
    LOGGER.warning("Set the unreadable %s aside as %s", path.name, target.name)
    return target


def keep_copy(path: Path) -> Path | None:
    """Copy a file that was read only in part, before a save changes it.

    Like `set_aside`, but the file stays where it is, as it is still read.
    Nothing is copied when a kept copy already holds the same bytes, so a
    start after a start does not fill the places with one file.

    Returns:
        Path | None: The copy; `None` if it could not be made.

    """
    try:
        content = path.read_bytes()
        for copy in path.parent.glob(
            f"{glob.escape(path.name)}{DAMAGED_SUFFIX}*"
        ):
            if copy.read_bytes() == content:
                return copy
    except OSError as error:
        LOGGER.warning("Could not copy %s: %s", path, error)
        return None
    target = path.with_name(path.name + DAMAGED_SUFFIX)
    number = 1
    while target.exists():
        number += 1
        target = path.with_name(f"{path.name}{DAMAGED_SUFFIX}{number}")
    try:
        shutil.copyfile(path, target)
    except OSError as error:
        LOGGER.warning("Could not copy %s: %s", path, error)
        return None
    _forget_old_copies(path, target)
    return target


def _forget_old_copies(path: Path, newest: Path) -> None:
    """Delete the oldest set aside copies of `path`, never `newest`.

    A copy another process removed meanwhile, or one that cannot be
    looked at, is skipped rather than ending the whole clean up.
    """
    dated: list[tuple[int, Path]] = []
    for copy in path.parent.glob(f"{glob.escape(path.name)}{DAMAGED_SUFFIX}*"):
        if copy == newest:
            continue
        try:
            dated.append((copy.stat().st_mtime_ns, copy))
        except OSError:
            continue
    dated.sort()
    # `newest` takes one of the places, so one old copy fewer is kept.
    for _, old in dated[: max(0, len(dated) - (MAX_DAMAGED_COPIES - 1))]:
        with contextlib.suppress(OSError):
            old.unlink()
