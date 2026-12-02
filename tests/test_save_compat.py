# Copyright (c) 2026 Schunche
"""Worlds, players and settings saved by earlier versions still load."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, cast

import numpy as np

from sch5n.game.content import load_settings
from sch5n.game.inventory import Inventory, ItemStack
from sch5n.utility.path import DATA_DIR
from sch5n.world.save import (
    inventory_from_json,
    inventory_to_json,
    list_worlds,
    load_world,
    save_world,
    set_favorite,
    world_path,
)
from sch5n.world.terrain import MAX_CY, MIN_CY, Terrain
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content
    from sch5n.vendor.json import Json

SEED = 4242
OLD_VERSIONS = (3, 6, 10, 13, 20, 24, 25, 26, 27, 28, 29, 30)
"""Terrain versions that worlds were saved with earlier on."""
EXPLORED = range(-2, 3)
FAR = 40
"""Column of chunks nobody visited."""
HUGE_STACK = 1024
SAFE_VOLUME = 100
WIDE = 900


def streamed(content: Content, version: int) -> TileMap:
    """Make a streamed map of an older terrain version with some chunks.

    Returns:
        TileMap: The map.

    """
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, SEED, version=version)
    for cx in EXPLORED:
        for cy in range(MIN_CY, MAX_CY + 1):
            tilemap.ensure(cx, cy)
    return tilemap


def used(tilemap: TileMap, layer: str) -> set[int]:
    """Collect the ids used by the chunks of a map, `blocks` or `walls`.

    Returns:
        set[int]: The ids, air (0) included when there is any.

    """
    return {
        int(i)
        for chunk in tilemap.chunks.values()
        for i in getattr(chunk, layer).flat
    }


def saved_data(
    content: Content, tmp_path: Path, tilemap: TileMap
) -> tuple[Path, dict[str, Json]]:
    """Save a world and read the file back as data.

    Returns:
        tuple[Path, dict[str, Json]]: The file and what it holds.

    """
    path = world_path(tmp_path, "old")
    inventory = Inventory(content.game.inventory.size)
    save_world(path, "old", tilemap, {"Ann": inventory})
    return path, json.loads(path.read_text(encoding="utf-8"))


def test_old_worlds_keep_their_terrain_version_and_chunks(
    content: Content, tmp_path: Path
) -> None:
    """A world saved at an older version loads with the same land."""
    for version in OLD_VERSIONS:
        tilemap = streamed(content, version)
        path, _ = saved_data(content, tmp_path, tilemap)
        world = load_world(path, content)
        assert world.tilemap.terrain is not None
        assert world.tilemap.terrain.version == version
        assert world.tilemap.generated == tilemap.generated
        assert world.tilemap.chunks.keys() == tilemap.chunks.keys()
        for place, chunk in tilemap.chunks.items():
            there = world.tilemap.chunks[place]
            assert np.array_equal(there.blocks, chunk.blocks)
            assert np.array_equal(there.variants, chunk.variants)
            assert np.array_equal(there.walls, chunk.walls)


def test_chunks_made_after_loading_follow_the_saved_version(
    content: Content, tmp_path: Path
) -> None:
    """Land nobody had visited comes out as the world's version makes it."""
    for version in OLD_VERSIONS:
        path, _ = saved_data(content, tmp_path, streamed(content, version))
        tilemap = load_world(path, content).tilemap
        fresh = Terrain(content.blocks, SEED, version=version)
        for cy in range(MIN_CY, MAX_CY + 1):
            tilemap.ensure(FAR, cy)
            expected = fresh.chunk(FAR, cy)
            made = tilemap.chunks.get((FAR, cy))
            assert (expected is None) == (made is None)
            if expected is not None and made is not None:
                assert np.array_equal(made.blocks, expected.blocks)
                assert np.array_equal(made.walls, expected.walls)


def test_a_save_that_never_named_its_terrain_version_is_version_one(
    content: Content, tmp_path: Path
) -> None:
    """The first streamed saves had no version and no walls."""
    path, data = saved_data(content, tmp_path, streamed(content, 1))
    terrain = cast("dict[str, Json]", data["terrain"])
    del terrain["terrain_version"]
    del terrain["wall_palette"]
    for chunk in cast(
        "dict[str, dict[str, Json]]", terrain["chunks"]
    ).values():
        chunk.pop("walls", None)
    path.write_text(json.dumps(data), encoding="utf-8")
    world = load_world(path, content)
    assert world.tilemap.terrain is not None
    assert world.tilemap.terrain.version == 1
    assert world.tilemap.chunks


def test_blocks_are_found_by_name_whatever_their_number(
    content: Content, tmp_path: Path
) -> None:
    """Reordered and renamed blocks of a save map by name, aliases too."""
    tilemap = streamed(content, 10)
    path, data = saved_data(content, tmp_path, tilemap)
    terrain = cast("dict[str, Json]", data["terrain"])
    palette = cast("list[str]", terrain["palette"])
    stone = palette.index("stone")
    palette[stone] = "oakLog"
    palette[palette.index("dirt")] = "block_of_the_future"
    path.write_text(json.dumps(data), encoding="utf-8")
    blocks = content.blocks
    world = load_world(path, content)
    ids = {
        int(i) for c in world.tilemap.chunks.values() for i in c.blocks.flat
    }
    # The old name of a block that still exists is that block.
    assert blocks.id_of("oak_log") in ids
    assert blocks.id_of("stone") not in ids
    # A block the game lacks is air, not an error and not another block.
    assert blocks.id_of("dirt") not in ids
    assert len(ids) <= len(used(tilemap, "blocks"))


def test_walls_the_game_lacks_are_taken_down(
    content: Content, tmp_path: Path
) -> None:
    """A wall that no longer exists is dropped, the others stay."""
    path, data = saved_data(content, tmp_path, streamed(content, 13))
    terrain = cast("dict[str, Json]", data["terrain"])
    palette = cast("list[str]", terrain["wall_palette"])
    lost = content.blocks.wall_id_of(palette[0])
    palette[0] = "wall_of_the_future"
    path.write_text(json.dumps(data), encoding="utf-8")
    world = load_world(path, content)
    walls = used(world.tilemap, "walls")
    assert lost not in walls
    assert len(walls - {0}) > 0


def test_a_save_before_seen_items_shows_the_whole_recipe_book(
    content: Content,
) -> None:
    """Without the list of items held, every recipe stays listed."""
    old = inventory_from_json({"slots": []}, content.items, 10)
    assert old.seen == {item.name for item in content.items}
    new = inventory_from_json(
        inventory_to_json(Inventory(10)), content.items, 10
    )
    assert new.seen == set()


def test_a_new_players_empty_list_of_seen_items_stays_empty(
    content: Content, tmp_path: Path
) -> None:
    """Saving a player who held nothing yet does not unlock the recipes."""
    path, _ = saved_data(content, tmp_path, streamed(content, 13))
    world = load_world(path, content)
    assert world.inventories["Ann"].seen == set()


def test_chests_do_not_carry_a_list_of_seen_items(
    content: Content, tmp_path: Path
) -> None:
    """Storage has seen nothing, also when it was saved without the list."""
    path, data = saved_data(content, tmp_path, streamed(content, 13))
    data["chests"] = {"3;4": {"slots": [["dirt_block", 2], None]}}
    path.write_text(json.dumps(data), encoding="utf-8")
    chest = load_world(path, content).chests[3, 4]
    assert chest.seen == set()


def test_armor_that_no_longer_fits_its_slot_goes_to_the_bag(
    content: Content,
) -> None:
    """A piece saved in a slot it does not suit is kept, not deleted."""
    data: Json = {"slots": [], "armor": [["iron_pickaxe", 1]]}
    inventory = inventory_from_json(data, content.items, 10)
    assert inventory.armor[0] is None
    stack = inventory[0]
    assert stack is not None
    assert stack.item.name == "iron_pickaxe"


def test_stacks_bigger_than_today_s_limit_lose_nothing(
    content: Content,
) -> None:
    """When stacks held 1024, a stack of 1000 dirt is still 1000 dirt."""
    data: Json = {"slots": [["dirt_block", HUGE_STACK]]}
    inventory = inventory_from_json(data, content.items, 10)
    inventory.add(ItemStack(content.items["dirt_block"], SAFE_VOLUME))
    total = sum(
        s.amount for s in inventory.slots if s and s.item.name == "dirt_block"
    )
    assert total == HUGE_STACK + SAFE_VOLUME


def test_a_world_saved_before_boss_counts_and_modes_loads(
    content: Content, tmp_path: Path
) -> None:
    """Keys that later versions added may be missing."""
    path, data = saved_data(content, tmp_path, streamed(content, 6))
    for key in (
        "blocks_format",
        "boss_counts",
        "boss_day",
        "pets",
        "signs",
        "rally",
        "friends_open",
        "mode",
        "difficulty",
        "cheats",
        "chests",
        "clock",
        "slime_kills",
    ):
        data.pop(key, None)
    path.write_text(json.dumps(data), encoding="utf-8")
    world = load_world(path, content)
    assert world.boss_counts == {}
    assert world.boss_day == -1
    assert world.cheats is False
    assert world.friends_open is True
    assert list_worlds(tmp_path)[0].name == "old"


def test_favorites_follow_the_file_name_through_resaving(
    content: Content, tmp_path: Path
) -> None:
    """The favorites file is a plain list of world file names."""
    path, _ = saved_data(content, tmp_path, streamed(content, 13))
    (tmp_path / "favorites.json").write_text(
        json.dumps([path.name, "gone.world.json", 7]), encoding="utf-8"
    )
    assert list_worlds(tmp_path)[0].favorite
    world = load_world(path, content)
    save_world(path, world.name, world.tilemap, world.inventories)
    assert list_worlds(tmp_path)[0].favorite
    set_favorite(path, favorite=False)
    assert not list_worlds(tmp_path)[0].favorite


def test_a_broken_favorites_file_is_ignored(
    content: Content, tmp_path: Path
) -> None:
    """Favorites that cannot be read are no favorites, worlds still list."""
    path, _ = saved_data(content, tmp_path, streamed(content, 13))
    (tmp_path / "favorites.json").write_text("{nope", encoding="utf-8")
    assert [w.favorite for w in list_worlds(tmp_path)] == [False]
    assert path.exists()


def test_a_broken_favorites_file_is_kept_before_it_is_rewritten(
    content: Content, tmp_path: Path
) -> None:
    """Marking a favorite sets the unreadable list aside, not over."""
    path, _ = saved_data(content, tmp_path, streamed(content, 13))
    favorites = tmp_path / "favorites.json"
    for number, text in enumerate(("{nope", '{"a": 1}'), 1):
        favorites.write_text(text, encoding="utf-8")
        set_favorite(path, favorite=True)
        assert json.loads(favorites.read_text()) == [path.name]
        suffix = ".bad" if number == 1 else f".bad{number}"
        kept = favorites.with_name(favorites.name + suffix)
        assert kept.read_text() == text


def test_favorites_that_cannot_be_read_now_are_left_alone(
    content: Content, tmp_path: Path
) -> None:
    """A favorites file that exists but cannot be opened is not rewritten."""
    path, _ = saved_data(content, tmp_path, streamed(content, 13))
    # A folder in its place: reading it is an OSError, not a parse error.
    (tmp_path / "favorites.json").mkdir()
    set_favorite(path, favorite=True)
    assert (tmp_path / "favorites.json").is_dir()


def test_old_settings_files_keep_what_still_fits(tmp_path: Path) -> None:
    """An entry the game does not know or accept costs only that entry."""
    file = tmp_path / "settings.json"
    file.write_text(
        json.dumps({
            "window_width": 900,
            "volume_of_the_past": 3,
            "master_volume": 500,
            "player_name": "Zed",
            "fullscreen": False,
            "gui_size": 18,
        }),
        encoding="utf-8",
    )
    settings = load_settings(DATA_DIR, file)
    assert settings.window_width == WIDE
    assert settings.player_name == "Zed"
    assert settings.master_volume == SAFE_VOLUME
    assert settings.gui_scale is not None


def test_a_settings_file_that_is_not_an_object_gives_the_defaults(
    tmp_path: Path,
) -> None:
    """Junk settings are ignored altogether."""
    file = tmp_path / "settings.json"
    file.write_text("[1, 2]", encoding="utf-8")
    assert load_settings(DATA_DIR, file).player_name == "Player"


def test_a_stack_on_the_cursor_is_not_lost_by_saving(content: Content) -> None:
    """An autosave while an item is being dragged keeps the item."""
    inventory = Inventory(content.game.inventory.size)
    inventory.cursor = ItemStack(content.items["iron_pickaxe"], 1, 7)
    data = inventory_to_json(inventory)
    again = inventory_from_json(data, content.items, len(inventory))
    assert again.cursor is not None
    assert (
        again.cursor.item.name,
        again.cursor.amount,
        again.cursor.wear,
    ) == (
        "iron_pickaxe",
        1,
        7,
    )
    # A save from before the cursor was kept has none, and so does an
    # empty hand.
    assert "cursor" not in inventory_to_json(
        Inventory(content.game.inventory.size)
    )
    del data["cursor"]
    assert (
        inventory_from_json(data, content.items, len(inventory)).cursor is None
    )
