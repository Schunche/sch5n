# Copyright (c) 2026 Schunche
"""Game traffic over Steam networking, for playing with Steam friends.

Steam finds a way between two players by itself (NAT traversal, and
Valve's relays when that fails), so nobody forwards ports. Peers are
Steam ids. The game's frames are cut into reliable Steam messages on one
channel, which Steam delivers in order, so the stream reads like TCP.

Each Steam message starts with one byte: `OPEN` starts a connection,
`DATA` carries part of the stream, `BYE` ends it, with the reason after
it.

Nothing here needs Steam itself: it talks to a `PeerNetwork`, which the
client's Steam integration provides, and tests fake.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, cast

from sch5n.log.logger import LOGGER
from sch5n.net.connection import (
    MAX_PENDING_OUTPUT,
    Connection,
    Framer,
)
from sch5n.net.protocol import (
    MAX_CLIENT_FRAME,
    MAX_SERVER_FRAME,
    decode_client_message,
    decode_server_message,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from pydantic import BaseModel

    from sch5n.net.protocol import ClientMessage, ServerMessage

CHANNEL = 0
"""The Steam channel game traffic uses."""
OPEN = 0
DATA = 1
BYE = 2
MAX_CHUNK = 64 * 1024
"""Most stream bytes per Steam message. Steam takes up to 512 KiB, but
smaller messages leave room in its send buffer."""
MAX_REASON = 200
"""Longest goodbye reason sent, in bytes."""
SESSION_WAIT = 10.0
"""Seconds a session request from someone not allowed in yet is kept,
in case Steam tells about them joining the lobby a bit later."""


class PeerNetwork(Protocol):
    """Messages between Steam users (`ISteamNetworkingMessages`)."""

    def send_message(self, peer: int, channel: int, data: bytes) -> bool:
        """Send one reliable message.

        Returns:
            bool: Whether Steam took it. `False` when its send buffer is
            full, so the caller tries again later.

        """
        ...

    def receive_messages(self, channel: int) -> list[tuple[int, bytes]]:
        """Take the messages that arrived, as `(sender, data)`."""
        ...

    def accept_session(self, peer: int) -> None:
        """Let a user who wants to talk send messages."""
        ...

    def take_session_requests(self) -> list[int]:
        """Users who want to start talking, since the last call."""
        ...

    def take_session_failures(self) -> list[tuple[int, str]]:
        """Users the connection to broke, with why, since the last call."""
        ...


class SteamConnection[Out: BaseModel, In: BaseModel](Connection[Out, In]):
    """Length prefixed frames to one Steam user, through a `SteamHub`."""

    def __init__(
        self,
        hub: SteamHub,
        peer: int,
        decode: Callable[[bytes], In],
        max_frame: int,
        *,
        opening: bool = False,
    ) -> None:
        """Talk to `peer`. Made by `SteamHub`.

        An `opening` connection starts by telling the peer, like a client.
        """
        super().__init__()
        self._hub = hub
        self.peer = peer
        self._framer: Framer[Out, In] = Framer(decode, max_frame)
        self._output = bytearray()
        self._ended: str | None = None
        """Why the peer ended the connection, once it did."""
        self._opening = opening
        """Whether `OPEN` still has to be sent."""

    @property
    def address(self) -> str:
        """The peer's Steam id."""
        return f"steam:{self.peer}"

    @property
    def steam_peer(self) -> int | None:
        """The peer's Steam id, which Steam checked."""
        return self.peer

    @property
    def arriving(self) -> tuple[int, int] | None:
        """How much of the message being received is here, and its size."""
        return self._framer.arriving

    def send(self, message: Out) -> None:
        """Queue a message and try to send it."""
        if self.closed:
            return
        self._output += self._framer.pack(message)
        if len(self._output) > MAX_PENDING_OUTPUT:
            self._fail("Too slow to keep up")
            return
        self.flush()

    def compress(self) -> None:
        """Compress every message sent from now on."""
        self._framer.compress()

    def flush(self) -> None:
        """Hand queued data to Steam, as much as it takes right now."""
        network = self._hub.network
        if self._opening and not self.closed:
            if not network.send_message(self.peer, CHANNEL, bytes((OPEN,))):
                return
            self._opening = False
        while self._output and not self.closed:
            chunk = bytes(self._output[:MAX_CHUNK])
            if not network.send_message(
                self.peer, CHANNEL, bytes((DATA,)) + chunk
            ):
                return
            del self._output[: len(chunk)]

    def feed(self, data: bytes) -> None:
        """Take one Steam message from the peer. Called by the hub."""
        if self._ended is not None or not data:
            return
        if data[0] == DATA:
            self._framer.input += data[1:]
        elif data[0] == BYE:
            reason = data[1:].decode("utf-8", "replace")
            self._ended = reason or "Disconnected"

    def lost(self, reason: str) -> None:
        """Steam gave up on the peer. Called by the hub."""
        if self._ended is None:
            self._ended = reason

    def receive(self) -> list[In]:
        """Parse every complete frame that arrived.

        Returns:
            list[In]: The messages, oldest first.

        """
        if self.closed:
            return []
        self._hub.poll()
        messages, error = self._framer.take()
        if error is not None:
            self._fail(error)
        elif self._ended is not None:
            self._hub.forget(self)  # type: ignore[arg-type]
            super().close(self._ended)
        return messages

    def _fail(self, reason: str) -> None:
        LOGGER.debug("Connection to %s closed: %s", self.address, reason)
        self._output.clear()
        self.close(reason)

    def close(self, reason: str = "") -> None:
        """Send what is queued and a goodbye, then stop listening.

        Steam keeps delivering the reliable messages after this.
        """
        if self.closed:
            return
        self.flush()
        if self._ended is None and not self._opening:
            if self._output:
                LOGGER.debug("Could not finish sending to %s", self.address)
            bye = bytes((BYE,)) + reason.encode()[:MAX_REASON]
            self._hub.network.send_message(self.peer, CHANNEL, bye)
        self._output.clear()
        self._hub.forget(self)  # type: ignore[arg-type]
        super().close(reason)


class SteamHub:
    """Hands the Steam messages that arrive to their connections.

    One per game: Steam delivers every user's messages together.
    """

    def __init__(self, network: PeerNetwork) -> None:
        """Use `network` for every connection."""
        self.network = network
        self._connections: dict[
            int, SteamConnection[BaseModel, BaseModel]
        ] = {}
        self._listen: _Listening | None = None
        self._requests: dict[int, float] = {}
        """Session requests not allowed yet, by when they came."""
        self._new: list[SteamConnection[BaseModel, BaseModel]] = []

    def connect(
        self, peer: int
    ) -> SteamConnection[ClientMessage, ServerMessage]:
        """Start talking to `peer`, like a client joining its host.

        Steam sets up the connection with the first message.

        Returns:
            SteamConnection: The connection.

        """
        old = self._connections.pop(peer, None)
        if old is not None:
            old.close("Replaced")
        connection: SteamConnection[ClientMessage, ServerMessage] = (
            SteamConnection(
                self,
                peer,
                decode_server_message,
                MAX_SERVER_FRAME,
                opening=True,
            )
        )
        self._connections[peer] = connection  # type: ignore[assignment]
        connection.flush()
        return connection

    def listen(
        self,
        allow: Callable[[int], bool],
        decode: Callable[[bytes], BaseModel],
        max_frame: int,
    ) -> None:
        """Accept users `allow` lets in, like a host. See `accept`."""
        self._listen = _Listening(allow, decode, max_frame)

    def stop_listening(self) -> None:
        """Accept nobody new. Connected users stay."""
        self._listen = None
        self._requests.clear()
        self._new.clear()

    @property
    def listening(self) -> bool:
        """Whether new users are accepted."""
        return self._listen is not None

    def accept(self) -> list[SteamConnection[BaseModel, BaseModel]]:
        """Take the users that connected since the last call.

        Returns:
            list[SteamConnection]: Their connections.

        """
        self.poll()
        new, self._new = self._new, []
        return new

    def forget(
        self, connection: SteamConnection[BaseModel, BaseModel]
    ) -> None:
        """Stop handing messages to a closed connection."""
        if self._connections.get(connection.peer) is connection:
            del self._connections[connection.peer]

    def poll(self) -> None:
        """Hand everything that arrived to its connection."""
        self._answer_requests()
        network = self.network
        for peer, reason in network.take_session_failures():
            connection = self._connections.get(peer)
            if connection is not None:
                connection.lost(reason)
        for peer, data in network.receive_messages(CHANNEL):
            if data[:1] == bytes((OPEN,)):
                # A new connection, maybe on a Steam session that is
                # still open and so sent no request.
                self._admit(peer)
                continue
            connection = self._connections.get(peer)
            if connection is not None:
                connection.feed(data)

    def _answer_requests(self) -> None:
        """Accept the Steam sessions of users who may connect."""
        network = self.network
        now = time.monotonic()
        for peer in network.take_session_requests():
            self._requests.setdefault(peer, now)
        listen = self._listen
        for peer, since in list(self._requests.items()):
            if peer in self._connections or (
                listen is not None and listen.allow(peer)
            ):
                network.accept_session(peer)
            elif listen is not None and now - since <= SESSION_WAIT:
                continue
            else:
                LOGGER.info("Ignored a connection from steam:%s", peer)
            del self._requests[peer]

    def _admit(
        self, peer: int
    ) -> SteamConnection[BaseModel, BaseModel] | None:
        listen = self._listen
        if listen is None or not listen.allow(peer):
            return None
        old = self._connections.get(peer)
        if old is not None:
            old.lost("Connected again")
            self.forget(old)
        connection: SteamConnection[BaseModel, BaseModel] = SteamConnection(
            self, peer, listen.decode, listen.max_frame
        )
        self._connections[peer] = connection
        self._new.append(connection)
        LOGGER.info("Connection from %s", connection.address)
        return connection


@dataclass(frozen=True, slots=True)
class _Listening:
    allow: Callable[[int], bool]
    decode: Callable[[bytes], BaseModel]
    max_frame: int


class SteamListener:
    """Lets Steam users join a server: see `Server.add_acceptor`."""

    def __init__(self, hub: SteamHub, allow: Callable[[int], bool]) -> None:
        """Accept the users `allow` lets in, through `hub`."""
        self._hub = hub
        hub.listen(allow, decode_client_message, MAX_CLIENT_FRAME)

    def accept(self) -> list[Connection[ServerMessage, ClientMessage]]:
        """Take the users that connected since the last call.

        Returns:
            list[Connection]: Their connections.

        """
        return cast(
            "list[Connection[ServerMessage, ClientMessage]]",
            self._hub.accept(),
        )

    def close(self) -> None:
        """Accept nobody new."""
        self._hub.stop_listening()
