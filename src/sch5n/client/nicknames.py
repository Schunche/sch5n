# Copyright (c) 2026 Schunche
"""Show other players by the nickname the viewer gave them in Steam.

Only the viewer sees these: the server, the chat log and every other player
keep the real names. A player's colour stays that of the real name. Steam
only vouches for players who joined through Steam and for the host, so
nobody can borrow a friend's nickname by claiming their Steam id.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.chat import ChatKind

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from sch5n.net.protocol import ChatMessage

REFRESH_TICKS = 60
"""Ticks between looking the nicknames up again, so a nickname changed in
Steam shows soon."""

_NAME_FIRST = frozenset({ChatKind.DEATH, ChatKind.ACHIEVEMENT})
"""Kinds of lines the server writes starting with the player's name."""


class Nicknames:
    """The viewer's Steam nicknames for the players, by real name."""

    def __init__(self) -> None:
        """Start knowing none."""
        self.names: dict[str, str] = {}
        """Nickname by real name. Kept after a player leaves, so their
        leave line still shows the nickname."""
        self._seen: dict[str, int] = {}
        """Steam id by real name, of the players looked up."""
        self._wait = 0

    def update(
        self, ids: Mapping[str, int], lookup: Callable[[int], str | None]
    ) -> None:
        """Look up the nicknames now and then.

        `ids` gives the Steam id of the other players by name. `lookup`
        gives the viewer's nickname for a Steam id, `None` for none.
        """
        if self._wait > 0 and ids.items() <= self._seen.items():
            self._wait -= 1
            return
        self._wait = REFRESH_TICKS
        self._seen.update(ids)
        for name, steam_id in ids.items():
            nickname = lookup(steam_id)
            if nickname and nickname != name:
                self.names[name] = nickname
            else:
                self.names.pop(name, None)

    def shown(self, name: str) -> str:
        """Give the name to show for the player called `name`.

        Returns:
            str: The nickname, or `name` without one.

        """
        return self.names.get(name, name)

    def message(self, message: ChatMessage) -> ChatMessage:
        """Show the players of a chat line by their nicknames.

        Returns:
            ChatMessage: The line with nicknames, or `message` itself when
            nothing changes.

        """
        if not self.names:
            return message
        update: dict[str, str] = {}
        if message.sender in self.names:
            update["sender"] = self.names[message.sender]
        if message.target in self.names:
            update["target"] = self.names[message.target]
        if message.kind in _NAME_FIRST and not message.sender:
            text = message.text
            for name in sorted(self.names, key=len, reverse=True):
                if text.startswith(f"{name} "):
                    update["text"] = self.names[name] + text[len(name) :]
                    break
        return message.model_copy(update=update) if update else message
