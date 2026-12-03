# Copyright (c) 2026 Schunche
"""Disconnects, resets and overflow on socket connections."""

import errno
import socket
import time
from typing import TYPE_CHECKING

import pytest

from sch5n.net import connection
from sch5n.net.client import Dialer
from sch5n.net.connection import (
    Connection,
    Listener,
    SocketConnection,
    finish_closing,
    local_pair,
)
from sch5n.net.protocol import ChatKind, ChatMessage, ServerMessage

if TYPE_CHECKING:
    from collections.abc import Iterator

OVERFLOW = 3
TINY = 10


def chat() -> ChatMessage:
    """Make a chat line.

    Returns:
        ChatMessage: It.

    """
    return ChatMessage(kind=ChatKind.CHAT, sender="a", text="hello")


class BrokenSocket:
    """A socket whose calls fail as configured."""

    def __init__(
        self, send: Exception | None = None, recv: Exception | bytes = b""
    ) -> None:
        """Choose what send and recv do."""
        self.send_error = send
        self.recv_result = recv
        self.closed = False

    def fileno(self) -> int:
        """Return a descriptor, or -1 once closed.

        Returns:
            int: The descriptor.

        """
        return -1 if self.closed else 1

    def getpeername(self) -> tuple[str, int]:  # ruff: ignore[no-self-use]
        """Fail, as an unconnected socket does.

        Raises:
            OSError: Always.

        """
        raise OSError

    def send(self, data: bytes) -> int:
        """Send or fail.

        Returns:
            int: Bytes taken.

        """
        if self.send_error is not None:
            raise self.send_error
        return len(data)

    def recv(self, _size: int) -> bytes:
        """Receive or fail.

        Returns:
            bytes: The configured data.

        """
        if isinstance(self.recv_result, Exception):
            raise self.recv_result
        return self.recv_result

    def setblocking(self, _flag: bool) -> None:  # ruff: ignore[boolean-type-hint-positional-argument]
        """Ignore."""

    def setsockopt(self, *_: object) -> None:
        """Ignore."""

    def settimeout(self, _value: float | None) -> None:
        """Ignore."""

    def sendall(self, _data: bytes) -> None:  # ruff: ignore[no-self-use]
        """Fail, as a dead peer does.

        Raises:
            OSError: Always.

        """
        raise OSError

    def shutdown(self, _how: int) -> None:  # ruff: ignore[no-self-use]
        """Fail, as an already closed socket does.

        Raises:
            OSError: Always.

        """
        raise OSError

    def close(self) -> None:
        """Remember being closed."""
        self.closed = True


def wrap(sock: BrokenSocket) -> SocketConnection[ServerMessage, ServerMessage]:
    """Wrap a fake socket.

    Returns:
        SocketConnection: A connection over it.

    """
    return SocketConnection(sock, lambda raw: None, TINY)  # type: ignore[arg-type, return-value]  # ruff: ignore[unused-lambda-argument]


def test_base_connection_is_abstract() -> None:
    """The base class leaves the transport to subclasses."""
    base: Connection[ServerMessage, ServerMessage] = Connection()
    with pytest.raises(NotImplementedError):
        base.send(chat())
    with pytest.raises(NotImplementedError):
        base.receive()
    base.flush()


def test_local_pair_close_is_seen() -> None:
    """Closing one end tells the other."""
    first, second = local_pair()
    first.send(chat())
    first.close("bye")
    assert first.closed
    second.receive()
    first.send(chat())


def test_reset_on_send_closes_with_a_reason() -> None:
    """A failing send ends the connection instead of raising."""
    conn = wrap(BrokenSocket(send=ConnectionResetError(errno.ECONNRESET, "x")))
    assert conn.address == "unknown"
    conn.send(chat())
    assert conn.closed
    assert conn.reason.startswith("Connection lost")
    assert conn.receive() == []
    # Sending after closing is ignored.
    conn.send(chat())


def test_blocked_send_keeps_data_queued() -> None:
    """A full socket buffer leaves the bytes for later."""
    conn = wrap(BrokenSocket(send=BlockingIOError()))
    conn.send(chat())
    assert not conn.closed
    assert conn.pending_output > 0


def test_slow_peer_is_dropped() -> None:
    """Too much unsent data closes the connection."""
    conn = wrap(BrokenSocket(send=BlockingIOError()))
    connection_limit = connection.MAX_PENDING_OUTPUT
    try:
        connection.MAX_PENDING_OUTPUT = 1
        conn.send(chat())
    finally:
        connection.MAX_PENDING_OUTPUT = connection_limit
    assert conn.closed
    assert conn.reason == "Too slow to keep up"


def test_receive_errors_and_hangups() -> None:
    """A reset or a clean hangup both close with a reason."""
    reset = wrap(BrokenSocket(recv=OSError(errno.ECONNRESET, "reset")))
    assert reset.receive() == []
    assert reset.closed
    assert reset.reason.startswith("Connection lost")
    hangup = wrap(BrokenSocket(recv=b""))
    hangup.receive()
    assert hangup.reason == "Disconnected"
    idle = wrap(BrokenSocket(recv=BlockingIOError()))
    assert idle.receive() == []
    assert not idle.closed


def test_close_survives_a_dead_socket() -> None:
    """Closing a socket that fails to send or shut down still closes."""
    conn = wrap(BrokenSocket())
    conn._output += b"pending"  # type: ignore[attr-defined]  # ruff: ignore[private-member-access]
    conn.close("done")
    assert conn.closed
    # A socket that is already gone just marks the connection closed.
    gone = BrokenSocket()
    gone.closed = True
    other = wrap(gone)
    other.close("late")
    assert other.closed


def test_garbage_closes_the_connection() -> None:
    """Bytes that are not a frame end the connection with an error."""
    server = Listener("127.0.0.1", 0)
    right = socket.create_connection(("127.0.0.1", server.port))
    left = None
    while left is None:
        left = server.accept()
    server.close()
    conn: SocketConnection[ServerMessage, ServerMessage] = SocketConnection(
        left,
        # A decoder that never yields a message, as the framing is what fails.
        lambda raw: None,  # pyright: ignore[reportArgumentType]  # ruff: ignore[unused-lambda-argument]
        TINY,
    )
    right.sendall(b"\xff" * 64)
    for _ in range(100):
        conn.receive()
        if conn.closed:
            break
    assert conn.closed
    right.close()
    finish_closing()


@pytest.fixture
def listener() -> Iterator[Listener]:
    """Listen on a free local port.

    Yields:
        Listener: The listener.

    """
    found = Listener("127.0.0.1", 0)
    yield found
    found.close()


def test_listener_accepts_nobody_then_somebody(listener: Listener) -> None:
    """Accept returns `None` when idle, and sockets when someone comes."""
    assert listener.accept() is None
    client = socket.create_connection(("127.0.0.1", listener.port))
    accepted = None
    for _ in range(200):
        accepted = listener.accept()
        if accepted is not None:
            break
    assert accepted is not None
    accepted.close()
    client.close()


@pytest.mark.parametrize(
    ("code", "swallowed"),
    [(errno.ECONNABORTED, True), (errno.EMFILE, True), (errno.EBADF, False)],
)
def test_listener_accept_errors(
    listener: Listener,
    monkeypatch: pytest.MonkeyPatch,
    code: int,
    *,
    swallowed: bool,
) -> None:
    """Transient accept errors are ignored; real ones propagate."""

    class Failing:
        def accept(self) -> None:  # ruff: ignore[no-self-use]
            raise OSError(code, "boom")

        def close(self) -> None:  # ruff: ignore[no-self-use]
            return

    real = listener._sock  # ruff: ignore[private-member-access]
    monkeypatch.setattr(listener, "_sock", Failing())
    try:
        if swallowed:
            assert listener.accept() is None
        else:
            with pytest.raises(OSError, match="boom"):
                listener.accept()
    finally:
        # The fixture only closes what is in place, which is the fake now.
        real.close()


@pytest.mark.parametrize("host", [".", "a..b", "x" * 300])
def test_a_host_that_is_no_name_fails_the_dialer(host: str) -> None:
    """The resolver rejects some names with a `UnicodeError`, not an `OSError`.

    The connecting thread died of it and the screen waited for ever.
    """
    dialer = Dialer(host, 1)
    deadline = time.monotonic() + 5
    while dialer.error is None:
        assert time.monotonic() < deadline, "the dialer never gave up"
        time.sleep(0.01)
    assert dialer.take() is None
