# Copyright (c) 2026 Schunche
"""Hostile peers: a server or a client that sends what no game would."""

from __future__ import annotations

import contextlib
import json
from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.game.config import MAX_NAME_LENGTH, MAX_SERVER_NAME
from sch5n.game.session import MAX_SIGN, GameSetup, TickInput
from sch5n.game.worldmap import MAX_WAYPOINT_NAME
from sch5n.net.client import (
    MAX_LINE,
    MAX_SPEAKER,
    ClientSession,
    SessionState,
)
from sch5n.net.connection import frame, local_pair
from sch5n.net.protocol import (
    PROTOCOL_VERSION,
    ChatMessage,
    ChunkData,
    Hello,
    InputMessage,
    MapState,
    ProtocolError,
    Welcome,
    content_fingerprint,
    decode_chunks,
    decode_server_message,
    encode,
)
from sch5n.server.server import MAX_HANDSHAKES, Server
from sch5n.world.tilemap import TileMap
from tests.test_server import raw_client, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.game.content import Content

NOT_ASCII = "é"
JUNK_SIZE = 200
HOSTILE_SOCKETS = 40
REJOINS = 100
STALL_INPUTS = 200
"""Ten seconds of inputs, as a server that stalled gets them."""
FLOOD_INPUTS = 1000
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
    for _ in range(FLOOD_INPUTS):
        flooder.send_input(TickInput())
    step(server, [patient, flooder], 3)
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


def test_a_failure_in_one_clients_message_drops_only_that_client(
    server: Server,
    content: Content,
    monkeypatch: pytest.MonkeyPatch,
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


def test_a_failure_in_one_players_step_drops_only_that_player(
    server: Server,
    content: Content,
    monkeypatch: pytest.MonkeyPatch,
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
