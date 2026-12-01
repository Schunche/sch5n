# Copyright (c) 2026 Schunche
"""Grass: what it drops, tall grass planting, and dying under blocks."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.config import GameMode
from sch5n.game.content import AIR
from sch5n.game.inventory import ItemStack
from sch5n.game.mining import can_place
from sch5n.game.plants import RAIN_GROWTH, SMOTHER_SECONDS
from sch5n.game.session import SMASH_TICKS, Game, GameSetup, TickInput
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import BlockDef, Content

SEEDS = 40
EMPTY = 8
"""A hotbar slot with nothing in it."""
BREAKS = 40
SPOT = (1, 9)
"""A tile in reach above the ground of the flat world."""
SOILS = ("dirt_block", "mud_block")
BONE_MEAL_PER_BONE = 3
"""Bone meal one bone grinds into."""


def make(content: Content) -> Game:
    """Start a game on flat ground.

    Returns:
        Game: The game.

    """
    return Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))


def test_tall_grass_grows_on_dirt_and_grass_only(content: Content) -> None:
    """Plantable on dirt or grass, not stone; walk through."""
    game = make(content)
    plant = content.blocks.by_name("tall_grass")
    assert not plant.spec.solid
    tiles = game.tilemap
    tiles.set(5, 10, content.blocks.id_of("grass"))
    tiles.set(6, 10, content.blocks.id_of("dirt"))
    tiles.set(7, 10, content.blocks.id_of("stone"))
    assert can_place(tiles, 5, 9, plant)
    assert can_place(tiles, 6, 9, plant)
    assert not can_place(tiles, 7, 9, plant)


def grass_blocks(content: Content) -> list[BlockDef]:
    """Find the grass-type blocks: solid ones that spread over dirt.

    Returns:
        list[BlockDef]: Grass and jungle grass.

    """
    return [b for b in content.blocks if b.spec.spreads_onto and b.spec.solid]


def test_grass_blocks_drop_their_soil_and_no_plant(content: Content) -> None:
    """Every grass-type block gives dirt or mud, never a grass plant."""
    grasses = grass_blocks(content)
    assert {b.name for b in grasses} >= {"grass", "jungle_grass"}
    for block in grasses:
        assert block.spec.drop in SOILS
        assert not block.spec.extra_drops
    assert content.blocks.by_name("tall_grass").spec.drop == "tall_grass"
    assert content.blocks.by_name("fern").spec.drop == "fern"


def test_breaking_grass_in_play_drops_only_soil(content: Content) -> None:
    """Smashing many grass blocks never turns up a plant."""
    game = Game(
        content,
        flat_world(content),
        GameSetup(seed=1, spawn=(0, 0), mode=GameMode.CREATIVE),
    )
    game.inventory.select(EMPTY)
    dropped: set[str] = set()
    for block in grass_blocks(content):
        for _ in range(BREAKS):
            game.tilemap.set(*SPOT, block.id)
            for _ in range(SMASH_TICKS + 1):
                game.tick(TickInput(use=True, target=SPOT))
            assert game.tilemap.get(*SPOT) == AIR
            dropped |= {f.stack.item.name for f in game.floating_items}
            game.floating_items.clear()
    assert dropped == {"dirt_block"}


def test_grass_under_a_placed_block_turns_to_dirt(content: Content) -> None:
    """After a while, grass with something solid on top becomes dirt."""
    game = make(content)
    tiles = game.tilemap
    grass = content.blocks.id_of("grass")
    stone = content.blocks.id_of("stone")
    tiles.set(5, 10, grass)
    tiles.set(5, 9, stone)
    game.garden.plant(5, 9)
    assert (5, 10) in game.garden.smothering
    assert game.garden.smothering[5, 10] <= round(
        SMOTHER_SECONDS[1] * game.config.tick_rate
    )
    for _ in range(round(SMOTHER_SECONDS[1] * game.config.tick_rate) + 5):
        game.tick(TickInput())
    assert tiles.get(5, 10) == content.blocks.id_of("dirt")


def test_grass_survives_if_the_cover_is_removed(content: Content) -> None:
    """Taking the block away in time saves the grass; plants do not hurt."""
    game = make(content)
    tiles = game.tilemap
    grass = content.blocks.id_of("grass")
    tiles.set(5, 10, grass)
    tiles.set(5, 9, content.blocks.id_of("stone"))
    game.garden.plant(5, 9)
    tiles.set(5, 9, content.blocks.id_of("tall_grass"))
    for _ in range(round(SMOTHER_SECONDS[1] * game.config.tick_rate) + 5):
        game.tick(TickInput())
    assert tiles.get(5, 10) == grass
    assert ItemStack(content.items["tall_grass"]).amount == 1


def test_tall_grass_comes_in_variants(content: Content) -> None:
    """Generated meadows mix the tall grass variants."""
    from sch5n.world.generator import WorldSpec, generate  # ruff: ignore[import-outside-top-level]

    plant = content.blocks.id_of("tall_grass")
    assert len(content.blocks.by_name("tall_grass").spec.textures) > 1
    world = generate(
        content.blocks, WorldSpec(left=-150, right=150, bottom=160, home=0), 7
    )
    seen = {
        variant
        for _x, _y, block, variant in world.iter_tiles()
        if block == plant
    }
    assert len(seen) > 1


def test_wheat_grows_in_stages_and_is_harvested(content: Content) -> None:
    """Seeds on dirt ripen over several stages; ripe wheat gives grain."""
    game = make(content)
    tiles = game.tilemap
    tiles.set(3, 10, content.blocks.id_of("dirt"))
    game.inventory.slots[4] = ItemStack(content.items["wheat_seeds"], 3)
    game.inventory.select(4)
    for _ in range(40):
        game.tick(TickInput(place=True, target=(3, 9)))
    assert tiles.get(3, 9) == content.blocks.id_of("wheat_seedling")
    ripe = content.blocks.id_of("wheat_ripe")
    stages = {tiles.get(3, 9)}
    for _ in range(12000):
        game.tick(TickInput())
        stages.add(tiles.get(3, 9))
        if tiles.get(3, 9) == ripe:
            break
    assert ripe in stages
    assert len(stages) == 4  # ruff: ignore[magic-value-comparison]
    block = content.blocks.by_name("wheat_ripe")
    assert block.spec.drop == "wheat"
    assert content.items["bread"].spec.food > content.items["apple"].spec.food


def test_a_crop_keeps_its_picture_as_it_grows(content: Content) -> None:
    """The next stage of a crop shows the variant its seedling had."""
    game = make(content)
    tiles = game.tilemap
    tiles.set(3, 10, content.blocks.id_of("dirt"))
    seedling = content.blocks.id_of("wheat_seedling")
    tiles.set(3, 9, seedling, 2)
    game.garden.plant(3, 9)
    ripe = content.blocks.id_of("wheat_ripe")
    for _ in range(12000):
        game.tick(TickInput())
        if tiles.get(3, 9) == ripe:
            break
    assert tiles.get(3, 9) == ripe
    assert tiles.get_variant(3, 9) == 2  # ruff: ignore[magic-value-comparison]


def test_compost_brings_a_crop_on_at_once(content: Content) -> None:
    """Using compost on a growing crop skips its wait, and costs one."""
    game = make(content)
    tiles = game.tilemap
    tiles.set(3, 10, content.blocks.id_of("dirt"))
    game.inventory.slots[4] = ItemStack(content.items["wheat_seeds"], 1)
    game.inventory.select(4)
    for _ in range(40):
        game.tick(TickInput(place=True, target=(3, 9)))
    seedling = content.blocks.id_of("wheat_seedling")
    assert tiles.get(3, 9) == seedling
    game.inventory.slots[5] = ItemStack(content.items["compost"], 2)
    game.inventory.select(5)
    for _ in range(31):
        game.tick(TickInput())
    game.tick(TickInput(place=True, target=(3, 9)))
    game.tick(TickInput())
    assert tiles.get(3, 9) != seedling
    held = game.inventory.slots[5]
    assert held is not None
    assert held.amount < 2  # ruff: ignore[magic-value-comparison]


def test_rain_speeds_up_open_air_plants_only(content: Content) -> None:
    """Rain brings on a plant under open sky, not one under a roof."""
    game = make(content)
    tiles = game.tilemap
    seed = content.blocks.id_of("wheat_seedling")
    for x in (3, 8):
        tiles.set(x, 10, content.blocks.id_of("dirt"))
        tiles.set(x, 9, seed)
        game.garden.plant(x, 9)
    tiles.set(8, 7, content.blocks.id_of("stone"))
    start = 1000
    game.garden.waiting[3, 9] = game.garden.waiting[8, 9] = start
    for _ in range(10):
        game.garden.tick(lambda *_: None, raining=True)
    assert game.garden.waiting[3, 9] == start - 10 * RAIN_GROWTH
    assert game.garden.waiting[8, 9] == start - 10


def test_a_hoe_tills_soil_and_crops_grow_faster_on_it(
    content: Content,
) -> None:
    """A hoe makes farmland of dirt and grass; wheat there ripens sooner."""
    game = make(content)
    tiles = game.tilemap
    farmland = content.blocks.id_of("farmland")
    tiles.set(3, 10, content.blocks.id_of("dirt"))
    game.inventory.slots[4] = ItemStack(content.items["wooden_hoe"])
    game.inventory.select(4)
    for _ in range(40):
        game.tick(TickInput(place=True, target=(3, 10)))
    assert tiles.get(3, 10) == farmland
    stone = content.blocks.id_of("stone")
    tiles.set(5, 10, stone)
    for _ in range(40):
        game.tick(TickInput(place=True, target=(5, 10)))
    assert tiles.get(5, 10) == stone  # a hoe leaves rock alone
    seed = content.blocks.id_of("wheat_seedling")
    tiles.set(3, 9, seed)
    tiles.set(8, 10, content.blocks.id_of("dirt"))
    tiles.set(8, 9, seed)
    game.garden.plant(3, 9)
    game.garden.plant(8, 9)
    assert game.garden.waiting[3, 9] < game.garden.waiting[8, 9] * 0.75


def test_water_nearby_makes_farmland_better(content: Content) -> None:
    """Crops on farmland next to water grow faster than on dry farmland."""
    game = make(content)
    tiles = game.tilemap
    farmland = content.blocks.id_of("farmland")
    seed = content.blocks.id_of("wheat_seedling")
    for x in (3, 20):
        tiles.set(x, 10, farmland)
        tiles.set(x, 9, seed)
    tiles.set(5, 10, content.blocks.id_of("water"))
    start = [0.0, 0.0]
    for index, x in enumerate((3, 20)):
        total = 0.0
        for _ in range(60):
            game.garden.plant(x, 9)
            total += game.garden.waiting[x, 9]
        start[index] = total / 60
    assert start[0] < start[1] * 0.8


def test_carrots_grow_in_stages_and_feed_you(content: Content) -> None:
    """Carrot seeds ripen over four stages into food and more seeds."""
    game = make(content)
    tiles = game.tilemap
    tiles.set(3, 10, content.blocks.id_of("farmland"))
    game.inventory.slots[4] = ItemStack(content.items["carrot_seeds"], 3)
    game.inventory.select(4)
    for _ in range(40):
        game.tick(TickInput(place=True, target=(3, 9)))
    assert tiles.get(3, 9) == content.blocks.id_of("carrot_seedling")
    ripe = content.blocks.id_of("carrot_ripe")
    stages = {tiles.get(3, 9)}
    for _ in range(12000):
        game.tick(TickInput())
        stages.add(tiles.get(3, 9))
        if tiles.get(3, 9) == ripe:
            break
    assert len(stages) == 4  # ruff: ignore[magic-value-comparison]
    assert content.blocks.by_name("carrot_ripe").spec.drop == "carrot"
    assert content.items["carrot"].spec.food > 0


def test_potatoes_grow_from_a_potato_and_bake_better(content: Content) -> None:
    """A planted potato ripens in stages into more potatoes."""
    game = make(content)
    tiles = game.tilemap
    tiles.set(3, 10, content.blocks.id_of("farmland"))
    game.inventory.slots[4] = ItemStack(content.items["potato"], 3)
    game.inventory.select(4)
    for _ in range(40):
        game.tick(TickInput(place=True, target=(3, 9)))
    assert tiles.get(3, 9) == content.blocks.id_of("potato_seedling")
    ripe = content.blocks.id_of("potato_ripe")
    stages = {tiles.get(3, 9)}
    for _ in range(12000):
        game.tick(TickInput())
        stages.add(tiles.get(3, 9))
        if tiles.get(3, 9) == ripe:
            break
    assert len(stages) == 4  # ruff: ignore[magic-value-comparison]
    assert content.smelting["potato"].result.item == "baked_potato"
    baked = content.items["baked_potato"].spec.food
    assert baked > content.items["potato"].spec.food


def test_bone_meal_comes_from_bones_and_brings_a_crop_on(
    content: Content,
) -> None:
    """A skeleton's bone grinds into bone meal, which acts like compost."""
    from sch5n.game.mobs import KINDS  # ruff: ignore[import-outside-top-level]

    assert KINDS["skeleton"].extra_drop == "bone"
    assert any(
        r.result.item == "bone_meal" and r.result.amount == BONE_MEAL_PER_BONE
        for r in content.recipes
    )
    assert content.items["bone_meal"].spec.fertilizes
    game = make(content)
    tiles = game.tilemap
    tiles.set(3, 10, content.blocks.id_of("dirt"))
    tiles.set(3, 9, content.blocks.id_of("wheat_seedling"))
    game.garden.plant(3, 9)
    game.inventory.slots[4] = ItemStack(content.items["bone_meal"], 2)
    game.inventory.select(4)
    for _ in range(80):
        game.tick(TickInput(place=True, target=(3, 9)))
    assert tiles.get(3, 9) != content.blocks.id_of("wheat_seedling")


def test_fertilizer_makes_bare_grass_bloom(content: Content) -> None:
    """Bone meal on grass scatters plants, and is spent only if it did."""
    game = make(content)
    tiles = game.tilemap
    grass = content.blocks.id_of("grass")
    for x in range(1, 8):
        tiles.set(x, 10, grass)
    game.inventory.slots[4] = ItemStack(content.items["bone_meal"], 3)
    game.inventory.select(4)
    for _ in range(40):
        game.tick(TickInput(place=True, target=(4, 10)))
    assert tiles.get(4, 9) != 0
    held = game.inventory.held
    assert held is not None
    assert held.amount == 2  # ruff: ignore[magic-value-comparison]
    stone = content.blocks.id_of("stone")
    tiles.set(6, 10, stone)
    for _ in range(40):
        game.tick(TickInput(place=True, target=(6, 10)))
    held = game.inventory.held
    assert held is not None
    assert held.amount == 2  # ruff: ignore[magic-value-comparison]
