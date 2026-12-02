# Copyright (c) 2026 Schunche
"""Edge cases of inventory and sleeping found by the systems audit."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.daylight import DAY_SECONDS, START
from sch5n.game.inventory import Inventory, ItemStack
from sch5n.game.loot import treasure
from sch5n.game.mobs import KINDS, Mob
from sch5n.game.session import Game, GameSetup, TickInput, teleport
from sch5n.game.smelting import FUEL, INPUT, OUTPUT, click_slot
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content

SLOTS = 40
STACK = 64
BIG = 1000
WORN = 7
MADE = 5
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


def test_a_furnace_output_only_gives_and_its_fuel_slot_takes_fuel(
    content: Content,
) -> None:
    """Hand clicks cannot put things into the output or junk in as fuel."""
    furnace = Inventory(3)
    furnace.slots[OUTPUT] = stack(content, "tin_ingot", MADE)
    # Junk on the cursor is refused by the output and by the fuel slot.
    furnace.cursor = stack(content, "dirt_block", 2)
    click_slot(furnace, OUTPUT, right=False)
    click_slot(furnace, FUEL, right=True)
    assert furnace.cursor is not None
    assert furnace.cursor.item.name == "dirt_block"
    assert furnace.slots[FUEL] is None
    output = furnace.slots[OUTPUT]
    assert output is not None
    assert output.amount == MADE
    # Fuel goes in, and so does ore.
    furnace.cursor = stack(content, "stick", 3)
    click_slot(furnace, FUEL, right=False)
    assert furnace.slots[FUEL] is not None
    furnace.cursor = stack(content, "tin_ore", 2)
    click_slot(furnace, INPUT, right=False)
    assert furnace.slots[INPUT] is not None
    # An empty cursor takes the whole output; the same item tops it up.
    furnace.cursor = None
    click_slot(furnace, OUTPUT, right=True)
    assert furnace.cursor is not None
    assert furnace.cursor.amount == MADE
    assert furnace.slots[OUTPUT] is None
    furnace.slots[OUTPUT] = stack(content, "tin_ingot", STACK)
    furnace.cursor = stack(content, "tin_ingot", STACK - 2)
    click_slot(furnace, OUTPUT, right=False)
    assert furnace.cursor is not None
    assert furnace.cursor.amount == STACK
    output = furnace.slots[OUTPUT]
    assert output is not None
    assert output.amount == STACK - 2


def test_a_treasure_chest_is_never_empty(content: Content) -> None:
    """Every chest has something in it, whichever tile it stands on."""
    for tile in range(3000):
        chest = treasure(27, content.items, 1, (tile, tile * 3))
        assert any(chest)
        assert all(s is None or s.amount <= s.max_amount for s in chest)


def test_a_filled_bucket_stays_in_the_slot_it_was_used_from(
    content: Content,
) -> None:
    """What a used up item turns into takes its place in the hand."""
    game = make_game(content)
    inventory = game.player.inventory
    for index in range(len(inventory)):
        inventory.slots[index] = None
    inventory.slots[0] = stack(content, "iron_pickaxe")
    inventory.slots[5] = stack(content, "bucket")
    inventory.select(5)
    game.tilemap.set(3, 9, content.blocks.id_of("water"))
    game.tick(TickInput(place=True, target=(3, 9)))
    for _ in range(30):
        game.tick(TickInput(place=True, target=(3, 9)))
        if game.tilemap.get(3, 9) == 0:
            break
    assert game.tilemap.get(3, 9) == 0
    held = inventory.slots[5]
    assert held is not None
    assert held.item.name == "water_bucket"
    assert inventory.slots[1] is None


def test_bone_meal_is_kept_when_the_sapling_has_no_room(
    content: Content,
) -> None:
    """Fertilizer is only spent on a sapling that can grow."""
    game = make_game(content)
    blocks = content.blocks
    game.tilemap.set(8, 9, blocks.id_of("oak_sapling"))
    game.garden.plant(8, 9)
    game.tilemap.set(8, 6, blocks.id_of("stone"))
    assert not game.garden.fertilize(8, 9)
    game.tilemap.set(8, 6, 0)
    assert game.garden.fertilize(8, 9)
    game.tick(TickInput())
    assert game.tilemap.get(8, 9) == blocks.id_of("oak_log")


def test_falling_sand_breaks_a_flower_instead_of_hovering(
    content: Content,
) -> None:
    """Sand on top of a plant or torch falls through it, which drops."""
    blocks = content.blocks
    for name in ("poppy", "torch"):
        game = make_game(content)
        game.tilemap.set(10, 9, blocks.id_of(name))
        game.tilemap.set(11, 8, blocks.id_of("stone"))
        game.tilemap.set(10, 8, blocks.id_of("sand"))
        for _ in range(60):
            game.tick(TickInput())
        assert game.tilemap.get(10, 9) == blocks.id_of("sand")
        assert game.tilemap.get(10, 8) == 0
        assert any(f.stack.item.name == name for f in game.floating_items)


def test_sand_that_lands_on_grass_smothers_it(content: Content) -> None:
    """Grass under a fallen block turns to dirt, as under a placed one."""
    blocks = content.blocks
    game = make_game(content)
    # The random spread of grass would smother it too, in time.
    game.garden._spread_grass = lambda: None  # type: ignore[method-assign]  # ruff: ignore[private-member-access]
    game.tilemap.set(10, 10, blocks.id_of("grass"))
    game.tilemap.set(10, 6, blocks.id_of("sand"))
    game.tilemap.set(11, 6, blocks.id_of("stone"))
    for _ in range(45 * game.config.tick_rate):
        game.tick(TickInput())
    assert game.tilemap.get(10, 9) == blocks.id_of("sand")
    assert game.tilemap.get(10, 10) == blocks.id_of("dirt")


def test_a_teleported_player_is_no_longer_in_bed(content: Content) -> None:
    """Being sent elsewhere gets a sleeper up, so the night is not skipped."""
    game = make_game(content)
    first = game.player
    second_id = game.add_player("bob")
    second = game.players[second_id]
    first.sleeping = True
    teleport(first, second)
    assert not first.sleeping
