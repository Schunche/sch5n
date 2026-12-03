# Copyright (c) 2026 Schunche
"""The dedicated server's options file, `server.json`.

All keys are optional: `{"max_players": 8, "motd": "Welcome!",
"whitelist": ["alice", "bob"], "difficulty": "hard", "cheats": false}`.
Command line options win over it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from sch5n.error.exceptions import ParseError
from sch5n.game.config import MAX_PLAYERS, Difficulty, load_model

if TYPE_CHECKING:
    from pathlib import Path

    from pydantic_core import ErrorDetails

SERVER_CONFIG_FILE = "server.json"
MAX_MOTD_LENGTH = 400
"""Longest message of the day, in characters, all lines together."""


class ServerConfig(BaseModel):
    """Options of a dedicated server."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_players: int = Field(default=MAX_PLAYERS, ge=1, le=MAX_PLAYERS)
    """Players admitted at once."""
    motd: str = Field(default="", max_length=MAX_MOTD_LENGTH)
    """Message of the day, shown in chat to each player who joins. A `\\n`
    starts a new line."""
    whitelist: list[str] = Field(default_factory=list)
    """Names allowed to join. Empty lets everybody in."""
    difficulty: Difficulty | None = None
    """How hard the world is, saved with it. `None` keeps the world's own."""
    cheats: bool | None = None
    """Whether cheat commands work, saved with the world. `None` keeps the
    world's own, off for a new one."""


def load_server_config(path: Path) -> ServerConfig:
    """Read the options file, if there is one.

    Returns:
        ServerConfig: The options; the defaults without a file.

    Raises:
        ParseError: The file cannot be read or holds invalid options.

    """
    if not path.exists():
        return ServerConfig()
    try:
        return load_model(ServerConfig, path)
    # Bytes that are not text are a `ValueError`, like a bad value.
    except (OSError, ValueError) as error:
        msg = f"Cannot use {path}: {_describe(error)}"
        raise ParseError(msg) from error


def _describe(error: OSError | ValueError) -> str:
    """Word what is wrong with the options file, key by key.

    A validation error prints with a count, its type codes and a link to
    pydantic's site; the operator needs the key and what is wrong with it.

    Returns:
        str: The reasons, one after the other, and what to do.

    """
    if isinstance(error, ValidationError):
        reasons = "; ".join(
            _reason(found) for found in error.errors(include_url=False)
        )
        return f"{reasons}. Fix it, or remove the file to use the defaults"
    return str(error)


def _reason(found: ErrorDetails) -> str:
    """Word one problem of the options file.

    Returns:
        str: The key, if there is one, and what is wrong with it.

    """
    if found["type"] == "extra_forbidden":
        known = ", ".join(ServerConfig.model_fields)
        return f"{found["loc"][-1]}: not an option (the options are {known})"
    message = found["msg"]
    if found["type"] == "json_invalid":
        message += " (the file is plain JSON: no comments or trailing commas)"
    if not found["loc"]:
        return message
    return ".".join(map(str, found["loc"])) + ": " + message
