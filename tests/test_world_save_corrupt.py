# Copyright (c) 2026 Schunche
"""Odd, old and corrupt save data, favorites and streamed worlds."""

import json
from typing import TYPE_CHECKING

import pytest

from sch5n.error.exceptions import ParseError
from sch5n.game.config import Difficulty, GameMode
from sch5n.game.effects import EffectKind
from sch5n.game.inventory import Inventory, ItemStack
from sch5n.world import save
from sch5n.world.save import (
    SUFFIX,
    clean_name,
    delete_world,
    inventory_from_json,
    inventory_to_json,
    list_worlds,
    load_world,
    save_world,
    set_favorite,
    world_path,
)
from sch5n.world.terrain import Terrain
from sch5n.world.tilemap import TileMap
from tests.test_session import flat_world

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content

SIZE = 12
AMOUNT = 3
HOME = (4, 5)
DEATH = (-1, 7)
SEED = 99
LONG = 500
HOURS = 7


def written(tmp_path: Path, content: Content, **changes: object) -> Path:
    """Save a flat world, then overwrite top level fields of its file.

    Returns:
        Path: The edited file.

    """
    path = world_path(tmp_path, "w")
    save_world(path, "w", flat_world(content), {})
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(changes)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_user_directory_is_per_user() -> None:
    """Worlds live in a `worlds` folder of the data directory."""
    assert save.user_worlds_dir().name == "worlds"


def test_clean_name() -> None:
    """Names lose extra spaces and are cut short; blank means World."""
    assert clean_name("  a   b ") == "a b"
    assert clean_name("   ") == "World"
    assert len(clean_name("x" * LONG)) == save.MAX_NAME_LENGTH


def test_full_inventory_roundtrip(content: Content) -> None:
    """Worn armor, home, death, waypoints and effects survive."""
    items = content.items
    armor = next((item for item in items if item.spec.armor == "head"), None)
    assert armor is not None
    inventory = Inventory(SIZE)
    inventory.slots[0] = ItemStack(items[armor.name], 1, AMOUNT)
    inventory.armor[0] = ItemStack(armor)
    inventory.home = HOME
    inventory.death = DEATH
    inventory.achievements = {"first"}
    inventory.waypoints = save.waypoints_from_json([[1, 2, "base"]])
    inventory.vitals.effects.apply(next(iter(EffectKind)), HOURS, 1)
    data = json.loads(json.dumps(inventory_to_json(inventory)))
    restored = inventory_from_json(data, items, SIZE)
    assert restored.home == HOME
    assert restored.death == DEATH
    assert restored.armor[0] is not None
    assert restored.slots[0] is not None
    assert restored.slots[0].wear == AMOUNT
    assert restored.waypoints == inventory.waypoints
    assert len(restored.vitals.effects) == 1


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        {"slots": "x"},
        {"slots": [], "crafting": "x"},
    ],
)
def test_bad_inventories_are_refused(content: Content, data: object) -> None:
    """An inventory that is not slots at all raises `ParseError`."""
    with pytest.raises(ParseError):
        inventory_from_json(data, content.items, SIZE)  # type: ignore[arg-type]


def test_a_bad_slot_is_dropped_not_the_inventory(content: Content) -> None:
    """Odd slots become empty; the good ones and the world stay."""
    data = {
        "slots": [
            ["dirt_block", 0],
            ["dirt_block", -1, 0],
            5,
            ["dirt_block", 2, -3],
            "x",
            ["dirt_block", 4],
            ["dirt_block", 6, 1],
        ],
        "cursor": [1, 2, 3, 4],
    }
    inventory = inventory_from_json(data, content.items, SIZE)
    kept = [i for i, slot in enumerate(inventory.slots) if slot is not None]
    assert kept == [5, 6]
    assert inventory.cursor is None
    stack = inventory.slots[6]
    assert stack is not None
    assert (stack.amount, stack.wear) == (6, 1)


def test_odd_extras_are_dropped(content: Content) -> None:
    """Unreadable armor, effects, map data and selection are ignored."""
    data = {
        "slots": [],
        "armor": [["laser", 1], ["dirt_block", 1]],
        "home": "far",
        "death": [1],
        "waypoints": "x",
        "explored": "!!not valid!!",
        "achievements": "x",
        "effects": [["nope", 1, 1], ["x"], 5, "bad"],
        "selected": "two",
    }
    inventory = inventory_from_json(data, content.items, SIZE)
    assert inventory.home is None
    assert inventory.death is None
    assert inventory.selected == 0
    assert not inventory.waypoints
    assert not inventory.vitals.effects
    # A non list effects value is skipped, not an error.
    data["effects"] = "x"
    data["armor"] = "x"
    inventory_from_json(data, content.items, SIZE)


def test_big_crafting_grid_is_kept(content: Content) -> None:
    """A saved grid larger than the default makes the grid bigger."""
    items = content.items
    dirt = items["dirt_block"]
    saved = Inventory(SIZE)
    saved.resize_crafting(save.MAX_CRAFTING_SIDE)
    saved.crafting[-1] = ItemStack(dirt)
    restored = inventory_from_json(inventory_to_json(saved), items, SIZE)
    assert restored.crafting_side == save.MAX_CRAFTING_SIDE
    assert restored.crafting[-1] is not None


def test_world_modes_and_unknown_values(
    tmp_path: Path, content: Content
) -> None:
    """Unknown mode or difficulty fall back to survival and normal."""
    path = written(tmp_path, content, mode="weird", difficulty="weird")
    worlds = list_worlds(tmp_path)
    assert worlds[0].mode is GameMode.SURVIVAL
    assert worlds[0].difficulty is Difficulty.NORMAL
    loaded = load_world(path, content)
    assert loaded.mode is GameMode.SURVIVAL
    assert loaded.difficulty is Difficulty.NORMAL


def test_unreadable_listings_are_marked_damaged(tmp_path: Path) -> None:
    """Files that cannot be read are listed as damaged, by file name.

    A file whose name is not text is left out of the list.
    """
    (tmp_path / f"a{SUFFIX}").write_text("[]", encoding="utf-8")
    (tmp_path / f"b{SUFFIX}").write_text('{"name": 5}', encoding="utf-8")
    (tmp_path / f"c{SUFFIX}").write_bytes(b"\xff\xfe")
    worlds = list_worlds(tmp_path)
    assert sorted(w.name for w in worlds) == ["a", "c"]
    assert all(w.damaged for w in worlds)


@pytest.mark.parametrize(
    "text", ["not json", '{"a": 1}', "[1, 2]", '"x"', "[1]"]
)
def test_corrupt_favorites_are_ignored(tmp_path: Path, text: str) -> None:
    """A broken favorites file means no favorites, not a crash."""
    (tmp_path / save.FAVORITES_FILE).write_text(text, encoding="utf-8")
    path = tmp_path / f"w{SUFFIX}"
    path.write_text("{}", encoding="utf-8")
    delete_world(path)
    assert not path.exists()


def test_favorite_can_be_removed_and_blocks_delete(tmp_path: Path) -> None:
    """Unfavoriting makes a world deletable again."""
    path = tmp_path / "sub" / f"w{SUFFIX}"
    set_favorite(path, favorite=True)
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(PermissionError):
        delete_world(path)
    set_favorite(path, favorite=False)
    delete_world(path)
    assert not path.exists()


@pytest.mark.parametrize(
    "changes",
    [
        {"inventories": []},
        {"format": "1"},
    ],
)
def test_bad_world_fields(
    tmp_path: Path, content: Content, changes: dict[str, object]
) -> None:
    """A wrong typed field is a parse error."""
    path = written(tmp_path, content, **changes)
    with pytest.raises(ParseError):
        load_world(path, content)


def test_unreadable_file_is_a_parse_error(
    tmp_path: Path, content: Content
) -> None:
    """A missing file or bad bytes raise `ParseError`."""
    with pytest.raises(ParseError):
        load_world(tmp_path / "missing.json", content)
    bad = tmp_path / "bad.json"
    bad.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(ParseError):
        load_world(bad, content)


def test_odd_chests_signs_and_pets_are_skipped(
    tmp_path: Path, content: Content
) -> None:
    """Corrupt chests, signs and tile coordinates never stop a load."""
    path = written(
        tmp_path,
        content,
        chests={"1;2": 5, "x;y": {"slots": []}, "3;4": {"slots": [None]}},
        signs={"1;2": "hi", "bad": "x", "1;3": 5, "-1;-2": "neg"},
        pets=["x", {"x": "a", "y": 1}],
        rally="far",
    )
    world = load_world(path, content)
    assert list(world.chests) == [(3, 4)]
    assert world.signs == {(1, 2): "hi", (-1, -2): "neg"}
    assert not world.pets
    assert world.rally is None


def test_pets_at_impossible_places_are_skipped(
    tmp_path: Path, content: Content
) -> None:
    """A wolf at NaN, infinity or a huge distance would crash the game."""
    path = tmp_path / "w.world.json"
    save_world(path, "w", flat_world(content), {})
    data = json.loads(path.read_text())
    data["pets"] = [
        {"x": float("nan"), "y": 1, "health": 5},
        {"x": 1, "y": float("inf"), "health": 5},
        {"x": 1e300, "y": 1, "health": 5},
        {"x": True, "y": 1, "health": 5},
        {"x": 10, "y": -20.5, "health": 5},
    ]
    path.write_text(json.dumps(data))
    pets = load_world(path, content).pets
    assert [(pet.x, pet.y) for pet in pets] == [(10, -20.5)]


def test_streamed_world_roundtrip(tmp_path: Path, content: Content) -> None:
    """A world with terrain saves its seed and chunks, not tiles."""
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, SEED)
    tilemap.ensure(0, 0)
    path = world_path(tmp_path, "wild")
    save_world(path, "wild", tilemap, {})
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["map"] == {}
    assert data["terrain"]["seed"] == SEED
    world = load_world(path, content)
    assert world.tilemap.terrain is not None
    assert world.tilemap.terrain.seed == SEED
