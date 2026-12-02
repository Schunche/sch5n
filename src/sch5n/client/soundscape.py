# Copyright (c) 2026 Schunche
"""What the game sounds like: which sound each happening makes, and how loud.

The rules here are plain functions of game state, so they can be tested
without a sound device or a window. `Soundscape` watches a client's world
every tick and hands the sounds to `Audio`:

- block changes (breaking, placing, hits, falling sand landing or crushing),
- footsteps by the ground a player stands on, landings, wading,
- punches, blows on creatures, the grappling hook, climbing claws, ladders,
  eating and drinking, the windups, volleys and deaths of bosses,
- the ambience: beds of wind, rain and rumble that swell and fade with the
  place, the weather and the time, and now and then a bird, a cricket, a
  drip or the thunder after a flash of lightning.

Sounds from other players and creatures come with a distance falloff and a
pan between the speakers (`spatial`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Protocol

import numpy as np

from sch5n.client.audio import Cue
from sch5n.client.synth import BEDS, WATER_STEP
from sch5n.game.content import Surface
from sch5n.game.daylight import daylight, phase
from sch5n.game.grapple import HookState
from sch5n.game.mobs import (
    ACT_BOUNCE,
    ACT_CAST,
    ACT_CAST_VOLLEY,
    ACT_PUFF,
    ACT_SPLIT,
    ACT_WOBBLE,
    KINDS,
)
from sch5n.game.player import CONSUME_STYLE, GROUND_REACH, Action
from sch5n.game.projectiles import GRAVITY
from sch5n.game.weather import lightning, weather_at

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from sch5n.client.audio import Audio
    from sch5n.game.config import GameConfig, Settings
    from sch5n.game.content import BlockRegistry
    from sch5n.game.mobs import Mob
    from sch5n.game.physics import Body
    from sch5n.game.player import Player
    from sch5n.game.projectiles import Projectile
    from sch5n.net.client import ClientWorld, MobHit
    from sch5n.world.tilemap import TileMap

type Point = tuple[float, float]


class SoundWorld(Protocol):
    """What the sounds need to know of a world: a client's, or a stand in."""

    @property
    def config(self) -> GameConfig:
        """The game's rules, for the size of a tile."""
        ...

    @property
    def tilemap(self) -> TileMap:
        """The blocks."""
        ...

    @property
    def tile_changes(self) -> Sequence[tuple[int, int, int, int]]:
        """`(x, y, old, new)` blocks of the last snapshot."""
        ...

    @property
    def tile_hits(self) -> Sequence[tuple[int, int]]:
        """Tiles that were hurt but held, in the last snapshot."""
        ...


HEARING = 24.0
"""Tiles from the player within which sounds of the world can be heard."""
NEAR = 1.5
"""Tiles within which a sound is at full volume."""
FALLOFF = 2.0
"""How steeply a sound fades with distance: the share left is
`((HEARING - d) / (HEARING - NEAR)) ** FALLOFF`."""
PAN_SPAN = 12.0
"""Tiles to one side at which a sound is as far to that side as it gets."""
MAX_PAN = 0.85
"""Furthest a sound is placed to one side; a little is left on the other."""


def spatial(
    listener: Point, source: Point, tile_size: float
) -> tuple[float, float] | None:
    """Work out how a sound from a place is heard.

    Returns:
        tuple[float, float] | None: Gain (1 near, falling to 0 at
        `HEARING`) and pan (-1 left to 1 right), or `None` when the sound is
        too far to be heard. Positions are in world pixels.

    """
    dx = (source[0] - listener[0]) / tile_size
    dy = (source[1] - listener[1]) / tile_size
    distance = math.hypot(dx, dy)
    if distance >= HEARING:
        return None
    share = 1.0
    if distance > NEAR:
        share = ((HEARING - distance) / (HEARING - NEAR)) ** FALLOFF
    pan = max(-1.0, min(1.0, dx / PAN_SPAN)) * MAX_PAN
    return share, pan


def heard_from(
    name: str, listener: Point, source: Point, tile_size: float, gain: float
) -> Cue | None:
    """Make the cue for a sound that comes from somewhere in the world.

    Returns:
        Cue | None: The sound, quieter and panned by where it is, or
        `None` when it is too far away.

    """
    heard = spatial(listener, source, tile_size)
    if heard is None:
        return None
    return Cue(name, gain * heard[0], heard[1])


def ramp(value: float, low: float, high: float) -> float:
    """Ease a value from 0 at `low` to 1 at `high`, smoothly.

    Returns:
        float: 0 to 1.

    """
    share = max(0.0, min(1.0, (value - low) / (high - low)))
    return share * share * (3.0 - 2.0 * share)


# Ground

STONE_STEP = Surface.STONE.value


def surface_of(blocks: BlockRegistry, block_id: int) -> str:
    """Find what a block sounds like underfoot.

    Returns:
        str: A `Surface` name, or `water` for liquids. Blocks that say
        nothing, and air, sound like stone.

    """
    if blocks.liquid[block_id]:
        return WATER_STEP
    block = blocks.get(block_id)
    if block is None or block.spec.surface is None:
        return STONE_STEP
    return block.spec.surface.value


def footing(tilemap: TileMap, body: Body, tile_size: int) -> str:
    """Find what a body stands on, or wades through.

    Returns:
        str: A `Surface` name or `water`: water when the feet are in it,
        else the first solid block under the middle of the body, then under
        its two edges.

    """
    blocks = tilemap.blocks
    column = math.floor(body.center[0] / tile_size)
    feet = math.floor((body.y + body.h - 1) / tile_size)
    if blocks.liquid[tilemap.get(column, feet)]:
        return WATER_STEP
    row = math.floor((body.y + body.h + GROUND_REACH) / tile_size)
    for x in (
        column,
        math.floor(body.x / tile_size),
        math.floor((body.x + body.w - 1) / tile_size),
    ):
        block = tilemap.get(x, row)
        if blocks.solid[block]:
            return surface_of(blocks, block)
    return STONE_STEP


STRIDE_TILES = 1.1
"""Tiles walked between two footsteps."""
LANDING_AIR = 6
"""Ticks in the air after which touching down is heard."""
LANDING_SCALE = 40.0
"""Ticks in the air that make a landing twice as loud as a step."""
LANDING_MAX = 1.8
"""Loudest a landing is, as a multiple of a step."""
SWIM_STRIDE = 1.6
"""Strokes are this much further apart than steps."""
TELEPORT_TILES = 2.0
"""Tiles in one tick that count as being put somewhere else, not walking."""
_AIR = frozenset({Action.JUMP, Action.FALL})
_FOOT = frozenset({Action.RUN, Action.SWIM})


@dataclass(slots=True)
class Stride:
    """How far a player has walked since the last footstep."""

    x: float | None = None
    walked: float = 0.0
    air: int = 0
    """Ticks spent in the air, for the thud of landing."""


def stride_step(
    stride: Stride, x: float, action: Action, tile_size: float
) -> float | None:
    """Count a tick of walking.

    Returns:
        float | None: How loud the footstep that is due is, as a multiple
        of an ordinary step (landings are louder), or `None` when none is.

    """
    moved = 0.0 if stride.x is None else abs(x - stride.x)
    stride.x = x
    if moved > TELEPORT_TILES * tile_size:
        moved = 0.0
    if action in _AIR:
        stride.air += 1
        return None
    air, stride.air = stride.air, 0
    if air >= LANDING_AIR:
        stride.walked = 0.0
        return min(LANDING_MAX, 1.0 + air / LANDING_SCALE)
    if action not in _FOOT:
        stride.walked = 0.0
        return None
    stride.walked += moved
    length = STRIDE_TILES * tile_size
    if action is Action.SWIM:
        length *= SWIM_STRIDE
    if stride.walked < length:
        return None
    stride.walked -= length
    return 1.0


# Hook, claws, punches

HOOK_CATCH_GAIN = 0.6
"""Loudness of the hook coming back to the hand, against letting go."""
HOOK_GAP = 20
"""Ticks in which a hook is not heard being fired again: a prediction of the
own hook and the server's word for it are one throw."""
CLAW_GAP = 14
"""Ticks between the scrapes of claws on a wall."""
RUNG_TILES = 0.9
"""Tiles climbed between two knocks on a ladder."""
RUNG_GAIN = 0.8
"""Loudness of a knock on a rung, against a step on wood."""


def hook_sound(
    before: HookState | None, after: HookState | None
) -> tuple[str, float] | None:
    """Find the sound of a hook changing what it does.

    Returns:
        tuple[str, float] | None: Sound name and gain, or `None` when
        nothing worth hearing happened. Firing, latching on, and letting go
        (a hook that came back is caught more quietly) each have one.

    """
    if before is after:
        return None
    if after is HookState.LATCHED:
        return "hook_latch", 1.0
    if after is HookState.FLYING and before is None:
        return "hook_fire", 1.0
    if after is None and before is HookState.LATCHED:
        return "hook_release", 1.0
    if after is None and before is HookState.RETURNING:
        return "hook_release", HOOK_CATCH_GAIN
    return None


def jab_began(before: int | None, age: int | None) -> bool:
    """Tell whether a punch started this tick.

    Args:
        before: Age of the punch a tick ago, `None` if there was none.
        age: Age of the punch now, `None` if there is none.

    Returns:
        bool: True for a new jab, also one thrown right after another.

    """
    return age is not None and (before is None or age < before)


# Blocks

HIT_GAP = 8
"""Ticks after a hit sound in which another is not played: a blow is heard
when it lands and again as the crumbs fall, but is one blow."""
THUD_GAP = 14
"""Ticks between the dull blows on something that cannot be broken."""
CRUSH_REACH = 1.6
"""Tiles within which a body hurt as a loose block lands counts as crushed."""
CRUSH_TICKS = 40
"""Ticks a hurt body is remembered for: a block hurts what it falls through
a little before it comes to rest."""


def _falls(blocks: BlockRegistry, block_id: int) -> bool:
    block = blocks.get(block_id)
    return block is not None and block.spec.falls


def block_sound(blocks: BlockRegistry, action: str, block_id: int) -> str:
    """Name the sound of breaking, placing or hitting a block.

    Returns:
        str: `action` for stone, the plain ground, and for liquids, else
        `action_ground` by what the block is made of.

    """
    ground = surface_of(blocks, block_id)
    if ground in {STONE_STEP, WATER_STEP}:
        return action
    return f"{action}_{ground}"


def tile_sound(blocks: BlockRegistry, old: int, new: int) -> str:
    """Pick the sound of a block changing: break, place or hit.

    The sound follows what the block is made of: a log knocks, sand
    hisses, ore chinks. Taking the leaves off a leafy log counts as
    breaking them. Glass and obsidian shatter. A door, trapdoor or gate
    turning into its other state swings: `door_open` or `door_close`.

    Returns:
        str: The sound's name.

    """
    before = blocks.get(old)
    if new == 0:
        return block_sound(blocks, "break", old)
    if old == 0:
        return block_sound(blocks, "place", new)
    after = blocks.get(new)
    if before is not None and after is not None:
        spec = before.spec
        if spec.door == after.name:
            return "door_close" if after.spec.solid else "door_open"
        stripped = spec.trim is not None and spec.trim.into == after.name
        if stripped or spec.transform_to == after.name:
            return block_sound(blocks, "break", old)
    return block_sound(blocks, "hit", new)


def has_lid(blocks: BlockRegistry, block_id: int) -> bool:
    """Tell whether a block is a chest that opens and closes.

    Returns:
        bool: True for a block that holds items and is no furnace or bin.

    """
    block = blocks.get(block_id)
    if block is None:
        return False
    spec = block.spec
    return spec.container is not None and not (spec.smelter or spec.voids)


def landings(
    tilemap: TileMap, changes: Sequence[tuple[int, int, int, int]]
) -> tuple[set[tuple[int, int]], list[tuple[int, int]]]:
    """Find the loose blocks that moved down a tile this tick.

    A loose block (sand) falling is one block leaving a tile and the same
    kind appearing in the tile below it, every tick; only the tick it comes
    to rest on something is worth a sound.

    Returns:
        tuple[set[tuple[int, int]], list[tuple[int, int]]]: Every tile
        that took part in a fall, which make no sound as breaking and
        placing, and the tiles where a block just landed.

    """
    blocks = tilemap.blocks
    left = {
        (x, y)
        for x, y, old, new in changes
        if _falls(blocks, old) and not _falls(blocks, new)
    }
    moving: set[tuple[int, int]] = set()
    landed: list[tuple[int, int]] = []
    for x, y, old, new in changes:
        if not _falls(blocks, new) or (x, y - 1) not in left:
            continue
        moving.update(((x, y), (x, y - 1)))
        if old != new and blocks.solid[tilemap.get(x, y + 1)]:
            landed.append((x, y))
    return moving, landed


# Missiles

MISSILE_MATCH = 6.0
"""Pixels a missile may be from where its last position and velocity put it
for the two to be one missile: tracked by place, as the snapshots give them
no names."""
LAUNCHES = {"arrow": ("shoot", 0.8)}
"""Sounds of letting a missile go, with the gain, by its item. Anything else
a player throws whooshes; what bosses send is heard in `boss_volley`."""
THROWN = ("throw", 0.6)
IMPACTS = {
    "arrow": "arrow_hit",
    "snowball": "hit_snow",
    "gravel": "hit_sand",
    "egg": "splat",
    "slime_ball": "splat",
    "bog_glob": "splat",
    "frost_shard": "hit_glass",
    "sand_dart": "hit_sand",
}
"""What a missile sounds like when it ends on a block, by its item; the plain
block knock for the rest."""


def _next_place(missile: Projectile) -> Point:
    # Where a missile is next tick: it flies on, falling a little more.
    return (missile.x + missile.vx, missile.y + missile.vy + GRAVITY)


def missile_sounds(
    before: Sequence[Projectile],
    now: Sequence[Projectile],
    tilemap: TileMap,
    tile_size: int,
) -> list[tuple[str, Point, float]]:
    """Find the sounds of missiles let go or ended since the last look.

    Missiles are matched to the ones before by where they should have got
    to. A new one was shot or thrown; one that was not seen again and was
    about to enter a solid block struck it (one that hit a creature is
    heard as the creature's blow, one that timed out is silent).

    Returns:
        list[tuple[str, Point, float]]: Sound, place and gain of each.

    """
    unseen = list(before)
    sounds: list[tuple[str, Point, float]] = []
    for missile in now:
        mine = [
            (math.dist(_next_place(old), (missile.x, missile.y)), index)
            for index, old in enumerate(unseen)
            if old.item == missile.item
        ]
        close = min(mine, default=None)
        if close is not None and close[0] <= MISSILE_MATCH:
            del unseen[close[1]]
            continue
        launch = LAUNCHES.get(missile.item) or (
            None if missile.hostile else THROWN
        )
        if launch is not None:
            sounds.append((launch[0], (missile.x, missile.y), launch[1]))
    for old in unseen:
        place = _next_place(old)
        column, row = (
            math.floor(place[0] / tile_size),
            math.floor(place[1] / tile_size),
        )
        if tilemap.blocks.solid[tilemap.get(column, row)]:
            sounds.append((IMPACTS.get(old.item, "hit"), place, 1.0))
    return sounds


# Ambience

CAVE_START, CAVE_FULL = 10.0, 30.0
"""Tiles under the surface between which a place turns from the open
world into a cave: no more wind, rain or birds, rumble and drips."""
DRIP_START = 14.0
"""Tiles under the surface from which water drips."""
WIND_CALM, WIND_GALE = 0.2, 1.5
"""Wind strengths at which the wind is first heard and at its loudest."""
WIND_CURVE = 1.3
"""How much louder the wind grows from a breeze to a gale."""
STORM_WIND = 0.3
"""How much louder a storm makes the wind, out of 1."""
SHELTER_WIND = 0.25
"""How much of the wind is heard through a roof."""
RAIN_CURVE = 0.8
"""How quickly rain grows louder with its strength: below 1, a drizzle is
already heard."""
STORM_RAIN = 0.2
"""How much louder a storm makes the rain, out of 1."""
SHELTER_EVENTS = 0.45
"""How loud birds and crickets are heard from indoors."""
RUMBLE_LEVEL = 0.9
"""Share of the rumble bed's full volume heard deep underground."""
BIRDS, CRICKETS, DRIPS = 0.14, 0.4, 0.4
"""Chances a second, at the most, that a bird sings, a cricket chirps and
water drips."""
DAY_FROM, DAY_FULL = 0.5, 0.9
"""Daylight between which birds start singing."""
NIGHT_FROM, NIGHT_FULL = 0.55, 0.9
"""Darkness between which crickets start."""
DRY_BIRDS = 0.7
"""Share of the birds a desert silences; crickets live there."""
COLD_BIRDS, COLD_CRICKETS = 0.5, 0.15
"""Shares of the birds and crickets left where it snows."""
EVENT_PAN = 0.7
"""Furthest to one side a bird, cricket or drip may be heard."""
THUNDER_DELAY = (0.3, 2.0)
"""Seconds from a flash of lightning to the thunder: the strike is
somewhere between near and far."""
SHELTER_THUNDER = 0.6
"""How loud thunder is heard from indoors."""
FADE_SECONDS = 1.5
"""Seconds in which an ambience bed goes most of the way to its new level,
so beds melt into one another."""
AMBIENCE_CHECK = 6
"""Ticks between looks at the surroundings."""


@dataclass(frozen=True, slots=True)
class Surroundings:
    """Everything about a place and time that the ambience depends on."""

    depth: float = 0.0
    """Tiles under the surface; negative above it."""
    sheltered: bool = False
    """Whether something solid is overhead, between the player and the sky."""
    daylight: float = 1.0
    """0 at night to 1 at noon."""
    wind: float = 0.0
    """How hard the wind blows, whichever way."""
    rain: float = 0.0
    """How hard rain falls here, 0 to 1: none where it snows or is dry."""
    storm: bool = False
    dry: float = 0.0
    """How dry the land in view is, 0 to 1: desert."""
    snowing: bool = False
    """Whether what falls here is snow, which is to say it is cold."""

    @property
    def cave(self) -> float:
        """How far underground it is: 0 in the open to 1 deep down."""
        return ramp(self.depth, CAVE_START, CAVE_FULL)


def ambience_targets(here: Surroundings) -> dict[str, float]:
    """Say how loud each ambience bed should be.

    Wind is heard in the open, and only faintly from under a roof (the
    wind streaks of the picture are drawn the same way); rain sounds like
    rain on open ground, or drums on a roof; deep down there is only a
    low rumble.

    Returns:
        dict[str, float]: Level of each bed in `BEDS`, 0 to 1.

    """
    near = 1.0 - here.cave
    open_air = 0.0 if here.sheltered else near
    covered = near if here.sheltered else 0.0
    gale = (here.wind - WIND_CALM) / (WIND_GALE - WIND_CALM)
    wind = max(0.0, min(1.0, gale)) ** WIND_CURVE
    if here.storm:
        wind = min(1.0, wind + STORM_WIND)
    rain = 0.0
    if here.rain > 0:
        rain = min(
            1.0, here.rain**RAIN_CURVE + (STORM_RAIN if here.storm else 0.0)
        )
    levels = {
        "wind": wind * (open_air + SHELTER_WIND * covered),
        "rain_open": rain * open_air,
        "rain_roof": rain * covered,
        "rumble": here.cave * RUMBLE_LEVEL,
    }
    return {name: levels.get(name, 0.0) for name in BEDS}


def ambient_cues(
    here: Surroundings, rng: np.random.Generator, seconds: float
) -> list[Cue]:
    """Roll for the odd bird, cricket and drip of the last `seconds`.

    Birds sing by day on the surface, crickets chirp at night, water drips
    underground; none of them in the rain, fewer birds in a desert, and fewer
    of both where it is cold.

    Returns:
        list[Cue]: The sounds to play, each placed at random to one side.

    """
    near = 1.0 - here.cave
    dry = 1.0 - min(1.0, here.rain * 2.0)
    muffle = SHELTER_EVENTS if here.sheltered else 1.0
    day = ramp(here.daylight, DAY_FROM, DAY_FULL)
    night = ramp(1.0 - here.daylight, NIGHT_FROM, NIGHT_FULL)
    cave = ramp(here.depth, DRIP_START, CAVE_FULL)
    birds = (1.0 - DRY_BIRDS * here.dry) * (
        COLD_BIRDS if here.snowing else 1.0
    )
    crickets = COLD_CRICKETS if here.snowing else 1.0
    chances = (
        ("bird", BIRDS * day * near * dry * birds, muffle),
        ("cricket", CRICKETS * night * near * dry * crickets, muffle),
        ("drip", DRIPS * cave, 1.0),
    )
    cues: list[Cue] = []
    for name, rate, gain in chances:
        if rate > 0 and rng.random() < rate * seconds:
            pan = float(rng.uniform(-EVENT_PAN, EVENT_PAN))
            cues.append(Cue(name, gain * float(rng.uniform(0.5, 1.0)), pan))
    return cues


@dataclass(slots=True)
class Blend:
    """The levels the beds are at, easing towards where they should be."""

    levels: dict[str, float] = field(
        default_factory=lambda: dict.fromkeys(BEDS, 0.0)
    )

    def step(self, targets: Mapping[str, float], seconds: float) -> None:
        """Move every bed a little towards its target level."""
        share = 1.0 - math.exp(-seconds / FADE_SECONDS)
        for name in BEDS:
            now = self.levels.get(name, 0.0)
            self.levels[name] = now + (targets.get(name, 0.0) - now) * share


def thunder_cue(here: Surroundings, rng: np.random.Generator) -> Cue | None:
    """Make the thunder that follows a flash of lightning.

    Returns:
        Cue | None: The sound, quieter indoors and gone deep underground,
        or `None` when it cannot be heard.

    """
    gain = 1.0 - here.cave
    if here.sheltered:
        gain *= SHELTER_THUNDER
    if gain <= 0:
        return None
    pan = float(rng.uniform(-EVENT_PAN, EVENT_PAN))
    return Cue("thunder", gain * float(rng.uniform(0.6, 1.0)), pan)


def surroundings(
    world: ClientWorld, player: Player, *, dry: float, snowing: bool
) -> Surroundings:
    """Look at the place and time of a player.

    `dry` is how dry the land in view is (0 to 1) and `snowing` whether the
    precipitation here falls as snow: neither rains.

    Returns:
        Surroundings: What the ambience depends on.

    """
    config = world.config
    size = config.tile_size
    weather = weather_at(world.clock, config.tick_rate, world.weather)
    column = math.floor(player.body.center[0] / size)
    row = math.floor(player.body.center[1] / size)
    rain = 0.0 if snowing else weather.rain * (1.0 - dry)
    return Surroundings(
        depth=(player.body.y - world.surface) / size,
        sheltered=world.ambience.sheltered(world.tilemap, column, row),
        daylight=daylight(phase(world.clock, config.tick_rate)),
        wind=abs(world.ambience.wind.strength),
        rain=rain,
        storm=weather.storm,
        dry=dry,
        snowing=snowing,
    )


# Crafting

CRAFT_SOUNDS = {
    "smithy": "clang",
    "loom": "clack",
    "alembic": "brew",
    "cooking_pot": "simmer",
    "mason_table": "chisel",
}
"""The sound of crafting at each station; by hand or at a bench it is the
plain one."""
PLAIN_CRAFT = "craft"


def craft_sound(station: str | None) -> str:
    """Pick the sound of making something at a station.

    Returns:
        str: The sound's name.

    """
    return CRAFT_SOUNDS.get(station or "", PLAIN_CRAFT)


def _block_sounds(
    world: SoundWorld, hurt: list[Point]
) -> list[tuple[str, tuple[int, int]]]:
    # Each sound the blocks of the last snapshot made, and at which tile.
    size = world.config.tile_size
    tilemap = world.tilemap
    blocks = tilemap.blocks
    moving, landed = landings(tilemap, world.tile_changes)
    sounds: list[tuple[str, tuple[int, int]]] = []
    for tile in landed:
        centre = ((tile[0] + 0.5) * size, (tile[1] + 0.5) * size)
        crushed = any(
            math.dist(centre, place) <= CRUSH_REACH * size for place in hurt
        )
        sounds.append(("crush" if crushed else "sand_land", tile))
    sounds.extend(
        (tile_sound(blocks, old, new), (x, y))
        for x, y, old, new in world.tile_changes
        if (x, y) not in moving
        and not (blocks.liquid[new] or (blocks.liquid[old] and new == 0))
    )  # running water is silent
    sounds.extend(
        (block_sound(blocks, "hit", tilemap.get(*tile)), tile)
        for tile in world.tile_hits
    )
    return sounds


def block_cues(
    world: SoundWorld, listener: Point, hurt: list[Point]
) -> dict[str, Cue]:
    """Find the sounds of the blocks that changed or were hit.

    `hurt` says where creatures or players were just hurt: a loose block
    landing there crushes them.

    Returns:
        dict[str, Cue]: One cue for each sound, from the tile it was
        loudest at; those too far to hear are left out.

    """
    size = world.config.tile_size
    heard: dict[str, Cue] = {}
    for name, tile in _block_sounds(world, hurt):
        centre = ((tile[0] + 0.5) * size, (tile[1] + 0.5) * size)
        cue = heard_from(name, listener, centre, size, 1.0)
        if cue is not None and (
            name not in heard or cue.gain > heard[name].gain
        ):
            heard[name] = cue
    return heard


@dataclass(slots=True)
class Watch:
    """What was last seen of one player, to hear what changes."""

    stride: Stride = field(default_factory=Stride)
    jab: int | None = None
    hook: HookState | None = None
    hooked: int = -HOOK_GAP
    scraped: int = -CLAW_GAP
    health: int | None = None
    bite: int | None = None
    """Age of the bite or sip being shown, `None` if there is none."""
    y: float | None = None
    climbed: float = 0.0
    """Pixels climbed since the last knock on a rung."""


# Bosses

WINDUPS = frozenset({
    ACT_WOBBLE,
    ACT_PUFF,
    ACT_SPLIT,
    ACT_CAST,
    ACT_CAST_VOLLEY,
})
"""Moves a boss warns of before it makes the next one."""
LETTING_GO = frozenset({ACT_PUFF, ACT_CAST, ACT_CAST_VOLLEY})
"""Windups that end in something thrown: globs, a volley, helpers."""
TREMORS = {"crush": 1.0, "boss_volley": 0.6, "boss_roar": 0.8}
"""Boss sounds the ground is felt at, and how hard."""
BOSS_LANDING_GAIN = 0.7
"""Loudness of a bouncing boss touching down."""


@dataclass(frozen=True, slots=True)
class BossSeen:
    """What was last seen of a boss: its move and where it was."""

    act: str
    where: Point
    weak: bool = False
    """Whether it was seen at half its health or less."""


def _heirs() -> frozenset[str]:
    # Kinds a boss breaks into; their arrival is not a boss coming.
    return frozenset(
        kind.splits_into for kind in KINDS.values() if kind.splits_into
    )


HEIRS = _heirs()
BOSS_SPAWN_GAIN, BOSS_PHASE_GAIN = 0.8, 0.8
"""Loudness of the stinger of a boss arriving, and of one growing weak."""
PHASE_SHARE = 0.5
"""Share of its health at which a boss is told to have changed."""


def _arrives(mob_id: int, announced: set[int] | None, *, first: bool) -> bool:
    """Tell whether a boss seen now is a new arrival, and note it was seen.

    Returns:
        bool: False at the first look, and for a boss that had its stinger.

    """
    heard = announced is not None and mob_id in announced
    if announced is not None:
        announced.add(mob_id)
    return not first and not heard


def boss_sounds(
    before: Mapping[int, BossSeen],
    mobs: Mapping[int, Mob],
    *,
    first: bool = False,
    announced: set[int] | None = None,
) -> tuple[dict[int, BossSeen], list[tuple[str, Point, float]]]:
    """Find the sounds of what bosses did since they were last seen.

    A boss that starts a windup is heard gathering itself, one whose windup
    ended lets go, one that bounces comes down heavily, and one that is
    gone (but did not split in two) roars its last. A boss that appears
    sounds a stinger (not one that is only the pieces of a boss that split,
    and none for those already there when `first` looks are made), and so
    does one that is seen at half its health for the first time.

    The stinger is for a boss's spawn, once: the ids in `announced` (which
    is added to) have had theirs, or were there at the first look, so a boss
    that leaves view and comes back does not sound it again.

    Returns:
        tuple[dict[int, BossSeen], list[tuple[str, Point, float]]]: What is
        now seen of each boss, and the sounds with the place and gain of
        each.

    """
    now: dict[int, BossSeen] = {}
    sounds: list[tuple[str, Point, float]] = []
    for mob_id, mob in mobs.items():
        if not mob.kind.boss:
            continue
        where = mob.body.center
        old = before.get(mob_id)
        weak = 0 < mob.health <= mob.kind.health * PHASE_SHARE
        now[mob_id] = BossSeen(
            mob.act, where, weak=weak or (old is not None and old.weak)
        )
        if old is None:
            if _arrives(mob_id, announced, first=first) and (
                mob.kind.name not in HEIRS
            ):
                sounds.append(("boss_spawn", where, BOSS_SPAWN_GAIN))
            continue
        if weak and not old.weak:
            sounds.append(("boss_phase", where, BOSS_PHASE_GAIN))
        if old.act == mob.act:
            continue
        if mob.act in WINDUPS:
            sounds.append(("boss_windup", where, 1.0))
        elif old.act in LETTING_GO:
            sounds.append(("boss_volley", where, 1.0))
        elif old.act == ACT_BOUNCE:
            sounds.append(("crush", where, BOSS_LANDING_GAIN))
    sounds.extend(
        ("boss_roar", old.where, 1.0)
        for mob_id, old in before.items()
        if mob_id not in mobs and old.act != ACT_SPLIT
    )
    return now, sounds


# Creatures


@dataclass(frozen=True, slots=True)
class Voice:
    """The call of a kind of creature."""

    family: str
    """One of `synth.VOICES`: what it sounds like."""
    pitches: tuple[int, ...]
    """Versions of the call (see `synth`: each is another pitch) that suit its
    size; each creature keeps one of them for good."""


LOW, MID, HIGH = (1, 3, 0), (0, 1, 2, 3, 4), (2, 4, 0)
"""Versions of a call: the lower ones, any, and the higher ones."""
BABY_PITCH = (2,)
"""A young creature always calls at one of the highest pitches."""
CALLS = {
    "zombie": Voice("groan", LOW),
    "dune_shambler": Voice("groan", LOW),
    "skeleton": Voice("rattle", MID),
    "frostbone": Voice("rattle", HIGH),
    "spider": Voice("hiss", HIGH),
    "scorpion": Voice("hiss", MID),
    "slime": Voice("squelch", MID),
    "magma_slime": Voice("squelch", LOW),
    "wolf": Voice("howl", MID),
    "cow": Voice("moo", LOW),
    "sheep": Voice("bleat", MID),
    "goat": Voice("bleat", LOW),
    "rabbit": Voice("squeak", HIGH),
    "arctic_hare": Voice("squeak", MID),
    "squirrel": Voice("squeak", HIGH),
    "bat": Voice("squeak", HIGH),
    "chicken": Voice("cluck", MID),
    "bird": Voice("tweet", MID),
    "frog": Voice("croak", MID),
}
"""The creatures that have a voice. Bosses have their own sounds, and snails,
fish, butterflies and the like make none."""
HURT_GAIN, DEATH_GAIN, IDLE_GAIN = 0.8, 1.0, 0.45
"""Loudness of a cry of pain, of a last cry and of a call out of the blue."""
HURT_GAP, DEATH_GAP = 12, 4
"""Ticks between two cries of one family: a crowd hit at once, or a creature
hit again and again, is not a chorus."""
IDLE_RATE = 0.03
"""Chance a second that a creature in earshot calls out."""
IDLE_REACH = 16.0
"""Tiles within which a creature's idle call can be heard."""
IDLE_GAP_SECONDS = 3.0
"""Least time between two idle calls, whoever makes them."""


def voice_name(family: str, *, dying: bool) -> str:
    """Name the sound of a family's call.

    Returns:
        str: `voice_family`, or `voice_family_death` for the last cry.

    """
    return f"voice_{family}_death" if dying else f"voice_{family}"


@dataclass(frozen=True, slots=True)
class Cry:
    """A call that a creature makes."""

    kind: str
    mob_id: int
    gain: float
    baby: bool = False
    dying: bool = False


def voice_cue(
    cry: Cry, listener: Point, where: Point, tile_size: float
) -> Cue | None:
    """Make the cue of a creature's call.

    A creature keeps its pitch (by its id), so each of a herd sounds like
    itself.

    Returns:
        Cue | None: The call, quieter by distance and panned, or `None` for
        a kind that makes no sound or one that is too far.

    """
    voice = CALLS.get(cry.kind)
    if voice is None:
        return None
    pitches = BABY_PITCH if cry.baby else voice.pitches
    heard = heard_from(
        voice_name(voice.family, dying=cry.dying),
        listener,
        where,
        tile_size,
        cry.gain,
    )
    if heard is None:
        return None
    return replace(heard, variant=pitches[cry.mob_id % len(pitches)])


def idle_call(
    mobs: Mapping[int, Mob],
    listener: Point,
    tile_size: float,
    rng: np.random.Generator,
    seconds: float,
) -> Cue | None:
    """Roll for a creature calling out of its own accord.

    Only creatures within `IDLE_REACH` tiles are in the running, and one
    call at the most is made, the loudest of those that rolled in.

    Returns:
        Cue | None: The call, or `None` when no creature spoke.

    """
    best: Cue | None = None
    for mob_id, mob in mobs.items():
        if (
            mob.kind.name not in CALLS
            or mob.roosting
            or mob.sitting
            or rng.random() >= IDLE_RATE * seconds
        ):
            continue
        where = mob.body.center
        if math.dist(listener, where) > IDLE_REACH * tile_size:
            continue
        cry = Cry(mob.kind.name, mob_id, IDLE_GAIN, baby=bool(mob.baby))
        cue = voice_cue(cry, listener, where, tile_size)
        if cue is not None and (best is None or cue.gain > best.gain):
            best = cue
    return best


def player_sounds(
    world: SoundWorld, player: Player, seen: Watch, ticks: int
) -> list[tuple[str, float]]:
    """Find what a player sounds like this tick.

    Steps follow the ground under the feet, a jab starts when a punch does,
    the hook has a sound for firing, latching and letting go, and claws
    scrape the wall they slide down. `seen` is what was seen of the player
    a tick ago.

    Returns:
        list[tuple[str, float]]: Sound names and gains.

    """
    sounds: list[tuple[str, float]] = []
    size = world.config.tile_size
    step = stride_step(seen.stride, player.body.x, player.action, size)
    if step is not None:
        ground = footing(world.tilemap, player.body, size)
        sounds.append((f"step_{ground}", step))
    swing = player.swing
    age = swing.age if swing is not None and swing.punch else None
    if jab_began(seen.jab, age):
        sounds.append(("jab", 1.0))
    seen.jab = age
    hook = None if player.hook is None else player.hook.state
    heard = hook_sound(seen.hook, hook)
    seen.hook = hook
    if heard is not None and (
        heard[0] != "hook_fire" or ticks - seen.hooked >= HOOK_GAP
    ):
        if heard[0] == "hook_fire":
            seen.hooked = ticks
        sounds.append(heard)
    if player.wall_slide and ticks - seen.scraped >= CLAW_GAP:
        seen.scraped = ticks
        sounds.append(("claw", 1.0))
    sounds.extend(_ladder_and_food(player, seen, size))
    return sounds


def _ladder_and_food(
    player: Player, seen: Watch, tile_size: float
) -> list[tuple[str, float]]:
    # A knock for every rung climbed, and a bite or a sip when one starts.
    sounds: list[tuple[str, float]] = []
    moved = 0.0 if seen.y is None else abs(player.body.y - seen.y)
    seen.y = player.body.y
    if moved > TELEPORT_TILES * tile_size:
        moved = 0.0
    if player.action is Action.CLIMB:
        seen.climbed += moved
        if seen.climbed >= RUNG_TILES * tile_size:
            seen.climbed -= RUNG_TILES * tile_size
            sounds.append((f"step_{Surface.WOOD.value}", RUNG_GAIN))
    else:
        seen.climbed = 0.0
    swing = player.swing
    age = (
        swing.age
        if swing is not None and swing.style == CONSUME_STYLE
        else None
    )
    if jab_began(seen.bite, age) and swing is not None and swing.item:
        drinks = swing.item.spec.effect is not None
        sounds.append(("drink" if drinks else "eat", 1.0))
    seen.bite = age
    return sounds


class Soundscape:
    """Hears a client's world and plays what it sounds like."""

    def __init__(self, audio: Audio) -> None:
        """Start listening; the sounds go to `audio`."""
        self.audio = audio
        self.rng = np.random.default_rng()
        self.ticks = 0
        self.blend = Blend()
        self.here = Surroundings()
        """The surroundings as of the last look."""
        self._watched: dict[int, Watch] = {}
        self._hit_heard = -HIT_GAP
        self._thudded = -THUD_GAP
        self._hurt: list[tuple[int, Point]] = []
        """When and where bodies were hurt lately, for crushing."""
        self.tremors: list[tuple[float, Point]] = []
        """How hard and where bosses made the ground shake this tick."""
        self._bosses: dict[int, BossSeen] = {}
        self._announced: set[int] = set()
        """The bosses whose arrival stinger is over, for good."""
        self._bosses_seen = False
        """Whether the bosses have been looked at once; those there at the
        first look did not just arrive."""
        self._voiced: dict[str, int] = {}
        """The tick each creature call was last cried out at."""
        self._idled = -AMBIENCE_CHECK * 1000
        """The tick of the last idle call."""
        self._chest: tuple[int, int] | None = None
        """The chest the own player had open a tick ago."""
        self._flash = 0.0
        """How bright the lightning was a tick ago."""
        self._thunder: list[int] = []
        """Ticks at which the thunder of the flashes seen is due."""
        self._cues: dict[str, Cue] = {}
        """The loudest cue of each sound asked for so far this tick."""
        self._missiles: list[Projectile] | None = None
        """The missiles seen last tick; `None` before the first look, so those
        already flying when the game is joined do not all start at once."""

    def tick(
        self,
        world: ClientWorld,
        settings: Settings,
        *,
        dry: float = 0.0,
        snowing: bool = False,
    ) -> None:
        """Play the sounds of what happened in the world this tick."""
        player = world.player
        if player is None:
            return
        self.ticks += 1
        self._cues.clear()
        listener = player.body.center
        fresh = self._watch_players(world, listener)
        fresh.extend(self._creature_hits(world, listener))
        self._boss_moves(world, listener)
        self._chest_moves(world, listener)
        self._missile_moves(world, listener)
        self._hurt = [
            (when, place)
            for when, place in self._hurt
            if self.ticks - when < CRUSH_TICKS
        ]
        self._hurt.extend((self.ticks, place) for place in fresh)
        hurt = [place for _, place in self._hurt]
        self._blocks(world, listener, hurt)
        if self.ticks % AMBIENCE_CHECK == 1:
            self.here = surroundings(world, player, dry=dry, snowing=snowing)
            seconds = AMBIENCE_CHECK / world.config.tick_rate
            for cue in ambient_cues(self.here, self.rng, seconds):
                self._cue(cue)
            self._idle_voices(world, listener)
        self._thunder_rolls(world)
        self.blend.step(
            ambience_targets(self.here), 1.0 / world.config.tick_rate
        )
        self.audio.ambience(self.blend.levels, settings)
        for cue in self._cues.values():
            self.audio.cue(cue, settings)

    def _thunder_rolls(self, world: ClientWorld) -> None:
        """Let thunder follow each flash of lightning, a moment later."""
        rate = world.config.tick_rate
        flash = lightning(world.clock, rate, world.weather)
        if flash > 0 and self._flash == 0:
            delay = float(self.rng.uniform(*THUNDER_DELAY))
            self._thunder.append(self.ticks + round(delay * rate))
        self._flash = flash
        if any(due <= self.ticks for due in self._thunder):
            self._thunder = [due for due in self._thunder if due > self.ticks]
            cue = thunder_cue(self.here, self.rng)
            if cue is not None:
                self._cue(cue)

    def _cue(self, cue: Cue) -> None:
        # Of one sound asked for several times in a tick (a crowd of
        # creatures struck at once, many players stepping), only the
        # loudest is played: `Audio` lets one play per instant, and that must
        # not be a far one that happened to come first.
        known = self._cues.get(cue.name)
        if known is None or cue.gain > known.gain:
            self._cues[cue.name] = cue

    def stop_ambience(self, settings: Settings) -> None:
        """Silence the beds at once, when leaving the world."""
        self.blend = Blend()
        self.audio.ambience({}, settings)

    def blow_on_the_unbreakable(
        self, world: ClientWorld, target: tuple[int, int], settings: Settings
    ) -> bool:
        """Play the dull knock of hitting something that cannot be broken.

        Only the own player's blows are known to be in vain, as the server
        sends nothing for them.

        Returns:
            bool: Whether the knock was played.

        """
        player = world.player
        if player is None or self.ticks - self._thudded < THUD_GAP:
            return False
        tilemap = world.tilemap
        block = tilemap.blocks.get(tilemap.get(*target))
        if (
            block is None
            or not block.spec.unbreakable
            or not player.can_reach(target, tilemap)
        ):
            return False
        self._thudded = self.ticks
        self.audio.play("thud", settings)
        return True

    def _creature_hits(
        self, world: ClientWorld, listener: Point
    ) -> list[Point]:
        """Play the blows that landed on creatures.

        Returns:
            list[Point]: Where creatures were hurt, for crushing.

        """
        size = world.config.tile_size
        places: list[Point] = []
        for hit in world.take_mob_hits():
            places.append((hit.x, hit.y))
            cue = heard_from("thump", listener, (hit.x, hit.y), size, 1.0)
            if cue is not None:
                self._cue(cue)
            self._cry(hit, listener, size)
        return places

    def _cry(self, hit: MobHit, listener: Point, tile_size: float) -> None:
        """Let a creature that was struck cry out, or die with a cry.

        Rate limited by the family of the call, and silent for kinds that
        make no sound.
        """
        cry = Cry(
            hit.kind,
            hit.mob,
            DEATH_GAIN if hit.killed else HURT_GAIN,
            baby=hit.baby,
            dying=hit.killed,
        )
        cue = voice_cue(cry, listener, (hit.x, hit.y), tile_size)
        if cue is None:
            return
        gap = DEATH_GAP if hit.killed else HURT_GAP
        if self.ticks - self._voiced.get(cue.name, -gap) < gap:
            return
        self._voiced[cue.name] = self.ticks
        self._cue(cue)

    def _idle_voices(self, world: ClientWorld, listener: Point) -> None:
        """Now and then let a creature in earshot call out, one at a time."""
        rate = world.config.tick_rate
        if self.ticks - self._idled < IDLE_GAP_SECONDS * rate:
            return
        cue = idle_call(
            world.mobs,
            listener,
            world.config.tile_size,
            self.rng,
            AMBIENCE_CHECK / rate,
        )
        if cue is not None:
            self._idled = self.ticks
            self._cue(cue)

    def _boss_moves(self, world: ClientWorld, listener: Point) -> None:
        """Play what bosses do: windups, volleys, landings and deaths."""
        self._bosses, sounds = boss_sounds(
            self._bosses,
            world.mobs,
            first=not self._bosses_seen,
            announced=self._announced,
        )
        self._bosses_seen = True
        size = world.config.tile_size
        self.tremors = [
            (TREMORS[name], where)
            for name, where, _ in sounds
            if name in TREMORS
        ]
        for name, where, gain in sounds:
            cue = heard_from(name, listener, where, size, gain)
            if cue is not None:
                self._cue(cue)

    def _chest_moves(self, world: ClientWorld, listener: Point) -> None:
        """Play the lid of the own player's chest going up and coming down."""
        tilemap = world.tilemap
        now = world.chest_tile
        if now is not None and not has_lid(tilemap.blocks, tilemap.get(*now)):
            now = None
        before, self._chest = self._chest, now
        if now == before:
            return
        size = world.config.tile_size
        # The lid of a chest that was broken while open has nothing to close.
        closing = before is not None and has_lid(
            tilemap.blocks, tilemap.get(*before)
        )
        for name, tile in (
            ("chest_close", before if closing else None),
            ("chest_open", now),
        ):
            if tile is None:
                continue
            centre = ((tile[0] + 0.5) * size, (tile[1] + 0.5) * size)
            cue = heard_from(name, listener, centre, size, 1.0)
            if cue is not None:
                self._cue(cue)

    def _missile_moves(self, world: ClientWorld, listener: Point) -> None:
        """Play arrows and thrown things leaving and striking blocks."""
        now = list(world.projectiles.values())
        before, self._missiles = self._missiles, now
        if before is None:
            return
        size = world.config.tile_size
        for name, where, gain in missile_sounds(
            before, now, world.tilemap, size
        ):
            cue = heard_from(name, listener, where, size, gain)
            if cue is not None:
                self._cue(cue)

    def _blocks(
        self,
        world: ClientWorld,
        listener: Point,
        hurt: list[Point],
    ) -> None:
        """Play the sounds of the blocks that changed or were hit."""
        heard = block_cues(world, listener, hurt)
        for name in sorted(heard):
            if name == "hit" or name.startswith("hit_"):
                if self.ticks - self._hit_heard < HIT_GAP:
                    continue
                self._hit_heard = self.ticks
            self._cue(heard[name])

    def _watch_players(
        self, world: ClientWorld, listener: Point
    ) -> list[Point]:
        """Play what the players do: steps, jabs, the hook and claws.

        Returns:
            list[Point]: Where players lost health, for crushing.

        """
        size = world.config.tile_size
        hurt: list[Point] = []
        for gone in set(self._watched) - set(world.players):
            del self._watched[gone]
        for player_id, player in world.players.items():
            seen = self._watched.setdefault(player_id, Watch())
            where = player.body.center
            for name, gain in player_sounds(world, player, seen, self.ticks):
                if player_id == world.local_id:
                    self._cue(Cue(name, gain))
                    continue
                cue = heard_from(name, listener, where, size, gain)
                if cue is not None:
                    self._cue(cue)
            if seen.health is not None and player.vitals.health < seen.health:
                hurt.append(where)
            seen.health = player.vitals.health
        return hurt
