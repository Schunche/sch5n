# Copyright (c) 2026 Schunche
"""Liquid runs whenever a tile beside it changes, however it changed."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import numpy as np
import pytest

from sch5n.game.config import GameMode
from sch5n.game.content import AIR
from sch5n.game.fluids import Fluids
from sch5n.game.inventory import ItemStack
from sch5n.game.plants import grow_tree
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.server.server import Server
from sch5n.world.tilemap import CHUNK_SIZE, Chunk, TileMap
from tests.test_server import join, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from collections.abc import Callable

    from sch5n.game.content import Content
    from sch5n.net.client import ClientSession
    from sch5n.world.terrain import Terrain

SIZE = 32
FLOOR = 10
"""Top row of the dirt of `flat_world`."""
NEAR = 2
"""A column close to the player, who stands at column 0."""
FLOW_TICKS = 300


def start(
    content: Content, mode: GameMode = GameMode.SURVIVAL
) -> tuple[Game, Callable[[], set[tuple[int, int]]]]:
    """Start a game on flat ground that records every tile reported changed.

    Returns:
        tuple[Game, Callable]: The game, and a function that gives the
        tiles woken so far (and forgets them).

    """
    game = Game(
        content,
        flat_world(content),
        GameSetup(seed=1, spawn=(0, 0), mode=mode),
    )
    game.tick(TickInput())
    woken: list[tuple[int, int]] = []
    original = game.tilemap.on_change

    def record(x: int, y: int) -> None:
        woken.append((x, y))
        if original is not None:
            original(x, y)

    game.tilemap.on_change = record
    game.tilemap.changes = []

    def taken() -> set[tuple[int, int]]:
        result = set(woken)
        woken.clear()
        return result

    return game, taken


def changed_tiles(game: Game) -> set[tuple[int, int]]:
    """Tiles the map was told to change since the last look.

    Returns:
        set[tuple[int, int]]: The tiles.

    """
    changes = game.tilemap.changes or []
    game.tilemap.changes = []
    return {(x, y) for x, y, _block, _variant in changes}


def hold(game: Game, content: Content, item: str) -> None:
    """Hold only this item."""
    inventory = game.player.inventory
    for index in range(len(inventory)):
        inventory.slots[index] = None
    inventory.slots[inventory.selected] = ItemStack(content.items[item])


def test_the_tile_map_reports_what_changes(content: Content) -> None:
    """Only a tile that becomes another block is reported, once."""
    tiles = TileMap(content.blocks)
    seen: list[tuple[int, int]] = []
    tiles.on_change = lambda x, y: seen.append((x, y))
    stone = content.blocks.id_of("stone")
    tiles.set(1, 2, stone)
    tiles.set(1, 2, stone, 1)  # a new texture is no new block
    tiles.set(1, 2, AIR)
    tiles.set(5, 5, AIR)  # nothing there before, nothing now
    assert seen == [(1, 2), (1, 2)]


def check_woken(game: Game, taken: Callable[[], set[tuple[int, int]]]) -> None:
    """Assert that the path changed tiles and every one was reported."""
    changed = changed_tiles(game)
    assert changed
    assert changed <= taken()


def dig(
    game: Game, content: Content, item: str, tile: tuple[int, int]
) -> None:
    """Break a block with a tool, the way a player does."""
    hold(game, content, item)
    for _ in range(600):
        game.tick(TickInput(use=True, target=tile))
        if game.tilemap.get(*tile) == AIR:
            return
    pytest.fail("the block did not break")


def test_felling_a_tree_wakes_every_tile(content: Content) -> None:
    """The logs and leaves of a felled tree all tell the water."""
    game, taken = start(content)
    blocks = content.blocks
    for y in (9, 8):
        game.tilemap.set(NEAR, y, blocks.id_of("oak_log"))
    for x in (NEAR - 1, NEAR, NEAR + 1):
        game.tilemap.set(x, 7, blocks.id_of("oak_leaf"))
    taken()
    changed_tiles(game)
    dig(game, content, "iron_axe", (NEAR, 9))
    assert game.tilemap.get(NEAR, 7) == AIR
    assert changed_tiles(game) >= {(NEAR, 8), (NEAR, 7), (NEAR - 1, 7)}
    assert {(NEAR, 8), (NEAR, 7), (NEAR - 1, 7)} <= taken()


def test_a_bed_going_wakes_both_halves(content: Content) -> None:
    """The partner that goes with a broken bed half wakes the water too."""
    game, taken = start(content)
    blocks = content.blocks
    game.tilemap.set(NEAR, 9, blocks.id_of("bed"))
    game.tilemap.set(NEAR + 1, 9, blocks.id_of("bed_right"))
    taken()
    changed_tiles(game)
    dig(game, content, "iron_axe", (NEAR, 9))
    assert game.tilemap.get(NEAR + 1, 9) == AIR
    assert (NEAR + 1, 9) in changed_tiles(game)
    assert (NEAR + 1, 9) in taken()


def test_picking_a_sapling_by_hand_wakes_the_water(content: Content) -> None:
    """A plant taken whole leaves a gap the water may run into."""
    game, taken = start(content)
    game.tilemap.set(NEAR, 9, content.blocks.id_of("oak_sapling"))
    game.inventory.select(7)
    taken()
    changed_tiles(game)
    for _ in range(60):
        game.tick(TickInput(use=True, target=(NEAR, 9)))
    assert game.tilemap.get(NEAR, 9) == AIR
    check_woken(game, taken)


def test_a_plant_losing_its_ground_wakes_the_water(content: Content) -> None:
    """The sapling that breaks for want of ground tells the water."""
    game, taken = start(content)
    game.tilemap.set(NEAR, 9, content.blocks.id_of("oak_sapling"))
    game.tilemap.set(NEAR, FLOOR, AIR)
    taken()
    changed_tiles(game)
    for _ in range(12):
        game.tick(TickInput())
    assert game.tilemap.get(NEAR, 9) == AIR
    assert (NEAR, 9) in changed_tiles(game)
    assert (NEAR, 9) in taken()


def test_a_falling_block_wakes_where_it_was_and_is(content: Content) -> None:
    """Every step of a falling block wakes the liquid beside it."""
    game, taken = start(content)
    game.tilemap.set(NEAR, 5, content.blocks.id_of("sand"))
    taken()
    changed_tiles(game)
    for _ in range(80):
        game.tick(TickInput())
    assert game.tilemap.get(NEAR, 9) == content.blocks.id_of("sand")
    check_woken(game, taken)


def test_doors_wake_the_water(content: Content) -> None:
    """A door swinging open or shut swaps blocks beside the water."""
    game, taken = start(content)
    game.tilemap.set(NEAR, 9, content.blocks.id_of("wooden_door"))
    taken()
    changed_tiles(game)
    assert game.toggle_door(game.player, (NEAR, 9))
    check_woken(game, taken)
    assert game.toggle_door(game.player, (NEAR, 9))
    check_woken(game, taken)


def test_tilling_wakes_the_water(content: Content) -> None:
    """Farmland made from dirt wakes the water around it."""
    game, taken = start(content)
    hold(game, content, "wooden_hoe")
    taken()
    changed_tiles(game)
    for _ in range(60):
        game.tick(TickInput(place=True, target=(NEAR, FLOOR)))
    assert game.tilemap.get(NEAR, FLOOR) == content.blocks.id_of("farmland")
    check_woken(game, taken)


def test_growing_plants_wakes_the_water(content: Content) -> None:
    """A sapling growing into a tree wakes the liquid around each tile."""
    game, taken = start(content)
    game.tilemap.set(NEAR, 9, content.blocks.id_of("oak_sapling"))
    taken()
    changed_tiles(game)
    assert grow_tree(game.tilemap, NEAR, 9)
    check_woken(game, taken)


def test_grass_smothering_wakes_the_water(content: Content) -> None:
    """Grass turning back to dirt goes through the same door."""
    game, taken = start(content)
    game.tilemap.set(NEAR, FLOOR, content.blocks.id_of("grass"))
    game.tilemap.set(NEAR, 9, content.blocks.id_of("stone"))
    taken()
    changed_tiles(game)
    game.garden.smothering[NEAR, FLOOR] = 1
    for _ in range(3):
        game.tick(TickInput())
    assert game.tilemap.get(NEAR, FLOOR) == content.blocks.id_of("dirt")
    check_woken(game, taken)


def test_creative_smashing_wakes_the_water(content: Content) -> None:
    """A block a creative player smashes lets the water in."""
    game, taken = start(content, GameMode.CREATIVE)
    game.tilemap.set(NEAR, 9, content.blocks.id_of("stone"))
    taken()
    changed_tiles(game)
    for _ in range(60):
        game.tick(TickInput(use=True, target=(NEAR, 9)))
    assert game.tilemap.get(NEAR, 9) == AIR
    check_woken(game, taken)


def test_a_crystal_losing_its_hold_wakes_the_water(content: Content) -> None:
    """What drops off a lost block wakes the water as well."""
    game, taken = start(content)
    crystal = content.blocks.id_of("glow_crystal")
    game.tilemap.set(NEAR, 9, crystal)
    taken()
    changed_tiles(game)
    dig(game, content, "iron_pickaxe", (NEAR, FLOOR))
    for _ in range(12):
        game.tick(TickInput())
    assert game.tilemap.get(NEAR, 9) == AIR
    assert (NEAR, 9) in taken()


def test_mining_wakes_the_water(content: Content) -> None:
    """The plain way: digging a block out with a pickaxe."""
    game, taken = start(content)
    taken()
    changed_tiles(game)
    for _ in range(300):
        game.tick(TickInput(use=True, target=(NEAR, FLOOR)))
        if game.tilemap.get(NEAR, FLOOR) == AIR:
            break
    check_woken(game, taken)


def carve_pit(game: Game, column: int, depth: int) -> None:
    """Dig out a column of the floor."""
    for y in range(FLOOR, FLOOR + depth):
        game.tilemap.set(column, y, AIR)


def surface_is_right(game: Game, content: Content) -> bool:
    """Whether every water tile has the surface texture only on top.

    Returns:
        bool: `True` if so.

    """
    water = content.blocks.id_of("water")
    tiles = game.tilemap
    return all(
        tiles.get_variant(x, y) == int(tiles.get(x, y - 1) == AIR)
        for x in range(-30, 30)
        for y in range(-10, 20)
        if tiles.get(x, y) == water
    )


def test_poured_water_runs_into_a_hole_and_has_the_right_top(
    content: Content,
) -> None:
    """A bucket of water emptied above a pit fills it from the bottom."""
    game, _ = start(content)
    carve_pit(game, NEAR + 1, 2)
    hold(game, content, "water_bucket")
    for _ in range(30):
        game.tick(TickInput())
    game.tick(TickInput(place=True, target=(NEAR + 1, 8)))
    water = content.blocks.id_of("water")
    for _ in range(FLOW_TICKS):
        game.tick(TickInput())
    assert game.tilemap.get(NEAR + 1, FLOOR + 1) == water
    assert game.tilemap.get(NEAR + 1, 8) == AIR
    assert surface_is_right(game, content)


def test_water_that_ran_does_not_keep_a_stale_surface(
    content: Content,
) -> None:
    """A moved tile of water gets the texture of its new spot."""
    game, _ = start(content)
    water = content.blocks.id_of("water")
    carve_pit(game, NEAR + 1, 3)
    game.tilemap.set(NEAR + 1, 9, water, 1)
    game.tilemap.set(NEAR + 1, 8, water, 1)  # a wrong texture to begin with
    for _ in range(FLOW_TICKS):
        game.tick(TickInput())
    assert game.tilemap.get(NEAR + 1, FLOOR + 2) == water
    assert game.tilemap.get(NEAR + 1, FLOOR + 1) == water
    assert game.tilemap.get_variant(NEAR + 1, FLOOR + 1) == 1
    assert game.tilemap.get_variant(NEAR + 1, FLOOR + 2) == 0
    assert surface_is_right(game, content)


def test_covering_water_takes_its_surface_away(content: Content) -> None:
    """Building on a pool makes its top an ordinary tile of water."""
    game, _ = start(content)
    water = content.blocks.id_of("water")
    game.tilemap.set(NEAR, 9, water, 1)
    game.tilemap.set(NEAR + 1, 9, water, 1)
    game.tilemap.set(NEAR, 8, content.blocks.id_of("stone"))
    assert game.tilemap.get_variant(NEAR, 9) == 0
    assert game.tilemap.get_variant(NEAR + 1, 9) == 1
    game.tilemap.set(NEAR, 8, AIR)
    assert game.tilemap.get_variant(NEAR, 9) == 1


def lake(game: Game, content: Content) -> None:
    """Dig a pool x 5..9 of two rows and fill it with water."""
    water = content.blocks.id_of("water")
    for x in range(5, 10):
        for y in (FLOOR, FLOOR + 1):
            game.tilemap.set(x, y, water, int(y == FLOOR))


def test_digging_into_a_lake_from_the_side_floods_the_tunnel(
    content: Content,
) -> None:
    """Breaking the bank next to a lake lets the water in."""
    game, _ = start(content)
    lake(game, content)
    water = content.blocks.id_of("water")
    for y in (FLOOR, FLOOR + 1):
        game.tilemap.set(4, y, AIR)
        game.fluids.wake(4, y)
    for _ in range(FLOW_TICKS):
        game.tick(TickInput())
    assert game.tilemap.get(4, FLOOR + 1) == water


def test_digging_below_a_lake_drains_it_into_the_hole(
    content: Content,
) -> None:
    """A hole under the lake bed swallows the water above it."""
    game, _ = start(content)
    lake(game, content)
    water = content.blocks.id_of("water")
    before = int(np.count_nonzero(game.tilemap.region(0, 0, 20, 30) == water))
    game.tilemap.set(7, FLOOR + 2, AIR)  # the last row above the void
    for _ in range(FLOW_TICKS):
        game.tick(TickInput())
    assert game.tilemap.get(7, FLOOR + 2) == water
    after = int(np.count_nonzero(game.tilemap.region(0, 0, 20, 30) == water))
    assert after == before
    assert surface_is_right(game, content)


def test_unsettled_water_runs_once_the_game_starts(content: Content) -> None:
    """Water left hanging over a hole in a loaded world falls on its own."""
    tiles = flat_world(content)
    water = content.blocks.id_of("water")
    for y in (FLOOR, FLOOR + 1):
        tiles.set(NEAR + 1, y, AIR)
    tiles.set(NEAR + 1, 9, water, 1)
    game = Game(content, tiles, GameSetup(seed=1, spawn=(0, 0)))
    assert (NEAR + 1, 9) in game.fluids.active
    for _ in range(FLOW_TICKS):
        game.tick(TickInput())
    assert tiles.get(NEAR + 1, FLOOR + 1) == water
    assert tiles.get(NEAR + 1, 9) == AIR


class Tableland:
    """Terrain that makes one chunk: a stone floor with water over a hole."""

    def __init__(self, content: Content) -> None:
        """Remember the blocks the chunk is made of."""
        self.stone = content.blocks.id_of("stone")
        self.water = content.blocks.id_of("water")

    def chunk(self, cx: int, cy: int) -> Chunk | None:
        """Make the chunk, or nothing for any other.

        Returns:
            Chunk | None: The chunk.

        """
        if (cx, cy) != (0, 0):
            return None
        chunk = Chunk()
        chunk.blocks[20:, :] = self.stone
        chunk.blocks[20:23, 10] = AIR
        chunk.blocks[19, 10] = self.water
        chunk.filled = int(np.count_nonzero(chunk.blocks))
        return chunk


def tableland(content: Content) -> tuple[TileMap, Fluids]:
    """Make a streamed map with its water, hooked up as a game does.

    Returns:
        tuple[TileMap, Fluids]: The map and its water.

    """
    tiles = TileMap(content.blocks)
    tiles.terrain = cast("Terrain", Tableland(content))
    fluids = Fluids(tiles, np.random.default_rng(1))
    tiles.on_chunk = fluids.settle
    tiles.on_change = fluids.changed
    return tiles, fluids


def test_freshly_made_chunks_are_settled(content: Content) -> None:
    """Water a new chunk has over a hole runs without anything touching it."""
    tiles, fluids = tableland(content)
    water = content.blocks.id_of("water")
    assert not fluids.active
    tiles.ensure(0, 0)
    assert (10, 19) in fluids.active
    for _ in range(40):
        fluids.step()
    assert tiles.get(10, 22) == water
    assert tiles.get(10, 19) == AIR
    assert tiles.get_variant(10, 22) == 1  # nothing above it but water


def test_water_never_runs_into_chunks_not_made_yet(content: Content) -> None:
    """Edges of the generated land are walls to the water."""
    tiles, fluids = tableland(content)
    water = content.blocks.id_of("water")
    tiles.ensure(0, 0)
    last = CHUNK_SIZE - 1
    tiles.set(last, 19, water)
    tiles.set(last, 20, AIR)
    for _ in range(40):
        fluids.step()
        assert (1, 0) not in tiles.chunks
    assert tiles.get(last, 20) == water


def test_clients_see_water_run(content: Content) -> None:
    """In multiplayer the water's moves reach the clients' maps."""
    server = Server(
        content, flat_world(content), GameSetup(seed=1, spawn=(0, 0))
    )
    session: ClientSession = join(server, content)
    tiles = server.game.tilemap
    water = content.blocks.id_of("water")
    for y in (FLOOR, FLOOR + 1):
        tiles.set(NEAR + 4, y, AIR)
    tiles.set(NEAR + 4, 9, water, 1)
    step(server, [session], 400)
    assert session.world is not None
    mirror = session.world.tilemap
    assert tiles.get(NEAR + 4, FLOOR + 1) == water
    for x in range(NEAR + 2, NEAR + 7):
        for y in range(6, FLOOR + 3):
            assert mirror.get(x, y) == tiles.get(x, y)
            assert mirror.get_variant(x, y) == tiles.get_variant(x, y)
