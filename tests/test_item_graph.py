# Copyright (c) 2026 Schunche
"""Where every item comes from, and what it takes to get there.

The game's data says how each item is obtained: by breaking a block that
world generation lays down, from a creature, a chest or a line, by
crafting or by smelting. This works out, from empty hands, what a player
can reach in a world, so a recipe that needs something nobody can get, or
two stations that wait for each other, fails here instead of in somebody's
world. The rest checks that recipes, gear, food and fuel agree with each
other.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import product
from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.game.loot import LOOT
from sch5n.game.mining import tool_power
from sch5n.game.mobs import KINDS
from sch5n.game.projectiles import Projectile
from sch5n.game.session import FISH_TREASURE, TickInput
from sch5n.game.vitals import MAX_HUNGER
from sch5n.world.biomes import BIOMES
from sch5n.world.generator import ORE_PAIRS
from sch5n.world.terrain import MAX_CY, MIN_CY, Terrain
from sch5n.world.tilemap import CHUNK_SIZE
from tests.test_mobs import GROUND, make_game

if TYPE_CHECKING:
    from collections.abc import Iterable

    from sch5n.game.content import BlockDef, Content, ItemDef, RecipeSpec

METALS = tuple(metal for pair in ORE_PAIRS for metal in pair)
WORLDS = list(product(*ORE_PAIRS))
"""Every combination of ores a world can hold."""
SCAN_SEEDS = (101, 102, 103)
SCAN_REACH = 2
"""Chunk columns looked at either side of the nearest stretch of each biome."""
CREATIVE_ONLY = {
    "frost_shard": "picture of the Frost Warden's volley",
    "sand_dart": "picture of the Dune Pharaoh's volley",
    "bog_glob": "picture of the Bog Hag's glob, which splats",
    "ember_orb": "picture of the Abyss Wyrm's volley",
    "jungle_grass": "turf drops dirt when broken, like grass",
}
"""Items no survival player can get, each with why that is meant.

Hostile missiles never land as items (`Projectile.hostile` skips the block
hit), so the items of a boss's missiles only exist to give them a picture.
Grass-like turf drops plain dirt, so the turf item is for creative building.
"""
MISSILES = tuple(name for name in CREATIVE_ONLY if name != "jungle_grass")
EVENT_BOSSES = frozenset({"slime_baron", "slime_baronet"})
"""Bosses no item calls: they come out of slime."""
SMELTER = "furnace"
"""What `World._stations` calls a lit smelter in reach."""
GROUPS = (
    ("wooden",),
    ("stone",),
    ("copper", "tin"),
    ("iron", "lead"),
    ("silver", "tungsten"),
    ("gold", "platinum"),
)
"""Gear materials from the weakest to the best; a world has one ore of each
metal pair, so the members of a group stand in for each other."""
PIECES = ("helmet", "chestplate", "leggings", "boots")
STACKS = (1, 4, 16, 64)
"""The stack sizes items use."""
MAX_FUEL = 100.0
"""Most seconds an item burns: a bucket of lava."""
VARIANTS = {
    "oak_planks": "from a log, and from the sticks of a log",
    "torch": "one from a leaf, four from slime or charcoal",
    "stew": "a different vegetable in each",
    "climbing_claws": "iron or lead",
    "lantern": "iron or lead",
    "arrow": "the layouts of one recipe",
}
"""Items with more than one recipe, each with why."""
SAME_COST = frozenset({"stew", "climbing_claws", "lantern", "arrow"})
"""Of those, the ones whose recipes cost the same bar the swapped item."""


def fuel_items(content: Content) -> set[str]:
    """Name the items a furnace burns.

    Returns:
        set[str]: The item names.

    """
    return {item.name for item in content.items if item.spec.fuel > 0}


def drops_of(block: BlockDef) -> set[str]:
    """List what breaking a block may leave.

    Returns:
        set[str]: Item names: its own drop and its chance drops.

    """
    spec = block.spec
    found = {extra.item for extra in spec.extra_drops}
    if spec.drop is not None:
        found.add(spec.drop)
    return found


def slots_of(recipe: RecipeSpec) -> list[tuple[str, ...]]:
    """List what each slot of a recipe may hold.

    Returns:
        list[tuple[str, ...]]: The items that fit each distinct ingredient.

    """
    if recipe.pattern:
        symbols = set("".join(recipe.pattern)) - {" "}
        return [recipe.choices(symbol) for symbol in sorted(symbols)]
    return [(name,) for name in recipe.ingredients]


def amounts_of(recipe: RecipeSpec) -> Counter[tuple[str, ...]]:
    """Count what a recipe uses of each ingredient.

    Returns:
        Counter[tuple[str, ...]]: Amount by the items that may fill it.

    """
    if recipe.pattern:
        symbols = "".join(recipe.pattern).replace(" ", "")
        return Counter(recipe.choices(symbol) for symbol in symbols)
    return Counter((name,) for name in recipe.ingredients)


def blocks_in(content: Content, terrain: Terrain, first: int) -> set[str]:
    """Name the blocks in the chunk columns around one.

    Returns:
        set[str]: Block names found within `SCAN_REACH` columns of `first`.

    """
    found: set[str] = set()
    columns = range(first - SCAN_REACH, first + SCAN_REACH + 1)
    for cx, cy in product(columns, range(MIN_CY, MAX_CY + 1)):
        chunk = terrain.chunk(cx, cy)
        if chunk is None:
            continue
        for block_id in np.unique(chunk.blocks):
            block = content.blocks.get(int(block_id))
            if block is not None:
                found.add(block.name)
    return found


@pytest.fixture(scope="module")
def scanned(content: Content) -> frozenset[str]:
    """Find the blocks that world generation lays down, ores aside.

    Returns:
        frozenset[str]: Block names found in a few generated worlds.

    """
    found: set[str] = set()
    for seed in SCAN_SEEDS:
        terrain = Terrain(content.blocks, seed)
        for biome in BIOMES:
            first = terrain.nearest_biome(0, biome) // CHUNK_SIZE
            found |= blocks_in(content, terrain, first)
    return frozenset(found - set(METALS))


class World:
    """What a player with empty hands can come to hold in one world."""

    def __init__(
        self,
        content: Content,
        natural: Iterable[str],
        ores: Iterable[str],
        *,
        luck: bool = True,
    ) -> None:
        """Take the blocks the land is made of, and its ores.

        Treasure chests give out ingots whatever ores the world has, so
        `luck=False` leaves them out to see the ladder of ores alone.
        """
        self.content = content
        self.luck = luck
        self.natural = {*natural, *ores}
        if {"water", "lava"} <= self.natural:
            # Still lava meeting water cools into obsidian (`fluids.py`).
            self.natural.add("obsidian")
        self.stage: dict[str, int] = {}
        """Round in which each item first came within reach."""
        self._fuel = fuel_items(content)
        self._work()

    def has(self, name: str) -> bool:
        """Whether an item can be had.

        Returns:
            bool: True if some chain of steps leads to it.

        """
        return name in self.stage

    def _breaks(self, block: BlockDef, held: set[str]) -> bool:
        """Whether bare hands or something held can break a block.

        Returns:
            bool: True if blows wear it down.

        """
        if block.spec.hand_power > 0 or block.spec.hand_pickup:
            return True
        items = self.content.items
        return any(tool_power(items[name], block) > 0 for name in held)

    def _stations(self, held: set[str]) -> set[str]:
        """Name the stations a player could set up from what is held.

        Returns:
            set[str]: Station names; `SMELTER` when a furnace has fuel.

        """
        found: set[str] = set()
        for name in held:
            places = self.content.items[name].spec.places
            if places is None:
                continue
            spec = self.content.blocks.by_name(places).spec
            if spec.station:
                found.add(spec.station)
            if spec.smelter and self._fuel & held:
                found.add(SMELTER)
        return found

    def _from_land(self, held: set[str]) -> set[str]:
        """List what breaking the land's blocks, chests and creatures give.

        Returns:
            set[str]: Item names.

        """
        content = self.content
        items = content.items
        got: set[str] = set()
        for name in self.natural:
            block = content.blocks.by_name(name)
            if self._breaks(block, held):
                got |= drops_of(block)
            if block.spec.loot and self.luck:
                got.update(entry[0] for entry in LOOT)
        for kind in KINDS.values():
            called = any(items[n].spec.summons == kind.name for n in held)
            if kind.boss and kind.name not in EVENT_BOSSES and not called:
                continue
            got.add(kind.drop)
            if kind.extra_drop:
                got.add(kind.extra_drop)
        if "chicken" in KINDS:
            got.add("egg")
        if "water" in self.natural and any(items[n].spec.fishes for n in held):
            got.add("raw_fish")
            if self.luck:
                got.update(FISH_TREASURE)
        return got

    def _from_items(self, held: set[str]) -> set[str]:
        """List what using the held items on the world gives.

        Returns:
            set[str]: Item names.

        """
        got: set[str] = set()
        blocks = self.content.blocks
        for name in held:
            spec = self.content.items[name].spec
            got.add(name)
            block_name = spec.places
            seen: set[str] = set()
            while block_name and block_name not in seen:
                seen.add(block_name)
                block = blocks.by_name(block_name)
                got |= drops_of(block)
                block_name = block.spec.grows_into
            if spec.becomes:
                got.add(spec.becomes)
            into = dict(spec.scoops_into)
            if spec.scoops and spec.becomes:
                into[spec.scoops] = spec.becomes
            got.update(r for b, r in into.items() if b in self.natural)
            if spec.milks:
                got.add(spec.milks)
        return got

    def _from_recipes(self, held: set[str]) -> set[str]:
        """List what crafting and smelting make of the held items.

        Returns:
            set[str]: Item names.

        """
        stations = self._stations(held)
        got = {
            recipe.result.item
            for recipe in self.content.recipes
            if (recipe.station is None or recipe.station in stations)
            and all(any(n in held for n in s) for s in slots_of(recipe))
        }
        if SMELTER in stations:
            got.update(
                smelt.result.item
                for smelt in self.content.smelting.values()
                if smelt.input in held
            )
        return got

    def _work(self) -> None:
        """Take rounds until nothing new comes within reach."""
        held: set[str] = set()
        number = 0
        while True:
            more = (
                self._from_land(held)
                | self._from_items(held)
                | self._from_recipes(held)
            ) - held
            if not more:
                return
            number += 1
            for name in more:
                self.stage[name] = number
            held |= more


def world_of(
    content: Content,
    scanned: frozenset[str],
    ores: tuple[str, ...],
    *,
    luck: bool = True,
) -> World:
    """Make the world of one combination of ores.

    Returns:
        World: Its reachable items.

    """
    return World(content, scanned, ores, luck=luck)


def absent_gear(content: Content, ores: tuple[str, ...]) -> set[str]:
    """Name the ore, ingots and gear of a metal the world lacks.

    Returns:
        set[str]: Item names.

    """
    absent = set(METALS) - set(ores)
    gone = {f"{metal}_{form}" for metal in absent for form in ("ore", "ingot")}
    return gone | {
        item.name for item in content.items if item.spec.tier in absent
    }


@pytest.mark.parametrize("ores", WORLDS, ids="-".join)
def test_every_item_can_be_had_from_empty_hands(
    content: Content, scanned: frozenset[str], ores: tuple[str, ...]
) -> None:
    """Whatever ores a world holds, each item is within reach of survival.

    Only the creative-only pictures (`CREATIVE_ONLY`) and gear of the
    other metal of a pair are out of reach.
    """
    world = world_of(content, scanned, ores)
    skipped = absent_gear(content, ores) | set(CREATIVE_ONLY)
    missing = [
        item.name
        for item in content.items
        if item.name not in skipped and not world.has(item.name)
    ]
    assert not missing, (ores, missing)


def test_the_creative_only_list_is_exactly_what_cannot_be_had(
    content: Content, scanned: frozenset[str]
) -> None:
    """Nothing on the list can be had after all, so it never goes stale."""
    world = world_of(content, scanned, ("copper", "iron", "silver", "gold"))
    assert not [name for name in CREATIVE_ONLY if world.has(name)]
    assert all(name in content.items for name in CREATIVE_ONLY)


def test_world_generation_lays_down_what_the_graph_stands_on(
    scanned: frozenset[str],
) -> None:
    """Water, lava, chests and the common blocks show in generated land."""
    assert {"water", "lava", "treasure_chest", "stone", "oak_log"} <= scanned
    assert {"mushroom", "glow_crystal", "gravel", "sand"} <= scanned


@pytest.mark.parametrize("ores", WORLDS, ids="-".join)
def test_each_pair_of_ores_asks_only_for_tools_of_the_pairs_before(
    content: Content, ores: tuple[str, ...]
) -> None:
    """Pickaxes of lower tiers break the ores of the next: no dead end.

    Wood and stone come first, then the metals of the pairs before.
    """
    for index, pair in enumerate(ORE_PAIRS):
        ore = next(name for name in pair if name in ores)
        before = [
            f"{metal}_pickaxe"
            for earlier in ORE_PAIRS[:index]
            for metal in earlier
            if metal in ores
        ]
        picks = [
            content.items[name]
            for name in ("wooden_pickaxe", "stone_pickaxe", *before)
        ]
        block = content.blocks.by_name(ore)
        assert any(tool_power(pick, block) > 0 for pick in picks), (ore, ores)


@pytest.mark.parametrize("ores", WORLDS, ids="-".join)
def test_gear_comes_in_order_of_its_materials(
    content: Content, scanned: frozenset[str], ores: tuple[str, ...]
) -> None:
    """A world's pickaxes arrive wooden, stone, then one per pair of ores."""
    world = world_of(content, scanned, ores, luck=False)
    ladder = ["wooden", "stone"] + [
        next(metal for metal in pair if metal in ores) for pair in ORE_PAIRS
    ]
    stages = [world.stage[f"{metal}_pickaxe"] for metal in ladder]
    where = dict(zip(ladder, stages, strict=True))
    wooden, stone, first, second, third, fourth = stages
    # Iron and lead break with a stone pickaxe, so they may come with the
    # first pair; silver and tungsten need a pickaxe of the second pair, and
    # gold and platinum one of the third.
    assert wooden < stone < first <= second < third < fourth, (ores, where)


def test_every_station_can_be_set_up_without_itself(
    content: Content, scanned: frozenset[str]
) -> None:
    """Each station's own item is not made at the station it makes."""
    world = world_of(content, scanned, ("copper", "iron", "silver", "gold"))
    stations = {
        block.spec.station for block in content.blocks if block.spec.station
    }
    for station in stations - {SMELTER}:
        items = [
            item.name
            for item in content.items
            if item.spec.places
            and content.blocks.by_name(item.spec.places).spec.station
            == station
        ]
        assert any(world.has(name) for name in items), station
        for recipe in content.recipes:
            if recipe.result.item in items:
                assert recipe.station != station, station


def test_every_recipe_fits_the_grid_of_its_station(content: Content) -> None:
    """Hand crafting is two by two; a station is as wide as it says."""
    sides = {
        block.spec.station: block.spec.crafting_side
        for block in content.blocks
        if block.spec.station and block.spec.crafting_side
    }
    for recipe in content.recipes:
        assert recipe.station is None or recipe.station in sides, recipe
        side = 2 if recipe.station is None else sides[recipe.station]
        if recipe.pattern:
            assert len(recipe.pattern) <= side, recipe.result.item
            assert len(recipe.pattern[0]) <= side, recipe.result.item
        else:
            assert len(recipe.ingredients) <= side**2, recipe.result.item


@pytest.mark.parametrize("name", MISSILES)
def test_a_boss_missile_that_lands_is_lost(
    content: Content, name: str
) -> None:
    """Why the pictures of boss missiles are creative only."""
    shooters = [k for k in KINDS.values() if k.shot_item == name]
    assert shooters
    assert all(kind.boss for kind in shooters)
    game = make_game(content)
    for index in range(40):
        game.projectiles[index] = Projectile(
            name,
            100,
            GROUND - 2,
            0,
            5,
            3,
            hostile=True,
            sticky=shooters[0].shot_sticky,
        )
    for _ in range(10):
        game.tick(TickInput())
    assert not [f for f in game.floating_items if f.stack.item.name == name]


def key_of(recipe: RecipeSpec) -> tuple[object, ...]:
    """Name what a recipe asks for, whatever it is mirrored to.

    Returns:
        tuple[object, ...]: Equal for recipes that fill the same grid.

    """
    if recipe.pattern:
        rows = tuple(
            tuple(
                "" if symbol == " " else "/".join(recipe.choices(symbol))
                for symbol in row
            )
            for row in recipe.pattern
        )
        mirrored = tuple(row[::-1] for row in rows)
        return ("shaped", min(rows, mirrored), recipe.station)
    return ("loose", tuple(sorted(recipe.ingredients)), recipe.station)


def test_no_recipe_is_written_twice(content: Content) -> None:
    """Two recipes never ask for the same grid, mirrored or not."""
    seen: dict[tuple[object, ...], str] = {}
    for recipe in content.recipes:
        key = key_of(recipe)
        assert key not in seen, (recipe.result.item, seen.get(key))
        seen[key] = recipe.result.item


def claims_of(recipe: RecipeSpec) -> list[tuple[str, tuple[object, ...]]]:
    """List every grid a recipe takes, as what it would be matched by.

    Returns:
        list[tuple[str, tuple[object, ...]]]: `shaped` with the rows (also
        mirrored) of each way to fill a shaped recipe, and `bag` with the
        sorted items of each way to fill any recipe.

    """
    if not recipe.pattern:
        return [("bag", tuple(sorted(recipe.ingredients)))]
    symbols = sorted(set("".join(recipe.pattern)) - {" "})
    found: list[tuple[str, tuple[object, ...]]] = []
    for picks in product(*(recipe.choices(s) for s in symbols)):
        named = dict(zip(symbols, picks, strict=True))
        rows = tuple(
            tuple(named.get(symbol, "") for symbol in row)
            for row in recipe.pattern
        )
        found += [
            ("shaped", rows),
            ("shaped", tuple(row[::-1] for row in rows)),
            (
                "bag",
                tuple(sorted(name for row in rows for name in row if name)),
            ),
        ]
    return found


def test_no_two_recipes_fit_one_grid_with_different_results(
    content: Content,
) -> None:
    """The first recipe that fits wins, so a clash would hide the second.

    Shaped recipes clash on a layout; a shapeless one clashes with any
    recipe that uses the same items, wherever they sit.
    """
    made: dict[tuple[str, tuple[object, ...]], set[tuple[str, int]]] = (
        defaultdict(set)
    )
    loose: set[tuple[object, ...]] = set()
    for recipe in content.recipes:
        result = (recipe.result.item, recipe.result.amount)
        for kind, body in claims_of(recipe):
            made[kind, body].add(result)
            if not recipe.pattern:
                loose.add(body)
    for (kind, body), results in made.items():
        if kind == "shaped" or body in loose:
            assert len(results) == 1, (body, results)


def normal(name: str) -> str:
    """Name an ingredient by its role, so metals and woods compare equal.

    Returns:
        str: `material` or `veg` for those, else `name`.

    """
    if name.endswith(("_ingot", "_planks")) or name in {
        "cobblestone",
        "stone_block",
    }:
        return "material"
    if name in {"carrot", "wheat", "potato"}:
        return "veg"
    return name


def shape_of(recipe: RecipeSpec) -> tuple[tuple[str, int], ...]:
    """Reduce what a recipe costs to roles and amounts.

    Returns:
        tuple[tuple[str, int], ...]: Sorted role and amount pairs.

    """
    cost: Counter[str] = Counter()
    for choices, count in amounts_of(recipe).items():
        cost[normal(choices[0])] += count
    return tuple(sorted(cost.items()))


def test_an_item_with_several_recipes_is_listed_here(content: Content) -> None:
    """A second way to make something is a choice, so it is written down."""
    made = Counter(recipe.result.item for recipe in content.recipes)
    several = {name for name, count in made.items() if count > 1}
    assert several == set(VARIANTS)


def test_recipes_for_one_item_cost_the_same_but_for_the_swap(
    content: Content,
) -> None:
    """Metals, vegetables and layouts change a recipe, not its price."""
    for name in SAME_COST:
        recipes = [r for r in content.recipes if r.result.item == name]
        assert len({r.result.amount for r in recipes}) == 1, name
        assert len({shape_of(r) for r in recipes}) == 1, name


@pytest.mark.parametrize(
    "kind",
    [
        "pickaxe",
        "axe",
        "shovel",
        "lopper",
        "sword",
        "hoe",
        "hammer",
        *PIECES,
    ],
)
def test_gear_of_every_material_costs_the_same(
    content: Content, kind: str
) -> None:
    """A pickaxe is three of the material and two sticks in any metal."""
    costs = {
        recipe.result.item: shape_of(recipe)
        for recipe in content.recipes
        if recipe.result.item.endswith(f"_{kind}")
        and content.items[recipe.result.item].spec.tier
        in {*(m for group in GROUPS for m in group)}
    }
    assert len(set(costs.values())) == 1, costs


def tier_stat(content: Content, kind: str, stat: str) -> list[list[float]]:
    """Collect a statistic of one kind of gear for each group of materials.

    Returns:
        list[list[float]]: A list of values per group that has the kind.

    """
    found: list[list[float]] = []
    for group in GROUPS:
        values = []
        for metal in group:
            name = f"{metal}_{kind}"
            if name not in content.items:
                continue
            spec = content.items[name].spec
            if stat == "power":
                values.append(next(iter(spec.tool_power.values())))
            elif stat == "speed":
                power = next(iter(spec.tool_power.values()))
                values.append(power / spec.use_time)
            elif stat == "dps":
                values.append(spec.damage / spec.use_time)
            elif stat == "damage":
                values.append(spec.damage)
            elif stat == "defense":
                values.append(spec.defense)
        if values:
            found.append(values)
    return found


def ordered(groups: list[list[float]]) -> bool:
    """Tell whether the groups never get worse.

    The worst of each group is at least the worst before, and the best at
    least the best before.

    Returns:
        bool: True if the groups never get worse.

    """
    worst = [min(values) for values in groups]
    best = [max(values) for values in groups]
    return worst == sorted(worst) and best == sorted(best)


@pytest.mark.parametrize("kind", ["pickaxe", "axe", "shovel", "lopper"])
def test_tools_get_stronger_with_the_material(
    content: Content, kind: str
) -> None:
    """Each group of metals breaks at least as hard as the one before."""
    assert ordered(tier_stat(content, kind, "power")), kind


@pytest.mark.parametrize("kind", ["pickaxe", "axe", "shovel", "lopper"])
def test_every_metal_tool_is_quicker_than_stone(
    content: Content, kind: str
) -> None:
    """Quick and slow metals differ by their traits, but all beat stone."""
    groups = tier_stat(content, kind, "speed")
    stone = groups[1][0]
    assert all(speed >= stone for group in groups[2:] for speed in group), kind


@pytest.mark.parametrize("stat", ["damage", "dps"])
def test_swords_of_metal_beat_wood_and_stone(
    content: Content, stat: str
) -> None:
    """Every metal sword beats the stone one.

    In damage per blow the best of each group never falls behind the group
    before. (Tin's quick swing wins it a little more damage a second than
    iron's, by its trait.)
    """
    groups = tier_stat(content, "sword", stat)
    stone = groups[1][0]
    assert all(value >= stone for group in groups[2:] for value in group)
    best = [max(group) for group in groups]
    if stat == "damage":
        assert best == sorted(best), stat


@pytest.mark.parametrize("piece", PIECES)
def test_armor_defends_more_with_the_material(
    content: Content, piece: str
) -> None:
    """Each piece never defends less than the one before it in the ladder."""
    assert ordered(tier_stat(content, piece, "defense")), piece


def test_gear_of_one_material_wears_out_alike(content: Content) -> None:
    """Every tool of a material lasts as long as its pickaxe."""
    for group in GROUPS:
        for metal in group:
            lasts = {
                item.spec.uses
                for item in content.items
                if item.spec.tier == metal and item.spec.uses is not None
            }
            assert len(lasts) <= 1, (metal, lasts)


def test_the_gear_of_metals_outlasts_wood_but_for_the_fragile_ones(
    content: Content,
) -> None:
    """Wood lasts least; gold's quickness costs it its life (a trait)."""
    wooden = content.items["wooden_pickaxe"].spec.uses
    assert wooden is not None
    for metal in METALS:
        uses = content.items[f"{metal}_pickaxe"].spec.uses
        assert uses is not None
        assert uses >= wooden, metal


def test_cooking_makes_food_better(content: Content) -> None:
    """Cooked, baked and fried food feeds more than what it was made of."""
    for smelt in content.smelting.values():
        food = content.items[smelt.result.item].spec.food
        if food:
            assert food > content.items[smelt.input].spec.food, smelt.input


def test_a_dish_feeds_more_than_its_ingredients(content: Content) -> None:
    """Food made at the pot or bench beats each ingredient alone."""
    for recipe in content.recipes:
        spec = content.items[recipe.result.item].spec
        if not spec.food:
            continue
        for choices in amounts_of(recipe):
            for name in choices:
                assert spec.food > content.items[name].spec.food, recipe


def test_no_food_fills_more_than_the_hunger_bar(content: Content) -> None:
    """A single bite stays within the bar."""
    for item in content.items:
        assert item.spec.food <= MAX_HUNGER, item.name


def test_fuel_is_sane(content: Content) -> None:
    """Fuel burns for a while, and no more than a bucket of lava."""
    for item in content.items:
        fuel = item.spec.fuel
        assert 0 <= fuel <= MAX_FUEL, item.name
    for log in (
        "oak_log",
        "birch_log",
        "pine_log",
        "jungle_log",
        "acacia_log",
    ):
        fuel = content.items[log].spec.fuel
        assert fuel > content.items["stick"].spec.fuel
        assert fuel > content.items["oak_planks"].spec.fuel
    assert (
        content.items["charcoal"].spec.fuel
        > content.items["oak_log"].spec.fuel
    )
    for smelt in content.smelting.values():
        if smelt.result.item == "charcoal":
            assert smelt.seconds < content.items["charcoal"].spec.fuel


def test_every_material_of_wood_burns(content: Content) -> None:
    """Planks, logs and saplings of every tree are fuel together."""
    for tree in ("oak", "birch", "pine", "jungle", "acacia"):
        for part in ("log", "planks", "sapling"):
            assert content.items[f"{tree}_{part}"].spec.fuel > 0, (tree, part)


def test_stack_sizes_follow_what_the_item_is(content: Content) -> None:
    """Gear is single; every size is one of the usual ones."""
    for item in content.items:
        spec = item.spec
        assert spec.max_stack in STACKS, item.name
        if spec.uses or spec.armor or spec.tool_power:
            assert spec.max_stack == 1, item.name
        if spec.places and not spec.becomes:
            assert spec.max_stack >= 16, item.name  # ruff: ignore[magic-value-comparison]


USES = (
    "places",
    "places_wall",
    "food",
    "effect",
    "fuel",
    "tool_power",
    "armor",
    "damage",
    "ammo",
    "scoops",
    "scoops_into",
    "milks",
    "tills",
    "shears",
    "feeds",
    "tames",
    "summons",
    "fishes",
    "fertilizes",
    "hook_range",
    "becomes",
)
"""What an item's data may say that it does by itself."""


def has_a_use(item: ItemDef) -> bool:
    """Tell whether an item does something when used or worn.

    Returns:
        bool: True if any of `USES` is set.

    """
    return any(getattr(item.spec, field) for field in USES)


def test_items_without_a_use_are_the_missile_pictures(
    content: Content,
) -> None:
    """Everything is a material, food, gear, a block, fuel or a trinket."""
    used = set(content.materials)
    ammo = {item.spec.ammo for item in content.items if item.spec.ammo}
    lures = {k.lure for k in KINDS.values() if k.lure} | {
        k.breed_item for k in KINDS.values() if k.breed_item
    }
    useless = [
        item.name
        for item in content.items
        if item.name not in used | ammo | lures and not has_a_use(item)
    ]
    assert set(useless) == set(MISSILES)
