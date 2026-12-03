# Copyright (c) 2026 Schunche
"""Multiplayer: several players in one game, the server and its clients."""

from __future__ import annotations

import errno
import logging
import multiprocessing
import os
import signal
import socket
import subprocess  # ruff: ignore[suspicious-subprocess-import]
import sys
import time
from collections import deque
from typing import TYPE_CHECKING

import pytest

from sch5n.game.chat import (
    CHAT_BURST,
    CHAT_REFILL_TICKS,
    MAX_CHAT_LENGTH,
    ChatKind,
)
from sch5n.game.config import DEFAULT_PORT, MAX_PLAYERS
from sch5n.game.content import AIR
from sch5n.game.daylight import DAY_SECONDS, daylight, phase
from sch5n.game.inventory import ItemStack
from sch5n.game.session import (
    SPAWN_SHIELD_TICKS,
    Game,
    GameSetup,
    TickInput,
)
from sch5n.net import client as client_module
from sch5n.net.client import (
    SILENCE_TIMEOUT,
    ClientSession,
    Dialer,
    SessionState,
    parse_address,
)
from sch5n.net.connection import HEADER_SIZE, Connection, local_pair
from sch5n.net.discovery import Announcer, Browser, lan_addresses
from sch5n.net.notices import SILENT, describe_end
from sch5n.net.protocol import (
    MAX_CLIENT_FRAME,
    PROTOCOL_VERSION,
    ChatSend,
    Hello,
    InputMessage,
    InventoryAction,
    ProtocolError,
    content_fingerprint,
    decode_chunks,
    decode_client_message,
    decode_server_message,
    encode,
    encode_chunks,
)
from sch5n.server.__main__ import main as server_main
from sch5n.server.server import (
    HELLO_TIMEOUT_TICKS,
    WORLD_GRACE_TICKS,
    Server,
)
from sch5n.world.save import load_world, world_path
from sch5n.world.tilemap import TileMap
from tests.test_session import flat_world

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from pydantic import BaseModel

    from sch5n.game.content import Content
    from sch5n.game.player import Player
    from sch5n.net.protocol import ClientMessage, ServerMessage

SETUP = GameSetup(seed=1, spawn=(0, 0), cheats=True)
MINE_TICKS = 200
TCP_TIMEOUT = 5.0
KEPT_SLOT = 5
KEPT_AMOUNT = 7
DIRT_SLOT = 2
DIRT_AMOUNT = 3
SURFACE = 10
"""Top row of `flat_world`."""
HOTBAR_PICK = 4
PLAYERS = 2
SERVER_START_TIMEOUT = 60.0
"""Seconds a server process may take to start or to stop."""
# Differs between test processes, so games announced by another run on the
# same network are not mistaken for this one's.
DISCOVERY_PORT = 41000 + os.getpid() % 10000 * 2
DISCOVERY_TIMEOUT = 15.0


@pytest.fixture
def server(content: Content) -> Iterator[Server]:
    """Run a server on a flat world, not on the network yet.

    Yields:
        Server: The server, closed after the test so its port is freed.

    """
    running = Server(content, flat_world(content), SETUP, name="test")
    yield running
    running.close()


def join(
    server: Server, content: Content, name: str = "alice"
) -> ClientSession:
    """Connect a client in memory and let the server welcome it.

    Returns:
        ClientSession: The joined session.

    """
    session = ClientSession(server.connect_local(), content, name)
    server.step()
    session.poll()
    assert session.state is SessionState.PLAYING
    return session


def step(
    server: Server, sessions: list[ClientSession], ticks: int = 1
) -> None:
    """Run the server and let every client take in the result."""
    for _ in range(ticks):
        server.step()
        for session in sessions:
            session.poll()


def wait_until(
    condition: Callable[[], bool],
    server: Server,
    sessions: list[ClientSession],
) -> None:
    """Step until `condition` holds, for network round trips."""
    deadline = time.monotonic() + TCP_TIMEOUT
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        step(server, sessions)
        time.sleep(0.002)


# Several players in one game.


def test_players_join_and_leave(content: Content) -> None:
    """Players get their own ids, bodies and inventories."""
    game = Game(content, flat_world(content), GameSetup(host_player=False))
    with pytest.raises(LookupError):
        _ = game.player
    first, second = game.add_player("a"), game.add_player("b")
    assert first != second
    assert game.players[first].inventory is not game.players[second].inventory
    game.remove_player(first)
    assert list(game.players) == [second]


def test_returning_player_gets_its_inventory_back(content: Content) -> None:
    """Leaving keeps the inventory, by name, for when the player returns."""
    game = Game(content, flat_world(content), GameSetup(host_player=False))
    player_id = game.add_player("alice")
    game.players[player_id].inventory.slots[KEPT_SLOT] = ItemStack(
        content.items["dirt_block"], KEPT_AMOUNT
    )
    game.remove_player(player_id)
    again = game.add_player("alice")
    stack = game.players[again].inventory[KEPT_SLOT]
    assert stack is not None
    assert stack.amount == KEPT_AMOUNT


def test_each_player_follows_its_own_input(content: Content) -> None:
    """Input is per player: one walks right while the other stands."""
    game = Game(content, flat_world(content), SETUP)
    walker = next(iter(game.players))
    stander = game.add_player("b")
    x_walker = game.players[walker].body.x
    x_stander = game.players[stander].body.x
    for _ in range(30):
        game.tick({walker: TickInput(move_x=1)})
    assert game.players[walker].body.x > x_walker
    assert game.players[stander].body.x == x_stander


def test_cannot_place_inside_another_player(content: Content) -> None:
    """Blocks are not placed where any player stands."""
    game = Game(content, flat_world(content), SETUP)
    builder = next(iter(game.players))
    other = game.players[game.add_player("b")]
    inventory = game.players[builder].inventory
    inventory.slots[DIRT_SLOT] = ItemStack(
        content.items["dirt_block"], DIRT_AMOUNT
    )
    inventory.select(DIRT_SLOT)
    tile = (int(other.body.center[0] // 32), int(other.body.center[1] // 32))
    for _ in range(40):
        game.tick({builder: TickInput(place=True, target=tile)})
    assert game.tilemap.get(*tile) == AIR


# Protocol.


def test_messages_round_trip() -> None:
    """Messages survive encoding, and junk is refused."""
    hello = Hello(protocol=PROTOCOL_VERSION, content="abc", name="Ann")
    assert decode_client_message(encode(hello)) == hello
    move = InputMessage(move_x=-1, jump=True, target=(3, -4))
    assert decode_client_message(encode(move)) == move
    for junk in (b"", b"[]", b'{"type": "nope"}', b'{"type": "input"'):
        with pytest.raises(ProtocolError):
            decode_client_message(junk)
    with pytest.raises(ProtocolError):
        decode_client_message(encode(InputMessage()).replace(b"0", b"5"))
    # A client message is not a server message.
    with pytest.raises(ProtocolError):
        decode_server_message(encode(hello))


def test_chunks_round_trip(content: Content) -> None:
    """The world sent to a joining client is the server's world."""
    world = flat_world(content)
    world.set(-40, -40, content.blocks.id_of("stone"), 2)
    copy = TileMap(content.blocks)
    decode_chunks(encode_chunks(world), copy)
    assert sorted(copy.iter_tiles()) == sorted(world.iter_tiles())


def test_corrupt_chunks_are_refused(content: Content) -> None:
    """Chunks with bad data or unknown blocks are protocol errors."""
    chunk = encode_chunks(flat_world(content))[0]
    with pytest.raises(ProtocolError):
        decode_chunks(
            [chunk.model_copy(update={"blocks": "!!"})],
            TileMap(content.blocks),
        )
    other = encode_chunks(flat_world(content))[0]
    with pytest.raises(ProtocolError):
        decode_chunks(
            [other.model_copy(update={"blocks": chunk.variants})],
            TileMap(content.blocks),
        )


def test_parse_address() -> None:
    """Addresses are `host`, `host:port` or `[ipv6]:port`."""
    assert parse_address("example.org") == ("example.org", DEFAULT_PORT)
    assert parse_address(" 10.0.0.2:4000 ") == ("10.0.0.2", 4000)
    assert parse_address("[::1]:5") == ("::1", 5)
    assert parse_address("example.org", 4000) == ("example.org", 4000)
    assert parse_address("example.org:5", 4000) == ("example.org", 5)
    for bad in ("", ":4000", "host:port", "host:0", "host:70000"):
        with pytest.raises(ValueError, match=r"."):
            parse_address(bad)


# The server with in-memory clients.


def test_singleplayer_through_the_server(
    server: Server, content: Content
) -> None:
    """A client in memory plays like before: walking and mining."""
    session = join(server, content)
    world = session.world
    assert world is not None
    assert world.player is not None
    assert len(world.tilemap) == len(server.game.tilemap)
    x0 = world.player.body.x
    target = (1, SURFACE)
    for _ in range(MINE_TICKS):
        session.send_input(TickInput(use=True, target=target))
        step(server, [session])
    assert world.tilemap.get(*target) == AIR
    assert server.game.tilemap.get(*target) == AIR
    for _ in range(60):
        session.send_input(TickInput(move_x=1))
        step(server, [session])
    assert world.player.body.x > x0
    assert world.player.body.x == server.game.player.body.x


def test_players_see_each_other_and_the_world(
    server: Server, content: Content
) -> None:
    """What one player does, the other sees."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob])
    assert alice.world is not None
    assert bob.world is not None
    assert {p.name for p in alice.world.players.values()} == {"alice", "bob"}
    assert alice.world.local_id != bob.world.local_id

    target = (2, SURFACE)
    for _ in range(MINE_TICKS):
        alice.send_input(TickInput(use=True, target=target))
        step(server, [alice, bob])
    assert bob.world.tilemap.get(*target) == AIR
    # Bob sees Alice swing.
    for _ in range(3):
        alice.send_input(TickInput(use=True, target=(3, SURFACE)))
        step(server, [alice, bob])
    seen = bob.world.players[alice.world.local_id]
    assert seen.swing is not None


def test_inventory_actions_go_through_the_server(
    server: Server, content: Content
) -> None:
    """Inventory changes are made by the server and sent back."""
    session = join(server, content)
    world = session.world
    assert world is not None
    session.inventory(InventoryAction.SELECT, HOTBAR_PICK)
    step(server, [session])
    assert world.inventory.selected == HOTBAR_PICK
    session.inventory(InventoryAction.LEFT_CLICK, 0)
    step(server, [session])
    assert world.inventory.cursor is not None
    session.inventory(InventoryAction.CLOSE)
    step(server, [session])
    assert world.inventory.cursor is None
    assert world.inventory[0] is not None


def test_crafting_is_done_by_the_server(
    server: Server, content: Content
) -> None:
    """Grid clicks and crafting go to the server and come back."""
    session = join(server, content)
    world = session.world
    assert world is not None
    inventory = server.game.players[world.local_id].inventory
    inventory.slots[KEPT_SLOT] = ItemStack(content.items["oak_log"], 1)
    session.inventory(InventoryAction.LEFT_CLICK, KEPT_SLOT)
    session.inventory(InventoryAction.CRAFTING_LEFT_CLICK, 1)
    step(server, [session])
    assert world.inventory.crafting[1] is not None
    session.inventory(InventoryAction.CRAFT)
    step(server, [session])
    assert world.inventory.crafting[1] is None
    assert world.inventory.cursor is not None
    assert world.inventory.cursor.item.name == "oak_planks"
    session.inventory(InventoryAction.CLOSE)
    step(server, [session])
    assert world.inventory.cursor is None


def test_late_clicks_on_a_shrunk_grid_are_ignored(
    server: Server, content: Content
) -> None:
    """A click on a 3x3 slot after leaving the bench does not kick."""
    session = join(server, content)
    session.inventory(InventoryAction.CRAFTING_LEFT_CLICK, 8)
    step(server, [session])
    step(server, [session])
    assert server.player_count == 1


def test_clients_see_the_same_texture_variant(
    server: Server, content: Content
) -> None:
    """A tile's variant reaches every client."""
    session = join(server, content)
    bench = content.blocks.id_of("crafting_bench")
    server.game.tilemap.set(2, -20, bench, 1)
    step(server, [session])
    assert session.world is not None
    assert session.world.tilemap.get_variant(2, -20) == 1


def test_names_are_made_unique(server: Server, content: Content) -> None:
    """Two players with the same name are told apart."""
    first = join(server, content, "sam")
    second = join(server, content, "sam")
    step(server, [first, second])
    assert {p.name for p in server.game.players.values()} == {"sam", "sam 2"}


def test_leaving_removes_the_player(server: Server, content: Content) -> None:
    """A player that leaves disappears for the others."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob])
    bob.close()
    step(server, [alice])
    assert alice.world is not None
    assert [p.name for p in alice.world.players.values()] == ["alice"]


def test_server_closing_ends_sessions(
    server: Server, content: Content
) -> None:
    """Clients learn why the game ended."""
    session = join(server, content)
    server.close("Maintenance")
    session.poll()
    assert session.state is SessionState.CLOSED
    assert session.error == "Maintenance"


def test_mismatched_clients_are_rejected(
    server: Server, content: Content
) -> None:
    """Other game data or protocol versions cannot join."""
    for hello in (
        Hello(protocol=PROTOCOL_VERSION, content="other", name="x"),
        Hello(
            protocol=PROTOCOL_VERSION + 1,
            content=content_fingerprint(content),
            name="x",
        ),
    ):
        connection = server.connect_local()
        connection.send(hello)
        server.step()
        messages = connection.receive()
        assert [m.type for m in messages] == ["reject"]
        assert connection.closed
    assert server.player_count == 0


def test_misbehaving_clients_are_kicked(server: Server) -> None:
    """Input before hello is not allowed."""
    connection = server.connect_local()
    connection.send(InputMessage())
    server.step()
    assert [m.type for m in connection.receive()] == ["bye"]
    assert connection.closed
    assert not server.clients


def test_silent_clients_are_dropped(server: Server) -> None:
    """A connection that never says hello does not stay forever."""
    connection = server.connect_local()
    for _ in range(HELLO_TIMEOUT_TICKS + 2):
        server.step()
    connection.receive()
    assert connection.closed
    assert not server.clients


def test_server_has_room_for_a_limited_number(
    server: Server, content: Content
) -> None:
    """The server says when it is full."""
    for index in range(MAX_PLAYERS):
        join(server, content, f"p{index}")
    late = ClientSession(server.connect_local(), content, "late")
    server.step()
    late.poll()
    assert late.state is SessionState.CLOSED
    assert late.error == "The server is full. Try again later."


def test_hosts_may_admit_fewer_players(
    server: Server, content: Content
) -> None:
    """A lower player limit is kept."""
    server.max_players = 1
    join(server, content, "first")
    late = ClientSession(server.connect_local(), content, "late")
    server.step()
    late.poll()
    assert late.error == "The server is full. Try again later."


# Over TCP.


def connect_tcp(
    server: Server, content: Content, name: str, steam_id: int | None = None
) -> ClientSession:
    """Join a listening server over TCP on this computer, saying `steam_id`.

    Returns:
        ClientSession: The joined session.

    """
    assert server.port is not None
    dialer = Dialer("127.0.0.1", server.port)
    deadline = time.monotonic() + TCP_TIMEOUT
    while (connection := dialer.take()) is None:
        assert dialer.error is None, dialer.error
        assert time.monotonic() < deadline, "could not connect"
        server.step()
        time.sleep(0.002)
    session = ClientSession(connection, content, name, steam_id)
    wait_until(
        lambda: session.state is not SessionState.JOINING, server, [session]
    )
    return session


def test_steam_ids_claimed_over_tcp_are_ignored(
    server: Server, content: Content
) -> None:
    """Only Steam vouches for an id: one said over TCP is not passed on."""
    server.listen("127.0.0.1", 0, announce=False)
    host = ClientSession(server.connect_local(), content, "host", 1)
    step(server, [host])
    guest = connect_tcp(server, content, "guest", 2)
    world = host.world
    assert world is not None
    wait_until(lambda: len(world.players) == PLAYERS, server, [host, guest])
    step(server, [host, guest])
    for session in (host, guest):
        assert session.world is not None
        assert session.world.roster.steam_ids == {world.local_id: 1}
    guest.close()
    server.close()


def test_tcp_clients_play_together(server: Server, content: Content) -> None:
    """A host in memory and a client over TCP share the game."""
    port = server.listen("127.0.0.1", 0, announce=False)
    assert port == server.port
    host = join(server, content, "host")
    guest = connect_tcp(server, content, "guest")
    assert guest.state is SessionState.PLAYING
    guest_world, host_world = guest.world, host.world
    assert guest_world is not None
    assert host_world is not None
    wait_until(
        lambda: len(guest_world.players) == PLAYERS, server, [host, guest]
    )

    target = (-3, SURFACE)
    for _ in range(MINE_TICKS):
        guest.send_input(TickInput(use=True, target=target))
        step(server, [host, guest])
        time.sleep(0.0005)
    wait_until(
        lambda: host_world.tilemap.get(*target) == AIR, server, [host, guest]
    )

    server.close()
    wait_until(
        lambda: guest.state is SessionState.CLOSED, server, [host, guest]
    )
    assert guest.error == "The server closed"


def raw_client(port: int) -> socket.socket:
    """Connect a plain socket, to send whatever a test wants.

    Returns:
        socket.socket: The connected socket.

    """
    sock = socket.create_connection(("127.0.0.1", port), timeout=TCP_TIMEOUT)
    sock.settimeout(TCP_TIMEOUT)
    return sock


def closed_by_server(sock: socket.socket, server: Server) -> bool:
    """Step the server until it hangs up on `sock`.

    Returns:
        bool: Whether it did in time.

    """
    sock.settimeout(0.01)
    deadline = time.monotonic() + TCP_TIMEOUT
    while time.monotonic() < deadline:
        server.step()
        try:
            if sock.recv(65536) == b"":
                return True
        except TimeoutError:
            continue
        except OSError:
            return True
    return False


@pytest.mark.parametrize(
    "payload",
    [
        b"\x00\x00\x00\x04junk",
        (MAX_CLIENT_FRAME + 1).to_bytes(HEADER_SIZE, "big"),
        b"\x00\x00\x00\x02{}",
    ],
    ids=["junk", "too large", "no type"],
)
def test_bad_frames_disconnect(server: Server, payload: bytes) -> None:
    """Malformed or oversized messages end the connection, not the server."""
    port = server.listen("127.0.0.1", 0, announce=False)
    sock = raw_client(port)
    with sock:
        sock.sendall(payload)
        assert closed_by_server(sock, server)
    assert not server.clients


def test_port_in_use(server: Server, content: Content, tmp_path: Path) -> None:
    """A taken port is an error, and the CLI exits with an error code."""
    port = server.listen("127.0.0.1", 0, announce=False)
    other = Server(content, flat_world(content))
    with pytest.raises(OSError, match=r"."):
        other.listen("127.0.0.1", port, announce=False)
    with pytest.raises(SystemExit) as stopped:
        server_main([
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--no-lan",
            "--worlds-dir",
            str(tmp_path),
        ])
    assert stopped.value.code == 1


def test_dedicated_server_runs_and_keeps_its_world(
    tmp_path: Path,
    content: Content,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`sch5n server` serves, saves when it stops, and continues later."""
    # Configuring logging would drop the handler `caplog` reads from, when
    # this test runs first or alone.
    monkeypatch.setattr("sch5n.server.__main__.init_logging", lambda: None)
    arguments = [
        "--host",
        "127.0.0.1",
        "--port",
        "0",
        "--no-lan",
        "--ticks",
        "3",
        "--name",
        "Test world",
        "--worlds-dir",
        str(tmp_path),
    ]
    server_main(arguments)
    saved = world_path(tmp_path, "Test world")
    assert saved.exists()
    world = load_world(saved, content)
    assert world.name == "Test world"
    with caplog.at_level(logging.INFO, logger="sch5n"):
        server_main(arguments)
    assert "Continuing the world" in caplog.text


def test_the_closing_save_of_a_dedicated_server_ignores_sigterm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A SIGTERM must not cut the closing save, however the run ended."""
    monkeypatch.setattr("sch5n.server.__main__.init_logging", lambda: None)
    before = signal.getsignal(signal.SIGTERM)
    seen: list[object] = []
    original = Server.save

    def watch(self: Server, path: Path, owner: str | None = None) -> None:
        seen.append(signal.getsignal(signal.SIGTERM))
        original(self, path, owner)

    monkeypatch.setattr(Server, "save", watch)
    server_main([
        "--host",
        "127.0.0.1",
        "--port",
        "0",
        "--no-lan",
        "--ticks",
        "1",
        "--name",
        "Quiet",
        "--worlds-dir",
        str(tmp_path),
    ])
    # The last save is the closing one.
    assert seen[-1] == signal.SIG_IGN
    assert signal.getsignal(signal.SIGTERM) == before


def test_a_closing_save_that_fails_is_logged_not_raised(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A full disk at the end ends the server tidily, with the reason."""
    monkeypatch.setattr("sch5n.server.__main__.init_logging", lambda: None)

    def full(*_: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(Server, "save", full)
    with caplog.at_level(logging.ERROR, logger="sch5n"):
        server_main([
            "--host",
            "127.0.0.1",
            "--port",
            "0",
            "--no-lan",
            "--ticks",
            "1",
            "--name",
            "Full",
            "--worlds-dir",
            str(tmp_path),
        ])
    assert "Could not save the world" in caplog.text


def test_a_map_that_does_not_exist_is_told_not_dumped_as_a_traceback(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The operator is told what to give to --map."""
    with (
        caplog.at_level(logging.ERROR, logger="sch5n"),
        pytest.raises(SystemExit),
    ):
        server_main([
            "--map",
            "no_such_map",
            "--no-lan",
            "--worlds-dir",
            str(tmp_path),
        ])
    assert "no_such_map.json does not exist" in caplog.text


def test_a_damaged_world_file_tells_the_operator_what_to_do(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The server ends with advice, not a bare parser message."""
    world_path(tmp_path, "Broken").write_text("{", encoding="utf-8")
    with (
        caplog.at_level(logging.ERROR, logger="sch5n"),
        pytest.raises(SystemExit),
    ):
        server_main([
            "--name",
            "Broken",
            "--no-lan",
            "--worlds-dir",
            str(tmp_path),
        ])
    assert "is damaged" in caplog.text
    assert "move it away to start a new world" in caplog.text


@pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX signals")
def test_a_stopped_dedicated_server_saves_on_sigterm(tmp_path: Path) -> None:
    """A service manager's SIGTERM stops the server as Ctrl+C does."""
    command = [
        sys.executable,
        "-m",
        "sch5n.server",
        "--host",
        "127.0.0.1",
        "--port",
        "0",
        "--no-lan",
        "--name",
        "Termed",
        "--worlds-dir",
        str(tmp_path),
    ]
    with subprocess.Popen(  # ruff: ignore[subprocess-without-shell-equals-true]
        command,
        stderr=subprocess.PIPE,
        text=True,
        # Not inherited as ignored from a shell that started this in the
        # background.
        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),  # ruff: ignore[subprocess-popen-preexec-fn]
    ) as server:
        assert server.stderr is not None
        deadline = time.monotonic() + SERVER_START_TIMEOUT
        while "Players join" not in (line := server.stderr.readline()):
            assert line, "the server ended before it listened"
            assert time.monotonic() < deadline
        server.terminate()
        assert server.wait(timeout=SERVER_START_TIMEOUT) == 0
        assert "Stopped" in server.stderr.read()
    assert world_path(tmp_path, "Termed").exists()


def loaded_gui_modules() -> list[str]:
    """Window, OpenGL and font libraries loaded in this process.

    Returns:
        list[str]: Their module names.

    """
    return sorted({"glfw", "moderngl", "pygame"} & set(sys.modules))


def test_server_is_headless() -> None:
    """The server never loads the window, OpenGL or font libraries.

    This module imports the server; a fresh interpreter imports it and
    nothing else.
    """
    with multiprocessing.get_context("spawn").Pool(1) as pool:
        assert pool.apply(loaded_gui_modules) == []


def test_local_pair_delivers_in_order() -> None:
    """The in-memory connection keeps order and reports closing."""
    left: Connection[ClientMessage, ServerMessage]
    right: Connection[ServerMessage, ClientMessage]
    left, right = local_pair()
    moves = [InputMessage(move_x=move) for move in (-1, 0, 1)]
    for move in moves:
        left.send(move)
    assert right.receive() == moves
    left.close("bye")
    assert right.receive() == []
    assert right.closed
    assert right.reason == "bye"


def test_goodbye_before_hanging_up_is_read(
    server: Server, content: Content, caplog: pytest.LogCaptureFixture
) -> None:
    """A client's last words arrive even though it closes right after."""
    server.listen("127.0.0.1", 0, announce=False)
    guest = connect_tcp(server, content, "guest")
    guest.close()
    with caplog.at_level(logging.INFO, logger="sch5n"):
        deadline = time.monotonic() + TCP_TIMEOUT
        while server.player_count:
            assert time.monotonic() < deadline
            server.step()
            time.sleep(0.002)
    assert "guest left (Left the game)" in caplog.text


def test_lan_discovery() -> None:
    """A game announced on the network is found by the browser."""
    if not lan_addresses():
        pytest.skip("This computer is on no network")
    announcer = Announcer("Discovery test", DISCOVERY_PORT)
    browser = Browser()
    try:
        deadline = time.monotonic() + DISCOVERY_TIMEOUT
        while not any(g.port == DISCOVERY_PORT for g in browser.games):
            assert time.monotonic() < deadline, "not found"
            time.sleep(0.1)
        game = next(g for g in browser.games if g.port == DISCOVERY_PORT)
        assert game.name == "Discovery test"
        assert game.address == f"{game.host}:{DISCOVERY_PORT}"
    finally:
        announcer.close()
        browser.close()


# Client side prediction.

LAG_TICKS = 10
"""Ticks each way: a round trip of a third of a second."""


class Delayed[Out: BaseModel, In: BaseModel](Connection[Out, In]):
    """A connection that holds messages back, like a slow network.

    Time is counted in calls to `receive`, which clients make once per
    tick.
    """

    def __init__(self, inner: Connection[Out, In], ticks: int) -> None:
        """Delay `inner` by `ticks` in each direction."""
        super().__init__()
        self.inner = inner
        self.ticks = ticks
        self.now = 0
        self.outgoing: deque[tuple[int, Out]] = deque()
        self.incoming: deque[tuple[int, In]] = deque()

    def send(self, message: Out) -> None:
        """Send `message` after the delay."""
        self.outgoing.append((self.now + self.ticks, message))

    def receive(self) -> list[In]:
        """Advance time; deliver what is due both ways.

        Returns:
            list[In]: Messages whose delay is over.

        """
        self.now += 1
        while self.outgoing and self.outgoing[0][0] <= self.now:
            self.inner.send(self.outgoing.popleft()[1])
        for message in self.inner.receive():
            self.incoming.append((self.now + self.ticks, message))
        due = []
        while self.incoming and self.incoming[0][0] <= self.now:
            due.append(self.incoming.popleft()[1])
        self.closed = self.inner.closed and not self.incoming
        return due


def lagged(server: Server, content: Content) -> ClientSession:
    """Join over a connection with `LAG_TICKS` of delay each way.

    Returns:
        ClientSession: The joined session.

    """
    connection = Delayed(server.connect_local(), LAG_TICKS)
    session = ClientSession(connection, content, "far")
    connection.receive()
    for _ in range(3 * LAG_TICKS):
        step(server, [session])
    assert session.world is not None
    assert session.world.player is not None
    return session


def play(
    server: Server, session: ClientSession, ticks: int, inp: TickInput
) -> None:
    """Send the same input for `ticks`, the way the game does."""
    for _ in range(ticks):
        session.send_input(inp)
        step(server, [session])


def own_player(session: ClientSession) -> Player:
    """Get the session's own player.

    Returns:
        Player: The player.

    """
    assert session.world is not None
    player = session.world.player
    assert player is not None
    return player


def test_own_player_moves_right_away(server: Server, content: Content) -> None:
    """With lag, the own player moves at once; the server catches up."""
    session = lagged(server, content)
    world = session.world
    assert world is not None
    player = own_player(session)
    on_server = server.game.players[world.local_id]
    x0, y0 = player.body.x, player.body.y

    play(server, session, 1, TickInput(move_x=1, jump=True, jump_held=True))
    assert player.body.x > x0
    assert player.body.y < y0
    assert on_server.body.x == x0  # The input is still on its way.

    play(server, session, 60, TickInput(move_x=1))
    play(server, session, LAG_TICKS, TickInput())
    # Every input sent is in flight for a round trip.
    assert len(world.pending) >= 2 * LAG_TICKS - 1
    step(server, [session], 3 * LAG_TICKS)
    assert not world.pending
    assert (player.body.x, player.body.y) == (
        on_server.body.x,
        on_server.body.y,
    )
    assert world.corrections == 0


def test_prediction_is_corrected(server: Server, content: Content) -> None:
    """When the server disagrees, its word counts and the client follows."""
    session = lagged(server, content)
    world = session.world
    assert world is not None
    player = own_player(session)
    on_server = server.game.players[world.local_id]

    play(server, session, 2 * LAG_TICKS, TickInput(move_x=1))
    # A wall appears just ahead of where the server has the player. The
    # client, ahead of the server, walks into it before it learns of it.
    stone = content.blocks.id_of("stone")
    wall_x = int((on_server.body.x + on_server.body.w + 33) // 32)
    for y in range(SURFACE - 4, SURFACE):
        server.game.tilemap.set(wall_x, y, stone)
    play(server, session, 40, TickInput(move_x=1))
    step(server, [session], 3 * LAG_TICKS)
    assert player.body.x + player.body.w <= wall_x * 32
    assert player.body.x == on_server.body.x
    assert world.corrections > 0


def test_without_prediction_the_player_waits(
    server: Server, content: Content
) -> None:
    """Turning prediction off shows the lag: nothing moves at first."""
    session = lagged(server, content)
    assert session.world is not None
    session.world.prediction = False
    player = own_player(session)
    x0 = player.body.x
    play(server, session, LAG_TICKS, TickInput(move_x=1))
    assert own_player(session).body.x == x0
    play(server, session, 2 * LAG_TICKS + 2, TickInput(move_x=1))
    assert own_player(session).body.x > x0
    del player


def test_server_uses_one_input_per_tick(
    server: Server, content: Content
) -> None:
    """Inputs are applied one per tick, catching up after a burst."""
    session = join(server, content)
    assert session.world is not None
    burst = 10
    for _ in range(burst):
        session.send_input(TickInput(move_x=1))
    server.step()
    queued = server.clients[0].inputs
    assert len(queued) == burst - 2
    while queued:
        server.step()
    # The snapshots that piled up are applied a few a tick.
    session.poll()
    while session.snapshots.queue:
        session.poll()
    assert session.world.pending == deque()


def test_inputs_out_of_order_are_refused(server: Server) -> None:
    """A client cannot send an input twice."""
    connection = server.connect_local()
    connection.send(
        Hello(protocol=PROTOCOL_VERSION, content=server.fingerprint, name="x")
    )
    server.step()
    connection.send(InputMessage(seq=5))
    connection.send(InputMessage(seq=5))
    server.step()
    assert connection.receive()[-1].type == "bye"
    assert connection.closed


# Chat.


def lines(session: ClientSession) -> list[tuple[str, str, str]]:
    """Describe a session's chat as kind, sender and text.

    Returns:
        list[tuple[str, str, str]]: The lines, oldest first.

    """
    return [(m.kind.value, m.sender, m.text) for m in session.chat]


def test_chat_is_broadcast_by_the_server(
    server: Server, content: Content
) -> None:
    """Everyone sees what a player says, under the server's name for them."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob])
    alice.say("hello   there")
    step(server, [alice, bob], 2)
    assert ("chat", "alice", "hello there") in lines(alice)
    assert ("chat", "alice", "hello there") in lines(bob)
    assert ("join", "bob", "") in lines(alice)


def test_chat_is_cleaned_and_limited(server: Server, content: Content) -> None:
    """Control characters go, long text is cut, blank text is dropped."""
    alice = join(server, content)
    dirty = "a\x00b\x1b[31m" + chr(0x202E) + "x" * 500
    alice.connection.send(ChatSend(text=dirty))
    alice.connection.send(ChatSend(text=" \t\n "))
    step(server, [alice], 2)
    said = [m for m in alice.chat if m.kind is ChatKind.CHAT]
    assert len(said) == 1
    assert len(said[0].text) == MAX_CHAT_LENGTH
    assert said[0].text.startswith("ab[31m")
    assert all(c.isprintable() for c in said[0].text)


def test_chat_cannot_be_spoofed(server: Server, content: Content) -> None:
    """Clients cannot send join messages or choose the sender."""
    alice = join(server, content)
    with pytest.raises(ProtocolError):
        decode_client_message(
            b'{"type": "chat", "text": "hi", "sender": "server"}'
        )
    with pytest.raises(ProtocolError):
        decode_client_message(b'{"type": "chat_message", "text": "hi"}')
    step(server, [alice])


def test_chat_is_rate_limited(server: Server, content: Content) -> None:
    """A flood is dropped, and the sender is told."""
    alice = join(server, content)
    for number in range(CHAT_BURST + 3):
        alice.say(f"spam {number}")
    step(server, [alice], 2)
    said = [m for m in alice.chat if m.kind is ChatKind.CHAT]
    assert len(said) == CHAT_BURST
    warnings = [
        m
        for m in alice.chat
        if m.text == "Slow down: messages sent too fast are not delivered."
    ]
    # Three dropped messages, one warning: more would fill the chat.
    assert len(warnings) == 1
    step(server, [alice], CHAT_REFILL_TICKS)
    alice.say("again")
    step(server, [alice], 2)
    assert ("chat", "alice", "again") in lines(alice)
    # Once a message got through, the next flood is warned about again.
    for number in range(CHAT_BURST + 2):
        alice.say(f"more {number}")
    step(server, [alice], 2)
    assert [m.text for m in alice.chat].count(warnings[0].text) == len(
        warnings
    ) + 1


def test_leaving_is_announced_and_history_is_given(
    server: Server, content: Content
) -> None:
    """Players see who left; newcomers see what was said before."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    alice.say("first")
    step(server, [alice, bob], 2)
    bob.close()
    step(server, [alice], 2)
    assert ("leave", "bob", "") in lines(alice)
    carol = join(server, content, "carol")
    step(server, [carol])
    assert ("chat", "alice", "first") in lines(carol)
    server.say("restart \x07soon")
    step(server, [alice, carol], 2)
    assert ("system", "", "restart soon") in lines(carol)


def test_vitals_reach_the_client_and_deaths_are_announced(
    server: Server, content: Content
) -> None:
    """Health and hunger are synced; starving is announced in chat."""
    alice = join(server, content, "alice")
    player = next(iter(server.game.players.values()))
    player.vitals.hunger = 7
    step(server, [alice])
    assert alice.world is not None
    assert alice.world.player is not None
    assert alice.world.player.vitals.hunger == 7  # ruff: ignore[magic-value-comparison]
    server.game.announcements.append("alice starved")
    step(server, [alice], 2)
    assert ("system", "", "alice starved") in lines(alice)


def test_chat_commands(server: Server, content: Content) -> None:
    """Commands answer only the sender; /me is for everyone."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob])
    alice.say("/players")
    alice.say("/recipes stone pickaxe")
    alice.say("/nope")
    alice.say("/me waves")
    step(server, [alice, bob], 2)
    mine = [m.text for m in alice.chat if m.kind is ChatKind.SYSTEM]
    assert "2 online: alice, bob" in mine
    assert any(t.startswith("Stone Pickaxe:") for t in mine)
    assert any("Unknown command /nope" in t for t in mine)
    theirs = [m.text for m in bob.chat if m.kind is ChatKind.SYSTEM]
    assert theirs == ["* alice waves"]
    assert not [m for m in bob.chat if m.kind is ChatKind.CHAT]


def test_whispers_reach_only_their_target(
    server: Server, content: Content
) -> None:
    """/msg is private, works with spaced names and refuses bad targets."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob smith")
    carol = join(server, content, "carol")
    step(server, [alice, bob, carol])
    alice.say("/msg Bob Smith psst")
    alice.say("/msg nobody hello")
    alice.say("/msg alice me")
    alice.say("/msg carol")
    step(server, [alice, bob, carol], 2)
    assert ("whisper", "alice", "psst") in lines(bob)
    assert ("whisper", "alice", "psst") in lines(alice)
    assert all(m.text != "psst" for m in carol.chat)
    whisper = next(m for m in bob.chat if m.kind is ChatKind.WHISPER)
    assert whisper.target == "bob smith"
    mine = [m.text for m in alice.chat if m.kind is ChatKind.SYSTEM]
    assert "Nobody is called 'nobody'. Use /msg <player> <text>." in mine
    assert "Write a message after the name. Use /msg <player> <text>." in mine
    assert "You cannot whisper to yourself." in mine


def test_a_server_without_a_host_does_not_say_the_host_can(
    server: Server, content: Content
) -> None:
    """A dedicated server has no host: a guest is sent to its console."""
    alice = join(server, content, "alice")
    step(server, [alice])
    alice.say("/mute alice")
    step(server, [alice], 2)
    assert any("Nobody here is the host" in m.text for m in alice.chat)
    assert not any("Only the host" in m.text for m in alice.chat)


def test_the_host_can_mute_and_kick(server: Server, content: Content) -> None:
    """Only the host moderates; muted players cannot speak."""
    server.host = "alice"
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob])
    bob.say("/mute alice")
    step(server, [alice, bob], 2)
    assert any("Only the host" in m.text for m in bob.chat)
    alice.say("/mute BOB")
    step(server, [alice, bob], 2)
    assert any(m.text == "bob was muted" for m in bob.chat)
    bob.say("hello?")
    step(server, [alice, bob], 2)
    assert any(m.text == "You are muted." for m in bob.chat)
    assert not [m for m in alice.chat if m.kind is ChatKind.CHAT]
    bob.say("/me waves")
    step(server, [alice, bob], 2)
    assert not any("waves" in m.text for m in alice.chat)
    alice.say("/unmute bob")
    bob.say("hi")
    step(server, [alice, bob], 2)
    assert ("chat", "bob", "hi") in lines(alice)
    alice.say("/kick nobody")
    alice.say("/kick alice")
    alice.say("/kick bob")
    step(server, [alice, bob], 3)
    assert bob.state is SessionState.CLOSED
    assert bob.error == "Kicked by the host"
    assert ("leave", "bob", "") in lines(alice)
    assert any("Nobody is called" in m.text for m in alice.chat)
    assert alice.state is SessionState.PLAYING


def test_stations_in_reach_reach_the_client(
    server: Server, content: Content
) -> None:
    """A client can tell which recipes need a station it stands near."""
    alice = join(server, content)
    player = next(iter(server.game.players.values()))
    x = int(player.body.center[0] // content.game.tile_size)
    server.game.tilemap.set(
        x + 1, SURFACE - 1, content.blocks.id_of("furnace")
    )
    step(server, [alice], 3)
    assert alice.world is not None
    assert alice.world.inventory.stations == {"furnace"}


CHEST_SLOTS = 27
HALF_OF_FIVE = 2


def test_chests_store_items_through_the_server(
    server: Server, content: Content
) -> None:
    """Items move between the cursor and a chest, for every viewer."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    player = next(iter(server.game.players.values()))
    x = int(player.body.center[0] // content.game.tile_size) + 1
    tile = (x, SURFACE - 1)
    server.game.tilemap.set(*tile, content.blocks.id_of("chest"))
    step(server, [alice, bob])
    player.inventory.cursor = ItemStack(content.items["dirt_block"], 5)
    alice.open_chest(*tile)
    bob.open_chest(*tile)
    step(server, [alice, bob], 2)
    assert alice.world is not None
    assert bob.world is not None
    assert alice.world.chest is not None
    assert len(alice.world.chest) == CHEST_SLOTS
    alice.click_chest(3)
    step(server, [alice, bob], 2)
    stored = bob.world.chest[3] if bob.world.chest else None
    assert stored is not None
    assert (stored.item.name, stored.amount) == ("dirt_block", 5)
    assert player.inventory.cursor is None
    alice.click_chest(3, right=True)
    step(server, [alice, bob], 2)
    assert player.inventory.cursor is not None
    assert player.inventory.cursor.amount == HALF_OF_FIVE
    alice.close_chest()
    step(server, [alice, bob], 2)
    assert alice.world.chest is None
    assert bob.world.chest is not None
    # Breaking the chest drops what is left in it.
    server.game._broken(content.blocks.by_name("chest"), tile)  # ruff: ignore[private-member-access]
    server.game.tilemap.set(*tile, AIR)
    step(server, [alice, bob], 2)
    assert bob.world.chest is None
    assert any(
        f.stack.item.name == "dirt_block" for f in server.game.floating_items
    )


def test_chests_are_out_of_reach_or_invalid(
    server: Server, content: Content
) -> None:
    """Far chests and plain blocks do not open; bad slots are refused."""
    alice = join(server, content)
    far = (500, SURFACE - 1)
    server.game.tilemap.set(*far, content.blocks.id_of("chest"))
    alice.open_chest(*far)
    alice.open_chest(0, SURFACE)
    step(server, [alice], 2)
    assert alice.world is not None
    assert alice.world.chest is None
    player = next(iter(server.game.players.values()))
    x = int(player.body.center[0] // content.game.tile_size) + 1
    server.game.tilemap.set(x, SURFACE - 1, content.blocks.id_of("chest"))
    alice.open_chest(x, SURFACE - 1)
    alice.click_chest(CHEST_SLOTS)
    step(server, [alice], 2)
    assert alice.state is SessionState.CLOSED


def test_a_saved_server_keeps_chests_and_vitals(
    server: Server, content: Content, tmp_path: Path
) -> None:
    """Saving and loading restores chests, health and hunger.

    A new server takes them back from the loaded world.
    """
    alice = join(server, content, "alice")
    player = next(iter(server.game.players.values()))
    player.vitals.hunger = 6
    tile = (3, SURFACE - 1)
    server.game.tilemap.set(*tile, content.blocks.id_of("chest"))
    chest = server.game.chest_at(*tile)
    assert chest is not None
    chest.slots[1] = ItemStack(content.items["apple"], 2)
    step(server, [alice])
    path = world_path(tmp_path, "round")
    server.save(path)
    world = load_world(path, content)
    again = Server(
        content,
        world.tilemap,
        SETUP,
        name="again",
        inventories=world.inventories,
        chests=world.chests,
    )
    bob = join(again, content, "alice")
    step(again, [bob])
    restored = again.game.chest_at(*tile)
    assert restored is not None
    stack = restored[1]
    assert stack is not None
    assert stack.amount == 2  # ruff: ignore[magic-value-comparison]
    assert bob.world is not None
    assert bob.world.player is not None
    assert bob.world.player.vitals.hunger == 6  # ruff: ignore[magic-value-comparison]


def test_wild_chest_coordinates_are_harmless(
    server: Server, content: Content
) -> None:
    """Huge or negative tiles just do not open anything."""
    alice = join(server, content)
    for x, y in ((10**18, 5), (-(10**18), -(10**18)), (0, 2**70)):
        alice.open_chest(x, y)
    step(server, [alice], 2)
    assert alice.state is SessionState.PLAYING
    assert alice.world is not None
    assert alice.world.chest is None


def test_the_host_can_set_the_time(server: Server, content: Content) -> None:
    """/time moves the clock for everybody; guests cannot."""
    server.host = "alice"
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob])
    bob.say("/time set midnight")
    alice.say("/time lunchtime")
    step(server, [alice, bob], 2)
    assert any("Only the host" in m.text for m in bob.chat)
    assert any(
        m.text.startswith("Unknown time option 'lunchtime'. Use /time")
        for m in alice.chat
    )
    alice.chat.clear()
    alice.say("/time midnight")
    step(server, [alice, bob], 2)
    assert any(
        m.text == "Did you mean /time set midnight?" for m in alice.chat
    )
    alice.say("/time set midnight")
    step(server, [alice, bob], 2)
    assert alice.world is not None
    assert bob.world is not None
    rate = content.game.tick_rate
    assert daylight(phase(server.game.clock, rate)) == pytest.approx(0.0)
    assert bob.world.clock == server.game.clock
    assert any("set to midnight" in m.text for m in bob.chat)
    alice.say("/time set noon")
    step(server, [alice, bob], 2)
    assert daylight(phase(bob.world.clock, rate)) == pytest.approx(1.0)


def test_time_subcommands(server: Server, content: Content) -> None:
    """/time set, add, speed and query work for the host."""
    server.host = "alice"
    alice = join(server, content, "alice")
    step(server, [alice])
    alice.say("/time set night")
    alice.say("/time set 6000")
    step(server, [alice], 2)
    rate = content.game.tick_rate
    assert phase(server.game.clock, rate) == pytest.approx(0.25, abs=0.01)
    before = server.game.clock
    alice.say("/time add 12000")
    step(server, [alice], 2)
    gained = server.game.clock - before
    assert gained == pytest.approx(DAY_SECONDS * rate / 2, abs=4)
    alice.say("/time speed 4")
    step(server, [alice], 2)
    assert server.game.time_scale == pytest.approx(4.0)
    start = server.game.clock
    step(server, [alice], 40)
    assert server.game.clock - start == pytest.approx(160, abs=4)
    alice.say("/time speed 0")
    alice.say("/time query")
    step(server, [alice], 2)
    assert any("speed 0" in m.text for m in alice.chat)
    frozen = server.game.clock
    step(server, [alice], 20)
    assert server.game.clock == frozen
    alice.say("/time speed lots")
    step(server, [alice], 2)
    assert any("Use /time speed" in m.text for m in alice.chat)


def test_player_names_are_cleaned(server: Server, content: Content) -> None:
    """Control and direction characters cannot get into names or chat."""
    dirty = "Bo\x1b[2Jb" + chr(0x202E) + "x\x00"
    bob = join(server, content, dirty)
    step(server, [bob])
    names = {p.name for p in server.game.players.values()}
    assert names == {"Bo[2Jbx"}
    assert ("join", "Bo[2Jbx", "") in lines(bob)


def test_home_takes_a_player_back_to_spawn(
    server: Server, content: Content
) -> None:
    """/home moves the player to spawn and says so."""
    alice = join(server, content, "alice")
    step(server, [alice])
    player = next(iter(server.game.players.values()))
    player.body.x += 900
    far = player.body.x
    alice.say("/home")
    step(server, [alice], 2)
    assert player.body.x < far
    assert any(m.text == "You are home." for m in alice.chat)


def test_a_furnace_works_for_the_client_that_opened_it(
    server: Server, content: Content
) -> None:
    """The client sees ore turn into an ingot in the open furnace."""
    alice = join(server, content, "alice")
    player = next(iter(server.game.players.values()))
    x = int(player.body.center[0] // content.game.tile_size) + 1
    tile = (x, SURFACE - 1)
    server.game.tilemap.set(*tile, content.blocks.id_of("furnace"))
    step(server, [alice])
    player.inventory.cursor = ItemStack(content.items["tin_ore"])
    alice.open_chest(*tile)
    step(server, [alice], 2)
    assert alice.world is not None
    assert alice.world.chest is not None
    assert len(alice.world.chest) == 3  # ruff: ignore[magic-value-comparison]
    alice.click_chest(0)
    step(server, [alice], 2)
    player.inventory.cursor = ItemStack(content.items["stick"])
    alice.click_chest(1)
    seconds = content.smelting["tin_ore"].seconds
    step(server, [alice], round(seconds * content.game.tick_rate) + 10)
    made = alice.world.chest[2] if alice.world.chest else None
    assert made is not None
    assert made.item.name == "tin_ingot"


def test_shift_click_sorts_ore_and_fuel_into_the_furnace(
    server: Server, content: Content
) -> None:
    """Ore goes to the input, fuel to the fuel slot, junk stays put."""
    alice = join(server, content, "alice")
    player = next(iter(server.game.players.values()))
    x = int(player.body.center[0] // content.game.tile_size) + 1
    tile = (x, SURFACE - 1)
    server.game.tilemap.set(*tile, content.blocks.id_of("furnace"))
    step(server, [alice])
    inventory = player.inventory
    inventory.slots[0] = ItemStack(content.items["stick"], 4)
    inventory.slots[1] = ItemStack(content.items["tin_ore"], 2)
    inventory.slots[2] = ItemStack(content.items["dirt_block"], 3)
    alice.open_chest(*tile)
    step(server, [alice], 2)
    for slot in range(3):
        alice.inventory(InventoryAction.QUICK_MOVE, slot)
    step(server, [alice], 2)
    furnace = server.game.chest_at(*tile)
    assert furnace is not None
    assert furnace.slots[0] is not None
    assert furnace.slots[0].item.name == "tin_ore"
    assert furnace.slots[1] is not None
    assert furnace.slots[1].item.name == "stick"
    assert furnace.slots[2] is None
    assert inventory.slots[2] is not None


def test_the_host_can_give_items(server: Server, content: Content) -> None:
    """/give works for the host only, by item name, with an amount."""
    server.host = "alice"
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob])
    alice.say("/give iron pickaxe")
    alice.say("/give Gold Ore 12")
    alice.say("/give nonsense")
    bob.say("/give iron pickaxe")
    step(server, [alice, bob], 2)
    held = {}
    for player in server.game.players.values():
        held[player.name] = {
            s.item.name: s.amount for s in player.inventory.slots if s
        }
    assert held["alice"]["gold_ore"] == 12  # ruff: ignore[magic-value-comparison]
    assert held["alice"]["iron_pickaxe"] >= 1
    assert "gold_ore" not in held["bob"]
    said = [m.text for m in alice.chat if m.kind is ChatKind.SYSTEM]
    assert "Gave 12 Gold Ores." in said
    assert "No item called 'nonsense'." in said
    assert any("Only the host" in m.text for m in bob.chat)


def test_the_host_can_target_other_players(
    server: Server, content: Content
) -> None:
    """/give, /clear, /home and /tp take a player; self when omitted."""
    server.host = "alice"
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob])
    players = {p.name: p for p in server.game.players.values()}

    def held(name: str, item: str) -> int:
        return sum(
            s.amount
            for s in players[name].inventory.slots
            if s and s.item.name == item
        )

    alice.say("/give bob gold ore 5")
    bob.say("/give bob gold ore 5")
    step(server, [alice, bob], 2)
    assert held("bob", "gold_ore") == 5  # ruff: ignore[magic-value-comparison]
    assert held("alice", "gold_ore") == 0
    assert any("You were given 5 Gold Ore" in m.text for m in bob.chat)
    players["bob"].body.x += 500
    alice.say("/tp bob alice")
    step(server, [alice, bob], 2)
    assert players["bob"].body.x == pytest.approx(
        players["alice"].body.x, abs=8
    )
    alice.say("/clear bob")
    step(server, [alice, bob], 2)
    assert not any(players["bob"].inventory)
    assert any(players["alice"].inventory)
    alice.say("/home bob")
    bob.say("/home alice")
    step(server, [alice, bob], 2)
    assert any("You were sent home" in m.text for m in bob.chat)
    assert any("Only the host" in m.text for m in bob.chat)


def test_weather_command(server: Server, content: Content) -> None:
    """/weather tells the sky; only the host may change it."""
    server.host = "alice"
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob])
    alice.say("/weather")
    step(server, [alice, bob], 2)
    assert any(m.text.startswith("It is ") for m in alice.chat)
    bob.say("/weather storm")
    alice.say("/weather storm")
    step(server, [alice, bob], 2)
    assert any("Only the host" in m.text for m in bob.chat)
    assert server.game.sky.override == "storm"
    assert server.game.sky.now(server.game.clock, 60).storm
    alice.say("/weather auto")
    step(server, [alice, bob], 2)
    assert not server.game.sky.override


def test_the_host_can_teleport_to_a_player(
    server: Server, content: Content
) -> None:
    """/tp moves the host to another player; guests cannot."""
    server.host = "alice"
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob])
    players = {p.name: p for p in server.game.players.values()}
    players["bob"].body.x += 500
    bob.say("/tp alice")
    alice.say("/tp nobody")
    step(server, [alice, bob], 2)
    assert any("Only the host" in m.text for m in bob.chat)
    assert any(
        m.text.startswith("Nobody is called 'nobody'. Use /tp")
        for m in alice.chat
    )
    alice.say("/tp bob")
    step(server, [alice, bob], 2)
    assert players["alice"].body.x == pytest.approx(
        players["bob"].body.x, abs=8
    )


def test_the_host_can_clear_the_inventory(
    server: Server, content: Content
) -> None:
    """/clear empties the host's inventory; guests cannot."""
    server.host = "alice"
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob])
    players = {p.name: p for p in server.game.players.values()}
    assert any(players["bob"].inventory)
    bob.say("/clear")
    step(server, [alice, bob], 2)
    assert any(players["bob"].inventory)
    alice.say("/clear")
    step(server, [alice, bob], 2)
    assert not any(players["alice"].inventory)


def test_a_player_can_leave_the_bed(content: Content, server: Server) -> None:
    """Sleeping shows in snapshots and LeaveBed gets the player up."""
    from sch5n.game.daylight import DAY_SECONDS, START  # ruff: ignore[import-outside-top-level]

    alice = join(server, content)
    game = server.game
    player = game.players[alice.world.local_id if alice.world else 0]
    bed = (int(player.body.center[0] // 32) + 1, SURFACE - 1)
    game.tilemap.set(*bed, content.blocks.id_of("bed"))
    game.ticks = int(((0.0 - START) % 1) * DAY_SECONDS * game.config.tick_rate)
    assert game.sleep_in(player, bed)
    step(server, [alice], 2)
    assert alice.world is not None
    assert alice.world.players[alice.world.local_id].sleeping
    alice.leave_bed()
    step(server, [alice], 2)
    assert not alice.world.players[alice.world.local_id].sleeping


def test_a_bed_clicked_by_day_says_it_is_for_the_night(
    content: Content, server: Server
) -> None:
    """The spawn point is set at once, and a day click says when to sleep."""
    alice = join(server, content)
    game = server.game
    player = game.players[alice.world.local_id if alice.world else 0]
    bed = (int(player.body.center[0] // 32) + 1, SURFACE - 1)
    game.tilemap.set(*bed, content.blocks.id_of("bed"))
    game.ticks = 0
    assert not game.is_night()
    alice.open_chest(*bed)
    step(server, [alice], 2)
    told = [m.text for m in alice.chat if m.kind is ChatKind.SYSTEM]
    assert told[-1] == (
        "Your spawn point is set to this bed. You can sleep in it at night."
    )
    assert not player.sleeping


def test_a_dedicated_server_autosaves_while_it_runs(
    content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The run loop calls the autosave callback now and then."""
    from sch5n.server import __main__ as dedicated  # ruff: ignore[import-outside-top-level]

    monkeypatch.setattr(dedicated, "AUTOSAVE_SECONDS", 0.1)
    rate = 100
    server = Server(content, TileMap(content.blocks), GameSetup(), name="t")
    saves: list[int] = []
    dedicated.run(server, rate, 25, lambda: saves.append(len(saves)))
    assert len(saves) == 2  # ruff: ignore[magic-value-comparison]


def test_a_player_can_open_and_shut_a_door(
    content: Content, server: Server
) -> None:
    """Right clicking a door stack toggles all of it; chests are not opened."""
    alice = join(server, content)
    game = server.game
    player = game.players[alice.world.local_id if alice.world else 0]
    column = int(player.body.center[0] // 32) + 2
    shut = content.blocks.id_of("wooden_door")
    opened = content.blocks.id_of("wooden_door_open")
    for row in (SURFACE - 1, SURFACE - 2):
        game.tilemap.set(column, row, shut)
    alice.open_chest(column, SURFACE - 1)
    step(server, [alice], 2)
    assert game.tilemap.get(column, SURFACE - 1) == opened
    assert game.tilemap.get(column, SURFACE - 2) == opened
    assert not game.tilemap.is_solid(column, SURFACE - 1)
    alice.open_chest(column, SURFACE - 2)
    step(server, [alice], 2)
    assert game.tilemap.get(column, SURFACE - 1) == shut
    assert game.tilemap.is_solid(column, SURFACE - 2)


def test_a_door_does_not_shut_on_a_player(
    content: Content, server: Server
) -> None:
    """Someone standing in an open doorway keeps it open."""
    alice = join(server, content)
    game = server.game
    player = game.players[alice.world.local_id if alice.world else 0]
    column = int(player.body.center[0] // 32)
    row = int(player.body.center[1] // 32)
    open_door = content.blocks.id_of("wooden_door_open")
    game.tilemap.set(column, row, open_door)
    assert game.toggle_door(player, (column, row))
    assert game.tilemap.get(column, row) == open_door


def test_a_trapdoor_opens_into_a_hatch(
    content: Content, server: Server
) -> None:
    """Right clicking a trapdoor swaps it between solid and open."""
    alice = join(server, content)
    game = server.game
    player = game.players[alice.world.local_id if alice.world else 0]
    column = int(player.body.center[0] // 32) + 2
    shut = content.blocks.id_of("trapdoor")
    opened = content.blocks.id_of("trapdoor_open")
    game.tilemap.set(column, SURFACE - 1, shut)
    alice.open_chest(column, SURFACE - 1)
    step(server, [alice], 2)
    assert game.tilemap.get(column, SURFACE - 1) == opened
    assert not game.tilemap.is_solid(column, SURFACE - 1)


def test_a_server_that_goes_quiet_is_given_up_on(
    server: Server,
    content: Content,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A dead connection ends the game with a message, not a frozen world.

    A laptop that loses its network sends no goodbye, and the system takes
    many minutes to notice. The server speaks every tick, so a long silence
    is the end; a server that is only slow, or a big world coming in, is not.
    """
    session = join(server, content)
    clock = [time.monotonic()]
    monkeypatch.setattr(client_module, "monotonic", lambda: clock[0])
    session._heard = clock[0]  # ruff: ignore[private-member-access]
    # A hitch of the server, shorter than the limit: nothing happens.
    clock[0] += SILENCE_TIMEOUT - 1
    session.poll()
    assert session.state is SessionState.PLAYING
    # It speaks again, and the clock starts over.
    step(server, [session])
    clock[0] += SILENCE_TIMEOUT - 1
    session.poll()
    assert session.state is SessionState.PLAYING
    assert session.quiet_seconds == SILENCE_TIMEOUT - 1
    # Silence for longer than the limit.
    clock[0] += 2
    session.poll()
    assert session.state is SessionState.CLOSED
    assert session.quiet_seconds == 0
    assert session.error == SILENT
    assert "stopped answering" in describe_end(SILENT, joined=True)
    assert "stopped answering" in describe_end(SILENT, joined=False)


def test_a_connection_closed_during_a_long_pause_keeps_its_reason(
    server: Server,
    content: Content,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A client that did not poll for a while is told why it was dropped.

    After a suspend longer than the silence limit the server may have hung
    up on the client already; its reason must not be replaced by "the
    server stopped answering".
    """
    session = join(server, content)
    clock = [time.monotonic()]
    monkeypatch.setattr(client_module, "monotonic", lambda: clock[0])
    session._heard = clock[0]  # ruff: ignore[private-member-access]
    session.connection.close("Too slow to keep up")
    clock[0] += SILENCE_TIMEOUT + 5
    session.poll()
    assert session.state is SessionState.CLOSED
    assert session.error == "Too slow to keep up"


def test_a_player_whose_client_is_still_getting_the_world_cannot_be_hurt(
    server: Server, content: Content
) -> None:
    """The body at the spawn is safe until its client has sent an input.

    Over a slow link a big world takes many seconds to come in, and
    creatures would otherwise have a go at a body nobody can steer yet.
    """
    session = ClientSession(server.connect_local(), content, "slowpoke")
    server.step()
    world = session.world
    assert world is None  # the welcome is only read on the client's poll
    player = next(iter(server.game.players.values()))
    # A joined player that does something is not safe for long...
    for _ in range(WORLD_GRACE_TICKS):
        server.step()
    # ...but one whose client is still not playing is.
    for _ in range(SPAWN_SHIELD_TICKS * 3):
        server.step()
        assert not server.game.hurt_player(player, 100, "was slain")
    assert player.vitals.health > 0
    # Once its client plays, the shield runs out like after a respawn.
    session.poll()
    session.send_input(TickInput())
    step(server, [session], SPAWN_SHIELD_TICKS + 2)
    assert player.spawn_shield == 0
    assert server.game.hurt_player(player, 100, "was slain")


@pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX modes")
def test_a_folder_that_cannot_be_written_stops_the_server_at_the_start(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Worlds that could not be saved are told at once, not minutes in."""
    monkeypatch.setattr("sch5n.server.__main__.init_logging", lambda: None)

    def refuse(*_: object) -> None:
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr("sch5n.server.__main__.write_atomic", refuse)
    with (
        caplog.at_level(logging.ERROR, logger="sch5n"),
        pytest.raises(SystemExit) as stopped,
    ):
        server_main(["--no-lan", "--worlds-dir", str(tmp_path)])
    assert stopped.value.code == 1
    assert "Cannot save worlds in" in caplog.text
    assert "Permission denied" in caplog.text
    assert "--worlds-dir" in caplog.text
