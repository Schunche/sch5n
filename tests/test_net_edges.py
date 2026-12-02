# Copyright (c) 2026 Schunche
"""Joining during a boss fight, dropped connections and a closing server."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

import pytest

from sch5n.game.inventory import ItemStack
from sch5n.game.mobs import KINDS, Mob
from sch5n.game.session import TickInput
from sch5n.game.vitals import MAX_HEALTH
from sch5n.net.client import ClientSession, SessionState
from sch5n.net.protocol import decode_chunks, encode_chunks
from sch5n.server.server import Server
from sch5n.world.tilemap import CHUNK_SHIFT, TileMap
from tests.test_server import (
    DIRT_AMOUNT,
    SETUP,
    SURFACE,
    connect_tcp,
    join,
    step,
    wait_until,
)
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content

TILE = 32
BOSSES = (
    "slime_baron",
    "frost_warden",
    "dune_pharaoh",
    "bog_hag",
    "abyss_wyrm",
)
BOSS_ID = 900
SETTLE = 30
"""Ticks for a new player to be told about what is going on."""
FIGHT = 150
"""Ticks the boss has to work before somebody joins."""
KEPT_SLOT = 7
FAR = 90
"""Tiles from the host at which a boss is far beyond the view."""


@pytest.fixture
def server(content: Content) -> Server:
    """Run a server on a flat world.

    Returns:
        Server: The server.

    """
    return Server(content, flat_world(content), SETUP, name="test")


def heal(server: Server, session: ClientSession) -> None:
    """Keep a player alive, so the fight goes on."""
    assert session.world is not None
    server.game.players[session.world.local_id].vitals.health = MAX_HEALTH


def start_fight(server: Server, kind: str, tiles: int) -> Mob:
    """Put a boss on the ground some tiles from the origin.

    Returns:
        Mob: The boss.

    """
    spec = KINDS[kind]
    x = tiles * TILE
    dirt = server.content.blocks.id_of("dirt")
    for tile in range(tiles - 3, tiles + 4):
        server.game.tilemap.set(tile, SURFACE, dirt)
    boss = Mob(spec, (x, SURFACE * TILE - spec.size[1]))
    boss.rest = 0
    server.game.mobs[BOSS_ID] = boss
    return boss


@pytest.mark.parametrize("kind", BOSSES)
@pytest.mark.parametrize("tiles", [8, FAR])
def test_a_player_who_joins_a_boss_fight_is_told_of_the_boss(
    server: Server, content: Content, kind: str, tiles: int
) -> None:
    """A boss is sent whatever the distance, with its health as it is now."""
    host = join(server, content, "host")
    boss = start_fight(server, kind, tiles)
    for _ in range(FIGHT):
        host.send_input(TickInput())
        step(server, [host])
        heal(server, host)
    server.game.mobs[BOSS_ID].health -= 3
    guest = join(server, content, "guest")
    step(server, [host, guest], SETTLE)
    assert guest.state is SessionState.PLAYING
    assert guest.world is not None
    seen = guest.world.mobs.get(BOSS_ID)
    assert seen is not None
    assert seen.kind.name == kind
    assert seen.health == server.game.mobs[BOSS_ID].health
    assert boss.health < boss.max_health


def test_a_joiner_sees_the_missiles_of_a_firing_boss(
    server: Server, content: Content
) -> None:
    """Shots in the air when somebody joins fly on their screen too."""
    host = join(server, content, "host")
    start_fight(server, "abyss_wyrm", 8)
    for _ in range(FIGHT * 3):
        host.send_input(TickInput())
        step(server, [host])
        heal(server, host)
        if server.game.projectiles:
            break
    assert server.game.projectiles
    guest = join(server, content, "guest")
    step(server, [host, guest], 2)
    assert guest.world is not None
    assert guest.world.projectiles or not server.game.projectiles


def test_a_boss_does_not_stop_a_guest_from_leaving(
    server: Server, content: Content
) -> None:
    """A guest who leaves mid fight leaves the boss to the others."""
    host = join(server, content, "host")
    start_fight(server, "frost_warden", 8)
    guest = join(server, content, "guest")
    step(server, [host, guest], FIGHT)
    guest.close()
    step(server, [host], SETTLE)
    assert len(server.game.players) == 1
    assert BOSS_ID in server.game.mobs
    assert host.state is SessionState.PLAYING


def test_a_dropped_tcp_connection_frees_the_name_and_keeps_the_items(
    server: Server, content: Content
) -> None:
    """A client whose connection breaks without a word can come back."""
    server.listen("127.0.0.1", 0, announce=False)
    host = join(server, content, "host")
    guest = connect_tcp(server, content, "guest")
    assert guest.world is not None
    player = server.game.players[guest.world.local_id]
    player.inventory.slots[KEPT_SLOT] = ItemStack(
        content.items["dirt_block"], DIRT_AMOUNT
    )
    # The cable is pulled: no goodbye, just a closed socket.
    guest.connection._sock.close()  # type: ignore[attr-defined]  # ruff: ignore[private-member-access]
    wait_until(lambda: len(server.game.players) == 1, server, [host])
    back = connect_tcp(server, content, "guest")
    assert back.state is SessionState.PLAYING
    assert back.world is not None
    again = server.game.players[back.world.local_id]
    assert again.name == "guest"
    stack = again.inventory[KEPT_SLOT]
    assert stack is not None
    assert stack.amount == DIRT_AMOUNT
    assert len(server.game.players) == 2  # ruff: ignore[magic-value-comparison]
    back.close()
    server.close()


def test_a_server_that_closes_in_a_boss_fight_tells_everyone(
    server: Server, content: Content
) -> None:
    """Every client, over memory and TCP, is told and nobody hangs."""
    server.listen("127.0.0.1", 0, announce=False)
    host = join(server, content, "host")
    guest = connect_tcp(server, content, "guest")
    start_fight(server, "bog_hag", 8)
    step(server, [host, guest], FIGHT)
    server.close("Shutting down")
    sessions = [host, guest]
    deadline = time.monotonic() + 5
    while any(s.state is not SessionState.CLOSED for s in sessions):
        assert time.monotonic() < deadline, "a client never noticed"
        for session in sessions:
            session.poll()
        time.sleep(0.002)
    assert {s.error for s in sessions} == {"Shutting down"}
    assert not server.clients
    server.close()  # a second time changes nothing


def test_a_chunk_nobody_changed_is_packed_once(content: Content) -> None:
    """The second welcome of a big world reuses what the first packed."""
    tilemap = flat_world(content)
    stone = content.blocks.id_of("stone")
    first = encode_chunks(tilemap)
    assert all(
        a is b for a, b in zip(first, encode_chunks(tilemap), strict=True)
    )
    tilemap.set(3, SURFACE, stone, 2)
    again = encode_chunks(tilemap)
    changed = [a for a, b in zip(again, first, strict=True) if a is not b]
    assert [(c.x, c.y) for c in changed] == [(0, SURFACE >> CHUNK_SHIFT)]
    copy = TileMap(content.blocks)
    decode_chunks(again, copy)
    assert copy.get(3, SURFACE) == stone
    assert copy.get_variant(3, SURFACE) == 2  # ruff: ignore[magic-value-comparison]


def test_walls_changed_after_a_welcome_reach_the_next_joiner(
    server: Server, content: Content
) -> None:
    """Edits of blocks and walls between two joins show for the second."""
    host = join(server, content, "host")
    stone = content.blocks.id_of("stone")
    wall = content.blocks.wall_id_of("stone_backwall")
    tilemap = server.game.tilemap
    tilemap.set(5, SURFACE - 1, stone, 1)
    tilemap.set_wall(6, SURFACE - 2, wall)
    step(server, [host], 3)
    guest = join(server, content, "guest")
    assert guest.world is not None
    assert guest.world.tilemap.get(5, SURFACE - 1) == stone
    assert guest.world.tilemap.get_wall(6, SURFACE - 2) == wall
    tilemap.set(5, SURFACE - 1, 0)
    late = join(server, content, "late")
    assert late.world is not None
    assert late.world.tilemap.get(5, SURFACE - 1) == 0


def test_a_chunk_that_replaces_another_has_a_newer_revision(
    content: Content,
) -> None:
    """A renderer that cached the old chunk's mesh cannot mistake the new."""
    tilemap = flat_world(content)
    packed = encode_chunks(tilemap)
    copy = TileMap(content.blocks)
    copy.set(3, SURFACE, content.blocks.id_of("stone"))
    before = copy.chunks[0, SURFACE >> CHUNK_SHIFT].revision
    decode_chunks(packed, copy)
    assert copy.chunks[0, SURFACE >> CHUNK_SHIFT].revision > before
