# Copyright (c) 2026 Schunche
"""Critters: small, harmless creatures that live all over the world."""

from __future__ import annotations

import random
from itertools import groupby
from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.client.world_view import mob_action
from sch5n.game.critters import (
    CRITTERS,
    CRITTERS_PER_PLAYER,
    HAUNTS,
    NIGHT_ONLY,
    choose,
    most_near,
)
from sch5n.game.mobs import HOP_WAIT, KINDS, Mob
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

TILE = 32
SURFACE = 10
"""Row of the top of the ground in the test worlds."""
WIDTH = 70
"""Columns of ground either side of the middle."""
ROLLS = [n / 100 for n in range(100)]
SPAWN_TRIES = 300
VIEW_ZOOMED_OUT = 2560
"""World pixels a window of 1280 shows at a zoom of one half."""
SEEDS = range(4)
FEW_WALKS = 10
"""Fewest separate walks a wanderer makes in a test run."""
EACH_WAY = 100
"""Fewest ticks a crab spends going each way in a test run."""
SPRINT = 0.8 * 2 * 1.5
"""Pixels a tick: the player's top speed, sprinting."""
NEW = {
    "squirrel",
    "butterfly",
    "firefly",
    "lizard",
    "arctic_hare",
    "crab",
    "snail",
}


def test_the_critters_are_the_new_small_creatures() -> None:
    """Seven critters, each a known kind with its own picture and moves."""
    assert CRITTERS == NEW
    assert all(name in KINDS for name in CRITTERS)


@pytest.mark.parametrize("name", sorted(NEW))
def test_critters_are_harmless(name: str) -> None:
    """A critter never hurts, never joins the night crowd and runs away."""
    kind = KINDS[name]
    assert kind.damage == 0
    assert not kind.hostile
    assert kind.peaceful
    assert kind.timid
    assert kind.weight == 0
    assert not kind.ranged
    assert not kind.boss


@pytest.mark.parametrize("name", sorted(NEW))
def test_a_critter_on_a_player_does_no_harm(
    content: Content, name: str
) -> None:
    """A critter right on top of a player, for a while, takes no health."""
    random.seed(0)
    game = Game(
        content, ground(content, "grass"), GameSetup(seed=1, spawn=(0, 0))
    )
    game.tick(TickInput())
    kind = KINDS[name]
    player = game.player
    game.mobs[900] = Mob(
        kind, (player.body.x, player.body.y + player.body.h - kind.size[1])
    )
    before = player.vitals.health
    for _ in range(120):
        game.tick(TickInput())
    assert player.vitals.health == before


@pytest.mark.parametrize(
    ("floor", "biome", "day", "rain", "shore", "expected"),
    [
        ("grass", "forest", True, False, False, {"squirrel", "butterfly"}),
        ("grass", "plains", True, False, False, {"butterfly"}),
        ("jungle_grass", "jungle", True, False, False, {"butterfly"}),
        ("grass", "plains", False, False, False, {"firefly"}),
        ("grass", "forest", False, True, False, {"firefly", "snail"}),
        ("grass", "plains", True, True, False, {"butterfly", "snail"}),
        ("sand", "desert", True, False, False, {"lizard"}),
        ("sand", "desert", False, False, False, set()),
        ("sand", "desert", True, False, True, {"lizard", "crab"}),
        ("sand", "plains", False, False, True, {"crab"}),
        ("red_sand", "badlands", True, False, False, {"lizard"}),
        ("red_sand", "badlands", True, False, True, {"lizard"}),
        ("snowy_grass", "tundra", True, False, False, {"arctic_hare"}),
        ("snow", "mountains", True, False, False, {"arctic_hare"}),
        ("snowy_grass", "tundra", False, False, False, set()),
        ("mud", "swamp", True, False, False, {"snail"}),
        ("mud", "swamp", False, False, False, {"firefly", "snail"}),
        ("stone", "mountains", True, False, False, set()),
        ("dirt", None, True, True, True, set()),
        (None, "plains", True, False, False, set()),
    ],
)
def test_each_critter_comes_out_only_where_and_when_it_lives(  # ruff: ignore[too-many-arguments]
    floor: str | None,
    biome: str | None,
    *,
    day: bool,
    rain: bool,
    shore: bool,
    expected: set[str],
) -> None:
    """Ground, biome, time of day, rain and water decide who comes out."""
    seen = set()
    for roll in ROLLS:
        haunt = choose(floor, biome, roll, day=day, rain=rain, shore=shore)
        if haunt is not None:
            seen.add(haunt.kind)
    assert seen == expected


def test_only_fireflies_keep_to_the_night() -> None:
    """Fireflies come out after dark; the others in daylight or any time."""
    assert {"firefly"} == NIGHT_ONLY
    assert {name for name in NEW if KINDS[name].glows} == {"firefly"}


def ground(
    content: Content,
    floor: str,
    *,
    water_every: int = 0,
) -> TileMap:
    """Build flat ground with a top of `floor`, and pools if asked.

    Returns:
        TileMap: The world.

    """
    tilemap = TileMap(content.blocks)
    top = content.blocks.id_of(floor)
    dirt = content.blocks.id_of("dirt")
    water = content.blocks.id_of("water")
    for x in range(-WIDTH, WIDTH):
        tilemap.set(x, SURFACE, top)
        for y in range(SURFACE + 1, SURFACE + 4):
            tilemap.set(x, y, dirt)
        if water_every and x % water_every == 0:
            tilemap.set(x, SURFACE, water)
    return tilemap


def spawned(  # ruff: ignore[too-many-arguments]
    monkeypatch: pytest.MonkeyPatch,
    content: Content,
    floor: str,
    biome: str,
    *,
    day: bool,
    seed: int,
    water_every: int = 0,
    rain: bool = False,
) -> Game:
    """Let critters come out over and over on one kind of ground.

    Returns:
        Game: The game, with the critters that came.

    """
    tilemap = ground(content, floor, water_every=water_every)
    game = Game(content, tilemap, GameSetup(seed=1, spawn=(0, 0)))
    game.tick(TickInput())
    game.mobs.clear()
    monkeypatch.setattr(game, "_biome_at", lambda _column: biome)
    if rain:
        game.sky.set("rain", game.clock, content.game.tick_rate)
    game._fish_rng = np.random.default_rng(seed)  # ruff: ignore[private-member-access]
    for _ in range(SPAWN_TRIES):
        game._spawn_critters(day=day)  # ruff: ignore[private-member-access]
    return game


@pytest.mark.parametrize(
    ("floor", "biome", "day", "kinds"),
    [
        ("grass", "forest", True, {"squirrel", "butterfly"}),
        ("grass", "plains", False, {"firefly"}),
        ("sand", "desert", True, {"lizard"}),
        ("snowy_grass", "tundra", True, {"arctic_hare"}),
        ("mud", "swamp", True, {"snail"}),
        ("stone", "mountains", True, set()),
        ("snowy_grass", "tundra", False, set()),
    ],
)
@pytest.mark.parametrize("seed", SEEDS)
def test_critters_come_out_in_their_places_in_a_game(  # ruff: ignore[too-many-arguments]
    monkeypatch: pytest.MonkeyPatch,
    content: Content,
    floor: str,
    biome: str,
    *,
    day: bool,
    kinds: set[str],
    seed: int,
) -> None:
    """On the ground of their biome the right critters, and a few, come."""
    game = spawned(monkeypatch, content, floor, biome, day=day, seed=seed)
    names = [mob.kind.name for mob in game.mobs.values()]
    assert set(names) == kinds
    assert len(names) <= CRITTERS_PER_PLAYER
    for name in kinds:
        assert names.count(name) <= most_near(name)


@pytest.mark.parametrize("seed", SEEDS)
def test_crabs_keep_to_the_shore(
    monkeypatch: pytest.MonkeyPatch, content: Content, seed: int
) -> None:
    """Crabs come out on sand by the water, never on dry sand far off."""
    dry = spawned(monkeypatch, content, "sand", "plains", day=True, seed=seed)
    assert not dry.mobs
    wet = spawned(
        monkeypatch,
        content,
        "sand",
        "plains",
        day=True,
        seed=seed,
        water_every=8,
    )
    assert {mob.kind.name for mob in wet.mobs.values()} == {"crab"}


@pytest.mark.parametrize("seed", SEEDS)
def test_snails_come_out_on_grass_in_the_rain(
    monkeypatch: pytest.MonkeyPatch, content: Content, seed: int
) -> None:
    """Snails leave the swamp for the grass only while it rains."""
    dry = spawned(monkeypatch, content, "grass", "plains", day=True, seed=seed)
    assert "snail" not in {mob.kind.name for mob in dry.mobs.values()}
    wet = spawned(
        monkeypatch, content, "grass", "plains", day=True, seed=seed, rain=True
    )
    assert "snail" in {mob.kind.name for mob in wet.mobs.values()}


def test_fliers_come_out_in_the_air(
    monkeypatch: pytest.MonkeyPatch, content: Content
) -> None:
    """Fireflies hover above the ground; walkers stand on it."""
    night = spawned(monkeypatch, content, "grass", "plains", day=False, seed=0)
    assert night.mobs
    for mob in night.mobs.values():
        assert mob.body.y + mob.body.h <= SURFACE * TILE - TILE
    day = spawned(monkeypatch, content, "sand", "desert", day=True, seed=0)
    for mob in day.mobs.values():
        assert mob.body.y + mob.body.h == SURFACE * TILE


def test_fireflies_go_away_by_day(
    monkeypatch: pytest.MonkeyPatch, content: Content
) -> None:
    """Night critters stay the night and are gone soon after sunrise."""
    game = spawned(monkeypatch, content, "grass", "plains", day=False, seed=1)
    count = len(game.mobs)
    assert count
    for _ in range(5):
        game._spawn_critters(day=False)  # ruff: ignore[private-member-access]
    assert len(game.mobs) >= count
    game.mobs = {
        key: mob
        for key, mob in game.mobs.items()
        if mob.kind.name == "firefly"
    }
    monkeypatch.setattr(game, "_biome_at", lambda _column: "desert")
    for _ in range(40):
        game._spawn_critters(day=True)  # ruff: ignore[private-member-access]
    assert not any(m.kind.name == "firefly" for m in game.mobs.values())


def test_butterflies_go_away_at_night(
    monkeypatch: pytest.MonkeyPatch, content: Content
) -> None:
    """Butterflies of the day are gone soon after dark; other critters stay."""
    game = spawned(monkeypatch, content, "grass", "plains", day=True, seed=1)
    kept = {k for k, m in game.mobs.items() if m.kind.name != "butterfly"}
    assert any(m.kind.name == "butterfly" for m in game.mobs.values())
    for _ in range(40):
        game._spawn_critters(day=False)  # ruff: ignore[private-member-access]
    assert not any(m.kind.name == "butterfly" for m in game.mobs.values())
    assert kept <= set(game.mobs)


def test_no_fireflies_by_a_lamp(
    monkeypatch: pytest.MonkeyPatch, content: Content
) -> None:
    """A lit spot keeps fireflies away, as it does the dark things."""
    tilemap = ground(content, "grass")
    torch = content.blocks.id_of("torch")
    for x in range(-WIDTH, WIDTH, 4):
        tilemap.set(x, SURFACE - 1, torch)
    game = Game(content, tilemap, GameSetup(seed=1, spawn=(0, 0)))
    game.tick(TickInput())
    game.mobs.clear()
    monkeypatch.setattr(game, "_biome_at", lambda _column: "plains")
    for _ in range(SPAWN_TRIES):
        game._spawn_critters(day=False)  # ruff: ignore[private-member-access]
    assert not game.mobs


def on_ground(
    content: Content, name: str, x: float = 0.0
) -> tuple[TileMap, Mob]:
    """Put a critter on flat dirt.

    Returns:
        tuple[TileMap, Mob]: The world and the critter.

    """
    tilemap = ground(content, "dirt")
    kind = KINDS[name]
    return tilemap, Mob(kind, (x, SURFACE * TILE - kind.size[1]))


def moves_alone(content: Content, name: str, ticks: int) -> list[float]:
    """Let a critter go about with nobody near.

    Returns:
        list[float]: How far it went each tick, negative to the left.

    """
    tilemap, mob = on_ground(content, name)
    physics = content.game.physics
    steps = []
    for _ in range(ticks):
        before = mob.body.x
        mob.tick(tilemap, physics, TILE, None)
        steps.append(mob.body.x - before)
    return steps


def runs(steps: list[float]) -> tuple[list[int], list[int]]:
    """Measure the stretches of moving and of standing still.

    Returns:
        tuple[list[int], list[int]]: Lengths of the walks and of the rests.

    """
    walks, rests = [], []
    for moving, group in groupby(steps, key=lambda step: step != 0):
        (walks if moving else rests).append(len(list(group)))
    return walks, rests


@pytest.mark.parametrize("seed", SEEDS)
def test_a_lizard_darts_and_pauses(content: Content, seed: int) -> None:
    """Left alone, a lizard dashes a short way, then sits still a while."""
    random.seed(seed)
    steps = moves_alone(content, "lizard", 1500)
    walks, rests = runs(steps[1:])
    kind = KINDS["lizard"]
    assert len(walks) >= FEW_WALKS
    assert max(walks) <= kind.strolls
    assert min(rests[1:-1]) >= HOP_WAIT[0]
    assert max(abs(step) for step in steps) == pytest.approx(kind.speed)
    assert any(step < 0 for step in steps)
    assert any(step > 0 for step in steps)


@pytest.mark.parametrize("seed", SEEDS)
def test_a_crab_scuttles_both_ways(content: Content, seed: int) -> None:
    """A crab wanders off sideways one way and back the other."""
    random.seed(seed)
    steps = moves_alone(content, "crab", 3000)
    walks, _ = runs(steps)
    assert len(walks) >= FEW_WALKS
    assert sum(step < 0 for step in steps) > EACH_WAY
    assert sum(step > 0 for step in steps) > EACH_WAY


@pytest.mark.parametrize("seed", SEEDS)
def test_a_snail_is_very_slow(content: Content, seed: int) -> None:
    """A snail creeps about, and cannot get away from anyone."""
    random.seed(seed)
    steps = moves_alone(content, "snail", 3000)
    kind = KINDS["snail"]
    assert any(steps)
    assert max(abs(step) for step in steps) <= kind.speed + 1e-9
    tilemap, snail = on_ground(content, "snail")
    start = snail.body.x
    for _ in range(600):
        snail.tick(
            tilemap, content.game.physics, TILE, (start - TILE, snail.body.y)
        )
    assert 0 < snail.body.x - start < 3 * TILE


def test_a_stroller_that_met_a_drop_walks_the_other_way_next(
    content: Content,
) -> None:
    """It does not pick the blocked side again and flash round and back."""
    tilemap = TileMap(content.blocks)
    dirt = content.blocks.id_of("dirt")
    for x in range(-3, 4):
        tilemap.set(x, SURFACE, dirt)
    physics = content.game.physics
    kind = KINDS["lizard"]
    # On the last tile, facing the drop to the east.
    lizard = Mob(kind, (3 * TILE, SURFACE * TILE - kind.size[1]))
    for seed in range(8):
        random.seed(seed)
        lizard.body.x = 3 * TILE + TILE - kind.size[0]
        lizard.facing_left = False
        lizard.stroll = kind.strolls
        lizard.hop_wait = kind.rests[0]
        lizard.turned = False
        for _ in range(4):
            lizard.tick(tilemap, physics, TILE, None)
        assert lizard.facing_left
        assert lizard.turned
        # Rest, and start the next stroll: it faces the way it turned.
        for _ in range(kind.rests[1] + 2):
            lizard.tick(tilemap, physics, TILE, None)
            if lizard.stroll:
                break
        assert lizard.stroll
        assert lizard.facing_left


@pytest.mark.parametrize("seed", SEEDS)
def test_strollers_do_not_walk_off_a_ledge(
    content: Content, seed: int
) -> None:
    """Wandering on a narrow ledge, a critter turns at the edges."""
    random.seed(seed)
    tilemap = TileMap(content.blocks)
    dirt = content.blocks.id_of("dirt")
    for x in range(-3, 4):
        tilemap.set(x, SURFACE, dirt)
    physics = content.game.physics
    for name in ("lizard", "crab", "squirrel"):
        kind = KINDS[name]
        mob = Mob(kind, (-kind.size[0] / 2, SURFACE * TILE - kind.size[1]))
        for _ in range(2000):
            mob.tick(tilemap, physics, TILE, None)
        assert mob.body.y + mob.body.h == pytest.approx(SURFACE * TILE), name


@pytest.mark.parametrize("name", ["squirrel", "arctic_hare", "lizard"])
def test_quick_critters_outrun_a_sprinting_player(
    content: Content, name: str
) -> None:
    """Chased at full sprint, a squirrel, hare or lizard gets further away."""
    random.seed(0)
    tilemap, mob = on_ground(content, name)
    physics = content.game.physics
    gap = 4 * TILE
    chaser = mob.body.center[0] - gap
    for _ in range(240):
        chaser += SPRINT
        mob.tick(tilemap, physics, TILE, (chaser, mob.body.y))
    assert mob.body.center[0] - chaser > gap


@pytest.mark.parametrize("name", ["butterfly", "firefly"])
def test_fliers_drift_without_falling_and_flee(
    content: Content, name: str
) -> None:
    """Butterflies and fireflies hover and drift, and fly from a player."""
    random.seed(0)
    tilemap = ground(content, "dirt")
    kind = KINDS[name]
    physics = content.game.physics
    height = SURFACE * TILE - 3 * TILE
    mob = Mob(kind, (0.0, height))
    furthest = 0.0
    for _ in range(600):
        mob.tick(tilemap, physics, TILE, None)
        assert abs(mob.body.y - height) < TILE
        furthest = max(furthest, abs(mob.body.x))
    assert furthest > TILE
    start = mob.body.center[0]
    for _ in range(120):
        mob.tick(tilemap, physics, TILE, (start - TILE, mob.body.center[1]))
    assert mob.body.center[0] > start + TILE


def test_every_critter_picks_its_animation() -> None:
    """Fliers flap; the others stand still until they move."""
    flying = {"butterfly", "firefly"}
    for name in NEW:
        kind = KINDS[name]
        mob = Mob(kind, (0.0, 0.0))
        action = mob_action(mob)
        assert action == ("fly" if name in flying else "idle"), name
    for haunt in HAUNTS:
        assert haunt.kind in KINDS


def test_nothing_comes_out_in_plain_view(
    monkeypatch: pytest.MonkeyPatch, content: Content
) -> None:
    """Critters and animals appear beyond the edge of the view."""
    game = spawned(monkeypatch, content, "grass", "plains", day=True, seed=2)
    assert game.mobs
    (player,) = game.players.values()
    view = game.views.get(next(iter(game.players)), (1280, 720))
    for mob in game.mobs.values():
        assert abs(mob.body.center[0] - player.body.center[0]) >= view[0] / 2
    game.mobs.clear()
    for _ in range(SPAWN_TRIES):
        game._spawn_animal()  # ruff: ignore[private-member-access]
    for mob in game.mobs.values():
        assert abs(mob.body.center[0] - player.body.center[0]) >= view[0] / 2


def test_animals_and_critters_still_come_out_when_the_view_is_zoomed_out(
    monkeypatch: pytest.MonkeyPatch, content: Content
) -> None:
    """A view wider than the usual band has them appear beyond its edge."""
    game = Game(
        content, ground(content, "grass"), GameSetup(seed=1, spawn=(0, 0))
    )
    game.tick(TickInput())
    game.mobs.clear()
    (player_id,) = game.players
    game.views[player_id] = (VIEW_ZOOMED_OUT, 4320)
    monkeypatch.setattr(game, "_biome_at", lambda _column: "plains")
    game._fish_rng = np.random.default_rng(3)  # ruff: ignore[private-member-access]
    for _ in range(SPAWN_TRIES):
        game._spawn_animal()  # ruff: ignore[private-member-access]
        game._spawn_critters(day=True)  # ruff: ignore[private-member-access]
    assert game.mobs
    centre = game.players[player_id].body.center[0]
    for mob in game.mobs.values():
        assert abs(mob.body.center[0] - centre) >= VIEW_ZOOMED_OUT / 2
