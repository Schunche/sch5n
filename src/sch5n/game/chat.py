# Copyright (c) 2026 Schunche
"""Chat rules shared by the server and the clients: limits and cleaning."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from enum import StrEnum

MAX_CHAT_LENGTH = 160
"""Longest chat message, in characters."""
CHAT_HISTORY = 100
"""Messages kept for scrollback."""
CHAT_BURST = 5
"""Messages a player may send in quick succession."""
CHAT_REFILL_TICKS = 30
"""Ticks until a player may send one more message after a burst."""
TYPING_REFRESH_TICKS = 120
"""While someone types, their client repeats that every this many ticks."""
TYPING_EXPIRE_TICKS = 300
"""A player nothing was heard from for this many ticks stops showing as
typing, so a client that vanishes mid sentence does not type forever."""
TYPING_MIN_GAP = 20
"""Fewest ticks between two typing flags a client sends."""
TYPING_BURST = 3
"""Typing flags the server takes at once from one player."""


class ChatKind(StrEnum):
    """What a chat line is."""

    CHAT = "chat"
    """A player said something."""
    JOIN = "join"
    LEAVE = "leave"
    SYSTEM = "system"
    """Information from the server, for one player or everyone."""
    DEATH = "death"
    """A player died; the text says of what."""
    ACHIEVEMENT = "achievement"
    """A player unlocked an achievement."""
    WHISPER = "whisper"
    """A private message from `sender` to one other player."""
    TIP = "tip"
    """A tip for a new player, written by their own game and seen only by
    them: it never goes through the server or into the world's chat log."""


def sanitize(text: str, limit: int = MAX_CHAT_LENGTH) -> str:
    """Make text safe to show.

    Control and invisible characters go, whitespace becomes single spaces
    and the text is cut to `limit` characters.

    Returns:
        str: The cleaned text, empty if nothing printable was left.

    """
    kept = [
        " " if char.isspace() else char
        for char in text
        if char.isspace()
        or unicodedata.category(char) not in {"Cc", "Cf", "Cs", "Co", "Cn"}
    ]
    return " ".join("".join(kept).split())[:limit].rstrip()


@dataclass(slots=True)
class RateLimit:
    """Allows `CHAT_BURST` messages at once, then one per refill period."""

    tokens: float = CHAT_BURST
    last_tick: int = 0

    def allow(self, tick: int) -> bool:
        """Spend a token at server tick `tick`.

        Returns:
            bool: Whether the message may be sent.

        """
        gained = max(0, tick - self.last_tick) / CHAT_REFILL_TICKS
        self.tokens = min(CHAT_BURST, self.tokens + gained)
        self.last_tick = tick
        if self.tokens < 1:
            return False
        self.tokens -= 1
        return True


class TypingGate:
    """Decides when a client tells the server whether its player is typing.

    A change is sent at once unless one went out lately; it then waits for
    `TYPING_MIN_GAP`. While typing, the flag is repeated now and then.
    """

    def __init__(self) -> None:
        """Start silent: nobody is typing."""
        self.sent = False
        self.ticks = 0
        """Ticks counted by `step`."""
        self.last = -TYPING_MIN_GAP
        """The tick the last flag went out."""

    def step(self, *, typing: bool) -> bool | None:
        """Count a tick and say what to send.

        Returns:
            bool | None: The flag to send, or `None` for nothing.

        """
        self.ticks += 1
        due = self.ticks - self.last
        changed = typing != self.sent
        if due < TYPING_MIN_GAP or not (
            changed or (typing and due >= TYPING_REFRESH_TICKS)
        ):
            return None
        self.sent = typing
        self.last = self.ticks
        return typing
