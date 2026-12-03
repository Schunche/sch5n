# Copyright (c) 2026 Schunche
"""Chat history saved in a file next to the world."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from sch5n.game.chat import ChatKind
from sch5n.net.client import ClientSession
from sch5n.net.protocol import ChatSend
from sch5n.server.server import Server
from sch5n.world.chatlog import append_line, chat_log_path, read_recent
from tests.test_session import flat_world

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

    from sch5n.game.content import Content


def test_lines_round_trip(tmp_path: Path) -> None:
    """Appended lines come back oldest first, cleaned of tabs."""
    path = tmp_path / "w.chat.log"
    append_line(path, "chat", "alice", "hi\tthere")
    append_line(path, "system", "", "bed set")
    rows = read_recent(path, 10)
    assert [row[1:] for row in rows] == [
        ("chat", "alice", "hi there"),
        ("system", "", "bed set"),
    ]
    assert len(read_recent(path, 1)) == 1
    assert read_recent(tmp_path / "none.log", 5) == []


def _talk(server: Server, content: Content) -> None:
    session = ClientSession(server.connect_local(), content, "alice")
    server.step()
    session.poll()
    session.connection.send(ChatSend(text="hello"))
    session.connection.send(ChatSend(text="/help"))
    for _ in range(3):
        server.step()
        session.poll()


def test_chat_is_logged_when_saved_and_restored(
    content: Content, tmp_path: Path
) -> None:
    """Chat, commands and announcements reach the log on saving, and come back.

    What a command told only its sender (here the `/help` text) does not.
    """
    world = tmp_path / "w.world.json"
    path = chat_log_path(world)
    server = Server(content, flat_world(content), name="t")
    server.attach_chat_log(path, world)
    _talk(server, content)
    server.say("The sun rises.")
    assert not path.exists()  # nothing is written before the world is saved
    server.save(world)
    rows = read_recent(path, 50)
    assert {"join", "chat", "command", "system"} <= {row[1] for row in rows}
    assert [row[3] for row in rows if row[1] == "system"] == ["The sun rises."]

    again = Server(content, flat_world(content), name="t")
    again.attach_chat_log(path, world)
    texts = [(m.kind, m.text) for m in again.chat_log]
    assert (ChatKind.CHAT, "hello") in texts
    assert any("used /help" in text for _kind, text in texts)
    assert [t for k, t in texts if k is ChatKind.SYSTEM][
        -1
    ] == "The sun rises."


def test_a_private_reply_is_not_kept_in_the_log(
    content: Content, tmp_path: Path
) -> None:
    """`/pos` answers one player; the log shown to joiners must not."""
    world = tmp_path / "w.world.json"
    path = chat_log_path(world)
    server = Server(content, flat_world(content), name="t")
    server.attach_chat_log(path, world)
    session = ClientSession(server.connect_local(), content, "alice")
    server.step()
    session.poll()
    session.connection.send(ChatSend(text="/pos"))
    for _ in range(3):
        server.step()
        session.poll()
    assert any("You are at" in m.text for m in session.chat)
    server.save(world)
    assert "You are at" not in path.read_text(encoding="utf-8")


def test_an_unsaved_world_leaves_no_log_and_stale_logs_go(
    content: Content, tmp_path: Path
) -> None:
    """A log without its world file is dropped, not shown in a new world."""
    world = tmp_path / "w.world.json"
    path = chat_log_path(world)
    append_line(path, "chat", "old", "from a world nobody saved")
    server = Server(content, flat_world(content), name="t")
    server.attach_chat_log(path, world)
    assert not path.exists()
    assert not server.chat_log
    _talk(server, content)
    assert not path.exists()


def test_tips_are_never_kept_in_the_log(
    content: Content, tmp_path: Path
) -> None:
    """A tip belongs to one player's game: not written, not read back."""
    world = tmp_path / "w.world.json"
    path = chat_log_path(world)
    server = Server(content, flat_world(content), name="t")
    server.attach_chat_log(path, world)
    server._record(ChatKind.TIP.value, "", "Eat something.")  # ruff: ignore[private-member-access]
    _talk(server, content)
    server.save(world)
    assert ChatKind.TIP.value not in {row[1] for row in read_recent(path, 50)}

    append_line(path, ChatKind.TIP.value, "", "Eat something.")
    again = Server(content, flat_world(content), name="t")
    again.attach_chat_log(path, world)
    assert again.chat_log
    assert all(m.kind is not ChatKind.TIP for m in again.chat_log)


def test_a_whisper_is_not_kept_in_the_log(
    content: Content, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The log is shown to whoever joins, so private text stays out of it."""
    world = tmp_path / "w.world.json"
    path = chat_log_path(world)
    server = Server(content, flat_world(content), name="t")
    server.attach_chat_log(path, world)
    alice = ClientSession(server.connect_local(), content, "alice")
    bob = ClientSession(server.connect_local(), content, "bob")
    for _ in range(3):
        server.step()
        alice.poll()
        bob.poll()
    alice.connection.send(ChatSend(text="/w bob the code is 1234"))
    with caplog.at_level(logging.INFO, logger="sch5n"):
        for _ in range(3):
            server.step()
            alice.poll()
            bob.poll()
    assert "alice whispered to bob" in caplog.text
    assert "1234" not in caplog.text
    assert any(m.kind is ChatKind.WHISPER for m in bob.chat)
    server.save(world)
    assert "1234" not in path.read_text(encoding="utf-8")
    again = Server(content, flat_world(content), name="t")
    again.attach_chat_log(path, world)
    assert not any("1234" in m.text for m in again.chat_log)
