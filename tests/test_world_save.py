# Copyright (c) 2026 Schunche
"""Saving and loading worlds with their players' inventories."""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING, cast

import pytest

from sch5n.error.exceptions import ParseError
from sch5n.game.inventory import Inventory, ItemStack
from sch5n.game.mobs import PetState
from sch5n.game.session import Game, GameSetup
from sch5n.game.vitals import MAX_HEALTH, MAX_HUNGER
from sch5n.world.save import (
    SUFFIX,
    delete_world,
    inventory_from_json,
    inventory_to_json,
    list_worlds,
    load_world,
    save_world,
    set_favorite,
    unique_name,
    world_path,
)
from tests.test_session import flat_world

HUNGRY = 4

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content

DIRT_AMOUNT = 12
SELECTED = 3
OLDER = 1_000_000


def test_world_round_trip(tmp_path: Path, content: Content) -> None:
    """Blocks and inventories come back as they were saved."""
    tilemap = flat_world(content)
    tilemap.set(3, 2, content.blocks.id_of("stone"), 1)
    inventory = Inventory(content.game.inventory.size)
    inventory.slots[4] = ItemStack(content.items["dirt_block"], DIRT_AMOUNT)
    inventory.select(SELECTED)
    path = world_path(tmp_path, "My world")
    save_world(path, "My world", tilemap, {"Ann": inventory})

    world = load_world(path, content)
    assert world.name == "My world"
    assert sorted(world.tilemap.iter_tiles()) == sorted(tilemap.iter_tiles())
    loaded = world.inventories["Ann"]
    stack = loaded[4]
    assert stack is not None
    assert stack.item.name == "dirt_block"
    assert stack.amount == DIRT_AMOUNT
    assert loaded.selected == SELECTED


def test_unknown_items_are_dropped(tmp_path: Path, content: Content) -> None:
    """A world from a game that had other items still loads."""
    path = world_path(tmp_path, "old")
    save_world(path, "old", flat_world(content), {})
    data = json.loads(path.read_text(encoding="utf-8"))
    data["inventories"] = {"Ann": {"slots": [["laser", 1], ["dirt_block", 2]]}}
    path.write_text(json.dumps(data), encoding="utf-8")
    inventory = load_world(path, content).inventories["Ann"]
    assert inventory[0] is None
    assert inventory[1] is not None


@pytest.mark.parametrize(
    "text",
    ["", "{}", '{"format": 99}', '{"format": 1, "map": {"0;0": 5}}'],
    ids=["empty", "no format", "newer format", "bad map"],
)
def test_broken_worlds_are_refused(
    tmp_path: Path, content: Content, text: str
) -> None:
    """Files that are not worlds raise a clear error, not a crash."""
    path = tmp_path / f"broken{SUFFIX}"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ParseError):
        load_world(path, content)


def test_listing_and_names(tmp_path: Path, content: Content) -> None:
    """Worlds are listed newest first; names stay unique and file safe."""
    assert list_worlds(tmp_path / "missing") == []
    first = world_path(tmp_path, "First")
    second = world_path(tmp_path, "Second")
    save_world(first, "First", flat_world(content), {})
    save_world(second, "Second", flat_world(content), {})
    os.utime(first, (OLDER, OLDER))
    (tmp_path / f"junk{SUFFIX}").write_text("not json", encoding="utf-8")
    # A file that cannot be read stays in the list, last, marked damaged.
    listed = list_worlds(tmp_path)
    assert [w.name for w in listed] == ["Second", "First", "junk"]
    assert [w.damaged for w in listed] == [False, False, True]

    assert unique_name(tmp_path, "First") == "First 2"
    assert unique_name(tmp_path, "  Third   one ") == "Third one"
    assert world_path(tmp_path, "../../etc/passwd").parent == tmp_path


def test_game_keeps_inventories_of_everyone(content: Content) -> None:
    """Present and departed players' inventories are saved and restored."""
    game = Game(content, flat_world(content), GameSetup(host_player=False))
    here = game.add_player("here")
    gone = game.add_player("gone")
    game.remove_player(gone)
    kept = game.inventories()
    assert set(kept) == {"here", "gone"}
    assert kept["here"] is game.players[here].inventory

    other = Game(content, flat_world(content), GameSetup(host_player=False))
    other.restore_inventories(kept)
    back = other.add_player("gone")
    assert other.players[back].inventory is kept["gone"]


def test_owner_keeps_inventory_when_renamed(
    tmp_path: Path, content: Content
) -> None:
    """A world's owner takes its inventory along to a new name."""
    inventory = Inventory(content.game.inventory.size)
    path = world_path(tmp_path, "Mine")
    save_world(path, "Mine", flat_world(content), {"Old": inventory}, "Old")
    world = load_world(path, content)
    assert world.owner == "Old"
    world.hand_over("New")
    assert world.owner == "New"
    assert set(world.inventories) == {"New"}

    # A name that already has an inventory keeps its own.
    other = Inventory(content.game.inventory.size)
    world.inventories["Guest"] = other
    world.hand_over("Guest")
    assert world.inventories["Guest"] is other
    assert "New" in world.inventories


def test_favorites_come_first_and_survive_saving(
    tmp_path: Path, content: Content
) -> None:
    """A favorite world is listed first, even after it is saved again."""
    for name in ("old", "new"):
        save_world(world_path(tmp_path, name), name, flat_world(content), {})
    os.utime(world_path(tmp_path, "old"), (OLDER, OLDER))
    assert [w.name for w in list_worlds(tmp_path)] == ["new", "old"]

    set_favorite(world_path(tmp_path, "old"), favorite=True)
    save_world(world_path(tmp_path, "old"), "old", flat_world(content), {})
    worlds = list_worlds(tmp_path)
    assert [w.name for w in worlds] == ["old", "new"]
    assert worlds[0].favorite
    assert not worlds[1].favorite

    set_favorite(world_path(tmp_path, "old"), favorite=False)
    assert not any(w.favorite for w in list_worlds(tmp_path))


def test_delete_world(tmp_path: Path, content: Content) -> None:
    """A deleted world is gone from the list. A favorite is refused."""
    path = world_path(tmp_path, "doomed")
    save_world(path, "doomed", flat_world(content), {})
    set_favorite(path, favorite=True)
    with pytest.raises(PermissionError):
        delete_world(path)
    assert path.exists()
    set_favorite(path, favorite=False)
    delete_world(path)
    assert not path.exists()
    assert list_worlds(tmp_path) == []
    delete_world(path)


def test_saved_branches_load_as_sticks(content: Content) -> None:
    """Inventories saved before the rename keep their items."""
    inventory = inventory_from_json(
        {"selected": 0, "slots": [["branch", 7]]}, content.items, 10
    )
    stack = inventory[0]
    assert stack is not None
    assert (stack.item.name, stack.amount) == ("stick", 7)
    slots = cast("list[object]", inventory_to_json(inventory)["slots"])
    assert slots[0] == ["stick", 7]


def test_health_and_hunger_are_saved(tmp_path: Path, content: Content) -> None:
    """Vitals come back with the inventory; old saves start full."""
    inventory = Inventory(content.game.inventory.size)
    inventory.vitals.health = 7
    inventory.vitals.hunger = 3
    path = world_path(tmp_path, "vitals")
    save_world(path, "vitals", flat_world(content), {"Ann": inventory})
    loaded = load_world(path, content).inventories["Ann"]
    assert (loaded.vitals.health, loaded.vitals.hunger) == (7, 3)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["inventories"]["Ann"].update(health=-5, hunger=999)
    path.write_text(json.dumps(data), encoding="utf-8")
    clamped = load_world(path, content).inventories["Ann"].vitals
    assert (clamped.health, clamped.hunger) == (1, MAX_HUNGER)
    data["inventories"]["Ann"].pop("health")
    path.write_text(json.dumps(data), encoding="utf-8")
    assert (
        load_world(path, content).inventories["Ann"].vitals.health
        == MAX_HEALTH
    )


def test_vitals_survive_leaving_the_game(content: Content) -> None:
    """A player who rejoins is as hungry as when leaving."""
    game = Game(content, flat_world(content), GameSetup(host_player=False))
    player_id = game.add_player("ann")
    game.players[player_id].vitals.hunger = HUNGRY
    game.remove_player(player_id)
    again = game.add_player("ann")
    assert game.players[again].vitals.hunger == HUNGRY


def test_chests_are_saved_with_the_world(
    tmp_path: Path, content: Content
) -> None:
    """Chest contents come back, and chests that vanished are not saved."""
    tilemap = flat_world(content)
    chest_id = content.blocks.id_of("chest")
    tilemap.set(2, 9, chest_id)
    game = Game(content, tilemap, GameSetup(seed=1, spawn=(0, 0)))
    chest = game.chest_at(2, 9)
    assert chest is not None
    chest.slots[5] = ItemStack(content.items["stick"], 4)
    gone = game.chest_at(2, 9)
    assert gone is chest
    assert game.chest_at(3, 9) is None
    game.chests[7, 7] = Inventory(27)  # Nothing stands there.
    path = world_path(tmp_path, "boxes")
    save_world(path, "boxes", tilemap, {}, None, game.chest_contents())
    world = load_world(path, content)
    assert set(world.chests) == {(2, 9)}
    stack = world.chests[2, 9][5]
    assert stack is not None
    assert (stack.item.name, stack.amount) == ("stick", 4)
    again = Game(content, world.tilemap, GameSetup(seed=1, spawn=(0, 0)))
    again.chests.update(world.chests)
    reopened = again.chest_at(2, 9)
    assert reopened is not None
    assert reopened[5] is not None


def test_the_time_of_day_is_saved(tmp_path: Path, content: Content) -> None:
    """A world comes back at the moment of the day it was left at."""
    from sch5n.server.server import Server  # ruff: ignore[import-outside-top-level]

    server = Server(content, flat_world(content))
    server.game.set_time(0.9)
    clock = server.game.clock
    path = world_path(tmp_path, "Night")
    server.save(path)
    world = load_world(path, content)
    assert world.clock == clock
    again = Server(content, world.tilemap, clock=world.clock)
    assert again.game.clock == clock


def test_a_clock_out_of_range_comes_back_in_range(content: Content) -> None:
    """Before day 1 (an old `/time add`) or too big to work out is mended."""
    from sch5n.server.server import (  # ruff: ignore[import-outside-top-level]
        MAX_CLOCK,
        Server,
    )

    before = Server(content, flat_world(content), clock=-240000)
    assert before.game.clock == 0
    huge = Server(content, flat_world(content), clock=10**400)
    assert huge.game.clock == MAX_CLOCK
    # The day and night can still be worked out.
    huge.game.sky.now(huge.game.clock, huge.game.config.tick_rate)
    huge.step()


def test_boss_counters_are_saved(tmp_path: Path, content: Content) -> None:
    """The slime count and the night of the last baron come back."""
    path = world_path(tmp_path, "King")
    save_world(
        path, "King", flat_world(content), {}, slime_kills=7, boss_day=3
    )
    world = load_world(path, content)
    assert (world.slime_kills, world.boss_day) == (7, 3)


def test_later_boss_counts_are_saved(tmp_path: Path, content: Content) -> None:
    """The kills towards the later bosses come back; odd values do not."""
    path = world_path(tmp_path, "Counts")
    save_world(
        path,
        "Counts",
        flat_world(content),
        {},
        boss_counts={"frost_warden": 4, "bog_hag": 0},
    )
    world = load_world(path, content)
    assert world.boss_counts == {"frost_warden": 4, "bog_hag": 0}


def test_tamed_wolves_survive_a_save(tmp_path: Path, content: Content) -> None:
    """Pets are written with the world and come back tame."""
    path = world_path(tmp_path, "Pets")
    pet = PetState(10.5, 20.0, 5, sitting=True, baby=100)
    save_world(path, "Pets", flat_world(content), {}, pets=[pet])
    world = load_world(path, content)
    assert world.pets == [pet]
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    game.restore_pets(world.pets)
    (wolf,) = game.mobs.values()
    assert wolf.tamed
    assert wolf.sitting
    assert wolf.baby == 100  # ruff: ignore[magic-value-comparison]
    assert wolf.health == 5  # ruff: ignore[magic-value-comparison]
    assert game.pets() == [pet]


def test_odd_saved_pets_are_skipped(tmp_path: Path, content: Content) -> None:
    """Broken pet entries do not stop a world from loading."""
    path = world_path(tmp_path, "Odd")
    save_world(path, "Odd", flat_world(content), {})
    data = json.loads(path.read_text(encoding="utf-8"))
    data["pets"] = [[1, 2], "x", {"x": 3, "y": 4, "health": 2}]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load_world(path, content).pets == [PetState(3.0, 4.0, 2)]


def test_tool_wear_survives_saving(content: Content) -> None:
    """A worn tool keeps its wear in the saved inventory."""
    inventory = Inventory(10)
    inventory.slots[0] = ItemStack(content.items["iron_axe"], 1, 17)
    inventory.slots[1] = ItemStack(content.items["iron_axe"])
    loaded = inventory_from_json(
        inventory_to_json(inventory), content.items, 10
    )
    first, second = loaded.slots[0], loaded.slots[1]
    assert first is not None
    assert second is not None
    assert (first.wear, second.wear) == (17, 0)


def test_sign_text_survives_saving(content: Content, tmp_path: Path) -> None:
    """Writing on signs is saved and loaded back."""
    path = tmp_path / "signs.json"
    save_world(
        path,
        "Signs",
        flat_world(content),
        {},
        signs={(3, 9): "Mine ahead", (-4, 2): "Home"},
    )
    assert load_world(path, content).signs == {
        (3, 9): "Mine ahead",
        (-4, 2): "Home",
    }


def test_friends_choice_is_remembered(
    tmp_path: Path, content: Content
) -> None:
    """Whether Steam friends may join is saved; older worlds are open."""
    path = world_path(tmp_path, "closed")
    save_world(path, "closed", flat_world(content), {}, friends_open=False)
    assert not load_world(path, content).friends_open
    save_world(path, "closed", flat_world(content), {})
    assert load_world(path, content).friends_open
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["friends_open"]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load_world(path, content).friends_open


@pytest.mark.parametrize(
    ("name", "stem"),
    [
        ("My world", "My world"),
        # Path separators and dots cannot make a path or a dot name.
        ("a/b", "ab"),
        ("a\\b", "ab"),
        ("../x", "x"),
        ("..", "world"),
        (".", "world"),
        ("C:\\evil", "Cevil"),
        # Trailing dots and spaces, which Windows drops, are gone.
        ("name.", "name"),
        ("name. . ", "name"),
        ("   ", "World"),
        # Device names, in any case, with or without a dot after them.
        ("CON", "_CON"),
        ("nul", "_nul"),
        ("Aux.", "_Aux"),
        ("COM1", "_COM1"),
        ("lpt9", "_lpt9"),
        ("COM\u00b9", "_COM\u00b9"),
        ("  prn  ", "_prn"),
        # Names that only look like them stay as they are.
        ("COM0", "COM0"),
        ("COM10", "COM10"),
        ("CONSOLE", "CONSOLE"),
        ("my CON", "my CON"),
    ],
)
def test_a_world_name_maps_to_a_file_name_every_system_accepts(
    tmp_path: Path, name: str, stem: str
) -> None:
    """The mapping alone: no separators, no dot or device names."""
    path = world_path(tmp_path, name)
    assert path == tmp_path / f"{stem}{SUFFIX}"
    assert path.parent == tmp_path
    assert not path.name.startswith(".")
    assert not path.name.removesuffix(SUFFIX).endswith((" ", "."))
    # Every reserved device name is cleared of the extension, as Windows
    # does, and is not one.
    assert path.name.split(".", maxsplit=1)[0].upper() not in {
        "CON",
        "PRN",
        "AUX",
        "NUL",
    }


def test_world_names_that_map_to_one_file_get_numbers(tmp_path: Path) -> None:
    """Two names with one file name never share the file."""
    first = unique_name(tmp_path, "CON")
    world_path(tmp_path, first).write_text("{}", encoding="utf-8")
    second = unique_name(tmp_path, "CON ")
    assert world_path(tmp_path, second) != world_path(tmp_path, first)
