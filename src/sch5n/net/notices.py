# Copyright (c) 2026 Schunche
"""Words for the player when joining fails or a game ends.

The network layer reports short technical reasons. These turn them into
sentences that say what happened and what to try.
"""

from __future__ import annotations

import errno
import socket

from sch5n.i18n import translate_line

NO_ROUTE = frozenset({errno.ENETUNREACH, errno.EHOSTUNREACH})
"""Error numbers for an address that cannot be reached from here."""
LOST_PREFIX = "Connection lost"
"""How `SocketConnection` starts the reason of a broken connection."""
UNREADABLE = (
    "Message too large",
    "Invalid compressed message",
    "The server sent something invalid",
    "Unexpected ",
)
"""How the reasons start of a peer that sends what the game cannot read:
usually something that is not a game server at all."""
SILENT = "The server stopped answering"
"""The reason of a session whose server went quiet."""
HOST_LEFT = "The host left the game"
"""The reason a hosting player gives the guests when they leave."""
SERVER_ERROR = "Server error"
"""The reason of a player the server dropped after a bug of its own."""
FLOODING = "Too many messages"
"""The reason of a player who sent more than the server takes."""
TIMED_OUT = "Connection timed out"
"""The reason of a player the server has not heard from for a while."""
SLOW = "Too slow to keep up"
"""The reason of a connection that fell too far behind."""
DROPPED = {
    FLOODING: (
        "The server dropped you for sending too many messages. Join again;"
        " if it keeps happening, tell the host."
    ),
    TIMED_OUT: (
        "The server had not heard from you for a while and closed the"
        " connection. Check your network and join again."
    ),
}
"""What to tell a player the server dropped for one of those reasons."""


def _describe_connect_error_english(
    error: OSError, host: str, port: int
) -> str:
    """Explain why a server could not be reached.

    Returns:
        str: A sentence for the player.

    """
    target = f"{host}:{port}"
    if isinstance(error, socket.gaierror):
        return f"Could not find {host}. Check the address."
    if isinstance(error, TimeoutError):
        return (
            f"{target} did not answer. Check that the address is right, that"
            " the game is open to the network there, and that no firewall"
            " blocks it."
        )
    if isinstance(error, ConnectionRefusedError):
        return (
            f"Nobody is hosting at {target} (connection refused). Check the"
            " address and the port."
        )
    if error.errno in NO_ROUTE:
        return f"Could not reach {host} from this network."
    detail = error.strerror or str(error) or type(error).__name__
    return f"Could not connect to {target}: {detail}"


def _describe_timeout_english(
    target: str, seconds: int, *, connected: bool
) -> str:
    """Explain that joining took too long.

    Returns:
        str: A sentence for the player.

    """
    unit = "second" if seconds == 1 else "seconds"
    if connected:
        return (
            f"{target} accepted the connection but did not let you in within"
            f" {seconds} {unit}."
        )
    return f"{target} did not answer within {seconds} {unit}."


def _describe_stalled(reason: str, *, joined: bool) -> str:
    """Explain a connection that went quiet, or fell behind.

    Returns:
        str: A sentence for the player.

    """
    if reason == SLOW:
        return "The connection was too slow to keep up with the game."
    if joined:
        return (
            "The server stopped answering, so the connection was closed."
            " Check your network."
        )
    return "The server stopped answering."


def _describe_lost(reason: str, *, joined: bool) -> str:
    """Explain a connection that broke, or one the peer could not be read on.

    Returns:
        str: A sentence for the player; empty if `reason` is none of these.

    """
    if reason == "Disconnected":
        return (
            "Lost connection to the server."
            if joined
            else "The server hung up before you could join."
        )
    if reason.startswith(LOST_PREFIX):
        detail = reason.removeprefix(LOST_PREFIX).removeprefix(": ")
        where = "" if joined else " while joining"
        return (
            f"Lost connection to the server{where} ({detail})."
            if detail
            else f"Lost connection to the server{where}."
        )
    if reason.startswith(UNREADABLE):
        if joined:
            return (
                "The server sent something this version of the game cannot"
                " read, so the connection was closed."
            )
        return (
            "The server sent something this version of the game cannot"
            " read. Check the address and the port: it may not be a game"
            " server."
        )
    if reason in {SILENT, SLOW}:
        return _describe_stalled(reason, joined=joined)
    return ""


def _describe_end_english(reason: str, *, joined: bool) -> str:
    """Explain why a connection to a server ended.

    Reasons the server wrote itself, like a ban or a full server, are
    already sentences and stay as they are.

    Args:
        reason: What the session reports.
        joined: Whether the player was in the game, not still joining.

    Returns:
        str: A sentence for the player.

    """
    if lost := _describe_lost(reason, joined=joined) or DROPPED.get(reason):
        return lost
    if reason == "The server closed":
        return "The server was shut down."
    if reason == HOST_LEFT:
        return f"{reason}."
    if reason == SERVER_ERROR:
        return (
            "The server ran into an error and dropped you. Join again; if it "
            "keeps happening, the server's log says more."
        )
    if reason.startswith(("Kicked", "Banned")):
        text = f"You were {reason[0].lower()}{reason[1:]}"
        return text if ":" in text else text + "."
    return reason


def describe_connect_error(error: OSError, host: str, port: int) -> str:
    """Explain why a server could not be reached, in the language in use.

    Returns:
        str: A sentence for the player.

    """
    return translate_line(_describe_connect_error_english(error, host, port))


def describe_timeout(target: str, seconds: int, *, connected: bool) -> str:
    """Explain that joining took too long, in the language in use.

    Returns:
        str: A sentence for the player.

    """
    return translate_line(
        _describe_timeout_english(target, seconds, connected=connected)
    )


def describe_end(reason: str, *, joined: bool) -> str:
    """Explain why a connection to a server ended, in the language in use.

    The server's reasons are finished English lines, translated by the
    catalog's templates.

    Returns:
        str: A sentence for the player.

    """
    return translate_line(_describe_end_english(reason, joined=joined))
