# Copyright (c) 2026 Schunche
"""Crafting stations: who needs which, and the way up from nothing."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.client.recipe_book import RecipeBook, station_label
from sch5n.game.crafting import craft, fill_recipe
from sch5n.game.inventory import MAX_CRAFTING_SIDE, ItemStack
from sch5n.game.mining import can_place
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.world.tilemap import TileMap
from tests.test_full_hand import beside, game_holding, use_until_gone
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content

SPOT = (3, 9)
"""A tile next to where players spawn, in reach."""
HAND_MADE = {
    "oak_planks",
    "birch_planks",
    "pine_planks",
    "jungle_planks",
    "acacia_planks",
    "stick",
    "crafting_bench",
    "torch",
}
"""The very basics, made without any station."""
STATIONS = {
    "bench": "crafting_bench",
    "smithy": "smithy",
    "loom": "loom",
    "alembic": "alembic",
    "cooking_pot": "cooking_pot",
    "mason_table": "mason_table",
}
"""Crafting stations, with the block each one is."""
EXAMPLES = {
    "bench": ["wooden_pickaxe", "stone_axe", "furnace", "chest", "bow"],
    "smithy": ["copper_pickaxe", "iron_sword", "gold_boots", "shears"],
    "loom": ["cloth_cap", "leather_boots", "red_dye", "bed", "sling"],
    "alembic": ["glass_bottle", "regeneration_potion", "swiftness_potion"],
    "cooking_pot": ["stew", "bread", "carrot_cake"],
    "mason_table": ["stone_bricks", "stone_wall", "sandstone", "mud_bricks"],
}
"""Some of what each station makes, which no other station does."""


def stations_of(content: Content) -> set[str]:
    """Name the stations the blocks of the game provide.

    Returns:
        set[str]: Their names.

    """
    return {
        block.spec.station
        for block in content.blocks
        if block.spec.station is not None
    }


def test_every_recipe_station_exists_and_is_craftable(
    content: Content,
) -> None:
    """Each station is a block, an item and made at an earlier station."""
    provided = stations_of(content)
    needed = {r.station for r in content.recipes if r.station}
    assert needed <= provided
    assert set(STATIONS) <= provided
    made_at: dict[str, str | None] = {}
    for recipe in content.recipes:
        made_at.setdefault(recipe.result.item, recipe.station)
    reachable: set[str | None] = {None}
    for _ in provided:
        for station, block in STATIONS.items():
            item = content.items[block]
            assert item.spec.places == block
            assert content.blocks.by_name(block).spec.station == station
            assert block in made_at, f"nothing makes the {station}"
            if made_at[block] in reachable:
                reachable.add(station)
    assert set(STATIONS) <= reachable
    assert all(r.station in reachable for r in content.recipes), (
        "a recipe needs a station nobody can build"
    )


def test_hand_crafting_is_only_the_basics(content: Content) -> None:
    """Without a station only planks, sticks, the bench and torches."""
    by_hand = {r.result.item for r in content.recipes if not r.station}
    assert by_hand == HAND_MADE


def test_every_station_enlarges_the_grid(content: Content) -> None:
    """Recipes of every station fit, as the station gives the large grid."""
    for block in STATIONS.values():
        spec = content.blocks.by_name(block).spec
        assert spec.crafting_side == MAX_CRAFTING_SIDE
    assert content.blocks.by_name("furnace").spec.crafting_side is None


def test_each_station_makes_its_own_group(content: Content) -> None:
    """The recipe groups sit at the station the design names."""
    at = {r.result.item: r.station for r in content.recipes}
    for station, items in EXAMPLES.items():
        for item in items:
            assert at[item] == station, item
    for recipe in content.recipes:
        item = recipe.result.item
        if item.endswith("_potion"):
            assert recipe.station == "alembic", item
        if item.endswith(("_helmet", "_chestplate", "_leggings", "_boots")):
            expected = (
                "loom" if item.startswith(("cloth", "leather")) else ("smithy")
            )
            assert recipe.station == expected, item
        if item.startswith(("wooden_", "stone_")) and item.endswith((
            "pickaxe",
            "axe",
            "shovel",
            "hoe",
            "sword",
            "hammer",
        )):
            assert recipe.station == "bench", item
    for name in ("copper", "tin", "iron", "silver", "gold", "platinum"):
        for tool in ("pickaxe", "axe", "shovel", "sword"):
            assert at[f"{name}_{tool}"] == "smithy"


class Walk:
    """A game, played at the crafting grid with stations placed one by one."""

    def __init__(self, content: Content) -> None:
        """Start a game on flat ground."""
        self.content = content
        self.game = Game(
            content, flat_world(content), GameSetup(seed=1, spawn=(0, 0))
        )
        self.game.tick(TickInput())

    def give(self, name: str, amount: int = 1) -> None:
        """Put items into the inventory, as if gathered."""
        leftover = self.game.inventory.add(
            ItemStack(self.content.items[name], amount)
        )
        assert leftover is None

    def have(self, name: str) -> int:
        """Count an item in the inventory.

        Returns:
            int: How many there are.

        """
        return sum(
            s.amount
            for s in self.game.inventory
            if s is not None and s.item.name == name
        )

    def stand_at(self, station: str | None) -> None:
        """Put one station block in reach, and none else."""
        tilemap = self.game.tilemap
        tilemap.set(*SPOT, 0)
        if station is not None:
            tilemap.set(*SPOT, self.content.blocks.id_of(STATIONS[station]))
        self.game.tick(TickInput())
        assert self.game.inventory.stations == (
            frozenset() if station is None else {station}
        )

    def make(self, item: str, times: int = 1) -> bool:
        """Craft an item with the recipe book's help, as often as asked.

        Returns:
            bool: Whether the item was made every time.

        """
        inventory = self.game.inventory
        indexes = [
            i
            for i, r in enumerate(self.content.recipes)
            if r.result.item == item
        ]
        for _ in range(times):
            if not any(
                fill_recipe(inventory, self.content, i) for i in indexes
            ):
                return False
            assert craft(inventory, self.content)
            made = inventory.cursor
            assert made is not None
            inventory.cursor = None
            assert inventory.add(made) is None
            for slot in range(len(inventory.crafting)):
                inventory.stow_crafting(slot)
        return True


def build_workshop(content: Content) -> Walk:
    """Walk from bare hands to one of every station, in the inventory.

    Returns:
        Walk: The game, standing at no station.

    """
    walk = Walk(content)
    walk.give("oak_log", 8)
    walk.give("slime_ball")
    walk.give("stick", 2)  # Punched out of leaves.
    walk.stand_at(None)
    assert walk.make("oak_planks", 6)
    assert walk.make("stick", 2)
    assert walk.make("torch")
    assert walk.make("crafting_bench")
    assert not walk.make("wooden_pickaxe"), "needs the bench's grid"

    walk.stand_at("bench")
    assert walk.make("wooden_pickaxe")
    walk.give("cobblestone", 40)  # Mined with it.
    assert walk.make("stone_pickaxe")
    assert walk.make("furnace")
    assert not walk.make("smithy"), "needs a metal ingot"

    # Ore is smelted in the furnace, which is its own station.
    for ore, ingot in (
        ("copper_ore", "copper_ingot"),
        ("sand_block", "glass_block"),
    ):
        assert content.smelting[ore].result.item == ingot
    walk.give("copper_ingot", 24)
    walk.give("glass_block", 8)
    assert walk.make("smithy")
    assert walk.make("loom")
    assert walk.make("mason_table")
    assert walk.make("alembic")
    assert walk.make("cooking_pot")
    for item in ("copper_pickaxe", "iron_sword", "copper_boots", "bread"):
        assert not walk.make(item), f"{item} is not for the bench"
    return walk


def test_the_early_game_works_from_nothing(content: Content) -> None:
    """Every station can be built from what the first hours bring."""
    walk = build_workshop(content)
    for block in STATIONS.values():
        if block != "crafting_bench":
            assert walk.have(block) == 1, block


def test_each_station_makes_its_things_only(content: Content) -> None:
    """With a station in reach its recipes work, other stations' do not."""
    walk = build_workshop(content)
    walk.stand_at("smithy")
    assert walk.make("copper_pickaxe")
    assert walk.make("copper_helmet")
    assert not walk.make("wooden_pickaxe"), "wooden tools are for the bench"
    assert not walk.make("cloth_cap")

    walk.stand_at("loom")
    walk.give("cloth", 8)
    walk.give("leather", 4)
    assert walk.make("cloth_cap")
    assert walk.make("leather_boots")
    assert walk.make("bed")
    assert not walk.make("copper_pickaxe")

    walk.stand_at("mason_table")
    walk.give("stone_block", 8)  # Cobblestone smelted.
    assert walk.make("stone_bricks")
    assert walk.make("stone_wall")
    assert not walk.make("stone_pickaxe")

    walk.stand_at("alembic")
    assert walk.make("glass_bottle")
    walk.give("water_bottle")
    walk.give("carrot")
    assert walk.make("swiftness_potion")

    walk.stand_at("cooking_pot")
    for name in ("mushroom", "cooked_meat", "wheat", "wheat"):
        walk.give(name, 3)
    assert walk.make("stew")
    assert walk.make("bread")
    assert not walk.make("glass_bottle")


def test_the_recipe_book_filters_by_station(content: Content) -> None:
    """Clicking the title steps through all, by hand and each station."""
    book = RecipeBook(content)
    assert book.stations
    assert book.shown == [i for i in book.order if i not in book.twins]
    seen = [book.filter]
    for _ in range(len(book.stations) + 2):
        book.cycle_filter()
        seen.append(book.filter)
        listed = book.shown
        assert book.filter is None or all(
            book.entries[i].station == book.filter for i in listed
        )
        assert listed
    assert seen[0] is None
    assert seen[1] is not None
    assert not seen[1]
    assert seen[-1] is None
    assert set(seen[2:-1]) == set(book.stations)
    book.filter = "alembic"
    assert "Alembic" in book.heading
    assert station_label("cooking_pot") == "Cooking Pot"
    assert station_label("mason_table") == "Mason's Table"
    assert station_label("bench") == "Crafting Bench"
    assert not station_label("")


def test_stations_stand_on_the_ground(content: Content) -> None:
    """A station needs a floor, not a wall, and drops when it goes."""
    tilemap = TileMap(content.blocks)
    stone = content.blocks.id_of("stone")
    tilemap.set(1, 0, stone)
    for block in content.blocks:
        if block.spec.station is None:
            continue
        assert block.spec.stands, block.name
        assert not can_place(tilemap, 2, 0, block), block.name
        assert can_place(tilemap, 1, -1, block), block.name
    game = game_holding(content, "wooden_shovel")
    x, y = beside(game)
    bench = content.blocks.id_of("crafting_bench")
    game.tilemap.set(x, y, bench)
    floor = game.tilemap.get(x, y + 1)
    assert use_until_gone(game, (x, y + 1), floor)
    assert game.tilemap.get(x, y) != bench
