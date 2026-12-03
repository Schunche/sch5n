# Copyright (c) 2026 Schunche
"""Joining and leaving games: the list of games, connecting, and errors."""

from __future__ import annotations

import errno
import logging
import os
import socket
import time
from typing import TYPE_CHECKING, override

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.app import App, Options
from sch5n.client.scenes import multiplayer
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.scenes.multiplayer import (
    MultiplayerScene,
    game_note,
    refusal,
)
from sch5n.client.scenes.play import PlayScene
from sch5n.client.scenes.settings import SettingsScene
from sch5n.client.window import (
    CharEvent,
    KeyEvent,
    MouseButtonEvent,
    WindowError,
)
from sch5n.client.world_view import load_start_map
from sch5n.game.config import (
    MAX_RECENT_SERVERS,
    RecentServer,
    remember_server,
)
from sch5n.i18n import set_language
from sch5n.net import client as net_client
from sch5n.net import discovery
from sch5n.net.client import ClientSession, Dialer
from sch5n.net.connection import frame
from sch5n.net.discovery import Announcer, Browser, LanGame, lan_addresses
from sch5n.net.notices import (
    describe_connect_error,
    describe_end,
    describe_timeout,
)
from sch5n.net.protocol import PROTOCOL_VERSION, Goodbye, encode
from sch5n.server.server import Server
from tests.test_server import join
from tests.test_session import flat_world

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from sch5n.game.content import Content

TIMEOUT = 10.0
"""Seconds a network step of a test may take."""
PORT = 40000 + os.getpid() % 10000 * 2
"""Port announced in the discovery tests. It differs between test processes,
so games announced by another run on the same network are not mistaken for
this one's."""
SHORT_TIMEOUT = 1
"""Seconds the join screen waits in the tests about giving up."""
WARMUP_TICKS = 3
ANNOUNCED_MAX = 4


# What the player is told.


def test_connection_errors_are_readable() -> None:
    """Each way a connection fails has its own sentence."""
    refused = describe_connect_error(ConnectionRefusedError(), "pc", 25565)
    assert refused.startswith("Nobody is hosting at pc:25565")
    assert "did not answer" in describe_connect_error(TimeoutError(), "pc", 1)
    assert "Could not find nowhere" in describe_connect_error(
        socket.gaierror(socket.EAI_NONAME, "unknown"), "nowhere", 1
    )
    unreachable = OSError(errno.ENETUNREACH, "Network is unreachable")
    assert "Could not reach pc" in describe_connect_error(unreachable, "pc", 1)
    other = OSError(errno.EPERM, "Operation not permitted")
    assert describe_connect_error(other, "pc", 7).endswith(
        "pc:7: Operation not permitted"
    )


def test_endings_are_readable() -> None:
    """Technical reasons become sentences; the server's own words stay."""
    assert describe_end("Disconnected", joined=True) == (
        "Lost connection to the server."
    )
    assert "before you could join" in describe_end(
        "Disconnected", joined=False
    )
    assert describe_end("Connection lost: Broken pipe", joined=True) == (
        "Lost connection to the server (Broken pipe)."
    )
    assert describe_end("Connection lost: Reset", joined=False) == (
        "Lost connection to the server while joining (Reset)."
    )
    assert describe_end("The server closed", joined=True) == (
        "The server was shut down."
    )
    assert describe_end("Kicked by the host", joined=True) == (
        "You were kicked by the host."
    )
    assert describe_end("Banned by the server: x", joined=True) == (
        "You were banned by the server: x"
    )
    assert describe_end(
        "The server is full. Try again later.", joined=False
    ) == ("The server is full. Try again later.")
    assert describe_end("The host left the game", joined=True) == (
        "The host left the game."
    )


def test_a_server_error_is_not_left_as_two_bare_words() -> None:
    """A player the server dropped after its own bug is told what to do."""
    text = describe_end("Server error", joined=True)
    assert "dropped you" in text
    assert "Join again" in text


def test_dropped_for_flooding_or_silence_says_what_to_do() -> None:
    """Two reasons a good client can meet are sentences, not bare phrases."""
    flood = describe_end("Too many messages", joined=True)
    assert flood.startswith("The server dropped you")
    assert "tell the host" in flood
    silent = describe_end("Connection timed out", joined=True)
    assert "Check your network" in silent


def test_a_session_that_ends_is_logged_with_why(
    app: App, host: Server, caplog: pytest.LogCaptureFixture
) -> None:
    """Whatever sent a player back to the menu is in the log."""
    game = guest_in(app, host)
    host.step()
    game.tick()
    with caplog.at_level(logging.INFO, logger="sch5n"):
        host.close()
        menu_notice(app, game, host)
    assert "The session ended: The server closed" in caplog.text


def test_closing_the_server_is_logged_with_its_reason(
    host: Server, caplog: pytest.LogCaptureFixture
) -> None:
    """A game that ends on the server's word leaves a line saying so."""
    with caplog.at_level(logging.INFO, logger="sch5n"):
        host.close("The host left the game")
    assert "Closing the server (The host left the game)" in caplog.text


def test_timeouts_say_where_it_stopped() -> None:
    """Not answering and not letting in are told apart."""
    assert describe_timeout("pc", 10, connected=False) == (
        "pc did not answer within 10 seconds."
    )
    assert "accepted the connection" in describe_timeout(
        "pc", 10, connected=True
    )
    assert describe_timeout("pc", 1, connected=False) == (
        "pc did not answer within 1 second."
    )


# The list of games.


def test_games_say_how_full_and_how_old_they_are() -> None:
    """Notes and refusals follow the announcement."""
    open_game = LanGame("A", "h", 1, players=3, max_players=8)
    assert (game_note(open_game), refusal(open_game)) == ("3/8", "")
    full = LanGame("B", "h", 1, players=8, max_players=8)
    assert game_note(full) == "Full"
    assert refusal(full) == "B is full (8/8)."
    unknown = LanGame("C", "h", 1, players=2)
    assert game_note(unknown) == "2 playing"
    old = LanGame("D", "h", 1, protocol=PROTOCOL_VERSION - 1, version="0.0.1")
    assert not old.compatible
    assert game_note(old) == "Needs v0.0.1"
    assert "Everyone needs the same version" in refusal(old)
    # The host is behind: they update, not the player.
    assert refusal(old).endswith("Ask the host to update.")
    newer = LanGame("F", "h", 1, protocol=PROTOCOL_VERSION + 1, version="9.9")
    assert refusal(newer).endswith("Update your game to join.")
    nameless = LanGame("E", "h", 1, protocol=0)
    assert game_note(nameless) == "Other version"
    assert "another version" in refusal(nameless)


def test_recent_servers_are_newest_first_without_repeats() -> None:
    """The list is short and the latest join moves to the top."""
    recent: list[RecentServer] = []
    for index in range(MAX_RECENT_SERVERS + 2):
        recent = remember_server(recent, f"host{index}:1", f"World {index}")
    assert len(recent) == MAX_RECENT_SERVERS
    assert recent[0].address == f"host{MAX_RECENT_SERVERS + 1}:1"
    again = remember_server(recent, recent[2].address, "Renamed")
    assert again[0] == RecentServer(address=recent[2].address, name="Renamed")
    assert len(again) == MAX_RECENT_SERVERS
    assert len({entry.address for entry in again}) == MAX_RECENT_SERVERS


def test_a_restarted_server_replaces_its_old_port() -> None:
    """The same world on the same host under a new port is listed once."""
    recent = [
        RecentServer(address="192.168.0.4:5000", name="Pond"),
        RecentServer(address="192.168.0.4:5001", name="Other"),
        RecentServer(address="192.168.0.9:5002", name="Pond"),
        RecentServer(address="[::1]:5003", name="Pond"),
    ]
    recent = remember_server(recent, "192.168.0.4:6000", "Pond")
    assert [entry.address for entry in recent] == [
        "192.168.0.4:6000",
        "192.168.0.4:5001",
        "192.168.0.9:5002",
        "[::1]:5003",
    ]
    unnamed = remember_server(recent, "192.168.0.4:7000", "")
    assert len(unnamed) == len(recent) + 1


def test_lan_addresses_without_psutil(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without psutil (Android), ifaddr finds the same addresses."""
    with_psutil = lan_addresses()
    monkeypatch.setattr(discovery, "HAS_PSUTIL", False)
    assert sorted(lan_addresses()) == sorted(with_psutil)


def test_announcements_carry_players_and_version() -> None:
    """Browsers see the world, the player count and the version, live."""
    if not lan_addresses():
        pytest.skip("This computer is on no network")
    announcer = Announcer("Counted world", PORT, 1, ANNOUNCED_MAX)
    browser = Browser()

    def found(players: int) -> LanGame | None:
        return next(
            (
                g
                for g in browser.games
                if g.port == PORT and g.players == players
            ),
            None,
        )

    try:
        deadline = time.monotonic() + 3 * TIMEOUT
        while found(1) is None:
            assert time.monotonic() < deadline, "not found"
            time.sleep(0.1)
        game = found(1)
        assert game is not None
        assert game.name == "Counted world"
        assert game.max_players == ANNOUNCED_MAX
        assert game.compatible
        assert game.version

        announcer.update(3, ANNOUNCED_MAX)
        while found(3) is None:
            assert time.monotonic() < deadline, "player count not updated"
            time.sleep(0.1)
    finally:
        announcer.close()
        browser.close()


def test_other_versions_are_listed_but_marked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A game on another protocol is not hidden, it is marked."""
    if not lan_addresses():
        pytest.skip("This computer is on no network")
    other = PROTOCOL_VERSION + 5
    with monkeypatch.context() as patched:
        patched.setattr(discovery, "PROTOCOL_VERSION", other)
        announcer = Announcer("Other build", PORT + 1)
        browser = Browser()
        try:
            deadline = time.monotonic() + 3 * TIMEOUT
            while not any(g.port == PORT + 1 for g in browser.games):
                assert time.monotonic() < deadline, "not found"
                time.sleep(0.1)
            game = next(g for g in browser.games if g.port == PORT + 1)
            assert game.protocol == other
        finally:
            announcer.close()
            browser.close()
    assert not game.compatible


def test_a_server_keeps_its_announcement_current(content: Content) -> None:
    """Players joining and leaving show up in the announced count."""
    if not lan_addresses():
        pytest.skip("This computer is on no network")
    server = Server(content, flat_world(content), name="Live count")
    server.max_players = ANNOUNCED_MAX
    port = server.listen("", 0)
    browser = Browser()

    def players() -> int | None:
        return next((g.players for g in browser.games if g.port == port), None)

    def wait_for(count: int) -> None:
        deadline = time.monotonic() + 3 * TIMEOUT
        while players() != count:
            assert time.monotonic() < deadline, f"count stays {players()}"
            server.step()
            time.sleep(0.05)

    try:
        wait_for(0)
        guest = join(server, content, "guest")
        wait_for(1)
        guest.close()
        wait_for(0)
        assert next(
            g for g in browser.games if g.port == port
        ).max_players == (ANNOUNCED_MAX)
    finally:
        browser.close()
        server.close()


# The screen. These need a window.


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window with its own settings file.

    Yields:
        App: The application.

    """
    user = tmp_path_factory.mktemp("user")
    try:
        application = App(
            Options(
                hidden=True,
                seed=0,
                settings_file=user / "settings.json",
                worlds_dir=user / "worlds",
            )
        )
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


@pytest.fixture
def host(app: App) -> Iterator[Server]:
    """Run a server on this computer that the screen can join.

    Yields:
        Server: The listening server, named `Hosted`.

    """
    server = Server(app.content, load_start_map(app), name="Hosted")
    server.host = "Host"
    server.listen("127.0.0.1", 0, announce=False)
    yield server
    server.close()


@pytest.fixture
def screen(app: App) -> Iterator[MultiplayerScene]:
    """Show the multiplayer screen, with no games on the network.

    Yields:
        MultiplayerScene: The screen.

    """
    app.update_settings(recent_servers=[], player_name="Guest")
    scene = MultiplayerScene(app, back=MainMenu(app))
    scene.name.text = "Guest"
    app.switch(scene)
    """Staying the pending scene means the screen did not leave."""
    yield scene
    scene.on_exit()


def click(pos: tuple[float, float]) -> MouseButtonEvent:
    """Create a left click.

    Returns:
        MouseButtonEvent: The event.

    """
    return MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, pos)


def type_address(screen: MultiplayerScene, address: str) -> None:
    """Type an address into the screen and press Enter."""
    screen.address.text = ""
    for char in address:
        screen.on_event(CharEvent(char))
    screen.on_event(KeyEvent(keys.KEY_ENTER, keys.PRESS, 0))


def run_until(screen: MultiplayerScene, server: Server | None) -> None:
    """Tick the screen, and the server, until joining ends."""
    deadline = time.monotonic() + TIMEOUT
    while screen.joining:
        assert time.monotonic() < deadline, screen.message
        if server is not None:
            server.step()
        screen.tick()
        time.sleep(0.002)


class Stalled(Dialer):
    """A connection attempt that never finishes."""

    @property
    @override
    def error(self) -> str | None:
        """Never fails."""
        return None

    @override
    def take(self) -> None:
        """Never connects."""


def closed_port() -> int:
    """Find a port nobody listens on.

    Returns:
        int: The port.

    """
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_games_are_listed_with_their_state(
    app: App, screen: MultiplayerScene
) -> None:
    """Rows show the world, players and version; unusable rows only explain."""
    screen.games = [
        LanGame("Open", "10.0.0.1", 1, players=1, max_players=4),
        LanGame("Full", "10.0.0.2", 1, players=4, max_players=4),
        LanGame("Old", "10.0.0.3", 1, protocol=0),
    ]
    screen.layout()
    assert [(r.label, r.note, r.usable) for r in screen.game_rows] == [
        ("Open", "1/4", True),
        ("Full", "Full", False),
        ("Old", "Other version", False),
    ]
    # Two worlds of one name are told apart by where they are.
    screen.games = [
        LanGame("Home", "10.0.0.1", 1, players=1, max_players=4),
        LanGame("home", "10.0.0.2", 1, players=1, max_players=4),
        LanGame("Other", "10.0.0.3", 1, players=1, max_players=4),
    ]
    screen.layout()
    assert [r.label for r in screen.game_rows] == [
        "Home (10.0.0.1:1)",
        "home (10.0.0.2:1)",
        "Other",
    ]
    screen.games = [
        LanGame("Open", "10.0.0.1", 1, players=1, max_players=4),
        LanGame("Full", "10.0.0.2", 1, players=4, max_players=4),
        LanGame("Old", "10.0.0.3", 1, protocol=0),
    ]
    screen.layout()
    screen.on_event(click(screen.game_rows[1].button.rect.center))
    assert not screen.joining
    assert screen.message == "Full is full (4/4)."
    screen.on_event(click(screen.game_rows[2].button.rect.center))
    assert not screen.joining
    assert "Everyone needs the same version" in screen.message
    assert app.pending_scene is screen


def test_joining_shows_where_to_and_can_be_cancelled(
    app: App, screen: MultiplayerScene
) -> None:
    """The screen names the server it connects to; Cancel stops it."""
    screen.games = [LanGame("Open", "127.0.0.1", closed_port(), 1, 4)]
    screen.layout()
    screen.on_event(click(screen.game_rows[0].button.rect.center))
    assert screen.joining
    assert screen.target.startswith("Open (127.0.0.1:")
    assert [b.id for b in screen.buttons] == ["cancel"]
    screen.render()
    app.batch.flush()
    cancel = screen.buttons[0]
    screen.on_event(click(cancel.rect.center))
    assert not screen.joining
    assert not screen.message
    assert [b.id for b in screen.buttons] == ["join", "back"]


def test_escape_cancels_joining(screen: MultiplayerScene) -> None:
    """Escape stops joining instead of leaving the screen."""
    type_address(screen, f"127.0.0.1:{closed_port()}")
    assert screen.joining
    screen.on_event(KeyEvent(keys.KEY_ESCAPE, keys.PRESS, 0))
    assert not screen.joining
    assert screen.app.pending_scene is screen


def test_nobody_hosting_is_explained(screen: MultiplayerScene) -> None:
    """A refused connection says so, with the address."""
    port = closed_port()
    type_address(screen, f"127.0.0.1:{port}")
    run_until(screen, None)
    assert screen.message.startswith(f"Nobody is hosting at 127.0.0.1:{port}")
    assert not screen.joining


def test_an_unknown_host_is_explained(screen: MultiplayerScene) -> None:
    """A name that does not exist says so."""
    type_address(screen, "no-such-host.invalid")
    run_until(screen, None)
    assert screen.message.startswith("Could not find no-such-host.invalid")


def test_changing_a_field_clears_the_message_of_the_last_try(
    screen: MultiplayerScene,
) -> None:
    """The old refusal does not stay up beside an address being retyped."""
    screen.message = "Nobody is hosting at 127.0.0.1:1"
    screen.on_event(KeyEvent(keys.KEY_LEFT, keys.PRESS, 0))
    assert screen.message
    screen.on_event(CharEvent("1"))
    assert not screen.message
    screen.message = "again"
    screen.on_event(KeyEvent(keys.KEY_BACKSPACE, keys.PRESS, 0))
    assert not screen.message


def test_a_silent_server_times_out(
    screen: MultiplayerScene, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A server that takes the connection and says nothing is given up on."""
    monkeypatch.setattr(multiplayer, "JOIN_TIMEOUT_SECONDS", SHORT_TIMEOUT)
    with socket.socket() as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen()
        type_address(screen, f"127.0.0.1:{silent.getsockname()[1]}")
        run_until(screen, None)
    assert "accepted the connection but did not let you in" in screen.message
    assert f"within {SHORT_TIMEOUT} seconds" in screen.message


def test_no_answer_at_all_times_out(
    screen: MultiplayerScene, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A connection that never completes is given up on too."""
    monkeypatch.setattr(multiplayer, "JOIN_TIMEOUT_SECONDS", SHORT_TIMEOUT)
    screen.target = "pc:1"
    screen.dialer = Stalled("127.0.0.1", closed_port())
    screen.layout()
    run_until(screen, None)
    assert (
        screen.message
        == f"pc:1 did not answer within {SHORT_TIMEOUT} seconds."
    )


def ban_guest(server: Server) -> None:
    """Ban the player the screen joins as."""
    server.bans.ban("Guest", "rude")


def whitelist_others(server: Server) -> None:
    """Let only somebody else in."""
    server.set_whitelist(["someone"])


def fill_up(server: Server) -> None:
    """Leave no room."""
    server.max_players = 0


@pytest.mark.parametrize(
    ("prepare", "expected"),
    [
        (ban_guest, "You are banned from this server: rude"),
        (
            whitelist_others,
            (
                "You are not on this server's whitelist."
                " Ask the host to add your name."
            ),
        ),
        (fill_up, "The server is full. Try again later."),
    ],
)
def test_refusals_are_shown(
    screen: MultiplayerScene,
    host: Server,
    prepare: Callable[[Server], None],
    expected: str,
) -> None:
    """Whatever the server says about not letting the player in is shown."""
    prepare(host)
    type_address(screen, f"127.0.0.1:{host.port}")
    run_until(screen, host)
    assert screen.message == expected
    assert screen.app.pending_scene is screen


LOST_RESET = (
    "Lost connection to the server while joining (Connection reset by peer)."
)


def assert_back_to_browsing(screen: MultiplayerScene) -> None:
    """Check the screen is usable again after a failed attempt."""
    assert not screen.joining
    assert screen.dialer is None
    assert screen.session is None
    assert screen.app.pending_scene is screen
    assert [b.id for b in screen.buttons] == ["join", "back"]
    assert screen.address.text
    assert screen.message
    # The message and the lists draw, and Back still leaves.
    screen.render()
    screen.app.batch.flush()
    screen.on_event(KeyEvent(keys.KEY_ESCAPE, keys.PRESS, 0))
    assert screen.app.pending_scene is screen.back
    screen.app.switch(screen)


def test_another_version_is_refused_in_words(
    screen: MultiplayerScene,
    host: Server,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A server of another network version says so; the screen stays usable."""
    monkeypatch.setattr(net_client, "PROTOCOL_VERSION", PROTOCOL_VERSION + 1)
    type_address(screen, f"127.0.0.1:{host.port}")
    run_until(screen, host)
    assert screen.message == (
        f"This server runs an older version of the game (network version"
        f" {PROTOCOL_VERSION}, yours is {PROTOCOL_VERSION + 1}). Ask the"
        " host to update, or use the same version."
    )
    assert_back_to_browsing(screen)
    # Nothing was remembered, and the next attempt can work.
    assert not screen.app.settings.recent_servers
    monkeypatch.undo()
    type_address(screen, f"127.0.0.1:{host.port}")
    run_until(screen, host)
    assert isinstance(screen.app.pending_scene, PlayScene)
    screen.app.pending_scene.leave()


def test_other_blocks_are_refused_in_words(
    screen: MultiplayerScene,
    host: Server,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A server with other blocks or items than the player has says so."""
    monkeypatch.setattr(net_client, "content_fingerprint", lambda _: "other")
    type_address(screen, f"127.0.0.1:{host.port}")
    run_until(screen, host)
    assert screen.message == (
        "The server has different blocks or items than you. "
        "Everyone needs the same game data."
    )
    assert_back_to_browsing(screen)


def test_a_peer_that_is_no_game_server_is_explained(
    screen: MultiplayerScene,
) -> None:
    """Something else listening, like a web server, is not a bare reason."""
    with socket.socket() as web:
        web.bind(("127.0.0.1", 0))
        web.listen()
        port = web.getsockname()[1]
        type_address(screen, f"127.0.0.1:{port}")
        peer, _ = web.accept()
        with peer:
            peer.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")
            run_until(screen, None)
    assert "may not be a game server" in screen.message
    assert "Message too large" not in screen.message
    assert_back_to_browsing(screen)


def test_a_peer_that_hangs_up_is_explained(screen: MultiplayerScene) -> None:
    """A server that takes the connection and closes it is told in words."""
    with socket.socket() as hangs_up:
        hangs_up.bind(("127.0.0.1", 0))
        hangs_up.listen()
        type_address(screen, f"127.0.0.1:{hangs_up.getsockname()[1]}")
        peer, _ = hangs_up.accept()
        peer.close()
        run_until(screen, None)
    assert screen.message in {
        "The server hung up before you could join.",
        LOST_RESET,
    }
    assert_back_to_browsing(screen)


@pytest.mark.parametrize(
    "reason", ["Kicked by the host", "Banned by the server: rude"]
)
def test_a_ban_or_kick_while_joining_is_told(
    screen: MultiplayerScene, reason: str
) -> None:
    """A goodbye at the door, with or without a reason, reads as a sentence."""
    with socket.socket() as door:
        door.bind(("127.0.0.1", 0))
        door.listen()
        type_address(screen, f"127.0.0.1:{door.getsockname()[1]}")
        peer, _ = door.accept()
        with peer:
            peer.sendall(frame(encode(Goodbye(reason=reason))))
            run_until(screen, None)
    assert screen.message.startswith("You were ")
    assert reason.split(" by ", maxsplit=1)[0].lower() in screen.message
    assert_back_to_browsing(screen)


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        ("Kicked by the host: griefing", "A házigazda kirúgott: griefing"),
        ("Kicked by the server", "A szerver kirúgott."),
        ("Banned by the host", "A házigazda kitiltott."),
        ("Banned by the server: rude", "A szerver kitiltott: rude"),
        ("The server closed", "A szervert leállították."),
    ],
)
def test_kicks_and_bans_read_in_hungarian(reason: str, expected: str) -> None:
    """Who sent the player away, and why, is told in the language in use."""
    set_language("hu")
    assert describe_end(reason, joined=True) == expected


def test_connection_reasons_are_told_in_hungarian() -> None:
    """The technical reasons of a lost connection and the failed ones."""
    set_language("hu")
    for reason in (
        "Message too large",
        "Too slow to keep up",
        "Invalid compressed message: x",
        "Connection lost: Connection reset by peer",
        "Connection lost: Broken pipe",
    ):
        for joined in (False, True):
            said = describe_end(reason, joined=joined)
            assert said != reason
            assert "peer" not in said
            assert "Broken" not in said
            assert "Message too large" not in said


def test_version_refusals_are_told_in_hungarian() -> None:
    """Both directions of a version mismatch have a translation."""
    set_language("hu")
    for word, end in (("newer", "Update your game to join."), ("older", "")):
        english = (
            f"This server runs a{"n" if word == "older" else ""} {word}"
            " version of the game (network version 2, yours is 1). "
            + (end or "Ask the host to update, or use the same version.")
        )
        said = describe_end(english, joined=False)
        assert said != english
        assert "version" not in said


def test_joining_remembers_the_server_for_one_click_rejoin(
    app: App, screen: MultiplayerScene, host: Server
) -> None:
    """After joining, the server heads the recent list and rejoins by click."""
    type_address(screen, f"127.0.0.1:{host.port}")
    run_until(screen, host)
    game = app.pending_scene
    assert isinstance(game, PlayScene)
    address = f"127.0.0.1:{host.port}"
    assert app.settings.recent_servers[0] == RecentServer(
        address=address, name="Hosted"
    )
    game.leave()
    host.step()

    again = MultiplayerScene(app, back=MainMenu(app))
    again.name.text = "Guest"
    app.switch(again)
    assert [(r.label, r.note) for r in again.recent_rows] == [
        ("Hosted", address)
    ]
    again.on_event(click(again.recent_rows[0].button.rect.center))
    assert again.joining
    assert again.target == f"Hosted ({address})"
    run_until(again, host)
    assert isinstance(app.pending_scene, PlayScene)
    assert len(app.settings.recent_servers) == 1
    app.pending_scene.leave()
    again.on_exit()


# Leaving.


def guest_in(app: App, server: Server) -> PlayScene:
    """Join a server in memory, as a guest.

    Returns:
        PlayScene: The guest's game.

    """
    session = ClientSession(server.connect_local(), app.content, "Guest")
    server.step()
    session.poll()
    game = PlayScene(app, session)
    app.switch(game)
    return game


def menu_notice(app: App, game: PlayScene, server: Server) -> str:
    """Run a game until it returns to the menu.

    Returns:
        str: The notice the menu shows.

    """
    for _ in range(WARMUP_TICKS):
        server.step()
        game.tick()
    scene = app.pending_scene
    assert isinstance(scene, MainMenu)
    app.switch(scene)
    return scene.notice


def test_a_kicked_player_is_told_why(app: App, host: Server) -> None:
    """The menu shows who kicked, and the reason."""
    game = guest_in(app, host)
    host.step()
    game.tick()
    host.run_console("kick Guest too many arrows")
    assert menu_notice(app, game, host) == (
        "You were kicked by the server: too many arrows"
    )


def test_a_dropped_connection_returns_to_the_menu(
    app: App, host: Server
) -> None:
    """A connection that dies without a goodbye ends the game cleanly."""
    game = guest_in(app, host)
    host.step()
    game.tick()
    host.clients[0].connection.close()
    notice = menu_notice(app, game, host)
    assert notice == "Lost connection to the server."
    assert game.session.connection.closed
    game.leave()


def test_a_stopped_server_returns_to_the_menu(app: App, host: Server) -> None:
    """When the server shuts down, guests are told so."""
    game = guest_in(app, host)
    host.step()
    game.tick()
    host.close()
    assert menu_notice(app, game, host) == "The server was shut down."


def test_the_game_ends_behind_the_settings_too(app: App, host: Server) -> None:
    """A guest in the pause menu is sent to the main menu as well."""
    game = guest_in(app, host)
    host.step()
    game.tick()
    settings = SettingsScene(app, back=game, in_game=True)
    host.close()
    for _ in range(WARMUP_TICKS):
        settings.tick()
    scene = app.pending_scene
    assert isinstance(scene, MainMenu)
    assert scene.notice == "The server was shut down."
    app.switch(scene)


def test_leaving_on_purpose_leaves_no_notice(app: App, host: Server) -> None:
    """The game behind the pause menu does not scold a player who left."""
    game = guest_in(app, host)
    host.step()
    game.tick()
    game.leave()
    menu = MainMenu(app)
    app.switch(menu)
    host.step()
    game.tick()
    assert app.pending_scene is None or app.pending_scene is menu
    assert not menu.notice


def test_a_long_notice_fits_the_menu(app: App) -> None:
    """The notice under the buttons wraps instead of running off screen."""
    menu = MainMenu(app, notice="You were kicked by the host: " + "word " * 40)
    menu.render()
    app.batch.flush()
