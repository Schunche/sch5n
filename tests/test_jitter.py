# Copyright (c) 2026 Schunche
"""Snapshots that arrive unevenly are applied evenly."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.session import TickInput
from sch5n.net.client import ClientSession
from sch5n.net.jitter import (
    CALM_TICKS,
    MAX_CALM_TICKS,
    MAX_HELD,
    MAX_SMOOTH_PILE,
    PingMeter,
    SnapshotBuffer,
)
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


def test_a_pile_is_worked_off_two_a_tick_while_nothing_was_late() -> None:
    """Several snapshots at once go in at two a tick, all of them in order."""
    buffer = SnapshotBuffer()
    for tick in range(BURST):
        buffer.push(snapshot(tick))
    assert ticks(buffer.take()) == [0, 1]
    assert ticks(buffer.take()) == [2]
    assert buffer.take() == []


def test_a_pile_is_not_run_through_for_longer_than_it_took_to_grow() -> None:
    """Bodies run fast to catch up, but not for seconds; a big pile goes in.

    A pile of half a second is worked off in a quarter, two snapshots a
    tick; a bigger one is a world nobody watched, like the one that built up
    while a world was coming in, and goes in at once.
    """
    buffer = SnapshotBuffer()
    for tick in range(MAX_SMOOTH_PILE + 1):
        buffer.push(snapshot(tick))
    taken = []
    while buffer.queue:
        taken.append(ticks(buffer.take()))
    assert taken == [[n, n + 1] for n in range(0, 30, 2)] + [[30]]
    for tick in range(MAX_SMOOTH_PILE + 2):
        buffer.push(snapshot(tick))
    assert ticks(buffer.take()) == list(range(MAX_SMOOTH_PILE + 2))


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


def calm(buffer: SnapshotBuffer, start: int, count: int) -> int:
    """Feed one snapshot a tick for `count` ticks.

    Returns:
        int: The tick to go on from.

    """
    for tick in range(start, start + count):
        buffer.push(snapshot(tick))
        buffer.take()
    return start + count


def test_a_step_down_that_is_late_at_once_is_tried_less_often() -> None:
    """A jittery network is not made to stutter every few seconds.

    Letting one snapshot go brings back the lateness it was held for; each
    time that happens at once, the next try waits twice as long, up to a
    cap. A step down that holds starts the waiting over.
    """
    buffer = SnapshotBuffer()
    tick = calm(buffer, 0, 1)
    assert buffer.take() == []
    assert buffer.target == 1
    waits = []
    for _ in range(6):
        waited = 0
        while buffer.target == 1:
            tick = calm(buffer, tick, 1)
            waited += 1
        waits.append(waited)
        assert buffer.take() == []  # the step down was late at once
    assert waits == [
        CALM_TICKS,
        2 * CALM_TICKS,
        4 * CALM_TICKS,
        8 * CALM_TICKS,
        MAX_CALM_TICKS,
        MAX_CALM_TICKS,
    ]
    # This time the step down holds, and a later lateness is met as new.
    while buffer.target == 1:
        tick = calm(buffer, tick, 1)
    tick = calm(buffer, tick, MAX_CALM_TICKS)
    assert buffer.take() == []
    waited = 0
    while buffer.target == 1:
        tick = calm(buffer, tick, 1)
        waited += 1
    assert waited == CALM_TICKS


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
    alice = ClientSession(server.connect_local(), content, "alice")
    bob = ClientSession(server.connect_local(), content, "bob")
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


def test_the_blocks_changed_are_told_once_and_from_every_snapshot_of_a_tick(
    content: Content,
) -> None:
    """Block sounds come from `tile_changes`: all of a tick's, and only once.

    Two snapshots applied in one tick (catching up) must both be heard, and
    a tick that brings no snapshot must not play the last one's again.
    """
    server = Server(content, flat_world(content), SETUP, name="test")
    session = ClientSession(server.connect_local(), content, "alice")
    step(server, [session], 2)
    world = session.world
    assert world is not None
    stone = content.blocks.id_of("stone")
    for tick, column in enumerate((5, 6), start=1000):
        session.snapshots.push(
            Snapshot(
                tick=tick,
                wind=0.0,
                players=[],
                items=[],
                tiles=[(column, 3, stone, 0)],
            )
        )
    session.poll()
    assert [(x, y) for x, y, _, _ in world.tile_changes] == [(5, 3), (6, 3)]
    session.poll()
    assert world.tile_changes == []
    assert world.tile_hits == []
