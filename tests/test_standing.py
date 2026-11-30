# Copyright (c) 2026 Schunche
"""Blocks that stand or hang on others drop when those go.

Tools that do not suit a block still work on it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.game.content import AIR
from sch5n.game.inventory import ItemStack
from sch5n.game.mining import can_place, tool_power
from sch5n.game.session import Game, GameSetup, TickInput
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content

SIZE = 32
SETTLE_TICKS = 90
"""Enough ticks for loose blocks to settle."""
PIECES = 3
"""Rows a test structure is tall."""
SHOVEL_TICKS = 2000
"""Far more than any block needs, held in hand."""
STANDING = (
    "sign",
    "campfire",
    "lantern",
    "mushroom",
    "wooden_door",
    "wooden_door_open",
    "fence_gate",
)


def start(content: Content) -> tuple[Game, tuple[int, int]]:
    """Start a game on flat ground with an empty space beside the player.

    Returns:
        tuple[Game, tuple[int, int]]: The game and the tile of a dirt floor
        block, right of the player's feet and in sight, with air above it.

    """
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    game.tick(TickInput())
    body = game.player.body
    floor = (
        int(body.center[0] // SIZE) + 3,
        int((body.y + body.h - 1) // SIZE),
    )
    game.tilemap.set(*floor, content.blocks.id_of("dirt"))
    return game, floor


def settle(game: Game) -> None:
    """Run the game until loose blocks have come down."""
    for _ in range(SETTLE_TICKS):
        game.tick(TickInput())


def hold(game: Game, content: Content, item: str) -> None:
    """Hold only this item."""
    inventory = game.player.inventory
    for index in range(len(inventory)):
        inventory.slots[index] = None
    inventory.slots[inventory.selected] = ItemStack(content.items[item])


def dig_out(game: Game, content: Content, tile: tuple[int, int]) -> None:
    """Dig a block out with a pickaxe, the way a player does."""
    hold(game, content, "wooden_pickaxe")
    for _ in range(SHOVEL_TICKS):
        game.tick(TickInput(use=True, target=tile))
        if game.tilemap.get(*tile) == AIR:
            return
    pytest.fail("the block did not break")


def got(game: Game, name: str) -> int:
    """Count an item lying about or already picked up.

    Returns:
        int: How many.

    """
    lying = sum(
        f.stack.amount
        for f in game.floating_items
        if f.stack.item.name == name
    )
    carried = sum(
        stack.amount
        for stack in game.player.inventory.slots
        if stack is not None and stack.item.name == name
    )
    return lying + carried


@pytest.mark.parametrize("name", STANDING)
def test_a_standing_block_drops_with_its_floor(
    content: Content, name: str
) -> None:
    """Signs, doors, campfires and the like do not float in the air."""
    game, floor = start(content)
    above = (floor[0], floor[1] - 1)
    game.tilemap.set(*above, content.blocks.id_of(name))
    settle(game)
    assert game.tilemap.get(*above) == content.blocks.id_of(name)
    dig_out(game, content, floor)
    settle(game)
    assert game.tilemap.get(*above) == AIR
    assert got(game, str(content.blocks.by_name(name).spec.drop)) == 1


def test_a_door_stack_comes_down_together(content: Content) -> None:
    """A second door sits on the first, so both go with the floor."""
    game, floor = start(content)
    door = content.blocks.id_of("wooden_door")
    low, high = (floor[0], floor[1] - 1), (floor[0], floor[1] - 2)
    game.tilemap.set(*low, door)
    game.tilemap.set(*high, door)
    settle(game)
    assert game.tilemap.get(*high) == door
    dig_out(game, content, floor)
    settle(game)
    assert game.tilemap.get(*low) == game.tilemap.get(*high) == AIR


def test_a_bed_goes_when_either_half_loses_its_floor(
    content: Content,
) -> None:
    """Both halves of a bed leave together, and it drops one bed."""
    game, floor = start(content)
    left, right = (floor[0], floor[1] - 1), (floor[0] + 1, floor[1] - 1)
    game.tilemap.set(*left, content.blocks.id_of("bed"))
    game.tilemap.set(*right, content.blocks.id_of("bed_right"))
    game.tilemap.set(floor[0] + 1, floor[1], content.blocks.id_of("dirt"))
    dig_out(game, content, floor)
    settle(game)
    assert game.tilemap.get(*left) == game.tilemap.get(*right) == AIR
    assert got(game, "bed") == 1


def test_a_sign_does_not_go_up_in_the_air(content: Content) -> None:
    """Placing one needs a floor, like it would keep after placing."""
    game, floor = start(content)
    sign = content.blocks.by_name("sign")
    wall = (floor[0] + 1, floor[1] - 2)
    game.tilemap.set(*wall, content.blocks.id_of("dirt"))
    assert not can_place(game.tilemap, floor[0], floor[1] - 2, sign)
    assert can_place(game.tilemap, floor[0], floor[1] - 1, sign)


def test_a_ladder_run_with_nothing_left_to_hold_it_falls(
    content: Content,
) -> None:
    """Ladders hold each other, but the run needs a block to hang from."""
    game, floor = start(content)
    ladder = content.blocks.id_of("ladder")
    dirt = content.blocks.id_of("dirt")
    top = floor[1] - PIECES
    wall = floor[0] + 1
    for row in range(top, floor[1]):
        game.tilemap.set(floor[0], row, ladder)
        game.tilemap.set(wall, row, dirt)
    settle(game)
    assert game.tilemap.get(floor[0], top) == ladder
    for row in range(top, floor[1]):
        dig_out(game, content, (wall, row))
    # The floor still holds the run from below.
    settle(game)
    assert game.tilemap.get(floor[0], floor[1] - 1) == ladder
    dig_out(game, content, floor)
    settle(game)
    assert all(
        game.tilemap.get(floor[0], row) == AIR for row in range(top, floor[1])
    )


def test_a_tree_falls_when_the_ground_under_it_goes(
    content: Content,
) -> None:
    """A trunk left standing in the air comes down, crown and all."""
    game, floor = start(content)
    log = content.blocks.id_of("oak_log")
    crown = content.blocks.id_of("oak_leaf")
    for row in range(floor[1] - PIECES, floor[1]):
        game.tilemap.set(floor[0], row, log)
    game.tilemap.set(floor[0], floor[1] - PIECES - 1, crown)
    dig_out(game, content, floor)
    settle(game)
    assert all(
        game.tilemap.get(floor[0], row) == AIR
        for row in range(floor[1] - PIECES - 1, floor[1])
    )
    assert got(game, "oak_log") == PIECES


def test_a_trunk_wedged_between_walls_stays(content: Content) -> None:
    """A log with a block beside it is held, like a beam in a mine."""
    game, floor = start(content)
    log = content.blocks.id_of("oak_log")
    spot = (floor[0], floor[1] - 1)
    game.tilemap.set(*spot, log)
    game.tilemap.set(floor[0] + 1, spot[1], content.blocks.id_of("dirt"))
    dig_out(game, content, floor)
    settle(game)
    assert game.tilemap.get(*spot) == log


def test_sand_falling_takes_a_sign_off_it(content: Content) -> None:
    """A sign on sand that slides away comes down too."""
    game, floor = start(content)
    sand = content.blocks.id_of("sand")
    sign = content.blocks.id_of("sign")
    game.tilemap.set(floor[0], floor[1] - 1, sand)
    game.tilemap.set(floor[0], floor[1] - 2, sign)
    dig_out(game, content, floor)
    settle(game)
    assert game.tilemap.get(floor[0], floor[1] - 2) == AIR


def hold_and_use(
    content: Content, held: str, block: str
) -> tuple[Game, tuple[int, int]]:
    """Hold an item and use it on a block beside the player for a while.

    Returns:
        tuple[Game, tuple[int, int]]: The game and the block's tile.

    """
    game, floor = start(content)
    hold(game, content, held)
    tile = (floor[0] - 2, floor[1] - 1)
    game.tilemap.set(*tile, content.blocks.id_of(block))
    for _ in range(SHOVEL_TICKS):
        game.tick(TickInput(use=True, target=tile))
        if game.tilemap.get(*tile) == AIR:
            break
    return game, tile


@pytest.mark.parametrize(
    ("held", "block"),
    [
        ("wooden_hammer", "dirt"),
        ("wooden_hammer", "oak_leaf"),
        ("wooden_hammer", "poppy"),
        ("wooden_pickaxe", "oak_planks"),
        ("wooden_pickaxe", "crafting_bench"),
        ("wooden_pickaxe", "chest"),
        ("wooden_pickaxe", "wooden_door"),
        ("wooden_pickaxe", "bed"),
        ("wooden_axe", "cobblestone"),
        ("wooden_axe", "glass"),
        ("wooden_axe", "furnace"),
    ],
)
def test_a_tool_that_does_not_suit_still_gets_a_block_down(
    content: Content, held: str, block: str
) -> None:
    """Whatever a player builds, any early tool takes it down again."""
    game, tile = hold_and_use(content, held, block)
    assert game.tilemap.get(*tile) == AIR


def test_ores_still_need_the_right_pickaxe(content: Content) -> None:
    """Only what players place got softer: ore stays out of an axe's reach."""
    axe = content.items["wooden_axe"]
    for name in ("iron", "copper", "stone"):
        assert tool_power(axe, content.blocks.by_name(name)) == 0
