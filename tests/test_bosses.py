# Copyright (c) 2026 Schunche
"""The later bosses: their data, calls, attacks and natural coming."""

from __future__ import annotations

from itertools import pairwise
from typing import TYPE_CHECKING

import pytest

from sch5n.game.content import AIR
from sch5n.game.inventory import ItemStack
from sch5n.game.mobs import ACT_CAST, CAST_TICKS, KINDS, Mob
from sch5n.game.session import (
    BOSS_LEASH,
    DESPAWN_TILES,
    LATER_BOSSES,
    SHOT_REACH,
    SLIMES_FOR_BOSS,
    SPAWN_EVERY,
    TickInput,
)
from sch5n.world.terrain import BASE
from tests.test_mobs import GROUND, MIDNIGHT, NOON, TILE, make_game
from tests.test_soak import terrain_game

if TYPE_CHECKING:
    from sch5n.game.content import Content
    from sch5n.game.session import Game

NAMES = ("frost_warden", "dune_pharaoh", "bog_hag", "abyss_wyrm")
SUMMONERS = ("frost_totem", "sun_sigil", "bog_idol", "abyss_beacon")
BOSS_ID = 700
"""The id the test gives the mob it adds."""


def test_the_line_up_is_complete_and_consistent(content: Content) -> None:
    """Every later boss names things that exist, and a summoning item."""
    assert tuple(k.name for k in LATER_BOSSES) == NAMES
    items = content.items
    summoners = {items[name].spec.summons: name for name in SUMMONERS}
    for name in NAMES:
        kind = KINDS[name]
        assert kind.boss
        assert kind.weight == 0
        assert kind.trigger in KINDS
        assert kind.minion in KINDS
        assert kind.drop in items
        assert kind.shot_item in items
        assert name in summoners


def place_player_in(game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every spot count as the home of a later boss."""
    monkeypatch.setattr(game, "_boss_place", lambda _kind, _player: True)


def test_kills_count_towards_a_boss(content: Content) -> None:
    """Killing its trigger kind counts for the boss, and only that."""
    game = make_game(content)
    kind = KINDS["frost_warden"]
    assert kind.trigger is not None
    game.mobs[900] = Mob(KINDS[kind.trigger], (0, 0))
    game._mob_died(900)  # ruff: ignore[private-member-access]
    assert game.boss_counts == {"frost_warden": 1}


def test_a_boss_comes_of_its_own_accord(
    content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the kills in, a boss may come at night, then the count resets."""
    game = make_game(content)
    place_player_in(game, monkeypatch)
    game.ticks = MIDNIGHT
    kind = KINDS["frost_warden"]
    game.boss_counts[kind.name] = kind.trigger_kills
    for _ in range(12000):
        game.tick(TickInput())
        if any(m.kind is kind for m in game.mobs.values()):
            break
    assert any(m.kind is kind for m in game.mobs.values())
    assert game.boss_counts[kind.name] == 0
    assert any("come to call" in text for text in game.announcements)


def test_no_boss_comes_before_its_kills(
    content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without the kills nothing comes, however long the night."""
    game = make_game(content)
    place_player_in(game, monkeypatch)
    game.ticks = MIDNIGHT
    for _ in range(SPAWN_EVERY * 60):
        game.tick(TickInput())
    assert not any(m.kind.name in NAMES for m in game.mobs.values())


def test_a_summoning_item_calls_its_boss(
    content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Using the item brings the boss and uses the item up."""
    game = make_game(content)
    place_player_in(game, monkeypatch)
    item = content.items["frost_totem"]
    game.player.inventory.add(ItemStack(item))
    game.player.use_cooldown = 1000
    game._summon(game.player, item, TickInput(place=True, target=(0, 0)))  # ruff: ignore[private-member-access]
    assert any(m.kind.name == "frost_warden" for m in game.mobs.values())
    assert game.player.inventory.held is None
    assert any("answers" in text for text in game.announcements)


def test_a_summoning_item_does_nothing_out_of_place(
    content: Content,
) -> None:
    """Outside its lands the call goes unanswered and the item stays."""
    game = make_game(content)
    item = content.items["frost_totem"]
    game.player.inventory.add(ItemStack(item))
    game.player.use_cooldown = 1000
    game._summon(game.player, item, TickInput(place=True, target=(0, 0)))  # ruff: ignore[private-member-access]
    assert not any(m.kind.boss for m in game.mobs.values())
    assert game.player.inventory.held is not None
    assert (
        "The call goes unanswered: use it in the tundra" in game.announcements
    )


@pytest.mark.parametrize("name", NAMES)
def test_a_boss_winds_up_then_fires_a_fan(content: Content, name: str) -> None:
    """Near a player a boss raises its arms, and only then fires."""
    game = make_game(content)
    kind = KINDS[name]
    x = game.player.body.x + 200
    mob = Mob(kind, (x, GROUND - kind.size[1] - 40))
    game.mobs[500] = mob
    mob.shoot_wait = 0
    game._boss_volley(mob, game.player)  # ruff: ignore[private-member-access]
    assert mob.act == ACT_CAST
    assert not game.projectiles
    for _ in range(CAST_TICKS):
        mob.tick(
            game.tilemap,
            game.config.physics,
            game.config.tile_size,
            game.player.body.center,
        )
        game._boss_volley(mob, game.player)  # ruff: ignore[private-member-access]
    assert not mob.act
    assert len(game.projectiles) == kind.shots
    shots = game.projectiles.values()
    assert all(p.hostile and p.item == kind.shot_item for p in shots)
    assert all(p.sticky == kind.shot_sticky for p in game.projectiles.values())
    assert mob.shoot_wait == kind.shot_wait


def test_a_player_out_of_reach_spoils_the_volley(content: Content) -> None:
    """A boss does not fire at a player beyond the edge of the screen."""
    game = make_game(content)
    kind = KINDS["frost_warden"]
    far = game.player.body.x + (SHOT_REACH + 4) * TILE
    mob = Mob(kind, (far, GROUND - kind.size[1]))
    mob.shoot_wait = 0
    game._boss_volley(mob, game.player)  # ruff: ignore[private-member-access]
    assert not mob.act
    assert not game.projectiles


@pytest.mark.parametrize("name", NAMES)
def test_a_boss_calls_helpers_up_to_a_cap(content: Content, name: str) -> None:
    """A boss calls helpers, never more than its cap, raising its arms."""
    game = make_game(content)
    kind = KINDS[name]
    x = game.player.body.x + 200
    mob = Mob(kind, (x, GROUND - kind.size[1] - 40))
    game.mobs[500] = mob
    game._boss_calls(mob, game.player)  # ruff: ignore[private-member-access]
    helpers = [m for m in game.mobs.values() if m.kind.name == kind.minion]
    assert len(helpers) == 1
    assert mob.act == ACT_CAST
    for _ in range(kind.minion_wait * kind.minion_cap + 1):
        game._boss_calls(mob, game.player)  # ruff: ignore[private-member-access]
    helpers = [m for m in game.mobs.values() if m.kind.name == kind.minion]
    assert len(helpers) <= kind.minion_cap


def test_helpers_never_come_up_inside_rock(content: Content) -> None:
    """With rock close on both sides of a boss, no helper is placed in it."""
    game = make_game(content)
    kind = KINDS["frost_warden"]
    mob = Mob(kind, (game.player.body.x + 200, GROUND - kind.size[1]))
    game.mobs[500] = mob
    column = int(mob.body.center[0] // TILE)
    stone = content.blocks.id_of("stone")
    for row in range(int(mob.body.y // TILE) - 1, GROUND // TILE):
        for side in (*range(-4, -1), *range(1, 5)):
            game.tilemap.set(column + side, row, stone)
    game._boss_calls(mob, game.player)  # ruff: ignore[private-member-access]
    assert not any(m.kind.name == kind.minion for m in game.mobs.values())


def test_a_later_boss_stays_for_the_day_and_its_fall_is_told(
    content: Content,
) -> None:
    """Killing the boss drops its loot and names it."""
    game = make_game(content)
    kind = KINDS["dune_pharaoh"]
    game.mobs[500] = Mob(kind, (0, GROUND - kind.size[1]))
    game.announcements.clear()
    game._mob_died(500)  # ruff: ignore[private-member-access]
    assert any(
        f.stack.item.name == kind.drop and f.stack.amount == kind.drop_amount
        for f in game.floating_items
    )
    assert "The Dune Pharaoh fell!" in game.announcements


@pytest.mark.parametrize("name", ["slime_baron", "slime_baronet", *NAMES])
def test_a_boss_does_not_fade_at_dawn(content: Content, name: str) -> None:
    """Daylight dissolves ordinary hostiles, but never a boss mid fight."""
    game = make_game(content)
    kind = KINDS[name]
    game.ticks = NOON
    mob = Mob(kind, (game.player.body.x + 200, GROUND - kind.size[1]))
    game.mobs[BOSS_ID] = mob
    for _ in range(2000):
        game.tick(TickInput())
        if BOSS_ID not in game.mobs:
            break
    assert BOSS_ID in game.mobs


MOB_ID = 800


def lay_ground(game: Game, x: float) -> None:
    """Lay dirt for a few tiles round pixel `x`, past the flat world's edge."""
    dirt = game.content.blocks.id_of("dirt")
    for tile in range(int(x // TILE) - 3, int(x // TILE) + 4):
        game.tilemap.set(tile, GROUND // TILE, dirt)


@pytest.mark.parametrize("name", ["slime_baron", *NAMES])
def test_a_boss_left_alone_withdraws_and_its_kills_come_back(
    content: Content, name: str
) -> None:
    """A boss nobody is near withdraws late, and its kills count again."""
    game = make_game(content)
    kind = KINDS[name]
    far = game.player.body.x + DESPAWN_TILES * 2 * TILE
    lay_ground(game, far)
    game.mobs[MOB_ID] = Mob(kind, (far, GROUND - kind.size[1]))
    game.slime_kills = 0
    game.boss_counts.clear()
    game.announcements.clear()
    for _ in range(BOSS_LEASH // 2):
        game.tick(TickInput())
    assert MOB_ID in game.mobs
    for _ in range(BOSS_LEASH):
        game.tick(TickInput())
    assert MOB_ID not in game.mobs
    if name == "slime_baron":
        assert game.slime_kills == SLIMES_FOR_BOSS
    else:
        assert game.boss_counts[name] == kind.trigger_kills
    assert any("withdraws" in text for text in game.announcements)


@pytest.mark.parametrize("name", ["slime_baron", *NAMES])
def test_saving_with_a_boss_alive_keeps_the_kills_that_called_it(
    content: Content, name: str
) -> None:
    """Creatures are not saved: a boss alive at a save counts as withdrawn."""
    game = make_game(content)
    kind = KINDS[name]
    game.slime_kills = 0
    game.boss_counts.clear()
    # The clock starts in the first day.
    today = game.boss_day = 0
    assert game.boss_progress() == (0, {}, game.boss_day)
    game.mobs[MOB_ID] = Mob(kind, (game.player.body.x, GROUND))
    kills, counts, day = game.boss_progress()
    if name == "slime_baron":
        assert kills == SLIMES_FOR_BOSS
    else:
        assert counts[name] == kind.trigger_kills
    assert day == -1
    # Only what is saved changes, not the running game.
    assert game.slime_kills == 0
    assert not game.boss_counts
    assert game.boss_day == today


def test_a_boss_that_finds_a_player_again_stays(content: Content) -> None:
    """The leash resets when a player comes back in range."""
    game = make_game(content)
    kind = KINDS["bog_hag"]
    far = game.player.body.x + DESPAWN_TILES * 2 * TILE
    lay_ground(game, far)
    game.mobs[MOB_ID] = Mob(kind, (far, GROUND - kind.size[1]))
    for _ in range(BOSS_LEASH - 100):
        game.tick(TickInput())
    game.mobs[MOB_ID].body.x = game.player.body.x + 5 * TILE
    for _ in range(BOSS_LEASH):
        game.tick(TickInput())
    assert MOB_ID in game.mobs


def dug_in(game: Game, column: int, depth: int) -> int:
    """Put the first player in a hole it dug, `depth` rows under the base.

    Returns:
        int: The row of the hole's floor.

    """
    row = BASE + depth
    for x in (column, column + 1):
        for y in range(row - 3, row):
            game.tilemap.set(x, y, AIR)
    game.player.body.x = column * TILE
    game.player.body.y = (row - 3) * TILE
    return row


def test_the_abyss_beacon_works_in_a_hole_dug_in_a_real_world(
    content: Content,
) -> None:
    """In generated terrain a hole in the rock is enough for the wyrm to come.

    The rock above it is the topmost solid of its column.
    """
    item = content.items["abyss_beacon"]
    kind = KINDS["abyss_wyrm"]
    came = 0
    tries = 0
    for seed in (1, 2, 3):
        game = terrain_game(content, seed)
        game.player.inventory.add(ItemStack(item, 4))
        for column in (-120, 0, 90):
            row = dug_in(game, column, 60)
            game.mobs.clear()
            game.player.use_cooldown = 1000
            game._summon(  # ruff: ignore[private-member-access]
                game.player, item, TickInput(place=True, target=(column, row))
            )
            tries += 1
            wyrms = [m for m in game.mobs.values() if m.kind is kind]
            came += bool(wyrms)
            for wyrm in wyrms:
                assert not game.tilemap.any_solid(
                    int(wyrm.body.x // TILE),
                    int(wyrm.body.y // TILE),
                    int((wyrm.body.x + wyrm.body.w - 1) // TILE) + 1,
                    int((wyrm.body.y + wyrm.body.h - 1) // TILE) + 1,
                )
    assert came >= tries - 2


def test_the_abyss_beacon_says_so_when_there_is_no_room(
    content: Content,
) -> None:
    """In solid rock the item stays and the player is told."""
    game = terrain_game(content, 1)
    item = content.items["abyss_beacon"]
    game.player.inventory.add(ItemStack(item))
    game.player.body.x = 0.0
    game.player.body.y = (BASE + 60) * TILE
    # Fill the surroundings with stone, whatever caves were there.
    stone = content.blocks.id_of("stone")
    for x in range(-40, 41):
        for y in range(BASE + 40, BASE + 80):
            game.tilemap.set(x, y, stone)
    game.player.use_cooldown = 1000
    game._summon(  # ruff: ignore[private-member-access]
        game.player, item, TickInput(place=True, target=(0, BASE + 60))
    )
    assert not game.mobs
    assert game.player.inventory.held is not None
    assert any("no room" in text for text in game.announcements)


def test_a_cave_boss_comes_unseen_just_out_of_view(content: Content) -> None:
    """Of its own accord the wyrm appears outside every player's view."""
    game = terrain_game(content, 2)
    kind = KINDS["abyss_wyrm"]
    dug_in(game, 0, 60)
    game.boss_counts[kind.name] = kind.trigger_kills
    for _ in range(40):
        game._spawn_mob(kind, only=next(iter(game.players)))  # ruff: ignore[private-member-access]
        if game.mobs:
            break
    assert any(m.kind is kind for m in game.mobs.values())
    assert not game._seen_by_anyone(next(iter(game.mobs.values())))  # ruff: ignore[private-member-access]


@pytest.mark.parametrize("name", NAMES)
def test_a_hurt_boss_staggers_but_is_not_driven_back_and_forth(
    content: Content, name: str
) -> None:
    """A hit on a boss walking at a player halts it, then it walks on.

    It is not pushed away one tick and walking back the next, which showed
    as a sideways shake.
    """
    game = make_game(content)
    kind = KINDS[name]
    if kind.flying:
        pytest.skip("a flier does not walk")
    boss = Mob(kind, (10 * TILE, GROUND - kind.size[1]))
    target = game.player.body.center
    physics = content.game.physics
    boss.tick(game.tilemap, physics, TILE, target)
    before = boss.body.x
    boss.tick(game.tilemap, physics, TILE, target)
    assert boss.body.x < before
    boss.hit(10, target[0])
    xs = [boss.body.x]
    for _ in range(40):
        boss.tick(game.tilemap, physics, TILE, target)
        xs.append(boss.body.x)
    # Never a step back towards where it came from, only halting and going on.
    assert all(b <= a for a, b in pairwise(xs))
    assert xs[-1] < xs[0]


@pytest.mark.parametrize("name", ["frost_warden", "dune_pharaoh", "bog_hag"])
def test_a_hurt_boss_on_top_of_its_target_stays_put(
    content: Content, name: str
) -> None:
    """Right on top of a player, a hit does not shove the boss out and back."""
    game = make_game(content)
    kind = KINDS[name]
    physics = content.game.physics
    target = game.player.body.center
    boss = Mob(kind, (target[0] - kind.size[0] / 2 + 2, GROUND - kind.size[1]))
    boss.tick(game.tilemap, physics, TILE, target)
    boss.hit(10, target[0] - 50)
    before = boss.body.x
    for _ in range(40):
        boss.tick(game.tilemap, physics, TILE, target)
        assert boss.body.x == before
