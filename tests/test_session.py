# Copyright (c) 2026 Schunche
"""A whole game session, with the real game data."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.game.config import GameMode
from sch5n.game.content import AIR, Content
from sch5n.game.inventory import ItemStack
from sch5n.game.mining import (
    MOUNT_FLOOR,
    MOUNT_LEFT,
    MOUNT_RIGHT,
    mount_variant,
)
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.math.rect import Rect
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from sch5n.game.floating_item import FloatingItem
    from sch5n.game.player import Player

PLACE_TICKS = 40
"""Long enough to place one block."""
TORCHES = 5
PAIR = 2
ASIDE = 48.0
"""Pixels from the player: in magnet range, out of touch."""
FAR = 3000.0
"""Pixels away from the first player."""
RETURN_TICKS = 120
"""Long enough for a thrown item to fall back and be pulled in."""
MERGE_TICKS = 40
"""Long enough for two stacks to settle and be folded together."""
LEAF_LOOT = {"stick", "leaf", "bird_nest", "oak_sapling", "apple"}


def flat_world(content: Content) -> TileMap:
    """Build a flat strip of dirt.

    Returns:
        TileMap: The world.

    """
    tilemap = TileMap(content.blocks)
    dirt = content.blocks.id_of("dirt")
    for x in range(-30, 30):
        for y in range(10, 14):
            tilemap.set(x, y, dirt)
    return tilemap


@pytest.fixture
def game(content: Content) -> Game:
    """Start a survival game on a flat world.

    Returns:
        Game: The game.

    """
    return Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))


def run(game: Game, ticks: int, **kwargs: object) -> None:
    """Advance the game with the same input every tick."""
    for _ in range(ticks):
        game.tick(TickInput(**kwargs))  # type: ignore[arg-type]


def test_spawns_on_the_ground(game: Game) -> None:
    """The player starts standing on the ground and stays there."""
    body = game.player.body
    assert body.y + body.h == 10 * 32
    run(game, 30)
    assert body.y + body.h == 10 * 32


def test_starting_items(game: Game) -> None:
    """The player starts with the configured tools."""
    assert [s.item.name for s in game.inventory if s] == [
        "iron_pickaxe",
        "iron_axe",
        "iron_shovel",
        "iron_lopper",
    ]


def test_mine_drop_and_pick_up(game: Game) -> None:
    """A mined block drops an item that ends up in the inventory."""
    target = (1, 10)
    run(game, 200, use=True, target=target)
    assert game.tilemap.get(*target) == AIR
    run(game, 300)
    assert not game.floating_items
    stacks = [s for s in game.inventory if s and s.item.name == "dirt_block"]
    assert sum(s.amount for s in stacks) >= 1


def test_cannot_mine_through_gui(game: Game) -> None:
    """Nothing is mined while the cursor is over the GUI."""
    run(game, 200, use=True, target=None)
    assert game.tilemap.get(1, 10) != AIR


def test_place_block(game: Game, content: Content) -> None:
    """Placing a block uses one item."""
    slot, amount = 2, 3
    game.inventory.slots[slot] = ItemStack(content.items["dirt_block"], amount)
    game.inventory.select(slot)
    run(game, 40, place=True, target=(3, 9))
    assert game.tilemap.get(3, 9) == content.blocks.id_of("dirt")
    placed = game.inventory[slot]
    assert placed is not None
    assert placed.amount == amount - 1


def test_cannot_place_inside_player(game: Game, content: Content) -> None:
    """Blocks cannot be placed inside the player."""
    game.inventory.slots[2] = ItemStack(content.items["dirt_block"], 3)
    game.inventory.select(2)
    body = game.player.body
    tile = (int(body.center[0] // 32), int(body.center[1] // 32))
    run(game, 40, place=True, target=tile)
    assert game.tilemap.get(*tile) == AIR


def test_cannot_place_in_thin_air(game: Game, content: Content) -> None:
    """A block with no solid neighbour is refused and not used up."""
    slot, amount = 2, 3
    game.inventory.slots[slot] = ItemStack(content.items["dirt_block"], amount)
    game.inventory.select(slot)
    run(game, 40, place=True, target=(3, 7))
    assert game.tilemap.get(3, 7) == AIR
    held = game.inventory[slot]
    assert held is not None
    assert held.amount == amount


def test_jump(game: Game) -> None:
    """Jumping moves the player up."""
    y0 = game.player.body.y
    game.tick(TickInput(jump=True))
    run(game, 10)
    assert game.player.body.y < y0


def test_leaves_emit_particles_deterministically(content: Content) -> None:
    """Leaf particles depend only on the seed."""

    def particles(seed: int) -> list[tuple[float, float]]:
        """Simulate leaves with a seed.

        Returns:
            list[tuple[float, float]]: Particle positions.

        """
        tilemap = flat_world(content)
        leaf = content.blocks.id_of("oak_leaf")
        for x in range(10):
            for y in range(5):
                tilemap.set(x, y, leaf)
        game = Game(content, tilemap, GameSetup(seed=seed, spawn=(-500, 0)))
        run(game, 300, view=Rect(-100, -100, 1000, 1000))
        return [(p.x, p.y) for p in game.ambience.particles]

    first = particles(5)
    assert first
    assert first == particles(5)
    assert first != particles(6)


def test_survival_is_the_default_mode(content: Content) -> None:
    """Without asking for admin, the player gets a single jump."""
    game = Game(content, flat_world(content))
    assert game.player.max_jumps == 1
    admin = Game(content, flat_world(content), GameSetup(mode=GameMode.ADMIN))
    assert admin.player.max_jumps > 1


def test_stone_drops_cobblestone(game: Game, content: Content) -> None:
    """Mined stone can be picked up and placed again."""
    target = (2, 10)
    game.tilemap.set(*target, content.blocks.id_of("stone"))
    run(game, 300, use=True, target=target)
    assert game.tilemap.get(*target) == AIR
    run(game, 300, move_x=1)  # Walks up to it: the magnet reaches far less.
    stones = [s for s in game.inventory if s and s.item.name == "cobblestone"]
    assert sum(s.amount for s in stones) == 1
    assert stones[0].item.spec.places == "cobblestone"


TILE = 32
LOGS_ABOVE_AND_CHOPPED = 3
"""The chopped log, the log above it and the leafy log on top."""
MIN_LOG_HITS = 8
MIN_JUMP_TILES = 2.1
"""A held jump must clear a two block step."""
MAX_JUMP_TILES = 2.6
MAX_WALK_TILES_PER_SECOND = 5.0
MAX_NEST_CHANCE = 0.05


def test_jump_height_and_walk_speed(content: Content) -> None:
    """A held jump clears two blocks but not three; walking is moderate."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    body = game.player.body
    ground = body.y
    game.tick(TickInput(jump=True, jump_held=True))
    top = ground
    for _ in range(120):
        game.tick(TickInput(jump_held=True))
        top = min(top, body.y)
    assert MIN_JUMP_TILES < (ground - top) / TILE < MAX_JUMP_TILES

    run(game, 120, move_x=1)
    x = body.x
    run(game, 30, move_x=1)
    tiles_per_second = (body.x - x) / 30 * content.game.tick_rate / TILE
    assert tiles_per_second < MAX_WALK_TILES_PER_SECOND


def test_distant_blocks_are_out_of_reach(game: Game, content: Content) -> None:
    """Blocks farther than the reach can be neither broken nor built on."""
    reach = content.game.player.reach
    far = (int(reach) + 3, 10)
    run(game, 300, use=True, target=far)
    assert game.tilemap.get(*far) != AIR
    assert game.player.swing is None
    game.inventory.slots[2] = ItemStack(content.items["dirt_block"], 3)
    game.inventory.select(2)
    above = (far[0], 9)
    run(game, 40, place=True, target=above)
    assert game.tilemap.get(*above) == AIR


def planted(content: Content) -> tuple[Game, dict[str, int]]:
    """Grow two trees on flat ground: trunks at x 2 and 5, crowns touching.

    Returns:
        tuple[Game, dict[str, int]]: The game, and block ids by name.

    """
    ids = {
        name: content.blocks.id_of(name)
        for name in ("oak_log", "oak_leaf", "oak_log_leaf")
    }
    tilemap = flat_world(content)
    for trunk in (2, 5):
        for y in range(6, 10):
            tilemap.set(trunk, y, ids["oak_log"])
        tilemap.set(trunk, 5, ids["oak_log_leaf"])
        for x in range(trunk - 1, trunk + 2):
            for y in (4, 5):
                if (x, y) != (trunk, 5):
                    tilemap.set(x, y, ids["oak_leaf"])
    tilemap.set(3, 5, ids["oak_leaf"])  # Joins the two crowns.
    tilemap.set(4, 5, ids["oak_leaf"])
    game = Game(content, tilemap, GameSetup(seed=1, spawn=(0, 0)))
    game.inventory.select(1)  # The axe.
    return game, ids


def test_chopping_a_log_fells_the_tree_above(content: Content) -> None:
    """Breaking a trunk brings down what is above; the stump stays."""
    game, ids = planted(content)
    tilemap = game.tilemap
    run(game, 600, use=True, target=(2, 7))
    assert tilemap.get(2, 7) == AIR
    # Above: trunk and crown are gone.
    assert all(tilemap.get(2, y) == AIR for y in range(4, 7))
    assert tilemap.get(1, 4) == AIR
    # Below: the stump stays.
    assert tilemap.get(2, 8) == ids["oak_log"]
    assert tilemap.get(2, 9) == ids["oak_log"]
    # The other tree keeps its trunk.
    assert tilemap.get(5, 6) == ids["oak_log"]
    assert tilemap.get(5, 5) == ids["oak_log_leaf"]
    # Every log of the felled part comes down, in one stack.
    run(game, 150, move_x=1)  # walk over to what was tossed out of reach
    logs = sum(
        s.amount for s in game.inventory if s and s.item.name == "oak_log"
    )
    assert logs == LOGS_ABOVE_AND_CHOPPED


def test_leafy_logs_are_logs(content: Content) -> None:
    """A leafy log is chopped like a log, and fells what is above it."""
    game, ids = planted(content)
    tilemap = game.tilemap
    leafy, log = (
        content.blocks.by_name(name) for name in ("oak_log_leaf", "oak_log")
    )
    assert leafy.durability == log.durability
    run(game, 600, use=True, target=(2, 5))
    assert tilemap.get(2, 5) == AIR
    assert tilemap.get(2, 4) == AIR  # The crown above fell.
    assert tilemap.get(2, 6) == ids["oak_log"]  # The trunk below stays.
    run(game, 150, move_x=1)  # walk over to what was tossed out of reach
    logs = sum(
        s.amount for s in game.inventory if s and s.item.name == "oak_log"
    )
    assert logs == 1


def test_logs_take_longer_than_one_swing_a_second(content: Content) -> None:
    """A log takes many axe hits."""
    game, _ = planted(content)
    axe = content.items["iron_axe"]
    log = content.blocks.by_name("oak_log")
    hits = -(-log.durability // axe.spec.tool_power["axe"])
    assert hits >= MIN_LOG_HITS
    run(game, (hits - 1) * axe.spec.use_time, use=True, target=(2, 7))
    assert game.tilemap.get(2, 7) != AIR


def test_lopper_trims_leafy_logs(content: Content) -> None:
    """A lopper strips a leafy log to a log, dropping only leaf extras."""
    game, ids = planted(content)
    tilemap = game.tilemap
    game.inventory.select(3)  # The lopper.
    run(game, 100, use=True, target=(2, 5))
    assert tilemap.get(2, 5) == ids["oak_log"]
    assert tilemap.get(2, 4) == ids["oak_leaf"]  # The crown stays up.
    run(game, 120)
    assert {f.stack.item.name for f in game.floating_items} <= LEAF_LOOT
    assert not any(s and s.item.name == "oak_log" for s in game.inventory)


def test_every_felled_log_drops_where_it_was(content: Content) -> None:
    """Felled logs, leafy ones too, each drop from their own place."""
    game, _ = planted(content)
    chop = TickInput(use=True, target=(2, 7))
    while game.tilemap.get(2, 7) != AIR:
        game.tick(chop)
    logs = [f for f in game.floating_items if f.stack.item.name == "oak_log"]
    places = sorted(round(f.body.center[1] / TILE - 0.5) for f in logs)
    assert len(logs) == LOGS_ABOVE_AND_CHOPPED
    assert places[0] < places[-1]  # From up the tree, not all at the cut.


def test_felled_leaves_drop_their_extras(content: Content) -> None:
    """Chopping a tree down also gives the loot of the leaves that fall."""
    game, _ = planted(content)
    chop = TickInput(use=True, target=(2, 7))
    while game.tilemap.get(2, 7) != AIR:
        game.tick(chop)
    names = {f.stack.item.name for f in game.floating_items}
    assert {"stick", "leaf"} <= names


def test_broken_leaves_drop_branches_and_leaves(content: Content) -> None:
    """Leaves give some sticks and leaves, and rarely a bird's nest."""
    game, ids = planted(content)
    game.inventory.select(3)  # The lopper.
    # Leaves within the player's reach.
    crown = [(-1, 6), (0, 6), (1, 6), (1, 4), (1, 5), (3, 5)]
    for x, y in crown:
        game.tilemap.set(x, y, ids["oak_leaf"])
        run(game, 100, use=True, target=(x, y))
        assert game.tilemap.get(x, y) == AIR
    dropped = [f.stack for f in game.floating_items]
    dropped += [s for s in list(game.inventory)[4:] if s]  # Picked up.
    names = {stack.item.name for stack in dropped}
    assert names
    assert names <= LEAF_LOOT
    for name in LEAF_LOOT - {"oak_sapling"}:
        assert content.items[name].spec.places is None


def test_bird_nest_is_rare(content: Content) -> None:
    """A leaf block holds a small chance of a nest."""
    leaf = content.blocks.by_name("oak_leaf")
    nest = next(d for d in leaf.spec.extra_drops if d.item == "bird_nest")
    assert nest.chance <= MAX_NEST_CHANCE


@pytest.mark.parametrize("name", ["oak_leaf", "oak_log_leaf"])
def test_leaves_can_drop_saplings_and_apples(
    content: Content, name: str
) -> None:
    """Both kinds of leaves have a chance of a sapling and of an apple."""
    block = content.blocks.by_name(name)
    chances = {d.item: d.chance for d in block.spec.extra_drops}
    assert 0 < chances["oak_sapling"] < 1
    assert 0 < chances["apple"] < 1


def test_falling_into_the_void_respawns(game: Game) -> None:
    """A player far below the world returns to spawn with its inventory."""
    body = game.player.body
    spawn = (body.x, body.y)
    items = [s.item.name for s in game.inventory if s]
    body.x = 100 * TILE  # Past the edge of the world.
    fallen = False
    for _ in range(1000):
        game.tick(TickInput())
        if (body.x, body.y) == spawn:
            break
        fallen = fallen or body.y > 14 * TILE
    assert fallen
    assert (body.x, body.y) == spawn
    assert (body.vx, body.vy) == (0, 0)
    assert [s.item.name for s in game.inventory if s] == items


def test_items_vanish_in_the_void(game: Game, content: Content) -> None:
    """An item that falls out of the world is removed."""
    game.drop(ItemStack(content.items["dirt_block"]), (100, 0))
    run(game, 1000)
    assert not game.floating_items


def test_respawns_beside_a_dug_out_spawn_column(game: Game) -> None:
    """With no ground under spawn, a player lands on the nearest column."""
    for y in range(10, 14):
        game.tilemap.set(0, y, AIR)
    body = game.player.body
    body.y = game.void_y + 1
    run(game, 60)
    assert body.y + body.h == 10 * TILE
    assert abs(body.center[0] // TILE) == 1  # Either neighbour.


def hold(game: Game, content: Content, item: str, amount: int = 3) -> None:
    """Put a stack in the fifth slot and hold it."""
    game.inventory.slots[4] = ItemStack(content.items[item], amount)
    game.inventory.select(4)


@pytest.mark.parametrize(
    ("ground", "allowed"),
    [("dirt", True), ("grass", True), ("stone", False), ("oak_log", False)],
)
def test_saplings_are_planted_on_dirt_or_grass(
    game: Game, content: Content, ground: str, *, allowed: bool
) -> None:
    """Only dirt and grass take a sapling."""
    game.tilemap.set(3, 10, content.blocks.id_of(ground))
    hold(game, content, "oak_sapling")
    run(game, 40, place=True, target=(3, 9))
    planted_here = game.tilemap.get(3, 9) == content.blocks.id_of(
        "oak_sapling"
    )
    assert planted_here is allowed
    assert ((3, 9) in game.garden.waiting) is allowed


def test_saplings_need_ground_below(game: Game, content: Content) -> None:
    """Ground beside a sapling is not enough."""
    game.tilemap.set(4, 8, content.blocks.id_of("dirt"))
    hold(game, content, "oak_sapling")
    run(game, 40, place=True, target=(3, 8))
    assert game.tilemap.get(3, 8) == AIR


def test_a_sapling_becomes_a_tree_at_once(
    game: Game, content: Content
) -> None:
    """After its time a sapling is a grown tree, with nothing in between."""
    hold(game, content, "oak_sapling")
    run(game, PLACE_TICKS, place=True, target=(4, 9))
    sapling = content.blocks.by_name("oak_sapling")
    low, high = sapling.spec.grows_after or (0, 0)
    ticks = game.garden.waiting[4, 9]
    assert low * 60 - PLACE_TICKS <= ticks <= high * 60
    run(game, ticks - 1)
    assert game.tilemap.get(4, 9) == sapling.id
    assert game.tilemap.get(4, 4) == AIR
    run(game, 1)
    ids = content.blocks.id_of
    assert game.tilemap.get(4, 9) == ids("oak_log")
    from sch5n.game.plants import grown, tree_seed, tree_tiles  # ruff: ignore[import-outside-top-level]

    wood, shape = grown("oak", tree_seed(game.tilemap, 4, 9))
    for x, y, name in tree_tiles(wood, shape, 4, 9):
        assert game.tilemap.get(x, y) == ids(name)
    assert not game.garden.waiting


def test_a_crowded_sapling_waits_for_room(content: Content) -> None:
    """It stays a sapling until the whole tree fits, also after loading."""
    tilemap = flat_world(content)
    sapling = content.blocks.id_of("oak_sapling")
    tilemap.set(4, 9, sapling)
    tilemap.set(4, 5, content.blocks.id_of("stone"))
    game = Game(content, tilemap, GameSetup(seed=1, spawn=(0, 0)))
    game.garden.waiting[4, 9] = 1
    run(game, 1)
    assert tilemap.get(4, 9) == sapling
    assert tilemap.get(4, 6) == AIR
    tilemap.set(4, 5, AIR)
    run(game, game.garden.waiting[4, 9])
    assert tilemap.get(4, 9) == content.blocks.id_of("oak_log")


def test_a_sapling_without_ground_drops(game: Game, content: Content) -> None:
    """Digging out the ground uproots the sapling."""
    hold(game, content, "oak_sapling")
    run(game, PLACE_TICKS, place=True, target=(4, 9))
    game.tilemap.set(4, 10, AIR)
    run(game, 1)
    assert game.tilemap.get(4, 9) == AIR
    assert [f.stack.item.name for f in game.floating_items] == ["oak_sapling"]


def test_a_picked_plant_drops_and_waits_before_pickup(
    game: Game, content: Content
) -> None:
    """A plant taken by hand falls as an item, not into the inventory."""
    game.tilemap.set(3, 9, content.blocks.id_of("oak_sapling"))
    game.inventory.select(4)  # Nothing there.
    run(game, 1, use=True, target=(3, 9))
    assert game.tilemap.get(3, 9) == AIR
    assert game.inventory.held is None
    assert [f.stack.item.name for f in game.floating_items] == ["oak_sapling"]
    delay = game.config.floating_item.pickup_delay
    game.floating_items[0].body.x = game.player.body.x
    game.floating_items[0].body.y = game.player.body.y
    run(game, delay - 5)
    assert game.floating_items
    run(game, 30)
    assert not game.floating_items
    assert game.inventory.held is not None
    assert game.inventory.held.item.name == "oak_sapling"


def test_an_empty_hand_picks_up_nothing_else(game: Game) -> None:
    """Ordinary blocks need a tool."""
    game.inventory.select(4)
    run(game, 100, use=True, target=(1, 10))
    assert game.tilemap.get(1, 10) != AIR
    assert game.inventory.held is None


@pytest.mark.parametrize("slot", [3, 1])
def test_a_sapling_comes_off_with_a_lopper_or_like_by_hand(
    game: Game, content: Content, slot: int
) -> None:
    """A lopper cuts a sapling; an axe, no use on it, picks it like a hand."""
    game.tilemap.set(3, 9, content.blocks.id_of("oak_sapling"))
    game.inventory.select(slot)
    run(game, 60, use=True, target=(3, 9))
    assert game.tilemap.get(3, 9) == AIR


GRASS_TICKS = 6 * 400
"""Enough ticks for grass to try every column of the flat world."""


def test_grass_spreads_over_open_dirt(content: Content) -> None:
    """Grass covers open dirt beside it, but not dirt under a block."""
    tilemap = flat_world(content)
    grass = content.blocks.id_of("grass")
    dirt = content.blocks.id_of("dirt")
    tilemap.set(0, 10, grass)
    tilemap.set(5, 9, dirt)  # A block sitting on the surface.
    game = Game(content, tilemap, GameSetup(seed=1, spawn=(0, 0)))
    run(game, GRASS_TICKS * 4)
    assert tilemap.get(1, 10) == grass
    assert tilemap.get(-1, 10) == grass
    assert tilemap.get(0, 11) == dirt  # Not at the surface.
    assert tilemap.get(5, 10) == dirt  # Covered by the block above.
    assert tilemap.get(5, 9) == grass  # The block's top is open to the sky.


def test_grass_needs_a_neighbour(content: Content) -> None:
    """Dirt far from any grass stays dirt."""
    tilemap = flat_world(content)
    game = Game(content, tilemap, GameSetup(seed=1, spawn=(0, 0)))
    run(game, GRASS_TICKS)
    assert tilemap.get(0, 10) == content.blocks.id_of("dirt")


def test_covered_grass_turns_back_to_dirt(content: Content) -> None:
    """Grass under a solid block dies; the grass on top stays."""
    tilemap = flat_world(content)
    grass = content.blocks.id_of("grass")
    dirt = content.blocks.id_of("dirt")
    tilemap.set(0, 10, grass)
    tilemap.set(0, 9, dirt)  # Someone built on the grass.
    game = Game(content, tilemap, GameSetup(seed=1, spawn=(0, 0)))
    run(game, GRASS_TICKS * 4)
    assert tilemap.get(0, 10) == dirt
    assert tilemap.get(0, 9) == grass


def test_each_sapling_grows_its_own_tree(content: Content) -> None:
    """Saplings grow trees of their own wood, shaped by their place."""
    from sch5n.game.plants import (  # ruff: ignore[import-outside-top-level]
        TREES,
        grow_tree,
        grown,
        tree_seed,
        tree_tiles,
    )

    ids = content.blocks.id_of
    for wood in TREES:
        tilemap = flat_world(content)
        x, y = 40, 9
        tilemap.set(x, y, ids(f"{wood}_sapling"))
        assert grow_tree(tilemap, x, y)
        assert tilemap.get(x, y) == ids(f"{wood}_log")
        _, shape = grown(wood, tree_seed(tilemap, x, y))
        for tx, ty, name in tree_tiles(wood, shape, x, y):
            assert tilemap.get(tx, ty) == ids(name)
    assert len({tuple(s) for s in TREES.values()}) == len(TREES)


def test_every_tree_has_a_connected_trunk(content: Content) -> None:
    """Every tree has an unbroken trunk and shows several plain logs."""
    from sch5n.game.plants import TREES, grow_tree  # ruff: ignore[import-outside-top-level]

    ids = content.blocks.id_of
    for wood in TREES:
        tilemap = flat_world(content)
        x, y = 40, 9
        tilemap.set(x, y, ids(f"{wood}_sapling"))
        assert grow_tree(tilemap, x, y)
        trunk = {ids(f"{wood}_log"), ids(f"{wood}_log_leaf")}
        column = [tilemap.get(x, y - up) for up in range(len(TREES[wood]))]
        height = max(i for i, block in enumerate(column) if block in trunk)
        assert all(block in trunk for block in column[: height + 1]), wood
        assert column.count(ids(f"{wood}_log")) >= 3, wood  # ruff: ignore[magic-value-comparison]


def test_every_wood_has_a_sapling_and_planks(content: Content) -> None:
    """Birch, pine and acacia leaves drop their own sapling."""
    for wood in ("birch", "pine", "acacia"):
        leaf = content.blocks.by_name(f"{wood}_leaf")
        drops = {d.item for d in leaf.spec.extra_drops}
        assert f"{wood}_sapling" in drops
        assert f"{wood}_log" in content.items
        sapling = content.blocks.by_name(f"{wood}_sapling")
        assert sapling.spec.grows_after


def test_a_bed_sets_the_spawn_point(game: Game, content: Content) -> None:
    """Using a bed in reach makes the player respawn on it."""
    spot = (2, 9)
    bed = content.blocks.id_of("bed")
    game.tilemap.set(*spot, bed)
    player = game.player
    far = (60, 9)
    game.tilemap.set(*far, bed)
    assert not game.sleep_in(player, far)
    assert game.sleep_in(player, spot)
    assert player.inventory.home == spot
    game._respawn(player)  # ruff: ignore[private-member-access]
    size = game.config.tile_size
    assert player.body.x // size == spot[0]
    assert player.body.y + player.body.h == spot[1] * size
    game.tilemap.set(*spot, AIR)
    game._respawn(player)  # ruff: ignore[private-member-access]
    assert player.inventory.home is None


def test_breaking_the_bed_that_is_home_clears_the_home(
    game: Game, content: Content
) -> None:
    """The map and the death screen stop pointing at a bed that is gone."""
    spot = (2, 9)
    bed = content.blocks.by_name("bed")
    game.tilemap.set(*spot, bed.id)
    player = game.player
    assert game.sleep_in(player, spot)
    game._broken(bed, spot)  # ruff: ignore[private-member-access]
    assert player.inventory.home is None


BEDS = 2


def test_a_bed_is_two_tiles_facing_the_player(
    game: Game, content: Content
) -> None:
    """The foot goes at the target and the head beyond it, ahead."""
    game.inventory.slots[2] = ItemStack(content.items["bed"], BEDS)
    game.inventory.select(2)
    game.player.facing_left = False
    run(game, 40, place=True, target=(3, 9))
    left, right = (
        content.blocks.id_of("bed"),
        content.blocks.id_of("bed_right"),
    )
    assert game.tilemap.get(3, 9) == left
    assert game.tilemap.get(4, 9) == right
    assert game.tilemap.get_variant(3, 9) == 0  # foot
    assert game.tilemap.get_variant(4, 9) == 1  # head
    held = game.inventory[2]
    assert held is not None
    assert held.amount == 1


def test_a_bed_needs_two_supported_tiles(game: Game, content: Content) -> None:
    """No bed over a gap, or onto something already there."""
    game.inventory.slots[2] = ItemStack(content.items["bed"], BEDS)
    game.inventory.select(2)
    game.player.facing_left = False
    game.tilemap.set(4, 10, AIR)  # no ground under the head tile
    run(game, 40, place=True, target=(3, 9))
    assert game.tilemap.get(3, 9) == AIR
    held = game.inventory[2]
    assert held is not None
    assert held.amount == BEDS


def test_breaking_one_half_removes_both_and_drops_one_bed(
    game: Game, content: Content
) -> None:
    """Either half takes the whole bed, which drops once."""
    game.inventory.slots[2] = ItemStack(content.items["bed"], 1)
    game.inventory.select(2)
    game.player.facing_left = True
    run(game, 40, place=True, target=(4, 9))
    assert game.tilemap.get(3, 9) == content.blocks.id_of("bed")
    game.inventory.select(1)  # The axe.
    run(game, 300, use=True, target=(3, 9))
    assert game.tilemap.get(3, 9) == AIR
    assert game.tilemap.get(4, 9) == AIR
    lying = [f.stack.item.name for f in game.floating_items]
    assert lying.count("bed") + count_of(game.player, "bed") == 1


def test_blocks_behind_other_blocks_cannot_be_used(
    game: Game, content: Content
) -> None:
    """A wall between the player and the target stops breaking and building."""
    dirt = content.blocks.id_of("dirt")
    for y in range(6, 10):
        game.tilemap.set(2, y, dirt)
    behind = (3, 9)
    game.tilemap.set(*behind, dirt)
    run(game, 200, use=True, target=behind)
    assert game.tilemap.get(*behind) == dirt
    game.inventory.slots[2] = ItemStack(content.items["dirt_block"], 3)
    game.inventory.select(2)
    run(game, 40, place=True, target=(3, 8))
    assert game.tilemap.get(3, 8) == AIR
    for y in range(6, 10):
        game.tilemap.set(2, y, AIR)
    game.inventory.select(0)
    run(game, 200, use=True, target=behind)
    assert game.tilemap.get(*behind) == AIR


def test_dirt_and_grass_break_by_hand_slowly(
    game: Game, content: Content
) -> None:
    """An empty hand digs dirt and grass, much slower than a shovel."""
    grass = content.blocks.id_of("grass")
    game.tilemap.set(1, 10, grass)
    game.inventory.slots[game.inventory.selected] = None
    run(game, 100, use=True, target=(1, 10))
    assert game.tilemap.get(1, 10) == grass  # still being dug
    run(game, 600, use=True, target=(1, 10))
    assert game.tilemap.get(1, 10) == AIR
    run(game, 300)
    assert any(s and s.item.name == "dirt_block" for s in game.inventory)


@pytest.mark.parametrize(
    "held", ["apple", "dirt_block", "wheat_seeds", "bone"]
)
def test_any_held_item_still_digs_by_hand(
    game: Game, content: Content, held: str
) -> None:
    """Food, blocks and seeds in hand break soft blocks like bare hands."""
    grass = content.blocks.id_of("grass")
    game.tilemap.set(1, 10, grass)
    game.inventory.slots[game.inventory.selected] = ItemStack(
        content.items[held], 3
    )
    game.player.vitals.hunger = 5  # an apple would be eaten if nothing else
    for _ in range(1500):
        game.tick(TickInput(use=True, target=(1, 10)))
        if game.tilemap.get(1, 10) == AIR:
            break
    assert game.tilemap.get(1, 10) == AIR
    stack = game.inventory.slots[game.inventory.selected]
    assert stack is not None  # nothing was eaten while digging
    assert stack.amount >= 3  # ruff: ignore[magic-value-comparison]


def test_sand_falls_when_what_holds_it_is_dug_away(
    game: Game, content: Content
) -> None:
    """Loose sand drops down into a hole below it, a tile at a time."""
    sand = content.blocks.id_of("sand")
    game.tilemap.set(3, 9, sand)
    run(game, 40)
    assert game.tilemap.get(3, 9) == sand  # held up by the ground
    game.tilemap.set(3, 10, AIR)
    game.tilemap.set(3, 11, AIR)
    game._loose.add((3, 9))  # ruff: ignore[private-member-access]
    run(game, 60)
    assert game.tilemap.get(3, 9) == AIR
    assert game.tilemap.get(3, 11) == sand


def test_thrown_items_fly_out_and_wait_before_pickup(content: Content) -> None:
    """Dropping takes one item, or the whole stack, from the held slot."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    game.inventory.slots[2] = ItemStack(content.items["torch"], 5)
    game.inventory.select(2)
    game.throw_held(game.player)
    assert game.inventory.slots[2] is not None
    assert game.inventory.slots[2].amount == 4  # ruff: ignore[magic-value-comparison]
    assert len(game.floating_items) == 1
    assert game.floating_items[0].body.vx > 0
    game.tick(TickInput())
    assert game.inventory.slots[2].amount == 4  # ruff: ignore[magic-value-comparison]
    game.throw_held(game.player, whole=True)
    assert game.inventory.slots[2] is None
    assert game.floating_items[-1].stack.amount == 4  # ruff: ignore[magic-value-comparison]
    game.throw_held(game.player)
    assert len(game.floating_items) == 2  # ruff: ignore[magic-value-comparison]


def count_of(player: Player, name: str) -> int:
    """Count one item across a player's inventory slots.

    Returns:
        int: Total amount held.

    """
    return sum(
        slot.amount
        for slot in player.inventory.slots
        if slot is not None and slot.item.name == name
    )


def lay_beside(game: Game, floating: FloatingItem) -> None:
    """Rest an item on the ground a little way from the first player."""
    floating.body.x = game.player.body.center[0] + ASIDE
    floating.body.y = game.player.body.y + game.player.body.h - floating.size
    floating.body.vx = floating.body.vy = 0.0


def test_a_thrown_item_ignores_its_thrower_for_a_while(
    content: Content,
) -> None:
    """The thrower's magnet and touch wait; another player's do not."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    other = game.players[game.add_player("other")]
    other.body.x += FAR
    delay = content.game.floating_item.owner_delay
    game.inventory.slots[2] = ItemStack(content.items["torch"], TORCHES)
    game.inventory.select(2)
    game.throw_held(game.player)
    floating = game.floating_items[0]
    assert delay > content.game.floating_item.pickup_delay
    for _ in range(delay - 1):
        lay_beside(game, floating)
        game.tick(TickInput())
        assert floating in game.floating_items
        assert floating.body.vx == pytest.approx(0.0)  # not pulled
    assert count_of(game.player, "torch") == TORCHES - 1
    # Someone else may take it at once.
    other.body.x, other.body.y = floating.body.x, floating.body.y
    game.tick(TickInput())
    assert floating not in game.floating_items
    assert count_of(other, "torch") == 1


def test_a_thrown_item_comes_back_after_the_delay(content: Content) -> None:
    """Once the delay is over the thrower's magnet pulls it as before."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    game.inventory.slots[2] = ItemStack(content.items["torch"], TORCHES)
    game.inventory.select(2)
    game.throw_held(game.player)
    floating = game.floating_items[0]
    delay = content.game.floating_item.owner_delay
    for _ in range(delay):
        lay_beside(game, floating)
        game.tick(TickInput())
    for _ in range(RETURN_TICKS):
        game.tick(TickInput())
    assert floating not in game.floating_items
    assert count_of(game.player, "torch") == TORCHES


def test_items_thrown_together_still_merge(content: Content) -> None:
    """The thrower's delay does not stop stacks from merging."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    game.inventory.slots[2] = ItemStack(content.items["torch"], TORCHES)
    game.inventory.select(2)
    game.throw_held(game.player)
    game.throw_held(game.player)
    for _ in range(MERGE_TICKS):
        for floating in game.floating_items:
            lay_beside(game, floating)
        game.tick(TickInput())
    assert len(game.floating_items) == 1
    assert game.floating_items[0].stack.amount == PAIR


def test_sprinting_runs_faster_and_costs_hunger(content: Content) -> None:
    """Holding sprint raises the top speed; it wears down hunger sooner."""
    speeds = {}
    hunger_ticks = {}
    for sprint in (False, True):
        game = Game(
            content, flat_world(content), GameSetup(seed=1, spawn=(0, 0))
        )
        for _ in range(60):
            game.tick(TickInput(move_x=1, sprint=sprint))
        speeds[sprint] = game.player.body.vx
        hunger_ticks[sprint] = game.player.vitals._hunger_ticks  # ruff: ignore[private-member-access]
    assert speeds[True] > speeds[False] * 1.2
    assert hunger_ticks[True] > hunger_ticks[False]


def test_a_starving_player_cannot_sprint(content: Content) -> None:
    """With little hunger left, holding sprint gives no extra speed."""
    speeds = {}
    for hunger in (20, 3):
        game = Game(
            content, flat_world(content), GameSetup(seed=1, spawn=(0, 0))
        )
        game.player.vitals.hunger = hunger
        for _ in range(60):
            game.tick(TickInput(move_x=1, sprint=True))
        speeds[hunger] = game.player.body.vx
    assert speeds[20] > speeds[3] * 1.2


def test_tidy_merges_and_orders_the_backpack(content: Content) -> None:
    """Sorting joins split stacks beyond the hotbar and leaves the hotbar."""
    from sch5n.game.inventory import HOTBAR_SIZE, Inventory, ItemStack  # ruff: ignore[import-outside-top-level]

    inventory = Inventory(HOTBAR_SIZE + 6)
    inventory.slots[0] = ItemStack(content.items["torch"], 3)
    inventory.slots[HOTBAR_SIZE + 4] = ItemStack(content.items["stick"], 5)
    inventory.slots[HOTBAR_SIZE + 1] = ItemStack(content.items["leaf"], 2)
    inventory.slots[HOTBAR_SIZE + 3] = ItemStack(content.items["stick"], 4)
    inventory.tidy()
    backpack = [
        (s.item.name, s.amount) for s in inventory.slots[HOTBAR_SIZE:] if s
    ]
    assert backpack == [("leaf", 2), ("stick", 9)]
    assert inventory.slots[HOTBAR_SIZE + 2] is None
    first = inventory.slots[0]
    assert first is not None
    assert first.item.name == "torch"


def test_raw_food_cooks_on_a_campfire(content: Content) -> None:
    """Right clicking a campfire with raw meat cooks one on the spot."""
    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]

    tiles = flat_world(content)
    tiles.set(3, 9, content.blocks.id_of("campfire"))
    game = Game(content, tiles, GameSetup(seed=1, spawn=(0, 0)))
    game.inventory.slots[3] = ItemStack(content.items["raw_meat"], 2)
    game.inventory.select(3)
    for _ in range(40):
        game.tick(TickInput(place=True, target=(3, 9)))
    names = {s.item.name: s.amount for s in game.inventory if s}
    assert names.get("cooked_meat", 0) >= 1
    assert names.get("raw_meat", 0) < 2  # ruff: ignore[magic-value-comparison]


def test_dropped_items_vanish_after_ten_minutes(content: Content) -> None:
    """An item nobody picks up is removed once it is old enough."""
    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]
    from sch5n.game.session import ITEM_LIFETIME  # ruff: ignore[import-outside-top-level]

    game = Game(
        content, flat_world(content), GameSetup(seed=1, spawn=(0, -4000))
    )
    game.drop(ItemStack(content.items["torch"]), (60, 9))
    assert game.floating_items
    for floating in game.floating_items:
        floating.age = ITEM_LIFETIME * game.config.tick_rate
    game.tick(TickInput())
    game.tick(TickInput())
    assert not game.floating_items


def test_hay_softens_a_fall(game: Game, content: Content) -> None:
    """Landing on a hay bale hurts a quarter as much as landing on stone."""
    hay = content.blocks.id_of("hay_bale")
    game.tilemap.set(3, 10, hay)
    body = game.player.body
    body.x = 3 * TILE
    body.y = 10 * TILE - body.h
    game.player.landed_from = 15.0
    assert game._cushioned(game.player)  # ruff: ignore[private-member-access]
    game.tilemap.set(3, 10, content.blocks.id_of("stone"))
    assert not game._cushioned(game.player)  # ruff: ignore[private-member-access]


def test_gravel_falls_and_sometimes_gives_flint(
    game: Game, content: Content
) -> None:
    """Gravel drops when unsupported; breaking it gives itself or flint."""
    gravel = content.blocks.id_of("gravel")
    block = content.blocks.by_name("gravel")
    assert block.spec.falls
    game.tilemap.set(3, 9, gravel)
    game.tilemap.set(3, 10, AIR)
    game._loose.add((3, 9))  # ruff: ignore[private-member-access]
    run(game, 60)
    assert game.tilemap.get(3, 9) == AIR
    seen: set[str] = set()
    for _ in range(400):
        game.floating_items.clear()
        game._broken(block, (3, 9))  # ruff: ignore[private-member-access]
        seen |= {f.stack.item.name for f in game.floating_items}
        assert len(game.floating_items) == 1
    assert seen == {"gravel", "flint"}


def test_dropped_stacks_of_one_item_fold_together(
    game: Game, content: Content
) -> None:
    """Items piling up in one spot become one stack of the same item."""
    dirt = content.items["dirt_block"]
    for _ in range(5):
        game.drop(ItemStack(dirt), (20, 3))
    game.drop(ItemStack(content.items["stick"]), (20, 3))
    game.drop(ItemStack(dirt), (30, 3))  # a tile column away from the pile
    for floating in game.floating_items:
        floating.age = 100
        floating.body.vx = floating.body.vy = 0.0
    for floating in game.floating_items:
        if floating.stack.item is dirt and floating.body.x > 25 * 32:
            floating.body.x += 1000  # keep this one far from the rest
    game._merge_items()  # ruff: ignore[private-member-access]
    kinds = sorted(
        (f.stack.item.name, f.stack.amount) for f in game.floating_items
    )
    assert ("dirt_block", 5) in kinds
    assert ("dirt_block", 1) in kinds
    assert ("stick", 1) in kinds


def test_tools_wear_out_and_break(game: Game, content: Content) -> None:
    """Each block a pickaxe breaks wears it; at its last use it breaks."""
    stone = content.blocks.id_of("stone")
    pick = content.items["wooden_pickaxe"]
    assert pick.spec.uses is not None
    game.inventory.slots[game.inventory.selected] = ItemStack(pick)
    game.tilemap.set(1, 9, stone)
    run(game, 400, use=True, target=(1, 9))
    assert game.tilemap.get(1, 9) == AIR
    held = game.inventory.slots[game.inventory.selected]
    assert held is not None
    assert held.wear == 1
    held.wear = pick.spec.uses - 1  # one use left
    game.tilemap.set(1, 9, stone)
    run(game, 400, use=True, target=(1, 9))
    assert game.inventory.slots[game.inventory.selected] is None
    assert any("broke" in line for line in game.announcements)


def test_better_materials_last_longer(content: Content) -> None:
    """Wood wears out before stone, and stone before iron."""
    uses = [
        content.items[f"{m}_pickaxe"].spec.uses or 0
        for m in ("wooden", "stone", "iron")
    ]
    assert 0 < uses[0] < uses[1] < uses[2]


def test_signs_hold_text_until_broken(game: Game, content: Content) -> None:
    """Writing goes to the nearest sign in reach; breaking it wipes it."""
    sign = content.blocks.id_of("sign")
    px, py = game.player.body.center
    column, row = int(px // 32), int(py // 32)
    assert game.sign_text((column + 1, row)) is None
    assert not game.write_sign(game.player, "hello")
    game.tilemap.set(column + 1, row, sign)
    # A blank sign, not "no sign" (`None`).
    assert game.sign_text((column + 1, row)) == ""  # ruff: ignore[compare-to-empty-string]
    assert game.write_sign(game.player, "  Welcome home  ")
    assert game.sign_text((column + 1, row)) == "Welcome home"
    assert game.sign_texts() == {(column + 1, row): "Welcome home"}
    game._broken(content.blocks.by_name("sign"), (column + 1, row))  # ruff: ignore[private-member-access]
    assert (column + 1, row) not in game.signs


def test_a_large_chest_holds_twice_as_much(
    game: Game, content: Content
) -> None:
    """The storage of a large chest has 54 slots, a chest 27."""
    game.tilemap.set(1, 9, content.blocks.id_of("chest"))
    game.tilemap.set(3, 9, content.blocks.id_of("large_chest"))
    small, large = game.chest_at(1, 9), game.chest_at(3, 9)
    assert small is not None
    assert large is not None
    assert len(large) == 2 * len(small)


def test_torches_lean_onto_the_wall_and_fall_without_it(
    game: Game, content: Content
) -> None:
    """A torch's texture follows what holds it; it drops when that goes."""
    dirt = content.blocks.id_of("dirt")
    torch = content.blocks.id_of("torch")
    game.tilemap.set(10, 5, dirt)  # a wall stub with air around it
    assert mount_variant(game.tilemap, 11, 5) == MOUNT_LEFT  # wall on the left
    assert (
        mount_variant(game.tilemap, 9, 5) == MOUNT_RIGHT
    )  # wall on the right
    assert mount_variant(game.tilemap, 3, 9) == MOUNT_FLOOR  # ground below
    game.tilemap.set(9, 5, torch, MOUNT_RIGHT)
    game.tilemap.set(10, 5, AIR)
    game._unmount((10, 5))  # ruff: ignore[private-member-access]
    assert game.tilemap.get(9, 5) == AIR  # nothing holds it any more
    assert any(i.stack.item.name == "torch" for i in game.floating_items)
    game.tilemap.set(3, 9, torch)
    game._unmount((3, 8))  # ruff: ignore[private-member-access]
    assert game.tilemap.get(3, 9) == torch  # still stands on the ground


def test_placing_a_sign_asks_for_its_text_and_writing_is_reach_checked(
    game: Game, content: Content
) -> None:
    """A new sign is queued for the placer; text goes to the sign changes."""
    game.inventory.slots[2] = ItemStack(content.items["sign"], 2)
    game.inventory.select(2)
    run(game, 40, place=True, target=(3, 9))
    assert game.tilemap.get(3, 9) == content.blocks.id_of("sign")
    assert game.new_signs == [(next(iter(game.players)), (3, 9))]
    assert game.write_sign_at(game.player, (3, 9), "  hello   there ")
    assert game.signs[3, 9] == "hello there"
    assert game.sign_changes[-1] == (3, 9, "hello there")
    assert not game.write_sign_at(game.player, (3, 7), "x")  # no sign there
    far = (25, 9)
    game.tilemap.set(*far, content.blocks.id_of("sign"))
    assert not game.write_sign_at(game.player, far, "x")  # out of reach


def test_felling_a_tree_wears_the_axe_once_per_log(content: Content) -> None:
    """A tall tree costs more uses than one log; leaves are free."""
    game, _ = planted(content)
    axe = game.inventory.held
    assert axe is not None
    assert axe.wear == 0
    chop = TickInput(use=True, target=(2, 7))
    while game.tilemap.get(2, 7) != AIR:
        game.tick(chop)
    assert axe.wear == LOGS_ABOVE_AND_CHOPPED


def test_a_lone_log_wears_the_axe_once(content: Content) -> None:
    """The top log has only leaves above it: one use, as before."""
    game, _ = planted(content)
    axe = game.inventory.held
    assert axe is not None
    chop = TickInput(use=True, target=(2, 5))
    while game.tilemap.get(2, 5) != AIR:
        game.tick(chop)
    assert game.tilemap.get(2, 4) == AIR  # The leaves fell for free.
    assert axe.wear == 1


def test_a_tool_that_runs_out_mid_tree_still_fells_it(
    content: Content,
) -> None:
    """The tree comes down, then the axe breaks."""
    game, _ = planted(content)
    axe = game.inventory.held
    assert axe is not None
    assert axe.item.spec.uses is not None
    axe.wear = axe.item.spec.uses - 2  # two uses left, three logs fall
    chop = TickInput(use=True, target=(2, 7))
    while game.tilemap.get(2, 7) != AIR:
        game.tick(chop)
    assert all(game.tilemap.get(2, y) == AIR for y in range(4, 7))
    assert game.inventory.slots[game.inventory.selected] is None
    assert any("broke" in line for line in game.announcements)


def test_felling_does_not_wear_a_creative_axe(content: Content) -> None:
    """Creative players never wear tools, whatever falls."""
    game, _ = planted(content)
    game.inventory.endless = True
    axe = game.inventory.held
    assert axe is not None
    chop = TickInput(use=True, target=(2, 7))
    while game.tilemap.get(2, 7) != AIR:
        game.tick(chop)
    assert axe.wear == 0
