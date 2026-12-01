# Copyright (c) 2026 Schunche
"""How the lines of the chat look: colours of names and kinds, and times."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sch5n.client.player_colors import player_color
from sch5n.game.chat import ChatKind
from sch5n.i18n import tr

if TYPE_CHECKING:
    from collections.abc import Callable

    from sch5n.net.protocol import ChatMessage

WHISPER_VERB = " whispers to "
"""Between the two names of a whisper line, in English."""


def whisper_verb() -> str:
    """Return what stands between the two names of a whisper line.

    Returns:
        str: The words, in the language in use.

    """
    return tr(WHISPER_VERB)


type Color = tuple[int, int, int]

KIND_COLORS: dict[ChatKind, Color] = {
    ChatKind.JOIN: (150, 226, 160),
    ChatKind.LEAVE: (172, 176, 190),
    ChatKind.DEATH: (240, 122, 122),
    ChatKind.ACHIEVEMENT: (250, 214, 100),
    ChatKind.WHISPER: (214, 184, 255),
    ChatKind.TIP: (140, 200, 236),
}
"""Colour of the lines that are not somebody talking; system lines use the
theme's accent."""


@dataclass(frozen=True, slots=True)
class Mark:
    """A stretch of a line that is drawn in a colour of its own."""

    start: int
    """Index of the first character."""
    length: int
    color: Color


def name_marks(
    message: ChatMessage, shown: Callable[[str], str] = str
) -> tuple[Mark, ...]:
    """Find the player names of a line, which get the player's colour.

    `shown` gives the name shown for a player (a nickname); the colour
    stays that of the real name.

    Returns:
        tuple[Mark, ...]: Where each name stands in the line as
        `chat.format_line` writes it.

    """
    sender = message.sender
    if not sender:
        return ()
    size = len(shown(sender))
    match message.kind:
        case ChatKind.CHAT:
            return (Mark(1, size, player_color(sender)),)
        case ChatKind.JOIN | ChatKind.LEAVE:
            return (Mark(0, size, player_color(sender)),)
        case ChatKind.WHISPER:
            target = message.target
            return (
                Mark(0, size, player_color(sender)),
                Mark(
                    size + len(whisper_verb()),
                    len(shown(target)),
                    player_color(target),
                ),
            )
        case _:
            return ()


def clock_text(stamp: int) -> str:
    """Write the time a line was said, in the player's own time zone.

    Returns:
        str: Hours and minutes, empty when the time is not known.

    """
    if stamp <= 0:
        return ""
    return time.strftime("%H:%M", time.localtime(stamp))
