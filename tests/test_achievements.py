# Copyright (c) 2026 Schunche
"""Achievements: the data, the triggers, saving, the server and the screens."""
# ruff: file-ignore[private-member-access]

from __future__ import annotations

import json
from dataclasses import replace
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import glfw
import moderngl
import numpy as np
import pytest

from sch5n.client import keys
from sch5n.client.achievements import (
    BACKLOG_SECONDS,
    FADE_SECONDS,
    HIDDEN_HINT,
    HIDDEN_TITLE,
    TOAST_ICON,
    TOAST_SECONDS,
    ToastQueue,
    draw_toast,
)
from sch5n.client.app import App, Options
from sch5n.client.scenes.achievements import (
    DESCRIPTION_SIZE,
    HIDDEN_NOTE,
    ROW_HEIGHT,
    AchievementsScene,
)
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.scenes.play import PlayScene
from sch5n.client.scenes.settings import SettingsScene
from sch5n.client.ui import PANEL_PAD
from sch5n.client.window import (
    KeyEvent,
    MouseButtonEvent,
    ScrollEvent,
    WindowError,
)
from sch5n.game.achievements import (
    AchievementDef,
    Secrecy,
    TriggerKind,
    any_hidden,
    load_achievements,
    visible,
)
from sch5n.game.chat import ChatKind
from sch5n.game.crafting import craft, craft_all, fill_recipe
from sch5n.game.inventory import Inventory, ItemStack
from sch5n.game.mobs import KINDS, Mob
from sch5n.game.projectiles import Projectile
from sch5n.game.session import ACHIEVEMENT_EVERY, Game, GameSetup, TickInput
from sch5n.i18n import set_language, tr
from sch5n.net.client import ClientSession, SessionState
from sch5n.net.connection import LocalConnection
from sch5n.net.protocol import (
    PROTOCOL_VERSION,
    AchievementState,
    decode_server_message,
    encode,
)
from sch5n.server.server import Server
from sch5n.world.save import (
    inventory_from_json,
    inventory_to_json,
    load_world,
    save_world,
    world_path,
)
from sch5n.world.terrain import BASE, BOTTOM, FLOOR_ROWS
from tests.test_session import flat_world

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from pydantic import BaseModel

    from sch5n.game.content import Content

FIRST_VERSION = 24
"""The protocol version that brought achievements."""
MIN_ACHIEVEMENTS = 20
MIN_SECRETS = 3
MIN_HIDDEN = 5
MAX_ACHIEVEMENTS = 34
TILE = 32
GROUND = 10 * TILE
"""World y of the top of `flat_world`."""
LOOK_TICKS = ACHIEVEMENT_EVERY + 1
"""Enough ticks for the session to look at what a player carries."""
SETUP = GameSetup(seed=1, spawn=(0, 0))
HAND = 9
"""A hotbar slot that starts empty."""
PLANKS = 4
SWING_TICKS = 200
MOB_ID = 100
"""Apart from the ids the game gives the creatures it spawns."""
NIGHT_TICKS = 6000
WARMUP_TICKS = 30
DEEP = 200
"""Tiles below the surface, deeper than any achievement asks for."""
LONG_FALL = 20
"""Tiles, a fall that hurts a lot but can be lived through."""
DEADLY_FALL = 40
"""Tiles, a fall nobody lives through."""
FALL_TICKS = 150
"""Enough ticks to fall that far and land."""
HIDDEN_EVENTS = (
    (TriggerKind.DIE, ""),
    (TriggerKind.KILL_BOSS, ""),
    (TriggerKind.DEPTH, ""),
    (TriggerKind.OBTAIN, "obsidian"),
    (TriggerKind.FALL, ""),
    (TriggerKind.KILL, "rabbit"),
    (TriggerKind.KILL, "frost_warden"),
    (TriggerKind.KILL, "dune_pharaoh"),
    (TriggerKind.KILL, "bog_hag"),
    (TriggerKind.KILL, "abyss_wyrm"),
)
"""Events that unlock every hidden achievement, as `Game.achieve` takes
them: the kind and the subject."""
STARVING = 1
SIZE = (800, 600)


def with_achievements(content: Content, *specs: dict[str, object]) -> Content:
    """Make content that lists only the given achievements.

    Each spec is a trigger; ids, titles and the rest are made up.

    Returns:
        Content: The content with those achievements.

    """
    return replace(
        content,
        achievements=tuple(
            AchievementDef.model_validate({
                "id": f"test_{index}",
                "title": f"Test {index}",
                "description": "A test.",
                "icon": "stick",
                "trigger": trigger,
            })
            for index, trigger in enumerate(specs)
        ),
    )


def make_game(content: Content) -> Game:
    """Start a survival game on flat ground, with its player standing.

    Returns:
        Game: The game.

    """
    game = Game(content, flat_world(content), SETUP)
    game.tick(TickInput())
    return game


def have(game: Game) -> set[str]:
    """Collect the achievements of the first player.

    Returns:
        set[str]: Their ids.

    """
    return set(game.player.inventory.achievements)


def run(game: Game, ticks: int, inp: TickInput | None = None) -> None:
    """Advance the game with the same input every tick."""
    for _ in range(ticks):
        game.tick(inp or TickInput())


def hold(game: Game, content: Content, name: str, amount: int = 1) -> None:
    """Put an item in the hotbar and select it."""
    game.inventory.slots[2] = ItemStack(content.items[name], amount)
    game.inventory.select(2)


# The data.


def test_the_data_file_is_valid(content: Content) -> None:
    """Between 20 and 26 achievements, each unique, using every trigger."""
    found = content.achievements
    assert MIN_ACHIEVEMENTS <= len(found) <= MAX_ACHIEVEMENTS
    assert len({a.id for a in found}) == len(found)
    assert len({a.title for a in found}) == len(found)
    assert all(a.title and a.description for a in found)
    assert all(a.icon in content.items for a in found)
    assert {a.trigger.kind for a in found} == set(TriggerKind)


def test_secrecy_is_in_the_data(content: Content) -> None:
    """Some are secret, some hidden, and most say everything."""
    levels = {
        level: {a.id for a in content.achievements if a.secrecy is level}
        for level in Secrecy
    }
    assert len(levels[Secrecy.VEILED]) >= MIN_SECRETS
    assert len(levels[Secrecy.HIDDEN]) >= MIN_HIDDEN
    assert len(levels[Secrecy.OPEN]) > len(levels[Secrecy.HIDDEN])
    assert {"treasure_hunter", "lights_out", "good_dog"} <= levels[
        Secrecy.VEILED
    ]
    assert {"hats_off", "oops"} <= levels[Secrecy.HIDDEN]


def test_the_floor_of_the_world_can_be_reached(content: Content) -> None:
    """The deepest depth asked for is where the lowest floor row stands."""
    deepest = max(
        a.trigger.amount
        for a in content.achievements
        if a.trigger.kind is TriggerKind.DEPTH
    )
    assert deepest <= BOTTOM - FLOOR_ROWS[1] - BASE


def test_what_is_asked_for_can_be_done(content: Content) -> None:
    """Crafted items have recipes, placed blocks have items and so on."""
    results = {recipe.result.item for recipe in content.recipes}
    placed = {item.spec.places for item in content.items}
    for achievement in content.achievements:
        trigger = achievement.trigger
        if trigger.kind is TriggerKind.CRAFT:
            assert set(trigger.target) <= results, achievement.id
        if trigger.kind is TriggerKind.PLACE:
            assert set(trigger.target) <= placed, achievement.id
        if trigger.kind is TriggerKind.EAT:
            assert all(
                content.items[name].spec.food for name in trigger.target
            )


def write(path: Path, *achievements: dict[str, object]) -> Path:
    """Write an achievements file.

    Returns:
        Path: The file.

    """
    path.write_text(
        json.dumps({"achievements": list(achievements)}), encoding="utf-8"
    )
    return path


def entry(
    trigger: dict[str, object], name: str = "one", icon: str = "stick"
) -> dict[str, object]:
    """Describe an achievement for `write`.

    Returns:
        dict[str, object]: The entry.

    """
    return {
        "id": name,
        "title": "One",
        "description": "First.",
        "icon": icon,
        "trigger": trigger,
    }


@pytest.mark.parametrize(
    "bad",
    [
        entry({"kind": "obtain", "target": "no_such_item"}),
        entry({"kind": "place", "target": "no_such_block"}),
        entry({"kind": "kill", "target": "no_such_creature"}),
        entry({"kind": "obtain", "target": "stick"}, icon="no_such_item"),
        entry({"kind": "obtain"}),
        entry({"kind": "depth"}),
        entry({"kind": "fall"}),
        entry({"kind": "nonsense"}),
        {**entry({"kind": "die"}), "secrecy": "very"},
        {**entry({"kind": "die"}), "secret": True},
    ],
)
def test_bad_data_is_refused(
    bad: dict[str, object], content: Content, tmp_path: Path
) -> None:
    """Unknown names, missing targets and unknown kinds do not load."""
    with pytest.raises(ValueError, match=r"."):
        load_achievements(
            write(tmp_path / "a.json", bad), content.blocks, content.items
        )


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ({}, Secrecy.OPEN),
        ({"secrecy": "none"}, Secrecy.OPEN),
        ({"secrecy": "secret"}, Secrecy.VEILED),
        ({"secrecy": "hidden"}, Secrecy.HIDDEN),
    ],
)
def test_secrecy_defaults_to_none(
    written: dict[str, object],
    expected: Secrecy,
    content: Content,
    tmp_path: Path,
) -> None:
    """A missing `secrecy` is the same as `none`; the other levels load."""
    path = write(tmp_path / "a.json", {**entry({"kind": "die"}), **written})
    (found,) = load_achievements(path, content.blocks, content.items)
    assert found.secrecy is expected


def test_only_unlocked_hidden_ones_are_listed(content: Content) -> None:
    """Hidden ones join the list once the player has them."""
    found = content.achievements
    hidden = {a.id for a in found if a.secrecy is Secrecy.HIDDEN}
    assert any_hidden(found, set())
    assert {a.id for a in visible(found, set())} == {
        a.id for a in found
    } - hidden
    some = {min(hidden)}
    assert {a.id for a in visible(found, some)} == {
        a.id for a in visible(found, set())
    } | some
    assert any_hidden(found, some)
    assert not any_hidden(found, hidden)
    assert [a.id for a in visible(found, hidden)] == [a.id for a in found]


def test_duplicate_ids_are_refused(content: Content, tmp_path: Path) -> None:
    """Two achievements may not share an id."""
    good = entry({"kind": "die"})
    with pytest.raises(ValueError, match="Duplicate"):
        load_achievements(
            write(tmp_path / "a.json", good, good),
            content.blocks,
            content.items,
        )


def test_a_single_name_is_a_list_of_one(
    content: Content, tmp_path: Path
) -> None:
    """`"target": "stick"` and `"target": ["stick"]` mean the same."""
    path = write(
        tmp_path / "a.json",
        entry({"kind": "obtain", "target": "stick"}, "a"),
        entry({"kind": "obtain", "target": ["stick"]}, "b"),
    )
    first, second = load_achievements(path, content.blocks, content.items)
    assert first.trigger == second.trigger
    assert first.trigger.target == ("stick",)


# Each trigger.


def test_obtain_counts_however_the_item_arrived(content: Content) -> None:
    """Having the item is enough: picked up, crafted, smelted or given."""
    game = make_game(
        with_achievements(content, {"kind": "obtain", "target": "oak_log"})
    )
    run(game, LOOK_TICKS)
    assert not have(game)
    game.inventory.add(ItemStack(game.content.items["oak_log"]))
    run(game, LOOK_TICKS)
    assert have(game) == {"test_0"}


def test_obtain_notices_a_pickup(content: Content) -> None:
    """An item that drops and is picked up unlocks it too."""
    game = make_game(
        with_achievements(content, {"kind": "obtain", "target": "dirt_block"})
    )
    run(game, SWING_TICKS, TickInput(use=True, target=(1, 10)))
    run(game, SWING_TICKS)
    assert have(game) == {"test_0"}


def test_obtain_notices_the_cursor_and_the_grid(content: Content) -> None:
    """Items in the hand or in the crafting grid count."""
    game = make_game(
        with_achievements(
            content,
            {"kind": "obtain", "target": "stick"},
            {"kind": "obtain", "target": "leaf"},
        )
    )
    game.inventory.cursor = ItemStack(game.content.items["stick"])
    game.inventory.crafting[0] = ItemStack(game.content.items["leaf"])
    run(game, LOOK_TICKS)
    assert have(game) == {"test_0", "test_1"}


def test_craft_fires_for_the_crafting_grid(content: Content) -> None:
    """Making an item in the grid unlocks a craft achievement, once."""
    game = make_game(
        with_achievements(
            content, {"kind": "craft", "target": "crafting_bench"}
        )
    )
    inventory = game.inventory
    index = next(
        i
        for i, r in enumerate(content.recipes)
        if r.result.item == "crafting_bench"
    )
    inventory.add(ItemStack(content.items["oak_planks"], PLANKS))
    assert fill_recipe(inventory, content, index)
    run(game, 1)
    assert not have(game)
    assert craft(inventory, content)
    run(game, 1)
    assert have(game) == {"test_0"}


def test_craft_all_counts_too(content: Content) -> None:
    """Shift clicking the result counts as crafting."""
    game = make_game(
        with_achievements(content, {"kind": "craft", "target": "oak_planks"})
    )
    inventory = game.inventory
    index = next(
        i
        for i, r in enumerate(content.recipes)
        if r.result.item == "oak_planks"
    )
    inventory.add(ItemStack(content.items["oak_log"]))
    assert fill_recipe(inventory, content, index)
    craft_all(inventory, content)
    run(game, 1)
    assert have(game) == {"test_0"}


def test_having_an_item_is_not_crafting_it(content: Content) -> None:
    """A craft achievement waits for the grid, not for the item."""
    game = make_game(
        with_achievements(content, {"kind": "craft", "target": "oak_planks"})
    )
    game.inventory.add(ItemStack(content.items["oak_planks"]))
    run(game, LOOK_TICKS)
    assert not have(game)


def test_break_fires_for_tools_and_hands(content: Content) -> None:
    """Breaking a block with a tool, or taking a plant by hand, counts."""
    game = make_game(
        with_achievements(
            content,
            {"kind": "break", "target": "stone"},
            {"kind": "break", "target": ["wheat_ripe", "carrot_ripe"]},
        )
    )
    game.tilemap.set(2, 10, content.blocks.id_of("stone"))
    run(game, SWING_TICKS, TickInput(use=True, target=(2, 10)))
    assert have(game) == {"test_0"}
    game.tilemap.set(4, 9, content.blocks.id_of("wheat_ripe"))
    game.inventory.select(HAND)
    run(game, WARMUP_TICKS, TickInput(use=True, target=(4, 9)))
    assert have(game) == {"test_0", "test_1"}


def test_breaking_another_block_does_not_fire(content: Content) -> None:
    """Only the named blocks count."""
    game = make_game(
        with_achievements(content, {"kind": "break", "target": "stone"})
    )
    run(game, SWING_TICKS, TickInput(use=True, target=(1, 10)))
    assert not have(game)


def test_place_fires_for_blocks_and_beds(content: Content) -> None:
    """Putting a block, or a two tile bed, down counts."""
    game = make_game(
        with_achievements(
            content,
            {"kind": "place", "target": "torch"},
            {"kind": "place", "target": "bed"},
        )
    )
    hold(game, content, "torch", 2)
    run(game, WARMUP_TICKS, TickInput(place=True, target=(3, 9)))
    assert have(game) == {"test_0"}
    hold(game, content, "bed")
    run(game, WARMUP_TICKS, TickInput(place=True, target=(-4, 9)))
    assert have(game) == {"test_0", "test_1"}


def test_kill_fires_for_the_swinging_player(content: Content) -> None:
    """A creature killed with a blade counts, and only the named kind."""
    game = make_game(
        with_achievements(
            content,
            {"kind": "kill", "target": "slime"},
            {"kind": "kill", "target": "zombie"},
        )
    )
    player = game.player
    player.inventory.slots[player.inventory.selected] = ItemStack(
        content.items["iron_sword"]
    )
    slime = Mob(KINDS["slime"], (2 * TILE, GROUND - KINDS["slime"].size[1]))
    game.mobs[MOB_ID] = slime
    for _ in range(SWING_TICKS):
        if not game.mobs:
            break
        tile = (int(slime.body.center[0] // TILE), 9)
        game.tick(TickInput(use=True, target=tile))
    assert not game.mobs
    assert have(game) == {"test_0"}


def test_kill_fires_for_arrows(content: Content) -> None:
    """The player who shot the arrow gets the credit."""
    game = make_game(
        with_achievements(content, {"kind": "kill", "target": "slime"})
    )
    slime = Mob(KINDS["slime"], (5 * TILE, GROUND - KINDS["slime"].size[1]))
    game.mobs[MOB_ID] = slime
    x, y = slime.body.center
    game.projectiles[0] = Projectile(
        "arrow", x - 3, y, 3.0, 0.0, 1000, hostile=False, shooter=game.player
    )
    run(game, 10)
    assert not game.mobs
    assert have(game) == {"test_0"}


def test_a_creature_that_dies_alone_gives_no_credit(content: Content) -> None:
    """An arrow with nobody behind it, or a fall, unlocks nothing."""
    game = make_game(
        with_achievements(content, {"kind": "kill", "target": "slime"})
    )
    slime = Mob(KINDS["slime"], (5 * TILE, GROUND - KINDS["slime"].size[1]))
    game.mobs[MOB_ID] = slime
    x, y = slime.body.center
    game.projectiles[0] = Projectile(
        "arrow", x - 3, y, 3.0, 0.0, 1000, hostile=False
    )
    run(game, 10)
    assert not game.mobs
    assert not have(game)


def test_kill_boss_fires_for_any_boss(content: Content) -> None:
    """Killing a boss counts, killing a slime does not."""
    game = make_game(with_achievements(content, {"kind": "kill_boss"}))
    player = game.player
    player.inventory.slots[player.inventory.selected] = ItemStack(
        content.items["iron_sword"]
    )
    boss = Mob(
        KINDS["slime_baron"], (2 * TILE, GROUND - KINDS["slime_baron"].size[1])
    )
    boss.health = 1
    game.mobs[MOB_ID] = boss
    game.set_time(0.0)  # by day a creature fades away before it is hit
    for _ in range(SWING_TICKS):
        if boss not in game.mobs.values():
            break
        tile = (int(boss.body.center[0] // TILE), 9)
        game.tick(TickInput(use=True, target=tile))
    assert boss not in game.mobs.values()
    assert have(game) == {"test_0"}


def test_eat_fires_for_food_only(content: Content) -> None:
    """Eating anything counts, and a named food counts when it is eaten."""
    game = make_game(
        with_achievements(
            content,
            {"kind": "eat"},
            {"kind": "eat", "target": "bread"},
        )
    )
    game.player.vitals.hunger = STARVING
    hold(game, content, "apple")
    run(game, WARMUP_TICKS * 2, TickInput(use=True, target=(3, 9)))
    assert have(game) == {"test_0"}


def test_sleep_fires_when_lying_down(content: Content) -> None:
    """Visiting a bed by day does nothing; lying in it at night counts."""
    game = make_game(with_achievements(content, {"kind": "sleep"}))
    player = game.player
    bed = (int(player.body.x // TILE) + 1, 9)
    game.tilemap.set(*bed, content.blocks.id_of("bed"))
    assert game.sleep_in(player, bed)
    assert not have(game)
    game.ticks = NIGHT_TICKS * 2
    game.set_time(0.0)
    assert game.sleep_in(player, bed)
    assert player.sleeping
    assert have(game) == {"test_0"}


def test_depth_fires_far_enough_below_the_surface(content: Content) -> None:
    """Being deep enough counts; the surface does not."""
    game = make_game(
        with_achievements(content, {"kind": "depth", "amount": DEEP // 2})
    )
    run(game, LOOK_TICKS)
    assert not have(game)
    game.surface = game.player.body.y - DEEP * TILE
    run(game, LOOK_TICKS)
    assert have(game) == {"test_0"}


def test_die_fires_when_health_runs_out(content: Content) -> None:
    """Being hurt, but surviving, does not count; dying does."""
    game = make_game(with_achievements(content, {"kind": "die"}))
    game.hurt_player(game.player, 1, "was scratched")
    assert not have(game)
    game.hurt_player(game.player, 1000, "fell from a high place")
    assert have(game) == {"test_0"}


def test_tame_fires_when_a_wolf_is_won_over(content: Content) -> None:
    """Feeding a wild wolf raw meat tames it."""
    game = make_game(with_achievements(content, {"kind": "tame"}))
    wolf = Mob(KINDS["wolf"], (3 * TILE, GROUND - KINDS["wolf"].size[1]))
    game.mobs[MOB_ID] = wolf
    hold(game, content, "raw_meat", 2)
    run(game, 60, TickInput(place=True, target=(3, 9)))
    assert wolf.tamed
    assert have(game) == {"test_0"}


def drop_from(game: Game, tiles: int) -> None:
    """Hang the player in the air above the ground and let go."""
    body = game.player.body
    body.y = GROUND - body.h - tiles * TILE
    body.vy = 0.0


def test_fall_fires_for_a_long_fall_that_is_lived_through(
    content: Content,
) -> None:
    """A short fall does not count; a long one does, and it hurts."""
    game = make_game(
        with_achievements(content, {"kind": "fall", "amount": LONG_FALL})
    )
    drop_from(game, LONG_FALL // 2)
    run(game, FALL_TICKS)
    assert not have(game)
    health = game.player.vitals.health
    drop_from(game, LONG_FALL + 2)
    run(game, FALL_TICKS)
    assert have(game) == {"test_0"}
    assert game.player.vitals.health < health


def test_a_fall_that_kills_is_not_survived(content: Content) -> None:
    """Dying of it counts as dying, and as nothing else."""
    game = make_game(
        with_achievements(
            content, {"kind": "fall", "amount": LONG_FALL}, {"kind": "die"}
        )
    )
    drop_from(game, DEADLY_FALL)
    run(game, FALL_TICKS)
    assert have(game) == {"test_1"}


# Unlocking.


def test_an_achievement_unlocks_once(content: Content) -> None:
    """Doing it again unlocks, announces and reports nothing more."""
    game = make_game(
        with_achievements(content, {"kind": "obtain", "target": "stick"})
    )
    game.inventory.add(ItemStack(game.content.items["stick"]))
    run(game, LOOK_TICKS)
    run(game, LOOK_TICKS * 2)
    game.achieve(game.player, TriggerKind.OBTAIN, "stick")
    assert have(game) == {"test_0"}
    assert [a.id for _, a in game.unlocks] == ["test_0"]
    unlocked = [t for t in game.announcements if "unlocked" in t]
    assert unlocked == ["A player unlocked {achievement:test_0}"]


def test_each_player_has_their_own(content: Content) -> None:
    """One player's unlock leaves the other's list alone."""
    game = Game(
        with_achievements(content, {"kind": "die"}),
        flat_world(content),
        GameSetup(host_player=False),
    )
    first, second = game.add_player("ann"), game.add_player("bob")
    game.hurt_player(game.players[first], 1000, "fell")
    assert game.players[first].inventory.achievements == {"test_0"}
    assert not game.players[second].inventory.achievements
    assert game.announcements == [
        "ann fell",
        "ann unlocked {achievement:test_0}",
    ]


def test_a_returning_player_keeps_them(content: Content) -> None:
    """Leaving and coming back keeps the unlocked achievements."""
    game = Game(
        with_achievements(content, {"kind": "die"}),
        flat_world(content),
        GameSetup(host_player=False),
    )
    player_id = game.add_player("ann")
    game.hurt_player(game.players[player_id], 1000, "fell")
    game.remove_player(player_id)
    again = game.add_player("ann")
    assert game.players[again].inventory.achievements == {"test_0"}


# Saving.


def test_unlocks_are_saved_and_loaded(content: Content) -> None:
    """An inventory keeps its achievements through JSON."""
    inventory = Inventory(content.game.inventory.size)
    inventory.achievements = {"rock_collector", "oops"}
    data = inventory_to_json(inventory)
    assert data["achievements"] == ["oops", "rock_collector"]
    again = inventory_from_json(data, content.items, len(inventory))
    assert again.achievements == {"rock_collector", "oops"}


def test_a_world_keeps_each_players_unlocks(
    content: Content, tmp_path: Path
) -> None:
    """Saving a world file and loading it gives every player theirs."""
    ann, bob = (Inventory(content.game.inventory.size) for _ in range(2))
    ann.achievements = {"rock_collector"}
    path = world_path(tmp_path, "w")
    save_world(path, "w", flat_world(content), {"ann": ann, "bob": bob})
    world = load_world(path, content)
    assert world.inventories["ann"].achievements == {"rock_collector"}
    assert world.inventories["bob"].achievements == set()
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert "achievements" not in on_disk["inventories"]["bob"]


def test_old_worlds_and_junk_still_load(content: Content) -> None:
    """A world saved before achievements, or with a damaged list, loads."""
    old = inventory_to_json(Inventory(content.game.inventory.size))
    assert "achievements" not in old
    loaded = inventory_from_json(
        old, content.items, content.game.inventory.size
    )
    assert loaded.achievements == set()
    old["achievements"] = ["rock_collector", 3, None, ["x"]]
    loaded = inventory_from_json(
        old, content.items, content.game.inventory.size
    )
    assert loaded.achievements == {"rock_collector"}
    old["achievements"] = "rock_collector"
    loaded = inventory_from_json(
        old, content.items, content.game.inventory.size
    )
    assert loaded.achievements == set()


def test_achievements_saved_under_old_ids_keep_their_unlock(
    content: Content,
) -> None:
    """Worlds from before the renames still have what was unlocked."""
    data = inventory_to_json(Inventory(content.game.inventory.size))
    data["achievements"] = [
        "stone_age",
        "getting_wood",
        "king_of_slimes",
        "oops",
    ]
    loaded = inventory_from_json(
        data, content.items, content.game.inventory.size
    )
    assert loaded.achievements == {
        "rock_collector",
        "first_log",
        "hats_off",
        "oops",
    }
    assert loaded.achievements <= {a.id for a in content.achievements}


def test_a_game_saves_what_its_players_unlocked(
    content: Content, tmp_path: Path
) -> None:
    """The inventories a game hands to a save carry the achievements."""
    game = Game(
        with_achievements(content, {"kind": "die"}),
        flat_world(content),
        GameSetup(host_player=False),
    )
    game.hurt_player(game.players[game.add_player("ann")], 1000, "fell")
    path = world_path(tmp_path, "w")
    save_world(path, "w", game.tilemap, game.inventories())
    world = load_world(path, content)
    assert world.inventories["ann"].achievements == {"test_0"}


# The server and the client.


def join(server: Server, content: Content, name: str) -> ClientSession:
    """Connect a client in memory and let the server welcome it.

    Returns:
        ClientSession: The joined session.

    """
    session = ClientSession(server.connect_local(), content, name)
    server.step()
    session.poll()
    assert session.state is SessionState.PLAYING
    return session


def step(
    server: Server, sessions: list[ClientSession], ticks: int = 1
) -> None:
    """Run the server and let every client take in the result."""
    for _ in range(ticks):
        server.step()
        for session in sessions:
            session.poll()


def test_the_message_round_trips() -> None:
    """The new message survives encoding, and the version moved on."""
    message = AchievementState(unlocked=["a", "b"], fresh=["b"])
    assert decode_server_message(encode(message)) == message
    assert PROTOCOL_VERSION >= FIRST_VERSION


def test_the_owner_hears_of_it_and_everyone_reads_it(
    content: Content,
) -> None:
    """The unlock goes to its owner; the chat tells everybody."""
    shown = with_achievements(content, {"kind": "obtain", "target": "stick"})
    server = Server(shown, flat_world(shown), SETUP, name="test")
    alice, bob = join(server, shown, "alice"), join(server, shown, "bob")
    assert alice.achievements == set()
    ann = next(p for p in server.game.players.values() if p.name == "alice")
    ann.inventory.add(ItemStack(shown.items["stick"]))
    step(server, [alice, bob], LOOK_TICKS)
    assert alice.achievements == {"test_0"}
    assert alice.new_achievements == ["test_0"]
    assert not bob.achievements
    assert not bob.new_achievements
    for session in (alice, bob):
        said = [m for m in session.chat if m.kind is ChatKind.ACHIEVEMENT]
        assert [m.text for m in said] == [
            "alice unlocked {achievement:test_0}"
        ]
    step(server, [alice, bob], LOOK_TICKS)
    assert alice.new_achievements == ["test_0"]


def test_joining_brings_the_whole_list(
    content: Content, tmp_path: Path
) -> None:
    """A returning player is sent every achievement, none of them fresh."""
    shown = with_achievements(
        content, {"kind": "die"}, {"kind": "obtain", "target": "stick"}
    )
    server = Server(shown, flat_world(shown), SETUP, name="test")
    alice = join(server, shown, "alice")
    ann = next(iter(server.game.players.values()))
    server.game.hurt_player(ann, 1000, "fell")
    step(server, [alice], 2)
    path = world_path(tmp_path, "w")
    server.save(path)
    world = load_world(path, shown)
    again = Server(
        shown,
        world.tilemap,
        SETUP,
        name="again",
        inventories=world.inventories,
    )
    back = join(again, shown, "alice")
    assert back.achievements == {"test_0"}
    assert not back.new_achievements
    stranger = join(again, shown, "carol")
    assert not stranger.achievements


# The screens.


def test_the_toast_queue_shows_one_at_a_time() -> None:
    """Toasts fade in, wait, fade out, and then the next one comes."""
    rate = 10
    toasts = ToastQueue(rate)
    assert toasts.current is None
    toasts.push("a")
    toasts.push("b")
    first = toasts.current
    assert first is not None
    assert first == ("a", 0.0)
    for _ in range(int(FADE_SECONDS * rate) + 1):
        toasts.tick()
    shown = toasts.current
    assert shown is not None
    assert shown == ("a", 1.0)
    for _ in range(int(TOAST_SECONDS * rate)):
        toasts.tick()
    shown = toasts.current
    assert shown is not None
    assert shown[0] == "b"
    for _ in range(int(TOAST_SECONDS * rate)):
        toasts.tick()
    assert toasts.current is None


def test_toasts_hurry_when_others_wait_and_never_repeat() -> None:
    """Five at once do not take 25 s; a queued one is not queued again."""
    rate = 10
    toasts = ToastQueue(rate)
    assert toasts.push("a")
    for name in "bcdea":
        assert not toasts.push(name)
    for _ in range(int(BACKLOG_SECONDS * rate)):
        toasts.tick()
    shown = toasts.current
    assert shown is not None
    assert shown[0] == "b"
    total = 0
    while toasts.current is not None:
        toasts.tick()
        total += 1
    assert total < 4 * BACKLOG_SECONDS * rate + TOAST_SECONDS * rate + rate


def test_a_toast_that_has_been_up_a_while_fades_when_another_comes() -> None:
    """The one on show is not cut off the moment a second one unlocks."""
    rate = 10
    toasts = ToastQueue(rate)
    toasts.push("a")
    for _ in range(int((BACKLOG_SECONDS + 0.5) * rate)):
        toasts.tick()
    assert toasts.current == ("a", pytest.approx(1.0))
    toasts.push("b")
    shown = toasts.current
    assert shown is not None
    assert shown[0] == "a"
    assert shown[1] == pytest.approx(1.0), "fully shown, then it fades"
    fading = []
    while toasts.current is not None and toasts.current[0] == "a":
        fading.append(toasts.current[1])
        toasts.tick()
    assert len(fading) >= int(FADE_SECONDS * rate)
    assert fading == sorted(fading, reverse=True)
    assert toasts.current is not None
    assert toasts.current[0] == "b"


def test_the_toast_names_the_achievement_in_the_language(
    content: Content,
) -> None:
    """The title in the toast is translated like the one in the list."""
    from sch5n.client.achievements import draw_toast  # ruff: ignore[import-outside-top-level]

    achievement = content.achievements[0]
    set_language("hu")
    text = MagicMock()
    text.measure.return_value = (10.0, 10.0)
    with (
        patch("sch5n.client.achievements.draw_icon"),
        patch("sch5n.client.achievements.rgba"),
    ):
        draw_toast(
            MagicMock(),
            text,
            MagicMock(),
            MagicMock(),
            MagicMock(),
            achievement,
            (400.0, 0.0),
            1.0,
        )
    fitted = [call.args[0] for call in text.fit.call_args_list]
    assert tr(achievement.title) in fitted


def test_a_narrow_toast_uses_the_short_heading(content: Content) -> None:
    """The heading never runs out of the toast: a short one replaces it."""
    from sch5n.client.achievements import draw_toast  # ruff: ignore[import-outside-top-level]

    set_language("en")
    text = MagicMock()
    text.measure.return_value = (500.0, 10.0)
    text.fit.side_effect = lambda string, *_: string
    with (
        patch("sch5n.client.achievements.draw_icon"),
        patch("sch5n.client.achievements.rgba"),
    ):
        draw_toast(
            MagicMock(),
            text,
            MagicMock(),
            MagicMock(),
            MagicMock(),
            content.achievements[0],
            (400.0, 0.0),
            1.0,
        )
    drawn = [call.args[1] for call in text.draw.call_args_list]
    assert "Unlocked" in drawn
    assert "Achievement unlocked" not in drawn


def test_the_queue_tells_when_a_toast_comes_on() -> None:
    """The fanfare belongs to a toast coming on, not to the unlock."""
    rate = 10
    toasts = ToastQueue(rate)
    assert toasts.push("a") is True
    assert toasts.push("b") is False
    assert toasts.push("c") is False
    started = [toasts.tick() for _ in range(int(TOAST_SECONDS * rate) * 3)]
    assert started.count(True) == len("bc")
    assert toasts.current is None
    assert toasts.push("d") is True


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window with its own settings file.

    Yields:
        App: The application.

    """
    user = tmp_path_factory.mktemp("user")
    try:
        application = App(
            Options(
                hidden=True,
                seed=0,
                settings_file=user / "settings.json",
                worlds_dir=user / "worlds",
            )
        )
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


def test_the_toast_heading_stays_in_a_narrow_toast(app: App) -> None:
    """A long heading is cut short, not drawn past the toast."""
    set_language("hu")
    try:
        text = app.text
        shown: list[str] = []
        text.draw = lambda _b, line, *_a, **_k: shown.append(line) or (0, 0)  # pyright: ignore[reportAttributeAccessIssue]  # ty: ignore[invalid-assignment]
        achievement = app.content.achievements[0]
        with patch("sch5n.client.achievements.draw_icon"):
            draw_toast(
                MagicMock(),
                text,
                app.ui,
                app.assets,
                app.content.items,
                achievement,
                (200.0, 0.0),
                1.0,
                width=200,
            )
        left = max(float(app.ui.outer_padding), 200.0 - 200)
        room = 200.0 - PANEL_PAD - (left + 2 * PANEL_PAD + TOAST_ICON)
        assert all(text.measure(line, 12)[0] <= room for line in shown[:1])
    finally:
        set_language("en")
        del app.text.draw


def draw(
    app: App, scene: SettingsScene | AchievementsScene | PlayScene
) -> np.ndarray:
    """Render one frame of a scene.

    Returns:
        np.ndarray: RGB pixels, top row first.

    """
    scene.render()
    app.batch.flush()
    _, _, w, h = app.ctx.viewport
    data = app.ctx.screen.read(viewport=(0, 0, w, h), components=3)
    return np.frombuffer(data, np.uint8).reshape(h, w, 3)[::-1].copy()


def click(pos: tuple[float, float]) -> MouseButtonEvent:
    """Create a left click.

    Returns:
        MouseButtonEvent: The event.

    """
    return MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, pos)


def open_screen(app: App, play: PlayScene) -> AchievementsScene:
    """Open the list of a game's player, with the game running behind.

    Returns:
        AchievementsScene: The screen.

    """
    screen = AchievementsScene(app, play, play)
    screen.update_layout()
    return screen


def test_the_pause_menu_leads_to_the_list_and_back(app: App) -> None:
    """The settings of a game open the list; the game waits; Escape returns."""
    play = PlayScene.singleplayer(app)
    try:
        for _ in range(3):
            play.tick()
        settings = SettingsScene(app, back=play, in_game=True)
        (button,) = (b for b in settings.buttons if b.id == "achievements")
        settings.on_event(click(button.rect.center))
        screen = app.pending_scene
        assert isinstance(screen, AchievementsScene)
        assert screen.back is settings
        assert screen.game is play
        # A single player game stays still while the list is read.
        assert play.server is not None
        ticks = play.server.game.ticks
        for _ in range(5):
            screen.tick()
        assert play.server.game.ticks == ticks
        screen.update_layout()
        assert draw(app, screen).std() > 0
        screen.on_event(KeyEvent(keys.KEY_ESCAPE, keys.PRESS, 0))
        assert app.pending_scene is settings
    finally:
        play.leave()


def test_the_main_menu_trophy_opens_the_list_and_back(app: App) -> None:
    """The trophy button opens every world's achievements; Escape returns."""
    menu = MainMenu(app)
    menu.on_event(click(menu.trophy.rect.center))
    screen = app.pending_scene
    assert isinstance(screen, AchievementsScene)
    assert screen.back is menu
    assert screen.game is None
    screen.update_layout()
    assert draw(app, screen).std() > 0
    screen.on_event(KeyEvent(keys.KEY_ESCAPE, keys.PRESS, 0))
    assert app.pending_scene is menu


def test_clearing_takes_two_clicks_and_clears_steam_too(app: App) -> None:
    """The first click asks; the second empties the list, here and on Steam."""
    app.trophies.add(["first_log"])
    screen = AchievementsScene(app, MainMenu(app))
    clear = next(b for b in screen.buttons if b.id == "clear")
    with patch.object(app.steam, "clear_achievements") as steam_clear:
        screen.on_event(click(clear.rect.center))
        assert screen.confirming
        assert "first_log" in app.trophies.earned
        clear = next(b for b in screen.buttons if b.id == "clear")
        screen.on_event(click(clear.rect.center))
    assert not app.trophies.earned
    assert not screen.confirming
    cleared = steam_clear.call_args.args[0]
    assert set(cleared) == {a.id for a in app.content.achievements}


def test_each_row_says_in_words_whether_it_is_unlocked(app: App) -> None:
    """Locked and unlocked rows are told apart by a word, in both languages."""
    app.trophies.clear()
    app.trophies.add(["first_log"])
    screen = AchievementsScene(app, MainMenu(app))
    for language, unlocked, locked in (
        ("en", "Unlocked", "Locked"),
        ("hu", "Feloldva", "Zárolva"),
    ):
        set_language(language)
        try:
            with patch.object(app.text, "draw", wraps=app.text.draw) as spy:
                draw(app, screen)
            shown = [call.args[1] for call in spy.call_args_list]
        finally:
            set_language("en")
        assert unlocked in shown
        assert locked in shown


def test_clear_does_nothing_with_nothing_unlocked(app: App) -> None:
    """With no achievements, Clear is dim and its click asks nothing."""
    app.trophies.clear()
    screen = AchievementsScene(app, MainMenu(app))
    clear = next(b for b in screen.buttons if b.id == "clear")
    with patch.object(app.steam, "clear_achievements") as steam_clear:
        screen.on_event(click(clear.rect.center))
    assert not screen.confirming
    steam_clear.assert_not_called()
    assert draw(app, screen).std() > 0


def test_tab_skips_a_dim_clear_and_the_keyboard_can_ask(app: App) -> None:
    """Tab lands on Back when Clear is dim, else on Clear."""
    app.trophies.clear()
    screen = AchievementsScene(app, MainMenu(app))
    screen.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
    assert screen.focus.focused(screen.stops) == "back"
    app.trophies.add(["first_log"])
    screen = AchievementsScene(app, MainMenu(app))
    screen.on_event(KeyEvent(keys.KEY_TAB, keys.PRESS, 0))
    assert screen.focus.focused(screen.stops) == "clear"
    screen.on_event(KeyEvent(keys.KEY_ENTER, keys.PRESS, 0))
    assert screen.confirming
    with patch.object(app.steam, "clear_achievements"):
        screen.on_event(KeyEvent(keys.KEY_ENTER, keys.PRESS, 0))
    assert not app.trophies.earned
    assert screen.focus.focused(screen.stops) is None


def test_escape_withdraws_the_clear_question_before_leaving(app: App) -> None:
    """With the question asked, Escape takes it back; the next one leaves."""
    app.trophies.add(["first_log"])
    menu = MainMenu(app)
    screen = AchievementsScene(app, menu)
    clear = next(b for b in screen.buttons if b.id == "clear")
    screen.on_event(click(clear.rect.center))
    assert screen.confirming
    screen.on_event(KeyEvent(keys.KEY_ESCAPE, keys.PRESS, 0))
    assert not screen.confirming
    assert "first_log" in app.trophies.earned
    assert app.pending_scene is not menu
    screen.on_event(KeyEvent(keys.KEY_ESCAPE, keys.PRESS, 0))
    assert app.pending_scene is menu


def test_the_buttons_stay_on_a_narrow_tall_window(app: App) -> None:
    """Buttons in a narrow window take the room they need and stay on it.

    At 400x1200 the list was sized for one row of buttons, and Back ended
    below the window when they stacked. With the short "Sure?" label they
    fit side by side there; either way no button leaves the window or
    touches another.
    """
    app.window.set_size((400, 1200))
    app._update_viewport()
    try:
        for language in ("en", "hu"):
            app.update_settings(language=language)
            screen = AchievementsScene(app, MainMenu(app))
            screen.update_layout()
            height = app.screen[1]
            clear, back = screen.buttons
            assert not clear.rect.collides(back.rect)
            assert screen.back_button.rect.bottom <= height
            assert screen.panel.bottom <= min(clear.rect.y, back.rect.y)
    finally:
        app.update_settings(language="en")
        app.window.set_size((1280, 720))
        app._update_viewport()


def test_the_list_shows_its_tallest_row_whole_in_a_small_window(
    app: App,
) -> None:
    """At 400x300 in Hungarian a long description does not outgrow the list."""
    app.window.set_size((400, 300))
    app._update_viewport()
    try:
        for language in ("en", "hu"):
            for scale in (1.0, 1.33, 2.0):
                app.update_settings(language=language, gui_scale=scale)
                screen = AchievementsScene(app, MainMenu(app))
                screen.update_layout()
                tallest = max(
                    screen.row_rect(i).h for i in range(screen._rows)
                )
                assert tallest <= screen.area.h, (language, scale)
    finally:
        app.update_settings(language="en", gui_scale=1.0)
        app.window.set_size((1280, 720))
        app._update_viewport()


def test_the_screen_counts_and_greys_out(app: App) -> None:
    """The count follows the player; locked rows look different."""
    play = PlayScene.singleplayer(app)
    try:
        for _ in range(WARMUP_TICKS):
            play.tick()
        screen = open_screen(app, play)
        total = len(screen.listed)
        assert screen.count == (0, total)
        before = draw(app, screen)
        assert play.server is not None
        ann = play.server.game.players[play.world.local_id]
        ann.inventory.add(ItemStack(app.content.items["oak_log"]))
        for _ in range(LOOK_TICKS):
            play.tick()
        assert screen.count == (1, total)
        assert "first_log" in screen.unlocked
        after = draw(app, screen)
        row = screen.row_rect(0)
        area = (
            slice(int(row.y), int(row.bottom)),
            slice(int(row.x), int(row.right)),
        )
        assert not np.array_equal(before[area], after[area])
        # A locked row is dimmer than the unlocked one.
        locked = screen.row_rect(1)
        dim = (
            slice(int(locked.y), int(locked.bottom)),
            slice(int(locked.x), int(locked.right)),
        )
        assert after[area].mean() > after[dim].mean()
    finally:
        play.leave()


def test_the_list_scrolls_and_follows_the_window(app: App) -> None:
    """Rows beyond the panel scroll in; a resized window lays it out again."""
    play = PlayScene.singleplayer(app)
    original = app.screen
    try:
        screen = open_screen(app, play)
        assert screen.max_scroll > 0
        last = len(screen.listed) - 1
        assert not screen.is_visible(last)
        screen.on_event(ScrollEvent(0, -100))
        assert screen.scroll == screen.max_scroll
        assert screen.is_visible(last)
        assert draw(app, screen).any()
        screen.on_event(ScrollEvent(0, 100))
        assert screen.scroll == 0
        tall = (original[0] + 320, original[1] + 600)
        app.screen = tall
        screen.update_layout()
        assert screen.panel.bottom <= tall[1]
        assert screen.panel.x == pytest.approx((tall[0] - screen.panel.w) / 2)
        assert screen.max_scroll >= 0
        small = (SIZE[0] // 2, SIZE[1])
        app.screen = small
        screen.update_layout()
        assert screen.panel.right <= small[0]
        assert draw(app, screen).any()
    finally:
        app.screen = original
        play.leave()


def test_a_toast_appears_and_plays_a_sound(app: App) -> None:
    """An unlock shows a toast in the corner and plays its own fanfare."""
    play = PlayScene.singleplayer(app)
    try:
        for _ in range(WARMUP_TICKS):
            play.tick()
        quiet = draw(app, play)
        assert play.toasts.current is None
        heard = app.audio.played.count("achievement")
        assert play.server is not None
        ann = play.server.game.players[play.world.local_id]
        ann.inventory.add(ItemStack(app.content.items["oak_log"]))
        for _ in range(LOOK_TICKS):
            play.tick()
        assert app.audio.played.count("achievement") == heard + 1
        for _ in range(int(FADE_SECONDS * app.tick_rate) + 1):
            play.tick()
        shown = play.toasts.current
        assert shown is not None
        assert shown[0] == "first_log"
        assert shown[1] > 0
        loud = draw(app, play)
        pad = int(app.ui.outer_padding)
        right = app.screen[0] - pad
        corner = (slice(pad, pad + 64), slice(right - 320, right))
        assert not np.array_equal(quiet[corner], loud[corner])
    finally:
        play.leave()


def shown_text(app: App, screen: AchievementsScene) -> list[str]:
    """Collect every text the screen draws in one frame.

    Returns:
        list[str]: The texts.

    """
    with patch.object(app.text, "draw", wraps=app.text.draw) as spy:
        draw(app, screen)
    return [str(call.args[1]) for call in spy.call_args_list]


def test_a_secret_stays_hidden_until_it_is_unlocked(
    app: App, content: Content
) -> None:
    """A locked secret shows "???" and a hint; unlocked, it is shown fully."""
    secret = next(a for a in content.achievements if a.id == "good_dog")
    assert secret.secrecy is Secrecy.VEILED
    play = PlayScene.singleplayer(app)
    try:
        for _ in range(WARMUP_TICKS):
            play.tick()
        screen = open_screen(app, play)
        index = screen.listed.index(secret)
        screen.scroll = screen.clamp_scroll(index * screen.row_height)
        assert screen.is_visible(index)
        locked = shown_text(app, screen)
        assert HIDDEN_TITLE in locked
        assert HIDDEN_HINT in locked
        assert secret.title not in locked
        assert secret.description not in locked
        total = len(screen.listed)
        assert screen.count == (0, total)
        assert play.server is not None
        ann = play.server.game.players[play.world.local_id]
        play.server.game.achieve(ann, TriggerKind.TAME, "wolf")
        for _ in range(LOOK_TICKS):
            play.tick()
        assert secret.id in screen.unlocked
        assert screen.count == (1, total)
        opened = shown_text(app, screen)
        assert secret.title in opened
        assert secret.description in opened
        assert opened.count(HIDDEN_TITLE) == locked.count(HIDDEN_TITLE) - 1
    finally:
        play.leave()


def test_hidden_achievements_are_not_on_the_screen(
    app: App, content: Content
) -> None:
    """A locked hidden one is not listed, counted or drawn.

    A line says that there are some, and it goes with the last one.
    """
    hidden = [a for a in content.achievements if a.secrecy is Secrecy.HIDDEN]
    play = PlayScene.singleplayer(app)
    try:
        for _ in range(WARMUP_TICKS):
            play.tick()
        screen = open_screen(app, play)
        total = len(content.achievements) - len(hidden)
        assert len(screen.listed) == total
        assert screen.count == (0, total)
        assert screen.has_hidden
        assert not any(a in screen.listed for a in hidden)
        screen.scroll = screen.max_scroll
        for offset in (0.0, screen.max_scroll):
            screen.scroll = offset
            texts = shown_text(app, screen)
            assert HIDDEN_NOTE in texts
            assert f"0/{total} unlocked" in texts
            for achievement in hidden:
                assert achievement.title not in texts
                assert achievement.description not in texts
        assert play.server is not None
        game = play.server.game
        ann = game.players[play.world.local_id]
        for number, (kind, subject) in enumerate(HIDDEN_EVENTS, start=1):
            game.achieve(ann, kind, subject, amount=DEEP)
            for _ in range(LOOK_TICKS):
                play.tick()
            draw(app, screen)
            assert len(screen.listed) == total + number
            unlocked, listed = screen.count
            assert listed == total + number
            assert unlocked >= number
            assert screen.panel.bottom <= app.screen[1]
        assert {a.id for a in hidden} <= screen.unlocked
        assert not screen.has_hidden
        assert screen.count[1] == len(content.achievements)
        screen.scroll = screen.max_scroll
        texts = shown_text(app, screen)
        assert HIDDEN_NOTE not in texts
        assert hidden[-1].title in texts
        assert hidden[-1].description in texts
    finally:
        play.leave()


def test_chat_completion_does_not_offer_hidden_ones(
    app: App, content: Content
) -> None:
    """Typing the start of a hidden id or title completes to nothing."""
    hidden = [a for a in content.achievements if a.secrecy is Secrecy.HIDDEN]
    play = PlayScene.singleplayer(app)
    try:
        for _ in range(WARMUP_TICKS):
            play.tick()
        names = {a.id for a in hidden} | {a.title for a in hidden}
        for name in sorted(names):
            for line in ("", "/", "/give ", "{achievement:", "say "):
                for start in (name[:1], name[:3], name):
                    found = play.chat.complete(line + start.lower())
                    assert names.isdisjoint(found)
    finally:
        play.leave()


@pytest.fixture
def heard() -> Iterator[list[bytes]]:
    """Record every message received over an in-memory connection.

    Yields:
        list[bytes]: The messages as the server would send them, encoded.

    """
    seen: list[bytes] = []
    receive = LocalConnection.receive

    def spy(
        connection: LocalConnection[BaseModel, BaseModel],
    ) -> list[BaseModel]:
        got = receive(connection)
        seen.extend(encode(message) for message in got)
        return got

    with patch.object(LocalConnection, "receive", spy):
        yield seen


def test_locked_hidden_ones_never_reach_a_client(
    content: Content, heard: list[bytes]
) -> None:
    """Not their ids, titles or descriptions go out while locked.

    Once a player unlocks one, only its id goes to them, and to chat.
    """
    hidden = [a for a in content.achievements if a.secrecy is Secrecy.HIDDEN]
    server = Server(content, flat_world(content), SETUP, name="test")
    alice, bob = join(server, content, "alice"), join(server, content, "bob")
    step(server, [alice, bob], LOOK_TICKS)
    assert heard
    assert alice.achievements == set()
    wire = b"\n".join(heard).decode()
    for achievement in hidden:
        assert achievement.id not in wire
        assert achievement.title not in wire
        assert achievement.description not in wire
    ann = next(p for p in server.game.players.values() if p.name == "alice")
    server.game.achieve(ann, TriggerKind.FALL, amount=LONG_FALL)
    step(server, [alice, bob], 2)
    assert alice.achievements == {"hard_landing"}
    assert alice.new_achievements == ["hard_landing"]
    assert not bob.achievements
    assert not bob.new_achievements
    for session in (alice, bob):
        said = [m.text for m in session.chat if m.kind is ChatKind.ACHIEVEMENT]
        assert said == ["alice unlocked {achievement:hard_landing}"]
    wire = b"\n".join(heard).decode()
    assert "hard_landing" in wire
    for achievement in hidden:
        assert achievement.title not in wire
        assert achievement.description not in wire
        if achievement.id != "hard_landing":
            assert achievement.id not in wire


def test_the_screen_follows_the_gui_scale(app: App) -> None:
    """At twice the scale, rows and the panel are twice as big."""
    play = PlayScene.singleplayer(app)
    try:
        screen = open_screen(app, play)
        # Rows grow past their size for a description of two lines.
        assert screen.row_height >= ROW_HEIGHT
        normal = screen.row_rect(0)
        app.ui.scale = 2.0
        screen.update_layout()
        assert screen.row_height >= 2 * ROW_HEIGHT
        big = screen.row_rect(0)
        assert big.h > normal.h
        assert big.w > normal.w
        assert screen.back_button.rect.h == 2 * app.ui.button.height
    finally:
        app.ui.scale = 1.0
        play.leave()


@pytest.mark.parametrize("language", ["en", "hu"])
@pytest.mark.parametrize("size", [(360, 640), (480, 720), (640, 480)])
def test_no_description_is_cut_in_a_small_window(
    app: App, size: tuple[int, int], language: str
) -> None:
    """A long description wraps on the row, which grows to hold it."""
    before = app.window.size
    app.window.set_size(size)
    app._update_viewport()
    set_language(language)
    play = PlayScene.singleplayer(app)
    try:
        screen = open_screen(app, play)
        style = app.ui
        room = screen._text_room(screen.area.w)[1]
        size_ = style.font(DESCRIPTION_SIZE)
        for achievement in screen.listed:
            text = tr(achievement.description)
            lines = screen._description_lines(text, size_, room)
            assert " ".join(lines) == text, achievement.id
            assert all(
                app.text.measure(line, size_)[0] <= room for line in lines
            )
        title, line = screen._line_heights()
        content = title + line * screen._lines
        assert screen.row_height >= content
    finally:
        set_language("en")
        app.window.set_size(before)
        app._update_viewport()
        play.leave()


def test_a_short_description_does_not_pay_for_a_long_one(app: App) -> None:
    """In a small window a row is as tall as its own words, so more fit."""
    before = app.window.size
    app.window.set_size((400, 300))
    app._update_viewport()
    play = PlayScene.singleplayer(app)
    try:
        screen = open_screen(app, play)
        pitches = [screen.row_pitch(i) for i in range(len(screen.listed))]
        assert min(pitches) < max(pitches) == screen.row_height
        shown = [i for i in range(len(pitches)) if screen.is_visible(i)]
        assert len(shown) > 1
        assert pitches[0] < screen.row_height
        # Keys land on a row's top, so no row is left half shown.
        for key in (keys.KEY_DOWN, keys.KEY_PAGE_DOWN):
            screen.scroll = 0.0
            screen.on_event(KeyEvent(key, keys.PRESS, 0))
            assert screen.scroll > 0
            assert any(
                screen.scroll == pytest.approx(top) for top in screen._tops
            )
        screen.on_event(ScrollEvent(0, -100))
        assert screen.scroll == screen.max_scroll
        assert screen.is_visible(len(pitches) - 1)
        screen.on_event(KeyEvent(keys.KEY_HOME, keys.PRESS, 0))
        assert screen.scroll == 0
    finally:
        app.window.set_size(before)
        app._update_viewport()
        play.leave()
