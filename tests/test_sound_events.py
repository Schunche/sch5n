# Copyright (c) 2026 Schunche
"""Sounds of a live world: other players, creatures and falling sand."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.client.audio import Audio
from sch5n.client.soundscape import (
    CRUSH_TICKS,
    HEARING,
    Soundscape,
)
from sch5n.game.config import Settings
from sch5n.game.mobs import KINDS, Mob
from sch5n.game.projectiles import Projectile
from sch5n.game.session import GameSetup, TickInput
from sch5n.server.server import Server
from tests.test_server import join, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content
    from sch5n.net.client import ClientSession, ClientWorld

SETUP = GameSetup(seed=1, spawn=(0, 0))
SIZE = 32
WARMUP = 30
RUN_TICKS = 150
SIDE_FAR, SIDE_MID, SIDE_NEAR = 18, 10, 3
"""Tiles from the player of the three creatures that are struck at once."""
NEAR_GAIN = 0.7
"""Gain over which a blow three tiles away is heard."""
FLOOR = 10
"""Row of the first floor block of the flat world."""


@pytest.fixture
def server(content: Content) -> Server:
    """Run a server on a flat world.

    Returns:
        Server: The server.

    """
    return Server(content, flat_world(content), SETUP, name="test")


def world_of(session: ClientSession) -> ClientWorld:
    """Get the world a joined session mirrors.

    Returns:
        ClientWorld: The world.

    """
    assert session.world is not None
    return session.world


def listen(
    server: Server,
    sessions: list[ClientSession],
    ears: Soundscape,
    ticks: int,
    inputs: dict[int, TickInput] | None = None,
) -> None:
    """Run the world and let the first session's player hear it."""
    for _ in range(ticks):
        for index, session in enumerate(sessions):
            session.send_input((inputs or {}).get(index, TickInput()))
        step(server, sessions)
        ears.tick(world_of(sessions[0]), Settings())


def test_a_player_hears_their_own_footsteps_in_the_middle(
    server: Server, content: Content
) -> None:
    """Own steps are at full gain and unpanned, named for the ground."""
    alice = join(server, content)
    audio = Audio(enabled=False)
    ears = Soundscape(audio)
    listen(server, [alice], ears, WARMUP)
    audio.cues.clear()
    run = {0: TickInput(move_x=1)}
    listen(server, [alice], ears, RUN_TICKS, run)
    steps = [c for c in audio.cues if c.name.startswith("step_")]
    assert steps
    assert {c.name for c in steps} == {"step_dirt"}
    assert all(c.pan == 0 and c.gain >= 1.0 for c in steps)


def test_another_players_steps_come_from_their_side_and_fade(
    server: Server, content: Content
) -> None:
    """Bob running off to the right is heard to the right, quieter."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    audio = Audio(enabled=False)
    ears = Soundscape(audio)
    sessions = [alice, bob]
    listen(server, sessions, ears, WARMUP)
    audio.cues.clear()
    listen(server, sessions, ears, RUN_TICKS, {1: TickInput(move_x=1)})
    heard = [c for c in audio.cues if c.name.startswith("step_")]
    assert heard
    assert all(c.pan > 0 for c in heard)
    assert heard[-1].gain < 1.0  # by then Bob is several tiles away
    assert heard[-1].pan > heard[0].pan
    assert alice.world is not None
    assert bob.world is not None
    assert (
        bob.world.players[bob.world.local_id].body.x
        > alice.world.players[alice.world.local_id].body.x + SIZE
    )


def test_a_player_out_of_earshot_is_not_heard(
    server: Server, content: Content
) -> None:
    """Steps beyond the hearing limit make no sound; closer ones do."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    sessions = [alice, bob]
    audio = Audio(enabled=False)
    ears = Soundscape(audio)
    listen(server, sessions, ears, WARMUP)
    other = server.game.players[world_of(bob).local_id]
    other.body.x = -(HEARING + 3) * SIZE
    listen(server, sessions, ears, WARMUP)
    audio.cues.clear()
    listen(server, sessions, ears, RUN_TICKS // 3, {1: TickInput(move_x=-1)})
    assert not [c for c in audio.cues if c.name.startswith("step_")]
    other.body.x = -(HEARING / 2) * SIZE
    listen(server, sessions, ears, WARMUP)
    audio.cues.clear()
    listen(server, sessions, ears, RUN_TICKS // 3, {1: TickInput(move_x=-1)})
    heard = [c for c in audio.cues if c.name.startswith("step_")]
    assert heard
    assert all(c.pan < 0 for c in heard)


def test_a_blow_on_a_creature_thumps_from_where_it_is(
    server: Server, content: Content
) -> None:
    """A creature losing health is heard, panned and fading with distance."""
    alice = join(server, content)
    audio = Audio(enabled=False)
    ears = Soundscape(audio)
    listen(server, [alice], ears, WARMUP)
    me = world_of(alice).player
    assert me is not None
    rabbit = KINDS["rabbit"]
    near = Mob(rabbit, (me.body.x + 6 * SIZE, me.body.y))
    far = Mob(rabbit, (me.body.x + 40 * SIZE, me.body.y))
    server.game.mobs[900] = near
    server.game.mobs[901] = far
    listen(server, [alice], ears, 3)
    audio.cues.clear()
    near.health -= 1
    far.health -= 1
    listen(server, [alice], ears, 2)
    thumps = [c for c in audio.cues if c.name == "thump"]
    assert len(thumps) == 1
    assert thumps[0].pan > 0
    assert 0 < thumps[0].gain < 1.0


def test_of_a_crowd_struck_at_once_the_nearest_is_heard(
    server: Server, content: Content
) -> None:
    """One sound plays once a moment, so it must be the loudest blow."""
    alice = join(server, content)
    audio = Audio(enabled=False)
    ears = Soundscape(audio)
    listen(server, [alice], ears, WARMUP)
    me = world_of(alice).player
    assert me is not None
    rabbit = KINDS["rabbit"]
    mobs = [
        Mob(rabbit, (me.body.x + tiles * SIZE, me.body.y))
        for tiles in (SIDE_FAR, SIDE_MID, SIDE_NEAR)
    ]
    for index, mob in enumerate(mobs):
        server.game.mobs[900 + index] = mob
    listen(server, [alice], ears, 3)
    audio.cues.clear()
    for mob in mobs:
        mob.health -= 1
    listen(server, [alice], ears, 2)
    thumps = [c for c in audio.cues if c.name == "thump"]
    assert len(thumps) == 1
    assert thumps[0].gain > NEAR_GAIN


def test_a_creature_struck_down_is_heard_too(
    server: Server, content: Content
) -> None:
    """A creature the server reports dead is heard going down."""
    alice = join(server, content)
    audio = Audio(enabled=False)
    ears = Soundscape(audio)
    listen(server, [alice], ears, WARMUP)
    me = world_of(alice).player
    assert me is not None
    server.game.mobs[900] = Mob(
        KINDS["rabbit"], (me.body.x + 2 * SIZE, me.body.y)
    )
    listen(server, [alice], ears, 3)
    audio.cues.clear()
    swinger = server.game.players[world_of(alice).local_id]
    swinger.start_swing(None, me.body.center[0] + SIZE, punch=True)
    server.game._mob_died(900)  # ruff: ignore[private-member-access]
    listen(server, [alice], ears, 2)
    assert "thump" in audio.played


def test_a_client_hears_the_voice_of_a_creature_the_server_hurt(
    server: Server, content: Content
) -> None:
    """The kind and id of a creature reach the client with the blow."""
    alice = join(server, content)
    audio = Audio(enabled=False)
    ears = Soundscape(audio)
    listen(server, [alice], ears, WARMUP)
    me = world_of(alice).player
    assert me is not None
    server.game.mobs[900] = Mob(
        KINDS["rabbit"], (me.body.x + 2 * SIZE, me.body.y)
    )
    listen(server, [alice], ears, 3)
    audio.cues.clear()
    server.game.mobs[900].health -= 1
    listen(server, [alice], ears, 2)
    hurt = [c for c in audio.cues if c.name == "voice_squeak"]
    assert len(hurt) == 1
    # The id keeps the pitch of its voice from one cry to the next.
    assert hurt[0].variant is not None
    swinger = server.game.players[world_of(alice).local_id]
    swinger.start_swing(None, me.body.center[0] + SIZE, punch=True)
    server.game._mob_died(900)  # ruff: ignore[private-member-access]
    audio.cues.clear()
    listen(server, [alice], ears, 2)
    dying = [c for c in audio.cues if c.name == "voice_squeak_death"]
    assert [c.variant for c in dying] == [hurt[0].variant]


def test_sand_lands_with_a_thud_and_crushes_what_is_under_it(
    server: Server, content: Content
) -> None:
    """Falling sand lands softly; on a creature it crushes."""
    alice = join(server, content)
    audio = Audio(enabled=False)
    ears = Soundscape(audio)
    listen(server, [alice], ears, WARMUP)
    me = world_of(alice).player
    assert me is not None
    sand = content.blocks.id_of("sand")
    column = int(me.body.center[0] // SIZE) + 3
    server.game.tilemap.set(column, FLOOR - 8, sand)
    audio.cues.clear()
    listen(server, [alice], ears, RUN_TICKS)
    names = [c.name for c in audio.cues]
    assert "sand_land" in names
    assert "crush" not in names
    assert "break" not in names  # falling is silent
    assert names.count("place_sand") == 1  # only the block that was put there


def test_sand_crushes_a_creature_with_a_crush_sound(
    server: Server, content: Content
) -> None:
    """A creature hurt as the block comes down makes it a crush."""
    alice = join(server, content)
    audio = Audio(enabled=False)
    ears = Soundscape(audio)
    listen(server, [alice], ears, WARMUP)
    me = world_of(alice).player
    assert me is not None
    column = int(me.body.center[0] // SIZE) + 3
    cow = Mob(KINDS["cow"], (column * SIZE + 4, FLOOR * SIZE - 40))
    cow.health = 50
    server.game.mobs[900] = cow
    server.game.tilemap.set(column, FLOOR - 8, content.blocks.id_of("sand"))
    audio.cues.clear()
    for _ in range(RUN_TICKS):
        cow.body.x = column * SIZE + 4
        cow.knock = 0.0
        listen(server, [alice], ears, 1)
    names = [c.name for c in audio.cues]
    assert "crush" in names
    assert "sand_land" not in names
    assert CRUSH_TICKS > 0


def fire(
    server: Server, session: ClientSession, item: str, *, hostile: bool
) -> None:
    """Let a missile go a few tiles from a player, straight down."""
    me = world_of(session).player
    assert me is not None
    x = me.body.center[0] + 3 * SIZE
    server.game._fire(  # ruff: ignore[private-member-access]
        Projectile(item, x, (FLOOR - 4) * SIZE, 0.0, 4.0, 1, hostile=hostile)
    )


@pytest.mark.parametrize(
    ("item", "hostile", "launch", "impact"),
    [
        ("arrow", False, "shoot", "arrow_hit"),
        ("arrow", True, "shoot", "arrow_hit"),
        ("snowball", False, "throw", "hit_snow"),
        ("egg", False, "throw", "splat"),
        ("frost_shard", True, None, "hit_glass"),
    ],
)
def test_missiles_are_heard_leaving_and_landing(  # ruff: ignore[too-many-arguments]
    server: Server,
    content: Content,
    item: str,
    *,
    hostile: bool,
    launch: str | None,
    impact: str,
) -> None:
    """An arrow twangs and bites a block; a thrown thing whooshes and lands."""
    alice = join(server, content)
    audio = Audio(enabled=False)
    ears = Soundscape(audio)
    listen(server, [alice], ears, WARMUP)
    audio.cues.clear()
    fire(server, alice, item, hostile=hostile)
    listen(server, [alice], ears, WARMUP)
    names = [c.name for c in audio.cues]
    if launch is None:
        assert not {"shoot", "throw"} & set(
            names
        )  # a boss's volley is its own
    else:
        assert names.count(launch) == 1
    assert names.count(impact) == 1
    if launch is not None:
        assert names.index(launch) < names.index(impact)


def test_missiles_already_flying_on_arrival_are_not_all_heard_at_once(
    server: Server, content: Content
) -> None:
    """The first look at the world only remembers its missiles."""
    alice = join(server, content)
    server.game._fire(  # ruff: ignore[private-member-access]
        Projectile("arrow", 0.0, 0.0, 0.0, 0.1, 1, hostile=False)
    )
    audio = Audio(enabled=False)
    ears = Soundscape(audio)
    step(server, [alice])
    ears.tick(world_of(alice), Settings())
    assert not [c for c in audio.cues if c.name == "shoot"]


def test_a_struck_creature_cries_in_its_own_voice(
    server: Server, content: Content
) -> None:
    """A rabbit squeaks from where it is, a snail makes no sound at all."""
    alice = join(server, content)
    audio = Audio(enabled=False)
    ears = Soundscape(audio)
    listen(server, [alice], ears, WARMUP)
    me = world_of(alice).player
    assert me is not None
    rabbit = Mob(KINDS["rabbit"], (me.body.x + SIDE_MID * SIZE, me.body.y))
    snail = Mob(KINDS["snail"], (me.body.x - SIDE_MID * SIZE, me.body.y))
    server.game.mobs[900] = rabbit
    server.game.mobs[901] = snail
    listen(server, [alice], ears, 3)
    audio.cues.clear()
    rabbit.health -= 1
    snail.health -= 1
    listen(server, [alice], ears, 2)
    cries = [c for c in audio.cues if c.name.startswith("voice_")]
    assert [c.name for c in cries] == ["voice_squeak"]
    assert cries[0].pan > 0
    assert 0 < cries[0].gain < 1.0
    assert cries[0].variant is not None
