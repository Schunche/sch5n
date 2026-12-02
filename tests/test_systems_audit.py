# Copyright (c) 2026 Schunche
"""Edge cases of inventory and sleeping found by the systems audit."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.daylight import DAY_SECONDS, START
from sch5n.game.inventory import Inventory, ItemStack
from sch5n.game.mobs import KINDS, Mob
from sch5n.game.session import Game, GameSetup, TickInput
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content

SLOTS = 40
STACK = 64
BIG = 1000
WORN = 7
TILE = 32
MIDNIGHT = int(((0.0 - START) % 1) * DAY_SECONDS * 60)
"""Clock tick of midnight in a new game."""


def stack(
    content: Content, name: str, amount: int = 1, wear: int = 0
) -> ItemStack:
    """Make a stack of an item.

    Returns:
        ItemStack: The stack.

    """
    return ItemStack(content.items[name], amount, wear)


def test_shift_clicking_armor_wears_a_whole_piece(content: Content) -> None:
    """The worn piece is one item, and taking it off gives it back."""
    inventory = Inventory(SLOTS)
    inventory.slots[12] = stack(content, "leather_cap", wear=3)
    inventory.quick_move(12)
    worn = inventory.armor[0]
    assert worn is not None
    assert (worn.amount, worn.wear) == (1, 3)
    assert inventory.slots[12] is None
    inventory.armor_quick(0)
    assert inventory.armor[0] is None
    assert [s.item.name for s in inventory.slots if s] == ["leather_cap"]
    assert inventory.slots[0] is not None
    assert inventory.slots[0].amount == 1


def test_splitting_a_worn_tool_keeps_its_wear(content: Content) -> None:
    """Dragging a tool over empty slots must not mend it."""
    inventory = Inventory(SLOTS)
    inventory.cursor = stack(content, "iron_pickaxe", wear=WORN)
    inventory.spread([3, 4], single=True)
    placed = inventory.slots[3]
    assert placed is not None
    assert placed.wear == WORN


def test_a_stack_bigger_than_a_slot_fills_several(content: Content) -> None:
    """Adding more than a stack holds (a big `/give`) never over-fills."""
    inventory = Inventory(SLOTS)
    assert inventory.add(stack(content, "stone_block", BIG)) is None
    amounts = [s.amount for s in inventory if s]
    assert sum(amounts) == BIG
    assert max(amounts) <= STACK
    left = Inventory(2).add(stack(content, "stone_block", BIG))
    assert left is not None
    assert left.amount == BIG - 2 * STACK
    between = Inventory(SLOTS)
    pile = stack(content, "stone_block", BIG)
    between.add_between(pile, 5, 9)
    assert pile.amount == BIG - 4 * STACK
    assert all(s is None or s.amount <= STACK for s in between)


def make_game(content: Content) -> Game:
    """Start a game on flat ground at midnight.

    Returns:
        Game: The game.

    """
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    game.tick(TickInput())
    game.time_offset = 0
    game.ticks = MIDNIGHT
    return game


def test_a_thrown_tool_keeps_its_wear(content: Content) -> None:
    """A worn tool thrown away is as worn when picked up again."""
    game = make_game(content)
    inventory = game.player.inventory
    inventory.slots[2] = stack(content, "iron_pickaxe", wear=WORN)
    inventory.select(2)
    game.throw_held(game.player)
    assert [f.stack.wear for f in game.floating_items] == [WORN]


def test_only_hostile_creatures_keep_a_player_from_sleeping(
    content: Content,
) -> None:
    """Animals, fish and a tame wolf near the bed do not stop sleep."""
    for name, stops in (
        ("cow", False),
        ("rabbit", False),
        ("fish", False),
        ("butterfly", False),
        ("zombie", True),
        ("wolf", True),
    ):
        game = make_game(content)
        player = game.player
        bed = (int(player.body.x // TILE) + 1, 9)
        game.tilemap.set(*bed, content.blocks.id_of("bed"))
        game.mobs[900] = Mob(
            KINDS[name], (player.body.x + 4 * TILE, player.body.y)
        )
        game.sleep_in(player, bed)
        assert player.sleeping is not stops, name
    game = make_game(content)
    player = game.player
    bed = (int(player.body.x // TILE) + 1, 9)
    game.tilemap.set(*bed, content.blocks.id_of("bed"))
    pet = Mob(KINDS["wolf"], (player.body.x + 4 * TILE, player.body.y))
    pet.tamed = True
    game.mobs[900] = pet
    game.sleep_in(player, bed)
    assert player.sleeping
