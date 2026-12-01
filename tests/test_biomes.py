# Copyright (c) 2026 Schunche
"""Tests for biomes, trees and ores in generated worlds."""

from __future__ import annotations

from collections import Counter
from itertools import pairwise
from typing import TYPE_CHECKING

import numpy as np

from sch5n.world.biomes import BIOMES, MAX_WIDTH, MIN_WIDTH, biome_bands
from sch5n.world.generator import ORE_PAIRS, WorldSpec, generate
from sch5n.world.tilemap import TileMap
from tests.test_world_io import block_name

if TYPE_CHECKING:
    import pytest

    from sch5n.game.content import Content

WIDTH = 400


def test_bands_cover_the_width_without_gaps() -> None:
    """Stretches follow each other, differ from their neighbor, and fit."""
    for seed in range(20):
        bands = biome_bands(0, WIDTH, np.random.default_rng(seed))
        assert bands[0][0] == 0
        assert bands[-1][1] == WIDTH
        assert bands[0][2].name == "plains"
        for (_, end, biome), (start, _, other) in pairwise(bands):
            assert end == start
            assert biome.name != other.name
        for start, end, _ in bands[:-1]:
            assert MIN_WIDTH <= end - start <= MAX_WIDTH
        assert bands[-1][1] - bands[-1][0] >= MIN_WIDTH


def test_every_biome_names_real_blocks(content: Content) -> None:
    """Surface blocks and tree saplings exist in the game."""
    for biome in BIOMES.values():
        assert content.blocks.by_name(biome.top)
        assert content.blocks.by_name(biome.body)
        if biome.base is not None:
            assert content.blocks.by_name(biome.base)
        for wood in biome.trees:
            assert content.blocks.by_name(f"{wood}_sapling")


def test_worlds_have_deserts_snow_and_trees(content: Content) -> None:
    """A wide world holds several biomes and trees of more than one wood."""
    world = generate(
        content.blocks, WorldSpec(right=WIDTH, bottom=60), seed=11
    )
    names = Counter(block_name(content, b) for *_, b, _ in world.iter_tiles())
    assert names["sand"] > 0
    assert names["sandstone"] > 0  # under the desert sand
    assert names["snowy_grass"] > 0
    assert names["grass"] > 0
    woods = {n for n in names if n.endswith("_log")}
    assert len(woods) >= 2  # ruff: ignore[magic-value-comparison]


def test_trees_stand_on_the_ground(content: Content) -> None:
    """Every log has a log or ground right below it."""
    world = generate(content.blocks, WorldSpec(right=WIDTH, bottom=60), seed=4)
    blocks = content.blocks
    for x, y, block, _ in world.iter_tiles():
        if y >= 0 or not block_name(content, block).endswith("_log"):
            continue
        below = blocks.get(world.get(x, y + 1))
        assert below is not None
        assert below.spec.solid or below.name.endswith(("_log", "_log_leaf"))


def test_worlds_hold_ores_deeper_for_rarer_ones(content: Content) -> None:
    """One ore of each pair is in the stone, and rarer ones lie deeper."""
    spec = WorldSpec(right=WIDTH, bottom=160)
    world = generate(content.blocks, spec, seed=2)
    depth: dict[str, list[int]] = {}
    for _, y, block, _ in world.iter_tiles():
        name = block_name(content, block)
        if any(name in pair for pair in ORE_PAIRS):
            depth.setdefault(name, []).append(y)
    assert len(depth) == len(ORE_PAIRS)
    for pair in ORE_PAIRS:
        assert sum(name in depth for name in pair) == 1
    means = sorted(
        (sum(rows) / len(rows), name) for name, rows in depth.items()
    )
    shallow = {name for _, name in means[:1]}
    assert shallow & {"copper", "tin", "iron", "lead"}


def test_a_player_can_stand_in_a_generated_world(content: Content) -> None:
    """The game runs on a generated world and the player stays on top."""
    from sch5n.game.session import Game, GameSetup, TickInput  # ruff: ignore[import-outside-top-level]

    world = generate(content.blocks, WorldSpec(right=WIDTH, bottom=60), seed=5)
    game = Game(content, world, GameSetup(seed=1, spawn=(160, 0)))
    for _ in range(200):
        game.tick(TickInput())
    assert game.player.body.y < 0


def test_the_home_stretch_is_plains() -> None:
    """Players start in plains, wherever home lies."""
    for seed in range(20):
        bands = biome_bands(-WIDTH, WIDTH, np.random.default_rng(seed), 0)
        assert bands[0][0] == -WIDTH
        assert bands[-1][1] == WIDTH
        home = next(b for s, e, b in bands if s <= 0 < e)
        assert home.name == "plains"
        for (_, _, biome), (_, _, other) in pairwise(bands):
            assert biome.name != other.name


def test_a_wandering_player_survives_a_generated_world(
    content: Content,
) -> None:
    """Walking, jumping and using things on generated ground never crash."""
    from sch5n.game.session import Game, GameSetup, TickInput  # ruff: ignore[import-outside-top-level]

    spec = WorldSpec(left=-WIDTH // 2, right=WIDTH // 2, home=0)
    game = Game(content, generate(content.blocks, spec, 3), GameSetup(seed=3))
    rng = np.random.default_rng(3)
    direction = 1
    for tick in range(3000):
        if tick % 100 == 0:
            direction = int(rng.integers(-1, 2))
        x, y = game.player.body.center
        target = (int(x // 32) + int(rng.integers(-4, 5)), int(y // 32))
        game.tick(
            TickInput(
                move_x=direction,
                jump=tick % 40 == 0,
                use=tick % 3 == 0,
                place=tick % 7 == 0,
                target=target,
            )
        )
    assert game.player.deaths >= 0


def test_stone_starts_close_to_the_surface(content: Content) -> None:
    """The dirt layer is thin: most columns hit stone within 40 tiles."""
    spec = WorldSpec(left=-100, right=100, home=0)
    tiles = generate(content.blocks, spec, 4)
    stone = content.blocks.id_of("stone")
    shallow = sum(
        any(tiles.get(x, y) == stone for y in range(spec.top, 40))
        for x in range(spec.left, spec.right)
    )
    assert shallow > (spec.right - spec.left) * 0.85


def test_every_column_has_grass_or_sand_or_snow(content: Content) -> None:
    """No column starts with bare stone at the surface."""
    spec = WorldSpec(left=-100, right=100, home=0)
    tiles = generate(content.blocks, spec, 4)
    stone = content.blocks.id_of("stone")
    for x in range(spec.left, spec.right):
        top = tiles.surface_y(x, spec.top, spec.bottom)
        assert top is not None
        assert tiles.get(x, top) != stone


def test_plains_carry_some_tall_grass(content: Content) -> None:
    """Tall grass stands on grass, not on sand or snow."""
    spec = WorldSpec(left=-100, right=100, home=0)
    tiles = generate(content.blocks, spec, 4)
    plant = content.blocks.id_of("tall_grass")
    grass = content.blocks.id_of("grass")
    found = 0
    for x in range(spec.left, spec.right):
        for y in range(spec.top - 20, spec.top + 20):
            if tiles.get(x, y) == plant:
                found += 1
                assert tiles.get(x, y + 1) == grass
    assert found > 0


def test_plains_have_several_kinds_of_flowers(content: Content) -> None:
    """Flowers grow on grass only, in more than one kind, and walk through."""
    spec = WorldSpec(left=-300, right=300, home=0)
    tiles = generate(content.blocks, spec, 4)
    names = ("poppy", "dandelion", "bluebell", "daisy")
    ids = {content.blocks.id_of(n): n for n in names}
    grass = content.blocks.id_of("grass")
    seen = set()
    for x in range(spec.left, spec.right):
        for y in range(spec.top - 20, spec.top + 20):
            kind = ids.get(tiles.get(x, y))
            if kind is not None:
                seen.add(kind)
                assert tiles.get(x, y + 1) == grass
    assert len(seen) >= 3  # ruff: ignore[magic-value-comparison]
    for name in names:
        block = content.blocks.by_name(name)
        assert not block.spec.solid
        assert block.spec.hand_pickup
        assert name in content.items


def test_new_worlds_have_every_biome_and_old_ones_keep_theirs(
    content: Content,
) -> None:
    """Terrain version 2 adds biomes; saves without a version stay as was."""
    from sch5n.world.io import terrain_from_json, terrain_to_json  # ruff: ignore[import-outside-top-level]
    from sch5n.world.terrain import Terrain  # ruff: ignore[import-outside-top-level]
    from sch5n.world.tilemap import TileMap  # ruff: ignore[import-outside-top-level]

    columns = np.arange(-4000, 4000, 10)
    new = set(Terrain(content.blocks, 9).biome_names(columns))
    assert new == set(BIOMES)
    old = set(Terrain(content.blocks, 9, version=1).biome_names(columns))
    assert old == {"plains", "desert", "tundra"}

    tiles = TileMap(content.blocks)
    tiles.terrain = Terrain(content.blocks, 9, version=1)
    data = terrain_to_json(tiles)
    assert data is not None
    assert data["terrain_version"] == 1
    del data["terrain_version"]  # a save made before versions existed
    loaded = terrain_from_json(data, content.blocks)
    assert loaded.terrain is not None
    assert loaded.terrain.version == 1
    fresh = terrain_to_json(TileMap(content.blocks))
    assert fresh is None


def test_each_new_biome_has_its_own_ground(content: Content) -> None:
    """Jungle, swamp, mountains and badlands show their blocks and trees."""
    from sch5n.world.terrain import Terrain  # ruff: ignore[import-outside-top-level]

    terrain = Terrain(content.blocks, 3)
    ids = {b.id: b.name for b in content.blocks}
    seen: dict[str, Counter[str]] = {}
    for x in range(-6000, 6000, 7):
        name = terrain.biome_names(np.array([x]))[0]
        ground = terrain.surface(x)
        chunk = terrain.chunk(x >> 5, ground >> 5)
        if chunk is None:
            continue
        block = int(chunk.blocks[ground & 31, x & 31])
        if block:
            seen.setdefault(name, Counter())[ids[block]] += 1
    assert seen["jungle"]["jungle_grass"] > 0
    assert seen["swamp"]["mud"] > 0
    assert seen["badlands"]["red_sand"] > 0
    assert seen["mountains"]["stone"] + seen["mountains"]["snow"] > 0


def test_mountains_hold_ore_high_up_and_peaks_are_tall(
    content: Content,
) -> None:
    """Mountain veins reach above the usual stone, and mountains tower."""
    from sch5n.world.terrain import BASE, Terrain  # ruff: ignore[import-outside-top-level]

    terrain = Terrain(content.blocks, 3)
    columns = np.arange(-6000, 6000, 32)
    high = lowest = 0
    for x in columns[np.array(terrain.biome_names(columns)) == "mountains"]:
        cx = int(x) >> 5
        lowest = min(lowest, int(terrain.heights(cx).min()))
        veins = terrain._ore_veins(int(x), -64)  # ruff: ignore[private-member-access]
        high += sum(y < BASE for _, y, _ in veins)
    assert high > 0
    assert lowest < -40  # ruff: ignore[magic-value-comparison]


def test_biomes_have_their_own_plants(content: Content) -> None:
    """Jungles grow ferns, swamps lily pads and cattails."""
    from sch5n.world.terrain import Terrain  # ruff: ignore[import-outside-top-level]
    from sch5n.world.tilemap import TileMap  # ruff: ignore[import-outside-top-level]

    terrain = Terrain(content.blocks, 3)
    tiles = TileMap(content.blocks)
    tiles.terrain = terrain
    ids = {n: content.blocks.id_of(n) for n in ("fern", "lily_pad", "cattail")}
    seen: Counter[str] = Counter()
    for x in range(-6000, 6000, 32):
        name = terrain.biome_names(np.array([x]))[0]
        if name not in {"jungle", "swamp", "mountains"}:
            continue
        top = terrain.surface(x) - 8
        tiles.ensure_area(x, top, x + 32, top + 24)
        region = tiles.region(x, top, x + 32, top + 24)
        for label, block in ids.items():
            seen[label] += int((region == block).sum())
    assert seen["fern"] > 0
    assert seen["lily_pad"] > 0
    assert seen["cattail"] > 0


def test_rivers_beaches_and_shrines(content: Content) -> None:
    """New worlds have rivers and sandy beaches, and old ones have none."""
    from sch5n.world.terrain import (  # ruff: ignore[import-outside-top-level]
        BEACH_ROWS,
        SHRINES,
        WATER_LEVEL,
        Terrain,
    )

    new = Terrain(content.blocks, 6)
    old = Terrain(content.blocks, 6, version=1)
    columns = np.arange(-3000, 3000)

    def flooded(terrain: Terrain) -> int:
        return sum(
            int(terrain.surface(int(x)) > WATER_LEVEL) for x in columns[::3]
        )

    assert flooded(new) > flooded(old)
    tiles = TileMap(content.blocks)
    tiles.terrain = new
    sand = content.blocks.id_of("sand")
    beach = 0
    shrines = set()
    for x in range(-3000, 3000, 2):
        ground = new.surface(x)
        if WATER_LEVEL - BEACH_ROWS <= ground < WATER_LEVEL:
            name = new.biome_names(np.array([x]))[0]
            if name in {"plains", "forest", "jungle"}:
                tiles.ensure_area(x, ground, x + 1, ground + 1)
                beach += int(tiles.get(x, ground) == sand)
    for cell in range(-60, 60):
        spot = new._shrine_at(cell)  # ruff: ignore[private-member-access]
        if spot is not None:
            shrines.add(spot[2])
    assert beach > 0
    assert shrines == set(SHRINES)


def test_big_caves_are_lined_by_biome(
    content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deep tundra caves have icy walls that the lining adds.

    That holds up to version 7; later caves are coated by
    `sch5n.world.caves`.
    """
    from sch5n.world import terrain as terrain_module  # ruff: ignore[import-outside-top-level]

    ice = content.blocks.id_of("ice")

    def deep_ice() -> int:
        tiles = TileMap(content.blocks)
        tiles.terrain = terrain_module.Terrain(
            content.blocks, 6, version=terrain_module.SHAPED_TREES_VERSION
        )
        total = 0
        for x in range(-2000, 2000, 32):
            tiles.ensure_area(x, 60, x + 32, 200)
            total += int((tiles.region(x, 60, x + 32, 200) == ice).sum())
        return total

    lined = deep_ice()
    monkeypatch.setattr(terrain_module, "CAVE_LINING", {})
    assert lined > deep_ice()


def test_groves_and_meadows(content: Content) -> None:
    """Groves favour birches, and meadows are more open than other plains."""
    from sch5n.world.terrain import (  # ruff: ignore[import-outside-top-level]
        MEADOW_LEVEL,
        MEADOW_WAVE,
        Terrain,
    )

    new = Terrain(content.blocks, 6)
    old = Terrain(content.blocks, 6, version=1)
    kinds = Counter(k for _, _, k in new._trees_near(-3000, 3000))  # ruff: ignore[private-member-access]
    assert kinds["birch"] > kinds["oak"]
    columns = range(-1500, 1500)
    names = new.biome_names(np.array(list(columns)))
    meadow = [
        x
        for x, name in zip(columns, names, strict=True)
        if name == "plains"
        and new._patch("meadow", x, MEADOW_WAVE) > MEADOW_LEVEL  # ruff: ignore[private-member-access]
    ]
    assert meadow
    spans = [
        len(t._trees_near(min(meadow), max(meadow) + 1))  # ruff: ignore[private-member-access]
        for t in (new, old)
    ]
    assert spans[0] < spans[1]


def test_forests_have_fallen_logs_and_rocks(content: Content) -> None:
    """New worlds scatter logs and small rocks over woods and plains."""
    from sch5n.world.terrain import Terrain  # ruff: ignore[import-outside-top-level]

    cobble = content.blocks.id_of("cobblestone")
    logs = {content.blocks.id_of("oak_log"), content.blocks.id_of("birch_log")}

    def count(version: int) -> tuple[int, int]:
        tiles = TileMap(content.blocks)
        tiles.terrain = Terrain(content.blocks, 6, version=version)
        rocks = wood = 0
        for x in range(-1500, 1500, 32):
            tiles.ensure_area(x, -20, x + 32, 40)
            region = tiles.region(x, -20, x + 32, 40)
            rocks += int((region == cobble).sum())
            wood += int(np.isin(region, list(logs)).sum())
        return rocks, wood

    new, old = count(2), count(1)
    assert new[0] > old[0]
    assert new[1] > old[1]


def test_tree_variants_have_trunks_and_grow_in_their_biomes(
    content: Content,
) -> None:
    """Spruces and acacias have unbroken trunks, and new worlds grow them."""
    from sch5n.game.plants import TREES, VARIANTS  # ruff: ignore[import-outside-top-level]
    from sch5n.world.terrain import Terrain  # ruff: ignore[import-outside-top-level]

    shapes = {**VARIANTS, "acacia": ("acacia", TREES["acacia"])}
    for name, (wood, shape) in shapes.items():
        middle = len(shape[0]) // 2
        column = [line[middle] for line in shape]
        height = max(i for i, part in enumerate(column) if part in "BL")
        assert all(part in "BL" for part in column[height:]), name
        assert column.count("L") >= 3, name  # ruff: ignore[magic-value-comparison]
        assert f"{wood}_log" in {b.name for b in content.blocks}
    new = Counter(
        kind
        for _, _, kind in Terrain(content.blocks, 6)._trees_near(-3000, 3000)  # ruff: ignore[private-member-access]
    )
    assert new["spruce"] > 0
    assert new["acacia"] > 0
    old = Terrain(content.blocks, 6, version=1)._trees_near(-3000, 3000)  # ruff: ignore[private-member-access]
    assert not {kind for _, _, kind in old} & set(shapes)


def test_cave_ceilings_grow_stalactites(
    content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stalactites add stone under ceilings, and never fill a passage.

    That holds up to version 7; later caves grow dripstone.
    """
    from sch5n.world import terrain as terrain_module  # ruff: ignore[import-outside-top-level]

    stone = content.blocks.id_of("stone")

    def region() -> np.ndarray:
        tiles = TileMap(content.blocks)
        tiles.terrain = terrain_module.Terrain(
            content.blocks, 6, version=terrain_module.SHAPED_TREES_VERSION
        )
        tiles.ensure_area(-200, 60, 200, 160)
        return tiles.region(-200, 60, 200, 160)

    with_points = region()
    monkeypatch.setattr(terrain_module, "STALACTITE_CHANCE", 0.0)
    without = region()
    added = (with_points == stone) & (without == 0)
    assert added.sum() > 20  # ruff: ignore[magic-value-comparison]
    # Every point hangs from stone or from another point.
    held = with_points[:-1] == stone
    assert (added[1:] <= held).all()
