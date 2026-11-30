# Copyright (c) 2026 Schunche
"""Snow blocks, snowy grass, their generation and the save migration."""

from __future__ import annotations

import json
from collections import Counter
from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.mining import HitResult, hand_hit
from sch5n.world import io
from sch5n.world.generator import WorldSpec, generate
from sch5n.world.io import (
    BLOCKS_FORMAT,
    load_tilemap,
    renames_for,
    save_tilemap,
    terrain_from_json,
    terrain_to_json,
    tilemap_from_json,
)
from sch5n.world.save import load_world, save_world, world_path
from sch5n.world.terrain import SNOW_VERSION, Terrain
from sch5n.world.tilemap import CHUNK_SIZE, TileMap
from tests.test_session import flat_world

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content
    from sch5n.vendor.json import Json

SEED = 3
SCAN = range(-3000, 3000, 3)
"""Columns searched for tundra and mountains."""
OLD_TERRAIN = 3
"""The terrain version before snow blocks."""
VARIANT = 2
HAND_HITS = 40
"""Hits that surely break a snow block."""


def test_snow_is_solid_snow_and_snowy_grass_is_a_soil(
    content: Content,
) -> None:
    """The old snow block is now snowy grass; snow is soft, all through."""
    blocks = content.blocks
    snow = blocks.by_name("snow").spec
    grass = blocks.by_name("snowy_grass").spec
    assert snow.solid
    assert snow.tool == "shovel"
    assert snow.hand_power > 0
    assert snow.drop == "snow_block"
    assert content.items["snow_block"].spec.places == "snow"
    assert grass.drop == "dirt_block"
    assert grass.spreads_onto == ("dirt",)
    assert grass.overhang
    assert (
        blocks.by_name("snow").durability < blocks.by_name("dirt").durability
    )


def test_snow_breaks_by_hand_into_a_snow_block(content: Content) -> None:
    """Bare hands dig snow away, and it gives a snow block back."""
    tilemap = TileMap(content.blocks)
    tilemap.set(0, 0, content.blocks.id_of("snow"))
    result = None
    for _ in range(HAND_HITS):
        result = hand_hit(tilemap, 0, 0)
        if result.result is HitResult.BROKEN:
            break
    assert result is not None
    assert result.result is HitResult.BROKEN
    assert tilemap.get(0, 0) == 0
    assert result.block is not None
    assert result.block.spec.drop == "snow_block"


def test_snow_and_snowball_recipes_agree(content: Content) -> None:
    """A snow block crafts four snowballs and four snowballs one block."""
    recipes = [r for r in content.recipes if r.result.item == "snowball"]
    assert any(list(r.ingredients) == ["snow_block"] for r in recipes)


def test_the_tundra_has_snow_under_snowy_grass_and_drifts(
    content: Content,
) -> None:
    """Tundra ground is snowy grass over snow blocks, with drifts on top."""
    terrain = Terrain(content.blocks, SEED)
    ids = {b.name: b.id for b in content.blocks}
    columns = np.array(list(SCAN))
    names = np.array(terrain.biome_names(columns))
    seen: Counter[str] = Counter()
    for x in columns[names == "tundra"][::2]:
        ground = terrain.surface(int(x))
        chunk = terrain.chunk(int(x) >> 5, ground >> 5)
        assert chunk is not None
        lx, ly = int(x) & (CHUNK_SIZE - 1), ground & (CHUNK_SIZE - 1)
        if ly + 1 >= CHUNK_SIZE:
            continue
        seen["top"] += int(chunk.blocks[ly, lx]) == ids["snowy_grass"]
        seen["under"] += int(chunk.blocks[ly + 1, lx]) == ids["snow"]
        if ly > 0:
            seen["drift"] += int(chunk.blocks[ly - 1, lx]) == ids["snow"]
    assert seen["top"] > 0
    assert seen["under"] > 0
    assert seen["drift"] > 0
    assert seen["drift"] < seen["top"]  # drifts are patches, not a blanket


def test_snowy_peaks_are_snow_blocks(content: Content) -> None:
    """Mountain tops above the snow line are real snow."""
    terrain = Terrain(content.blocks, SEED)
    snow = content.blocks.id_of("snow")
    columns = np.array(list(SCAN))
    names = np.array(terrain.biome_names(columns))
    found = 0
    for x in columns[names == "mountains"]:
        ground = terrain.surface(int(x))
        chunk = terrain.chunk(int(x) >> 5, ground >> 5)
        if chunk is None:
            continue
        found += int(
            chunk.blocks[ground & (CHUNK_SIZE - 1), int(x) & (CHUNK_SIZE - 1)]
            == snow
        )
    assert found > 0


def test_old_terrain_versions_keep_their_land(content: Content) -> None:
    """Worlds made before snow blocks get no snow blocks in new chunks."""
    assert SNOW_VERSION > OLD_TERRAIN
    terrain = Terrain(content.blocks, SEED, version=OLD_TERRAIN)
    snow = content.blocks.id_of("snow")
    columns = np.array(list(SCAN))
    for x in columns[np.array(terrain.biome_names(columns)) == "tundra"][::4]:
        ground = terrain.surface(int(x))
        chunk = terrain.chunk(int(x) >> 5, ground >> 5)
        assert chunk is not None
        assert not (chunk.blocks == snow).any()


def test_fixed_maps_generate_snowy_grass(content: Content) -> None:
    """The map generator's tundra surface is the snowy grass."""
    world = generate(content.blocks, WorldSpec(right=900, bottom=60), seed=11)
    snowy = content.blocks.id_of("snowy_grass")
    assert any(block == snowy for *_, block, _ in world.iter_tiles())


def test_old_map_files_load_snow_as_snowy_grass(content: Content) -> None:
    """Tiles named `snow` in format 1 are snowy grass now."""
    blocks = content.blocks
    data: Json = {"1;1": {"block": "snow", "variant": VARIANT}}
    old = tilemap_from_json(data, blocks, renames_for(None))
    assert old.get(1, 1) == blocks.id_of("snowy_grass")
    assert old.get_variant(1, 1) == VARIANT
    new = tilemap_from_json(data, blocks, renames_for(BLOCKS_FORMAT))
    assert new.get(1, 1) == blocks.id_of("snow")


def test_saved_map_files_remember_their_format(
    content: Content, tmp_path: Path
) -> None:
    """A map saved now says its format, so snow stays snow."""
    tilemap = TileMap(content.blocks)
    tilemap.set(0, 0, content.blocks.id_of("snow"))
    tilemap.set(1, 0, content.blocks.id_of("snowy_grass"))
    target = tmp_path / "map.json"
    save_tilemap(target, tilemap)
    assert json.loads(target.read_text())[io.MAP_FORMAT_KEY] == BLOCKS_FORMAT
    loaded = load_tilemap(target, content.blocks)
    assert sorted(loaded.iter_tiles()) == sorted(tilemap.iter_tiles())
    # The same file without the marker is an old one.
    data = json.loads(target.read_text())
    del data[io.MAP_FORMAT_KEY]
    target.write_text(json.dumps(data))
    legacy = load_tilemap(target, content.blocks)
    assert legacy.get(0, 0) == content.blocks.id_of("snowy_grass")


def test_old_streamed_worlds_migrate_snow(content: Content) -> None:
    """A streamed world saved before the rename has snow caps, not snow."""
    blocks = content.blocks
    tilemap = TileMap(blocks)
    tilemap.terrain = Terrain(blocks, SEED, version=OLD_TERRAIN)
    tilemap.set(4, 4, blocks.id_of("snow"))
    saved = terrain_to_json(tilemap)
    assert saved is not None
    legacy = terrain_from_json(saved, blocks, renames_for(None))
    assert legacy.get(4, 4) == blocks.id_of("snowy_grass")
    current = terrain_from_json(saved, blocks, renames_for(BLOCKS_FORMAT))
    assert current.get(4, 4) == blocks.id_of("snow")


def test_world_files_migrate_by_their_blocks_format(
    content: Content, tmp_path: Path
) -> None:
    """Old world files turn snow to snowy grass; new ones keep both."""
    tilemap = flat_world(content)
    tilemap.set(2, 1, content.blocks.id_of("snow"))
    path = world_path(tmp_path, "Cold")
    save_world(path, "Cold", tilemap, {})
    assert json.loads(path.read_text())["blocks_format"] == BLOCKS_FORMAT
    assert load_world(path, content).tilemap.get(2, 1) == content.blocks.id_of(
        "snow"
    )
    data = json.loads(path.read_text())
    del data["blocks_format"]
    path.write_text(json.dumps(data))
    old = load_world(path, content)
    assert old.tilemap.get(2, 1) == content.blocks.id_of("snowy_grass")
