# Copyright (c) 2026 Schunche
"""Snapshots that arrive unevenly are applied evenly."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.config import GameMode
from sch5n.game.session import TickInput
from sch5n.net.client import ClientSession
from sch5n.net.jitter import CALM_TICKS, MAX_HELD, PingMeter, SnapshotBuffer
from sch5n.net.protocol import Snapshot
from sch5n.server.server import Server
from tests.test_server import SETUP, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content

BURST = 3
REPORTED_PING = 87


def snapshot(tick: int) -> Snapshot:
    """Make an empty snapshot of a tick.

    Returns:
        Snapshot: It.

    """
    return Snapshot(tick=tick, wind=0.0, players=[], items=[])


def ticks(taken: list[Snapshot]) -> list[int]:
    """List the ticks of some snapshots.

    Returns:
        list[int]: The ticks.

    """
    return [s.tick for s in taken]


def test_a_steady_stream_is_applied_at_once() -> None:
    """One snapshot a tick, in memory: nothing is held back."""
    buffer = SnapshotBuffer()
    for tick in range(10):
        buffer.push(snapshot(tick))
        assert ticks(buffer.take()) == [tick]
    assert buffer.target == 0


def test_everything_waiting_is_applied_while_nothing_was_late() -> None:
    """Several snapshots at once, before any was late, all go in."""
    buffer = SnapshotBuffer()
    for tick in range(BURST):
        buffer.push(snapshot(tick))
    assert ticks(buffer.take()) == list(range(BURST))


def test_a_late_snapshot_makes_the_buffer_hold_one_back() -> None:
    """After a gap, a burst is spread over the following ticks."""
    buffer = SnapshotBuffer()
    buffer.push(snapshot(0))
    buffer.take()
    assert buffer.take() == []
    assert buffer.late == 1
    assert buffer.target == 1
    buffer.push(snapshot(1))
    buffer.push(snapshot(2))
    assert ticks(buffer.take()) == [1]
    buffer.push(snapshot(3))
    assert ticks(buffer.take()) == [2]
    assert ticks(list(buffer.queue)) == [3]


def test_holding_back_is_capped_and_wears_off() -> None:
    """A bad network holds at most a few; a calm one lets them go again."""
    buffer = SnapshotBuffer()
    buffer.push(snapshot(0))
    buffer.take()
    for _ in range(MAX_HELD * 2):
        buffer.take()
    assert buffer.target == MAX_HELD
    for tick in range(1, CALM_TICKS * (MAX_HELD + 1)):
        buffer.push(snapshot(tick))
        buffer.take()
    assert buffer.target == 0


def test_ping_is_the_time_until_an_input_is_acknowledged() -> None:
    """The meter times round trips and forgets older inputs."""
    meter = PingMeter()
    assert meter.ping is None
    meter.sent(1)
    meter.sent(2)
    meter.acked(None)
    assert meter.ping is None
    meter.acked(2)
    assert meter.ping is not None
    assert meter.ping >= 0
    meter.acked(1)
    assert meter.ping >= 0


def test_pings_reach_every_player(content: Content) -> None:
    """A client's reported round trip shows up for everyone."""
    server = Server(content, flat_world(content), SETUP, name="test")
    alice = ClientSession(
        server.connect_local(), content, "alice", GameMode.SURVIVAL
    )
    bob = ClientSession(
        server.connect_local(), content, "bob", GameMode.SURVIVAL
    )
    step(server, [alice, bob])
    alice.ping_meter.ping = REPORTED_PING
    alice.send_input(TickInput())
    step(server, [alice, bob], 2)
    world = bob.world
    assert world is not None
    alice_id = next(
        pid for pid, player in world.players.items() if player.name == "alice"
    )
    assert world.pings[alice_id] == REPORTED_PING
