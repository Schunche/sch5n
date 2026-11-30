# Copyright (c) 2026 Schunche
"""Felling trees: whole crowns, precise blows, one use per log."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.game.content import AIR
from sch5n.game.inventory import ItemStack
from sch5n.game.mining import CROWN_REACH, fell_tree
from sch5n.game.plants import TREES, VARIANTS, tree_tiles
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
PRECISE_KEPT = 2
"""Logs above the cut that a precise chop leaves."""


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
def test_a_precise_blow_fells_nothing(content: Content, name: str) -> None:
    """With the smart cursor held, only the log that was hit goes."""
    tilemap, tiles = stand(content, name)
    stump = max(
        y for x, y, block in tiles if x == BASE[0] and block.endswith("_log")
    )
    tilemap.set(BASE[0], stump, AIR)
    assert fell_tree(tilemap, BASE[0], stump, precise=True) == []
    assert len(tree_blocks(tilemap)) == len(tiles) - 1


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


def test_precise_blows_keep_the_logs_above(content: Content) -> None:
    """In a game, a precise chop breaks one log and one use of the axe."""
    game, ids = planted(content)
    axe = game.inventory.held
    assert axe is not None
    chop = TickInput(use=True, target=(2, 7), precise=True)
    while game.tilemap.get(2, 7) != AIR:
        game.tick(chop)
    assert game.tilemap.get(2, 6) == ids["oak_log"]
    assert game.tilemap.get(2, 5) == ids["oak_log_leaf"]
    assert game.tilemap.get(2, 4) == ids["oak_leaf"]
    assert axe.wear == 1


def test_precise_hands_keep_the_logs_above_too(content: Content) -> None:
    """A bare hand works the same way."""
    game, ids = planted(content)
    game.inventory.slots[game.inventory.selected] = None
    chop = TickInput(use=True, target=(2, 7), precise=True)
    for _ in range(HAND_TICKS):
        if game.tilemap.get(2, 7) == AIR:
            break
        game.tick(chop)
    assert game.tilemap.get(2, 7) == AIR
    assert game.tilemap.get(2, 6) == ids["oak_log"]


def chop_on_server(server: Server, content: Content, *, precise: bool) -> int:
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
        alice.send_input(TickInput(use=True, target=target, precise=precise))
        step(server, [alice])
    assert server.game.tilemap.get(*target) == AIR
    return sum(
        server.game.tilemap.get(x, row) == log
        for row in range(SURFACE - 3, SURFACE - 1)
    )


def test_the_flag_travels_to_the_server(
    server: Server, content: Content
) -> None:
    """Over the wire, a precise chop keeps the logs; a plain one fells."""
    assert chop_on_server(server, content, precise=True) == PRECISE_KEPT


def test_without_the_flag_the_server_fells(
    server: Server, content: Content
) -> None:
    """The same chop without the flag brings the logs above down."""
    assert chop_on_server(server, content, precise=False) == 0
