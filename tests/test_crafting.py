# Copyright (c) 2026 Schunche
"""Crafting with the real recipes."""

from typing import TYPE_CHECKING

import pytest

from sch5n.game.content import AIR
from sch5n.game.crafting import craft, craft_all, crafted
from sch5n.game.inventory import CRAFTING_SIDE, Inventory, ItemStack
from sch5n.game.mining import can_place
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.world.io import tilemap_to_json
from sch5n.world.save import inventory_from_json, inventory_to_json
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content

PLANKS = 4
UNMOVED = 3
"""Items left in the grid when the inventory fills up."""
CRAFTING_SIZE = CRAFTING_SIDE**2
BENCH = (3, 9)
"""Next to where players spawn."""


def every_station(content: Content) -> frozenset[str]:
    """Name every crafting station, as if all were in reach.

    Returns:
        frozenset[str]: The station names of the blocks.

    """
    return frozenset(
        block.spec.station
        for block in content.blocks
        if block.spec.station is not None
    )


@pytest.fixture
def inventory(content: Content) -> Inventory:
    """Make an empty inventory with every station in reach.

    Returns:
        Inventory: The inventory.

    """
    stocked = Inventory(content.game.inventory.size)
    stocked.stations = every_station(content)
    return stocked


@pytest.mark.parametrize("slot", range(CRAFTING_SIZE))
def test_a_log_anywhere_makes_planks(
    content: Content, inventory: Inventory, slot: int
) -> None:
    """One oak log in any slot makes four planks, using one log."""
    inventory.crafting[slot] = ItemStack(content.items["oak_log"], 2)
    result = crafted(inventory, content)
    assert result is not None
    assert (result.item.name, result.amount) == ("oak_planks", PLANKS)

    assert craft(inventory, content)
    assert craft(inventory, content)
    assert inventory.cursor is not None
    assert inventory.cursor.amount == 2 * PLANKS
    assert inventory.crafting[slot] is None
    assert not craft(inventory, content)


@pytest.mark.parametrize("wood", ["oak", "birch", "pine", "acacia"])
def test_each_log_makes_its_own_planks(
    content: Content, inventory: Inventory, wood: str
) -> None:
    """Birch logs give birch planks, and any planks make a bench."""
    inventory.crafting[0] = ItemStack(content.items[f"{wood}_log"], 1)
    result = crafted(inventory, content)
    assert result is not None
    assert result.item.name == f"{wood}_planks"
    inventory.crafting[0] = None
    inventory.resize_crafting(2)
    for slot in range(4):
        inventory.crafting[slot] = ItemStack(
            content.items[f"{wood}_planks"], 1
        )
    result = crafted(inventory, content)
    assert result is not None
    assert result.item.name == "crafting_bench"


@pytest.mark.parametrize(
    "grid", [[], ["dirt_block"], ["oak_log", "oak_log"], ["oak_log", "leaf"]]
)
def test_other_grids_make_nothing(
    content: Content, inventory: Inventory, grid: list[str]
) -> None:
    """Every filled slot must belong to the recipe."""
    inventory.stations = frozenset()
    for slot, item in enumerate(grid):
        inventory.crafting[slot] = ItemStack(content.items[item])
    assert crafted(inventory, content) is None
    assert not craft(inventory, content)


@pytest.mark.parametrize(
    ("item", "amount"), [("dirt_block", 1), ("oak_planks", 1021)]
)
def test_a_cursor_without_room_stops_crafting(
    content: Content, inventory: Inventory, item: str, amount: int
) -> None:
    """Nothing is used up if the result cannot go onto the cursor."""
    inventory.crafting[0] = ItemStack(content.items["oak_log"])
    inventory.cursor = ItemStack(content.items[item], amount)
    assert not craft(inventory, content)
    assert inventory.crafting[0] is not None
    assert inventory.cursor.amount == amount


def test_closing_returns_the_grid(content: Content) -> None:
    """Items left in the grid go back into the inventory."""
    game = Game(content, flat_world(content), GameSetup(seed=1))
    game.inventory.crafting[3] = ItemStack(content.items["oak_log"], 5)
    game.return_cursor_stack(game.player)
    assert game.inventory.crafting == [None] * CRAFTING_SIZE
    assert any(s and s.item.name == "oak_log" for s in game.inventory)


def test_the_grid_is_saved(content: Content, inventory: Inventory) -> None:
    """A saved world keeps what was in the grid."""
    inventory.crafting[2] = ItemStack(content.items["oak_log"], 5)
    loaded = inventory_from_json(
        inventory_to_json(inventory), content.items, len(inventory)
    )
    assert loaded.crafting == inventory.crafting


def fill(inventory: Inventory, content: Content, *rows: str) -> None:
    """Lay out a grid, one row per string.

    L leaf, P planks, S stick, C cobblestone, B stone block, M cloth,
    F flint, A feather, T string.
    """
    names = {
        "L": "leaf",
        "P": "oak_planks",
        "S": "stick",
        "C": "cobblestone",
        "B": "stone_block",
        "M": "cloth",
        "T": "string",
        "F": "flint",
        "A": "feather",
    }
    inventory.stations = every_station(content)
    inventory.resize_crafting(len(rows))
    for index, symbol in enumerate("".join(rows)):
        inventory.crafting[index] = (
            ItemStack(content.items[names[symbol]]) if symbol != " " else None
        )


@pytest.mark.parametrize(
    ("rows", "made"),
    [
        (("SS", "SS"), None),  # Sticks do not make planks.
        (("CCC", " S ", " S "), ("stone_pickaxe", 1)),
        (("BBB", " S ", " S "), ("stone_pickaxe", 1)),
        (("CBC", " S ", " S "), ("stone_pickaxe", 1)),
        (("CPC", " S ", " S "), None),
        (("CC ", " S ", " S "), ("stone_hoe", 1)),
        (("CC ", "   ", " S "), None),
        (("LL", "LL"), None),
        (("PP", "PP"), ("crafting_bench", 1)),
        (("P ", "P "), ("stick", 4)),
        ((" P", " P"), ("stick", 4)),
        (("   ", "  P", "  P"), ("stick", 4)),
        (("PP", "  "), None),
        (("   ", " PP", " PP"), ("crafting_bench", 1)),
        (("PPP", " S ", " S "), ("wooden_pickaxe", 1)),
        (("PP", "P "), None),
        (("SS", "  "), None),
        (("PPP", "S  ", "S  "), None),
        (("PPP", " S ", "S  "), None),
        (("PP ", "PS ", " S "), ("wooden_axe", 1)),
        (("PP ", "SP ", "S  "), ("wooden_axe", 1)),  # mirrored
        (("FSA", "   ", "   "), ("arrow", 3)),
        (("ASF", "   ", "   "), ("arrow", 3)),
        (("F  ", "S  ", "A  "), ("arrow", 3)),
        (("  A", "  S", "  F"), ("arrow", 3)),
        (("F  ", " S ", "  A"), ("arrow", 3)),
        (("  F", " S ", "A  "), ("arrow", 3)),
        (("A  ", " S ", "  F"), ("arrow", 3)),
        (("  A", " S ", "F  "), ("arrow", 3)),
        (("SFA", "   ", "   "), None),
        ((" ST", "S T", " ST"), ("bow", 1)),
        (("TS ", "T S", "TS "), ("bow", 1)),  # mirrored
        (("PP ", "S  ", "S  "), ("wooden_hoe", 1)),  # mirrored
        ((" PP", " S ", " S "), ("wooden_hoe", 1)),
        (("P  ", "S  ", "S  "), ("wooden_shovel", 1)),
        (("CC ", "CS ", " S "), ("stone_axe", 1)),
        (("BC ", "CS ", " S "), ("stone_axe", 1)),
        (("C  ", "S  ", "S  "), ("stone_shovel", 1)),
        (("C  ", "S  ", "P  "), None),
        (("PPP", " SL", " S "), None),
    ],
)
def test_shaped_recipes(
    content: Content,
    inventory: Inventory,
    rows: tuple[str, ...],
    made: tuple[str, int] | None,
) -> None:
    """Shapes match anywhere in the grid, and only exactly."""
    fill(inventory, content, *rows)
    result = crafted(inventory, content)
    assert (result and (result.item.name, result.amount)) == made


def test_the_wooden_pickaxe_is_the_weakest(content: Content) -> None:
    """Wood is weaker and slower than stone, and stone than copper."""
    kinds = ("wooden", "stone", "copper")
    specs = [content.items[f"{kind}_pickaxe"].spec for kind in kinds]
    powers = [spec.tool_power["pickaxe"] for spec in specs]
    times = [spec.use_time for spec in specs]
    assert powers == sorted(set(powers))
    assert times == sorted(set(times), reverse=True)


@pytest.mark.parametrize("tool", ["axe", "shovel"])
def test_wooden_and_stone_tools_are_weaker_than_copper(
    content: Content, tool: str
) -> None:
    """Every kind of tool gets stronger and quicker with better material."""
    kinds = ("wooden", "stone", "copper")
    specs = [content.items[f"{kind}_{tool}"].spec for kind in kinds]
    powers = [spec.tool_power[tool] for spec in specs]
    times = [spec.use_time for spec in specs]
    assert powers == sorted(set(powers))
    assert times == sorted(set(times), reverse=True)


def at_bench(content: Content) -> Game:
    """Start a game beside a crafting bench.

    Returns:
        Game: The game, after one tick.

    """
    tilemap = flat_world(content)
    tilemap.set(*BENCH, content.blocks.id_of("crafting_bench"))
    game = Game(content, tilemap, GameSetup(seed=1, spawn=(0, 0)))
    game.tick(TickInput())
    return game


def test_a_bench_in_reach_enlarges_the_grid(content: Content) -> None:
    """The grid is 3x3 near a bench and 2x2 away from it."""
    game = at_bench(content)
    assert game.inventory.crafting_side == CRAFTING_SIDE + 1
    game.player.body.x += 20 * content.game.tile_size
    game.tick(TickInput())
    assert game.inventory.crafting_side == CRAFTING_SIDE


@pytest.mark.parametrize("full", [False, True])
def test_leaving_the_bench_keeps_only_the_small_grid(
    content: Content, *, full: bool
) -> None:
    """Items outside the 2x2 corner are stowed, or dropped if it is full."""
    game = at_bench(content)
    inventory = game.inventory
    if full:
        dirt = content.items["dirt_block"]
        inventory.slots = [
            ItemStack(dirt, dirt.spec.max_stack) for _ in inventory
        ]
    stick, leaf = content.items["stick"], content.items["leaf"]
    inventory.crafting[4] = ItemStack(leaf, 2)  # Middle: stays.
    inventory.crafting[8] = ItemStack(stick, 3)  # Corner: does not.
    game.tilemap.set(*BENCH, AIR)
    game.tick(TickInput())
    assert [s and s.item.name for s in inventory.crafting] == [
        None,
        None,
        None,
        "leaf",
    ]
    stowed = [s for s in inventory if s and s.item is stick]
    dropped = [f.stack for f in game.floating_items if f.stack.item is stick]
    assert [s.amount for s in (dropped if full else stowed)] == [3]
    assert not (stowed if full else dropped)


def test_a_large_grid_is_saved(content: Content, inventory: Inventory) -> None:
    """All nine slots come back."""
    fill(inventory, content, "PPP", " S ", " S ")
    loaded = inventory_from_json(
        inventory_to_json(inventory), content.items, len(inventory)
    )
    assert loaded.crafting == inventory.crafting


def test_placed_benches_pick_a_random_look(content: Content) -> None:
    """Each placed bench gets one of its textures, and keeps it saved."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    bench = content.blocks.by_name("crafting_bench")
    game.inventory.slots[4] = ItemStack(content.items["crafting_bench"], 20)
    game.inventory.select(4)
    seen = set()
    for _ in range(20):
        for _ in range(40):
            game.tick(TickInput(place=True, target=(3, 9)))
        assert game.tilemap.get(3, 9) == bench.id
        variant = game.tilemap.get_variant(3, 9)
        saved = tilemap_to_json(game.tilemap)["3;9"]
        assert saved["variant"] == variant
        seen.add(variant)
        game.tilemap.set(3, 9, AIR)
    assert seen == set(range(len(bench.spec.textures)))


def test_players_walk_through_a_bench(content: Content) -> None:
    """A bench does not block movement, but can still be built against."""
    game = at_bench(content)
    assert not game.tilemap.is_solid(*BENCH)
    assert can_place(game.tilemap, BENCH[0], BENCH[1] - 1)
    far_side = (BENCH[0] + 2) * content.game.tile_size
    for _ in range(300):
        game.tick(TickInput(move_x=1))
    assert game.player.body.x > far_side


@pytest.mark.parametrize(
    ("offered", "shares", "left"),
    [
        ((10, False), [3, 3, 3], 1),
        ((2, False), [1, 1, None], 0),
        ((10, True), [1, 1, 1], 7),
    ],
)
def test_spreading_a_stack(
    content: Content,
    inventory: Inventory,
    offered: tuple[int, bool],
    shares: list[int | None],
    left: int,
) -> None:
    """Slots share the cursor stack; other items are skipped."""
    amount, single = offered
    inventory.slots[0] = ItemStack(content.items["leaf"])
    inventory.cursor = ItemStack(content.items["stick"], amount)
    grid = len(inventory)
    inventory.spread([0, 1, 1, grid, 2, 999], single=single)
    got = [inventory[1], inventory.crafting[0], inventory[2]]
    assert [s and s.amount for s in got] == shares
    assert (inventory.cursor.amount if inventory.cursor else 0) == left
    first = inventory[0]
    assert first is not None
    assert first.item.name == "leaf"


def test_gathering_stops_at_a_full_stack(
    content: Content, inventory: Inventory
) -> None:
    """Matching stacks move into the slot until it is full."""
    stick = content.items["stick"]
    full = stick.spec.max_stack
    inventory.slots[3] = ItemStack(stick, full - 4)
    inventory.slots[7] = ItemStack(stick, 10)
    inventory.cursor = ItemStack(stick, 1)
    inventory.gather(5)
    fifth = inventory[5]
    assert fifth is not None
    assert fifth.amount == full
    assert sum(s.amount for s in inventory if s) == full + 7
    assert inventory.cursor is None


def test_gathering_also_takes_from_the_crafting_grid(
    content: Content, inventory: Inventory
) -> None:
    """A double click pulls matching items out of the grid too."""
    stick = content.items["stick"]
    inventory.slots[2] = ItemStack(stick, 3)
    inventory.crafting[1] = ItemStack(stick, 2)
    inventory.crafting[3] = ItemStack(content.items["leaf"], 2)
    inventory.gather(2)
    gathered = inventory[2]
    assert gathered is not None
    assert gathered.amount == 3 + 2
    assert inventory.crafting[1] is None
    assert inventory.crafting[3] is not None


def test_crafting_all_stops_when_full(
    content: Content, inventory: Inventory
) -> None:
    """Only whole results that fit are made; nothing is lost."""
    dirt = content.items["dirt_block"]
    inventory.slots = [ItemStack(dirt, dirt.spec.max_stack) for _ in inventory]
    planks = content.items["oak_planks"]
    inventory.slots[0] = ItemStack(planks, planks.spec.max_stack - 9)
    inventory.crafting[0] = ItemStack(content.items["oak_log"], 5)
    craft_all(inventory, content)
    assert inventory.crafting[0] is not None
    assert inventory.crafting[0].amount == UNMOVED
    first = inventory[0]
    assert first is not None
    assert first.amount == planks.spec.max_stack - 1


def test_stowing_keeps_what_does_not_fit(
    content: Content, inventory: Inventory
) -> None:
    """A grid stack moves out only as far as there is room."""
    stick = content.items["stick"]
    full = stick.spec.max_stack
    inventory.slots = [ItemStack(stick, full) for _ in inventory]
    inventory.slots[0] = ItemStack(stick, full - 2)
    inventory.crafting[2] = ItemStack(stick, 5)
    inventory.stow_crafting(2)
    assert inventory.crafting[2] is not None
    assert inventory.crafting[2].amount == UNMOVED


ORES = (
    "copper",
    "tin",
    "iron",
    "lead",
    "silver",
    "tungsten",
    "gold",
    "platinum",
)


@pytest.mark.parametrize("ore", ORES)
def test_ores_need_a_pickaxe_and_drop_ore(content: Content, ore: str) -> None:
    """Ore blocks are dug with a pickaxe and give their raw ore."""
    block = content.blocks.by_name(ore)
    assert block.spec.tool == "pickaxe"
    assert block.spec.drop == f"{ore}_ore"
    assert f"{ore}_ore" in content.items
    assert block.durability > content.blocks.by_name("stone").durability


@pytest.mark.parametrize("metal", ["copper", "iron"])
def test_metal_tools_are_made_from_ingots(
    content: Content, inventory: Inventory, metal: str
) -> None:
    """A furnace turns ore into an ingot; ingots make the four tools."""
    names = {"O": f"{metal}_ore", "I": f"{metal}_ingot", "S": "stick"}

    def lay(*rows: str) -> str | None:
        inventory.resize_crafting(len(rows))
        for index, symbol in enumerate("".join(rows)):
            inventory.crafting[index] = (
                ItemStack(content.items[names[symbol]])
                if symbol != " "
                else None
            )
        result = crafted(inventory, content)
        return None if result is None else result.item.name

    assert lay("OS ", "S  ", "   ") is None  # Ore is smelted in a furnace.
    assert content.smelting[f"{metal}_ore"].result.item == f"{metal}_ingot"
    assert lay("III", " S ", " S ") == f"{metal}_pickaxe"
    assert lay("II ", "IS ", " S ") == f"{metal}_axe"
    assert lay("I  ", "S  ", "S  ") == f"{metal}_shovel"
    assert lay("I I", " S ", "S S") == f"{metal}_lopper"
    assert lay("III", " S ", "   ") is None


def test_a_furnace_in_reach_allows_smelting(content: Content) -> None:
    """The server tells the inventory which stations are near."""
    tilemap = flat_world(content)
    game = Game(content, tilemap, GameSetup(seed=1, spawn=(0, 0)))
    game.tick(TickInput())
    assert game.inventory.stations == frozenset()
    x, y = int(game.player.body.center[0] // 32), 9
    tilemap.set(x + 1, y, content.blocks.id_of("furnace"))
    game.tick(TickInput())
    assert game.inventory.stations == {"furnace"}
    assert game.inventory.crafting_side == CRAFTING_SIDE
    game.player.body.x += 20 * content.game.tile_size
    game.tick(TickInput())
    assert game.inventory.stations == frozenset()


def test_the_furnace_is_made_from_cobblestone(
    content: Content, inventory: Inventory
) -> None:
    """A ring of eight cobblestones makes a furnace."""
    fill(inventory, content, "CCC", "C C", "CCC")
    result = crafted(inventory, content)
    assert result is not None
    assert result.item.name == "furnace"


def test_torches_are_made_from_sticks(
    content: Content, inventory: Inventory
) -> None:
    """A stick with slime goo makes torches; with a leaf it makes none."""
    names = {"S": "stick", "L": "leaf", "G": "slime_ball"}
    for second, amount in (("L", None), ("G", 4)):
        inventory.resize_crafting(2)
        for index, symbol in enumerate(("S", second, " ", " ")):
            inventory.crafting[index] = (
                ItemStack(content.items[names[symbol]])
                if symbol != " "
                else None
            )
        result = crafted(inventory, content)
        if amount is None:
            assert result is None
            continue
        assert result is not None
        assert (result.item.name, result.amount) == ("torch", amount)
    assert content.blocks.by_name("torch").spec.light > 0


def test_every_ore_can_be_smelted_into_tools_and_armor(
    content: Content,
) -> None:
    """Whichever ore a world has, it leads to an ingot, tools and armor."""
    from sch5n.world.generator import ORE_PAIRS  # ruff: ignore[import-outside-top-level]

    results = {r.result.item for r in content.recipes}
    for pair in ORE_PAIRS:
        for metal in pair:
            assert f"{metal}_ore" in content.items
            assert content.smelting[f"{metal}_ore"].result.item == (
                f"{metal}_ingot"
            )
            for made in ("helmet", "chestplate", "leggings", "boots"):
                assert f"{metal}_{made}" in results, (metal, made)
            if metal in {"copper", "iron"}:
                continue
            for tool in ("pickaxe", "axe", "shovel"):
                assert f"{metal}_{tool}" in results, (metal, tool)


def test_deeper_ores_make_better_pickaxes(content: Content) -> None:
    """Pickaxe power grows from the shallow pair of ores to the deepest."""
    from sch5n.world.generator import ORE_PAIRS  # ruff: ignore[import-outside-top-level]

    def power(metal: str) -> int:
        return content.items[f"{metal}_pickaxe"].spec.tool_power["pickaxe"]

    best = [max(power(m) for m in pair) for pair in ORE_PAIRS]
    assert best == sorted(best)
    assert len(set(best)) == len(best)


def test_ores_come_in_tiers_of_pickaxe_power(content: Content) -> None:
    """Each tier of ore needs the pickaxe of the tier before it."""
    from sch5n.game.mining import tool_power  # ruff: ignore[import-outside-top-level]

    def best(ore: str, pick: str) -> int:
        return tool_power(content.items[pick], content.blocks.by_name(ore))

    assert best("copper", "wooden_pickaxe") > 0
    assert best("iron", "wooden_pickaxe") == 0
    assert best("iron", "stone_pickaxe") > 0
    assert best("silver", "stone_pickaxe") == 0
    assert best("silver", "lead_pickaxe") > 0
    assert best("gold", "iron_pickaxe") == 0
    assert best("gold", "tungsten_pickaxe") > 0
    # A world has silver or tungsten, never both, so silver must reach the
    # platinum that may lie beside it; the iron pick may not.
    assert best("platinum", "iron_pickaxe") == 0
    assert best("platinum", "silver_pickaxe") > 0
    assert best("platinum", "gold_pickaxe") > 0
    assert best("dirt", "wooden_pickaxe") > 0


def test_stone_blocks_make_bricks_and_cobblestone_smelts_to_stone(
    content: Content, inventory: Inventory
) -> None:
    """Four stone blocks in a square give four bricks you can place."""
    for slot in range(CRAFTING_SIZE):
        inventory.crafting[slot] = ItemStack(content.items["stone_block"])
    result = crafted(inventory, content)
    assert result is not None
    assert (result.item.name, result.amount) == ("stone_bricks", PLANKS)
    assert content.items["stone_bricks"].spec.places == "stone_bricks"
    assert content.blocks.by_name("stone_bricks").spec.drop == "stone_bricks"
    assert content.smelting["cobblestone"].result.item == "stone_block"


def test_sand_blocks_press_into_sandstone_that_stays_put(
    content: Content, inventory: Inventory
) -> None:
    """Four sand blocks make four sandstone, which does not fall."""
    for slot in range(CRAFTING_SIZE):
        inventory.crafting[slot] = ItemStack(content.items["sand_block"])
    result = crafted(inventory, content)
    assert result is not None
    assert (result.item.name, result.amount) == ("sandstone", PLANKS)
    assert not content.blocks.by_name("sandstone").spec.falls


def test_hay_bale_unpacks_into_wheat_and_drops_itself(
    content: Content, inventory: Inventory
) -> None:
    """A hay bale breaks into itself and crafts back into nine wheat."""
    assert content.blocks.by_name("hay_bale").spec.drop == "hay_bale"
    inventory.crafting[0] = ItemStack(content.items["hay_bale"])
    result = crafted(inventory, content)
    assert result is not None
    assert (result.item.name, result.amount) == ("wheat", 9)


def test_cloth_packs_into_blocks_and_back(
    content: Content, inventory: Inventory
) -> None:
    """Four cloth make two cloth blocks; one block gives two cloth back."""
    fill(inventory, content, "MM", "MM")
    result = crafted(inventory, content)
    assert result is not None
    assert (result.item.name, result.amount) == ("cloth_block", 2)
    inventory.crafting[:] = [None] * len(inventory.crafting)
    inventory.crafting[0] = ItemStack(content.items["cloth_block"])
    result = crafted(inventory, content)
    assert result is not None
    assert (result.item.name, result.amount) == ("cloth", 2)


def test_wheat_egg_and_carrot_bake_a_cake(
    content: Content, inventory: Inventory
) -> None:
    """A carrot cake feeds more than any of what goes into it."""
    for slot, name in enumerate(("wheat", "wheat", "egg", "carrot")):
        inventory.crafting[slot] = ItemStack(content.items[name])
    result = crafted(inventory, content)
    assert result is not None
    assert result.item.name == "carrot_cake"
    assert result.item.spec.food > content.items["fried_egg"].spec.food


def test_snowballs_pack_back_into_a_snow_block(
    content: Content, inventory: Inventory
) -> None:
    """Four snowballs make a snow block, the reverse of breaking one up."""
    for slot in range(CRAFTING_SIZE):
        inventory.crafting[slot] = ItemStack(content.items["snowball"])
    result = crafted(inventory, content)
    assert result is not None
    assert (result.item.name, result.amount) == ("snow_block", 1)


def test_a_fishing_rod_is_sticks_and_string(
    content: Content, inventory: Inventory
) -> None:
    """The line is string, and the rod can lean either way."""
    for rows in (("  S", " ST", "S T"), ("S  ", "TS ", "T S")):
        fill(inventory, content, *rows)
        result = crafted(inventory, content)
        assert result is not None
        assert result.item.name == "fishing_rod"


def test_bones_pack_into_a_block_and_back(
    content: Content, inventory: Inventory
) -> None:
    """Four bones make a bone block; a block breaks into four bones."""
    for slot in range(CRAFTING_SIZE):
        inventory.crafting[slot] = ItemStack(content.items["bone"])
    result = crafted(inventory, content)
    assert result is not None
    assert (result.item.name, result.amount) == ("bone_block", 1)
    inventory.crafting[:] = [None] * len(inventory.crafting)
    inventory.crafting[0] = ItemStack(content.items["bone_block"])
    result = crafted(inventory, content)
    assert result is not None
    assert (result.item.name, result.amount) == ("bone", PLANKS)


def test_six_planks_make_two_trapdoors(
    content: Content, inventory: Inventory
) -> None:
    """A row of three above a row of three is a pair of trapdoors."""
    fill(inventory, content, "PPP", "PPP", "   ")
    result = crafted(inventory, content)
    assert result is not None
    assert (result.item.name, result.amount) == ("trapdoor", 2)


def test_carrots_and_eggs_cook_into_better_food(content: Content) -> None:
    """Furnace and fire recipes exist for carrots and eggs and feed more."""
    assert content.smelting["carrot"].result.item == "baked_carrot"
    assert content.smelting["egg"].result.item == "fried_egg"
    for raw, done in (("carrot", "baked_carrot"), ("egg", "fried_egg")):
        assert content.items[done].spec.food > (
            content.items[raw].spec.food or 0
        )


def test_five_strings_in_an_x_make_two_cobwebs(
    content: Content, inventory: Inventory
) -> None:
    """The corners and the middle of the grid, all string."""
    fill(inventory, content, "T T", " T ", "T T")
    result = crafted(inventory, content)
    assert result is not None
    assert (result.item.name, result.amount) == ("cobweb", 2)


def test_planks_and_sticks_make_fences(
    content: Content, inventory: Inventory
) -> None:
    """Two rows of plank, stick, plank make three fence pieces."""
    fill(inventory, content, "PSP", "PSP", "   ")
    result = crafted(inventory, content)
    assert result is not None
    assert (result.item.name, result.amount) == ("fence", 3)
    assert content.blocks.by_name("fence").spec.solid


def test_stew_can_use_a_potato(content: Content, inventory: Inventory) -> None:
    """Mushroom, cooked meat and a potato make stew."""
    for slot, name in enumerate(("mushroom", "cooked_meat", "potato")):
        inventory.crafting[slot] = ItemStack(content.items[name])
    result = crafted(inventory, content)
    assert result is not None
    assert result.item.name == "stew"


def test_stone_makes_walls(content: Content, inventory: Inventory) -> None:
    """Two rows of three stone blocks make six wall pieces."""
    fill(inventory, content, "CCC", "CCC", "   ")
    result = crafted(inventory, content)
    assert result is not None
    assert (result.item.name, result.amount) == ("stone_wall", 6)


def test_mud_bakes_into_terracotta_and_presses_into_bricks(
    content: Content, inventory: Inventory
) -> None:
    """Mud smelts to terracotta; four mud make four mud bricks."""
    assert content.smelting["mud_block"].result.item == "terracotta"
    for slot in range(CRAFTING_SIZE):
        inventory.crafting[slot] = ItemStack(content.items["mud_block"])
    result = crafted(inventory, content)
    assert result is not None
    assert (result.item.name, result.amount) == ("mud_bricks", PLANKS)


def test_red_sand_presses_into_red_sandstone(
    content: Content, inventory: Inventory
) -> None:
    """Four red sand blocks make four red sandstone, which does not fall."""
    for slot in range(CRAFTING_SIZE):
        inventory.crafting[slot] = ItemStack(content.items["red_sand_block"])
    result = crafted(inventory, content)
    assert result is not None
    assert (result.item.name, result.amount) == ("red_sandstone", PLANKS)
    assert not content.blocks.by_name("red_sandstone").spec.falls


@pytest.mark.parametrize(
    ("flower", "dye"),
    [
        ("poppy", "red"),
        ("dandelion", "yellow"),
        ("bluebell", "blue"),
        ("daisy", "white"),
    ],
)
def test_flowers_dye_cloth_blocks(
    content: Content, inventory: Inventory, flower: str, dye: str
) -> None:
    """A flower makes dye, and dye colours a cloth block."""
    inventory.crafting[0] = ItemStack(content.items[flower])
    result = crafted(inventory, content)
    assert result is not None
    assert (result.item.name, result.amount) == (f"{dye}_dye", 2)
    inventory.crafting[:] = [None] * len(inventory.crafting)
    inventory.crafting[0] = ItemStack(content.items["cloth_block"])
    inventory.crafting[1] = ItemStack(content.items[f"{dye}_dye"])
    result = crafted(inventory, content)
    assert result is not None
    assert result.item.name == f"{dye}_cloth_block"


def test_two_worn_tools_join_into_a_mended_one(
    content: Content, inventory: Inventory
) -> None:
    """Two tools of one kind make one with their life plus a little more."""
    pick = content.items["iron_pickaxe"]
    uses = pick.spec.uses or 0
    inventory.crafting[0] = ItemStack(pick, 1, uses // 2)
    inventory.crafting[1] = ItemStack(pick, 1, uses // 2)
    result = crafted(inventory, content)
    assert result is not None
    assert result.item is pick
    left = uses - result.wear
    assert uses - uses // 2 < left <= uses  # more than either had, at most new
    # Two new tools make no new one; different tools do not join.
    inventory.crafting[0] = ItemStack(pick)
    inventory.crafting[1] = ItemStack(pick)
    assert crafted(inventory, content) is None
    inventory.crafting[1] = ItemStack(content.items["iron_axe"], 1, 5)
    assert crafted(inventory, content) is None
    # Crafting it uses both up and hands over the mended tool.
    inventory.crafting[0] = ItemStack(pick, 1, uses - 1)
    inventory.crafting[1] = ItemStack(pick, 1, uses - 1)
    assert craft(inventory, content)
    assert inventory.cursor is not None
    assert inventory.cursor.wear < uses - 1
    assert not any(inventory.crafting)


def test_two_chests_side_by_side_make_a_large_chest(
    content: Content, inventory: Inventory
) -> None:
    """Two chests in a row craft one chest with twice the room."""
    inventory.crafting[0] = ItemStack(content.items["chest"])
    inventory.crafting[1] = ItemStack(content.items["chest"])
    result = crafted(inventory, content)
    assert result is not None
    assert result.item.name == "large_chest"
    small = content.blocks.by_name("chest").spec.container or 0
    large = content.blocks.by_name("large_chest").spec.container or 0
    assert large == 2 * small


def test_sticks_around_planks_make_a_fence_gate(
    content: Content, inventory: Inventory
) -> None:
    """The fence's pattern with the planks in the middle is a gate."""
    fill(inventory, content, "SPS", "SPS", "   ")
    result = crafted(inventory, content)
    assert result is not None
    assert result.item.name == "fence_gate"
