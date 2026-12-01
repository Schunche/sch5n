# Copyright (c) 2026 Schunche
"""Playing over Steam networking, with a fake Steam network."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

import pytest

from sch5n.net import steam as steam_net
from sch5n.net.client import ClientSession, SessionState
from sch5n.net.protocol import Hello, decode_client_message
from sch5n.net.steam import MAX_CHUNK, SteamHub, SteamListener
from sch5n.server.server import Server
from tests.test_server import SETUP, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content

HOST = 1001
ALICE = 2002
BOB = 3003
STRANGER = 4004


class FakeSteamNetwork:
    """Steam's servers: delivers messages between `FakePeer`s."""

    def __init__(self) -> None:
        """Start with nobody."""
        self.peers: dict[int, FakePeer] = {}

    def join(self, steam_id: int) -> FakePeer:
        """Sign a user in.

        Returns:
            FakePeer: Their end.

        """
        peer = FakePeer(self, steam_id)
        self.peers[steam_id] = peer
        return peer


class FakePeer:
    """One user's `PeerNetwork`, like `ISteamNetworkingMessages`.

    A user's messages wait until the receiver accepts the session, unless
    the receiver talked first, as in Steam.
    """

    def __init__(self, network: FakeSteamNetwork, steam_id: int) -> None:
        """Sign in as `steam_id`."""
        self.network = network
        self.steam_id = steam_id
        self.inbox: list[tuple[int, int, bytes]] = []
        self.waiting: dict[int, list[tuple[int, bytes]]] = defaultdict(list)
        """Messages of sessions not accepted yet, by sender."""
        self.sessions: set[int] = set()
        self.requests: list[int] = []
        self.failures: list[tuple[int, str]] = []
        self.room: int | None = None
        """Messages Steam takes before its buffer is full, `None` for
        no limit. Refilled by `receive_messages`, like time passing."""
        self.room_per_poll: int | None = None
        self.sent = 0

    def send_message(self, peer: int, channel: int, data: bytes) -> bool:
        """Deliver a message, unless the buffer is full.

        Returns:
            bool: Whether it was taken.

        """
        if self.room is not None:
            if self.room <= 0:
                return False
            self.room -= 1
        self.sent += 1
        self.sessions.add(peer)
        receiver = self.network.peers[peer]
        if self.steam_id in receiver.sessions:
            receiver.inbox.append((self.steam_id, channel, data))
        else:
            if self.steam_id not in receiver.waiting:
                receiver.requests.append(self.steam_id)
            receiver.waiting[self.steam_id].append((channel, data))
        return True

    def receive_messages(self, channel: int) -> list[tuple[int, bytes]]:
        """Take what arrived on `channel`.

        Returns:
            list: `(sender, data)` pairs.

        """
        self.room = self.room_per_poll
        taken = [(s, d) for s, c, d in self.inbox if c == channel]
        self.inbox = [m for m in self.inbox if m[1] != channel]
        return taken

    def accept_session(self, peer: int) -> None:
        """Let `peer`'s waiting messages through."""
        self.sessions.add(peer)
        for channel, data in self.waiting.pop(peer, []):
            self.inbox.append((peer, channel, data))

    def take_session_requests(self) -> list[int]:
        """Take who wants to talk.

        Returns:
            list[int]: Their Steam ids.

        """
        requests, self.requests = self.requests, []
        return requests

    def take_session_failures(self) -> list[tuple[int, str]]:
        """Take the broken sessions.

        Returns:
            list: `(peer, reason)` pairs.

        """
        failures, self.failures = self.failures, []
        return failures


@pytest.fixture
def steam_network() -> FakeSteamNetwork:
    """Make a fake Steam network.

    Returns:
        FakeSteamNetwork: The network.

    """
    return FakeSteamNetwork()


def host_server(
    content: Content, peer: FakePeer, allowed: set[int]
) -> tuple[Server, SteamHub]:
    """Host a game that lets `allowed` users in over Steam.

    Returns:
        tuple: The server and its hub.

    """
    server = Server(content, flat_world(content), SETUP, name="steam")
    hub = SteamHub(peer)
    server.add_acceptor(SteamListener(hub, allowed.__contains__))
    return server, hub


def join_over_steam(
    server: Server, content: Content, peer: FakePeer, name: str
) -> ClientSession:
    """Join the host over Steam and step until welcomed.

    Returns:
        ClientSession: The session.

    """
    session = ClientSession(SteamHub(peer).connect(HOST), content, name)
    for _ in range(20):
        step(server, [session])
        if session.state is not SessionState.JOINING:
            break
    return session


def test_friends_play_over_steam(
    content: Content, steam_network: FakeSteamNetwork
) -> None:
    """Friends join over Steam, see each other, and hear when it ends."""
    host = steam_network.join(HOST)
    server, _ = host_server(content, host, {ALICE, BOB})
    alice = join_over_steam(
        server, content, steam_network.join(ALICE), "alice"
    )
    bob = join_over_steam(server, content, steam_network.join(BOB), "bob")
    assert alice.state is SessionState.PLAYING
    assert bob.state is SessionState.PLAYING
    step(server, [alice, bob], 3)
    assert alice.world is not None
    assert len(alice.world.players) == len([alice, bob])
    # The welcome carries the world, so it spans many Steam messages.
    assert host.sent > len([alice, bob])

    server.close()
    step(server, [alice, bob], 2)
    assert alice.state is SessionState.CLOSED
    assert alice.error == "The server closed"
    assert bob.error == "The server closed"


def test_leaving_frees_the_player(
    content: Content, steam_network: FakeSteamNetwork
) -> None:
    """A friend who leaves is gone from the host's game."""
    server, _ = host_server(content, steam_network.join(HOST), {ALICE})
    alice = join_over_steam(
        server, content, steam_network.join(ALICE), "alice"
    )
    assert server.player_count == 1
    alice.close()
    step(server, [], 2)
    assert server.player_count == 0


def test_strangers_are_ignored(
    content: Content,
    steam_network: FakeSteamNetwork,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only users the host allows, like lobby members, get in."""
    monkeypatch.setattr(steam_net, "SESSION_WAIT", 0.0)
    host = steam_network.join(HOST)
    server, _ = host_server(content, host, {ALICE})
    stranger = steam_network.join(STRANGER)
    session = ClientSession(
        SteamHub(stranger).connect(HOST), content, "mallory"
    )
    step(server, [session], 5)
    assert session.state is SessionState.JOINING
    assert server.clients == []
    assert STRANGER not in host.sessions


def test_full_send_buffer_is_retried(
    content: Content, steam_network: FakeSteamNetwork
) -> None:
    """Data Steam has no room for is sent on later ticks, in order."""
    host = steam_network.join(HOST)
    host.room_per_poll = 1
    server, _ = host_server(content, host, {ALICE})
    alice = join_over_steam(
        server, content, steam_network.join(ALICE), "alice"
    )
    for _ in range(500):
        if alice.state is not SessionState.JOINING:
            break
        step(server, [alice])
    assert alice.state is SessionState.PLAYING


def test_lost_connection_closes_with_the_reason(
    content: Content, steam_network: FakeSteamNetwork
) -> None:
    """When Steam gives up on a friend, their session ends with why."""
    host = steam_network.join(HOST)
    server, _ = host_server(content, host, {ALICE})
    alice_peer = steam_network.join(ALICE)
    alice = join_over_steam(server, content, alice_peer, "alice")
    alice_peer.failures.append((HOST, "Lost the connection through Steam"))
    step(server, [alice])
    assert alice.state is SessionState.CLOSED
    assert alice.error == "Lost the connection through Steam"


def test_joining_again_on_the_same_session(
    content: Content, steam_network: FakeSteamNetwork
) -> None:
    """A friend who rejoins gets in, though Steam sends no new request."""
    server, _ = host_server(content, steam_network.join(HOST), {ALICE})
    alice_peer = steam_network.join(ALICE)
    first = join_over_steam(server, content, alice_peer, "alice")
    first.close()
    step(server, [], 2)
    again = join_over_steam(server, content, alice_peer, "alice")
    assert again.state is SessionState.PLAYING
    assert server.player_count == 1


def test_stream_framing(steam_network: FakeSteamNetwork) -> None:
    """Frames are cut into tagged chunks and put back together."""
    alice = steam_network.join(ALICE)
    host = steam_network.join(HOST)
    host_hub = SteamHub(host)
    host_hub.listen(lambda _: True, decode_client_message, 1 << 20)
    connection = SteamHub(alice).connect(HOST)
    big = "x" * 30
    connection.send(Hello(protocol=1, content=big * 5000, name="alice"))
    connection.close("bye now")
    accepted = host_hub.accept()
    assert len(accepted) == 1
    server_end = accepted[0]
    messages = server_end.receive()
    assert len(messages) == 1
    assert isinstance(messages[0], Hello)
    assert server_end.closed
    assert server_end.reason == "bye now"
    assert alice.sent > len(big) * 5000 // MAX_CHUNK


def steam_ids_seen(session: ClientSession) -> dict[str, int]:
    """Read the Steam ids a client was told, by player name.

    Returns:
        dict[str, int]: The ids.

    """
    world = session.world
    assert world is not None
    return {
        world.players[player_id].name: steam_id
        for player_id, steam_id in world.roster.steam_ids.items()
    }


def test_steam_ids_are_only_believed_when_steam_vouches(
    content: Content, steam_network: FakeSteamNetwork
) -> None:
    """The host's own id and ids of Steam connections reach everyone.

    A player joining over Steam is known by the connection, whatever id
    it claims, so nobody can wear a friend's nickname.
    """
    host = steam_network.join(HOST)
    server, _ = host_server(content, host, {ALICE})
    own = ClientSession(server.connect_local(), content, "host", HOST)
    alice = ClientSession(
        SteamHub(steam_network.join(ALICE)).connect(HOST),
        content,
        "alice",
        BOB,
    )
    step(server, [own, alice], 20)
    assert alice.state is SessionState.PLAYING
    assert steam_ids_seen(own) == {"host": HOST, "alice": ALICE}
    assert steam_ids_seen(alice) == {"host": HOST, "alice": ALICE}
    server.close()
