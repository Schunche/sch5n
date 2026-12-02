# Copyright (c) 2026 Schunche
"""A fight with the Abyss Wyrm: two players over TCP, a save mid-fight."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.content import AIR
from sch5n.game.inventory import ItemStack
from sch5n.game.session import GameSetup, TickInput
from sch5n.net.client import SessionState
from sch5n.net.protocol import InventoryAction
from sch5n.server.server import Server
from sch5n.world.save import load_world, world_path
from sch5n.world.terrain import BASE, Terrain
from sch5n.world.tilemap import TileMap
from tests.test_server import connect_tcp, step, wait_until

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content
    from sch5n.game.mobs import Mob
    from sch5n.game.session import Game
    from sch5n.net.client import ClientSession

TILE = 32
SETUP = GameSetup(seed=2, spawn=(0, 0), cheats=True)
DEPTH = 60
"""Rows under the surface of the room the fight is in."""
ROOM_WIDTH = 40
ROOM_HEIGHT = 16
NAMES = ("alice", "bob")
FIGHT_TICKS = 400
FULL_HEALTH = 20
SWORD_SLOT = 0
BEACON_SLOT = 1
BEACONS = 3
SUMMON_TICKS = 40
JUMP_EVERY = 40


def start(content: Content, world: Path | None = None) -> Server:
    """Start a listening server on generated terrain, or on a saved world.

    Returns:
        Server: The server.

    """
    if world is None:
        tilemap = TileMap(content.blocks)
        tilemap.terrain = Terrain(content.blocks, SETUP.seed or 0)
        server = Server(content, tilemap, SETUP, name="wyrm")
    else:
        saved = load_world(world, content)
        server = Server(
            content,
            saved.tilemap,
            SETUP,
            name="wyrm",
            inventories=saved.inventories,
            clock=saved.clock,
            boss_day=saved.boss_day,
            boss_counts=saved.boss_counts,
        )
    server.listen("127.0.0.1", 0, announce=False)
    return server


def join_both(server: Server, content: Content) -> list[ClientSession]:
    """Let both players in over TCP.

    Returns:
        list[ClientSession]: Their sessions.

    """
    sessions = [connect_tcp(server, content, name) for name in NAMES]
    wait_until(
        lambda: all(
            s.state is SessionState.PLAYING
            and s.world is not None
            and len(s.world.players) == len(NAMES)
            for s in sessions
        ),
        server,
        sessions,
    )
    return sessions


def player_id(server: Server, name: str) -> int:
    """Find a player's id on the server.

    Returns:
        int: The id.

    """
    found = next(c.player_id for c in server.clients if c.name == name)
    assert found is not None
    return found


def room(game: Game, content: Content) -> int:
    """Dig an empty room with a floor deep underground.

    Returns:
        int: The row of the floor.

    """
    row = BASE + DEPTH
    stone = content.blocks.id_of("stone")
    for x in range(-ROOM_WIDTH // 2, ROOM_WIDTH // 2):
        for y in range(row - ROOM_HEIGHT, row):
            game.tilemap.set(x, y, AIR)
        game.tilemap.set(x, row, stone)
    return row


def stand_in(server: Server, row: int) -> None:
    """Put both players in the room, rested and at full health."""
    for i, name in enumerate(NAMES):
        player = server.game.players[player_id(server, name)]
        player.body.x = (3 * i - 2) * TILE
        player.body.y = (row - 3) * TILE
        player.body.vx = player.body.vy = 0.0
        player.vitals.health = FULL_HEALTH


def back_to_room(server: Server, row: int) -> None:
    """Bring a player who died and woke at the surface back to the room."""
    for i, name in enumerate(NAMES):
        player = server.game.players[player_id(server, name)]
        player.vitals.health = FULL_HEALTH
        if player.body.y < (row - ROOM_HEIGHT) * TILE:
            player.body.x = (3 * i - 2) * TILE
            player.body.y = (row - 3) * TILE
            player.body.vx = player.body.vy = 0.0


def wyrms(game: Game) -> list[Mob]:
    """List the wyrms of a game.

    Returns:
        list[Mob]: Its Abyss Wyrms.

    """
    return [m for m in game.mobs.values() if m.kind.name == "abyss_wyrm"]


def test_two_players_fight_the_wyrm_and_the_world_is_saved_midway(
    content: Content, tmp_path: Path
) -> None:
    """Summoned, fought, saved and loaded again over TCP without a fault."""
    server = start(content)
    sessions = join_both(server, content)
    game = server.game
    row = room(game, content)
    stand_in(server, row)
    for name in NAMES:
        inventory = game.players[player_id(server, name)].inventory
        inventory.slots[SWORD_SLOT] = ItemStack(
            content.items["abyss_blade"], 1
        )
        inventory.slots[BEACON_SLOT] = ItemStack(
            content.items["abyss_beacon"], BEACONS
        )
    step(server, sessions, 60)

    alice = game.players[player_id(server, "alice")]
    alice.inventory.select(BEACON_SLOT)
    alice.use_cooldown = 1000
    sessions[0].send_input(TickInput(place=True, target=(0, row - 3)))
    for _ in range(SUMMON_TICKS):
        step(server, sessions)
        if wyrms(game):
            break
    assert wyrms(game)
    beacons = alice.inventory.slots[BEACON_SLOT]
    assert beacons is not None
    assert beacons.amount == BEACONS - 1
    alice.inventory.select(SWORD_SLOT)
    sessions[0].inventory(InventoryAction.SELECT, SWORD_SLOT)

    for tick in range(FIGHT_TICKS):
        back_to_room(server, row)
        boss = wyrms(game)
        for session, name in zip(sessions, NAMES, strict=True):
            player = game.players[player_id(server, name)]
            if boss:
                centre = boss[0].body.center
                toward = centre[0] - player.body.center[0]
                session.send_input(
                    TickInput(
                        move_x=0
                        if abs(toward) < 2 * TILE
                        else int(toward > 0) * 2 - 1,
                        jump=tick % JUMP_EVERY == 0,
                        jump_held=True,
                        use=True,
                        target=(
                            int(centre[0] // TILE),
                            int(centre[1] // TILE),
                        ),
                    )
                )
        step(server, sessions)
        for mob in game.mobs.values():
            assert not game.tilemap.any_solid(
                int(mob.body.x // TILE),
                int(mob.body.y // TILE),
                int((mob.body.x + mob.body.w - 1) // TILE) + 1,
                int((mob.body.y + mob.body.h - 1) // TILE) + 1,
            )
    boss = wyrms(game)
    assert not boss or boss[0].health < boss[0].kind.health

    path = world_path(tmp_path, "wyrm")
    server.save(path)
    server.close()
    for session in sessions:
        session.close()
    again = start(content, path)
    rejoined = join_both(again, content)
    assert not wyrms(again.game)
    beacons = sum(
        s.amount
        for s in again.game.players[player_id(again, "alice")].inventory.slots
        if s is not None and s.item.name == "abyss_beacon"
    )
    assert beacons == BEACONS - 1
    step(again, rejoined, 30)
    again.close()
    for session in rejoined:
        session.close()
