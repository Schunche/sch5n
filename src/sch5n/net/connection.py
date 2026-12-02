# Copyright (c) 2026 Schunche
"""Message transports: in memory for single player, TCP for multiplayer.

Connections never block and never raise on a broken peer: `receive`
returns what arrived and marks the connection closed, with a reason,
when the peer left or misbehaved.
"""

from __future__ import annotations

import errno
import os
import socket
import threading
import time
import zlib
from collections import deque
from dataclasses import dataclass, fields
from typing import TYPE_CHECKING

import numpy as np

from sch5n.log.logger import LOGGER
from sch5n.net.protocol import ProtocolError, encode

if TYPE_CHECKING:
    from collections.abc import Callable

    from pydantic import BaseModel

HEADER_SIZE = 4
"""Every frame starts with its length as a big endian uint32."""
RECEIVE_SIZE = 65536
MAX_PENDING_OUTPUT = 64 * 1024 * 1024
"""A peer that lets this much pile up is too slow and gets dropped."""
CLOSE_FLUSH_TIMEOUT = 1.0
"""Seconds to finish sending when closing, for the goodbye message."""
LINGER_TIMEOUT = 2.0
"""Seconds a closed connection waits for its peer to hang up too."""


LAG_VARIABLE = "SCH5N_LAG"
"""Environment variable that delays what this process sends over the
network, for testing: milliseconds, optionally with a random extra of up
to a second number, like `150` or `150,50`."""


@dataclass(frozen=True, slots=True)
class FakeLag:
    """A pretend slow network: every frame waits before it goes out."""

    delay: float
    """Seconds every frame waits."""
    jitter: float = 0.0
    """Most seconds of random extra wait. Frames stay in order."""

    @classmethod
    def from_environment(cls) -> FakeLag | None:
        """Read `SCH5N_LAG`.

        Returns:
            FakeLag | None: The lag, `None` when the variable is unset or
            not understood.

        """
        text = os.environ.get(LAG_VARIABLE, "").strip()
        if not text:
            return None
        try:
            parts = [float(part) / 1000 for part in text.split(",")]
        except ValueError:
            parts = []
        if not parts or len(parts) > len(fields(cls)) or min(parts) < 0:
            LOGGER.warning("Ignoring %s=%r", LAG_VARIABLE, text)
            return None
        LOGGER.info("Pretending the network is slow: %s ms", text)
        return cls(*parts)


COMPRESSED = 1 << 31
"""Header bit of a frame whose message is a piece of the compressed
stream. The rest of the header is the length."""


def frame(data: bytes, *, compressed: bool = False) -> bytes:
    """Put the length header in front of one encoded message.

    Returns:
        bytes: The header and the message.

    """
    header = len(data) | (COMPRESSED if compressed else 0)
    return header.to_bytes(HEADER_SIZE, "big") + data


def _deflater() -> Callable[[bytes], bytes]:
    """Compress messages as one stream, each flushed on its own.

    Consecutive snapshots look much alike, so a stream compresses them far
    better than compressing each alone.

    Returns:
        Callable: Compresses one message.

    """
    stream = zlib.compressobj()

    def deflate(data: bytes) -> bytes:
        return stream.compress(data) + stream.flush(zlib.Z_SYNC_FLUSH)

    return deflate


def _inflater(max_frame: int) -> Callable[[bytes], bytes]:
    """Undo `_deflater`, never unpacking more than `max_frame` bytes.

    Returns:
        Callable: Decompresses one message.

    """
    stream = zlib.decompressobj()

    def inflate(data: bytes) -> bytes:
        try:
            out = stream.decompress(data, max_frame + 1)
        except zlib.error as error:
            msg = f"Invalid compressed message: {error}"
            raise ProtocolError(msg) from error
        if len(out) > max_frame or stream.unconsumed_tail:
            msg = "Message too large"
            raise ProtocolError(msg)
        return out

    return inflate


class Framer[Out: BaseModel, In: BaseModel]:
    """Turns messages into frames and a received byte stream into messages.

    Frames are uncompressed until `compress` is called. Received frames
    say themselves whether they are compressed, so each side decides only
    for what it sends.
    """

    def __init__(self, decode: Callable[[bytes], In], max_frame: int) -> None:
        """Parse with `decode`; larger frames are a protocol error."""
        self.input = bytearray()
        """Received bytes not parsed yet."""
        self._decode = decode
        self._max_frame = max_frame
        self._deflate: Callable[[bytes], bytes] | None = None
        self._inflate: Callable[[bytes], bytes] | None = None

    def compress(self) -> None:
        """Compress every frame from now on."""
        if self._deflate is None:
            self._deflate = _deflater()

    def pack(self, message: Out) -> bytes:
        """Encode one message as a frame.

        Returns:
            bytes: The frame.

        """
        data = encode(message)
        if self._deflate is None:
            return frame(data)
        return frame(self._deflate(data), compressed=True)

    @property
    def arriving(self) -> tuple[int, int] | None:
        """The frame that is only partly here: bytes of it, and its size.

        `None` when every byte received belongs to a frame already taken.
        """
        buffer = self.input
        if len(buffer) < HEADER_SIZE:
            return None
        size = int.from_bytes(buffer[:HEADER_SIZE], "big") & ~COMPRESSED
        return min(len(buffer) - HEADER_SIZE, size), size

    def take(self) -> tuple[list[In], str | None]:
        """Cut every complete frame off the input and parse it.

        An incomplete frame at the end stays for later.

        Returns:
            tuple: The messages, oldest first, and why the stream is
            broken, `None` while it is fine.

        """
        buffer = self.input
        messages: list[In] = []
        while len(buffer) >= HEADER_SIZE:
            header = int.from_bytes(buffer[:HEADER_SIZE], "big")
            size = header & ~COMPRESSED
            if size > self._max_frame:
                return messages, "Message too large"
            end = HEADER_SIZE + size
            if len(buffer) < end:
                break
            data = bytes(buffer[HEADER_SIZE:end])
            del buffer[:end]
            try:
                if header & COMPRESSED:
                    if self._inflate is None:
                        self._inflate = _inflater(self._max_frame)
                    data = self._inflate(data)
                messages.append(self._decode(data))
            except ProtocolError as error:
                return messages, str(error)
        return messages, None


class Connection[Out: BaseModel, In: BaseModel]:
    """Sends `Out` messages and receives `In` messages."""

    def __init__(self) -> None:
        """Start open."""
        self.closed = False
        self.reason = ""
        """Why the connection closed, for the player."""

    def send(self, message: Out) -> None:
        """Queue a message. Ignored once closed."""
        raise NotImplementedError

    def receive(self) -> list[In]:
        """Take every message that arrived."""
        raise NotImplementedError

    def flush(self) -> None:
        """Push queued messages out, as far as possible without waiting."""

    def compress(self) -> None:
        """Compress what is sent from now on, where it travels as bytes.

        Both ends must speak the same protocol version first.
        """

    def close(self, reason: str = "") -> None:
        """Close the connection. Queued messages are still delivered."""
        if not self.closed:
            self.closed = True
            self.reason = reason

    @property
    def arriving(self) -> tuple[int, int] | None:
        """The message that is half received: bytes of it here, and its size.

        `None` when none is, or where messages come whole.
        """
        return None

    @property
    def address(self) -> str:
        """Where the peer is, for logs."""
        return "local"

    @property
    def steam_peer(self) -> int | None:
        """The peer's Steam id, when Steam vouches for it."""
        return None


class _Pipe[T]:
    """One direction of an in-memory connection."""

    def __init__(self) -> None:
        self.messages: deque[T] = deque()
        self.closed = False
        self.reason = ""


class LocalConnection[Out: BaseModel, In: BaseModel](Connection[Out, In]):
    """One end of an in-memory connection, made by `local_pair`.

    Messages are handed over as objects, without serialization.
    """

    def __init__(self, outgoing: _Pipe[Out], incoming: _Pipe[In]) -> None:
        """Connect two pipes."""
        super().__init__()
        self._outgoing = outgoing
        self._incoming = incoming

    def send(self, message: Out) -> None:
        """Hand a message to the other end."""
        if not self.closed and not self._outgoing.closed:
            self._outgoing.messages.append(message)

    def receive(self) -> list[In]:
        """Take every message the other end sent.

        Returns:
            list[In]: The messages, oldest first.

        """
        messages = list(self._incoming.messages)
        self._incoming.messages.clear()
        if self._incoming.closed and not self.closed:
            super().close(self._incoming.reason or "Disconnected")
        return messages

    def close(self, reason: str = "") -> None:
        """Close both ends. The other end sees it after its messages."""
        self._outgoing.closed = True
        self._outgoing.reason = reason
        super().close(reason)


def local_pair[A: BaseModel, B: BaseModel]() -> tuple[
    LocalConnection[A, B], LocalConnection[B, A]
]:
    """Two connected ends: the first sends `A`, the second sends `B`.

    Returns:
        tuple: Both ends.

    """
    a_to_b: _Pipe[A] = _Pipe()
    b_to_a: _Pipe[B] = _Pipe()
    return LocalConnection(a_to_b, b_to_a), LocalConnection(b_to_a, a_to_b)


def configure_socket(sock: socket.socket) -> None:
    """Make a connected TCP socket non blocking and low latency."""
    sock.settimeout(0.0)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)


class SocketConnection[Out: BaseModel, In: BaseModel](Connection[Out, In]):
    """Length prefixed JSON frames over a connected TCP socket."""

    def __init__(
        self,
        sock: socket.socket,
        decode: Callable[[bytes], In],
        max_frame: int,
    ) -> None:
        """Take over a connected socket.

        Args:
            sock: The socket. It is made non blocking.
            decode: Parses one received frame.
            max_frame: Larger incoming frames are a protocol error.

        """
        super().__init__()
        configure_socket(sock)
        self._sock = sock
        self._framer: Framer[Out, In] = Framer(decode, max_frame)
        self._output = bytearray()
        self._lag = FakeLag.from_environment()
        self._rng = np.random.default_rng()
        self._delayed: deque[tuple[float, bytes]] = deque()
        """Frames held back by the fake lag, with when they may go."""
        try:
            peer = sock.getpeername()
            self._address = f"{peer[0]}:{peer[1]}"
        except OSError:
            self._address = "unknown"

    @property
    def address(self) -> str:
        """The peer's address and port."""
        return self._address

    @property
    def pending_output(self) -> int:
        """Bytes queued but not sent yet."""
        return len(self._output)

    @property
    def arriving(self) -> tuple[int, int] | None:
        """How much of the message being received is here, and its size."""
        return self._framer.arriving

    def send(self, message: Out) -> None:
        """Queue a message and try to send it."""
        if self.closed:
            return
        data = self._framer.pack(message)
        if self._lag is None:
            self._output += data
        else:
            self._hold(data, self._lag)
        if len(self._output) > MAX_PENDING_OUTPUT:
            self._fail("Too slow to keep up")
            return
        self.flush()

    def _hold(self, data: bytes, lag: FakeLag) -> None:
        """Keep a frame back for a while, behind those held already."""
        due = time.monotonic() + lag.delay + self._rng.uniform(0, lag.jitter)
        if self._delayed:
            due = max(due, self._delayed[-1][0])
        self._delayed.append((due, data))

    def compress(self) -> None:
        """Compress every message sent from now on."""
        self._framer.compress()

    def _release(self, *, everything: bool = False) -> None:
        """Move held back frames that are due to the output."""
        delayed = self._delayed
        now = time.monotonic()
        while delayed and (everything or delayed[0][0] <= now):
            self._output += delayed.popleft()[1]

    def flush(self) -> None:
        """Send as much queued data as the socket takes right now."""
        self._release()
        while self._output and not self.closed:
            try:
                sent = self._sock.send(self._output)
            except BlockingIOError:
                return
            except OSError as error:
                self._fail(f"Connection lost: {error.strerror or error}")
                return
            del self._output[:sent]

    def _read(self) -> str | None:
        """Read what arrived.

        Returns:
            str | None: Why the connection ended, `None` while it lasts.

        """
        while True:
            try:
                data = self._sock.recv(RECEIVE_SIZE)
            except BlockingIOError:
                return None
            except OSError as error:
                return f"Connection lost: {error.strerror or error}"
            if not data:
                return "Disconnected"
            self._framer.input += data

    def receive(self) -> list[In]:
        """Read and parse every complete frame that arrived.

        Messages sent right before the peer hung up, like a goodbye, are
        still returned; the connection is closed after them.

        Returns:
            list[In]: The messages, oldest first.

        """
        if self.closed:
            return []
        self.flush()
        ended = self._read()
        messages, error = self._framer.take()
        if error is not None:
            self._fail(error)
        if ended is not None and not self.closed:
            self._fail(ended)
        return messages

    def _fail(self, reason: str) -> None:
        LOGGER.debug("Connection to %s closed: %s", self._address, reason)
        self._output.clear()
        self.close(reason)

    def close(self, reason: str = "") -> None:
        """Send what is queued, then hang up gracefully.

        Only the sending half closes right away. Whatever the peer still
        sends is read and dropped in the background until it hangs up
        too: closing a socket with unread data makes some systems
        (Windows) reset the connection, and a reset can destroy the
        goodbye before the peer reads it.
        """
        if self._sock.fileno() == -1:
            super().close(reason)
            return
        self._release(everything=True)
        if self._output:
            try:
                self._sock.settimeout(CLOSE_FLUSH_TIMEOUT)
                self._sock.sendall(self._output)
            except OSError:
                LOGGER.debug("Could not finish sending to %s", self._address)
            self._output.clear()
        try:
            self._sock.shutdown(socket.SHUT_WR)
        except OSError:
            self._sock.close()
        else:
            linger(self._sock)
        super().close(reason)


_LINGERING: list[threading.Thread] = []
"""Sockets still waiting for their peer to hang up."""


def _drain(sock: socket.socket) -> None:
    deadline = time.monotonic() + LINGER_TIMEOUT
    try:
        while (left := deadline - time.monotonic()) > 0:
            sock.settimeout(left)
            if not sock.recv(RECEIVE_SIZE):
                break
    except OSError:
        pass
    finally:
        sock.close()


def linger(sock: socket.socket) -> None:
    """Close `sock` once its peer hangs up, without waiting for it."""
    thread = threading.Thread(target=_drain, args=(sock,), daemon=True)
    thread.start()
    _LINGERING[:] = [t for t in _LINGERING if t.is_alive()]
    _LINGERING.append(thread)


def finish_closing(timeout: float = LINGER_TIMEOUT) -> None:
    """Wait for closed connections to finish hanging up, before exiting."""
    deadline = time.monotonic() + timeout
    for thread in _LINGERING:
        thread.join(max(0.0, deadline - time.monotonic()))
    _LINGERING.clear()


class Listener:
    """A listening TCP socket that accepts without blocking."""

    def __init__(self, host: str, port: int) -> None:
        """Listen on `host` and `port`. Port 0 picks a free one.

        An empty host listens on every interface, IPv4 and IPv6 if the
        system can. Raises `OSError` when the address is taken or
        invalid.

        """
        if not host and socket.has_dualstack_ipv6():
            self._sock = socket.create_server(
                ("::", port), family=socket.AF_INET6, dualstack_ipv6=True
            )
        else:
            self._sock = socket.create_server((host, port))
        self._sock.settimeout(0.0)
        self.port: int = self._sock.getsockname()[1]

    def accept(self) -> socket.socket | None:
        """Take one waiting connection.

        Returns:
            socket.socket | None: The connected socket, `None` if nobody
            is waiting.

        Raises:
            OSError: The listening socket broke.

        """
        try:
            sock, _ = self._sock.accept()
        except BlockingIOError:
            return None
        except OSError as error:
            if error.errno in {errno.ECONNABORTED, errno.EMFILE}:
                return None
            raise
        return sock

    def close(self) -> None:
        """Stop listening."""
        self._sock.close()
