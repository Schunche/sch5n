# Copyright (c) 2026 Schunche
"""Cooking and smelting in a furnace."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.inventory import Inventory, ItemStack
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.game.smelting import FUEL, INPUT, OUTPUT, Furnace, tick_furnace
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content

RATE = 60
THREE = 3


def furnace_slots(
    content: Content, ore: str, fuel: str, amount: int = 1
) -> Inventory:
    """Fill a furnace with ore and fuel.

    Returns:
        Inventory: The three slots.

    """
    slots = Inventory(THREE)
    slots.slots[INPUT] = ItemStack(content.items[ore], amount)
    slots.slots[FUEL] = ItemStack(content.items[fuel])
    return slots


def run(
    content: Content,
    slots: Inventory,
    seconds: float,
    fire: Furnace | None = None,
) -> Furnace:
    """Let a furnace work.

    Returns:
        Furnace: Its fire.

    """
    fire = fire or Furnace()
    for _ in range(round(seconds * RATE)):
        tick_furnace(fire, slots, content, RATE)
    return fire


def test_a_baked_apple_feeds_more_than_an_apple(content: Content) -> None:
    """The cooked fruit restores more hunger."""
    apple, baked = content.items["apple"], content.items["baked_apple"]
    assert baked.spec.food > apple.spec.food
    assert content.smelting["apple"].result.item == "baked_apple"


def test_ore_and_fuel_make_an_ingot_over_time(content: Content) -> None:
    """After its smelting time the ore is gone and an ingot is waiting."""
    slots = furnace_slots(content, "copper_ore", "stick")
    seconds = content.smelting["copper_ore"].seconds
    fire = run(content, slots, seconds / 2)
    assert slots.slots[OUTPUT] is None
    run(content, slots, seconds, fire)
    assert slots.slots[INPUT] is None
    assert slots.slots[FUEL] is None
    out = slots.slots[OUTPUT]
    assert out is not None
    assert out.item.name == "copper_ingot"


def test_no_fuel_or_no_room_means_no_work(content: Content) -> None:
    """Without fuel, or with another item in the output, nothing is lit."""
    slots = furnace_slots(content, "iron_ore", "stick")
    slots.slots[FUEL] = None
    run(content, slots, 30)
    assert slots.slots[INPUT] is not None
    slots = furnace_slots(content, "iron_ore", "stick")
    slots.slots[OUTPUT] = ItemStack(content.items["copper_ingot"])
    fire = run(content, slots, 30)
    assert not fire.lit
    assert slots.slots[FUEL] is not None


def test_a_fuel_item_burns_for_several_ores(content: Content) -> None:
    """A log keeps the fire going for more than one ore."""
    slots = furnace_slots(content, "tin_ore", "oak_log", 3)
    run(content, slots, 100)
    out = slots.slots[OUTPUT]
    assert out is not None
    assert out.amount == THREE
    assert slots.slots[FUEL] is None


def test_the_game_runs_furnaces_it_has_opened(content: Content) -> None:
    """A furnace block with contents smelts while the world ticks."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    tile = (4, 9)
    game.tilemap.set(*tile, content.blocks.id_of("furnace"))
    slots = game.chest_at(*tile)
    assert slots is not None
    slots.slots[INPUT] = ItemStack(content.items["gold_ore"])
    slots.slots[FUEL] = ItemStack(content.items["stick"])
    seconds = content.smelting["gold_ore"].seconds
    for _ in range(round(seconds * game.config.tick_rate) + 5):
        game.tick(TickInput())
    out = slots.slots[OUTPUT]
    assert out is not None
    assert out.item.name == "gold_ingot"


def test_a_burning_furnace_shows_its_flame_and_goes_cold_after(
    content: Content,
) -> None:
    """The block swaps for its lit twin while the fire is going, and back."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    blocks = content.blocks
    tile = (4, 9)
    game.tilemap.set(*tile, blocks.id_of("furnace"))
    slots = game.chest_at(*tile)
    assert slots is not None
    game.tick(TickInput())
    assert game.tilemap.get(*tile) == blocks.id_of("furnace")
    slots.slots[INPUT] = ItemStack(content.items["gold_ore"])
    slots.slots[FUEL] = ItemStack(content.items["stick"])
    game.tick(TickInput())
    assert game.tilemap.get(*tile) == blocks.id_of("furnace_lit")
    lit = blocks.by_name("furnace_lit").spec
    assert lit.light > 0
    assert lit.station == "furnace"
    assert lit.drop == blocks.by_name("furnace").spec.drop
    # The stick burns out long before the smelting is done.
    for _ in range(
        round(content.items["stick"].spec.fuel * game.config.tick_rate) + 5
    ):
        game.tick(TickInput())
    assert game.tilemap.get(*tile) == blocks.id_of("furnace")
    # A saved world's lit furnace goes cold when nothing burns it any more.
    game.tilemap.set(*tile, blocks.id_of("furnace_lit"))
    slots.slots[FUEL] = None
    game.tick(TickInput())
    assert game.tilemap.get(*tile) == blocks.id_of("furnace")


def test_a_furnace_with_more_fuel_waiting_never_flashes_cold(
    content: Content,
) -> None:
    """The block stays lit as one stick runs out and the next lights."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    blocks = content.blocks
    tile = (4, 9)
    game.tilemap.set(*tile, blocks.id_of("furnace"))
    slots = game.chest_at(*tile)
    assert slots is not None
    slots.slots[INPUT] = ItemStack(content.items["gold_ore"], 5)
    slots.slots[FUEL] = ItemStack(content.items["stick"], 2)
    burn = round(content.items["stick"].spec.fuel * game.config.tick_rate)
    game.tick(TickInput())
    for _ in range(burn + 10):
        game.tick(TickInput())
        assert game.tilemap.get(*tile) == blocks.id_of("furnace_lit")


def test_sand_smelts_into_glass(content: Content) -> None:
    """Glass is a solid block made by smelting sand."""
    assert content.smelting["sand_block"].result.item == "glass_block"
    assert content.items["glass_block"].spec.places == "glass"
    assert content.blocks.by_name("glass").spec.solid


def test_a_lava_bucket_fuels_a_furnace_and_leaves_a_bucket(
    content: Content,
) -> None:
    """Lava burns for a long while; the empty bucket stays in the slot."""
    slots = furnace_slots(content, "raw_meat", "lava_bucket")
    run(content, slots, 1)
    fuel = slots.slots[FUEL]
    assert fuel is not None
    assert fuel.item.name == "bucket"


def test_mushroom_stew_is_the_heartiest_meal(content: Content) -> None:
    """Stew is crafted from mushroom, meat and wheat and beats bread."""
    stew = content.items["stew"].spec.food
    assert stew > content.items["bread"].spec.food
    assert any(
        set(r.ingredients) == {"mushroom", "cooked_meat", "wheat"}
        and r.result.item == "stew"
        for r in content.recipes
    )
