# Copyright (c) 2026 Schunche
"""Life in the water: who swims where, how they move, weed and bubbles."""

from __future__ import annotations

import random
from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.client.render.weeds import strands
from sch5n.game import mobs as mobs_module
from sch5n.game.ambient import Ambience
from sch5n.game.mobs import DRIFT_PULSE, DRIFT_PUSH, KINDS, SHY_HOLD, Mob
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.game.water_life import (
    KELP_DEPTH,
    KELP_TALLEST,
    POOLS,
    SWIMMERS,
    SWIMMERS_PER_KIND,
    WATER_LIFE_PER_PLAYER,
    WEED_CHANCE,
    WEED_ROOM,
    WEED_TALLEST,
    choose_swimmer,
    weed_height,
)
from sch5n.game.water_particles import WaterParticles
from sch5n.math.rect import Rect
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

TILE = 32
BED = 20
"""Row of the bed of the test lake."""
HALF = 40
"""Columns of the lake either side of the middle."""
ROLLS = [n / 100 for n in range(100)]
SEEDS = range(4)
SPAWN_TRIES = 400
NEW = {"minnow", "carp", "crayfish", "tadpole", "jellyfish", "glowfish"}
COLUMNS = 4000
"""Columns looked at for the share of weed."""
WEED_SLACK = 0.05
MIXED = 2
"""Fewest kinds a stocked lake holds."""


def test_the_swimmers() -> None:
    """Six new swimmers join the plain fish; every pool names a kind."""
    assert {"fish"} | NEW == SWIMMERS
    assert all(pool.kind in KINDS for pool in POOLS)


@pytest.mark.parametrize("name", sorted(NEW))
def test_swimmers_are_harmless(name: str) -> None:
    """Nothing in the water bites, or joins the night crowd."""
    kind = KINDS[name]
    assert kind.swims
    assert kind.damage == 0
    assert not kind.hostile
    assert kind.peaceful
    assert kind.weight == 0


@pytest.mark.parametrize(
    ("biome", "depth", "caves", "expected"),
    [
        ("plains", 1, False, {"fish", "crayfish", "tadpole"}),
        ("swamp", 2, False, {"fish", "minnow", "crayfish", "tadpole"}),
        ("forest", 4, False, {"fish", "minnow", "carp", "crayfish"}),
        ("plains", 8, False, {"fish", "minnow", "carp", "jellyfish"}),
        ("desert", 3, False, {"fish", "minnow"}),
        ("tundra", 9, False, {"fish", "minnow", "jellyfish"}),
        ("plains", 3, True, {"glowfish", "fish"}),
        ("badlands", 1, True, {"glowfish", "fish"}),
        ("plains", 0, False, set()),
    ],
)
def test_each_swimmer_lives_in_its_own_water(
    biome: str, depth: int, *, caves: bool, expected: set[str]
) -> None:
    """Depth, biome and the caves decide who swims there."""
    seen = set()
    for roll in ROLLS:
        pool = choose_swimmer(biome, depth, roll, caves=caves)
        if pool is not None:
            seen.add(pool.kind)
    assert seen == expected


def lake(content: Content, depth: int, *, bed: str = "dirt") -> TileMap:
    """Build a lake `depth` rows deep with a floor of `bed`, walled in.

    Returns:
        TileMap: The world.

    """
    tilemap = TileMap(content.blocks)
    floor = content.blocks.id_of(bed)
    dirt = content.blocks.id_of("dirt")
    water = content.blocks.id_of("water")
    for x in range(-HALF - 3, HALF + 3):
        for y in range(BED, BED + 3):
            tilemap.set(x, y, floor if y == BED else dirt)
        for y in range(BED - depth - 2, BED):
            inside = -HALF <= x < HALF
            if not inside:
                tilemap.set(x, y, dirt)
            elif y >= BED - depth:
                tilemap.set(x, y, water)
    return tilemap


def stocked(  # ruff: ignore[too-many-arguments]
    monkeypatch: pytest.MonkeyPatch,
    content: Content,
    depth: int,
    biome: str,
    *,
    seed: int,
    caves: bool = False,
) -> Game:
    """Let swimmers come into a lake over and over.

    Returns:
        Game: The game, with what came.

    """
    game = Game(content, lake(content, depth), GameSetup(seed=1, spawn=(0, 0)))
    game.tick(TickInput())
    game.mobs.clear()
    player = game.player
    player.body.x, player.body.y = 0.0, (BED - depth - 4) * TILE
    monkeypatch.setattr(game, "_biome_at", lambda _column: biome)
    monkeypatch.setattr(game, "_in_caves", lambda _y: caves)
    game._fish_rng = np.random.default_rng(seed)  # ruff: ignore[private-member-access]
    for _ in range(SPAWN_TRIES):
        game._spawn_fish()  # ruff: ignore[private-member-access]
    return game


@pytest.mark.parametrize(
    ("depth", "biome", "caves", "allowed"),
    [
        (2, "swamp", False, {"fish", "minnow", "crayfish", "tadpole"}),
        (8, "plains", False, {"fish", "minnow", "carp", "jellyfish"}),
        (3, "desert", False, {"fish", "minnow"}),
        (4, "plains", True, {"glowfish", "fish"}),
    ],
)
@pytest.mark.parametrize("seed", SEEDS)
def test_lakes_fill_with_their_own_life_and_not_too_much(  # ruff: ignore[too-many-arguments]
    monkeypatch: pytest.MonkeyPatch,
    content: Content,
    depth: int,
    biome: str,
    *,
    caves: bool,
    allowed: set[str],
    seed: int,
) -> None:
    """A lake gets several kinds that live there, within the caps."""
    game = stocked(monkeypatch, content, depth, biome, seed=seed, caves=caves)
    names = [mob.kind.name for mob in game.mobs.values()]
    assert set(names) <= allowed
    assert len(set(names)) >= MIXED
    assert len(names) <= WATER_LIFE_PER_PLAYER
    for name in set(names):
        assert names.count(name) <= SWIMMERS_PER_KIND
    for mob in game.mobs.values():
        cx, cy = (int(v // TILE) for v in mob.body.center)
        assert game.tilemap.blocks.liquid[game.tilemap.get(cx, cy)]
        if mob.kind.bottom:
            assert mob.body.y + mob.body.h == BED * TILE


def test_minnows_come_in_shoals_that_turn_as_one(
    monkeypatch: pytest.MonkeyPatch, content: Content
) -> None:
    """A shoal of minnows shares its way and age, so it swims as one."""
    for seed in range(20):
        game = stocked(monkeypatch, content, 4, "plains", seed=seed)
        minnows = [m for m in game.mobs.values() if m.kind.name == "minnow"]
        if len(minnows) >= 3:  # ruff: ignore[magic-value-comparison]
            break
    else:
        pytest.fail("no shoal came")
    shoal = [m for m in minnows if m.age == minnows[0].age]
    assert len(shoal) >= 3  # ruff: ignore[magic-value-comparison]
    assert len({m.facing_left for m in shoal}) == 1


def in_lake(
    content: Content, name: str, depth: int, row: float
) -> tuple[TileMap, Mob]:
    """Put a swimmer in a lake at a row.

    Returns:
        tuple[TileMap, Mob]: The world and the swimmer.

    """
    tilemap = lake(content, depth)
    kind = KINDS[name]
    return tilemap, Mob(kind, (0.0, row * TILE + (TILE - kind.size[1]) / 2))


@pytest.mark.parametrize("seed", SEEDS)
def test_a_crayfish_walks_the_bed_and_stays_in_the_water(
    content: Content, seed: int
) -> None:
    """A crayfish sinks to the bed, wanders both ways and never leaves."""
    random.seed(seed)
    tilemap, mob = in_lake(content, "crayfish", 3, BED - 2)
    physics = content.game.physics
    xs = []
    for _ in range(4000):
        mob.tick(tilemap, physics, TILE, None)
        xs.append(mob.body.x)
        cx, cy = (int(v // TILE) for v in mob.body.center)
        assert tilemap.blocks.liquid[tilemap.get(cx, cy)]
    assert mob.body.y + mob.body.h == BED * TILE
    steps = np.diff(xs)
    assert (steps > 0).any()
    assert (steps < 0).any()


def test_a_crayfish_scuttles_off_from_a_player(content: Content) -> None:
    """Come close, and a crayfish hurries away along the bed."""
    random.seed(0)
    tilemap, mob = in_lake(content, "crayfish", 3, BED - 1)
    physics = content.game.physics
    for _ in range(30):
        mob.tick(tilemap, physics, TILE, None)
    start = mob.body.x
    for _ in range(40):
        mob.tick(tilemap, physics, TILE, (start - TILE, mob.body.center[1]))
    assert mob.body.x - start >= 40 * KINDS["crayfish"].flee_speed * 0.9


def test_a_jellyfish_pulses_up_and_sinks_back(content: Content) -> None:
    """A jellyfish rises in short pulses, sinks slowly, and stays under."""
    tilemap, mob = in_lake(content, "jellyfish", 10, BED - 5)
    physics = content.game.physics
    ys = []
    for _ in range(3 * DRIFT_PULSE):
        mob.tick(tilemap, physics, TILE, None)
        ys.append(mob.body.y)
        assert mob.body.y >= (BED - 10) * TILE
    steps = np.diff(ys)
    rising = int((steps < 0).sum())
    sinking = int((steps > 0).sum())
    assert rising >= 2 * (DRIFT_PUSH - 1)
    assert sinking > rising
    assert steps.min() < -abs(steps.max())


@pytest.mark.parametrize("name", ["minnow", "glowfish", "tadpole"])
def test_small_swimmers_dart_away(content: Content, name: str) -> None:
    """A minnow, glowfish or tadpole darts off from a player close by."""
    tilemap, mob = in_lake(content, name, 4, BED - 2)
    physics = content.game.physics
    start = mob.body.center[0]
    for _ in range(30):
        mob.tick(tilemap, physics, TILE, (start + TILE, mob.body.center[1]))
    assert mob.facing_left
    assert start - mob.body.center[0] >= 30 * KINDS[name].flee_speed * 0.9


@pytest.mark.parametrize("name", ["minnow", "glowfish", "tadpole", "crayfish"])
def test_a_shy_swimmer_under_a_player_does_not_shake(
    content: Content, name: str
) -> None:
    """With a player right over it, it picks a way and keeps to it."""
    tilemap, mob = in_lake(content, name, 4, BED - 1)
    physics = content.game.physics
    for _ in range(10):
        mob.tick(tilemap, physics, TILE, None)
    flips = 0
    facing = mob.facing_left
    column = mob.body.center[0]
    for step in range(120):
        # A player treading water over it moves a pixel or two each tick.
        above = (column + (2.0 if step % 2 else -2.0), BED * TILE - 80)
        mob.tick(tilemap, physics, TILE, above)
        flips += mob.facing_left != facing
        facing = mob.facing_left
    assert flips <= 1


@pytest.mark.parametrize("name", ["minnow", "glowfish", "tadpole", "crayfish"])
def test_a_cornered_shy_swimmer_holds_still(
    content: Content, name: str
) -> None:
    """Against the shore with a player behind it, it stays put, facing off."""
    tilemap, mob = in_lake(content, name, 4, BED - 1)
    physics = content.game.physics
    kind = KINDS[name]
    # Right against the east shore.
    mob.body.x = HALF * TILE - kind.size[0] - 1
    player = (mob.body.x - TILE, mob.body.center[1])
    for _ in range(40):
        mob.tick(tilemap, physics, TILE, player)
    corner = mob.body.x
    flips = 0
    facing = mob.facing_left
    for _ in range(120):
        mob.tick(tilemap, physics, TILE, player)
        flips += mob.facing_left != facing
        facing = mob.facing_left
    assert flips == 0
    assert abs(mob.body.x - corner) < TILE / 2


@pytest.mark.parametrize("name", ["minnow", "carp", "jellyfish", "crayfish"])
@pytest.mark.parametrize("seed", SEEDS)
def test_swimmers_keep_out_of_lava(
    content: Content, name: str, seed: int
) -> None:
    """Lava beside the water is no water: a swimmer turns back from it."""
    random.seed(seed)
    tilemap, mob = in_lake(content, name, 4, BED - 2)
    lava = content.blocks.id_of("lava")
    # The east half of the lake is lava.
    for x in range(HALF):
        for y in range(BED - 4, BED):
            tilemap.set(x, y, lava)
    mob.body.x = -3 * TILE
    physics = content.game.physics
    for _ in range(3000):
        mob.tick(tilemap, physics, TILE, None)
        left, top = (int(v // TILE) for v in (mob.body.x, mob.body.y))
        right = int((mob.body.x + mob.body.w - 1) // TILE)
        bottom = int((mob.body.y + mob.body.h - 1) // TILE)
        for x in range(left, right + 1):
            for y in range(top, bottom + 1):
                assert tilemap.get(x, y) != lava


@pytest.mark.parametrize("name", ["minnow", "glowfish", "tadpole", "crayfish"])
def test_a_shy_swimmer_keeps_darting_a_moment_after_losing_sight(
    content: Content, name: str
) -> None:
    """Else it would turn back at the edge of sight and shake there."""
    tilemap, mob = in_lake(content, name, 4, BED - 1)
    physics = content.game.physics
    kind = KINDS[name]
    for _ in range(60):
        mob.tick(tilemap, physics, TILE, None)
    start = mob.body.center[0]
    player = (start + kind.sight * TILE / 2, mob.body.center[1])
    mob.tick(tilemap, physics, TILE, player)
    assert mob.facing_left
    # The player is gone from sight: it still hurries on for a while.
    for _ in range(SHY_HOLD - 2):
        mob.tick(tilemap, physics, TILE, None)
    assert mob.facing_left
    assert start - mob.body.center[0] >= (SHY_HOLD - 2) * kind.flee_speed * 0.9


def test_a_fish_leaps_out_and_falls_back_in(
    monkeypatch: pytest.MonkeyPatch, content: Content
) -> None:
    """At the surface a leaper jumps clear of the water and lands in it."""
    tilemap, mob = in_lake(content, "minnow", 4, BED - 4)
    physics = content.game.physics
    surface = (BED - 4) * TILE
    monkeypatch.setattr(mobs_module.random, "random", lambda: 0.0)
    mob.tick(tilemap, physics, TILE, None)
    assert mob.leaping
    monkeypatch.setattr(mobs_module.random, "random", lambda: 1.0)
    highest = mob.body.y
    for _ in range(120):
        mob.tick(tilemap, physics, TILE, None)
        highest = min(highest, mob.body.y + mob.body.h)
    assert highest < surface
    assert not mob.leaping
    cx, cy = (int(v // TILE) for v in mob.body.center)
    assert tilemap.blocks.liquid[tilemap.get(cx, cy)]


def test_a_fish_at_the_shore_does_not_leap_onto_the_bank(
    monkeypatch: pytest.MonkeyPatch, content: Content
) -> None:
    """A leap that would come down on dry land is not made."""
    tilemap, mob = in_lake(content, "minnow", 4, BED - 4)
    physics = content.game.physics
    monkeypatch.setattr(mobs_module.random, "random", lambda: 0.0)
    # Out in the lake it jumps; at the shore, facing the bank, it does not.
    mob.tick(tilemap, physics, TILE, None)
    assert mob.leaping
    tilemap, mob = in_lake(content, "minnow", 4, BED - 4)
    # A bank flush with the water, instead of the lake's high walls.
    for x in range(HALF, HALF + 3):
        for y in range(BED - 6, BED - 4):
            tilemap.set(x, y, 0)
    mob.body.x = HALF * TILE - 2 * mob.body.w
    mob.facing_left = False
    mob.tick(tilemap, physics, TILE, None)
    assert not mob.leaping


def test_deep_down_no_fish_leaps(
    monkeypatch: pytest.MonkeyPatch, content: Content
) -> None:
    """Only a swimmer at the surface can jump out."""
    tilemap, mob = in_lake(content, "minnow", 8, BED - 2)
    monkeypatch.setattr(mobs_module.random, "random", lambda: 0.0)
    for _ in range(60):
        mob.tick(tilemap, content.game.physics, TILE, None)
        assert not mob.leaping


def test_weed_grows_on_some_beds_and_leaves_room() -> None:
    """Weed stands on about its share of beds, below the surface."""
    grown = 0
    for column in range(COLUMNS):
        for depth in range(WEED_ROOM + 1):
            assert weed_height(column, depth) == (0, False)
        height, kelp = weed_height(column, 4)
        assert not kelp
        assert height <= min(WEED_TALLEST, 4 - WEED_ROOM)
        grown += height > 0
        deep, kelp = weed_height(column, KELP_DEPTH + 4)
        assert (deep > 0) == (height > 0)
        assert not deep or kelp
        assert deep <= KELP_TALLEST
    assert abs(grown / COLUMNS - WEED_CHANCE) < WEED_SLACK
    assert weed_height(17, 6) == weed_height(17, 6)


def test_weed_is_found_on_lake_beds_only(content: Content) -> None:
    """The weed of a lake shows; a dry floor or a built one has none."""
    wet = strands(lake(content, 5), -HALF, 0, HALF, BED + 2)
    assert len(wet) > HALF // 2
    assert all(strand.bed == BED for strand in wet)
    assert all(strand.height <= 5 - WEED_ROOM for strand in wet)
    assert not strands(lake(content, 0), -HALF, 0, HALF, BED + 2)
    built = lake(content, 5, bed="oak_planks")
    assert not strands(built, -HALF, 0, HALF, BED + 2)


def test_bubbles_rise_from_the_bed_in_view(content: Content) -> None:
    """Over a while, bubbles come up from the bed and weed of a lake."""
    tilemap = lake(content, 5)
    ambience = Ambience(content.game, np.random.default_rng(3))
    particles = WaterParticles(ambience, TILE)
    view = Rect(-10 * TILE, (BED - 12) * TILE, 20 * TILE, 14 * TILE)
    for _ in range(200):
        particles.tick({}, tilemap, view)
    bubbles = [p for p in ambience.particles if p.kind == "bubble"]
    assert bubbles
    assert all((BED - 5) * TILE <= p.y <= BED * TILE for p in bubbles)


def test_a_leaping_fish_splashes(content: Content) -> None:
    """Going out of the water and back in throws up droplets each time."""
    tilemap = lake(content, 4)
    ambience = Ambience(content.game, np.random.default_rng(0))
    particles = WaterParticles(ambience, TILE)
    fish = Mob(KINDS["minnow"], (0.0, (BED - 3) * TILE))
    particles.tick({1: fish}, tilemap, None)
    fish.body.y = (BED - 5) * TILE
    particles.tick({1: fish}, tilemap, None)
    out = sum(p.kind == "splash" for p in ambience.particles)
    assert out
    fish.body.y = (BED - 3) * TILE
    particles.tick({1: fish}, tilemap, None)
    assert sum(p.kind == "splash" for p in ambience.particles) > out
