# Copyright (c) 2026 Schunche
"""Line of sight: nothing is touched through blocks."""

from __future__ import annotations

import pytest

from sch5n.client.aim import smart_target
from sch5n.game.content import AIR, Content
from sch5n.game.grapple import HookState
from sch5n.game.inventory import ItemStack
from sch5n.game.mobs import KINDS, Mob
from sch5n.game.session import Game, GameSetup, TickInput, swing_tool
from sch5n.game.sight import line_of_sight, rect_in_sight
from sch5n.math.rect import Rect
from sch5n.server.server import Server
from sch5n.world.tilemap import TileMap
from tests.test_server import join, step
from tests.test_session import flat_world, run

SIZE = 32
WALL_X = 2
"""Column of the wall beside the player."""
WALL_TOP = 3
FLOOR = 10
"""First row of ground."""
MOB_ID = 1
SWING_TICKS = 60
EYE = ((0 + 0.5) * SIZE, (FLOOR - 1.5) * SIZE)
"""An eye in the open in tile (0, 8), a little above the ground."""
READY = 1000
"""Ticks since the last use: a tool is ready to swing."""
SCAN = 6
"""Tiles scanned around the player when comparing client and server."""


def open_map(content: Content) -> TileMap:
    """Build an empty world.

    Returns:
        TileMap: Nothing but air.

    """
    return TileMap(content.blocks)


def walled_map(content: Content) -> TileMap:
    """Build flat ground with a tall stone wall two columns from the spawn.

    Returns:
        TileMap: The world; the wall is tall, so no line goes over it.

    """
    tilemap = flat_world(content)
    stone = content.blocks.id_of("stone")
    for y in range(WALL_TOP, FLOOR):
        tilemap.set(WALL_X, y, stone)
    return tilemap


def walled(content: Content) -> Game:
    """Start a game on `walled_map`.

    Returns:
        Game: The game.

    """
    return Game(content, walled_map(content), GameSetup(seed=1, spawn=(0, 0)))


def player_tile(game: Game) -> tuple[int, int]:
    """Find the tile the player stands in.

    Returns:
        tuple[int, int]: Column and row of its middle.

    """
    cx, cy = game.player.body.center
    return int(cx // SIZE), int(cy // SIZE)


def knock_wall_down(game: Game) -> None:
    """Take the wall away."""
    for y in range(WALL_TOP, FLOOR):
        game.tilemap.set(WALL_X, y, AIR)


def test_open_air_is_in_sight(content: Content) -> None:
    """With nothing in the way every tile is seen, solid ones too."""
    tiles = open_map(content)
    tiles.set(4, 8, content.blocks.id_of("stone"))
    assert line_of_sight(tiles, EYE, (4, 8), SIZE)
    assert line_of_sight(tiles, EYE, (3, 8), SIZE)
    assert line_of_sight(tiles, EYE, (0, 8), SIZE)  # the eye's own tile


def test_a_wall_hides_what_is_behind_it(content: Content) -> None:
    """The wall can be seen, the tile behind it cannot."""
    tiles = open_map(content)
    stone = content.blocks.id_of("stone")
    for y in range(4, 12):
        tiles.set(2, y, stone)
    assert line_of_sight(tiles, EYE, (2, 8), SIZE)
    assert not line_of_sight(tiles, EYE, (3, 8), SIZE)
    assert not line_of_sight(tiles, EYE, (3, 9), SIZE)
    assert not line_of_sight(tiles, EYE, (4, 6), SIZE)


def test_glass_blocks_sight(content: Content) -> None:
    """Glass is solid, so it hides what is behind it like stone does."""
    tiles = open_map(content)
    tiles.set(2, 8, content.blocks.id_of("glass"))
    assert line_of_sight(tiles, EYE, (2, 8), SIZE)
    assert not line_of_sight(tiles, EYE, (3, 8), SIZE)


def test_open_doors_and_torches_do_not_block(content: Content) -> None:
    """Only solid blocks are in the way."""
    tiles = open_map(content)
    tiles.set(2, 8, content.blocks.id_of("wooden_door_open"))
    tiles.set(1, 8, content.blocks.id_of("torch"))
    assert line_of_sight(tiles, EYE, (3, 8), SIZE)


def test_a_block_diagonal_in_the_open_is_in_sight(content: Content) -> None:
    """Corners are fine when at least one side of them is open."""
    tiles = open_map(content)
    stone = content.blocks.id_of("stone")
    tiles.set(1, 9, stone)
    assert line_of_sight(tiles, EYE, (1, 9), SIZE)
    tiles.set(1, 8, stone)  # one flank closed, the other open
    assert line_of_sight(tiles, EYE, (1, 9), SIZE)


def test_no_squeezing_through_a_corner_gap(content: Content) -> None:
    """Two blocks that only touch at a corner shut the gap between them."""
    tiles = open_map(content)
    stone = content.blocks.id_of("stone")
    eye = (0.9 * SIZE, 8.9 * SIZE)  # close to the corner of tile (0, 8)
    tiles.set(1, 8, stone)
    tiles.set(0, 9, stone)
    assert not line_of_sight(tiles, eye, (1, 9), SIZE)
    tiles.set(1, 9, stone)
    assert not line_of_sight(tiles, eye, (1, 9), SIZE)
    assert not line_of_sight(tiles, EYE, (2, 10), SIZE)


def test_a_floor_at_a_glancing_angle_is_in_sight(content: Content) -> None:
    """The ground far ahead of a player standing on it can be worked on."""
    tiles = open_map(content)
    stone = content.blocks.id_of("stone")
    for x in range(-5, 10):
        tiles.set(x, FLOOR, stone)
    assert all(
        line_of_sight(tiles, EYE, (x, FLOOR), SIZE) for x in range(-4, 6)
    )


def test_a_creature_behind_a_wall_is_not_in_sight(content: Content) -> None:
    """A creature is seen if any tile it stands in is."""
    tiles = open_map(content)
    stone = content.blocks.id_of("stone")
    for y in range(4, 12):
        tiles.set(2, y, stone)
    behind = Rect(3 * SIZE, 8 * SIZE, SIZE, SIZE)
    assert not rect_in_sight(tiles, EYE, behind, SIZE)
    before = Rect(1 * SIZE, 8 * SIZE, SIZE, SIZE)
    assert rect_in_sight(tiles, EYE, before, SIZE)


def test_mining_through_a_wall_is_refused(content: Content) -> None:
    """The block behind the wall stays; the wall itself gives way."""
    game = walled(content)
    column, row = player_tile(game)
    assert column < WALL_X
    behind = (WALL_X + 1, row)
    game.tilemap.set(*behind, content.blocks.id_of("dirt"))
    run(game, 200, use=True, target=behind)
    assert game.tilemap.get(*behind) != AIR
    assert game.player.swing is None
    run(game, 300, use=True, target=(WALL_X, row))
    assert game.tilemap.get(WALL_X, row) == AIR


def test_placing_against_a_hidden_face_is_refused(content: Content) -> None:
    """A block that would rest on the far side of the wall is not placed."""
    game = walled(content)
    _, row = player_tile(game)
    game.inventory.slots[4] = ItemStack(content.items["dirt_block"], 9)
    game.inventory.select(4)
    behind = (WALL_X + 1, row)  # touches the wall, so it has support
    run(game, 40, place=True, target=behind)
    assert game.tilemap.get(*behind) == AIR
    near = (WALL_X - 1, row)  # the exposed face of the wall
    run(game, 40, place=True, target=near)
    assert game.tilemap.get(*near) != AIR


def test_openables_behind_a_wall_stay_shut(content: Content) -> None:
    """Doors, beds and signs through a wall do nothing."""
    game = walled(content)
    _, row = player_tile(game)
    blocks = content.blocks
    player = game.player
    tile = (WALL_X + 1, row)
    game.tilemap.set(*tile, blocks.id_of("wooden_door"))
    assert not game.toggle_door(player, tile)
    game.tilemap.set(*tile, blocks.id_of("bed"))
    assert not game.sleep_in(player, tile)
    game.tilemap.set(*tile, blocks.id_of("sign"))
    assert not game.write_sign_at(player, tile, "hi")
    # Without the wall in between the same bed works.
    knock_wall_down(game)
    game.tilemap.set(*tile, blocks.id_of("bed"))
    assert game.sleep_in(player, tile)


def test_a_chest_behind_a_wall_cannot_be_opened(content: Content) -> None:
    """The server ignores an open request for a chest hidden by blocks."""
    server = Server(
        content, walled_map(content), GameSetup(seed=1, spawn=(0, 0))
    )
    alice = join(server, content)
    world = alice.world
    assert world is not None
    chest = content.blocks.id_of("chest")
    behind = (WALL_X + 1, 9)
    near = (WALL_X - 1, 9)
    server.game.tilemap.set(*behind, chest)
    server.game.tilemap.set(*near, chest)
    alice.open_chest(*behind)
    step(server, [alice], 3)
    assert world.chest is None
    alice.open_chest(*near)
    step(server, [alice], 3)
    assert world.chest is not None


def test_a_creature_behind_a_wall_is_not_hit(content: Content) -> None:
    """Neither a punch nor a sword reaches a creature through blocks."""
    game = walled(content)
    _, row = player_tile(game)
    spot = (WALL_X + 1, row)
    mob = Mob(KINDS["slime"], (spot[0] * SIZE, spot[1] * SIZE))
    game.mobs[MOB_ID] = mob
    health = mob.health
    game.inventory.select(9)  # an empty slot: bare hands
    run(game, SWING_TICKS, use=True, target=spot)
    assert mob.health == health
    game.inventory.slots[5] = ItemStack(content.items["iron_sword"])
    game.inventory.select(5)
    run(game, SWING_TICKS, use=True, target=spot)
    assert mob.health == health
    knock_wall_down(game)
    mob.body.x = (WALL_X - 1) * SIZE
    run(game, SWING_TICKS, use=True, target=(WALL_X - 1, row))
    assert mob.health < health


def test_the_grappling_hook_sticks_to_the_near_side(content: Content) -> None:
    """Aimed through a wall, the hook latches onto the wall's near face."""
    game = walled(content)
    _, row = player_tile(game)
    game.inventory.slots[6] = ItemStack(content.items["grappling_hook"])
    game.inventory.select(6)
    run(game, SWING_TICKS)  # the hook gets ready
    run(game, 1, use=True, target=(WALL_X + 3, row))
    run(game, 60)
    hook = game.player.hook
    assert hook is not None
    assert hook.state is HookState.LATCHED
    assert hook.tile is not None
    assert hook.tile[0] == WALL_X


def test_the_smart_cursor_never_picks_a_hidden_block(content: Content) -> None:
    """It picks the wall, not what is behind it, and nothing out of reach."""
    game = walled(content)
    _, row = player_tile(game)
    cx, cy = game.player.body.center
    behind = ((WALL_X + 2) * SIZE, (row + 0.5) * SIZE)
    assert smart_target(game.tilemap, game.player, behind, SIZE) == (
        WALL_X,
        row,
    )
    far = (cx - 40 * SIZE, cy)
    assert smart_target(game.tilemap, game.player, far, SIZE) is None
    assert (
        smart_target(game.tilemap, game.player, game.player.eye, SIZE) is None
    )


def test_client_prediction_and_server_agree(content: Content) -> None:
    """`swing_tool` and the server's tick start a swing for the same tiles."""
    probe = walled(content)
    column, row = player_tile(probe)
    targets = [
        (x, y)
        for x in range(column - SCAN, column + SCAN + 1)
        for y in range(row - SCAN, row + SCAN)
    ]
    reached = {t: probe.player.can_reach(t, probe.tilemap) for t in targets}
    assert any(reached.values())
    assert not all(reached.values())
    for target in targets:
        client_side = walled(content)
        server_side = walled(content)
        client_side.player.use_cooldown = server_side.player.use_cooldown = (
            READY
        )
        inp = TickInput(use=True, target=target)
        started = swing_tool(
            client_side.player, inp, client_side.tilemap, SIZE
        )
        server_side.tick(inp)
        assert started == reached[target], target
        assert (server_side.player.swing is not None) == reached[target], (
            target
        )


@pytest.mark.parametrize("name", ["furnace", "chest"])
def test_stations_behind_walls_are_not_in_reach(
    content: Content, name: str
) -> None:
    """A block that a player could only touch through the wall is out."""
    game = walled(content)
    _, row = player_tile(game)
    block = content.blocks.id_of(name)
    game.tilemap.set(WALL_X + 1, row, block)
    assert not game.player.can_reach((WALL_X + 1, row), game.tilemap)
    game.tilemap.set(WALL_X - 1, row, block)
    assert game.player.can_reach((WALL_X - 1, row), game.tilemap)
