# Copyright (c) 2026 Schunche
"""Hostile creatures: moving, spawning at night, hurting and being hurt."""

from __future__ import annotations

from itertools import pairwise
from typing import TYPE_CHECKING

import pytest

from sch5n.game.config import GameMode
from sch5n.game.daylight import DAY_SECONDS, START, SUNRISE, phase
from sch5n.game.effects import EffectKind
from sch5n.game.inventory import ItemStack
from sch5n.game.jelly import PUDDLE_TICKS, STICKY_TICKS, Puddle
from sch5n.game.mobs import (
    ACT_BOUNCE,
    ACT_PUFF,
    ACT_WOBBLE,
    CONTACT_COOLDOWN,
    KINDS,
    PET_HEAL,
    PUFF_TICKS,
    SPLIT_TICKS,
    WOBBLE_TICKS,
    Mob,
    spread_apart,
)
from sch5n.game.projectiles import Projectile
from sch5n.game.session import (
    BOSS,
    GLOB_ITEM,
    GLOB_SPREAD,
    IDLE_TICKS,
    SLIMES_FOR_BOSS,
    Game,
    GameSetup,
    TickInput,
)
from sch5n.game.vitals import MAX_HEALTH, MAX_HUNGER
from sch5n.world.terrain import Terrain
from sch5n.world.tilemap import TileMap
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content

SLIME = KINDS["slime"]
TILE = 32
GRAZING_GAMES = 6
"""Games tried before giving up on seeing sheep come out."""
GRAZING_TICKS = 4000
VIEW_WIDTH = 640
GROUND = 10 * TILE
"""World y of the top of `flat_world`."""
MOVED = 0.05
"""Pixels of sideways travel in a tick that count as a move."""
MIDNIGHT = int(((0.0 - START) % 1) * DAY_SECONDS * 60)
NOON = int(((0.5 - START) % 1) * DAY_SECONDS * 60)


def make_game(content: Content, mode: GameMode = GameMode.SURVIVAL) -> Game:
    """Start a game on flat ground.

    Returns:
        Game: The game, with its player standing at the origin.

    """
    game = Game(
        content,
        flat_world(content),
        GameSetup(seed=1, spawn=(0, 0), mode=mode),
    )
    game.tick(TickInput())
    return game


def add_slime(game: Game, x: float) -> Mob:
    """Put a slime on the ground at `x`.

    Returns:
        Mob: The new mob.

    """
    mob = Mob(SLIME, (x, GROUND - SLIME.size[1]))
    game.mobs[len(game.mobs) + 100] = mob
    return mob


def test_slimes_walk_towards_the_player(content: Content) -> None:
    """A slime in sight closes in; one out of sight stands still."""
    game = make_game(content)
    near = add_slime(game, game.player.body.x + 6 * TILE)
    start = near.body.x
    for _ in range(30):
        game.tick(TickInput())
    assert near.body.x < start
    assert near.facing_left
    far = add_slime(game, game.player.body.x + 40 * TILE)
    far_start = far.body.x
    for _ in range(30):
        game.tick(TickInput())
    assert far.body.x == pytest.approx(far_start)


def test_slimes_hop(content: Content) -> None:
    """A slime rests, then jumps off the ground towards the player."""
    game = make_game(content)
    slime = add_slime(game, game.player.body.x + 6 * TILE)
    start = slime.body.x
    airborne = 0
    for _ in range(120):
        game.tick(TickInput())
        if slime.body.y < GROUND - SLIME.size[1] - 1:
            airborne += 1
    assert airborne > 0
    assert slime.body.x < start


def test_a_touch_hurts_with_a_pause_between(content: Content) -> None:
    """A touch takes health and pushes the player; a second has to wait."""
    game = make_game(content)
    player = game.player
    add_slime(game, player.body.x)
    game.tick(TickInput())
    assert player.vitals.health == MAX_HEALTH - SLIME.damage
    game.tick(TickInput())
    assert player.vitals.health == MAX_HEALTH - SLIME.damage
    assert player.hurt_cooldown > 0
    assert player.hurt_cooldown <= CONTACT_COOLDOWN


def test_dying_sends_the_player_home(content: Content) -> None:
    """At zero health the player respawns whole, and it is announced."""
    game = make_game(content)
    player = game.player
    player.name = "ann"
    player.vitals.health = 1
    player.body.x += 500
    game.hurt_player(player, 2, "was slain")
    assert player.vitals.health == MAX_HEALTH
    assert player.vitals.hunger == MAX_HUNGER
    assert player.deaths == 1
    assert player.body.x < 400  # ruff: ignore[magic-value-comparison]
    assert game.announcements == [
        "ann was slain",
        "ann unlocked {achievement:oops}",
    ]


def test_admins_cannot_be_hurt(content: Content) -> None:
    """Creatures do nothing to admins."""
    game = make_game(content, GameMode.ADMIN)
    add_slime(game, game.player.body.x)
    game.tick(TickInput())
    assert game.player.vitals.health == MAX_HEALTH


def test_a_tool_swing_hurts_and_kills(content: Content) -> None:
    """Swinging at a slime damages it, pushes it, and kills it in the end."""
    game = make_game(content)
    player = game.player
    pick = content.items["iron_axe"]
    player.inventory.slots[player.inventory.selected] = ItemStack(pick)
    slime = add_slime(game, player.body.x + 2 * TILE)
    tile = (int(slime.body.center[0] // TILE), 9)
    for _ in range(200):
        if not game.mobs:
            break
        game.tick(TickInput(use=True, target=tile))
        if game.mobs:
            tile = (int(slime.body.center[0] // TILE), 9)
    assert not game.mobs
    assert game.player.vitals.health > 0


def test_a_killed_slime_may_drop_goo(content: Content) -> None:
    """Dying drops the kind's item, for some seeds."""
    dropped = False
    for seed in range(20):
        game = Game(
            content,
            flat_world(content),
            GameSetup(seed=seed, spawn=(0, 0)),
        )
        add_slime(game, 0)
        game.mobs[next(iter(game.mobs))].health = 1
        game.mobs[next(iter(game.mobs))].hit(1, 0)
        game._mob_died(next(iter(game.mobs)))  # ruff: ignore[private-member-access]
        dropped = dropped or any(
            f.stack.item.name == SLIME.drop for f in game.floating_items
        )
    assert dropped


def test_slimes_appear_at_night_only(content: Content) -> None:
    """They spawn near the player in the dark, and fade in daylight."""
    day = make_game(content)
    day.ticks = NOON
    for _ in range(600):
        day.tick(TickInput())
    assert not day.mobs
    night = make_game(content)
    night.ticks = MIDNIGHT
    for _ in range(600):
        night.tick(TickInput())
        night.player.vitals.health = MAX_HEALTH
    assert night.mobs
    assert sum(not m.kind.boss for m in night.mobs.values()) <= 3  # ruff: ignore[magic-value-comparison]
    night.ticks = NOON
    for _ in range(3000):
        night.tick(TickInput())
        night.player.vitals.health = MAX_HEALTH
    assert not night.mobs


def test_an_unaware_creature_out_of_sight_leaves_and_makes_room(
    content: Content,
) -> None:
    """One that never found the player does not hold a place of the quota."""
    game = make_game(content)
    game.views[0] = (VIEW_WIDTH, 360)
    game.ticks = MIDNIGHT
    # Out of sight (behind a wall) and out of hearing, so it never notices
    # the player.
    stone = content.blocks.id_of("stone")
    for row in range(-30, GROUND // TILE):
        game.tilemap.set(12, row, stone)
    lost = add_slime(game, game.player.body.x + 26 * TILE)
    # In sight, so it knows where the player is.
    seen = add_slime(game, game.player.body.x + 8 * TILE)
    ids = {id(m): i for i, m in game.mobs.items()}
    for _ in range(IDLE_TICKS - 5):
        game.tick(TickInput())
        game.player.vitals.health = MAX_HEALTH
    assert ids[id(lost)] in game.mobs
    for _ in range(10):
        game.tick(TickInput())
    assert ids[id(lost)] not in game.mobs
    assert ids[id(seen)] in game.mobs


def test_creatures_never_spawn_in_view(content: Content) -> None:
    """New creatures appear beyond the edge of what the player sees."""
    game = make_game(content)
    game.views[0] = (VIEW_WIDTH, 360)
    game.ticks = MIDNIGHT
    centre = game.player.body.center[0]
    for _ in range(2000):
        game.mobs.clear()
        game._spawn_mob()  # ruff: ignore[private-member-access]
        for mob in game.mobs.values():
            assert abs(mob.body.center[0] - centre) >= VIEW_WIDTH / 2


def test_bats_hang_from_ceilings(content: Content) -> None:
    """A lone bat hangs from a ceiling; a player or a hit wakes it."""
    tilemap = flat_world(content)
    stone = content.blocks.id_of("dirt")
    for x in range(-10, 10):
        tilemap.set(x, 0, stone)
    physics = content.game.physics
    bat = Mob(KINDS["bat"], (0, 4 * TILE))
    far = (200 * TILE, 5 * TILE)
    for _ in range(300):
        bat.tick(tilemap, physics, TILE, far)
    assert bat.roosting
    hung = (bat.body.x, bat.body.y)
    for _ in range(30):
        bat.tick(tilemap, physics, TILE, far)
    assert (bat.body.x, bat.body.y) == hung
    bat.tick(tilemap, physics, TILE, (hung[0], hung[1] + 2 * TILE))
    assert not bat.roosting
    bat.roosting = True
    bat.hit(1, hung[0] - 10)
    assert not bat.roosting


def walled_in(content: Content, left: int, right: int) -> TileMap:
    """Wall in the flat world's air: a ceiling and walls round `left..right`.

    Returns:
        TileMap: The flat world with a pen of free tiles between the walls,
        from the ground up to a ceiling six tiles above it.

    """
    tilemap = flat_world(content)
    stone = content.blocks.id_of("dirt")
    for y in range(3, 10):
        tilemap.set(left - 1, y, stone)
        tilemap.set(right + 1, y, stone)
    for x in range(left - 1, right + 2):
        tilemap.set(x, 3, stone)
    return tilemap


def spread_out(
    content: Content, kind: str, count: int, ticks: int = 300
) -> list[Mob]:
    """Pack creatures of a kind on one spot of a small pen and let them be.

    Returns:
        list[Mob]: The creatures, after `ticks` ticks of the game's own
        creature logic with nobody about.

    """
    tilemap = walled_in(content, -3, 3)
    physics = content.game.physics
    size = KINDS[kind].size
    mobs = {
        index: Mob(KINDS[kind], (-size[0] / 2, 7 * TILE - size[1]))
        for index in range(1, count + 1)
    }
    far = (200 * TILE, 5 * TILE)
    for _ in range(ticks):
        spread_apart(mobs, tilemap, TILE)
        for mob in mobs.values():
            mob.tick(tilemap, physics, TILE, far)
    return list(mobs.values())


@pytest.mark.parametrize("kind", ["spider", "bat"])
def test_creatures_walled_in_together_spread_out(
    content: Content, kind: str
) -> None:
    """Spiders and bats started on one spot of a small pen do not stack."""
    mobs = spread_out(content, kind, 4)
    for a, b in pairwise(sorted(mobs, key=lambda m: m.body.x)):
        assert b.body.x - a.body.x > 0.3 * a.body.w or (
            abs(a.body.y - b.body.y) > 0.5 * a.body.h
        )
    xs = {round(mob.body.x) for mob in mobs}
    assert len(xs) > 1
    for mob in mobs:
        assert mob.body.x >= -3 * TILE
        assert mob.body.x + mob.body.w <= 4 * TILE


@pytest.mark.parametrize("kind", ["spider", "bat"])
def test_spreading_is_deterministic(content: Content, kind: str) -> None:
    """The same crowd spreads out the same way every time."""

    def places() -> list[tuple[float, float]]:
        return [
            (mob.body.x, mob.body.y)
            for mob in spread_out(content, kind, 3, ticks=80)
        ]

    assert places() == places()


def test_spreading_is_gentle_and_only_for_the_same_kind(
    content: Content,
) -> None:
    """Strangers and kinds that do not spread are left where they stand."""
    tilemap = walled_in(content, -3, 3)
    spider = Mob(KINDS["spider"], (0.0, GROUND - 18))
    zombies = [Mob(KINDS["zombie"], (TILE, GROUND - 46)) for _ in range(2)]
    other = Mob(KINDS["scorpion"], (0.0, GROUND - 18))
    mobs = {1: spider, 2: other, 3: zombies[0], 4: zombies[1]}
    for _ in range(50):
        spread_apart(mobs, tilemap, TILE)
    assert (spider.body.x, other.body.x) == (0.0, 0.0)
    assert [z.body.x for z in zombies] == [TILE, TILE]
    # Two spiders on one spot part by well under a pixel in a tick.
    twin = Mob(KINDS["spider"], (0.0, GROUND - 18))
    spread_apart({1: spider, 5: twin}, tilemap, TILE)
    assert 0 < twin.body.x - spider.body.x < 1.0
    assert spider.body.x < 0.0 < twin.body.x


def test_spreading_keeps_a_walker_on_its_feet(content: Content) -> None:
    """A nudge is not a move: a spider still counts as standing."""
    tilemap = walled_in(content, -3, 3)
    mobs = {
        1: Mob(KINDS["spider"], (0.0, GROUND - 18)),
        2: Mob(KINDS["spider"], (0.0, GROUND - 18)),
    }
    for mob in mobs.values():
        mob.body.collisions.down = True
    spread_apart(mobs, tilemap, TILE)
    assert all(mob.body.collisions.down for mob in mobs.values())


def test_a_hostile_only_stays_alert_to_a_player_it_can_answer(
    content: Content,
) -> None:
    """Seeing a player from beyond its reach, or from a perch, is no alert."""
    game = make_game(content)
    game.mobs.clear()
    bat = Mob(KINDS["bat"], (game.player.body.x + 40 * TILE, 4 * TILE))
    game.mobs[900] = bat
    # Open sky between them, but the player is out of the bat's reach.
    for _ in range(60):
        game._hunts(900, bat, game.player)  # ruff: ignore[private-member-access]
        game.ticks += 1
    assert not bat.alert
    # Within its reach it notices and closes in.
    bat.body.x = game.player.body.x + 15 * TILE
    bat.body.y = 5 * TILE
    for _ in range(12):
        game._hunts(900, bat, game.player)  # ruff: ignore[private-member-access]
        game.ticks += 1
    assert bat.alert
    # A hanging bat only stirs for something close.
    bat.alert = 0
    bat.roosting = True
    for _ in range(12):
        game._hunts(900, bat, game.player)  # ruff: ignore[private-member-access]
        game.ticks += 1
    assert not bat.alert


def test_mobs_are_synced_to_clients(content: Content) -> None:
    """Clients get the creatures and the death counter."""
    from sch5n.server.server import Server  # ruff: ignore[import-outside-top-level]
    from tests.test_server import join, step  # ruff: ignore[import-outside-top-level]

    server = Server(
        content, flat_world(content), GameSetup(seed=1, spawn=(0, 0))
    )
    alice = join(server, content)
    add_slime(server.game, 600)
    server.game.player.deaths = 2
    step(server, [alice], 2)
    assert alice.world is not None
    assert [m.kind.name for m in alice.world.mobs.values()] == ["slime"]
    assert alice.world.player is not None
    assert alice.world.player.deaths == 2  # ruff: ignore[magic-value-comparison]


def test_no_creatures_appear_next_to_a_torch(content: Content) -> None:
    """Lights keep the dark away from where they shine."""
    game = make_game(content)
    game.ticks = MIDNIGHT
    torch = content.blocks.id_of("torch")
    for x in range(-60, 60, 4):
        game.tilemap.set(x, 9, torch)
    for _ in range(900):
        game.tick(TickInput())
    assert not game.mobs


def test_zombies_hit_harder_and_drop_cloth(content: Content) -> None:
    """A zombie is tougher than a slime; its touch hurts more."""
    zombie = KINDS["zombie"]
    assert zombie.health > SLIME.health
    assert zombie.damage > SLIME.damage
    assert zombie.drop in content.items
    game = make_game(content)
    mob = Mob(zombie, (game.player.body.x, GROUND - zombie.size[1]))
    game.mobs[500] = mob
    before = game.player.vitals.health
    game.tick(TickInput())
    assert game.player.vitals.health == before - zombie.damage


@pytest.mark.parametrize("name", ["zombie", "spider", "bat", "dune_shambler"])
def test_chasers_do_not_stack_on_one_spot(content: Content, name: str) -> None:
    """Hostiles that arrive together stand side by side, still in touch."""
    game = make_game(content)
    game.ticks = MIDNIGHT
    kind = KINDS[name]
    y = GROUND - kind.size[1] if not kind.flying else GROUND - 2 * TILE
    for index in range(3):
        game.mobs[500 + index] = Mob(kind, (6 * TILE, y))
    touched: set[int] = set()
    for _ in range(500):
        game.player.hurt_cooldown = 10_000
        game.tick(TickInput())
        touched.update(
            i
            for i, mob in game.mobs.items()
            if mob.body.rect.collides(game.player.body.rect)
        )
    centres = sorted(mob.body.center[0] for mob in game.mobs.values())
    assert len(centres) == len(touched)
    # No two within a fifth of a tile of each other, as they were.
    assert min(b - a for a, b in pairwise(centres)) > TILE / 5
    assert touched == {500, 501, 502}


@pytest.mark.parametrize("name", ["bat", "zombie"])
def test_the_tail_of_a_shove_does_not_shake_a_creature_on_its_target(
    content: Content, name: str
) -> None:
    """Standing on a player, a weak shove does not push it out of its spot.

    It would walk back in and be pushed out again, tick after tick.
    """
    game = make_game(content)
    kind = KINDS[name]
    physics = content.game.physics
    target = game.player.body.center
    y = GROUND - 2 * TILE if kind.flying else GROUND - kind.size[1]
    mob = Mob(kind, (target[0] - kind.size[0] / 2 + 4, y))
    mob.tick(game.tilemap, physics, TILE, target)
    mob.knock = kind.speed * 0.7
    xs = []
    for _ in range(60):
        mob.tick(game.tilemap, physics, TILE, target)
        xs.append(mob.body.x)
    steps = [b - a for a, b in pairwise(xs) if abs(b - a) > MOVED]
    assert sum(a * b < 0 for a, b in pairwise(steps)) <= 1


def test_both_kinds_spawn_at_night(content: Content) -> None:
    """Over many tries the dark brings slimes and zombies."""
    game = make_game(content)
    seen = {game._pick_kind().name for _ in range(200)}  # ruff: ignore[private-member-access]
    assert seen == {
        k.name
        for k in KINDS.values()
        if k.weight and not k.deep and k.biome is None
    }
    deep = {game._pick_kind(190).name for _ in range(300)}  # ruff: ignore[private-member-access]
    assert "magma_slime" in deep
    assert not deep & {"dune_shambler", "frostbone"}
    desert = {game._pick_kind(0, "desert").name for _ in range(300)}  # ruff: ignore[private-member-access]
    assert "dune_shambler" in desert
    assert "frostbone" not in desert
    snowy = {game._pick_kind(0, "tundra").name for _ in range(300)}  # ruff: ignore[private-member-access]
    assert "frostbone" in snowy


def test_the_boss_comes_once_and_drops_a_lot(content: Content) -> None:
    """At night one slime baron may appear; killing it drops many balls."""
    boss = KINDS[BOSS]
    assert boss.boss
    assert boss.weight == 0
    game = make_game(content)
    game.ticks = MIDNIGHT
    game.slime_kills = SLIMES_FOR_BOSS
    for _ in range(12000):
        game.tick(TickInput())
        game.player.vitals.health = MAX_HEALTH
        if any(m.kind.boss for m in game.mobs.values()):
            break
    assert sum(m.kind.boss for m in game.mobs.values()) == 1
    assert game.slime_kills == 0
    assert any("come to call" in text for text in game.announcements)
    for _ in range(600):
        game.tick(TickInput())
        game.player.vitals.health = MAX_HEALTH
    assert sum(m.kind.boss for m in game.mobs.values()) <= 1
    game.announcements.clear()
    mob_id = next(i for i, m in game.mobs.items() if m.kind.boss)
    game._mob_died(mob_id)  # ruff: ignore[private-member-access]
    assert any(
        f.stack.item.name == boss.drop and f.stack.amount == boss.drop_amount
        for f in game.floating_items
    )
    assert any("fell" in text for text in game.announcements)


def test_the_boss_needs_slime_kills_and_comes_once_a_night(
    content: Content,
) -> None:
    """No baron before enough slimes die; none twice in one night."""
    game = make_game(content)
    game.ticks = MIDNIGHT
    for _ in range(3000):
        game.tick(TickInput())
        game.player.vitals.health = MAX_HEALTH
    assert not any(m.kind.boss for m in game.mobs.values())
    for index in range(SLIMES_FOR_BOSS):
        game.mobs[900 + index] = Mob(SLIME, (0, 0))
        game._mob_died(900 + index)  # ruff: ignore[private-member-access]
    assert game.slime_kills == SLIMES_FOR_BOSS
    for _ in range(12000):
        game.tick(TickInput())
        game.player.vitals.health = MAX_HEALTH
        if any(m.kind.boss for m in game.mobs.values()):
            break
    king = next(i for i, m in game.mobs.items() if m.kind.boss)
    game._mob_died(king)  # ruff: ignore[private-member-access]
    game.slime_kills = SLIMES_FOR_BOSS
    for _ in range(3000):
        game.tick(TickInput())
        game.player.vitals.health = MAX_HEALTH
    assert not any(m.kind.boss for m in game.mobs.values())
    assert game.slime_kills == SLIMES_FOR_BOSS


def test_bats_fly_to_the_player_without_falling(content: Content) -> None:
    """A bat hovers in the air and closes in on a player in sight."""
    bat = KINDS["bat"]
    assert bat.flying
    game = make_game(content)
    start = (game.player.body.x + 6 * TILE, GROUND - 6 * TILE)
    mob = Mob(bat, start)
    game.mobs[700] = mob
    for _ in range(20):
        game.tick(TickInput())
        game.player.vitals.health = MAX_HEALTH
    assert mob.body.y < GROUND - bat.size[1] - 2 * TILE  # still in the air
    gap = abs(mob.body.center[0] - game.player.body.center[0])
    assert gap < 6 * TILE


def test_a_bat_bite_is_light(content: Content) -> None:
    """A bat touching the player takes one health."""
    bat = KINDS["bat"]
    game = make_game(content)
    mob = Mob(bat, (game.player.body.x, game.player.body.y))
    game.mobs[701] = mob
    before = game.player.vitals.health
    game.tick(TickInput())
    assert game.player.vitals.health == before - bat.damage


def test_swords_hit_harder_than_tools(content: Content) -> None:
    """Every metal has a sword; damage grows with the metal."""
    damage = {
        name: content.items[f"{name}_sword"].spec.damage
        for name in ("wooden", "stone", "copper", "iron", "gold", "platinum")
    }
    assert list(damage.values()) == sorted(damage.values())
    assert damage["iron"] > content.items["iron_axe"].spec.damage
    assert damage["platinum"] > KINDS["slime"].health


def test_one_sword_blow_can_kill_a_slime(content: Content) -> None:
    """A gold sword kills a slime in a single swing."""
    game = make_game(content)
    player = game.player
    sword = content.items["platinum_sword"]
    player.inventory.slots[player.inventory.selected] = ItemStack(sword)
    slime = add_slime(game, player.body.x + 2 * TILE)
    tile = (int(slime.body.center[0] // TILE), 9)
    for _ in range(3 * sword.spec.use_time):
        game.tick(TickInput(use=True, target=tile))
        if not game.mobs:
            break
    assert not game.mobs


def drop_from(game: Game, tiles: int) -> int:
    """Let the player fall from `tiles` above the ground.

    Returns:
        int: Health lost.

    """
    player = game.player
    player.body.y = GROUND - player.body.h - tiles * TILE
    player.reset_fall()
    player.body.vy = 0.0
    before = player.vitals.health
    for _ in range(200):
        game.tick(TickInput())
    return before - player.vitals.health


def test_short_falls_are_safe_and_long_ones_hurt(content: Content) -> None:
    """Landing from a few tiles is harmless; a high fall costs health."""
    game = make_game(content)
    assert drop_from(game, 3) == 0
    assert drop_from(game, 12) == 5  # ruff: ignore[magic-value-comparison]


def test_admins_shrug_off_falls(content: Content) -> None:
    """Admins take no fall damage."""
    game = make_game(content, GameMode.ADMIN)
    assert drop_from(game, 20) == 0


def add_boss(game: Game, kind: str = BOSS, mob_id: int = 900) -> Mob:
    """Put a boss on the ground eight tiles to the right of the player.

    Returns:
        Mob: The boss, ready to start a move at once.

    """
    spec = KINDS[kind]
    boss = Mob(spec, (game.player.body.x + 8 * TILE, GROUND - spec.size[1]))
    boss.rest = 0
    game.mobs[mob_id] = boss
    return boss


def run_boss(game: Game, ticks: int) -> None:
    """Advance a night game, keeping the player alive."""
    for _ in range(ticks):
        game.tick(TickInput())
        game.player.vitals.health = MAX_HEALTH


def bosses(game: Game) -> list[Mob]:
    """Find the boss and its heirs.

    Returns:
        list[Mob]: Every boss creature in the game.

    """
    return [m for m in game.mobs.values() if m.kind.boss]


def test_the_baron_wobbles_then_bounces_and_leaves_puddles(
    content: Content,
) -> None:
    """The wobble warns for a second, standing still; then it bounces off."""
    game = make_game(content)
    game.ticks = MIDNIGHT
    boss = add_boss(game)
    run_boss(game, 6)
    assert boss.act == ACT_WOBBLE
    start = boss.body.x
    for _ in range(WOBBLE_TICKS - 12):
        run_boss(game, 1)
        assert boss.act == ACT_WOBBLE
        assert boss.body.x == pytest.approx(start, abs=1)
    airborne = False
    for _ in range(400):
        run_boss(game, 1)
        airborne = airborne or (boss.act == ACT_BOUNCE and boss.body.vy != 0)
        if not boss.act and airborne:
            break
    assert airborne
    assert not boss.act
    assert boss.body.x < start - 4 * TILE  # it went towards the player
    assert len(game.puddles) == boss.kind.bounces  # one per landing
    assert all(p.y == GROUND for p in game.puddles)
    assert boss.rest > 0  # then it rests, which is the time to strike


def test_the_baron_rebounds_off_walls(content: Content) -> None:
    """A wall in the way turns the bounce round."""
    game = make_game(content)
    game.ticks = MIDNIGHT
    dirt = content.blocks.id_of("dirt")
    for row in range(10 - 8, 10):
        game.tilemap.set(-3, row, dirt)
    boss = add_boss(game)
    turned = False
    for _ in range(500):
        run_boss(game, 1)
        if boss.act == ACT_BOUNCE and boss.bounce_dir > 0:
            turned = True
            break
    assert turned


def test_the_baron_puffs_up_then_lobs_three_globs(content: Content) -> None:
    """Every second move is a lob: a warning, then three sticky globs."""
    game = make_game(content)
    game.ticks = MIDNIGHT
    boss = add_boss(game)
    boss.turn = 1
    run_boss(game, 4)
    assert boss.act == ACT_PUFF
    for _ in range(PUFF_TICKS - 8):
        run_boss(game, 1)
        assert boss.act == ACT_PUFF
        assert not game.projectiles
    run_boss(game, 8)
    globs = [p for p in game.projectiles.values() if p.sticky]
    assert len(globs) == len(GLOB_SPREAD)
    assert all(p.hostile and p.item == GLOB_ITEM for p in globs)
    assert not boss.act


def test_a_glob_that_lands_leaves_a_puddle(content: Content) -> None:
    """The ground below where a glob struck gets a puddle; none for arrows."""
    game = make_game(content)
    game.projectiles[0] = Projectile(
        GLOB_ITEM, 100, GROUND - 40, 0, 6, 2, hostile=True, sticky=True
    )
    game.projectiles[1] = Projectile(
        "arrow", 300, GROUND - 40, 0, 6, 2, hostile=True
    )
    for _ in range(30):
        game.tick(TickInput())
        game.player.vitals.health = MAX_HEALTH
    assert not game.projectiles
    assert [(p.x, p.y) for p in game.puddles] == [(112, GROUND)]


def test_puddles_slow_players_for_a_while_and_dry_up(content: Content) -> None:
    """Standing in jelly sticks a player; it wears off after leaving."""
    game = make_game(content)
    player = game.player
    effects = player.vitals.effects
    game.tick(TickInput())
    puddle = Puddle(player.body.center[0], player.body.y + player.body.h, 30)
    game.puddles.append(puddle)
    game.tick(TickInput())
    assert effects.has(EffectKind.STICKY)
    assert effects.speed_factor() < 1.0
    assert effects.jump_factor() < 1.0
    for _ in range(40):
        game.tick(TickInput())
    assert not game.puddles
    assert effects.has(EffectKind.STICKY)  # it lingers a little
    for _ in range(STICKY_TICKS + 2):
        game.tick(TickInput())
    assert not effects.has(EffectKind.STICKY)
    assert PUDDLE_TICKS > STICKY_TICKS


def test_a_player_walks_slower_in_jelly(content: Content) -> None:
    """The slowdown is real movement, not just a label."""

    def distance(*, sticky: bool) -> float:
        game = make_game(content)
        player = game.player
        game.tick(TickInput())
        start = player.body.x
        for _ in range(60):
            if sticky:
                player.vitals.effects.apply(EffectKind.STICKY, 10)
            game.tick(TickInput(move_x=1))
        return player.body.x - start

    assert distance(sticky=True) < distance(sticky=False) * 0.7


def test_the_baron_splits_when_badly_hurt_and_does_not_summon(
    content: Content,
) -> None:
    """Below a third of its health it quivers, then becomes two heirs."""
    game = make_game(content)
    game.ticks = MIDNIGHT
    boss = add_boss(game)
    boss.rest = 10**6
    boss.health = boss.kind.health // 2
    run_boss(game, 120)
    assert bosses(game) == [boss]  # half health calls for nothing
    assert not any(m.kind is SLIME for m in game.mobs.values())
    game.announcements.clear()
    boss.health = boss.kind.health // 3
    run_boss(game, 6)
    assert boss.act == "split"
    run_boss(game, SPLIT_TICKS)
    heirs = bosses(game)
    assert boss not in heirs
    assert [m.kind.name for m in heirs] == ["slime_baronet"] * 2
    assert sum(m.health for m in heirs) <= boss.kind.health // 3
    assert all(m.health < m.kind.health + 1 for m in heirs)
    assert any("splits in two" in text for text in game.announcements)
    assert heirs[0].body.x != heirs[1].body.x


def shoot_dead(game: Game, mob: Mob) -> None:
    """Kill a creature with a player's arrow, the way a bow would."""
    x, y = mob.body.center
    game.projectiles[len(game.projectiles) + 500] = Projectile(
        "arrow", x, y, 0, 0, 99, hostile=False
    )
    game.tick(TickInput())


def test_the_heirs_bounce_and_the_boss_falls_with_the_last(
    content: Content,
) -> None:
    """A baronet only bounces; the baron has fallen when both are dead."""
    game = make_game(content)
    game.ticks = MIDNIGHT
    one = add_boss(game, "slime_baronet", 901)
    two = add_boss(game, "slime_baronet", 902)
    two.body.x += 3 * TILE
    run_boss(game, 6)
    assert one.act == ACT_WOBBLE
    assert KINDS["slime_baronet"].moves == ("bounce",)
    assert KINDS["slime_baronet"].health < KINDS[BOSS].health // 2
    game.announcements.clear()
    shoot_dead(game, one)
    assert not any("fell" in text for text in game.announcements)
    assert any(
        f.stack.item.name == "slime_ball"
        and f.stack.amount == KINDS["slime_baronet"].drop_amount
        for f in game.floating_items
    )
    shoot_dead(game, two)
    assert any("Slime Baron fell" in text for text in game.announcements)


def test_sleeping_in_a_bed_is_not_instant(content: Content) -> None:
    """At night a bed lets you lie down; the morning comes over time."""
    from sch5n.game.session import MORNING  # ruff: ignore[import-outside-top-level]

    game = make_game(content)
    player = game.player
    bed = (int(player.body.x // TILE) + 1, 9)
    game.tilemap.set(*bed, content.blocks.id_of("bed"))
    game.ticks = MIDNIGHT
    slime = add_slime(game, player.body.x + 3 * TILE)
    assert game.sleep_in(player, bed)
    assert not player.sleeping  # a creature is near
    assert any("cannot sleep" in text for text in game.announcements)
    del game.mobs[next(iter(game.mobs))]
    assert slime
    assert game.sleep_in(player, bed)
    assert player.sleeping
    assert game.clock == MIDNIGHT  # nothing skipped yet
    for _ in range(3):
        game.tick(TickInput())
    assert game.clock > MIDNIGHT + 100
    assert phase(game.clock, game.config.tick_rate) != pytest.approx(MORNING)
    for _ in range(3000):
        game.tick(TickInput())
        if not player.sleeping:
            break
    assert not player.sleeping
    assert phase(game.clock, game.config.tick_rate) == pytest.approx(
        MORNING, abs=0.01
    )
    game.announcements.clear()
    assert game.sleep_in(player, bed)  # by day nothing happens
    assert not player.sleeping


def test_everyone_must_be_in_bed_and_a_hit_wakes_you(content: Content) -> None:
    """The night only runs fast with all players asleep; damage gets you up."""
    game = make_game(content)
    first = game.player
    second = game.players[game.add_player("bob")]
    bed = (int(first.body.x // TILE) + 1, 9)
    game.tilemap.set(*bed, content.blocks.id_of("bed"))
    game.ticks = MIDNIGHT
    assert game.sleep_in(first, bed)
    start = game.clock
    game.tick(TickInput())
    assert game.clock == start + 1  # bob is up
    assert any("1/2 sleeping" in text for text in game.announcements)
    second.body.x, second.body.y = first.body.x, first.body.y
    assert game.sleep_in(second, bed)
    game.tick(TickInput())
    assert game.clock > start + 50
    game.hurt_player(first, 1, "was hit")
    assert not first.sleeping
    start = game.clock
    game.tick(TickInput())
    assert game.clock == start + 1


def test_a_new_day_is_announced_at_sunrise(content: Content) -> None:
    """Each sunrise says which day begins; sleeping through the night too."""
    game = make_game(content)
    rate = game.config.tick_rate
    game.announcements.clear()
    game.ticks = round((1 - (START - SUNRISE)) * DAY_SECONDS * rate) - 3
    for _ in range(10):
        game.tick(TickInput())
    assert game.announcements.count("Day 2 begins") == 1
    for _ in range(10):
        game.tick(TickInput())
    assert game.announcements.count("Day 2 begins") == 1


def swing_at(game: Game, sword_name: str, x: float) -> list[int]:
    """Swing a sword at a slime and record the swing's progress at hits.

    Returns:
        list[int]: Health the slime had after each tick.

    """
    content = game.content
    player = game.player
    player.inventory.slots[player.inventory.selected] = ItemStack(
        content.items[sword_name]
    )
    slime = add_slime(game, x)
    slime.health = 10**6
    tile = (int(slime.body.center[0] // TILE), 9)
    healths = []
    for _ in range(4 * content.items[sword_name].spec.use_time):
        game.tick(TickInput(use=True, target=tile))
        healths.append(slime.health)
    return healths


def test_swords_only_hurt_what_the_blade_touches(content: Content) -> None:
    """A slime out of the blade's reach is never hurt; one in reach is."""
    near = swing_at(make_game(content), "iron_sword", 2 * TILE)
    far = swing_at(make_game(content), "iron_sword", 8 * TILE)
    assert min(near) < near[0]
    assert len(set(far)) == 1


def test_each_swing_hits_a_creature_once(content: Content) -> None:
    """One slash cannot hit the same creature on every tick."""
    healths = swing_at(make_game(content), "iron_sword", 2 * TILE)
    iron = content.items["iron_sword"].spec
    drops = [a - b for a, b in pairwise(healths) if b < a]
    swings = 4
    assert 1 <= len(drops) <= swings
    assert all(drop >= iron.damage for drop in drops)


def test_sword_swings_follow_a_combo(content: Content) -> None:
    """Back to back swings go overhead, underhand, stab, then start over."""
    game = make_game(content)
    player = game.player
    sword = content.items["iron_sword"]
    player.inventory.slots[player.inventory.selected] = ItemStack(sword)
    tile = (int((player.body.x + 2 * TILE) // TILE), 9)
    styles = []
    last = None
    for _ in range(8 * sword.spec.use_time):
        game.tick(TickInput(use=True, target=tile))
        swing = player.swing
        if swing is not None and swing is not last:
            last = swing
            styles.append(swing.style)
    assert styles[:4] == [0, 1, 2, 0]


def test_rabbits_come_out_by_day_run_away_and_are_harmless(
    content: Content,
) -> None:
    """Rabbits spawn on grass in daylight, flee players and hurt nobody."""
    tiles = TileMap(content.blocks)
    tiles.terrain = Terrain(content.blocks, 2)
    game = Game(content, tiles, GameSetup(seed=1, spawn=(0, 0)))
    game.ticks = 0
    game.time_offset = 0
    game.set_time(0.5)
    rabbits: list[Mob] = []
    for _ in range(20000):
        game.player.vitals.health = MAX_HEALTH
        game.tick(TickInput())
        rabbits = [m for m in game.mobs.values() if m.kind.name == "rabbit"]
        if rabbits:
            break
    assert rabbits
    assert all(m.kind.damage == 0 for m in rabbits)


def test_rabbits_flee_from_the_player(content: Content) -> None:
    """A rabbit near a player hops away rather than closing in."""
    game = make_game(content)
    kind = KINDS["rabbit"]
    mob = Mob(kind, (game.player.body.x + 3 * TILE, GROUND - kind.size[1]))
    game.mobs[1] = mob
    start = mob.body.center[0] - game.player.body.center[0]
    for _ in range(240):
        game.player.vitals.health = MAX_HEALTH
        game.tick(TickInput())
    assert 1 in game.mobs
    assert mob.body.center[0] - game.player.body.center[0] > start


def test_birds_fly_about_and_keep_away_from_players(content: Content) -> None:
    """A bird stays in the air, drifts about, and flies from a close player."""
    game = make_game(content)
    kind = KINDS["bird"]
    bird = Mob(kind, (game.player.body.x + 4 * TILE, GROUND - 6 * TILE))
    game.mobs[1] = bird
    height = bird.body.y
    start = bird.body.center[0] - game.player.body.center[0]
    for _ in range(200):
        game.player.vitals.health = MAX_HEALTH
        game.tick(TickInput())
    assert 1 in game.mobs
    assert abs(bird.body.y - height) < 3 * TILE
    assert bird.body.center[0] - game.player.body.center[0] > start
    assert game.player.vitals.health == MAX_HEALTH


def test_a_bird_is_worth_a_feather_first() -> None:
    """The feather is a bird's loot; the stick is the extra."""
    assert KINDS["bird"].drop == "feather"
    assert KINDS["bird"].extra_drop == "stick"


def test_sheep_graze_by_day_harmlessly_and_drop_cloth(
    content: Content,
) -> None:
    """Sheep come out on grass, never fight, and are worth cloth.

    Which animal comes out is random, so a few games are tried until one
    has sheep.
    """
    assert KINDS["sheep"].drop == "cloth"
    sheep: list[Mob] = []
    for seed in range(1, GRAZING_GAMES + 1):
        tiles = TileMap(content.blocks)
        tiles.terrain = Terrain(content.blocks, 2)
        game = Game(content, tiles, GameSetup(seed=seed, spawn=(0, 0)))
        game.ticks = 0
        game.time_offset = 0
        game.set_time(0.5)
        for _ in range(GRAZING_TICKS):
            game.player.vitals.health = MAX_HEALTH
            game.tick(TickInput())
            sheep = [m for m in game.mobs.values() if m.kind.name == "sheep"]
            if sheep:
                break
        if sheep:
            break
    assert sheep
    assert all(m.kind.damage == 0 and m.kind.peaceful for m in sheep)


def test_a_sheep_leaves_cloth_and_meat(content: Content) -> None:
    """Killing a sheep drops its cloth and also raw meat."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    game.mobs[7] = Mob(KINDS["sheep"], (200.0, 100.0))
    game._mob_died(7)  # ruff: ignore[private-member-access]
    names = {f.stack.item.name for f in game.floating_items}
    assert names == {"cloth", "raw_meat"}


def test_a_frostbone_also_leaves_a_snowball(content: Content) -> None:
    """Frostbones of the tundra drop snowballs alongside their arrows."""
    assert KINDS["frostbone"].extra_drop == "snowball"
    assert KINDS["frostbone"].extra_drop in content.items


def test_plank_floors_breed_skeletons(content: Content) -> None:
    """Creatures born on planks, like in mineshafts, are mostly skeletons."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    kinds = [game._pick_kind(100, None, "oak_planks").name for _ in range(80)]  # ruff: ignore[private-member-access]
    assert kinds.count("skeleton") > len(kinds) // 3
    plain = [game._pick_kind(100, None, "grass").name for _ in range(80)]  # ruff: ignore[private-member-access]
    assert plain.count("skeleton") < kinds.count("skeleton")


def test_wolves_prowl_the_plains_only(content: Content) -> None:
    """Wolves are fast hostile meat-droppers that only come from plains."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    assert KINDS["wolf"].speed > KINDS["zombie"].speed
    assert not KINDS["wolf"].peaceful
    plains = {game._pick_kind(0, "plains").name for _ in range(300)}  # ruff: ignore[private-member-access]
    desert = {game._pick_kind(0, "desert").name for _ in range(300)}  # ruff: ignore[private-member-access]
    assert "wolf" in plains
    assert "wolf" not in desert


def test_picking_a_kind_never_fails_high_above_the_ground(
    content: Content,
) -> None:
    """On a mountain top (negative rows) creatures can still be picked."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    kinds = {game._pick_kind(-40, "plains").name for _ in range(200)}  # ruff: ignore[private-member-access]
    assert kinds
    assert "magma_slime" not in kinds
    assert game._pick_kind(-40, "no_such_biome").name  # ruff: ignore[private-member-access]


def test_shears_take_wool_from_a_sheep_once_in_a_while(
    content: Content,
) -> None:
    """Shearing drops cloth, spares the sheep and waits for the wool."""
    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]

    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    sheep = Mob(KINDS["sheep"], (3 * size, 10 * size - KINDS["sheep"].size[1]))
    game.mobs[1] = sheep
    game.inventory.slots[3] = ItemStack(content.items["shears"])
    game.inventory.select(3)
    for _ in range(60):
        game.tick(TickInput(place=True, target=(3, 9)))
    assert 1 in game.mobs
    assert sheep.fleece > 0
    # The magnet may already have brought some of it in.
    lying = [f.stack for f in game.floating_items]
    cloth = [
        s
        for s in [*lying, *game.inventory.slots]
        if s and s.item.name == "cloth"
    ]
    assert sum(s.amount for s in cloth) == 2  # ruff: ignore[magic-value-comparison]


def test_a_shorn_sheep_drops_no_cloth(content: Content) -> None:
    """Killing a sheep whose wool is gone only yields meat."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    sheep = Mob(KINDS["sheep"], (3 * size, 10 * size - KINDS["sheep"].size[1]))
    sheep.fleece = 100
    game.mobs[1] = sheep
    game._mob_died(1)  # ruff: ignore[private-member-access]
    names = {f.stack.item.name for f in game.floating_items}
    assert "cloth" not in names


def test_sheep_follow_wheat_but_flee_otherwise(content: Content) -> None:
    """A sheep walks to a player holding wheat and away from empty hands."""
    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]

    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    sheep = Mob(KINDS["sheep"], (6 * size, 10 * size - KINDS["sheep"].size[1]))
    game.mobs[1] = sheep
    for _ in range(60):
        game.tick(TickInput())
    start = sheep.body.center[0]
    game.inventory.slots[3] = ItemStack(content.items["wheat"])
    game.inventory.select(3)
    for _ in range(60):
        game.tick(TickInput())
    px = game.player.body.center[0]
    assert abs(sheep.body.center[0] - px) < abs(start - px)


def test_wheat_regrows_a_shorn_sheeps_wool(content: Content) -> None:
    """Feeding wheat to a shorn sheep brings its wool back and uses one."""
    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]

    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    sheep = Mob(KINDS["sheep"], (3 * size, 10 * size - KINDS["sheep"].size[1]))
    sheep.fleece = 1000
    game.mobs[1] = sheep
    game.inventory.slots[3] = ItemStack(content.items["wheat"], 2)
    game.inventory.select(3)
    for _ in range(60):
        game.tick(TickInput(place=True, target=(3, 9)))
    assert sheep.fleece == 0
    held = game.inventory.held
    assert held is not None
    assert held.amount == 1


def test_raw_meat_tames_a_wolf_that_then_follows(content: Content) -> None:
    """A tamed wolf comes to the player and never bites."""
    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]

    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    wolf = Mob(KINDS["wolf"], (3 * size, 10 * size - KINDS["wolf"].size[1]))
    game.mobs[1] = wolf
    game.inventory.slots[3] = ItemStack(content.items["raw_meat"], 2)
    game.inventory.select(3)
    for _ in range(60):
        game.tick(TickInput(place=True, target=(3, 9)))
    assert wolf.tamed
    assert any("tamed a wolf" in line for line in game.announcements)
    held = game.inventory.held
    assert held is not None
    assert held.amount == 1
    health = game.inventory.vitals.health
    for _ in range(300):
        game.tick(TickInput())
    assert game.inventory.vitals.health >= health
    assert abs(wolf.body.center[0] - game.player.body.center[0]) < 6 * size


def test_a_tamed_wolf_bites_a_hostile_creature(content: Content) -> None:
    """A tamed wolf hurts a zombie it touches, but not a sheep."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    y = 10 * size
    wolf = Mob(KINDS["wolf"], (3 * size, y - KINDS["wolf"].size[1]))
    wolf.tamed = True
    zombie = Mob(KINDS["zombie"], (3 * size, y - KINDS["zombie"].size[1]))
    sheep = Mob(KINDS["sheep"], (3 * size, y - KINDS["sheep"].size[1]))
    game.mobs.update({1: wolf, 2: zombie, 3: sheep})
    game._pet_bites(1, wolf)  # ruff: ignore[private-member-access]
    assert zombie.health < KINDS["zombie"].health
    assert sheep.health == KINDS["sheep"].health


def test_a_far_tamed_wolf_joins_its_player(content: Content) -> None:
    """A tamed wolf left far behind is brought to the player's side."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    wolf = Mob(KINDS["wolf"], (40 * size, 9 * size))
    wolf.tamed = True
    game.mobs[1] = wolf
    game.tick(TickInput())
    assert 1 in game.mobs
    assert abs(wolf.body.center[0] - game.player.body.center[0]) < 3 * size


def test_a_called_wolf_stands_beside_its_player(content: Content) -> None:
    """A far pet is put on free ground next to the owner, not on them."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    wolf = Mob(KINDS["wolf"], (40 * size, 9 * size))
    wolf.tamed = True
    game.mobs[1] = wolf
    game.tick(TickInput())
    owner = game.player.body
    # Neither overlapping the owner nor off the ground they stand on.
    assert not wolf.body.rect.collides(owner.rect)
    assert wolf.body.y + wolf.body.h == owner.y + owner.h
    assert abs(wolf.body.center[0] - owner.center[0]) <= 2 * size


def test_a_called_wolf_skips_the_wall_beside_its_player(
    content: Content,
) -> None:
    """In a one-tile shaft the pet is put on the free side, clear of rock."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    stone = content.blocks.id_of("stone")
    owner = game.player.body
    column = int(owner.center[0] // size)
    row = int((owner.y + owner.h) // size)
    wolf = Mob(KINDS["wolf"], (40 * size, 9 * size))
    wolf.tamed = True
    # Rock fills the left side of the owner's row and the one above.
    for beside in range(column - 4, column):
        for up in range(3):
            game.tilemap.set(beside, row - 1 - up, stone)
    game._call_pet(wolf, game.player)  # ruff: ignore[private-member-access]
    solid = content.blocks.solid
    x0 = int(wolf.body.x // size)
    x1 = int((wolf.body.x + wolf.body.w - 1) // size)
    for x in range(x0, x1 + 1):
        for y in range(int(wolf.body.y // size), row):
            assert not solid[game.tilemap.get(x, y)]
    assert wolf.body.center[0] > owner.center[0]


def test_meat_heals_a_hurt_tamed_wolf(content: Content) -> None:
    """Feeding a hurt pet restores health, and a healthy one is left be."""
    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]

    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    wolf = Mob(KINDS["wolf"], (3 * size, 10 * size - KINDS["wolf"].size[1]))
    wolf.tamed = True
    hurt = 2
    wolf.health = hurt
    game.mobs[1] = wolf
    meat = 3
    game.inventory.slots[3] = ItemStack(content.items["raw_meat"], meat)
    game.inventory.select(3)
    for _ in range(60):
        game.tick(TickInput(place=True, target=(3, 9)))
    assert wolf.health == hurt + PET_HEAL
    held = game.inventory.held
    assert held is not None
    assert held.amount == meat - 1


@pytest.mark.parametrize(
    ("kind", "bait"), [("rabbit", "carrot"), ("bird", "wheat_seeds")]
)
def test_small_animals_follow_their_bait(
    content: Content, kind: str, bait: str
) -> None:
    """Rabbits come for a carrot and birds for seeds."""
    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]

    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    mob = Mob(KINDS[kind], (6 * size, 10 * size - KINDS[kind].size[1] - size))
    game.mobs[1] = mob
    game.inventory.slots[3] = ItemStack(content.items[bait])
    game.inventory.select(3)
    px = game.player.body.center[0]
    start = abs(mob.body.center[0] - px)
    for _ in range(240):
        game.tick(TickInput())
    assert abs(mob.body.center[0] - px) < start


def test_two_fed_sheep_have_a_baby_that_grows_up(content: Content) -> None:
    """Wheat puts sheep in the mood; two of them make a small lamb."""
    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]
    from sch5n.game.mobs import GROW_TICKS  # ruff: ignore[import-outside-top-level]

    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    kind = KINDS["sheep"]
    ewe = Mob(kind, (3 * size, 10 * size - kind.size[1]))
    ram = Mob(kind, (4 * size, 10 * size - kind.size[1]))
    game.mobs.update({1: ewe, 2: ram})
    game.inventory.slots[3] = ItemStack(content.items["wheat"], 4)
    game.inventory.select(3)
    for _ in range(60):
        game.tick(TickInput(place=True, target=(3, 9)))
    assert ewe.love or ewe.breed_wait
    ram.love = 100
    for _ in range(5):
        game.tick(TickInput())
    babies = [m for m in game.mobs.values() if m.baby]
    assert len(babies) == 1
    lamb = babies[0]
    assert lamb.body.h == kind.size[1] // 2
    assert ewe.breed_wait > 0
    lamb.baby = 2
    for _ in range(3):
        lamb.tick(game.tilemap, game.config.physics, size, None)
    assert not lamb.baby
    assert lamb.body.h == kind.size[1]
    assert GROW_TICKS > 0


def test_a_baby_drops_nothing_and_does_not_bite(content: Content) -> None:
    """Killing a baby gives no loot."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    sheep = Mob(KINDS["sheep"], (3 * size, 10 * size - KINDS["sheep"].size[1]))
    sheep.make_baby()
    game.mobs[1] = sheep
    game._mob_died(1)  # ruff: ignore[private-member-access]
    assert not game.floating_items


def test_a_full_herd_does_not_breed(content: Content) -> None:
    """Breeding stops once a kind has too many creatures."""
    from sch5n.game.mobs import HERD_LIMIT  # ruff: ignore[import-outside-top-level]

    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    kind = KINDS["sheep"]
    in_love = 2
    for index in range(HERD_LIMIT):
        sheep = Mob(kind, ((3 + index % 2) * size, 10 * size - kind.size[1]))
        sheep.love = 100 if index < in_love else 0
        game.mobs[index] = sheep
    game._next_mob = HERD_LIMIT  # ruff: ignore[private-member-access]
    game._tick_breeding()  # ruff: ignore[private-member-access]
    assert len(game.mobs) == HERD_LIMIT


def test_a_pet_sits_when_clicked_with_an_empty_hand(content: Content) -> None:
    """An empty hand toggles a tamed wolf between sitting and following."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    wolf = Mob(KINDS["wolf"], (3 * size, 10 * size - KINDS["wolf"].size[1]))
    wolf.tamed = True
    game.mobs[1] = wolf
    game.inventory.slots[game.inventory.selected] = None
    for _ in range(60):
        game.tick(TickInput())
    tile = (int(wolf.body.center[0] // size), int(wolf.body.center[1] // size))
    for _ in range(15):
        game.tick(TickInput(place=True, target=tile))
    assert wolf.sitting
    spot = wolf.body.x
    for _ in range(120):
        game.tick(TickInput())
    assert wolf.body.x == spot
    for _ in range(30):
        game.tick(TickInput())
    for _ in range(15):
        game.tick(TickInput(place=True, target=tile))
    assert not wolf.sitting


def test_lamps_keep_hostile_creatures_from_spawning(content: Content) -> None:
    """A torch near the spawn spot stops night creatures coming."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    assert not game._lit_up(30, 9)  # ruff: ignore[private-member-access]
    game.tilemap.set(31, 8, content.blocks.id_of("torch"))
    assert game._lit_up(30, 9)  # ruff: ignore[private-member-access]
    assert not game._lit_up(60, 9)  # ruff: ignore[private-member-access]


def test_a_tamed_wolf_stays_when_nobody_is_near(content: Content) -> None:
    """Pets are not swept away when their player is gone or far."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    wolf = Mob(KINDS["wolf"], (3 * size, 10 * size - KINDS["wolf"].size[1]))
    wolf.tamed = True
    game.mobs[1] = wolf
    game.players.clear()
    game.tick_world()
    assert 1 in game.mobs


def test_a_night_in_bed_heals(content: Content) -> None:
    """Sleeping until morning brings health back, but not hunger."""
    game = make_game(content)
    player = game.player
    bed = (int(player.body.x // TILE) + 1, 9)
    game.tilemap.set(*bed, content.blocks.id_of("bed"))
    game.ticks = MIDNIGHT
    player.vitals.health = 3
    player.vitals.hunger = 5
    assert game.sleep_in(player, bed)
    for _ in range(3000):
        game.tick(TickInput())
        if not player.sleeping:
            break
    assert player.vitals.health == MAX_HEALTH
    assert player.vitals.hunger <= 5  # ruff: ignore[magic-value-comparison]


def test_players_cannot_hurt_tamed_wolves(content: Content) -> None:
    """A blade or an arrow passes harmlessly over a pet."""
    from sch5n.game.projectiles import Projectile  # ruff: ignore[import-outside-top-level]

    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    wolf = Mob(KINDS["wolf"], (3 * size, 10 * size - KINDS["wolf"].size[1]))
    wolf.tamed = True
    game.mobs[1] = wolf
    cx, cy = wolf.body.center
    arrow = Projectile("arrow", cx - 3, cy, 3.0, 0.0, 5, hostile=False)
    game._arrow_hit_mob(1, wolf, arrow)  # ruff: ignore[private-member-access]
    assert wolf.health == KINDS["wolf"].health
    assert 1 in game.mobs


def test_a_campfire_mends_those_who_sit_by_it(content: Content) -> None:
    """Near a campfire health returns even when too hungry to regenerate."""
    game = make_game(content)
    player = game.player
    low = 5
    player.vitals.health = low
    player.vitals.hunger = low
    for _ in range(800):
        game.tick(TickInput())
    assert player.vitals.health == low  # nothing mends it away from a fire
    x = int(player.body.center[0] // TILE) + 1
    game.tilemap.set(x, 9, content.blocks.id_of("campfire"))
    for _ in range(800):
        game.tick(TickInput())
    assert player.vitals.health > low


def test_shorn_sheep_regrow_faster_on_grass(content: Content) -> None:
    """A shorn sheep on grass loses its fleece timer twice as fast."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    kind = KINDS["sheep"]
    on_grass = Mob(kind, (3 * size, 10 * size - kind.size[1]))
    game.tilemap.set(3, 10, content.blocks.id_of("grass"))
    on_dirt = Mob(kind, (8 * size, 10 * size - kind.size[1]))
    game.tilemap.set(8, 10, content.blocks.id_of("dirt"))
    assert game._graze(on_grass) == 1  # ruff: ignore[private-member-access]
    on_grass.fleece = on_dirt.fleece = 100
    on_dirt_rate = game._graze(on_dirt)  # ruff: ignore[private-member-access]
    assert on_dirt_rate == 1
    assert game._graze(on_grass) == 2 * on_dirt_rate  # ruff: ignore[private-member-access]


def test_carrots_make_rabbits_breed(content: Content) -> None:
    """Two rabbits fed carrots have a baby; eating one still works."""
    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]

    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    kind = KINDS["rabbit"]
    first = Mob(kind, (3 * size, 10 * size - kind.size[1]))
    second = Mob(kind, (4 * size, 10 * size - kind.size[1]))
    game.mobs.update({1: first, 2: second})
    game.inventory.slots[3] = ItemStack(content.items["carrot"], 4)
    game.inventory.select(3)
    for _ in range(40):
        game.tick(TickInput(place=True, target=(3, 9)))
    assert first.love or first.breed_wait
    second.love = 100
    for _ in range(5):
        game.tick(TickInput())
    assert any(m.baby for m in game.mobs.values())


def test_a_tamed_wolf_hunts_nearby_hostiles(content: Content) -> None:
    """A pet leaves its player's side for a zombie close by, not a sheep."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    wolf = Mob(KINDS["wolf"], (2 * size, 10 * size - KINDS["wolf"].size[1]))
    wolf.tamed = True
    zombie = Mob(
        KINDS["zombie"], (9 * size, 10 * size - KINDS["zombie"].size[1])
    )
    sheep = Mob(KINDS["sheep"], (6 * size, 10 * size - KINDS["sheep"].size[1]))
    game.mobs.update({1: wolf, 2: zombie, 3: sheep})
    assert game._pet_foe(wolf) is zombie  # ruff: ignore[private-member-access]
    wolf.sitting = True
    assert game._pet_foe(wolf) is None  # ruff: ignore[private-member-access]
    wolf.sitting = False
    del game.mobs[2]
    assert game._pet_foe(wolf) is None  # ruff: ignore[private-member-access]


def test_a_bucket_takes_milk_from_a_cow(content: Content) -> None:
    """Milking fills the bucket, tires the cow, and drinking returns it."""
    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]

    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    kind = KINDS["cow"]
    cow = Mob(kind, (3 * size, 10 * size - kind.size[1]))
    game.mobs[1] = cow
    game.inventory.slots[3] = ItemStack(content.items["bucket"], 2)
    game.inventory.select(3)
    for _ in range(60):
        game.tick(TickInput(place=True, target=(3, 9)))
    assert cow.fleece > 0
    names = {s.item.name: s.amount for s in game.inventory if s}
    assert names["milk_bucket"] == 1
    assert names["bucket"] == 1
    cow.fleece = 0
    cow.baby = 5
    for _ in range(60):
        game.tick(TickInput(place=True, target=(3, 9)))
    names = {s.item.name: s.amount for s in game.inventory if s}
    assert names["milk_bucket"] == 1  # a calf gives no milk
    game.inventory.slots[:] = [None] * len(game.inventory.slots)
    game.inventory.slots[3] = ItemStack(content.items["milk_bucket"])
    game.inventory.select(3)
    game.player.vitals.hunger = 5
    for _ in range(60):
        game.tick(TickInput(use=True))
    assert game.player.vitals.hunger > 5  # ruff: ignore[magic-value-comparison]
    assert any(s and s.item.name == "bucket" for s in game.inventory)
    assert not any(s and s.item.name == "milk_bucket" for s in game.inventory)


def test_cows_follow_and_breed_on_wheat() -> None:
    """Cows are lured by wheat and drop meat."""
    kind = KINDS["cow"]
    assert kind.lure == "wheat" == kind.breed_item
    assert kind.peaceful
    assert kind.drop == "raw_meat"


def test_the_death_of_a_pet_is_announced(content: Content) -> None:
    """Losing a tamed wolf shows in chat."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    wolf = Mob(KINDS["wolf"], (3 * size, 10 * size - KINDS["wolf"].size[1]))
    wolf.tamed = True
    game.mobs[1] = wolf
    game._mob_died(1)  # ruff: ignore[private-member-access]
    assert any("tamed wolf has died" in line for line in game.announcements)


def test_chickens_lay_eggs_that_fry_into_a_meal(content: Content) -> None:
    """A grown chicken drops eggs over time, a chick never does."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    kind = KINDS["chicken"]
    assert kind.peaceful
    hen = Mob(kind, (3 * size, 10 * size - kind.size[1]))
    chick = Mob(kind, (6 * size, 10 * size - kind.size[1]))
    chick.baby = 5
    game.mobs[1] = hen
    game.mobs[2] = chick
    for _ in range(game.config.tick_rate * 1500):
        game._lay_egg(chick)  # ruff: ignore[private-member-access]
    assert not game.floating_items
    for _ in range(game.config.tick_rate * 1500):
        game._lay_egg(hen)  # ruff: ignore[private-member-access]
    assert game.floating_items
    assert all(i.stack.item.name == "egg" for i in game.floating_items)
    assert (
        content.items["fried_egg"].spec.food > content.items["egg"].spec.food
    )


def test_spiders_are_hostile_and_drop_string(content: Content) -> None:
    """A spider hunts players and leaves string, which strings bows."""
    kind = KINDS["spider"]
    assert not kind.peaceful
    assert kind.drop == "string"
    assert "string" in content.items


def test_biome_creatures_have_art_and_a_place(content: Content) -> None:
    """Frogs live on mud, goats on stone and scorpions in the badlands."""
    from sch5n.utility import path  # ruff: ignore[import-outside-top-level]

    assert KINDS["frog"].home == "mud"
    assert KINDS["goat"].home == "stone"
    assert KINDS["scorpion"].lives_in("badlands")
    assert not KINDS["scorpion"].lives_in("plains")
    assert KINDS["wolf"].lives_in("forest")
    assert KINDS["zombie"].lives_in("jungle")
    for kind in ("frog", "goat", "scorpion"):
        assert content.blocks.by_name(KINDS[kind].home or "stone")
        art = path.TEXTURES_DIR / "mob" / f"{kind}.png"
        assert art.exists(), kind


def test_goats_give_milk_and_leather() -> None:
    """A bucket milks goats like cows, and goats leave leather."""
    from sch5n.game.session import MILKERS  # ruff: ignore[import-outside-top-level]

    assert "goat" in MILKERS
    assert KINDS["goat"].extra_drop == "leather"


@pytest.mark.parametrize("name", ["zombie", "wolf", "dune_shambler"])
def test_creatures_climb_out_of_water_onto_a_bank(
    content: Content, name: str
) -> None:
    """A creature chasing the player does not stay stuck in a pool."""
    tiles = TileMap(content.blocks)
    water = content.blocks.id_of("water")
    stone = content.blocks.id_of("stone")
    for x in range(-12, 60):
        for y in range(10, 16):
            tiles.set(x, y, stone)
    for x in range(-2, 2):
        for y in range(10, 15):
            tiles.set(x, y, water)
    for x in range(2, 60):
        tiles.set(x, 9, stone)  # a bank one tile above the water
    kind = KINDS[name]
    mob = Mob(kind, (-1 * TILE, 12 * TILE))
    physics = content.game.physics
    for _ in range(900):
        mob.tick(tiles, physics, TILE, (8 * TILE, 8 * TILE))
    assert mob.body.x > 2 * TILE


def test_fertilizer_grows_a_baby_animal_up(content: Content) -> None:
    """Bone meal on a chick brings it to full size and is used up."""
    from sch5n.game.inventory import ItemStack  # ruff: ignore[import-outside-top-level]

    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    size = content.game.tile_size
    kind = KINDS["chicken"]
    chick = Mob(kind, (3 * size, 10 * size - kind.size[1]))
    chick.make_baby()
    game.mobs[1] = chick
    game.inventory.slots[3] = ItemStack(content.items["bone_meal"], 2)
    game.inventory.select(3)
    for _ in range(60):
        game.tick(TickInput(place=True, target=(3, 9)))
    assert not chick.baby
    stack = game.inventory.slots[3]
    assert stack is not None
    assert stack.amount == 1


def test_a_hostile_behind_rock_does_not_hunt_a_blind_target(
    content: Content,
) -> None:
    """A zombie walled off and out of earshot idles; in the open it walks."""
    game = make_game(content)
    stone = content.blocks.id_of("stone")
    for y in range(10):
        game.tilemap.set(6, y, stone)
    start = game.player.body.x + 12 * TILE
    hidden = Mob(KINDS["zombie"], (start, GROUND - 46))
    game.mobs[801] = hidden
    for _ in range(120):
        game.tick(TickInput())
    assert hidden.body.x == pytest.approx(start)
    for y in range(10):
        game.tilemap.set(6, y, 0)
    for _ in range(120):
        game.tick(TickInput())
    assert hidden.body.x < start - 10


def test_nothing_comes_up_inside_a_cactus(content: Content) -> None:
    """The room a new creature needs is free of blocks that hurt to touch."""
    game = make_game(content)
    kind = KINDS["zombie"]
    assert game._body_fits(kind, 0, 10)  # ruff: ignore[private-member-access]
    game.tilemap.set(0, 9, content.blocks.id_of("cactus"))
    assert not game._body_fits(kind, 0, 10)  # ruff: ignore[private-member-access]


FAR_MOB = 900


def test_a_very_wide_view_does_not_make_creatures_vanish_at_birth(
    content: Content,
) -> None:
    """Creatures come out beyond a wide view's edge, and must outlive that."""
    wide = 4000
    for view_width, stays in ((1280, False), (wide, True)):
        game = make_game(content)
        game.views[next(iter(game.players))] = (view_width, 720)
        tiles = 60
        x = game.player.body.x + tiles * TILE
        dirt = content.blocks.id_of("dirt")
        for tile in range(int(x // TILE) - 3, int(x // TILE) + 4):
            game.tilemap.set(tile, GROUND // TILE, dirt)
        game.mobs[FAR_MOB] = Mob(KINDS["zombie"], (x, GROUND - 46))
        game.ticks = MIDNIGHT
        game.tick(TickInput())
        assert (FAR_MOB in game.mobs) is stays, view_width
