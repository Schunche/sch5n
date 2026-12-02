# Copyright (c) 2026 Schunche
"""Which sounds events make: mapping, ground, distance, the ambience."""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import pairwise
from types import SimpleNamespace
from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.client.audio import Audio, Cue
from sch5n.client.soundscape import (
    BABY_PITCH,
    CALLS,
    CLAW_GAP,
    DEATH_GAP,
    HEARING,
    HOOK_GAP,
    HURT_GAP,
    IDLE_GAIN,
    IDLE_GAP_SECONDS,
    IDLE_REACH,
    IMPACTS,
    LANDING_AIR,
    LANDING_MAX,
    LAUNCHES,
    MAX_PAN,
    NEAR,
    RUNG_TILES,
    SHELTER_EVENTS,
    SHELTER_THUNDER,
    STRIDE_TILES,
    TELEPORT_TILES,
    THROWN,
    THUNDER_DELAY,
    Blend,
    BossSeen,
    Cry,
    Soundscape,
    Stride,
    Surroundings,
    Watch,
    ambience_targets,
    ambient_cues,
    block_cues,
    boss_sounds,
    craft_sound,
    footing,
    has_lid,
    heard_from,
    hook_sound,
    idle_call,
    jab_began,
    landings,
    player_sounds,
    spatial,
    stride_step,
    surface_of,
    thunder_cue,
    tile_sound,
    voice_cue,
)
from sch5n.client.synth import BEDS, NAMES, VOICES, WATER_STEP
from sch5n.game.config import GameMode
from sch5n.game.content import Surface
from sch5n.game.grapple import Hook, HookState
from sch5n.game.inventory import Inventory, ItemStack
from sch5n.game.mobs import (
    ACT_BOUNCE,
    ACT_CAST,
    ACT_PUFF,
    ACT_SPLIT,
    KINDS,
    Mob,
)
from sch5n.game.physics import Body
from sch5n.game.player import CONSUME_STYLE, Action, Player, Swing
from sch5n.game.weather import STRIKE_SLOT, lightning
from sch5n.net.client import MobHit
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from sch5n.game.config import GameConfig
    from sch5n.game.content import Content

TILE = 32
CLIMB_TICKS = 120
CLIMB_SPEED = 1.5
BITE_TICKS = 20
X_OF_BOSS = 50.0
GROUND = 10
"""Row of the floor in the tests."""
SECONDS = 1000.0
"""Long enough that every roll for an ambient sound comes up."""
SPEED = 1.6
"""Pixels a tick of walking, the player's top speed."""
WALK_TICKS = 600
SLIDE_TICKS = 100
HOOK_FIRST = 3
DIST = 10
RUN_TICKS = 80
RUN_TILES = 6
FULL = 1.0
TWO_JABS = 2
TRIALS = 200
MAX_EASE_STEP = 0.02
SILENT = 0.01
HALF = 0.5


@dataclass
class FakeWorld:
    """Just what the sounds ask of a world."""

    tilemap: TileMap
    config: GameConfig
    tile_changes: list[tuple[int, int, int, int]] = field(default_factory=list)
    tile_hits: list[tuple[int, int]] = field(default_factory=list)


@pytest.fixture
def world(content: Content) -> FakeWorld:
    """Make a world with a stone floor.

    Returns:
        FakeWorld: The tiles, rules and no changes yet.

    """
    tilemap = TileMap(content.blocks)
    stone = content.blocks.id_of("stone")
    for x in range(-30, 30):
        tilemap.set(x, GROUND, stone)
    return FakeWorld(tilemap, content.game)


def standing(world: FakeWorld, column: int = 0) -> Body:
    """Make a body standing on the floor in a column.

    Returns:
        Body: The body.

    """
    width, height = world.config.player.size
    return Body(column * TILE + 6, GROUND * TILE - height, width, height)


def player_at(world: FakeWorld, column: int = 0) -> Player:
    """Make a player standing in a column.

    Returns:
        Player: The player.

    """
    player = Player(world.config, Inventory(10), (0, 0), GameMode.SURVIVAL)
    player.body = standing(world, column)
    return player


def block(world: FakeWorld, name: str) -> int:
    """Find a block's id.

    Returns:
        int: The id.

    """
    return world.tilemap.blocks.id_of(name)


# Distance and place


def test_sounds_are_loudest_near_and_fade_to_nothing() -> None:
    """Full volume close by, then a steady fall to silence at the limit."""
    gains = [
        (spatial((0, 0), (d * TILE, 0), TILE) or (0.0, 0.0))[0]
        for d in range(int(HEARING))
    ]
    assert gains[0] == pytest.approx(FULL)
    assert gains[int(NEAR)] == pytest.approx(FULL)
    assert all(a >= b for a, b in pairwise(gains))
    assert 0 < gains[-1] < gains[DIST] < 1.0
    assert spatial((0, 0), (HEARING * TILE, 0), TILE) is None
    assert spatial((0, 0), (0, HEARING * TILE * 2), TILE) is None


def test_sounds_are_panned_to_the_side_they_come_from() -> None:
    """Left sounds go left, right ones right, never past the limit."""
    left = spatial((0, 0), (-DIST * TILE, 0), TILE)
    right = spatial((0, 0), (DIST * TILE, 0), TILE)
    above = spatial((0, 0), (0, -DIST * TILE), TILE)
    assert left is not None
    assert right is not None
    assert above is not None
    assert left[1] < 0 < right[1]
    assert left[1] == pytest.approx(-right[1])
    assert above[1] == 0
    far = spatial((0, 0), (HEARING * TILE * 0.9, 0), TILE)
    assert far is not None
    assert far[1] == pytest.approx(MAX_PAN)


def test_heard_from_scales_the_gain_and_drops_what_is_too_far() -> None:
    """A cue carries the distance's gain times its own, and its place."""
    cue = heard_from("thump", (0, 0), (DIST * TILE, 0), TILE, 0.5)
    near = heard_from("thump", (0, 0), (0, 0), TILE, 0.5)
    assert isinstance(cue, Cue)
    assert near == Cue("thump", 0.5, 0.0)
    assert cue.name == "thump"
    assert 0 < cue.gain < HALF
    assert cue.pan > 0
    assert heard_from("thump", (0, 0), (99 * TILE, 0), TILE, 1.0) is None


# Ground


def test_blocks_sound_like_what_they_are_made_of(content: Content) -> None:
    """Each kind of ground has its surface; water and the unsaid are plain."""
    blocks = content.blocks
    expected = {
        "grass": "grass",
        "dirt": "dirt",
        "mud": "mud",
        "stone": "stone",
        "deep_basalt": "stone",
        "sand": "sand",
        "gravel": "sand",
        "snow": "snow",
        "snowy_grass": "snow",
        "oak_planks": "wood",
        "oak_log": "wood",
        "iron": "metal",
        "gold": "metal",
        "smithy": "metal",
        "cooking_pot": "metal",
        "obsidian": "glass",
        "glass": "glass",
        "water": WATER_STEP,
    }
    for name, surface in expected.items():
        assert surface_of(blocks, blocks.id_of(name)) == surface, name
    assert surface_of(blocks, 0) == "stone"


def test_every_surface_in_the_data_has_a_step_sound(content: Content) -> None:
    """No block can ask for a footstep the game cannot make."""
    for block_def in content.blocks:
        surface = surface_of(content.blocks, block_def.id)
        assert f"step_{surface}" in NAMES, block_def.name
    assert {s.value for s in Surface} >= {"grass", "dirt", "stone", "sand"}


def test_footing_is_the_block_under_the_feet(world: FakeWorld) -> None:
    """Steps follow the ground; water over the feet is wading."""
    body = standing(world)
    assert footing(world.tilemap, body, TILE) == "stone"
    for name, surface in (
        ("grass", "grass"),
        ("oak_planks", "wood"),
        ("sand", "sand"),
        ("snow", "snow"),
    ):
        world.tilemap.set(0, GROUND, block(world, name))
        assert footing(world.tilemap, body, TILE) == surface
    world.tilemap.set(0, GROUND - 1, block(world, "water"))
    assert footing(world.tilemap, body, TILE) == WATER_STEP


def test_footing_reads_the_edges_of_a_body_over_a_gap(
    world: FakeWorld,
) -> None:
    """Standing on the edge of a block still stands on it."""
    world.tilemap.set(0, GROUND, 0)
    world.tilemap.set(1, GROUND, block(world, "oak_planks"))
    body = standing(world)
    body.x = TILE - 12  # mostly over the empty tile, its edge on the planks
    assert footing(world.tilemap, body, TILE) == "wood"
    air = Body(0, 0, body.w, body.h)
    assert footing(world.tilemap, air, TILE) == "stone"


# Footsteps


def walk(ticks: int, speed: float, action: Action = Action.RUN) -> list[float]:
    """Walk a player and note the footsteps.

    Returns:
        list[float]: How loud each step was.

    """
    stride = Stride()
    steps: list[float] = []
    for tick in range(ticks):
        step = stride_step(stride, tick * speed, action, TILE)
        if step is not None:
            steps.append(step)
    return steps


def test_steps_come_at_a_walking_pace() -> None:
    """One step for each stride walked, none while standing still."""
    steps = walk(WALK_TICKS, SPEED)
    expected = WALK_TICKS * SPEED / (STRIDE_TILES * TILE)
    assert len(steps) == pytest.approx(expected, abs=1)
    assert all(step == pytest.approx(FULL) for step in steps)
    assert walk(WALK_TICKS, 0.0) == []
    assert walk(WALK_TICKS, SPEED, Action.IDLE) == []
    assert len(walk(WALK_TICKS, SPEED * 2)) > len(steps)


def test_there_are_no_steps_in_the_air_but_a_landing_thuds() -> None:
    """Falling is silent; touching down after a while is a louder step."""
    stride = Stride()
    for _ in range(LANDING_AIR - 2):
        assert stride_step(stride, 0.0, Action.FALL, TILE) is None
    assert stride_step(stride, 0.0, Action.IDLE, TILE) is None  # a hop
    for _ in range(LANDING_AIR * 6):
        assert stride_step(stride, 0.0, Action.FALL, TILE) is None
    loud = stride_step(stride, 0.0, Action.IDLE, TILE)
    assert loud is not None
    assert 1.0 < loud <= LANDING_MAX
    assert stride_step(stride, 0.0, Action.IDLE, TILE) is None


def test_being_put_somewhere_else_is_not_a_run_of_steps() -> None:
    """A jump of position (a respawn) counts for no distance walked."""
    stride = Stride()
    assert stride_step(stride, 0.0, Action.RUN, TILE) is None
    far = TELEPORT_TILES * TILE * 20
    assert stride_step(stride, far, Action.RUN, TILE) is None
    assert stride.walked == pytest.approx(0.0)


def test_swimming_strokes_are_slower_than_steps() -> None:
    """A swimmer sounds every so often, not every stride."""
    assert len(walk(WALK_TICKS, SPEED, Action.SWIM)) < len(
        walk(WALK_TICKS, SPEED)
    )


def sounds(
    world: FakeWorld, player: Player, seen: Watch, ticks: int = 0
) -> list[tuple[str, float]]:
    """Ask what a player sounds like.

    Returns:
        list[tuple[str, float]]: The sounds.

    """
    return player_sounds(world, player, seen, ticks)


def test_a_runner_steps_on_what_is_underfoot(world: FakeWorld) -> None:
    """The step sound is named for the ground it falls on."""
    for name, surface in (
        ("grass", "grass"),
        ("oak_planks", "wood"),
        ("sand", "sand"),
        ("snow", "snow"),
        ("dirt", "dirt"),
        ("iron", "metal"),
        ("obsidian", "glass"),
    ):
        for x in range(-2, RUN_TILES + 2):
            world.tilemap.set(x, GROUND, block(world, name))
        player = player_at(world)
        seen = Watch()
        heard: list[str] = []
        for tick in range(RUN_TICKS):
            player.action = Action.RUN
            player.body.x += SPEED
            heard.extend(n for n, _ in sounds(world, player, seen, tick))
        assert heard
        assert set(heard) == {f"step_{surface}"}, name


# Punches, the hook, claws


def test_a_jab_sounds_once_as_it_starts(world: FakeWorld) -> None:
    """A new punch whooshes; its ticks do not; a quick second one does."""
    player = player_at(world)
    seen = Watch()
    heard: list[str] = []
    for age in (None, 0, 1, 2, 3, None, 0, 1):
        player.swing = (
            None if age is None else Swing(None, 12, age, punch=True)
        )
        heard.extend(n for n, _ in sounds(world, player, seen))
    assert heard.count("jab") == TWO_JABS
    player.swing = Swing(None, 12, 0, punch=False)  # a tool swing: no jab
    assert "jab" not in [n for n, _ in sounds(world, player, Watch())]
    assert jab_began(None, 0)
    assert jab_began(5, 0)
    assert not jab_began(0, 1)
    assert not jab_began(None, None)
    assert not jab_began(3, None)


def test_the_hook_sounds_when_fired_latched_and_let_go(
    world: FakeWorld,
) -> None:
    """Three moments, three sounds; coming back is a quiet catch."""
    assert hook_sound(None, HookState.FLYING) == ("hook_fire", 1.0)
    assert hook_sound(HookState.FLYING, HookState.LATCHED) == (
        "hook_latch",
        1.0,
    )
    assert hook_sound(HookState.LATCHED, None) == ("hook_release", 1.0)
    caught = hook_sound(HookState.RETURNING, None)
    assert caught is not None
    assert caught[0] == "hook_release"
    assert caught[1] < 1.0
    assert hook_sound(HookState.FLYING, HookState.RETURNING) is None
    assert hook_sound(HookState.FLYING, HookState.FLYING) is None
    assert hook_sound(None, None) is None
    player = player_at(world)
    seen = Watch()
    heard: list[str] = []
    for state in (None, HookState.FLYING, HookState.FLYING, HookState.LATCHED):
        player.hook = None if state is None else Hook(0, 0, 1, 0, state)
        heard.extend(n for n, _ in sounds(world, player, seen, HOOK_GAP * 4))
    player.hook = None
    heard.extend(n for n, _ in sounds(world, player, seen, HOOK_GAP * 4))
    assert heard == ["hook_fire", "hook_latch", "hook_release"]


def test_a_throw_the_server_repeats_is_one_fire(world: FakeWorld) -> None:
    """The own hook predicted, lost and sent again is not fired twice."""
    player = player_at(world)
    seen = Watch()
    heard: list[str] = []
    for tick, state in enumerate((HookState.FLYING, None, HookState.FLYING)):
        player.hook = None if state is None else Hook(0, 0, 1, 0, state)
        heard.extend(n for n, _ in sounds(world, player, seen, tick))
    assert heard.count("hook_fire") == 1


def test_claws_scrape_while_sliding_down_a_wall(world: FakeWorld) -> None:
    """A slide scrapes every so often, not every tick, and not otherwise."""
    player = player_at(world)
    seen = Watch()
    scrapes = 0
    for tick in range(SLIDE_TICKS):
        player.wall_slide = True
        scrapes += [n for n, _ in sounds(world, player, seen, tick)].count(
            "claw"
        )
    assert scrapes == pytest.approx(SLIDE_TICKS / CLAW_GAP, abs=1)
    player.wall_slide = False
    assert "claw" not in [
        n for n, _ in sounds(world, player, seen, SLIDE_TICKS * 2)
    ]


def test_each_rung_of_a_ladder_knocks(world: FakeWorld) -> None:
    """Climbing makes a wooden knock every so often; standing on one none."""
    player = player_at(world)
    seen = Watch()
    knocks = 0
    for tick in range(CLIMB_TICKS):
        player.action = Action.CLIMB
        player.body.y -= CLIMB_SPEED
        knocks += [n for n, _ in sounds(world, player, seen, tick)].count(
            "step_wood"
        )
    expected = CLIMB_TICKS * CLIMB_SPEED / (RUNG_TILES * TILE)
    assert knocks == pytest.approx(expected, abs=1)
    for tick in range(CLIMB_TICKS):
        assert not sounds(world, player, seen, CLIMB_TICKS + tick)


def test_a_bite_or_a_sip_sounds_as_it_starts(
    world: FakeWorld, content: Content
) -> None:
    """Food is eaten and potions drunk, once for each, not every tick."""
    player = player_at(world)
    seen = Watch()
    for item, name in (("apple", "eat"), ("swiftness_potion", "drink")):
        player.swing = Swing(
            ItemStack(content.items[item], 1).item,
            20,
            style=CONSUME_STYLE,
        )
        heard: list[str] = []
        for tick in range(BITE_TICKS):
            player.swing.age = tick
            heard.extend(n for n, _ in sounds(world, player, seen, tick))
        assert heard == [name]
        player.swing = None
        sounds(world, player, seen)


# Bosses


def boss(name: str, act: str = "") -> Mob:
    """Make a boss in the middle of a move.

    Returns:
        Mob: The creature.

    """
    mob = Mob(KINDS[name], (X_OF_BOSS, 0.0))
    mob.act = act
    return mob


def test_a_boss_is_heard_winding_up_letting_go_and_falling() -> None:
    """Each move a boss warns of, and its end, has a sound; a rest none."""
    seen: dict[int, BossSeen] = {}
    steps = (
        ({1: boss("slime_baron")}, ["boss_spawn"]),
        ({1: boss("slime_baron")}, []),
        ({1: boss("slime_baron", ACT_PUFF)}, ["boss_windup"]),
        ({1: boss("slime_baron", ACT_PUFF)}, []),
        ({1: boss("slime_baron")}, ["boss_volley"]),
        ({1: boss("slime_baron", ACT_BOUNCE)}, []),
        ({1: boss("slime_baron")}, ["crush"]),
        ({}, ["boss_roar"]),
        ({}, []),
    )
    for mobs, expected in steps:
        seen, heard = boss_sounds(seen, mobs)
        assert [name for name, _, _ in heard] == expected


def test_a_boss_that_was_already_there_does_not_arrive() -> None:
    """Bosses in view at the first look, and heirs of a split, are no spawn."""
    _, heard = boss_sounds({}, {1: boss("slime_baron")}, first=True)
    assert heard == []
    seen, heard = boss_sounds({}, {1: boss("slime_baron")})
    assert [n for n, _, _ in heard] == ["boss_spawn"]
    assert 0 < heard[0][2] <= 1.0
    _, heard = boss_sounds(
        seen, {1: boss("slime_baron"), 2: boss("slime_baronet")}
    )
    assert heard == []


def test_a_boss_changes_once_when_it_is_first_seen_at_half_health() -> None:
    """A stinger for the half way mark, not again while it stays weak."""
    mob = boss("slime_baron")
    seen, _ = boss_sounds({}, {1: mob}, first=True)
    mob.health = mob.kind.health // 2 + 1
    seen, heard = boss_sounds(seen, {1: mob})
    assert heard == []
    mob.health = mob.kind.health // 2
    seen, heard = boss_sounds(seen, {1: mob})
    assert [n for n, _, _ in heard] == ["boss_phase"]
    mob.health = 1
    seen, heard = boss_sounds(seen, {1: mob})
    assert heard == []
    # A health that is not told (zero) is no change.
    other = boss("dune_pharaoh")
    other.health = 0
    seen, _ = boss_sounds({}, {2: other}, first=True)
    _, heard = boss_sounds(seen, {2: other})
    assert heard == []


def test_the_soundscape_hears_a_boss_arrive_only_after_the_first_look() -> (
    None
):
    """Joining a world with a boss in view is quiet; a new one is not."""
    ears = Soundscape(Audio(enabled=False))
    view = SimpleNamespace(
        mobs={1: boss("slime_baron")}, config=SimpleNamespace(tile_size=TILE)
    )
    where = (X_OF_BOSS, 0.0)
    ears._boss_moves(view, where)  # type: ignore[arg-type]  # ruff: ignore[private-member-access]
    assert not ears._cues  # ruff: ignore[private-member-access]
    view.mobs[2] = boss("frost_warden")
    ears._boss_moves(view, where)  # type: ignore[arg-type]  # ruff: ignore[private-member-access]
    assert "boss_spawn" in ears._cues  # ruff: ignore[private-member-access]


def test_a_boss_that_leaves_view_and_returns_has_its_stinger_once() -> None:
    """The stinger is for the spawn: a boss seen again is not arriving."""
    announced: set[int] = set()
    mob = boss("frost_warden")
    seen, heard = boss_sounds({}, {1: mob}, announced=announced)
    assert [name for name, _, _ in heard] == ["boss_spawn"]
    seen, _ = boss_sounds(seen, {}, announced=announced)
    assert not seen
    _, heard = boss_sounds(seen, {1: mob}, announced=announced)
    assert "boss_spawn" not in [name for name, _, _ in heard]
    _, heard = boss_sounds({}, {2: boss("frost_warden")}, announced=announced)
    assert [name for name, _, _ in heard] == ["boss_spawn"]


def test_the_soundscape_does_not_repeat_a_stinger_for_a_returning_boss() -> (
    None
):
    """A boss dropped from the snapshot and back is not a new arrival."""
    ears = Soundscape(Audio(enabled=False))
    view = SimpleNamespace(mobs={}, config=SimpleNamespace(tile_size=TILE))
    where = (X_OF_BOSS, 0.0)
    ears._boss_moves(view, where)  # type: ignore[arg-type]  # ruff: ignore[private-member-access]
    view.mobs[1] = boss("frost_warden")
    ears._boss_moves(view, where)  # type: ignore[arg-type]  # ruff: ignore[private-member-access]
    assert "boss_spawn" in ears._cues  # ruff: ignore[private-member-access]
    view.mobs.clear()
    ears._boss_moves(view, where)  # type: ignore[arg-type]  # ruff: ignore[private-member-access]
    ears._cues.clear()  # ruff: ignore[private-member-access]
    view.mobs[1] = boss("frost_warden")
    ears._boss_moves(view, where)  # type: ignore[arg-type]  # ruff: ignore[private-member-access]
    assert "boss_spawn" not in ears._cues  # ruff: ignore[private-member-access]


def test_a_boss_that_splits_in_two_does_not_roar() -> None:
    """The baron breaking into baronets is not a death."""
    seen, _ = boss_sounds({}, {1: boss("slime_baron", ACT_SPLIT)})
    _, heard = boss_sounds(seen, {2: boss("slime_baronet")})
    assert heard == []


def test_only_bosses_and_only_their_own_moves_are_heard() -> None:
    """Ordinary creatures coming and going make no boss sound."""
    seen, heard = boss_sounds({}, {1: Mob(KINDS["zombie"], (0.0, 0.0))})
    assert not seen
    assert not heard
    mob = boss("slime_baron")
    _, heard = boss_sounds({1: BossSeen(ACT_CAST, (1.0, 2.0))}, {1: mob})
    assert [(n, w) for n, w, _ in heard] == [("boss_volley", mob.body.center)]


# Blocks


def test_blocks_break_place_hit_and_glass_shatters(content: Content) -> None:
    """Each change of a block has its sound; glass and obsidian shatter."""
    blocks = content.blocks
    ids = blocks.id_of
    assert tile_sound(blocks, ids("stone"), 0) == "break"
    assert tile_sound(blocks, ids("obsidian"), 0) == "break_glass"
    assert tile_sound(blocks, ids("glass"), 0) == "break_glass"
    assert tile_sound(blocks, ids("ice"), 0) == "break_glass"
    assert tile_sound(blocks, 0, ids("obsidian")) == "place_glass"
    assert tile_sound(blocks, ids("oak_log"), ids("oak_planks")) == "hit_wood"
    assert tile_sound(blocks, ids("oak_leaf"), 0) == "break_grass"


def test_every_material_sounds_its_own_way(content: Content) -> None:
    """Breaking, placing and hitting follow what a block is made of."""
    blocks = content.blocks
    ids = blocks.id_of
    for name, ground in {
        "dirt": "dirt",
        "mud": "mud",
        "sand": "sand",
        "gravel": "sand",
        "snow": "snow",
        "oak_planks": "wood",
        "iron": "metal",
        "poppy": "grass",
        "tall_grass": "grass",
        "torch": "wood",
    }.items():
        assert tile_sound(blocks, ids(name), 0) == f"break_{ground}", name
        assert tile_sound(blocks, 0, ids(name)) == f"place_{ground}", name
    # Stone, and what says nothing, keeps the plain sounds.
    assert tile_sound(blocks, ids("stone"), 0) == "break"
    assert tile_sound(blocks, 0, ids("furnace")) == "place"
    # Liquids are silent in the events; the name never asks for a sound
    # that does not exist.
    assert tile_sound(blocks, ids("water"), 0) == "break"


def test_every_sound_the_events_name_exists(content: Content) -> None:
    """Whatever the rules pick can be played."""
    blocks = content.blocks
    picked = {
        tile_sound(blocks, old, new)
        for old in range(len(blocks))
        for new in (0, 1, 2)
    }
    picked |= {craft_sound(r.station) for r in content.recipes}
    picked |= {craft_sound(None), "sand_land", "crush", "thump", "thud"}
    picked |= {"jab", "claw", "hook_fire", "hook_latch", "hook_release"}
    picked |= {"crumple", "waypoint", "map_open", "map_close", "ready"}
    picked |= {"achievement", "bird", "cricket", "drip"}
    picked |= {"boss_spawn", "boss_phase", "boss_windup", "boss_roar"}
    picked |= {"door_open", "door_close", "chest_open", "chest_close"}
    picked |= {name for name, _ in (*LAUNCHES.values(), THROWN)}
    picked |= set(IMPACTS.values()) | {"hit"}
    assert picked <= set(NAMES)


def test_deep_basalt_cannot_break_so_it_only_ever_thuds(
    content: Content,
) -> None:
    """The floor is unbreakable: its sound is the dull knock, never a break."""
    basalt = content.blocks.by_name("deep_basalt")
    assert basalt.spec.unbreakable
    assert tile_sound(content.blocks, basalt.id, basalt.id) == "hit"
    assert "thud" in NAMES


def test_stations_have_their_own_craft_sound(content: Content) -> None:
    """Smithy, loom, alembic, pot and mason's table each sound different."""
    names = {
        craft_sound(s)
        for s in ("smithy", "loom", "alembic", "cooking_pot", "mason_table")
    }
    assert names == {"clang", "clack", "brew", "simmer", "chisel"}
    assert craft_sound("bench") == "craft"
    assert craft_sound(None) == "craft"
    assert craft_sound("") == "craft"
    stations = {r.station for r in content.recipes if r.station}
    assert {"smithy", "loom", "alembic", "cooking_pot", "mason_table"} <= (
        stations
    )


def test_sand_falling_is_silent_until_it_lands(world: FakeWorld) -> None:
    """A falling block makes no break and place; landing makes one thud."""
    sand = block(world, "sand")
    tilemap = world.tilemap
    tilemap.set(5, GROUND - 3, sand)
    world.tile_changes = [(5, GROUND - 4, sand, 0), (5, GROUND - 3, 0, sand)]
    assert block_cues(world, (5 * TILE, 0), []) == {}
    tilemap.set(5, GROUND - 1, sand)
    tilemap.set(5, GROUND - 2, 0)
    world.tile_changes = [(5, GROUND - 2, sand, 0), (5, GROUND - 1, 0, sand)]
    moving, landed = landings(tilemap, world.tile_changes)
    assert landed == [(5, GROUND - 1)]
    assert moving == {(5, GROUND - 2), (5, GROUND - 1)}
    cues = block_cues(world, (5 * TILE, GROUND * TILE), [])
    assert list(cues) == ["sand_land"]
    far = block_cues(world, (5 * TILE + 99 * TILE, GROUND * TILE), [])
    assert far == {}


def test_sand_crushes_what_it_lands_on(world: FakeWorld) -> None:
    """A creature or player hurt where it lands makes it a crush."""
    sand = block(world, "sand")
    world.tilemap.set(5, GROUND - 1, sand)
    world.tile_changes = [(5, GROUND - 2, sand, 0), (5, GROUND - 1, 0, sand)]
    at = (5.5 * TILE, (GROUND - 1) * TILE)
    assert list(block_cues(world, at, [at])) == ["crush"]
    elsewhere = (50 * TILE, 0.0)
    assert list(block_cues(world, at, [elsewhere])) == ["sand_land"]


def test_placed_sand_is_a_place_not_a_landing(world: FakeWorld) -> None:
    """Only blocks that came from above land; one built there is placed."""
    sand = block(world, "sand")
    world.tilemap.set(5, GROUND - 1, sand)
    world.tile_changes = [(5, GROUND - 1, 0, sand)]
    assert list(block_cues(world, (5 * TILE, 0), [])) == ["place_sand"]


def test_blocks_are_heard_from_where_they_are(world: FakeWorld) -> None:
    """Obsidian breaking shatters; the loudest of a kind is kept; panned."""
    obsidian = block(world, "obsidian")
    stone = block(world, "stone")
    world.tile_changes = [
        (-DIST, 0, obsidian, 0),
        (DIST * 2, 0, stone, 0),
        (0, 0, stone, 0),
    ]
    world.tile_hits = [(1, 0), (-1, 0)]
    cues = block_cues(world, (0.5 * TILE, 0.5 * TILE), [])
    assert set(cues) == {"break_glass", "break", "hit"}
    assert cues["break"].gain == pytest.approx(1.0)  # the nearest one
    assert cues["break_glass"].pan < 0
    assert cues["break_glass"].gain < 1.0


def test_running_water_is_silent(world: FakeWorld) -> None:
    """Water appearing or vanishing makes no sound."""
    water = block(world, "water")
    world.tile_changes = [(1, 0, 0, water), (2, 0, water, 0)]
    assert block_cues(world, (0, 0), []) == {}


# Ambience


def test_wind_is_heard_in_the_open_in_step_with_its_strength() -> None:
    """A calm is silent, a breeze faint, a gale loud, and it keeps growing."""
    levels = [
        ambience_targets(Surroundings(wind=w))["wind"]
        for w in (0.0, 0.2, 0.5, 1.0, 1.5)
    ]
    assert levels[0] == levels[1] == 0
    assert all(a < b for a, b in pairwise(levels[1:]))
    assert levels[-1] == pytest.approx(1.0)


def test_wind_is_for_the_open_air_only() -> None:
    """Under a roof the wind is faint; underground it is gone."""
    gale = 1.2
    outside = ambience_targets(Surroundings(wind=gale))["wind"]
    roofed = ambience_targets(Surroundings(wind=gale, sheltered=True))["wind"]
    caved = ambience_targets(Surroundings(wind=gale, depth=60.0))["wind"]
    assert outside > roofed > 0
    assert caved == 0
    storm = ambience_targets(Surroundings(wind=0.5, storm=True))["wind"]
    assert storm > ambience_targets(Surroundings(wind=0.5))["wind"]


def test_rain_sounds_different_on_a_roof_and_on_open_ground() -> None:
    """Open ground hisses, a roof drums, a cave hears neither."""
    out = ambience_targets(Surroundings(rain=0.8))
    under = ambience_targets(Surroundings(sheltered=True, rain=0.8))
    deep = ambience_targets(Surroundings(depth=60.0, sheltered=True, rain=0.8))
    assert out["rain_open"] > 0
    assert out["rain_roof"] == 0
    assert under["rain_roof"] > 0
    assert under["rain_open"] == 0
    assert deep["rain_open"] == deep["rain_roof"] == 0
    dry = ambience_targets(Surroundings())
    assert dry["rain_open"] == dry["rain_roof"] == 0
    heavy = ambience_targets(Surroundings(rain=1.0))["rain_open"]
    drizzle = ambience_targets(Surroundings(rain=0.1))["rain_open"]
    assert 0 < drizzle < heavy <= 1.0


def test_rumble_comes_on_with_depth() -> None:
    """None at the surface, all of it deep down, steadily between."""
    levels = [
        ambience_targets(Surroundings(depth=d))["rumble"]
        for d in (-5.0, 5.0, 15.0, 22.0, 40.0)
    ]
    assert levels[0] == levels[1] == 0
    assert levels[2] < levels[3] < levels[4]
    assert max(levels) <= 1.0
    assert set(ambience_targets(Surroundings())) == set(BEDS)


def test_birds_by_day_crickets_by_night_drips_underground() -> None:
    """Each ambient sound belongs to its place and time, never in rain."""
    rng = np.random.default_rng(1)

    def names(here: Surroundings) -> set[str]:
        return {c.name for c in ambient_cues(here, rng, SECONDS)}

    assert names(Surroundings(daylight=1.0)) == {"bird"}
    assert names(Surroundings(daylight=0.0)) == {"cricket"}
    assert names(Surroundings(daylight=1.0, depth=60.0)) == {"drip"}
    assert names(Surroundings(daylight=0.0, depth=60.0)) == {"drip"}
    assert names(Surroundings(daylight=1.0, rain=0.5)) == set()
    assert names(Surroundings(daylight=0.0, rain=0.5)) == set()
    assert names(Surroundings(daylight=0.45)) == set()  # dusk is between
    indoors = ambient_cues(
        Surroundings(daylight=1.0, sheltered=True), rng, SECONDS
    )
    assert indoors
    assert all(c.gain <= SHELTER_EVENTS for c in indoors)
    assert all(abs(c.pan) <= 1.0 for c in indoors)


def test_deserts_and_cold_places_are_quieter_than_meadows() -> None:
    """Fewer birds over sand, fewer birds and crickets in the snow."""
    moments = 1.0

    def count(here: Surroundings) -> int:
        rng = np.random.default_rng(4)
        return sum(
            len(ambient_cues(here, rng, moments)) for _ in range(TRIALS)
        )

    meadow = count(Surroundings(daylight=1.0))
    assert count(Surroundings(daylight=1.0, dry=1.0)) < meadow
    assert count(Surroundings(daylight=1.0, snowing=True)) < meadow
    night = count(Surroundings(daylight=0.0))
    assert count(Surroundings(daylight=0.0, snowing=True)) < night
    assert count(Surroundings(daylight=0.0, dry=1.0)) == night


def test_ambient_sounds_come_by_chance() -> None:
    """In a short moment a bird is unlikely; over a long one it is sure."""
    rng = np.random.default_rng(2)
    here = Surroundings(daylight=1.0)
    brief = sum(len(ambient_cues(here, rng, 0.1)) for _ in range(TRIALS))
    assert 0 < brief < TRIALS


def test_beds_ease_into_their_levels_and_never_jump() -> None:
    """Levels glide towards the targets: smooth, bounded, and they arrive."""
    blend = Blend()
    targets = {"wind": 1.0, "rain_open": 0.5}
    seen = []
    for _ in range(60 * 10):
        blend.step(targets, 1 / 60)
        seen.append(blend.levels["wind"])
    steps = np.diff([0.0, *seen])
    assert (steps >= 0).all()
    assert steps.max() < MAX_EASE_STEP
    assert seen[-1] == pytest.approx(1.0, abs=SILENT)
    assert blend.levels["rain_open"] == pytest.approx(HALF, abs=SILENT)
    assert blend.levels["rumble"] == 0
    for _ in range(60 * 10):
        blend.step({}, 1 / 60)
    assert max(blend.levels.values()) < SILENT


def test_thunder_follows_a_flash_of_lightning() -> None:
    """A storm's flash is heard a moment later, once; calm weather has none."""
    rate = 60
    sky = SimpleNamespace(tick_rate=rate)
    ears = Soundscape(Audio(enabled=False))
    flashed: list[int] = []
    rolled: list[int] = []
    was = 0.0
    for tick in range(3 * STRIKE_SLOT):
        ears.ticks = tick
        ears._cues.clear()  # ruff: ignore[private-member-access]
        world = SimpleNamespace(clock=tick, config=sky, weather="storm")
        ears._thunder_rolls(world)  # type: ignore[arg-type]  # ruff: ignore[private-member-access]
        flash = lightning(tick, rate, "storm")
        if flash > 0 and was == 0:
            flashed.append(tick)
        was = flash
        if "thunder" in ears._cues:  # ruff: ignore[private-member-access]
            rolled.append(tick)
    assert flashed
    assert len(rolled) == len(flashed)
    for strike, thunder in zip(flashed, rolled, strict=True):
        assert thunder - strike >= round(THUNDER_DELAY[0] * rate)
        assert thunder - strike <= round(THUNDER_DELAY[1] * rate)
    ears = Soundscape(Audio(enabled=False))
    for tick in range(3 * STRIKE_SLOT):
        ears.ticks = tick
        world = SimpleNamespace(clock=tick, config=sky, weather="clear")
        ears._thunder_rolls(world)  # type: ignore[arg-type]  # ruff: ignore[private-member-access]
    assert not ears._cues  # ruff: ignore[private-member-access]


def test_thunder_is_muffled_indoors_and_gone_deep_underground() -> None:
    """The cave and the roof take it away, never adding to it."""
    rng = np.random.default_rng(3)
    open_air = thunder_cue(Surroundings(), rng)
    roofed = thunder_cue(Surroundings(sheltered=True), rng)
    deep = thunder_cue(Surroundings(depth=100.0), rng)
    assert open_air is not None
    assert roofed is not None
    assert open_air.name == "thunder"
    assert roofed.gain <= SHELTER_THUNDER
    assert deep is None


def test_doors_swing_instead_of_knocking(content: Content) -> None:
    """A door, trapdoor or gate changing state sounds open or shut."""
    blocks = content.blocks
    for shut, opened in (
        ("wooden_door", "wooden_door_open"),
        ("trapdoor", "trapdoor_open"),
        ("fence_gate", "fence_gate_open"),
    ):
        assert tile_sound(
            blocks, blocks.id_of(shut), blocks.id_of(opened)
        ) == ("door_open"), shut
        assert tile_sound(
            blocks, blocks.id_of(opened), blocks.id_of(shut)
        ) == ("door_close"), shut
    # Putting one up or taking it down is still an ordinary block sound.
    assert tile_sound(blocks, 0, blocks.id_of("wooden_door")) == "place_wood"
    assert {"door_open", "door_close"} <= set(NAMES)


def test_a_chest_lid_sounds_as_the_chest_opens_and_closes(
    world: FakeWorld,
) -> None:
    """Only chests have a lid: not the furnace, the bin or a broken chest."""
    blocks = world.tilemap.blocks
    chest, large = block(world, "chest"), block(world, "large_chest")
    assert has_lid(blocks, chest)
    assert has_lid(blocks, large)
    assert not has_lid(blocks, block(world, "furnace"))
    assert not has_lid(blocks, block(world, "trash_can"))
    assert not has_lid(blocks, block(world, "stone"))
    world.tilemap.set(3, GROUND - 1, chest)
    world.tilemap.set(-3, GROUND - 1, block(world, "furnace"))
    view = SimpleNamespace(
        tilemap=world.tilemap, config=world.config, chest_tile=None
    )
    ears = Soundscape(Audio(enabled=False))
    where = standing(world).center

    def heard() -> list[str]:
        ears._cues.clear()  # ruff: ignore[private-member-access]
        ears._chest_moves(view, where)  # type: ignore[arg-type]  # ruff: ignore[private-member-access]
        return sorted(ears._cues)  # ruff: ignore[private-member-access]

    assert heard() == []
    view.chest_tile = (3, GROUND - 1)
    assert heard() == ["chest_open"]
    assert heard() == []
    view.chest_tile = None
    assert heard() == ["chest_close"]
    view.chest_tile = (-3, GROUND - 1)
    assert heard() == []
    view.chest_tile = (3, GROUND - 1)
    assert heard() == ["chest_open"]
    world.tilemap.set(3, GROUND - 1, 0)
    view.chest_tile = None
    assert heard() == []


# Creature voices

SEVERAL = 3
"""Calls of a herd that twenty seconds must hold."""
FAR = 12 * TILE
"""Pixels, a distance that is heard but faint."""


def cry(
    kind: str,
    mob_id: int = 1,
    *,
    gain: float = 1.0,
    baby: bool = False,
    dying: bool = False,
) -> Cry:
    """Make a call of a creature.

    Returns:
        Cry: At a gain of 1 unless told.

    """
    return Cry(kind, mob_id, gain, baby=baby, dying=dying)


def test_voices_belong_to_creatures_that_exist_and_sounds_that_do_too() -> (
    None
):
    """Each voiced kind is a real creature, no boss, and its sounds exist."""
    for kind, voice in CALLS.items():
        assert kind in KINDS, kind
        assert not KINDS[kind].boss, kind
        assert voice.family in VOICES, kind
        assert voice.pitches
        assert f"voice_{voice.family}" in NAMES
        assert f"voice_{voice.family}_death" in NAMES
    # Every family is used by somebody.
    assert {voice.family for voice in CALLS.values()} == set(VOICES)


def test_silent_kinds_make_no_sound() -> None:
    """Snails, fish, insects and bosses are not given a voice."""
    for kind in ("snail", "fish", "butterfly", "firefly", "jellyfish"):
        assert kind in KINDS
        assert voice_cue(cry(kind), (0.0, 0.0), (0.0, 0.0), TILE) is None
    for name, kind in KINDS.items():
        if kind.boss:
            assert name not in CALLS


def test_a_cry_fades_with_distance_and_is_gone_out_of_earshot() -> None:
    """Placed by the Soundscape's own rules: near, far, too far, to a side."""
    here = (0.0, 0.0)
    near = voice_cue(cry("cow"), here, (0.0, 0.0), TILE)
    far = voice_cue(cry("cow"), here, (FAR, 0.0), TILE)
    away = voice_cue(cry("cow"), here, (HEARING * TILE * 1.1, 0.0), TILE)
    assert near is not None
    assert far is not None
    assert near.gain > far.gain > 0
    assert far.pan > 0
    assert away is None


def test_each_creature_keeps_its_pitch_and_young_ones_are_high() -> None:
    """The version follows the creature's id and kind, not chance."""
    here = (0.0, 0.0)
    for mob_id in range(10):
        first = voice_cue(cry("goat", mob_id), here, here, TILE)
        again = voice_cue(cry("goat", mob_id), here, here, TILE)
        assert first is not None
        assert again is not None
        assert first.variant == again.variant
        assert first.variant in CALLS["goat"].pitches
    pitches = {
        voice_cue(cry("sheep", i), here, here, TILE).variant  # type: ignore[union-attr]
        for i in range(20)
    }
    assert len(pitches) > 1
    baby = voice_cue(cry("sheep", 7, baby=True), here, here, TILE)
    assert baby is not None
    assert baby.variant in BABY_PITCH
    # The last cry is its own sound, with the same pitch.
    last = voice_cue(cry("goat", 4, dying=True), here, here, TILE)
    first = voice_cue(cry("goat", 4), here, here, TILE)
    assert last is not None
    assert first is not None
    assert last.name == first.name + "_death"
    assert last.variant == first.variant


def test_voices_are_quiet_by_default() -> None:
    """A call out of the blue is softer than a cry of pain, never louder."""
    here = (0.0, 0.0)
    cue = voice_cue(cry("wolf", gain=IDLE_GAIN), here, here, TILE)
    assert cue is not None
    assert cue.gain <= IDLE_GAIN < 1.0


def hit_of(kind: str, mob_id: int = 1, *, killed: bool = False) -> MobHit:
    """Make a blow on a creature standing next to the listener.

    Returns:
        MobHit: The blow.

    """
    return MobHit(0.0, 0.0, killed=killed, kind=kind, mob=mob_id)


def test_a_crowd_struck_at_once_cries_once_and_not_every_blow() -> None:
    """One cry of a family per `HURT_GAP`; the last cry has its own gap."""
    ears = Soundscape(Audio(enabled=False))
    here = (0.0, 0.0)

    def cried(hit: MobHit) -> list[str]:
        ears._cues.clear()  # ruff: ignore[private-member-access]
        ears._cry(hit, here, TILE)  # ruff: ignore[private-member-access]
        return sorted(ears._cues)  # ruff: ignore[private-member-access]

    ears.ticks = 100
    assert cried(hit_of("zombie")) == ["voice_groan"]
    # Another of the same family at once is the same cry.
    assert cried(hit_of("dune_shambler", 2)) == []
    # Another family is not held back.
    assert cried(hit_of("cow", 3)) == ["voice_moo"]
    ears.ticks += HURT_GAP - 1
    assert cried(hit_of("zombie")) == []
    ears.ticks += 1
    assert cried(hit_of("zombie")) == ["voice_groan"]
    # Dying is a sound of its own and is held back by a shorter wait.
    assert cried(hit_of("zombie", killed=True)) == ["voice_groan_death"]
    assert cried(hit_of("zombie", 2, killed=True)) == []
    ears.ticks += DEATH_GAP
    assert cried(hit_of("zombie", 2, killed=True)) == ["voice_groan_death"]
    # Snails say nothing, and far creatures are not heard.
    assert cried(hit_of("snail")) == []
    ears._cry(MobHit(HEARING * TILE * 2, 0.0, kind="cow"), here, TILE)  # ruff: ignore[private-member-access]
    assert "voice_moo" not in ears._cues  # ruff: ignore[private-member-access]


def creature(
    kind: str, x: float, *, roosting: bool = False, sitting: bool = False
) -> Mob:
    """Make a creature at a place on the ground line.

    Returns:
        Mob: The creature.

    """
    mob = Mob(KINDS[kind], (x, 0.0))
    mob.roosting = roosting
    mob.sitting = sitting
    return mob


def test_idle_calls_come_by_chance_from_creatures_in_earshot() -> None:
    """Rolled each look; the nearest caller wins, and it is soft."""
    rng = np.random.default_rng(1)
    here = (0.0, 0.0)
    mobs = {1: creature("cow", 2 * TILE), 2: creature("cow", 9 * TILE)}
    # Nobody calls when the chance is nil.
    assert idle_call(mobs, here, TILE, rng, 0.0) is None
    # A long look makes it certain.
    cue = idle_call(mobs, here, TILE, rng, 1000.0)
    assert cue is not None
    assert cue.name == "voice_moo"
    assert cue.gain <= IDLE_GAIN
    near = voice_cue(
        cry("cow", 1, gain=IDLE_GAIN), here, mobs[1].body.center, TILE
    )
    assert near is not None
    assert cue.gain == near.gain


def test_idle_calls_skip_the_silent_the_sleeping_and_the_far() -> None:
    """Snails, hanging bats, a sitting wolf and creatures beyond reach."""
    rng = np.random.default_rng(2)
    here = (0.0, 0.0)
    mobs = {
        1: creature("snail", 2 * TILE),
        2: creature("bat", 2 * TILE, roosting=True),
        3: creature("wolf", 3 * TILE, sitting=True),
        4: creature("cow", (IDLE_REACH + 2) * TILE),
    }
    assert idle_call(mobs, here, TILE, rng, 1000.0) is None


def test_idle_calls_are_spaced_out_however_many_creatures_there_are(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A herd calls one at a time, `IDLE_GAP_SECONDS` apart at least."""
    # A rate so high that every look has a caller.
    monkeypatch.setattr("sch5n.client.soundscape.IDLE_RATE", 1000.0)
    ears = Soundscape(Audio(enabled=False))
    rate = 60
    view = SimpleNamespace(
        mobs={i: creature("sheep", i * TILE) for i in range(1, 9)},
        config=SimpleNamespace(tick_rate=rate, tile_size=TILE),
    )
    calls: list[int] = []
    for tick in range(0, 20 * rate, 6):
        ears.ticks = tick
        ears._cues.clear()  # ruff: ignore[private-member-access]
        ears.rng = np.random.default_rng(tick)
        ears._idle_voices(view, (0.0, 0.0))  # type: ignore[arg-type]  # ruff: ignore[private-member-access]
        if ears._cues:  # ruff: ignore[private-member-access]
            calls.append(tick)
    assert len(calls) >= SEVERAL
    assert all(b - a >= IDLE_GAP_SECONDS * rate for a, b in pairwise(calls))
