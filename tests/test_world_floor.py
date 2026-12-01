# Copyright (c) 2026 Schunche
"""The bottom of the world: deep basalt, and a floor nothing sinks below."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.config import GameMode
from sch5n.game.inventory import ItemStack
from sch5n.game.mining import HitResult, hand_hit, hit_tile
from sch5n.game.mobs import KINDS, Mob
from sch5n.game.physics import Body, move_and_collide
from sch5n.game.projectiles import ArrowWorld, Projectile, advance
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.net.client import SessionState
from sch5n.server.server import Server
from sch5n.world.io import terrain_from_json, terrain_to_json
from sch5n.world.terrain import (
    BOTTOM,
    FLOOR_ROWS,
    FLOOR_VERSION,
    MAX_CY,
    TERRAIN_VERSION,
    Terrain,
)
from sch5n.world.tilemap import CHUNK_SIZE, FLOOR_BLOCK, TileMap
from tests.test_server import join, step

if TYPE_CHECKING:
    from sch5n.game.content import Content

SIZE = 32
FLOOR = 64
"""Row of the hard floor in the test shaft."""
COLUMN = 4
"""The column of the shaft."""
SEED = 5
SCAN_CHUNKS = range(-3, 4)
"""Chunk columns of the world looked at."""
SETTLE_TICKS = 600
RAIN_TICKS = FLOOR * 6 + 60
"""Ticks for a drop of water to run down the whole shaft."""
HIGH = 2
VARIANTS = 8
"""Texture variants of deep basalt."""
MIN_EDGE_HEIGHTS = 3
"""Different thicknesses a rough top edge shows at least."""
MOB_ID = 900
"""A row near the top of the shaft."""


def shaft(content: Content, mode: GameMode = GameMode.SURVIVAL) -> Game:
    """Make a game with a deep shaft of air over a hard floor.

    The map is a fixed one with no layer of rock at the bottom, like an
    old world or an edited map.

    Returns:
        Game: The game; the player stands on a ledge, away from the shaft.

    """
    tiles = TileMap(content.blocks)
    stone = content.blocks.id_of("stone")
    for x in range(-12, 3):
        tiles.set(x, HIGH + 8, stone)
    for y in range(FLOOR):
        tiles.set(COLUMN - 1, y, stone)
        tiles.set(COLUMN + 1, y, stone)
    tiles.floor = FLOOR
    game = Game(
        content, tiles, GameSetup(seed=1, spawn=(-6 * SIZE, 0), mode=mode)
    )
    game.tick(TickInput())
    return game


def run(game: Game, ticks: int) -> None:
    """Let the game run."""
    for _ in range(ticks):
        game.tick(TickInput())


def bottom_layer(
    content: Content, version: int = TERRAIN_VERSION
) -> list[np.ndarray]:
    """Make the lowest chunks of some columns of a world.

    Returns:
        list[np.ndarray]: The tiles of each chunk of the bottom chunk row.

    """
    terrain = Terrain(content.blocks, SEED, version=version)
    chunks = [terrain.chunk(cx, MAX_CY) for cx in SCAN_CHUNKS]
    return [c.blocks for c in chunks if c is not None]


def test_deep_basalt_is_a_block_nothing_gives_or_places(
    content: Content,
) -> None:
    """The layer has eight variants, breaks to nothing and has no item."""
    block = content.blocks.by_name(FLOOR_BLOCK)
    assert block.spec.solid
    assert block.spec.unbreakable
    assert len(block.spec.textures) == VARIANTS
    assert FLOOR_BLOCK not in content.items
    for item in content.items:
        assert item.spec.places != FLOOR_BLOCK, item.name
    for other in content.blocks:
        assert other.spec.drop != FLOOR_BLOCK, other.name
        assert all(e.item != FLOOR_BLOCK for e in other.spec.extra_drops)


def test_the_bottom_of_a_new_world_is_a_rough_layer(content: Content) -> None:
    """Several rows of basalt close the world, with a ragged top edge."""
    basalt = content.blocks.id_of(FLOOR_BLOCK)
    low, high = FLOOR_ROWS
    tops: set[int] = set()
    variants: set[int] = set()
    terrain = Terrain(content.blocks, SEED)
    for cx in SCAN_CHUNKS:
        chunk = terrain.chunk(cx, MAX_CY)
        assert chunk is not None
        tiles = chunk.blocks == basalt
        variants |= set(np.unique(chunk.variants[tiles]).tolist())
        base = MAX_CY * CHUNK_SIZE
        for column in range(CHUNK_SIZE):
            rows = np.flatnonzero(tiles[:, column])
            first = int(rows[0])
            assert rows.tolist() == list(range(first, CHUNK_SIZE)), "gaps"
            thick = BOTTOM - (base + first)
            assert low <= thick <= high
            tops.add(thick)
    assert len(tops) >= MIN_EDGE_HEIGHTS
    assert variants == set(range(VARIANTS))


def test_only_the_bottom_rows_are_basalt(content: Content) -> None:
    """Higher chunks hold none of it, and nothing is made below the world."""
    basalt = content.blocks.id_of(FLOOR_BLOCK)
    terrain = Terrain(content.blocks, SEED)
    for cx in SCAN_CHUNKS:
        for cy in range(MAX_CY):
            chunk = terrain.chunk(cx, cy)
            assert chunk is None or not (chunk.blocks == basalt).any()
        assert terrain.chunk(cx, MAX_CY + 1) is None


def test_old_terrain_has_no_layer(content: Content) -> None:
    """Worlds made before the layer keep their ground as it was."""
    assert FLOOR_VERSION <= TERRAIN_VERSION
    basalt = content.blocks.id_of(FLOOR_BLOCK)
    for blocks in bottom_layer(content, FLOOR_VERSION - 1):
        assert not (blocks == basalt).any()
    for blocks in bottom_layer(content):
        assert (blocks == basalt).any()


def test_the_layer_does_not_depend_on_the_order(content: Content) -> None:
    """A chunk is the same whichever chunk was made first."""
    first = bottom_layer(content)
    second = bottom_layer(content)
    assert all((a == b).all() for a, b in zip(first, second, strict=True))


def test_the_terrain_version_is_saved(content: Content) -> None:
    """A saved world keeps its terrain version, so old ones get no layer."""
    for version in (FLOOR_VERSION - 1, TERRAIN_VERSION):
        tiles = TileMap(content.blocks)
        tiles.terrain = Terrain(content.blocks, SEED, version=version)
        tiles.ensure(0, MAX_CY)
        again = terrain_from_json(terrain_to_json(tiles), content.blocks)
        assert again.terrain is not None
        assert again.terrain.version == version


def test_nothing_breaks_it(content: Content) -> None:
    """No tool, no hand and no creative blow takes a block of it away."""
    tiles = TileMap(content.blocks)
    basalt = content.blocks.id_of(FLOOR_BLOCK)
    tiles.set(0, 0, basalt)
    for _ in range(2000):
        assert hand_hit(tiles, 0, 0).result is HitResult.WRONG_TOOL
        for item in content.items:
            if item.is_tool:
                assert hit_tile(tiles, 0, 0, item).result is not (
                    HitResult.BROKEN
                )
    assert tiles.get(0, 0) == basalt
    assert tiles.damage.get((0, 0)) is None


def beside_player(game: Game) -> tuple[int, int]:
    """Find the tile left of the player and the one right of them.

    Returns:
        tuple[int, int]: Columns left and right, on the player's row.

    """
    column = int(game.player.body.center[0] // SIZE)
    return column - 1, column + 1


def test_a_creative_blow_does_not_break_it(content: Content) -> None:
    """Creative breaks anything at once, except the layer."""
    game = shaft(content, GameMode.CREATIVE)
    basalt = content.blocks.id_of(FLOOR_BLOCK)
    stone = content.blocks.id_of("stone")
    run(game, SETTLE_TICKS)
    row = int(game.player.body.center[1] // SIZE)
    left, right = beside_player(game)
    game.tilemap.set(left, row, basalt)
    game.tilemap.set(right, row, stone)
    for tile in ((left, row), (right, row)):
        for _ in range(30):
            game.tick(TickInput(use=True, target=tile))
    assert game.tilemap.get(left, row) == basalt
    assert game.tilemap.get(right, row) == 0  # stone is not spared


def test_it_cannot_be_dug_by_a_player_with_a_pickaxe(content: Content) -> None:
    """A survival player swinging the best pickaxe leaves it standing."""
    game = shaft(content)
    basalt = content.blocks.id_of(FLOOR_BLOCK)
    run(game, SETTLE_TICKS)
    player = game.player
    near = int(player.body.center[1] // SIZE)
    column, other = beside_player(game)
    game.tilemap.set(column, near, basalt)
    game.tilemap.set(other, near, content.blocks.id_of("stone"))
    inventory = player.inventory
    pick = next(
        item
        for item in content.items
        if item.is_tool and "pickaxe" in item.spec.tool_power
    )
    inventory.slots[inventory.selected] = ItemStack(pick)
    for _ in range(600):
        game.tick(TickInput(use=True, target=(other, near)))
    assert game.tilemap.get(other, near) == 0  # the pickaxe does dig stone
    for _ in range(600):
        game.tick(TickInput(use=True, target=(column, near)))
    assert game.tilemap.get(column, near) == basalt


def test_the_floor_reads_as_basalt_and_takes_nothing(content: Content) -> None:
    """From the floor row down every tile is unbreakable and unchangeable."""
    tiles = TileMap(content.blocks)
    tiles.floor = FLOOR
    basalt = content.blocks.id_of(FLOOR_BLOCK)
    assert tiles.get(0, FLOOR - 1) == 0
    for y in (FLOOR, FLOOR + 1, 10_000):
        assert tiles.get(0, y) == basalt
        assert tiles.is_solid(0, y)
        tiles.set(0, y, content.blocks.id_of("dirt"))
        tiles.set_wall(0, y, 1)
        assert tiles.get(0, y) == basalt
        assert tiles.get_wall(0, y) == 0
    assert not tiles.chunks
    assert tiles.any_solid(0, FLOOR - 1, 1, FLOOR + 1)
    assert not tiles.any_solid(0, FLOOR - 2, 1, FLOOR)
    below = tiles.region(0, FLOOR - 1, 2, FLOOR + 2)
    assert below[0].tolist() == [0, 0]
    assert (below[1:] == basalt).all()
    assert (tiles.region(0, FLOOR + 5, 3, FLOOR + 9) == basalt).all()


def test_a_body_below_the_floor_is_put_back_on_it(content: Content) -> None:
    """The physics lifts a body that got below the floor onto it."""
    tiles = TileMap(content.blocks)
    tiles.floor = FLOOR
    body = Body(0.0, (FLOOR + 5) * SIZE, 20.0, 40.0)
    hits = move_and_collide(body, 0.0, 0.0, tiles, SIZE)
    assert body.y + body.h == FLOOR * SIZE
    assert hits.down
    fast = Body(0.0, (FLOOR - 1) * SIZE, 20.0, 40.0)
    move_and_collide(fast, 0.0, 30.0, tiles, SIZE)
    assert fast.y + fast.h == FLOOR * SIZE


def test_a_player_stands_on_the_floor(content: Content) -> None:
    """Falling down the shaft ends on the floor, not in the void."""
    game = shaft(content, GameMode.CREATIVE)
    body = game.player.body
    body.x, body.y = COLUMN * SIZE + 4, 0
    body.vx = body.vy = 0.0
    run(game, SETTLE_TICKS)
    assert body.y + body.h == FLOOR * SIZE


def test_a_creature_stands_on_the_floor(content: Content) -> None:
    """Creatures do not sink out of the world either."""
    game = shaft(content)
    mob = Mob(KINDS["slime"], (COLUMN * SIZE + 2, 0))
    game.mobs[MOB_ID] = mob
    for _ in range(SETTLE_TICKS):
        game.tick(TickInput())
        mob.health = 99
        if MOB_ID not in game.mobs:
            break
    assert mob.body.y + mob.body.h <= FLOOR * SIZE


def test_a_dropped_item_lies_on_the_floor(content: Content) -> None:
    """Items fall to the floor and stay in the world."""
    game = shaft(content)
    dropped = game.drop(ItemStack(content.items["stick"]), (COLUMN, HIGH))
    run(game, SETTLE_TICKS)
    assert dropped in game.floating_items
    assert dropped.body.y + dropped.body.h <= FLOOR * SIZE


def test_falling_sand_lands_on_the_floor(content: Content) -> None:
    """Sand rests on the floor and no tile appears below it."""
    game = shaft(content)
    sand = content.blocks.id_of("sand")
    game.tilemap.set(COLUMN, HIGH, sand)
    run(game, FLOOR * 6)
    assert game.tilemap.get(COLUMN, FLOOR - 1) == sand
    assert game.tilemap.get(COLUMN, HIGH) == 0
    assert all(cy < FLOOR // CHUNK_SIZE for _cx, cy in game.tilemap.chunks)


def test_water_pools_on_the_floor(content: Content) -> None:
    """Water runs down the shaft and stops on the floor, none leaks out."""
    game = shaft(content)
    water = content.blocks.id_of("water")
    game.tilemap.set(COLUMN, HIGH, water)
    run(game, RAIN_TICKS)
    assert game.tilemap.get(COLUMN, FLOOR - 1) == water
    assert all(cy < FLOOR // CHUNK_SIZE for _cx, cy in game.tilemap.chunks)


def test_an_arrow_stops_at_the_floor(content: Content) -> None:
    """An arrow shot down into the floor is spent there."""
    tiles = TileMap(content.blocks)
    tiles.floor = FLOOR
    landed: list[Projectile] = []
    arrow = Projectile(
        "arrow", COLUMN * SIZE, (FLOOR - 2) * SIZE, 0.0, 6.0, 1, hostile=False
    )
    arrows = {1: arrow}
    world = ArrowWorld(
        tiles,
        SIZE,
        {},
        {},
        lambda *_: None,
        lambda *_: None,
        landed.append,
    )
    for _ in range(60):
        advance(arrows, world)
    assert not arrows
    assert landed == [arrow]
    assert FLOOR * SIZE <= arrow.y < (FLOOR + 1) * SIZE


def test_a_world_with_terrain_gets_the_floor(content: Content) -> None:
    """Generated worlds close at their bottom row, even old ones."""
    for version in (FLOOR_VERSION - 1, FLOOR_VERSION):
        tiles = TileMap(content.blocks)
        tiles.terrain = Terrain(content.blocks, SEED, version=version)
        game = Game(content, tiles, GameSetup(seed=1))
        assert game.tilemap.floor == BOTTOM
    fixed = Game(content, TileMap(content.blocks), GameSetup(seed=1))
    assert fixed.tilemap.floor is None


def test_old_world_with_a_dug_out_bottom_still_has_a_floor(
    content: Content,
) -> None:
    """Where the layer is missing, a player lands on the floor row."""
    tiles = TileMap(content.blocks)
    tiles.terrain = Terrain(content.blocks, SEED, version=FLOOR_VERSION - 1)
    game = Game(content, tiles, GameSetup(seed=1, mode=GameMode.CREATIVE))
    column = int(game.player.body.x // SIZE)
    tiles.ensure(column >> 5, MAX_CY)
    stone = content.blocks.id_of("stone")
    for y in range(BOTTOM - 40, BOTTOM):
        tiles.set(column - 1, y, stone)
        tiles.set(column, y, 0)
        tiles.set(column + 1, y, stone)
    body = game.player.body
    body.x, body.y = column * SIZE + 6, (BOTTOM - 30) * SIZE
    body.vx = body.vy = 0.0
    run(game, 200)
    assert body.y + body.h == BOTTOM * SIZE


def test_the_client_agrees_with_the_server_about_the_floor(
    content: Content,
) -> None:
    """The welcome tells the floor, so prediction does not differ."""
    tiles = TileMap(content.blocks)
    tiles.terrain = Terrain(content.blocks, SEED)
    server = Server(content, tiles, GameSetup(seed=1, host_player=False))
    session = join(server, content)
    assert session.state is SessionState.PLAYING
    assert session.world is not None
    assert session.world.tilemap.floor == BOTTOM
    step(server, [session], 2)
    flat = Server(
        content,
        TileMap(content.blocks),
        GameSetup(seed=1, host_player=False),
    )
    other = join(flat, content)
    assert other.world is not None
    assert other.world.tilemap.floor is None
