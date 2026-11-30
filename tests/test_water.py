# Copyright (c) 2026 Schunche
"""Tests for lakes: generation, swimming and building in water."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.mining import can_place
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.game.vitals import MAX_HEALTH
from sch5n.world.terrain import WATER_LEVEL, Terrain
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEED = 9
"""A seed with a wide lake."""


def lake_column(terrain: Terrain) -> int:
    """Find a column in the middle of a lake.

    Returns:
        int: The column.

    Raises:
        AssertionError: There is no lake.

    """
    for x in range(-600, 600):
        if all(terrain.surface(x + d) > WATER_LEVEL + 5 for d in range(-3, 4)):
            return x
    msg = "no lake"
    raise AssertionError(msg)


def streamed(content: Content, seed: int = SEED) -> TileMap:
    """Make a streamed world.

    Returns:
        TileMap: The world.

    """
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, seed)
    return tilemap


def test_valleys_hold_a_lake_over_a_sand_bed(content: Content) -> None:
    """Low land is flooded up to the water level, with sand below."""
    tiles = streamed(content)
    terrain = tiles.terrain
    assert terrain is not None
    column = lake_column(terrain)
    tiles.ensure_area(
        column, WATER_LEVEL - 4, column + 1, terrain.surface(column) + 2
    )
    water = content.blocks.id_of("water")
    assert tiles.get(column, WATER_LEVEL) == water
    assert tiles.get(column, WATER_LEVEL - 1) == 0
    assert tiles.get(column, terrain.surface(column) - 1) == water
    assert tiles.get(column, terrain.surface(column)) == content.blocks.id_of(
        "sand"
    )
    # Only the top row shows the surface texture.
    assert tiles.get_variant(column, WATER_LEVEL) == 1
    assert tiles.get_variant(column, WATER_LEVEL + 1) == 0


def test_players_start_on_dry_land(content: Content) -> None:
    """Even where the land at column 0 is flooded, the spawn is dry."""
    for seed in range(12):
        game = Game(content, streamed(content, seed), GameSetup(seed=seed))
        terrain = game.tilemap.terrain
        assert terrain is not None
        column = int(game.player.body.center[0] // content.game.tile_size)
        assert terrain.surface(column) < WATER_LEVEL


def test_players_swim(content: Content) -> None:
    """In water a player sinks slowly, rises with jump, and is not hurt."""
    tiles = streamed(content)
    terrain = tiles.terrain
    assert terrain is not None
    column = lake_column(terrain)
    game = Game(content, tiles, GameSetup(seed=1, spawn=(column * 32.0, 0.0)))
    body = game.player.body
    size = content.game.tile_size
    body.x, body.y = column * size, (WATER_LEVEL - 12) * size
    health = game.player.vitals.health
    for _ in range(400):
        game.tick(TickInput())
    assert game.player.in_water
    assert game.player.vitals.health == health
    assert body.y > (WATER_LEVEL + 2) * size
    for _ in range(60):
        game.tick(TickInput(jump_held=True))
    assert body.y < (WATER_LEVEL + 2) * size


def test_blocks_can_be_built_over_water(content: Content) -> None:
    """Water is replaced by a placed block."""
    tiles = streamed(content)
    terrain = tiles.terrain
    assert terrain is not None
    column = lake_column(terrain)
    tiles.ensure_area(column - 2, WATER_LEVEL - 4, column + 3, WATER_LEVEL + 6)
    bed = terrain.surface(column)
    assert can_place(tiles, column, bed - 1)
    assert not can_place(tiles, column, WATER_LEVEL + 1)  # nothing to hold it


def test_water_runs_into_a_hole_and_is_conserved(content: Content) -> None:
    """Dig next to a lake and water falls in; none is made or lost."""
    from sch5n.game.content import AIR  # ruff: ignore[import-outside-top-level]

    tiles = streamed(content)
    terrain = tiles.terrain
    assert terrain is not None
    game = Game(content, tiles, GameSetup(seed=1))
    column = lake_column(terrain)
    water = content.blocks.id_of("water")
    tiles.ensure_area(
        column - 6, WATER_LEVEL - 4, column + 7, WATER_LEVEL + 12
    )
    bed = terrain.surface(column)

    def count() -> int:
        return sum(
            tiles.get(x, y) == water
            for x in range(column - 6, column + 7)
            for y in range(WATER_LEVEL - 2, bed + 8)
        )

    before = count()
    # Pump a pit into the lake floor: the water above must fall in.
    for y in range(bed, bed + 4):
        tiles.set(column, y, AIR)
    game.fluids.wake(column, bed)
    for _ in range(400):
        game.tick(TickInput())
    assert tiles.get(column, bed + 3) == water
    assert count() == before


def test_staying_under_water_drowns(content: Content) -> None:
    """Air runs out under water, then health goes; air returns in the open."""
    tiles = streamed(content)
    terrain = tiles.terrain
    assert terrain is not None
    column = lake_column(terrain)
    game = Game(content, tiles, GameSetup(seed=1, spawn=(column * 32.0, 0.0)))
    size = content.game.tile_size
    body = game.player.body
    body.x = column * size
    body.y = (WATER_LEVEL + 1) * size
    full = game.player.tuning.breath_ticks
    health = game.player.vitals.health
    for _ in range(60):
        game.tick(TickInput())
    assert 0 < game.player.breath < full
    assert game.player.vitals.health == health
    for _ in range(full + 130):
        game.tick(TickInput())
        body.y = max(body.y, (WATER_LEVEL + 1) * size)
        if game.player.breath == 0 and game.player.vitals.health < health:
            break
    assert game.player.vitals.health < health
    for _ in range(full // 6 + 20):
        body.y, body.vy = (WATER_LEVEL - 8) * size, 0.0
        game.tick(TickInput())
    assert game.player.breath == full


def test_items_sink_slowly_and_creatures_float(content: Content) -> None:
    """In water drops drift down and creatures bob up to the surface."""
    from sch5n.game.floating_item import FloatingItem  # ruff: ignore[import-outside-top-level]
    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]
    from sch5n.game.mobs import KINDS, Mob  # ruff: ignore[import-outside-top-level]

    tiles = streamed(content)
    terrain = tiles.terrain
    assert terrain is not None
    column = lake_column(terrain)
    tiles.ensure_area(
        column - 2, WATER_LEVEL - 6, column + 3, WATER_LEVEL + 12
    )
    size = content.game.tile_size
    top = (WATER_LEVEL + 1) * size
    item = FloatingItem(
        ItemStack(content.items["dirt_block"]), (column * size, top)
    )
    for _ in range(30):
        item.tick(tiles, size, content.game.floating_item, None)
    assert item.body.vy <= 0.7 + 1e-6
    mob = Mob(next(iter(KINDS.values())), (column * size, top + 3 * size))
    start = mob.body.y
    for _ in range(40):
        mob.tick(tiles, content.game.physics, size, None)
    assert mob.body.y < start


def test_wandering_around_lakes_never_crashes(content: Content) -> None:
    """Walking, jumping and digging in and around water for a while is fine."""
    import numpy as np  # ruff: ignore[import-outside-top-level]

    tiles = streamed(content)
    terrain = tiles.terrain
    assert terrain is not None
    column = lake_column(terrain)
    game = Game(content, tiles, GameSetup(seed=1, spawn=(column * 32.0, 0.0)))
    rng = np.random.default_rng(4)
    size = content.game.tile_size
    for tick in range(2400):
        cx, cy = game.player.body.center
        target = (
            int(cx // size) + int(rng.integers(-4, 5)),
            int(cy // size) + int(rng.integers(-3, 4)),
        )
        game.tick(
            TickInput(
                move_x=int(rng.integers(-1, 2)) if tick % 20 == 0 else 1,
                jump_held=bool(rng.integers(2)),
                use=bool(rng.integers(2)),
                target=target,
            )
        )
    assert game.player.vitals.health > 0


def test_deep_caves_are_flooded_in_pools(content: Content) -> None:
    """Below the flood level, caves hold water with a surface on top."""
    from sch5n.world.terrain import AQUIFER  # ruff: ignore[import-outside-top-level]

    tiles = streamed(content)
    water = content.blocks.id_of("water")
    tiles.ensure_area(-200, 34, 200, 190)  # below any river bed
    ids = tiles.region(-200, 34, 200, 190)
    wet = ids == water
    assert wet.any()
    # Pools only form deep, never in the topmost rows.
    assert not wet[: int(AQUIFER[0] - AQUIFER[1]) - 30 - 34].any()
    # Wherever water has air straight above, that tile shows the surface.
    for row, column in zip(
        *np.nonzero(wet[1:] & (ids[:-1] == 0)), strict=False
    ):
        assert tiles.get_variant(column - 200, row + 35) == 1


def test_a_bucket_carries_water_away_and_pours_it_back(
    content: Content,
) -> None:
    """Right click water with a bucket to fill it, and again to empty it."""
    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]

    tiles = streamed(content)
    terrain = tiles.terrain
    assert terrain is not None
    column = lake_column(terrain)
    game = Game(content, tiles, GameSetup(seed=1, spawn=(column * 32.0, 0.0)))
    size = content.game.tile_size
    water = content.blocks.id_of("water")
    body = game.player.body
    body.x, body.y = column * size, (WATER_LEVEL - 3) * size
    for _ in range(30):
        body.y, body.vy = (WATER_LEVEL - 3) * size - 0.0, 0.0
        game.tick(TickInput())
    game.inventory.slots[3] = ItemStack(content.items["bucket"])
    game.inventory.select(3)
    scoop = (column, WATER_LEVEL)
    assert tiles.get(*scoop) == water
    game.tick(TickInput(place=True, target=scoop))
    assert any(s and s.item.name == "water_bucket" for s in game.inventory)
    assert not any(s and s.item.name == "bucket" for s in game.inventory)
    assert tiles.get(*scoop) == 0
    game.inventory.select(
        next(
            i
            for i, s in enumerate(game.inventory.slots)
            if s and s.item.name == "water_bucket"
        )
    )
    for _ in range(40):
        game.tick(TickInput())
    game.tick(TickInput(place=True, target=scoop))
    assert tiles.get(*scoop) == water
    assert any(s and s.item.name == "bucket" for s in game.inventory)


def test_tundra_lakes_freeze_over(content: Content) -> None:
    """Cold lakes get a skin of ice on top; warm ones stay open."""
    ice = content.blocks.id_of("ice")
    water = content.blocks.id_of("water")
    frozen = open_ = 0
    for seed in range(1, 40):
        tiles = streamed(content, seed)
        terrain = tiles.terrain
        assert terrain is not None
        for x in range(-400, 400, 5):
            if terrain.surface(x) <= WATER_LEVEL + 3:
                continue
            tiles.ensure_area(x, WATER_LEVEL, x + 1, WATER_LEVEL + 2)
            top = tiles.get(x, WATER_LEVEL)
            cold = terrain.biome_names(np.array([x]))[0] == "tundra"
            assert top == (ice if cold else water)
            below = tiles.get(x, WATER_LEVEL + 1)
            assert below == water
            frozen += cold
            open_ += not cold
        if frozen and open_:
            break
    assert frozen
    assert open_


def test_a_fishing_rod_catches_fish_from_water(content: Content) -> None:
    """Holding the rod on water long enough lands a fish; land does not."""
    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]
    from sch5n.game.session import FISH_WAIT  # ruff: ignore[import-outside-top-level]

    tiles = streamed(content)
    terrain = tiles.terrain
    assert terrain is not None
    column = lake_column(terrain)
    game = Game(content, tiles, GameSetup(seed=1, spawn=(column * 32.0, 0.0)))
    size = content.game.tile_size
    body = game.player.body
    body.x, body.y = column * size, (WATER_LEVEL - 3) * size
    for _ in range(30):
        body.y, body.vy = (WATER_LEVEL - 3) * size, 0.0
        game.tick(TickInput())
    game.inventory.slots[3] = ItemStack(content.items["fishing_rod"])
    game.inventory.select(3)

    def fish() -> int:
        return sum(
            s.amount for s in game.inventory if s and s.item.name == "raw_fish"
        )

    water = (column, WATER_LEVEL + 1)
    assert tiles.get(*water) == content.blocks.id_of("water")
    for _ in range(FISH_WAIT[0] * content.game.tick_rate - 5):
        game.tick(TickInput(place=True, target=water))
    assert fish() == 0
    for _ in range(FISH_WAIT[1] * content.game.tick_rate):
        game.tick(TickInput(place=True, target=water))
    assert fish() == 1
    sky = (column, WATER_LEVEL - 2)
    for _ in range(FISH_WAIT[1] * content.game.tick_rate * 2):
        game.tick(TickInput(place=True, target=sky))
    assert fish() == 1


def test_fish_live_in_lakes_and_stay_wet(content: Content) -> None:
    """Fish spawn in water near players, never leave it, and hurt nobody."""
    tiles = streamed(content)
    terrain = tiles.terrain
    assert terrain is not None
    column = lake_column(terrain)
    game = Game(content, tiles, GameSetup(seed=1, spawn=(column * 32.0, 0.0)))
    size = content.game.tile_size
    body = game.player.body
    for _ in range(900):
        body.x, body.y = column * size, (WATER_LEVEL - 6) * size
        body.vy = 0.0
        game.player.vitals.health = MAX_HEALTH
        game.tick(TickInput())
    fish = [m for m in game.mobs.values() if m.kind.name == "fish"]
    assert fish
    for mob in fish:
        cx, cy = mob.body.center
        assert tiles.any_liquid(
            int(cx // size),
            int(cy // size),
            int(cx // size) + 1,
            int(cy // size) + 1,
        )
    assert game.player.vitals.health == MAX_HEALTH


def test_ice_is_slippery(content: Content) -> None:
    """A player stops sooner on stone than on ice."""
    ice = content.blocks.id_of("ice")
    stone = content.blocks.id_of("stone")
    slid = {}
    for name, block in (("ice", ice), ("stone", stone)):
        tiles = TileMap(content.blocks)
        for x in range(-40, 40):
            tiles.set(x, 10, block)
        game = Game(content, tiles, GameSetup(seed=1, spawn=(0.0, 0.0)))
        size = content.game.tile_size
        body = game.player.body
        body.x, body.y = 0.0, 10 * size - body.h
        for _ in range(200):
            game.tick(TickInput(move_x=1))
        start = body.x
        for _ in range(60):
            game.tick(TickInput())
        slid[name] = body.x - start
    assert slid["ice"] > slid["stone"] * 2


def test_deep_caves_hold_lava_that_burns(content: Content) -> None:
    """Lava fills the deepest caves, hurts players and glows."""
    lava = content.blocks.id_of("lava")
    assert content.blocks.liquid[lava]
    assert content.blocks.light[lava] > 0
    tiles = streamed(content)
    terrain = tiles.terrain
    assert terrain is not None
    spot = None
    for x in range(-300, 300, 3):
        tiles.ensure_area(x, 160, x + 1, 192)
        column = tiles.region(x, 160, x + 1, 192)[:, 0]
        if (column == lava).any():
            spot = (x, 160 + int(np.argmax(column == lava)))
            break
    assert spot is not None
    game = Game(content, tiles, GameSetup(seed=1, spawn=(0.0, 0.0)))
    size = content.game.tile_size
    body = game.player.body
    body.x = spot[0] * size + 4
    body.y = spot[1] * size
    health = game.player.vitals.health
    for _ in range(40):
        body.vy = 0.0
        game.tick(TickInput())
    assert game.player.vitals.health < health


def test_lava_cools_into_obsidian_where_it_meets_water(
    content: Content,
) -> None:
    """Water running into still lava turns the lava to obsidian."""
    tiles = TileMap(content.blocks)
    stone = content.blocks.id_of("stone")
    lava = content.blocks.id_of("lava")
    water = content.blocks.id_of("water")
    for x in range(-5, 6):
        tiles.set(x, 10, stone)
    tiles.set(0, 9, lava)
    game = Game(content, tiles, GameSetup(seed=1, spawn=(0.0, 0.0)))
    tiles.set(1, 9, water)
    game.fluids.wake(1, 9)
    for _ in range(30):
        game.fluids.step()
    assert tiles.get(0, 9) == content.blocks.id_of("obsidian")
    assert tiles.get(1, 9) == water


def test_items_burn_up_in_lava(content: Content) -> None:
    """A dropped item that lands in lava is gone."""
    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]

    tiles = TileMap(content.blocks)
    stone = content.blocks.id_of("stone")
    lava = content.blocks.id_of("lava")
    for x in range(-4, 5):
        tiles.set(x, 12, stone)
        tiles.set(x, 11, lava)
    game = Game(content, tiles, GameSetup(seed=1, spawn=(0.0, -200.0)))
    game.drop(ItemStack(content.items["torch"]), (0, 9))
    assert len(game.floating_items) == 1
    for _ in range(120):
        game.tick(TickInput())
    assert not game.floating_items


def test_wandering_deep_among_lava_and_slimes_never_crashes(
    content: Content,
) -> None:
    """Digging about in the deepest caves, hurt or not, is fine."""
    tiles = streamed(content)
    lava = content.blocks.id_of("lava")
    spot = None
    for x in range(-300, 300, 3):
        tiles.ensure_area(x, 160, x + 1, 192)
        column = tiles.region(x, 160, x + 1, 192)[:, 0]
        if (column == lava).any():
            spot = (x, 160 + int(np.argmax(column == lava)))
            break
    assert spot is not None
    game = Game(content, tiles, GameSetup(seed=1, spawn=(0.0, 0.0)))
    size = content.game.tile_size
    game.player.body.x, game.player.body.y = (
        spot[0] * size,
        (spot[1] - 3) * size,
    )
    rng = np.random.default_rng(8)
    for tick in range(1800):
        cx, cy = game.player.body.center
        game.player.vitals.health = max(game.player.vitals.health, 5)
        game.tick(
            TickInput(
                move_x=int(rng.integers(-1, 2)) if tick % 20 == 0 else -1,
                jump_held=bool(rng.integers(2)),
                use=True,
                place=bool(rng.integers(2)),
                target=(
                    int(cx // size) + int(rng.integers(-4, 5)),
                    int(cy // size) + int(rng.integers(-3, 4)),
                ),
            )
        )
    assert game.player.vitals.health > 0


def test_a_bucket_can_carry_lava_too(content: Content) -> None:
    """The bucket scoops lava into a lava bucket, which pours it back."""
    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]

    tiles = TileMap(content.blocks)
    stone = content.blocks.id_of("stone")
    lava = content.blocks.id_of("lava")
    for x in range(-5, 6):
        tiles.set(x, 10, stone)
    tiles.set(2, 9, lava)
    game = Game(content, tiles, GameSetup(seed=1, spawn=(0.0, 0.0)))
    game.inventory.slots[3] = ItemStack(content.items["bucket"])
    game.inventory.select(3)
    for _ in range(60):
        game.tick(TickInput())
    game.tick(TickInput(place=True, target=(2, 9)))
    assert tiles.get(2, 9) == 0
    names = [s.item.name for s in game.inventory if s]
    assert "lava_bucket" in names
    assert "bucket" not in names
    game.inventory.select(
        next(
            i
            for i, s in enumerate(game.inventory.slots)
            if s and s.item.name == "lava_bucket"
        )
    )
    for _ in range(40):
        game.tick(TickInput())
    game.tick(TickInput(place=True, target=(2, 9)))
    assert tiles.get(2, 9) == lava


def test_flowing_water_sweeps_torches_away(content: Content) -> None:
    """A torch in the path of running water is washed out, a ladder stays."""
    tiles = TileMap(content.blocks)
    stone = content.blocks.id_of("stone")
    water = content.blocks.id_of("water")
    torch = content.blocks.id_of("torch")
    ladder = content.blocks.id_of("ladder")
    for x in range(-5, 6):
        tiles.set(x, 10, stone)
    tiles.set(0, 9, water)
    tiles.set(0, 8, water)
    tiles.set(1, 9, torch)
    tiles.set(-1, 9, ladder)
    game = Game(content, tiles, GameSetup(seed=1, spawn=(0.0, -200.0)))
    game.fluids.wake(0, 9)
    game.fluids.wake(0, 8)
    for _ in range(200):
        game.tick(TickInput())
    assert tiles.get(-1, 9) == ladder
    assert torch not in {tiles.get(x, 9) for x in range(-5, 6)}


def test_lava_kills_creatures_but_not_magma_slimes(content: Content) -> None:
    """A zombie standing in lava dies; a magma slime shrugs it off."""
    from sch5n.game.mobs import KINDS, Mob  # ruff: ignore[import-outside-top-level]

    tiles = TileMap(content.blocks)
    stone = content.blocks.id_of("stone")
    lava = content.blocks.id_of("lava")
    for x in range(-6, 7):
        tiles.set(x, 12, stone)
        for y in (10, 11):
            tiles.set(x, y, lava)
    game = Game(content, tiles, GameSetup(seed=1, spawn=(0.0, -200.0)))
    game.set_time(0.0)
    size = content.game.tile_size
    zombie = Mob(KINDS["zombie"], (-3 * size, 10.5 * size))
    slime = Mob(KINDS["magma_slime"], (3 * size, 10.5 * size))
    zombie_id, slime_id = 900, 901
    game.mobs[zombie_id] = zombie
    game.mobs[slime_id] = slime
    for _ in range(120):
        game.tick(TickInput())
        zombie.body.y = slime.body.y = 11 * size - 20
    assert zombie_id not in game.mobs
    assert slime_id in game.mobs


def test_fishing_sometimes_lands_treasure(content: Content) -> None:
    """Most bites are fish, now and then something better."""
    game = Game(
        content, TileMap(content.blocks), GameSetup(seed=1, spawn=(0, 0))
    )
    catches = [game._catch() for _ in range(400)]  # ruff: ignore[private-member-access]
    assert catches.count("raw_fish") > len(catches) * 0.8
    assert set(catches) - {"raw_fish"}
    assert all(name in content.items for name in set(catches))


def test_fish_bite_sooner_in_the_rain(content: Content) -> None:
    """The wait for a bite is shorter while it rains."""
    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]
    from sch5n.game.session import FISH_WAIT, RAIN_BITE  # ruff: ignore[import-outside-top-level]

    tiles = streamed(content)
    terrain = tiles.terrain
    assert terrain is not None
    column = lake_column(terrain)
    game = Game(content, tiles, GameSetup(seed=1, spawn=(column * 32.0, 0.0)))
    size = content.game.tile_size
    body = game.player.body
    body.x, body.y = column * size, (WATER_LEVEL - 3) * size
    for _ in range(30):
        body.y, body.vy = (WATER_LEVEL - 3) * size, 0.0
        game.tick(TickInput())
    game.inventory.slots[3] = ItemStack(content.items["fishing_rod"])
    game.inventory.select(3)
    game.sky.set("rain", game.clock, content.game.tick_rate)
    water = (column, WATER_LEVEL + 1)
    game.tick(TickInput(place=True, target=water))
    longest = int(FISH_WAIT[1] * content.game.tick_rate * RAIN_BITE)
    assert 0 < game.player.bite <= longest


def test_fishing_can_bring_up_string_leather_and_bones(
    content: Content,
) -> None:
    """The odd cast hauls up junk that is useful on land."""
    from sch5n.game.session import FISH_TREASURE  # ruff: ignore[import-outside-top-level]

    assert {"string", "leather", "bone"} <= set(FISH_TREASURE)
    assert all(name in content.items for name in FISH_TREASURE)
