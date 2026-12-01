# Copyright (c) 2026 Schunche
"""Writing and setting aside the files the game keeps."""

from __future__ import annotations

import contextlib
import os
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
    temporary = path.with_name(path.name + ".tmp")
    try:
        _write_to_disk(temporary, data)
        if backup and path.exists():
            _keep_previous(path)
        temporary.replace(path)
    except OSError:
        with contextlib.suppress(OSError):
            temporary.unlink()
        raise


def _write_to_disk(path: Path, data: bytes) -> None:
    """Write a file and wait until the system has it on the disk."""
    with path.open("wb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())


def _keep_previous(path: Path) -> None:
    """Make `path`'s present content the backup, if the system allows."""
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    try:
        backup.unlink(missing_ok=True)
        os.link(path, backup)
    except OSError, NotImplementedError:
        LOGGER.debug("No backup of %s", path)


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
    copies = sorted(
        path.parent.glob(f"{path.name}{DAMAGED_SUFFIX}*"),
        key=lambda copy: copy.stat().st_mtime,
    )
    for old in copies[:-MAX_DAMAGED_COPIES]:
        with contextlib.suppress(OSError):
            old.unlink()
    LOGGER.warning("Set the unreadable %s aside as %s", path.name, target.name)
    return target
