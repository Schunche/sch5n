# Copyright (c) 2026 Schunche
"""Felling trees: whole crowns, one use per log, whatever keys are held."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.game.content import AIR
from sch5n.game.inventory import ItemStack
from sch5n.game.mining import CROWN_REACH, MAX_FELLED, fell_tree
from sch5n.game.plants import (
    HABITS,
    REACH,
    STRAY_WIDTH,
    TREES,
    VARIANTS,
    Form,
    grown,
    tree_tiles,
)
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.world.biomes import TREE_GAP
from sch5n.world.tilemap import TileMap
from tests.test_server import SURFACE, join, server, step
from tests.test_session import LOGS_ABOVE_AND_CHOPPED, flat_world, planted

if TYPE_CHECKING:
    from sch5n.game.content import Content
    from sch5n.server.server import Server

__all__ = ["server"]

SHAPES = {**{wood: (wood, shape) for wood, shape in TREES.items()}, **VARIANTS}
"""Every tree shape the game grows, with the wood it is made of."""
BASE = (0, 20)
"""Where the trunk of a test tree stands."""
MAX_TICKS = 900
HAND_TICKS = 2000
HALF_TREE = 3


def stand(
    content: Content, name: str, at: tuple[int, int] = BASE
) -> tuple[TileMap, list[tuple[int, int, str]]]:
    """Plant a tree shape in an empty world.

    Returns:
        tuple: The map and the tiles of the tree.

    """
    wood, shape = SHAPES[name]
    tilemap = TileMap(content.blocks)
    tiles = tree_tiles(wood, shape, *at)
    for x, y, block in tiles:
        tilemap.set(x, y, content.blocks.id_of(block))
    return tilemap, tiles


def tree_blocks(tilemap: TileMap) -> list[tuple[int, int]]:
    """List the tiles of the map that are part of a tree.

    Returns:
        list[tuple[int, int]]: Their places.

    """
    return [
        (x, y)
        for x, y, block, _ in tilemap.iter_tiles()
        if (info := tilemap.blocks.get(block)) and info.spec.tree is not None
    ]


def logs_of(tiles: list[tuple[int, int, str]]) -> int:
    """Count the logs of a tree, leafy ones too.

    Returns:
        int: How many.

    """
    return sum(name.endswith(("_log", "_log_leaf")) for _, _, name in tiles)


def test_crowns_reach_no_further_than_the_reach() -> None:
    """The reach covers the widest tree that is grown."""
    widest = max(len(row) for _, shape in SHAPES.values() for row in shape)
    assert widest // 2 <= CROWN_REACH


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_every_tree_comes_down_whole(content: Content, name: str) -> None:
    """Felling a tree leaves no crown block floating, whatever its shape."""
    tilemap, tiles = stand(content, name)
    stump = max(
        (y for x, y, block in tiles if x == BASE[0] and block.endswith("_log"))
    )
    tilemap.set(BASE[0], stump, AIR)
    fell_tree(tilemap, BASE[0], stump)
    left = [
        tile
        for tile in tree_blocks(tilemap)
        if tile[1] < stump or tile[0] != BASE[0]
    ]
    assert left == []


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_a_cut_high_up_leaves_the_stump(content: Content, name: str) -> None:
    """Only what is above the cut falls; the trunk below stays."""
    tilemap, tiles = stand(content, name)
    trunk = sorted(y for x, y, _ in tiles if x == BASE[0])
    cut = trunk[-1] - 1
    tilemap.set(BASE[0], cut, AIR)
    fell_tree(tilemap, BASE[0], cut)
    assert all(y >= cut for _, y in tree_blocks(tilemap))
    assert tilemap.get(BASE[0], trunk[-1]) != AIR


MIN_SHAPES = 8
"""Fewest different shapes among the drawn trees of a kind."""
SEEDS = range(60)
"""Shapes drawn of every kind of tree in the tests of grown trees."""


def lay_grown(
    content: Content, kind: str, seed: int
) -> tuple[TileMap, list[tuple[int, int, str]]]:
    """Grow a tree of a kind with a drawn shape in an empty world.

    Returns:
        tuple: The map and the tiles of the tree.

    """
    wood, shape = grown(kind, seed)
    tilemap = TileMap(content.blocks)
    tiles = tree_tiles(wood, shape, *BASE)
    for x, y, block in tiles:
        tilemap.set(x, y, content.blocks.id_of(block))
    return tilemap, tiles


@pytest.mark.parametrize("kind", sorted(HABITS))
def test_grown_trees_come_down_whole(content: Content, kind: str) -> None:
    """Whatever the shape drawn, the tree is within reach and falls whole.

    Its trunk is unbroken from the ground, and a cut high up leaves the
    stump.
    """
    shapes = set()
    assert REACH <= CROWN_REACH
    for seed in SEEDS:
        wood, shape = grown(kind, seed)
        shapes.add(shape)
        assert wood == SHAPES[kind][0]
        assert len(shape[0]) // 2 <= REACH
        tilemap, tiles = lay_grown(content, kind, seed)
        assert len(tiles) < MAX_FELLED
        trunk = sorted(
            (y for x, y, name in tiles if x == BASE[0] and "_log" in name),
            reverse=True,
        )
        assert trunk == list(range(BASE[1], BASE[1] - len(trunk), -1))
        cut = BASE[1] - 1
        tilemap.set(BASE[0], cut, AIR)
        fell_tree(tilemap, BASE[0], cut)
        assert all(y > cut for _, y in tree_blocks(tilemap)), (kind, seed)
        assert tilemap.get(*BASE) != AIR
    # Trees of a kind differ.
    assert len(shapes) >= MIN_SHAPES


@pytest.mark.parametrize("kind", sorted(HABITS))
def test_grown_trees_keep_their_kind(kind: str) -> None:
    """Every kind keeps its build, and every crown is full and round.

    Pines stay cones, jungle trees tall, acacias broad and birches slim.

    A crown has no row of one or two stray leaves at its top or bottom
    when it is wider than that, and no leaf sticks out alone at its side.
    """
    habit = HABITS[kind]
    for seed in SEEDS:
        _, shape = grown(kind, seed)
        bare = next(
            i for i, row in enumerate(shape) if row.strip() in {"L", "B"}
        )
        crown = list(shape[:bare])
        widths = [len(row.strip()) for row in crown]
        if habit.form is Form.CONE:
            assert len(shape[0].strip()) == 1
            assert shape[1].strip() == "B"
            cone = [len(row.strip()) for row in shape if "o" in row[1:-1]]
            assert cone == sorted(cone)
            continue
        if kind == "jungle":
            middle = len(shape[0]) // 2
            bare = [
                i for i, row in enumerate(shape[::-1]) if row[middle] == "L"
            ]
            assert max(bare) >= habit.trunk[0] - 2
        if kind == "acacia":
            assert max(widths) == widths[-1] or widths[-1] >= max(widths) - 2
        if kind == "birch":
            assert max(widths) <= len(crown)
        widest = max(widths)
        for end in (widths[0], widths[-1]):
            assert end > STRAY_WIDTH or end >= widest - 2, (kind, seed, shape)


def test_the_shape_follows_the_seed() -> None:
    """The same seed draws the same tree, another seed mostly another."""
    assert grown("oak", 7) == grown("oak", 7)
    assert len({grown("oak", seed) for seed in SEEDS}) > 1


def test_new_worlds_grow_trees_of_their_own_shape(content: Content) -> None:
    """Each tree the terrain grows has its own shape; old worlds keep one."""
    from sch5n.world.terrain import SHAPED_TREES_VERSION, Terrain  # ruff: ignore[import-outside-top-level]

    new = Terrain(content.blocks, 6, version=SHAPED_TREES_VERSION)
    shapes = {tuple(new._shape("oak", x)) for x in range(20)}  # ruff: ignore[private-member-access]
    assert len(shapes) > 1
    assert new._shape("oak", 3) == new._shape("oak", 3)  # ruff: ignore[private-member-access]
    old = Terrain(content.blocks, 6, version=SHAPED_TREES_VERSION - 1)
    assert len({tuple(old._shape("oak", x)) for x in range(20)}) == 1  # ruff: ignore[private-member-access]


def test_neighbouring_trees_keep_their_own_crowns(content: Content) -> None:
    """Crowns that meet are split by the nearer trunk."""
    tilemap, _ = stand(content, "jungle")
    other_x = BASE[0] + TREE_GAP
    wood, shape = SHAPES["acacia"]
    for x, y, block in tree_tiles(wood, shape, other_x, BASE[1]):
        tilemap.set(x, y, content.blocks.id_of(block))
    stump = BASE[1]
    tilemap.set(BASE[0], stump, AIR)
    fell_tree(tilemap, BASE[0], stump)
    kept = {(x, y) for x, y in tree_blocks(tilemap)}
    theirs = {
        (x, y)
        for x, y, _ in tree_tiles(wood, shape, other_x, BASE[1])
        if abs(x - other_x) < HALF_TREE
    }
    assert theirs <= kept
    assert not any(x < BASE[0] for x, _ in kept)


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_felling_wears_the_axe_once_per_log(
    content: Content, name: str
) -> None:
    """Wear follows the logs of the tree, never its leaves."""
    wood, shape = SHAPES[name]
    tilemap = flat_world(content)
    tiles = tree_tiles(wood, shape, 2, 9)
    for x, y, block in tiles:
        tilemap.set(x, y, content.blocks.id_of(block))
    game = Game(content, tilemap, GameSetup(seed=1, spawn=(0, 0)))
    game.inventory.select(1)  # The axe.
    axe = game.inventory.held
    assert axe is not None
    chop = TickInput(use=True, target=(2, 9))
    for _ in range(MAX_TICKS * 4):
        if tilemap.get(2, 9) == AIR:
            break
        game.tick(chop)
    assert tree_blocks(tilemap) == []
    assert axe.wear == logs_of(tiles)


def test_each_log_of_a_tree_wears_the_axe(content: Content) -> None:
    """Wear follows the logs of the tree, not its leaves."""
    game, _ = planted(content)
    axe = game.inventory.held
    assert axe is not None
    chop = TickInput(use=True, target=(2, 9))
    while game.tilemap.get(2, 9) != AIR:
        game.tick(chop)
    assert axe.wear == LOGS_ABOVE_AND_CHOPPED + 2  # five logs in the trunk


def chop_on_server(server: Server, content: Content) -> int:
    """Chop the bottom log of a three log trunk beside a player.

    Returns:
        int: How many logs are left standing above the cut.

    """
    alice = join(server, content)
    player = next(iter(server.game.players.values()))
    x = int(player.body.center[0] // content.game.tile_size) + 1
    log = content.blocks.id_of("oak_log")
    for row in range(SURFACE - 3, SURFACE):
        server.game.tilemap.set(x, row, log)
    player.inventory.slots[player.inventory.selected] = ItemStack(
        content.items["iron_axe"]
    )
    step(server, [alice])
    target = (x, SURFACE - 1)
    for _ in range(MAX_TICKS):
        if server.game.tilemap.get(*target) == AIR:
            break
        alice.send_input(TickInput(use=True, target=target))
        step(server, [alice])
    assert server.game.tilemap.get(*target) == AIR
    return sum(
        server.game.tilemap.get(x, row) == log
        for row in range(SURFACE - 3, SURFACE - 1)
    )


def test_a_chop_over_the_network_fells_the_logs_above(
    server: Server, content: Content
) -> None:
    """The server brings the trunk above the cut down."""
    assert chop_on_server(server, content) == 0


def test_floating_crown_beside_a_stump_falls(content: Content) -> None:
    """Leaves joined to a felled crown but far from any trunk come down."""
    tilemap, tiles = stand(content, "oak")
    leaf = content.blocks.id_of("oak_leaf")
    top = min(y for _, y, _ in tiles)
    for dx in range(-14, 15):  # a long canopy through the oak's crown
        tilemap.set(BASE[0] + dx, top, leaf)
    tilemap.set(BASE[0] + 12, BASE[1], content.blocks.id_of("oak_log"))
    fell_tree(tilemap, BASE[0], BASE[1] - 1)
    left = [
        (x, y)
        for x, y in tree_blocks(tilemap)
        if (info := tilemap.blocks.get(tilemap.get(x, y)))
        and info.spec.tree is not None
        and info.spec.tree.value == "crown"
    ]
    assert left == []
