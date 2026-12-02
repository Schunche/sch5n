# Copyright (c) 2026 Schunche
"""Framing: plain and compressed frames, and their limits."""

from __future__ import annotations

import socket
import time
import zlib

lazy import pytest

from sch5n.net.connection import (
    COMPRESSED,
    HEADER_SIZE,
    LAG_VARIABLE,
    FakeLag,
    Framer,
    SocketConnection,
    frame,
)
from sch5n.net.protocol import (
    MAX_SERVER_FRAME,
    ChatKind,
    ChatMessage,
    ServerMessage,
    decode_server_message,
    encode,
)

LIMIT = 1024
MESSAGES = 50
LAG_MS = 30
MIN_STREAM_GAIN = 4
"""Similar messages compress at least this well as a stream."""


def framer(
    max_frame: int = MAX_SERVER_FRAME,
) -> Framer[ServerMessage, ServerMessage]:
    """Make a framer for server messages.

    Returns:
        Framer: It.

    """
    return Framer(decode_server_message, max_frame)


def line(number: int) -> ChatMessage:
    """Make a chat line.

    Returns:
        ChatMessage: It.

    """
    return ChatMessage(kind=ChatKind.CHAT, sender="alice", text=f"hi {number}")


def test_plain_and_compressed_frames_mix() -> None:
    """A receiver reads plain frames, then compressed ones, in pieces."""
    sender, receiver = framer(), framer()
    data = sender.pack(line(0))
    sender.compress()
    data += b"".join(sender.pack(line(n)) for n in range(1, MESSAGES))
    got: list[ServerMessage] = []
    for start in range(0, len(data), 7):
        receiver.input += data[start : start + 7]
        messages, error = receiver.take()
        assert error is None
        got += messages
    assert got == [line(n) for n in range(MESSAGES)]
    assert not receiver.input


def test_a_frame_only_partly_received_says_how_much_has_come() -> None:
    """The progress of a big message is known from its header on."""
    receiver = framer()
    assert receiver.arriving is None
    data = framer().pack(line(0))
    receiver.input += data[:2]
    assert receiver.arriving is None  # not even the size yet
    receiver.input += data[2:7]
    assert receiver.arriving == (3, len(data) - HEADER_SIZE)
    receiver.input += data[7:-1]
    assert receiver.arriving == (
        len(data) - HEADER_SIZE - 1,
        len(data) - HEADER_SIZE,
    )
    receiver.input += data[-1:]
    messages, _ = receiver.take()
    assert messages == [line(0)]
    assert receiver.arriving is None


def test_a_stream_compresses_similar_messages_well() -> None:
    """Later messages shrink to a few bytes: the stream remembers."""
    sender = framer()
    sender.compress()
    plain = sum(len(frame(encode(line(n)))) for n in range(MESSAGES))
    packed = sum(len(sender.pack(line(n))) for n in range(MESSAGES))
    assert packed * MIN_STREAM_GAIN < plain


def test_a_compressed_bomb_is_refused() -> None:
    """A small frame that unpacks beyond the limit breaks the stream."""
    bomb = zlib.compress(b" " * (LIMIT * 100))
    receiver = framer(LIMIT)
    receiver.input += frame(bomb, compressed=True)
    messages, error = receiver.take()
    assert not messages
    assert error == "Message too large"


def test_garbage_compressed_data_is_an_error() -> None:
    """Data that is not deflate breaks the stream with a reason."""
    receiver = framer()
    receiver.input += frame(b"not deflate", compressed=True)
    _, error = receiver.take()
    assert error is not None
    assert error.startswith("Invalid compressed message")


def test_the_flag_is_not_part_of_the_length() -> None:
    """A compressed frame's header is its length plus the flag bit."""
    data = frame(b"abc", compressed=True)
    header = int.from_bytes(data[:HEADER_SIZE], "big")
    assert header & COMPRESSED
    assert header & ~COMPRESSED == len(b"abc")


def test_fake_lag_reads_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`SCH5N_LAG` gives a delay and an optional jitter; junk is ignored."""
    monkeypatch.delenv(LAG_VARIABLE, raising=False)
    assert FakeLag.from_environment() is None
    monkeypatch.setenv(LAG_VARIABLE, "150,50")
    assert FakeLag.from_environment() == FakeLag(0.15, 0.05)
    monkeypatch.setenv(LAG_VARIABLE, "80")
    assert FakeLag.from_environment() == FakeLag(0.08)
    for junk in ("slow", "1,2,3", "-5"):
        monkeypatch.setenv(LAG_VARIABLE, junk)
        assert FakeLag.from_environment() is None


def test_fake_lag_holds_frames_back_in_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Frames arrive only after the delay, and in the order sent."""
    monkeypatch.setenv(LAG_VARIABLE, f"{LAG_MS},{LAG_MS}")
    with socket.create_server(("127.0.0.1", 0)) as server:
        one = socket.create_connection(server.getsockname())
        two, _ = server.accept()
    sender: SocketConnection[ServerMessage, ServerMessage] = SocketConnection(
        one, decode_server_message, MAX_SERVER_FRAME
    )
    monkeypatch.delenv(LAG_VARIABLE)
    receiver: SocketConnection[ServerMessage, ServerMessage] = (
        SocketConnection(two, decode_server_message, MAX_SERVER_FRAME)
    )
    start = time.monotonic()
    for number in range(MESSAGES):
        sender.send(line(number))
    assert receiver.receive() == []
    got: list[ServerMessage] = []
    deadline = start + 5
    while len(got) < MESSAGES and time.monotonic() < deadline:
        sender.flush()
        got += receiver.receive()
    assert time.monotonic() - start >= LAG_MS / 1000
    assert got == [line(n) for n in range(MESSAGES)]
    sender.close()
    receiver.close()
