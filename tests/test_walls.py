# Copyright (c) 2026 Schunche
"""Background walls: the second layer of the world, behind the blocks."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.client.render.lightmap import sky_light
from sch5n.error.exceptions import ParseError
from sch5n.game.content import AIR
from sch5n.game.crafting import crafted
from sch5n.game.inventory import CRAFTING_SIDE, Inventory, ItemStack
from sch5n.game.mining import can_place_wall, hammer_hit
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.net.client import SessionState
from sch5n.net.protocol import PROTOCOL_VERSION, decode_chunks, encode_chunks
from sch5n.server.server import Server
from sch5n.world.io import (
    load_tilemap,
    map_file,
    terrain_from_json,
    terrain_to_json,
    tilemap_from_json,
    tilemap_to_json,
)
from sch5n.world.save import load_world, save_world, world_path
from sch5n.world.terrain import BOTTOM, Terrain
from sch5n.world.tilemap import CHUNK_SIZE, TileMap
from tests.test_server import join, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content

SEED = 4242
TILE = 32
SLOT = 2
"""Inventory slot the tests put items in."""
SPAWN = GameSetup(seed=1, spawn=(0, 0))
FLOOR = 10
"""Top row of `flat_world`; the air above it is row 9."""
HAMMER_TICKS = 80
PLACE_TICKS = 40
PROTOCOL_WITH_WALLS = 24
WALL_CRAFT_AMOUNT = 4
STACK = 5
"""Walls in the stack the tests hold."""
OLD_TERRAIN = 2
"""Terrain version that has no walls."""
WALLED_TILES = 2
"""Tiles with a wall in the sample region."""


@pytest.fixture
def game(content: Content) -> Game:
    """Start a survival game on a flat world.

    Returns:
        Game: The game.

    """
    return Game(content, flat_world(content), SPAWN)


def wall(content: Content, name: str) -> int:
    """Look up a wall id.

    Returns:
        int: The id.

    """
    return content.blocks.wall_id_of(name)


def hold(game: Game, content: Content, name: str, amount: int = STACK) -> None:
    """Put an item in the hand of the host player."""
    game.inventory.slots[SLOT] = ItemStack(content.items[name], amount)
    game.inventory.select(SLOT)


def use(game: Game, ticks: int, **kwargs: object) -> None:
    """Advance the game with the same input every tick."""
    for _ in range(ticks):
        game.tick(TickInput(**kwargs))  # type: ignore[arg-type]


def sample_world(content: Content) -> TileMap:
    """Make a small map with blocks, walls behind blocks and lone walls.

    Returns:
        TileMap: The map.

    """
    tilemap = TileMap(content.blocks)
    tilemap.set(0, 0, content.blocks.id_of("stone"), 1)
    tilemap.set_wall(0, 0, wall(content, "dirt_backwall"))
    tilemap.set_wall(40, -7, wall(content, "plank_backwall"))
    tilemap.set_wall(-33, 70, wall(content, "glass_backwall"))
    return tilemap


# The layer itself.


def test_walls_are_a_layer_of_their_own(content: Content) -> None:
    """Walls do not touch blocks; a chunk with only walls is kept."""
    tilemap = TileMap(content.blocks)
    plank = wall(content, "plank_backwall")
    assert tilemap.get_wall(3, 3) == 0
    tilemap.set_wall(3, 3, plank)
    assert tilemap.get_wall(3, 3) == plank
    assert tilemap.get(3, 3) == AIR
    assert len(tilemap) == 0
    assert tilemap.bounds() is None
    assert list(tilemap.iter_walls()) == [(3, 3, plank)]
    tilemap.set(3, 3, content.blocks.id_of("stone"))
    tilemap.set(3, 3, AIR)
    assert tilemap.get_wall(3, 3) == plank  # still there
    tilemap.set_wall(3, 3, 0)
    assert not tilemap.chunks  # nothing left, so the chunk is gone


def test_wall_changes_are_recorded(content: Content) -> None:
    """A map that tracks changes lists wall changes apart from blocks."""
    tilemap = TileMap(content.blocks)
    tilemap.wall_changes = []
    dirt = wall(content, "dirt_backwall")
    tilemap.set_wall(1, 2, dirt)
    tilemap.set_wall(1, 2, dirt)  # no change
    tilemap.set_wall(1, 2, 0)
    assert tilemap.wall_changes == [(1, 2, dirt), (1, 2, 0)]


def test_wall_region(content: Content) -> None:
    """A rectangle of walls is read across chunks."""
    tilemap = sample_world(content)
    region = tilemap.wall_region(-1, -8, 41, 1)
    assert region.shape == (9, 42)
    assert region[8, 1] == wall(content, "dirt_backwall")
    assert region[1, 41] == wall(content, "plank_backwall")
    assert np.count_nonzero(region) == WALLED_TILES


# Saving and loading.


def test_a_map_with_walls_round_trips(content: Content) -> None:
    """Blocks, walls behind blocks and lone walls survive JSON."""
    tilemap = sample_world(content)
    data = json.loads(json.dumps(tilemap_to_json(tilemap)))
    assert data["0;0"] == {
        "block": "stone",
        "variant": 1,
        "wall": "dirt_backwall",
    }
    assert data["40;-7"] == {"wall": "plank_backwall"}
    loaded = tilemap_from_json(data, content.blocks)
    assert sorted(loaded.iter_tiles()) == sorted(tilemap.iter_tiles())
    assert sorted(loaded.iter_walls()) == sorted(tilemap.iter_walls())


def test_a_streamed_world_round_trips(content: Content) -> None:
    """Generated and built walls are saved with the chunks."""
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, SEED)
    ground = tilemap.terrain.surface(0)
    tilemap.ensure_area(-40, ground - 40, 40, ground + 60)
    built = wall(content, "stone_brick_backwall")
    tilemap.set_wall(3, ground - 4, built)
    saved = json.loads(json.dumps(terrain_to_json(tilemap)))
    assert saved["wall_palette"][0] == "dirt_backwall"
    loaded = terrain_from_json(saved, content.blocks)
    assert loaded.get_wall(3, ground - 4) == built
    assert any(loaded.iter_walls())
    assert sorted(loaded.iter_walls()) == sorted(tilemap.iter_walls())
    assert sorted(loaded.iter_tiles()) == sorted(tilemap.iter_tiles())


def test_a_world_file_keeps_walls(tmp_path: Path, content: Content) -> None:
    """Saving and loading a world file keeps its walls."""
    tilemap = sample_world(content)
    file = world_path(tmp_path, "Walled")
    save_world(file, "Walled", tilemap, {})
    loaded = load_world(file, content).tilemap
    assert sorted(loaded.iter_walls()) == sorted(tilemap.iter_walls())


def test_old_maps_load_without_walls(content: Content) -> None:
    """Maps and worlds made before walls have none, and still load."""
    old = {"1;2": {"block": "stone", "variant": 0}, "3;4": {"block": "dirt"}}
    loaded = tilemap_from_json(old, content.blocks)
    assert len(loaded) == len(old)
    assert not list(loaded.iter_walls())
    start = load_tilemap(map_file("map1"), content.blocks)
    assert len(start)
    assert not list(start.iter_walls())


def test_old_streamed_worlds_load_without_walls(content: Content) -> None:
    """A saved world without the wall fields loads as it was."""
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, SEED, version=OLD_TERRAIN)
    ground = tilemap.terrain.surface(0)
    tilemap.ensure_area(-20, ground - 10, 20, ground + 40)
    saved = json.loads(json.dumps(terrain_to_json(tilemap)))
    del saved["wall_palette"]
    for chunk in saved["chunks"].values():
        assert "walls" not in chunk  # version 2 makes none
    loaded = terrain_from_json(saved, content.blocks)
    assert not list(loaded.iter_walls())
    assert sorted(loaded.iter_tiles()) == sorted(tilemap.iter_tiles())
    assert loaded.terrain is not None
    assert loaded.terrain.version == OLD_TERRAIN


def test_unknown_walls_are_refused(content: Content) -> None:
    """A map naming a wall the game does not have is not loaded."""
    with pytest.raises(ParseError):
        tilemap_from_json({"1;1": {"wall": "gold_backwall"}}, content.blocks)
    with pytest.raises(ParseError):
        tilemap_from_json({"1;1": {"wall": 5}}, content.blocks)


# Placing walls.


def test_a_wall_goes_behind_open_air(game: Game, content: Content) -> None:
    """Right click puts a wall in empty air next to a block, using one."""
    hold(game, content, "dirt_backwall")
    use(game, PLACE_TICKS, place=True, target=(3, FLOOR - 1))
    assert game.tilemap.get_wall(3, FLOOR - 1) == wall(
        content, "dirt_backwall"
    )
    assert game.tilemap.get(3, FLOOR - 1) == AIR
    held = game.inventory[SLOT]
    assert held is not None
    assert held.amount == STACK - 1


def test_walls_need_something_to_rest_on(game: Game, content: Content) -> None:
    """A wall in thin air is refused and not used up."""
    hold(game, content, "dirt_backwall")
    use(game, PLACE_TICKS, place=True, target=(3, FLOOR - 3))
    assert game.tilemap.get_wall(3, FLOOR - 3) == 0
    held = game.inventory[SLOT]
    assert held is not None
    assert held.amount == STACK
    # Next to a wall it is fine, even in the air.
    game.tilemap.set_wall(3, FLOOR - 3, wall(content, "dirt_backwall"))
    use(game, PLACE_TICKS, place=True, target=(3, FLOOR - 4))
    assert game.tilemap.get_wall(3, FLOOR - 4) == wall(
        content, "dirt_backwall"
    )


def test_walls_do_not_go_behind_solid_blocks(
    game: Game, content: Content
) -> None:
    """The foreground must be empty or a block that is not solid."""
    tilemap = game.tilemap
    dirt = wall(content, "dirt_backwall")
    assert not can_place_wall(tilemap, 3, FLOOR)  # solid dirt
    tilemap.set(3, FLOOR - 1, content.blocks.id_of("torch"))
    assert can_place_wall(tilemap, 3, FLOOR - 1)  # a torch is not solid
    tilemap.set(3, FLOOR - 1, AIR)
    tilemap.set_wall(3, FLOOR - 1, dirt)
    assert not can_place_wall(tilemap, 3, FLOOR - 1)  # a wall is there


@pytest.mark.parametrize(
    ("neighbour", "allowed"),
    [((0, 1), True), ((1, 0), True), ((1, 1), False), ((0, 2), False)],
)
def test_walls_touch_a_wall_or_a_block(
    content: Content, neighbour: tuple[int, int], *, allowed: bool
) -> None:
    """Only the four neighbours count, and either a wall or a block will do."""
    tilemap = TileMap(content.blocks)
    tilemap.set_wall(
        neighbour[0], neighbour[1], wall(content, "dirt_backwall")
    )
    assert can_place_wall(tilemap, 0, 0) is allowed
    other = TileMap(content.blocks)
    other.set(neighbour[0], neighbour[1], content.blocks.id_of("dirt"))
    assert can_place_wall(other, 0, 0) is allowed


def test_walls_need_the_bench_and_make_four(content: Content) -> None:
    """One block makes four walls, at a crafting bench only."""
    makes = {
        "dirt_block": ("dirt_backwall", "bench"),
        "stone_block": ("stone_backwall", "mason_table"),
        "cobblestone": ("stone_backwall", "mason_table"),
        "oak_planks": ("plank_backwall", "bench"),
        "pine_planks": ("plank_backwall", "bench"),
        "stone_bricks": ("stone_brick_backwall", "mason_table"),
        "glass_block": ("glass_backwall", "bench"),
    }
    inventory = Inventory(content.game.inventory.size)
    for block, (result, station) in makes.items():
        inventory.crafting[0] = ItemStack(content.items[block], 1)
        assert crafted(inventory, content) is None  # no station in reach
        inventory.stations = frozenset({station})
        inventory.resize_crafting(CRAFTING_SIDE + 1)
        made = crafted(inventory, content)
        assert made is not None
        assert (made.item.name, made.amount) == (result, WALL_CRAFT_AMOUNT)
        inventory.stations = frozenset()
        inventory.resize_crafting(CRAFTING_SIDE)
        inventory.crafting[0] = None


# Breaking walls.


def test_a_hammer_breaks_a_wall_and_drops_it(
    game: Game, content: Content
) -> None:
    """The wall goes, and so does the wear of one use; its item drops."""
    game.tilemap.set_wall(3, FLOOR - 1, wall(content, "plank_backwall"))
    hold(game, content, "wooden_hammer", 1)
    use(game, HAMMER_TICKS, use=True, target=(3, FLOOR - 1))
    assert game.tilemap.get_wall(3, FLOOR - 1) == 0
    dropped = [f.stack.item.name for f in game.floating_items]
    owned = [s.item.name for s in game.inventory if s is not None]
    assert "plank_backwall" in dropped + owned
    stack = game.inventory[SLOT]
    assert stack is not None
    assert stack.wear == 1


def test_other_tools_leave_walls_alone(game: Game, content: Content) -> None:
    """A pickaxe, an axe and bare hands do not break walls."""
    dirt = wall(content, "dirt_backwall")
    game.tilemap.set_wall(3, FLOOR - 1, dirt)
    for tool in ("iron_pickaxe", "copper_axe", "iron_shovel", "stone_sword"):
        hold(game, content, tool, 1)
        use(game, HAMMER_TICKS, use=True, target=(3, FLOOR - 1))
        assert game.tilemap.get_wall(3, FLOOR - 1) == dirt, tool
    game.inventory.slots[SLOT] = None
    use(game, HAMMER_TICKS, use=True, target=(3, FLOOR - 1))
    assert game.tilemap.get_wall(3, FLOOR - 1) == dirt


def test_a_hammer_breaks_walls_not_blocks(
    game: Game, content: Content
) -> None:
    """Hammering a block does nothing to it, and the wall behind it stays."""
    dirt = wall(content, "dirt_backwall")
    game.tilemap.set_wall(4, FLOOR, dirt)
    block = game.tilemap.get(4, FLOOR)
    assert block != AIR
    hold(game, content, "iron_hammer", 1)
    use(game, HAMMER_TICKS, use=True, target=(4, FLOOR))
    assert game.tilemap.get(4, FLOOR) == block
    assert game.tilemap.get_wall(4, FLOOR) == dirt
    assert (
        hammer_hit(game.tilemap, 4, FLOOR, content.items["iron_hammer"]) == 0
    )
    assert hammer_hit(game.tilemap, 4, FLOOR, None) == 0


def test_hammers_can_be_crafted(content: Content) -> None:
    """Each hammer has a recipe on the bench's grid."""
    inventory = Inventory(content.game.inventory.size)
    inventory.resize_crafting(CRAFTING_SIDE + 1)
    inventory.stations = frozenset({"bench", "smithy"})
    side = CRAFTING_SIDE + 1
    for head, tool in (
        ("oak_planks", "wooden_hammer"),
        ("cobblestone", "stone_hammer"),
        ("iron_ingot", "iron_hammer"),
    ):
        layout = (head, head, head, head, "stick", head, None, "stick", None)
        for index, name in enumerate(layout):
            inventory.crafting[index] = (
                None if name is None else ItemStack(content.items[name], 1)
            )
        assert len(layout) == side * side
        made = crafted(inventory, content)
        assert made is not None
        assert made.item.name == tool
        assert content.items[tool].spec.tool_power["hammer"] > 0


# The network.


def test_wall_changes_reach_clients(content: Content) -> None:
    """Placing and breaking a wall is seen by a client, and by a late one."""
    server = Server(content, flat_world(content), SPAWN, name="test")
    first = join(server, content, "alice")
    assert first.state is SessionState.PLAYING
    assert first.world is not None
    player = server.game.players[first.world.local_id]
    player.inventory.slots[SLOT] = ItemStack(
        content.items["glass_backwall"], 3
    )
    player.inventory.select(SLOT)
    target = (3, FLOOR - 1)
    for _ in range(PLACE_TICKS):
        first.send_input(TickInput(place=True, target=target))
        step(server, [first])
    glass = wall(content, "glass_backwall")
    assert server.game.tilemap.get_wall(*target) == glass
    assert first.world.tilemap.get_wall(*target) == glass

    late = join(server, content, "bob")
    assert late.world is not None
    assert late.world.tilemap.get_wall(*target) == glass  # in the welcome

    player.inventory.slots[SLOT] = ItemStack(content.items["iron_hammer"], 1)
    for _ in range(HAMMER_TICKS):
        first.send_input(TickInput(use=True, target=target))
        step(server, [first, late])
    assert server.game.tilemap.get_wall(*target) == 0
    assert first.world.tilemap.get_wall(*target) == 0
    assert late.world.tilemap.get_wall(*target) == 0


def test_a_block_in_front_of_a_lone_wall_reaches_clients(
    content: Content,
) -> None:
    """A wall with no neighbour and no block holds a block; all see both."""
    server = Server(content, flat_world(content), SPAWN, name="test")
    first = join(server, content, "alice")
    assert first.world is not None
    player = server.game.players[first.world.local_id]
    glass = wall(content, "glass_backwall")
    # A chunk of its own, with nothing in it but this wall.
    lone = (4 * CHUNK_SIZE + 3, -2 * CHUNK_SIZE + 5)
    server.game.tilemap.set_wall(*lone, glass)
    player.body.x, player.body.y = lone[0] * TILE, (lone[1] - 2) * TILE
    player.body.vx = player.body.vy = 0.0
    player.inventory.slots[SLOT] = ItemStack(content.items["dirt_block"], 3)
    player.inventory.select(SLOT)
    for _ in range(PLACE_TICKS):
        first.send_input(TickInput(place=True, target=lone))
        step(server, [first])
    dirt = content.blocks.id_of("dirt")
    late = join(server, content, "bob")
    assert late.world is not None
    for tilemap in (
        server.game.tilemap,
        first.world.tilemap,
        late.world.tilemap,
    ):
        assert tilemap.get(*lone) == dirt
        assert tilemap.get_wall(*lone) == glass


def test_chunks_carry_walls(content: Content) -> None:
    """Packed chunks bring the walls along; old ones have none."""
    tilemap = sample_world(content)
    copy = TileMap(content.blocks)
    decode_chunks(encode_chunks(tilemap), copy)
    assert sorted(copy.iter_walls()) == sorted(tilemap.iter_walls())
    assert sorted(copy.iter_tiles()) == sorted(tilemap.iter_tiles())
    plain = flat_world(content)
    assert all(not chunk.walls for chunk in encode_chunks(plain))
    assert PROTOCOL_VERSION >= PROTOCOL_WITH_WALLS


# World generation.


def test_new_worlds_have_walls_underground(content: Content) -> None:
    """Dirt then stone walls lie behind the ground, and caves show them."""
    terrain = Terrain(content.blocks, SEED)
    dirt = wall(content, "dirt_backwall")
    stone = wall(content, "stone_backwall")
    seen: set[int] = set()
    cave_walls = 0
    for cx in range(-6, 7):
        heights = terrain.heights(cx)
        top = int(heights.min()) // CHUNK_SIZE
        for cy in range(top - 2, BOTTOM // CHUNK_SIZE):
            chunk = terrain.chunk(cx, cy)
            if chunk is None:
                continue
            ys, xs = np.nonzero(chunk.walls)
            for ly, lx in zip(ys.tolist(), xs.tolist(), strict=True):
                x, y = cx * CHUNK_SIZE + lx, cy * CHUNK_SIZE + ly
                # A hut or shrine has a wall behind its room, above the ground.
                assert y > terrain.surface(x) or terrain.is_built(x), (
                    "walls lie under the ground"
                )
                seen.add(int(chunk.walls[ly, lx]))
            cave_walls += int(
                np.count_nonzero((chunk.blocks == AIR) & (chunk.walls != 0))
            )
            assert chunk.walled == np.count_nonzero(chunk.walls)
    # Biomes with rock of their own (terrain version 11) add their walls.
    assert {dirt, stone} <= seen
    assert cave_walls > 0  # caves show a backdrop


def test_the_sky_has_no_walls(content: Content) -> None:
    """Nothing above the ground is walled, so the sky shows there."""
    terrain = Terrain(content.blocks, SEED)
    for cx in range(-3, 4):
        chunk = terrain.chunk(cx, terrain.surface(cx * CHUNK_SIZE) // 32 - 3)
        assert chunk is None or not chunk.walls.any()


def test_old_terrain_makes_no_walls(content: Content) -> None:
    """Terrain version 2 worlds keep growing without walls."""
    terrain = Terrain(content.blocks, SEED, version=OLD_TERRAIN)
    for cy in range(BOTTOM // CHUNK_SIZE):
        chunk = terrain.chunk(0, cy)
        if chunk is not None:
            assert not chunk.walls.any()


# Spawning.


def test_creatures_keep_away_from_built_walls(
    game: Game, content: Content
) -> None:
    """Walls players built repel spawns; natural walls do not."""
    assert not game.walled_in(5, FLOOR)
    game.tilemap.set_wall(5, FLOOR - 1, wall(content, "dirt_backwall"))
    assert not game.walled_in(5, FLOOR)
    game.tilemap.set_wall(5, FLOOR - 1, wall(content, "plank_backwall"))
    assert game.walled_in(5, FLOOR)
    assert not game.walled_in(6, FLOOR)
    game.tilemap.set_wall(5, FLOOR - 1, 0)
    game.tilemap.set_wall(5, FLOOR - 2, wall(content, "glass_backwall"))
    assert game.walled_in(5, FLOOR)


# Light.


def test_sunlight_does_not_fall_into_walled_rooms() -> None:
    """Walls stop the sun falling straight down, but not light seeping in."""
    solid = np.zeros((12, 20), dtype=bool)
    solid[8:, :] = True
    walled = np.zeros_like(solid)
    walled[3:8, 4:10] = True  # a room with walls behind it, open above
    plain = sky_light(solid)
    dim = sky_light(solid, walled)
    assert plain[6, 6] == pytest.approx(1.0)
    assert dim[6, 6] < plain[6, 6]
    assert dim[6, 6] < dim[6, 3]  # the open air beside it stays brighter
    assert dim[6, 4] > dim[6, 8]  # light seeps in from the side
    assert dim[6, 4] > 0.0
    assert (dim[:, 12:] == plain[:, 12:]).all()  # nothing changes elsewhere
