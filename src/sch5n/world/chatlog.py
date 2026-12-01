# Copyright (c) 2026 Schunche
"""Chat history kept in a file next to the world.

One line per message: `timestamp<TAB>kind<TAB>sender<TAB>text`. Kinds are
those of `ChatKind` plus `command` for a typed command; tips are never kept,
since only their own player's game knows them. The file is only ever
appended to.
"""

from __future__ import annotations

from collections import deque
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sch5n.log.logger import LOGGER

if TYPE_CHECKING:
    from pathlib import Path

COMMAND = "command"
"""Kind of a line for a command a player typed."""
_FIELDS = 4


def chat_log_path(world_file: Path) -> Path:
    """Where the chat of a world file is kept.

    Returns:
        Path: The chat log, next to the world file.

    """
    return world_file.with_suffix(".chat.log")


def _clean(text: str) -> str:
    return " ".join(text.split())


def append_line(path: Path, kind: str, sender: str, text: str) -> None:
    """Add a line to the log, creating it if needed. Never raises."""
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    line = "\t".join((stamp, kind, _clean(sender), _clean(text)))
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError as error:
        LOGGER.warning("Cannot write chat log %s: %s", path, error)


def read_recent(path: Path, limit: int) -> list[tuple[str, str, str, str]]:
    """Read the last lines of a log.

    Returns:
        list[tuple[str, str, str, str]]: `(timestamp, kind, sender, text)`,
        oldest first. Empty if there is no readable log.

    """
    try:
        with path.open(encoding="utf-8") as handle:
            lines = deque(handle, maxlen=limit)
    except OSError, UnicodeDecodeError:
        return []
    rows: list[tuple[str, str, str, str]] = []
    for line in lines:
        parts = line.rstrip("\n").split("\t", _FIELDS - 1)
        if len(parts) == _FIELDS:
            rows.append((parts[0], parts[1], parts[2], parts[3]))
    return rows
