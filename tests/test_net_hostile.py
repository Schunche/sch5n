# Copyright (c) 2026 Schunche
"""Hostile peers: a server or a client that sends what no game would."""

from __future__ import annotations

import contextlib
import json
import socket
import time
from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.game.config import MAX_NAME_LENGTH, MAX_SERVER_NAME
from sch5n.game.floating_item import FloatingItem
from sch5n.game.inventory import ItemStack
from sch5n.game.mobs import KINDS as MOB_KINDS
from sch5n.game.mobs import Mob
from sch5n.game.session import MAX_SIGN, GameSetup, TickInput
from sch5n.game.worldmap import MAX_WAYPOINT_NAME
from sch5n.net.client import (
    MAX_LINE,
    MAX_SPEAKER,
    ClientSession,
    SessionState,
)
from sch5n.net.connection import SocketConnection, frame, local_pair
from sch5n.net.protocol import (
    MAX_SERVER_FRAME,
    MAX_SNAPSHOT_CHUNKS,
    MAX_SNAPSHOT_SMALL,
    MAX_SNAPSHOT_THINGS,
    MAX_SNAPSHOT_TILES,
    MAX_WELCOME_CHUNKS,
    PROTOCOL_VERSION,
    ChatMessage,
    ChunkData,
    Hello,
    InputMessage,
    MapState,
    ProtocolError,
    Snapshot,
    Welcome,
    content_fingerprint,
    decode_chunks,
    decode_server_message,
    encode,
    encode_chunks,
)
from sch5n.server.server import GUARD_LOGGER, MAX_HANDSHAKES, Server
from sch5n.world.terrain import MAX_CY, MIN_CY, Terrain
from sch5n.world.tilemap import CHUNK_SIZE, TileMap
from tests.test_server import raw_client, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.game.content import Content

NOT_ASCII = "é"
JUNK_SIZE = 200
HOSTILE_SOCKETS = 40
REJOINS = 100
WIDE = 12
"""Chunk columns either side of the middle of the honest world."""
WIDE_WORLD = 300_000
CROWD = 1000
STALL_INPUTS = 200
"""Ten seconds of inputs, as a server that stalled gets them."""
LONG_STALL_INPUTS = 1500
"""Twenty-five seconds of inputs at 60 a second."""
FLOOD_INPUTS = 1000
FLOOD_TICKS = 10
PLAYERS = 2


@pytest.fixture
def server(content: Content) -> Iterator[Server]:
    """Run a server on a flat world.

    Yields:
        Server: The server, closed after the test.

    """
    running = Server(
        content, flat_world(content), GameSetup(seed=1, spawn=(0, 0))
    )
    yield running
    running.close()


def snapshot_json(**changes: object) -> bytes:
    """Write a snapshot, with some fields replaced.

    Returns:
        bytes: JSON; Python writes NaN and infinity as the bare words.

    """
    fields: dict[str, object] = {
        "type": "snapshot",
        "tick": 1,
        "wind": 0.0,
        "players": [],
        "items": [],
    }
    fields.update(changes)
    return json.dumps(fields).encode()


@pytest.mark.parametrize("number", [float("nan"), float("inf")])
def test_a_number_that_is_not_a_number_is_a_protocol_error(
    number: float,
) -> None:
    """Python's JSON reads NaN, which would crash a client's physics."""
    with pytest.raises(ProtocolError):
        decode_server_message(snapshot_json(wind=number))
    assert decode_server_message(snapshot_json(wind=1.5)).type == "snapshot"


def test_chunk_text_that_is_not_ascii_is_corrupt_data(
    content: Content,
) -> None:
    """Base64 of letters outside ASCII is a protocol error, not a crash."""
    chunk = ChunkData(x=0, y=0, blocks=NOT_ASCII * 4, variants="")
    with pytest.raises(ProtocolError):
        decode_chunks([chunk], TileMap(content.blocks))


def test_a_client_sent_a_bad_chunk_ends_the_session(content: Content) -> None:
    """The player is told why; the client does not crash."""
    client_end, server_end = local_pair()
    session = ClientSession(client_end, content, "x")
    server_end.send(
        Welcome(
            player_id=1,
            server_name="x",
            chunks=[ChunkData(x=0, y=0, blocks=NOT_ASCII, variants="")],
        )
    )
    session.poll()
    assert session.state is SessionState.CLOSED
    assert session.error


def test_a_server_name_is_cleaned_and_cut(content: Content) -> None:
    """The server picks it; the client shows it and remembers it."""
    client_end, server_end = local_pair()
    session = ClientSession(client_end, content, "x")
    server_end.send(
        Welcome(player_id=1, server_name="a\x00\n" * 100_000, chunks=[])
    )
    session.poll()
    assert session.world is not None
    assert len(session.world.server_name) <= MAX_SERVER_NAME
    assert "\x00" not in session.world.server_name


def test_random_bytes_from_sockets_never_cost_a_good_client(
    server: Server, content: Content
) -> None:
    """Hostile connections come and go; the player already in stays."""
    port = server.listen("127.0.0.1", 0, announce=False)
    good = ClientSession(server.connect_local(), content, "good")
    step(server, [good], 2)
    assert good.state is SessionState.PLAYING
    rng = np.random.default_rng(3)
    hello = frame(
        encode(
            Hello(
                protocol=PROTOCOL_VERSION,
                content=content_fingerprint(content),
                name="mallory",
            )
        )
    )
    for round_ in range(HOSTILE_SOCKETS):
        junk = rng.bytes(JUNK_SIZE)
        payloads = [
            junk,
            hello + junk,
            hello[: int(rng.integers(1, len(hello)))],
            frame(encode(InputMessage(seq=1))) * 50,
            frame(junk, compressed=True),
            b"\xff\xff\xff\xff" + junk,
            b"",
        ]
        with raw_client(port) as sock:
            with contextlib.suppress(OSError):
                sock.sendall(payloads[round_ % len(payloads)])
            step(server, [good], 2)
    step(server, [good], 5)
    assert good.state is SessionState.PLAYING
    assert server.player_count == 1


def test_a_chat_line_from_a_server_is_cut_to_what_can_be_shown(
    content: Content,
) -> None:
    """A megabyte of chat would stall every frame that draws it."""
    client_end, server_end = local_pair()
    session = ClientSession(client_end, content, "x")
    server_end.send(Welcome(player_id=1, server_name="x", chunks=[]))
    server_end.send(
        ChatMessage(sender="s" * 10**6, text="t" * 10**6, target="u" * 10**6)
    )
    server_end.send(ChatMessage(sender="Ann", text="hello"))
    session.poll()
    long, short = session.chat
    assert len(long.text) == MAX_LINE
    assert len(long.sender) == len(long.target) == MAX_SPEAKER
    assert (short.sender, short.text) == ("Ann", "hello")


def test_names_a_server_sends_are_bounded() -> None:
    """Names longer than the server allows make the message invalid."""
    long = "n" * (MAX_NAME_LENGTH + 1)
    player = {
        "id": 1,
        "name": long,
        "x": 0,
        "y": 0,
        "vx": 0,
        "vy": 0,
        "facing_left": False,
        "action": "idle",
    }
    with pytest.raises(ProtocolError):
        decode_server_message(snapshot_json(players=[player]))
    with pytest.raises(ProtocolError):
        decode_server_message(
            json.dumps({
                "type": "map_ping_event",
                "x": 1,
                "y": 2,
                "sender": long,
            }).encode()
        )
    player["name"] = long[:-1]
    assert decode_server_message(snapshot_json(players=[player]))


def test_texts_on_a_servers_map_and_signs_are_cut(content: Content) -> None:
    """Sign text and waypoint names are the length the game allows."""
    client_end, server_end = local_pair()
    session = ClientSession(client_end, content, "x")
    server_end.send(
        Welcome(
            player_id=1,
            server_name="x",
            chunks=[],
            signs=[(1, 2, "s" * 10**6)],
        )
    )
    server_end.send(MapState(waypoints=[(3, 4, "w" * 10**6), (5, 6, "\x00")]))
    session.poll()
    assert session.world is not None
    assert len(session.world.signs[1, 2]) == MAX_SIGN
    names = [w.name for w in session.world.inventory.waypoints]
    assert len(names[0]) == MAX_WAYPOINT_NAME
    assert names[1] == "Waypoint"


def test_sockets_that_never_speak_cannot_fill_the_server(
    server: Server, content: Content
) -> None:
    """Only so many connections wait to say hello; the rest are turned away."""
    port = server.listen("127.0.0.1", 0, announce=False)
    sockets = [raw_client(port) for _ in range(MAX_HANDSHAKES + 20)]
    try:
        step(server, [], 5)
        assert len(server.clients) == MAX_HANDSHAKES
        assert server.player_count == 0
    finally:
        for sock in sockets:
            sock.close()
    step(server, [], 5)
    assert not server.clients
    good = ClientSession(server.connect_local(), content, "good")
    step(server, [good], 3)
    assert good.state is SessionState.PLAYING


def test_a_stall_of_the_server_does_not_get_clients_kicked(
    server: Server, content: Content
) -> None:
    """Seconds of inputs arriving at once are not a flood; a flood is."""
    patient = ClientSession(server.connect_local(), content, "patient")
    flooder = ClientSession(server.connect_local(), content, "flooder")
    step(server, [patient, flooder], 3)
    for _ in range(STALL_INPUTS):
        patient.send_input(TickInput())
    step(server, [patient, flooder], 3)
    assert patient.state is SessionState.PLAYING
    # A client whose network was down for 25 seconds sends it all at once.
    for _ in range(LONG_STALL_INPUTS):
        patient.send_input(TickInput())
    step(server, [patient, flooder], 3)
    assert patient.state is SessionState.PLAYING
    for _ in range(FLOOD_TICKS):
        for _ in range(FLOOD_INPUTS):
            flooder.send_input(TickInput())
        step(server, [patient, flooder], 1)
    assert flooder.state is SessionState.CLOSED
    assert patient.state is SessionState.PLAYING


def test_a_client_that_joins_again_and_again_changes_nothing(
    server: Server, content: Content
) -> None:
    """Joining and leaving a hundred times leaves the player in."""
    good = ClientSession(server.connect_local(), content, "good")
    step(server, [good], 2)
    for index in range(REJOINS):
        guest = ClientSession(server.connect_local(), content, f"g{index % 3}")
        step(server, [good, guest], 2)
        guest.close()
        step(server, [good], 1)
    step(server, [good], 3)
    assert good.state is SessionState.PLAYING
    assert server.player_count == 1


@pytest.mark.guard_errors
def test_a_failure_in_one_clients_message_drops_only_that_client(
    server: Server,
    content: Content,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A bug a hostile client finds must not take the game down."""
    good = ClientSession(server.connect_local(), content, "good")
    bad = ClientSession(server.connect_local(), content, "bad")
    step(server, [good, bad], 3)
    assert server.player_count == PLAYERS

    def explode(*_: object) -> None:
        msg = "boom"
        raise RuntimeError(msg)

    monkeypatch.setattr(server, "_chat", explode)
    bad.say("hello")
    step(server, [good, bad], 3)
    assert bad.state is SessionState.CLOSED
    assert good.state is SessionState.PLAYING
    assert server.player_count == 1
    # The failure is logged with its traceback, not swallowed.
    (record,) = [r for r in caplog.records if r.name == GUARD_LOGGER.name]
    assert record.exc_info is not None
    assert record.levelname == "ERROR"


@pytest.mark.guard_errors
def test_a_failure_in_one_players_step_drops_only_that_player(
    server: Server,
    content: Content,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The same for what a player's input does to the world."""
    good = ClientSession(server.connect_local(), content, "good")
    bad = ClientSession(server.connect_local(), content, "bad")
    step(server, [good, bad], 3)
    bad_id = next(c.player_id for c in server.clients if c.name == "bad")
    real = server.game.step_player

    def explode(player_id: int, inp: TickInput) -> None:
        if player_id == bad_id:
            msg = "boom"
            raise RuntimeError(msg)
        real(player_id, inp)

    monkeypatch.setattr(server.game, "step_player", explode)
    good.send_input(TickInput())
    bad.send_input(TickInput())
    step(server, [good, bad], 3)
    assert bad.state is SessionState.CLOSED
    assert good.state is SessionState.PLAYING
    assert server.player_count == 1
    # The failure is logged with its traceback, not swallowed.
    (record,) = [r for r in caplog.records if r.name == GUARD_LOGGER.name]
    assert record.exc_info is not None
    assert record.levelname == "ERROR"


def test_a_snapshot_or_welcome_with_millions_of_entries_is_refused() -> None:
    """Lists are bounded, against a client building millions of objects."""
    tile = [0, 0, 1, 0]
    for field, entry, limit in (
        ("tiles", tile, MAX_SNAPSHOT_TILES),
        ("walls", tile[:3], MAX_SNAPSHOT_TILES),
        ("damage", [0, 0, 1.0], MAX_SNAPSHOT_SMALL),
        ("signs", [0, 0, "x"], MAX_SNAPSHOT_SMALL),
    ):
        assert decode_server_message(snapshot_json(**{field: [entry] * limit}))
        with pytest.raises(ProtocolError):
            decode_server_message(
                snapshot_json(**{field: [entry] * (limit + 1)})
            )
    with pytest.raises(ProtocolError):
        decode_server_message(snapshot_json(items=[{}] * 3))
    chunk = ChunkData(x=0, y=0, blocks="", variants="").model_dump()
    with pytest.raises(ProtocolError):
        decode_server_message(
            snapshot_json(chunks=[chunk] * (MAX_SNAPSHOT_CHUNKS + 1))
        )
    welcome = {
        "type": "welcome",
        "player_id": 1,
        "server_name": "x",
        "chunks": [chunk] * (MAX_WELCOME_CHUNKS + 1),
    }
    with pytest.raises(ProtocolError):
        decode_server_message(json.dumps(welcome).encode())
    welcome["chunks"] = [chunk] * MAX_WELCOME_CHUNKS
    assert decode_server_message(json.dumps(welcome).encode())


def test_a_hostile_server_with_too_many_entries_ends_the_session(
    content: Content,
) -> None:
    """Over a real socket the player is told of the invalid message."""
    with socket.create_server(("127.0.0.1", 0)) as listener:
        ours = socket.create_connection(listener.getsockname())
        theirs, _ = listener.accept()
    with ours, theirs:
        session = ClientSession(
            SocketConnection(ours, decode_server_message, MAX_SERVER_FRAME),
            content,
            "x",
        )
        welcome = Welcome(player_id=1, server_name="x", chunks=[])
        theirs.sendall(frame(encode(welcome)))
        theirs.sendall(
            frame(
                snapshot_json(tiles=[[0, 0, 1, 0]] * (MAX_SNAPSHOT_TILES + 1))
            )
        )
        deadline = time.monotonic() + 5
        while session.state is not SessionState.CLOSED:
            assert time.monotonic() < deadline
            session.poll()
        assert session.error


def test_what_an_honest_server_sends_stays_far_under_the_caps(
    server: Server, content: Content
) -> None:
    """A big world of generated land and a crowd of creatures fit."""
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, 1)
    for cx in range(-WIDE, WIDE):
        for cy in range(MIN_CY, MAX_CY + 1):
            tilemap.ensure(cx, cy)
    chunks = encode_chunks(tilemap)
    # Even with every row of every column filled
    # the cap allows a world over 300,000 tiles wide.
    rows = MAX_CY - MIN_CY + 1
    assert 0 < len(chunks) <= 2 * WIDE * rows
    assert MAX_WELCOME_CHUNKS // rows * CHUNK_SIZE > WIDE_WORLD
    big = Welcome(player_id=1, server_name="x", chunks=chunks)
    back = decode_server_message(encode(big))
    assert isinstance(back, Welcome)
    assert len(back.chunks) == len(chunks)
    # A crowd: a thousand creatures and as many dropped items.
    kind = MOB_KINDS["slime"]
    for number in range(CROWD):
        server.game.mobs[number] = Mob(kind, (number, 0.0))
    for _ in range(CROWD):
        server.game.drop(ItemStack(content.items["stick"], 1), (0, 0))
    snapshot = server._snapshot()  # ruff: ignore[private-member-access]
    assert len(snapshot.mobs) == CROWD
    heard = decode_server_message(encode(snapshot))
    assert isinstance(heard, Snapshot)
    assert len(heard.mobs) == CROWD


def test_more_than_the_caps_of_honest_things_is_sent_over_ticks_not_refused(
    server: Server, content: Content
) -> None:
    """A mass change or a pile of drops must not stop the server.

    Each list of a snapshot is bounded; what does not fit is clipped (a
    creature, a drop) or waits for the next tick (a tile, a chunk), and
    nobody is kicked for it.
    """
    session = ClientSession(server.connect_local(), content, "alice")
    server.step()
    session.poll()
    game = server.game
    stick = content.items["stick"]
    for _ in range(MAX_SNAPSHOT_THINGS + 5):
        game.floating_items.append(FloatingItem(ItemStack(stick, 1), (0, 0)))
    dirt = content.blocks.id_of("dirt")
    columns = MAX_SNAPSHOT_TILES // 20 + 10
    for x in range(columns):
        for y in range(-20, 0):
            game.tilemap.set(x + 100, y, dirt)
    total = columns * 20
    assert total > MAX_SNAPSHOT_TILES
    first = server._snapshot()  # ruff: ignore[private-member-access]
    assert len(first.items) == MAX_SNAPSHOT_THINGS
    assert len(first.tiles) == MAX_SNAPSHOT_TILES
    assert decode_server_message(encode(first))
    second = server._snapshot()  # ruff: ignore[private-member-access]
    assert len(first.tiles) + len(second.tiles) == total
    assert decode_server_message(encode(second))
