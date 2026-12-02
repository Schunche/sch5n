# Copyright (c) 2026 Schunche
"""Each player is sent only what moves near it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.mobs import KINDS, Mob
from sch5n.game.session import DAMAGE_HEAL_SECONDS
from sch5n.net.client import ClientSession
from sch5n.net.protocol import ItemState, MobState, PuddleState, Snapshot
from sch5n.server.server import (
    SEND_MARGIN,
    SEND_REACH_X,
    SEND_REACH_Y,
    Server,
    crack_changes,
    nearby,
    send_reach,
)
from tests.test_server import SETUP, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content

FAR = SEND_REACH_X + 1
MOB_ID = 900


def snapshot() -> Snapshot:
    """Make a snapshot with things near and far from the origin.

    Returns:
        Snapshot: It.

    """
    return Snapshot(
        tick=1,
        wind=0.0,
        players=[],
        mobs=[
            MobState(id=1, kind="slime", x=10, y=10),
            MobState(id=2, kind="slime", x=FAR, y=0),
            MobState(id=3, kind="slime", x=0, y=-SEND_REACH_Y - 1),
            MobState(id=4, kind="slime_baron", x=-FAR, y=0),
        ],
        items=[
            ItemState(item="dirt", amount=1, x=-5, y=0),
            ItemState(item="dirt", amount=1, x=-FAR, y=0),
        ],
        puddles=[
            PuddleState(x=20, y=0, left=100),
            PuddleState(x=FAR, y=0, left=100),
        ],
    )


def test_far_things_are_left_out_but_bosses_stay() -> None:
    """Creatures and items beyond the reach are not sent; bosses are."""
    near = nearby(snapshot(), 0, 0, (SEND_REACH_X, SEND_REACH_Y))
    assert [mob.id for mob in near.mobs] == [1, 4]
    assert [item.x for item in near.items] == [-5]
    assert [puddle.x for puddle in near.puddles] == [20]


def test_cracks_far_away_are_left_out() -> None:
    """Half broken tiles stay for good, so only the near ones are sent."""
    cracked = snapshot().model_copy(
        update={"damage": [(1, 1, 3.0), (SEND_REACH_X // 32 + 2, 0, 3.0)]}
    )
    near = nearby(cracked, 0, 0, (SEND_REACH_X, SEND_REACH_Y))
    assert near.damage == [(1, 1, 3.0)]


def test_the_reach_follows_the_view() -> None:
    """A small view gets things a margin beyond its edge, a huge one less."""
    small = send_reach((640, 480))
    assert small == (320 + SEND_MARGIN, 240 + SEND_MARGIN)
    assert send_reach((10**6, 10**6)) == (SEND_REACH_X, SEND_REACH_Y)


def test_creatures_keep_their_identity_on_the_client(content: Content) -> None:
    """A creature is the same object across snapshots, by its id."""
    server = Server(content, flat_world(content), SETUP, name="test")
    session = ClientSession(server.connect_local(), content, "alice")
    step(server, [session])
    world = session.world
    assert world is not None
    player = world.player
    assert player is not None
    server.game.mobs[MOB_ID] = Mob(
        KINDS["slime"], (player.body.x + 64, player.body.y - 64)
    )
    step(server, [session])
    first = world.mobs[MOB_ID]
    step(server, [session], 5)
    assert world.mobs[MOB_ID].age > first.age


def test_cracks_are_told_once_and_healed_ones_are_cleared() -> None:
    """Only a changed crack is sent again; a gone or distant one comes as 0."""
    sent: dict[tuple[int, int], float] = {}
    assert crack_changes(sent, []) == []
    assert crack_changes(sent, [(1, 1, 3.0), (2, 1, 5.0)]) == [
        (1, 1, 3.0),
        (2, 1, 5.0),
    ]
    assert crack_changes(sent, [(1, 1, 3.0), (2, 1, 5.0)]) == []
    assert crack_changes(sent, [(1, 1, 1.0), (2, 1, 5.0)]) == [(1, 1, 1.0)]
    assert crack_changes(sent, [(1, 1, 1.0)]) == [(2, 1, 0.0)]
    assert crack_changes(sent, []) == [(1, 1, 0.0)]
    assert crack_changes(sent, []) == []


def test_a_client_sees_cracks_come_change_and_heal(content: Content) -> None:
    """The client's cracks follow the server's though only changes travel."""
    server = Server(content, flat_world(content), SETUP, name="test")
    session = ClientSession(server.connect_local(), content, "alice")
    step(server, [session])
    world = session.world
    assert world is not None
    tilemap = server.game.tilemap
    stone = content.blocks.id_of("stone")
    spot = (2, 9)
    tilemap.set(*spot, stone)
    tilemap.hurt(*spot, 60)
    step(server, [session])
    assert world.tilemap.damage == {spot: 60}
    # Nothing changed: the server sends no crack, the client keeps it.
    step(server, [session], 3)
    assert world.tilemap.damage == {spot: 60}
    tilemap.hurt(*spot, 20)
    step(server, [session])
    assert world.tilemap.damage == {spot: 20}
    assert world.tile_hits == [spot]
    # Left alone, the tile heals on the server and the client lets go.
    step(server, [session], DAMAGE_HEAL_SECONDS * server.game.config.tick_rate)
    assert not tilemap.damage
    assert not world.tilemap.damage
