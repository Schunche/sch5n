# Copyright (c) 2026 Schunche
"""The viewer sees other players by their Steam nicknames."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.client.chat import ChatBox
from sch5n.client.chat_style import name_marks
from sch5n.client.nicknames import REFRESH_TICKS, Nicknames
from sch5n.client.player_colors import player_color
from sch5n.client.player_list import player_rows
from sch5n.game.chat import ChatKind
from sch5n.net.protocol import ChatMessage
from sch5n.server.server import Server
from tests.test_server import SETUP, join, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content

ANN_ID = 11
BOB_ID = 22
TICK_RATE = 60


class Lookup:
    """Fake Steam friends: nicknames by Steam id, counting lookups."""

    def __init__(self, **names: str) -> None:
        """Know the nicknames given as `id_<steam id>=nickname`."""
        self.names = {int(k.removeprefix("id_")): v for k, v in names.items()}
        self.calls = 0

    def __call__(self, steam_id: int) -> str | None:
        """Look one up.

        Returns:
            str | None: The nickname, `None` for none.

        """
        self.calls += 1
        return self.names.get(steam_id)


def test_nicknames_replace_names_and_refresh() -> None:
    """Players with a nickname show it; looked up again now and then."""
    lookup = Lookup(id_11="Sis")
    nicknames = Nicknames()
    nicknames.update({"Ann": ANN_ID, "Bob": BOB_ID}, lookup)
    assert nicknames.shown("Ann") == "Sis"
    assert nicknames.shown("Bob") == "Bob"
    assert nicknames.shown("Cy") == "Cy"
    calls = lookup.calls
    nicknames.update({"Ann": ANN_ID}, lookup)
    assert lookup.calls == calls
    # Someone new is looked up at once.
    nicknames.update({"Ann": ANN_ID, "Cy": 33}, lookup)
    assert lookup.calls > calls
    # A nickname removed in Steam goes after a while.
    del lookup.names[ANN_ID]
    for _ in range(REFRESH_TICKS + 1):
        nicknames.update({"Ann": ANN_ID}, lookup)
    assert nicknames.shown("Ann") == "Ann"


def chat_with(**names: str) -> ChatBox:
    """Make a chat box that knows the nicknames `names` by real name.

    Returns:
        ChatBox: The box.

    """
    box = ChatBox()
    box.nicknames.names = dict(names)
    return box


def test_chat_lines_show_nicknames_in_the_real_colour() -> None:
    """Speakers, whispers, joins, deaths and achievements use nicknames."""
    box = chat_with(Ann="Sis", Bob="Bro")
    lines = [
        ChatMessage(sender="Ann", text="hi"),
        ChatMessage(kind=ChatKind.JOIN, sender="Ann"),
        ChatMessage(
            kind=ChatKind.WHISPER, sender="Bob", target="Ann", text="x"
        ),
        ChatMessage(kind=ChatKind.DEATH, text="Ann was slain by a slime"),
        ChatMessage(kind=ChatKind.ACHIEVEMENT, text="Bob unlocked a thing"),
        ChatMessage(kind=ChatKind.SYSTEM, text="Ann is taken"),
    ]
    for message in lines:
        box.add(message, 0)
    shown = box._wrapped(1, TICK_RATE, 200)  # ruff: ignore[private-member-access]
    assert [line.text for line in shown] == [
        "<Sis> hi",
        "Sis joined the game",
        "Bro whispers to Sis: x",
        "Sis was slain by a slime",
        "Bro unlocked a thing",
        "Ann is taken",
    ]
    whisper = shown[2]
    marked = [
        whisper.text[m.start : m.start + m.length] for m in whisper.marks
    ]
    assert marked == ["Bro", "Sis"]
    assert [m.color for m in whisper.marks] == [
        player_color("Bob"),
        player_color("Ann"),
    ]
    # Without nicknames nothing changes.
    said = ChatMessage(sender="Ann", text="hi")
    assert Nicknames().message(said) is said
    assert name_marks(said)[0].length == len("Ann")


def test_the_player_list_shows_nicknames(content: Content) -> None:
    """Rows show the nickname, coloured by the real name."""
    server = Server(content, flat_world(content), SETUP, name="test")
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob], 2)
    assert alice.world is not None
    nicknames = Nicknames()
    nicknames.names["bob"] = "Bobby"
    rows = player_rows(alice.world, nicknames.shown)
    assert [row.name for row in rows] == ["alice", "Bobby"]
    assert [row.color_name for row in rows] == ["alice", "bob"]
