# Copyright (c) 2026 Schunche
"""Running a server for others: bans, whitelist, message of the day, limits."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

import pytest

from sch5n.error.exceptions import ParseError
from sch5n.game.chat import ChatKind
from sch5n.game.commands import COMMANDS, usage
from sch5n.game.config import MAX_PLAYERS
from sch5n.game.session import GameSetup
from sch5n.net.client import ClientSession, SessionState
from sch5n.net.protocol import PROTOCOL_VERSION, Hello, content_fingerprint
from sch5n.server.__main__ import main as server_main
from sch5n.server.config import ServerConfig, load_server_config
from sch5n.server.server import Server
from sch5n.world.bans import BanList, bans_path
from sch5n.world.save import delete_world, save_world, world_path
from tests.test_server import join, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content

SETUP = GameSetup(seed=1, spawn=(0, 0))
BLOCKED_COMMANDS = 2
"""Commands a guest typed in the test about who may moderate."""


@pytest.fixture
def server(content: Content) -> Server:
    """Run a server on a flat world, with `alice` as its host.

    Returns:
        Server: The server.

    """
    result = Server(content, flat_world(content), SETUP, name="test")
    result.host = "alice"
    return result


def try_join(server: Server, content: Content, name: str) -> ClientSession:
    """Connect a client in memory and let the server answer, either way.

    Returns:
        ClientSession: The session, joined or closed.

    """
    session = ClientSession(server.connect_local(), content, name)
    server.step()
    session.poll()
    return session


def said(session: ClientSession) -> list[str]:
    """List what the session was told in chat, as lines of text.

    Returns:
        list[str]: The texts, oldest first.

    """
    return [m.text for m in session.chat if m.text]


# Bans.


def test_the_host_can_ban_and_unban(server: Server, content: Content) -> None:
    """A banned player is sent away and cannot come back until unbanned."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    alice.say("/ban bob griefing")
    step(server, [alice, bob], 3)
    assert bob.state is SessionState.CLOSED
    assert bob.error == "Banned by the host: griefing"
    assert "bob was banned" in said(alice)

    again = try_join(server, content, "Bob")
    assert again.state is SessionState.CLOSED
    assert again.error == "You are banned from this server: griefing"

    alice.say("/banlist")
    alice.say("/unban BOB")
    step(server, [alice], 2)
    assert "Banned: bob (griefing)" in said(alice)
    assert "bob may join again." in said(alice)
    assert try_join(server, content, "bob").state is SessionState.PLAYING


def test_a_ban_works_for_players_who_are_not_here(
    server: Server, content: Content
) -> None:
    """The host can ban a name before its player ever joins."""
    alice = join(server, content, "alice")
    alice.say("/ban carl")
    alice.say("/ban Carl")
    step(server, [alice], 2)
    assert "carl is banned. They are not online." in said(alice)
    assert "Carl is banned already." in said(alice)
    late = try_join(server, content, "  carl ")
    assert late.error == "You are banned from this server."


def test_a_reason_for_a_player_who_is_not_here_is_explained(
    server: Server, content: Content
) -> None:
    """The text after the name is part of the name, and the host is told."""
    alice = join(server, content, "alice")
    alice.say("/ban dave griefing")
    step(server, [alice], 2)
    lines = said(alice)
    assert "dave griefing is banned. They are not online." in lines
    assert any(
        "can only be given for a player who is here" in x for x in lines
    )


def test_only_the_host_bans_and_not_themselves(
    server: Server, content: Content
) -> None:
    """Guests cannot moderate, and the host cannot ban the host."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    bob.say("/ban alice")
    bob.say("/unban alice")
    alice.say("/ban alice")
    step(server, [alice, bob], 3)
    assert said(bob).count("Only the host can do that.") == BLOCKED_COMMANDS
    assert "You cannot do that to yourself." in said(alice)
    assert not server.bans.bans
    assert alice.state is bob.state is SessionState.PLAYING


def test_kicks_can_give_a_reason(server: Server, content: Content) -> None:
    """The kicked player is told who kicked and why."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    alice.say("/kick bob being loud")
    step(server, [alice, bob], 3)
    assert bob.error == "Kicked by the host: being loud"
    assert not server.bans.bans
    assert "bob was kicked" in said(alice)
    assert try_join(server, content, "bob").state is SessionState.PLAYING


def test_bans_are_kept_next_to_the_world(
    server: Server, content: Content, tmp_path: Path
) -> None:
    """A ban survives the server stopping, and is stored beside the world."""
    world_file = world_path(tmp_path, "My world")
    server.attach_bans(bans_path(world_file))
    alice = join(server, content, "alice")
    alice.say("/ban dave")
    step(server, [alice])
    server.close()

    assert bans_path(world_file).parent == world_file.parent
    stored = json.loads(bans_path(world_file).read_text(encoding="utf-8"))
    assert stored == {"bans": [{"name": "dave", "reason": ""}]}

    later = Server(content, flat_world(content), SETUP, name="test")
    later.attach_bans(bans_path(world_file))
    assert try_join(later, content, "DAVE").state is SessionState.CLOSED
    assert later.bans.unban("dave") is not None
    assert BanList(bans_path(world_file)).bans == []


def test_a_broken_ban_file_is_ignored(tmp_path: Path) -> None:
    """Bad data in the file does not stop the server."""
    path = tmp_path / "x.bans.json"
    for text in ("not json", '{"bans": 5}', '{"bans": [{"reason": "x"}]}'):
        path.write_text(text, encoding="utf-8")
        assert BanList(path).bans == []


def test_a_broken_ban_file_is_kept_before_the_next_ban(
    tmp_path: Path,
) -> None:
    """A ban list that cannot be read is set aside, not written over."""
    path = tmp_path / "x.bans.json"
    path.write_text("[not json", encoding="utf-8")
    bans = BanList(path)
    assert bans.ban("dave")
    assert (tmp_path / "x.bans.json.bad").read_text() == "[not json"
    assert [ban.name for ban in BanList(path).bans] == ["dave"]
    # A list of another shape is kept as well.
    path.write_text('{"bans": 5}', encoding="utf-8")
    BanList(path).ban("eve")
    assert (tmp_path / "x.bans.json.bad2").read_text() == '{"bans": 5}'


def test_a_ban_list_that_cannot_be_read_is_not_rewritten(
    tmp_path: Path,
) -> None:
    """A file that is there but cannot be read now keeps its bans."""
    # A folder where the file should be: reading it is an OSError.
    path = tmp_path / "x.bans.json"
    path.mkdir()
    bans = BanList(path)
    assert bans.ban("dave")
    assert path.is_dir()


def test_an_odd_entry_costs_only_itself(tmp_path: Path) -> None:
    """The bans that can be read still hold; they are not lost with one."""
    path = tmp_path / "x.bans.json"
    path.write_text(
        json.dumps({
            "bans": [
                {"name": "dave", "reason": "rude"},
                5,
                {"name": None},
                {"name": 7},
                {"name": "  "},
                {"name": "eve", "reason": [1]},
            ]
        }),
        encoding="utf-8",
    )
    assert [(ban.name, ban.reason) for ban in BanList(path).bans] == [
        ("dave", "rude"),
        ("eve", ""),
    ]
    path.write_text("[" * 200_000, encoding="utf-8")
    assert BanList(path).bans == []


def test_deleting_a_world_deletes_its_bans(
    tmp_path: Path, content: Content
) -> None:
    """No stale ban list is left behind."""
    world_file = world_path(tmp_path, "Gone")
    save_world(world_file, "Gone", flat_world(content), {})
    BanList(bans_path(world_file)).ban("eve")
    assert bans_path(world_file).exists()
    delete_world(world_file)
    assert not bans_path(world_file).exists()


# The console of a dedicated server.


def test_the_console_moderates(server: Server, content: Content) -> None:
    """The operator can kick, ban, list and unban without being a player."""
    server.host = ""
    bob = join(server, content, "bob")
    assert server.run_console("players") == ["1/16 players: bob"]
    assert server.run_console("/kick bob calm down") == ["bob was kicked"]
    step(server, [bob])
    assert bob.error == "Kicked by the server: calm down"

    again = join(server, content, "bob")
    assert server.run_console("ban bob cheating") == ["bob was banned"]
    assert server.run_console("say hello all") == ["hello all"]
    step(server, [again], 2)
    assert again.error == "Banned by the server: cheating"
    assert server.run_console("banlist") == ["Banned: bob (cheating)"]
    assert server.run_console("unban nobody") == ["nobody is not banned."]
    assert server.run_console("unban Bob") == ["bob may join again."]
    assert server.run_console("banlist") == ["Nobody is banned."]
    assert server.run_console("kick") == [
        f"Name a player first. Use {usage("kick")}."
    ]
    assert server.run_console("kick ghost") == ["Nobody is called 'ghost'."]
    assert server.run_console("dance")[0] == "Unknown command 'dance'."
    assert server.run_console("say") == ["Use say <text>."]
    commands = server.run_console("help")
    assert commands[0].startswith("Commands (")
    assert "  kick <player> [reason]" in commands
    assert "  say <text>" in commands
    assert "help" in server.run_console("dance")[1]
    assert server.run_console("   ") == []


def test_the_console_can_speak_and_cannot_ban_the_host(
    server: Server, content: Content
) -> None:
    """`say` reaches the players; the host stays unbannable."""
    alice = join(server, content, "alice")
    server.run_console("say Restarting soon")
    assert server.run_console("ban alice") == ["That is the host."]
    step(server, [alice])
    assert "Restarting soon" in said(alice)
    assert not server.bans.bans


def test_moderation_commands_are_listed() -> None:
    """Chat completion knows the new commands."""
    for command in ("ban", "unban", "banlist"):
        assert command in COMMANDS
    assert usage("ban") == "/ban <player> [reason]"


# Who may join.


def test_a_whitelist_lets_only_its_names_in(
    server: Server, content: Content
) -> None:
    """Names are matched ignoring case and extra spaces."""
    server.host = ""
    server.set_whitelist(["Alice", " bob  smith "])
    assert try_join(server, content, "alice").state is SessionState.PLAYING
    assert try_join(server, content, "Bob Smith").state is SessionState.PLAYING
    refused = try_join(server, content, "mallory")
    assert (
        refused.error == "You are not on this server's whitelist."
        " Ask the host to add your name."
    )
    server.set_whitelist([])
    assert try_join(server, content, "mallory").state is SessionState.PLAYING


def test_a_ban_beats_the_whitelist(server: Server, content: Content) -> None:
    """A whitelisted name that is banned stays out."""
    server.host = ""
    server.set_whitelist(["alice"])
    server.bans.ban("alice", "oops")
    assert try_join(server, content, "alice").error == (
        "You are banned from this server: oops"
    )


def test_the_host_is_never_refused(server: Server, content: Content) -> None:
    """Even a ban or a whitelist cannot lock the host out of their world."""
    server.bans.ban("alice")
    server.set_whitelist(["someone else"])
    assert try_join(server, content, "alice").state is SessionState.PLAYING


def test_a_full_server_says_so_and_players_are_counted(
    server: Server, content: Content
) -> None:
    """The limit applies to everyone, and frees up when players leave."""
    server.max_players = 2
    first = join(server, content, "alice")
    join(server, content, "bob")
    assert (
        try_join(server, content, "carl").error
        == "The server is full. Try again later."
    )
    first.close()
    server.step()
    assert try_join(server, content, "carl").state is SessionState.PLAYING


def test_name_taken_is_explained(server: Server, content: Content) -> None:
    """A second player with a name in use is renamed, and told so."""
    join(server, content, "sam")
    second = join(server, content, "sam")
    step(server, [second])
    assert "'sam' is taken, so you are called sam 2." in said(second)


def test_names_differing_in_case_are_taken(
    server: Server, content: Content
) -> None:
    """A kick of `sam` must not hit `Sam`, so the second one is renamed."""
    join(server, content, "Sam")
    second = join(server, content, "sam")
    step(server, [second])
    assert "'sam' is taken, so you are called sam 2." in said(second)
    assert [c.name for c in server.clients] == ["Sam", "sam 2"]


def test_another_version_is_explained(
    server: Server, content: Content
) -> None:
    """The refusal tells the player to use the same version."""
    connection = server.connect_local()
    connection.send(
        Hello(
            protocol=PROTOCOL_VERSION - 1,
            content=content_fingerprint(content),
            name="old",
        )
    )
    server.step()
    reasons = [m.reason for m in connection.receive() if m.type == "reject"]
    assert len(reasons) == 1
    assert "newer version" in reasons[0]
    assert "Update your game" in reasons[0]
    assert f"yours is {PROTOCOL_VERSION - 1}" in reasons[0]


# Message of the day.


def test_the_message_of_the_day_greets_each_player(
    server: Server, content: Content
) -> None:
    """Each joiner sees the lines once, after the history, not recorded."""
    server.motd = "Welcome!\nBe kind. "
    first = join(server, content, "alice")
    second = join(server, content, "bob")
    step(server, [first, second])
    for session in (first, second):
        lines = said(session)
        assert lines.count("Welcome!") == 1
        assert lines[-2:] == ["Welcome!", "Be kind."]
    assert all(
        m.kind is ChatKind.SYSTEM for m in second.chat if m.text == "Welcome!"
    )
    assert "Welcome!" not in [m.text for m in server.chat_log]


def test_no_message_of_the_day_by_default(
    server: Server, content: Content
) -> None:
    """Nothing is added when none is set."""
    session = join(server, content, "alice")
    step(server, [session])
    assert not [m for m in session.chat if m.kind is ChatKind.SYSTEM]


def test_the_log_shows_who_joined_and_what_commands_they_ran(
    server: Server, content: Content, caplog: pytest.LogCaptureFixture
) -> None:
    """The operator can tell who is online and who ran a command."""
    with caplog.at_level(logging.INFO, logger="sch5n"):
        bob = join(server, content, "bob")
        bob.say("/kick alice")
        step(server, [bob])
    assert "bob joined from" in caplog.text
    assert "(1/16 online)" in caplog.text
    assert "bob used /kick alice" in caplog.text
    server.bans.ban("carol", "")
    with caplog.at_level(logging.INFO, logger="sch5n"):
        try_join(server, content, "carol")
    assert "Rejected carol (" in caplog.text


# The options file and command line.


def test_the_options_file_is_read(tmp_path: Path) -> None:
    """Valid options are used, a missing file means defaults."""
    assert load_server_config(tmp_path / "none.json") == ServerConfig()
    path = tmp_path / "server.json"
    path.write_text(
        json.dumps({"max_players": 3, "motd": "Hi", "whitelist": ["a"]}),
        encoding="utf-8",
    )
    options = load_server_config(path)
    assert (options.max_players, options.motd, options.whitelist) == (
        3,
        "Hi",
        ["a"],
    )
    assert ServerConfig().max_players == MAX_PLAYERS


@pytest.mark.parametrize(
    "text",
    ["{", '{"max_players": 0}', '{"max_players": 99}', '{"maxplayers": 4}'],
)
def test_bad_options_are_refused_with_the_file_name(
    tmp_path: Path, text: str
) -> None:
    """A typo is an error, not silently ignored."""
    path = tmp_path / "server.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ParseError, match=r"server\.json"):
        load_server_config(path)


def test_bad_options_name_the_key_not_pydantic(tmp_path: Path) -> None:
    """The operator reads the key and the problem, not a link to a manual."""
    path = tmp_path / "server.json"
    path.write_text('{"maxplayers": 4, "max_players": 0}', encoding="utf-8")
    with pytest.raises(ParseError) as caught:
        load_server_config(path)
    text = str(caught.value)
    assert "maxplayers: not an option (the options are max_players, " in text
    assert "max_players: Input should be greater than or equal to 1" in text
    assert "errors.pydantic.dev" not in text
    assert "remove the file to use the defaults" in text


def test_the_dedicated_server_uses_the_options(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`server.json` sets the limits; the command line wins over it."""
    monkeypatch.setattr("sch5n.server.__main__.init_logging", lambda: None)
    (tmp_path / "server.json").write_text(
        json.dumps({"max_players": 5, "motd": "Hi", "whitelist": ["a", "b"]}),
        encoding="utf-8",
    )
    arguments = [
        "--host",
        "127.0.0.1",
        "--port",
        "0",
        "--no-lan",
        "--ticks",
        "1",
        "--name",
        "Options world",
        "--worlds-dir",
        str(tmp_path),
    ]
    with caplog.at_level(logging.INFO, logger="sch5n"):
        server_main(arguments)
    assert "Up to 5 players, whitelist of 2, with a message of the day" in (
        caplog.text
    )
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="sch5n"):
        server_main([*arguments, "--max-players", "2", "--whitelist", "x"])
    assert "Up to 2 players, whitelist of 1" in caplog.text


def test_broken_options_stop_the_dedicated_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The operator is told, and no world is started."""
    monkeypatch.setattr("sch5n.server.__main__.init_logging", lambda: None)
    (tmp_path / "server.json").write_text("{", encoding="utf-8")
    with pytest.raises(SystemExit) as stopped:
        server_main([
            "--port",
            "0",
            "--no-lan",
            "--ticks",
            "1",
            "--worlds-dir",
            str(tmp_path),
        ])
    assert stopped.value.code == 1
    assert not list(tmp_path.glob("*.world.json"))
